"""✨ AI gợi ý câu trả lời cho tin cần người — CHỈ LÀ NHÁP để nhân viên sửa, không bao giờ tự gửi khách.

LLM được đưa: thông tin chính thức của shop (FAQ, giá) + vài lượt hội thoại gần nhất.
Dặn rõ: không hứa chính sách shop chưa có (giảm giá, đổi trả, bảo hành…) → hẹn kiểm tra / gọi hotline.
"""
from __future__ import annotations

import os
import re
from difflib import SequenceMatcher

import requests

from haiphat_core import templates as T
from haiphat_core.extractor import CHU_DE_CAN_NGUOI, bo_dau

PROMPT = f"""Bạn soạn NHÁP câu trả lời cho nhân viên bán bạt cuốn che nắng mưa (nhân viên sẽ đọc và sửa trước khi gửi).
Xưng "em", gọi "anh/chị", ngắn gọn 1–3 câu, lịch sự, có "dạ"/"ạ".

THÔNG TIN CHÍNH THỨC (chỉ dùng đúng các thông tin này, không thêm số liệu khác):
- Giá: bạt 35.000 đồng/m², bộ phụ kiện 240.000 đồng/bộ, miễn phí ship toàn quốc, giao 3–5 ngày.
- Chỉ có 2 loại: bạt xám và bạt trong suốt caro. Không bán ống/thanh sắt.
{chr(10).join("- " + v.replace(chr(10), " ") for v in T.FAQ.values())}

TUYỆT ĐỐI KHÔNG tự hứa: giảm giá, đổi trả, kiểm hàng, thanh toán khi nhận, bảo hành, lắp đặt tận nơi, may theo yêu cầu đặc biệt.
Gặp các việc đó → nói em kiểm tra lại / xin phép quản lý rồi báo, hoặc mời gọi hotline/Zalo {T.HOTLINE}.
Chỉ trả về đúng câu trả lời của nhân viên, không giải thích, KHÔNG chép lại câu của khách."""

# Few-shot: model nhỏ cần ví dụ mới biết phải VIẾT CÂU TRẢ LỜI (không thì nó hay chép lại câu khách)
VI_DU = [
    ("nhận hàng rồi mới trả tiền được không em",
     "Dạ về hình thức thanh toán em xin phép kiểm tra lại với quản lý rồi báo anh/chị ngay ạ."),
    ("bạt này gió to có bị rách không shop",
     "Dạ bạt dày 0.20mm, định lượng 200g/m², che mưa nắng tốt ạ. Về khả năng chịu gió lớn em xin kiểm tra kỹ "
     "rồi báo lại anh/chị chính xác nhé ạ."),
    ("có bớt chút nào không em",
     "Dạ giá bên em là 35.000 đồng/m² và phụ kiện 240.000 đồng/bộ, đã miễn phí ship ạ. Để em hỏi quản lý xem có "
     "hỗ trợ thêm được cho anh/chị không rồi báo lại ngay ạ."),
]


def kiem_tra_hua_hen(cau: str) -> str | None:
    """Gợi ý đụng chủ đề shop chưa có chính sách mà KHÔNG kèm câu hẹn kiểm tra → có thể AI đang tự hứa."""
    a = bo_dau(cau.lower())
    hen_lai = re.search(r"kiem tra|hoi (lai )?quan ly|xin phep|bao lai|hotline|zalo|xac nhan lai", a)
    for chu_de, pat in CHU_DE_CAN_NGUOI:
        if re.search(pat, a) and not hen_lai:
            return f"Gợi ý có nhắc tới {chu_de} — AI có thể đang TỰ HỨA chính sách shop chưa có. Sửa kỹ!"
    return None


def goi_y(log: list[dict], tin: str) -> tuple[str, str | None]:
    lich_su = []
    for m in log[-12:]:
        if m["role"] == "khach":
            lich_su.append(f"KHÁCH: {m['text']}")
        elif m["role"] == "shop":
            lich_su.append(f"NHÂN VIÊN: {m['text']}")
        elif m["role"] == "bot":
            cau = [t for t in m["text"] if not t.startswith(("⚠️", "✅"))]
            if cau:
                lich_su.append(f"NHÂN VIÊN: {cau[0][:300]}")
    noi_dung = "HỘI THOẠI GẦN ĐÂY:\n" + "\n".join(lich_su[-8:]) + f"\n\nTIN KHÁCH CẦN TRẢ LỜI:\n{tin}"
    msgs = [{"role": "system", "content": PROMPT}]
    for hoi, dap in VI_DU:
        msgs += [{"role": "user", "content": f"TIN KHÁCH CẦN TRẢ LỜI:\n{hoi}"}, {"role": "assistant", "content": dap}]
    msgs.append({"role": "user", "content": noi_dung})
    r = requests.post(f"{os.environ.get('OLLAMA_URL', 'http://localhost:11434')}/api/chat", timeout=120, json={
        "model": os.environ.get("OLLAMA_MODEL", "qwen3:1.7b"), "stream": False, "think": False,
        "options": {"temperature": 0.3, "num_predict": 200}, "keep_alive": "30m", "messages": msgs})
    r.raise_for_status()
    cau = r.json()["message"]["content"].strip()
    # chốt chặn: AI chỉ chép lại câu khách / quá ngắn → không đưa ra gợi ý vô dụng
    giong = SequenceMatcher(None, re.sub(r"\W+", " ", cau.lower()), re.sub(r"\W+", " ", tin.lower())).ratio()
    if giong > 0.7 or len(cau) < 15:
        raise ValueError("AI chỉ chép lại câu khách — model quá nhỏ, hãy tự trả lời")
    return cau, kiem_tra_hua_hen(cau)
