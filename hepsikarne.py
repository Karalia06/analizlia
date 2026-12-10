"""/karne (tahmin karnesi) ve /hepsikupon için yardımcılar. (Sabah karnesi ayrı: karne.py)

Karne: /hepsi, /ortalama ve /kuponolustur kayıtlarındaki tahminleri gerçek sonuçlarla karşılaştırır.
Biten maç sonuçları kayitlar/karne_sonuclar.json'da önbelleklenir (ESPN'e bir kez sorulur).
"""
import glob
import json
import math
import os
from datetime import datetime, timedelta, timezone

import sonuc

KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")
ONBELLEK = os.path.join(KAYIT, "karne_sonuclar.json")
SPOR_SIMGE = {"futbol": "⚽", "basketbol": "🏀", "hokey": "🏒", "tenis": "🎾"}


def _yukle(yol, varsayilan):
    try:
        with open(yol, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return varsayilan


def _zaman(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00"))


def _gun_dosyalari(desen, gun_sayisi):
    sinir = (datetime.now(timezone.utc) - timedelta(days=gun_sayisi)).date().isoformat()
    out = []
    for f in sorted(glob.glob(os.path.join(KAYIT, desen))):
        g = os.path.basename(f).split("_")[-1][:10]
        if g >= sinir:
            out.append(f)
    return out


_lig_idx = {}


def lig_kodu(mac_id):
    """Eski kayıtlarda lig kodu yok: o günün analiz dosyalarından bul."""
    if not _lig_idx:
        for f in glob.glob(os.path.join(KAYIT, "20??-??-??.json")) + glob.glob(os.path.join(KAYIT, "komut_*.json")):
            for m in _yukle(f, {}).get("tum", []):
                _lig_idx.setdefault(m["id"], (m.get("lig_kodu"), m.get("secim_metin") or m.get("secim")))
    return _lig_idx.get(mac_id, (None, None))


def mac_sonucu(mac, onbellek):
    """('bitti', ev, dep) / ('iptal',) / ('bekliyor',) — biteni önbellekten."""
    anahtar = f"{mac['ev']}|{mac['dep']}|{mac['baslama'][:13]}"
    if anahtar in onbellek:
        return tuple(onbellek[anahtar])
    if _zaman(mac["baslama"]) > datetime.now(timezone.utc) - timedelta(hours=2):
        return ("bekliyor",)
    try:
        r = sonuc.sonucu_bul(mac)
    except Exception:
        r = ("bekliyor",)
    if r[0] in ("bitti", "iptal"):
        onbellek[anahtar] = list(r)
    elif _zaman(mac["baslama"]) < datetime.now(timezone.utc) - timedelta(days=3):
        r = ("sonuc_yok",)              # ESPN'de bulunamadı (ör. tenis); bekleyen sayılmaz
    return r


# ------------------------------------------------------------------ toplama
def tahminleri_topla(gun_sayisi):
    """[{kaynak, spor, ev, dep, baslama, lig_kodu, metin, p, bot_metin}] — maç başına komut başına son tahmin."""
    out = {}
    for f in _gun_dosyalari("hepsi_*.json", gun_sayisi):
        for k in _yukle(f, {}).get("kayitlar", []):
            if not k.get("ortak"):
                continue
            lk, bot = lig_kodu(k["mac_id"])
            out[("hepsi", k["mac_id"])] = {
                "kaynak": "hepsi", "spor": k.get("spor", "futbol"), "ev": k["ev"], "dep": k["dep"],
                "baslama": k["baslama"], "lig_kodu": k.get("lig_kodu") or lk, "metin": k["ortak"]["metin"],
                "p": k["ortak"]["p"], "bot_metin": k.get("bot_metin") or bot}
    for f in _gun_dosyalari("ortalama_*.json", gun_sayisi):
        for x in _yukle(f, {}).get("maclar", []):
            if x.get("ortak_tahmin"):
                out[("ortalama", x["id"])] = {
                    "kaynak": "ortalama", "spor": x.get("spor", "futbol"), "ev": x["ev"], "dep": x["dep"],
                    "baslama": x["baslama"], "lig_kodu": x.get("lig_kodu"), "metin": x["ortak_tahmin"]["metin"],
                    "p": x["ortak_tahmin"]["p"], "bot_metin": lig_kodu(x["id"])[1]}
    return list(out.values())


def kuponlari_topla(gun_sayisi):
    """/kuponolustur kombine kuponları: [{boyut, ihtimal, ayaklar:[...]}]"""
    out = []
    for f in _gun_dosyalari("kuponolustur_*.json", gun_sayisi):
        d = _yukle(f, {})
        ayak = {a["id"]: a for a in d.get("kombine_ayaklar", [])}
        for k in d.get("kombine", []):
            out.append({"kaynak": "kuponolustur", "boyut": k["boyut"], "ihtimal": k["ihtimal"],
                        "ayaklar": [ayak[i] for i in k["idler"] if i in ayak]})
    for f in _gun_dosyalari("hepsikupon_*.json", gun_sayisi):
        for k in _yukle(f, {}).get("kuponlar", []):
            out.append({"kaynak": "hepsikupon", "boyut": len(k["ayaklar"]), "ihtimal": k["ihtimal"],
                        "ayaklar": k["ayaklar"]})
    return out


def degerlendir(t, onbellek):
    r = mac_sonucu(t, onbellek)
    if r[0] != "bitti":
        return r[0], None
    tut = sonuc.secenek_tuttu(t["metin"], r[1], r[2], t["ev"], t["dep"])
    return ("tuttu" if tut else "yatti") if tut is not None else "bilinmiyor", r


def karne(gun_sayisi=30):
    onbellek = _yukle(ONBELLEK, {})
    tahminler = tahminleri_topla(gun_sayisi)
    satir_detay, ozet = [], {}
    bot_ozet = {"tuttu": 0, "yatti": 0}
    for t in sorted(tahminler, key=lambda x: x["baslama"]):
        d, r = degerlendir(t, onbellek)
        o = ozet.setdefault((t["kaynak"], t["spor"]), {"tuttu": 0, "yatti": 0, "bekliyor": 0, "beklenen": 0.0})
        if d in ("tuttu", "yatti"):
            o[d] += 1
            o["beklenen"] += t["p"]
            if t["kaynak"] == "hepsi" and t.get("bot_metin"):
                bt = sonuc.secenek_tuttu(t["bot_metin"], r[1], r[2], t["ev"], t["dep"])
                if bt is not None:
                    bot_ozet["tuttu" if bt else "yatti"] += 1
        elif d == "bekliyor":
            o["bekliyor"] += 1
        satir_detay.append((t, d, r))
    kuponlar = []
    for k in kuponlari_topla(gun_sayisi):
        durumlar = [degerlendir(a, onbellek)[0] for a in k["ayaklar"]]
        if "yatti" in durumlar:
            kd = "yatti"
        elif all(x == "tuttu" for x in durumlar):
            kd = "tuttu"
        else:
            kd = "bekliyor"
        kuponlar.append((k, kd))
    os.makedirs(KAYIT, exist_ok=True)
    with open(ONBELLEK, "w", encoding="utf-8") as fh:
        json.dump(onbellek, fh, ensure_ascii=False)
    return {"detay": satir_detay, "ozet": ozet, "bot": bot_ozet, "kuponlar": kuponlar, "gun": gun_sayisi}


def mesajlar(k):
    import html
    KAD = {"hepsi": "/hepsi", "ortalama": "/ortalama"}
    sat = [f"📒 <b>KARNE</b> · son {k['gun']} gün"]
    toplam_t = toplam_y = 0
    for kaynak in ("hepsi", "ortalama"):
        satirlar = [(sp, o) for (kn, sp), o in k["ozet"].items() if kn == kaynak]
        if not satirlar:
            continue
        t = sum(o["tuttu"] for _, o in satirlar)
        y = sum(o["yatti"] for _, o in satirlar)
        b = sum(o["bekliyor"] for _, o in satirlar)
        bek = sum(o["beklenen"] for _, o in satirlar)
        toplam_t += t
        toplam_y += y
        sat.append(f"\n<b>{KAD[kaynak]}</b>: {t}/{t + y} tuttu" + (f" (%{t / (t + y) * 100:.0f})" if t + y else "")
                   + (f" · {b} bekliyor" if b else "")
                   + (f" · güvene göre beklenen ≈{bek:.1f}" if t + y else ""))
        for sp, o in sorted(satirlar, key=lambda x: x[0]):
            n = o["tuttu"] + o["yatti"]
            if n or o["bekliyor"]:
                sat.append(f"   {SPOR_SIMGE.get(sp, '•')} {sp}: {o['tuttu']}/{n}" + (f" · {o['bekliyor']} bekliyor" if o["bekliyor"] else ""))
    b = k["bot"]
    if b["tuttu"] + b["yatti"]:
        sat.append(f"\n🤖 Aynı /hepsi maçlarında botun kendi tahmini: {b['tuttu']}/{b['tuttu'] + b['yatti']} tuttu")
    if k["kuponlar"]:
        for kaynak, ad in (("kuponolustur", "/kuponolustur kombineleri"), ("hepsikupon", "/hepsikupon kuponları")):
            ks = [(x, d) for x, d in k["kuponlar"] if x["kaynak"] == kaynak]
            if ks:
                t = sum(1 for _, d in ks if d == "tuttu")
                y = sum(1 for _, d in ks if d == "yatti")
                bk = sum(1 for _, d in ks if d == "bekliyor")
                sat.append(f"\n🎟 {ad}: {t} tuttu · {y} yattı" + (f" · {bk} bekliyor" if bk else ""))
    detay = ["\n<b>Son tahminler</b>"]
    for t, d, r in [x for x in k["detay"] if x[1] in ("tuttu", "yatti", "bekliyor")][-15:]:
        simge = {"tuttu": "✅", "yatti": "❌", "bekliyor": "⏳"}[d]
        skor = f" {r[1]}-{r[2]}" if r and r[0] == "bitti" else ""
        detay.append(f"{simge} {SPOR_SIMGE.get(t['spor'], '')} {html.escape(t['ev'], quote=False)} – {html.escape(t['dep'], quote=False)}{skor} · "
                     f"{html.escape(t['metin'])} (%{t['p'] * 100:.0f}) · {KAD[t['kaynak']]}")
    if toplam_t + toplam_y < 50:
        detay.append("\n<i>Not: 50-100 tahmin birikmeden isabet oranı şans payından ayrılamaz.</i>")
    return "\n".join(sat + detay)


# ------------------------------------------------------------------ /hepsikupon
def guncel_hepsi(saat_once=0):
    """Başlamamış maçlar için en son /hepsi tahminleri (bugün ve dün çalıştırılanlar)."""
    simd = datetime.now(timezone.utc)
    out = {}
    for f in _gun_dosyalari("hepsi_*.json", 2):
        for k in _yukle(f, {}).get("kayitlar", []):
            if k.get("ortak") and _zaman(k["baslama"]) > simd + timedelta(minutes=saat_once):
                out[k["mac_id"]] = k
    return list(out.values())


def bagimsiz_kuponlar(kayitlar, boyut=None):
    """Birbiriyle maç paylaşmayan kuponlar. Her kupon farklı maçlardan; bir maç yalnızca bir kupona girer.
    boyut verilmezse: 2'li kuponlar (tek kalan maç tekli). En güvenliler ilk kupona."""
    ayaklar = []
    for k in kayitlar:
        o = k["ortak"]
        ayaklar.append({"id": k["mac_id"], "mac_id": k["mac_id"], "ev": k["ev"], "dep": k["dep"],
                        "baslama": k["baslama"], "spor": k.get("spor", "futbol"), "lig_kodu": k.get("lig_kodu"),
                        "metin": o["metin"], "secim": o["metin"], "secim_metin": o["metin"], "p": o["p"],
                        "ihtimal": round(o["p"], 4), "guven": "GÜÇLÜ" if o["p"] >= 0.70 else "ORTA", "pay": None})
    ayaklar.sort(key=lambda a: -a["p"])
    n = boyut or 2
    kuponlar = []
    for i in range(0, len(ayaklar), n):
        grup = sorted(ayaklar[i:i + n], key=lambda a: a["baslama"])
        p = math.prod(a["p"] for a in grup)
        kuponlar.append({"boyut": len(grup), "idler": [a["id"] for a in grup], "ihtimal": round(p, 4),
                         "asgari_oran": math.ceil(100 / p) / 100, "ayaklar": grup})
    return kuponlar, ayaklar
