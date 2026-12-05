# Các phương pháp hiểu tin khách

Mỗi phương pháp là **1 thư mục riêng**, cùng theo khuôn chung `base.py`. Quy trình chốt đơn
(`chatbot/state.py`) và phần tính tiền (`haiphat_core`) dùng chung — phương pháp nào cũng báo giá đúng.

Chọn phương pháp: `CHATBOT_ENGINE=<tên>` trong `.env`.

## Danh sách (theo thứ tự học, từ dễ đến khó)

| # | Thư mục | Phương pháp | Dùng LLM | Trạng thái | Tag |
|---|---|---|---|---|---|
| 1 | [`rules/`](rules/) | Thuần luật: regex + vốn từ + guardrail hỏi người thật | Không | ✅ xong | `v0.1-rule-based` |
| 2 | [`llm/`](llm/) | **LLM thuần**: LLM tự hiểu + tự trả lời + tự tính tiền, không dùng luật | Có | 🔨 làm lại — chưa đo chính thức | |
| 3 | [`routing/`](routing/) | **Routing**: câu dễ → luật (PP1), câu khó → LLM thuần (PP2), không trả lời được → người | Có | 🔨 đang làm | `v0.3-routing` |
| 4 | [`rag/`](rag/) | **RAG**: tìm đoạn tài liệu shop liên quan (hybrid BM25 + embedding bge-m3, RRF) → LLM tự trả lời | Có | 🔨 xong code — chưa đo chính thức | `v0.4-rag` |
| 5 | [`finetune/`](finetune/) | **Fine-tune** QLoRA Qwen3-1.7B trên hội thoại thật của shop (`data/build_sft.py` → `data/judge_sft.py` → `notebooks/04_finetune.ipynb`) | Có | ✅ train lần 1 (loss 2,88 → 0,24; đúng tổng tiền 21/42) | `v0.5-finetune` |
| 6 | [`agent/`](agent/) | **Agent** LangGraph (repo `haiphat-agent`): LLM tự gọi tool ghi đơn / báo giá / chuyển người, tiền do code tính | Có | 🔨 bước 1 — chưa đo | |

## So sánh kết quả

Chạy: `.venv/bin/python eval/compare.py` và `eval/score.py` (trên tin khách thật, chỉ có trên máy)

| Phương pháp | Bot tự soạn | Chuyển người | Cảnh báo | s/tin | Ghi chú |
|---|---|---|---|---|---|
| rules | 75% | 21% | 3% | 0,0001 | baseline, laptop |

### Chấm điểm trên bộ nhãn (150 tin, 14 tin cần người) — `eval/score.py`

Lớp "cần người": **Recall** = bắt được bao nhiêu % câu thật sự cần người (bỏ sót = bot tự trả lời bậy — nguy hiểm nhất);
**Precision** = trong các lần chuyển người, bao nhiêu % là đúng (thấp = làm phiền nhân viên).

| Phương pháp | Precision | Recall | F1 | Bỏ sót |
|---|---|---|---|---|
| rules (hiện tại) | 43% | 64% | 0,51 | 5/14 |
| llm thuần | chưa đo | | | |
| routing | chưa đo | | | |
| rag | chưa đo | | | |
| finetune | chưa đo | | | |
| agent | chưa đo | | | |

> Kết quả LLM cũ (qwen3 1.7b/4b/8b, F1 0,16/0,65/0,61) là của bản **trộn luật** (LLM hiểu + luật kiểm chứng, tag `v0.2-llm`) — bản đó đã xoá vì không phải LLM thuần. Xem lại: `git checkout v0.2-llm`.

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
