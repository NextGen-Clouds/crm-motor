package ir.pistonlabs.app.ui.screens

import android.graphics.BitmapFactory
import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.automirrored.rounded.ReceiptLong
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.AccountBalance
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Build
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.ChevronLeft
import androidx.compose.material.icons.rounded.ChevronRight
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.DeleteOutline
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material.icons.rounded.LocalShipping
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.MoneyOff
import androidx.compose.material.icons.rounded.Payments
import androidx.compose.material.icons.rounded.PhotoCamera
import androidx.compose.material.icons.rounded.PointOfSale
import androidx.compose.material.icons.rounded.Sms
import androidx.compose.material.icons.rounded.SwapHoriz
import androidx.compose.material.icons.rounded.Wallet
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.Account
import ir.pistonlabs.app.data.BookRow
import ir.pistonlabs.app.data.CashBook
import ir.pistonlabs.app.data.CloseInfo
import ir.pistonlabs.app.data.CloseResult
import ir.pistonlabs.app.data.Debtor
import ir.pistonlabs.app.data.Debtors
import ir.pistonlabs.app.data.ExpenseRow
import ir.pistonlabs.app.data.Expenses
import ir.pistonlabs.app.data.MonthInfo
import ir.pistonlabs.app.ui.components.Avatar
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.EmptyState
import ir.pistonlabs.app.ui.components.ErrorState
import ir.pistonlabs.app.ui.components.Load
import ir.pistonlabs.app.ui.components.LoadingList
import ir.pistonlabs.app.ui.components.MoneyText
import ir.pistonlabs.app.ui.components.Pill
import ir.pistonlabs.app.ui.components.PistonTopBar
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.SecondaryButton
import ir.pistonlabs.app.ui.components.SectionTitle
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.components.rememberPhotoCamera
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Images
import ir.pistonlabs.app.util.Intents
import ir.pistonlabs.app.util.Jalali
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.UUID

/*
 * صندوق، هزینه‌ها و بدهکاران (فقط مدیر؛ سرور هم همین را بررسی می‌کند).
 * هر فرم یک شناسه یک‌بارمصرف دارد: اگر اینترنت وسط ثبت قطع شد و دوباره زده شد، پول دو بار ثبت نمی‌شود.
 */

private val ACCOUNTS = listOf("cash" to "صندوق (نقد)", "bank" to "بانک / کارت")
private val DAYS = listOf("امروز" to 0, "دیروز" to -1, "پریروز" to -2)
private val METHODS = listOf("cash" to "نقد", "pos" to "کارت‌خوان", "transfer" to "کارت‌به‌کارت")

private fun jalali(days: Int) = Fa.en(Jalali.daysFromToday(days).toString())
// ⁦…⁩ : علامت همیشه سمت چپ عدد بماند
private fun signed(amount: Long) = "\u2066" + (if (amount >= 0) "+" else "−") + Fa.money(kotlin.math.abs(amount)) + "\u2069"

/** صفحه‌ای که با خواندن از سرور پر می‌شود: بار اول، کشیدن برای تازه کردن، خطا */
private class Loader<T>(private val scope: kotlinx.coroutines.CoroutineScope, private val fetch: suspend () -> T) {
    var state by mutableStateOf<Load<T>>(Load.Loading)
    private var job: Job? = null
    val data get() = (state as? Load.Ready)?.data

    fun load(quiet: Boolean = false) {
        (state as? Load.Ready)?.let { state = it.copy(refreshing = !quiet) }
        job?.cancel() // ماه یا حساب عوض شد؛ جواب قبلی نباید بعد از جواب تازه بنشیند
        job = scope.launch(Dispatchers.Main.immediate) { // نوشتن وضعیت صفحه همیشه روی نخ اصلی
            val result = runCatching { fetch() }
            if (!isActive) return@launch
            result.onSuccess { state = Load.Ready(it) }
                .onFailure { e -> state = (state as? Load.Ready)?.copy(refreshing = false) ?: Load.Failed(e.asApi()) }
        }
    }

    fun retry() { state = Load.Loading; load() }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun <T> LoaderBox(loader: Loader<T>, modifier: Modifier, content: @Composable (T) -> Unit) {
    when (val s = loader.state) {
        is Load.Loading -> LoadingList(5, modifier)
        is Load.Failed -> ErrorState(s.error, { loader.retry() }, modifier)
        is Load.Ready -> PullToRefreshBox(s.refreshing, { loader.load() }, modifier.fillMaxSize()) { content(s.data) }
    }
}

/** ماه قبل / ماه بعد (راست‌به‌چپ: فلش راست = عقب) */
@Composable
private fun MonthBar(month: MonthInfo, onMonth: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        IconButton(onClick = { onMonth(month.prev) }) { Icon(Icons.Rounded.ChevronRight, "ماه قبل") }
        Text(Fa.digits(month.label), style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f),
            textAlign = androidx.compose.ui.text.style.TextAlign.Center)
        IconButton(onClick = { month.next?.let(onMonth) }, enabled = month.next != null) { Icon(Icons.Rounded.ChevronLeft, "ماه بعد") }
    }
}

@Composable
private fun <K> Segments(options: List<Pair<K, String>>, selected: K, onSelect: (K) -> Unit) {
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        options.forEachIndexed { i, (code, label) ->
            SegmentedButton(selected == code, { onSelect(code) }, SegmentedButtonDefaults.itemShape(i, options.size)) {
                Text(label, maxLines = 1, style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Sheet(title: String, onDismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(horizontal = 20.dp).navigationBarsPadding().imePadding().verticalScroll(rememberScrollState())) {
            Text(title, style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(14.dp))
            content()
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun SheetError(text: String?) {
    if (text != null) Text(text, color = Brand.Rose, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 10.dp))
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun DayChips(day: Int, onDay: (Int) -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        DAYS.forEach { (label, value) -> FilterChip(day == value, { onDay(value) }, label = { Text(label) }) }
    }
}

@Composable
private fun DeleteAsk(text: String, onDismiss: () -> Unit, onDelete: () -> Unit) = AlertDialog(
    onDismissRequest = onDismiss,
    title = { Text("حذف شود؟") },
    text = { Text(text) },
    confirmButton = { TextButton(onClick = { onDismiss(); onDelete() }) { Text("حذف", color = Brand.Rose) } },
    dismissButton = { TextButton(onClick = onDismiss) { Text("نه") } },
)

// ---------- صندوق و بانک ----------

private fun kindIcon(kind: String): ImageVector = when (kind) {
    "job" -> Icons.Rounded.Build
    "sale" -> Icons.Rounded.PointOfSale
    "supplier" -> Icons.Rounded.LocalShipping
    "expense" -> Icons.AutoMirrored.Rounded.ReceiptLong
    "closing" -> Icons.Rounded.Lock
    else -> Icons.Rounded.SwapHoriz
}

@Composable
fun MoneyScreen(c: Container, nav: Nav, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var month by rememberSaveable { mutableIntStateOf(0) }
    var account by rememberSaveable { mutableStateOf("") }
    var sheet by remember { mutableStateOf("") }
    var ask by remember { mutableStateOf<BookRow?>(null) }
    val loader = remember { Loader(scope) { c.api.money(month, account) } }
    LaunchedEffect(month, account) { loader.load() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snack) },
        topBar = {
            PistonTopBar("صندوق و بانک", onBack = onBack) {
                IconButton(onClick = { nav.web("/money/", "صندوق و بانک") }) { Icon(Icons.AutoMirrored.Rounded.OpenInNew, "نسخه کامل") }
            }
        },
    ) { inner ->
        LoaderBox(loader, Modifier.padding(inner)) { d ->
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 32.dp)) {
                item { BalanceCards(d) }
                item {
                    Spacer(Modifier.height(12.dp))
                    if (d.closedToday) SecondaryButton("صندوق امروز بسته شده ✓", { sheet = "close" }, Modifier.fillMaxWidth(), icon = Icons.Rounded.Lock)
                    else PrimaryButton("بستن صندوق امروز", { sheet = "close" }, Modifier.fillMaxWidth(), icon = Icons.Rounded.Lock)
                    Spacer(Modifier.height(8.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        SecondaryButton("جابه‌جایی پول", { sheet = "move" }, Modifier.weight(1f), icon = Icons.Rounded.SwapHoriz)
                        SecondaryButton("هزینه‌ها", { nav.expenses() }, Modifier.weight(1f), icon = Icons.AutoMirrored.Rounded.ReceiptLong)
                    }
                }
                item {
                    Spacer(Modifier.height(16.dp))
                    CardBox(padding = PaddingValues(12.dp, 6.dp, 12.dp, 14.dp)) {
                        MonthBar(d.month) { month = it }
                        Segments(listOf("" to "همه", "cash" to "صندوق", "bank" to "بانک"), account) { account = it }
                        Spacer(Modifier.height(12.dp))
                        Row {
                            Sum("مانده اول", Fa.money(d.opening), Modifier.weight(1f))
                            Sum("ورود", Fa.money(d.totalIn), Modifier.weight(1f), Brand.Green)
                            Sum("خروج", Fa.money(d.totalOut), Modifier.weight(1f), Brand.Rose)
                        }
                    }
                    Spacer(Modifier.height(4.dp))
                }
                if (d.rows.isEmpty()) item { EmptyState(Icons.Rounded.Wallet, "در این ماه گردش پولی نیست") }
                d.rows.groupBy { it.date?.fa }.forEach { (day, rows) ->
                    item(key = "d$day") {
                        Text(Jalali.pretty(day), style = MaterialTheme.typography.labelLarge, color = LocalExtra.current.muted,
                            modifier = Modifier.padding(top = 14.dp, bottom = 6.dp))
                    }
                    item(key = "g$day") {
                        CardBox(padding = PaddingValues(vertical = 4.dp)) {
                            rows.forEachIndexed { i, row ->
                                if (i > 0) HorizontalDivider(Modifier.padding(horizontal = 14.dp), color = LocalExtra.current.line)
                                BookLine(row, onClick = when {
                                    row.job != null -> { { nav.job(row.job) } }
                                    row.move != null -> { { ask = row } }
                                    row.kind == "expense" -> { { nav.expenses() } }
                                    row.kind == "closing" -> { { sheet = "close" } }
                                    row.webUrl.isNotBlank() -> { { nav.web(row.webUrl, row.title) } }
                                    else -> null
                                })
                            }
                        }
                    }
                }
                if (d.more > 0) item {
                    TextButton(onClick = { nav.web("/money/?m=$month", "صندوق و بانک") }) { Text("${Fa.digits(d.more)} ردیف قدیمی‌تر در نسخه کامل") }
                }
            }
        }
    }

    when (sheet) {
        "move" -> MoveSheet(c, loader.data, { sheet = "" }) { sheet = ""; loader.load(); scope.launch { snack.showSnackbar("ثبت شد.") } }
        "close" -> CloseSheet(c, { sheet = "" }) { loader.load(quiet = true) }
    }
    ask?.let { row ->
        DeleteAsk("«${row.title}» به مبلغ ${Fa.money(kotlin.math.abs(row.amount))} تومان از دفتر پاک می‌شود.", { ask = null }) {
            scope.launch {
                runCatching { c.api.deleteMove(row.move ?: 0) }
                    .onSuccess { loader.load(); snack.showSnackbar("حذف شد.") }
                    .onFailure { snack.showSnackbar(it.asApi().message) }
            }
        }
    }
}

@Composable
private fun Sum(label: String, value: String, modifier: Modifier, color: Color = Color.Unspecified) = Column(modifier) {
    Text(label, style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted)
    Text(value, style = MaterialTheme.typography.titleSmall, color = color, maxLines = 1)
}

@Composable
private fun BalanceCards(d: CashBook) {
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Balance("پول نقد صندوق", d.balances.cash, Icons.Rounded.Wallet, Brand.Orange600, Modifier.weight(1f))
        Balance("حساب بانکی", d.balances.bank, Icons.Rounded.AccountBalance, Brand.Blue, Modifier.weight(1f))
    }
    Spacer(Modifier.height(10.dp))
    CardBox(padding = PaddingValues(14.dp, 10.dp)) {
        Row {
            Sum("ورودی امروز", Fa.money(d.today.income), Modifier.weight(1f), Brand.Green)
            Sum("از این نقد", Fa.money(d.today.cashIn), Modifier.weight(1f))
            Sum("خروجی امروز", Fa.money(d.today.out), Modifier.weight(1f), Brand.Rose)
        }
    }
}

@Composable
private fun Balance(label: String, amount: Long, icon: ImageVector, color: Color, modifier: Modifier) =
    CardBox(modifier, padding = PaddingValues(14.dp)) {
        Icon(icon, null, tint = color)
        Spacer(Modifier.height(6.dp))
        Text(label, style = MaterialTheme.typography.labelMedium, color = LocalExtra.current.muted)
        Text(Fa.money(amount), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Black, maxLines = 1,
            color = if (amount < 0) Brand.Rose else Color.Unspecified)
        Text("تومان", style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted)
    }

@Composable
private fun BookLine(row: BookRow, onClick: (() -> Unit)?) {
    val color = if (row.amount >= 0) Brand.Green else Brand.Rose
    Row(Modifier.fillMaxWidth().let { if (onClick != null) it.clickable(onClick = onClick) else it }.padding(14.dp, 10.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(36.dp).clip(CircleShape).background(color.copy(alpha = 0.12f)), contentAlignment = Alignment.Center) {
            Icon(kindIcon(row.kind), null, tint = color, modifier = Modifier.size(18.dp))
        }
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Text(Fa.digits(row.title), style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(listOf(row.accountLabel, Fa.digits(row.sub)).filter { it.isNotBlank() }.joinToString(" · "),
                style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Spacer(Modifier.width(8.dp))
        Column(horizontalAlignment = Alignment.End) {
            Text(signed(row.amount), color = color, style = MaterialTheme.typography.titleSmall)
            Text("مانده ${Fa.money(row.balance)}", style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun MoveSheet(c: Container, book: CashBook?, onDismiss: () -> Unit, onDone: () -> Unit) {
    val scope = rememberCoroutineScope()
    val key = remember { UUID.randomUUID().toString() }
    var kind by remember { mutableStateOf("to_bank") }
    var amount by remember { mutableStateOf("") }
    var account by remember { mutableStateOf("cash") }
    var day by remember { mutableIntStateOf(0) }
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val value = Fa.parseLong(amount) ?: 0

    Sheet("جابه‌جایی پول", onDismiss) {
        Text("واریز صندوق به بانک، برداشت شخصی، یا پولی که از بیرون آمد.", style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.muted)
        Spacer(Modifier.height(8.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            val kinds = book?.kinds?.map { it.code to it.label }?.takeIf { it.isNotEmpty() } ?: listOf("in" to "دریافت متفرقه / آورده",
                "out" to "برداشت شخصی", "to_bank" to "واریز صندوق به بانک", "to_cash" to "برداشت از بانک به صندوق")
            kinds.sortedByDescending { it.first.startsWith("to_") }.forEach { (code, label) ->
                FilterChip(kind == code, { kind = code }, label = { Text(label) })
            }
        }
        Spacer(Modifier.height(10.dp))
        Field(amount, { amount = it }, "مبلغ (تومان)", KeyboardType.Number, money = true)
        if (kind == "in" || kind == "out") {
            Spacer(Modifier.height(12.dp))
            Segments(ACCOUNTS, account) { account = it }
        }
        Spacer(Modifier.height(8.dp))
        DayChips(day) { day = it }
        Spacer(Modifier.height(8.dp))
        Field(note, { note = it }, "توضیح (اختیاری)")
        SheetError(error)
        Spacer(Modifier.height(14.dp))
        PrimaryButton("ثبت", icon = Icons.Rounded.Check, modifier = Modifier.fillMaxWidth(), loading = busy, enabled = value > 0, onClick = {
            busy = true; error = null
            scope.launch {
                runCatching {
                    c.api.addMove(buildJsonObject {
                        put("kind", kind); put("amount", value.toString()); put("account", account)
                        put("date", jalali(day)); put("note", note.trim()); put("submission_id", key)
                    })
                }.onSuccess { onDone() }.onFailure { error = it.asApi().message }
                busy = false
            }
        })
    }
}

/** شمردن پول کشو و مقایسه با حساب برنامه */
@Composable
private fun CloseSheet(c: Container, onDismiss: () -> Unit, onClosed: () -> Unit) {
    val scope = rememberCoroutineScope()
    val key = remember { UUID.randomUUID().toString() }
    var info by remember { mutableStateOf<CloseInfo?>(null) }
    var counted by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var result by remember { mutableStateOf<CloseResult?>(null) }
    LaunchedEffect(Unit) { runCatching { c.api.closeInfo() }.onSuccess { info = it }.onFailure { error = it.asApi().message } }

    Sheet("بستن صندوق امروز", onDismiss) {
        val r = result
        val d = info
        if (r != null) {
            val color = when { r.difference == 0L -> Brand.Green; r.difference < 0 -> Brand.Rose; else -> Brand.Amber }
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.CheckCircle, null, tint = color, modifier = Modifier.size(34.dp))
                Spacer(Modifier.width(12.dp))
                Column {
                    Text("صندوق بسته شد", style = MaterialTheme.typography.titleMedium)
                    Text(when {
                        r.difference == 0L -> "پول صندوق با برنامه یکی است."
                        r.difference < 0 -> "کسری ${Fa.money(-r.difference)} تومان در دفتر صندوق ثبت شد."
                        else -> "اضافه ${Fa.money(r.difference)} تومان در دفتر صندوق ثبت شد."
                    }, color = LocalExtra.current.ink2)
                }
            }
            Spacer(Modifier.height(16.dp))
            PrimaryButton("باشه", onDismiss, Modifier.fillMaxWidth())
            return@Sheet
        }
        if (d == null) {
            if (error == null) LoadingList(2) else SheetError(error)
            return@Sheet
        }
        if (d.closedToday) {
            Pill("امروز یک بار بسته شده؛ اگر لازم است دوباره بشمارید", Brand.Amber)
            Spacer(Modifier.height(10.dp))
        }
        CardBox(padding = PaddingValues(14.dp)) {
            Text("طبق برنامه باید در کشو باشد", style = MaterialTheme.typography.labelMedium, color = LocalExtra.current.muted)
            MoneyText(d.expected, big = true)
            Spacer(Modifier.height(8.dp))
            Row {
                Sum("اول امروز", Fa.money(d.opening), Modifier.weight(1f))
                Sum("ورود نقد", Fa.money(d.cashIn), Modifier.weight(1f), Brand.Green)
                Sum("خروج نقد", Fa.money(d.cashOut), Modifier.weight(1f), Brand.Rose)
            }
        }
        Spacer(Modifier.height(12.dp))
        Field(counted, { counted = it }, "پولی که شمردید (تومان)", KeyboardType.Number, money = true)
        Text("پول کارت‌خوان را حساب نکنید.", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
        val value = Fa.parseLong(counted)
        if (value != null) {
            val diff = value - d.expected
            Spacer(Modifier.height(8.dp))
            Pill(when { diff == 0L -> "درست است"; diff < 0 -> "کسری ${Fa.money(-diff)} تومان"; else -> "اضافه ${Fa.money(diff)} تومان" },
                when { diff == 0L -> Brand.Green; diff < 0 -> Brand.Rose; else -> Brand.Amber })
        }
        Spacer(Modifier.height(8.dp))
        Field(note, { note = it }, "توضیح (اختیاری)")
        SheetError(error)
        Spacer(Modifier.height(14.dp))
        PrimaryButton("بستن صندوق", icon = Icons.Rounded.Lock, modifier = Modifier.fillMaxWidth(), loading = busy, enabled = value != null, onClick = {
            busy = true; error = null
            scope.launch {
                runCatching {
                    c.api.closeCash(buildJsonObject {
                        put("counted", (value ?: 0).toString()); put("note", note.trim()); put("submission_id", key)
                    })
                }.onSuccess { result = it; onClosed() }.onFailure { error = it.asApi().message }
                busy = false
            }
        })
        if (d.closings.isNotEmpty()) {
            SectionTitle("دفعه‌های قبل")
            d.closings.take(5).forEach { x ->
                Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(Jalali.pretty(x.at?.fa) + (x.at?.time?.let { " · ${Fa.digits(it)}" } ?: ""), style = MaterialTheme.typography.titleSmall)
                        Text("شمرده ${Fa.money(x.counted)}" + if (x.note.isNotBlank()) " · ${x.note}" else "", maxLines = 1, overflow = TextOverflow.Ellipsis,
                            style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                    }
                    Text(when { x.difference == 0L -> "درست"; else -> signed(x.difference) }, style = MaterialTheme.typography.labelLarge,
                        color = when { x.difference == 0L -> Brand.Green; x.difference < 0 -> Brand.Rose; else -> Brand.Amber })
                }
            }
        }
    }
}

// ---------- هزینه‌ها ----------

@Composable
fun ExpensesScreen(c: Container, account: Account, nav: Nav, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var month by rememberSaveable { mutableIntStateOf(0) }
    var adding by remember { mutableStateOf(false) }
    var ask by remember { mutableStateOf<ExpenseRow?>(null) }
    var photo by remember { mutableStateOf<String?>(null) }
    val loader = remember { Loader(scope) { c.api.expenses(month) } }
    LaunchedEffect(month) { loader.load() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snack) },
        topBar = {
            PistonTopBar("هزینه‌ها", onBack = onBack) {
                IconButton(onClick = { nav.web("/expenses/", "هزینه‌ها") }) { Icon(Icons.AutoMirrored.Rounded.OpenInNew, "نسخه کامل") }
            }
        },
        bottomBar = {
            if (loader.data != null) PrimaryButton("ثبت هزینه", { adding = true },
                Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp, 8.dp), icon = Icons.Rounded.Add)
        },
    ) { inner ->
        LoaderBox(loader, Modifier.padding(inner)) { d ->
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                item {
                    CardBox(padding = PaddingValues(12.dp, 6.dp, 12.dp, 14.dp)) {
                        MonthBar(d.month) { month = it }
                        Text("جمع هزینه‌های این ماه", style = MaterialTheme.typography.labelMedium, color = LocalExtra.current.muted)
                        MoneyText(d.total, big = true, color = if (d.total > 0) Brand.Rose else Color.Unspecified)
                        d.byCategory.take(5).forEach { x ->
                            Spacer(Modifier.height(10.dp))
                            Row {
                                Text(x.name, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                                Text(Fa.money(x.amount), style = MaterialTheme.typography.labelMedium)
                            }
                            LinearProgressIndicator({ if (d.total > 0) x.amount.toFloat() / d.total else 0f },
                                Modifier.fillMaxWidth().height(6.dp).clip(CircleShape), color = Brand.Amber, trackColor = LocalExtra.current.soft,
                                drawStopIndicator = {})
                        }
                    }
                }
                if (d.rows.isEmpty()) item { EmptyState(Icons.AutoMirrored.Rounded.ReceiptLong, "هزینه‌ای ثبت نشده", "اجاره، قبض، ابزار، حقوق و هر خرج دیگر.") }
                items(d.rows, key = { it.id }) { e ->
                    CardBox(padding = PaddingValues(14.dp, 10.dp, 6.dp, 10.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text(e.category, style = MaterialTheme.typography.titleSmall)
                                Text(listOf(Jalali.pretty(e.date?.fa), e.accountLabel, e.technician, e.note).filter { it.isNotBlank() }.joinToString(" · "),
                                    style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted, maxLines = 2, overflow = TextOverflow.Ellipsis)
                            }
                            Text(Fa.money(e.amount), style = MaterialTheme.typography.titleMedium, color = Brand.Rose)
                            if (e.photo.isNotBlank()) IconButton(onClick = { photo = e.photo }) { Icon(Icons.Rounded.Image, "عکس رسید", tint = Brand.Blue) }
                            IconButton(onClick = { ask = e }) { Icon(Icons.Rounded.DeleteOutline, "حذف", tint = LocalExtra.current.muted) }
                        }
                    }
                }
                if (d.more > 0) item {
                    TextButton(onClick = { nav.web("/expenses/?m=$month", "هزینه‌ها") }) { Text("${Fa.digits(d.more)} هزینه دیگر در نسخه کامل") }
                }
            }
        }
    }

    loader.data?.takeIf { adding }?.let { d ->
        ExpenseSheet(c, d, { adding = false }) { warning ->
            adding = false
            if (month == 0) loader.load() else month = 0
            scope.launch { snack.showSnackbar(warning.ifBlank { "هزینه ثبت شد." }) }
        }
    }
    ask?.let { e ->
        DeleteAsk("هزینه «${e.category}» به مبلغ ${Fa.money(e.amount)} تومان پاک می‌شود.", { ask = null }) {
            scope.launch {
                runCatching { c.api.deleteExpense(e.id) }
                    .onSuccess { loader.load(); snack.showSnackbar("حذف شد.") }
                    .onFailure { snack.showSnackbar(it.asApi().message) }
            }
        }
    }
    photo?.let { path ->
        AlertDialog(onDismissRequest = { photo = null }, title = { Text("عکس رسید") }, confirmButton = { TextButton(onClick = { photo = null }) { Text("بستن") } },
            text = {
                AsyncImage("https://${account.host}$path", "عکس رسید", contentScale = ContentScale.Fit,
                    modifier = Modifier.fillMaxWidth().heightIn(min = 200.dp, max = 480.dp).clip(RoundedCornerShape(12.dp)).background(LocalExtra.current.soft))
            })
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ExpenseSheet(c: Container, d: Expenses, onDismiss: () -> Unit, onDone: (String) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val key = remember { UUID.randomUUID().toString() }
    var category by remember { mutableStateOf<Int?>(null) }
    var amount by remember { mutableStateOf("") }
    var account by remember { mutableStateOf("cash") }
    var day by remember { mutableIntStateOf(0) }
    var technician by remember { mutableStateOf<Int?>(null) }
    var note by remember { mutableStateOf("") }
    var photo by remember { mutableStateOf<ByteArray?>(null) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val value = Fa.parseLong(amount) ?: 0

    fun take(uri: Uri?) {
        if (uri != null) scope.launch {
            photo = withContext(Dispatchers.IO) { Images.compress(context, uri) }
            if (photo == null) error = "این عکس باز نشد؛ یکی دیگر انتخاب کنید."
        }
    }
    val camera = rememberPhotoCamera { take(it) }
    val gallery = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { take(it) }

    Sheet("ثبت هزینه", onDismiss) {
        Field(amount, { amount = it }, "مبلغ (تومان)", KeyboardType.Number, money = true)
        Spacer(Modifier.height(12.dp))
        Text("برای چه؟", style = MaterialTheme.typography.labelLarge)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            d.categories.forEach { x -> FilterChip(category == x.id, { category = x.id }, label = { Text(x.name) }) }
        }
        Spacer(Modifier.height(10.dp))
        Segments(ACCOUNTS, account) { account = it }
        Spacer(Modifier.height(8.dp))
        DayChips(day) { day = it }
        if (d.technicians.isNotEmpty()) {
            Spacer(Modifier.height(8.dp))
            Text("پرداخت به تعمیرکار؟ (اختیاری)", style = MaterialTheme.typography.labelLarge)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                d.technicians.forEach { t -> FilterChip(technician == t.id, { technician = if (technician == t.id) null else t.id }, label = { Text(t.name) }) }
            }
        }
        Spacer(Modifier.height(8.dp))
        Field(note, { note = it }, "توضیح (اختیاری)")
        Spacer(Modifier.height(10.dp))
        val bytes = photo
        if (bytes == null) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            SecondaryButton("عکس رسید", { camera() }, Modifier.weight(1f), icon = Icons.Rounded.PhotoCamera)
            SecondaryButton("از گالری", { gallery.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                Modifier.weight(1f), icon = Icons.Rounded.Image)
        } else Row(verticalAlignment = Alignment.CenterVertically) {
            val image = remember(bytes) { BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap() }
            if (image != null) Image(image, "عکس رسید", Modifier.size(64.dp).clip(RoundedCornerShape(12.dp)), contentScale = ContentScale.Crop)
            Spacer(Modifier.width(10.dp))
            Text("عکس رسید همراه هزینه می‌رود.", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
            IconButton(onClick = { photo = null }) { Icon(Icons.Rounded.Close, "برداشتن عکس") }
        }
        SheetError(error)
        Spacer(Modifier.height(14.dp))
        PrimaryButton(if (category == null && value > 0) "بنویسید برای چه بود" else "ثبت هزینه", icon = Icons.Rounded.Check,
            modifier = Modifier.fillMaxWidth(), loading = busy, enabled = value > 0 && category != null, onClick = {
                busy = true; error = null
                scope.launch {
                    runCatching {
                        c.api.addExpense(mapOf("category" to category.toString(), "amount" to value.toString(), "date" to jalali(day),
                            "account" to account, "technician" to (technician?.toString() ?: ""), "note" to note.trim(), "submission_id" to key), photo)
                    }.onSuccess { onDone(it.warning) }.onFailure { error = it.asApi().message }
                    busy = false
                }
            })
    }
}

// ---------- بدهکاران ----------

@Composable
fun DebtorsScreen(c: Container, nav: Nav, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var q by rememberSaveable { mutableStateOf("") }
    var pay by remember { mutableStateOf<Debtor?>(null) }
    val loader = remember { Loader<Debtors>(scope) { c.api.debtors() } }
    LaunchedEffect(Unit) { loader.load() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snack) },
        topBar = { PistonTopBar("بدهکاران", onBack = onBack, subtitle = "کارهای تحویل‌شده‌ای که کامل تسویه نشده") },
    ) { inner ->
        LoaderBox(loader, Modifier.padding(inner)) { d ->
            val word = Fa.en(q.trim())
            val rows = d.results.filter { word.isBlank() || it.customer.name.contains(q.trim()) || it.customer.phone.contains(word) }
            LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 32.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (d.results.isEmpty()) item { EmptyState(Icons.Rounded.CheckCircle, "هیچ مشتری بدهکاری نیست 👌") }
                else item {
                    CardBox {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Column(Modifier.weight(1f)) {
                                Text("جمع طلب از ${Fa.digits(d.results.size)} مشتری", style = MaterialTheme.typography.labelMedium, color = LocalExtra.current.muted)
                                MoneyText(d.total, big = true, color = Brand.Rose)
                            }
                            Icon(Icons.Rounded.MoneyOff, null, tint = Brand.Rose, modifier = Modifier.size(30.dp))
                        }
                    }
                }
                if (d.results.size > 7) item { SearchField(q, { q = it }, "نام یا موبایل") }
                items(rows, key = { it.customer.id }) { r ->
                    CardBox(Modifier.animateItem(), padding = PaddingValues(14.dp)) {
                        Row(Modifier.clickable { nav.customer(r.customer.id) }, verticalAlignment = Alignment.CenterVertically) {
                            Avatar(r.customer.display, key = r.customer.phone)
                            Spacer(Modifier.width(10.dp))
                            Column(Modifier.weight(1f)) {
                                Text(r.customer.display, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                Text(r.jobs.firstOrNull()?.let { j -> "از ${Jalali.pretty(j.date?.fa)}" + if (r.jobs.size > 1) " · ${Fa.digits(r.jobs.size)} کار" else "" }
                                    ?: Fa.digits(r.customer.phone), style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                            }
                            MoneyText(r.balance, color = Brand.Rose)
                        }
                        Spacer(Modifier.height(10.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                            PrimaryButton("دریافت پول", { pay = r }, Modifier.weight(1f), icon = Icons.Rounded.Payments, enabled = r.jobs.isNotEmpty())
                            IconButton(onClick = { Intents.call(context, r.customer.phone) }) { Icon(Icons.Rounded.Call, "تماس", tint = Brand.Green) }
                            IconButton(onClick = { Intents.sms(context, r.customer.phone, r.message) }) { Icon(Icons.Rounded.Sms, "پیامک یادآوری", tint = Brand.Blue) }
                            IconButton(onClick = { Intents.whatsapp(context, r.customer.phone, r.message) }) {
                                Icon(Icons.AutoMirrored.Rounded.Send, "واتساپ", tint = Brand.Teal)
                            }
                        }
                    }
                }
            }
        }
    }
    pay?.let { r ->
        ReceiveSheet(c, r, { pay = null }, onJob = { pay = null; nav.job(it) }) { got ->
            pay = null
            loader.load()
            scope.launch { snack.showSnackbar("${Fa.money(got)} تومان از ${r.customer.display} ثبت شد.") }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ReceiveSheet(c: Container, r: Debtor, onDismiss: () -> Unit, onJob: (Int) -> Unit, onDone: (Long) -> Unit) {
    val scope = rememberCoroutineScope()
    var job by remember { mutableStateOf(r.jobs.first()) }
    // هر کار شناسه جدا دارد؛ عوض کردن کار در همین صفحه پرداخت قبلی را تکرار نمی‌کند
    val key = remember(job.id) { UUID.randomUUID().toString() }
    var amount by remember(job.id) { mutableStateOf(Fa.money(minOf(job.balance, r.balance))) }
    var method by remember { mutableStateOf("cash") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val value = Fa.parseLong(amount) ?: 0

    Sheet("دریافت پول از ${r.customer.display}", onDismiss) {
        if (r.jobs.size > 1) {
            Text("برای کدام کار؟", style = MaterialTheme.typography.labelLarge)
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                r.jobs.forEach { j ->
                    FilterChip(job.id == j.id, { job = j }, label = { Text("#${Fa.digits(j.no)} · ${Fa.money(j.balance)}") })
                }
            }
            Spacer(Modifier.height(6.dp))
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("کار #${Fa.digits(job.no)} · ${job.bike} · مانده ${Fa.money(job.balance)}", style = MaterialTheme.typography.bodyMedium,
                color = LocalExtra.current.ink2, modifier = Modifier.weight(1f))
            TextButton(onClick = { onJob(job.id) }) { Text("دیدن کارت") }
        }
        Field(amount, { amount = it }, "مبلغ (تومان)", KeyboardType.Number, money = true)
        if (value > job.balance) Text("از مانده این کار بیشتر است.", color = Brand.Amber, style = MaterialTheme.typography.bodySmall)
        Spacer(Modifier.height(12.dp))
        Segments(METHODS, method) { method = it }
        SheetError(error)
        Spacer(Modifier.height(16.dp))
        PrimaryButton("ثبت دریافت" + if (value > 0) " ${Fa.money(value)} تومان" else "", icon = Icons.Rounded.Payments,
            modifier = Modifier.fillMaxWidth(), loading = busy, enabled = value > 0, onClick = {
                busy = true; error = null
                scope.launch {
                    runCatching { c.api.addPayment(job.id, value, method, key) }
                        .onSuccess { onDone(value) }.onFailure { error = it.asApi().message }
                    busy = false
                }
            })
    }
}
