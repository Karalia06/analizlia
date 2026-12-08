"""Chatango sohbet dinleyicisi (justintvforumumuz.chatango.com).

Arka planda sohbete anonim (sadece okuyan) olarak bağlanır, mesajları hafızada tutar ve
canlı takibe dört şey sağlar:
  1. Ek sinyal   : bir maç sohbette çok konuşuluyorsa ve "atak/pozisyon" sözleri ağır basıyorsa
                   canlı gol beklentisini en fazla ±%5 oynatır (gerekçede yazar).
  2. Olay yakalama: kısa sürede birkaç kişi "gol / penaltı / kırmızı" yazarsa Telegram uyarısı.
  3. Maç bulma   : sohbette çok konuşulan, oynanan bir maçı bildirir (analiz düğmesiyle).
  4. /sohbet     : son 15 dakikanın özeti ve son mesajlar.

Not: maç izleme sohbetleri yayından 10-40 sn geride olur; ana veri kaynağı yine ESPN'dir.
Sohbetin etkisi bilerek küçük tutuldu.
"""
import html
import json
import os
import random
import re
import sys
import threading
import time
from collections import deque

ODA = os.environ.get("SOHBET_ODASI", "justintvforumumuz")
KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")
AYAR_YOLU = os.path.join(KAYIT, "sohbet_ayar.json")

SAKLA_SN = 3600                 # hafızada 1 saatlik mesaj tutulur
SINYAL_PENCERE = 600            # ek sinyal / maç bulma: son 10 dk
SINYAL_EN_AZ_MESAJ = 5
SINYAL_EN_AZ_KISI = 3
SINYAL_TAVAN = 0.05             # gol beklentisini en fazla ±%5 oynatır
OLAY_PENCERE = 90               # olay yakalama: son 90 sn
OLAY_EN_AZ_KISI = 3
OLAY_BEKLEME = 240              # aynı tür uyarı 4 dk içinde tekrarlanmaz
GUNLUK_UYARI_LIMIT = 30
BULMA_EN_AZ_MESAJ = 8
BULMA_EN_AZ_KISI = 4

# ------------------------------------------------------------------ Chatango sunucusu
_TSW = [['5', 75], ['6', 75], ['7', 75], ['8', 75], ['16', 75], ['17', 75], ['18', 75], ['9', 95],
        ['11', 95], ['12', 95], ['13', 95], ['14', 95], ['15', 95], ['19', 110], ['23', 110],
        ['24', 110], ['25', 110], ['26', 110], ['28', 104], ['29', 104], ['30', 104], ['31', 104],
        ['32', 104], ['33', 104], ['35', 101], ['36', 101], ['37', 101], ['38', 101], ['39', 101],
        ['40', 101], ['41', 101], ['42', 101], ['43', 101], ['44', 101], ['45', 101], ['46', 101],
        ['47', 101], ['48', 101], ['49', 101], ['50', 101], ['52', 110], ['53', 110], ['55', 110],
        ['57', 110], ['58', 110], ['59', 110], ['60', 110], ['61', 110], ['62', 110], ['63', 110],
        ['64', 110], ['65', 110], ['66', 110], ['68', 95], ['71', 116], ['72', 116], ['73', 116],
        ['74', 116], ['75', 116], ['76', 116], ['77', 116], ['78', 116], ['79', 116], ['80', 116],
        ['81', 116], ['82', 116], ['83', 116], ['84', 116]]


# Özel sunucusu olan odalar (md5(oda adı) -> sunucu no). Açılışta Chatango'dan güncellenir.
_EX = {"856c72b367c65b0a8b313d3d46d1bb79": 67}   # justintvforumumuz -> s67
_tablo_alindi = False


def tablo_guncelle():
    """Chatango'nun güncel sunucu tablosunu (_chatangoTagserver) indir."""
    global _TSW, _EX, _tablo_alindi
    import json as _json
    import requests
    r = requests.get("https://st.chatango.com/cfg/nc/r.json", timeout=15).json()["r"]
    h = requests.get(f"https://st.chatango.com/h5/gz/r{r}/id.html", timeout=20).text
    a = h.index("_chatangoTagserver = ") + len("_chatangoTagserver = ")
    t = _json.loads(h[a:h.index("</script>", a)].strip().rstrip(";"))
    _TSW = [[n, t["sw"][g]] for n, g in t["sm"]]
    _EX = {k: int(v) for k, v in t["ex"].items()}
    _tablo_alindi = True


def sunucu(oda):
    import hashlib
    ozel = _EX.get(hashlib.md5(oda.encode()).hexdigest())
    if ozel:
        return f"s{ozel}.chatango.com"
    g = oda.replace('_', 'q').replace('-', 'q')
    fnv = int(g[:min(5, len(g))], 36)
    lnv = g[6:6 + min(3, len(g) - 5)]
    try:
        lnv = int(lnv, 36)
    except ValueError:
        lnv = 1000
    lnv = 1000 if lnv <= 1000 else lnv
    num = (fnv % lnv) / lnv
    top = sum(w for _, w in _TSW)
    c = 0
    for s, w in _TSW:
        c += w / top
        if num <= c:
            return f"s{s}.chatango.com"
    return f"s{_TSW[-1][0]}.chatango.com"


def _temizle(ham):
    t = re.sub(r"<[^>]+>", "", ham)
    return html.unescape(t).replace("\n", " ").strip()


def ayristir(satir):
    """Chatango 'b:'/'i:' satırını (mesaj) sözlüğe çevir. Değilse None."""
    parca = satir.split(":")
    if len(parca) < 10 or parca[0] not in ("b", "i"):
        return None
    a = parca[1:]
    try:
        t = float(a[0])
    except ValueError:
        t = time.time()
    ad = a[1] or a[2] or ""
    kim = (ad or f"anon{a[3]}").lower()
    metin = _temizle(":".join(a[9:]))
    if not metin:
        return None
    return {"t": t, "kim": kim, "ad": ad or "anon", "metin": metin}


# ------------------------------------------------------------------ metin işleme
_TR = str.maketrans("çğıöşüâîûÇĞİIÖŞÜ", "cgiosuaiucgiiosu")


def norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", s.translate(_TR).lower())   # Málaga -> malaga, Atlético -> atletico
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9 ]", " ", s)


def kelimeler(s):
    return norm(s).split()


# Türk taraftarın sık kullandığı kısaltmalar (normalize edilmiş takım adı parçası -> takma adlar)
TAKMA = {
    "galatasaray": ["gs", "cimbom", "galata", "aslan"],
    "fenerbahce": ["fb", "fener", "fenerbahce", "kanarya"],
    "besiktas": ["bjk", "besiktas", "kartal"],
    "trabzonspor": ["ts", "trabzon", "bordo"],
    "basaksehir": ["basaksehir", "ibfk"],
    "barcelona": ["barca", "barcelona", "barsa"],
    "real madrid": ["real", "madrid", "rm"],
    "atletico": ["atletico", "atleti"],
    "manchester city": ["city", "mancity"],
    "manchester united": ["united", "manu"],
    "bayern": ["bayern"],
    "dortmund": ["dortmund", "bvb"],
    "paris saint germain": ["psg", "paris"],
    "inter": ["inter"],
    "internazionale": ["inter"],
    "juventus": ["juve", "juventus"],
    "ac milan": ["milan"],
    "tottenham": ["tottenham", "spurs"],
}
GENEL = {"fc", "cf", "sk", "as", "ac", "sc", "afc", "united", "city", "club", "de", "real",
         "sporting", "athletic", "spor", "the", "and", "1", "04", "05", "09"}


def takim_anahtarlari(ad):
    """Takım adından sohbette aranacak kelimeler."""
    n = norm(ad).strip()
    out = set()
    for tam, takma in TAKMA.items():
        if tam in n:
            out.update(takma)
    for i, w in enumerate(n.split()):
        if len(w) >= 4 and w not in GENEL:
            out.add(w)
        elif i == 0 and len(w) == 3 and w not in GENEL:   # AEK, PSV, LASK gibi kısaltma adlar (tam eşleşme)
            out.add(w)
    return out


TAM = {"inter", "real", "city", "united", "paris", "milan", "aslan", "kartal", "bordo"}


def _gecer_mi(anahtar, kelime_listesi):
    if len(anahtar) <= 3 or anahtar in TAM:     # gs, fb, bjk, inter: tam eşleşme
        return anahtar in kelime_listesi
    return any(w.startswith(anahtar) for w in kelime_listesi)   # "fenerin", "galatasarayi"


OLAY = {
    "gol": re.compile(r"\bg+o+l+\b|\bgo{2,}l|\bgoo+"),
    "penaltı": re.compile(r"\bpenalt|\bpenaltii|\bpenalti"),
    "kırmızı": re.compile(r"\bkirmizi|\bkirmizi kart|\bihrac|\batild"),
}
ATAK = re.compile(r"\b(baski|bastir|pozisyon|direk|kacirdi|kacti|kurtardi|sut|gelir|gelecek|"
                  r"geliyor|yuklen|kanat|firsat|tehlike|abaniyor|ataga)")
DURGUN = re.compile(r"\b(sikici|uyuyor|uyku|uyudu|durgun|tempo yok|pas pas|oyun yok|bos|"
                    r"kapanmis|kapandi|yavas|bitti bu)")


def _eski_ssl():
    """Chatango sunucuları eski TLS yeniden anlaşması istiyor; Python 3.12+ bunu varsayılan reddeder."""
    import ssl
    ctx = ssl.create_default_context()
    ctx.options |= getattr(ssl, "OP_LEGACY_SERVER_CONNECT", 0x4)
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=1")
    except ssl.SSLError:
        pass
    return ctx


# ------------------------------------------------------------------ dinleyici
class Dinleyici:
    def __init__(self, oda=ODA):
        self.oda = oda
        self.mesajlar = deque()
        self.kilit = threading.Lock()
        self.bagli = False
        self.son_hata = ""
        self.baglanti_sayisi = 0
        self.toplam = 0
        self.sunucu = sunucu(oda)
        self._calis = True
        self._son_uyari = {}
        self._uyari_gun = ("", 0)
        self._bildirilen_mac = {}
        self._duz_dene = False
        self.oturum = ""
        self.deneme = 0

    # --- bağlantı
    def baslat(self):
        th = threading.Thread(target=self._dongu, daemon=True)
        th.start()
        return th

    def _dongu(self):
        try:
            from websockets.sync.client import connect
        except ImportError:  # çalışan görev yeni kodu çekti ama paket yüklü değil: kendin yükle
            import subprocess
            subprocess.run([sys.executable, "-m", "pip", "install", "-q", "websockets>=13"], check=False)
            try:
                from websockets.sync.client import connect
            except ImportError:
                self.son_hata = "websockets paketi yüklenemedi"
                print("sohbet:", self.son_hata, file=sys.stderr)
                return
        try:
            tablo_guncelle()
        except Exception as e:
            print("sohbet: sunucu tablosu alınamadı, kayıtlı tablo kullanılıyor:", e, file=sys.stderr)
        self.sunucu = sunucu(self.oda)
        adaylar = [self.sunucu] + [f"s{s}.chatango.com" for s, _ in _TSW if f"s{s}.chatango.com" != self.sunucu]
        bekle, sira = 5, 0
        while self._calis:
            host = adaylar[sira % len(adaylar)]
            # Chatango eski TLS kullanıyor: önce şifreli (8081, eski uyum açık), olmazsa düz (8080)
            sifresiz = self._duz_dene
            adres = f"ws://{host}:8080/" if sifresiz else f"wss://{host}:8081/"
            try:
                with connect(adres, origin="http://st.chatango.com",
                             user_agent_header="Mozilla/5.0", open_timeout=15,
                             close_timeout=5, max_size=2 ** 22,
                             **({} if sifresiz else {"ssl": _eski_ssl()})) as ws:
                    # Chatango sırası: önce sürüm ("v"), sunucu "v:..." deyince anonim giriş (bauth)
                    ws.send("v\x00")
                    self.deneme += 1
                    son_ping = time.time()
                    dogrulandi = False
                    while self._calis:
                        try:
                            veri = ws.recv(timeout=20)
                        except TimeoutError:
                            veri = None
                        if time.time() - son_ping > 20:
                            ws.send("\r\n\x00")
                            son_ping = time.time()
                        if veri is None:
                            continue
                        if isinstance(veri, bytes):
                            veri = veri.decode("utf-8", "replace")
                        for satir in veri.split("\x00"):
                            satir = satir.strip("\r\n")
                            if not satir:
                                continue
                            komut = satir.split(":", 1)[0]
                            if komut == "v" and not dogrulandi:
                                ws.send(f"bauth:{self.oda}:{self.oturum}::\x00")
                            elif komut == "ok" and len(satir.split(":")) > 2:
                                self.oturum = satir.split(":")[2]   # oturum kimliği (sonraki bağlantılar)
                            if komut in ("ok", "inited") and not dogrulandi:
                                dogrulandi = True
                                self.bagli, self.sunucu, self.son_hata = True, host, ""
                                self.baglanti_sayisi += 1
                                bekle = 5
                                print(f"sohbet: {self.oda} odasına bağlandı ({host})", file=sys.stderr)
                            elif komut in ("denied", "badlogin"):
                                raise ConnectionError(f"oda reddetti ({komut})")
                            elif komut in ("b", "i"):
                                m = ayristir(satir)
                                if m:
                                    self._ekle(m)
            except Exception as e:
                self.son_hata = f"{type(e).__name__}: {e}"[:200]
                if not self.bagli and self.baglanti_sayisi == 0:
                    self._duz_dene = not self._duz_dene   # şifreli/düz sırayla dene
                print("sohbet bağlantı hatası:", host, self.son_hata, file=sys.stderr)
                if (not self.bagli and "reddetti" not in self.son_hata and self.baglanti_sayisi == 0
                        and not self._duz_dene):
                    sira += 1          # hiç bağlanamadıysa sıradaki sunucuyu dene
            self.bagli = False
            time.sleep(bekle)
            bekle = min(bekle * 2, 120)

    def _ekle(self, m):
        with self.kilit:
            if m["t"] > time.time() + 60:
                m["t"] = time.time()
            self.mesajlar.append(m)
            self.toplam += 1
            sinir = time.time() - SAKLA_SN
            while self.mesajlar and self.mesajlar[0]["t"] < sinir:
                self.mesajlar.popleft()

    def son(self, saniye):
        sinir = time.time() - saniye
        with self.kilit:
            return [m for m in self.mesajlar if m["t"] >= sinir]

    # --- maç bazlı ölçümler
    def mac_mesajlari(self, ev_ad, dep_ad, saniye=SINYAL_PENCERE):
        a_ev, a_dep = takim_anahtarlari(ev_ad), takim_anahtarlari(dep_ad)
        out = []
        for m in self.son(saniye):
            if spam_mi(m["metin"]):
                continue
            w = kelimeler(m["metin"])
            if any(_gecer_mi(k, w) for k in a_ev) or any(_gecer_mi(k, w) for k in a_dep):
                out.append(m)
        return out

    def sinyal(self, ev_ad, dep_ad, saniye=SINYAL_PENCERE):
        """(çarpan, açıklama). Yeterli konuşma yoksa (1.0, '')."""
        mm = self.mac_mesajlari(ev_ad, dep_ad, saniye)
        kisi = {m["kim"] for m in mm}
        if len(mm) < SINYAL_EN_AZ_MESAJ or len(kisi) < SINYAL_EN_AZ_KISI:
            return 1.0, ""
        atak = sum(1 for m in mm if ATAK.search(norm(m["metin"])))
        durgun = sum(1 for m in mm if DURGUN.search(norm(m["metin"])))
        if atak + durgun < 2:
            return 1.0, f"💬 sohbette {len(mm)} mesaj, belirgin yön yok"
        skor = (atak - durgun) / (atak + durgun)          # -1 .. +1
        guc = min(1.0, (atak + durgun) / 8)              # az sözle küçük etki
        carpan = 1 + SINYAL_TAVAN * skor * guc
        yon = "atak/pozisyon konuşuluyor" if skor > 0 else "maç durgun deniyor" if skor < 0 else "karışık"
        return carpan, f"💬 sohbet: {len(mm)} mesaj/{len(kisi)} kişi, {yon} (gol beklentisi ×{carpan:.2f})"

    def en_cok_konusulan(self, maclar, saniye=SINYAL_PENCERE):
        """maclar: [{'ev':..,'dep':..,...}] -> [(mac, mesaj_sayısı, kişi_sayısı)] çoktan aza."""
        sonuc = []
        for m in maclar:
            mm = self.mac_mesajlari(m["ev"], m["dep"], saniye)
            if mm:
                sonuc.append((m, len(mm), len({x["kim"] for x in mm})))
        sonuc.sort(key=lambda x: (-x[1], -x[2]))
        return sonuc

    # --- olay yakalama
    def olaylar(self):
        """Son OLAY_PENCERE saniyede en az OLAY_EN_AZ_KISI kişinin yazdığı olaylar."""
        mm = [m for m in self.son(OLAY_PENCERE) if not spam_mi(m["metin"])]
        out = []
        for tur, rx in OLAY.items():
            ilgili = [m for m in mm if rx.search(norm(m["metin"]))]
            kisi = {m["kim"] for m in ilgili}
            if len(kisi) >= OLAY_EN_AZ_KISI:
                out.append((tur, ilgili, len(kisi)))
        return out

    def uyari_hakki(self, anahtar, gun):
        simd = time.time()
        g, n = self._uyari_gun
        if g != gun:
            self._uyari_gun = (gun, 0)
            n = 0
        if n >= GUNLUK_UYARI_LIMIT or simd - self._son_uyari.get(anahtar, 0) < OLAY_BEKLEME:
            return False
        self._son_uyari[anahtar] = simd
        self._uyari_gun = (gun, n + 1)
        return True

    def mac_bildirildi_mi(self, mac_id, sure=3600):
        if time.time() - self._bildirilen_mac.get(mac_id, 0) < sure:
            return True
        self._bildirilen_mac[mac_id] = time.time()
        return False


# ------------------------------------------------------------------ ayarlar (uyarı aç/kapa)
def ayar_oku():
    try:
        with open(AYAR_YOLU, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return {"uyari": True, "ilk_baglanti_bildirildi": False}


def ayar_yaz(d):
    os.makedirs(KAYIT, exist_ok=True)
    with open(AYAR_YOLU, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)


# ------------------------------------------------------------------ özet
def ozet(d, maclar):
    if d is None:
        return "💬 Sohbet dinleyicisi çalışmıyor."
    son15 = d.son(900)
    kisi = {m["kim"] for m in son15}
    durum = (f"🟢 bağlı ({d.sunucu})" if d.bagli else
             f"🔴 bağlı değil · {d.sunucu} · {d.deneme}. deneme ({html.escape(d.son_hata or 'bağlanıyor')})")
    satir = [f"💬 <b>SOHBET</b> · {html.escape(d.oda)} · {durum}",
             f"Son 15 dk: <b>{len(son15)}</b> mesaj, <b>{len(kisi)}</b> kişi"]
    olay = {tur: sum(1 for m in son15 if rx.search(norm(m["metin"]))) for tur, rx in OLAY.items()}
    if any(olay.values()):
        satir.append("Olay sözleri: " + " · ".join(f"{k} {v}" for k, v in olay.items() if v))
    ek = d.en_cok_konusulan(maclar, 900)[:5]
    if ek:
        satir.append("\n🔥 <b>En çok konuşulan maçlar</b>")
        satir += [f"• {html.escape(m['ev'])} – {html.escape(m['dep'])}: {n} mesaj, {k} kişi"
                  for m, n, k in ek]
    if son15:
        satir.append("\n🗨 <b>Son mesajlar</b>")
        for m in son15[-10:]:
            satir.append(f"<i>{html.escape(m['ad'][:14])}:</i> {html.escape(m['metin'][:120])}")
    satir.append("\n<i>Sohbet yayından 10-40 sn geride olabilir; tahminde küçük bir ek sinyal "
                 "olarak kullanılıyor. /sohbet kapat – uyarıları sustur · /sohbet ac – aç</i>")
    return "\n".join(satir)


# ------------------------------------------------------------------ sohbetteki bahis tercihleri
SPAM = re.compile(r"bonus|deneme|\bhttp|www|\bstop\b|\bstar\b|para yollama|uye ol|kayit ol|promosyon")


def spam_mi(metin):
    return bool(SPAM.search(norm(metin)))


_CIZGI = re.compile(r"\b(\d)\s?5\s?(ust|alt)\b")


def tercihler(mesajlar, ev_ad, dep_ad):
    """Sohbet mesajlarından bahis tercihlerini çıkar.
    Döner: {anahtar: {"kim": set, "ornek": metin}}; anahtar örn. ('cizgi', 3.5, 'ust'),
    ('kg', 'var'), ('kazanir', 'ev'|'dep'), ('beraberlik',), ('takim_gol', 'ev', True), ('gol_gelir', True)"""
    a_ev, a_dep = takim_anahtarlari(ev_ad), takim_anahtarlari(dep_ad)
    out = {}

    def ekle(k, m):
        d = out.setdefault(k, {"kim": set(), "ornek": m["metin"][:60]})
        d["kim"].add(m["kim"])

    for m in mesajlar:
        if spam_mi(m["metin"]):
            continue
        n = norm(m["metin"])
        w = n.split()
        if "iy" in w or "ilk yari" in n or "korner" in n or "kart" in n:
            continue   # ilk yarı/korner/kart tercihleri bu komutta yok
        ev_var = any(_gecer_mi(k, w) for k in a_ev)
        dep_var = any(_gecer_mi(k, w) for k in a_dep)
        taraf = "ev" if ev_var and not dep_var else "dep" if dep_var and not ev_var else None
        for x, yon in _CIZGI.findall(n):   # "sevilla 3.5 üst" sohbette genelde maç toplamı demek
            ekle(("cizgi", int(x) + 0.5, yon), m)
        if re.search(r"\bkg (var|olur)|karsilikli gol (var|olur)|\bkgv\b", n):
            ekle(("kg", "var"), m)
        if re.search(r"\bkg yok|karsilikli gol yok|\bkgy\b", n):
            ekle(("kg", "yok"), m)
        if re.search(r"\bms ?1\b", n):
            ekle(("kazanir", "ev"), m)
        elif re.search(r"\bms ?2\b", n):
            ekle(("kazanir", "dep"), m)
        elif re.search(r"\bms ?(x|0)\b|berabere", n):
            ekle(("beraberlik",), m)
        if taraf and re.search(r"\b(kazanir|kazanacak|alir|alacak|yener|yenecek|kazandi)\b", n):
            ekle(("kazanir", taraf), m)
        if taraf and re.search(r"gol (atar|atacak|bulur|bulacak)|atar bu|atacak bu", n):
            ekle(("takim_gol", taraf, True), m)
        if taraf and re.search(r"gol (atamaz|atmaz|bulamaz)", n):
            ekle(("takim_gol", taraf, False), m)
        if re.search(r"\bgol (gelir|gelecek|olur|geliyor)|bir gol daha|1 gol daha", n):
            ekle(("gol_gelir", True), m)
        if re.search(r"gol (gelmez|olmaz|cikmaz)|boyle biter|bu skorla biter", n):
            ekle(("gol_gelir", False), m)
    return out


def _pois(lmb, k):
    import math
    return math.exp(-lmb) * lmb ** k / math.factorial(k)


def ihtimal(anahtar, lh, la, ev, dep):
    """Kalan gol beklentisi (lh, la) ve mevcut skorla sohbet tercihinin ihtimali + iddaa yazısı."""
    ust = 10
    tablo = [[_pois(lh, i) * _pois(la, j) for j in range(ust)] for i in range(ust)]

    def p(f):
        return sum(tablo[i][j] for i in range(ust) for j in range(ust) if f(ev + i, dep + j, i, j))

    t = anahtar[0]
    if t == "cizgi":
        c, yon = anahtar[1], anahtar[2]
        return p(lambda a, b, i, j: (a + b > c) == (yon == "ust")), f"MS {str(c).replace('.', ',')} {'Üst' if yon == 'ust' else 'Alt'}"
    if t == "kg":
        var = p(lambda a, b, i, j: a > 0 and b > 0)
        return (var, "KG Var") if anahtar[1] == "var" else (1 - var, "KG Yok")
    if t == "kazanir":
        if anahtar[1] == "ev":
            return p(lambda a, b, i, j: a > b), "MS 1"
        return p(lambda a, b, i, j: b > a), "MS 2"
    if t == "beraberlik":
        return p(lambda a, b, i, j: a == b), "MS X"
    if t == "takim_gol":
        evm = anahtar[1] == "ev"
        atar = p(lambda a, b, i, j: (i if evm else j) > 0)
        return (atar, "{} bir gol daha atar") if anahtar[2] else (1 - atar, "{} başka gol atamaz")
    if t == "gol_gelir":
        g = 1 - tablo[0][0]
        return (g, f"MS {ev + dep},5 Üst (bir gol daha)") if anahtar[1] else (1 - g, f"MS {ev + dep},5 Alt (gol gelmez)")
    return None, ""
