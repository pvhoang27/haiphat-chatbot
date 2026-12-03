"""Giao diện chung cho mọi phương pháp "hiểu tin khách".

Mỗi phương pháp (thuần luật, LLM, RAG…) là 1 engine riêng trong thư mục này, cùng trả về `Extracted`
và cùng quyết định "có cần người thật không". Quy trình chốt đơn (state.py) dùng chung, không đổi.
"""
from __future__ import annotations

from typing import Protocol

from haiphat_core.extractor import Extracted


class Engine(Protocol):
    name: str          # tên ngắn, dùng trong .env: CHATBOT_ENGINE=<name>
    phuong_phap: str   # mô tả phương pháp (hiện trên giao diện / báo cáo đánh giá)

    def hieu(self, text: str, cho: str | None = None) -> Extracted:
        """Đọc tin khách → thông tin có cấu trúc (kích thước, loại bạt, SĐT, ý định, FAQ…).
        `cho` = bot đang chờ khách trả lời gì (loai/kich_thuoc/ten/…), engine nào không cần thì bỏ qua."""

    def co_tin_hieu(self, ex: Extracted) -> bool:
        """Tin có ít nhất một thông tin bot hiểu chắc chắn."""

    def chan_truoc(self, ex: Extracted, cho: str | None = None) -> str | None:
        """Trước khi xét ngữ cảnh: trả lý do nếu phải dừng hỏi người (vd câu hỏi ngoài phạm vi).
        `cho` = bot đang chờ khách trả lời gì (ten/dia_chi/ghi_chu…), để không chặn nhầm câu trả lời tự do."""

    def chan_sau(self, ex: Extracted, hieu_theo_ngu_canh: bool) -> str | None:
        """Sau khi xét ngữ cảnh: trả lý do nếu bot vẫn không hiểu tin."""

    def canh_bao(self, ex: Extracted, tra_loi_tu_do: bool) -> str | None:
        """Vẫn soạn được nhưng nên để người đọc lại → trả nội dung cảnh báo."""
