"""Structured Output của LLM thuần: LLM tự viết câu trả lời + tự ghi nhận đơn hàng + tự báo cần người."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DonHang(BaseModel):
    loai_bat: Literal["bạt xám", "bạt trong suốt caro"] | None = None
    ngang: float | None = None
    cao: float | None = None
    so_bo_phu_kien: int | None = None
    ten: str | None = None
    sdt: str | None = None
    dia_chi: str | None = None
    ghi_chu: str | None = None
    tong_tien: int | None = Field(default=None, description="tổng tiền LLM đã báo (đồng)")


class TraLoi(BaseModel):
    tra_loi: list[str] = Field(description="các tin nhắn gửi khách, theo thứ tự")
    can_nguoi: bool
    ly_do: str = Field(default="", description="lý do cần người, ngắn gọn")
    don_hang: DonHang = Field(default_factory=DonHang)
