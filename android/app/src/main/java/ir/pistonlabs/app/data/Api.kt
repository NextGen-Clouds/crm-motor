package ir.pistonlabs.app.data

import ir.pistonlabs.app.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.withContext
import kotlinx.serialization.KSerializer
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put
import kotlinx.serialization.serializer
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.asRequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.UUID
import java.util.concurrent.TimeUnit

/** خطای قابل نمایش. message همیشه فارسی و آماده نشان دادن است. */
class ApiException(
    val status: Int,
    val code: String,
    override val message: String,
    val body: JsonObject? = null,
) : Exception(message) {
    val isAuth get() = status == 401
    val isOffline get() = status == 0
    val isExpired get() = status == 402

    /** خطای یک فیلد فرم (از کلید fields پاسخ سرور) */
    fun field(name: String): String? = runCatching {
        body?.get("fields")?.jsonObject?.get(name)?.jsonArray?.firstOrNull()?.jsonPrimitive?.contentOrNull
    }.getOrNull()
}

val json = Json {
    ignoreUnknownKeys = true
    explicitNulls = false
    coerceInputValues = true
    isLenient = true
}

/**
 * ارتباط با سرور پیستون. سایت اصلی برای پیدا کردن تعمیرگاه؛ بقیه روی آدرس خود تعمیرگاه (https://<host>/api/v1/).
 * [baseOverride] فقط برای تست است (مثلاً MockWebServer).
 */
class Api(
    private val session: Session,
    private val client: OkHttpClient = defaultClient(),
    private val baseOverride: HttpUrl? = null,
    private val offline: OfflineStore? = null,
) {
    private val _signedOut = MutableSharedFlow<String>(extraBufferCapacity = 1, onBufferOverflow = BufferOverflow.DROP_OLDEST)

    private val _cached = MutableStateFlow(false)

    /** true یعنی اینترنت نیست و صفحه‌ها آخرین اطلاعات ذخیره‌شده را نشان می‌دهند */
    val showingCached: StateFlow<Boolean> = _cached

    /** وقتی سرور توکن را قبول نکرد (رمز عوض شده، خروج از دستگاه دیگر)؛ برنامه به صفحه ورود برمی‌گردد. */
    val signedOut: SharedFlow<String> = _signedOut

    private suspend fun shopBase(host: String? = null): HttpUrl {
        baseOverride?.let { return it }
        val h = host ?: session.current()?.host ?: throw ApiException(401, "auth", "اول وارد تعمیرگاه شوید.")
        return "https://$h/api/v1/".toHttpUrl()
    }

    private fun siteBase(): HttpUrl = baseOverride ?: "${BuildConfig.SITE_URL}/api/v1/".toHttpUrl()

    // ---------- پایه ----------

    private suspend fun <T> call(
        serializer: KSerializer<T>,
        base: HttpUrl,
        path: String,
        method: String = "GET",
        query: Map<String, String?> = emptyMap(),
        body: RequestBody? = null,
        auth: Boolean = true,
        cacheKey: String? = null,
    ): T = withContext(Dispatchers.IO) {
        val url = base.newBuilder().addPathSegments(path.trim('/') + "/").apply {
            query.forEach { (k, v) -> if (!v.isNullOrBlank()) addQueryParameter(k, v) }
        }.build()
        val builder = Request.Builder().url(url)
            .header("Accept", "application/json")
            .header("User-Agent", "PistonAndroid/${BuildConfig.VERSION_NAME}")
        if (auth) {
            val token = session.current()?.token ?: throw ApiException(401, "auth", "دوباره وارد شوید.")
            builder.header("Authorization", "Token $token")
        }
        when (method) {
            "GET" -> builder.get()
            "DELETE" -> builder.delete(body)
            else -> builder.method(method, body ?: "{}".toRequestBody(JSON_TYPE))
        }
        val response = try {
            client.newCall(builder.build()).execute()
        } catch (e: IOException) {
            // بدون اینترنت: آخرین پاسخ ذخیره‌شده، اگر هنوز در بازه مجاز است
            if (cacheKey != null && offline != null && session.offlineAllowed()) {
                val saved = offline.load(cacheKey)
                if (saved != null) {
                    runCatching { json.decodeFromString(serializer, saved) }.getOrNull()?.let {
                        _cached.value = true
                        return@withContext it
                    }
                }
            }
            throw ApiException(0, "offline", "اینترنت وصل نیست یا سرور جواب نداد. دوباره امتحان کنید.")
        }
        response.use { r ->
            val text = r.body?.string().orEmpty()
            if (!r.isSuccessful) {
                val obj = runCatching { json.parseToJsonElement(text).jsonObject }.getOrNull()
                val code = obj?.get("error")?.jsonPrimitive?.contentOrNull ?: "http_${r.code}"
                val message = obj?.get("message")?.jsonPrimitive?.contentOrNull ?: when (r.code) {
                    401 -> "دوباره وارد شوید."
                    404 -> "پیدا نشد."
                    in 500..599 -> "سرور الان مشکل دارد؛ چند دقیقه دیگر امتحان کنید."
                    else -> "درخواست انجام نشد (${r.code})."
                }
                if (r.code == 401 && auth) {
                    session.signOut()
                    offline?.clearAll()
                    _signedOut.tryEmit(message)
                }
                if (r.code == 402) session.markExpired()
                throw ApiException(r.code, code, message, obj)
            }
            val value = try {
                json.decodeFromString(serializer, text)
            } catch (e: Exception) {
                throw ApiException(-1, "parse", "پاسخ سرور خوانده نشد؛ برنامه را به‌روز کنید.")
            }
            if (auth) {
                session.markOnline()
                _cached.value = false
                if (cacheKey != null) offline?.save(cacheKey, text)
            }
            value
        }
    }

    private suspend inline fun <reified T> get(path: String, query: Map<String, String?> = emptyMap(),
                                               cacheKey: String? = null): T =
        call(serializer(), shopBase(), path, "GET", query, cacheKey = cacheKey)

    private suspend inline fun <reified T> post(path: String, body: JsonObject = JsonObject(emptyMap())): T =
        call(serializer(), shopBase(), path, "POST", body = body.toString().toRequestBody(JSON_TYPE))

    private suspend inline fun <reified T> delete(path: String): T =
        call(serializer(), shopBase(), path, "DELETE", body = "{}".toRequestBody(JSON_TYPE))

    // ---------- ورود ----------

    suspend fun findShop(q: String): List<ShopRef> =
        call(FindShop.serializer(), siteBase(), "find-shop", "POST",
            body = buildJsonObject { put("q", q) }.toString().toRequestBody(JSON_TYPE), auth = false).shops

    suspend fun appRelease(): AppRelease = call(AppRelease.serializer(), siteBase(), "app", auth = false)

    suspend fun login(host: String, username: String, password: String, device: String): Me =
        call(Me.serializer(), shopBase(host), "auth/login", "POST", auth = false,
            body = buildJsonObject { put("username", username); put("password", password); put("device", device) }
                .toString().toRequestBody(JSON_TYPE))

    suspend fun sendCode(host: String, phone: String): String {
        val r = call(JsonObject.serializer(), shopBase(host), "auth/code", "POST", auth = false,
            body = buildJsonObject { put("action", "send"); put("phone", phone) }.toString().toRequestBody(JSON_TYPE))
        return r["message"]?.jsonPrimitive?.contentOrNull ?: ""
    }

    suspend fun verifyCode(host: String, phone: String, code: String, device: String): Me =
        call(Me.serializer(), shopBase(host), "auth/code", "POST", auth = false,
            body = buildJsonObject { put("action", "verify"); put("phone", phone); put("code", code); put("device", device) }
                .toString().toRequestBody(JSON_TYPE))

    /** نسخه نمایشی بدون رمز */
    suspend fun loginDemo(): Me = call(Me.serializer(), shopBase(BuildConfig.DEMO_HOST), "auth/demo", "POST", auth = false)

    suspend fun logout() {
        runCatching { post<JsonObject>("auth/logout") }
        session.signOut()
        offline?.clearAll()
    }

    /** لینک یک‌بارمصرف برای باز کردن صفحه وب با همین حساب */
    suspend fun webLink(next: String): String = post<WebLink>("auth/web", buildJsonObject { put("next", next) }).url

    // ---------- داده ----------

    suspend fun me(): Me = get("me")
    suspend fun dashboardRaw(): String = call(JsonElement.serializer(), shopBase(), "dashboard", cacheKey = "dashboard").toString()
    suspend fun dashboard(): Dashboard = json.decodeFromString(Dashboard.serializer(), dashboardRaw())
    suspend fun catalog(): Catalog = get("catalog", cacheKey = "catalog")

    suspend fun jobs(bucket: String, q: String = "", page: Int = 1): Page<JobBrief> =
        get("jobs", mapOf("bucket" to bucket, "q" to q, "page" to page.toString()),
            cacheKey = if (q.isBlank() && page == 1) "jobs-$bucket" else null)

    suspend fun job(id: Int): Job = get("jobs/$id", cacheKey = "job-$id")

    suspend fun editJob(id: Int, fields: JsonObject): JobResult = post("jobs/$id/edit", fields)

    suspend fun intake(fields: JsonObject): JobResult = post("jobs", fields.withSubmission())
    suspend fun quick(fields: JsonObject): JobResult = post("quick", fields.withSubmission())

    suspend fun setStatus(id: Int, status: String, parts: Map<Int, String>? = null, paid: Long? = null): JobResult =
        post("jobs/$id/status", buildJsonObject {
            put("status", status)
            if (parts != null) put("parts", JsonObject(parts.mapKeys { it.key.toString() }.mapValues { JsonPrimitive(it.value) }))
            if (paid != null) put("paid", paid)
        })

    suspend fun addLine(id: Int, fields: JsonObject): JobResult = post("jobs/$id/lines", fields)
    suspend fun deleteLine(id: Int, lineId: Int): JobResult = delete("jobs/$id/lines/$lineId")
    /** [key] شناسه همین فرم؛ اگر اینترنت وسط کار قطع شد و دوباره زده شد، پول دو بار ثبت نمی‌شود */
    suspend fun addPayment(id: Int, amount: Long, method: String, key: String = UUID.randomUUID().toString()): JobResult =
        post("jobs/$id/payments", buildJsonObject {
            put("amount", amount.toString()); put("method", method); put("submission_id", key)
        })

    suspend fun deletePayment(id: Int, paymentId: Int): JobResult = delete("jobs/$id/payments/$paymentId")

    suspend fun jobSms(id: Int, kind: String): JobSms = post("jobs/$id/sms", buildJsonObject { put("kind", kind) })

    suspend fun uploadPhoto(id: Int, stage: String, bytes: ByteArray): JobResult {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("stage", stage)
            .addFormDataPart("photos", "photo.jpg", bytes.toRequestBody("image/jpeg".toMediaType()))
            .build()
        return call(JobResult.serializer(), shopBase(), "jobs/$id/photos", "POST", body = body)
    }

    suspend fun addPackage(id: Int, pack: Int): JobResult = post("jobs/$id/package", buildJsonObject { put("package", pack) })
    suspend fun repeatLast(id: Int): JobResult = post("jobs/$id/repeat")

    /** موتور جامانده: پیامک «آماده تحویل» دوباره */
    suspend fun pickupSms(id: Int): JobSms = post("jobs/$id/pickup-sms")

    suspend fun uploadVoice(id: Int, file: java.io.File, seconds: Int): JobResult {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("seconds", seconds.toString())
            .addFormDataPart("audio", "voice.m4a", file.asRequestBody("audio/mp4".toMediaType()))
            .build()
        return call(JobResult.serializer(), shopBase(), "jobs/$id/voices", "POST", body = body)
    }

    suspend fun deleteVoice(id: Int): JobResult = delete("voices/$id")

    /** فایل صدا را (با توکن) در [target] می‌گذارد */
    suspend fun downloadVoice(id: Int, target: java.io.File): Unit = withContext(Dispatchers.IO) {
        val token = session.current()?.token ?: throw ApiException(401, "auth", "دوباره وارد شوید.")
        val request = Request.Builder().url(shopBase().newBuilder().addPathSegments("voices/$id/").build())
            .header("Authorization", "Token $token").build()
        try {
            client.newCall(request).execute().use { r ->
                if (!r.isSuccessful) throw ApiException(r.code, "voice", "صدا پیدا نشد.")
                val part = java.io.File(target.path + ".part")
                part.outputStream().use { out -> r.body!!.byteStream().copyTo(out) }
                part.renameTo(target)
            }
        } catch (e: IOException) {
            throw ApiException(0, "offline", "اینترنت وصل نیست؛ صدا پخش نشد.")
        }
    }

    suspend fun plate(q: String): List<PlateHit> = get<Lookup>("lookup", mapOf("plate" to q)).plates
    suspend fun scan(code: String): Scanned = get("scan", mapOf("c" to code))
    suspend fun decide(id: Int, accept: Boolean): Decision =
        post("appointments/$id/status", buildJsonObject { put("status", if (accept) "booked" else "cancelled") })
    suspend fun evening(): Evening = get("evening")

    // ---------- پول (فقط مدیر). روی گوشی ذخیره نمی‌شود؛ همیشه عدد تازه سرور ----------

    suspend fun money(month: Int = 0, account: String = ""): CashBook = get("money", mapOf("m" to month.toString(), "acc" to account))
    suspend fun addMove(fields: JsonObject): Saved = post("money", fields.withSubmission())
    suspend fun deleteMove(id: Int) { delete<JsonObject>("money/moves/$id") }
    suspend fun closeInfo(): CloseInfo = get("money/close")
    suspend fun closeCash(fields: JsonObject): CloseResult = post("money/close", fields.withSubmission())
    suspend fun expenses(month: Int = 0): Expenses = get("expenses", mapOf("m" to month.toString()))
    suspend fun deleteExpense(id: Int) { delete<JsonObject>("expenses/$id") }
    suspend fun debtors(): Debtors = get("debtors")

    /** هزینه، با عکس رسید اگر گرفته شده باشد */
    suspend fun addExpense(fields: Map<String, String>, photo: ByteArray? = null): Saved {
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
        fields.forEach { (k, v) -> body.addFormDataPart(k, v) }
        if (photo != null) body.addFormDataPart("photo", "receipt.jpg", photo.toRequestBody("image/jpeg".toMediaType()))
        return call(Saved.serializer(), shopBase(), "expenses", "POST", body = body.build())
    }

    /** فایل نسخه تازه اپ از سایت پیستون (بدون توکن). [progress] بایت‌های رسیده؛ با لغو کوروتین قطع می‌شود. */
    suspend fun downloadApp(path: String, target: java.io.File, progress: (Long) -> Unit): Unit = withContext(Dispatchers.IO) {
        val url = siteBase().resolve(path)?.takeIf { it.host == siteBase().host }
            ?: throw ApiException(-1, "url", "آدرس فایل درست نیست.")
        val request = Request.Builder().url(url).header("User-Agent", "PistonAndroid/${BuildConfig.VERSION_NAME}").build()
        try {
            client.newCall(request).execute().use { r ->
                if (!r.isSuccessful) throw ApiException(r.code, "download", "فایل نسخه تازه پیدا نشد؛ کمی بعد دوباره بزنید.")
                target.outputStream().use { out ->
                    val input = r.body!!.byteStream()
                    val buffer = ByteArray(64 * 1024)
                    var total = 0L
                    while (true) {
                        ensureActive()
                        val n = input.read(buffer)
                        if (n < 0) break
                        out.write(buffer, 0, n)
                        total += n
                        progress(total)
                    }
                }
            }
        } catch (e: IOException) {
            throw ApiException(0, "offline", "دانلود قطع شد؛ اینترنت را ببینید و دوباره بزنید.")
        }
    }

    /** آدرس کامل عکس (با توکن در هدر بارگذاری می‌شود) */
    suspend fun absolute(path: String): String {
        val base = shopBase()
        return base.resolve(path)?.toString() ?: path
    }

    suspend fun customers(q: String = "", page: Int = 1): Page<CustomerRow> =
        get("customers", mapOf("q" to q, "page" to page.toString()), cacheKey = if (q.isBlank() && page == 1) "customers" else null)

    suspend fun customer(id: Int): CustomerDetail = get("customers/$id", cacheKey = "customer-$id")
    suspend fun lookup(phone: String): Lookup = get("lookup", mapOf("phone" to phone))
    suspend fun parts(q: String): List<Part> = get<Parts>("parts", mapOf("q" to q)).results
    suspend fun search(q: String): SearchResult = get("search", mapOf("q" to q))
    suspend fun due(): Due = get("due", cacheKey = "due")
    suspend fun markSent(id: Int) { post<JsonObject>("due/$id/sent") }
    suspend fun sendAll(): SendAll = post("due/send-all")

    suspend fun events(since: String?): Events = get("events", mapOf("since" to since))
    suspend fun devices(): List<DeviceRow> = get<Devices>("devices").devices
    suspend fun revokeDevice(id: Int) { delete<JsonObject>("devices/$id") }

    /** گزارش خرابی به سایت اصلی (بدون ورود) */
    suspend fun reportCrash(report: JsonObject) {
        call(JsonObject.serializer(), siteBase(), "crash", "POST", body = report.toString().toRequestBody(JSON_TYPE), auth = false)
    }

    companion object {
        val JSON_TYPE = "application/json; charset=utf-8".toMediaType()

        fun defaultClient(): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .writeTimeout(60, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .build()

        private fun JsonObject.withSubmission(): JsonObject =
            if (containsKey("submission_id")) this
            else JsonObject(this + ("submission_id" to JsonPrimitive(UUID.randomUUID().toString())))
    }
}
