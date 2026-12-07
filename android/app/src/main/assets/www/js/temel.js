// Analizlia – temel: sabitler, yardımcılar, kalıcı kayıt, veri, sonuç hesapları
"use strict";
const KAYNAK = "https://raw.githubusercontent.com/Karalia06/analizlia/main/kayitlar/";
const ESPN = "https://site.api.espn.com/apis/site/v2/sports/";
const TZ = "Europe/Istanbul";
const A = window.Android || null;
const IDDAA_PAYI = 0.90;
const SISTEM_ALT = 0.90 / 2.30, SISTEM_UST = 0.90 / 1.90, SURPRIZ_UST = 0.90 / 3.10;
const SURUM = "1.2";
const SARTLAR_SURUM = "2026-12-08";
const GERI_EPOSTA = "";   // geri bildirim adresi (Play'e çıkmadan önce doldurulacak)

const ESPN_LIG = {
  soccer_turkey_super_league: "tur.1", soccer_uefa_champs_league: "uefa.champions", soccer_uefa_europa_league: "uefa.europa",
  soccer_uefa_europa_conference_league: "uefa.europa.conf", soccer_epl: "eng.1", soccer_spain_la_liga: "esp.1",
  soccer_italy_serie_a: "ita.1", soccer_germany_bundesliga: "ger.1", soccer_france_ligue_one: "fra.1",
  soccer_netherlands_eredivisie: "ned.1", soccer_portugal_primeira_liga: "por.1", soccer_spain_copa_del_rey: "esp.copa_del_rey",
  soccer_italy_coppa_italia: "ita.coppa_italia", soccer_fa_cup: "eng.fa", soccer_england_efl_cup: "eng.league_cup",
  soccer_germany_dfb_pokal: "ger.dfb_pokal", soccer_efl_champ: "eng.2", soccer_belgium_first_div: "bel.1", soccer_spl: "sco.1",
  soccer_greece_super_league: "gre.1", soccer_germany_bundesliga2: "ger.2", soccer_france_ligue_two: "fra.2",
  soccer_italy_serie_b: "ita.2", soccer_spain_segunda_division: "esp.2", soccer_austria_bundesliga: "aut.1",
  soccer_switzerland_superleague: "sui.1", soccer_denmark_superliga: "den.1", soccer_saudi_arabia_pro_league: "ksa.1",
  soccer_brazil_campeonato: "bra.1", soccer_argentina_primera_division: "arg.1"
};
const LIG_ADI = {"soccer_turkey_super_league": "Türkiye Süper Lig", "soccer_uefa_champs_league": "Şampiyonlar Ligi", "soccer_uefa_europa_league": "Avrupa Ligi", "soccer_uefa_europa_conference_league": "Konferans Ligi", "soccer_epl": "İngiltere Premier Lig", "soccer_spain_la_liga": "İspanya La Liga", "soccer_italy_serie_a": "İtalya Serie A", "soccer_germany_bundesliga": "Almanya Bundesliga", "soccer_france_ligue_one": "Fransa Ligue 1", "soccer_netherlands_eredivisie": "Hollanda Eredivisie", "soccer_portugal_primeira_liga": "Portekiz Primeira Liga", "soccer_spain_copa_del_rey": "İspanya Kral Kupası", "soccer_italy_coppa_italia": "İtalya Kupası", "soccer_fa_cup": "İngiltere FA Cup", "soccer_england_efl_cup": "İngiltere Lig Kupası", "soccer_germany_dfb_pokal": "Almanya Kupası", "soccer_efl_champ": "İngiltere Championship", "soccer_belgium_first_div": "Belçika 1. Lig", "soccer_spl": "İskoçya Premiership", "soccer_greece_super_league": "Yunanistan Süper Lig", "soccer_germany_bundesliga2": "Almanya 2. Bundesliga", "soccer_france_ligue_two": "Fransa Ligue 2", "soccer_italy_serie_b": "İtalya Serie B", "soccer_spain_segunda_division": "İspanya La Liga 2", "soccer_austria_bundesliga": "Avusturya Bundesliga", "soccer_switzerland_superleague": "İsviçre Süper Lig", "soccer_denmark_superliga": "Danimarka Superliga", "soccer_saudi_arabia_pro_league": "Suudi Arabistan Pro Lig", "soccer_brazil_campeonato": "Brezilya Serie A", "soccer_argentina_primera_division": "Arjantin Primera"};
const ESPN_DIGER = {basketball_nba: "basketball/nba", icehockey_nhl: "hockey/nhl"};
const espnKodu = l => ESPN_DIGER[l] || (ESPN_LIG[l] ? "soccer/" + ESPN_LIG[l] : null);

// ---------- kalıcı kayıt (telefonda; bildirimlerin de okuyabilmesi için Android tarafında)
function depoAl(k, varsayilan) {
  try {
    const m = A && A.kvAl ? A.kvAl(k) : localStorage.getItem("kv_" + k);
    return m ? JSON.parse(m) : varsayilan;
  } catch (e) { return varsayilan; }
}
function depoYaz(k, v) {
  const j = JSON.stringify(v);
  try { if (A && A.kvYaz) A.kvYaz(k, j); else localStorage.setItem("kv_" + k, j); } catch (e) {}
}

const durum = {
  gun: bugunTR(), sekme: "bugun", sayfalar: [], veri: {}, ist: null, son: null, yukleniyor: false,
  ayaklar: [{o: "", p: ""}], canliEsik: false, tutar: "", espn: {}, takipSon: null, olay: {},
  filtre: {ara: "", spor: "hepsi", guven: "hepsi", sira: "saat", lig: "hepsi", fav: true},
  ayar: depoAl("ayar", {}), favori: depoAl("favori", {ligler: [], takimlar: []}),
  kuponum: depoAl("kuponum", []), defter: depoAl("defter", []),
  limit: depoAl("limit", {gunluk: 0, haftalik: 0, mola_dk: 60, kilit_bitis: null}),
  cevrimdisi: null, ozet: {}
};

// ---------- yardımcılar
function bugunTR(d) {
  return new Intl.DateTimeFormat("en-CA", {timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit"}).format(d || new Date());
}
function gunEkle(g, n) {
  const d = new Date(g + "T12:00:00Z"); d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
function gunAdi(g) {
  const b = bugunTR();
  const ad = new Date(g + "T12:00:00Z").toLocaleDateString("tr-TR", {day: "numeric", month: "long", weekday: "long", timeZone: "UTC"});
  if (g === b) return "Bugün · " + ad;
  if (g === gunEkle(b, -1)) return "Dün · " + ad;
  return ad;
}
const kisaGun = g => new Date(g + "T12:00:00Z").toLocaleDateString("tr-TR", {day: "numeric", month: "short", timeZone: "UTC"});
function saat(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleTimeString("tr-TR", {hour: "2-digit", minute: "2-digit", timeZone: TZ});
}
const yz = p => (p == null || isNaN(p)) ? "–" : "%" + Math.round(p * 100);
const sayi = (x, n = 2) => (x == null || isNaN(x) || !isFinite(x)) ? "–" : Number(x).toFixed(n).replace(".", ",");
const tl = x => (x == null || isNaN(x)) ? "–" : Math.round(x).toLocaleString("tr-TR") + " TL";
const isaretliTl = x => (x > 0 ? "+" : "") + tl(x);
const kac = n => n + "'" + ({2: "li", 3: "lü", 4: "lü", 5: "li", 6: "lı"}[n] || "li");
const tahminiOran = (p, iddaa) => { const o = iddaa || (p > 0 ? IDDAA_PAYI / p : null); return o && o >= 1.02 ? o : null; };
const sayiOku = s => parseFloat(String(s ?? "").replace("%", "").replace(/\s/g, "").replace(",", "."));
function h(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c])); }
function cubuk(p, ince) { return `<div class="cubuk${ince ? " ince" : ""}"><i style="width:${Math.max(2, Math.min(100, (p || 0) * 100))}%"></i></div>`; }
function rozetGuven(g) {
  if (g === "GÜÇLÜ") return `<span class="rozet r-guclu">GÜÇLÜ</span>`;
  if (g === "ORTA") return `<span class="rozet r-orta">ORTA</span>`;
  return "";
}
function rozetTur(t) {
  if (t === "sistem") return `<span class="etiket e-sistem">SİSTEM</span>`;
  if (t === "surpriz") return `<span class="etiket e-surpriz">SÜRPRİZ</span>`;
  if (t === "yuksek") return `<span class="etiket e-yuksek">1,50+</span>`;
  if (t === "banko") return `<span class="etiket e-banko">★ BANKO</span>`;
  return "";
}
function rozetSonuc(t, skor) {
  const s = skor ? (Array.isArray(skor) ? skor.slice(0, 2).join("-") : skor) : "";
  if (t === true) return `<span class="rozet r-tuttu">✓ TUTTU${s ? " · " + h(s) : ""}</span>`;
  if (t === false) return `<span class="rozet r-yatti">✗ YATTI${s ? " · " + h(s) : ""}</span>`;
  if (t === "iade") return `<span class="rozet r-bekle">İADE</span>`;
  return `<span class="rozet r-bekle">BEKLİYOR</span>`;
}
const sonucMu = x => x === true || x === false ? x : null;
function tost(m) {
  const t = document.getElementById("tost"); t.textContent = m; t.classList.add("goster");
  clearTimeout(tost.z); tost.z = setTimeout(() => t.classList.remove("goster"), 2000);
}

// ---------- veri (çevrimdışıyken son kaydedilen kopya)
async function al(ad) {
  const anahtar = "oc:" + ad;
  try {
    const r = await fetch(KAYNAK + ad + "?t=" + Math.floor(Date.now() / 60000), {cache: "no-store"});
    if (!r.ok) return null;
    const d = await r.json();
    const b = bugunTR(), d1 = gunEkle(b, -1);
    if (ad.includes(b) || ad.includes(d1) || ad.startsWith("istatistik")) {
      try { localStorage.setItem(anahtar, JSON.stringify({z: Date.now(), d})); } catch (e) { onbellekTemizle(); }
    }
    return d;
  } catch (e) {
    try {
      const c = JSON.parse(localStorage.getItem(anahtar) || "null");
      if (c) { durum.cevrimdisi = c.z; return c.d; }
    } catch (e2) {}
    return undefined;   // bağlantı yok ve kopya yok
  }
}
function onbellekTemizle() {
  const sinir = gunEkle(bugunTR(), -2);
  try {
    Object.keys(localStorage).filter(k => k.startsWith("oc:")).forEach(k => {
      const g = (k.match(/\d{4}-\d{2}-\d{2}/) || [])[0];
      if (g && g < sinir) localStorage.removeItem(k);
    });
  } catch (e) {}
}
async function gunYukle(g, zorla) {
  if (durum.veri[g] && !zorla && g !== bugunTR()) return durum.veri[g];
  const [gunluk, komut, canli] = await Promise.all([al(g + ".json"), al("komut_" + g + ".json"), al("canli_" + g + ".json")]);
  if ([gunluk, komut, canli].every(x => x === undefined)) return durum.veri[g] || null;
  durum.veri[g] = {gunluk, komut, canli};
  return durum.veri[g];
}

// ESPN: uygulamada Android köprüsüyle (CORS yok), tarayıcıda fetch
const bekleyenler = {}; let cevapNo = 0;
window.__cevap = (no, metin) => { const f = bekleyenler[no]; delete bekleyenler[no]; if (f) f(metin); };
function dis(url) {
  if (A && A.indir) {
    return new Promise(res => {
      const no = ++cevapNo; bekleyenler[no] = m => { try { res(m ? JSON.parse(m) : null); } catch (e) { res(null); } };
      A.indir(url, no);
      setTimeout(() => { if (bekleyenler[no]) { delete bekleyenler[no]; res(null); } }, 25000);
    });
  }
  return fetch(url).then(r => r.ok ? r.json() : null).catch(() => null);
}

// ---------- pazar sonucu (botun sonuc.secenek_tuttu ile aynı)
function secenekSonuc(metin0, ev, dep, evAd, depAd, iy) {
  if (ev == null || dep == null) return null;
  const m = String(metin0).replace("★ ", "").replace(/\s*\(.*\)$/, "").trim();
  const top = ev + dep;
  const sabit = {
    "MS 1": ev > dep, "MS X": ev === dep, "MS 2": ev < dep, "KG Var": ev > 0 && dep > 0, "KG Yok": ev === 0 || dep === 0,
    "Çifte Şans 1-X": ev >= dep, "Çifte Şans X-2": ev <= dep, "Çifte Şans 1-2": ev !== dep,
    "KG Var ve 2,5 Üst": ev > 0 && dep > 0 && top > 2.5
  };
  if (m in sabit) return sabit[m];
  let r;
  if ((r = m.match(/^(?:MS )?(\d+,5) (Üst|Alt)$/))) { const c = +r[1].replace(",", "."); return r[2] === "Üst" ? top > c : top < c; }
  if ((r = m.match(/^İY\/MS ([1X2])\/([1X2])$/))) {
    if (!iy) return null;
    const s = (a, b) => a > b ? "1" : a === b ? "X" : "2";
    return s(iy[0], iy[1]) === r[1] && s(ev, dep) === r[2];
  }
  if (m.endsWith(" kazanır")) { const t = m.slice(0, -8); if (t === evAd) return ev > dep; if (t === depAd) return dep > ev; }
  if ((r = m.match(/^Handikap: (.+) ([+-]\d+,\d)$/))) { const c = +r[2].replace(",", "."); return (r[1] === evAd ? ev - dep : dep - ev) + c > 0; }
  if ((r = m.match(/^Toplam (\d+,\d) (Üst|Alt)$/))) { const c = +r[1].replace(",", "."); return r[2] === "Üst" ? top > c : top < c; }
  return null;
}
function macSkoru(m, v) {
  const ms = v && v.canli && v.canli.mac_skor && v.canli.mac_skor[m.id];
  if (Array.isArray(m.skor)) return [m.skor[0], m.skor[1], ms && ms[2], ms && ms[3]];
  return ms || null;
}
function secimSonucu(m, metin, v, ana) {
  if (ana && sonucMu(m.tuttu) !== null) return m.tuttu;
  const s = macSkoru(m, v);
  if (!s) return null;
  return secenekSonuc(metin, s[0], s[1], m.ev, m.dep, s[2] != null && s[3] != null ? [s[2], s[3]] : null);
}
function canliTur(t) {
  if (t.tur) return t.tur;
  if (t.kupon || t.kaynak === "komut") return "kupon";
  if (!t.kaynak) return "banko";
  if (t.kaynak === "secenek") {
    if (t.ihtimal >= SISTEM_ALT && t.ihtimal <= SISTEM_UST) return "sistem";
    if (t.ihtimal <= SURPRIZ_UST) return "surpriz";
  }
  return "diger";
}
function kombineSonuc(l) {
  if (l.some(x => x === false)) return false;
  if (l.length && l.every(x => x === true)) return true;
  return null;
}
const tumMaclar = v => ((v && v.gunluk && v.gunluk.tum) || []).concat((v && v.komut && v.komut.tum) || []);

// ---------- seçim nesnesi (takip, kuponum, defter hepsi bunu kullanır)
function secimObj(o) { return {a: o.mid + "|" + o.metin, ekod: espnKodu(o.lig), ...o}; }
function sabahObj(m, metin, p, oran, tur, gun) {
  return secimObj({mid: m.id, ev: m.ev, dep: m.dep, lig: m.lig_kodu, ligAd: m.lig, bas: m.baslama, metin, p, oran, tur,
    kaynak: "sabah", gun: gun || durum.gun, ana: metin === m.secim});
}
function canliObj(t, v, gun) {
  const m = t.mac || tumMaclar(v).find(x => x.id === t.mac_id) || {};
  return secimObj({mid: t.mac_id, ev: t.ev, dep: t.dep, lig: m.lig_kodu, ligAd: m.lig, bas: m.baslama, metin: t.metin, p: t.ihtimal,
    oran: tahminiOran(t.ihtimal), tur: canliTur(t), kaynak: "canli", anahtar: t.anahtar, gun: gun || durum.gun, dakika: t.dakika, skor: t.skor});
}
// bir seçimin sonucu: bot kayıtları, yoksa ESPN skoru
function ayakSonuc(x) {
  const v = durum.veri[x.gun];
  if (x.kaynak === "canli" && v && v.canli) {
    const t = (v.canli.tahminler || []).find(y => y.anahtar === x.anahtar);
    if (t && sonucMu(t.sonuc) !== null) return t.sonuc;
  }
  if (x.kaynak === "sabah" && v) {
    const m = tumMaclar(v).find(y => y.id === x.mid);
    if (m) { const r = secimSonucu(m, x.metin, v, x.metin === m.secim); if (r !== null) return r; }
  }
  const o = durum.olay[x.mid];
  if (o && o.status.type.state === "post") {
    const s = olaySayilari(o);
    return secenekSonuc(x.metin, s.ev, s.dep, x.ev, x.dep, s.iy);
  }
  return null;
}

// ---------- takip listesi
function takipListe() {
  try { return JSON.parse(A ? A.takipAl() : (localStorage.getItem("takip") || "[]")); } catch (e) { return []; }
}
function takipKaydet(l) {
  const j = JSON.stringify(l);
  if (A) A.takipYaz(j); else try { localStorage.setItem("takip", j); } catch (e) {}
  rozetSayilari();
}
const takipVar = a => takipListe().some(x => x.a === a);

// ---------- kuponum (kullanıcının kendi kuponu)
function kuponumKaydet() { depoYaz("kuponum", durum.kuponum); rozetSayilari(); kuponCubugu(); }
const kuponumda = a => durum.kuponum.some(x => x.a === a);

// ---------- seçim düğmeleri: ☆ takip, ＋ kupon
let kayit = [];
function eylem(obj, buyuk) {
  const i = kayit.push(obj) - 1;
  const t = takipVar(obj.a), k = kuponumda(obj.a);
  return `<span class="eylem"><button class="kbtn${k ? " acik" : ""}" onclick="kuponDegis(event,${i})" aria-label="Kupona ekle">${k ? "✓" : "＋"}</button><button class="yildiz${t ? " acik" : ""}${buyuk ? " buyuk" : ""}" onclick="takipDegis(event,${i})" aria-label="Takip">${t ? "★" : "☆"}</button></span>`;
}
function takipDegis(e, i) {
  e.stopPropagation();
  const obj = kayit[i]; if (!obj) return;
  let l = takipListe();
  if (l.some(x => x.a === obj.a)) { l = l.filter(x => x.a !== obj.a); tost("Takipten çıkarıldı"); }
  else { l.push({...obj, eklendi: new Date().toISOString()}); tost("⭐ Takibe alındı – Takip sekmesinden izle"); }
  takipKaydet(l);
  const b = e.currentTarget; const acik = l.some(x => x.a === obj.a);
  b.classList.toggle("acik", acik); b.textContent = acik ? "★" : "☆";
}
function kuponDegis(e, i) {
  e.stopPropagation();
  const obj = kayit[i]; if (!obj) return;
  if (kuponumda(obj.a)) { durum.kuponum = durum.kuponum.filter(x => x.a !== obj.a); tost("Kuponundan çıkarıldı"); }
  else {
    const ayniMac = durum.kuponum.find(x => x.mid === obj.mid);
    if (ayniMac) { tost("Aynı maçtan ikinci seçim eklenemez (ilişkili bahis)"); return; }
    if (durum.kuponum.length >= 10) { tost("Kuponda en fazla 10 maç olabilir"); return; }
    durum.kuponum.push({...obj}); tost("＋ Kuponuna eklendi");
  }
  kuponumKaydet();
  const b = e.currentTarget; const acik = kuponumda(obj.a);
  b.classList.toggle("acik", acik); b.textContent = acik ? "✓" : "＋";
}
function topluTakip(e, idler) {
  e.stopPropagation();
  let l = takipListe(); let eklenen = 0;
  idler.forEach(i => { const o = kayit[i]; if (o && !l.some(x => x.a === o.a)) { l.push({...o, eklendi: new Date().toISOString()}); eklenen++; } });
  takipKaydet(l);
  tost(eklenen ? `⭐ ${eklenen} maç takibe alındı` : "Bu kuponun maçları zaten takipte");
  ciz();
}
function kuponuKopyala(e, idler) {
  e.stopPropagation();
  const yeni = idler.map(i => kayit[i]).filter(Boolean);
  const mids = new Set();
  durum.kuponum = yeni.filter(x => !mids.has(x.mid) && mids.add(x.mid)).map(x => ({...x}));
  kuponumKaydet();
  tost("Kupon, Kuponum'a kopyalandı");
  sayfaAc("kuponum");
}

// ---------- ESPN
async function espnGun(ekod, gun) {   // gun: YYYYMMDD
  const k = ekod + "|" + gun;
  const o = durum.espn[k];
  if (o && Date.now() - o.z < 25000) return o.l;
  const j = await dis(`${ESPN}${ekod}/scoreboard?dates=${gun}&limit=200`);
  const l = (j && j.events) || (o ? o.l : []);
  durum.espn[k] = {z: Date.now(), l};
  return l;
}
function sade(s) {
  const gereksiz = new Set(["fc", "cf", "sc", "ac", "afc", "sd", "cd", "ca", "club", "de", "the", "ud", "rc", "fk", "sk", "if", "bk", "as", "ss", "us", "calcio", "sp", "sv", "vfb", "vfl", "tsg", "1", "spor", "kulubu", "jk"]);
  return String(s).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/ı/g, "i").replace(/[^a-z0-9 ]/g, " ")
    .split(" ").filter(x => x && !gereksiz.has(x)).join(" ");
}
function benzer(x, y) {
  const a = sade(x), b = sade(y);
  if (!a || !b) return 0;
  if (a === b || a.includes(b) || b.includes(a)) return 1;
  const ka = new Set(a.split(" ")), kb = new Set(b.split(" "));
  const ortak = [...ka].filter(w => kb.has(w)).length / Math.max(1, Math.min(ka.size, kb.size));
  return Math.max(ortak, a.slice(0, 5) === b.slice(0, 5) ? 0.7 : 0);
}
function taraflar(o) {
  const c = o.competitions[0].competitors;
  return [c.find(x => x.homeAway === "home"), c.find(x => x.homeAway === "away")];
}
function olayBul(olaylar, it) {
  if (it.eid) { const o = olaylar.find(x => x.id === it.eid); if (o) return o; }
  let enIyi = null, puan = 0;
  const bas = it.bas ? Date.parse(it.bas) : null;
  olaylar.forEach(o => {
    const [ev, dep] = taraflar(o);
    let p = (benzer(ev.team.displayName, it.ev) + benzer(dep.team.displayName, it.dep)) / 2;
    if (bas && Math.abs(Date.parse(o.date) - bas) <= 1800e3) p += 0.4;
    if (p > puan) { puan = p; enIyi = o; }
  });
  return puan >= 0.9 ? enIyi : null;
}
const ymd = d => d.toISOString().slice(0, 10).replace(/-/g, "");
async function macOlayi(it) {   // it: {mid, ev, dep, bas, ekod, eid?}
  if (!it.ekod || !it.bas) return null;
  const b = new Date(it.bas);
  const olaylar = (await Promise.all([ymd(new Date(b - 864e5)), ymd(b)].map(g => espnGun(it.ekod, g)))).flat();
  const o = olayBul(olaylar, it);
  if (o) durum.olay[it.mid] = o;
  return o;
}
function olaySayilari(o) {
  const [ev, dep] = taraflar(o);
  const st = t => Object.fromEntries((t.statistics || []).map(s => [s.name, s.displayValue]));
  const se = st(ev), sd = st(dep);
  const det = (o.competitions[0].details || []);
  const kart = id => det.filter(d => d.team && d.team.id === id && /Card/i.test((d.type && d.type.text) || "")).length;
  const kirmizi = id => det.filter(d => d.team && d.team.id === id && /Red Card/i.test((d.type && d.type.text) || "")).length;
  const iy = t => t.linescores && t.linescores[0] ? +t.linescores[0].displayValue : null;
  return {
    ev: +ev.score || 0, dep: +dep.score || 0, evAd: ev.team.displayName, depAd: dep.team.displayName,
    evId: ev.team.id, depId: dep.team.id,
    korner: [+se.wonCorners || 0, +sd.wonCorners || 0], sut: [+se.totalShots || 0, +sd.totalShots || 0],
    isabet: [+se.shotsOnTarget || 0, +sd.shotsOnTarget || 0], top: [parseFloat(se.possessionPct) || 0, parseFloat(sd.possessionPct) || 0],
    kart: [kart(ev.team.id), kart(dep.team.id)], kirmizi: [kirmizi(ev.team.id), kirmizi(dep.team.id)],
    iy: iy(ev) != null && iy(dep) != null ? [iy(ev), iy(dep)] : null,
    durum: o.status.type.state, ad: o.status.type.name, dk: o.status.displayClock, periyot: o.status.period,
    detay: o.status.type.shortDetail, olaylar: det
  };
}
// Takipteki seçimin anlık durumu
function canliDurum(it, s) {
  const v = durum.veri[it.gun];
  if (it.kaynak === "canli" && v && v.canli) {
    const t = (v.canli.tahminler || []).find(x => x.anahtar === it.anahtar);
    if (t && sonucMu(t.sonuc) !== null) return {sonuc: t.sonuc, kesin: true, not: "bot sonucu"};
  }
  if (it.kaynak === "sabah" && v && v.gunluk) {
    const m = tumMaclar(v).find(x => x.id === it.mid);
    if (m && m.secim === it.metin && sonucMu(m.tuttu) !== null) return {sonuc: m.tuttu, kesin: true, not: "karne"};
  }
  if (!s) return {sonuc: null, kesin: false, not: ""};
  if (s.durum === "pre") return {sonuc: null, kesin: false, not: "başlamadı"};
  const bitti = s.durum === "post";
  const m = it.metin.replace(/\s*\(.*\)$/, "").trim();
  let r;
  const esik = (deger, c, yon, ad) => {
    const not = `şu an ${deger} ${ad}`;
    if (yon === "Üst") return deger > c ? {sonuc: true, kesin: true, not} : bitti ? {sonuc: false, kesin: true, not} : {sonuc: null, kesin: false, not: `${not} · ${Math.floor(c) + 1 - deger} daha lazım`};
    return deger > c ? {sonuc: false, kesin: true, not} : bitti ? {sonuc: true, kesin: true, not} : {sonuc: null, kesin: false, not: `${not} · tutuyor`};
  };
  if ((r = m.match(/^Korner (\d+,5) (Üst|Alt)$/))) return esik(s.korner[0] + s.korner[1], +r[1].replace(",", "."), r[2], "korner");
  if ((r = m.match(/^Kart (\d+,5) (Üst|Alt)$/))) return esik(s.kart[0] + s.kart[1], +r[1].replace(",", "."), r[2], "kart");
  if ((r = m.match(/^İY (\d+,5) (Üst|Alt)$/))) {
    const g = s.periyot <= 1 && !bitti && s.ad !== "STATUS_HALFTIME" ? s.ev + s.dep : s.iy ? s.iy[0] + s.iy[1] : s.ev + s.dep;
    const iyBitti = bitti || s.periyot >= 2 || s.ad === "STATUS_HALFTIME";
    const c = +r[1].replace(",", ".");
    if (r[2] === "Üst") return g > c ? {sonuc: true, kesin: true, not: `İY ${g} gol`} : iyBitti ? {sonuc: false, kesin: true, not: `İY ${g} gol`} : {sonuc: null, kesin: false, not: `İY şu an ${g} gol`};
    return g > c ? {sonuc: false, kesin: true, not: `İY ${g} gol`} : iyBitti ? {sonuc: true, kesin: true, not: `İY ${g} gol`} : {sonuc: null, kesin: false, not: `İY şu an ${g} gol · tutuyor`};
  }
  if ((r = m.match(/^(?:MS )?(\d+,5) (Üst|Alt)$/))) return esik(s.ev + s.dep, +r[1].replace(",", "."), r[2], "gol");
  if (m === "KG Var" && s.ev > 0 && s.dep > 0) return {sonuc: true, kesin: true, not: "iki takım da attı"};
  if (m === "KG Yok" && s.ev > 0 && s.dep > 0) return {sonuc: false, kesin: true, not: "iki takım da attı"};
  const simdi = secenekSonuc(m, s.ev, s.dep, it.ev, it.dep, s.iy);
  if (bitti) return {sonuc: simdi, kesin: simdi !== null, not: ""};
  return {sonuc: null, kesin: false, not: simdi === null ? "devam ediyor" : simdi ? "şu an tutuyor ✓" : "şu an tutmuyor"};
}

// ---------- değer (botun /ev hesabı)
const VERGI_ESIK = 66935, VERGI = 0.20;
function degerHesabi(ay, canli, tutar) {
  const esik = canli ? 0.05 : 0.03;
  const O = ay.reduce((x, a) => x * a[0], 1), P = ay.reduce((x, a) => x * a[1], 1);
  let etkin = O;
  if (tutar > 0) { const od = tutar * O; etkin = (od - Math.max(0, od - VERGI_ESIK) * VERGI) / tutar; }
  const e = P * etkin - 1;
  const b = etkin - 1, kelly = b > 0 ? Math.max(0, Math.min(0.02, ((b * P - (1 - P)) / b) * 0.25)) : 0;
  return {O, P, e, esik, etkin, kelly, karar: e >= esik ? "iyi" : e > 0 ? "sinir" : "kotu"};
}
const isaretliYz = x => (x >= 0 ? "+" : "") + (x * 100).toFixed(1).replace(".", ",") + "%";
