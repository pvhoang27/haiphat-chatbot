"""Chọn phương pháp bằng biến môi trường CHATBOT_ENGINE (mặc định: rules).

Thêm phương pháp mới: tạo thư mục engines/<ten>/ (engine.py + README.md), rồi đăng ký ở ENGINES. Xem README.md.
"""
from __future__ import annotations

import os

from .base import Engine
from .hybrid import HybridEngine
from .llm import LLMEngine
from .routing import RoutingEngine
from .rules import RulesEngine

ENGINES: dict[str, type] = {
    "rules": RulesEngine,   # phương pháp 1 — thuần luật
    "llm": LLMEngine,       # phương pháp 2 — LLM thuần: LLM tự hiểu + tự trả lời, không dùng luật
    "routing": RoutingEngine,  # phương pháp 3 — Routing: luật trước, câu khó mới hỏi LLM
    "hybrid": HybridEngine, # LLM hiểu + luật kiểm chứng (bản trộn cũ v0.2-llm) — nền cho phương pháp 3 Routing
}


def get_engine(name: str | None = None) -> Engine:
    name = name or os.environ.get("CHATBOT_ENGINE", "rules")
    if name not in ENGINES:
        raise ValueError(f"Không có engine '{name}'. Có: {', '.join(ENGINES)}")
    return ENGINES[name]()
