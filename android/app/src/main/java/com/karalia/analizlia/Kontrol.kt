package com.karalia.analizlia

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.temporal.ChronoUnit
import java.util.concurrent.TimeUnit

/** 15 dakikada bir GitHub'daki bot kayıtlarına bakar, yeni bir şey varsa bildirir. */
class Kontrol(c: Context, p: WorkerParameters) : CoroutineWorker(c, p) {

    companion object {
        const val KAYNAK = "https://raw.githubusercontent.com/Karalia06/analizlia/main/kayitlar/"
        private val TR: ZoneId = ZoneId.of("Europe/Istanbul")

        private fun kisit() = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        fun planla(c: Context) {
            val wm = WorkManager.getInstance(c)
            if (Ayar.al(c, "bildirim")) {
                val is_ = PeriodicWorkRequestBuilder<Kontrol>(15, TimeUnit.MINUTES)
                    .setConstraints(kisit()).build()
                wm.enqueueUniquePeriodicWork("kontrol", ExistingPeriodicWorkPolicy.KEEP, is_)
            } else {
                wm.cancelUniqueWork("kontrol")
            }
        }

        fun hemen(c: Context) {
            val is_ = OneTimeWorkRequestBuilder<Kontrol>().setConstraints(kisit()).build()
            WorkManager.getInstance(c).enqueueUniqueWork("kontrol_hemen", ExistingWorkPolicy.REPLACE, is_)
        }

        fun indir(ad: String): JSONObject? {
            val baglanti = URL(KAYNAK + ad + "?t=" + System.currentTimeMillis() / 60000)
                .openConnection() as HttpURLConnection
            return try {
                baglanti.connectTimeout = 15000
                baglanti.readTimeout = 20000
                baglanti.setRequestProperty("Cache-Control", "no-cache")
                if (baglanti.responseCode != 200) null
                else JSONObject(baglanti.inputStream.bufferedReader(Charsets.UTF_8).readText())
            } catch (e: Exception) {
                null
            } finally {
                baglanti.disconnect()
            }
        }

        fun yuzde(p: Double) = "%" + Math.round(p * 100)
    }

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val c = applicationContext
        try { widgetVerisi(c) } catch (_: Exception) {}
        if (!Ayar.al(c, "bildirim") || kilitliMi(c)) return@withContext Result.success()
        try {
            val ilk = Ayar.metin(c, "ilk_kontrol") == null  // ilk çalışmada eskileri sessizce işaretle
            val bugun = LocalDate.now(TR)
            sabahKontrol(c, bugun.toString(), ilk)
            canliKontrol(c, listOf(bugun.minusDays(1).toString(), bugun.toString()), ilk)
            try { Takip.kontrol(c, false) } catch (_: Exception) {}
            Ayar.metinYaz(c, "ilk_kontrol", Instant.now().toString())
            Result.success()
        } catch (e: Exception) {
            Result.retry()
        }
    }

    /** Ana ekran widget'ı: günün en güvenli 3 seçimi + takipteki maçlar. */
    private fun widgetVerisi(c: Context) {
        val gun = LocalDate.now(TR).toString()
        val d = indir("$gun.json") ?: return
        val tum = d.optJSONArray("tum") ?: JSONArray()
        val secilen = d.optJSONArray("secilen") ?: JSONArray()
        val idler = (0 until secilen.length()).map { secilen.getString(it) }.toSet()
        val l = (0 until tum.length()).map { tum.getJSONObject(it) }.filter { it.optString("id") in idler }
            .sortedByDescending { it.optDouble("ihtimal") }.take(3)
        val satir = JSONArray()
        l.forEach {
            satir.put("${it.optString("ev")} – ${it.optString("dep")}  ·  ${it.optString("secim_metin", it.optString("secim"))} ${yuzde(it.optDouble("ihtimal"))}")
        }
        val eski = try { JSONObject(Ayar.metin(c, "widget") ?: "{}") } catch (_: Exception) { JSONObject() }
        eski.put("baslik", "Günün bankoları").put("satirlar", satir).put("zaman", java.time.LocalTime.now(TR).toString().take(5))
        Ayar.metinYaz(c, "widget", eski.toString())
        Widget.yenile(c)
    }

    private fun sabahKontrol(c: Context, gun: String, ilk: Boolean) {
        if (Ayar.metin(c, "sabah_bildirilen") == gun) return
        val d = indir("$gun.json") ?: return
        Ayar.metinYaz(c, "sabah_bildirilen", gun)
        if (ilk || !Ayar.al(c, "b_sabah")) return
        val tum = d.optJSONArray("tum") ?: JSONArray()
        val secilen = d.optJSONArray("secilen") ?: JSONArray()
        val idler = (0 until secilen.length()).map { secilen.getString(it) }.toSet()
        var guclu = 0
        for (i in 0 until tum.length()) {
            val m = tum.getJSONObject(i)
            if (m.optString("id") in idler && m.optString("guven") == "GÜÇLÜ") guclu++
        }
        val kupon = d.optJSONArray("kuponlar")?.length() ?: 0
        val metin = buildString {
            append("${idler.size} seçim")
            if (guclu > 0) append(" ($guclu güçlü)")
            append(" · ${tum.length()} maç analiz edildi")
            if (kupon > 0) append(" · $kupon kombine kupon")
        }
        Bildirim.goster(c, Bildirim.KANAL_SABAH, 1000, "☀️ Günün tahminleri hazır", metin, "bugun")
        // favori takımlar
        try {
            val fav = JSONObject(Ayar.metin(c, "kv_favori") ?: "{}").optJSONArray("takimlar") ?: JSONArray()
            val adlar = (0 until fav.length()).map { fav.getString(it) }
            if (adlar.isNotEmpty()) {
                val bulunan = mutableListOf<String>()
                for (i in 0 until tum.length()) {
                    val m = tum.getJSONObject(i)
                    val ev = m.optString("ev"); val dep = m.optString("dep")
                    if (adlar.any { Takip.benzer(it, ev) >= 1.0 || Takip.benzer(it, dep) >= 1.0 }) {
                        bulunan.add("$ev – $dep: ${m.optString("secim_metin", m.optString("secim"))} ${yuzde(m.optDouble("ihtimal"))}")
                    }
                }
                if (bulunan.isNotEmpty()) Bildirim.goster(c, Bildirim.KANAL_SABAH, 1001,
                    "⭐ Favori takımının maçı var", bulunan.joinToString("\n"), "bugun")
            }
        } catch (_: Exception) {}
    }

    private fun canliKontrol(c: Context, gunler: List<String>, ilk: Boolean) {
        val gorulenT = Ayar.kume(c, "gorulen_t")
        val gorulenS = Ayar.kume(c, "gorulen_s")
        val gorulenK = Ayar.kume(c, "gorulen_k")
        val yeniler = mutableListOf<JSONObject>()
        val sonuclar = mutableListOf<JSONObject>()
        val yeniKupon = mutableListOf<JSONObject>()
        val simdi = Instant.now()

        for (gun in gunler) {
            val d = indir("canli_$gun.json") ?: continue
            val t = d.optJSONArray("tahminler") ?: JSONArray()
            for (i in 0 until t.length()) {
                val x = t.getJSONObject(i)
                val a = x.optString("anahtar")
                if (a.isEmpty()) continue
                if (a !in gorulenT) {
                    gorulenT.add(a)
                    val zaman = try { Instant.parse(x.optString("zaman").replace(Regex("\\.\\d+"), "").replace("+00:00", "Z")) } catch (_: Exception) { simdi }
                    if (ChronoUnit.MINUTES.between(zaman, simdi) < 90) yeniler.add(x)
                }
                if (!x.isNull("sonuc") && x.has("sonuc") && a !in gorulenS) {
                    gorulenS.add(a)
                    sonuclar.add(x)
                }
            }
            val k = d.optJSONArray("canli_kuponlar") ?: JSONArray()
            for (i in 0 until k.length()) {
                val x = k.getJSONObject(i)
                val a = gun + "#" + x.optString("zaman")
                if (a !in gorulenK) {
                    gorulenK.add(a)
                    yeniKupon.add(x)
                }
            }
        }
        Ayar.kumeYaz(c, "gorulen_t", gorulenT)
        Ayar.kumeYaz(c, "gorulen_s", gorulenS)
        Ayar.kumeYaz(c, "gorulen_k", gorulenK)
        if (ilk) return

        // koşul alarmları: en düşük yüzde ve yalnız favori ligler
        try {
            val al_ = JSONObject(Ayar.metin(c, "kv_alarm") ?: "{}")
            val min = al_.optDouble("canli_min", 0.0)
            val fav = JSONObject(Ayar.metin(c, "kv_favori") ?: "{}").optJSONArray("ligler") ?: JSONArray()
            val favL = (0 until fav.length()).map { fav.getString(it) }.toSet()
            yeniler.removeAll { x ->
                x.optDouble("ihtimal") < min ||
                    (al_.optBoolean("sadece_fav") && favL.isNotEmpty() && x.optJSONObject("mac")?.optString("lig_kodu") !in favL)
            }
        } catch (_: Exception) {}
        if (Ayar.al(c, "b_canli")) {
            if (yeniler.size in 1..3) {
                for (x in yeniler) {
                    Bildirim.goster(
                        c, Bildirim.KANAL_CANLI, x.optString("anahtar").hashCode(),
                        "⚡ ${x.optString("ev")} – ${x.optString("dep")}  ${x.optInt("dakika")}' (${x.optString("skor")})",
                        "${x.optString("metin")} · ${yuzde(x.optDouble("ihtimal"))}", "canli"
                    )
                }
            } else if (yeniler.size > 3) {
                val metin = yeniler.joinToString("\n") {
                    "${it.optString("ev")} – ${it.optString("dep")} ${it.optInt("dakika")}': ${it.optString("metin")} ${yuzde(it.optDouble("ihtimal"))}"
                }
                Bildirim.goster(c, Bildirim.KANAL_CANLI, 2000, "⚡ ${yeniler.size} yeni canlı tahmin", metin, "canli")
            }
            for (x in yeniKupon) {
                Bildirim.goster(
                    c, Bildirim.KANAL_CANLI, ("k" + x.optString("zaman")).hashCode(),
                    "🎟️ Yeni canlı ${x.optInt("boyut")}'li kombine",
                    "Güven ${yuzde(x.optDouble("ihtimal"))} · en az oran ${"%.2f".format(x.optDouble("asgari_oran")).replace('.', ',')}",
                    "canli"
                )
            }
        }

        if (Ayar.al(c, "b_sonuc") && sonuclar.isNotEmpty()) {
            val tuttu = sonuclar.count { it.optBoolean("sonuc") }
            val yatti = sonuclar.size - tuttu
            val metin = sonuclar.joinToString("\n") {
                (if (it.optBoolean("sonuc")) "✅ " else "❌ ") +
                    "${it.optString("ev")} – ${it.optString("dep")}: ${it.optString("metin")}"
            }
            val baslik = if (sonuclar.size == 1) {
                if (tuttu == 1) "✅ Tahmin tuttu" else "❌ Tahmin yattı"
            } else "Sonuçlar: $tuttu ✅  $yatti ❌"
            Bildirim.goster(c, Bildirim.KANAL_SONUC, ("s" + simdi.epochSecond / 60).hashCode(), baslik, metin, "canli")
        }
    }
}
