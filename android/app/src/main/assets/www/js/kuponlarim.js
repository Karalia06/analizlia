// Analizlia – Kuponlarım: ekran görüntüsünden kupon okuma (cihaz üzerinde), canlı takip, tutma olasılığı
"use strict";
durum.kuponlarim = depoAl("kuponlarim", []);
const kuponlarimKaydet = () => depoYaz("kuponlarim", durum.kuponlarim);

// ---------- olasılık motoru
function poissonP(k, l) { let p = Math.exp(-l); for (let i = 1; i <= k; i++) p *= l / i; return p; }
function enAzK(ps, k) {   // Poisson-binom: en az k tanesinin tutma olasılığı
  let dp = [1];
  ps.forEach(p => { const y = new Array(dp.length + 1).fill(0); dp.forEach((v, j) => { y[j] += v * (1 - p); y[j + 1] += v * p; }); dp = y; });
  return dp.slice(k).reduce((x, v) => x + v, 0);
}
function karOlasiligi(ps, oranlar, k) {   // sistem kuponunda toplam getirinin yatırılanı geçme olasılığı
  const n = ps.length; if (n > 12 || oranlar.some(o => !(o > 1))) return null;
  const komb = (a, b) => { let r = 1; for (let i = 1; i <= b; i++) r = r * (a - b + i) / i; return r; };
  const maliyet = komb(n, k);
  let top = 0;
  for (let m = 0; m < (1 << n); m++) {
    let p = 1; const w = [];
    for (let i = 0; i < n; i++) { if (m >> i & 1) { p *= ps[i]; w.push(oranlar[i]); } else p *= 1 - ps[i]; }
    if (w.length < k || p === 0) continue;
    const e = new Array(k + 1).fill(0); e[0] = 1;   // e_k: k'li kombinasyonların oran çarpımları toplamı
    w.forEach(o => { for (let j = Math.min(k, w.length); j >= 1; j--) e[j] += e[j - 1] * o; });
    if (e[k] > maliyet) top += p;
  }
  return top;
}
function kuponOlasiligi(k, ps) {
  if (k.tip === "sistem" && k.k && k.k < ps.length) return enAzK(ps, k.k);
  return ps.reduce((x, p) => x * p, 1);
}
const etiketGuven = p => p >= 0.5 ? ["Yüksek", "r-guclu"] : p >= 0.2 ? ["Orta", "r-orta"] : ["Düşük", "r-yatti"];

// bir ayağın maç öncesi olasılığı: botta varsa botun yüzdesi, yoksa orandan
function botMaci(a) {
  for (const g of [bugunTR(), gunEkle(bugunTR(), -1), a.gun].filter(Boolean)) {
    const v = durum.veri[g]; if (!v) continue;
    const m = tumMaclar(v).find(x => (a.mid && x.id === a.mid) || (benzer(x.ev, a.ev) >= 0.9 && benzer(x.dep, a.dep) >= 0.9));
    if (m) return m;
  }
  return null;
}
function oncekiP(a) {
  const m = botMaci(a);
  if (m) {
    const met = a.metin;
    if (m.pazarlar && m.pazarlar[met] != null) return [m.pazarlar[met], "bot"];
    if (m.secim === met || m.secim_metin === met) return [m.ihtimal, "bot"];
    const s = (m.secenekler || []).find(x => x.metin === met); if (s) return [s.p, "bot"];
  }
  if (a.oran > 1) return [Math.min(0.97, IDDAA_PAYI / a.oran), "oran"];
  return [0.5, "yok"];
}
// canlı olasılık: kalan süreye göre Poisson (gol pazarları), biten seçimde 1/0
function ayakCanli(a) {
  const o = durum.olay[a.mid]; const s = o ? olaySayilari(o) : null;
  const d = canliDurum(a, s);
  if (d.sonuc === true || d.sonuc === false) return {p: d.sonuc ? 1 : 0, s, d, sonuc: d.sonuc};
  const r = ayakSonuc(a); if (r !== null) return {p: r ? 1 : 0, s, d, sonuc: r};
  const p0 = a.p0 != null ? a.p0 : oncekiP(a)[0];
  if (!s || s.durum !== "in" || (a.spor && a.spor !== "futbol")) return {p: p0, s, d, sonuc: null};
  let dk = parseInt(String(s.dk)) || (s.periyot >= 2 ? 60 : 20);
  if (s.ad === "STATUS_HALFTIME") dk = 45;
  const f = Math.max(0, Math.min(1, (95 - dk) / 95));
  const m = botMaci(a);
  const lh = (m && m.lh) || 1.45, la = (m && m.la) || 1.15;
  let top = 0, bilinen = true;
  for (let i = 0; i <= 8 && bilinen; i++) for (let j = 0; j <= 8; j++) {
    const r = secenekSonuc(a.metin, s.ev + i, s.dep + j, a.ev, a.dep, null);
    if (r === null) { bilinen = false; break; }
    if (r) top += poissonP(i, lh * f) * poissonP(j, la * f);
  }
  return {p: bilinen ? Math.max(0.001, Math.min(0.999, top)) : p0, s, d, sonuc: null, canli: bilinen};
}

// ---------- fikstür havuzu (bot + ESPN, dün/bugün/yarın)
async function fiksturYukle() {
  if (durum.fikstur && Date.now() - durum.fikstur.z < 10 * 60e3) return durum.fikstur.l;
  const gunler = [gunEkle(bugunTR(), -1), bugunTR(), gunEkle(bugunTR(), 1)];
  await Promise.all(gunler.slice(0, 2).map(g => gunYukle(g)));
  const l = [];
  gunler.slice(0, 2).forEach(g => tumMaclar(durum.veri[g]).forEach(m => l.push({ev: m.ev, dep: m.dep, bas: m.baslama, lig: m.lig_kodu, ligAd: m.lig, spor: m.spor || "futbol", mid: m.id, ekod: espnKodu(m.lig_kodu), gun: g})));
  const SPOR = {"soccer/all": "futbol", "basketball/nba": "basketbol", "hockey/nhl": "hokey"};
  const ESPNGUN = gunler.map(g => g.replace(/-/g, ""));
  const sonuc = await Promise.all(Object.keys(SPOR).flatMap(ek => ESPNGUN.map(async g => ({ek, l: await espnGun(ek, g)}))));
  sonuc.forEach(({ek, l: olaylar}) => (olaylar || []).forEach(o => {
    const [ev, dep] = taraflar(o); if (!ev || !dep) return;
    const var_ = l.find(x => benzer(x.ev, ev.team.displayName) >= 0.9 && benzer(x.dep, dep.team.displayName) >= 0.9);
    if (var_) { var_.eid = var_.eid || o.id; if (!var_.ekod) var_.ekod = ek; return; }
    const lig = (o.season && o.season.slug) || "";
    l.push({ev: ev.team.displayName, dep: dep.team.displayName, bas: o.date, ekod: ek, eid: o.id, spor: SPOR[ek], mid: "e" + o.id,
      ligAd: ((o.competitions[0].league || {}).name) || lig.replace(/-/g, " "), gun: bugunTR()});
  }));
  durum.fikstur = {z: Date.now(), l};
  return l;
}
function fiksturBul(metin1, metin2) {   // iki takım adına en uyan maçlar
  const l = (durum.fikstur && durum.fikstur.l) || [];
  return l.map(f => {
    const a = Math.max(benzer(f.ev, metin1), benzerKismi(metin1, f.ev)), b = Math.max(benzer(f.dep, metin2 || ""), benzerKismi(metin2 || "", f.dep));
    const ters = Math.max(benzer(f.dep, metin1), benzerKismi(metin1, f.dep)) + Math.max(benzer(f.ev, metin2 || ""), benzerKismi(metin2 || "", f.ev));
    return {f, puan: Math.max(a + b, ters * 0.95)};
  }).filter(x => x.puan >= 1.2).sort((x, y) => y.puan - x.puan).slice(0, 4);
}
function benzerKismi(metin, takim) {   // "GALATASARAY A.Ş." ↔ "Galatasaray"; kısaltmalarda ilk 4 harf
  const a = sade(metin), b = sade(takim); if (!a || !b) return 0;
  const ka = a.split(" "), kb = b.split(" ");
  const uz = kb.filter(w => w.length >= 3);
  if (!uz.length) return 0;
  const tut = uz.filter(w => ka.some(x => x === w || (x.length >= 4 && w.startsWith(x)) || (w.length >= 4 && x.startsWith(w.slice(0, 4))))).length;
  return tut / uz.length;
}

// ---------- ekran görüntüsünü okuma (ML Kit satırları → maçlar, seçimler, oranlar)
function secimBul(t0, ev, dep) {
  const t = t0.toLocaleLowerCase("tr").replace(/\s+/g, " ");
  let r;
  if ((r = t.match(/(?:iy\/ms|ilk ?yarı ?\/ ?maç ?sonucu)\s*[:\-]?\s*([12x0])\s*\/\s*([12x0])/))) return `İY/MS ${r[1].replace("0", "x").toUpperCase()}/${r[2].replace("0", "x").toUpperCase()}`;
  if ((r = t.match(/(?:çifte ?şans|çş|cs)\s*[:\-]?\s*(1\s*-?\s*x|x\s*-?\s*2|1\s*-?\s*2)\b/))) { const v = r[1].replace(/\s|-/g, "").toUpperCase(); return `Çifte Şans ${v[0]}-${v[1]}`; }
  if ((r = t.match(/(?:karşılıklı ?gol|kg|k\.g\.)\s*[:\-]?\s*(var|yok|evet|hayır)/))) return /var|evet/.test(r[1]) ? "KG Var" : "KG Yok";
  if ((r = t.match(/korner[^0-9]*(\d+[,.]5)[^a-zü]*(alt|üst)/)) || (r = t.match(/korner.*?(alt|üst)\s*\(?(\d+[,.]5)/))) {
    const [c, y] = /\d/.test(r[1]) ? [r[1], r[2]] : [r[2], r[1]]; return `Korner ${c.replace(".", ",")} ${y === "üst" ? "Üst" : "Alt"}`;
  }
  if ((r = t.match(/kart[^0-9]*(\d+[,.]5)[^a-zü]*(alt|üst)/))) return `Kart ${r[1].replace(".", ",")} ${r[2] === "üst" ? "Üst" : "Alt"}`;
  if ((r = t.match(/(?:ilk ?yarı|iy)[^:]*?(\d+[,.]5)[^a-zü:]*:?\s*(alt|üst)/))) return `İY ${r[1].replace(".", ",")} ${r[2] === "üst" ? "Üst" : "Alt"}`;
  if ((r = t.match(/toplam ?sayı[^0-9]*(\d+[,.]\d)[^a-zü]*:?\s*(alt|üst)/)) || (r = t.match(/(?:alt\/üst|a\/ü)\s*(\d{3}[,.]\d)\s*:?\s*(alt|üst)/))) return `Toplam ${r[1].replace(".", ",")} ${r[2] === "üst" ? "Üst" : "Alt"}`;
  if ((r = t.match(/(\d+[,.]5)[^a-zü:]*(?:gol)?[^:]*:\s*(alt|üst)/)) || (r = t.match(/(?:alt\/üst|a\/ü|gol)\s*(\d+[,.]5)\s*:?\s*(alt|üst)/)) || (r = t.match(/(\d+[,.]5)\s*(?:gol\s*)?(alt|üst)\b/))) return `${r[1].replace(".", ",")} ${r[2] === "üst" ? "Üst" : "Alt"}`;
  if ((r = t.match(/(alt|üst)\s*\(?\s*(\d+[,.]5)\)?/))) return `${r[2].replace(".", ",")} ${r[1] === "üst" ? "Üst" : "Alt"}`;
  if ((r = t.match(/(?:maç ?sonucu|ms|mac sonucu)[^:0-9x]*[:\-]?\s*\(?\s*([12x0])\b/))) {
    const v = r[1] === "0" ? "X" : r[1].toUpperCase();
    return /uzt|basket|nba/.test(t) && v !== "X" ? `${v === "1" ? ev : dep} kazanır` : `MS ${v}`;
  }
  if ((r = t.match(/(?:ilk ?yarı ?sonucu|iy)\s*[:\-]?\s*([12x0])\b/))) return `İY ${r[1] === "0" ? "X" : r[1].toUpperCase()}`;
  return null;
}
function kuponCoz(ocr) {
  const sat = (ocr.satirlar || []).slice().sort((a, b) => a.y - b.y || a.x - b.x);
  const satirlar = [];   // aynı hizadaki satırları birleştir
  sat.forEach(s => {
    const son = satirlar[satirlar.length - 1];
    if (son && Math.abs(son.y - s.y) < Math.max(10, Math.min(son.h, s.h) * 0.55)) { son.parcalar.push(s); son.t = son.parcalar.sort((a, b) => a.x - b.x).map(x => x.t).join("  "); }
    else satirlar.push({y: s.y, h: s.h, parcalar: [s], t: s.t});
  });
  const tumMetin = satirlar.map(s => s.t).join("\n");
  const ORAN = /(?<![\d,.])(\d{1,3}[.,]\d{2})(?![\d%])/g;
  // maç satırları
  const maclar = [];
  satirlar.forEach((s, i) => {
    const t = s.t.replace(/^\s*\d{3,6}\s+/, "").replace(/\b\d{1,2}[:.]\d{2}\b/g, " ");
    const r = t.match(/([A-Za-zÇĞİÖŞÜçğıöşü0-9 .'&]{2,40}?)\s+(?:-|–|—|vs\.?|v)\s+([A-Za-zÇĞİÖŞÜçğıöşü0-9 .'&]{2,40})/);
    let adaylar = [];
    if (r) adaylar = fiksturBul(r[1].trim(), r[2].trim());
    else {
      const l = (durum.fikstur && durum.fikstur.l) || [];
      const tekli = l.filter(f => benzerKismi(t, f.ev) >= 0.99 && benzerKismi(t, f.dep) >= 0.99);
      adaylar = tekli.map(f => ({f, puan: 2}));
    }
    if (r || adaylar.length) maclar.push({i, ham: r ? `${r[1].trim()} - ${r[2].trim()}` : t.trim(), ev: r ? r[1].trim() : "", dep: r ? r[2].trim() : "", adaylar});
  });
  const ayaklar = maclar.map((m, n) => {
    const bitis = n + 1 < maclar.length ? maclar[n + 1].i : satirlar.length;
    const bolge = satirlar.slice(m.i, Math.min(bitis, m.i + 6));
    const metin = bolge.map(s => s.t).join("  ");
    const f = m.adaylar[0] && m.adaylar[0].f;
    const secimHam = bolge.slice(1).map(s => s.t).join("  ");
    const secim = secimBul(metin, f ? f.ev : m.ev, f ? f.dep : m.dep);
    const oranlar = [...bolge.map(s => s.t).join("  ").replace(/toplam.*|kazanç.*|tutar.*|misli.*/gi, "").matchAll(ORAN)].map(x => +x[1].replace(",", ".")).filter(x => x >= 1.01 && x < 100);
    return {ham: m.ham, secimHam: secimHam.slice(0, 80), ev: f ? f.ev : m.ev, dep: f ? f.dep : m.dep, fikstur: f || null, adaylar: m.adaylar.map(x => x.f),
      metin: secim || "", oran: oranlar.length ? oranlar[oranlar.length - 1] : null, emin: !!(f && secim && oranlar.length) && m.adaylar[0].puan >= 1.6};
  });
  const tm = tumMetin.toLocaleLowerCase("tr");
  let tip = "kombine", k = null, r;
  if ((r = tm.match(/sistem\s*[:\-]?\s*(\d{1,2})\s*\/\s*(\d{1,2})/)) || (r = tm.match(/(\d{1,2})\s*\/\s*(\d{1,2})\s*sistem/))) { tip = "sistem"; k = +r[1]; }
  else if (/sistem/.test(tm) && (r = tm.match(/\b(\d{1,2})\s*\/\s*(\d{1,2})\b/))) { tip = "sistem"; k = +r[1]; }
  const tor = tm.match(/toplam ?oran\D{0,12}(\d{1,6}[.,]\d{1,2})/);
  return {tip, k, toplam_oran: tor ? +tor[1].replace(/\.(?=\d{3})/g, "").replace(",", ".") : null, ayaklar, ham: tumMetin};
}
window.__ocrBasladi = () => modalAc(`<div class="baslik">📷 Kupon okunuyor…</div><div>Görüntü telefonunda işleniyor; hiçbir yere gönderilmiyor.</div>`);
window.__ocr = async metin => {
  if (!metin) { modalAc(`<div class="baslik">Okunamadı</div><div>Görüntüden yazı çıkarılamadı. Daha net bir ekran görüntüsü dene ya da kuponu elle ekle.</div><div class="dugmeler"><button class="btn" onclick="modalKapat()">Tamam</button></div>`); return; }
  modalAc(`<div class="baslik">📷 Maçlar eşleştiriliyor…</div><div>Kupondaki takımlar bugünün bülteniyle karşılaştırılıyor.</div>`);
  await fiksturYukle();
  const t = kuponCoz(JSON.parse(metin));
  modalKapat();
  if (!t.ayaklar.length) t.ayaklar.push(bosAyak());
  durum.taslak = {...t, kaynak: "ekran"};
  if (!durum.sayfalar.length || durum.sayfalar[durum.sayfalar.length - 1].ad !== "kuponOnay") { durum.sekme = "menu"; durum.sayfalar = [{ad: "kuponlarim"}, {ad: "kuponOnay"}]; }
  ciz(); window.scrollTo(0, 0);
};
const bosAyak = () => ({ham: "", ev: "", dep: "", fikstur: null, adaylar: [], metin: "", oran: null, emin: false});
function kuponGorseliSec() {
  if (A && A.kuponGorseliSec) A.kuponGorseliSec();
  else tost("Ekran görüntüsü okuma uygulamada çalışır");
}
async function elleEkle() {
  await fiksturYukle();
  durum.taslak = {tip: "kombine", k: null, toplam_oran: null, ayaklar: [bosAyak()], kaynak: "elle"};
  sayfaAc("kuponOnay");
}

// ---------- onay ekranı
function secimSecenekleri(a) {
  const sp = (a.fikstur && a.fikstur.spor) || "futbol";
  let l = sp === "futbol" ? ["MS 1", "MS X", "MS 2", "Çifte Şans 1-X", "Çifte Şans X-2", "Çifte Şans 1-2", "KG Var", "KG Yok", "KG Var ve 2,5 Üst",
    ...["0,5", "1,5", "2,5", "3,5", "4,5"].flatMap(c => [`${c} Üst`, `${c} Alt`]), "İY 0,5 Üst", "İY 0,5 Alt", "İY 1,5 Üst", "İY 1,5 Alt",
    ...["1", "X", "2"].flatMap(x => ["1", "X", "2"].map(y => `İY/MS ${x}/${y}`))]
    : [`${a.ev || "Ev"} kazanır`, `${a.dep || "Deplasman"} kazanır`];
  if (a.metin && !l.includes(a.metin)) l = [a.metin, ...l];
  return l;
}
SAYFA.kuponOnay = {
  baslik: () => durum.taslak && durum.taslak.kaynak === "ekran" ? "Okunan kuponu kontrol et" : "Kupon ekle",
  ciz() {
    const t = durum.taslak; if (!t) return `<div class="bos">Taslak yok.</div>`;
    const emin = t.ayaklar.filter(a => a.emin).length;
    let html = t.kaynak === "ekran" ? `<div class="kart gerekce">Kuponda <b>${t.ayaklar.length}</b> maç buldum${t.ayaklar.length - emin ? `; <b>${t.ayaklar.length - emin}</b> tanesinden emin değilim (sarı)` : ""}. Maçı, seçimi ve oranı kontrol et, gerekirse düzelt.</div>` : "";
    html += t.ayaklar.map((a, i) => {
      const secenekler = [...new Map([...(a.fikstur ? [a.fikstur] : []), ...a.adaylar].map(f => [f.ev + f.dep, f])).values()];
      return `<div class="kart${a.emin ? "" : " emin-degil"}">
        <div class="satir"><b class="ara">${i + 1}. maç</b><button class="sil" onclick="durum.taslak.ayaklar.splice(${i},1);ciz()">✕</button></div>
        ${a.ham ? `<div class="kucuk">Kuponda: ${h(a.ham)}${a.secimHam ? " · " + h(a.secimHam) : ""}</div>` : ""}
        <select class="secici" onchange="taslakMac(${i},this.value)">
          <option value="">${a.fikstur ? "" : "— Maç seç —"}</option>
          ${secenekler.map((f, j) => `<option value="${j}" ${a.fikstur && f.ev === a.fikstur.ev && f.dep === a.fikstur.dep ? "selected" : ""}>${h(f.ev)} – ${h(f.dep)} · ${saat(f.bas)}</option>`).join("")}
        </select>
        <input class="ara-kutu" style="margin-top:6px" placeholder="🔍 Maç ara (takım adı)" oninput="taslakAra(${i},this.value)">
        <div id="arasonuc${i}"></div>
        <div class="girdi" style="margin-top:8px"><select class="secici" style="margin:0;flex:2" onchange="durum.taslak.ayaklar[${i}].metin=this.value">
          ${a.metin ? "" : `<option value="">— Seçim —</option>`}${secimSecenekleri(a).map(s => `<option ${s === a.metin ? "selected" : ""}>${h(s)}</option>`).join("")}</select>
          <input inputmode="decimal" style="flex:1" placeholder="Oran" value="${a.oran ? sayi(a.oran) : ""}" onchange="durum.taslak.ayaklar[${i}].oran=sayiOku(this.value)||null"></div>
      </div>`;
    }).join("");
    const n = t.ayaklar.length;
    html += `<div class="dugmeler"><button class="btn ikincil" onclick="durum.taslak.ayaklar.push(bosAyak());ciz()">+ Maç ekle</button></div>
      <h2>Kupon tipi</h2><div class="kart"><div class="cipler">
        <button class="cip${t.tip !== "sistem" ? " secili" : ""}" onclick="durum.taslak.tip='kombine';ciz()">Kombine</button>
        <button class="cip${t.tip === "sistem" ? " secili" : ""}" onclick="durum.taslak.tip='sistem';durum.taslak.k=durum.taslak.k||Math.max(1,${n}-1);ciz()">Sistem</button>
        ${t.tip === "sistem" ? `<select class="secici" style="margin:0;width:auto" onchange="durum.taslak.k=+this.value">${Array.from({length: Math.max(1, n - 1)}, (_, j) => j + 1).map(k => `<option value="${k}" ${k === t.k ? "selected" : ""}>${k}/${n}</option>`).join("")}</select>` : ""}</div>
      ${t.toplam_oran ? `<div class="kucuk" style="margin-top:6px">Kupondaki toplam oran: ${sayi(t.toplam_oran)}</div>` : ""}</div>
      <div class="dugmeler"><button class="btn genis" onclick="taslakKaydet()">✓ Kuponlarım'a ekle ve canlı takip et</button></div>`;
    return html;
  }
};
function taslakMac(i, j) {
  const a = durum.taslak.ayaklar[i];
  const secenekler = [...new Map([...(a.fikstur ? [a.fikstur] : []), ...a.adaylar].map(f => [f.ev + f.dep, f])).values()];
  const f = secenekler[+j]; if (!f) return;
  a.fikstur = f; a.ev = f.ev; a.dep = f.dep; a.emin = !!(a.metin && a.oran); ciz();
}
function taslakAra(i, q) {
  const kutu = document.getElementById("arasonuc" + i); if (!kutu) return;
  if (q.trim().length < 3) { kutu.innerHTML = ""; return; }
  const l = ((durum.fikstur && durum.fikstur.l) || []).filter(f => benzerKismi(q, f.ev) >= 0.99 || benzerKismi(q, f.dep) >= 0.99 || sade(f.ev + " " + f.dep).includes(sade(q))).slice(0, 6);
  durum.araSonuc = l;
  kutu.innerHTML = l.map((f, j) => `<div class="menusatir" onclick="taslakAraSec(${i},${j})"><span class="ara">${h(f.ev)} – ${h(f.dep)} <small>${saat(f.bas)} · ${h(f.ligAd || f.spor || "")}</small></span></div>`).join("") || `<div class="kucuk">Bulunamadı.</div>`;
}
function taslakAraSec(i, j) {
  const f = durum.araSonuc[j]; const a = durum.taslak.ayaklar[i];
  a.fikstur = f; a.ev = f.ev; a.dep = f.dep; a.adaylar = [f, ...a.adaylar]; a.emin = !!(a.metin && a.oran); ciz();
}
function taslakKaydet() {
  const t = durum.taslak;
  const eksik = t.ayaklar.findIndex(a => !a.ev || !a.metin);
  if (eksik >= 0) { tost(`${eksik + 1}. maçın takımını ve seçimini tamamla`); return; }
  const ayaklar = t.ayaklar.map(a => {
    const f = a.fikstur || {};
    const mid = f.mid || ("x" + sade(a.ev + a.dep).replace(/ /g, ""));
    const ayak = {a: mid + "|" + a.metin, mid, eid: f.eid || null, ekod: f.ekod || null, ev: a.ev, dep: a.dep, bas: f.bas || null, lig: f.lig || null, ligAd: f.ligAd || "",
      spor: f.spor || "futbol", metin: a.metin, oran: a.oran, gun: f.gun || bugunTR(), kaynak: "kupon", tur: "kupon"};
    const [p0, kp] = oncekiP(ayak); ayak.p0 = p0; ayak.pKaynak = kp; ayak.p = p0;
    return ayak;
  });
  const k = {id: Date.now().toString(36), eklendi: new Date().toISOString(), kaynak: t.kaynak, tip: t.tip, k: t.tip === "sistem" ? (t.k || ayaklar.length - 1) : null,
    toplam_oran: t.toplam_oran || ayaklar.reduce((x, a) => x * (a.oran || 1), 1), ayaklar};
  durum.kuponlarim.unshift(k); kuponlarimKaydet();
  // maçları Takip'e de ekle (gol/bitiş bildirimleri için)
  const l = takipListe();
  ayaklar.forEach(a => { if (a.ekod && a.bas && !l.some(x => x.a === a.a)) l.push({...a, eklendi: k.eklendi}); });
  takipKaydet(l);
  durum.taslak = null;
  durum.sayfalar = [{ad: "kuponlarim"}]; durum.sekme = "menu";
  tost("🎟️ Kupon eklendi · canlı takip başladı");
  ciz(); SAYFA.kuponlarim.yenile(durum.sayfalar[0]);
}

// ---------- Kuponlarım sayfası
SAYFA.kuponlarim = {
  baslik: () => "Kuponlarım",
  async yenile(ust) {
    const gunler = [...new Set(durum.kuponlarim.flatMap(k => k.ayaklar.map(a => a.gun)))];
    const [bot] = await Promise.all([al("kuponlarim.json"), ...gunler.map(g => gunYukle(g))]);
    if (bot) durum.botKuponlari = bot;
    await Promise.all(durum.kuponlarim.flatMap(k => k.ayaklar).filter(a => a.ekod && a.bas).map(a => macOlayi(a)));
    const u = durum.sayfalar[durum.sayfalar.length - 1];
    if (u && u.ad === "kuponlarim") ciz();
  },
  ciz() {
    let html = `<div class="dugmeler" style="margin-top:0"><button class="btn" onclick="kuponGorseliSec()">📷 Ekran görüntüsünden ekle</button><button class="btn ikincil" onclick="elleEkle()">✍️ Elle ekle</button></div>
      <div class="kucuk" style="margin:6px 4px 8px">İpucu: iddaa uygulamasında kuponun ekran görüntüsünü al, <b>Paylaş → Analizlia</b> de. Görüntü telefonunda okunur, hiçbir yere gönderilmez.</div>`;
    if (!durum.kuponlarim.length) html += `<div class="bos">🎟️ Henüz kupon eklemedin.<br><span class="kucuk">Oynadığın kuponun ekran görüntüsünü yükle; maçlar tek tek eklenir, canlı takip edilir ve kuponun tutma olasılığı anlık hesaplanır.</span></div>`;
    html += durum.kuponlarim.map((k, ki) => kuponlarimKutusu(k, ki)).join("");
    const bk = durum.botKuponlari && durum.botKuponlari.kuponlar;
    if (bk && bk.length) {
      html += `<h2>Telegram'dan eklenen kuponlar</h2>` + bk.slice().reverse().slice(0, 10).map(k => {
        const ay = k.ayaklar || [];
        const r = ay.map(a => a.son_durum === "tuttu" ? true : a.son_durum === "yatti" ? false : null);
        const ps = ay.map((a, i) => r[i] === true ? 1 : r[i] === false ? 0 : Math.min(0.97, IDDAA_PAYI / (a.oran || 2)));
        const kk = {tip: k.tip, k: k.sistem ? +String(k.sistem).split("/")[0] : null};
        const P = kuponOlasiligi(kk, ps);
        return kuponKutusu(`${k.tip === "sistem" ? "Sistem " + k.sistem : kac(ay.length) + " Kombine"} · #${k.no}`, P,
          ay.map((a, i) => ({baslik: `${a.ev} – ${a.dep}`, metin: a.secim, p: ps[i], oran: a.oran, ek: a.skor ? a.skor.join("-") + (a.asama === "in" ? " canlı" : "") : saat(a.baslama), sonuc: r[i]})),
          `Toplam oran ${sayi(k.toplam_oran)}`, botKuponDurumu(kk, r), null);
      }).join("");
    }
    return html;
  }
};
function botKuponDurumu(kk, r) {
  const n = r.length, t = r.filter(x => x === true).length, y = r.filter(x => x === false).length;
  const gerek = kk.tip === "sistem" && kk.k ? kk.k : n;
  if (t >= gerek && (kk.tip === "sistem" || y === 0)) return rozetSonuc(true) + " ";
  if (n - y < gerek) return rozetSonuc(false) + " ";
  return "";
}
function kuponlarimKutusu(k, ki) {
  const c = k.ayaklar.map(ayakCanli);
  const ps = c.map(x => x.p);
  const P = kuponOlasiligi(k, ps);
  const bekleyen = c.filter(x => x.sonuc === null).length;
  const alt = kuponOlasiligi(k, ps.map((p, i) => c[i].sonuc === null ? p * 0.92 : p)), ust = kuponOlasiligi(k, ps.map((p, i) => c[i].sonuc === null ? Math.min(0.99, p * 1.06) : p));
  const [et, es] = etiketGuven(P);
  const sistem = k.tip === "sistem" && k.k < ps.length;
  const yatan = c.filter(x => x.sonuc === false).length, tutan = c.filter(x => x.sonuc === true).length;
  const bitti = sistem ? (tutan >= k.k || k.ayaklar.length - yatan < k.k) : (yatan > 0 || bekleyen === 0);
  const genel = bitti ? (sistem ? tutan >= k.k : yatan === 0) : null;
  const kar = sistem ? karOlasiligi(ps, k.ayaklar.map(a => a.oran), k.k) : null;
  const ayniMacUyari = new Set(k.ayaklar.map(a => a.mid)).size < k.ayaklar.length;
  const senaryo = !bitti ? c.map((x, i) => {
    if (x.sonuc !== null) return "";
    const ev = kuponOlasiligi(k, ps.map((p, j) => j === i ? 1 : p)), ha = kuponOlasiligi(k, ps.map((p, j) => j === i ? 0 : p));
    return `<div class="dsatir"><span class="ara">${h(k.ayaklar[i].ev)} – ${h(k.ayaklar[i].dep)}: ${h(k.ayaklar[i].metin)}</span><span class="kucuk">tutarsa <b style="color:var(--yesil)">${yz(ev)}</b> · yatarsa <b style="color:var(--kirmizi)">${yz(ha)}</b></span></div>`;
  }).join("") : "";
  return `<div class="kupon">
    <div class="bas">
      <div class="guven"><span class="ad">${sistem ? `Sistem ${k.k}/${ps.length}` : kac(ps.length) + " Kombine"}</span>${genel !== null ? rozetSonuc(genel) + " " : `<span class="rozet ${es}">${et}</span> `}<span class="y">${yz(P)}</span></div>
      <div class="kucuk">Tahmini tutma olasılığı${bekleyen && !bitti ? ` (aralık ${yz(alt)}–${yz(ust)})` : ""} · toplam oran <b style="color:var(--yazi)">${sayi(k.toplam_oran)}</b> · ${tutan} tuttu, ${yatan} yattı, ${bekleyen} bekliyor</div>
      <div class="gcubuk"><i style="width:${Math.max(2, P * 100)}%"></i></div>
      ${sistem && kar != null ? `<div class="kucuk" style="margin-top:6px">En az ${k.k} maç tutma: <b>${yz(P)}</b> · kâra geçme: <b>${yz(kar)}</b></div>` : ""}
    </div>
    ${k.ayaklar.map((a, i) => {
      const x = c[i], s = x.s;
      const canli = s && s.durum === "in" ? `<span class="durumr canli"><i></i>${s.ad === "STATUS_HALFTIME" ? "İY" : h(s.dk)} ${s.ev}-${s.dep}</span>` : s && s.durum === "post" ? `<span class="durumr bitti">${s.ev}-${s.dep}</span>` : `<span class="kucuk">${saat(a.bas)}</span>`;
      return `<div class="ayak">
        <div class="ust2"><span class="t">${h(a.ev)} – ${h(a.dep)}</span>${canli}${x.sonuc !== null ? " " + rozetSonuc(x.sonuc) : ""}<span class="y">${yz(x.p)}</span></div>
        <div class="m">${h(a.metin)} <span class="kucuk">· oran ${sayi(a.oran)}${x.d && x.d.not ? " · " + h(x.d.not) : ""}${x.canli ? " · canlı olasılık" : a.pKaynak === "bot" ? " · bot yüzdesi" : a.pKaynak === "oran" ? " · orandan" : ""}${!a.ekod ? " · canlı veri yok" : ""}</span></div>
        ${cubuk(x.p, true)}</div>`;
    }).join("")}
    ${ayniMacUyari ? `<div class="alt">⚠️ Aynı maçtan birden fazla seçim var; bunlar birbirine bağlı olduğundan olasılık yaklaşık hesaplandı.</div>` : ""}
    ${senaryo ? `<details class="senaryo"><summary class="alt">▸ Senaryolar: hangi maç tutarsa kupon ne olur?</summary><div style="padding:6px 14px 10px">${senaryo}</div></details>` : ""}
    <div class="kupondug"><button class="btn kucukbtn ikincil" onclick="kuponlarimPaylas(${ki})">↗ Paylaş</button><button class="btn kucukbtn ikincil" onclick="kuponlarimDefter(${ki})">📒 Oynadıklarım'a ekle</button><button class="btn kucukbtn ikincil" onclick="if(confirm('Kupon silinsin mi?')){durum.kuponlarim.splice(${ki},1);kuponlarimKaydet();ciz()}">Sil</button></div>
    <div class="kucuk" style="padding:0 14px 10px">${k.kaynak === "ekran" ? "📷 Ekran görüntüsünden" : "✍️ Elle"} · ${new Date(k.eklendi).toLocaleString("tr-TR", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"})}</div>
  </div>`;
}
function kuponlarimPaylas(ki) {
  const k = durum.kuponlarim[ki]; const c = k.ayaklar.map(ayakCanli);
  paylasGonder(k.tip === "sistem" ? `Sistem ${k.k}/${k.ayaklar.length}` : kac(k.ayaklar.length) + " Kuponum", kuponOlasiligi(k, c.map(x => x.p)),
    k.ayaklar.map((a, i) => ({baslik: `${a.ev} – ${a.dep}`, metin: a.metin, p: c[i].p, oran: a.oran})), "toplam oran " + sayi(k.toplam_oran));
}
function kuponlarimDefter(ki) {
  const k = durum.kuponlarim[ki];
  const tutar = sayiOku(prompt("Kaç TL oynadın?", "") || "");
  if (!(tutar > 0)) return;
  durum.defter.push({id: Date.now().toString(36), tarih: k.eklendi, gun: k.ayaklar[0].gun || bugunTR(), ayaklar: k.ayaklar.map(a => ({...a, io: a.oran})), tutar, oran: k.toplam_oran, durum: null});
  depoYaz("defter", durum.defter); tost("📒 Oynadıklarım'a eklendi");
}

// ---------- Kupon makinesi (kriterli öneri)
SAYFA.makine = {
  baslik: () => "Kupon makinesi",
  async yenile() { await gunYukle(bugunTR()); ciz(); },
  ciz() {
    const a = durum.makine = durum.makine || {n: 3, min: 0.65, pazar: "hepsi", fav: false};
    const c = (k, v, ad) => `<button class="cip${a[k] === v ? " secili" : ""}" onclick="durum.makine['${k}']=${JSON.stringify(v).replace(/"/g, "'")};ciz()">${ad}</button>`;
    let html = `<div class="kart"><div class="kucuk">Maç sayısı</div><div class="cipler">${[2, 3, 4, 5, 6].map(n => c("n", n, n)).join("")}</div>
      <div class="kucuk" style="margin-top:8px">En düşük yüzde</div><div class="cipler">${[0.5, 0.6, 0.65, 0.7, 0.75, 0.8].map(p => c("min", p, "%" + p * 100)).join("")}</div>
      <div class="kucuk" style="margin-top:8px">Bahis türü</div><div class="cipler">${c("pazar", "hepsi", "Hepsi")}${c("pazar", "ms", "Maç sonucu")}${c("pazar", "cs", "Çifte şans")}${c("pazar", "au", "Alt/Üst")}${c("pazar", "kg", "Karşılıklı gol")}</div>
      ${(durum.favori.ligler || []).length ? `<div class="cipler" style="margin-top:6px">${c("fav", !a.fav, a.fav ? "⭐ Sadece favori ligler ✓" : "⭐ Sadece favori ligler")}</div>` : ""}</div>`;
    const v = durum.veri[bugunTR()];
    if (!v || !v.gunluk) return html + `<div class="bos">Bugünün tahminleri henüz hazır değil.</div>`;
    const PZ = {ms: /^MS /, cs: /^Çifte/, au: /^\d+,5 (Üst|Alt)$/, kg: /^KG /};
    const simdi = Date.now();
    const adaylar = [];
    tumMaclar(v).forEach(m => {
      if (m.baslama && Date.parse(m.baslama) < simdi) return;
      if (a.fav && (durum.favori.ligler || []).length && !durum.favori.ligler.includes(m.lig_kodu)) return;
      const secimler = [{metin: m.secim, gor: m.secim_metin || m.secim, p: m.ihtimal}, ...(m.secenekler || []).map(s => ({metin: s.metin, gor: s.metin, p: s.p})),
        ...Object.entries(m.pazarlar || {}).map(([k, p]) => ({metin: k, gor: k, p}))];
      secimler.filter(s => s.p >= a.min && s.p <= 0.9 && (a.pazar === "hepsi" || (PZ[a.pazar] && PZ[a.pazar].test(s.metin)))).forEach(s => adaylar.push({m, ...s}));
    });
    const tekMac = l => { const g = new Set(); return l.filter(x => !g.has(x.m.id) && g.add(x.m.id)); };
    const cesit = [
      ["En güvenli", tekMac(adaylar.slice().sort((x, y) => y.p - x.p))],
      ["Dengeli", tekMac(adaylar.filter(x => x.p <= 0.85).sort((x, y) => Math.abs(x.p - 0.75) - Math.abs(y.p - 0.75)))],
      ["Yüksek oranlı", tekMac(adaylar.filter(x => x.p <= 0.72).sort((x, y) => y.p - x.p))]
    ];
    html += cesit.map(([ad, l]) => {
      const sec = l.slice(0, a.n);
      if (sec.length < a.n) return `<h2>${ad}</h2><div class="kart kucuk">Bu ölçütlere uyan yeterli maç yok.</div>`;
      const idler = sec.map(x => kayit.push(sabahObj(x.m, x.metin, x.p, tahminiOran(x.p), "kupon", bugunTR())) - 1);
      const P = sec.reduce((q, x) => q * x.p, 1);
      return `<h2>${ad}</h2>` + kuponKutusu(kac(a.n) + " Kombine", P, sec.map(x => ({baslik: `${x.m.ev} – ${x.m.dep}`, metin: x.gor, p: x.p, oran: tahminiOran(x.p), ek: saat(x.m.baslama)})),
        "Makine önerisi · oynamadan önce iddaa oranlarını kontrol et", "", idler);
    }).join("");
    return html + `<div class="kucuk" style="padding:0 4px">Makine yalnızca henüz başlamamış maçlardan, her maçtan tek seçimle kurar. Yüzdeler bağımsız kabul edilerek çarpılır.</div>`;
  }
};

// ---------- Alarmlar (koşullu bildirimler)
SAYFA.alarmlar = {
  baslik: () => "Alarmlar",
  ciz() {
    const a = durum.alarm = durum.alarm || depoAl("alarm", {canli_min: 0, sadece_fav: false});
    const yaz = () => "depoYaz('alarm',durum.alarm);ciz()";
    return `<h2>Canlı tahmin bildirimi</h2><div class="kart"><div class="kucuk">Yalnızca bu yüzdenin üstündeki canlı tahminler için bildirim gelsin</div>
      <div class="cipler">${[0, 0.7, 0.8, 0.85, 0.9].map(p => `<button class="cip${a.canli_min === p ? " secili" : ""}" onclick="durum.alarm.canli_min=${p};${yaz()}">${p ? "%" + p * 100 + "+" : "Hepsi"}</button>`).join("")}</div>
      <label class="secsatir" style="border:none"><input type="checkbox" ${a.sadece_fav ? "checked" : ""} onchange="durum.alarm.sadece_fav=this.checked;${yaz()}"> Yalnızca favori liglerim</label></div>
      <h2>Takip ettiğim maçlar ve kuponlarım</h2><div class="kart gerekce">Maç başladı, GOL, maç bitti (seçimlerin sonucuyla) ve kuponun tuttu/yattı bildirimleri gelir. Aç/kapat: <a class="mavi" onclick="sayfaAc('bildirimler')">Bildirimler</a>.</div>
      <div class="kucuk" style="padding:0 4px">Arka planda yaklaşık 15 dakikada bir kontrol edilir.</div>`;
  }
};
