package ir.pistonlabs.app.ui.components

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.SystemUpdate
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import ir.pistonlabs.app.BuildConfig
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Intents
import ir.pistonlabs.app.util.Updater
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

private fun megabytes(bytes: Long) = Fa.digits("%.1f".format(java.util.Locale.US, bytes / 1048576.0)).replace('.', '٫')

/** پیام «نسخه تازه آمد»: دانلود و نصب از همین‌جا */
@Composable
fun UpdateDialog(updater: Updater) {
    val release by updater.release.collectAsState()
    val open by updater.open.collectAsState()
    val step by updater.step.collectAsState()
    val r = release
    if (!open || r == null) return

    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var job by remember { mutableStateOf<Job?>(null) }
    var needsPermission by remember { mutableStateOf(false) }

    fun install() {
        val ready = updater.step.value as? Updater.Step.Ready ?: return
        needsPermission = !updater.mayInstall()
        if (!needsPermission) runCatching { context.startActivity(updater.installIntent(ready.file)) }
            .onFailure { Intents.open(context, BuildConfig.SITE_URL + "/app/") }
    }
    // از تنظیمات برگشت: اگر اجازه داد، نصب همان لحظه باز می‌شود
    val settings = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { if (updater.mayInstall()) install() }

    fun start() {
        if (job?.isActive == true) return
        job = scope.launch { updater.download(); install() }
    }

    val s = step
    AlertDialog(
        onDismissRequest = { if (s !is Updater.Step.Downloading) updater.later() },
        properties = DialogProperties(dismissOnClickOutside = false),
        icon = { Icon(Icons.Rounded.SystemUpdate, null, tint = Brand.Orange600) },
        title = { Text("نسخه تازه پیستون آمد") },
        text = {
            Column(Modifier.fillMaxWidth()) {
                Text("نسخه ${Fa.digits(r.versionName)}" + if (r.size > 0) " · ${megabytes(r.size)} مگابایت" else "", fontWeight = FontWeight.Bold)
                Text("نسخه این گوشی: ${Fa.digits(BuildConfig.VERSION_NAME)}", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                if (r.notes.isNotBlank()) {
                    Spacer(Modifier.height(8.dp))
                    Text(r.notes)
                }
                if (updater.forced) {
                    Spacer(Modifier.height(8.dp))
                    Text("نسخه این گوشی قدیمی است و دیگر درست کار نمی‌کند.", color = Brand.Rose)
                }
                when {
                    s is Updater.Step.Downloading -> {
                        Spacer(Modifier.height(16.dp))
                        if (s.total > 0) LinearProgressIndicator({ (s.done.toFloat() / s.total).coerceIn(0f, 1f) }, Modifier.fillMaxWidth())
                        else LinearProgressIndicator(Modifier.fillMaxWidth())
                        Spacer(Modifier.height(6.dp))
                        Text("در حال دانلود… " + megabytes(s.done) + if (s.total > 0) " از ${megabytes(s.total)} مگابایت" else " مگابایت",
                            style = MaterialTheme.typography.bodySmall)
                    }
                    s is Updater.Step.Failed -> {
                        Spacer(Modifier.height(10.dp))
                        Text(s.message, color = Brand.Rose)
                    }
                    s is Updater.Step.Ready && needsPermission -> {
                        Spacer(Modifier.height(10.dp))
                        Text("اندروید فقط بار اول اجازه می‌خواهد: در صفحه بعد «اجازه نصب از این منبع» را روشن کنید و برگردید.")
                    }
                    s is Updater.Step.Ready -> {
                        Spacer(Modifier.height(10.dp))
                        Text("دانلود شد. در پنجره اندروید «به‌روزرسانی» را بزنید؛ اطلاعات و ورودتان سر جایش می‌ماند.")
                    }
                }
            }
        },
        confirmButton = {
            when {
                s is Updater.Step.Downloading -> TextButton(onClick = { job?.cancel() }) { Text("توقف") }
                s is Updater.Step.Ready && needsPermission -> TextButton(onClick = {
                    runCatching { settings.launch(updater.permissionIntent()) }.onFailure { Intents.open(context, BuildConfig.SITE_URL + "/app/") }
                }) { Text("دادن اجازه", fontWeight = FontWeight.Black) }
                s is Updater.Step.Ready -> TextButton(onClick = { start() }) { Text("نصب", fontWeight = FontWeight.Black) }
                else -> TextButton(onClick = { start() }) {
                    Text(if (s is Updater.Step.Failed) "دوباره" else "به‌روزرسانی", fontWeight = FontWeight.Black)
                }
            }
        },
        dismissButton = {
            when {
                s is Updater.Step.Downloading -> Unit
                s is Updater.Step.Failed -> TextButton(onClick = { Intents.open(context, BuildConfig.SITE_URL + "/app/") }) { Text("دانلود از سایت") }
                !updater.forced -> TextButton(onClick = { updater.later() }) { Text("بعداً") }
            }
        },
    )
}
