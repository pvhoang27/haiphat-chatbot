"""Chấm PHẦN TÌM của RAG (bước 6–8) — không cần LLM, chạy vài giây trên laptop.

    .venv/bin/python eval/rag_tim.py

Vào:  data/rag/bo_danh_gia_tim.jsonl — câu khách thật (KHÔNG lấy từ bộ đề 300 tin) + các mục tài liệu chứa
      thông tin để trả lời ("muc_dung"), không tính mục cố định 5 (Giá) và 15 (Quy trình) vì luôn có sẵn.
      Nhãn do AI gán, chưa người duyệt.
Ra:   data/ket_qua/rag_tim.csv           — từng câu: mục đúng, mục lấy được, đúng/sai (mở bằng Excel)
      data/ket_qua/rag_tim_tong_hop.csv  — metric của từng cách tìm

Metric (k = số đoạn tìm được đưa vào prompt, TOP_K = 3; tính theo MỤC — 2 đoạn cùng mục tính 1):
- Hit Rate@k  : % câu có ÍT NHẤT 1 mục đúng trong k đoạn lấy ra
- Recall@k    : trung bình % mục đúng lấy được (câu cần 3 mục, lấy được 2 → 67%)
- Precision@k : trung bình % mục lấy ra là mục đúng
- MRR@10      : trung bình 1/(hạng của mục đúng đầu tiên) trong 10 đoạn đầu (hạng 1 → 1, hạng 2 → 0,5…)
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from chatbot.engines.rag.retrieval import TOP_K, TimKiem  # noqa: E402

BO = ROOT / "data" / "rag" / "bo_danh_gia_tim.jsonl"
OUT = ROOT / "data" / "ket_qua"


def muc_theo_thu_tu(kq) -> list[int]:
    return list(dict.fromkeys(d.muc for d in kq))


def cham(tk: TimKiem, bo: list[dict], cach: str, k: int = TOP_K) -> tuple[dict, list[list]]:
    hit = rec = pre = mrr = 0.0
    dong = []
    for x in bo:
        dung = set(x["muc_dung"])
        top_k = muc_theo_thu_tu(tk.chi_tim(x["cau"], k, cach, kem_tham_chieu=False))
        top_10 = muc_theo_thu_tu(tk.chi_tim(x["cau"], 10, cach, kem_tham_chieu=False))
        trung = dung & set(top_k)
        hit += bool(trung)
        rec += len(trung) / len(dung)
        pre += len(trung) / len(top_k) if top_k else 0
        hang = next((r for r, m in enumerate(top_10, 1) if m in dung), None)
        mrr += 1 / hang if hang else 0
        dong.append([cach, x["cau"], " ".join(map(str, sorted(dung))), " ".join(map(str, top_k)),
                     "đúng" if trung else "SAI", hang or ""])
    n = len(bo)
    return {"cach": cach, "so_cau": n, f"hit@{k}": hit / n, f"recall@{k}": rec / n,
            f"precision@{k}": pre / n, "mrr@10": mrr / n}, dong


def main() -> None:
    bo = [json.loads(l) for l in BO.open() if l.strip()]
    tk = TimKiem()
    tong, chi_tiet = [], []
    for cach in ("bm25", "vector", "hybrid"):
        kq, dong = cham(tk, bo, cach)
        tong.append(kq)
        chi_tiet += dong
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "rag_tim.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["cach", "cau_khach", "muc_dung", f"muc_lay_duoc_top{TOP_K}", "ket_qua", "hang_muc_dung_dau_tien"])
        w.writerows(chi_tiet)
    with (OUT / "rag_tim_tong_hop.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(tong[0]))
        w.writeheader()
        w.writerows([{k: round(v, 3) if isinstance(v, float) else v for k, v in r.items()} for r in tong])

    print(f"Bộ đánh giá: {len(bo)} câu · k = {TOP_K} đoạn\n")
    print(f"| Cách tìm | Hit@{TOP_K} | Recall@{TOP_K} | Precision@{TOP_K} | MRR@10 |")
    print("|---|---|---|---|---|")
    for r in tong:
        v = list(r.values())[2:]
        print(f"| {r['cach']} | " + " | ".join(f"{x:.0%}" if i < 3 else f"{x:.2f}" for i, x in enumerate(v)) + " |")
    print(f"\nChi tiết từng câu: {OUT / 'rag_tim.csv'}")


if __name__ == "__main__":
    main()
