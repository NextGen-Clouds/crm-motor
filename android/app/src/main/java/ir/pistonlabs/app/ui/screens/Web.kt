package ir.pistonlabs.app.ui.screens

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.net.Uri
import android.webkit.CookieManager
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.compose.ui.viewinterop.AndroidView
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.ApiException
import ir.pistonlabs.app.ui.components.ErrorState
import ir.pistonlabs.app.ui.components.FullLoading
import ir.pistonlabs.app.ui.components.PistonTopBar
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.util.Intents

/**
 * بخش‌هایی که اپ هنوز صفحه بومی ندارد (صندوق، گزارش، تنظیمات، …): همان نسخه وب با همین حساب.
 * ورود با لینک یک‌بارمصرف (auth/web) است؛ رمز هرگز در WebView نوشته نمی‌شود.
 * فقط آدرس همین تعمیرگاه داخل برنامه باز می‌شود؛ بقیه لینک‌ها (تلفن، واتساپ، درگاه پرداخت) بیرون.
 */
@SuppressLint("SetJavaScriptEnabled")
@Composable
fun WebScreen(c: Container, host: String, path: String, title: String, onBack: () -> Unit) {
    val context = LocalContext.current
    var url by remember { mutableStateOf<String?>(null) }
    var error by remember { mutableStateOf<ApiException?>(null) }
    var progress by remember { mutableIntStateOf(0) }
    var pageTitle by remember { mutableStateOf(title) }
    var web by remember { mutableStateOf<WebView?>(null) }
    var canGoBack by remember { mutableStateOf(false) }
    var attempt by remember { mutableIntStateOf(0) }
    var fileCallback by remember { mutableStateOf<ValueCallback<Array<Uri>>?>(null) }

    val chooser = rememberLauncherForActivityResult(ActivityResultContracts.GetMultipleContents()) { uris ->
        fileCallback?.onReceiveValue(uris.toTypedArray())
        fileCallback = null
    }

    var asking by remember { mutableStateOf<PermissionRequest?>(null) }
    val devices = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { got ->
        asking?.let { r -> grantDevices(r) { got[it] == true || granted(context, it) } }
        asking = null
    }

    LaunchedEffect(path, attempt) {
        error = null
        runCatching { c.api.webLink(path) }.onSuccess { url = it }.onFailure { error = it.asApi() }
    }
    DisposableEffect(Unit) { onDispose { web?.destroy() } }
    BackHandler(enabled = canGoBack) { web?.goBack() }

    val background = MaterialTheme.colorScheme.background.toArgb()
    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        topBar = {
            PistonTopBar(pageTitle, onBack = onBack) {
                IconButton(onClick = { web?.reload() }) { Icon(Icons.Rounded.Refresh, "تازه کردن") }
            }
        },
    ) { inner ->
        Box(Modifier.padding(inner).fillMaxSize()) {
            val err = error
            val start = url
            when {
                err != null -> ErrorState(err, { attempt++ })
                start == null -> FullLoading()
                else -> Column(Modifier.fillMaxSize()) {
                    if (progress in 1..99) LinearProgressIndicator(progress = { progress / 100f }, Modifier.fillMaxWidth().height(2.dp))
                    AndroidView(
                        modifier = Modifier.fillMaxSize(),
                        factory = { ctx ->
                            CookieManager.getInstance().setAcceptCookie(true)
                            WebView(ctx).apply {
                                setBackgroundColor(background)
                                settings.javaScriptEnabled = true
                                settings.domStorageEnabled = true
                                settings.allowFileAccess = false
                                settings.mediaPlaybackRequiresUserGesture = false  // تصویر زنده اسکنر
                                settings.allowContentAccess = false
                                settings.setSupportMultipleWindows(false)
                                settings.userAgentString = settings.userAgentString + " PistonApp"
                                webViewClient = object : WebViewClient() {
                                    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                                        val u = request.url
                                        if ((u.scheme == "https" || u.scheme == "http") && u.host == host) return false
                                        // تلفن، پیامک، واتساپ، درگاه پرداخت و سایت‌های دیگر: بیرون از برنامه
                                        runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, u).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
                                        return true
                                    }

                                    override fun onPageStarted(view: WebView, url: String?, favicon: Bitmap?) {
                                        canGoBack = view.canGoBack()
                                    }

                                    override fun onPageFinished(view: WebView, url: String?) {
                                        canGoBack = view.canGoBack()
                                        view.title?.takeIf { it.isNotBlank() && !it.startsWith("http") }?.let {
                                            pageTitle = it.substringBefore(" | ").substringBefore(" — ").trim()
                                        }
                                        // صفحه ورود وب یعنی نشست تمام شده؛ دوباره لینک یک‌بارمصرف می‌گیریم
                                        if (url != null && Uri.parse(url).path == "/login/") attempt++
                                    }
                                }
                                webChromeClient = object : WebChromeClient() {
                                    override fun onProgressChanged(view: WebView, newProgress: Int) { progress = newProgress }

                                    // اسکن بارکد و یادداشت صوتی در صفحه‌های وب؛ فقط برای همین تعمیرگاه
                                    override fun onPermissionRequest(request: PermissionRequest) {
                                        if (request.origin.host != host || request.origin.scheme != "https") { request.deny(); return }
                                        val missing = request.resources.mapNotNull(DEVICE_PERMISSIONS::get).filterNot { granted(ctx, it) }
                                        if (missing.isEmpty()) grantDevices(request) { granted(ctx, it) }
                                        else { asking?.deny(); asking = request; devices.launch(missing.toTypedArray()) }
                                    }

                                    override fun onShowFileChooser(view: WebView, callback: ValueCallback<Array<Uri>>,
                                                                   params: FileChooserParams): Boolean {
                                        fileCallback?.onReceiveValue(null)
                                        fileCallback = callback
                                        val type = params.acceptTypes.firstOrNull { it.isNotBlank() } ?: "*/*"
                                        return runCatching { chooser.launch(type); true }.getOrElse { fileCallback = null; false }
                                    }
                                }
                                setDownloadListener { link, _, _, _, _ -> Intents.open(ctx, link) }
                                web = this
                                loadUrl(start)
                            }
                        },
                        update = { view -> if (view.url == null) view.loadUrl(start) },
                    )
                }
            }
        }
    }
    // بار دوم (بعد از گرفتن لینک تازه) همان WebView به آدرس جدید می‌رود
    LaunchedEffect(url) { url?.let { u -> web?.takeIf { it.url != null && attempt > 0 }?.loadUrl(u) } }
}

private val DEVICE_PERMISSIONS = mapOf(
    PermissionRequest.RESOURCE_VIDEO_CAPTURE to Manifest.permission.CAMERA,
    PermissionRequest.RESOURCE_AUDIO_CAPTURE to Manifest.permission.RECORD_AUDIO,
)

private fun granted(context: Context, permission: String) =
    ContextCompat.checkSelfPermission(context, permission) == PackageManager.PERMISSION_GRANTED

/** فقط چیزهایی که هم صفحه خواسته و هم کاربر به برنامه اجازه داده */
private fun grantDevices(request: PermissionRequest, ok: (String) -> Boolean) {
    val allowed = request.resources.filter { r -> DEVICE_PERMISSIONS[r]?.let(ok) == true }
    runCatching { if (allowed.isEmpty()) request.deny() else request.grant(allowed.toTypedArray()) }
}

/** خروج از حساب: کوکی‌های نسخه وب هم پاک شود */
fun clearWebSession() {
    runCatching {
        CookieManager.getInstance().removeAllCookies(null)
        CookieManager.getInstance().flush()
    }
}
