package ir.pistonlabs.app.util

import android.app.ActivityManager
import android.app.NotificationManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.core.app.NotificationManagerCompat
import ir.pistonlabs.app.work.Work

/** چرا اعلان نمی‌آید؟ چیزهایی که خود اندروید می‌گوید، و راهنمای هر برند که قابل پرسیدن نیست. */
data class NotifyHealth(val allowed: Boolean, val battery: Boolean) {
    val ok get() = allowed && battery

    companion object {
        fun read(context: Context): NotifyHealth {
            val nm = context.getSystemService(NotificationManager::class.java)
            val muted = Build.VERSION.SDK_INT >= 26 &&
                nm.getNotificationChannel(Work.EVENTS)?.importance == NotificationManager.IMPORTANCE_NONE
            val power = context.getSystemService(PowerManager::class.java)
            val restricted = Build.VERSION.SDK_INT >= 28 && context.getSystemService(ActivityManager::class.java).isBackgroundRestricted
            return NotifyHealth(
                allowed = NotificationManagerCompat.from(context).areNotificationsEnabled() && !muted,
                battery = power.isIgnoringBatteryOptimizations(context.packageName) && !restricted,
            )
        }

        private fun own(context: Context) = Uri.parse("package:${context.packageName}")

        /** اولین صفحه‌ای که روی این گوشی باز می‌شود */
        private fun openFirst(context: Context, intents: List<Intent>): Boolean = intents.any { intent ->
            runCatching { context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }.isSuccess
        }

        fun openNotifications(context: Context) = openFirst(context, listOfNotNull(
            if (Build.VERSION.SDK_INT >= 26) Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName) else null,
            Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, own(context)),
        ))

        @Suppress("BatteryLife") // برنامه بیرون از گوگل‌پلی است و خبر فوری (تأیید مشتری) بدون این نمی‌رسد
        fun openBattery(context: Context) = openFirst(context, listOf(
            Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, own(context)),
            Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS),
            Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, own(context)),
        ))

        fun openVendor(context: Context, vendor: Vendor) = openFirst(context,
            vendor.screens.map { (pkg, cls) -> Intent().setComponent(ComponentName(pkg, cls)) } +
                Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, own(context)))
    }
}

/** گوشی‌هایی که علاوه بر تنظیم خود اندروید، قفل جدای خودشان را دارند */
enum class Vendor(val label: String, private val makers: List<String>, val steps: List<String>, val screens: List<Pair<String, String>>) {
    XIAOMI("شیائومی، ردمی و پوکو", listOf("xiaomi", "redmi", "poco"),
        listOf("در صفحه‌ای که باز می‌شود، «شروع خودکار» (Autostart) پیستون را روشن کنید.",
            "بعد: نگه داشتن آیکون پیستون ← اطلاعات برنامه ← ذخیره باتری ← «بدون محدودیت»."),
        listOf("com.miui.securitycenter" to "com.miui.permcenter.autostart.AutoStartManagementActivity")),
    SAMSUNG("سامسونگ", listOf("samsung"),
        listOf("تنظیمات ← باتری ← «محدودیت استفاده در پس‌زمینه» ← «برنامه‌هایی که هرگز به خواب نمی‌روند».",
            "با علامت «+» پیستون را به آن فهرست اضافه کنید."),
        listOf("com.samsung.android.lool" to "com.samsung.android.sm.ui.battery.BatteryActivity",
            "com.samsung.android.lool" to "com.samsung.android.sm.battery.ui.BatteryActivity")),
    HUAWEI("هواوی و آنر", listOf("huawei", "honor"),
        listOf("در «راه‌اندازی برنامه» (App launch) پیستون را از حالت خودکار بیرون بیاورید.",
            "هر سه گزینه «اجرای خودکار»، «اجرای ثانویه» و «اجرا در پس‌زمینه» را روشن کنید."),
        listOf("com.huawei.systemmanager" to "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity",
            "com.huawei.systemmanager" to "com.huawei.systemmanager.appcontrol.activity.StartupAppControlActivity")),
    OPPO("اوپو، ریلمی و وان‌پلاس", listOf("oppo", "realme", "oneplus"),
        listOf("«اجرای خودکار» (Auto launch) پیستون را روشن کنید.",
            "اطلاعات برنامه ← مصرف باتری ← «اجازه فعالیت در پس‌زمینه» را روشن کنید."),
        listOf("com.coloros.safecenter" to "com.coloros.safecenter.startupapp.StartupAppListActivity",
            "com.oplus.safecenter" to "com.oplus.safecenter.startupapp.view.StartupAppListActivity")),
    VIVO("ویوو", listOf("vivo", "iqoo"),
        listOf("«شروع خودکار» (Autostart) پیستون را روشن کنید.", "باتری ← «مصرف بالا در پس‌زمینه» را برای پیستون اجازه دهید."),
        listOf("com.vivo.permissionmanager" to "com.vivo.permissionmanager.activity.BgStartUpManagerActivity")),
    TRANSSION("تکنو، اینفینیکس و آیتل", listOf("tecno", "infinix", "itel", "transsion"),
        listOf("در برنامه Phone Master بخش «مدیریت شروع خودکار» (Auto-start) پیستون را روشن کنید."),
        listOf("com.transsion.phonemaster" to "com.cyin.himgr.autostart.AutoStartActivity"));

    companion object {
        fun of(maker: String = Build.MANUFACTURER, brand: String = Build.BRAND): Vendor? =
            entries.firstOrNull { v -> v.makers.any { it.equals(maker, true) || it.equals(brand, true) } }
    }
}
