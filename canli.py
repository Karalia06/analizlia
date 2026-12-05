"""Canlı takip: gün boyu açık kalır.

- 3 dakikada bir seçilen maçların skoruna bakar (ESPN, ücretsiz)
- Maç sırasında uygun anda canlı tahmin atar, tutunca/yatınca hemen haber verir
- Sabah seçimlerinin sonucunu maç biter bitmez bildirir
- Telegram komutlarına saniyeler içinde cevap verir (/bugun, /canli, /yardim)
"""
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

import kart
import sonuc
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
    """Kalan sürede atılacak gol payı (uzatmalar dahil ~95 dk)."""
    return max(0.0, 95 - dk) / 93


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
    r = kalan_oran(dk)
    lh, la = m["lh"] * r, m["la"] * r
    top = ev + dep
    c = []
    c.append(("Kalan sürede gol olur", poisson_en_az(lh + la, 1), ("gol", top + 1)))
    c.append((f"{top + 1},5 Alt (en fazla 1 gol daha)", 1 - poisson_en_az(lh + la, 2),
              ("alt", top + 1)))
    if ev != dep:
        lider = m["ev"] if ev > dep else m["dep"]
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


def kontrol(durum, dun_durum=None):
    """durum: bugünün kaydı (yeni tahminler buraya), dun_durum: gece yarısını geçen maçlar için."""
    degisti = False
    simd = simdi()
    dun_durum = dun_durum or {"tahminler": [], "bildirilen_sonuclar": []}
    tum_tahminler = durum["tahminler"] + dun_durum["tahminler"]
    bildirilen = set(durum["bildirilen_sonuclar"]) | set(dun_durum["bildirilen_sonuclar"])
    for m in takip_edilecek_maclar():
        bas = zaman(m["baslama"])
        if not (bas - timedelta(minutes=5) <= simd <= bas + timedelta(hours=4)):
            continue
        o = espn_olayi(m)
        if not o:
            continue
        ad, dk, ev, dep = canli_durum(o)

        # açık canlı tahminleri sonuçlandır
        for t in tum_tahminler:
            if t["mac_id"] != m["id"] or t.get("sonuc") is not None:
                continue
            s = tahmin_sonucu(t, ad, ev, dep)
            if s is not None:
                t["sonuc"] = s
                t["bitis_skor"] = f"{ev}-{dep}"
                isaret = "✅ <b>TUTTU</b>" if s else "❌ <b>YATTI</b>"
                telegram.mesaj(f"{isaret} · canlı\n{baslik(m, dk, ev, dep)}"
                               f"{'' if ad in BITTI else f'  ({dk}′)'}\n{t['metin']}")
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
                isaret = "✅ <b>TUTTU</b>" if tut else "❌ <b>YATTI</b>"
                telegram.mesaj(f"{isaret} · günün seçimi\n{m['ev']} <b>{s90[0]}-{s90[1]}</b> "
                               f"{m['dep']}\n{m.get('secim_metin') or m['secim']} · "
                               f"%{m['ihtimal'] * 100:.0f} {m['guven']}")
                durum["bildirilen_sonuclar"].append(m["id"])
                durum.setdefault("mac_sonuc", {})[m["id"]] = tut
                degisti = True

        # yeni canlı tahmin (şimdilik sadece futbol)
        if m.get("spor", "futbol") != "futbol":
            continue
        if ad not in ("STATUS_FIRST_HALF", "STATUS_SECOND_HALF"):
            continue
        for i, (a, b) in enumerate(PENCERELER):
            if not (a <= dk <= b):
                continue
            anahtar = f"{m['id']}#{i}"
            if any(t["anahtar"] == anahtar for t in tum_tahminler):
                continue
            c = adaylar(m, dk, ev, dep)
            if not c:
                continue
            metin, p, kural = max(c, key=lambda x: x[1])
            durum["tahminler"].append({
                "anahtar": anahtar, "mac_id": m["id"], "ev": m["ev"], "dep": m["dep"],
                "dakika": dk, "skor": f"{ev}-{dep}", "metin": metin, "ihtimal": round(p, 3),
                "kural": list(kural), "sonuc": None, "zaman": simd.isoformat()})
            telegram.mesaj(f"⚡ <b>CANLI</b> · {dk}′ · {m['lig']}\n{baslik(m, dk, ev, dep)}\n"
                           f"Tahmin: <b>{metin}</b> · %{p * 100:.0f}")
            degisti = True
    if kupon_kontrol(durum, dun_durum):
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
          "/basketbol – NBA + Euroleague tahminleri (önümüzdeki 24 saat)\n"
          "/buzhokeyi – NHL tahminleri (uzatmalar dahil)\n"
          "/tenis – aktif ATP/WTA turnuvalarının tahminleri\n"
          "/canlitahmin – şu an oynanan maçlardan en güvenilir canlı tahminler\n"
          "/canli – şu an takip edilen maçlar ve açık canlı tahminler\n"
          "/yardim – bu liste")


SPOR_KOMUT = {"/basketbol": "basketbol", "/buzhokeyi": "hokey", "/hokey": "hokey",
              "/tenis": "tenis"}
SPOR_BASLIK = {"basketbol": "BASKETBOL", "hokey": "BUZ HOKEYİ", "tenis": "TENİS"}
SPOR_AD = {"basketbol": "basketbol", "hokey": "buz hokeyi", "tenis": "tenis"}
ONBELLEK_SAAT = 2  # aynı spor 2 saat içinde tekrar istenirse oran hakkı harcanmaz


def komut_yolu(gun):
    return os.path.join(KAYIT, f"komut_{gun}.json")


def spor_tahmini(spor):
    """Komutla istenen spor tahminleri: oranları çek, analiz et, kaydet, gönder."""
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
        telegram.mesaj(f"⏳ {SPOR_AD[spor].capitalize()} oranları alınıyor…")
        os.environ.setdefault("ODDS_API_KEY", "-")
        import veri
        from secim import analiz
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
    sec = [m for m in k["tum"] if m.get("spor") == spor and m.get("guven")
           and zaman(m["baslama"]) > simd]
    sec.sort(key=lambda s: (s["guven"] != "GÜÇLÜ", s["baslama"]))
    if not sec:
        telegram.mesaj(f"Önümüzdeki 24 saatte {SPOR_AD[spor]} için %60 üstü tahmin yok."
                       + (" Şu an aktif tenis turnuvası yok." if spor == "tenis" else ""))
        return
    guclu = sum(s["guven"] == "GÜÇLÜ" for s in sec)
    for i in range(0, len(sec), 12):
        son_parca = i + 12 >= len(sec)
        telegram.gorsel(kart.ciz(sec[i:i + 12], f"{SPOR_BASLIK[spor]} · TAHMİNLER"),
                        f"🟢 Güçlü: {guclu}   🟠 Orta: {len(sec) - guclu}\n"
                        f"<i>Sonuçları sabahki karnede göreceksin. Bahis tavsiyesi değildir.</i>"
                        if son_parca else "")


KOMUT_ALT, KOMUT_UST, KOMUT_EN_FAZLA = 0.70, 0.95, 6


def canli_tahmin_komutu(durum):
    """Şu an oynanan maçların her biri için en güvenilir tahmini bul, en iyilerini gönder."""
    simd = simdi()
    gun = datetime.now(TR).date().isoformat()
    sonuc._onbellek.clear()
    liste = []
    for m in takip_edilecek_maclar():
        if m.get("spor", "futbol") != "futbol" or "lh" not in m:
            continue
        bas = zaman(m["baslama"])
        if not (bas <= simd <= bas + timedelta(hours=2, minutes=30)):
            continue
        o = espn_olayi(m)
        if not o:
            continue
        ad, dk, ev, dep = canli_durum(o)
        if ad == "STATUS_HALFTIME":
            dk = 45
        elif ad not in ("STATUS_FIRST_HALF", "STATUS_SECOND_HALF") or dk > 85:
            continue
        c = adaylar(m, dk, ev, dep, KOMUT_ALT, KOMUT_UST)
        if c:
            metin, p, kural = max(c, key=lambda x: x[1])
            liste.append((p, m, dk, ev, dep, metin, kural))
    if not liste:
        telegram.mesaj("Şu an takip edilen maçlarda %70 üstü canlı tahmin yok. "
                       "(Sadece sabah analiz edilen maçlar takip ediliyor.)")
        return
    liste.sort(key=lambda x: -x[0])
    liste = liste[:KOMUT_EN_FAZLA]
    yeni = False
    for p, m, dk, ev, dep, metin, kural in liste:
        if any(t["mac_id"] == m["id"] and t["metin"] == metin and t.get("sonuc") is None
               for t in durum["tahminler"]):
            continue  # aynı tahmin zaten takipte
        durum["tahminler"].append({
            "anahtar": f"{m['id']}#k{dk}", "mac_id": m["id"], "ev": m["ev"], "dep": m["dep"],
            "dakika": dk, "skor": f"{ev}-{dep}", "metin": metin, "ihtimal": round(p, 3),
            "kural": list(kural), "sonuc": None, "zaman": simd.isoformat(), "kaynak": "komut"})
        yeni = True
    telegram.gorsel(kart.canli_tahminler(
        [{"lig": m["lig"], "ev": m["ev"], "dep": m["dep"], "dk": dk, "skor": f"{ev}-{dep}",
          "metin": metin, "ihtimal": p} for p, m, dk, ev, dep, metin, _ in liste]),
        "⚡ Tahminler takibe alındı, tutunca/yatınca haber vereceğim.\n"
        "<i>Canlı oranlar genelde düşüktür. Bahis tavsiyesi değildir.</i>")
    if yeni:
        durum_kaydet(gun, durum)
        git_kaydet(f"Canlı tahmin komutu {gun}")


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
            for i in range(0, max(len(grup), 1), 12):
                telegram.gorsel(kart.ciz(grup[i:i + 12], f"{ad} · GÜNÜN SEÇİMLERİ"))
    elif k in ("/canlitahmin", "/canli_tahmin", "/ct"):
        canli_tahmin_komutu(durum)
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
        acik = [t for t in durum["tahminler"] if t.get("sonuc") is None]
        msj = "🔴 <b>Şu an oynanan</b>\n" + ("\n".join(satir) if satir else "Takipte oynanan maç yok.")
        if acik:
            msj += "\n\n⚡ <b>Açık canlı tahminler</b>\n" + "\n".join(
                f"• {t['ev']} – {t['dep']}: {t['metin']} (%{t['ihtimal'] * 100:.0f})" for t in acik)
        telegram.mesaj(msj)
    else:
        telegram.mesaj("Bu komutu tanımıyorum. /yardim yazarak komutları görebilirsin.")


def komutlari_dinle(sure, durum, ofset):
    """`sure` saniye boyunca Telegram mesajlarını bekle ve cevapla."""
    bitis = time.time() + sure
    while time.time() < bitis:
        bekle = int(min(25, max(1, bitis - time.time())))
        try:
            r = requests.get(f"{telegram.URL}/getUpdates",
                             params={"offset": ofset, "timeout": bekle}, timeout=bekle + 10)
            for u in r.json().get("result", []):
                ofset = u["update_id"] + 1
                msg = u.get("message") or {}
                if str(msg.get("chat", {}).get("id")) != str(telegram.CHAT_ID):
                    continue  # sadece sahibine cevap ver
                if msg.get("text", "").startswith("/"):
                    try:
                        komut(msg["text"], durum)
                    except Exception as e:
                        print("komut hatası:", e, file=sys.stderr)
        except Exception as e:
            print("telegram dinleme hatası:", e, file=sys.stderr)
            time.sleep(5)
    return ofset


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


def main():
    basla = time.time()
    ofset = None
    while time.time() - basla < SURE:
        try:
            sabah_rutini()
        except Exception as e:
            print("sabah rutini hatası:", e, file=sys.stderr)
        gun = datetime.now(TR).date().isoformat()
        dun = (datetime.now(TR).date() - timedelta(days=1)).isoformat()
        durum, d2 = durum_yukle(gun), durum_yukle(dun)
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


if __name__ == "__main__":
    main()
