"""Maç sonuçlarını ESPN'in ücretsiz skor servisinden çeker ve tahminleri değerlendirir."""
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import requests

ESPN = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard"

# The Odds API lig anahtarı -> ESPN lig kodu
ESPN_LIG = {
    "soccer_turkey_super_league": "tur.1",
    "soccer_uefa_champs_league": "uefa.champions",
    "soccer_uefa_europa_league": "uefa.europa",
    "soccer_uefa_europa_conference_league": "uefa.europa.conf",
    "soccer_epl": "eng.1",
    "soccer_spain_la_liga": "esp.1",
    "soccer_italy_serie_a": "ita.1",
    "soccer_germany_bundesliga": "ger.1",
    "soccer_france_ligue_one": "fra.1",
    "soccer_netherlands_eredivisie": "ned.1",
    "soccer_portugal_primeira_liga": "por.1",
    "soccer_spain_copa_del_rey": "esp.copa_del_rey",
    "soccer_italy_coppa_italia": "ita.coppa_italia",
    "soccer_fa_cup": "eng.fa",
    "soccer_england_efl_cup": "eng.league_cup",
    "soccer_germany_dfb_pokal": "ger.dfb_pokal",
    "soccer_efl_champ": "eng.2",
    "soccer_belgium_first_div": "bel.1",
    "soccer_spl": "sco.1",
    "soccer_greece_super_league": "gre.1",
    "soccer_germany_bundesliga2": "ger.2",
    "soccer_france_ligue_two": "fra.2",
    "soccer_italy_serie_b": "ita.2",
    "soccer_spain_segunda_division": "esp.2",
    "soccer_austria_bundesliga": "aut.1",
    "soccer_switzerland_superleague": "sui.1",
    "soccer_denmark_superliga": "den.1",
    "soccer_saudi_arabia_pro_league": "ksa.1",
    "soccer_brazil_campeonato": "bra.1",
    "soccer_argentina_primera_division": "arg.1",
}

# Futbol dışı: ESPN'de olanlar (ücretsiz, anlık). Olmayanlar oran servisinin skorlarından.
ESPN_DIGER = {"basketball_nba": "basketball/nba", "icehockey_nhl": "hockey/nhl"}


def espn_kodu(lig_kodu):
    if lig_kodu in ESPN_DIGER:
        return ESPN_DIGER[lig_kodu]
    k = ESPN_LIG.get(lig_kodu)
    return f"soccer/{k}" if k else None


GEREKSIZ = {"fc", "cf", "sc", "ac", "afc", "sd", "cd", "ca", "club", "de", "the", "ud",
            "rc", "fk", "sk", "if", "bk", "as", "ss", "us", "calcio", "sp", "rj", "pr",
            "mg", "sv", "vfb", "vfl", "tsg", "1", "spor", "kulubu"}
ESDEGER = {"utd": "united", "atl": "atletico", "athletico": "atletico",
           "paranaense": "pr", "mineiro": "mg", "man": "manchester",
           "internazionale": "inter", "hotspur": "", "wanderers": ""}


def sade(ad):
    ad = unicodedata.normalize("NFKD", ad).encode("ascii", "ignore").decode().lower()
    ad = re.sub(r"[^a-z0-9 ]", " ", ad)
    kel = [ESDEGER.get(k, k) for k in ad.split()]
    kel = [k for k in kel if k and k not in GEREKSIZ]
    return " ".join(kel) or ad.strip()


def benzerlik(a, b):
    a, b = sade(a), sade(b)
    if not a or not b:
        return 0.0
    if a == b or a in b or b in a:
        return 1.0
    ka, kb = set(a.split()), set(b.split())
    ortak = len(ka & kb) / max(1, min(len(ka), len(kb)))
    return max(ortak, SequenceMatcher(None, a, b).ratio())


_onbellek = {}


def espn_maclari(espn_kod, gun):
    """ESPN tarihi ABD saatine göre tuttuğu için bir gün öncesini de alıyoruz."""
    sonuc = []
    for g in (gun - timedelta(days=1), gun):
        anahtar = (espn_kod, g.strftime("%Y%m%d"))
        if anahtar not in _onbellek:
            _onbellek[anahtar] = []
            # ESPN bazen boş cevap veriyor; farklı parametreyle tekrar dene
            for limit in (200, 199, 150):
                try:
                    r = requests.get(ESPN.format(espn_kod),
                                     params={"dates": anahtar[1], "limit": limit}, timeout=30)
                    r.raise_for_status()
                    _onbellek[anahtar] = r.json().get("events", [])
                    break
                except Exception:
                    continue
        sonuc += _onbellek[anahtar]
    return sonuc


def _devre_skorlari(espn_kod, olay_id):
    """Uzatmalı maçlarda ilk iki devrenin golleri (maç özeti sayfasından)."""
    for x in (1, 2):
        try:
            r = requests.get(ESPN.replace("scoreboard", "summary").format(espn_kod),
                             params={"event": olay_id, "x": x}, timeout=30)
            c = r.json()["header"]["competitions"][0]["competitors"]
            ev = next(t for t in c if t["homeAway"] == "home")
            dep = next(t for t in c if t["homeAway"] == "away")
            f = lambda t: sum(int(l["displayValue"]) for l in t["linescores"][:2])
            return f(ev), f(dep)
        except Exception:
            continue
    return None


def _skor_90(olay, espn_kod=None):
    """90 dakikalık skor (iddaa uzatma ve penaltıları saymaz)."""
    c = olay["competitions"][0]
    durum = olay["status"]["type"]["name"]
    ev = next(x for x in c["competitors"] if x["homeAway"] == "home")
    dep = next(x for x in c["competitors"] if x["homeAway"] == "away")
    if durum in ("STATUS_FULL_TIME", "STATUS_FINAL"):
        return int(ev["score"]), int(dep["score"])
    if durum in ("STATUS_FINAL_AET", "STATUS_FINAL_PEN", "STATUS_END_OF_EXTRATIME"):
        return _devre_skorlari(espn_kod, olay["id"]) if espn_kod else None
    return None


_odds_skor = {}


def odds_api_sonucu(mac):
    """ESPN'de olmayan ligler (Euroleague, tenis): oran servisinin skorları (lig başına 2 hak)."""
    import os
    lig = mac["lig_kodu"]
    if lig not in _odds_skor:
        try:
            r = requests.get(f"https://api.the-odds-api.com/v4/sports/{lig}/scores",
                             params={"apiKey": os.environ["ODDS_API_KEY"], "daysFrom": 3},
                             timeout=30)
            r.raise_for_status()
            _odds_skor[lig] = {e["id"]: e for e in r.json()}
        except Exception:
            _odds_skor[lig] = {}
    e = _odds_skor[lig].get(mac["id"])
    if not e or not e.get("completed") or not e.get("scores"):
        return ("bekliyor",)
    sk = {x["name"]: x["score"] for x in e["scores"]}
    try:
        return ("bitti", int(float(sk[mac["ev"]])), int(float(sk[mac["dep"]])))
    except (KeyError, ValueError):
        return ("bekliyor",)


def sonucu_bul(mac, odds_api=False):
    """Bir maçın sonucunu döndürür: ('bitti', ev, dep) / ('iptal',) / ('bekliyor',)
    odds_api=True ise ESPN'de olmayan ligler için oran servisine sorar (hak harcar)."""
    kod = espn_kodu(mac.get("lig_kodu"))
    futbol = mac.get("spor", "futbol") == "futbol"
    if not kod:
        return odds_api_sonucu(mac) if odds_api and mac.get("lig_kodu") else ("bekliyor",)
    bas = datetime.fromisoformat(mac["baslama"].replace("Z", "+00:00"))
    en_iyi, puan = None, 0
    for o in espn_maclari(kod, bas):
        ot = datetime.fromisoformat(o["date"].replace("Z", "+00:00"))
        if abs((ot - bas).total_seconds()) > 3 * 3600:
            continue
        c = o["competitions"][0]["competitors"]
        ev = next(x for x in c if x["homeAway"] == "home")["team"]["displayName"]
        dep = next(x for x in c if x["homeAway"] == "away")["team"]["displayName"]
        b1, b2 = benzerlik(mac["ev"], ev), benzerlik(mac["dep"], dep)
        if min(b1, b2) < 0.55:  # iki takımın adı da tutmalı
            continue
        p = b1 + b2
        if abs((ot - bas).total_seconds()) <= 900:
            p += 0.3
        if p > puan:
            en_iyi, puan = o, p
    if not en_iyi or puan < 1.3:
        return ("bekliyor",)
    durum = en_iyi["status"]["type"]["name"]
    if durum in ("STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_ABANDONED"):
        return ("iptal",)
    if not futbol:  # basketbol/hokey: uzatmalar dahil son skor
        if not en_iyi["status"]["type"].get("completed"):
            return ("bekliyor",)
        c = en_iyi["competitions"][0]["competitors"]
        return ("bitti", int(next(x for x in c if x["homeAway"] == "home")["score"]),
                int(next(x for x in c if x["homeAway"] == "away")["score"]))
    s = _skor_90(en_iyi, kod)
    if s is None:
        return ("bekliyor",)
    return ("bitti", s[0], s[1])


def tuttu_mu(secim, ev, dep):
    top = ev + dep
    kurallar = {
        "MS 1": ev > dep, "MS X": ev == dep, "MS 2": ev < dep,
        "KG Var": ev > 0 and dep > 0, "KG Yok": ev == 0 or dep == 0,
        "1,5 Üst": top > 1.5, "1,5 Alt": top < 1.5,
        "2,5 Üst": top > 2.5, "2,5 Alt": top < 2.5,
        "3,5 Üst": top > 3.5, "3,5 Alt": top < 3.5,
        "Çifte Şans 1-X": ev >= dep, "Çifte Şans X-2": ev <= dep,
    }
    return kurallar[secim]


def secenek_tuttu(metin, ev, dep, ev_ad, dep_ad, iy=None):
    """Kartta gösterilen herhangi bir seçeneğin sonucu (futbol ve basketbol). Bilinmiyorsa None.
    iy: ilk yarı skoru (İY/MS için)."""
    import re
    m = metin.replace("★ ", "").strip()
    top = ev + dep
    ozel = {"Çifte Şans 1-2": ev != dep, "4,5 Üst": top > 4.5, "4,5 Alt": top < 4.5,
            "KG Var ve 2,5 Üst": ev > 0 and dep > 0 and top > 2.5}
    if m in ozel:
        return ozel[m]
    im = re.match(r"İY/MS ([1X2])/([1X2])$", m)
    if im:
        if iy is None:
            return None
        s = lambda a, b: "1" if a > b else ("X" if a == b else "2")
        return s(*iy) == im.group(1) and s(ev, dep) == im.group(2)
    try:
        return tuttu_mu(m, ev, dep)
    except KeyError:
        pass
    if m.endswith(" kazanır"):
        takim = m[:-len(" kazanır")]
        if takim == ev_ad:
            return ev > dep
        if takim == dep_ad:
            return dep > ev
    h = re.match(r"Handikap: (.+) ([+-]\d+,\d)$", m)
    if h:
        takim, cizgi = h.group(1), float(h.group(2).replace(",", "."))
        fark = ev - dep if takim == ev_ad else dep - ev
        return fark + cizgi > 0
    t = re.match(r"Toplam (\d+,\d) (Üst|Alt)$", m)
    if t:
        c = float(t.group(1).replace(",", "."))
        return (ev + dep > c) if t.group(2) == "Üst" else (ev + dep < c)
    return None
