"""Phương pháp 4 — RAG (Retrieval-Augmented Generation: tìm tài liệu rồi mới sinh câu trả lời).

Khác phương pháp 2 (LLM thuần) đúng MỘT chỗ: prompt.
- PP2: prompt cố định = bản TÓM TẮT thông tin shop (~4.400 ký tự), mọi tin đều dùng chung.
- PP4: prompt = phần chung ngắn (cách nói + cách dùng tài liệu + khuôn JSON, haiphat_core/prompt_rag.md)
       + các ĐOẠN TÀI LIỆU ĐẦY ĐỦ (~75.000 ký tự, 56 mục) được TÌM RA cho riêng tin khách này (kho.py).
Còn lại giữ nguyên PP2: LLM tự hiểu + tự trả lời + tự tính tiền, ép JSON (schema.TraLoi), không dùng luật,
HITL khi LLM báo cần người / lỗi.
"""
from __future__ import annotations

from pathlib import Path

from ..llm.engine import SO_LUOT_NGU_CANH, LLMEngine
from .kho import Kho


def nap_prompt_rag() -> str:
    import haiphat_core
    return (Path(haiphat_core.__file__).parent / "prompt_rag.md").read_text()


def cau_tim(log: list[dict]) -> str:
    """Câu dùng để tìm tài liệu: 2 tin khách gần nhất + câu bot/shop vừa nói trước đó
    (khách trả lời "xám" thì phải biết bot vừa hỏi loại bạt)."""
    khach = [m["text"] for m in log if m["role"] == "khach"][-2:]
    truoc = next((m for m in reversed(log[:-1]) if m["role"] in ("bot", "shop")), None)
    tin_truoc = ""
    if truoc:
        t = truoc["text"]
        tin_truoc = " ".join(x for x in t if not x.startswith(("⚠️", "✅"))) if isinstance(t, list) else t
    return "\n".join([tin_truoc[:300], *khach]).strip()


class RAGEngine(LLMEngine):
    name = "rag"

    def __init__(self, model: str | None = None, url: str | None = None):
        super().__init__(model, url)
        self.phuong_phap = (f"RAG {self.model}: tìm đoạn tài liệu shop liên quan (BM25 + embedding) "
                            "→ đưa vào prompt → LLM tự trả lời")
        self.prompt = nap_prompt_rag()
        self.kho = Kho(url=self.url)
        self.doan_vua_tim: list = []  # để xem / chấm: lần gọi gần nhất đã lấy những mục nào

    def _messages(self, log: list[dict]) -> list[dict]:
        self.doan_vua_tim = self.kho.tim(cau_tim(log[-SO_LUOT_NGU_CANH:]))
        tai_lieu = "\n\n".join(d.noi_dung for d in self.doan_vua_tim)
        msgs = super()._messages(log)
        msgs[0] = {"role": "system", "content": f"{self.prompt}\n\n# ĐOẠN TÀI LIỆU NỘI BỘ\n{tai_lieu}"}
        return msgs


if __name__ == "__main__":  # thử nhanh: python -m chatbot.engines.rag.engine "tin khách"
    import json
    import sys

    class _S:
        log = [{"role": "khach", "text": " ".join(sys.argv[1:]) or "cao 3 ngang 4 bạt xám"}]
        can_nguoi = goi_y_san = llm_tong = None
        order = __import__("haiphat_core.rules", fromlist=["Order"]).Order()

    e = RAGEngine()
    kq = e.tra_loi(_S, _S.log[-1]["text"])
    print("Mục tài liệu đã dùng:", [d.ten for d in e.doan_vua_tim])
    print(json.dumps(kq, ensure_ascii=False, indent=1))
