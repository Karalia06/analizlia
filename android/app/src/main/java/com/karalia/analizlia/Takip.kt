package com.karalia.analizlia

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.text.Normalizer
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import kotlin.math.abs

/** Kullanıcının takibe aldığı maçlar: ESPN'den anlık skor, gol/bitiş bildirimi. */
object Takip {
    private const val ESPN = "https://site.api.espn.com/apis/site/v2/sports/%s/scoreboard?dates=%s&limit=200"

    fun liste(c: Context): JSONArray = try {
        JSONArray(Ayar.metin(c, "takip") ?: "[]")
    } catch (_: Exception) { JSONArray() }

    fun yaz(c: Context, j: String) {
        try { JSONArray(j); Ayar.metinYaz(c, "takip", j) } catch (_: Exception) {}
    }

    fun getir(url: String): String? {
        val b = URL(url).openConnection() as HttpURLConnection
        return try {
            b.connectTimeout = 15000; b.readTimeout = 20000
            if (b.responseCode != 200) null else b.inputStream.bufferedReader(Charsets.UTF_8).readText()
        } catch (_: Exception) { null } finally { b.disconnect() }
    }

    private fun sade(s: String): String {
        val a = Normalizer.normalize(s, Normalizer.Form.NFD).replace(Regex("\\p{M}"), "")
            .lowercase().replace("ı", "i").replace(Regex("[^a-z0-9 ]"), " ")
        val gereksiz = setOf("fc", "cf", "sc", "ac", "afc", "sd", "cd", "ca", "club", "de", "the", "ud", "rc",
            "fk", "sk", "if", "bk", "as", "ss", "us", "calcio", "sp", "sv", "vfb", "vfl", "tsg", "1", "spor", "kulubu", "jk")
        return a.split(" ").filter { it.isNotEmpty() && it !in gereksiz }.joinToString(" ")
    }

    fun benzer(x: String, y: String): Double {
        val a = sade(x); val b = sade(y)
        if (a.isEmpty() || b.isEmpty()) return 0.0
        if (a == b || a.contains(b) || b.contains(a)) return 1.0
        val ka = a.split(" ").toSet(); val kb = b.split(" ").toSet()
        val ortak = (ka intersect kb).size.toDouble() / maxOf(1, minOf(ka.size, kb.size))
        val onek = if (a.take(5) == b.take(5)) 0.7 else 0.0
        return maxOf(ortak, onek)
    }

    /** ESPN olayını bul: önce kayıtlı id, yoksa başlama saati + takım adları. */
    fun olayBul(olaylar: List<JSONObject>, it: JSONObject): JSONObject? {
        val eid = it.optString("eid")
        if (eid.isNotEmpty()) olaylar.firstOrNull { o -> o.optString("id") == eid }?.let { return it }
        val bas = try { Instant.parse(it.optString("bas")) } catch (_: Exception) { null }
        var enIyi: JSONObject? = null; var puan = 0.0
        for (o in olaylar) {
            val cs = o.getJSONArray("competitions").getJSONObject(0).getJSONArray("competitors")
            var ev = ""; var dep = ""
            for (i in 0 until cs.length()) {
                val t = cs.getJSONObject(i)
                if (t.optString("homeAway") == "home") ev = t.getJSONObject("team").optString("displayName")
                else dep = t.getJSONObject("team").optString("displayName")
            }
            var p = (benzer(ev, it.optString("ev")) + benzer(dep, it.optString("dep"))) / 2
            val od = try { Instant.parse(o.optString("date").replace(Regex("T(\\d\\d:\\d\\d)Z$"), "T$1:00Z")) } catch (_: Exception) { null }
            if (bas != null && od != null && abs(od.epochSecond - bas.epochSecond) <= 1800) p += 0.4
            if (p > puan) { puan = p; enIyi = o }
        }
        return if (puan >= 0.9) enIyi else null
    }

    /** Seçenek sonucu (sonuc.py secenek_tuttu ile aynı). Bilinmiyorsa null. */
    fun sonuc(metin0: String, ev: Int, dep: Int, evAd: String, depAd: String, iy: Pair<Int, Int>?): Boolean? {
        val m = metin0.replace("★ ", "").replace(Regex("\\s*\\(.*\\)$"), "").trim()
        val top = ev + dep
        when (m) {
            "MS 1" -> return ev > dep; "MS X" -> return ev == dep; "MS 2" -> return ev < dep
            "KG Var" -> return ev > 0 && dep > 0; "KG Yok" -> return ev == 0 || dep == 0
            "Çifte Şans 1-X" -> return ev >= dep; "Çifte Şans X-2" -> return ev <= dep
            "Çifte Şans 1-2" -> return ev != dep
            "KG Var ve 2,5 Üst" -> return ev > 0 && dep > 0 && top > 2.5
        }
        Regex("^(?:MS )?(\\d+,5) (Üst|Alt)$").find(m)?.let {
            val c = it.groupValues[1].replace(",", ".").toDouble()
            return if (it.groupValues[2] == "Üst") top > c else top < c
        }
        Regex("^İY/MS ([1X2])/([1X2])$").find(m)?.let {
            if (iy == null) return null
            fun s(a: Int, b: Int) = if (a > b) "1" else if (a == b) "X" else "2"
            return s(iy.first, iy.second) == it.groupValues[1] && s(ev, dep) == it.groupValues[2]
        }
        if (m.endsWith(" kazanır")) {
            val t = m.removeSuffix(" kazanır")
            if (t == evAd) return ev > dep
            if (t == depAd) return dep > ev
        }
        Regex("^Toplam (\\d+,\\d) (Üst|Alt)$").find(m)?.let {
            val c = it.groupValues[1].replace(",", ".").toDouble()
            return if (it.groupValues[2] == "Üst") top > c else top < c
        }
        Regex("^Handikap: (.+) ([+-]\\d+,\\d)$").find(m)?.let {
            val c = it.groupValues[2].replace(",", ".").toDouble()
            val fark = if (it.groupValues[1] == evAd) ev - dep else dep - ev
            return fark + c > 0
        }
        return null
    }

    /** Kuponlarım: bütün maçları sonuçlanan ya da bir maçı yatan kuponu bildir. */
    private fun kuponKontrol(c: Context, sonuclar: JSONObject) {
        if (!Ayar.al(c, "b_takip") || kilitliMi(c)) return
        val kuponlar = try { JSONArray(Ayar.metin(c, "kv_kuponlarim") ?: "[]") } catch (_: Exception) { return }
        val bildirilen = Ayar.kume(c, "kupon_bildirilen")
        for (i in 0 until kuponlar.length()) {
            val k = kuponlar.getJSONObject(i)
            val id = k.optString("id")
            if (id in bildirilen) continue
            val ay = k.optJSONArray("ayaklar") ?: continue
            val r = (0 until ay.length()).map { ay.getJSONObject(it) }.map { a ->
                if (sonuclar.has(a.optString("a"))) sonuclar.getBoolean(a.optString("a")) else null
            }
            val tip = k.optString("tip")
            val gerek = if (tip == "sistem") k.optInt("k", ay.length()) else ay.length()
            val tutan = r.count { it == true }; val yatan = r.count { it == false }
            val baslik = when {
                tutan >= gerek && (tip == "sistem" || r.all { it == true }) -> "🎉 Kuponun TUTTU"
                ay.length() - yatan < gerek -> "❌ Kuponun yattı"
                else -> null
            } ?: continue
            bildirilen.add(id)
            Bildirim.goster(c, Bildirim.KANAL_TAKIP, ("kp$id").hashCode(), baslik,
                "$tutan tuttu · $yatan yattı · ${ay.length()} maç" + (if (tip == "sistem") " (sistem ${k.optInt("k")}/${ay.length()})" else ""), "kuponlarim")
        }
        Ayar.kumeYaz(c, "kupon_bildirilen", bildirilen)
    }

    /** Arka plan kontrolü: gol, başlama ve bitişte bildirim. */
    fun kontrol(c: Context, ilk: Boolean) {
        val liste = liste(c)
        if (liste.length() == 0) return
        val simdi = Instant.now()
        val durumlar = try { JSONObject(Ayar.metin(c, "takip_durum") ?: "{}") } catch (_: Exception) { JSONObject() }
        val maclar = LinkedHashMap<String, MutableList<JSONObject>>()
        for (i in 0 until liste.length()) {
            val x = liste.getJSONObject(i)
            val bas = try { Instant.parse(x.optString("bas")) } catch (_: Exception) { continue }
            // başlamadan 10 dk önce ile 4 saat sonrası arası
            if (simdi.isBefore(bas.minusSeconds(600)) || simdi.isAfter(bas.plusSeconds(4 * 3600))) continue
            if (x.optString("ekod").isEmpty()) continue
            maclar.getOrPut(x.optString("mid")) { mutableListOf() }.add(x)
        }
        val onbellek = HashMap<String, List<JSONObject>>()
        val sonuclar = try { JSONObject(Ayar.metin(c, "takip_sonuc") ?: "{}") } catch (_: Exception) { JSONObject() }
        val gunFmt = DateTimeFormatter.ofPattern("yyyyMMdd").withZone(ZoneOffset.UTC)
        var listeDegisti = false
        for ((mid, kalemler) in maclar) {
            val k0 = kalemler[0]
            val ekod = k0.optString("ekod")
            val bas = Instant.parse(k0.optString("bas"))
            val olaylar = mutableListOf<JSONObject>()
            for (g in listOf(gunFmt.format(bas.minusSeconds(86400)), gunFmt.format(bas))) {
                val anahtar = "$ekod|$g"
                val l = onbellek.getOrPut(anahtar) {
                    val j = getir(String.format(ESPN, ekod, g)) ?: return@getOrPut emptyList()
                    val e = try { JSONObject(j).optJSONArray("events") ?: JSONArray() } catch (_: Exception) { JSONArray() }
                    (0 until e.length()).map { e.getJSONObject(it) }
                }
                olaylar.addAll(l)
            }
            val o = olayBul(olaylar, k0) ?: continue
            if (k0.optString("eid").isEmpty()) {
                kalemler.forEach { it.put("eid", o.optString("id")) }; listeDegisti = true
            }
            val st = o.getJSONObject("status")
            val durum = st.getJSONObject("type").optString("state")   // pre / in / post
            val dakika = st.optString("displayClock")
            val cs = o.getJSONArray("competitions").getJSONObject(0).getJSONArray("competitors")
            var ev = 0; var dep = 0; var iyEv: Int? = null; var iyDep: Int? = null
            for (i in 0 until cs.length()) {
                val t = cs.getJSONObject(i)
                val sk = t.optString("score", "0").toIntOrNull() ?: 0
                val ls = t.optJSONArray("linescores")
                val iy = ls?.optJSONObject(0)?.optString("displayValue")?.toIntOrNull()
                if (t.optString("homeAway") == "home") { ev = sk; iyEv = iy } else { dep = sk; iyDep = iy }
            }
            val yeni = "$durum|$ev-$dep"
            val eski = durumlar.optString(mid, "")
            durumlar.put(mid, yeni)
            if (ilk || eski == yeni || eski.isEmpty() && durum == "pre") continue
            if (!Ayar.al(c, "b_takip") || kilitliMi(c)) continue
            val evAd = k0.optString("ev"); val depAd = k0.optString("dep")
            val eskiDurum = eski.substringBefore("|")
            val eskiSkor = eski.substringAfter("|", "")
            val id = ("t$mid").hashCode()
            when {
                durum == "post" && eskiDurum != "post" -> {
                    val iy = if (iyEv != null && iyDep != null) Pair(iyEv, iyDep) else null
                    for (k in kalemler) sonuc(k.optString("metin"), ev, dep, evAd, depAd, iy)?.let { sonuclar.put(k.optString("a"), it) }
                    val satir = kalemler.joinToString("\n") {
                        val r = sonuc(it.optString("metin"), ev, dep, evAd, depAd, iy)
                        (if (r == true) "✅ " else if (r == false) "❌ " else "• ") + it.optString("metin")
                    }
                    Bildirim.goster(c, Bildirim.KANAL_TAKIP, id, "🏁 Bitti: $evAd $ev-$dep $depAd", satir, "takip")
                }
                durum == "in" && eskiDurum != "in" && eskiSkor in listOf("", "0-0") && ev + dep == 0 ->
                    Bildirim.goster(c, Bildirim.KANAL_TAKIP, id, "🟢 Başladı: $evAd – $depAd",
                        kalemler.joinToString(" · ") { it.optString("metin") }, "takip")
                durum == "in" && eskiSkor != "$ev-$dep" -> {
                    val satir = kalemler.joinToString("\n") { "• " + it.optString("metin") }
                    Bildirim.goster(c, Bildirim.KANAL_TAKIP, id, "⚽ GOL! $evAd $ev-$dep $depAd  $dakika", satir, "takip")
                }
            }
        }
        Ayar.metinYaz(c, "takip_durum", durumlar.toString())
        Ayar.metinYaz(c, "takip_sonuc", sonuclar.toString())
        if (!ilk) kuponKontrol(c, sonuclar)
        if (listeDegisti) Ayar.metinYaz(c, "takip", liste.toString())
    }
}
