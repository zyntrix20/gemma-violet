package com.serwxl.schedule9z

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import java.util.Locale

data class LessonItem(
    val number: Int,
    val start: LocalTime,
    val end: LocalTime,
    val subject: Subject
) {
    /** Subject name in the interface language (Russian / Kazakh). */
    val title: String get() = Texts.current.subjectName(subject)
}

/** The next day that has lessons, together with those lessons. */
data class NextDay(val date: LocalDate, val lessons: List<LessonItem>)

/** Why there are no lessons today. */
enum class DayOffKind {
    /** Saturday / Sunday. */
    WEEKEND,
    /** A weekday that has no lessons in the schedule. */
    NO_LESSONS
}

/** What the widget should show at a given moment. */
sealed class ScheduleState {
    /** A lesson is in progress. */
    data class InLesson(
        val index: Int,
        val lesson: LessonItem,
        val total: Int,
        val minutesLeft: Int,
        val progress: Int
    ) : ScheduleState()

    /** Break between [prev] and [next]. */
    data class OnBreak(
        val prev: LessonItem,
        val next: LessonItem,
        val total: Int,
        val minutesLeft: Int,
        val progress: Int
    ) : ScheduleState()

    /** School day, but the first lesson has not started yet ("Утро"). */
    data class BeforeFirst(
        val first: LessonItem,
        val last: LessonItem,
        val total: Int,
        val minutesLeft: Int
    ) : ScheduleState()

    /** Today's lessons are over; the widget already shows the next school day. */
    data class DayOver(
        val lessonsToday: Int,
        val lastEnd: LocalTime,
        val next: NextDay?
    ) : ScheduleState()

    /** No lessons today at all (weekend or a free weekday); the widget shows the next school day. */
    data class DayOff(val kind: DayOffKind, val next: NextDay?) : ScheduleState()

    /** The schedule has no lessons on any day. */
    object NoSchedule : ScheduleState()
}

object Schedule {

    private fun l(n: Int, sh: Int, sm: Int, eh: Int, em: Int, subject: Subject) =
        LessonItem(n, LocalTime.of(sh, sm), LocalTime.of(eh, em), subject)

    val byDay: Map<DayOfWeek, List<LessonItem>> = mapOf(
        DayOfWeek.MONDAY to listOf(
            l(1, 8, 0, 8, 40, Subject.CLASS_HOUR),
            l(2, 8, 45, 9, 25, Subject.KAZAKH_LANGUAGE),
            l(3, 9, 35, 10, 15, Subject.KAZAKH_LITERATURE),
            l(4, 10, 25, 11, 5, Subject.KAZAKHSTAN_HISTORY),
            l(5, 11, 15, 11, 55, Subject.CHEMISTRY),
            l(6, 12, 0, 12, 40, Subject.PHYSICS),
            l(7, 12, 45, 13, 25, Subject.BIOLOGY)
        ),
        DayOfWeek.TUESDAY to listOf(
            l(1, 8, 0, 8, 40, Subject.GEOGRAPHY),
            l(2, 8, 45, 9, 25, Subject.PHYSICS),
            l(3, 9, 35, 10, 15, Subject.INFORMATICS_AI),
            l(4, 10, 25, 11, 5, Subject.FOREIGN_LANGUAGE),
            l(5, 11, 15, 11, 55, Subject.CHEMISTRY),
            l(6, 12, 0, 12, 40, Subject.KAZAKH_LANGUAGE),
            l(7, 12, 45, 13, 25, Subject.WORLD_HISTORY),
            l(8, 13, 30, 14, 10, Subject.PERSONAL_SAFETY)
        ),
        DayOfWeek.WEDNESDAY to listOf(
            l(1, 8, 0, 8, 40, Subject.RUSSIAN_LANGUAGE_LITERATURE),
            l(2, 8, 45, 9, 25, Subject.ALGEBRA),
            l(3, 9, 35, 10, 15, Subject.PHYSICAL_EDUCATION),
            l(4, 10, 25, 11, 5, Subject.FOREIGN_LANGUAGE),
            l(5, 11, 15, 11, 55, Subject.GEOMETRY),
            l(6, 12, 0, 12, 40, Subject.ART_WORK),
            l(7, 12, 45, 13, 25, Subject.LAW_AND_ORDER)
        ),
        DayOfWeek.THURSDAY to listOf(
            l(1, 8, 0, 8, 40, Subject.GEOGRAPHY),
            l(2, 8, 45, 9, 25, Subject.KAZAKH_LITERATURE),
            l(3, 9, 35, 10, 15, Subject.FOREIGN_LANGUAGE),
            l(4, 10, 25, 11, 5, Subject.RUSSIAN_LANGUAGE_LITERATURE),
            l(5, 11, 15, 11, 55, Subject.PHYSICAL_EDUCATION),
            l(6, 12, 0, 12, 40, Subject.ALGEBRA),
            l(7, 12, 45, 13, 25, Subject.BIOLOGY)
        ),
        DayOfWeek.FRIDAY to listOf(
            l(1, 8, 0, 8, 40, Subject.ALGEBRA),
            l(2, 8, 45, 9, 25, Subject.KAZAKH_LITERATURE),
            l(3, 9, 35, 10, 15, Subject.PHYSICAL_EDUCATION),
            l(4, 10, 25, 11, 5, Subject.GEOMETRY),
            l(5, 11, 15, 11, 55, Subject.KAZAKHSTAN_HISTORY),
            l(6, 12, 0, 12, 40, Subject.RUSSIAN_LANGUAGE_LITERATURE),
            l(7, 12, 45, 13, 25, Subject.LAW_BASICS)
        )
    )

    val timeFormat: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm", Locale.ROOT)

    /** Lessons of [date], always sorted by start time. */
    fun lessonsFor(date: LocalDate): List<LessonItem> =
        byDay[date.dayOfWeek].orEmpty().sortedBy { it.start }

    val isEmpty: Boolean get() = byDay.values.all { it.isEmpty() }

    /** Lesson count of the longest day (0 for an empty schedule). */
    val maxLessonsPerDay: Int get() = byDay.values.maxOfOrNull { it.size } ?: 0

    /** The first day after [date] (within a week) that has lessons, or null if the schedule is empty. */
    fun nextSchoolDay(date: LocalDate): LocalDate? =
        (1L..7L).map { date.plusDays(it) }.firstOrNull { lessonsFor(it).isNotEmpty() }

    private fun nextDay(date: LocalDate): NextDay? =
        nextSchoolDay(date)?.let { NextDay(it, lessonsFor(it)) }

    fun isWeekend(date: LocalDate): Boolean =
        date.dayOfWeek == DayOfWeek.SATURDAY || date.dayOfWeek == DayOfWeek.SUNDAY

    /** Whole minutes left until [target], rounded up (08:39:01 → 08:40 = 1 min). */
    private fun minutesUntil(now: LocalTime, target: LocalTime): Int =
        ((target.toSecondOfDay() - now.toSecondOfDay() + 59) / 60).coerceAtLeast(0)

    private fun percent(from: LocalTime, to: LocalTime, now: LocalTime): Int {
        val total = (to.toSecondOfDay() - from.toSecondOfDay()).coerceAtLeast(1)
        val elapsed = (now.toSecondOfDay() - from.toSecondOfDay()).coerceIn(0, total)
        return (elapsed * 100 / total).coerceIn(0, 100)
    }

    fun stateAt(date: LocalDate, now: LocalTime): ScheduleState {
        if (isEmpty) return ScheduleState.NoSchedule
        val lessons = lessonsFor(date)

        if (lessons.isEmpty()) {
            return ScheduleState.DayOff(
                kind = if (isWeekend(date)) DayOffKind.WEEKEND else DayOffKind.NO_LESSONS,
                next = nextDay(date)
            )
        }

        val first = lessons.first()
        val last = lessons.last()
        if (!now.isBefore(last.end)) {
            return ScheduleState.DayOver(lessonsToday = lessons.size, lastEnd = last.end, next = nextDay(date))
        }

        if (now.isBefore(first.start)) {
            return ScheduleState.BeforeFirst(first, last, lessons.size, minutesUntil(now, first.start))
        }

        val current = lessons.indexOfFirst { !now.isBefore(it.start) && now.isBefore(it.end) }
        if (current != -1) {
            val lesson = lessons[current]
            return ScheduleState.InLesson(
                index = current,
                lesson = lesson,
                total = lessons.size,
                minutesLeft = minutesUntil(now, lesson.end),
                progress = percent(lesson.start, lesson.end, now)
            )
        }

        // Not before the first lesson, not after the last, not inside a lesson -> on a break.
        val nextIdx = lessons.indexOfFirst { now.isBefore(it.start) }
        val prev = lessons[nextIdx - 1]
        val next = lessons[nextIdx]
        return ScheduleState.OnBreak(
            prev = prev,
            next = next,
            total = lessons.size,
            minutesLeft = minutesUntil(now, next.start),
            progress = percent(prev.end, next.start, now)
        )
    }

    /**
     * True while the widget shows a countdown (morning, lessons, breaks) and therefore has to be
     * refreshed every minute. Otherwise the picture only changes at midnight.
     */
    fun needsMinuteUpdates(date: LocalDate, now: LocalTime): Boolean =
        when (stateAt(date, now)) {
            is ScheduleState.InLesson, is ScheduleState.OnBreak, is ScheduleState.BeforeFirst -> true
            else -> false
        }

    // ------------------------------------------------------------------ text
    // All wording comes from Texts.current (Russian or Kazakh, see AppLanguage).

    private val t: Texts get() = Texts.current

    /** "45 мин", "1 ч", "2 ч 5 мин" (kk: "1 сағ"). */
    fun formatMinutes(minutes: Int): String = t.minutes(minutes)

    /** "7 уроков" (kk: "7 сабақ"). */
    fun lessonsCount(n: Int): String = t.lessonsCount(n)

    private fun dayMonth(date: LocalDate) = "${date.dayOfMonth} ${t.month(date.monthValue)}"

    /** "Четверг, 3 декабря" (kk: "Бейсенбі, 3 желтоқсан"). */
    fun formatDayAndDate(date: LocalDate): String = "${t.dayName(date.dayOfWeek)}, ${dayMonth(date)}"

    /** Widget header title: whose lessons are listed — "Сегодня", "Завтра" or "Понедельник". */
    fun headerTitle(today: LocalDate, date: LocalDate): String = when (date) {
        today -> t.today
        today.plusDays(1) -> t.tomorrow
        else -> t.dayName(date.dayOfWeek)
    }

    /** Widget header date next to [headerTitle]: "Чт, 3 декабря" or just "7 декабря" after a weekday name. */
    fun headerDate(today: LocalDate, date: LocalDate): String =
        if (date == today || date == today.plusDays(1)) "${t.shortDay(date.dayOfWeek)}, ${dayMonth(date)}"
        else dayMonth(date)

    /** "Завтра" for the next day, otherwise a short weekday name ("Пн"). */
    fun relativeDayShort(today: LocalDate, date: LocalDate): String =
        if (date == today.plusDays(1)) t.tomorrow else t.shortDay(date.dayOfWeek)

    /** "на завтра" / "на понедельник" (kk: "ертеңгі" / "дүйсенбідегі"). */
    fun forDay(today: LocalDate, date: LocalDate): String = t.forDay(date == today.plusDays(1), date.dayOfWeek)

    /** "Чт, 3 декабря, 10:22" — the moment a preview shows. */
    fun formatMoment(dt: LocalDateTime): String =
        "${t.shortDay(dt.dayOfWeek)}, ${dayMonth(dt.toLocalDate())}, ${dt.toLocalTime().format(timeFormat)}"

    /** One plain sentence about what is going on, e.g. "Идёт 3-й урок «Физика», до звонка 12 мин". */
    fun describe(today: LocalDate, state: ScheduleState): String = when (state) {
        is ScheduleState.InLesson ->
            t.describeLesson(state.lesson.number, state.lesson.title, formatMinutes(state.minutesLeft))
        is ScheduleState.OnBreak ->
            t.describeBreak(state.prev.number, state.next.title, formatMinutes(state.minutesLeft))
        is ScheduleState.BeforeFirst -> t.describeMorning(state.first.start.format(timeFormat))
        is ScheduleState.DayOver -> {
            val next = state.next
            t.describeDayOver + if (next != null) t.describeShowing(forDay(today, next.date)) else ""
        }
        is ScheduleState.DayOff -> {
            val head = if (state.kind == DayOffKind.WEEKEND) t.describeWeekend else t.describeNoLessons
            val next = state.next
            head + if (next != null) t.describeShowing(forDay(today, next.date)) else ""
        }
        ScheduleState.NoSchedule -> t.describeNoSchedule
    }
}
