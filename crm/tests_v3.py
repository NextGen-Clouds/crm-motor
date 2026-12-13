"""تست‌های نسخه ۳: حسابداری، انبار، فروش مستقیم، عکس، رسید، کار پیشنهادی، نوبت و جستجو."""
import datetime
import shutil
import tempfile
from decimal import Decimal
from unittest import mock

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import accounting, services
from .models import (
    Appointment, CashMove, Customer, Expense, ExpenseCategory, JobLine, JobPhoto, Motorcycle, Part,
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
            self.assertContains(public, photo.image.url)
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
        with mock.patch("crm.sms.send_sms", return_value=(True, "")) as send:
            self.client.post(reverse("crm:job_status", args=[visit.pk]), {"status": "ready"})
            self.assertEqual(send.call_count, 1)
            self.assertIn(visit.token.hex, send.call_args[0][1])
            self.client.post(reverse("crm:job_status", args=[visit.pk]), {"status": "ready"})
            self.assertEqual(send.call_count, 1)  # دوباره زدن همان وضعیت، پیامک تکراری نمی‌فرستد
        shop = ShopSettings.load()
        shop.auto_status_sms = False
        shop.save()
        visit2 = self.job()
        with mock.patch("crm.sms.send_sms", return_value=(True, "")) as send:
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
            ("crm:purchase_detail", [invoice.pk]), ("crm:sales", []),
        ]:
            self.assertRedirects(self.client.get(reverse(name, args=args)), reverse("crm:dashboard"), msg_prefix=name)
        # کار روزانه باز است
        for name in ("crm:dashboard", "crm:jobs_board", "crm:sale_new", "crm:parts_list", "crm:debtors", "crm:shopping"):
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
        self.assertContains(self.client.get(reverse("crm:dashboard")), "راه‌اندازی برنامه")
