"""RAG — GIAI ĐOẠN 1: INDEXING (chuẩn bị dữ liệu, chạy 1 lần / mỗi khi tài liệu đổi).

    python -m chatbot.engines.rag.indexing          # dựng lại chỉ mục + ghi file kiểm tra

Bước 1. Load      — đọc tài liệu shop (haiphat_core/tai_lieu_shop.txt, riêng tư)
Bước 2. Clean     — bỏ mục/câu chỉ dành cho nhân viên & hệ thống (payload, webhook, sheet, lệnh kl/bl),
                    dịch tên field ("phu_kien = 0") sang lời thường ("không có phụ kiện") thay vì xoá cả câu,
                    che thông tin khách thật trong ví dụ, đổi "tôi" → "chủ shop", gọn khoảng trắng.
                    KHÔNG sửa giá, quy tắc, câu mẫu, tin cố định.
Bước 3. Chunking  — cắt theo MỤC; mục dài cắt tiếp theo đoạn / câu (≤ DOAN_TOI_DA ký tự), mỗi đoạn mang tên mục
Bước 4. Embedding — bge-m3 (qua Ollama) biến mỗi đoạn thành vector 1024 chiều
Bước 5. Store     — lưu vector + nội dung + metadata (mục, tên mục) vào Vector Database ChromaDB (data/rag/chroma)

File để người kiểm tra (data/rag/, chỉ trên máy):
- tai_lieu_sach.txt  — tài liệu sau bước 2 (so với bản gốc để duyệt)
- da_lam_sach.csv    — từng thứ bước 2 đã xoá / thay, kèm lý do
- cac_doan.csv       — các đoạn sau bước 3
"""
from __future__ import annotations

import csv
import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[3]
RAG_DIR = ROOT / "data" / "rag"
TEN_KHO = "tai_lieu_shop"

DOAN_TOI_DA = 1500  # ký tự / đoạn
# Mục chỉ dành cho nhân viên / hệ thống — bot trả lời khách không cần (0 = phần mở đầu "bạn là trợ lý của tôi")
MUC_BO = {0, 33, 34, 35, 36, 37, 38, 39, 40, 49, 54}
# Tên field trong luật nghiệp vụ → lời thường (giữ được luật, chỉ bỏ cách viết dành cho hệ thống)
DICH_FIELD = [
    (re.compile(r'\bbat\s*=\s*""'), "không có bạt"),
    (re.compile(r'"bat"\s*:\s*'), ""),
    (re.compile(r"\bfield bat\b", re.I), "mô tả bạt trong đơn"),
    (re.compile(r"\btien_hang\s*=\s*0\b"), "tiền bạt 0 đồng"),
    (re.compile(r"\bphu_kien\s*=\s*0\b"), "không có phụ kiện"),
    (re.compile(r"\bphu_kien\s*=\s*(\d+|số bộ)"), r"\1 bộ phụ kiện"),
    (re.compile(r"\bphu_kien\s*=\s*1\b"), "1 bộ phụ kiện"),
    (re.compile(r'\bghi_chu\s*=\s*""'), "ghi chú để trống"),
    (re.compile(r"\bphi_ship\s*=\s*0\b"), "miễn ship"),
    (re.compile(r"\btong_tien\s*=\s*(\d+)"), r"tổng \1 đồng"),
    (re.compile(r"\s*\((?:khi )?(?:tôi|chủ shop) gõ “kl”\)"), ""),
    (re.compile(r"\bTIN [12]: "), ""),  # nhãn đánh số tin cố định — model nhỏ chép cả nhãn vào tin gửi khách
]
# Câu (hoặc 1 mắt trong chuỗi "A → B → C") còn nhắc thứ nội bộ → xoá (so trên chữ thường)
CAU_NOI_BO = re.compile(
    r"payload|webhook|json|\bfield\b|\bkey\b|sheet|\bform\b|tien_hang|phu_kien|ghi_chu|tong_tien|"
    r"\bkl\b|\bbl\b|lệnh nội bộ|tool gửi")
JSON_OBJ = re.compile(r"(?:(?:Payload nội bộ|Dữ liệu)\s*:\s*)?\{[^{}]*\}")
# Thông tin khách thật dùng làm ví dụ → chỗ trống giống các mẫu khác trong tài liệu
CHE = [
    (re.compile(r"(Tên người nhận|Tên): (?!\[)(.+?)(?= (?:Số liên hệ|SĐT):)"), r"\1: [tên]"),
    (re.compile(r"(?<![\d.])0\d{9}(?!\d)"), "[số điện thoại]"),
    (re.compile(r"Địa chỉ: (?!\[)(.+?)(?= (?:Lưu ý|Phụ kiện|Ghi chú|Bạt):)"), "Địa chỉ: [địa chỉ]"),
]
DOI_NGOI = [(re.compile(r"\btôi\b"), "chủ shop"), (re.compile(r"\bTôi\b"), "Chủ shop"), (re.compile(r"\bTÔI\b"), "CHỦ SHOP")]


@dataclass
class Doan:
    id: str
    muc: int        # số mục trong tài liệu
    ten: str        # tên mục, vd "7. QUY TẮC BÁO GIÁ"
    noi_dung: str   # nội dung đoạn (dòng đầu = tên mục)


# ---------------------------------------------------------------------------------------- Bước 1. Load
def b1_load() -> str:
    import haiphat_core
    return (Path(haiphat_core.__file__).parent / "tai_lieu_shop.txt").read_text(encoding="utf-8-sig")


# ---------------------------------------------------------------------------------------- Bước 2. Clean
def tach_muc(text: str) -> list[tuple[int, str, list[str]]]:
    """Tiêu đề mục = dòng "số. CHỮ IN HOA" (vd "7. QUY TẮC BÁO GIÁ", "35. QUY TẮC FIELD “tien_hang”")."""
    muc_re = re.compile(r"^(\d+)\. (.+)$")
    cac_muc: list[tuple[int, str, list[str]]] = [(0, "MỞ ĐẦU", [])]
    for line in text.splitlines():
        s = line.strip()
        khong_ngoac = re.sub(r"“[^”]*”", "", s)  # tiêu đề có thể chứa tên field viết thường trong ngoặc kép
        if muc_re.match(s) and khong_ngoac == khong_ngoac.upper():
            cac_muc.append((int(muc_re.match(s).group(1)), s, []))
        else:
            cac_muc[-1][2].append(line)
    return cac_muc


def tach_cau(line: str) -> list[str]:
    return [c for c in re.split(r"(?<=[.!?])\s+", line) if c.strip()]


def b2_clean(text: str) -> tuple[list[tuple[int, str, str]], list[list]]:
    """→ (các mục đã sạch [(số, tên, nội dung)], nhật ký [(mục, việc, nội dung cũ)])."""
    sach, nhat_ky = [], []
    for so, ten, dong in tach_muc(text):
        if so in MUC_BO:
            nhat_ky.append([so, "bỏ cả mục (chỉ dành cho nhân viên / hệ thống)", ten])
            continue
        giu = []
        for line in dong:
            line = line.strip()
            for m in JSON_OBJ.findall(line):
                nhat_ky.append([so, "xoá dữ liệu JSON mẫu", m[:200]])
            line = JSON_OBJ.sub("", line)
            for pat, thay in CHE:
                for m in pat.finditer(line):
                    nhat_ky.append([so, "che thông tin khách", m.group(0)[:200]])
                line = pat.sub(thay, line)
            for pat, thay in DICH_FIELD:
                for m in pat.finditer(line):
                    nhat_ky.append([so, "dịch tên field sang lời thường", m.group(0)])
                line = pat.sub(thay, line)
            cau_giu = []
            for c in tach_cau(line):
                if not CAU_NOI_BO.search(c.lower()):
                    cau_giu.append(c)
                elif "→" in c:  # chuỗi bước: chỉ bỏ mắt nội bộ, giữ các bước khác
                    mat = c.split("→")
                    bo = [m for m in mat if CAU_NOI_BO.search(m.lower())]
                    nhat_ky += [[so, "xoá câu nội bộ", m.strip()[:200]] for m in bo]
                    con = [m.strip() for m in mat if m not in bo]
                    if con:
                        cau_giu.append(" → ".join(con))
                else:
                    nhat_ky.append([so, "xoá câu nội bộ", c[:200]])
            line = " ".join(cau_giu)
            for pat, thay in DOI_NGOI:
                line = pat.sub(thay, line)
            line = re.sub(r"\s+", " ", line).strip()
            if line:
                giu.append(line)
        sach.append((so, ten, "\n".join(giu)))
    return sach, nhat_ky


# ---------------------------------------------------------------------------------------- Bước 3. Chunking
def b3_chunk(cac_muc: list[tuple[int, str, str]]) -> list[Doan]:
    ra = []
    for so, ten, noi_dung in cac_muc:
        manh = []  # đơn vị nhỏ nhất để ghép: dòng; dòng quá dài thì tách theo câu
        for line in noi_dung.split("\n"):
            manh += tach_cau(line) if len(line) > DOAN_TOI_DA else [line]
        doan, cur = [], ""
        for m in manh:
            if cur and len(cur) + len(m) + 1 > DOAN_TOI_DA:
                doan.append(cur)
                cur = ""
            cur = f"{cur}\n{m}" if cur else m
        if cur:
            doan.append(cur)
        ra += [Doan(f"muc{so}-{i}", so, ten, f"{ten}{' (tiếp)' if i else ''}\n{d}") for i, d in enumerate(doan)]
    return ra


# ---------------------------------------------------------------------------------------- Bước 4. Embedding
def ollama_url() -> str:
    return os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")


def embed_model() -> str:
    return os.environ.get("RAG_EMBED_MODEL", "bge-m3")


def b4_embed(texts: list[str]) -> list[list[float]]:
    """Dùng chung cho bước 4 (đoạn tài liệu) và bước 7 (câu hỏi) — CÙNG model thì vector mới so được."""
    r = requests.post(f"{ollama_url()}/api/embed", json={"model": embed_model(), "input": texts}, timeout=600)
    r.raise_for_status()
    return r.json()["embeddings"]


# ---------------------------------------------------------------------------------------- Bước 5. Store
def mo_db():
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(path=str(RAG_DIR / "chroma"), settings=Settings(anonymized_telemetry=False))


def b5_store(doan: list[Doan], vec: list[list[float]], khoa: str):
    db = mo_db()
    if TEN_KHO in [c.name for c in db.list_collections()]:
        db.delete_collection(TEN_KHO)
    col = db.create_collection(TEN_KHO, metadata={"hnsw:space": "cosine", "khoa": khoa, "model": embed_model()})
    col.add(ids=[d.id for d in doan], documents=[d.noi_dung for d in doan], embeddings=vec,
            metadatas=[{"muc": d.muc, "ten": d.ten} for d in doan])
    return col


# ---------------------------------------------------------------------------------------- Chạy cả giai đoạn
def khoa_tai_lieu(text: str) -> str:
    """Đổi tài liệu / luật làm sạch / model embedding → khoá đổi → dựng lại chỉ mục."""
    luat = repr(("v2", MUC_BO, CAU_NOI_BO.pattern, [p.pattern for p, _ in DICH_FIELD], DOAN_TOI_DA, embed_model()))
    return hashlib.sha1((text + luat).encode()).hexdigest()


def lay_kho(dung_lai: bool = False, in_ra=lambda *a: None):
    """Trả collection ChromaDB; chưa có hoặc tài liệu đã đổi thì chạy lại bước 1–5."""
    text = b1_load()
    khoa = khoa_tai_lieu(text)
    db = mo_db()
    if not dung_lai and TEN_KHO in [c.name for c in db.list_collections()]:
        col = db.get_collection(TEN_KHO)
        if (col.metadata or {}).get("khoa") == khoa:
            return col
    in_ra(f"Bước 1. Load: {len(text):,} ký tự")
    cac_muc, nhat_ky = b2_clean(text)
    tong_sach = sum(len(n) for _, _, n in cac_muc)
    in_ra(f"Bước 2. Clean: giữ {len(cac_muc)} mục, {tong_sach:,} ký tự — "
          + ", ".join(f"{k} {sum(1 for r in nhat_ky if r[1] == k)}" for k in dict.fromkeys(r[1] for r in nhat_ky)))
    doan = b3_chunk(cac_muc)
    in_ra(f"Bước 3. Chunking: {len(doan)} đoạn, dài nhất {max(len(d.noi_dung) for d in doan)} ký tự")
    vec = b4_embed([d.noi_dung for d in doan])
    in_ra(f"Bước 4. Embedding: {len(vec)} vector × {len(vec[0])} chiều ({embed_model()})")
    col = b5_store(doan, vec, khoa)
    in_ra(f"Bước 5. Store: ChromaDB '{TEN_KHO}' — {col.count()} bản ghi ({RAG_DIR / 'chroma'})")

    RAG_DIR.mkdir(parents=True, exist_ok=True)
    (RAG_DIR / "tai_lieu_sach.txt").write_text("\n\n".join(f"{t}\n{n}" for _, t, n in cac_muc) + "\n")
    with (RAG_DIR / "da_lam_sach.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["muc", "viec", "noi_dung_cu"])
        w.writerows(nhat_ky)
    with (RAG_DIR / "cac_doan.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "muc", "so_ky_tu", "noi_dung"])
        w.writerows([d.id, d.muc, len(d.noi_dung), d.noi_dung] for d in doan)
    return col


if __name__ == "__main__":
    import time

    t = time.time()
    lay_kho(dung_lai=True, in_ra=print)
    print(f"Xong sau {time.time() - t:.0f}s → xem {RAG_DIR}/tai_lieu_sach.txt, da_lam_sach.csv, cac_doan.csv")
