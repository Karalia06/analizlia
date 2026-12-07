"""Rehber 3 §12.5: şeffaf performans raporu (isabet, kalibrasyon, Brier, varsayımsal ROI, düşüş)."""
import glob
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TR = ZoneInfo("Europe/Istanbul")
KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")


def _gunler(gun_sayisi):
    bas = datetime.now(TR).date() - timedelta(days=gun_sayisi)
    return lambda g: g >= bas.isoformat()


def topla(gun_sayisi=30):
    uygun = _gunler(gun_sayisi)
    sabah, canli = [], []
    for yol in sorted(glob.glob(os.path.join(KAYIT, "20*.json"))):
        g = os.path.basename(yol)[:10]
        if not uygun(g):
            continue
        k = json.load(open(yol, encoding="utf-8"))
        sec = set(k.get("secilen", []))
        for m in k["tum"]:
            if m["id"] in sec and m.get("sonuc_durum") == "bitti":
                sabah.append({**m, "gun": g})
    for yol in sorted(glob.glob(os.path.join(KAYIT, "canli_20*.json"))):
        g = os.path.basename(yol)[6:16]
        if not uygun(g):
            continue
        for t in json.load(open(yol, encoding="utf-8")).get("tahminler", []):
            if t.get("sonuc") is not None:
                canli.append({**t, "gun": g})
    return sabah, canli


def _ozet(xs, p_ad, t_ad):
    n = len(xs)
    if not n:
        return None
    tut = sum(1 for x in xs if x[t_ad])
    bek = sum(x[p_ad] for x in xs)
    brier = sum((x[p_ad] - (1 if x[t_ad] else 0)) ** 2 for x in xs) / n
    return n, tut, bek, brier


def metin(gun_sayisi=30):
    sabah, canli = topla(gun_sayisi)
    y = lambda a, b: f"%{100 * a / b:.0f}" if b else "–"
    s = [f"📊 <b>PERFORMANS RAPORU</b> · son {gun_sayisi} gün"]
    o = _ozet(sabah, "ihtimal", "tuttu")
    if o:
        n, t, b, br = o
        s.append(f"\n<b>Günün seçimleri (★)</b>\n{t}/{n} tuttu ({y(t, n)}) · bot {y(b, n)} demişti · "
                 f"Brier {br:.3f}".replace(".", ","))
        # varsayımsal ROI: en iyi büro oranıyla 100 TL sabit (iddaa'da sonuç daha kötü olur)
        kasa, tepe, dusus, oynanan = 0.0, 0.0, 0.0, 0
        for m in sorted(sabah, key=lambda x: (x["gun"], x["baslama"])):
            oran = m.get("piyasa_oran")
            if not oran:
                continue
            oynanan += 1
            kasa += (oran - 1) * 100 if m["tuttu"] else -100
            tepe = max(tepe, kasa)
            dusus = max(dusus, tepe - kasa)
        if oynanan:
            s.append(f"Varsayımsal (en iyi büro oranı, 100 TL sabit, n={oynanan}): "
                     f"{kasa:+.0f} TL · ROI %{kasa / oynanan:+.1f} · en büyük düşüş {dusus:.0f} TL"
                     .replace(".", ","))
        pazar = {}
        for m in sabah:
            pazar.setdefault(m.get("secim"), []).append(m)
        satir = [f"{k}: {sum(x['tuttu'] for x in v)}/{len(v)}" for k, v in
                 sorted(pazar.items(), key=lambda kv: -len(kv[1]))[:6]]
        s.append("Pazar: " + " · ".join(satir))
        lig = {}
        for m in sabah:
            lig.setdefault(m.get("lig"), []).append(m)
        satir = [f"{k}: {sum(x['tuttu'] for x in v)}/{len(v)}" for k, v in
                 sorted(lig.items(), key=lambda kv: -len(kv[1]))[:6]]
        s.append("Lig: " + " · ".join(satir))
    o = _ozet(canli, "ihtimal", "sonuc")
    if o:
        n, t, b, br = o
        s.append(f"\n<b>Canlı tahminler</b>\n{t}/{n} tuttu ({y(t, n)}) · bot {y(b, n)} demişti · "
                 f"Brier {br:.3f}".replace(".", ","))
        kat = {}
        for x in canli:
            kat.setdefault(x.get("kategori") or "gol", []).append(x)  # eski kayıtlar: gol
        adlar = {"gol": "Gol", "iy": "İY", "kg": "KG", "sonuc": "Sonuç", "korner": "Korner*",
                 "kart": "Kart*", "handikap": "Handikap", "toplam_ust": "Toplam üst",
                 "toplam_alt": "Toplam alt"}
        satir = []
        for k_, v in sorted(kat.items(), key=lambda kv: -len(kv[1])):
            bek_ = sum(x["ihtimal"] for x in v)
            satir.append(f"{adlar.get(k_, k_)}: {sum(x['sonuc'] for x in v)}/{len(v)} "
                         f"(bot {y(bek_, len(v))})")
        s.append("Tür: " + " · ".join(satir))
        s.append("<i>* deneysel pazar (geçmiş testi yok)</i>")
    if len(s) == 1:
        s.append("Henüz sonuçlanmış tahmin yok.")
    s.append("\n<i>Brier: 0'a ne kadar yakınsa o kadar iyi (yazı-tura 0,25). "
             "Birkaç yüz tahmin olmadan sonuçlar büyük ölçüde şanstır. 18+ · YEDAM 115</i>")
    return "\n".join(s)
