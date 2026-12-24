package ir.pistonlabs.app

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build
import coil.ImageLoader
import coil.ImageLoaderFactory
import coil.disk.DiskCache
import ir.pistonlabs.app.data.Api
import ir.pistonlabs.app.data.Catalog
import ir.pistonlabs.app.data.OfflineStore
import ir.pistonlabs.app.data.Session
import ir.pistonlabs.app.util.Crash
import ir.pistonlabs.app.util.Updater
import ir.pistonlabs.app.work.Work
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.HttpUrl
import okhttp3.OkHttpClient

/** همه چیزهای مشترک برنامه (یک نمونه). [base] فقط برای تست (سرور ساختگی). */
class Container(app: Application, base: HttpUrl? = null) {
    val session = Session(app)
    val offline = OfflineStore(app) { session.current() }
    val api = Api(session, baseOverride = base, offline = offline)

    val updater = Updater(app, api)

    private val catalogLock = Mutex()
    private var catalogCache: Catalog? = null

    /** داده فرم‌ها (برند و مدل، خدمات، …) یک بار در هر بار باز شدن برنامه */
    suspend fun catalog(refresh: Boolean = false): Catalog = catalogLock.withLock {
        val cached = catalogCache
        if (cached != null && !refresh) return cached
        api.catalog().also { catalogCache = it }
    }

    fun forget() {
        catalogCache = null
    }

    /** بارگذاری عکس‌های کار با توکن همان حساب */
    val imageClient: OkHttpClient = OkHttpClient.Builder().addInterceptor { chain ->
        val token = runBlocking { session.current()?.token }
        val request = chain.request().newBuilder().apply { if (token != null) header("Authorization", "Token $token") }.build()
        chain.proceed(request)
    }.build()
}

class PistonApp : Application(), ImageLoaderFactory {
    lateinit var container: Container
        private set

    override fun onCreate() {
        super.onCreate()
        Crash.install(this)
        container = Container(this)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val nm = getSystemService(NotificationManager::class.java)
            nm.createNotificationChannel(
                NotificationChannel(Work.CHANNEL, "کارهای امروز", NotificationManager.IMPORTANCE_DEFAULT).apply {
                    description = "صبح: یادآوری‌ها و موتورهای آماده؛ شب: خلاصه روز برای مدیر"
                }
            )
            nm.createNotificationChannel(
                NotificationChannel(Work.EVENTS, "خبرهای فوری", NotificationManager.IMPORTANCE_HIGH).apply {
                    description = "مشتری برآورد را تأیید کرد؛ نوبت آنلاین خواست؛ پذیرش بدون اینترنت ثبت شد"
                }
            )
        }
        Work.schedule(this)
    }

    override fun newImageLoader(): ImageLoader = ImageLoader.Builder(this)
        .okHttpClient(container.imageClient)
        .diskCache { DiskCache.Builder().directory(cacheDir.resolve("photos")).maxSizeBytes(80L * 1024 * 1024).build() }
        .crossfade(true)
        .build()
}
