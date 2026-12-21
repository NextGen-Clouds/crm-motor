package ir.pistonlabs.app.util

import java.util.Calendar

/** ارقام، مبلغ و تاریخ شمسی. فونت برنامه ارقام فارسی دارد؛ این‌جا برای متن‌هایی است که بیرون می‌روند (پیامک، اشتراک). */
object Fa {
    private const val FA = "۰۱۲۳۴۵۶۷۸۹"
    private const val AR = "٠١٢٣٤٥٦٧٨٩"

    fun digits(text: Any?): String = (text?.toString() ?: "").map { c ->
        if (c in '0'..'9') FA[c - '0'] else c
    }.joinToString("")

    /** «۱۲۳۴» یا «١٢٣» → «1234» برای فرستادن به سرور */
    fun en(text: String): String = text.map { c ->
        when (c) {
            in FA -> '0' + FA.indexOf(c)
            in AR -> '0' + AR.indexOf(c)
            else -> c
        }
    }.joinToString("")

    /** 12500000 → «۱۲٬۵۰۰٬۰۰۰» */
    fun money(value: Long?): String {
        if (value == null) return ""
        val abs = kotlin.math.abs(value)
        val grouped = abs.toString().reversed().chunked(3).joinToString("٬").reversed()
        return (if (value < 0) "−" else "") + digits(grouped)
    }

    fun money(value: Int?): String = money(value?.toLong())

    /** «۱۲ میلیون»، «۸۵۰ هزار» برای جاهای کوچک */
    fun shortMoney(value: Long): String {
        val abs = kotlin.math.abs(value)
        val text = when {
            abs >= 1_000_000_000 -> trim(abs / 1_000_000_000.0) + " میلیارد"
            abs >= 1_000_000 -> trim(abs / 1_000_000.0) + " میلیون"
            abs >= 1_000 -> trim(abs / 1_000.0) + " هزار"
            else -> abs.toString()
        }
        return (if (value < 0) "−" else "") + digits(text)
    }

    private fun trim(v: Double): String {
        val rounded = Math.round(v * 10) / 10.0
        return if (rounded % 1.0 == 0.0) rounded.toLong().toString() else rounded.toString().replace(".", "٫")
    }

    /** ورودی کاربر (با ارقام فارسی و جداکننده) → عدد */
    fun parseLong(text: String): Long? = en(text).filter { it.isDigit() }.takeIf { it.isNotEmpty() && it.length <= 15 }?.toLong()

    /** شماره موبایل ایران به شکل 09xxxxxxxxx یا null */
    fun phone(text: String): String? {
        var d = en(text).filter { it.isDigit() }
        if (d.startsWith("0098")) d = "0" + d.drop(4)
        else if (d.startsWith("98") && d.length == 12) d = "0" + d.drop(2)
        else if (d.startsWith("9") && d.length == 10) d = "0$d"
        return d.takeIf { it.length == 11 && it.startsWith("09") }
    }
}

/** تبدیل میلادی ↔ شمسی (الگوریتم استاندارد jalaali) */
object Jalali {
    data class JDate(val year: Int, val month: Int, val day: Int) {
        override fun toString() = Fa.digits("%04d/%02d/%02d".format(year, month, day))
    }

    val MONTHS = listOf("فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند")
    val WEEKDAYS = listOf("یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه") // Calendar.SUNDAY=1

    private fun div(a: Int, b: Int) = a / b
    private fun mod(a: Int, b: Int) = a - (a / b) * b

    private val breaks = intArrayOf(-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178)

    private data class Cal(val leap: Int, val gy: Int, val march: Int)

    private fun jalCal(jy: Int): Cal {
        val gy = jy + 621
        var leapJ = -14
        var jp = breaks[0]
        var jump = 0
        for (i in 1 until breaks.size) {
            val jm = breaks[i]
            jump = jm - jp
            if (jy < jm) break
            leapJ += div(jump, 33) * 8 + div(mod(jump, 33), 4)
            jp = jm
        }
        var n = jy - jp
        leapJ += div(n, 33) * 8 + div(mod(n, 33) + 3, 4)
        if (mod(jump, 33) == 4 && jump - n == 4) leapJ += 1
        val leapG = div(gy, 4) - div((div(gy, 100) + 1) * 3, 4) - 150
        val march = 20 + leapJ - leapG
        if (jump - n < 6) n = n - jump + div(jump + 4, 33) * 33
        var leap = mod(mod(n + 1, 33) - 1, 4)
        if (leap == -1) leap = 4
        return Cal(leap, gy, march)
    }

    private fun g2d(gy: Int, gm: Int, gd: Int): Int {
        var d = div((gy + div(gm - 8, 6) + 100100) * 1461, 4) + div(153 * mod(gm + 9, 12) + 2, 5) + gd - 34840408
        d = d - div(div(gy + 100100 + div(gm - 8, 6), 100) * 3, 4) + 752
        return d
    }

    private fun d2g(jdn: Int): Triple<Int, Int, Int> {
        var j = 4 * jdn + 139361631
        j = j + div(div(4 * jdn + 183187720, 146097) * 3, 4) * 4 - 3908
        val i = div(mod(j, 1461), 4) * 5 + 308
        val gd = div(mod(i, 153), 5) + 1
        val gm = mod(div(i, 153), 12) + 1
        val gy = div(j, 1461) - 100100 + div(8 - gm, 6)
        return Triple(gy, gm, gd)
    }

    private fun j2d(jy: Int, jm: Int, jd: Int): Int {
        val r = jalCal(jy)
        return g2d(r.gy, 3, r.march) + (jm - 1) * 31 - div(jm, 7) * (jm - 7) + jd - 1
    }

    private fun d2j(jdn: Int): JDate {
        val gy = d2g(jdn).first
        var jy = gy - 621
        val r = jalCal(jy)
        val jdn1f = g2d(gy, 3, r.march)
        var k = jdn - jdn1f
        if (k >= 0) {
            if (k <= 185) return JDate(jy, 1 + div(k, 31), mod(k, 31) + 1)
            k -= 186
        } else {
            jy -= 1
            k += 179
            if (r.leap == 1) k += 1
        }
        return JDate(jy, 7 + div(k, 30), mod(k, 30) + 1)
    }

    fun fromGregorian(y: Int, m: Int, d: Int): JDate = d2j(g2d(y, m, d))

    fun toGregorian(jy: Int, jm: Int, jd: Int): Triple<Int, Int, Int> = d2g(j2d(jy, jm, jd))

    fun today(): JDate = fromCalendar(Calendar.getInstance())

    fun fromCalendar(c: Calendar) = fromGregorian(c.get(Calendar.YEAR), c.get(Calendar.MONTH) + 1, c.get(Calendar.DAY_OF_MONTH))

    /** چند روز بعد از امروز، به شمسی */
    fun daysFromToday(days: Int): JDate {
        val c = Calendar.getInstance()
        c.add(Calendar.DAY_OF_YEAR, days)
        return fromCalendar(c)
    }

    fun weekday(days: Int = 0): String {
        val c = Calendar.getInstance()
        c.add(Calendar.DAY_OF_YEAR, days)
        return WEEKDAYS[c.get(Calendar.DAY_OF_WEEK) - 1]
    }

    /** «یکشنبه ۳۰ آذر» */
    fun longLabel(days: Int = 0): String {
        val j = daysFromToday(days)
        return "${weekday(days)} ${Fa.digits(j.day)} ${MONTHS[j.month - 1]}"
    }

    /** «۱۴۰۵/۰۹/۳۰» → «۳۰ آذر ۱۴۰۵» */
    fun pretty(fa: String?): String {
        if (fa.isNullOrBlank()) return ""
        val parts = Fa.en(fa).split("/").mapNotNull { it.toIntOrNull() }
        if (parts.size != 3 || parts[1] !in 1..12) return fa
        return "${Fa.digits(parts[2])} ${MONTHS[parts[1] - 1]} ${Fa.digits(parts[0])}"
    }

    /** «امروز»، «دیروز»، «۳ روز پیش» یا تاریخ */
    fun relative(iso: String?, fa: String?): String {
        if (iso.isNullOrBlank()) return fa ?: ""
        val p = iso.take(10).split("-").mapNotNull { it.toIntOrNull() }
        if (p.size != 3) return fa ?: ""
        val then = Calendar.getInstance().apply { clear(); set(p[0], p[1] - 1, p[2]) }
        val now = Calendar.getInstance().apply {
            set(Calendar.HOUR_OF_DAY, 0); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
        }
        val days = ((now.timeInMillis - then.timeInMillis) / 86_400_000L).toInt()
        return when {
            days == 0 -> "امروز"
            days == 1 -> "دیروز"
            days in 2..6 -> Fa.digits(days) + " روز پیش"
            days == -1 -> "فردا"
            else -> pretty(fa)
        }
    }
}
