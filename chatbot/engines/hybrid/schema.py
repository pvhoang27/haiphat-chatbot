"""Structured Output — khuôn JSON LLM bắt buộc phải trả về.

Pydantic → JSON Schema → truyền vào Ollama (`format=`) để model chỉ sinh JSON đúng khuôn,
rồi Pydantic kiểm tra lại lần nữa (sai khuôn → coi như LLM lỗi → fallback).
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Y_DINH = Literal[
    "hoi_gia",                 # hỏi giá / xin tư vấn chung
    "gui_kich_thuoc",          # gửi số đo
    "chon_loai_bat",           # chọn bạt xám / trong suốt caro
    "chot_don",                # đồng ý mua
    "gui_thong_tin_nhan_hang", # tên / SĐT / địa chỉ
    "hoi_thong_tin_san_pham",  # câu hỏi CÓ trong danh sách FAQ
    "hoi_ngoai_pham_vi",       # câu hỏi KHÔNG có thông tin chính thức → cần người
    "phan_nan",                # phàn nàn, khiếu nại
    "xa_giao",                 # chào, cảm ơn, để xem đã…
    "khac",
]

FAQ = Literal["mau", "ship", "giao_hang", "do_ben", "do_day", "chat_luong", "nang", "phu_kien", "chia_bo",
              "cach_lap", "day_keo", "ong", "dai_ly", "hotline"]


class KichThuoc(BaseModel):
    ngang: float = Field(description="chiều ngang (m)")
    cao: float = Field(description="chiều cao (m)")
    so_tam: int = Field(default=1, description="số tấm cùng kích thước")


class HieuTin(BaseModel):
    y_dinh: Y_DINH
    faq: list[FAQ] = Field(default_factory=list, description="các câu hỏi thường gặp khách đang hỏi")
    kich_thuoc: list[KichThuoc] = Field(default_factory=list)
    loai_bat: Literal["xam", "caro"] | None = None
    can_nguoi: bool = Field(description="true nếu bot KHÔNG có thông tin chính thức để trả lời → người thật xử lý")
    ly_do: str = Field(description="lý do ngắn gọn (≤ 15 từ)")
