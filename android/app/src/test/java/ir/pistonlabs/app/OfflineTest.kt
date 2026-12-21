package ir.pistonlabs.app

import android.app.Application
import androidx.test.core.app.ApplicationProvider
import ir.pistonlabs.app.data.Me
import ir.pistonlabs.app.data.QueuedIntake
import ir.pistonlabs.app.data.Session
import ir.pistonlabs.app.data.json
import ir.pistonlabs.app.work.Outbox
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import ir.pistonlabs.app.data.ApiException

/** کار بدون اینترنت: کش، بازه ۴۸ ساعته، جدا بودن حساب‌ها و صف پذیرش */
@RunWith(RobolectricTestRunner::class)
class OfflineTest {
    private val server = MockWebServer()
    private lateinit var c: Container
    private val app: Application get() = ApplicationProvider.getApplicationContext()

    private fun me(user: String = "demo", status: String = "ok") =
        json.decodeFromString<Me>(Fixtures.read("me")).let {
            it.copy(token = "pst_test", user = it.user.copy(username = user, name = user),
                subscription = ir.pistonlabs.app.data.SubInfo(status = status))
        }

    @Before
    fun setUp() = runBlocking {
        server.start()
        c = Container(app, server.url("/api/v1/"))
        c.session.signIn("demo.pistonlabs.ir", me())
    }

    @After
    fun tearDown() {
        runCatching { server.shutdown() }
        runBlocking { c.offline.clearAll(); c.session.signOut() }
    }

    @Test
    fun cachedPagesWhenOffline() = runBlocking {
        server.enqueue(Fixtures.json("job"))
        assertEquals(45, c.api.job(45).id)
        assertFalse(c.api.showingCached.value)
        server.shutdown()
        val cached = c.api.job(45)
        assertEquals(45, cached.id)
        assertTrue(c.api.showingCached.value)
        // کاری که قبلاً دیده نشده، بدون اینترنت نیست
        try { c.api.job(46); fail() } catch (e: ApiException) { assertTrue(e.isOffline) }
    }

    @Test
    fun noOfflineAfterExpiryOr48Hours() = runBlocking {
        server.enqueue(Fixtures.json("job"))
        c.api.job(45)
        assertTrue(c.session.offlineAllowed())
        assertFalse(c.session.offlineAllowed(now = System.currentTimeMillis() + Session.OFFLINE_WINDOW + 60_000))
        // اشتراک تمام‌شده: هیچ چیز بدون اینترنت
        c.session.updateMe(me(status = "expired"))
        server.shutdown()
        try { c.api.job(45); fail() } catch (e: ApiException) { assertTrue(e.isOffline) }
    }

    @Test
    fun eachAccountSeesOnlyItsOwnQueue() = runBlocking {
        c.offline.enqueue(QueuedIntake("a-1", 1L, buildJsonObject { put("phone", "09120000000") }, title = "علی"),
            listOf(byteArrayOf(1, 2, 3)))
        assertEquals(1, c.offline.queue.value.size)
        assertEquals(3, c.offline.photo("a-1-0.jpg")!!.size)
        c.session.signIn("demo.pistonlabs.ir", me(user = "shagerd"))
        c.offline.refresh()
        assertEquals(0, c.offline.queue.value.size)
        c.session.signIn("demo.pistonlabs.ir", me())
        c.offline.refresh()
        assertEquals(1, c.offline.queue.value.size)
        c.offline.clearAll()
        c.offline.refresh()
        assertEquals(0, c.offline.queue.value.size)
    }

    @Test
    fun outboxSendsThenUploadsPhotosAndKeepsBadOnes() = runBlocking {
        c.offline.enqueue(QueuedIntake("q-1", 1L, buildJsonObject { put("phone", "09120000000"); put("offline_at", "x") },
            title = "علی"), listOf(byteArrayOf(9)))
        c.offline.enqueue(QueuedIntake("q-2", 2L, buildJsonObject { put("phone", "bad") }, title = "بد"), emptyList())
        server.enqueue(Fixtures.result())                    // پذیرش اول
        server.enqueue(Fixtures.result())                    // عکس پذیرش اول
        server.enqueue(MockResponse().setResponseCode(400)
            .setBody("{\"error\":\"invalid\",\"message\":\"شماره موبایل معتبر نیست.\"}"))
        val r = Outbox.flush(app, c)
        assertEquals(1, r.sent)
        val left = c.offline.queue.value
        assertEquals(listOf("q-2"), left.map { it.id })
        assertTrue(left[0].blocked)
        assertEquals("شماره موبایل معتبر نیست.", left[0].error)
        assertTrue(server.takeRequest().body.readUtf8().contains("\"offline_at\""))
        assertTrue(server.takeRequest().path!!.endsWith("/jobs/45/photos/"))
    }

    @Test
    fun outboxWaitsWhenStillOffline() = runBlocking {
        c.offline.enqueue(QueuedIntake("q-3", 3L, buildJsonObject { put("phone", "09120000000") }), emptyList())
        server.shutdown()
        val r = Outbox.flush(app, c)
        assertTrue(r.offline)
        assertEquals(1, c.offline.queue.value.size)
        assertFalse(c.offline.queue.value[0].blocked)
    }
}
