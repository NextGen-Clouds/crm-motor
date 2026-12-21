package ir.pistonlabs.app.data

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject
import java.io.File
import java.security.MessageDigest

/** پذیرشی که بدون اینترنت ثبت شده و منتظر ارسال است */
@Serializable
data class QueuedIntake(
    val id: String,                    // همان submission_id؛ ارسال دوباره کار تکراری نمی‌سازد
    val createdAt: Long,
    val fields: JsonObject,
    val photos: List<String> = emptyList(),
    val title: String = "",            // «علی رضایی · Honda CG 125» برای فهرست
    val error: String = "",            // اگر سرور قبول نکرد، پیامش
    val blocked: Boolean = false,      // خطایی که با تکرار درست نمی‌شود (باید حذف یا اصلاح شود)
    val jobId: Int? = null,            // کار ساخته شد ولی هنوز عکس‌هایش مانده
)

/**
 * داده بدون اینترنت، جدا برای هر حساب (تعمیرگاه + کاربر) در پوشه خصوصی برنامه:
 * - cache/: آخرین پاسخ صفحه‌ها (کارها، کارت کار، مشتری‌ها، …) برای دیدن بدون اینترنت
 * - queue/: پذیرش‌های ثبت‌شده بدون اینترنت + عکس‌هایشان
 * با خروج از حساب همه پاک می‌شود. پول (بیعانه، دریافت، سرویس سریع) هرگز این‌جا ثبت نمی‌شود.
 */
class OfflineStore(context: Context, private val accountOf: suspend () -> Account?) {
    private val root = File(context.filesDir, "offline")

    private val _queue = MutableStateFlow<List<QueuedIntake>>(emptyList())
    val queue: StateFlow<List<QueuedIntake>> = _queue

    /** پوشه حساب فعلی؛ داده هر حساب جداست و حساب‌ها هیچ‌وقت داده هم را نمی‌بینند */
    private suspend fun dir(name: String): File? {
        val account = accountOf() ?: return null
        return File(File(root, sha("${account.host}|${account.userName}")), name).apply { mkdirs() }
    }

    /** صف را از روی فایل‌ها تازه می‌کند (شروع برنامه، عوض شدن حساب) */
    suspend fun refresh() = withContext(Dispatchers.IO) { _queue.value = readQueue() }

    // ---------- کش صفحه‌ها ----------

    suspend fun save(key: String, json: String) = withContext(Dispatchers.IO) {
        val d = dir("cache") ?: return@withContext
        runCatching {
            val tmp = File(d, ".${safe(key)}.tmp")
            tmp.writeText(json)
            tmp.renameTo(File(d, "${safe(key)}.json"))
            trim(d, keep = 250)
        }
    }

    suspend fun load(key: String): String? = withContext(Dispatchers.IO) {
        val f = File(dir("cache") ?: return@withContext null, "${safe(key)}.json")
        if (f.isFile) runCatching { f.readText() }.getOrNull() else null
    }

    // ---------- صف پذیرش ----------

    private suspend fun readQueue(): List<QueuedIntake> {
        val d = dir("queue") ?: return emptyList()
        return d.listFiles { f -> f.name.endsWith(".json") }.orEmpty().mapNotNull { f ->
            runCatching { json.decodeFromString(QueuedIntake.serializer(), f.readText()) }.getOrNull()
        }.sortedBy { it.createdAt }
    }

    suspend fun enqueue(item: QueuedIntake, photos: List<ByteArray>) = withContext(Dispatchers.IO) {
        val d = dir("queue") ?: error("no account")
        val names = photos.mapIndexed { i, bytes ->
            "${item.id}-$i.jpg".also { File(d, it).writeBytes(bytes) }
        }
        write(d, item.copy(photos = names))
        _queue.value = readQueue()
    }

    suspend fun update(item: QueuedIntake) = withContext(Dispatchers.IO) {
        val d = dir("queue") ?: return@withContext
        if (File(d, "${item.id}.json").isFile) write(d, item)
        _queue.value = readQueue()
    }

    suspend fun photo(name: String): ByteArray? = withContext(Dispatchers.IO) {
        val f = File(dir("queue") ?: return@withContext null, name)
        if (f.isFile) f.readBytes() else null
    }

    suspend fun remove(item: QueuedIntake) = withContext(Dispatchers.IO) {
        val d = dir("queue") ?: return@withContext
        item.photos.forEach { File(d, it).delete() }
        File(d, "${item.id}.json").delete()
        _queue.value = readQueue()
    }

    /** خروج از حساب: همه داده بدون اینترنت همه حساب‌های این گوشی پاک می‌شود */
    suspend fun clearAll() = withContext(Dispatchers.IO) {
        root.deleteRecursively()
        _queue.value = emptyList()
    }

    private fun write(d: File, item: QueuedIntake) {
        val tmp = File(d, ".${item.id}.tmp")
        tmp.writeText(json.encodeToString(QueuedIntake.serializer(), item))
        tmp.renameTo(File(d, "${item.id}.json"))
    }

    private fun trim(d: File, keep: Int) {
        val files = d.listFiles { f -> f.name.endsWith(".json") }.orEmpty()
        if (files.size > keep) files.sortedBy { it.lastModified() }.take(files.size - keep).forEach { it.delete() }
    }

    private fun safe(key: String) = key.replace(Regex("[^A-Za-z0-9_-]"), "_").take(80)

    private fun sha(text: String) =
        MessageDigest.getInstance("SHA-256").digest(text.toByteArray()).joinToString("") { "%02x".format(it) }.take(24)
}

object Offline {
    /** «2026-12-21T10:15:00+03:30» برای علامت «ثبت بدون اینترنت» در سرور */
    fun isoNow(): String = java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", java.util.Locale.US).format(java.util.Date())
}
