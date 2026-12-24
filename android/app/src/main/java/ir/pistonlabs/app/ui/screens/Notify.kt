package ir.pistonlabs.app.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.BatteryChargingFull
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.Notifications
import androidx.compose.material.icons.rounded.NotificationsActive
import androidx.compose.material.icons.rounded.PhoneAndroid
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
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
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.PistonTopBar
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.SecondaryButton
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.NotifyHealth
import ir.pistonlabs.app.util.Vendor
import ir.pistonlabs.app.work.Work
import kotlinx.coroutines.launch

/** وضعیت تازه؛ بعد از برگشتن از تنظیمات گوشی دوباره خوانده می‌شود */
@Composable
private fun rememberHealth(): NotifyHealth {
    val context = LocalContext.current
    var health by remember { mutableStateOf(NotifyHealth.read(context)) }
    LifecycleResumeEffect(Unit) {
        health = NotifyHealth.read(context)
        onPauseOrDispose { }
    }
    return health
}

/** «چند دقیقه پیش» برای آخرین باری که برنامه در پس‌زمینه خبرها را گرفت */
fun ago(then: Long, now: Long = System.currentTimeMillis()): String {
    val minutes = ((now - then) / 60_000).coerceAtLeast(0)
    return when {
        minutes < 2 -> "همین الان"
        minutes < 60 -> "${Fa.digits(minutes)} دقیقه پیش"
        minutes < 48 * 60 -> "${Fa.digits(minutes / 60)} ساعت پیش"
        else -> "${Fa.digits(minutes / 1440)} روز پیش"
    }
}

/** «اعلان‌ها نمی‌آید؟»: وضعیت همین گوشی و درست کردن هر مورد با یک دکمه */
@Composable
fun NotifyScreen(c: Container, onBack: () -> Unit, vendor: Vendor? = Vendor.of()) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val snack = remember { SnackbarHostState() }
    val health = rememberHealth()
    var watched by remember { mutableStateOf(0L) }
    LaunchedEffect(health) { watched = c.session.watchedAt() }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snack) },
        topBar = { PistonTopBar("اعلان‌ها نمی‌آید؟", onBack = onBack, subtitle = "بعضی گوشی‌ها برای باتری جلوی خبرها را می‌گیرند") },
    ) { inner ->
        LazyColumn(Modifier.padding(inner), contentPadding = PaddingValues(16.dp, 8.dp, 16.dp, 32.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item {
                val color = if (health.ok) Brand.Green else Brand.Amber
                CardBox(color = color.copy(alpha = 0.1f)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(if (health.ok) Icons.Rounded.CheckCircle else Icons.Rounded.ErrorOutline, null, tint = color, modifier = Modifier.size(30.dp))
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text(when {
                                health.ok -> "تنظیم‌های اندروید درست است"
                                health.allowed || health.battery -> "یک مورد را درست کنید"
                                else -> "دو مورد را درست کنید"
                            }, style = MaterialTheme.typography.titleMedium)
                            Text(if (watched > 0) "آخرین بررسی خبرها در پس‌زمینه: ${ago(watched)}" else "هنوز بررسی خبرها در پس‌زمینه انجام نشده.",
                                style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.ink2)
                        }
                    }
                }
            }
            item {
                Check(Icons.Rounded.Notifications, "اجازه اعلان", health.allowed,
                    if (health.allowed) "روشن است." else "اعلان پیستون روی این گوشی بسته است.", "روشن کردن") { NotifyHealth.openNotifications(context) }
            }
            item {
                Check(Icons.Rounded.BatteryChargingFull, "محدودیت باتری", health.battery,
                    if (health.battery) "پیستون از صرفه‌جویی باتری معاف است."
                    else "گوشی ممکن است پیستون را در پس‌زمینه ببندد. مصرف باتری پیستون کم است: هر ۱۵ دقیقه یک پرسش کوتاه.",
                    "برداشتن محدودیت") { NotifyHealth.openBattery(context) }
            }
            if (vendor != null) item {
                CardBox {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Bubble(Icons.Rounded.PhoneAndroid, Brand.Blue)
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text("مخصوص ${vendor.label}", style = MaterialTheme.typography.titleSmall)
                            Text("این گوشی یک تنظیم جدا هم دارد", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                        }
                    }
                    vendor.steps.forEachIndexed { i, step ->
                        Row(Modifier.padding(top = 10.dp)) {
                            Text("${Fa.digits(i + 1)}.", color = Brand.Orange600, style = MaterialTheme.typography.titleSmall)
                            Spacer(Modifier.width(8.dp))
                            Text(step, style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                    Spacer(Modifier.height(12.dp))
                    SecondaryButton("باز کردن تنظیمات", { NotifyHealth.openVendor(context, vendor) }, Modifier.fillMaxWidth())
                    Text("اسم گزینه‌ها در هر مدل کمی فرق دارد.", style = MaterialTheme.typography.bodySmall,
                        color = LocalExtra.current.muted, modifier = Modifier.padding(top = 8.dp))
                }
            }
            item {
                PrimaryButton("یک اعلان آزمایشی بفرست", {
                    val sent = Work.showTest(context)
                    scope.launch { snack.showSnackbar(if (sent) "فرستاده شد؛ بالای صفحه را ببینید." else "اول «اجازه اعلان» را روشن کنید.") }
                }, Modifier.fillMaxWidth(), icon = Icons.Rounded.NotificationsActive)
            }
        }
    }
}

@Composable
private fun Bubble(icon: ImageVector, color: Color) = Box(Modifier.size(42.dp).clip(CircleShape).background(color.copy(alpha = 0.12f)),
    contentAlignment = Alignment.Center) { Icon(icon, null, tint = color) }

@Composable
private fun Check(icon: ImageVector, title: String, ok: Boolean, text: String, action: String, onFix: () -> Unit) {
    CardBox {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Bubble(icon, if (ok) Brand.Green else Brand.Amber)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall)
                Text(text, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.ink2)
            }
            if (ok) Icon(Icons.Rounded.CheckCircle, "درست است", tint = Brand.Green)
        }
        if (!ok) {
            Spacer(Modifier.height(12.dp))
            PrimaryButton(action, onFix, Modifier.fillMaxWidth())
        }
    }
}

/** کارت خانه: فقط وقتی چیزی جلوی اعلان را گرفته و کاربر قبلاً نبسته */
@Composable
fun NotifyHint(c: Container, modifier: Modifier = Modifier, onOpen: () -> Unit) {
    val scope = rememberCoroutineScope()
    val health = rememberHealth()
    var hidden by remember { mutableStateOf(true) }
    LaunchedEffect(Unit) { hidden = c.session.notifyHintClosed() }
    if (hidden || health.ok) return
    CardBox(modifier, onClick = onOpen, padding = PaddingValues(14.dp, 8.dp, 6.dp, 8.dp), color = Brand.Amber.copy(alpha = 0.1f)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.NotificationsActive, null, tint = Brand.Amber)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text("شاید اعلان‌ها به شما نرسد", style = MaterialTheme.typography.titleSmall)
                Text("گوشی جلوی خبرهای فوری را می‌گیرد", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.ink2)
            }
            TextButton(onClick = onOpen) { Text("درست کن") }
            IconButton(onClick = { hidden = true; scope.launch { c.session.closeNotifyHint() } }) {
                Icon(Icons.Rounded.Close, "بستن", tint = LocalExtra.current.muted, modifier = Modifier.size(18.dp))
            }
        }
    }
}
