package ir.pistonlabs.app.util

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.provider.Settings
import androidx.core.content.FileProvider
import androidx.core.content.pm.PackageInfoCompat
import ir.pistonlabs.app.BuildConfig
import ir.pistonlabs.app.data.Api
import ir.pistonlabs.app.data.ApiException
import ir.pistonlabs.app.data.AppRelease
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext
import java.io.File
import java.security.MessageDigest

/**
 * به‌روزرسانی داخل اپ. با هر ورود و هر بار باز شدن، شماره نسخه همین گوشی با نسخه منتشرشده روی سرور مقایسه می‌شود؛ اگر
 * سرور تازه‌تر بود پیام می‌آید، فایل همان‌جا دانلود می‌شود و نصب‌کننده اندروید باز می‌شود.
 *
 * فایل قبل از نصب بررسی می‌شود: اندازه و sha256 همان که سرور گفته، نام بسته و شماره نسخه درست. امضا را خود اندروید
 * می‌سنجد (نسخه‌ای با کلید دیگر روی این نصب نمی‌شود).
 */
class Updater(
    private val context: Context,
    private val api: Api,
    private val installed: Int = BuildConfig.VERSION_CODE,
    private val inspect: (File) -> Pair<String, Long>? = { file ->
        context.packageManager.getPackageArchiveInfo(file.path, 0)?.let { it.packageName to PackageInfoCompat.getLongVersionCode(it) }
    },
) {
    sealed interface Step {
        data object Idle : Step
        data class Downloading(val done: Long, val total: Long) : Step
        data class Ready(val file: File) : Step
        data class Failed(val message: String) : Step
    }

    private val _release = MutableStateFlow<AppRelease?>(null)
    private val _open = MutableStateFlow(false)
    private val _step = MutableStateFlow<Step>(Step.Idle)
    private var checkedAt = 0L
    private val dir get() = File(context.cacheDir, "update")

    /** نسخه تازه‌تر از این گوشی، یا null */
    val release: StateFlow<AppRelease?> = _release

    /** پیام به‌روزرسانی روی صفحه است؟ */
    val open: StateFlow<Boolean> = _open
    val step: StateFlow<Step> = _step

    /** این نسخه دیگر با سرور کار نمی‌کند */
    val forced get() = _release.value?.let { installed < it.minApp } == true

    fun show() { _open.value = _release.value != null }
    fun later() { if (!forced) _open.value = false }

    /** از سرور می‌پرسد؛ بدون اینترنت بی‌صدا رد می‌شود. خروجی: true اگر جواب گرفت. */
    suspend fun check(): Boolean {
        val r = runCatching { api.appRelease() }.getOrNull() ?: return false
        checkedAt = SystemClock.elapsedRealtime()
        if (r.versionCode > installed && r.url.isNotBlank()) {
            if (_release.value?.versionCode != r.versionCode && _step.value !is Step.Downloading) _step.value = Step.Idle
            _release.value = r
            _open.value = true
        } else {
            _release.value = null
            _open.value = false
            withContext(Dispatchers.IO) { dir.deleteRecursively() } // فایل نسخه‌ای که نصب شد
        }
        return true
    }

    /** برنامه ساعت‌ها در پس‌زمینه باز مانده و حالا دوباره جلو آمده */
    suspend fun checkIfOld() {
        if (checkedAt > 0 && SystemClock.elapsedRealtime() - checkedAt > RECHECK) check()
    }

    suspend fun download() {
        val r = _release.value ?: return
        val file = File(dir, "piston-${r.versionCode}.apk")
        val part = File(dir, "part.apk")
        try {
            // دانلود قبلی سالم است (مثلاً اندروید بعد از دادن اجازه، برنامه را بست)
            if (withContext(Dispatchers.IO) { file.exists() && problem(file, r) == null }) {
                _step.value = Step.Ready(file)
                return
            }
            _step.value = Step.Downloading(0, r.size)
            withContext(Dispatchers.IO) { dir.deleteRecursively(); dir.mkdirs() }
            api.downloadApp(r.url, part) { _step.value = Step.Downloading(it, r.size) }
            val problem = withContext(Dispatchers.IO) { problem(part, r) }
            if (problem != null) throw ApiException(-1, "file", problem)
            part.renameTo(file)
            _step.value = Step.Ready(file)
        } catch (e: CancellationException) {
            _step.value = Step.Idle
            throw e
        } catch (e: Exception) {
            _step.value = Step.Failed((e as? ApiException)?.message ?: "دانلود نشد؛ دوباره بزنید.")
        }
    }

    private fun problem(file: File, r: AppRelease): String? {
        val broken = "فایل کامل نرسید؛ دوباره بزنید."
        if (r.size > 0 && file.length() != r.size) return broken
        if (r.sha256.isNotBlank() && !sha256(file).equals(r.sha256, ignoreCase = true)) return broken
        val (name, code) = inspect(file) ?: return broken
        return if (name != context.packageName || code != r.versionCode.toLong()) "این فایل مال این برنامه نیست؛ از سایت دانلود کنید." else null
    }

    private fun sha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val n = input.read(buffer)
                if (n < 0) break
                digest.update(buffer, 0, n)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    /** اندروید ۸ به بالا یک بار برای هر برنامه اجازه «نصب از این منبع» می‌خواهد */
    fun mayInstall() = Build.VERSION.SDK_INT < 26 || context.packageManager.canRequestPackageInstalls()

    fun permissionIntent() = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))

    fun installIntent(file: File): Intent = Intent(Intent.ACTION_VIEW)
        .setDataAndType(FileProvider.getUriForFile(context, context.packageName + ".files", file), "application/vnd.android.package-archive")
        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)

    companion object {
        private const val RECHECK = 3L * 3600 * 1000
    }
}
