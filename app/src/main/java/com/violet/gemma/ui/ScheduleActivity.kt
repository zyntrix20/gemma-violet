package com.violet.gemma.ui

import android.app.AlarmManager
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.violet.gemma.schedule.Kind
import com.violet.gemma.schedule.Lesson
import com.violet.gemma.schedule.Status
import com.violet.gemma.schedule.Timetable
import com.violet.gemma.schedule.fmt
import com.violet.gemma.schedule.humanDuration
import com.violet.gemma.ui.theme.VColors
import com.violet.gemma.ui.theme.VioletTheme
import com.violet.gemma.widget.LessonWidgetProvider
import kotlinx.coroutines.delay
import java.time.DayOfWeek
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/** Полное расписание 9 «Ж»: открывается по нажатию на виджет. */
class ScheduleActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
        )
        setContent { VioletTheme { ScheduleScreen() } }
    }

    override fun onResume() {
        super.onResume()
        LessonWidgetProvider.updateAll(this)
    }
}

private fun kindColors(kind: Kind): Pair<Color, Color> = when (kind) {
    Kind.LESSON -> Color(0xFF7C3AED) to Color(0xFFC084FC)
    Kind.BREAK -> Color(0xFF059669) to Color(0xFF34D399)
    Kind.BEFORE -> Color(0xFFD97706) to Color(0xFFFBBF24)
    Kind.AFTER, Kind.WEEKEND -> Color(0xFF2563EB) to Color(0xFF60A5FA)
}

private fun countdown(sec: Long): String {
    val h = sec / 3600
    val m = (sec % 3600) / 60
    val s = sec % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%02d:%02d".format(m, s)
}

@Composable
private fun ScheduleScreen() {
    var now by remember { mutableStateOf(LocalDateTime.now()) }
    LaunchedEffect(Unit) {
        while (true) {
            now = LocalDateTime.now()
            delay(1000L - System.currentTimeMillis() % 1000L)
        }
    }
    val status = Timetable.status(now)
    val defaultDay = if (now.dayOfWeek in Timetable.schoolDays) now.dayOfWeek else status.nextDate.dayOfWeek
    var selected by remember { mutableStateOf(defaultDay) }

    Box(
        Modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(listOf(Color(0xFF1C0D33), VColors.Bg, VColors.Bg))
            )
    ) {
        LazyColumn(
            modifier = Modifier.fillMaxSize().statusBarsPadding(),
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 12.dp, bottom = 32.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item { Header(now) }
            item { HeroCard(status) }
            item { StatsRow(status) }
            item { ExactAlarmHint() }
            item { DayTabs(selected, now.dayOfWeek) { selected = it } }
            item { DaySummary(selected) }
            val lessons = Timetable.lessons(selected)
            val isToday = selected == now.dayOfWeek
            items(lessons, key = { "${selected}_${it.number}" }) { l ->
                val idx = l.number - 1
                Column {
                    LessonRow(l, status, isToday)
                    val nxt = lessons.getOrNull(idx + 1)
                    if (nxt != null) BreakRow(l, nxt, status, isToday)
                }
            }
            item {
                Text(
                    "8-й урок во вторник: время в таблице не указано, взято 13:30 – 14:10.",
                    color = VColors.Faint, fontSize = 11.sp,
                    modifier = Modifier.padding(top = 8.dp).navigationBarsPadding(),
                )
            }
        }
    }
}

@Composable
private fun Header(now: LocalDateTime) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("Расписание", color = VColors.Text, fontSize = 26.sp, fontWeight = FontWeight.Bold)
            Text(
                "${Timetable.CLASS_NAME} класс · ${Timetable.dayKz(now.dayOfWeek)} · " +
                    now.format(DateTimeFormatter.ofPattern("d.MM")),
                color = VColors.Muted, fontSize = 13.sp,
            )
        }
        Column(horizontalAlignment = Alignment.End) {
            Text(
                now.format(DateTimeFormatter.ofPattern("HH:mm")),
                color = VColors.Text, fontSize = 30.sp, fontWeight = FontWeight.Bold,
            )
            Text(
                now.format(DateTimeFormatter.ofPattern(":ss")),
                color = VColors.Accent, fontSize = 12.sp, fontFamily = FontFamily.Monospace,
            )
        }
    }
}

@Composable
private fun HeroCard(s: Status) {
    val (c1, c2) = kindColors(s.kind)
    val a1 by animateColorAsState(c1, tween(600), label = "c1")
    val a2 by animateColorAsState(c2, tween(600), label = "c2")
    val pulse = rememberInfiniteTransition(label = "pulse")
    val dotAlpha by pulse.animateFloat(
        initialValue = 1f, targetValue = 0.25f,
        animationSpec = infiniteRepeatable(tween(900), RepeatMode.Reverse), label = "dot",
    )

    val (chip, emoji, title, subtitle, label) = when (s.kind) {
        Kind.LESSON -> {
            val l = s.current!!
            Hero(
                "СЕЙЧАС · ${l.number} УРОК", l.info.emoji, l.subject,
                listOfNotNull(l.info.ru.takeIf { it != l.subject }, l.timeRange, l.room?.let { "каб. $it" })
                    .joinToString(" · "),
                "до звонка",
            )
        }
        Kind.BREAK -> {
            val l = s.next!!
            Hero(
                "ПЕРЕМЕНА · ${l.start - s.previous!!.end} МИН", l.info.emoji, l.subject,
                "Дальше ${l.number} урок · ${l.timeRange}" + (l.room?.let { " · каб. $it" } ?: ""),
                "до урока",
            )
        }
        Kind.BEFORE -> {
            val l = s.next!!
            Hero("ДОБРОЕ УТРО ☀️", l.info.emoji, l.subject, "Первый урок · ${l.timeRange}", "до начала")
        }
        Kind.AFTER, Kind.WEEKEND -> {
            val l = s.next!!
            Hero(
                if (s.kind == Kind.WEEKEND) "ВЫХОДНОЙ 🎮" else "УРОКИ ЗАКОНЧИЛИСЬ ✨",
                if (s.kind == Kind.WEEKEND) "🏖️" else "🏠",
                if (s.kind == Kind.WEEKEND) "Отдыхаем!" else "Свободное время",
                "${s.nextDayLabel().replaceFirstChar { it.uppercase() }}: ${l.info.emoji} ${l.subject} в ${fmt(l.start)}",
                "до уроков",
            )
        }
    }

    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(28.dp))
            .background(Brush.linearGradient(listOf(a1.copy(alpha = 0.55f), Color(0xFF1A0E2B), Color(0xFF12091F))))
            .border(BorderStroke(1.dp, a2.copy(alpha = 0.35f)), RoundedCornerShape(28.dp))
            .padding(18.dp)
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier
                    .clip(RoundedCornerShape(50))
                    .background(Color.White.copy(alpha = 0.12f))
                    .padding(horizontal = 10.dp, vertical = 4.dp)
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.size(7.dp).alpha(dotAlpha).clip(CircleShape).background(a2))
                    Spacer(Modifier.width(6.dp))
                    Text(chip, color = VColors.Text, fontSize = 11.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp)
                }
            }
        }
        Spacer(Modifier.height(14.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text(emoji, fontSize = 40.sp)
                Spacer(Modifier.height(4.dp))
                Text(
                    title, color = Color.White, fontSize = 24.sp, fontWeight = FontWeight.Bold,
                    maxLines = 2, overflow = TextOverflow.Ellipsis, lineHeight = 28.sp,
                )
                Spacer(Modifier.height(4.dp))
                Text(subtitle, color = VColors.Muted, fontSize = 13.sp, lineHeight = 18.sp)
            }
            Spacer(Modifier.width(12.dp))
            RingTimer(s.progress, countdown(s.secondsLeft), label, a1, a2)
        }
        if (s.kind == Kind.LESSON || s.kind == Kind.BREAK) {
            Spacer(Modifier.height(14.dp))
            val after = when (s.kind) {
                Kind.LESSON -> s.next?.takeIf { s.nextIsToday }
                else -> s.next?.let { s.today.getOrNull(it.number) }
            }
            Row(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(16.dp))
                    .background(Color.White.copy(alpha = 0.07f))
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(if (s.kind == Kind.LESSON) "Далее" else "Потом", color = VColors.Faint, fontSize = 12.sp)
                Spacer(Modifier.width(10.dp))
                if (after != null) {
                    Text(after.info.emoji, fontSize = 16.sp)
                    Spacer(Modifier.width(6.dp))
                    Text(
                        after.subject, color = VColors.Text, fontSize = 14.sp, fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                    Text(fmt(after.start), color = VColors.Muted, fontSize = 13.sp, fontFamily = FontFamily.Monospace)
                } else {
                    Text(
                        "Это последний урок 🎉", color = VColors.Text, fontSize = 14.sp,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }
    }
}

private data class Hero(val chip: String, val emoji: String, val title: String, val subtitle: String, val label: String)

@Composable
private fun RingTimer(progress: Float?, time: String, label: String, c1: Color, c2: Color) {
    val p by animateFloatAsState(progress ?: 0f, tween(800), label = "ring")
    Box(Modifier.size(112.dp), contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize()) {
            val stroke = 10.dp.toPx()
            val inset = stroke / 2
            val arcSize = Size(size.width - stroke, size.height - stroke)
            drawArc(
                color = Color.White.copy(alpha = 0.08f), startAngle = 0f, sweepAngle = 360f, useCenter = false,
                topLeft = Offset(inset, inset), size = arcSize, style = Stroke(stroke),
            )
            if (progress != null) {
                drawArc(
                    brush = Brush.sweepGradient(listOf(c1, c2, c1)),
                    startAngle = -90f, sweepAngle = 360f * p, useCenter = false,
                    topLeft = Offset(inset, inset), size = arcSize, style = Stroke(stroke, cap = StrokeCap.Round),
                )
            }
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(
                time, color = Color.White,
                fontSize = if (time.length > 5) 17.sp else 22.sp,
                fontWeight = FontWeight.Bold, fontFamily = FontFamily.Monospace,
            )
            Text(label, color = VColors.Muted, fontSize = 10.sp)
            if (progress != null) {
                Text("${(progress * 100).toInt()}%", color = c2, fontSize = 10.sp, fontWeight = FontWeight.Bold)
            }
        }
    }
}

@Composable
private fun StatsRow(s: Status) {
    val today = s.today
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
        if (today.isNotEmpty()) {
            val left = today.size - s.doneCount
            Stat("📚", "${today.size}", "уроков", Modifier.weight(1f))
            Stat("✅", "${s.doneCount}", "прошло", Modifier.weight(1f))
            Stat("⏳", "$left", "осталось", Modifier.weight(1f))
            val endSec = today.last().end * 60L - s.now.toLocalTime().toSecondOfDay()
            Stat(
                "🏁", fmt(today.last().end),
                if (endSec > 0) "через ${humanDuration(endSec)}" else "конец уроков",
                Modifier.weight(1.3f),
            )
        } else {
            Stat("🎮", "0", "уроков сегодня", Modifier.weight(1f))
            Stat("📅", Timetable.dayShort(s.nextDate.dayOfWeek), "след. учебный день", Modifier.weight(1f))
            Stat("⏰", fmt(s.next!!.start), "начало", Modifier.weight(1f))
        }
    }
}

@Composable
private fun Stat(icon: String, value: String, caption: String, modifier: Modifier = Modifier) {
    Column(
        modifier
            .clip(RoundedCornerShape(18.dp))
            .background(VColors.Surface2)
            .padding(horizontal = 10.dp, vertical = 10.dp)
    ) {
        Text(icon, fontSize = 16.sp)
        Spacer(Modifier.height(2.dp))
        Text(value, color = VColors.Text, fontSize = 18.sp, fontWeight = FontWeight.Bold, maxLines = 1)
        Text(caption, color = VColors.Faint, fontSize = 10.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
    }
}

@Composable
private fun ExactAlarmHint() {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return
    val context = LocalContext.current
    val am = context.getSystemService(AlarmManager::class.java)
    if (am.canScheduleExactAlarms()) return
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(Color(0x33FBBF24))
            .clickable {
                context.startActivity(
                    Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:${context.packageName}"))
                )
            }
            .padding(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text("⏰", fontSize = 18.sp)
        Spacer(Modifier.width(10.dp))
        Text(
            "Разрешите «Будильники и напоминания», чтобы виджет переключал уроки точно по звонку",
            color = VColors.Text, fontSize = 12.sp, modifier = Modifier.weight(1f),
        )
    }
}

@Composable
private fun DayTabs(selected: DayOfWeek, today: DayOfWeek, onSelect: (DayOfWeek) -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(VColors.Surface)
            .padding(4.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Timetable.schoolDays.forEach { d ->
            val sel = d == selected
            val bg by animateColorAsState(if (sel) VColors.Primary else Color.Transparent, tween(250), label = "tab")
            Column(
                Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(14.dp))
                    .background(bg)
                    .clickable { onSelect(d) }
                    .padding(vertical = 8.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    Timetable.dayShort(d), color = if (sel) Color.White else VColors.Muted,
                    fontSize = 14.sp, fontWeight = FontWeight.Bold,
                )
                Box(
                    Modifier
                        .padding(top = 3.dp)
                        .size(5.dp)
                        .clip(CircleShape)
                        .background(if (d == today) VColors.Accent else Color.Transparent)
                )
            }
        }
    }
}

@Composable
private fun DaySummary(day: DayOfWeek) {
    val list = Timetable.lessons(day)
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(horizontal = 4.dp)) {
        Column(Modifier.weight(1f)) {
            Text(Timetable.dayKz(day), color = VColors.Text, fontSize = 18.sp, fontWeight = FontWeight.Bold)
            Text(Timetable.dayRu(day), color = VColors.Faint, fontSize = 12.sp)
        }
        if (list.isNotEmpty()) {
            Text(
                "${list.size} уроков · ${fmt(list.first().start)}–${fmt(list.last().end)}",
                color = VColors.Muted, fontSize = 12.sp,
            )
        }
    }
}

@Composable
private fun LessonRow(l: Lesson, s: Status, isToday: Boolean) {
    val sec = s.now.toLocalTime().toSecondOfDay()
    val isNow = isToday && s.current?.number == l.number
    val isNext = isToday && s.current == null && s.nextIsToday && s.next?.number == l.number
    val isPast = isToday && l.end * 60 <= sec
    val info = l.info
    val accent = Color(info.color)
    val shape = RoundedCornerShape(20.dp)

    Row(
        Modifier
            .fillMaxWidth()
            .alpha(if (isPast) 0.45f else 1f)
            .clip(shape)
            .background(
                when {
                    isNow -> Brush.horizontalGradient(listOf(Color(0x997C3AED), Color(0x33C084FC)))
                    isNext -> Brush.horizontalGradient(listOf(Color(0x3334D399), Color(0x1134D399)))
                    else -> Brush.horizontalGradient(listOf(VColors.Surface2, VColors.Surface2))
                }
            )
            .then(
                if (isNow) Modifier.border(1.dp, VColors.Accent.copy(alpha = 0.6f), shape)
                else if (isNext) Modifier.border(1.dp, Color(0x6634D399), shape)
                else Modifier
            )
            .padding(horizontal = 12.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.width(4.dp).height(44.dp).clip(RoundedCornerShape(2.dp)).background(accent))
        Spacer(Modifier.width(10.dp))
        Column(Modifier.width(52.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text("${l.number}", color = if (isNow) Color.White else VColors.Muted, fontSize = 16.sp, fontWeight = FontWeight.Bold)
            Text(fmt(l.start), color = VColors.Muted, fontSize = 11.sp, fontFamily = FontFamily.Monospace)
            Text(fmt(l.end), color = VColors.Faint, fontSize = 11.sp, fontFamily = FontFamily.Monospace)
        }
        Spacer(Modifier.width(8.dp))
        Box(
            Modifier.size(42.dp).clip(RoundedCornerShape(14.dp)).background(accent.copy(alpha = 0.18f)),
            contentAlignment = Alignment.Center,
        ) { Text(info.emoji, fontSize = 22.sp) }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(
                l.subject, color = Color.White, fontSize = 15.sp, fontWeight = FontWeight.SemiBold,
                maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
            Text(
                listOfNotNull(info.ru.takeIf { it != l.subject }, l.room?.let { "каб. $it" }, "${l.duration} мин")
                    .joinToString(" · "),
                color = VColors.Muted, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
            if (isNow) {
                Spacer(Modifier.height(6.dp))
                val p = s.progress ?: 0f
                Box(Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp)).background(Color.White.copy(alpha = 0.12f))) {
                    Box(
                        Modifier.fillMaxWidth(p).height(4.dp).clip(RoundedCornerShape(2.dp))
                            .background(Brush.horizontalGradient(listOf(VColors.Primary, VColors.Accent)))
                    )
                }
            }
        }
        when {
            isNow -> Badge("СЕЙЧАС", VColors.Accent)
            isNext -> Badge("СЛЕД.", Color(0xFF34D399))
            isPast -> Text("✓", color = VColors.Faint, fontSize = 16.sp)
        }
    }
}

@Composable
private fun Badge(text: String, color: Color) {
    Box(
        Modifier
            .padding(start = 8.dp)
            .clip(RoundedCornerShape(50))
            .background(color.copy(alpha = 0.18f))
            .padding(horizontal = 8.dp, vertical = 3.dp)
    ) {
        Text(text, color = color, fontSize = 10.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.5.sp)
    }
}

@Composable
private fun BreakRow(prev: Lesson, next: Lesson, s: Status, isToday: Boolean) {
    val active = isToday && s.kind == Kind.BREAK && s.previous?.number == prev.number
    Row(
        Modifier.fillMaxWidth().padding(vertical = 6.dp, horizontal = 30.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        val lineColor = if (active) Color(0xFF34D399) else VColors.Outline
        Box(Modifier.weight(1f).height(1.dp).background(lineColor))
        Text(
            if (active) "  ☕ перемена · ещё ${countdown(s.secondsLeft)}  " else "  перемена ${next.start - prev.end} мин  ",
            color = if (active) Color(0xFF34D399) else VColors.Faint,
            fontSize = 11.sp, fontWeight = if (active) FontWeight.Bold else FontWeight.Normal,
        )
        Box(Modifier.weight(1f).height(1.dp).background(lineColor))
    }
}
