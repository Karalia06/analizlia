"""Rehberden: 'tahmin değil fiyat'. Beklenen değer (EV), adil oran, Kelly ve kombine marjı."""
import math

IDDAA_GERI_ODEME = 0.88   # iddaa'da tipik geri ödeme (overround ~%13,7 → 1/1,137)


def ev(p, oran):
    """Birim bahis başına beklenen değer: p × O − 1"""
    return p * oran - 1


def kelly(p, oran, kesir=0.25, tavan=0.02):
    """Çeyrek Kelly, kasanın en fazla %2'si. Avantaj yoksa 0."""
    b = oran - 1
    if b <= 0:
        return 0.0
    f = (b * p - (1 - p)) / b
    return max(0.0, min(tavan, f * kesir))


def kombine_geri_donus(n, r=IDDAA_GERI_ODEME):
    """n maçlık kuponun uzun vadeli geri ödemesi (her ayak r): rⁿ"""
    return r ** n


def kupon_notu(boyutlar):
    parca = " · ".join(f"{n}'{'li' if n in (2, 5) else 'lü'} %{kombine_geri_donus(n) * 100:.0f}"
                       for n in boyutlar)
    return (f"📉 iddaa marjıyla uzun vadede paranın geri dönen kısmı: {parca}. "
            f"Maç sayısı arttıkça marj katlanır.")


def _s(x, n=2):
    return f"{x:.{n}f}".replace(".", ",")


def _yuzde(x, isaretli=False):
    return ("%+" if False else "%") + (f"{x * 100:+.1f}" if isaretli else f"{x * 100:.1f}").replace(".", ",")


VERGI_ESIK = 66935      # 2026: ikramiyenin bu tutarı aşan kısmından %20 vergi
VERGI_ORAN = 0.20
ESIK_MAC_ONCESI = 0.03  # Rehber 3 §12.3: maç öncesi en az +%3 EV
ESIK_CANLI = 0.05       # canlıda daha yüksek belirsizlik: en az +%5 EV


def vergili_odeme(tutar, oran):
    odeme = tutar * oran
    return odeme - max(0.0, odeme - VERGI_ESIK) * VERGI_ORAN


def ev_metni(ayaklar, canli=False, tutar=None):
    """ayaklar: [(oran, p)]. Tek bahis ya da kombine için açıklamalı sonuç.
    canli=True: eşik +%5. tutar verilirse büyük ikramiye vergisi hesaba katılır."""
    toplam_oran = math.prod(o for o, _ in ayaklar)
    p = math.prod(q for _, q in ayaklar)
    esik = ESIK_CANLI if canli else ESIK_MAC_ONCESI
    if tutar:
        etkin_oran = vergili_odeme(tutar, toplam_oran) / tutar
    else:
        etkin_oran = toplam_oran
    e = ev(p, etkin_oran)
    satir, dolgu = [], []
    if len(ayaklar) > 1:
        for i, (o, q) in enumerate(ayaklar, 1):
            ei = ev(q, o)
            if ei < 0:
                dolgu.append(i)
            satir.append(f"{i}) oran {_s(o)} · ihtimal %{q * 100:.0f} · adil {_s(1 / q)} · "
                         f"EV {_yuzde(ei, True)}")
    isaret = ("✅ <b>DEĞERLİ</b>" if e >= esik else
              "🟡 <b>SINIRDA</b>" if e > 0 else "❌ <b>DEĞERSİZ</b>")
    k = kelly(p, etkin_oran)
    metin = ("\n".join(satir) + "\n\n" if satir else "") + (
        f"{isaret} <i>({'canlı' if canli else 'maç öncesi'} eşiği {_yuzde(esik, True)})</i>\n"
        f"Toplam oran {_s(toplam_oran)} · tutma ihtimali {_yuzde(p)}\n"
        f"Adil oran {_s(1 / p)} · beklenen değer <b>{_yuzde(e, True)}</b>\n"
        f"(100 TL başına uzun vadede {e * 100:+.0f} TL)\n")
    if dolgu:
        metin += (f"⚠️ {', '.join(map(str, dolgu))}. ayak negatif EV'li “dolgu” maç: kombinenin "
                  f"değerini yok eder, çıkar.\n")
    if tutar and tutar * toplam_oran > VERGI_ESIK:
        metin += (f"🧾 {tutar:,.0f} TL ile ödeme {tutar * toplam_oran:,.0f} TL; {VERGI_ESIK:,} TL üstüne "
                  f"%20 vergi → net ≈ {vergili_odeme(tutar, toplam_oran):,.0f} TL\n").replace(",", ".")
    if e >= esik and k > 0:
        metin += (f"Miktar: model henüz kanıtlanmadı → <b>sabit, kasanın %0,5-1'i</b> "
                  f"(çeyrek Kelly %{k * 100:.1f}, tavan %2)\n").replace(".", ",", 1)
    else:
        metin += "Miktar: <b>oynama</b> (eşiği geçen avantaj yok)\n"
    return metin
