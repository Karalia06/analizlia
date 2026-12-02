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
    satir = 92 * S
    ust = 78 * S
    H = ust + max(len(secimler), 1) * (satir + 10 * S) + 24 * S
    img = Image.new("RGB", (G, H), ARKA)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8 * S, 8 * S, G - 8 * S, H - 8 * S), 16 * S, fill=PANEL)
    d.text((24 * S, 22 * S), baslik, font=f("Bold", 19), fill=(255, 255, 255))
    alt = f"{tarih or tarih_yazisi()} · {len(secimler)} seçim"
    d.text((24 * S, 48 * S), alt, font=f("Regular", 13), fill=(170, 176, 188))

    y = ust
    if not secimler:
        d.text((24 * S, y + 20 * S), "Bugün kriterlere uyan maç yok.",
               font=f("SemiBold", 15), fill=(220, 220, 220))
    for s in secimler:
        guclu = s["guven"] == "GÜÇLÜ"
        renk, acik = (YESIL, YESIL_A) if guclu else (TURUNCU, TURUNCU_A)
        x0, x1 = 18 * S, G - 18 * S
        d.rounded_rectangle((x0, y, x1, y + satir), 10 * S, fill=KART)
        d.rounded_rectangle((x0, y, x0 + 5 * S, y + satir), 3 * S, fill=renk)
        saat = datetime.fromisoformat(s["baslama"].replace("Z", "+00:00")).astimezone(TR)
        d.text((x0 + 16 * S, y + 10 * S), f"{saat:%H:%M} · {s['lig']}",
               font=f("Regular", 12), fill=GRI)
        isim = f"{s['ev']} – {s['dep']}"
        fi = f("Bold", 17)
        while d.textlength(isim, font=fi) > 330 * S and len(isim) > 10:
            isim = isim[:-2]
        d.text((x0 + 16 * S, y + 28 * S), isim, font=fi, fill=YAZI)
        # tahmin rozeti
        etiket = s["secim"]
        fe = f("Bold", 14)
        w = d.textlength(etiket, font=fe)
        d.rounded_rectangle((x0 + 16 * S, y + 58 * S, x0 + 16 * S + w + 16 * S, y + 82 * S),
                            5 * S, fill=acik)
        d.text((x0 + 24 * S, y + 61 * S), etiket, font=fe, fill=renk)
        # ihtimal + güven
        bx = x0 + 16 * S + w + 28 * S
        d.text((bx, y + 61 * S), f"%{s['ihtimal'] * 100:.0f} · {s['guven']}",
               font=f("SemiBold", 13), fill=renk)
        # en düşük oran
        ft = f("Regular", 11)
        t1 = "en düşük oran"
        d.text((x1 - 16 * S - d.textlength(t1, font=ft), y + 30 * S), t1, font=ft, fill=GRI)
        fo = f("Bold", 22)
        o = f"{s['en_dusuk_oran']:.2f}".replace(".", ",")
        d.text((x1 - 16 * S - d.textlength(o, font=fo), y + 46 * S), o, font=fo, fill=YAZI)
        y += satir + 10 * S
    return img
