package com.serwxl.schedule9z

import android.app.AlarmManager
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.os.Build
import android.os.Bundle
import java.time.LocalDateTime
import java.time.ZoneId

class ScheduleWidgetProvider : AppWidgetProvider() {

    override fun onEnabled(context: Context) {
        super.onEnabled(context)
        updateAllWidgets(context)
    }

    override fun onDisabled(context: Context) {
        super.onDisabled(context)
        cancelTick(context)
    }

    override fun onDeleted(context: Context, appWidgetIds: IntArray) {
        super.onDeleted(context, appWidgetIds)
        for (id in appWidgetIds) EventTransitions.forget(context, id.toString())
    }

    override fun onUpdate(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetIds: IntArray
    ) {
        for (id in appWidgetIds) {
            updateSingleWidget(context, appWidgetManager, id)
        }
        scheduleNextTick(context)
    }

    override fun onAppWidgetOptionsChanged(
        context: Context,
        appWidgetManager: AppWidgetManager,
        appWidgetId: Int,
        newOptions: Bundle
    ) {
        // Widget was resized: re-crop the picture and recount visible lessons.
        updateSingleWidget(context, appWidgetManager, appWidgetId)
    }

    override fun onReceive(context: Context, intent: Intent) {
        // super handles APPWIDGET_UPDATE / ENABLED / DISABLED / OPTIONS_CHANGED itself.
        super.onReceive(context, intent)
        when (intent.action) {
            ACTION_MINUTE_TICK,
            Intent.ACTION_BOOT_COMPLETED,
            Intent.ACTION_MY_PACKAGE_REPLACED,
            Intent.ACTION_TIME_CHANGED,
            Intent.ACTION_TIMEZONE_CHANGED,
            Intent.ACTION_DATE_CHANGED,
            Intent.ACTION_LOCALE_CHANGED,
            ACTION_EXACT_ALARM_PERMISSION_CHANGED -> updateAllWidgets(context)
            // The app language was changed in system settings (Android 13+).
            ACTION_APPLICATION_LOCALE_CHANGED -> {
                AppLanguage.syncOnStart(context)
                updateAllWidgets(context)
            }
        }
    }

    companion object {
        const val ACTION_MINUTE_TICK = "com.serwxl.schedule9z.ACTION_MINUTE_TICK"
        private const val ACTION_EXACT_ALARM_PERMISSION_CHANGED =
            "android.app.action.SCHEDULE_EXACT_ALARM_PERMISSION_STATE_CHANGED"
        private const val ACTION_APPLICATION_LOCALE_CHANGED = "android.intent.action.APPLICATION_LOCALE_CHANGED"
        private const val TICK_REQUEST_CODE = 999

        private const val DEFAULT_WIDTH_DP = 300
        private const val DEFAULT_HEIGHT_DP = 170

        /** Redraws every placed widget and plans the next refresh. Safe to call from anywhere. */
        fun updateAllWidgets(context: Context) {
            val manager = AppWidgetManager.getInstance(context) ?: return
            val ids = widgetIds(context, manager)
            for (id in ids) {
                updateSingleWidget(context, manager, id)
            }
            if (ids.isNotEmpty()) scheduleNextTick(context) else cancelTick(context)
        }

        fun hasWidgets(context: Context): Boolean {
            val manager = AppWidgetManager.getInstance(context) ?: return false
            return widgetIds(context, manager).isNotEmpty()
        }

        fun canTickExactly(context: Context): Boolean {
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return true
            val am = context.getSystemService(AlarmManager::class.java) ?: return false
            return am.canScheduleExactAlarms()
        }

        private fun widgetIds(context: Context, manager: AppWidgetManager): IntArray =
            manager.getAppWidgetIds(ComponentName(context, ScheduleWidgetProvider::class.java))

        private fun tickPendingIntent(context: Context): PendingIntent {
            val intent = Intent(context, ScheduleWidgetProvider::class.java).setAction(ACTION_MINUTE_TICK)
            return PendingIntent.getBroadcast(
                context,
                TICK_REQUEST_CODE,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
        }

        /**
         * In the morning, during lessons and breaks the widget shows a countdown, so it refreshes at
         * the start of every minute. After the last lesson / on days off it already shows the next
         * school day, which only changes at midnight.
         *
         * RTC (not RTC_WAKEUP) is used on purpose: the alarm never wakes a sleeping phone,
         * it fires as soon as the screen turns on — exactly when the widget becomes visible.
         */
        private fun scheduleNextTick(context: Context) {
            val am = context.getSystemService(AlarmManager::class.java) ?: return
            val zone = ZoneId.systemDefault()
            val now = LocalDateTime.now(zone)
            val next: LocalDateTime =
                if (Schedule.needsMinuteUpdates(now.toLocalDate(), now.toLocalTime())) {
                    now.withSecond(0).withNano(0).plusMinutes(1)
                } else {
                    now.toLocalDate().plusDays(1).atStartOfDay().plusSeconds(1)
                }
            val triggerAt = next.atZone(zone).toInstant().toEpochMilli() + 200

            val pi = tickPendingIntent(context)
            try {
                if (canTickExactly(context)) {
                    am.setExact(AlarmManager.RTC, triggerAt, pi)
                } else {
                    am.set(AlarmManager.RTC, triggerAt, pi)
                }
            } catch (_: SecurityException) {
                am.set(AlarmManager.RTC, triggerAt, pi)
            }
        }

        private fun cancelTick(context: Context) {
            context.getSystemService(AlarmManager::class.java)?.cancel(tickPendingIntent(context))
        }

        /** Widget size in dp for the current orientation. */
        private fun widgetSizeDp(context: Context, manager: AppWidgetManager, id: Int): Pair<Int, Int> {
            val o = manager.getAppWidgetOptions(id)
            val portrait = context.resources.configuration.orientation != Configuration.ORIENTATION_LANDSCAPE
            val w = o.getInt(
                if (portrait) AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH else AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH
            )
            val h = o.getInt(
                if (portrait) AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT else AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT
            )
            return Pair(
                if (w > 0) w else DEFAULT_WIDTH_DP,
                if (h > 0) h else DEFAULT_HEIGHT_DP
            )
        }

        private fun updateSingleWidget(context: Context, manager: AppWidgetManager, id: Int) {
            val (widthDp, heightDp) = widgetSizeDp(context, manager, id)
            // Tap on the widget opens the settings screen.
            val openApp = PendingIntent.getActivity(
                context,
                0,
                Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            // Texts in the chosen interface language (also for widgets updated in the background).
            val localized = AppLanguage.localized(context)
            val views = WidgetRenderer.build(
                localized, SettingsStore.load(context), widthDp, heightDp, openApp,
                transitionOwner = id.toString()
            )
            manager.updateAppWidget(id, views)
        }
    }
}
