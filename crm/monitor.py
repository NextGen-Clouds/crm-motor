"""مانیتورینگ پنل پیستون: سرور چقدر جا دارد، برنامه چقدر تند است و هر تعمیرگاه چقدر مصرف می‌کند.

- RequestMeter: زمان و خطای هر درخواست را در حافظه جمع می‌زند و هر نیم دقیقه یک بار یک‌جا می‌نویسد (بار ندارد).
- sample(): هر شب حجم دیتابیس و عکس‌های هر تعمیرگاه و دیسک را ثبت می‌کند (manage.py monitor_sample).
- report(): همه را به زبان ساده و با رنگ برمی‌گرداند.

داده‌ها در metrics.sqlite3 کنار دیتابیس پلتفرم می‌مانند، جدا از دیتابیس‌های اصلی؛ پاک شدنش هیچ اطلاعاتی از تعمیرگاه‌ها را
از بین نمی‌برد. نام مشتری، شماره، آدرس کامل صفحه یا متن خطا ثبت نمی‌شود؛ فقط نام صفحه و نوع خطا.
"""
import contextlib
import datetime
import os
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from . import tenancy

MAIN, SITE = "_main", "@site"  # تعمیرگاه اصلی؛ سایت معرفی و پنل
BUCKETS = (100, 300, 1000, 3000)  # میلی‌ثانیه
SLOTS = int(os.environ.get("WEB_THREADS", "8"))  # هر پردازه هم‌زمان چند درخواست (deploy/motor-crm.service)
FLUSH_EVERY = 30
KEEP_HOURS, KEEP_DAYS, KEEP_ERRORS = 35 * 24, 400, 300
SCHEMA = """
CREATE TABLE IF NOT EXISTS hits (hour INTEGER, shop TEXT, n INTEGER, ms INTEGER, errors INTEGER, b0 INTEGER, b1 INTEGER,
    b2 INTEGER, b3 INTEGER, b4 INTEGER, peak INTEGER, PRIMARY KEY (hour, shop)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS errors (at INTEGER, shop TEXT, view TEXT, kind TEXT);
CREATE TABLE IF NOT EXISTS sizes (day TEXT, shop TEXT, db INTEGER, media INTEGER, files INTEGER, PRIMARY KEY (day, shop)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS disks (day TEXT PRIMARY KEY, total INTEGER, used INTEGER, backups INTEGER, at INTEGER);
"""


def _path():
    return Path(settings.PLATFORM_DB).with_name("metrics.sqlite3")


@contextlib.contextmanager
def _open(timeout=2):
    db = sqlite3.connect(_path(), timeout=timeout)
    try:
        db.executescript(SCHEMA)
        with db:
            yield db
    finally:
        db.close()


# ---------- شمردن درخواست‌ها ----------

class Meter:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.rows, self.errors, self.busy, self.peak, self.flushed = {}, [], 0, 0, time.monotonic()

    def enter(self):
        with self.lock:
            self.busy += 1
            self.peak = max(self.peak, self.busy)

    def leave(self, shop, ms, error=None):
        now = int(time.time())
        with self.lock:
            row = self.rows.setdefault((now // 3600, shop), [0, 0, 0, 0, 0, 0, 0, 0, 0])
            row[0] += 1
            row[1] += int(ms)
            row[2] += bool(error)
            row[3 + sum(ms > b for b in BUCKETS)] += 1
            row[8] = max(row[8], self.peak)
            if error and len(self.errors) < 50:
                self.errors.append((now, shop, *error))
            self.busy -= 1
            self.peak = self.busy
            due = time.monotonic() - self.flushed > FLUSH_EVERY
        if due:
            self.flush()

    def flush(self):
        """جمع‌شده‌ها را می‌نویسد. هر خطایی این‌جا بی‌صداست؛ مانیتورینگ هیچ‌وقت نباید برنامه را از کار بیندازد."""
        with self.lock:
            rows, errors, self.rows, self.errors, self.flushed = self.rows, self.errors, {}, [], time.monotonic()
        if not rows or not _path().parent.is_dir():
            return
        try:
            with _open() as db:
                db.executemany(
                    "INSERT INTO hits VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT (hour, shop) DO UPDATE SET n = n + excluded.n, "
                    "ms = ms + excluded.ms, errors = errors + excluded.errors, b0 = b0 + excluded.b0, b1 = b1 + excluded.b1, "
                    "b2 = b2 + excluded.b2, b3 = b3 + excluded.b3, b4 = b4 + excluded.b4, peak = max(peak, excluded.peak)",
                    [(*key, *row) for key, row in rows.items()])
                db.executemany("INSERT INTO errors VALUES (?,?,?,?)", errors)
        except sqlite3.Error:
            pass


meter = Meter()


class RequestMeter:
    """بعد از WhiteNoise می‌آید تا فایل‌های ظاهری شمرده نشوند."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started, status = time.perf_counter(), 500
        meter.enter()
        try:
            response = self.get_response(request)
            status = response.status_code
            return response
        finally:
            error = None
            if status >= 500:
                match = getattr(request, "resolver_match", None)
                error = ((match.view_name if match else "") or "—", getattr(request, "_failure", "") or f"HTTP {status}")
            meter.leave(self._shop(request), (time.perf_counter() - started) * 1000, error)

    def process_exception(self, request, exception):
        request._failure = type(exception).__name__  # فقط نوع خطا؛ متنش ممکن است اطلاعات مشتری داشته باشد

    @staticmethod
    def _shop(request):
        if getattr(request, "tenant", None):
            return request.tenant
        host = request.META.get("HTTP_HOST", "").split(":")[0].lower()
        if host in settings.SITE_HOSTS or (settings.TENANT_DOMAIN and host != tenancy.main_host()):
            return SITE
        return MAIN


# ---------- حجم‌ها ----------

def _size(path):
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _walk(folder, seen):
    """(حجم، تعداد) فایل‌های یک پوشه؛ فایلی که چند پیوند دارد فقط یک بار جا می‌گیرد و یک بار شمرده می‌شود."""
    size = files = 0
    for base, _dirs, names in os.walk(folder):
        for name in names:
            with contextlib.suppress(OSError):
                stat = os.lstat(os.path.join(base, name))
                key = (stat.st_dev, stat.st_ino)
                if stat.st_nlink > 1:
                    if key in seen:
                        continue
                    seen.add(key)
                size += stat.st_size
                files += 1
    return size, files


def _shops():
    """(کلید، دیتابیس، پوشه عکس) همه تعمیرگاه‌ها"""
    yield MAIN, Path(settings.DATABASES["default"]["NAME"]), Path(settings.MEDIA_ROOT)
    for slug in tenancy.all_slugs():
        yield slug, tenancy.db_path(slug), tenancy.media_root(slug)


def sample():
    """اندازه‌گیری امروز (دوباره اجرا شود، همان روز تازه می‌شود) و پاک کردن داده‌های خیلی قدیمی."""
    day, now, seen = timezone.localdate().isoformat(), int(time.time()), set()
    rows = []
    for key, db, media in _shops():
        size, files = _walk(media, seen)
        rows.append((day, key, _size(db) + _size(db.with_name(db.name + "-wal")), size, files))
    disk = shutil.disk_usage(_path().parent)
    backups, _files = _walk(_path().parent.parent.parent / "backups", seen)
    with _open(timeout=10) as db:
        db.executemany("INSERT OR REPLACE INTO sizes VALUES (?,?,?,?,?)", rows)
        db.execute("INSERT OR REPLACE INTO disks VALUES (?,?,?,?,?)", (day, disk.total, disk.used, backups, now))
        db.execute("DELETE FROM hits WHERE hour < ?", (now // 3600 - KEEP_HOURS,))
        old = (timezone.localdate() - datetime.timedelta(days=KEEP_DAYS)).isoformat()
        db.execute("DELETE FROM sizes WHERE day < ?", (old,))
        db.execute("DELETE FROM disks WHERE day < ?", (old,))
        db.execute("DELETE FROM errors WHERE rowid <= (SELECT max(rowid) FROM errors) - ?", (KEEP_ERRORS,))
    return len(rows)


# ---------- خواندن ----------

def memory():
    """(کل، آزاد) به بایت؛ یا None جایی که ‎/proc‎ نیست."""
    try:
        rows = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        return tuple(int(rows[k].split()[0]) * 1024 for k in ("MemTotal", "MemAvailable"))
    except (OSError, KeyError, ValueError):
        return None


def _tone(value, amber, red):
    return "rose" if value >= red else "amber" if value >= amber else "green"


def _gb(size):
    return round(size / 1024 ** 3, 1)


def _mb(size):
    return round(size / 1024 ** 2, 1)


def growth_per_day(disks):
    """رشد روزانه دیسک از نمونه‌های ۳۰ روز آخر، یا None وقتی کمتر از یک هفته داده داریم."""
    if len(disks) < 2:
        return None
    first, last = disks[0], disks[-1]
    days = (datetime.date.fromisoformat(last["day"]) - datetime.date.fromisoformat(first["day"])).days
    return (last["used"] - first["used"]) / days if days >= 7 else None


def gauges(db, disks):
    """درجه‌های اصلی سرور. هر کدام: درصد، رنگ، توضیح ساده و کاری که باید کرد."""
    now, out = int(time.time()), []
    disk = shutil.disk_usage(_path().parent)
    used, grow = 100 * disk.used / disk.total, growth_per_day(disks)
    text, left = f"{_gb(disk.used)} از {_gb(disk.total)} گیگابایت", None
    if grow and grow > 0:
        left = max(0, int((disk.total * 0.9 - disk.used) / grow))
        text += f" · با این سرعت تا {left} روز دیگر پر می‌شود" if left < 730 else " · تا دو سال دیگر جا دارد"
    tone = _tone(used, 75, 88)
    if left is not None and left < 45:
        tone = "rose" if left < 14 else "amber" if tone == "green" else tone
    out.append({"key": "disk", "icon": "box", "label": "دیسک", "percent": round(used), "tone": tone, "text": text,
                "advice": "" if tone == "green" else "از شرکت سرور بخواهید دیسک را بزرگ‌تر کند."})
    ram = memory()
    if ram:
        total, free = ram
        percent = 100 * (1 - free / total)
        tone = _tone(percent, 80, 92)
        out.append({"key": "ram", "icon": "layers", "label": "حافظه (RAM)", "percent": round(percent), "tone": tone,
                    "text": f"{_gb(total - free)} از {_gb(total)} گیگابایت",
                    "advice": "" if tone == "green" else "RAM سرور را بیشتر کنید؛ اگر پر شود برنامه بسته می‌شود."})
    with contextlib.suppress(OSError):
        cores = os.cpu_count() or 1
        load = os.getloadavg()[2] / cores * 100  # میانگین ۱۵ دقیقه
        tone = _tone(load, 70, 100)
        out.append({"key": "cpu", "icon": "zap", "label": "پردازنده", "percent": round(min(load, 100)), "tone": tone,
                    "text": f"میانگین ۱۵ دقیقه اخیر، روی {cores} هسته",
                    "advice": "" if tone == "green" else "اگر چند ساعت همین‌طور ماند، هسته پردازنده را بیشتر کنید."})
    row = db.execute("SELECT sum(n), sum(b0 + b1 + b2), sum(errors), max(peak) FROM hits WHERE hour >= ?", (now // 3600 - 24,)).fetchone()
    count, fast, errors, peak = (x or 0 for x in row)
    busy = 100 * peak / SLOTS
    out.append({"key": "busy", "icon": "users", "label": "شلوغ‌ترین لحظه امروز", "percent": round(min(busy, 100)), "tone": _tone(busy, 75, 100),
                "text": f"{peak} درخواست هم‌زمان از {SLOTS} جای هر پردازه",
                "advice": "" if busy < 75 else "اگر هر روز تکرار شد، بگویید ظرفیت هم‌زمان را بیشتر کنیم."})
    slow = 100 - 100 * fast / count if count else 0
    tone = _tone(slow, 5, 15) if count >= 50 else "green"
    out.append({"key": "speed", "icon": "clock", "label": "صفحه‌های کند", "percent": round(slow), "tone": tone,
                "text": f"از {count} صفحه در ۲۴ ساعت، {count - fast} تا بیشتر از ۱ ثانیه" if count else "هنوز داده‌ای نیست",
                "advice": "" if tone == "green" else "ببینید کدام تعمیرگاه یا کدام ساعت است؛ ممکن است پنل پیامک کند باشد."})
    percent = 100 * errors / count if count else 0
    tone = "green" if not errors else "rose" if errors >= 20 or (count >= 50 and percent >= 2) else "amber"
    out.append({"key": "errors", "icon": "alert", "label": "خطای برنامه", "percent": round(min(percent, 100)), "tone": tone,
                "text": f"{errors} خطا در ۲۴ ساعت" if errors else "در ۲۴ ساعت اخیر خطایی نبود",
                "advice": "" if tone == "green" else "فهرست خطاها پایین همین صفحه است؛ برای برنامه‌نویس بفرستید."})
    return out


def room(db, disks, shops):
    """با مصرف فعلی، سرور برای چند تعمیرگاه فعال دیگر جا دارد؟ (تخمین؛ بعد از یک هفته داده)"""
    grow, now = growth_per_day(disks), int(time.time())
    active = sum(1 for s in shops if s["week"] >= 50 and s["key"] not in (SITE, tenancy.DEMO))
    if grow is None or not active:
        return None
    disk = shutil.disk_usage(_path().parent)
    limits = {}
    if grow > 0:
        year = grow / active * 365
        limits["دیسک"] = max(0, int((disk.total * 0.85 - disk.used - grow * 365) / year))
    busiest = db.execute("SELECT max(total) FROM (SELECT sum(ms) AS total FROM hits WHERE hour >= ? GROUP BY hour)", (now // 3600 - 7 * 24,)).fetchone()[0]
    if busiest:
        share = busiest / (3600 * 1000 * (os.cpu_count() or 1) * 0.6)  # تا ۶۰٪ پردازنده در شلوغ‌ترین ساعت
        limits["پردازنده"] = max(0, int(active / share - active))
    if not limits:
        return None
    reason = min(limits, key=limits.get)
    return {"more": min(limits[reason], 9999), "active": active, "reason": reason}


def report():
    meter.flush()
    day = timezone.localdate()
    with _open() as db:
        db.row_factory = sqlite3.Row
        month = (day - datetime.timedelta(days=30)).isoformat()
        disks = [dict(r) for r in db.execute("SELECT * FROM disks WHERE day >= ? ORDER BY day", (month,))]
        last = disks[-1]["day"] if disks else ""
        first = db.execute("SELECT min(day) FROM sizes WHERE day >= ?", (month,)).fetchone()[0]
        before = {r["shop"]: r["db"] + r["media"] for r in db.execute("SELECT * FROM sizes WHERE day = ?", (first,))}
        now = int(time.time()) // 3600
        use = {r["shop"]: r for r in db.execute(
            "SELECT shop, sum(n) AS n, sum(ms) AS ms, sum(errors) AS errors, sum(CASE WHEN hour >= ? THEN n ELSE 0 END) AS today "
            "FROM hits WHERE hour >= ? GROUP BY shop", (now - 24, now - 7 * 24))}
        shops = []
        for r in db.execute("SELECT * FROM sizes WHERE day = ?", (last,)):
            hit, size = use.get(r["shop"]), r["db"] + r["media"]
            shops.append({
                "key": r["shop"], "db_mb": _mb(r["db"]), "media_mb": _mb(r["media"]), "files": r["files"], "size": size, "size_mb": _mb(size),
                "grown_mb": _mb(size - before[r["shop"]]) if first != last and r["shop"] in before else None,
                "today": hit["today"] if hit else 0, "week": hit["n"] if hit else 0, "errors": hit["errors"] if hit else 0,
                "avg_ms": round(hit["ms"] / hit["n"]) if hit else None,
                "heavy": r["db"] > 500 * 1024 ** 2,  # SQLite بیشتر از این هم می‌کشد؛ فقط نشانه برای نگاه کردن
            })
        shops.sort(key=lambda s: -s["size"])
        biggest = max((s["size"] for s in shops), default=0) or 1
        for s in shops:
            s["share"] = round(100 * s["size"] / biggest)
        errors = [{"at": datetime.datetime.fromtimestamp(r["at"], tz=datetime.timezone.utc), "shop": r["shop"], "view": r["view"],
                   "kind": r["kind"], "count": r["n"]}
                  for r in db.execute("SELECT max(at) AS at, shop, view, kind, count(*) AS n FROM errors WHERE at >= ? "
                                      "GROUP BY shop, view, kind ORDER BY max(at) DESC LIMIT 20", (int(time.time()) - 7 * 86400,))]
        hours = {r[0]: (r[1], r[2]) for r in db.execute("SELECT hour, sum(n), sum(errors) FROM hits WHERE hour > ? GROUP BY hour", (now - 24,))}
        top = max((n for n, _e in hours.values()), default=0) or 1
        chart = [{"n": hours.get(h, (0, 0))[0], "errors": hours.get(h, (0, 0))[1], "height": round(100 * hours.get(h, (0, 0))[0] / top),
                  "label": timezone.localtime(datetime.datetime.fromtimestamp(h * 3600, tz=datetime.timezone.utc)).hour}
                 for h in range(now - 23, now + 1)]
        return {
            "gauges": gauges(db, disks), "room": room(db, disks, shops), "shops": shops, "errors": errors, "chart": chart,
            "requests": sum(n for n, _e in hours.values()), "days": len(disks),
            "sampled": datetime.datetime.fromtimestamp(disks[-1]["at"], tz=datetime.timezone.utc) if disks else None,
            "parts": {"db": sum(s["db_mb"] for s in shops), "media": sum(s["media_mb"] for s in shops),
                      "backups": _mb(disks[-1]["backups"]) if disks else 0},
        }


def alerts():
    """برای «کارهای امروز» خانه پنل: فقط درجه‌هایی که رنگی شده‌اند."""
    try:
        with _open() as db:
            db.row_factory = sqlite3.Row
            month = (timezone.localdate() - datetime.timedelta(days=30)).isoformat()
            disks = [dict(r) for r in db.execute("SELECT * FROM disks WHERE day >= ? ORDER BY day", (month,))]
            return [g for g in gauges(db, disks) if g["tone"] == "rose" or (g["tone"] == "amber" and g["key"] in ("disk", "ram", "errors"))]
    except (sqlite3.Error, OSError):
        return []
