package com.violet.gemma.widget

import android.app.AlarmManager
import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.os.SystemClock
import android.util.SizeF
import android.view.View
import android.widget.RemoteViews
import com.violet.gemma.R
import com.violet.gemma.schedule.Kind
import com.violet.gemma.schedule.Status
import com.violet.gemma.schedule.Timetable
import com.violet.gemma.schedule.fmt
import com.violet.gemma.schedule.humanDuration
import com.violet.gemma.ui.ScheduleActivity
import java.time.LocalDateTime
import java.time.ZoneId

/**
 * Виджет «Уроки 9 Ж»: что идёт сейчас, живой отсчёт до звонка, прогресс урока,
 * следующий урок и (в большом размере) всё расписание дня.
 *
 * Часы (TextClock) и таймер (Chronometer) тикают сами, без обновлений виджета.
 * Остальное перерисовывается будильником раз в минуту во время уроков
 * и точно в момент звонка вне уроков.
 */
class LessonWidgetProvider : AppWidgetProvider() {

    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        updateAll(context)
    }

    override fun onAppWidgetOptionsChanged(
        context: Context, manager: AppWidgetManager, id: Int, newOptions: Bundle,
    ) {
        updateAll(context)
    }

    override fun onEnabled(context: Context) {
        updateAll(context)
    }

    override fun onDisabled(context: Context) {
        alarmManager(context).cancel(tickIntent(context))
    }

    override fun onReceive(context: Context, intent: Intent) {
        super.onReceive(context, intent)
        when (intent.action) {
            ACTION_TICK,
            Intent.ACTION_TIME_CHANGED,
            Intent.ACTION_TIMEZONE_CHANGED,
            Intent.ACTION_DATE_CHANGED,
            Intent.ACTION_MY_PACKAGE_REPLACED -> updateAll(context)
        }
    }

    companion object {
        private const val ACTION_TICK = "com.violet.gemma.widget.TICK"

        private val ROWS = intArrayOf(R.id.row1, R.id.row2, R.id.row3, R.id.row4, R.id.row5, R.id.row6, R.id.row7, R.id.row8)
        private val ROW_NUM = intArrayOf(R.id.row1_num, R.id.row2_num, R.id.row3_num, R.id.row4_num, R.id.row5_num, R.id.row6_num, R.id.row7_num, R.id.row8_num)
        private val ROW_TIME = intArrayOf(R.id.row1_time, R.id.row2_time, R.id.row3_time, R.id.row4_time, R.id.row5_time, R.id.row6_time, R.id.row7_time, R.id.row8_time)
        private val ROW_SUBJ = intArrayOf(R.id.row1_subj, R.id.row2_subj, R.id.row3_subj, R.id.row4_subj, R.id.row5_subj, R.id.row6_subj, R.id.row7_subj, R.id.row8_subj)
        private val ROW_MARK = intArrayOf(R.id.row1_mark, R.id.row2_mark, R.id.row3_mark, R.id.row4_mark, R.id.row5_mark, R.id.row6_mark, R.id.row7_mark, R.id.row8_mark)

        private const val WHITE = 0xFFFFFFFF.toInt()
        private const val TEXT = 0xFFF3F4F6.toInt()
        private const val MUTED = 0xFFB4ADC4.toInt()
        private const val FAINT = 0xFF6F6684.toInt()
        private const val GREEN = 0xFF4ADE80.toInt()
        private const val AMBER = 0xFFFBBF24.toInt()
        private const val BLUE = 0xFF60A5FA.toInt()
        private const val MAGENTA = 0xFFC084FC.toInt()

        /** Перерисовать все экземпляры виджета и запланировать следующее обновление. */
        fun updateAll(context: Context) {
            val manager = AppWidgetManager.getInstance(context)
            val ids = manager.getAppWidgetIds(ComponentName(context, LessonWidgetProvider::class.java))
            if (ids.isEmpty()) return
            val status = Timetable.status(LocalDateTime.now())
            for (id in ids) {
                manager.updateAppWidget(id, buildViews(context, manager, id, status))
            }
            scheduleNext(context, status)
        }

        private fun buildViews(context: Context, manager: AppWidgetManager, id: Int, s: Status): RemoteViews {
            return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                RemoteViews(
                    mapOf(
                        SizeF(100f, 80f) to render(context, R.layout.widget_lesson_small, s),
                        SizeF(230f, 100f) to render(context, R.layout.widget_lesson, s),
                        SizeF(230f, 270f) to render(context, R.layout.widget_lesson_large, s),
                    )
                )
            } else {
                val o = manager.getAppWidgetOptions(id)
                val minW = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, 250)
                val maxH = o.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, 110)
                val layout = when {
                    minW < 200 -> R.layout.widget_lesson_small
                    maxH >= 260 -> R.layout.widget_lesson_large
                    else -> R.layout.widget_lesson
                }
                render(context, layout, s)
            }
        }

        private fun render(context: Context, layout: Int, s: Status): RemoteViews {
            val v = RemoteViews(context.packageName, layout)
            val small = layout == R.layout.widget_lesson_small
            val now = s.now
            val dow = now.dayOfWeek

            // Нажатие — открыть полное расписание
            val open = PendingIntent.getActivity(
                context, 1,
                Intent(context, ScheduleActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
            )
            v.setOnClickPendingIntent(R.id.root, open)

            v.setTextViewText(R.id.day_name, "${Timetable.CLASS_NAME} · ${Timetable.dayKz(dow)}")

            // Живой обратный отсчёт до конца периода
            val leftMs = s.secondsLeft * 1000L
            v.setChronometer(R.id.timer, SystemClock.elapsedRealtime() + leftMs, null, true)
            v.setChronometerCountDown(R.id.timer, true)

            val next = s.next
            when (s.kind) {
                Kind.LESSON -> {
                    val l = s.current!!
                    val info = l.info
                    v.setInt(R.id.root, "setBackgroundResource", R.drawable.widget_bg_lesson)
                    chip(v, GREEN, if (small) "${l.number} УРОК" else "СЕЙЧАС · ${l.number} УРОК")
                    v.setTextViewText(R.id.emoji, info.emoji)
                    v.setTextViewText(R.id.subject, l.subject)
                    v.setTextViewText(R.id.subtitle, buildString {
                        append(l.timeRange)
                        l.room?.let { append(" · каб. ").append(it) }
                        if (info.ru != l.subject) append(" · ").append(info.ru)
                    })
                    v.setInt(R.id.accent_bar, "setColorFilter", info.color)
                    v.setTextViewText(R.id.timer_label, if (small) "до звонка" else "до звонка · ${fmt(l.end)}")
                    progress(v, s.progress, isBreak = false)
                    v.setTextViewText(R.id.next_text, nextLine(s))
                    v.setTextViewText(R.id.day_counter, "${l.number} / ${s.today.size}")
                }

                Kind.BREAK -> {
                    val l = next!!
                    val info = l.info
                    val mins = (l.start - s.previous!!.end)
                    v.setInt(R.id.root, "setBackgroundResource", R.drawable.widget_bg_break)
                    chip(v, AMBER, if (small) "ПЕРЕМЕНА" else "ПЕРЕМЕНА · $mins МИН")
                    v.setTextViewText(R.id.emoji, info.emoji)
                    v.setTextViewText(R.id.subject, l.subject)
                    v.setTextViewText(R.id.subtitle, buildString {
                        append("Дальше ${l.number} урок · ").append(l.timeRange)
                        l.room?.let { append(" · каб. ").append(it) }
                    })
                    v.setInt(R.id.accent_bar, "setColorFilter", info.color)
                    v.setTextViewText(R.id.timer_label, if (small) "до урока" else "до урока · ${fmt(l.start)}")
                    progress(v, s.progress, isBreak = true)
                    val after = s.today.getOrNull(l.number) // урок после следующего
                    v.setTextViewText(
                        R.id.next_text,
                        if (after != null) "Потом ➜ ${after.info.emoji} ${after.subject} · ${fmt(after.start)}"
                        else "Это последний урок — уроки до ${fmt(l.end)} 🎉",
                    )
                    v.setTextViewText(R.id.day_counter, "${s.doneCount} / ${s.today.size}")
                }

                Kind.BEFORE -> {
                    val l = next!!
                    v.setInt(R.id.root, "setBackgroundResource", R.drawable.widget_bg_before)
                    chip(v, AMBER, if (small) "СКОРО УРОКИ" else "ДОБРОЕ УТРО ☀️")
                    v.setTextViewText(R.id.emoji, l.info.emoji)
                    v.setTextViewText(R.id.subject, l.subject)
                    v.setTextViewText(R.id.subtitle, "Первый урок · ${l.timeRange}" + (l.room?.let { " · каб. $it" } ?: ""))
                    v.setInt(R.id.accent_bar, "setColorFilter", l.info.color)
                    v.setTextViewText(R.id.timer_label, "до первого урока")
                    progress(v, null, isBreak = false)
                    v.setTextViewText(
                        R.id.next_text,
                        "Сегодня ${s.today.size} уроков · ${fmt(s.today.first().start)}–${fmt(s.dayEnd!!)}",
                    )
                    v.setTextViewText(R.id.day_counter, "0 / ${s.today.size}")
                }

                Kind.AFTER, Kind.WEEKEND -> {
                    val l = next!!
                    val weekend = s.kind == Kind.WEEKEND
                    v.setInt(R.id.root, "setBackgroundResource", R.drawable.widget_bg_off)
                    chip(
                        v, BLUE,
                        when {
                            weekend -> "ВЫХОДНОЙ 🎮"
                            small -> "УРОКИ ВСЁ"
                            else -> "УРОКИ ЗАКОНЧИЛИСЬ ✨"
                        },
                    )
                    v.setTextViewText(R.id.emoji, if (weekend) "🏖️" else "🏠")
                    v.setTextViewText(R.id.subject, if (weekend) "Отдыхаем!" else "Свободное время")
                    v.setTextViewText(
                        R.id.subtitle,
                        "${s.nextDayLabel().replaceFirstChar { it.uppercase() }}: ${l.info.emoji} ${l.subject} в ${fmt(l.start)}",
                    )
                    v.setInt(R.id.accent_bar, "setColorFilter", if (weekend) BLUE else MAGENTA)
                    v.setTextViewText(R.id.timer_label, "до уроков · ${humanDuration(s.secondsLeft)}")
                    progress(v, null, isBreak = false)
                    val nextList = Timetable.lessons(s.nextDate.dayOfWeek)
                    v.setTextViewText(
                        R.id.next_text,
                        "${Timetable.dayRu(s.nextDate.dayOfWeek)}: ${nextList.size} уроков · ${nextList.joinToString(" ") { it.info.emoji }}",
                    )
                    v.setTextViewText(R.id.day_counter, if (weekend) "🎉" else "${s.today.size} / ${s.today.size}")
                }
            }

            if (layout == R.layout.widget_lesson_large) renderList(v, s)
            return v
        }

        private fun chip(v: RemoteViews, dotColor: Int, text: String) {
            v.setInt(R.id.chip_dot, "setColorFilter", dotColor)
            v.setTextViewText(R.id.chip_text, text)
        }

        private fun progress(v: RemoteViews, p: Float?, isBreak: Boolean) {
            if (p == null) {
                v.setViewVisibility(R.id.progress_lesson, View.GONE)
                v.setViewVisibility(R.id.progress_break, View.GONE)
                return
            }
            val value = (p * 1000).toInt()
            v.setViewVisibility(R.id.progress_lesson, if (isBreak) View.GONE else View.VISIBLE)
            v.setViewVisibility(R.id.progress_break, if (isBreak) View.VISIBLE else View.GONE)
            v.setProgressBar(if (isBreak) R.id.progress_break else R.id.progress_lesson, 1000, value, false)
        }

        private fun nextLine(s: Status): String {
            val n = s.next ?: return ""
            return if (s.nextIsToday) {
                "Далее ➜ ${n.info.emoji} ${n.subject} · ${fmt(n.start)}" + (n.room?.let { " · $it" } ?: "")
            } else {
                "Последний урок! Дальше — ${s.nextDayLabel()} 🎉"
            }
        }

        /** Список уроков: на сегодня, а после уроков/в выходной — на следующий учебный день. */
        private fun renderList(v: RemoteViews, s: Status) {
            val showNextDay = s.kind == Kind.AFTER || s.kind == Kind.WEEKEND
            val list = if (showNextDay) Timetable.lessons(s.nextDate.dayOfWeek) else s.today
            v.setTextViewText(
                R.id.list_title,
                if (showNextDay) "РАСПИСАНИЕ · ${Timetable.dayRu(s.nextDate.dayOfWeek).uppercase()}"
                else "РАСПИСАНИЕ НА СЕГОДНЯ · ${Timetable.dayRu(s.now.dayOfWeek).uppercase()}",
            )
            val sec = s.now.toLocalTime().toSecondOfDay()
            for (i in ROWS.indices) {
                val l = list.getOrNull(i)
                if (l == null) {
                    v.setViewVisibility(ROWS[i], View.GONE)
                    continue
                }
                v.setViewVisibility(ROWS[i], View.VISIBLE)
                v.setTextViewText(ROW_NUM[i], l.number.toString())
                v.setTextViewText(ROW_TIME[i], fmt(l.start))
                v.setTextViewText(ROW_SUBJ[i], "${l.info.emoji}  ${l.subject}")

                val isNow = !showNextDay && s.current?.number == l.number
                val isNext = !showNextDay && s.current == null && s.next?.number == l.number && s.nextIsToday
                val isPast = !showNextDay && l.end * 60 <= sec

                v.setInt(
                    ROWS[i], "setBackgroundResource",
                    when {
                        isNow -> R.drawable.widget_row_now
                        isNext -> R.drawable.widget_row_next
                        else -> R.drawable.widget_row_plain
                    },
                )
                val textColor = when {
                    isNow -> WHITE
                    isPast -> FAINT
                    else -> TEXT
                }
                v.setTextColor(ROW_SUBJ[i], textColor)
                v.setTextColor(ROW_TIME[i], if (isPast) FAINT else MUTED)
                v.setTextColor(ROW_NUM[i], if (isNow) MAGENTA else if (isPast) FAINT else MUTED)
                when {
                    isNow -> { v.setTextViewText(ROW_MARK[i], "● СЕЙЧАС"); v.setTextColor(ROW_MARK[i], MAGENTA) }
                    isNext -> { v.setTextViewText(ROW_MARK[i], "СЛЕД."); v.setTextColor(ROW_MARK[i], GREEN) }
                    isPast -> { v.setTextViewText(ROW_MARK[i], "✓"); v.setTextColor(ROW_MARK[i], FAINT) }
                    else -> v.setTextViewText(ROW_MARK[i], l.room ?: "")
                }
                if (!isNow && !isNext && !isPast) v.setTextColor(ROW_MARK[i], MUTED)
            }
        }

        // ---------- планирование обновлений ----------

        private fun alarmManager(context: Context) = context.getSystemService(AlarmManager::class.java)

        private fun tickIntent(context: Context): PendingIntent = PendingIntent.getBroadcast(
            context, 0,
            Intent(context, LessonWidgetProvider::class.java).setAction(ACTION_TICK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )

        private fun scheduleNext(context: Context, s: Status) {
            val zone = ZoneId.systemDefault()
            val nowMs = System.currentTimeMillis()
            val boundary = s.periodEnd.atZone(zone).toInstant().toEpochMilli() + 500
            val nextMinute = (nowMs / 60_000 + 1) * 60_000 + 500
            // Во время урока/перемены — раз в минуту (полоска прогресса), иначе — к звонку,
            // но не реже чем раз в час (на случай смены даты и т.п.).
            val inPeriod = s.kind == Kind.LESSON || s.kind == Kind.BREAK
            val trigger = if (inPeriod) minOf(boundary, nextMinute) else minOf(boundary, nowMs + 60 * 60_000L)

            val am = alarmManager(context)
            val pi = tickIntent(context)
            val canExact = Build.VERSION.SDK_INT < Build.VERSION_CODES.S || am.canScheduleExactAlarms()
            // RTC (не WAKEUP): не будим телефон зря — при включении экрана обновится сразу.
            if (canExact) {
                am.setExact(AlarmManager.RTC, trigger, pi)
            } else {
                am.setWindow(AlarmManager.RTC, trigger, 60_000L, pi)
            }
        }
    }
}
