package com.serwxl.schedule9z

import android.app.Application

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        // The interface language must be known before the first screen or widget is drawn.
        AppLanguage.syncOnStart(this)
        // Alarms are lost on app update / force stop: keep the morning summary planned.
        MorningNotifier.reschedule(this)
    }
}
