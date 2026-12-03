# Phương pháp 4 — RAG (Retrieval-Augmented Generation)

> Engine: `CHATBOT_ENGINE=rag` · LLM: Qwen3 qua Ollama (`OLLAMA_MODEL`) · Embedding: `bge-m3` qua Ollama (`RAG_EMBED_MODEL`)

## 1. Phương pháp là gì
**Tìm tài liệu trước, rồi mới cho LLM trả lời.** Thay vì nhét cả tài liệu (hoặc một bản tóm tắt) vào prompt,
hệ thống chia tài liệu thành nhiều đoạn, và với mỗi tin khách chỉ **tìm ra vài đoạn liên quan nhất** để đưa vào prompt.
LLM trả lời dựa trên đúng các đoạn đó.

Các thành phần chuẩn của một hệ RAG:
- **Chunking** — cắt tài liệu thành đoạn có nghĩa (ở đây: theo mục).
- **Embedding** — biến mỗi đoạn thành vector (dãy số) sao cho câu cùng nghĩa thì vector gần nhau.
- **Retrieval** — tìm đoạn gần với tin khách nhất. Ở đây dùng **hybrid search**: BM25 (từ khoá) + embedding (nghĩa),
  trộn thứ hạng bằng **RRF** (Reciprocal Rank Fusion).
- **Generation** — LLM đọc các đoạn tìm được + hội thoại → soạn câu trả lời.

So với 3 phương pháp trước: PP1–3 khác nhau ở *ai quyết định câu trả lời*; RAG thêm hẳn một **hệ thống tri thức**
— sửa tài liệu là bot biết ngay, không cần sửa code hay huấn luyện lại.

## 2. Áp vào Hải Phát thế nào
Tài liệu: `haiphat_core/tai_lieu_shop.txt` — tài liệu nghiệp vụ đầy đủ của shop (~75.000 ký tự, 56 mục: giá, chia bộ,
không bán ống, quy trình chốt đơn, tin cố định, câu hỏi lẻ, đại lý, tính trọng lượng…). Riêng tư, chỉ trên máy.
Quá dài cho model nhỏ → PP2 phải dùng bản tóm tắt ~4.400 ký tự (mất chi tiết). RAG dùng được bản đầy đủ.

```
tai_lieu_shop.txt ──cắt theo mục (≤1.500 ký tự/đoạn)──► 57 đoạn ──bge-m3──► vector (data/rag/vector.json, tính 1 lần ~1 phút)
   (bỏ 10 mục chỉ dành cho nhân viên/hệ thống: form, payload, webhook, lệnh "bl")

Tin khách ──► câu tìm = câu bot vừa nói + 2 tin khách gần nhất
          ──► BM25 (bỏ dấu)  ─┐
          ──► embedding      ─┴─ RRF ─► top 4 đoạn ─► + mục được trỏ tới ("MỤC 14" → kèm mục 14) ─► ≤ 6.000 ký tự
          ──► prompt = prompt_rag.md (cách nói + cách dùng tài liệu + khuôn JSON) + các đoạn + hội thoại
          ──► LLM ──► JSON {tra_loi, can_nguoi, ly_do, don_hang}   (giống hệt PP2)
```

Ví dụ: bot vừa hỏi loại bạt, khách "cao 3 ngang 7" → "xám" → lấy mục 2 (2 loại bạt), 7 (báo giá), 3 (chia bộ),
24 (loại bạt trong đơn) + 14 (tin cố định, vì mục 7 trỏ tới).

Khác PP2 **đúng một chỗ: prompt**. Còn lại giữ nguyên: LLM tự hiểu, tự trả lời, tự tính tiền, không dùng luật,
HITL khi LLM báo cần người hoặc lỗi. → so PP2 với PP4 là thấy RAG giúp được bao nhiêu.

File:
- `kho.py` — cắt đoạn, BM25, embedding, RRF, kèm tham chiếu. Thử: `python -m chatbot.engines.rag.kho "câu khách"`
- `engine.py` — `RAGEngine` (kế thừa `LLMEngine`, chỉ thay prompt). Thử: `python -m chatbot.engines.rag.engine "câu khách"`
- `haiphat_core/prompt_rag.md`, `haiphat_core/tai_lieu_shop.txt` — riêng tư

Chọn tham số (thử tay 13 câu có đáp án mục đúng):
| Cách tìm | Đúng mục |
|---|---|
| Hybrid, RRF k=60 (mức chuẩn) | 10/13 |
| **Hybrid, RRF k=10** (đang dùng) | **11/13** |
BM25 bắt từ khoá ("phi 60", "ngang 7m"); embedding bắt nghĩa ("cửa hàng ở đâu" → mục 30 Shop/Đại lý, BM25 không ra).
k=60 làm đoạn đứng đầu một cách tìm bị lấn bởi đoạn đứng giữa ở cả hai cách → kho nhỏ nên dùng k nhỏ.

## 3. Ưu / nhược
| Ưu | Nhược |
|---|---|
| Dùng được tài liệu đầy đủ, không phải tóm tắt | Tìm sai đoạn → LLM thiếu thông tin → trả lời sai / báo cần người |
| Sửa tài liệu = bot cập nhật ngay, không sửa code | Thêm 1 model (embedding) + bước tạo chỉ mục |
| Prompt chỉ chứa phần liên quan → model nhỏ đỡ "loạn" | Vẫn là LLM tự tính tiền → có thể tính sai (như PP2) |
| Biết LLM đã dựa vào mục nào (`doan_vua_tim`) → dễ kiểm tra | Tìm thêm ~0,1 s/tin (không đáng kể so với LLM) |

## 4. Kết quả đo
**Tìm kiếm (laptop CPU):** tạo vector 57 đoạn ~57 s (1 lần); tìm ~0,1 s/tin; đúng mục 11/13 câu thử tay.

**Trả lời (300 tin + nhãn, qwen3 4b/8b trên Kaggle):** chưa chạy → điền vào đây, đặt cạnh PP2.

## 5. Khi nào nên dùng
Khi tài liệu nghiệp vụ **dài hơn sức chứa của prompt** hoặc **hay thay đổi** (giá, chính sách, đại lý mới).
Với Hải Phát: tài liệu 75k ký tự → RAG hợp lý hơn nhét bản tóm tắt. Vẫn cần LLM đủ mạnh và người duyệt (như PP2).

Hướng nâng cấp:
- Đưa câu nhân viên đã dạy (`data/learned.jsonl`, nút "Dạy bot") vào kho → bot học từ câu trả lời của người.
- **Corrective RAG**: chấm xem đoạn tìm được có đủ trả lời không; không đủ → tìm lại / báo cần người.
- **Reranker** (bge-reranker): xếp lại top 10 trước khi chọn 4.
