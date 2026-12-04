package com.serwxl.schedule9z

import android.Manifest
import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId

/**
 * Morning summary: "Сегодня 6 уроков — первый Физика в 08:00".
 * Off by default; the user turns it on and picks the time in the app.
 * Comes only on school days and only before the first lesson.
 */
object MorningNotifier {
    private const val PREFS = "schedule9z_widget_prefs"
    private const val KEY_ENABLED = "morning_enabled"
    private const val KEY_MINUTES = "morning_minutes"
    private const val DEFAULT_MINUTES = 7 * 60

    const val ACTION_MORNING = "com.serwxl.schedule9z.ACTION_MORNING"
    private const val CHANNEL = "morning"
    private const val NOTIFICATION_ID = 7
    private const val REQUEST_CODE = 700

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun isEnabled(context: Context): Boolean = prefs(context).getBoolean(KEY_ENABLED, false)

    fun time(context: Context): LocalTime {
        val m = prefs(context).getInt(KEY_MINUTES, DEFAULT_MINUTES).coerceIn(0, 24 * 60 - 1)
        return LocalTime.of(m / 60, m % 60)
    }

    fun setEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_ENABLED, enabled).apply()
        reschedule(context)
    }

    fun setTime(context: Context, t: LocalTime) {
        prefs(context).edit().putInt(KEY_MINUTES, t.hour * 60 + t.minute).apply()
        reschedule(context)
    }

    /** Android 13+ asks the user for notifications; older versions allow them by default. */
    fun hasPermission(context: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

    private fun pendingIntent(context: Context): PendingIntent = PendingIntent.getBroadcast(
        context,
        REQUEST_CODE,
        Intent(context, MorningReceiver::class.java).setAction(ACTION_MORNING),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
    )

    /** Plans the next summary (or cancels it when turned off). Safe to call any time. */
    fun reschedule(context: Context) {
        val am = context.getSystemService(AlarmManager::class.java) ?: return
        val pi = pendingIntent(context)
        if (!isEnabled(context)) {
            am.cancel(pi)
            return
        }
        val zone = ZoneId.systemDefault()
        val now = LocalDateTime.now(zone)
        var at = now.toLocalDate().atTime(time(context))
        if (!at.isAfter(now)) at = at.plusDays(1)
        val triggerAt = at.atZone(zone).toInstant().toEpochMilli()
        try {
            if (ScheduleWidgetProvider.canTickExactly(context)) {
                am.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            } else {
                am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi)
            }
        } catch (_: SecurityException) {
            am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, triggerAt, pi)
        }
    }

    /** Posts today's summary if today is a school day and lessons have not started yet. */
    fun showIfSchoolDay(context: Context) {
        if (!isEnabled(context) || !hasPermission(context)) return
        val now = LocalDateTime.now()
        val lessons = Schedule.lessonsFor(now.toLocalDate())
        if (lessons.isEmpty()) return
        val first = lessons.first()
        if (!now.toLocalTime().isBefore(first.start)) return

        val localized = AppLanguage.localized(context) // also picks Texts.current
        val nm = context.getSystemService(NotificationManager::class.java) ?: return
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL, localized.getString(R.string.morning_channel), NotificationManager.IMPORTANCE_DEFAULT)
        )
        val open = PendingIntent.getActivity(
            context,
            REQUEST_CODE,
            Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val t = Texts.current
        val fmt = Schedule.timeFormat
        val text = t.morningText(first.title, first.start.format(fmt), lessons.last().end.format(fmt))
        val n = Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_bell)
            .setColor(0xFF7C5CFF.toInt())
            .setContentTitle(t.morningTitle(lessons.size))
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setCategory(Notification.CATEGORY_REMINDER)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        try {
            nm.notify(NOTIFICATION_ID, n)
        } catch (_: SecurityException) {
            // Permission was taken away between the check and now: nothing to show.
        }
    }
}

/** Fires the morning summary and keeps the daily alarm planned (also after reboot / time change). */
class MorningReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == MorningNotifier.ACTION_MORNING) MorningNotifier.showIfSchoolDay(context)
        MorningNotifier.reschedule(context)
    }
}
