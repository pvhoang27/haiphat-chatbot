"""Kho tài liệu của RAG: cắt tài liệu shop thành đoạn → tìm đoạn liên quan tới tin khách.

Tài liệu: haiphat_core/tai_lieu_shop.txt (riêng tư, chỉ trên máy — 56 mục nghiệp vụ của shop).

Ba bước, mỗi bước một hàm:
1. cat_doan()  — cắt theo MỤC ("7. QUY TẮC BÁO GIÁ"); mục dài thì cắt tiếp theo đoạn văn (≤ DOAN_TOI_DA ký tự),
                 mỗi đoạn mang theo tên mục. Bỏ các mục chỉ dành cho nhân viên / hệ thống (form, payload, webhook…).
2. Kho.tim()   — tìm KẾT HỢP 2 cách rồi trộn thứ hạng bằng RRF (Reciprocal Rank Fusion):
                 · BM25: so TỪ KHOÁ (bỏ dấu) — bắt đúng số đo, tên riêng ("phi 60", "ngang 7m")
                 · Embedding (bge-m3 qua Ollama): so NGHĨA — "bn tiền" ≈ "giá bao nhiêu"
                 Không có model embedding → chỉ dùng BM25 (vẫn chạy được).
3. Theo tham chiếu: đoạn tìm được có nhắc "MỤC 14" → kèm luôn mục 14 (nếu còn chỗ),
                 vì tài liệu hay dồn tin cố định / công thức vào một mục rồi trỏ tới.

Vector của tài liệu lưu ở data/rag/vector.json, tự tính lại khi tài liệu đổi.

Thử: python -m chatbot.engines.rag.kho "ngang 7m cao 3m bao nhiêu tiền"
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[3]
VECTOR_FILE = ROOT / "data" / "rag" / "vector.json"

DOAN_TOI_DA = 1500   # ký tự / đoạn
TOP_K = 4            # số đoạn đưa vào prompt (chưa kể mục kèm theo tham chiếu)
NGAN_SACH = 6000     # tổng ký tự tài liệu tối đa trong prompt
RRF_K = 10           # RRF: nhỏ hơn mức chuẩn 60 → đoạn đứng ĐẦU một cách tìm được ưu tiên hơn (kho chỉ 57 đoạn; thử tay 11/13 câu đúng, k=60 chỉ 10/13)
# Mục chỉ dành cho nhân viên / hệ thống — bot trả lời khách không cần, để trong kho chỉ gây nhiễu
MUC_BO = {33, 34, 35, 36, 37, 38, 39, 40, 49, 54}


@dataclass
class Doan:
    muc: int          # số mục trong tài liệu (0 = phần mở đầu)
    ten: str          # tên mục, vd "7. QUY TẮC BÁO GIÁ"
    noi_dung: str     # nội dung đoạn (đã có tên mục ở dòng đầu)


def nap_tai_lieu() -> str:
    import haiphat_core
    return (Path(haiphat_core.__file__).parent / "tai_lieu_shop.txt").read_text(encoding="utf-8-sig")


def cat_doan(text: str) -> list[Doan]:
    muc_re = re.compile(r"^(\d+)\. (.+)$")
    cac_muc: list[tuple[int, str, list[str]]] = [(0, "MỞ ĐẦU", [])]
    for line in text.splitlines():
        m = muc_re.match(line.strip())
        if m and line.strip() == line.strip().upper():  # tiêu đề mục viết HOA toàn bộ
            cac_muc.append((int(m.group(1)), line.strip(), []))
        else:
            cac_muc[-1][2].append(line)
    ra = []
    for so, ten, dong in cac_muc:
        if so == 0 or so in MUC_BO:
            continue
        doan, cur = [], ""
        for para in (p.strip() for p in "\n".join(dong).split("\n")):
            if not para:
                continue
            if cur and len(cur) + len(para) > DOAN_TOI_DA:
                doan.append(cur)
                cur = ""
            cur = f"{cur}\n{para}" if cur else para
        if cur:
            doan.append(cur)
        ra += [Doan(so, ten, f"{ten}{' (tiếp)' if i else ''}\n{d}") for i, d in enumerate(doan)]
    return ra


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


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) or 1)


class Kho:
    def __init__(self, url: str | None = None, model: str | None = None):
        self.url = (url or os.environ.get("OLLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.model = model or os.environ.get("RAG_EMBED_MODEL", "bge-m3")
        text = nap_tai_lieu()
        self.doan = cat_doan(text)
        self.bm25 = BM25([tach_tu(d.noi_dung) for d in self.doan])
        self.theo_muc = {}
        for d in self.doan:
            self.theo_muc.setdefault(d.muc, []).append(d)
        self.vec = self._nap_vector(hashlib.sha1((self.model + text).encode()).hexdigest())

    # ---- embedding -------------------------------------------------------------------------------
    def _embed(self, texts: list[str]) -> list[list[float]]:
        r = requests.post(f"{self.url}/api/embed", json={"model": self.model, "input": texts}, timeout=600)
        r.raise_for_status()
        return r.json()["embeddings"]

    def _nap_vector(self, khoa: str) -> list[list[float]] | None:
        """Đọc vector đã lưu; tài liệu / model đổi thì tính lại. Ollama hay model không có → None (chỉ BM25)."""
        if VECTOR_FILE.exists():
            d = json.loads(VECTOR_FILE.read_text())
            if d.get("khoa") == khoa:
                return d["vec"]
        try:
            vec = self._embed([d.noi_dung for d in self.doan])
        except (requests.RequestException, KeyError, ValueError):
            return None
        VECTOR_FILE.parent.mkdir(parents=True, exist_ok=True)
        VECTOR_FILE.write_text(json.dumps({"khoa": khoa, "model": self.model, "vec": vec}))
        return vec

    # ---- tìm ---------------------------------------------------------------------------------------
    def tim(self, cau_hoi: str, top_k: int = TOP_K) -> list[Doan]:
        hang: list[list[int]] = []  # mỗi cách tìm cho 1 bảng xếp hạng (chỉ số đoạn, tốt nhất trước)
        d_bm25 = self.bm25.diem(tach_tu(cau_hoi))
        hang.append([i for i in sorted(range(len(self.doan)), key=lambda i: -d_bm25[i]) if d_bm25[i] > 0])
        if self.vec:
            try:
                q = self._embed([cau_hoi])[0]
                d_vec = [cosine(q, v) for v in self.vec]
                hang.append(sorted(range(len(self.doan)), key=lambda i: -d_vec[i]))
            except (requests.RequestException, KeyError, ValueError):
                pass
        # RRF: điểm = Σ 1 / (RRF_K + thứ hạng) — đoạn đứng cao ở CẢ HAI cách sẽ lên đầu
        rrf: Counter = Counter()
        for h in hang:
            for r, i in enumerate(h):
                rrf[i] += 1 / (RRF_K + r + 1)
        chon = [self.doan[i] for i, _ in rrf.most_common(top_k)]
        return self._kem_tham_chieu(chon)

    def _kem_tham_chieu(self, chon: list[Doan]) -> list[Doan]:
        """Đoạn nào nhắc "MỤC 14" thì kèm mục 14 (nếu chưa có và còn ngân sách ký tự)."""
        ra, tong = [], 0
        for d in chon:
            if tong + len(d.noi_dung) <= NGAN_SACH:
                ra.append(d)
                tong += len(d.noi_dung)
        da_co = {id(d) for d in ra}
        for d in list(ra):
            for so in map(int, re.findall(r"MỤC (\d+)", d.noi_dung)):
                for t in self.theo_muc.get(so, []):
                    if id(t) not in da_co and tong + len(t.noi_dung) <= NGAN_SACH:
                        ra.append(t)
                        da_co.add(id(t))
                        tong += len(t.noi_dung)
        return ra


if __name__ == "__main__":
    import sys

    kho = Kho()
    print(f"{len(kho.doan)} đoạn · embedding: {'có (' + kho.model + ')' if kho.vec else 'KHÔNG — chỉ BM25'}")
    for d in kho.tim(" ".join(sys.argv[1:]) or "ngang 7m cao 3m bao nhiêu tiền"):
        print(f"--- [{d.muc}] {d.noi_dung[:160]!r}")
