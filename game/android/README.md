# شوالیهٔ سایه — نسخهٔ اندروید (APK)

بازی نقش‌آفرینی سه‌بعدی فارسی (راست‌به‌چپ) که به‌صورت یک **APK مستقل و آفلاین** بسته‌بندی
شده است. موتور بازی Three.js است که داخل یک WebView تمام‌صفحه اجرا می‌شود؛ هیچ اینترنتی
لازم نیست و همهٔ دارایی‌ها (مدل‌ها، بافت‌ها، کد) داخل APK هستند.

## نسخه‌ها

| نسخه | versionCode | تغییرات |
|---|---:|---|
| 1.2.0 | 2 | نسخهٔ اول: مدل‌ها + رنگ پایه (قسمت‌های ۱ و ۲) |
| **1.3.0** | **3** | **قسمت ۳ — بافت‌های کامل PBR**: نقشه‌های نرمال، ORM (occlusion/roughness/metallic) و تابش، محیط‌نگاشت IBL، کیفیت گرافیک قابل تنظیم |

## ساختار

```text
game/android/
├── build_apk.py             # ساخت APK بدون وابستگی (aapt2 + dx + openssl)
├── build_web.py             # باندل تک‌فایلی وب برای WebView (بدون ES module / fetch)
├── sync_mobile_models.py    # ساخت GLBهای ۱۲۸px (PBR موبایل) برای assets
├── serve_apk.py             # صفحهٔ دانلود فارسی + سرو فایل APK
├── keys/                    # کلید امضای ثابت (از ۱٫۳٫۰ به بعد)
│   ├── shadow_knight_release.pem
│   └── shadow_knight_release.crt
├── shadow_knight.apk        # خروجی نهایی
└── app/src/main/
    ├── AndroidManifest.xml
    ├── res/drawable/ic_launcher.png
    └── assets/
        ├── index.html        # رابط فارسی RTL (HUD، اینونتوری، تنظیمات)
        ├── css/game.css
        ├── js/game.js        # دنیای سه‌بعدی، مبارزه، مینی‌مپ، صدا
        ├── js/ui.js          # منو، اینونتوری، پیش‌نمایش سه‌بعدی قهرمان
        ├── build/            # خروجی build_web.py (app.bundle.js + glb-data.js)
        ├── models/*.glb      # ۱۳ مدل با بافت PBR ۱۲۸px
        └── vendor/three/     # Three.js 0.170.0 + GLTFLoader + RoomEnvironment
```

## بازسازی کامل (از صفر تا APK)

```bash
# ۱) دارایی‌های سه‌بعدی + بافت‌های PBR (۲۵۶px کامل → game/modeling/exports)
python3 game/modeling/build_models.py

# ۲) GLBهای سبک ۱۲۸px برای موبایل → game/android/app/src/main/assets/models
python3 game/android/sync_mobile_models.py

# ۳) باندل تک‌فایلی وب (Three.js + بازی + GLBهای base64)
python3 game/android/build_web.py

# ۴) ساخت و امضای APK (نیاز به toolchain: aapt2, android.jar, dx.jar)
python3 game/android/build_apk.py --toolchain /tmp/apk-toolchain
```

## نکات فنی مهم

- **بدون ES module و بدون fetch:** WebView روی `file:///android_asset/` هم `import` را
  مسدود می‌کند هم `XMLHttpRequest`/`fetch` محلی را. برای همین `build_web.py` با esbuild
  همه‌چیز را در یک اسکریپت کلاسیک (`app.bundle.js`) باندل می‌کند و GLBها به‌صورت base64
  در `glb-data.js` قرار می‌گیرند و با `GLTFLoader.parse()` تحلیل می‌شوند.
- **امضای دوگانه:** APK با JAR v1 و APK Signature Scheme v2 امضا می‌شود (شناسه‌الگوریتم
  `0x0103`، RSA PKCS#1 v1.5 + SHA-256) و `resources.arsc` روی مرز ۴ بایتی هم‌تراز است
  (شرط نصب اندروید ۱۱+).
- **کلید امضای ثابت:** از نسخهٔ ۱٫۳٫۰ به بعد همهٔ بیلدها با `keys/shadow_knight_release.*`
  امضا می‌شوند، بنابراین نسخه‌های بعدی روی نسخهٔ نصب‌شده به‌روزرسانی می‌شوند
  (بدون حذف). **این کلید را گم نکنید.**

## نصب

1. فایل `shadow_knight.apk` را روی گوشی کپی کنید و روی آن بزنید.
2. اگر پیام «نصب از منابع ناشناس» آمد، اجازه دهید.
3. اگر Play Protect هشدار داد، **Install anyway** را بزنید.
4. آیکون **شوالیهٔ سایه** را باز کنید.

### به‌روزرسانی از ۱٫۲٫۰

نسخهٔ ۱٫۲٫۰ با کلید موقت (که پاک شد) امضا شده بود، پس نصب مستقیم ۱٫۳٫۰ روی آن ممکن نیست:
یک‌بار نسخهٔ قدیمی را حذف و ۱٫۳٫۰ را نصب کنید. از ۱٫۳٫۰ به بعد، به‌روزرسانی‌ها **در جا**
انجام می‌شوند چون کلید ثابت است.

## بررسی‌های خودکار

- `apksigner verify --verbose` → v1 ✅ v2 ✅ (یک امضاکننده)
- `aapt2 dump badging` → `com.skyreels.shadowknight`، versionCode 3 / 1.3.0، minSdk 21، targetSdk 34
- `gltf-validator` → هر ۱۳ GLB: **۰ خطا** (فقط هشدار tangent-space که Three.js با مشتق
  هندسی جبران می‌کند)
- `node --check` روی باندل JS ✅
