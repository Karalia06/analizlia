"""Bütün kayıtlardan birleşik tahmin veri seti + analiz (tam performans raporu için).

Kaynaklar: sabah seçimleri (tüm pazarlar + gösterilen seçenekler), komut tahminleri (basketbol,
hokey, tenis), /hepsi analizleri (kaynak bazında), canlı tahminler, kuponlar.
Çıktı: kayitlar dışına JSON (rapor_veri.json) — sonra rapor tablolarına dönüşür.
"""
import glob
import json
import os
import sys
from collections import defaultdict

os.environ.setdefault("ODDS_API_KEY", "-")
import sonuc
import hepsikarne

K = "kayitlar"
onbellek = hepsikarne._yukle(hepsikarne.ONBELLEK, {})


def yukle(f):
    try:
        return json.load(open(f, encoding="utf-8"))
    except Exception:
        return {}


# ---- canlı durumlardan maç skorları ve ilk yarı (mac_skor)
MAC_SKOR = {}
CANLI = []
for f in sorted(glob.glob(f"{K}/canli_20*.json")):
    d = yukle(f)
    MAC_SKOR.update(d.get("mac_skor", {}))
    for t in d.get("tahminler", []):
        CANLI.append({**t, "gun": os.path.basename(f)[6:16]})


def skor_bul(m):
    """(ev, dep, iy or None) — 90 dk (futbol) / son skor (diğerleri)."""
    if m.get("id") in MAC_SKOR:
        s = MAC_SKOR[m["id"]]
        return s[0], s[1], (tuple(s[2:4]) if len(s) >= 4 else None)
    if m.get("sonuc_durum") == "bitti" and m.get("skor"):
        return m["skor"][0], m["skor"][1], None
    if m.get("sonuc_durum") == "iptal":
        return None
    r = hepsikarne.mac_sonucu(m, onbellek)
    if r[0] == "bitti":
        return r[1], r[2], None
    return None


def kategori_pazar(metin, spor="futbol"):
    m = metin.replace("★ ", "")
    if spor == "basketbol":
        if m.startswith("Handikap"):
            return "Basketbol · handikap"
        if m.startswith("Toplam"):
            return "Basketbol · toplam sayı"
        return "Basketbol · kazanır"
    if spor == "hokey":
        return "Hokey · kazanır"
    if spor == "tenis":
        return "Tenis · kazanır"
    if m.startswith("İY"):
        return "İlk yarı (İY, İY/MS)"
    if m.startswith("Çifte"):
        return "Çifte şans"
    if m.startswith("KG"):
        return "KG (karşılıklı gol)"
    if "Üst" in m or "Alt" in m:
        return "Alt/Üst (gol)"
    if m.startswith("MS") or m.endswith("kazanır"):
        return "Maç sonucu"
    return "Diğer"


satirlar = []      # birleşik veri: dict(kaynak, tur, kategori, p, tuttu, spor, lig, gun, gosterildi)

# ---- 1) sabah kayıtları
for f in sorted(glob.glob(f"{K}/20??-??-??.json")):
    d = yukle(f)
    gun = os.path.basename(f)[:10]
    sec = set(d.get("secilen", []))
    for m in d.get("tum", []):
        sk = skor_bul(m)
        if not sk:
            continue
        ev, dep, iy = sk
        spor = m.get("spor", "futbol")
        # (a) bütün pazarlar (kalibrasyon havuzu)
        for ad, p in (m.get("pazarlar") or {}).items():
            r = sonuc.secenek_tuttu(ad, ev, dep, m["ev"], m["dep"], iy)
            if r is None:
                continue
            satirlar.append(dict(kaynak="sabah-tum-pazarlar", tur="model", kategori=kategori_pazar(ad, spor),
                                 pazar=ad, p=float(p), tuttu=bool(r), spor=spor, lig=m.get("lig"), gun=gun,
                                 gosterildi=False))
        # (b) gösterilen: ★ ve seçenekler
        if m["id"] not in sec and not m.get("secenekler"):
            continue
        secs = m.get("secenekler") or []
        if not secs:
            secs = [{"metin": m.get("secim_metin") or m["secim"], "p": m["ihtimal"]}]
        for i, x in enumerate(secs):
            ad = x["metin"]
            r = sonuc.tuttu_mu(m["secim"], ev, dep) if i == 0 and m["id"] in sec else \
                sonuc.secenek_tuttu(ad, ev, dep, m["ev"], m["dep"], iy)
            if r is None:
                continue
            if i == 0 and m["id"] in sec:
                tur = "★ ana seçim"
            elif x.get("sistem"):
                tur = "Sistem (≈1,90-2,30)"
            elif x.get("surpriz"):
                tur = "Sürpriz (≈3,10+)"
            elif x.get("yuksek"):
                tur = "1,50+"
            else:
                tur = "Alternatif"
            satirlar.append(dict(kaynak="sabah", tur=tur, kategori=kategori_pazar(ad, spor), pazar=ad,
                                 p=float(x["p"]), tuttu=bool(r), spor=spor, lig=m.get("lig"), gun=gun,
                                 gosterildi=m["id"] in sec or bool(x.get("sistem"))))

# ---- 2) komut kayıtları (basketbol, hokey, tenis)
for f in sorted(glob.glob(f"{K}/komut_*.json")):
    d = yukle(f)
    gun = os.path.basename(f)[6:16]
    for m in d.get("tum", []):
        if not (m.get("guven") or m.get("secenekler")):
            continue
        sk = skor_bul(m)
        if not sk:
            continue
        ev, dep, _ = sk
        spor = m.get("spor", "basketbol")
        secs = m.get("secenekler") or [{"metin": m.get("secim_metin") or m["secim"], "p": m["ihtimal"]}]
        for i, x in enumerate(secs):
            r = sonuc.secenek_tuttu(x["metin"], ev, dep, m["ev"], m["dep"])
            if r is None:
                continue
            tur = ("★ ana seçim" if i == 0 else "Sistem (≈1,90-2,30)" if x.get("sistem") else
                   "Sürpriz (≈3,10+)" if x.get("surpriz") else "Alternatif")
            satirlar.append(dict(kaynak="komut", tur=tur, kategori=kategori_pazar(x["metin"], spor),
                                 pazar=x["metin"], p=float(x["p"]), tuttu=bool(r), spor=spor,
                                 lig=m.get("lig"), gun=gun, gosterildi=True))

# ---- 3) canlı tahminler → aynı kategoriler
KURAL_KAT = {"gol": "Alt/Üst (gol)", "alt": "Alt/Üst (gol)", "iy_ust": "İlk yarı (İY, İY/MS)",
             "iy_alt": "İlk yarı (İY, İY/MS)", "kg": "KG (karşılıklı gol)", "kazanir": "Maç sonucu",
             "ms_x": "Maç sonucu", "cs": "Çifte şans", "korner_ust": "Korner", "korner_alt": "Korner",
             "kart_ust": "Kart", "kart_alt": "Kart", "toplam_ust": "Basketbol · toplam sayı",
             "toplam_alt": "Basketbol · toplam sayı", "handikap": "Basketbol · handikap"}
for t in CANLI:
    if t.get("sonuc") is None:
        continue
    kural = (t.get("kural") or ["?"])[0]
    kat = KURAL_KAT.get(kural, "Diğer")
    if kural == "kazanir" and (t.get("mac") or {}).get("spor") == "basketbol":
        kat = "Basketbol · kazanır"
    kaynak_t = {None: "otomatik", "secenek": "seçenek", "komut": "komut"}.get(t.get("kaynak"), "otomatik")
    satirlar.append(dict(kaynak="canli", tur=f"Canlı · {kaynak_t}", kategori=kat, pazar=kural,
                         p=float(t["ihtimal"]), tuttu=bool(t["sonuc"]),
                         spor=(t.get("mac") or {}).get("spor", "futbol"), lig=(t.get("mac") or {}).get("lig"),
                         gun=t["gun"], gosterildi=True, dakika=t.get("dakika")))

# ---- 4) /hepsi: ortak tahmin + kaynak bazında (ev kazanır / 2,5 üst / KG)
kaynak_satir = []
for f in sorted(glob.glob(f"{K}/hepsi_*.json")):
    gun = os.path.basename(f)[6:16]
    son = {}
    for k in yukle(f).get("kayitlar", []):
        son[k["mac_id"]] = k              # maç başına son analiz
    for k in son.values():
        m = {"id": k["mac_id"], "ev": k["ev"], "dep": k["dep"], "baslama": k["baslama"],
             "lig_kodu": k.get("lig_kodu") or hepsikarne.lig_kodu(k["mac_id"])[0], "spor": k.get("spor", "futbol")}
        if not m["lig_kodu"]:
            continue
        sk = skor_bul(m)
        if not sk:
            continue
        ev, dep, _ = sk
        if k.get("ortak"):
            r = sonuc.secenek_tuttu(k["ortak"]["metin"], ev, dep, k["ev"], k["dep"])
            if r is not None:
                satirlar.append(dict(kaynak="hepsi", tur="/hepsi ortak tahmin",
                                     kategori=kategori_pazar(k["ortak"]["metin"], m["spor"]),
                                     pazar=k["ortak"]["metin"], p=float(k["ortak"]["p"]), tuttu=bool(r),
                                     spor=m["spor"], lig=None, gun=gun, gosterildi=True))
        for ad, v in list(k.get("kaynaklar", {}).items()) + [("genel (birleşik)", k.get("genel") or {})]:
            if not v:
                continue
            if v.get("p"):
                p1 = v["p"][0]
                kaynak_satir.append((ad, "Ev sahibi kazanır", p1, ev > dep, m["spor"]))
            elif v.get("ev") is not None:
                kaynak_satir.append((ad, "Ev sahibi kazanır", v["ev"], ev > dep, m["spor"]))
            if v.get("ust") is not None and m["spor"] == "futbol":
                kaynak_satir.append((ad, "2,5 Üst", v["ust"], ev + dep > 2.5, m["spor"]))
            if v.get("kg") is not None:
                kaynak_satir.append((ad, "KG Var", v["kg"], ev > 0 and dep > 0, m["spor"]))

# ---- 5) kuponlar
kuponlar = []
gun_tahmin = {}
for f in sorted(glob.glob(f"{K}/20??-??-??.json")):
    d = yukle(f)
    gun = os.path.basename(f)[:10]
    tum = {m["id"]: m for m in d.get("tum", [])}
    for kp in d.get("kuponlar", []):
        sonuclar = []
        for i in kp["idler"]:
            m = tum.get(i)
            sk = skor_bul(m) if m else None
            sonuclar.append(None if not sk else sonuc.tuttu_mu(m["secim"], sk[0], sk[1]))
        kuponlar.append(dict(tip=f"Günlük {kp['boyut']}'li", p=kp["ihtimal"], sonuclar=sonuclar, gun=gun))
    for kp in d.get("sistem_kuponlari", []):
        sonuclar = {}
        for b in kp["bacaklar"]:
            m = tum.get(b["id"])
            sk = skor_bul(m) if m else None
            if sk:
                sonuclar[b["id"]] = sonuc.secenek_tuttu(b["metin"], sk[0], sk[1], b["ev"], b["dep"], sk[2])
        dd, tutan, kat = __import__("kupon").sistem_durum(kp, {a: b for a, b in sonuclar.items() if b is not None})
        kuponlar.append(dict(tip=kp["ad"], p=kp["p_kazanc"], durum=dd, kat=kat, gun=gun, kolon=kp["kolon"]))
for k_ in hepsikarne.kuponlari_topla(60):
    sonuclar = []
    for a in k_["ayaklar"]:
        sk = skor_bul({**a, "id": a.get("mac_id") or a.get("id")})
        sonuclar.append(None if not sk else sonuc.secenek_tuttu(a["metin"], sk[0], sk[1], a["ev"], a["dep"]))
    kuponlar.append(dict(tip=f"/{k_['kaynak']} {k_['boyut']}'li", p=k_["ihtimal"], sonuclar=sonuclar, gun=""))
canli_tah = {t["anahtar"]: t for t in CANLI}
for f in sorted(glob.glob(f"{K}/canli_20*.json")):
    for kp in yukle(f).get("canli_kuponlar", []):
        r = [canli_tah.get(a, {}).get("sonuc") for a in kp["bacaklar"]]
        kuponlar.append(dict(tip=f"Canlı {kp['boyut']}'li", p=kp["ihtimal"], sonuclar=r, gun=f[-15:-5]))

json.dump({"satirlar": satirlar, "kaynak": kaynak_satir, "kuponlar": kuponlar},
          open("/home/claude/rapor_veri.json", "w"), ensure_ascii=False)
json.dump(onbellek, open("/home/claude/karne_onbellek_yeni.json", "w"), ensure_ascii=False)
print(len(satirlar), len(kaynak_satir), len(kuponlar))
