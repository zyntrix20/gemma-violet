package com.serwxl.schedule9z

import java.time.DayOfWeek
import java.time.LocalTime

/**
 * Every text the widget and the schedule logic write, in the interface language.
 * (The settings screen uses string resources: values/ and values-kk/.)
 *
 * Kazakh texts avoid case endings after numbers and times ("10:15-те"), because the ending
 * depends on how the number is pronounced: "Қоңырау: 10:15", "7 сабақ".
 */
abstract class Texts {
    abstract val code: String

    abstract val today: String
    abstract val tomorrow: String
    abstract fun dayName(d: DayOfWeek): String
    abstract fun shortDay(d: DayOfWeek): String
    /** Month as written after a day number: "декабря" / "желтоқсан". */
    abstract fun month(m: Int): String

    /** "45 мин", "1 ч", "2 ч 5 мин". */
    abstract fun minutes(m: Int): String
    /** School subject name: "Казахский язык" / "Қазақ тілі". */
    abstract fun subjectName(s: Subject): String

    /** "7 уроков" / "7 сабақ". */
    abstract fun lessonsCount(n: Int): String

    /** Whose schedule is shown: "на завтра" / "на понедельник" — "ертеңгі" / "дүйсенбідегі". */
    abstract fun forDay(isTomorrow: Boolean, d: DayOfWeek): String

    // ---- widget card
    abstract val stateLesson: String
    abstract val stateBreak: String
    abstract val stateMorning: String
    abstract val stateDayOver: String
    abstract val stateWeekend: String
    abstract val stateNoLessons: String
    abstract val stateNoSchedule: String

    abstract fun bellAt(t: String): String
    abstract fun lessonAt(t: String): String
    abstract fun firstLessonAt(t: String): String
    abstract fun lessonOfTotal(title: String, n: Int, total: Int): String
    abstract fun lessonNumber(n: Int, total: Int): String
    abstract fun next(title: String): String
    abstract val lastLesson: String
    abstract fun dayLessons(count: Int, start: LocalTime, end: LocalTime): String
    abstract fun wasToday(count: Int): String
    abstract val restWell: String
    abstract val restWeekend: String
    abstract val toSchoolTomorrow: String
    abstract val noLessons: String
    abstract val lessonsNotAdded: String
    abstract val scheduleEmpty: String

    // ---- morning notification
    /** "Сегодня 6 уроков" / "Бүгін 6 сабақ". */
    abstract fun morningTitle(count: Int): String
    /** "Первый — Физика в 08:00 · последний звонок в 14:05". */
    abstract fun morningText(firstTitle: String, firstAt: String, lastBell: String): String

    // ---- one sentence about the moment (preview caption, accessibility)
    abstract fun describeLesson(n: Int, title: String, left: String): String
    abstract fun describeBreak(prevN: Int, nextTitle: String, left: String): String
    abstract fun describeMorning(firstAt: String): String
    abstract val describeDayOver: String
    abstract val describeWeekend: String
    abstract val describeNoLessons: String
    abstract fun describeShowing(forDay: String): String
    abstract val describeNoSchedule: String

    protected fun hm(t: LocalTime) = t.format(Schedule.timeFormat)

    companion object {
        /** Set by [AppLanguage] before anything is drawn. */
        @Volatile
        var current: Texts = Russian

        fun of(code: String): Texts = if (code == Kazakh.code) Kazakh else Russian
    }
}

object Russian : Texts() {
    override val code = "ru"
    override fun subjectName(s: Subject) = s.ru
    override val today = "Сегодня"
    override val tomorrow = "Завтра"

    private val days = mapOf(
        DayOfWeek.MONDAY to "Понедельник", DayOfWeek.TUESDAY to "Вторник", DayOfWeek.WEDNESDAY to "Среда",
        DayOfWeek.THURSDAY to "Четверг", DayOfWeek.FRIDAY to "Пятница", DayOfWeek.SATURDAY to "Суббота",
        DayOfWeek.SUNDAY to "Воскресенье"
    )
    /** "на понедельник, вторник, среду…" */
    private val daysAccusative = mapOf(
        DayOfWeek.MONDAY to "понедельник", DayOfWeek.TUESDAY to "вторник", DayOfWeek.WEDNESDAY to "среду",
        DayOfWeek.THURSDAY to "четверг", DayOfWeek.FRIDAY to "пятницу", DayOfWeek.SATURDAY to "субботу",
        DayOfWeek.SUNDAY to "воскресенье"
    )
    private val short = mapOf(
        DayOfWeek.MONDAY to "Пн", DayOfWeek.TUESDAY to "Вт", DayOfWeek.WEDNESDAY to "Ср", DayOfWeek.THURSDAY to "Чт",
        DayOfWeek.FRIDAY to "Пт", DayOfWeek.SATURDAY to "Сб", DayOfWeek.SUNDAY to "Вс"
    )
    private val months = listOf(
        "января", "февраля", "марта", "апреля", "мая", "июня",
        "июля", "августа", "сентября", "октября", "ноября", "декабря"
    )

    override fun dayName(d: DayOfWeek) = days.getValue(d)
    override fun shortDay(d: DayOfWeek) = short.getValue(d)
    override fun month(m: Int) = months[m - 1]

    override fun minutes(m: Int): String {
        val h = m / 60
        val r = m % 60
        return when {
            h == 0 -> "$r мин"
            r == 0 -> "$h ч"
            else -> "$h ч $r мин"
        }
    }

    /** Russian plural: plural(5, "урок", "урока", "уроков") = "уроков". */
    fun plural(n: Int, one: String, few: String, many: String): String {
        val n100 = n % 100
        val n10 = n % 10
        return when {
            n100 in 11..14 -> many
            n10 == 1 -> one
            n10 in 2..4 -> few
            else -> many
        }
    }

    override fun lessonsCount(n: Int) = "$n ${plural(n, "урок", "урока", "уроков")}"

    override fun forDay(isTomorrow: Boolean, d: DayOfWeek) =
        if (isTomorrow) "на завтра" else "на ${daysAccusative.getValue(d)}"

    override val stateLesson = "Идёт урок"
    override val stateBreak = "Перемена"
    override val stateMorning = "Утро"
    override val stateDayOver = "Уроки окончены"
    override val stateWeekend = "Выходной"
    override val stateNoLessons = "Нет уроков"
    override val stateNoSchedule = "Нет расписания"

    override fun bellAt(t: String) = "Звонок в $t"
    override fun lessonAt(t: String) = "Урок в $t"
    override fun firstLessonAt(t: String) = "1-й урок в $t"
    override fun lessonOfTotal(title: String, n: Int, total: Int) = "$title · $n из $total"
    override fun lessonNumber(n: Int, total: Int) = "Урок $n из $total"
    override fun next(title: String) = "Далее: $title"
    override val lastLesson = "Последний урок"
    override fun dayLessons(count: Int, start: LocalTime, end: LocalTime) = "${lessonsCount(count)} до ${hm(end)}"
    override fun wasToday(count: Int) = "Сегодня было ${lessonsCount(count)}"
    override val restWell = "Хорошего отдыха"
    override val restWeekend = "Хороших выходных"
    override val toSchoolTomorrow = "Завтра в школу"
    override val noLessons = "Уроков нет"
    override val lessonsNotAdded = "Уроки не добавлены"
    override val scheduleEmpty = "Расписание пустое"

    override fun morningTitle(count: Int) = "Сегодня ${lessonsCount(count)}"
    override fun morningText(firstTitle: String, firstAt: String, lastBell: String) =
        "Первый — $firstTitle в $firstAt · последний звонок в $lastBell"

    override fun describeLesson(n: Int, title: String, left: String) = "Идёт $n-й урок «$title», до звонка $left"
    override fun describeBreak(prevN: Int, nextTitle: String, left: String) =
        "Перемена после $prevN-го урока, через $left — «$nextTitle»"
    override fun describeMorning(firstAt: String) = "Утро: уроки ещё не начались, первый в $firstAt"
    override val describeDayOver = "Уроки окончены"
    override val describeWeekend = "Выходной"
    override val describeNoLessons = "Сегодня уроков нет"
    override fun describeShowing(forDay: String) = " — показано расписание $forDay"
    override val describeNoSchedule = "Расписание пустое — добавьте уроки"
}

object Kazakh : Texts() {
    override val code = "kk"
    override fun subjectName(s: Subject) = s.kk
    override val today = "Бүгін"
    override val tomorrow = "Ертең"

    private val days = mapOf(
        DayOfWeek.MONDAY to "Дүйсенбі", DayOfWeek.TUESDAY to "Сейсенбі", DayOfWeek.WEDNESDAY to "Сәрсенбі",
        DayOfWeek.THURSDAY to "Бейсенбі", DayOfWeek.FRIDAY to "Жұма", DayOfWeek.SATURDAY to "Сенбі",
        DayOfWeek.SUNDAY to "Жексенбі"
    )
    /** "дүйсенбідегі кесте" — the schedule of Monday. */
    private val daysLocative = mapOf(
        DayOfWeek.MONDAY to "дүйсенбідегі", DayOfWeek.TUESDAY to "сейсенбідегі", DayOfWeek.WEDNESDAY to "сәрсенбідегі",
        DayOfWeek.THURSDAY to "бейсенбідегі", DayOfWeek.FRIDAY to "жұмадағы", DayOfWeek.SATURDAY to "сенбідегі",
        DayOfWeek.SUNDAY to "жексенбідегі"
    )
    private val short = mapOf(
        DayOfWeek.MONDAY to "Дс", DayOfWeek.TUESDAY to "Сс", DayOfWeek.WEDNESDAY to "Ср", DayOfWeek.THURSDAY to "Бс",
        DayOfWeek.FRIDAY to "Жм", DayOfWeek.SATURDAY to "Сб", DayOfWeek.SUNDAY to "Жс"
    )
    private val months = listOf(
        "қаңтар", "ақпан", "наурыз", "сәуір", "мамыр", "маусым",
        "шілде", "тамыз", "қыркүйек", "қазан", "қараша", "желтоқсан"
    )

    override fun dayName(d: DayOfWeek) = days.getValue(d)
    override fun shortDay(d: DayOfWeek) = short.getValue(d)
    override fun month(m: Int) = months[m - 1]

    override fun minutes(m: Int): String {
        val h = m / 60
        val r = m % 60
        return when {
            h == 0 -> "$r мин"
            r == 0 -> "$h сағ"
            else -> "$h сағ $r мин"
        }
    }

    // After a number the noun stays singular in Kazakh: "1 сабақ", "7 сабақ".
    override fun lessonsCount(n: Int) = "$n сабақ"

    override fun forDay(isTomorrow: Boolean, d: DayOfWeek) =
        if (isTomorrow) "ертеңгі" else daysLocative.getValue(d)

    override val stateLesson = "Сабақ үстінде"
    override val stateBreak = "Үзіліс"
    override val stateMorning = "Таңертең"
    override val stateDayOver = "Сабақ бітті"
    override val stateWeekend = "Демалыс"
    override val stateNoLessons = "Сабақ жоқ"
    override val stateNoSchedule = "Кесте жоқ"

    override fun bellAt(t: String) = "Қоңырау: $t"
    override fun lessonAt(t: String) = "Сабақ: $t"
    override fun firstLessonAt(t: String) = "1-сабақ: $t"
    override fun lessonOfTotal(title: String, n: Int, total: Int) = "$title · $n/$total"
    override fun lessonNumber(n: Int, total: Int) = "Сабақ $n/$total"
    override fun next(title: String) = "Келесі: $title"
    override val lastLesson = "Соңғы сабақ"
    override fun dayLessons(count: Int, start: LocalTime, end: LocalTime) =
        "${lessonsCount(count)} · ${hm(start)}–${hm(end)}"
    override fun wasToday(count: Int) = "Бүгін ${lessonsCount(count)} болды"
    override val restWell = "Жақсы демалыңыз"
    override val restWeekend = "Жақсы демалыңыз"
    override val toSchoolTomorrow = "Ертең мектепке"
    override val noLessons = "Сабақ жоқ"
    override val lessonsNotAdded = "Сабақтар қосылмаған"
    override val scheduleEmpty = "Кесте бос"

    override fun morningTitle(count: Int) = "Бүгін ${lessonsCount(count)}"
    override fun morningText(firstTitle: String, firstAt: String, lastBell: String) =
        "Бірінші сабақ: $firstTitle, $firstAt · Соңғы қоңырау: $lastBell"

    override fun describeLesson(n: Int, title: String, left: String) =
        "$n-сабақ «$title» жүріп жатыр, қоңырауға $left қалды"
    override fun describeBreak(prevN: Int, nextTitle: String, left: String) =
        "Үзіліс: «$nextTitle» сабағына $left қалды"
    override fun describeMorning(firstAt: String) = "Таңертең: сабақ әлі басталған жоқ, бірінші сабақ — $firstAt"
    override val describeDayOver = "Сабақ бітті"
    override val describeWeekend = "Демалыс"
    override val describeNoLessons = "Бүгін сабақ жоқ"
    override fun describeShowing(forDay: String) = " — $forDay кесте көрсетілген"
    override val describeNoSchedule = "Кесте бос — сабақтарды қосыңыз"
}
