package com.serwxl.schedule9z

import android.app.LocaleManager
import android.content.Context
import android.content.res.Configuration
import android.content.res.Resources
import android.os.Build
import androidx.annotation.StringRes
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.os.LocaleListCompat
import java.util.Locale

/** Interface language: Russian or Kazakh. */
enum class AppLanguage(
    val key: String,
    @StringRes val labelRes: Int,
    /** Shown on the loading screen while the app switches to this language. */
    val switchingText: String
) {
    RUSSIAN("ru", R.string.lang_ru, "Меняем язык…"),
    KAZAKH("kk", R.string.lang_kk, "Тіл ауыстырылуда…");

    companion object {
        private const val PREFS = "schedule9z_widget_prefs"
        private const val KEY = "app_language"

        /** First launch (or the removed "like the phone" option): Kazakh on a Kazakh phone, else Russian. */
        private fun fromPhone(): AppLanguage {
            val sys = Resources.getSystem().configuration.locales.let { if (it.isEmpty) null else it[0] }
            return if (sys?.language == "kk") KAZAKH else RUSSIAN
        }

        fun load(context: Context): AppLanguage {
            val v = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(KEY, null)
            return entries.firstOrNull { it.key == v } ?: fromPhone()
        }

        fun save(context: Context, lang: AppLanguage) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(KEY, lang.key).apply()
        }

        /**
         * Picks the texts for the widget / schedule logic and returns [context] with the chosen
         * language for string resources. Call before drawing anything.
         */
        fun localized(context: Context): Context {
            val lang = load(context)
            Texts.current = Texts.of(lang.key)
            val config = Configuration(context.resources.configuration)
            config.setLocale(Locale(lang.key))
            return context.createConfigurationContext(config)
        }

        private fun locales(lang: AppLanguage): LocaleListCompat = LocaleListCompat.forLanguageTags(lang.key)

        /**
         * At app start (before any screen). Android 13+ keeps the per-app language itself and lets
         * the user change it in system settings ("App languages"), so the saved choice follows it
         * there; "System default" chosen there means: by the phone's language. On older Android
         * the saved choice is handed to AppCompat for the screens.
         */
        fun syncOnStart(context: Context) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                val tags = context.getSystemService(LocaleManager::class.java)?.applicationLocales?.toLanguageTags().orEmpty()
                val lang = when {
                    tags.startsWith("kk") -> KAZAKH
                    tags.startsWith("ru") -> RUSSIAN
                    else -> fromPhone()
                }
                save(context, lang)
            } else {
                save(context, load(context)) // turns a missing / old "system" value into a real one
                AppCompatDelegate.setApplicationLocales(locales(load(context)))
            }
            Texts.current = Texts.of(load(context).key)
        }

        /**
         * The user picked a language in the app. Returns true when AppCompat / Android will
         * recreate the screens in the new language by itself.
         */
        fun choose(context: Context, lang: AppLanguage): Boolean {
            save(context, lang)
            Texts.current = Texts.of(lang.key)
            val wanted = locales(lang)
            if (AppCompatDelegate.getApplicationLocales().toLanguageTags() == wanted.toLanguageTags()) return false
            AppCompatDelegate.setApplicationLocales(wanted)
            return true
        }
    }
}
