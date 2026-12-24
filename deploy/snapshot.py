"""SQLite snapshots for the nightly cron and the pre-update gate. Standard library only."""
import gzip
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path


KEEP_MEDIA = 4  # هفته


def copy_db(source, target):
    if not source.is_file() or source.stat().st_size == 0:
        raise ValueError(f"Missing or empty database: {source}")
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src, \
            closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError(f"Invalid SQLite snapshot: {source}")
        dst.execute("SELECT 1 FROM django_migrations LIMIT 1")


def snapshot(root, kind, require_platform=False):
    data = root / "data"
    dest = root / "backups" / kind
    dest.mkdir(parents=True, exist_ok=True)
    databases = [Path("db.sqlite3")]
    platform = Path("platform/db.sqlite3")
    if require_platform or (data / platform).exists() or (data / "platform/site.json").exists():
        databases.append(platform)
    for folder in sorted((data / "tenants").glob("*")):
        if folder.is_dir() and folder.name != "demo" and not folder.name.startswith("."):
            if (folder / ".creating").exists():
                raise ValueError(f"Shop creation in progress: {folder.name}")
            databases.append(folder.relative_to(data) / "db.sqlite3")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output = dest / stamp
    # Publish only a complete set. Never rotate known-good copies after a failed run.
    with tempfile.TemporaryDirectory(dir=dest, prefix=".stage-") as tmp:
        stage = Path(tmp) / "set"
        for relative in databases:
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            copy_db(data / relative, target)
            if kind == "daily":
                with target.open("rb") as src, gzip.open(str(target) + ".gz", "wb") as dst:
                    shutil.copyfileobj(src, dst)
                target.unlink()
            for name in ("site.json", "account.json", "disabled"):
                state = (data / relative).with_name(name)
                if state.is_file():
                    shutil.copyfile(state, target.with_name(name))
        stage.rename(output)
    keep = 30 if kind == "daily" else 5
    for old in sorted(dest.glob("[0-9]" * 8 + "-" + "[0-9]" * 6 + "-" + "[0-9]" * 6), reverse=True)[keep:]:
        shutil.rmtree(old)
    return output


def archive_media(root, stamp):
    """نسخه هفتگی عکس‌ها و صداها برای «اشتباهی پاک شد»، بدون گرفتن جا: هر فایل فقط یک پیوند سخت (hard link) می‌شود.

    فایل‌های عکس هیچ‌وقت عوض نمی‌شوند (نام تازه می‌گیرند)، پس پیوند همان نسخه را نگه می‌دارد. قبلاً هر هفته یک کپی کامل
    ساخته می‌شد و ۸ تا می‌ماند؛ یعنی عکس‌ها ۹ برابر جا می‌گرفتند. خرابی خود دیسک کار deploy/offsite.py است.
    """
    dest = root / "backups"
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"media-{stamp}"
    with tempfile.TemporaryDirectory(dir=dest, prefix=".media-") as tmp:
        stage = Path(tmp) / "set"
        stage.mkdir()
        for name in ("media", "tenant-media"):
            folder = root / "data" / name
            if folder.is_dir():
                shutil.copytree(folder, stage / name, copy_function=_link, symlinks=True)
        stage.rename(path)
    # کپی‌های کامل قدیمی (‎.tar.gz‎) هم در همین شمارش‌اند و ظرف چهار هفته می‌روند
    kept = sorted((p for p in dest.glob("media-*") if p.is_dir() or p.name.endswith(".tar.gz")),
                  key=lambda p: p.stat().st_mtime, reverse=True)
    for old in kept[KEEP_MEDIA:]:
        shutil.rmtree(old) if old.is_dir() else old.unlink()
    return path


def _link(source, target):
    try:
        os.link(source, target)
    except FileNotFoundError:
        pass  # همین لحظه از برنامه حذف شد
    except OSError:  # عکس‌ها روی دیسک دیگری هستند
        shutil.copy2(source, target)


def export_encrypted(snapshot_dir, media, config):
    # The mount and the recipient key are provisioned by the operator.
    mount = Path(config["mount"])
    if not mount.is_absolute() or not mount.is_mount() or mount == Path(mount.anchor):
        raise ValueError("Off-site backup volume is not mounted")
    recipient = config["fingerprint"]
    if len(recipient) not in (40, 64) or any(c not in "0123456789abcdefABCDEF" for c in recipient):
        raise ValueError("Use the full GPG public key fingerprint")
    target = mount / f"piston-{snapshot_dir.name}.tar.gpg"
    with tempfile.TemporaryDirectory(dir=mount) as tmp:
        encrypted = Path(tmp) / "archive.gpg"
        with subprocess.Popen(["gpg", "--batch", "--trust-model", "always", "--recipient", recipient,
                               "--output", str(encrypted), "--encrypt"], stdin=subprocess.PIPE) as proc:
            with proc.stdin, tarfile.open(fileobj=proc.stdin, mode="w|") as archive:
                archive.add(snapshot_dir, arcname="data")
                if media:
                    archive.add(media, arcname=media.name)
            if proc.wait() or not encrypted.stat().st_size:
                raise RuntimeError("Backup encryption failed")
        encrypted.rename(target)


if __name__ == "__main__":
    os.umask(0o077)
    root = Path("/srv/motor-crm")
    kind = sys.argv[1]
    if kind not in ("daily", "pre-update"):
        raise SystemExit("Unknown backup kind")
    config = Path("/etc/piston/backup.json")
    result = snapshot(root, kind, "--platform" in sys.argv)
    if kind == "daily":
        photos = archive_media(root, result.name) if datetime.now().weekday() == 4 else None
        if config.exists():
            export_encrypted(result, photos, json.loads(config.read_text(encoding="utf-8")))
    print(f"Verified backup: {result}")
