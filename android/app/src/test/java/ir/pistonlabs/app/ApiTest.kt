package ir.pistonlabs.app

import androidx.test.core.app.ApplicationProvider
import ir.pistonlabs.app.data.Api
import ir.pistonlabs.app.data.ApiException
import ir.pistonlabs.app.data.Me
import ir.pistonlabs.app.data.Session
import ir.pistonlabs.app.data.json
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class ApiTest {
    private val server = MockWebServer()
    private lateinit var session: Session
    private lateinit var api: Api

    @Before
    fun setUp() = runBlocking {
        server.start()
        session = Session(ApplicationProvider.getApplicationContext())
        api = Api(session, baseOverride = server.url("/api/v1/"))
        val me = json.decodeFromString<Me>(Fixtures.read("me")).copy(token = "pst_test")
        session.signIn("demo.pistonlabs.ir", me)
    }

    @After
    fun tearDown() {
        server.shutdown()
        runBlocking { session.signOut() }
    }

    @Test
    fun sendsTokenAndParses() = runBlocking {
        server.enqueue(Fixtures.json("job"))
        val job = api.job(45)
        val req = server.takeRequest()
        assertEquals("Token pst_test", req.getHeader("Authorization"))
        assertEquals("/api/v1/jobs/45/", req.path)
        assertEquals(45, job.id)
    }

    @Test
    fun unauthorizedSignsOut() = runBlocking {
        server.enqueue(MockResponse().setResponseCode(401).setBody("{\"error\":\"auth\",\"message\":\"دوباره وارد شوید.\"}"))
        try {
            api.dashboard(); fail()
        } catch (e: ApiException) {
            assertTrue(e.isAuth)
            assertEquals("دوباره وارد شوید.", e.message)
        }
        assertNull(session.account.first())
    }

    @Test
    fun cancelNeedsDetails() = runBlocking {
        server.enqueue(Fixtures.json("cancel_409", 409))
        try {
            api.setStatus(45, "cancelled"); fail()
        } catch (e: ApiException) {
            assertEquals(409, e.status)
            assertEquals("cancel_details", e.code)
            assertTrue(e.body!!.containsKey("parts"))
        }
        // تکلیف قطعه‌ها و پرداخت در درخواست دوم فرستاده می‌شود
        server.enqueue(Fixtures.result())
        api.setStatus(45, "cancelled", mapOf(109 to "return"), 400000)
        server.takeRequest()
        val body = server.takeRequest().body.readUtf8()
        assertTrue(body.contains("\"109\":\"return\"") && body.contains("\"paid\":400000"))
    }

    @Test
    fun paymentsAreIdempotent() = runBlocking {
        server.enqueue(Fixtures.result())
        api.addPayment(45, 50000, "cash")
        assertTrue(server.takeRequest().body.readUtf8().contains("submission_id"))
    }

    @Test
    fun offlineIsFriendly() = runBlocking {
        server.shutdown()
        try {
            api.dashboard(); fail()
        } catch (e: ApiException) {
            assertTrue(e.isOffline)
        }
    }
}
