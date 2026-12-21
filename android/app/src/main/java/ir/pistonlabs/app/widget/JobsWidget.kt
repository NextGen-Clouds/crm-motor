package ir.pistonlabs.app.widget

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.glance.GlanceId
import androidx.glance.GlanceModifier
import androidx.glance.GlanceTheme
import androidx.glance.Image
import androidx.glance.ImageProvider
import androidx.glance.action.clickable
import androidx.glance.appwidget.GlanceAppWidget
import androidx.glance.appwidget.GlanceAppWidgetReceiver
import androidx.glance.appwidget.action.actionStartActivity
import androidx.glance.appwidget.cornerRadius
import androidx.glance.appwidget.provideContent
import androidx.glance.appwidget.updateAll
import androidx.glance.background
import androidx.glance.color.ColorProvider
import androidx.glance.layout.Alignment
import androidx.glance.layout.Box
import androidx.glance.layout.Column
import androidx.glance.layout.Row
import androidx.glance.layout.Spacer
import androidx.glance.layout.fillMaxSize
import androidx.glance.layout.fillMaxWidth
import androidx.glance.layout.height
import androidx.glance.layout.padding
import androidx.glance.layout.size
import androidx.glance.layout.width
import androidx.glance.text.FontWeight
import androidx.glance.text.Text
import androidx.glance.text.TextStyle
import ir.pistonlabs.app.MainActivity
import ir.pistonlabs.app.PistonApp
import ir.pistonlabs.app.R
import ir.pistonlabs.app.data.Dashboard
import ir.pistonlabs.app.data.counts
import ir.pistonlabs.app.data.json
import ir.pistonlabs.app.util.Fa

/** ویجت صفحه اصلی گوشی: کارهای باز، آماده تحویل و یادآوری‌ها؛ با یک لمس پذیرش تازه */
class JobsWidget : GlanceAppWidget() {

    override suspend fun provideGlance(context: Context, id: GlanceId) {
        val c = (context.applicationContext as PistonApp).container
        val account = c.session.current()
        val data = if (account == null) null else c.session.cachedDashboard()?.let {
            runCatching { json.decodeFromString(Dashboard.serializer(), it) }.getOrNull()
        }
        provideContent {
            GlanceTheme { Content(context, account?.shopName, data) }
        }
    }

    companion object {
        suspend fun refresh(context: Context) {
            runCatching { JobsWidget().updateAll(context) }
        }
    }
}

class JobsWidgetReceiver : GlanceAppWidgetReceiver() {
    override val glanceAppWidget = JobsWidget()
}

private val Orange = Color(0xFFEA580C)
private val Ink = ColorProvider(day = Color(0xFF0F172A), night = Color(0xFFE2E8F0))
private val Muted = ColorProvider(day = Color(0xFF64748B), night = Color(0xFF94A3B8))
private val Card = ColorProvider(day = Color.White, night = Color(0xFF121A2B))
private val Soft = ColorProvider(day = Color(0xFFF4F6FB), night = Color(0xFF1A2438))

private fun open(context: Context, link: String) = actionStartActivity(
    Intent(context, MainActivity::class.java).setAction(Intent.ACTION_VIEW).setData(Uri.parse(link))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
)

@Composable
private fun Content(context: Context, shop: String?, d: Dashboard?) {
    Column(GlanceModifier.fillMaxSize().background(Card).cornerRadius(24.dp).padding(14.dp)) {
        Row(GlanceModifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Image(ImageProvider(R.drawable.ic_logo), "پیستون", GlanceModifier.size(26.dp))
            Spacer(GlanceModifier.width(8.dp))
            Text(shop?.ifBlank { null } ?: "پیستون", GlanceModifier.defaultWeight().clickable(open(context, "piston://home")),
                style = TextStyle(color = Ink, fontWeight = FontWeight.Bold, fontSize = 15.sp), maxLines = 1)
            Box(
                GlanceModifier.background(Orange).cornerRadius(14.dp).padding(horizontal = 12.dp, vertical = 6.dp)
                    .clickable(open(context, "piston://intake")),
            ) {
                Text("+ پذیرش", style = TextStyle(color = ColorProvider(Color.White, Color.White), fontWeight = FontWeight.Bold,
                    fontSize = 13.sp))
            }
        }
        Spacer(GlanceModifier.height(10.dp))
        if (shop == null) {
            Text("برای دیدن کارها وارد پیستون شوید.", GlanceModifier.clickable(open(context, "piston://home")),
                style = TextStyle(color = Muted, fontSize = 13.sp))
            return@Column
        }
        if (d == null) {
            Text("برنامه را یک بار باز کنید تا کارها اینجا بیاید.", GlanceModifier.clickable(open(context, "piston://home")),
                style = TextStyle(color = Muted, fontSize = 13.sp))
            return@Column
        }
        Row(GlanceModifier.fillMaxWidth()) {
            Stat(context, "باز", d.counts.openJobs, "piston://jobs/open", GlanceModifier.defaultWeight())
            Spacer(GlanceModifier.width(6.dp))
            Stat(context, "آماده تحویل", d.counts.readyJobs, "piston://jobs/ready", GlanceModifier.defaultWeight())
            Spacer(GlanceModifier.width(6.dp))
            Stat(context, "یادآوری", d.counts.pending, "piston://due", GlanceModifier.defaultWeight())
        }
        Spacer(GlanceModifier.height(8.dp))
        d.openJobs.take(3).forEach { j ->
            Row(
                GlanceModifier.fillMaxWidth().padding(vertical = 4.dp).clickable(open(context, "piston://job/${j.id}")),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(j.customer.display, GlanceModifier.defaultWeight(),
                    style = TextStyle(color = Ink, fontSize = 13.sp, fontWeight = FontWeight.Medium), maxLines = 1)
                Text(j.statusLabel, style = TextStyle(color = Muted, fontSize = 12.sp), maxLines = 1)
            }
        }
    }
}

@Composable
private fun Stat(context: Context, label: String, value: Int, link: String, modifier: GlanceModifier) {
    Column(
        modifier.background(Soft).cornerRadius(14.dp).padding(vertical = 8.dp, horizontal = 6.dp).clickable(open(context, link)),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(Fa.digits(value), style = TextStyle(color = Ink, fontWeight = FontWeight.Bold, fontSize = 20.sp))
        Text(label, style = TextStyle(color = Muted, fontSize = 11.sp), maxLines = 1)
    }
}
