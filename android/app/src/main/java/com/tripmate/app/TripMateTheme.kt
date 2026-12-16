package com.tripmate.app

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private val skyColors = lightColorScheme(
    primary = Color(0xFF0877AB), onPrimary = Color.White,
    primaryContainer = Color(0xFFE1F4FF), onPrimaryContainer = Color(0xFF064562),
    secondary = Color(0xFF426175), onSecondary = Color.White,
    secondaryContainer = Color(0xFFE8F3FA), onSecondaryContainer = Color(0xFF223F51),
    background = Color.White, onBackground = Color(0xFF182C39),
    surface = Color.White, onSurface = Color(0xFF182C39),
    surfaceVariant = Color(0xFFEDF5FA), onSurfaceVariant = Color(0xFF465F6F),
    surfaceContainerLow = Color(0xFFF7FBFE), surfaceContainer = Color(0xFFF0F7FB),
    surfaceContainerHigh = Color(0xFFEAF4FA), surfaceContainerHighest = Color(0xFFE2EFF6),
    outline = Color(0xFF718896), outlineVariant = Color(0xFFD9E7EF),
    error = Color(0xFF9A2639), errorContainer = Color(0xFFFFE8EA), onErrorContainer = Color(0xFF731525),
)

@Composable
internal fun TripMateTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = skyColors,
        typography = Typography(
            headlineLarge = TextStyle(fontSize = 36.sp, lineHeight = 44.sp, fontWeight = FontWeight.Bold),
            headlineMedium = TextStyle(fontSize = 30.sp, lineHeight = 39.sp, fontWeight = FontWeight.Bold),
            headlineSmall = TextStyle(fontSize = 25.sp, lineHeight = 34.sp, fontWeight = FontWeight.Bold),
            titleLarge = TextStyle(fontSize = 21.sp, lineHeight = 29.sp, fontWeight = FontWeight.SemiBold),
            titleMedium = TextStyle(fontSize = 17.sp, lineHeight = 25.sp, fontWeight = FontWeight.SemiBold),
            bodyLarge = TextStyle(fontSize = 17.sp, lineHeight = 26.sp),
            bodyMedium = TextStyle(fontSize = 15.sp, lineHeight = 23.sp),
            bodySmall = TextStyle(fontSize = 13.sp, lineHeight = 20.sp),
            labelLarge = TextStyle(fontSize = 14.sp, lineHeight = 21.sp, fontWeight = FontWeight.SemiBold),
            labelMedium = TextStyle(fontSize = 13.sp, lineHeight = 19.sp, fontWeight = FontWeight.Medium),
            labelSmall = TextStyle(fontSize = 12.sp, lineHeight = 18.sp, fontWeight = FontWeight.Medium),
        ),
        shapes = Shapes(
            extraSmall = RoundedCornerShape(8.dp), small = RoundedCornerShape(12.dp),
            medium = RoundedCornerShape(16.dp), large = RoundedCornerShape(22.dp),
            extraLarge = RoundedCornerShape(28.dp),
        ),
        content = content,
    )
}
