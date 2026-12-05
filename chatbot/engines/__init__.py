"""Chọn phương pháp bằng biến môi trường CHATBOT_ENGINE (mặc định: rules).

Thêm phương pháp mới: tạo thư mục engines/<ten>/ (engine.py + README.md), rồi đăng ký ở ENGINES. Xem README.md.
"""
from __future__ import annotations

import os

from .base import Engine
from .finetune import FinetuneEngine
from .llm import LLMEngine
from .rag import RAGEngine
from .routing import RoutingEngine
from .rules import RulesEngine

ENGINES: dict[str, type] = {
    "rules": RulesEngine,   # phương pháp 1 — thuần luật
    "llm": LLMEngine,       # phương pháp 2 — LLM thuần: LLM tự hiểu + tự trả lời, không dùng luật
    "routing": RoutingEngine,  # phương pháp 3 — Routing: luật trước, câu khó → LLM thuần
    "rag": RAGEngine,       # phương pháp 4 — RAG: tìm đoạn tài liệu shop liên quan → LLM tự trả lời
    "finetune": FinetuneEngine,  # phương pháp 5 — Fine-tune: Qwen3-1.7B học từ hội thoại thật (QLoRA)
}

try:  # phương pháp 6 — Agent (LangGraph): cần cài repo haiphat-agent (uv pip install -e ../haiphat-agent)
    from .agent import AgentEngine
    ENGINES["agent"] = AgentEngine
except ImportError:
    pass


def get_engine(name: str | None = None) -> Engine:
    name = name or os.environ.get("CHATBOT_ENGINE", "rules")
    if name not in ENGINES:
        raise ValueError(f"Không có engine '{name}'. Có: {', '.join(ENGINES)}")
    return ENGINES[name]()
