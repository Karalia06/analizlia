package com.karalia.analizlia

import android.content.Context

object BuildConfigBilgi {
    const val SURUM = "1.3"
}

/** Bildirim tercihleri ve "görülmüş" kayıtları. */
object Ayar {
    private const val DOSYA = "analizlia"

    // ad -> varsayılan
    private val VARSAYILAN = mapOf(
        "bildirim" to true,     // ana anahtar
        "b_sabah" to true,      // günün seçimleri hazır
        "b_canli" to true,      // yeni canlı tahmin / canlı kombine
        "b_sonuc" to true,      // tahmin sonuçları
        "b_takip" to true,      // takip ettiğim maçlar: başlama, gol, bitiş
    )

    fun al(c: Context, ad: String): Boolean =
        c.getSharedPreferences(DOSYA, Context.MODE_PRIVATE).getBoolean(ad, VARSAYILAN[ad] ?: false)

    fun yaz(c: Context, ad: String, deger: Boolean) {
        c.getSharedPreferences(DOSYA, Context.MODE_PRIVATE).edit().putBoolean(ad, deger).apply()
    }

    fun kume(c: Context, ad: String): MutableSet<String> =
        HashSet(c.getSharedPreferences(DOSYA, Context.MODE_PRIVATE).getStringSet(ad, emptySet()) ?: emptySet())

    fun kumeYaz(c: Context, ad: String, s: Set<String>) {
        // Çok büyümesin: son 600 kayıt yeter
        val kisa = if (s.size > 600) s.toList().takeLast(600).toSet() else s
        c.getSharedPreferences(DOSYA, Context.MODE_PRIVATE).edit().putStringSet(ad, kisa).apply()
    }

    fun metin(c: Context, ad: String): String? =
        c.getSharedPreferences(DOSYA, Context.MODE_PRIVATE).getString(ad, null)

    fun metinYaz(c: Context, ad: String, deger: String) {
        c.getSharedPreferences(DOSYA, Context.MODE_PRIVATE).edit().putString(ad, deger).apply()
    }
}

/** Kendini dışlama: kilit süresi dolmadıysa hiçbir bildirim gönderilmez. */
fun kilitliMi(c: Context): Boolean = try {
    val j = org.json.JSONObject(Ayar.metin(c, "kv_limit") ?: "{}")
    val bitis = j.optString("kilit_bitis")
    bitis.isNotEmpty() && java.time.Instant.parse(bitis).isAfter(java.time.Instant.now())
} catch (_: Exception) { false }
