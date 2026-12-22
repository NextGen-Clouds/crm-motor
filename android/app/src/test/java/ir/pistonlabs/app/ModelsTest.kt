package ir.pistonlabs.app

import ir.pistonlabs.app.data.Catalog
import ir.pistonlabs.app.data.CustomerBrief
import ir.pistonlabs.app.data.CustomerDetail
import ir.pistonlabs.app.data.CustomerRow
import ir.pistonlabs.app.data.Dashboard
import ir.pistonlabs.app.data.counts
import ir.pistonlabs.app.data.Due
import ir.pistonlabs.app.data.Evening
import ir.pistonlabs.app.data.Pack
import ir.pistonlabs.app.data.Scanned
import ir.pistonlabs.app.data.ServiceItem
import ir.pistonlabs.app.ui.screens.workTotal
import ir.pistonlabs.app.data.Job
import ir.pistonlabs.app.data.JobBrief
import ir.pistonlabs.app.data.Lookup
import ir.pistonlabs.app.data.Me
import ir.pistonlabs.app.data.Page
import ir.pistonlabs.app.data.Parts
import ir.pistonlabs.app.data.SearchResult
import ir.pistonlabs.app.data.json
import ir.pistonlabs.app.work.Work
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Calendar

/** هر پاسخ واقعی سرور باید بدون خطا به مدل‌های اپ تبدیل شود (قرارداد docs/API.md) */
class ModelsTest {
    private inline fun <reified T> parse(name: String): T = json.decodeFromString(Fixtures.read(name))

    @Test
    fun everyFixtureParses() {
        val me = parse<Me>("me")
        assertEquals("demo.pistonlabs.ir", me.shop.host)
        val d = parse<Dashboard>("dashboard")
        assertTrue(d.openJobs.isNotEmpty())
        val cat = parse<Catalog>("catalog")
        assertTrue(cat.bikes.isNotEmpty() && cat.services.isNotEmpty() && cat.checks.isNotEmpty())
        assertTrue(parse<Page<JobBrief>>("jobs").results.isNotEmpty())
        assertTrue(parse<Page<JobBrief>>("jobs_delivered").results.isNotEmpty())
        assertTrue(parse<Page<CustomerRow>>("customers").results.isNotEmpty())
        assertTrue(parse<CustomerDetail>("customer").jobs.isNotEmpty())
        parse<Due>("due")
        parse<SearchResult>("search")
        assertTrue(parse<Lookup>("lookup").found)
        assertTrue(parse<Parts>("parts").results.isNotEmpty())
    }

    @Test
    fun jobCard() {
        val j = parse<Job>("job")
        assertEquals("ready", j.status)
        assertEquals(j.laborTotal + j.partsTotal - j.discount, j.grandTotal)
        assertEquals(j.grandTotal - j.payments.sumOf { it.amount }, j.balance)
        assertTrue(j.checklist.all { it.label.isNotBlank() })
        assertTrue(j.lines.any { it.kind == "part" })
        assertTrue("cancelled" in j.can.status)
    }

    @Test
    fun formalNameInMessages() {
        val c = CustomerBrief(id = 1, name = "علی جعفری", title = "آقا", phone = "09120000000")
        assertEquals("آقای علی جعفری", c.formal)
        assertEquals("خانم مریم احمدی", c.copy(name = "مریم احمدی", title = "خانم").formal)
        assertEquals("علی جعفری", c.copy(title = "").formal)
        assertEquals("مشتری گرامی", c.copy(name = "").formal)
    }

    @Test
    fun workerRoleHidesMoney() {
        val me = parse<Me>("me_worker")
        assertEquals("worker", me.user.role)
        assertFalse(me.user.perms.prices)
        assertFalse(me.user.perms.customers)
        assertTrue(me.user.perms.parts)
        assertEquals("علی", me.user.technician?.name)
        // سرور قدیمی که perms نمی‌فرستد: همه باز (مثل ۱.۱)
        assertTrue(parse<Me>("me").user.perms.prices)
        val j = parse<Job>("job_worker")
        assertFalse(j.can.prices)
        assertEquals(null, j.total)
        assertEquals(0L, j.grandTotal)   // null → پیش‌فرض، نه خطا
        assertTrue(j.lines.all { it.amount == 0L })
        assertEquals("مشتری".takeIf { j.customer.name.isBlank() } ?: j.customer.name, j.customer.display)
        val d = parse<Dashboard>("dashboard_worker")
        assertEquals(null, d.stats)
        assertEquals(d.openJobs.size, d.counts.openJobs)
        assertEquals(1, d.counts.readyJobs)
    }

    @Test
    fun packsBookingVoiceAndScan() {
        val d = parse<Dashboard>("dashboard")
        val r = d.requests.first()
        assertTrue(r.display.startsWith("آقای ") && r.time.isNotBlank() && r.date != null)
        assertTrue(d.leftBehind.first().days >= 3)
        val cat = parse<Catalog>("catalog")
        assertTrue(cat.packages.all { it.price!! > 0 && it.serviceIds.isNotEmpty() })
        val j = parse<Job>("job")
        assertTrue(j.voices.all { it.seconds > 0 && it.url.startsWith("/api/v1/voices/") })
        assertTrue(parse<Lookup>("lookup").bikes.first().last!!.text.isNotBlank())
        assertEquals(1, parse<Lookup>("lookup_plate").plates.size)
        val s = parse<Scanned>("scan_bike")
        assertEquals("bike", s.type)
        assertTrue(s.bike!!.id == s.id && s.customer!!.phone.length == 11)
        assertTrue(parse<Evening>("evening").text.contains("صندوق"))
        // تعمیرکار: پکیج بدون قیمت
        assertTrue(parse<Catalog>("catalog_worker").packages.all { it.price == null })
    }

    @Test
    fun packageAndServiceCountedOnce() {
        val cat = Catalog(services = listOf(ServiceItem(1, "روغن", 200), ServiceItem(2, "ترمز", 300)),
            packages = listOf(Pack(9, "کامل", price = 700, serviceIds = listOf(1)), Pack(8, "کامل‌تر", price = 900, serviceIds = listOf(1, 2))))
        assertEquals(500L, workTotal(cat, listOf(1, 2), emptyList()))
        assertEquals(700L, workTotal(cat, listOf(1), listOf(9)))            // روغن دو بار حساب نمی‌شود
        assertEquals(700L + 900 - 200, workTotal(cat, emptyList(), listOf(9, 8)))
    }

    @Test
    fun eveningOnlyAtNight() {
        fun at(h: Int) = Calendar.getInstance().apply { set(2026, 11, 21, h, 5, 0) }
        assertTrue(Work.isEvening(at(21)))
        assertFalse(Work.isEvening(at(8)))   // گوشی شب خاموش بوده: صبح اعلان شب نمی‌آید
    }

    @Test
    fun morningSummary() {
        val d = parse<Dashboard>("dashboard")
        val text = Work.morningText(d)
        if (d.counts.pending + d.counts.readyJobs + d.appointments.size + d.openJobs.count { it.late } > 0) {
            assertTrue(text!!.startsWith("امروز: "))
        }
        val nine = Calendar.getInstance().apply { set(2026, 11, 21, 8, 30, 0); set(Calendar.MILLISECOND, 0) }
        assertEquals(30 * 60 * 1000L, Work.untilNext(9, nine))
        val late = Calendar.getInstance().apply { set(2026, 11, 21, 10, 0, 0); set(Calendar.MILLISECOND, 0) }
        assertEquals(23 * 3600 * 1000L, Work.untilNext(9, late))
    }
}
