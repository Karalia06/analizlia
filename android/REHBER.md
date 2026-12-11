# Analizlia uygulama rehberi (özet)

Tam rehber: https://claude.ai/artifact/EcLBgeZtuGTnyighFVnNSr

- Play kuralı: bahis sitesine link/buton/reklam yok; 18+; gizlilik politikası (web adresi gerekecek); Veri Güvenliği formu.
- 7258 s. Kanun: yasa dışı bahis reklamı suç → hiçbir site adı/link yok.
- Veri: The Odds API ticari gösterime izin veriyor; ESPN resmi değil → yayından hemen önce lisanslı canlı skor servisine geçilecek (kullanıcı kararı).
- Sunucu (Firebase, anında bildirim) özelliklerden sonra kurulacak (kullanıcı kararı).
- Yeni kişisel Play hesabı: 12 test kullanıcısı × 14 gün kapalı test.

## v1.2'de eklenenler (rehberdeki 10–24)
18+ giriş + tanıtım + şart onayı · gizlilik/şartlar/hakkında · sorumlu oyun (limit, mola, kendini dışlama kilidi, bildirim susturma) ·
performans (ROI, kalibrasyon, lig tablosu) · maç detayı (gerekçe, tüm pazarlar, form, puan durumu, karşılıklı maçlar) ·
filtre/arama/sıralama · çevrimdışı önbellek · Kuponum (kupon kurucu, iddaa oranı girişi, değer) · Oynadıklarım (defter, kasa, kâr/zarar) ·
favori lig/takım (+ sabah bildirimi) · görsel paylaşım · açık/koyu tema, yazı boyutu · ana ekran widget'ı · geri bildirim.

## Açık işler
- GERI_EPOSTA (js/temel.js) boş: geri bildirim şimdilik paylaşım menüsüyle gidiyor.
- Gizlilik politikası için web adresi (Play Console ister).

## v1.3 (araştırma raporundaki öneriler)
- Maç detayı: otomatik analiz yorumu, "kim ne diyor" kaynak kartı (model, tahmin siteleri, YouTube videoları linkli, Instagram paylaşımları, Polymarket/ClubElo), maç önü notları, stat/hakem/seyirci/hava durumu (Open-Meteo), ilk 11, sakat listesi, önemli anlar, içerik bildir.
- Kuponlarım: ekran görüntüsü → ML Kit (cihaz üzerinde) → satır ayrıştırma → bülten/ESPN eşleştirme → onay ekranı; "Paylaş → Analizlia" ile görsel alma; canlı tutma olasılığı (Poisson kalan süre), sistem k/n Poisson-binom + kâra geçme olasılığı, senaryolar, güven etiketi ve aralık; maçlar otomatik Takip'e; kupon tuttu/yattı bildirimi. Telegram'dan eklenen bot kuponları da listelenir.
- Kaynak karnesi (hepsi_ kayıtları + karne_sonuclar), ortak kuponlar (hepsikupon_), kupon makinesi, alarmlar (canlı min yüzde, favori lig), takip kartında zaman çizelgesi, tahmin kartında kaynak uyumu.
- Yapılmayanlar (veri/sunucu gerekir): oran hareketi/düşen oranlar ve CLV (oran snapshot'ı toplanmalı), xG/momentum (lisanslı veri), topluluk, çoklu dil.
