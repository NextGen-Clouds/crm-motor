package ir.pistonlabs.app.ui.screens

import android.os.Build
import androidx.compose.animation.AnimatedContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Login
import androidx.compose.material.icons.rounded.Key
import androidx.compose.material.icons.rounded.PhoneAndroid
import androidx.compose.material.icons.rounded.PlayCircle
import androidx.compose.material.icons.rounded.Search
import androidx.compose.material.icons.rounded.Store
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import ir.pistonlabs.app.BuildConfig
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.R
import ir.pistonlabs.app.data.ShopRef
import ir.pistonlabs.app.ui.components.CardBox
import ir.pistonlabs.app.ui.components.GradientHeader
import ir.pistonlabs.app.ui.components.PistonTopBar
import ir.pistonlabs.app.ui.components.PrimaryButton
import ir.pistonlabs.app.ui.components.asApi
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Intents
import kotlinx.coroutines.launch

private fun device() = "${Build.MANUFACTURER} ${Build.MODEL}".trim().take(80)

/** قدم اول: کدام تعمیرگاه؟ (آدرس یا موبایل صاحب مغازه) */
@Composable
fun FinderScreen(c: Container, onShop: (ShopRef) -> Unit, onSignedIn: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var query by rememberSaveable { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var demoBusy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var choices by remember { mutableStateOf<List<ShopRef>>(emptyList()) }
    val last by c.session.lastShop.collectAsState(initial = null)

    fun find() {
        if (query.isBlank()) { error = "آدرس تعمیرگاه یا شماره موبایل را بنویسید."; return }
        busy = true; error = null
        scope.launch {
            runCatching { c.api.findShop(Fa.en(query.trim())) }
                .onSuccess { shops -> if (shops.size == 1) onShop(shops[0]) else choices = shops }
                .onFailure { error = it.asApi().message }
            busy = false
        }
    }

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).verticalScroll(rememberScrollState()).imePadding()) {
        GradientHeader {
            Column(Modifier.statusBarsPadding().padding(top = 28.dp, bottom = 26.dp).fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.size(84.dp).clip(RoundedCornerShape(26.dp)).background(Color.White), contentAlignment = Alignment.Center) {
                    Image(painterResource(R.drawable.ic_logo), null, Modifier.size(70.dp))
                }
                Spacer(Modifier.height(14.dp))
                Text("پیستون", style = MaterialTheme.typography.headlineLarge, color = Color.White)
                Text("نرم‌افزار تعمیرگاه موتورسیکلت", style = MaterialTheme.typography.bodyLarge, color = Color.White.copy(alpha = 0.9f))
            }
        }
        Column(Modifier.padding(20.dp)) {
            last?.let { shop ->
                CardBox(onClick = { onShop(shop) }) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Rounded.Store, null, tint = MaterialTheme.colorScheme.primary)
                        Spacer(Modifier.width(12.dp))
                        Column(Modifier.weight(1f)) {
                            Text("ورود دوباره به", style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                            Text(shop.name.ifBlank { shop.host }, style = MaterialTheme.typography.titleMedium)
                        }
                        Icon(Icons.AutoMirrored.Rounded.Login, null, tint = MaterialTheme.colorScheme.primary)
                    }
                }
                Spacer(Modifier.height(18.dp))
            }
            Text("ورود به تعمیرگاه", style = MaterialTheme.typography.titleLarge)
            Spacer(Modifier.height(4.dp))
            Text("آدرس تعمیرگاه (مثل rezamotor) یا شماره موبایل صاحب تعمیرگاه را بنویسید.",
                style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.muted)
            Spacer(Modifier.height(14.dp))
            OutlinedTextField(
                value = query, onValueChange = { query = it; error = null },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                leadingIcon = { Icon(Icons.Rounded.Search, null) },
                placeholder = { Text("rezamotor یا ۰۹۱۲…") },
                isError = error != null,
                supportingText = { error?.let { Text(it) } },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Go),
                keyboardActions = KeyboardActions(onGo = { find() }),
                shape = RoundedCornerShape(16.dp),
            )
            Spacer(Modifier.height(8.dp))
            PrimaryButton("ادامه", onClick = ::find, loading = busy, modifier = Modifier.fillMaxWidth())
            if (choices.size > 1) {
                Spacer(Modifier.height(16.dp))
                Text("کدام تعمیرگاه؟", style = MaterialTheme.typography.titleSmall)
                choices.forEach { shop ->
                    Spacer(Modifier.height(8.dp))
                    CardBox(onClick = { onShop(shop) }) {
                        Text(shop.name.ifBlank { shop.slug }, style = MaterialTheme.typography.titleSmall)
                        Text(shop.host, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                    }
                }
            }
            Spacer(Modifier.height(28.dp))
            CardBox {
                Text("تعمیرگاه ندارید؟", style = MaterialTheme.typography.titleSmall)
                Text("اول امتحان کنید؛ نسخه نمایشی با داده نمونه، بدون ثبت‌نام.", style = MaterialTheme.typography.bodySmall,
                    color = LocalExtra.current.muted)
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PrimaryButton("دیدن نسخه نمایشی", icon = Icons.Rounded.PlayCircle, loading = demoBusy, modifier = Modifier.weight(1f),
                        onClick = {
                            demoBusy = true
                            scope.launch {
                                runCatching { c.api.loginDemo() }
                                    .onSuccess { me -> c.session.signIn(BuildConfig.DEMO_HOST, me); onSignedIn() }
                                    .onFailure { error = it.asApi().message }
                                demoBusy = false
                            }
                        })
                }
                TextButton(onClick = { Intents.open(context, "${BuildConfig.SITE_URL}/register/") }) {
                    Text("ثبت‌نام رایگان تعمیرگاه")
                }
            }
            Spacer(Modifier.navigationBarsPadding().height(24.dp))
        }
    }
}

/** قدم دوم: رمز یا کد پیامکی */
@Composable
fun LoginScreen(c: Container, host: String, name: String, onBack: () -> Unit, onSignedIn: () -> Unit) {
    val scope = rememberCoroutineScope()
    var mode by rememberSaveable { mutableStateOf(0) } // 0 رمز، 1 کد پیامکی
    var username by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    var showPassword by remember { mutableStateOf(false) }
    var phone by rememberSaveable { mutableStateOf("") }
    var code by rememberSaveable { mutableStateOf("") }
    var codeSent by rememberSaveable { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var info by remember { mutableStateOf<String?>(null) }

    fun done(block: suspend () -> ir.pistonlabs.app.data.Me) {
        busy = true; error = null
        scope.launch {
            runCatching { block() }
                .onSuccess { me -> c.session.signIn(host, me); c.forget(); onSignedIn() }
                .onFailure { error = it.asApi().message }
            busy = false
        }
    }

    LaunchedEffect(Unit) { if (username.isBlank()) username = "" }

    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.background).imePadding()) {
        PistonTopBar(title = name.ifBlank { "ورود" }, subtitle = host, onBack = onBack)
        Column(Modifier.verticalScroll(rememberScrollState()).padding(20.dp)) {
            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                listOf("رمز عبور" to Icons.Rounded.Key, "کد پیامکی" to Icons.Rounded.PhoneAndroid).forEachIndexed { i, (label, icon) ->
                    SegmentedButton(
                        selected = mode == i, onClick = { mode = i; error = null },
                        shape = SegmentedButtonDefaults.itemShape(i, 2),
                        icon = { Icon(icon, null, Modifier.size(18.dp)) },
                    ) { Text(label) }
                }
            }
            Spacer(Modifier.height(20.dp))
            AnimatedContent(mode, label = "mode") { m ->
                Column {
                    if (m == 0) {
                        OutlinedTextField(
                            value = username, onValueChange = { username = it }, modifier = Modifier.fillMaxWidth(),
                            label = { Text("موبایل یا نام کاربری") }, singleLine = true, shape = RoundedCornerShape(16.dp),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Email, imeAction = ImeAction.Next),
                        )
                        Spacer(Modifier.height(12.dp))
                        OutlinedTextField(
                            value = password, onValueChange = { password = it }, modifier = Modifier.fillMaxWidth(),
                            label = { Text("رمز عبور") }, singleLine = true, shape = RoundedCornerShape(16.dp),
                            visualTransformation = if (showPassword) VisualTransformation.None else PasswordVisualTransformation(),
                            trailingIcon = {
                                IconButton(onClick = { showPassword = !showPassword }) {
                                    Icon(if (showPassword) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility, "نمایش رمز")
                                }
                            },
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                            keyboardActions = KeyboardActions(onDone = {
                                done { c.api.login(host, Fa.en(username.trim()), password, device()) }
                            }),
                        )
                        Spacer(Modifier.height(16.dp))
                        PrimaryButton("ورود", loading = busy, modifier = Modifier.fillMaxWidth(),
                            enabled = username.isNotBlank() && password.isNotBlank(),
                            onClick = { done { c.api.login(host, Fa.en(username.trim()), password, device()) } })
                    } else {
                        OutlinedTextField(
                            value = phone, onValueChange = { phone = it; codeSent = false }, modifier = Modifier.fillMaxWidth(),
                            label = { Text("شماره موبایل") }, singleLine = true, shape = RoundedCornerShape(16.dp),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                        )
                        if (codeSent) {
                            Spacer(Modifier.height(12.dp))
                            OutlinedTextField(
                                value = code, onValueChange = { if (it.length <= 5) code = it }, modifier = Modifier.fillMaxWidth(),
                                label = { Text("کد ۵ رقمی") }, singleLine = true, shape = RoundedCornerShape(16.dp),
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword, imeAction = ImeAction.Done),
                                textStyle = MaterialTheme.typography.headlineSmall.copy(textAlign = TextAlign.Center),
                            )
                        }
                        info?.let {
                            Spacer(Modifier.height(8.dp))
                            Text(it, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted)
                        }
                        Spacer(Modifier.height(16.dp))
                        if (!codeSent) {
                            PrimaryButton("دریافت کد", loading = busy, modifier = Modifier.fillMaxWidth(), enabled = phone.isNotBlank(),
                                onClick = {
                                    val p = Fa.phone(phone)
                                    if (p == null) { error = "شماره موبایل را درست بنویسید، مثل ۰۹۱۲۱۲۳۴۵۶۷."; return@PrimaryButton }
                                    busy = true; error = null
                                    scope.launch {
                                        runCatching { c.api.sendCode(host, p) }
                                            .onSuccess { info = it.ifBlank { "کد پیامک شد." }; codeSent = true }
                                            .onFailure { error = it.asApi().message }
                                        busy = false
                                    }
                                })
                        } else {
                            PrimaryButton("ورود", loading = busy, modifier = Modifier.fillMaxWidth(), enabled = code.length == 5,
                                onClick = { done { c.api.verifyCode(host, Fa.phone(phone) ?: phone, Fa.en(code), device()) } })
                            TextButton(onClick = { codeSent = false; code = "" }) { Text("کد نیامد؟ دوباره بگیرید") }
                        }
                    }
                }
            }
            error?.let {
                Spacer(Modifier.height(12.dp))
                Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}
