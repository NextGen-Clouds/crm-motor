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

    /** همان سرور برای حساب «تعمیرکار»: فقط کارهای خودش، بدون مبلغ و موبایل مشتری */
    val worker = object : Dispatcher() {
        override fun dispatch(request: RecordedRequest): MockResponse {
            val path = request.requestUrl?.encodedPath.orEmpty().substringAfter("/api/v1/").trimEnd('/')
            return when {
                path == "me" -> json("me_worker")
                path == "dashboard" -> json("dashboard_worker")
                path.matches(Regex("jobs/\\d+")) -> json("job_worker")
                path == "catalog" -> json("catalog_worker")
                path == "customers" || path == "lookup" ->
                    MockResponse().setResponseCode(403).setBody("{\"error\":\"no_access\",\"message\":\"این بخش برای شما باز نیست.\"}")
                else -> shop.dispatch(request)
            }
        }
    }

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
                path == "lookup" && request.requestUrl?.queryParameter("plate") != null -> json("lookup_plate")
                path == "lookup" -> json("lookup")
                path == "scan" -> json("scan_bike")
                path == "evening" -> json("evening")
                path == "money" && request.method == "GET" -> json("money")
                path == "money/close" && request.method == "GET" -> json("money_close")
                path == "money/close" -> MockResponse().setBody("{\"expected\":13050000,\"counted\":13000000,\"difference\":-50000}")
                path == "expenses" && request.method == "GET" -> json("expenses")
                path == "debtors" -> json("debtors")
                path == "money" || path == "expenses" -> MockResponse().setResponseCode(201).setBody("{\"id\":9,\"warning\":\"\"}")
                path == "parts" -> json("parts")
                path == "devices" -> json("devices")
                path == "app" -> MockResponse().setBody("{\"version_code\":0}")
                else -> MockResponse().setResponseCode(404).setBody("{\"error\":\"not_found\",\"message\":\"پیدا نشد.\"}")
            }
        }
    }
}
