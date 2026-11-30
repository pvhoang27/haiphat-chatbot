# Các phương pháp hiểu tin khách

Mỗi phương pháp là **1 thư mục riêng**, cùng theo khuôn chung `base.py`. Quy trình chốt đơn
(`chatbot/state.py`) và phần tính tiền (`haiphat_core`) dùng chung — phương pháp nào cũng báo giá đúng.

Chọn phương pháp: `CHATBOT_ENGINE=<tên>` trong `.env`.

## Danh sách (theo thứ tự học, từ dễ đến khó)

| # | Thư mục | Phương pháp | Dùng LLM | Trạng thái | Tag |
|---|---|---|---|---|---|
| 1 | [`rules/`](rules/) | Thuần luật: regex + vốn từ + guardrail hỏi người thật | Không | ✅ xong | `v0.1-rule-based` |
| 2 | [`llm/`](llm/) | Prompt Engineering + Structured Output + Few-shot (Ollama, Qwen) | Có | 🔨 đang làm — đo trên Kaggle (`notebooks/02_llm.ipynb`) | `v0.2-llm` |
| 3 | `rag/` | RAG + Embedding + Hybrid Search + Corrective RAG | Có | ⏳ | `v0.3-rag` |

## So sánh kết quả

Chạy: `.venv/bin/python eval/compare.py` (trên tin khách thật, chỉ có trên máy)

| Phương pháp | Bot tự soạn | Chuyển người | ms/tin | % đúng (nhãn) |
|---|---|---|---|---|
| rules | 79% | 19% | 0,2 | chưa có nhãn |

## Mỗi thư mục phương pháp gồm

- `README.md` — theo khung 5 phần: **là gì · áp vào Hải Phát thế nào · ưu/nhược · kết quả đo · khi nào dùng**
- `engine.py` — class theo giao diện `base.Engine`
- file riêng của phương pháp (prompt, ví dụ few-shot, script tạo chỉ mục…)

## Thêm phương pháp mới

1. Tạo `engines/<ten>/` với `__init__.py`, `engine.py`, `README.md` (theo khung trên).
2. Đăng ký class trong `engines/__init__.py` (`ENGINES`).
3. Chạy `eval/compare.py`, ghi kết quả vào README của phương pháp và bảng so sánh ở đây.
4. Gắn tag `v0.x-<ten>`.
