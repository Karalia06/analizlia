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

TR = ZoneInfo("Europe/Istanbul")
KAYIT = os.path.join(os.path.dirname(__file__), "kayitlar")
KART_BASINA = 12  # bir görselde en fazla kaç maç


def main(gonder=True):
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
    with open(os.path.join(KAYIT, f"{gun}.json"), "w", encoding="utf-8") as fh:
        json.dump({"tarih": gun, "tum": sonuclar, "secilen": [s["id"] for s in secilen]},
                  fh, ensure_ascii=False, indent=1)

    guclu = sum(s["guven"] == "GÜÇLÜ" for s in secilen)
    print(f"{len(maclar)} maç, {len(secilen)} seçim ({guclu} güçlü), kalan API hakkı: {veri.kalan_hak}")
    if not gonder:
        return secilen
    parcalar = [secilen[i:i + KART_BASINA] for i in range(0, len(secilen), KART_BASINA)] or [[]]
    for i, p in enumerate(parcalar):
        baslik = "FUTBOL · GÜNÜN SEÇİMLERİ"
        if len(parcalar) > 1:
            baslik += f" ({i + 1}/{len(parcalar)})"
        aciklama = ""
        if i == len(parcalar) - 1:
            aciklama = (f"🟢 Güçlü: {guclu}   🟠 Orta: {len(secilen) - guclu}\n"
                        f"<i>“En düşük oran” altındaki oranlarda oynamaya değmez. "
                        f"Bahis tavsiyesi değildir.</i>")
        telegram.gorsel(ciz(p, baslik), aciklama)
    return secilen


if __name__ == "__main__":
    main(gonder="--gonderme" not in sys.argv)
