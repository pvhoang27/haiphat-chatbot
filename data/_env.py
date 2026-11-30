"""Đọc .env ở gốc repo (ID Page, đường dẫn token…) — không ghi cứng vào code."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env() -> None:
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def need(key: str) -> str:
    v = os.environ.get(key)
    if not v:
        raise SystemExit(f"Thiếu {key} trong .env (xem .env.example)")
    return v
