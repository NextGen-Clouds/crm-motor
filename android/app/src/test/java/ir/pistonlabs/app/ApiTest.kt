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
    fun voiceBookingAndPackageRequests() = runBlocking {
        server.enqueue(Fixtures.result())
        val file = java.io.File.createTempFile("voice", ".m4a").apply { writeBytes(ByteArray(300) { 7 }) }
        assertEquals(2, api.uploadVoice(45, file, 12).job.voices.size)
        server.takeRequest().let { r ->
            assertEquals("/api/v1/jobs/45/voices/", r.path)
            val body = r.body.readUtf8()
            assertTrue(body.contains("name=\"seconds\"") && body.contains("filename=\"voice.m4a\""))
        }
        server.enqueue(MockResponse().setBody("{\"sms\":\"phone\",\"error\":\"\",\"text\":\"سلام\",\"phone\":\"09120000000\"}"))
        assertEquals("phone", api.decide(6, accept = true).sms)
        server.takeRequest().let { r ->
            assertEquals("/api/v1/appointments/6/status/", r.path)
            assertTrue(r.body.readUtf8().contains("booked"))
        }
        server.enqueue(Fixtures.result())
        api.addPackage(45, 2)
        assertTrue(server.takeRequest().body.readUtf8().contains("\"package\":2"))
        server.enqueue(MockResponse().setResponseCode(200).setBody("SOUND"))
        val target = java.io.File(file.parentFile, "down.audio").apply { delete() }
        api.downloadVoice(3, target)
        assertEquals("SOUND", target.readText())
        assertEquals("Token pst_test", server.takeRequest().getHeader("Authorization"))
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
    fun moneyRequests() = runBlocking {
        val key = "11111111-1111-1111-1111-111111111111"
        server.enqueue(Fixtures.json("money"))
        assertTrue(api.money(-1, "cash").rows.isNotEmpty())
        assertEquals("/api/v1/money/?m=-1&acc=cash", server.takeRequest().path)
        server.enqueue(MockResponse().setResponseCode(201).setBody("{\"id\":3,\"warning\":\"\"}"))
        api.addExpense(mapOf("category" to "2", "amount" to "150000", "submission_id" to key), byteArrayOf(1, 2, 3))
        server.takeRequest().body.readUtf8().let { b ->
            assertTrue(b.contains("name=\"category\"") && b.contains(key) && b.contains("filename=\"receipt.jpg\""))
        }
        // همان فرم دوباره (اینترنت قطع شد): شناسه عوض نمی‌شود
        repeat(2) {
            server.enqueue(Fixtures.result())
            api.addPayment(45, 50000, "pos", key)
            assertTrue(server.takeRequest().body.readUtf8().contains(key))
        }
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
