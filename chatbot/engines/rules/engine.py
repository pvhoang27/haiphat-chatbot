"""Phương pháp 1 — THUẦN LUẬT (v0.1-rule-based).

Regex + vốn từ + luật if/else, không dùng LLM. Nhanh (~ms), miễn phí, chạy mọi máy, tính chắc chắn.
Điểm yếu: chỉ hiểu những gì đã được viết luật; gặp từ mới thì đoán dựa trên danh sách vốn từ gõ tay.
Dùng cho: việc dễ, lặp lại (báo giá, kích thước, thông tin nhận hàng, FAQ cố định).
"""
from __future__ import annotations

from haiphat_core.extractor import Extracted, extract


class RulesEngine:
    name = "rules"
    phuong_phap = "Thuần luật: regex + vốn từ + guardrail hỏi người thật"

    def hieu(self, text: str, cho: str | None = None) -> Extracted:
        return extract(text)

    def co_tin_hieu(self, ex: Extracted) -> bool:
        return bool(ex.sizes or ex.ngang is not None or ex.cao is not None or ex.loai or ex.loai_mo_ho
                    or ex.mau_khong_co or ex.faq or ex.hoi_gia or ex.sdt or ex.dia_chi or ex.chot or ex.co_anh
                    or ex.phu_kien is not None or ex.khong_bat or ex.chia is not None or ex.so_tam)

    def chan_truoc(self, ex: Extracted, cho: str | None = None) -> str | None:
        if ex.chu_de_can_nguoi and cho not in ("ten", "sdt", "dia_chi", "ghi_chu"):
            return f"khách hỏi về {ex.chu_de_can_nguoi} — shop chưa có chính sách chính thức cho bot"
        # câu hỏi không khớp FAQ, và (có ≥2 từ lạ hoặc không hiểu gì) → ngoài phạm vi
        if ex.la_cau_hoi and not ex.faq and (len(ex.tu_la) >= 2 or not self.co_tin_hieu(ex)):
            return "khách hỏi câu bot chưa có câu trả lời chính thức"
        return None

    def chan_sau(self, ex: Extracted, hieu_theo_ngu_canh: bool) -> str | None:
        if not self.co_tin_hieu(ex) and not hieu_theo_ngu_canh:
            return "bot không hiểu tin này"
        return None

    def canh_bao(self, ex: Extracted, tra_loi_tu_do: bool) -> str | None:
        if len(ex.tu_la) >= 3 and not tra_loi_tu_do:
            return f"tin có phần bot chưa hiểu ({', '.join(ex.tu_la[:6])}). Đọc lại tin khách trước khi gửi."
        return None
