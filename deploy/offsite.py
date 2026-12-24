#!/usr/bin/env python3
"""پشتیبان شبانه بیرون از سرور: سرور شخصی (SFTP) و تلگرام. فقط کتابخانه استاندارد پایتون (۳.۱۰ به بالا).

    sudo bash /srv/motor-crm/app/deploy/offsite-setup.sh        راه‌اندازی (یک بار)
    sudo python3 /usr/local/lib/piston/offsite.py run           همین حالا بفرست (cron هر شب همین را اجرا می‌کند)
    sudo python3 /usr/local/lib/piston/offsite.py show-key      دیدن دوباره رمز پشتیبان
    python3 offsite.py restore <پوشه فایل‌ها> <پوشه خروجی>       بازیابی (هر لینوکس یا مک با python3 و openssl)

- هر فایل قبل از خروج از سرور با openssl (AES-256) قفل می‌شود؛ تلگرام و سرور شخصی فقط فایل قفل‌شده را می‌بینند.
- دیتابیس همه تعمیرگاه‌ها هر شب کامل می‌رود. عکس‌ها و یادداشت‌های صوتی عوض نمی‌شوند، پس هر کدام فقط یک بار می‌رود.
- هر مقصد حساب جدا دارد: اگر یکی قطع بود، دیگری کارش را می‌کند و عقب‌مانده‌ها دفعه بعد می‌رود.
- تنظیمات و کلیدها فقط در /etc/piston (خواندنی برای root) می‌مانند؛ نه در گیت و نه در دسترس برنامه وب.
"""
import contextlib
import getpass
import gzip
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path("/srv/motor-crm")
ETC = Path("/etc/piston")
CONFIG = ETC / "offsite.json"
KEY = ETC / "offsite.key"
SSH_KEY = ETC / "offsite_ssh"
KNOWN_HOSTS = ETC / "offsite_known_hosts"
STATE = ETC / "offsite-state.json"
WATCH = ETC / "offsite-watch.json"
WATCH_NAMES = {"web": "برنامه دوباره جواب می‌دهد", "disk": "دیسک جا باز کرد", "ram": "حافظه آزاد شد"}
STATUS = ROOT / "data/platform/offsite.json"  # پنل پیستون فقط همین را می‌خواند (بدون هیچ رمزی)
CRON = Path("/etc/cron.d/piston-offsite")
INSTALLED = Path("/usr/local/lib/piston/offsite.py")
LOCK = Path("/run/piston-offsite.lock")
WORK = "/var/tmp"  # جای موقت فایل‌ها؛ ‎/tmp‎ روی بعضی سرورها حافظه است و کوچک

TELEGRAM = "api.telegram.org"
PART = 45 * 1024 * 1024  # ربات تلگرام تا ۵۰ مگابایت می‌فرستد
MEDIA_BATCH = 40 * 1024 * 1024
KEEP_REMOTE = 30  # چند شب دیتابیس روی سرور شخصی بماند
STALE_HOURS = 26
REMOTE_USER = "piston-backup"
REMOTE_DIR = "piston"
CIPHER = ["enc", "-aes-256-cbc", "-pbkdf2", "-iter", "300000", "-md", "sha256"]
NAME = re.compile(r"piston-(db|media)-(\d{8}-\d{6,12})(?:-(\d{3}))?\.tar\.enc(?:\.part(\d{2}))?")


class Problem(Exception):
    """خطایی که متنش به فارسی و بدون رمز است و می‌شود نشانش داد."""


# ---------------------------------------------------------------- ساختن و قفل کردن فایل

def latest_snapshot(root):
    """آخرین پشتیبان کاملی که deploy/snapshot.py ساعت ۳ ساخته است."""
    sets = sorted(p for p in (root / "backups/daily").glob("[0-9]*") if p.is_dir())
    if not sets:
        raise Problem("هنوز هیچ پشتیبان شبانه‌ای روی سرور ساخته نشده است.")
    return sets[-1]


def short_stamp(snapshot):
    return "-".join(snapshot.name.split("-")[:2])


def encrypt(source, target, key):
    subprocess.run(["openssl", *CIPHER, "-salt", "-pass", f"file:{key}", "-in", str(source), "-out", str(target)],
                   check=True, stderr=subprocess.PIPE)


def decrypt(source, target, key):
    done = subprocess.run(["openssl", *CIPHER, "-d", "-pass", f"file:{key}", "-in", str(source), "-out", str(target)],
                          stderr=subprocess.PIPE)
    if done.returncode:
        raise Problem("فایل باز نشد: رمز پشتیبان اشتباه است یا فایل ناقص است.")


def build_database(root, snapshot, folder, key):
    """همه دیتابیس‌ها + تنظیمات سرور (‎.env‎ و نشانی‌ها) در یک فایل قفل‌شده."""
    plain = folder / "db.tar"
    with tarfile.open(plain, "w") as tar:
        tar.add(snapshot, arcname="data")
        for source, name in ((root / "app/.env", "config/env"), (root / "data/install.conf", "config/install.conf")):
            if source.is_file():
                tar.add(source, arcname=name)
    target = folder / f"piston-db-{short_stamp(snapshot)}.tar.enc"
    encrypt(plain, target, key)
    plain.unlink()
    return target


def media_files(root, now=None):
    """{مسیر نسبی: [اندازه، زمان]} عکس‌ها و صداها؛ دمو و فایلی که همین لحظه در حال نوشته شدن است نه."""
    now = now or time.time()
    found = {}
    for top in ("media", "tenant-media"):
        base = root / "data" / top
        for folder, _, names in os.walk(base):
            for name in names:
                path = Path(folder) / name
                relative = path.relative_to(root / "data").as_posix()
                if relative.startswith("tenant-media/demo/") or path.is_symlink():
                    continue
                with contextlib.suppress(FileNotFoundError):  # همین لحظه حذف شد
                    stat = path.stat()
                    if now - stat.st_mtime > 60:
                        found[relative] = [stat.st_size, int(stat.st_mtime)]
    return found


def batches(files, limit=MEDIA_BATCH):
    """دسته‌هایی که هر کدام در یک پیام تلگرام جا می‌شود."""
    group, size = [], 0
    for name in sorted(files, key=lambda n: (files[n][1], n)):
        if group and size + files[name][0] > limit:
            yield group
            group, size = [], 0
        group.append(name)
        size += files[name][0]
    if group:
        yield group


def build_media(root, names, target, key):
    plain = target.with_suffix(".plain")
    with tarfile.open(plain, "w") as tar:
        for name in names:
            with contextlib.suppress(FileNotFoundError):
                tar.add(root / "data" / name, arcname=f"data/{name}", recursive=False)
    encrypt(plain, target, key)
    plain.unlink()


# ---------------------------------------------------------------- سرور شخصی (SFTP)

class Server:
    label = "سرور شخصی"

    def __init__(self, cfg):
        self.cfg = cfg

    def options(self, port_flag):
        return ["-i", str(SSH_KEY), port_flag, str(self.cfg["port"]), "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
                "-o", f"UserKnownHostsFile={KNOWN_HOSTS}", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=20",
                "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]

    @property
    def target(self):
        return f"{self.cfg['user']}@{self.cfg['host']}"

    def sftp(self, *commands, timeout=3600):
        try:
            done = subprocess.run(["sftp", *self.options("-P"), "-b", "-", self.target], input="\n".join(commands) + "\n",
                                  text=True, capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise Problem("سرور شخصی جواب نداد (وقت تمام شد).") from exc
        if done.returncode:
            raise Problem(self.explain(done.stderr))
        return done.stdout

    @staticmethod
    def explain(text):
        low = text.lower()
        for needle, message in (
            ("permission denied (", "سرور شخصی کلید را قبول نکرد. دستور آماده‌سازی را روی همان سرور دوباره بزنید."),
            ("host key verification", "شناسه سرور شخصی عوض شده است. اگر خودتان سرور را عوض کرده‌اید، راه‌اندازی را دوباره بزنید."),
            ("identification has changed", "شناسه سرور شخصی عوض شده است. اگر خودتان سرور را عوض کرده‌اید، راه‌اندازی را دوباره بزنید."),
            ("connection refused", "سرور شخصی روی این پورت جواب نمی‌دهد. پورت SSH را بررسی کنید."),
            ("timed out", "به سرور شخصی وصل نشد. آدرس، پورت و دیوار آتش را بررسی کنید."),
            ("no route to host", "به سرور شخصی وصل نشد. آدرس را بررسی کنید."),
            ("could not resolve", "آدرس سرور شخصی پیدا نشد."),
            ("no space", "فضای سرور شخصی پر است."),
            ("quota", "فضای سرور شخصی پر است."),
        ):
            if needle in low:
                return message
        last = next((line for line in reversed(text.strip().splitlines()) if line.strip()), "دلیل نامشخص")
        return f"سرور شخصی خطا داد: {last.strip()[:160]}"

    def prepare(self):
        self.sftp(f"-mkdir {REMOTE_DIR}", f"-mkdir {REMOTE_DIR}/db", f"-mkdir {REMOTE_DIR}/media", f"ls {REMOTE_DIR}", timeout=90)

    def send(self, path, caption=""):
        folder = f"{REMOTE_DIR}/{'db' if '-db-' in path.name else 'media'}"
        # اول با نام موقت؛ فایل نیمه‌کاره هیچ‌وقت جای پشتیبان کامل را نمی‌گیرد
        self.sftp(f'put "{path}" {folder}/{path.name}.uploading', f"-rm {folder}/{path.name}",
                  f"rename {folder}/{path.name}.uploading {folder}/{path.name}")
        listing = self.sftp(f"ls -ln {folder}/{path.name}", timeout=90).split()
        if str(path.stat().st_size) not in listing:
            raise Problem("فایل روی سرور شخصی کامل ننشست؛ دفعه بعد دوباره فرستاده می‌شود.")

    def rotate(self):
        names = sorted(n for n in (Path(line.strip()).name for line in
                                   self.sftp(f"ls -1 {REMOTE_DIR}/db", timeout=90).splitlines())
                       if NAME.fullmatch(n))
        old = names[:-KEEP_REMOTE]
        if old:
            self.sftp(*[f"-rm {REMOTE_DIR}/db/{n}" for n in old], timeout=300)

    def fetch(self, name, target):
        folder = "db" if "-db-" in name else "media"
        self.sftp(f'get {REMOTE_DIR}/{folder}/{name} "{target}"')

    @contextlib.contextmanager
    def tunnel(self, host=TELEGRAM):
        """راه تلگرام از روی سرور شخصی، وقتی خود این سرور به تلگرام نمی‌رسد. رمزنگاری TLS سر تا سر می‌ماند."""
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        proc = subprocess.Popen(["ssh", *self.options("-p"), "-N", "-o", "ExitOnForwardFailure=yes",
                                 "-L", f"127.0.0.1:{port}:{host}:443", self.target],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise Problem(self.explain(proc.stderr.read()))
                with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), 1):
                    break
                time.sleep(0.25)
            else:
                raise Problem("راه تلگرام از روی سرور شخصی باز نشد.")
            yield port
        finally:
            proc.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(5)


# ---------------------------------------------------------------- تلگرام

class _Connection(http.client.HTTPSConnection):
    """اتصال به تلگرام؛ via یعنی از راه تونل روی همین دستگاه، ولی گواهی همان گواهی تلگرام بررسی می‌شود."""

    def __init__(self, via=None, timeout=60):
        super().__init__(TELEGRAM, 443, timeout=timeout, context=ssl.create_default_context())
        self.via = via

    def connect(self):
        address = ("127.0.0.1", self.via) if self.via else (TELEGRAM, 443)
        self.sock = self._context.wrap_socket(socket.create_connection(address, self.timeout), server_hostname=TELEGRAM)


class Telegram:
    label = "تلگرام"

    def __init__(self, cfg, server=None):
        self.cfg, self.server, self.via = cfg, server, None

    @contextlib.contextmanager
    def reach(self):
        """مستقیم، وگرنه از روی سرور شخصی."""
        if self._alive(None):
            self.via = None
            yield self
            return
        if self.server is None:
            raise Problem("این سرور به تلگرام نمی‌رسد (فیلتر است). با تنظیم سرور شخصی، از راه همان فرستاده می‌شود.")
        with self.server.tunnel() as port:
            if not self._alive(port):
                raise Problem("نه این سرور و نه سرور شخصی به تلگرام نمی‌رسند.")
            self.via = port
            yield self
            self.via = None

    def _alive(self, via):
        try:
            self.call("getMe", via=via, timeout=15)
            return True
        except OSError:
            return False

    def call(self, method, fields=None, file=None, via=..., timeout=60):
        """via=...: همان راهی که reach پیدا کرده. توکن هیچ‌وقت در متن خطا نمی‌آید."""
        boundary, chunks = uuid.uuid4().hex, []
        for name, value in (fields or {}).items():
            chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        if file:
            chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{file.name}"\r\n'
                          "Content-Type: application/octet-stream\r\n\r\n".encode() + file.read_bytes() + b"\r\n")
        chunks.append(f"--{boundary}--\r\n".encode())
        connection = _Connection(self.via if via is ... else via, timeout)
        try:
            connection.request("POST", f"/bot{self.cfg['token']}/{method}", b"".join(chunks),
                               {"Content-Type": f"multipart/form-data; boundary={boundary}"})
            raw = connection.getresponse().read()
        except http.client.HTTPException as exc:
            raise ConnectionError("پاسخ ناقص") from exc
        finally:
            connection.close()
        try:
            answer = json.loads(raw)
        except ValueError as exc:
            raise ConnectionError("پاسخ نامعتبر") from exc  # صفحه فیلترینگ به‌جای تلگرام
        if not answer.get("ok"):
            wait = (answer.get("parameters") or {}).get("retry_after")
            raise TelegramRefused(answer.get("error_code"), str(answer.get("description", ""))[:160], wait)
        return answer["result"]

    def prepare(self):
        pass

    def send(self, path, caption=""):
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            pieces = split(path, Path(tmp))
            for i, piece in enumerate(pieces, 1):
                text = caption + (f"\nتکه {fa(i)} از {fa(len(pieces))}" if len(pieces) > 1 else "")
                self._retry("sendDocument", {"chat_id": self.cfg["chat"], "caption": text[:1000],
                                             "disable_notification": "true"}, piece)
                time.sleep(1)

    def say(self, text):
        self._retry("sendMessage", {"chat_id": self.cfg["chat"], "text": text})

    def _retry(self, method, fields, file=None):
        for attempt in range(4):
            try:
                return self.call(method, fields, file, timeout=600)
            except TelegramRefused as exc:
                if not exc.wait or attempt == 3:
                    raise Problem(exc.explain()) from None
                time.sleep(min(exc.wait, 90) + 1)
            except OSError as exc:
                if attempt == 3:
                    raise Problem("ارسال به تلگرام وسط کار قطع شد؛ دفعه بعد ادامه می‌دهد.") from exc
                time.sleep(5 * (attempt + 1))

    def rotate(self):
        pass  # پیام‌های تلگرام می‌مانند؛ همین خودش یک آرشیو است


class TelegramRefused(Exception):
    def __init__(self, code, description, wait=None):
        super().__init__(description)
        self.code, self.description, self.wait = code, description, wait

    def explain(self):
        if self.code in (401, 404):
            return "تلگرام توکن ربات را قبول نکرد."
        if self.code == 403 or "chat not found" in self.description.lower():
            return "ربات اجازه پیام دادن ندارد. در تلگرام ربات را باز کنید و Start را بزنید."
        return f"تلگرام قبول نکرد: {self.description}"


def split(path, folder, limit=PART):
    """فایل بزرگ‌تر از سقف تلگرام را تکه می‌کند؛ restore خودش تکه‌ها را به هم می‌چسباند."""
    if path.stat().st_size <= limit:
        return [path]
    pieces = []
    with path.open("rb") as source:
        while chunk := source.read(limit):
            piece = folder / f"{path.name}.part{len(pieces) + 1:02d}"
            piece.write_bytes(chunk)
            pieces.append(piece)
    return pieces


# ---------------------------------------------------------------- نوشته‌ها

def fa(value):
    return str(value).translate(str.maketrans("0123456789.", "۰۱۲۳۴۵۶۷۸۹٫"))


def jalali(day):
    """تاریخ شمسی برای متن پیام (بدون کتابخانه)."""
    y, m, d = day.year, day.month, day.day
    before = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    leap = y + 1 if m > 2 else y
    days = 355666 + 365 * y + (leap + 3) // 4 - (leap + 99) // 100 + (leap + 399) // 400 + d + before[m - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    jm, jd = (1 + days // 31, 1 + days % 31) if days < 186 else (7 + (days - 186) // 30, 1 + (days - 186) % 30)
    return fa(f"{jy}/{jm:02d}/{jd:02d}")


def size_text(size):
    return f"{fa(round(size / 1048576, 1))} مگابایت" if size >= 104858 else f"{fa(max(1, size // 1024))} کیلوبایت"


# ---------------------------------------------------------------- اجرای شبانه

def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path, data, mode=0o600):
    """جابه‌جایی یک‌جا؛ اگر کسی به‌جای فایل پیوند گذاشته باشد، خود پیوند عوض می‌شود نه مقصدش."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".offsite-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def destinations(cfg):
    server = Server(cfg["server"]) if cfg.get("server") else None
    out = [("server", server)] if server else []
    if cfg.get("telegram"):
        out.append(("telegram", Telegram(cfg["telegram"], server)))
    return out


def deliver(key, dest, state, snapshot, files, root, secret, workdir, save):
    """یک مقصد را به‌روز می‌کند. خروجی: تعداد فایل عکس و صدای تازه‌ای که رفت."""
    stamp = short_stamp(snapshot)
    mine = state.setdefault(key, {"db": "", "media": {}})
    dest.prepare()
    if mine["db"] != snapshot.name:
        database = workdir / f"piston-db-{stamp}.tar.enc"
        if not database.exists():  # مقصد قبلی همین را ساخته بود
            build_database(root, snapshot, workdir, secret)
        shops = 1 + sum(1 for p in (snapshot / "tenants").glob("*") if p.is_dir())
        dest.send(database, f"🔒 پشتیبان پیستون\n{jalali(datetime.strptime(stamp[:8], '%Y%m%d'))} · {fa(shops)} تعمیرگاه · "
                            f"{size_text(database.stat().st_size)}")
        mine["db"] = snapshot.name
        save()
    fresh = {name: info for name, info in files.items() if mine["media"].get(name) != info}
    now = datetime.now().strftime("%Y%m%d-%H%M%S%f")  # یکتا: فایل عکس قبلی هیچ‌وقت بازنویسی نشود
    for i, names in enumerate(batches(fresh), 1):
        path = workdir / f"piston-media-{now}-{i:03d}.tar.enc"
        build_media(root, names, path, secret)
        try:
            dest.send(path, f"🔒 عکس‌ها و صداهای تازه\n{fa(len(names))} فایل · {size_text(path.stat().st_size)}")
        finally:
            path.unlink(missing_ok=True)
        mine["media"].update({name: fresh[name] for name in names})
        save()
    dest.rotate()
    return len(fresh)


def run(cfg, log=print):
    """همه مقصدها؛ خروجی: {مقصد: خطا} (خالی یعنی همه به‌روزند). خطای یکی جلوی دیگری را نمی‌گیرد."""
    root, secret, state_file, status_file = ROOT, KEY, STATE, STATUS
    state, status = read_json(state_file, {}), read_json(status_file, {})
    now = int(time.time())
    status.setdefault("targets", {})
    status["targets"] = {k: v for k, v in status["targets"].items() if cfg.get(k)}
    problem, snapshot, files = "", None, {}
    try:
        snapshot = latest_snapshot(root)
        made = datetime.strptime(short_stamp(snapshot), "%Y%m%d-%H%M%S").timestamp()
        if now - made > STALE_HOURS * 3600:
            problem = "پشتیبان امشب روی خود سرور ساخته نشده است (گزارش: ‎/srv/motor-crm/backup.log‎)."
        files = media_files(root)
    except Problem as exc:
        problem = str(exc)
    failed = {}
    with tempfile.TemporaryDirectory(prefix="piston-offsite-", dir=WORK) as tmp:
        for key, dest in destinations(cfg):
            entry = status["targets"].setdefault(key, {"ok": 0, "error": ""})
            try:
                if snapshot is None:
                    raise Problem(problem)
                way = dest.reach() if key == "telegram" else contextlib.nullcontext()
                with way:
                    sent = deliver(key, dest, state, snapshot, files, root, secret, Path(tmp), lambda: write_json(state_file, state))
                    trouble = "\n".join([problem] * bool(problem) + list(failed.values()))
                    today = f"{datetime.now():%Y%m%d}"
                    if key == "telegram" and trouble and status.get("alerted") != [today, trouble]:
                        dest.say("⚠️ پشتیبان پیستون\n" + trouble)  # هر مشکل روزی یک بار، نه در هر سه نوبت
                        status["alerted"] = [today, trouble]
                    entry["via"] = "server" if key == "telegram" and dest.server and getattr(dest, "via", None) else ""
                entry.update(ok=now, error="", files=sent)
                log(f"{datetime.now():%F %T} {dest.label}: ✔ ({sent} فایل تازه عکس و صدا)")
            except (Problem, TelegramRefused, OSError, subprocess.SubprocessError) as exc:
                text = str(exc) if isinstance(exc, Problem) else exc.explain() if isinstance(exc, TelegramRefused) \
                    else f"خطای غیرمنتظره ({type(exc).__name__})"
                entry["error"] = text
                failed[key] = text if text.startswith(dest.label) else f"{dest.label}: {text}"
                log(f"{datetime.now():%F %T} {dest.label}: ✘ {text}")
    status.update(checked=now, problem=problem, snapshot=snapshot.name if snapshot else "")
    if status_file.parent.is_dir():  # بدون پنل پیستون (نصب تک‌تعمیرگاهی) این پوشه نیست
        write_json(status_file, status, 0o644)
    return {**failed, **({"local": problem} if problem else {})}


# ---------------------------------------------------------------- نگهبان: خبر فوری در تلگرام

def web_alive(root, tries=3, pause=20):
    """برنامه روی همین سرور جواب می‌دهد؟ (چند ثانیه خاموشی موقع به‌روزرسانی حساب نیست)"""
    match = re.search(r"^HOST=(\S+)", (root / "data/install.conf").read_text(), re.M) if (root / "data/install.conf").exists() else None
    for attempt in range(tries):
        connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=20)
        try:
            connection.request("GET", "/login/", headers={"Host": match[1] if match else "localhost"})
            if connection.getresponse().status < 500:
                return True
        except (OSError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        if attempt < tries - 1:
            time.sleep(pause)
    return False


def troubles(root):
    """{کلید: متن} مشکل‌هایی که نباید تا صبح بمانند."""
    found = {}
    if not web_alive(root):
        found["web"] = "برنامه پیستون جواب نمی‌دهد؛ تعمیرگاه‌ها نمی‌توانند کار کنند."
    disk = shutil.disk_usage(root)
    if disk.used / disk.total >= 0.9:
        found["disk"] = f"دیسک سرور {fa(round(100 * disk.used / disk.total))}٪ پر است. اگر پر شود، هیچ کاری ثبت نمی‌شود."
    with contextlib.suppress(OSError, KeyError, ValueError):
        rows = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        total, free = (int(rows[k].split()[0]) for k in ("MemTotal", "MemAvailable"))
        if free / total < 0.05:
            found["ram"] = "حافظه (RAM) سرور تقریباً پر است."
    return found


def watch(cfg):
    """هر ۱۰ دقیقه. فقط وقتی چیزی خراب یا درست می‌شود پیام می‌دهد؛ مشکل مانده روزی یک بار یادآوری می‌شود."""
    if not cfg.get("telegram"):
        return
    before, now, today = read_json(WATCH, {}), troubles(ROOT), f"{datetime.now():%Y%m%d}"
    lines = [f"⚠️ {text}" for key, text in now.items() if before.get(key) != today]
    lines += [f"✅ درست شد: {WATCH_NAMES[key]}" for key in before if key not in now]
    if not lines:
        return
    bot = dict(destinations(cfg))["telegram"]
    with bot.reach():
        bot.say("پیستون\n" + "\n".join(lines))
    write_json(WATCH, {key: today for key in now})  # فقط بعد از رسیدن پیام؛ وگرنه ده دقیقه بعد دوباره


# ---------------------------------------------------------------- بازیابی

def extract(tar_path, target):
    with tarfile.open(tar_path) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(target, filter="data")
        else:  # پایتون قدیمی: فقط فایل و پوشه معمولی، داخل همان پوشه
            base = target.resolve()
            for member in tar.getmembers():
                if not (member.isfile() or member.isdir()) or base not in ((target / member.name).resolve(), *(target / member.name).resolve().parents):
                    raise Problem("داخل فایل پشتیبان مسیر نامعتبر هست.")
            tar.extractall(target)


def restore(source, target, key, log=print):
    """تازه‌ترین دیتابیس و همه عکس‌ها را باز می‌کند. پوشه خروجی همان شکل پوشه data سرور را دارد."""
    groups = {}
    for path in sorted(source.rglob("piston-*")):
        match = NAME.fullmatch(path.name)
        if match:
            groups.setdefault((match[1], match[2], match[3] or ""), {})[int(match[4] or 0)] = path
    databases = sorted(k for k in groups if k[0] == "db")
    if not databases:
        raise Problem("در این پوشه فایل «piston-db-…» نیست.")
    if target.exists() and any(target.iterdir()):
        raise Problem("پوشه خروجی خالی نیست؛ یک پوشه تازه بدهید.")
    target.mkdir(parents=True, exist_ok=True)
    skipped = 0
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        # اول دیتابیس: رمز اشتباه همان لحظه معلوم می‌شود
        for group in databases[-1:] + sorted(k for k in groups if k[0] == "media"):
            pieces = groups[group]
            if list(pieces) != [0] and list(sorted(pieces)) != list(range(1, len(pieces) + 1)):
                raise Problem(f"یک تکه از فایل {pieces[max(pieces)].name.split('.part')[0]} کم است.")
            joined, plain = Path(tmp) / "joined.enc", Path(tmp) / "plain.tar"
            with joined.open("wb") as out:
                for number in sorted(pieces):
                    with pieces[number].open("rb") as piece:
                        shutil.copyfileobj(piece, out)
            try:
                decrypt(joined, plain, key)
            except Problem:
                if group[0] == "db":
                    raise
                skipped += 1  # مانده از سرور قبلی با رمز دیگر؛ جلوی بقیه را نگیرد
                continue
            extract(plain, target)
            log(f"  ✔ {pieces[min(pieces)].name.split('.part')[0]}")
    checked = 0
    for packed in sorted((target / "data").rglob("db.sqlite3.gz")):
        database = packed.with_suffix("")
        with gzip.open(packed, "rb") as src, database.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        packed.unlink()
        with contextlib.closing(sqlite3.connect(database)) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise Problem(f"دیتابیس سالم نیست: {database.relative_to(target)}")
        checked += 1
    log(f"  ✔ {fa(checked)} دیتابیس سالم است")
    if skipped:
        log(f"  ! {fa(skipped)} فایل عکس با این رمز باز نشد (مال رمز قبلی یا ناقص) و رد شد.")
    return checked


# ---------------------------------------------------------------- راه‌اندازی

def ok(text):
    print(f"\033[1;32m    ✔ {text}\033[0m")


def bad(text):
    print(f"\033[1;31m    ✘ {text}\033[0m")


def title(text):
    print(f"\n\033[1;33m==> {text}\033[0m")


def ask(text, default=""):
    answer = input(f"    {text}{f' [{default}]' if default else ''}: ").strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    return answer or default


def yes(text):
    return ask(f"{text} (y/n)", "y").lower() in ("y", "yes", "بله", "آره")


def new_key():
    letters = "abcdefghjkmnpqrstuvwxyz23456789"  # بدون حرف‌های شبیه هم
    return "-".join("".join(secrets.choice(letters) for _ in range(5)) for _ in range(5))


def remote_command(public_key, user=REMOTE_USER):
    """یک خط برای سرور شخصی: کاربر جدا که فقط می‌تواند فایل بگذارد و راه تلگرام را باز کند؛ نه ورود و نه اجرای دستور."""
    rule = f'restrict,port-forwarding,permitopen=\\"{TELEGRAM}:443\\",command=\\"internal-sftp\\" {public_key}'
    return ("sh -c '"
            f"id {user} >/dev/null 2>&1 || useradd -m -s /usr/sbin/nologin {user}; usermod -p \"*\" {user}; "
            f"H=$(getent passwd {user} | cut -d: -f6); mkdir -p \"$H/.ssh\" \"$H/{REMOTE_DIR}\"; "
            f"printf \"%s\\n\" \"{rule}\" > \"$H/.ssh/authorized_keys\"; "
            f"chown -R {user}: \"$H/.ssh\" \"$H/{REMOTE_DIR}\"; chmod 700 \"$H\" \"$H/.ssh\" \"$H/{REMOTE_DIR}\"; "
            "chmod 600 \"$H/.ssh/authorized_keys\"; "
            "if command -v restorecon >/dev/null; then restorecon -R \"$H/.ssh\"; fi; echo PISTON-OK'")


def setup_server(cfg):
    title("۱/۴ سرور شخصی")
    old = cfg.get("server")
    if old and not yes(f"قبلاً تنظیم شده ({old['host']}). عوضش می‌کنید؟"):
        return old
    host = ask("آدرس یا IP سرور شخصی (اگر نمی‌خواهید، فقط Enter)")
    if not host:
        return None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{1,250}", host):
        bad("آدرس درست نیست.")
        return setup_server(cfg)
    port = ask("پورت SSH آن سرور", "22")
    port = int(port) if port.isdigit() and 0 < int(port) < 65536 else 22
    if not SSH_KEY.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "piston-backup", "-f", str(SSH_KEY)], check=True)
    KNOWN_HOSTS.unlink(missing_ok=True)
    server = {"host": host, "port": port, "user": REMOTE_USER}
    print("\n    این یک خط را کامل کپی کنید و روی «سرور شخصی» با کاربر root اجرا کنید.")
    print("    یک کاربر جدا می‌سازد که فقط می‌تواند فایل پشتیبان بگذارد؛ ورود یا اجرای دستور ندارد:\n")
    print(remote_command(SSH_KEY.with_suffix(".pub").read_text().strip()))
    while True:
        input("\n    وقتی PISTON-OK دیدید، این‌جا Enter بزنید: ")
        try:
            Server(server).prepare()
            ok("به سرور شخصی وصل شد")
            return server
        except Problem as exc:
            bad(str(exc))
            if not yes("دوباره امتحان کنم؟"):
                return None


def setup_telegram(cfg, server):
    title("۲/۴ تلگرام")
    if cfg.get("telegram") and not yes("قبلاً تنظیم شده. عوضش می‌کنید؟"):
        return cfg["telegram"]
    print("    در تلگرام به @BotFather پیام ‎/newbot‎ بدهید، یک اسم بگذارید و توکنی را که می‌دهد کپی کنید.")
    print("    یک ربات تازه بسازید؛ رباتی که جای دیگری کار می‌کند نه.")
    token = getpass.getpass("    توکن ربات (روی صفحه دیده نمی‌شود؛ اگر نمی‌خواهید، فقط Enter): ").strip()
    if not token:
        return None
    if not re.fullmatch(r"\d{5,15}:[A-Za-z0-9_-]{30,60}", token):
        bad("این شبیه توکن ربات نیست.")
        return setup_telegram(cfg, server)
    bot = Telegram({"token": token, "chat": ""}, Server(server) if server else None)
    try:
        with bot.reach():
            me = bot.call("getMe")
            ok(f"ربات @{me.get('username', '')} پیدا شد" + ("؛ تلگرام از راه سرور شخصی باز است" if bot.via else ""))
            code = f"{secrets.randbelow(9000) + 1000}"
            print(f"\n    در تلگرام ربات @{me.get('username', '')} را باز کنید، Start را بزنید و این عدد را برایش بفرستید:  \033[1m{code}\033[0m")
            chat = wait_for_code(bot, code)
            if chat is None:
                bad("پیامی نرسید.")
                return setup_telegram(cfg, server) if yes("دوباره امتحان کنم؟") else None
            bot.cfg["chat"] = chat["id"]
            bot.say("✅ پشتیبان شبانه پیستون به همین گفتگو می‌آید. فایل‌ها قفل‌اند و فقط با رمز پشتیبان باز می‌شوند.")
            ok(f"گفتگو با {chat.get('first_name') or 'شما'} ثبت شد")
            return bot.cfg
    except TelegramRefused as exc:
        bad(exc.explain())
    except Problem as exc:
        bad(str(exc))
        return None
    return setup_telegram(cfg, server) if yes("دوباره امتحان کنم؟") else None


def wait_for_code(bot, code, seconds=300):
    """گفتگوی خصوصی کسی که کد را فرستاد؛ پیام غریبه‌ها نادیده گرفته می‌شود."""
    offset, end = 0, time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            updates = bot.call("getUpdates", {"timeout": 20, "offset": offset}, timeout=40)
        except OSError:
            time.sleep(3)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            message = update.get("message") or {}
            text = str(message.get("text", "")).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")).strip()
            if text == code and message.get("chat", {}).get("type") == "private":
                return message["chat"]
    return None


def setup_key():
    title("۳/۴ رمز پشتیبان")
    if not KEY.exists():
        old = getpass.getpass("    اگر از سرور قبلی رمز پشتیبان دارید بنویسید (روی صفحه دیده نمی‌شود)، وگرنه Enter: ").strip().lower()
        KEY.touch(mode=0o600)
        KEY.write_text((old if len(old) >= 20 else new_key()) + "\n")
    key = KEY.read_text().strip()
    print("    فایل‌ها با این رمز قفل می‌شوند. اگر سرور از بین برود و این رمز را نداشته باشید، پشتیبان‌ها باز نمی‌شوند:\n")
    print(f"        \033[1m{key}\033[0m\n")
    print("    روی کاغذ یا در برنامه رمزهایتان بنویسید. در همان گفتگوی تلگرام نگذارید.")
    while ask("برای اطمینان، ۵ حرف آخرش را بنویسید").lower() != key[-5:]:
        bad("یکی نبود؛ دوباره نگاه کنید.")
    ok("رمز ثبت شد")


def full_test(cfg):
    """پشتیبان همین حالا می‌رود، از سرور شخصی برمی‌گردد، باز می‌شود و سلامتش دیده می‌شود."""
    title("۴/۴ آزمایش کامل (بار اول همه عکس‌ها هم می‌رود؛ شاید چند دقیقه طول بکشد)")
    subprocess.run(["runuser", "-u", "crm", "--", str(ROOT / "app/deploy/backup.sh")], check=True, stdout=subprocess.DEVNULL)
    failed = run(cfg, log=lambda text: None)
    for key, dest in destinations(cfg):
        bad(failed[key]) if key in failed else ok(f"{dest.label}: رسید")
    if "server" in cfg and "server" not in failed:
        with tempfile.TemporaryDirectory(prefix="piston-offsite-", dir=WORK) as tmp:
            base = Path(tmp)
            (base / "in").mkdir()
            name = f"piston-db-{short_stamp(latest_snapshot(ROOT))}.tar.enc"
            Server(cfg["server"]).fetch(name, base / "in" / name)
            count = restore(base / "in", base / "out", KEY, log=lambda text: None)
            ok(f"از سرور شخصی برگشت و باز شد: {fa(count)} دیتابیس سالم")
    return not failed


def install_cron():
    CRON.write_text("# پشتیبان بیرون از سرور؛ بعد از پشتیبان ساعت ۳. نوبت‌های بعدی فقط چیزی را می‌فرستند که نرسیده باشد\n"
                    f"40 3,5,8 * * * root /usr/bin/python3 -I {INSTALLED} run >> /var/log/piston-offsite.log 2>&1\n"
                    "# هر ۱۰ دقیقه: اگر برنامه جواب نداد یا دیسک و حافظه پر شد، در تلگرام خبر می‌دهد\n"
                    f"*/10 * * * * root /usr/bin/python3 -I {INSTALLED} watch >> /var/log/piston-offsite.log 2>&1\n")
    CRON.chmod(0o644)


def setup():
    cfg = read_json(CONFIG, {})
    before = {key: json.dumps(cfg.get(key), sort_keys=True) for key in ("server", "telegram")}
    server = setup_server(cfg)
    telegram = setup_telegram(cfg, server)
    cfg = {key: value for key, value in (("server", server), ("telegram", telegram)) if value}
    if not cfg:
        raise Problem("هیچ مقصدی تنظیم نشد؛ چیزی عوض نشد.")
    write_json(CONFIG, cfg)
    state = read_json(STATE, {})
    for key in before:  # مقصد تازه: همه‌چیز از اول برایش می‌رود
        if json.dumps(cfg.get(key), sort_keys=True) != before[key]:
            state.pop(key, None)
    write_json(STATE, state)
    setup_key()
    good = full_test(cfg)
    install_cron()
    print()
    if good:
        ok("آماده است. هر شب ساعت ۳:۴۰ خودش می‌رود؛ وضعیتش در پنل پیستون، «سایت و اپ» ← «پشتیبان»، دیده می‌شود.")
        if telegram:
            ok("اگر برنامه جواب ندهد یا دیسک پر شود، در همان گفتگوی تلگرام خبر می‌دهد.")
    else:
        bad("یکی از مقصدها نشد. بقیه هر شب می‌رود؛ بعد از درست کردن، همین دستور را دوباره بزنید.")


def locked(action, name=""):
    import fcntl

    with LOCK.with_name(LOCK.name + name).open("w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise Problem("یک پشتیبان دیگر همین حالا در حال رفتن است؛ چند دقیقه بعد دوباره بزنید.") from exc
        return action()


def main(argv):
    os.umask(0o077)
    command = argv[0] if argv else ""
    if command == "restore" and len(argv) == 3:
        with tempfile.TemporaryDirectory() as tmp:
            key = Path(tmp) / "key"
            key.write_text(getpass.getpass("رمز پشتیبان: ").strip().lower() + "\n")
            restore(Path(argv[1]), Path(argv[2]), key)
        print(f"  باز شد: {argv[2]}/data (راه برگرداندن روی سرور: docs/BACKUP.md)")
        return 0
    if command not in ("setup", "run", "watch", "show-key", "cron"):
        print(__doc__)
        return 2
    if os.geteuid() != 0:
        raise Problem("با sudo اجرا کنید.")
    if command == "cron":  # install.sh بعد از هر به‌روزرسانی
        if CONFIG.exists():
            install_cron()
        return 0
    if command == "setup":
        locked(setup)
        return 0
    if command == "show-key":
        print(KEY.read_text().strip() if KEY.exists() else "هنوز ساخته نشده است.")
        return 0
    cfg = read_json(CONFIG, {})
    if command == "watch":
        locked(lambda: watch(cfg), ".watch")
        return 0
    if not cfg:
        raise Problem("هنوز تنظیم نشده: sudo bash /srv/motor-crm/app/deploy/offsite-setup.sh")
    return 1 if locked(lambda: run(cfg)) else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Problem as problem_:
        print(f"\033[1;31m✘ {problem_}\033[0m", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nمتوقف شد.")
        sys.exit(130)
