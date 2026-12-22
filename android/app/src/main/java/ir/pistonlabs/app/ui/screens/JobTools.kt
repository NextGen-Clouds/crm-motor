package ir.pistonlabs.app.ui.screens

import android.Manifest
import android.content.pm.PackageManager
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Layers
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.Repeat
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.LastJob
import ir.pistonlabs.app.data.Pack
import ir.pistonlabs.app.data.Voice
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Jalali
import ir.pistonlabs.app.util.VoicePlayer
import ir.pistonlabs.app.util.VoiceRecorder
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File

/** کاشی «مثل دفعه قبل» یا یک پکیج آماده؛ [selected] فقط در فرم پذیرش */
@Composable
fun ReadyWorkTile(title: String, text: String, price: Long?, icon: ImageVector, color: Color, modifier: Modifier = Modifier,
                  selected: Boolean = false, onClick: () -> Unit) {
    val shape = RoundedCornerShape(16.dp)
    Column(modifier.width(196.dp).clip(shape)
        .background(if (selected) color.copy(alpha = 0.12f) else LocalExtra.current.card)
        .border(if (selected) 2.dp else 1.dp, if (selected) color else LocalExtra.current.line, shape)
        .clickable(onClick = onClick).padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Icon(icon, null, tint = color, modifier = Modifier.size(20.dp))
            Spacer(Modifier.width(6.dp))
            Text(title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        Text(text, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted, maxLines = 2, minLines = 2,
            overflow = TextOverflow.Ellipsis, modifier = Modifier.padding(top = 4.dp))
        if (price != null && price > 0) Text("${Fa.money(price)} تومان", style = MaterialTheme.typography.labelLarge, color = color)
    }
}

/** زیر «اجرت و قطعه»: با یک ضربه، کارهای دفعه قبل یا یک پکیج با قیمت امروز */
@Composable
fun QuickAddRow(repeat: LastJob?, packs: List<Pack>, onRepeat: () -> Unit, onPack: (Pack) -> Unit) {
    if (repeat == null && packs.isEmpty()) return
    Column(Modifier.padding(top = 10.dp)) {
        Text("با یک ضربه اضافه کنید (قیمت امروز)", style = MaterialTheme.typography.labelMedium, color = LocalExtra.current.muted)
        Spacer(Modifier.height(6.dp))
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            repeat?.let { ReadyWorkTile("مثل دفعه قبل", "${Jalali.pretty(it.date?.fa)} · ${it.text}", null, Icons.Rounded.Repeat, Brand.Teal, onClick = onRepeat) }
            packs.forEach { p -> ReadyWorkTile(p.name, p.text, p.price, Icons.Rounded.Layers, MaterialTheme.colorScheme.primary) { onPack(p) } }
        }
    }
}

private fun clock(seconds: Int) = Fa.digits("${seconds / 60}:${(seconds % 60).toString().padStart(2, '0')}")

/** یادداشت‌های صوتی کار: پخش، حذف، و دکمه‌ای که نگه می‌دارید و حرف می‌زنید */
@Composable
fun VoiceCard(c: Container, voices: List<Voice>, busy: Boolean, onDelete: (Voice) -> Unit, onRecorded: (File, Int) -> Unit,
              onProblem: (String) -> Unit) {
    val context = LocalContext.current
    val haptic = LocalHapticFeedback.current
    val scope = rememberCoroutineScope()
    val recorder = remember { VoiceRecorder(context) }
    val player = remember { VoicePlayer() }
    var playing by remember { mutableStateOf<Int?>(null) }
    var progress by remember { mutableFloatStateOf(0f) }
    var recording by remember { mutableStateOf(false) }
    var holding by remember { mutableStateOf(false) }
    var elapsed by remember { mutableIntStateOf(0) }
    val done by rememberUpdatedState(onRecorded)
    val problem by rememberUpdatedState(onProblem)
    val blocked by rememberUpdatedState(busy)
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        problem(if (ok) "حالا دکمه را نگه دارید و حرف بزنید." else "بدون اجازه میکروفون صدا ضبط نمی‌شود.")
    }
    // رفتن از صفحه: ضبط و پخش قطع شود
    DisposableEffect(Unit) { onDispose { recorder.cancel(); player.stop() } }

    fun finish(send: Boolean) {
        recording = false; holding = false; elapsed = 0
        if (!send) { recorder.cancel(); return }
        val out = recorder.stop()
        if (out == null) problem("خیلی کوتاه بود؛ دکمه را نگه دارید و حرف بزنید.") else done(out.first, out.second)
    }

    fun begin(): Boolean {
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            ask.launch(Manifest.permission.RECORD_AUDIO)
            return false
        }
        player.stop(); playing = null
        if (!recorder.start()) { problem("میکروفون باز نشد؛ شاید برنامه دیگری از آن استفاده می‌کند."); return false }
        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
        recording = true
        return true
    }

    LaunchedEffect(recording) {
        while (recording) {
            elapsed = recorder.seconds
            if (elapsed >= VoiceRecorder.MAX_SECONDS) finish(true)
            delay(250)
        }
    }
    LaunchedEffect(playing) {
        val v = voices.firstOrNull { it.id == playing } ?: return@LaunchedEffect
        while (playing == v.id) { progress = (player.position / maxOf(1, v.seconds)).coerceIn(0f, 1f); delay(120) }
    }

    CardBox(Modifier.animateContentSize()) {
        voices.forEach { v ->
            Row(Modifier.fillMaxWidth().padding(bottom = 8.dp).clip(RoundedCornerShape(14.dp)).background(LocalExtra.current.soft).padding(6.dp),
                verticalAlignment = Alignment.CenterVertically) {
                val on = playing == v.id
                IconButton(onClick = {
                    if (on) { player.stop(); playing = null; return@IconButton }
                    scope.launch {
                        val file = File(context.cacheDir, "voice-${v.id}.audio")
                        runCatching { if (!file.exists()) c.api.downloadVoice(v.id, file) }
                            .onSuccess {
                                progress = 0f
                                if (player.play(file) { playing = null }) playing = v.id else { file.delete(); problem("این صدا روی گوشی پخش نشد.") }
                            }
                            .onFailure { problem(it.asApi().message) }
                    }
                }) { Icon(if (on) Icons.Rounded.Stop else Icons.Rounded.PlayArrow, if (on) "توقف" else "پخش", tint = MaterialTheme.colorScheme.primary) }
                Column(Modifier.weight(1f)) {
                    Text(listOf(v.by, Jalali.pretty(v.created?.fa), v.created?.time?.let(Fa::digits).orEmpty()).filter { it.isNotBlank() }.joinToString(" · "),
                        style = MaterialTheme.typography.labelMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    LinearProgressIndicator(progress = { if (on) progress else 0f }, Modifier.fillMaxWidth().padding(vertical = 5.dp).height(4.dp).clip(CircleShape))
                    Text(clock(v.seconds), style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted)
                }
                IconButton(onClick = { onDelete(v) }) {
                    Icon(Icons.Rounded.Delete, "حذف صدا", tint = LocalExtra.current.muted, modifier = Modifier.size(20.dp))
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            val scale by animateFloatAsState(if (recording) 1.12f else 1f, label = "mic")
            Box(Modifier.padding(4.dp).size(60.dp).scale(scale).clip(CircleShape)
                .background(if (recording) Brand.Rose else MaterialTheme.colorScheme.primary)
                .semantics {
                    contentDescription = if (recording) "پایان ضبط و ذخیره" else "ضبط یادداشت صوتی"
                    onClick { if (recording) finish(true) else if (!blocked) begin(); true }
                }
                .pointerInput(Unit) {
                    detectTapGestures(onPress = {
                        when {
                            recording -> { tryAwaitRelease(); if (recording) finish(true) }   // ضربه دوم = پایان
                            blocked -> Unit
                            begin() -> {
                                val at = SystemClock.elapsedRealtime()
                                holding = true
                                tryAwaitRelease()
                                holding = false
                                // نگه داشته بود و رها کرد = پایان؛ فقط ضربه زده بود = ادامه تا ضربه بعدی
                                if (recording && SystemClock.elapsedRealtime() - at > 450) finish(true)
                            }
                        }
                    })
                }, contentAlignment = Alignment.Center) {
                Icon(Icons.Rounded.Mic, null, tint = Color.White, modifier = Modifier.size(28.dp))
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(when {
                    !recording -> "نگه دارید و حرف بزنید"
                    holding -> "در حال ضبط ${clock(elapsed)} · رها کنید تا ذخیره شود"
                    else -> "در حال ضبط ${clock(elapsed)} · برای ذخیره دوباره بزنید"
                }, style = MaterialTheme.typography.titleSmall)
                Text("فقط همکاران می‌شنوند؛ در لینک مشتری نیست.", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
            }
            if (recording) TextButton(onClick = { finish(false) }) { Text("لغو") }
        }
    }
}
