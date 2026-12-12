"""Günün seçimlerinden 2-3-4-5 maçlı kombine kuponlar."""
import math
from datetime import datetime, timezone

BOYUTLAR = (2, 3)   # rapor 12.12: 5'li ve üstü 0/8 → 4'lü/5'li varsayılan değil
MARJ_ESIK = 0.10   # Rehber 3 §12.1: uluslararası marjı yüksek (sığ piyasa) maçları kupona alma
KUPON_LIGLERI = {
    "soccer_turkey_super_league", "soccer_uefa_champs_league", "soccer_uefa_europa_league",
    "soccer_uefa_europa_conference_league", "soccer_epl", "soccer_spain_la_liga",
    "soccer_italy_serie_a", "soccer_germany_bundesliga", "soccer_france_ligue_one",
    "soccer_netherlands_eredivisie", "soccer_portugal_primeira_liga", "soccer_efl_champ",
}


def olustur(secilen, boyutlar=BOYUTLAR):
    """En güvenilir maçlardan kuponlar: 2'li en güvenli iki maç, 3'lü en güvenli üç maç...

    Kuponun tutma ihtimali = maç ihtimallerinin çarpımı (maçlar birbirinden bağımsız).
    Asgari toplam oran = bu ihtimalde zarar etmemek için gereken en düşük toplam oran."""
    simdi = datetime.now(timezone.utc)
    # Rehber 2 B2/B8: kombineye sadece düzenli takip edilen (veri ve kadro haberi bol) liglerden maç
    sirali = [m for m in secilen if m.get("spor", "futbol") == "futbol"
              and (not m.get("lig_kodu") or m["lig_kodu"] in KUPON_LIGLERI)
              and (m.get("pay") is None or m["pay"] <= MARJ_ESIK)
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


# ---------------------------------------------------------------- sistem kuponları
from itertools import combinations

SISTEMLER = [((2,), 3)]   # rapor 12.12: sistemler 1/9 → yalnız 3'ten 2 (4'ten 3, 5'ten 3-4 kaldırıldı)
IDDAA_PAYI = 0.90


def en_az_tutma(ps, k):
    """Bağımsız ayaklarda en az k tanesinin tutma ihtimali."""
    dp = [1.0] + [0.0] * len(ps)
    for p in ps:
        for j in range(len(ps), 0, -1):
            dp[j] = dp[j] * (1 - p) + dp[j - 1] * p
        dp[0] *= 1 - p
    return sum(dp[k:])


def sistem_hesapla(bacaklar, ks):
    """bacaklar: [{'p', 'oran'}], ks: kolon boyları. Kolon başına 1 birim yatırım."""
    n = len(bacaklar)
    kolonlar = [c for k in ks for c in combinations(range(n), k)]
    kolon = len(kolonlar)
    oran = [b["oran"] for b in bacaklar]
    # en kötü kazanç: en düşük oranlı en küçük kolon tutar
    kmin = min(ks)
    en_dusuk = sorted(oran)[:kmin]
    min_kat = math.prod(en_dusuk) / kolon
    max_kat = sum(math.prod(oran[i] for i in c) for c in kolonlar) / kolon
    beklenen = sum(math.prod(bacaklar[i]["p"] * oran[i] for i in c) for c in kolonlar) / kolon
    return {"kolon": kolon, "p_kazanc": en_az_tutma([b["p"] for b in bacaklar], kmin),
            "min_kat": round(min_kat, 2), "max_kat": round(max_kat, 2),
            "beklenen": round(beklenen, 3)}


def sistem_ad(ks, n):
    return f"SİSTEM {'-'.join(str(k) for k in ks)}/{n}"


def sistem_olustur(bacak_havuzu):
    """bacak_havuzu: [{'id', 'metin', 'p', 'oran', ...}] (her maçtan bir sistem seçeneği).
    En yüksek ihtimallilerden 3'ten 2, 4'ten 3 ve 5'ten 3-4 sistem kuponları."""
    havuz = sorted(bacak_havuzu, key=lambda b: -b["p"])
    out = []
    for ks, n in SISTEMLER:
        if len(havuz) < n:
            break
        bacaklar = havuz[:n]
        out.append({"ad": sistem_ad(ks, n), "ks": list(ks), "n": n, "bacaklar": bacaklar,
                    **sistem_hesapla(bacaklar, ks)})
    return out


def sabah_sistem(secilen):
    """Sabah seçimlerinden: her maçın 'sistem' seçeneği (≈1,90-2,30) ile sistem kuponları."""
    simdi = datetime.now(timezone.utc)
    havuz = []
    for m in secilen:
        if m.get("spor", "futbol") != "futbol" or m.get("lig_kodu") not in KUPON_LIGLERI:
            continue
        if m.get("pay") is not None and m["pay"] > MARJ_ESIK:
            continue
        if datetime.fromisoformat(m["baslama"].replace("Z", "+00:00")) <= simdi:
            continue
        s = next((x for x in m.get("secenekler", []) if x.get("sistem")), None)
        if s:
            havuz.append({"id": m["id"], "ev": m["ev"], "dep": m["dep"], "baslama": m["baslama"],
                          "metin": s["metin"], "p": s["p"], "oran": IDDAA_PAYI / s["p"]})
    return sistem_olustur(havuz)


def sistem_durum(kp, sonuclar):
    """sonuclar: {mac_id: True/False}. ('kazandi'|'kaybetti'|'bekliyor', tutan, kazanc_kat)"""
    r = [sonuclar.get(b["id"]) for b in kp["bacaklar"]]
    tutan = sum(1 for x in r if x)
    yatan = sum(1 for x in r if x is False)
    kmin = min(kp["ks"])
    if kp["n"] - yatan < kmin:
        return "kaybetti", tutan, 0.0
    if None in r:
        return "bekliyor", tutan, 0.0
    oran = [b["oran"] for b in kp["bacaklar"]]
    tut = [i for i, x in enumerate(r) if x]
    kazanc = sum(math.prod(oran[i] for i in c) for k in kp["ks"] for c in combinations(tut, k))
    return "kazandi", tutan, round(kazanc / kp["kolon"], 2)
