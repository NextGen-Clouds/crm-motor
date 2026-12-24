package ir.pistonlabs.app.ui.components

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.CloudOff
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.LocalFireDepartment
import androidx.compose.material.icons.rounded.Schedule
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import ir.pistonlabs.app.data.ApiException
import ir.pistonlabs.app.data.JobBrief
import ir.pistonlabs.app.ui.theme.Brand
import ir.pistonlabs.app.ui.theme.LocalExtra
import ir.pistonlabs.app.ui.theme.statusColor
import ir.pistonlabs.app.util.Fa
import ir.pistonlabs.app.util.Jalali

/** وضعیت بارگذاری یک صفحه */
sealed interface Load<out T> {
    data object Loading : Load<Nothing>
    data class Ready<T>(val data: T, val refreshing: Boolean = false) : Load<T>
    data class Failed(val error: ApiException) : Load<Nothing>
}

fun Throwable.asApi(): ApiException = this as? ApiException ?: ApiException(-1, "error", message ?: "خطایی پیش آمد.")

@Composable
fun CardBox(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    padding: PaddingValues = PaddingValues(16.dp),
    color: Color = LocalExtra.current.card,
    content: @Composable ColumnScope.() -> Unit,
) {
    val shape = RoundedCornerShape(20.dp)
    Surface(
        modifier = modifier.fillMaxWidth().clip(shape).let { if (onClick != null) it.clickable(onClick = onClick) else it },
        shape = shape,
        color = color,
        border = BorderStroke(1.dp, LocalExtra.current.line),
        shadowElevation = if (LocalExtra.current.dark || color.alpha < 1f) 0.dp else 1.dp, // سایه از زیر رنگ شفاف دیده می‌شود
    ) {
        Column(Modifier.padding(padding), content = content)
    }
}

@Composable
fun Pill(text: String, color: Color, modifier: Modifier = Modifier, icon: ImageVector? = null, solid: Boolean = false) {
    Row(
        modifier
            .clip(RoundedCornerShape(50))
            .background(if (solid) color else color.copy(alpha = if (LocalExtra.current.dark) 0.22f else 0.12f))
            .padding(horizontal = 10.dp, vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (icon != null) {
            Icon(icon, null, tint = if (solid) Color.White else color, modifier = Modifier.size(14.dp))
            Spacer(Modifier.width(4.dp))
        }
        Text(text, color = if (solid) Color.White else color, style = MaterialTheme.typography.labelMedium,
            fontWeight = FontWeight.Bold, maxLines = 1)
    }
}

@Composable
fun StatusPill(code: String, label: String, modifier: Modifier = Modifier) = Pill(label, statusColor(code), modifier)

private val avatarColors = listOf(Brand.Orange600, Brand.Blue, Brand.Green, Brand.Violet, Brand.Teal, Brand.Rose, Brand.Amber)

@Composable
fun Avatar(name: String, size: Dp = 42.dp, key: String = name) {
    val color = avatarColors[(key.hashCode() and 0x7fffffff) % avatarColors.size]
    Box(
        Modifier.size(size).clip(CircleShape).background(color.copy(alpha = 0.14f)),
        contentAlignment = Alignment.Center,
    ) {
        Text(name.trim().take(1).ifBlank { "؟" }, color = color, fontWeight = FontWeight.Black,
            fontSize = (size.value * 0.42f).sp)
    }
}

@Composable
fun MoneyText(amount: Long, modifier: Modifier = Modifier, unit: Boolean = true, color: Color = Color.Unspecified,
              big: Boolean = false) {
    Row(modifier, verticalAlignment = Alignment.Bottom) {
        Text(Fa.money(amount), style = if (big) MaterialTheme.typography.headlineSmall else MaterialTheme.typography.titleMedium,
            color = color, fontWeight = FontWeight.Black)
        if (unit) {
            Spacer(Modifier.width(4.dp))
            Text("تومان", style = MaterialTheme.typography.labelSmall, color = LocalExtra.current.muted,
                modifier = Modifier.padding(bottom = if (big) 4.dp else 2.dp))
        }
    }
}

@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier, action: String? = null, onAction: (() -> Unit)? = null) {
    Row(modifier.fillMaxWidth().padding(top = 18.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(text, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f))
        if (action != null && onAction != null) {
            Text(action, color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelLarge,
                modifier = Modifier.clip(RoundedCornerShape(8.dp)).clickable(onClick = onAction).padding(6.dp))
        }
    }
}

@Composable
fun EmptyState(icon: ImageVector, title: String, subtitle: String = "", modifier: Modifier = Modifier,
               action: String? = null, onAction: (() -> Unit)? = null) {
    Column(modifier.fillMaxWidth().padding(vertical = 36.dp, horizontal = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.size(72.dp).clip(CircleShape).background(MaterialTheme.colorScheme.primaryContainer),
            contentAlignment = Alignment.Center) {
            Icon(icon, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(34.dp))
        }
        Spacer(Modifier.height(14.dp))
        Text(title, style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
        if (subtitle.isNotBlank()) {
            Spacer(Modifier.height(4.dp))
            Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = LocalExtra.current.muted, textAlign = TextAlign.Center)
        }
        if (action != null && onAction != null) {
            Spacer(Modifier.height(16.dp))
            Button(onClick = onAction) { Text(action) }
        }
    }
}

@Composable
fun ErrorState(error: ApiException, onRetry: () -> Unit, modifier: Modifier = Modifier) {
    EmptyState(
        icon = if (error.isOffline) Icons.Rounded.CloudOff else Icons.Rounded.ErrorOutline,
        title = if (error.isOffline) "اینترنت وصل نیست" else "مشکلی پیش آمد",
        subtitle = error.message,
        modifier = modifier,
        action = "دوباره امتحان کن",
        onAction = onRetry,
    )
}

@Composable
fun Shimmer(modifier: Modifier) {
    val t by rememberInfiniteTransition(label = "s").animateFloat(
        0.35f, 0.8f, infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Reverse), label = "a")
    Box(modifier.clip(RoundedCornerShape(14.dp)).background(LocalExtra.current.soft.copy(alpha = t)))
}

@Composable
fun LoadingList(count: Int = 5, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        repeat(count) { Shimmer(Modifier.fillMaxWidth().height(78.dp)) }
    }
}

@Composable
fun FullLoading() {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PistonTopBar(title: String, onBack: (() -> Unit)? = null, subtitle: String? = null,
                 actions: @Composable RowScope.() -> Unit = {}) {
    TopAppBar(
        title = {
            Column {
                Text(title, style = MaterialTheme.typography.titleLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
                if (!subtitle.isNullOrBlank()) {
                    Text(subtitle, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted, maxLines = 1)
                }
            }
        },
        navigationIcon = {
            if (onBack != null) {
                IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, "برگشت") }
            }
        },
        actions = actions,
        colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.background),
    )
}

@Composable
fun PrimaryButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, icon: ImageVector? = null,
                  loading: Boolean = false, enabled: Boolean = true) {
    Button(
        onClick = onClick, enabled = enabled && !loading,
        modifier = modifier.height(54.dp),
        shape = RoundedCornerShape(16.dp),
        colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.primary),
    ) {
        if (loading) {
            CircularProgressIndicator(Modifier.size(22.dp), color = Color.White, strokeWidth = 2.5.dp)
        } else {
            if (icon != null) {
                Icon(icon, null, Modifier.size(20.dp))
                Spacer(Modifier.width(8.dp))
            }
            Text(text, style = MaterialTheme.typography.titleSmall)
        }
    }
}

@Composable
fun SecondaryButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, icon: ImageVector? = null,
                    enabled: Boolean = true) {
    OutlinedButton(onClick = onClick, enabled = enabled, modifier = modifier.height(48.dp), shape = RoundedCornerShape(14.dp)) {
        if (icon != null) {
            Icon(icon, null, Modifier.size(18.dp))
            Spacer(Modifier.width(6.dp))
        }
        Text(text, style = MaterialTheme.typography.labelLarge)
    }
}

/** کارت یک کار (پذیرش) در فهرست‌ها */
@Composable
fun JobCard(job: JobBrief, onClick: () -> Unit, modifier: Modifier = Modifier, showMoney: Boolean = false) {
    CardBox(modifier, onClick = onClick, padding = PaddingValues(14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Avatar(job.customer.display, key = job.customer.phone)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(job.customer.display, style = MaterialTheme.typography.titleSmall, maxLines = 1,
                        overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
                    if (job.urgent) {
                        Spacer(Modifier.width(6.dp))
                        Icon(Icons.Rounded.LocalFireDepartment, "فوری", tint = Brand.Rose, modifier = Modifier.size(16.dp))
                    }
                }
                Text(
                    "#${Fa.digits(job.no)} · ${job.bike.title.ifBlank { "موتور" }}" + if (job.bike.plate.isNotBlank()) " · ${job.bike.plate}" else "",
                    style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.muted, maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.width(8.dp))
            StatusPill(job.status, job.statusLabel)
        }
        if (job.complaint.isNotBlank() || job.late || showMoney) {
            Spacer(Modifier.height(8.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (job.late) {
                    Pill("دیر شده", Brand.Rose, icon = Icons.Rounded.Schedule)
                    Spacer(Modifier.width(6.dp))
                }
                Text(job.complaint, style = MaterialTheme.typography.bodySmall, color = LocalExtra.current.ink2, maxLines = 1,
                    overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f))
                Text(Jalali.relative(job.date?.iso, job.date?.fa), style = MaterialTheme.typography.labelSmall,
                    color = LocalExtra.current.muted)
            }
        }
    }
}

@Composable
fun GradientHeader(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.fillMaxWidth()
            .clip(RoundedCornerShape(bottomStart = 28.dp, bottomEnd = 28.dp))
            .background(Brush.linearGradient(listOf(Color(0xFFFB923C), Brand.Orange600, Brand.Orange700)))
            .padding(horizontal = 18.dp, vertical = 16.dp),
        content = content,
    )
}
