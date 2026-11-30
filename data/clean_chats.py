"""Làm sạch hội thoại thô → dữ liệu train/test. Dữ liệu khách chỉ nằm trên máy này.

    .venv/bin/python data/clean_chats.py

Ra:
  data/clean/chats.jsonl        mỗi dòng 1 hội thoại: {id, chot, turns:[{role: khach|shop, text}]}
  tests/real_messages.jsonl     ~300 tin khách (đã ẩn thông tin) để đo độ chính xác extractor
"""
from __future__ import annotations

import json
import random
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from haiphat_core.extractor import PHONE_RE, bo_dau, extract  # noqa: E402

sys.path.insert(0, str(ROOT / "data"))
from _env import load_env, need  # noqa: E402

load_env()
PAGE_ID = need("FB_PAGE_ID")
RAW = ROOT / "data" / "raw" / "chats.jsonl"
OUT = ROOT / "data" / "clean" / "chats.jsonl"
TEST_OUT = ROOT / "tests" / "real_messages.jsonl"

# tin tự động / hệ thống (so trên bản bỏ dấu, chữ thường)
AUTO = [
    r"da tra loi mot quang cao",
    r"^chao .{0,40}! xuong bat hai phat",
    r"^chao .{0,40}, hien ben minh dang co uu dai",
    r"^da them nhan tu dong",
    r"^da dat giai doan",
    r"^#chotdon\s*$",
    r"^tienloi\s*$",
    r"facebook tao doan chat nay",
    r"ban da bo lo cuoc goi",
    r"ban co the goi cho",
]


def norm(s: str) -> str:
    return bo_dau(unicodedata.normalize("NFC", s).lower()).strip()


def mask(text: str, names: list[str]) -> str:
    text = PHONE_RE.sub("<SDT>", text)
    for n in names:
        for part in {n, *n.split()}:
            if len(part) >= 3:
                text = re.sub(rf"(?<!\w){re.escape(part)}(?!\w)", "<TEN>", text)
    # dòng có nhãn trong tin xác nhận đơn
    text = re.sub(r"(?im)^(tên người nhận|số liên hệ|địa chỉ)\s*:.*$", lambda m: f"{m.group(1)}: <AN>", text)
    return text


def mask_address(text: str) -> str:
    ex = extract(text)
    if ex.dia_chi and len(ex.dia_chi) > 8 and ex.dia_chi in text:
        text = text.replace(ex.dia_chi, "<DIA_CHI>")
    if ex.ten and ex.ten in text and ex.sdt:
        text = text.replace(ex.ten, "<TEN>")
    return text


ADDR_LINE = re.compile(r"\b(xa|phuong|huyen|tinh|tp|tx|thon|xom|ap|ngo|ngach|so nha|to dan pho|tdp|khu pho|kp|"
                       r"thi tran|thi xa|duong|quan)\b")


def _la_dia_chi(line: str, co_sdt: bool) -> bool:
    n = norm(line)
    k = len(ADDR_LINE.findall(n))
    return k >= 2 or (k >= 1 and (co_sdt or n.count(",") >= 3))


def mask_address_lines(text: str) -> str:
    """Ẩn cả dòng nếu trông như địa chỉ (kể cả không dấu, viết tắt): ≥2 từ chỉ địa chỉ, hoặc 1 từ + có SĐT
    trong cùng lượt, hoặc 1 từ + nhiều dấu phẩy ("thôn 5, gia lâm, nam ban, lâm hà")."""
    co_sdt = "<SDT>" in text
    return "\n".join("<DIA_CHI>" if _la_dia_chi(line, co_sdt) else line for line in text.split("\n"))


def convert(conv: dict) -> dict | None:
    names = [p["name"] for p in conv.get("participants", {}).get("data", []) if p.get("id") != PAGE_ID]
    turns: list[dict] = []
    chot = False
    for m in conv.get("messages", []):
        role = "shop" if m.get("from", {}).get("id") == PAGE_ID else "khach"
        text = (m.get("message") or "").strip()
        n = norm(text)
        if n.startswith("#chotdon") or n.startswith("tong don"):
            chot = True
        if any(re.search(p, n) for p in AUTO):
            continue
        atts = [a.get("mime_type", "") for a in m.get("attachments", {}).get("data", [])]
        tags = ["<ANH>" if t.startswith("image") else "<VIDEO>" if t.startswith("video")
                else "<AUDIO>" if t.startswith("audio") else "<FILE>" for t in atts]
        if m.get("sticker") and not text:
            continue
        if role == "khach":
            text = mask_address(text)
        text = mask(text, names)
        text = " ".join([text, *tags]).strip()
        if not text:
            continue
        if turns and turns[-1]["role"] == role:
            if text != turns[-1]["text"].split("\n")[-1]:  # bỏ tin lặp liền nhau
                turns[-1]["text"] += "\n" + text
        else:
            turns.append({"role": role, "text": text})
    for t in turns:  # sau khi gộp: địa chỉ và SĐT hay nằm ở 2 tin liền nhau
        if t["role"] == "khach":
            t["text"] = mask_address_lines(t["text"])
    if not any(t["role"] == "khach" for t in turns):
        return None
    return {"id": conv["id"], "chot": chot, "turns": turns}


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    convs = [convert(json.loads(l)) for l in RAW.open() if l.strip()]
    convs = [c for c in convs if c]
    with OUT.open("w") as f:
        for c in convs:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")

    msgs = [t["text"] for c in convs for t in c["turns"] if t["role"] == "khach" and len(t["text"]) > 1]
    random.seed(0)
    sample = random.sample(msgs, min(300, len(msgs)))
    with TEST_OUT.open("w") as f:
        for m in sample:
            f.write(json.dumps({"text": m}, ensure_ascii=False) + "\n")

    n_turn = sum(len(c["turns"]) for c in convs)
    print(f"{len(convs)} hội thoại, {n_turn} lượt, {sum(c['chot'] for c in convs)} hội thoại chốt đơn")
    print(f"→ {OUT}\n→ {TEST_OUT} ({len(sample)} tin khách)")


if __name__ == "__main__":
    main()
