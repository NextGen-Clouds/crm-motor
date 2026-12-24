"""
تنظیمات سایت معرفی پیستون (pistonlabs.ir) که از پنل مدیریت عوض می‌شوند؛ فعلاً راه‌های تماس.

مقدار پیش‌فرض از settings.SITE_CONTACT (فایل .env سرور) می‌آید. هر چه در پنل ذخیره شود در یک فایل JSON
کنار دیتابیس پلتفرم (SITE_CONFIG_FILE) می‌ماند و بر پیش‌فرض مقدم است. فایل هر بار خوانده می‌شود
(کوچک است) تا چند پردازش gunicorn همیشه مقدار تازه را ببینند.
"""
import hashlib
import json
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path

from django.conf import settings

CONTACT_KEYS = ("instagram", "whatsapp", "phone", "email", "address", "telegram", "support_hours")
PERSIAN_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def _load():
    try:
        data = json.loads(Path(settings.SITE_CONFIG_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def contact():
    """راه‌های تماس فعلی (مقادیر خام، مثل piston.labs یا 989121234567)."""
    saved = _load().get("contact") or {}
    base = settings.SITE_CONTACT
    return {k: str(saved[k]) if k in saved else str(base.get(k, "") or "") for k in CONTACT_KEYS}


def contact_links():
    """راه‌های تماس آماده برای قالب (لینک کامل)؛ سایت، پشتیبانی داخل برنامه و صفحه تماس از همین می‌خوانند."""
    c = contact()
    return {
        "whatsapp": f"https://wa.me/{c['whatsapp'].lstrip('+')}" if c.get("whatsapp") else "",
        "instagram": f"https://instagram.com/{c['instagram'].lstrip('@')}" if c.get("instagram") else "",
        "instagram_id": c.get("instagram", "").lstrip("@"),
        "phone": c.get("phone", ""),
        "email": c.get("email", ""),
        "address": c.get("address", ""),
        "telegram": f"https://t.me/{c['telegram']}" if c.get("telegram") else "",
        "telegram_id": c.get("telegram", ""),
        "support_hours": c.get("support_hours", ""),
    }


def clean_contact(data):
    """ورودی فرم پنل را مرتب می‌کند. خروجی: (مقادیر، خطاها)."""
    out, errors = {}, {}
    ig = (data.get("instagram") or "").strip()
    ig = re.sub(r"^(https?://)?(www\.)?instagram\.com/", "", ig).strip("/").lstrip("@")
    if ig and not re.fullmatch(r"[A-Za-z0-9._]{1,30}", ig):
        errors["instagram"] = "آیدی اینستاگرام فقط حروف انگلیسی، عدد، نقطه و _ دارد."
    out["instagram"] = ig
    wa = (data.get("whatsapp") or "").translate(PERSIAN_DIGITS)
    wa = re.sub(r"[\s\-+()]", "", wa)
    if wa.startswith("00"):
        wa = wa[2:]
    if wa.startswith("09"):
        wa = "98" + wa[1:]
    if wa and not re.fullmatch(r"98\d{10}", wa):
        errors["whatsapp"] = "شماره واتساپ را مثل ۰۹۱۲۱۲۳۴۵۶۷ بنویسید."
    out["whatsapp"] = wa
    phone = re.sub(r"[\s\-]", "", (data.get("phone") or "").translate(PERSIAN_DIGITS))
    if phone and not re.fullmatch(r"\+?\d{6,15}", phone):
        errors["phone"] = "شماره تلفن درست نیست."
    out["phone"] = phone
    email = (data.get("email") or "").strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        errors["email"] = "ایمیل درست نیست."
    out["email"] = email
    tg = (data.get("telegram") or "").strip()
    tg = re.sub(r"^(https?://)?(www\.)?(t\.me|telegram\.me)/", "", tg).strip("/").lstrip("@")
    if tg and not re.fullmatch(r"[A-Za-z0-9_]{4,32}", tg):
        errors["telegram"] = "آیدی تلگرام فقط حروف انگلیسی، عدد و _ دارد."
    out["telegram"] = tg
    out["support_hours"] = re.sub(r"\s+", " ", (data.get("support_hours") or "")).strip()[:40]
    # نشانی کسب‌وکار (برای صفحه «تماس با ما»؛ درگاه پرداخت و اینماد آن را می‌خواهند)
    out["address"] = re.sub(r"\s+", " ", (data.get("address") or "")).strip()[:200]
    return out, errors


def save_contact(values):
    data = _load()
    data["contact"] = {k: values.get(k, "") for k in CONTACT_KEYS}
    _write(data)


def followup():
    """پیامک پیگیری خودکار برای ثبت‌نامی‌هایی که هنوز کار ثبت نکرده‌اند (پیش‌فرض روشن)."""
    saved = _load().get("followup") or {}
    return {"enabled": bool(saved.get("enabled", True))}


def save_followup(enabled):
    data = _load()
    data["followup"] = {"enabled": bool(enabled)}
    _write(data)


REWARD_DEFAULTS = {"start_jobs": 5, "start_days": 7, "referrer_days": 30, "friend_days": 7}
REWARD_LIMITS = {"start_jobs": 100, "start_days": 90, "referrer_days": 365, "friend_days": 90}


def rewards():
    """جایزه شروع (بعد از start_jobs کار، start_days روز) و معرفی به دوست (روز هدیه معرف و دوست). صفر = خاموش."""
    saved = _load().get("rewards") or {}
    out = {}
    for key, default in REWARD_DEFAULTS.items():
        try:
            out[key] = max(0, min(int(saved.get(key, default)), REWARD_LIMITS[key]))
        except (TypeError, ValueError):
            out[key] = default
    return out


def clean_rewards(data):
    out, errors = {}, {}
    for key in REWARD_DEFAULTS:
        digits = re.sub(r"\D", "", (data.get(key) or "").translate(PERSIAN_DIGITS))
        out[key] = int(digits) if digits else 0
        if out[key] > REWARD_LIMITS[key]:
            errors[key] = f"حداکثر {REWARD_LIMITS[key]}."
    if out["start_days"] and not out["start_jobs"]:
        errors["start_jobs"] = "تعداد کار برای هدیه شروع را بنویسید."
    return out, errors


def save_rewards(values):
    data = _load()
    data["rewards"] = {k: values.get(k, REWARD_DEFAULTS[k]) for k in REWARD_DEFAULTS}
    _write(data)


APP_DEFAULTS = {"version_code": 0, "version_name": "", "notes": "", "file": ""}


def app_release():
    """آخرین نسخه اپ اندروید که در پنل بارگذاری شده (پنل ← اپ). file = نام فایل در پوشه دانلود."""
    saved = _load().get("app") or {}
    out = dict(APP_DEFAULTS)
    out.update({k: saved[k] for k in APP_DEFAULTS if k in saved})
    try:
        out["version_code"] = int(out["version_code"])
    except (TypeError, ValueError):
        out["version_code"] = 0
    path = app_file(out["file"])
    out["url"] = "/app/piston.apk" if path else ""
    if path:  # شماره نسخه همیشه همان است که داخل خود فایل نوشته شده
        out.update({k: v for k, v in _apk_facts(*_apk_key(path)).items() if k in APP_DEFAULTS and v})
    return out


def app_dir():
    """پوشه فایل APK کنار تنظیمات سایت (مال پلتفرم است، نه هیچ تعمیرگاهی)."""
    return Path(settings.SITE_CONFIG_FILE).parent / "app"


def app_file(name=None):
    """مسیر APK منتشرشده، یا None."""
    name = app_release()["file"] if name is None else name
    if not name or not re.fullmatch(r"piston-\d{1,9}\.apk", name):
        return None
    path = app_dir() / name
    return path if path.is_file() else None


def _apk_key(path):
    stat = path.stat()
    return str(path), stat.st_mtime_ns, stat.st_size


@lru_cache(maxsize=4)
def _apk_facts(path, mtime_ns, size):
    """نسخه و اثر انگشت فایل منتشرشده؛ با عوض شدن فایل دوباره حساب می‌شود."""
    from . import apk

    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
        found = apk.info(f) or {}
    return {"size": size, "sha256": digest.hexdigest(),
            "version_code": found.get("version_code", 0), "version_name": found.get("version_name", "")}


def app_checksum():
    """{size, sha256} فایل منتشرشده؛ اپ بعد از دانلود نسخه تازه با همین می‌سنجد که فایل سالم و کامل رسیده."""
    path = app_file()
    if path is None:
        return {}
    facts = _apk_facts(*_apk_key(path))
    return {"size": facts["size"], "sha256": facts["sha256"]}


def publish_app(upload, version_code, version_name, notes):
    """APK تازه را ذخیره می‌کند (فایل موقت + جابه‌جایی) و نسخه‌های قبلی را پاک می‌کند."""
    folder = app_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"piston-{int(version_code)}.apk"
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".upload-", suffix=".apk")
    with os.fdopen(fd, "wb") as f:
        for chunk in upload.chunks():
            f.write(chunk)
    os.replace(tmp, folder / name)
    save_app_release({"version_code": int(version_code), "version_name": version_name, "notes": notes, "file": name})
    for old in folder.glob("piston-*.apk"):
        if old.name != name:
            old.unlink(missing_ok=True)
    return name


OFFSITE_LABELS = {"server": "سرور شخصی", "telegram": "تلگرام"}
OFFSITE_LATE = 30 * 3600  # یک شب جا افتاده


def offsite():
    """وضعیت پشتیبان بیرون از سرور (deploy/offsite.py هر شب می‌نویسد؛ بدون رمز و توکن)، یا None اگر روشن نشده."""
    import datetime
    import time

    try:
        data = json.loads((Path(settings.SITE_CONFIG_FILE).parent / "offsite.json").read_text(encoding="utf-8"))
        targets = []
        for key, label in OFFSITE_LABELS.items():
            row = (data.get("targets") or {}).get(key)
            if row:
                at = int(row.get("ok") or 0)
                targets.append({"key": key, "label": label, "error": str(row.get("error") or ""), "late": time.time() - at > OFFSITE_LATE,
                                "at": datetime.datetime.fromtimestamp(at, tz=datetime.timezone.utc) if at else None,
                                "via_server": row.get("via") == "server"})
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if not targets:
        return None
    return {"targets": targets, "problem": str(data.get("problem") or ""), "late": any(t["late"] for t in targets)}


def app_offer(request):
    """معرفی اپ اندروید در سایت و داخل تعمیرگاه، یا None وقتی منتشر نشده یا صفحه داخل خود اپ باز است.

    get: صفحه‌ای که دانلود را شروع می‌کند و همان‌جا راه نصب را نشان می‌دهد. android: بازدیدکننده با گوشی اندروید آمده.
    """
    agent = request.META.get("HTTP_USER_AGENT", "")
    if "PistonApp" in agent:
        return None
    path = app_file()
    if path is None:
        return None
    site = f"{request.scheme}://{settings.TENANT_DOMAIN}" if settings.TENANT_DOMAIN else ""
    return {"url": f"{site}/app/", "get": f"{site}/app/?get=1", "version": app_release()["version_name"],
            "size_mb": round(path.stat().st_size / 1048576, 1), "android": "Android" in agent,
            "iphone": "iPhone" in agent or "iPad" in agent}


CRASH_KEEP = 300


def _crash_file():
    return app_dir() / "crashes.jsonl"


def add_crash(row):
    """یک گزارش خرابی اپ؛ فقط ۳۰۰ گزارش آخر نگه داشته می‌شود."""
    import hashlib
    import time

    trace = row.get("trace", "")
    # امضای خطا: خط اول + اولین خط کد خود اپ، تا خرابی‌های یکسان کنار هم شمرده شوند
    lines = [ln.strip() for ln in trace.splitlines() if ln.strip()]
    ours = next((ln for ln in lines if "ir.pistonlabs" in ln), "")
    row = {**row, "sig": hashlib.sha1(((lines[0] if lines else "") + ours).encode()).hexdigest()[:12],
           "received": int(time.time())}
    path = _crash_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    if path.stat().st_size > 2 * 1024 * 1024:
        keep = path.read_text(encoding="utf-8").splitlines()[-CRASH_KEEP:]
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".crash-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(keep) + "\n")
        os.replace(tmp, path)


def crashes():
    """گزارش‌ها، گروه‌شده بر اساس امضا: [{sig, count, last, versions, sample}] (تازه‌ترین اول)."""
    try:
        rows = [json.loads(ln) for ln in _crash_file().read_text(encoding="utf-8").splitlines()[-CRASH_KEEP:] if ln.strip()]
    except (OSError, ValueError):
        return []
    groups = {}
    for r in rows:
        g = groups.setdefault(r.get("sig", ""), {"sig": r.get("sig", ""), "count": 0, "versions": set(), "devices": set()})
        g["count"] += 1
        g["versions"].add(r.get("version", ""))
        g["devices"].add(r.get("device", ""))
        g["last"], g["sample"] = r.get("received", 0), r
    out = sorted(groups.values(), key=lambda g: g["last"], reverse=True)
    for g in out:
        g["versions"] = "، ".join(sorted(v for v in g["versions"] if v))
        g["devices"] = len(g["devices"])
        g["title"] = (g["sample"].get("trace", "").splitlines() or [""])[0][:160]
    return out


def clear_crashes():
    _crash_file().unlink(missing_ok=True)


def unpublish_app():
    for old in app_dir().glob("piston-*.apk"):
        old.unlink(missing_ok=True)
    current = app_release()
    save_app_release({**current, "file": ""})


def save_app_release(values):
    data = _load()
    data["app"] = {k: values.get(k, APP_DEFAULTS[k]) for k in APP_DEFAULTS}
    _write(data)


SEO_KEYS = ("google", "bing")


def seo():
    """کدهای تأیید مالکیت سایت در Google Search Console و Bing Webmaster (عمومی‌اند، رمز نیستند)."""
    saved = _load().get("seo") or {}
    return {k: str(saved.get(k, "") or "") for k in SEO_KEYS}


def clean_seo(data):
    """هم خود کد را می‌پذیرد، هم کل تگ <meta ...> را که گوگل می‌دهد. خروجی: (مقادیر، خطاها)."""
    out, errors = {}, {}
    for key in SEO_KEYS:
        raw = (data.get(key) or "").strip()
        found = re.search(r"""content\s*=\s*["']([^"']*)["']""", raw)
        value = (found.group(1) if found else raw).strip()
        if value and not re.fullmatch(r"[A-Za-z0-9_\-]{10,100}", value):
            errors[key] = "این کد درست نیست. فقط مقدار content یا کل تگ meta را بچسبانید."
        out[key] = value
    return out, errors


def save_seo(values):
    data = _load()
    data["seo"] = {k: values.get(k, "") for k in SEO_KEYS}
    _write(data)


def _write(data):
    path = Path(settings.SITE_CONFIG_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    # نوشتن در فایل موقت و جابه‌جایی؛ پردازش دیگری هیچ‌وقت فایل نیمه‌نوشته نمی‌بیند
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".site-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ---------- آدرس‌های قبلی تعمیرگاه‌ها ----------

def moved():
    """{آدرس قبلی: آدرس تازه} برای تعمیرگاه‌هایی که آدرسشان عوض شده (crm/address.py)."""
    saved = _load().get("moved")
    return {str(k): str(v) for k, v in saved.items()} if isinstance(saved, dict) else {}


def save_moved(mapping):
    data = _load()
    data["moved"] = dict(sorted(mapping.items()))
    _write(data)


# ---------- ثبت‌نام و اشتراک ----------

BILLING_DEFAULTS = {"trial_days": 7, "signup_open": True, "card_number": "", "card_owner": "", "bank_name": "",
                    "verify_phone": True}


def billing():
    """تنظیمات ثبت‌نام و تمدید: روزهای رایگان، باز بودن ثبت‌نام، کارت Piston Labs برای واریز تمدید."""
    saved = _load().get("billing") or {}
    out = dict(BILLING_DEFAULTS)
    out.update({k: saved[k] for k in BILLING_DEFAULTS if k in saved})
    try:
        out["trial_days"] = max(0, min(int(out["trial_days"]), 365))
    except (TypeError, ValueError):
        out["trial_days"] = BILLING_DEFAULTS["trial_days"]
    out["signup_open"] = bool(out["signup_open"])
    out["verify_phone"] = bool(out["verify_phone"])
    return out


def clean_billing(data):
    out, errors = {}, {}
    days = re.sub(r"\D", "", (data.get("trial_days") or "").translate(PERSIAN_DIGITS))
    out["trial_days"] = int(days) if days else 0
    if out["trial_days"] > 365:
        errors["trial_days"] = "دوره رایگان حداکثر ۳۶۵ روز."
    out["signup_open"] = data.get("signup_open") in ("1", "on", "true", True)
    out["verify_phone"] = data.get("verify_phone") in ("1", "on", "true", True)
    card = re.sub(r"\D", "", (data.get("card_number") or "").translate(PERSIAN_DIGITS))
    if card and len(card) != 16:
        errors["card_number"] = "شماره کارت ۱۶ رقم است."
    out["card_number"] = card
    out["card_owner"] = (data.get("card_owner") or "").strip()[:60]
    out["bank_name"] = (data.get("bank_name") or "").strip()[:40]
    return out, errors


def save_billing(values):
    data = _load()
    data["billing"] = {k: values.get(k, BILLING_DEFAULTS[k]) for k in BILLING_DEFAULTS}
    _write(data)


# ---------- پنل پیامک (فراپیامک) برای همه تعمیرگاه‌ها ----------

SMS_DEFAULTS = {"enabled": False, "username": "", "password": "", "sender": "", "bodies": {}}


def sms():
    """تنظیمات پنل پیامک پیستون. رمز فقط روی سرور است و در پنل نشان داده نمی‌شود."""
    saved = _load().get("sms") or {}
    out = dict(SMS_DEFAULTS)
    out.update({k: saved[k] for k in SMS_DEFAULTS if k in saved})
    out["bodies"] = {k: str(v) for k, v in (out.get("bodies") or {}).items() if str(v).isdigit()}
    out["enabled"] = bool(out["enabled"])
    return out


def clean_sms(data, kinds, current=None):
    """فرم پنل → تنظیمات. رمز خالی یعنی همان رمز قبلی بماند."""
    current = current or sms()
    out, errors = {}, {}
    out["enabled"] = data.get("enabled") in ("1", "on", "true", True)
    out["username"] = (data.get("username") or "").strip()[:60]
    password = (data.get("password") or "").strip()
    out["password"] = password[:100] if password else current.get("password", "")
    sender = re.sub(r"\D", "", (data.get("sender") or "").translate(PERSIAN_DIGITS))
    if sender and not 4 <= len(sender) <= 20:
        errors["sender"] = "شماره خط درست نیست."
    out["sender"] = sender
    bodies = {}
    for kind in kinds:
        value = re.sub(r"\D", "", (data.get(f"body_{kind}") or "").translate(PERSIAN_DIGITS))
        if value:
            bodies[kind] = value[:12]
    out["bodies"] = bodies
    if out["enabled"] and not (out["username"] and out["password"]):
        errors["username"] = "برای روشن کردن، نام کاربری و رمز پنل پیامک لازم است."
    if out["enabled"] and not (out["sender"] or bodies):
        errors["sender"] = "شماره خط یا دست‌کم یک کد الگو لازم است."
    return out, errors


def save_sms(values):
    data = _load()
    data["sms"] = {k: values.get(k, SMS_DEFAULTS[k]) for k in SMS_DEFAULTS}
    _write(data)


# ---------- درگاه پرداخت آنلاین (زرین‌پال یا زیبال) ----------

GATEWAY_DEFAULTS = {"enabled": False, "provider": "zarinpal", "merchant": "", "sandbox": False}
GATEWAY_PROVIDERS = ("zarinpal", "zibal")


def gateway():
    """تنظیم درگاه. مرچنت فقط روی سرور (site.json) است؛ در گیت نیست."""
    saved = _load().get("gateway") or {}
    out = dict(GATEWAY_DEFAULTS)
    out.update({k: saved[k] for k in GATEWAY_DEFAULTS if k in saved})
    if out["provider"] not in GATEWAY_PROVIDERS:
        out["provider"] = GATEWAY_DEFAULTS["provider"]
    out["enabled"], out["sandbox"] = bool(out["enabled"]), bool(out["sandbox"])
    out["merchant"] = str(out["merchant"] or "")
    return out


def clean_gateway(data, current=None):
    """فرم پنل → تنظیم درگاه. مرچنت خالی یعنی همان قبلی بماند."""
    current = current or gateway()
    out, errors = {}, {}
    out["enabled"] = data.get("enabled") in ("1", "on", "true", True)
    out["sandbox"] = data.get("sandbox") in ("1", "on", "true", True)
    provider = data.get("provider")
    out["provider"] = provider if provider in GATEWAY_PROVIDERS else GATEWAY_DEFAULTS["provider"]
    merchant = (data.get("merchant") or "").strip().translate(PERSIAN_DIGITS)
    if not merchant and out["provider"] == current.get("provider"):
        merchant = current.get("merchant", "")
    if out["provider"] == "zarinpal" and merchant and not re.fullmatch(r"[0-9A-Za-z-]{36}", merchant):
        errors["merchant"] = "مرچنت زرین‌پال ۳۶ حرف است (مثل xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx)."
    elif out["provider"] == "zibal" and merchant and not re.fullmatch(r"[0-9A-Za-z_-]{3,40}", merchant):
        errors["merchant"] = "کد مرچنت زیبال درست نیست."
    out["merchant"] = merchant
    if out["enabled"] and not merchant and not (out["provider"] == "zibal" and out["sandbox"]):
        errors["merchant"] = "برای روشن کردن درگاه، کد مرچنت لازم است."
    return out, errors


def save_gateway(values):
    data = _load()
    data["gateway"] = {k: values.get(k, GATEWAY_DEFAULTS[k]) for k in GATEWAY_DEFAULTS}
    _write(data)


# ---------- قیمت پیامک برای تعمیرگاه‌ها (شارژ دلخواه کیف پول) ----------

SMS_PRICE_DEFAULTS = {"base": 0, "markup": 50}
TOPUP_MIN, TOPUP_MAX = 20_000, 20_000_000  # تومان، هر بار شارژ
TOPUP_CHIPS = (50_000, 100_000, 200_000, 500_000)


def sms_price():
    """نرخ پایه هر پیامک (تومان، همان نرخ فراپیامک) + درصد سود پیستون → قیمت هر پیامک برای تعمیرگاه (unit)."""
    import math

    saved = _load().get("sms_price") or {}
    try:
        base = max(0.0, float(saved.get("base", 0) or 0))
        markup = max(0, min(int(saved.get("markup", SMS_PRICE_DEFAULTS["markup"])), 500))
    except (TypeError, ValueError):
        base, markup = 0.0, SMS_PRICE_DEFAULTS["markup"]
    unit = math.ceil(round(base * (100 + markup) / 100, 6)) if base > 0 else 0
    return {"base": base, "markup": markup, "unit": unit}


def clean_sms_price(data):
    errors = {}
    raw = (data.get("base") or "").strip().translate(PERSIAN_DIGITS).replace("٫", ".").replace("/", ".").replace(",", "")
    try:
        base = float(raw) if raw else 0.0
    except ValueError:
        base, errors["base"] = 0.0, "نرخ هر پیامک را با عدد بنویسید، مثل ۱۲۰ یا ۱۲۰٫۵."
    if not 0 <= base <= 10000:
        errors["base"] = "نرخ هر پیامک باید بین ۰ و ۱۰٬۰۰۰ تومان باشد."
    markup_raw = re.sub(r"\D", "", (data.get("markup") or "").translate(PERSIAN_DIGITS))
    markup = int(markup_raw) if markup_raw else SMS_PRICE_DEFAULTS["markup"]
    if markup > 500:
        errors["markup"] = "درصد سود حداکثر ۵۰۰ است."
    return {"base": round(base, 2), "markup": markup}, errors


def save_sms_price(values):
    data = _load()
    data["sms_price"] = {"base": values.get("base", 0), "markup": values.get("markup", SMS_PRICE_DEFAULTS["markup"])}
    _write(data)
