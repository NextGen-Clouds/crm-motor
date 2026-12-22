package ir.pistonlabs.app.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.CalendarMonth
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.HourglassBottom
import androidx.compose.material.icons.rounded.Sms
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.Appointment
import ir.pistonlabs.app.data.LeftBehind
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.Pill
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Intents
import ir.pistonlabs.app.util.Jalali
import kotlinx.coroutines.launch

private fun toast(context: android.content.Context, text: String) =
    android.widget.Toast.makeText(context, text, android.widget.Toast.LENGTH_LONG).show()

/** درخواست‌های نوبت آنلاین: تأیید با یک ضربه */
@Composable
fun RequestsCard(c: Container, requests: List<Appointment>, modifier: Modifier = Modifier, onAll: () -> Unit, onChanged: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val gone = remember(requests) { mutableStateListOf<Int>() }
    var busy by remember { mutableStateOf<Int?>(null) }
    val rows = requests.filter { it.id !in gone }
    if (rows.isEmpty()) return

    fun decide(a: Appointment, accept: Boolean) {
        busy = a.id
        scope.launch {
            runCatching { c.api.decide(a.id, accept) }
                .onSuccess { r ->
                    gone.add(a.id)
                    when {
                        !accept -> toast(context, "درخواست رد شد.")
                        r.sms == "sent" -> toast(context, "نوبت تأیید شد و پیامک برای مشتری رفت.")
                        r.sms == "failed" -> toast(context, "نوبت تأیید شد ولی پیامک نرفت: ${r.error}")
                        else -> { toast(context, "نوبت تأیید شد؛ پیامک را بفرستید."); Intents.sms(context, r.phone, r.text) }
                    }
                    onChanged()
                }
                .onFailure { e ->
                    val err = e.asApi()
                    if (err.status == 409) { gone.add(a.id); onChanged() }
                    toast(context, err.message)
                }
            busy = null
        }
    }

    CardBox(modifier) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.CalendarMonth, null, tint = Brand.Teal)
            Spacer(Modifier.width(8.dp))
            Text("درخواست نوبت آنلاین", style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            Pill(Fa.digits(rows.size), Brand.Teal)
        }
        rows.take(3).forEach { a ->
            HorizontalDivider(Modifier.padding(vertical = 10.dp), color = LocalExtra.current.line)
            Text(a.display, style = MaterialTheme.typography.titleSmall)
            Text(listOf(Jalali.pretty(a.date?.fa), a.time.takeIf { it.isNotBlank() }?.let { "ساعت ${Fa.digits(it)}" }.orEmpty(), a.bike, a.service)
                .filter { it.isNotBlank() }.joinToString(" · "), style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.ink2)
            Row(Modifier.fillMaxWidth().padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                Button(onClick = { decide(a, true) }, enabled = busy == null, colors = ButtonDefaults.buttonColors(containerColor = Brand.Green, contentColor = Color.White),
                    modifier = Modifier.weight(1f)) {
                    Icon(Icons.Rounded.Check, null); Spacer(Modifier.width(6.dp)); Text("تأیید", color = Color.White)
                }
                TextButton(onClick = { decide(a, false) }, enabled = busy == null) { Text("رد", color = Brand.Rose) }
                IconButton(onClick = { Intents.call(context, a.phone) }) { Icon(Icons.Rounded.Call, "تماس", tint = Brand.Green) }
            }
        }
        if (rows.size > 3) TextButton(onClick = onAll) { Text("همه ${Fa.digits(rows.size)} درخواست") }
    }
}

/** موتورهایی که ۳ روز یا بیشتر آماده‌اند و مشتری نبرده */
@Composable
fun LeftBehindCard(c: Container, rows: List<LeftBehind>, modifier: Modifier = Modifier, onJob: (Int) -> Unit) {
    if (rows.isEmpty()) return
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val sent = remember(rows) { mutableStateListOf<Int>() }
    var busy by remember { mutableStateOf<Int?>(null) }
    CardBox(modifier) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.HourglassBottom, null, tint = Brand.Amber)
            Spacer(Modifier.width(8.dp))
            Column(Modifier.weight(1f)) {
                Text("موتورهای جامانده", style = MaterialTheme.typography.titleMedium)
                Text("آماده‌اند ولی نبرده‌اند", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
            }
            Pill(Fa.digits(rows.size), Brand.Amber)
        }
        rows.take(4).forEach { r ->
            HorizontalDivider(Modifier.padding(vertical = 8.dp), color = LocalExtra.current.line)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f).clickable { onJob(r.job.id) }) {
                    Text(r.job.customer.display, style = MaterialTheme.typography.titleSmall)
                    Text(listOf(r.job.bike.title.ifBlank { "موتور" }, "${Fa.digits(r.days)} روز آماده",
                        if (r.balance > 0) "مانده ${Fa.shortMoney(r.balance)}" else "").filter { it.isNotBlank() }.joinToString(" · "),
                        style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                }
                if (r.job.customer.phone.isNotBlank()) IconButton(onClick = { Intents.call(context, r.job.customer.phone) }) {
                    Icon(Icons.Rounded.Call, "تماس", tint = Brand.Green)
                }
                if (!r.smsOk || r.job.id in sent) Pill("پیامک رفت", Brand.Green, icon = Icons.Rounded.Check)
                else TextButton(enabled = busy == null, onClick = {
                    busy = r.job.id
                    scope.launch {
                        runCatching { c.api.pickupSms(r.job.id) }
                            .onSuccess { s ->
                                if (s.error.isBlank()) sent.add(r.job.id)
                                when {
                                    s.sent -> toast(context, "پیامک برای مشتری رفت.")
                                    s.error.isNotBlank() -> toast(context, s.error)
                                    else -> Intents.sms(context, s.phone, s.text)
                                }
                            }
                            .onFailure { toast(context, it.asApi().message) }
                        busy = null
                    }
                }) { Icon(Icons.Rounded.Sms, null, tint = Brand.Amber); Spacer(Modifier.width(4.dp)); Text("پیامک") }
            }
        }
        Spacer(Modifier.height(2.dp))
    }
}
