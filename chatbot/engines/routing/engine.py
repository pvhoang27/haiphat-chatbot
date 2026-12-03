"""Phương pháp 3 — ROUTING (phân luồng) = Phương pháp 1 (Luật) + Phương pháp 2 (LLM thuần) + cửa phân luồng.

    Tin khách ─► LUẬT đọc trước (0,0001 giây)
                   ├─ luật CHẮC CHẮN ───────► PHƯƠNG PHÁP 1: quy trình chốt đơn + câu viết sẵn (tiền luôn đúng)
                   │   (trả lời đúng câu bot đang hỏi · kích thước / loại bạt / SĐT / FAQ / hỏi giá rõ ràng · xã giao ·
                   │    chủ đề luôn cần người → luật chuyển người luôn)
                   └─ luật KHÔNG CHẮC ──────► PHƯƠNG PHÁP 2: LLM thuần đọc cả hội thoại, tự viết câu trả lời
                       (câu hỏi lạ, ≥ 2 từ lạ,            ├─ LLM trả lời được → gửi
                        không hiểu gì)                    └─ LLM bảo cần người → ⚠️ người (câu LLM soạn = câu nháp)

Không có logic riêng ngoài `luat_chac_chan()` (cửa phân luồng) — hai nhánh dùng nguyên phương pháp 1 và 2.
"""
from __future__ import annotations

from haiphat_core.extractor import Extracted, extract

from ..llm import LLMEngine
from ..rules import RulesEngine

TRA_LOI_TU_DO = ("ten", "sdt", "dia_chi", "ghi_chu")


def tra_loi_dung_cau_hoi(ex: Extracted, cho: str | None) -> bool:
    """Tin khách trả lời đúng câu bot đang chờ (theo luật) → luật xử lý được."""
    return bool(
        (cho in ("loai", "xac_nhan_caro") and (ex.loai or ex.dong_y))
        or (cho == "kich_thuoc" and (ex.sizes or ex.ngang is not None or ex.cao is not None))
        or (cho == "chia" and (ex.chia is not None or ex.dong_y))
        or (cho == "so_pk" and ex.phu_kien is not None)
    )


class RoutingEngine:
    name = "routing"
    tu_tra_loi = True  # tự quyết định đi nhánh nào cho từng tin

    def __init__(self, model: str | None = None):
        self.luat = RulesEngine()
        self.llm = LLMEngine(model=model)
        self.phuong_phap = f"Routing: luật trước, câu khó → LLM thuần {self.llm.model}"
        self.last_route = None
        self.dem = {"luat": 0, "llm": 0}

    def luat_chac_chan(self, ex: Extracted, cho: str | None) -> tuple[bool, str]:
        """CỬA PHÂN LUỒNG: luật có đủ chắc để tự xử lý tin này không? Trả (chắc?, lý do)."""
        if ex.chu_de_can_nguoi:
            return True, f"chủ đề luôn cần người ({ex.chu_de_can_nguoi})"
        if cho in TRA_LOI_TU_DO and not ex.la_cau_hoi:
            return True, f"đang trả lời câu bot hỏi ({cho})"
        if tra_loi_dung_cau_hoi(ex, cho):
            return True, f"trả lời đúng câu bot hỏi ({cho})"
        if len(ex.tu_la) >= 2:
            return False, f"nhiều từ lạ ({', '.join(ex.tu_la[:4])})"
        if ex.la_cau_hoi and not ex.faq and not ex.hoi_gia and not ex.sizes:
            return False, "câu hỏi không khớp FAQ"
        if self.luat.co_tin_hieu(ex) or ex.xa_giao:
            return True, "luật hiểu rõ"
        return False, "luật không hiểu"

    def tra_loi(self, s, text: str) -> list[str]:
        """s = Session (log đã có tin khách mới nhất)."""
        from ...state import _xu_ly  # quy trình chốt đơn chung (import trong hàm để tránh import vòng)
        chac, ly_do = self.luat_chac_chan(extract(text), s.cho)
        self.last_route = "luat" if chac else "llm"
        self.last_ly_do = ly_do
        self.dem[self.last_route] += 1
        if chac:
            return _xu_ly(s, text, self.luat)             # nguyên phương pháp 1
        return self.llm.tra_loi(s, text)                # nguyên phương pháp 2
