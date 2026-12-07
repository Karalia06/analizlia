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
        web.addJavascriptInterface(Kopru(), "Android")
        web.webViewClient = object : WebViewClient() {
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

        val sekme = intent?.getStringExtra("sekme") ?: ""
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

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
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

        @JavascriptInterface
        fun takipAl(): String = Takip.liste(this@MainActivity).toString()

        @JavascriptInterface
        fun takipYaz(j: String) = Takip.yaz(this@MainActivity, j)

        /** CORS derdi olmadan dış adresten veri: sonuç window.__cevap(no, metin|null) ile döner. */
        @JavascriptInterface
        fun indir(url: String, no: Int) {
            Thread {
                val m = if (url.startsWith("https://site.api.espn.com/")) Takip.getir(url) else null
                val arg = if (m == null) "null" else org.json.JSONObject.quote(m)
                runOnUiThread { web.evaluateJavascript("window.__cevap($no,$arg)", null) }
            }.start()
        }
    }
}
