package com.dwpstudio.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.ContentValues
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.provider.OpenableColumns
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.widget.FrameLayout
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.WebViewAssetLoader
import androidx.webkit.WebViewClientCompat
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

/**
 * DWP Studio: редактор из tools/dwp-studio внутри WebView.
 * Приложение даёт странице микрофон, выбор файлов, сохранение в «Загрузки/DWP Studio»,
 * «Поделиться» (например, в FL Studio Mobile) и открытие .dwp из других приложений.
 */
class MainActivity : ComponentActivity() {

    private lateinit var web: WebView
    private var pageReady = false
    private var pendingOpen: Uri? = null
    private var pendingMic: PermissionRequest? = null
    private var fileCallback: ValueCallback<Array<Uri>>? = null
    private var pendingExport: File? = null
    private var pendingShare = false

    private val micPermission =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            val req = pendingMic ?: return@registerForActivityResult
            pendingMic = null
            if (granted) req.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE)) else {
                req.deny()
                Toast.makeText(this, "Без микрофона можно загружать готовые звуки", Toast.LENGTH_LONG).show()
            }
        }

    private val pickOne =
        registerForActivityResult(ActivityResultContracts.GetContent()) { uri ->
            fileCallback?.onReceiveValue(if (uri != null) arrayOf(uri) else null)
            fileCallback = null
        }

    private val pickMany =
        registerForActivityResult(ActivityResultContracts.GetMultipleContents()) { uris ->
            fileCallback?.onReceiveValue(if (uris.isNotEmpty()) uris.toTypedArray() else null)
            fileCallback = null
        }

    // Android 8–9: пользователь сам выбирает, куда сохранить файл.
    private val createDoc =
        registerForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
            val src = pendingExport
            val share = pendingShare
            pendingExport = null
            if (uri == null || src == null) {
                notifyPage("Сохранение отменено.")
                return@registerForActivityResult
            }
            Thread {
                val ok = runCatching {
                    contentResolver.openOutputStream(uri)!!.use { out -> src.inputStream().use { it.copyTo(out) } }
                }.isSuccess
                src.delete()
                runOnUiThread {
                    notifyPage(if (ok) "Файл сохранён." else "Не удалось сохранить файл.")
                    if (ok && share) shareFile(uri)
                }
            }.start()
        }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val root = FrameLayout(this)
        root.setBackgroundColor(ContextCompat.getColor(this, R.color.bg))
        web = WebView(this)
        root.addView(web, FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT))
        setContentView(root)

        // Android 15+ рисует под системными панелями: отодвигаем страницу от них.
        ViewCompat.setOnApplyWindowInsetsListener(root) { v, insets ->
            val b = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout())
            v.setPadding(b.left, b.top, b.right, b.bottom)
            WindowInsetsCompat.CONSUMED
        }

        web.setBackgroundColor(ContextCompat.getColor(this, R.color.bg))
        with(web.settings) {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false
            allowFileAccess = false
            allowContentAccess = true
        }

        // Страница отдаётся по https-адресу, чтобы движок разрешил микрофон и IndexedDB.
        val assets = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()

        web.webViewClient = object : WebViewClientCompat() {
            override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? =
                assets.shouldInterceptRequest(request.url)

            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (request.url.host == APP_HOST) return false
                runCatching { startActivity(Intent(Intent.ACTION_VIEW, request.url)) }
                return true
            }

            override fun onPageFinished(view: WebView, url: String) {
                pageReady = true
                pendingOpen?.let { pendingOpen = null; sendToPage(it) }
            }
        }

        web.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) {
                if (PermissionRequest.RESOURCE_AUDIO_CAPTURE !in request.resources) {
                    request.deny()
                    return
                }
                if (ContextCompat.checkSelfPermission(this@MainActivity, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                    request.grant(arrayOf(PermissionRequest.RESOURCE_AUDIO_CAPTURE))
                } else {
                    pendingMic?.deny()
                    pendingMic = request
                    micPermission.launch(Manifest.permission.RECORD_AUDIO)
                }
            }

            override fun onShowFileChooser(
                webView: WebView,
                callback: ValueCallback<Array<Uri>>,
                params: FileChooserParams
            ): Boolean {
                fileCallback?.onReceiveValue(null)
                fileCallback = callback
                // .dwp не имеет своего MIME-типа, поэтому для него показываем все файлы.
                val types = params.acceptTypes.filter { it.isNotBlank() }
                val mime = if (types.isNotEmpty() && types.all { it.startsWith("audio/") }) "audio/*" else "*/*"
                return runCatching {
                    if (params.mode == FileChooserParams.MODE_OPEN_MULTIPLE) pickMany.launch(mime) else pickOne.launch(mime)
                    true
                }.getOrElse {
                    fileCallback = null
                    false
                }
            }
        }

        web.addJavascriptInterface(Bridge(), "AndroidBridge")

        if (savedInstanceState == null) {
            web.loadUrl("https://$APP_HOST/assets/index.html")
            handleIntent(intent)
        } else web.restoreState(savedInstanceState)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(intent: Intent?) {
        val uri: Uri? = when (intent?.action) {
            Intent.ACTION_VIEW -> intent.data
            Intent.ACTION_SEND ->
                if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
                else @Suppress("DEPRECATION") intent.getParcelableExtra(Intent.EXTRA_STREAM)
            else -> null
        }
        if (uri == null) return
        if (pageReady) sendToPage(uri) else pendingOpen = uri
    }

    private fun displayName(uri: Uri): String {
        runCatching {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0)?.let { return it }
            }
        }
        return uri.lastPathSegment?.substringAfterLast('/') ?: "file.dwp"
    }

    /** Передаёт открытый файл странице кусками base64. */
    private fun sendToPage(uri: Uri) {
        val name = displayName(uri)
        Thread {
            val bytes = runCatching { contentResolver.openInputStream(uri)!!.use { it.readBytes() } }.getOrNull()
            runOnUiThread {
                if (bytes == null) {
                    Toast.makeText(this, "Не удалось прочитать файл", Toast.LENGTH_LONG).show()
                    return@runOnUiThread
                }
                web.evaluateJavascript("window.__openBegin(${JSONObject.quote(name)})", null)
                val step = 512 * 1024
                var o = 0
                while (o < bytes.size) {
                    val n = minOf(step, bytes.size - o)
                    val b64 = Base64.encodeToString(bytes, o, n, Base64.NO_WRAP)
                    web.evaluateJavascript("window.__openChunk('$b64')", null)
                    o += n
                }
                web.evaluateJavascript("window.__openEnd()", null)
            }
        }.start()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        web.saveState(outState)
    }

    override fun onDestroy() {
        web.destroy()
        super.onDestroy()
    }

    private fun notifyPage(text: String) {
        web.evaluateJavascript("window.__nativeSaved && window.__nativeSaved(${JSONObject.quote(text)})", null)
    }

    /** «Поделиться», чтобы отдать .dwp, например, в FL Studio Mobile. */
    private fun shareFile(uri: Uri) {
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "application/octet-stream"
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        runCatching { startActivity(Intent.createChooser(send, "Открыть в…")) }
    }

    private fun mimeFor(name: String) = when {
        name.endsWith(".zip") -> "application/zip"
        name.endsWith(".wav") -> "audio/wav"
        else -> "application/octet-stream"
    }

    private fun saveExport(file: File, name: String, share: Boolean) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            Thread {
                val result = runCatching {
                    val values = ContentValues().apply {
                        put(MediaStore.Downloads.DISPLAY_NAME, name)
                        put(MediaStore.Downloads.MIME_TYPE, mimeFor(name))
                        put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/DWP Studio")
                        put(MediaStore.Downloads.IS_PENDING, 1)
                    }
                    val uri = contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)!!
                    contentResolver.openOutputStream(uri)!!.use { out -> file.inputStream().use { it.copyTo(out) } }
                    values.clear()
                    values.put(MediaStore.Downloads.IS_PENDING, 0)
                    contentResolver.update(uri, values, null, null)
                    uri
                }
                file.delete()
                runOnUiThread {
                    val text = if (result.isSuccess) "Сохранено: Загрузки/DWP Studio/$name" else "Не удалось сохранить файл."
                    Toast.makeText(this, text, Toast.LENGTH_LONG).show()
                    notifyPage(text)
                    if (share) result.getOrNull()?.let { shareFile(it) }
                }
            }.start()
        } else {
            pendingExport = file
            pendingShare = share
            createDoc.launch(name)
        }
    }

    /** Страница передаёт файл кусками в base64, чтобы не упереться в размер одной строки. */
    inner class Bridge {
        private var out: FileOutputStream? = null
        private var tmp: File? = null
        private var name = "instrument.dwp"

        @JavascriptInterface
        fun begin(fileName: String) {
            runCatching { out?.close() }
            name = fileName.replace(Regex("[^\\p{L}\\p{N}._ -]"), "_").ifBlank { "instrument.dwp" }
            tmp = File(cacheDir, "export.bin").also { out = FileOutputStream(it) }
        }

        @JavascriptInterface
        fun chunk(base64: String) {
            out?.write(Base64.decode(base64, Base64.DEFAULT))
        }

        @JavascriptInterface
        fun end(share: Boolean): Boolean {
            val f = tmp ?: return false
            runCatching { out?.close() }
            out = null
            tmp = null
            runOnUiThread { saveExport(f, name, share) }
            return true
        }
    }

    private companion object {
        const val APP_HOST = "appassets.androidplatform.net"
    }
}
