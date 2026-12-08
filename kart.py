"""Telegram'a gönderilecek 'Günün Seçimleri' görsel kartı."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo
from PIL import Image, ImageDraw, ImageFont

TR = ZoneInfo("Europe/Istanbul")
KLASOR = os.path.join(os.path.dirname(__file__), "fonts")
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz",
         "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

S = 2  # ölçek (keskin görüntü için)
G = 560 * S
ARKA, PANEL, KART = (17, 20, 26), (28, 33, 42), (255, 255, 255)
YESIL, YESIL_A = (22, 135, 74), (226, 245, 233)
TURUNCU, TURUNCU_A = (204, 120, 20), (253, 240, 222)
YAZI, GRI = (25, 28, 34), (120, 126, 138)


def f(ad, boy):
    return ImageFont.truetype(os.path.join(KLASOR, f"Inter-{ad}.otf"), boy * S)


def tarih_yazisi(t=None):
    t = t or datetime.now(TR)
    return f"{t.day} {AYLAR[t.month - 1]} {GUNLER[t.weekday()]}"


def ciz(secimler, baslik="FUTBOL · GÜNÜN SEÇİMLERİ", tarih=None):
    """Her maç ayrı kutuda; altında farklı bahis seçenekleri (ilk satır botun seçimi)."""
    def secs(s):
        return s.get("secenekler") or [{"metin": s.get("secim_metin") or s["secim"],
                                         "p": s["ihtimal"], "en_dusuk": s["en_dusuk_oran"]}]
    bas_h, opt_h, bosluk = 58 * S, 30 * S, 10 * S
    ust = 78 * S
    H = ust + sum(bas_h + len(secs(s)) * opt_h + 10 * S + bosluk for s in secimler) + 24 * S
    if not secimler:
        H = ust + 70 * S
    img = Image.new("RGB", (G, H), ARKA)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * S, 8 * S, G - 8 * S, H - 8 * S), 16 * S, fill=PANEL)
    d.text((24 * S, 22 * S), baslik, font=f("Bold", 19), fill=(255, 255, 255))
    alt = f"{tarih or tarih_yazisi()} · {len(secimler)} maç · ★ botun seçimi"
    d.text((24 * S, 48 * S), alt, font=f("Regular", 13), fill=(170, 176, 188))
    y = ust
    if not secimler:
        d.text((24 * S, y + 20 * S), "Bugün kriterlere uyan maç yok.",
               font=f("SemiBold", 15), fill=(220, 220, 220))
    x0, x1 = 18 * S, G - 18 * S
    for s in secimler:
        sl = secs(s)
        h = bas_h + len(sl) * opt_h + 10 * S
        guclu = s["guven"] == "GÜÇLÜ"
        renk = YESIL if guclu else TURUNCU
        d.rounded_rectangle((x0, y, x1, y + h), 10 * S, fill=KART)
        d.rounded_rectangle((x0, y, x0 + 5 * S, y + h), 3 * S, fill=renk)
        saat = datetime.fromisoformat(s["baslama"].replace("Z", "+00:00")).astimezone(TR)
        ek = " · uzatmalar dahil" if s.get("spor") == "hokey" else ""
        d.text((x0 + 16 * S, y + 9 * S), f"{saat:%H:%M} · {s['lig']}{ek}", font=f("Regular", 12), fill=GRI)
        isim = f"{s['ev']} – {s['dep']}"
        fi = f("Bold", 16)
        if d.textlength(isim, font=fi) > 480 * S:
            while d.textlength(isim + "…", font=fi) > 480 * S and len(isim) > 10:
                isim = isim[:-1]
            isim = isim.rstrip() + "…"
        d.text((x0 + 16 * S, y + 27 * S), isim, font=fi, fill=YAZI)
        ft = f("Regular", 10)
        d.text((x1 - 16 * S - d.textlength("en düşük oran", font=ft), y + 12 * S), "en düşük oran",
               font=ft, fill=GRI)
        yy = y + bas_h
        for i, o in enumerate(sl):
            ana = i == 0
            if ana:
                r, a = renk, (YESIL_A if guclu else TURUNCU_A)
            elif o.get("sistem"):
                r, a = MAVI, MAVI_A
            elif o.get("surpriz"):
                r, a = MOR, MOR_A
            elif o.get("yuksek"):
                r, a = TURUNCU, TURUNCU_A
            else:
                r, a = (90, 98, 112), (238, 241, 245)
            etiket = ("★ " if ana else "") + o["metin"]
            fe = f("Bold" if ana else "SemiBold", 13)
            while d.textlength(etiket, font=fe) > 250 * S and len(etiket) > 8:
                etiket = etiket[:-2]
            w = d.textlength(etiket, font=fe)
            d.rounded_rectangle((x0 + 16 * S, yy, x0 + 28 * S + w, yy + 23 * S), 5 * S, fill=a)
            d.text((x0 + 22 * S, yy + 3 * S), etiket, font=fe, fill=r)
            ek = ("  · 1,50+" if o.get("yuksek") and not ana else "  · SİSTEM" if o.get("sistem")
                  else "  · SÜRPRİZ" if o.get("surpriz") else "")
            d.text((x0 + 40 * S + w, yy + 4 * S), f"%{o['p'] * 100:.0f}{ek}", font=f("SemiBold", 13), fill=r)
            fo = f("Bold", 14)
            if o.get("sistem") or o.get("surpriz"):
                ot = f"≈{o.get('iddaa') or 0.9 / o['p']:.2f}".replace(".", ",")
            else:
                ot = f"{o['en_dusuk']:.2f}".replace(".", ",")
            d.text((x1 - 16 * S - d.textlength(ot, font=fo), yy + 3 * S), ot, font=fo, fill=YAZI)
            yy += opt_h
        y += h + bosluk
    return img


KIRMIZI, KIRMIZI_A = (200, 50, 50), (252, 228, 228)


def _isaret(d, x, y, tuttu, r=11):
    """Yeşil tik ya da kırmızı çarpı (yazı tipine bağımlı olmasın diye çiziliyor)."""
    r *= S
    renk = YESIL if tuttu else KIRMIZI
    d.ellipse((x, y, x + 2 * r, y + 2 * r), fill=renk)
    w = int(2.6 * S)
    if tuttu:
        d.line([(x + r * 0.55, y + r * 1.05), (x + r * 0.9, y + r * 1.4), (x + r * 1.5, y + r * 0.65)],
               fill="white", width=w, joint="curve")
    else:
        a, b = r * 0.65, r * 1.35
        d.line([(x + a, y + a), (x + b, y + b)], fill="white", width=w)
        d.line([(x + b, y + a), (x + a, y + b)], fill="white", width=w)


def karne(satirlar, ozet, tarih):
    """satirlar: [{ev, dep, secim, guven, skor, tuttu}], ozet: {GÜÇLÜ:(t,n), ORTA:(t,n)}"""
    satir = 54 * S
    ust = 176 * S
    H = ust + max(len(satirlar), 1) * (satir + 6 * S) + 24 * S
    img = Image.new("RGB", (G, H), ARKA)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * S, 8 * S, G - 8 * S, H - 8 * S), 16 * S, fill=PANEL)
    d.text((24 * S, 22 * S), "DÜNÜN KARNESİ", font=f("Bold", 19), fill=(255, 255, 255))
    d.text((24 * S, 48 * S), tarih, font=f("Regular", 13), fill=(170, 176, 188))
    # özet kutuları
    kw = (G - 18 * S * 2 - 12 * S) // 2
    for i, (ad, renk, acik) in enumerate((("GÜÇLÜ", YESIL, YESIL_A), ("ORTA", TURUNCU, TURUNCU_A))):
        t, n = ozet.get(ad, (0, 0))
        x0 = 18 * S + i * (kw + 12 * S)
        d.rounded_rectangle((x0, 76 * S, x0 + kw, 160 * S), 12 * S, fill=acik)
        d.text((x0 + 16 * S, 86 * S), ad, font=f("Bold", 13), fill=renk)
        d.text((x0 + 16 * S, 106 * S), f"{t}/{n}", font=f("Bold", 32), fill=YAZI)
        yuzde = f"%{100 * t / n:.0f}" if n else "–"
        fy = f("Bold", 20)
        d.text((x0 + kw - 16 * S - d.textlength(yuzde, font=fy), 116 * S), yuzde, font=fy, fill=renk)
    y = ust
    if not satirlar:
        d.text((24 * S, y + 10 * S), "Dün sonuçlanan seçim yok.", font=f("SemiBold", 15),
               fill=(220, 220, 220))
    for s in satirlar:
        x0, x1 = 18 * S, G - 18 * S
        d.rounded_rectangle((x0, y, x1, y + satir), 10 * S, fill=KART)
        _isaret(d, x0 + 12 * S, y + 16 * S, s["tuttu"])
        isim = f"{s['ev']} – {s['dep']}"
        fi = f("SemiBold", 14)
        if d.textlength(isim, font=fi) > 300 * S:
            while d.textlength(isim + "…", font=fi) > 300 * S and len(isim) > 10:
                isim = isim[:-1]
            isim = isim.rstrip() + "…"
        d.text((x0 + 44 * S, y + 8 * S), isim, font=fi, fill=YAZI)
        renk = YESIL if s["guven"] == "GÜÇLÜ" else TURUNCU
        alt = f"{s.get('secim_metin') or s['secim']} · %{s['ihtimal'] * 100:.0f}"
        if s.get("spor", "futbol") != "futbol":
            alt += f" · {s.get('lig', '')}"
        d.text((x0 + 44 * S, y + 29 * S), alt,
               font=f("SemiBold", 12), fill=renk)
        fs = f("Bold", 20)
        d.text((x1 - 16 * S - d.textlength(s["skor"], font=fs), y + 14 * S), s["skor"],
               font=fs, fill=YAZI)
        y += satir + 6 * S
    return img


ADLAR = {2: "2'Lİ KUPON", 3: "3'LÜ KUPON", 4: "4'LÜ KUPON · EĞLENCE", 5: "5'Lİ KUPON · EĞLENCE"}


def kuponlar(kuponlar, maclar, tarih=None, durumlar=None, baslik="GÜNÜN KUPONLARI"):
    """Her kupon ayrı kutuda: üstte kupon güveni (yeşil çubuk), altında maçlar ve kendi güvenleri.
    durumlar: {boyut: 'tuttu'|'yatti'} verilirse kutu köşesine sonuç yazılır."""
    m = {x["id"]: x for x in maclar}
    satir = 46 * S
    bas_h = 92 * S
    ust = 78 * S
    bosluk = 14 * S
    H = ust + sum(bas_h + len(k["idler"]) * satir + 12 * S + bosluk for k in kuponlar) + 14 * S
    if not kuponlar:
        H = ust + 70 * S
    img = Image.new("RGB", (G, H), ARKA)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * S, 8 * S, G - 8 * S, H - 8 * S), 16 * S, fill=PANEL)
    d.text((24 * S, 22 * S), baslik, font=f("Bold", 19), fill=(255, 255, 255))
    d.text((24 * S, 48 * S), f"{tarih or tarih_yazisi()} · kombine", font=f("Regular", 13),
           fill=(170, 176, 188))
    if not kuponlar:
        d.text((24 * S, ust + 16 * S), "Bugün kupon için yeterli seçim yok.",
               font=f("SemiBold", 15), fill=(220, 220, 220))
    y = ust
    x0, x1 = 18 * S, G - 18 * S
    for k in kuponlar:
        h = bas_h + len(k["idler"]) * satir + 12 * S
        d.rounded_rectangle((x0, y, x1, y + h), 12 * S, fill=KART)
        # başlık + güven
        d.text((x0 + 16 * S, y + 12 * S), ADLAR.get(k["boyut"], f"{k['boyut']}'li KUPON"),
               font=f("Bold", 15), fill=YAZI)
        yuzde = f"%{k['ihtimal'] * 100:.0f}"
        fy = f("Bold", 22)
        d.text((x1 - 16 * S - d.textlength(yuzde, font=fy), y + 8 * S), yuzde, font=fy, fill=YESIL)
        ft = f("Regular", 11)
        d.text((x1 - 16 * S - d.textlength("kupon güveni", font=ft) - d.textlength(yuzde, font=fy)
                - 8 * S, y + 17 * S), "kupon güveni", font=ft, fill=GRI)
        # yeşil güven çubuğu
        cy = y + 42 * S
        d.rounded_rectangle((x0 + 16 * S, cy, x1 - 16 * S, cy + 10 * S), 5 * S, fill=(232, 236, 240))
        dolu = x0 + 16 * S + int((x1 - x0 - 32 * S) * k["ihtimal"])
        d.rounded_rectangle((x0 + 16 * S, cy, max(dolu, x0 + 26 * S), cy + 10 * S), 5 * S, fill=YESIL)
        # oran / sonuç
        alt = f"Asgari toplam oran: {k['asgari_oran']:.2f}".replace(".", ",")
        d.text((x0 + 16 * S, y + 60 * S), alt, font=f("SemiBold", 12), fill=GRI)
        if durumlar and k["boyut"] in durumlar:
            sn = durumlar[k["boyut"]]
            renk = YESIL if sn == "tuttu" else KIRMIZI
            t = "TUTTU" if sn == "tuttu" else "YATTI"
            fs = f("Bold", 13)
            d.text((x1 - 16 * S - d.textlength(t, font=fs), y + 60 * S), t, font=fs, fill=renk)
        d.line((x0 + 16 * S, y + bas_h - 8 * S, x1 - 16 * S, y + bas_h - 8 * S),
               fill=(232, 236, 240), width=S)
        # maçlar
        yy = y + bas_h
        for i in k["idler"]:
            mc = m.get(i)
            if not mc:
                continue
            saat = datetime.fromisoformat(mc["baslama"].replace("Z", "+00:00")).astimezone(TR)
            isim = f"{mc['ev']} – {mc['dep']}"
            fi = f("SemiBold", 13)
            if d.textlength(isim, font=fi) > 330 * S:
                while d.textlength(isim + "…", font=fi) > 330 * S and len(isim) > 10:
                    isim = isim[:-1]
                isim = isim.rstrip() + "…"
            d.text((x0 + 16 * S, yy), isim, font=fi, fill=YAZI)
            renk = YESIL if mc["guven"] == "GÜÇLÜ" else TURUNCU
            d.text((x0 + 16 * S, yy + 19 * S),
                   f"{saat:%H:%M} · {mc.get('secim_metin') or mc['secim']}",
                   font=f("Regular", 12), fill=GRI)
            p = f"%{mc['ihtimal'] * 100:.0f}"
            fp = f("Bold", 15)
            d.text((x1 - 16 * S - d.textlength(p, font=fp), yy + 8 * S), p, font=fp, fill=renk)
            yy += satir
        y += h + bosluk
    return img


def canli_tahminler(liste):
    """Şu an oynanan maçlardan en güvenilir canlı tahminler: her tahmin ayrı kutuda."""
    kutu = 96 * S
    ust = 78 * S
    H = ust + len(liste) * (kutu + 12 * S) + 14 * S
    img = Image.new("RGB", (G, H), ARKA)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * S, 8 * S, G - 8 * S, H - 8 * S), 16 * S, fill=PANEL)
    d.text((24 * S, 22 * S), "CANLI · EN GÜVENİLİR TAHMİNLER", font=f("Bold", 19), fill=(255, 255, 255))
    d.text((24 * S, 48 * S), datetime.now(TR).strftime("%H:%M") + " itibarıyla",
           font=f("Regular", 13), fill=(170, 176, 188))
    x0, x1 = 18 * S, G - 18 * S
    y = ust
    for t in liste:
        d.rounded_rectangle((x0, y, x1, y + kutu), 12 * S, fill=KART)
        d.text((x0 + 16 * S, y + 10 * S), f"{t['dk']}′ · {t['lig']}", font=f("Regular", 12), fill=GRI)
        isim = f"{t['ev']}  {t['skor']}  {t['dep']}"
        fi = f("Bold", 15)
        if d.textlength(isim, font=fi) > 380 * S:
            while d.textlength(isim + "…", font=fi) > 380 * S and len(isim) > 10:
                isim = isim[:-1]
            isim = isim.rstrip() + "…"
        d.text((x0 + 16 * S, y + 28 * S), isim, font=fi, fill=YAZI)
        d.text((x0 + 16 * S, y + 50 * S), t["metin"], font=f("SemiBold", 13), fill=YESIL)
        p = f"%{t['ihtimal'] * 100:.0f}"
        fp = f("Bold", 22)
        d.text((x1 - 16 * S - d.textlength(p, font=fp), y + 22 * S), p, font=fp, fill=YESIL)
        cy = y + 74 * S
        d.rounded_rectangle((x0 + 16 * S, cy, x1 - 16 * S, cy + 8 * S), 4 * S, fill=(232, 236, 240))
        dolu = x0 + 16 * S + int((x1 - x0 - 32 * S) * t["ihtimal"])
        d.rounded_rectangle((x0 + 16 * S, cy, dolu, cy + 8 * S), 4 * S, fill=YESIL)
        y += kutu + 12 * S
    return img


def canli_kuponlar(kuponlar, baslik="CANLI KUPONLAR"):
    """Canlı kuponlar: her kupon ayrı kutuda, üstte kupon güveni (yeşil çubuk), altta bacaklar."""
    satir = 46 * S
    bas_h = 92 * S
    ust = 78 * S
    bosluk = 14 * S
    H = ust + sum(bas_h + len(k["gorunum"]) * satir + 12 * S + bosluk for k in kuponlar) + 14 * S
    img = Image.new("RGB", (G, H), ARKA)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * S, 8 * S, G - 8 * S, H - 8 * S), 16 * S, fill=PANEL)
    d.text((24 * S, 22 * S), baslik, font=f("Bold", 19), fill=(255, 255, 255))
    d.text((24 * S, 48 * S), datetime.now(TR).strftime("%H:%M") + " itibarıyla · kombine",
           font=f("Regular", 13), fill=(170, 176, 188))
    x0, x1 = 18 * S, G - 18 * S
    y = ust
    for k in kuponlar:
        h = bas_h + len(k["gorunum"]) * satir + 12 * S
        d.rounded_rectangle((x0, y, x1, y + h), 12 * S, fill=KART)
        d.text((x0 + 16 * S, y + 12 * S), ADLAR.get(k["boyut"], f"{k['boyut']}'li KUPON"),
               font=f("Bold", 15), fill=YAZI)
        yuzde = f"%{k['ihtimal'] * 100:.0f}"
        fy = f("Bold", 22)
        d.text((x1 - 16 * S - d.textlength(yuzde, font=fy), y + 8 * S), yuzde, font=fy, fill=YESIL)
        ft = f("Regular", 11)
        d.text((x1 - 16 * S - d.textlength("kupon güveni", font=ft) - d.textlength(yuzde, font=fy)
                - 8 * S, y + 17 * S), "kupon güveni", font=ft, fill=GRI)
        cy = y + 42 * S
        d.rounded_rectangle((x0 + 16 * S, cy, x1 - 16 * S, cy + 10 * S), 5 * S, fill=(232, 236, 240))
        dolu = x0 + 16 * S + int((x1 - x0 - 32 * S) * k["ihtimal"])
        d.rounded_rectangle((x0 + 16 * S, cy, max(dolu, x0 + 26 * S), cy + 10 * S), 5 * S, fill=YESIL)
        yazi = f"Asgari toplam oran: {k['asgari_oran']:.2f}".replace(".", ",")
        if k.get("tahmini_oran"):
            yazi = f"Tahmini toplam oran ≈ {k['tahmini_oran']:.2f}".replace(".", ",")
        d.text((x0 + 16 * S, y + 60 * S), yazi, font=f("SemiBold", 12), fill=GRI)
        d.line((x0 + 16 * S, y + bas_h - 8 * S, x1 - 16 * S, y + bas_h - 8 * S),
               fill=(232, 236, 240), width=S)
        yy = y + bas_h
        for b in k["gorunum"]:
            fi = f("SemiBold", 13)
            isim = b["baslik"]
            if d.textlength(isim, font=fi) > 330 * S:
                while d.textlength(isim + "…", font=fi) > 330 * S and len(isim) > 10:
                    isim = isim[:-1]
                isim = isim.rstrip() + "…"
            d.text((x0 + 16 * S, yy), isim, font=fi, fill=YAZI)
            d.text((x0 + 16 * S, yy + 19 * S), b["alt"], font=f("Regular", 12), fill=GRI)
            p = f"%{b['ihtimal'] * 100:.0f}"
            fp = f("Bold", 15)
            d.text((x1 - 16 * S - d.textlength(p, font=fp), yy + 8 * S), p, font=fp, fill=YESIL)
            yy += satir
        y += h + bosluk
    return img


def canli_secenekler(maclar, baslik="CANLI · MAÇ SEÇENEKLERİ"):
    """Canlı: her maç ayrı kutuda, altında farklı bahis seçenekleri (yüzde + tahmini oran)."""
    bas_h, opt_h, bosluk = 58 * S, 30 * S, 10 * S
    ust = 78 * S
    ek_h = lambda m: 18 * S if m.get("gerekce") else 0
    H = ust + sum(bas_h + ek_h(m) + len(m["secenekler"]) * opt_h + 10 * S + bosluk for m in maclar) + 24 * S
    img = Image.new("RGB", (G, H), ARKA)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * S, 8 * S, G - 8 * S, H - 8 * S), 16 * S, fill=PANEL)
    d.text((24 * S, 22 * S), baslik, font=f("Bold", 19), fill=(255, 255, 255))
    d.text((24 * S, 48 * S), datetime.now(TR).strftime("%H:%M") + " itibarıyla · istediğini seç",
           font=f("Regular", 13), fill=(170, 176, 188))
    x0, x1 = 18 * S, G - 18 * S
    y = ust
    for m in maclar:
        h = bas_h + ek_h(m) + len(m["secenekler"]) * opt_h + 10 * S
        d.rounded_rectangle((x0, y, x1, y + h), 10 * S, fill=KART)
        d.rounded_rectangle((x0, y, x0 + 5 * S, y + h), 3 * S, fill=YESIL)
        zaman = m.get("zaman") or f"{m['dk']}′"
        d.text((x0 + 16 * S, y + 9 * S), f"{zaman} · {m['lig']}", font=f("Regular", 12), fill=GRI)
        isim = f"{m['ev']}  {m['skor']}  {m['dep']}"
        fi = f("Bold", 16)
        if d.textlength(isim, font=fi) > 480 * S:
            while d.textlength(isim + "…", font=fi) > 480 * S and len(isim) > 10:
                isim = isim[:-1]
            isim = isim.rstrip() + "…"
        d.text((x0 + 16 * S, y + 27 * S), isim, font=fi, fill=YAZI)
        ft = f("Regular", 10)
        d.text((x1 - 16 * S - d.textlength("≈ oran", font=ft), y + 12 * S), "≈ oran", font=ft, fill=GRI)
        yy = y + bas_h
        if m.get("gerekce"):
            g_ = m["gerekce"]
            fg = f("Regular", 11)
            while d.textlength(g_, font=fg) > (x1 - x0 - 32 * S) and len(g_) > 10:
                g_ = g_[:-2]
            d.text((x0 + 16 * S, yy - 6 * S), g_, font=fg, fill=GRI)
            yy += ek_h(m)
        for o in m["secenekler"]:
            fe = f("SemiBold", 13)
            etiket = o["metin"]
            while d.textlength(etiket, font=fe) > 300 * S and len(etiket) > 8:
                etiket = etiket[:-2]
            w = d.textlength(etiket, font=fe)
            yk = o.get("yuksek")
            rr, aa = ((MAVI, MAVI_A) if o.get("sistem") else (MOR, MOR_A) if o.get("surpriz")
                      else (TURUNCU, TURUNCU_A) if yk else (YESIL, YESIL_A))
            d.rounded_rectangle((x0 + 16 * S, yy, x0 + 28 * S + w, yy + 23 * S), 5 * S, fill=aa)
            d.text((x0 + 22 * S, yy + 3 * S), etiket, font=fe, fill=rr)
            d.text((x0 + 40 * S + w, yy + 4 * S),
                   f"%{o['p'] * 100:.0f}" + ("  · 1,50+" if yk else "  · SİSTEM" if o.get("sistem")
                                             else "  · SÜRPRİZ" if o.get("surpriz") else ""),
                   font=f("SemiBold", 13), fill=GRI if rr == YESIL else rr)
            fo = f("Bold", 14)
            ot = f"{o['oran']:.2f}".replace(".", ",")
            d.text((x1 - 16 * S - d.textlength(ot, font=fo), yy + 3 * S), ot, font=fo, fill=YAZI)
            yy += opt_h
        y += h + bosluk
    return img


MAVI, MAVI_A = (37, 99, 190), (226, 236, 252)
MOR, MOR_A = (140, 60, 170), (243, 230, 248)


def sistem_kuponlari(kuponlar, baslik="SİSTEM KUPONLARI"):
    """Her sistem kuponu ayrı kutuda: üstte kazanma ihtimali (yeşil çubuk), kolon ve kazanç,
    altında maçlar (her birinin yüzdesi ve ≈ oranı)."""
    satir, bas_h, bosluk, ust = 46 * S, 112 * S, 14 * S, 78 * S
    H = ust + sum(bas_h + len(k["bacaklar"]) * satir + 12 * S + bosluk for k in kuponlar) + 14 * S
    img = Image.new("RGB", (G, H), ARKA)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * S, 8 * S, G - 8 * S, H - 8 * S), 16 * S, fill=PANEL)
    d.text((24 * S, 22 * S), baslik, font=f("Bold", 19), fill=(255, 255, 255))
    d.text((24 * S, 48 * S), f"{tarih_yazisi()} · maç başına ≈1,90-2,30 oran",
           font=f("Regular", 13), fill=(170, 176, 188))
    x0, x1 = 18 * S, G - 18 * S
    y = ust
    for k in kuponlar:
        h = bas_h + len(k["bacaklar"]) * satir + 12 * S
        d.rounded_rectangle((x0, y, x1, y + h), 12 * S, fill=KART)
        d.text((x0 + 16 * S, y + 12 * S), k["ad"], font=f("Bold", 15), fill=MAVI)
        yuzde = f"%{k['p_kazanc'] * 100:.0f}"
        fy = f("Bold", 22)
        d.text((x1 - 16 * S - d.textlength(yuzde, font=fy), y + 8 * S), yuzde, font=fy, fill=YESIL)
        ft = f("Regular", 11)
        etiket = f"en az {min(k['ks'])} tutma ihtimali"
        d.text((x1 - 24 * S - d.textlength(yuzde, font=fy) - d.textlength(etiket, font=ft),
                y + 17 * S), etiket, font=ft, fill=GRI)
        cy = y + 42 * S
        d.rounded_rectangle((x0 + 16 * S, cy, x1 - 16 * S, cy + 10 * S), 5 * S, fill=(232, 236, 240))
        dolu = x0 + 16 * S + int((x1 - x0 - 32 * S) * k["p_kazanc"])
        d.rounded_rectangle((x0 + 16 * S, cy, max(dolu, x0 + 26 * S), cy + 10 * S), 5 * S, fill=YESIL)
        v = lambda x: f"{x:.2f}".replace(".", ",")
        d.text((x0 + 16 * S, y + 60 * S),
               f"{k['kolon']} kolon · {min(k['ks'])} tutarsa ≈ {v(k['min_kat'])}x · "
               f"hepsi tutarsa ≈ {v(k['max_kat'])}x", font=f("SemiBold", 12), fill=YAZI)
        d.text((x0 + 16 * S, y + 80 * S),
               f"(x = yatırılan toplam tutarın katı · uzun vadede geri dönüş %{k['beklenen'] * 100:.0f})",
               font=f("Regular", 11), fill=GRI)
        d.line((x0 + 16 * S, y + bas_h - 8 * S, x1 - 16 * S, y + bas_h - 8 * S),
               fill=(232, 236, 240), width=S)
        yy = y + bas_h
        for b in k["bacaklar"]:
            isim = b.get("baslik") or f"{b['ev']} – {b['dep']}"
            fi = f("SemiBold", 13)
            if d.textlength(isim, font=fi) > 330 * S:
                while d.textlength(isim + "…", font=fi) > 330 * S and len(isim) > 10:
                    isim = isim[:-1]
                isim = isim.rstrip() + "…"
            d.text((x0 + 16 * S, yy), isim, font=fi, fill=YAZI)
            if b.get("alt"):
                alt = b["alt"]
            else:
                saat = datetime.fromisoformat(b["baslama"].replace("Z", "+00:00")).astimezone(TR)
                alt = f"{saat:%H:%M} · {b['metin']} · ≈ {v(b['oran'])}"
            d.text((x0 + 16 * S, yy + 19 * S), alt, font=f("Regular", 12), fill=GRI)
            p = f"%{b['p'] * 100:.0f}"
            fp = f("Bold", 15)
            d.text((x1 - 16 * S - d.textlength(p, font=fp), yy + 8 * S), p, font=fp, fill=MAVI)
            yy += satir
        y += h + bosluk
    return img
