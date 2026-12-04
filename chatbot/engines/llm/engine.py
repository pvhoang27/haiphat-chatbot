"""Phương pháp 2 — LLM THUẦN (end-to-end).

LLM đọc cả hội thoại + prompt chứa thông tin shop (prompt.md) và TỰ LÀM TẤT CẢ:
hiểu khách, viết câu trả lời, tự tính tiền, tự hỏi tên/SĐT/địa chỉ, tự gửi tin cố định, tự báo khi cần người.

KHÔNG dùng: regex, câu viết sẵn, quy trình chốt đơn của code, quay về luật khi lỗi.
Code ở đây chỉ: ghép lịch sử hội thoại → gọi Ollama (ép JSON đúng khuôn schema.TraLoi) → trả kết quả ra giao diện.
Chung với mọi phương pháp: lớp HITL — LLM báo cần người thì giao diện hiện khung cho người trả lời
(câu nháp chính là câu LLM vừa soạn).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import requests
from pydantic import ValidationError

from haiphat_core import templates as T  # chỉ dùng ký hiệu giao diện CAN_NGUOI (khung cảnh báo), không dùng câu trả lời

from .schema import TraLoi

HERE = Path(__file__).resolve().parent
SO_LUOT_NGU_CANH = 16


class LLMEngine:
    name = "llm"
    tu_tra_loi = True  # tự viết câu trả lời, không đi qua quy trình chốt đơn của code
    think = False      # qwen3 "suy nghĩ" trước khi trả lời (chính xác hơn khi tính toán, chậm hơn nhiều)

    def __init__(self, model: str | None = None, url: str | None = None):
        self.model = model or os.environ.get("OLLAMA_MODEL", "qwen3:1.7b")
        self.url = (url or os.environ.get("OLLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.phuong_phap = f"LLM thuần {self.model}: prompt chứa thông tin shop, LLM tự hiểu + tự trả lời"
        self.prompt = nap_prompt()
        self.schema = TraLoi.model_json_schema()

    def _messages(self, log: list[dict]) -> list[dict]:
        msgs = [{"role": "system", "content": self.prompt}]
        for m in log[-SO_LUOT_NGU_CANH:]:
            if m["role"] == "khach":
                msgs.append({"role": "user", "content": m["text"]})
            elif m["role"] == "shop":
                msgs.append({"role": "assistant", "content": m["text"]})
            elif m["role"] == "bot":
                cau = [t for t in m["text"] if not t.startswith(("⚠️", "✅"))]
                if cau:
                    msgs.append({"role": "assistant", "content": "\n\n".join(cau)})
        return msgs

    def goi(self, log: list[dict]) -> TraLoi:
        r = requests.post(f"{self.url}/api/chat", timeout=300, json={
            "model": self.model, "messages": self._messages(log), "format": self.schema,
            "stream": False, "think": self.think, "keep_alive": "30m",
            "options": {"temperature": 0, "num_ctx": 8192}})
        r.raise_for_status()
        return TraLoi.model_validate_json(r.json()["message"]["content"])

    def tra_loi(self, s, text: str) -> list[str]:
        """s = Session (log đã có tin khách mới nhất)."""
        try:
            kq = self.goi(s.log)
        except (requests.RequestException, KeyError, ValueError, ValidationError) as e:
            s.can_nguoi, s.goi_y_san = text, None
            return [f"{T.CAN_NGUOI} — LLM lỗi ({type(e).__name__}), không quay về luật.\nKhách: “{text}”"]
        self._ghi_don(s, kq)
        tin = [t.strip() for t in kq.tra_loi if t and t.strip()]
        if kq.can_nguoi or not tin:
            s.can_nguoi = text
            s.goi_y_san = "\n".join(tin) or None  # câu LLM soạn = câu nháp gợi ý cho người
            return [f"{T.CAN_NGUOI} — LLM: {kq.ly_do or 'không trả lời được'}.\nKhách: “{text}”"]
        return tin

    @staticmethod
    def _ghi_don(s, kq: TraLoi) -> None:
        """Ghi thông tin đơn LLM tự nhận ra (để hiện ở khung Đơn hàng). Số tiền là số LLM tự tính."""
        from haiphat_core.rules import Tam
        d = kq.don_hang
        o = s.order
        if d.ngang and d.cao:
            o.tams = [Tam(ngang=d.ngang, cao=d.cao, loai=d.loai_bat)]
            o.mua_bat = True
        if d.so_bo_phu_kien is not None:
            o.phu_kien = d.so_bo_phu_kien
        for f in ("ten", "sdt", "dia_chi", "ghi_chu"):
            if getattr(d, f):
                setattr(o, f, getattr(d, f))
        s.llm_tong = d.tong_tien


# để các engine khác (vd Routing sau này) gọi lại không cần đọc file
def nap_prompt() -> str:
    """Prompt thật nằm trong lõi nghiệp vụ riêng tư (haiphat_core) — xem prompt.md để biết vì sao."""
    import haiphat_core
    return (Path(haiphat_core.__file__).parent / "prompt_llm_thuan.md").read_text()


if __name__ == "__main__":  # thử nhanh: python -m chatbot.engines.llm.engine "tin khách"
    import sys

    class _S:
        log = [{"role": "khach", "text": " ".join(sys.argv[1:]) or "cao 3 ngang 4 bạt xám"}]
        can_nguoi = goi_y_san = llm_tong = None
        order = __import__("haiphat_core.rules", fromlist=["Order"]).Order()

    print(json.dumps(LLMEngine().tra_loi(_S, _S.log[-1]["text"]), ensure_ascii=False, indent=1))
