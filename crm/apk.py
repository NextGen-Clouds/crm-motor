"""خواندن نام بسته و نسخه از خود فایل APK (بدون ابزار اندروید).

شماره نسخه نباید دستی نوشته شود: اگر در پنل عددی بزرگ‌تر از نسخه واقعی فایل ثبت شود، اپ بعد از هر به‌روزرسانی دوباره
«نسخه تازه آمد» می‌گوید. AndroidManifest داخل APK یک XML دودویی است؛ فقط ویژگی‌های برچسب اول (manifest) خوانده می‌شود.
"""
import struct
import zipfile

PACKAGE = "ir.pistonlabs.app"
VERSION_CODE, VERSION_NAME = 0x0101021B, 0x0101021C
_STRINGS, _RESOURCES, _START_TAG = 0x0001, 0x0180, 0x0102
_TYPE_STRING = 0x03
MAX_MANIFEST = 2 * 1024 * 1024


def _length(data, at, wide):
    """طول رشته: یک یا دو واحد (واحد = یک بایت در UTF-8، دو بایت در UTF-16)."""
    size, fmt, high = (2, "<H", 0x8000) if wide else (1, "<B", 0x80)
    value = struct.unpack_from(fmt, data, at)[0]
    if value & high:
        return ((value & (high - 1)) << (8 * size)) | struct.unpack_from(fmt, data, at + size)[0], at + 2 * size
    return value, at + size


def _string_pool(data, start):
    count, _, flags, strings_at = struct.unpack_from("<IIII", data, start + 8)
    utf8 = bool(flags & 0x100)

    def get(index):
        if not 0 <= index < count:
            return ""
        at = start + strings_at + struct.unpack_from("<I", data, start + 28 + 4 * index)[0]
        n, at = _length(data, at, not utf8)
        if utf8:
            n, at = _length(data, at, False)
            return data[at:at + n].decode("utf-8", "replace")
        return data[at:at + 2 * n].decode("utf-16-le", "replace")

    return get


def parse_manifest(data):
    text, resources, at = None, (), struct.unpack_from("<HH", data, 0)[1]
    while at + 8 <= len(data):
        kind, header, size = struct.unpack_from("<HHI", data, at)
        if size < 8 or at + size > len(data):
            break
        if kind == _STRINGS:
            text = _string_pool(data, at)
        elif kind == _RESOURCES:
            resources = struct.unpack_from(f"<{(size - header) // 4}I", data, at + header)
        elif kind == _START_TAG and text:
            out = {"package": "", "version_code": 0, "version_name": ""}
            body = at + header
            first, step, count = struct.unpack_from("<HHH", data, body + 8)
            for i in range(count):
                name, raw, _, value_type, value = struct.unpack_from("<iiHxBI", data, body + first + i * step + 4)
                resource = resources[name] if 0 <= name < len(resources) else 0
                if resource == VERSION_CODE:
                    out["version_code"] = value
                elif resource == VERSION_NAME:
                    out["version_name"] = text(value if value_type == _TYPE_STRING else raw)
                elif text(name) == "package":
                    out["package"] = text(raw if raw >= 0 else value)
            return out
        at += size
    return None


def info(upload):
    """{package, version_code, version_name} یا None اگر فایل APK سالم نیست."""
    try:
        upload.seek(0)
        with zipfile.ZipFile(upload) as z:
            if z.getinfo("AndroidManifest.xml").file_size > MAX_MANIFEST:
                return None
            return parse_manifest(z.read("AndroidManifest.xml"))
    except (zipfile.BadZipFile, KeyError, OSError, ValueError, struct.error, NotImplementedError, RuntimeError):
        return None
    finally:
        upload.seek(0)
