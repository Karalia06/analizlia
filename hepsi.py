"""/hepsi: bütün kaynakları aynı anda çalıştırıp tek ortalama tahmin.

Kaynaklar (varsa):  Analizlia (bot) · Siteler (Polymarket + ClubElo) · Video analizi (Gemini) ·
Instagram sayfaları · YouTube yorumları · Chatango sohbeti.
Her kaynak aynı ihtimal biçimine çevrilir:
  futbol    : [1, X, 2], 2,5 Üst, KG Var
  basketbol : ev kazanır, toplam Üst (botun çizgisinde)
İhtimal veren kaynaklar (bot, siteler) doğrudan kullanılır. Seçim/oy veren kaynaklar (video, Instagram,
yorum, sohbet) "yumuşatılmış oy"a çevrilir: oy oranı, botun ihtimaline doğru büzülür
  p = (oylar + K·p_bot) / (toplam_oy + K)
böylece 1-2 oy ortalamayı uca savuramaz. Sonra log-odds (logaritmik) havuzla ağırlıklı birleştirilir.
Ağırlıklar: tüm kaynaklar eşit.
"""
import konsensus

# Kullanıcı isteği: tüm kaynaklar eşit ağırlıklı (veri gelmeyen kaynak çıkarılır, kalanlar eşit bölünür)
AGIRLIK = {"analizlia": 1, "siteler": 1, "video": 1, "insta": 1, "telegram": 1, "yorum": 1, "sohbet": 1}
K = 2.0                      # büzme gücü (sanal oy)
GUVEN_AGIRLIK = {"yuksek": 1.0, "orta": 0.7, "dusuk": 0.4}
ETIKET = {"analizlia": "Analizlia", "siteler": "Siteler", "video": "Video", "insta": "Instagram", "telegram": "Telegram",
          "yorum": "YT yorum", "sohbet": "Sohbet"}


# ------------------------------------------------------------------ oy toplama
class Oylar:
    """Futbol: sonuc[3], ust[evet, hayir], kg[evet, hayir]  ·  basketbol: ev[evet, hayir], ust[evet, hayir]"""

    def __init__(self):
        self.sonuc = [0.0, 0.0, 0.0]
        self.ust = [0.0, 0.0]
        self.kg = [0.0, 0.0]
        self.ev = [0.0, 0.0]
        self.n = 0

    def bos_mu(self):
        return not (sum(self.sonuc) or sum(self.ust) or sum(self.kg) or sum(self.ev))


def _f(x, v=None):
    try:
        return float(x)
    except (TypeError, ValueError):
        return v


def futbol_tahmin_ekle(o, t, w=1.0):
    """Gemini/Instagram tahmin sözlüğü {pazar, secim, cizgi} -> futbol oyları."""
    import re
    pz, sec = (t.get("pazar") or "").lower(), str(t.get("secim") or "").strip().lower()
    if pz == "ms":
        i = {"1": 0, "x": 1, "0": 1, "2": 2}.get(sec)
        if i is not None:
            o.sonuc[i] += w
    elif pz == "cifte_sans":
        s = sec.replace("-", "")
        for ch in s:
            i = {"1": 0, "x": 1, "2": 2}.get(ch)
            if i is not None:
                o.sonuc[i] += w / 2
    elif pz == "ust_alt" and abs(_f(t.get("cizgi"), 2.5) - 2.5) < 0.01:
        o.ust[0 if sec.startswith(("u", "ü", "o")) else 1] += w
    elif pz == "kg":
        o.kg[0 if sec.startswith("v") else 1] += w
    elif pz == "skor":
        m = re.match(r"(\d+)\s*[-:]\s*(\d+)", sec)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            o.sonuc[0 if a > b else 1 if a == b else 2] += w
            o.ust[0 if a + b > 2.5 else 1] += w * 0.5      # skor tahmini gol pazarlarına yarım oy
            o.kg[0 if a > 0 and b > 0 else 1] += w * 0.5
    else:
        return
    o.n += 1


def basket_tahmin_ekle(o, t, ev, dep, cizgi, w=1.0):
    import re
    import sosyal
    pz, sec = (t.get("pazar") or "").lower(), str(t.get("secim") or "").strip()
    if pz == "kazanan":
        if sosyal._bahsediyor(ev, sec) or sec.lower() in ("1", "ev"):
            o.ev[0] += w
        elif sosyal._bahsediyor(dep, sec) or sec.lower() in ("2", "dep"):
            o.ev[1] += w
        else:
            return
    elif pz == "toplam":
        L = _f(t.get("cizgi"), cizgi)
        if not cizgi or L is None or abs(L - cizgi) > 3:
            return
        o.ust[0 if sec.lower().startswith(("u", "o", "ü")) else 1] += w
    elif pz == "skor":
        m = re.match(r"(\d+)\s*[-:]\s*(\d+)", sec)
        if not m:
            return
        a, b = int(m.group(1)), int(m.group(2))
        o.ev[0 if a > b else 1] += w
        if cizgi:
            o.ust[0 if a + b > cizgi else 1] += w * 0.5
    else:
        return
    o.n += 1


def sohbet_oylari(mesajlar, ev, dep):
    """Chatango mesajlarındaki tercihler (sohbet.tercihler) -> futbol oyları, kişi başı 1."""
    import sohbet
    o = Oylar()
    for anahtar, v in sohbet.tercihler(mesajlar, ev, dep).items():
        n = len(v["kim"])
        t = anahtar[0]
        if t == "kazanir":
            o.sonuc[0 if anahtar[1] == "ev" else 2] += n
        elif t == "beraberlik":
            o.sonuc[1] += n
        elif t == "cizgi" and anahtar[1] == 2.5:
            o.ust[0 if anahtar[2] == "ust" else 1] += n
        elif t == "kg":
            o.kg[0 if anahtar[1] == "var" else 1] += n
        else:
            continue
        o.n += n
    return o


# ------------------------------------------------------------------ oy -> ihtimal (bota doğru büzülmüş)
def _buz3(c, prior):
    s = sum(c)
    return None if not s else [(c[i] + K * prior[i]) / (s + K) for i in range(3)]


def _buz2(c, prior):
    s = sum(c)
    if not s or prior is None:
        return None
    return (c[0] + K * prior) / (s + K)


def futbol_oy_ihtimal(o, bot):
    return {"p": _buz3(o.sonuc, bot["p"]), "ust": _buz2(o.ust, bot.get("ust")), "kg": _buz2(o.kg, bot.get("kg")),
            "n": o.n}


def basket_oy_ihtimal(o, bot):
    return {"ev": _buz2(o.ev, bot["ev"]), "ust": _buz2(o.ust, bot.get("ust")), "n": o.n}


# ------------------------------------------------------------------ birleştirme
def birlestir_futbol(kaynaklar):
    """kaynaklar: {ad: {"p": [..] veya None, "ust": .., "kg": ..}} -> genel + ortak tahmin."""
    p = konsensus.havuz3([(AGIRLIK[a], k.get("p")) for a, k in kaynaklar.items() if k])
    ust = konsensus.havuz2([(AGIRLIK[a], k.get("ust")) for a, k in kaynaklar.items() if k])
    kg = konsensus.havuz2([(AGIRLIK[a], k.get("kg")) for a, k in kaynaklar.items() if k])
    sec = konsensus._secenekler(p, ust, kg)
    tekil = [(k, v) for k, v in sec.items() if k in ("1", "X", "2", "U", "A", "KV", "KY") and 0.58 <= v <= 0.92]
    cifte = [(k, v) for k, v in sec.items() if k in ("1X", "X2") and 0.62 <= v <= 0.88]
    aday = tekil or cifte
    ortak = None
    if aday:
        k, v = min(aday, key=lambda x: abs(x[1] - konsensus.HEDEF))
        ortak = {"anahtar": k, "metin": konsensus.SECENEK_ADI[k], "p": v}
    # kaç kaynak aynı yönde?
    uyum = None
    if ortak:
        k = ortak["anahtar"]
        destek = toplam = 0
        for ad, d in kaynaklar.items():
            if not d:
                continue
            ks = konsensus._secenekler(d["p"] or p, d.get("ust"), d.get("kg"))
            if k in ks and (d["p"] is not None or k in ("U", "A", "KV", "KY")):
                toplam += 1
                destek += ks[k] >= 0.5
        uyum = (destek, toplam)
    return {"p": p, "ust": ust, "kg": kg}, ortak, uyum


def birlestir_basket(kaynaklar, ev, dep, cizgi):
    pe = konsensus.havuz2([(AGIRLIK[a], k.get("ev")) for a, k in kaynaklar.items() if k])
    pu = konsensus.havuz2([(AGIRLIK[a], k.get("ust")) for a, k in kaynaklar.items() if k])
    c = str(cizgi).replace(".", ",") if cizgi else ""
    sec = {f"{ev} kazanır": pe, f"{dep} kazanır": 1 - pe}
    if pu is not None:
        sec[f"Toplam {c} Üst"], sec[f"Toplam {c} Alt"] = pu, 1 - pu
    aday = [(k, v) for k, v in sec.items() if 0.58 <= v <= 0.92]
    ortak = None
    if aday:
        k, v = min(aday, key=lambda x: abs(x[1] - konsensus.HEDEF))
        ortak = {"metin": k, "p": v}
    uyum = None
    if ortak:
        destek = toplam = 0
        for d in kaynaklar.values():
            if not d:
                continue
            if "kazanır" in ortak["metin"] and d.get("ev") is not None:
                toplam += 1
                destek += (d["ev"] >= 0.5) == ortak["metin"].startswith(ev)
            elif "Toplam" in ortak["metin"] and d.get("ust") is not None:
                toplam += 1
                destek += (d["ust"] >= 0.5) == ortak["metin"].endswith("Üst")
        uyum = (destek, toplam)
    return {"ev": pe, "ust": pu}, ortak, uyum


def _y(p):
    return "  –" if p is None else f"{p * 100:3.0f}"


def tablo_futbol(kaynaklar, genel, sayilar):
    sat = ["Kaynak         1   X   2  2,5Ü  KG"]
    for ad, d in kaynaklar.items():
        if not d:
            continue
        p = d.get("p") or [None, None, None]
        et = ETIKET[ad] + (f"({sayilar[ad]})" if sayilar.get(ad) else "")
        sat.append(f"{et:<12} {_y(p[0])} {_y(p[1])} {_y(p[2])}  {_y(d.get('ust'))} {_y(d.get('kg'))}")
    sat.append(f"{'GENEL':<12} {_y(genel['p'][0])} {_y(genel['p'][1])} {_y(genel['p'][2])}  "
               f"{_y(genel.get('ust'))} {_y(genel.get('kg'))}")
    return "\n".join(sat)


def tablo_basket(kaynaklar, genel, sayilar, cizgi):
    if not cizgi:      # hokey / tenis: yalnızca kazanan
        sat = ["Kaynak        Ev  Dep"]
        for ad, d in list(kaynaklar.items()) + [("GENEL", genel)]:
            if not d or d.get("ev") is None:
                continue
            et = ETIKET.get(ad, ad) + (f"({sayilar[ad]})" if sayilar.get(ad) else "")
            sat.append(f"{et:<12} {_y(d['ev'])} {_y(1 - d['ev'])}")
        return "\n".join(sat)
    c = str(cizgi).replace(".", ",")
    sat = [f"Kaynak        Ev  Dep  {c} Üst"]
    for ad, d in list(kaynaklar.items()) + [("GENEL", genel)]:
        if not d:
            continue
        et = ETIKET.get(ad, ad) + (f"({sayilar[ad]})" if sayilar.get(ad) else "")
        e = d.get("ev")
        sat.append(f"{et:<12} {_y(e)} {_y(None if e is None else 1 - e)}   {_y(d.get('ust'))}")
    return "\n".join(sat)
