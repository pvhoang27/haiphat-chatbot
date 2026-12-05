"""Trợ lý chốt đơn Hải Phát — giao diện web dán tin khách → câu trả lời soạn sẵn.

    .venv/bin/uvicorn chatbot.app:app --port 8000      → http://localhost:8000
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
for line in (ROOT / ".env").read_text().splitlines() if (ROOT / ".env").exists() else []:
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

from haiphat_core import rules as R  # noqa: E402
from chatbot.engines import ENGINES, get_engine  # noqa: E402
from chatbot.goi_y import goi_y  # noqa: E402
from chatbot.state import Session, bo_qua_can_nguoi, lenh, shop_tra_loi, tra_loi_khach  # noqa: E402

DB = ROOT / "data" / "sessions.json"
_lock = threading.Lock()
_engines: dict = {}  # mỗi phương pháp tạo 1 lần, dùng lại (LLM nạp prompt + cache)


def engine(name: str | None):
    name = name or os.environ.get("CHATBOT_ENGINE", "rules")
    if name not in _engines:
        _engines[name] = get_engine(name)
    return _engines[name]
app = FastAPI(title="Trợ lý chốt đơn Hải Phát")


def _load() -> dict[str, Session]:
    if not DB.exists():
        return {}
    return {k: Session.from_dict(v) for k, v in json.loads(DB.read_text()).items()}


SESSIONS = _load()


def _save() -> None:
    DB.parent.mkdir(exist_ok=True)
    tmp = DB.with_suffix(".tmp")
    tmp.write_text(json.dumps({k: s.to_dict() for k, s in SESSIONS.items()}, ensure_ascii=False))
    tmp.replace(DB)


def _view(name: str, s: Session) -> dict:
    o = s.order
    return {
        "khach": name,
        "cho": s.cho,
        "can_nguoi": s.can_nguoi,
        "llm_tong": s.llm_tong,
        "chot": s.chot,
        "da_xac_nhan": s.da_xac_nhan,
        "da_gui_sheet": s.da_gui_sheet,
        "log": s.log,
        "don": {
            "tams": [{"loai": t.loai, "ngang": t.ngang, "cao": t.cao, "qty": t.qty, "chia": t.chia, "lon": t.lon}
                     for t in o.tams],
            "mua_bat": o.mua_bat,
            "payload": R.payload(o),
            "thieu": R.thieu_de_gui_sheet(o),
        },
    }


class Msg(BaseModel):
    khach: str
    text: str
    role: str = "khach"  # khach | lenh | shop
    engine: str | None = None  # phương pháp hiểu tin: rules | llm … (None = theo .env)
    day: bool = False    # role=shop: lưu câu trả lời vào kho "bot đã học"


@app.get("/")
def index():
    return FileResponse(ROOT / "chatbot" / "web" / "index.html")


@app.get("/api/engines")
def engines():
    mac_dinh = os.environ.get("CHATBOT_ENGINE", "rules")
    m = os.environ.get("OLLAMA_MODEL", "qwen3:1.7b")
    mo_ta = {"rules": "1. Luật (nhanh, không cần AI)",
             "llm": f"2. LLM thuần {m} (tự trả lời, chậm)",
             "routing": f"3. Routing: luật trước, câu khó → LLM thuần {m}",
             "rag": f"4. RAG: tìm tài liệu shop → LLM {m} trả lời (chậm)",
             "finetune": f"5. Fine-tune: {os.environ.get('FT_MODEL', 'haiphat-ft')} (học từ hội thoại thật của shop)",
             "agent": f"6. Agent: {os.environ.get('AGENT_MODEL', 'qwen3:1.7b')} tự gọi tool, tiền do code tính (rất chậm)"}
    return {"mac_dinh": mac_dinh, "ds": [{"ten": k, "mo_ta": mo_ta.get(k, k)} for k in ENGINES]}


@app.get("/api/sessions")
def sessions():
    return [{"khach": k, "can_nguoi": bool(s.can_nguoi), "chot": s.chot, "da_xac_nhan": s.da_xac_nhan, "da_gui_sheet": s.da_gui_sheet,
             "n": len(s.log)} for k, s in reversed(SESSIONS.items())]


@app.get("/api/session/{khach}")
def session(khach: str):
    s = SESSIONS.get(khach)
    if not s:
        raise HTTPException(404)
    return _view(khach, s)


@app.post("/api/msg")
def msg(m: Msg):
    name = m.khach.strip()
    if not name or not m.text.strip():
        raise HTTPException(400, "Thiếu tên khách hoặc nội dung")
    with _lock:
        s = SESSIONS.setdefault(name, Session())
        if m.role == "lenh":
            replies = lenh(s, m.text)
        elif m.role == "bo_qua":
            replies = bo_qua_can_nguoi(s)
        elif m.role == "shop":
            replies = shop_tra_loi(s, m.text, m.day, name)
        else:
            eng = engine(m.engine)
            replies = tra_loi_khach(s, m.text, eng)
            s.log[-1]["engine"] = eng.name + (f" → {eng.last_route}" if getattr(eng, "last_route", None) else "")
        SESSIONS[name] = SESSIONS.pop(name)  # đưa lên đầu danh sách
        _save()
        return {"replies": replies, **_view(name, s)}


class GoiY(BaseModel):
    khach: str


@app.post("/api/goi_y")
def api_goi_y(g: GoiY):
    """✨ Nháp câu trả lời cho tin đang chờ người (LLM). Chỉ để nhân viên sửa, không tự gửi."""
    s = SESSIONS.get(g.khach)
    if not s or not s.can_nguoi:
        raise HTTPException(400, "Không có tin nào đang chờ người trả lời")
    if s.goi_y_san:  # LLM thuần đã soạn sẵn câu khi báo cần người → dùng luôn, không gọi LLM lần nữa
        from chatbot.goi_y import kiem_tra_hua_hen
        return {"goi_y": s.goi_y_san, "canh_bao": kiem_tra_hua_hen(s.goi_y_san)}
    try:
        cau, canh_bao = goi_y(s.log, s.can_nguoi)
        return {"goi_y": cau, "canh_bao": canh_bao}
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(503, f"LLM không chạy được ({type(e).__name__}) — kiểm tra Ollama")


@app.delete("/api/session/{khach}")
def delete(khach: str):
    with _lock:
        SESSIONS.pop(khach, None)
        _save()
    return {"ok": True}
