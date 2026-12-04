package com.serwxl.schedule9z

import android.animation.ArgbEvaluator
import android.animation.ValueAnimator
import android.app.TimePickerDialog
import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.text.format.DateFormat
import android.util.TypedValue
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.View
import android.view.ViewGroup
import android.view.animation.DecelerateInterpolator
import android.view.animation.OvershootInterpolator
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.materialswitch.MaterialSwitch
import com.google.android.material.slider.Slider
import com.google.android.material.snackbar.Snackbar
import java.time.LocalDateTime
import java.time.LocalTime
import java.util.concurrent.Executors
import kotlin.math.roundToInt

class MainActivity : AppCompatActivity() {

    private companion object {
        const val KEY_SWITCHING_LANGUAGE = "switching_language"
    }

    private lateinit var settings: WidgetSettings

    private lateinit var root: View
    private lateinit var previewHost: FrameLayout
    private lateinit var themeRow: LinearLayout
    private lateinit var bgRow: LinearLayout
    private lateinit var sliderDim: Slider
    private lateinit var tvDimValue: TextView
    private lateinit var swSeconds: MaterialSwitch
    private lateinit var exactAlarmCard: View
    private lateinit var previewStage: View
    private lateinit var tvPreviewCaption: TextView
    private lateinit var tvPreviewError: TextView

    private var stageAnimator: ValueAnimator? = null

    /** Full-screen loader that hides the screen reload while the language changes. */
    private var loadingOverlay: View? = null
    private var switchingLanguage = false

    private val io = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private var busy = false

    /** Re-renders the preview at the start of every minute, so the state flips exactly at the bell. */
    private val minuteTicker = object : Runnable {
        override fun run() {
            renderPreview(animate = false)
            val now = System.currentTimeMillis()
            main.postDelayed(this, 60_000 - now % 60_000 + 150)
        }
    }

    private lateinit var swMorning: MaterialSwitch
    private lateinit var btnMorningTime: Button

    /** Android 13+: the morning summary needs the notification permission. */
    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted: Boolean ->
        if (granted) {
            enableMorning(true)
        } else {
            swMorning.isChecked = false
            showMessage(getString(R.string.morning_denied))
        }
    }

    private val pickImage = registerForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri: Uri? ->
        if (uri != null) addBackground(uri)
    }

    private fun dp(v: Float): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics).roundToInt()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // First launch (or new terms): the Terms of Use must be accepted before anything else.
        if (!Terms.isAccepted(this)) {
            startActivity(Intent(this, TermsActivity::class.java))
            finish()
            return
        }
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(Color.TRANSPARENT)
        )
        setContentView(R.layout.activity_main)

        root = findViewById(R.id.main)
        val scroll = findViewById<View>(R.id.scroll)
        val header = findViewById<View>(R.id.header)
        val headerTop = header.paddingTop
        ViewCompat.setOnApplyWindowInsetsListener(root) { _, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            // Status bar space goes above the pinned showcase, navigation bar space below the settings.
            header.setPadding(header.paddingLeft, headerTop + bars.top, header.paddingRight, header.paddingBottom)
            root.setPadding(bars.left, 0, bars.right, 0)
            scroll.setPadding(0, 0, 0, bars.bottom)
            insets
        }
        // Soft shadow under the pinned showcase once the settings are scrolled under it.
        scroll.setOnScrollChangeListener { _, _, y, _, _ ->
            val target = if (y > 0) dp(6f).toFloat() else 0f
            if (header.translationZ != target) header.animate().translationZ(target).setDuration(150).start()
        }

        previewHost = findViewById(R.id.previewHost)
        tvPreviewError = findViewById(R.id.tvPreviewError)
        sizePreviewToFitWidget()
        themeRow = findViewById(R.id.themeRow)
        bgRow = findViewById(R.id.bgRow)
        sliderDim = findViewById(R.id.sliderDim)
        tvDimValue = findViewById(R.id.tvDimValue)
        swSeconds = findViewById(R.id.swSeconds)
        exactAlarmCard = findViewById(R.id.exactAlarmCard)
        previewStage = findViewById(R.id.previewStage)
        tvPreviewCaption = findViewById(R.id.tvPreviewCaption)

        settings = SettingsStore.load(this)
        setupLanguageChips()
        setupStageAnimation()

        // ---- Dim slider: preview follows the finger, the widget updates on release ----
        sliderDim.value = settings.dimPercent.toFloat()
        tvDimValue.text = getString(R.string.dim_value, settings.dimPercent)
        sliderDim.addOnChangeListener { _, value, fromUser ->
            tvDimValue.text = getString(R.string.dim_value, value.roundToInt())
            if (fromUser) {
                settings = settings.copy(dimPercent = value.roundToInt())
                sliderDim.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK)
                renderPreview(animate = false)
            }
        }
        sliderDim.addOnSliderTouchListener(object : Slider.OnSliderTouchListener {
            override fun onStartTrackingTouch(slider: Slider) {}
            override fun onStopTrackingTouch(slider: Slider) = commit(refreshControls = false)
        })

        swSeconds.isChecked = settings.showSeconds
        swSeconds.setOnCheckedChangeListener { v, checked ->
            if (checked != settings.showSeconds) {
                v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
                settings = settings.copy(showSeconds = checked)
                commit(refreshControls = false)
            }
        }

        setupMorning()

        findViewById<Button>(R.id.btnGrantExactAlarm).setOnClickListener {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                try {
                    startActivity(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:$packageName")))
                } catch (_: Exception) {
                    startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")))
                }
            }
        }

        val btnAddWidget = findViewById<Button>(R.id.btnAddWidget)
        val wm = AppWidgetManager.getInstance(this)
        if (wm?.isRequestPinAppWidgetSupported == true) {
            btnAddWidget.setOnClickListener {
                wm.requestPinAppWidget(ComponentName(this, ScheduleWidgetProvider::class.java), null, null)
            }
        } else {
            btnAddWidget.visibility = View.GONE
        }

        // Preview width depends on the screen: render once the layout is measured.
        previewHost.addOnLayoutChangeListener { _, l, _, r, _, ol, _, or, _ ->
            if (r - l != or - ol) previewHost.post { renderPreview(animate = false) }
        }

        buildThemeRow()
        buildBackgroundRow()
        updateDependentControls()

        if (savedInstanceState == null) playEntryAnimation()

        if (savedInstanceState?.getBoolean(KEY_SWITCHING_LANGUAGE) == true) {
            // Recreated after a language change: start under the same loader, reveal once laid out.
            showLoading(AppLanguage.load(this).switchingText, fadeIn = false)
            previewHost.post { hideLoading() }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putBoolean(KEY_SWITCHING_LANGUAGE, switchingLanguage)
    }

    override fun onResume() {
        super.onResume()
        exactAlarmCard.visibility =
            if (ScheduleWidgetProvider.canTickExactly(this)) View.GONE else View.VISIBLE
        ScheduleWidgetProvider.updateAllWidgets(this)
        main.removeCallbacks(minuteTicker)
        minuteTicker.run()
        stageAnimator?.let { if (it.isPaused) it.resume() else if (!it.isStarted) it.start() }
    }

    override fun onPause() {
        super.onPause()
        main.removeCallbacks(minuteTicker)
        stageAnimator?.pause()
    }

    override fun onDestroy() {
        super.onDestroy()
        stageAnimator?.cancel()
        io.shutdown()
    }

    // ------------------------------------------------------------------ state

    /** Saves the settings, refreshes the preview and every widget on the home screen. */
    private fun commit(refreshControls: Boolean = true) {
        SettingsStore.save(this, settings)
        renderPreview(animate = true)
        ScheduleWidgetProvider.updateAllWidgets(this)
        if (refreshControls) {
            buildThemeRow(popSelected = true)
            buildBackgroundRow(popSelected = true)
        }
        updateDependentControls()
    }

    /** Dimming only makes sense with a picture. */
    private fun updateDependentControls() {
        val hasPicture = settings.backgroundId != null
        sliderDim.isEnabled = hasPicture
        val alpha = if (hasPicture) 1f else 0.45f
        for (v in listOf(sliderDim, tvDimValue)) {
            v.animate().alpha(alpha).setDuration(200).start()
        }
    }

    /**
     * The preview gets the height a real widget needs to show every lesson of the longest day,
     * so the showcase is never cut.
     */
    private fun sizePreviewToFitWidget() {
        val maxLessons = Schedule.maxLessonsPerDay.coerceAtLeast(3)
        val fontScale = resources.configuration.fontScale.coerceAtLeast(0.5f)
        val heightDp = WidgetRenderer.heightForRows(maxLessons, fontScale) + 6
        previewHost.layoutParams = previewHost.layoutParams.apply { height = dp(heightDp.toFloat()) }
    }

    /**
     * Says in words what is happening right now, e.g.
     * "Сейчас · Чт, 3 декабря, 10:22\nИдёт 3-й урок «Иностранный язык», до звонка 12 мин".
     */
    private fun updateCaption(moment: LocalDateTime) {
        val state = Schedule.stateAt(moment.toLocalDate(), moment.toLocalTime())
        val what = Schedule.describe(moment.toLocalDate(), state)
        tvPreviewCaption.text = getString(R.string.preview_caption_now, Schedule.formatMoment(moment), what)
    }

    /** Renders the real widget into the preview; [animate] cross-fades from the old picture. */
    private fun renderPreview(animate: Boolean = false) {
        val w = previewHost.width
        if (w <= 0) return
        val density = resources.displayMetrics.density
        val widthDp = (w / density).roundToInt()
        val heightDp = (previewHost.height / density).roundToInt().coerceAtLeast(120)
        val moment = LocalDateTime.now()
        updateCaption(moment)
        val old = (0 until previewHost.childCount).map { previewHost.getChildAt(it) }
        val fresh = try {
            val views = WidgetRenderer.build(
                applicationContext, settings, widthDp, heightDp, null,
                transitionOwner = EventTransitions.PREVIEW, now = moment
            )
            if (!animate && old.size == 1) {
                // Same views updated in place, like the launcher does: when the bell rings
                // the card plays the same event animation as on the home screen.
                val reapplied = try {
                    views.reapply(applicationContext, old[0])
                    true
                } catch (_: Throwable) {
                    false // e.g. an old layout: inflate it anew below
                }
                if (reapplied) {
                    tvPreviewError.visibility = View.GONE
                    return
                }
            }
            // Inflate with the application context: the activity inflater is hooked by AppCompat,
            // the application one gives exactly the views the launcher creates.
            views.apply(applicationContext, previewHost)
        } catch (t: Throwable) {
            // The preview must never crash the settings screen — show what went wrong instead.
            previewHost.removeAllViews()
            tvPreviewError.text = getString(
                R.string.preview_unavailable, t.javaClass.simpleName + (t.message?.let { " — $it" } ?: "")
            )
            tvPreviewError.visibility = View.VISIBLE
            return
        }
        tvPreviewError.visibility = View.GONE
        val params = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)

        if (!animate || old.isEmpty()) {
            previewHost.removeAllViews()
            previewHost.addView(fresh, params)
            return
        }
        fresh.alpha = 0f
        fresh.scaleX = 0.97f
        fresh.scaleY = 0.97f
        previewHost.addView(fresh, params)
        fresh.animate().alpha(1f).scaleX(1f).scaleY(1f)
            .setDuration(280).setInterpolator(DecelerateInterpolator()).start()
        for (v in old) {
            v.animate().alpha(0f).setDuration(220).withEndAction { previewHost.removeView(v) }.start()
        }
    }

    // ------------------------------------------------------------------ morning summary

    private fun setupMorning() {
        swMorning = findViewById(R.id.swMorning)
        btnMorningTime = findViewById(R.id.btnMorningTime)
        // Permission taken away in system settings: show the switch as off.
        swMorning.isChecked = MorningNotifier.isEnabled(this) && MorningNotifier.hasPermission(this)
        updateMorningTime()
        swMorning.setOnCheckedChangeListener { v, checked ->
            v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
            when {
                !checked -> enableMorning(false)
                MorningNotifier.hasPermission(this) -> enableMorning(true)
                Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU ->
                    askNotifications.launch(android.Manifest.permission.POST_NOTIFICATIONS)
                else -> enableMorning(true)
            }
        }
        btnMorningTime.setOnClickListener {
            val t = MorningNotifier.time(this)
            TimePickerDialog(this, { _, h, m ->
                MorningNotifier.setTime(this, LocalTime.of(h, m))
                updateMorningTime()
                if (swMorning.isChecked) showMessage(getString(R.string.morning_on, formatMorningTime()))
            }, t.hour, t.minute, DateFormat.is24HourFormat(this)).show()
        }
    }

    private fun enableMorning(on: Boolean) {
        MorningNotifier.setEnabled(this, on)
        updateMorningTime()
        if (on) showMessage(getString(R.string.morning_on, formatMorningTime()))
    }

    private fun formatMorningTime(): String = MorningNotifier.time(this).format(Schedule.timeFormat)

    private fun updateMorningTime() {
        btnMorningTime.text = getString(R.string.morning_time, formatMorningTime())
        val on = swMorning.isChecked
        btnMorningTime.isEnabled = on
        btnMorningTime.animate().alpha(if (on) 1f else 0.45f).setDuration(200).start()
    }

    // ------------------------------------------------------------------ language & animations

    /**
     * Interface language: Русский / Қазақша. The screen has to be rebuilt in the new language,
     * which takes a moment, so a loader covers it: it fades in, the language switches under it,
     * and the new screen fades in from behind the same loader.
     */
    private fun setupLanguageChips() {
        val chips = findViewById<ChipGroup>(R.id.langChips)
        val current = AppLanguage.load(this)
        val idToLang = HashMap<Int, AppLanguage>()
        for (lang in AppLanguage.entries) {
            val chip = Chip(this).apply {
                id = View.generateViewId()
                setText(lang.labelRes)
                isCheckable = true
                isCheckedIconVisible = false
            }
            idToLang[chip.id] = lang
            chips.addView(chip)
            if (lang == current) chip.isChecked = true
        }
        chips.setOnCheckedStateChangeListener { group, ids ->
            val lang = ids.firstOrNull()?.let { idToLang[it] } ?: return@setOnCheckedStateChangeListener
            if (switchingLanguage || lang == AppLanguage.load(this)) return@setOnCheckedStateChangeListener
            group.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
            switchingLanguage = true
            showLoading(lang.switchingText, fadeIn = true) {
                val willRecreate = AppLanguage.choose(this, lang)
                ScheduleWidgetProvider.updateAllWidgets(this)
                // AppCompat / Android rebuild the screen when the language really changes;
                // otherwise rebuild it ourselves.
                if (!willRecreate) recreate()
            }
        }
    }

    private fun showLoading(text: String, fadeIn: Boolean, then: (() -> Unit)? = null) {
        val overlay = FrameLayout(this).apply {
            setBackgroundColor(getColor(R.color.screen_bg))
            isClickable = true // swallow touches while switching
            isFocusable = true
            val box = LinearLayout(this@MainActivity).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_HORIZONTAL
                addView(ProgressBar(this@MainActivity).apply {
                    isIndeterminate = true
                    indeterminateTintList = android.content.res.ColorStateList.valueOf(getColor(R.color.primary))
                }, LinearLayout.LayoutParams(dp(40f), dp(40f)))
                addView(TextView(this@MainActivity).apply {
                    this.text = text
                    setTextColor(Color.parseColor("#D4D4D8"))
                    textSize = 15f
                }, LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
                ).apply { topMargin = dp(14f) })
            }
            addView(box, FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER
            ))
        }
        // On the window itself: covers the status bar and the pinned preview too.
        (window.decorView as ViewGroup).addView(
            overlay, ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        )
        loadingOverlay = overlay
        if (fadeIn) {
            overlay.alpha = 0f
            overlay.animate().alpha(1f).setDuration(180).withEndAction { then?.invoke() }.start()
        } else {
            then?.invoke()
        }
    }

    private fun hideLoading() {
        val overlay = loadingOverlay ?: return
        loadingOverlay = null
        overlay.animate().alpha(0f).setStartDelay(220).setDuration(260)
            .withEndAction { (overlay.parent as? ViewGroup)?.removeView(overlay) }.start()
    }

    /** Slowly shifting "wallpaper" behind the preview. */
    private fun setupStageAnimation() {
        val from = intArrayOf(Color.parseColor("#3B2A6B"), Color.parseColor("#1E2A55"), Color.parseColor("#0C3B3F"))
        val to = intArrayOf(Color.parseColor("#1D3A70"), Color.parseColor("#41205A"), Color.parseColor("#123A5C"))
        val drawable = GradientDrawable(GradientDrawable.Orientation.TL_BR, from.copyOf()).apply {
            cornerRadius = dp(28f).toFloat()
        }
        previewStage.background = drawable
        val eval = ArgbEvaluator()
        stageAnimator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = 9000
            repeatCount = ValueAnimator.INFINITE
            repeatMode = ValueAnimator.REVERSE
            addUpdateListener { a ->
                val f = a.animatedFraction
                drawable.colors = IntArray(3) { eval.evaluate(f, from[it], to[it]) as Int }
            }
        }
    }

    /** Sections slide up one after another when the screen opens. */
    private fun playEntryAnimation() {
        val header = findViewById<ViewGroup>(R.id.header)
        val content = findViewById<ViewGroup>(R.id.content)
        val shift = dp(28f).toFloat()
        val views = (0 until header.childCount).map { header.getChildAt(it) } +
            (0 until content.childCount).map { content.getChildAt(it) }
        for ((i, v) in views.withIndex()) {
            v.alpha = 0f
            v.translationY = shift
            v.animate().alpha(1f).translationY(0f)
                .setStartDelay(60L + i * 45L).setDuration(420)
                .setInterpolator(DecelerateInterpolator(2f)).start()
        }
    }

    /** Small springy "pop" for a newly selected item. */
    private fun pop(v: View) {
        v.scaleX = 0.88f
        v.scaleY = 0.88f
        v.animate().scaleX(1f).scaleY(1f).setDuration(320).setInterpolator(OvershootInterpolator(2.2f)).start()
    }

    /** Press feedback: shrink while touched. */
    @android.annotation.SuppressLint("ClickableViewAccessibility")
    private fun pressable(v: View) {
        v.setOnTouchListener { view, e ->
            when (e.actionMasked) {
                android.view.MotionEvent.ACTION_DOWN ->
                    view.animate().scaleX(0.94f).scaleY(0.94f).setDuration(90).start()
                android.view.MotionEvent.ACTION_UP, android.view.MotionEvent.ACTION_CANCEL ->
                    view.animate().scaleX(1f).scaleY(1f).setDuration(160).start()
            }
            false
        }
    }

    // ------------------------------------------------------------------ themes

    private fun buildThemeRow(popSelected: Boolean = false) {
        themeRow.removeAllViews()
        for (preset in WidgetThemePreset.entries) {
            val selected = preset == settings.theme
            val item = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_HORIZONTAL
                setPadding(dp(4f), 0, dp(4f), 0)
            }

            val swatch = FrameLayout(this).apply {
                background = GradientDrawable(
                    GradientDrawable.Orientation.TL_BR, intArrayOf(preset.bgTop, preset.bgBottom)
                ).apply {
                    cornerRadius = dp(16f).toFloat()
                    if (selected) setStroke(dp(2.5f), preset.style.accent.takeIf { !preset.style.isLightBackground } ?: Color.WHITE)
                    else setStroke(dp(1f), Color.argb(0x40, 255, 255, 255))
                }
            }
            // Accent dot + mini card, so the swatch looks like the widget itself.
            val card = View(this).apply {
                background = GradientDrawable().apply {
                    cornerRadius = dp(6f).toFloat()
                    setColor(preset.style.cardColor)
                }
            }
            swatch.addView(card, FrameLayout.LayoutParams(dp(24f), dp(28f), Gravity.END or Gravity.CENTER_VERTICAL).apply {
                marginEnd = dp(8f)
            })
            val dot = View(this).apply {
                background = GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(preset.style.accent)
                }
            }
            swatch.addView(dot, FrameLayout.LayoutParams(dp(10f), dp(10f), Gravity.START or Gravity.CENTER_VERTICAL).apply {
                marginStart = dp(10f)
            })
            item.addView(swatch, LinearLayout.LayoutParams(dp(78f), dp(54f)))

            item.addView(TextView(this).apply {
                setText(preset.labelRes)
                setTextColor(if (selected) Color.WHITE else Color.parseColor("#8E8E96"))
                textSize = 12f
                if (selected) typeface = android.graphics.Typeface.create("sans-serif-medium", android.graphics.Typeface.NORMAL)
                gravity = Gravity.CENTER
            }, LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(6f)
            })

            pressable(item)
            item.setOnClickListener {
                if (settings.theme != preset) {
                    it.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
                    // Choosing a theme while a picture is set: show the theme itself.
                    settings = settings.copy(theme = preset, backgroundId = null)
                    commit()
                }
            }
            themeRow.addView(item)
            if (selected && popSelected) pop(swatch)
        }
    }

    // ------------------------------------------------------------------ backgrounds

    private fun tileFrame(selected: Boolean): FrameLayout = FrameLayout(this).apply {
        setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
        background = GradientDrawable().apply {
            cornerRadius = dp(16f).toFloat()
            setColor(Color.TRANSPARENT)
            if (selected) setStroke(dp(2.5f), Color.parseColor("#D0BCFF"))
        }
    }

    private fun tileParams() = LinearLayout.LayoutParams(dp(96f), dp(64f)).apply {
        marginStart = dp(4f)
        marginEnd = dp(4f)
    }

    private fun roundedInner(): GradientDrawable = GradientDrawable().apply { cornerRadius = dp(13f).toFloat() }

    private fun buildBackgroundRow(popSelected: Boolean = false) {
        bgRow.removeAllViews()

        // "+" add tile (spinner while a picture is being processed)
        bgRow.addView(tileFrame(false).apply {
            val inner = FrameLayout(this@MainActivity).apply {
                background = roundedInner().apply {
                    setColor(Color.parseColor("#211D2B"))
                    setStroke(dp(1f), Color.parseColor("#4D3F6B"), dp(5f).toFloat(), dp(4f).toFloat())
                }
            }
            if (busy) {
                inner.addView(ProgressBar(this@MainActivity).apply { isIndeterminate = true },
                    FrameLayout.LayoutParams(dp(26f), dp(26f), Gravity.CENTER))
            } else {
                inner.addView(TextView(this@MainActivity).apply {
                    text = "+  " + getString(R.string.bg_add)
                    gravity = Gravity.CENTER
                    setTextColor(Color.parseColor("#D0BCFF"))
                    textSize = 13f
                    typeface = android.graphics.Typeface.create("sans-serif-medium", android.graphics.Typeface.NORMAL)
                }, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            }
            addView(inner, FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
            pressable(this)
            setOnClickListener {
                if (!busy) {
                    it.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
                    pickImage.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                }
            }
        }, tileParams())

        // "Theme" tile (no picture)
        val themeTileSelected = settings.backgroundId == null
        bgRow.addView(tileFrame(themeTileSelected).apply {
            addView(TextView(this@MainActivity).apply {
                setText(R.string.bg_none)
                gravity = Gravity.CENTER
                setTextColor(settings.theme.style.textPrimary)
                textSize = 13f
                background = GradientDrawable(
                    GradientDrawable.Orientation.TOP_BOTTOM, intArrayOf(settings.theme.bgTop, settings.theme.bgBottom)
                ).apply { cornerRadius = dp(13f).toFloat() }
            }, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
            pressable(this)
            setOnClickListener {
                if (settings.backgroundId != null) {
                    it.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
                    settings = settings.copy(backgroundId = null)
                    commit()
                }
            }
            if (themeTileSelected && popSelected) pop(this)
        }, tileParams())

        // User pictures
        val ids = BackgroundStore.list(this)
        for (id in ids) {
            val image = ImageView(this).apply {
                scaleType = ImageView.ScaleType.CENTER_CROP
                background = roundedInner().apply { setColor(Color.parseColor("#26262B")) }
                clipToOutline = true
            }
            val tile = tileFrame(id == settings.backgroundId).apply {
                addView(image, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
                pressable(this)
                setOnClickListener {
                    if (settings.backgroundId != id) {
                        it.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
                        settings = settings.copy(backgroundId = id)
                        commit()
                    }
                }
                setOnLongClickListener {
                    it.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS)
                    confirmDelete(id)
                    true
                }
            }
            bgRow.addView(tile, tileParams())
            if (id == settings.backgroundId && popSelected) pop(tile)

            val px = dp(64f)
            io.execute {
                val thumb = BackgroundStore.loadThumbnail(applicationContext, id, px)
                runOnUiThread {
                    if (!isDestroyed && thumb != null) {
                        image.alpha = 0f
                        image.setImageBitmap(thumb)
                        image.animate().alpha(1f).setDuration(250).start()
                    }
                }
            }
        }
    }

    private fun confirmDelete(id: String) {
        MaterialAlertDialogBuilder(this)
            .setTitle(R.string.bg_delete_title)
            .setPositiveButton(R.string.bg_delete_ok) { _, _ ->
                BackgroundStore.delete(this, id)
                if (settings.backgroundId == id) settings = settings.copy(backgroundId = null)
                commit()
            }
            .setNegativeButton(R.string.cancel, null)
            .show()
    }

    /** Copying and downscaling a photo takes a moment, so it runs in the background. */
    private fun addBackground(uri: Uri) {
        busy = true
        buildBackgroundRow()
        val app = applicationContext
        io.execute {
            val id = BackgroundStore.add(app, uri)
            runOnUiThread {
                busy = false
                if (isFinishing || isDestroyed) return@runOnUiThread
                if (id == null) buildBackgroundRow()
                if (id != null) {
                    // New picture → select it; its colors are picked automatically.
                    settings = settings.copy(backgroundId = id)
                    commit()
                    showMessage(getString(R.string.bg_set_ok))
                } else {
                    showMessage(getString(R.string.bg_set_fail))
                }
            }
        }
    }

    private fun showMessage(text: String) {
        Snackbar.make(root, text, Snackbar.LENGTH_SHORT).show()
    }
}
