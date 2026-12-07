package com.karalia.analizlia

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat

object Bildirim {
    const val KANAL_SABAH = "sabah"
    const val KANAL_CANLI = "canli"
    const val KANAL_SONUC = "sonuc"
    const val KANAL_TAKIP = "takip"

    fun kanallariKur(c: Context) {
        val nm = c.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(KANAL_SABAH, "Günün seçimleri", NotificationManager.IMPORTANCE_DEFAULT)
        )
        nm.createNotificationChannel(
            NotificationChannel(KANAL_CANLI, "Canlı tahminler", NotificationManager.IMPORTANCE_HIGH)
        )
        nm.createNotificationChannel(
            NotificationChannel(KANAL_SONUC, "Sonuçlar", NotificationManager.IMPORTANCE_DEFAULT)
        )
        nm.createNotificationChannel(
            NotificationChannel(KANAL_TAKIP, "Takip ettiğim maçlar", NotificationManager.IMPORTANCE_HIGH)
        )
    }

    fun goster(c: Context, kanal: String, id: Int, baslik: String, metin: String, sekme: String) {
        val niyet = Intent(c, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra("sekme", sekme)
        }
        val pi = PendingIntent.getActivity(
            c, id, niyet, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val b = NotificationCompat.Builder(c, kanal)
            .setSmallIcon(R.drawable.ic_bildirim)
            .setColor(0xFF22C55E.toInt())
            .setContentTitle(baslik)
            .setContentText(metin)
            .setStyle(NotificationCompat.BigTextStyle().bigText(metin))
            .setContentIntent(pi)
            .setAutoCancel(true)
            .setPriority(
                if (kanal == KANAL_CANLI || kanal == KANAL_TAKIP) NotificationCompat.PRIORITY_HIGH else NotificationCompat.PRIORITY_DEFAULT
            )
        try {
            NotificationManagerCompat.from(c).notify(id, b.build())
        } catch (_: SecurityException) {
            // bildirim izni verilmemiş
        }
    }
}
