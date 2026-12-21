package ir.pistonlabs.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import ir.pistonlabs.app.R

object Brand {
    val Orange = Color(0xFFF97316)
    val Orange600 = Color(0xFFEA580C)
    val Orange700 = Color(0xFFC2410C)
    val Orange50 = Color(0xFFFFF7ED)
    val Orange100 = Color(0xFFFFEDD5)
    val Navy = Color(0xFF0F172A)
    val Navy2 = Color(0xFF1E293B)
    val Green = Color(0xFF059669)
    val Blue = Color(0xFF2563EB)
    val Amber = Color(0xFFD97706)
    val Rose = Color(0xFFE11D48)
    val Violet = Color(0xFF7C3AED)
    val Teal = Color(0xFF0D9488)
    val Slate = Color(0xFF64748B)
}

/** رنگ‌های اضافه (برچسب وضعیت، کارت‌ها) که در Material نیستند */
@Immutable
data class Extra(
    val card: Color,
    val soft: Color,
    val line: Color,
    val muted: Color,
    val ink2: Color,
    val dark: Boolean,
)

val LocalExtra = staticCompositionLocalOf {
    Extra(Color.White, Color(0xFFEEF1F6), Color(0xFFE5E9F2), Color(0xFF64748B), Color(0xFF334155), false)
}

/** رنگ هر وضعیت کار (همان رنگ‌های نسخه وب) */
fun statusColor(code: String): Color = when (code) {
    "received" -> Color(0xFF64748B)
    "approval" -> Color(0xFFD97706)
    "progress" -> Color(0xFF2563EB)
    "parts" -> Color(0xFFE11D48)
    "ready" -> Color(0xFF059669)
    "delivered" -> Color(0xFF0F766E)
    "cancelled" -> Color(0xFF94A3B8)
    else -> Brand.Slate
}

val Vazir = FontFamily(
    Font(R.font.vazir_regular, FontWeight.Normal),
    Font(R.font.vazir_medium, FontWeight.Medium),
    Font(R.font.vazir_bold, FontWeight.Bold),
    Font(R.font.vazir_black, FontWeight.Black),
)

private fun style(size: Int, weight: FontWeight, line: Int) =
    TextStyle(fontFamily = Vazir, fontSize = size.sp, fontWeight = weight, lineHeight = line.sp)

val PistonType = Typography(
    displaySmall = style(32, FontWeight.Black, 44),
    headlineLarge = style(28, FontWeight.Black, 40),
    headlineMedium = style(24, FontWeight.Bold, 36),
    headlineSmall = style(20, FontWeight.Bold, 32),
    titleLarge = style(19, FontWeight.Bold, 30),
    titleMedium = style(16, FontWeight.Bold, 26),
    titleSmall = style(14, FontWeight.Bold, 22),
    bodyLarge = style(16, FontWeight.Normal, 28),
    bodyMedium = style(14, FontWeight.Normal, 24),
    bodySmall = style(12, FontWeight.Normal, 20),
    labelLarge = style(14, FontWeight.Bold, 20),
    labelMedium = style(12, FontWeight.Medium, 18),
    labelSmall = style(11, FontWeight.Medium, 16),
)

val PistonShapes = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(12.dp),
    medium = RoundedCornerShape(16.dp),
    large = RoundedCornerShape(22.dp),
    extraLarge = RoundedCornerShape(28.dp),
)

private val Light = lightColorScheme(
    primary = Brand.Orange600,
    onPrimary = Color.White,
    primaryContainer = Brand.Orange100,
    onPrimaryContainer = Brand.Orange700,
    secondary = Brand.Navy,
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFE2E8F0),
    onSecondaryContainer = Brand.Navy,
    tertiary = Brand.Green,
    background = Color(0xFFF4F6FB),
    onBackground = Brand.Navy,
    surface = Color.White,
    onSurface = Brand.Navy,
    surfaceVariant = Color(0xFFEEF1F6),
    onSurfaceVariant = Color(0xFF475569),
    surfaceContainer = Color.White,
    surfaceContainerHigh = Color(0xFFF8FAFC),
    surfaceContainerLow = Color(0xFFF8FAFC),
    outline = Color(0xFFCBD3E1),
    outlineVariant = Color(0xFFE5E9F2),
    error = Brand.Rose,
)

private val Dark = darkColorScheme(
    primary = Color(0xFFFB923C),
    onPrimary = Color(0xFF1C0A00),
    primaryContainer = Color(0xFF3A1F0D),
    onPrimaryContainer = Color(0xFFFDBA74),
    secondary = Color(0xFFE2E8F0),
    onSecondary = Brand.Navy,
    secondaryContainer = Color(0xFF1E293B),
    onSecondaryContainer = Color(0xFFE2E8F0),
    tertiary = Color(0xFF34D399),
    background = Color(0xFF0B1220),
    onBackground = Color(0xFFE2E8F0),
    surface = Color(0xFF121A2B),
    onSurface = Color(0xFFE2E8F0),
    surfaceVariant = Color(0xFF1A2438),
    onSurfaceVariant = Color(0xFFA5B1C5),
    surfaceContainer = Color(0xFF121A2B),
    surfaceContainerHigh = Color(0xFF172133),
    surfaceContainerLow = Color(0xFF0F1726),
    outline = Color(0xFF334155),
    outlineVariant = Color(0xFF243047),
    error = Color(0xFFFB7185),
)

@Composable
fun PistonTheme(theme: String = "auto", content: @Composable () -> Unit) {
    val dark = when (theme) {
        "dark" -> true
        "light" -> false
        else -> isSystemInDarkTheme()
    }
    val extra = if (dark) Extra(Color(0xFF121A2B), Color(0xFF1A2438), Color(0xFF243047), Color(0xFF94A3B8), Color(0xFFCBD5E1), true)
    else Extra(Color.White, Color(0xFFEEF1F6), Color(0xFFE5E9F2), Color(0xFF64748B), Color(0xFF334155), false)
    MaterialTheme(colorScheme = if (dark) Dark else Light, typography = PistonType, shapes = PistonShapes) {
        // برنامه همیشه راست‌به‌چپ است، حتی اگر زبان گوشی انگلیسی باشد
        CompositionLocalProvider(LocalLayoutDirection provides LayoutDirection.Rtl, LocalExtra provides extra) {
            content()
        }
    }
}
