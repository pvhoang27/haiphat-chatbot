# Phương pháp 5 — Fine-tune (QLoRA)

## 1. Là gì

Các phương pháp 2–4 **dạy bằng lời**: viết prompt / đưa tài liệu cho model đọc mỗi lần trả lời.
Fine-tune **dạy bằng ví dụ**: cho model xem hàng trăm cặp *(hội thoại → câu shop đã trả lời thật)* và chỉnh
trọng số để nó tự trả lời giống vậy. Sau khi train, kiến thức (giá, khuôn báo giá, tin cố định, giọng shop)
nằm **trong model**, prompt chỉ còn 1 câu.

- **LoRA**: không sửa cả model (1,7 tỷ tham số) mà chỉ thêm vài ma trận nhỏ (r = 16, ~1% tham số) rồi train phần đó.
- **QLoRA**: model gốc nạp ở dạng 4-bit → vừa GPU T4 miễn phí của Kaggle.

## 2. Áp vào Hải Phát thế nào

| Bước | Ở đâu | Làm gì |
|---|---|---|
| 1. Tạo dữ liệu | `data/build_sft.py` | Hội thoại Messenger thật → mỗi câu shop trả lời = 1 mẫu (tối đa 6 lượt ngữ cảnh), bỏ tin tự động, che SĐT/tên/địa chỉ |
| 2. Lọc dữ liệu | `data/judge_sft.py` (Kaggle, qwen3:8b chấm) | Bỏ dòng sai/lạc đề, **giữ nguyên tin cố định & ghi chú nội bộ**, giới hạn câu trùng, cân bằng nhóm → `data/sft_loc/` (train 450, test 198) |
| 3. Train | `notebooks/04_finetune.ipynb` (Kaggle T4) | QLoRA trên `unsloth/Qwen3-1.7B`, 3 epoch, chỉ tính loss trên câu trả lời của shop; chấm **trước / sau** train trên 60 mẫu test |
| 4. Xuất | cùng notebook | GGUF q4_k_m (~1,1 GB) + `Modelfile` |
| 5. Chạy | `engine.py` | Ollama trên laptop: `ollama create haiphat-ft -f Modelfile` → chọn "5. Fine-tune" trên giao diện |

Trong `engine.py`: system prompt và cách dựng ngữ cảnh **giống hệt lúc train** (6 lượt gần nhất, bắt đầu bằng tin
khách, lượt liền nhau cùng người gộp lại). Đầu ra là văn bản thường. Thẻ `<ANH>` (shop gửi ảnh) hiện thành "📷 [gửi ảnh]".

## 3. Ưu / nhược

| Ưu | Nhược |
|---|---|
| Nói đúng giọng shop, đúng khuôn báo giá + tin cố định mà không cần prompt dài | Cần GPU để train (Kaggle), mỗi lần đổi giá/chính sách phải train lại |
| Prompt ngắn → nhanh hơn PP2/PP4 trên laptop | Học cả cái sai trong dữ liệu; dữ liệu ít (450 mẫu), nhóm mỏng (giao hàng, loại bạt) |
| Không cần tài liệu / chỉ mục | Không có "cần người" do model báo (dữ liệu không có ví dụ) → model hay trả lời cả câu nên hẹn |
| | Model 1,7B tự nhân tiền vẫn có thể sai |

## 4. Kết quả đo

Lần train 04/12/2026 trên Kaggle T4: 450 mẫu × 3 epoch = 171 bước, **8,2 phút**. Chấm trên 60 mẫu test
(chọn ngẫu nhiên, seed 42), so model gốc với model đã fine-tune (`ket_qua/chi_so.csv` của notebook):

| Chỉ số | Ý nghĩa | Gốc | Fine-tune |
|---|---|---|---|
| loss test | càng thấp càng giống câu shop | 2,88 | **0,24** |
| giong_shop_tb | độ giống câu shop thật (0–1) | 0,16 | **0,51** |
| tong_tien_khop_shop | báo đúng tổng tiền như shop (câu shop có tổng tiền) | 0/42 | **21/42** |
| co_tin_co_dinh_khi_shop_co | có tin cố định (ống, video, lưu ý lỗ) khi shop có | 0/38 | **28/38** |
| độ dài trung bình | ký tự | 182 | 501 |

Loss test giảm đều qua 3 epoch (2,88 → 0,36 → 0,26 → 0,24), chưa thấy học vẹt.

**Đọc kết quả:** model đã học được **giọng và khuôn** của shop (báo giá đúng mẫu ✅💰🚚, tự gửi tin cố định,
xin địa chỉ + SĐT, thông số bạt 0,20mm thay vì bịa). Nhưng **chưa tính tiền chắc chắn**. Trong 21 câu sai tổng tiền:
- 11 câu **báo giá nhưng sai tiền**: sai nhiều nhất khi có 2 tấm, số lẻ (3,5 × 3,5; 6m6) hoặc kích thước lớn.
  Model 1,7B "đoán" số theo mẫu đã thấy chứ không thật sự nhân.
- 10 câu **không báo giá** trong khi shop có báo (thường shop báo lại giá trong lúc trả lời câu khác, vd "thanh toán thế nào?").
- Có câu bịa thêm (vd "phí lắp đặt miễn phí"), và khi khách gửi địa chỉ + SĐT có lúc báo giá lại thay vì xác nhận đơn.

Trên laptop (GGUF q4_k_m qua Ollama): **~19 s/tin** (RAG 50–90 s). Bản nén 4-bit có thể tính kém hơn bản chấm trên Kaggle.

## 5. Khi nào dùng

Khi câu trả lời của shop đã **ổn định** (giá, khuôn báo giá, tin cố định ít đổi) và có đủ hội thoại thật.
Đổi chính sách thường xuyên → RAG (sửa tài liệu là xong). Nên kết hợp với lớp HITL: nhân viên duyệt câu
trước khi gửi, câu sửa ("Dạy bot") thành dữ liệu cho lần train sau.
