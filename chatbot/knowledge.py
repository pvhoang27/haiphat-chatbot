"""Kho "câu người thật đã dạy" — mỗi lần nhân viên trả lời câu khó và tick "Dạy bot".

Lưu ở data/learned.jsonl (chỉ trên máy, đã gitignore). Bước RAG sẽ tìm trong kho này.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "data" / "learned.jsonl"


def add(question: str, answer: str, khach: str = "") -> dict:
    item = {"q": question.strip(), "a": answer.strip(), "khach": khach, "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    FILE.parent.mkdir(parents=True, exist_ok=True)
    with FILE.open("a") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def all_items() -> list[dict]:
    if not FILE.exists():
        return []
    return [json.loads(l) for l in FILE.open() if l.strip()]
