package com.serwxl.schedule9z

import android.app.PendingIntent
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RadialGradient
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.Shader
import android.os.Build
import android.os.SystemClock
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.TypefaceSpan
import android.view.View
import android.widget.RemoteViews
import java.time.Duration
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import kotlin.math.roundToInt

/** Builds the widget RemoteViews. Used both by the home-screen widget and the in-app preview. */
object WidgetRenderer {

    private const val CORNER_DP = 24f

    /** Android 12+ launchers round widgets with a system radius: match it, so corners never double up. */
    private fun cornerDp(context: Context): Float {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val res = context.resources
            val px = try {
                res.getDimension(android.R.dimen.system_app_widget_background_radius)
            } catch (_: Exception) {
                0f
            }
            if (px > 0f) return px / res.displayMetrics.density
        }
        return CORNER_DP
    }

    /** Ids of one copy of the card content (see [EventTransitions]). */
    private class Card(
        val root: Int,
        val topLabel: Int,
        val chrono: Int,
        val bigMinutes: Int,
        val subFlipper: Int,
        val sub1: Int,
        val sub2: Int,
        val progress: Int,
        val footer: Int
    )

    private val CARDS = arrayOf(
        Card(
            R.id.cardSlotA, R.id.tvRightTopLabel, R.id.chronoBig, R.id.tvBigMinutes, R.id.subFlipper,
            R.id.tvRightSubLabel, R.id.tvRightSubLabel2, R.id.progressLesson, R.id.tvRightFooter
        ),
        Card(
            R.id.cardSlotB, R.id.tvRightTopLabelB, R.id.chronoBigB, R.id.tvBigMinutesB, R.id.subFlipperB,
            R.id.tvRightSubLabelB, R.id.tvRightSubLabel2B, R.id.progressLessonB, R.id.tvRightFooterB
        )
    )

    /** Below this width the lesson list is hidden and the card fills the widget. */
    private const val COMPACT_WIDTH_DP = 250
    private const val MAX_BITMAP_SIDE = 720

    private class Background(val bitmap: Bitmap, val style: WidgetStyle)

    // Small caches: re-drawing the background every minute is pointless when nothing changed.
    private val backgroundCache = LinkedHashMap<String, Background>()
    private var sourceKey: String? = null
    private var sourceBitmap: Bitmap? = null

    @Synchronized
    fun clearCaches() {
        backgroundCache.clear()
        sourceKey = null
        sourceBitmap = null
    }

    @Synchronized
    private fun loadSource(context: Context, id: String): Bitmap? {
        val file = BackgroundStore.file(context, id)
        val key = "${file.absolutePath}:${file.lastModified()}"
        if (key == sourceKey) return sourceBitmap
        val bmp = try { BitmapFactory.decodeFile(file.absolutePath) } catch (_: Throwable) { null }
        sourceKey = key
        sourceBitmap = bmp
        return bmp
    }

    @Synchronized
    private fun background(context: Context, s: WidgetSettings, widthDp: Int, heightDp: Int): Background {
        val density = context.resources.displayMetrics.density
        val wPx = minOf(MAX_BITMAP_SIDE, (widthDp * density).roundToInt()).coerceAtLeast(60)
        val hPx = (wPx.toFloat() * heightDp / widthDp.coerceAtLeast(1)).roundToInt().coerceIn(30, MAX_BITMAP_SIDE * 2)
        val bgFile = s.backgroundId?.let { BackgroundStore.file(context, it) }
        val key = listOf(s.theme.idKey, s.backgroundId, bgFile?.lastModified(), s.dimPercent, wPx, hPx)
            .joinToString("|")
        backgroundCache[key]?.let { return it }

        val pxPerDp = wPx.toFloat() / widthDp.coerceAtLeast(1)
        val content = Bitmap.createBitmap(wPx, hPx, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(content)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)

        val source = s.backgroundId?.let { loadSource(context, it) }
        val style: WidgetStyle
        val strokeColor: Int
        if (source != null) {
            // Center-crop the picture to the widget proportions.
            val aspect = wPx.toFloat() / hPx
            var cw = source.width
            var ch = (cw / aspect).roundToInt()
            if (ch > source.height) {
                ch = source.height
                cw = (ch * aspect).roundToInt().coerceAtMost(source.width)
            }
            val cx = (source.width - cw) / 2
            val cy = (source.height - ch) / 2
            canvas.drawBitmap(source, Rect(cx, cy, cx + cw, cy + ch), RectF(0f, 0f, wPx.toFloat(), hPx.toFloat()), paint)
            if (s.dimPercent > 0) {
                canvas.drawColor(Color.argb(s.dimPercent * 255 / 100, 0, 0, 0))
            }
            // Readable colors are always taken from the (darkened) picture itself;
            // if needed, extra darkening is drawn onto it so every text stays readable.
            style = AutoPalette.forPicture(content)
            strokeColor = if (style.isLightBackground) Color.argb(0x22, 0, 0, 0) else Color.argb(0x2E, 255, 255, 255)
        } else {
            val t = s.theme
            paint.shader = LinearGradient(0f, 0f, 0f, hPx.toFloat(), t.bgTop, t.bgBottom, Shader.TileMode.CLAMP)
            canvas.drawRect(0f, 0f, wPx.toFloat(), hPx.toFloat(), paint)
            if (t.glowAlpha > 0) {
                val glow = (t.style.accent and 0x00FFFFFF) or (t.glowAlpha shl 24)
                paint.shader = RadialGradient(
                    wPx * 0.95f, 0f, wPx * 0.75f, glow, glow and 0x00FFFFFF, Shader.TileMode.CLAMP
                )
                canvas.drawRect(0f, 0f, wPx.toFloat(), hPx.toFloat(), paint)
            }
            paint.shader = null
            style = t.style
            strokeColor = t.stroke
        }

        // Round the corners like the widget itself (the system radius on Android 12+) and draw a thin border.
        val radius = cornerDp(context) * pxPerDp
        val out = Bitmap.createBitmap(wPx, hPx, Bitmap.Config.ARGB_8888)
        val oc = Canvas(out)
        val p = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        val rect = RectF(0f, 0f, wPx.toFloat(), hPx.toFloat())
        oc.drawRoundRect(rect, radius, radius, p)
        p.xfermode = PorterDuffXfermode(PorterDuff.Mode.SRC_IN)
        oc.drawBitmap(content, 0f, 0f, p)
        content.recycle()
        val sw = (1.2f * pxPerDp).coerceAtLeast(1f)
        val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            this.style = Paint.Style.STROKE
            strokeWidth = sw
            color = strokeColor
        }
        rect.inset(sw / 2, sw / 2)
        oc.drawRoundRect(rect, radius - sw / 2, radius - sw / 2, stroke)

        val result = Background(out, style)
        backgroundCache[key] = result
        while (backgroundCache.size > 4) backgroundCache.remove(backgroundCache.keys.first())
        return result
    }

    // One lesson line ≈ 12sp text * 1.22 spacing + font metrics; header + paddings ≈ 58dp.
    private const val ROW_DP = 17f
    private const val CHROME_DP = 58

    /** How many lesson lines fit in the left column for this widget height. */
    private fun visibleRows(context: Context, heightDp: Int): Int {
        val fontScale = context.resources.configuration.fontScale.coerceAtLeast(0.5f)
        return ((heightDp - CHROME_DP) / (ROW_DP * fontScale)).toInt().coerceIn(3, 12)
    }

    /** Widget height (dp) needed to show [rows] lessons without cutting. */
    fun heightForRows(rows: Int, fontScale: Float): Int =
        CHROME_DP + kotlin.math.ceil(rows * ROW_DP * fontScale).toInt()

    /**
     * Fills the lesson list: one row per lesson, always one line (long names end with "…"),
     * times in one aligned column.
     * - current lesson: accent bar + accent time + bold name;
     * - the next lesson (morning / break): bright name, so it is clear what comes next;
     * - finished lessons: dimmed.
     */
    private fun fillLessons(
        context: Context,
        views: RemoteViews,
        lessons: List<LessonItem>,
        activeIndex: Int,
        now: LocalTime?,
        maxRows: Int,
        st: WidgetStyle
    ) {
        views.removeAllViews(R.id.lessonsList)
        if (lessons.isEmpty()) {
            val row = RemoteViews(context.packageName, R.layout.widget_lesson_row)
            row.setViewVisibility(R.id.rowIndicator, View.GONE)
            row.setViewVisibility(R.id.rowTime, View.GONE)
            row.setViewVisibility(R.id.rowDot, View.GONE)
            row.setTextViewText(R.id.rowTitle, if (Schedule.isEmpty) Texts.current.scheduleEmpty else Texts.current.noLessons)
            row.setTextColor(R.id.rowTitle, st.textSecondary)
            views.addView(R.id.lessonsList, row)
            return
        }
        val nextIndex = if (activeIndex < 0 && now != null) lessons.indexOfFirst { now.isBefore(it.start) } else -1
        // Short widget: show a window around the current / next lesson.
        val focus = when {
            activeIndex >= 0 -> activeIndex
            nextIndex >= 0 -> nextIndex
            now != null -> lessons.lastIndex
            else -> 0
        }
        val from = if (lessons.size <= maxRows) 0 else (focus - 1).coerceIn(0, lessons.size - maxRows)
        val to = minOf(lessons.size, from + maxRows)

        for (i in from until to) {
            val item = lessons[i]
            val isCurrent = i == activeIndex
            val isNext = i == nextIndex
            val isPast = !isCurrent && now != null && !now.isBefore(item.end)

            val row = RemoteViews(context.packageName, R.layout.widget_lesson_row)
            row.setViewVisibility(R.id.rowIndicator, if (isCurrent) View.VISIBLE else View.INVISIBLE)
            if (isCurrent) row.setInt(R.id.rowIndicator, "setColorFilter", st.accent or 0xFF000000.toInt())

            row.setTextViewText(R.id.rowTime, item.start.format(Schedule.timeFormat))
            // Subject colour; finished lessons keep only a faint trace of it.
            row.setInt(R.id.rowDot, "setColorFilter", dotColor(item.subject, st))
            row.setInt(R.id.rowDot, "setImageAlpha", if (isPast) 0x55 else 0xFF)
            row.setTextColor(
                R.id.rowTime,
                when {
                    isCurrent -> st.accent
                    isNext -> st.textSecondary
                    else -> st.textMuted
                }
            )

            val title = SpannableStringBuilder(item.title)
            if (isCurrent) {
                // Medium weight reads cleaner than synthetic bold at this size.
                title.setSpan(TypefaceSpan("sans-serif-medium"), 0, title.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
            row.setTextViewText(R.id.rowTitle, title)
            row.setTextColor(
                R.id.rowTitle,
                when {
                    isCurrent || isNext -> st.textPrimary
                    isPast -> st.textMuted
                    else -> st.textSecondary
                }
            )
            views.addView(R.id.lessonsList, row)
        }
    }

    /** Subject colour; on light pictures (dark text) it is deepened so yellow / lime stay visible. */
    private fun dotColor(subject: Subject, st: WidgetStyle): Int {
        if (!st.isLightBackground) return subject.color
        val hsv = FloatArray(3)
        Color.colorToHSV(subject.color, hsv)
        hsv[1] = (hsv[1] * 1.1f).coerceAtMost(1f)
        hsv[2] *= 0.72f
        return Color.HSVToColor(hsv)
    }

    /**
     * Big countdown. With seconds on, a Chronometer counts down by itself on the home screen
     * every second, so the remaining time is always exact even between widget updates.
     */
    private fun setCountdown(
        views: RemoteViews,
        c: Card,
        target: LocalDateTime,
        now: LocalDateTime,
        nowElapsed: Long,
        minutesLeft: Int,
        showSeconds: Boolean
    ) {
        if (showSeconds) {
            val remainingMs = Duration.between(now, target).toMillis().coerceAtLeast(0)
            views.setViewVisibility(c.bigMinutes, View.GONE)
            views.setViewVisibility(c.chrono, View.VISIBLE)
            views.setChronometerCountDown(c.chrono, true)
            views.setChronometer(c.chrono, nowElapsed + remainingMs, null, true)
        } else {
            showBigText(views, c, Schedule.formatMinutes(minutesLeft))
        }
    }

    private fun showBigText(views: RemoteViews, c: Card, text: String) {
        views.setChronometer(c.chrono, SystemClock.elapsedRealtime(), null, false)
        views.setViewVisibility(c.chrono, View.GONE)
        views.setViewVisibility(c.bigMinutes, View.VISIBLE)
        views.setTextViewText(c.bigMinutes, text)
    }

    /**
     * Fills the two lines of the sliding sub label. With one line the flipper is
     * effectively stopped (huge interval) and both children show the same text.
     */
    private fun setSubLines(views: RemoteViews, c: Card, first: String, second: String?) {
        views.setTextViewText(c.sub1, first)
        views.setTextViewText(c.sub2, second ?: first)
        views.setInt(c.subFlipper, "setFlipInterval", if (second != null) 4500 else Int.MAX_VALUE)
    }

    fun build(
        context: Context,
        settings: WidgetSettings,
        widthDp: Int,
        heightDp: Int,
        clickIntent: PendingIntent?,
        /**
         * Who is drawn (a widget id or [EventTransitions.PREVIEW]): when the event changes for it,
         * the card animates to the new one. null = no animation.
         */
        transitionOwner: String? = null,
        /** Moment to render (the current time; a parameter so tests can pass another one). */
        now: LocalDateTime = LocalDateTime.now()
    ): RemoteViews {
        val views = RemoteViews(context.packageName, R.layout.widget_schedule)
        val bg = background(context, settings, widthDp, heightDp)
        val st = bg.style

        // ---- Background & card ----
        views.setInt(android.R.id.background, "setBackgroundResource", 0)
        views.setImageViewBitmap(R.id.ivBg, bg.bitmap)
        views.setInt(R.id.ivCardFill, "setColorFilter", st.cardColor or 0xFF000000.toInt())
        views.setInt(R.id.ivCardFill, "setImageAlpha", st.cardAlpha)
        views.setInt(R.id.ivCardStroke, "setColorFilter", st.cardStrokeColor or 0xFF000000.toInt())
        views.setInt(R.id.ivCardStroke, "setImageAlpha", st.cardStrokeAlpha)

        // ---- Colors ----
        views.setTextColor(R.id.tvHeaderTitle, st.textPrimary)
        views.setTextColor(R.id.tvHeaderDate, st.textSecondary)
        for (k in CARDS) {
            views.setTextColor(k.topLabel, st.accent)
            views.setTextColor(k.bigMinutes, st.textPrimary)
            views.setTextColor(k.chrono, st.textPrimary)
            views.setTextColor(k.sub1, st.textSecondary)
            views.setTextColor(k.sub2, st.textSecondary)
            views.setTextColor(k.footer, st.textMuted)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                views.setColorStateList(k.progress, "setProgressTintList", ColorStateList.valueOf(st.accent))
                views.setColorStateList(
                    k.progress, "setProgressBackgroundTintList", ColorStateList.valueOf(st.progressTrack)
                )
            }
        }
        views.setInt(R.id.pulseDotA, "setColorFilter", st.accent or 0xFF000000.toInt())
        views.setInt(R.id.pulseDotB, "setColorFilter", st.accent or 0xFF000000.toInt())

        // ---- Content ----
        // One snapshot of "now" for everything, so the countdown and the state always agree.
        val nowDt = now
        val nowElapsed = SystemClock.elapsedRealtime()
        val today = nowDt.toLocalDate()
        val time = nowDt.toLocalTime()
        val lessons = Schedule.lessonsFor(today)
        val rows = visibleRows(context, heightDp)
        // Narrow widget: no room for names next to the card, so the card takes the whole width
        // (the weights of the remaining views decide the layout).
        views.setViewVisibility(R.id.lessonsList, if (widthDp < COMPACT_WIDTH_DP) View.GONE else View.VISIBLE)
        val state = Schedule.stateAt(today, time)
        val t = Texts.current

        // The event changed since the last update: the other card copy gets the new content
        // and slides in (the launcher plays the flipper animation), the old one leaves.
        val slot = if (transitionOwner == null) 0
        else EventTransitions.slotFor(context, transitionOwner, EventTransitions.eventKey(state, today))
        val c = CARDS[slot]
        views.setDisplayedChild(R.id.cardFlipper, slot)
        // The hidden copy stops its own countdown.
        val hidden = CARDS[1 - slot]
        views.setChronometer(hidden.chrono, SystemClock.elapsedRealtime(), null, false)
        fun hm(x: LocalTime) = x.format(Schedule.timeFormat)

        fun header(date: LocalDate) {
            views.setTextViewText(R.id.tvHeaderTitle, Schedule.headerTitle(today, date))
            views.setTextViewText(R.id.tvHeaderDate, Schedule.headerDate(today, date))
        }

        fun progress(value: Int?) {
            if (value == null) {
                views.setViewVisibility(c.progress, View.GONE)
            } else {
                views.setViewVisibility(c.progress, View.VISIBLE)
                views.setProgressBar(c.progress, 100, value, false)
            }
        }

        /** Lessons are over / day off: the widget already lives in the next school day. */
        fun showNextDay(next: NextDay?, topLabel: String, footer: String) {
            views.setViewVisibility(R.id.pulseDot, View.GONE)
            views.setTextViewText(c.topLabel, topLabel)
            // Nothing is counting down: no progress bar (the layout's placeholder must never show).
            progress(null)
            if (next == null) {
                header(today)
                fillLessons(context, views, emptyList(), -1, null, rows, st)
                showBigText(views, c, "—")
                setSubLines(views, c, t.noLessons, null)
                views.setTextViewText(c.footer, footer)
                return
            }
            val first = next.lessons.first()
            val last = next.lessons.last()
            header(next.date)
            fillLessons(context, views, next.lessons, -1, null, rows, st)
            // Big: when the next school day starts; the sub lines say which day and what lesson.
            showBigText(views, c, first.start.format(Schedule.timeFormat))
            setSubLines(views, c,
                "${Schedule.relativeDayShort(today, next.date)}: ${first.title}",
                t.dayLessons(next.lessons.size, first.start, last.end)
            )
            views.setTextViewText(c.footer, footer)
        }

        when (state) {
            is ScheduleState.InLesson -> {
                header(today)
                fillLessons(context, views, lessons, state.index, time, rows, st)
                views.setTextViewText(c.topLabel, t.stateLesson)
                setCountdown(views, c, today.atTime(state.lesson.end), nowDt, nowElapsed, state.minutesLeft, settings.showSeconds)
                val nextLesson = lessons.getOrNull(state.index + 1)
                setSubLines(views, c,
                    t.lessonOfTotal(state.lesson.title, state.lesson.number, state.total),
                    if (nextLesson != null) t.next(nextLesson.title) else t.lastLesson
                )
                views.setViewVisibility(R.id.pulseDot, View.VISIBLE)
                progress(state.progress)
                views.setTextViewText(c.footer, t.bellAt(hm(state.lesson.end)))
            }

            is ScheduleState.OnBreak -> {
                header(today)
                fillLessons(context, views, lessons, -1, time, rows, st)
                views.setTextViewText(c.topLabel, t.stateBreak)
                setCountdown(views, c, today.atTime(state.next.start), nowDt, nowElapsed, state.minutesLeft, settings.showSeconds)
                setSubLines(views, c,
                    t.next(state.next.title),
                    t.lessonNumber(state.next.number, state.total)
                )
                views.setViewVisibility(R.id.pulseDot, View.GONE)
                progress(state.progress)
                views.setTextViewText(c.footer, t.lessonAt(hm(state.next.start)))
            }

            is ScheduleState.BeforeFirst -> {
                header(today)
                fillLessons(context, views, lessons, -1, time, rows, st)
                views.setTextViewText(c.topLabel, t.stateMorning)
                setCountdown(views, c, today.atTime(state.first.start), nowDt, nowElapsed, state.minutesLeft, settings.showSeconds)
                setSubLines(views, c,
                    state.first.title,
                    t.dayLessons(state.total, state.first.start, state.last.end)
                )
                views.setViewVisibility(R.id.pulseDot, View.GONE)
                progress(null)
                views.setTextViewText(c.footer, t.firstLessonAt(hm(state.first.start)))
            }

            is ScheduleState.DayOver -> showNextDay(
                state.next,
                topLabel = t.stateDayOver,
                footer = t.wasToday(state.lessonsToday)
            )

            is ScheduleState.DayOff -> showNextDay(
                state.next,
                topLabel = if (state.kind == DayOffKind.WEEKEND) t.stateWeekend else t.stateNoLessons,
                footer = when {
                    state.next == null -> t.restWell
                    state.next.date == today.plusDays(1) -> t.toSchoolTomorrow
                    state.kind == DayOffKind.WEEKEND -> t.restWeekend
                    else -> t.restWell
                }
            )

            ScheduleState.NoSchedule -> {
                header(today)
                views.setViewVisibility(R.id.pulseDot, View.GONE)
                fillLessons(context, views, emptyList(), -1, null, rows, st)
                views.setTextViewText(c.topLabel, t.stateNoSchedule)
                showBigText(views, c, "—")
                setSubLines(views, c, t.lessonsNotAdded, null)
                progress(null)
                views.setTextViewText(c.footer, "")
            }
        }
        views.setContentDescription(android.R.id.background, Schedule.describe(today, state))
        if (clickIntent != null) views.setOnClickPendingIntent(android.R.id.background, clickIntent)
        return views
    }
}
