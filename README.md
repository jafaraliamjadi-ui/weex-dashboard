# داشبورد فیوچرز Weex (فقط‌خواندنی)

نمایش موجودی، معاملات باز و درصد سود/زیان روی گوشی.
این برنامه فقط درخواست GET می‌زند و هیچ سفارشی باز یا بسته نمی‌کند.

## ۱) ساخت کلید API در Weex
یک کلید **جدید** فقط با دسترسی **خواندن (Read-only)** بسازید. تیک معامله و برداشت نباید فعال باشد.
اگر Weex اجازه می‌دهد، IP سرور VPS را در whitelist بگذارید.

## ۲) نصب روی VPS
```bash
cd weex-dashboard
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env        # کلیدهای Weex و DASHBOARD_TOKEN را بگذارید
uvicorn server:app --host 127.0.0.1 --port 8000
```
توکن را اینطور بسازید: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`

## ۳) اجرای دائمی (systemd)
فایل `/etc/systemd/system/weex-dashboard.service`:
```ini
[Unit]
Description=Weex dashboard
After=network.target

[Service]
WorkingDirectory=/root/weex-dashboard
ExecStart=/root/weex-dashboard/venv/bin/uvicorn server:app --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```
سپس: `systemctl daemon-reload && systemctl enable --now weex-dashboard`

## ۴) HTTPS (ضروری)
توکن از اینترنت می‌گذرد، پس حتماً HTTPS بگذارید. ساده‌ترین راه Caddy است
(با یک دامنه که به IP سرور اشاره کند):
```
yourdomain.com {
    reverse_proxy 127.0.0.1:8000
}
```

## ۵) استفاده روی گوشی
آدرس `https://yourdomain.com` را در Chrome باز کنید، توکن را وارد کنید،
بعد منوی Chrome ← **Add to Home screen**. مثل یک اپ نصب می‌شود.

## ۶) ساخت APK (بدون Android Studio)
پوشه‌ی `android/` یک اپ اندروید کامل است که همان صفحه را داخل خودش دارد.
APK را GitHub خودش می‌سازد:

1. در github.com یک مخزن **Private** جدید بسازید.
2. کل محتوای همین پوشه را (شامل `.github` و `android`) داخلش آپلود کنید.
   فایل `.env` را هرگز آپلود نکنید.
3. تب **Actions** ← workflow به اسم **Build APK** (بعد از چند دقیقه سبز می‌شود).
4. روی آن کلیک کنید و از پایین صفحه‌ی **Artifacts** فایل `weex-dashboard-apk` را دانلود کنید (zip است، داخلش `app-debug.apk`).
5. APK را روی گوشی نصب کنید (اجازه‌ی نصب از منبع ناشناس لازم است).
6. اولین بار در اپ آدرس سرور و توکن را وارد کنید.

نکته: اگر بدون HTTPS و با آدرس `http://IP:8000` وصل شوید کار می‌کند، ولی توکن بدون رمزنگاری می‌رود.
بهتر است HTTPS بگذارید.

## عیب‌یابی
اگر موجودی یا پوزیشن‌ها خالی یا صفر بود، با توکن این آدرس را باز کنید تا پاسخ خام Weex را ببینید
و نام فیلدها را بررسی کنید:
```bash
curl -H "Authorization: Bearer TOKEN" https://yourdomain.com/api/raw
```
آن خروجی را (بدون کلیدها) برای من بفرستید تا نام فیلدها را دقیق کنم.
