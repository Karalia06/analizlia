package com.karalia.analizlia

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.webkit.WebViewAssetLoader

class MainActivity : AppCompatActivity() {

    private lateinit var web: WebView
    private var sayfaHazir = false
    private var bekleyenGorsel: Uri? = null

    /** Galeriden kupon ekran görüntüsü seçimi. */
    private val gorselSec = registerForActivityResult(
        androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia()
    ) { uri -> if (uri != null) kuponOku(uri) else web.evaluateJavascript("window.__ocr && __ocr(null)", null) }

    /** Görseli cihaz üzerinde okur (ML Kit; görüntü telefondan çıkmaz), satırları konumlarıyla JS'e verir. */
    private fun kuponOku(uri: Uri) {
        if (!sayfaHazir) { bekleyenGorsel = uri; return }
        web.evaluateJavascript("window.__ocrBasladi && __ocrBasladi()", null)
        try {
            val girdi = com.google.mlkit.vision.common.InputImage.fromFilePath(this, uri)
            val okuyucu = com.google.mlkit.vision.text.TextRecognition.getClient(
                com.google.mlkit.vision.text.latin.TextRecognizerOptions.DEFAULT_OPTIONS
            )
            okuyucu.process(girdi).addOnSuccessListener { sonuc ->
                val satirlar = org.json.JSONArray()
                for (blok in sonuc.textBlocks) for (satir in blok.lines) {
                    val k = satir.boundingBox ?: continue
                    satirlar.put(org.json.JSONObject().put("t", satir.text).put("x", k.left).put("y", k.top)
                        .put("w", k.width()).put("h", k.height()))
                }
                val j = org.json.JSONObject().put("satirlar", satirlar).put("en", girdi.width).put("boy", girdi.height)
                web.evaluateJavascript("window.__ocr && __ocr(${org.json.JSONObject.quote(j.toString())})", null)
            }.addOnFailureListener {
                web.evaluateJavascript("window.__ocr && __ocr(null)", null)
            }
        } catch (e: Exception) {
            web.evaluateJavascript("window.__ocr && __ocr(null)", null)
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Bildirim.kanallariKur(this)
        Kontrol.planla(this)

        val yukleyici = WebViewAssetLoader.Builder()
            .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(this))
            .build()

        web = WebView(this)
        web.setBackgroundColor(0xFF0E1512.toInt())
        web.settings.javaScriptEnabled = true
        web.settings.domStorageEnabled = true
        web.settings.textZoom = 100
        web.addJavascriptInterface(Kopru(), "Android")
        web.webViewClient = object : WebViewClient() {
            override fun onPageFinished(v: WebView, url: String) {
                sayfaHazir = true
                bekleyenGorsel?.let { bekleyenGorsel = null; v.postDelayed({ kuponOku(it) }, 800) }
            }

            override fun shouldInterceptRequest(v: WebView, r: WebResourceRequest): WebResourceResponse? =
                yukleyici.shouldInterceptRequest(r.url)

            override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean {
                val url = r.url
                if (url.host == "appassets.androidplatform.net") return false
                startActivity(Intent(Intent.ACTION_VIEW, url))
                return true
            }
        }
        setContentView(web)

        paylasilanGorsel(intent)
        val sekme = intent?.getStringExtra("sekme") ?: (if (bekleyenGorsel != null) "kuponlarim" else "")
        web.loadUrl("https://appassets.androidplatform.net/assets/www/index.html#$sekme")

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                web.evaluateJavascript("geri()") { sonuc ->
                    if (sonuc != "true") finish()
                }
            }
        })

        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
    }

    private fun paylasilanGorsel(i: Intent?) {
        if (i?.action == Intent.ACTION_SEND && i.type?.startsWith("image/") == true) {
            @Suppress("DEPRECATION")
            val uri = i.getParcelableExtra<Uri>(Intent.EXTRA_STREAM) ?: return
            if (sayfaHazir) kuponOku(uri) else bekleyenGorsel = uri
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (intent.action == Intent.ACTION_SEND) { paylasilanGorsel(intent); return }
        val sekme = intent.getStringExtra("sekme") ?: return
        web.evaluateJavascript("sekmeAc('$sekme'); yenile();", null)
    }

    override fun onResume() {
        super.onResume()
        if (::web.isInitialized) web.evaluateJavascript("typeof yenile==='function' && yenile(true)", null)
    }

    inner class Kopru {
        @JavascriptInterface
        fun ayarAl(ad: String): Boolean = Ayar.al(this@MainActivity, ad)

        @JavascriptInterface
        fun ayarYaz(ad: String, deger: Boolean) {
            Ayar.yaz(this@MainActivity, ad, deger)
            Kontrol.planla(this@MainActivity)
        }

        @JavascriptInterface
        fun bildirimIzniVar(): Boolean =
            Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(
                this@MainActivity, Manifest.permission.POST_NOTIFICATIONS
            ) == PackageManager.PERMISSION_GRANTED

        @JavascriptInterface
        fun bildirimIzniIste() {
            runOnUiThread {
                if (Build.VERSION.SDK_INT >= 33) {
                    ActivityCompat.requestPermissions(
                        this@MainActivity, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1
                    )
                }
            }
        }

        @JavascriptInterface
        fun denemeBildirimi() {
            Bildirim.goster(
                this@MainActivity, Bildirim.KANAL_CANLI, 9999,
                "Analizlia bildirimleri açık", "Yeni tahmin gelince böyle haber vereceğim.", "canli"
            )
        }

        @JavascriptInterface
        fun simdiKontrol() = Kontrol.hemen(this@MainActivity)

        @JavascriptInterface
        fun ac(url: String) {
            runOnUiThread { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
        }

        @JavascriptInterface
        fun surum(): String = BuildConfigBilgi.SURUM

        /** Genel kalıcı kayıt (ayarlar, kuponum, defter, favoriler, limitler). */
        @JavascriptInterface
        fun kvAl(k: String): String? = Ayar.metin(this@MainActivity, "kv_$k")

        @JavascriptInterface
        fun kvYaz(k: String, v: String) {
            Ayar.metinYaz(this@MainActivity, "kv_$k", v)
            if (k == "favori" || k == "limit") Kontrol.planla(this@MainActivity)
        }

        /** Görseli (PNG, base64) paylaş. */
        @JavascriptInterface
        fun paylas(base64: String, metin: String) {
            try {
                val bayt = android.util.Base64.decode(base64.substringAfter(","), android.util.Base64.DEFAULT)
                val klasor = java.io.File(cacheDir, "paylas").apply { mkdirs() }
                val dosya = java.io.File(klasor, "analizlia.png")
                dosya.writeBytes(bayt)
                val uri = androidx.core.content.FileProvider.getUriForFile(
                    this@MainActivity, "$packageName.dosyalar", dosya
                )
                val niyet = Intent(Intent.ACTION_SEND).apply {
                    type = "image/png"
                    putExtra(Intent.EXTRA_STREAM, uri)
                    putExtra(Intent.EXTRA_TEXT, metin)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                runOnUiThread { startActivity(Intent.createChooser(niyet, "Paylaş")) }
            } catch (e: Exception) {
                metinPaylas(metin)
            }
        }

        @JavascriptInterface
        fun metinPaylas(metin: String) {
            val niyet = Intent(Intent.ACTION_SEND).apply { type = "text/plain"; putExtra(Intent.EXTRA_TEXT, metin) }
            runOnUiThread { startActivity(Intent.createChooser(niyet, "Gönder")) }
        }

        @JavascriptInterface
        fun eposta(adres: String, konu: String, metin: String) {
            val niyet = Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:")).apply {
                putExtra(Intent.EXTRA_EMAIL, arrayOf(adres))
                putExtra(Intent.EXTRA_SUBJECT, konu)
                putExtra(Intent.EXTRA_TEXT, metin)
            }
            runOnUiThread {
                try { startActivity(niyet) } catch (_: Exception) { metinPaylas(metin) }
            }
        }

        @JavascriptInterface
        fun widgetGuncelle(json: String) {
            Ayar.metinYaz(this@MainActivity, "widget", json)
            Widget.yenile(this@MainActivity)
        }

        @JavascriptInterface
        fun kapat() = runOnUiThread { finishAffinity() }

        @JavascriptInterface
        fun kuponGorseliSec() = runOnUiThread {
            gorselSec.launch(androidx.activity.result.PickVisualMediaRequest(
                androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia.ImageOnly))
        }

        @JavascriptInterface
        fun takipAl(): String = Takip.liste(this@MainActivity).toString()

        @JavascriptInterface
        fun takipYaz(j: String) = Takip.yaz(this@MainActivity, j)

        /** CORS derdi olmadan dış adresten veri: sonuç window.__cevap(no, metin|null) ile döner. */
        @JavascriptInterface
        fun indir(url: String, no: Int) {
            Thread {
                val m = if (url.startsWith("https://site.api.espn.com/") || url.startsWith("https://api.open-meteo.com/") ||
                    url.startsWith("https://geocoding-api.open-meteo.com/")) Takip.getir(url) else null
                val arg = if (m == null) "null" else org.json.JSONObject.quote(m)
                runOnUiThread { web.evaluateJavascript("window.__cevap($no,$arg)", null) }
            }.start()
        }
    }
}
