"""Phương pháp 6 — AGENT: gọi agent LangGraph của repo `haiphat-agent` (cài: uv pip install -e ../haiphat-agent).

Agent tự quyết định gọi tool (ghi_tam, ghi_thong_tin, bao_gia, goi_nguoi); tiền do code tính.
Engine này chỉ nối agent với giao diện:
- Mỗi tin khách: đưa CẢ lịch sử chat (từ s.log) + đơn hiện tại (s.order) vào agent, chạy 1 lượt (thread mới)
  → không phụ thuộc bộ nhớ riêng của agent, khởi động lại server vẫn đúng.
- Agent gọi goi_nguoi (interrupt) → khung "CẦN NGƯỜI" + câu nháp của agent; nhân viên trả lời bằng "Shop trả lời",
  câu đó nằm trong lịch sử cho lượt sau.
- Đơn agent ghi → s.order (khung Đơn hàng bên phải). Các tool đã gọi → last_route (hiện dưới tin bot).
Biến môi trường: AGENT_MODEL (mặc định qwen3:1.7b), AGENT_THINK (mặc định 1 — 1.7B tắt thinking thì không gọi tool).
"""
from __future__ import annotations

import os
import uuid
from dataclasses import asdict

from haiphat_core import templates as T  # chỉ dùng ký hiệu giao diện CAN_NGUOI
from haiphat_agent.context import Context
from haiphat_agent.don import tu_dict
from haiphat_agent.graph import builder
from langgraph.checkpoint.memory import InMemorySaver


def lich_su(log: list[dict]) -> list[tuple[str, str]]:
    """Log giao diện → tin nhắn cho agent (bỏ khung cảnh báo của giao diện)."""
    ra = []
    for m in log:
        if m["role"] == "khach":
            ra.append(("user", m["text"]))
        elif m["role"] in ("bot", "shop"):
            t = m["text"] if isinstance(m["text"], list) else [m["text"]]
            cau = "\n\n".join(x for x in t if not x.startswith(("⚠️", "✅")))
            if cau:
                ra.append(("assistant", cau))
    return ra


class AgentEngine:
    name = "agent"
    tu_tra_loi = True  # tự viết câu trả lời, không đi qua quy trình chốt đơn của code

    def __init__(self):
        self.ctx = Context(model=os.environ.get("AGENT_MODEL", "qwen3:1.7b"),
                           think=os.environ.get("AGENT_THINK", "1") == "1",
                           ollama_url=os.environ.get("OLLAMA_URL", "http://localhost:11434"))
        self.graph = builder.compile(checkpointer=InMemorySaver())  # checkpointer: bắt buộc để dùng interrupt
        self.phuong_phap = f"Agent {self.ctx.model}: LLM tự gọi tool (ghi đơn, báo giá, chuyển người), tiền do code tính"
        self.last_route: str | None = None

    def tra_loi(self, s, text: str) -> list[str]:
        """s = Session (log đã có tin khách mới nhất)."""
        vao = lich_su(s.log)
        cfg = {"configurable": {"thread_id": uuid.uuid4().hex}, "recursion_limit": 25}
        try:
            kq = self.graph.invoke({"messages": vao, "don": asdict(s.order)}, cfg, context=self.ctx)
        except Exception as e:  # Ollama tắt / model lỗi → người trả lời
            self.last_route = "lỗi"
            s.can_nguoi, s.goi_y_san = text, None
            return [f"{T.CAN_NGUOI} — Agent lỗi ({type(e).__name__}: {e}).\nKhách: “{text}”"]

        buoc = [tc["name"] for m in kq["messages"][len(vao):] for tc in getattr(m, "tool_calls", None) or []]
        self.last_route = " → ".join(buoc) or "trả lời thẳng, không gọi tool"
        s.order = tu_dict(kq.get("don"))

        if "__interrupt__" in kq:
            hoi = kq["__interrupt__"][0].value
            s.can_nguoi, s.goi_y_san = text, hoi.get("cau_nhap") or None
            return [f"{T.CAN_NGUOI} — Agent: {hoi.get('ly_do') or 'cần người'}.\nKhách: “{text}”"]
        cau = str(kq["messages"][-1].content).strip()
        if not cau:
            s.can_nguoi, s.goi_y_san = text, None
            return [f"{T.CAN_NGUOI} — Agent không trả lời được.\nKhách: “{text}”"]
        return [cau]
