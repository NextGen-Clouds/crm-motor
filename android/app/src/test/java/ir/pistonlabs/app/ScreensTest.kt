package ir.pistonlabs.app

import androidx.activity.ComponentActivity
import androidx.compose.runtime.Composable
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.assertCountEquals
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.hasScrollToNodeAction
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import ir.pistonlabs.app.data.QueuedIntake
import ir.pistonlabs.app.ui.screens.DevicesScreen
import kotlinx.serialization.json.buildJsonObject
import androidx.test.core.app.ApplicationProvider
import com.github.takahirom.roborazzi.captureRoboImage
import ir.pistonlabs.app.data.Account
import ir.pistonlabs.app.data.Me
import ir.pistonlabs.app.data.Perms
import ir.pistonlabs.app.data.json
import ir.pistonlabs.app.ui.screens.CustomerScreen
import ir.pistonlabs.app.ui.screens.DebtorsScreen
import ir.pistonlabs.app.ui.screens.DueScreen
import ir.pistonlabs.app.ui.screens.ExpensesScreen
import ir.pistonlabs.app.ui.screens.FinderScreen
import ir.pistonlabs.app.ui.screens.HomeScreen
import ir.pistonlabs.app.ui.screens.IntakeScreen
import ir.pistonlabs.app.ui.screens.JobDetailScreen
import ir.pistonlabs.app.ui.screens.LoginScreen
import ir.pistonlabs.app.ui.screens.MoneyScreen
import ir.pistonlabs.app.ui.screens.Nav
import ir.pistonlabs.app.ui.screens.NotifyScreen
import ir.pistonlabs.app.ui.screens.ScannedBike
import ir.pistonlabs.app.ui.screens.ScannerView
import ir.pistonlabs.app.ui.screens.SearchScreen
import ir.pistonlabs.app.ui.theme.PistonTheme
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * عکس هر صفحه با داده واقعی نسخه نمایشی (روشن و تیره). خروجی: app/build/outputs/roborazzi/
 * اجرا: gradle recordRoborazziDebug
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35], qualifiers = "w400dp-h860dp-xhdpi")
class ScreensTest {
    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val server = MockWebServer()
    private lateinit var c: Container
    private val account = Account("demo.pistonlabs.ir", "تعمیرگاه نمونه", "pst_test", "رضا", owner = true)

    private val nav = object : Nav {
        override fun job(id: Int) {}
        override fun intake(quick: Boolean, phone: String, bike: Int?) {}
        override fun customer(id: Int) {}
        override fun search() {}
        override fun due() {}
        override fun web(path: String, title: String) {}
        override fun tab(index: Int) {}
        override fun signOut() {}
    }

    @Before
    fun setUp() = runBlocking {
        server.dispatcher = Fixtures.shop
        server.start()
        c = Container(ApplicationProvider.getApplicationContext(), server.url("/api/v1/"))
        val me = json.decodeFromString<Me>(Fixtures.read("me")).copy(token = "pst_test")
        c.session.signIn("demo.pistonlabs.ir", me)
        c.session.closeNotifyHint()
        Unit
    }

    @After
    fun tearDown() {
        server.shutdown()
        runBlocking { c.session.signOut() }
    }

    private fun shot(name: String, waitFor: String?, dark: Boolean = false, content: @Composable () -> Unit) {
        rule.setContent { PistonTheme(if (dark) "dark" else "light") { content() } }
        if (waitFor != null) {
            rule.waitUntil(15_000) { rule.onAllNodes(hasText(waitFor, substring = true)).fetchSemanticsNodes().isNotEmpty() }
        }
        rule.waitForIdle()
        rule.onRoot().captureRoboImage("build/outputs/roborazzi/$name.png")
    }

    @Test fun dashboard() = shot("01-dashboard", "داخل تعمیرگاه") { HomeScreen(c, account, nav) }
    @Test fun dashboardDark() = shot("01-dashboard-dark", "داخل تعمیرگاه", dark = true) { HomeScreen(c, account, nav) }
    @Test fun jobs() = shot("02-jobs", "#") { HomeScreen(c, account, nav, startTab = 1) }
    @Test fun job() = shot("03-job", "جمع کل") { JobDetailScreen(c, account, 45, nav, onBack = {}) }
    @Test fun jobDark() = shot("03-job-dark", "جمع کل", dark = true) { JobDetailScreen(c, account, 45, nav, onBack = {}) }
    @Test fun intake() = shot("04-intake", "موبایل مشتری") { IntakeScreen(c, false, "", onBack = {}, onDone = { _, _ -> }) }
    @Test fun intakeKnownCustomer() = shot("04-intake-customer", "مشتری قدیمی") {
        IntakeScreen(c, false, "09121031676", onBack = {}, onDone = { _, _ -> })
    }
    @Test fun quick() = shot("05-quick", "کار انجام") { IntakeScreen(c, true, "", onBack = {}, onDone = { _, _ -> }) }
    @Test fun customers() = shot("06-customers", "۰۹") { HomeScreen(c, account, nav, startTab = 2) }
    @Test fun customer() = shot("07-customer", "سابقه کارها") { CustomerScreen(c, 5, nav, onBack = {}) }
    @Test fun due() = shot("08-due", "یادآوری") { DueScreen(c, nav, onBack = {}) }
    @Test fun menu() = shot("09-menu", "کار روزانه") { HomeScreen(c, account, nav, startTab = 3) }
    @Test fun menuDark() = shot("09-menu-dark", "کار روزانه", dark = true) { HomeScreen(c, account, nav, startTab = 3) }
    @Test fun search() = shot("10-search", "هر چیزی") { SearchScreen(c, nav, onBack = {}) }
    @Test fun finder() = shot("11-finder", null) { FinderScreen(c, onShop = {}, onSignedIn = {}) }
    @Test fun login() = shot("12-login", null) { LoginScreen(c, "kavir-javadieh.pistonlabs.ir", "کویر موتور", onBack = {}, onSignedIn = {}) }

    @Test fun devices() = shot("14-devices", "همین گوشی") { DevicesScreen(c, onBack = {}) }

    @Test
    fun dashboardWithQueue() {
        runBlocking {
            c.offline.enqueue(QueuedIntake("q-1", 1L, buildJsonObject { }, title = "علی رضایی · Honda CG 125"), listOf(byteArrayOf(1)))
        }
        shot("15-dashboard-queue", "در صف ارسال") { HomeScreen(c, account, nav) }
        runBlocking { c.offline.clearAll() }
    }

    @Test
    fun jobEditSheet() {
        shot("16-job-edit", "جمع کل") { JobDetailScreen(c, account, 45, nav, onBack = {}) }
        rule.onNodeWithText("ویرایش").performClick()
        rule.waitUntil(5_000) { rule.onAllNodes(hasText("ویرایش کارت کار", substring = true)).fetchSemanticsNodes().isNotEmpty() }
        rule.waitForIdle()
        rule.onRoot().captureRoboImage("build/outputs/roborazzi/16-job-edit.png")
    }

    @Test
    fun invoice() {
        shot("17-invoice", "جمع کل") { JobDetailScreen(c, account, 45, nav, onBack = {}) }
        rule.onNodeWithContentDescription("فاکتور").performClick()
        rule.waitUntil(5_000) { rule.onAllNodes(hasText("فاکتور تعمیر")).fetchSemanticsNodes().isNotEmpty() }
        rule.waitForIdle()
        rule.onRoot().captureRoboImage("build/outputs/roborazzi/17-invoice.png")
    }

    // ---------- تعمیرکار: فقط کارهای خودش، بدون مبلغ و مشتری‌ها ----------

    private val worker = Account("demo.pistonlabs.ir", "تعمیرگاه نمونه", "pst_test", "علی", owner = false,
        perms = Perms(intake = false, allJobs = false, prices = false, customers = false, stats = false, parts = true,
            sales = false, appointments = false, reminders = false),
        roleLabel = "تعمیرکار / شاگرد", technician = "علی")

    @Test
    fun workerDashboard() {
        server.dispatcher = Fixtures.worker
        shot("18-worker-dashboard", "کارهای من") { HomeScreen(c, worker, nav) }
        rule.onAllNodes(hasText("مشتریان")).assertCountEquals(0)
        rule.onAllNodes(hasText("پذیرش موتور")).assertCountEquals(0)
        rule.onAllNodes(hasText("سهم من")).assertCountEquals(1)
    }

    @Test
    fun workerJob() {
        server.dispatcher = Fixtures.worker
        shot("19-worker-job", "اجرت و قطعه") { JobDetailScreen(c, worker, 45, nav, onBack = {}) }
        rule.onAllNodes(hasText("جمع کل")).assertCountEquals(0)
        rule.onAllNodes(hasText("پرداخت‌ها")).assertCountEquals(0)
        rule.onAllNodes(hasContentDescription("فاکتور")).assertCountEquals(0)
    }

    @Test
    fun workerMenu() {
        server.dispatcher = Fixtures.worker
        shot("20-worker-menu", "کار روزانه") { HomeScreen(c, worker, nav, startTab = 3) }
        rule.onAllNodes(hasText("یادآوری سرویس")).assertCountEquals(0)
        rule.onAllNodes(hasText("تنظیمات تعمیرگاه")).assertCountEquals(0)
    }

    @Test
    fun scannedBike() {
        val found = json.decodeFromString<ir.pistonlabs.app.data.Scanned>(Fixtures.read("scan_bike"))
        shot("21-scanned-bike", "سابقه موتور") {
            androidx.compose.material3.Surface { ScannedBike(found, true, onIntake = {}, onJob = {}, onHistory = {}) }
        }
        rule.onAllNodes(hasText("کار بازش را ببین")).assertCountEquals(1)
    }

    @Test
    fun scannerWithoutCameraPermission() {
        shot("22-scanner", "یا کد را بنویسید") { ScannerView("بارکد قطعه", null, false, onClose = {}, onCode = {}) }
    }

    @Test
    fun intakeByPlate() {
        shot("23-intake-plate", "با پلاک پیدا کن") { IntakeScreen(c, false, "", onBack = {}, onDone = { _, _ -> }) }
        rule.onNodeWithText("با پلاک پیدا کن").performClick()
        rule.onNodeWithText("پلاک یا چند رقم آن").performTextInput("۶۸۶۵۱")
        rule.waitUntil(8_000) { rule.onAllNodes(hasText("NMAX", substring = true)).fetchSemanticsNodes().isNotEmpty() }
        rule.waitForIdle()
        rule.onRoot().captureRoboImage("build/outputs/roborazzi/23-intake-plate.png")
        rule.onNode(hasText("NMAX", substring = true)).performClick()
        rule.waitUntil(8_000) { rule.onAllNodes(hasText("مشتری قدیمی", substring = true)).fetchSemanticsNodes().isNotEmpty() }
    }

    /** اجازه CAMERA اعلام شده؛ بدون گرفتنش، باز کردن دوربین گوشی برنامه را می‌بندد */
    @Test
    fun photoButtonAsksForCameraFirst() {
        val app = org.robolectric.Shadows.shadowOf(ApplicationProvider.getApplicationContext<android.app.Application>())
        app.denyPermissions(android.Manifest.permission.CAMERA)
        shot("26-intake-photo", "موبایل مشتری") { IntakeScreen(c, false, "", onBack = {}, onDone = { _, _ -> }) }
        rule.onNodeWithContentDescription("دوربین").performScrollTo().performClick()
        rule.waitForIdle()
        fun opened() = generateSequence { app.nextStartedActivity }.mapNotNull { it.action }.toList()
        org.junit.Assert.assertFalse(android.provider.MediaStore.ACTION_IMAGE_CAPTURE in opened())
        app.grantPermissions(android.Manifest.permission.CAMERA)
        rule.onNodeWithContentDescription("دوربین").performClick()
        rule.waitForIdle()
        org.junit.Assert.assertTrue(android.provider.MediaStore.ACTION_IMAGE_CAPTURE in opened())
    }

    @Test
    fun workerPackagesHaveNoPrice() {
        server.dispatcher = Fixtures.worker
        shot("24-worker-packs", "با یک ضربه") { JobDetailScreen(c, worker, 45, nav, onBack = {}) }
        rule.onAllNodes(hasText("تومان", substring = true)).assertCountEquals(0)
    }

    @Test
    fun jobToolsTall() {
        shot("25-job-tools", "جمع کل") { JobDetailScreen(c, account, 45, nav, onBack = {}) }
        rule.onNode(hasScrollToNodeAction()).performScrollToNode(hasText("نگه دارید و حرف بزنید"))
        rule.waitForIdle()
        rule.onRoot().captureRoboImage("build/outputs/roborazzi/25-job-tools.png")
    }

    @Test
    fun jobLineSheet() {
        shot("13-job-add-line", "جمع کل") { JobDetailScreen(c, account, 45, nav, onBack = {}) }
        rule.onNodeWithText("+ افزودن").performClick()
        rule.waitUntil(5_000) { rule.onAllNodes(hasText("افزودن به کارت کار")).fetchSemanticsNodes().isNotEmpty() }
        rule.waitForIdle()
        rule.onRoot().captureRoboImage("build/outputs/roborazzi/13-job-add-line.png")
    }

    // ---------- نسخه ۱.۴: پول، اعلان‌ها، به‌روزرسانی ----------

    private fun waitText(text: String) = rule.waitUntil(10_000) {
        rule.onAllNodes(hasText(text, substring = true)).fetchSemanticsNodes().isNotEmpty()
    }

    /** با پنجره‌های روی صفحه (برگه پایین، پیام) */
    @OptIn(com.github.takahirom.roborazzi.ExperimentalRoborazziApi::class)
    private fun screen(name: String) {
        rule.waitForIdle()
        com.github.takahirom.roborazzi.captureScreenRoboImage("build/outputs/roborazzi/$name.png")
    }

    @Test fun money() = shot("30-money", "مانده اول") { MoneyScreen(c, nav, onBack = {}) }
    @Test fun moneyDark() = shot("30-money-dark", "مانده اول", dark = true) { MoneyScreen(c, nav, onBack = {}) }
    @Test fun expenses() = shot("33-expenses", "جمع هزینه‌ها") { ExpensesScreen(c, account, nav, onBack = {}) }
    @Test fun debtors() = shot("35-debtors", "جمع طلب") { DebtorsScreen(c, nav, onBack = {}) }

    @Test
    fun closeCash() {
        shot("31-cash-close", "مانده اول") { MoneyScreen(c, nav, onBack = {}) }
        rule.onNode(hasText("صندوق امروز بسته شده", substring = true)).performClick()
        waitText("طبق برنامه باید")
        rule.onNodeWithText("پولی که شمردید (تومان)").performTextInput("13000000")
        waitText("کسری ۵۰٬۰۰۰")
        screen("31-cash-close")
        rule.onNodeWithText("بستن صندوق").performScrollTo().performClick()
        waitText("کسری ۵۰٬۰۰۰ تومان در دفتر")
        val sent = generateSequence { server.takeRequest(0, java.util.concurrent.TimeUnit.SECONDS) }.first { it.method == "POST" }
        val body = sent.body.readUtf8()
        org.junit.Assert.assertTrue(body, body.contains("\"counted\":\"13000000\"") && body.contains("submission_id"))
    }

    @Test
    fun moveMoney() {
        shot("32-money-move", "مانده اول") { MoneyScreen(c, nav, onBack = {}) }
        rule.onNodeWithText("جابه‌جایی پول").performClick()
        waitText("برداشت شخصی")
        rule.onNodeWithText("برداشت شخصی").performClick()
        rule.onNodeWithText("مبلغ (تومان)").performTextInput("250000")
        screen("32-money-move")
        rule.onNodeWithText("ثبت").performScrollTo().performClick()
        waitText("ثبت شد.")
        val sent = generateSequence { server.takeRequest(0, java.util.concurrent.TimeUnit.SECONDS) }.first { it.method == "POST" }
        val body = sent.body.readUtf8()
        org.junit.Assert.assertTrue(body, body.contains("\"kind\":\"out\"") && body.contains("\"amount\":\"250000\""))
    }

    @Test
    fun addExpense() {
        shot("34-expense-new", "جمع هزینه‌ها") { ExpensesScreen(c, account, nav, onBack = {}) }
        rule.onNodeWithText("ثبت هزینه").performClick()
        waitText("برای چه؟")
        rule.onNodeWithText("مبلغ (تومان)").performTextInput("150000")
        screen("34-expense-new")
        rule.onAllNodes(hasText("بنویسید برای چه بود")).assertCountEquals(1)
    }

    @Test
    fun receiveFromDebtor() {
        shot("36-receive", "جمع طلب") { DebtorsScreen(c, nav, onBack = {}) }
        rule.onAllNodes(hasText("دریافت پول"))[0].performClick()
        waitText("ثبت دریافت ۱٬۷۰۰٬۰۰۰")
        screen("36-receive")
    }

    @Test
    fun notifyHelp() {
        shot("37-notify", "محدودیت باتری") { NotifyScreen(c, onBack = {}, vendor = ir.pistonlabs.app.util.Vendor.XIAOMI) }
        rule.onAllNodes(hasText("مخصوص شیائومی", substring = true)).assertCountEquals(1)
    }

    @Test
    fun homeHintCanBeClosedForGood() {
        runBlocking { c.session.closeNotifyHint(false) }
        shot("38-home-hint", "شاید اعلان‌ها") { HomeScreen(c, account, nav) }
        rule.onNodeWithContentDescription("بستن").performClick()
        rule.waitUntil(5_000) { rule.onAllNodes(hasText("شاید اعلان‌ها", substring = true)).fetchSemanticsNodes().isEmpty() }
        rule.waitUntil(5_000) { runBlocking { c.session.notifyHintClosed() } }
    }

    @Test
    fun updateMessage() {
        val normal = server.dispatcher
        server.dispatcher = object : okhttp3.mockwebserver.Dispatcher() {
            override fun dispatch(request: okhttp3.mockwebserver.RecordedRequest) =
                if (request.path == "/api/v1/app/") okhttp3.mockwebserver.MockResponse().setBody("""{"version_code":99,"version_name":"1.5.0",
                    "notes":"صندوق و هزینه‌ها داخل خود اپ، و رفع چند اشکال.","url":"/app/piston.apk","size":4400000,"sha256":"00"}""")
                else if (request.path == "/app/piston.apk") okhttp3.mockwebserver.MockResponse().setBody("broken")
                else normal.dispatch(request)
        }
        runBlocking { c.updater.check() }
        shot("39-update", "داخل تعمیرگاه") {
            HomeScreen(c, account, nav)
            ir.pistonlabs.app.ui.components.UpdateDialog(c.updater)
        }
        screen("39-update")
        rule.onNodeWithText("به‌روزرسانی").performClick()
        waitText("کامل نرسید")
        rule.onAllNodes(hasText("دانلود از سایت")).assertCountEquals(1)
    }
}
