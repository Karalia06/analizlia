// Analizlia – alt sayfalar (Menü ve maç detayı)
"use strict";
const SAYFA = {};

// ---------- grafik yardımcıları (SVG)
function cizgiGrafik(noktalar, o = {}) {   // noktalar: [{x: etiket, y: sayı}]
  if (noktalar.length < 2) return `<div class="kucuk">Grafik için en az 2 gün gerekir.</div>`;
  const G = 340, Y = 150, sol = 40, alt = 22, ust = 10;
  const ys = noktalar.map(n => n.y), min = Math.min(0, ...ys), max = Math.max(0, ...ys) || 1;
  const sx = i => sol + i * (G - sol - 8) / (noktalar.length - 1);
  const sy = y => ust + (max - y) * (Y - ust - alt) / ((max - min) || 1);
  const yol = noktalar.map((n, i) => `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(n.y).toFixed(1)}`).join(" ");
  const son = ys[ys.length - 1], renk = son >= 0 ? "var(--yesil)" : "var(--kirmizi)";
  const etiket = (y) => o.birim === "TL" ? Math.round(y) : sayi(y, 1);
  const adim = Math.max(1, Math.ceil(noktalar.length / 6));
  return `<svg viewBox="0 0 ${G} ${Y}" class="grafik" role="img" aria-label="${h(o.ad || "")}">
    <line x1="${sol}" x2="${G - 8}" y1="${sy(0)}" y2="${sy(0)}" stroke="var(--cizgi)" stroke-dasharray="3 3"/>
    <text x="${sol - 4}" y="${sy(max) + 4}" text-anchor="end" class="gy">${etiket(max)}</text>
    ${Math.abs(sy(max) - sy(0)) > 12 ? `<text x="${sol - 4}" y="${sy(0) + 4}" text-anchor="end" class="gy">0</text>` : ""}
    ${min < 0 ? `<text x="${sol - 4}" y="${sy(min)}" text-anchor="end" class="gy">${etiket(min)}</text>` : ""}
    <path d="${yol}" fill="none" stroke="${renk}" stroke-width="2.5" stroke-linejoin="round"/>
    ${noktalar.map((n, i) => `<circle cx="${sx(i)}" cy="${sy(n.y)}" r="2.6" fill="${renk}"/>`).join("")}
    ${noktalar.map((n, i) => i % adim === 0 || i === noktalar.length - 1 ? `<text x="${sx(i)}" y="${Y - 6}" text-anchor="${i === noktalar.length - 1 ? "end" : i === 0 ? "start" : "middle"}" class="gy">${h(n.x)}</text>` : "").join("")}
    <text x="${sx(noktalar.length - 1)}" y="${sy(son) - 7}" text-anchor="end" class="gd" fill="${renk}">${o.birim === "TL" ? isaretliTl(son) : (son >= 0 ? "+" : "") + sayi(son, 1) + (o.birim || "")}</text>
  </svg>`;
}
function kalibrasyonGrafik(kovalar) {   // [{ad, beklenen, gercek, n}]
  const G = 340, Y = 180, sol = 34, alt = 34, ust = 24;
  const w = (G - sol - 6) / kovalar.length;
  const sy = p => ust + (1 - p) * (Y - ust - alt);
  return `<svg viewBox="0 0 ${G} ${Y}" class="grafik" role="img" aria-label="Kalibrasyon">
    ${[0, 0.5, 1].map(p => `<line x1="${sol}" x2="${G - 6}" y1="${sy(p)}" y2="${sy(p)}" stroke="var(--cizgi)" stroke-dasharray="3 3"/><text x="${sol - 4}" y="${sy(p) + 4}" text-anchor="end" class="gy">%${p * 100}</text>`).join("")}
    ${kovalar.map((k, i) => {
      const x = sol + i * w;
      if (!k.n) return `<text x="${x + w / 2}" y="${Y - 20}" text-anchor="middle" class="gy">${k.ad}</text>`;
      return `<rect x="${x + w * 0.18}" y="${sy(k.gercek)}" width="${w * 0.64}" height="${Y - alt - sy(k.gercek)}" rx="4" fill="${k.gercek >= k.beklenen - 0.03 ? "var(--yesil)" : "var(--sari)"}" opacity=".85"/>
        <line x1="${x + w * 0.08}" x2="${x + w * 0.92}" y1="${sy(k.beklenen)}" y2="${sy(k.beklenen)}" stroke="var(--yazi)" stroke-width="2.5"/>
        <text x="${x + w / 2}" y="${sy(k.gercek) - 4}" text-anchor="middle" class="gd">%${Math.round(k.gercek * 100)}</text>
        <text x="${x + w / 2}" y="${Y - 20}" text-anchor="middle" class="gy">${k.ad}</text>
        <text x="${x + w / 2}" y="${Y - 7}" text-anchor="middle" class="gy">${k.n} seçim</text>`;
    }).join("")}
  </svg>`;
}

// ---------- MAÇ DETAYI
const PAZAR_GRUP = [
  ["Maç sonucu", /^MS [1X2]$/], ["Çifte şans", /^Çifte Şans/], ["Alt / Üst", /^\d+,5 (Üst|Alt)$/],
  ["Karşılıklı gol", /^KG /], ["İlk yarı / maç sonucu", /^İY\/MS/]
];
function macBul(ust) { const v = durum.veri[ust.gun]; return v ? tumMaclar(v).find(x => x.id === ust.id) : null; }
function gerekce(m) {
  if ((m.spor || "futbol") === "futbol" && Array.isArray(m.p)) {
    const t = (m.lh || 0) + (m.la || 0);
    return `${m.buro_sayisi || "Birçok"} bahis şirketinin oranları toplandı ve şirket payı (${m.pay != null ? "%" + sayi(m.pay * 100, 1) : "–"}) çıkarıldı. ` +
      `Piyasaya göre ihtimaller: ${h(m.ev)} %${Math.round(m.p[0] * 100)}, beraberlik %${Math.round(m.p[1] * 100)}, ${h(m.dep)} %${Math.round(m.p[2] * 100)}. ` +
      (m.lh != null ? `Bu oranlara en iyi uyan gol beklentisi ${h(m.ev)} ${sayi(m.lh)}, ${h(m.dep)} ${sayi(m.la)} (toplam ${sayi(t)}); bütün pazarlar bu beklentiden Poisson modeliyle hesaplandı. ` : "") +
      `En güvenli seçim <b>${h(m.secim_metin || m.secim)}</b> (%${Math.round(m.ihtimal * 100)}). Bunun uzun vadede değerli olması için iddaa oranı en az <b>${sayi(m.en_dusuk_oran)}</b> olmalı.`;
  }
  if (m.p_ev != null) {
    return `Bahis şirketlerinin oranlarından ${h(m.ev)} için kazanma ihtimali %${Math.round(m.p_ev * 100)} çıktı` +
      (m.fark_ort != null ? `, ortalama handikap ${sayi(m.fark_ort, 1)} sayı` : "") + (m.toplam_ort != null ? `, beklenen toplam ${sayi(m.toplam_ort, 1)} sayı` : "") +
      `. En güvenli seçim <b>${h(m.secim_metin || m.secim)}</b> (%${Math.round(m.ihtimal * 100)}).`;
  }
  return `En güvenli seçim <b>${h(m.secim_metin || m.secim)}</b> (%${Math.round((m.ihtimal || 0) * 100)}).`;
}
function pazarSatiri(m, v, metin, p, tur, gun) {
  const oran = tahminiOran(p);
  const r = secimSonucu(m, metin, v, metin === m.secim);
  return `<div class="pazar"><div class="ara"><div class="sm">${h(metin)} ${rozetTur(tur)} ${r === true ? "✅" : r === false ? "❌" : ""}</div>${cubuk(p, true)}</div>
    <span class="oran">≈${sayi(oran)}</span><span class="py">${yz(p)}</span>${eylem(sabahObj(m, metin, p, oran, tur || "diger", gun))}</div>`;
}
SAYFA.mac = {
  baslik: () => "Maç detayı",
  async yenile(ust) {
    await Promise.all([gunYukle(ust.gun), kaynakYukle(ust.gun)]);
    const m = macBul(ust); if (!m) { ciz(); return; }
    if (durum.sayfalar[durum.sayfalar.length - 1] === ust) ciz();
    const it = {mid: m.id, ev: m.ev, dep: m.dep, bas: m.baslama, ekod: espnKodu(m.lig_kodu)};
    const o = await macOlayi(it);
    if (o && !ust.ozet) ust.ozet = await dis(`${ESPN}${it.ekod}/summary?event=${o.id}`);
    if (ust.ozet && !ust.hava) ust.hava = await havaDurumu(ust.ozet, m.baslama);
    if (durum.sayfalar[durum.sayfalar.length - 1] === ust) ciz();
  },
  ciz(ust) {
    const v = durum.veri[ust.gun]; const m = macBul(ust);
    if (!m) return `<div class="bos">Yükleniyor…</div>`;
    const it = {mid: m.id, ev: m.ev, dep: m.dep, bas: m.baslama, ekod: espnKodu(m.lig_kodu), ligAd: m.lig};
    const o = durum.olay[m.id]; const s = o ? olaySayilari(o) : null;
    let html = skorKarti(it, s, `<div class="satir" style="margin-top:8px">${rozetGuven(m.guven)}<span class="ara"></span>
      <button class="btn kucukbtn ikincil" onclick="favoriTakimEkle(${h(JSON.stringify(m.ev))})">⭐ ${h(m.ev)}</button>
      <button class="btn kucukbtn ikincil" onclick="favoriTakimEkle(${h(JSON.stringify(m.dep))})">⭐ ${h(m.dep)}</button></div>`);
    const kk = macKaynaklari(ust.gun, m);
    html += `<h2>Analiz yorumu</h2><div class="kart gerekce">${analizYorumu(m, kk)}
      <div class="satir" style="margin-top:8px"><span class="kucuk ara">Otomatik üretildi · ${m.buro_sayisi ? m.buro_sayisi + " bahis şirketi" : "oranlar"}${kk.hepsi ? " + " + Object.keys(kk.hepsi.kaynaklar).length + " kaynak" : ""}${kk.videolar.length ? " + " + kk.videolar.length + " video" : ""}</span>
      <button class="btn kucukbtn ikincil" onclick="icerikBildir(${h(JSON.stringify(m.ev + " – " + m.dep))})">⚑ Bildir</button></div></div>`;
    html += `<h2>Kaynaklar – kim ne diyor?</h2><div class="kart">${kaynakListesi(m, kk)}</div>`;
    const notlar = [...kk.videolar.flatMap(v => (v.bilgiler || []).map(b => [b, v.kanal])), ...kk.insta.filter(p => p.sonuc.yorum_ozeti).map(p => [p.sonuc.yorum_ozeti, "@" + p.sayfa])];
    if (notlar.length) html += `<h2>Maç önü notları</h2><div class="kart">${notlar.slice(0, 8).map(([b, k]) => `<div class="dsatir"><span class="ara">• ${h(b)}</span><span class="kucuk">${h(k)}</span></div>`).join("")}</div>`;
    html += `<h2>Modelin hesabı</h2><div class="kart gerekce">${gerekce(m)}</div>`;
    // ana seçim + seçenekler
    const anaMetin = m.secim_metin || m.secim;
    html += `<h2>Önerilen seçimler</h2><div class="kart">` + pazarSatiri(m, v, m.secim, m.ihtimal, "banko", ust.gun) +
      (m.secenekler || []).filter(x => x.metin !== anaMetin).map(x => pazarSatiri(m, v, x.metin, x.p, x.sistem ? "sistem" : x.surpriz ? "surpriz" : x.yuksek ? "yuksek" : null, ust.gun)).join("") + `</div>`;
    // tüm pazarlar
    const pz = m.pazarlar || {};
    const kullanilan = new Set();
    PAZAR_GRUP.forEach(([ad, re]) => {
      const l = Object.entries(pz).filter(([k]) => re.test(k));
      if (!l.length) return;
      l.forEach(([k]) => kullanilan.add(k));
      html += `<h2>${ad}</h2><div class="kart">${l.sort((a, b) => b[1] - a[1]).map(([k, p]) => pazarSatiri(m, v, k, p, null, ust.gun)).join("")}</div>`;
    });
    const kalan = Object.entries(pz).filter(([k]) => !kullanilan.has(k));
    if (kalan.length) html += `<h2>Diğer pazarlar</h2><div class="kart">${kalan.map(([k, p]) => pazarSatiri(m, v, k, p, null, ust.gun)).join("")}</div>`;
    // ESPN özeti: form, puan durumu, karşılıklı maçlar
    const oz = ust.ozet;
    if (oz) {
      const formlar = (oz.lastFiveGames || []).map(t => {
        const harf = {W: ["G", "fg"], D: ["B", "fb"], L: ["M", "fm"]};
        return `<div class="formsatir"><span class="ara">${h(t.team && t.team.displayName)}</span>${(t.events || []).slice(0, 5).reverse().map(e => {
          const [hf, c] = harf[e.gameResult] || ["?", ""];
          return `<span class="form ${c}" title="${h(e.atVs)} ${h(e.opponent && e.opponent.displayName)} ${h(e.score)}">${hf}</span>`;
        }).join("")}</div>`;
      }).join("");
      if (formlar) html += `<h2>Form (son 5 maç)</h2><div class="kart">${formlar}<div class="kucuk" style="margin-top:6px">G galibiyet · B beraberlik · M mağlubiyet (soldan sağa eskiden yeniye)</div></div>`;
      const grup = oz.standings && oz.standings.groups && oz.standings.groups[0];
      const girisler = (grup && grup.standings && grup.standings.entries) || [];
      if (girisler.length) {
        const st = e => Object.fromEntries((e.stats || []).map(x => [x.name, x.displayValue]));
        const satir = girisler.map(e => ({e, s: st(e)})).sort((a, b) => (+a.s.rank || 99) - (+b.s.rank || 99));
        const bu = satir.filter(x => benzer(x.e.team, m.ev) >= 1 || benzer(x.e.team, m.dep) >= 1);
        const goster = satir.filter((x, i) => i < 3 || bu.includes(x));
        html += `<h2>Puan durumu</h2><div class="kart" style="padding:4px 10px"><table><tr><th>#</th><th>Takım</th><th>O</th><th>G-B-M</th><th>Av</th><th>P</th></tr>
          ${goster.map(x => `<tr${bu.includes(x) ? ' class="vurgu"' : ""}><td>${h(x.s.rank)}</td><td style="text-align:left">${h(x.e.team)}</td><td>${h(x.s.gamesPlayed)}</td><td>${h(x.s.wins)}-${h(x.s.ties)}-${h(x.s.losses)}</td><td>${h(x.s.pointDifferential)}</td><td><b>${h(x.s.points)}</b></td></tr>`).join("")}</table></div>`;
      }
      const ss = (oz.seasonseries || []).find(x => x.type === "head-to-head") || (oz.seasonseries || [])[0];
      if (ss && ss.events && ss.events.length) {
        html += `<h2>Son karşılaşmalar</h2><div class="kart">${ss.events.slice(0, 5).map(e => {
          const c = e.competitors || []; const ev = c.find(x => x.homeAway === "home") || c[0] || {}, dep = c.find(x => x.homeAway === "away") || c[1] || {};
          return `<div class="secenek"><span class="kucuk" style="width:70px">${e.date ? new Date(e.date).toLocaleDateString("tr-TR", {day: "numeric", month: "short", year: "2-digit"}) : ""}</span>
            <span class="ara">${h(ev.team && ev.team.displayName)} <b>${h(ev.score)}-${h(dep.score)}</b> ${h(dep.team && dep.team.displayName)}</span></div>`;
        }).join("")}</div>`;
      }
      // maç bilgisi: stat, hakem, hava
      const gi = oz.gameInfo || {};
      const hakem = (gi.officials || []).map(x => x.displayName || x.fullName).filter(Boolean);
      const bilgi = [];
      if (gi.venue) bilgi.push(["🏟️ Stat", `${h(gi.venue.fullName || "")}${gi.venue.address && gi.venue.address.city ? ", " + h(gi.venue.address.city) : ""}`]);
      if (hakem.length) bilgi.push(["🧑‍⚖️ Hakem", h(hakem[0])]);
      if (gi.attendance) bilgi.push(["👥 Seyirci", gi.attendance.toLocaleString("tr-TR")]);
      if (ust.hava) bilgi.push(["🌦️ Hava (başlama saati)", ust.hava]);
      if (bilgi.length) html += `<h2>Maç bilgisi</h2><div class="kart">${bilgi.map(([a, b]) => `<div class="dsatir"><span class="ara">${a}</span><span>${b}</span></div>`).join("")}</div>`;
      // kadrolar
      const kadro = (oz.rosters || []).filter(r => (r.roster || []).some(x => x.starter));
      if (kadro.length) {
        html += `<h2>İlk 11</h2><div class="kart kadro">${kadro.map(r => `<div><b>${h(r.team && r.team.displayName)}</b>${r.formation ? ` <span class="kucuk">${h(r.formation)}</span>` : ""}
          ${(r.roster || []).filter(x => x.starter).map(x => `<div class="kucuk">${h(x.jersey || "")} ${h(x.athlete && x.athlete.displayName)} <span>${h(x.position && x.position.abbreviation || "")}</span>${x.subbedOut ? " ↓" : ""}</div>`).join("")}</div>`).join("")}</div>`;
      }
      const sakat = (oz.injuries || []).flatMap(t => (t.injuries || []).map(i => [t.team && t.team.displayName, i.athlete && i.athlete.displayName, i.status]));
      if (sakat.length) html += `<h2>Sakat / cezalı</h2><div class="kart">${sakat.slice(0, 12).map(([t, a, d]) => `<div class="dsatir"><span class="ara">${h(a)}</span><span class="kucuk">${h(t)} · ${h(d)}</span></div>`).join("")}</div>`;
      const anlar = (oz.keyEvents || []).filter(e => /goal|card|penalty|substitution/i.test((e.type && e.type.type) || "") && e.shortText).slice(-12);
      if (anlar.length) html += `<h2>Önemli anlar</h2><div class="kart">${anlar.map(e => `<div class="dsatir"><span class="kucuk" style="width:42px">${h(e.clock && e.clock.displayValue)}</span><span class="ara">${/goal/i.test(e.type.type) ? "⚽" : /red/i.test(e.type.type) ? "🟥" : /card/i.test(e.type.type) ? "🟨" : "🔁"} ${h(e.shortText)}</span></div>`).join("")}</div>`;
    } else if (it.ekod) html += `<div class="kucuk" style="padding:8px 4px">Form, kadro ve puan durumu yükleniyor…</div>`;
    html += `<div class="kart kucuk" style="margin-top:12px">${m.buro_sayisi ? m.buro_sayisi + " bahis şirketinin oranı" : "Oranlar"} kullanıldı · Yüzdeler ihtimaldir, kesinlik değildir. ≈ oranlar tahminidir; iddaa'daki oranla karşılaştır.</div>`;
    return html;
  }
};
function favoriTakimEkle(ad) {
  const l = durum.favori.takimlar || [];
  if (l.includes(ad)) { durum.favori.takimlar = l.filter(x => x !== ad); tost(ad + " favorilerden çıkarıldı"); }
  else { l.push(ad); durum.favori.takimlar = l; tost("⭐ " + ad + " favorilere eklendi"); }
  depoYaz("favori", durum.favori);
}

// ---------- KUPONUM
SAYFA.kuponum = {
  baslik: () => "Kuponum",
  async yenile() { await Promise.all([...new Set(durum.kuponum.map(x => x.gun))].map(g => gunYukle(g))); ciz(); },
  ciz() {
    const l = durum.kuponum;
    if (!l.length) return `<div class="bos">🧾 Kuponun boş.<br><br><span class="kucuk">Tahminler, Canlı ya da maç detayındaki <b>＋</b> düğmesiyle maç ekle. Toplam güveni, oranı ve değeri burada anında görürsün.</span></div>`;
    const P = l.reduce((x, a) => x * a.p, 1);
    const oranlar = l.map(a => a.io || a.oran);
    const O = oranlar.reduce((x, o) => x * (o || 1), 1);
    const hepsiGirildi = l.every(a => a.io > 1);
    const tutar = sayiOku(durum.ayar.kuponTutar) || 0;
    const sonuclar = l.map(ayakSonuc);
    const genel = kombineSonuc(sonuclar);
    let html = `<div class="kupon">
      <div class="bas">
        <div class="guven"><span class="ad">${kac(l.length)} Kuponum</span>${genel !== null ? rozetSonuc(genel) + " " : ""}<span class="y">${yz(P)}</span></div>
        <div class="kucuk">Kupon güveni · toplam oran ${hepsiGirildi ? "" : "≈ "}<b style="color:var(--yazi)">${sayi(O)}</b></div>
        <div class="gcubuk"><i style="width:${Math.max(2, P * 100)}%"></i></div>
      </div>
      ${l.map((a, i) => `<div class="ayak">
        <div class="ust2"><span class="t">${h(a.ev)} – ${h(a.dep)}</span>${sonuclar[i] !== null ? rozetSonuc(sonuclar[i]) : ""}<span class="y">${yz(a.p)}</span>
          <button class="sil" onclick="kuponumSil(${i})" aria-label="Çıkar">✕</button></div>
        <div class="m">${h(a.metin)} ${rozetTur(a.tur === "diger" || a.tur === "kupon" ? null : a.tur)} <span class="kucuk">· ${saat(a.bas)} · ≈ ${sayi(a.oran)}</span></div>
        ${cubuk(a.p, true)}
        <div class="girdi ince"><span class="kucuk">iddaa oranı</span><input inputmode="decimal" placeholder="${sayi(a.oran)}" value="${a.io ? sayi(a.io) : ""}" onchange="kuponumOran(${i},this.value)"></div>
      </div>`).join("")}
      <div class="alt"><span class="ara">${hepsiGirildi ? "" : "Değer hesabı için her maçın iddaa oranını gir."}</span></div>
    </div>`;
    if (hepsiGirildi) {
      const d = degerHesabi(l.map(a => [a.io, a.p]), false, tutar);
      html += `<div class="karar k-${d.karar}"><div class="baslik">${d.karar === "iyi" ? "✅ DEĞERLİ" : d.karar === "sinir" ? "🟡 SINIRDA" : "❌ DEĞERSİZ"}</div>
        Adil oran <b>${sayi(1 / d.P)}</b> · iddaa oranı <b>${sayi(d.O)}</b> · beklenen değer <b>${isaretliYz(d.e)}</b><br>
        100 TL başına uzun vadede <b>${(d.e >= 0 ? "+" : "") + Math.round(d.e * 100)} TL</b>
        ${l.some(a => a.p * a.io - 1 < 0) ? `<div style="margin-top:6px">⚠️ Negatif değerli maç var: ${l.map((a, i) => a.p * a.io - 1 < 0 ? i + 1 : 0).filter(Boolean).join(", ")}. maç kuponun değerini düşürüyor.</div>` : ""}</div>`;
    }
    if (l.length >= 4) html += `<div class="uyari">📉 ${l.length} maçlı kuponda iddaa marjı uzun vadede paranın yalnızca ≈ %${Math.round(Math.pow(0.88, l.length) * 100)}'ini geri döndürür.</div>`;
    html += `<div class="kart"><div class="girdi"><span class="no">₺</span><input inputmode="decimal" placeholder="Tutar" value="${h(durum.ayar.kuponTutar || "")}" onchange="durum.ayar.kuponTutar=this.value;depoYaz('ayar',durum.ayar);ciz()">
        <span class="kucuk" style="white-space:nowrap">Olası: <b style="color:var(--yazi)">${tutar ? tl(tutar * O) : "–"}</b></span></div>
      <div class="dugmeler"><button class="btn" onclick="defterEkle()">📒 Oynadım, kaydet</button>
        <button class="btn ikincil" onclick="kuponumTakip()">☆ Takip et</button>
        <button class="btn ikincil" onclick="kuponumPaylas()">↗ Paylaş</button>
        <button class="btn ikincil" onclick="if(confirm('Kupon temizlensin mi?')){durum.kuponum=[];kuponumKaydet();ciz()}">🗑 Temizle</button></div></div>`;
    return html;
  }
};
function kuponumSil(i) { durum.kuponum.splice(i, 1); kuponumKaydet(); ciz(); }
function kuponumOran(i, v) { const o = sayiOku(v); durum.kuponum[i].io = o > 1 ? o : null; kuponumKaydet(); ciz(); }
function kuponumTakip() {
  let l = takipListe(); let n = 0;
  durum.kuponum.forEach(x => { if (!l.some(y => y.a === x.a)) { l.push({...x, eklendi: new Date().toISOString()}); n++; } });
  takipKaydet(l); tost(n ? `⭐ ${n} maç takibe alındı` : "Hepsi zaten takipte");
}

// ---------- OYNADIKLARIM (defter)
function kayitSonucu(k) {
  if (k.durum) return k.durum;
  return kombineSonuc(k.ayaklar.map(ayakSonuc));
}
function kayitDonus(k, r) {
  if (r === true) return VERGI_ESIK < k.tutar * k.oran ? k.tutar * k.oran - (k.tutar * k.oran - VERGI_ESIK) * VERGI : k.tutar * k.oran;
  if (r === "iade") return k.tutar;
  if (r === false) return 0;
  return null;
}
function defterOzeti() {
  let yatirilan = 0, donen = 0, acik = 0, tut = 0, yat = 0, bugun = 0, hafta = 0;
  const b = bugunTR(), h7 = gunEkle(b, -6);
  durum.defter.forEach(k => {
    const g = k.gun || (k.tarih || "").slice(0, 10);
    if (g === b) bugun += k.tutar;
    if (g >= h7) hafta += k.tutar;
    const r = kayitSonucu(k); const d = kayitDonus(k, r);
    if (d === null) { acik += k.tutar; return; }
    yatirilan += k.tutar; donen += d;
    if (r === true) tut++; else if (r === false) yat++;
  });
  return {yatirilan, donen, net: donen - yatirilan, roi: yatirilan ? (donen - yatirilan) / yatirilan : null, acik, tut, yat, bugun, hafta};
}
SAYFA.defter = {
  baslik: () => "Oynadıklarım",
  async yenile() { await Promise.all([...new Set(durum.defter.flatMap(k => k.ayaklar.map(a => a.gun)))].map(g => gunYukle(g))); ciz(); },
  ciz() {
    const oz = defterOzeti();
    const kasa = sayiOku(durum.ayar.kasa) || 0;
    let html = `<div class="ozet">
      <div><b style="color:${oz.net >= 0 ? "var(--yesil)" : "var(--kirmizi)"}">${isaretliTl(oz.net)}</b><span>net</span></div>
      <div><b>${oz.roi == null ? "–" : isaretliYz(oz.roi)}</b><span>ROI</span></div>
      <div><b>${oz.tut}/${oz.tut + oz.yat}</b><span>tutan kupon</span></div></div>
      <div class="kart"><div class="satir"><span class="ara">Yatırılan <b>${tl(oz.yatirilan)}</b> · dönen <b>${tl(oz.donen)}</b>${oz.acik ? ` · açıkta <b>${tl(oz.acik)}</b>` : ""}</span></div>
      <div class="girdi" style="margin-top:8px"><span class="kucuk">Başlangıç kasası</span><input inputmode="decimal" placeholder="örn. 1000" value="${h(durum.ayar.kasa || "")}" onchange="durum.ayar.kasa=this.value;depoYaz('ayar',durum.ayar);ciz()">
      ${kasa ? `<span class="kucuk" style="white-space:nowrap">Şu an: <b style="color:var(--yazi)">${tl(kasa + oz.net)}</b></span>` : ""}</div></div>`;
    html += limitDurumu(oz);
    // kümülatif net grafiği (gün gün)
    const gunluk = {};
    durum.defter.forEach(k => { const r = kayitSonucu(k), d = kayitDonus(k, r); if (d === null) return; const g = k.gun; gunluk[g] = (gunluk[g] || 0) + d - k.tutar; });
    let birikim = 0;
    const noktalar = Object.keys(gunluk).sort().map(g => ({x: kisaGun(g), y: (birikim += gunluk[g])}));
    if (noktalar.length >= 2) html += `<h2>Kâr / zarar seyri</h2><div class="kart">${cizgiGrafik(noktalar, {birim: "TL", ad: "Kümülatif net"})}</div>`;
    if (!durum.defter.length) return html + `<div class="bos">📒 Henüz kayıt yok.<br><br><span class="kucuk">Kuponum'da <b>Oynadım, kaydet</b>'e bastığında kuponların burada tutulur; sonuçlar otomatik işlenir.</span></div>`;
    html += `<h2>Kuponlar (${durum.defter.length})</h2>`;
    html += durum.defter.slice().reverse().map(k => {
      const r = kayitSonucu(k), d = kayitDonus(k, r);
      return `<div class="kart">
        <div class="satir"><span class="kucuk ara">${new Date(k.tarih).toLocaleString("tr-TR", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"})} · ${kac(k.ayaklar.length)}</span>${rozetSonuc(r)}</div>
        ${k.ayaklar.map(a => { const s = ayakSonuc(a); return `<div class="dsatir"><span class="ara">${h(a.ev)} – ${h(a.dep)}: <b>${h(a.metin)}</b></span><span class="kucuk">${sayi(a.io || a.oran)}</span> ${s === true ? "✅" : s === false ? "❌" : "⏳"}</div>`; }).join("")}
        <div class="satir" style="margin-top:8px"><span class="ara">Tutar <b>${tl(k.tutar)}</b> · oran <b>${sayi(k.oran)}</b>${d !== null ? ` · net <b style="color:${d - k.tutar >= 0 ? "var(--yesil)" : "var(--kirmizi)"}">${isaretliTl(d - k.tutar)}</b>` : ` · olası <b>${tl(k.tutar * k.oran)}</b>`}</span></div>
        <div class="dugmeler kucukler"><button class="btn kucukbtn ikincil" onclick="defterDurum('${k.id}','tuttu')">✓ Tuttu</button><button class="btn kucukbtn ikincil" onclick="defterDurum('${k.id}','yatti')">✗ Yattı</button><button class="btn kucukbtn ikincil" onclick="defterDurum('${k.id}','iade')">İade</button><button class="btn kucukbtn ikincil" onclick="defterDurum('${k.id}',null)">Otomatik</button><button class="btn kucukbtn ikincil" onclick="defterSil('${k.id}')">Sil</button></div>
      </div>`;
    }).join("");
    return html;
  }
};
function defterDurum(id, d) {
  const k = durum.defter.find(x => x.id === id); if (!k) return;
  k.durum = d === "tuttu" ? true : d === "yatti" ? false : d === "iade" ? "iade" : null;
  depoYaz("defter", durum.defter); ciz();
}
function defterSil(id) {
  if (!confirm("Bu kayıt silinsin mi?")) return;
  durum.defter = durum.defter.filter(x => x.id !== id); depoYaz("defter", durum.defter); ciz();
}
function limitDurumu(oz) {
  const L = durum.limit; if (!L.gunluk && !L.haftalik) return "";
  const bar = (ad, x, s) => s ? `<div class="satir kucuk" style="margin-top:6px"><span class="ara">${ad}: ${tl(x)} / ${tl(s)}</span></div><div class="cubuk ${x > s ? "kirmizi" : ""}"><i style="width:${Math.min(100, x / s * 100)}%"></i></div>` : "";
  return `<div class="kart"><b>🛡️ Limitlerin</b>${bar("Bugün", oz.bugun, L.gunluk)}${bar("Son 7 gün", oz.hafta, L.haftalik)}</div>`;
}

// ---------- PERFORMANS
SAYFA.performans = {
  baslik: () => "Performans",
  async yenile(ust) {
    const gunler = Array.from({length: 14}, (_, i) => gunEkle(bugunTR(), -i));
    ust.yuklenen = 0;
    const [ist] = await Promise.all([al("istatistik.json"), ...gunler.map(async g => { await gunYukle(g); ust.yuklenen++; })]);
    if (ist) durum.ist = ist;
    ust.hazir = true;
    if (durum.sayfalar[durum.sayfalar.length - 1] === ust) ciz();
  },
  ciz(ust) {
    if (!ust.hazir) return `<div class="bos">📊 Son 14 günün kayıtları yükleniyor…</div>`;
    const gunler = Object.keys(durum.veri).filter(g => g >= gunEkle(bugunTR(), -13)).sort();
    const banko = [], gruplar = {banko: [], sistem: [], surpriz: [], kupon: [], diger: []}, kalib = [], ligler = {}, gunNet = [];
    let birikim = 0;
    gunler.forEach(g => {
      const v = durum.veri[g]; if (!v) return;
      const gs = v.gunluk ? sabahGruplari(v) : {}, cs = v.canli ? canliGruplari(v) : {};
      Object.keys(gruplar).forEach(k => gruplar[k].push(...(gs[k] || []), ...(cs[k] || [])));
      let gunluk = 0, var_ = false;
      if (v.gunluk) {
        const harita = Object.fromEntries((v.gunluk.tum || []).map(m => [m.id, m]));
        (v.gunluk.secilen || []).map(id => harita[id]).filter(Boolean).forEach(m => {
          const r = secimSonucu(m, m.secim, v, true); if (r === null) return;
          const o = m.piyasa_oran || (m.en_iyi_oran && m.en_iyi_oran[m.secim]) || tahminiOran(m.ihtimal);
          banko.push({p: m.ihtimal, r, o, guven: m.guven});
          gunluk += r ? o - 1 : -1; var_ = true;
          const L = (ligler[m.lig] = ligler[m.lig] || {n: 0, t: 0, net: 0}); L.n++; if (r) L.t++; L.net += r ? o - 1 : -1;
          kalib.push([m.ihtimal, r]);
          (m.secenekler || []).forEach(s => { if (s.metin === (m.secim_metin || m.secim)) return; const rs = secimSonucu(m, s.metin, v); if (rs !== null) kalib.push([s.p, rs]); });
        });
      }
      ((v.canli && v.canli.tahminler) || []).forEach(t => { if (sonucMu(t.sonuc) !== null) kalib.push([t.ihtimal, t.sonuc]); });
      if (var_) gunNet.push({x: kisaGun(g), y: (birikim += gunluk)});
    });
    const tut = banko.filter(b => b.r).length, roi = banko.length ? banko.reduce((x, b) => x + (b.r ? b.o - 1 : -1), 0) / banko.length : null;
    const ortP = banko.length ? banko.reduce((x, b) => x + b.p, 0) / banko.length : null;
    let html = `<div class="ozet">
      <div><b>${banko.length ? "%" + Math.round(tut / banko.length * 100) : "–"}</b><span>banko isabet</span></div>
      <div><b>${ortP ? "%" + Math.round(ortP * 100) : "–"}</b><span>botun beklediği</span></div>
      <div><b style="color:${roi >= 0 ? "var(--yesil)" : "var(--kirmizi)"}">${roi == null ? "–" : isaretliYz(roi)}</b><span>ROI (piyasa)</span></div></div>
      <div class="kucuk" style="padding:0 4px 6px">Son ${gunler.length} gün · ${banko.length} sonuçlanmış banko · her seçime sabit 1 birim, piyasa oranıyla. iddaa oranları genelde daha düşüktür; gerçek getiri daha az olur.</div>`;
    html += karneTablosu(gruplar, "Kategori karnesi (son 14 gün)");
    if (gunNet.length >= 2) html += `<h2>Banko seçimler – birikimli sonuç (birim)</h2><div class="kart">${cizgiGrafik(gunNet, {birim: " birim", ad: "Birikimli kâr"})}</div>`;
    const KOVA = [[0.5, 0.6], [0.6, 0.7], [0.7, 0.8], [0.8, 0.9], [0.9, 1.01]];
    const kovalar = KOVA.map(([a, b]) => {
      const l = kalib.filter(([p]) => p >= a && p < b);
      return {ad: `%${a * 100}-${Math.min(100, b * 100)}`, n: l.length, beklenen: l.length ? l.reduce((x, [p]) => x + p, 0) / l.length : 0, gercek: l.length ? l.filter(([, r]) => r).length / l.length : 0};
    });
    html += `<h2>Kalibrasyon: bot %X dedi, ne kadar tuttu?</h2><div class="kart">${kalibrasyonGrafik(kovalar)}
      <div class="kucuk">Çubuk: gerçekleşen isabet · beyaz çizgi: botun verdiği ortalama yüzde. Çubuk çizgiye ne kadar yakınsa yüzdeler o kadar dürüst.</div></div>`;
    const ll = Object.entries(ligler).sort((a, b) => b[1].n - a[1].n);
    if (ll.length) html += `<h2>Liglere göre (banko)</h2><div class="kart" style="padding:4px 10px"><table><tr><th>Lig</th><th>Seçim</th><th>İsabet</th><th>ROI</th></tr>
      ${ll.map(([ad, x]) => `<tr><td>${h(ad)}</td><td>${x.n}</td><td>%${Math.round(x.t / x.n * 100)}</td><td style="color:${x.net >= 0 ? "var(--yesil)" : "var(--kirmizi)"}">${isaretliYz(x.net / x.n)}</td></tr>`).join("")}</table></div>`;
    const ist = durum.ist && durum.ist.gunler;
    if (ist) {
      const g = Object.keys(ist).sort().reverse();
      html += `<h2>GÜÇLÜ / ORTA – gün gün</h2><div class="kart" style="padding:4px 10px"><table><tr><th>Gün</th><th>GÜÇLÜ</th><th>ORTA</th><th>Toplam</th></tr>
        ${g.map(x => { const a = ist[x]["GÜÇLÜ"] || [0, 0], b = ist[x]["ORTA"] || [0, 0]; const tp = a[1] + b[1];
          return `<tr><td>${kisaGun(x)}</td><td>${a[0]}/${a[1]}</td><td>${b[0]}/${b[1]}</td><td><b>${tp ? "%" + Math.round((a[0] + b[0]) / tp * 100) : "–"}</b></td></tr>`; }).join("")}</table></div>`;
    }
    html += `<div class="kucuk" style="padding:0 4px">Kaybeden tahminler silinmez. 100'den az seçim gürültüdür; isabet tek başına kâr demek değildir.</div>`;
    return html;
  }
};

// ---------- DEĞER HESAPLA
function degereGonder(p) { durum.ayaklar = [{o: "", p: String(Math.round(p * 100))}]; sayfaAc("deger"); }
SAYFA.deger = {
  baslik: () => "Değer hesapla",
  ciz() {
    return `<div class="kart">
    <div class="kucuk" style="margin-bottom:10px">iddaa oranını ve botun yüzdesini gir. Birden fazla satır = kombine.</div>
    ${durum.ayaklar.map((a, i) => `<div class="girdi"><span class="no">${i + 1})</span>
      <input inputmode="decimal" placeholder="Oran (1,85)" value="${h(a.o)}" data-a="${i}" data-k="o" oninput="ayakYaz(this)">
      <input inputmode="decimal" placeholder="Bot % (62)" value="${h(a.p)}" data-a="${i}" data-k="p" oninput="ayakYaz(this)">
      ${durum.ayaklar.length > 1 ? `<button class="sil" onclick="durum.ayaklar.splice(${i},1);ciz()">✕</button>` : ""}</div>`).join("")}
    <div class="girdi"><span class="no">₺</span><input inputmode="decimal" placeholder="Tutar (isteğe bağlı, vergi için)" value="${h(durum.tutar)}" oninput="durum.tutar=this.value;degerHesapla()"></div>
    <div class="satir" style="margin-top:4px">
      <button class="btn ikincil" onclick="durum.ayaklar.push({o:'',p:''});ciz()">+ Maç ekle</button>
      <span class="ara"></span><span class="kucuk">Canlı bahis</span>
      <label class="sw"><input type="checkbox" ${durum.canliEsik ? "checked" : ""} onchange="durum.canliEsik=this.checked;degerHesapla()"><span></span></label>
    </div></div><div id="karar"></div>`;
  },
  sonra() { degerHesapla(); }
};
function ayakYaz(el) { durum.ayaklar[+el.dataset.a][el.dataset.k] = el.value; degerHesapla(); }
function degerHesapla() {
  const kutu = document.getElementById("karar"); if (!kutu) return;
  const ay = [];
  for (const a of durum.ayaklar) {
    const o = sayiOku(a.o); let p = sayiOku(a.p);
    if (isNaN(o) && isNaN(p)) continue;
    if (isNaN(o) || isNaN(p) || o <= 1) { kutu.innerHTML = ""; return; }
    if (p > 1) p = p / 100;
    if (!(p > 0 && p < 1)) { kutu.innerHTML = ""; return; }
    ay.push([o, p]);
  }
  if (!ay.length) { kutu.innerHTML = ""; return; }
  const tutar = sayiOku(durum.tutar);
  const d = degerHesabi(ay, durum.canliEsik, tutar);
  let s = `<div class="karar k-${d.karar}"><div class="baslik">${d.karar === "iyi" ? "✅ DEĞERLİ" : d.karar === "sinir" ? "🟡 SINIRDA" : "❌ DEĞERSİZ"}</div>`;
  s += `<div class="kucuk">${durum.canliEsik ? "Canlı" : "Maç öncesi"} eşiği ${isaretliYz(d.esik)}</div>`;
  if (ay.length > 1) s += `<div style="margin:8px 0">` + ay.map(([o, p], i) => `${i + 1}) oran ${sayi(o)} · %${Math.round(p * 100)} · adil ${sayi(1 / p)} · EV <b>${isaretliYz(p * o - 1)}</b>`).join("<br>") + `</div>`;
  s += `Toplam oran <b>${sayi(d.O)}</b> · tutma ihtimali <b>%${(d.P * 100).toFixed(1).replace(".", ",")}</b><br>`;
  s += `Adil oran <b>${sayi(1 / d.P)}</b> · beklenen değer <b>${isaretliYz(d.e)}</b><br>`;
  s += `100 TL başına uzun vadede <b>${(d.e >= 0 ? "+" : "") + Math.round(d.e * 100)} TL</b><br>`;
  const dolgu = ay.map(([o, p], i) => p * o - 1 < 0 ? i + 1 : 0).filter(Boolean);
  if (ay.length > 1 && dolgu.length) s += `<div style="margin-top:6px">⚠️ ${dolgu.join(", ")}. maç negatif EV'li “dolgu”: kombinenin değerini yok eder, çıkar.</div>`;
  if (tutar > 0 && tutar * d.O > VERGI_ESIK) s += `<div style="margin-top:6px">🧾 ${tl(tutar)} ile ödeme ${tl(tutar * d.O)}; ${tl(VERGI_ESIK)} üstüne %20 vergi → net ≈ ${tl(d.etkin * tutar)}</div>`;
  s += `<div style="margin-top:8px">` + (d.karar === "iyi" && d.kelly > 0
    ? `Miktar: model henüz kanıtlanmadı → <b>sabit, kasanın %0,5-1'i</b> (çeyrek Kelly %${(d.kelly * 100).toFixed(1).replace(".", ",")}, tavan %2)`
    : `Miktar: <b>oynama</b> (eşiği geçen avantaj yok)`) + `</div>`;
  s += `<div class="kucuk" style="margin-top:8px">Değerli = iddaa oranı adil oranın üstünde. Takım değil fiyat seçilir.</div></div>`;
  kutu.innerHTML = s;
}

// ---------- FAVORİLER
SAYFA.favoriler = {
  baslik: () => "Favori lig ve takımlar",
  async yenile() { await gunYukle(bugunTR()); await gunYukle(gunEkle(bugunTR(), -1)); ciz(); },
  ciz() {
    const ad = {};
    Object.values(durum.veri).forEach(v => tumMaclar(v).forEach(m => { if (m.lig_kodu) ad[m.lig_kodu] = m.lig; }));
    Object.entries(LIG_ADI).forEach(([k, n]) => { if (!ad[k]) ad[k] = n; });
    const sec = durum.favori.ligler || [];
    const takimlar = durum.favori.takimlar || [];
    const oneriler = [...new Set(tumMaclar(durum.veri[bugunTR()] || {}).flatMap(m => [m.ev, m.dep]))].sort((a, b) => a.localeCompare(b, "tr"));
    return `<h2>Favori takımlar</h2><div class="kart">
      ${takimlar.length ? takimlar.map(t => `<span class="cip secili">${h(t)} <span onclick='favoriTakimEkle(${h(JSON.stringify(t))});ciz()'>✕</span></span>`).join(" ") : `<div class="kucuk">Henüz favori takım yok. Maç detayından ⭐ ile de ekleyebilirsin.</div>`}
      <div class="girdi" style="margin-top:10px"><input id="takimgir" list="takimoneri" placeholder="Takım adı yaz"><button class="btn kucukbtn" onclick="const e=document.getElementById('takimgir');if(e.value.trim()){favoriTakimEkle(e.value.trim());ciz()}">Ekle</button></div>
      <datalist id="takimoneri">${oneriler.map(t => `<option value="${h(t)}">`).join("")}</datalist>
      <div class="kucuk">Favori takımının maçı günün tahminlerinde olunca bildirim gelir; listede en üstte görünür.</div></div>
      <h2>Favori ligler</h2><div class="kart"><div class="kucuk" style="margin-bottom:8px">Seçtiklerin Tahminler'de "⭐ Favori ligler" filtresiyle gösterilir. Hiçbiri seçili değilse hepsi görünür.</div>
      ${Object.entries(ad).sort((a, b) => a[1].localeCompare(b[1], "tr")).map(([k, n]) => `<label class="secsatir"><input type="checkbox" ${sec.includes(k) ? "checked" : ""} onchange="favoriLig('${k}',this.checked)"> ${h(n)}</label>`).join("")}</div>`;
  }
};
function favoriLig(k, acik) {
  const l = new Set(durum.favori.ligler || []);
  acik ? l.add(k) : l.delete(k);
  durum.favori.ligler = [...l]; depoYaz("favori", durum.favori);
}

// ---------- BİLDİRİMLER
const BILDIRIM_AYAR = [
  ["bildirim", "Bildirimler", "Kapalıysa uygulama arka planda hiç kontrol etmez"],
  ["b_sabah", "Günün tahminleri hazır", "Sabah seçimleri ve favori takım maçları"],
  ["b_canli", "Canlı tahmin ve canlı kombine", "Maç içinde yeni tahmin düşünce"],
  ["b_sonuc", "Sonuçlar", "Tahmin tuttu / yattı"],
  ["b_takip", "Takip ettiğim maçlar", "Maç başladı, GOL ve maç bitti (seçimlerin sonucuyla)"],
];
SAYFA.bildirimler = {
  baslik: () => "Bildirimler",
  ciz() {
    const izin = A ? A.bildirimIzniVar() : true;
    return `${!izin ? `<div class="kart" style="border-color:var(--sari)">Bildirim izni kapalı. <button class="btn" style="margin-top:8px" onclick="A.bildirimIzniIste();setTimeout(ciz,1500)">İzin ver</button></div>` : ""}
    <div class="kart" style="padding:2px 14px">${BILDIRIM_AYAR.map(([ad, b, a]) => `<div class="anahtar"><div class="ara"><div>${b}</div><div>${a}</div></div>
      <label class="sw"><input type="checkbox" ${A && A.ayarAl(ad) ? "checked" : ""} onchange="A && A.ayarYaz('${ad}', this.checked)"><span></span></label></div>`).join("")}</div>
    <div class="kucuk" style="padding:0 4px;line-height:1.5">Arka planda yaklaşık 15 dakikada bir kontrol edilir (Android'in izin verdiği en kısa süre). Takip sekmesi açıkken skorlar 20 saniyede bir yenilenir. Gecikme olursa telefon Ayarlar › Uygulamalar › Analizlia › Pil › <b>Kısıtlama yok</b> seç.</div>
    <div class="dugmeler"><button class="btn ikincil" onclick="A && A.denemeBildirimi()">Deneme bildirimi</button><button class="btn ikincil" onclick="A && A.simdiKontrol();tost('Kontrol başlatıldı')">Şimdi kontrol et</button></div>`;
  }
};

// ---------- GÖRÜNÜM
SAYFA.gorunum = {
  baslik: () => "Görünüm",
  ciz() {
    const a = durum.ayar;
    const c = (k, v, ad) => `<button class="cip${(a[k] || (k === "tema" ? "koyu" : "normal")) === v ? " secili" : ""}" onclick="durum.ayar['${k}']='${v}';depoYaz('ayar',durum.ayar);temaUygula();ciz()">${ad}</button>`;
    return `<h2>Tema</h2><div class="kart cipler">${c("tema", "koyu", "🌙 Koyu")}${c("tema", "acik", "☀️ Açık")}${c("tema", "sistem", "📱 Telefona göre")}</div>
      <h2>Yazı boyutu</h2><div class="kart cipler">${c("yazi", "kucuk", "Küçük")}${c("yazi", "normal", "Normal")}${c("yazi", "buyuk", "Büyük")}${c("yazi", "cokbuyuk", "Çok büyük")}</div>`;
  }
};

// ---------- SORUMLU OYUN
SAYFA.sorumlu = {
  baslik: () => "Sorumlu oyun",
  ciz() {
    const L = durum.limit, oz = defterOzeti();
    const otuz = durum.defter.filter(k => k.gun >= gunEkle(bugunTR(), -29));
    let net30 = 0; otuz.forEach(k => { const d = kayitDonus(k, kayitSonucu(k)); if (d !== null) net30 += d - k.tutar; });
    const mola = (v, ad) => `<button class="cip${(L.mola_dk ?? 60) === v ? " secili" : ""}" onclick="durum.limit.mola_dk=${v};depoYaz('limit',durum.limit);ciz()">${ad}</button>`;
    return `<div class="kart gerekce">Bahis bir gelir kaynağı değildir. Kaybetmeyi göze aldığın küçük tutarlarla, yalnızca yasal iddaa'da oyna. Kayıpları geri kazanmak için oynamak, borçla oynamak ya da bahis yüzünden işini, aileni ihmal etmek risk işaretidir.
      <div class="dugmeler"><button class="btn" onclick="A ? A.ac('tel:115') : location.href='tel:115'">📞 YEDAM 115 (ücretsiz, 7/24)</button></div></div>
      <h2>Gerçeklik kontrolü</h2><div class="kart">Son 30 günde kayıtlı kuponlardan net sonucun: <b style="color:${net30 >= 0 ? "var(--yesil)" : "var(--kirmizi)"}">${isaretliTl(net30)}</b> (${otuz.length} kupon).</div>
      <h2>Harcama limiti</h2><div class="kart">
        <div class="girdi"><span class="kucuk" style="width:90px">Günlük</span><input inputmode="decimal" placeholder="TL (0 = yok)" value="${L.gunluk || ""}" onchange="durum.limit.gunluk=sayiOku(this.value)||0;depoYaz('limit',durum.limit);ciz()"></div>
        <div class="girdi"><span class="kucuk" style="width:90px">Haftalık</span><input inputmode="decimal" placeholder="TL (0 = yok)" value="${L.haftalik || ""}" onchange="durum.limit.haftalik=sayiOku(this.value)||0;depoYaz('limit',durum.limit);ciz()"></div>
        <div class="kucuk">Oynadıklarım'a kayıt eklerken limit aşılıyorsa uyarırım. Bugün: ${tl(oz.bugun)} · son 7 gün: ${tl(oz.hafta)}</div></div>
      <h2>Mola hatırlatıcı</h2><div class="kart"><div class="cipler">${mola(0, "Kapalı")}${mola(30, "30 dk")}${mola(60, "1 saat")}${mola(90, "1,5 saat")}</div>
        <div class="kucuk" style="margin-top:6px">Uygulamada bu kadar süre geçirince mola vermeni hatırlatırım.</div></div>
      <h2>Kendini dışlama</h2><div class="kart"><div class="kucuk" style="margin-bottom:8px">Uygulamayı seçtiğin süre boyunca kilitler, bütün bildirimleri susturur. <b>Süre dolmadan geri alınamaz.</b></div>
        <div class="cipler">${[1, 7, 30, 90].map(g => `<button class="cip" onclick="kendiniDisla(${g})">${g} gün</button>`).join("")}</div></div>`;
  }
};
function kendiniDisla(g) {
  modalAc(`<div class="baslik">${g} gün kilitlensin mi?</div><div>Analizlia ${g} gün boyunca açılmaz, bildirim gelmez. Bu süre dolmadan geri alınamaz.</div>
    <div class="dugmeler"><button class="btn" onclick="durum.limit.kilit_bitis=new Date(Date.now()+${g}*864e5).toISOString();depoYaz('limit',durum.limit);modalKapat();kilitKontrol()">Evet, kilitle</button><button class="btn ikincil" onclick="modalKapat()">Vazgeç</button></div>`);
}

// ---------- GERİ BİLDİRİM
SAYFA.geribildirim = {
  baslik: () => "Geri bildirim",
  ciz() {
    const t = durum.ayar.gbTur || "Öneri";
    return `<div class="kart"><div class="cipler">${["Hata", "Öneri", "Soru"].map(x => `<button class="cip${t === x ? " secili" : ""}" onclick="durum.ayar.gbTur='${x}';ciz()">${x}</button>`).join("")}</div>
      <textarea id="gbmetin" rows="6" placeholder="Ne oldu, ne istersin? Hata ise hangi ekranda olduğunu yaz."></textarea>
      <div class="dugmeler"><button class="btn" onclick="geriBildirimGonder()">Gönder</button></div>
      <div class="kucuk">Mesajına uygulama sürümü ve telefon modeli eklenir; kişisel veri eklenmez.</div></div>`;
  }
};
function geriBildirimGonder() {
  const m = document.getElementById("gbmetin").value.trim();
  if (!m) { tost("Önce mesajını yaz"); return; }
  const metin = `${m}\n\n— Analizlia ${SURUM} · ${navigator.userAgent.replace(/.*Android/, "Android").slice(0, 60)}`;
  const konu = `Analizlia ${durum.ayar.gbTur || "Öneri"}`;
  if (A && GERI_EPOSTA) A.eposta(GERI_EPOSTA, konu, metin);
  else if (A) A.metinPaylas(konu + "\n\n" + metin);
  else location.href = `mailto:${GERI_EPOSTA}?subject=${encodeURIComponent(konu)}&body=${encodeURIComponent(metin)}`;
}

// ---------- HAKKINDA, GİZLİLİK, ŞARTLAR
SAYFA.hakkinda = {
  baslik: () => "Hakkında",
  ciz: () => `<div class="kart gerekce"><b>Analizlia ${SURUM}</b><br>Futbol, basketbol, buz hokeyi ve tenis maçları için istatistiksel tahmin ve analiz uygulaması. Bilgilendirme amaçlıdır; bahis oynatmaz, hiçbir bahis sitesine yönlendirmez.</div>
    <h2>Model nasıl çalışır?</h2><div class="kart gerekce">Bahis şirketlerinin oranları toplanır, şirket payı çıkarılır ve kalan ihtimallere en iyi uyan gol beklentisi bulunur (Poisson, Dixon-Coles düzeltmesi). Bütün pazarların yüzdesi bu beklentiden hesaplanır. Canlıda kalan süre, skor, kırmızı kart ve isabetli şutlara göre güncellenir. "Değerli oran", bir seçimin uzun vadede kâr bırakması için gereken en düşük orandır.</div>
    <h2>Veri kaynakları</h2><div class="kart gerekce">Oranlar: The Odds API · Skor ve maç istatistikleri: ESPN · Tahminler: Analizlia modeli. Takım ve lig adları ilgili kuruluşlarındır.</div>
    <div class="dugmeler"><button class="btn ikincil" onclick="sayfaAc('gizlilik')">Gizlilik politikası</button><button class="btn ikincil" onclick="sayfaAc('sartlar')">Kullanım şartları</button><button class="btn ikincil" onclick="girisGoster(1)">Tanıtımı tekrar göster</button></div>`
};
SAYFA.gizlilik = {
  baslik: () => "Gizlilik politikası",
  ciz: () => `<div class="kart metin">
    <p><b>Yürürlük:</b> 8 Aralık 2026</p>
    <p><b>Topladığımız veriler:</b> Analizlia hesap açtırmaz; adın, telefon numaran, e-postan ya da konumun alınmaz. Kuponların, oynadıkların, takip listen, favorilerin ve ayarların yalnızca kendi telefonunda saklanır ve bize gönderilmez.</p>
    <p><b>İnternet bağlantıları:</b> Tahminleri indirmek için GitHub'a, canlı skorlar için ESPN'e bağlanılır. Bu isteklerde yalnızca standart bağlantı bilgileri (IP adresi gibi) ilgili sunuculara iletilir; bu şirketlerin kendi gizlilik politikaları geçerlidir.</p>
    <p><b>İzinler:</b> İnternet ve bildirim izni. Bildirim iznini telefon ayarlarından istediğin zaman kapatabilirsin.</p>
    <p><b>Geri bildirim:</b> Geri bildirim gönderirsen yazdığın mesaj, seçtiğin e-posta ya da mesajlaşma uygulamasıyla bize ulaşır; yalnızca cevap vermek ve uygulamayı geliştirmek için kullanılır.</p>
    <p><b>Reklam ve izleme:</b> Uygulamada reklam, analiz ya da izleme aracı yoktur.</p>
    <p><b>Çocuklar:</b> Uygulama 18 yaşından küçükler için değildir.</p>
    <p><b>Verilerini silmek:</b> Uygulamayı kaldırmak ya da telefon ayarlarından verilerini temizlemek bütün kayıtlarını siler.</p>
    <p><b>KVKK:</b> 6698 sayılı Kanun kapsamındaki hakların için geri bildirim bölümünden bize yazabilirsin.</p></div>`
};
SAYFA.sartlar = {
  baslik: () => "Kullanım şartları",
  ciz: () => `<div class="kart metin">
    <p><b>Yürürlük:</b> 8 Aralık 2026</p>
    <p>1. Analizlia yalnızca 18 yaşını doldurmuş kullanıcılar içindir.</p>
    <p>2. Uygulamadaki tahminler, yüzdeler ve oranlar istatistiksel modellere dayanır, bilgilendirme amaçlıdır ve hiçbir kazanç garantisi vermez. Geçmiş performans gelecekteki sonuçları göstermez.</p>
    <p>3. Analizlia bahis oynatmaz, para kabul etmez, hiçbir bahis sitesinin temsilcisi değildir ve kullanıcıyı bahis sitelerine yönlendirmez. Türkiye'de yalnızca yasal yollarla (iddaa) bahis oynanabilir; yasa dışı bahis suçtur.</p>
    <p>4. Oynadığın bahislerin bütün sorumluluğu sana aittir. Uygulamanın kullanımından doğan kayıplardan Analizlia sorumlu tutulamaz.</p>
    <p>5. Oranlar ve skorlar üçüncü taraf kaynaklardan gelir; gecikmeli ya da hatalı olabilir. Oynamadan önce resmi kaynaktan kontrol et.</p>
    <p>6. Uygulamanın içeriği izinsiz kopyalanamaz, satılamaz ya da toplu olarak dağıtılamaz.</p>
    <p>7. Bu şartlar güncellenebilir; önemli değişikliklerde uygulama içinde yeniden onayın istenir.</p>
    <p>Sorun yaşıyorsan: YEDAM 115 (Yeşilay, ücretsiz, 7/24).</p></div>`
};

// ---------- hava durumu (Open-Meteo, ücretsiz)
const HAVA_KOD = {0: "☀️ Açık", 1: "🌤️ Az bulutlu", 2: "⛅ Parçalı bulutlu", 3: "☁️ Kapalı", 45: "🌫️ Sisli", 48: "🌫️ Sisli", 51: "🌦️ Çiseleme", 53: "🌦️ Çiseleme", 55: "🌦️ Çiseleme",
  61: "🌧️ Hafif yağmur", 63: "🌧️ Yağmur", 65: "🌧️ Kuvvetli yağmur", 71: "🌨️ Kar", 73: "🌨️ Kar", 75: "❄️ Yoğun kar", 80: "🌦️ Sağanak", 81: "🌧️ Sağanak", 82: "⛈️ Kuvvetli sağanak", 95: "⛈️ Fırtına"};
async function havaDurumu(oz, bas) {
  try {
    const sehir = oz.gameInfo && oz.gameInfo.venue && oz.gameInfo.venue.address && oz.gameInfo.venue.address.city;
    if (!sehir || !bas || Math.abs(Date.parse(bas) - Date.now()) > 6 * 864e5) return null;
    const g = await dis(`https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(sehir)}&count=1&language=tr`);
    const y = g && g.results && g.results[0]; if (!y) return null;
    const gun = bas.slice(0, 10);
    const f = await dis(`https://api.open-meteo.com/v1/forecast?latitude=${y.latitude}&longitude=${y.longitude}&hourly=temperature_2m,precipitation_probability,wind_speed_10m,weather_code&start_date=${gun}&end_date=${gun}&timezone=UTC`);
    const i = f && f.hourly && f.hourly.time.findIndex(t => t.slice(11, 13) === bas.slice(11, 13));
    if (i == null || i < 0) return null;
    const H = f.hourly;
    return `${HAVA_KOD[H.weather_code[i]] || ""} ${Math.round(H.temperature_2m[i])}°C · yağış %${H.precipitation_probability[i] ?? "–"} · rüzgâr ${Math.round(H.wind_speed_10m[i])} km/sa`;
  } catch (e) { return null; }
}
function icerikBildir(mac) {
  durum.ayar.gbTur = "Hata";
  sayfaAc("geribildirim");
  setTimeout(() => { const t = document.getElementById("gbmetin"); if (t) t.value = `[İçerik bildirimi] ${mac} analiz yorumu hatalı/uygunsuz: `; }, 50);
}
