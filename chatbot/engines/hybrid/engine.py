"""Hybrid — LLM hiểu tin + luật kiểm chứng (trước đây gọi nhầm là "phương pháp 2 LLM", tag v0.2-llm).

Không phải LLM thuần: còn dùng regex (SĐT, địa chỉ, kiểm chứng kích thước), mượn FAQ của luật, quay về luật khi
LLM lỗi, và câu trả lời là câu viết sẵn. Giữ lại làm NỀN cho phương pháp 3 (Routing).


- LLM đọc tin → JSON đúng khuôn `schema.HieuTin` (ý định, FAQ, kích thước, có cần người không, lý do).
- Regex (phương pháp 1) vẫn chạy song song để KIỂM CHỨNG: kích thước LLM đọc khác regex → cảnh báo người.
- Tên / SĐT / địa chỉ vẫn do regex (đã làm tốt, LLM nhỏ dễ sai).
- Ollama lỗi / sai khuôn → tự quay về phương pháp luật (fallback).
- Cache trên máy (data/llm_cache.jsonl) theo model + prompt + tin nhắn → chạy đánh giá lại không tốn thời gian.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import requests
from pydantic import ValidationError

from haiphat_core.extractor import Extracted, extract
from haiphat_core.rules import BAT_CARO, BAT_XAM

from ..rules import RulesEngine
from .schema import HieuTin

HERE = Path(__file__).resolve().parent
CACHE = HERE.parents[2] / "data" / "llm_cache.jsonl"
HIEU_DUOC = {"hoi_gia", "gui_kich_thuoc", "chon_loai_bat", "chot_don", "gui_thong_tin_nhan_hang",
             "hoi_thong_tin_san_pham"}
TRA_LOI_TU_DO = ("ten", "sdt", "dia_chi", "ghi_chu")


class HybridEngine:
    name = "hybrid"

    def __init__(self, model: str | None = None, url: str | None = None):
        self.model = model or os.environ.get("OLLAMA_MODEL", "qwen3:1.7b")
        self.url = (url or os.environ.get("OLLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.phuong_phap = f"Hybrid: LLM {self.model} hiểu tin + luật kiểm chứng, câu trả lời viết sẵn"
        self.rules = RulesEngine()
        self.prompt = (HERE / "prompt.md").read_text()
        self.examples = json.loads((HERE / "examples.json").read_text())
        self.schema = HieuTin.model_json_schema()
        self._sig = hashlib.sha1((self.model + self.prompt + json.dumps(self.examples)).encode()).hexdigest()[:10]
        self._cache = self._load_cache()

    # ---------------- gọi LLM ----------------
    def _messages(self, text: str) -> list[dict]:
        msgs = [{"role": "system", "content": self.prompt}]
        for e in self.examples:  # few-shot: mỗi ví dụ là 1 cặp hỏi–đáp mẫu
            msgs.append({"role": "user", "content": e["tin"]})
            msgs.append({"role": "assistant", "content": json.dumps(e["json"], ensure_ascii=False)})
        msgs.append({"role": "user", "content": text})
        return msgs

    def phan_tich(self, text: str) -> HieuTin | None:
        key = f"{self._sig}:{text}"
        if key in self._cache:
            return HieuTin.model_validate(self._cache[key])
        try:
            r = requests.post(f"{self.url}/api/chat", timeout=120, json={
                "model": self.model, "messages": self._messages(text), "format": self.schema,
                "stream": False, "think": False, "keep_alive": "30m", "options": {"temperature": 0},
            })
            r.raise_for_status()
            h = HieuTin.model_validate_json(r.json()["message"]["content"])
        except (requests.RequestException, KeyError, ValueError, ValidationError):
            return None
        self._save_cache(key, h)
        return h

    @staticmethod
    def sua_mau_thuan(h: HieuTin, ex: Extracted) -> HieuTin:
        """Output validation: model nhỏ hay tự mâu thuẫn → sửa theo luật nhất quán."""
        h = h.model_copy(deep=True)
        # kích thước trùng lặp (model hay lặp lại 1 kích thước với so_tam khác) → gộp
        seen, sizes = set(), []
        for k in h.kich_thuoc:
            if (k.ngang, k.cao) not in seen:
                seen.add((k.ngang, k.cao))
                sizes.append(k)
        h.kich_thuoc = sizes
        # hỏi thông tin sản phẩm mà không nói FAQ nào → mượn FAQ của regex; vẫn không có → cần người
        if h.y_dinh == "hoi_thong_tin_san_pham" and not h.faq:
            h.faq = list(ex.faq)
            if not h.faq and (ex.hoi_gia or ex.sizes):
                # "Tư vấn bạt cuốn…", "giá bao nhiêu" → thực chất là hỏi giá, bot tự xử lý được
                h.y_dinh, h.can_nguoi = "hoi_gia", False
            elif not h.faq:
                h.can_nguoi = True
                h.ly_do = h.ly_do or "hỏi thông tin chưa có câu trả lời"
        # xã giao / ý định bot tự xử lý được (không kèm câu hỏi lạ) → không cần người
        if h.y_dinh == "xa_giao":
            h.can_nguoi = False
            if ex.hoi_gia:  # "ừ t muốn mua bạt": model nhỏ hay xếp là xã giao → thực chất muốn mua / hỏi giá
                h.y_dinh = "hoi_gia"
        # ngoài phạm vi / phàn nàn → luôn cần người
        if h.y_dinh in ("hoi_ngoai_pham_vi", "phan_nan"):
            h.can_nguoi = True
        return h

    # ---------------- giao diện Engine ----------------
    def hieu(self, text: str, cho: str | None = None) -> Extracted:
        ex = extract(text)              # regex: SĐT, tên, địa chỉ, ngữ cảnh… + để kiểm chứng
        h = self.phan_tich(text)
        ex.llm = h
        ex.llm_ghi_chu = []
        if h is None:
            return ex
        h = ex.llm = self.sua_mau_thuan(h, ex)
        # LLM quyết định ý định / FAQ
        ex.faq = list(dict.fromkeys(h.faq))
        if h.y_dinh == "hoi_gia":
            ex.hoi_gia = True
        if h.y_dinh == "chot_don":
            ex.chot = True
        if h.y_dinh == "xa_giao":
            ex.xa_giao = True
        if h.loai_bat and not ex.loai:
            ex.loai = BAT_XAM if h.loai_bat == "xam" else BAT_CARO
        # kích thước: kiểm chứng chéo với regex
        llm_sizes = [(k.ngang, k.cao) for k in h.kich_thuoc]
        re_sizes = [(n, c) for n, c, _ in ex.sizes]
        if llm_sizes and not re_sizes:
            ex.sizes = [(k.ngang, k.cao, ex.loai) for k in h.kich_thuoc]
            if h.kich_thuoc[0].so_tam > 1 and not ex.so_tam:
                ex.so_tam = h.kich_thuoc[0].so_tam
            ex.llm_ghi_chu.append(f"kích thước do LLM đọc ({_fmt(llm_sizes)}), regex không đọc được — kiểm tra lại số")
        elif llm_sizes and re_sizes and sorted(llm_sizes) != sorted(re_sizes) and not (
                # chỉ đảo ngang/cao mà tin có ghi rõ "ngang"/"cao" → regex đọc theo nhãn là đúng, không cần cảnh báo
                sorted(tuple(sorted(x)) for x in llm_sizes) == sorted(tuple(sorted(x)) for x in re_sizes)
                and re.search(r"ngang|cao|rộng|dài|ngag|ngan", text.lower())):
            ex.llm_ghi_chu.append(f"LLM đọc kích thước {_fmt(llm_sizes)} khác regex {_fmt(re_sizes)} — đang dùng "
                                  f"số của regex, kiểm tra lại")
        return ex

    def co_tin_hieu(self, ex: Extracted) -> bool:
        h = getattr(ex, "llm", None)
        return self.rules.co_tin_hieu(ex) or bool(h and h.y_dinh in HIEU_DUOC)

    def chan_truoc(self, ex: Extracted, cho: str | None = None) -> str | None:
        h = getattr(ex, "llm", None)
        if h is None:
            return self.rules.chan_truoc(ex)  # fallback
        if not h.can_nguoi and h.y_dinh not in ("hoi_ngoai_pham_vi", "phan_nan"):
            return None
        if cho in TRA_LOI_TU_DO and not ex.la_cau_hoi:
            return None  # khách đang trả lời tên/địa chỉ/ghi chú → không chặn, chỉ cảnh báo (canh_bao)
        if _tra_loi_dung_cau_hoi(ex, cho):
            ex.llm_bo_qua = True  # LLM chỉ thấy 1 tin lẻ ("xám") nên hiểu nhầm; tin đã trả lời đúng câu bot hỏi
            return None
        return f"LLM: {h.ly_do}"

    def chan_sau(self, ex: Extracted, hieu_theo_ngu_canh: bool) -> str | None:
        if getattr(ex, "llm", None) is None:
            return self.rules.chan_sau(ex, hieu_theo_ngu_canh)
        if not self.co_tin_hieu(ex) and not hieu_theo_ngu_canh:
            return "bot không hiểu tin này"
        return None

    def canh_bao(self, ex: Extracted, tra_loi_tu_do: bool) -> str | None:
        h = getattr(ex, "llm", None)
        if h is None:
            rb = self.rules.canh_bao(ex, tra_loi_tu_do)
            return "LLM không chạy (Ollama?) — đang dùng phương pháp luật" + (f"; {rb}" if rb else "")
        notes = list(getattr(ex, "llm_ghi_chu", []))
        if h.can_nguoi and not getattr(ex, "llm_bo_qua", False):
            notes.append(f"LLM cho rằng cần người xem: {h.ly_do}")
        return "; ".join(notes) or None

    # ---------------- cache ----------------
    def _load_cache(self) -> dict:
        if not CACHE.exists():
            return {}
        out = {}
        for line in CACHE.open():
            if line.strip():
                d = json.loads(line)
                out[d["k"]] = d["v"]
        return out

    def _save_cache(self, key: str, h: HieuTin) -> None:
        self._cache[key] = h.model_dump()
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        with CACHE.open("a") as f:
            f.write(json.dumps({"k": key, "v": self._cache[key]}, ensure_ascii=False) + "\n")


def _tra_loi_dung_cau_hoi(ex: Extracted, cho: str | None) -> bool:
    """Tin khách trả lời đúng câu bot đang chờ (theo regex) → coi như hiểu được."""
    return bool(
        (cho in ("loai", "xac_nhan_caro") and (ex.loai or ex.dong_y))
        or (cho == "kich_thuoc" and (ex.sizes or ex.ngang is not None or ex.cao is not None))
        or (cho == "chia" and (ex.chia is not None or ex.dong_y))
        or (cho == "so_pk" and ex.phu_kien is not None)
    ) and not ex.chu_de_can_nguoi


def _fmt(sizes: list[tuple[float, float]]) -> str:
    return ", ".join(f"{n:g}x{c:g}" for n, c in sizes)
