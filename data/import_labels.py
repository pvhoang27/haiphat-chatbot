"""Nạp nhãn đã duyệt (data/labels/nhan_can_nguoi.csv) → tests/labels.jsonl cho eval/compare.py.

    .venv/bin/python data/import_labels.py
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "labels" / "nhan_can_nguoi.csv"
DST = ROOT / "tests" / "labels.jsonl"

rows, loi = [], []
with SRC.open(encoding="utf-8-sig", newline="") as f:
    for r in csv.DictReader(f):
        v = (r.get("can_nguoi") or "").strip()
        if v not in ("0", "1"):
            loi.append(f"dòng stt={r.get('stt')}: can_nguoi='{v}' (phải là 0 hoặc 1)")
            continue
        rows.append({"text": r["tin_khach"].replace("\r\n", "\n"), "can_nguoi": v == "1",
                     "ghi_chu": (r.get("ghi_chu") or "").strip()})
if loi:
    raise SystemExit("Sửa các dòng sau rồi chạy lại:\n  " + "\n  ".join(loi))
with DST.open("w") as f:
    for r in rows:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print(f"{len(rows)} nhãn → {DST} | cần người: {sum(r['can_nguoi'] for r in rows)}")
