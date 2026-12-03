# Prompt của LLM thuần — nằm trong lõi nghiệp vụ riêng tư

Prompt thật chứa thông tin nghiệp vụ của shop (giá, cách tính, chia bộ, quy trình chốt đơn, tin cố định nguyên văn,
chủ đề phải chuyển người) nên **không đặt trên GitHub**. Nó nằm ở `haiphat_core/prompt_llm_thuan.md`
(folder `../haiphat-core`, chỉ trên máy — repo này trỏ tới bằng symlink `haiphat_core`).

Cấu trúc prompt:
1. Cách nói (xưng hô, viết giá đầy đủ)
2. Sản phẩm (2 loại bạt, chất liệu)
3. Giá + công thức tính
4. Quy tắc chia bộ (ngang > 6m, cao > 5m)
5. Quy trình chốt đơn (hỏi kích thước → loại bạt → báo giá → tên/SĐT/địa chỉ → ghi chú → xác nhận)
6. Tin cố định nguyên văn sau báo giá / xác nhận đơn
7. Khi nào cần người (chủ đề shop chưa có chính sách)
8. Khuôn đầu ra JSON (`schema.py`)
