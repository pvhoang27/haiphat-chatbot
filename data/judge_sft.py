"""Lọc dataset SFT bằng LLM chấm điểm (LLM-as-a-judge). Chạy trên máy có GPU (Kaggle).

    python data/judge_sft.py --model qwen3:8b --workers 4

Vào:  data/sft/train.jsonl, data/sft/test.jsonl         (từ data/build_sft.py)
Ra:   data/sft_loc/train.jsonl, data/sft_loc/test.jsonl  — chỉ giữ mẫu tốt (đã xoá dòng tệ)
      data/sft_loc/cham_diem.csv                         — từng mẫu: điểm, lỗi, dòng bị xoá, giữ/bỏ (mở bằng Excel)
      data/sft_loc/thong_ke.md
      data/sft_loc/cache.jsonl                           — kết quả đã chấm (chạy lại thì bỏ qua mẫu đã chấm)

An toàn: LLM CHỈ được chỉ ra các dòng cần xoá (chép nguyên văn), KHÔNG được viết lại câu.
Code tự xoá các dòng đó → giá tiền / thông tin trong câu shop không bao giờ bị LLM sửa.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import os
import re
import threading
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
    diem: int = Field(ge=1, le=5, description="1 = rất tệ, 5 = mẫu rất tốt cho bot học")
    loi: list[LOI] = Field(default_factory=list)
    cac_dong_bo: list[str] = Field(default_factory=list, description="chép NGUYÊN VĂN các dòng nên xoá")
    giu: bool = Field(description="false nếu sau khi xoá các dòng trên, câu còn lại vẫn tệ / lạc đề / sai")
    ly_do: str = Field(description="ngắn gọn, ≤ 15 từ")


PROMPT = """Bạn kiểm duyệt dữ liệu huấn luyện cho chatbot tư vấn bán bạt cuốn che nắng mưa.
Bạn nhận: vài lượt hội thoại trước đó, TIN KHÁCH gần nhất, và CÂU TRẢ LỜI của nhân viên shop.
Hãy đánh giá CÂU TRẢ LỜI có nên dùng làm mẫu cho bot học hay không.

Các lỗi cần bắt:
- ghi_chu_noi_bo: dòng ghi chú/viết tắt nội bộ không dành cho khách (vd "cao 2 ngang 4", tên khách gõ vội)
- hua_hen: cam kết không chính thức (đảm bảo chất lượng, "mấy chục ngàn khách", đổi trả, bớt giá, bảo hành…)
- noi_ve_anh: câu chỉ có nghĩa khi kèm ảnh/video ("đây ạ", "em gửi ạ", "như ảnh")
- cot_loi: cộc lốc, trêu khách, giục mua, thiếu lịch sự
- lac_de: không trả lời đúng điều khách vừa hỏi
- sai_thong_tin: tính sai tiền, thông tin mâu thuẫn

Quy tắc:
- cac_dong_bo: chép NGUYÊN VĂN từng dòng (trong câu trả lời) nên xoá. Không viết lại, không sửa số.
- giu = false nếu sau khi xoá các dòng đó, phần còn lại vẫn tệ, lạc đề hoặc sai thông tin.
- diem: 5 = trả lời đúng ý, lịch sự, đầy đủ; 3 = dùng được; 1–2 = không nên học.
Chỉ trả JSON."""


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def hoi(url: str, model: str, mau: dict) -> ChamDiem | None:
    msgs = mau["messages"]
    ngu_canh = "\n".join(f"{'KHÁCH' if m['role'] == 'user' else 'SHOP'}: {m['content']}" for m in msgs[1:-2])
    noi_dung = (f"NGỮ CẢNH:\n{ngu_canh or '(không có)'}\n\nTIN KHÁCH:\n{msgs[-2]['content']}\n\n"
                f"CÂU TRẢ LỜI CỦA SHOP:\n{msgs[-1]['content']}")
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


def ap_dung(cau: str, c: ChamDiem) -> tuple[str, list[str]]:
    """Xoá đúng các dòng LLM chỉ ra (khớp nguyên văn, bỏ qua khoảng trắng/hoa thường). Không sửa gì khác."""
    bo = {norm(x) for x in c.cac_dong_bo if norm(x)}
    giu, da_bo = [], []
    for line in cau.split("\n"):
        (da_bo.append(line) if norm(line) in bo else giu.append(line))
    return "\n".join(giu).strip(), da_bo


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("JUDGE_MODEL", "qwen3:8b"))
    ap.add_argument("--url", default=os.environ.get("OLLAMA_URL", "http://localhost:11434"))
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--diem-toi-thieu", type=int, default=3)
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
        c = hoi(args.url, args.model, mau)
        if c:
            with lock:
                cache[k] = c.model_dump()
                with cache_f.open("a") as f:
                    f.write(json.dumps({"k": k, "v": cache[k]}, ensure_ascii=False) + "\n")
        return c

    bang, tk = [], collections.Counter()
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
                quyet, sach, da_bo = "bỏ (LLM lỗi)", cau, []
            else:
                loi_dem.update(c.loi)
                sach, da_bo = ap_dung(cau, c)
                ok = c.giu and c.diem >= args.diem_toi_thieu and len(sach) >= 8
                quyet = "giữ" if ok else "bỏ"
                if ok:
                    m2 = json.loads(json.dumps(mau))
                    m2["messages"][-1]["content"] = sach
                    m2["meta"]["diem"] = c.diem
                    giu_lai.append(m2)
            tk[(phan, quyet)] += 1
            bang.append([phan, quyet, c.diem if c else "", ", ".join(c.loi) if c else "",
                         mau["messages"][-2]["content"], cau, " ⏎ ".join(da_bo), c.ly_do if c else ""])
        with (OUT / f"{phan}.jsonl").open("w") as f:
            for m in giu_lai:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        print(f"{phan}: {len(maus)} mẫu → giữ {len(giu_lai)}")

    with (OUT / "cham_diem.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["phan", "quyet_dinh", "diem", "loi", "tin_khach", "cau_shop_goc", "dong_bi_xoa", "ly_do"])
        w.writerows(bang)
    diem_dem = collections.Counter(r[2] for r in bang if r[2] != "")
    lines = ["# Lọc dataset SFT bằng LLM", "", f"- Model chấm: **{args.model}** · giữ khi điểm ≥ {args.diem_toi_thieu}",
             *[f"- {p}: giữ **{tk[(p, 'giữ')]}**, bỏ {tk[(p, 'bỏ')]}, LLM lỗi {tk[(p, 'bỏ (LLM lỗi)')]}"
               for p in ("train", "test")], "",
             "| Điểm | Số mẫu |", "|---|---|", *[f"| {d} | {diem_dem[d]} |" for d in sorted(diem_dem)], "",
             "| Lỗi LLM bắt được | Số lần |", "|---|---|", *[f"| {k} | {v} |" for k, v in loi_dem.most_common()]]
    (OUT / "thong_ke.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
