"""مدل‌ها → dict برای JSON. مبلغ‌ها عدد صحیح تومان؛ تاریخ‌ها هم ISO و هم شمسی (fa) برای نمایش مستقیم."""
from django.urls import reverse
from django.utils import timezone

from .. import job_actions, services
from ..models import JobLine, Visit
from ..permissions import can, is_owner
from ..templatetags.crm_tags import jdate


def d(value):
    """تاریخ → {"iso", "fa"} یا None"""
    if not value:
        return None
    if hasattr(value, "hour"):
        local = timezone.localtime(value)
        return {"iso": local.isoformat(), "fa": jdate(local), "time": local.strftime("%H:%M")}
    return {"iso": value.isoformat(), "fa": jdate(value)}


def customer_brief(c, phone=True):
    return {"id": c.pk, "name": c.full_name, "title": c.title, "phone": c.phone if phone else "",
            "sms_consent": c.sms_consent}


def bike(b):
    return {"id": b.pk, "title": b.title or "موتور", "brand": b.brand, "model": b.model, "plate": b.plate,
            "km": b.current_km, "daily_km": b.daily_km}


def job_brief(v, user=None):
    """user: کسی که می‌بیند؛ بدون «مبلغ‌ها» جمع کار، و بدون «مشتری‌ها» موبایل مشتری را نمی‌گیرد."""
    c = v.motorcycle.customer
    prices = user is None or can(user, "prices")
    phone = user is None or can(user, "customers") or can(user, "intake")
    return {
        "id": v.pk, "no": v.no, "status": v.status, "status_label": v.get_status_display(),
        "date": d(v.date), "promised": d(v.promised_date), "late": v.is_late, "urgent": v.urgent,
        "customer": customer_brief(c, phone), "bike": {"id": v.motorcycle_id, "title": v.motorcycle.title or "موتور",
                                                "plate": v.motorcycle.plate},
        "technician": str(v.technician) if v.technician_id else "",
        "complaint": (v.complaint or "")[:140], "total": (v.total_price or 0) if prices else None,
    }


def line(l):
    return {"id": l.pk, "kind": l.kind, "kind_label": l.get_kind_display(), "description": l.description,
            "qty": float(l.qty), "unit_price": l.unit_price, "amount": int(l.amount),
            "part_id": l.part_id, "service_id": l.service_type_id}


def payment(p):
    return {"id": p.pk, "amount": p.amount, "method": p.method, "method_label": p.get_method_display(),
            "date": d(p.date), "note": p.note}


def photo(p):
    return {"id": p.pk, "stage": p.stage, "stage_label": p.get_stage_display(), "caption": p.caption,
            "url": reverse("crm:api_photo", args=[p.pk]), "created": d(p.created_at)}


def voice(v):
    return {"id": v.pk, "seconds": v.seconds, "by": v.username, "created": d(v.created_at),
            "url": reverse("crm:api_voice", args=[v.pk])}


def last_job(info):
    """«مثل دفعه قبل»: شماره، تاریخ و نام کارهای قبلی (بدون مبلغ)."""
    return {"no": info["no"], "date": d(info["date"]), "text": info["text"]} if info else None


def appointment(a):
    return {"id": a.pk, "name": a.name, "title": a.title, "phone": a.phone, "date": d(a.date),
            "time": a.time.strftime("%H:%M") if a.time else "", "service": a.service, "bike": a.bike, "status": a.status,
            "status_label": a.get_status_display(), "online": a.is_online}


def _no_price(row):
    return {**row, "unit_price": None, "amount": None}


def job_full(request, v):
    owner = is_owner(request.user)
    prices = can(request.user, "prices")
    data = job_brief(v, request.user)
    lines = list(v.lines.all())
    payments = list(v.payments.all()) if prices else []
    paid = sum(p.amount for p in payments)
    editable = not job_actions.locked(request.user, v)
    data.update({
        "km": v.km, "notes": v.notes, "customer_note": v.customer_note, "estimate": v.estimate if prices else None,
        "complaint": v.complaint, "discount": v.discount if prices else None,
        "technician_id": v.technician_id, "warranty_days": v.warranty_days, "is_warranty": bool(v.warranty_of_id),
        "labor_total": sum(int(l.amount) for l in lines if l.kind == JobLine.KIND_LABOR) if prices else None,
        "parts_total": sum(int(l.amount) for l in lines if l.kind == JobLine.KIND_PART) if prices else None,
        "grand_total": v.grand_total if prices else None, "paid": paid if prices else None,
        "balance": v.grand_total - paid if prices else None,
        "lines": [line(l) if prices else _no_price(line(l)) for l in lines],
        "payments": [payment(p) for p in payments],
        "photos": [photo(p) for p in v.photos.all()],
        "voices": [voice(x) for x in v.voices.all()],
        # فقط وقتی کارت هنوز خالی است پیشنهاد می‌شود
        "repeat": last_job(services.last_job_info(v.motorcycle, v)) if editable and not lines else None,
        "checklist": [{"label": label, "ok": bool(good)} for label, good in v.checklist_rows],
        "items_received": v.items_received or [],
        "timeline": [{"code": t["code"], "label": t["label"], "at": d(t["at"])} for t in v.timeline],
        "approved": d(v.approved_at), "delivered": d(v.delivered_at),
        "public_link": job_actions.public_link(request, v) if prices else "",
        "web_url": reverse("crm:job_detail", args=[v.pk]),
        "can": {
            "edit": editable,
            "pay": prices and not job_actions.locked(request.user, v, allow_payment=True),
            "status": [code for code, _ in Visit.STATUS_CHOICES
                       if code != v.status and not job_actions.status_problem(request.user, v, code)],
            "money": owner,
            "prices": prices,
        },
    })
    return data
