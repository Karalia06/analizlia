"""Günün seçimlerinden 2-3-4-5 maçlı kombine kuponlar."""
import math
from datetime import datetime, timezone

BOYUTLAR = (2, 3, 4, 5)


def olustur(secilen, boyutlar=BOYUTLAR):
    """En güvenilir maçlardan kuponlar: 2'li en güvenli iki maç, 3'lü en güvenli üç maç...

    Kuponun tutma ihtimali = maç ihtimallerinin çarpımı (maçlar birbirinden bağımsız).
    Asgari toplam oran = bu ihtimalde zarar etmemek için gereken en düşük toplam oran."""
    simdi = datetime.now(timezone.utc)
    sirali = [m for m in secilen if m.get("spor", "futbol") == "futbol"
              and datetime.fromisoformat(m["baslama"].replace("Z", "+00:00")) > simdi]
    sirali.sort(key=lambda m: -m["ihtimal"])
    kuponlar = []
    for k in boyutlar:
        if len(sirali) < k:
            break
        bacak = sorted(sirali[:k], key=lambda m: m["baslama"])
        p = math.prod(m["ihtimal"] for m in bacak)
        kuponlar.append({
            "boyut": k,
            "idler": [m["id"] for m in bacak],
            "ihtimal": round(p, 4),
            "asgari_oran": math.ceil(100 / p) / 100,
        })
    return kuponlar


def durum(kupon, maclar):
    """('tuttu'|'yatti'|'bekliyor', iptal_sayisi). İptal edilen maç kupondan düşer (oran 1,00)."""
    m = {x["id"]: x for x in maclar}
    bekleyen, iptal = 0, 0
    for i in kupon["idler"]:
        x = m.get(i, {})
        d = x.get("sonuc_durum")
        if d == "iptal":
            iptal += 1
        elif d == "bitti":
            if not x.get("tuttu"):
                return "yatti", iptal
        else:
            bekleyen += 1
    if bekleyen:
        return "bekliyor", iptal
    return ("tuttu" if iptal < len(kupon["idler"]) else "iptal"), iptal


def ad(n):
    """2'li, 3'lü, 4'lü, 5'li"""
    return f"{n}'" + {2: "li", 3: "lü", 4: "lü", 5: "li", 6: "lı"}.get(n, "li")
