package ir.pistonlabs.app.ui

import android.net.Uri
import android.widget.Toast
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.collectAsState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import ir.pistonlabs.app.work.Outbox
import androidx.compose.animation.AnimatedContentTransitionScope
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.navigation.NavHostController
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import ir.pistonlabs.app.Container
import ir.pistonlabs.app.data.Account
import ir.pistonlabs.app.ui.screens.CustomerScreen
import ir.pistonlabs.app.ui.screens.DebtorsScreen
import ir.pistonlabs.app.ui.screens.DevicesScreen
import ir.pistonlabs.app.ui.screens.ExpensesScreen
import ir.pistonlabs.app.ui.screens.MoneyScreen
import ir.pistonlabs.app.ui.screens.NotifyScreen
import ir.pistonlabs.app.ui.screens.DueScreen
import ir.pistonlabs.app.ui.screens.FinderScreen
import ir.pistonlabs.app.ui.screens.HomeScreen
import ir.pistonlabs.app.ui.screens.IntakeScreen
import ir.pistonlabs.app.ui.screens.JobDetailScreen
import ir.pistonlabs.app.ui.screens.LoginScreen
import ir.pistonlabs.app.ui.screens.Nav
import ir.pistonlabs.app.ui.screens.ScanScreen
import ir.pistonlabs.app.ui.screens.SearchScreen
import ir.pistonlabs.app.ui.screens.WebScreen
import ir.pistonlabs.app.ui.screens.clearWebSession
import ir.pistonlabs.app.widget.JobsWidget
import kotlinx.coroutines.launch

private fun enc(s: String) = Uri.encode(s)

private const val INTAKE = "intake?quick={quick}&phone={phone}&bike={bike}"

/** ورود: پیدا کردن تعمیرگاه ← رمز یا کد پیامکی */
@Composable
fun AuthFlow(c: Container) {
    val nav = rememberNavController()
    NavHost(nav, startDestination = "finder", enterTransition = { slideIn() }, exitTransition = { fadeOut(tween(150)) },
        popEnterTransition = { fadeIn(tween(200)) }, popExitTransition = { slideOut() }) {
        composable("finder") {
            FinderScreen(c, onShop = { shop -> nav.navigate("login/${enc(shop.host)}?name=${enc(shop.name)}") }, onSignedIn = {})
        }
        composable("login/{host}?name={name}", listOf(navArgument("name") { defaultValue = "" })) { e ->
            LoginScreen(c, e.arguments?.getString("host").orEmpty(), e.arguments?.getString("name").orEmpty(),
                onBack = { nav.popBackStack() }, onSignedIn = {})
        }
    }
}

/**
 * برنامه بعد از ورود. [link] آدرس داخلی (piston://…) از میان‌بر، ویجت یا اعلان است.
 */
@Composable
fun MainFlow(c: Container, account: Account, link: String?, onLinkHandled: () -> Unit) {
    val nav = rememberNavController()
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var flash by remember { mutableStateOf<String?>(null) }

    val actions = remember(nav) {
        object : Nav {
            override fun job(id: Int) = nav.navigate("job/$id")
            override fun intake(quick: Boolean, phone: String, bike: Int?) =
                nav.navigate("intake?quick=$quick&phone=${enc(phone)}&bike=${bike ?: 0}")
            override fun scan() = nav.navigate("scan")
            override fun customer(id: Int) = nav.navigate("customer/$id")
            override fun search() = nav.navigate("search")
            override fun due() = nav.navigate("due")
            override fun web(path: String, title: String) = nav.navigate("web?path=${enc(path)}&title=${enc(title)}")
            override fun devices() = nav.navigate("devices")
            override fun money() = nav.navigate("money")
            override fun expenses() = nav.navigate("expenses")
            override fun debtors() = nav.navigate("debtors")
            override fun notifications() = nav.navigate("notifications")
            override fun tab(index: Int) = nav.navigate("home?tab=$index") { popUpTo(0) }
            override fun signOut() {
                scope.launch {
                    c.api.logout()
                    clearWebSession()
                    c.forget()
                    JobsWidget.refresh(context)
                }
            }
        }
    }

    // صف بدون اینترنت: با باز شدن برنامه دوباره امتحان
    LaunchedEffect(account.host) {
        c.offline.refresh()
        if (c.offline.queue.value.isNotEmpty()) Outbox.schedule(context)
    }

    LaunchedEffect(link) {
        if (link != null) {
            openLink(nav, link)
            onLinkHandled()
        }
    }

    val cached by c.api.showingCached.collectAsState()
    Box(Modifier.fillMaxSize()) {
    NavHost(nav, startDestination = "home?tab={tab}&bucket={bucket}", enterTransition = { slideIn() },
        exitTransition = { fadeOut(tween(150)) }, popEnterTransition = { fadeIn(tween(200)) }, popExitTransition = { slideOut() }) {
        composable("home?tab={tab}&bucket={bucket}", listOf(
            navArgument("tab") { type = NavType.IntType; defaultValue = 0 },
            navArgument("bucket") { type = NavType.StringType; nullable = true; defaultValue = null },
        )) { e ->
            HomeScreen(c, account, actions, startTab = e.arguments?.getInt("tab") ?: 0, jobsBucket = e.arguments?.getString("bucket"))
        }
        composable("job/{id}", listOf(navArgument("id") { type = NavType.IntType })) { e ->
            val message = flash
            JobDetailScreen(c, account, e.arguments?.getInt("id") ?: 0, actions, onBack = { nav.popBackStack() }, flash = message)
            LaunchedEffect(Unit) { flash = null }
        }
        composable("scan") { ScanScreen(c, actions, account.perms.intake, onBack = { nav.popBackStack() }) }
        composable(INTAKE, listOf(
            navArgument("quick") { type = NavType.BoolType; defaultValue = false },
            navArgument("phone") { defaultValue = "" },
            navArgument("bike") { type = NavType.IntType; defaultValue = 0 },
        )) { e ->
            IntakeScreen(c, e.arguments?.getBoolean("quick") ?: false, e.arguments?.getString("phone").orEmpty(),
                startBike = e.arguments?.getInt("bike")?.takeIf { it > 0 }, prices = account.perms.prices,
                onBack = { nav.popBackStack() },
                onDone = { id, message ->
                    flash = message
                    nav.navigate("job/$id") { popUpTo(INTAKE) { inclusive = true } }
                },
                onQueued = { message ->
                    Toast.makeText(context, message, Toast.LENGTH_LONG).show()
                    nav.popBackStack()
                })
        }
        composable("customer/{id}", listOf(navArgument("id") { type = NavType.IntType })) { e ->
            CustomerScreen(c, e.arguments?.getInt("id") ?: 0, actions, onBack = { nav.popBackStack() })
        }
        composable("search") { SearchScreen(c, actions, onBack = { nav.popBackStack() }) }
        composable("due") { DueScreen(c, actions, onBack = { nav.popBackStack() }) }
        composable("money") { MoneyScreen(c, actions, onBack = { nav.popBackStack() }) }
        composable("expenses") { ExpensesScreen(c, account, actions, onBack = { nav.popBackStack() }) }
        composable("debtors") { DebtorsScreen(c, actions, onBack = { nav.popBackStack() }) }
        composable("notifications") { NotifyScreen(c, onBack = { nav.popBackStack() }) }
        composable("devices") { DevicesScreen(c, onBack = { nav.popBackStack() }) }
        composable("web?path={path}&title={title}", listOf(
            navArgument("path") { defaultValue = "/" }, navArgument("title") { defaultValue = "پیستون" },
        )) { e ->
            WebScreen(c, account.host, e.arguments?.getString("path") ?: "/", e.arguments?.getString("title").orEmpty(),
                onBack = { nav.popBackStack() })
        }
    }
    AnimatedVisibility(cached, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 92.dp),
        enter = fadeIn() + slideInVertically { it }, exit = fadeOut() + slideOutVertically { it }) {
        Row(Modifier.clip(RoundedCornerShape(50)).background(Color(0xE6111827)).padding(horizontal = 14.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Rounded.CloudOff, null, tint = Color.White, modifier = Modifier.size(16.dp))
            Spacer(Modifier.width(8.dp))
            Text("بدون اینترنت · آخرین اطلاعات ذخیره‌شده", color = Color.White, style = MaterialTheme.typography.labelMedium)
        }
    }
    }
}

/** piston://intake | quick | search | scan | due | evening | home | jobs/<bucket> | job/<id> | customer/<id> */
fun openLink(nav: NavHostController, link: String) {
    val uri = Uri.parse(link)
    if (uri.scheme != "piston") return
    val first = uri.host.orEmpty()
    val rest = uri.pathSegments.firstOrNull()
    when (first) {
        "intake" -> nav.navigate("intake?quick=false&phone=")
        "quick" -> nav.navigate("intake?quick=true&phone=")
        "search" -> nav.navigate("search")
        "scan" -> nav.navigate("scan")
        "evening" -> nav.navigate("web?path=${enc("/evening/")}&title=${enc("خلاصه امروز")}")
        "due" -> nav.navigate("due")
        "home" -> nav.navigate("home?tab=0") { popUpTo(0) }
        "jobs" -> nav.navigate("home?tab=1&bucket=${rest ?: "open"}") { popUpTo(0) }
        "job" -> rest?.toIntOrNull()?.let { nav.navigate("job/$it") }
        "customer" -> rest?.toIntOrNull()?.let { nav.navigate("customer/$it") }
    }
}

// انتقال صفحه: از سمت چپ (برنامه راست‌به‌چپ است)
private fun AnimatedContentTransitionScope<*>.slideIn() =
    slideIntoContainer(AnimatedContentTransitionScope.SlideDirection.Right, tween(260)) + fadeIn(tween(200))

private fun AnimatedContentTransitionScope<*>.slideOut() =
    slideOutOfContainer(AnimatedContentTransitionScope.SlideDirection.Left, tween(220)) + fadeOut(tween(180))
