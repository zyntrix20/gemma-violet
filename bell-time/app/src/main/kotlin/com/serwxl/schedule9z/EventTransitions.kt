package com.serwxl.schedule9z

import android.content.Context

/**
 * Remembers which of the two card copies ("slots") a widget shows and for which event.
 * When the event changes (break → lesson, lesson → break, lessons over, a new day…) the other
 * slot gets the new content and the card flipper slides it in. Within the same event (every
 * minute of a lesson) the slot stays, so nothing moves.
 */
object EventTransitions {
    private const val PREFS = "schedule9z_widget_prefs"
    /** The in-app preview lives only while the screen is open: kept in memory. */
    const val PREVIEW = "preview"

    private val memory = HashMap<String, Pair<String, Int>>()

    /** Short key of "what is happening": changes exactly when the card should animate. */
    fun eventKey(state: ScheduleState, today: java.time.LocalDate): String = when (state) {
        is ScheduleState.InLesson -> "lesson|$today|${state.index}"
        is ScheduleState.OnBreak -> "break|$today|${state.next.number}"
        is ScheduleState.BeforeFirst -> "morning|$today"
        is ScheduleState.DayOver -> "over|$today"
        is ScheduleState.DayOff -> "off|$today"
        ScheduleState.NoSchedule -> "none"
    }

    /** Slot (0 or 1) to fill and show for [event] on the widget [owner]. */
    @Synchronized
    fun slotFor(context: Context, owner: String, event: String): Int {
        val (lastEvent, lastSlot) = if (owner == PREVIEW) {
            memory[owner] ?: Pair(null, 0)
        } else {
            val p = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            Pair(p.getString("event_$owner", null), p.getInt("slot_$owner", 0))
        }
        if (lastEvent == event) return lastSlot
        // The very first render has nothing to animate from: keep slot 0.
        val slot = if (lastEvent == null) lastSlot else 1 - lastSlot
        if (owner == PREVIEW) {
            memory[owner] = Pair(event, slot)
        } else {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putString("event_$owner", event).putInt("slot_$owner", slot).apply()
        }
        return slot
    }

    /** The widget was removed: forget it. */
    fun forget(context: Context, owner: String) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .remove("event_$owner").remove("slot_$owner").apply()
    }
}
