package ir.pistonlabs.app.ui.screens

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Link
import androidx.compose.material.icons.rounded.Print
import androidx.compose.material.icons.rounded.Share
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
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
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.layer.drawLayer
import androidx.compose.ui.graphics.rememberGraphicsLayer
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import androidx.print.PrintHelper
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.Account
import ir.pistonlabs.app.data.Catalog
import ir.pistonlabs.app.data.Job
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.SecondaryButton
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Intents
import ir.pistonlabs.app.util.Jalali
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File

// ---------- ویرایش کارت کار ----------

private val PROMISE_DAYS = listOf("امروز" to 0, "فردا" to 1, "پس‌فردا" to 2, "۳ روز" to 3, "یک هفته" to 7)

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun EditJobSheet(job: Job, catalog: Catalog?, onDismiss: () -> Unit, onSave: (JsonObject) -> Unit) {
    var complaint by remember { mutableStateOf(job.complaint) }
    var notes by remember { mutableStateOf(job.notes) }
    var customerNote by remember { mutableStateOf(job.customerNote) }
    var technician by remember { mutableStateOf(job.technicianId) }
    // null = بدون تغییر، "" = بدون موعد، یا تاریخ شمسی
    var promised by remember { mutableStateOf<String?>(null) }
    var km by remember { mutableStateOf(job.km?.let { Fa.digits(it) } ?: "") }
    var estimate by remember { mutableStateOf(job.estimate?.let { Fa.money(it) } ?: "") }
    var discount by remember { mutableStateOf(if (job.discount > 0) Fa.money(job.discount) else "") }
    var warranty by remember { mutableStateOf(job.warrantyDays?.let { Fa.digits(it) } ?: "") }
    var urgent by remember { mutableStateOf(job.urgent) }

    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(horizontal = 20.dp).navigationBarsPadding().imePadding().verticalScroll(rememberScrollState())) {
            Text("ویرایش کارت کار #${Fa.digits(job.no)}", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(14.dp))
            Field(complaint, { complaint = it }, "مشکل از زبان مشتری", singleLine = false)
            Spacer(Modifier.height(8.dp))
            Field(notes, { notes = it }, "یادداشت تعمیرکار (فقط داخل تعمیرگاه)", singleLine = false)
            Spacer(Modifier.height(8.dp))
            Field(customerNote, { customerNote = it }, "توضیح برای مشتری (روی فاکتور)", singleLine = false)

            if (!catalog?.technicians.isNullOrEmpty()) {
                Spacer(Modifier.height(14.dp))
                Text("تعمیرکار", style = MaterialTheme.typography.labelLarge)
                Row(Modifier.horizontalScroll(rememberScrollState()).padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    catalog!!.technicians.forEach { t ->
                        FilterChip(technician == t.id, { technician = if (technician == t.id) null else t.id }, label = { Text(t.name) })
                    }
                }
            }

            Spacer(Modifier.height(10.dp))
            val now = when (promised) {
                null -> job.promised?.fa?.let { "الان: ${Jalali.pretty(it)}" } ?: "الان: بدون موعد"
                "" -> "بدون موعد"
                else -> Jalali.pretty(promised)
            }
            Text("موعد تحویل · $now", style = MaterialTheme.typography.labelLarge)
            FlowRow(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                PROMISE_DAYS.forEach { (label, days) ->
                    val value = Fa.en(Jalali.daysFromToday(days).toString())
                    FilterChip(promised == value, { promised = value }, label = { Text(label) })
                }
                if (job.promised != null) FilterChip(promised == "", { promised = "" }, label = { Text("بدون موعد") })
            }

            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Field(km, { km = it }, "کیلومتر", KeyboardType.Number, modifier = Modifier.weight(1f))
                if (job.can.prices) {
                    Field(estimate, { estimate = it }, "هزینه تقریبی", KeyboardType.Number, money = true, modifier = Modifier.weight(1f))
                }
            }
            // تخفیف و گارانتی پول و تعهد تعمیرگاه است؛ در اپ فقط برای مدیر
            if (job.can.money) {
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Field(discount, { discount = it }, "تخفیف (تومان)", KeyboardType.Number, money = true, modifier = Modifier.weight(1f))
                    if (!job.isWarranty) Field(warranty, { warranty = it }, "گارانتی (روز)", KeyboardType.Number, modifier = Modifier.weight(1f))
                }
            }
            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("فوری (بالای فهرست کارها)", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                Switch(urgent, { urgent = it })
            }
            Spacer(Modifier.height(8.dp))
            PrimaryButton("ذخیره", icon = Icons.Rounded.Check, modifier = Modifier.fillMaxWidth(), onClick = {
                onSave(buildJsonObject {
                    put("complaint", complaint.trim())
                    put("notes", notes.trim())
                    put("customer_note", customerNote.trim())
                    put("technician", technician?.toString() ?: "")
                    promised?.let { put("promised_date", it) }
                    put("km", Fa.en(km).filter { it.isDigit() })
                    if (job.can.prices) put("estimate", Fa.en(estimate))
                    put("urgent", urgent)
                    if (job.can.money) {
                        put("discount", Fa.en(discount))
                        if (!job.isWarranty) put("warranty_days", Fa.en(warranty).filter { it.isDigit() })
                    }
                })
            })
            Spacer(Modifier.height(24.dp))
        }
    }
}

// ---------- فاکتور (عکس برای واتساپ و چاپ) ----------

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun InvoiceSheet(job: Job, account: Account, c: Container, onDismiss: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val layer = rememberGraphicsLayer()
    var shopPhone by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    val qr = remember(job.publicLink) { job.publicLink.takeIf { it.isNotBlank() }?.let { qrBitmap(it, 300) } }
    LaunchedEffect(Unit) { shopPhone = c.session.shopPhone() }

    suspend fun capture(): Bitmap = layer.toImageBitmap().asAndroidBitmap().copy(Bitmap.Config.ARGB_8888, false)

    fun share(toCustomer: Boolean) {
        busy = true
        scope.launch {
            val bitmap = capture()
            val uri = withContext(Dispatchers.IO) { saveForShare(context, bitmap, "piston-invoice-${job.no}.png") }
            busy = false
            val text = "فاکتور تعمیر موتور — ${account.shopName}\n${job.publicLink}"
            if (!(toCustomer && whatsappImage(context, job.customer.phone, uri, text))) {
                val send = Intent(Intent.ACTION_SEND).setType("image/png").putExtra(Intent.EXTRA_STREAM, uri)
                    .putExtra(Intent.EXTRA_TEXT, text).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                context.startActivity(Intent.createChooser(send, "فرستادن فاکتور"))
            }
        }
    }

    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.navigationBarsPadding()) {
            Box(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()).fillMaxWidth(), contentAlignment = Alignment.TopCenter) {
                Box(Modifier.padding(horizontal = 16.dp).clip(RoundedCornerShape(12.dp)).drawWithContent {
                    layer.record { this@drawWithContent.drawContent() }
                    drawLayer(layer)
                }) { InvoicePaper(job, account.shopName, shopPhone, qr) }
            }
            Column(Modifier.padding(16.dp)) {
                PrimaryButton("فرستادن به واتساپ مشتری", icon = Icons.AutoMirrored.Rounded.Send, loading = busy,
                    modifier = Modifier.fillMaxWidth(), onClick = { share(toCustomer = true) })
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SecondaryButton("ارسال", { share(toCustomer = false) }, Modifier.weight(1f), icon = Icons.Rounded.Share)
                    SecondaryButton("چاپ", {
                        scope.launch {
                            val bitmap = capture()
                            runCatching {
                                PrintHelper(context).apply { scaleMode = PrintHelper.SCALE_MODE_FIT }
                                    .printBitmap("فاکتور ${Fa.digits(job.no)}", bitmap)
                            }
                        }
                    }, Modifier.weight(1f), icon = Icons.Rounded.Print)
                    SecondaryButton("لینک", { Intents.share(context, "وضعیت تعمیر موتور شما:\n${job.publicLink}") },
                        Modifier.weight(1f), icon = Icons.Rounded.Link)
                }
            }
        }
    }
}

private val Ink = Color(0xFF0F172A)
private val Muted = Color(0xFF64748B)
private val Rule = Color(0xFFE2E8F0)

/** خود فاکتور: همیشه روشن (مثل کاغذ)، هر حالتی که برنامه دارد */
@Composable
fun InvoicePaper(job: Job, shopName: String, shopPhone: String, qr: ImageBitmap?) {
    Column(Modifier.width(360.dp).background(Color.White).padding(20.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(shopName.ifBlank { "تعمیرگاه" }, color = Ink, fontSize = 20.sp, fontWeight = FontWeight.Black)
                if (shopPhone.isNotBlank()) Text("تلفن ${Fa.digits(shopPhone)}", color = Muted, fontSize = 12.sp)
            }
            Column(horizontalAlignment = Alignment.End) {
                Text("فاکتور تعمیر", color = Brand.Orange600, fontSize = 13.sp, fontWeight = FontWeight.Bold)
                Text("#${Fa.digits(job.no)}", color = Ink, fontSize = 18.sp, fontWeight = FontWeight.Black)
            }
        }
        Spacer(Modifier.height(10.dp))
        Box(Modifier.fillMaxWidth().height(3.dp).background(Brand.Orange600))
        Spacer(Modifier.height(12.dp))
        InfoRow("مشتری", job.customer.display)
        InfoRow("موتور", listOf(job.bike.title, job.bike.plate.takeIf { it.isNotBlank() }?.let { "پلاک $it" })
            .filterNotNull().joinToString(" · "))
        job.km?.let { InfoRow("کیلومتر", Fa.money(it)) }
        InfoRow("تاریخ", Jalali.pretty((job.delivered ?: job.date)?.fa))
        Spacer(Modifier.height(12.dp))
        HorizontalDivider(color = Rule)
        job.lines.forEach { l ->
            Row(Modifier.padding(vertical = 7.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(l.description, color = Ink, fontSize = 13.sp)
                    if (l.qty != 1.0) Text("${Fa.digits(if (l.qty % 1.0 == 0.0) l.qty.toLong() else l.qty)} × ${Fa.money(l.unitPrice)}",
                        color = Muted, fontSize = 11.sp)
                }
                Text(Fa.money(l.amount), color = Ink, fontSize = 13.sp, fontWeight = FontWeight.Bold)
            }
            HorizontalDivider(color = Rule)
        }
        if (job.lines.isEmpty()) Text("هنوز ردیفی ثبت نشده.", color = Muted, fontSize = 12.sp, modifier = Modifier.padding(vertical = 8.dp))
        Spacer(Modifier.height(8.dp))
        if (job.discount > 0) SumRow("تخفیف", "−" + Fa.money(job.discount))
        SumRow("جمع کل", Fa.money(job.grandTotal) + " تومان", strong = true)
        if (job.paid > 0) SumRow("پرداخت شده", Fa.money(job.paid))
        if (job.balance > 0) SumRow("مانده", Fa.money(job.balance) + " تومان", strong = true, color = Brand.Rose)
        else if (job.grandTotal > 0) SumRow("وضعیت", "تسویه شد ✓", color = Brand.Green)
        if (job.customerNote.isNotBlank()) {
            Spacer(Modifier.height(10.dp))
            Text(job.customerNote, color = Ink, fontSize = 12.sp)
        }
        if (qr != null) {
            Spacer(Modifier.height(14.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Image(qr, null, Modifier.size(84.dp))
                Spacer(Modifier.width(10.dp))
                Text("با دوربین گوشی اسکن کنید: فاکتور آنلاین و وضعیت تعمیر", color = Muted, fontSize = 11.sp, modifier = Modifier.weight(1f))
            }
        }
        Spacer(Modifier.height(12.dp))
        Text("صادر شده با پیستون · pistonlabs.ir", color = Muted, fontSize = 10.sp, textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth())
    }
}

@Composable
private fun InfoRow(label: String, value: String) {
    if (value.isBlank()) return
    Row(Modifier.padding(vertical = 2.dp)) {
        Text(label, color = Muted, fontSize = 12.sp, modifier = Modifier.width(70.dp))
        Text(value, color = Ink, fontSize = 13.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun SumRow(label: String, value: String, strong: Boolean = false, color: Color = Ink) {
    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp)) {
        Text(label, color = if (strong) Ink else Muted, fontSize = if (strong) 14.sp else 12.sp,
            fontWeight = if (strong) FontWeight.Bold else null, modifier = Modifier.weight(1f))
        Text(value, color = color, fontSize = if (strong) 16.sp else 13.sp, fontWeight = if (strong) FontWeight.Black else FontWeight.Bold)
    }
}

/** QR آدرس فاکتور آنلاین (بدون اینترنت ساخته می‌شود) */
fun qrBitmap(text: String, size: Int): ImageBitmap? = runCatching {
    val matrix = QRCodeWriter().encode(text, BarcodeFormat.QR_CODE, size, size, mapOf(EncodeHintType.MARGIN to 1))
    val pixels = IntArray(size * size) { i -> if (matrix[i % size, i / size]) 0xFF0F172A.toInt() else 0xFFFFFFFF.toInt() }
    Bitmap.createBitmap(pixels, size, size, Bitmap.Config.ARGB_8888).asImageBitmap()
}.getOrNull()

private fun saveForShare(context: Context, bitmap: Bitmap, name: String): Uri {
    val dir = File(context.cacheDir, "share").apply { mkdirs() }
    dir.listFiles()?.forEach { it.delete() }   // فقط آخرین فاکتور
    val file = File(dir, name)
    file.outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    return FileProvider.getUriForFile(context, context.packageName + ".files", file)
}

/** مستقیم به گفتگوی واتساپ همین مشتری (واتساپ معمولی یا بیزینس)؛ اگر نشد false */
private fun whatsappImage(context: Context, phone: String, uri: Uri, text: String): Boolean {
    val intl = if (phone.startsWith("0")) "98" + phone.drop(1) else phone
    for (pkg in listOf("com.whatsapp", "com.whatsapp.w4b")) {
        val intent = Intent(Intent.ACTION_SEND).setType("image/png").setPackage(pkg)
            .putExtra(Intent.EXTRA_STREAM, uri).putExtra(Intent.EXTRA_TEXT, text)
            .putExtra("jid", "$intl@s.whatsapp.net")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        try {
            context.startActivity(intent); return true
        } catch (_: ActivityNotFoundException) {
        } catch (_: SecurityException) {
        }
    }
    return false
}
