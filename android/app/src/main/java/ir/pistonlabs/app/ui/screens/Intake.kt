package ir.pistonlabs.app.ui.screens

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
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
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.AddAPhoto
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.PersonAdd
import androidx.compose.material.icons.rounded.PhotoLibrary
import androidx.compose.material.icons.rounded.TwoWheeler
import androidx.compose.material.icons.rounded.Layers
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Repeat
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material3.AssistChip
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.ApiException
import ir.pistonlabs.app.data.BrandCat
import ir.pistonlabs.app.data.Catalog
import ir.pistonlabs.app.data.JobResult
import ir.pistonlabs.app.data.Lookup
import ir.pistonlabs.app.data.PlateHit
import ir.pistonlabs.app.data.QueuedIntake
import ir.pistonlabs.app.data.Offline
import ir.pistonlabs.app.work.Outbox
import ir.pistonlabs.app.ui.components.Avatar
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.ErrorState
import ir.pistonlabs.app.ui.components.FullLoading
import ir.pistonlabs.app.ui.components.Pill
import ir.pistonlabs.app.ui.components.PistonTopBar
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Images
import ir.pistonlabs.app.util.Jalali
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** پیشنهادهای موعد تحویل: برچسب → چند روز بعد */
private val PROMISES = listOf("امروز" to 0, "فردا" to 1, "پس‌فردا" to 2, "۳ روز" to 3, "یک هفته" to 7)

/**
 * پذیرش موتور (کارت کار) یا ثبت سریع (کار همان لحظه تمام شد).
 * بعد از ثبت، عکس‌های گرفته‌شده آپلود و صفحه کار باز می‌شود.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun IntakeScreen(c: Container, startQuick: Boolean, startPhone: String, onBack: () -> Unit, onDone: (Int, String?) -> Unit,
                 onQueued: (String) -> Unit = {}, startBike: Int? = null, prices: Boolean = true) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val haptic = LocalHapticFeedback.current
    val snack = remember { SnackbarHostState() }

    var catalog by remember { mutableStateOf<Catalog?>(null) }
    var catalogError by remember { mutableStateOf<ApiException?>(null) }
    var quick by rememberSaveable { mutableStateOf(startQuick) }

    // مشتری
    var phone by rememberSaveable { mutableStateOf(startPhone) }
    var lookup by remember { mutableStateOf<Lookup?>(null) }
    var looking by remember { mutableStateOf(false) }
    var title by rememberSaveable { mutableStateOf("آقا") }   // آقا / خانم برای پیامک رسمی
    var firstName by rememberSaveable { mutableStateOf("") }
    var lastName by rememberSaveable { mutableStateOf("") }
    var smsConsent by rememberSaveable { mutableStateOf(true) }
    var wantedBike by rememberSaveable { mutableStateOf(startBike) }   // موتوری که با پلاک یا اسکن پیدا شد
    var plateOpen by rememberSaveable { mutableStateOf(false) }
    var plateQuery by rememberSaveable { mutableStateOf("") }
    var plateHits by remember { mutableStateOf<List<PlateHit>?>(null) }
    var scanning by remember { mutableStateOf(false) }

    // موتور
    var bikeId by rememberSaveable { mutableStateOf<Int?>(null) }   // null = موتور جدید
    var brand by rememberSaveable { mutableStateOf("") }
    var model by rememberSaveable { mutableStateOf("") }
    var plate by rememberSaveable { mutableStateOf("") }
    var km by rememberSaveable { mutableStateOf("") }

    // کار
    var complaint by rememberSaveable { mutableStateOf("") }
    val services = remember { mutableStateListOf<Int>() }
    val packs = remember { mutableStateListOf<Int>() }
    var repeatLast by rememberSaveable { mutableStateOf(false) }
    var technician by rememberSaveable { mutableStateOf<Int?>(null) }
    var promise by rememberSaveable { mutableStateOf<Int?>(null) }
    var estimate by rememberSaveable { mutableStateOf("") }
    var urgent by rememberSaveable { mutableStateOf(false) }
    var deposit by rememberSaveable { mutableStateOf("") }
    var depositMethod by rememberSaveable { mutableStateOf("cash") }
    val failedChecks = remember { mutableStateListOf<String>() }
    val items = remember { mutableStateListOf<String>() }
    var customerNote by rememberSaveable { mutableStateOf("") }
    var more by rememberSaveable { mutableStateOf(false) }

    // ثبت سریع
    var total by rememberSaveable { mutableStateOf("") }
    var totalTouched by rememberSaveable { mutableStateOf(false) }
    var paid by rememberSaveable { mutableStateOf(true) }
    var payMethod by rememberSaveable { mutableStateOf("cash") }
    var notes by rememberSaveable { mutableStateOf("") }

    val photos = remember { mutableStateListOf<Uri>() }
    val submissionId = rememberSaveable { java.util.UUID.randomUUID().toString() }
    val showingCached by c.api.showingCached.collectAsState()
    var captureUri by remember { mutableStateOf<Uri?>(null) }
    var saving by remember { mutableStateOf(false) }
    var errors by remember { mutableStateOf<ApiException?>(null) }

    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) { ok ->
        if (ok) captureUri?.let { photos.add(it) }
    }
    val gallery = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(6)) { uris -> photos.addAll(uris) }

    LaunchedEffect(Unit) {
        runCatching { c.catalog() }.onSuccess { catalog = it }.onFailure { catalogError = it.asApi() }
    }

    // جستجوی مشتری با شماره: بعد از ۱۱ رقم
    val normalized = Fa.phone(phone)
    LaunchedEffect(normalized) {
        lookup = null
        if (normalized == null) return@LaunchedEffect
        looking = true
        delay(200)
        val found = runCatching { c.api.lookup(normalized) }.getOrNull()
        looking = false
        lookup = found
        if (found?.found == true) {
            found.customer?.let { cust ->
                if (firstName.isBlank()) firstName = cust.firstName
                if (lastName.isBlank()) lastName = cust.lastName
                if (cust.title.isNotBlank()) title = cust.title
            }
            bikeId = found.bikes.firstOrNull { it.id == wantedBike }?.id ?: found.bikes.firstOrNull()?.id
        } else bikeId = null
        wantedBike = null
    }
    val lastJob = lookup?.bikes?.firstOrNull { it.id == bikeId }?.last
    LaunchedEffect(bikeId) { repeatLast = false }

    // پیدا کردن با پلاک
    LaunchedEffect(plateQuery, plateOpen) {
        plateHits = null
        val q = Fa.en(plateQuery).filter { it.isLetterOrDigit() }
        if (!plateOpen || q.length < 3) return@LaunchedEffect
        delay(300)
        plateHits = runCatching { c.api.plate(q) }.getOrNull()
    }
    fun useBike(customerPhone: String, id: Int) {
        plateOpen = false; plateQuery = ""
        if (Fa.phone(phone) == Fa.phone(customerPhone)) bikeId = id else { wantedBike = id; firstName = ""; lastName = ""; phone = customerPhone }
    }
    if (scanning) ScanDialog("برچسب QR موتور", onDismiss = { scanning = false }) { code ->
        val r = c.api.scan(code)
        val owner = r.customer
        if (r.type == "bike" && owner != null) { useBike(owner.phone, r.id); null }
        else r.message.ifBlank { "این کد برچسب موتور نیست." }
    }

    // جمع خدمات انتخابی برای ثبت سریع
    val servicesTotal = catalog?.let { workTotal(it, services, packs) } ?: 0L
    LaunchedEffect(servicesTotal) { if (!totalTouched) total = if (servicesTotal > 0) Fa.money(servicesTotal) else "" }

    fun submit() {
        val cat = catalog ?: return
        errors = null
        saving = true
        val fields = buildJsonObject {
            put("submission_id", submissionId)
            put("date", Fa.en(Jalali.today().toString()))
            put("phone", Fa.en(phone))
            put("title", title)
            put("first_name", firstName.trim())
            put("last_name", lastName.trim())
            put("sms_consent", smsConsent)
            put("motorcycle", bikeId?.toString() ?: "new")
            if (bikeId == null) {
                put("bike_brand", brand.trim())
                put("bike_model", model.trim())
            }
            if (plate.isNotBlank()) put("plate", Fa.en(plate.trim()))
            if (km.isNotBlank()) put("km", Fa.en(km))
            put("services", JsonArray(services.map { JsonPrimitive(it) }))
            if (packs.isNotEmpty()) put("packages", JsonArray(packs.map { JsonPrimitive(it) }))
            if (repeatLast && lastJob != null) put("repeat_last", true)
            if (quick) {
                if (total.isNotBlank()) put("total_price", Fa.en(total))
                put("paid", paid)
                put("pay_method", payMethod)
                put("notes", notes.trim())
            } else {
                put("complaint", complaint.trim())
                technician?.let { put("technician", it) }
                promise?.let { put("promised_date", Fa.en(Jalali.daysFromToday(it).toString())) }
                if (estimate.isNotBlank()) put("estimate", Fa.en(estimate))
                put("urgent", urgent)
                put("checklist", JsonArray(cat.checks.filter { it !in failedChecks }.map { JsonPrimitive(it) }))
                put("items", JsonArray(items.map { JsonPrimitive(it) }))
                put("customer_note", customerNote.trim())
                if (deposit.isNotBlank()) {
                    put("deposit", Fa.en(deposit)); put("deposit_method", depositMethod)
                }
            }
        }
        scope.launch {
            val result: Result<JobResult> = runCatching { if (quick) c.api.quick(fields) else c.api.intake(fields) }
            result.onSuccess { r ->
                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                var failedPhotos = 0
                for (uri in photos) {
                    val bytes = withContext(Dispatchers.IO) { Images.compress(context, uri) }
                    val ok = bytes != null && runCatching { c.api.uploadPhoto(r.job.id, "before", bytes) }.isSuccess
                    if (!ok) failedPhotos++
                }
                val message = buildList {
                    add(if (quick) "کار #${Fa.digits(r.job.no)} ثبت و تحویل شد." else "پذیرش #${Fa.digits(r.job.no)} ثبت شد.")
                    r.sms?.let { add(if (it.ok) "پیامک «${it.label}» رفت." else "پیامک نرفت: ${it.error}") }
                    addAll(r.notes)
                    if (failedPhotos > 0) add("${Fa.digits(failedPhotos)} عکس آپلود نشد؛ از صفحه کار دوباره بفرستید.")
                }.joinToString("\n")
                saving = false
                onDone(r.job.id, message)
            }.onFailure { e ->
                val err = e.asApi()
                if (err.isOffline) {
                    val problem = when {
                        quick -> "ثبت سریع پول دارد و فقط با اینترنت ثبت می‌شود."
                        deposit.isNotBlank() -> "بیعانه فقط با اینترنت ثبت می‌شود؛ بیعانه را خالی کنید تا پذیرش در صف بماند."
                        !c.session.offlineAllowed() -> "بیش از ۴۸ ساعت است که اینترنت وصل نشده؛ برای ثبت، اینترنت لازم است."
                        else -> null
                    }
                    if (problem == null) {
                        val bytes = withContext(Dispatchers.IO) { photos.mapNotNull { Images.compress(context, it) } }
                        val offlineFields = kotlinx.serialization.json.JsonObject(
                            fields + ("offline_at" to JsonPrimitive(Offline.isoNow())))
                        val title = listOf(listOf(firstName, lastName).joinToString(" ").trim().ifBlank { Fa.digits(phone) },
                            lookup?.bikes?.firstOrNull { it.id == bikeId }?.title ?: listOf(brand, model).joinToString(" ").trim())
                            .filter { it.isNotBlank() }.joinToString(" · ")
                        runCatching {
                            c.offline.enqueue(QueuedIntake(submissionId, System.currentTimeMillis(), offlineFields, title = title), bytes)
                        }.onSuccess {
                            Outbox.schedule(context)
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            saving = false
                            onQueued("اینترنت نیست؛ پذیرش «$title» در صف ماند و با وصل شدن اینترنت خودش ثبت می‌شود.")
                            return@launch
                        }
                    }
                    saving = false
                    errors = err
                    snack.showSnackbar(problem ?: err.message)
                    return@launch
                }
                saving = false
                errors = err
                snack.showSnackbar(err.message)
            }
        }
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snack) },
        topBar = { PistonTopBar(if (quick) "ثبت سریع" else "پذیرش موتور", onBack = onBack,
            subtitle = Jalali.longLabel()) },
        bottomBar = {
            Surface(color = LocalExtra.current.card, shadowElevation = 8.dp) {
                Column(Modifier.navigationBarsPadding().imePadding().padding(16.dp, 10.dp)) {
                    val anyWork = services.isNotEmpty() || packs.isNotEmpty() || (repeatLast && lastJob != null)
                    val ready = normalized != null && (!quick || anyWork)
                    PrimaryButton(
                        when {
                            normalized == null -> "شماره موبایل مشتری را بنویسید"
                            quick && !anyWork -> "حداقل یک خدمت یا پکیج را انتخاب کنید"
                            quick -> "ثبت و تحویل" + (Fa.parseLong(total)?.takeIf { prices && !repeatLast }?.let { " · ${Fa.money(it)} تومان" } ?: "")
                            else -> "ثبت پذیرش" + if (photos.isNotEmpty()) " و ${Fa.digits(photos.size)} عکس" else ""
                        },
                        onClick = { submit() }, enabled = ready && catalog != null, loading = saving,
                        icon = Icons.Rounded.Check, modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
        },
    ) { inner ->
        val cat = catalog
        if (cat == null) {
            Box(Modifier.padding(inner)) {
                catalogError?.let { ErrorState(it, { catalogError = null; scope.launch {
                    runCatching { c.catalog() }.onSuccess { catalog = it }.onFailure { catalogError = it.asApi() } } })
                } ?: FullLoading()
            }
            return@Scaffold
        }
        Column(
            Modifier.padding(inner).fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (showingCached) {
                Row(Modifier.fillMaxWidth().padding(top = 4.dp).clip(RoundedCornerShape(14.dp))
                    .background(Brand.Amber.copy(alpha = 0.12f)).padding(12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Rounded.CloudOff, null, tint = Brand.Amber)
                    Spacer(Modifier.width(10.dp))
                    Text("اینترنت نیست: پذیرش در صف می‌ماند و بعداً خودش ثبت می‌شود. بیعانه و ثبت سریع فقط با اینترنت.",
                        style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.ink2)
                }
            }
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth().padding(top = 4.dp)) {
                SegmentedButton(!quick, { quick = false }, SegmentedButtonDefaults.itemShape(0, 2)) { Text("برای تعمیر می‌ماند") }
                SegmentedButton(quick, { quick = true }, SegmentedButtonDefaults.itemShape(1, 2)) { Text("همین الان تمام شد") }
            }

            // ---------- مشتری ----------
            Step(1, "مشتری") {
                Field(phone, { phone = it }, "موبایل مشتری", KeyboardType.Phone, error = errors?.field("phone"), ltr = true,
                    trailing = {
                        when {
                            looking -> Text("…", color = LocalExtra.current.muted)
                            normalized != null -> Icon(Icons.Rounded.CheckCircle, null, tint = Brand.Green)
                        }
                    })
                Row(Modifier.padding(top = 4.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    AssistChip({ plateOpen = !plateOpen }, label = { Text("با پلاک پیدا کن") }, leadingIcon = { Icon(Icons.Rounded.Search, null, Modifier.size(18.dp)) })
                    AssistChip({ scanning = true }, label = { Text("اسکن برچسب") }, leadingIcon = { Icon(Icons.Rounded.QrCodeScanner, null, Modifier.size(18.dp)) })
                }
                AnimatedVisibility(plateOpen) {
                    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(LocalExtra.current.soft).padding(10.dp)) {
                        Field(plateQuery, { plateQuery = it }, "پلاک یا چند رقم آن", KeyboardType.Number)
                        plateHits?.let { hits ->
                            if (hits.isEmpty()) Text("موتوری با این پلاک نیست؛ موبایل مشتری را بنویسید.", style = MaterialTheme.typography.bodySmall,
                                color = LocalExtra.current.muted, modifier = Modifier.padding(6.dp))
                            hits.forEach { h ->
                                Column(Modifier.fillMaxWidth().padding(top = 6.dp).clip(RoundedCornerShape(12.dp)).background(LocalExtra.current.card)
                                    .clickable { useBike(h.customer.phone, h.bike.id) }.padding(10.dp)) {
                                    Text("${h.bike.title} · ${Fa.digits(h.bike.plate)}", style = MaterialTheme.typography.titleSmall)
                                    Text("${h.customer.display} · ${Fa.digits(h.customer.phone)}", style = MaterialTheme.typography.bodySmall,
                                        color = LocalExtra.current.muted)
                                }
                            }
                        }
                    }
                }
                val lk = lookup
                AnimatedVisibility(lk?.found == true) {
                    val cust = lk?.customer
                    if (cust != null) Row(Modifier.fillMaxWidth().padding(top = 10.dp).clip(RoundedCornerShape(14.dp))
                        .background(Brand.Green.copy(alpha = 0.08f)).padding(10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Avatar(cust.name.ifBlank { cust.phone }, 38.dp, key = cust.phone)
                        Spacer(Modifier.width(10.dp))
                        Column(Modifier.weight(1f)) {
                            Text(cust.name.ifBlank { "مشتری قبلی" }, style = MaterialTheme.typography.titleSmall)
                            Text("مشتری قدیمی · ${Fa.digits(lk.bikes.size)} موتور", style = MaterialTheme.typography.bodySmall,
                                color = LocalExtra.current.muted)
                        }
                    }
                }
                AnimatedVisibility(normalized != null && lk != null && !lk.found) {
                    Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.PersonAdd, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(18.dp))
                        Spacer(Modifier.width(6.dp))
                        Text("مشتری جدید", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                    }
                }
                Spacer(Modifier.height(8.dp))
                // «آقای علی جعفری» در پیامک‌ها؛ پیش‌فرض آقا، با یک لمس خانم
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                    listOf("آقا", "خانم").forEach { t ->
                        FilterChip(title == t, { title = t }, label = { Text(t, fontWeight = FontWeight.Bold) },
                            leadingIcon = if (title == t) ({ Icon(Icons.Rounded.CheckCircle, null, Modifier.size(18.dp)) }) else null)
                    }
                }
                Spacer(Modifier.height(4.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Field(firstName, { firstName = it }, "نام", modifier = Modifier.weight(1f))
                    Field(lastName, { lastName = it }, "نام خانوادگی", modifier = Modifier.weight(1f))
                }
                Row(Modifier.fillMaxWidth().padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text("پیامک وضعیت کار برای مشتری برود", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                    Switch(smsConsent, { smsConsent = it })
                }
            }

            // ---------- موتور ----------
            Step(2, "موتور") {
                val bikes = lookup?.bikes.orEmpty()
                if (bikes.isNotEmpty()) {
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        bikes.forEach { b -> BikeTile(b.title.ifBlank { "موتور" }, b.plate, bikeId == b.id) { bikeId = b.id } }
                        BikeTile("موتور دیگر", "", bikeId == null) { bikeId = null }
                    }
                    Spacer(Modifier.height(10.dp))
                }
                if (bikeId == null) BrandPicker(cat.bikes, brand, model, onBrand = { brand = it; model = "" }, onModel = { model = it })
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Field(plate, { plate = it }, "پلاک", modifier = Modifier.weight(1f),
                        placeholder = bikes.firstOrNull { it.id == bikeId }?.plate?.takeIf { it.isNotBlank() })
                    Field(km, { km = it }, "کیلومتر فعلی", KeyboardType.Number, modifier = Modifier.weight(1f),
                        error = errors?.field("km"),
                        placeholder = bikes.firstOrNull { it.id == bikeId }?.km?.let { "قبلی: ${Fa.money(it)}" })
                }
                if (lastJob != null) {
                    Spacer(Modifier.height(10.dp))
                    ReadyWorkTile(if (repeatLast) "✓ مثل دفعه قبل" else "مثل دفعه قبل", "${Jalali.pretty(lastJob.date?.fa)} · ${lastJob.text}", null,
                        Icons.Rounded.Repeat, Brand.Teal, Modifier.fillMaxWidth(), selected = repeatLast) { repeatLast = !repeatLast }
                }
            }

            // ---------- کار ----------
            if (!quick) {
                Step(3, "مشکل و کار درخواستی") {
                    Field(complaint, { complaint = it }, "مشکل از زبان مشتری", singleLine = false)
                    Spacer(Modifier.height(8.dp))
                    ChipFlow(cat.faults, selected = { f -> complaint.contains(f) }) { f ->
                        complaint = if (complaint.contains(f)) complaint.replace(f, "").replace("،  ", "، ").trim(' ', '،')
                        else listOf(complaint.trim(' ', '،'), f).filter { it.isNotBlank() }.joinToString("، ")
                    }
                    if (cat.packages.isNotEmpty()) {
                        Spacer(Modifier.height(12.dp))
                        Text("پکیج آماده", style = MaterialTheme.typography.labelLarge)
                        Spacer(Modifier.height(6.dp))
                        PackRow(cat, packs)
                    }
                    if (cat.services.isNotEmpty()) {
                        Spacer(Modifier.height(12.dp))
                        Text("کارهای درخواستی", style = MaterialTheme.typography.labelLarge)
                        Spacer(Modifier.height(6.dp))
                        ServiceChips(cat, services)
                    }
                }
                Step(4, "تحویل") {
                    Text("موعد تحویل", style = MaterialTheme.typography.labelLarge)
                    Spacer(Modifier.height(6.dp))
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        PROMISES.forEach { (label, days) ->
                            FilterChip(promise == days, { promise = if (promise == days) null else days },
                                label = { Text(if (days <= 2) label else "$label (${Jalali.weekday(days)})") })
                        }
                    }
                    if (cat.technicians.isNotEmpty()) {
                        Spacer(Modifier.height(10.dp))
                        Text("تعمیرکار", style = MaterialTheme.typography.labelLarge)
                        Spacer(Modifier.height(6.dp))
                        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            cat.technicians.forEach { t ->
                                FilterChip(technician == t.id, { technician = if (technician == t.id) null else t.id }, label = { Text(t.name) })
                            }
                        }
                    }
                    Row(Modifier.fillMaxWidth().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("فوری", style = MaterialTheme.typography.bodyMedium)
                            Text("بالای فهرست کارها می‌آید", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                        }
                        Switch(urgent, { urgent = it })
                    }
                }
                // جزئیات بیشتر (اختیاری)
                Row(Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).clickable { more = !more }.padding(vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Text(if (prices) "چک‌لیست بدنه، وسایل، برآورد و بیعانه" else "چک‌لیست بدنه و وسایل", style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.primary, modifier = Modifier.weight(1f))
                    if (failedChecks.isNotEmpty()) Pill("${Fa.digits(failedChecks.size)} ایراد", Brand.Rose)
                    Icon(if (more) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore, null, tint = MaterialTheme.colorScheme.primary)
                }
                AnimatedVisibility(more) {
                    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        if (cat.checks.isNotEmpty()) CardBox {
                            Text("چک‌لیست هنگام تحویل گرفتن", style = MaterialTheme.typography.titleSmall)
                            Text("همه سالم فرض شده؛ روی هر مورد که ایراد دارد بزنید.", style = MaterialTheme.typography.bodySmall,
                                color = LocalExtra.current.muted)
                            Spacer(Modifier.height(8.dp))
                            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                cat.checks.forEach { check ->
                                    val bad = check in failedChecks
                                    FilterChip(bad, { if (bad) failedChecks.remove(check) else failedChecks.add(check) },
                                        label = { Text(check) },
                                        leadingIcon = { Icon(if (bad) Icons.Rounded.Close else Icons.Rounded.Check, null, Modifier.size(16.dp)) },
                                        colors = FilterChipDefaults.filterChipColors(
                                            selectedContainerColor = Brand.Rose.copy(alpha = 0.14f),
                                            selectedLabelColor = Brand.Rose, selectedLeadingIconColor = Brand.Rose,
                                            iconColor = Brand.Green,
                                        ))
                                }
                            }
                        }
                        if (cat.items.isNotEmpty()) CardBox {
                            Text("وسایلی که تحویل گرفتید", style = MaterialTheme.typography.titleSmall)
                            Spacer(Modifier.height(8.dp))
                            ChipFlow(cat.items, selected = { it in items }) { if (it in items) items.remove(it) else items.add(it) }
                        }
                        CardBox {
                            if (prices) {
                                Field(estimate, { estimate = it }, "هزینه تقریبی (تومان)", KeyboardType.Number, money = true,
                                    error = errors?.field("estimate"))
                                Spacer(Modifier.height(8.dp))
                                Field(deposit, { deposit = it }, "بیعانه (تومان)", KeyboardType.Number, money = true,
                                    error = errors?.field("deposit"))
                                if (deposit.isNotBlank()) {
                                    Spacer(Modifier.height(8.dp))
                                    MethodRow(cat, depositMethod) { depositMethod = it }
                                }
                                Spacer(Modifier.height(8.dp))
                            }
                            Field(customerNote, { customerNote = it }, "توضیح برای مشتری (روی رسید)", singleLine = false)
                        }
                    }
                }
            } else {
                Step(3, "کار انجام‌شده") {
                    if (cat.packages.isNotEmpty()) {
                        PackRow(cat, packs)
                        Spacer(Modifier.height(10.dp))
                    }
                    ServiceChips(cat, services)
                    if (errors?.field("services") != null) Text(errors?.field("services")!!, color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall)
                    Spacer(Modifier.height(10.dp))
                    // بدون دسترسی «مبلغ‌ها»: قیمت از تعرفه است و دریافت پول با پذیرش یا مدیر
                    if (prices) {
                        Field(total, { total = it; totalTouched = true }, "مبلغ کل (تومان)", KeyboardType.Number, money = true,
                            placeholder = if (servicesTotal > 0) Fa.money(servicesTotal) else "از تعرفه حساب می‌شود")
                        Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                            Text("کامل پرداخت شد", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                            Switch(paid, { paid = it })
                        }
                        if (paid) MethodRow(cat, payMethod) { payMethod = it }
                    }
                    Spacer(Modifier.height(8.dp))
                    Field(notes, { notes = it }, "توضیحات", singleLine = false)
                }
            }

            // ---------- عکس ----------
            CardBox {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("عکس موتور", style = MaterialTheme.typography.titleSmall)
                        Text("از چهار طرف؛ بهترین مدرک وضعیت بدنه", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                    }
                    IconButton(onClick = {
                        val uri = Images.newCaptureUri(context); captureUri = uri; camera.launch(uri)
                    }) { Icon(Icons.Rounded.AddAPhoto, "دوربین", tint = MaterialTheme.colorScheme.primary) }
                    IconButton(onClick = { gallery.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }) {
                        Icon(Icons.Rounded.PhotoLibrary, "گالری", tint = MaterialTheme.colorScheme.primary)
                    }
                }
                if (photos.isNotEmpty()) {
                    Spacer(Modifier.height(10.dp))
                    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        photos.forEach { uri ->
                            Box(Modifier.size(84.dp).clip(RoundedCornerShape(14.dp))) {
                                AsyncImage(uri, null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                                Box(Modifier.align(Alignment.TopStart).padding(4.dp).size(24.dp).clip(CircleShape)
                                    .background(Color.Black.copy(alpha = 0.55f)).clickable { photos.remove(uri) },
                                    contentAlignment = Alignment.Center) {
                                    Icon(Icons.Rounded.Close, "حذف", tint = Color.White, modifier = Modifier.size(16.dp))
                                }
                            }
                        }
                    }
                }
            }
            errors?.takeIf { it.body?.get("fields") != null }?.let { err ->
                Text(err.message, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            }
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun Step(n: Int, title: String, content: @Composable () -> Unit) {
    CardBox(Modifier.animateContentSize()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(26.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primary), contentAlignment = Alignment.Center) {
                Text(Fa.digits(n), color = Color.White, fontWeight = FontWeight.Black, style = MaterialTheme.typography.labelMedium)
            }
            Spacer(Modifier.width(10.dp))
            Text(title, style = MaterialTheme.typography.titleMedium)
        }
        Spacer(Modifier.height(12.dp))
        content()
    }
}

@Composable
fun Field(
    value: String,
    onChange: (String) -> Unit,
    label: String,
    keyboard: KeyboardType = KeyboardType.Text,
    modifier: Modifier = Modifier.fillMaxWidth(),
    error: String? = null,
    singleLine: Boolean = true,
    money: Boolean = false,
    ltr: Boolean = false,
    placeholder: String? = null,
    trailing: (@Composable () -> Unit)? = null,
) {
    OutlinedTextField(
        value = value,
        onValueChange = { v ->
            // پول با جداکننده هزارگان (ارقام فارسی)
            onChange(if (money) Fa.parseLong(v)?.let(Fa::money) ?: "" else v)
        },
        modifier = modifier,
        label = { Text(label) },
        placeholder = placeholder?.let { { Text(it, color = LocalExtra.current.muted) } },
        isError = error != null,
        supportingText = error?.let { { Text(it) } },
        singleLine = singleLine,
        minLines = if (singleLine) 1 else 2,
        trailingIcon = trailing,
        shape = RoundedCornerShape(14.dp),
        textStyle = MaterialTheme.typography.bodyLarge.copy(
            textDirection = if (ltr) TextDirection.Ltr else TextDirection.Content),
        keyboardOptions = KeyboardOptions(keyboardType = keyboard),
    )
}

@Composable
private fun BikeTile(title: String, plate: String, selected: Boolean, onClick: () -> Unit) {
    val color = if (selected) MaterialTheme.colorScheme.primary else LocalExtra.current.line
    Column(
        Modifier.width(150.dp).clip(RoundedCornerShape(16.dp))
            .background(if (selected) MaterialTheme.colorScheme.primaryContainer else LocalExtra.current.soft)
            .border(1.5.dp, color, RoundedCornerShape(16.dp)).clickable(onClick = onClick).padding(12.dp),
    ) {
        Icon(Icons.Rounded.TwoWheeler, null, tint = if (selected) MaterialTheme.colorScheme.primary else LocalExtra.current.muted)
        Spacer(Modifier.height(4.dp))
        Text(title, style = MaterialTheme.typography.titleSmall, maxLines = 2, minLines = 2)
        Text(plate.ifBlank { " " }, style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted, maxLines = 1)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun BrandPicker(brands: List<BrandCat>, brand: String, model: String, onBrand: (String) -> Unit, onModel: (String) -> Unit) {
    val picked = brands.firstOrNull { it.name.equals(brand, ignoreCase = true) }
    Text("برند", style = MaterialTheme.typography.labelLarge)
    Spacer(Modifier.height(6.dp))
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        brands.take(14).forEach { b ->
            FilterChip(picked == b, { onBrand(if (picked == b) "" else b.name) }, label = { Text(b.fa.ifBlank { b.name }) })
        }
    }
    if (picked != null && picked.models.isNotEmpty()) {
        Spacer(Modifier.height(8.dp))
        Text("مدل", style = MaterialTheme.typography.labelLarge)
        Spacer(Modifier.height(6.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            picked.models.forEach { m -> FilterChip(model == m, { onModel(if (model == m) "" else m) }, label = { Text(m) }) }
        }
    }
    Spacer(Modifier.height(8.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Field(brand, onBrand, "برند (یا بنویسید)", modifier = Modifier.weight(1f))
        Field(model, onModel, "مدل", modifier = Modifier.weight(1f))
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ChipFlow(values: List<String>, selected: (String) -> Boolean, onToggle: (String) -> Unit) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        values.forEach { v -> FilterChip(selected(v), { onToggle(v) }, label = { Text(v) }) }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ServiceChips(cat: Catalog, services: MutableList<Int>) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
        cat.services.forEach { s ->
            val on = s.id in services
            FilterChip(on, { if (on) services.remove(s.id) else services.add(s.id) },
                label = { Text(s.name + if (s.price > 0) " · ${Fa.shortMoney(s.price)}" else "") },
                leadingIcon = if (on) {{ Icon(Icons.Rounded.Check, null, Modifier.size(16.dp)) }} else null)
        }
    }
}

/** جمع خدمات و پکیج‌های انتخابی؛ خدمتی که هم جدا و هم در پکیج انتخاب شده یک بار حساب می‌شود (سرور هم همین‌طور) */
fun workTotal(cat: Catalog, services: List<Int>, packs: List<Int>): Long {
    val price = cat.services.associate { it.id to it.price }
    val counted = services.toMutableSet()
    var sum = services.sumOf { price[it] ?: 0L }
    cat.packages.filter { it.id in packs }.forEach { p ->
        sum += p.price ?: 0L
        p.serviceIds.forEach { id -> if (!counted.add(id)) sum -= price[id] ?: 0L }
    }
    return sum
}

@Composable
private fun PackRow(cat: Catalog, packs: MutableList<Int>) {
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        cat.packages.forEach { p ->
            val on = p.id in packs
            ReadyWorkTile(if (on) "✓ ${p.name}" else p.name, p.text, p.price, Icons.Rounded.Layers, MaterialTheme.colorScheme.primary,
                selected = on) { if (on) packs.remove(p.id) else packs.add(p.id) }
        }
    }
}

@Composable
private fun MethodRow(cat: Catalog, value: String, onChange: (String) -> Unit) {
    val methods = cat.payMethods.ifEmpty { listOf(ir.pistonlabs.app.data.CodeLabel("cash", "نقد")) }
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        methods.forEachIndexed { i, m ->
            SegmentedButton(value == m.code, { onChange(m.code) }, SegmentedButtonDefaults.itemShape(i, methods.size)) {
                Text(m.label, maxLines = 1)
            }
        }
    }
}
