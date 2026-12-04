"""Lọc dataset SFT bằng LLM chấm điểm (LLM-as-a-judge). Chạy trên máy có GPU (Kaggle).

    python data/judge_sft.py --model qwen3:8b --workers 4

Vào:  data/sft/train.jsonl, data/sft/test.jsonl         (từ data/build_sft.py)
Ra:   data/sft_loc/train.jsonl, data/sft_loc/test.jsonl  — chỉ giữ mẫu tốt (đã xoá dòng tệ); train đã CÂN BẰNG nhóm
      data/sft_loc/cham_diem.csv                         — từng mẫu: điểm, lỗi, dòng bị xoá, giữ/bỏ (mở bằng Excel)
      data/sft_loc/thong_ke.md
      data/sft_loc/cache.jsonl                           — kết quả đã chấm (chạy lại thì bỏ qua mẫu đã chấm)

An toàn: câu shop được ĐÁNH SỐ DÒNG; LLM chỉ trả SỐ các dòng cần xoá, KHÔNG được viết lại câu.
Code tự xoá các dòng đó → giá tiền / thông tin trong câu shop không bao giờ bị LLM sửa.
Cân bằng: mỗi nhóm câu trả lời (meta.nhom từ build_sft.py: bao_gia, chot_don, lap_dat…) giữ tối đa
--toi-da-nhom mẫu train (ưu tiên điểm cao, rồi hội thoại chốt đơn) → model không chỉ học mỗi báo giá.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import os
import random
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import requests
from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "sft"
OUT = ROOT / "data" / "sft_loc"

LOI = Literal["ghi_chu_noi_bo", "hua_hen", "noi_ve_anh", "cot_loi", "lac_de", "sai_thong_tin"]


class ChamDiem(BaseModel):
    # Thứ tự trường = thứ tự model viết: nhận xét trước → lỗi → số dòng xoá → điểm cuối cùng
    ly_do: str = Field(description="nhận xét ngắn gọn, ≤ 20 từ")
    loi: list[LOI] = Field(default_factory=list)
    dong_xoa: list[int] = Field(default_factory=list, description="SỐ THỨ TỰ các dòng nên xoá")
    diem: int = Field(ge=1, le=5, description="điểm của phần CÒN LẠI sau khi xoá các dòng trên")


PROMPT = """Bạn kiểm duyệt dữ liệu huấn luyện cho chatbot tư vấn bán bạt cuốn che nắng mưa.
Bạn nhận: vài lượt hội thoại trước đó, TIN KHÁCH gần nhất, và CÂU TRẢ LỜI của nhân viên shop.
Hãy đánh giá CÂU TRẢ LỜI có nên dùng làm mẫu cho bot học hay không.

Thông tin ĐÚNG của shop (câu nói đúng các ý này là đúng, không phải hứa hẹn):
- bạt xám / bạt trong suốt caro 35.000 đồng/m², bộ phụ kiện 240.000 đồng/bộ, miễn phí ship toàn quốc
- giao hàng 3–5 ngày; tổng tiền = diện tích × 35.000 + số bộ phụ kiện × 240.000
- không bán kèm ống: khách mua riêng thanh trên phi 60, thanh dưới phi 27 hoặc phi 21
- có video hướng dẫn lắp đặt (link youtube), hàng tự lắp được; xin tên, SĐT, địa chỉ để lên đơn
- <TEN>, <SDT>, <DIA_CHI>, <AN> là thông tin khách đã được che, coi như bình thường

Các lỗi cần bắt:
- ghi_chu_noi_bo: dòng ghi chú/viết tắt nội bộ không dành cho khách (vd "cao 2 ngang 4", tên khách gõ vội)
- hua_hen: cam kết không chính thức (đảm bảo chất lượng, "mấy chục ngàn khách", đổi trả, bớt giá, bảo hành…)
- noi_ve_anh: câu chỉ có nghĩa khi kèm ảnh/video ("đây ạ", "em gửi ạ", "như ảnh")
- cot_loi: cộc lốc, trêu khách, giục mua, thiếu lịch sự
- lac_de: không trả lời đúng điều khách vừa hỏi
- sai_thong_tin: tính sai tiền, thông tin mâu thuẫn

Quy tắc:
- Câu trả lời đã được đánh số dòng [1], [2]… dong_xoa = danh sách SỐ các dòng có lỗi cần xoá
  (dòng tốt thì giữ). Nếu chỉ vài dòng tệ thì xoá chúng, đừng hạ điểm cả câu.
- diem chấm cho phần CÒN LẠI sau khi xoá: 5 = đúng ý, lịch sự, đầy đủ; 4 = tốt; 3 = dùng được;
  1–2 = vẫn tệ / lạc đề / sai thông tin → không nên học.
- Bỏ qua chuỗi "/no_think" nếu có — đó là lệnh hệ thống, KHÔNG phải nội dung của shop.
Chỉ trả JSON."""


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def hoi(url: str, model: str, mau: dict) -> ChamDiem | None:
    msgs = mau["messages"]
    ngu_canh = "\n".join(f"{'KHÁCH' if m['role'] == 'user' else 'SHOP'}: {m['content']}" for m in msgs[1:-2])
    dong = msgs[-1]["content"].split("\n")
    cau_so = "\n".join(f"[{i}] {d}" for i, d in enumerate(dong, 1))
    noi_dung = (f"NGỮ CẢNH:\n{ngu_canh or '(không có)'}\n\nTIN KHÁCH:\n{msgs[-2]['content']}\n\n"
                f"CÂU TRẢ LỜI CỦA SHOP ({len(dong)} dòng):\n{cau_so}\n(hết câu trả lời)")
    for _ in range(2):
        try:
            r = requests.post(f"{url}/api/chat", timeout=180, json={
                "model": model, "stream": False, "think": False, "format": ChamDiem.model_json_schema(),
                "options": {"temperature": 0}, "keep_alive": "30m",
                "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": noi_dung}]})
            r.raise_for_status()
            return ChamDiem.model_validate_json(r.json()["message"]["content"])
        except (requests.RequestException, KeyError, ValueError, ValidationError):
            continue
    return None


# DÒNG ĐƯỢC BẢO VỆ — câu chuẩn của shop (tin cố định bắt buộc, câu xin số đo / địa chỉ, giới thiệu giá, các dòng
# báo giá / tóm tắt đơn). LLM chấm (qwen3:8b) hay xoá nhầm: lần chạy Kaggle 2026-12-03 xoá tin "do ống khó vận chuyển…"
# 1.060 lần, "Em xin địa chỉ…" 494 lần, "Lưu ý: Tấm bạt chỉ may 1 lỗ…" 340 lần → model học KHÔNG gửi tin cố định.
# Code giữ lại các dòng này dù LLM bảo xoá. So trên chữ bỏ dấu, chữ thường.
BAO_VE = re.compile("|".join([
    r"do ong kho van chuyen", r"tam bat chi may 1 lo", r"luu y: (bo phu kien|don)",
    r"video huong dan lap dat", r"youtu\.be/",
    r"em xin so do chieu ngang", r"em xin dia chi va so dien thoai", r"xin ten, so dien thoai",
    r"bat cuon ben em 35", r"chot de em len don",
    r"^[^a-z0-9]*(tong don|tong cong|tong|ten nguoi nhan|so lien he|dia chi|ship|phi ship|bo phu kien"
    r"|\d+ bo phu kien|tien bat|dien tich|ghi chu)\s*:",
    r"mien phi (ship|van chuyen)", r"giao hang (du kien )?(tu )?3",
]))


def bo_dau(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower().replace("đ", "d")
    return "".join(ch for ch in unicodedata.normalize("NFD", s) if unicodedata.category(ch) != "Mn")


def duoc_bao_ve(line: str) -> bool:
    return bool(BAO_VE.search(bo_dau(line.strip())))


def ap_dung(cau: str, c: ChamDiem) -> tuple[str, list[str], list[str]]:
    """Xoá đúng các dòng LLM chỉ ra theo SỐ DÒNG (số ngoài phạm vi bị bỏ qua), TRỪ dòng được bảo vệ.
    Không sửa gì khác. → (câu còn lại, dòng đã xoá, dòng LLM bảo xoá nhưng được giữ lại)."""
    bo = set(c.dong_xoa)
    giu, da_bo, khoi_phuc = [], [], []
    for i, line in enumerate(cau.split("\n"), 1):
        if i not in bo:
            giu.append(line)
        elif duoc_bao_ve(line):
            giu.append(line)
            khoi_phuc.append(line)
        else:
            da_bo.append(line)
    return "\n".join(giu).strip(), da_bo, khoi_phuc


def gioi_han_trung(maus: list[dict], toi_da: int) -> list[dict]:
    """Câu trả lời GIỐNG HỆT nhau giữ tối đa `toi_da` mẫu (ưu tiên điểm cao, rồi hội thoại chốt đơn).
    Sau khi LLM xoá dòng thừa ("alo a"…), nhiều câu thành giống hệt — vd "Em xin địa chỉ…" 33 lần."""
    rng = random.Random(42)
    ds = maus[:]
    rng.shuffle(ds)
    ds.sort(key=lambda m: (-m["meta"]["diem"], not m["meta"]["chot_don"]))
    dem, ra = collections.Counter(), []
    for m in ds:
        k = m["messages"][-1]["content"].strip()
        dem[k] += 1
        if dem[k] <= toi_da:
            ra.append(m)
    return ra


def can_bang(maus: list[dict], toi_da: int) -> list[dict]:
    """Mỗi nhóm giữ tối đa `toi_da` mẫu: ưu tiên điểm cao, rồi mẫu từ hội thoại chốt đơn, còn lại ngẫu nhiên (cố định)."""
    rng = random.Random(42)
    theo_nhom = collections.defaultdict(list)
    for m in maus:
        theo_nhom[m["meta"].get("nhom", "khac")].append(m)
    ra = []
    for ds in theo_nhom.values():
        rng.shuffle(ds)
        ds.sort(key=lambda m: (-m["meta"]["diem"], not m["meta"]["chot_don"]))
        ra += ds[:toi_da]
    rng.shuffle(ra)
    return ra


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("JUDGE_MODEL", "qwen3:8b"))
    ap.add_argument("--url", default=os.environ.get("OLLAMA_URL", "http://localhost:11434"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--diem-toi-thieu", type=int, default=3)
    ap.add_argument("--toi-da-trung", type=int, default=10, help="câu trả lời giống hệt: tối đa N mẫu train (0 = không)")
    ap.add_argument("--toi-da-nhom", type=int, default=150, help="cân bằng: tối đa N mẫu train mỗi nhóm (0 = không)")
    ap.add_argument("--chi-cache", action="store_true",
                    help="không gọi LLM: chỉ dùng kết quả đã chấm trong cache (áp lại luật xoá / cân bằng)")
    ap.add_argument("--max", type=int, default=0, help="chỉ chấm N mẫu đầu mỗi phần (thử nhanh)")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    cache_f = OUT / "cache.jsonl"
    cache = {}
    if cache_f.exists():
        for l in cache_f.open():
            if l.strip():
                d = json.loads(l)
                cache[d["k"]] = d["v"]
    lock = threading.Lock()

    def cham(mau: dict) -> ChamDiem | None:
        k = hashlib.sha1((args.model + PROMPT + json.dumps(mau["messages"], ensure_ascii=False)).encode()).hexdigest()
        if k in cache:
            return ChamDiem.model_validate(cache[k])
        if args.chi_cache:
            return None
        c = hoi(args.url, args.model, mau)
        if c:
            with lock:
                cache[k] = c.model_dump()
                with cache_f.open("a") as f:
                    f.write(json.dumps({"k": k, "v": cache[k]}, ensure_ascii=False) + "\n")
        return c

    bang, tk, nhom_tk = [], collections.Counter(), {}
    dem_khoi_phuc = 0
    loi_dem = collections.Counter()
    for phan in ("train", "test"):
        maus = [json.loads(l) for l in (SRC / f"{phan}.jsonl").open() if l.strip()]
        if args.max:
            maus = maus[: args.max]
        with ThreadPoolExecutor(args.workers) as ex:
            kq = list(ex.map(cham, maus))
        giu_lai = []
        for mau, c in zip(maus, kq):
            cau = mau["messages"][-1]["content"]
            if c is None:
                quyet, sach, da_bo, khoi_phuc = "bỏ (LLM lỗi)", cau, [], []
            else:
                loi_dem.update(c.loi)
                sach, da_bo, khoi_phuc = ap_dung(cau, c)
                dem_khoi_phuc += len(khoi_phuc)
                ok = c.diem >= args.diem_toi_thieu and len(sach) >= 8
                quyet = "giữ" if ok else "bỏ"
                if ok:
                    m2 = json.loads(json.dumps(mau))
                    m2["messages"][-1]["content"] = sach
                    m2["meta"]["diem"] = c.diem
                    giu_lai.append(m2)
            tk[(phan, quyet)] += 1
            bang.append([phan, mau["meta"].get("nhom", ""), quyet, c.diem if c else "", ", ".join(c.loi) if c else "",
                         mau["messages"][-2]["content"], cau, " ⏎ ".join(da_bo), c.ly_do[:200] if c else "",
                         " ⏎ ".join(khoi_phuc)])
        nhom_truoc = collections.Counter(m["meta"].get("nhom", "khac") for m in giu_lai)
        if phan == "train" and args.toi_da_trung:
            truoc = len(giu_lai)
            giu_lai = gioi_han_trung(giu_lai, args.toi_da_trung)
            tk[("train", "bỏ vì trùng")] = truoc - len(giu_lai)
        if phan == "train" and args.toi_da_nhom:
            giu_lai = can_bang(giu_lai, args.toi_da_nhom)
        nhom_sau = collections.Counter(m["meta"].get("nhom", "khac") for m in giu_lai)
        nhom_tk[phan] = (nhom_truoc, nhom_sau)
        with (OUT / f"{phan}.jsonl").open("w") as f:
            for m in giu_lai:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        print(f"{phan}: {len(maus)} mẫu → giữ {len(giu_lai)}")

    with (OUT / "cham_diem.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["phan", "nhom", "quyet_dinh", "diem", "loi", "tin_khach", "cau_shop_goc", "dong_bi_xoa", "ly_do", "dong_bao_ve_giu_lai"])
        w.writerows(bang)
    diem_dem = collections.Counter(r[3] for r in bang if r[3] != "")
    lines = ["# Lọc dataset SFT bằng LLM", "", f"- Model chấm: **{args.model}** · giữ khi điểm ≥ {args.diem_toi_thieu}",
             *[f"- {p}: giữ **{tk[(p, 'giữ')]}**, bỏ {tk[(p, 'bỏ')]}, LLM lỗi {tk[(p, 'bỏ (LLM lỗi)')]}"
               for p in ("train", "test")], "",
             "| Điểm | Số mẫu |", "|---|---|", *[f"| {d} | {diem_dem[d]} |" for d in sorted(diem_dem)], "",
             f"- Dòng bị LLM xoá: {sum(1 for r in bang if r[7])} mẫu có xoá dòng",
             f"- Dòng LLM bảo xoá nhưng được BẢO VỆ (giữ lại): {dem_khoi_phuc}",
             f"- Train: bỏ {tk[('train', 'bỏ vì trùng')]} mẫu vì câu trả lời giống hệt quá {args.toi_da_trung} lần", "",
             "| Lỗi LLM bắt được | Số lần |", "|---|---|", *[f"| {k} | {v} |" for k, v in loi_dem.most_common()], "",
             f"## Cân bằng nhóm (train, tối đa {args.toi_da_nhom}/nhóm)", "",
             "| Nhóm | Sau lọc | Sau cân bằng | Test |", "|---|---|---|---|",
             *[f"| {k} | {v} | {nhom_tk['train'][1][k]} | {nhom_tk['test'][1][k]} |"
               for k, v in nhom_tk["train"][0].most_common()]]
    (OUT / "thong_ke.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
