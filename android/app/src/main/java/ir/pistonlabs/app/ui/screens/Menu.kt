package ir.pistonlabs.app.ui.screens

import android.widget.Toast
import androidx.biometric.BiometricManager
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
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ExitToApp
import androidx.compose.material.icons.automirrored.rounded.ReceiptLong
import androidx.compose.material.icons.rounded.BarChart
import androidx.compose.material.icons.rounded.CalendarMonth
import androidx.compose.material.icons.rounded.Checklist
import androidx.compose.material.icons.rounded.Layers
import androidx.compose.material.icons.rounded.NightsStay
import androidx.compose.material.icons.rounded.Percent
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.CardGiftcard
import androidx.compose.material.icons.rounded.Contrast
import androidx.compose.material.icons.rounded.Engineering
import androidx.compose.material.icons.rounded.Fingerprint
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.Inventory2
import androidx.compose.material.icons.rounded.LocalShipping
import androidx.compose.material.icons.rounded.MoneyOff
import androidx.compose.material.icons.rounded.NotificationImportant
import androidx.compose.material.icons.rounded.Notifications
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.PhoneAndroid
import androidx.compose.material.icons.rounded.PointOfSale
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.ShoppingCart
import androidx.compose.material.icons.rounded.Sms
import androidx.compose.material.icons.rounded.SystemUpdate
import androidx.compose.material.icons.rounded.Verified
import androidx.compose.material.icons.rounded.Wallet
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import ir.pistonlabs.app.BuildConfig
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.Account
import ir.pistonlabs.app.data.Me
import ir.pistonlabs.app.data.Prefs
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.GradientHeader
import ir.pistonlabs.app.ui.components.Pill
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Jalali
import ir.pistonlabs.app.work.Work
import kotlinx.coroutines.launch

private data class MenuItem(val title: String, val icon: ImageVector, val color: Color, val onClick: () -> Unit)

/** زبانه «منو»: بخش‌های دیگر (نسخه کامل وب داخل برنامه) و تنظیمات برنامه */
@Composable
fun MoreScreen(c: Container, account: Account, nav: Nav) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val prefs by c.session.prefs.collectAsState(initial = Prefs())
    var me by remember { mutableStateOf<Me?>(null) }
    val release by c.updater.release.collectAsState()
    var askLogout by remember { mutableStateOf(false) }
    val canLock = remember {
        BiometricManager.from(context).canAuthenticate(
            BiometricManager.Authenticators.BIOMETRIC_WEAK or BiometricManager.Authenticators.DEVICE_CREDENTIAL,
        ) == BiometricManager.BIOMETRIC_SUCCESS
    }

    LaunchedEffect(Unit) {
        runCatching { c.api.me() }.onSuccess { me = it; c.session.updateMe(it) }
    }

    val p = account.perms
    val daily = listOfNotNull(
        if (!account.owner && account.technician.isNotBlank()) {
            MenuItem("سهم من", Icons.Rounded.Wallet, Brand.Green) { nav.web("/my-share/", "سهم من") }
        } else null,
        if (p.reminders) MenuItem("یادآوری سرویس", Icons.Rounded.NotificationsActive, Brand.Amber) { nav.due() } else null,
        if (p.appointments) MenuItem("نوبت‌ها", Icons.Rounded.CalendarMonth, Brand.Blue) { nav.web("/appointments/", "نوبت‌ها") } else null,
        MenuItem("اسکن", Icons.Rounded.QrCodeScanner, Brand.Orange600) { nav.scan() },
        MenuItem("جستجو", Icons.Rounded.Search, Brand.Slate) { nav.search() },
        if (p.parts) MenuItem("قطعات و انبار", Icons.Rounded.Inventory2, Brand.Violet) { nav.web("/parts/", "قطعات و انبار") } else null,
        if (p.sales) MenuItem("فروش قطعه", Icons.Rounded.PointOfSale, Brand.Teal) { nav.web("/sales/new/", "فروش قطعه") } else null,
        if (p.parts) MenuItem("شمارش انبار", Icons.Rounded.Checklist, Brand.Blue) { nav.web("/parts/count/", "شمارش انبار") } else null,
        if (p.parts) MenuItem("لیست خرید", Icons.Rounded.ShoppingCart, Brand.Orange600) { nav.web("/parts/shopping/", "لیست خرید") } else null,
    )
    val money = listOf(
        MenuItem("خلاصه امروز", Icons.Rounded.NightsStay, Brand.Violet) { nav.web("/evening/", "خلاصه امروز") },
        MenuItem("گرانی یک‌جا", Icons.Rounded.Percent, Brand.Rose) { nav.web("/prices/", "گرانی یک‌جا") },
        MenuItem("صندوق و بانک", Icons.Rounded.Wallet, Brand.Green) { nav.money() },
        MenuItem("بدهکاران", Icons.Rounded.MoneyOff, Brand.Rose) { nav.debtors() },
        MenuItem("هزینه‌ها", Icons.AutoMirrored.Rounded.ReceiptLong, Brand.Amber) { nav.expenses() },
        MenuItem("گزارش و سود", Icons.Rounded.BarChart, Brand.Blue) { nav.web("/report/", "گزارش") },
        MenuItem("تأمین‌کننده‌ها", Icons.Rounded.LocalShipping, Brand.Slate) { nav.web("/suppliers/", "تأمین‌کننده‌ها") },
        MenuItem("حساب تعمیرکارها", Icons.Rounded.Engineering, Brand.Violet) { nav.web("/technicians/", "تعمیرکارها") },
    )
    val shop = listOfNotNull(
        if (account.owner) MenuItem("پکیج‌های آماده", Icons.Rounded.Layers, Brand.Orange600) { nav.web("/settings/packages/", "پکیج‌های آماده") } else null,
        if (account.owner) MenuItem("نوبت آنلاین", Icons.Rounded.CalendarMonth, Brand.Teal) { nav.web("/settings/booking/", "نوبت آنلاین") } else null,
        if (account.owner) MenuItem("تنظیمات تعمیرگاه", Icons.Rounded.Settings, Brand.Slate) { nav.web("/settings/", "تنظیمات") } else null,
        if (account.owner) MenuItem("اشتراک پیستون", Icons.Rounded.Verified, Brand.Orange600) { nav.web("/account/", "اشتراک") } else null,
        if (account.owner) MenuItem("اعتبار پیامک", Icons.Rounded.Sms, Brand.Blue) { nav.web("/wallet/", "اعتبار پیامک") } else null,
        if (account.owner) MenuItem("دعوت از دوستان", Icons.Rounded.CardGiftcard, Brand.Rose) { nav.web("/invite/", "دعوت از دوستان") } else null,
        if (account.owner) MenuItem("چه کسی چه کرد", Icons.Rounded.History, Brand.Teal) { nav.web("/activity/", "چه کسی چه کرد") } else null,
    )

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(bottom = 32.dp)) {
        item {
            GradientHeader(Modifier) {
                Spacer(Modifier.statusBarsPadding())
                Text(account.shopName.ifBlank { "تعمیرگاه" }, style = MaterialTheme.typography.headlineSmall, color = Color.White)
                Text(account.userName + when {
                    account.owner -> " · مدیر"
                    account.roleLabel.isNotBlank() -> " · " + account.roleLabel
                    else -> ""
                }, color = Color.White.copy(alpha = 0.85f),
                    style = MaterialTheme.typography.bodyMedium)
                val sub = me?.subscription
                if (sub != null && me?.shop?.demo != true) {
                    Spacer(Modifier.height(10.dp))
                    val warn = sub.daysLeft <= 7
                    Row(Modifier.clip(RoundedCornerShape(12.dp)).background(Color.White.copy(alpha = if (warn) 0.95f else 0.18f))
                        .clickable(enabled = account.owner) { nav.web("/account/", "اشتراک") }.padding(10.dp, 6.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.Verified, null, tint = if (warn) Brand.Rose else Color.White, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(6.dp))
                        Text(
                            if (sub.daysLeft > 0) "${Fa.digits(sub.daysLeft)} روز از اشتراک مانده" + (sub.until?.fa?.let { " (تا ${Jalali.pretty(it)})" } ?: "")
                            else "اشتراک تمام شده؛ تمدید کنید",
                            color = if (warn) Brand.Rose else Color.White, style = MaterialTheme.typography.labelLarge,
                        )
                    }
                }
                me?.sms?.credit?.let { credit ->
                    Spacer(Modifier.height(6.dp))
                    Text("اعتبار پیامک: ${Fa.digits(credit)} پیامک", color = Color.White.copy(alpha = 0.85f),
                        style = MaterialTheme.typography.labelMedium)
                }
            }
        }
        release?.let { r ->
            item {
                CardBox(Modifier.padding(16.dp, 14.dp, 16.dp, 0.dp), color = Brand.Green.copy(alpha = 0.1f),
                    onClick = { c.updater.show() }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.SystemUpdate, null, tint = Brand.Green)
                        Spacer(Modifier.width(10.dp))
                        Column(Modifier.weight(1f)) {
                            Text("نسخه تازه پیستون آمد (${Fa.digits(r.versionName)})", style = MaterialTheme.typography.titleSmall)
                            if (r.notes.isNotBlank()) Text(r.notes, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.ink2)
                        }
                        Pill("به‌روزرسانی", Brand.Green, solid = true)
                    }
                }
            }
        }
        item { MenuGrid("کار روزانه", daily) }
        if (account.owner) item { MenuGrid("پول و حساب‌ها (فقط مدیر)", money) }
        if (shop.isNotEmpty()) item { MenuGrid("تعمیرگاه", shop) }
        item {
            Text("برنامه", style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(16.dp, 22.dp, 16.dp, 8.dp))
            CardBox(Modifier.padding(horizontal = 16.dp), padding = PaddingValues(vertical = 6.dp)) {
                SettingRow(Icons.Rounded.Contrast, "ظاهر") {
                    SingleChoiceSegmentedButtonRow {
                        listOf("auto" to "خودکار", "light" to "روشن", "dark" to "تیره").forEachIndexed { i, (code, label) ->
                            SegmentedButton(prefs.theme == code, { scope.launch { c.session.setTheme(code) } },
                                SegmentedButtonDefaults.itemShape(i, 3)) { Text(label, style = MaterialTheme.typography.labelMedium) }
                        }
                    }
                }
                HorizontalDivider(color = LocalExtra.current.line)
                SettingRow(Icons.Rounded.Fingerprint, "قفل با اثر انگشت", if (canLock) "موقع باز کردن برنامه" else "روی این گوشی قفل صفحه فعال نیست") {
                    Switch(prefs.lock && canLock, { v -> scope.launch { c.session.setLock(v) } }, enabled = canLock)
                }
                HorizontalDivider(color = LocalExtra.current.line)
                SettingRow(Icons.Rounded.Notifications, "خلاصه صبح", "هر روز ساعت ۹: یادآوری‌ها و موتورهای آماده") {
                    Switch(prefs.notify, { v -> scope.launch { c.session.setNotify(v); Work.schedule(context, v) } })
                }
                HorizontalDivider(color = LocalExtra.current.line)
                if (account.owner) {
                    SettingRow(Icons.Rounded.NightsStay, "خلاصه شب", "هر شب ساعت ۹: موتورها، دریافتی، بدهکار و صندوق") {
                        Switch(prefs.evening, { v -> scope.launch { c.session.setEvening(v) } })
                    }
                    HorizontalDivider(color = LocalExtra.current.line)
                }
                SettingRow(Icons.Rounded.NotificationsActive, "خبر فوری", "مشتری برآورد را تأیید کرد یا نوبت آنلاین خواست") {
                    Switch(prefs.events, { v -> scope.launch { c.session.setEvents(v) } })
                }
                HorizontalDivider(color = LocalExtra.current.line)
                LinkRow(Icons.Rounded.NotificationImportant, "اعلان‌ها نمی‌آید؟", "گوشی را بررسی و درست کنید") { nav.notifications() }
                HorizontalDivider(color = LocalExtra.current.line)
                LinkRow(Icons.Rounded.SystemUpdate, "بررسی نسخه تازه", "نسخه این گوشی: ${Fa.digits(BuildConfig.VERSION_NAME)}") {
                    scope.launch {
                        val answered = c.updater.check()
                        if (c.updater.release.value == null) Toast.makeText(context,
                            if (answered) "آخرین نسخه را دارید." else "اینترنت وصل نیست؛ بعداً دوباره بزنید.", Toast.LENGTH_SHORT).show()
                    }
                }
                HorizontalDivider(color = LocalExtra.current.line)
                Row(Modifier.fillMaxWidth().clickable { nav.devices() }.padding(16.dp, 14.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Rounded.PhoneAndroid, null, tint = LocalExtra.current.muted)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text("گوشی‌های واردشده", style = MaterialTheme.typography.bodyLarge)
                        Text(if (account.owner) "همه گوشی‌های کارکنان؛ گوشی گم‌شده را بیرون کنید" else "گوشی‌هایی که با حساب شما وارد شده‌اند",
                            style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                    }
                }
            }
        }
        item {
            CardBox(Modifier.padding(16.dp, 16.dp, 16.dp, 0.dp), onClick = { askLogout = true }) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.AutoMirrored.Rounded.ExitToApp, null, tint = Brand.Rose)
                    Spacer(Modifier.width(12.dp))
                    Text("خروج از حساب", color = Brand.Rose, style = MaterialTheme.typography.titleSmall)
                }
            }
        }
        item {
            Column(Modifier.fillMaxWidth().padding(top = 22.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Text("پیستون · نسخه ${Fa.digits(BuildConfig.VERSION_NAME)}", style = MaterialTheme.typography.labelMedium,
                    color = LocalExtra.current.muted)
                Text("ساخت Piston Labs", style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted)
            }
        }
    }

    if (askLogout) AlertDialog(
        onDismissRequest = { askLogout = false },
        title = { Text("خروج از حساب؟") },
        text = { Text("برای ورود دوباره رمز یا کد پیامکی لازم است.") },
        confirmButton = { TextButton(onClick = { askLogout = false; nav.signOut() }) { Text("خروج", color = Brand.Rose) } },
        dismissButton = { TextButton(onClick = { askLogout = false }) { Text("نه") } },
    )
}

@Composable
private fun MenuGrid(title: String, items: List<MenuItem>) {
    Column(Modifier.padding(horizontal = 16.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium, modifier = Modifier.padding(top = 22.dp, bottom = 8.dp))
        items.chunked(3).forEach { row ->
            Row(Modifier.fillMaxWidth().padding(bottom = 10.dp), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                row.forEach { item -> Tile(item, Modifier.weight(1f)) }
                repeat(3 - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
    }
}

@Composable
private fun Tile(item: MenuItem, modifier: Modifier) {
    Column(
        modifier.clip(RoundedCornerShape(18.dp)).background(LocalExtra.current.card).clickable(onClick = item.onClick)
            .padding(vertical = 14.dp, horizontal = 6.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(Modifier.size(42.dp).clip(RoundedCornerShape(14.dp)).background(item.color.copy(alpha = 0.12f)), contentAlignment = Alignment.Center) {
            Icon(item.icon, null, tint = item.color)
        }
        Spacer(Modifier.height(8.dp))
        Text(item.title, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold, maxLines = 1)
    }
}

@Composable
private fun LinkRow(icon: ImageVector, title: String, subtitle: String, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(onClick = onClick).padding(16.dp, 14.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, null, tint = LocalExtra.current.muted)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
        }
    }
}

@Composable
private fun SettingRow(icon: ImageVector, title: String, subtitle: String = "", trailing: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(16.dp, 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Icon(icon, null, tint = LocalExtra.current.muted)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (subtitle.isNotBlank()) Text(subtitle, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
        }
        trailing()
    }
}

