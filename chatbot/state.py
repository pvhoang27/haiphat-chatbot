"""Máy trạng thái hội thoại: nhận tin khách → cập nhật đơn → soạn câu trả lời.

Mỗi khách 1 `Session`. Phần "hiểu tin khách + có cần người không" do engine đảm nhiệm (chatbot/engines/,
chọn bằng CHATBOT_ENGINE). Phần quy trình chốt đơn ở đây dùng chung cho mọi phương pháp.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field

from haiphat_core import rules as R
from haiphat_core import sheet
from haiphat_core import templates as T
from haiphat_core.extractor import Extracted, bo_dau, extract, llm_contact
from haiphat_core.rules import Order, Tam

from .engines import get_engine


@dataclass
class Session:
    order: Order = field(default_factory=Order)
    cho: str | None = None              # đang chờ khách trả lời: kich_thuoc/loai/xac_nhan_caro/so_pk/chia/ten/sdt/dia_chi/ghi_chu
    da_bao_gia: str | None = None       # chữ ký đơn lúc báo giá gần nhất
    chot: bool = False
    da_xac_nhan: bool = False
    da_gui_sheet: bool = False
    tmp_ngang: float | None = None      # khách mới nói 1 chiều
    tmp_cao: float | None = None
    tmp_loai: str | None = None         # loại bạt khách nói trước khi có kích thước
    mo_ho: bool = False                 # khách nói "bạt trong" chưa rõ
    can_nguoi: str | None = None        # tin khách đang chờ người thật trả lời
    goi_y_san: str | None = None        # câu nháp có sẵn cho người (LLM thuần đã soạn khi báo cần người)
    llm_tong: int | None = None         # tổng tiền LLM thuần tự tính (để đối chiếu)
    log: list[dict] = field(default_factory=list)

    # ---- lưu / đọc ----
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Session":
        o = d.get("order", {})
        order = Order(**{**o, "tams": [Tam(**t) for t in o.get("tams", [])]})
        return cls(**{**d, "order": order})


def _chu_ky(o: Order) -> str:
    return json.dumps([[asdict(t) for t in o.tams], o.mua_bat, o.phu_kien, o.giam_con], sort_keys=True)


# ============ tin của KHÁCH ============
def tra_loi_khach(s: Session, text: str, engine=None) -> list[str]:
    s.log.append({"role": "khach", "text": text})
    eng = engine or get_engine()
    if getattr(eng, "tu_tra_loi", False):  # LLM thuần: tự trả lời, không đi qua quy trình chốt đơn của code
        out = eng.tra_loi(s, text)
        s.log.append({"role": "bot", "text": out})
        return out
    out = _xu_ly(s, text, eng)
    s.log.append({"role": "bot", "text": out})
    return out


def _xu_ly(s: Session, text: str, eng) -> list[str]:
    ex = eng.hieu(text, s.cho)
    raw = text.strip()

    # 1) Câu hỏi bot không có câu trả lời chính thức → dừng, hỏi người (không bịa, không đi tiếp)
    if ly_do := eng.chan_truoc(ex, s.cho):
        return _hoi_nguoi(s, raw, ly_do)

    if s.da_xac_nhan:
        faq = [T.FAQ[k] for k in ex.faq]
        if ex.sizes or ex.loai or ex.phu_kien is not None:
            return faq + [T.GOI_HOTLINE]  # đổi sau khi đã xác nhận → hotline (MỤC 25)
        if not faq and not ex.xa_giao and not eng.co_tin_hieu(ex):
            return _hoi_nguoi(s, raw, "khách nhắn sau khi đã lên đơn, bot không hiểu ý")
        return faq or [T.DA_LEN_DON]

    cho_truoc = s.cho
    truoc = _snapshot(s, ex)
    _dien_theo_ngu_canh(s, ex, raw)
    hieu_theo_ngu_canh = _snapshot(s, ex) != truoc

    # 2) Tin không phải câu hỏi nhưng bot không hiểu gì (phàn nàn, kể chuyện…) → hỏi người
    if ly_do := eng.chan_sau(ex, hieu_theo_ngu_canh):
        if ex.xa_giao:
            return [T.XA_GIAO]
        return _hoi_nguoi(s, raw, ly_do)

    _ap_dung(s, ex)

    out: list[str] = []
    # 3) Hiểu được phần chính nhưng còn nhiều chữ lạ → vẫn soạn, kèm cảnh báo để người đọc lại
    tra_loi_tu_do = hieu_theo_ngu_canh and cho_truoc in ("ten", "dia_chi", "ghi_chu")
    if canh_bao := eng.canh_bao(ex, tra_loi_tu_do):
        out.append(f"{T.KIEM_TRA} — {canh_bao}")
    if ex.mau_khong_co:
        out.append("Dạ bên em chỉ có 2 loại: bạt xám và bạt trong suốt caro thôi ạ.")
    for k in ex.faq:
        if k == "mau" and (ex.mau_khong_co or ex.loai):
            continue  # khách đã chọn màu → không hỏi lại
        out.append(T.FAQ[k])
    out += _buoc_tiep(s, ex, co_faq=bool(out))
    return _dedup(out)


def _snapshot(s: Session, ex: Extracted) -> str:
    return json.dumps([asdict(s.order), asdict(ex)], sort_keys=True, ensure_ascii=False, default=str)


def _hoi_nguoi(s: Session, raw: str, ly_do: str) -> list[str]:
    """Dừng lại: không trả lời thay, không đi tiếp quy trình. Đưa câu giữ khách để người kịp trả lời."""
    s.can_nguoi = raw
    return [f"{T.CAN_NGUOI} — {ly_do}.\nKhách: “{raw}”\n→ Bạn trả lời khách, rồi dán câu trả lời vào ô và bấm "
            f"“Shop trả lời” (tick “Dạy bot” để lần sau bot gợi ý).", T.GIU_KHACH]


def shop_tra_loi(s: Session, text: str, day: bool = False, khach: str = "") -> list[str]:
    """Nhân viên trả lời câu khó. day=True → lưu vào kho câu đã học (dùng cho RAG)."""
    from . import knowledge
    s.log.append({"role": "shop", "text": text})
    q = s.can_nguoi
    s.can_nguoi = s.goi_y_san = None
    if day and q:
        knowledge.add(q, text, khach)
        out = [f"✅ Đã dạy bot: “{q[:60]}” → câu trả lời của bạn."]
    elif day:
        out = ["Không có câu hỏi nào đang chờ — chưa lưu."]
    else:
        out = []
    s.log.append({"role": "bot", "text": out})
    return out


def bo_qua_can_nguoi(s: Session) -> list[str]:
    """Bot chuyển người nhầm → xoá cờ, hội thoại chạy tiếp."""
    s.can_nguoi = s.goi_y_san = None
    s.log.append({"role": "lenh", "text": "bỏ qua — bot chuyển người nhầm"})
    return []


def _dedup(msgs: list[str]) -> list[str]:
    seen, res = set(), []
    for m in msgs:
        if m not in seen:
            seen.add(m)
            res.append(m)
    return res


def _dien_theo_ngu_canh(s: Session, ex: Extracted, raw: str) -> None:
    """Hiểu câu trả lời ngắn dựa trên câu hỏi vừa hỏi."""
    o, cho = s.order, s.cho
    a = bo_dau(raw.lower())
    if cho == "kich_thuoc" and not ex.sizes:
        nums = re.findall(r"\d+(?:[.,]\d+)?", a)
        if len(nums) == 1 and (ex.ngang is None and ex.cao is None):
            v = float(nums[0].replace(",", "."))
            if s.tmp_ngang is not None:
                ex.cao = v
            elif s.tmp_cao is not None:
                ex.ngang = v
    if cho == "xac_nhan_caro" and ex.dong_y and not ex.loai:
        ex.loai = R.BAT_CARO
    if cho == "so_pk" and ex.phu_kien is None:
        m = re.search(r"\d+", a)
        if m:
            ex.phu_kien = int(m.group())
    if cho == "chia" and ex.chia is None:
        if re.search(r"\b(2|hai)\b", a) or ex.dong_y:
            ex.chia = True
        elif re.search(r"\b(1|mot)\b|nguyen|khong", a):
            ex.chia = False
    if cho == "ten" and not ex.ten and not ex.sdt and not ex.dia_chi and len(raw.split()) <= 6:
        ex.ten = raw.strip(" .,")
    if cho == "dia_chi" and not ex.dia_chi and len(raw) > 5:
        ex.dia_chi = re.sub(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){8,10}(?!\d)", "", raw).strip(" .,;\n") or None
    if cho in ("ten", "sdt", "dia_chi", None) and ex.sdt and (not ex.ten or not ex.dia_chi):
        llm = llm_contact(raw)
        ex.ten = ex.ten or llm.get("ten")
        ex.dia_chi = ex.dia_chi or llm.get("dia_chi")
    if cho == "ghi_chu":
        if ex.phu_dinh:
            s.order.ghi_chu = ""
        elif not (ex.sizes or ex.faq or ex.sdt):
            s.order.ghi_chu = raw


def _ap_dung(s: Session, ex: Extracted) -> None:
    o = s.order
    if ex.khong_bat:
        o.mua_bat = False
        o.tams = []
    # kích thước
    if ex.sizes:
        new = []
        for n, c, loai in ex.sizes:
            new.append(Tam(ngang=n, cao=c, loai=loai or ex.loai))
        if ex.so_tam and len(new) == 1:
            new[0].qty = ex.so_tam
        o.tams = (o.tams + new) if (ex.them and o.tams) else new
        o.mua_bat = True
        s.tmp_ngang = None
        s.tmp_cao = None
    elif ex.ngang is not None or ex.cao is not None:
        n = ex.ngang if ex.ngang is not None else s.tmp_ngang
        c = ex.cao if ex.cao is not None else s.tmp_cao
        if n is not None and c is not None:
            o.tams = [Tam(ngang=n, cao=c, loai=ex.loai)]
            o.mua_bat = True
            s.tmp_ngang = None
            s.tmp_cao = None
        else:
            s.tmp_ngang, s.tmp_cao = n, c
    elif ex.so_tam and len(o.tams) == 1:
        o.tams[0].qty = ex.so_tam
    # loại bạt: áp cho tấm chưa có loại; nếu chỉ 1 loại trong đơn mà khách đổi → đổi hết (MỤC 25)
    if ex.loai and not ex.sizes:
        if len({t.loai for t in o.tams if t.loai}) <= 1:
            for t in o.tams:
                t.loai = ex.loai
        else:
            for t in o.tams:
                t.loai = t.loai or ex.loai
        s.tmp_loai = ex.loai
    if ex.loai and not o.tams:
        s.tmp_loai = ex.loai
    for t in o.tams:
        if t.loai is None and s.tmp_loai:
            t.loai = s.tmp_loai
    if ex.loai_mo_ho and not ex.loai:
        s.mo_ho = True
    if ex.chia is not None:
        for t in o.tams:
            if t.lon:
                t.chia = ex.chia
    if ex.phu_kien is not None:
        o.phu_kien = ex.phu_kien
    if ex.ten:
        o.ten = ex.ten
    if ex.sdt:
        o.sdt = ex.sdt
    if ex.dia_chi:
        o.dia_chi = ex.dia_chi
    if ex.chot or ex.sdt or ex.dia_chi or (ex.ten and s.cho == "ten"):
        s.chot = True


def _buoc_tiep(s: Session, ex: Extracted, co_faq: bool) -> list[str]:
    o = s.order
    # --- xác định sản phẩm ---
    if o.mua_bat is False:
        if not o.phu_kien:
            s.cho = "so_pk"
            return [T.HOI_SO_PK]
    else:
        if not o.tams:
            n, c = s.tmp_ngang, s.tmp_cao
            s.cho = "kich_thuoc"
            if n is not None:
                return [f"Dạ ngang {R.fm(n)}m, anh/chị cho em xin thêm chiều cao ạ"]
            if c is not None:
                return [f"Dạ cao {R.fm(c)}m, anh/chị cho em xin thêm chiều ngang ạ"]
            if ex.co_anh:
                return [T.HOI_KICH_THUOC]
            if co_faq and not ex.hoi_gia:
                return ["Anh/chị cho em xin số đo chiều ngang và chiều cao để em báo giá ạ"]
            return [T.GIOI_THIEU_GIA]
        if any(t.loai is None for t in o.tams):
            if s.mo_ho:
                s.cho = "xac_nhan_caro"
                return [T.HOI_XAC_NHAN_CARO]
            s.cho = "loai"
            return [T.HOI_LOAI]

    out: list[str] = []
    ky = _chu_ky(o)
    if s.da_bao_gia != ky:
        out += T.bao_gia(o)
        s.da_bao_gia = ky
        s.cho = None
        if not s.chot:
            return out
    elif not s.chot:
        s.cho = None
        return [T.CHOT] if co_faq else [T.CHOT]

    # --- đã chốt: thu thông tin ---
    if o.con_tam_chua_chon_chia():
        s.cho = "chia"
        return out + [T.hoi_chia(o)]
    if not o.ten:
        s.cho = "ten"
        return out + [T.HOI_TEN]
    if not o.sdt:
        s.cho = "sdt"
        return out + [T.HOI_SDT]
    if not o.dia_chi:
        s.cho = "dia_chi"
        return out + [T.HOI_DIA_CHI]
    if o.ghi_chu is None:
        s.cho = "ghi_chu"
        return out + [T.HOI_GHI_CHU]
    # --- đủ → xác nhận đơn ---
    s.cho = None
    s.da_xac_nhan = True
    msgs = out + T.xac_nhan_don(o)
    if os.environ.get("SHEET_WEBHOOK_URL") and os.environ.get("AUTO_SHEET") == "1":
        msgs.append(gui_sheet(s))
    return msgs


# ============ LỆNH của chủ shop ============
def lenh(s: Session, text: str) -> list[str]:
    cmd = text.strip()
    a = bo_dau(cmd.lower())
    s.log.append({"role": "lenh", "text": cmd})
    if a == "bl":
        out = [T.BL]
    elif a.startswith("kl"):
        rest = cmd[2:].strip()
        if rest:
            tmp = Session()
            ex = extract(rest)
            _ap_dung(tmp, ex)
            if not tmp.order.tams and ex.phu_kien is None:
                out = ["Cho em xin kích thước bạt và/hoặc số bộ phụ kiện để tính khối lượng ạ"]
            else:
                if not tmp.order.tams:
                    tmp.order.mua_bat = False
                out = [T.khoi_luong(tmp.order)]
        elif not s.order.tams and not s.order.phu_kien:
            out = ["Chưa có dữ liệu đơn — gõ kèm kích thước, ví dụ: kl 4x2 1 bộ pk"]
        else:
            out = [T.khoi_luong(s.order)]
    elif a in ("payload", "tao payload", "json", "xuat du lieu"):
        out = [T.payload_json(s.order)]
    elif a in ("gui sheet", "sheet", "webhook"):
        out = [gui_sheet(s)]
    elif a in ("len don", "xac nhan"):
        thieu = [x for x in R.thieu_de_gui_sheet(s.order) if x != "trả lời ghi chú"]
        out = T.xac_nhan_don(s.order) if not thieu else ["Còn thiếu: " + ", ".join(thieu)]
    elif a in ("tinh gia", "bao gia"):
        out = T.bao_gia(s.order) if s.order.tams or s.order.phu_kien else ["Chưa có kích thước/phụ kiện"]
    elif m := re.match(r"(giam|giam con|gia)\s*([\d.,]+)", a):
        s.order.giam_con = int(re.sub(r"\D", "", m.group(2)))
        out = [f"Đã đặt tổng đơn = {R.tien(s.order.giam_con)}"]
    elif a in ("chia", "chia 2 bo"):
        for t in s.order.tams:
            t.chia = True if t.lon else t.chia
        out = T.bao_gia(s.order)
    elif a in ("khong chia", "1 bo", "nguyen kho"):
        for t in s.order.tams:
            t.chia = False if t.lon else t.chia
        out = T.bao_gia(s.order)
    elif a in ("reset", "don moi"):
        s.__init__()
        out = ["Đã tạo đơn mới cho khách này."]
    else:
        out = ["Lệnh: bl · kl [kích thước] · payload · gửi sheet · lên đơn · tính giá · giảm 680000 · "
               "chia · không chia · reset"]
    s.log.append({"role": "bot", "text": out})
    return out


def gui_sheet(s: Session) -> str:
    if s.da_gui_sheet:
        return "Đơn này đã gửi sheet rồi."
    ok, msg = sheet.gui_sheet(s.order)
    s.da_gui_sheet = ok
    return msg
