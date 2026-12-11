// Analizlia – kaynaklar: analiz yorumu, kaynak kartı, kaynak karnesi, ortak kuponlar
"use strict";
durum.kaynak = {};

async function kaynakYukle(g, zorla) {
  if (durum.kaynak[g] && !zorla && g !== bugunTR()) return durum.kaynak[g];
  const [hepsi, video, insta, ortalama, hepsikupon] = await Promise.all(
    ["hepsi_", "video_", "insta_", "ortalama_", "hepsikupon_"].map(o => al(o + g + ".json")));
  durum.kaynak[g] = {hepsi, video, insta, ortalama, hepsikupon};
  return durum.kaynak[g];
}
const ayniMac = (a, ev, dep) => benzer(a.ev, ev) >= 0.9 && benzer(a.dep, dep) >= 0.9;
function macKaynaklari(g, m) {
  const k = durum.kaynak[g] || {};
  const bul = l => (l || []).filter(x => x.mac_id === m.id || ayniMac(x, m.ev, m.dep));
  const hepsi = bul(k.hepsi && k.hepsi.kayitlar).slice(-1)[0] || null;
  const videolar = bul(k.video && k.video.videolar);
  const ortalama = bul(k.ortalama && k.ortalama.maclar.map(x => ({...x, mac_id: x.id})))[0] || null;
  const insta = ((k.insta && k.insta.gonderiler) || []).filter(p => p.sonuc && p.sonuc.tahmin_iceriyor &&
    (p.sonuc.tahminler || []).some(t => { const [a, b] = String(t.mac || "").split(/\s+[-–]\s+|\s+vs\.?\s+/i); return a && b && benzer(a, m.ev) >= 0.9 && benzer(b, m.dep) >= 0.9; }));
  return {hepsi, videolar, ortalama, insta};
}
// kaynağın maç sonucu görüşü → okunur metin
function gorus(kay, m, spor) {
  if (!kay) return null;
  if (kay.p && kay.p.length === 3) {
    const [a, b, c] = kay.p; const en = Math.max(a, b, c);
    const ad = en === a ? `${m.ev} kazanır` : en === c ? `${m.dep} kazanır` : "beraberlik";
    return {metin: `${ad} %${Math.round(en * 100)}` + (kay.ust != null ? ` · 2,5 Üst %${Math.round(kay.ust * 100)}` : "") + (kay.kg != null ? ` · KG Var %${Math.round(kay.kg * 100)}` : ""), p: kay.p, ust: kay.ust};
  }
  if (kay.ev != null) {
    const ad = kay.ev >= 0.5 ? `${m.ev} kazanır %${Math.round(kay.ev * 100)}` : `${m.dep} kazanır %${Math.round((1 - kay.ev) * 100)}`;
    return {metin: ad + (kay.ust != null ? ` · Üst %${Math.round(kay.ust * 100)}` : ""), ev: kay.ev, ust: kay.ust};
  }
  return null;
}
const KAYNAK_AD = {
  analizlia: ["📊", "Analizlia modeli", "Bahis şirketi oranlarından Poisson / Dixon-Coles"],
  siteler: ["🌐", "Tahmin siteleri ortalaması", "Birden fazla tahmin sitesinin ortalaması"],
  video: ["🎥", "Maç analiz videoları", "YouTube analiz videolarındaki tahminler"],
  yorum: ["💬", "Video yorumları", "YouTube yorumlarındaki tahmin eğilimi"],
  insta: ["📷", "Instagram tahmin sayfaları", "Takip edilen sayfaların paylaşımları"],
  sohbet: ["🗨️", "Canlı sohbet", "Maç sohbet odası sinyali"],
  polymarket: ["📈", "Polymarket", "Tahmin piyasası fiyatı"],
  clubelo: ["🏆", "ClubElo", "Takım güç puanından ihtimal"],
  dis: ["🌐", "Dış kaynaklar", "Dış tahmin kaynaklarının ortalaması"]
};
// botun seçimine kaç kaynak katılıyor?
function uyumSayisi(kaynaklar, m) {
  let evet = 0, n = 0;
  const yon = g => g.p ? g.p.indexOf(Math.max(...g.p)) : g.ev != null ? (g.ev >= 0.5 ? 0 : 2) : null;
  const ana = gorus(kaynaklar.analizlia, m); if (!ana) return null;
  const by = yon(ana);
  Object.entries(kaynaklar).forEach(([k, v]) => { if (k === "analizlia") return; const g = gorus(v, m); if (!g) return; n++; if (yon(g) === by) evet++; });
  return n ? {evet, n} : null;
}
function analizYorumu(m, kk) {
  const c = [];
  const sp = m.spor || "futbol";
  if (Array.isArray(m.p)) {
    const fav = m.p[0] >= m.p[2] ? m.ev : m.dep, pf = Math.max(m.p[0], m.p[2]);
    c.push(`Piyasa ${h(fav)} tarafını %${Math.round(pf * 100)} ile favori görüyor` + (m.p[1] > 0.28 ? `, beraberlik ihtimali de yüksek (%${Math.round(m.p[1] * 100)})` : "") + ".");
    if (m.lh != null) {
      const t = m.lh + m.la;
      c.push(`Gol beklentisi toplam ${sayi(t)}: ${t >= 2.9 ? "gollü bir maç bekleniyor" : t <= 2.2 ? "az gollü, kontrollü bir maç bekleniyor" : "ortalama bir gol temposu bekleniyor"}` +
        (Math.abs(m.lh - m.la) < 0.25 ? "; iki takımın gol üretimi birbirine yakın." : `; ${h(m.lh > m.la ? m.ev : m.dep)} daha fazla gol üretmeye aday.`));
    }
  } else if (m.p_ev != null) c.push(`${h(m.p_ev >= 0.5 ? m.ev : m.dep)} favori (%${Math.round(Math.max(m.p_ev, 1 - m.p_ev) * 100)}).`);
  if (kk.hepsi) {
    const u = uyumSayisi(kk.hepsi.kaynaklar, m);
    if (u) c.push(u.evet === u.n ? `Diğer ${u.n} kaynağın hepsi aynı yönde; bu tahmini güçlendiriyor.` : u.evet === 0 ? `Diğer kaynaklar bota katılmıyor (${u.n} kaynaktan hiçbiri); dikkatli olmak gerek.` : `Diğer ${u.n} kaynaktan ${u.evet} tanesi aynı yönde.`);
    if (kk.hepsi.ortak && kk.hepsi.ortak.metin) c.push(`Bütün kaynakların ortalamasında öne çıkan seçim: <b>${h(kk.hepsi.ortak.metin)}</b> (%${Math.round(kk.hepsi.ortak.p * 100)}).`);
  }
  if (kk.ortalama && kk.ortalama.fark != null && Math.abs(kk.ortalama.fark) >= 0.05) c.push(`Bot ile dış kaynaklar arasında belirgin fark var (${sayi(kk.ortalama.fark * 100, 0)} puan).`);
  const bilgi = kk.videolar.flatMap(v => v.bilgiler || []).slice(0, 2);
  if (bilgi.length) c.push(`Analiz videolarından notlar: ${bilgi.map(h).join(" ")}`);
  if (kk.insta.length) c.push(`${kk.insta.length} Instagram tahmin paylaşımında bu maç geçiyor.`);
  c.push(`Botun seçimi <b>${h(m.secim_metin || m.secim)}</b> (%${Math.round(m.ihtimal * 100)}); iddaa oranı ${sayi(m.en_dusuk_oran)} ve üstündeyse değerli.`);
  return c.join(" ");
}
function kaynakListesi(m, kk) {
  const sat = [];
  const ac = u => `onclick="event.stopPropagation();${A ? `A.ac('${u}')` : `window.open('${u}')`}"`;
  if (kk.hepsi) {
    Object.entries(kk.hepsi.kaynaklar).forEach(([k, v]) => {
      const g = gorus(v, m); if (!g) return;
      const [i, ad, ac_] = KAYNAK_AD[k] || ["•", k, ""];
      sat.push(`<div class="kaynak"><span class="ki">${i}</span><div class="ara"><b>${ad}</b>${v.n ? ` <span class="kucuk">(${v.n} video)</span>` : ""}<div class="kucuk">${ac_}</div><div>${h(g.metin)}</div></div></div>`);
    });
  } else {
    sat.push(`<div class="kaynak"><span class="ki">📊</span><div class="ara"><b>Analizlia modeli</b><div class="kucuk">${m.buro_sayisi || "Birçok"} bahis şirketinin oranı, şirket payı çıkarılarak</div><div>${h(m.secim_metin || m.secim)} %${Math.round(m.ihtimal * 100)}</div></div></div>`);
  }
  if (kk.ortalama) {
    ["polymarket", "clubelo", "dis"].forEach(k => {
      const v = kk.ortalama[k]; const g = gorus(v, m); if (!g) return;
      const [i, ad, ac_] = KAYNAK_AD[k];
      sat.push(`<div class="kaynak"><span class="ki">${i}</span><div class="ara"><b>${ad}</b><div class="kucuk">${ac_}</div><div>${h(g.metin)}</div></div></div>`);
    });
  }
  kk.videolar.forEach(v => {
    const url = "https://www.youtube.com/watch?v=" + v.video_id;
    sat.push(`<div class="kaynak tikla" ${ac(url)}><span class="ki yt">▶</span><div class="ara"><b>${h(v.kanal)}</b> <span class="kucuk">· YouTube</span>
      <div class="kucuk">${h(v.baslik)}</div>
      ${(v.tahminler || []).map(t => `<div>🎯 ${h(t.metin)}${t.p_bot != null ? ` <span class="kucuk">(bot bu seçime %${Math.round(t.p_bot * 100)} diyor)</span>` : ""}</div>`).join("")}
      <div class="mavi kucuk">Videoyu aç ›</div></div></div>`);
  });
  kk.insta.slice(0, 5).forEach(p => {
    sat.push(`<div class="kaynak tikla" ${ac(p.link)}><span class="ki ig">◎</span><div class="ara"><b>@${h(p.sayfa)}</b> <span class="kucuk">· Instagram · ${saat(p.zaman)}</span>
      ${(p.sonuc.tahminler || []).filter(t => { const [a] = String(t.mac).split(/\s+[-–]\s+/); return benzer(a, m.ev) >= 0.9; }).map(t => `<div>🎯 ${h(t.secim)}${t.oran ? ` · ${sayi(t.oran)}` : ""}</div>`).join("")}
      ${p.sonuc.yorum_ozeti ? `<div class="kucuk">${h(p.sonuc.yorum_ozeti)}</div>` : ""}<div class="mavi kucuk">Paylaşımı aç ›</div></div></div>`);
  });
  return sat.join("");
}
function kaynakOzetCipi(g, m) {
  const kk = macKaynaklari(g, m);
  const p = [];
  if (kk.hepsi) { const u = uyumSayisi(kk.hepsi.kaynaklar, m); if (u) p.push(`🤝 ${u.evet}/${u.n} kaynak aynı yönde`); }
  if (kk.videolar.length) p.push(`🎥 ${kk.videolar.length} video`);
  if (kk.insta.length) p.push(`📷 ${kk.insta.length}`);
  return p.length ? `<div class="kaynakcip">${p.join(" · ")}</div>` : "";
}

// ---------- Kaynak karnesi: hangi kaynak ne kadar tuttu?
SAYFA.kaynakkarne = {
  baslik: () => "Kaynak karnesi",
  async yenile(ust) {
    const gunler = Array.from({length: 14}, (_, i) => gunEkle(bugunTR(), -i - 1));
    const [ks] = await Promise.all([al("karne_sonuclar.json"), ...gunler.map(g => Promise.all([kaynakYukle(g), gunYukle(g)]))]);
    durum.karneSonuc = ks || {};
    ust.hazir = true;
    if (durum.sayfalar[durum.sayfalar.length - 1] === ust) ciz();
  },
  ciz(ust) {
    if (!ust.hazir) return `<div class="bos">Son 14 günün kaynak kayıtları yükleniyor…</div>`;
    const ist = {};
    Object.entries(durum.kaynak).forEach(([g, k]) => {
      ((k.hepsi && k.hepsi.kayitlar) || []).forEach(r => {
        const sk = macSonucuBul(g, r); if (!sk) return;
        const [e, d] = sk; const sonuc1x2 = e > d ? 0 : e === d ? 1 : 2;
        Object.entries(r.kaynaklar).forEach(([ad, v]) => {
          const s = (ist[ad] = ist[ad] || {n: 0, t: 0, brier: 0, un: 0, ut: 0});
          if (v.p && v.p.length === 3) {
            s.n++; if (v.p.indexOf(Math.max(...v.p)) === sonuc1x2) s.t++;
            s.brier += v.p.reduce((x, p, i) => x + (p - (i === sonuc1x2 ? 1 : 0)) ** 2, 0);
          } else if (v.ev != null && e !== d) {
            s.n++; if ((v.ev >= 0.5) === (e > d)) s.t++;
            s.brier += (v.ev - (e > d ? 1 : 0)) ** 2;
          }
          if (v.ust != null && (r.spor || "futbol") === "futbol") { s.un++; if ((v.ust >= 0.5) === (e + d > 2.5)) s.ut++; }
        });
      });
    });
    const l = Object.entries(ist).filter(([, s]) => s.n).sort((a, b) => b[1].t / b[1].n - a[1].t / a[1].n);
    if (!l.length) return `<div class="bos">Henüz sonuçlanmış kaynak kaydı yok. Bot /hepsi analizlerini kaydettikçe karne dolacak.</div>`;
    return `<div class="kart gerekce">Bot, her maç için kaynakların görüşünü kaydeder; maç bitince kimin haklı çıktığı buraya işlenir. Kayıtlar sonradan değiştirilmez.</div>
      <div class="kart" style="padding:4px 10px"><table><tr><th>Kaynak</th><th>Maç</th><th>Sonuç isabeti</th><th>Alt/Üst</th><th>Brier</th></tr>
      ${l.map(([ad, s]) => { const [i, n] = KAYNAK_AD[ad] || ["•", ad];
        return `<tr><td style="text-align:left">${i} ${n}</td><td>${s.n}</td><td><b>%${Math.round(s.t / s.n * 100)}</b>${s.n < 30 ? ' <span class="kucuk">az veri</span>' : ""}</td><td>${s.un ? "%" + Math.round(s.ut / s.un * 100) : "–"}</td><td>${sayi(s.brier / s.n, 3)}</td></tr>`; }).join("")}</table></div>
      <div class="kucuk" style="padding:0 4px">Sonuç isabeti: kaynağın en yüksek ihtimal verdiği sonuç gerçekleşti mi. Brier puanı: ihtimallerin ne kadar isabetli olduğu (düşük daha iyi). 30 maçtan az örnek güvenilir değildir.</div>`;
  }
};
function macSonucuBul(g, r) {
  const v = durum.veri[g];
  const m = v && tumMaclar(v).find(x => x.id === r.mac_id);
  if (m) { const s = macSkoru(m, v); if (s && s[0] != null) return [s[0], s[1]]; }
  const ks = durum.karneSonuc || {};
  const anahtar = Object.keys(ks).find(k => { const [a, b, t] = k.split("|"); return a === r.ev && b === r.dep && (r.baslama || "").startsWith(t.slice(0, 10)); })
    || Object.keys(ks).find(k => { const [a, b] = k.split("|"); return benzer(a, r.ev) >= 1 && benzer(b, r.dep) >= 1; });
  const x = anahtar && ks[anahtar];
  return x && x[0] === "bitti" ? [x[1], x[2]] : null;
}

// ---------- Tüm kaynakların ortak kuponları (bot /hepsi)
function ortakKuponlar(g) {
  const k = durum.kaynak[g]; const l = (k && k.hepsikupon && k.hepsikupon.kuponlar) || [];
  if (!l.length) return "";
  const v = durum.veri[g];
  let html = `<h2>Tüm kaynakların ortak kuponları</h2>`;
  l.forEach(kp => {
    const idler = [];
    const ayaklar = kp.ayaklar.map(a => {
      const m = (v && tumMaclar(v).find(x => x.id === (a.mac_id || a.id))) || {id: a.mac_id || a.id, ev: a.ev, dep: a.dep, baslama: a.baslama, lig_kodu: a.lig_kodu};
      const p = a.p || a.ihtimal, o = tahminiOran(p);
      idler.push(kayit.push(sabahObj(m, a.secim || a.metin, p, o, "kupon", g)) - 1);
      return {baslik: `${a.ev} – ${a.dep}`, metin: a.secim_metin || a.metin, p, oran: o, ek: saat(a.baslama), sonuc: v ? secimSonucu(m, a.secim || a.metin, v, false) : null};
    });
    html += kuponKutusu(kac(ayaklar.length) + " Ortak Kombine", kp.ihtimal, ayaklar, "Bot + tahmin siteleri + videolar + yorumlar, eşit ağırlıkla", kuponSonucu(ayaklar), idler);
  });
  return html;
}
