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


def ev_metni(ayaklar):
    """ayaklar: [(oran, p)]. Tek bahis ya da kombine için açıklamalı sonuç."""
    toplam_oran = math.prod(o for o, _ in ayaklar)
    p = math.prod(q for _, q in ayaklar)
    e = ev(p, toplam_oran)
    satir = []
    if len(ayaklar) > 1:
        for i, (o, q) in enumerate(ayaklar, 1):
            satir.append(f"{i}) oran {_s(o)} · ihtimal %{q * 100:.0f} · adil {_s(1 / q)} · "
                         f"EV {_yuzde(ev(q, o), True)}")
    isaret = "✅ <b>DEĞERLİ</b>" if e > 0.03 else ("🟡 <b>SINIRDA</b>" if e > 0 else "❌ <b>DEĞERSİZ</b>")
    k = kelly(p, toplam_oran)
    metin = ("\n".join(satir) + "\n\n" if satir else "") + (
        f"{isaret}\nToplam oran {_s(toplam_oran)} · tutma ihtimali {_yuzde(p)}\n"
        f"Adil oran {_s(1 / p)} · beklenen değer <b>{_yuzde(e, True)}</b>\n"
        f"(100 TL başına uzun vadede {e * 100:+.0f} TL)\n")
    if k > 0:
        metin += f"Önerilen miktar (çeyrek Kelly): kasanın <b>{_yuzde(k)}</b>'i (en fazla %2)\n"
    else:
        metin += "Önerilen miktar: <b>oynama</b> (avantaj yok)\n"
    return metin
