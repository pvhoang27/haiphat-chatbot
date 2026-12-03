# Phương pháp 3 — Routing (phân luồng)

> Engine: `CHATBOT_ENGINE=routing` · Model LLM: Qwen3 qua Ollama (`OLLAMA_MODEL`)

## 1. Phương pháp là gì
Mỗi tin khách được **chuyển tới nơi xử lý phù hợp**: luật đọc trước; luật **chắc chắn** thì dùng luôn (nhanh, miễn
phí, chính xác); luật **không chắc** mới hỏi LLM (chậm, tốn máy, nhưng hiểu câu lạ). LLM cũng không chắc → người thật.
Giống quầy lễ tân bệnh viện: ca nhẹ y tá xử lý, ca khó chuyển bác sĩ, ca đặc biệt gọi trưởng khoa.

## 2. Áp vào Hải Phát thế nào
```
Tin khách ─► LUẬT đọc trước (0,0001 giây)
               ├─ CHẮC CHẮN (≈ 80% tin) ──────────► dùng kết quả luật, không gọi LLM
               │   • trả lời đúng câu bot đang hỏi ("xám" sau câu hỏi loại bạt, tên/SĐT/địa chỉ…)
               │   • có kích thước / loại bạt / SĐT / FAQ / hỏi giá rõ ràng · xã giao
               │   • chủ đề luôn cần người (giảm giá, đổi trả, thanh toán…) → luật chuyển người luôn
               └─ KHÔNG CHẮC (≈ 20% tin) ──────────► PHƯƠNG PHÁP 2: LLM thuần đọc cả hội thoại, tự viết câu trả lời
                   • ≥ 2 từ lạ · câu hỏi không khớp FAQ · luật không hiểu gì
                       ├─ LLM trả lời được → gửi
                       └─ LLM bảo cần người → ⚠️ người (câu LLM soạn thành câu nháp)
```
= **Phương pháp 1 + Phương pháp 2 + cửa phân luồng**. Không có logic riêng nào khác ngoài cửa phân luồng.
Câu dễ (có tính tiền) do luật → tiền luôn đúng; câu khó do LLM thuần → hiểu câu lạ, nhưng có thể sai → HITL.
Giao diện ghi rõ tin nào đi luồng nào: `phương pháp: routing → luat` / `routing → llm`.

Code: `engine.py` — hàm `luat_chac_chan()` là "bộ não" phân luồng; hai nhánh dùng nguyên `../rules/` và `../llm/`.

## 3. Ưu / nhược
| Ưu | Nhược |
|---|---|
| Câu dễ nhanh như luật, câu khó hiểu như LLM | Phải thiết kế đúng ngưỡng "chắc chắn" — sai thì câu khó lọt qua luật |
| Laptop chạy được: chỉ ~1/5 tin gọi LLM | Hai hệ thống → phức tạp hơn để bảo trì |
| Câu dễ (có tính tiền) luôn đúng — luật tính | Câu khó phụ thuộc chất lượng model LLM thuần |

## 4. Kết quả đo
**Phân luồng trên 300 tin thật (bộ đề):** luật tự xử lý **239 (79%)**, phải hỏi LLM **61 (20%)**
(31 nhiều từ lạ · 19 luật không hiểu · 11 câu hỏi không khớp FAQ); 7 tin chủ đề nhạy cảm luật chuyển người luôn.

**Chấm điểm (Precision/Recall/F1 trên 150 tin có nhãn, qwen3:4b trên Kaggle):** chưa chạy → điền vào đây.

## 5. Khi nào nên dùng
Dùng thật hằng ngày trên máy yếu: phần lớn tin xử lý tức thì, chỉ câu khó mới tốn thời gian LLM.
