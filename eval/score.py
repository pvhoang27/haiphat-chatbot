"""Chấm điểm các phương pháp trên bộ nhãn tests/labels.jsonl (tin nào CẦN NGƯỜI).

    .venv/bin/python eval/score.py

- rules (hiện tại): chạy trực tiếp trên máy.
- Các cột khác: lấy từ kết quả Kaggle data/kaggle/ket_qua_so_sanh.csv (nếu có).
Precision / Recall / F1 tính cho lớp "cần người" (bot dừng lại hỏi người thật).
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from chatbot.engines import get_engine  # noqa: E402
from chatbot.state import Session, tra_loi_khach  # noqa: E402
from haiphat_core import templates as T  # noqa: E402

norm = lambda s: re.sub(r"\s+", " ", s).strip()  # noqa: E731

# Dữ liệu đã ẩn danh (<SDT>, <TEN>, <DIA_CHI>) → thay bằng dữ liệu GIẢ đúng định dạng thật trước khi đưa cho bot,
# để chấm như ngoài đời (khách gửi số thật) thay vì phạt bot vì không hiểu ký hiệu ẩn danh.
GIA = {"<SDT>": "0900000001", "<TEN>": "Nguyễn Văn A", "<DIA_CHI>": "số 1 ngõ 2 xã An Bình huyện Phú Giáo tỉnh Bình Dương"}


def thay_an_danh(t: str) -> str:
    for k, v in GIA.items():
        t = t.replace(k, f" {v} ")
    return t


def diem(du_doan: list[bool], nhan: list[bool]) -> dict:
    tp = sum(d and n for d, n in zip(du_doan, nhan))
    fp = sum(d and not n for d, n in zip(du_doan, nhan))
    fn = sum(n and not d for d, n in zip(du_doan, nhan))
    tn = sum(not d and not n for d, n in zip(du_doan, nhan))
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"P": p, "R": r, "F1": f1, "acc": (tp + tn) / len(nhan), "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def main() -> None:
    labels = [json.loads(l) for l in (ROOT / "tests" / "labels.jsonl").open() if l.strip()]
    nhan = [l["can_nguoi"] for l in labels]
    cot: dict[str, list[bool]] = {}

    eng = get_engine("rules")
    cot["rules (hiện tại)"] = [tra_loi_khach(Session(), thay_an_danh(l["text"]), eng)[0].startswith(T.CAN_NGUOI)
                               for l in labels]

    kq = ROOT / "data" / "kaggle" / "ket_qua_so_sanh.csv"
    if kq.exists():
        rows = list(csv.DictReader(kq.open()))
        by80 = {norm(r["tin"])[:60]: r for r in rows}  # Kaggle cắt tin còn 80 ký tự
        for col in [c for c in rows[0] if c != "tin"]:
            ten = "rules (cũ, Kaggle)" if col == "rules" else f"llm {col} (Kaggle)"
            cot[ten] = [by80[norm(l["text"])[:60]][col] == "nguoi" for l in labels]

    ket_qua = []
    print(f"{len(labels)} tin có nhãn — {sum(nhan)} cần người, {len(nhan) - sum(nhan)} không cần\n")
    print(f"{'phương pháp':<24}{'Precision':>10}{'Recall':>8}{'F1':>7}{'Acc':>7}   bắt đúng / báo nhầm / bỏ sót")
    for ten, du in cot.items():
        d = diem(du, nhan)
        ket_qua.append({"phuong_phap": ten, "precision": round(d["P"], 3), "recall": round(d["R"], 3),
                        "f1": round(d["F1"], 3), "accuracy": round(d["acc"], 3), "bat_dung": d["tp"],
                        "bao_nham": d["fp"], "bo_sot": d["fn"]})
        print(f"{ten:<24}{d['P']:>10.0%}{d['R']:>8.0%}{d['F1']:>7.2f}{d['acc']:>7.0%}   {d['tp']:>5} / {d['fp']:>5} / {d['fn']:>4}")
    out = ROOT / "data" / "ket_qua" / "diem.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(ket_qua[0]))
        w.writeheader()
        w.writerows(ket_qua)
    print(f"\n→ đã lưu {out}")
    print("bắt đúng = cần người & bot chuyển người · báo nhầm = bot chuyển người dù không cần · "
          "bỏ sót = cần người mà bot tự trả lời (nguy hiểm nhất)")


if __name__ == "__main__":
    main()
