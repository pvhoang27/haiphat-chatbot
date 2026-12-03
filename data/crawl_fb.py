"""Tải toàn bộ hội thoại Messenger của Page qua Graph API.

Cấu hình trong .env: FB_PAGE_ID + (FB_PAGE_TOKEN hoặc FB_PAGES_JSON). KHÔNG in token ra màn hình.
Chạy lại được (resume): hội thoại đã tải và chưa có tin mới → bỏ qua; có tin mới (updated_time đổi) → tải lại,
ghi thêm 1 dòng mới (clean_chats.py chỉ lấy bản mới nhất của mỗi hội thoại).

    .venv/bin/python data/crawl_fb.py              # tải hết
    .venv/bin/python data/crawl_fb.py --max 20     # thử 20 hội thoại
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _env import load_env, need  # noqa: E402

load_env()

PAGE_ID = need("FB_PAGE_ID")
PAGES_JSON = Path(os.environ.get("FB_PAGES_JSON", ""))  # file JSON [{id, token}] — tuỳ chọn
VERSION = os.environ.get("FB_GRAPH_VERSION", "v21.0")
GRAPH = f"https://graph.facebook.com/{VERSION}"
OUT = Path(__file__).parent / "raw" / "chats.jsonl"
TRANSIENT = {1, 2, 4, 17, 32, 613}
MSG_FIELDS = "id,created_time,from,message,attachments{mime_type,name},sticker"


def load_token() -> str:
    tok = os.environ.get("FB_PAGE_TOKEN")
    if tok:
        return tok
    if not PAGES_JSON.is_file():
        raise SystemExit("Thiếu FB_PAGE_TOKEN hoặc FB_PAGES_JSON trong .env")
    pages = json.loads(PAGES_JSON.read_text())
    for p in pages:
        if str(p.get("id")) == PAGE_ID and p.get("token"):
            return p["token"]
    raise SystemExit(f"Không tìm thấy token của Page {PAGE_ID} trong {PAGES_JSON}")


def graph(url: str, params: dict | None = None, attempt: int = 0) -> dict:
    try:
        r = requests.get(url, params=params, timeout=60)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        if attempt < 4:
            time.sleep(2 ** attempt)
            return graph(url, params, attempt + 1)
        raise SystemExit(f"Lỗi mạng: {type(e).__name__}")
    err = data.get("error")
    if err:
        if err.get("code") in TRANSIENT and attempt < 4:
            wait = 30 * (attempt + 1) if err.get("code") in (4, 17, 32, 613) else 2 ** attempt
            print(f"  ! FB lỗi tạm thời code={err.get('code')}, chờ {wait}s")
            time.sleep(wait)
            return graph(url, params, attempt + 1)
        raise RuntimeError(f"FB error code={err.get('code')} sub={err.get('error_subcode')}: {err.get('message')}")
    return data


def fetch_messages(conv_id: str, token: str) -> list[dict]:
    msgs: list[dict] = []
    url, params = f"{GRAPH}/{conv_id}/messages", {"fields": MSG_FIELDS, "limit": 100, "access_token": token}
    while url:
        data = graph(url, params)
        msgs.extend(data.get("data", []))
        url, params = data.get("paging", {}).get("next"), None
        time.sleep(0.2)
    msgs.sort(key=lambda m: m.get("created_time", ""))
    return msgs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=0, help="giới hạn số hội thoại (0 = tất cả)")
    args = ap.parse_args()

    token = load_token()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    done: dict[str, str] = {}  # id → updated_time của bản đã lưu
    if OUT.exists():
        OUT.chmod(0o644)  # mở khoá ghi trong lúc tải (xong sẽ khoá lại chỉ-đọc)
        for line in OUT.open():
            if line.strip():
                try:
                    c = json.loads(line)
                except json.JSONDecodeError:
                    continue  # dòng hỏng (bị ngắt giữa chừng / sửa tay) → bỏ qua, hội thoại đó sẽ được tải lại
                done[c["id"]] = c.get("updated_time", "")
    print(f"Page {PAGE_ID} — đã có {len(done)} hội thoại, tải tiếp + cập nhật hội thoại có tin mới…")

    url = f"{GRAPH}/{PAGE_ID}/conversations"
    params = {"platform": "messenger", "fields": "id,updated_time,message_count,participants",
              "limit": 50, "access_token": token}
    n_new = n_upd = n_msg = n_seen = 0
    with OUT.open("a") as f:
        while url:
            data = graph(url, params)
            for conv in data.get("data", []):
                n_seen += 1
                if conv["id"] in done and done[conv["id"]] == conv.get("updated_time", ""):
                    continue
                cap_nhat = conv["id"] in done
                try:
                    conv["messages"] = fetch_messages(conv["id"], token)
                except RuntimeError as e:
                    print(f"  ! bỏ qua {conv['id']}: {e}")
                    continue
                f.write(json.dumps(conv, ensure_ascii=False) + "\n")
                f.flush()
                n_upd += cap_nhat
                n_new += not cap_nhat
                n_msg += len(conv["messages"])
                if (n_new + n_upd) % 25 == 0:
                    print(f"  {n_new} mới, {n_upd} cập nhật, {n_msg} tin — đã duyệt {n_seen}")
                if args.max and n_new + n_upd >= args.max:
                    url = None
                    break
            else:
                url, params = data.get("paging", {}).get("next"), None
    OUT.chmod(0o444)  # khoá chỉ-đọc: mở xem thoải mái, lỡ gõ nhầm cũng không lưu đè được
    print(f"Xong: +{n_new} hội thoại mới, {n_upd} cập nhật, +{n_msg} tin (đã duyệt {n_seen}). File: {OUT}")


if __name__ == "__main__":
    main()
