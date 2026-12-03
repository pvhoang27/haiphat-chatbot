# Phương pháp 2 — LLM thuần (end-to-end)

> Engine: `CHATBOT_ENGINE=llm` · Model: Qwen3 qua Ollama (`OLLAMA_MODEL`)

## 1. Phương pháp là gì
Cho **LLM làm tất cả**: đọc cả hội thoại + prompt chứa thông tin shop (`haiphat_core/prompt_llm_thuan.md`, riêng tư — xem `prompt.md`: sản phẩm, giá, quy tắc chia bộ,
quy trình chốt đơn, tin cố định nguyên văn, khi nào cần người) rồi **tự viết câu trả lời**, **tự tính tiền**,
tự hỏi tên/SĐT/địa chỉ, tự gửi tin cố định, tự báo khi cần người. Đầu ra ép đúng khuôn JSON (`schema.py`).

**Không dùng luật**: không regex, không câu viết sẵn, không quy trình chốt đơn của code, không quay về luật khi lỗi.
Chỉ dùng chung lớp HITL: LLM báo cần người → giao diện hiện khung, câu LLM vừa soạn thành câu nháp cho người sửa.

## 2. Áp vào Hải Phát thế nào
```
Lịch sử hội thoại (16 lượt gần nhất) + prompt.md
   │  Ollama, format = JSON schema TraLoi
   ▼
{tra_loi: [tin 1, tin 2, …], can_nguoi, ly_do, don_hang: {loại, ngang, cao, tên, SĐT, địa chỉ, tổng tiền LLM tự tính}}
   │
   ├─ can_nguoi = false → gửi đúng các tin LLM viết
   ├─ can_nguoi = true  → ⚠️ CẦN NGƯỜI, câu LLM soạn thành câu nháp gợi ý
   └─ LLM lỗi / sai khuôn → ⚠️ CẦN NGƯỜI (không quay về luật)
```

## 3. Ưu / nhược
| Ưu | Nhược |
|---|---|
| Không cần viết luật — đổi hành vi bằng sửa prompt | Có thể **tính sai tiền**, quên tin cố định, bịa thông tin |
| Hiểu câu tự do, nhiều ý, nói chuyện tự nhiên | Prompt dài → **rất chậm trên CPU** |
| Một chỗ duy nhất để sửa (prompt.md) | Model nhỏ không làm theo prompt dài được |

## 4. Kết quả đo
**Thử tay — qwen3:1.7b trên laptop CPU (4 tin):** rất kém.
- "Giá bao nhiêu" → chép lại gần nguyên prompt, kèm mẫu xác nhận đơn còn chỗ trống `[tên] [SĐT]`.
- "cao 3 ngang 4" → "xám": **không tính tiền** (đúng phải 12m², 660.000 đồng), không hỏi loại bạt đúng lúc.
- "có giảm giá không" → ✅ chuyển người đúng lý do.
- **21–33 giây/tin.**

**Đo chính thức (300 tin + nhãn, qwen3 4b/8b trên Kaggle):** chưa chạy → điền vào đây.

## 5. Khi nào nên dùng
Model đủ lớn (≥ 8B, GPU) và chấp nhận rủi ro tính sai — luôn cần người duyệt. Với model nhỏ trên laptop: không nên.
So sánh: phương pháp 1 (luật) để code tính tiền → luôn đúng; phương pháp 3 (Routing) kết hợp cả hai.
