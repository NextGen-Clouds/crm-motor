package ir.pistonlabs.app

import androidx.test.core.app.ApplicationProvider
import ir.pistonlabs.app.data.Api
import ir.pistonlabs.app.data.Session
import ir.pistonlabs.app.util.Updater
import ir.pistonlabs.app.util.Vendor
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.RecordedRequest
import okio.Buffer
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.io.File
import java.security.MessageDigest

/** با هر ورود و باز شدن: نسخه سرور تازه‌تر است؟ دانلود، بررسی فایل، نصب */
@RunWith(RobolectricTestRunner::class)
class UpdaterTest {
    private val app = ApplicationProvider.getApplicationContext<android.app.Application>()
    private val server = MockWebServer()
    private val file = ByteArray(200_000) { (it % 251).toByte() }
    private var code = 7
    private var minApp = 1
    private var sent = file
    private var inside: Pair<String, Long>? = app.packageName to 7L
    private var downloads = 0
    private var tokens = 0
    private lateinit var updater: Updater

    private fun sha(data: ByteArray) = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }

    @Before
    fun setUp() {
        File(app.cacheDir, "update").deleteRecursively()
        // FileProvider پوشه‌ها را در کل پردازش نگه می‌دارد، ولی Robolectric برای هر تست پوشه تازه می‌سازد
        androidx.core.content.FileProvider::class.java.getDeclaredField("sCache").apply { isAccessible = true }
            .let { (it.get(null) as MutableMap<*, *>).clear() }
        server.dispatcher = object : Dispatcher() {
            override fun dispatch(request: RecordedRequest): MockResponse {
                if (request.getHeader("Authorization") != null) tokens++
                return when (request.path) {
                    "/api/v1/app/" -> MockResponse().setBody(
                        """{"version_code":$code,"version_name":"1.5.0","notes":"تازه‌ها","url":"/app/piston.apk","min_app":$minApp,
                            "size":${file.size},"sha256":"${sha(file)}"}""")
                    "/app/piston.apk" -> { downloads++; MockResponse().setBody(Buffer().write(sent)) }
                    else -> MockResponse().setResponseCode(404)
                }
            }
        }
        server.start()
        updater = Updater(app, Api(Session(app), baseOverride = server.url("/api/v1/")), installed = 6, inspect = { inside })
    }

    @After fun tearDown() = server.shutdown()

    @Test
    fun asksAgainAtEveryLoginUntilUpdated() = runBlocking {
        assertTrue(updater.check())
        assertTrue(updater.open.value)
        assertEquals("1.5.0", updater.release.value?.versionName)
        updater.later()
        assertFalse(updater.open.value)
        updater.check() // ورود بعدی
        assertTrue(updater.open.value)
        code = 6 // همین نسخه
        updater.check()
        assertFalse(updater.open.value)
        assertNull(updater.release.value)
        code = 3 // نسخه سرور قدیمی‌تر است؛ برگشت به عقب نداریم
        updater.check()
        assertNull(updater.release.value)
    }

    @Test
    fun oldVersionThatNoLongerWorksCannotPostpone() = runBlocking {
        minApp = 7
        updater.check()
        updater.later()
        assertTrue(updater.forced && updater.open.value)
    }

    @Test
    fun offlineIsSilent() = runBlocking {
        server.shutdown()
        assertFalse(updater.check())
        assertFalse(updater.open.value)
    }

    @Test
    fun downloadsOnceAndChecksTheFile() = runBlocking {
        updater.check()
        updater.download()
        val ready = updater.step.value as Updater.Step.Ready
        assertArrayEquals(file, ready.file.readBytes())
        updater.download() // بعد از دادن اجازه نصب: دوباره دانلود نمی‌شود
        assertEquals(1, downloads)
        assertEquals("کلید حساب هیچ‌وقت همراه این درخواست‌ها نمی‌رود", 0, tokens)
        val intent = updater.installIntent(ready.file)
        assertEquals("application/vnd.android.package-archive", intent.type)
        assertEquals("content", intent.data?.scheme)
    }

    @Test
    fun refusesBrokenOrForeignFiles() = runBlocking {
        updater.check()
        sent = file.copyOf().also { it[1000] = 0 } // همان اندازه، محتوای دیگر
        updater.download()
        assertTrue(updater.step.value is Updater.Step.Failed)
        sent = file.copyOf(1000) // ناقص
        updater.download()
        assertTrue(updater.step.value is Updater.Step.Failed)
        sent = file
        inside = "com.other.app" to 7L
        updater.download()
        assertTrue(updater.step.value is Updater.Step.Failed)
        inside = app.packageName to 6L // شماره روی سایت با خود فایل نمی‌خواند
        updater.download()
        assertTrue(updater.step.value is Updater.Step.Failed)
        assertFalse(File(app.cacheDir, "update/piston-7.apk").exists())
        inside = app.packageName to 7L
        updater.download()
        assertTrue(updater.step.value is Updater.Step.Ready)
    }

    @Test
    fun phoneBrands() {
        assertEquals(Vendor.XIAOMI, Vendor.of("Xiaomi", "POCO"))
        assertEquals(Vendor.SAMSUNG, Vendor.of("samsung", "samsung"))
        assertNull(Vendor.of("Google", "google"))
    }
}
