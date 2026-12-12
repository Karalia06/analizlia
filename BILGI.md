# Analizlia bilgi notları

Kaynak: "İddaa ve Canlı Bahiste Oran Analizi" rehberi (kullanıcının paylaştığı PDF, Aralık 2026).
Bu dosya, bota öğretilen kuralların ve bilerek yapılmayanların özetidir.

## Temel ilkeler
- Oran = olasılık + marj. İma edilen olasılık = 1/oran; Σ(1/oran) − 1 = overround.
- iddaa derbilerde %13–21 overround (geri ödeme ~%88), keskin piyasa %2,5–6. +EV istisnadır.
- Değer koşulu: p × oran > 1 (oran > adil oran = 1/p). Takım değil fiyat seçilir.
- Kombine marjı katlar: n ayaklı kupon geri ödemesi rⁿ (r=0,88 → 2'li %77, 3'lü %68, 4'lü %60, 5'li %53).
- Düşük oran ≠ güvenli: varyansı düşürür, EV'yi artırmaz. %60 tutan 1,60 ortalama oran zarardır.
- Başarının ölçüsü kazanma yüzdesi değil, kalibrasyon ve kapanış oranını yenme (CLV); 100 bahis gürültüdür.

## Botta uygulananlar
| Rehber | Botta |
|---|---|
| Devig: 3 yolluda Shin/power | `model.payi_cikar` power yöntemi (8 sezonluk testte kalibre) |
| Dixon-Coles düşük skor düzeltmesi | `model.skor_tablosu` ρ = −0,05 |
| Keskin piyasa referansı | Pinnacle/Betfair/Matchbook öncelikli, yoksa medyan |
| Kalan süreye göre Poisson | `canli_model.kalan_pay` — gol yoğunluğu zamanla artar (w(t)=0,85+0,30·t/95) |
| Kırmızı kart etkisi | `canli_model.ayarla`: cezalı takım λ×0,70, rakip λ×1,25 |
| Canlı isabetli şutla Bayesci güncelleme | `canli_model.ayarla`: ±%15 sınırlı, ortalamaya çekilmiş |
| Korner/kart negatif binom | `canli_model.en_az` |
| Canlı adil oranı oranla kıyasla | Canlı oran varsa `canli_model.kalan_beklenti` piyasadan çözer |
| EV, adil oran, çeyrek Kelly (%2 tavan) | `deger.py`, Telegram `/ev ORAN YÜZDE` (kombine destekli) |
| Kombine marj uyarısı | Kupon mesajlarında rⁿ satırı |
| Şeffaf performans / kalibrasyon | Karnede "bot %X dedi, %Y tuttu (n)" |
| Sorumlu oyun | `/yardim` sonunda 18+ ve YEDAM 115 |

## Yapılamayanlar (veri yok)
- iddaa'nın gerçek oranları ve MBS: ücretsiz kaynakta yok. Kullanıcı `/ev` ile oranı kendisi girer.
- iddaa marj filtresi, "bayat oran" alarmı, CLV: iddaa oran akışı gerektirir (OddsPapi gibi ücretli kaynak).
- xG: ücretsiz canlı xG kaynağı yok; yerine isabetli şut kullanılıyor.

## Bilinen sınırlar
- Korner/kart modelleri oran verisiyle değil lig ortalamasıyla çalışır, geçmiş testi yok.
- 8 sezonluk test: bot kalibre ama ortalama büro oranıyla hafif zararda (Güçlü −%1,3).
- Bu bot bilgilendirme amaçlıdır; kazanç garantisi yoktur.

---

# Rehber 2: Canlı bahiste oran dışı tahmin ve kombine kupon seçimi

Kaynak: kullanıcının paylaştığı ikinci PDF (Aralık 2026). Rehber 1'in tüm kuralları geçerlidir;
bu katman oran/Poisson ihtimallerinin üstüne maçın "durumunu" ekler (`baglam.py`).

## Canlı bağlam kuralları (botta)
| Rehber | Botta |
|---|---|
| A1/A2 gol yoğunluğu maç ilerledikçe artar; 76-90 en gollü dilim | `canli_model.kalan_pay` (Rehber 1 ile ortak) |
| A2 0-15 dk en golsüz dilim | 15′ öncesi İY üst girişleri verilmez |
| A3 kırmızı kart: ~%30 gol düşüşü, ev/dep farklı, 80′+ etkisiz, 2. kırmızı küçük | Ev kırmızısı λ×0,68 / rakip ×1,25; dep ×0,75 / ×1,20; 80′+ yok; 2. kırmızı ×0,92 |
| A3/A9 VAR ve olay sonrası 60-90 sn veri gecikmesi | Gol/kırmızı/penaltıdan sonraki 2 dk yeni tahmin yok |
| A6 momentum/topa sahip olma/tehlikeli atak sinyal değil; isabetli şut daha iyi | Sadece son 15 dk isabetli şut kullanılır (≥2 ve skor yansıtmıyorsa λ×1,10; ikisi de 0 ise ×0,93) |
| A7 hakem, A8 derbi, A11 kart: yakın skor + 60′+, faul temposu, ilk 30 dk hakem çizgisi | Kart temposu çarpanı (0,75-1,30); 30′'da kart yoksa kart üst verilmez |
| A7 iddaa kart sayımı: sarı 1, kırmızı 2, sadece normal süre | Kart sayısı sarı + 2×kırmızı; lig ortalamaları buna göre |
| A11 korner: geride olan takım baskısı, fark açılınca düşer | Korner temposu çarpanı (0,85-1,20) |
| A11/A13 son dakika: 75′+ fark ≤1 değilse gol üst yok | 75′+ fark ≥2: gol üst verilmez, λ×0,90 |
| A12 basketbol garbage time | 4. çeyrek fark ≥20: handikap/kazanır verilmez |
| A10 günlük sinyal limiti, gerekçe, sorumlu oyun | Günde en fazla 25 otomatik canlı tahmin; her tahminde "📝 gerekçe"; 18+ · YEDAM 115 |

## Kombine (Bölüm B, botta)
- Kombine bacakları yalnızca takip edilen ana liglerden (`kupon.KUPON_LIGLERI`); egzotik ligler yok.
- 4'lü ve 5'li kuponlar "EĞLENCE" etiketli; not: en sağlamı 2-3 maç.
- Kupon notunda ilk 11 kontrolü hatırlatması (kaleci/golcü eksikse maçı çıkar).
- Aynı maçtan iki seçim kombineye girmez.

## Veri yok (yapılamayanlar)
- Hakem adı ve kart profili (ESPN vermiyor) — rehberdeki Süper Lig hakem tablosu bu yüzden kullanılamıyor.
- Canlı xG / büyük şans, uzatma süresi tabelası, değişikliğin hücum/savunma tipi, PPDA, field tilt.
- İlk 11 ve sakat listesi otomatik kontrolü.

## Sistem ve sürpriz seçenekleri (Aralık 2026, kullanıcı isteği)
- Her maçta: ★ ana seçim, alternatifler, 1,50+ (turuncu), **SİSTEM** (mavi, ≈1,90-2,30 iddaa oranı → ihtimal %39-47)
  ve **SÜRPRİZ** (mor, ≈3,10+ → ihtimal %12-29). Tahmini iddaa oranı = 0,90 / ihtimal.
- Sürpriz için İY/MS pazarları eklendi (iki yarı bağımsız Poisson, ilk yarı payı %45). 8 sezonluk testte
  (18.861 maç) 1/1 ve 2/2 hafif yüksek, dönüşler düşük çıktı → `model.KALIBRASYON_IYMS` ile düzeltildi.
- Sistem kuponları: her maçın SİSTEM seçeneğinden, kupon liglerinden, en yüksek ihtimalliler:
  3'ten 2 (3 kolon), 4'ten 3 (4 kolon), 5'ten 3-4 (15 kolon). Kartta kazanma ihtimali, en kötü/en iyi kazanç
  katı ve uzun vadeli geri dönüş (0,90^k). Sonuç, maçlar bitince bildirilir.

---

# Rehber 3: "İddaa & Canlı Bahis — AI Eğitim Rehberi" (Aralık 2026)
Rehber 1 ve 2'nin derlenmiş/düzeltilmiş hali. Önceki kuralların tamamı geçerli; yeni eklenenler:

| Rehber 3 | Botta |
|---|---|
| §2.2 overround ≠ hold (β=1,136 → overround %13,6, hold %12) | `deger.IDDAA_GERI_ODEME = 0,88` (hold) |
| §4.2 kombine EV = Π(1+EVᵢ)−1, negatif EV'li "dolgu" maç | `/ev` kombinede dolgu ayağı uyarır |
| §4.3 2026: 66.935 TL üstü ikramiyeye %20 vergi | `/ev ... 2000tl` ile net ödeme ve vergili EV |
| §12.3 EV eşiği: maç öncesi +%3, canlı +%5 | `/ev` (canlı için `/ev canli ...`) |
| §8/§12.3 stake: kanıtlanana kadar sabit %0,5–1, Kelly tavanı %2 | `/ev` miktar satırı |
| §12.1 marj filtresi | Uluslararası marjı >%10 olan maçlar kombine/sistem kuponuna girmez (`kupon.MARJ_ESIK`) |
| §12.2 kalibrasyon kapısı, her öneride n | Korner/kart "deneysel" olarak işaretli; `/rapor` pazar bazında n gösterir |
| §12.5 şeffaflık: isabet, ROI, düşüş, pazar/lig kırılımı | `/rapor [gün]`: isabet, kalibrasyon, Brier, varsayımsal ROI (en iyi büro oranı), en büyük düşüş |
| §12.6 sorumlu oyun: 18+ · YEDAM 115, limit komutu, yazılı giriş kriteri | Kart/mesajlarda 18+ · YEDAM 115; `/limit` + `/oynadim` (tutarlar sadece sohbette sabitlenmiş mesajda, depoda değil); canlıda "kriterini yaz" hatırlatması |

Yapılamayanlar: CLV takibi (iddaa oranı + Pinnacle kapanışı gerekir), cash-out değerlendirmesi, xG/npxG,
Elo, hakem shrinkage (hakem verisi yok), kadro/dinlenme bayrakları.

---

# Chatango sohbeti (Aralık 2026, kullanıcı isteği)

`sohbet.py`, canlı takip açıkken `justintvforumumuz.chatango.com` sohbetine anonim olarak bağlanır
(sadece okur, yazmaz). Oda adı `SOHBET_ODASI` ortam değişkeniyle değiştirilebilir.

| Özellik | Botta |
|---|---|
| Ek sinyal | Maç son 10 dk'da ≥5 mesaj / ≥3 kişiyle konuşuluyorsa atak ve durgun sözleri sayılır; kalan gol beklentisi en fazla ±%5 oynar, gerekçede "💬 sohbet" satırı çıkar. Tahmin kaydında `sohbet_carpan` tutulur (sonra karnede ölçülebilir). |
| Olay yakalama | 90 sn içinde ≥3 kişi gol / penaltı / kırmızı yazarsa uyarı; aynı tür 4 dk tekrarlanmaz, günde en fazla 30 uyarı. |
| Maç bulma | 5 dk'da bir: oynanan maçlardan sohbette en çok konuşulan (≥8 mesaj, ≥4 kişi) bildirilir; analizde yoksa "⚡ Canlı analiz" düğmesi `/canlitahmin` çalıştırır. Aynı maç saatte bir. |
| /sohbet | Bağlantı durumu, son 15 dk mesaj/kişi, en çok konuşulan maçlar, son 10 mesaj. `/sohbet kapat` / `/sohbet ac` uyarıları susturur/açar. |

Sınırlar: sohbet yayından 10-40 sn geride olur, çoğu mesaj tezahürat; takım adları kısaltma
sözlüğüyle eşleştirilir (gs, fb, bjk, ts, barça, psg…), yanlış eşleşme olabilir. Ana veri yine ESPN.

## /sohbettahmin (Aralık 2026)
Son 15 dk'da sohbette en az 3 mesajla konuşulan, şu an oynanan (bizim liglerdeki) en fazla 3 maç için:
- **Bot tahmini**: canlı model (sabah analizi varsa o, yoksa canlı oranlar) × sohbet çarpanı (±%5); %60-90 bandından seçilir ve takibe alınır.
- **Sohbetin tercihleri**: mesajlardan "3.5 üst", "kg var/yok", "ms 1/2/x", "X kazanır", "X gol atar", "gol gelir/gelmez" çıkarılır; kaç kişinin yazdığı ve modelin o seçeneğe verdiği ihtimal yan yana gösterilir (✅ ≥%60, 🟡 %40-60, ❌ <%40).
- **Neden?**: mesaj/kişi sayısı, kalan gol beklentisi, sohbet çarpanı, canlı bağlam (şut, kart, skor durumu), olay sözleri ve son yorumlar.
- Reklam/bonus mesajları (bonus, deneme, http, *stop*…) sinyallerden çıkarılır.

## /ortalama – tahmin siteleri + Analizlia ortalaması (Aralık 2026)
`konsensus.py`. Bugünün sabah analizindeki, başlamamış futbol maçları için:
- **Polymarket** (gamma-api.polymarket.com, anahtarsız): 1/X/2, 2,5 Alt/Üst, KG. Alış-satış ortası ≈ ihtimal. Likidite ≥ $20.000 tam ağırlık, $2.000-20.000 %30 ağırlık, altı alınmaz.
- **ClubElo** (clubelo.com/Fixtures sayfası; eski CSV API kapandı): Elo'ya dayalı 1/X/2.
- Siteler ortalaması = log havuz (Polymarket 0,65 · ClubElo 0,35); ortak tahmin = Analizlia 0,55 ⊕ siteler 0,45.
- Ortak tahmin: tek sonuç / 2,5 / KG pazarlarından %58-92 arası, %70'e en yakın; yoksa çifte şans 1-X/X-2.
- Maç eşleştirme: başlama saati ±3 saat + iki takım adı benzerliği ≥ 0,6 (`sonuc.benzerlik`).
- Kayıt: `kayitlar/ortalama_GÜN.json` (ileride ağırlıkları isabete göre ayarlamak için).
- Kullanılmayanlar: Forebet, The Analyst (403 bot engeli), Sofascore, Mackolik (kullanım koşulları), iddaa.com yazar yorumları (iç API).
- Not: Analizlia'nın MS ihtimalleri de bahis oranlarından geldiği için Polymarket'e çok yakındır; bağımsız görüş esas olarak ClubElo'dan gelir.

## /yorumlar [takım] – YouTube taraftar tahminleri (Aralık 2026)
`sosyal.py`. Instagram/Facebook kullanılmaz: Meta API'si başka hesapların yorumlarını vermez, kazıma ToS'a aykırı.
- **YouTube Data API v3** (`YOUTUBE_API_KEY`): "EV DEP tahmin" araması (son 4 gün), alakalı ilk 3 video × 200 yorum. Maç başına ≈105 kota birimi (günlük 10.000).
- Reddit kaldırıldı (Kasım 2025'ten beri yeni API erişimi onaya bağlı, pratikte alınamıyor).
- Oylar: skor tahmini (takım adı skordan sonra gelirse ona göre çevrilir), "X kazanır", ms 1/x/2, 2.5 üst/alt, kg, İngilizce over/btts/to win. Kişi başı pazar başına 1 oy; en az 5 oy; Laplace düzeltmesi.
- Taraftar satırı /ortalama'ya **katılmaz** (yanlı), sadece karşılaştırılır. Takım verilmezse kupon liglerindeki ilk 5 maç.
- Anahtarlar `canli.yml` ortam değişkenlerinde; eklenince sonraki canlı takip turunda devreye girer.

## Basketbol: /ortalama basketbol ve /yorumlar basketbol (Aralık 2026)
- Veri: `spor_verisi("basketbol")` (= /basketbol'ün analizleri, komut_GÜN.json; 2 saat önbellek, yoksa oranları çeker).
- `konsensus.polymarket_basket`: Polymarket NBA (seri 10345) ve Euroleague (10371); moneyline (iki çıktılı tek pazar,
  takım sırası Polymarket'te ters olabilir → isimle eşleşir) ve çoklu toplam çizgileri. En yakın toplam çizgisinden
  ortalama sayı geri çözülüp Analizlia'nın çizgisindeki Üst ihtimali normal dağılımla hesaplanır (σ = basketbol.LIG).
- Ortak: Analizlia %55 ⊕ Polymarket %45 (logit). Kupon: en az 2 maç varsa 2'li/3'lü.
- `/yorumlar basketbol` (ilk 5 maç) veya `/yorumlar celtics`: YouTube yorumlarından skor tahmini (60-170 arası; tek takım adı
  geçiyorsa yüksek skor o takıma), "X kazanır / wins", "220.5 üst / over 220.5" (Analizlia çizgisine ±3). Türkçe aramada
  2'den az video çıkarsa İngilizce "EV vs DEP prediction" araması da yapılır (futbolda da).

## /videoanaliz [takım|basketbol] – analiz videolarını Gemini izler (Aralık 2026)
`video.py`. YouTube Data API ile son 3 günün ≤25 dk analiz/tahmin videoları bulunur (Türkçe + İngilizce arama,
en çok izlenen 2). Video linki Gemini API'ye (`GEMINI_API_KEY`, aistudio.google.com, ücretsiz kota) verilir:
Gemini herkese açık YouTube videosunu link üzerinden izler (görüntü+ses); indirme/altyazı yok.
- JSON çıktı: mac_ile_ilgili, ozet, onemli_bilgiler, videodaki_tahminler (pazar/secim/cizgi/guven/gerekce/zaman),
  uretilen_tahmin (videoda tahmin yoksa, analize dayalı).
- Karşılaştırma: futbolda ortalama (Analizlia ⊕ Polymarket/ClubElo) ihtimali; basketbolda Analizlia ⊕ Polymarket
  kazanan + normal dağılımla toplam. ✅ ≥%60, 🟡 %45-60, ❌ <%45.
- Model sırası: GEMINI_MODEL ortam değişkeni, gemini-3.5-flash, gemini-3.6-flash, gemini-2.5-flash (404 → sıradaki).
  429 = günlük ücretsiz kota doldu.
- Kayıt: kayitlar/video_GÜN.json (kanal karnesi için ileride).
- Takım verilmezse kupon liglerinden ilk 3 futbol maçı; YouTube kotası: maç başına ≈200 birim.

## /insta – Instagram tahmin sayfaları (Aralık 2026)
`insta.py`. Resmi Instagram Graph API **Business Discovery** (kazıma yok): kullanıcının kendi Instagram işletme
hesabı üzerinden başka herkese açık işletme/içerik üreticisi hesaplarının son 36 saatlik gönderileri okunur.
Kişisel hesaplar okunamaz (API izin vermez).
- Komutlar: `/insta ekle s1 s2` (link ya da @ad olur), `/insta sil s1`, `/insta liste`, `/insta [takım]`.
- Gizli anahtarlar: `META_IG_TOKEN` (Graph API Explorer'dan, 60 günlük uzatılmış kullanıcı anahtarı; izinler
  instagram_basic, pages_show_list, pages_read_engagement, business_management), isteğe bağlı `META_IG_USER_ID`
  (yoksa /me/accounts'tan bulunur). Hata 190 = anahtar süresi doldu.
- Gönderi açıklaması + en fazla 4 görsel/kısa video (≤18 MB, büyükse kapak) Gemini'ye satır içi verilir; bugünün
  maç listesiyle JSON tahmin çıkarılır. Okunan gönderiler kayitlar/insta_GÜN.json'da önbellekli (Gemini kotası),
  bir komutta en fazla 25 yeni gönderi. Takip listesi kayitlar/insta_takip.json.
- Karşılaştırma Analizlia'nın kendi ihtimaliyle (futbol: video.futbol_ihtimal, basketbol: video.basket_ihtimal);
  2+ sayfanın aynı tahmini "ortak görüş" olarak gösterilir.

## /hepsi [takım|basketbol] – tüm kaynaklar tek ortalama (Aralık 2026)
`hepsi.py` + `canli.hepsi_komutu`. Takım verilmezse kupon liglerinden ilk 3 futbol maçı; `basketbol` → ilk 2.
Kaynaklar EŞİT ağırlıklı (kullanıcı isteği; veri gelmeyen çıkarılır): Analizlia · Siteler (Polymarket+ClubElo /
basketbolda Polymarket) · Video (Gemini) · Instagram · YouTube yorumları · Chatango sohbeti (son 1 saat, futbol).
- İhtimal veren kaynaklar doğrudan; oy veren kaynaklar (video, Instagram, yorum, sohbet) yumuşatılmış oy:
  p = (oy + K·p_bot)/(toplam oy + K), K=2. Video güveni: yüksek 1, orta 0,7, düşük 0,4; Gemini'nin ürettiği
  tahmin "düşük". Skor tahmini gol pazarlarına yarım oy.
- Birleştirme log havuz; genel tahmin %58-92 tekil pazar (yoksa çifte şans), "x/y kaynak aynı yönde".
- Basketbol oranları yalnızca `basketbol` istenirse ya da takım futbolda yoksa çekilir (oran hakkı).
- Kayıt: kayitlar/hepsi_GÜN.json.
- Hokey ve tenis (Aralık 2026): `/hepsi hokey`, `/hepsi tenis` ya da takım/oyuncu adı. İki sonuçlu (kazanan) yol:
  bot p[0], Polymarket NHL (10346) / ATP (10365) / WTA (10366) kazanan fiyatı (`konsensus.iki_eslestir`),
  Gemini video (kazanan/skor), Instagram, YouTube yorumları (`sosyal.taraftar_iki`: kazanır/win + küçük skorlar).
  Sohbet yalnızca futbolda. Diğer sporların oranları yalnızca istenirse ya da takım futbolda bulunmazsa çekilir.

## /kuponolustur [bütçe] (Aralık 2026)
`kuponolustur.py` + `canli.kupon_olustur_komutu`. Günün tüm uygun maçları: futbol (KUPON_LIGLERI, marj ≤ %10),
NBA/Euroleague, NHL, tenis. Diğer sporların analizi `spor_verisi` (2 saat önbellek; yoksa oran hakkı harcar).
- Maç başına genel ihtimal: bot + siteler + sohbet (eşit ağırlık, hepsi.py). Aynı gün /hepsi yapılmış maçta
  /hepsi'nin genel sonucu kullanılır (video/Instagram/yorum dahil). Tüm maçlara video/yorum yapılmaz (kota/süre).
- Kombine: maç başına %62-85 arası, %72'ye en yakın seçenek (tekil önce), en güvenlilerden 2/3/4/5'li; spor karışık.
- Sistem: maç başına %45-58 arası, genel'in bota göre en çok öne çıktığı seçenek; kupon.sistem_olustur.
- Tahmini iddaa oranı = 0,90 / bot ihtimali; BD = p_genel × oran − 1.
- Bütçe: günlük risk %5 (pozitif BD'li kupon varsa %10); kuponlara tutma ihtimali × (1+BD) ağırlığıyla, 4-5'li
  yarı ağırlık, 5 TL'ye yuvarlı. Etiketler: ✅ mantıklı (BD>%2) · 🟡 en güvenli · 🟠 orta risk · 🔴 eğlence.
  Mesajda kaybı kovalamama ve YEDAM 115 uyarısı var. Kayıt: kayitlar/kuponolustur_GÜN.json.

## /karne [gün] ve /hepsikupon [2|3|4] (Aralık 2026)
`hepsikarne.py` (sabah karnesi `karne.py` AYRI, ona dokunma).
- /karne: son N gün (varsayılan 30) /hepsi ve /ortalama tahminleri (maç başına komut başına son tahmin) +
  /kuponolustur kombineleri + /hepsikupon kuponları. Sonuç `sonuc.sonucu_bul`, değerlendirme `sonuc.secenek_tuttu`.
  Biten maçlar kayitlar/karne_sonuclar.json önbelleğinde. /hepsi için aynı maçlarda botun kendi tahmini de sayılır.
  Eski /hepsi kayıtlarında lig kodu yok → günün analiz dosyalarından bulunur; yenilerde lig_kodu ve bot_metin var.
- /hepsikupon: bugün/dün çalıştırılmış, başlamamış maçların son /hepsi tahminleri; güvene göre sıralanıp
  ardışık gruplara bölünür (varsayılan 2'li). Kuponlar birbiriyle maç paylaşmaz. Kayıt: kayitlar/hepsikupon_GÜN.json.

## Gemini yedek anahtar/model (Aralık 2026)
`video.gemini_istek` (video.izle ve insta.gonderiyi_oku bunu kullanır): anahtarlar GEMINI_API_KEY, GEMINI_API_KEY_2…_5
sırayla; her anahtarda modeller sırayla (3.5-flash, 3.6-flash, 2.5-flash, 3.5-flash-lite, 2.5-flash-lite).
429 → aynı anahtarda sıradaki model, hepsi dolunca sıradaki anahtar; 403/API_KEY_INVALID → anahtar atlanır.
Dolan (anahtar, model) çiftleri gün boyu hatırlanır. Not: aynı Google projesindeki anahtarlar kotayı paylaşır.

## Kupon takibi: ekran görüntüsü → canlı bildirim (Aralık 2026)
`kuponum.py` + canli.kupon_foto_ekle / kupon_takip / kuponlarim_komutu.
- Bota atılan her fotoğraf (ya da görsel dosya) kupon olarak okunur: Gemini (video.gemini_istek) JSON verir; seçimler
  standart yazıma çevrilir (MS 1/X/2, ÇŞ, x,5 Üst/Alt, KG Var/Yok, İY …, Toplam x,5 Üst/Alt).
- Maçlar ESPN'de eşleşir: futbol `soccer/all` (tek istek, ESPN'in tüm ligleri), basketbol NBA, hokey NHL; ters sıra da.
- komutlari_dinle döngüsünde dakikada bir kupon_takip: başlama, gol (anlık skorla), kırmızı kart, basketbolda çeyrek sonu,
  seçimin kesinleşmesi, maç sonu, iptal; kupon yattı/tuttu (sistem k/n destekli). Kupon başına tek toplu mesaj.
- Gizlilik: yatırım/olası kazanç KAYDEDİLMEZ (repo herkese açık); kayitlar/kuponlarim.json'da yalnızca maç/seçim/oran.
- Komutlar: /kuponlarim, /kuponsil N|hepsi. İY skoru gol dakikalarından (≤45) hesaplanır.

## /tg – herkese açık Telegram kanalları (Aralık 2026)
`tgkanal.py`. Okuma t.me/s/<kanal> web görünümünden (giriş/oturum yok); gruplar ve özel kanallar okunamaz.
- /tg ekle (ad ya da t.me linki): KONTROLSÜZ eklenir (kullanıcı isteği, Aralık 2026). Reklamlı mesajlar da okunur;
  Gemini istemi site adı/bonus/link yazmamasını söyler.
  Not: t.me/nesine, t.me/misli, t.me/sporx, t.me/mackolik resmi değil; kaçak bahis/sahte tipster kanalları (Aralık 2026).
- /tg [takım]: son 36 saatin mesajları (metin + en fazla 3 foto) Gemini'ye (insta._istem), tahminler
  _mac_bul ile eşleşir, botla karşılaştırılır. Önbellek kayitlar/tg_GÜN.json, takip kayitlar/tg_takip.json.
- /hepsi'de "Telegram" kaynağı olarak eşit ağırlıkla ortalamaya girer.

## Masa tenisi: /hepsi masa tenisi (Aralık 2026)
`masatenisi.py`. The Odds API ve ESPN'de masa tenisi yok, Polymarket masa tenisi pazarları işlem görmüyor.
OddsPapi ücretsiz paket (ODDSPAPI_KEY, ayda 250 istek; sayaç kayitlar/oddspapi_kullanim.json, 235'te durur).
/fixtures sportId=25 (30 dk önbellek) + /odds fixtureId (20 dk) → market 251, outcome 251/252, players["0"].price.
Büro başına marj arındırma, medyan (Pinnacle 2 kat); en az 2 büro. /hepsi masa tenisi: önümüzdeki 12 saatin ilk 2 maçı
(1+2 istek). Kaynaklar: oranlar (Analizlia satırı) + Instagram + Telegram kanalları; video/YouTube taranmaz.

## Rapor düzeltmeleri (12.12.2026)
- ★ ana seçimin gösterilen ihtimali ×0,92 (seçim yanlılığı), otomatik canlı ×0,94.
- Otomatik canlı tahmin 30-45. dakikalarda verilmez.
- Basketbol: fark σ ×1,15 (handikap çizgileri daha geniş), kazanır ihtimali 0,5'e doğru ×0,75.
- Canlı kart: lig ortalaması 2 kat ağırlıklı.
- Günlük kuponlar yalnız 2'li ve 3'lü; sistem yalnız 3'ten 2.
- İzlenecek: MS X ve 4,5 Üst (az tahmin edilmiş olabilir) — yeni veriyle tekrar bakılacak.
