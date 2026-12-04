"""Phương pháp 5 — FINE-TUNE (QLoRA): model đã HỌC cách shop trả lời từ hội thoại thật.

Model: Qwen3-1.7B + LoRA, train trên Kaggle (notebooks/04_finetune.ipynb) bằng data/sft_loc/train.jsonl,
xuất GGUF → nạp vào Ollama trên máy:  ollama create haiphat-ft -f Modelfile

Khác các phương pháp trước:
- KHÔNG prompt dài, KHÔNG tài liệu, KHÔNG luật: chỉ 1 câu system NGẮN — đúng câu đã dùng lúc train
  (data/build_sft.py SYSTEM). Kiến thức shop (giá, cách báo giá, tin cố định) nằm trong TRỌNG SỐ model.
- Ngữ cảnh giống lúc train: tối đa MAX_TURNS lượt gần nhất, bắt đầu bằng tin khách, lượt liền nhau cùng người gộp lại.
- Đầu ra là VĂN BẢN THƯỜNG (như shop gõ), không JSON → không có "cần người" / thông tin đơn do model báo.
  HITL còn lại: lỗi / không có model / trả lời rỗng → cần người; nhân viên vẫn sửa được bằng "Dạy bot".
"""
from __future__ import annotations

import os

import requests

from haiphat_core import templates as T  # chỉ dùng ký hiệu giao diện CAN_NGUOI

MAX_TURNS = 6  # = data/build_sft.py MAX_TURNS
MAX_TOKEN = 500  # câu shop dài nhất (báo giá + tin cố định) ~300 token; chặn model lặp mãi không dừng
SYSTEM = ("Bạn là trợ lý tư vấn bán hàng của một xưởng bạt cuốn che nắng mưa. Xưng \"em\", gọi khách "
          "\"anh/chị\". Trả lời ngắn gọn, lịch sự, đúng thông tin. Câu nào không chắc thì hẹn kiểm tra lại, "
          "không tự bịa giá hay chính sách.")  # = data/build_sft.py SYSTEM (phải giống hệt lúc train)

# Dữ liệu train có thẻ <ANH>/<VIDEO>… (chỗ shop gửi ảnh/video). Model học sinh ra thẻ → hiện cho nhân viên biết
# cần gửi kèm ảnh; khi đưa lại vào ngữ cảnh thì đổi về thẻ gốc cho giống lúc train.
THE = {"<ANH>": "📷 [gửi ảnh]", "<VIDEO>": "🎬 [gửi video]", "<AUDIO>": "🔊 [gửi ghi âm]", "<FILE>": "📎 [gửi file]"}


def bo_dong_lap(text: str) -> str:
    """Bỏ dòng giống hệt dòng ngay trước — đúng như bước dọn dữ liệu train (data/build_sft.py lam_dep).
    Không bỏ thì câu lặp nằm lại trong lịch sử, lượt sau model bắt chước và lặp nặng hơn."""
    ra: list[str] = []
    for d in text.split("\n"):
        if not ra or d.strip() != ra[-1].strip():
            ra.append(d)
    return "\n".join(ra)


class FinetuneEngine:
    name = "finetune"
    tu_tra_loi = True  # tự viết câu trả lời, không đi qua quy trình chốt đơn của code

    def __init__(self, model: str | None = None, url: str | None = None):
        self.model = model or os.environ.get("FT_MODEL", "haiphat-ft")
        self.url = (url or os.environ.get("OLLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.phuong_phap = f"Fine-tune {self.model}: Qwen3-1.7B học từ hội thoại thật của shop (QLoRA)"

    @staticmethod
    def _messages(log: list[dict]) -> list[dict]:
        luot: list[dict] = []
        for m in log:
            if m["role"] == "khach":
                role, text = "user", m["text"]
            elif m["role"] in ("shop", "bot"):
                t = m["text"] if isinstance(m["text"], list) else [m["text"]]
                text = "\n".join(x for x in t if not x.startswith("⚠️"))  # bỏ khung cảnh báo của giao diện
                for goc, hien in THE.items():
                    text = text.replace(hien, goc)
                role = "assistant"
            else:
                continue
            if not text.strip():
                continue
            if luot and luot[-1]["role"] == role:
                luot[-1]["content"] += "\n" + text
            else:
                luot.append({"role": role, "content": text})
        luot = luot[-MAX_TURNS:]
        while luot and luot[0]["role"] != "user":
            luot = luot[1:]
        return [{"role": "system", "content": SYSTEM}] + luot

    def goi(self, log: list[dict]) -> str:
        r = requests.post(f"{self.url}/api/chat", timeout=300, json={
            "model": self.model, "messages": self._messages(log), "stream": False, "keep_alive": "30m",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": MAX_TOKEN}})
        r.raise_for_status()
        text = r.json()["message"]["content"]
        text = text.split("</think>")[-1].strip()  # phòng khi model vẫn sinh khối suy nghĩ
        text = bo_dong_lap(text)
        for goc, hien in THE.items():
            text = text.replace(goc, hien)
        return text

    def tra_loi(self, s, text: str) -> list[str]:
        """s = Session (log đã có tin khách mới nhất)."""
        try:
            tin = self.goi(s.log)
        except requests.HTTPError as e:
            s.can_nguoi, s.goi_y_san = text, None
            goi_y = (f" Chưa có model '{self.model}' trong Ollama? → ollama create {self.model} -f Modelfile"
                     if e.response is not None and e.response.status_code == 404 else "")
            return [f"{T.CAN_NGUOI} — Fine-tune lỗi ({e}).{goi_y}\nKhách: “{text}”"]
        except (requests.RequestException, KeyError, ValueError) as e:
            s.can_nguoi, s.goi_y_san = text, None
            return [f"{T.CAN_NGUOI} — Fine-tune lỗi ({type(e).__name__}).\nKhách: “{text}”"]
        if not tin:
            s.can_nguoi, s.goi_y_san = text, None
            return [f"{T.CAN_NGUOI} — model không trả lời.\nKhách: “{text}”"]
        return [tin]


if __name__ == "__main__":  # thử nhanh: python -m chatbot.engines.finetune.engine "tin khách"
    import sys

    class _S:
        log = [{"role": "khach", "text": " ".join(sys.argv[1:]) or "cao 3 ngang 4 bạt xám"}]
        can_nguoi = goi_y_san = None

    print("\n---\n".join(FinetuneEngine().tra_loi(_S, _S.log[-1]["text"])))
