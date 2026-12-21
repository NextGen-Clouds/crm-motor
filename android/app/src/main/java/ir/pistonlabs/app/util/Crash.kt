package ir.pistonlabs.app.util

import android.content.Context
import android.os.Build
import ir.pistonlabs.app.BuildConfig
import ir.pistonlabs.app.data.Api
import ir.pistonlabs.app.data.json
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File

/**
 * اگر برنامه بسته شد، ردّ خطا روی گوشی نوشته می‌شود و دفعه بعد به پنل پیستون (پنل ← اپ) می‌رود.
 * فقط نسخه، مدل گوشی و ردّ خطا؛ هیچ اطلاعات مشتری یا رمزی فرستاده نمی‌شود.
 */
object Crash {
    @Volatile var host: String = ""

    private fun dir(context: Context) = File(context.filesDir, "crash").apply { mkdirs() }

    fun install(context: Context) {
        val app = context.applicationContext
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, error ->
            runCatching { save(app, error) }
            previous?.uncaughtException(thread, error)
        }
    }

    fun save(context: Context, error: Throwable) {
        val report = buildJsonObject {
            put("version", BuildConfig.VERSION_NAME)
            put("android", Build.VERSION.RELEASE ?: "")
            put("device", "${Build.MANUFACTURER} ${Build.MODEL}".trim().take(60))
            put("shop", host)
            put("at", java.text.SimpleDateFormat("yyyy-MM-dd HH:mm", java.util.Locale.US).format(java.util.Date()))
            put("trace", error.stackTraceToString().take(6000))
        }
        val files = dir(context).listFiles().orEmpty()
        if (files.size >= 5) files.minByOrNull { it.lastModified() }?.delete()
        File(dir(context), "${System.currentTimeMillis()}.json").writeText(report.toString())
    }

    /** گزارش‌های مانده را می‌فرستد (موقع باز شدن برنامه) */
    suspend fun sendPending(context: Context, api: Api) = withContext(Dispatchers.IO) {
        for (f in dir(context).listFiles().orEmpty().sortedBy { it.name }) {
            val report = runCatching { json.decodeFromString(JsonObject.serializer(), f.readText()) }.getOrNull()
            if (report == null) { f.delete(); continue }
            if (runCatching { api.reportCrash(report) }.isSuccess) f.delete() else break
        }
    }
}
