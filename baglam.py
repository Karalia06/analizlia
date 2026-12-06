"""Oran dışı bağlam katmanı (Rehber 2: "Canlı Bahiste Oran Dışı Tahmin").

Oran/Poisson modelinin verdiği ihtimalleri maçın durumuna göre düzeltir, bazı girişleri
engeller ve her tahmine gerekçe yazar. Kullanılan veriler (ESPN, ücretsiz):
skor, dakika, olaylar (gol, kırmızı kart, oyuncu değişikliği), isabetli şut, korner,
kart, faul. Hakem ve canlı xG ücretsiz kaynakta yok.
"""
import time

# Maç başına anlık istatistik geçmişi: son 15 dakikadaki isabetli şut vb. için
_GECMIS = {}

DERBI = [{"Galatasaray", "Fenerbahce"}, {"Galatasaray", "Besiktas"}, {"Fenerbahce", "Besiktas"},
         {"Trabzonspor", "Fenerbahce"}, {"Trabzonspor", "Galatasaray"}, {"Trabzonspor", "Besiktas"},
         {"Real Madrid", "Barcelona"}, {"Real Madrid", "Atletico Madrid"}, {"Inter", "AC Milan"},
         {"Roma", "Lazio"}, {"Arsenal", "Tottenham"}, {"Liverpool", "Everton"},
         {"Manchester United", "Manchester City"}, {"Celtic", "Rangers"}, {"Boca", "River"},
         {"Olympiacos", "Panathinaikos"}, {"Ajax", "Feyenoord"}, {"Benfica", "Porto"},
         {"Benfica", "Sporting"}, {"Borussia Dortmund", "Schalke"}]


def _sade(ad):
    import unicodedata
    return unicodedata.normalize("NFKD", ad).encode("ascii", "ignore").decode()


def derbi_mi(ev, dep):
    e, d = _sade(ev), _sade(dep)
    return any(all(any(k in x for x in (e, d)) for k in cift) for cift in DERBI)


def kaydet(mac_id, dk, ist):
    """İstatistik anlık görüntüsünü sakla (son 15 dk hesapları için)."""
    if not ist or dk is None:
        return
    g = _GECMIS.setdefault(mac_id, [])
    if not g or g[-1][0] != dk:
        g.append((dk, ist.get("isabetli"), ist.get("kart"), ist.get("korner"), time.time()))
    del g[:-60]


def son15(mac_id, dk, ist):
    """Son ~15 dakikadaki isabetli şut (ev, dep). Geçmiş yoksa None."""
    g = _GECMIS.get(mac_id) or []
    eski = [x for x in g if dk - 18 <= x[0] <= dk - 12 and x[1]]
    if not eski or not ist.get("isabetli"):
        return None
    e = eski[0][1]
    return (ist["isabetli"][0] - e[0], ist["isabetli"][1] - e[1])


class Baglam:
    def __init__(self):
        self.lh = 1.0          # ev sahibi kalan gol çarpanı
        self.la = 1.0          # deplasman kalan gol çarpanı
        self.kart = 1.0        # kalan kart temposu çarpanı
        self.korner = 1.0      # kalan korner temposu çarpanı
        self.engel = None      # giriş engeli (sebep)
        self.yasak = set()     # bu maçta verilmeyecek tahmin türleri
        self.gerekce = []
        self.ist = {}

    def metin(self):
        return " · ".join(self.gerekce)


def degerlendir(mac_id, ev_ad, dep_ad, dk, ev, dep, ist, oran_tabanli=False):
    """Bağlamı çıkar. oran_tabanli=True ise (canlı oranla çözülen maç) kırmızı kart ve
    baskı zaten fiyatta olduğundan gol çarpanları uygulanmaz."""
    b = Baglam()
    ist = ist or {}
    olaylar = ist.get("olaylar") or []
    fark = ev - dep
    b.gerekce.append(f"{dk}′ · {ev}-{dep}")

    # A9/A13: olay sonrası ilk 1-2 dakika bekle (veri gecikmesi, VAR)
    son_olay = [o for o in olaylar if o[0] in ("gol", "kirmizi", "penalti") and 0 <= dk * 60 - o[1] < 120]
    if son_olay:
        b.engel = "son 2 dakikada önemli olay (gol/kırmızı) — veri gecikmesi ve VAR riski"

    # A3: kırmızı kart — etki kalan süreyle orantılı; 80'+ etkisiz; ev/deplasman farklı;
    # ikinci kırmızının etkisi küçük
    kirmizilar = [o for o in olaylar if o[0] == "kirmizi"]
    sayac = {"ev": 0, "dep": 0}
    for _, sn, taraf in kirmizilar:
        if taraf not in sayac:
            continue
        sayac[taraf] += 1
        dkk = sn // 60
        if dkk >= 80:
            b.gerekce.append(f"kırmızı kart {'ev' if taraf == 'ev' else 'dep'} {dkk}′ (geç, etkisi az)")
            continue
        if oran_tabanli:
            b.gerekce.append(f"kırmızı kart {'ev sahibi' if taraf == 'ev' else 'deplasman'} {dkk}′")
            continue
        ilk = sayac[taraf] == 1
        if taraf == "ev":
            b.lh *= 0.68 if ilk else 0.92
            b.la *= 1.25 if ilk else 1.04
        else:
            b.la *= 0.75 if ilk else 0.92
            b.lh *= 1.20 if ilk else 1.04
        b.gerekce.append(f"kırmızı kart {'ev sahibi' if taraf == 'ev' else 'deplasman'} {dkk}′"
                         f"{'' if ilk else ' (2. kırmızı)'}")
    b.ist = ist
    if kirmizilar and not oran_tabanli:
        b.ist = dict(ist)
        b.ist["kirmizi"] = (0, 0)  # canli_model.ayarla'da tekrar uygulanmasın

    # A6/A13: "gerçek baskı" — son 15 dk isabetli şut (momentum/topa sahip olma kullanılmaz)
    s15 = son15(mac_id, dk, ist)
    if s15 is not None:
        b.gerekce.append(f"son 15 dk isabetli şut {s15[0]}-{s15[1]}")
        if not oran_tabanli:
            if s15[0] >= 2 and fark <= 0:
                b.lh *= 1.10
            if s15[1] >= 2 and fark >= 0:
                b.la *= 1.10
            if s15[0] + s15[1] == 0 and dk >= 30:
                b.lh *= 0.93
                b.la *= 0.93

    # A1/A2: 0-15 en golsüz dilim → erken "üst" girişi zayıf
    if dk < 15:
        b.yasak.add("iy")
        b.gerekce.append("ilk 15 dk: erken gol girişi zayıf")

    # A11/A13: son dakika — skor farkı ≤1 değilse gol "üst" girişleri yok
    if dk >= 75:
        if abs(fark) >= 2:
            b.yasak.add("gol_ust")
            b.lh *= 0.90
            b.la *= 0.90
            b.gerekce.append("75′+ ve fark ≥2: tempo düşer")
        else:
            b.gerekce.append("75′+ yakın skor: geç gol ihtimali canlı")

    # A7/A8/A11: kart — yakın skor + 60'+, derbi, faul temposu, hakemin ilk 30 dk çizgisi
    kart_sayisi = ist.get("kart")
    if derbi_mi(ev_ad, dep_ad):
        b.kart *= 1.15
        b.gerekce.append("derbi: kart eğilimi yüksek")
    if dk >= 60:
        if abs(fark) <= 1:
            b.kart *= 1.15
            b.gerekce.append("60′+ yakın skor: taktik faul/zaman kartı artar")
        elif abs(fark) >= 3:
            b.kart *= 0.80
    faul = ist.get("faul")
    if faul is not None and dk >= 20:
        tempo = faul / dk
        if tempo > 0.30:
            b.kart *= 1.10
            b.gerekce.append(f"faul temposu yüksek ({faul} faul)")
        elif tempo < 0.18:
            b.kart *= 0.92
    if kart_sayisi is not None and dk >= 30:
        if kart_sayisi == 0:
            b.kart *= 0.88
            b.yasak.add("kart_ust_erken")
            b.gerekce.append("hakem ilk 30 dk'da kart çıkarmadı")
        elif kart_sayisi >= 3 and dk <= 40:
            b.kart *= 1.10
            b.gerekce.append("hakem çizgisi sert (erken kartlar)")

    # A11: korner — geride olan takım baskısı; fark açılınca düşer
    if dk >= 55:
        if abs(fark) == 1:
            b.korner *= 1.10
            b.gerekce.append("geride olan takım baskıda: korner artar")
        elif abs(fark) >= 3:
            b.korner *= 0.88

    # tek tek faktörler üst üste binip aşırıya kaçmasın
    b.kart = max(0.75, min(1.30, b.kart))
    b.korner = max(0.85, min(1.20, b.korner))
    b.lh = max(0.55, min(1.40, b.lh))
    b.la = max(0.55, min(1.40, b.la))
    return b


def uygula(adaylar, b):
    """Engellenen türleri çıkar. adaylar: [(kategori, metin, p, kural)]"""
    out = []
    for x in adaylar:
        kat, metin, p, kural = x
        if kat in b.yasak:
            continue
        if "gol_ust" in b.yasak and kural[0] == "gol":
            continue
        if "kart_ust_erken" in b.yasak and kural[0] == "kart_ust":
            continue
        out.append(x)
    return out


def basketbol_engel(donem, ev, dep):
    """A12: farkın açıldığı son çeyrek ('garbage time') — handikap/kazanır güvenilmez."""
    if donem >= 4 and abs(ev - dep) >= 20:
        return {"handikap", "sonuc"}
    return set()
