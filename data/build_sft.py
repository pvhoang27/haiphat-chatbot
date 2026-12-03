"""Bước 3 — Xây dataset SFT (fine-tune) từ hội thoại đã làm sạch.

    .venv/bin/python data/build_sft.py

Vào:  data/clean/chats.jsonl  (đã ẩn SĐT/tên/địa chỉ)
Ra:   data/sft/train.jsonl, data/sft/test.jsonl   — định dạng chat {"messages": [...]} cho Unsloth/TRL
      data/sft/xem_truoc.csv                       — mẫu được giữ (mở bằng Excel)
      data/sft/bi_loai.csv                         — mẫu bị loại + lý do (kiểm tra bộ lọc)
      data/sft/thong_ke.md                         — thống kê

Mỗi câu SHOP trả lời = 1 mẫu: đầu vào là các lượt trước (tối đa MAX_TURNS), nhãn là câu shop trả lời.
Hội thoại có tin khách nằm trong bộ đề (tests/real_messages.jsonl) bị loại hẳn → model không học trước đề thi.
Chia train/test theo HỘI THOẠI (không theo mẫu) → không có hội thoại nào nằm ở cả hai bên.
"""
from __future__ import annotations

import collections
import csv
import json
import random
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "clean" / "chats.jsonl"
DE_THI = ROOT / "tests" / "real_messages.jsonl"
OUT = ROOT / "data" / "sft"

MAX_TURNS = 6          # số lượt ngữ cảnh tối đa trước câu trả lời
TEST_RATIO = 0.1       # 10% hội thoại để test
MAX_TRUNG = 15         # 1 câu trả lời (gần) giống nhau giữ tối đa bấy nhiêu lần (tránh model chỉ học vẹt 1 câu)
DE_PHO_BIEN = 3        # tin bộ đề xuất hiện ở > bấy nhiêu hội thoại = câu chung chung ("Xin giá"…) → không làm lộ đề
SEED = 42

SYSTEM = ("Bạn là trợ lý tư vấn bán hàng của một xưởng bạt cuốn che nắng mưa. Xưng \"em\", gọi khách "
          "\"anh/chị\". Trả lời ngắn gọn, lịch sự, đúng thông tin. Câu nào không chắc thì hẹn kiểm tra lại, "
          "không tự bịa giá hay chính sách.")

TAG = re.compile(r"<(ANH|VIDEO|AUDIO|FILE)>")
# Tin TỰ ĐỘNG của Facebook / Page (không phải người viết) → xoá khỏi câu trả lời VÀ khỏi ngữ cảnh (so trên chữ bỏ dấu)
TU_DONG = re.compile("|".join([
    r"ben minh xin loi vi phan hoi cham",           # tin tự gửi khi trả lời chậm
    r"ban dang phan hoi binh luan cua nguoi",        # thông báo trả lời bình luận
    r"da tra loi ve mot bai viet",
    r"ban co thac mac nao can trao doi them voi chung toi",
    r"cam on ban da lien he voi chung toi",          # trả lời tự động khi khách nhắn ngoài giờ
    r"auto-label added|lead stage set to",
    r"tac nhan ai se phan hoi",
    r"da goi cho ban\.?$|ban da bo lo mot cuoc goi",
    r"hom nay shop giam \d+%",                      # tin khuyến mãi gửi hàng loạt (bot không được tự hứa giảm giá)
]))
# Nhóm câu trả lời (để cân bằng dữ liệu: không để 1 nhóm như "báo giá" chiếm gần hết)
NHOM = [
    ("bao_gia", r"tong (cong|don)?:|tien bat:|dien tich"),
    ("chot_don", r"dia chi|so dien thoai|ten nguoi nhan|len don"),
    ("gioi_thieu_gia", r"35\.?000 dong/m"),
    ("hoi_so_do", r"so do|chieu ngang|chieu cao"),
    ("lap_dat", r"lap|phi 60|phi 27|\bong\b|puly|day keo|video"),
    ("loai_bat", r"bat xam|trong suot|ca ?ro|\bmau\b|loai"),
    ("giao_hang", r"ship|giao|van chuyen"),
]
# Câu trả lời không nên cho model học: cộc, trêu khách, giục mua, lửng lơ
TE = [
    (r"\banh doc di\b|\bchi doc di\b|\bdoc di\b", "giục khách tự đọc"),
    (r"=\)+|:\)\)+|\bhaha\b|\bhihi\b", "đùa cợt"),
    (r"khong phai do linh tinh|gia chuan day|khong dat dau", "cãi khách"),
    (r"^(alo+|anh oi+|chi oi+|a oi+|c oi+)[\s.!?]*$", "gọi lửng lơ"),
    (r"\b(anh|chi|a|c) mua (khong|ko|k)\b|the co mua|co mua nua|(anh|chi) lay khong\b", "giục mua"),
    (r"^(oke?|ok anh|ok a|vang|vang a|da|da vang|uh|um|ok chi|duoc anh|duoc a|co a|co anh)[\s.!?]*$", "quá cụt"),
]


def bo_dau(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower().replace("đ", "d")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def bo_tu_dong(text: str) -> str:
    """Xoá các dòng là tin tự động (dùng cho cả ngữ cảnh lẫn câu trả lời)."""
    return "\n".join(l for l in text.split("\n") if not TU_DONG.search(bo_dau(norm(l))))


def nhom_cau(t: str) -> str:
    a = bo_dau(t)
    return next((ten for ten, pat in NHOM if re.search(pat, a)), "khac")


def loc_dong(tra_loi: str) -> tuple[str, list[str]]:
    """1 lượt shop thường gộp nhiều tin liền nhau (báo giá + "anh mua không ạ"). Bỏ DÒNG tệ / tự động, giữ phần tốt."""
    giu, bo = [], []
    for line in tra_loi.split("\n"):
        a = bo_dau(norm(line))
        ten = "tin tự động" if TU_DONG.search(a) else next((t for pat, t in TE if re.search(pat, a)), None)
        (bo.append(ten) if ten else giu.append(line))
    return "\n".join(giu), bo


def ly_do_loai(tra_loi: str, tin_khach_truoc: str) -> str | None:
    """Trả lý do nếu câu trả lời (đã bỏ dòng tệ) KHÔNG nên đưa vào train."""
    chu = norm(TAG.sub(" ", tra_loi))
    if not chu:
        return "chỉ có ảnh/video hoặc toàn câu tệ"
    if len(chu) < 8:
        return "quá ngắn"
    k = norm(tin_khach_truoc)
    if len(k) >= 15 and k in norm(tra_loi):  # tin khách đủ dài mà nằm nguyên trong câu shop → dán nhầm
        return "shop chép lại tin khách"
    return None


def lam_dep(tra_loi: str) -> str:
    """Bỏ thẻ ảnh (model không gửi ảnh được), bỏ ** markdown lỗi, chuẩn hoá cách viết giá theo quy tắc shop
    ("35k", "35 ngàn" → "35.000 đồng") để model không học cách viết sai."""
    t = TAG.sub("", tra_loi).replace("**", "")
    t = re.sub(r"(\d+)\s*(k|K|ngàn|ngan|nghìn|nghin)\b", r"\1.000 đồng", t)
    t = re.sub(r"đồng\s*/\s*1?\s*(m2|m²|mét vuông|met vuong)", "đồng/m²", t)
    t = re.sub(r"đồng\s+1\s+(mét vuông|m2|m²)", "đồng/m²", t)
    t = re.sub(r"đồng\s*/?\s*1?\s*bộ", "đồng/bộ", t)
    t = re.sub(r"[ \t]+", " ", t)
    dong = []
    for l in (x.strip() for x in t.split("\n")):
        if l and not (dong and norm(l) == norm(dong[-1])):  # bỏ dòng trống + dòng lặp liền nhau (gửi 2 lần)
            dong.append(l)
    return "\n".join(dong)


def khoa_trung(t: str) -> str:
    """Khoá gom các biến thể gần giống nhau (khác dấu cách / dấu / đuôi câu)."""
    return re.sub(r"[^a-z0-9]", "", bo_dau(t))[:70]


def main() -> None:
    de_thi = {norm(json.loads(l)["text"]) for l in DE_THI.open() if l.strip()}
    convs = [json.loads(l) for l in SRC.open() if l.strip()]

    # chỉ tin ĐẶC THÙ của bộ đề mới làm lộ đề; câu chung chung ("Xin giá", "Tư vấn bạt cuốn…") thì không
    so_hoi_thoai = collections.Counter(norm(t["text"]) for c in convs for t in {norm(x["text"]): x for x in c["turns"]
                                       if x["role"] == "khach"}.values())
    de_dac_thu = {m for m in de_thi if so_hoi_thoai[m] <= DE_PHO_BIEN}
    bo_vi_de = [c for c in convs if any(t["role"] == "khach" and norm(t["text"]) in de_dac_thu for t in c["turns"])]
    ids_de = {c["id"] for c in bo_vi_de}
    convs = [c for c in convs if c["id"] not in ids_de]

    random.seed(SEED)
    ids = [c["id"] for c in convs]
    random.shuffle(ids)
    test_ids = set(ids[: int(len(ids) * TEST_RATIO)])

    giu = {"train": [], "test": []}
    loai, xem = [], []
    dem_trung = collections.Counter()
    dem_dong_bo = collections.Counter()  # các DÒNG tệ đã bỏ (câu vẫn giữ phần tốt)
    for c in convs:
        turns = c["turns"]
        for i, t in enumerate(turns):
            if t["role"] != "shop" or i == 0 or turns[i - 1]["role"] != "khach":
                continue
            ngu_canh = turns[max(0, i - MAX_TURNS):i]
            while ngu_canh and ngu_canh[0]["role"] != "khach":  # luôn bắt đầu bằng tin khách
                ngu_canh = ngu_canh[1:]
            con_lai, dong_bo = loc_dong(t["text"])
            dem_dong_bo.update(dong_bo)
            ly_do = ly_do_loai(con_lai, turns[i - 1]["text"])
            dap = lam_dep(con_lai)
            if not ly_do:
                dem_trung[khoa_trung(dap)] += 1
                if dem_trung[khoa_trung(dap)] > MAX_TRUNG:
                    ly_do = f"trùng lặp (> {MAX_TRUNG} lần)"
            if ly_do:
                loai.append([c["id"][-6:], turns[i - 1]["text"], t["text"], ly_do])
                continue
            msgs = [{"role": "system", "content": SYSTEM}]
            for u in ngu_canh:
                txt = bo_tu_dong(u["text"]).strip()
                if txt:
                    msgs.append({"role": "user" if u["role"] == "khach" else "assistant", "content": txt})
            if len(msgs) < 2 or msgs[-1]["role"] != "user":  # tin khách ngay trước chỉ là tin tự động
                loai.append([c["id"][-6:], turns[i - 1]["text"], t["text"], "tin khách là tin tự động"])
                continue
            msgs.append({"role": "assistant", "content": dap})
            phan = "test" if c["id"] in test_ids else "train"
            giu[phan].append({"messages": msgs, "meta": {"hoi_thoai": c["id"][-6:], "chot_don": c["chot"],
                                                         "nhom": nhom_cau(dap)}})
            xem.append([phan, int(c["chot"]), turns[i - 1]["text"], dap])

    OUT.mkdir(parents=True, exist_ok=True)
    for phan, rows in giu.items():
        with (OUT / f"{phan}.jsonl").open("w") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with (OUT / "xem_truoc.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["phan", "chot_don", "tin_khach_ngay_truoc", "cau_shop_tra_loi (nhan)"])
        w.writerows(xem)
    with (OUT / "bi_loai.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["hoi_thoai", "tin_khach_ngay_truoc", "cau_shop_tra_loi", "ly_do_loai"])
        w.writerows(loai)

    ly_do_dem = collections.Counter(r[3] for r in loai)
    n_train, n_test = len(giu["train"]), len(giu["test"])
    tk = [
        "# Thống kê dataset SFT", "",
        f"- Hội thoại dùng: **{len(convs)}** (đã loại {len(bo_vi_de)} hội thoại chứa tin đặc thù của bộ đề — "
        f"{len(de_dac_thu)}/{len(de_thi)} tin đề là đặc thù, còn lại là câu chung chung)",
        f"- Mẫu giữ lại: **{n_train + n_test}** → train **{n_train}**, test **{n_test}**",
        f"- Mẫu từ hội thoại chốt đơn: {sum(m['meta']['chot_don'] for p in giu.values() for m in p)}",
        "- Nhóm câu trả lời (train): " + ", ".join(
            f"{k} {v}" for k, v in collections.Counter(m["meta"]["nhom"] for m in giu["train"]).most_common()),
        f"- Mẫu bị loại: **{len(loai)}**",
        f"- Dòng tệ đã cắt khỏi câu trả lời (câu vẫn giữ): {sum(dem_dong_bo.values())} — "
        + ", ".join(f"{k} {v}" for k, v in dem_dong_bo.most_common()), "",
        "| Lý do loại | Số mẫu |", "|---|---|",
        *[f"| {k} | {v} |" for k, v in ly_do_dem.most_common()], "",
        f"## Câu trả lời hay gặp nhất (giữ tối đa {MAX_TRUNG} lần mỗi loại)", "",
        *[f"- gặp {n}× : {next(x[3] for x in xem if khoa_trung(x[3]) == k)[:100]!r}"
          for k, n in dem_trung.most_common(6)],
    ]
    (OUT / "thong_ke.md").write_text("\n".join(tk) + "\n")
    print("\n".join(tk))


if __name__ == "__main__":
    main()
