// Analizlia – giriş (18+), kilit, mola, defter kaydı, paylaşım, widget, tema, başlangıç
"use strict";

// ---------- pencere
function modalAc(html) {
  const m = document.getElementById("modal");
  m.querySelector(".mkutu").innerHTML = html;
  m.classList.add("goster");
}
function modalKapat() { document.getElementById("modal").classList.remove("goster"); }

// ---------- tema ve yazı boyutu
function temaUygula() {
  const a = durum.ayar;
  let t = a.tema || "koyu";
  if (t === "sistem") t = window.matchMedia && matchMedia("(prefers-color-scheme: light)").matches ? "acik" : "koyu";
  document.documentElement.dataset.tema = t;
  document.documentElement.style.fontSize = ({kucuk: "14px", normal: "15px", buyuk: "17px", cokbuyuk: "19px"})[a.yazi || "normal"];
}

// ---------- 18+ giriş ve tanıtım
const GIRIS = [
  () => `<div class="glogo">Analiz<b>lia</b></div><div class="g18">18+</div>
    <p>Bu uygulama bahisle ilgili istatistiksel analizler içerir ve yalnızca <b>18 yaşını doldurmuş</b> kişiler içindir.</p>
    <button class="btn genis" onclick="girisAdim(1)">18 yaşından büyüğüm</button>
    <button class="btn ikincil genis" onclick="girisKucuk()">18 yaşından küçüğüm</button>`,
  () => `<div class="gsimge">📊</div><h3>Yüzde = ihtimal</h3>
    <p>Her tahminin yanındaki yüzde, botun o sonucun gerçekleşme ihtimali için hesabıdır. %80 demek 10 maçtan yaklaşık 8'inde tutması demek; <b>kesinlik değildir</b>.</p>${girisNokta(1)}
    <button class="btn genis" onclick="girisAdim(2)">Devam</button>`,
  () => `<div class="gsimge">💰</div><h3>Oran ve değer</h3>
    <p>≈ ile yazan oranlar tahminidir. Bir seçimin uzun vadede kâr bırakması için iddaa oranının "değerli oran"ın üstünde olması gerekir. <b>Değer hesapla</b> bunu senin için hesaplar.</p>${girisNokta(2)}
    <button class="btn genis" onclick="girisAdim(3)">Devam</button>`,
  () => `<div class="gsimge">⭐</div><h3>Kupon ve takip</h3>
    <p><b>＋</b> ile kendi kuponunu kurarsın; toplam güveni ve oranı anında görürsün. <b>☆</b> ile maçı takibe alırsın; skor, korner, kart canlı gelir, golde bildirim alırsın.</p>${girisNokta(3)}
    <button class="btn genis" onclick="girisAdim(4)">Devam</button>`,
  () => `<div class="gsimge">🛡️</div><h3>Son bir şey</h3>
    <p>Analizlia bahis oynatmaz, hiçbir siteye yönlendirmez. Tahminler bilgilendirme amaçlıdır, <b>kazanç garantisi yoktur</b>. Yalnızca yasal iddaa'da, kaybetmeyi göze aldığın küçük tutarlarla oyna.</p>
    <label class="onay"><input type="checkbox" id="girisonay" onchange="document.getElementById('basla').disabled=!this.checked">
      <span><a onclick="girisBelge('sartlar')">Kullanım şartlarını</a> ve <a onclick="girisBelge('gizlilik')">gizlilik politikasını</a> okudum, kabul ediyorum.</span></label>
    <button class="btn genis" id="basla" disabled onclick="girisBitir()">Başla</button>
    <div class="kucuk" style="text-align:center;margin-top:10px">Destek: YEDAM 115 (ücretsiz, 7/24)</div>`
];
const girisNokta = i => `<div class="noktalar">${[1, 2, 3].map(n => `<i class="${n === i ? "acik" : ""}"></i>`).join("")}</div>`;
function girisGoster(adim) {
  const g = document.getElementById("giris");
  g.classList.add("goster"); girisAdim(adim || 0);
}
function girisAdim(i) {
  durum.girisAdim = i;
  if (i >= 1 && !durum.ayar.yas18) { durum.ayar.yas18 = new Date().toISOString(); depoYaz("ayar", durum.ayar); }
  document.querySelector("#giris .gkutu").innerHTML = GIRIS[i]();
}
function girisKucuk() {
  document.querySelector("#giris .gkutu").innerHTML = `<div class="gsimge">🙅</div><h3>Üzgünüz</h3>
    <p>Analizlia 18 yaşından küçükler için uygun değil.</p><button class="btn ikincil genis" onclick="A ? A.kapat() : girisAdim(0)">Kapat</button>`;
}
function girisBelge(ad) {
  const s = SAYFA[ad];
  document.querySelector("#giris .gkutu").innerHTML = `<h3>${s.baslik()}</h3><div class="gbelge">${s.ciz()}</div><button class="btn genis" onclick="girisAdim(4)">Geri</button>`;
}
function girisBitir() {
  durum.ayar.sartlar = SARTLAR_SURUM; durum.ayar.tanitim = true; depoYaz("ayar", durum.ayar);
  document.getElementById("giris").classList.remove("goster");
  if (A && A.bildirimIzniIste) A.bildirimIzniIste();
}

// ---------- kendini dışlama kilidi
function kilitKontrol() {
  const b = durum.limit.kilit_bitis;
  const k = document.getElementById("kilit");
  if (b && Date.parse(b) > Date.now()) {
    k.innerHTML = `<div class="gkutu"><div class="gsimge">🛡️</div><h3>Mola veriyorsun</h3>
      <p>Kendini dışlama süren <b>${new Date(b).toLocaleString("tr-TR", {day: "numeric", month: "long", hour: "2-digit", minute: "2-digit"})}</b> tarihinde bitiyor. O zamana kadar uygulama kapalı, bildirimler susturuldu.</p>
      <p>Konuşmak istersen: <b>YEDAM 115</b> (Yeşilay, ücretsiz, 7/24).</p>
      <button class="btn genis" onclick="A ? A.ac('tel:115') : location.href='tel:115'">📞 115'i ara</button>
      <button class="btn ikincil genis" onclick="A ? A.kapat() : 0">Kapat</button></div>`;
    k.classList.add("goster");
    return true;
  }
  k.classList.remove("goster");
  return false;
}

// ---------- mola hatırlatıcı
let oturumSn = 0;
setInterval(() => {
  if (document.hidden) return;
  oturumSn += 30;
  const dk = durum.limit.mola_dk ?? 60;
  if (dk > 0 && oturumSn >= dk * 60) {
    oturumSn = 0;
    modalAc(`<div class="baslik">⏸️ Mola zamanı</div><div>${dk} dakikadır Analizlia'dasın. Biraz ara vermek iyi gelebilir.</div>
      <div class="dugmeler"><button class="btn" onclick="A ? A.kapat() : modalKapat()">Uygulamayı kapat</button><button class="btn ikincil" onclick="modalKapat()">Devam et</button></div>`);
  }
}, 30000);

// ---------- Kuponum → Oynadıklarım (limit kontrollü)
function defterEkle(zorla) {
  const l = durum.kuponum;
  if (!l.length) return;
  const tutar = sayiOku(durum.ayar.kuponTutar);
  if (!(tutar > 0)) { tost("Önce tutarı yaz"); return; }
  const oran = l.reduce((x, a) => x * (a.io || a.oran || 1), 1);
  const oz = defterOzeti(), L = durum.limit;
  const asim = [];
  if (L.gunluk && oz.bugun + tutar > L.gunluk) asim.push(`günlük limitin ${tl(L.gunluk)} (bugün ${tl(oz.bugun)} oynadın)`);
  if (L.haftalik && oz.hafta + tutar > L.haftalik) asim.push(`haftalık limitin ${tl(L.haftalik)} (7 günde ${tl(oz.hafta)})`);
  if (asim.length && !zorla) {
    modalAc(`<div class="baslik">🛡️ Limitini aşıyorsun</div><div>Bu kuponla ${asim.join(" ve ")} aşılıyor. Kendine koyduğun sınıra uymak uzun vadede en iyi stratejidir.</div>
      <div class="dugmeler"><button class="btn" onclick="modalKapat()">Vazgeç</button><button class="btn ikincil" onclick="modalKapat();defterEkle(true)">Yine de kaydet</button></div>`);
    return;
  }
  durum.defter.push({id: Date.now().toString(36), tarih: new Date().toISOString(), gun: bugunTR(), ayaklar: l.map(a => ({...a})), tutar, oran, durum: null});
  depoYaz("defter", durum.defter);
  durum.kuponum = []; kuponumKaydet();
  tost("📒 Oynadıklarım'a kaydedildi");
  durum.sayfalar = [{ad: "defter"}]; durum.sekme = "menu"; ciz();
  SAYFA.defter.yenile();
}

// ---------- paylaşım (görsel)
function paylasimGorseli(baslik, guven, ayaklar, alt) {
  const W = 1080, satirH = 150, H = 330 + ayaklar.length * satirH + 150;
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const x = c.getContext("2d");
  const yuv = (X, Y, w, hh, r) => { x.beginPath(); x.roundRect ? x.roundRect(X, Y, w, hh, r) : x.rect(X, Y, w, hh); };
  x.fillStyle = "#0E1512"; x.fillRect(0, 0, W, H);
  x.font = "700 54px Inter, sans-serif"; x.fillStyle = "#E8F0EB"; x.fillText("Analiz", 60, 100);
  const w1 = x.measureText("Analiz").width; x.fillStyle = "#22C55E"; x.fillText("lia", 60 + w1, 100);
  x.font = "400 30px Inter, sans-serif"; x.fillStyle = "#8FA398"; x.textAlign = "right"; x.fillText(gunAdi(bugunTR()), W - 60, 100); x.textAlign = "left";
  // kupon kutusu
  yuv(40, 140, W - 80, H - 260, 36); x.fillStyle = "#16201B"; x.fill(); x.strokeStyle = "#26352D"; x.lineWidth = 3; x.stroke();
  x.font = "700 46px Inter, sans-serif"; x.fillStyle = "#E8F0EB"; x.fillText(baslik, 80, 215);
  x.font = "700 60px Inter, sans-serif"; x.fillStyle = "#22C55E"; x.textAlign = "right"; x.fillText(yz(guven), W - 80, 220); x.textAlign = "left";
  x.font = "400 28px Inter, sans-serif"; x.fillStyle = "#8FA398"; x.fillText("Kupon güveni" + (alt ? " · " + alt : ""), 80, 260);
  yuv(80, 280, W - 160, 20, 10); x.fillStyle = "#0b1a11"; x.fill();
  yuv(80, 280, Math.max(20, (W - 160) * (guven || 0)), 20, 10); x.fillStyle = "#22C55E"; x.fill();
  ayaklar.forEach((a, i) => {
    const y = 330 + i * satirH;
    x.fillStyle = "#26352D"; x.fillRect(80, y - 10, W - 160, 2);
    x.font = "600 36px Inter, sans-serif"; x.fillStyle = "#E8F0EB";
    let t = a.baslik; while (x.measureText(t).width > W - 360 && t.length > 8) t = t.slice(0, -2); if (t !== a.baslik) t += "…";
    x.fillText(t, 80, y + 40);
    x.font = "700 38px Inter, sans-serif"; x.textAlign = "right"; x.fillText(yz(a.p), W - 80, y + 42); x.textAlign = "left";
    x.font = "600 32px Inter, sans-serif"; x.fillStyle = "#86EFAC"; x.fillText(a.metin + (a.oran ? "  · ≈" + sayi(a.oran) : ""), 80, y + 88);
    yuv(80, y + 108, W - 160, 10, 5); x.fillStyle = "#1C2922"; x.fill();
    yuv(80, y + 108, Math.max(10, (W - 160) * a.p), 10, 5); x.fillStyle = "#22C55E"; x.fill();
  });
  x.font = "400 28px Inter, sans-serif"; x.fillStyle = "#8FA398"; x.textAlign = "center";
  x.fillText("18+ · Bilgilendirme amaçlıdır, kazanç garantisi yoktur · YEDAM 115", W / 2, H - 60);
  return c.toDataURL("image/png");
}
function paylasGonder(baslik, guven, ayaklar, alt) {
  const metin = `${baslik} · güven ${yz(guven)}\n` + ayaklar.map(a => `• ${a.baslik}: ${a.metin} ${yz(a.p)}`).join("\n") + "\n\nAnalizlia · 18+ · bilgilendirme amaçlıdır";
  try {
    const png = paylasimGorseli(baslik, guven, ayaklar, alt);
    if (A && A.paylas) A.paylas(png, metin);
    else { const w = window.open(); if (w) w.document.write(`<img src="${png}" style="width:100%">`); }
  } catch (e) { if (A) A.metinPaylas(metin); }
}
function kuponPaylas(idler, ad) {
  const l = idler.map(i => kayit[i]).filter(Boolean);
  const P = l.reduce((x, a) => x * a.p, 1);
  paylasGonder(ad.replace(/&#39;/g, "'"), P, l.map(a => ({baslik: `${a.ev} – ${a.dep}`, metin: a.metin, p: a.p, oran: a.oran})),
    "toplam oran ≈" + sayi(l.reduce((x, a) => x * (a.oran || 1), 1)));
}
function kuponumPaylas() {
  const l = durum.kuponum; if (!l.length) return;
  const P = l.reduce((x, a) => x * a.p, 1);
  paylasGonder(kac(l.length) + " Kuponum", P, l.map(a => ({baslik: `${a.ev} – ${a.dep}`, metin: a.metin, p: a.p, oran: a.io || a.oran})),
    "toplam oran " + sayi(l.reduce((x, a) => x * (a.io || a.oran || 1), 1)));
}

// ---------- ana ekran widget'ı
function widgetGonder() {
  if (!A || !A.widgetGuncelle) return;
  const v = durum.veri[bugunTR()];
  const satirlar = [];
  if (v && v.gunluk) {
    const harita = Object.fromEntries((v.gunluk.tum || []).map(m => [m.id, m]));
    (v.gunluk.secilen || []).map(id => harita[id]).filter(Boolean).sort((a, b) => b.ihtimal - a.ihtimal).slice(0, 3)
      .forEach(m => satirlar.push(`${m.ev} – ${m.dep}  ·  ${m.secim_metin || m.secim} ${yz(m.ihtimal)}`));
  }
  const takip = [];
  const goruldu = new Set();
  takipListe().forEach(x => {
    if (goruldu.has(x.mid)) return; goruldu.add(x.mid);
    const o = durum.olay[x.mid]; if (!o) return;
    const s = olaySayilari(o);
    if (s.durum === "in") takip.push(`${x.ev.split(" ")[0]} ${s.ev}-${s.dep} ${x.dep.split(" ")[0]} ${s.dk}`);
  });
  A.widgetGuncelle(JSON.stringify({baslik: "Günün bankoları", satirlar, takip,
    zaman: new Date().toLocaleTimeString("tr-TR", {hour: "2-digit", minute: "2-digit"})}));
}

// ---------- başlangıç
function basla() {
  temaUygula();
  onbellekTemizle();
  if (window.matchMedia) matchMedia("(prefers-color-scheme: light)").addEventListener("change", temaUygula);
  const ilk = (location.hash || "#bugun").slice(1) || "bugun";
  if (kilitKontrol()) return;
  if (!durum.ayar.yas18 || durum.ayar.sartlar !== SARTLAR_SURUM) girisGoster(durum.ayar.yas18 ? 4 : 0);
  sekmeAc(ilk);
  yenile();
  setInterval(() => {
    if (document.hidden) return;
    const ust = durum.sayfalar[durum.sayfalar.length - 1];
    if (!ust && durum.sekme === "takip") takipYenile(true);
    else if (ust && ust.ad === "kuponlarim") SAYFA.kuponlarim.yenile(ust);
  }, 20000);
  setInterval(() => {
    if (document.hidden || durum.sayfalar.length) return;
    if (durum.gun === bugunTR() && ["bugun", "kupon", "canli"].includes(durum.sekme)) yenile(true);
  }, 60000);
  document.getElementById("kuponcubuk").onclick = () => sayfaAc("kuponum");
}
basla();
