"""Phương pháp 4 — RAG (Retrieval-Augmented Generation: tìm tài liệu rồi mới sinh câu trả lời).

10 bước, theo 2 giai đoạn:
  GIAI ĐOẠN 1 — INDEXING (indexing.py): 1 Load · 2 Clean · 3 Chunking · 4 Embedding · 5 Store (ChromaDB)
  GIAI ĐOẠN 2 — RETRIEVAL & GENERATION:
    6  User Query      — cau_tim(): tin khách mới nhất + câu bot vừa nói               (file này)
    7  Query Embedding — câu tìm → vector bge-m3                                       (retrieval.py)
    8  Retrieval       — mục cố định (Giá, Quy trình) + hybrid: vector ChromaDB + BM25, RRF (retrieval.py)
    9  Augmentation    — ghép prompt_rag.md + các đoạn tìm được + hội thoại             (file này)
    10 Generation      — LLM (Ollama) sinh JSON TraLoi                                  (kế thừa LLMEngine)

Khác phương pháp 2 (LLM thuần) đúng MỘT chỗ: prompt.
- PP2: prompt cố định = bản TÓM TẮT thông tin shop (~4.400 ký tự), mọi tin đều dùng chung.
- PP4: prompt = phần chung ngắn (haiphat_core/prompt_rag.md) + các ĐOẠN TÀI LIỆU ĐẦY ĐỦ tìm ra cho riêng tin này.
Còn lại giữ nguyên PP2: LLM tự hiểu + tự trả lời + tự tính tiền, ép JSON (schema.TraLoi), không dùng luật,
HITL khi LLM báo cần người / lỗi.
"""
from __future__ import annotations

import os
from pathlib import Path

from ..llm.engine import SO_LUOT_NGU_CANH, LLMEngine
from .retrieval import TimKiem


def nap_prompt_rag() -> str:
    import haiphat_core
    return (Path(haiphat_core.__file__).parent / "prompt_rag.md").read_text()


def cau_tim(log: list[dict]) -> str:
    """Bước 6 — User Query. Câu dùng để tìm tài liệu = tin khách MỚI NHẤT + câu bot/shop vừa nói ngay trước
    (khách trả lời "xám" thì phải biết bot vừa hỏi loại bạt). Không ghép tin khách cũ hơn: ý định cũ
    ("tôi cần mua bạt") sẽ kéo sai mục vào lượt sau."""
    khach = next((m["text"] for m in reversed(log) if m["role"] == "khach"), "")
    truoc = next((m for m in reversed(log[:-1]) if m["role"] in ("bot", "shop")), None)
    tin_truoc = ""
    if truoc:
        t = truoc["text"]
        tin_truoc = " ".join(x for x in t if not x.startswith(("⚠️", "✅"))) if isinstance(t, list) else t
    return "\n".join([tin_truoc[-200:], khach]).strip()


class RAGEngine(LLMEngine):
    name = "rag"

    def __init__(self, model: str | None = None, url: str | None = None):
        super().__init__(model, url)
        self.phuong_phap = (f"RAG {self.model}: tìm đoạn tài liệu shop liên quan (BM25 + embedding) "
                            "→ đưa vào prompt → LLM tự trả lời")
        self.prompt = nap_prompt_rag()
        self.think = os.environ.get("RAG_THINK", "0") == "1"  # bật: RAG_THINK=1
        self.tim_kiem = TimKiem()
        self.doan_vua_tim: list = []  # để xem / chấm: lần gọi gần nhất đã lấy những mục nào

    def _messages(self, log: list[dict]) -> list[dict]:
        """Bước 6 → 7 → 8 → 9. Bước 10 (gọi LLM với các message này) là LLMEngine.goi()."""
        self.doan_vua_tim = self.tim_kiem.tim(cau_tim(log[-SO_LUOT_NGU_CANH:]))
        tai_lieu = "\n\n".join(d.noi_dung for d in self.doan_vua_tim)
        msgs = super()._messages(log)
        # tài liệu đặt GIỮA prompt, phần NHIỆM VỤ ở CUỐI (model nhỏ nhớ phần cuối tốt hơn khi prompt dài)
        msgs[0] = {"role": "system", "content": self.prompt.replace("{TAI_LIEU}", tai_lieu)}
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
