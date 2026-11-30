"""Chọn phương pháp bằng biến môi trường CHATBOT_ENGINE (mặc định: rules).

Thêm phương pháp mới: tạo file engines/<ten>.py có class theo giao diện `base.Engine`, rồi đăng ký ở ENGINES.
"""
from __future__ import annotations

import os

from .base import Engine
from .rules import RulesEngine

ENGINES: dict[str, type] = {
    "rules": RulesEngine,
}


def get_engine(name: str | None = None) -> Engine:
    name = name or os.environ.get("CHATBOT_ENGINE", "rules")
    if name not in ENGINES:
        raise ValueError(f"Không có engine '{name}'. Có: {', '.join(ENGINES)}")
    return ENGINES[name]()
