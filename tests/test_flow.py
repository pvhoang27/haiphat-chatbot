"""Mô phỏng hội thoại — dựa trên các câu khách thật gõ."""
from haiphat_core import templates as T
from haiphat_core.extractor import extract
from chatbot.state import Session, lenh, tra_loi_khach


def run(*msgs):
    s = Session()
    outs = [tra_loi_khach(s, m) for m in msgs]
    return s, outs


def test_extract_kieu_khach_go():
    assert extract("4*4").sizes[0][:2] == (4, 4)
    assert extract("Kích thước 2,5x2,5").sizes[0][:2] == (2.5, 2.5)
    assert extract("ngang 3m5 cao 2m").sizes[0][:2] == (3.5, 2)
    assert extract("bat xam ngang 4 cao 3").sizes[0] == (4, 3, "bạt xám")
    assert extract("cao 3 ngang 5").sizes[0][:2] == (5, 3)
    ex = extract("Cho tôi 1 bộ màu gỗ gửi về số nhà 12 ngach 5 ngõ 34 tk 2 tt Tân Lạc huyện Tân Lạc "
                 "tỉnh Hòa Bình. Số đt 0900000001.")
    assert ex.sdt == "0900000001"
    assert ex.dia_chi.startswith("số nhà 12") and "0900000001" not in ex.dia_chi
    assert ex.mau_khong_co


def test_hoi_gia_roi_kich_thuoc_roi_loai():
    s, outs = run("Giá bao nhiêu", "4*4", "bạt xám")
    assert outs[0] == [T.GIOI_THIEU_GIA]
    assert outs[1] == [T.HOI_LOAI]                       # chưa chọn loại → không tính tiền
    assert "800.000 đồng" in outs[2][0] and outs[2][1:] == [T.TIN_1, T.TIN_2, T.LUU_Y_KY_THUAT]


def test_tron_quy_trinh_chot_don():
    s, outs = run("bạt xám ngang 4 cao 2", "ok chốt", "Nguyễn Văn A", "0900000002",
                  "xóm 2 xã An Bình huyện Phú Giáo Bình Dương", "không")
    assert outs[1] == [T.HOI_TEN]
    assert outs[2] == [T.HOI_SDT]
    assert outs[3] == [T.HOI_DIA_CHI]
    assert outs[4] == [T.HOI_GHI_CHU]
    xn = outs[5]
    assert xn[0].startswith("Tổng đơn:") and "Tổng: 520.000 đồng" in xn[0]
    assert "Ghi chú" not in xn[0] and T.LUU_Y_KY_THUAT in xn[0]
    assert xn[1:] == [T.TIN_1, T.TIN_2]
    assert s.order.ghi_chu == ""


def test_dia_chi_va_sdt_chung_mot_tin():
    s, outs = run("bat xam 2,5x2,5", "Cho tôi 1 bộ gửi về số nhà 12 ngõ 34 thị trấn Tân Lạc tỉnh Hòa Bình. "
                  "Số đt 0900000001.", "Trần Văn B", "làm khuy xung quanh cho mình nhé")
    assert s.order.sdt == "0900000001"
    assert outs[1] == [T.HOI_TEN]
    assert outs[2] == [T.HOI_GHI_CHU]
    assert "Ghi chú: Bạt xám - làm khuy xung quanh cho mình nhé" in outs[3][0]


def test_ngang_lon_hoi_chia_khi_chot():
    s, outs = run("bạt trong suốt caro ngang 10 cao 4", "lấy luôn", "không chia")
    assert "1.880.000 đồng" in outs[0][0]
    assert outs[1][0].startswith("Dạ tấm ngang 10m")
    assert outs[2] == [T.bao_gia(s.order)[0], T.TIN_1, T.TIN_2, T.LUU_Y_KY_THUAT, T.HOI_TEN] or \
        "1.640.000 đồng" in outs[2][0]


def test_chi_mua_phu_kien():
    s, outs = run("chỉ lấy 3 bộ phụ kiện thôi")
    assert "720.000 đồng" in outs[0][0]
    assert T.HOI_LOAI not in outs[0]


def test_faq_khong_reset():
    s, outs = run("bạt xám 4x2", "bao lâu thì nhận được hàng")
    assert outs[1] == [T.FAQ["giao_hang"], T.CHOT]
    assert s.order.tams[0].ngang == 4


def test_bat_trong_mo_ho():
    s, outs = run("lấy bạt trong 3x2", "đúng rồi")
    assert outs[0] == [T.HOI_XAC_NHAN_CARO]
    assert "bạt trong suốt caro" in outs[1][0]


def test_lenh():
    s, _ = run("bạt xám ngang 10 cao 4")
    assert lenh(s, "bl") == [T.BL]
    assert "8000g" in lenh(s, "kl")[0]
    assert "3200g" in lenh(s, "kl 4x2 1 bộ pk")[0]
    assert "còn thiếu" in lenh(s, "gửi sheet")[0]


def test_extract_bien_the_thuc_te():
    cases = {
        "Ngang 3.1 m chào 1.3 m": (3.1, 1.3),
        "Ngan 7m cao 2m": (7, 2),
        "ngang 3,5 m, dài 2 m": (3.5, 2),
        "9m ngang dọc xuống 1m6 bn shop": (9, 1.6),
        "2,8mx2,6m giá bao nhiêu": (2.8, 2.6),
        "4+4 ak": (4, 4),
        "2m3m 1 tâm bao nhiêu em": (2, 3),
        "4 5": (4, 5),
        "Ngag 4 dai 5": (4, 5),
        "5 m ngang\n4 m cao": (5, 4),
        "ngang 2m2 doc 1m8 bn": (2.2, 1.8),
        "Bạt giống vậy ngang 3 dài 5,5m mua về lắp xài ngay già bn": (3, 5.5),
    }
    for text, want in cases.items():
        ex = extract(text)
        assert ex.sizes and ex.sizes[0][:2] == want, (text, ex.sizes)
    assert extract("Dài 3m6. Rộng 2m1. A cần 3 tấm như vậy. Giá sao e").so_tam == 3
    assert "phu_kien" in extract("có tay quay không anh ơi").faq
    assert "chia_bo" in extract("Ủa e thấy tách đôi 3m3 là sao shop").faq
    assert "ong" in extract("Mình lấy thanh trên phi 60 và thanh dưới phi 21 nhé").faq


# ---------- gặp câu khó → dừng lại hỏi người thật, không bịa ----------
def _hoi_nguoi(out):
    return out[0].startswith(T.CAN_NGUOI) and out[1] == T.GIU_KHACH


def test_cau_kho_thi_hoi_nguoi_va_khong_di_tiep():
    s, outs = run("bạt xám 4x2", "Nhất trí cho xem hàng ưng thì lấy ko ưng trả lại có đc ko?")
    assert _hoi_nguoi(outs[1])
    assert not s.chot                       # "nhất trí" trong câu hỏi không được coi là chốt
    assert s.can_nguoi.startswith("Nhất trí")
    for msg in ["có xuất hóa đơn VAT không", "Thế bán mỗi bạt thôi à?",
                "bộ này chịu tải ngang 4m ko dc dai ko anh", "Nha minh cũng xai bát dc 2 mùa mưa nó rã hết"]:
        s, outs = run(msg)
        assert _hoi_nguoi(outs[0]), msg
        assert not s.order.tams, msg       # không lấy "ngang 4m" trong câu hỏi về chịu tải


def test_cau_binh_thuong_khong_chuyen_nguoi():
    for msg in ["Giá bao nhiêu", "bạt xám ngang 4 cao 2", "bao lâu thì nhận được hàng", "4*4",
                "Tư vấn bạt cuốn che nắng mưa", "bạt xám được không?"]:
        s, outs = run(msg)
        assert not outs[0][0].startswith(T.CAN_NGUOI), msg
    s, outs = run("Để tôi xem đã.")
    assert outs[0] == [T.XA_GIAO]


def test_shop_tra_loi_va_day_bot(tmp_path, monkeypatch):
    from chatbot import knowledge
    from chatbot.state import shop_tra_loi
    monkeypatch.setattr(knowledge, "FILE", tmp_path / "learned.jsonl")
    s, outs = run("có xuất hóa đơn VAT không")
    out = shop_tra_loi(s, "Dạ bên em chưa xuất được hóa đơn VAT ạ", day=True, khach="A")
    assert out[0].startswith("✅") and s.can_nguoi is None
    assert knowledge.all_items()[0]["q"] == "có xuất hóa đơn VAT không"
    # sau khi người trả lời, hội thoại chạy tiếp bình thường
    assert "560.000 đồng" in tra_loi_khach(s, "bạt xám 4x4")[0]


def test_chon_engine():
    import pytest
    from chatbot.engines import get_engine
    assert get_engine("rules").name == "rules"
    with pytest.raises(ValueError):
        get_engine("khong-co")


def test_llm_sua_mau_thuan():
    """Lớp sửa đầu ra LLM (không cần chạy Ollama)."""
    from chatbot.engines.hybrid.engine import HybridEngine
    from chatbot.engines.hybrid.schema import HieuTin
    sua = HybridEngine.sua_mau_thuan
    # "Tư vấn bạt cuốn…" model xếp nhầm "hỏi thông tin" không FAQ → là hỏi giá, không cần người
    h = sua(HieuTin(y_dinh="hoi_thong_tin_san_pham", can_nguoi=False, ly_do="x"), extract("Tư vấn bạt cuốn che nắng mưa"))
    assert h.y_dinh == "hoi_gia" and not h.can_nguoi
    # hỏi thông tin lạ, không FAQ, không hỏi giá → cần người
    h = sua(HieuTin(y_dinh="hoi_thong_tin_san_pham", can_nguoi=False, ly_do="x"), extract("bạt này có chống cháy không"))
    assert h.can_nguoi
    # xã giao không bao giờ cần người; kích thước lặp bị gộp
    h = sua(HieuTin(y_dinh="xa_giao", can_nguoi=True, ly_do="x",
                    kich_thuoc=[{"ngang": 9, "cao": 1.6}, {"ngang": 9, "cao": 1.6, "so_tam": 2}]), extract("ok"))
    assert not h.can_nguoi and len(h.kich_thuoc) == 1


def test_loi_luat_do_llm_phat_hien():
    """Các lỗi phương pháp luật lộ ra khi so với LLM trên Kaggle (v0.2)."""
    assert extract("cao3mx10m dài giá bao nhiều").sizes[0][:2] == (10, 3)      # không đọc ngược chiều
    assert extract("Ngang 2.5m ca0 2,5m").sizes[0][:2] == (2.5, 2.5)           # gõ 0 thay o
    assert extract("cao 5 m rộng 3 m rưỡi").sizes[0][:2] == (3.5, 5)            # "rưỡi" = ,5
    for msg in ["Có giảm giá không", "Ngang 8m, cao 3m có giảm giá dùng thử ko",
                "Nhận hàng kiểm tra rồi thanh toán đúng không", "có bảo hành không shop"]:
        s, outs = run(msg)
        assert _hoi_nguoi(outs[0]), msg
    s, outs = run("Tính bao nhiêu 1 m vuông")
    assert outs[0] == [T.GIOI_THIEU_GIA]


# ---------- phương pháp 2: LLM thuần (giả lập Ollama, không cần chạy model) ----------
class _FakeResp:
    def __init__(self, payload):
        self.payload = payload
    def raise_for_status(self):
        pass
    def json(self):
        import json as _j
        return {"message": {"content": _j.dumps(self.payload, ensure_ascii=False)}}


def test_llm_thuan_tu_tra_loi_khong_dung_luat(monkeypatch):
    from chatbot.engines.llm import engine as E
    goi = []
    def fake_post(url, json, timeout):
        goi.append(json)
        return _FakeResp({"tra_loi": ["Dạ bạt xám ngang 4m x cao 3m = 12m² ạ. Tổng: 660.000 đồng."],
                          "can_nguoi": False, "ly_do": "",
                          "don_hang": {"loai_bat": "bạt xám", "ngang": 4, "cao": 3, "tong_tien": 660000}})
    monkeypatch.setattr(E.requests, "post", fake_post)
    s = Session()
    out = tra_loi_khach(s, "cao 3 ngang 4 xám", E.LLMEngine())
    assert out == ["Dạ bạt xám ngang 4m x cao 3m = 12m² ạ. Tổng: 660.000 đồng."]   # đúng câu LLM viết
    assert goi[0]["messages"][0]["role"] == "system" and goi[0]["messages"][-1]["content"] == "cao 3 ngang 4 xám"
    assert s.llm_tong == 660000 and s.order.tams[0].ngang == 4


def test_llm_thuan_can_nguoi_va_loi_khong_quay_ve_luat(monkeypatch):
    from chatbot.engines.llm import engine as E
    monkeypatch.setattr(E.requests, "post", lambda url, json, timeout: _FakeResp(
        {"tra_loi": ["Dạ em xin phép kiểm tra lại rồi báo anh/chị ạ."], "can_nguoi": True, "ly_do": "hỏi giảm giá"}))
    s = Session()
    out = tra_loi_khach(s, "bớt chút đi em", E.LLMEngine())
    assert out[0].startswith(T.CAN_NGUOI) and "hỏi giảm giá" in out[0]
    assert s.goi_y_san == "Dạ em xin phép kiểm tra lại rồi báo anh/chị ạ."      # câu nháp cho người
    def hong(*a, **k):
        raise E.requests.ConnectionError("ollama tắt")
    monkeypatch.setattr(E.requests, "post", hong)
    s = Session()
    out = tra_loi_khach(s, "Giá bao nhiêu", E.LLMEngine())                    # luật trả lời được câu này,
    assert out[0].startswith(T.CAN_NGUOI) and "không quay về luật" in out[0]  # nhưng LLM thuần KHÔNG dùng luật
