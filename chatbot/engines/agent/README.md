# Phương pháp 6 — Agent (LangGraph)

## 1. Là gì
LLM không viết thẳng câu trả lời mà **tự quyết định làm gì**: gọi tool → đọc kết quả → gọi tiếp / trả lời
(vòng lặp ReAct). Tool là code thật nên con số luôn đúng. Code agent nằm ở repo riêng `haiphat-agent`
(cấu trúc theo template chính thức `langchain-ai/react-agent`); thư mục này chỉ nối agent vào giao diện.

## 2. Áp vào Hải Phát
| Tool | Làm gì |
|---|---|
| `ghi_tam` | ghi 1 tấm (ngang, cao, loại, số lượng) vào đơn |
| `ghi_thong_tin` | ghi loại bạt, chia bộ, tên, SĐT, địa chỉ, ghi chú |
| `bao_gia` | tính giá bằng `haiphat_core` (ngang > 6m → 2 phương án) |
| `goi_nguoi` | dừng (`interrupt`) → khung "CẦN NGƯỜI" + câu nháp của agent |

Mỗi tin khách: engine đưa cả lịch sử chat + đơn hiện tại vào agent. Đơn agent ghi hiện ở khung Đơn hàng;
các tool đã gọi hiện dưới tin bot ("phương pháp: agent → ghi_tam → bao_gia").

Cài: `uv pip install -e ../haiphat-agent` (chưa cài thì phương pháp 6 tự ẩn).

## 3. Ưu / nhược
| Ưu | Nhược |
|---|---|
| Tiền do code tính → đúng nếu LLM đọc đúng số đo | 1 tin = nhiều lần gọi LLM → chậm nhất (40–170 s/tin trên laptop) |
| Thêm năng lực = thêm tool (tra tài liệu, lên sheet…) | Model nhỏ gọi tool kém: 1.7B phải bật thinking, vẫn hay gọi thừa / sai |
| Có điểm dừng chờ người rõ ràng (`interrupt`) | Cần cách chấm mới: gọi đúng tool, đúng tham số |

## 4. Kết quả đo
Chưa đo trên bộ đề. Thử tay với qwen3 1.7B (thinking): "cao 3 ngang 4 xám" → tự sửa sau 1 lỗi → đúng 660.000 đồng.

## 5. Khi nào dùng
Khi cần bot **làm việc** (ghi đơn, tính giá, lên sheet) chứ không chỉ soạn câu, và có model đủ mạnh (4B/8B trở lên).
