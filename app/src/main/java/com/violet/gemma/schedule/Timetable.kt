package com.violet.gemma.schedule

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

/** Один урок: номер, предмет, кабинет и время (минуты от полуночи). */
data class Lesson(
    val number: Int,
    val subject: String,
    val room: String?,
    val start: Int,
    val end: Int,
) {
    val info: SubjectInfo get() = Subjects.of(subject)
    val startTime: LocalTime get() = LocalTime.of(start / 60, start % 60)
    val endTime: LocalTime get() = LocalTime.of(end / 60, end % 60)
    val timeRange: String get() = "${fmt(start)} – ${fmt(end)}"
    val duration: Int get() = end - start
}

data class SubjectInfo(val emoji: String, val ru: String, val color: Int)

fun fmt(minutes: Int): String = "%02d:%02d".format(minutes / 60, minutes % 60)

/** Справочник предметов: эмодзи, перевод на русский и фирменный цвет. */
object Subjects {
    private val map = mapOf(
        "Сынып сағаты" to SubjectInfo("🏫", "Классный час", 0xFF60A5FA.toInt()),
        "Қазақ тілі" to SubjectInfo("🗣️", "Казахский язык", 0xFF38BDF8.toInt()),
        "Қазақ әдебиеті" to SubjectInfo("📖", "Казахская литература", 0xFF22D3EE.toInt()),
        "Қазақстан тарихы" to SubjectInfo("🏛️", "История Казахстана", 0xFFFBBF24.toInt()),
        "Дүниежүзі тарихы" to SubjectInfo("🗺️", "Всемирная история", 0xFFF59E0B.toInt()),
        "Химия" to SubjectInfo("🧪", "Химия", 0xFF34D399.toInt()),
        "Физика" to SubjectInfo("⚛️", "Физика", 0xFF818CF8.toInt()),
        "Биология" to SubjectInfo("🧬", "Биология", 0xFF4ADE80.toInt()),
        "География" to SubjectInfo("🌍", "География", 0xFF2DD4BF.toInt()),
        "Информатика және ЖИ" to SubjectInfo("💻", "Информатика и ИИ", 0xFFA78BFA.toInt()),
        "Шетел тілі" to SubjectInfo("🌐", "Иностранный язык", 0xFFF472B6.toInt()),
        "Жеке қауіпсіздік" to SubjectInfo("🛡️", "Личная безопасность", 0xFFF87171.toInt()),
        "Орыс тілі мен әдебиеті" to SubjectInfo("📚", "Русский язык и литература", 0xFFFB7185.toInt()),
        "Алгебра" to SubjectInfo("➗", "Алгебра", 0xFFC084FC.toInt()),
        "Геометрия" to SubjectInfo("📐", "Геометрия", 0xFFE879F9.toInt()),
        "Дене шынықтыру" to SubjectInfo("⚽", "Физкультура", 0xFFFB923C.toInt()),
        "Көркем еңбек" to SubjectInfo("🎨", "Художественный труд", 0xFFFDBA74.toInt()),
        "Заң мен Тәртіп" to SubjectInfo("⚖️", "Закон и порядок", 0xFF94A3B8.toInt()),
        "Құқық негіздері" to SubjectInfo("📜", "Основы права", 0xFFCBD5E1.toInt()),
    )

    fun of(subject: String): SubjectInfo = map[subject] ?: SubjectInfo("📘", subject, 0xFFC084FC.toInt())
}

/** Расписание 9 «Ж» класса. */
object Timetable {
    const val CLASS_NAME = "9 Ж"

    /** Звонки. 8-й урок в таблице без времени — взят следующий слот по той же схеме (перемена 5 мин). */
    val bells: List<Pair<Int, Int>> = listOf(
        8 * 60 + 0 to 8 * 60 + 40,
        8 * 60 + 45 to 9 * 60 + 25,
        9 * 60 + 35 to 10 * 60 + 15,
        10 * 60 + 25 to 11 * 60 + 5,
        11 * 60 + 15 to 11 * 60 + 55,
        12 * 60 + 0 to 12 * 60 + 40,
        12 * 60 + 45 to 13 * 60 + 25,
        13 * 60 + 30 to 14 * 60 + 10,
    )

    private fun day(vararg items: Pair<String, String?>): List<Lesson> =
        items.mapIndexed { i, (subject, room) ->
            Lesson(i + 1, subject, room, bells[i].first, bells[i].second)
        }

    private val week: Map<DayOfWeek, List<Lesson>> = mapOf(
        DayOfWeek.MONDAY to day(
            "Сынып сағаты" to null,
            "Қазақ тілі" to null,
            "Қазақ әдебиеті" to null,
            "Қазақстан тарихы" to null,
            "Химия" to null,
            "Физика" to null,
            "Биология" to null,
        ),
        DayOfWeek.TUESDAY to day(
            "География" to null,
            "Физика" to null,
            "Информатика және ЖИ" to "403/404",
            "Шетел тілі" to "420/1, 416",
            "Химия" to null,
            "Қазақ тілі" to null,
            "Дүниежүзі тарихы" to null,
            "Жеке қауіпсіздік" to null,
        ),
        DayOfWeek.WEDNESDAY to day(
            "Орыс тілі мен әдебиеті" to null,
            "Алгебра" to null,
            "Дене шынықтыру" to null,
            "Шетел тілі" to "420/1, 416",
            "Геометрия" to null,
            "Көркем еңбек" to "182, 181",
            "Заң мен Тәртіп" to null,
        ),
        DayOfWeek.THURSDAY to day(
            "География" to null,
            "Қазақ әдебиеті" to null,
            "Шетел тілі" to "420/1, 416",
            "Орыс тілі мен әдебиеті" to null,
            "Дене шынықтыру" to null,
            "Алгебра" to null,
            "Биология" to null,
        ),
        DayOfWeek.FRIDAY to day(
            "Алгебра" to null,
            "Қазақ әдебиеті" to null,
            "Дене шынықтыру" to null,
            "Геометрия" to null,
            "Қазақстан тарихы" to null,
            "Орыс тілі мен әдебиеті" to null,
            "Құқық негіздері" to null,
        ),
    )

    val schoolDays: List<DayOfWeek> = listOf(
        DayOfWeek.MONDAY, DayOfWeek.TUESDAY, DayOfWeek.WEDNESDAY, DayOfWeek.THURSDAY, DayOfWeek.FRIDAY,
    )

    fun lessons(day: DayOfWeek): List<Lesson> = week[day].orEmpty()

    fun dayKz(d: DayOfWeek): String = when (d) {
        DayOfWeek.MONDAY -> "Дүйсенбі"
        DayOfWeek.TUESDAY -> "Сейсенбі"
        DayOfWeek.WEDNESDAY -> "Сәрсенбі"
        DayOfWeek.THURSDAY -> "Бейсенбі"
        DayOfWeek.FRIDAY -> "Жұма"
        DayOfWeek.SATURDAY -> "Сенбі"
        DayOfWeek.SUNDAY -> "Жексенбі"
    }

    fun dayRu(d: DayOfWeek): String = when (d) {
        DayOfWeek.MONDAY -> "Понедельник"
        DayOfWeek.TUESDAY -> "Вторник"
        DayOfWeek.WEDNESDAY -> "Среда"
        DayOfWeek.THURSDAY -> "Четверг"
        DayOfWeek.FRIDAY -> "Пятница"
        DayOfWeek.SATURDAY -> "Суббота"
        DayOfWeek.SUNDAY -> "Воскресенье"
    }

    fun dayShort(d: DayOfWeek): String = when (d) {
        DayOfWeek.MONDAY -> "Пн"
        DayOfWeek.TUESDAY -> "Вт"
        DayOfWeek.WEDNESDAY -> "Ср"
        DayOfWeek.THURSDAY -> "Чт"
        DayOfWeek.FRIDAY -> "Пт"
        DayOfWeek.SATURDAY -> "Сб"
        DayOfWeek.SUNDAY -> "Вс"
    }

    /** Ближайший учебный день строго после [date] и его первый урок. */
    fun nextSchoolDay(date: LocalDate): Pair<LocalDate, Lesson> {
        for (i in 1..7) {
            val d = date.plusDays(i.toLong())
            val first = lessons(d.dayOfWeek).firstOrNull()
            if (first != null) return d to first
        }
        error("В расписании нет ни одного урока")
    }

    fun status(now: LocalDateTime = LocalDateTime.now()): Status {
        val today = now.toLocalDate()
        val list = lessons(today.dayOfWeek)
        val sec = now.toLocalTime().toSecondOfDay()
        fun at(min: Int, date: LocalDate = today) = date.atTime(min / 60, min % 60)

        fun after(kind: Kind): Status {
            val (date, first) = nextSchoolDay(today)
            return Status(
                kind = kind, now = now, today = list, current = null, next = first,
                nextDate = date, periodStart = null, periodEnd = at(first.start, date),
            )
        }

        if (list.isEmpty()) return after(Kind.WEEKEND)

        if (sec < list.first().start * 60) {
            val first = list.first()
            return Status(Kind.BEFORE, now, list, null, first, today, null, at(first.start))
        }
        list.forEachIndexed { i, l ->
            if (sec >= l.start * 60 && sec < l.end * 60) {
                val nxt = list.getOrNull(i + 1)
                return if (nxt != null) {
                    Status(Kind.LESSON, now, list, l, nxt, today, at(l.start), at(l.end))
                } else {
                    val (date, first) = nextSchoolDay(today)
                    Status(Kind.LESSON, now, list, l, first, date, at(l.start), at(l.end))
                }
            }
            val nxt = list.getOrNull(i + 1)
            if (nxt != null && sec >= l.end * 60 && sec < nxt.start * 60) {
                return Status(Kind.BREAK, now, list, null, nxt, today, at(l.end), at(nxt.start), previous = l)
            }
        }
        return after(Kind.AFTER)
    }
}

enum class Kind { LESSON, BREAK, BEFORE, AFTER, WEEKEND }

data class Status(
    val kind: Kind,
    val now: LocalDateTime,
    /** Уроки сегодняшнего дня (пусто в выходной). */
    val today: List<Lesson>,
    /** Идущий сейчас урок (только для LESSON). */
    val current: Lesson?,
    /** Следующий урок — сегодня или в ближайший учебный день. */
    val next: Lesson?,
    val nextDate: LocalDate,
    /** Начало текущего периода (урока/перемены) — для прогресса. */
    val periodStart: LocalDateTime?,
    /** Конец периода: конец урока, начало следующего урока и т.п. */
    val periodEnd: LocalDateTime,
    val previous: Lesson? = null,
) {
    val nextIsToday: Boolean get() = nextDate == now.toLocalDate()

    /** Прогресс текущего периода 0..1 (или null, если периода нет). */
    val progress: Float?
        get() {
            val s = periodStart ?: return null
            val total = java.time.Duration.between(s, periodEnd).seconds.toFloat()
            if (total <= 0f) return null
            val done = java.time.Duration.between(s, now).seconds.toFloat()
            return (done / total).coerceIn(0f, 1f)
        }

    val secondsLeft: Long get() = java.time.Duration.between(now, periodEnd).seconds.coerceAtLeast(0)

    /** Сколько уроков сегодня уже прошло полностью. */
    val doneCount: Int get() {
        val sec = now.toLocalTime().toSecondOfDay()
        return today.count { it.end * 60 <= sec }
    }

    val dayEnd: Int? get() = today.lastOrNull()?.end

    /** Подпись для следующего учебного дня: «завтра», «в понедельник»… */
    fun nextDayLabel(): String {
        val days = java.time.temporal.ChronoUnit.DAYS.between(now.toLocalDate(), nextDate)
        return when (days) {
            0L -> "сегодня"
            1L -> "завтра"
            else -> when (nextDate.dayOfWeek) {
                DayOfWeek.MONDAY -> "в понедельник"
                DayOfWeek.TUESDAY -> "во вторник"
                DayOfWeek.WEDNESDAY -> "в среду"
                DayOfWeek.THURSDAY -> "в четверг"
                DayOfWeek.FRIDAY -> "в пятницу"
                DayOfWeek.SATURDAY -> "в субботу"
                DayOfWeek.SUNDAY -> "в воскресенье"
            }
        }
    }
}

/** «1 ч 05 мин», «12 мин», «меньше минуты». */
fun humanDuration(seconds: Long): String {
    val m = (seconds + 59) / 60
    val h = m / 60
    val mm = m % 60
    return when {
        seconds < 60 -> "меньше минуты"
        h >= 24 -> "${h / 24} д ${h % 24} ч"
        h > 0 -> "$h ч %02d мин".format(mm)
        else -> "$mm мин"
    }
}
