package ir.pistonlabs.app.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** مدل‌های JSON همان چیزی است که crm/api/serialize.py می‌سازد (docs/API.md). */

@Serializable
data class DateFa(val iso: String = "", val fa: String = "", val time: String? = null)

/** دسترسی‌های کاربر (crm/permissions.py). سرور قدیمی که نمی‌فرستد = همه باز (مثل نسخه ۱.۱). */
@Serializable
data class Perms(
    val owner: Boolean = false,
    val intake: Boolean = true,
    @SerialName("all_jobs") val allJobs: Boolean = true,
    val prices: Boolean = true,
    val customers: Boolean = true,
    val stats: Boolean = true,
    val parts: Boolean = true,
    val sales: Boolean = true,
    val appointments: Boolean = true,
    val reminders: Boolean = true,
)

@Serializable
data class UserInfo(val id: Int, val username: String, val name: String = "", val owner: Boolean = false,
                    val role: String = "", @SerialName("role_label") val roleLabel: String = "",
                    val technician: Named? = null, val perms: Perms = Perms())

@Serializable
data class ShopInfo(val name: String = "", val slug: String? = null, val phone: String = "", val host: String = "",
                    val demo: Boolean = false)

@Serializable
data class SubInfo(val until: DateFa? = null, @SerialName("days_left") val daysLeft: Int = 0, val status: String = "ok")

@Serializable
data class SmsInfo(val auto: Boolean = false, val credit: Int? = null)

@Serializable
data class Me(
    val token: String? = null,
    val api: Int = 1,
    @SerialName("min_app") val minApp: Int = 1,
    val user: UserInfo,
    val shop: ShopInfo,
    val subscription: SubInfo? = null,
    val sms: SmsInfo = SmsInfo(),
)

@Serializable
data class ShopRef(val slug: String, val host: String, val name: String = "")

@Serializable
data class FindShop(val shops: List<ShopRef> = emptyList())

@Serializable
data class CustomerBrief(val id: Int, val name: String = "", val title: String = "", val phone: String = "",
                         @SerialName("sms_consent") val smsConsent: Boolean = true) {
    val display get() = name.ifBlank { phone.ifBlank { "مشتری" } }

    /** نام رسمی در پیام‌ها، مثل Customer.formal_name سرور: «آقای علی جعفری» */
    val formal get() = when {
        name.isBlank() -> "مشتری گرامی"
        title == "آقا" -> "آقای $name"
        title == "خانم" -> "خانم $name"
        else -> name
    }
}

@Serializable
data class BikeRef(val id: Int, val title: String = "", val plate: String = "")

@Serializable
data class JobBrief(
    val id: Int,
    val no: Int,
    val status: String,
    @SerialName("status_label") val statusLabel: String = "",
    val date: DateFa? = null,
    val promised: DateFa? = null,
    val late: Boolean = false,
    val urgent: Boolean = false,
    val customer: CustomerBrief,
    val bike: BikeRef,
    val technician: String = "",
    val complaint: String = "",
    val total: Long? = null,
)

@Serializable
data class Stats(
    @SerialName("today_visits") val todayVisits: Int = 0,
    @SerialName("open_jobs") val openJobs: Int = 0,
    @SerialName("ready_jobs") val readyJobs: Int = 0,
    @SerialName("month_visits") val monthVisits: Int = 0,
    @SerialName("month_revenue") val monthRevenue: Long? = null,
    val customers: Int = 0,
    @SerialName("returned_30") val returned30: Int = 0,
    val pending: Int = 0,
)

@Serializable
data class StatusCount(val code: String, val label: String, val count: Int)

@Serializable
data class Appointment(val id: Int, val name: String = "", val phone: String = "", val time: String = "",
                       val service: String = "", val bike: String = "", val title: String = "", val date: DateFa? = null,
                       val status: String = "") {
    /** «آقای سعید مرادی»؛ مثل Appointment.formal_name سرور */
    val display get() = CustomerBrief(0, name = name, title = title).formal.takeIf { name.isNotBlank() } ?: phone
}

/** موتور آماده‌ای که چند روز است مشتری نبرده */
@Serializable
data class LeftBehind(val job: JobBrief, val days: Int = 0, @SerialName("sms_ok") val smsOk: Boolean = true, val balance: Long = 0)

/** پکیج آماده: چند اجرت و قطعه با یک ضربه. price بدون دسترسی «مبلغ‌ها» null است */
@Serializable
data class Pack(val id: Int, val name: String, val text: String = "", val price: Long? = null,
                @SerialName("service_ids") val serviceIds: List<Int> = emptyList())

/** «مثل دفعه قبل»: آخرین کار تحویل‌شده همین موتور */
@Serializable
data class LastJob(val no: Int, val date: DateFa? = null, val text: String = "")

@Serializable
data class Voice(val id: Int, val seconds: Int = 0, val by: String = "", val created: DateFa? = null, val url: String = "")

@Serializable
data class StartBonus(val jobs: Int, val days: Int, val count: Int, val left: Int)

@Serializable
data class Money(@SerialName("in") val income: Long = 0, val out: Long = 0, val cash: Long = 0, val bank: Long = 0)

@Serializable
data class Dashboard(
    val today: DateFa? = null,
    val stats: Stats? = null,
    val statuses: List<StatusCount> = emptyList(),
    @SerialName("open_jobs") val openJobs: List<JobBrief> = emptyList(),
    val appointments: List<Appointment> = emptyList(),
    val requests: List<Appointment> = emptyList(),
    @SerialName("left_behind") val leftBehind: List<LeftBehind> = emptyList(),
    @SerialName("recos_due") val recosDue: Int = 0,
    @SerialName("first_job") val firstJob: Boolean = false,
    @SerialName("start_bonus") val startBonus: StartBonus? = null,
    val money: Money? = null,
)

@Serializable
data class BrandCat(val name: String, val fa: String = "", val iranian: Boolean = false, val models: List<String> = emptyList())

@Serializable
data class ServiceItem(val id: Int, val name: String, val price: Long = 0)

@Serializable
data class Named(val id: Int, val name: String)

@Serializable
data class CodeLabel(val code: String, val label: String, val open: Boolean = false)

@Serializable
data class Catalog(
    val bikes: List<BrandCat> = emptyList(),
    val services: List<ServiceItem> = emptyList(),
    val packages: List<Pack> = emptyList(),
    val technicians: List<Named> = emptyList(),
    val faults: List<String> = emptyList(),
    val checks: List<String> = emptyList(),
    val items: List<String> = emptyList(),
    val statuses: List<CodeLabel> = emptyList(),
    @SerialName("pay_methods") val payMethods: List<CodeLabel> = emptyList(),
    @SerialName("photo_stages") val photoStages: List<CodeLabel> = emptyList(),
    @SerialName("line_kinds") val lineKinds: List<CodeLabel> = emptyList(),
)

@Serializable
data class Line(
    val id: Int,
    val kind: String,
    @SerialName("kind_label") val kindLabel: String = "",
    val description: String = "",
    val qty: Double = 1.0,
    @SerialName("unit_price") val unitPrice: Long = 0,
    val amount: Long = 0,
    @SerialName("part_id") val partId: Int? = null,
    @SerialName("service_id") val serviceId: Int? = null,
)

@Serializable
data class PaymentRow(val id: Int, val amount: Long, val method: String, @SerialName("method_label") val methodLabel: String = "",
                      val date: DateFa? = null, val note: String = "")

@Serializable
data class Photo(val id: Int, val stage: String, @SerialName("stage_label") val stageLabel: String = "", val caption: String = "",
                 val url: String, val created: DateFa? = null)

@Serializable
data class CheckRow(val label: String, val ok: Boolean)

@Serializable
data class TimelineRow(val code: String? = null, val label: String = "", val at: DateFa? = null)

@Serializable
data class Can(val edit: Boolean = false, val pay: Boolean = false, val status: List<String> = emptyList(), val money: Boolean = false,
               val prices: Boolean = true)

@Serializable
data class Job(
    val id: Int,
    val no: Int,
    val status: String,
    @SerialName("status_label") val statusLabel: String = "",
    val date: DateFa? = null,
    val promised: DateFa? = null,
    val late: Boolean = false,
    val urgent: Boolean = false,
    val customer: CustomerBrief,
    val bike: BikeRef,
    val technician: String = "",
    val complaint: String = "",
    val total: Long? = null,
    val km: Long? = null,
    val notes: String = "",
    @SerialName("customer_note") val customerNote: String = "",
    val estimate: Long? = null,
    val discount: Long = 0,
    @SerialName("labor_total") val laborTotal: Long = 0,
    @SerialName("parts_total") val partsTotal: Long = 0,
    @SerialName("grand_total") val grandTotal: Long = 0,
    val paid: Long = 0,
    val balance: Long = 0,
    val lines: List<Line> = emptyList(),
    val payments: List<PaymentRow> = emptyList(),
    val photos: List<Photo> = emptyList(),
    val voices: List<Voice> = emptyList(),
    val repeat: LastJob? = null,
    val checklist: List<CheckRow> = emptyList(),
    @SerialName("items_received") val itemsReceived: List<String> = emptyList(),
    val timeline: List<TimelineRow> = emptyList(),
    val approved: DateFa? = null,
    val delivered: DateFa? = null,
    @SerialName("public_link") val publicLink: String = "",
    @SerialName("web_url") val webUrl: String = "",
    val can: Can = Can(),
    @SerialName("technician_id") val technicianId: Int? = null,
    @SerialName("warranty_days") val warrantyDays: Int? = null,
    @SerialName("is_warranty") val isWarranty: Boolean = false,
)

@Serializable
data class SmsResult(val label: String = "", val ok: Boolean = false, val error: String = "")

@Serializable
data class JobResult(
    val job: Job,
    val created: Boolean = true,
    val sms: SmsResult? = null,
    val notes: List<String> = emptyList(),
    val warning: String = "",
)

@Serializable
data class CancelPart(val id: Int, val description: String, val qty: Double = 1.0)

@Serializable
data class JobSms(val sent: Boolean = false, val error: String = "", val text: String = "", val phone: String = "")

@Serializable
data class Page<T>(val results: List<T> = emptyList(), val page: Int = 1, val pages: Int = 1, val count: Int = 0)

@Serializable
data class CustomerRow(
    val id: Int,
    val name: String = "",
    val phone: String = "",
    @SerialName("sms_consent") val smsConsent: Boolean = true,
    @SerialName("last_visit") val lastVisit: DateFa? = null,
    val bikes: List<String> = emptyList(),
) {
    val display get() = name.ifBlank { phone }
}

@Serializable
data class Bike(val id: Int, val title: String = "", val brand: String = "", val model: String = "", val plate: String = "",
                val km: Long? = null, @SerialName("daily_km") val dailyKm: Int? = null, val last: LastJob? = null)

@Serializable
data class CustomerDetail(
    val id: Int,
    val name: String = "",
    val phone: String = "",
    @SerialName("sms_consent") val smsConsent: Boolean = true,
    val notes: String = "",
    val bikes: List<Bike> = emptyList(),
    val jobs: List<JobBrief> = emptyList(),
    val balance: Long? = null,
    @SerialName("web_url") val webUrl: String = "",
) {
    val display get() = name.ifBlank { phone }
}

@Serializable
data class LookupCustomer(val id: Int, val name: String = "", val title: String = "", val phone: String = "",
                          @SerialName("first_name") val firstName: String = "", @SerialName("last_name") val lastName: String = "")

@Serializable
data class Lookup(val found: Boolean = false, val valid: Boolean = false, val customer: LookupCustomer? = null,
                  val bikes: List<Bike> = emptyList(), val plates: List<PlateHit> = emptyList())

/** نتیجه جستجو با پلاک */
@Serializable
data class PlateHit(val bike: Bike, val customer: CustomerBrief)

/** جواب اسکن: برچسب موتور، رسید پذیرش یا بارکد قطعه (crm/scan.py) */
@Serializable
data class Scanned(
    val type: String = "none",
    val id: Int = 0,
    val title: String = "",
    val url: String = "",
    val message: String = "",
    val code: String = "",
    val bike: Bike? = null,
    val customer: CustomerBrief? = null,
    val last: LastJob? = null,
    @SerialName("open_job") val openJob: Int? = null,
)

/** نتیجه تأیید یا رد درخواست نوبت؛ sms == "phone" یعنی متن را از همین گوشی بفرستید */
@Serializable
data class Decision(val sms: String = "", val error: String = "", val text: String = "", val phone: String = "")

@Serializable
data class Evening(val text: String = "", @SerialName("web_url") val webUrl: String = "/evening/", val quiet: Boolean = false)

@Serializable
data class Part(val id: Int, val name: String, val code: String = "", val price: Long? = null, val stock: Double = 0.0,
                val unit: String = "")

@Serializable
data class Parts(val results: List<Part> = emptyList())

@Serializable
data class SearchBike(val id: Int, val title: String = "", val plate: String = "", val customer: CustomerBrief)

@Serializable
data class SearchResult(
    val customers: List<CustomerBrief> = emptyList(),
    val jobs: List<JobBrief> = emptyList(),
    val bikes: List<SearchBike> = emptyList(),
    val parts: List<Part> = emptyList(),
)

@Serializable
data class Reminder(val id: Int, val customer: CustomerBrief, val bike: String = "", val service: String = "",
                    val due: DateFa? = null, val message: String = "", val status: String = "")

@Serializable
data class Reco(val id: Int, val customer: CustomerBrief, val bike: String = "", val text: String = "",
                val estimate: Long = 0, val message: String = "")

@Serializable
data class Due(val auto: Boolean = false, val reminders: List<Reminder> = emptyList(), val recos: List<Reco> = emptyList())

@Serializable
data class SendAll(val sent: Int = 0, val failed: Int = 0)

@Serializable
data class WebLink(val url: String)

@Serializable
data class AppRelease(
    @SerialName("version_code") val versionCode: Int = 0,
    @SerialName("version_name") val versionName: String = "",
    val notes: String = "",
    val url: String = "",
    val size: Long = 0,
    val sha256: String = "",
    /** نسخه‌های قدیمی‌تر از این دیگر با سرور کار نمی‌کنند؛ «بعداً» ندارند */
    @SerialName("min_app") val minApp: Int = 0,
)

// ---------- صندوق، هزینه‌ها، بدهکاران (فقط مدیر) ----------

@Serializable
data class MonthInfo(val label: String = "", val offset: Int = 0, val prev: Int = -1, val next: Int? = null)

@Serializable
data class Balances(val cash: Long = 0, val bank: Long = 0)

@Serializable
data class DayMoney(@SerialName("in") val income: Long = 0, val out: Long = 0, @SerialName("cash_in") val cashIn: Long = 0)

/** یک ردیف دفتر صندوق؛ مبلغ مثبت = ورود، منفی = خروج */
@Serializable
data class BookRow(
    val title: String = "", val sub: String = "", val kind: String = "", val date: DateFa? = null, val account: String = "",
    @SerialName("account_label") val accountLabel: String = "", val amount: Long = 0, val balance: Long = 0,
    val job: Int? = null, val move: Int? = null, @SerialName("web_url") val webUrl: String = "",
)

@Serializable
data class CashBook(
    val balances: Balances = Balances(), val today: DayMoney = DayMoney(), val month: MonthInfo = MonthInfo(),
    val account: String = "", val opening: Long = 0, val closing: Long = 0,
    @SerialName("total_in") val totalIn: Long = 0, @SerialName("total_out") val totalOut: Long = 0,
    val rows: List<BookRow> = emptyList(), val more: Int = 0,
    @SerialName("closed_today") val closedToday: Boolean = false, val kinds: List<CodeLabel> = emptyList(),
)

@Serializable
data class Closing(val id: Int, val at: DateFa? = null, val expected: Long = 0, val counted: Long = 0,
                   val difference: Long = 0, val note: String = "", val by: String = "")

@Serializable
data class CloseInfo(
    val expected: Long = 0, val opening: Long = 0, @SerialName("cash_in") val cashIn: Long = 0,
    @SerialName("cash_out") val cashOut: Long = 0, val adjusted: Long = 0,
    @SerialName("closed_today") val closedToday: Boolean = false, val closings: List<Closing> = emptyList(),
)

@Serializable
data class CloseResult(val expected: Long = 0, val counted: Long = 0, val difference: Long = 0)

@Serializable
data class ExpenseRow(
    val id: Int, val category: String = "", val amount: Long = 0, val date: DateFa? = null, val account: String = "",
    @SerialName("account_label") val accountLabel: String = "", val technician: String = "", val note: String = "",
    val photo: String = "",
)

@Serializable
data class CategorySum(val name: String = "", val amount: Long = 0)

@Serializable
data class Expenses(
    val month: MonthInfo = MonthInfo(), val total: Long = 0,
    @SerialName("by_category") val byCategory: List<CategorySum> = emptyList(),
    val rows: List<ExpenseRow> = emptyList(), val more: Int = 0,
    val categories: List<Named> = emptyList(), val technicians: List<Named> = emptyList(),
)

@Serializable
data class Saved(val id: Int = 0, val warning: String = "")

@Serializable
data class UnpaidJob(val id: Int, val no: Int = 0, val date: DateFa? = null, val bike: String = "", val balance: Long = 0)

@Serializable
data class Debtor(val customer: CustomerBrief, val balance: Long = 0, val message: String = "", val jobs: List<UnpaidJob> = emptyList())

@Serializable
data class Debtors(val total: Long = 0, val results: List<Debtor> = emptyList())

@Serializable
data class Approval(
    val id: Int,
    val no: Int,
    val customer: CustomerBrief,
    val bike: BikeRef,
    val total: Long? = null,
    val at: DateFa? = null,
)

@Serializable
data class Events(val now: String = "", val approvals: List<Approval> = emptyList(),
                  val requests: List<Appointment> = emptyList())

@Serializable
data class DeviceRow(val id: Int, val user: String = "", val device: String = "", val created: DateFa? = null,
                     @SerialName("last_used") val lastUsed: DateFa? = null, val current: Boolean = false)

@Serializable
data class Devices(val devices: List<DeviceRow> = emptyList())

/** کارت کامل → خلاصه برای فهرست‌ها */
fun Job.brief() = JobBrief(id = id, no = no, status = status, statusLabel = statusLabel, date = date, promised = promised,
    late = late, urgent = urgent, customer = customer, bike = bike, technician = technician, complaint = complaint.take(140),
    total = total)

/** آمار داشبورد؛ کسی که «آمار» را نمی‌بیند (تعمیرکار) از شمارش کارهای خودش */
val Dashboard.counts: Stats
    get() = stats ?: Stats(openJobs = statuses.sumOf { it.count },
        readyJobs = statuses.firstOrNull { it.code == "ready" }?.count ?: 0)
