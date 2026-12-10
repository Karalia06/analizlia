"""Maç analiz/yorum videolarını Gemini ile izleyip değerlendirme (/videoanaliz).

Akış: YouTube Data API ile maçın tahmin/analiz videosu bulunur (YOUTUBE_API_KEY), videonun linki
Gemini API'ye verilir (GEMINI_API_KEY). Gemini herkese açık YouTube videolarını link üzerinden
kendisi izler (görüntü + ses); video indirilmez, altyazı çekilmez. Gemini'den yapılandırılmış JSON
istenir: videodaki tahminler, gerekçeler, önemli bilgiler (sakatlık, kadro) ve videoda tahmin yoksa
videodaki analize dayanan bir tahmin. Bot bu tahminleri kendi ihtimalleriyle karşılaştırır.
Kayıt: kayitlar/video_GÜN.json (ileride kanal karnesi için).
"""
import json
import os
import re
import sys
from datetime import timedelta

import requests

import sohbet
import sosyal

# Birden fazla anahtar: GEMINI_API_KEY, GEMINI_API_KEY_2 … GEMINI_API_KEY_5. Biri dolunca/geçersizse sıradaki.
ANAHTARLAR = [k for k in [os.environ.get("GEMINI_API_KEY", "")] +
              [os.environ.get(f"GEMINI_API_KEY_{i}", "") for i in range(2, 6)] if k]
GEMINI_ANAHTAR = ANAHTARLAR[0] if ANAHTARLAR else ""
# Ücretsiz kota model başınadır: bir model dolarsa aynı anahtarla sıradaki (daha hafif) model denenir.
MODELLER = [m for m in [os.environ.get("GEMINI_MODEL"), "gemini-3.5-flash", "gemini-3.6-flash",
                        "gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash-lite"] if m]
_dolu = {"gun": "", "anahtar_model": set(), "anahtar": set()}   # bugün kotası dolan (anahtar, model) / geçersiz anahtar


def _bugun():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")      # Gemini kotası UTC değil PT'de sıfırlanır; yaklaşık


def gemini_istek(govde, timeout=240):
    """Anahtar × model sırasıyla dener. Başarılıysa (metin, model, anahtar_no), değilse (None, hata, None).
    429 → aynı anahtarda sıradaki model, modeller bitince sıradaki anahtar. 400 API_KEY_INVALID/403 → sıradaki anahtar."""
    if _dolu["gun"] != _bugun():
        _dolu.update(gun=_bugun(), anahtar_model=set(), anahtar=set())
    if not ANAHTARLAR:
        return None, "GEMINI_API_KEY yok", None
    son, kota = "", False
    for no, anahtar in enumerate(ANAHTARLAR, 1):
        if no in _dolu["anahtar"]:
            continue
        for model in MODELLER:
            if (no, model) in _dolu["anahtar_model"]:
                continue
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": anahtar, "Content-Type": "application/json"},
                                  json=govde, timeout=timeout)
            except requests.RequestException as e:
                son = f"bağlantı: {e}"[:150]
                continue
            if r.status_code == 404:                       # model yok/eskimiş
                _dolu["anahtar_model"].add((no, model))
                continue
            if r.status_code == 429:                       # bu anahtarda bu modelin kotası doldu
                _dolu["anahtar_model"].add((no, model))
                kota = True
                print(f"gemini: {no}. anahtar {model} kotası doldu, sıradakine geçiliyor", file=sys.stderr)
                continue
            try:
                hata = r.json().get("error", {}) if r.status_code >= 400 else {}
            except ValueError:
                hata = {"message": r.text[:200]}
            if r.status_code == 403 or "API_KEY_INVALID" in str(hata) or "API key not valid" in str(hata):
                _dolu["anahtar"].add(no)
                son = f"{no}. Gemini anahtarı geçersiz"
                print("gemini:", son, file=sys.stderr)
                break
            if r.status_code >= 400:
                son = str(hata.get("message", r.text))[:200]
                continue                                    # ör. bu model video linkini desteklemiyor
            try:
                return r.json()["candidates"][0]["content"]["parts"][0]["text"], model, no
            except (KeyError, IndexError, ValueError) as e:
                son = f"yanıt okunamadı: {e}"[:150]
    if kota and not son.startswith("yanıt"):
        return None, f"Gemini günlük ücretsiz kotası doldu ({len(ANAHTARLAR)} anahtarın hepsinde), yarın tekrar dene", None
    return None, son or "Gemini yanıt vermedi", None
EN_UZUN_DK = 25          # daha uzun videolar atlanır (kota ve süre)
KAYIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kayitlar")


def anahtarlar_var():
    return {"youtube": bool(sosyal.YT_ANAHTAR), "gemini": bool(GEMINI_ANAHTAR)}


# ------------------------------------------------------------------ video bulma
def _sure_dk(iso):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 999
    h, dk, sn = (int(x or 0) for x in m.groups())
    return h * 60 + dk + sn / 60


def videolari_bul(ev, dep, baslama, spor="futbol", adet=2):
    """Maçla ilgili son 3 günün analiz/tahmin videoları: [{id, baslik, kanal, sure_dk, url}]."""
    once = (baslama - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ek = {"basketbol": " basketbol", "hokey": " buz hokeyi", "tenis": " tenis"}.get(spor, "")
    sorgular = [(f"{ev} {dep} maç analizi tahmin" + ek, "tr"),
                (f"{ev} vs {dep} preview prediction", None)]
    adaylar = []
    for q, dil in sorgular:
        p = dict(part="snippet", type="video", maxResults=10, order="relevance", q=q, publishedAfter=once)
        if dil:
            p["relevanceLanguage"] = dil
        for v in sosyal._yt("search", **p).get("items", []):
            b = v["snippet"]["title"]
            if (sosyal._gecer(ev, b) or sosyal._gecer(dep, b) or
                    (spor != "futbol" and (sosyal._bahsediyor(ev, b) or sosyal._bahsediyor(dep, b)))):
                if v["id"]["videoId"] not in [a["id"] for a in adaylar]:
                    adaylar.append({"id": v["id"]["videoId"], "baslik": b,
                                    "kanal": v["snippet"]["channelTitle"]})
        if len(adaylar) >= adet * 2:
            break
    if not adaylar:
        return []
    det = sosyal._yt("videos", part="contentDetails,statistics", id=",".join(a["id"] for a in adaylar[:20]))
    bilgi = {d["id"]: d for d in det.get("items", [])}
    out = []
    for a in adaylar:
        d = bilgi.get(a["id"])
        if not d:
            continue
        a["sure_dk"] = _sure_dk(d["contentDetails"].get("duration"))
        a["izlenme"] = int(d.get("statistics", {}).get("viewCount", 0))
        if 1 <= a["sure_dk"] <= EN_UZUN_DK:
            a["url"] = f"https://www.youtube.com/watch?v={a['id']}"
            out.append(a)
    out.sort(key=lambda a: -a["izlenme"])          # en çok izlenen analizler önce
    return out[:adet]


# ------------------------------------------------------------------ Gemini
def _istem(ev, dep, spor, cizgi=None):
    if spor == "basketbol":
        pazarlar = (f'"kazanan" (secim: "{ev}" veya "{dep}"), "toplam" (secim: "ust" veya "alt", cizgi: sayı), '
                    f'"skor" (secim: "112-105" gibi, ev sahibi önce)')
    elif spor in ("hokey", "tenis"):
        ornek = "3-2" if spor == "hokey" else "2-1 (set)"
        pazarlar = (f'"kazanan" (secim: "{ev}" veya "{dep}"), "skor" (secim: "{ornek}" gibi, ilk yazılan '
                    f'{ev} için)')
    else:
        pazarlar = ('"ms" (secim: "1", "X" veya "2"), "cifte_sans" ("1X","X2"), "ust_alt" (secim "ust"/"alt", '
                    'cizgi: 1.5/2.5/3.5), "kg" (secim "var"/"yok"), "skor" (secim: "2-1" gibi, ev sahibi önce)')
    return f"""Bu video {ev} (ev sahibi) – {dep} (deplasman) {spor} maçı hakkında bir analiz/yorum videosu.
Videoyu izle ve dinle. SADECE aşağıdaki JSON'u döndür, başka metin yazma. Türkçe yaz.
{{
 "mac_ile_ilgili": true/false,   // video gerçekten bu maçla mı ilgili
 "ozet": "videodaki analizin 2-3 cümlelik özeti",
 "onemli_bilgiler": ["sakatlık, cezalı, kadro, form, motivasyon gibi önemli bilgiler (en fazla 5)"],
 "videodaki_tahminler": [{{"pazar": ..., "secim": ..., "cizgi": null, "guven": "yuksek|orta|dusuk",
                           "gerekce": "videoda söylenen kısa gerekçe", "zaman": "dakika:saniye"}}],
 "uretilen_tahmin": null veya {{"pazar": ..., "secim": ..., "cizgi": null, "gerekce": "..."}}
}}
Pazar değerleri: {pazarlar}.
"videodaki_tahminler": yalnızca videoda açıkça söylenen ya da ekranda yazan tahminler; uydurma.
"uretilen_tahmin": videoda net tahmin YOKSA videodaki analize (form, kadro, istatistik) dayanarak
senin vereceğin tek bir tahmin; videoda tahmin varsa null bırak.
Bahis sitesi, bonus kodu, link yazma."""


def izle(url, ev, dep, spor="futbol", cizgi=None):
    """Gemini'ye videoyu izletip JSON sonucu döndür. Hata olursa {'hata': ...}."""
    if not GEMINI_ANAHTAR:
        return {"hata": "GEMINI_API_KEY yok"}
    govde = {"contents": [{"parts": [{"fileData": {"fileUri": url}},
                                     {"text": _istem(ev, dep, spor, cizgi)}]}],
             "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}}
    metin, model, no = gemini_istek(govde, 240)
    if metin is None:
        return {"hata": model}
    try:
        sonuc = json.loads(re.sub(r"^```(?:json)?|```$", "", metin.strip()).strip())
    except ValueError as e:
        return {"hata": f"yanıt okunamadı: {e}"[:150]}
    sonuc["model"] = f"{model} · anahtar {no}"
    return sonuc


# ------------------------------------------------------------------ bot ihtimaliyle eşleştirme
def futbol_ihtimal(t, ort, ev_ad, dep_ad):
    """Gemini tahmini -> (iddaa yazısı, botun ortalama ihtimali veya None).
    ort: {'p': [1,X,2], 'ust': 2.5 Üst, 'kg': KG Var}"""
    pz, sec = (t.get("pazar") or "").lower(), str(t.get("secim") or "").strip().lower()
    p = ort["p"]
    if pz == "ms":
        i = {"1": 0, "x": 1, "0": 1, "2": 2}.get(sec)
        return (f"MS {sec.upper()}", p[i]) if i is not None else (f"MS {sec}", None)
    if pz == "cifte_sans":
        d = {"1x": p[0] + p[1], "x2": p[1] + p[2], "12": p[0] + p[2]}
        return (f"Çifte Şans {sec.upper()}", d.get(sec.replace("-", "")))
    if pz == "ust_alt":
        c = float(t.get("cizgi") or 2.5)
        if abs(c - 2.5) < 0.01 and ort.get("ust") is not None:
            pu = ort["ust"]
            return (f"{str(c).replace('.', ',')} {'Üst' if sec.startswith('u') else 'Alt'}",
                    pu if sec.startswith("u") else 1 - pu)
        return (f"{str(c).replace('.', ',')} {'Üst' if sec.startswith('u') else 'Alt'}", None)
    if pz == "kg":
        if ort.get("kg") is None:
            return (f"KG {'Var' if sec.startswith('v') else 'Yok'}", None)
        return (f"KG {'Var' if sec.startswith('v') else 'Yok'}", ort["kg"] if sec.startswith("v") else 1 - ort["kg"])
    if pz == "skor":
        m = re.match(r"(\d+)\s*[-:]\s*(\d+)", sec)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            i = 0 if a > b else 1 if a == b else 2
            return (f"Skor {a}-{b} (→ MS {['1', 'X', '2'][i]})", p[i])
    return (f"{pz} {sec}".strip(), None)


def basket_ihtimal(t, ev, dep, p_ev, toplam_ort, sigma, cizgi):
    from scipy.stats import norm
    pz, sec = (t.get("pazar") or "").lower(), str(t.get("secim") or "").strip()
    if pz == "kazanan":
        if sosyal._bahsediyor(ev, sec) or sec.lower() in ("1", "ev"):
            return (f"{ev} kazanır", p_ev)
        if sosyal._bahsediyor(dep, sec) or sec.lower() in ("2", "dep"):
            return (f"{dep} kazanır", 1 - p_ev)
    if pz == "toplam":
        c = float(t.get("cizgi") or cizgi or toplam_ort)
        pu = float(1 - norm.cdf((c - toplam_ort) / sigma))
        ust = sec.lower().startswith(("u", "o", "ü"))
        return (f"Toplam {str(c).replace('.', ',')} {'Üst' if ust else 'Alt'}", pu if ust else 1 - pu)
    if pz == "skor":
        m = re.match(r"(\d+)\s*[-:]\s*(\d+)", sec)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            return (f"Skor {a}-{b} (→ {ev if a > b else dep} kazanır, toplam {a + b})", p_ev if a > b else 1 - p_ev)
    return (f"{pz} {sec}".strip(), None)


def yorumla(p):
    if p is None:
        return "bot bu pazarı hesaplamıyor"
    return ("✅ bot da destekliyor" if p >= 0.60 else "🟡 bot yarı yarıya görüyor" if p >= 0.45
            else "❌ bot zayıf görüyor")


def kaydet(gun, kayit):
    yol = os.path.join(KAYIT, f"video_{gun}.json")
    try:
        with open(yol, encoding="utf-8") as fh:
            d = json.load(fh)
    except (FileNotFoundError, ValueError):
        d = {"videolar": []}
    gorulen = {(v["video_id"], v["mac_id"]) for v in d["videolar"]}
    d["videolar"] += [k for k in kayit if (k["video_id"], k["mac_id"]) not in gorulen]
    os.makedirs(KAYIT, exist_ok=True)
    with open(yol, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)


def hazir_mi():
    eksik = [k for k, v in anahtarlar_var().items() if not v]
    return eksik


def _norm(s):
    return sohbet.norm(s)
