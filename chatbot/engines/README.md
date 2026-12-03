# Các phương pháp hiểu tin khách

Mỗi phương pháp là **1 thư mục riêng**, cùng theo khuôn chung `base.py`. Quy trình chốt đơn
(`chatbot/state.py`) và phần tính tiền (`haiphat_core`) dùng chung — phương pháp nào cũng báo giá đúng.

Chọn phương pháp: `CHATBOT_ENGINE=<tên>` trong `.env`.

## Danh sách (theo thứ tự học, từ dễ đến khó)

| # | Thư mục | Phương pháp | Dùng LLM | Trạng thái | Tag |
|---|---|---|---|---|---|
| 1 | [`rules/`](rules/) | Thuần luật: regex + vốn từ + guardrail hỏi người thật | Không | ✅ xong | `v0.1-rule-based` |
| 2 | [`llm/`](llm/) | **LLM thuần**: LLM tự hiểu + tự trả lời + tự tính tiền, không dùng luật | Có | 🔨 làm lại — chưa đo chính thức | |
| – | [`hybrid/`](hybrid/) | LLM hiểu + luật kiểm chứng (bản trộn cũ, nhầm gọi là "phương pháp 2") → nền cho phương pháp 3 | Có | đã đo (bảng dưới) | `v0.2-llm` |
| 3 | [`routing/`](routing/) | **Routing**: luật trước, chỉ gọi LLM (hybrid) khi luật không chắc | Có | 🔨 đang làm | `v0.3-routing` |
| 4 | `rag/` | RAG + Embedding + Hybrid Search + Corrective RAG | Có | ⏳ | `v0.4-rag` |

## So sánh kết quả

Chạy: `.venv/bin/python eval/compare.py` (trên tin khách thật, chỉ có trên máy)

| Phương pháp | Bot tự soạn | Chuyển người | Cảnh báo | s/tin | Ghi chú |
|---|---|---|---|---|---|
| rules | 75% | 21% | 3% | 0,0001 | baseline, laptop |
| hybrid · qwen3:1.7b | 48% | 47% | 5% | 0,90 | Kaggle T4 — quá dè dặt |
| hybrid · qwen3:4b | 80% | 14% | 6% | 0,87 | Kaggle T4 — cân bằng nhất |
| hybrid · qwen3:8b | 77% | 18% | 6% | 1,15 | Kaggle T4 — trùng 4b 90% |

### Chấm điểm trên bộ nhãn (150 tin, 14 tin cần người) — `eval/score.py`

Lớp "cần người": **Recall** = bắt được bao nhiêu % câu thật sự cần người (bỏ sót = bot tự trả lời bậy — nguy hiểm nhất);
**Precision** = trong các lần chuyển người, bao nhiêu % là đúng (thấp = làm phiền nhân viên).

| Phương pháp | Precision | Recall | F1 | Bỏ sót |
|---|---|---|---|---|
| rules (hiện tại) | 43% | 64% | 0,51 | 5/14 |
| hybrid · qwen3:1.7b | 10% | 43% | 0,16 | 8/14 |
| hybrid · qwen3:4b | 55% | 79% | 0,65 | 3/14 |
| hybrid · qwen3:8b | 50% | 79% | 0,61 | 3/14 |
| llm thuần | chưa đo | | | |

Lưu ý: bộ nhãn nhỏ (14 tin dương → mỗi tin ≈ 7% recall), nhãn do AI gán theo `data/labels/HUONG_DAN.md`
(chưa có người duyệt). Không sửa luật dựa trên chính bộ nhãn này (tránh "học tủ" đề thi).

Chi tiết từng phương pháp: README trong thư mục của nó.

## Mỗi thư mục phương pháp gồm

- `README.md` — theo khung 5 phần: **là gì · áp vào Hải Phát thế nào · ưu/nhược · kết quả đo · khi nào dùng**
- `engine.py` — class theo giao diện `base.Engine`
- file riêng của phương pháp (prompt, ví dụ few-shot, script tạo chỉ mục…)

## Thêm phương pháp mới

1. Tạo `engines/<ten>/` với `__init__.py`, `engine.py`, `README.md` (theo khung trên).
2. Đăng ký class trong `engines/__init__.py` (`ENGINES`).
3. Chạy `eval/compare.py`, ghi kết quả vào README của phương pháp và bảng so sánh ở đây.
4. Gắn tag `v0.x-<ten>`.
