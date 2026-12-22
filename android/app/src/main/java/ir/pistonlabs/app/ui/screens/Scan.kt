package ir.pistonlabs.app.ui.screens

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.FlashlightOff
import androidx.compose.material.icons.rounded.FlashlightOn
import androidx.compose.material.icons.rounded.History
import androidx.compose.material.icons.rounded.TwoWheeler
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.Scanned
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.SecondaryButton
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.CodeReader
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Jalali
import kotlinx.coroutines.launch
import java.util.concurrent.Executors

/**
 * دوربین زنده برای بارکد و QR. [onCode] با متن کد صدا زده می‌شود؛ تا [message] عوض نشود همان کد دوباره نمی‌آید.
 * اگر دوربین نبود یا اجازه داده نشد، کد دستی نوشته می‌شود.
 */
@Composable
fun ScannerView(title: String, message: String?, busy: Boolean, onClose: () -> Unit, onCode: (String) -> Unit) {
    val context = LocalContext.current
    var allowed by remember {
        mutableStateOf(ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED)
    }
    var denied by remember { mutableStateOf(false) }
    var broken by remember { mutableStateOf(false) }
    var camera by remember { mutableStateOf<Camera?>(null) }
    var torch by remember { mutableStateOf(false) }
    var manual by remember { mutableStateOf("") }
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok -> allowed = ok; denied = !ok }
    LaunchedEffect(Unit) { if (!allowed) ask.launch(Manifest.permission.CAMERA) }

    Box(Modifier.fillMaxSize().background(Color(0xFF05080F))) {
        if (allowed && !broken) {
            CameraPreview(paused = busy, onCamera = { camera = it }, onError = { broken = true }, onCode = onCode)
            Box(Modifier.align(Alignment.Center).size(260.dp).border(3.dp, Color.White.copy(alpha = 0.9f), RoundedCornerShape(26.dp)))
        } else {
            Column(Modifier.align(Alignment.Center).padding(32.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Text(when {
                    broken -> "دوربین باز نشد؛ کد را پایین بنویسید."
                    denied -> "برای اسکن، اجازه دوربین لازم است."
                    else -> "منتظر اجازه دوربین…"
                }, color = Color.White, textAlign = TextAlign.Center)
                if (denied) TextButton(onClick = {
                    context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)))
                }) { Text("باز کردن تنظیمات", color = Color(0xFFFDBA74)) }
            }
        }
        Row(Modifier.align(Alignment.TopCenter).fillMaxWidth().statusBarsPadding().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onClose) { Icon(Icons.Rounded.Close, "بستن", tint = Color.White) }
            Text(title, color = Color.White, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
            if (camera?.cameraInfo?.hasFlashUnit() == true) IconButton(onClick = {
                torch = !torch; runCatching { camera?.cameraControl?.enableTorch(torch) }
            }) { Icon(if (torch) Icons.Rounded.FlashlightOn else Icons.Rounded.FlashlightOff, "چراغ قوه", tint = Color.White) }
        }
        Column(Modifier.align(Alignment.BottomCenter).fillMaxWidth().imePadding().navigationBarsPadding().padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally) {
            Text(if (busy) "در حال پیدا کردن…" else message ?: "دوربین را روی کد بگیرید", color = Color.White, textAlign = TextAlign.Center,
                style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.clip(RoundedCornerShape(14.dp)).background(Color.Black.copy(alpha = 0.65f)).padding(14.dp, 8.dp))
            Spacer(Modifier.height(12.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(manual, { manual = it }, Modifier.weight(1f), singleLine = true, placeholder = { Text("یا کد را بنویسید") },
                    shape = RoundedCornerShape(14.dp), colors = OutlinedTextFieldDefaults.colors(
                        focusedTextColor = Color.White, unfocusedTextColor = Color.White,
                        focusedContainerColor = Color(0xCC0F172A), unfocusedContainerColor = Color(0xCC0F172A),
                        focusedPlaceholderColor = Color(0xFF94A3B8), unfocusedPlaceholderColor = Color(0xFF94A3B8)))
                Button(onClick = { onCode(Fa.en(manual).trim()) }, enabled = manual.isNotBlank() && !busy,
                    shape = RoundedCornerShape(14.dp), modifier = Modifier.height(56.dp)) { Text("تأیید") }
            }
        }
    }
}

@Composable
private fun CameraPreview(paused: Boolean, onCamera: (Camera) -> Unit, onError: () -> Unit, onCode: (String) -> Unit) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val haptic = LocalHapticFeedback.current
    val stopped by rememberUpdatedState(paused)
    val emit by rememberUpdatedState(onCode)
    val view = remember { PreviewView(context).apply { scaleType = PreviewView.ScaleType.FILL_CENTER } }
    DisposableEffect(owner) {
        val worker = Executors.newSingleThreadExecutor()
        val main = ContextCompat.getMainExecutor(context)
        val future = ProcessCameraProvider.getInstance(context)
        var provider: ProcessCameraProvider? = null
        var closed = false
        future.addListener({
            if (closed) return@addListener
            runCatching {
                val p = future.get().also { provider = it }
                val preview = Preview.Builder().build().also { it.surfaceProvider = view.surfaceProvider }
                val analysis = ImageAnalysis.Builder()
                    .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                    .setResolutionSelector(ResolutionSelector.Builder().setResolutionStrategy(
                        ResolutionStrategy(android.util.Size(1280, 720), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER)).build())
                    .build()
                val reader = CodeReader()
                var last = ""
                var lastAt = 0L
                analysis.setAnalyzer(worker) { image ->
                    image.use {
                        if (stopped) return@use
                        val plane = image.planes[0]
                        val luma = ByteArray(plane.buffer.remaining()).also { plane.buffer.get(it) }
                        // ردیف آخر ممکن است کوتاه‌تر از rowStride باشد
                        val need = (image.height - 1) * plane.rowStride + image.width
                        if (luma.size < need) return@use
                        val code = reader.read(luma, image.width, image.height, plane.rowStride, image.imageInfo.rotationDegrees) ?: return@use
                        val now = System.currentTimeMillis()
                        if (code == last && now - lastAt < 2500) return@use
                        last = code; lastAt = now
                        main.execute {
                            if (!closed && !stopped) {
                                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                emit(code)
                            }
                        }
                    }
                }
                p.unbindAll()
                onCamera(p.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis))
            }.onFailure { onError() }
        }, main)
        onDispose {
            closed = true
            runCatching { provider?.unbindAll() }
            worker.shutdown()
        }
    }
    AndroidView({ view }, Modifier.fillMaxSize())
}

/** اسکن داخل یک صفحه دیگر (پذیرش، افزودن قطعه): [onCode] متن خطا برمی‌گرداند، یا null یعنی پیدا شد و بسته شود */
@Composable
fun ScanDialog(title: String, onDismiss: () -> Unit, onCode: suspend (String) -> String?) {
    val scope = rememberCoroutineScope()
    var message by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        ScannerView(title, message, busy, onClose = onDismiss) { code ->
            if (busy) return@ScannerView
            busy = true
            scope.launch {
                val problem = runCatching { onCode(code) }.getOrElse { it.asApi().message }
                busy = false
                if (problem == null) onDismiss() else message = problem
            }
        }
    }
}

/** دکمه «اسکن»: برچسب موتور ← پرونده و پذیرش، رسید ← کارت کار، بارکد ← قطعه */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScanScreen(c: Container, nav: Nav, canIntake: Boolean, onBack: () -> Unit) {
    val scope = rememberCoroutineScope()
    var message by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var found by remember { mutableStateOf<Scanned?>(null) }
    ScannerView("برچسب موتور، رسید یا بارکد قطعه", message, busy || found != null, onClose = onBack) { code ->
        if (busy) return@ScannerView
        busy = true
        scope.launch {
            runCatching { c.api.scan(code) }
                .onSuccess { r ->
                    when (r.type) {
                        "job" -> { onBack(); nav.job(r.id) }
                        "part" -> { onBack(); nav.web(r.url, r.title) }
                        "bike" -> found = r
                        else -> message = r.message.ifBlank { "با این کد چیزی پیدا نشد." } + if (r.code.isNotBlank()) " (${r.code})" else ""
                    }
                }
                .onFailure { message = it.asApi().message }
            busy = false
        }
    }
    found?.let { r ->
        ModalBottomSheet(onDismissRequest = { found = null }) {
            ScannedBike(r, canIntake,
                onIntake = { quick -> onBack(); nav.intake(quick, r.customer?.phone.orEmpty(), r.bike?.id) },
                onJob = { onBack(); nav.job(it) },
                onHistory = { onBack(); nav.web(r.url, r.bike?.title.orEmpty().ifBlank { "موتور" }) })
        }
    }
}

@Composable
fun ScannedBike(r: Scanned, canIntake: Boolean, onIntake: (quick: Boolean) -> Unit, onJob: (Int) -> Unit, onHistory: () -> Unit) {
    Column(Modifier.padding(horizontal = 20.dp).navigationBarsPadding().padding(bottom = 16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(52.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primaryContainer), contentAlignment = Alignment.Center) {
                Icon(Icons.Rounded.TwoWheeler, null, tint = MaterialTheme.colorScheme.primary)
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(r.bike?.title.orEmpty().ifBlank { "موتور" }, style = MaterialTheme.typography.titleLarge)
                Text(listOfNotNull(r.customer?.name?.takeIf { it.isNotBlank() }, r.bike?.plate?.takeIf { it.isNotBlank() }?.let { "پلاک ${Fa.digits(it)}" })
                    .joinToString(" · "), style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.muted)
            }
        }
        r.last?.let {
            Spacer(Modifier.height(12.dp))
            Text("دفعه قبل (${Jalali.pretty(it.date?.fa)}): ${it.text}", style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.ink2,
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(LocalExtra.current.soft).padding(12.dp))
        }
        Spacer(Modifier.height(16.dp))
        r.openJob?.let { id ->
            PrimaryButton("کار بازش را ببین", { onJob(id) }, Modifier.fillMaxWidth())
            Spacer(Modifier.height(8.dp))
        }
        if (canIntake) {
            if (r.openJob == null) PrimaryButton("پذیرش این موتور", { onIntake(false) }, Modifier.fillMaxWidth(), icon = Icons.Rounded.Add)
            else SecondaryButton("پذیرش تازه", { onIntake(false) }, Modifier.fillMaxWidth(), icon = Icons.Rounded.Add)
            Spacer(Modifier.height(8.dp))
        }
        SecondaryButton("سابقه موتور", onHistory, Modifier.fillMaxWidth(), icon = Icons.Rounded.History)
    }
}
