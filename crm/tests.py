import datetime
import io
import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import services, sms
from .models import Customer, Motorcycle, Reminder, ServiceType, ShopSettings, Visit, VisitItem
from .utils import jalali_str, normalize_phone, parse_int, parse_jalali

TODAY = datetime.date(2026, 12, 11)


def days(n):
    return datetime.timedelta(days=n)


class UtilsTests(TestCase):
    def test_normalize_phone(self):
        for raw in ["09121234567", "۰۹۱۲۱۲۳۴۵۶۷", "+989121234567", "00989121234567", "9121234567", "0912 123 4567"]:
            self.assertEqual(normalize_phone(raw), "09121234567", raw)
        for raw in ["", "12345", "08121234567", "091212345678"]:
            self.assertIsNone(normalize_phone(raw), raw)

    def test_jalali_roundtrip(self):
        self.assertEqual(parse_jalali("۱۴۰۵/۰۹/۲۰"), TODAY)
        self.assertEqual(parse_jalali("1405-9-20"), TODAY)
        self.assertEqual(jalali_str(TODAY), "۱۴۰۵/۰۹/۲۰")
        self.assertIsNone(parse_jalali("1405/13/01"))
        self.assertIsNone(parse_jalali("نامعتبر"))

    def test_parse_int(self):
        self.assertEqual(parse_int("۱۲٬۵۰۰"), 12500)
        self.assertEqual(parse_int("1,200,000"), 1200000)
        self.assertIsNone(parse_int(""))


class Fixtures(TestCase):
    def setUp(self):
        self.oil = ServiceType.objects.get(name="تعویض روغن موتور")  # 1500km / 60 days
        self.tyre = ServiceType.objects.get(name="لاستیک")  # no interval
        self.shop = ShopSettings.load()

    def make_customer(self, phone="09120000001", group=Customer.GROUP_TEST, consent=True):
        return Customer.objects.create(
            phone=phone, first_name="علی", ab_group=group, sms_consent=consent
        )

    def make_visit(self, customer, date, km=10000, daily_km=50, services=None, bike=None):
        bike = bike or Motorcycle.objects.create(customer=customer, model="هوندا", daily_km=daily_km)
        visit = Visit.objects.create(motorcycle=bike, date=date, km=km, total_price=500000, status=Visit.STATUS_DELIVERED)
        for st in services or [self.oil]:
            VisitItem.objects.create(visit=visit, service_type=st)
        return visit


class DueDateTests(Fixtures):
    def test_km_based_due_is_earlier_for_heavy_riders(self):
        # 1500 km at 100 km/day = 15 days, earlier than the 60-day limit
        visit = self.make_visit(self.make_customer(), TODAY, daily_km=100)
        item = visit.items.get()
        self.assertEqual(item.next_due_date, TODAY + days(15))
        self.assertEqual(item.next_due_km, 11500)

    def test_days_limit_applies_for_light_riders(self):
        visit = self.make_visit(self.make_customer(), TODAY, daily_km=10)
        self.assertEqual(visit.items.get().next_due_date, TODAY + days(60))

    def test_non_periodic_service_is_not_tracked(self):
        visit = self.make_visit(self.make_customer(), TODAY, services=[self.tyre])
        self.assertIsNone(visit.items.get().next_due_date)
        self.assertEqual(VisitItem.objects.open().count(), 0)

    def test_newer_visit_closes_older_item(self):
        customer = self.make_customer()
        first = self.make_visit(customer, TODAY - days(40))
        second = self.make_visit(customer, TODAY - days(5), bike=first.motorcycle)
        open_items = list(VisitItem.objects.open())
        self.assertEqual(open_items, [second.items.get()])


class ReminderFlowTests(Fixtures):
    def test_prepare_assigns_by_group_and_is_idempotent(self):
        # آزمایش گروه کنترل (پیش‌فرض خاموش است؛ مدیر می‌تواند روشنش کند)
        self.shop.experiment_enabled = True
        self.shop.save()
        test_c = self.make_customer("09120000001", Customer.GROUP_TEST)
        ctrl_c = self.make_customer("09120000002", Customer.GROUP_CONTROL)
        no_c = self.make_customer("09120000003", consent=False)
        future_c = self.make_customer("09120000004")
        for c in (test_c, ctrl_c, no_c):
            self.make_visit(c, TODAY - days(30))  # due at day 30 (1500/50)
        self.make_visit(future_c, TODAY - days(1))  # due in 29 days

        self.assertEqual(services.prepare_reminders(TODAY), 2)
        self.assertEqual(services.prepare_reminders(TODAY), 0)
        self.assertEqual(Reminder.objects.get(customer=test_c).status, Reminder.STATUS_PENDING)
        self.assertEqual(Reminder.objects.get(customer=ctrl_c).status, Reminder.STATUS_HOLDOUT)
        self.assertFalse(Reminder.objects.filter(customer__in=[no_c, future_c]).exists())

    def test_experiment_off_sends_to_everyone(self):
        self.shop.experiment_enabled = False
        self.shop.save()
        ctrl_c = self.make_customer(group=Customer.GROUP_CONTROL)
        self.make_visit(ctrl_c, TODAY - days(30))
        services.prepare_reminders(TODAY)
        self.assertEqual(Reminder.objects.get().status, Reminder.STATUS_PENDING)

    def test_message_uses_template(self):
        self.shop.phone = "021-123"
        self.shop.save()
        self.make_visit(self.make_customer(), TODAY - days(30))
        services.prepare_reminders(TODAY)
        reminder = Reminder.objects.get()
        self.assertIn("علی", reminder.message)
        self.assertIn("تعویض روغن موتور", reminder.message)
        self.assertIn(reminder.code, reminder.message)
        self.assertIn("021123", reminder.message)  # بدون خط تیره؛ در متن فارسی برعکس دیده می‌شد

    def test_same_bike_services_share_one_message(self):
        chain = ServiceType.objects.get(name="روغن‌کاری و تنظیم زنجیر")
        self.make_visit(self.make_customer(), TODAY - days(30), services=[self.oil, chain])
        self.assertEqual(services.prepare_reminders(TODAY), 2)
        r1, r2 = Reminder.objects.all()
        self.assertEqual(r1.code, r2.code)
        self.assertIn("وقت روغن‌کاری و تنظیم زنجیر و تعویض روغن موتور برای هوندا", r1.message)
        self.assertEqual(len(services.pending_groups()), 1)
        services.mark_group_sent(r1, Reminder.CHANNEL_PHONE)
        self.assertEqual(Reminder.objects.filter(status="sent").count(), 2)

    def test_return_is_attributed_within_window(self):
        customer = self.make_customer()
        first = self.make_visit(customer, TODAY - days(30))
        services.prepare_reminders(TODAY)
        reminder = Reminder.objects.get()
        reminder.mark_sent(Reminder.CHANNEL_PHONE)

        back = Visit.objects.create(motorcycle=first.motorcycle, date=timezone.localdate(), km=11600)
        matched = services.attribute_return(back, code=reminder.code)
        reminder.refresh_from_db()
        self.assertEqual(matched, [reminder])
        self.assertEqual(reminder.returned_visit, back)
        self.assertTrue(reminder.returned_with_code)

    def test_report_compares_matured_groups(self):
        shop = self.shop
        now = timezone.localdate()
        for i, (group, returns) in enumerate([("test", True), ("test", False), ("control", False), ("control", False)]):
            c = self.make_customer(f"0912000001{i}", group)
            v = self.make_visit(c, now - days(60))
            r = Reminder.objects.create(
                visit_item=v.items.get(), customer=c, motorcycle=v.motorcycle, ab_group=group,
                code="123", status="sent" if group == "test" else "holdout",
            )
            Reminder.objects.filter(pk=r.pk).update(
                created_at=timezone.now() - days(shop.return_window_days + 5),
                sent_at=timezone.now() - days(shop.return_window_days + 5) if group == "test" else None,
            )
            if returns:
                r.refresh_from_db()
                r.returned_visit = self.make_visit(c, now - days(40), bike=v.motorcycle)
                r.save()
        test, control = services.experiment_report(now)
        self.assertEqual((test["matured"], test["matured_returned"], test["rate"]), (2, 1, 50))
        self.assertEqual((control["matured"], control["rate"]), (2, 0))


class SmsTests(Fixtures):
    @override_settings(SMS_BACKEND="kavenegar", KAVENEGAR_API_KEY="k", SMS_SENDER="1000")
    def test_kavenegar_success_and_failure(self):
        ok_body = io.BytesIO(json.dumps({"return": {"status": 200}}).encode())
        with mock.patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = ok_body
            self.assertEqual(sms.send_sms("09120000001", "سلام"), (True, ""))
            url = urlopen.call_args.args[0]
            self.assertIn("/v1/k/sms/send.json", url)

        bad_body = io.BytesIO(json.dumps({"return": {"status": 418, "message": "اعتبار کافی نیست"}}).encode())
        with mock.patch("urllib.request.urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = bad_body
            self.assertEqual(sms.send_sms("09120000001", "سلام"), (False, "اعتبار کافی نیست"))

    @override_settings(SMS_BACKEND="kavenegar", KAVENEGAR_API_KEY="k")
    def test_send_pending_marks_status(self):
        self.make_visit(self.make_customer(), TODAY - days(30))
        services.prepare_reminders(TODAY)
        with mock.patch("crm.sms.send", return_value=(True, "")) as send:
            # pending_reminders() checks open items relative to real data only, not dates
            self.assertEqual(services.send_pending_via_panel(), (1, 0))
        phone, text, kind, args = send.call_args.args
        self.assertEqual((kind, len(args), args[0], args[3]), ("reminder", 5, "علی", Reminder.objects.get().code))
        self.assertEqual(Reminder.objects.get().status, Reminder.STATUS_SENT)

    def test_console_backend_never_auto_sends(self):
        self.assertFalse(sms.auto_send_enabled())
        self.assertEqual(services.send_pending_via_panel(), (0, 0))


class ViewTests(Fixtures):
    def setUp(self):
        super().setUp()
        self.user = User.objects.create_superuser("javid", password="pass-12345")
        self.client.force_login(self.user)

    def post_visit(self, **overrides):
        data = {
            "phone": "۰۹۱۲۱۲۳۴۵۶۷",
            "first_name": "رضا",
            "last_name": "کریمی",
            "motorcycle": "new",
            "bike_model": "هوندا ۱۲۵",
            "plate": "۱۲۳-۴۵۶۷۸",
            "km": "۲۰٬۰۰۰",
            "daily_km": "",
            "services": [self.oil.pk],
            "total_price": "850,000",
            "date": jalali_str(timezone.localdate()),
            "sms_consent": "on",
        }
        data.update(overrides)
        return self.client.post(reverse("crm:visit_new"), data)

    def test_pages_require_login(self):
        self.client.logout()
        resp = self.client.get(reverse("crm:dashboard"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn(reverse("login"), resp["Location"])

    def test_all_pages_render(self):
        self.post_visit()
        customer = Customer.objects.get()
        for name, args in [
            ("crm:dashboard", []), ("crm:visit_new", []), ("crm:customer_list", []),
            ("crm:customer_detail", [customer.pk]), ("crm:due_list", []), ("crm:report", []),
        ]:
            resp = self.client.get(reverse(name, args=args))
            self.assertEqual(resp.status_code, 200, name)
        self.assertEqual(self.client.get(reverse("admin:index")).status_code, 200)

    def test_quick_visit_creates_everything(self):
        resp = self.post_visit()
        customer = Customer.objects.get()
        self.assertRedirects(resp, reverse("crm:customer_detail", args=[customer.pk]))
        self.assertEqual(customer.phone, "09121234567")
        bike = customer.motorcycles.get()
        self.assertEqual((bike.plate, bike.current_km), ("123-45678", 20000))
        visit = bike.visits.get()
        self.assertEqual(visit.total_price, 850000)
        self.assertEqual(visit.items.get().service_type, self.oil)

    def test_second_visit_reuses_bike_and_learns_daily_km(self):
        self.post_visit(date=jalali_str(timezone.localdate() - days(20)))
        bike = Motorcycle.objects.get()
        resp = self.post_visit(motorcycle=str(bike.pk), km="21000", first_name="")
        self.assertEqual(resp.status_code, 302)
        bike.refresh_from_db()
        self.assertEqual(Motorcycle.objects.count(), 1)
        self.assertEqual(bike.daily_km, 50)  # 1000 km in 20 days
        self.assertEqual(Customer.objects.get().first_name, "رضا")  # blank does not erase

    def test_unrealistic_km_jump_does_not_change_daily_km(self):
        self.post_visit(date=jalali_str(timezone.localdate() - days(10)), daily_km="40")
        bike = Motorcycle.objects.get()
        self.post_visit(motorcycle=str(bike.pk), km="200000")  # typo: 180000 km in 10 days
        bike.refresh_from_db()
        self.assertEqual(bike.daily_km, 40)

    def test_bike_of_other_customer_is_rejected(self):
        other = self.make_visit(self.make_customer("09129999999"), TODAY).motorcycle
        resp = self.post_visit(motorcycle=str(other.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Visit.objects.count(), 1)

    def test_validation_errors(self):
        resp = self.post_visit(phone="123", services=[], date="1405/13/40")
        form = resp.context["form"]
        self.assertIn("phone", form.errors)
        self.assertIn("services", form.errors)
        self.assertIn("date", form.errors)

    def test_lookup_api(self):
        self.post_visit()
        data = self.client.get(reverse("crm:customer_lookup"), {"phone": "9121234567"}).json()
        self.assertTrue(data["found"])
        self.assertEqual(data["first_name"], "رضا")
        self.assertEqual(len(data["motorcycles"]), 1)
        self.assertFalse(self.client.get(reverse("crm:customer_lookup"), {"phone": "09120000000"}).json()["found"])

    def test_mark_sent_from_phone(self):
        c = self.make_customer()
        self.make_visit(c, timezone.localdate() - days(30))
        services.prepare_reminders()
        reminder = Reminder.objects.get()
        resp = self.client.post(
            reverse("crm:reminder_mark_sent", args=[reminder.pk]), HTTP_X_REQUESTED_WITH="fetch"
        )
        self.assertEqual(resp.json(), {"ok": True})
        reminder.refresh_from_db()
        self.assertEqual((reminder.status, reminder.channel), ("sent", "phone"))
        page = self.client.get(reverse("crm:due_list")).content.decode()
        self.assertIn("ارسال شد", page)

    def test_search_single_result_redirects(self):
        self.post_visit()
        resp = self.client.get(reverse("crm:customer_list"), {"q": "کریمی"})
        self.assertEqual(resp.status_code, 302)


class JobCardTests(Fixtures):
    def setUp(self):
        super().setUp()
        from decimal import Decimal

        from .models import Part, StockMove, Technician

        self.Decimal = Decimal
        self.user = User.objects.create_superuser("javid2", password="pass-12345")
        self.client.force_login(self.user)
        self.oil.default_price = 150000
        self.oil.save()
        self.tech = Technician.objects.create(name="رضا", commission_percent=20)
        self.part = Part.objects.create(name="روغن ۱ لیتری", buy_price=200000, sell_price=260000)
        StockMove.objects.create(part=self.part, qty=10, kind=StockMove.KIND_PURCHASE, unit_cost=200000)

    def intake(self, **extra):
        data = {
            "phone": "09121112233", "first_name": "مهدی", "motorcycle": "new",
            "bike_model": "باجاج", "km": "15000", "date": jalali_str(timezone.localdate()),
            "complaint": "صدای زنجیر", "services": [self.oil.pk], "technician": self.tech.pk,
            "checklist": ["آینه‌ها", "بوق"], "sms_consent": "on",
        }
        data.update(extra)
        resp = self.client.post(reverse("crm:job_new"), data)
        job = Visit.objects.latest("id")
        self.assertRedirects(resp, reverse("crm:job_detail", args=[job.pk]))
        return job

    def test_intake_creates_open_job_with_tariff_line(self):
        job = self.intake()
        self.assertEqual(job.status, Visit.STATUS_RECEIVED)
        self.assertEqual(job.intake_checklist, ["آینه‌ها", "بوق"])
        self.assertEqual(job.technician, self.tech)
        line = job.lines.get()
        self.assertEqual((line.kind, line.unit_price), ("labor", 150000))
        self.assertEqual(job.total_price, 150000)
        self.assertEqual(job.items.get().service_type, self.oil)  # periodic tracking
        self.assertEqual(self.client.get(reverse("crm:job_detail", args=[job.pk])).status_code, 200)

    def test_part_line_moves_stock_and_delete_restores(self):
        job = self.intake()
        url = reverse("crm:job_line_add", args=[job.pk])
        self.client.post(url, {"kind": "part", "part": self.part.pk, "qty": "۲"})
        line = job.lines.get(kind="part")
        self.assertEqual((line.unit_price, line.unit_cost, line.description), (260000, 200000, "روغن ۱ لیتری"))
        from .services import parts_with_stock

        self.assertEqual(parts_with_stock().get(pk=self.part.pk).stock, 8)
        job.refresh_from_db()
        self.assertEqual(job.total_price, 150000 + 520000)
        self.client.post(reverse("crm:job_line_delete", args=[job.pk, line.pk]))
        self.assertEqual(parts_with_stock().get(pk=self.part.pk).stock, 10)
        job.refresh_from_db()
        self.assertEqual(job.total_price, 150000)

    def test_free_text_line_requires_description(self):
        job = self.intake()
        self.client.post(reverse("crm:job_line_add", args=[job.pk]), {"kind": "other", "unit_price": "1000"})
        self.assertEqual(job.lines.count(), 1)
        self.client.post(reverse("crm:job_line_add", args=[job.pk]), {"kind": "other", "description": "جوشکاری", "unit_price": "۸۰٬۰۰۰"})
        self.assertEqual(job.lines.get(kind="other").unit_price, 80000)

    def test_payment_balance_and_debtors(self):
        job = self.intake(discount="0")
        self.client.post(reverse("crm:job_status", args=[job.pk]), {"status": "delivered"})
        job.refresh_from_db()
        self.assertIsNotNone(job.delivered_at)
        self.client.post(reverse("crm:job_payment_add", args=[job.pk]), {"amount": "100,000", "method": "cash"})
        self.assertEqual(job.balance, 50000)
        self.assertEqual(job.customer.balance(), 50000)
        page = self.client.get(reverse("crm:debtors")).content.decode()
        self.assertIn("مهدی", page)
        self.assertIn("۵۰٬۰۰۰", page)
        self.client.post(reverse("crm:job_payment_add", args=[job.pk]), {"amount": "50000", "method": "pos"})
        self.assertEqual(job.customer.balance(), 0)
        self.assertNotIn("مهدی", self.client.get(reverse("crm:debtors")).content.decode())

    def test_open_job_is_not_a_debt_yet(self):
        job = self.intake()
        self.assertEqual(job.customer.balance(), 0)

    def test_discount_via_update(self):
        job = self.intake()
        self.client.post(reverse("crm:job_update", args=[job.pk]), {"discount": "۲۰٬۰۰۰", "complaint": "x", "notes": "", "km": ""})
        job.refresh_from_db()
        self.assertEqual((job.discount, job.total_price), (20000, 130000))

    def test_cancel_removes_service_tracking(self):
        job = self.intake()
        self.client.post(reverse("crm:job_status", args=[job.pk]), {"status": "cancelled"})
        self.assertEqual(job.items.count(), 0)

    def test_public_page_and_approval_without_login(self):
        job = self.intake()
        self.client.post(reverse("crm:job_status", args=[job.pk]), {"status": "approval"})
        self.client.logout()
        url = reverse("crm:public_job", args=[job.token.hex])
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "هزینه را تأیید می‌کنم")
        self.client.post(reverse("crm:public_job_approve", args=[job.token.hex]), {"quote": job.quote_digest()})
        job.refresh_from_db()
        self.assertIsNotNone(job.approved_at)
        self.assertEqual(job.status, Visit.STATUS_IN_PROGRESS)
        self.assertEqual(self.client.get("/j/not-a-token/").status_code, 404)
        self.assertEqual(self.client.get(f"/j/{'0' * 32}/").status_code, 404)

    def test_estimate_sms_contains_link_and_total(self):
        job = self.intake()
        resp = self.client.get(reverse("crm:job_detail", args=[job.pk]))
        self.assertIn(job.token.hex, resp.context["estimate_sms"])
        self.assertIn("۱۵۰٬۰۰۰", resp.context["estimate_sms"])

    def test_monthly_report_and_commission(self):
        from .services import month_bounds, monthly_report

        job = self.intake()
        self.client.post(reverse("crm:job_line_add", args=[job.pk]), {"kind": "part", "part": self.part.pk, "qty": "1"})
        self.client.post(reverse("crm:job_status", args=[job.pk]), {"status": "delivered"})
        start, end, _ = month_bounds()
        r = monthly_report(start, end)
        self.assertEqual((r["jobs"], r["labor"], r["parts"]), (1, 150000, 260000))
        self.assertEqual(r["parts_profit"], 60000)
        self.assertEqual(r["technicians"][0]["commission"], 30000)
        self.assertEqual(self.client.get(reverse("crm:report")).status_code, 200)
        self.assertEqual(self.client.get(reverse("crm:report"), {"m": "-1"}).status_code, 200)

    def test_quick_visit_records_payment(self):
        resp = self.client.post(reverse("crm:visit_new"), {
            "phone": "09124445566", "motorcycle": "new", "services": [self.oil.pk],
            "date": jalali_str(timezone.localdate()), "paid": "on", "pay_method": "pos",
        })
        self.assertEqual(resp.status_code, 302)
        job = Visit.objects.get()
        self.assertEqual((job.status, job.total_price, job.balance), ("delivered", 150000, 0))
        self.assertEqual(job.payments.get().method, "pos")

    def test_quick_visit_unpaid_total_override_becomes_debt(self):
        self.client.post(reverse("crm:visit_new"), {
            "phone": "09124445566", "motorcycle": "new", "services": [self.oil.pk],
            "date": jalali_str(timezone.localdate()), "total_price": "120000",
        })
        job = Visit.objects.get()
        self.assertEqual((job.discount, job.total_price), (30000, 120000))
        self.assertEqual(job.customer.balance(), 120000)

    def test_inventory_pages(self):
        resp = self.client.post(reverse("crm:part_new"), {
            "name": "لنت جلو", "fits": "هوندا", "unit": "عدد", "buy_price": "90000",
            "sell_price": "130000", "min_stock": "2", "initial_stock": "۳", "is_active": "on",
        })
        from .models import Part
        from .services import low_stock_parts, parts_with_stock

        part = Part.objects.get(name="لنت جلو")
        self.assertRedirects(resp, reverse("crm:part_detail", args=[part.pk]))
        self.assertEqual(parts_with_stock().get(pk=part.pk).stock, 3)
        self.client.post(reverse("crm:part_detail", args=[part.pk]), {"in-qty": "5", "in-unit_cost": "95000"})
        part.refresh_from_db()
        self.assertEqual((parts_with_stock().get(pk=part.pk).stock, part.buy_price), (8, 95000))
        self.client.post(reverse("crm:part_detail", args=[part.pk]), {"adj-counted": "1"})
        self.assertEqual(parts_with_stock().get(pk=part.pk).stock, 1)
        self.assertIn(part.pk, [p.pk for p in low_stock_parts()])
        for name in ("crm:parts_list", "crm:more", "crm:jobs_board", "crm:debtors"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("crm:parts_list"), {"low": "1"}).status_code, 200)
