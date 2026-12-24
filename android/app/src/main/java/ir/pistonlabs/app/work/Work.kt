package ir.pistonlabs.app.work

import android.Manifest
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import ir.pistonlabs.app.MainActivity
import ir.pistonlabs.app.PistonApp
import ir.pistonlabs.app.R
import ir.pistonlabs.app.data.Dashboard
import ir.pistonlabs.app.data.counts
import ir.pistonlabs.app.data.json
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Jalali
import ir.pistonlabs.app.widget.JobsWidget
import kotlinx.coroutines.flow.first
import java.util.Calendar
import java.util.concurrent.TimeUnit

/** کارهای پس‌زمینه: خلاصه صبح (اعلان) و تازه کردن ویجت */
object Work {
    const val CHANNEL = "daily"
    const val EVENTS = "events"
    private const val MORNING = "morning"
    private const val SYNC = "widget-sync"
    private const val WATCH = "events-watch"
    private const val MORNING_HOUR = 9
    private const val EVENING = "evening"
    const val EVENING_HOUR = 21

    private val online = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

    fun schedule(context: Context, morning: Boolean = true) {
        val wm = runCatching { WorkManager.getInstance(context) }.getOrNull() ?: return
        if (morning) {
            val request = PeriodicWorkRequestBuilder<MorningWorker>(1, TimeUnit.DAYS)
                .setInitialDelay(untilNext(MORNING_HOUR), TimeUnit.MILLISECONDS)
                .setConstraints(online)
                .build()
            wm.enqueueUniquePeriodicWork(MORNING, ExistingPeriodicWorkPolicy.KEEP, request)
        } else {
            wm.cancelUniqueWork(MORNING)
        }
        val evening = PeriodicWorkRequestBuilder<EveningWorker>(1, TimeUnit.DAYS)
            .setInitialDelay(untilNext(EVENING_HOUR), TimeUnit.MILLISECONDS)
            .setConstraints(online)
            .build()
        wm.enqueueUniquePeriodicWork(EVENING, ExistingPeriodicWorkPolicy.KEEP, evening)
        val sync = PeriodicWorkRequestBuilder<SyncWorker>(2, TimeUnit.HOURS).setConstraints(online).build()
        wm.enqueueUniquePeriodicWork(SYNC, ExistingPeriodicWorkPolicy.KEEP, sync)
        val watch = PeriodicWorkRequestBuilder<EventsWorker>(15, TimeUnit.MINUTES).setConstraints(online).build()
        wm.enqueueUniquePeriodicWork(WATCH, ExistingPeriodicWorkPolicy.KEEP, watch)
    }

    /** چند میلی‌ثانیه تا ساعت [hour] بعدی */
    fun untilNext(hour: Int, now: Calendar = Calendar.getInstance()): Long {
        val next = (now.clone() as Calendar).apply {
            set(Calendar.HOUR_OF_DAY, hour); set(Calendar.MINUTE, 0); set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
            if (!after(now)) add(Calendar.DAY_OF_YEAR, 1)
        }
        return next.timeInMillis - now.timeInMillis
    }

    fun isEvening(now: Calendar = Calendar.getInstance()): Boolean = now.get(Calendar.HOUR_OF_DAY) >= 19

    /** اعلان آزمایشی از صفحه «اعلان‌ها نمی‌آید؟»؛ false یعنی اجازه اعلان بسته است */
    fun showTest(context: Context): Boolean {
        if (!mayNotify(context) || !NotificationManagerCompat.from(context).areNotificationsEnabled()) return false
        show(context, 3, EVENTS, "پیستون", "اعلان‌ها درست کار می‌کنند ✓", "piston://home", high = true)
        return true
    }

    /** متن اعلان صبح؛ اگر چیزی برای گفتن نیست null */
    fun morningText(d: Dashboard): String? {
        val parts = buildList {
            if (d.counts.pending > 0) add("${Fa.digits(d.counts.pending)} یادآوری سرویس")
            if (d.counts.readyJobs > 0) add("${Fa.digits(d.counts.readyJobs)} موتور آماده تحویل")
            if (d.appointments.isNotEmpty()) add("${Fa.digits(d.appointments.size)} نوبت")
            val late = d.openJobs.count { it.late }
            if (late > 0) add("${Fa.digits(late)} کار دیرشده")
        }
        return if (parts.isEmpty()) null else "امروز: " + parts.joinToString("، ")
    }
}

/** داده خانه را می‌گیرد، ذخیره می‌کند و ویجت را تازه می‌کند */
private suspend fun refresh(context: Context): Dashboard? {
    val c = (context.applicationContext as PistonApp).container
    if (c.session.current() == null) return null
    val raw = runCatching { c.api.dashboardRaw() }.getOrNull() ?: return null
    c.session.cacheDashboard(raw)
    JobsWidget.refresh(context)
    return runCatching { json.decodeFromString(Dashboard.serializer(), raw) }.getOrNull()
}

class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val d = refresh(applicationContext) ?: return Result.success()
        val c = (applicationContext as PistonApp).container
        Outbox.flush(applicationContext, c)
        // کارهای داخل تعمیرگاه برای دیدن بدون اینترنت (فقط فهرست اول و کارت‌های باز)
        runCatching {
            val open = c.api.jobs("open").results
            open.take(25).forEach { runCatching { c.api.job(it.id) } }
        }
        runCatching { c.catalog(refresh = true) }
        if (d.counts.pending > 0) runCatching { c.api.due() }
        return Result.success()
    }
}

/** هر ۱۵ دقیقه: مشتری برآورد را با لینک تأیید کرد، یا نوبت آنلاین خواست؟ (بدون سرویس‌های گوگل) */
class EventsWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val c = (applicationContext as PistonApp).container
        if (c.session.current() == null || !c.session.prefs.first().events) return Result.success()
        val since = c.session.eventsSince()
        val ev = runCatching { c.api.events(since) }.getOrNull() ?: return Result.success()
        // بار اول فقط نقطه شروع را نگه می‌داریم تا خبرهای قدیمی یک‌جا نیاید
        if (since != null) {
            ev.approvals.forEach { a -> notifyApproval(applicationContext, a) }
            ev.requests.forEach { r -> notifyRequest(applicationContext, r) }
        }
        if (ev.now.isNotBlank()) c.session.setEventsSince(ev.now)
        return Result.success()
    }
}

private fun mayNotify(context: Context) = Build.VERSION.SDK_INT < 33 ||
    ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

private fun show(context: Context, id: Int, channel: String, title: String, text: String, link: String, high: Boolean = false) {
    if (!mayNotify(context)) return
    val open = PendingIntent.getActivity(
        context, id, Intent(context, MainActivity::class.java).setAction(Intent.ACTION_VIEW).setData(Uri.parse(link)),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )
    val n = NotificationCompat.Builder(context, channel)
        .setSmallIcon(R.drawable.ic_stat_piston).setColor(0xFFEA580C.toInt())
        .setContentTitle(title).setContentText(text).setStyle(NotificationCompat.BigTextStyle().bigText(text))
        .setPriority(if (high) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT)
        .setContentIntent(open).setAutoCancel(true).build()
    runCatching { NotificationManagerCompat.from(context).notify(id, n) }
}

private fun notifyRequest(context: Context, r: ir.pistonlabs.app.data.Appointment) {
    val whenText = listOf(Jalali.pretty(r.date?.fa), r.time.takeIf { it.isNotBlank() }?.let { "ساعت ${Fa.digits(it)}" })
        .filterNot { it.isNullOrBlank() }.joinToString("، ")
    val what = listOf(r.bike, r.service).filter { it.isNotBlank() }.joinToString(" · ")
    show(context, 20_000_000 + r.id, Work.EVENTS, "📅 درخواست نوبت: ${r.display}",
        listOf(whenText, what, "برای تأیید بزنید").filter { it.isNotBlank() }.joinToString("\n"), "piston://home", high = true)
}

/** ساعت ۹ شب: امروز چند موتور آمد، چقدر دریافت شد، چه کسی بدهکار ماند، صندوق بسته شد یا نه (فقط مدیر) */
class EveningWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val c = (applicationContext as PistonApp).container
        val account = c.session.current() ?: return Result.success()
        if (!account.owner || !c.session.prefs.first().evening) return Result.success()
        // گوشی شب خاموش یا بی‌اینترنت بوده: صبح، «خلاصه شب» معنی ندارد
        if (!Work.isEvening()) return Result.success()
        val s = runCatching { c.api.evening() }.getOrNull() ?: return Result.success()
        if (!s.quiet && s.text.isNotBlank()) show(applicationContext, 2, Work.CHANNEL, "خلاصه امروز ${account.shopName}".trim(), s.text, "piston://evening")
        return Result.success()
    }
}

private fun notifyApproval(context: Context, a: ir.pistonlabs.app.data.Approval) {
    if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS)
        != PackageManager.PERMISSION_GRANTED) return
    val open = PendingIntent.getActivity(
        context, a.id,
        Intent(context, MainActivity::class.java).setAction(Intent.ACTION_VIEW).setData(Uri.parse("piston://job/${a.id}")),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )
    val text = "${a.customer.display} برآورد کار #${Fa.digits(a.no)} (${a.bike.title}) را تأیید کرد؛ کار را شروع کنید."
    val n = NotificationCompat.Builder(context, Work.EVENTS)
        .setSmallIcon(R.drawable.ic_stat_piston).setColor(0xFFEA580C.toInt())
        .setContentTitle("✅ مشتری تأیید کرد")
        .setContentText(text).setStyle(NotificationCompat.BigTextStyle().bigText(text))
        .setPriority(NotificationCompat.PRIORITY_HIGH)
        .setContentIntent(open).setAutoCancel(true).build()
    runCatching { NotificationManagerCompat.from(context).notify(10_000 + a.id, n) }
}

class MorningWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val c = (applicationContext as PistonApp).container
        if (!c.session.prefs.first().notify) return Result.success()
        val d = refresh(applicationContext) ?: return Result.success()
        val text = Work.morningText(d) ?: return Result.success()
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(applicationContext,
                Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return Result.success()
        val link = if (d.counts.pending > 0) "piston://due" else "piston://jobs/ready"
        val open = PendingIntent.getActivity(
            applicationContext, 9,
            Intent(applicationContext, MainActivity::class.java).setAction(Intent.ACTION_VIEW).setData(Uri.parse(link)),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val shop = c.session.current()?.shopName.orEmpty()
        val notification = NotificationCompat.Builder(applicationContext, Work.CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_piston)
            .setColor(0xFFEA580C.toInt())
            .setContentTitle(if (shop.isNotBlank()) "صبح بخیر، $shop" else "صبح بخیر")
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(text))
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        runCatching { NotificationManagerCompat.from(applicationContext).notify(1, notification) }
        return Result.success()
    }
}
