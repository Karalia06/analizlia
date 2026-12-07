"""Her sabah çalışır: günün maçlarını analiz eder, seçimleri Telegram'a gönderir."""
import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import veri
from secim import analiz
from kart import ciz
import telegram
import kupon
import kart

TR = ZoneInfo("Europe/Istanbul")
KAYIT = os.path.join(os.path.dirname(__file__), "kayitlar")
KART_BASINA = 8  # bir görselde en fazla kaç maç (her maçta birkaç seçenek var)


def bugun_gonderildi_mi():
    gun = datetime.now(TR).strftime("%Y-%m-%d")
    return os.path.exists(os.path.join(KAYIT, f"{gun}.json"))


def main(gonder=True, zorla=False):
    if gonder and not zorla and bugun_gonderildi_mi():
        print("bugünün seçimleri zaten gönderilmiş")
        return []
    # Otomatik sadece futbol; diğer sporlar Telegram komutuyla (/basketbol, /buzhokeyi, /tenis)
    maclar = veri.gunun_maclari(24)
    sonuclar = []
    for m in maclar:
        try:
            sonuclar.append(analiz(m))
        except Exception as e:  # tek maç hatası bütün mesajı bozmasın
            print("analiz hatası", m.get("ev"), e, file=sys.stderr)
    secilen = [s for s in sonuclar if s["guven"]]
    secilen.sort(key=lambda s: (s["guven"] != "GÜÇLÜ", s["baslama"]))

    os.makedirs(KAYIT, exist_ok=True)
    gun = datetime.now(TR).strftime("%Y-%m-%d")
    kuponlar = kupon.olustur(secilen)
    sistemler = kupon.sabah_sistem(sonuclar)  # sisteme en uygun maçlar: analiz edilen tüm maçlardan
    with open(os.path.join(KAYIT, f"{gun}.json"), "w", encoding="utf-8") as fh:
        json.dump({"tarih": gun, "tum": sonuclar, "secilen": [s["id"] for s in secilen],
                   "kuponlar": kuponlar, "sistem_kuponlari": sistemler},
                  fh, ensure_ascii=False, indent=1)

    guclu = sum(s["guven"] == "GÜÇLÜ" for s in secilen)
    print(f"{len(maclar)} maç, {len(secilen)} seçim ({guclu} güçlü), kalan API hakkı: {veri.kalan_hak}")
    if not gonder:
        return secilen
    sporlar = ["futbol", "basketbol", "hokey", "tenis"]
    gonderilecek = [sp for sp in sporlar if sp == "futbol" or any(x.get("spor") == sp for x in secilen)]
    for spi, sp in enumerate(gonderilecek):
        grup = [x for x in secilen if x.get("spor", "futbol") == sp]
        parcalar = [grup[i:i + KART_BASINA] for i in range(0, len(grup), KART_BASINA)] or [[]]
        for i, p in enumerate(parcalar):
            baslik = f"{veri.SPOR_ADI[sp]} · GÜNÜN SEÇİMLERİ"
            if len(parcalar) > 1:
                baslik += f" ({i + 1}/{len(parcalar)})"
            aciklama = ""
            if spi == len(gonderilecek) - 1 and i == len(parcalar) - 1:
                aciklama = (f"🟢 Güçlü: {guclu}   🟠 Orta: {len(secilen) - guclu}\n"
                            f"<i>“En düşük oran” altındaki oranlarda oynamaya değmez. "
                            f"Bahis tavsiyesi değildir. 18+ · YEDAM 115</i>")
            if aciklama:
                aciklama += "\n📊 Maç başlayınca canlı skor/korner/kart için düğmeye bas."
            telegram.gorsel(ciz(p, baslik), aciklama, butonlar=telegram.mac_dugmeleri(p))
    kupon_gonder(kuponlar, sonuclar)
    sistem_gonder(sistemler)
    return secilen


SISTEM_NOTU = ("🎰 Sistem kuponu: bir-iki maç yatsa da kazanabilirsin; karşılığında kolon sayısı kadar "
               "yatırım yaparsın. Her maç ≈1,90-2,30 oranlı “SİSTEM” seçeneğinden seçildi.\n"
               "<i>Sistem kuponu marjı ortadan kaldırmaz, sadece riski dağıtır. Oranlar tahminidir. "
               "Bahis tavsiyesi değildir. 18+</i>")


def sistem_gonder(sistemler):
    if not sistemler:
        return
    dugmeler = telegram.mac_dugmeleri(sistemler[-1]["bacaklar"])
    telegram.gorsel(kart.sistem_kuponlari(sistemler), SISTEM_NOTU, butonlar=dugmeler)


def kupon_gonder(kuponlar, maclar):
    if not kuponlar:
        return
    import deger
    telegram.gorsel(kart.kuponlar(kuponlar, maclar),
                    KUPON_NOTU + "\n" + deger.kupon_notu([k["boyut"] for k in kuponlar]))


KUPON_NOTU = ("🎟 Kupon güveni = maçların ihtimallerinin çarpımı.\n"
              "✔️ En sağlamı 2-3 maçlık kısa kombine; 4-5'li eğlence/piyango kategorisidir.\n"
              "👕 İlk 11'ler maçtan ~1 saat önce açıklanır: kaleci/golcü eksikse o maçı çıkar.\n"
              "<i>“Asgari toplam oran” altındaki kuponda oynamaya değmez. "
              "Maç sayısı arttıkça büro payı da katlanır. Bahis tavsiyesi değildir. 18+ · YEDAM 115</i>")


if __name__ == "__main__":
    main(gonder="--gonderme" not in sys.argv, zorla="--zorla" in sys.argv)
