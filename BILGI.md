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
