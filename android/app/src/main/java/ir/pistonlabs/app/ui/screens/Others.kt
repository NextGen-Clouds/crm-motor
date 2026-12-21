package ir.pistonlabs.app.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.Done
import androidx.compose.material.icons.rounded.Inventory2
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.PhoneAndroid
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Sms
import androidx.compose.material.icons.rounded.TipsAndUpdates
import androidx.compose.material.icons.rounded.TwoWheeler
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.CustomerDetail
import ir.pistonlabs.app.data.Due
import ir.pistonlabs.app.data.SearchResult
import ir.pistonlabs.app.ui.components.Avatar
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.EmptyState
import ir.pistonlabs.app.ui.components.ErrorState
import ir.pistonlabs.app.ui.components.JobCard
import ir.pistonlabs.app.ui.components.Load
import ir.pistonlabs.app.ui.components.LoadingList
import ir.pistonlabs.app.ui.components.MoneyText
import ir.pistonlabs.app.ui.components.Pill
import ir.pistonlabs.app.ui.components.PistonTopBar
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.SectionTitle
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Intents
import ir.pistonlabs.app.util.Jalali
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// ---------- پرونده مشتری ----------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun CustomerScreen(c: Container, id: Int, nav: Nav, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var state by remember { mutableStateOf<Load<CustomerDetail>>(Load.Loading) }

    fun load(pull: Boolean = false) {
        (state as? Load.Ready)?.let { if (pull) state = it.copy(refreshing = true) }
        scope.launch {
            runCatching { c.api.customer(id) }
                .onSuccess { state = Load.Ready(it) }
                .onFailure { e -> state = (state as? Load.Ready)?.copy(refreshing = false) ?: Load.Failed(e.asApi()) }
        }
    }
    LaunchedEffect(id) { load() }

    val data = (state as? Load.Ready)?.data
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            PistonTopBar(data?.display ?: "مشتری", onBack = onBack, subtitle = data?.phone?.let(Fa::digits)) {
                if (data != null) IconButton(onClick = { nav.web(data.webUrl, data.display) }) {
                    Icon(Icons.AutoMirrored.Rounded.OpenInNew, "پرونده کامل")
                }
            }
        },
    ) { inner ->
        when (val s = state) {
            is Load.Loading -> LoadingList(4, Modifier.padding(inner))
            is Load.Failed -> ErrorState(s.error, { state = Load.Loading; load() }, Modifier.padding(inner))
            is Load.Ready -> PullToRefreshBox(s.refreshing, { load(true) }, Modifier.padding(inner).fillMaxSize()) {
                val d = s.data
                LazyColumn(contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 32.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    item {
                        CardBox {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Avatar(d.display, 56.dp, key = d.phone)
                                Spacer(Modifier.width(12.dp))
                                Column(Modifier.weight(1f)) {
                                    Text(d.display, style = MaterialTheme.typography.titleLarge)
                                    Text(Fa.digits(d.phone), color = LocalExtra.current.muted)
                                }
                                if (!d.smsConsent) Pill("بدون پیامک", Brand.Slate)
                            }
                            if (d.balance != null && d.balance != 0L) {
                                Spacer(Modifier.height(12.dp))
                                Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp))
                                    .background((if (d.balance > 0) Brand.Rose else Brand.Green).copy(alpha = 0.08f)).padding(12.dp),
                                    verticalAlignment = Alignment.CenterVertically) {
                                    Text(if (d.balance > 0) "بدهکار" else "بستانکار", style = MaterialTheme.typography.titleSmall,
                                        modifier = Modifier.weight(1f))
                                    MoneyText(kotlin.math.abs(d.balance), color = if (d.balance > 0) Brand.Rose else Brand.Green)
                                }
                            }
                            if (d.notes.isNotBlank()) {
                                Spacer(Modifier.height(10.dp))
                                Text(d.notes, style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.ink2)
                            }
                            Spacer(Modifier.height(12.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                PrimaryButton("پذیرش جدید", { nav.intake(phone = d.phone) }, Modifier.weight(1f), icon = Icons.Rounded.Add)
                                IconAction(Icons.Rounded.Call, "تماس", Brand.Green) { Intents.call(context, d.phone) }
                                IconAction(Icons.Rounded.Sms, "پیامک", Brand.Blue) { Intents.sms(context, d.phone, "") }
                                IconAction(Icons.AutoMirrored.Rounded.Send, "واتساپ", Brand.Teal) { Intents.whatsapp(context, d.phone) }
                            }
                        }
                    }
                    if (d.bikes.isNotEmpty()) {
                        item { SectionTitle("موتورها") }
                        items(d.bikes, key = { "b${it.id}" }) { b ->
                            CardBox(padding = PaddingValues(14.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Icon(Icons.Rounded.TwoWheeler, null, tint = MaterialTheme.colorScheme.primary)
                                    Spacer(Modifier.width(10.dp))
                                    Column(Modifier.weight(1f)) {
                                        Text(b.title.ifBlank { "موتور" }, style = MaterialTheme.typography.titleSmall)
                                        val info = listOfNotNull(
                                            b.plate.takeIf { it.isNotBlank() }?.let { "پلاک $it" },
                                            b.km?.let { "${Fa.money(it)} کیلومتر" },
                                            b.dailyKm?.let { "روزی ${Fa.digits(it)} کیلومتر" },
                                        ).joinToString(" · ")
                                        if (info.isNotBlank()) Text(info, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                                    }
                                }
                            }
                        }
                    }
                    item { SectionTitle("سابقه کارها (${Fa.digits(d.jobs.size)})") }
                    if (d.jobs.isEmpty()) item { Text("هنوز کاری ثبت نشده.", color = LocalExtra.current.muted) }
                    items(d.jobs, key = { "j${it.id}" }) { j -> JobCard(j, onClick = { nav.job(j.id) }) }
                }
            }
        }
    }
}

@Composable
private fun IconAction(icon: androidx.compose.ui.graphics.vector.ImageVector, label: String, color: androidx.compose.ui.graphics.Color,
                       onClick: () -> Unit) {
    Box(Modifier.size(54.dp).clip(RoundedCornerShape(16.dp)).background(color.copy(alpha = 0.1f)).clickable(onClick = onClick),
        contentAlignment = Alignment.Center) { Icon(icon, label, tint = color) }
}

// ---------- یادآوری‌ها ----------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DueScreen(c: Container, nav: Nav, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val snack = remember { SnackbarHostState() }
    var state by remember { mutableStateOf<Load<Due>>(Load.Loading) }
    val done = remember { mutableStateListOf<Int>() }
    var pendingSent by remember { mutableStateOf<Int?>(null) }
    var askAll by remember { mutableStateOf(false) }
    var sendingAll by remember { mutableStateOf(false) }

    fun load(pull: Boolean = false) {
        (state as? Load.Ready)?.let { if (pull) state = it.copy(refreshing = true) }
        scope.launch {
            runCatching { c.api.due() }
                .onSuccess { state = Load.Ready(it); done.clear() }
                .onFailure { e -> state = (state as? Load.Ready)?.copy(refreshing = false) ?: Load.Failed(e.asApi()) }
        }
    }
    LaunchedEffect(Unit) { load() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snack) },
        topBar = { PistonTopBar("یادآوری سرویس", onBack = onBack, subtitle = "مشتری‌هایی که وقت سرویسشان است") },
    ) { inner ->
        when (val s = state) {
            is Load.Loading -> LoadingList(5, Modifier.padding(inner))
            is Load.Failed -> ErrorState(s.error, { state = Load.Loading; load() }, Modifier.padding(inner))
            is Load.Ready -> PullToRefreshBox(s.refreshing, { load(true) }, Modifier.padding(inner).fillMaxSize()) {
                val d = s.data
                val left = d.reminders.filter { it.id !in done }
                LazyColumn(contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 32.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (left.isEmpty() && d.recos.isEmpty()) item {
                        EmptyState(Icons.Rounded.NotificationsActive, "یادآوری امروز تمام شد 👌",
                            "وقتی موعد سرویس مشتری‌ها برسد، اینجا می‌آیند.")
                    }
                    if (left.isNotEmpty() && d.auto) item {
                        CardBox(color = MaterialTheme.colorScheme.primaryContainer) {
                            Text("فرستادن همه با پنل پیامک", style = MaterialTheme.typography.titleSmall)
                            Text("${Fa.digits(left.size)} پیامک از اعتبار پیامک تعمیرگاه", style = MaterialTheme.typography.bodySmall,
                                color = LocalExtra.current.ink2)
                            Spacer(Modifier.height(10.dp))
                            PrimaryButton("فرستادن همه", { askAll = true }, Modifier.fillMaxWidth(), icon = Icons.AutoMirrored.Rounded.Send,
                                loading = sendingAll)
                        }
                    }
                    if (left.isNotEmpty()) item { SectionTitle("موعد سرویس (${Fa.digits(left.size)})") }
                    items(left, key = { "r${it.id}" }) { r ->
                        CardBox(Modifier.animateItem(), padding = PaddingValues(14.dp)) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Avatar(r.customer.display, key = r.customer.phone)
                                Spacer(Modifier.width(10.dp))
                                Column(Modifier.weight(1f).clickable { nav.customer(r.customer.id) }) {
                                    Text(r.customer.display, style = MaterialTheme.typography.titleSmall)
                                    Text("${r.service} · ${r.bike}", style = MaterialTheme.typography.bodySmall,
                                        color = LocalExtra.current.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                }
                                r.due?.let { Pill(Jalali.relative(it.iso, it.fa), Brand.Amber) }
                            }
                            Spacer(Modifier.height(10.dp))
                            Text(r.message, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.ink2, maxLines = 3,
                                overflow = TextOverflow.Ellipsis)
                            Spacer(Modifier.height(10.dp))
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                PrimaryButton("پیامک از گوشی", {
                                    Intents.sms(context, r.customer.phone, r.message); pendingSent = r.id
                                }, Modifier.weight(1f), icon = Icons.Rounded.Sms)
                                IconAction(Icons.Rounded.Call, "تماس", Brand.Green) { Intents.call(context, r.customer.phone); pendingSent = r.id }
                            }
                        }
                    }
                    if (d.recos.isNotEmpty()) {
                        item { SectionTitle("پیشنهادهای تعمیر که موعدش رسیده") }
                        items(d.recos, key = { "p${it.id}" }) { r ->
                            CardBox(padding = PaddingValues(14.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Icon(Icons.Rounded.TipsAndUpdates, null, tint = Brand.Violet)
                                    Spacer(Modifier.width(10.dp))
                                    Column(Modifier.weight(1f)) {
                                        Text(r.customer.display, style = MaterialTheme.typography.titleSmall)
                                        Text("${r.text} · ${r.bike}", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                                    }
                                    if (r.estimate > 0) Text(Fa.shortMoney(r.estimate), style = MaterialTheme.typography.labelLarge)
                                }
                                Spacer(Modifier.height(8.dp))
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    TextButton(onClick = { Intents.sms(context, r.customer.phone, r.message) }) { Text("پیامک") }
                                    TextButton(onClick = { Intents.call(context, r.customer.phone) }) { Text("تماس") }
                                    TextButton(onClick = { nav.web("/recos/${r.id}/", "پیشنهاد تعمیر") }) { Text("جزئیات") }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // بعد از برگشتن از برنامه پیامک: «فرستادید؟»
    pendingSent?.let { id ->
        AlertDialog(
            onDismissRequest = { pendingSent = null },
            title = { Text("پیام را فرستادید؟") },
            text = { Text("اگر فرستادید، از فهرست برداشته می‌شود و تا سرویس بعدی برنمی‌گردد.") },
            confirmButton = {
                TextButton(onClick = {
                    pendingSent = null
                    scope.launch {
                        runCatching { c.api.markSent(id) }
                            .onSuccess { done.add(id) }
                            .onFailure { snack.showSnackbar(it.asApi().message) }
                    }
                }) { Icon(Icons.Rounded.Done, null); Spacer(Modifier.width(4.dp)); Text("بله، فرستادم") }
            },
            dismissButton = { TextButton(onClick = { pendingSent = null }) { Text("هنوز نه") } },
        )
    }
    if (askAll) AlertDialog(
        onDismissRequest = { askAll = false },
        title = { Text("همه فرستاده شود؟") },
        text = { Text("برای همه مشتری‌های این فهرست با پنل پیامک تعمیرگاه پیامک می‌رود.") },
        confirmButton = {
            TextButton(onClick = {
                askAll = false; sendingAll = true
                scope.launch {
                    runCatching { c.api.sendAll() }
                        .onSuccess { r ->
                            snack.showSnackbar("${Fa.digits(r.sent)} پیامک رفت" + if (r.failed > 0) "، ${Fa.digits(r.failed)} نرفت." else ".")
                            load()
                        }
                        .onFailure { snack.showSnackbar(it.asApi().message) }
                    sendingAll = false
                }
            }) { Text("بفرست") }
        },
        dismissButton = { TextButton(onClick = { askAll = false }) { Text("نه") } },
    )
}

// ---------- جستجو ----------

@Composable
fun SearchScreen(c: Container, nav: Nav, onBack: () -> Unit) {
    var q by rememberSaveable { mutableStateOf("") }
    var result by remember { mutableStateOf<SearchResult?>(null) }
    var loading by remember { mutableStateOf(false) }
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) { runCatching { focus.requestFocus() } }
    LaunchedEffect(q) {
        if (q.trim().length < 2) { result = null; return@LaunchedEffect }
        delay(300)
        loading = true
        result = runCatching { c.api.search(Fa.en(q.trim())) }.getOrNull()
        loading = false
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = { PistonTopBar("جستجو", onBack = onBack) },
    ) { inner ->
        Column(Modifier.padding(inner).fillMaxSize()) {
            SearchField(q, { q = it }, "نام، موبایل، پلاک، شماره کار یا قطعه",
                Modifier.padding(horizontal = 16.dp).focusRequester(focus))
            val r = result
            LazyColumn(contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (r == null) {
                    item {
                        EmptyState(Icons.Rounded.Search, if (loading) "در حال جستجو…" else "هر چیزی را پیدا کنید",
                            "مثلاً ۰۹۱۲، «رضا»، پلاک یا «#۱۲۰»")
                    }
                } else {
                    val empty = r.customers.isEmpty() && r.jobs.isEmpty() && r.bikes.isEmpty() && r.parts.isEmpty()
                    if (empty) item { EmptyState(Icons.Rounded.Search, "چیزی پیدا نشد", "املای دیگری امتحان کنید.") }
                    if (r.jobs.isNotEmpty()) {
                        item { SectionTitle("کارها") }
                        items(r.jobs, key = { "j${it.id}" }) { JobCard(it, onClick = { nav.job(it.id) }) }
                    }
                    if (r.customers.isNotEmpty()) {
                        item { SectionTitle("مشتری‌ها") }
                        items(r.customers, key = { "c${it.id}" }) { cu ->
                            ResultRow(cu.display, Fa.digits(cu.phone), cu.phone) { nav.customer(cu.id) }
                        }
                    }
                    if (r.bikes.isNotEmpty()) {
                        item { SectionTitle("موتورها") }
                        items(r.bikes, key = { "b${it.id}" }) { b ->
                            ResultRow(b.title.ifBlank { "موتور" }, "${b.customer.display} · ${b.plate}", b.customer.phone) { nav.customer(b.customer.id) }
                        }
                    }
                    if (r.parts.isNotEmpty()) {
                        item { SectionTitle("قطعه‌ها") }
                        items(r.parts, key = { "p${it.id}" }) { p ->
                            CardBox(padding = PaddingValues(14.dp), onClick = { nav.web("/parts/${p.id}/", p.name) }) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Icon(Icons.Rounded.Inventory2, null, tint = Brand.Violet)
                                    Spacer(Modifier.width(10.dp))
                                    Column(Modifier.weight(1f)) {
                                        Text(p.name, style = MaterialTheme.typography.titleSmall)
                                        Text("موجودی ${Fa.digits(if (p.stock % 1.0 == 0.0) p.stock.toLong() else p.stock)}",
                                            style = MaterialTheme.typography.bodySmall,
                                            color = if (p.stock <= 0) Brand.Rose else LocalExtra.current.muted)
                                    }
                                    p.price?.let { Text(Fa.money(it), style = MaterialTheme.typography.titleSmall) }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ResultRow(title: String, subtitle: String, key: String, onClick: () -> Unit) {
    CardBox(padding = PaddingValues(12.dp), onClick = onClick) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Avatar(title, 38.dp, key = key)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted, maxLines = 1)
            }
        }
    }
}

// ---------- گوشی‌های واردشده ----------

@Composable
fun DevicesScreen(c: Container, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    var state by remember { mutableStateOf<Load<List<ir.pistonlabs.app.data.DeviceRow>>>(Load.Loading) }
    var ask by remember { mutableStateOf<ir.pistonlabs.app.data.DeviceRow?>(null) }

    fun load() = scope.launch {
        runCatching { c.api.devices() }.onSuccess { state = Load.Ready(it) }.onFailure { state = Load.Failed(it.asApi()) }
    }
    LaunchedEffect(Unit) { load() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snack) },
        topBar = { PistonTopBar("گوشی‌های واردشده", onBack = onBack, subtitle = "گوشی گم شد؟ همین‌جا بیرونش کنید") },
    ) { inner ->
        when (val s = state) {
            is Load.Loading -> LoadingList(3, Modifier.padding(inner))
            is Load.Failed -> ErrorState(s.error, { state = Load.Loading; load() }, Modifier.padding(inner))
            is Load.Ready -> LazyColumn(Modifier.padding(inner), contentPadding = PaddingValues(16.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(s.data, key = { it.id }) { d ->
                    CardBox(padding = PaddingValues(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Icon(Icons.Rounded.PhoneAndroid, null, tint = if (d.current) Brand.Green else LocalExtra.current.muted)
                            Spacer(Modifier.width(12.dp))
                            Column(Modifier.weight(1f)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Text(d.device, style = MaterialTheme.typography.titleSmall)
                                    if (d.current) { Spacer(Modifier.width(6.dp)); Pill("همین گوشی", Brand.Green) }
                                }
                                Text(listOfNotNull(d.user, d.lastUsed?.let { "آخرین استفاده ${Jalali.pretty(it.fa)}" })
                                    .joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                            }
                            if (!d.current) TextButton(onClick = { ask = d }) { Text("خروج", color = Brand.Rose) }
                        }
                    }
                }
                item {
                    Text("با عوض کردن رمز هم همه گوشی‌های آن کاربر بیرون می‌شوند. این فهرست در نسخه وب هم هست: تنظیمات ← کاربران.",
                        style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                }
            }
        }
    }
    ask?.let { d ->
        AlertDialog(
            onDismissRequest = { ask = null },
            title = { Text("«${d.device}» بیرون شود؟") },
            text = { Text("${d.user} روی آن گوشی باید دوباره با رمز یا کد پیامکی وارد شود.") },
            confirmButton = {
                TextButton(onClick = {
                    ask = null
                    scope.launch {
                        runCatching { c.api.revokeDevice(d.id) }
                            .onSuccess { snack.showSnackbar("«${d.device}» بیرون شد."); load() }
                            .onFailure { snack.showSnackbar(it.asApi().message) }
                    }
                }) { Text("خروج", color = Brand.Rose) }
            },
            dismissButton = { TextButton(onClick = { ask = null }) { Text("نه") } },
        )
    }
}
