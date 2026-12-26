"""تست‌های نسخه ۳: حسابداری، انبار، فروش مستقیم، عکس، رسید، کار پیشنهادی، نوبت و جستجو."""
import datetime
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import accounting, forms, services
from .models import (
    ActivityLog, Appointment, CashClosing, CashMove, Customer, Expense, ExpenseCategory, JobLine, JobPhoto, Motorcycle, Part,
    Payment, PurchaseInvoice, Recommendation, Sale, ServiceType, ShopSettings, StockMove, Supplier,
    SupplierPayment, Technician, Visit,
)
from .templatetags.crm_tags import money
from .utils import jalali_str

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


def stock(part):
    return services.parts_with_stock().get(pk=part.pk).stock


class Base(TestCase):
    def setUp(self):
        self.user = User.objects.create_superuser("javid", password="pass-12345")
        self.client.force_login(self.user)
        self.today = timezone.localdate()
        self.jtoday = jalali_str(self.today)
        self.oil = ServiceType.objects.get(name="تعویض روغن موتور")
        self.oil.default_price = 200000
        self.oil.save()
        self.part = Part.objects.create(name="روغن ۱ لیتری", code="1001", buy_price=300000, sell_price=400000, min_stock=3)
        self.pad = Part.objects.create(name="لنت جلو", code="2001", buy_price=150000, sell_price=220000)
        self.customer = Customer.objects.create(phone="09121234567", first_name="علی", last_name="رضایی")
        self.bike = Motorcycle.objects.create(customer=self.customer, model="هوندا", plate="123-45678")

    def job(self, status=Visit.STATUS_RECEIVED, tech=None):
        visit = Visit.objects.create(motorcycle=self.bike, date=self.today, km=1000, status=status, technician=tech)
        JobLine.objects.create(visit=visit, kind="labor", service_type=self.oil, description="تعویض روغن", unit_price=200000)
        visit.recalc()
        return visit


class PurchaseTests(Base):
    def test_multi_line_purchase_on_credit_and_supplier_balance(self):
        supplier = Supplier.objects.create(name="برادران رضایی")
        resp = self.client.post(reverse("crm:purchase_new"), {
            "supplier": supplier.pk, "date": self.jtoday, "number": "۱۲۳", "account": "cash", "paid": "",
            "line_part": [self.part.pk, self.pad.pk, ""], "line_desc": ["", "", ""],
            "line_qty": ["۱۰", "2", ""], "line_price": ["۳۱۰٬۰۰۰", "", ""],
        })
        invoice = PurchaseInvoice.objects.get()
        self.assertRedirects(resp, reverse("crm:purchase_detail", args=[invoice.pk]))
        self.assertEqual(invoice.total, 10 * 310000 + 2 * 150000)
        self.assertEqual((stock(self.part), stock(self.pad)), (10, 2))
        self.part.refresh_from_db()
        self.assertEqual(self.part.buy_price, 310000)  # آخرین قیمت خرید
        self.assertEqual(supplier.balance(), 3400000)  # نسیه
        self.client.post(reverse("crm:supplier_detail", args=[supplier.pk]), {
            "pay-amount": "1,000,000", "pay-date": self.jtoday, "pay-account": "bank",
        })
        self.assertEqual(supplier.balance(), 2400000)
        self.assertEqual(accounting.payables_total(), 2400000)
        self.assertEqual(accounting.balances()["bank"], -1000000)
        # حذف فاکتور، موجودی را برمی‌گرداند
        self.client.post(reverse("crm:purchase_delete", args=[invoice.pk]))
        self.assertEqual((stock(self.part), stock(self.pad)), (0, 0))

    def test_supplier_totals_use_three_queries_and_do_not_multiply_payments(self):
        for i in range(6):
            supplier = Supplier.objects.create(name=f"فروشنده {i}")
            for _ in range(2):
                invoice = PurchaseInvoice.objects.create(supplier=supplier)
                invoice.lines.create(part=self.pad, unit_cost=200000, qty=Decimal("1.50"))
            if i:
                for amount in (100000, 50000):
                    SupplierPayment.objects.create(supplier=supplier, amount=amount)
        with self.assertNumQueries(3):
            rows = accounting.supplier_rows()
        self.assertEqual(len(rows), 6)
        self.assertEqual((rows[0]["paid"], rows[0]["balance"]), (0, 600000))
        for row in rows[1:]:
            self.assertEqual((row["bought"], row["paid"], row["balance"]), (600000, 150000, 450000))

    def test_cash_purchase_without_supplier_is_paid_in_full(self):
        self.client.post(reverse("crm:purchase_new"), {
            "date": self.jtoday, "account": "cash",
            "line_part": [self.part.pk], "line_desc": [""], "line_qty": ["2"], "line_price": [""],
        })
        invoice = PurchaseInvoice.objects.get()
        self.assertEqual(invoice.paid, 600000)
        self.assertEqual(accounting.balances()["cash"], -600000)

    def test_credit_purchase_requires_supplier_and_parts(self):
        resp = self.client.post(reverse("crm:purchase_new"), {
            "date": self.jtoday, "account": "cash", "paid": "100",
            "line_part": [self.part.pk], "line_desc": [""], "line_qty": ["2"], "line_price": [""],
        })
        self.assertContains(resp, "فروشنده را انتخاب کنید")
        resp = self.client.post(reverse("crm:purchase_new"), {"date": self.jtoday, "account": "cash"})
        self.assertContains(resp, "حداقل یک ردیف")
        self.assertFalse(PurchaseInvoice.objects.exists())

    def test_single_part_purchase_from_part_page(self):
        supplier = Supplier.objects.create(name="امین")
        self.client.post(reverse("crm:part_detail", args=[self.part.pk]), {
            "in-qty": "4", "in-unit_cost": "320000", "in-supplier": supplier.pk, "in-account": "cash",
        })
        self.assertEqual(stock(self.part), 4)
        self.assertEqual(supplier.balance(), 1280000)  # تیک «پرداخت شد» نخورده → نسیه

    def test_shopping_list_and_prefilled_purchase(self):
        rows = services.shopping_list()
        self.assertEqual([r["part"] for r in rows], [self.part])
        self.assertEqual(rows[0]["suggest"], 6)
        self.assertIn("روغن ۱ لیتری: ۶ عدد", services.shopping_list_text(rows))
        self.assertEqual(self.client.get(reverse("crm:shopping")).status_code, 200)
        resp = self.client.get(reverse("crm:purchase_new"), {"from": "shopping"})
        self.assertEqual(resp.context["prefill"], [{"part": self.part.pk, "qty": "6"}])


class SaleTests(Base):
    def test_counter_sale_moves_stock_money_and_can_be_deleted(self):
        StockMove.objects.create(part=self.part, qty=5, kind="purchase", unit_cost=300000)
        resp = self.client.post(reverse("crm:sale_new"), {
            "phone": "۰۹۱۲۹۹۹۸۸۷۷", "name": "حسن کریمی", "date": self.jtoday, "discount": "20,000",
            "method": "pos",
            "line_part": [self.part.pk, ""], "line_desc": ["", "روغن‌کاری زنجیر"],
            "line_qty": ["2", ""], "line_price": ["", "50000"],
        })
        sale = Sale.objects.get()
        self.assertRedirects(resp, reverse("crm:sale_detail", args=[sale.pk]))
        self.assertEqual((sale.subtotal, sale.grand_total, sale.cost), (850000, 830000, 600000))
        self.assertEqual(stock(self.part), 3)
        self.assertEqual(sale.customer.full_name, "حسن کریمی")
        self.assertEqual(accounting.balances()["bank"], 830000)
        start, end, _ = services.month_bounds()
        self.assertEqual(accounting.sales_summary(start, end)["profit"], 230000)
        self.client.post(reverse("crm:sale_delete", args=[sale.pk]))
        self.assertEqual(stock(self.part), 5)
        self.assertEqual(accounting.balances()["bank"], 0)

    def test_sale_needs_a_line(self):
        resp = self.client.post(reverse("crm:sale_new"), {"date": self.jtoday, "method": "cash"})
        self.assertContains(resp, "حداقل یک ردیف")


class MoneyTests(Base):
    def test_cashbook_balances_expenses_and_transfers(self):
        shop = ShopSettings.load()
        shop.opening_cash, shop.opening_bank = 1000000, 5000000
        shop.save()
        visit = self.job(Visit.STATUS_DELIVERED)
        Payment.objects.create(visit=visit, amount=150000, method="cash")
        Payment.objects.create(visit=visit, amount=50000, method="transfer")
        self.client.post(reverse("crm:expenses"), {
            "category": ExpenseCategory.objects.get(name="اجاره").pk, "amount": "۳۰۰٬۰۰۰",
            "date": self.jtoday, "account": "cash",
        })
        self.client.post(reverse("crm:money"), {
            "mv-kind": "to_bank", "mv-amount": "500000", "mv-date": self.jtoday, "mv-account": "cash",
        })
        self.assertEqual(accounting.balances(), {"cash": 1000000 + 150000 - 300000 - 500000, "bank": 5000000 + 50000 + 500000})
        start, end, _ = services.month_bounds()
        book = accounting.cashbook(start, end, "cash")
        self.assertEqual((book["opening"], book["total_in"], book["total_out"], book["closing"]), (1000000, 150000, 800000, 350000))
        self.assertEqual(book["rows"][0].balance, 350000)  # جدیدترین بالا
        today = accounting.day_summary()
        self.assertEqual((today["in"], today["out"]), (700000, 800000))
        for url in ("crm:money", "crm:expenses"):
            self.assertEqual(self.client.get(reverse(url)).status_code, 200)
        self.assertEqual(self.client.get(reverse("crm:money"), {"acc": "bank", "m": "-1"}).status_code, 200)
        move = CashMove.objects.get()
        self.client.post(reverse("crm:cashmove_delete", args=[move.pk]))
        self.assertEqual(accounting.balances()["bank"], 5050000)

    def test_profit_and_loss(self):
        visit = self.job()
        JobLine.objects.create(visit=visit, kind="part", part=self.part, description="روغن", qty=1, unit_price=400000, unit_cost=300000)
        visit.recalc()
        visit.set_status(Visit.STATUS_DELIVERED)
        Expense.objects.create(category=ExpenseCategory.objects.get(name="اجاره"), amount=100000)
        start, end, _ = services.month_bounds()
        pnl = accounting.profit_and_loss(services.monthly_report(start, end))
        self.assertEqual((pnl["revenue"], pnl["cogs"], pnl["gross"], pnl["expense_total"], pnl["net"]),
                         (600000, 300000, 300000, 100000, 200000))
        page = self.client.get(reverse("crm:report"))
        self.assertContains(page, "صورت سود و زیان")
        self.assertContains(page, "۲۰۰٬۰۰۰")

    def test_technician_commission_and_payouts(self):
        tech = Technician.objects.create(name="رضا", commission_percent=20)
        self.job(Visit.STATUS_DELIVERED, tech=tech)
        self.job(Visit.STATUS_IN_PROGRESS, tech=tech)  # هنوز تحویل نشده → پورسانت ندارد
        self.client.post(reverse("crm:technicians"), {
            "technician": tech.pk, "amount": "15000", "date": self.jtoday, "account": "cash", "note": "مساعده",
        })
        row = accounting.technician_accounts()[0]
        self.assertEqual((row["earned"], row["paid"], row["balance"]), (40000, 15000, 25000))
        self.assertEqual(Expense.objects.get().category.name, "حقوق و پورسانت تعمیرکار")
        self.assertEqual(self.client.get(reverse("crm:technicians")).status_code, 200)

    def test_negative_money_keeps_minus_on_the_left(self):
        self.assertEqual(money(-1500), "⁦−۱٬۵۰۰⁩")
        self.assertEqual(money(1500), "۱٬۵۰۰")


class PhotoReceiptTests(Base):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def test_photo_upload_validation_and_delete(self):
        visit = self.job()
        with override_settings(MEDIA_ROOT=self.media):
            self.client.post(reverse("crm:job_photo_add", args=[visit.pk]), {
                "stage": "before",
                "photos": [SimpleUploadedFile("a.png", PNG, "image/png"), SimpleUploadedFile("x.png", b"not an image", "image/png")],
            })
            photo = JobPhoto.objects.get()
            self.assertTrue(photo.image.name.endswith(".png"))
            self.assertTrue(photo.image.storage.exists(photo.image.name))
            public = self.client.get(reverse("crm:public_job", args=[visit.token.hex]))
            image_url = reverse("crm:public_image", args=[visit.token, photo.pk])
            self.assertContains(public, image_url)
            self.assertNotContains(public, photo.image.url)
            guest = Client()
            self.assertEqual(guest.get(photo.image.url).status_code, 404)
            self.assertEqual(guest.get(reverse("crm:public_image", args=[self.job().token, photo.pk])).status_code, 404)
            self.assertEqual(b"".join(guest.get(image_url).streaming_content), PNG)
            self.assertEqual(b"".join(self.client.get(photo.image.url).streaming_content), PNG)
            self.client.post(reverse("crm:job_photo_delete", args=[visit.pk, photo.pk]))
            self.assertFalse(photo.image.storage.exists(photo.image.name))

    def test_receipt_has_qr_and_public_link(self):
        visit = self.job()
        page = self.client.get(reverse("crm:job_receipt", args=[visit.pk]))
        self.assertContains(page, "<svg")
        self.assertContains(page, "رسید پذیرش")


class FollowUpTests(Base):
    def test_recommendation_flow(self):
        visit = self.job()
        self.client.post(reverse("crm:reco_add", args=[visit.pk]), {
            "reco-description": "لنت عقب نصفه است", "reco-estimate": "۲۰۰٬۰۰۰", "reco-after_days": "7",
        })
        reco = Recommendation.objects.get()
        self.assertEqual((reco.estimate, reco.follow_up), (200000, self.today + datetime.timedelta(days=7)))
        self.assertIn(reco, services.recommendations_due())  # یک هفته جلوتر هم دیده می‌شود
        page = self.client.get(reverse("crm:due_list"))
        self.assertContains(page, "لنت عقب نصفه است")
        self.assertIn("لنت عقب", services.recommendation_message(reco))
        self.client.post(reverse("crm:reco_update", args=[reco.pk]), {"action": "contacted"})
        reco.refresh_from_db()
        self.assertEqual(reco.follow_up, self.today + datetime.timedelta(days=30))
        self.client.post(reverse("crm:reco_update", args=[reco.pk]), {"action": "done"})
        self.assertNotIn(reco, list(services.recommendations_due(extra_days=60)))
        # کار پیشنهادی باز در کارت کار بعدی همان موتور یادآوری می‌شود
        reco.status = Recommendation.STATUS_OPEN
        reco.save()
        later = self.job()
        self.assertIn(reco, self.client.get(reverse("crm:job_detail", args=[later.pk])).context["open_recos"])

    def test_appointment_to_intake(self):
        tomorrow = self.today + datetime.timedelta(days=1)
        resp = self.client.post(reverse("crm:appointments"), {
            "phone": "09121234567", "date": jalali_str(tomorrow), "time": "۱۰:۳۰", "service": "تعویض روغن",
        })
        appt = Appointment.objects.get()
        self.assertRedirects(resp, reverse("crm:appointments") + f"?d={tomorrow.isoformat()}")
        self.assertEqual((appt.customer, appt.name, appt.time), (self.customer, "علی رضایی", datetime.time(10, 30)))
        self.assertIn("۱۰:۳۰", services.appointment_message(appt))
        page = self.client.get(reverse("crm:job_new"), {"appointment": appt.pk})
        self.assertEqual(page.context["form"].initial["phone"], "09121234567")
        resp = self.client.post(reverse("crm:job_new"), {
            "appointment": appt.pk, "phone": "09121234567", "motorcycle": str(self.bike.pk),
            "date": self.jtoday, "sms_consent": "on",
        })
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.STATUS_ARRIVED)
        self.assertEqual(appt.visit, Visit.objects.latest("id"))
        # نوبت در گذشته قبول نیست
        resp = self.client.post(reverse("crm:appointments"), {
            "phone": "09121234567", "date": jalali_str(self.today - datetime.timedelta(days=1)),
        })
        self.assertContains(resp, "گذشته")
        self.assertEqual(Appointment.objects.count(), 1)

    @override_settings(SMS_BACKEND="kavenegar")
    def test_ready_status_sends_sms_automatically(self):
        visit = self.job()
        with mock.patch("crm.sms.send", return_value=(True, "")) as send:
            self.client.post(reverse("crm:job_status", args=[visit.pk]), {"status": "ready"})
            self.assertEqual(send.call_count, 1)
            self.assertIn(visit.token.hex, send.call_args[0][1])
            self.client.post(reverse("crm:job_status", args=[visit.pk]), {"status": "ready"})
            self.assertEqual(send.call_count, 1)  # دوباره زدن همان وضعیت، پیامک تکراری نمی‌فرستد
        shop = ShopSettings.load()
        shop.auto_status_sms = False
        shop.save()
        visit2 = self.job()
        with mock.patch("crm.sms.send", return_value=(True, "")) as send:
            self.client.post(reverse("crm:job_status", args=[visit2.pk]), {"status": "ready"})
            send.assert_not_called()


class SearchAndPagesTests(Base):
    def test_search_redirects_on_single_hit(self):
        self.assertRedirects(self.client.get(reverse("crm:search"), {"q": "۰۹۱۲۱۲۳۴۵۶۷"}),
                             reverse("crm:customer_detail", args=[self.customer.pk]))
        visit = self.job()
        self.assertRedirects(self.client.get(reverse("crm:search"), {"q": f"#{visit.pk}"}),
                             reverse("crm:job_detail", args=[visit.pk]))
        self.assertRedirects(self.client.get(reverse("crm:search"), {"q": "لنت"}),
                             reverse("crm:part_detail", args=[self.pad.pk]))
        self.assertEqual(self.client.get(reverse("crm:search"), {"q": "هیچ‌چیز"}).status_code, 200)

    def test_all_new_pages_render(self):
        supplier = Supplier.objects.create(name="امین")
        visit = self.job()
        sale = Sale.objects.create()
        invoice = PurchaseInvoice.objects.create(supplier=supplier)
        SupplierPayment.objects.create(supplier=supplier, invoice=invoice, amount=1)
        self.part.category = "روغن و روانکار"
        self.part.save()
        for name, args in [
            ("crm:dashboard", []), ("crm:jobs_board", []), ("crm:job_detail", [visit.pk]),
            ("crm:appointments", []), ("crm:sales", []), ("crm:sale_new", []), ("crm:sale_detail", [sale.pk]),
            ("crm:suppliers", []), ("crm:supplier_detail", [supplier.pk]), ("crm:purchase_new", []),
            ("crm:purchase_detail", [invoice.pk]), ("crm:shopping", []), ("crm:money", []),
            ("crm:expenses", []), ("crm:technicians", []), ("crm:more", []), ("crm:parts_list", []),
            ("crm:part_new", []), ("crm:part_edit", [self.part.pk]), ("crm:report", []),
        ]:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)
        self.assertEqual(self.client.get(reverse("crm:parts_list"), {"cat": "روغن و روانکار"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("crm:appointments"), {"d": "bad-date"}).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin:crm_shopsettings_change", args=[1])).status_code, 200)
        self.client.logout()
        self.assertContains(self.client.get(reverse("login")), "پیستون")

    def test_part_delete_falls_back_to_deactivate_when_used(self):
        visit = self.job()
        JobLine.objects.create(visit=visit, kind="part", part=self.pad, description="لنت", qty=1, unit_price=1)
        self.client.post(reverse("crm:part_delete", args=[self.pad.pk]))
        self.pad.refresh_from_db()
        self.assertFalse(self.pad.is_active)
        unused = Part.objects.create(name="بی‌استفاده")
        self.client.post(reverse("crm:part_delete", args=[unused.pk]))
        self.assertFalse(Part.objects.filter(pk=unused.pk).exists())
        self.assertEqual(stock(self.part), Decimal(0))


class LaunchSafetyTests(Base):
    """کاربر غیرمدیر حساب‌ها را نمی‌بیند؛ رمز اشتباه پشت سر هم قفل می‌شود."""

    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        self.worker = User.objects.create_user("shagerd", password="pass-12345")

    def test_worker_cannot_see_money(self):
        self.client.force_login(self.worker)
        supplier = Supplier.objects.create(name="امین")
        invoice = PurchaseInvoice.objects.create(supplier=supplier)
        for name, args in [
            ("crm:money", []), ("crm:expenses", []), ("crm:technicians", []), ("crm:report", []),
            ("crm:suppliers", []), ("crm:supplier_detail", [supplier.pk]), ("crm:purchase_new", []),
            ("crm:purchase_detail", [invoice.pk]), ("crm:sales", []), ("crm:debtors", []),
        ]:
            self.assertRedirects(self.client.get(reverse(name, args=args)), reverse("crm:dashboard"), msg_prefix=name)
        # کار روزانه باز است
        for name in ("crm:dashboard", "crm:jobs_board", "crm:sale_new", "crm:parts_list", "crm:shopping"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        home = self.client.get(reverse("crm:dashboard")).content.decode()
        self.assertNotIn("موجودی صندوق", home)
        self.assertNotIn(reverse("crm:money"), home)
        parts = self.client.get(reverse("crm:parts_list")).content.decode()
        self.assertNotIn("قیمت خرید", parts)
        self.assertIsNone(self.client.get(reverse("crm:sale_new")).context["parts"][str(self.part.pk)]["buy"])
        # ثبت خرید از صفحه قطعه هم بسته است
        self.client.post(reverse("crm:part_detail", args=[self.part.pk]), {"in-qty": "5"})
        self.assertEqual(stock(self.part), 0)
        # مدیر همه‌چیز را می‌بیند
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("crm:dashboard")), "موجودی صندوق")

    def test_debtors_summary_and_links_are_owner_only(self):
        visit = self.job(status=Visit.STATUS_DELIVERED)
        debtors = reverse("crm:debtors")
        pages = [reverse("crm:dashboard"), reverse("crm:more"),
                 reverse("crm:customer_detail", args=[self.customer.pk])]
        self.assertContains(self.client.get(debtors), "جمع طلب از مشتریان")
        for path in pages:
            self.assertContains(self.client.get(path), debtors)
        self.client.force_login(self.worker)
        self.assertRedirects(self.client.get(debtors), reverse("crm:dashboard"))
        for path in pages:
            self.assertNotContains(self.client.get(path), debtors)
        self.assertEqual(self.client.get(reverse("crm:job_detail", args=[visit.pk])).status_code, 200)

    def test_login_locks_after_repeated_wrong_passwords(self):
        self.client.logout()
        url = reverse("login")
        for _ in range(5):
            resp = self.client.post(url, {"username": "shagerd", "password": "wrong"})
        self.assertContains(resp, "۱۵ دقیقه")
        # حتی رمز درست هم تا پایان قفل قبول نمی‌شود
        resp = self.client.post(url, {"username": "shagerd", "password": "pass-12345"})
        self.assertContains(resp, "۱۵ دقیقه")
        self.assertNotIn("_auth_user_id", self.client.session)
        from django.core.cache import cache

        cache.clear()
        resp = self.client.post(url, {"username": "shagerd", "password": "pass-12345"})
        self.assertRedirects(resp, reverse("crm:dashboard"))

    def test_http_mode_setting(self):
        import importlib
        import os

        from config import settings as cfg

        with mock.patch.dict(os.environ, {"DJANGO_DEBUG": "0", "DJANGO_SECRET_KEY": "x", "DJANGO_HTTPS": "0"}):
            importlib.reload(cfg)
            self.assertFalse(cfg.SESSION_COOKIE_SECURE)
            self.assertFalse(cfg.SECURE_SSL_REDIRECT)
        with mock.patch.dict(os.environ, {"DJANGO_DEBUG": "0", "DJANGO_SECRET_KEY": "x"}):
            importlib.reload(cfg)
            self.assertTrue(cfg.SESSION_COOKIE_SECURE)
            self.assertTrue(cfg.SECURE_SSL_REDIRECT)
        importlib.reload(cfg)


class ReviewFixTests(Base):
    def test_next_redirect_stays_on_site(self):
        visit = self.job()
        reco = Recommendation.objects.create(visit=visit, motorcycle=self.bike, description="x")
        resp = self.client.post(reverse("crm:reco_update", args=[reco.pk]), {"action": "done", "next": "https://evil.example/"})
        self.assertRedirects(resp, reverse("crm:due_list"))

    def test_persian_thousands_separator_in_quantity(self):
        self.client.post(reverse("crm:purchase_new"), {
            "date": self.jtoday, "account": "cash",
            "line_part": [self.part.pk], "line_desc": [""], "line_qty": ["۱٬۲۰۰"], "line_price": ["۱۰"],
        })
        self.assertEqual(stock(self.part), 1200)


class BikeCatalogTests(Base):
    def test_catalog_seeded_and_learns_new_models(self):
        from .models import BikeBrand

        sym = BikeBrand.objects.get(name="SYM")
        self.assertTrue(sym.models.filter(name="J200").exists())
        self.assertTrue(BikeBrand.objects.get(name="Honda").models.filter(name="ADV 150").exists())
        resp = self.client.post(reverse("crm:job_new"), {
            "phone": "09125556677", "motorcycle": "new", "bike_brand": "sym", "bike_model": "Cruisym 300",
            "date": self.jtoday, "sms_consent": "on",
        })
        bike = Motorcycle.objects.get(customer__phone="09125556677")
        self.assertEqual((bike.brand, bike.model, bike.title), ("sym", "Cruisym 300", "sym Cruisym 300"))
        # برند تکراری با حروف متفاوت دوباره ساخته نمی‌شود، ولی مدل تازه یاد گرفته می‌شود
        self.assertEqual(BikeBrand.objects.filter(name__iexact="sym").count(), 1)
        self.assertTrue(sym.models.filter(name="Cruisym 300").exists())
        # پرکاربردترین برند اول کاتالوگ می‌آید
        catalog = services.bike_catalog()
        self.assertEqual(catalog[0]["name"], "SYM")
        self.assertEqual(catalog[0]["models"][0], "Cruisym 300")
        page = self.client.get(reverse("crm:job_new"))
        self.assertContains(page, "bike-catalog")
        lookup = self.client.get(reverse("crm:customer_lookup"), {"phone": "09125556677"}).json()
        self.assertEqual(lookup["motorcycles"][0]["brand"], "sym")
        self.assertRedirects(self.client.get(reverse("crm:search"), {"q": "Cruisym"}),
                             reverse("crm:customer_detail", args=[bike.customer_id]))

    def test_split_brand_for_appointments(self):
        self.assertEqual(services.split_brand("Honda ADV 150"), ("Honda", "ADV 150"))
        self.assertEqual(services.split_brand("موتور قدیمی"), ("", "موتور قدیمی"))


class IranCatalogTests(Base):
    def test_iran_market_catalog(self):
        from .models import BikeBrand

        kavir = BikeBrand.objects.get(name="Kavir")
        self.assertTrue(kavir.is_iranian)
        self.assertTrue(kavir.models.filter(name="S2 150", is_active=True).exists())
        self.assertTrue(BikeBrand.objects.get(name="Honda").models.filter(name="Click 160").exists())
        self.assertTrue(BikeBrand.objects.get(name="SYM").models.filter(name="J200", is_active=True).exists())
        self.assertFalse(BikeBrand.objects.get(name="Kawasaki").is_active)  # در ایران رایج نیست
        names = [b["name"] for b in services.bike_catalog()]
        self.assertIn("رهرو", names)
        self.assertNotIn("Kawasaki", names)


class SettingsSectionTests(Base):
    def test_owner_settings_pages_and_saving(self):
        for name in ("crm:settings", "crm:settings_shop", "crm:settings_sms", "crm:settings_services",
                     "crm:settings_technicians", "crm:settings_expense_categories", "crm:settings_bikes",
                     "crm:settings_users", "crm:settings_password", "crm:settings_backup"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.client.post(reverse("crm:settings_shop"), {
            "name": "تعمیرگاه جاوید", "phone": "021-1234", "address": "تهران", "card_number": "۶۰۳۷۹۹۱۱۲۲۳۳۴۴۵۵",
            "card_owner": "جاوید", "opening_cash": "۱٬۰۰۰٬۰۰۰", "opening_bank": "", "receipt_note": "",
        })
        shop = ShopSettings.load()
        self.assertEqual((shop.card_number, shop.opening_cash, shop.opening_bank), ("6037991122334455", 1000000, 0))
        # تعرفه: قیمت عوض می‌شود و ردیف خالی آخر نادیده گرفته می‌شود
        page = self.client.get(reverse("crm:settings_services"))
        formset = page.context["formset"]
        data = {k: v for k, v in formset.management_form.initial.items()}
        data = {f"form-{k}": v for k, v in data.items()}
        for i, form in enumerate(formset.forms):
            inst = form.instance
            data.update({
                f"form-{i}-id": inst.pk or "", f"form-{i}-name": inst.name or "",
                f"form-{i}-default_price": str(inst.default_price or ""), f"form-{i}-interval_km": inst.interval_km or "",
                f"form-{i}-interval_days": inst.interval_days or "",
            })
            if inst.pk and inst.is_active:
                data[f"form-{i}-is_active"] = "on"
        oil_index = next(i for i, f in enumerate(formset.forms) if f.instance.pk == self.oil.pk)
        data[f"form-{oil_index}-default_price"] = "۳۰۰٬۰۰۰"
        resp = self.client.post(reverse("crm:settings_services"), data)
        self.assertRedirects(resp, reverse("crm:settings_services"))
        self.oil.refresh_from_db()
        self.assertEqual(self.oil.default_price, 300000)
        self.assertEqual(ServiceType.objects.filter(name="").count(), 0)

    def test_user_management(self):
        resp = self.client.post(reverse("crm:settings_users"), {
            "first_name": "رضا", "username": "Reza", "password": "motor-pass-2026", "role": "worker",
        })
        self.assertRedirects(resp, reverse("crm:settings_users"))
        reza = User.objects.get(username="reza")
        self.assertFalse(reza.is_staff)
        self.assertTrue(reza.check_password("motor-pass-2026"))
        self.client.post(reverse("crm:settings_user_action", args=[reza.pk]), {"action": "owner"})
        reza.refresh_from_db()
        self.assertTrue(reza.is_staff)
        self.client.post(reverse("crm:settings_user_action", args=[reza.pk]), {"action": "password", "password": "new-pass-9876"})
        reza.refresh_from_db()
        self.assertTrue(reza.check_password("new-pass-9876"))
        # مدیر نمی‌تواند خودش را شاگرد یا غیرفعال کند
        self.client.post(reverse("crm:settings_user_action", args=[self.user.pk]), {"action": "deactivate"})
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active and self.user.is_staff)
        # رمز ضعیف قبول نمی‌شود
        resp = self.client.post(reverse("crm:settings_users"), {"first_name": "x", "username": "x1", "password": "123", "role": "worker"})
        self.assertFalse(User.objects.filter(username="x1").exists())

    def test_worker_blocked_but_can_change_own_password(self):
        worker = User.objects.create_user("w", password="pass-12345-x")
        self.client.force_login(worker)
        self.assertRedirects(self.client.get(reverse("crm:settings")), reverse("crm:dashboard"))
        self.assertRedirects(self.client.get(reverse("crm:settings_backup") + "?download=1"), reverse("crm:dashboard"))
        resp = self.client.post(reverse("crm:settings_password"), {
            "old_password": "pass-12345-x", "new_password1": "brand-new-pass-77", "new_password2": "brand-new-pass-77",
        })
        self.assertRedirects(resp, reverse("crm:dashboard"))
        worker.refresh_from_db()
        self.assertTrue(worker.check_password("brand-new-pass-77"))

    def test_backup_download_is_sqlite(self):
        resp = self.client.get(reverse("crm:settings_backup"), {"download": "1"})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(b"".join(resp.streaming_content).startswith(b"SQLite format 3"))

    def test_customer_edit_and_checklist(self):
        resp = self.client.post(reverse("crm:customer_edit", args=[self.customer.pk]), {
            "c-first_name": "علی", "c-last_name": "رضایی‌نژاد", "c-phone": "۰۹۱۲۱۲۳۴۵۶۷", "c-sms_consent": "on", "c-notes": "",
            "b-TOTAL_FORMS": "1", "b-INITIAL_FORMS": "1", "b-MIN_NUM_FORMS": "0", "b-MAX_NUM_FORMS": "1000",
            "b-0-id": self.bike.pk, "b-0-customer": self.customer.pk, "b-0-brand": "SYM", "b-0-model": "J200",
            "b-0-plate": "۱۲۳-۴۵۶۷۸", "b-0-current_km": "۱۲٬۰۰۰", "b-0-daily_km": "",
        })
        self.assertRedirects(resp, reverse("crm:customer_detail", args=[self.customer.pk]))
        self.bike.refresh_from_db()
        self.customer.refresh_from_db()
        self.assertEqual((self.customer.last_name, self.bike.title, self.bike.current_km), ("رضایی‌نژاد", "SYM J200", 12000))
        checklist = services.setup_checklist()
        self.assertEqual(checklist["total"], 7)
        self.assertFalse(checklist["complete"])
        self.job()  # تا اولین کار ثبت نشده، داشبورد به‌جای راه‌اندازی، اولین پذیرش را نشان می‌دهد
        self.assertContains(self.client.get(reverse("crm:dashboard")), "راه‌اندازی برنامه")


# ---------------------------------------------------------------------------
# بستن صندوق، گزارش کارها، گارانتی و عکس رکوردها


class CashClosingTests(Base):
    def setUp(self):
        super().setUp()
        self.worker = User.objects.create_user("shagerd", password="pass-12345")
        self.visit = self.job()
        self.payment = Payment.objects.create(visit=self.visit, amount=300000, method="cash", date=self.today)

    def test_shortage_is_recorded_and_cash_book_matches_count(self):
        page = self.client.get(reverse("crm:cash_close"))
        self.assertEqual(page.context["expected"], 300000)
        resp = self.client.post(reverse("crm:cash_close"), {"counted": "۲۵۰٬۰۰۰", "note": "خرد"})
        self.assertRedirects(resp, reverse("crm:cash_close"))
        closing = CashClosing.objects.get()
        self.assertEqual((closing.expected, closing.counted, closing.difference), (300000, 250000, -50000))
        self.assertEqual(accounting.balances()["cash"], 250000)
        kinds = [e.kind for e in accounting.entries(self.today, self.today)]
        self.assertEqual(kinds[-1], "closing")
        start, end, _ = services.month_bounds()
        pnl = accounting.profit_and_loss(services.monthly_report(start, end))
        self.assertEqual(pnl["cash_diff"], -50000)
        self.assertContains(self.client.get(reverse("crm:cash_close")), "کسری")
        self.assertContains(self.client.get(reverse("crm:money")), "صندوق امروز بسته شد")
        # بستن دوباره همان روز: حالا برنامه و صندوق یکی‌اند
        self.client.post(reverse("crm:cash_close"), {"counted": "250000"})
        self.assertEqual(CashClosing.objects.first().difference, 0)
        self.assertTrue(ActivityLog.objects.filter(text__contains="بستن صندوق").exists())

    def test_worker_cannot_close_or_delete_payment_of_closed_day(self):
        self.client.post(reverse("crm:cash_close"), {"counted": "300000"})
        self.client.force_login(self.worker)
        self.assertRedirects(self.client.get(reverse("crm:cash_close")), reverse("crm:dashboard"))
        self.client.post(reverse("crm:job_payment_delete", args=[self.visit.pk, self.payment.pk]))
        self.assertTrue(Payment.objects.filter(pk=self.payment.pk).exists())
        self.client.force_login(self.user)
        self.client.post(reverse("crm:job_payment_delete", args=[self.visit.pk, self.payment.pk]))
        self.assertFalse(Payment.objects.filter(pk=self.payment.pk).exists())

    def test_counted_is_required(self):
        resp = self.client.post(reverse("crm:cash_close"), {"counted": ""})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(CashClosing.objects.exists())


class ActivityLogTests(Base):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        self.worker = User.objects.create_user("shagerd", password="pass-12345")

    def test_worker_sensitive_actions_are_flagged_for_owner(self):
        visit = self.job()
        payment = Payment.objects.create(visit=visit, amount=150000, method="cash", date=self.today)
        self.client.force_login(self.worker)
        self.client.post(reverse("crm:job_payment_delete", args=[visit.pk, payment.pk]))
        self.client.post(reverse("crm:job_update", args=[visit.pk]), {"discount": "۵۰٬۰۰۰", "km": "1000"})
        self.client.post(reverse("crm:job_line_add", args=[visit.pk]), {
            "kind": "part", "part": self.pad.pk, "qty": "1", "unit_price": "100000",
        })
        logs = ActivityLog.objects.filter(user=self.worker)
        texts = " | ".join(logs.values_list("text", flat=True))
        self.assertIn("حذف دریافت", texts)
        self.assertIn("تخفیف کار", texts)
        self.assertIn("کمتر از قیمت", texts)
        self.assertEqual(logs.filter(important=True).count(), 3)
        # شاگرد گزارش را نمی‌بیند
        self.assertRedirects(self.client.get(reverse("crm:activity")), reverse("crm:dashboard"))
        # مدیر می‌بیند، نشان جدید دارد و بعد از دیدن صفر می‌شود
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("crm:dashboard")), reverse("crm:activity"))
        page = self.client.get(reverse("crm:activity"), {"important": "1"})
        self.assertContains(page, "حذف دریافت")
        self.assertEqual(page.context["new_count"], 3)
        self.assertFalse(ActivityLog.objects.filter(important=True, seen=False).exists())
        job_page = self.client.get(reverse("crm:job_detail", args=[visit.pk]))
        self.assertContains(job_page, "چه کسی چه کرد")
        self.assertEqual(len(job_page.context["history"]), 3)

    def test_owner_actions_are_not_flagged(self):
        visit = self.job()
        payment = Payment.objects.create(visit=visit, amount=150000, method="cash", date=self.today)
        self.client.post(reverse("crm:job_payment_delete", args=[visit.pk, payment.pk]))
        entry = ActivityLog.objects.exclude(area="login").get()
        self.assertFalse(entry.important)
        self.assertEqual((entry.username, entry.amount, entry.visit), ("javid", 150000, visit))

    def test_login_and_lockout_are_logged(self):
        self.client.logout()
        url = reverse("login")
        self.client.post(url, {"username": "shagerd", "password": "pass-12345"})
        self.assertTrue(ActivityLog.objects.filter(area="login", user=self.worker, text="ورود به برنامه").exists())
        self.client.logout()
        for _ in range(5):
            self.client.post(url, {"username": "shagerd", "password": "wrong"})
        lock = ActivityLog.objects.get(important=True)
        self.assertIn("قفل شد", lock.text)
        self.assertEqual(lock.area, "login")

    def test_log_failure_never_breaks_the_action(self):
        visit = self.job()
        with mock.patch("crm.activity.ActivityLog.objects.create", side_effect=RuntimeError("disk full")), \
                self.assertLogs("crm.activity", level="ERROR"):
            self.client.post(reverse("crm:job_payment_add", args=[visit.pk]), {"amount": "100000", "method": "cash"})
        self.assertEqual(visit.payments.count(), 1)


class WarrantyTests(Base):
    def setUp(self):
        super().setUp()
        self.tech = Technician.objects.create(name="رضا", commission_percent=Decimal(30))
        self.original = self.job(tech=self.tech)
        self.original.set_status(Visit.STATUS_DELIVERED)

    def test_warranty_terms_and_free_comeback(self):
        info = self.original.warranty_info()
        self.assertEqual(info["until"], self.today + datetime.timedelta(days=30))
        self.assertEqual(info["km_until"], 2000)
        page = self.client.get(reverse("crm:job_detail", args=[self.original.pk]))
        self.assertContains(page, "گارانتی تعمیر")
        self.assertTrue(page.context["in_warranty"])
        resp = self.client.post(reverse("crm:job_comeback", args=[self.original.pk]), {
            "complaint": "دوباره صدا می‌دهد", "km": "۱٬۵۰۰",
        })
        comeback = Visit.objects.exclude(pk=self.original.pk).get()
        self.assertRedirects(resp, reverse("crm:job_detail", args=[comeback.pk]))
        self.assertEqual((comeback.warranty_of, comeback.warranty_covered, comeback.km), (self.original, True, 1500))
        self.assertEqual(comeback.technician, self.tech)
        JobLine.objects.create(visit=comeback, kind="labor", description="تنظیم زنجیر", unit_price=100000)
        JobLine.objects.create(visit=comeback, kind="part", part=self.pad, description="لنت", unit_price=220000, unit_cost=150000)
        comeback.recalc()
        comeback = Visit.objects.get(pk=comeback.pk)
        self.assertEqual((comeback.grand_total, comeback.balance, comeback.total_price), (0, 0, 0))
        self.assertEqual(comeback.warranty_waived, 320000)
        self.assertEqual(comeback.commission_labor, 0)
        comeback.set_status(Visit.STATUS_DELIVERED)
        start, end, _ = services.month_bounds()
        month = services.monthly_report(start, end)
        self.assertEqual(month["warranty"], 320000)
        self.assertEqual(month["revenue"], 200000)
        self.assertEqual(month["comebacks"]["count"], 1)
        self.assertEqual(month["comebacks"]["per_tech"][0]["tech"], self.tech)
        self.assertEqual(month["comebacks"]["cost"], 150000)
        tech_row = next(r for r in accounting.technician_accounts(start, end) if r["tech"] == self.tech)
        self.assertEqual(tech_row["earned"], 60000)  # فقط کار اول؛ برگشتی پورسانت ندارد
        self.assertContains(self.client.get(reverse("crm:report")), "برگشتی‌های گارانتی")
        public = self.client.get(reverse("crm:public_job", args=[comeback.token.hex]))
        self.assertContains(public, "رایگان")

    def test_comeback_after_km_limit_is_charged(self):
        self.client.post(reverse("crm:job_comeback", args=[self.original.pk]), {"km": "3000"})
        comeback = Visit.objects.exclude(pk=self.original.pk).get()
        self.assertFalse(comeback.warranty_covered)
        self.assertEqual(comeback.warranty_of, self.original)

    def test_new_intake_suggests_warranty_and_links(self):
        worker = User.objects.create_user("shagerd", password="pass-12345")
        self.client.force_login(worker)
        new = Visit.objects.create(motorcycle=self.bike, date=self.today, km=1200)
        page = self.client.get(reverse("crm:job_detail", args=[new.pk]))
        self.assertEqual(page.context["warranty_source"], self.original)
        self.assertContains(page, "هنوز در گارانتی")
        self.client.post(reverse("crm:job_warranty", args=[new.pk]), {"action": "link"})
        new.refresh_from_db()
        self.assertEqual((new.warranty_of, new.warranty_covered), (self.original, True))
        self.assertTrue(ActivityLog.objects.filter(visit=new, important=True).exists())
        self.client.post(reverse("crm:job_warranty", args=[new.pk]), {"action": "charge"})
        new.refresh_from_db()
        self.assertFalse(new.warranty_covered)
        self.client.post(reverse("crm:job_warranty", args=[new.pk]), {"action": "unlink"})
        new.refresh_from_db()
        self.assertIsNone(new.warranty_of)

    def test_no_warranty_when_disabled_or_expired(self):
        shop = ShopSettings.load()
        shop.warranty_days = 0
        shop.save()
        self.assertIsNone(self.original.warranty_info())
        shop.warranty_days = 30
        shop.save()
        Visit.objects.filter(pk=self.original.pk).update(delivered_at=timezone.now() - datetime.timedelta(days=40))
        self.original.refresh_from_db()
        self.assertFalse(self.original.in_warranty())
        new = Visit.objects.create(motorcycle=self.bike, date=self.today)
        self.assertIsNone(new.warranty_source())
        # برای یک کار، گارانتی جدا
        self.client.post(reverse("crm:job_update", args=[self.original.pk]), {"km": "1000", "warranty_days": "۹۰"})
        self.original.refresh_from_db()
        self.assertEqual(self.original.warranty_days, 90)
        self.assertTrue(self.original.in_warranty())

    def test_shop_warranty_settings(self):
        resp = self.client.post(reverse("crm:settings_shop"), {
            "name": "تعمیرگاه جاوید", "phone": "", "address": "", "card_number": "", "card_owner": "",
            "opening_cash": "", "opening_bank": "", "receipt_note": "",
            "warranty_days": "۶۰", "warranty_km": "۲٬۰۰۰", "warranty_note": "",
        })
        self.assertRedirects(resp, reverse("crm:settings_shop"))
        shop = ShopSettings.load()
        self.assertEqual((shop.warranty_days, shop.warranty_km), (60, 2000))


class RecordPhotoTests(Base):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.worker = User.objects.create_user("shagerd", password="pass-12345")

    def png(self, name="a.png"):
        return SimpleUploadedFile(name, PNG, "image/png")

    def test_purchase_photo_upload_replace_and_delete(self):
        with override_settings(MEDIA_ROOT=self.media):
            self.client.post(reverse("crm:purchase_new"), {
                "date": self.jtoday, "account": "cash", "paid": "",
                "line_part": [self.part.pk], "line_desc": [""], "line_qty": ["2"], "line_price": ["300000"],
                "photo": self.png(),
            })
            invoice = PurchaseInvoice.objects.get()
            first = invoice.photo.name
            self.assertTrue(first.startswith("purchases/") and invoice.photo.storage.exists(first))
            self.assertContains(self.client.get(reverse("crm:purchase_detail", args=[invoice.pk])), invoice.photo.url)
            url = reverse("crm:record_photo", args=["purchase", invoice.pk])
            self.client.post(url, {"photo": self.png("b.png")})
            invoice.refresh_from_db()
            self.assertNotEqual(invoice.photo.name, first)
            self.assertFalse(invoice.photo.storage.exists(first))
            self.client.post(url, {"photo": SimpleUploadedFile("x.png", b"not an image", "image/png")})
            invoice.refresh_from_db()
            self.assertTrue(invoice.photo)
            second = invoice.photo.name
            self.client.post(url, {"action": "delete"})
            invoice.refresh_from_db()
            self.assertFalse(invoice.photo)
            self.assertFalse(invoice.photo.storage.exists(second))

    def test_expense_photo_owner_only_and_part_photo_for_worker(self):
        cat = ExpenseCategory.objects.first()
        with override_settings(MEDIA_ROOT=self.media):
            self.client.post(reverse("crm:expenses"), {
                "category": cat.pk, "amount": "50000", "date": self.jtoday, "account": "cash", "photo": self.png(),
            })
            expense = Expense.objects.get()
            self.assertTrue(expense.photo.name.startswith("expenses/"))
            self.assertEqual(b"".join(self.client.get(expense.photo.url).streaming_content), PNG)
            self.client.force_login(self.worker)
            self.assertEqual(self.client.get(expense.photo.url).status_code, 404)
            resp = self.client.post(reverse("crm:record_photo", args=["expense", expense.pk]), {"action": "delete"})
            self.assertRedirects(resp, reverse("crm:dashboard"))
            expense.refresh_from_db()
            self.assertTrue(expense.photo)
            self.client.post(reverse("crm:record_photo", args=["part", self.part.pk]), {"photo": self.png()})
            self.part.refresh_from_db()
            name = self.part.photo.name
            self.assertTrue(name.startswith("parts/"))
            self.assertContains(self.client.get(reverse("crm:parts_list")), self.part.photo.url)
            self.assertEqual(self.client.post(reverse("crm:record_photo", args=["nope", 1])).status_code, 404)
            self.part.delete()
            from django.core.files.storage import default_storage

            self.assertFalse(default_storage.exists(name))

    def test_worker_part_form_hides_buy_price(self):
        self.client.force_login(self.worker)
        page = self.client.get(reverse("crm:part_edit", args=[self.part.pk]))
        self.assertNotIn("buy_price", page.context["form"].fields)
        self.client.post(reverse("crm:part_edit", args=[self.part.pk]), {
            "name": self.part.name, "unit": "عدد", "sell_price": "۳۹۰٬۰۰۰", "is_active": "on",
        })
        self.part.refresh_from_db()
        self.assertEqual((self.part.buy_price, self.part.sell_price), (300000, 390000))
        log = ActivityLog.objects.exclude(area="login").get(user=self.worker)
        self.assertTrue(log.important)
        self.assertIn("قیمت فروش", log.text)


# ---------------------------------------------------------------------------
# سایت معرفی (pistonlabs.ir) کنار خود برنامه (app.pistonlabs.ir)

_NO_PLATFORM = os.path.join(tempfile.gettempdir(), "piston-tests-no-platform")
SITE = dict(
    ALLOWED_HOSTS=["testserver", "pistonlabs.ir", "www.pistonlabs.ir", "app.pistonlabs.ir"],
    SITE_HOSTS=["pistonlabs.ir", "www.pistonlabs.ir"], APP_URL="https://app.pistonlabs.ir",
    # دیتابیس پلتفرم و تنظیمات سایتِ کامپیوتر توسعه‌دهنده نباید در آزمون‌ها خوانده شود
    PLATFORM_DB=os.path.join(_NO_PLATFORM, "db.sqlite3"), SITE_CONFIG_FILE=os.path.join(_NO_PLATFORM, "site.json"),
)


@override_settings(**SITE, SITE_CONTACT={"whatsapp": "989121234567", "instagram": "@pistonlabs", "phone": "", "email": ""})
class LandingSiteTests(TestCase):
    def test_landing_on_site_host(self):
        page = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(page.status_code, 200)
        self.assertTemplateUsed(page, "site/index.html")
        html = page.content.decode()
        for text in ("نرم‌افزار تعمیرگاه موتور", "آموزش‌های کوتاه", 'href="/pricing/"', "سؤال‌های رایج",
                     'href="/login/"', "https://wa.me/989121234567", "instagram.com/pistonlabs"):
            self.assertIn(text, html)
        self.assertNotIn("تعمیرگاه موتور جاوید", html)
        # نماد اعتماد (اینماد) در فوتر همه صفحه‌های سایت، با referrerpolicy که اینماد لازم دارد
        self.assertIn('href="https://trustseal.enamad.ir/?id=9296193&amp;Code=WRNGWqGe5tmELjfwJELlEoZ7FxDYeFK9"', html)
        self.assertIn('referrerpolicy="origin"', html)
        self.assertIn('id="sms"', html)
        self.assertContains(self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir"), "trustseal.enamad.ir")
        www = self.client.get("/", HTTP_HOST="www.pistonlabs.ir")  # یک آدرس برای گوگل: بدون www
        self.assertEqual((www.status_code, www["Location"]), (301, "http://pistonlabs.ir/"))
        robots = self.client.get("/robots.txt", HTTP_HOST="pistonlabs.ir")
        self.assertContains(robots, "Allow: /")
        self.assertContains(robots, "Disallow: /panel/")

    def test_homepage_trial_and_signup_follow_panel_settings(self):
        for signup_open, trial_days in [(True, 14), (True, 0), (False, 7)]:
            with self.subTest(signup_open=signup_open, trial_days=trial_days), mock.patch(
                "crm.views_site._billing_ctx", return_value={"signup_open": signup_open, "trial_days": trial_days},
            ):
                page = self.client.get("/", HTTP_HOST="pistonlabs.ir")
                if signup_open:
                    self.assertContains(page, 'href="/register/"')
                else:
                    self.assertNotContains(page, 'href="/register/"')
                    self.assertContains(page, "درخواست راه‌اندازی")
                if signup_open and trial_days:
                    self.assertContains(page, "شروع رایگان ۱۴ روزه")
                    self.assertContains(page, "۱۴ روز فرصت دارید")
                else:
                    self.assertNotContains(page, "شروع رایگان")
                    self.assertNotContains(page, "رایگان امتحان کنید")

    def test_homepage_preview_and_video_fallback(self):
        html = self.client.get("/", HTTP_HOST="pistonlabs.ir").content.decode()
        self.assertIn('href="#learn" data-watch', html)
        self.assertIn('id="learn"', html)
        self.assertIn("site/video/3-1-paziresh", html)
        # تصویر اصلی خود برنامه روی گوشی است، نه عکس آماده
        self.assertRegex(html, r"site/img/hero-dashboard(?:\.[a-f0-9]+)?\.webp")
        self.assertNotIn("site/img/workshop", html)
        self.assertNotIn("site/img/garage", html)
        self.assertIn('fetchpriority="high"', html)
        screens = re.findall(r'data-screen="([^"]+)"', html)
        self.assertEqual(set(screens), {"job", "close", "booking"})
        self.assertIn('class="job-sample" href="#tour" data-screen="job"', html)
        for key in screens:
            self.assertIn(f'id="tab-{key}"', html)
            self.assertIn(f'id="panel-{key}"', html)
        for url in re.findall(r'(?:srcset|src)="(https?://[^"]+)"', html):
            self.assertTrue(url.startswith("https://trustseal.enamad.ir/"), url)
        self.assertNotContains(self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir"), "site/img/workshop")

    def test_homepage_sms_samples_are_the_approved_formal_texts(self):
        from . import sms

        page = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        html = page.content.decode()
        self.assertNotIn("سلام علی", html)  # پیامک رسمی است: «آقای علی جعفری»، نه اسم کوچک
        self.assertEqual(html.count("سلام آقای علی جعفری"), 3)
        for (_tag, _at, shown), kind in zip(page.context["sms_samples"], ("intake", "ready", "reminder")):
            plain = re.sub(r"<[^>]+>", "", shown.replace("<br>", "\n"))
            pattern = re.escape(sms.pattern_text(kind))
            self.assertRegex(plain, "^" + re.sub(r"\\\{\d+\\\}", ".+?", pattern) + "$")
        self.assertIn('<bdi class="lnk" dir="ltr">', html)

    def test_homepage_shows_new_features_and_app(self):
        html = self.client.get("/", HTTP_HOST="pistonlabs.ir").content.decode()
        for text in ("نوبت آنلاین", "اسکن با دوربین", "پکیج آماده", "یادداشت صوتی", "خلاصهٔ شب", 'id="app"', 'href="/app/"'):
            self.assertIn(text, html)
        for img in re.findall(r"site/img/[\w.-]+", html):  # هیچ عکسی جا نمانده باشد
            self.assertIsNotNone(finders.find(re.sub(r"\.[0-9a-f]{12}(?=\.)", "", img)), img)
        self.assertNotIn('id="price"', html)  # بدون پلن، بخش قیمت نیست

    def test_other_paths_on_site_go_to_app(self):
        # ورود مرکزی روی خود سایت است؛ بقیه آدرس‌ها (لینک مشتری در پیامک‌های قدیمی) مال تعمیرگاه اصلی
        self.assertTemplateUsed(self.client.get("/login/", HTTP_HOST="pistonlabs.ir"), "site/login.html")
        resp = self.client.get("/j/abc/", HTTP_HOST="pistonlabs.ir")
        self.assertRedirects(resp, "https://app.pistonlabs.ir/j/abc/", fetch_redirect_response=False)

    def test_app_host_is_the_app(self):
        resp = self.client.get("/", HTTP_HOST="app.pistonlabs.ir")
        self.assertRedirects(resp, "/login/?next=/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/login/", HTTP_HOST="app.pistonlabs.ir"), "رمز عبور")
        self.assertEqual(self.client.get("/", HTTP_HOST="pistonlabs.ir").status_code, 200)

    @override_settings(SITE_CONTACT={"whatsapp": "", "instagram": "", "phone": "", "email": ""}, APP_URL="")
    def test_without_contacts_or_app_url(self):
        page = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "راه‌های تماس به‌زودی")
        self.assertEqual(self.client.get("/login/", HTTP_HOST="pistonlabs.ir").status_code, 200)
        self.assertEqual(self.client.get("/j/abc/", HTTP_HOST="pistonlabs.ir").status_code, 404)


@override_settings(SITE_HOSTS=[])
class NoSiteConfiguredTests(TestCase):
    def test_root_is_the_app_when_no_site(self):
        resp = self.client.get("/")
        self.assertRedirects(resp, "/login/?next=/", fetch_redirect_response=False)


# ---------------------------------------------------------------------------
# چند تعمیرگاه: هر تعمیرگاه دیتابیس و عکس جدا دارد و اطلاعاتش به دیگری نمی‌رسد

TENANT_HOSTS = ["testserver", "pistonlabs.ir", "shop2.pistonlabs.ir", "demo.pistonlabs.ir", "kavir.pistonlabs.ir"]


@override_settings(TENANT_DOMAIN="pistonlabs.ir", ALLOWED_HOSTS=TENANT_HOSTS, SITE_HOSTS=["pistonlabs.ir"],
                   APP_URL="https://kavir.pistonlabs.ir")
class TenancyTests(TestCase):
    def setUp(self):
        from io import StringIO
        from pathlib import Path

        from django.core.cache import cache
        from django.core.management import call_command

        from . import tenancy

        cache.clear()
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        paths = override_settings(TENANTS_DIR=root / "tenants", TENANT_MEDIA_ROOT=root / "tenant-media",
                                  PLATFORM_DB=root / "platform" / "db.sqlite3",
                                  SITE_CONFIG_FILE=root / "platform" / "site.json")
        paths.enable()
        self.addCleanup(paths.disable)
        self.addCleanup(tenancy.deactivate)
        self.tenancy, self.call = tenancy, call_command
        Customer.objects.create(phone="09120000001", first_name="مشتری‌اصلی")
        call_command("create_tenant", "shop2", password="pass-12345", name="تعمیرگاه دوم", stdout=StringIO())

    def login(self, host, user="admin", password="pass-12345"):
        resp = self.client.post("/login/", {"username": user, "password": password}, HTTP_HOST=host)
        self.assertEqual(resp.status_code, 302, resp.content[:300])

    def test_shops_do_not_see_each_others_data(self):
        with self.tenancy.using("shop2"):
            self.assertFalse(Customer.objects.filter(phone="09120000001").exists())
            Customer.objects.create(phone="09129999999", first_name="مشتری‌دوم")
            self.assertEqual(ShopSettings.load().name, "تعمیرگاه دوم")
        self.assertFalse(Customer.objects.filter(phone="09129999999").exists())
        self.assertTrue(Customer.objects.filter(phone="09120000001").exists())
        self.login("shop2.pistonlabs.ir")
        page = self.client.get("/customers/", HTTP_HOST="shop2.pistonlabs.ir").content.decode()
        self.assertIn("مشتری‌دوم", page)
        self.assertNotIn("مشتری‌اصلی", page)
        # نشست ورود مال همان تعمیرگاه است؛ روی تعمیرگاه اصلی کار نمی‌کند
        self.assertRedirects(self.client.get("/customers/"), "/login/?next=/customers/", fetch_redirect_response=False)
        self.assertEqual(self.tenancy.current(), None)

    def test_backup_download_is_the_shops_own_database(self):
        import sqlite3

        self.login("shop2.pistonlabs.ir")
        resp = self.client.get("/settings/backup/", {"download": "1"}, HTTP_HOST="shop2.pistonlabs.ir")
        data = b"".join(resp.streaming_content)
        path = tempfile.mktemp(suffix=".sqlite3")
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        with open(path, "wb") as target:
            target.write(data)
        from contextlib import closing
        with closing(sqlite3.connect(path)) as restored:
            names = [r[0] for r in restored.execute("select first_name from crm_customer")]
            self.assertNotIn("مشتری‌اصلی", names)
            shop = restored.execute("select name from crm_shopsettings").fetchone()[0]
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(shop, "تعمیرگاه دوم")

    def test_photos_and_sms_per_shop(self):
        from django.core.files.storage import default_storage

        from . import sms

        with self.settings(SMS_BACKEND="kavenegar", KAVENEGAR_API_KEY="x"):
            self.assertTrue(sms.auto_send_enabled())
            with self.tenancy.using("shop2"):
                self.assertFalse(sms.auto_send_enabled())
                with mock.patch("crm.sms._send_kavenegar") as real:
                    self.assertEqual(sms.send_sms("09120000000", "سلام"), (True, ""))
                    real.assert_not_called()
                self.assertIn("tenant-media", default_storage.path("jobs/a.jpg"))
                self.assertEqual(default_storage.url("jobs/a.jpg"), "/media/t/shop2/jobs/a.jpg")
        self.assertEqual(default_storage.url("jobs/a.jpg"), "/media/jobs/a.jpg")

    def test_addresses(self):
        t = self.tenancy
        self.assertEqual(t.slug_for_host("shop2.pistonlabs.ir"), "shop2")
        self.assertEqual(t.slug_for_host("SHOP2.pistonlabs.ir:443"), "shop2")
        for host in ("nope.pistonlabs.ir", "pistonlabs.ir", "shop2.example.com", "testserver"):
            self.assertIsNone(t.slug_for_host(host), host)
        for slug in ("www", "app", "../x", "a_b", "-x", "x" * 31, ""):
            self.assertFalse(t.valid_slug(slug), slug)
        self.assertEqual(t.all_slugs(), ["shop2"])
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            self.call("create_tenant", "shop2")
        with self.assertRaises(CommandError):
            self.call("create_tenant", "www")

    def test_media_rejects_another_shop_prefix(self):
        host = "shop2.pistonlabs.ir"
        self.login(host)
        with self.tenancy.using("shop2"):
            part = Part.objects.create(name="test", photo=SimpleUploadedFile("p.png", PNG, "image/png"))
            url = part.photo.url
        self.assertEqual(b"".join(self.client.get(url, HTTP_HOST=host).streaming_content), PNG)
        for wrong in (url.replace("shop2", "shop3"), url.replace("t/shop2/", "")):
            self.assertEqual(self.client.get(wrong, HTTP_HOST=host).status_code, 404)

    def test_disabled_shop_never_runs_reminders(self):
        from . import sms
        self.tenancy.set_disabled("shop2", "توقف")
        with self.tenancy.using("shop2"), mock.patch("crm.services.prepare_reminders") as prepare:
            self.call("reminders")
            prepare.assert_not_called()
            self.assertFalse(sms.send("09000000000", "test")[0])

    def test_command_for_every_shop(self):
        from io import StringIO

        out = StringIO()
        self.call("tenants", "reminders", stdout=out)
        self.assertIn("== shop2", out.getvalue())

    def test_demo_shop_landing_and_lock(self):
        from io import StringIO

        self.call("create_tenant", "demo", demo=True, stdout=StringIO())
        # دمو با یک کلیک از سایت (درخواست صاحب پیستون، آذر ۱۴۰۵)؛ ورود مرکزی هنوز آن را نشان نمی‌دهد
        landing = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(landing, "demo.pistonlabs.ir/try/")
        self.assertNotContains(self.client.get("/login/", HTTP_HOST="pistonlabs.ir"), "دمو")
        self.login("demo.pistonlabs.ir", "demo", "demo")
        page = self.client.get("/", HTTP_HOST="demo.pistonlabs.ir")
        self.assertContains(page, "تعمیرگاه نمونه")
        self.assertNotContains(page, "جاوید")
        resp = self.client.post("/settings/password/", {
            "old_password": "demo", "new_password1": "brand-new-pass-77", "new_password2": "brand-new-pass-77",
        }, HTTP_HOST="demo.pistonlabs.ir")
        self.assertRedirects(resp, "/", fetch_redirect_response=False)
        with self.tenancy.using("demo"):
            from django.contrib.auth.models import User as U

            self.assertTrue(U.objects.get(username="demo").check_password("demo"))
            customers = Customer.objects.count()
            Customer.objects.create(phone="09125555555")
        self.call("reset_demo", stdout=StringIO())
        with self.tenancy.using("demo"):
            self.assertEqual(Customer.objects.count(), customers)

    def test_login_lock_is_per_shop(self):
        for _ in range(5):
            self.client.post("/login/", {"username": "admin", "password": "wrong"}, HTTP_HOST="shop2.pistonlabs.ir")
        self.assertContains(self.client.post("/login/", {"username": "admin", "password": "pass-12345"},
                                             HTTP_HOST="shop2.pistonlabs.ir"), "۱۵ دقیقه")
        main = self.client.post("/login/", {"username": "javid", "password": "nope"})
        self.assertNotContains(main, "۱۵ دقیقه")


# ---------------------------------------------------------------------------
# ورود مرکزی (pistonlabs.ir/login) و پنل مدیریت پیستون (pistonlabs.ir/panel)

PANEL_HOSTS = TENANT_HOSTS + ["www.pistonlabs.ir", "rezamotor.pistonlabs.ir", "nope.pistonlabs.ir", "app.pistonlabs.ir"]


@override_settings(TENANT_DOMAIN="pistonlabs.ir", ALLOWED_HOSTS=PANEL_HOSTS, SITE_HOSTS=["pistonlabs.ir", "www.pistonlabs.ir"],
                   APP_URL="https://kavir.pistonlabs.ir")
class PlatformPanelTests(TestCase):
    def setUp(self):
        from io import StringIO
        from pathlib import Path

        from django.core.cache import cache
        from django.core.management import call_command

        from . import tenancy

        cache.clear()
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        paths = override_settings(TENANTS_DIR=root / "tenants", TENANT_MEDIA_ROOT=root / "tenant-media",
                                  PLATFORM_DB=root / "platform" / "db.sqlite3",
                                  SITE_CONFIG_FILE=root / "platform" / "site.json")
        paths.enable()
        self.addCleanup(paths.disable)
        self.addCleanup(tenancy.deactivate)
        self.tenancy, self.call, self.root = tenancy, call_command, root
        call_command("create_tenant", "shop2", password="pass-12345", name="تعمیرگاه دوم", stdout=StringIO())
        call_command("platform_user", "boss", password="panel-pass-1", stdout=StringIO())
        # صاحب تعمیرگاه اصلی؛ مدیر کل همان تعمیرگاه است، نه پنل پیستون
        User.objects.create_superuser("brother", password="brother-pass-1")
        Customer.objects.create(phone="09120000001", first_name="مشتری‌اصلی")

    def panel_login(self, user="boss", password="panel-pass-1"):
        return self.client.post("/panel/login/", {"username": user, "password": password}, HTTP_HOST="pistonlabs.ir")

    def shop_user(self, slug, username="admin"):
        with self.tenancy.using(slug):
            return User.objects.get(username=username)

    def test_only_platform_accounts_open_the_panel(self):
        resp = self.client.get("/panel/", HTTP_HOST="pistonlabs.ir")
        self.assertRedirects(resp, "/panel/login/?next=/panel/", fetch_redirect_response=False)
        # مدیر تعمیرگاه اصلی یا هر تعمیرگاه دیگر، حساب پنل نیست
        self.assertEqual(self.panel_login("brother", "brother-pass-1").status_code, 200)
        self.assertEqual(self.panel_login("admin", "pass-12345").status_code, 200)
        self.assertRedirects(self.panel_login(), "/panel/", fetch_redirect_response=False)
        page = self.client.get("/panel/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "تعمیرگاه دوم")
        self.assertContains(page, "shop2.pistonlabs.ir")
        self.assertContains(page, "kavir.pistonlabs.ir")
        # نشست پنل روی هیچ تعمیرگاهی کار نمی‌کند
        self.assertRedirects(self.client.get("/customers/", HTTP_HOST="shop2.pistonlabs.ir"),
                             "/login/?next=/customers/", fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/customers/", HTTP_HOST="kavir.pistonlabs.ir"),
                             "/login/?next=/customers/", fetch_redirect_response=False)
        self.assertIsNone(self.tenancy.current())
        # حساب پنل در دیتابیس تعمیرگاه‌ها نیست
        self.assertFalse(User.objects.filter(username="boss").exists())
        with self.tenancy.using("shop2"):
            self.assertFalse(User.objects.filter(username="boss").exists())

    def test_panel_closed_until_platform_database_exists(self):
        with self.settings(PLATFORM_DB=self.root / "missing" / "db.sqlite3"):
            self.assertEqual(self.client.get("/panel/", HTTP_HOST="pistonlabs.ir").status_code, 503)
            self.assertEqual(self.panel_login("brother", "brother-pass-1").status_code, 503)
            self.assertEqual(self.client.get("/", HTTP_HOST="pistonlabs.ir").status_code, 200)

    def test_create_shop_from_panel(self):
        self.panel_login()
        for slug, name in (("www", "x"), ("shop2", "x"), ("kavir", "x"), ("demo", "x"), ("Bad Name", "x"), ("ok-name", "")):
            resp = self.client.post("/panel/shops/new/", {"slug": slug, "name": name}, HTTP_HOST="pistonlabs.ir")
            self.assertTemplateUsed(resp, "panel/shop_new.html")
            self.assertTrue(resp.context["error"], slug)
        resp = self.client.post("/panel/shops/new/", {"slug": "rezamotor", "name": "رضا موتور"}, HTTP_HOST="pistonlabs.ir")
        self.assertTemplateUsed(resp, "panel/created.html")
        password = resp.context["password"]
        self.assertContains(resp, password)
        self.assertContains(resp, "rezamotor.pistonlabs.ir/login/")
        self.assertTrue(self.tenancy.exists("rezamotor"))
        self.assertTrue(self.shop_user("rezamotor").check_password(password))
        with self.tenancy.using("rezamotor"):
            self.assertEqual(ShopSettings.load().name, "رضا موتور")
            self.assertFalse(Customer.objects.exists())
        self.assertEqual(self.tenancy.current(), None)
        # مرورگر واقعی کوکی هر آدرس را جدا نگه می‌دارد؛ این‌جا برای تعمیرگاه یک کلاینت جدا
        login = Client().post("/login/", {"username": "admin", "password": password}, HTTP_HOST="rezamotor.pistonlabs.ir")
        self.assertEqual(login.status_code, 302)
        self.assertContains(self.client.get("/panel/", HTTP_HOST="pistonlabs.ir"), "تعمیرگاه تازه ساخته شد")
        # اگر ساخت وسط کار خطا بدهد، چیزی نیمه‌کاره نمی‌ماند
        with mock.patch("crm.management.commands.create_tenant.call_command", side_effect=RuntimeError("disk full")), \
                self.assertLogs("crm.panel", "ERROR"):
            resp = self.client.post("/panel/shops/new/", {"slug": "broken", "name": "x"}, HTTP_HOST="pistonlabs.ir")
        self.assertTrue(resp.context["error"])
        self.assertFalse(self.tenancy.db_path("broken").parent.exists())
        self.assertFalse(self.tenancy.media_root("broken").exists())

    def test_creation_conflict_preserves_other_creator_files(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError

        folder = self.tenancy.db_path("reserved").parent
        folder.mkdir(parents=True)
        marker = folder / "existing"
        marker.write_bytes(b"keep")
        with self.assertRaises(CommandError):
            call_command("create_tenant", "reserved")
        self.assertEqual(marker.read_bytes(), b"keep")
        self.panel_login()
        with self.assertLogs("crm.panel", "ERROR"):
            self.client.post("/panel/shops/new/", {"slug": "reserved", "name": "x"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(marker.read_bytes(), b"keep")


    def test_disable_and_enable_shop(self):
        self.panel_login()
        resp = self.client.post("/panel/shops/shop2/toggle/", {"action": "disable", "reason": "اشتراک تمام شده"},
                                HTTP_HOST="pistonlabs.ir")
        self.assertRedirects(resp, "/panel/shops/shop2/", fetch_redirect_response=False)
        shop = Client()
        blocked = shop.get("/login/", HTTP_HOST="shop2.pistonlabs.ir")
        self.assertEqual(blocked.status_code, 403)
        self.assertContains(blocked, "اشتراک تمام شده", status_code=403)
        self.assertEqual(shop.post("/login/", {"username": "admin", "password": "pass-12345"},
                                   HTTP_HOST="shop2.pistonlabs.ir").status_code, 403)
        self.client.post("/panel/shops/shop2/toggle/", {"action": "enable"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(shop.get("/login/", HTTP_HOST="shop2.pistonlabs.ir").status_code, 200)
        # تعمیرگاه اصلی غیرفعال نمی‌شود
        self.assertEqual(self.client.post("/panel/shops/_main/toggle/", {"action": "disable"},
                                          HTTP_HOST="pistonlabs.ir").status_code, 404)
        self.assertEqual(self.client.get("/panel/shops/../", HTTP_HOST="pistonlabs.ir").status_code, 404)

    def reset_data(self, key, uid):
        page = self.client.get(f"/panel/shops/{key}/", HTTP_HOST="pistonlabs.ir")
        self.assertIn("no-store", page.headers["Cache-Control"])
        row = next(u for u in page.context["s"]["users"] if u["id"] == uid)
        self.assertNotIn("password", row)
        self.assertContains(page, f'name="target" value="{row["target"]}"')
        return {"user": uid, "mode": "random", "target": row["target"]}

    def test_new_password_for_a_shop_user(self):
        from .models import ActivityLog

        self.panel_login()
        uid = self.shop_user("shop2").pk
        data = self.reset_data("shop2", uid)
        resp = self.client.post("/panel/shops/shop2/password/", data, HTTP_HOST="pistonlabs.ir")
        self.assertIn("no-store", resp.headers["Cache-Control"])
        password = resp.context["password"]
        # Refresh after a reset must not generate a second password.
        self.client.post("/panel/shops/shop2/password/", data, HTTP_HOST="pistonlabs.ir")
        self.assertTrue(self.shop_user("shop2").check_password(password))
        self.assertFalse(self.shop_user("shop2").check_password("pass-12345"))
        with self.tenancy.using("shop2"):
            self.assertTrue(ActivityLog.objects.filter(text__contains="پشتیبانی پیستون").exists())
        # تعمیرگاه اصلی هم از پنل رمز تازه می‌گیرد، ولی فقط در دیتابیس خودش
        brother = User.objects.get(username="brother")
        self.client.post("/panel/shops/_main/password/", self.reset_data("_main", brother.pk), HTTP_HOST="pistonlabs.ir")
        brother.refresh_from_db()
        self.assertFalse(brother.check_password("brother-pass-1"))
        self.assertTrue(self.shop_user("shop2").check_password(password))
        # کاربر ناموجود
        self.assertEqual(self.client.post("/panel/shops/shop2/password/", {"user": 9999},
                                          HTTP_HOST="pistonlabs.ir").status_code, 404)

    def test_reset_requires_platform_admin_csrf_and_matching_target(self):
        from io import StringIO

        url, host = "/panel/shops/shop2/password/", "pistonlabs.ir"
        self.panel_login()
        admin = self.shop_user("shop2")
        data = self.reset_data("shop2", admin.pk)
        self.assertEqual(self.client.get(url, HTTP_HOST=host).status_code, 405)
        self.assertEqual(Client().post(url, data, HTTP_HOST=host).status_code, 302)
        strict = Client(enforce_csrf_checks=True)
        strict.cookies = self.client.cookies.copy()
        self.assertEqual(strict.post(url, data, HTTP_HOST=host).status_code, 403)
        with self.tenancy.using(self.tenancy.PLATFORM):
            staff = User.objects.create_user("helper", is_staff=True)
            helper = Client()
            helper.force_login(staff)
        self.assertEqual(helper.post(url, data, HTTP_HOST=host).status_code, 302)
        other = User.objects.get(username="brother")
        self.assertEqual(other.pk, admin.pk)
        self.client.post("/panel/shops/_main/password/", data, HTTP_HOST=host)
        other.refresh_from_db()
        self.assertTrue(other.check_password("brother-pass-1"))
        self.call("create_tenant", "demo", demo=True, stdout=StringIO())
        self.assertEqual(self.client.post("/panel/shops/demo/password/", data, HTTP_HOST=host).status_code, 404)
        for bad in ({"user": "9" * 100}, {"user": "invalid"}):
            self.assertEqual(self.client.post(url, {**data, **bad}, HTTP_HOST=host).status_code, 404)
        for bad in ({**data, "target": ""}, {**data, "mode": "unknown"}, {"user": admin.pk}):
            self.client.post(url, bad, HTTP_HOST=host)
        with self.tenancy.using("shop2"):
            User.objects.filter(pk=admin.pk).update(is_active=False)
        self.assertEqual(self.client.post(url, data, HTTP_HOST=host).status_code, 404)
        self.assertEqual(self.shop_user("shop2").password, admin.password)

    def test_bad_password_cannot_fall_back_to_random_or_change_another_user(self):
        self.panel_login()
        admin = self.shop_user("shop2")
        with self.tenancy.using("shop2"):
            worker = User.objects.create_user("worker")
        url, host = "/panel/shops/shop2/password/", "pistonlabs.ir"
        data = {**self.reset_data("shop2", admin.pk), "mode": "manual"}
        for password, confirm in (("too", "too"), ("Strong-new-83", "different"), ("password", "password"),
                                  (" Strong-new-83", " Strong-new-83"), ("", "")):
            resp = self.client.post(url, {**data, "new_password1": password, "new_password2": confirm},
                                    HTTP_HOST=host, follow=True)
            self.assertContains(resp, "رمز عوض نشد")
            if len(password) > 10:
                self.assertNotContains(resp, password)
        self.client.post(url, {**data, "mode": "random", "user": worker.pk}, HTTP_HOST=host)
        self.assertEqual(self.shop_user("shop2", "worker").password, worker.password)
        self.assertEqual(self.shop_user("shop2").password, admin.password)

    def test_site_contacts_from_panel(self):
        self.panel_login()
        bad = self.client.post("/panel/site/", {"instagram": "bad name!", "whatsapp": "123"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(len(bad.context["errors"]), 2)
        self.assertNotContains(self.client.get("/", HTTP_HOST="pistonlabs.ir"), "bad name")
        self.client.post("/panel/site/", {"instagram": "https://instagram.com/piston.labs/", "whatsapp": "۰۹۱۲۱۲۳۴۵۶۷",
                                          "phone": "", "email": "hi@pistonlabs.ir"}, HTTP_HOST="pistonlabs.ir")
        page = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "instagram.com/piston.labs")
        self.assertContains(page, "wa.me/989121234567")
        self.assertContains(self.client.get("/panel/site/", HTTP_HOST="pistonlabs.ir"), 'value="09121234567"')

    def test_central_login_finds_the_shop(self):
        page = self.client.get("/login/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "آدرس تعمیرگاه")
        for value in ("shop2", " SHOP2 ", "https://shop2.pistonlabs.ir/jobs/", "shop2.pistonlabs.ir"):
            resp = self.client.get("/login/", {"shop": value}, HTTP_HOST="pistonlabs.ir")
            self.assertRedirects(resp, "http://shop2.pistonlabs.ir/login/", fetch_redirect_response=False)
        resp = self.client.get("/login/", {"shop": "kavir"}, HTTP_HOST="pistonlabs.ir")
        self.assertRedirects(resp, "https://kavir.pistonlabs.ir/login/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/login/", {"shop": "nope"}, HTTP_HOST="pistonlabs.ir"), "پیدا نشد")
        # بعد از ورود به یک تعمیرگاه، همان دستگاه دفعه بعد همان را پیشنهاد می‌گیرد
        resp = self.client.post("/login/", {"username": "admin", "password": "pass-12345"}, HTTP_HOST="shop2.pistonlabs.ir")
        cookie = resp.cookies["piston_shop"]
        self.assertEqual((cookie.value, cookie["domain"]), ("shop2", ".pistonlabs.ir"))
        self.assertContains(self.client.get("/login/", HTTP_HOST="pistonlabs.ir"), "ادامه با تعمیرگاه دوم")
        # ورود به پنل این کوکی را نمی‌گذارد
        self.assertNotIn("piston_shop", self.panel_login().cookies)

    def test_unknown_subdomain_is_not_the_main_shop(self):
        resp = self.client.get("/login/", HTTP_HOST="nope.pistonlabs.ir")
        self.assertEqual(resp.status_code, 404)
        self.assertTemplateUsed(resp, "site/no_shop.html")
        self.assertNotContains(resp, "رمز عبور", status_code=404)
        self.assertRedirects(self.client.get("/", HTTP_HOST="app.pistonlabs.ir"), "https://pistonlabs.ir/login/",
                             fetch_redirect_response=False)
        self.assertContains(self.client.get("/login/", HTTP_HOST="kavir.pistonlabs.ir"), "رمز عبور")

    def test_nested_switch_returns_to_the_platform(self):
        t = self.tenancy
        with t.using(t.PLATFORM):
            self.assertTrue(User.objects.filter(username="boss").exists())
            with t.using("shop2"):
                self.assertEqual(t.current(), "shop2")
                self.assertTrue(User.objects.filter(username="admin").exists())
            with t.using(None):
                self.assertTrue(User.objects.filter(username="brother").exists())
            self.assertEqual(t.current(), t.PLATFORM)
            self.assertTrue(User.objects.filter(username="boss").exists())
        self.assertIsNone(t.current())
        self.assertFalse(User.objects.filter(username="boss").exists())


# ---------------------------------------------------------------------------
# پذیرش کامل‌تر: شماره پذیرش، موعد تحویل، هزینه تقریبی، فوری، بیعانه، وسایل، تاریخچه وضعیت

class IntakeUpgradeTests(Base):
    def intake(self, **extra):
        data = {
            "phone": "09125556677", "motorcycle": "new", "bike_brand": "SYM", "bike_model": "NA 180",
            "date": self.jtoday, "sms_consent": "on",
        }
        data.update(extra)
        return self.client.post(reverse("crm:job_new"), data)

    def test_job_numbers_continue_from_setting(self):
        shop = ShopSettings.load()
        shop.job_number_start = 500
        shop.save()
        first, second = self.job(), self.job()
        self.assertEqual((first.number, second.number, first.no), (500, 501, 500))
        # کار انتقالی از برنامه قبلی با شماره خودش؛ شماره بعدی بعد از بزرگ‌ترین شماره
        Visit.objects.create(motorcycle=self.bike, date=self.today, number=900)
        self.assertEqual(self.job().number, 901)
        found = services.search_all("901")["jobs"]
        self.assertEqual([v.number for v in found], [901])
        # اگر هم‌زمان کسی همان شماره را گرفته باشد، شماره بعدی گرفته می‌شود
        with mock.patch.object(Visit, "next_number", side_effect=[901, 902]):
            self.assertEqual(self.job().number, 902)

    def test_full_intake_with_deposit_and_print(self):
        promised = jalali_str(self.today + datetime.timedelta(days=3))
        resp = self.intake(
            promised_date=promised, estimate="۱٬۵۰۰٬۰۰۰", urgent="on", items=["سوئیچ", "کلاه کاسکت"],
            customer_note="قطعه با هماهنگی شما خریده می‌شود", complaint="روشن نمی‌شود",
            deposit="۲۰۰٬۰۰۰", deposit_method="pos", then="print",
        )
        self.assertEqual(resp.status_code, 302, resp.context and resp.context["form"].errors)
        visit = Visit.objects.get(motorcycle__customer__phone="09125556677")
        self.assertRedirects(resp, reverse("crm:job_receipt", args=[visit.pk]), fetch_redirect_response=False)
        self.assertEqual(visit.promised_date, self.today + datetime.timedelta(days=3))
        self.assertEqual((visit.estimate, visit.urgent, visit.items_received), (1500000, True, ["سوئیچ", "کلاه کاسکت"]))
        payment = visit.payments.get()
        self.assertEqual((payment.amount, payment.method, payment.note), (200000, "pos", "بیعانه پذیرش"))
        self.assertTrue(ActivityLog.objects.filter(area="money", text__contains="بیعانه", amount=200000).exists())
        receipt = self.client.get(reverse("crm:job_receipt", args=[visit.pk])).content.decode()
        for text in ("موعد تحویل", "۱٬۵۰۰٬۰۰۰", "بیعانه دریافتی", "۲۰۰٬۰۰۰", "کلاه کاسکت", "با هماهنگی شما"):
            self.assertIn(text, receipt)
        # بدون بیعانه و بدون چاپ: مستقیم کارت کار
        resp = self.intake(phone="09125550000")
        other = Visit.objects.get(motorcycle__customer__phone="09125550000")
        self.assertRedirects(resp, reverse("crm:job_detail", args=[other.pk]), fetch_redirect_response=False)
        self.assertFalse(other.payments.exists())

    def test_internal_note_is_not_shown_to_customer(self):
        visit = self.job()
        visit.notes, visit.customer_note = "واشر سرسیلندر مشکوک", "تا پنجشنبه آماده است"
        visit.save()
        public = self.client.get(reverse("crm:public_job", args=[visit.token.hex])).content.decode()
        receipt = self.client.get(reverse("crm:job_receipt", args=[visit.pk])).content.decode()
        for page in (public, receipt):
            self.assertIn("تا پنجشنبه آماده است", page)
            self.assertNotIn("واشر سرسیلندر مشکوک", page)

    def test_board_puts_urgent_and_late_jobs_first(self):
        normal = self.job()
        late = self.job()
        late.promised_date = self.today - datetime.timedelta(days=1)
        late.save()
        urgent = self.job()
        urgent.urgent = True
        urgent.save()
        page = self.client.get(reverse("crm:jobs_board")).content.decode()
        order = [page.index(f"#{money(v.no)}") for v in (urgent, late, normal)]
        self.assertEqual(order, sorted(order))
        self.assertIn("دیر شده", page)
        self.assertTrue(late.is_late)
        self.assertFalse(normal.is_late)
        late.set_status(Visit.STATUS_READY)  # آماده تحویل دیگر «دیر» نیست
        self.assertFalse(late.is_late)

    def test_status_timeline_on_customer_page(self):
        visit = self.job()
        visit.set_status(Visit.STATUS_IN_PROGRESS)
        visit.set_status(Visit.STATUS_IN_PROGRESS)  # تکراری ثبت نمی‌شود
        visit.set_status(Visit.STATUS_READY)
        visit.refresh_from_db()
        self.assertEqual([t["code"] for t in visit.timeline], ["received", "progress", "ready"])
        page = self.client.get(reverse("crm:public_job", args=[visit.token.hex]))
        self.assertContains(page, "پیگیری وضعیت")
        self.assertContains(page, "آماده تحویل است")

    def test_opening_debt_counts_in_balance_not_in_sales(self):
        before = services.monthly_report(self.today.replace(day=1), self.today)["revenue"]
        opening = Visit.objects.create(motorcycle=self.bike, date=self.today, status=Visit.STATUS_DELIVERED,
                                       opening=True, delivered_at=timezone.now(), warranty_days=0)
        JobLine.objects.create(visit=opening, kind="other", description="بدهی قبلی", unit_price=680000)
        opening.recalc()
        self.assertEqual(self.customer.balance(), 680000)
        self.assertIn(self.customer, [c for c, _ in services.debtors()])
        self.assertEqual(services.monthly_report(self.today.replace(day=1), self.today)["revenue"], before)
        self.assertEqual(services.dashboard_stats()["month_revenue"], 0)

    def test_bank_details_and_intake_lists_in_settings(self):
        resp = self.client.post(reverse("crm:settings_shop"), {
            "name": "کویر موتور", "card_number": "۶۰۳۷۹۹۱۱۲۲۳۳۴۴۵۵", "iban": "ir12 3456 7890 1234 5678 9012 34",
            "bank_name": "ملی", "warranty_days": "30", "warranty_km": "1000", "job_number_start": "38",
            "intake_faults": "روشن نمی‌شود\nروغن‌ریزی\nروغن‌ریزی", "intake_items": "سوئیچ\nریموت",
        })
        self.assertRedirects(resp, reverse("crm:settings_shop"), fetch_redirect_response=False)
        shop = ShopSettings.load()
        self.assertEqual(shop.iban, "IR12 3456 7890 1234 5678 9012 34")
        self.assertEqual((shop.job_number_start, shop.fault_list, shop.item_list),
                         (38, ["روشن نمی‌شود", "روغن‌ریزی"], ["سوئیچ", "ریموت"]))
        bad = self.client.post(reverse("crm:settings_shop"), {"name": "x", "iban": "IR12"})
        self.assertEqual(bad.status_code, 200)
        page = self.client.get(reverse("crm:job_new")).content.decode()
        self.assertIn('data-fault="روغن‌ریزی"', page)
        self.assertIn("ریموت", page)
        visit = self.job()
        self.assertEqual(visit.number, 38)
        public = self.client.get(reverse("crm:public_job", args=[visit.token.hex]))
        self.assertContains(public, "IR12 3456")


# ---------------------------------------------------------------------------
# انتقال از اکسل برنامه قبلی: فایل‌های نمونه با ستون‌های رایج خروجی اکسل (اطلاعات ساختگی)

FINTY_CUSTOMERS = [
    ["عنوان", "نام طرف حساب", "گروههای کاربری", "نام شرکت / فروشگاه", "وضعیت", "شماره همراه", "شماره ثابت", "استان",
     "آدرس", "پست الکترونیک", "کد ملی / شناسه", "کد پستی", "شماره اقتصادی"],
    ["آقای", "وحید رضوانی", "مشتریان", "", "فعال", "09190000077", "", "", "", "", "", "", ""],
    ["آقای", "مهدی رنجبر جهانی", "مشتریان", "", "فعال", "09120000058", "02155550000", "", "جوادیه", "", "", "", ""],
    ["", "لوازم یدکی نمونه", "تامین کنندگان", "", "فعال", "09350000001", "", "", "", "", "", "", ""],
    ["آقای", "بی‌شماره", "مشتریان", "", "فعال", "undefined", "", "", "", "", "", "", ""],
]
FINTY_JOBS = [
    ["نام و نام خانوادگی", "شماره همراه", "ش پذیرش", "شماره قفسه", "تاریخ ورود", "ساعت ورود", "تاریخ خروج", "ساعت خروج",
     "دستگاه", "برند", "مدل", "سریال", "نمایش در پنل", "موعد تقریبی تحویل", "وضعیت پذیرش", "وضعیت دستگاه",
     "توضیحات تعمیرکار", "توضیحات برای مشتری"],
    ["احمد بهرامی", "09190000097", "23", "", "1405/07/06", "20:11", "undefined", "undefined", "موتور سیکلت", "تی وی اس",
     "آپاچی 180", "", "undefined", "-", "نوبت بررسی", "نامشخص", "تعمیرات انجین (موتور خاموش)", ""],
    ["وحید رضوانی", "09190000077", "30", "4", "1405/07/30", "00:25", "1405/08/02", "18:40", "موتور سیکلت", "اس وای ام",
     "NA 180", "123ب45", "امیر", "-", "تحویل شده", "تعمیر شد", "", "صدای زنجیر رفع شد"],
    ["رضا نوری", "09100000006", "31", "", "1405/08/01", "10:00", "undefined", "undefined", "موتور سیکلت", "یاماها",
     "MX-KING", "", "امیر", "1405/08/05", "نوبت بررسی", "عدم پذیرش تعمیر", "", ""],
]
FINTY_PARTS = [
    ["گروه", "زیرگروه", "عنوان کالا", "موجودی کل", "موجودی اول دوره", "واحد اندازه گیری", "قیمت خرید اول دوره", "قیمت فروش",
     "آخرین قیمت خرید", "آخرین قیمت دلاری", "تاریخ آخرین خرید", "آخرین قیمت فروش", "تاریخ آخرین فروش", "کد کالا"],
    ["فیلتر روغن", "اصلی", "فیلتر روغن", "3", "4", "عدد", "3000000", "4500000", "3000000", "", "1405/09/22", "4500000",
     "1405/09/22", ""],
    ["لنت ها", "اصلی", "لنت عقب پالس", "1", "2", "عدد", "20000000", "25000000", "20000000", "", "1405/09/22", "25000000",
     "1405/09/22", "LP-1"],
]
FINTY_DEBTS = [
    ["نام طرف حساب", "شماره همراه", "بدهکار", "بستانکار", "مانده حساب"],
    ["وحید رضوانی", "09190000077", "68000000", "0", "68000000"],
    ["مهدی رنجبر جهانی", "09120000058", "25000000", "0", "25000000"],
    ["لوازم یدکی نمونه", "09350000001", "0", "12000000", "-12000000"],
    ["", "", "93000000", "12000000", "81000000"],
]


def xlsx_file(name, rows):
    from .xlsx import write_rows

    return SimpleUploadedFile(name, write_rows(rows),
                              content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


class ExcelImportTests(Base):
    def finty_files(self):
        return [xlsx_file("a.xlsx", FINTY_CUSTOMERS), xlsx_file("b.xlsx", FINTY_JOBS),
                xlsx_file("c.xlsx", FINTY_PARTS), xlsx_file("d.xlsx", FINTY_DEBTS)]

    def preview(self):
        resp = self.client.post(reverse("crm:settings_import"), {"files": self.finty_files()})
        self.assertEqual(resp.status_code, 200)
        return resp

    def test_reader_handles_shared_strings_and_numbers(self):
        import io
        import zipfile

        from .xlsx import read_rows

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                        "<si><t>نام</t></si><si><r><t>موبا</t></r><r><t>یل</t></r></si><si><t>0912</t></si></sst>")
            zf.writestr("xl/worksheets/sheet1.xml",
                        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
                        '<row r="2"><c r="A2"><v>3000000.0</v></c><c r="C2" t="s"><v>2</v></c></row>'
                        "</sheetData></worksheet>")
        self.assertEqual(read_rows(buf), [["نام", "", "موبایل"], ["3000000", "", "0912"]])

    def test_preview_saves_nothing_then_confirm_imports_everything(self):
        resp = self.preview()
        preview = resp.context["preview"]["counts"]
        self.assertEqual(len(resp.context["files_info"]), 4)
        self.assertEqual(preview["jobs_new"], 3)
        self.assertFalse(Customer.objects.filter(phone="09190000077").exists())  # فقط پیش‌نمایش
        resp = self.client.post(reverse("crm:settings_import"), {"step": "confirm", "token": resp.context["token"]})
        counts = resp.context["result"]["counts"]
        self.assertEqual(counts, dict(counts, customers_new=4, suppliers_new=1, jobs_new=3, parts_new=2, debts_new=2,
                                      debt_total=9300000, technicians_new=1))
        # مشتری‌ها و فروشنده
        vahid = Customer.objects.get(phone="09190000077")
        self.assertEqual((vahid.first_name, vahid.last_name), ("وحید", "رضوانی"))
        self.assertIn("02155550000", Customer.objects.get(phone="09120000058").notes)
        self.assertTrue(Supplier.objects.filter(name="لوازم یدکی نمونه").exists())
        self.assertFalse(Customer.objects.filter(phone="09350000001").exists())
        # کارها، موتورها و وضعیت‌ها
        waiting = Visit.objects.get(number=23)
        self.assertEqual((waiting.status, waiting.motorcycle.brand, waiting.motorcycle.model), ("received", "TVS", "آپاچی 180"))
        self.assertEqual(waiting.notes, "تعمیرات انجین (موتور خاموش)")
        self.assertIsNone(waiting.technician)
        done = Visit.objects.get(number=30)
        self.assertEqual((done.status, done.motorcycle.brand, done.motorcycle.plate), ("delivered", "SYM", "123ب45"))
        self.assertEqual(timezone.localtime(done.delivered_at).strftime("%H:%M"), "18:40")
        self.assertEqual((done.technician.name, done.customer_note), ("امیر", "صدای زنجیر رفع شد"))
        self.assertIn("قفسه: 4", done.notes)
        refused = Visit.objects.get(number=31)
        self.assertEqual(refused.status, "ready")  # تعمیر نشد ولی هنوز در تعمیرگاه است
        self.assertIsNotNone(refused.promised_date)
        self.assertEqual([t["code"] for t in done.timeline], ["received", "delivered"])
        # قطعه‌ها: ریال → تومان و موجودی
        pad = services.parts_with_stock().get(name="لنت عقب پالس")
        self.assertEqual((pad.buy_price, pad.sell_price, pad.code, pad.stock), (2000000, 2500000, "LP-1", 1))
        # بدهی قبلی: در مانده و بدهکاران، ولی نه در فروش ماه
        self.assertEqual(vahid.balance(), 6800000)
        self.assertEqual(services.dashboard_stats()["month_revenue"], 0)
        self.assertTrue(any("بستانکار" in w for w in resp.context["result"]["warnings"]))
        self.assertTrue(ActivityLog.objects.filter(text__startswith="انتقال از اکسل").exists())
        # کار بعدی از بعد از بزرگ‌ترین شماره ادامه می‌دهد
        self.assertEqual(self.job().number, 32)

    def test_importing_twice_adds_nothing(self):
        resp = self.preview()
        self.client.post(reverse("crm:settings_import"), {"step": "confirm", "token": resp.context["token"]})
        totals = (Customer.objects.count(), Visit.objects.count(), Part.objects.count(), Motorcycle.objects.count())
        again = self.preview().context["preview"]["counts"]
        self.assertEqual(again.get("jobs_new", 0) + again.get("customers_new", 0) + again.get("debts_new", 0), 0)
        self.assertEqual(again["jobs_existing"], 3)
        resp = self.preview()
        self.client.post(reverse("crm:settings_import"), {"step": "confirm", "token": resp.context["token"]})
        self.assertEqual(totals, (Customer.objects.count(), Visit.objects.count(), Part.objects.count(),
                                  Motorcycle.objects.count()))

    def test_number_taken_by_a_piston_job_gets_a_new_number(self):
        own = self.job()
        Visit.objects.filter(pk=own.pk).update(number=23)
        resp = self.preview()
        self.client.post(reverse("crm:settings_import"), {"step": "confirm", "token": resp.context["token"]})
        moved = Visit.objects.get(source="finty", motorcycle__customer__phone="09190000097")
        self.assertNotEqual(moved.number, 23)
        self.assertIn("شماره پذیرش قبلی: 23", moved.notes)
        self.assertEqual(Visit.objects.get(number=23).pk, own.pk)

    def test_bad_files_and_access(self):
        resp = self.client.post(reverse("crm:settings_import"), {"files": [
            SimpleUploadedFile("x.xlsx", b"not a zip"), xlsx_file("y.xlsx", [["ستون", "دیگر"], ["1", "2"]]),
        ]})
        self.assertEqual(len(resp.context["errors"]), 2)
        self.assertNotIn("token", resp.context)
        expired = self.client.post(reverse("crm:settings_import"), {"step": "confirm", "token": "abc123"})
        self.assertRedirects(expired, reverse("crm:settings_import"), fetch_redirect_response=False)
        worker = User.objects.create_user("worker", password="pass-12345")
        self.client.force_login(worker)
        self.assertNotEqual(self.client.get(reverse("crm:settings_import")).status_code, 200)

    def test_amounts_can_be_toman_and_no_competitor_name_is_shown(self):
        resp = self.client.post(reverse("crm:settings_import"), {
            "files": [xlsx_file("c.xlsx", FINTY_PARTS), xlsx_file("d.xlsx", FINTY_DEBTS)], "unit": "toman",
        })
        self.assertContains(resp, "تومان حساب شده")
        self.client.post(reverse("crm:settings_import"), {"step": "confirm", "token": resp.context["token"]})
        self.assertEqual(Part.objects.get(name="لنت عقب پالس").buy_price, 20000000)
        self.assertEqual(Customer.objects.get(phone="09190000077").balance(), 68000000)
        for url in (reverse("crm:settings_import"), reverse("crm:settings")):
            self.assertNotContains(self.client.get(url), "فینتی")
        self.assertContains(self.client.get(reverse("crm:settings")), "انتقال از برنامه قبلی")


class IntakeChecklistTests(Base):
    def test_all_items_ticked_by_default_and_body_split_by_side(self):
        page = self.client.get(reverse("crm:job_new")).content.decode()
        for item in ("بدنه جلو - چپ", "بدنه جلو - راست", "بدنه عقب - چپ", "بدنه عقب - راست"):
            self.assertIn(f'value="{item}"', page)
        self.assertNotIn('value="بدنه و قاب‌ها"', page)
        checks = ShopSettings.load().check_list
        self.assertEqual(page.count('name="checklist"'), len(checks))
        self.assertEqual(page.count('name="checklist" value'), page.count('name="checklist"'))
        form = forms.JobIntakeForm()
        self.assertEqual(form.initial["checklist"], checks)
        self.assertIn("checked", str(form["checklist"]))

    def test_unticked_items_show_as_damaged_with_the_list_used_at_intake(self):
        checks = ShopSettings.load().check_list
        healthy = [c for c in checks if c != "بدنه عقب - چپ"]
        self.client.post(reverse("crm:job_new"), {
            "phone": "09125556677", "motorcycle": "new", "bike_brand": "SYM", "bike_model": "NA 180",
            "date": self.jtoday, "checklist": healthy,
        })
        visit = Visit.objects.get(motorcycle__customer__phone="09125556677")
        rows = dict(visit.checklist_rows)
        self.assertFalse(rows["بدنه عقب - چپ"])
        self.assertTrue(rows["آینه‌ها"])
        # بعداً فهرست عوض شود، کار قبلی همان فهرست خودش را نشان می‌دهد
        shop = ShopSettings.load()
        shop.intake_checks = "فقط یک مورد"
        shop.save()
        self.assertEqual(len(visit.checklist_rows), len(checks))
        receipt = self.client.get(reverse("crm:job_receipt", args=[visit.pk])).content.decode()
        self.assertIn("✕ بدنه عقب - چپ", receipt)
        # کار قدیمی (قبل از این تغییر) با فهرست قبلی نشان داده می‌شود
        old = self.job()
        old.intake_checklist = ["آینه‌ها"]
        old.save()
        self.assertIn(("بدنه و قاب‌ها", False), old.checklist_rows)
        # همه خراب (هیچ تیکی نخورده) هم نشان داده می‌شود
        visit.intake_checklist = []
        visit.save()
        self.assertTrue(all(not ok for _, ok in visit.checklist_rows))
        self.assertContains(self.client.get(reverse("crm:job_detail", args=[visit.pk])), "✕ آینه‌ها")


# ---------------------------------------------------------------------------
# ثبت‌نام آنلاین، اشتراک، تعرفه و تمدید

SIGNUP_HOSTS = PANEL_HOSTS + ["newshop.pistonlabs.ir", "other.pistonlabs.ir", "third.pistonlabs.ir"]


@override_settings(TENANT_DOMAIN="pistonlabs.ir", ALLOWED_HOSTS=SIGNUP_HOSTS, SITE_HOSTS=["pistonlabs.ir", "www.pistonlabs.ir"],
                   APP_URL="https://kavir.pistonlabs.ir", WILDCARD_HOSTS=True)
class PlatformBase(TestCase):
    """پیستون با دیتابیس پلتفرم، یک تعمیرگاه جدا (shop2) و یک حساب پنل (boss)."""

    def setUp(self):
        from io import StringIO
        from pathlib import Path

        from django.core.cache import cache
        from django.core.management import call_command

        from . import tenancy

        cache.clear()
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        paths = override_settings(TENANTS_DIR=root / "tenants", TENANT_MEDIA_ROOT=root / "tenant-media",
                                  PLATFORM_DB=root / "platform" / "db.sqlite3",
                                  SITE_CONFIG_FILE=root / "platform" / "site.json")
        paths.enable()
        self.addCleanup(paths.disable)
        self.addCleanup(tenancy.deactivate)
        self.addCleanup(cache.clear)
        self.tenancy, self.call = tenancy, call_command
        call_command("create_tenant", "shop2", password="pass-12345", name="تعمیرگاه دوم", stdout=StringIO())
        call_command("platform_user", "boss", password="panel-pass-1", stdout=StringIO())
        # تأیید موبایل با کد در ثبت‌نام جدا آزموده می‌شود (SignupVerifyTests)
        from . import sitecfg

        sitecfg.save_billing({**sitecfg.billing(), "verify_phone": False})

    def signup(self, client=None, **extra):
        data = {"owner_name": "رضا نوری", "phone": "09121112233", "shop_name": "رضا موتور", "city": "تهران",
                "slug": "newshop", "password": "Kavir-Motor-1405", "accept": "on", "website": ""}
        data.update(extra)
        return (client or self.client).post("/register/", data, HTTP_HOST="pistonlabs.ir", REMOTE_ADDR=extra.get("ip", "1.2.3.4"))

    def platform(self):
        return self.tenancy.using(self.tenancy.PLATFORM)

    def shop_client(self, host="newshop.pistonlabs.ir", user="09121112233", password="Kavir-Motor-1405"):
        c = Client()
        resp = c.post("/login/", {"username": user, "password": password}, HTTP_HOST=host)
        self.assertEqual(resp.status_code, 302, resp.content[:200])
        return c

    def set_until(self, slug, days):
        from . import subscription

        subscription.write_state(slug, timezone.localdate() + datetime.timedelta(days=days))



class ShopLoginHelpTests(PlatformBase):
    def test_mobile_login_after_signup_keeps_password_exact(self):
        password = "Kavir-۱۲۳-Bike"
        self.assertEqual(self.signup(phone="۰۹۱۲۱۱۱۲۲۳۳", password=password).status_code, 302)
        for username in ("۰۹۱۲۱۱۱۲۲۳۳", "٠٩١٢١١١٢٢٣٣", "+98 912-111-2233", "9121112233", "09121112233"):
            with self.subTest(username=username):
                self.shop_client(user=username, password=password)
        for username, wrong in (("۰۹۱۲۱۱۱۲۲۳۳", "Kavir-123-Bike"), ("a09121112233", password)):
            resp = Client().post("/login/", {"username": username, "password": wrong}, HTTP_HOST="newshop.pistonlabs.ir")
            self.assertContains(resp, "نام کاربری یا رمز عبور درست نیست")
            self.assertNotContains(resp, wrong)

    def test_exact_existing_username_wins_over_mobile_alias(self):
        self.signup()
        with self.tenancy.using("newshop"):
            User.objects.create_user("۰۹۱۲۱۱۱۲۲۳۳", password="worker-Bike-238")
        c = self.shop_client(user="۰۹۱۲۱۱۱۲۲۳۳", password="worker-Bike-238")
        self.assertFalse(c.get("/", HTTP_HOST="newshop.pistonlabs.ir").wsgi_request.user.is_staff)
        self.shop_client()

    def test_welcome_is_only_for_first_login_even_if_cache_returns_ticket_twice(self):
        from django.core.cache import cache
        from .views_account import welcome_key

        self.signup()
        done = self.client.get("/register/done/", HTTP_HOST="pistonlabs.ir")
        path = done.context["welcome_url"].split("pistonlabs.ir", 1)[1]
        host = "newshop.pistonlabs.ir"
        key = welcome_key("newshop", path.split("/")[2])
        ticket = cache.get(key)
        self.assertRedirects(Client().get(path, HTTP_HOST=host), "/?tour=1", fetch_redirect_response=False)
        cache.set(key, ticket, 60)
        self.assertRedirects(Client().get(path, HTTP_HOST=host), "/login/", fetch_redirect_response=False)

    def test_reset_before_first_login_revokes_welcome(self):
        self.signup()
        done = self.client.get("/register/done/", HTTP_HOST="pistonlabs.ir")
        path = done.context["welcome_url"].split("pistonlabs.ir", 1)[1]
        with self.tenancy.using("newshop"):
            owner = User.objects.get(username="09121112233")
            self.assertIsNone(owner.last_login)
            owner.set_password("Changed-Password-372")
            owner.save(update_fields=["password"])
        self.assertRedirects(Client().get(path, HTTP_HOST="newshop.pistonlabs.ir"), "/login/", fetch_redirect_response=False)

    def test_manual_reset_invalidates_existing_session_and_unused_welcome_link(self):
        host, tenant = "pistonlabs.ir", "newshop.pistonlabs.ir"
        self.signup()
        welcome = self.client.get("/register/done/", HTTP_HOST=host).context["welcome_url"].split(host, 1)[1]
        old_session = self.shop_client()
        self.client.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST=host)
        page = self.client.get("/panel/shops/newshop/", HTTP_HOST=host)
        self.assertContains(page, "newshop.pistonlabs.ir/login/")
        self.assertContains(page, "تعیین رمز دلخواه")
        row = page.context["s"]["users"][0]
        password = "New-۹۴۲-bike"
        data = {"user": row["id"], "target": row["target"], "mode": "manual",
                "new_password1": password, "new_password2": password}
        result = self.client.post("/panel/shops/newshop/password/", data, HTTP_HOST=host, follow=True)
        self.assertContains(result, "تغییر کرد")
        self.assertNotContains(result, password)
        for scope in (self.tenancy.PLATFORM, "newshop"):
            with self.tenancy.using(scope):
                self.assertFalse(ActivityLog.objects.filter(text__contains=password).exists())
                self.assertTrue(ActivityLog.objects.filter(text__contains="عوض شد" if scope == self.tenancy.PLATFORM
                                                           else "پشتیبانی پیستون").exists())
        self.assertRedirects(Client().get(welcome, HTTP_HOST=tenant), "/login/", fetch_redirect_response=False)
        self.assertRedirects(old_session.get("/", HTTP_HOST=tenant), "/login/?next=/", fetch_redirect_response=False)
        old = Client().post("/login/", {"username": "09121112233", "password": "Kavir-Motor-1405"}, HTTP_HOST=tenant)
        self.assertContains(old, "نام کاربری یا رمز عبور درست نیست")
        self.shop_client(user="۰۹۱۲۱۱۱۲۲۳۳", password=password)
        self.shop_client(host="shop2.pistonlabs.ir", user="admin", password="pass-12345")

    def test_signup_never_silently_trims_a_password(self):
        for password in (" Bike-Number-72", "Bike-Number-72 "):
            resp = self.signup(password=password)
            self.assertContains(resp, "اول یا آخر رمز")
            self.assertNotContains(resp, password)
            self.assertFalse(self.tenancy.exists("newshop"))


class SignupSubscriptionTests(PlatformBase):
    def test_subscription_prices_are_platform_only_and_match_renewals(self):
        from .models import Plan, RenewalRequest, ShopAccount

        self.assertFalse(Plan.objects.exists())
        with self.tenancy.using("shop2"):
            self.assertFalse(Plan.objects.exists())
        with self.platform():
            plans = list(Plan.objects.filter(kind=Plan.KIND_PLAN, is_active=True))
        self.assertEqual([(p.months, p.price) for p in plans],
                         [(1, 2_300_000), (3, 6_300_000), (12, 21_600_000)])
        pricing = self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(pricing.context["best_plan_id"], plans[-1].pk)
        self.assertNotContains(pricing, "به‌زودی")
        self.assertEqual(self.signup().status_code, 302)
        shop = self.shop_client()
        host = "newshop.pistonlabs.ir"
        account = shop.get("/account/", HTTP_HOST=host)
        for page in (pricing, account):
            for amount in ("۲٬۳۰۰٬۰۰۰", "۶٬۳۰۰٬۰۰۰", "۲۱٬۶۰۰٬۰۰۰", "ماهی ۲٬۱۰۰٬۰۰۰", "ماهی ۱٬۸۰۰٬۰۰۰",
                           "۶۰۰٬۰۰۰ تومان تخفیف", "۶٬۰۰۰٬۰۰۰ تومان تخفیف", "۹۰ روز", "۳۶۰ روز"):
                self.assertContains(page, amount)
            self.assertNotContains(page, "۲٬۳۱۱٬۲۰۰")

        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        with self.platform():
            until = ShopAccount.objects.get(slug="newshop").paid_until
        for plan in plans:
            resp = shop.post("/account/", {"plan": plan.pk, "amount": "1", "ref_code": f"12345{plan.pk}",
                                           "paid_on": jalali_str(timezone.localdate())}, HTTP_HOST=host)
            self.assertRedirects(resp, "/account/", fetch_redirect_response=False)
            with self.platform():
                req = RenewalRequest.objects.get(status=RenewalRequest.PENDING)
                self.assertEqual((req.months, req.amount), (plan.months, plan.price))
            panel.post(f"/panel/renewals/{req.pk}/", {"action": "approve"}, HTTP_HOST="pistonlabs.ir")
            until += datetime.timedelta(days=30 * plan.months)
            with self.platform():
                self.assertEqual(ShopAccount.objects.get(slug="newshop").paid_until, until)

    def test_discount_migration_preserves_configured_prices(self):
        import importlib

        from django.apps import apps
        from django.db import connection

        from .models import Plan

        migration = importlib.import_module("crm.migrations.0019_subscription_terms")
        with self.platform(), connection.schema_editor(atomic=False) as editor:
            Plan.objects.filter(months=12).delete()
            Plan.objects.filter(months=3).update(price=5_900_000)
            Plan.objects.filter(months=1).update(price=2_500_000)
            pack = Plan.objects.create(kind="sms", name="پیامک", months=0, sms_count=500, price=200000)
            migration.add_terms(apps, editor)
            self.assertEqual(Plan.objects.get(months=1).price, 2_500_000)
            self.assertFalse(Plan.objects.filter(months=12).exists())

            Plan.objects.filter(months=1).update(price=2_311_200)
            migration.add_terms(apps, editor)
            migration.add_terms(apps, editor)
            self.assertEqual(Plan.objects.get(months=1).price, 2_300_000)
            self.assertEqual(Plan.objects.get(months=3).price, 5_900_000)
            self.assertEqual(Plan.objects.get(months=12).price, 21_600_000)
            pack.refresh_from_db()
            self.assertEqual((pack.price, pack.sms_count), (200000, 500))

    def test_savings_follow_the_cheapest_active_monthly_price(self):
        from .models import Plan

        with self.platform():
            Plan.objects.create(name="ماهانه ویژه", price=2_000_000, months=1)
            Plan.objects.create(name="قدیمی", price=1, months=1, is_active=False)
            Plan.objects.create(name="پیامک", kind=Plan.KIND_SMS, months=1, price=100)
        page = self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "۲٬۴۰۰٬۰۰۰ تومان تخفیف", count=1)
        self.assertNotContains(page, "۶۰۰٬۰۰۰ تومان تخفیف")
        with self.platform():
            Plan.objects.filter(months=1, kind=Plan.KIND_PLAN).update(is_active=False)
        self.assertNotContains(self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir"), "تومان تخفیف")

    def test_initial_price_preserves_existing_plans_and_sms_packs(self):
        import importlib

        from django.apps import apps
        from django.db import connection

        from .models import Plan

        migration = importlib.import_module("crm.migrations.0018_initial_monthly_plan")
        with self.platform():
            Plan.objects.exclude(months=1).delete()
            Plan.objects.update(price=750000, months=3)
            pack = Plan.objects.create(kind=Plan.KIND_SMS, months=0, sms_count=500, price=200000, name="پیامک")
            with connection.schema_editor(atomic=False) as editor:
                migration.add_monthly_plan(apps, editor)
                self.assertEqual(Plan.objects.get(kind=Plan.KIND_PLAN).price, 750000)
                Plan.objects.filter(kind=Plan.KIND_PLAN).delete()
                migration.add_monthly_plan(apps, editor)
                migration.add_monthly_plan(apps, editor)
            self.assertEqual(Plan.objects.get(kind=Plan.KIND_PLAN).price, 2_311_200)
            pack.refresh_from_db()
            self.assertEqual((pack.price, pack.sms_count), (200000, 500))

    def test_pricing_only_highlights_a_unique_lowest_monthly_rate(self):
        from .models import Plan

        def pricing():
            return self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir")

        with self.platform():
            Plan.objects.filter(kind=Plan.KIND_PLAN).update(is_active=False)
            first = Plan.objects.create(name="سه‌ماهه", months=3, price=900001)
            Plan.objects.create(name="پیامک", kind=Plan.KIND_SMS, sms_count=100, price=100)
        self.assertNotContains(pricing(), "کمترین هزینهٔ ماهانه")
        with self.platform():
            # Same rounded monthly cost, but the first option is a little cheaper.
            Plan.objects.create(name="شش‌ماهه", months=6, price=1800003)
        page = pricing()
        self.assertEqual(page.context["best_plan_id"], first.pk)
        self.assertContains(page, "کمترین هزینهٔ ماهانه", count=1)
        self.assertNotContains(page, 'id="sms-packs"')  # بسته ثابت پیامک دیگر نیست؛ قیمت هر پیامک هنوز تعیین نشده
        with self.platform():
            Plan.objects.create(name="سالانه", months=12, price=3600004)
        self.assertNotContains(pricing(), "کمترین هزینهٔ ماهانه")

    def test_pricing_and_registration_follow_signup_settings(self):
        from . import sitecfg

        sitecfg.save_billing({"trial_days": 0})
        for url in ("/pricing/", "/register/"):
            page = self.client.get(url, HTTP_HOST="pistonlabs.ir")
            self.assertNotContains(page, "رایگان")
            self.assertContains(page, "ثبت‌نام")
        sitecfg.save_billing({"signup_open": False})
        for url in ("/pricing/", "/register/"):
            page = self.client.get(url, HTTP_HOST="pistonlabs.ir")
            self.assertContains(page, "ثبت‌نام آنلاین فعلاً بسته است")
            self.assertNotContains(page, 'href="/register/"')
            self.assertNotContains(page, 'id="id_password"')
            self.assertNotContains(page, "رایگان")

    def test_signup_validation_and_persian_address_digits(self):
        page = self.client.get("/register/", HTTP_HOST="pistonlabs.ir")
        self.assertNotContains(page, 'id="mobile-bar"')
        self.assertContains(page, 'autocomplete="new-password"')
        check = self.client.get("/register/check/", {"slug": "Shop۲"}, HTTP_HOST="pistonlabs.ir").json()
        self.assertFalse(check["ok"])
        self.assertContains(self.signup(slug="Shop۲"), 'id="id_slug_error"')
        check = self.client.get("/register/check/", {"slug": "Moto۱۲٣"}, HTTP_HOST="pistonlabs.ir").json()
        self.assertEqual(check["host"], "moto123.pistonlabs.ir")
        page = self.signup(slug="Moto۱۲٣", accept="")
        self.assertEqual(page.context["form"].cleaned_data["slug"], "moto123")
        self.assertContains(page, 'id="id_accept_error"')
        self.assertContains(page, "برای ساخت حساب، قرارداد استفاده را بخوانید و تیکش را بزنید.")
        self.assertNotContains(page, "Kavir-Motor-1405")
        self.assertFalse(self.tenancy.exists("moto123"))

    def test_signup_creates_the_shop_and_logs_the_owner_in(self):
        from .models import ShopAccount

        self.assertContains(self.client.get("/register/", HTTP_HOST="pistonlabs.ir"), "ثبت‌نام تعمیرگاه")
        check = lambda slug: self.client.get("/register/check/", {"slug": slug}, HTTP_HOST="pistonlabs.ir").json()
        self.assertFalse(check("kavir")["ok"])
        self.assertFalse(check("shop2")["ok"])
        self.assertFalse(check("ab")["ok"])
        self.assertTrue(check("newshop")["ok"])
        resp = self.signup()
        self.assertRedirects(resp, "/register/done/", fetch_redirect_response=False)
        self.assertTrue(self.tenancy.exists("newshop"))
        # «ساخته شد» روی همان pistonlabs.ir، با آدرس و نام کاربری و لینک ورود یک‌بارمصرف
        done = self.client.get("/register/done/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(done, "newshop.pistonlabs.ir")
        self.assertContains(done, "دوباره ثبت‌نام نکنید")
        welcome = done.context["welcome_url"]
        self.assertTrue(welcome.startswith("http://newshop.pistonlabs.ir/welcome/"))
        self.assertRedirects(Client().get("/register/done/", HTTP_HOST="pistonlabs.ir"), "/register/",
                             fetch_redirect_response=False)
        with self.platform():
            acc = ShopAccount.objects.get(slug="newshop")
            self.assertEqual((acc.phone, acc.owner_name, acc.city), ("09121112233", "رضا نوری", "تهران"))
            self.assertEqual(acc.paid_until, timezone.localdate() + datetime.timedelta(days=7))
            self.assertTrue(ActivityLog.objects.filter(text__contains="ثبت‌نام تعمیرگاه تازه").exists())
        with self.tenancy.using("newshop"):
            self.assertFalse(ShopSettings.load().experiment_enabled)
            owner = User.objects.get(username="09121112233")
            self.assertTrue(owner.is_superuser and owner.check_password("Kavir-Motor-1405"))
            self.assertEqual((owner.first_name, ShopSettings.load().name), ("رضا نوری", "رضا موتور"))
            self.assertFalse(ShopAccount.objects.exists())  # حساب‌ها فقط در دیتابیس پلتفرم
        # لینک یک‌بارمصرف ورود
        path = welcome.split("pistonlabs.ir", 1)[1]
        shop = Client()
        self.assertRedirects(shop.get(path, HTTP_HOST="newshop.pistonlabs.ir"), "/?tour=1", fetch_redirect_response=False)
        self.assertEqual(shop.get("/", HTTP_HOST="newshop.pistonlabs.ir").status_code, 200)
        again = Client().get(path, HTTP_HOST="newshop.pistonlabs.ir")
        self.assertRedirects(again, "/login/", fetch_redirect_response=False)
        # لینک یک تعمیرگاه، تعمیرگاه دیگری را باز نمی‌کند
        self.assertEqual(Client().get(path, HTTP_HOST="shop2.pistonlabs.ir").status_code, 302)

    def test_signup_limits(self):
        from django.core.cache import cache

        self.assertTrue(self.signup(website="http://spam").context["form"].non_field_errors())
        self.assertTrue(self.signup(password="123").context["form"].errors.get("password"))
        self.assertTrue(self.signup(slug="www").context["form"].errors.get("slug"))
        self.assertEqual(self.signup(slug="newshop").status_code, 302)
        # هر موبایل یک تعمیرگاه (ثبت‌نام دوباره با همان شماره، تعمیرگاه تکراری نمی‌سازد)
        again = self.signup(slug="other", ip="5.5.5.5")
        self.assertIn("دوباره ثبت‌نام لازم نیست", str(again.context["form"].errors.get("phone")))
        self.assertFalse(self.tenancy.exists("other"))
        # هر آی‌پی حداکثر سه ثبت‌نام در روز
        cache.set("signup:9.9.9.9", 3)
        resp = self.signup(slug="third", phone="09125554433", ip="9.9.9.9")
        self.assertTrue(resp.context["form"].non_field_errors())
        self.assertFalse(self.tenancy.exists("third"))
        with self.settings(WILDCARD_HOSTS=False):
            self.assertContains(self.client.get("/register/", HTTP_HOST="pistonlabs.ir"), "بسته است")
            self.assertNotContains(self.client.get("/", HTTP_HOST="pistonlabs.ir"), 'href="/register/"')

    def test_subscription_warning_grace_and_lock(self):
        self.signup()
        shop = self.shop_client()
        self.set_until("newshop", 2)
        self.assertContains(shop.get("/", HTTP_HOST="newshop.pistonlabs.ir"), "۲ روز دیگر تمام می‌شود")
        self.set_until("newshop", -1)
        page = shop.get("/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(page, "مهلت دارید")
        self.set_until("newshop", -5)
        self.assertRedirects(shop.get("/customers/", HTTP_HOST="newshop.pistonlabs.ir"), "/account/",
                             fetch_redirect_response=False)
        self.assertContains(shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir"), "تا تمدید بسته است")
        # لینک مشتری‌ها و صفحه ورود باز می‌ماند
        with self.tenancy.using("newshop"):
            customer = Customer.objects.create(phone="09120000009")
            bike = Motorcycle.objects.create(customer=customer)
            visit = Visit.objects.create(motorcycle=bike, date=timezone.localdate())
        self.assertEqual(Client().get(f"/j/{visit.token.hex}/", HTTP_HOST="newshop.pistonlabs.ir").status_code, 200)
        self.assertEqual(Client().get("/login/", HTTP_HOST="newshop.pistonlabs.ir").status_code, 200)
        backup = shop.get("/settings/backup/", {"download": "1"}, HTTP_HOST="newshop.pistonlabs.ir")
        self.assertEqual(backup.status_code, 200)  # اطلاعات مال خودشان است
        # تعمیرگاه اصلی و تعمیرگاه بدون اشتراک محدودیت ندارند
        self.assertEqual(Client().get("/login/", HTTP_HOST="kavir.pistonlabs.ir").status_code, 200)
        other = self.shop_client("shop2.pistonlabs.ir", "admin", "pass-12345")
        self.assertEqual(other.get("/customers/", HTTP_HOST="shop2.pistonlabs.ir").status_code, 200)

    def test_renewal_request_and_panel_approval(self):
        from .models import Plan, RenewalRequest, ShopAccount

        self.signup()
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        panel.post("/panel/plans/", {"action": "add", "name": "سه‌ماهه ویژه", "months": "۳", "price": "۱٬۵۰۰٬۰۰۰"},
                   HTTP_HOST="pistonlabs.ir")
        panel.post("/panel/site/", {"section": "billing", "trial_days": "7", "signup_open": "1",
                                    "card_number": "6037991122334455", "card_owner": "Piston Labs"}, HTTP_HOST="pistonlabs.ir")
        with self.platform():
            plan = Plan.objects.get(name="سه‌ماهه ویژه")
        self.assertEqual((plan.months, plan.price), (3, 1500000))
        self.assertContains(self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir"), "۱٬۵۰۰٬۰۰۰")
        shop = self.shop_client()
        page = shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(page, "سه‌ماهه ویژه")
        self.assertContains(page, "۶۰۳۷۹۹۱۱۲۲۳۳۴۴۵۵")
        resp = shop.post("/account/", {"plan": plan.pk, "ref_code": "123456789", "paid_on": jalali_str(timezone.localdate())},
                         HTTP_HOST="newshop.pistonlabs.ir")
        self.assertRedirects(resp, "/account/", fetch_redirect_response=False)
        shop.post("/account/", {"plan": plan.pk, "ref_code": "999999", "paid_on": jalali_str(timezone.localdate())},
                  HTTP_HOST="newshop.pistonlabs.ir")
        with self.platform():
            self.assertEqual(RenewalRequest.objects.count(), 1)
            req = RenewalRequest.objects.get()
            acc = ShopAccount.objects.get(slug="newshop")
        with self.tenancy.using("newshop"):
            self.assertFalse(RenewalRequest.objects.exists())
        # شاگرد نمی‌تواند تمدید بفرستد
        with self.tenancy.using("newshop"):
            User.objects.create_user("worker", password="pass-12345")
        worker = self.shop_client(user="worker", password="pass-12345")
        history = worker.get("/account/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertNotContains(history, "123456789")
        self.assertNotIn("renewals", history.context)
        self.assertContains(shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir"), "123456789")
        self.assertEqual(worker.post("/account/", {"plan": plan.pk}, HTTP_HOST="newshop.pistonlabs.ir").status_code, 404)
        self.assertContains(panel.get("/panel/renewals/", HTTP_HOST="pistonlabs.ir"), "123456789")
        panel.post(f"/panel/renewals/{req.pk}/", {"action": "approve"}, HTTP_HOST="pistonlabs.ir")
        from . import subscription

        expected = acc.paid_until + datetime.timedelta(days=90)
        with self.platform():
            self.assertEqual(ShopAccount.objects.get(slug="newshop").paid_until, expected)
            self.assertEqual(RenewalRequest.objects.get().status, "approved")
        self.assertEqual(subscription.read_until("newshop"), expected)
        # درخواست بعدی رد می‌شود و دلیلش را تعمیرگاه می‌بیند
        shop.post("/account/", {"plan": plan.pk, "ref_code": "555555", "paid_on": jalali_str(timezone.localdate())},
                  HTTP_HOST="newshop.pistonlabs.ir")
        with self.platform():
            second = RenewalRequest.objects.get(status="pending")
        panel.post(f"/panel/renewals/{second.pk}/", {"action": "reject", "note": "واریزی پیدا نشد"}, HTTP_HOST="pistonlabs.ir")
        self.assertContains(shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir"), "واریزی پیدا نشد")
        self.assertEqual(subscription.read_until("newshop"), expected)

    def test_manual_extension_preserves_sms_debit_and_detects_concurrent_date_change(self):
        from django.db.models import F

        from . import subscription
        from .models import ShopAccount

        self.signup()
        host = "pistonlabs.ir"
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST=host)
        url = "/panel/shops/newshop/subscription/"
        data = {"action": "extend", "months": "1"}
        with self.platform():
            acc = ShopAccount.objects.get(slug="newshop")
            ShopAccount.objects.filter(pk=acc.pk).update(sms_credit=50)
        extended = subscription.extended

        def debit(current, months):
            ShopAccount.objects.filter(pk=acc.pk).update(sms_credit=F("sms_credit") - 1)
            return extended(current, months)

        with mock.patch.object(subscription, "extended", side_effect=debit):
            panel.post(url, data, HTTP_HOST=host)
        with self.platform():
            acc.refresh_from_db()
            self.assertEqual(acc.sms_credit, 49)
        self.assertEqual(acc.paid_until, subscription.read_until("newshop"))

        other = extended(acc.paid_until, 3)

        def concurrent(current, months):
            ShopAccount.objects.filter(pk=acc.pk).update(paid_until=other)
            subscription.write_state("newshop", other)
            return extended(current, months)

        with mock.patch.object(subscription, "extended", side_effect=concurrent):
            result = panel.post(url, data, HTTP_HOST=host, follow=True)
        self.assertContains(result, "اشتراک هم‌زمان تغییر کرد")
        with self.platform():
            acc.refresh_from_db()
            self.assertEqual(acc.paid_until, other)
        self.assertEqual(subscription.read_until("newshop"), other)

    def test_pricing_and_panel_subscription_controls(self):
        from . import subscription
        from .models import Plan

        with self.platform():
            Plan.objects.filter(kind=Plan.KIND_PLAN).update(is_active=False)
        self.assertContains(self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir"), "به‌زودی")
        with self.platform():
            Plan.objects.create(name="ماهانه", months=1, price=500000)
            Plan.objects.create(name="قدیمی", months=1, price=1, is_active=False)
        pricing = self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(pricing, "ماهانه")
        self.assertNotContains(pricing, "قدیمی")
        self.assertNotContains(pricing, "۲٬۳۰۰٬۰۰۰")
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        url = "/panel/shops/shop2/subscription/"
        self.assertEqual(panel.post(url, {"action": "extend", "months": "1"}, HTTP_HOST="pistonlabs.ir").status_code, 404)
        panel.post(url, {"action": "start"}, HTTP_HOST="pistonlabs.ir")
        start = timezone.localdate() + datetime.timedelta(days=7)
        self.assertEqual(subscription.read_until("shop2"), start)
        panel.post(url, {"action": "extend", "months": "1"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(subscription.read_until("shop2"), start + datetime.timedelta(days=30))
        panel.post(url, {"action": "date", "until": "1406/01/15"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(jalali_str(subscription.read_until("shop2")), "۱۴۰۶/۰۱/۱۵")
        panel.post(url, {"action": "unlimited"}, HTTP_HOST="pistonlabs.ir")
        self.assertIsNone(subscription.read_until("shop2"))
        self.assertEqual(panel.post("/panel/shops/_main/subscription/", {"action": "start"},
                                    HTTP_HOST="pistonlabs.ir").status_code, 404)


class PlatformReviewFixesTests(PlatformBase):
    def test_worker_does_not_see_payment_history_and_double_approve_counts_once(self):
        from .models import Plan, RenewalRequest, ShopAccount

        self.signup()
        with self.platform():
            # درخواست کارت‌به‌کارت قدیمی بسته پیامک (پیش از شارژ دلخواه) هنوز در پنل تأیید می‌شود
            RenewalRequest.objects.create(account=ShopAccount.objects.get(slug="newshop"), kind=Plan.KIND_SMS,
                                          plan_name="بسته ۵۰۰", sms_count=500, amount=200000, ref_code="777888",
                                          paid_on=timezone.localdate())
        shop = self.shop_client()
        self.assertContains(shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir"), "777888")
        with self.tenancy.using("newshop"):
            User.objects.create_user("worker", password="pass-12345")
        worker = self.shop_client(user="worker", password="pass-12345")
        self.assertNotContains(worker.get("/account/", HTTP_HOST="newshop.pistonlabs.ir"), "777888")
        with self.platform():
            req = RenewalRequest.objects.get()
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        for _ in range(2):  # دو کلیک
            panel.post(f"/panel/renewals/{req.pk}/", {"action": "approve"}, HTTP_HOST="pistonlabs.ir")
        with self.platform():
            self.assertEqual(ShopAccount.objects.get(slug="newshop").sms_credit, 500)

    def test_disabled_shop_sends_no_scheduled_reminders(self):
        from io import StringIO

        self.tenancy.set_disabled("shop2", "test")
        out = StringIO()
        with self.tenancy.using("shop2"):
            self.call("reminders", stdout=out)
        self.assertIn("skipped", out.getvalue())


def fara_reply(value, status=1, text="Ok"):
    """پاسخ ساختگی فراپیامک برای mock کردن urlopen"""
    import io
    import json

    cm = mock.MagicMock()
    cm.__enter__.return_value = io.BytesIO(json.dumps({"Value": value, "RetStatus": status, "StrRetStatus": text}).encode())
    return cm


class FarapayamakSmsTests(PlatformBase):
    BODIES = {"intake": "111", "ready": "222", "reminder": "333"}

    def setUp(self):
        super().setUp()
        from . import sitecfg
        from .models import ShopAccount

        self.sitecfg = sitecfg
        sitecfg.save_sms({"enabled": True, "username": "piston", "password": "secret-pass", "sender": "",
                          "bodies": dict(self.BODIES)})
        with self.platform():
            ShopAccount.objects.create(slug="shop2", shop_name="تعمیرگاه دوم", sms_credit=10)

    def credit(self, slug="shop2"):
        from .models import ShopAccount

        with self.platform():
            return ShopAccount.objects.get(slug=slug).sms_credit

    def set_credit(self, n, slug="shop2"):
        from .models import ShopAccount

        with self.platform():
            ShopAccount.objects.filter(slug=slug).update(sms_credit=n)

    def ok(self):
        return mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: fara_reply("4512345678901234"))

    def payload(self, urlopen, index=-1):
        import json

        req = urlopen.call_args_list[index].args[0]
        return req.full_url.rsplit("/", 1)[-1], json.loads(req.data)

    def panel(self):
        c = Client()
        c.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        return c

    def test_pattern_send_charges_the_shop_and_refunds_failures(self):
        from . import sms

        args = ["علی;رضا", "هوندا", "۱۲۰٬۰۰۰", "Ab3dE9xQ", "تعمیرگاه دوم ۰۲۱۵۵"]
        shown = sms.render_pattern("ready", [sms._arg(a) for a in args])
        self.assertIn("pistonlabs.ir/j/Ab3dE9xQ ببینید", shown)
        cost = sms.parts(shown)
        self.assertEqual(cost, 3)
        # قانون‌های فراپیامک: متن الگو با فعل تمام شود؛ لینک سایت در متن ثابت باشد، نه داخل متغیر
        for kind, (label, text) in sms.PATTERNS.items():
            self.assertTrue(text.endswith(("ید.", "است.", "شد.")), kind)
            self.assertEqual(sorted(int(n) for n in set(re.findall(r"\{(\d)\}", text))),
                             list(range(sms.var_count(kind))), kind)
            if kind in sms.LINK_VAR:
                self.assertIn("{site}/j/{%d}" % sms.LINK_VAR[kind], text)
            self.assertNotIn("کارت", text, kind)  # فراپیامک: شماره کارت/حساب در الگو ممنوع
        with self.ok() as urlopen, self.tenancy.using("shop2"):
            self.assertTrue(sms.can_send("ready"))
            self.assertFalse(sms.can_send("debt"))  # نه الگو دارد نه شماره خط
            self.assertEqual(sms.send("09121234567", "متن آزاد", "ready", args), (True, ""))
        method, body = self.payload(urlopen)
        self.assertEqual(method, "BaseServiceNumber")
        self.assertEqual((body["bodyId"], body["to"], body["username"]), (222, "09121234567", "piston"))
        self.assertEqual(body["text"].split(";")[0], "علی،رضا")  # «؛» جداکننده است و در متغیر نمی‌ماند
        self.assertEqual(len(body["text"].split(";")), 5)
        self.assertEqual(self.credit(), 10 - cost)
        # ارسال ناموفق: اعتبار برمی‌گردد و دلیل نشان داده می‌شود
        with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: fara_reply("35", 35, "BlackList")), \
                self.tenancy.using("shop2"):
            ok, error = sms.send("09121234567", "متن", "ready", args)
        self.assertFalse(ok)
        self.assertIn("فهرست سیاه", error)
        with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: fara_reply("-10")), self.tenancy.using("shop2"):
            self.assertFalse(sms.send("09121234567", "متن", "ready", args)[0])
        self.assertEqual(self.credit(), 10 - cost)
        # بدون اعتبار: اصلاً به فراپیامک وصل نمی‌شود و ارسال از گوشی می‌ماند
        self.set_credit(1)
        with self.ok() as urlopen, self.tenancy.using("shop2"):
            self.assertEqual(sms.send("09121234567", "متن", "ready", args), (False, sms.NO_CREDIT))
            self.set_credit(0)
            self.assertFalse(sms.can_send("ready"))
            self.assertFalse(sms.auto_send_enabled())
            urlopen.assert_not_called()
        self.assertEqual(self.credit(), 0)

    def test_main_shop_is_unlimited_and_panel_off_means_phone(self):
        from . import sms

        with self.ok() as urlopen:
            self.assertIsNone(sms.credit())
            self.assertTrue(sms.can_send("intake"))
            self.assertEqual(sms.send("09121234567", "x", "intake", ["علی", "هوندا", "کویر", "۱۲", "link"]), (True, ""))
        self.assertEqual(self.payload(urlopen)[1]["bodyId"], 111)
        self.sitecfg.save_sms(dict(self.sitecfg.sms(), enabled=False))
        with self.ok() as urlopen:
            self.assertEqual(sms.mode(), "console")  # تنظیم قدیمی سرور (تست: console)
            with self.tenancy.using("shop2"):
                self.assertEqual(sms.mode(), "console")
                self.assertEqual(sms.send("09121234567", "x", "ready", ["a"] * 5), (True, ""))
            urlopen.assert_not_called()
        self.assertEqual(self.credit(), 10)

    def test_intake_and_ready_sms_go_out_automatically_in_a_shop(self):
        from .models import Customer, Motorcycle, Visit

        with self.tenancy.using("shop2"):
            customer = Customer.objects.create(phone="09125556677", first_name="سارا", sms_consent=True)
            bike = Motorcycle.objects.create(customer=customer, model="یاماها")
        shop = self.shop_client(host="shop2.pistonlabs.ir", user="admin", password="pass-12345")
        with self.ok() as urlopen:
            resp = shop.post("/jobs/new/", {"phone": "09125556677", "motorcycle": str(bike.pk),
                                            "date": jalali_str(timezone.localdate()), "sms_consent": "on"},
                             HTTP_HOST="shop2.pistonlabs.ir")
            self.assertEqual(resp.status_code, 302, resp.content[:300])
            with self.tenancy.using("shop2"):
                visit = Visit.objects.get()
            method, body = self.payload(urlopen)
            self.assertEqual((method, body["bodyId"], body["to"]), ("BaseServiceNumber", 111, "09125556677"))
            name, model, shop_name, number, code = body["text"].split(";")
            self.assertEqual((name, shop_name), ("سارا", "تعمیرگاه دوم"))
            self.assertEqual(len(code), 8)  # فقط کد لینک کوتاه؛ خود لینک در متن ثابت الگوست
            shop.post(f"/jobs/{visit.pk}/status/", {"status": "ready"}, HTTP_HOST="shop2.pistonlabs.ir")
            ready = self.payload(urlopen)[1]
            self.assertEqual(ready["bodyId"], 222)
            self.assertEqual(ready["text"].split(";")[3], code)  # همان کار، همان کد
            self.assertEqual(urlopen.call_count, 2)
        self.assertLess(self.credit(), 10)
        # pistonlabs.ir/j/<کد> → صفحه همان کار در همان تعمیرگاه
        resp = Client().get(f"/j/{code}", HTTP_HOST="pistonlabs.ir")
        self.assertRedirects(resp, f"http://shop2.pistonlabs.ir/j/{visit.token.hex}/", fetch_redirect_response=False)
        self.assertEqual(Client().get("/j/zzzzzzzz", HTTP_HOST="pistonlabs.ir").status_code, 404)
        page = Client().get(f"/j/{visit.token.hex}/", HTTP_HOST="shop2.pistonlabs.ir")
        self.assertContains(page, "یاماها")

    def test_panel_sms_settings_test_send_and_shop_credit(self):
        panel = self.panel()
        page = panel.get("/panel/sms/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "با شماره کار {3} پذیرش شد.")
        self.assertContains(page, "وضعیت تعمیر را در pistonlabs.ir/j/{4} ببینید.")
        self.assertContains(page, "تعمیرگاه دوم")
        self.assertNotContains(page, "secret-pass")
        data = {"enabled": "1", "username": "piston", "password": "", "sender": "", "body_intake": "۴۴۴",
                "body_ready": "222", "body_reminder": ""}
        resp = panel.post("/panel/sms/", data, HTTP_HOST="pistonlabs.ir")
        self.assertRedirects(resp, "/panel/sms/?saved=1", fetch_redirect_response=False)
        cfg = self.sitecfg.sms()
        self.assertEqual(cfg["password"], "secret-pass")  # رمز خالی یعنی همان قبلی
        self.assertEqual(cfg["bodies"], {"intake": "444", "ready": "222"})
        self.assertContains(panel.post("/panel/sms/", dict(data, username=""), HTTP_HOST="pistonlabs.ir"), "نام کاربری")
        with self.ok() as urlopen:
            resp = panel.post("/panel/sms/", {"action": "test", "phone": "۰۹۱۲۱۲۳۴۵۶۷", "kind": "ready"},
                              HTTP_HOST="pistonlabs.ir")
        self.assertContains(resp, "فرستاده شد")
        self.assertEqual(self.payload(urlopen)[1]["to"], "09121234567")
        self.assertEqual(self.credit(), 10)  # آزمایشی از اعتبار تعمیرگاه کم نمی‌شود
        panel.post("/panel/shops/shop2/sms/", {"count": "۵۰۰"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(self.credit(), 510)
        panel.post("/panel/shops/shop2/sms/", {"count": "-1000"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(self.credit(), 0)
        self.assertEqual(panel.post("/panel/shops/_main/sms/", {"count": "5"}, HTTP_HOST="pistonlabs.ir").status_code, 404)
        # بدون ورود به پنل نه
        self.assertEqual(Client().get("/panel/sms/", HTTP_HOST="pistonlabs.ir").status_code, 302)

    def test_sms_price_free_topup_and_legacy_pack_approval(self):
        from .models import Plan, RenewalRequest, ShopAccount

        self.signup()
        panel = self.panel()
        bad = panel.post("/panel/sms/", {"action": "price", "base": "abc", "markup": "50"}, HTTP_HOST="pistonlabs.ir")
        self.assertContains(bad, "نرخ هر پیامک")
        panel.post("/panel/sms/", {"action": "price", "base": "۱۰۰", "markup": "۵۰"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(self.sitecfg.sms_price()["unit"], 150)
        self.assertContains(panel.get("/panel/sms/", HTTP_HOST="pistonlabs.ir"), "هر پیامک ۱۵۰ تومان")
        panel.post("/panel/plans/", {"action": "add", "kind": "plan", "name": "ماهانه", "amount": "۱", "price": "۵۰۰٬۰۰۰"},
                   HTTP_HOST="pistonlabs.ir")
        with self.platform():
            plan = Plan.objects.get(name="ماهانه")
            Plan.objects.create(kind="sms", name="بسته ۵۰۰", sms_count=500, months=0, price=200000)
            until = ShopAccount.objects.get(slug="newshop").paid_until
        pricing = self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(pricing, "هر مبلغی که بخواهید")
        self.assertContains(pricing, "۱۵۰ تومان")
        self.assertNotContains(pricing, "بسته ۵۰۰")
        shop = self.shop_client()
        self.assertContains(shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir"), "/wallet/")
        page = shop.get("/wallet/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(page, "هر پیامک ۱۵۰ تومان")
        self.assertContains(page, "پرداخت آنلاین فعلاً فعال نیست")  # شارژ فقط با درگاه
        self.assertNotContains(page, "بسته ۵۰۰")
        today = jalali_str(timezone.localdate())
        # بسته پیامک کارت‌به‌کارت دیگر پذیرفته نمی‌شود؛ تمدید اشتراک مثل قبل
        shop.post("/account/", {"kind": "sms", "plan": plan.pk, "ref_code": "111111", "paid_on": today},
                  HTTP_HOST="newshop.pistonlabs.ir")
        with self.platform():
            self.assertFalse(RenewalRequest.objects.exists())
            legacy = RenewalRequest.objects.create(account=ShopAccount.objects.get(slug="newshop"), kind="sms",
                                                   plan_name="بسته ۵۰۰", sms_count=500, amount=200000,
                                                   ref_code="222222", paid_on=timezone.localdate())
        self.assertContains(shop.get("/wallet/", HTTP_HOST="newshop.pistonlabs.ir"), "منتظر تأیید")
        shop.post("/account/", {"kind": "plan", "plan": plan.pk, "ref_code": "333333", "paid_on": today},
                  HTTP_HOST="newshop.pistonlabs.ir")
        with self.platform():
            self.assertEqual(RenewalRequest.objects.count(), 2)
        panel.post(f"/panel/renewals/{legacy.pk}/", {"action": "approve"}, HTTP_HOST="pistonlabs.ir")
        repeated = panel.post(f"/panel/renewals/{legacy.pk}/", {"action": "approve"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(repeated.status_code, 302)
        self.assertEqual(self.credit("newshop"), 500)
        with self.platform():
            self.assertEqual(ShopAccount.objects.get(slug="newshop").paid_until, until)
        wallet = shop.get("/wallet/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(wallet, "۵۰۰ <small>پیامک</small>", html=False)
        self.assertContains(wallet, "تأیید شد")

    def test_sms_credit_pill_at_the_top_for_owners(self):
        from django.contrib.auth.models import User

        with self.tenancy.using("shop2"):
            User.objects.create_user("worker", password="pass-12345")
        owner = self.shop_client("shop2.pistonlabs.ir", "admin", "pass-12345")
        for credit, tone in ((120, "green"), (5, "amber"), (0, "rose")):
            self.set_credit(credit)
            page = owner.get("/", HTTP_HOST="shop2.pistonlabs.ir").content.decode()
            self.assertIn(f"sms-pill tone-{tone}", page)
            self.assertIn('href="/wallet/"', page)
        self.set_credit(120)
        self.assertContains(owner.get("/customers/", HTTP_HOST="shop2.pistonlabs.ir"), "۱۲۰</b>")
        worker = self.shop_client("shop2.pistonlabs.ir", "worker", "pass-12345")
        self.assertNotContains(worker.get("/", HTTP_HOST="shop2.pistonlabs.ir"), "sms-pill")
        # پنل پیامک خاموش (ارسال از گوشی): اعتباری هم نشان داده نمی‌شود
        self.sitecfg.save_sms(dict(self.sitecfg.sms(), enabled=False))
        self.assertNotContains(owner.get("/", HTTP_HOST="shop2.pistonlabs.ir"), "sms-pill")

    def test_wallet_logs_sends_and_is_owner_only(self):
        from django.contrib.auth.models import User

        from . import sms
        from .models import SmsLog

        args = ["علی", "هوندا", "۱۲۰٬۰۰۰", "Ab3dE9xQ", "تعمیرگاه دوم"]
        with self.ok(), self.tenancy.using("shop2"):
            self.assertTrue(sms.send("09121234567", "متن", "ready", args)[0])
        self.set_credit(0)
        with self.ok(), self.tenancy.using("shop2"):
            self.assertEqual(sms.send("09127654321", "متن", "ready", args), (False, sms.NO_CREDIT))
            logs = list(SmsLog.objects.order_by("id").values_list("phone", "kind", "ok"))
            User.objects.create_user("worker", password="pass-12345")
        self.assertEqual(logs, [("09121234567", "ready", True), ("09127654321", "ready", False)])
        with self.tenancy.using(self.tenancy.PLATFORM):
            self.assertFalse(SmsLog.objects.exists())  # سابقه در دیتابیس خود تعمیرگاه می‌ماند، نه پلتفرم
        owner = self.shop_client("shop2.pistonlabs.ir", "admin", "pass-12345")
        page = owner.get("/wallet/", HTTP_HOST="shop2.pistonlabs.ir")
        self.assertContains(page, "آماده تحویل")
        self.assertContains(page, "نرفت")
        self.assertContains(page, "اعتبار تمام شده")
        self.assertContains(owner.get("/", HTTP_HOST="shop2.pistonlabs.ir"), "اعتبار پیامک تمام شده")
        self.assertContains(owner.get("/more/", HTTP_HOST="shop2.pistonlabs.ir"), "کیف پول پیامک")
        worker = self.shop_client("shop2.pistonlabs.ir", "worker", "pass-12345")
        self.assertNotEqual(worker.get("/wallet/", HTTP_HOST="shop2.pistonlabs.ir").status_code, 200)
        self.assertNotContains(worker.get("/", HTTP_HOST="shop2.pistonlabs.ir"), "اعتبار پیامک")
        # تعمیرگاه اصلی: نامحدود؛ بدون حساب اشتراک، خرید ممکن نیست
        main = Client()
        main.force_login(User.objects.create_user("boss-main", is_staff=True))
        self.assertContains(main.get("/wallet/"), "نامحدود")
        self.assertEqual(main.post("/wallet/topup/", {"amount": "100000"}).status_code, 404)


def gateway_reply(body):
    """پاسخ ساختگی درگاه (زرین‌پال/زیبال) برای mock کردن urlopen"""
    import io
    import json

    cm = mock.MagicMock()
    cm.__enter__.return_value = io.BytesIO(json.dumps(body).encode())
    return cm


class OnlinePaymentTests(PlatformBase):
    MERCHANT = "12345678-abcd-abcd-abcd-1234567890ab"
    AUTHORITY = "A000000000000000000000000000000000123"

    def setUp(self):
        super().setUp()
        from . import sitecfg
        from .models import Plan

        self.sitecfg = sitecfg
        sitecfg.save_gateway({"enabled": True, "provider": "zarinpal", "merchant": self.MERCHANT, "sandbox": False})
        self.signup()
        with self.platform():
            self.monthly = Plan.objects.create(kind="plan", name="ماهانه", months=1, price=500000)
            self.pack = Plan.objects.create(kind="sms", name="بسته ۵۰۰", months=0, sms_count=500, price=200000)
        self.shop = self.shop_client()

    def gateway(self, calls, verify=100, request_ok=True, zibal_amount=None, down=False):
        import json
        import urllib.error

        def reply(req, timeout=None):
            body = json.loads(req.data)
            calls.append((req.full_url, body))
            url = req.full_url
            if down and url.endswith(("verify.json", "v1/verify")):
                raise urllib.error.URLError("timed out")
            if url.endswith("request.json"):
                if not request_ok:
                    return gateway_reply({"data": [], "errors": {"code": -9, "message": "The input params invalid, validation error.",
                                                                 "validations": [{"callback_url": "The callback url format is invalid."}]}})
                return gateway_reply({"data": {"code": 100, "message": "Success", "authority": self.AUTHORITY}, "errors": []})
            if url.endswith("verify.json"):
                if verify in (100, 101):
                    return gateway_reply({"data": {"code": verify, "ref_id": 987654, "card_pan": "603799******1234"}, "errors": []})
                return gateway_reply({"data": [], "errors": {"code": verify, "message": "failed"}})
            if url.endswith("v1/request"):
                return gateway_reply({"result": 100, "trackId": 555666, "message": "success"})
            if url.endswith("v1/verify"):
                return gateway_reply({"result": verify, "amount": 2000000 if zibal_amount is None else zibal_amount,
                                      "refNumber": 112233, "cardNumber": "6219****5678", "status": 1})
            raise AssertionError(url)

        return mock.patch("urllib.request.urlopen", side_effect=reply)

    def pay(self, plan, kind="plan"):
        return self.shop.post("/account/pay/", {"kind": kind, "plan": plan.pk}, HTTP_HOST="newshop.pistonlabs.ir")

    def topup(self, amount):
        return self.shop.post("/wallet/topup/", {"amount": amount}, HTTP_HOST="newshop.pistonlabs.ir")

    def last(self):
        from .models import OnlinePayment

        with self.platform():
            return OnlinePayment.objects.select_related("account").latest("id")

    def test_zarinpal_renewal_is_verified_and_applied_once(self):
        from . import subscription
        from .models import RenewalRequest, ShopAccount

        page = self.shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(page, "پرداخت آنلاین")
        self.assertContains(page, 'formaction="/account/pay/"')
        with self.platform():
            before = ShopAccount.objects.get(slug="newshop").paid_until
        calls = []
        with self.gateway(calls):
            resp = self.pay(self.monthly)
        go = f"/pay/go/{self.last().code}/"
        self.assertRedirects(resp, "http://pistonlabs.ir" + go, fetch_redirect_response=False)  # از دامنه اصلی، نه زیردامنه
        hop = self.client.get(go, HTTP_HOST="pistonlabs.ir")
        self.assertContains(hop, "https://payment.zarinpal.com/pg/StartPay/" + self.AUTHORITY)
        self.assertEqual(hop["Referrer-Policy"], "origin")  # زرین‌پال دامنه ثبت‌شده را از Referer می‌فهمد
        url, body = calls[0]
        self.assertEqual(url, "https://payment.zarinpal.com/pg/v4/payment/request.json")
        self.assertEqual((body["merchant_id"], body["amount"]), (self.MERCHANT, 5000000))  # ریال، واحد پیش‌فرض زرین‌پال
        self.assertNotIn("currency", body)
        self.assertEqual(body["metadata"], {"mobile": "09121112233"})
        pay = self.last()
        self.assertEqual((pay.status, pay.token, pay.amount, pay.account.slug), ("pending", self.AUTHORITY, 500000, "newshop"))
        self.assertTrue(body["callback_url"].endswith(f"pistonlabs.ir/pay/back/{pay.code}/"))
        self.assertTrue(body["callback_url"].startswith("http://pistonlabs.ir/"))  # دامنه سایت، نه زیردامنه تعمیرگاه
        back = f"/pay/back/{pay.code}/?Authority={self.AUTHORITY}&Status=OK"
        calls.clear()
        with self.gateway(calls):
            done = self.client.get(back, HTTP_HOST="pistonlabs.ir")
            again = self.client.get(back, HTTP_HOST="pistonlabs.ir")  # رفرش صفحه
        self.assertContains(done, "تمدید شد")
        self.assertContains(done, "۹۸۷۶۵۴")
        self.assertContains(done, "newshop.pistonlabs.ir/account/")
        self.assertContains(again, "تمدید شد")
        self.assertEqual(len(calls), 1)  # بار دوم دوباره استعلام و تمدید نمی‌شود
        self.assertRedirects(self.client.get(go, HTTP_HOST="pistonlabs.ir"), back.split("?")[0],
                             fetch_redirect_response=False)  # پرداخت‌شده دوباره به بانک نمی‌رود
        self.assertEqual(calls[0][1], {"merchant_id": self.MERCHANT, "amount": 5000000, "authority": self.AUTHORITY})
        with self.platform():
            acc = ShopAccount.objects.get(slug="newshop")
            req = RenewalRequest.objects.get(account=acc)
        self.assertEqual(acc.paid_until, subscription.extended(before, 1))
        self.assertEqual(subscription.read_until("newshop"), acc.paid_until)
        self.assertEqual((req.status, req.ref_code, req.note, req.amount), ("approved", "987654", "پرداخت آنلاین", 500000))
        self.assertEqual(self.last().renewal_id, req.pk)
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        self.assertContains(panel.get("/panel/payment/", HTTP_HOST="pistonlabs.ir"), "پرداخت شد")
        self.assertContains(panel.get("/panel/renewals/", HTTP_HOST="pistonlabs.ir"), "درگاه زرین‌پال")

    def test_failed_cancelled_tampered_and_retried_payments(self):
        from django.contrib.auth.models import User

        from .models import OnlinePayment, RenewalRequest, ShopAccount

        with self.platform():
            before = ShopAccount.objects.get(slug="newshop").paid_until
        calls = []
        # لغو در درگاه: استعلامی هم نمی‌شود
        with self.gateway(calls):
            self.pay(self.monthly)
            pay = self.last()
            page = self.client.get(f"/pay/back/{pay.code}/?Authority={self.AUTHORITY}&Status=NOK", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "ناموفق")
        self.assertEqual(self.last().status, "failed")
        self.assertEqual(len(calls), 1)
        # شناسه دست‌کاری‌شده
        with self.gateway(calls):
            self.pay(self.monthly)
            pay = self.last()
            self.client.get(f"/pay/back/{pay.code}/?Authority=A999&Status=OK", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(self.last().status, "failed")
        # درگاه می‌گوید پرداخت نشده
        with self.gateway(calls, verify=-51):
            self.pay(self.monthly)
            pay = self.last()
            self.client.get(f"/pay/back/{pay.code}/?Authority={self.AUTHORITY}&Status=OK", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(self.last().status, "failed")
        self.assertIn("ناموفق", self.last().error)
        # درگاه جواب نداد: منتظر می‌ماند و با «دوباره بررسی کن» تمام می‌شود
        with self.gateway(calls, down=True):
            self.pay(self.monthly)
            pay = self.last()
            wait = self.client.get(f"/pay/back/{pay.code}/?Authority={self.AUTHORITY}&Status=OK", HTTP_HOST="pistonlabs.ir")
        self.assertContains(wait, "هنوز معلوم نیست")
        self.assertEqual(self.last().status, "pending")
        with self.platform():
            self.assertFalse(RenewalRequest.objects.exists())
            self.assertEqual(ShopAccount.objects.get(slug="newshop").paid_until, before)
        with self.gateway(calls, verify=101):
            self.client.get(f"/pay/back/{pay.code}/?Authority={self.AUTHORITY}&Status=OK", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(self.last().status, "paid")
        with self.platform():
            self.assertEqual(RenewalRequest.objects.count(), 1)
        self.assertEqual(self.client.get("/pay/back/nosuchpaymentcode123456/", HTTP_HOST="pistonlabs.ir").status_code, 404)
        self.assertEqual(self.client.get("/pay/back/x/", HTTP_HOST="pistonlabs.ir").status_code, 404)
        # بسته پیامک با شناسه پلن اشتراک (یا برعکس) پذیرفته نمی‌شود
        with self.platform():
            count = OnlinePayment.objects.count()
        with self.gateway(calls):
            self.pay(self.pack, kind="plan")
        with self.platform():
            self.assertEqual(OnlinePayment.objects.count(), count)
        # درگاه مرچنت را قبول نکرد
        with self.gateway(calls, request_ok=False):
            failed = self.pay(self.monthly)
        self.assertRedirects(failed, "/account/", fetch_redirect_response=False)
        self.assertEqual(self.last().status, "failed")
        self.assertIn("callback_url: The callback url format is invalid.", self.last().error)  # علت دقیق -9
        # شاگرد نمی‌تواند پرداخت را شروع کند
        with self.tenancy.using("newshop"):
            User.objects.create_user("worker", password="pass-12345")
        worker = self.shop_client(user="worker", password="pass-12345")
        with self.gateway(calls):
            denied = worker.post("/account/pay/", {"kind": "plan", "plan": self.monthly.pk}, HTTP_HOST="newshop.pistonlabs.ir")
        self.assertFalse(denied.get("Location", "").startswith("https://"))
        with self.platform():
            self.assertEqual(OnlinePayment.objects.filter(requested_by="worker").count(), 0)
        # حالت آزمایشی: تعمیرگاه‌ها دکمه را نمی‌بینند و نمی‌توانند پرداخت کنند
        self.sitecfg.save_gateway({"enabled": True, "provider": "zarinpal", "merchant": self.MERCHANT, "sandbox": True})
        self.assertNotContains(self.shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir"), "پرداخت آنلاین")
        self.assertEqual(self.pay(self.monthly).status_code, 404)

    def test_zibal_sms_topup_and_panel_test_payment(self):
        from .models import OnlinePayment, RenewalRequest, ShopAccount

        self.sitecfg.save_gateway({"enabled": True, "provider": "zibal", "merchant": "mymerchant", "sandbox": False})
        self.assertContains(self.shop.get("/wallet/", HTTP_HOST="newshop.pistonlabs.ir"), "قیمت پیامک هنوز اعلام نشده")
        self.sitecfg.save_sms_price({"base": 100, "markup": 50})  # هر پیامک ۱۵۰ تومان
        page = self.shop.get("/wallet/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(page, "شارژ فوری")
        self.assertContains(page, "۶۶۶ پیامک")  # ۱۰۰٬۰۰۰ ÷ ۱۵۰
        calls = []
        with self.gateway(calls):
            small = self.topup("۵٬۰۰۰")
            self.assertRedirects(small, "/wallet/", fetch_redirect_response=False)
            self.assertEqual(calls, [])  # کمتر از حداقل شارژ
            resp = self.topup("۲۰۰٬۰۰۰")
        pay = self.last()
        self.assertRedirects(resp, f"http://pistonlabs.ir/pay/go/{pay.code}/", fetch_redirect_response=False)
        self.assertContains(self.client.get(f"/pay/go/{pay.code}/", HTTP_HOST="pistonlabs.ir"),
                            "https://gateway.zibal.ir/start/555666")
        self.assertEqual((pay.kind, pay.sms_count, pay.amount), ("sms", 1333, 200000))
        self.sitecfg.save_sms_price({"base": 200, "markup": 50})  # تغییر قیمت بعد از شروع پرداخت اثری ندارد
        self.assertEqual(calls[0][0], "https://gateway.zibal.ir/v1/request")
        self.assertEqual((calls[0][1]["merchant"], calls[0][1]["amount"], calls[0][1]["orderId"]), ("mymerchant", 2000000, pay.code))
        with self.gateway(calls):
            done = self.client.get(f"/pay/back/{pay.code}/?success=1&trackId=555666&orderId={pay.code}&status=2",
                                   HTTP_HOST="pistonlabs.ir")
        self.assertContains(done, "اضافه شد")
        self.assertContains(done, "newshop.pistonlabs.ir/wallet/")
        self.assertEqual(calls[-1][1], {"merchant": "mymerchant", "trackId": 555666})
        with self.platform():
            self.assertEqual(ShopAccount.objects.get(slug="newshop").sms_credit, 1333)
            self.assertEqual(RenewalRequest.objects.get().kind, "sms")
        # مبلغ برگشتی درگاه با سفارش یکی نیست → اعمال نمی‌شود
        with self.gateway(calls, zibal_amount=10000):
            self.topup("۲۰۰٬۰۰۰")
            pay = self.last()
            self.client.get(f"/pay/back/{pay.code}/?success=1&trackId=555666", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(self.last().status, "failed")
        with self.platform():
            self.assertEqual(ShopAccount.objects.get(slug="newshop").sms_credit, 1333)
        # پنل: مرچنت خالی یعنی همان قبلی؛ پرداخت آزمایشی به حساب هیچ تعمیرگاهی چیزی اضافه نمی‌کند
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        bad = panel.post("/panel/payment/", {"provider": "zarinpal", "merchant": "short", "enabled": "1"}, HTTP_HOST="pistonlabs.ir")
        self.assertContains(bad, "۳۶ حرف")
        panel.post("/panel/payment/", {"provider": "zibal", "merchant": "", "sandbox": "1"}, HTTP_HOST="pistonlabs.ir")
        cfg = self.sitecfg.gateway()
        self.assertEqual((cfg["provider"], cfg["merchant"], cfg["sandbox"], cfg["enabled"]), ("zibal", "mymerchant", True, False))
        with self.gateway(calls):
            start = panel.post("/panel/payment/", {"action": "test"}, HTTP_HOST="pistonlabs.ir")
            test = self.last()
            self.assertEqual(start["Location"], f"http://pistonlabs.ir/pay/go/{test.code}/")
            self.assertIsNone(test.account)
            self.assertEqual(calls[-1][1]["amount"], 10000)
            page = self.client.get(f"/pay/back/{test.code}/?success=1&trackId=555666", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "آزمایشی")
        self.assertEqual(self.last().status, "failed")  # مبلغ ساختگی درگاه ۲٬۰۰۰٬۰۰۰ ریال است، نه ۱۰٬۰۰۰
        with self.gateway(calls, zibal_amount=10000):
            panel.post("/panel/payment/", {"action": "test"}, HTTP_HOST="pistonlabs.ir")
            test = self.last()
            page = self.client.get(f"/pay/back/{test.code}/?success=1&trackId=555666", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "موفق بود")
        self.assertEqual(self.last().status, "paid")
        with self.platform():
            self.assertEqual(RenewalRequest.objects.count(), 1)
            self.assertEqual(ShopAccount.objects.get(slug="newshop").sms_credit, 1333)
            self.assertEqual(OnlinePayment.objects.filter(account=None).count(), 2)


class GatewayReadinessPagesTests(PlatformBase):
    """درگاه پرداخت صفحه قوانین/بازگشت وجه و تماس با نشانی می‌خواهد."""

    def test_terms_and_contact_pages_with_address(self):
        home = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(home, 'href="/terms/"')
        self.assertContains(home, 'href="/contact/"')
        self.assertContains(self.client.get("/terms/", HTTP_HOST="pistonlabs.ir"), "بازگشت وجه")
        # بدون / آخر هم صفحه خود سایت است، نه تعمیرگاه اصلی
        for path in ("/terms", "/contact", "/pricing", "/register", "/panel"):
            self.assertRedirects(self.client.get(path, HTTP_HOST="pistonlabs.ir"), path + "/", status_code=301,
                                 fetch_redirect_response=False)
        self.assertRedirects(self.client.get("/pricing", {"a": "1"}, HTTP_HOST="pistonlabs.ir"), "/pricing/?a=1", status_code=301,
                             fetch_redirect_response=False)
        old_link = self.client.get("/j/" + "a" * 32, HTTP_HOST="pistonlabs.ir")  # لینک پیامک قدیمی: همچنان تعمیرگاه اصلی
        self.assertEqual(old_link["Location"], "https://kavir.pistonlabs.ir/j/" + "a" * 32)
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        panel.post("/panel/site/", {"instagram": "piston.labs", "phone": "۰۲۱۱۲۳۴۵۶۷۸", "address": " تهران،   خیابان آزادی "},
                   HTTP_HOST="pistonlabs.ir")
        page = self.client.get("/contact/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "تهران، خیابان آزادی")
        self.assertContains(page, "tel:02112345678")
        self.assertContains(page, "trustseal.enamad.ir")


class LandingExtrasTests(PlatformBase):
    """دموی یک‌کلیکی، پشتیبانی شناور و امتیاز واقعی تعمیرگاه‌ها."""

    def owner(self):
        self.signup()
        return self.shop_client()

    def age_account(self, days):
        from .models import ShopAccount

        with self.platform():
            ShopAccount.objects.filter(slug="newshop").update(created_at=timezone.now() - datetime.timedelta(days=days))

    def test_one_click_demo(self):
        from io import StringIO

        self.call("create_tenant", "demo", demo=True, stdout=StringIO())
        home = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(home, "http://demo.pistonlabs.ir/try/")
        self.assertContains(home, "امتحان دمو")
        self.assertRedirects(self.client.get("/demo/", HTTP_HOST="pistonlabs.ir"), "http://demo.pistonlabs.ir/try/",
                             fetch_redirect_response=False)
        with self.tenancy.using("demo"):  # دمو از همان اول زنده است: پول امروز دارد، انبار منفی ندارد، نام‌ها رسمی‌اند
            self.assertEqual(Payment.objects.filter(date=timezone.localdate()).count(), 3)
            self.assertFalse([p.name for p in Part.objects.all() if p.stock < 0])
            self.assertTrue(Customer.objects.first().formal_name.startswith("آقای "))
        self.assertContains(self.client.get("/login/", HTTP_HOST="demo.pistonlabs.ir"), "ورود سریع به دمو")
        visitor = Client()
        self.assertRedirects(visitor.get("/try/", HTTP_HOST="demo.pistonlabs.ir"), "/", fetch_redirect_response=False)
        page = visitor.get("/", HTTP_HOST="demo.pistonlabs.ir")
        self.assertContains(page, "نسخه نمایشی")
        self.assertContains(page, "http://pistonlabs.ir/register/")
        self.assertNotEqual(visitor.get("/manage/", HTTP_HOST="demo.pistonlabs.ir").status_code, 200)  # مدیریت پیشرفته بسته
        # فقط در دمو؛ در تعمیرگاه واقعی هیچ‌کس بی‌رمز وارد نمی‌شود
        self.assertEqual(Client().get("/try/", HTTP_HOST="shop2.pistonlabs.ir").status_code, 404)
        self.assertNotContains(self.client.get("/login/", HTTP_HOST="shop2.pistonlabs.ir"), "ورود سریع")

    def test_support_button_banner_and_in_app_card(self):
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        bad = panel.post("/panel/site/", {"telegram": "bad id!"}, HTTP_HOST="pistonlabs.ir")
        self.assertContains(bad, "آیدی تلگرام")
        panel.post("/panel/site/", {"telegram": "https://t.me/piston_help", "support_hours": "هر روز ۱۰ تا ۲۲",
                                    "whatsapp": "۰۹۱۲۱۲۳۴۵۶۷"}, HTTP_HOST="pistonlabs.ir")
        home = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        for text in ("support-fab", "https://t.me/piston_help", "هر روز ۱۰ تا ۲۲", "جوابتان را پیدا نکردید", "https://wa.me/989121234567"):
            self.assertContains(home, text)
        self.assertContains(self.client.get("/pricing/", HTTP_HOST="pistonlabs.ir"), "support-fab")
        shop = self.owner()
        self.assertContains(shop.get("/more/", HTTP_HOST="newshop.pistonlabs.ir"), "پشتیبانی پیستون")

    def test_ratings_are_real_and_need_permission_to_show(self):
        from django.contrib.auth.models import User

        from . import ratings
        from .models import ShopAccount, ShopRating

        shop = self.owner()
        dash = lambda: shop.get("/", HTTP_HOST="newshop.pistonlabs.ir")  # noqa: E731
        self.assertNotContains(dash(), "پیستون را چطور می‌بینید")  # هنوز دو هفته نشده
        self.age_account(ratings.ASK_AFTER_DAYS + 1)
        self.assertContains(dash(), "پیستون را چطور می‌بینید")
        later = shop.post("/rate/", {"action": "later", "next": "/"}, HTTP_HOST="newshop.pistonlabs.ir")
        self.assertIn(ratings.SNOOZE_COOKIE, later.cookies)
        self.assertNotContains(dash(), "پیستون را چطور می‌بینید")
        shop.post("/rate/", {"score": "9"}, HTTP_HOST="newshop.pistonlabs.ir")
        with self.platform():
            self.assertFalse(ShopRating.objects.exists())
        shop.post("/rate/", {"score": "5", "comment": " خیلی   خوب است ", "public_ok": "1", "next": "https://evil.example/"},
                  HTTP_HOST="newshop.pistonlabs.ir")
        with self.platform():
            rating = ShopRating.objects.get()
        self.assertEqual((rating.score, rating.comment, rating.public_ok, rating.featured), (5, "خیلی خوب است", True, False))
        self.assertContains(shop.get("/account/", HTTP_HOST="newshop.pistonlabs.ir"), "۵ از ۵")
        # شاگرد امتیاز نمی‌دهد
        with self.tenancy.using("newshop"):
            User.objects.create_user("worker", password="pass-12345")
        worker = self.shop_client(user="worker", password="pass-12345")
        worker.post("/rate/", {"score": "1"}, HTTP_HOST="newshop.pistonlabs.ir")
        with self.platform():
            self.assertEqual(ShopRating.objects.get().score, 5)
        # سایت: نظر فقط بعد از انتخاب پنل؛ میانگین فقط با رأی کافی
        home = lambda: self.client.get("/", HTTP_HOST="pistonlabs.ir")  # noqa: E731
        self.assertNotContains(home(), "خیلی خوب است")
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        self.assertContains(panel.get("/panel/ratings/", HTTP_HOST="pistonlabs.ir"), "خیلی خوب است")
        panel.post("/panel/ratings/", {"id": rating.pk, "action": "feature"}, HTTP_HOST="pistonlabs.ir")
        page = home()
        self.assertContains(page, "خیلی خوب است")
        self.assertContains(page, "رضا موتور")
        self.assertNotContains(page, "رأی صاحبان تعمیرگاه")  # یک رأی برای میانگین کافی نیست
        # اجازه پس گرفته شد: از سایت هم برداشته می‌شود
        shop.post("/rate/", {"score": "4", "comment": "خیلی خوب است"}, HTTP_HOST="newshop.pistonlabs.ir")
        self.assertNotContains(home(), "خیلی خوب است")
        self.assertNotContains(home(), "تعمیرگاه در پیستون ثبت‌نام کرده‌اند")  # کمتر از ۲۰ تعمیرگاه: عددی نشان نمی‌دهد
        with self.platform():
            for i in range(20):
                acc = ShopAccount.objects.create(slug=f"r{i:02d}", shop_name=f"تعمیرگاه {i}")
                if i < ratings.PUBLIC_MIN_VOTES:
                    ShopRating.objects.create(account=acc, score=5)
        page = home()
        self.assertContains(page, "رأی صاحبان تعمیرگاه")
        self.assertContains(page, "بیش از ۲۰ تعمیرگاه در پیستون ثبت‌نام کرده‌اند")  # ۲۱ حساب + تعمیرگاه اصلی، رو به پایین


class NightModeTests(Base):
    def test_app_pages_offer_night_mode_but_print_and_customer_pages_stay_light(self):
        page = self.client.get("/").content.decode()
        self.assertIn('localStorage.getItem("piston-theme")', page)  # پیش از CSS، بدون چشمک سفید
        self.assertLess(page.index("piston-theme"), page.index("crm/app.css"))
        self.assertIn("data-theme-toggle", page)
        more = self.client.get("/more/").content.decode()
        for value in ("auto", "light", "dark"):
            self.assertIn(f'data-theme-set="{value}"', more)
        job = self.job()
        self.assertNotIn("piston-theme", self.client.get(f"/jobs/{job.pk}/receipt/").content.decode())
        self.assertNotIn("piston-theme", Client().get(f"/j/{job.token.hex}/").content.decode())
        from pathlib import Path

        from django.conf import settings

        css = (Path(settings.BASE_DIR) / "crm/static/crm/app.css").read_text(encoding="utf-8")
        self.assertIn("@media screen {\n  html.dark {", css)  # چاپ همیشه روشن


class CalendarPickerTests(Base):
    def test_date_fields_open_the_jalali_calendar(self):
        appointments = self.client.get("/appointments/").content.decode()
        self.assertIn("crm/jdatepicker.js", appointments)
        self.assertRegex(appointments, r'<input[^>]*class="jdate"[^>]*data-future="1"|<input[^>]*data-future="1"[^>]*class="jdate"')
        expenses = self.client.get("/expenses/").content.decode()
        self.assertRegex(expenses, r'<input[^>]*class="jdate"')
        self.assertNotIn('data-future="1"', expenses)  # هزینه در آینده ثبت نمی‌شود؛ تقویم هم روزهای آینده را نمی‌دهد


class OtpLoginTests(PlatformBase):
    """ورود با کد پیامکی؛ هزینه پیامک با پیستون است، نه اعتبار تعمیرگاه."""

    PHONE = "09121112233"

    def setUp(self):
        super().setUp()
        from . import sitecfg

        self.sitecfg = sitecfg
        sitecfg.save_sms({"enabled": True, "username": "piston", "password": "secret-pass", "sender": "",
                          "bodies": {"otp": "777", "ready": "222"}})
        self.signup()
        self.sent = []

    def gate(self):
        import json

        def reply(req, timeout=None):
            self.sent.append(json.loads(req.data))
            return fara_reply("4512345678901234")

        return mock.patch("urllib.request.urlopen", side_effect=reply)

    def post(self, client, data):
        return client.post("/login/code/", data, HTTP_HOST="newshop.pistonlabs.ir")

    def test_login_with_sms_code(self):
        from .models import ShopAccount, SmsLog

        c = Client()
        page = c.get("/login/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(page, "دریافت کد ورود")
        self.assertNotContains(page, 'id="id_password"')
        self.assertContains(c.get("/login/?by=password", HTTP_HOST="newshop.pistonlabs.ir"), 'id="id_password"')
        with self.platform():
            credit = ShopAccount.objects.get(slug="newshop").sms_credit
        with self.gate():
            step = self.post(c, {"action": "send", "phone": "۰۹۱۲۱۱۱۲۲۳۳"})
        self.assertContains(step, "کد ۵ رقمی")
        self.assertEqual(len(self.sent), 1)
        sms_body = self.sent[0]
        self.assertEqual((sms_body["bodyId"], sms_body["to"]), (777, self.PHONE))
        code = sms_body["text"]
        self.assertRegex(code, r"^\d{5}$")
        wrong = "00000" if code != "00000" else "11111"
        self.assertContains(self.post(c, {"action": "verify", "code": wrong}), "کد درست نیست")
        done = self.post(c, {"action": "verify", "code": "".join("۰۱۲۳۴۵۶۷۸۹"[int(d)] for d in code), "next": "/jobs/"})
        self.assertRedirects(done, "/jobs/", fetch_redirect_response=False)
        self.assertEqual(c.get("/", HTTP_HOST="newshop.pistonlabs.ir").status_code, 200)
        # کد یک‌بارمصرف است
        self.assertContains(self.post(Client(), {"action": "verify", "code": code}), "اول شماره موبایل")
        with self.platform():
            self.assertEqual(ShopAccount.objects.get(slug="newshop").sms_credit, credit)  # از اعتبار تعمیرگاه کم نشد
        with self.tenancy.using("newshop"):
            self.assertFalse(SmsLog.objects.exists())

    def test_unknown_phone_limits_and_fallback(self):
        c = Client()
        with self.gate():
            unknown = self.post(c, {"action": "send", "phone": "09350000000"})
            self.assertContains(unknown, "اگر این شماره در این تعمیرگاه حساب داشته باشد")  # همان پاسخ همیشگی
            self.assertEqual(self.sent, [])
            self.post(c, {"action": "send", "phone": self.PHONE})
            again = self.post(c, {"action": "send", "phone": self.PHONE})
        self.assertContains(again, "یک دقیقه صبر کنید")
        self.assertEqual(len(self.sent), 1)
        self.assertContains(self.post(c, {"action": "send", "phone": "123"}), "شماره موبایل را درست بنویسید")
        # بعد از ۵ کد اشتباه، کد باطل می‌شود
        for _ in range(5):
            self.post(c, {"action": "verify", "code": "99999" if self.sent[0]["text"] != "99999" else "88888"})
        self.assertContains(self.post(c, {"action": "verify", "code": self.sent[0]["text"]}), "۱۵ دقیقه")  # قفل ورود این دستگاه
        # بدون الگوی «کد تأیید»: فقط ورود با رمز
        self.sitecfg.save_sms(dict(self.sitecfg.sms(), bodies={"ready": "222"}))
        page = Client().get("/login/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(page, 'id="id_password"')
        self.assertNotContains(page, "دریافت کد ورود")
        self.assertRedirects(self.post(Client(), {"action": "send", "phone": self.PHONE}), "/login/?by=password",
                             fetch_redirect_response=False)


class FirstRunTourTests(Base):
    """تعمیرگاه تازه: شروع با اولین پذیرش و تور آموزشی داخل برنامه."""

    def tour(self, resp):
        import json
        import re

        m = re.search(r'<script id="tour-steps" type="application/json">(.*?)</script>', resp.content.decode(), re.S)
        return json.loads(m.group(1)) if m else None

    def test_new_shop_dashboard_starts_with_first_intake_and_tour(self):
        dash = self.client.get("/")
        self.assertContains(dash, "اولین موتور را پذیرش کنید")
        self.assertContains(dash, "/jobs/new/?tour=1")
        self.assertNotContains(dash, "راه‌اندازی برنامه:")  # تنظیمات بعداً؛ اول کار اصلی
        self.assertContains(dash, "crm/tour.js")
        tour = self.tour(dash)
        self.assertTrue(tour["auto"])
        self.assertFalse(tour["force"])
        titles = [s["title"] for s in tour["steps"]]
        self.assertIn("پذیرش موتور", titles)
        self.assertIn("صندوق و بانک", titles)  # صاحب تعمیرگاه
        self.assertEqual(tour["steps"][-1]["cta"]["href"], "/jobs/new/?tour=1")
        # هر هدف تور واقعاً روی صفحه هست (منوی کنار یا نوار پایین)
        page = dash.content.decode()
        for marker in ('class="qa main"', 'data-tour="nav-jobs"', 'data-tour="nav-money"', 'data-tour="search"',
                       'data-tour="nav-more"', 'data-tour="nav-help"'):
            self.assertIn(marker, page)

    def test_tour_steps_cannot_break_out_of_the_json_block(self):
        page = self.client.get("/").content.decode()
        block = page.split('<script id="tour-steps" type="application/json">', 1)[1].split("</script>", 1)[0]
        self.assertNotIn("<", block)

    def test_tour_hides_once_shop_has_work_but_can_be_replayed(self):
        self.job()
        dash = self.client.get("/")
        self.assertNotContains(dash, "اولین موتور را پذیرش کنید")
        self.assertIsNone(self.tour(dash))
        self.assertNotContains(dash, "crm/tour.js")
        again = self.tour(self.client.get("/?tour=1"))
        self.assertTrue(again["force"])
        self.assertFalse(again["auto"])
        self.assertContains(self.client.get("/more/"), "/?tour=1")  # «راهنمای برنامه» در منو

    def test_worker_tour_skips_money(self):
        User.objects.create_user("worker", password="pass-12345")
        self.client.force_login(User.objects.get(username="worker"))
        titles = [s["title"] for s in self.tour(self.client.get("/"))["steps"]]
        self.assertNotIn("صندوق و بانک", titles)
        self.assertIn("مشتریان", titles)

    def test_intake_form_is_short_with_optional_details_folded(self):
        page = self.client.get("/jobs/new/?tour=1")
        html = page.content.decode()
        for marker in ('data-tour="customer"', 'data-tour="bike"', 'data-tour="complaint"', 'data-tour="more"',
                       'data-tour="submit"'):
            self.assertIn(marker, html)
        # خدمات، چک‌لیست، موعد و بیعانه زیر «جزئیات بیشتر» و بسته
        more = html.split('<details class="more-fields"', 1)[1]
        self.assertNotIn("open", more.split(">", 1)[0])
        self.assertIn('name="deposit"', more)
        self.assertIn('name="services"', more)
        self.assertEqual([s["title"] for s in self.tour(page)["steps"]][0], "۱. مشتری")
        # خطای فیلد اختیاری، بخش را باز نشان می‌دهد
        resp = self.client.post("/jobs/new/", {"phone": "09121234567", "bike_brand": "هوندا", "bike_model": "۱۲۵",
                                                "complaint": "صدا", "deposit": "abc", "submission_id": "x" * 32})
        head = resp.content.decode().split('<details class="more-fields"', 1)[1].split(">", 1)[0]
        self.assertIn("open", head)
        # سرویس سریع همان فرم کامل قبلی است
        self.assertNotContains(self.client.get(reverse("crm:visit_new")), 'class="more-fields"')


class WeekOneTests(Base):
    def test_quote_cannot_approve_stale_or_empty_page(self):
        visit = self.job()
        url = reverse("crm:public_job_approve", args=[visit.token.hex])
        quote = visit.quote_digest()
        visit.lines.update(description="تغییر شرح")
        for post in ({}, {"quote": quote}):
            self.client.post(url, post)
            visit.refresh_from_db()
            self.assertIsNone(visit.approved_at)
        visit.lines.all().delete()
        self.client.post(url, {"quote": visit.quote_digest()})
        visit.refresh_from_db()
        self.assertIsNone(visit.approved_at)

    def test_changed_approved_quote_needs_fresh_approval(self):
        visit = self.job()
        page = reverse("crm:public_job", args=[visit.token.hex])
        approve = reverse("crm:public_job_approve", args=[visit.token.hex])
        old = visit.quote_digest()
        self.assertContains(self.client.get(page), old)
        self.client.post(approve, {"quote": old})
        self.client.post(reverse("crm:job_line_add", args=[visit.pk]),
                         {"kind": "part", "part": self.pad.pk, "qty": "1"})
        visit.refresh_from_db()
        # مبلغ بیشتر شد: تأیید دوباره لازم است، ولی وضعیت کار خودکار عوض نمی‌شود
        self.assertEqual(visit.approved_total, 200000)
        self.assertTrue(visit.approval_changed)
        self.assertEqual(visit.status, Visit.STATUS_IN_PROGRESS)
        public = self.client.get(page)
        self.assertContains(public, "هزینه تعمیر تغییر کرده است")
        self.assertNotContains(public, "تأیید کردید")
        # صفحه‌ای که مشتری قبل از تغییر باز کرده بود، تأیید را ثبت نمی‌کند
        self.client.post(approve, {"quote": old})
        visit.refresh_from_db()
        self.assertEqual(visit.approved_total, 200000)
        self.client.post(approve, {"quote": visit.quote_digest()})
        visit.refresh_from_db()
        self.assertEqual(visit.approved_total, 420000)
        self.assertTrue(visit.approval_ok)
        self.client.post(reverse("crm:job_update", args=[visit.pk]), {"discount": "۵۰۰"})
        visit.refresh_from_db()
        self.assertTrue(visit.approval_ok)
        # عوض شدن توضیح یا ردیف رایگان تأیید دوباره نمی‌خواهد و وضعیت هم عوض نمی‌شود
        visit.lines.filter(kind="part").update(description="قطعه جایگزین")
        JobLine.objects.create(visit=visit, kind="labor", description="تنظیم زنجیر", unit_price=0)
        visit.recalc()
        visit.refresh_from_db()
        self.assertTrue(visit.approval_ok)
        self.assertEqual(visit.status, Visit.STATUS_IN_PROGRESS)

    def test_integer_toman_or_form_error(self):
        from django.http import QueryDict
        for bad in ("-۵۰۰", "۱۲٫۵", "1.25", "۱۲,۵", "۱۲x۳", "9" * 50):
            form = forms.PaymentForm({"method": "cash", "amount": bad})
            self.assertFalse(form.is_valid(), bad)
            data = QueryDict(mutable=True)
            data.update({"line_desc": "تست", "line_price": bad})
            self.assertTrue(forms.parse_lines(data, "sell_price")[1])
        for raw in ("۱۲٬۵۰۰", "١٢٥٠٠", "12,500"):
            self.assertEqual(forms.FlexibleIntegerField(money=True).clean(raw), 12500)

    def test_worker_dashboard_skips_financial_queries(self):
        self.client.force_login(User.objects.create_user("worker"))
        with mock.patch("crm.accounting.balances") as balances, mock.patch("crm.services.monthly_report") as report:
            page = self.client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertNotIn("pnl", page.context)
            balances.assert_not_called()
            report.assert_not_called()

    def test_invalid_stock_quantity(self):
        from django.core.exceptions import ValidationError
        for bad in ("NaN", "Infinity", "0.001", "1e90"):
            with self.assertRaises(ValidationError):
                forms.FlexibleDecimalField().clean(bad)
            self.assertFalse(forms._decimal(bad))

    def test_worker_cannot_reopen_or_reprice_closed_job(self):
        visit = self.job(status=Visit.STATUS_DELIVERED)
        self.client.force_login(User.objects.create_user("worker"))
        self.client.post(reverse("crm:job_status", args=[visit.pk]), {"status": "received"})
        self.client.post(reverse("crm:job_update", args=[visit.pk]), {"discount": "500"})
        self.client.post(reverse("crm:job_line_delete", args=[visit.pk, visit.lines.get().pk]))
        self.client.post(reverse("crm:job_line_add", args=[visit.pk]), {"kind": "part", "part": self.pad.pk})
        visit.refresh_from_db()
        self.assertEqual((visit.status, visit.discount, visit.lines.count()), ("delivered", 0, 1))

    def test_cancel_decisions_keep_credit_and_reopen_once(self):
        visit = self.job()
        Payment.objects.create(visit=visit, amount=50000, method="cash")
        a, b = [JobLine.objects.create(visit=visit, kind="part", part=part, qty=1, description=part.name)
                for part in (self.pad, self.part)]
        url = reverse("crm:job_status", args=[visit.pk])
        data = {"status": "cancelled"}
        self.assertTemplateUsed(self.client.post(url, data), "crm/job_cancel.html")
        visit.refresh_from_db()
        self.assertEqual(visit.status, "received")
        data.update({"paid": "50000", "quote": visit.quote_digest(), f"part_{a.pk}": "return", f"part_{b.pk}": "used"})
        self.client.force_login(User.objects.create_user("worker"))
        self.client.post(url, data)
        visit.refresh_from_db()
        self.assertEqual(visit.status, "received")
        self.client.force_login(self.user)
        for _ in range(2):
            self.client.post(url, data)
        visit.refresh_from_db()
        self.assertEqual((stock(self.pad), stock(self.part)), (0, -1))
        self.assertEqual((visit.overpayment, self.customer.balance()), (50000, -50000))
        self.assertContains(self.client.get(reverse("crm:job_detail", args=[visit.pk])), "بستانکاری مشتری")
        self.client.post(url, {"status": "received"})
        self.assertEqual((stock(self.pad), stock(self.part)), (-1, -1))

    def test_reopening_legacy_zero_move_deducts_stock_once(self):
        visit = self.job()
        line = JobLine.objects.create(visit=visit, kind="part", part=self.pad, description="لنت", qty=2)
        Visit.objects.filter(pk=visit.pk).update(status=Visit.STATUS_CANCELLED)
        StockMove.objects.filter(line=line).update(qty=0)
        visit.refresh_from_db()
        visit.set_status(Visit.STATUS_IN_PROGRESS)
        visit.set_status(Visit.STATUS_IN_PROGRESS)
        self.assertEqual(stock(self.pad), -2)

    def test_retry_intake_deposit_payment_and_quick_service_once(self):
        import uuid
        data = {"phone": self.customer.phone, "date": self.jtoday, "motorcycle": self.bike.pk,
                "submission_id": str(uuid.uuid4()), "deposit": "۵۰۰۰۰"}
        with mock.patch("crm.views._auto_job_sms") as send:
            for _ in range(2):
                self.client.post(reverse("crm:job_new"), data)
            send.assert_called_once()
        visit = Visit.objects.get()
        self.assertEqual(visit.paid, 50000)
        data = {"method": "cash", "amount": "۱۰۰۰", "submission_id": str(uuid.uuid4())}
        for _ in range(2):
            self.client.post(reverse("crm:job_payment_add", args=[visit.pk]), data)
        self.assertEqual(visit.paid, 51000)
        quick = {"phone": self.customer.phone, "date": self.jtoday, "motorcycle": self.bike.pk,
                 "submission_id": str(uuid.uuid4()), "services": [self.oil.pk]}
        for _ in range(2):
            self.client.post(reverse("crm:visit_new"), quick)
        self.assertEqual(Visit.objects.count(), 2)

    def test_open_job_and_revoked_consent_never_send(self):
        from .models import Reminder
        shop = ShopSettings.load()
        shop.experiment_enabled = False
        shop.save()
        visit = self.job()
        visit.items.update(next_due_date=self.today)
        self.assertEqual(services.prepare_reminders(), 0)
        visit.set_status(Visit.STATUS_DELIVERED)
        self.assertEqual(services.prepare_reminders(), 1)
        reminder = Reminder.objects.get()
        page = self.client.get(reverse("crm:due_list"))
        self.assertContains(page, "فرستادم")
        self.assertNotContains(page, "dataset.mark")
        self.customer.sms_consent = False
        self.customer.save()
        with mock.patch("crm.sms.auto_send_enabled", return_value=True), mock.patch("crm.sms.send") as send:
            self.assertEqual(services.send_pending_via_panel(), (0, 0))
            send.assert_not_called()
        self.assertEqual(self.client.post(reverse("crm:reminder_mark_sent", args=[reminder.pk])).status_code, 404)
        reminder.refresh_from_db()
        self.assertEqual(reminder.status, Reminder.STATUS_PENDING)

    def test_dashboard_count_is_not_truncated(self):
        with mock.patch("crm.services.pending_groups", return_value=list(range(8))):
            self.assertContains(self.client.get("/"), "۸ مشتری باید")

    def test_intake_discards_out_of_order_lookup(self):
        page = self.client.get(reverse("crm:job_new"))
        self.assertContains(page, "if (current !== revision || phone.value.trim() !== value) return;")
        self.assertContains(page, 'selectBike("new")')
        self.assertContains(page, 'name="submission_id"')


class BackupSafetyTests(TestCase):
    def setUp(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from deploy import snapshot

        self.backup = snapshot
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"
        for name in ("", "platform", "tenants/a", "tenants/b"):
            folder = self.data / name
            folder.mkdir(parents=True)
            with closing(sqlite3.connect(folder / "db.sqlite3")) as db, db:
                db.execute("CREATE TABLE django_migrations (label TEXT)")
                db.execute("INSERT INTO django_migrations VALUES (?)", (name,))
        (self.data / "tenants/a/disabled").write_bytes(b"maintenance")
        (self.data / "tenants/b/account.json").write_bytes(b"{}")
        (self.data / "platform/site.json").write_bytes(b"{}")

    def test_backup_restores_each_database_and_its_own_state(self):
        import gzip
        import sqlite3
        from contextlib import closing

        output = self.backup.snapshot(self.root, "daily", True)
        for name in ("", "platform", "tenants/a", "tenants/b"):
            restored = self.root / "restore.sqlite3"
            restored.write_bytes(gzip.decompress((output / name / "db.sqlite3.gz").read_bytes()))
            with closing(sqlite3.connect(restored)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("SELECT label FROM django_migrations").fetchone()[0], name)
        self.assertTrue((output / "tenants/a/disabled").exists())
        self.assertFalse((output / "tenants/b/disabled").exists())
        self.assertTrue((output / "tenants/b/account.json").exists())
        self.assertTrue((output / "platform/site.json").exists())

    def test_corrupt_or_missing_db_aborts_without_rotating_backups(self):
        import sqlite3
        good = self.backup.snapshot(self.root, "pre-update", True)
        (self.data / "tenants/b/db.sqlite3").write_bytes(b"corrupt")
        with self.assertRaises(sqlite3.DatabaseError):
            self.backup.snapshot(self.root, "pre-update", True)
        (self.data / "platform/db.sqlite3").unlink()
        with self.assertRaises(ValueError):
            self.backup.snapshot(self.root, "pre-update", True)
        self.assertEqual(list(good.parent.iterdir()), [good])
        self.assertFalse((self.data / "platform/db.sqlite3").exists())

    def test_offsite_never_writes_to_unmounted_directory(self):
        output = self.backup.snapshot(self.root, "daily")
        with self.assertRaises(ValueError):
            self.backup.export_encrypted(output, None, {"mount": str(self.root), "fingerprint": "A" * 40})
        self.assertFalse(list(self.root.glob("*.gpg")))

    def test_media_archive_includes_both_roots(self):
        for directory in ("media", "tenant-media/a"):
            folder = self.data / directory
            folder.mkdir(parents=True)
            (folder / "test.png").write_bytes(PNG)
        old = self.root / "backups/media-old.tar.gz"
        old.parent.mkdir(exist_ok=True)
        old.write_bytes(b"x")
        os.utime(old, (1, 1))
        copy = self.backup.archive_media(self.root, "test")
        for name in ("media/test.png", "tenant-media/a/test.png"):
            self.assertEqual((copy / name).read_bytes(), PNG)
            self.assertTrue((copy / name).samefile(self.data / name))  # پیوند است و جا نمی‌گیرد
        (self.data / "media/test.png").unlink()  # اشتباهی پاک شد؛ نسخه پشتیبان می‌ماند
        self.assertEqual((copy / "media/test.png").read_bytes(), PNG)
        self.assertTrue(old.exists())
        for i in range(3):
            self.backup.archive_media(self.root, f"test{i}")
        self.assertFalse(old.exists())
        self.assertEqual(len(list(old.parent.glob("media-*"))), 4)
        self.assertEqual(list(old.parent.glob(".media-*")), [])


class OffsiteBackupTests(TestCase):
    """deploy/offsite.py: قفل شدن، تکراری نرفتن، مستقل بودن مقصدها و بازیابی. مقصدها این‌جا پوشه‌اند، نه شبکه."""

    def setUp(self):
        import json
        import time
        from pathlib import Path

        from deploy import offsite

        BackupSafetyTests.setUp(self)
        self.o = offsite
        self.etc = self.root / "etc"
        self.etc.mkdir()
        for i, name in enumerate(("media/jobs/a.jpg", "tenant-media/a/jobs/b.jpg", "tenant-media/demo/c.jpg")):
            self.photo(name, bytes([65 + i]) * 1000)
        (self.root / "app").mkdir()
        (self.root / "app/.env").write_text("DJANGO_SECRET_KEY=very-secret")
        self.status = self.data / "platform/offsite.json"
        for name, value in {"ROOT": self.root, "KEY": self.etc / "key", "STATE": self.etc / "state.json", "STATUS": self.status,
                            "WORK": str(self.root)}.items():
            patcher = mock.patch.object(offsite, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        (self.etc / "key").write_text(offsite.new_key() + "\n")
        self.targets = {}
        for key, label in (("server", "سرور شخصی"), ("telegram", "تلگرام")):
            self.targets[key] = self.target(label)
        patcher = mock.patch.object(offsite, "destinations", lambda cfg: [(k, self.targets[k]) for k in cfg])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = {"server": {"host": "x"}, "telegram": {"token": "1:SECRET-TOKEN", "chat": 1}}
        self.json, self.time, self.path = json, time, Path

    def photo(self, name, content, age=600):
        import time

        path = self.data / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        os.utime(path, (time.time() - age,) * 2)

    def target(self, label):
        import contextlib

        folder = self.root / f"to-{label}"
        folder.mkdir()

        class Folder:
            server, sent, said, broken = None, [], [], False

            def prepare(self):
                if self.broken:
                    raise test.o.Problem("وصل نشد")

            def send(self, path, caption=""):
                self.sent.append((path.name, caption))
                shutil.copy(path, folder / path.name)

            def say(self, text):
                self.said.append(text)

            def rotate(self):
                pass

            def reach(self):
                return contextlib.nullcontext()

        test = self
        out = Folder()
        out.label, out.folder, out.sent, out.said = label, folder, [], []
        return out

    def go(self):
        return self.o.run(self.cfg, log=lambda text: None)

    def test_round_trip_and_nothing_is_sent_twice(self):
        self.backup.snapshot(self.root, "daily", True)
        self.assertEqual(self.go(), {})
        self.assertEqual([len(t.sent) for t in self.targets.values()], [2, 2])
        self.go()
        self.photo("media/jobs/new.jpg", b"N" * 500)
        self.photo("media/jobs/half.jpg", b"H", age=5)  # همین لحظه در حال نوشته شدن
        self.go()
        self.assertEqual([len(t.sent) for t in self.targets.values()], [3, 3])  # فقط همان یک عکس تازه
        folder = self.targets["telegram"].folder
        blob = b"".join(p.read_bytes() for p in folder.iterdir())
        for secret in (b"SQLite format", b"very-secret", b"A" * 100, b"media/jobs"):
            self.assertNotIn(secret, blob)
        self.assertNotIn("tenants", " ".join(c for _, c in self.targets["telegram"].sent))
        out = self.root / "restored"
        self.assertEqual(self.o.restore(folder, out, self.etc / "key", log=lambda text: None), 4)
        self.assertEqual((out / "data/media/jobs/new.jpg").read_bytes(), b"N" * 500)
        self.assertEqual((out / "data/tenant-media/a/jobs/b.jpg").read_bytes(), b"B" * 1000)
        self.assertFalse((out / "data/tenant-media/demo").exists())
        self.assertTrue((out / "data/tenants/b/db.sqlite3").exists() and (out / "data/platform/site.json").exists())
        self.assertIn("very-secret", (out / "config/env").read_text())
        (self.etc / "wrong").write_text("aaaaa\n")
        # فایل عکس مانده از سرور قبلی (رمز دیگر) جلوی بازیابی را نمی‌گیرد
        self.o.encrypt(self.etc / "wrong", folder / "piston-media-20250101-000000-001.tar.enc", self.etc / "wrong")
        lines = []
        self.assertEqual(self.o.restore(folder, self.root / "again", self.etc / "key", log=lines.append), 4)
        self.assertIn("رد شد", lines[-1])
        with self.assertRaises(self.o.Problem):
            self.o.restore(folder, self.root / "nope", self.etc / "wrong", log=lambda text: None)

    def test_one_broken_target_does_not_stop_the_other(self):
        self.backup.snapshot(self.root, "daily", True)
        self.targets["server"].broken = True
        self.assertEqual(list(self.go()), ["server"])
        self.go()
        telegram = self.targets["telegram"]
        self.assertEqual((len(telegram.sent), len(telegram.said)), (2, 1))  # هشدار روزی یک بار
        self.assertIn("سرور شخصی: وصل نشد", telegram.said[0])
        status = self.status.read_text()
        self.assertNotIn("SECRET-TOKEN", status)
        self.assertNotIn((self.etc / "key").read_text().strip(), status)
        self.targets["server"].broken = False
        self.assertEqual(self.go(), {})
        self.assertEqual(len(self.targets["server"].sent), 2)  # عقب‌مانده‌ها رسید

    def test_missing_or_old_local_backup_is_reported(self):
        self.assertEqual(sorted(self.go()), ["local", "server", "telegram"])
        old = self.backup.snapshot(self.root, "daily", True)
        old.rename(old.with_name("20260101-030000-000001"))
        self.assertEqual(list(self.go()), ["local"])
        self.assertIn("امشب", self.targets["telegram"].said[-1])

    def test_watch_tells_only_when_something_changes(self):
        bot, watch = self.targets["telegram"], self.root / "etc/watch.json"
        with mock.patch.object(self.o, "WATCH", watch), mock.patch.object(self.o, "troubles") as now:
            for state in ({}, {"web": "جواب نمی‌دهد"}, {"web": "جواب نمی‌دهد"}, {"web": "جواب نمی‌دهد", "disk": "پر است"}, {"disk": "پر است"}, {}):
                now.return_value = state
                self.o.watch(self.cfg)
            self.assertEqual([m.count("⚠️") for m in bot.said], [1, 1, 0, 0])
            self.assertIn("دوباره جواب می‌دهد", bot.said[2])
            now.return_value = {"web": "x"}
            bot.reach = mock.Mock(side_effect=self.o.Problem("تلگرام نیست"))
            with self.assertRaises(self.o.Problem):
                self.o.watch(self.cfg)
            self.assertNotIn("web", watch.read_text())  # نرسید، پس ده دقیقه بعد دوباره
            self.o.watch({"server": {}})  # بدون تلگرام کاری نمی‌کند
        with mock.patch.object(self.o.http.client, "HTTPConnection") as conn:
            conn.return_value.getresponse.return_value.status = 502
            self.assertFalse(self.o.web_alive(self.root, tries=2, pause=0))
            conn.return_value.getresponse.return_value.status = 302
            self.assertTrue(self.o.web_alive(self.root))

    def test_big_files_are_split_for_telegram_and_joined_back(self):
        files = {f"f{i}": [30, i] for i in range(5)}
        self.assertEqual(list(self.o.batches(files, limit=70)), [["f0", "f1"], ["f2", "f3"], ["f4"]])
        self.backup.snapshot(self.root, "daily", True)
        self.go()
        source, folder = self.targets["server"].folder, self.root / "pieces"
        folder.mkdir()
        for path in source.iterdir():
            pieces = self.o.split(path, folder, limit=700)
            self.assertGreater(len(pieces), 1)
        self.assertEqual(self.o.restore(folder, self.root / "joined", self.etc / "key", log=lambda text: None), 4)
        next(folder.glob("*db*.part02")).unlink()
        with self.assertRaisesMessage(self.o.Problem, "کم است"):
            self.o.restore(folder, self.root / "lost", self.etc / "key", log=lambda text: None)

    def test_old_nights_are_rotated_and_errors_are_plain(self):
        server = self.o.Server({"host": "h", "port": 22, "user": "u"})
        nights = [f"piston-db-202612{d:02d}-030000.tar.enc" for d in range(1, 32)] + ["my-own-file.txt"]
        with mock.patch.object(server, "sftp", return_value="\n".join(f"piston/db/{n}" for n in nights)) as sftp:
            server.rotate()
        self.assertEqual(sftp.call_args.args, ("-rm piston/db/piston-db-20261201-030000.tar.enc",))
        self.assertIn("کلید را قبول نکرد", server.explain("u@h: Permission denied (publickey)."))
        self.assertIn("Start", self.o.TelegramRefused(403, "Forbidden: bot was blocked by the user").explain())
        # دستور سرور شخصی: فقط گذاشتن فایل و راه تلگرام؛ بدون ' داخلی تا با کپی سالم بماند
        line = self.o.remote_command("ssh-ed25519 AAAA piston-backup")
        self.assertEqual(line.count("'"), 2)
        self.assertTrue(all(x in line for x in ("restrict", 'command=\\"internal-sftp\\"', "api.telegram.org:443", "nologin")))


class OffsitePanelTests(PlatformBase):
    """پنل ← پشتیبان: روشن نبودن و عقب افتادن دیده می‌شود."""

    def page(self, path):
        c = Client()
        c.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        return c.get(path, HTTP_HOST="pistonlabs.ir")

    def write(self, hours=1, error=""):
        import json
        import time
        from pathlib import Path

        from django.conf import settings

        at = int(time.time() - hours * 3600)
        path = Path(settings.SITE_CONFIG_FILE).parent / "offsite.json"
        path.write_text(json.dumps({"targets": {"server": {"ok": at, "error": error},
                                                "telegram": {"ok": int(time.time()), "error": "", "via": "server"}}, "problem": ""}))
        self.addCleanup(path.unlink, missing_ok=True)

    def test_status_and_alerts(self):
        self.assertEqual(self.client.get("/panel/backup/", HTTP_HOST="pistonlabs.ir").status_code, 302)
        self.assertContains(self.page("/panel/"), "پشتیبان بیرون از سرور روشن نیست")
        self.assertContains(self.page("/panel/backup/"), "offsite-setup.sh")
        self.write()
        self.assertNotContains(self.page("/panel/"), "پشتیبان بیرون از سرور روشن نیست")
        page = self.page("/panel/backup/")
        self.assertContains(page, "به‌روز است")
        self.assertContains(page, "از راه سرور شخصی")
        self.write(hours=40, error="به سرور شخصی وصل نشد.")
        self.assertContains(self.page("/panel/"), "پشتیبان به سرور شخصی نرسیده")
        page = self.page("/panel/backup/")
        self.assertContains(page, "عقب افتاده")
        self.assertContains(page, "به سرور شخصی وصل نشد.")


class MonitorTests(PlatformBase):
    """پنل ← وضعیت سرور: شمردن درخواست و خطا، حجم هر تعمیرگاه، هشدار؛ و جدا ماندن تعمیرگاه‌ها در چند رشته هم‌زمان."""

    def setUp(self):
        super().setUp()
        from . import monitor

        self.m = monitor
        monitor.meter.reset()
        monitor._path().unlink(missing_ok=True)
        self.addCleanup(monitor.meter.reset)
        self.signup()

    def panel(self):
        c = Client()
        c.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        return c

    def test_page_shows_use_errors_and_sizes(self):
        shop = self.shop_client()
        for _ in range(3):
            shop.get("/jobs/", HTTP_HOST="newshop.pistonlabs.ir")
        shop.raise_request_exception = False
        with mock.patch("crm.views.services.search_all", side_effect=ValueError("09121234567 محرمانه")), \
                self.assertLogs("django.request", "ERROR"):
            self.assertEqual(shop.get("/search/?q=ali", HTTP_HOST="newshop.pistonlabs.ir").status_code, 500)
        self.assertEqual(self.client.get("/panel/monitor/", HTTP_HOST="pistonlabs.ir").status_code, 302)
        page = self.panel().get("/panel/monitor/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "ValueError")
        self.assertNotContains(page, "محرمانه")
        self.assertNotIn("09121234567".encode(), self.m._path().read_bytes())
        rows = {s["key"]: s for s in page.context["m"]["shops"]}
        self.assertEqual((rows["newshop"]["errors"], rows["newshop"]["name"]), (1, "رضا موتور"))
        self.assertGreaterEqual(rows["newshop"]["week"], 4)
        self.assertGreater(rows["newshop"]["db_mb"], 0)
        self.assertEqual({g["key"] for g in page.context["m"]["gauges"]} - {"ram", "cpu"}, {"disk", "busy", "speed", "errors"})
        self.assertContains(self.panel().get("/panel/", HTTP_HOST="pistonlabs.ir"), "خطای برنامه")
        self.assertEqual(self.panel().post("/panel/monitor/", HTTP_HOST="pistonlabs.ir").status_code, 302)

    def test_full_disk_and_room_left(self):
        import collections

        usage = collections.namedtuple("usage", "total used free")
        gb = 1024 ** 3
        with mock.patch.object(self.m.shutil, "disk_usage", return_value=usage(100 * gb, 91 * gb, 9 * gb)):
            self.m.sample()
            self.assertIn("rose", [a["tone"] for a in self.m.alerts() if a["key"] == "disk"])
            self.assertContains(self.panel().get("/panel/", HTTP_HOST="pistonlabs.ir"), "دیسک: ۹۱٪")
        # ده روز داده: روزی ۱ گیگ رشد، ۴۰ گیگ پر
        today = timezone.localdate()
        hour = int(timezone.now().timestamp()) // 3600
        with mock.patch.object(self.m.shutil, "disk_usage", return_value=usage(100 * gb, 40 * gb, 60 * gb)):
            self.m.sample()
            with self.m._open() as db:
                db.execute("INSERT OR REPLACE INTO disks VALUES (?,?,?,?,?)",
                           ((today - datetime.timedelta(days=10)).isoformat(), 100 * gb, 30 * gb, 0, 0))
                db.execute("INSERT INTO hits VALUES (?,'newshop',500,1000,0,500,0,0,0,0,1)", (hour,))
            data = self.m.report()
            disk = next(g for g in data["gauges"] if g["key"] == "disk")
            self.assertIn("50 روز", disk["text"])
            self.assertEqual((data["room"]["more"], data["room"]["reason"]), (0, "دیسک"))

    def test_monitoring_never_breaks_a_request(self):
        with mock.patch.object(self.m, "_open", side_effect=__import__("sqlite3").OperationalError("locked")):
            self.m.meter.flushed = -1000
            self.assertEqual(self.client.get("/login/", HTTP_HOST="newshop.pistonlabs.ir").status_code, 200)
            self.assertEqual(self.m.alerts(), [])

    def test_threads_do_not_share_shop_data(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        from django.contrib.contenttypes.models import ContentType

        slugs, gate = ["newshop", "shop2"], Barrier(2, timeout=10)
        for i, slug in enumerate(slugs):
            with self.tenancy.using(slug):
                ShopSettings.objects.update(name=f"نام{i}")
                ContentType.objects.filter(app_label="crm", model="visit").update(model=f"x{i}")
                ContentType.objects.create(id=9000 + i, app_label="crm", model="visit")

        def lookup():
            return ContentType.objects.get_by_natural_key("crm", "visit").pk, ShopSettings.objects.get(pk=1).name, self.tenancy.current()

        def work(slug):
            seen = set()
            for _ in range(5):
                with self.tenancy.using(slug):
                    gate.wait()  # هر دو رشته داخل تعمیرگاه خودشان‌اند
                    if slug == "newshop":
                        seen.add(lookup())  # اول این یکی؛ جوابش نباید به رشته دیگر برسد
                    gate.wait()
                    seen.add(lookup())
                    gate.wait()
            return seen

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(work, slugs)), [{(9000, "نام0", "newshop")}, {(9001, "نام1", "shop2")}])


class ReviewFixesTests(Base):
    """ایرادهایی که در بازبینی کد پیدا شد (تأیید مبلغ، عدد، اجازه پیامک، لغو و انبار، ...)."""

    def test_customer_approval_is_for_an_amount(self):
        visit = self.job(status=Visit.STATUS_WAITING_APPROVAL)
        approve = reverse("crm:public_job_approve", args=[visit.token.hex])
        public = reverse("crm:public_job", args=[visit.token.hex])
        anon = Client()
        anon.post(approve, {"quote": visit.quote_digest()})
        visit.refresh_from_db()
        self.assertEqual((visit.approved_total, visit.status), (200000, Visit.STATUS_IN_PROGRESS))
        self.assertTrue(visit.approval_ok)
        # مبلغ بیشتر شد: تأیید قبلی کافی نیست و مشتری دوباره تأیید می‌کند
        JobLine.objects.create(visit=visit, kind="labor", description="تعویض لنت", unit_price=100000)
        visit.recalc()
        visit.refresh_from_db()
        self.assertTrue(visit.approval_changed)
        page = anon.get(public)
        self.assertContains(page, "هزینه تعمیر تغییر کرده است")
        self.assertContains(page, "مبلغ جدید را تأیید می‌کنم")
        self.assertContains(self.client.get(reverse("crm:job_detail", args=[visit.pk])), "لینک را دوباره بفرستید")
        anon.post(approve, {"quote": visit.quote_digest()})
        visit.refresh_from_db()
        self.assertEqual((visit.approved_total, visit.status), (300000, Visit.STATUS_IN_PROGRESS))
        self.assertTrue(visit.approval_ok)
        # کم شدن مبلغ تأیید دوباره نمی‌خواهد
        visit.discount = 50000
        visit.save(update_fields=["discount"])
        visit.recalc()
        visit.refresh_from_db()
        self.assertFalse(visit.approval_changed)
        # تحویل‌شده دیگر قابل تأیید نیست
        JobLine.objects.create(visit=visit, kind="labor", description="اضافه", unit_price=90000)
        visit.recalc()
        visit.set_status(Visit.STATUS_DELIVERED)
        anon.post(approve, {"quote": visit.quote_digest()})
        visit.refresh_from_db()
        self.assertEqual(visit.approved_total, 300000)

    def test_money_fields_refuse_negative_and_decimal(self):
        from .utils import parse_int_strict

        self.assertEqual(parse_int_strict("۱۲٬۵۰۰"), 12500)
        self.assertEqual(parse_int_strict("1,200,000"), 1200000)
        for bad in ("-500", "−۵۰۰", "12.5", "۱۲٫۵", "12abc", ""):
            self.assertIsNone(parse_int_strict(bad), bad)
        field = forms.FlexibleIntegerField(money=True)
        self.assertEqual(field.clean("۸۵۰٬۰۰۰"), 850000)
        for bad in ("-500", "12.5"):
            with self.assertRaises(Exception):
                field.clean(bad)

    def test_cancelling_a_job_returns_its_parts_to_stock(self):
        StockMove.objects.create(part=self.part, qty=3, kind="purchase", unit_cost=300000)
        visit = self.job()
        JobLine.objects.create(visit=visit, kind="part", part=self.part, description="روغن", qty=2,
                               unit_price=400000, unit_cost=300000)
        self.assertEqual(stock(self.part), 1)
        resp = self.client.post(reverse("crm:job_status", args=[visit.pk]), {
            "status": "cancelled", "paid": "0", "quote": visit.quote_digest(),
            f"part_{visit.lines.get(kind='part').pk}": "return",
        }, follow=True)
        self.assertEqual(stock(self.part), 3)
        self.assertContains(resp, "به انبار برگشت")
        self.client.post(reverse("crm:job_status", args=[visit.pk]), {"status": Visit.STATUS_IN_PROGRESS})
        self.assertEqual(stock(self.part), 1)

    def test_withdrawn_sms_consent_stops_queued_reminders(self):
        from .models import Reminder, VisitItem

        visit = self.job(status=Visit.STATUS_DELIVERED)
        item = VisitItem.objects.filter(visit=visit).first() or VisitItem.objects.create(visit=visit, service_type=self.oil)
        Reminder.objects.create(visit_item=item, customer=self.customer, motorcycle=self.bike, code="123",
                                status=Reminder.STATUS_PENDING, message="سلام")
        self.customer.sms_consent = True
        self.customer.save()
        self.assertEqual(len(services.pending_groups()), 1)
        self.customer.sms_consent = False
        self.customer.save()
        self.assertEqual(services.pending_groups(), [])
        with mock.patch("crm.sms.send") as send:
            services.send_pending_via_panel()
            send.assert_not_called()

    def test_new_shops_send_reminders_to_everyone(self):
        self.assertFalse(ShopSettings().experiment_enabled)


class ControlGroupMigrationTests(TestCase):
    def test_migration_turns_the_control_group_off(self):
        import importlib

        from django.apps import apps as global_apps
        from django.db import connection

        shop = ShopSettings.load()
        shop.experiment_enabled = True
        shop.save()
        migration = importlib.import_module("crm.migrations.0016_control_group_off")
        migration.turn_off(global_apps, type("E", (), {"connection": connection})())
        self.assertFalse(ShopSettings.load().experiment_enabled)


class ActivationFunnelTests(PlatformBase):
    def panel(self):
        c = Client()
        c.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        return c

    def test_funnel_counts_and_stuck_list(self):
        from .models import ShopAccount

        self.signup()
        self.signup(slug="other", phone="09125556677", owner_name="سعید")
        with self.platform():
            self.assertEqual(ShopAccount.objects.count(), 2)
        # newshop وارد شد و یک کار ثبت کرد؛ other هنوز لینکش را باز نکرده
        shop = self.shop_client()
        with self.tenancy.using("newshop"):
            c = Customer.objects.create(phone="09124443322", first_name="مینا")
            Visit.objects.create(motorcycle=Motorcycle.objects.create(customer=c, model="کلیک"), date=timezone.localdate())
        self.assertEqual(shop.get("/", HTTP_HOST="newshop.pistonlabs.ir").status_code, 200)
        self.assertEqual(Client().get("/panel/activation/", HTTP_HOST="pistonlabs.ir").status_code, 302)
        panel = self.panel()
        page = panel.get("/panel/activation/", HTTP_HOST="pistonlabs.ir")
        funnel = {f["code"]: f["count"] for f in page.context["funnel"]}
        self.assertEqual(funnel, {"signup": 2, "entered": 1, "customer": 1, "job": 1, "five": 0, "active": 1})
        stuck = [r["acc"].slug for r in page.context["rows"]]
        self.assertEqual(stuck, ["other"])
        self.assertContains(page, "لینک را باز نکرده")
        self.assertContains(page, "https://wa.me/989125556677?text=")
        self.assertContains(page, 'href="tel:09125556677"')
        everyone = panel.get("/panel/activation/?f=all", HTTP_HOST="pistonlabs.ir")
        self.assertEqual({r["acc"].slug for r in everyone.context["rows"]}, {"newshop", "other"})
        self.assertContains(panel.get("/panel/", HTTP_HOST="pistonlabs.ir"), "/panel/activation/")
        # دیتابیس یک تعمیرگاه به دیگری نشت نمی‌کند
        with self.tenancy.using("other"):
            self.assertFalse(Visit.objects.exists())


class ShopAddressTests(PlatformBase):
    """پنل ← تغییر آدرس تعمیرگاه: همه‌چیز همراهش می‌رود، لینک قبلی کار می‌کند، و خطا چیزی را خراب نمی‌کند."""

    host = "pistonlabs.ir"
    browser = {"HTTP_ACCEPT": "text/html,application/xhtml+xml"}

    def setUp(self):
        super().setUp()
        settle = mock.patch("crm.address.SETTLE_SECONDS", 0)
        settle.start()
        self.addCleanup(settle.stop)
        self.panel = Client()
        self.panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST=self.host)

    def move(self, old, new):
        return self.panel.post(f"/panel/shops/{old}/address/", {"slug": new}, HTTP_HOST=self.host, follow=True)

    def test_everything_moves_and_the_old_address_keeps_working(self):
        from . import address, sitecfg, subscription
        from .models import ShopAccount, ShortLink

        self.signup()
        until = subscription.read_until("newshop")
        with self.tenancy.using("newshop"):
            c = Customer.objects.create(phone="09124443322", first_name="مینا")
            visit = Visit.objects.create(motorcycle=Motorcycle.objects.create(customer=c, model="کلیک"), date=timezone.localdate())
            token = visit.token.hex
        photo = self.tenancy.media_root("newshop") / "jobs" / "a.jpg"
        photo.parent.mkdir(parents=True)
        photo.write_bytes(b"photo")
        with self.platform():
            ShopAccount.objects.filter(slug="newshop").update(sms_credit=70)
            ShortLink.objects.create(code="Ab3dE9xQ", slug="newshop", token=token)

        page = self.move("newshop", " https://Third.pistonlabs.ir/ ")
        self.assertEqual(page.redirect_chain[-1][0], "/panel/shops/third/")
        self.assertContains(page, "newshop.pistonlabs.ir")  # «آدرس قبلی» در مشخصات
        self.assertEqual((self.tenancy.exists("third"), self.tenancy.exists("newshop")), (True, False))
        self.assertFalse(self.tenancy.is_disabled("third"))
        self.assertFalse(self.tenancy.db_path("newshop").parent.exists())
        self.assertEqual((self.tenancy.media_root("third") / "jobs" / "a.jpg").read_bytes(), b"photo")
        self.assertEqual(subscription.read_until("third"), until)
        with self.platform():
            self.assertEqual(ShopAccount.objects.get(slug="third").sms_credit, 70)
        # همان حساب و رمز در آدرس تازه
        shop = self.shop_client(host="third.pistonlabs.ir")
        self.assertContains(shop.get("/customers/", HTTP_HOST="third.pistonlabs.ir"), "مینا")
        # لینک پیامک‌های قبلی و لینک‌های آدرس قبلی
        self.assertEqual(Client().get("/j/Ab3dE9xQ/", HTTP_HOST=self.host)["Location"], f"http://third.pistonlabs.ir/j/{token}/")
        old = Client().get(f"/j/{visit.token}/?a=1", HTTP_HOST="newshop.pistonlabs.ir", **self.browser)
        self.assertEqual((old.status_code, old["Location"]), (302, f"http://third.pistonlabs.ir/j/{visit.token}/?a=1"))
        # اپ آدرس قبلی را ذخیره کرده: جواب می‌گیرد، نه انتقال
        login = Client().post("/api/v1/auth/login/", {"username": "09121112233", "password": "Kavir-Motor-1405"},
                              content_type="application/json", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertEqual(login.status_code, 200, login.content[:200])
        web = Client().get("/login/", HTTP_HOST="newshop.pistonlabs.ir", HTTP_USER_AGENT="Mozilla/5.0; wv PistonApp", **self.browser)
        self.assertEqual(web.status_code, 200)
        # ورود مرکزی، پیدا کردن در اپ و کد معرف با آدرس قبلی
        self.assertRedirects(Client().get("/login/", {"shop": "newshop"}, HTTP_HOST=self.host),
                             "http://third.pistonlabs.ir/login/", fetch_redirect_response=False)
        found = Client().post("/api/v1/find-shop/", {"q": "newshop"}, content_type="application/json", HTTP_HOST=self.host)
        self.assertEqual(found.json()["shops"][0]["host"], "third.pistonlabs.ir")
        with self.platform():
            from . import rewards
            self.assertEqual(rewards.referrer_for("newshop").slug, "third")
        # کس دیگری نمی‌تواند آدرس قبلی را بگیرد (لینک مشتری‌ها به تعمیرگاه غریبه نرسد)
        check = Client().get("/register/check/", {"slug": "newshop"}, HTTP_HOST=self.host).json()
        self.assertFalse(check["ok"])
        new = self.panel.post("/panel/shops/new/", {"slug": "newshop", "name": "x"}, HTTP_HOST=self.host)
        self.assertTrue(new.context["error"])
        # صفحه قدیمی پنل، و برگشت به آدرس قبلی خودش
        self.assertRedirects(self.panel.get("/panel/shops/newshop/", HTTP_HOST=self.host), "/panel/shops/third/",
                             fetch_redirect_response=False)
        self.move("third", "newshop")
        self.assertTrue(self.tenancy.exists("newshop"))
        self.assertEqual(sitecfg.moved(), {"third": "newshop"})
        with self.platform():
            address.forget("newshop")
        self.assertEqual(sitecfg.moved(), {})
        self.assertIsNone(self.tenancy.resolve("third"))

    def test_refused_addresses_change_nothing(self):
        self.signup()
        for bad in ("shop2", "newshop", "kavir", "demo", "www", "test", "ab", "Bad Name", "", "رضا"):
            with self.subTest(bad=bad):
                self.assertContains(self.move("newshop", bad), "آدرس عوض نشد")
                self.assertTrue(self.tenancy.exists("newshop"))
                self.assertFalse(self.tenancy.is_disabled("newshop"))
        self.assertContains(self.move("_main", "third"), "آدرس عوض نشد")
        with self.settings(WILDCARD_HOSTS=False):
            self.assertContains(self.move("newshop", "third"), "گواهی همه زیرآدرس‌ها")
        self.assertEqual(Client().post("/panel/shops/newshop/address/", {"slug": "third"}, HTTP_HOST=self.host).status_code, 302)
        self.assertEqual(self.panel.get("/panel/shops/newshop/address/", HTTP_HOST=self.host).status_code, 405)
        self.assertFalse(self.tenancy.exists("third"))

    def test_open_database_is_never_moved(self):
        import sqlite3

        from . import address

        self.signup()
        self.tenancy.set_disabled("newshop", "بدهی")
        busy = sqlite3.connect(self.tenancy.db_path("newshop"))
        self.addCleanup(busy.close)
        busy.execute("PRAGMA journal_mode=WAL")
        busy.execute("SELECT count(*) FROM crm_customer").fetchone()
        with mock.patch.object(address, "DRAIN_SECONDS", 0.3):
            self.assertContains(self.move("newshop", "third"), "کسی با این تعمیرگاه کار می‌کند")
        self.assertTrue(self.tenancy.exists("newshop"))
        self.assertEqual(self.tenancy.disabled_reason("newshop"), "بدهی")
        busy.close()
        self.move("newshop", "third")
        self.assertEqual(self.tenancy.disabled_reason("third"), "بدهی")  # غیرفعال، غیرفعال می‌ماند

    def test_request_in_flight_during_the_move_ends_in_the_new_place(self):
        """درخواستی که وسطش به دیتابیس پلتفرم رفته، موقع برگشت آدرس تازه را پیدا می‌کند (نه خطا، نه پوشه خالی تازه)."""
        from . import address

        self.signup()
        with self.tenancy.using("newshop"):
            Customer.objects.create(phone="09124443322", first_name="مینا")
            with self.platform():
                address.change("newshop", "third")
            self.assertEqual(self.tenancy.current(), "third")
            self.assertTrue(Customer.objects.filter(phone="09124443322").exists())
        self.assertFalse(self.tenancy.db_path("newshop").parent.exists())
        from django.core.management.base import CommandError
        with self.assertRaisesMessage(CommandError, "آدرس قبلی"):
            self.call("create_tenant", "newshop")

    def test_failure_in_the_middle_puts_everything_back(self):
        from . import sitecfg
        from .models import ShopAccount

        self.signup()
        (self.tenancy.media_root("newshop") / "a.txt").write_text("x")
        @contextmanager
        def commit_fails():
            yield
            raise OSError("disk")

        for broken, how in (("sitecfg.save_moved", {"side_effect": OSError("disk")}), ("_move", {"side_effect": OSError("disk")}),
                            ("ShortLink.objects.filter", {"side_effect": OSError("disk")}), ("transaction.atomic", {"new": commit_fails})):
            with self.subTest(broken=broken), mock.patch("crm.address." + broken, **how), self.assertLogs("crm.address", "ERROR"):
                self.assertContains(self.move("newshop", "third"), "همه‌چیز مثل قبل است")
            self.assertEqual(sitecfg.moved(), {})
            self.assertTrue(self.tenancy.exists("newshop"))
            self.assertFalse(self.tenancy.is_disabled("newshop"))
            self.assertTrue((self.tenancy.media_root("newshop") / "a.txt").exists())
            self.assertFalse(self.tenancy.db_path("third").parent.exists())
            with self.platform():
                self.assertEqual(ShopAccount.objects.get().slug, "newshop")
        self.shop_client()


class ShopUsernameTests(PlatformBase):
    host = "pistonlabs.ir"

    def setUp(self):
        super().setUp()
        self.signup()
        self.panel = Client()
        self.panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST=self.host)

    def rename(self, old, new, key="newshop", **extra):
        page = self.panel.get(f"/panel/shops/{key}/", HTTP_HOST=self.host)
        row = next(u for u in page.context["s"]["users"] if u["username"] == old)
        data = {"user": row["id"], "target": row["target"], "username": new, **extra}
        return self.panel.post(f"/panel/shops/{key}/username/", data, HTTP_HOST=self.host, follow=True), data

    def test_login_moves_to_the_new_name_with_the_same_password(self):
        from . import otp
        from .models import ActivityLog

        shop = self.shop_client()
        page, data = self.rename("09121112233", "Reza.Nouri")
        self.assertContains(page, "رمز همان رمز قبلی است")
        self.shop_client(user="reza.nouri")
        self.assertEqual(shop.get("/", HTTP_HOST="newshop.pistonlabs.ir").status_code, 200)  # بیرون انداخته نمی‌شود
        old = Client().post("/login/", {"username": "09121112233", "password": "Kavir-Motor-1405"}, HTTP_HOST="newshop.pistonlabs.ir")
        self.assertEqual(old.status_code, 200)
        with self.tenancy.using("newshop"):
            self.assertIsNone(otp.find_user("09121112233"))  # کد پیامکی فقط برای نام کاربریِ موبایل
            self.assertTrue(ActivityLog.objects.filter(text__contains="reza.nouri").exists())
        # فرم قدیمی دیگر کار نمی‌کند
        stale = self.panel.post("/panel/shops/newshop/username/", {**data, "username": "other"}, HTTP_HOST=self.host, follow=True)
        self.assertContains(stale, "نام کاربری عوض نشد")
        # موبایل با رقم فارسی استاندارد ذخیره می‌شود تا ورود با کد هم کار کند
        self.rename("reza.nouri", "۰۹۱۲ ۵۵۵ ۶۶۷۷")
        with self.tenancy.using("newshop"):
            self.assertEqual(otp.find_user("09125556677").username, "09125556677")
        self.shop_client(user="09125556677")

    def test_bad_or_taken_names_are_refused(self):
        with self.tenancy.using("newshop"):
            User.objects.create_user("shagerd", password="Worker-Bike-83")
        for bad in ("shagerd", "SHAGERD", "رضا", "a b", "", "09121112233"):
            with self.subTest(bad=bad):
                self.assertContains(self.rename("09121112233", bad)[0], "نام کاربری عوض نشد")
        _page, data = self.rename("shagerd", "shagerd")
        url = "/panel/shops/newshop/username/"
        self.assertEqual(Client().post(url, data, HTTP_HOST=self.host).status_code, 302)
        self.assertEqual(self.panel.get(url, HTTP_HOST=self.host).status_code, 405)
        for bad in ({"user": "x"}, {"user": "99999"}):
            self.assertEqual(self.panel.post(url, {**data, **bad}, HTTP_HOST=self.host).status_code, 404)
        self.panel.post(url, {**data, "username": "ali", "target": "x"}, HTTP_HOST=self.host)
        self.panel.post("/panel/shops/shop2/username/", {**data, "username": "ali"}, HTTP_HOST=self.host)
        with self.tenancy.using("newshop"):
            self.assertEqual(set(User.objects.values_list("username", flat=True)), {"09121112233", "shagerd"})
        with self.tenancy.using("shop2"):
            self.assertEqual(User.objects.get().username, "admin")

    def test_code_sent_to_the_old_number_cannot_log_in_after_the_change(self):
        from django.test import RequestFactory

        from . import otp

        request = RequestFactory().get("/", HTTP_HOST="newshop.pistonlabs.ir")
        with self.tenancy.using("newshop"), mock.patch("crm.otp.sms.send", return_value=(True, "")) as send:
            otp.send_code(request, "09121112233")
            code = send.call_args.args[3][0]
            User.objects.filter(username="09121112233").update(username="reza")
            self.assertIsNone(otp.check_code(request, "09121112233", code)[0])


@override_settings(OSTA_ENABLED=True, OSTA_LOCAL_MODEL="", **SITE)
class OstaPublicTests(TestCase):
    host = {"HTTP_HOST": "pistonlabs.ir"}

    @staticmethod
    def options(response):
        import json

        match = re.search(r'<script id="osta-options" type="application/json">(.*?)</script>',
                          response.content.decode(), re.S)
        return json.loads(match[1])

    def test_public_pages_have_offline_help_and_contacts(self):
        for path in ("/", "/register/", "/login/", "/pricing/", "/contact/", "/guide/", "/app/"):
            with self.subTest(path=path):
                page = self.client.get(path, **self.host)
                self.assertContains(page, 'id="osta-launch" href="/contact/"', count=1)
                self.assertContains(page, "site/osta-brain")
                self.assertContains(page, "site/osta.")
                config = self.options(page)
                self.assertFalse(any(config[k] for k in ("trial", "signup", "local", "demo", "plans")))
                self.assertNotContains(page, 'id="support-card"')

    @override_settings(SITE_CONTACT={"whatsapp": "989121234567", "phone": "02112345678"})
    def test_human_contacts_are_one_tap_away(self):
        html = self.client.get("/", **self.host).content.decode()
        human = html[html.index('class="osta-human"'):html.index('class="osta-safe"')]
        self.assertIn("https://wa.me/989121234567", human)
        self.assertIn('href="tel:02112345678"', human)

    @override_settings(OSTA_ENABLED=False, SITE_CONTACT={"phone": "12345"})
    def test_switch_restores_original_support(self):
        page = self.client.get("/", **self.host)
        self.assertNotContains(page, "osta-launch")
        self.assertContains(page, 'id="support-card"')
        self.assertNotContains(self.client.get("/login/", **self.host), "site/osta")

    def test_no_assistant_on_shop_or_panel(self):
        for host, url in (("app.pistonlabs.ir", "/login/"), ("pistonlabs.ir", "/panel/login/")):
            page = self.client.get(url, HTTP_HOST=host)
            self.assertNotIn(b"osta-options", page.content)
        for host in ("pistonlabs.ir", "app.pistonlabs.ir"):
            response = self.client.post("/osta/topic/", HTTP_HOST=host)
            self.assertEqual(response.status_code, 404)

    def test_trial_and_demo_derive_from_site_without_contact_or_shop_data(self):
        with mock.patch("crm.views_site._billing_ctx", return_value={"trial_days": 14, "signup_open": True}), \
                mock.patch("crm.views_site._demo_url", return_value="https://demo.example/try/"):
            config = self.options(self.client.get("/", **self.host))
        self.assertEqual(config, {"page": "site_home", "demo": True, "trial": 14, "signup": True,
                                  "smsUnit": 0, "plans": [], "local": False, "app": False, "code": mock.ANY})

    def test_login_value_not_in_config_and_otp_page_uses_no_chat(self):
        from django.template import RequestContext
        from django.test import RequestFactory
        from django.urls import resolve

        from .osta import public_config

        page = self.client.get("/login/?shop=private-value", **self.host)
        self.assertNotIn("private-value", str(self.options(page)))
        request = RequestFactory().get("/register/")
        request.urlconf = "crm.site_urls"
        request.resolver_match = resolve(request.path, urlconf=request.urlconf)
        ctx = RequestContext(request, {"request": request, "otp_step": {"phone": "private"}})
        self.assertIsNone(public_config(ctx))


@override_settings(OSTA_ENABLED=True, OSTA_LOCAL_MODEL="test-model", OSTA_LOCAL_PORT="8989")
class OstaLocalTests(PlatformBase):
    host = {"HTTP_HOST": "pistonlabs.ir"}

    def ask(self, question="از کجا اطلاعات بگیرم", client=None, **extra):
        from urllib.parse import urlencode

        return (client or self.client).post("/osta/topic/", urlencode({"question": question}),
                                            content_type="application/x-www-form-urlencoded", **self.host, **extra)

    def test_public_options_only_show_active_subscription_prices(self):
        from .models import Plan

        with self.platform():
            Plan.objects.all().delete()
            Plan.objects.create(name="ماهانه", months=1, price=350000)
            Plan.objects.create(name="قدیمی", months=6, price=1, is_active=False)
            Plan.objects.create(name="پیامک", kind=Plan.KIND_SMS, months=0, sms_count=10, price=1100)
        for path in ("/pricing/", "/", "/login/"):  # قیمت در هر صفحه‌ای که پرسیده شود همان پلن‌های فعال است
            config = OstaPublicTests.options(self.client.get(path, **self.host))
            self.assertEqual(config["plans"], [[1, 350000]])
        self.assertTrue(config["local"])
        self.assertNotIn("test-model", str(config))
        self.assertNotIn(b"osta-options", self.client.get("/login/", HTTP_HOST="shop2.pistonlabs.ir").content)
        self.assertEqual(self.client.post("/osta/topic/", HTTP_HOST="shop2.pistonlabs.ir").status_code, 404)

    @mock.patch("crm.osta._infer", return_value="demo")
    def test_csrf_post_only_and_disable_switch(self, infer):
        self.assertEqual(self.client.get("/osta/topic/", **self.host).status_code, 405)
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.ask(client=client).status_code, 403)
        client.get("/", **self.host)
        with override_settings(OSTA_LOCAL_MODEL=""):
            self.assertEqual(self.ask().status_code, 404)
        with override_settings(OSTA_ENABLED=False):
            self.assertEqual(self.ask().status_code, 404)
        infer.assert_not_called()
        answer = self.ask(client=client, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(answer.json(), {"topic": "demo"})
        self.assertIn("no-store", answer["Cache-Control"])

    @mock.patch("crm.osta._infer")
    def test_private_or_invalid_input_never_reaches_model(self, infer):
        for text in ("", "۰۹۱۲۱۲۳۴۵۶۷", "۱۲۳", "١٢٣", "۰۹۱۲ ۱۱۱ ۲۲۳۳", "رمز من", "کد تایید", "نام کاربری",
                     "password", "https://example.org", "ح" * 181, "م" * 2600):
            self.assertEqual(self.ask(text).status_code, 400, text)
        self.assertEqual(self.client.post("/osta/topic/", {"question": "سلام"}, **self.host).status_code, 400)
        infer.assert_not_called()

    @mock.patch("crm.osta.http.client.HTTPConnection")
    def test_loopback_only_and_no_untrusted_model_output(self, http):
        import json

        conn = http.return_value
        response = conn.getresponse.return_value
        response.status = 200
        for raw, expected in [(b'{"choices":[{"message":{"content":" demo "}}]}', "demo"),
                              (b'{"choices":[{"message":{"content":"<script>evil()</script>"}}]}', None),
                              (b'{"choices":[]}', None), (b'bad', None), (b' ' * 8193, None)]:
            response.read.return_value = raw
            result = self.ask("سلام اوستا")
            self.assertEqual(result.json(), {"topic": expected})
        http.assert_called_with("127.0.0.1", 8989, timeout=1.8)
        self.assertEqual(conn.request.call_args.args, ("POST", "/v1/chat/completions"))
        payload = json.loads(conn.request.call_args.kwargs["body"])
        self.assertEqual(payload["messages"][1], {"role": "user", "content": "سلام اوستا"})
        self.assertEqual(len(payload["messages"]), 2)
        self.assertEqual(conn.close.call_count, 5)
        self.assertEqual(self.ask().status_code, 429)
        self.assertEqual(http.call_count, 5)

    @mock.patch("crm.osta._infer")
    def test_timeout_unavailable_and_busy_do_not_break_landing(self, infer):
        from .osta import _slot

        with _slot:
            self.assertEqual(self.ask().status_code, 503)
        infer.assert_not_called()
        infer.side_effect = [TimeoutError, ConnectionRefusedError, "price"]
        for expected in [None, None, "price"]:
            self.assertEqual(self.ask().json(), {"topic": expected})
        self.assertContains(self.client.get("/", **self.host), "osta-options")


class LandingPriceTests(PlatformBase):
    def test_homepage_prices_are_the_active_plans(self):
        from .models import Plan

        with self.platform():
            Plan.objects.all().delete()
            Plan.objects.create(name="یک‌ماهه", price=300000, months=1)
            Plan.objects.create(name="یک‌ساله", price=2400000, months=12)
            Plan.objects.create(name="قدیمی", price=1, months=1, is_active=False)
            Plan.objects.create(name="بسته پیامک", kind=Plan.KIND_SMS, months=0, sms_count=500, price=77000)
        page = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        for text in ('id="price"', "۲٬۴۰۰٬۰۰۰", "ماهی ۲۰۰٬۰۰۰", "به‌صرفه‌تر"):
            self.assertContains(page, text)
        self.assertNotContains(page, "قدیمی</b>")
        self.assertNotContains(page, "۷۷٬۰۰۰")
        self.assertContains(page, "به‌صرفه‌تر", count=1)


class PanelHomeTests(PlatformBase):
    """خانه پنل: کارهای امروز، درآمد ماه، فیلترها و گزارش بدون ورودهای تکراری."""

    host = "pistonlabs.ir"

    def panel(self):
        c = Client()
        c.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST=self.host)
        return c

    def test_todo_lists_ending_and_stuck_shops_with_contact(self):
        from .models import RenewalRequest, ShopAccount

        self.signup()
        self.signup(slug="other", phone="09125556677", owner_name="سعید", shop_name="سعید موتور")
        self.set_until("newshop", 2)
        self.set_until("other", 30)
        panel = self.panel()
        page = panel.get("/panel/", HTTP_HOST=self.host)
        rows = {r["title"]: r for r in page.context["todo"]["rows"]}
        self.assertEqual(rows["رضا موتور"]["text"], "اشتراک ۲ روز دیگر تمام می‌شود")
        self.assertEqual(rows["رضا موتور"]["tel"], "09121112233")
        self.assertIn("هنوز کاری ثبت نکرده", rows["سعید موتور"]["text"])
        self.assertContains(page, 'href="tel:09125556677"')
        self.assertContains(page, "https://wa.me/989121112233?text=")
        tags = {s["key"]: s["tags"] for s in page.context["shops"]}
        self.assertEqual(tags["newshop"], ["ending", "fresh"])
        self.assertEqual(tags["other"], ["fresh"])
        self.assertEqual(tags["shop2"], ["quiet"])
        # کاری که ثبت شد، از «کارهای امروز» بیرون می‌رود؛ درخواست تمدید تازه می‌آید
        with self.tenancy.using("other"):
            c = Customer.objects.create(phone="09124443322", first_name="مینا")
            Visit.objects.create(motorcycle=Motorcycle.objects.create(customer=c, model="کلیک"), date=timezone.localdate())
        with self.platform():
            RenewalRequest.objects.create(account=ShopAccount.objects.get(slug="other"), plan_name="یک ماه", months=1,
                                          amount=300000, paid_on=timezone.localdate(), ref_code="1")
        page = panel.get("/panel/", HTTP_HOST=self.host)
        titles = [r["title"] for r in page.context["todo"]["rows"]]
        self.assertEqual(titles, ["۱ درخواست منتظر تأیید", "پشتیبان بیرون از سرور روشن نیست", "رضا موتور"])
        self.assertEqual([g["badge"] for g in page.context["menu"]], [0, 0, 1, 0, 0])
        # خیلی وقت پیش تمام شده: فقط در فیلتر، نه هر روز در «کارهای امروز»
        self.set_until("newshop", -40)
        page = panel.get("/panel/", HTTP_HOST=self.host)
        self.assertNotIn("رضا موتور", [r["title"] for r in page.context["todo"]["rows"]])
        self.assertIn("ending", next(s["tags"] for s in page.context["shops"] if s["key"] == "newshop"))

    def test_income_counts_only_approved_money_of_this_jalali_month(self):
        from . import services
        from .models import RenewalRequest, ShopAccount

        start, _end, jmonth = services.month_bounds()
        noon = lambda d: timezone.make_aware(datetime.datetime.combine(d, datetime.time(12)))
        with self.platform():
            acc = ShopAccount.objects.create(slug="shop2", shop_name="تعمیرگاه دوم")
            for amount, status, when in ((300000, "approved", start), (50000, "approved", timezone.localdate()),
                                         (900000, "rejected", start), (700000, "pending", None),
                                         (110000, "approved", start - datetime.timedelta(days=1)),
                                         (220000, "approved", start - datetime.timedelta(days=70))):
                RenewalRequest.objects.create(account=acc, plan_name="x", amount=amount, paid_on=start, ref_code="1", status=status,
                                              decided_at=noon(when) if when else None)
        income = self.panel().get("/panel/", HTTP_HOST=self.host).context["income"]
        self.assertEqual((income["now"], income["before"]), (350000, 110000))
        self.assertEqual(income["label"], services.jdatetime_month_name(jmonth))

    def test_log_hides_logins_and_every_page_has_the_grouped_menu(self):
        for _ in range(3):
            panel = self.panel()
        panel.post("/panel/activation/", {"action": "auto", "enabled": "1"}, HTTP_HOST=self.host)
        page = panel.get("/panel/", HTTP_HOST=self.host)
        self.assertEqual([r.text for r in page.context["log"]], ["پیامک پیگیری خودکار ثبت‌نامی‌ها روشن شد"])
        self.assertContains(page, "ورود قبلی به پنل")
        for url, group, tab in (("/panel/", "خانه", "همه تعمیرگاه‌ها"), ("/panel/shops/new/", "خانه", "تعمیرگاه تازه"),
                                ("/panel/empty-shops/", "خانه", "خالی‌ها"), ("/panel/shops/shop2/", "خانه", "همه تعمیرگاه‌ها"),
                                ("/panel/activation/", "پیگیری", "فعال‌شدن"), ("/panel/ratings/", "پیگیری", "نظرها"),
                                ("/panel/renewals/", "پول", "تمدیدها"), ("/panel/plans/", "پول", "پلن‌ها"),
                                ("/panel/payment/", "پول", "درگاه پرداخت"), ("/panel/sms/", "پیامک", None),
                                ("/panel/site/", "سایت و اپ", "سایت"), ("/panel/app/", "سایت و اپ", "اپ اندروید")):
            with self.subTest(url=url):
                page = panel.get(url, HTTP_HOST=self.host)
                self.assertEqual(page.status_code, 200)
                self.assertEqual([g["label"] for g in page.context["menu"] if g["on"]], [group])
                self.assertEqual([t["label"] for t in page.context["tabs"] if t["on"]], [tab] if tab else [])
                self.assertContains(page, 'class="bottom-nav"')

    def test_shop_page_keeps_dangerous_buttons_folded_at_the_end(self):
        from .models import StaffProfile

        with self.tenancy.using("shop2"):
            for name, role in (("shagerd", StaffProfile.ROLE_WORKER), ("paziresh", StaffProfile.ROLE_RECEPTION)):
                StaffProfile.objects.create(user=User.objects.create_user(name), role=role)
        page = self.panel().get("/panel/shops/shop2/", HTTP_HOST=self.host)
        html = page.content.decode()
        self.assertGreater(html.index("btn danger"), html.index('<details class="fold danger-zone">'))
        self.assertGreater(html.index("danger-zone"), html.index('id="login-help"'))
        self.assertEqual({u["username"]: u["role"] for u in page.context["s"]["users"]},
                         {"admin": "مدیر", "shagerd": "تعمیرکار / شاگرد", "paziresh": "پذیرش"})


class SeoTests(PlatformBase):
    """فقط سایت معرفی در گوگل؛ تعمیرگاه‌ها و پنل هیچ‌وقت."""

    def ld_types(self, resp):
        import json
        import re

        return {json.loads(b)["@type"]: json.loads(b) for b in
                re.findall(r'<script type="application/ld\+json">(.*?)</script>', resp.content.decode(), re.S)}

    def test_robots_sitemap_and_www(self):
        from . import guides

        robots = self.client.get("/robots.txt", HTTP_HOST="pistonlabs.ir").content.decode()
        self.assertIn("Sitemap: http://pistonlabs.ir/sitemap.xml", robots)
        self.assertIn("Disallow: /panel/", robots)
        sitemap = self.client.get("/sitemap.xml", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(sitemap["Content-Type"], "application/xml")
        body = sitemap.content.decode()
        for path in ["/", "/pricing/", "/guide/"] + [f"/guide/{g['slug']}/" for g in guides.GUIDES]:
            self.assertIn(f"<loc>http://pistonlabs.ir{path}</loc>", body)
        self.assertNotIn("/panel/", body)
        self.assertNotIn("www.pistonlabs", body)
        www = self.client.get("/pricing/?a=1", HTTP_HOST="www.pistonlabs.ir")
        self.assertEqual((www.status_code, www["Location"]), (301, "http://pistonlabs.ir/pricing/?a=1"))
        slash = self.client.get("/guide", HTTP_HOST="pistonlabs.ir")
        self.assertEqual((slash.status_code, slash["Location"]), (301, "/guide/"))

    def test_google_verification_file_only_on_the_site(self):
        name = "googleb578323c416a17cf.html"
        page = self.client.get(f"/{name}", HTTP_HOST="pistonlabs.ir")
        self.assertEqual((page.status_code, page.content.decode()), (200, f"google-site-verification: {name}"))
        self.assertNotIn("X-Robots-Tag", page)
        # کد کس دیگری تأیید نمی‌شود، و زیردامنه تعمیرگاه‌ها هم جواب نمی‌دهد
        for path, host in (("/google0000000000000000.html", "pistonlabs.ir"), (f"/{name}", "shop2.pistonlabs.ir")):
            self.assertNotContains(self.client.get(path, HTTP_HOST=host, follow=False), "google-site-verification",
                                   status_code=self.client.get(path, HTTP_HOST=host).status_code)

    def test_shops_and_panel_are_never_indexed(self):
        shop_robots = self.client.get("/robots.txt", HTTP_HOST="shop2.pistonlabs.ir")
        self.assertEqual(shop_robots.content.decode(), "User-agent: *\nDisallow: /\n")
        self.assertEqual(self.client.get("/login/", HTTP_HOST="shop2.pistonlabs.ir")["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(self.client.get("/panel/login/", HTTP_HOST="pistonlabs.ir")["X-Robots-Tag"], "noindex, nofollow")
        home = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        self.assertFalse(home.has_header("X-Robots-Tag"))
        self.assertContains(home, '<link rel="canonical" href="http://pistonlabs.ir/">')

    def test_home_structured_data_is_real(self):
        home = self.client.get("/", HTTP_HOST="pistonlabs.ir")
        types = self.ld_types(home)
        self.assertTrue({"Organization", "WebSite", "SoftwareApplication", "FAQPage"} <= set(types))
        self.assertNotIn("aggregateRating", types["SoftwareApplication"])  # بدون رأی کافی، امتیازی اعلام نمی‌شود
        self.assertContains(home, "site/img/og")
        self.assertContains(home, 'href="/guide/')
        self.assertContains(home, 'property="og:url" content="http://pistonlabs.ir/"')
        from .seo import _dump

        self.assertNotIn("</", _dump({"x": "</script><b>"}))

    def test_guides(self):
        from pathlib import Path

        from django.conf import settings as conf

        from . import guides

        hub = self.client.get("/guide/", HTTP_HOST="pistonlabs.ir")
        for g in guides.GUIDES:
            self.assertTrue((Path(conf.BASE_DIR) / f"crm/templates/site/guides/{g['slug']}.html").exists())
            self.assertContains(hub, f"/guide/{g['slug']}/")
            page = self.client.get(f"/guide/{g['slug']}/", HTTP_HOST="pistonlabs.ir")
            self.assertContains(page, f"<h1>{g['title']}</h1>", html=False)
            self.assertContains(page, f'<link rel="canonical" href="http://pistonlabs.ir/guide/{g["slug"]}/">')
            self.assertEqual(self.ld_types(page)["Article"]["headline"], g["title"])
            self.assertLessEqual(len(g["description"]), 170)
        self.assertEqual(self.client.get("/guide/nope/", HTTP_HOST="pistonlabs.ir").status_code, 404)
        self.assertContains(self.client.get("/guide/motorcycle-intake-form/", HTTP_HOST="pistonlabs.ir"), 'class="print-form"')

    def test_search_console_verification_from_panel(self):
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        bad = panel.post("/panel/site/", {"section": "seo", "google": "<script>alert(1)</script>", "bing": ""},
                         HTTP_HOST="pistonlabs.ir")
        self.assertContains(bad, "این کد درست نیست")
        self.assertNotContains(self.client.get("/", HTTP_HOST="pistonlabs.ir"), "google-site-verification")
        panel.post("/panel/site/", {"section": "seo", "bing": "",
                                    "google": '<meta name="google-site-verification" content="Ab12_cd-34EF5678gh" />'},
                   HTTP_HOST="pistonlabs.ir")
        self.assertContains(self.client.get("/", HTTP_HOST="pistonlabs.ir"),
                            '<meta name="google-site-verification" content="Ab12_cd-34EF5678gh">')
        # تعمیرگاه‌ها کد سایت را نمی‌گیرند
        self.assertNotContains(self.client.get("/login/", HTTP_HOST="shop2.pistonlabs.ir"), "google-site-verification")


class SignupFollowupTests(PlatformBase):
    """پیامک پیگیری به ثبت‌نامی‌ای که هنوز کار ثبت نکرده؛ هزینه با پیستون، فقط روز، هر قدم یک بار."""

    def setUp(self):
        super().setUp()
        from . import sitecfg

        self.sitecfg = sitecfg
        sitecfg.save_sms({"enabled": True, "username": "piston", "password": "secret-pass", "sender": "",
                          "bodies": {"welcome1": "501", "welcome2": "502"}})
        sitecfg.save_contact({"phone": "02112345678"})
        self.signup()
        # زمان ثبت‌نام ثابت (صبح)، تا نتیجه به ساعت اجرای تست بستگی نداشته باشد
        from .models import ShopAccount

        with self.platform():
            ShopAccount.objects.filter(slug="newshop").update(
                created_at=timezone.make_aware(datetime.datetime(2026, 1, 10, 8, 0)))
        self.sent = []
        self.fail = False

    def gate(self):
        import json

        def reply(req, timeout=None):
            self.sent.append(json.loads(req.data))
            return fara_reply("35", status=0, text="Blacklist") if self.fail else fara_reply("4512345678901234")

        return mock.patch("urllib.request.urlopen", side_effect=reply)

    def at(self, days, hour=10):
        """زمانی «days» روز بعد از ثبت‌نام newshop، ساعت hour به وقت تهران."""
        from .models import ShopAccount

        with self.platform():
            created = ShopAccount.objects.get(slug="newshop").created_at
        local = timezone.localtime(created + datetime.timedelta(days=days))
        return local.replace(hour=hour, minute=0)

    def acc(self, slug="newshop"):
        from .models import ShopAccount

        with self.platform():
            return ShopAccount.objects.get(slug=slug)

    def run_at(self, when):
        from . import followups

        with self.gate():
            return followups.run(now=when)

    def test_two_steps_then_stop(self):
        from .models import SmsLog

        credit = self.acc().sms_credit
        self.assertEqual(self.run_at(self.at(0, hour=23))["sent"], 0)
        self.assertEqual(self.run_at(self.at(0))["sent"], 0)  # هنوز یک روز نشده
        self.assertEqual(self.run_at(self.at(1, hour=7))["sent"], 0)  # صبح زود نه
        self.assertEqual(self.run_at(self.at(1, hour=11))["sent"], 1)
        self.assertEqual((self.sent[-1]["bodyId"], self.sent[-1]["to"]), (501, "09121112233"))
        self.assertEqual(self.sent[-1]["text"], "رضا نوری;رضا موتور")
        self.assertEqual(self.run_at(self.at(1, hour=12))["sent"], 0)  # هر قدم یک بار
        self.assertEqual(self.run_at(self.at(3, hour=12))["sent"], 1)
        self.assertEqual((self.sent[-1]["bodyId"], self.sent[-1]["text"]), (502, "رضا نوری;02112345678"))
        self.assertEqual(self.run_at(self.at(6))["sent"], 0)
        acc = self.acc()
        self.assertEqual((acc.followups, acc.sms_credit), (2, credit))  # از اعتبار تعمیرگاه کم نشد
        with self.tenancy.using("newshop"):
            self.assertFalse(SmsLog.objects.exists())  # در کیف پول تعمیرگاه هم نیامد

    def test_no_message_once_the_shop_has_work_or_sms_is_not_ready(self):
        with self.tenancy.using("newshop"):
            c = Customer.objects.create(phone="09124443322")
            Visit.objects.create(motorcycle=Motorcycle.objects.create(customer=c, model="کلیک"), date=timezone.localdate())
        self.assertEqual(self.run_at(self.at(1))["sent"], 0)
        self.assertEqual(self.sent, [])
        with self.tenancy.using("newshop"):
            Visit.objects.all().delete()
        self.sitecfg.save_sms({"enabled": True, "username": "piston", "password": "secret-pass", "sender": "",
                               "bodies": {"otp": "777"}})
        self.assertEqual(self.run_at(self.at(1))["skipped"], 1)  # الگو کد ندارد: نه ارسال، نه علامت
        self.assertEqual(self.acc().followups, 0)

    def test_failed_send_waits_a_day(self):
        self.fail = True
        out = self.run_at(self.at(1))
        self.assertEqual(out["failed"], 1)
        acc = self.acc()
        self.assertEqual(acc.followups, 0)
        self.assertTrue(acc.followup_error)
        self.assertEqual(self.run_at(self.at(1, hour=15))["failed"], 0)  # همان روز دوباره نه
        self.fail = False
        self.assertEqual(self.run_at(self.at(2, hour=15))["sent"], 1)

    def test_old_signups_only_from_the_panel_queue(self):
        from .models import ShopAccount

        with self.platform():
            ShopAccount.objects.filter(slug="newshop").update(
                created_at=timezone.now() - datetime.timedelta(days=30))
        now = timezone.localtime().replace(hour=10)
        self.assertEqual(self.run_at(now)["sent"], 0)
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        page = panel.get("/panel/activation/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "پیامک پیگیری خودکار")
        self.assertEqual(page.context["fu"]["waiting"], 1)  # فقط newshop (shop2 حساب با موبایل ندارد)
        self.assertTrue(page.context["fu"]["ready1"] and page.context["fu"]["ready2"])
        panel.post("/panel/activation/", {"action": "queue", "slug": "newshop"}, HTTP_HOST="pistonlabs.ir")
        self.assertTrue(self.acc().followup_queued)
        self.sitecfg.save_followup(False)  # خودکار خاموش؛ صف دستی همچنان می‌رود
        self.assertEqual(self.run_at(now)["sent"], 1)
        acc = self.acc()
        self.assertEqual((acc.followups, acc.followup_queued), (1, False))
        # خاموش/روشن از پنل
        panel.post("/panel/activation/", {"action": "auto", "enabled": "1"}, HTTP_HOST="pistonlabs.ir")
        self.assertTrue(self.sitecfg.followup()["enabled"])
        self.assertEqual(Client().post("/panel/activation/", {"action": "queue_all"}, HTTP_HOST="pistonlabs.ir").status_code, 302)

    def test_cron_runs_the_command(self):
        from pathlib import Path

        from django.conf import settings as conf

        cron = (Path(conf.BASE_DIR) / "deploy/crontab").read_text(encoding="utf-8")
        self.assertIn("manage.py signup_followups", cron)


class CustomerImportTests(Base):
    """مشتری‌های قبلی از هر اکسل/CSV ساده."""

    def upload(self, name, data, client=None):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return (client or self.client).post(reverse("crm:import_customers"),
                                            {"file": SimpleUploadedFile(name, data)})

    def confirm(self, preview):
        return self.client.post(reverse("crm:import_customers"), {"step": "confirm", "token": preview.context["token"]})

    def test_excel_with_headers(self):
        from .xlsx import write_rows

        data = write_rows([
            ["ردیف", "نام مشتری", "شماره تماس", "مدل موتور", "شماره پلاک", "کیلومتر"],
            ["1", "رضا احمدی", "۰۹۱۲۷۷۷۸۸۸۹", "هوندا ۱۲۵", "۱۲۳-۴۵۶", "۱۲٬۰۰۰"],
            ["2", "رضا احمدی", "9127778889", "Click 125", "", ""],  # همان موبایل، موتور دوم
            ["3", "علی تکراری", "09121234567", "", "", ""],  # در پیستون هست
            ["4", "بی‌شماره", "021555", "", "", ""],
        ])
        preview = self.upload("list.xlsx", data)
        self.assertEqual(preview.context["preview"], {"new": 1, "existing": 1, "bikes": 2})
        self.assertEqual(preview.context["problem_count"], 1)
        self.assertEqual(Customer.objects.count(), 1)  # پیش‌نمایش چیزی ذخیره نمی‌کند
        done = self.confirm(preview)
        self.assertEqual(done.context["done"], {"new": 1, "existing": 1, "bikes": 2})
        reza = Customer.objects.get(phone="09127778889")
        self.assertEqual((reza.first_name, reza.last_name), ("رضا", "احمدی"))
        self.assertIn(12000, {m.current_km for m in reza.motorcycles.all()})
        self.assertEqual({m.plate for m in reza.motorcycles.all()}, {"123-456", ""})
        self.assertEqual(Customer.objects.get(phone="09121234567").first_name, "علی")  # نام قبلی دست نخورد
        # دوباره همان فایل: چیزی تکراری ساخته نمی‌شود
        again = self.confirm(self.upload("list.xlsx", data))
        self.assertEqual(again.context["done"]["new"], 0)
        self.assertEqual(again.context["done"]["bikes"], 0)
        self.assertEqual(Motorcycle.objects.filter(customer=reza).count(), 2)

    def test_csv_without_headers_and_owner_only(self):
        data = "حسن کریمی,9351112233\nمریم نوری,+989351112244\n".encode("utf-8")
        preview = self.upload("contacts.csv", data)
        self.assertEqual(preview.context["preview"]["new"], 2)
        self.confirm(preview)
        self.assertEqual(Customer.objects.get(phone="09351112244").full_name, "مریم نوری")
        bad = self.upload("x.csv", "فقط,متن\nبدون,شماره\n".encode("utf-8"))
        self.assertContains(bad, "ستون شماره موبایل پیدا نشد")
        sample = self.client.get(reverse("crm:import_customers_sample"))
        self.assertEqual(sample["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        worker = User.objects.create_user("shagerd2", password="pass-12345")
        c = Client()
        c.force_login(worker)
        self.assertNotEqual(c.get(reverse("crm:import_customers")).status_code, 200)
        self.assertContains(self.client.get("/"), reverse("crm:import_customers"))  # کارت شروع داشبورد


class StartRewardTests(PlatformBase):
    def setUp(self):
        super().setUp()
        from . import sitecfg

        sitecfg.save_rewards({"start_jobs": 2, "start_days": 7, "referrer_days": 30, "friend_days": 7})
        self.signup()

    def until(self):
        from .models import ShopAccount

        with self.platform():
            return ShopAccount.objects.get(slug="newshop").paid_until

    def test_bonus_once_after_first_jobs(self):
        from . import subscription

        shop = self.shop_client()
        before = self.until()
        dash = shop.get("/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(dash, "با ثبت ۲ کار اول، ۷ روز اشتراک هدیه می‌گیرید")
        data = {"phone": "09125556677", "motorcycle": "new", "bike_brand": "sym", "bike_model": "Cruisym 300",
                "date": jalali_str(timezone.localdate()), "sms_consent": "on"}
        shop.post("/jobs/new/", dict(data, submission_id="a" * 32), HTTP_HOST="newshop.pistonlabs.ir")
        self.assertEqual(self.until(), before)
        self.assertContains(shop.get("/", HTTP_HOST="newshop.pistonlabs.ir"), "۱ کار دیگر ثبت کنید و ۷ روز اشتراک هدیه بگیرید")
        second = shop.post("/jobs/new/", dict(data, phone="09125556678", submission_id="b" * 32),
                           HTTP_HOST="newshop.pistonlabs.ir", follow=True)
        self.assertContains(second, "روز هدیه به اشتراک پیستون شما اضافه شد")
        self.assertEqual(self.until(), before + datetime.timedelta(days=7))
        self.assertEqual(subscription.read_until("newshop"), before + datetime.timedelta(days=7))
        shop.post("/jobs/new/", dict(data, phone="09125556679", submission_id="c" * 32), HTTP_HOST="newshop.pistonlabs.ir")
        self.assertEqual(self.until(), before + datetime.timedelta(days=7))  # یک بار
        self.assertNotContains(shop.get("/", HTTP_HOST="newshop.pistonlabs.ir"), "اشتراک هدیه بگیرید")


class ReferralTests(PlatformBase):
    def setUp(self):
        super().setUp()
        from . import sitecfg

        self.sitecfg = sitecfg
        sitecfg.save_rewards({"start_jobs": 5, "start_days": 7, "referrer_days": 30, "friend_days": 7})
        self.signup()  # newshop: معرف

    def acc(self, slug):
        from .models import ShopAccount

        with self.platform():
            return ShopAccount.objects.get(slug=slug)

    def test_invite_link_signup_and_reward_after_first_paid_plan(self):
        from . import subscription
        from .models import Plan, RenewalRequest

        go = self.client.get("/r/newshop/", HTTP_HOST="pistonlabs.ir")
        self.assertRedirects(go, "/register/?ref=newshop", fetch_redirect_response=False)
        page = self.client.get("/register/?ref=newshop", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "«رضا موتور» شما را معرفی کرده")
        self.assertEqual(page.cookies["piston_ref"].value, "newshop")
        bad = self.signup(slug="friend", phone="09125550000", ref="nobody")
        self.assertContains(bad, "این کد معرف پیدا نشد")
        trial = self.sitecfg.billing()["trial_days"]
        self.signup(slug="friend", phone="09125550000", shop_name="دوست موتور", ref="https://newshop.pistonlabs.ir/")
        friend = self.acc("friend")
        self.assertEqual(friend.referred_by_id, self.acc("newshop").pk)
        self.assertEqual(friend.paid_until, timezone.localdate() + datetime.timedelta(days=trial + 7))
        before = self.acc("newshop").paid_until
        with self.platform():
            sms = RenewalRequest.objects.create(account=friend, kind=Plan.KIND_SMS, plan_name="پیامک", sms_count=50,
                                                amount=50000, ref_code="1", paid_on=timezone.localdate())
            subscription.apply_renewal(sms)
        self.assertEqual(self.acc("newshop").paid_until, before)  # خرید پیامک هدیه نمی‌دهد
        with self.platform():
            for code in ("2", "3"):
                req = RenewalRequest.objects.create(account=friend, kind=Plan.KIND_PLAN, plan_name="یک ماه", months=1,
                                                    amount=300000, ref_code=code, paid_on=timezone.localdate())
                subscription.apply_renewal(req)
        self.assertEqual(self.acc("newshop").paid_until, before + datetime.timedelta(days=30))  # فقط یک بار
        self.assertEqual(subscription.read_until("newshop"), before + datetime.timedelta(days=30))
        invite = self.shop_client().get("/invite/", HTTP_HOST="newshop.pistonlabs.ir")
        self.assertContains(invite, "/r/newshop/")
        self.assertContains(invite, "دوست موتور")
        self.assertContains(invite, "روز هدیه گرفتید")

    def test_unlimited_account_gets_no_day_bonus_and_reward_off(self):
        from . import rewards

        self.sitecfg.save_rewards({"start_jobs": 5, "start_days": 7, "referrer_days": 0, "friend_days": 0})
        trial = self.sitecfg.billing()["trial_days"]
        self.signup(slug="friend", phone="09125550000", ref="newshop")
        friend = self.acc("friend")
        self.assertEqual(friend.paid_until, timezone.localdate() + datetime.timedelta(days=trial))
        self.assertEqual(rewards.reward_referrer(friend), 0)
        from .models import ShopAccount

        with self.platform():
            ShopAccount.objects.filter(slug="newshop").update(paid_until=None)
        self.assertIsNone(rewards.add_days(self.acc("newshop").pk, 10))


class AndroidApiTests(PlatformBase):
    """API اپ اندروید: ورود با توکن، کارها، مشتری‌ها؛ قانون‌ها همان وب."""

    HOST = "newshop.pistonlabs.ir"

    def setUp(self):
        super().setUp()
        self.signup()

    def req(self, method, path, data=None, token=None, host=None, **extra):
        import json

        headers = {"HTTP_HOST": host or self.HOST}
        if token:
            headers["HTTP_AUTHORIZATION"] = f"Token {token}"
        fn = getattr(Client(), method.lower())
        if method in ("POST", "DELETE") and data is not None and not extra.get("multipart"):
            return fn(path, json.dumps(data), content_type="application/json", **headers)
        if extra.get("multipart"):
            return fn(path, data, **headers)
        return fn(path, data or {}, **headers)

    def login(self, user="09121112233", password="Kavir-Motor-1405", host=None):
        r = self.req("POST", "/api/v1/auth/login/", {"username": user, "password": password, "device": "Test"}, host=host)
        self.assertEqual(r.status_code, 200, r.content[:300])
        return r.json()["token"]

    def test_find_shop_and_login(self):
        found = self.req("POST", "/api/v1/find-shop/", {"q": "۰۹۱۲۱۱۱۲۲۳۳"}, host="pistonlabs.ir")
        self.assertEqual(found.json()["shops"][0]["host"], self.HOST)
        self.assertEqual(self.req("POST", "/api/v1/find-shop/", {"q": "https://newshop.pistonlabs.ir/"},
                                   host="pistonlabs.ir").json()["shops"][0]["slug"], "newshop")
        self.assertEqual(self.req("POST", "/api/v1/find-shop/", {"q": "nope"}, host="pistonlabs.ir").status_code, 404)
        bad = self.req("POST", "/api/v1/auth/login/", {"username": "09121112233", "password": "wrong-pass"})
        self.assertEqual((bad.status_code, bad.json()["error"]), (400, "bad_credentials"))
        token = self.login()
        me = self.req("GET", "/api/v1/me/", token=token).json()
        self.assertTrue(me["user"]["owner"])
        self.assertEqual(me["shop"]["slug"], "newshop")
        self.assertEqual(self.req("GET", "/api/v1/me/").status_code, 401)
        # توکن یک تعمیرگاه در تعمیرگاه دیگر کار نمی‌کند
        self.assertEqual(self.req("GET", "/api/v1/me/", token=token, host="shop2.pistonlabs.ir").status_code, 401)
        # نشست وب (کوکی) بدون توکن قبول نیست
        web = self.shop_client()
        self.assertEqual(web.get("/api/v1/me/", HTTP_HOST=self.HOST).status_code, 401)
        # عوض شدن رمز، توکن را باطل می‌کند
        with self.tenancy.using("newshop"):
            u = User.objects.get(username="09121112233")
            u.set_password("Another-Pass-1405")
            u.save()
        self.assertEqual(self.req("GET", "/api/v1/me/", token=token).status_code, 401)
        # قفل بعد از چند رمز اشتباه
        from django.conf import settings as conf

        for _ in range(conf.LOGIN_MAX_FAILURES):
            self.req("POST", "/api/v1/auth/login/", {"username": "09121112233", "password": "bad-bad-bad"})
        locked = self.req("POST", "/api/v1/auth/login/", {"username": "09121112233", "password": "Another-Pass-1405"})
        self.assertEqual(locked.status_code, 429)

    def test_job_flow(self):
        token = self.login()
        cat = self.req("GET", "/api/v1/catalog/", token=token).json()
        self.assertTrue(cat["statuses"])
        made = self.req("POST", "/api/v1/jobs/", {
            "phone": "۰۹۱۲۵۵۵۶۶۷۷", "first_name": "سارا", "motorcycle": "new", "bike_brand": "Honda",
            "bike_model": "Click 125", "complaint": "صدای زنجیر", "submission_id": "11111111-1111-1111-1111-111111111111",
        }, token=token)
        self.assertEqual(made.status_code, 201, made.content[:400])
        job = made.json()["job"]
        self.assertEqual(job["customer"]["phone"], "09125556677")
        again = self.req("POST", "/api/v1/jobs/", {
            "phone": "09125556677", "motorcycle": "new", "submission_id": "11111111-1111-1111-1111-111111111111",
        }, token=token)
        self.assertFalse(again.json()["created"])  # دوباره زدن، کار تکراری نمی‌سازد
        pk = job["id"]
        with self.tenancy.using("newshop"):
            service = ServiceType.objects.filter(is_active=True).first()
        line = self.req("POST", f"/api/v1/jobs/{pk}/lines/", {"kind": "labor", "service_type": service.pk,
                                                                "description": service.name, "qty": "1",
                                                                "unit_price": "۲۰۰٬۰۰۰"}, token=token)
        self.assertEqual(line.status_code, 201, line.content[:300])
        self.assertEqual(line.json()["job"]["grand_total"], 200000)
        ready = self.req("POST", f"/api/v1/jobs/{pk}/status/", {"status": "ready"}, token=token)
        self.assertEqual(ready.json()["job"]["status"], "ready")
        paid = self.req("POST", f"/api/v1/jobs/{pk}/payments/", {"amount": "200000", "method": "cash"}, token=token)
        self.assertEqual(paid.json()["job"]["balance"], 0)
        payment_id = paid.json()["job"]["payments"][0]["id"]
        self.assertEqual(self.req("GET", "/api/v1/jobs/", {"bucket": "ready"}, token=token).json()["count"], 1)
        # لغو با پرداخت: اول باید تکلیف روشن شود
        cancel = self.req("POST", f"/api/v1/jobs/{pk}/status/", {"status": "cancelled"}, token=token)
        self.assertEqual((cancel.status_code, cancel.json()["paid"]), (409, 200000))
        gone = self.req("DELETE", f"/api/v1/jobs/{pk}/payments/{payment_id}/", {}, token=token)
        self.assertEqual(gone.json()["job"]["paid"], 0)
        # گزارش کارها
        with self.tenancy.using("newshop"):
            self.assertTrue(ActivityLog.objects.filter(text__contains="پذیرش موتور").exists())
            self.assertTrue(ActivityLog.objects.filter(text__contains="دریافت نقد").exists())
        # مشتری‌ها و جستجو
        self.assertEqual(self.req("GET", "/api/v1/lookup/", {"phone": "09125556677"}, token=token).json()["bikes"][0]["model"],
                         "Click 125")
        self.assertEqual(self.req("GET", "/api/v1/customers/", {"q": "سارا"}, token=token).json()["count"], 1)
        self.assertTrue(self.req("GET", "/api/v1/search/", {"q": "Click"}, token=token).json()["bikes"])

    def test_worker_rules_photos_and_web_bridge(self):
        with self.tenancy.using("newshop"):
            User.objects.create_user("worker", password="Worker-Pass-1405")
            c = Customer.objects.create(phone="09124443322", first_name="مینا")
            v = Visit.objects.create(motorcycle=Motorcycle.objects.create(customer=c, model="کلیک"),
                                     date=timezone.localdate())
            v.set_status(Visit.STATUS_DELIVERED)
        owner = self.login()
        worker = self.login("worker", "Worker-Pass-1405")
        dash = self.req("GET", "/api/v1/dashboard/", token=worker).json()
        self.assertIsNone(dash["money"])
        self.assertIsNotNone(self.req("GET", "/api/v1/dashboard/", token=owner).json()["money"])
        job = self.req("GET", f"/api/v1/jobs/{v.pk}/", token=worker).json()
        self.assertFalse(job["can"]["edit"])
        self.assertEqual(self.req("POST", f"/api/v1/jobs/{v.pk}/status/", {"status": "ready"}, token=worker).status_code, 403)
        # عکس
        from django.core.files.uploadedfile import SimpleUploadedFile

        up = self.req("POST", f"/api/v1/jobs/{v.pk}/photos/",
                      {"photos": SimpleUploadedFile("a.png", PNG, "image/png"), "stage": "after"}, token=owner,
                      multipart=True)
        self.assertEqual(up.status_code, 201, up.content[:300])
        photo_url = up.json()["job"]["photos"][0]["url"]
        self.assertEqual(self.req("GET", photo_url, token=owner).status_code, 200)
        self.assertEqual(self.req("GET", photo_url).status_code, 401)
        # ورود به وب داخل اپ با لینک یک‌بارمصرف
        link = self.req("POST", "/api/v1/auth/web/", {"next": "/money/"}, token=owner).json()["url"]
        path = link.split(self.HOST, 1)[1]
        web = Client()
        first = web.get(path, HTTP_HOST=self.HOST)
        self.assertEqual((first.status_code, first["Location"]), (302, "/money/"))
        self.assertEqual(web.get("/money/", HTTP_HOST=self.HOST).status_code, 200)
        self.assertEqual(Client().get(path, HTTP_HOST=self.HOST)["Location"], "/login/")  # یک بار

    def test_demo_login_only_on_demo(self):
        self.assertEqual(self.req("POST", "/api/v1/auth/demo/", {}).status_code, 404)

    def test_expired_subscription_answers_json(self):
        token = self.login()
        self.set_until("newshop", -10)
        r = self.req("GET", "/api/v1/jobs/", token=token)
        self.assertEqual((r.status_code, r.json()["error"]), (402, "subscription_expired"))
        me = self.req("GET", "/api/v1/me/", token=token)
        self.assertEqual(me.json()["subscription"]["status"], "expired")


class SignupDuplicatesTests(PlatformBase):
    def panel(self):
        c = Client()
        c.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        return c

    def test_central_login_finds_the_shop_by_phone(self):
        self.signup()
        resp = self.client.get("/login/", {"shop": "۰۹۱۲۱۱۱۲۲۳۳"}, HTTP_HOST="pistonlabs.ir")
        self.assertRedirects(resp, "http://newshop.pistonlabs.ir/login/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/login/", {"shop": "09120000000"}, HTTP_HOST="pistonlabs.ir"),
                            "با این شماره تعمیرگاهی پیدا نشد")
        # با آدرس هم مثل قبل
        self.assertEqual(self.client.get("/login/", {"shop": "newshop"}, HTTP_HOST="pistonlabs.ir").status_code, 302)

    def test_login_form_keeps_phone_out_of_browser_address(self):
        self.signup()
        host = "pistonlabs.ir"
        client = Client(enforce_csrf_checks=True)
        page = client.get("/login/", HTTP_HOST=host)
        self.assertContains(page, 'method="post" action="/login/"')
        self.assertIn("no-store", page.headers["Cache-Control"])
        post = {"shop": "۰۹۱۲۱۱۱۲۲۳۳"}
        self.assertEqual(client.post("/login/", post, HTTP_HOST=host).status_code, 403)
        post["csrfmiddlewaretoken"] = client.cookies["csrftoken"].value
        self.assertRedirects(client.post("/login/", post, HTTP_HOST=host),
                             "http://newshop.pistonlabs.ir/login/", fetch_redirect_response=False)
        # رقمی که بخشی از آدرس است نباید جست‌وجوی موبایل شود.
        post["shop"] = "motor09121112233.pistonlabs.ir"
        self.assertContains(client.post("/login/", post, HTTP_HOST=host), "با این آدرس پیدا نشد")

    def test_signup_rechecks_phone_after_parallel_validation(self):
        from . import signup

        def form(slug, mobile):
            f = signup.SignupForm({
                "owner_name": "رضا", "phone": mobile, "shop_name": "نمونه",
                "slug": slug, "password": "Shop-Access-445", "accept": "on",
            })
            self.assertTrue(f.is_valid(), f.errors)
            return f

        with self.platform():
            first = form("newshop", "۰۹۱۲۱۱۱۲۲۳۳")
            second = form("other", "09121112233")
            signup.create_shop(first)
            with self.assertRaises(signup.SignupConflict):
                signup.create_shop(second)
        self.assertTrue(self.tenancy.exists("newshop"))
        self.assertFalse(self.tenancy.exists("other"))

    def test_busy_signup_shows_message_and_releases_lock(self):
        with self.platform(), self.tenancy.platform_lock(("mobile", "09121112233")) as acquired:
            self.assertTrue(acquired)
            response = self.signup()
            self.assertContains(response, "ثبت‌نام در حال انجام است")
            self.assertNotContains(response, "Kavir-Motor-1405")
            self.assertFalse(self.tenancy.exists("newshop"))
        self.assertEqual(self.signup().status_code, 302)

    def test_done_page_copies_only_permanent_details_and_handles_expired_ticket(self):
        from django.core.cache import cache

        self.signup()
        page = self.client.get("/register/done/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "کپی اطلاعات ورود بدون رمز")
        copied = re.findall(r'data-copy="([^"]*)"', page.content.decode())
        self.assertIn("http://newshop.pistonlabs.ir/login/", copied[-1])
        self.assertIn("09121112233", copied[-1])
        self.assertNotIn("/welcome/", "".join(copied))
        self.assertNotContains(page, "Kavir-Motor-1405")
        cache.clear()
        retry = self.client.get("/register/done/", HTTP_HOST="pistonlabs.ir")
        self.assertNotContains(retry, "/welcome/")
        self.assertContains(retry, 'href="http://newshop.pistonlabs.ir/login/"')

    def test_pending_request_not_hidden_by_ten_later_decisions(self):
        from .models import Plan, RenewalRequest, ShopAccount

        self.signup()
        shop = self.shop_client()
        host = "newshop.pistonlabs.ir"
        with self.platform():
            plan = Plan.objects.filter(kind=Plan.KIND_PLAN).first()
            acc = ShopAccount.objects.get(slug="newshop")
            for n in range(11):
                RenewalRequest.objects.create(
                    account=acc, plan_name=plan.name, months=1, amount=plan.price,
                    paid_on=timezone.localdate(), ref_code=str(12000+n),
                    status=RenewalRequest.REJECTED if n else RenewalRequest.PENDING,
                )
        page = shop.get("/account/", HTTP_HOST=host)
        self.assertTrue(page.context["pending"])
        self.assertFalse(page.context["pending_sms"])
        self.assertContains(page, "12000")
        self.assertEqual(len(page.context["renewals"]), 10)
        shop.post("/account/", {"plan": plan.pk, "ref_code": "345678",
                                "paid_on": jalali_str(timezone.localdate())}, HTTP_HOST=host)
        with self.platform():
            self.assertEqual(acc.renewals.filter(status=RenewalRequest.PENDING).count(), 1)

    def test_busy_renewal_never_claims_payment_or_writes_twice(self):
        from .models import Plan, RenewalRequest

        self.signup()
        shop = self.shop_client()
        host = "newshop.pistonlabs.ir"
        with self.platform(), self.tenancy.platform_lock(("shop", "newshop")) as acquired:
            self.assertTrue(acquired)
            data = {"plan": Plan.objects.filter(kind="plan").first().pk, "ref_code": "623701",
                    "paid_on": jalali_str(timezone.localdate())}
            shop.post("/account/", data, HTTP_HOST=host)
        with self.platform():
            self.assertFalse(RenewalRequest.objects.exists())
        shop.post("/account/", data, HTTP_HOST=host)
        with self.platform():
            self.assertEqual(RenewalRequest.objects.count(), 1)

    def test_empty_check_rechecks_stock_on_detail_and_bulk_post(self):
        host = "pistonlabs.ir"
        panel = self.panel()
        self.assertContains(panel.get("/panel/empty-shops/", HTTP_HOST=host), 'value="shop2"')
        with self.tenancy.using("shop2"):
            Part.objects.create(name="لنت جلو", buy_price=120000)
        self.assertNotContains(panel.get("/panel/empty-shops/", HTTP_HOST=host), 'value="shop2"')
        self.assertNotContains(panel.get("/panel/shops/shop2/", HTTP_HOST=host), "/shop2/delete/")
        panel.post("/panel/empty-shops/", {"slug": ["shop2"]}, HTTP_HOST=host)
        panel.post("/panel/shops/shop2/delete/", HTTP_HOST=host)
        self.assertTrue(self.tenancy.exists("shop2"))
        with self.tenancy.using("shop2"):
            self.assertEqual(Part.objects.get().buy_price, 120000)

    def test_cleanup_protects_accounts_money_staff_and_media(self):
        from .models import ShopAccount

        panel = self.panel()
        def protected():
            response = panel.get("/panel/shops/shop2/", HTTP_HOST="pistonlabs.ir")
            self.assertFalse(response.context["s"].get("error"))
            self.assertFalse(response.context["s"]["can_remove"])

        with self.platform():
            acc = ShopAccount.objects.create(slug="shop2", sms_credit=50)
        protected()
        with self.platform():
            ShopAccount.objects.filter(pk=acc.pk).update(sms_credit=0)
        with self.tenancy.using("shop2"):
            User.objects.create_user("worker")
        protected()
        with self.tenancy.using("shop2"):
            User.objects.filter(username="worker").delete()
            Sale.objects.create()
        protected()
        with self.tenancy.using("shop2"):
            Sale.objects.all().delete()
        (self.tenancy.media_root("shop2") / "sample.txt").write_text("sample")
        protected()

    def test_matching_names_without_a_phone_are_not_duplicates(self):
        from .models import ShopAccount

        self.signup()
        with self.platform():
            ShopAccount.objects.filter(slug="newshop").update(phone="")
            ShopAccount.objects.create(slug="shop2", owner_name="رضا نوری")
        page = self.panel().get("/panel/empty-shops/", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(len(page.context["rows"]), 2)
        self.assertEqual(page.context["dupes"], 0)

    def test_panel_removes_empty_duplicate_shops_only(self):
        from django.conf import settings

        from .models import Customer, ShopAccount

        self.signup()
        with self.platform():  # ثبت‌نام‌های قدیمیِ همان نفر، از وقتی محدودیت دو تا بود
            ShopAccount.objects.create(slug="shop2", shop_name="تکراری", phone="09121112233", source="signup")
            ShopAccount.objects.filter(slug="shop2").update(created_at=timezone.now() - datetime.timedelta(days=1))
        panel = self.panel()
        page = panel.get("/panel/empty-shops/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "newshop")
        rows = {r["slug"]: r for r in page.context["rows"]}
        self.assertTrue(rows["shop2"]["duplicate"])  # قدیمی‌تر
        self.assertNotRegex(page.content.decode(), r'<input[^>]*type="checkbox"[^>]* checked')
        self.assertContains(page, "شمارهٔ تکراری")
        self.assertFalse(rows["newshop"]["duplicate"])  # تازه‌ترین نگه داشته می‌شود
        # تعمیرگاهی که مشتری دارد حذف نمی‌شود
        with self.tenancy.using("newshop"):
            Customer.objects.create(phone="09125550000", first_name="سارا")
        panel.post("/panel/empty-shops/", {"slug": ["shop2", "newshop"]}, HTTP_HOST="pistonlabs.ir")
        self.assertFalse(self.tenancy.exists("shop2"))
        self.assertTrue(self.tenancy.exists("newshop"))
        trash = list((settings.TENANTS_DIR.parent / "deleted").glob("shop2-*/tenant/db.sqlite3"))
        self.assertEqual(len(trash), 1)  # پاک نشده، کنار گذاشته شده
        with self.platform():
            self.assertFalse(ShopAccount.objects.filter(slug="shop2").exists())
        self.assertEqual(Client().get("/", HTTP_HOST="shop2.pistonlabs.ir").status_code, 404)
        # آدرس دوباره آزاد است
        self.assertTrue(self.client.get("/register/check/", {"slug": "shop2"}, HTTP_HOST="pistonlabs.ir").json()["ok"])
        self.assertEqual(panel.post("/panel/shops/_main/delete/", HTTP_HOST="pistonlabs.ir").status_code, 302)
        self.assertEqual(Client().post("/panel/shops/newshop/delete/", HTTP_HOST="pistonlabs.ir").status_code, 302)
        self.assertTrue(self.tenancy.exists("newshop"))


class AndroidReleaseTests(PlatformBase):
    """پنل ← اپ: انتشار APK؛ pistonlabs.ir/app برای دانلود؛ منوی اپ نسخه تازه را از api/v1/app می‌فهمد."""

    def panel(self):
        c = Client()
        c.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        return c

    @staticmethod
    def manifest(code, version, package):
        """کوچک‌ترین AndroidManifest دودویی: فهرست رشته‌ها، شناسه ویژگی‌ها و برچسب manifest."""
        import struct

        words = ["versionCode", "versionName", "package", "manifest", version, package]
        offsets, blob = [], b""
        for w in words:
            offsets.append(len(blob))
            blob += struct.pack("<H", len(w)) + w.encode("utf-16-le") + b"\0\0"
        blob += b"\0" * (-len(blob) % 4)
        head = 28 + 4 * len(words)
        strings = struct.pack("<HHIIIIII", 1, 28, head + len(blob), len(words), 0, 0, head, 0)
        strings += struct.pack(f"<{len(words)}I", *offsets) + blob
        resources = struct.pack("<HHIII", 0x0180, 8, 16, 0x0101021B, 0x0101021C)
        attrs = b"".join(struct.pack("<iiiHBBI", -1, name, raw, 8, 0, kind, value) for name, raw, kind, value in
                         ((0, -1, 0x10, code), (1, 4, 3, 4), (2, 5, 3, 5)))
        tag = struct.pack("<HHIIiiiHHHHHH", 0x0102, 16, 36 + len(attrs), 1, -1, -1, 3, 20, 20, 3, 0, 0, 0) + attrs
        body = strings + resources + tag
        return struct.pack("<HHI", 3, 8, 8 + len(body)) + body

    def apk(self, name="piston.apk", ok=True, code=1, version="1.0.0", package="ir.pistonlabs.app", manifest=None):
        import io
        import zipfile

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("AndroidManifest.xml" if ok else "readme.txt", manifest or self.manifest(code, version, package))
            z.writestr("classes.dex", b"dex")
        return SimpleUploadedFile(name, buf.getvalue(), content_type="application/vnd.android.package-archive")

    def publish(self, c, **extra):
        return c.post("/panel/app/", {"notes": "نسخه اول", **extra}, HTTP_HOST="pistonlabs.ir")

    def test_nothing_published_yet(self):
        page = self.client.get("/app/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "به‌زودی")
        self.assertNotContains(page, 'href="/app/piston.apk"')
        self.assertEqual(self.client.get("/app/piston.apk", HTTP_HOST="pistonlabs.ir").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/app/", HTTP_HOST="pistonlabs.ir").json()["url"], "")
        # پنل بدون ورود باز نمی‌شود
        self.assertEqual(self.client.get("/panel/app/", HTTP_HOST="pistonlabs.ir").status_code, 302)

    def test_publish_download_update_and_remove(self):
        c = self.panel()
        bad = self.publish(c, apk=self.apk(ok=False))
        self.assertContains(bad, "APK اندروید نیست")
        self.assertContains(self.publish(c, apk=self.apk("x.zip")), "‎.apk‎")
        resp = self.publish(c, apk=self.apk())
        self.assertRedirects(resp, "/panel/app/?saved=1", fetch_redirect_response=False)

        info = self.client.get("/api/v1/app/", HTTP_HOST="pistonlabs.ir").json()
        self.assertEqual((info["version_code"], info["version_name"], info["url"]), (1, "1.0.0", "/app/piston.apk"))
        page = self.client.get("/app/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, 'href="/app/piston.apk"')
        self.assertContains(page, "نسخه اول")
        dl = self.client.get("/app/piston.apk", HTTP_HOST="pistonlabs.ir")
        self.assertEqual(dl["Content-Type"], "application/vnd.android.package-archive")
        self.assertIn('filename="piston-1.0.0.apk"', dl["Content-Disposition"])
        self.assertEqual(b"".join(dl.streaming_content)[:2], b"PK")

        # اپ با این‌ها می‌فهمد فایل سالم و کامل رسیده است
        import hashlib

        raw = self.apk().read()
        self.assertEqual((info["size"], info["sha256"]), (len(raw), hashlib.sha256(raw).hexdigest()))

        # شماره نسخه از خود فایل خوانده می‌شود؛ هر چه دستی فرستاده شود بی‌اثر است. فایل قبلی پاک می‌شود
        self.assertContains(self.publish(c, apk=self.apk()), "تازه‌تر نیست")
        self.assertContains(self.publish(c, apk=self.apk(code=9, package="com.other.app")), "اپ پیستون نیست")
        self.assertContains(self.publish(c, apk=self.apk(manifest=b"manifest")), "خوانده نشد")
        self.publish(c, version_code="99", version_name="9.9", apk=self.apk(code=2, version="1.1.0"))
        info = self.client.get("/api/v1/app/", HTTP_HOST="pistonlabs.ir").json()
        self.assertEqual((info["version_code"], info["version_name"]), (2, "1.1.0"))
        from . import sitecfg

        self.assertEqual([p.name for p in sitecfg.app_dir().glob("*.apk")], ["piston-2.apk"])
        # فقط توضیح را عوض کردن، بدون فایل
        self.publish(c, notes="رفع اشکال")
        self.assertEqual((sitecfg.app_release()["version_name"], sitecfg.app_release()["notes"]), ("1.1.0", "رفع اشکال"))
        # عدد اشتباهی که قبلاً دستی ثبت شده، با نسخه داخل فایل درست می‌شود (وگرنه اپ همیشه «نسخه تازه» می‌گفت)
        sitecfg.save_app_release({**sitecfg.app_release(), "version_code": 110})
        self.assertEqual(sitecfg.app_release()["version_code"], 2)

        c.post("/panel/app/", {"action": "remove"}, HTTP_HOST="pistonlabs.ir")
        self.assertEqual(self.client.get("/app/piston.apk", HTTP_HOST="pistonlabs.ir").status_code, 404)
        self.assertEqual(list(sitecfg.app_dir().glob("*.apk")), [])

    ANDROID = "Mozilla/5.0 (Linux; Android 14; SM-A546E) Chrome/130.0 Mobile Safari/537.36"

    def test_site_shows_the_app_everywhere_only_after_publishing(self):
        def page(path, agent=self.ANDROID, host="pistonlabs.ir", client=None):
            return (client or self.client).get(path, HTTP_HOST=host, HTTP_USER_AGENT=agent).content.decode()

        self.signup()
        shop = self.shop_client()
        with self.tenancy.using("newshop"):
            Visit.objects.create(motorcycle=Motorcycle.objects.create(
                customer=Customer.objects.create(phone="09125550000"), brand="Honda"), date=timezone.localdate())
        spots = [("/", "pistonlabs.ir", None, "app-chip"), ("/pricing/", "pistonlabs.ir", None, "nav-app"),
                 ("/login/", "pistonlabs.ir", None, "app-get-card"), ("/login/", "newshop.pistonlabs.ir", None, "app-get-card"),
                 ("/", "newshop.pistonlabs.ir", shop, "app-get-card")]
        for path, host, client, mark in spots:
            self.assertNotIn(f'class="{mark}"', page(path, host=host, client=client), (path, host))
        self.assertNotIn("اپ پیستون را هم می‌توانید", page("/"))
        self.publish(self.panel(), apk=self.apk(version="1.4.0"))
        for path, host, client, mark in spots:
            html = page(path, host=host, client=client)
            self.assertIn(f'class="{mark}"', html, (path, host))
            if mark == "app-get-card":
                # با کامپیوتر و آیفون فایل اندروید به کار نمی‌آید؛ داخل خود اپ هم نه
                for agent in ("Mozilla/5.0 (Windows NT 10.0) Chrome/130.0", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0)",
                              self.ANDROID + " PistonApp"):
                    self.assertNotIn(f'class="{mark}"', page(path, agent, host, client), agent)
        home = page("/")
        self.assertIn('class="app-chip" href="/app/?get=1"', home)
        self.assertIn("اپ پیستون را هم می‌توانید", home)
        self.assertIn('"softwareVersion": "1.4.0"', home.replace('":"', '": "'))
        # دانلود فقط روی گوشی اندروید خودش شروع می‌شود، و راه نصب همان‌جا دیده می‌شود
        started = page("/app/?get=1")
        self.assertTrue('content="1;url=/app/piston.apk"' in started and "دانلود شروع شد" in started)
        desktop = page("/app/?get=1", "Mozilla/5.0 (Windows NT 10.0) Chrome/130.0")
        self.assertNotIn("http-equiv=\"refresh\"", desktop)
        self.assertTrue('class="app-qr"' in desktop and "<svg" in desktop)
        self.assertIn("فقط برای اندروید است", page("/app/", "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0)"))

    def test_shop_menu_links_the_app_but_not_inside_it(self):
        self.signup()
        shop = self.shop_client()
        self.assertNotContains(shop.get("/more/", HTTP_HOST="newshop.pistonlabs.ir"), "اپ اندروید پیستون")
        self.publish(self.panel(), apk=self.apk())
        self.assertContains(shop.get("/more/", HTTP_HOST="newshop.pistonlabs.ir"), "/app/")
        inside = shop.get("/more/", HTTP_HOST="newshop.pistonlabs.ir", HTTP_USER_AGENT="Mozilla/5.0 PistonApp")
        self.assertNotContains(inside, "اپ اندروید پیستون")


class AndroidApiV11Tests(AndroidApiTests):
    """نسخه ۱.۱ اپ: ویرایش کارت، صف بدون اینترنت، خبر تأیید مشتری، گوشی‌ها، گزارش خرابی."""

    def intake(self, token, **extra):
        data = {"phone": "09125550000", "first_name": "علی", "bike_brand": "Honda", "bike_model": "CG 125",
                "complaint": "صدای زنجیر"}
        data.update(extra)
        return self.req("POST", "/api/v1/jobs/", data, token=token)

    def worker_token(self):
        with self.tenancy.using("newshop"):
            User.objects.create_user("shagerd", password="Shagerd-Pass-1405")
        return self.login("shagerd", "Shagerd-Pass-1405")

    def logs(self, needle):
        from .models import ActivityLog

        with self.tenancy.using("newshop"):
            return list(ActivityLog.objects.filter(text__contains=needle).values_list("text", flat=True))

    def test_edit_job_keeps_other_fields_and_logs(self):
        token = self.login()
        job = self.intake(token, estimate="500000", urgent=True).json()["job"]
        r = self.req("POST", f"/api/v1/jobs/{job['id']}/edit/", {"notes": "زنجیر عوض شود", "discount": "۵۰٬۰۰۰"},
                     token=token)
        self.assertEqual(r.status_code, 200, r.content[:300])
        j = r.json()["job"]
        self.assertEqual((j["notes"], j["discount"], j["estimate"], j["urgent"], j["complaint"]),
                         ("زنجیر عوض شود", 50000, 500000, True, "صدای زنجیر"))
        self.assertTrue(self.logs("تخفیف کار"))
        bad = self.req("POST", f"/api/v1/jobs/{job['id']}/edit/", {"promised_date": "1405/13/40"}, token=token)
        self.assertEqual(bad.status_code, 400)
        # کارت تحویل‌شده برای شاگرد قفل است (مثل وب)
        self.req("POST", f"/api/v1/jobs/{job['id']}/status/", {"status": "delivered"}, token=token)
        w = self.worker_token()
        locked = self.req("POST", f"/api/v1/jobs/{job['id']}/edit/", {"notes": "x"}, token=w)
        self.assertEqual((locked.status_code, locked.json()["error"]), (403, "locked"))

    def test_offline_intake_is_marked_and_never_takes_money(self):
        token = self.login()
        r = self.intake(token, offline_at="2026-12-20T10:15:00+03:30", submission_id="0b1c6a6e-2f0c-4c39-9a70-1e1f00000001")
        self.assertEqual(r.status_code, 201, r.content[:300])
        self.assertTrue(any("بدون اینترنت" in t for t in self.logs("پذیرش موتور")))
        # همان پذیرش دوباره (اینترنت وسط کار قطع شده بود) کار تکراری نمی‌سازد
        again = self.intake(token, offline_at="2026-12-20T10:15:00+03:30", submission_id="0b1c6a6e-2f0c-4c39-9a70-1e1f00000001")
        self.assertEqual((again.status_code, again.json()["created"]), (200, False))
        # همان مشتری و همان موتور، بدون اینترنت دوباره آمد: موتور تکراری ساخته نمی‌شود
        second = self.intake(token, offline_at="2026-12-21T09:00:00+03:30").json()["job"]
        first = again.json()["job"]
        self.assertEqual(second["bike"]["id"], first["bike"]["id"])
        money = self.intake(token, offline_at="2026-12-20T10:20:00+03:30", deposit="100000")
        self.assertEqual((money.status_code, money.json()["error"]), (400, "offline_money"))
        quick = self.req("POST", "/api/v1/quick/", {"phone": "09125550000", "services": [], "offline_at": "x"}, token=token)
        self.assertEqual((quick.status_code, quick.json()["error"]), (400, "offline_money"))

    def test_events_report_customer_approvals(self):
        token = self.login()
        job = self.intake(token).json()["job"]
        start = self.req("GET", "/api/v1/events/", token=token).json()
        self.assertEqual(start["approvals"], [])
        with self.tenancy.using("newshop"):
            from .models import Visit

            Visit.objects.filter(pk=job["id"]).update(approved_at=timezone.now(), approved_total=0)
        ev = self.req("GET", "/api/v1/events/", {"since": start["now"]}, token=token).json()
        self.assertEqual([a["id"] for a in ev["approvals"]], [job["id"]])
        later = self.req("GET", "/api/v1/events/", {"since": ev["now"]}, token=token).json()
        self.assertEqual(later["approvals"], [])

    def test_devices_owner_sees_all_and_can_sign_a_phone_out(self):
        owner = self.login()
        worker = self.worker_token()
        mine = self.req("GET", "/api/v1/devices/", token=worker).json()["devices"]
        self.assertEqual(len(mine), 1)
        self.assertTrue(mine[0]["current"])
        everyone = self.req("GET", "/api/v1/devices/", token=owner).json()["devices"]
        self.assertEqual(len(everyone), 2)
        other = next(d for d in everyone if not d["current"])
        # شاگرد گوشی مدیر را نمی‌بیند و نمی‌تواند بیرون کند
        owner_id = next(d for d in everyone if d["current"])["id"]
        self.assertEqual(self.req("DELETE", f"/api/v1/devices/{owner_id}/", {}, token=worker).status_code, 404)
        self.assertEqual(self.req("DELETE", f"/api/v1/devices/{other['id']}/", {}, token=owner).status_code, 200)
        self.assertEqual(self.req("GET", "/api/v1/me/", token=worker).status_code, 401)
        self.assertTrue(self.logs("خروج گوشی از اپ"))

    def test_web_settings_lists_and_revokes_phones(self):
        token = self.login()
        web = self.shop_client()
        page = web.get("/settings/users/", HTTP_HOST=self.HOST)
        self.assertContains(page, "گوشی‌های واردشده به اپ")
        self.assertContains(page, "Test")
        with self.tenancy.using("newshop"):
            from .models import ApiToken

            pk = ApiToken.objects.get().pk
        web.post(f"/settings/devices/{pk}/revoke/", HTTP_HOST=self.HOST)
        self.assertEqual(self.req("GET", "/api/v1/me/", token=token).status_code, 401)

    def test_crash_reports_reach_the_panel(self):
        trace = "java.lang.IllegalStateException: boom\n\tat ir.pistonlabs.app.ui.Foo.bar(Foo.kt:12)"
        for _ in range(2):
            r = self.req("POST", "/api/v1/crash/", {"version": "1.1.0", "android": "14", "device": "Samsung A15",
                                                    "trace": trace}, host="pistonlabs.ir")
            self.assertEqual(r.status_code, 200)
        self.assertEqual(self.req("POST", "/api/v1/crash/", {"trace": ""}, host="pistonlabs.ir").status_code, 400)
        panel = Client()
        panel.post("/panel/login/", {"username": "boss", "password": "panel-pass-1"}, HTTP_HOST="pistonlabs.ir")
        page = panel.get("/panel/app/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(page, "IllegalStateException: boom")
        self.assertContains(page, "۲ بار")
        panel.post("/panel/app/", {"action": "clear_crashes"}, HTTP_HOST="pistonlabs.ir")
        self.assertContains(panel.get("/panel/app/", HTTP_HOST="pistonlabs.ir"), "خرابی گزارش نشده")


class SignupVerifyTests(PlatformBase):
    """ثبت‌نام: قرارداد اجباری، و تعمیرگاه فقط بعد از کد پیامکی درست ساخته می‌شود."""

    def setUp(self):
        super().setUp()
        from . import sitecfg

        sitecfg.save_billing({**sitecfg.billing(), "verify_phone": True})
        sitecfg.save_sms({"enabled": True, "username": "piston", "password": "secret-pass", "sender": "",
                          "bodies": {"otp": "777"}})
        self.sent = []

    def gate(self, fail=False):
        import json

        def reply(req, timeout=None):
            self.sent.append(json.loads(req.data))
            return fara_reply("35", status=0, text="Blacklist") if fail else fara_reply("4512345678901234")

        return mock.patch("urllib.request.urlopen", side_effect=reply)

    def verify(self, code="12345", action="verify"):
        with self.gate():
            return self.client.post("/register/", {"step": "verify", "code": code, "action": action},
                                    HTTP_HOST="pistonlabs.ir", REMOTE_ADDR="1.2.3.4")

    def start(self, **extra):
        with self.gate(), mock.patch("crm.otp.secrets.randbelow", return_value=12345):
            return self.signup(**extra)

    def shop_made(self):
        from .models import ShopAccount

        with self.platform():
            return ShopAccount.objects.filter(slug="newshop").first()

    def test_shop_is_created_only_after_the_right_code(self):
        page = self.start()
        self.assertContains(page, "کد ۵ رقمی")
        self.assertEqual((self.sent[-1]["to"], self.sent[-1]["bodyId"], self.sent[-1]["text"]), ("09121112233", 777, "12345"))
        self.assertIsNone(self.shop_made())
        self.assertFalse(self.tenancy.exists("newshop"))
        self.assertContains(self.verify("54321"), "کد درست نیست")
        self.assertIsNone(self.shop_made())
        done = self.verify("۱۲۳۴۵")
        self.assertRedirects(done, "/register/done/", fetch_redirect_response=False)
        acc = self.shop_made()
        self.assertIsNotNone(acc.phone_verified_at)
        self.assertEqual(acc.terms_version, "1")
        self.assertIsNotNone(acc.terms_accepted_at)
        # رمزی که در فرم نوشته شد، همان رمز ورود است (فقط hash آن نگه داشته شده بود)
        self.shop_client()

    def test_password_is_kept_only_as_hash_until_verified(self):
        from django.core.cache import cache

        self.start()
        with self.platform():
            pid = self.client.session["signup_pid"]
        pending = cache.get(f"signup-pending:{pid}")
        self.assertNotIn("password", pending["data"])
        self.assertNotIn("Kavir-Motor-1405", str(pending))
        self.assertTrue(pending["data"]["password_hash"].startswith(("pbkdf2", "argon2", "bcrypt", "scrypt")))

    def test_resend_waits_and_edit_goes_back_to_the_form(self):
        self.start()
        self.assertContains(self.verify(action="resend"), "یک دقیقه صبر")
        back = self.verify(action="edit")
        self.assertContains(back, 'value="09121112233"')
        self.assertNotContains(back, "Kavir-Motor-1405")
        self.assertNotContains(back, "کد ۵ رقمی")
        # بعد از «اصلاح»، کد قبلی دیگر کار نمی‌کند
        self.assertContains(self.verify(), "مهلت تأیید تمام شد")

    def test_wrong_code_is_limited(self):
        self.start()
        for _ in range(5):
            self.verify("00000")
        self.assertContains(self.verify(), "چند بار کد اشتباه")
        self.assertIsNone(self.shop_made())

    def test_contract_must_be_ticked(self):
        page = self.start(accept="")
        self.assertContains(page, "قرارداد استفاده را بخوانید")
        self.assertEqual(self.sent, [])
        self.assertContains(self.client.get("/register/", HTTP_HOST="pistonlabs.ir"), 'href="/agreement/"')
        agreement = self.client.get("/agreement/", HTTP_HOST="pistonlabs.ir")
        self.assertContains(agreement, "قرارداد استفاده از پیستون")
        self.assertContains(agreement, "نسخه ۱")

    def test_no_sms_panel_means_no_signup(self):
        from . import sitecfg

        sitecfg.save_sms({"enabled": False, "username": "", "password": "", "sender": "", "bodies": {}})
        page = self.start()
        self.assertContains(page, "ارسال کد تأیید الان ممکن نیست")
        self.assertContains(self.verify(), "کد منقضی شده")
        self.assertIsNone(self.shop_made())

    def test_panel_switch_turns_verification_off(self):
        from . import sitecfg

        sitecfg.save_billing({**sitecfg.billing(), "verify_phone": False})
        self.assertRedirects(self.start(), "/register/done/", fetch_redirect_response=False)
        self.assertIsNone(self.shop_made().phone_verified_at)


class FormalSmsAndInvoiceTests(Base):
    """پیامک رسمی با «آقای/خانم + نام کامل»، متن پیامک ثابت، و فاکتور رسمی."""

    def test_sms_uses_title_and_full_name(self):
        from . import services

        visit = self.job(status=Visit.STATUS_READY)
        self.customer.title = Customer.TITLE_MR
        self.customer.save()
        text = services.job_message(visit, "ready", "https://x/j/abc/")
        self.assertIn("سلام آقای علی رضایی", text)
        self.assertNotIn("سلام علی\n", text)
        self.customer.title = Customer.TITLE_MS
        self.customer.first_name, self.customer.last_name = "مریم", "احمدی"
        self.customer.save()
        self.assertIn("سلام خانم مریم احمدی", services.debt_message(self.customer, 350000))
        # بی‌نام: «مشتری گرامی»
        self.assertEqual(Customer(phone="09120000001").formal_name, "مشتری گرامی")

    def test_intake_saves_title(self):
        data = {"phone": "09125550001", "title": "خانم", "first_name": "سارا", "last_name": "کریمی",
                "motorcycle": "new", "bike_brand": "Honda", "bike_model": "Click 125", "date": self.jtoday,
                "sms_consent": "on", "complaint": "سرویس"}
        self.client.post(reverse("crm:job_new"), data)
        self.assertEqual(Customer.objects.get(phone="09125550001").formal_name, "خانم سارا کریمی")
        page = self.client.get(reverse("crm:job_new"))
        self.assertContains(page, 'name="title"')
        self.assertEqual(page.context["form"]["title"].value(), "آقا")  # پیش‌فرض «آقا»؛ با یک لمس «خانم»

    def test_sms_texts_are_fixed(self):
        page = self.client.get(reverse("crm:settings_sms"))
        self.assertContains(page, "متن تأییدشده")
        self.assertContains(page, "سلام آقای علی جعفری")
        self.assertNotContains(page, "<textarea")
        shop = ShopSettings.load()
        self.client.post(reverse("crm:settings_sms"), {"lead_days": "5", "return_window_days": "30",
                                                       "auto_status_sms": "on", "estimate_template": "hack {name}"})
        shop.refresh_from_db()
        self.assertEqual(shop.lead_days, 5)
        self.assertNotEqual(shop.estimate_template, "hack {name}")

    def test_receipt_offers_official_invoice(self):
        visit = self.job()
        receipt = self.client.get(reverse("crm:job_receipt", args=[visit.pk]))
        self.assertContains(receipt, reverse("crm:job_invoice", args=[visit.pk]))
        self.assertContains(receipt, "فاکتور رسمی")

    def test_official_invoice_with_buyer_seller_and_vat(self):
        visit = self.job()
        url = reverse("crm:job_invoice", args=[visit.pk])
        page = self.client.get(url)
        self.assertContains(page, "صورتحساب فروش کالا و خدمات")
        self.assertContains(page, 'value="10"')  # درصد مالیات بدون اعشار اضافه
        self.assertContains(page, "دویست هزار تومان")
        resp = self.client.post(url, {"buyer": "شرکت پیک سریع", "national_code": "۱۲۳۴۵۶۷۸۹۰", "economic_code": "411",
                                      "address": "تهران", "postal_code": "1234567890", "vat": "on", "vat_percent": "10",
                                      "s_legal_name": "تعمیرگاه جاوید", "s_economic_code": "999", "s_national_id": "",
                                      "s_registration_no": "", "s_postal_code": "", "s_address": "خیابان اصلی"})
        self.assertRedirects(resp, url)
        self.customer.refresh_from_db()
        self.assertEqual(self.customer.national_code, "1234567890")
        page = self.client.get(url)
        self.assertContains(page, "شرکت پیک سریع")
        self.assertContains(page, "(۱۰٪)")
        self.assertContains(page, "۲۲۰٬۰۰۰")  # ۲۰۰ هزار + ۱۰٪
        self.assertContains(page, "دویست و بیست هزار تومان")
        self.assertEqual(ShopSettings.load().economic_code, "999")
        # مالیات حساب خود کار را عوض نمی‌کند
        visit.refresh_from_db()
        self.assertEqual(visit.grand_total, 200000)


class RolesBase(Base):
    def setUp(self):
        super().setUp()
        from .permissions import set_role

        self.ali = Technician.objects.create(name="علی تعمیرکار", commission_percent=30)
        self.reza = Technician.objects.create(name="رضا")
        self.worker_user = User.objects.create_user("ali", password="pass-12345", first_name="علی")
        set_role(self.worker_user, "worker", self.ali)
        self.reception_user = User.objects.create_user("monshi", password="pass-12345")
        set_role(self.reception_user, "reception")
        self.mine = self.job(tech=self.ali)
        self.other = self.job(tech=self.reza)

    def as_user(self, user):
        c = Client()
        c.force_login(user)
        return c


class RolesTests(RolesBase):
    """نقش‌ها: مدیر، پذیرش، تعمیرکار. تعمیرکار فقط کارهای خودش را بدون مبلغ می‌بیند و «سهم من» را دارد."""

    def test_worker_sees_only_own_jobs_without_money(self):
        c = self.as_user(self.worker_user)
        board = c.get(reverse("crm:jobs_board"))
        self.assertContains(board, f'/jobs/{self.mine.pk}/')
        self.assertNotContains(board, f'/jobs/{self.other.pk}/')
        page = c.get(reverse("crm:job_detail", args=[self.mine.pk]))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "۲۰۰٬۰۰۰")
        self.assertNotContains(page, 'id="payments"')
        self.assertNotContains(page, self.customer.phone)
        self.assertNotContains(page, "/receipt/")
        # کار دیگران: نه صفحه، نه تغییر وضعیت، نه رسید
        self.assertRedirects(c.get(reverse("crm:job_detail", args=[self.other.pk])), reverse("crm:jobs_board"))
        c.post(reverse("crm:job_status", args=[self.other.pk]), {"status": Visit.STATUS_IN_PROGRESS})
        self.other.refresh_from_db()
        self.assertEqual(self.other.status, Visit.STATUS_RECEIVED)
        self.assertNotEqual(c.get(reverse("crm:job_receipt", args=[self.mine.pk])).status_code, 200)
        # کار خودش را جلو می‌برد
        c.post(reverse("crm:job_status", args=[self.mine.pk]), {"status": Visit.STATUS_IN_PROGRESS})
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.status, Visit.STATUS_IN_PROGRESS)

    def test_worker_cannot_see_customers_stats_or_set_prices(self):
        c = self.as_user(self.worker_user)
        for name in ("customer_list", "job_new", "visit_new", "due_list", "appointments"):
            self.assertRedirects(c.get(reverse(f"crm:{name}")), reverse("crm:dashboard"), msg_prefix=name)
        self.assertRedirects(c.get(reverse("crm:customer_detail", args=[self.customer.pk])), reverse("crm:dashboard"))
        dash = c.get(reverse("crm:dashboard"))
        self.assertNotContains(dash, "مشتری‌ها")
        self.assertContains(dash, "سهم من")
        # قیمت دلخواه قبول نمی‌شود؛ همان تعرفه
        c.post(reverse("crm:job_line_add", args=[self.mine.pk]),
               {"kind": "labor", "service_type": self.oil.pk, "qty": "1", "unit_price": "999999"})
        self.assertFalse(JobLine.objects.filter(visit=self.mine, unit_price=999999).exists())
        # تخفیف را نمی‌تواند بدهد
        c.post(reverse("crm:job_update", args=[self.mine.pk]), {"discount": "50000", "complaint": "x"})
        self.mine.refresh_from_db()
        self.assertEqual(self.mine.discount, 0)
        # پرداخت هم نه
        c.post(reverse("crm:job_payment_add", args=[self.mine.pk]), {"amount": "1000", "method": "cash", "date": self.jtoday})
        self.assertFalse(Payment.objects.filter(visit=self.mine).exists())

    def test_my_share_shows_own_commission_only(self):
        self.mine.status = Visit.STATUS_DELIVERED
        self.mine.delivered_at = timezone.now()
        self.mine.save()
        self.other.status = Visit.STATUS_DELIVERED
        self.other.delivered_at = timezone.now()
        self.other.save()
        c = self.as_user(self.worker_user)
        page = c.get(reverse("crm:my_share"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "۶۰٬۰۰۰")  # ۳۰٪ از اجرت ۲۰۰ هزار
        self.assertContains(page, f"#{self.mine.no}".translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")))
        self.assertNotContains(page, f'/jobs/{self.other.pk}/')
        # مدیر به صفحه تعمیرکاران می‌رود
        self.assertRedirects(self.client.get(reverse("crm:my_share")), reverse("crm:technicians"),
                             fetch_redirect_response=False)

    def test_reception_keeps_daily_work_but_not_owner_money(self):
        c = self.as_user(self.reception_user)
        self.assertEqual(c.get(reverse("crm:customer_list")).status_code, 200)
        self.assertEqual(c.get(reverse("crm:job_new")).status_code, 200)
        page = c.get(reverse("crm:job_detail", args=[self.other.pk]))
        self.assertContains(page, 'id="payments"')
        self.assertRedirects(c.get(reverse("crm:money")), reverse("crm:dashboard"))
        # کاربر قدیمی بدون نقش = پذیرش (همان دسترسی قبلی)
        old = User.objects.create_user("old", password="pass-12345")
        self.assertEqual(self.as_user(old).get(reverse("crm:customer_list")).status_code, 200)

    def test_owner_sets_roles_and_access_table(self):
        url = reverse("crm:settings_users")
        page = self.client.get(url)
        self.assertContains(page, "هر نقش چه چیزهایی را ببیند؟")
        # جدول: پذیرش بدون مبلغ، تعمیرکار با مشتری‌ها
        post = {"form": "access", "reception__intake": "on", "reception__customers": "on", "reception__all_jobs": "on",
                "worker__customers": "on", "worker__parts": "on"}
        self.client.post(url, post)
        c = self.as_user(self.reception_user)
        page = c.get(reverse("crm:job_detail", args=[self.other.pk]))
        self.assertNotContains(page, 'id="payments"')
        self.assertEqual(self.as_user(self.worker_user).get(reverse("crm:customer_list")).status_code, 200)
        # ساخت کاربر تعمیرکار بدون انتخاب: تعمیرکار تازه با همان نام ساخته و وصل می‌شود
        self.client.post(url, {"first_name": "حسن", "username": "hasan", "password": "Hasan-Pass-1405",
                               "role": "worker", "technician": ""})
        from .permissions import my_technician, role_of

        hasan = User.objects.get(username="hasan")
        self.assertEqual(role_of(hasan), "worker")
        self.assertEqual(my_technician(hasan).name, "حسن")
        # عوض کردن نقش از فهرست
        self.client.post(reverse("crm:settings_user_action", args=[hasan.pk]), {"action": "role", "role": "reception"})
        hasan = User.objects.get(username="hasan")
        self.assertEqual(role_of(hasan), "reception")
        self.client.post(reverse("crm:settings_user_action", args=[hasan.pk]), {"action": "role", "role": "owner"})
        self.assertTrue(User.objects.get(username="hasan").is_staff)
        # شاگرد به این صفحه راه ندارد
        self.assertRedirects(self.as_user(self.worker_user).get(url), reverse("crm:dashboard"))


    def test_worker_cannot_open_other_jobs_photos(self):
        from django.core.files.base import ContentFile

        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        with override_settings(MEDIA_ROOT=media):
            photo = JobPhoto(visit=self.other, stage=JobPhoto.STAGE_BEFORE)
            photo.image.save("p.png", ContentFile(PNG), save=True)
            mine = JobPhoto(visit=self.mine, stage=JobPhoto.STAGE_BEFORE)
            mine.image.save("p.png", ContentFile(PNG), save=True)
            c = self.as_user(self.worker_user)
            self.assertEqual(c.get(reverse("crm:private_image", args=[photo.image.name])).status_code, 404)
            self.assertEqual(c.get(reverse("crm:private_image", args=[mine.image.name])).status_code, 200)

    def test_worker_part_page_hides_jobs_sales_and_price_form(self):
        """گردش قطعه شماره کارها و فروش‌های تعمیرگاه را لو می‌دهد؛ فرم قطعه قیمت فروش را."""
        line = JobLine.objects.create(visit=self.other, kind="part", part=self.part, description="روغن", unit_price=400000)
        StockMove.objects.get_or_create(part=self.part, line=line, defaults={"kind": "job", "qty": -1, "note": "کار دیگران"})
        c = self.as_user(self.worker_user)
        url = reverse("crm:part_detail", args=[self.part.pk])
        page = c.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "گردش قطعه")
        self.assertNotContains(page, f"/jobs/{self.other.pk}/")
        self.assertNotContains(page, reverse("crm:part_edit", args=[self.part.pk]))
        self.assertNotContains(page, reverse("crm:sale_new"))
        self.assertRedirects(c.get(reverse("crm:part_edit", args=[self.part.pk])), reverse("crm:dashboard"))
        c.post(reverse("crm:part_edit", args=[self.part.pk]), {"name": "x", "sell_price": "1"})
        self.part.refresh_from_db()
        self.assertEqual(self.part.sell_price, 400000)
        self.assertContains(self.client.get(url), "گردش قطعه")

    def test_header_buttons_follow_access(self):
        """دکمه‌های بالای صفحه روی کامپیوتر هم فقط برای کسی که آن بخش را دارد."""
        dash = self.as_user(self.worker_user).get(reverse("crm:dashboard"))
        for name in ("job_new", "visit_new", "sale_new", "due_list", "customer_list"):
            self.assertNotContains(dash, f'href="{reverse("crm:" + name)}"')
        self.assertContains(self.as_user(self.reception_user).get(reverse("crm:dashboard")), f'href="{reverse("crm:job_new")}"')


class PolishTests(Base):
    """لحن رسمی یادآوری‌های قبلی، عنوان گروهی مشتری‌ها، و صفحه‌های موبایل."""

    def reminder(self):
        from .models import Reminder, VisitItem

        visit = self.job(status=Visit.STATUS_DELIVERED)
        item = VisitItem.objects.filter(visit=visit).first() or VisitItem.objects.create(visit=visit, service_type=self.oil)
        VisitItem.objects.filter(pk=item.pk).update(next_due_date=self.today)
        services.prepare_reminders()
        return Reminder.objects.get(visit_item=item)

    def test_pending_reminder_text_is_refreshed(self):
        from .models import Reminder

        r = self.reminder()
        Reminder.objects.filter(pk=r.pk).update(message="سلام علی\nمتن قدیمی", status=Reminder.STATUS_PENDING)
        self.customer.title = Customer.TITLE_MR
        self.customer.save()
        self.client.get(reverse("crm:due_list"))
        r.refresh_from_db()
        self.assertTrue(r.message.startswith("سلام آقای علی رضایی"), r.message)
        # یادآوری فرستاده‌شده سند است؛ متنش دیگر عوض نمی‌شود
        Reminder.objects.filter(pk=r.pk).update(message="متن فرستاده‌شده", status=Reminder.STATUS_SENT)
        services.prepare_reminders()
        r.refresh_from_db()
        self.assertEqual(r.message, "متن فرستاده‌شده")

    def test_bulk_titles_for_old_customers(self):
        maryam = Customer.objects.create(phone="09120000002", first_name="مریم", last_name="احمدی")
        done = Customer.objects.create(phone="09120000003", first_name="رضا", title=Customer.TITLE_MR)
        Customer.objects.create(phone="09120000004")  # بی‌نام: لازم نیست
        self.assertContains(self.client.get(reverse("crm:customer_list")), reverse("crm:customer_titles"))
        page = self.client.get(reverse("crm:customer_titles"))
        self.assertEqual(page.context["left"], 2)
        self.client.post(reverse("crm:customer_titles"), {
            f"t_{self.customer.pk}": "آقا", f"t_{maryam.pk}": "خانم", f"t_{done.pk}": "خانم", "t_x": "آقا", "t_" + "9" * 40: "آقا", "t_1٢": "<b>"})
        self.customer.refresh_from_db(); maryam.refresh_from_db(); done.refresh_from_db()
        self.assertEqual((self.customer.formal_name, maryam.formal_name), ("آقای علی رضایی", "خانم مریم احمدی"))
        self.assertEqual(done.title, Customer.TITLE_MR)  # عنوان ثبت‌شده با این فرم عوض نمی‌شود
        self.assertNotContains(self.client.get(reverse("crm:customer_list")), reverse("crm:customer_titles"))

    def test_search_shows_job_number_not_database_id(self):
        visit = self.job()
        Visit.objects.filter(pk=visit.pk).update(number=7421)
        Customer.objects.create(phone="09127421000", first_name="حسن")  # دو نتیجه، تا مستقیم به کار نرود
        page = self.client.get(reverse("crm:search"), {"q": "7421"})
        self.assertContains(page, "کار #۷۴۲۱")

    def test_icon_buttons_and_table_inputs_have_names(self):
        visit = self.job()
        Payment.objects.create(visit=visit, amount=1000, method="cash", date=self.today)
        page = self.client.get(reverse("crm:job_detail", args=[visit.pk])).content.decode()
        for button in re.findall(r"<button(?:[^>\"]|\"[^\"]*\")*>\s*<svg(?:(?!</svg>).)*</svg>\s*</button>", page, re.S):
            self.assertRegex(button.split(">")[0], "aria-label|title")
        self.assertContains(self.client.get(reverse("crm:settings_services")), 'aria-label="خدمت"')

    def test_app_reco_details_link_opens_followups(self):
        reco = Recommendation.objects.create(motorcycle=self.bike, visit=self.job(), description="لنت", follow_up=self.today)
        self.assertRedirects(self.client.get(reverse("crm:reco_update", args=[reco.pk])), reverse("crm:due_list") + "#recos")
        reco.refresh_from_db()
        self.assertEqual(reco.status, Recommendation.STATUS_OPEN)

    def test_public_card_number_is_grouped_and_copyable(self):
        shop = ShopSettings.load()
        shop.card_number = "6037991234567890"
        shop.save()
        page = self.client.get(reverse("crm:public_job", args=[self.job().token]))
        self.assertContains(page, "۶۰۳۷ ۹۹۱۲ ۳۴۵۶ ۷۸۹۰")
        self.assertContains(page, 'data-no="6037991234567890"')


class RolesApiTests(PlatformBase):
    """همان دسترسی نقش‌ها در API اپ."""

    HOST = AndroidApiTests.HOST
    req = AndroidApiTests.req
    login = AndroidApiTests.login
    intake = AndroidApiV11Tests.intake

    def setUp(self):
        super().setUp()
        self.signup()

    def worker_with_job(self):
        owner = self.login()
        a = self.intake(owner).json()["job"]
        b = self.intake(owner, phone="09125550001").json()["job"]
        with self.tenancy.using("newshop"):
            from .permissions import set_role

            tech = Technician.objects.create(name="علی")
            Visit.objects.filter(pk=a["id"]).update(technician=tech)
            u = User.objects.create_user("ali", password="Ali-Pass-1405x", first_name="علی")
            set_role(u, "worker", tech)
        return self.login("ali", "Ali-Pass-1405x"), a, b

    def test_worker_api_limits(self):
        token, mine, other = self.worker_with_job()
        me = self.req("GET", "/api/v1/me/", token=token).json()
        self.assertEqual(me["user"]["role"], "worker")
        self.assertFalse(me["user"]["perms"]["prices"])
        self.assertEqual(me["user"]["technician"]["name"], "علی")
        jobs = self.req("GET", "/api/v1/jobs/", token=token).json()
        self.assertEqual([j["id"] for j in jobs["results"]], [mine["id"]])
        self.assertIsNone(jobs["results"][0]["total"])
        self.assertEqual(jobs["results"][0]["customer"]["phone"], "")
        self.assertEqual(self.req("GET", f"/api/v1/jobs/{other['id']}/", token=token).status_code, 403)
        full = self.req("GET", f"/api/v1/jobs/{mine['id']}/", token=token).json()
        self.assertIsNone(full["grand_total"])
        self.assertFalse(full["can"]["prices"])
        self.assertFalse(full["can"]["pay"])
        self.assertEqual(self.req("GET", "/api/v1/customers/", token=token).status_code, 403)
        self.assertEqual(self.req("POST", "/api/v1/jobs/", {"phone": "09125550009"}, token=token).status_code, 403)
        self.assertEqual(self.req("POST", f"/api/v1/jobs/{mine['id']}/payments/", {"amount": 1000}, token=token)
                         .status_code, 403)
        dash = self.req("GET", "/api/v1/dashboard/", token=token).json()
        self.assertIsNone(dash["stats"])
        self.assertEqual(len(dash["open_jobs"]), 1)
        self.assertEqual(sum(s["count"] for s in dash["statuses"]), 1)
        # مدیر همه‌چیز
        owner = self.login()
        self.assertTrue(self.req("GET", "/api/v1/me/", token=owner).json()["user"]["perms"]["prices"])


# ---------------------------------------------------------------------------
# بسته‌های ۱ تا ۳: نوبت آنلاین، اسکن، پکیج، مثل دفعه قبل، پلاک، صدا، جامانده، گرانی، خلاصه شب

WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 400
M4A = b"\x00\x00\x00\x20ftypM4A " + b"\x00" * 400


class BookingTests(Base):
    """نوبت آنلاین: صفحه عمومی بدون ورود."""

    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        shop = ShopSettings.load()
        shop.name, shop.phone, shop.booking_on = "رضا موتور", "02112345678", True
        shop.booking_days = list(range(7))
        shop.booking_capacity = 1
        shop.save()
        self.shop, self.public = shop, Client()
        self.day = self.today + datetime.timedelta(days=2)

    def ask(self, time="10:00", client=None, **over):
        data = {"slot": f"{self.day.isoformat()}T{time}", "title": "آقا", "name": "حسین کریمی", "phone": "۰۹۱۲۰۰۰۰۰۰۷",
                "bike": "هوندا", "service": "تعویض روغن", "website": "", **over}
        return (client or self.public).post(reverse("crm:book"), data)

    def test_request_then_one_tap_approval_with_formal_sms(self):
        page = self.public.get(reverse("crm:book"))
        self.assertContains(page, f"{self.day.isoformat()}T10:00")
        self.assertNotContains(page, self.customer.phone)
        resp = self.ask()
        appt = Appointment.objects.get()
        self.assertEqual((appt.status, appt.phone, appt.time), ("pending", "09120000007", datetime.time(10, 0)))
        self.assertRedirects(resp, reverse("crm:book_status", args=[appt.token]))
        self.assertContains(self.public.get(resp.url), "منتظر تأیید")
        # تعمیرگاه می‌بیند و با یک ضربه تأیید می‌کند؛ پیامک همان الگوی تأییدشده «نوبت» با نام رسمی است
        self.assertContains(self.client.get(reverse("crm:dashboard")), "درخواست نوبت آنلاین")
        with mock.patch("crm.sms.can_send", return_value=True), mock.patch("crm.sms.send", return_value=(True, "")) as send:
            self.client.post(reverse("crm:appointment_status", args=[appt.pk]), {"status": "booked"})
        phone, text, kind, args = send.call_args.args
        self.assertEqual((phone, kind, args[0]), ("09120000007", "appointment", "آقای حسین کریمی"))
        self.assertIn("آقای حسین کریمی", text)
        appt.refresh_from_db()
        self.assertEqual(appt.status, "booked")
        self.assertContains(self.public.get(resp.url), "نوبت شما تأیید شد")

    def test_double_approval_sends_one_sms(self):
        self.ask()
        appt = Appointment.objects.get()
        with mock.patch("crm.sms.can_send", return_value=True), mock.patch("crm.sms.send", return_value=(True, "")) as send:
            for _ in range(2):
                self.client.post(reverse("crm:appointment_status", args=[appt.pk]), {"status": "booked"})
        self.assertEqual(send.call_count, 1)

    def test_no_sms_without_shop_approval_or_consent(self):
        with mock.patch("crm.sms.can_send", return_value=True), mock.patch("crm.sms.send", return_value=(True, "")) as send:
            self.ask(phone=self.customer.phone)
            send.assert_not_called()
            Customer.objects.update(sms_consent=False)
            appt = Appointment.objects.get()
            self.client.post(reverse("crm:appointment_status", args=[appt.pk]), {"status": "booked"})
            send.assert_not_called()
            appt.refresh_from_db()
            self.assertEqual(appt.formal_name, "آقای علی رضایی")  # نام پرونده مشتری، عنوان از فرم نوبت

    def test_full_slot_past_day_closed_day_and_bad_input_are_refused(self):
        self.ask()
        self.assertContains(self.ask(phone="09120000008"), "پر شد")
        self.assertEqual(self.ask("10:17").status_code, 200)       # ساعتی که در جدول نیست
        self.ask("11:00", slot=f"{(self.today - datetime.timedelta(days=1)).isoformat()}T11:00")
        self.ask("11:00", slot="2026-13-90Txx")
        self.ask("11:00", phone="123")
        for bad in ("<b>x</b>", "برنده شدید www.x.ir", "کد 1234", "a/b", "."):
            self.ask("11:00", name=bad)
        self.assertEqual(Appointment.objects.count(), 1)
        self.shop.booking_closed = [self.day.isoformat()]
        self.shop.save()
        self.ask("12:00")
        self.assertEqual(Appointment.objects.count(), 1)
        self.assertNotContains(self.public.get(reverse("crm:book")), f"{self.day.isoformat()}T10:00")

    def test_staff_booking_also_fills_the_slot(self):
        Appointment.objects.create(date=self.day, time=datetime.time(10, 20), phone="09120000001")
        self.assertContains(self.ask(), "پر شد")

    def test_robot_flood_and_same_phone_are_limited(self):
        from . import booking

        self.ask(website="http://spam")
        self.assertFalse(Appointment.objects.exists())
        for hour in (9, 10, 11):
            self.ask(f"{hour:02d}:00")
        self.assertContains(self.ask("12:00"), "چند درخواست باز")
        with mock.patch.object(booking, "MAX_PER_IP", 6):
            for hour in range(12, 18):
                self.ask(f"{hour:02d}:00", phone=f"091200000{hour}")
            self.assertEqual(Appointment.objects.count(), 6)
            self.assertContains(self.ask("17:00", phone="09120000099"), "یک ساعت دیگر دوباره")

    def test_closed_booking_and_expired_subscription(self):
        self.shop.booking_on = False
        self.shop.save()
        self.assertContains(self.public.get(reverse("crm:book")), "باز نیست")
        self.ask()
        self.assertFalse(Appointment.objects.exists())

    def test_customer_can_cancel_with_own_link_only(self):
        self.ask()
        appt = Appointment.objects.get()
        self.assertEqual(self.public.get(reverse("crm:book_status", args=["0" * 32])).status_code, 404)
        self.assertEqual(self.public.get(reverse("crm:book_status", args=["xyz"])).status_code, 404)
        self.public.post(reverse("crm:book_cancel", args=[appt.token]))
        appt.refresh_from_db()
        self.assertEqual(appt.status, "cancelled")
        self.assertTrue(ActivityLog.objects.filter(text__contains="لغو کرد").exists())

    def test_pending_request_is_not_an_intake_until_approved(self):
        self.ask()
        appt = Appointment.objects.get()
        self.client.post(reverse("crm:appointment_status", args=[appt.pk]), {"status": "arrived"})
        appt.refresh_from_db()
        self.assertEqual(appt.status, "pending")

    def test_settings_page_saves_days_hours_and_holidays(self):
        url = reverse("crm:settings_booking")
        self.assertContains(self.client.get(url), "/book/")
        holiday = jalali_str(self.day)
        self.client.post(url, {
            "booking_on": "on", "booking_days": ["0", "1"], "booking_start": "۸:۳۰", "booking_end": "۱۷", "booking_slot": "30",
            "booking_capacity": "۳", "closed": holiday, "booking_note": "فقط سرویس"})
        shop = ShopSettings.load()
        self.assertEqual((shop.booking_days, shop.booking_start, shop.booking_slot, shop.booking_capacity, shop.booking_closed),
                         ([0, 1], datetime.time(8, 30), 30, 3, [self.day.isoformat()]))
        bad = self.client.post(url, {"booking_on": "on", "booking_start": "18", "booking_end": "9", "booking_slot": "30",
                                     "booking_capacity": "1", "closed": "", "booking_note": ""})
        self.assertEqual(bad.status_code, 200)
        self.assertEqual(ShopSettings.load().booking_start, datetime.time(8, 30))


class PackageTests(Base):
    def setUp(self):
        super().setUp()
        from .models import ServicePackage, ServicePackageItem

        self.pack = ServicePackage.objects.create(name="سرویس کامل ۱۲۵")
        ServicePackageItem.objects.create(package=self.pack, service_type=self.oil)
        ServicePackageItem.objects.create(package=self.pack, part=self.part, qty=2)

    def intake(self, **over):
        return {"phone": self.customer.phone, "motorcycle": str(self.bike.pk), "date": self.jtoday, "sms_consent": "on", **over}

    def test_one_tap_adds_all_lines_at_todays_price_and_deducts_stock(self):
        visit = Visit.objects.create(motorcycle=self.bike, date=self.today)
        self.part.sell_price = 450000  # گران شده؛ پکیج قیمت امروز را می‌گیرد
        self.part.save()
        self.client.post(reverse("crm:job_package", args=[visit.pk]), {"package": self.pack.pk})
        visit.refresh_from_db()
        self.assertEqual(visit.total_price, 200000 + 2 * 450000)
        self.assertEqual(stock(self.part), -2)
        self.assertTrue(visit.items.filter(service_type=self.oil).exists())  # یادآوری سرویس بعدی

    def test_quick_visit_with_only_a_package_and_no_double_service(self):
        resp = self.client.post(reverse("crm:visit_new"), self.intake(
            packages=[self.pack.pk], services=[self.oil.pk], total_price="", paid="on", pay_method="cash"))
        self.assertEqual(resp.status_code, 302)
        visit = Visit.objects.get()
        self.assertEqual(visit.lines.filter(service_type=self.oil).count(), 1)
        self.assertEqual((visit.total_price, visit.paid), (1000000, 1000000))
        self.assertEqual(self.client.post(reverse("crm:visit_new"), self.intake()).status_code, 200)  # هیچ کاری انتخاب نشده
        self.assertEqual(Visit.objects.count(), 1)

    def test_same_as_last_time_uses_todays_prices_and_skips_inactive(self):
        old = self.job(Visit.STATUS_DELIVERED)
        JobLine.objects.create(visit=old, kind="part", part=self.pad, description="لنت جلو", unit_price=100, unit_cost=1)
        JobLine.objects.create(visit=old, kind="other", description="تراشکاری", unit_price=70000)
        JobLine.objects.create(visit=old, kind="part", part=self.part, description="روغن قدیمی", unit_price=100)
        Part.objects.filter(pk=self.part.pk).update(is_active=False)
        self.oil.default_price = 260000
        self.oil.save()
        visit = Visit.objects.create(motorcycle=self.bike, date=self.today)
        self.assertContains(self.client.get(reverse("crm:job_detail", args=[visit.pk])), "مثل دفعه قبل")
        page = self.client.post(reverse("crm:job_repeat", args=[visit.pk]), follow=True)
        self.assertContains(page, "دیگر فعال نیست")
        self.assertEqual({line.description: line.unit_price for line in visit.lines.all()},
                         {"تعویض روغن": 260000, "لنت جلو": 220000, "تراشکاری": 70000})

    def test_repeat_from_intake_form_and_not_from_another_bike(self):
        self.job(Visit.STATUS_DELIVERED)
        self.client.post(reverse("crm:job_new"), self.intake(repeat_last="1"))
        self.assertEqual(Visit.objects.latest("pk").lines.count(), 1)
        other = Motorcycle.objects.create(customer=self.customer, model="پالس")
        self.client.post(reverse("crm:job_new"), self.intake(repeat_last="1", motorcycle=str(other.pk)))
        self.assertEqual(Visit.objects.latest("pk").lines.count(), 0)
        data = self.client.get(reverse("crm:customer_lookup"), {"phone": self.customer.phone}).json()
        self.assertEqual([bool(b["last"]) for b in data["motorcycles"]], [True, False])

    def test_owner_builds_a_package_in_settings(self):
        from .models import ServicePackage

        url = reverse("crm:settings_package_new")
        self.client.post(url, {"name": "ترمز کامل", "item": [f"s{self.oil.pk}", f"p{self.pad.pk}", "p999999", ""],
                               "item_qty": ["۱", "۱٫۵", "1", "1"], "is_active": "on"})
        pack = ServicePackage.objects.get(name="ترمز کامل")
        self.assertEqual([(str(i), float(i.qty)) for i in pack.items.all()], [("تعویض روغن موتور", 1.0), ("لنت جلو", 1.5)])
        self.assertContains(self.client.post(url, {"name": "ترمز کامل", "item": [f"s{self.oil.pk}"], "item_qty": ["1"]}),
                            "نام دیگری")
        self.assertContains(self.client.post(url, {"name": "خالی"}), "حداقل یک")
        self.assertContains(self.client.get(reverse("crm:settings_packages")), "ترمز کامل")
        self.client.post(reverse("crm:settings_package", args=[pack.pk]), {"action": "delete"})
        self.assertFalse(ServicePackage.objects.filter(pk=pack.pk).exists())

    def test_locked_job_and_bad_package(self):
        visit = self.job(Visit.STATUS_CANCELLED)
        before = visit.lines.count()
        self.client.post(reverse("crm:job_package", args=[visit.pk]), {"package": self.pack.pk})
        self.client.post(reverse("crm:job_repeat", args=[visit.pk]))
        self.assertEqual(visit.lines.count(), before)
        open_job = self.job()
        self.client.post(reverse("crm:job_package", args=[open_job.pk]), {"package": "abc"})
        self.assertEqual(open_job.lines.count(), 1)


class PlateAndScanTests(Base):
    def test_plate_search_ignores_spaces_dashes_and_persian_digits(self):
        url = reverse("crm:customer_lookup")
        for text in ("۱۲۳-۴۵۶۷۸", "12345678", "123 45", "۴۵۶۷۸"):
            self.assertEqual([b["id"] for b in self.client.get(url, {"plate": text}).json()["bikes"]], [self.bike.pk], text)
        self.assertEqual(self.client.get(url, {"plate": "12"}).json()["bikes"], [])

    def test_partial_plate_needs_customers_access(self):
        from .permissions import set_role

        user = User.objects.create_user("pazir", password="pass-12345")
        set_role(user, "reception")
        shop = ShopSettings.load()
        shop.role_access = {"reception": {"intake": True, "customers": False}}
        shop.save()
        c = Client()
        c.force_login(user)
        url = reverse("crm:customer_lookup")
        self.assertEqual(c.get(url, {"plate": "45678"}).json()["bikes"], [])
        self.assertEqual(len(c.get(url, {"plate": "12345678"}).json()["bikes"]), 1)

    def test_label_scan_opens_bike_for_staff_and_nothing_for_strangers(self):
        self.assertContains(self.client.get(reverse("crm:bike_label", args=[self.bike.pk])), "<svg")
        self.bike.refresh_from_db()
        tag = self.bike.tag
        self.assertRegex(tag, r"^[0-9a-f]{12}$")
        self.client.get(reverse("crm:bike_label", args=[self.bike.pk]))
        self.bike.refresh_from_db()
        self.assertEqual(self.bike.tag, tag)
        url = reverse("crm:bike_tag", args=[tag])
        self.assertRedirects(self.client.get(url), reverse("crm:bike_detail", args=[self.bike.pk]))
        stranger, fake = Client().get(url), Client().get(reverse("crm:bike_tag", args=["0" * 12]))
        for secret in (self.customer.phone, self.customer.last_name, self.bike.plate, self.bike.model):
            self.assertNotContains(stranger, secret)
        self.assertEqual(stranger.status_code, fake.status_code)  # درست و غلط بودن کد لو نمی‌رود
        page = self.client.get(reverse("crm:job_new") + f"?bike={self.bike.pk}")
        self.assertContains(page, f'data-selected-bike="{self.bike.pk}"')
        self.assertContains(page, self.customer.phone)

    def test_scan_resolves_receipt_part_and_unknown_code(self):
        visit = self.job()
        scan = reverse("crm:scan")
        self.assertRedirects(self.client.get(scan, {"c": f"https://x.ir/j/{visit.token.hex}/"}),
                             reverse("crm:job_detail", args=[visit.pk]))
        self.assertRedirects(self.client.get(scan, {"c": "۱۰۰۱"}), reverse("crm:part_detail", args=[self.part.pk]))
        Part.objects.filter(pk=self.pad.pk).update(code="626012345678")
        self.assertRedirects(self.client.get(scan, {"c": "0626012345678"}), reverse("crm:part_detail", args=[self.pad.pk]))
        page = self.client.get(scan, {"c": "6260999"})
        self.assertContains(page, "/parts/new/?code=6260999")
        self.assertContains(self.client.get("/parts/new/?code=6260999"), 'value="6260999"')
        for junk in ("", "/b/zz/", "https://evil.example/b/x", "/j/" + "f" * 32 + "/", "x" * 5000):
            self.assertEqual(self.client.get(scan, {"c": junk}).status_code, 200)

    def test_stock_count_page_fixes_only_filled_rows(self):
        StockMove.objects.create(part=self.part, qty=5, kind="purchase")
        StockMove.objects.create(part=self.pad, qty=4, kind="purchase")
        self.client.post(reverse("crm:stock_count"), {f"c{self.part.pk}": "۳", f"c{self.pad.pk}": ""})
        self.assertEqual((stock(self.part), stock(self.pad)), (3, 4))
        page = self.client.post(reverse("crm:stock_count"), {f"c{self.part.pk}": "abc", f"c{self.pad.pk}": "4"}, follow=True)
        self.assertContains(page, "درست نبود")
        self.assertEqual(stock(self.part), 3)


class EveningAndPricesTests(Base):
    def ready_job(self, days):
        visit = self.job()
        visit.set_status(Visit.STATUS_READY)
        log = visit.status_log
        log[-1]["at"] = (timezone.now() - datetime.timedelta(days=days)).isoformat()
        Visit.objects.filter(pk=visit.pk).update(status_log=log)
        return visit

    def test_left_behind_after_three_days_with_one_sms(self):
        fresh, old = self.ready_job(1), self.ready_job(4)
        self.assertEqual([r["job"].pk for r in services.left_behind()], [old.pk])
        for page in ("dashboard", "jobs_board", "evening"):
            self.assertContains(self.client.get(reverse(f"crm:{page}")), 'id="left-behind"')
        url = reverse("crm:job_pickup_sms", args=[old.pk])
        with mock.patch("crm.sms.can_send", return_value=True), \
                mock.patch("crm.job_actions.send_job_sms", return_value={"label": "x", "ok": True, "error": ""}) as send:
            self.client.post(url)
            self.client.post(url)
            self.client.post(reverse("crm:job_pickup_sms", args=[self.job().pk]))  # آماده نیست
        self.assertEqual([c.args[2] for c in send.call_args_list], ["ready"])
        self.assertFalse(services.left_behind()[0]["sms_ok"])

    def test_failed_pickup_sms_can_be_retried(self):
        old = self.ready_job(5)
        with mock.patch("crm.sms.can_send", return_value=True), \
                mock.patch("crm.job_actions.send_job_sms", return_value={"label": "x", "ok": False, "error": "اعتبار"}):
            self.client.post(reverse("crm:job_pickup_sms", args=[old.pk]))
        self.assertTrue(services.left_behind()[0]["sms_ok"])

    def test_evening_summary_numbers(self):
        visit = self.job(Visit.STATUS_DELIVERED)
        Visit.objects.filter(pk=visit.pk).update(delivered_at=timezone.now())
        Payment.objects.create(visit=visit, amount=150000, date=self.today, method="cash")
        CashMove.objects.create(kind="owner_in", amount=9000000, date=self.today)  # آورده صاحب مغازه دریافتی نیست
        s = services.evening_summary()
        self.assertEqual((s["intakes"], s["delivered"], s["received"], s["unpaid_total"], s["cash_closed"]),
                         (1, 1, 150000, 50000, False))
        text = services.evening_text(s)
        self.assertIn("۱ نفر امروز بدهکار", text)
        self.assertIn("هنوز بسته نشده", text)
        CashClosing.objects.create(date=self.today, expected=0, counted=0)
        self.assertIn("صندوق بسته شد", services.evening_text(services.evening_summary()))
        self.assertContains(self.client.get(reverse("crm:evening")), "امروز بردند و بدهکار ماندند")
        self.assertEqual(self.client.get(reverse("crm:evening") + "?d=1999-99-99").status_code, 200)

    def bulk(self, **over):
        return self.client.post(reverse("crm:prices_bulk"), {
            "target": "parts", "category": "روغن", "direction": "up", "percent": "۱۰", "step": "1000", "action": "preview", **over})

    def test_bulk_price_rise_preview_apply_undo(self):
        from .models import PriceChange

        Part.objects.filter(pk=self.part.pk).update(category="روغن")
        Part.objects.filter(pk=self.pad.pk).update(category="ترمز")
        page = self.bulk()
        self.part.refresh_from_db()
        self.assertEqual(self.part.sell_price, 400000)  # پیش‌نمایش چیزی را عوض نمی‌کند
        self.assertEqual([(r["old"], r["new"]) for r in page.context["rows"]], [(400000, 440000)])
        data = {"action": "apply", "token": page.context["token"], "row": [self.part.pk, self.pad.pk]}
        self.client.post(reverse("crm:prices_bulk"), data)
        self.client.post(reverse("crm:prices_bulk"), data)  # دو بار ثبت: دو بار گران نمی‌شود
        self.part.refresh_from_db()
        self.pad.refresh_from_db()
        self.assertEqual((self.part.sell_price, self.pad.sell_price), (440000, 220000))
        change = PriceChange.objects.get()
        self.client.post(reverse("crm:prices_undo", args=[change.pk]))
        self.client.post(reverse("crm:prices_undo", args=[change.pk]))
        self.part.refresh_from_db()
        self.assertEqual(self.part.sell_price, 400000)

    def test_bulk_price_stale_tampered_and_unchecked(self):
        page = self.bulk(category="__all__")
        self.pad.sell_price = 999000
        self.pad.save()
        url, token = reverse("crm:prices_bulk"), page.context["token"]
        self.client.post(url, {"action": "apply", "token": token, "row": [self.part.pk, self.pad.pk]})
        self.client.post(url, {"action": "apply", "token": token[:-3] + "abc", "row": [self.part.pk]})
        self.part.refresh_from_db()
        self.assertEqual(self.part.sell_price, 400000)
        self.client.post(url, {"action": "apply", "token": token, "row": [self.part.pk]})  # لنت تیک ندارد
        self.part.refresh_from_db()
        self.assertEqual(self.part.sell_price, 440000)
        self.assertContains(self.bulk(percent="0"), "تعداد معتبر")
        self.assertContains(self.bulk(percent="95", direction="down"), "ارزان نمی‌شود")

    def test_big_inventory_fits_in_one_form(self):
        Part.objects.bulk_create([Part(name=f"قطعه {i}", sell_price=10000) for i in range(1100)])
        page = self.bulk(category="__all__")
        ids = [r["id"] for r in page.context["rows"]]
        self.client.post(reverse("crm:prices_bulk"), {"action": "apply", "token": page.context["token"], "row": ids})
        self.assertEqual(Part.objects.filter(sell_price=11000).count(), 1100)
        data = {f"c{pk}": "" for pk in ids}
        data[f"c{self.part.pk}"] = "4"
        self.assertEqual(self.client.post(reverse("crm:stock_count"), data).status_code, 302)
        self.assertEqual(stock(self.part), 4)

    def test_bulk_services_and_rounding(self):
        from .pricing import new_price

        self.assertEqual(new_price(400, 10, 1000), 400)      # گرد کردن، قیمت کوچک را صفر نمی‌کند
        self.assertEqual(new_price(123456, 10, 1000), 136000)
        self.assertEqual(new_price(123456, -10, 5000), 110000)
        ServiceType.objects.exclude(pk=self.oil.pk).update(default_price=0)
        page = self.bulk(target="services", category="")
        self.assertEqual([r["new"] for r in page.context["rows"]], [220000])


class VoiceNoteTests(Base):
    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)

    def add(self, visit, data=WEBM, client=None, name="voice.webm"):
        return (client or self.client).post(reverse("crm:job_voice_add", args=[visit.pk]),
                                            {"audio": SimpleUploadedFile(name, data), "seconds": "12"})

    def test_record_play_with_range_and_delete(self):
        visit = self.job()
        self.add(visit)
        voice = visit.voices.get()
        self.assertEqual(voice.seconds, 12)
        self.assertContains(self.client.get(reverse("crm:job_detail", args=[visit.pk])), voice.audio.url)
        full = self.client.get(voice.audio.url)
        self.assertEqual((full.status_code, full["Content-Type"], len(full.content)), (200, "audio/webm", len(WEBM)))
        part = self.client.get(voice.audio.url, HTTP_RANGE="bytes=0-1")
        self.assertEqual((part.status_code, part.content, part["Content-Range"]), (206, WEBM[:2], f"bytes 0-1/{len(WEBM)}"))
        self.assertEqual(self.client.get(voice.audio.url, HTTP_RANGE="bytes=99999-").status_code, 416)
        self.assertEqual(Client().get(voice.audio.url).status_code, 404)
        public = Client().get(reverse("crm:public_job", args=[visit.token.hex]))
        self.assertNotContains(public, "voices/")
        path = voice.audio.path
        self.client.post(reverse("crm:job_voice_delete", args=[visit.pk, voice.pk]))
        self.assertFalse(os.path.exists(path))

    def test_only_real_audio_is_saved(self):
        visit = self.job()
        for data in (PNG * 5, b"<html>" * 50, b"", WEBM[:20]):
            self.add(visit, data)
        self.assertEqual(visit.voices.count(), 0)
        with mock.patch("crm.photos.AUDIO_MAX_BYTES", 100):
            self.add(visit)
        self.assertEqual(visit.voices.count(), 0)
        self.add(visit, M4A, name="evil.html")
        self.assertTrue(visit.voices.get().audio.name.endswith(".m4a"))


class PacksRolesTests(RolesBase):
    """تعمیرکار در قابلیت‌های تازه هم مبلغ، موبایل و کار دیگران را نمی‌بیند."""

    def test_worker_uses_packages_without_seeing_prices(self):
        from .models import ServicePackage, ServicePackageItem

        pack = ServicePackage.objects.create(name="سرویس کامل")
        ServicePackageItem.objects.create(package=pack, service_type=self.oil)
        c = self.as_user(self.worker_user)
        page = c.get(reverse("crm:job_detail", args=[self.mine.pk]))
        self.assertContains(page, "سرویس کامل")
        self.assertNotContains(page, "۲۰۰٬۰۰۰")
        c.post(reverse("crm:job_package", args=[self.mine.pk]), {"package": pack.pk})
        self.assertEqual(self.mine.lines.count(), 2)
        c.post(reverse("crm:job_package", args=[self.other.pk]), {"package": pack.pk})
        c.post(reverse("crm:job_repeat", args=[self.other.pk]))
        self.assertEqual(self.other.lines.count(), 1)

    def test_worker_is_kept_out_of_owner_and_customer_tools(self):
        c = self.as_user(self.worker_user)
        home = reverse("crm:dashboard")
        for name in ("evening", "prices_bulk", "settings_packages", "settings_booking", "booking_poster"):
            self.assertRedirects(c.get(reverse(f"crm:{name}")), home, msg_prefix=name)
            self.assertRedirects(self.as_user(self.reception_user).get(reverse(f"crm:{name}")), home, msg_prefix=name)
        for name in ("bike_detail", "bike_label"):
            self.assertRedirects(c.get(reverse(f"crm:{name}", args=[self.bike.pk])), home)
        c.get(reverse("crm:customer_lookup"), {"plate": "12345678"})
        self.assertRedirects(c.get(reverse("crm:customer_lookup"), {"plate": "12345678"}), home)
        c.post(reverse("crm:job_pickup_sms", args=[self.mine.pk]))
        self.mine.refresh_from_db()
        self.assertIsNone(self.mine.pickup_sms_at)
        for page in ("dashboard", "jobs_board"):
            self.assertNotContains(c.get(reverse(f"crm:{page}")), 'id="left-behind"')

    def test_worker_scan_opens_only_own_job(self):
        self.bike.ensure_tag()
        c = self.as_user(self.worker_user)
        self.assertRedirects(c.get(reverse("crm:scan"), {"c": f"/b/{self.bike.tag}/"}),
                             reverse("crm:job_detail", args=[self.mine.pk]))
        self.assertContains(c.get(reverse("crm:scan"), {"c": f"/j/{self.other.token.hex}/"}), "به شما داده نشده")
        Visit.objects.filter(pk=self.mine.pk).update(technician=self.reza)
        found = c.get(reverse("crm:scan"), {"c": f"/b/{self.bike.tag}/"}, headers={"X-Requested-With": "fetch"}).json()
        self.assertEqual(set(found), {"type", "message"})

    def test_worker_voice_only_on_own_job(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        with override_settings(MEDIA_ROOT=media):
            c = self.as_user(self.worker_user)
            for job in (self.mine, self.other):
                c.post(reverse("crm:job_voice_add", args=[job.pk]), {"audio": SimpleUploadedFile("a.webm", WEBM), "seconds": "3"})
            self.assertEqual((self.mine.voices.count(), self.other.voices.count()), (1, 0))
            self.client.post(reverse("crm:job_voice_add", args=[self.other.pk]),
                             {"audio": SimpleUploadedFile("a.webm", WEBM), "seconds": "3"})
            self.assertEqual(c.get(self.other.voices.get().audio.url).status_code, 404)
            self.assertEqual(c.get(self.mine.voices.get().audio.url).status_code, 200)

    def test_intake_without_prices_records_no_money(self):
        shop = ShopSettings.load()
        shop.role_access = {"reception": {"intake": True, "prices": False}}
        shop.save()
        c = self.as_user(self.reception_user)
        for name in ("job_new", "visit_new"):
            page = c.get(reverse(f"crm:{name}"))
            self.assertNotContains(page, "200000")
            self.assertNotContains(page, 'id="id_total_price"')
            self.assertNotContains(page, 'id="id_deposit"')
        c.post(reverse("crm:job_new"), {"phone": "09125550000", "date": self.jtoday, "deposit": "50000", "estimate": "70000"})
        visit = Visit.objects.latest("pk")
        self.assertEqual((visit.motorcycle.customer.phone, visit.estimate, visit.payments.count()), ("09125550000", None, 0))


class MoneyApiTests(PlatformBase):
    """صندوق، هزینه‌ها و بدهکاران در اپ: همان عددهای وب، فقط برای مدیر، و بدون ثبت تکراری."""

    HOST = AndroidApiTests.HOST
    req = AndroidApiTests.req
    login = AndroidApiTests.login
    intake = AndroidApiV11Tests.intake
    worker_with_job = RolesApiTests.worker_with_job

    def setUp(self):
        super().setUp()
        self.signup()

    def get(self, path, token):
        r = self.req("GET", f"/api/v1/{path}", token=token)
        self.assertEqual(r.status_code, 200, r.content[:300])
        return r.json()

    def test_owner_only(self):
        token = self.worker_with_job()[0]
        calls = [("GET", p) for p in ("money/", "money/close/", "expenses/", "expenses/1/photo/", "debtors/")]
        calls += [("POST", p) for p in ("money/", "money/close/", "expenses/")]
        calls += [("DELETE", p) for p in ("money/moves/1/", "expenses/1/")]
        for method, path in calls:
            r = self.req(method, f"/api/v1/{path}", {}, token=token)
            self.assertEqual((r.status_code, r.json()["error"]), (403, "owner_only"), path)
            self.assertEqual(self.req(method, f"/api/v1/{path}", {}).status_code, 401, path)

    def test_moves_and_closing_match_the_web(self):
        from . import accounting
        from .models import ActivityLog, CashClosing, CashMove

        token = self.login()
        key = "33333333-3333-3333-3333-333333333333"
        move = {"kind": "in", "amount": "۵۰۰٬۰۰۰", "date": jalali_str(timezone.localdate()), "account": "cash",
                "note": "آورده", "submission_id": key}
        first = self.req("POST", "/api/v1/money/", move, token=token)
        self.assertEqual(first.status_code, 201, first.content[:300])
        # اینترنت قطع شد و اپ دوباره فرستاد: همان ردیف
        self.assertEqual(self.req("POST", "/api/v1/money/", move, token=token).json()["id"], first.json()["id"])
        bad = self.req("POST", "/api/v1/money/", {**move, "amount": "0", "submission_id": ""}, token=token)
        self.assertEqual((bad.status_code, "amount" in bad.json()["fields"]), (400, True))
        self.req("POST", "/api/v1/money/", {**move, "kind": "to_bank", "amount": "200000", "submission_id": ""}, token=token)
        data = self.get("money/", token)
        self.assertEqual(data["balances"], {"cash": 300000, "bank": 200000})
        with self.tenancy.using("newshop"):
            self.assertEqual(CashMove.objects.count(), 2)
            self.assertEqual(accounting.balances(), data["balances"])
            self.assertEqual(ActivityLog.objects.filter(area="money").count(), 2)
        self.assertEqual((data["today"]["in"], data["month"]["offset"], data["closed_today"]), (700000, 0, False))
        cash = self.get("money/?acc=cash", token)
        self.assertEqual((cash["closing"], {r["account"] for r in cash["rows"]}), (300000, {"cash"}))
        self.assertEqual(self.get("money/?m=-1", token)["rows"], [])

        self.assertEqual(self.get("money/close/", token)["expected"], 300000)
        count = {"counted": "290000", "note": "پول خرد", "submission_id": "44444444-4444-4444-4444-444444444444"}
        for _ in range(2):
            closed = self.req("POST", "/api/v1/money/close/", count, token=token)
            self.assertEqual((closed.status_code, closed.json()["difference"]), (201, -10000))
        after = self.get("money/close/", token)
        self.assertEqual((after["expected"], after["closed_today"], len(after["closings"])), (290000, True, 1))
        with self.tenancy.using("newshop"):
            self.assertEqual(CashClosing.objects.get().username, "09121112233")

        self.assertEqual(self.req("DELETE", f"/api/v1/money/moves/{first.json()['id']}/", token=token).status_code, 200)
        self.assertEqual(self.get("money/", token)["balances"], {"cash": -210000, "bank": 200000})

    def test_expense_with_receipt_photo(self):
        token = self.login()
        page = self.get("expenses/", token)
        category = page["categories"][0]
        self.assertEqual((page["rows"], page["total"]), ([], 0))
        data = {"category": category["id"], "amount": "۱۵۰۰۰۰", "date": jalali_str(timezone.localdate()), "account": "bank",
                "note": "قبض برق", "submission_id": "55555555-5555-5555-5555-555555555555"}
        for _ in range(2):
            made = self.req("POST", "/api/v1/expenses/", {**data, "photo": SimpleUploadedFile("receipt.png", PNG, "image/png")},
                            token=token, multipart=True)
            self.assertEqual((made.status_code, made.json()["warning"]), (201, ""), made.content[:300])
        page = self.get("expenses/", token)
        self.assertEqual((page["total"], len(page["rows"]), page["by_category"][0]["name"]), (150000, 1, category["name"]))
        row = page["rows"][0]
        self.assertEqual((row["account"], row["note"]), ("bank", "قبض برق"))
        photo = self.req("GET", row["photo"], token=token)
        self.assertEqual((photo.status_code, photo["Content-Type"].split("/")[0]), (200, "image"))
        self.assertEqual(self.req("GET", row["photo"]).status_code, 401)
        self.assertEqual(self.get("money/", token)["balances"]["bank"], -150000)
        bad = self.req("POST", "/api/v1/expenses/", {**data, "category": "", "submission_id": ""}, token=token)
        self.assertEqual((bad.status_code, "category" in bad.json()["fields"]), (400, True))
        self.assertEqual(self.req("DELETE", f"/api/v1/expenses/{row['id']}/", token=token).status_code, 200)
        self.assertEqual(self.get("expenses/", token)["rows"], [])

    def test_debtors_list_unpaid_jobs(self):
        token = self.login()
        with self.tenancy.using("newshop"):
            st = ServiceType.objects.first()
        job = self.intake(token).json()["job"]
        self.req("POST", f"/api/v1/jobs/{job['id']}/lines/",
                 {"kind": "labor", "service": st.pk, "description": "سرویس", "qty": "1", "unit_price": "400000"}, token=token)
        self.assertEqual(self.get("debtors/", token), {"total": 0, "results": []})  # هنوز تحویل نشده
        self.req("POST", f"/api/v1/jobs/{job['id']}/status/", {"status": "delivered"}, token=token)
        data = self.get("debtors/", token)
        row = data["results"][0]
        self.assertEqual((data["total"], row["balance"], row["jobs"][0]["id"], row["jobs"][0]["balance"]),
                         (400000, 400000, job["id"], 400000))
        self.assertIn(row["customer"]["title"], row["message"])
        self.req("POST", f"/api/v1/jobs/{job['id']}/payments/", {"amount": "150000", "method": "cash"}, token=token)
        self.assertEqual(self.get("debtors/", token)["results"][0]["jobs"][0]["balance"], 250000)
        self.req("POST", f"/api/v1/jobs/{job['id']}/payments/", {"amount": "250000", "method": "pos"}, token=token)
        self.assertEqual(self.get("debtors/", token)["results"], [])
        self.assertEqual([r["job"] for r in self.get("money/", token)["rows"]], [job["id"]] * 2)


class PacksApiTests(PlatformBase):
    """همان قابلیت‌ها در API اپ اندروید."""

    HOST = AndroidApiTests.HOST
    req = AndroidApiTests.req
    login = AndroidApiTests.login
    intake = AndroidApiV11Tests.intake
    worker_with_job = RolesApiTests.worker_with_job

    def setUp(self):
        super().setUp()
        self.signup()

    def make_package(self):
        from .models import ServicePackage, ServicePackageItem

        with self.tenancy.using("newshop"):
            st = ServiceType.objects.first()
            ServiceType.objects.filter(pk=st.pk).update(default_price=300000)
            pack = ServicePackage.objects.create(name="سرویس کامل")
            ServicePackageItem.objects.create(package=pack, service_type=st)
            return pack.pk

    def test_package_repeat_and_catalog(self):
        pack, token = self.make_package(), self.login()
        self.assertEqual(self.req("GET", "/api/v1/catalog/", token=token).json()["packages"][0]["price"], 300000)
        job = self.intake(token, packages=[pack]).json()["job"]
        self.assertEqual((len(job["lines"]), job["grand_total"], job["repeat"]), (1, 300000, None))
        self.req("POST", f"/api/v1/jobs/{job['id']}/status/", {"status": "delivered"}, token=token)
        again = self.intake(token, motorcycle=str(job["bike"]["id"])).json()["job"]
        self.assertEqual(again["repeat"]["no"], job["no"])
        r = self.req("POST", f"/api/v1/jobs/{again['id']}/repeat/", {}, token=token)
        self.assertEqual((r.status_code, r.json()["added"], r.json()["job"]["grand_total"]), (201, 1, 300000))
        self.assertEqual(self.req("POST", f"/api/v1/jobs/{again['id']}/package/", {"package": pack}, token=token)
                         .json()["job"]["grand_total"], 600000)
        self.assertEqual(self.req("POST", f"/api/v1/jobs/{again['id']}/package/", {"package": "x"}, token=token).status_code, 404)
        bikes = self.req("GET", "/api/v1/lookup/", {"phone": "09125550000"}, token=token).json()["bikes"]
        self.assertEqual(bikes[0]["last"]["no"], job["no"])

    def test_worker_gets_no_money_or_other_jobs(self):
        pack = self.make_package()
        token, mine, other = self.worker_with_job()
        self.assertIsNone(self.req("GET", "/api/v1/catalog/", token=token).json()["packages"][0]["price"])
        r = self.req("POST", f"/api/v1/jobs/{mine['id']}/package/", {"package": pack}, token=token)
        self.assertEqual((r.status_code, r.json()["job"]["lines"][0]["amount"]), (201, None))
        for path in (f"jobs/{other['id']}/package/", f"jobs/{other['id']}/repeat/", f"jobs/{mine['id']}/pickup-sms/"):
            self.assertEqual(self.req("POST", f"/api/v1/{path}", {"package": pack}, token=token).status_code, 403, path)
        self.assertEqual(self.req("GET", "/api/v1/evening/", token=token).status_code, 403)
        self.assertEqual(self.req("GET", "/api/v1/lookup/", {"plate": "12345"}, token=token).status_code, 403)
        dash = self.req("GET", "/api/v1/dashboard/", token=token).json()
        self.assertEqual((dash["requests"], dash["left_behind"]), ([], []))
        self.assertEqual(self.req("GET", "/api/v1/events/", token=token).json()["requests"], [])
        scan = self.req("GET", "/api/v1/scan/", {"c": f"/j/{'0' * 32}/"}, token=token).json()
        self.assertEqual(scan["type"], "none")

    def test_booking_request_reaches_the_app_and_is_approved_once(self):
        token = self.login()
        with self.tenancy.using("newshop"):
            shop = ShopSettings.load()
            shop.booking_on, shop.booking_days = True, list(range(7))
            shop.save()
        day = timezone.localdate() + datetime.timedelta(days=3)
        r = Client().post("/book/", {"slot": f"{day.isoformat()}T10:00", "title": "خانم", "name": "مریم احمدی",
                                     "phone": "09120000005"}, HTTP_HOST=self.HOST)
        self.assertEqual(r.status_code, 302)
        got = self.req("GET", "/api/v1/dashboard/", token=token).json()["requests"][0]
        self.assertEqual((got["name"], got["time"], got["status"]), ("مریم احمدی", "10:00", "pending"))
        self.assertEqual(len(self.req("GET", "/api/v1/events/", token=token).json()["requests"]), 1)
        url = f"/api/v1/appointments/{got['id']}/status/"
        self.assertEqual(self.req("POST", url, {"status": "arrived"}, token=token).status_code, 400)
        ok = self.req("POST", url, {"status": "booked"}, token=token).json()
        self.assertEqual((ok["sms"], ok["appointment"]["status"]), ("phone", "booked"))
        self.assertIn("خانم مریم احمدی", ok["text"])
        self.assertEqual(self.req("POST", url, {"status": "booked"}, token=token).status_code, 409)
        # درخواست فقط در همین تعمیرگاه است
        self.assertFalse(Appointment.objects.exists())

    def test_voice_upload_play_delete(self):
        token = self.login()
        job = self.intake(token).json()["job"]
        url = f"/api/v1/jobs/{job['id']}/voices/"
        bad = self.req("POST", url, {"audio": SimpleUploadedFile("a.m4a", PNG * 4)}, token=token, multipart=True)
        self.assertEqual((bad.status_code, bad.json()["error"]), (400, "not_audio"))
        r = self.req("POST", url, {"audio": SimpleUploadedFile("a.m4a", M4A), "seconds": "7"}, token=token, multipart=True)
        voice = r.json()["job"]["voices"][0]
        self.assertEqual((r.status_code, voice["seconds"]), (201, 7))
        play = self.req("GET", voice["url"], token=token)
        self.assertEqual((play["Content-Type"], play.content), ("audio/mp4", M4A))
        self.assertEqual(self.req("GET", voice["url"]).status_code, 401)
        self.assertEqual(self.req("DELETE", voice["url"], token=token).json()["job"]["voices"], [])

    def test_scan_plate_evening(self):
        token = self.login()
        job = self.intake(token, plate="۱۳۵-۵۰۵۷۳").json()["job"]
        with self.tenancy.using("newshop"):
            tag = Motorcycle.objects.get(pk=job["bike"]["id"]).ensure_tag()
        found = self.req("GET", "/api/v1/scan/", {"c": f"https://{self.HOST}/b/{tag}/"}, token=token).json()
        self.assertEqual((found["type"], found["open_job"], found["customer"]["phone"]), ("bike", job["id"], "09125550000"))
        plates = self.req("GET", "/api/v1/lookup/", {"plate": "50573"}, token=token).json()["plates"]
        self.assertEqual(plates[0]["bike"]["id"], job["bike"]["id"])
        eve = self.req("GET", "/api/v1/evening/", token=token).json()
        self.assertEqual((eve["intakes"], eve["cash_closed"], eve["quiet"]), (1, False, False))
        self.assertIn("۱ موتور آمد", eve["text"])
        # برچسب این تعمیرگاه در تعمیرگاه دیگر باز نمی‌شود
        shop2 = self.login("admin", "pass-12345", host="shop2.pistonlabs.ir")
        miss = self.req("GET", "/api/v1/scan/", {"c": f"/b/{tag}/"}, token=shop2, host="shop2.pistonlabs.ir").json()
        self.assertEqual(miss["type"], "none")

    def test_expired_shop_keeps_public_pages_polite(self):
        from . import subscription

        with self.tenancy.using("newshop"):
            shop = ShopSettings.load()
            shop.booking_on, shop.booking_days = True, list(range(7))
            shop.save()
        self.assertContains(Client().get("/book/", HTTP_HOST=self.HOST), "چه روزی؟")
        subscription.write_state("newshop", timezone.localdate() - datetime.timedelta(days=40))
        self.assertContains(Client().get("/book/", HTTP_HOST=self.HOST), "باز نیست")
        self.assertEqual(Client().get("/b/000000000000/", HTTP_HOST=self.HOST).status_code, 200)
        self.assertEqual(Client().get("/scan/", HTTP_HOST=self.HOST)["Location"], "/account/")


class HardeningTests(RolesBase):
    """ضعف‌هایی که در بررسی دی ۱۴۰۵ با حمله آزمایشی پیدا شد."""

    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)

    def sheet(self, xml, name="xl/worksheets/sheet1.xml"):
        import io
        import zipfile

        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(name, f"<worksheet><sheetData>{xml}</sheetData></worksheet>")
        out.seek(0)
        return out

    def test_worker_cannot_open_customer_edit(self):
        url = reverse("crm:customer_edit", args=[self.customer.pk])
        self.client.force_login(self.worker_user)
        self.assertRedirects(self.client.get(url), reverse("crm:dashboard"))
        self.assertRedirects(self.client.post(url, {"c-phone": "09120000000", "c-first_name": "هک"}), reverse("crm:dashboard"))
        self.customer.refresh_from_db()
        self.assertEqual((self.customer.phone, self.customer.first_name), ("09121234567", "علی"))
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_own_login_does_not_reset_guesses_on_the_owner(self):
        self.client.logout()
        url = reverse("login")
        for _ in range(4):
            self.client.post(url, {"username": "JAVID ", "password": "wrong"})
        self.assertRedirects(self.client.post(url, {"username": self.worker_user.username, "password": "pass-12345"}),
                             reverse("crm:dashboard"))
        self.client.logout()
        self.assertContains(self.client.post(url, {"username": "javid", "password": "wrong"}), "۱۵ دقیقه")
        self.assertContains(self.client.post(url, {"username": "javid", "password": "pass-12345"}), "۱۵ دقیقه")
        # بقیه همان وای‌فای قفل نمی‌شوند
        self.client.post(url, {"username": self.worker_user.username, "password": "pass-12345"})
        self.assertIn("_auth_user_id", self.client.session)

    def test_counters_survive_parallel_requests_and_a_full_cache(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        from django.core.cache import cache

        from . import limits

        gate = Barrier(8, timeout=20)

        def hit(_):
            gate.wait()
            return [limits.bump("n", 60) for _ in range(10)], limits.once("only", 60)

        with ThreadPoolExecutor(8) as pool:
            out = list(pool.map(hit, range(8)))
        self.assertEqual(sorted(n for counts, _first in out for n in counts), list(range(1, 81)))
        self.assertEqual(sum(first for _counts, first in out), 1)
        for i in range(700):
            cache.set(f"live{i}", i, 300)
        self.assertEqual(sum(cache.get(f"live{i}") == i for i in range(700)), 700)
        with mock.patch.object(limits.FileCache, "SWEEP_AT", 1):
            for i in range(120):
                cache.set(f"old{i}", i, -1)
            cache.set("fresh", 1, 60)
        backend = cache._connections[cache._alias]
        self.assertLess(len(backend._list_cache_files()), 700 + 60)
        self.assertEqual(sum(cache.get(f"live{i}") == i for i in range(700)), 700)

    def test_sms_code_has_five_tries_and_no_more(self):
        from django.test import RequestFactory

        from . import otp

        request = RequestFactory().get("/", HTTP_HOST="localhost")
        with mock.patch.object(otp.secrets, "randbelow", return_value=12345), \
                mock.patch.object(otp.sms, "send_signup_code", return_value=(True, "")), \
                mock.patch.object(otp.sms, "signup_code_ready", return_value=True):
            self.assertEqual(otp.send_signup_code(request, "09121112233"), (True, ""))
            self.assertFalse(otp.send_signup_code(request, "09121112233")[0])  # یک دقیقه صبر
            for _ in range(5):
                self.assertIn("درست نیست", otp.check_signup_code(request, "09121112233", "00000"))
            self.assertIn("ارسال دوباره", otp.check_signup_code(request, "09121112233", "12345"))

    def test_crafted_excel_cannot_eat_the_server(self):
        from . import excel_import, xlsx

        self.assertEqual(xlsx.read_rows(self.sheet("<row><c r='A1'><v>5</v></c><c r='ZZZZZZ1'><v>1</v></c><c r='XFD1'><v>1</v></c></row>")), [["5"]])
        self.assertEqual(xlsx.read_rows(self.sheet("<row><c r='A1'><v>1e900000000</v></c><c r='B1'><v>Infinity</v></c><c r='C1'><v>3.0E6</v></c></row>")),
                         [["1e900000000", "Infinity", "3000000"]])
        # فایل واقعی: چند ردیف داده و هزاران ردیف خالیِ قالب‌بندی‌شده
        self.assertEqual(xlsx.read_rows(self.sheet("<row><c r='A1'><v>1</v></c></row>" + "<row><c r='A2' s='1'/></row>" * 30000)), [["1"]])
        for broken in ("<row><c>", "<row>" + "<c/>" * 60000 + "</row>"):
            with self.assertRaises(xlsx.XlsxError):
                xlsx.read_rows(self.sheet(broken))
        self.assertEqual([excel_import.to_toman(v) for v in ("1e900000000", "NaN", "۳٬۰۰۰", "", "-20")], [0, 0, 300, 0, -2])
        self.assertEqual([excel_import.number(v) for v in ("1e-900000000", "Infinity", "۲.۵")], [0, 0, Decimal("2.5")])

    def test_strange_addresses_do_not_crash(self):
        self.client.force_login(self.user)
        done = self.job(status=Visit.STATUS_DELIVERED)
        for path in ("/search/?q=" + "9" * 5000, "/appointments/?d=0001-01-01", "/appointments/?d=9999-12-31", "/evening/?d=0001-01-01"):
            self.assertEqual(self.client.get(path).status_code, 200, path[:40])
        self.assertEqual(self.client.post(reverse("crm:job_comeback", args=[done.pk]), {"km": "9" * 5000}).status_code, 302)
        self.assertIsNone(done.comebacks.get().km)

    def test_uploads_stop_before_the_disk_is_full(self):
        import collections

        from . import photos, tenancy

        usage = collections.namedtuple("usage", "total used free")
        upload = lambda: SimpleUploadedFile("a.png", PNG)
        self.assertEqual(photos.read_image(upload())[1], "png")
        with mock.patch.object(photos.shutil, "disk_usage", return_value=usage(10 ** 11, 10 ** 11, 10 ** 8)):
            self.assertEqual(photos.read_image(upload()), (None, None))
        with mock.patch.object(tenancy, "current", return_value=tenancy.DEMO), mock.patch.object(photos, "DEMO_MAX", 0):
            self.assertEqual(photos.read_image(upload()), (None, None))
