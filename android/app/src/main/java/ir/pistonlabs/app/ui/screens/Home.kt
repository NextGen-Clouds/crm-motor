package ir.pistonlabs.app.ui.screens

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Build
import androidx.compose.material.icons.rounded.CalendarMonth
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.CloudUpload
import androidx.compose.material.icons.rounded.Dashboard
import androidx.compose.material.icons.rounded.Groups
import androidx.compose.material.icons.rounded.Inventory2
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.TwoWheeler
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material.icons.rounded.Widgets
import androidx.compose.material.icons.rounded.Wallet
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.Account
import ir.pistonlabs.app.data.Dashboard
import ir.pistonlabs.app.data.counts
import ir.pistonlabs.app.data.json
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.EmptyState
import ir.pistonlabs.app.ui.components.ErrorState
import ir.pistonlabs.app.ui.components.GradientHeader
import ir.pistonlabs.app.ui.components.JobCard
import ir.pistonlabs.app.ui.components.Load
import ir.pistonlabs.app.ui.components.LoadingList
import ir.pistonlabs.app.ui.components.MoneyText
import ir.pistonlabs.app.ui.components.Pill
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.SectionTitle
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.ui.theme.statusColor
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Jalali
import ir.pistonlabs.app.widget.JobsWidget
import kotlinx.coroutines.launch

/** کارهایی که صفحه‌های داخل «خانه» می‌خواهند انجام دهند */
interface Nav {
    fun job(id: Int)
    fun intake(quick: Boolean = false, phone: String = "", bike: Int? = null)
    fun scan() {}
    fun customer(id: Int)
    fun search()
    fun due()
    fun web(path: String, title: String)
    fun devices() {}
    fun money() {}
    fun expenses() {}
    fun debtors() {}
    fun notifications() {}
    fun tab(index: Int)
    fun signOut()
}

private data class TabItem(val label: String, val icon: ImageVector)

private val TABS = listOf(
    TabItem("خانه", Icons.Rounded.Dashboard),
    TabItem("کارها", Icons.Rounded.Build),
    TabItem("مشتریان", Icons.Rounded.Groups),
    TabItem("منو", Icons.Rounded.Widgets),
)

@Composable
fun HomeScreen(c: Container, account: Account, nav: Nav, startTab: Int = 0, jobsBucket: String? = null) {
    var tab by rememberSaveable { mutableStateOf(startTab) }
    var bucket by rememberSaveable { mutableStateOf(jobsBucket ?: "open") }
    val homeNav = object : Nav by nav {
        override fun tab(index: Int) { tab = index }
    }
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        bottomBar = {
            NavigationBar(containerColor = LocalExtra.current.card, tonalElevation = 0.dp) {
                TABS.forEachIndexed { i, t ->
                    if (i == 2 && account.perms.intake) {
                        // جای دکمه وسط «پذیرش»
                        NavigationBarItem(selected = false, onClick = { nav.intake() }, enabled = true,
                            icon = {
                                Box(Modifier.size(46.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primary),
                                    contentAlignment = Alignment.Center) {
                                    Icon(Icons.Rounded.Add, "پذیرش", tint = Color.White, modifier = Modifier.size(28.dp))
                                }
                            },
                            label = { Text("پذیرش", fontWeight = FontWeight.Bold) },
                            colors = NavigationBarItemDefaults.colors(indicatorColor = Color.Transparent))
                    }
                    if (i == 2 && !account.perms.customers) return@forEachIndexed
                    NavigationBarItem(
                        selected = tab == i, onClick = { tab = i },
                        icon = { Icon(t.icon, t.label) }, label = { Text(t.label) },
                        colors = NavigationBarItemDefaults.colors(
                            selectedIconColor = MaterialTheme.colorScheme.primary,
                            selectedTextColor = MaterialTheme.colorScheme.primary,
                            indicatorColor = MaterialTheme.colorScheme.primaryContainer,
                        ),
                    )
                }
            }
        },
    ) { inner ->
        Box(Modifier.padding(inner)) {
            when (tab) {
                0 -> DashboardScreen(c, account, homeNav, onBucket = { bucket = it; tab = 1 })
                1 -> JobsScreen(c, homeNav, bucket, onBucket = { bucket = it })
                2 -> if (account.perms.customers) CustomersScreen(c, homeNav) else MoreScreen(c, account, homeNav)
                else -> MoreScreen(c, account, homeNav)
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DashboardScreen(c: Container, account: Account, nav: Nav, onBucket: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    var state by remember { mutableStateOf<Load<Dashboard>>(Load.Loading) }
    val context = androidx.compose.ui.platform.LocalContext.current

    fun load(refresh: Boolean = false) {
        val current = state
        if (refresh && current is Load.Ready) state = current.copy(refreshing = true)
        scope.launch {
            runCatching { c.api.dashboardRaw() }
                .onSuccess { raw ->
                    state = Load.Ready(json.decodeFromString(Dashboard.serializer(), raw))
                    c.session.cacheDashboard(raw)
                    JobsWidget.refresh(context)
                }
                .onFailure { e ->
                    val err = e.asApi()
                    if (state !is Load.Ready) state = Load.Failed(err) else state = (state as Load.Ready).copy(refreshing = false)
                }
        }
    }

    LaunchedEffect(Unit) {
        // اول آخرین داده ذخیره‌شده (باز شدن فوری)، بعد تازه
        c.session.cachedDashboard()?.let { raw ->
            runCatching { json.decodeFromString(Dashboard.serializer(), raw) }.getOrNull()?.let { state = Load.Ready(it, refreshing = true) }
        }
        load()
    }

    val ready = state as? Load.Ready
    PullToRefreshBox(isRefreshing = ready?.refreshing == true, onRefresh = { load(true) }, modifier = Modifier.fillMaxSize()) {
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 24.dp)) {
            item { DashboardHeader(account, ready?.data, nav) }
            item { OutboxCard(c) }
            item { NotifyHint(c, Modifier.padding(16.dp, 14.dp, 16.dp, 0.dp)) { nav.notifications() } }
            when (val s = state) {
                is Load.Loading -> item { LoadingList(4) }
                is Load.Failed -> item { ErrorState(s.error, onRetry = { state = Load.Loading; load() }) }
                is Load.Ready -> {
                    item {
                        RequestsCard(c, s.data.requests, Modifier.padding(16.dp, 14.dp, 16.dp, 0.dp),
                            onAll = { nav.web("/appointments/", "نوبت‌ها") }, onChanged = { load() })
                        LeftBehindCard(c, s.data.leftBehind, Modifier.padding(16.dp, 14.dp, 16.dp, 0.dp), onJob = nav::job)
                    }
                    dashboardBody(s.data, account, nav, onBucket)
                }
            }
        }
    }
}

@Composable
private fun DashboardHeader(account: Account, d: Dashboard?, nav: Nav) {
    GradientHeader {
        Row(Modifier.statusBarsPadding().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("سلام ${account.userName.takeIf { it.isNotBlank() && !it.startsWith("09") } ?: ""} 👋".replace("  ", " "),
                    style = MaterialTheme.typography.headlineSmall, color = Color.White)
                Text("${Jalali.longLabel()} · ${account.shopName}", style = MaterialTheme.typography.bodyMedium,
                    color = Color.White.copy(alpha = 0.88f), maxLines = 1)
            }
            Box(Modifier.size(44.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.18f)).clickable { nav.search() },
                contentAlignment = Alignment.Center) {
                Icon(Icons.Rounded.Search, "جستجو", tint = Color.White)
            }
            Spacer(Modifier.width(8.dp))
            Box(Modifier.size(44.dp).clip(CircleShape).background(Color.White.copy(alpha = 0.18f)).clickable { nav.scan() },
                contentAlignment = Alignment.Center) {
                Icon(Icons.Rounded.QrCodeScanner, "اسکن", tint = Color.White)
            }
        }
        Spacer(Modifier.height(16.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            if (account.perms.stats) {
                HeaderStat("داخل تعمیرگاه", d?.stats?.openJobs, Modifier.weight(1f))
                HeaderStat("آماده تحویل", d?.stats?.readyJobs, Modifier.weight(1f))
                HeaderStat("پذیرش امروز", d?.stats?.todayVisits, Modifier.weight(1f))
            } else {
                // تعمیرکار: فقط شمارش کارهای خودش
                HeaderStat(if (account.perms.allJobs) "داخل تعمیرگاه" else "کارهای من", d?.counts?.openJobs, Modifier.weight(1f))
                HeaderStat("آماده تحویل", d?.counts?.readyJobs, Modifier.weight(1f))
                HeaderStat("در حال تعمیر", d?.statuses?.firstOrNull { it.code == "progress" }?.count, Modifier.weight(1f))
            }
        }
        Spacer(Modifier.height(6.dp))
    }
}

@Composable
private fun HeaderStat(label: String, value: Int?, modifier: Modifier) {
    Column(modifier.clip(RoundedCornerShape(16.dp)).background(Color.White.copy(alpha = 0.16f)).padding(12.dp)) {
        Text(if (value == null) "–" else Fa.digits(value), style = MaterialTheme.typography.headlineMedium, color = Color.White)
        Text(label, style = MaterialTheme.typography.labelMedium, color = Color.White.copy(alpha = 0.9f), maxLines = 1)
    }
}

private fun androidx.compose.foundation.lazy.LazyListScope.dashboardBody(
    d: Dashboard, account: Account, nav: Nav, onBucket: (String) -> Unit,
) {
    val pad = Modifier.padding(horizontal = 16.dp)
    if (d.firstJob) {
        item {
            CardBox(pad.padding(top = 16.dp), color = MaterialTheme.colorScheme.primaryContainer) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Rounded.TwoWheeler, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(36.dp))
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text("اولین موتور را پذیرش کنید", style = MaterialTheme.typography.titleMedium)
                        Text("فقط موبایل مشتری، موتور و مشکل؛ کمتر از یک دقیقه.", style = MaterialTheme.typography.bodySmall)
                    }
                }
                d.startBonus?.let {
                    Spacer(Modifier.height(8.dp))
                    Text("🎁 با ثبت ${Fa.digits(it.jobs)} کار اول، ${Fa.digits(it.days)} روز اشتراک هدیه می‌گیرید.",
                        style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onPrimaryContainer)
                }
                Spacer(Modifier.height(12.dp))
                PrimaryButton("پذیرش اولین موتور", icon = Icons.Rounded.Add, onClick = { nav.intake() }, modifier = Modifier.fillMaxWidth())
            }
        }
    } else d.startBonus?.takeIf { it.left > 0 }?.let { b ->
        item {
            CardBox(pad.padding(top = 16.dp)) {
                Text("🎁 ${Fa.digits(b.left)} کار دیگر ثبت کنید و ${Fa.digits(b.days)} روز اشتراک هدیه بگیرید",
                    style = MaterialTheme.typography.titleSmall)
                Spacer(Modifier.height(8.dp))
                LinearProgressIndicator(progress = { b.count / b.jobs.toFloat() }, modifier = Modifier.fillMaxWidth().height(8.dp).clip(CircleShape))
            }
        }
    }
    val p = account.perms
    val actions = buildList {
        if (p.intake) {
            add(Quick("پذیرش موتور", Icons.Rounded.Add, null, solid = true) { nav.intake() })
            add(Quick("سرویس سریع", Icons.Rounded.Bolt, Brand.Blue) { nav.intake(quick = true) })
        }
        if (!p.owner && account.technician.isNotBlank()) {
            add(Quick("سهم من", Icons.Rounded.Wallet, Brand.Green) { nav.web("/my-share/", "سهم من") })
        }
        if (p.reminders) add(Quick("یادآوری‌ها", Icons.Rounded.NotificationsActive, Brand.Amber, badge = d.counts.pending) { nav.due() })
        if (p.parts) add(Quick(if (p.sales) "انبار و فروش" else "انبار قطعات", Icons.Rounded.Inventory2, Brand.Violet) {
            nav.web("/parts/", "قطعات و موجودی")
        })
    }
    if (actions.isNotEmpty()) item {
        actions.chunked(2).forEachIndexed { i, row ->
            Row(pad.padding(top = if (i == 0) 16.dp else 10.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                row.forEach { a ->
                    QuickAction(a.label, a.icon, a.color ?: MaterialTheme.colorScheme.primary, Modifier.weight(1f), solid = a.solid,
                        badge = a.badge, onClick = a.onClick)
                }
                if (row.size == 1) Spacer(Modifier.weight(1f))
            }
        }
    }
    d.money?.let { m ->
        item {
            SectionTitle("پول امروز", pad, action = "صندوق", onAction = { nav.money() })
            CardBox(pad) {
                Row {
                    Column(Modifier.weight(1f)) {
                        Text("دریافتی امروز", style = MaterialTheme.typography.labelMedium, color = LocalExtra.current.muted)
                        MoneyText(m.income, big = true, color = Brand.Green)
                    }
                    Icon(Icons.Rounded.Wallet, null, tint = Brand.Green, modifier = Modifier.size(30.dp))
                }
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    MiniMoney("موجودی صندوق", m.cash, Modifier.weight(1f))
                    MiniMoney("بانک", m.bank, Modifier.weight(1f))
                    MiniMoney("خروجی امروز", m.out, Modifier.weight(1f))
                }
            }
        }
    }
    val total = d.statuses.sumOf { it.count }
    if (total > 0) {
        item {
            SectionTitle("وضعیت کارها", pad, action = "تخته کارها", onAction = { nav.tab(1) })
            CardBox(pad) {
                Row(Modifier.fillMaxWidth().height(14.dp).clip(CircleShape)) {
                    d.statuses.filter { it.count > 0 }.forEach { s ->
                        Box(Modifier.weight(s.count.toFloat()).fillMaxHeight().background(statusColor(s.code)))
                    }
                }
                Spacer(Modifier.height(12.dp))
                d.statuses.chunked(2).forEach { row ->
                    Row {
                        row.forEach { s ->
                            Row(Modifier.weight(1f).clip(RoundedCornerShape(8.dp))
                                .clickable { onBucket(if (s.code == "ready") "ready" else "progress") }.padding(vertical = 4.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                Box(Modifier.size(10.dp).clip(CircleShape).background(statusColor(s.code)))
                                Spacer(Modifier.width(6.dp))
                                Text(s.label, style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
                                Text(Fa.digits(s.count), style = MaterialTheme.typography.labelLarge)
                                Spacer(Modifier.width(10.dp))
                            }
                        }
                        if (row.size == 1) Spacer(Modifier.weight(1f))
                    }
                }
            }
        }
    }
    item { SectionTitle(if (p.allJobs) "داخل تعمیرگاه" else "کارهای من", pad, action = "همه", onAction = { onBucket("open") }) }
    if (d.openJobs.isEmpty()) {
        item {
            CardBox(pad) {
                if (p.allJobs) EmptyState(Icons.Rounded.CheckCircle, "موتوری داخل تعمیرگاه نیست", "موتور تازه را با دکمه «پذیرش» ثبت کنید.")
                else EmptyState(Icons.Rounded.CheckCircle, "الان کاری به شما داده نشده", "کاری که به اسم شما ثبت شود، این‌جا می‌آید.")
            }
        }
    } else {
        items(d.openJobs.take(8), key = { it.id }) { job ->
            JobCard(job, onClick = { nav.job(job.id) }, modifier = pad.padding(bottom = 10.dp).animateContentSize())
        }
    }
    if (d.appointments.isNotEmpty()) {
        item {
            SectionTitle("نوبت‌های امروز", pad, action = "تقویم", onAction = { nav.web("/appointments/", "نوبت‌ها") })
            CardBox(pad) {
                d.appointments.forEachIndexed { i, a ->
                    if (i > 0) Spacer(Modifier.height(10.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Pill(a.time.ifBlank { "—" }.let(Fa::digits), Brand.Teal, icon = Icons.Rounded.CalendarMonth)
                        Spacer(Modifier.width(10.dp))
                        Column(Modifier.weight(1f)) {
                            Text(a.name.ifBlank { a.phone }, style = MaterialTheme.typography.titleSmall)
                            Text(listOf(a.service, a.bike).filter { it.isNotBlank() }.joinToString(" · "),
                                style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                        }
                        if (p.intake) Text("پذیرش", color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelLarge,
                            modifier = Modifier.clip(RoundedCornerShape(8.dp)).clickable { nav.intake(phone = a.phone) }.padding(6.dp))
                    }
                }
            }
        }
    }
    if (d.recosDue > 0) {
        item {
            CardBox(pad.padding(top = 14.dp), onClick = { nav.due() }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Rounded.Warning, null, tint = Brand.Amber)
                    Spacer(Modifier.width(10.dp))
                    Text("${Fa.digits(d.recosDue)} کار پیشنهادی وقت پیگیری دارد", style = MaterialTheme.typography.titleSmall)
                }
            }
        }
    }
}

private class Quick(val label: String, val icon: ImageVector, val color: Color?, val solid: Boolean = false, val badge: Int = 0,
                    val onClick: () -> Unit)

@Composable
private fun MiniMoney(label: String, value: Long, modifier: Modifier) {
    Column(modifier.clip(RoundedCornerShape(12.dp)).background(LocalExtra.current.soft).padding(10.dp)) {
        Text(label, style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted, maxLines = 1)
        Text(Fa.shortMoney(value), style = MaterialTheme.typography.titleSmall, maxLines = 1)
    }
}

@Composable
private fun QuickAction(label: String, icon: ImageVector, color: Color, modifier: Modifier, solid: Boolean = false, badge: Int = 0,
                        onClick: () -> Unit) {
    val bg = if (solid) color else LocalExtra.current.card
    Row(
        modifier.height(64.dp).clip(RoundedCornerShape(18.dp)).background(bg).clickable(onClick = onClick).padding(horizontal = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        BadgedBox(badge = { if (badge > 0) Badge { Text(Fa.digits(badge)) } }) {
            Box(Modifier.size(38.dp).clip(RoundedCornerShape(12.dp)).background(if (solid) Color.White.copy(alpha = 0.2f) else color.copy(alpha = 0.12f)),
                contentAlignment = Alignment.Center) {
                Icon(icon, null, tint = if (solid) Color.White else color)
            }
        }
        Spacer(Modifier.width(10.dp))
        Text(label, style = MaterialTheme.typography.titleSmall, color = if (solid) Color.White else MaterialTheme.colorScheme.onSurface,
            maxLines = 1)
    }
}


/** پذیرش‌هایی که بدون اینترنت ثبت شده و منتظر ارسال‌اند */
@Composable
fun OutboxCard(c: Container) {
    val queue by c.offline.queue.collectAsState()
    if (queue.isEmpty()) return
    val context = androidx.compose.ui.platform.LocalContext.current
    val scope = rememberCoroutineScope()
    var sending by remember { mutableStateOf(false) }
    var ask by remember { mutableStateOf<ir.pistonlabs.app.data.QueuedIntake?>(null) }
    CardBox(Modifier.padding(16.dp, 14.dp, 16.dp, 0.dp), color = Brand.Amber.copy(alpha = 0.1f)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.CloudUpload, null, tint = Brand.Amber)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text("${Fa.digits(queue.size)} پذیرش در صف ارسال", style = MaterialTheme.typography.titleSmall)
                Text("بدون اینترنت ثبت شده؛ با وصل شدن اینترنت خودش فرستاده می‌شود.", style = MaterialTheme.typography.bodySmall,
                    color = LocalExtra.current.muted)
            }
            androidx.compose.material3.TextButton(enabled = !sending, onClick = {
                sending = true
                scope.launch {
                    val r = ir.pistonlabs.app.work.Outbox.flush(context, c)
                    sending = false
                    android.widget.Toast.makeText(context,
                        if (r.offline) "هنوز اینترنت نیست." else "${Fa.digits(r.sent)} پذیرش ثبت شد.", android.widget.Toast.LENGTH_SHORT).show()
                }
            }) { Text(if (sending) "در حال ارسال…" else "الان بفرست") }
        }
        queue.forEach { q ->
            Spacer(Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("• " + q.title.ifBlank { "پذیرش" }, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                if (q.photos.isNotEmpty()) Pill("${Fa.digits(q.photos.size)} عکس", Brand.Slate)
            }
            if (q.error.isNotBlank()) Row(verticalAlignment = Alignment.CenterVertically) {
                Text(q.error, style = MaterialTheme.typography.bodySmall, color = if (q.blocked) Brand.Rose else LocalExtra.current.muted,
                    modifier = Modifier.weight(1f))
                if (q.blocked) androidx.compose.material3.TextButton(onClick = { ask = q }) { Text("حذف", color = Brand.Rose) }
            }
        }
    }
    ask?.let { q ->
        androidx.compose.material3.AlertDialog(
            onDismissRequest = { ask = null },
            title = { Text("این پذیرش حذف شود؟") },
            text = { Text("سرور آن را قبول نکرد: ${q.error}\nبعد از حذف، دوباره پذیرش کنید.") },
            confirmButton = { androidx.compose.material3.TextButton(onClick = {
                scope.launch { c.offline.remove(q) }; ask = null }) { Text("حذف", color = Brand.Rose) } },
            dismissButton = { androidx.compose.material3.TextButton(onClick = { ask = null }) { Text("نه") } },
        )
    }
}
