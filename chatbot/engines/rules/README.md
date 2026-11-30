# Phương pháp 1 — Thuần luật (Rule-based)

> Tag: `v0.1-rule-based` · Engine: `CHATBOT_ENGINE=rules` · Không dùng LLM

## 1. Phương pháp là gì

Bot hiểu tin khách bằng **luật do người viết sẵn**: biểu thức chính quy (regex) để bắt kích thước, số điện thoại,
loại bạt…; danh sách từ khoá cho các câu hỏi thường gặp; và luật if/else quyết định bước tiếp theo.

Không có model AI nào. Mọi quyết định đều đọc được, giải thích được, chạy giống nhau 100% mỗi lần.

Thuộc nhóm kỹ thuật: **Guardrail + Human-in-the-loop** — bot biết lúc nào mình không chắc và dừng lại hỏi người thật.

## 2. Áp vào Hải Phát thế nào

```
Tin khách
   │
   ▼
[Đọc tin]  haiphat_core/extractor.py
   • kích thước: "4*4", "2,5x2,5", "ngang 3m5 cao 2", "9m ngang dọc xuống 1m6", "4 5"
   • loại bạt, SĐT, địa chỉ, số bộ phụ kiện, chia bộ hay không
   • câu hỏi FAQ (ship, độ bền, phụ kiện gồm gì…) bằng từ khoá
   • là câu hỏi không? có bao nhiêu "từ lạ" (ngoài vốn từ)?
   │
   ▼
[Chặn trước]  câu hỏi không khớp FAQ + (≥2 từ lạ hoặc không hiểu gì)  ──► ⚠️ CẦN NGƯỜI
   │
   ▼
[Hiểu theo ngữ cảnh]  bot vừa hỏi tên → tin tiếp theo là tên; vừa hỏi ghi chú → "không" = không ghi chú
   │
   ▼
[Chặn sau]  không có thông tin nào hiểu được  ──► xã giao? trả lời lịch sự : ⚠️ CẦN NGƯỜI
   │
   ▼
[Cảnh báo]  hiểu phần chính nhưng ≥3 từ lạ  ──► vẫn soạn + ⚠️ KIỂM TRA LẠI
   │
   ▼
Quy trình chốt đơn (state.py, dùng chung) → báo giá / hỏi thông tin / xác nhận đơn
```

Code: `engine.py` (quyết định chặn / cảnh báo) + `haiphat_core/extractor.py` (đọc tin, chỉ có trên máy).

## 3. Ưu / nhược

| Ưu | Nhược |
|---|---|
| Rất nhanh: **0,2 ms/tin** | Chỉ hiểu những gì đã viết luật |
| Miễn phí, chạy mọi máy, không cần GPU/Ollama | Danh sách "vốn từ" gõ tay — gặp từ mới dễ phán sai |
| Kết quả ổn định, giải thích được từng quyết định | Mỗi kiểu gõ mới của khách phải thêm luật bằng tay |
| Không bao giờ "bịa" — không hiểu thì chuyển người | Không hiểu ý ngầm, câu dài, câu nhiều ý |

## 4. Kết quả đo

Trên **300 tin khách thật** (lấy ngẫu nhiên từ 1.218 hội thoại Messenger, đã ẩn thông tin khách),
mỗi tin chạy độc lập (không có ngữ cảnh hội thoại):

| Bot tự soạn | Chuyển người | Cảnh báo | Tốc độ |
|---|---|---|---|
| 79% | 19% | 1% | 0,2 ms/tin |

Chạy lại: `.venv/bin/python eval/compare.py rules`

Nhận xét khi đọc tay các tin bị chuyển người:
- **Đa số đúng là câu cần người:** giá trọn gói kèm nhân công, được kiểm tra hàng không, bạt lấy sáng,
  kéo ngang được không, chịu tải được không, phàn nàn về bạt cũ.
- **Chuyển nhầm còn lại** chủ yếu do tin bị tách khỏi ngữ cảnh (vd khách chỉ gửi địa chỉ, chỉ gửi tên) —
  trong hội thoại thật bot đã hỏi trước nên hiểu đúng.
- Chưa có bộ nhãn chuẩn → chưa có con số "% đúng". Cần gán nhãn ~100 tin để so công bằng với phương pháp sau.

## 5. Khi nào nên dùng

- **Việc dễ, lặp lại, cần chính xác tuyệt đối:** báo giá, tính tiền, đọc kích thước, SĐT, các câu FAQ cố định.
- **Làm lớp đầu tiên** trong mô hình Routing/Cascade: luật xử lý chắc chắn thì dùng luật (nhanh, miễn phí),
  không chắc mới chuyển sang phương pháp tốn hơn (LLM) hoặc người thật.
- **Khi máy yếu / Ollama không chạy** — luôn có phương án dự phòng.

Không nên dùng một mình cho: câu hỏi mở, ý ngầm, câu nhiều ý — để phương pháp 2 (LLM) xử lý.
