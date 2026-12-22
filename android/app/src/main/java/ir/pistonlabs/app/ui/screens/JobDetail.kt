package ir.pistonlabs.app.ui.screens

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.AddAPhoto
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.automirrored.rounded.ReceiptLong
import androidx.compose.material.icons.rounded.LocalFireDepartment
import androidx.compose.material.icons.rounded.Payments
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Sms
import androidx.compose.material.icons.rounded.Speed
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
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
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.Account
import ir.pistonlabs.app.data.ApiException
import ir.pistonlabs.app.data.CancelPart
import ir.pistonlabs.app.data.Catalog
import ir.pistonlabs.app.data.Job
import ir.pistonlabs.app.data.JobResult
import ir.pistonlabs.app.data.Part
import ir.pistonlabs.app.data.json
import ir.pistonlabs.app.ui.components.Avatar
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.ErrorState
import ir.pistonlabs.app.ui.components.FullLoading
import ir.pistonlabs.app.ui.components.Load
import ir.pistonlabs.app.ui.components.MoneyText
import ir.pistonlabs.app.ui.components.Pill
import ir.pistonlabs.app.ui.components.PistonTopBar
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.SectionTitle
import ir.pistonlabs.app.ui.components.StatusPill
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.ui.theme.statusColor
import ir.pistonlabs.app.util.CodeReader
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Images
import ir.pistonlabs.app.util.Intents
import ir.pistonlabs.app.util.Jalali
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.builtins.ListSerializer
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** ترتیب وضعیت‌های کار، همان نسخه وب */
private val FLOW = listOf("received", "approval", "progress", "parts", "ready", "delivered")

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun JobDetailScreen(c: Container, account: Account, id: Int, nav: Nav, onBack: () -> Unit, flash: String? = null) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val haptic = LocalHapticFeedback.current
    val snack = remember { SnackbarHostState() }
    var state by remember { mutableStateOf<Load<Job>>(Load.Loading) }
    var catalog by remember { mutableStateOf<Catalog?>(null) }
    var busy by remember { mutableStateOf(false) }
    var sheet by remember { mutableStateOf<String?>(null) }      // status | line | pay | photo
    var cancelAsk by remember { mutableStateOf<ApiException?>(null) }
    var confirmDelete by remember { mutableStateOf<(() -> Unit)?>(null) }
    var againPack by remember { mutableStateOf<Pair<String, () -> Unit>?>(null) }
    var photoStage by remember { mutableStateOf("before") }
    var captureUri by remember { mutableStateOf<Uri?>(null) }

    fun load(pull: Boolean = false) {
        val cur = state
        if (pull && cur is Load.Ready) state = cur.copy(refreshing = true)
        scope.launch {
            runCatching { c.api.job(id) }
                .onSuccess { state = Load.Ready(it) }
                .onFailure { e -> state = if (state is Load.Ready) (state as Load.Ready).copy(refreshing = false) else Load.Failed(e.asApi()) }
        }
    }

    /** هر کاری که کارت تازه برمی‌گرداند */
    fun act(done: String? = null, block: suspend () -> JobResult) {
        busy = true
        scope.launch {
            runCatching { block() }
                .onSuccess { r ->
                    state = Load.Ready(r.job)
                    haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                    val notes = buildList {
                        done?.let(::add)
                        r.sms?.let { add(if (it.ok) "پیامک «${it.label}» برای مشتری رفت." else "پیامک نرفت: ${it.error}") }
                        if (r.warning.isNotBlank()) add(r.warning)
                        addAll(r.notes)
                    }
                    if (notes.isNotEmpty()) snack.showSnackbar(notes.joinToString("\n"))
                }
                .onFailure { e ->
                    val err = e.asApi()
                    if (err.status == 409 && err.code == "cancel_details") cancelAsk = err else snack.showSnackbar(err.message)
                }
            busy = false
        }
    }

    fun upload(uri: Uri) {
        busy = true
        scope.launch {
            val bytes = withContext(Dispatchers.IO) { Images.compress(context, uri) }
            if (bytes == null) {
                snack.showSnackbar("عکس خوانده نشد."); busy = false; return@launch
            }
            runCatching { c.api.uploadPhoto(id, photoStage, bytes) }
                .onSuccess { state = Load.Ready(it.job); snack.showSnackbar("عکس ذخیره شد.") }
                .onFailure { snack.showSnackbar(it.asApi().message) }
            busy = false
        }
    }

    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        if (ok) captureUri?.let(::upload)
    }
    val gallery = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> uri?.let(::upload) }

    // پیام صفحه قبل (مثلاً «پذیرش ثبت شد») فقط یک بار
    val firstFlash = remember { flash }
    LaunchedEffect(id) {
        load()
        catalog = runCatching { c.catalog() }.getOrNull()
    }
    LaunchedEffect(Unit) { firstFlash?.let { snack.showSnackbar(it) } }

    val job = (state as? Load.Ready)?.data
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snack) },
        topBar = {
            PistonTopBar(
                title = job?.let { "کار #${Fa.digits(it.no)}" } ?: "کار",
                subtitle = job?.let { "پذیرش ${Jalali.pretty(it.date?.fa)}" },
                onBack = onBack,
            ) {
                if (job != null) {
                    if (job.can.edit) IconButton(onClick = { sheet = "edit" }) { Icon(Icons.Rounded.Edit, "ویرایش کارت") }
                    if (job.can.prices) IconButton(onClick = { sheet = "invoice" }) { Icon(Icons.AutoMirrored.Rounded.ReceiptLong, "فاکتور") }
                    IconButton(onClick = { nav.web(job.webUrl, "کار #${Fa.digits(job.no)}") }) {
                        Icon(Icons.AutoMirrored.Rounded.OpenInNew, "باز کردن در نسخه کامل")
                    }
                }
            }
        },
    ) { inner ->
        when (val s = state) {
            is Load.Loading -> Box(Modifier.padding(inner)) { FullLoading() }
            is Load.Failed -> Box(Modifier.padding(inner)) { ErrorState(s.error, { state = Load.Loading; load() }) }
            is Load.Ready -> PullToRefreshBox(s.refreshing, { load(true) }, Modifier.padding(inner).fillMaxSize()) {
                val j = s.data
                LazyColumn(contentPadding = PaddingValues(16.dp, 4.dp, 16.dp, 32.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    item { JobHeader(j, account) }
                    item {
                        StatusFlow(j, enabled = !busy) { code ->
                            if (code == j.status) return@StatusFlow
                            if (code !in j.can.status) {
                                scope.launch { snack.showSnackbar("این تغییر وضعیت فقط با مدیر تعمیرگاه است.") }
                            } else act("وضعیت: ${catalog?.statuses?.firstOrNull { it.code == code }?.label ?: ""}") {
                                c.api.setStatus(id, code)
                            }
                        }
                    }
                    if ((j.status == "ready" || j.status == "approval") && j.can.prices) {
                        item {
                            SmsCard(j) { kind ->
                                scope.launch {
                                    runCatching { c.api.jobSms(id, kind) }
                                        .onSuccess { r ->
                                            if (r.sent) snack.showSnackbar("پیامک برای مشتری رفت.")
                                            else if (r.error.isNotBlank()) snack.showSnackbar("پیامک نرفت: ${r.error}")
                                            else Intents.sms(context, r.phone, r.text)
                                        }
                                        .onFailure { snack.showSnackbar(it.asApi().message) }
                                }
                            }
                        }
                    }
                    if (j.complaint.isNotBlank() || j.notes.isNotBlank() || j.customerNote.isNotBlank() || j.can.edit) {
                        item {
                            SectionTitle("جزئیات کار", action = if (j.can.edit) "ویرایش" else null, onAction = { sheet = "edit" })
                            CardBox(onClick = if (j.can.edit) ({ sheet = "edit" }) else null) {
                                if (j.complaint.isBlank() && j.notes.isBlank() && j.technician.isBlank() && j.promised == null) {
                                    Text("مشکل، یادداشت، تعمیرکار و موعد تحویل را این‌جا بنویسید.",
                                        style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.muted)
                                }
                                if (j.complaint.isNotBlank()) Labeled("مشکل از زبان مشتری", j.complaint)
                                if (j.notes.isNotBlank()) Labeled("یادداشت تعمیرکار", j.notes)
                                if (j.customerNote.isNotBlank()) Labeled("یادداشت برای مشتری", j.customerNote)
                                if (j.technician.isNotBlank()) Labeled("تعمیرکار", j.technician)
                                if (j.promised != null) Labeled("موعد تحویل", Jalali.pretty(j.promised.fa) + if (j.late) " (دیر شده)" else "")
                            }
                        }
                    }
                    item {
                        SectionTitle("اجرت و قطعه", action = if (j.can.edit) "+ افزودن" else null, onAction = { sheet = "line" })
                        LinesCard(j, onDelete = { lineId, text ->
                            confirmDelete = { act("«$text» حذف شد.") { c.api.deleteLine(id, lineId) } }
                        })
                        if (j.can.edit) QuickAddRow(j.repeat, catalog?.packages.orEmpty(),
                            onRepeat = { if (!busy) act("کارهای دفعه قبل اضافه شد.") { c.api.repeatLast(id) } },
                            onPack = { p ->
                                val add = { act("پکیج «${p.name}» اضافه شد.") { c.api.addPackage(id, p.id) } }
                                // خدمت‌های این پکیج از قبل روی کار است: اشتباهی دو بار اضافه نشود
                                if (!busy) {
                                    if (p.serviceIds.isNotEmpty() && j.lines.mapNotNull { it.serviceId }.containsAll(p.serviceIds)) againPack = p.name to add
                                    else add()
                                }
                            })
                    }
                    if (j.can.prices) item {
                        SectionTitle("پرداخت‌ها", action = if (j.can.pay) "+ دریافت" else null, onAction = { sheet = "pay" })
                        PaymentsCard(j, onDelete = { pid ->
                            confirmDelete = { act("پرداخت حذف شد.") { c.api.deletePayment(id, pid) } }
                        })
                    }
                    item {
                        SectionTitle("یادداشت صوتی")
                        VoiceCard(c, j.voices, busy,
                            onDelete = { v -> confirmDelete = { act("صدا حذف شد.") { c.api.deleteVoice(v.id) } } },
                            onRecorded = { file, seconds -> act("یادداشت صوتی ذخیره شد.") { c.api.uploadVoice(id, file, seconds) } },
                            onProblem = { text -> scope.launch { snack.showSnackbar(text) } })
                    }
                    item {
                        SectionTitle("عکس‌ها", action = "+ عکس", onAction = { sheet = "photo" })
                        PhotosRow(j, account)
                    }
                    if (j.checklist.isNotEmpty() || j.itemsReceived.isNotEmpty()) item { ChecklistCard(j) }
                    if (j.timeline.isNotEmpty()) item { TimelineCard(j) }
                }
            }
        }
    }

    val current = job
    if (current != null) when (sheet) {
        "edit" -> EditJobSheet(current, catalog, onDismiss = { sheet = null }) { fields ->
            sheet = null
            act("کارت کار ذخیره شد.") { c.api.editJob(id, fields) }
        }
        "invoice" -> InvoiceSheet(current, account, c, onDismiss = { sheet = null })
        "line" -> AddLineSheet(c, catalog, current.can.prices, onDismiss = { sheet = null }) { fields ->
            sheet = null
            act("ردیف اضافه شد.") { c.api.addLine(id, fields) }
        }
        "pay" -> PaymentSheet(current, catalog, onDismiss = { sheet = null }) { amount, method ->
            sheet = null
            act("پرداخت ثبت شد.") { c.api.addPayment(id, amount, method) }
        }
        "photo" -> PhotoSheet(photoStage, { photoStage = it }, onDismiss = { sheet = null },
            onCamera = {
                sheet = null
                val uri = Images.newCaptureUri(context); captureUri = uri; camera.launch(uri)
            },
            onGallery = {
                sheet = null
                gallery.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
            })
    }

    cancelAsk?.let { err ->
        CancelDialog(err, onDismiss = { cancelAsk = null }) { parts, paid ->
            cancelAsk = null
            act("کار لغو شد.") { c.api.setStatus(id, "cancelled", parts, paid) }
        }
    }
    againPack?.let { (name, add) ->
        AlertDialog(
            onDismissRequest = { againPack = null },
            title = { Text("دوباره اضافه شود؟") },
            text = { Text("کارهای پکیج «$name» از قبل روی این کارت هست.") },
            confirmButton = { TextButton(onClick = { againPack = null; add() }) { Text("اضافه کن") } },
            dismissButton = { TextButton(onClick = { againPack = null }) { Text("نه") } },
        )
    }
    confirmDelete?.let { run ->
        AlertDialog(
            onDismissRequest = { confirmDelete = null },
            title = { Text("حذف شود؟") },
            text = { Text("این کار در «چه کسی چه کرد» ثبت می‌شود.") },
            confirmButton = { TextButton(onClick = { confirmDelete = null; run() }) { Text("حذف", color = MaterialTheme.colorScheme.error) } },
            dismissButton = { TextButton(onClick = { confirmDelete = null }) { Text("نه") } },
        )
    }
}

@Composable
private fun Labeled(label: String, value: String) {
    Column(Modifier.padding(vertical = 4.dp)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = LocalExtra.current.muted)
        Text(value, style = MaterialTheme.typography.bodyLarge)
    }
}

@Composable
private fun JobHeader(j: Job, account: Account) {
    val context = LocalContext.current
    CardBox {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Avatar(j.customer.display, size = 52.dp, key = j.customer.phone)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(j.customer.display, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (j.customer.phone.isNotBlank()) {
                    Text(Fa.digits(j.customer.phone), style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.muted)
                }
            }
            StatusPill(j.status, j.statusLabel)
        }
        Spacer(Modifier.height(12.dp))
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(LocalExtra.current.soft).padding(12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(j.bike.title.ifBlank { "موتور" }, style = MaterialTheme.typography.titleSmall)
                if (j.bike.plate.isNotBlank()) Text("پلاک ${j.bike.plate}", style = MaterialTheme.typography.bodySmall,
                    color = LocalExtra.current.muted)
            }
            j.km?.let { Pill("${Fa.money(it)} کیلومتر", Brand.Blue, icon = Icons.Rounded.Speed) }
            if (j.urgent) {
                Spacer(Modifier.width(6.dp))
                Pill("فوری", Brand.Rose, icon = Icons.Rounded.LocalFireDepartment)
            }
        }
        if (j.customer.phone.isNotBlank()) Spacer(Modifier.height(12.dp))
        if (j.customer.phone.isNotBlank()) Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            ContactButton("تماس", Icons.Rounded.Call, Brand.Green, Modifier.weight(1f)) { Intents.call(context, j.customer.phone) }
            ContactButton("پیامک", Icons.Rounded.Sms, Brand.Blue, Modifier.weight(1f)) {
                Intents.sms(context, j.customer.phone, "سلام ${j.customer.formal}\n${account.shopName}")
            }
            ContactButton("واتساپ", Icons.AutoMirrored.Rounded.Send, Color(0xFF16A34A), Modifier.weight(1f)) {
                Intents.whatsapp(context, j.customer.phone, "سلام ${j.customer.formal}\n" + if (j.publicLink.isBlank()) account.shopName else "وضعیت تعمیر موتور شما:\n${j.publicLink}\n${account.shopName}")
            }
        }
    }
}

@Composable
private fun ContactButton(label: String, icon: ImageVector, color: Color, modifier: Modifier, onClick: () -> Unit) {
    Column(modifier.clip(RoundedCornerShape(14.dp)).background(color.copy(alpha = 0.1f)).clickable(onClick = onClick)
        .padding(vertical = 10.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Icon(icon, null, tint = color)
        Text(label, style = MaterialTheme.typography.labelMedium, color = color)
    }
}

@Composable
private fun StatusFlow(j: Job, enabled: Boolean, onPick: (String) -> Unit) {
    // برچسب کوتاه تا هر شش مرحله بدون اسکرول در عرض گوشی جا شود
    val labels = mapOf("received" to "پذیرش", "approval" to "تأیید", "progress" to "تعمیر",
        "parts" to "قطعه", "ready" to "آماده", "delivered" to "تحویل")
    val reached = FLOW.indexOf(j.status)
    val line = LocalExtra.current.line
    CardBox(padding = PaddingValues(start = 8.dp, end = 8.dp, top = 14.dp, bottom = 8.dp)) {
        Text("وضعیت کار", style = MaterialTheme.typography.titleSmall, modifier = Modifier.padding(horizontal = 8.dp))
        Spacer(Modifier.height(14.dp))
        Box {
            // خط پشت دایره‌ها
            Box(Modifier.fillMaxWidth().padding(horizontal = 28.dp).padding(top = 17.dp).height(2.dp).background(line))
            Row(Modifier.fillMaxWidth()) {
                FLOW.forEachIndexed { i, code ->
                    val active = code == j.status
                    val done = reached >= 0 && i < reached
                    val color = statusColor(code)
                    Column(
                        Modifier.weight(1f).clip(RoundedCornerShape(12.dp))
                            .clickable(enabled = enabled && j.status != "cancelled" && !active) { onPick(code) }
                            .padding(vertical = 2.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Box(
                            Modifier.size(36.dp).clip(CircleShape)
                                .background(LocalExtra.current.card)
                                .background(if (active) color else if (done) color.copy(alpha = 0.16f) else LocalExtra.current.soft)
                                .border(2.dp, if (active) color.copy(alpha = 0.35f) else Color.Transparent, CircleShape),
                            contentAlignment = Alignment.Center,
                        ) {
                            if (done) Icon(Icons.Rounded.Check, null, tint = color, modifier = Modifier.size(18.dp))
                            else Text(Fa.digits(i + 1), color = if (active) Color.White else LocalExtra.current.muted,
                                fontWeight = FontWeight.Bold, style = MaterialTheme.typography.labelLarge)
                        }
                        Spacer(Modifier.height(4.dp))
                        Text(labels[code] ?: code, style = MaterialTheme.typography.labelMedium, maxLines = 1,
                            color = if (active) color else LocalExtra.current.muted,
                            fontWeight = if (active) FontWeight.Black else FontWeight.Medium)
                    }
                }
            }
        }
        if (j.status == "cancelled") {
            Text("این کار لغو شده است.", color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(8.dp, 10.dp, 8.dp, 4.dp))
        } else {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("برای تغییر، روی مرحله بزنید", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted,
                    modifier = Modifier.weight(1f).padding(start = 8.dp))
                if ("cancelled" in j.can.status) TextButton(onClick = { onPick("cancelled") }, enabled = enabled) {
                    Text("لغو کار", color = LocalExtra.current.muted)
                }
            }
        }
    }
}

@Composable
private fun SmsCard(j: Job, onSend: (String) -> Unit) {
    val ready = j.status == "ready"
    CardBox(color = if (ready) Brand.Green.copy(alpha = 0.08f) else Brand.Amber.copy(alpha = 0.08f), onClick = { onSend(if (ready) "ready" else "estimate") }) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.Sms, null, tint = if (ready) Brand.Green else Brand.Amber)
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(if (ready) "خبر «آماده تحویل» به مشتری" else "فرستادن برآورد هزینه به مشتری", style = MaterialTheme.typography.titleSmall)
                Text(if (ready) "با مبلغ و لینک فاکتور" else "مشتری با لینک هزینه را می‌بیند و تأیید می‌کند",
                    style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
            }
            Icon(Icons.AutoMirrored.Rounded.Send, null, tint = MaterialTheme.colorScheme.primary)
        }
    }
}

@Composable
private fun LinesCard(j: Job, onDelete: (Int, String) -> Unit) {
    CardBox(Modifier.animateContentSize()) {
        if (j.lines.isEmpty()) {
            Text("هنوز اجرت یا قطعه‌ای ثبت نشده.", color = LocalExtra.current.muted, style = MaterialTheme.typography.bodyMedium)
        }
        j.lines.forEachIndexed { i, l ->
            if (i > 0) HorizontalDivider(Modifier.padding(vertical = 8.dp), color = LocalExtra.current.line)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Pill(l.kindLabel, if (l.kind == "part") Brand.Violet else if (l.kind == "labor") Brand.Blue else Brand.Slate)
                Spacer(Modifier.width(8.dp))
                Column(Modifier.weight(1f)) {
                    Text(l.description, style = MaterialTheme.typography.bodyMedium, maxLines = 2)
                    if (l.qty != 1.0) Text(Fa.digits(formatQty(l.qty)) + if (j.can.prices) " × ${Fa.money(l.unitPrice)}" else " عدد",
                        style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted)
                }
                if (j.can.prices) Text(Fa.money(l.amount), style = MaterialTheme.typography.titleSmall)
                if (j.can.edit) IconButton(onClick = { onDelete(l.id, l.description) }) {
                    Icon(Icons.Rounded.Delete, "حذف", tint = LocalExtra.current.muted, modifier = Modifier.size(20.dp))
                }
            }
        }
        if (!j.can.prices) return@CardBox
        Spacer(Modifier.height(12.dp))
        Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(LocalExtra.current.soft).padding(12.dp)) {
            TotalRow("اجرت", j.laborTotal)
            TotalRow("قطعه", j.partsTotal)
            if (j.discount > 0) TotalRow("تخفیف", -j.discount)
            HorizontalDivider(Modifier.padding(vertical = 6.dp), color = LocalExtra.current.line)
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("جمع کل", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
                MoneyText(j.grandTotal)
            }
        }
    }
}

private fun formatQty(q: Double) = if (q % 1.0 == 0.0) q.toLong().toString() else q.toString()

@Composable
private fun TotalRow(label: String, value: Long) {
    Row(Modifier.padding(vertical = 2.dp)) {
        Text(label, style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.muted, modifier = Modifier.weight(1f))
        Text(Fa.money(value), style = MaterialTheme.typography.bodyMedium)
    }
}

@Composable
private fun PaymentsCard(j: Job, onDelete: (Int) -> Unit) {
    CardBox {
        j.payments.forEach { p ->
            Row(Modifier.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Payments, null, tint = Brand.Green, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(8.dp))
                Column(Modifier.weight(1f)) {
                    Text(p.methodLabel, style = MaterialTheme.typography.bodyMedium)
                    Text(Jalali.pretty(p.date?.fa), style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted)
                }
                Text(Fa.money(p.amount), style = MaterialTheme.typography.titleSmall, color = Brand.Green)
                if (j.can.edit) IconButton(onClick = { onDelete(p.id) }) {
                    Icon(Icons.Rounded.Delete, "حذف", tint = LocalExtra.current.muted, modifier = Modifier.size(20.dp))
                }
            }
        }
        if (j.payments.isEmpty()) Text("هنوز پرداختی ثبت نشده.", color = LocalExtra.current.muted, style = MaterialTheme.typography.bodyMedium)
        Spacer(Modifier.height(10.dp))
        val settled = j.balance <= 0 && j.grandTotal > 0
        Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp))
            .background(if (settled) Brand.Green.copy(alpha = 0.1f) else Brand.Rose.copy(alpha = 0.08f)).padding(12.dp),
            verticalAlignment = Alignment.CenterVertically) {
            if (settled) Icon(Icons.Rounded.CheckCircle, null, tint = Brand.Green)
            Spacer(Modifier.width(6.dp))
            Text(if (settled) "تسویه شده" else "مانده", style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f))
            if (!settled) MoneyText(j.balance, color = Brand.Rose)
        }
    }
}

@Composable
private fun PhotosRow(j: Job, account: Account) {
    if (j.photos.isEmpty()) {
        CardBox { Text("عکسی نیست. از چهار طرف موتور عکس بگیرید؛ بهترین مدرک وضعیت بدنه است.",
            style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.muted) }
        return
    }
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        j.photos.forEach { p ->
            Box(Modifier.size(132.dp).clip(RoundedCornerShape(16.dp)).background(LocalExtra.current.soft)) {
                AsyncImage(model = "https://${account.host}${p.url}", contentDescription = p.stageLabel,
                    contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                Pill(p.stageLabel, Color.Black.copy(alpha = 0.55f), Modifier.align(Alignment.BottomStart).padding(6.dp), solid = true)
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ChecklistCard(j: Job) {
    CardBox {
        if (j.checklist.isNotEmpty()) {
            Text("وضعیت هنگام تحویل گرفتن", style = MaterialTheme.typography.titleSmall)
            Spacer(Modifier.height(8.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                j.checklist.forEach { Pill((if (it.ok) "✓ " else "✗ ") + it.label, if (it.ok) Brand.Green else Brand.Rose) }
            }
        }
        if (j.itemsReceived.isNotEmpty()) {
            Spacer(Modifier.height(12.dp))
            Text("وسایل تحویل‌گرفته", style = MaterialTheme.typography.titleSmall)
            Spacer(Modifier.height(8.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                j.itemsReceived.forEach { Pill(it, Brand.Slate) }
            }
        }
    }
}

@Composable
private fun TimelineCard(j: Job) {
    CardBox {
        Text("تاریخچه", style = MaterialTheme.typography.titleSmall)
        Spacer(Modifier.height(8.dp))
        j.timeline.forEach { t ->
            Row(Modifier.padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(10.dp).clip(CircleShape).background(statusColor(t.code ?: "")))
                Spacer(Modifier.width(10.dp))
                Text(t.label, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                Text(listOfNotNull(t.at?.let { Jalali.pretty(it.fa) }, t.at?.time?.let(Fa::digits)).joinToString(" · "),
                    style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted)
            }
        }
    }
}

// ---------- برگه‌های پایین ----------

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
private fun AddLineSheet(c: Container, catalog: Catalog?, prices: Boolean, onDismiss: () -> Unit,
                         onAdd: (kotlinx.serialization.json.JsonObject) -> Unit) {
    var kind by remember { mutableStateOf("labor") }
    var serviceId by remember { mutableStateOf<Int?>(null) }
    var part by remember { mutableStateOf<Part?>(null) }
    var description by remember { mutableStateOf("") }
    var qty by remember { mutableStateOf("1") }
    var price by remember { mutableStateOf("") }
    var partQuery by remember { mutableStateOf("") }
    var parts by remember { mutableStateOf<List<Part>>(emptyList()) }
    var scanning by remember { mutableStateOf(false) }

    fun pick(p: Part) { part = p; description = p.name; price = p.price?.let { Fa.money(it) }.orEmpty() }

    if (scanning) ScanDialog("بارکد قطعه", onDismiss = { scanning = false }) { code ->
        // UPC دوازده‌رقمی را دوربین گاهی با صفر اول (EAN-13) می‌خواند
        val tries = listOf(code) + if (code.length == 13 && code.startsWith("0")) listOf(code.drop(1)) else emptyList()
        val hit = tries.firstNotNullOfOrNull { q -> c.api.parts(q).firstOrNull { CodeReader.same(it.code, code) } }
        if (hit == null) "قطعه‌ای با این بارکد ثبت نشده ($code)" else { pick(hit); partQuery = hit.name; null }
    }

    LaunchedEffect(kind, partQuery) {
        if (kind == "part") {
            kotlinx.coroutines.delay(250)
            parts = runCatching { c.api.parts(Fa.en(partQuery)) }.getOrDefault(emptyList())
        }
    }

    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)) {
        Column(Modifier.padding(horizontal = 20.dp).navigationBarsPadding().imePadding()) {
            Text("افزودن به کارت کار", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(12.dp))
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                listOf("labor" to "اجرت", "part" to "قطعه", "other" to "سایر").forEachIndexed { i, (code, label) ->
                    SegmentedButton(selected = kind == code, onClick = { kind = code; serviceId = null; part = null },
                        shape = SegmentedButtonDefaults.itemShape(i, 3)) { Text(label) }
                }
            }
            Spacer(Modifier.height(12.dp))
            when (kind) {
                "labor" -> FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    catalog?.services?.forEach { s ->
                        FilterChip(selected = serviceId == s.id, onClick = {
                            serviceId = s.id; description = s.name; price = if (s.price > 0) Fa.money(s.price) else ""
                        }, label = { Text(s.name + if (prices && s.price > 0) " · ${Fa.shortMoney(s.price)}" else "") })
                    }
                }
                "part" -> {
                    OutlinedTextField(partQuery, { partQuery = it }, Modifier.fillMaxWidth(), singleLine = true,
                        label = { Text("جستجوی قطعه (نام یا کد)") }, shape = RoundedCornerShape(14.dp),
                        trailingIcon = { IconButton(onClick = { scanning = true }) {
                            Icon(Icons.Rounded.QrCodeScanner, "اسکن بارکد", tint = MaterialTheme.colorScheme.primary) } })
                    Spacer(Modifier.height(8.dp))
                    Column(Modifier.heightIn(max = 220.dp).verticalScroll(rememberScrollState())) {
                        parts.forEach { p ->
                            Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                                .background(if (part?.id == p.id) MaterialTheme.colorScheme.primaryContainer else Color.Transparent)
                                .clickable { pick(p) }.padding(10.dp),
                                verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text(p.name, style = MaterialTheme.typography.bodyMedium)
                                    Text("موجودی ${Fa.digits(formatQty(p.stock))}", style = MaterialTheme.typography.labelSmall,
                                        color = if (p.stock <= 0) Brand.Rose else LocalExtra.current.muted)
                                }
                                if (prices) p.price?.let { Text(Fa.money(it), style = MaterialTheme.typography.titleSmall) }
                            }
                        }
                        if (parts.isEmpty()) Text("قطعه‌ای پیدا نشد.", color = LocalExtra.current.muted, modifier = Modifier.padding(8.dp))
                    }
                }
            }
            Spacer(Modifier.height(10.dp))
            OutlinedTextField(description, { description = it }, Modifier.fillMaxWidth(), singleLine = true,
                label = { Text("شرح") }, shape = RoundedCornerShape(14.dp))
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(qty, { qty = it }, Modifier.weight(1f), singleLine = true, label = { Text("تعداد") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal), shape = RoundedCornerShape(14.dp))
                // بدون «مبلغ‌ها»: قیمت همان تعرفه یا قیمت انبار است (سرور خودش می‌گذارد)
                if (prices) OutlinedTextField(price, { price = it }, Modifier.weight(2f), singleLine = true, label = { Text("قیمت واحد (تومان)") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), shape = RoundedCornerShape(14.dp))
            }
            Spacer(Modifier.height(14.dp))
            PrimaryButton("افزودن", icon = Icons.Rounded.Add, modifier = Modifier.fillMaxWidth(),
                enabled = description.isNotBlank() || serviceId != null || part != null,
                onClick = {
                    onAdd(buildJsonObject {
                        put("kind", kind)
                        serviceId?.let { put("service_type", it) }
                        part?.let { put("part", it.id) }
                        put("description", description.trim())
                        put("qty", Fa.en(qty))
                        if (prices) put("unit_price", Fa.en(price))
                    })
                })
            Spacer(Modifier.height(20.dp))
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PaymentSheet(j: Job, catalog: Catalog?, onDismiss: () -> Unit, onPay: (Long, String) -> Unit) {
    var amount by remember { mutableStateOf(if (j.balance > 0) Fa.money(j.balance) else "") }
    var method by remember { mutableStateOf("cash") }
    val methods = catalog?.payMethods?.takeIf { it.isNotEmpty() }?.map { it.code to it.label }
        ?: listOf("cash" to "نقد", "pos" to "کارت‌خوان", "transfer" to "کارت‌به‌کارت")
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(Modifier.padding(horizontal = 20.dp).navigationBarsPadding().imePadding()) {
            Text("دریافت پول", style = MaterialTheme.typography.titleLarge)
            if (j.balance > 0) Text("مانده این کار: ${Fa.money(j.balance)} تومان", color = LocalExtra.current.muted)
            Spacer(Modifier.height(14.dp))
            OutlinedTextField(amount, { amount = it }, Modifier.fillMaxWidth(), singleLine = true,
                label = { Text("مبلغ (تومان)") }, textStyle = MaterialTheme.typography.headlineSmall,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), shape = RoundedCornerShape(14.dp))
            Spacer(Modifier.height(12.dp))
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                methods.forEachIndexed { i, (code, label) ->
                    SegmentedButton(selected = method == code, onClick = { method = code },
                        shape = SegmentedButtonDefaults.itemShape(i, methods.size)) { Text(label, maxLines = 1) }
                }
            }
            Spacer(Modifier.height(16.dp))
            val value = Fa.parseLong(amount)
            PrimaryButton("ثبت دریافت" + (value?.let { " ${Fa.money(it)} تومان" } ?: ""), icon = Icons.Rounded.Payments,
                modifier = Modifier.fillMaxWidth(), enabled = (value ?: 0) > 0, onClick = { onPay(value ?: 0, method) })
            Spacer(Modifier.height(20.dp))
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun PhotoSheet(stage: String, onStage: (String) -> Unit, onDismiss: () -> Unit, onCamera: () -> Unit, onGallery: () -> Unit) {
    ModalBottomSheet(onDismissRequest = onDismiss) {
        Column(Modifier.padding(horizontal = 20.dp).navigationBarsPadding()) {
            Text("عکس کار", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(12.dp))
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                listOf("before" to "موقع پذیرش", "after" to "بعد از تعمیر").forEachIndexed { i, (code, label) ->
                    SegmentedButton(selected = stage == code, onClick = { onStage(code) }, shape = SegmentedButtonDefaults.itemShape(i, 2)) {
                        Text(label)
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                PrimaryButton("دوربین", icon = Icons.Rounded.AddAPhoto, onClick = onCamera, modifier = Modifier.weight(1f))
                PrimaryButton("از گالری", icon = Icons.Rounded.PhotoLibrary, onClick = onGallery, modifier = Modifier.weight(1f))
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun CancelDialog(err: ApiException, onDismiss: () -> Unit, onConfirm: (Map<Int, String>, Long) -> Unit) {
    val body = err.body
    val parts = remember(err) {
        runCatching { json.decodeFromJsonElement(ListSerializer(CancelPart.serializer()), body!!["parts"]!!) }.getOrDefault(emptyList())
    }
    val paid = remember(err) { runCatching { body!!["paid"].toString().toLong() }.getOrDefault(0L) }
    val choice = remember(err) { mutableStateMapOf<Int, String>().apply { parts.forEach { put(it.id, "return") } } }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("لغو کار") },
        text = {
            Column {
                if (paid > 0) Text("برای این کار ${Fa.money(paid)} تومان پرداخت ثبت شده؛ با لغو، طلب کار صفر می‌شود و پرداخت‌ها می‌مانند.",
                    style = MaterialTheme.typography.bodyMedium)
                parts.forEach { p ->
                    Spacer(Modifier.height(10.dp))
                    Text(p.description, style = MaterialTheme.typography.titleSmall)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        RadioButton(choice[p.id] == "return", { choice[p.id] = "return" }); Text("برگشت به انبار")
                        Spacer(Modifier.width(8.dp))
                        RadioButton(choice[p.id] == "used", { choice[p.id] = "used" }); Text("مصرف شد")
                    }
                }
            }
        },
        confirmButton = { TextButton(onClick = { onConfirm(choice.toMap(), paid) }) { Text("لغو کار", color = MaterialTheme.colorScheme.error) } },
        dismissButton = { TextButton(onClick = onDismiss) { Icon(Icons.Rounded.Close, null); Text("نه") } },
    )
}
