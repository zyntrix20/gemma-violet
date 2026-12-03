package com.serwxl.schedule9z

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.media.ExifInterface
import android.net.Uri
import android.os.Build
import java.io.File
import java.io.FileOutputStream
import kotlin.math.max
import kotlin.math.roundToInt

/** Everything the user can change on the settings screen. */
data class WidgetSettings(
    val theme: WidgetThemePreset,
    /** File name of the selected picture inside [BackgroundStore], or null for the theme background. */
    val backgroundId: String?,
    /** Darkening of the picture, 0..90 %. Text/card/accent colors are always picked from the picture. */
    val dimPercent: Int,
    /** Live mm:ss countdown (ticks every second on the home screen) instead of "21 мин". */
    val showSeconds: Boolean
)

object SettingsStore {
    private const val PREFS_NAME = "schedule9z_widget_prefs"
    private const val KEY_THEME = "widget_theme_preset"
    private const val KEY_BACKGROUND = "background_id"
    private const val KEY_DIM = "background_dim"
    /** Old switch, removed: the palette is always picked from the picture. Deleted on save. */
    private const val LEGACY_KEY_AUTO_PALETTE = "auto_palette"
    private const val KEY_SECONDS = "show_seconds"

    // Old version (single picture)
    private const val LEGACY_KEY_CUSTOM_BG = "custom_bg_enabled"
    private const val LEGACY_FILE = "widget_custom_bg.jpg"

    const val DEFAULT_DIM = 35

    private fun prefs(context: Context) =
        context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun load(context: Context): WidgetSettings {
        migrateLegacy(context)
        BackgroundStore.removeLeftoverVideos(context)
        val p = prefs(context)
        val bgId = p.getString(KEY_BACKGROUND, null)?.takeIf { BackgroundStore.exists(context, it) }
        return WidgetSettings(
            theme = WidgetThemePreset.fromKey(p.getString(KEY_THEME, null)),
            backgroundId = bgId,
            dimPercent = p.getInt(KEY_DIM, DEFAULT_DIM).coerceIn(0, 90),
            showSeconds = p.getBoolean(KEY_SECONDS, true)
        )
    }

    fun save(context: Context, s: WidgetSettings) {
        prefs(context).edit()
            .putString(KEY_THEME, s.theme.idKey)
            .putString(KEY_BACKGROUND, s.backgroundId)
            .putInt(KEY_DIM, s.dimPercent.coerceIn(0, 90))
            .remove(LEGACY_KEY_AUTO_PALETTE)
            .putBoolean(KEY_SECONDS, s.showSeconds)
            .apply()
    }

    /** Moves the picture of the previous app version into the gallery. */
    private fun migrateLegacy(context: Context) {
        val p = prefs(context)
        if (!p.contains(LEGACY_KEY_CUSTOM_BG)) return
        val enabled = p.getBoolean(LEGACY_KEY_CUSTOM_BG, false)
        val old = File(context.filesDir, LEGACY_FILE)
        val editor = p.edit().remove(LEGACY_KEY_CUSTOM_BG)
        if (enabled && old.exists()) {
            val id = BackgroundStore.newId()
            if (old.renameTo(BackgroundStore.file(context, id))) editor.putString(KEY_BACKGROUND, id)
        } else {
            old.delete()
        }
        editor.apply()
    }
}

/** User pictures for the widget background, stored in files/backgrounds/. */
object BackgroundStore {
    const val MAX_COUNT = 12

    /** Longest side of a stored picture: enough for any widget, small enough to stay fast. */
    private const val STORED_MAX_SIDE = 1280

    private fun dir(context: Context): File =
        File(context.filesDir, "backgrounds").apply { mkdirs() }

    fun newId(): String = "bg_${System.currentTimeMillis()}.jpg"

    /**
     * Video backgrounds were removed: deletes their frame folders ("vid_…", ".vid_….tmp")
     * left by a build that had them. A selected video id then simply falls back to the theme.
     */
    fun removeLeftoverVideos(context: Context) {
        dir(context).listFiles { f -> f.isDirectory && (f.name.startsWith("vid_") || f.name.startsWith(".vid_")) }
            ?.forEach { it.deleteRecursively() }
    }

    fun file(context: Context, id: String): File = File(dir(context), id)

    fun exists(context: Context, id: String): Boolean =
        !id.contains('/') && file(context, id).isFile

    /** Newest first. */
    fun list(context: Context): List<String> =
        dir(context).listFiles { f -> f.isFile && f.name.endsWith(".jpg") }
            .orEmpty()
            .sortedByDescending { it.lastModified() }
            .map { it.name }

    fun delete(context: Context, id: String) {
        if (exists(context, id)) file(context, id).delete()
        WidgetRenderer.clearCaches()
    }

    /**
     * Copies a picture into the gallery: downsampled, rotation applied.
     * Heavy: call off the main thread. Returns the new id or null.
     */
    fun add(context: Context, uri: Uri): String? {
        return try {
            val bitmap = decodeScaled(context, uri) ?: return null

            // Keep the gallery bounded: drop the oldest pictures.
            list(context).drop(MAX_COUNT - 1).forEach { file(context, it).delete() }

            val id = newId()
            val tmp = File(dir(context), "$id.tmp")
            val written = FileOutputStream(tmp).use { bitmap.compress(Bitmap.CompressFormat.JPEG, 90, it) }
            bitmap.recycle()
            if (!written) {
                tmp.delete()
                return null
            }
            if (!tmp.renameTo(file(context, id))) {
                tmp.copyTo(file(context, id), overwrite = true)
                tmp.delete()
            }
            id
        } catch (_: Throwable) {
            null
        }
    }

    /** Decodes the picture with its long side at most [STORED_MAX_SIDE], correctly rotated. */
    private fun decodeScaled(context: Context, uri: Uri): Bitmap? {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            // ImageDecoder applies EXIF rotation itself and also reads HEIC/WebP/AVIF photos.
            try {
                val source = ImageDecoder.createSource(context.contentResolver, uri)
                return ImageDecoder.decodeBitmap(source) { decoder, info, _ ->
                    val w = info.size.width
                    val h = info.size.height
                    val longSide = max(w, h)
                    if (longSide > STORED_MAX_SIDE) {
                        val k = STORED_MAX_SIDE.toFloat() / longSide
                        decoder.setTargetSize((w * k).roundToInt().coerceAtLeast(1), (h * k).roundToInt().coerceAtLeast(1))
                    }
                    // Software bitmap: it is compressed and drawn on a Canvas later.
                    decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                }
            } catch (_: Throwable) {
                // Fall through to BitmapFactory.
            }
        }
        return decodeWithBitmapFactory(context, uri)
    }

    private fun decodeWithBitmapFactory(context: Context, uri: Uri): Bitmap? {
        val resolver = context.contentResolver

        // Note: with inJustDecodeBounds decodeStream() always returns null — only the sizes are filled in.
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        resolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null

        var sample = 1
        while (max(bounds.outWidth, bounds.outHeight) / (sample * 2) >= STORED_MAX_SIDE) sample *= 2
        var bitmap = resolver.openInputStream(uri)?.use {
            BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample })
        } ?: return null

        val rotation = try {
            resolver.openInputStream(uri)?.use { stream ->
                when (ExifInterface(stream).getAttributeInt(
                    ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL
                )) {
                    ExifInterface.ORIENTATION_ROTATE_90 -> 90f
                    ExifInterface.ORIENTATION_ROTATE_180 -> 180f
                    ExifInterface.ORIENTATION_ROTATE_270 -> 270f
                    else -> 0f
                }
            } ?: 0f
        } catch (_: Exception) {
            0f
        }

        val longSide = max(bitmap.width, bitmap.height)
        val scale = if (longSide > STORED_MAX_SIDE) STORED_MAX_SIDE.toFloat() / longSide else 1f
        if (rotation != 0f || scale != 1f) {
            val m = Matrix().apply { postScale(scale, scale); postRotate(rotation) }
            val t = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, m, true)
            if (t !== bitmap) bitmap.recycle()
            bitmap = t
        }
        return bitmap
    }

    /** Small preview for the gallery strip. */
    fun loadThumbnail(context: Context, id: String, targetPx: Int): Bitmap? = try {
        val path = file(context, id).absolutePath
        val b = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(path, b)
        var sample = 1
        while (minOf(b.outWidth, b.outHeight) / (sample * 2) >= targetPx) sample *= 2
        BitmapFactory.decodeFile(path, BitmapFactory.Options().apply { inSampleSize = sample })
    } catch (_: Throwable) {
        null
    }
}
