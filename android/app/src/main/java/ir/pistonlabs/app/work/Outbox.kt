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
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.MainActivity
import ir.pistonlabs.app.PistonApp
import ir.pistonlabs.app.R
import ir.pistonlabs.app.data.ApiException
import ir.pistonlabs.app.util.Fa
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.TimeUnit

/** ارسال پذیرش‌هایی که بدون اینترنت ثبت شده‌اند، به ترتیب، وقتی اینترنت آمد */
object Outbox {
    private const val WORK = "outbox"
    private val lock = Mutex()

    data class Result(val sent: Int, val offline: Boolean, val left: Int)

    fun schedule(context: Context) {
        val request = OneTimeWorkRequestBuilder<OutboxWorker>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .build()
        runCatching { WorkManager.getInstance(context).enqueueUniqueWork(WORK, ExistingWorkPolicy.APPEND_OR_REPLACE, request) }
    }

    suspend fun flush(context: Context, c: Container): Result = lock.withLock {
        c.offline.refresh()
        var sent = 0
        for (start in c.offline.queue.value) {
            if (start.blocked) continue
            var item = start
            if (item.jobId == null) {
                val r = try {
                    c.api.intake(item.fields)
                } catch (e: ApiException) {
                    when {
                        e.isOffline || e.isAuth -> return Result(sent, e.isOffline, c.offline.queue.value.size)
                        e.isExpired -> {
                            c.offline.update(item.copy(error = "اشتراک تمام شده؛ بعد از تمدید خودش ثبت می‌شود."))
                            return Result(sent, false, c.offline.queue.value.size)
                        }
                        e.status >= 500 || e.status == 429 -> {
                            c.offline.update(item.copy(error = "سرور الان جواب نداد؛ دوباره امتحان می‌شود."))
                            return Result(sent, true, c.offline.queue.value.size)
                        }
                        // اطلاعات ناقص یا نادرست: با تکرار درست نمی‌شود
                        else -> {
                            c.offline.update(item.copy(error = e.message, blocked = true)); continue
                        }
                    }
                }
                item = item.copy(jobId = r.job.id, error = "")
                c.offline.update(item)
                notify(context, item.id.hashCode(), "پذیرش ثبت شد: کار #${Fa.digits(r.job.no)}",
                    item.title.ifBlank { "پذیرشی که بدون اینترنت ثبت کرده بودید" }, "piston://job/${r.job.id}")
            }
            // عکس‌ها؛ اگر وسطش اینترنت رفت، بقیه دفعه بعد
            val left = item.photos.toMutableList()
            for (name in item.photos) {
                val bytes = c.offline.photo(name)
                if (bytes != null) {
                    try {
                        c.api.uploadPhoto(item.jobId!!, "before", bytes)
                    } catch (e: ApiException) {
                        if (e.isOffline || e.status >= 500) {
                            c.offline.update(item.copy(photos = left))
                            return Result(sent + 1, true, c.offline.queue.value.size)
                        }
                    }
                }
                left.remove(name)
            }
            c.offline.remove(item)
            sent++
        }
        Result(sent, false, c.offline.queue.value.size)
    }

    private fun notify(context: Context, id: Int, title: String, text: String, link: String) {
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS)
            != PackageManager.PERMISSION_GRANTED) return
        val open = PendingIntent.getActivity(context, id,
            Intent(context, MainActivity::class.java).setAction(Intent.ACTION_VIEW).setData(Uri.parse(link)),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val n = NotificationCompat.Builder(context, Work.EVENTS)
            .setSmallIcon(R.drawable.ic_stat_piston).setColor(0xFFEA580C.toInt())
            .setContentTitle(title).setContentText(text).setContentIntent(open).setAutoCancel(true).build()
        runCatching { NotificationManagerCompat.from(context).notify(id, n) }
    }
}

class OutboxWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val c = (applicationContext as PistonApp).container
        if (c.session.current() == null) return Result.success()
        val r = Outbox.flush(applicationContext, c)
        return if (r.offline && r.left > 0) Result.retry() else Result.success()
    }
}
