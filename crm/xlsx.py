"""
خواندن و نوشتن ساده فایل اکسل (.xlsx) بدون کتابخانه بیرونی.

فقط اولین شیت خوانده می‌شود و همه خانه‌ها متن برمی‌گردند (عدد «3000000» هم متن است).
برای فایل‌های کوچک مثل خروجی برنامه‌های دیگر (فینتی) و خروجی اکسل خود پیستون کافی است.
"""
import io
import re
import zipfile
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

MAX_UNZIPPED = 40 * 1024 * 1024  # جلوی فایل‌های فشرده‌ی خیلی بزرگ (zip bomb)
MAX_ROWS = 20000


class XlsxError(ValueError):
    pass


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _col_index(ref):
    letters = re.match(r"[A-Z]+", ref or "")
    if not letters:
        return None
    n = 0
    for ch in letters.group(0):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _number_text(value):
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError):
        return value
    if number == number.to_integral_value():
        return str(int(number))
    return format(number.normalize(), "f")


def _texts(el):
    return "".join(t.text or "" for t in el.iter() if _local(t.tag) == "t")


def read_rows(fileobj):
    """ردیف‌های اولین شیت، هر ردیف فهرستی از متن‌ها."""
    try:
        zf = zipfile.ZipFile(fileobj)
    except (zipfile.BadZipFile, OSError) as exc:
        raise XlsxError("فایل اکسل (xlsx) نیست.") from exc
    with zf:
        if sum(i.file_size for i in zf.infolist()) > MAX_UNZIPPED:
            raise XlsxError("فایل خیلی بزرگ است.")
        names = zf.namelist()
        sheets = sorted(n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n))
        if not sheets:
            raise XlsxError("در فایل هیچ شیتی پیدا نشد.")
        sheet = "xl/worksheets/sheet1.xml" if "xl/worksheets/sheet1.xml" in sheets else sheets[0]
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = [_texts(si) for si in root if _local(si.tag) == "si"]
        root = ET.fromstring(zf.read(sheet))
    rows = []
    for row in root.iter():
        if _local(row.tag) != "row":
            continue
        cells = {}
        next_col = 0
        for c in row:
            if _local(c.tag) != "c":
                continue
            col = _col_index(c.get("r"))
            col = next_col if col is None else col
            next_col = col + 1
            kind = c.get("t", "n")
            value = ""
            if kind == "inlineStr":
                value = "".join(_texts(x) for x in c if _local(x.tag) == "is")
            else:
                v = next((x for x in c if _local(x.tag) == "v"), None)
                raw = v.text if v is not None and v.text is not None else ""
                if kind == "s":
                    try:
                        value = shared[int(raw)]
                    except (ValueError, IndexError):
                        value = ""
                elif kind in ("str", "e"):
                    value = raw
                elif kind == "b":
                    value = "1" if raw == "1" else "0"
                else:
                    value = _number_text(raw) if raw else ""
            cells[col] = value.strip()
        if cells:
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        if len(rows) > MAX_ROWS:
            raise XlsxError(f"بیشتر از {MAX_ROWS} ردیف؛ فایل را کوچک‌تر کنید.")
    return rows


def _col_name(i):
    name = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        name = chr(65 + r) + name
    return name


def write_rows(rows, sheet_name="Sheet1", rtl=True):
    """فایل xlsx ساده: همه خانه‌ها متن (inline)، عددها عدد. خروجی: bytes"""
    out = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{_col_name(c)}{r}"
            if isinstance(value, bool) or value is None:
                value = "" if value is None else ("بله" if value else "خیر")
            if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                text = escape(str(value))
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>')
        out.append(f'<row r="{r}">{"".join(cells)}</row>')
    view = '<sheetViews><sheetView workbookViewId="0" rightToLeft="1"/></sheetViews>' if rtl else ""
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'{view}<sheetData>{"".join(out)}</sheetData></worksheet>'
    )
    files = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{escape(sheet_name[:31])}" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>'
        ),
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return buf.getvalue()
