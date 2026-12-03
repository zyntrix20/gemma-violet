package com.serwxl.schedule9z

import kotlin.math.pow

/**
 * Contrast math for text on a user picture (pure Kotlin, no Android: unit-testable).
 *
 * Colors are ARGB ints. Contrast is the WCAG ratio (1..21): 4.5 is the usual minimum for small
 * text, 3 for large text and secondary details.
 *
 * Text is checked against the bright end of the picture for light text (and the dark end for
 * dark text) — not the average — so a sky or a white wall behind a few letters still counts.
 */
object Readability {
    /** Main and list text. A bit above 4.5 so the translucent variants still pass. */
    const val TEXT_CONTRAST = 5.0
    const val SECONDARY_CONTRAST = 4.5
    /** Times, finished lessons, footer, accent. */
    const val MUTED_CONTRAST = 3.0

    /** Share of the picture that may stay above the limit (tiny highlights, stars, reflections). */
    private const val TOLERATED_SHARE = 0.10
    private const val MAX_SCRIM = 0.85

    const val WHITE = 0xFFFFFFFF.toInt()
    const val INK = 0xFF0A0A0B.toInt()
    private const val BLACK = 0xFF000000.toInt()

    private fun r(c: Int) = (c shr 16) and 0xFF
    private fun g(c: Int) = (c shr 8) and 0xFF
    private fun b(c: Int) = c and 0xFF
    private fun a(c: Int) = (c ushr 24) and 0xFF
    fun rgb(r: Int, g: Int, b: Int) = (0xFF shl 24) or (r.coerceIn(0, 255) shl 16) or (g.coerceIn(0, 255) shl 8) or b.coerceIn(0, 255)

    /** Relative luminance 0..1 (WCAG). */
    fun luminance(c: Int): Double {
        fun ch(v: Int): Double {
            val s = v / 255.0
            return if (s <= 0.03928) s / 12.92 else ((s + 0.055) / 1.055).pow(2.4)
        }
        return 0.2126 * ch(r(c)) + 0.7152 * ch(g(c)) + 0.0722 * ch(b(c))
    }

    fun contrast(c1: Int, c2: Int): Double {
        val l1 = luminance(c1)
        val l2 = luminance(c2)
        return (maxOf(l1, l2) + 0.05) / (minOf(l1, l2) + 0.05)
    }

    /** [c1] mixed with [c2]: t = 0 → c1, t = 1 → c2 (what a scrim of c2 with alpha t does). */
    fun mix(c1: Int, c2: Int, t: Double): Int {
        val k = t.coerceIn(0.0, 1.0)
        return rgb(
            (r(c1) + (r(c2) - r(c1)) * k).toInt(),
            (g(c1) + (g(c2) - g(c1)) * k).toInt(),
            (b(c1) + (b(c2) - b(c1)) * k).toInt()
        )
    }

    /** [fg] with [alpha] (0..255) drawn over an opaque [bg]. */
    fun over(fg: Int, alpha: Int, bg: Int): Int = mix(bg, fg, alpha / 255.0)

    fun withAlpha(c: Int, alpha: Int) = (c and 0x00FFFFFF) or (alpha.coerceIn(0, 255) shl 24)

    /**
     * How to make text readable on a picture.
     * @param lightText white text (else near-black)
     * @param scrim extra layer to draw over the whole picture (transparent when not needed)
     * @param worstBg the hardest background color for the text after the scrim
     */
    data class Plan(val lightText: Boolean, val scrim: Int, val worstBg: Int)

    /** The pixel at [quantile] of brightness (0 = darkest, 1 = brightest). */
    private fun atQuantile(pixels: List<Int>, quantile: Double): Int {
        val sorted = pixels.sortedBy { luminance(it) }
        return sorted[((sorted.size - 1) * quantile).toInt().coerceIn(0, sorted.size - 1)]
    }

    /** Smallest scrim (0..MAX) of [scrimColor] that gives [text] enough contrast on [worst]. */
    private fun scrimNeeded(worst: Int, text: Int, scrimColor: Int): Double {
        var t = 0.0
        while (t < MAX_SCRIM && contrast(text, mix(worst, scrimColor, t)) < TEXT_CONTRAST) t += 0.02
        return t.coerceAtMost(MAX_SCRIM)
    }

    /** [pixels]: opaque samples of the (already user-dimmed) picture; transparent ones are ignored. */
    fun plan(pixels: IntArray): Plan {
        val opaque = pixels.filter { a(it) >= 128 }.map { it or (0xFF shl 24) }
        if (opaque.isEmpty()) return Plan(true, 0, BLACK)
        val brightest = atQuantile(opaque, 1 - TOLERATED_SHARE) // white text fears these
        val darkest = atQuantile(opaque, TOLERATED_SHARE) // dark text fears these
        val forLight = scrimNeeded(brightest, WHITE, BLACK)
        val forDark = scrimNeeded(darkest, INK, WHITE)
        // Prefer white text (the widget's usual look) unless dark text needs clearly less help.
        return if (forLight <= forDark + 0.10) {
            Plan(true, withAlpha(BLACK, (forLight * 255).toInt()), mix(brightest, BLACK, forLight))
        } else {
            Plan(false, withAlpha(WHITE, (forDark * 255).toInt()), mix(darkest, WHITE, forDark))
        }
    }

    /** Smallest alpha (at least [min]) at which [text] keeps [target] contrast on every one of [bgs]. */
    fun alphaFor(text: Int, bgs: List<Int>, target: Double, min: Int): Int {
        var alpha = min
        while (alpha < 255 && bgs.any { contrast(over(text, alpha, it), it) < target }) alpha += 5
        return alpha.coerceAtMost(255)
    }

    /**
     * Keeps the hue of [accent] but moves it towards white (light text) or black (dark text)
     * until it stands out on all [bgs].
     */
    fun fixAccent(accent: Int, bgs: List<Int>, lightText: Boolean, target: Double = MUTED_CONTRAST): Int {
        val toward = if (lightText) WHITE else BLACK
        var t = 0.0
        var c = accent
        while (t < 1.0 && bgs.any { contrast(c, it) < target }) {
            t += 0.05
            c = mix(accent, toward, t)
        }
        return c
    }

    /** Lowest card alpha (at least [min]) so [text] on the card has [target] contrast over [worstBg]. */
    fun cardAlphaFor(card: Int, text: Int, worstBg: Int, target: Double, min: Int): Int {
        var alpha = min
        while (alpha < 0xF0 && contrast(text, over(card, alpha, worstBg)) < target) alpha += 8
        return alpha.coerceAtMost(0xF0)
    }
}
