package ir.pistonlabs.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_WEAK
import androidx.biometric.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import androidx.biometric.BiometricPrompt
import androidx.compose.animation.Crossfade
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Fingerprint
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.lifecycleScope
import ir.pistonlabs.app.data.Account
import ir.pistonlabs.app.data.Prefs
import ir.pistonlabs.app.ui.AuthFlow
import ir.pistonlabs.app.ui.MainFlow
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.UpdateDialog
import ir.pistonlabs.app.ui.theme.PistonTheme
import ir.pistonlabs.app.util.Crash
import kotlinx.coroutines.launch

class MainActivity : FragmentActivity() {
    private val c get() = (application as PistonApp).container

    private var ready = false
    private var link by mutableStateOf<String?>(null)
    private var locked by mutableStateOf(true)
    private var pausedAt = 0L

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen().setKeepOnScreenCondition { !ready }
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        link = intent?.dataString
        setupShortcuts()

        lifecycleScope.launch { Crash.sendPending(this@MainActivity, c.api) }
        lifecycleScope.launch {
            c.api.signedOut.collect { message ->
                Toast.makeText(this@MainActivity, message, Toast.LENGTH_LONG).show()
            }
        }

        setContent {
            var account by remember { mutableStateOf<Account?>(null) }
            var loaded by remember { mutableStateOf(false) }
            val prefs by c.session.prefs.collectAsState(initial = null)
            LaunchedEffect(Unit) {
                c.session.account.collect { account = it; loaded = true; Crash.host = it?.host.orEmpty() }
            }
            val p = prefs
            if (loaded && p != null) ready = true
            PistonTheme(p?.theme ?: "auto") {
                Box(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background)) {
                    if (!loaded || p == null) return@Box
                    val acc = account
                    when {
                        acc == null -> AuthFlow(c)
                        p.lock && locked -> LockScreen(acc.shopName) { unlock() }
                        else -> {
                            NotificationAsk(p)
                            // حساب عوض شد ← همه صفحه‌ها از نو
                            Crossfade(acc.host + acc.token, label = "account") { _ ->
                                MainFlow(c, acc, link, onLinkHandled = { link = null })
                            }
                        }
                    }
                    // با هر ورود و هر بار باز شدن: نسخه این گوشی با نسخه سرور یکی است؟
                    LaunchedEffect(acc?.token) { c.updater.check() }
                    if (acc == null || !p.lock || !locked) UpdateDialog(c.updater)
                    LaunchedEffect(p.lock, acc != null, locked) { if (p.lock && acc != null && locked) unlock() }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        intent.dataString?.let { link = it }
    }

    override fun onPause() {
        super.onPause()
        pausedAt = SystemClock.elapsedRealtime()
    }

    override fun onResume() {
        super.onResume()
        // بعد از ۲ دقیقه بیرون بودن، دوباره قفل
        if (pausedAt > 0 && SystemClock.elapsedRealtime() - pausedAt > 120_000) locked = true
        lifecycleScope.launch { c.updater.checkIfOld() }
    }

    private fun unlock() {
        val prompt = BiometricPrompt(this, ContextCompat.getMainExecutor(this), object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                locked = false
            }
        })
        runCatching {
            prompt.authenticate(
                BiometricPrompt.PromptInfo.Builder()
                    .setTitle("باز کردن پیستون")
                    .setSubtitle("با اثر انگشت یا قفل گوشی")
                    .setAllowedAuthenticators(BIOMETRIC_WEAK or DEVICE_CREDENTIAL)
                    .build(),
            )
        }.onFailure { locked = false } // گوشی قفل ندارد: قفل برنامه معنی ندارد
    }

    /** نگه داشتن آیکون برنامه: پذیرش، ثبت سریع، اسکن، یادآوری‌ها */
    private fun setupShortcuts() {
        fun shortcut(id: String, label: String, icon: Int, link: String, rank: Int) =
            ShortcutInfoCompat.Builder(this, id)
                .setShortLabel(label)
                .setIcon(IconCompat.createWithResource(this, icon))
                .setIntent(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(link), this, MainActivity::class.java))
                .setRank(rank)
                .build()
        runCatching {
            ShortcutManagerCompat.setDynamicShortcuts(this, listOf(
                shortcut("intake", "پذیرش موتور", R.drawable.ic_sc_intake, "piston://intake", 0),
                shortcut("quick", "ثبت سریع", R.drawable.ic_sc_quick, "piston://quick", 1),
                shortcut("scan", "اسکن", R.drawable.ic_sc_scan, "piston://scan", 2),
                shortcut("due", "یادآوری‌ها", R.drawable.ic_sc_due, "piston://due", 3),
            ))
        }
    }

    @Composable
    private fun NotificationAsk(p: Prefs) {
        if (Build.VERSION.SDK_INT < 33 || !p.notify) return
        val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {}
        LaunchedEffect(Unit) {
            if (ContextCompat.checkSelfPermission(this@MainActivity, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
                launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }
    }
}

@Composable
private fun LockScreen(shop: String, onUnlock: () -> Unit) {
    Column(
        Modifier.fillMaxSize().padding(32.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        androidx.compose.foundation.Image(painterResource(R.drawable.ic_logo), null, Modifier.size(84.dp))
        Spacer(Modifier.height(18.dp))
        Text(shop.ifBlank { "پیستون" }, style = MaterialTheme.typography.headlineSmall)
        Text("برنامه قفل است", color = Color.Gray)
        Spacer(Modifier.height(28.dp))
        PrimaryButton("باز کردن", onUnlock, icon = Icons.Rounded.Fingerprint)
    }
}
