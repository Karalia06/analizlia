"""Canlı takip: gün boyu açık kalır.

- 3 dakikada bir seçilen maçların skoruna bakar (ESPN, ücretsiz)
- Maç sırasında uygun anda canlı tahmin atar, tutunca/yatınca hemen haber verir
- Sabah seçimlerinin sonucunu maç biter bitmez bildirir
- Telegram komutlarına saniyeler içinde cevap verir (/bugun, /canli, /yardim)
"""
import json
import math
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

import kart
import kupon
import canli_model
import baglam
import sonuc
import sohbet
import telegram

TR = ZoneInfo("Europe/Istanbul")
KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")
ARALIK = 180          # canlı kontrol aralığı (sn)
SURE = float(os.environ.get("CALISMA_SURESI_SAAT", "5.8")) * 3600
ESIK_ALT, ESIK_UST = 0.78, 0.95   # canlı tahmin ihtimal aralığı
PENCERELER = [(25, 40), (55, 78)]  # her devrede en fazla bir canlı tahmin


def simdi():
    return datetime.now(timezone.utc)


def zaman(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


# ---------------------------------------------------------------- durum
def durum_yolu(gun):
    return os.path.join(KAYIT, f"canli_{gun}.json")


def durum_yukle(gun):
    try:
        with open(durum_yolu(gun), encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return {"tahminler": [], "bildirilen_sonuclar": []}


def durum_kaydet(gun, d):
    os.makedirs(KAYIT, exist_ok=True)
    with open(durum_yolu(gun), "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)


def git_kaydet(mesaj):
    """Durumu depoya kaydet ki sonraki çalışma kaldığı yerden devam etsin."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    try:
        subprocess.run(["git", "add", "kayitlar/"], check=True)
        if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode == 0:
            return
        subprocess.run(["git", "commit", "-qm", mesaj], check=True)
        for _ in range(3):
            if subprocess.run(["git", "pull", "-q", "--rebase", "-X", "theirs"]).returncode != 0:
                subprocess.run(["git", "rebase", "--abort"], check=False)
            if subprocess.run(["git", "push", "-q"]).returncode == 0:
                return
            time.sleep(5)
    except Exception as e:
        print("git kaydı başarısız:", e, file=sys.stderr)


# ---------------------------------------------------------------- maçlar
def takip_edilecek_maclar():
    """Bugünün ve dünün kayıtlarındaki maçlar: sabah futbol + komutla istenen sporlar."""
    bugun = datetime.now(TR).date()
    maclar = {}
    for g in (bugun - timedelta(days=1), bugun):
        for ad in (f"{g.isoformat()}.json", f"komut_{g.isoformat()}.json"):
            yol = os.path.join(KAYIT, ad)
            if not os.path.exists(yol):
                continue
            try:
                with open(yol, encoding="utf-8") as fh:
                    k = json.load(fh)
            except ValueError:
                continue
            sec = set(k["secilen"])
            for m in k["tum"]:
                m["sabah_secimi"] = m["id"] in sec
                if not m.get("lig_kodu"):
                    m["lig_kodu"] = _lig_kodu(m["lig"])
                maclar[m["id"]] = m
    return list(maclar.values())


_ters = None


def _lig_kodu(ad):
    global _ters
    if _ters is None:
        os.environ.setdefault("ODDS_API_KEY", "-")
        from veri import LIGLER
        _ters = {v: k for k, v in LIGLER.items()}
    return _ters.get(ad)


def espn_olayi(m):
    """Maçın ESPN'deki canlı kaydını bul (isim + saat eşleştirme)."""
    kod = sonuc.espn_kodu(m.get("lig_kodu"))
    if not kod:
        return None
    bas = zaman(m["baslama"])
    en_iyi, puan = None, 0
    for o in sonuc.espn_maclari(kod, bas):
        if abs((zaman(o["date"]) - bas).total_seconds()) > 3 * 3600:
            continue
        c = o["competitions"][0]["competitors"]
        ev = next(x for x in c if x["homeAway"] == "home")["team"]["displayName"]
        dep = next(x for x in c if x["homeAway"] == "away")["team"]["displayName"]
        b1, b2 = sonuc.benzerlik(m["ev"], ev), sonuc.benzerlik(m["dep"], dep)
        if min(b1, b2) < 0.55:  # iki takımın adı da tutmalı
            continue
        p = b1 + b2
        if p > puan:
            en_iyi, puan = o, p
    return en_iyi if puan >= 1.3 else None


def canli_durum(o):
    st = o["status"]
    ad = st["type"]["name"]
    c = o["competitions"][0]["competitors"]
    ev = int(next(x for x in c if x["homeAway"] == "home").get("score") or 0)
    dep = int(next(x for x in c if x["homeAway"] == "away").get("score") or 0)
    dk = int((st.get("clock") or 0) // 60)
    return ad, dk, ev, dep


BITTI = {"STATUS_FULL_TIME", "STATUS_FINAL", "STATUS_FINAL_AET", "STATUS_FINAL_PEN",
         "STATUS_END_OF_REGULATION", "STATUS_END_OF_EXTRATIME", "STATUS_OVERTIME",
         "STATUS_FIRST_HALF_EXTRA_TIME", "STATUS_SECOND_HALF_EXTRA_TIME", "STATUS_SHOOTOUT"}
OYNANIYOR = {"STATUS_FIRST_HALF", "STATUS_SECOND_HALF", "STATUS_IN_PROGRESS", "STATUS_HALFTIME"}


# ---------------------------------------------------------------- canlı model
def kalan_oran(dk):
    """Kalan sürede atılacak gol payı (zamanla artan gol yoğunluğuyla)."""
    return canli_model.kalan_pay(dk)


def poisson_en_az(lmb, k):
    """Poisson(lmb) >= k ihtimali."""
    return 1 - sum(math.exp(-lmb) * lmb ** i / math.factorial(i) for i in range(k))


def lider_kazanir(lh, la, fark):
    """Öndeki takımın maçı kazanma ihtimali (kalan goller Poisson)."""
    p = 0.0
    for i in range(12):
        pi = math.exp(-lh) * lh ** i / math.factorial(i)
        for j in range(12):
            if fark + i - j > 0:
                p += pi * math.exp(-la) * la ** j / math.factorial(j)
    return p


def adaylar(m, dk, ev, dep, alt=None, ust=None):
    """Sabah gol beklentisinden (lh, la) kalan süreye göre aday canlı tahminler."""
    r = kalan_oran(dk)
    return adaylar_mu(m["lh"] * r, m["la"] * r, ev, dep, m["ev"], m["dep"], alt, ust)


def adaylar_mu(lh, la, ev, dep, ev_ad, dep_ad, alt=None, ust=None):
    """Kalan sürede beklenen goller (lh, la) belliyken aday canlı tahminler."""
    top = ev + dep
    c = []
    c.append(("Kalan sürede gol olur", poisson_en_az(lh + la, 1), ("gol", top + 1)))
    c.append((f"{top + 1},5 Alt (en fazla 1 gol daha)", 1 - poisson_en_az(lh + la, 2),
              ("alt", top + 1)))
    if ev != dep:
        lider = ev_ad if ev > dep else dep_ad
        p = lider_kazanir(lh, la, ev - dep) if ev > dep else lider_kazanir(la, lh, dep - ev)
        c.append((f"{lider} kazanır", p, ("kazanir", "ev" if ev > dep else "dep")))
    alt = ESIK_ALT if alt is None else alt
    ust = ESIK_UST if ust is None else ust
    return [x for x in c if alt <= x[1] <= ust]


def tahmin_sonucu(t, ad, ev, dep):
    """None: devam ediyor, True: tuttu, False: yattı."""
    tur, deger = t["kural"]
    bitti = ad in BITTI
    if tur == "gol":
        if ev + dep >= deger:
            return True
        return False if bitti else None
    if tur == "alt":
        if ev + dep > deger:
            return False
        return True if bitti else None
    if tur == "kazanir":
        if not bitti:
            return None
        return ev > dep if deger == "ev" else dep > ev
    return None


# ---------------------------------------------------------------- mesajlar
def baslik(m, dk, ev, dep):
    return f"{m['ev']} <b>{ev}-{dep}</b> {m['dep']}"


STAT_GEREKEN = ("iy_ust", "iy_alt", "korner_ust", "korner_alt", "kart_ust", "kart_alt")


def istatistik(o, lig_kodu):
    """ESPN maç özetinden: toplam korner, toplam kart (sarı+kırmızı), ilk yarı skoru."""
    kod = sonuc.espn_kodu(lig_kodu)
    if not kod:
        return {}
    for x in (1, 2):
        try:
            r = requests.get(sonuc.ESPN.replace("scoreboard", "summary").format(kod),
                             params={"event": o["id"], "x": x}, timeout=30).json()
            break
        except Exception:
            r = None
    if not r:
        return {}
    ist = {}
    takimlar = r.get("boxscore", {}).get("teams", [])
    if len(takimlar) == 2:
        def topla(*adlar):
            t = 0
            for tk in takimlar:
                d = {s["name"]: s.get("displayValue") for s in tk.get("statistics", [])}
                for a in adlar:
                    if d.get(a) in (None, ""):
                        return None
                    t += int(float(d[a]))
            return t
        ist["korner"] = topla("wonCorners")
        ist["kart"] = topla("yellowCards", "redCards")

        def takim(ad_):
            v = {}
            for sira, tk in enumerate(takimlar):
                taraf = tk.get("homeAway") or ("home" if sira == 0 else "away")
                d = {s["name"]: s.get("displayValue") for s in tk.get("statistics", [])}
                try:
                    v[taraf] = int(float(d.get(ad_)))
                except (TypeError, ValueError):
                    return None
            return (v.get("home", 0), v.get("away", 0)) if len(v) == 2 else None
        ist["kirmizi"] = takim("redCards")
        ist["isabetli"] = takim("shotsOnTarget")
        ist["korner_t"] = takim("wonCorners")
        sari = takim("yellowCards")
        if sari and ist["kirmizi"]:
            # iddaa kart sayımı: sarı 1, kırmızı 2 (Oyun Planı)
            ist["kart_t"] = (sari[0] + 2 * ist["kirmizi"][0], sari[1] + 2 * ist["kirmizi"][1])
            ist["kart"] = sum(ist["kart_t"])
        faul = takim("foulsCommitted")
        ist["faul"] = sum(faul) if faul else None
    try:  # olaylar: gol, kırmızı kart, penaltı, oyuncu değişikliği (dakika ve taraf)
        c = r["header"]["competitions"][0]["competitors"]
        ev_ad = next(x for x in c if x["homeAway"] == "home")["team"]["displayName"]
        olaylar = []
        for k in r.get("keyEvents", []):
            tip = (k.get("type") or {}).get("text", "").lower()
            tur = ("kirmizi" if "red" in tip else "penalti" if "penalty" in tip and "miss" not in tip
                   else "gol" if "goal" in tip else "degisiklik" if "substitution" in tip else None)
            if not tur:
                continue
            taraf = "ev" if (k.get("team") or {}).get("displayName") == ev_ad else "dep"
            olaylar.append((tur, int((k.get("clock") or {}).get("value") or 0), taraf))
        ist["olaylar"] = olaylar
    except Exception:
        pass
    try:
        c = r["header"]["competitions"][0]["competitors"]
        ev = next(x for x in c if x["homeAway"] == "home")["linescores"]
        dep = next(x for x in c if x["homeAway"] == "away")["linescores"]
        if len(ev) >= 2 and len(dep) >= 2:
            ist["iy"] = (int(ev[0]["displayValue"]), int(dep[0]["displayValue"]))
    except Exception:
        pass
    return ist


ILK_YARI_BITTI = {"STATUS_HALFTIME", "STATUS_SECOND_HALF"}
# En az ~1,50 oran: iddaa payı (~%10) düşülünce ihtimal en fazla %60 olmalı
IDDAA_PAYI = 0.90          # tahmini iddaa oranı = 0,90 / ihtimal
EN_DUSUK_ORAN = 1.50
YUKSEK_ALT, YUKSEK_UST = 0.40, IDDAA_PAYI / EN_DUSUK_ORAN   # 1,50+ oranlı seçenekler
YUKSEK_HEDEF = 0.57
OTO_ALT, OTO_UST = 0.65, 0.90          # otomatik canlı tahmin (güvenli, takip edilen)
GUNLUK_OTO_LIMIT = 25
OTO_DUZELTME = 0.94                    # rapor 12.12: otomatik canlı %79 dedi, %74 tuttu
OTO_YASAK = (30, 45)                   # rapor 12.12: 30-45. dakika en zayıf dilim (Brier 0,29)
SISTEM_ALT, SISTEM_UST, SISTEM_HEDEF = IDDAA_PAYI / 2.30, IDDAA_PAYI / 1.90, 0.43   # ≈1,90-2,30
SURPRIZ_ALT, SURPRIZ_UST, SURPRIZ_HEDEF = 0.12, IDDAA_PAYI / 3.10, 0.22          # ≈3,10+


def bant_sec(adaylar_, alt, ust, hedef, haric=()):
    """Belirli oran bandında hedefe en yakın seçenek (önce kullanılmamış türlerden)."""
    x = [a for a in adaylar_ if alt <= a[2] <= ust and a[0] not in haric] or \
        [a for a in adaylar_ if alt <= a[2] <= ust]
    return min(x, key=lambda a: abs(a[2] - hedef)) if x else None                  # günde en fazla otomatik canlı tahmin (Rehber 2 A10)


def tahmini_oran(p):
    return IDDAA_PAYI / p


def oran_yazi(o):
    return f"{o:.2f}".replace(".", ",")


def kontrol(durum, dun_durum=None):
    """durum: bugünün kaydı (yeni tahminler buraya), dun_durum: gece yarısını geçen maçlar için."""
    degisti = False
    simd = simdi()
    dun_durum = dun_durum or {"tahminler": [], "bildirilen_sonuclar": []}
    tum_tahminler = durum["tahminler"] + dun_durum["tahminler"]
    bildirilen = set(durum["bildirilen_sonuclar"]) | set(dun_durum["bildirilen_sonuclar"])
    maclar = takip_edilecek_maclar()
    bilinen = {m["id"] for m in maclar}
    for t in tum_tahminler:  # /canlitahmin ile eklenen, sabah analiz edilmemiş maçlar
        if t.get("sonuc") is None and t.get("mac") and t["mac"]["id"] not in bilinen:
            maclar.append(dict(t["mac"]))
            bilinen.add(t["mac"]["id"])
    for m in maclar:
        bas = zaman(m["baslama"])
        if not (bas - timedelta(minutes=5) <= simd <= bas + timedelta(hours=4)):
            continue
        o = espn_olayi(m)
        if not o:
            continue
        ad, dk, ev, dep = canli_durum(o)

        # canlı futbol maçlarında her turda istatistik al (son 15 dk geçmişi için)
        ist_canli = None
        if m.get("spor", "futbol") == "futbol" and ad in OYNANIYOR:
            ist_canli = istatistik(o, m.get("lig_kodu"))
            baglam.kaydet(m["id"], dk, ist_canli)
        # açık canlı tahminleri sonuçlandır
        acik = [t for t in tum_tahminler if t["mac_id"] == m["id"] and t.get("sonuc") is None]
        ist = ist_canli
        if ist is None and any(t["kural"][0] in STAT_GEREKEN for t in acik):
            ist = istatistik(o, m.get("lig_kodu"))
            if ad == "STATUS_HALFTIME" and ist is not None:
                ist.setdefault("iy", (ev, dep))
        for t in acik:
            bitti = (bool(o["status"]["type"].get("completed"))
                     if m.get("spor", "futbol") != "futbol" else ad in BITTI)
            s = canli_model.sonuc_kontrol(t["kural"], bitti,
                                          ad in ILK_YARI_BITTI or bitti, ev, dep, ist)
            if s is not None:
                t["sonuc"] = s
                t["bitis_skor"] = f"{ev}-{dep}"
                degisti = True
        # maç başına tek mesaj: bu maçın bütün canlı tahminleri sonuçlanınca
        mac_t = [t for t in tum_tahminler if t["mac_id"] == m["id"]]
        bekleyen = [t for t in mac_t if t.get("sonuc") is None]
        yeni_sonuc = [t for t in mac_t if t.get("sonuc") is not None and not t.get("bildirildi")]
        if yeni_sonuc and not bekleyen:
            gorulen, satir = set(), []
            for t in sorted(yeni_sonuc, key=lambda x: x.get("dakika", 0)):
                t["bildirildi"] = True
                if t["metin"] in gorulen:
                    continue
                gorulen.add(t["metin"])
                satir.append(f"{'✅' if t['sonuc'] else '❌'} {t['metin']}"
                             f" <i>({t.get('dakika', 0)}′ · %{t['ihtimal'] * 100:.0f})</i>")
            tut = sum(1 for x in satir if x.startswith("✅"))
            telegram.mesaj(f"⚡ <b>CANLI SONUÇLAR</b> · {tut}/{len(satir)} tuttu\n"
                           f"{m['ev']} <b>{ev}-{dep}</b> {m['dep']}\n" + "\n".join(satir))
            degisti = True

        # sistem kuponlarındaki (seçim dışı) maçların skorunu da kaydet
        skorlar_ = {**dun_durum.get("mac_skor", {}), **durum.get("mac_skor", {})}
        if (ad in BITTI and not m.get("sabah_secimi") and m.get("secenekler")
                and m["id"] not in skorlar_ and m.get("spor", "futbol") == "futbol"):
            s90_ = sonuc._skor_90(o, sonuc.espn_kodu(m["lig_kodu"]))
            if s90_:
                iy_ = (ist or istatistik(o, m.get("lig_kodu")) or {}).get("iy")
                durum.setdefault("mac_skor", {})[m["id"]] = list(s90_) + (list(iy_) if iy_ else [])
                degisti = True
        # sabah seçiminin sonucu (maç bitince)
        if ad in BITTI and m.get("sabah_secimi") and m["id"] not in bildirilen:
            futbol = m.get("spor", "futbol") == "futbol"
            if futbol:
                s90 = sonuc._skor_90(o, sonuc.espn_kodu(m["lig_kodu"]))
            else:  # basketbol / hokey: uzatmalar dahil
                s90 = (ev, dep) if o["status"]["type"].get("completed") else None
            if s90:
                tut = sonuc.tuttu_mu(m["secim"], *s90)
                secs = m.get("secenekler") or [{"metin": m.get("secim_metin") or m["secim"],
                                                 "p": m["ihtimal"]}]
                iy = None
                if futbol:
                    iy = (ist or istatistik(o, m.get("lig_kodu")) or {}).get("iy")
                durum.setdefault("mac_skor", {})[m["id"]] = list(s90) + (list(iy) if iy else [])
                satir = []
                for i, x in enumerate(secs):
                    r = tut if i == 0 else sonuc.secenek_tuttu(x["metin"], *s90, m["ev"], m["dep"], iy)
                    if r is None:
                        continue
                    etk = (" · 1,50+" if x.get("yuksek") and i else " · SİSTEM" if x.get("sistem")
                           else " · SÜRPRİZ" if x.get("surpriz") else "")
                    satir.append(f"{'✅' if r else '❌'} {'★ ' if i == 0 else ''}{x['metin']}"
                                 f" <i>(%{x['p'] * 100:.0f}{etk})</i>")
                telegram.mesaj(f"📋 <b>MAÇ SONUCU</b> · günün seçimleri\n{m['ev']} <b>{s90[0]}-{s90[1]}</b> "
                               f"{m['dep']}\n" + "\n".join(satir))
                durum["bildirilen_sonuclar"].append(m["id"])
                durum.setdefault("mac_sonuc", {})[m["id"]] = tut
                degisti = True

        # yeni canlı tahmin (şimdilik sadece futbol, sabah analiz edilen maçlar)
        if m.get("spor", "futbol") != "futbol" or "lh" not in m:
            continue
        if ad not in ("STATUS_FIRST_HALF", "STATUS_SECOND_HALF"):
            continue
        for i, (a, b) in enumerate(PENCERELER):
            if not (a <= dk <= b) or OTO_YASAK[0] <= dk <= OTO_YASAK[1]:
                continue
            anahtar = f"{m['id']}#{i}"
            if any(t["anahtar"] == anahtar for t in tum_tahminler):
                continue
            gunluk = sum(1 for t in durum["tahminler"] if not t.get("kaynak"))
            if gunluk >= GUNLUK_OTO_LIMIT:
                continue  # Rehber 2 A10: günlük canlı sinyal limiti
            r = kalan_oran(dk)
            ist = ist_canli or istatistik(o, m.get("lig_kodu"))
            bg = baglam.degerlendir(m["id"], m["ev"], m["dep"], dk, ev, dep, ist)
            if bg.engel:
                continue
            lh_k, la_k = canli_model.ayarla(m["lh"] * r, m["la"] * r, m["lh"], m["la"], dk, bg.ist)
            sx, sx_metin = 1.0, ""
            if DINLEYICI is not None:  # Chatango sohbeti: en fazla ±%5 ek sinyal
                try:
                    sx, sx_metin = DINLEYICI.sinyal(m["ev"], m["dep"])
                except Exception as e:
                    print("sohbet sinyal hatası:", e, file=sys.stderr)
            if sx_metin:
                bg.gerekce.append(sx_metin)
            tum_c = canli_model.adaylar(lh_k * bg.lh * sx, la_k * bg.la * sx, ev, dep, m["ev"], m["dep"], dk,
                                        ad == "STATUS_FIRST_HALF", m.get("lig_kodu"), ist,
                                        SURPRIZ_ALT, OTO_UST, kart_c=bg.kart, korner_c=bg.korner)
            tum_c = baglam.uygula(tum_c, bg)
            c = [x for x in tum_c if x[2] >= OTO_ALT]
            yuksek = yuksek_sec(tum_c)
            if not c:
                continue
            # bu maçta daha önce verilen türü tekrar verme
            onceki = {t.get("kategori") for t in tum_tahminler if t["mac_id"] == m["id"]}
            c = [x for x in c if x[0] not in onceki] or c
            sec = canli_model.secenekler(c, 2)
            kategori, metin, p, kural = sec[0]
            durum["tahminler"].append({
                "anahtar": anahtar, "mac_id": m["id"], "ev": m["ev"], "dep": m["dep"],
                "dakika": dk, "skor": f"{ev}-{dep}", "metin": metin, "ihtimal": round(p * OTO_DUZELTME, 3),
                "kural": list(kural), "sonuc": None, "zaman": simd.isoformat(),
                "kategori": kategori, "sohbet_carpan": round(sx, 3)})
            mac_bilgi = {k_: m[k_] for k_ in ("id", "ev", "dep", "lig", "lig_kodu", "baslama") if k_ in m}
            sistem_ = bant_sec(tum_c, SISTEM_ALT, SISTEM_UST, SISTEM_HEDEF)
            surpriz_ = bant_sec(tum_c, SURPRIZ_ALT, SURPRIZ_UST, SURPRIZ_HEDEF)
            for x, tur_ in [(y, None) for y in sec[1:]] + [(y, t_) for y, t_ in (
                    (yuksek, "yuksek"), (sistem_, "sistem"), (surpriz_, "surpriz")) if y]:
                takibe_al(durum, mac_bilgi, dk, ev, dep, x[0], x[1], x[2], x[3], simd, "a", tur=tur_)
            diger = "".join(f"\n▫️ {x[1]} · %{x[2] * 100:.0f} · ≈ {oran_yazi(tahmini_oran(x[2]))}"
                            for x in sec[1:])
            if yuksek:
                diger += (f"\n🔥 {yuksek[1]} · %{yuksek[2] * 100:.0f} · "
                          f"≈ {oran_yazi(tahmini_oran(yuksek[2]))} (1,50+)")
            if sistem_:
                diger += (f"\n🔷 {sistem_[1]} · %{sistem_[2] * 100:.0f} · "
                          f"≈ {oran_yazi(tahmini_oran(sistem_[2]))} (SİSTEM)")
            if surpriz_:
                diger += (f"\n💥 {surpriz_[1]} · %{surpriz_[2] * 100:.0f} · "
                          f"≈ {oran_yazi(tahmini_oran(surpriz_[2]))} (SÜRPRİZ)")
            telegram.mesaj(f"⚡ <b>CANLI</b> · {dk}′ · {m['lig']}\n{baslik(m, dk, ev, dep)}\n"
                           f"★ <b>{metin}</b> · %{p * 100:.0f} · ≈ {oran_yazi(tahmini_oran(p))}"
                           f"{diger}\n📝 <i>{bg.metin()}</i>"
                           f"\n<i>Hepsi takipte; maç bitince sonuçları tek mesajda gelir. 18+ · YEDAM 115</i>",
                           butonlar=[("📊 Canlı durum: skor, korner, kart", f"d:{m['id']}")])
            degisti = True
    if kupon_kontrol(durum, dun_durum):
        degisti = True
    if sistem_kontrol(durum, dun_durum):
        degisti = True
    # canlı kuponlar için ayrı bildirim yok: sonuçlar maç başına geliyor
    return degisti


def canli_kupon_kontrol(d, tum_tahminler):
    """/canlitahmin kuponları: bütün bacaklar tutunca ya da bir bacak yatınca haber ver."""
    degisti = False
    tahmin = {t["anahtar"]: t for t in tum_tahminler}
    for kp in d.get("canli_kuponlar", []):
        if kp.get("bildirildi"):
            continue
        sonuclar = [tahmin.get(a, {}).get("sonuc") for a in kp["bacaklar"]]
        if False in sonuclar:
            dd = "yatti"
        elif all(x is True for x in sonuclar):
            dd = "tuttu"
        else:
            continue
        satir = []
        for a in kp["bacaklar"]:
            t = tahmin.get(a, {})
            isaret = "✅" if t.get("sonuc") else "❌" if t.get("sonuc") is False else "⏳"
            satir.append(f"{isaret} {t.get('ev')} – {t.get('dep')}: {t.get('metin')}")
        bas = "✅ <b>CANLI KUPON TUTTU</b>" if dd == "tuttu" else "❌ <b>CANLI KUPON YATTI</b>"
        telegram.mesaj(f"{bas} · {kupon.ad(kp['boyut'])} (%{kp['ihtimal'] * 100:.0f})\n"
                       + "\n".join(satir))
        kp["bildirildi"] = dd
        degisti = True
    return degisti


def sistem_kontrol(durum, dun_durum):
    """Sabah sistem kuponları: bütün maçlar bitince (ya da kazanma imkânı kalmayınca) haber ver."""
    skor = {**dun_durum.get("mac_skor", {}), **durum.get("mac_skor", {})}
    bildirilen = set(durum.get("bildirilen_sistem", [])) | set(dun_durum.get("bildirilen_sistem", []))
    degisti = False
    bugun = datetime.now(TR).date()
    for g in (bugun - timedelta(days=1), bugun):
        try:
            with open(os.path.join(KAYIT, f"{g.isoformat()}.json"), encoding="utf-8") as fh:
                k = json.load(fh)
        except (FileNotFoundError, ValueError):
            continue
        for kp in k.get("sistem_kuponlari", []):
            anahtar = f"{g.isoformat()}#{kp['ad']}"
            if anahtar in bildirilen:
                continue
            sonuclar = {}
            for b in kp["bacaklar"]:
                sk = skor.get(b["id"])
                if sk:
                    iy = tuple(sk[2:4]) if len(sk) >= 4 else None
                    r = sonuc.secenek_tuttu(b["metin"], sk[0], sk[1], b["ev"], b["dep"], iy)
                    if r is not None:
                        sonuclar[b["id"]] = r
            dd, tutan, kat = kupon.sistem_durum(kp, sonuclar)
            if dd == "bekliyor":
                continue
            satir = [f"{'✅' if sonuclar.get(b['id']) else '❌' if b['id'] in sonuclar else '⏳'} "
                     f"{b['ev']} – {b['dep']}: {b['metin']}" for b in kp["bacaklar"]]
            bas = (f"✅ <b>{kp['ad']} KAZANDI</b> · {tutan}/{kp['n']} tuttu · ≈ {kat:.2f}x".replace(".", ",")
                   if dd == "kazandi" else f"❌ <b>{kp['ad']} KAYBETTİ</b> · {tutan}/{kp['n']} tuttu")
            telegram.mesaj(bas + "\n" + "\n".join(satir))
            durum.setdefault("bildirilen_sistem", []).append(anahtar)
            degisti = True
    return degisti


def kupon_kontrol(durum, dun_durum):
    """Kupon tuttu (bütün maçlar tuttu) ya da yattı (bir maç yattı) olunca haber ver."""
    import kupon
    sonuc_map = {**dun_durum.get("mac_sonuc", {}), **durum.get("mac_sonuc", {})}
    bildirilen = set(durum.get("bildirilen_kuponlar", [])) | set(dun_durum.get("bildirilen_kuponlar", []))
    degisti = False
    bugun = datetime.now(TR).date()
    for g in (bugun - timedelta(days=1), bugun):
        yol = os.path.join(KAYIT, f"{g.isoformat()}.json")
        try:
            with open(yol, encoding="utf-8") as fh:
                k = json.load(fh)
        except (FileNotFoundError, ValueError):
            continue
        maclar = {m["id"]: m for m in k["tum"]}
        sahte = [{"id": i, "sonuc_durum": "bitti", "tuttu": t} for i, t in sonuc_map.items()]
        for kp in k.get("kuponlar", []):
            anahtar = f"{g.isoformat()}#{kp['boyut']}"
            if anahtar in bildirilen:
                continue
            dd, _ = kupon.durum(kp, sahte)
            if dd not in ("tuttu", "yatti"):
                continue
            satirlar = []
            for i in kp["idler"]:
                mc = maclar.get(i, {})
                t = sonuc_map.get(i)
                isaret = "✅" if t else "❌" if t is False else "⏳"
                satirlar.append(f"{isaret} {mc.get('ev')} – {mc.get('dep')}: {mc.get('secim')}")
            bas = "✅ <b>KUPON TUTTU</b>" if dd == "tuttu" else "❌ <b>KUPON YATTI</b>"
            telegram.mesaj(f"{bas} · {kupon.ad(kp['boyut'])} (%{kp['ihtimal'] * 100:.0f})\n" + "\n".join(satirlar))
            durum.setdefault("bildirilen_kuponlar", []).append(anahtar)
            degisti = True
    return degisti


# ---------------------------------------------------------------- komutlar
YARDIM = ("🤖 <b>Analizlia komutları</b>\n"
          "/bugun – günün futbol seçimlerini tekrar gönder\n"
          "/kupon – günün kuponları (2-3-4-5 maçlı)\n"
          "/canlibasketbol – oynanan basketbol maçlarından canlı seçenekler ve kuponlar\n"
          "/basketbol – NBA + Euroleague tahminleri (önümüzdeki 24 saat)\n"
          "/buzhokeyi – NHL tahminleri (uzatmalar dahil)\n"
          "/tenis – aktif ATP/WTA turnuvalarının tahminleri\n"
          "/canlitahmin – şu an oynanan maçlardan en güvenilir canlı tahminler\n"
          "/canli – şu an takip edilen maçlar ve açık canlı tahminler\n"
          "/tg ekle|sil|liste <kanal> · /tg [takım] – herkese açık Telegram kanallarının tahminleri vs bot\n"
          "📸 Oynadığın kuponun ekran görüntüsünü at → canlı takibe alınır (gol, kart, sonuç bildirimi)\n"
          "/kuponlarim – takipteki kuponların · /kuponsil numara|hepsi\n"
          "/karne [gün] – /hepsi, /ortalama ve kupon tahminlerinin kaçı tuttu/yattı (varsayılan 30 gün)\n"
          "/hepsikupon [2|3|4] – güncel /hepsi tahminlerinden birbiriyle maç paylaşmayan kuponlar\n"
          "/kuponolustur [bütçe] – günün tüm maçlarından kombine + sistem kuponları (bütçe yazarsan dağıtım önerisi)\n"
          "/hepsi [takım|basketbol|hokey|tenis|masa tenisi] – bot + siteler + video + Instagram + YouTube yorum + sohbet: tek ortalama tahmin\n"
          "/insta ekle|sil|liste <sayfa> · /insta [takım] – takip edilen Instagram tahmin sayfalarının tahminleri vs bot\n"
          "/videoanaliz [takım|basketbol] – maçın analiz videosunu Gemini izler; tahminler botla karşılaştırılır\n"
          "/yenidenbaslat – botu kapatıp yeniden başlat (yeni anahtarları yükler)\n"
          "/yorumlar [takım] – YouTube yorumlarındaki taraftar tahminleri ve karşılaştırma "
          "(/yorumlar basketbol: NBA/Euroleague)\n"
          "/ortalama – tahmin siteleri (Polymarket, ClubElo) ile Analizlia'nın ortalaması + kupon "
          "(/ortalama basketbol: NBA/Euroleague)\n"
          "/sohbettahmin – sohbette konuşulan canlı maçlar için tahmin + gerekçe\n"
          "/sohbet – Chatango sohbetinin özeti, en çok konuşulan maçlar, son mesajlar "
          "(/sohbet kapat · /sohbet ac: uyarılar)\n"
          "/ev 1.85 62 – iddaa oranı + bot yüzdesi → değerli mi? (kombine: /ev 1.50 70 1.60 65)\n"
          "/rapor – son 30 günün performansı (isabet, kalibrasyon, Brier)\n"
          "/limit 500 – günlük tutar limiti koy · /oynadim 100 – oynadığını kaydet\n"
          "/yardim – bu liste\n\n"
          "🔞 Sadece 18+ ve yasal iddaa. Bahis gelir kaynağı değildir; kaybetmeyi göze aldığın "
          "küçük miktarlarla oyna. Destek: YEDAM 115 (Yeşilay, 7/24, ücretsiz)")


SPOR_KOMUT = {"/basketbol": "basketbol", "/buzhokeyi": "hokey", "/hokey": "hokey",
              "/tenis": "tenis"}
SPOR_BASLIK = {"basketbol": "BASKETBOL", "hokey": "BUZ HOKEYİ", "tenis": "TENİS"}
SPOR_AD = {"basketbol": "basketbol", "hokey": "buz hokeyi", "tenis": "tenis"}
ONBELLEK_SAAT = 2  # aynı spor 2 saat içinde tekrar istenirse oran hakkı harcanmaz


def komut_yolu(gun):
    return os.path.join(KAYIT, f"komut_{gun}.json")


def spor_verisi(spor, sessiz=False):
    """Komutla istenen sporun bugünkü analizleri (2 saat önbellekli; yoksa oranları çekip analiz eder)."""
    gun = datetime.now(TR).date().isoformat()
    yol = komut_yolu(gun)
    try:
        with open(yol, encoding="utf-8") as fh:
            k = json.load(fh)
    except (FileNotFoundError, ValueError):
        k = {"tum": [], "secilen": [], "cekilis": {}}
    simd = simdi()
    son = k["cekilis"].get(spor)
    if not son or simd - zaman(son) > timedelta(hours=ONBELLEK_SAAT):
        if not sessiz:
            telegram.mesaj(f"⏳ {SPOR_AD[spor].capitalize()} oranları alınıyor…")
        os.environ.setdefault("ODDS_API_KEY", "-")
        import veri
        from secim import analiz
        if spor == "basketbol":
            import basketbol
            yeni = basketbol.on_mac_analiz()
        else:
            yeni = [analiz(m) for m in veri.diger_maclar(24, spor=spor)]
        eski = {m["id"]: m for m in k["tum"]}
        for m in yeni:
            if eski.get(m["id"], {}).get("sonuc_durum"):
                continue
            eski[m["id"]] = m
        k["tum"] = list(eski.values())
        k["secilen"] = sorted({m["id"] for m in k["tum"] if m.get("guven")})
        k["cekilis"][spor] = simd.isoformat()
        os.makedirs(KAYIT, exist_ok=True)
        with open(yol, "w", encoding="utf-8") as fh:
            json.dump(k, fh, ensure_ascii=False, indent=1)
        git_kaydet(f"Komut tahminleri {gun} ({spor})")
    return [m for m in k["tum"] if m.get("spor") == spor]


def spor_tahmini(spor):
    """Komutla istenen spor tahminleri: oranları çek, analiz et, kaydet, gönder."""
    simd = simdi()
    tum = spor_verisi(spor)
    sec = [m for m in tum
           if (m.get("guven") or m.get("secenekler")) and zaman(m["baslama"]) > simd]
    sec.sort(key=lambda s: (s["guven"] != "GÜÇLÜ", s["baslama"]))
    if not sec:
        telegram.mesaj(f"Önümüzdeki 24 saatte {SPOR_AD[spor]} için uygun tahmin yok."
                       + (" Şu an aktif tenis turnuvası yok." if spor == "tenis" else ""))
        return
    guclu = sum(s["guven"] == "GÜÇLÜ" for s in sec)
    for i in range(0, len(sec), 12):
        son_parca = i + 12 >= len(sec)
        telegram.gorsel(kart.ciz(sec[i:i + 12], f"{SPOR_BASLIK[spor]} · TAHMİNLER"),
                        f"🟢 Güçlü: {guclu}   🟠 Orta: {len(sec) - guclu}\n"
                        f"<i>Sonuçları sabahki karnede göreceksin. Bahis tavsiyesi değildir.</i>"
                        if son_parca else "")


KOMUT_ALT, KOMUT_UST = 0.60, 0.90      # /canlitahmin güvenli seçenekler
KOMUT_ORAN_BUTCE = 6          # bir /canlitahmin komutunda en fazla harcanacak hak (3 lig)
CANLI_ORAN_ONBELLEK_DK = 10   # aynı ligin canlı oranları 10 dk boyunca tekrar alınmaz
_canli_oran = {}


def _canli_oranlari_al(lig):
    import veri
    simd = time.time()
    if lig in _canli_oran and simd - _canli_oran[lig][0] < CANLI_ORAN_ONBELLEK_DK * 60:
        return _canli_oran[lig][1], 0
    o = veri.canli_oranlar(lig)
    _canli_oran[lig] = (simd, o)
    return o, 2


def oynanan_maclar():
    """ESPN'den bizim liglerimizde şu an oynanan bütün futbol maçları."""
    simd = simdi()
    out = []
    for lig, kod in sonuc.ESPN_LIG.items():
        for o in sonuc.espn_maclari(f"soccer/{kod}", simd):
            ad, dk, ev, dep = canli_durum(o)
            if ad == "STATUS_HALFTIME":
                dk = 45
            elif ad not in ("STATUS_FIRST_HALF", "STATUS_SECOND_HALF") or dk > 85:
                continue
            c = o["competitions"][0]["competitors"]
            out.append({"lig_kodu": lig, "olay": o, "dk": dk, "ev": ev, "dep": dep,
                        "ev_ad": next(x for x in c if x["homeAway"] == "home")["team"]["displayName"],
                        "dep_ad": next(x for x in c if x["homeAway"] == "away")["team"]["displayName"],
                        "baslama": o["date"]})
    return out


def canli_tahmin_komutu(durum):
    """Şu an oynanan bütün maçlar: sabah analiz edilenler sabah modeliyle, edilmeyenler canlı
    oranlarla analiz edilir. En güvenilir tahminlerden 2-3-4 maçlı canlı kuponlar kurulur."""
    import veri
    from canli_model import kalan_beklenti
    gun = datetime.now(TR).date().isoformat()
    sonuc._onbellek.clear()
    telegram.mesaj("⏳ Oynanan maçlar taranıyor…")
    oynanan = oynanan_maclar()
    analizli = [m for m in takip_edilecek_maclar() if m.get("spor", "futbol") == "futbol" and "lh" in m]
    havuz, analizsiz = [], []
    for c in oynanan:
        eslesen = None
        for m in analizli:
            if m["lig_kodu"] == c["lig_kodu"] and \
                    min(sonuc.benzerlik(m["ev"], c["ev_ad"]), sonuc.benzerlik(m["dep"], c["dep_ad"])) >= 0.55:
                eslesen = m
                break
        if eslesen:
            r = kalan_oran(c["dk"])
            c["mu"] = (eslesen["lh"] * r, eslesen["la"] * r)
            c["mac_lambda"] = (eslesen["lh"], eslesen["la"])
            c["mac"] = {k: eslesen[k] for k in ("id", "ev", "dep", "lig", "lig_kodu", "baslama")}
            c["kaynak"] = "sabah analizi"
            havuz.append(c)
        else:
            analizsiz.append(c)
    # analiz edilmemiş maçlar: en çok maçı olan liglerden başlayarak canlı oranları al
    ligler = sorted({c["lig_kodu"] for c in analizsiz},
                    key=lambda l: -sum(c["lig_kodu"] == l for c in analizsiz))
    harcanan, atlanan = 0, 0
    for lig in ligler:
        grup = [c for c in analizsiz if c["lig_kodu"] == lig]
        if harcanan + 2 > KOMUT_ORAN_BUTCE and lig not in _canli_oran:
            atlanan += len(grup)
            continue
        try:
            oranlar, maliyet = _canli_oranlari_al(lig)
        except Exception as e:
            print("canlı oran hatası:", lig, e, file=sys.stderr)
            atlanan += len(grup)
            continue
        harcanan += maliyet
        for c in grup:
            o = next((x for x in oranlar
                      if min(sonuc.benzerlik(x["ev"], c["ev_ad"]), sonuc.benzerlik(x["dep"], c["dep_ad"])) >= 0.55),
                     None)
            if not o:
                atlanan += 1
                continue
            c["mu"] = kalan_beklenti(*o["p"], c["ev"], c["dep"], o["cizgi"], o["p_ust"])
            c["mac"] = {"id": o["id"], "ev": c["ev_ad"], "dep": c["dep_ad"],
                        "lig": veri.LIGLER.get(lig, lig), "lig_kodu": lig, "baslama": c["baslama"],
                        "spor": "futbol"}
            c["kaynak"] = "canlı oran"
            havuz.append(c)

    guvenli_liste, yuksek_liste, satirlar, sistem_havuzu = [], [], [], []
    engellenen = 0
    for c in havuz:
        ist = istatistik(c["olay"], c["lig_kodu"])
        baglam.kaydet(c["mac"]["id"], c["dk"], ist)
        bg = baglam.degerlendir(c["mac"]["id"], c["mac"]["ev"], c["mac"]["dep"], c["dk"],
                                c["ev"], c["dep"], ist, oran_tabanli=not c.get("mac_lambda"))
        if bg.engel:
            engellenen += 1
            continue
        if c.get("mac_lambda"):  # canlı oranlı maçlarda piyasa bunları zaten fiyatlıyor
            c["mu"] = canli_model.ayarla(*c["mu"], *c["mac_lambda"], c["dk"], bg.ist)
            c["mu"] = (c["mu"][0] * bg.lh, c["mu"][1] * bg.la)
        a = canli_model.adaylar(*c["mu"], c["ev"], c["dep"], c["mac"]["ev"], c["mac"]["dep"],
                                c["dk"], c["olay"]["status"]["type"]["name"] == "STATUS_FIRST_HALF",
                                c["lig_kodu"], ist, SURPRIZ_ALT, KOMUT_UST,
                                kart_c=bg.kart, korner_c=bg.korner)
        a = baglam.uygula(a, bg)
        c["gerekce"] = bg.metin()
        if not a:
            continue
        guvenli = [x for x in a if x[2] >= KOMUT_ALT]
        yk = yuksek_sec(a, haric={x[0] for x in canli_model.secenekler(guvenli, 2)})
        for kategori, metin, p, kural in guvenli:
            guvenli_liste.append((1 - abs(p - canli_model.GUVENLI_HEDEF), c["mac"]["id"], kategori,
                                  {**c, "metin": metin, "p": p, "kural": kural, "kategori": kategori}))
        for kategori, metin, p, kural in [x for x in a if YUKSEK_ALT <= x[2] < KOMUT_ALT]:
            # 1,50+ kuponlar için: hedefe (≈1,58 oran) en yakın olanlar önce
            yuksek_liste.append((1 - abs(p - YUKSEK_HEDEF), c["mac"]["id"], kategori,
                                 {**c, "metin": metin, "p": p, "kural": kural, "kategori": kategori}))
        g2 = canli_model.secenekler(guvenli, 2)
        sis = bant_sec(a, SISTEM_ALT, SISTEM_UST, SISTEM_HEDEF, haric={x[0] for x in g2})
        sur = bant_sec(a, SURPRIZ_ALT, SURPRIZ_UST, SURPRIZ_HEDEF)
        for x, tur_ in [(y, None) for y in g2] + [(y, t_) for y, t_ in (
                (yk, "yuksek"), (sis, "sistem"), (sur, "surpriz")) if y]:
            takibe_al(durum, c["mac"], c["dk"], c["ev"], c["dep"], x[0], x[1], x[2], x[3], simdi(),
                      tur=tur_)
        sec = [{"metin": x[1], "p": x[2], "oran": tahmini_oran(x[2])} for x in g2]
        if yk:
            sec.append({"metin": yk[1], "p": yk[2], "oran": tahmini_oran(yk[2]), "yuksek": True})
        if sis:
            sec.append({"metin": sis[1], "p": sis[2], "oran": tahmini_oran(sis[2]), "sistem": True})
            sistem_havuzu.append({"id": c["mac"]["id"], "ev": c["mac"]["ev"], "dep": c["mac"]["dep"],
                                  "metin": sis[1], "p": sis[2], "oran": tahmini_oran(sis[2]),
                                  "baslik": f"{c['mac']['ev']}  {c['ev']}-{c['dep']}  {c['mac']['dep']}",
                                  "alt": f"{c['dk']}′ · {sis[1]} · ≈ {oran_yazi(tahmini_oran(sis[2]))}"})
        if sur:
            sec.append({"metin": sur[1], "p": sur[2], "oran": tahmini_oran(sur[2]), "surpriz": True})
        satirlar.append({"id": c["mac"]["id"], "gerekce": c.get("gerekce"),
                         "lig": c["mac"]["lig"], "dk": c["dk"], "ev": c["mac"]["ev"],
                         "dep": c["mac"]["dep"], "skor": f"{c['ev']}-{c['dep']}",
                         "en_iyi": max(x["p"] for x in sec), "secenekler": sec})
    satirlar.sort(key=lambda x: -x["en_iyi"])
    if veri.kalan_hak:
        print("kalan hak:", veri.kalan_hak)
    not_ = f"\n<i>{atlanan} maç oran bütçesi/oran olmadığı için atlandı.</i>" if atlanan else ""
    if engellenen:
        not_ += f"\n<i>{engellenen} maçta az önce gol/kırmızı oldu; veri oturana kadar bekleniyor.</i>"
    if not satirlar:
        telegram.mesaj(f"Şu an oynanan {len(oynanan)} maçta uygun canlı tahmin yok.{not_}")
        return
    telegram.gorsel(kart.canli_secenekler(satirlar[:8]),
                    "📋 Her maç için seçenekler (hepsi takipte). Turuncu 1,50+ · mavi SİSTEM (≈1,90-2,30) · mor SÜRPRİZ (≈3,10+).\n"
                    "✍️ Girmeden önce kriterini yaz: hangi koşulda, ne kadarla oynuyorsun? Korner/kart deneysel. 18+ · YEDAM 115\n"
                    "Maçın canlı skor/korner/kart durumu için altındaki düğmeye bas.\n"
                    "Aşağıda bunlardan kurulan güvenli ve 1,50+ kuponlar var." + not_,
                    butonlar=telegram.mac_dugmeleri(satirlar[:8]))
    simd = simdi()
    for liste, etiket, baslik_ in ((guvenli_liste, "g", "CANLI KUPONLAR · GÜVENLİ"),
                                   (yuksek_liste, "y", "CANLI KUPONLAR · 1,50+ ORAN")):
        bacaklar = [x[3] for x in canli_model.cesitli_sec(liste, 4)]
        if len(bacaklar) < 2:
            continue
        kuponlar = kupon_seti_kur(durum, bacaklar, simd, etiket)
        import deger
        telegram.gorsel(kart.canli_kuponlar(kuponlar, baslik_),
                        ("⚡ Tahminlerin sonucu maç bitince maç başına gelir.\n" if etiket == "g" else "") +
                        deger.kupon_notu([kp["boyut"] for kp in kuponlar]) + "\n" +
                        "<i>Oranlar tahminidir (iddaa payı düşülerek); iddaa'daki gerçek oran "
                        "farklı olabilir. Bahis tavsiyesi değildir.</i>")
    sistemler = kupon.sistem_olustur(sistem_havuzu)
    if sistemler:
        telegram.gorsel(kart.sistem_kuponlari(sistemler, "CANLI SİSTEM KUPONLARI"),
                        "🎰 Her maçın ≈1,90-2,30 oranlı SİSTEM seçeneğinden kuruldu; bir-iki maç yatsa da "
                        "kazanabilirsin.\n<i>Sistem kuponu marjı kaldırmaz, riski dağıtır. Oranlar tahminidir. 18+</i>")
    durum_kaydet(gun, durum)
    git_kaydet(f"Canlı tahmin komutu {gun}")


def takibe_al(durum, mac, dk, ev, dep, kategori, metin, p, kural, simd, ek="", tur=None):
    """Bir canlı seçeneği takibe al (aynı maçta aynı açık tahmin varsa tekrar ekleme)."""
    if any(x["mac_id"] == mac["id"] and x["metin"] == metin and x.get("sonuc") is None
           for x in durum["tahminler"]):
        return
    durum["tahminler"].append({
        "anahtar": f"{mac['id']}#s{simd:%H%M}{ek}{kategori}{len(durum['tahminler'])}",
        "mac_id": mac["id"], "ev": mac["ev"], "dep": mac["dep"], "dakika": dk,
        "skor": f"{ev}-{dep}", "metin": metin, "ihtimal": round(p, 3), "kural": list(kural),
        "sonuc": None, "zaman": simd.isoformat(), "kaynak": "secenek", "mac": mac,
        "kategori": kategori, **({"tur": tur} if tur else {})})


def yuksek_sec(adaylar_, haric=()):
    """1,50+ oranlı (ihtimal ≤ %60) en mantıklı tek seçenek: ≈1,58 orana en yakın olan."""
    yk = [x for x in adaylar_ if YUKSEK_ALT <= x[2] <= YUKSEK_UST and x[0] not in haric] or \
         [x for x in adaylar_ if YUKSEK_ALT <= x[2] <= YUKSEK_UST]
    return min(yk, key=lambda x: abs(x[2] - YUKSEK_HEDEF)) if yk else None


def kupon_seti_kur(durum, bacaklar, simd, etiket):
    """Bacakları takibe al, 2-3-4'lü kuponları kur ve takibe al."""
    anahtarlar = []
    for t in bacaklar:
        mac = t["mac"]
        mevcut = next((x for x in durum["tahminler"] if x["mac_id"] == mac["id"]
                       and x["metin"] == t["metin"] and x.get("sonuc") is None), None)
        if mevcut:
            anahtarlar.append(mevcut["anahtar"])
            continue
        anahtar = f"{mac['id']}#k{simd:%H%M}{etiket}{t['kategori']}"
        durum["tahminler"].append({
            "anahtar": anahtar, "mac_id": mac["id"], "ev": mac["ev"], "dep": mac["dep"],
            "dakika": t.get("dk", 0), "skor": f"{t['ev']}-{t['dep']}", "metin": t["metin"],
            "ihtimal": round(t["p"], 3), "kural": list(t["kural"]), "sonuc": None,
            "zaman": simd.isoformat(), "kaynak": "komut", "kupon": True, "mac": mac,
            "kategori": t["kategori"]})
        anahtarlar.append(anahtar)
    kuponlar = []
    for k in (2, 3, 4):
        if len(bacaklar) < k:
            break
        secim = bacaklar[:k]
        p = math.prod(x["p"] for x in secim)
        kp = {"boyut": k, "ihtimal": round(p, 4), "asgari_oran": math.ceil(100 / p) / 100,
              "tahmini_oran": math.prod(tahmini_oran(x["p"]) for x in secim),
              "bacaklar": anahtarlar[:k], "zaman": simd.isoformat(),
              "gorunum": [{"baslik": f"{x['mac']['ev']}  {x['ev']}-{x['dep']}  {x['mac']['dep']}",
                           "alt": f"{x.get('zaman') or str(x.get('dk')) + '′'} · {x['metin']} · "
                                  f"≈ {oran_yazi(tahmini_oran(x['p']))}",
                           "ihtimal": x["p"]} for x in secim]}
        kuponlar.append(kp)
        durum.setdefault("canli_kuponlar", []).append({a: b for a, b in kp.items() if a != "gorunum"})
    return kuponlar


_bk_onbellek = {}


def _bk_al(anahtar, sure_dk, f):
    simd = time.time()
    if anahtar in _bk_onbellek and simd - _bk_onbellek[anahtar][0] < sure_dk * 60:
        return _bk_onbellek[anahtar][1]
    v = f()
    _bk_onbellek[anahtar] = (simd, v)
    return v


def _odds_skorlari(lig):
    """Euroleague gibi ESPN'de olmayan liglerde canlı skor (2 hak, 5 dk önbellek)."""
    import veri
    r = veri._get(f"/sports/{lig}/scores", daysFrom=1)
    out = {}
    for e in r:
        if e.get("scores") and not e.get("completed"):
            sk = {x["name"]: x["score"] for x in e["scores"]}
            try:
                out[e["id"]] = (int(float(sk[e["home_team"]])), int(float(sk[e["away_team"]])))
            except (KeyError, ValueError):
                pass
    return out


def canli_basketbol_komutu(durum):
    """/canlibasketbol: oynanan NBA ve Euroleague maçları; canlı oranlardan kazanır, handikap,
    toplam sayı seçenekleri (en az ~1,50 oran) ve 2-3-4'lü canlı kuponlar."""
    import basketbol
    gun = datetime.now(TR).date().isoformat()
    telegram.mesaj("⏳ Oynanan basketbol maçları taranıyor…")
    simd = simdi()
    satirlar, aday_listesi, yuksek_liste = [], [], []
    bk_takip = False
    for lig, (lig_ad, sd_f, sd_t, dakika, _) in basketbol.LIG.items():
        try:
            canlilar = _bk_al(("oran", lig), 5, lambda: basketbol.oranlar(lig, canli=True))
        except Exception as e:
            print("canlı basketbol oran hatası:", lig, e, file=sys.stderr)
            continue
        if not canlilar:
            continue
        espn = {}
        skorlar = {}
        if lig in basketbol.ESPN_KOD:
            for o in sonuc.espn_maclari(basketbol.ESPN_KOD[lig], simd):
                espn[o["id"]] = o
        else:
            try:
                skorlar = _bk_al(("skor", lig), 5, lambda: _odds_skorlari(lig))
            except Exception:
                skorlar = {}
        for m0 in canlilar:
            m = dict(m0)
            olay, ev, dep, zaman_yazi = None, None, None, ""
            if espn:
                for o in espn.values():
                    c = o["competitions"][0]["competitors"]
                    e_ad = next(x for x in c if x["homeAway"] == "home")["team"]["displayName"]
                    d_ad = next(x for x in c if x["homeAway"] == "away")["team"]["displayName"]
                    if min(sonuc.benzerlik(m["ev"], e_ad), sonuc.benzerlik(m["dep"], d_ad)) >= 0.55:
                        olay = o
                        break
                if not olay or olay["status"]["type"]["name"] in ("STATUS_SCHEDULED",) \
                        or olay["status"]["type"].get("completed"):
                    continue
                c = olay["competitions"][0]["competitors"]
                ev = int(next(x for x in c if x["homeAway"] == "home").get("score") or 0)
                dep = int(next(x for x in c if x["homeAway"] == "away").get("score") or 0)
                donem = olay["status"].get("period") or 0
                zaman_yazi = (f"{donem}. çeyrek {olay['status'].get('displayClock', '')}"
                              if donem <= 4 else f"Uzatma {olay['status'].get('displayClock', '')}")
            else:
                if m["id"] not in skorlar:
                    continue
                ev, dep = skorlar[m["id"]]
                zaman_yazi = "canlı"
            kesir = basketbol.kalan_kesir(lig, olay, m["baslama"])
            if kesir < 0.05:
                continue
            sdf, sdt = sd_f * kesir ** 0.5, sd_t * kesir ** 0.5
            basketbol.ortalamalar(m, sdf, sdt)
            guvenli = basketbol.secenekler(m, sdf, sdt, hedef=0.72, alt=KOMUT_ALT, ust=KOMUT_UST,
                                           mevcut=(ev, dep))
            riskli = basketbol.secenekler(m, sdf, sdt, hedef=YUKSEK_HEDEF, alt=YUKSEK_ALT,
                                          ust=YUKSEK_UST, mevcut=(ev, dep))
            donem_ = (olay["status"].get("period") or 0) if olay else 0
            yasak_ = baglam.basketbol_engel(donem_, ev, dep)  # Rehber 2 A12: garbage time
            guvenli = [x for x in guvenli if x[0] not in yasak_]
            riskli = [x for x in riskli if x[0] not in yasak_]
            if not guvenli and not riskli:
                continue
            mac = {"id": m["id"], "ev": m["ev"], "dep": m["dep"], "lig": lig_ad, "lig_kodu": lig,
                   "baslama": m["baslama"], "spor": "basketbol"}
            g2 = canli_model.secenekler(guvenli, 2)
            yk = yuksek_sec(riskli, haric={x[0] for x in g2})
            sec = [{"metin": x[1], "p": x[2], "oran": tahmini_oran(x[2])} for x in g2]
            if yk:
                sec.append({"metin": yk[1], "p": yk[2], "oran": tahmini_oran(yk[2]), "yuksek": True})
            ekstra = []
            for hedef_, alt_, ust_, bayrak in ((SISTEM_HEDEF, SISTEM_ALT, SISTEM_UST, "sistem"),
                                               (SURPRIZ_HEDEF, SURPRIZ_ALT, SURPRIZ_UST, "surpriz")):
                xs = [x for x in basketbol.secenekler(m, sdf, sdt, hedef=hedef_, alt=alt_, ust=ust_,
                                                      mevcut=(ev, dep)) if x[0] not in yasak_]
                if xs:
                    x = min(xs, key=lambda z: abs(z[2] - hedef_))
                    ekstra.append(x)
                    sec.append({"metin": x[1], "p": x[2], "oran": tahmini_oran(x[2]), bayrak: True})
            if lig in basketbol.ESPN_KOD:
                for x in g2 + ([yk] if yk else []) + ekstra:
                    takibe_al(durum, mac, 0, ev, dep, x[0], x[1], x[2], x[3], simd, "b")
                bk_takip = True
            satirlar.append({"id": m["id"], "lig": lig_ad, "zaman": zaman_yazi, "ev": m["ev"], "dep": m["dep"],
                             "skor": f"{ev}-{dep}", "en_iyi": max(x["p"] for x in sec),
                             "secenekler": sec})
            ortak = {"mac": mac, "ev": ev, "dep": dep, "zaman": zaman_yazi,
                     "takip": lig in basketbol.ESPN_KOD}
            for kat, metin, p, kural in guvenli:
                aday_listesi.append((1 - abs(p - canli_model.GUVENLI_HEDEF), m["id"], kat, {**ortak, "metin": metin, "p": p,
                                                      "kural": kural, "kategori": kat}))
            for kat, metin, p, kural in riskli:
                yuksek_liste.append((1 - abs(p - YUKSEK_HEDEF), m["id"], kat,
                                     {**ortak, "metin": metin, "p": p, "kural": kural, "kategori": kat}))
    if not satirlar:
        telegram.mesaj("Şu an oynanan ve canlı oranı olan basketbol maçında uygun seçenek yok.")
        return
    satirlar.sort(key=lambda x: -x["en_iyi"])
    telegram.gorsel(kart.canli_secenekler(satirlar[:8], "CANLI BASKETBOL · SEÇENEKLER"),
                    "📋 Her maç için seçenekler. Turuncu olanlar 1,50+ oranlı.\n"
                    "Aşağıda bunlardan kurulan güvenli ve 1,50+ kuponlar var.",
                    butonlar=telegram.mac_dugmeleri(satirlar[:8]))
    takipli_kupon = False
    for liste, etiket, baslik_ in ((aday_listesi, "g", "BASKETBOL KUPONLARI · GÜVENLİ"),
                                   (yuksek_liste, "y", "BASKETBOL KUPONLARI · 1,50+ ORAN")):
        bacaklar = [x[3] for x in canli_model.cesitli_sec(liste, 4)]
        if len(bacaklar) < 2:
            continue
        if all(x["takip"] for x in bacaklar):
            kuponlar = kupon_seti_kur(durum, bacaklar, simd, "b" + etiket)
            takipli_kupon = True
            not_ = ""
        else:
            gecici = {"tahminler": []}
            kuponlar = kupon_seti_kur(gecici, bacaklar, simd, "b" + etiket)
            not_ = "\n<i>Euroleague maçlı kuponların sonucu otomatik takip edilmiyor.</i>"
        telegram.gorsel(kart.canli_kuponlar(kuponlar, baslik_),
                        "<i>Oranlar tahminidir (iddaa payı düşülerek). Bahis tavsiyesi değildir.</i>" + not_)
    if takipli_kupon or bk_takip:
        durum_kaydet(gun, durum)
        git_kaydet(f"Canlı basketbol {gun}")


def komut(metin, durum):
    k = metin.strip().split()[0].lower().split("@")[0]
    if k in ("/start", "/yardim", "/help"):
        telegram.mesaj(YARDIM)
    elif k in SPOR_KOMUT:
        spor_tahmini(SPOR_KOMUT[k])
    elif k in ("/kupon", "/kuponlar"):
        gun = datetime.now(TR).date().isoformat()
        try:
            with open(os.path.join(KAYIT, f"{gun}.json"), encoding="utf-8") as fh:
                kk = json.load(fh)
        except (FileNotFoundError, ValueError):
            telegram.mesaj("Bugünün kuponları henüz hazır değil (her sabah 09:30).")
            return
        if not kk.get("kuponlar"):
            telegram.mesaj("Bugün kupon için yeterli seçim yok.")
            return
        import sabah
        telegram.gorsel(kart.kuponlar(kk["kuponlar"], kk["tum"]), sabah.KUPON_NOTU)
        if kk.get("sistem_kuponlari"):
            telegram.gorsel(kart.sistem_kuponlari(kk["sistem_kuponlari"]), sabah.SISTEM_NOTU)
    elif k == "/bugun":
        gun = datetime.now(TR).date().isoformat()
        yol = os.path.join(KAYIT, f"{gun}.json")
        if not os.path.exists(yol):
            telegram.mesaj("Bugünün seçimleri henüz hazır değil (her sabah 09:30).")
            return
        with open(yol, encoding="utf-8") as fh:
            k = json.load(fh)
        sec = [m for m in k["tum"] if m["id"] in set(k["secilen"])]
        sec.sort(key=lambda s: (s["guven"] != "GÜÇLÜ", s["baslama"]))
        adlar = {"futbol": "FUTBOL"}
        for sp, ad in adlar.items():
            grup = [x for x in sec if x.get("spor", "futbol") == sp]
            if not grup and sp != "futbol":
                continue
            for i in range(0, max(len(grup), 1), 8):
                telegram.gorsel(kart.ciz(grup[i:i + 8], f"{ad} · GÜNÜN SEÇİMLERİ"),
                                "Maçın canlı durumu için düğmeye bas.",
                                butonlar=telegram.mac_dugmeleri(grup[i:i + 8]))
    elif k in ("/limit", "/oynadim", "/oynadım"):
        limit_komut("/limit" if k == "/limit" else "/oynadim", metin.split()[1:])
    elif k in ("/rapor", "/performans"):
        import rapor
        try:
            gun_ = int(metin.split()[1]) if len(metin.split()) > 1 else 30
        except ValueError:
            gun_ = 30
        telegram.mesaj(rapor.metin(gun_))
    elif k == "/ev":
        import deger
        parcalar = metin.replace(",", ".").lower().split()[1:]
        canli_mi = any(x in ("canli", "canlı", "c") for x in parcalar)
        tutar = None
        for x in parcalar:
            if x.endswith("tl"):
                try:
                    tutar = float(x[:-2])
                except ValueError:
                    pass
        parcalar = [x for x in parcalar if x not in ("canli", "canlı", "c") and not x.endswith("tl")]
        try:
            sayilar = [float(x.replace("%", "")) for x in parcalar]
            if not sayilar or len(sayilar) % 2:
                raise ValueError
            ayaklar = []
            for i in range(0, len(sayilar), 2):
                o, p = sayilar[i], sayilar[i + 1]
                p = p / 100 if p > 1 else p
                if o <= 1 or not 0 < p < 1:
                    raise ValueError
                ayaklar.append((o, p))
        except ValueError:
            telegram.mesaj("Kullanım: <code>/ev ORAN YÜZDE</code>\nÖrnek: <code>/ev 1.85 62</code> "
                           "(iddaa oranı 1,85, bot %62 diyor)\nKombine: <code>/ev 1.50 70 1.60 65</code>\n"
                           "Canlı bahis: <code>/ev canli 1.85 62</code> (eşik +%5)\n"
                           "Vergi için tutar: <code>/ev 25 5 2000tl</code>")
            return
        telegram.mesaj("💰 <b>Değer analizi</b>\n" + deger.ev_metni(ayaklar, canli_mi, tutar) +
                       "<i>Değerli = iddaa oranı adil oranın üstünde. Takım değil fiyat seçilir. "
                       "18+ · YEDAM 115</i>")
    elif k in ("/canlibasketbol", "/canli_basketbol", "/cb"):
        canli_basketbol_komutu(durum)
    elif k in ("/canlitahmin", "/canli_tahmin", "/ct"):
        canli_tahmin_komutu(durum)
    elif k in ("/yenidenbaslat", "/yeniden_baslat", "/restart"):
        global YENIDEN_BASLAT
        YENIDEN_BASLAT = True
        telegram.mesaj("🔄 Bot kapanıp yeniden başlıyor (yeni GitHub anahtarları da yüklenecek). "
                       "Birkaç dakika içinde tekrar hazır olur; sabah analizi ve takipteki tahminler korunur.")
    elif k in ("/tg", "/telegram", "/kanal", "/kanallar"):
        tg_komutu(metin)
    elif k in ("/kuponlarim", "/kuponlarım", "/kuponsil", "/kupon_sil"):
        kuponlarim_komutu(metin)
    elif k in ("/karne", "/rapor"):
        karne_komutu(metin)
    elif k in ("/hepsikupon", "/hepsi_kupon", "/hk"):
        hepsikupon_komutu(metin)
    elif k in ("/kuponolustur", "/kupon_olustur", "/kuponoluştur", "/ko"):
        kupon_olustur_komutu(metin)
    elif k in ("/hepsi", "/tumu", "/tümü", "/genel"):
        hepsi_komutu(metin)
    elif k in ("/insta", "/instagram", "/instatahmin"):
        insta_komutu(metin)
    elif k in ("/videoanaliz", "/video", "/videolar"):
        video_analiz_komutu(metin)
    elif k in ("/yorumlar", "/taraftar", "/yorum"):
        yorumlar_komutu(metin)
    elif k in ("/ortalama", "/ortalamatahmin", "/konsensus"):
        ortalama_komutu(metin)
    elif k in ("/sohbettahmin", "/sohbet_tahmin", "/st"):
        sohbet_tahmin_komutu(durum)
    elif k == "/sohbet":
        arg = (metin.split()[1:] or [""])[0].lower()
        if arg in ("kapat", "kapa", "sus"):
            a = sohbet.ayar_oku(); a["uyari"] = False; sohbet.ayar_yaz(a)
            telegram.mesaj("🔕 Sohbet uyarıları kapatıldı. Açmak için /sohbet ac")
        elif arg in ("ac", "aç"):
            a = sohbet.ayar_oku(); a["uyari"] = True; sohbet.ayar_yaz(a)
            telegram.mesaj("🔔 Sohbet uyarıları açık.")
        else:
            telegram.mesaj(sohbet.ozet(DINLEYICI, sohbet_maclari(taze=True)))
    elif k == "/canli":
        simd = simdi()
        satir = []
        for m in takip_edilecek_maclar():
            bas = zaman(m["baslama"])
            if bas <= simd <= bas + timedelta(hours=2, minutes=30):
                o = espn_olayi(m)
                if o:
                    ad, dk, ev, dep = canli_durum(o)
                    if ad in OYNANIYOR:
                        satir.append(f"• {m['ev']} <b>{ev}-{dep}</b> {m['dep']} ({dk}′)")
        oynayan = []
        for m in takip_edilecek_maclar():
            bas = zaman(m["baslama"])
            if bas <= simd <= bas + timedelta(hours=2, minutes=30):
                oynayan.append(m)
        acik_mac = {t["mac_id"]: t.get("mac") or {"id": t["mac_id"], "ev": t["ev"], "dep": t["dep"]}
                    for t in durum["tahminler"] if t.get("sonuc") is None}
        acik = [t for t in durum["tahminler"] if t.get("sonuc") is None]
        msj = "🔴 <b>Şu an oynanan</b>\n" + ("\n".join(satir) if satir else "Takipte oynanan maç yok.")
        if acik:
            msj += "\n\n⚡ <b>Açık canlı tahminler</b>\n" + "\n".join(
                f"• {t['ev']} – {t['dep']}: {t['metin']} (%{t['ihtimal'] * 100:.0f})" for t in acik)
        dugmeler = telegram.mac_dugmeleri(list(acik_mac.values()) + oynayan)[:12]
        telegram.mesaj(msj + ("\n\nCanlı durum için maça bas:" if dugmeler else ""), butonlar=dugmeler)
    else:
        telegram.mesaj("Bu komutu tanımıyorum. /yardim yazarak komutları görebilirsin.")


# ---------------------------------------------------------------- Chatango sohbeti
DINLEYICI = None
_sohbet = {"maclar": [], "maclar_t": 0, "kontrol_t": 0, "bulma_t": 0}


def sohbet_maclari(taze=False):
    """Şu an oynanan maçlar: takipteki maçlar + ESPN'de bizim liglerde oynananlar (10 dk önbellek)."""
    if not taze and time.time() - _sohbet["maclar_t"] < 600:
        return _sohbet["maclar"]
    simd = simdi()
    out, gorulen = [], set()
    for m in takip_edilecek_maclar():
        if m.get("spor", "futbol") != "futbol":
            continue
        bas = zaman(m["baslama"])
        if bas - timedelta(minutes=10) <= simd <= bas + timedelta(hours=2, minutes=30):
            out.append({"id": m["id"], "ev": m["ev"], "dep": m["dep"], "lig": m.get("lig", ""),
                        "analizli": "lh" in m})
            gorulen.add((m["ev"], m["dep"]))
    try:
        for c in oynanan_maclar():
            if any(min(sonuc.benzerlik(e, c["ev_ad"]), sonuc.benzerlik(d_, c["dep_ad"])) >= 0.55
                   for e, d_ in gorulen):
                continue
            out.append({"id": c["olay"].get("id", c["ev_ad"]), "ev": c["ev_ad"], "dep": c["dep_ad"],
                        "lig": c["lig_kodu"], "dk": c["dk"], "skor": f"{c['ev']}-{c['dep']}",
                        "analizli": False})
    except Exception as e:
        print("sohbet maç listesi hatası:", e, file=sys.stderr)
    _sohbet["maclar"], _sohbet["maclar_t"] = out, time.time()
    return out


def sohbet_kontrol(durum):
    """20 sn'de bir: sohbette olay patlaması ve çok konuşulan maç var mı?"""
    d = DINLEYICI
    if d is None or time.time() - _sohbet["kontrol_t"] < 20:
        return
    _sohbet["kontrol_t"] = time.time()
    ayar = sohbet.ayar_oku()
    if d.bagli and not ayar.get("ilk_baglanti_bildirildi"):
        ayar["ilk_baglanti_bildirildi"] = True
        sohbet.ayar_yaz(ayar)
        telegram.mesaj(f"💬 Sohbet bağlantısı kuruldu: <b>{d.oda}</b>.chatango.com\n"
                       f"Mesajlar canlı okunuyor. Özet için /sohbet")
    if not d.bagli or not ayar.get("uyari", True):
        return
    gun = datetime.now(TR).date().isoformat()
    olaylar = d.olaylar()
    if olaylar or time.time() - _sohbet["bulma_t"] > 300:
        maclar = sohbet_maclari()
    else:
        maclar = []
    # 1) olay yakalama
    for tur, ilgili, kisi in olaylar:
        # hangi maç? önce olay mesajlarında geçen, yoksa son 3 dk'da en çok konuşulan
        aday = None
        for m in maclar:
            if d.mac_mesajlari(m["ev"], m["dep"], sohbet.OLAY_PENCERE):
                a_ev, a_dep = sohbet.takim_anahtarlari(m["ev"]), sohbet.takim_anahtarlari(m["dep"])
                if any(any(sohbet._gecer_mi(k, sohbet.kelimeler(x["metin"])) for k in a_ev | a_dep)
                       for x in ilgili):
                    aday = m
                    break
        if aday is None:
            sirali = d.en_cok_konusulan(maclar, 180)
            aday = sirali[0][0] if sirali else None
        anahtar = f"{tur}:{aday['id'] if aday else 'genel'}"
        if not d.uyari_hakki(anahtar, gun):
            continue
        simge = {"gol": "⚽", "penaltı": "🎯", "kırmızı": "🟥"}.get(tur, "❗")
        mac_satir = (f"Muhtemel maç: <b>{aday['ev']} – {aday['dep']}</b>" if aday
                     else "Hangi maç olduğu sohbetten anlaşılmadı")
        ornek = " | ".join(x["metin"][:40] for x in ilgili[-3:])
        butonlar = [("📊 Canlı durum", f"d:{aday['id']}")] if aday and aday.get("analizli") else None
        telegram.mesaj(f"{simge} <b>SOHBETTE {tur.upper()} SESİ</b> · son 1,5 dk {kisi} kişi\n"
                       f"{mac_satir}\n<i>“{sohbet.html.escape(ornek)}”</i>\n"
                       f"<i>Doğrulanmadı: sohbet şaka/tezahürat da olabilir. ESPN'de görününce bot "
                       f"hesabını kendisi günceller.</i>", butonlar=butonlar)
    # 2) maç bulma (5 dk'da bir)
    if time.time() - _sohbet["bulma_t"] > 300:
        _sohbet["bulma_t"] = time.time()
        for m, n, k in d.en_cok_konusulan(maclar)[:1]:
            if n < sohbet.BULMA_EN_AZ_MESAJ or k < sohbet.BULMA_EN_AZ_KISI or d.mac_bildirildi_mi(m["id"]):
                continue
            if not d.uyari_hakki(f"bulma:{m['id']}", gun):
                continue
            _, yorum = d.sinyal(m["ev"], m["dep"])
            ek = f" · {m['dk']}′ · {m['skor']}" if m.get("dk") is not None else ""
            if m.get("analizli"):
                alt = "Bu maç zaten canlı takipte; uygun dakikada tahmin gelecek."
                butonlar = [("📊 Canlı durum", f"d:{m['id']}")]
            else:
                alt = "Sabah analizinde yoktu. Canlı oranlarla analiz için düğmeye bas."
                butonlar = [("⚡ Canlı analiz yap (/canlitahmin)", "ct")]
            telegram.mesaj(f"🔥 <b>SOHBETTE ÇOK KONUŞULAN MAÇ</b>{ek}\n<b>{m['ev']} – {m['dep']}</b>\n"
                           f"Son 10 dk: {n} mesaj, {k} kişi\n"
                           + (f"<i>{yorum}</i>\n" if yorum else "") + alt, butonlar=butonlar)



def sohbet_tahmin_komutu(durum):
    """/sohbettahmin: sohbette en çok konuşulan, şu an oynanan maçlar için tahmin + gerekçe."""
    import html as _h
    from canli_model import kalan_beklenti
    d = DINLEYICI
    if d is None or not d.bagli:
        telegram.mesaj("💬 Sohbete şu an bağlı değilim; /sohbet ile durumu gör.")
        return
    telegram.mesaj("⏳ Sohbet ve oynanan maçlar taranıyor…")
    sonuc._onbellek.clear()
    oynanan = oynanan_maclar()
    PENCERE = 900
    sirali = []
    for c in oynanan:
        mm = d.mac_mesajlari(c["ev_ad"], c["dep_ad"], PENCERE)
        if len(mm) >= 3:
            sirali.append((len(mm), c, mm))
    sirali.sort(key=lambda x: -x[0])
    if not sirali:
        telegram.mesaj(f"Son 15 dakikada sohbette, şu an oynanan {len(oynanan)} maçtan hiçbiri yeterince "
                       f"konuşulmadı (en az 3 mesaj gerekiyor). /sohbet ile sohbetin özetine bakabilirsin.")
        return
    analizli = [m for m in takip_edilecek_maclar() if m.get("spor", "futbol") == "futbol" and "lh" in m]
    harcanan = 0
    import veri
    for n_mesaj, c, mm in sirali[:3]:
        kaynak, mu, mac = None, None, None
        es = next((m for m in analizli if m["lig_kodu"] == c["lig_kodu"] and
                   min(sonuc.benzerlik(m["ev"], c["ev_ad"]), sonuc.benzerlik(m["dep"], c["dep_ad"])) >= 0.55),
                  None)
        ist = istatistik(c["olay"], c["lig_kodu"])
        if es:
            r = kalan_oran(c["dk"])
            mac = {k: es[k] for k in ("id", "ev", "dep", "lig", "lig_kodu", "baslama")}
            bg = baglam.degerlendir(mac["id"], mac["ev"], mac["dep"], c["dk"], c["ev"], c["dep"], ist)
            mu = canli_model.ayarla(es["lh"] * r, es["la"] * r, es["lh"], es["la"], c["dk"], bg.ist)
            mu = (mu[0] * bg.lh, mu[1] * bg.la)
            kaynak = "sabah analizi + canlı istatistik"
        else:
            try:
                if harcanan + 2 <= KOMUT_ORAN_BUTCE or c["lig_kodu"] in _canli_oran:
                    oranlar, maliyet = _canli_oranlari_al(c["lig_kodu"])
                    harcanan += maliyet
                    o = next((x for x in oranlar if min(sonuc.benzerlik(x["ev"], c["ev_ad"]),
                                                        sonuc.benzerlik(x["dep"], c["dep_ad"])) >= 0.55), None)
                    if o:
                        mu = kalan_beklenti(*o["p"], c["ev"], c["dep"], o["cizgi"], o["p_ust"])
                        mac = {"id": o["id"], "ev": c["ev_ad"], "dep": c["dep_ad"],
                               "lig": veri.LIGLER.get(c["lig_kodu"], c["lig_kodu"]),
                               "lig_kodu": c["lig_kodu"], "baslama": c["baslama"]}
                        kaynak = "canlı bahis oranları"
            except Exception as e:
                print("sohbet tahmin oran hatası:", e, file=sys.stderr)
            mac = mac or {"id": str(c["olay"].get("id")), "ev": c["ev_ad"], "dep": c["dep_ad"],
                          "lig": c["lig_kodu"], "lig_kodu": c["lig_kodu"], "baslama": c["baslama"]}
            bg = baglam.degerlendir(mac["id"], mac["ev"], mac["dep"], c["dk"], c["ev"], c["dep"], ist,
                                    oran_tabanli=True)
        kisi = len({m["kim"] for m in mm})
        sx, sx_metin = d.sinyal(c["ev_ad"], c["dep_ad"], PENCERE)
        tercih = sohbet.tercihler(mm, c["ev_ad"], c["dep_ad"])
        olay_say = {tur: sum(1 for m in mm if rx.search(sohbet.norm(m["metin"])))
                    for tur, rx in sohbet.OLAY.items()}
        bas = (f"💬 <b>SOHBET TAHMİNİ</b> · {c['dk']}′ · {_h.escape(str(mac['lig']))}\n"
               f"{_h.escape(mac['ev'])} <b>{c['ev']}-{c['dep']}</b> {_h.escape(mac['dep'])}\n")
        neden = [f"Sohbette son 15 dk bu maç için {n_mesaj} mesaj, {kisi} kişi"]
        satir = []
        if mu is not None:
            lh, la = mu[0] * sx, mu[1] * sx
            neden.append(f"Model ({kaynak}): kalan gol beklentisi {lh + la:.2f} "
                         f"({_h.escape(mac['ev'])} {lh:.2f} · {_h.escape(mac['dep'])} {la:.2f})")
            if sx_metin:
                neden.append(sx_metin.replace("💬 ", ""))
            if bg.metin():
                neden.append(bg.metin())
            a = canli_model.adaylar(lh, la, c["ev"], c["dep"], mac["ev"], mac["dep"], c["dk"],
                                    c["olay"]["status"]["type"]["name"] == "STATUS_FIRST_HALF",
                                    c["lig_kodu"], ist, SURPRIZ_ALT, KOMUT_UST,
                                    kart_c=bg.kart, korner_c=bg.korner)
            a = baglam.uygula(a, bg)
            guvenli = [x for x in a if x[2] >= KOMUT_ALT]
            if bg.engel:
                satir.append(f"⏸ Az önce önemli bir olay oldu ({_h.escape(str(bg.engel))}); bot yeni tahmin vermiyor.")
            elif guvenli:
                k_, metin, p, kural = canli_model.secenekler(guvenli, 1)[0]
                satir.append(f"★ <b>Bot tahmini: {_h.escape(metin)}</b> · %{p * 100:.0f} · "
                             f"≈ {oran_yazi(tahmini_oran(p))}")
                takibe_al(durum, mac, c["dk"], c["ev"], c["dep"], k_, metin, p, kural, simdi())
            else:
                satir.append("Bot bu maçta %60 üstü güvenli bir seçenek bulamadı.")
        else:
            neden.append("Bu maç için model verisi yok (sabah analizinde değil, canlı oran alınamadı); "
                         "sadece sohbet özeti veriliyor")
        if tercih:
            satir.append("\n🗣 <b>Sohbetin tercihleri</b>")
            for anahtar, v in sorted(tercih.items(), key=lambda x: -len(x[1]["kim"]))[:4]:
                n_k = len(v["kim"])
                if mu is not None:
                    p_, ad_ = sohbet.ihtimal(anahtar, lh, la, c["ev"], c["dep"])
                    takim = mac["ev"] if (len(anahtar) > 1 and anahtar[1] == "ev") else mac["dep"]
                    ad_ = ad_.format(takim)
                    if p_ >= 0.995:
                        satir.append(f"• {_h.escape(ad_)} — {n_k} kişi · ✔️ zaten gerçekleşti")
                        continue
                    if p_ <= 0.005:
                        satir.append(f"• {_h.escape(ad_)} — {n_k} kişi · ✖️ artık mümkün değil")
                        continue
                    yorum = ("✅ model de destekliyor" if p_ >= 0.60 else
                             "🟡 yarı yarıya" if p_ >= 0.40 else "❌ model zayıf görüyor")
                    satir.append(f"• {_h.escape(ad_)} — {n_k} kişi · model %{p_ * 100:.0f} "
                                 f"(≈ {oran_yazi(tahmini_oran(p_))}) {yorum}")
                else:
                    satir.append(f"• “{_h.escape(v['ornek'])}” — {n_k} kişi")
        else:
            satir.append("\n🗣 Sohbette bu maç için net bir bahis tercihi yazılmadı.")
        if any(olay_say.values()):
            neden.append("sohbette geçen olay sözleri: " +
                         ", ".join(f"{k} {v}" for k, v in olay_say.items() if v))
        orn = [m for m in mm if not sohbet.spam_mi(m["metin"])][-3:]
        if orn:
            neden.append("son yorumlar: " + " | ".join(f"“{_h.escape(m['metin'][:45])}”" for m in orn))
        telegram.mesaj(bas + "\n".join(satir) + "\n\n📝 <b>Neden?</b>\n" +
                       "\n".join(f"• {x}" for x in neden) +
                       "\n\n<i>Sohbet tercihi kalabalığın görüşüdür, isabet garantisi yok; bot tahmini "
                       "takibe alındı, sonucu maç bitince gelir. 18+ · YEDAM 115</i>",
                       butonlar=[("📊 Canlı durum", f"d:{mac['id']}")] if es else None)
    durum_kaydet(datetime.now(TR).date().isoformat(), durum)
    git_kaydet(f"Sohbet tahmini {datetime.now(TR).date().isoformat()}")



def ortalama_komutu(metin=""):
    """/ortalama: Polymarket + ClubElo ortalaması ile Analizlia'yı karşılaştır, ortak tahmin ve kupon.
    /ortalama basketbol: NBA/Euroleague için Analizlia ⊕ Polymarket."""
    import konsensus
    if "basket" in metin.lower():
        return ortalama_basket_komutu()
    telegram.mesaj("⏳ Tahmin siteleri taranıyor (Polymarket, ClubElo)…")
    try:
        sonuclar, bilgi = konsensus.gunun_ortalamasi()
    except Exception as e:
        print("ortalama hatası:", e, file=sys.stderr)
        telegram.mesaj("Tahmin sitelerinden veri alınamadı, biraz sonra tekrar dene.")
        return
    if not sonuclar:
        telegram.mesaj(f"⚖️ {bilgi}")
        return
    parcalar = konsensus.mesajlar(sonuclar, TR)
    for i, metin in enumerate(parcalar):
        bas = ("⚖️ <b>ORTALAMA TAHMİN</b> · Analizlia + tahmin siteleri\n"
               f"<i>{bilgi} Sayılar yüzde ihtimal.</i>\n\n") if i == 0 else ""
        telegram.mesaj(bas + metin)
    kmaclar = konsensus.kupon_maclari(sonuclar)
    kuponlar = kupon.olustur(kmaclar, boyutlar=(2, 3))
    if kuponlar:
        telegram.gorsel(kart.kuponlar(kuponlar, kmaclar, baslik="ORTALAMA KUPONLARI"),
                        "🎟 <b>Ortalama kuponları</b>: her maçta kaynakların ortak tahmini kullanıldı.\n"
                        "📝 Nasıl hesaplandı: Polymarket (tahmin piyasası, likit maçlarda) ve ClubElo "
                        "(Elo puanı) birleştirilip 'siteler' ortalaması çıkarıldı; bu, Analizlia'yla "
                        "%55/%45 ağırlıkla log-odds yöntemiyle birleştirildi.\n"
                        "<i>Analizlia'nın maç sonucu ihtimalleri de bahis oranlarından geldiği için "
                        "Polymarket genelde ona çok yakın çıkar; asıl farklı görüş ClubElo'dan gelir. "
                        "Oranlar tahminidir, bahis tavsiyesi değildir. 18+ · YEDAM 115</i>")
    git_kaydet(f"Ortalama tahmin {datetime.now(TR).date().isoformat()}")



def ortalama_basket_komutu():
    import konsensus
    telegram.mesaj("⏳ Basketbol: Analizlia ve Polymarket karşılaştırılıyor…")
    try:
        sonuclar, bilgi = konsensus.basket_ortalamasi(spor_verisi("basketbol", sessiz=True))
    except Exception as e:
        print("basketbol ortalama hatası:", e, file=sys.stderr)
        telegram.mesaj("Basketbol verisi alınamadı, biraz sonra tekrar dene.")
        return
    if not sonuclar:
        telegram.mesaj(f"🏀 {bilgi}")
        return
    for i, metin in enumerate(konsensus.mesajlar_basket(sonuclar, TR)):
        bas = ("🏀 <b>BASKETBOL · ORTALAMA TAHMİN</b>\n"
               f"<i>{bilgi} Sayılar yüzde ihtimal; toplam sütunu Analizlia'nın çizgisi için.</i>\n\n") if i == 0 else ""
        telegram.mesaj(bas + metin)
    km = konsensus.kupon_maclari_basket(sonuclar)
    if len(km) >= 2:
        kuponlar = kupon.olustur(km, boyutlar=(2, 3))
        if kuponlar:
            telegram.gorsel(kart.kuponlar(kuponlar, km, baslik="BASKETBOL · ORTALAMA KUPONLARI"),
                            "🎟 Basketbol ortalama kuponları (Analizlia %55 + Polymarket %45).\n"
                            "<i>Tahmindir, bahis tavsiyesi değildir. 18+ · YEDAM 115</i>")


def yorumlar_basket(maclar):
    import html as _h
    import konsensus
    import sosyal
    telegram.mesaj(f"⏳ {len(maclar)} basketbol maçı için YouTube yorumları ve Polymarket taranıyor…")
    try:
        poly = konsensus.polymarket_basket([m.get("lig_kodu") for m in maclar])
    except Exception:
        poly = []

    def y(p):
        return "  –" if p is None else f"{p * 100:3.0f}"
    for m in maclar:
        k = konsensus.analiz_et_basket(m, poly)
        cizgi = (k or {}).get("cizgi") or m.get("toplam_cizgi") or m.get("toplam_ort")
        if not k:
            import basketbol
            sig = basketbol.LIG.get(m.get("lig_kodu"), ("", 12, 17))[2]
            a_ust = konsensus._norm_ust(cizgi, m["toplam_ort"], sig) if cizgi else None
            k = {"analizlia": {"ev": m["p_ev"], "ust": a_ust}, "polymarket": None,
                 "ortak": {"ev": m["p_ev"], "ust": a_ust}}
        t = sosyal.taraftar_basket(m["ev"], m["dep"], zaman(m["baslama"]), cizgi)
        c = str(cizgi).replace(".", ",")
        tablo = [f"Kaynak      Ev  Dep  {c} Üst"]
        for ad, d in (("Analizlia", k["analizlia"]), ("Polymarket", k.get("polymarket")), ("Ortalama", k["ortak"]),
                      ("Taraftar", {"ev": t["ev"], "ust": t["ust"]})):
            if not d:
                continue
            tablo.append(f"{ad:<10} {y(d['ev'])} {y(None if d['ev'] is None else 1 - d['ev'])}   {y(d.get('ust'))}")
        saat = zaman(m["baslama"]).astimezone(TR)
        satir = [f"🏀💬 <b>TARAFTAR YORUMLARI</b> · {_h.escape(m['ev'])} – {_h.escape(m['dep'])} · {saat:%H:%M}",
                 "<pre>" + _h.escape("\n".join(tablo)) + "</pre>",
                 f"Taranan yorum: {t['yorum_sayisi']} · tahmin içeren: kazanan {t['n_kazanan']}, toplam {t['n_ust']} kişi"]
        if t["ort_skor"]:
            a_, b_ = t["ort_skor"]
            satir.append(f"🎯 Taraftarın ortalama skor tahmini ({t['n_skor']} kişi): "
                         f"{_h.escape(m['ev'])} {a_:.0f} – {b_:.0f} {_h.escape(m['dep'])} (toplam {a_ + b_:.0f})")
        if t["ev"] is not None:
            o = k["ortak"]["ev"]
            fav_t, fav_o = t["ev"] >= 0.5, o >= 0.5
            ad_t = m["ev"] if fav_t else m["dep"]
            if fav_t == fav_o:
                satir.append(f"✅ Taraftar da {_h.escape(ad_t)} diyor (taraftar %{max(t['ev'], 1 - t['ev']) * 100:.0f}, "
                             f"ortalama %{max(o, 1 - o) * 100:.0f}).")
            else:
                satir.append(f"⚠️ Taraftar {_h.escape(ad_t)} diyor, ortalama diğer takımı favori görüyor. "
                             "Taraftar görüşü yanlı olabilir.")
        else:
            satir.append("Kazanan tahmini için yeterli yorum yok (en az 5 kişi gerekiyor).")
        if t["kaynaklar"]:
            satir.append("📺 " + " | ".join(_h.escape(x[:60]) for x in t["kaynaklar"][:3]))
        if t["ornek"]:
            satir.append("🗨 " + " | ".join(f"“{_h.escape(x)}”" for x in t["ornek"][:3]))
        if t["hatalar"]:
            satir.append("<i>Uyarı: " + _h.escape("; ".join(t["hatalar"])) + "</i>")
        satir.append("<i>Taraftar satırı ortalamaya katılmaz; yalnızca karşılaştırma içindir. 18+</i>")
        telegram.mesaj("\n".join(satir))


def video_analiz_komutu(metin):
    """/videoanaliz [takım|basketbol]: maçın analiz videolarını Gemini'ye izletip tahminleri botla karşılaştır."""
    import html as _h
    import konsensus
    import sosyal
    import video
    eksik = video.hazir_mi()
    if eksik:
        ad = {"youtube": "<code>YOUTUBE_API_KEY</code>", "gemini": "<code>GEMINI_API_KEY</code>"}
        telegram.mesaj("🔑 Eksik anahtar: " + ", ".join(ad[e] for e in eksik) + "\n"
                       "Gemini anahtarı: aistudio.google.com → Get API key → Create API key (ücretsiz). "
                       "GitHub → analizlia → Settings → Secrets and variables → Actions → New repository secret "
                       "ile ekle, sonra /yenidenbaslat yaz.")
        return
    arg = " ".join(metin.split()[1:]).strip()
    simd = simdi()
    gun = datetime.now(TR).date().isoformat()
    futbol, basket = [], []
    yol = os.path.join(KAYIT, f"{gun}.json")
    if os.path.exists(yol):
        with open(yol, encoding="utf-8") as fh:
            futbol = [m for m in json.load(fh).get("tum", []) if m.get("spor", "futbol") == "futbol"
                      and m.get("p") and zaman(m["baslama"]) > simd - timedelta(hours=1)]
    if arg.lower().startswith("basket") or (arg and not any(
            sosyal._gecer(arg, m["ev"] + " " + m["dep"]) or max(sonuc.benzerlik(arg, m["ev"]), sonuc.benzerlik(arg, m["dep"])) >= 0.7
            for m in futbol)):
        basket = [m for m in spor_verisi("basketbol", sessiz=True) if m.get("p_ev") is not None
                  and zaman(m["baslama"]) > simd - timedelta(hours=1)]
    if arg.lower().startswith("basket"):
        hedef = [("basketbol", m) for m in sorted(basket, key=lambda m: m["baslama"])[:3]]
    elif arg:
        uy = lambda m: (sosyal._gecer(arg, m["ev"] + " " + m["dep"]) or sosyal._bahsediyor(m["ev"], arg)
                        or sosyal._bahsediyor(m["dep"], arg)
                        or max(sonuc.benzerlik(arg, m["ev"]), sonuc.benzerlik(arg, m["dep"])) >= 0.7)
        hedef = [("futbol", m) for m in futbol if uy(m)][:2] + [("basketbol", m) for m in basket if uy(m)][:2]
    else:
        hedef = [("futbol", m) for m in futbol if m.get("lig_kodu") in kupon.KUPON_LIGLERI][:3]
    if not hedef:
        telegram.mesaj("Video analizi için uygun maç bulunamadı" +
                       (" (bugünün futbol analizi henüz yok)." if not futbol and not arg else ".") +
                       "\nÖrnek: /videoanaliz galatasaray · /videoanaliz basketbol")
        return
    telegram.mesaj(f"🎬 {len(hedef)} maç için analiz videoları bulunuyor ve Gemini'ye izletiliyor… "
                   "(maç başına 1-2 dk sürebilir)")
    try:
        poly = konsensus.polymarket([m.get("lig_kodu") for s_, m in hedef if s_ == "futbol"])
        elo = konsensus.clubelo() if any(s_ == "futbol" for s_, _ in hedef) else []
        poly_b = konsensus.polymarket_basket([m.get("lig_kodu") for s_, m in hedef if s_ == "basketbol"])
    except Exception:
        poly, elo, poly_b = [], [], []
    kayit = []
    for spor, m in hedef:
        bas = zaman(m["baslama"])
        try:
            vids = video.videolari_bul(m["ev"], m["dep"], bas, spor)
        except Exception as e:
            telegram.mesaj(f"YouTube araması başarısız: {_h.escape(str(e)[:120])}")
            return
        saat = bas.astimezone(TR)
        simge = "🏀" if spor == "basketbol" else "⚽"
        if not vids:
            telegram.mesaj(f"{simge} {_h.escape(m['ev'])} – {_h.escape(m['dep'])}: son 3 günde 25 dk'dan kısa "
                           "analiz videosu bulunamadı.")
            continue
        # botun ihtimalleri
        if spor == "futbol":
            k = konsensus.analiz_et(m, poly, elo)
            ort = k["ortak"] if k else {"p": m["p"], "ust": m.get("pazarlar", {}).get("2,5 Üst"),
                                        "kg": m.get("pazarlar", {}).get("KG Var")}
            bot_sec = (k or {}).get("ortak_tahmin") or {"metin": m.get("secim_metin") or m.get("secim"),
                                                       "p": m.get("ihtimal")}
            ihtimal = lambda t: video.futbol_ihtimal(t, ort, m["ev"], m["dep"])
            cizgi = None
        else:
            import basketbol
            k = konsensus.analiz_et_basket(m, poly_b)
            sig = basketbol.LIG.get(m.get("lig_kodu"), ("", 12, 17))[2]
            cizgi = m.get("toplam_cizgi") or m.get("toplam_ort")
            p_ev = k["ortak"]["ev"] if k else m["p_ev"]
            bot_sec = (k or {}).get("ortak_tahmin") or {"metin": m.get("secim_metin"), "p": m.get("ihtimal")}
            ihtimal = lambda t: video.basket_ihtimal(t, m["ev"], m["dep"], p_ev, m["toplam_ort"], sig, cizgi)
        for v in vids:
            r = video.izle(v["url"], m["ev"], m["dep"], spor, cizgi)
            satir = [f"🎬 {simge} <b>{_h.escape(m['ev'])} – {_h.escape(m['dep'])}</b> · {saat:%H:%M}",
                     f"📺 <a href=\"{v['url']}\">{_h.escape(v['baslik'][:80])}</a> · {_h.escape(v['kanal'])} · "
                     f"{v['sure_dk']:.0f} dk"]
            if r.get("hata"):
                satir.append(f"⚠️ Video izlenemedi: {_h.escape(r['hata'])}")
                telegram.mesaj("\n".join(satir))
                if "kota" in r["hata"]:
                    return
                continue
            if r.get("mac_ile_ilgili") is False:
                satir.append("<i>Gemini bu videonun bu maçla ilgili olmadığını söyledi, atlandı.</i>")
                telegram.mesaj("\n".join(satir))
                continue
            if r.get("ozet"):
                satir.append(f"📝 <b>Özet:</b> {_h.escape(str(r['ozet'])[:500])}")
            bilgiler = [str(x) for x in (r.get("onemli_bilgiler") or []) if x][:5]
            if bilgiler:
                satir.append("ℹ️ " + " · ".join(_h.escape(x[:90]) for x in bilgiler))
            tahminler = [t for t in (r.get("videodaki_tahminler") or []) if isinstance(t, dict)]
            kayit_t = []
            if tahminler:
                satir.append("\n🎙 <b>Videodaki tahminler → bot karşılaştırması</b>")
                for t in tahminler[:5]:
                    ad, p = ihtimal(t)
                    zm = f" ({_h.escape(str(t.get('zaman')))})" if t.get("zaman") else ""
                    satir.append(f"• <b>{_h.escape(ad)}</b>{zm} · video güveni: {_h.escape(str(t.get('guven', '?')))} · "
                                 + (f"bot %{p * 100:.0f} " if p is not None else "") + video.yorumla(p))
                    if t.get("gerekce"):
                        satir.append(f"   <i>{_h.escape(str(t['gerekce'])[:160])}</i>")
                    kayit_t.append({"metin": ad, "p_bot": p, "guven": t.get("guven"), "kaynak": "video"})
            else:
                u = r.get("uretilen_tahmin")
                if isinstance(u, dict) and u.get("pazar"):
                    ad, p = ihtimal(u)
                    satir.append("\n🤖 <b>Videoda net tahmin yok</b>; videodaki analize göre üretilen tahmin:")
                    satir.append(f"• <b>{_h.escape(ad)}</b> · " + (f"bot %{p * 100:.0f} " if p is not None else "")
                                 + video.yorumla(p))
                    if u.get("gerekce"):
                        satir.append(f"   <i>{_h.escape(str(u['gerekce'])[:200])}</i>")
                    kayit_t.append({"metin": ad, "p_bot": p, "kaynak": "uretilen"})
                else:
                    satir.append("Videoda tahmin yok ve analizden net bir tahmin çıkmadı.")
            if bot_sec and bot_sec.get("metin"):
                satir.append(f"\n★ <b>Botun tahmini:</b> {_h.escape(str(bot_sec['metin']))}"
                             + (f" · %{bot_sec['p'] * 100:.0f}" if bot_sec.get("p") else ""))
            uyum = [x for x in kayit_t if x["p_bot"] is not None]
            if uyum:
                ort_p = sum(x["p_bot"] for x in uyum) / len(uyum)
                satir.append("⚖️ Sonuç: " + ("video ve bot büyük ölçüde aynı görüşte." if ort_p >= 0.6 else
                                             "video ile bot kısmen ayrışıyor." if ort_p >= 0.45 else
                                             "video, botun zayıf gördüğü tarafa oynuyor; dikkatli ol."))
            satir.append("<i>Video yorumu kişisel görüştür; bahis tavsiyesi değildir. 18+</i>")
            telegram.mesaj("\n".join(satir))
            kayit.append({"mac_id": m["id"], "spor": spor, "ev": m["ev"], "dep": m["dep"], "baslama": m["baslama"],
                          "video_id": v["id"], "kanal": v["kanal"], "baslik": v["baslik"],
                          "tahminler": kayit_t, "bilgiler": bilgiler, "model": r.get("model")})
    if kayit:
        video.kaydet(gun, kayit)
        git_kaydet(f"Video analizi {gun}")



def _bugunun_maclari():
    """Bugünün analiz edilmiş futbol maçları + (varsa, oran harcamadan) basketbol maçları."""
    simd = simdi()
    gun = datetime.now(TR).date().isoformat()
    out = []
    yol = os.path.join(KAYIT, f"{gun}.json")
    if os.path.exists(yol):
        with open(yol, encoding="utf-8") as fh:
            out += [m for m in json.load(fh).get("tum", []) if m.get("spor", "futbol") == "futbol"
                    and m.get("p") and zaman(m["baslama"]) > simd - timedelta(hours=2)]
    try:
        with open(komut_yolu(gun), encoding="utf-8") as fh:
            out += [m for m in json.load(fh).get("tum", []) if m.get("spor") == "basketbol"
                    and m.get("p_ev") is not None and zaman(m["baslama"]) > simd - timedelta(hours=2)]
    except (FileNotFoundError, ValueError):
        pass
    return out


def _mac_bul(yazi, maclar):
    import sosyal
    parca = re.split(r"\s+(?:–|-|vs\.?|v)\s+", yazi or "", maxsplit=1)
    if len(parca) == 2:
        a, b = parca
        for m in maclar:
            if (min(sonuc.benzerlik(a, m["ev"]), sonuc.benzerlik(b, m["dep"])) >= 0.6 or
                    (sosyal._bahsediyor(m["ev"], a) and sosyal._bahsediyor(m["dep"], b))):
                return m
    for m in maclar:
        if sosyal._bahsediyor(m["ev"], yazi or "") and sosyal._bahsediyor(m["dep"], yazi or ""):
            return m
    return None


def insta_komutu(metin):
    """/insta ekle|sil|liste <kullanıcı> · /insta [takım]: takip edilen sayfaların tahminleri vs bot."""
    import html as _h
    import insta
    import video
    p = metin.split()
    alt = p[1].lower() if len(p) > 1 else ""
    if alt in ("ekle", "takip", "add"):
        if len(p) < 3:
            telegram.mesaj("Örnek: /insta ekle sayfaadi  (birden fazla: /insta ekle sayfa1 sayfa2)")
            return
        liste, eklenen, sorun = insta.takip_listesi(), [], []
        for x in p[2:]:
            k = insta.kullanici_adi(x)
            if not k:
                sorun.append(f"{x}: geçersiz kullanıcı adı")
                continue
            if insta.TOKEN:
                try:
                    bd = insta.sayfa_var_mi(k)
                    if not bd:
                        sorun.append(f"@{k}: bulunamadı")
                        continue
                except insta.InstaHata as e:
                    sorun.append(f"@{k}: {e}")
                    continue
            liste.append(k)
            eklenen.append(k)
        insta.takip_yaz(liste)
        git_kaydet("Instagram takip listesi")
        telegram.mesaj((("✅ Takibe alındı: " + ", ".join("@" + _h.escape(k) for k in eklenen)) if eklenen else "")
                       + ("\n⚠️ " + "\n⚠️ ".join(_h.escape(x) for x in sorun) if sorun else "")
                       + ("" if insta.TOKEN else "\n<i>Instagram anahtarı henüz yok; sayfa varlığı kontrol edilmedi.</i>"))
        return
    if alt in ("sil", "cikar", "çıkar", "kaldir", "kaldır"):
        sil = {insta.kullanici_adi(x) for x in p[2:]}
        liste = [k for k in insta.takip_listesi() if k not in sil]
        insta.takip_yaz(liste)
        git_kaydet("Instagram takip listesi")
        telegram.mesaj("🗑 Takipten çıkarıldı. Kalan: " + (", ".join("@" + _h.escape(k) for k in liste) or "yok"))
        return
    if alt in ("liste", "list", "takiptekiler"):
        liste = insta.takip_listesi()
        telegram.mesaj("📋 Takip edilen sayfalar:\n" + ("\n".join("• @" + _h.escape(k) for k in liste) if liste
                       else "Henüz yok. /insta ekle sayfaadi") )
        return
    # tahmin taraması
    eksik = [ad for ad, var in (("META_IG_TOKEN", bool(insta.TOKEN)), ("GEMINI_API_KEY", bool(video.GEMINI_ANAHTAR))) if not var]
    if eksik:
        telegram.mesaj("🔑 Eksik anahtar: " + ", ".join(f"<code>{x}</code>" for x in eksik) +
                       "\nKurulum adımları için Claude'a sor; anahtarı GitHub Secrets'a ekleyip /yenidenbaslat yaz.")
        return
    liste = insta.takip_listesi()
    if not liste:
        telegram.mesaj("Takip edilen sayfa yok. Örnek: /insta ekle sayfaadi")
        return
    maclar = _bugunun_maclari()
    if not maclar:
        telegram.mesaj("Bugünün analiz edilmiş maçı yok (sabah analizi 09:30'da; basketbol için önce /basketbol).")
        return
    filtre = " ".join(p[1:]).strip()
    gun = datetime.now(TR).date().isoformat()
    okunmus = insta.okunmus_gonderiler(gun)
    telegram.mesaj(f"📸 {len(liste)} sayfanın son 36 saatteki gönderileri okunuyor…")
    yeni_kayit, mac_tahmin, eslesmeyen, hatalar, okunan = [], {}, [], [], 0
    YENI_SINIR = 25
    for kadi in liste:
        try:
            gonderiler = insta.sayfa_gonderileri(kadi)
        except insta.InstaHata as e:
            hatalar.append(f"@{kadi}: {e}")
            if "süresi dolmuş" in str(e) or "sınırı" in str(e):
                break
            continue
        for g in gonderiler:
            if g["id"] in okunmus:
                r = okunmus[g["id"]]["sonuc"]
            elif okunan < YENI_SINIR:
                r = insta.gonderiyi_oku(g, maclar)
                okunan += 1
                if r.get("hata"):
                    hatalar.append(f"@{kadi}: {r['hata']}")
                    if "kota" in r["hata"]:
                        break
                    continue
                yeni_kayit.append({"gonderi_id": g["id"], "sayfa": kadi, "link": g.get("permalink"),
                                   "zaman": g["zaman"].isoformat(), "sonuc": r})
            else:
                continue
            for t in (r.get("tahminler") or []):
                if not isinstance(t, dict):
                    continue
                m = _mac_bul(t.get("mac"), maclar)
                if not m:
                    eslesmeyen.append((kadi, t))
                    continue
                mac_tahmin.setdefault(m["id"], (m, []))[1].append((kadi, t, g.get("permalink"), r.get("yorum_ozeti")))
    if yeni_kayit:
        insta.kaydet(gun, yeni_kayit)
        git_kaydet(f"Instagram tahminleri {gun}")
    import basketbol
    secili = [(m, ts) for m, ts in mac_tahmin.values()
              if not filtre or sonuc.benzerlik(filtre, m["ev"]) >= 0.7 or sonuc.benzerlik(filtre, m["dep"]) >= 0.7]
    secili.sort(key=lambda x: (-len(x[1]), x[0]["baslama"]))
    if not secili:
        telegram.mesaj("Takip edilen sayfalarda bugünün maçları için tahmin bulunamadı."
                       + ("\n⚠️ " + "\n⚠️ ".join(_h.escape(h) for h in hatalar[:5]) if hatalar else ""))
        return
    for m, ts in secili[:10]:
        saat = zaman(m["baslama"]).astimezone(TR)
        basket_mi = m.get("spor") == "basketbol"
        satir = [f"📸 {'🏀' if basket_mi else '⚽'} <b>{_h.escape(m['ev'])} – {_h.escape(m['dep'])}</b> · {saat:%H:%M} · "
                 f"{len(ts)} tahmin, {len({k for k, *_ in ts})} sayfa"]
        sayim = {}
        for kadi, t, link, ozet in ts[:8]:
            if basket_mi:
                sig = basketbol.LIG.get(m.get("lig_kodu"), ("", 12, 17))[2]
                ad, pb = video.basket_ihtimal(t, m["ev"], m["dep"], m["p_ev"], m["toplam_ort"], sig,
                                              m.get("toplam_cizgi"))
            else:
                ort = {"p": m["p"], "ust": m.get("pazarlar", {}).get("2,5 Üst"), "kg": m.get("pazarlar", {}).get("KG Var")}
                ad, pb = video.futbol_ihtimal(t, ort, m["ev"], m["dep"])
            sayim[ad] = sayim.get(ad, 0) + 1
            oran = f" · oran {t['oran']}" if t.get("oran") else ""
            satir.append(f"• <a href=\"{link}\">@{_h.escape(kadi)}</a>: <b>{_h.escape(ad)}</b>{_h.escape(oran)} → "
                         + (f"bot %{pb * 100:.0f} " if pb is not None else "") + video.yorumla(pb))
            if t.get("gerekce"):
                satir.append(f"   <i>{_h.escape(str(t['gerekce'])[:140])}</i>")
        ortak = [f"{a} ({n} sayfa)" for a, n in sorted(sayim.items(), key=lambda x: -x[1]) if n >= 2]
        if ortak:
            satir.append("👥 Sayfaların ortak görüşü: " + _h.escape(", ".join(ortak)))
        bs = m.get("secim_metin") or m.get("secim")
        if bs:
            satir.append(f"★ <b>Botun tahmini:</b> {_h.escape(str(bs))}" +
                         (f" · %{m['ihtimal'] * 100:.0f}" if m.get("ihtimal") else ""))
        satir.append("<i>Sayfa tahminleri kişisel görüştür; bahis tavsiyesi değildir. 18+</i>")
        telegram.mesaj("\n".join(satir))
    if eslesmeyen:
        telegram.mesaj(f"ℹ️ Bugünün analizinde olmayan maçlar için {len(eslesmeyen)} tahmin daha vardı "
                       f"(ör. {_h.escape(str(eslesmeyen[0][1].get('mac'))[:50])}).")
    if hatalar:
        telegram.mesaj("⚠️ " + "\n⚠️ ".join(_h.escape(h) for h in hatalar[:5]))



def _insta_tahminleri(maclar):
    """Takip edilen Instagram sayfalarından bugünün maçlarına ait tahminler: {mac_id: [(sayfa, tahmin)]}."""
    import insta
    import video
    if not (insta.TOKEN and video.GEMINI_ANAHTAR and insta.takip_listesi()):
        return {}, None
    gun = datetime.now(TR).date().isoformat()
    okunmus, yeni, out, hata, okunan = insta.okunmus_gonderiler(gun), [], {}, None, 0
    for kadi in insta.takip_listesi():
        try:
            gonderiler = insta.sayfa_gonderileri(kadi)
        except insta.InstaHata as e:
            hata = str(e)
            if "süresi dolmuş" in hata or "sınırı" in hata:
                break
            continue
        for g in gonderiler:
            if g["id"] in okunmus:
                r = okunmus[g["id"]]["sonuc"]
            elif okunan < 20:
                r = insta.gonderiyi_oku(g, maclar)
                okunan += 1
                if r.get("hata"):
                    hata = r["hata"]
                    continue
                yeni.append({"gonderi_id": g["id"], "sayfa": kadi, "link": g.get("permalink"),
                             "zaman": g["zaman"].isoformat(), "sonuc": r})
            else:
                continue
            for t in r.get("tahminler") or []:
                if isinstance(t, dict):
                    m = _mac_bul(t.get("mac"), maclar)
                    if m:
                        out.setdefault(m["id"], []).append((kadi, t))
    if yeni:
        insta.kaydet(gun, yeni)
    return out, hata


def hepsi_komutu(metin):
    """/hepsi [takım|basketbol|hokey|tenis]: bot + siteler + video + Instagram + YouTube yorum + sohbet -> tek ortalama."""
    import html as _h
    import basketbol
    import hepsi as H
    import insta
    import konsensus
    import sosyal
    import video
    arg = " ".join(metin.split()[1:]).strip()
    simd = simdi()
    tum = _bugunun_maclari()
    futbol = [m for m in tum if m.get("spor", "futbol") == "futbol" and zaman(m["baslama"]) > simd - timedelta(hours=1)]
    _uy0 = lambda m: (sosyal._gecer(arg, m["ev"] + " " + m["dep"]) or sosyal._bahsediyor(m["ev"], arg)
                      or sosyal._bahsediyor(m["dep"], arg)
                      or max(sonuc.benzerlik(arg, m["ev"]), sonuc.benzerlik(arg, m["dep"])) >= 0.7)
    # diğer sporların oranları yalnızca istenirse ya da takım futbolda yoksa çekilir (oran hakkı harcanmasın)
    al = arg.lower()
    istenen = ("masatenisi" if al.replace(" ", "").startswith(("masatenis", "pingpong")) or al in ("tt", "masa")
               else "basketbol" if al.startswith("basket") else "hokey" if al.startswith(("hokey", "buz", "nhl"))
               else "tenis" if al.startswith("tenis") else None)
    sira = [istenen] if istenen else (["basketbol", "hokey", "tenis"] if arg and not any(_uy0(m) for m in tum) else [])
    tt_hata = None
    if istenen == "masatenisi":
        import masatenisi
        try:
            tum += masatenisi.maclar(adet=2)
        except Exception as e:
            tt_hata = str(e)[:150]
        sira = []
    for sp in sira:
        try:
            tum += [m for m in spor_verisi(sp, sessiz=True) if m["id"] not in {x["id"] for x in tum}
                    and (m.get("p_ev") is not None or (m.get("p") and len(m["p"]) == 2))]
        except Exception as e:
            print("hepsi", sp, "verisi:", e, file=sys.stderr)
        if not istenen and any(_uy0(m) for m in tum):
            break
    diger = [m for m in tum if m.get("spor") in ("basketbol", "hokey", "tenis", "masatenisi")
             and zaman(m["baslama"]) > simd - timedelta(hours=1)]
    if istenen:
        hedef = sorted([m for m in diger if m["spor"] == istenen], key=lambda m: m["baslama"])[:2]
    elif arg:
        hedef = ([m for m in futbol if _uy0(m)] + [m for m in diger if _uy0(m)])[:2]
    else:
        hedef = [m for m in futbol if m.get("lig_kodu") in kupon.KUPON_LIGLERI][:3]
    if not hedef:
        telegram.mesaj("Uygun maç bulunamadı" + ("" if futbol or istenen else " (bugünün futbol analizi henüz yok, 09:30'da gelir)")
                       + ((f" (masa tenisi: {tt_hata})" if tt_hata else " (önümüzdeki 12 saatte oranı açılmış masa tenisi maçı yok)")
                          if istenen == "masatenisi" else
                          " (bu sporda önümüzdeki 24 saatte maç yok; tenis sezonu Aralık'ta tatilde olabilir)" if istenen else "")
                       + ".\nÖrnek: /hepsi galatasaray · /hepsi basketbol · /hepsi hokey · /hepsi tenis · /hepsi masa tenisi")
        return
    yt, gem = bool(sosyal.YT_ANAHTAR), bool(video.GEMINI_ANAHTAR)
    eksikler = ([] if yt else ["YouTube yorum/video (YOUTUBE_API_KEY yok)"]) + \
               ([] if gem else ["video analizi (GEMINI_API_KEY yok)"]) + \
               ([] if insta.TOKEN else ["Instagram (kurulmadı)"])
    telegram.mesaj(f"🧩 {len(hedef)} maç için tüm kaynaklar taranıyor: bot, siteler, video, Instagram, "
                   f"YouTube yorumları, sohbet… (maç başına 1-3 dk)")
    try:
        poly = konsensus.polymarket([m.get("lig_kodu") for m in hedef if m.get("spor", "futbol") == "futbol"])
        elo = konsensus.clubelo() if any(m.get("spor", "futbol") == "futbol" for m in hedef) else []
        poly_b = konsensus.polymarket_basket([m.get("lig_kodu") for m in hedef if m.get("spor") in ("basketbol", "hokey", "tenis")])
    except Exception as e:
        print("hepsi site hatası:", e, file=sys.stderr)
        poly, elo, poly_b = [], [], []
    try:
        ig, ig_hata = _insta_tahminleri(tum)
    except Exception as e:
        ig, ig_hata = {}, str(e)[:100]
    try:
        import tgkanal
        tgt = tgkanal.tahminler(tum, _mac_bul)[0] if (video.GEMINI_ANAHTAR and tgkanal.takip_listesi()) else {}
    except Exception as e:
        print("hepsi telegram:", e, file=sys.stderr)
        tgt = {}
    kayit = []
    for m in hedef:
        spor = m.get("spor", "futbol")
        basket_mi = spor in ("basketbol", "hokey", "tenis", "masatenisi")   # iki sonuçlu yol (kazanan [+ toplam])
        ev, dep, bas = m["ev"], m["dep"], zaman(m["baslama"])
        kaynak, sayi, notlar = {}, {}, []
        # 1) bot
        if spor == "basketbol":
            sig = basketbol.LIG.get(m.get("lig_kodu"), ("", 12, 17))[2]
            cizgi = m.get("toplam_cizgi") or m.get("toplam_ort")
            bot = {"ev": m["p_ev"], "ust": konsensus._norm_ust(cizgi, m["toplam_ort"], sig) if cizgi else None}
        elif basket_mi:      # hokey / tenis / masa tenisi: yalnızca kazanan
            cizgi = None
            bot = {"ev": m["p"][0], "ust": None}
        else:
            cizgi = None
            pz = m.get("pazarlar", {})
            bot = {"p": m["p"], "ust": pz.get("2,5 Üst"), "kg": pz.get("KG Var")}
        kaynak["analizlia"] = bot
        # 2) siteler
        try:
            if spor == "basketbol":
                k = konsensus.analiz_et_basket(m, poly_b)
                if k:
                    kaynak["siteler"] = {"ev": k["polymarket"]["ev"], "ust": k["polymarket"]["ust"]}
            elif basket_mi:
                pe = konsensus.iki_eslestir(m, poly_b)
                if pe is not None:
                    kaynak["siteler"] = {"ev": pe, "ust": None}
            else:
                k = konsensus.analiz_et(m, poly, elo)
                if k:
                    kaynak["siteler"] = k["dis"]
        except Exception as e:
            print("hepsi siteler:", e, file=sys.stderr)
        # 3) video (Gemini)
        if yt and gem and spor != "masatenisi":
            try:
                o = H.Oylar()
                for v in video.videolari_bul(ev, dep, bas, spor):
                    r = video.izle(v["url"], ev, dep, spor, cizgi)
                    if r.get("hata"):
                        notlar.append(f"video: {r['hata']}")
                        if "kota" in r["hata"]:
                            gem = False
                            break
                        continue
                    if r.get("mac_ile_ilgili") is False:
                        continue
                    tl = [t for t in (r.get("videodaki_tahminler") or []) if isinstance(t, dict)]
                    if not tl and isinstance(r.get("uretilen_tahmin"), dict):
                        tl = [dict(r["uretilen_tahmin"], guven="dusuk")]
                    for t in tl:
                        w = H.GUVEN_AGIRLIK.get(str(t.get("guven", "orta")).lower(), 0.7)
                        (H.basket_tahmin_ekle(o, t, ev, dep, cizgi, w) if basket_mi else H.futbol_tahmin_ekle(o, t, w))
                    if r.get("ozet"):
                        notlar.append(f"🎬 {v['kanal']}: {str(r['ozet'])[:220]}")
                    for b in (r.get("onemli_bilgiler") or [])[:3]:
                        notlar.append(f"ℹ️ {str(b)[:100]}")
                if not o.bos_mu():
                    kaynak["video"] = H.basket_oy_ihtimal(o, bot) if basket_mi else H.futbol_oy_ihtimal(o, bot)
                    sayi["video"] = o.n
            except Exception as e:
                notlar.append(f"video: {str(e)[:100]}")
        # 4) Instagram
        if ig.get(m["id"]):
            o = H.Oylar()
            for _, t in ig[m["id"]]:
                (H.basket_tahmin_ekle(o, t, ev, dep, cizgi) if basket_mi else H.futbol_tahmin_ekle(o, t))
            if not o.bos_mu():
                kaynak["insta"] = H.basket_oy_ihtimal(o, bot) if basket_mi else H.futbol_oy_ihtimal(o, bot)
                sayi["insta"] = len({k_ for k_, _ in ig[m["id"]]})
        # 4b) Telegram kanalları
        if tgt.get(m["id"]):
            o = H.Oylar()
            for _, t, _l in tgt[m["id"]]:
                (H.basket_tahmin_ekle(o, t, ev, dep, cizgi) if basket_mi else H.futbol_tahmin_ekle(o, t))
            if not o.bos_mu():
                kaynak["telegram"] = H.basket_oy_ihtimal(o, bot) if basket_mi else H.futbol_oy_ihtimal(o, bot)
                sayi["telegram"] = len({k_ for k_, _, _l in tgt[m["id"]]})
        # 5) YouTube yorumları
        if yt and spor != "masatenisi":
            try:
                if basket_mi:
                    t = (sosyal.taraftar_basket(ev, dep, bas, cizgi) if spor == "basketbol"
                         else sosyal.taraftar_iki(ev, dep, bas, spor))
                    if t["ev"] is not None or t["ust"] is not None:
                        kaynak["yorum"] = {"ev": t["ev"], "ust": t["ust"]}
                        sayi["yorum"] = t["n_kazanan"]
                else:
                    t = sosyal.taraftar_gorusu(ev, dep, bas)
                    if t["p"] or t["ust"] or t["kg"]:
                        kaynak["yorum"] = {"p": t["p"], "ust": t["ust"], "kg": t["kg"]}
                        sayi["yorum"] = t["n_sonuc"]
                    if t["en_cok_skor"]:
                        notlar.append("🎯 Yorumlarda en çok yazılan skor: " +
                                      ", ".join(f"{a}-{b} ({n})" for (a, b), n in t["en_cok_skor"][:2]))
            except Exception as e:
                notlar.append(f"yorum: {str(e)[:100]}")
        # 6) Chatango sohbeti (son 1 saat)
        if DINLEYICI is not None and not basket_mi:
            o = H.sohbet_oylari(DINLEYICI.mac_mesajlari(ev, dep, 3600), ev, dep)
            if not o.bos_mu():
                kaynak["sohbet"] = H.futbol_oy_ihtimal(o, bot)
                sayi["sohbet"] = o.n
        # birleştir ve gönder
        if basket_mi:
            genel, ortak, uyum = H.birlestir_basket(kaynak, ev, dep, cizgi)
            tablo = H.tablo_basket(kaynak, genel, sayi, cizgi)
        else:
            genel, ortak, uyum = H.birlestir_futbol(kaynak)
            tablo = H.tablo_futbol(kaynak, genel, sayi)
        saat = bas.astimezone(TR)
        satir = [f"🧩 {dict(futbol='⚽', basketbol='🏀', hokey='🏒', tenis='🎾', masatenisi='🏓').get(spor, '⚽')} <b>{_h.escape(ev)} – {_h.escape(dep)}</b> · {saat:%H:%M} · "
                 f"{_h.escape(str(m.get('lig', '')))}",
                 "<pre>" + _h.escape(tablo) + "</pre>"]
        if ortak:
            satir.append(f"🏆 <b>GENEL TAHMİN: {_h.escape(ortak['metin'])}</b> · %{ortak['p'] * 100:.0f}"
                         + (f" · {uyum[0]}/{uyum[1]} kaynak aynı yönde" if uyum and uyum[1] else ""))
        else:
            satir.append("🏆 Kaynakların ortalamasında %58'in üstünde net bir seçenek çıkmadı.")
        bs = m.get("secim_metin") or m.get("secim")
        if bs:
            satir.append(f"🤖 Botun kendi tahmini: {_h.escape(str(bs))}"
                         + (f" · %{m['ihtimal'] * 100:.0f}" if m.get("ihtimal") else "")
                         + (" ✅ genel tahminle aynı" if ortak and ortak["metin"] == bs else ""))
        if notlar:
            satir.append("\n" + "\n".join(_h.escape(x) for x in notlar[:7]))
        if spor == "masatenisi":
            satir.append(f"<i>🏓 Masa tenisinde Analizlia satırı {m.get('buro', '?')} bahis bürosunun marjı arındırılmış "
                         "ortalamasıdır (OddsPapi). Video ve YouTube yorumu bu sporda taranmaz.</i>")
        katilmayan = [x for x in ("siteler", "video", "insta", "telegram", "yorum", "sohbet") if x not in kaynak]
        if katilmayan:
            satir.append("<i>Bu maçta veri gelmeyen kaynaklar: " +
                         ", ".join(H.ETIKET[x] for x in katilmayan) + "</i>")
        satir.append(f"<i>Tüm kaynaklar eşit ağırlıklı ({len(kaynak)} kaynak, her biri %{100 / len(kaynak):.0f}). "
                     "Oy veren kaynaklar az oyla uca kaçmasın diye bota doğru yumuşatılır. "
                     "Bahis tavsiyesi değildir. 18+</i>")
        telegram.mesaj("\n".join(satir))
        kayit.append({"mac_id": m["id"], "ev": ev, "dep": dep, "spor": spor, "lig_kodu": m.get("lig_kodu"),
                      "bot_metin": m.get("secim_metin") or m.get("secim"),
                      "baslama": m["baslama"], "kaynaklar": kaynak, "genel": genel, "ortak": ortak})
    if eksikler or ig_hata:
        telegram.mesaj("ℹ️ Kullanılamayan kaynaklar: " + "; ".join(eksikler + ([f"Instagram: {ig_hata}"] if ig_hata else [])))
    gun = datetime.now(TR).date().isoformat()
    try:
        yol = os.path.join(KAYIT, f"hepsi_{gun}.json")
        eski = json.load(open(yol, encoding="utf-8")) if os.path.exists(yol) else {"kayitlar": []}
        eski["kayitlar"] += [dict(k, zaman=simd.isoformat()) for k in kayit]
        with open(yol, "w", encoding="utf-8") as fh:
            json.dump(eski, fh, ensure_ascii=False, indent=1)
        git_kaydet(f"Hepsi analizi {gun}")
    except Exception as e:
        print("hepsi kayıt hatası:", e, file=sys.stderr)



def kupon_olustur_komutu(metin):
    """/kuponolustur [bütçe]: günün tüm sporlarından ortalama tahmine dayalı kombine + sistem kuponları."""
    import html as _h
    import basketbol
    import hepsi as H
    import konsensus
    import kuponolustur as KO
    arg = (metin.split()[1:] or [""])[0].replace(".", "").replace(",", ".").replace("tl", "").replace("TL", "")
    try:
        butce = float(arg) if arg else 0.0
    except ValueError:
        telegram.mesaj("Bütçeyi sayı olarak yaz. Örnek: /kuponolustur 1000")
        return
    telegram.mesaj("⏳ Günün futbol, basketbol, buz hokeyi ve tenis maçları analiz ediliyor… (1-2 dk)")
    simd = simdi()
    maclar = [m for m in _bugunun_maclari() if m.get("spor", "futbol") == "futbol"]
    for sp in ("basketbol", "hokey", "tenis"):
        try:
            maclar += [m for m in spor_verisi(sp, sessiz=True)
                       if m.get("p_ev") is not None or (m.get("p") and len(m["p"]) == 2)]
        except Exception as e:
            print("kuponolustur", sp, e, file=sys.stderr)
    maclar = [m for m in maclar if KO.uygun_mu(m)]
    if not maclar:
        telegram.mesaj("Kupona uygun, başlamamış maç yok (futbol analizi 09:30'da gelir).")
        return
    try:
        poly = konsensus.polymarket([m.get("lig_kodu") for m in maclar if m.get("spor", "futbol") == "futbol"])
        elo = konsensus.clubelo()
        poly_b = konsensus.polymarket_basket([m.get("lig_kodu") for m in maclar if m.get("spor") != "futbol"
                                              and m.get("spor")])
    except Exception as e:
        print("kuponolustur site:", e, file=sys.stderr)
        poly, elo, poly_b = [], [], []
    gun = datetime.now(TR).date().isoformat()
    hepsi_k = {}
    try:
        with open(os.path.join(KAYIT, f"hepsi_{gun}.json"), encoding="utf-8") as fh:
            for k in json.load(fh).get("kayitlar", []):
                hepsi_k[k["mac_id"]] = k          # son /hepsi sonucu
    except (FileNotFoundError, ValueError):
        pass
    maclar_genel, sayim, tam = [], {}, 0
    for m in maclar:
        sp = m.get("spor", "futbol")
        kaynak = {}
        if sp == "futbol":
            pz = m.get("pazarlar", {})
            bot = {"p": m["p"], "ust": pz.get("2,5 Üst"), "kg": pz.get("KG Var")}
            kaynak["analizlia"] = bot
            k = konsensus.analiz_et(m, poly, elo)
            if k:
                kaynak["siteler"] = k["dis"]
            if DINLEYICI is not None:
                o = H.sohbet_oylari(DINLEYICI.mac_mesajlari(m["ev"], m["dep"], 3600), m["ev"], m["dep"])
                if not o.bos_mu():
                    kaynak["sohbet"] = H.futbol_oy_ihtimal(o, bot)
            genel, _, _ = H.birlestir_futbol(kaynak)
        else:
            if sp == "basketbol":
                sig = basketbol.LIG.get(m.get("lig_kodu"), ("", 12, 17))[2]
                c = m.get("toplam_cizgi") or m.get("toplam_ort")
                bot = {"ev": m["p_ev"], "ust": konsensus._norm_ust(c, m["toplam_ort"], sig) if c else None}
                k = konsensus.analiz_et_basket(m, poly_b)
                if k:
                    kaynak["siteler"] = {"ev": k["polymarket"]["ev"], "ust": k["polymarket"]["ust"]}
            else:
                c = None
                bot = {"ev": m["p"][0], "ust": None}
                pe = konsensus.iki_eslestir(m, poly_b)
                if pe is not None:
                    kaynak["siteler"] = {"ev": pe, "ust": None}
            kaynak["analizlia"] = bot
            genel, _, _ = H.birlestir_basket(kaynak, m["ev"], m["dep"], c)
        if m["id"] in hepsi_k and hepsi_k[m["id"]].get("genel"):
            genel = hepsi_k[m["id"]]["genel"]      # /hepsi ile tam analiz yapılmış: onu kullan
            tam += 1
        sayim[sp] = sayim.get(sp, 0) + 1
        maclar_genel.append((m, KO.secenekler(m, genel, bot)))
    k_ayak = KO.kombine_ayaklari(maclar_genel)
    s_ayak = KO.sistem_ayaklari(maclar_genel)
    kombine = KO.kombineler(k_ayak)
    sistem = KO.sistemler(s_ayak)
    adlar = {"futbol": "futbol", "basketbol": "basketbol", "hokey": "buz hokeyi", "tenis": "tenis"}
    ozet = ", ".join(f"{n} {adlar[sp]}" for sp, n in sayim.items())
    telegram.mesaj(f"🎟 <b>KUPON OLUŞTUR</b> · {len(maclar)} maç analiz edildi ({ozet}).\n"
                   f"Her maçta bot + tahmin siteleri + sohbet eşit ağırlıkla birleştirildi"
                   + (f"; {tam} maçta /hepsi'nin tam analizi (video, Instagram, yorumlar) kullanıldı" if tam else "")
                   + ".\n<i>Video ve yorum analizini de katmak istediğin maç için önce /hepsi takım yaz.</i>")
    if kombine:
        km = {a["id"]: a for a in k_ayak}
        telegram.gorsel(kart.kuponlar(kombine, list(km.values()), baslik="KUPON OLUŞTUR · KOMBİNE"),
                        "🎟 <b>Kombine kuponlar</b> (ortalama tahmine göre en güvenli seçimler).\n"
                        + "\n".join(f"{kupon.ad(k['boyut'])}: tahmini toplam oran ≈ {k['tahmini_oran']:.2f}"
                                    for k in kombine))
    else:
        telegram.mesaj("Kombine kupon için yeterli güvenli seçim (%62+) yok.")
    if sistem:
        telegram.gorsel(kart.sistem_kuponlari(sistem, "KUPON OLUŞTUR · SİSTEM"),
                        "🎰 <b>Sistem kuponları</b>: bir-iki maç yatsa da kazanabilir; kolon sayısı kadar yatırım "
                        "gerekir. Ayaklar ≈1,6-2,1 oranlı, ortalamanın bottan daha olumlu gördüğü seçeneklerden seçildi.")
    if butce:
        o = KO.butce_onerisi(butce, kombine, sistem)
        if o:
            sat = [f"💰 <b>BÜTÇE ÖNERİSİ</b> · {butce:,.0f} TL".replace(",", "."),
                   f"Bugün riske edilecek toplam: <b>{o['risk']:,.0f} TL</b> "
                   f"· bütçe payı %{o['risk'] / butce * 100:.0f}".replace(",", "."), ""]
            for x in o["satirlar"]:
                sat.append(f"• <b>{_h.escape(x['ad'], quote=False)}</b>: {x['tutar']:,.0f} TL · "
                           f"{'kazanma' if x['sistem'] else 'tutma'} %{x['p'] * 100:.0f} · "
                           f"{'en çok' if x['sistem'] else 'tutarsa'} ≈ {x['kazanc']:,.0f} TL · "
                           f"beklenti {x['bd'] * 100:+.0f}%".replace(",", "."))
                sat.append(f"   {x['karar']}")
            sat += ["",
                    "📌 <b>Neden bu kadar az?</b> iddaa oranlarında her maçta ≈%10 pay var ve kupondaki maç sayısı "
                    "arttıkça bu pay katlanır; bu yüzden kuponların çoğunun uzun vadeli beklentisi negatiftir. "
                    + ("Bugün tahmini beklentisi pozitif kupon var, risk payı %10'a çıkarıldı. "
                       if o["pozitif"] else "Bugün beklentisi pozitif kupon yok; risk bütçenin %5'inde tutuldu. ")
                    + f"Kalan {butce - o['risk']:,.0f} TL'ye dokunma; kaybı yeni kuponla kovalama.".replace(",", "."),
                    "<i>Tutarlar öneridir, kazanç garantisi yoktur. Kaybetmeyi göze alamayacağın parayla oynama. "
                    "Yalnızca yasal iddaa bayileri/siteleri. 18+ · Yardım: YEDAM 115</i>"]
            telegram.mesaj("\n".join(sat))
    try:
        with open(os.path.join(KAYIT, f"kuponolustur_{gun}.json"), "w", encoding="utf-8") as fh:
            json.dump({"zaman": simd.isoformat(), "kombine": kombine, "kombine_ayaklar": k_ayak,
                       "sistem": sistem, "butce": butce or None}, fh, ensure_ascii=False, indent=1)
        git_kaydet(f"Kupon oluştur {gun}")
    except Exception as e:
        print("kuponolustur kayıt:", e, file=sys.stderr)



def karne_komutu(metin):
    """/karne [gün]: /hepsi, /ortalama, /kuponolustur ve /hepsikupon tahminlerinin sonuçları."""
    import hepsikarne
    a = (metin.split()[1:] or ["30"])[0]
    gun = int(a) if a.isdigit() else 30
    telegram.mesaj("⏳ Sonuçlar kontrol ediliyor…")
    try:
        k = hepsikarne.karne(gun)
    except Exception as e:
        print("karne hatası:", e, file=sys.stderr)
        telegram.mesaj("Karne hazırlanamadı, biraz sonra tekrar dene.")
        return
    if not k["detay"] and not k["kuponlar"]:
        telegram.mesaj(f"Son {gun} günde /hepsi, /ortalama ya da /kuponolustur tahmini yok.")
        return
    telegram.mesaj(hepsikarne.mesajlar(k))
    git_kaydet("Karne sonuç önbelleği")


def hepsikupon_komutu(metin):
    """/hepsikupon [2|3|4]: güncel /hepsi tahminlerinden birbiriyle maç paylaşmayan kuponlar."""
    import html as _h
    import hepsikarne
    a = (metin.split()[1:] or [""])[0]
    boyut = int(a) if a.isdigit() and 2 <= int(a) <= 6 else None
    kayit = hepsikarne.guncel_hepsi()
    if len(kayit) < 2:
        telegram.mesaj(f"Kupon için başlamamış en az 2 /hepsi tahmini gerekiyor (şu an {len(kayit)}).\n"
                       "Önce /hepsi, /hepsi basketbol, /hepsi hokey ya da /hepsi takım yaz.")
        return
    kuponlar, ayaklar = hepsikarne.bagimsiz_kuponlar(kayit, boyut)
    tek = [k for k in kuponlar if k["boyut"] == 1]
    coklu = [k for k in kuponlar if k["boyut"] >= 2]
    if coklu:
        telegram.gorsel(kart.kuponlar(coklu, ayaklar, baslik="/HEPSİ · BAĞIMSIZ KUPONLAR"),
                        f"🎟 <b>Bağımsız kuponlar</b>: {len(ayaklar)} güncel /hepsi tahmini, birbiriyle maç paylaşmayan "
                        f"{len(coklu)} kupona bölündü; bir kupon yatsa diğerlerini etkilemez. En güvenli tahminler ilk kupondadır.\n"
                        "<i>Güven yüzdeleri /hepsi'nin ortalamasından. Bahis tavsiyesi değildir. 18+ · YEDAM 115</i>")
    if tek:
        a = tek[0]["ayaklar"][0]
        telegram.mesaj(f"Tek kalan tahmin (tekli): {_h.escape(a['ev'])} – {_h.escape(a['dep'])} · "
                       f"<b>{_h.escape(a['metin'])}</b> · %{a['p'] * 100:.0f}")
    gun = datetime.now(TR).date().isoformat()
    yol = os.path.join(KAYIT, f"hepsikupon_{gun}.json")
    try:
        eski = json.load(open(yol, encoding="utf-8")) if os.path.exists(yol) else {"kuponlar": []}
        eski["kuponlar"] += [{"ihtimal": k["ihtimal"], "ayaklar": k["ayaklar"], "zaman": simdi().isoformat()}
                             for k in coklu]
        with open(yol, "w", encoding="utf-8") as fh:
            json.dump(eski, fh, ensure_ascii=False, indent=1)
        git_kaydet(f"Hepsi kuponları {gun}")
    except Exception as e:
        print("hepsikupon kayıt:", e, file=sys.stderr)



def tg_komutu(metin):
    """/tg ekle|sil|liste <kanal> · /tg [takım]: herkese açık Telegram kanallarının tahminleri vs bot."""
    import html as _h
    import basketbol
    import tgkanal
    import video
    p = metin.split()
    alt = p[1].lower() if len(p) > 1 else ""
    if alt in ("ekle", "takip", "add"):
        if len(p) < 3:
            telegram.mesaj("Örnek: /tg ekle kanaladi  (ya da t.me/kanaladi linki; birden fazla olabilir)")
            return
        liste, eklenen, sorun = tgkanal.takip_listesi(), [], []
        for x in p[2:]:
            k = tgkanal.kanal_adi(x)
            if not k:
                sorun.append(f"{x}: geçersiz kanal adı")
                continue
            liste.append(k)
            eklenen.append(f"@{k}")
        tgkanal.takip_yaz(liste)
        git_kaydet("Telegram kanal listesi")
        telegram.mesaj((("✅ Takibe alındı: " + ", ".join(_h.escape(x) for x in eklenen)) if eklenen else "")
                       + ("\n⚠️ " + "\n⚠️ ".join(_h.escape(x, quote=False) for x in sorun) if sorun else ""))
        return
    if alt in ("sil", "cikar", "çıkar", "kaldir", "kaldır"):
        sil = {tgkanal.kanal_adi(x) for x in p[2:]}
        liste = [k for k in tgkanal.takip_listesi() if k not in sil]
        tgkanal.takip_yaz(liste)
        git_kaydet("Telegram kanal listesi")
        telegram.mesaj("🗑 Çıkarıldı. Kalan: " + (", ".join("@" + _h.escape(k) for k in liste) or "yok"))
        return
    if alt in ("liste", "list"):
        liste = tgkanal.takip_listesi()
        telegram.mesaj("📋 Takip edilen Telegram kanalları:\n" + ("\n".join("• @" + _h.escape(k) for k in liste)
                       if liste else "Henüz yok. /tg ekle kanaladi"))
        return
    if not video.GEMINI_ANAHTAR:
        telegram.mesaj("🔑 Kanal mesajlarını okumak için GEMINI_API_KEY gerekiyor.")
        return
    if not tgkanal.takip_listesi():
        telegram.mesaj("Takip edilen kanal yok. Örnek: /tg ekle kanaladi")
        return
    maclar = _bugunun_maclari()
    if not maclar:
        telegram.mesaj("Bugünün analiz edilmiş maçı yok (sabah analizi 09:30'da; basketbol için önce /basketbol).")
        return
    telegram.mesaj(f"📨 {len(tgkanal.takip_listesi())} Telegram kanalının son 36 saatteki mesajları okunuyor…")
    mt, hata, eslesmeyen = tgkanal.tahminler(maclar, _mac_bul)
    git_kaydet("Telegram kanal tahminleri")
    filtre = " ".join(p[1:]).strip()
    secili = [(next(m for m in maclar if m["id"] == mid), ts) for mid, ts in mt.items()]
    if filtre:
        secili = [(m, ts) for m, ts in secili
                  if sonuc.benzerlik(filtre, m["ev"]) >= 0.7 or sonuc.benzerlik(filtre, m["dep"]) >= 0.7]
    if not secili:
        telegram.mesaj("Takipteki kanallarda bugünün analiz edilen maçları için tahmin bulunamadı."
                       + (f"\n⚠️ {_h.escape(hata)}" if hata else ""))
        return
    for m, ts in sorted(secili, key=lambda x: (-len(x[1]), x[0]["baslama"]))[:10]:
        basket_mi = m.get("spor") == "basketbol"
        satir = [f"📨 {'🏀' if basket_mi else '⚽'} <b>{_h.escape(m['ev'])} – {_h.escape(m['dep'])}</b> · "
                 f"{zaman(m['baslama']).astimezone(TR):%H:%M} · {len(ts)} tahmin"]
        sayim = {}
        for kanal, t, link in ts[:8]:
            if basket_mi:
                sig = basketbol.LIG.get(m.get("lig_kodu"), ("", 12, 17))[2]
                ad, pb = video.basket_ihtimal(t, m["ev"], m["dep"], m["p_ev"], m["toplam_ort"], sig, m.get("toplam_cizgi"))
            else:
                ort = {"p": m["p"], "ust": m.get("pazarlar", {}).get("2,5 Üst"), "kg": m.get("pazarlar", {}).get("KG Var")}
                ad, pb = video.futbol_ihtimal(t, ort, m["ev"], m["dep"])
            sayim[ad] = sayim.get(ad, 0) + 1
            satir.append(f"• <a href=\"{link}\">@{_h.escape(kanal)}</a>: <b>{_h.escape(ad)}</b>"
                         + (f" · oran {_h.escape(str(t['oran']))}" if t.get("oran") else "") + " → "
                         + (f"bot %{pb * 100:.0f} " if pb is not None else "") + video.yorumla(pb))
        ortak = [f"{a} ({n} kanal)" for a, n in sayim.items() if n >= 2]
        if ortak:
            satir.append("👥 Kanalların ortak görüşü: " + _h.escape(", ".join(ortak)))
        bs = m.get("secim_metin") or m.get("secim")
        if bs:
            satir.append(f"★ <b>Botun tahmini:</b> {_h.escape(str(bs))}" + (f" · %{m['ihtimal'] * 100:.0f}" if m.get("ihtimal") else ""))
        satir.append("<i>Kanal tahminleri kişisel görüştür. 18+ · YEDAM 115</i>")
        telegram.mesaj("\n".join(satir))
    if eslesmeyen:
        telegram.mesaj(f"ℹ️ Bugünün analizinde olmayan maçlar için {len(eslesmeyen)} tahmin daha vardı.")



def yorumlar_komutu(metin):
    """/yorumlar [takım]: YouTube yorumlarındaki taraftar tahminleri, ortalama ile karşılaştırma."""
    import html as _h
    import json as _j
    import konsensus
    import sosyal
    var = sosyal.anahtarlar_var()
    if not any(var.values()):
        telegram.mesaj("🔑 YouTube anahtarı bota ulaşmamış.\n"
                       "GitHub → analizlia → Settings → Secrets and variables → Actions → New repository secret: "
                       "<code>YOUTUBE_API_KEY</code>\n"
                       f"Bu bot turu {BASLAMA_TR:%d.%m %H:%M}'de açıldı ve anahtarları açılışta okur. Anahtarı "
                       "bu saatten sonra eklediysen /yenidenbaslat yaz, 3-5 dk sonra /yorumlar ile tekrar dene. "
                       "Hâlâ bu mesaj gelirse secret adı tam olarak YOUTUBE_API_KEY değildir ya da içi boş kaydedilmiştir.")
        return
    arg = " ".join(metin.split()[1:]).strip()
    simd = simdi()
    if arg.lower().startswith("basket"):
        bm = [m for m in spor_verisi("basketbol", sessiz=True)
              if m.get("p_ev") is not None and zaman(m["baslama"]) > simd]
        if not bm:
            telegram.mesaj("Önümüzdeki 24 saatte analiz edilmiş basketbol maçı yok.")
            return
        return yorumlar_basket(sorted(bm, key=lambda m: m["baslama"])[:5])
    gun = datetime.now(TR).date().isoformat()
    yol = os.path.join(KAYIT, f"{gun}.json")
    if not os.path.exists(yol):
        if arg:   # futbol analizi yoksa takım basketbolda olabilir
            bm = [m for m in spor_verisi("basketbol", sessiz=True) if m.get("p_ev") is not None
                  and zaman(m["baslama"]) > simd - timedelta(hours=2)
                  and any(sosyal._bahsediyor(t, arg) or sonuc.benzerlik(arg, t) >= 0.7 for t in (m["ev"], m["dep"]))]
            if bm:
                return yorumlar_basket(bm[:3])
        telegram.mesaj("Bugünün sabah analizi henüz yok.")
        return
    with open(yol, encoding="utf-8") as fh:
        tum = [m for m in _j.load(fh).get("tum", []) if m.get("spor", "futbol") == "futbol" and m.get("p")]
    gelecek = [m for m in tum if zaman(m["baslama"]) > simd - timedelta(hours=2)]
    if arg:
        secilen = [m for m in gelecek if sohbet._gecer_mi(sohbet.norm(arg).split()[0], sohbet.kelimeler(m["ev"] + " " + m["dep"]))
                   or max(sonuc.benzerlik(arg, m["ev"]), sonuc.benzerlik(arg, m["dep"])) >= 0.7][:3]
        if not secilen:
            bm = [m for m in spor_verisi("basketbol", sessiz=True) if m.get("p_ev") is not None
                  and zaman(m["baslama"]) > simd - timedelta(hours=2)
                  and any(sosyal._bahsediyor(t, arg) or sonuc.benzerlik(arg, t) >= 0.7 for t in (m["ev"], m["dep"]))]
            if bm:
                return yorumlar_basket(bm[:3])
            telegram.mesaj(f"Bugünün analizinde “{_h.escape(arg)}” maçı bulunamadı.")
            return
    else:
        secilen = [m for m in gelecek if m.get("lig_kodu") in kupon.KUPON_LIGLERI][:5]
    if not secilen:
        telegram.mesaj("Yorum taranacak uygun maç yok.")
        return
    telegram.mesaj(f"⏳ {len(secilen)} maç için YouTube yorumları ve tahmin siteleri taranıyor…")
    try:
        poly = konsensus.polymarket([m.get("lig_kodu") for m in secilen])
        elo = konsensus.clubelo()
    except Exception as e:
        print("yorumlar konsensus hatası:", e, file=sys.stderr)
        poly, elo = [], []

    def y(p):
        return "  –" if p is None else f"{p * 100:3.0f}"
    for m in secilen:
        k = konsensus.analiz_et(m, poly, elo) or {
            "analizlia": {"p": m["p"], "ust": m.get("pazarlar", {}).get("2,5 Üst"), "kg": m.get("pazarlar", {}).get("KG Var")},
            "dis": None, "ortak": {"p": m["p"], "ust": m.get("pazarlar", {}).get("2,5 Üst"),
                                   "kg": m.get("pazarlar", {}).get("KG Var")}}
        t = sosyal.taraftar_gorusu(m["ev"], m["dep"], zaman(m["baslama"]))
        saat = zaman(m["baslama"]).astimezone(TR)
        tablo = ["Kaynak       1   X   2  2,5Ü  KG"]
        for ad, d in (("Analizlia", k["analizlia"]), ("Siteler", k.get("dis")), ("Ortalama", k["ortak"]),
                      ("Taraftar", {"p": t["p"], "ust": t["ust"], "kg": t["kg"]})):
            if not d:
                continue
            p = d["p"] or [None, None, None]
            tablo.append(f"{ad:<10} {y(p[0])} {y(p[1])} {y(p[2])}  {y(d.get('ust'))} {y(d.get('kg'))}")
        satir = [f"💬 <b>TARAFTAR YORUMLARI</b> · {_h.escape(m['ev'])} – {_h.escape(m['dep'])} · {saat:%H:%M}",
                 "<pre>" + _h.escape("\n".join(tablo)) + "</pre>",
                 f"Taranan yorum: {t['yorum_sayisi']} ({', '.join(t['platform']) or 'kaynak bulunamadı'}) · "
                 f"tahmin içeren: sonuç {t['n_sonuc']}, 2,5 {t['n_ust']}, KG {t['n_kg']} kişi"]
        if t["en_cok_skor"]:
            satir.append("🎯 En çok yazılan skorlar: " + ", ".join(f"{a}-{b} ({n} kişi)" for (a, b), n in t["en_cok_skor"]))
        if t["p"]:
            o = k["ortak"]["p"]
            fav_t, fav_o = max(range(3), key=lambda i: t["p"][i]), max(range(3), key=lambda i: o[i])
            ad = ["ev sahibi", "beraberlik", "deplasman"]
            fark = (t["p"][fav_o] - o[fav_o]) * 100
            if fav_t != fav_o:
                satir.append(f"⚠️ Taraftar {ad[fav_t]} diyor, ortalama {ad[fav_o]} diyor. Taraftar görüşü genelde "
                             f"kendi takımına yanlıdır; tahmin değil, sinyal olarak bak.")
            else:
                satir.append(f"✅ Taraftar da {ad[fav_o]} tarafında (taraftar %{t['p'][fav_o] * 100:.0f}, "
                             f"ortalama %{o[fav_o] * 100:.0f}, fark {fark:+.0f} puan).")
        else:
            satir.append("Sonuç tahmini için yeterli yorum yok (en az 5 kişi gerekiyor).")
        if t["kaynaklar"]:
            satir.append("📺 " + " | ".join(_h.escape(x[:60]) for x in t["kaynaklar"][:4]))
        if t["ornek"]:
            satir.append("🗨 " + " | ".join(f"“{_h.escape(x)}”" for x in t["ornek"][:3]))
        if t["hatalar"]:
            satir.append("<i>Uyarı: " + _h.escape("; ".join(t["hatalar"])) + "</i>")
        satir.append("<i>Taraftar satırı /ortalama hesabına katılmaz; yalnızca karşılaştırma içindir. 18+</i>")
        telegram.mesaj("\n".join(satir))


# ---------------------------------------------------------------- kullanıcının kuponları (ekran görüntüsü)
_kupon_t = {"kontrol": 0, "git": 0, "degisti": False}


def kupon_foto_ekle(msg):
    """Bota atılan kupon ekran görüntüsünü oku, maçları ESPN'de bul, takibe al."""
    import html as _h
    import kuponum as K
    import video
    if not video.GEMINI_ANAHTAR:
        telegram.mesaj("🔑 Kupon görselini okumak için GEMINI_API_KEY gerekiyor (aistudio.google.com, ücretsiz).")
        return
    foto = (msg.get("photo") or [None])[-1] or msg.get("document")
    try:
        f = requests.get(f"{telegram.URL}/getFile", params={"file_id": foto["file_id"]}, timeout=20).json()["result"]
        resim = requests.get(f"https://api.telegram.org/file/bot{telegram.TOKEN}/{f['file_path']}", timeout=40).content
    except Exception as e:
        telegram.mesaj(f"Görsel indirilemedi: {_h.escape(str(e)[:100])}")
        return
    telegram.mesaj("🔎 Kupon okunuyor…")
    r = K.oku(resim, (msg.get("document") or {}).get("mime_type", "image/jpeg"))
    if r.get("hata"):
        telegram.mesaj(f"⚠️ {_h.escape(r['hata'])}")
        return
    if not r.get("kupon_mu") or not r.get("ayaklar"):
        telegram.mesaj("Bu görselde bir kupon bulamadım. Kuponun tamamı görünecek şekilde ekran görüntüsü at.")
        return
    bugun = datetime.now(timezone.utc).date()
    ayaklar = []
    for a in r["ayaklar"]:
        spor = (a.get("spor") or "futbol").lower()
        spor = spor if spor in K.SPOR_ESPN else ("futbol" if spor not in ("tenis", "diger") else spor)
        try:
            g0 = datetime.fromisoformat(a["tarih"]).date() if a.get("tarih") else bugun
        except ValueError:
            g0 = bugun
        gunler = [(g0 + timedelta(days=i)).strftime("%Y%m%d") for i in (-1, 0, 1)]
        o = K.eslestir(a, K.espn_olaylari(spor, gunler)) if spor in K.SPOR_ESPN else None
        kayit = {"ev": a.get("ev") or "?", "dep": a.get("dep") or "?", "secim": a.get("secim") or a.get("ham") or "?",
                 "ham": a.get("ham"), "oran": a.get("oran"), "spor": spor, "olay_id": None, "son_durum": None}
        if o:
            s_ = K.durum(o)
            ters = sonuc.benzerlik(kayit["ev"], s_["dep_ad"]) > sonuc.benzerlik(kayit["ev"], s_["ev_ad"])
            kayit.update(olay_id=o["id"], gun=o["date"][:10].replace("-", ""), baslama=o["date"], ters=ters,
                         espn_ev=s_["ev_ad"], espn_dep=s_["dep_ad"], skor=[s_["ev"], s_["dep"]],
                         asama=s_["asama"], kirmizi=len(s_["kirmizi"]), gol=len(s_["goller"]), period=s_["period"])
            kayit["son_durum"] = K.degerlendir(kayit["secim"], s_, ters)
        ayaklar.append(kayit)
    d = K.yukle()
    d["sayac"] += 1
    kupon_ = {"no": d["sayac"], "eklendi": simdi().isoformat(), "tip": r.get("kupon_tipi"), "sistem": r.get("sistem"),
              "toplam_oran": r.get("toplam_oran"), "ayaklar": ayaklar, "bitti": False}
    d["kuponlar"].append(kupon_)
    K.yaz(d)
    git_kaydet(f"Kupon #{kupon_['no']} takibe alındı")
    sat = [f"🎫 <b>Kupon #{kupon_['no']}</b> takibe alındı · {len(ayaklar)} maç"
           + (f" · sistem {_h.escape(str(r['sistem']))}" if r.get("sistem") else "")
           + (f" · toplam oran {r['toplam_oran']}" if r.get("toplam_oran") else "")]
    if r.get("yatirim") or r.get("olasi_kazanc"):
        sat.append(f"<i>Yatırım {r.get('yatirim') or '?'} TL → olası kazanç {r.get('olasi_kazanc') or '?'} TL "
                   "(gizlilik için kaydedilmedi)</i>")
    for a in ayaklar:
        if a["olay_id"]:
            bas = datetime.fromisoformat(a["baslama"].replace("Z", "+00:00")).astimezone(TR)
            ek = f" · {a['skor'][0]}-{a['skor'][1]}" if a["asama"] != "pre" else f" · {bas:%d.%m %H:%M}"
            sat.append(f"{K.SIMGE.get(a['son_durum'], '❔')} {_h.escape(a['ev'])} – {_h.escape(a['dep'])}{ek} · "
                       f"<b>{_h.escape(a['secim'])}</b>" + (f" ({a['oran']})" if a.get("oran") else "")
                       + ("" if a["son_durum"] is not None else " · <i>bu seçim otomatik değerlendirilemiyor</i>"))
        else:
            sat.append(f"⚠️ {_h.escape(a['ev'])} – {_h.escape(a['dep'])} · <b>{_h.escape(a['secim'])}</b> · "
                       "<i>maç ESPN'de bulunamadı, takip edilemiyor</i>")
    sat.append("\nGol, kırmızı kart, seçimin durumu değişince ve kupon sonuçlanınca anında haber veririm. "
               "/kuponlarim · /kuponsil numara")
    telegram.mesaj("\n".join(sat))


def kupon_takip():
    """Dakikada bir: takipteki kuponların maçlarını kontrol et, değişiklikleri bildir."""
    import html as _h
    import kuponum as K
    if time.time() - _kupon_t["kontrol"] < 60:
        return
    _kupon_t["kontrol"] = time.time()
    d = K.yukle()
    aktif = [k for k in d["kuponlar"] if not k.get("bitti")]
    if not aktif:
        return
    simd = datetime.now(timezone.utc)
    for k in aktif:
        satir = []
        for a in k["ayaklar"]:
            if not a.get("olay_id") or a.get("son_durum") in ("tuttu", "yatti", "iptal") and a.get("asama") == "post":
                continue
            bas = datetime.fromisoformat(a["baslama"].replace("Z", "+00:00"))
            if bas - simd > timedelta(minutes=5):
                continue                      # henüz başlamadı
            o = next((x for x in K.espn_olaylari(a["spor"], [a["gun"]]) if x["id"] == a["olay_id"]), None)
            if not o:
                continue
            s_ = K.durum(o)
            yeni = K.degerlendir(a["secim"], s_, a.get("ters"))
            mac = f"{_h.escape(a['ev'])} – {_h.escape(a['dep'])}"
            skor = f"{s_['ev']}-{s_['dep']}" if not a.get("ters") else f"{s_['dep']}-{s_['ev']}"
            sec = f"<b>{_h.escape(a['secim'])}</b>"
            dk = f"{s_['dk']}" if s_["asama"] == "in" else ""
            if a.get("asama") == "pre" and s_["asama"] == "in":
                satir.append(f"▶️ {mac} başladı · {sec}")
            if a["spor"] == "futbol" or a["spor"] == "hokey":
                ae, ad_ = (a.get("skor") or [0, 0]) if a.get("asama") != "pre" else (0, 0)
                yeni_goller = s_["goller"][a.get("gol", 0):]
                for i_g, (gdk, taraf) in enumerate(yeni_goller):
                    takim = s_["ev_ad"] if taraf == "ev" else s_["dep_ad"]
                    if taraf == "ev":
                        ae += 1
                    else:
                        ad_ += 1
                    an = f"{ae}-{ad_}" if not a.get("ters") else f"{ad_}-{ae}"
                    if i_g == len(yeni_goller) - 1:
                        an = skor                      # son golde ESPN'in güncel skoru
                    satir.append(f"⚽ GOL {gdk} {_h.escape(takim)} · {mac} <b>{an}</b> → {sec} "
                                 f"{K.SIMGE.get(yeni, '❔')} {dict(tutuyor='şu an tutuyor', tutmuyor='şu an tutmuyor', tuttu='TUTTU', yatti='YATTI').get(yeni, '')}")
                if a["spor"] == "hokey" and not s_["goller"] and [s_["ev"], s_["dep"]] != a.get("skor"):
                    satir.append(f"🏒 Skor değişti · {mac} <b>{skor}</b> → {sec} {K.SIMGE.get(yeni, '❔')}")
                for kdk, taraf in s_["kirmizi"][a.get("kirmizi", 0):]:
                    takim = s_["ev_ad"] if taraf == "ev" else s_["dep_ad"]
                    satir.append(f"🟥 KIRMIZI KART {kdk} {_h.escape(takim)} · {mac} {skor} · {sec}")
            elif a["spor"] == "basketbol" and s_["period"] != a.get("period") and s_["asama"] == "in":
                satir.append(f"🏀 {s_['period'] - 1}. çeyrek bitti · {mac} <b>{skor}</b> → {sec} {K.SIMGE.get(yeni, '❔')}")
            if yeni != a.get("son_durum") and yeni in ("tuttu", "yatti") and s_["asama"] != "post":
                satir.append(f"{K.SIMGE[yeni]} {mac} · {sec} {'kesinleşti, TUTTU' if yeni == 'tuttu' else 'artık tutamaz, YATTI'}")
            if s_["asama"] == "post" and a.get("asama") != "post":
                satir.append(f"🏁 Maç bitti · {mac} <b>{skor}</b> · {sec} {K.SIMGE.get(yeni, '❔')} "
                             f"{'tuttu' if yeni == 'tuttu' else 'yattı' if yeni == 'yatti' else ''}")
            if s_["asama"] == "iptal" and a.get("asama") != "iptal":
                satir.append(f"➖ {mac} ertelendi/iptal · {sec} kupondan düşer")
            a.update(skor=[s_["ev"], s_["dep"]], asama=s_["asama"], son_durum=yeni, gol=len(s_["goller"]),
                     kirmizi=len(s_["kirmizi"]), period=s_["period"])
        if not satir:
            continue
        _kupon_t["degisti"] = True
        sonuc_k = K.kupon_sonucu(k)
        ozet = " · ".join(f"{n} {K.SIMGE[t]}" for t in ("tuttu", "tutuyor", "tutmuyor", "bekliyor", "yatti")
                          if (n := sum(1 for a in k["ayaklar"] if a.get("son_durum") == t)))
        mesaj_ = [f"🎫 <b>Kupon #{k['no']}</b> · {ozet}"] + satir
        if sonuc_k == "yatti":
            mesaj_.append(f"❌ <b>Kupon #{k['no']} yattı.</b> Kaybı yeni kuponla kovalama. 18+ · YEDAM 115")
            k["bitti"] = True
        elif sonuc_k == "tuttu" and all(a.get("son_durum") in ("tuttu", "yatti", "iptal", None) or not a.get("olay_id")
                                        for a in k["ayaklar"]):
            mesaj_.append(f"🎉 <b>Kupon #{k['no']} TUTTU!</b>" + (f" Toplam oran {k['toplam_oran']}." if k.get("toplam_oran") else ""))
            k["bitti"] = True
        elif sonuc_k == "tuttu" and k.get("sistem") and not k.get("sistem_bildirildi"):
            mesaj_.append(f"🎉 Sistem kuponunun asgari şartı tuttu; kalan maçlar kazancı artırabilir.")
            k["sistem_bildirildi"] = True
        telegram.mesaj("\n".join(mesaj_))
    K.yaz(d)
    if _kupon_t["degisti"] and (time.time() - _kupon_t["git"] > 600 or any(k.get("bitti") for k in aktif)):
        git_kaydet("Kupon takibi")
        _kupon_t.update(git=time.time(), degisti=False)


def kuponlarim_komutu(metin):
    import html as _h
    import kuponum as K
    d = K.yukle()
    p = metin.split()
    if p[0].lower() in ("/kuponsil", "/kupon_sil"):
        hedef = p[1] if len(p) > 1 else ""
        once = len(d["kuponlar"])
        if hedef in ("hepsi", "tum", "tümü"):
            d["kuponlar"] = []
        elif hedef.lstrip("#").isdigit():
            d["kuponlar"] = [k for k in d["kuponlar"] if k["no"] != int(hedef.lstrip("#"))]
        else:
            telegram.mesaj("Örnek: /kuponsil 3 · /kuponsil hepsi")
            return
        K.yaz(d)
        git_kaydet("Kupon silindi")
        telegram.mesaj(f"🗑 {once - len(d['kuponlar'])} kupon silindi.")
        return
    aktif = [k for k in d["kuponlar"] if not k.get("bitti")]
    biten = [k for k in d["kuponlar"] if k.get("bitti")][-5:]
    if not aktif and not biten:
        telegram.mesaj("Takipte kupon yok. Oynadığın kuponun ekran görüntüsünü buraya at, takibe alayım.")
        return
    sat = []
    for k in aktif + biten:
        sk = K.kupon_sonucu(k)
        bas = {"tuttu": "🎉 tuttu", "yatti": "❌ yattı", "devam": "⏳ devam ediyor"}[sk]
        sat.append(f"\n🎫 <b>Kupon #{k['no']}</b> · {bas}" + (f" · oran {k['toplam_oran']}" if k.get("toplam_oran") else ""))
        for a in k["ayaklar"]:
            sk_ = f" {a['skor'][0]}-{a['skor'][1]}" if a.get("skor") and a.get("asama") != "pre" else ""
            if a.get("ters") and sk_:
                sk_ = f" {a['skor'][1]}-{a['skor'][0]}"
            sat.append(f"{K.SIMGE.get(a.get('son_durum'), '❔') if a.get('olay_id') else '⚠️'} "
                       f"{_h.escape(a['ev'])} – {_h.escape(a['dep'])}{sk_} · {_h.escape(a['secim'])}")
    telegram.mesaj("📋 <b>KUPONLARIM</b>" + "\n".join(sat))



def komutlari_dinle(sure, durum, ofset):
    """`sure` saniye boyunca Telegram mesajlarını bekle ve cevapla."""
    bitis = time.time() + sure
    while time.time() < bitis:
        try:
            sohbet_kontrol(durum)
        except Exception as e:
            print("sohbet kontrol hatası:", e, file=sys.stderr)
        try:
            kupon_takip()
        except Exception as e:
            print("kupon takip hatası:", e, file=sys.stderr)
        bekle = int(min(20, max(1, bitis - time.time())))
        try:
            r = requests.get(f"{telegram.URL}/getUpdates",
                             params={"offset": ofset, "timeout": bekle,
                                     "allowed_updates": json.dumps(["message", "callback_query"])},
                             timeout=bekle + 10)
            for u in r.json().get("result", []):
                ofset = u["update_id"] + 1
                if u.get("callback_query"):
                    dugme_isle(u["callback_query"], durum)
                    continue
                msg = u.get("message") or {}
                if str(msg.get("chat", {}).get("id")) != str(telegram.CHAT_ID):
                    continue  # sadece sahibine cevap ver
                belge = msg.get("document") or {}
                if msg.get("photo") or str(belge.get("mime_type", "")).startswith("image/"):
                    try:
                        kupon_foto_ekle(msg)
                    except Exception as e:
                        print("kupon foto hatası:", e, file=sys.stderr)
                        telegram.mesaj("Kupon okunurken hata oluştu, tekrar dener misin?")
                    continue
                if msg.get("text", "").startswith("/"):
                    try:
                        komut(msg["text"], durum)
                    except Exception as e:
                        print("komut hatası:", e, file=sys.stderr)
            if YENIDEN_BASLAT:
                # komutu Telegram'a "okundu" bildir; yoksa yeni görev aynı komutu tekrar görür
                requests.get(f"{telegram.URL}/getUpdates", params={"offset": ofset, "timeout": 0}, timeout=15)
                return ofset
        except Exception as e:
            print("telegram dinleme hatası:", e, file=sys.stderr)
            time.sleep(5)
    return ofset


# ---------------------------------------------------------------- maç durum düğmesi
def mac_bul(mac_id):
    for m in takip_edilecek_maclar():
        if m["id"] == mac_id:
            return m
    bugun = datetime.now(TR).date()
    for g in (bugun, bugun - timedelta(days=1)):
        for t in durum_yukle(g.isoformat())["tahminler"]:
            if t["mac_id"] == mac_id and t.get("mac"):
                return dict(t["mac"])
    return None


def mac_tahminleri(mac_id):
    bugun = datetime.now(TR).date()
    out = []
    for g in (bugun - timedelta(days=1), bugun):
        out += [t for t in durum_yukle(g.isoformat())["tahminler"] if t["mac_id"] == mac_id]
    return out


def ilerleme(kural, ev, dep, ist, bitti, iy_bitti):
    """Tahminin şu anki durumu: (işaret, açıklama)."""
    s = canli_model.sonuc_kontrol(kural, bitti, iy_bitti, ev, dep, ist)
    if s is True:
        return "✅", "tuttu"
    if s is False:
        return "❌", "yattı"
    tur, deger = kural
    top = ev + dep
    ist = ist or {}
    if tur == "gol":
        return "⏳", f"{deger - top} gol daha lazım"
    if tur == "alt":
        return "⏳", f"en fazla {deger - top} gol daha olabilir"
    if tur == "kg":
        if deger:
            eksik = [ad for ad, g in (("ev sahibi", ev), ("deplasman", dep)) if g == 0]
            return "⏳", " ve ".join(eksik) + " gol atmalı"
        return "⏳", "iki takım da gol atarsa yatar"
    if tur == "ms_x":
        return "⏳", "şu an berabere" if ev == dep else f"şu an {abs(ev - dep)} fark"
    if tur in ("kazanir", "cs"):
        fark = ev - dep if deger == "ev" else dep - ev
        durum_ = "önde" if fark > 0 else ("berabere" if fark == 0 else "geride")
        return "⏳", f"şu an {durum_}"
    if tur == "iy_ust":
        return "⏳", f"ilk yarıda {deger - top} gol daha lazım"
    if tur == "iy_alt":
        return "⏳", f"ilk yarıda en fazla {deger - top} gol daha"
    for ad_, k_ in (("korner", "korner"), ("kart", "kart")):
        if tur.startswith(k_):
            n = ist.get(k_)
            if n is None:
                return "⏳", f"{ad_} verisi yok"
            if tur.endswith("_ust"):
                return "⏳", f"şu an {n}, {deger - n} {ad_} daha lazım"
            return "⏳", f"şu an {n}, en fazla {deger - n} {ad_} daha"
    if tur == "toplam_ust":
        return "⏳", f"şu an {top}, {deger - top:.1f} sayı daha lazım".replace(".", ",")
    if tur == "toplam_alt":
        return "⏳", f"şu an {top}, en fazla {deger - top:.1f} sayı daha".replace(".", ",")
    if tur == "handikap":
        fark = ev - dep if deger[0] == "ev" else dep - ev
        return "⏳", f"şu anki fark {fark:+d} (gereken > {deger[1]:.1f})".replace(".", ",")
    return "⏳", ""


def mac_durum_metni(mac_id):
    m = mac_bul(mac_id)
    if not m:
        return "Bu maç artık takipte değil."
    o = espn_olayi(m)
    bas = zaman(m["baslama"]).astimezone(TR)
    if not o:
        return (f"📊 <b>{m['ev']} – {m['dep']}</b>\n{m.get('lig', '')} · {bas:%H:%M}\n"
                f"Bu lig için canlı skor kaynağı yok.")
    ad, dk, ev, dep = canli_durum(o)
    futbol = m.get("spor", "futbol") == "futbol"
    bitti = bool(o["status"]["type"].get("completed")) if not futbol else ad in BITTI
    if ad == "STATUS_SCHEDULED":
        return (f"📊 <b>{m['ev']} – {m['dep']}</b>\n{m.get('lig', '')}\n"
                f"⏰ Maç henüz başlamadı (saat {bas:%H:%M}).")
    ist = istatistik(o, m.get("lig_kodu")) if futbol else {}
    if ad == "STATUS_HALFTIME":
        ist.setdefault("iy", (ev, dep))
        zaman_ = "Devre arası"
    elif bitti:
        zaman_ = "Maç bitti"
    elif futbol:
        zaman_ = f"{dk}′"
    else:
        zaman_ = f"{o['status'].get('period', '')}. çeyrek {o['status'].get('displayClock', '')}"
    satir = [f"📊 <b>{m['ev']} {ev}-{dep} {m['dep']}</b>", f"{m.get('lig', '')} · {zaman_}"]
    if futbol:
        bilgi = []
        if ist.get("iy") and ad not in ("STATUS_FIRST_HALF",):
            bilgi.append(f"İY {ist['iy'][0]}-{ist['iy'][1]}")
        if ist.get("korner") is not None:
            kt = ist.get("korner_t")
            bilgi.append(f"Korner {ist['korner']}" + (f" ({kt[0]}-{kt[1]})" if kt else ""))
        if ist.get("kart") is not None:
            kt = ist.get("kart_t")
            bilgi.append(f"Kart {ist['kart']}" + (f" ({kt[0]}-{kt[1]})" if kt else ""))
        if ist.get("isabetli"):
            bilgi.append(f"İsabetli şut {ist['isabetli'][0]}-{ist['isabetli'][1]}")
        if ist.get("kirmizi") and sum(ist["kirmizi"]):
            bilgi.append(f"🟥 {ist['kirmizi'][0]}-{ist['kirmizi'][1]}")
        if ist.get("faul") is not None:
            bilgi.append(f"Faul {ist['faul']}")
        if bilgi:
            satir.append(" · ".join(bilgi))
        if not bitti and ad in OYNANIYOR:
            satir.append("📝 " + baglam.degerlendir(m["id"], m["ev"], m["dep"], dk, ev, dep, ist).metin())
    iy_bitti = ad in ILK_YARI_BITTI or bitti
    tahminler = mac_tahminleri(mac_id)
    if tahminler:
        satir.append("\n<b>Canlı tahminlerin</b>")
        gorulen = set()
        for t in tahminler:
            if t["metin"] in gorulen:
                continue
            gorulen.add(t["metin"])
            if t.get("sonuc") is not None:
                isaret, aciklama = ("✅", "tuttu") if t["sonuc"] else ("❌", "yattı")
            else:
                isaret, aciklama = ilerleme(t["kural"], ev, dep, ist, bitti, iy_bitti)
            satir.append(f"{isaret} {t['metin']} — {aciklama}")
    if m.get("secenekler") and m.get("sabah_secimi"):
        satir.append("\n<b>Günün seçimleri</b>" + ("" if bitti else " (şu anki skorla)"))
        for i, x in enumerate(m["secenekler"]):
            r = sonuc.secenek_tuttu(x["metin"], ev, dep, m["ev"], m["dep"])
            if r is None:
                continue
            isaret = ("✅" if r else "❌") if bitti else ("🟢" if r else "⚪")
            satir.append(f"{isaret} {'★ ' if i == 0 else ''}{x['metin']}")
    satir.append(f"\n<i>Güncelleme: {datetime.now(TR):%H:%M:%S}</i>")
    return "\n".join(satir)


def dugme_isle(cq, durum=None):
    veri = cq.get("data", "")
    mesaj_ = cq.get("message") or {}
    chat = mesaj_.get("chat", {}).get("id")
    if str(chat) != str(telegram.CHAT_ID):
        return
    try:
        if veri.startswith("d:") or veri.startswith("y:"):
            mac_id = veri[2:]
            sonuc._onbellek.clear()
            metin = mac_durum_metni(mac_id)
            dugme = [("🔄 Yenile", f"y:{mac_id}")]
            if veri.startswith("y:"):
                telegram.duzenle(chat, mesaj_["message_id"], metin, dugme)
                telegram.dugme_cevapla(cq["id"], "Güncellendi")
            else:
                telegram.dugme_cevapla(cq["id"])
                telegram.mesaj(metin, butonlar=dugme)
        elif veri == "ct" and durum is not None:
            telegram.dugme_cevapla(cq["id"], "Analiz başlıyor")
            canli_tahmin_komutu(durum)
        else:
            telegram.dugme_cevapla(cq["id"])
    except Exception as e:
        print("düğme hatası:", e, file=sys.stderr)
        telegram.dugme_cevapla(cq["id"], "Bir hata oldu, tekrar dene")


# ---------------------------------------------------------------- sorumlu oyun: limit
# Tutarlar herkese açık depoya YAZILMAZ; sohbette sabitlenmiş bir mesajda tutulur.
import re as _re


def limit_oku():
    pm = telegram.sohbet().get("pinned_message") or {}
    t = pm.get("text") or ""
    d = {"gun": datetime.now(TR).date().isoformat(), "limit": None, "bahis_limit": None,
         "harcanan": 0.0, "adet": 0, "mesaj_id": None}
    if not t.startswith("📒 LİMİT"):
        return d
    d["mesaj_id"] = pm.get("message_id")
    g = _re.search(r"Gün: (\d{4}-\d{2}-\d{2})", t)
    lm = _re.search(r"Günlük tutar limiti: ([\d.]+) TL", t)
    bl = _re.search(r"Günlük bahis limiti: (\d+)", t)
    hc = _re.search(r"Bugün: ([\d.]+) TL · (\d+) bahis", t)
    if lm:
        d["limit"] = float(lm.group(1))
    if bl:
        d["bahis_limit"] = int(bl.group(1))
    if g and g.group(1) == d["gun"] and hc:   # yeni günde sayaç sıfırlanır
        d["harcanan"], d["adet"] = float(hc.group(1)), int(hc.group(2))
    return d


def limit_yaz(d):
    t = (f"📒 LİMİT TAKİBİ\nGün: {d['gun']}\n"
         f"Günlük tutar limiti: {d['limit']:.0f} TL\n" if d["limit"] else
         f"📒 LİMİT TAKİBİ\nGün: {d['gun']}\nGünlük tutar limiti: yok\n")
    if d["bahis_limit"]:
        t += f"Günlük bahis limiti: {d['bahis_limit']}\n"
    t += f"Bugün: {d['harcanan']:.0f} TL · {d['adet']} bahis\n(18+ · YEDAM 115)"
    if d["mesaj_id"] and telegram.duzenle(telegram.CHAT_ID, d["mesaj_id"], t):
        return
    r = telegram.mesaj(t)
    if r.get("message_id"):
        telegram.sabitle(r["message_id"])


def limit_komut(k, args):
    d = limit_oku()
    if k == "/limit":
        if args:
            try:
                d["limit"] = float(args[0].replace(",", "."))
                d["bahis_limit"] = int(args[1]) if len(args) > 1 else d["bahis_limit"]
            except ValueError:
                telegram.mesaj("Kullanım: <code>/limit 500</code> (günlük TL) veya "
                               "<code>/limit 500 5</code> (TL ve bahis sayısı)")
                return
            limit_yaz(d)
            telegram.mesaj(f"✅ Günlük limit: {d['limit']:.0f} TL"
                           + (f", {d['bahis_limit']} bahis" if d["bahis_limit"] else "")
                           + ". Oynadıkça <code>/oynadim TUTAR</code> yaz; limite yaklaşınca uyarırım.")
        else:
            telegram.mesaj(f"📒 Bugün {d['harcanan']:.0f} TL · {d['adet']} bahis"
                           + (f" / limit {d['limit']:.0f} TL" if d["limit"] else " (limit yok)")
                           + "\nLimit koymak için: <code>/limit 500</code>")
        return
    # /oynadim
    try:
        tutar = float(args[0].replace(",", "."))
    except (IndexError, ValueError):
        telegram.mesaj("Kullanım: <code>/oynadim 100</code> (bugün oynadığın tutar)")
        return
    d["harcanan"] += tutar
    d["adet"] += 1
    limit_yaz(d)
    msj = f"📒 Kaydedildi. Bugün: {d['harcanan']:.0f} TL · {d['adet']} bahis"
    asildi = (d["limit"] and d["harcanan"] > d["limit"]) or \
             (d["bahis_limit"] and d["adet"] > d["bahis_limit"])
    yakin = d["limit"] and d["harcanan"] >= 0.8 * d["limit"]
    if asildi:
        msj += ("\n\n🛑 <b>Günlük limitini aştın.</b> Bugün burada dur; kaybı kovalamak en pahalı "
                "hatadır. Zorlanıyorsan Yeşilay YEDAM 115 (ücretsiz, gizli).")
    elif yakin:
        msj += "\n⚠️ Limitinin %80'ine ulaştın."
    telegram.mesaj(msj)


SABAH_SAAT = (9, 30)


def sabah_rutini():
    """09:30'dan sonra bugünün mesajı gitmediyse: önce dünün karnesi, sonra günün seçimleri."""
    s = datetime.now(TR)
    if (s.hour, s.minute) < SABAH_SAAT or not os.environ.get("ODDS_API_KEY"):
        return
    import sabah
    import karne
    if sabah.bugun_gonderildi_mi():
        return
    try:
        karne.main()
    except Exception as e:
        print("karne hatası:", e, file=sys.stderr)
    sabah.main()
    git_kaydet(f"Seçimler {s.date().isoformat()}")


BASLANGIC_KODU = None


def ice_aktar(gun, durum):
    """kayitlar/canli_ek_<gün>.json varsa (elle/dışarıdan eklenen canlı tahminler):
    içindekileri bugünün durumuna ekle ve dosyayı sil."""
    yol = os.path.join(KAYIT, f"canli_ek_{gun}.json")
    if not os.path.exists(yol):
        return False
    with open(yol, encoding="utf-8") as fh:
        ek = json.load(fh)
    var = {t["anahtar"] for t in durum["tahminler"]}
    durum["tahminler"] += [t for t in ek.get("tahminler", []) if t["anahtar"] not in var]
    durum.setdefault("canli_kuponlar", []).extend(ek.get("canli_kuponlar", []))
    durum_kaydet(gun, durum)
    os.remove(yol)
    if os.environ.get("GITHUB_ACTIONS"):
        subprocess.run(["git", "rm", "-q", "--cached", "--ignore-unmatch", yol], check=False)
    return True


YENIDEN_BASLAT = False
# görevin ilk açılış saati (kod güncellemesiyle yeniden başlasa da korunur)
BASLAMA_TR = datetime.fromisoformat(os.environ["GOREV_BASLAMA"]) if os.environ.get("GOREV_BASLAMA") else None


def kod_guncellendi_mi():
    """Depoya yeni kod geldiyse True: görev kapanır, sıradaki görev yeni kodla hemen başlar."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return False
    try:
        subprocess.run(["git", "fetch", "-q", "origin", "main"], check=True, timeout=60)
        r = subprocess.run(["git", "diff", "--name-only", BASLANGIC_KODU or "HEAD", "origin/main", "--", "*.py",
                            "requirements.txt", "fonts/"], capture_output=True, text=True)
        return bool(r.stdout.strip())
    except Exception:
        return False


def main():
    global BASLANGIC_KODU
    try:
        BASLANGIC_KODU = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                                        text=True).stdout.strip() or None
    except Exception:
        pass
    global DINLEYICI
    try:
        DINLEYICI = sohbet.Dinleyici()
        DINLEYICI.baslat()
    except Exception as e:
        print("sohbet başlatılamadı:", e, file=sys.stderr)
        DINLEYICI = None
    global BASLAMA_TR
    if BASLAMA_TR is None:
        BASLAMA_TR = datetime.now(TR)
        os.environ["GOREV_BASLAMA"] = BASLAMA_TR.isoformat()
    basla = time.time()
    ofset = None
    son_kod_kontrol = time.time()
    # bu sürümden önce sonuçlanıp bildirilmiş tahminleri tekrar bildirme
    for g_ in ((datetime.now(TR).date() - timedelta(days=1)).isoformat(), datetime.now(TR).date().isoformat()):
        d_ = durum_yukle(g_)
        if any(t.get("sonuc") is not None and "bildirildi" not in t for t in d_["tahminler"]):
            for t in d_["tahminler"]:
                if t.get("sonuc") is not None:
                    t.setdefault("bildirildi", True)
            durum_kaydet(g_, d_)
    while time.time() - basla < SURE:
        if time.time() - son_kod_kontrol > 600:  # 10 dakikada bir yeni kod var mı bak
            son_kod_kontrol = time.time()
            if kod_guncellendi_mi():
                # Aynı görev içinde yeni kodla yeniden başla (sıradaki görevi beklemeden)
                print("yeni kod bulundu, yeniden başlatılıyor")
                subprocess.run(["git", "pull", "-q", "--rebase", "-X", "theirs"], check=False)
                kalan = max(0.1, (SURE - (time.time() - basla)) / 3600)
                env = dict(os.environ, CALISMA_SURESI_SAAT=f"{kalan:.3f}")
                os.execve(sys.executable, [sys.executable, os.path.abspath(__file__)], env)
        try:
            sabah_rutini()
        except Exception as e:
            print("sabah rutini hatası:", e, file=sys.stderr)
        gun = datetime.now(TR).date().isoformat()
        dun = (datetime.now(TR).date() - timedelta(days=1)).isoformat()
        durum, d2 = durum_yukle(gun), durum_yukle(dun)
        try:
            if ice_aktar(gun, durum):
                git_kaydet(f"Dışarıdan eklenen canlı tahminler {gun}")
        except Exception as e:
            print("içe aktarma hatası:", e, file=sys.stderr)
        try:
            sonuc._onbellek.clear()  # canlı skor için önbelleği temizle
            if kontrol(durum, d2):
                durum_kaydet(gun, durum)
                if os.path.exists(durum_yolu(dun)):
                    durum_kaydet(dun, d2)
                git_kaydet(f"Canlı takip {gun}")
        except Exception as e:
            print("kontrol hatası:", e, file=sys.stderr)
        try:
            ofset = komutlari_dinle(ARALIK, durum, ofset)
        except Exception as e:
            print("dinleme hatası:", e, file=sys.stderr)
            time.sleep(30)
        if YENIDEN_BASLAT:
            # Görevi bitir: sırada bekleyen görev (yarım saatlik zamanlayıcı) güncel sırlarla hemen başlar
            try:
                durum_kaydet(gun, durum)
                git_kaydet(f"Yeniden başlatma {gun}")
            except Exception as e:
                print("yeniden başlatma kaydı hatası:", e, file=sys.stderr)
            # yerine yeni turu hemen başlat (GITHUB_TOKEN ile workflow_dispatch izinli; sırada bekler,
            # bu görev bitince açılır). Zamanlayıcıya güvenme: GitHub cron'u sık sık gecikiyor.
            try:
                r = subprocess.run(["gh", "workflow", "run", "canli.yml", "--ref", "main"],
                                   capture_output=True, text=True, timeout=60)
                print("yeni tur tetiklendi:", r.returncode, r.stderr[:200])
                if r.returncode != 0:
                    telegram.mesaj("⚠️ Yeni tur otomatik başlatılamadı; en geç yarım saat içinde zamanlayıcı başlatır.")
            except Exception as e:
                print("yeni tur tetiklenemedi:", e, file=sys.stderr)
            print("kullanıcı isteğiyle yeniden başlatılıyor")
            return


if __name__ == "__main__":
    main()
