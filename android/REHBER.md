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
