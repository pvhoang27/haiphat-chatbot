"""So sánh các phương pháp (engine) trên tin khách thật.

    .venv/bin/python eval/compare.py                 # mọi engine
    .venv/bin/python eval/compare.py rules           # 1 engine

Đọc tests/real_messages.jsonl (tạo bởi data/clean_chats.py — chỉ trên máy).
Báo: % bot tự soạn / % chuyển người / % cảnh báo, thời gian trung bình mỗi tin.
Khi đã có file nhãn tests/labels.jsonl ({"text", "can_nguoi": true/false}) → báo thêm độ chính xác.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from chatbot.engines import ENGINES, get_engine  # noqa: E402
from chatbot.state import Session, tra_loi_khach  # noqa: E402
from haiphat_core import templates as T  # noqa: E402


def load(name: str) -> list[dict]:
    f = ROOT / "tests" / name
    return [json.loads(l) for l in f.open() if l.strip()] if f.exists() else []


def run(engine_name: str, msgs: list[str]) -> dict:
    eng = get_engine(engine_name)
    kq, t0 = [], time.perf_counter()
    for m in msgs:
        out = tra_loi_khach(Session(), m, eng)
        kq.append("nguoi" if out[0].startswith(T.CAN_NGUOI) else "canh_bao" if out[0].startswith(T.KIEM_TRA) else "bot")
    dt = (time.perf_counter() - t0) / max(len(msgs), 1)
    return {"engine": eng.name, "phuong_phap": eng.phuong_phap, "kq": kq, "ms": dt * 1000}


def main() -> None:
    names = sys.argv[1:] or list(ENGINES)
    msgs = [r["text"] for r in load("real_messages.jsonl")]
    norm = lambda s: re.sub(r"\s+", " ", s).strip()  # bỏ qua khác biệt xuống dòng (Excel/LibreOffice)
    labels = {norm(r["text"]): r["can_nguoi"] for r in load("labels.jsonl")}
    if not msgs:
        raise SystemExit("Chưa có tests/real_messages.jsonl — chạy data/clean_chats.py trước")
    print(f"{len(msgs)} tin khách thật, {len(labels)} tin có nhãn\n")
    print(f"{'engine':<10}{'bot soạn':>10}{'chuyển người':>14}{'cảnh báo':>10}{'ms/tin':>9}{'đúng (nhãn)':>13}  phương pháp")
    for n in names:
        r = run(n, msgs)
        k, N = r["kq"], len(msgs)
        acc = ""
        if labels:
            pairs = [(k[i] == "nguoi", labels[norm(m)]) for i, m in enumerate(msgs) if norm(m) in labels]
            acc = f"{sum(a == b for a, b in pairs) * 100 // max(len(pairs), 1)}%"
        print(f"{r['engine']:<10}{k.count('bot') * 100 // N:>9}%{k.count('nguoi') * 100 // N:>13}%"
              f"{k.count('canh_bao') * 100 // N:>9}%{r['ms']:>9.1f}{acc:>13}  {r['phuong_phap']}")


if __name__ == "__main__":
    main()
