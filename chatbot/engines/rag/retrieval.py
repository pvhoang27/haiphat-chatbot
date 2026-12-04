"""RAG — GIAI ĐOẠN 2 (phần tìm): Bước 7 Query Embedding + Bước 8 Retrieval.

(Bước 6 User Query, 9 Augmentation, 10 Generation nằm ở engine.py.)

Bước 7. Query Embedding — câu tìm → vector, bằng CÙNG model bge-m3 như lúc indexing (indexing.b4_embed)
Bước 8. Retrieval — HYBRID SEARCH, 2 cách tìm rồi trộn thứ hạng:
        · Vector search trong ChromaDB (cosine): so NGHĨA — "cửa hàng ở đâu" ≈ mục "SHOP/ĐẠI LÝ"
        · BM25 (từ khoá, bỏ dấu) trên chính các đoạn lưu trong ChromaDB: bắt đúng số / mã — "phi 60", "ngang 7m"
        · Trộn bằng RRF (Reciprocal Rank Fusion): điểm = Σ 1/(RRF_K + thứ hạng) → lấy TOP_K đoạn,
          luôn giữ hạng 1 của mỗi cách tìm
        · Kèm tham chiếu: đoạn nhắc "MỤC 14" → kèm mục 14 (nếu còn chỗ, tổng ≤ NGAN_SACH ký tự)
        · NGỮ CẢNH CỐ ĐỊNH: mục 5 (Giá) + 15 (Quy trình chốt đơn) LUÔN có trong prompt, không tìm.
          Lý do: câu khách như "cao 3 ngang 4 xám" không có chữ nào giống mục Giá → tìm không ra,
          nhưng tin nào cũng cần giá + biết đang ở bước nào. Phần tìm chỉ xếp các mục CÒN LẠI.
        Ollama / embedding lỗi lúc tìm → chỉ dùng BM25 (vẫn trả lời được).

Thử: python -m chatbot.engines.rag.retrieval "ngang 7m cao 3m bao nhiêu tiền"
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

import requests

from .indexing import b4_embed, lay_kho

MUC_CO_DINH = (5, 15)  # Giá + Quy trình chốt đơn: luôn đưa vào prompt (~3.000 ký tự)
TOP_K = 3            # số đoạn TÌM được đưa vào prompt (chưa kể mục cố định + mục kèm theo tham chiếu)
NGAN_SACH = 6000     # ký tự tối đa cho phần TÌM được (3 đoạn ~1.500 + chỗ cho 1 mục tham chiếu)
SO_UNG_VIEN = 20     # mỗi cách tìm lấy 20 ứng viên trước khi trộn
RRF_K = 60           # hằng số RRF chuẩn (đã giữ hạng 1 mỗi cách tìm nên không cần chỉnh nhỏ — 60 hay 10 đều 11/13 câu thử)


@dataclass
class KetQua:
    id: str
    muc: int
    ten: str
    noi_dung: str
    diem: float = 0.0      # điểm RRF (0 = được kèm theo tham chiếu)
    nguon: str = ""        # "vector+bm25" | "vector" | "bm25" | "tham chiếu"


def bo_dau(s: str) -> str:
    s = unicodedata.normalize("NFC", s).lower().replace("đ", "d")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def tach_tu(s: str) -> list[str]:
    """Bỏ dấu (khách hay gõ không dấu), tách chữ / số riêng: "7m" → "7", "m"."""
    return re.findall(r"[a-z]+|\d+", bo_dau(s))


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = [Counter(d) for d in docs], k1, b
        self.len = [len(d) for d in docs]
        self.avg = sum(self.len) / len(docs)
        df = Counter(t for d in self.docs for t in d)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def diem(self, q: list[str]) -> list[float]:
        ra = []
        for d, L in zip(self.docs, self.len):
            s = 0.0
            for t in set(q):
                if t in d:
                    tf = d[t]
                    s += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * L / self.avg))
            ra.append(s)
        return ra


class TimKiem:
    def __init__(self):
        self.col = lay_kho(in_ra=print)  # Vector DB (tự chạy bước 1–5 nếu chưa có / tài liệu đổi)
        g = self.col.get(include=["documents", "metadatas"])
        self.doan = [KetQua(i, m["muc"], m["ten"], d) for i, d, m in zip(g["ids"], g["documents"], g["metadatas"])]
        self.theo_id = {d.id: d for d in self.doan}
        self.co_dinh = [KetQua(d.id, d.muc, d.ten, d.noi_dung, 0.0, "cố định") for d in self.doan
                        if d.muc in MUC_CO_DINH]
        id_co_dinh = {d.id for d in self.co_dinh}
        self.tim_trong = [i for i, d in enumerate(self.doan) if d.id not in id_co_dinh]  # chỉ tìm mục còn lại
        self.bm25 = BM25([tach_tu(d.noi_dung) for d in self.doan])

    def tim(self, cau: str, top_k: int = TOP_K) -> list[KetQua]:
        """Ngữ cảnh đưa vào prompt = mục cố định + các đoạn tìm được."""
        try:
            return self.co_dinh + self.chi_tim(cau, top_k)
        except Exception as e:  # tiến trình khác (vd server demo) vừa dựng lại chỉ mục → mở lại rồi tìm lại
            if type(e).__name__ != "NotFoundError":
                raise
            self.__init__()
            return self.co_dinh + self.chi_tim(cau, top_k)

    def chi_tim(self, cau: str, top_k: int = TOP_K, cach: str = "hybrid",
                kem_tham_chieu: bool = True) -> list[KetQua]:
        """Chỉ phần TÌM (bước 7–8), không gồm mục cố định — dùng để chấm metric phần tìm.
        cach = "hybrid" | "vector" | "bm25" (để so sánh từng cách tìm)."""
        bang: dict[str, list[str]] = {}
        id_co_dinh = {d.id for d in self.co_dinh}
        # Bước 7 + 8a: vector search trong ChromaDB
        try:
            if cach == "bm25":
                raise ValueError("chỉ dùng BM25")
            q_vec = b4_embed([cau])[0]
            kq = self.col.query(query_embeddings=[q_vec], n_results=SO_UNG_VIEN + len(id_co_dinh))
            bang["vector"] = [i for i in kq["ids"][0] if i not in id_co_dinh][:SO_UNG_VIEN]
        except (requests.RequestException, KeyError, ValueError):
            pass
        # Bước 8b: BM25
        d = self.bm25.diem(tach_tu(cau))
        if cach != "vector":
            bang["bm25"] = [self.doan[i].id for i in sorted(self.tim_trong, key=lambda i: -d[i])[:SO_UNG_VIEN] if d[i] > 0]
        # Bước 8c: trộn RRF
        rrf: Counter = Counter()
        nguon: dict[str, list[str]] = {}
        for ten, ids in bang.items():
            for r, i in enumerate(ids):
                rrf[i] += 1 / (RRF_K + r + 1)
                nguon.setdefault(i, []).append(ten)
        # Hạng 1 của MỖI cách tìm luôn được giữ (RRF hay để 1 đoạn đứng đầu một cách bị lấn bởi đoạn
        # đứng hạng vừa ở cả hai cách — vd "cửa hàng ở đâu": vector xếp mục Đại lý hạng 1, BM25 không thấy)
        uu_tien = list(dict.fromkeys(ids[0] for ids in bang.values() if ids))
        thu_tu = uu_tien + [i for i, _ in rrf.most_common() if i not in uu_tien]
        chon = []
        for i in sorted(thu_tu[:top_k], key=lambda i: -rrf[i]):
            s = rrf[i]
            k = self.theo_id[i]
            chon.append(KetQua(k.id, k.muc, k.ten, k.noi_dung, round(s, 4), "+".join(nguon[i])))
        return self._kem_tham_chieu(chon) if kem_tham_chieu else chon

    def _kem_tham_chieu(self, chon: list[KetQua]) -> list[KetQua]:
        """Bước 8d: đoạn nào nhắc "MỤC 14" thì kèm mục 14 (nếu chưa có và còn ngân sách ký tự)."""
        ra, tong = [], 0
        for d in chon:
            if tong + len(d.noi_dung) <= NGAN_SACH:
                ra.append(d)
                tong += len(d.noi_dung)
        da_co = {d.id for d in ra} | {d.id for d in self.co_dinh}
        for d in list(ra):
            for so in map(int, re.findall(r"MỤC (\d+)", d.noi_dung)):
                for t in (x for x in self.doan if x.muc == so):
                    if t.id not in da_co and tong + len(t.noi_dung) <= NGAN_SACH:
                        ra.append(KetQua(t.id, t.muc, t.ten, t.noi_dung, 0.0, "tham chiếu"))
                        da_co.add(t.id)
                        tong += len(t.noi_dung)
        return ra


if __name__ == "__main__":
    import sys

    tk = TimKiem()
    for k in tk.tim(" ".join(sys.argv[1:]) or "ngang 7m cao 3m bao nhiêu tiền"):
        print(f"[{k.muc:>2}] {k.diem:.4f} {k.nguon:<12} {k.noi_dung[:120]!r}")
