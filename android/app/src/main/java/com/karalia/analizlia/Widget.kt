package com.karalia.analizlia

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews
import org.json.JSONObject

/** Ana ekran widget'ı: günün bankoları ve takipteki maçlar. */
class Widget : AppWidgetProvider() {
    override fun onUpdate(c: Context, yonetici: AppWidgetManager, idler: IntArray) {
        for (id in idler) yonetici.updateAppWidget(id, gorunum(c))
        Kontrol.hemen(c)
    }

    companion object {
        fun yenile(c: Context) {
            val y = AppWidgetManager.getInstance(c)
            val idler = y.getAppWidgetIds(ComponentName(c, Widget::class.java))
            if (idler.isNotEmpty()) y.updateAppWidget(idler, gorunum(c))
        }

        private fun gorunum(c: Context): RemoteViews {
            val v = RemoteViews(c.packageName, R.layout.widget)
            val j = try { JSONObject(Ayar.metin(c, "widget") ?: "{}") } catch (_: Exception) { JSONObject() }
            val kilitli = kilitliMi(c)
            v.setTextViewText(R.id.w_baslik, if (kilitli) "Analizlia · mola" else "Analizlia · " + j.optString("baslik", "Günün bankoları"))
            val satir = j.optJSONArray("satirlar")
            val metin = when {
                kilitli -> "Kendini dışlama süresi devam ediyor.\nYEDAM 115"
                satir == null || satir.length() == 0 -> "Tahminler hazır olunca burada görünecek."
                else -> (0 until satir.length()).joinToString("\n") { "• " + satir.getString(it) }
            }
            v.setTextViewText(R.id.w_satirlar, metin)
            val takip = j.optJSONArray("takip")
            v.setTextViewText(R.id.w_takip, if (kilitli || takip == null || takip.length() == 0) "" else
                "⭐ " + (0 until takip.length()).joinToString("   ") { takip.getString(it) })
            v.setTextViewText(R.id.w_zaman, j.optString("zaman", "") + "  ·  18+")
            val ac = Intent(c, MainActivity::class.java)
            v.setOnClickPendingIntent(R.id.w_kok, PendingIntent.getActivity(c, 7, ac, PendingIntent.FLAG_IMMUTABLE))
            return v
        }
    }
}
