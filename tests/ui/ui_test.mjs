// Test giao diện bằng trình duyệt giả lập (jsdom) — cần server đang chạy ở localhost:8000.
//   cd tests/ui && npm install && npm test
// Kiểm tra: gửi tin → ô nhập xoá ngay, tin khách hiện ra, bot trả lời, khung đơn hàng có dữ liệu, không lỗi JS.
import { JSDOM } from "jsdom";
const BASE = process.env.BASE || "http://localhost:8000";
const KHACH = "__ui_test__";
const html = await (await fetch(BASE + "/")).text();
const loi = [];
const dom = new JSDOM(html, { runScripts: "dangerously", url: BASE + "/", pretendToBeVisual: true,
  beforeParse(w) {
    w.fetch = (u, o) => fetch(new URL(u, BASE), o);
    w.navigator.clipboard = { writeText: async () => {} };
    w.alert = (m) => loi.push("alert: " + m);
    w.addEventListener("error", (e) => loi.push("JS: " + e.message));
    w.localStorage.setItem("cur", KHACH); w.localStorage.setItem("engine", "rules");
  } });
const w = dom.window, $ = (id) => w.document.getElementById(id);
const ngu = (ms) => new Promise((r) => setTimeout(r, ms));
let ok = true;
const kiem = (dk, mo_ta) => { console.log((dk ? "✔" : "✘") + " " + mo_ta); ok &&= dk; };
await ngu(800);
for (const tin of ["chào", "cao 3 ngang 4 xám", "có giảm giá không"]) {
  $("text").value = tin;
  $("text").dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
  kiem($("text").value === "", `"${tin}": ô nhập xoá ngay sau Enter`);
  await ngu(1500);
  kiem([...w.document.querySelectorAll(".k")].some((e) => e.textContent === tin), `"${tin}": tin khách hiện trong khung chat`);
  kiem($("text").value === "", `"${tin}": ô nhập vẫn rỗng sau khi bot trả lời`);
  kiem(!![...w.document.querySelectorAll(".cmd")].every((e) => !e.textContent.includes("❌")), `"${tin}": không báo lỗi gửi`);
}
kiem($("info").textContent.includes("bạt xám 4×3m"), "khung đơn hàng hiện đơn 4×3m");
kiem(!!$("draft"), "câu khó → có khung cần người với ô gợi ý");
kiem(loi.length === 0, "không có lỗi JavaScript " + (loi.length ? JSON.stringify(loi) : ""));
await fetch(BASE + "/api/session/" + KHACH, { method: "DELETE" });
process.exit(ok ? 0 : 1);
