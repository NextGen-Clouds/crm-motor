package ir.pistonlabs.app

import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Jalali
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class FaTest {
    @Test
    fun digitsAndMoney() {
        assertEquals("۱۲۳۴", Fa.digits(1234))
        assertEquals("۱٬۲۵۰٬۰۰۰", Fa.money(1_250_000L))
        assertEquals("1250000", Fa.en("۱٬۲۵۰٬۰۰۰").filter { it.isDigit() })
        assertEquals(1_250_000L, Fa.parseLong("۱٬۲۵۰٬۰۰۰"))
        assertEquals(98L, Fa.parseLong("٩٨"))   // ارقام عربی هم
        assertNull(Fa.parseLong(""))
    }

    @Test
    fun phone() {
        assertEquals("09121234567", Fa.phone("۰۹۱۲ ۱۲۳ ۴۵۶۷"))
        assertEquals("09121234567", Fa.phone("+989121234567"))
        assertNull(Fa.phone("0912"))
    }

    @Test
    fun jalali() {
        val j = Jalali.fromGregorian(2026, 12, 21)
        assertEquals(1405, j.year); assertEquals(9, j.month); assertEquals(30, j.day)
        val n = Jalali.fromGregorian(2026, 3, 21)   // نوروز ۱۴۰۵
        assertEquals(1405, n.year); assertEquals(1, n.month); assertEquals(1, n.day)
        assertEquals(Triple(2026, 12, 22), Jalali.toGregorian(1405, 10, 1))
        // سال کبیسه: ۳۰ اسفند ۱۴۰۳
        assertEquals(Triple(2025, 3, 20), Jalali.toGregorian(1403, 12, 30))
        assertEquals("۳۰ آذر ۱۴۰۵", Jalali.pretty("1405/09/30"))
    }
}
