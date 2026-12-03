# Hybrid — LLM hiểu tin + luật kiểm chứng (bản cũ của "phương pháp 2", tag `v0.2-llm`)

> ⚠️ Bản này **không phải LLM thuần**: LLM chỉ phân loại ý định / cần người, còn regex đọc SĐT, địa chỉ,
> kiểm chứng kích thước, mượn FAQ của luật, quay về luật khi LLM lỗi; câu trả lời là câu viết sẵn.
> Vì trộn luật nên nó được tách ra đây, làm **nền cho phương pháp 3 (Routing)**.
> Phương pháp 2 đúng nghĩa (LLM thuần) nằm ở `../llm/`.
> Số liệu bên dưới là của bản trộn này.

> Engine: `CHATBOT_ENGINE=hybrid` · Model: Qwen3 chạy qua Ollama (`OLLAMA_MODEL`)

## 1. Phương pháp là gì

Cho một mô hình ngôn ngữ (LLM) **đọc hiểu** tin khách thay cho luật viết tay:

- **Prompt Engineering** (`prompt.md`): mô tả cho LLM shop *có* thông tin chính thức gì — câu hỏi ngoài
  danh sách đó thì phải đánh dấu "cần người", không được đoán.
- **Structured Output** (`schema.py`): Pydantic → JSON Schema → Ollama `format=` ép LLM trả **JSON đúng khuôn**
  (ý định, FAQ, kích thước, loại bạt, cần người không, lý do). Pydantic kiểm tra lại lần nữa.
- **Few-shot** (`examples.json`): 11 ví dụ mẫu viết theo cách khách gõ thật (dữ liệu tự soạn — repo public).

LLM chỉ **hiểu**, không **trả lời khách** và không **tính tiền** — câu trả lời và số tiền vẫn do code (quy trình
chốt đơn + `haiphat_core`) tạo ra, nên không thể bịa giá.

## 2. Áp vào Hải Phát thế nào

```
Tin khách ──┬──► LLM (Qwen) ──► JSON {y_dinh, faq, kich_thuoc, loai_bat, can_nguoi, ly_do}
            │                        │
            │                        ▼
            │              [Sửa mâu thuẫn]  output validation:
            │                • kích thước lặp → gộp
            │                • "hỏi thông tin" mà không có FAQ → mượn FAQ regex, vẫn không có → cần người
            │                • xã giao → không cần người · ngoài phạm vi / phàn nàn → luôn cần người
            │                        │
            └──► Regex (phương pháp 1): SĐT, tên, địa chỉ, ngữ cảnh + KIỂM CHỨNG CHÉO kích thước
                                     │
                                     ▼
        can_nguoi + câu hỏi ──► ⚠️ CẦN NGƯỜI (lý do do LLM viết)
        kích thước LLM ≠ regex ──► dùng số của regex + ⚠️ KIỂM TRA LẠI
        Ollama lỗi / sai khuôn ──► tự quay về phương pháp luật (fallback)
                                     │
                                     ▼
              Quy trình chốt đơn (state.py, dùng chung) → báo giá / hỏi thông tin / xác nhận
```

Cache trên máy (`data/llm_cache.jsonl`) theo *model + prompt + tin* — đổi prompt thì tự hỏi lại LLM.

## 3. Ưu / nhược

| Ưu | Nhược |
|---|---|
| Hiểu từ mới, ý ngầm, câu dài mà không cần ai viết luật ("ưng thì lấy không ưng trả lại" → *hỏi đổi trả*) | Chậm: qwen3:1.7b trên CPU laptop **3–8 giây/tin** (luật: 0,2 ms) |
| Tự viết **lý do** chuyển người — nhân viên đọc là hiểu ngay | Model nhỏ hay **tự mâu thuẫn** (vd "xã giao" nhưng lại "cần người") → phải có lớp sửa |
| Đổi hành vi bằng cách sửa prompt / ví dụ, không sửa code | Có thể **bịa** chi tiết (vd thêm 1 kích thước không có) → số liệu phải kiểm chứng bằng regex |
| Chạy trên máy, không tốn API, dữ liệu khách không ra ngoài | Tốn RAM (~2GB với 1.7b) — máy yếu bị lag |

## 4. Kết quả đo

**Thử tay với qwen3:1.7b (laptop CPU), trước khi thêm lớp sửa mâu thuẫn:**

| Tin khách | LLM hiểu | |
|---|---|---|
| ưng thì lấy không ưng trả lại có đc ko | cần người — "hỏi về đổi trả" | ✅ |
| có xuất hóa đơn VAT không | cần người — "hỏi hóa đơn VAT" | ✅ |
| chịu tải ngang 4m ko | cần người ✅ nhưng gắn nhầm FAQ "dây kéo" | ⚠️ |
| 9m ngang dọc xuống 1m6 bạt xám | bịa thêm 1 kích thước, bỏ sót "xám" | ❌ → regex kiểm chứng sửa được |
| bạt hàn quốc hay gì | đúng ý "hỏi chất liệu" nhưng quên gắn FAQ | ⚠️ → lớp sửa mượn FAQ regex |
| Để tôi xem đã. | xã giao nhưng lại "cần người" | ⚠️ → lớp sửa |

Sau khi thêm lớp sửa mâu thuẫn + kiểm chứng: cả 4 câu sai/thiếu ở trên đều cho câu trả lời đúng.

**So sánh định lượng — 300 tin khách thật, Kaggle GPU T4** (`notebooks/02_llm.ipynb`, Version 1):

| Phương pháp | Bot tự soạn | Chuyển người | Cảnh báo | s/tin (T4) |
|---|---|---|---|---|
| rules | 75% | 21% | 3% | 0,0001 |
| qwen3:1.7b | 48% | **47%** | 5% | 0,90 |
| qwen3:4b | **80%** | **14%** | 6% | **0,87** |
| qwen3:8b | 77% | 18% | 6% | 1,15 |

Mức đồng ý (cùng quyết định trên 1 tin): **4b ↔ 8b 90%** · rules ↔ 4b/8b ~75% · 1.7b ↔ các bên ~40–50%.

Nhận xét:
- **qwen3:1.7b không dùng được** — quá dè dặt, chuyển người gần nửa số tin (kể cả "Tư vấn bạt cuốn…").
- **qwen3:4b là điểm cân bằng tốt nhất**: hiểu gần như 8b (trùng 90%), nhanh ngang 1.7b trên GPU, nhẹ bằng nửa 8b.
- **LLM bắt được ý mà luật bỏ lọt**: "có giảm giá không", "dắt quá đê" (chê đắt), "nhận hàng đúng 2 hình này không",
  "dài 6m có cuốn được không"; và hiểu câu trả lời ngắn ("Đúng rồi", "Chưa ạ", "Ko, mình đang xem").
- **LLM cũng sai**: 8b tự trả lời "treo ngược lên trần được không", "kiểm hàng rồi thanh toán 300k đúng không"
  (chính sách thanh toán — nguy hiểm); lại chuyển người câu dễ: "tính bao nhiêu 1m vuông", "Alo".
- **Kiểm chứng chéo kích thước có ích**: các cảnh báo "LLM đọc khác regex" lộ ra lỗi thật của regex —
  `cao3mx10m` (đọc ngược chiều), `ca0` (gõ 0 thay o), `3 m rưỡi`. Đã sửa trong phương pháp luật.
- Chưa có **bộ nhãn chuẩn** → mới biết các phương pháp *khác nhau ở đâu*, chưa biết *% đúng* của từng bên.

**Trên laptop (CPU i5, không GPU):** qwen3:1.7b 3–8 s/tin, máy lag; 4b sẽ chậm hơn nữa → laptop không hợp để
chạy LLM cho mọi tin. Hướng tiếp: **Routing** — luật xử lý việc chắc chắn, chỉ gọi LLM khi luật không chắc.

## 5. Khi nào nên dùng

- Câu **khó / lạ / dài / nhiều ý** mà luật không chắc — LLM hiểu ý và viết lý do cho người.
- Có máy đủ mạnh (GPU) hoặc chấp nhận vài giây mỗi tin.

Không nên dùng một mình cho: số liệu (kích thước, tiền) — luôn kiểm chứng bằng regex/code.
Hướng tiếp theo: **Routing** — luật xử lý việc dễ (~80% tin, 0,2 ms), chỉ gọi LLM khi luật không chắc.
