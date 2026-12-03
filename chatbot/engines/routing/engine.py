"""Phương pháp 3 — ROUTING (phân luồng): luật trước, chỉ gọi LLM khi luật không chắc.

    Tin khách ─► LUẬT đọc trước (0,0001 giây)
                   ├─ luật CHẮC CHẮN ─────────────► dùng kết quả luật (không gọi LLM)
                   │   (trả lời đúng câu bot đang hỏi · có kích thước/loại bạt/SĐT/FAQ/hỏi giá rõ ràng ·
                   │    xã giao · chủ đề luôn cần người → luật chuyển người luôn)
                   └─ luật KHÔNG CHẮC ────────────► hỏi LLM (engine hybrid: LLM hiểu + luật kiểm chứng)
                       (câu hỏi lạ, ≥2 từ lạ, không hiểu gì)     ├─ LLM hiểu → bot trả lời
                                                                  └─ LLM bảo cần người / bất đồng → người

Câu trả lời + tính tiền vẫn do quy trình chốt đơn chung (code) → luôn đúng.
Mục tiêu: chất lượng gần LLM ở câu khó, tốc độ gần luật ở câu dễ (chỉ ~20–30% tin phải gọi LLM).
"""
from __future__ import annotations

from haiphat_core.extractor import Extracted, extract

from ..hybrid import HybridEngine
from ..hybrid.engine import TRA_LOI_TU_DO, _tra_loi_dung_cau_hoi
from ..rules import RulesEngine


class RoutingEngine:
    name = "routing"

    def __init__(self, model: str | None = None):
        self.luat = RulesEngine()
        self.llm = HybridEngine(model=model)
        self.phuong_phap = f"Routing: luật trước, câu khó mới hỏi LLM {self.llm.model}"
        self.last_route = None
        self.dem = {"luat": 0, "llm": 0}

    def luat_chac_chan(self, ex: Extracted, cho: str | None) -> tuple[bool, str]:
        """Luật có đủ chắc để tự xử lý không? Trả (chắc?, lý do) — lý do để xem / chấm điểm."""
        if ex.chu_de_can_nguoi:
            return True, f"chủ đề luôn cần người ({ex.chu_de_can_nguoi})"
        if cho in TRA_LOI_TU_DO and not ex.la_cau_hoi:
            return True, f"đang trả lời câu bot hỏi ({cho})"
        if _tra_loi_dung_cau_hoi(ex, cho):
            return True, f"trả lời đúng câu bot hỏi ({cho})"
        if len(ex.tu_la) >= 2:
            return False, f"nhiều từ lạ ({', '.join(ex.tu_la[:4])})"
        if ex.la_cau_hoi and not ex.faq and not ex.hoi_gia and not ex.sizes:
            return False, "câu hỏi không khớp FAQ"
        if self.luat.co_tin_hieu(ex) or ex.xa_giao:
            return True, "luật hiểu rõ"
        return False, "luật không hiểu"

    # ---------------- giao diện Engine ----------------
    def hieu(self, text: str, cho: str | None = None) -> Extracted:
        ex = extract(text)
        chac, ly_do = self.luat_chac_chan(ex, cho)
        if chac:
            ex.route = "luat"
        else:
            ex = self.llm.hieu(text, cho)
            ex.route = "llm"
        ex.route_ly_do = ly_do
        self.last_route = ex.route
        self.dem[ex.route] += 1
        return ex

    def _eng(self, ex: Extracted):
        return self.llm if getattr(ex, "route", "luat") == "llm" else self.luat

    def co_tin_hieu(self, ex: Extracted) -> bool:
        return self._eng(ex).co_tin_hieu(ex)

    def chan_truoc(self, ex: Extracted, cho: str | None = None) -> str | None:
        return self._eng(ex).chan_truoc(ex, cho)

    def chan_sau(self, ex: Extracted, hieu_theo_ngu_canh: bool) -> str | None:
        return self._eng(ex).chan_sau(ex, hieu_theo_ngu_canh)

    def canh_bao(self, ex: Extracted, tra_loi_tu_do: bool) -> str | None:
        return self._eng(ex).canh_bao(ex, tra_loi_tu_do)
