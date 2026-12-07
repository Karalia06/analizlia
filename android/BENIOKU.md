# Analizlia Android uygulaması

Botun `kayitlar/` klasöründeki JSON dosyalarını GitHub'dan okuyup gösterir; sır (token) içermez.

- Arayüz: `app/src/main/assets/www/index.html` (Tahminler, Kuponlar, Canlı, Karne, Değer)
- Bildirimler: `Kontrol.kt` – WorkManager ile ~15 dakikada bir kontrol
- İmza: `imza/` klasörü (analizlia.jks + imza.properties) depoya konmaz, ayrıca saklanır.
  Güncellemeler aynı anahtarla imzalanmalı; Google Play için ayrı yükleme anahtarı oluşturulacak.

Derleme: `gradle assembleRelease` → `app/build/outputs/apk/release/app-release.apk`
