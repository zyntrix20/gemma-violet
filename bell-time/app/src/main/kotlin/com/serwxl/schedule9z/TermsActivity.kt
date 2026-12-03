package com.serwxl.schedule9z

import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.view.HapticFeedbackConstants
import android.view.View
import android.widget.Button
import android.widget.CheckBox
import android.widget.TextView
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat

/** Whether the user accepted the current Terms of Use. */
object Terms {
    /** Raise when the terms change: everyone is asked to accept the new version once. */
    const val VERSION = 1

    private const val PREFS = "schedule9z_widget_prefs"
    private const val KEY = "terms_accepted_version"

    fun isAccepted(context: Context): Boolean =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getInt(KEY, 0) >= VERSION

    fun accept(context: Context) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putInt(KEY, VERSION).apply()
    }
}

/**
 * Shown on first launch (and after the terms change): the Terms of Use in English, an
 * "I agree" checkbox and a Continue button that works only once the box is ticked.
 */
class TermsActivity : AppCompatActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(Color.TRANSPARENT)
        )
        setContentView(R.layout.activity_terms)

        val root = findViewById<View>(R.id.termsRoot)
        val header = findViewById<View>(R.id.termsHeader)
        val bottom = findViewById<View>(R.id.termsBottom)
        val headerTop = header.paddingTop
        val bottomPad = bottom.paddingBottom
        ViewCompat.setOnApplyWindowInsetsListener(root) { _, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            root.setPadding(bars.left, 0, bars.right, 0)
            header.setPadding(header.paddingLeft, headerTop + bars.top, header.paddingRight, header.paddingBottom)
            bottom.setPadding(bottom.paddingLeft, bottom.paddingTop, bottom.paddingRight, bottomPad + bars.bottom)
            insets
        }

        // getText keeps the <b> headings of the string resource.
        findViewById<TextView>(R.id.tvTermsBody).text = getText(R.string.terms_body)

        val accept = findViewById<CheckBox>(R.id.cbAcceptTerms)
        val proceed = findViewById<Button>(R.id.btnTermsContinue)
        proceed.isEnabled = accept.isChecked
        accept.setOnCheckedChangeListener { v, checked ->
            v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
            proceed.isEnabled = checked
        }
        proceed.setOnClickListener {
            if (!accept.isChecked) return@setOnClickListener
            it.performHapticFeedback(HapticFeedbackConstants.CONFIRM)
            Terms.accept(this)
            startActivity(Intent(this, MainActivity::class.java))
            finish()
        }
    }
}
