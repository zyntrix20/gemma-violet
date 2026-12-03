package com.serwxl.schedule9z

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import androidx.annotation.StringRes
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/** Colors actually used to draw the widget. */
data class WidgetStyle(
    val textPrimary: Int,
    val textSecondary: Int,
    val textMuted: Int,
    /** Current lesson, progress bar, labels. */
    val accent: Int,
    /** Card fill, opaque RGB + separate alpha (RemoteViews can only tint, then fade). */
    val cardColor: Int,
    val cardAlpha: Int,
    val cardStrokeColor: Int,
    val cardStrokeAlpha: Int,
    val progressTrack: Int,
    val isLightBackground: Boolean
)

enum class WidgetThemePreset(
    val idKey: String,
    @StringRes val labelRes: Int,
    val bgTop: Int,
    val bgBottom: Int,
    val stroke: Int,
    /** Soft accent glow in the corner of the background; 0 = none. */
    val glowAlpha: Int,
    val style: WidgetStyle
) {
    MONO_DARK(
        "mono_dark", R.string.theme_mono_dark,
        c("#1D1D21"), c("#0A0A0C"), c("#3A3A40"), 0x18,
        dark(accent = c("#FAFAFA"), card = c("#2A2A2F"), cardStroke = c("#FFFFFF"))
    ),
    MONO_LIGHT(
        "mono_light", R.string.theme_mono_light,
        c("#FFFFFF"), c("#E7E7EB"), c("#D4D4D8"), 0,
        light(accent = c("#18181B"), card = c("#F4F4F5"), cardStroke = c("#000000"))
    ),
    AMOLED_PURE(
        "amoled_pure", R.string.theme_amoled,
        c("#000000"), c("#000000"), c("#26262A"), 0,
        dark(accent = c("#FFFFFF"), card = c("#121214"), cardStroke = c("#FFFFFF"))
    ),
    GRAPHITE_SLATE(
        "graphite_slate", R.string.theme_graphite,
        c("#252930"), c("#0E1013"), c("#424854"), 0x20,
        dark(accent = c("#A5B4FC"), card = c("#2D323B"), cardStroke = c("#CBD5E1"))
    ),
    AMETHYST(
        "amethyst", R.string.theme_amethyst,
        c("#2E2152"), c("#110C21"), c("#4C3D7A"), 0x38,
        dark(accent = c("#D8B4FE"), card = c("#3A2C66"), cardStroke = c("#E9D5FF"))
    ),
    OCEAN(
        "ocean", R.string.theme_ocean,
        c("#0F3144"), c("#06121A"), c("#1F4E66"), 0x30,
        dark(accent = c("#67E8F9"), card = c("#16405A"), cardStroke = c("#A5F3FC"))
    );

    companion object {
        fun fromKey(key: String?): WidgetThemePreset =
            entries.firstOrNull { it.idKey == key } ?: MONO_DARK
    }
}

private fun c(hex: String) = Color.parseColor(hex)

private fun withAlpha(color: Int, alpha: Int) = (color and 0x00FFFFFF) or (alpha.coerceIn(0, 255) shl 24)

private fun dark(accent: Int, card: Int, cardStroke: Int) = WidgetStyle(
    textPrimary = c("#FAFAFA"),
    textSecondary = withAlpha(c("#FFFFFF"), 0xD0),
    textMuted = withAlpha(c("#FFFFFF"), 0x70),
    accent = accent,
    cardColor = card, cardAlpha = 0xFF,
    cardStrokeColor = cardStroke, cardStrokeAlpha = 0x22,
    progressTrack = withAlpha(c("#FFFFFF"), 0x26),
    isLightBackground = false
)

private fun light(accent: Int, card: Int, cardStroke: Int) = WidgetStyle(
    textPrimary = c("#0A0A0B"),
    textSecondary = withAlpha(c("#0A0A0B"), 0xC0),
    textMuted = withAlpha(c("#0A0A0B"), 0x70),
    accent = accent,
    cardColor = card, cardAlpha = 0xFF,
    cardStrokeColor = cardStroke, cardStrokeAlpha = 0x18,
    progressTrack = withAlpha(c("#000000"), 0x1A),
    isLightBackground = true
)

object AutoPalette {

    /**
     * Makes a picture background readable and picks the widget colors for it.
     *
     * 1. Measures the picture where it is hardest for text (its brightest 10 % for white text,
     *    darkest 10 % for dark text) and chooses the text color that needs less help.
     * 2. If even that is not readable, draws an extra darkening (or lightening) layer onto
     *    [content] — exactly as much as needed, on top of the user's own dimming.
     * 3. Card, accent, secondary and muted text are then tuned to keep a minimum contrast on
     *    both the picture and the card; the accent keeps the picture's dominant hue.
     *
     * [content] must be a mutable bitmap of the (already user-dimmed) picture.
     */
    fun forPicture(content: Bitmap): WidgetStyle {
        val small = Bitmap.createScaledBitmap(content, 32, 32, true)
        val pixels = IntArray(32 * 32)
        small.getPixels(pixels, 0, 32, 0, 0, 32, 32)
        if (small !== content) small.recycle()

        // ---- dominant hue (for accent and card tint)
        val bucketWeight = DoubleArray(24)
        val bucketSat = DoubleArray(24)
        val bucketHueSin = DoubleArray(24)
        val bucketHueCos = DoubleArray(24)
        val hsv = FloatArray(3)
        var chroma = 0.0
        var count = 0
        for (p in pixels) {
            if (Color.alpha(p) < 128) continue
            count++
            Color.colorToHSV(p, hsv)
            val sv = hsv[1].toDouble()
            val v = hsv[2].toDouble()
            if (v < 0.12) continue
            val w = sv * v
            chroma += w
            val b = ((hsv[0] / 15f).toInt()).coerceIn(0, 23)
            val rad = Math.toRadians(hsv[0].toDouble())
            bucketWeight[b] += w
            bucketSat[b] += sv * w
            bucketHueSin[b] += kotlin.math.sin(rad) * w
            bucketHueCos[b] += kotlin.math.cos(rad) * w
        }
        if (count == 0) return WidgetThemePreset.MONO_DARK.style
        var best = 0
        var bestW = -1.0
        for (i in 0 until 24) {
            val w = bucketWeight[i] + 0.5 * (bucketWeight[(i + 23) % 24] + bucketWeight[(i + 1) % 24])
            if (w > bestW) { bestW = w; best = i }
        }
        val colorful = chroma / count > 0.06 && bucketWeight[best] > 0
        val hue = if (colorful) {
            val deg = Math.toDegrees(kotlin.math.atan2(bucketHueSin[best], bucketHueCos[best]))
            ((deg + 360) % 360).toFloat()
        } else 0f
        val sat = if (colorful) (bucketSat[best] / bucketWeight[best]).toFloat() else 0f

        // ---- readability
        val plan = Readability.plan(pixels)
        if (Color.alpha(plan.scrim) > 0) Canvas(content).drawColor(plan.scrim)
        val worst = plan.worstBg

        return if (plan.lightText) {
            val text = Readability.WHITE
            val card = if (colorful) Color.HSVToColor(floatArrayOf(hue, min(sat, 0.55f), 0.16f)) else c("#141416")
            val cardAlpha = Readability.cardAlphaFor(card, text, worst, Readability.TEXT_CONTRAST, 0x8C)
            val bgs = listOf(worst, Readability.over(card, cardAlpha, worst))
            val accent0 = if (colorful) Color.HSVToColor(floatArrayOf(hue, sat.coerceIn(0.35f, 0.6f), 1f)) else text
            WidgetStyle(
                textPrimary = text,
                textSecondary = withAlpha(text, Readability.alphaFor(text, bgs, Readability.SECONDARY_CONTRAST, 0xC8)),
                textMuted = withAlpha(text, Readability.alphaFor(text, bgs, Readability.MUTED_CONTRAST, 0x80)),
                accent = Readability.fixAccent(accent0, bgs, lightText = true),
                cardColor = card, cardAlpha = cardAlpha,
                cardStrokeColor = c("#FFFFFF"), cardStrokeAlpha = 0x30,
                progressTrack = withAlpha(c("#FFFFFF"), 0x38),
                isLightBackground = false
            )
        } else {
            val text = Readability.INK
            val card = if (colorful) Color.HSVToColor(floatArrayOf(hue, min(sat * 0.18f, 0.12f), 1f)) else c("#FFFFFF")
            val cardAlpha = Readability.cardAlphaFor(card, text, worst, Readability.TEXT_CONTRAST, 0xA6)
            val bgs = listOf(worst, Readability.over(card, cardAlpha, worst))
            val accent0 = if (colorful) {
                Color.HSVToColor(floatArrayOf(hue, max(sat, 0.6f).coerceAtMost(0.9f), 0.42f))
            } else c("#111113")
            WidgetStyle(
                textPrimary = text,
                textSecondary = withAlpha(text, Readability.alphaFor(text, bgs, Readability.SECONDARY_CONTRAST, 0xD0)),
                textMuted = withAlpha(text, Readability.alphaFor(text, bgs, Readability.MUTED_CONTRAST, 0x80)),
                accent = Readability.fixAccent(accent0, bgs, lightText = false),
                cardColor = card, cardAlpha = cardAlpha,
                cardStrokeColor = c("#000000"), cardStrokeAlpha = 0x1E,
                progressTrack = withAlpha(c("#000000"), 0x26),
                isLightBackground = true
            )
        }
    }

    /** Used by tests / debugging: hue distance in degrees. */
    internal fun hueDistance(a: Float, b: Float): Float {
        val d = abs(a - b) % 360f
        return if (d > 180f) 360f - d else d
    }
}
