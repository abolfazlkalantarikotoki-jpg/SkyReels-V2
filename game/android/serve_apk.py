#!/usr/bin/env python3
"""Serve the built APK with a Persian RTL download page (for preview in browser)."""
from __future__ import annotations

import http.server
import os
import socketserver

ROOT = os.path.dirname(os.path.abspath(__file__))
APK = os.path.join(ROOT, "shadow_knight.apk")
PORT = int(os.environ.get("PORT", "8090"))

PAGE = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>دانلود شوالیهٔ سایه</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh; display: grid; place-items: center;
    font-family: Vazirmatn, Tahoma, "Segoe UI", sans-serif;
    background: radial-gradient(circle at 50% 0%, #24183a 0%, #0b0a0e 60%);
    color: #e9e3f5; padding: 24px;
  }
  .card {
    width: min(560px, 100%); background: linear-gradient(180deg, #17121f, #0e0b14);
    border: 1px solid #4a3a63; border-radius: 20px; padding: 28px 26px 24px;
    box-shadow: 0 24px 80px rgba(0,0,0,.6), inset 0 1px 0 rgba(255,255,255,.05);
    text-align: center;
  }
  .crest {
    width: 92px; height: 92px; margin: 0 auto 14px; border-radius: 50%;
    background: radial-gradient(circle at 35% 30%, #6b4aa8, #24143a 70%);
    border: 2px solid #d9ad5b; display: grid; place-items: center;
    font-size: 42px; box-shadow: 0 0 32px rgba(168,85,255,.45);
  }
  h1 { margin: 0 0 6px; font-size: 26px; color: #f3e6c8; letter-spacing: .2px; }
  .sub { margin: 0 0 22px; color: #b8a9d4; font-size: 14px; }
  .btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 10px;
    width: 100%; padding: 16px 22px; border-radius: 14px; text-decoration: none;
    font-size: 18px; font-weight: 700; color: #1a1024;
    background: linear-gradient(180deg, #f0cf8a, #d9ad5b 55%, #b98a3c);
    border: 1px solid #f7e2b4;
    box-shadow: 0 10px 28px rgba(217,173,91,.35), inset 0 1px 0 rgba(255,255,255,.6);
    transition: transform .12s ease, filter .12s ease;
  }
  .btn:hover { transform: translateY(-1px); filter: brightness(1.05); }
  .btn:active { transform: translateY(0); }
  .meta { margin: 14px 0 20px; color: #9b8db8; font-size: 13px; line-height: 1.9; }
  .steps {
    text-align: right; background: rgba(255,255,255,.03); border: 1px solid #362a4b;
    border-radius: 14px; padding: 14px 16px; font-size: 13.5px; line-height: 2; color: #cdbfe6;
  }
  .steps b { color: #f3e6c8; }
  .steps ol { margin: 6px 22px 0 0; padding: 0; }
  .warn { margin-top: 14px; font-size: 12.5px; color: #c9a35f; line-height: 1.9; }
</style>
</head>
<body>
  <main class="card">
    <div class="crest">⚔</div>
    <h1>شوالیهٔ سایه</h1>
    <p class="sub">نسخهٔ ۱٫۳٫۰ — بازی نقش‌آفرینی سه‌بعدی اندروید</p>
    <p class="sub" style="margin-top:-14px">به‌روزرسانی: بافت‌های کامل PBR (نرمال، ORM، تابش)</p>

    <a class="btn" id="dl" href="/shadow_knight.apk" download="shadow_knight.apk">
      ⬇ دانلود فایل APK
    </a>
    <p class="meta">حجم: {size} مگابایت &nbsp;•&nbsp; اندروید ۵٫۰ به بالا (API 21–34)</p>

    <div class="steps">
      <b>راهنمای نصب روی گوشی:</b>
      <ol>
        <li>فایل APK را دانلود و روی گوشی کپی کنید.</li>
        <li>روی فایل بزنید؛ اگر پیام «نصب از منابع ناشناس» آمد، اجازه دهید.</li>
        <li>اگر Play Protect هشدار داد، گزینهٔ <b>Install anyway</b> را بزنید.</li>
        <li>بعد از نصب، آیکون <b>شوالیهٔ سایه</b> را باز کنید و وارد میدان شوید.</li>
      </ol>
      <div style="margin-top:10px;padding-top:10px;border-top:1px dashed #362a4b">
        <b>اگر نسخهٔ ۱٫۲٫۰ را نصب دارید:</b> چون این نسخه با کلید امضای موقت نسخهٔ قبل
        امضا نشده، برای نصب ۱٫۳٫۰ ابتدا نسخهٔ قدیمی را <b>حذف</b> کنید. از این نسخه به بعد
        کلید امضا ثابت می‌مانَد و به‌روزرسانی‌های بعدی بدون حذف نصب می‌شوند.
      </div>
    </div>
    <p class="warn">در صورت دیدن پیام «اپلیکیشن نصب نشد»، نسخهٔ قبلی را حذف و دوباره نصب کنید.</p>
  </main>
</body>
</html>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    def _serve(self, head_only=False):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html", "/download"):
            body = PAGE.replace("{size}", f"{os.path.getsize(APK) / 1024 / 1024:.1f}").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if not head_only:
                self.wfile.write(body)
        elif path in ("/shadow_knight.apk", "/download.apk"):
            data = open(APK, "rb").read()
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Disposition", 'attachment; filename="shadow_knight.apk"')
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            if not head_only:
                self.wfile.write(data)
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        self._serve(False)

    def do_HEAD(self):
        self._serve(True)

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


if __name__ == "__main__":
    with Server(("0.0.0.0", PORT), Handler) as httpd:
        print(f"Serving APK download page on http://0.0.0.0:{PORT}/", flush=True)
        httpd.serve_forever()
