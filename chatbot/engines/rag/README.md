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

RAG đủ **10 bước, 2 giai đoạn**:

**Giai đoạn 1 — Indexing** (`indexing.py`, chạy 1 lần, tự chạy lại khi tài liệu đổi; ~1 phút trên laptop)

| Bước | Làm gì | Kết quả |
|---|---|---|
| 1. Load | đọc `tai_lieu_shop.txt` | 57.685 ký tự, 56 mục |
| 2. **Clean** | bỏ 11 mục chỉ dành cho nhân viên/hệ thống (form, payload, webhook, checklist sheet, lệnh bl); xoá 42 câu nội bộ (lệnh kl/bl, payload…) — câu dạng chuỗi "A → B → C" chỉ xoá đúng mắt nội bộ; **dịch 28 tên field sang lời thường** (`phu_kien = 0` → "không có phụ kiện") để giữ luật nghiệp vụ; **che thông tin khách thật** trong ví dụ (tên, SĐT, địa chỉ → `[tên]`, `[số điện thoại]`, `[địa chỉ]`); xoá 4 khối JSON mẫu; "tôi" → "chủ shop". KHÔNG sửa giá, quy tắc, câu mẫu, tin cố định | 46 mục, 44.690 ký tự |
| 3. Chunking | cắt theo mục; mục dài cắt tiếp theo dòng/câu (≤ 1.500 ký tự), mỗi đoạn mang tên mục | 58 đoạn |
| 4. Embedding | bge-m3 qua Ollama | 58 vector × 1024 chiều |
| 5. Store | **ChromaDB** (Vector Database, cosine), lưu vector + nội dung + metadata (số mục, tên mục) | `data/rag/chroma/` |

File để người duyệt bước 2–3 (`data/rag/`, chỉ trên máy): `tai_lieu_sach.txt` (tài liệu sau khi sạch),
`da_lam_sach.csv` (từng thứ đã xoá/thay + lý do), `cac_doan.csv` (các đoạn).

**Giai đoạn 2 — Retrieval & Generation** (mỗi tin khách)

| Bước | Làm gì | File |
|---|---|---|
| 6. User Query | câu tìm = tin khách MỚI NHẤT + câu bot vừa nói (khách trả lời "xám" thì phải biết bot vừa hỏi loại bạt). Không ghép tin khách cũ: "tôi cần mua bạt" từng kéo mục Xác nhận đơn vào lượt sau | `engine.py` `cau_tim()` |
| 7. Query Embedding | câu tìm → vector bằng CÙNG model bge-m3 | `retrieval.py` |
| 8. Retrieval | **ngữ cảnh cố định** mục 5 (Giá) + 15 (Quy trình chốt đơn) luôn có + **hybrid** trên các mục còn lại: vector search trong ChromaDB + BM25 (từ khoá, bỏ dấu) → trộn **RRF**, luôn giữ hạng 1 của mỗi cách → top 3 đoạn; đoạn nhắc "MỤC 14" → kèm mục 14; phần tìm ≤ 6.000 ký tự. Embedding lỗi → chỉ BM25 | `retrieval.py` |
| 9. Augmentation | prompt = `prompt_rag.md` (cách nói + cách dùng tài liệu + khuôn JSON) + các đoạn + hội thoại | `engine.py` `_messages()` |
| 10. Generation | qwen3 qua Ollama → JSON `{tra_loi, can_nguoi, ly_do, don_hang}` (giống hệt PP2) | kế thừa `LLMEngine.goi()` |

Vì sao có **ngữ cảnh cố định**: demo lần 1, "cao 3 ngang 4 xám" lấy mục 3, 23 (Xác nhận đơn), 46 — **không có mục Giá**
(câu khách không có chữ nào giống mục Giá) → LLM không tính được tiền, lại chép mẫu xác nhận đơn. Tin nào cũng cần
giá + biết đang ở bước nào của quy trình → 2 mục này luôn đưa vào (~3.000 ký tự), RAG chỉ tìm phần còn lại.

Khác PP2 **đúng một chỗ: prompt**. Còn lại giữ nguyên: LLM tự hiểu, tự trả lời, tự tính tiền, không dùng luật,
HITL khi LLM báo cần người hoặc lỗi. → so PP2 với PP4 là thấy RAG giúp được bao nhiêu.

Chạy thử:
- `python -m chatbot.engines.rag.indexing` — dựng lại chỉ mục (bước 1–5), in thống kê từng bước
- `python -m chatbot.engines.rag.retrieval "câu khách"` — xem bước 6–8 lấy được đoạn nào, từ cách tìm nào
- `python -m chatbot.engines.rag.engine "câu khách"` — chạy đủ 10 bước (cần LLM, chậm trên laptop)

Riêng tư (chỉ trên máy): `haiphat_core/tai_lieu_shop.txt`, `haiphat_core/prompt_rag.md`, `data/rag/`.
Cài thêm: `pip install -e ".[rag]"` (chromadb) · `ollama pull bge-m3`.

Thử tay lúc đầu (13 câu, mỗi câu ghi sẵn mục đúng): 11/13 câu lấy được mục đúng.
- BM25 bắt từ khoá ("phi 60", "ngang 7m"); embedding bắt nghĩa ("cửa hàng ở đâu" → mục 30 Shop/Đại lý, BM25 không ra).
- RRF thuần để mục 30 (hạng 1 bên vector, không có bên BM25) bị các đoạn hạng vừa ở cả hai cách lấn → thêm luật
  "luôn giữ hạng 1 của mỗi cách tìm". Sau đó hằng số RRF 60 (chuẩn) hay 10 đều cho 11/13 → giữ 60.
- Đo chính thức: xem mục 4.

## 3. Ưu / nhược
| Ưu | Nhược |
|---|---|
| Dùng được tài liệu đầy đủ, không phải tóm tắt | Tìm sai đoạn → LLM thiếu thông tin → trả lời sai / báo cần người |
| Sửa tài liệu = bot cập nhật ngay, không sửa code | Thêm 1 model (embedding) + bước tạo chỉ mục |
| Prompt chỉ chứa phần liên quan → model nhỏ đỡ "loạn" | Vẫn là LLM tự tính tiền → có thể tính sai (như PP2) |
| Biết LLM đã dựa vào mục nào (`doan_vua_tim`) → dễ kiểm tra | Tìm thêm ~0,1 s/tin (không đáng kể so với LLM) |
| Bước Clean che dữ liệu khách, bỏ phần nội bộ → prompt sạch | Luật Clean viết riêng cho tài liệu này — tài liệu đổi cách viết thì phải xem lại `da_lam_sach.csv` |

## 4. Kết quả đo
**Phần tìm** — `eval/rag_tim.py` (không cần LLM, ~30 s): 74 câu khách thật (không lấy từ bộ đề 300 tin), mỗi câu gán
các mục chứa thông tin trả lời (trừ mục cố định 5, 15). Nhãn do AI gán, chưa người duyệt — vài câu nhãn thiếu
(vd "cho xem màu bạt" lấy mục 29 Câu hỏi lẻ — có câu mẫu về màu — nhưng nhãn chỉ ghi mục 2) → số thật có thể cao hơn.

| Cách tìm (k = 3) | Hit@3 | Recall@3 | Precision@3 | MRR@10 |
|---|---|---|---|---|
| BM25 (từ khoá) | 58% | 40% | 25% | 0,49 |
| Vector (bge-m3) | 66% | 48% | 32% | 0,62 |
| **Hybrid (đang dùng)** | **76%** | **53%** | **33%** | **0,62** |

→ Hybrid hơn từng cách riêng: BM25 và vector bắt được các câu khác nhau. Hit = ≥1 mục đúng trong 3 đoạn;
Recall = % mục đúng lấy được; Precision = % mục lấy ra là đúng; MRR = 1/hạng của mục đúng đầu tiên.
Chi tiết từng câu: `data/ket_qua/rag_tim.csv`. Indexing 58 đoạn ~60–70 s (1 lần); tìm ~0,1 s/tin.

**Trả lời — thử tay qwen3:1.7b trên laptop** (sau khi thêm ngữ cảnh cố định + sửa prompt "cần người"):
- "chào bạn" → "Dạ anh/chị cho em xin số đo chiều ngang và chiều cao ạ" ✅ (trước: ⚠️ cần người "Thiếu tên") — 33 s
- "cao 3 ngang 4 xám" (sau khi bot xin số đo) → hỏi lại số đo, **không tính tiền** ❌ dù prompt đã có mục Giá — 57 s.
  Lỗi giờ nằm ở model 1.7B (không làm theo được prompt dài), không còn ở phần tìm.

**Sửa prompt lần 2** (tài liệu ở giữa, NHIỆM VỤ ở cuối prompt; khuôn báo giá dạng chỗ trống `[ngang] × [cao]`;
bước Clean bỏ nhãn "TIN 1:" / "TIN 2:") — qwen3:1.7b, laptop, thinking tắt:

| Tin khách | Kết quả | Thời gian |
|---|---|---|
| "chào bạn" | ✅ chào + xin số đo | 48 s |
| "cao 3 ngang 4 xám" (sau khi bot xin số đo) | ✅ 660.000 đồng đúng + tin cố định | 76 s |
| "ngang 7m cao 3m bạt xám" | ✅ tư vấn chia 2 bộ 3,5m, 1.215.000 đồng đúng + tin cố định | 87 s |
| "có giảm giá không shop" | ❌ chép nguyên khuôn báo giá (còn chỗ trống) thay vì báo cần người | 85 s |

Bản thử trước đó dùng khuôn có số thật (4m × 3m) → model chép nguyên ví dụ cho câu hỏi giảm giá. Thinking (`RAG_THINK=1`)
giúp tính toán nhưng > 300 s/tin trên laptop → chỉ bật khi chạy GPU. Cần đo 4b/8b trên Kaggle để biết lỗi "giảm giá" còn không.

**Trả lời (300 tin + nhãn, qwen3 4b/8b trên Kaggle):** chưa chạy → điền vào đây, đặt cạnh PP2.

## 5. Khi nào nên dùng
Khi tài liệu nghiệp vụ **dài hơn sức chứa của prompt** hoặc **hay thay đổi** (giá, chính sách, đại lý mới).
Với Hải Phát: tài liệu 75k ký tự → RAG hợp lý hơn nhét bản tóm tắt. Vẫn cần LLM đủ mạnh và người duyệt (như PP2).

Hướng nâng cấp:
- Đưa câu nhân viên đã dạy (`data/learned.jsonl`, nút "Dạy bot") vào kho → bot học từ câu trả lời của người.
- **Corrective RAG**: chấm xem đoạn tìm được có đủ trả lời không; không đủ → tìm lại / báo cần người.
- **Reranker** (bge-reranker): xếp lại top 10 trước khi chọn 4.
