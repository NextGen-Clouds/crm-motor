package ir.pistonlabs.app

import okhttp3.mockwebserver.Dispatcher
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.RecordedRequest

/** پاسخ‌های واقعی سرور (از نسخه نمایشی گرفته شده) در src/test/resources/api */
object Fixtures {
    fun read(name: String): String =
        requireNotNull(javaClass.getResource("/api/$name.json")) { "fixture $name" }.readText()

    fun json(name: String, code: Int = 200) =
        MockResponse().setResponseCode(code).setHeader("Content-Type", "application/json").setBody(read(name))

    /** پاسخ کارهایی که کارت تازه برمی‌گردانند: {"job": …} */
    fun result(name: String = "job") = MockResponse().setHeader("Content-Type", "application/json")
        .setBody("{\"job\": ${read(name)}, \"created\": true}")

    /** سرور ساختگی: هر مسیر API → فایل نمونه */
    val shop = object : Dispatcher() {
        override fun dispatch(request: RecordedRequest): MockResponse {
            val path = request.requestUrl?.encodedPath.orEmpty().substringAfter("/api/v1/").trimEnd('/')
            val bucket = request.requestUrl?.queryParameter("bucket")
            return when {
                path == "me" -> json("me")
                path == "dashboard" -> json("dashboard")
                path == "catalog" -> json("catalog")
                path == "jobs" && bucket == "delivered" -> json("jobs_delivered")
                path == "jobs" -> json("jobs")
                path.matches(Regex("jobs/\\d+")) -> json("job")
                path == "customers" -> json("customers")
                path.matches(Regex("customers/\\d+")) -> json("customer")
                path == "due" -> json("due")
                path == "search" -> json("search")
                path == "lookup" -> json("lookup")
                path == "parts" -> json("parts")
                path == "devices" -> json("devices")
                path == "app" -> MockResponse().setBody("{\"version_code\":0}")
                else -> MockResponse().setResponseCode(404).setBody("{\"error\":\"not_found\",\"message\":\"پیدا نشد.\"}")
            }
        }
    }
}
