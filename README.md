# haiphat-chatbot — Trợ lý chốt đơn Hải Phát

Chatbot **hỗ trợ nhân viên sale**: dán tin khách → bot soạn sẵn câu trả lời, người bấm gửi.
Lõi nghiệp vụ `haiphat_core` (giá, quy tắc, tin cố định) **không nằm trong repo** — nó ở folder `../haiphat-core` trên máy, dùng chung với `../haiphat-agent`.

So sánh **3 phương pháp** cho bot hiểu và trả lời khách: **1. Luật** · **2. LLM thuần** · **3. Routing** (luật + LLM).
Mọi phương pháp dùng chung lớp HITL: câu khó / không chắc → dừng lại hỏi người thật, không bịa.
Nghiệp vụ gốc: `txt chat bot sale bạt.txt`.

## Chạy

```bash
ln -s ../haiphat-core/haiphat_core haiphat_core     # trỏ tới lõi nghiệp vụ (chỉ có trên máy)
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/uvicorn chatbot.app:app --port 8000     # mở http://localhost:8000
.venv/bin/python -m pytest -q             # test (test lõi nghiệp vụ nằm ở ../haiphat-core/tests)
```

Cách dùng: thêm tên khách → dán tin khách nhắn → bấm **Copy** từng tin bot soạn rồi gửi qua Messenger.
Tin nền vàng là tin cố định (TIN 1, TIN 2, lưu ý kỹ thuật).

Lệnh nội bộ (nút **Lệnh** hoặc nút nhanh): `bl` · `kl` / `kl 4x2 1 bộ pk` · `payload` · `gửi sheet` ·
`lên đơn` · `tính giá` · `giảm 680000` · `chia` · `không chia` · `reset`.

## Các phương pháp (engine)

Mỗi phương pháp là 1 **thư mục riêng** trong `chatbot/engines/` (có README riêng). Chọn ngay trên giao diện
(ô chọn phương pháp) hoặc mặc định bằng `CHATBOT_ENGINE` trong `.env`.

| # | Engine | Phương pháp | Trạng thái |
|---|---|---|---|
| 1 | `rules` | **Luật**: regex hiểu tin + câu viết sẵn + quy trình chốt đơn (không AI) | ✅ xong (`v0.1-rule-based`) |
| 2 | `llm` | **LLM thuần**: LLM tự hiểu, tự trả lời, tự tính tiền (không dùng luật) | ✅ code xong — chờ đo trên Kaggle |
| 3 | `routing` | **Routing**: câu dễ → luật, câu khó → LLM thuần, không trả lời được → người | ✅ code xong — chờ đo trên Kaggle |

So sánh các engine trên tin khách thật: `.venv/bin/python eval/compare.py`

Chi tiết từng phương pháp và cách thêm phương pháp mới: [`chatbot/engines/README.md`](chatbot/engines/README.md).

## Cấu hình `.env`

| Biến | Ý nghĩa |
|---|---|
| `SHEET_WEBHOOK_URL` | Webhook Apps Script ghi đơn vào Google Sheet |
| `FB_PAGE_ID`, `FB_PAGE_TOKEN` / `FB_PAGES_JSON` | Page Facebook để tải hội thoại (`data/crawl_fb.py`) |
| `AUTO_SHEET` | `1` = tự ghi sheet khi xác nhận đơn, `0` = bấm "Gửi sheet" |
| `CHATBOT_ENGINE` | Phương pháp hiểu tin khách: `rules` (mặc định), `llm` |
| `USE_LLM`, `OLLAMA_MODEL` | `1` = dùng Ollama tách tên/địa chỉ khi regex không chắc |

## Cấu trúc

**`haiphat_core/` — symlink tới `../haiphat-core`, dùng chung cho chatbot và agent (đổi giá/quy tắc chỉ sửa ở đó):**
- `haiphat_core/rules.py` — giá, diện tích, chia bộ > 6m, phụ kiện, khối lượng, payload 9 key, checklist gửi sheet
- `haiphat_core/templates.py` — câu trả lời, tin cố định nguyên văn, FAQ (mục 29)
- `haiphat_core/extractor.py` — đọc tin khách (kích thước kiểu `4*4`, `3m5`, `ngang 3 dài 2`, SĐT, địa chỉ, ý định)
- `haiphat_core/sheet.py` — gửi đơn lên Google Sheet (webhook Apps Script)

**`chatbot/`:**
- `chatbot/engines/` — các phương pháp hiểu tin khách (mỗi phương pháp 1 thư mục + README)
- `chatbot/knowledge.py` — kho câu người thật đã dạy (`data/learned.jsonl`, chỉ trên máy)
- `eval/compare.py` — so sánh các phương pháp trên tin khách thật
- `eval/rag_tim.py` — chấm phần tìm của RAG (Hit@k, Recall@k, Precision@k, MRR)
- `chatbot/state.py` — máy trạng thái: hỏi gì tiếp theo, không reset hội thoại, lệnh nội bộ
- `chatbot/app.py` + `chatbot/web/index.html` — giao diện; phiên lưu ở `data/sessions.json`

**`data/`:**
- `data/crawl_fb.py` — tải hội thoại Page qua Graph API (cấu hình trong `.env`)
- `data/clean_chats.py` — lọc tin tự động, ẩn SĐT/tên/địa chỉ → `data/clean/chats.jsonl`, `tests/real_messages.jsonl`

Dữ liệu trong `data/raw`, `data/clean`, `data/sessions.json` là thông tin khách thật — chỉ để trên máy này.

## Bước tiếp

1. Gặp câu khó → dừng, báo "cần người trả lời"; nhân viên trả lời có thể "dạy bot" (kho câu đã học, RAG).
2. Nối Messenger webhook  — bot soạn, người duyệt, rồi gửi.
