// Analizlia – sekmeler: Tahminler, Kuponlar, Canlı, Takip, Menü
"use strict";

// ---------- gezinme
async function yenile(sessiz) {
  const ust = durum.sayfalar[durum.sayfalar.length - 1];
  if (ust && SAYFA[ust.ad] && SAYFA[ust.ad].yenile) return SAYFA[ust.ad].yenile(ust, sessiz);
  if (ust) return;
  if (durum.sekme === "takip") return takipYenile(sessiz);
  if (durum.sekme === "menu") return ciz();
  if (durum.yukleniyor) return;
  durum.yukleniyor = true;
  if (!sessiz) document.getElementById("icerik").classList.add("yukleniyor");
  const g = durum.gun;
  durum.cevrimdisi = null;
  const [v, ist] = await Promise.all([gunYukle(g, true), al("istatistik.json"), kaynakYukle(g)]);
  durum.hata = !v && ist === undefined;
  if (ist) durum.ist = ist;
  if (v) durum.son = new Date();
  durum.yukleniyor = false;
  document.getElementById("icerik").classList.remove("yukleniyor");
  if (g === bugunTR()) widgetGonder();
  ciz();
}
function gunKaydir(n) {
  const yeni = gunEkle(durum.gun, n);
  if (yeni > bugunTR()) return;
  durum.gun = yeni;
  ciz(); yenile();
}
function sekmeAc(s) {
  if (s && typeof SAYFA !== "undefined" && SAYFA[s]) { durum.sekme = "menu"; durum.sayfalar = []; sayfaAc(s); return; }
  durum.sekme = s || "bugun";
  durum.sayfalar = [];
  ciz();
  window.scrollTo(0, 0);
  if (durum.sekme === "takip") takipYenile();
}
function sayfaAc(ad, ek) {
  durum.sayfalar.push({ad, ...(ek || {})});
  ciz(); window.scrollTo(0, 0);
  const s = SAYFA[ad];
  if (s && s.yenile) s.yenile(durum.sayfalar[durum.sayfalar.length - 1]);
}
function sayfaKapat() { durum.sayfalar.pop(); ciz(); }
function geri() {
  if (document.querySelector(".modal.goster")) { modalKapat(); return true; }
  if (document.getElementById("giris").classList.contains("goster")) return true;
  if (durum.sayfalar.length) { sayfaKapat(); return true; }
  if (durum.sekme !== "bugun") { sekmeAc("bugun"); return true; }
  return false;
}

// ---------- çizim
function ciz() {
  kayit = [];
  const ust = durum.sayfalar[durum.sayfalar.length - 1];
  document.querySelectorAll("nav button").forEach(b => b.classList.toggle("secili", b.dataset.s === durum.sekme));
  const gunlu = !ust && ["bugun", "kupon", "canli"].includes(durum.sekme);
  document.getElementById("gunnav").style.display = gunlu ? "" : "none";
  document.getElementById("gunad").textContent = gunAdi(durum.gun);
  document.getElementById("ileri").disabled = durum.gun >= bugunTR();
  document.getElementById("guncel").textContent = durum.hata ? "Bağlantı yok – internetini kontrol et" :
    durum.cevrimdisi ? "Çevrimdışı · son kayıt " + new Date(durum.cevrimdisi).toLocaleTimeString("tr-TR", {hour: "2-digit", minute: "2-digit"}) :
    durum.son ? "Güncellendi " + durum.son.toLocaleTimeString("tr-TR", {hour: "2-digit", minute: "2-digit"}) : "Yükleniyor…";
  const v = durum.veri[durum.gun];
  let html = "";
  if (ust) {
    const s = SAYFA[ust.ad];
    html = `<div class="sayfabas"><button class="geri" onclick="sayfaKapat()" aria-label="Geri">‹</button><span>${h(s.baslik(ust))}</span></div>` + s.ciz(ust);
  }
  else if (durum.sekme === "takip") html = cizTakip();
  else if (durum.sekme === "menu") html = cizMenu();
  else if (!v) html = `<div class="bos">${durum.hata ? "📡 İnternet bağlantısı yok ve kayıtlı veri bulunamadı." : "Yükleniyor…"}</div>`;
  else if (durum.sekme === "bugun") html = cizBugun(v);
  else if (durum.sekme === "kupon") html = cizKupon(v);
  else if (durum.sekme === "canli") html = cizCanli(v);
  const cevrim = durum.cevrimdisi && gunlu ? `<div class="uyari">📡 Çevrimdışısın. Son kaydedilen veriler gösteriliyor.</div>` : "";
  document.getElementById("icerik").innerHTML = cevrim + html +
    `<div class="not">🔞 18+ · Bilgilendirme amaçlıdır, kazanç garantisi yoktur.<br>Oranlar tahminidir (≈); iddaa'daki oranı kontrol et · YEDAM 115</div>`;
  if (ust && SAYFA[ust.ad].sonra) SAYFA[ust.ad].sonra(ust);
  rozetSayilari(); kuponCubugu();
}
function rozetSayilari() {
  const n = takipListe().length;
  const e = document.getElementById("takipSayi"); if (e) e.textContent = n ? n : "";
}
function kuponCubugu() {
  const c = document.getElementById("kuponcubuk");
  const ust = durum.sayfalar[durum.sayfalar.length - 1];
  const l = durum.kuponum;
  const goster = l.length && !(ust && ust.ad === "kuponum");
  document.body.classList.toggle("kb", !!goster);
  if (!goster) { c.classList.remove("goster"); return; }
  const p = l.reduce((x, a) => x * a.p, 1), o = l.reduce((x, a) => x * (a.io || a.oran || 1), 1);
  c.innerHTML = `<span class="ks">${l.length}</span><span class="ara">Kuponum · güven <b>${yz(p)}</b> · oran ≈ <b>${sayi(o)}</b></span><span class="ok">›</span>`;
  c.classList.add("goster");
}

// ---------- kategori karnesi (banko / sistem / sürpriz / kupon)
const KATEGORI = [["banko", "⭐", "Banko"], ["sistem", "🔷", "Sistem"], ["surpriz", "💥", "Sürpriz"], ["kupon", "🎟️", "Kupon"], ["diger", "▫️", "Diğer"]];
function karneTablosu(gruplar, baslik) {
  const satirlar = KATEGORI.filter(([k]) => k !== "diger" || (gruplar.diger && gruplar.diger.length)).map(([k, i, ad]) => {
    const l = gruplar[k] || [];
    const t = l.filter(x => x === true).length, y = l.filter(x => x === false).length, b = l.length - t - y;
    const oran = t + y ? t / (t + y) : null;
    return `<tr><td><span class="kat">${i} ${ad}</span></td><td class="t">${t}</td><td class="y">${y}</td><td class="b">${b}</td>
      <td class="is"><b>${oran == null ? "–" : "%" + Math.round(oran * 100)}</b><div class="cubuk ince"><i style="width:${(oran || 0) * 100}%"></i></div></td></tr>`;
  }).join("");
  const hepsi = Object.values(gruplar).flat();
  const t = hepsi.filter(x => x === true).length, y = hepsi.filter(x => x === false).length;
  return `<div class="kart karne">
    <div class="satir" style="margin-bottom:4px"><span class="ara" style="font-weight:700">${baslik}</span>
      <span class="kucuk">${t + y ? `toplam %${Math.round(t / (t + y) * 100)} · ${t}/${t + y}` : "sonuç bekleniyor"}</span></div>
    <table><tr><th></th><th>✓ Tuttu</th><th>✗ Yattı</th><th>⏳</th><th>İsabet</th></tr>${satirlar}</table></div>`;
}
function sabahGruplari(v) {
  const g = v.gunluk || {}; const harita = Object.fromEntries((g.tum || []).map(m => [m.id, m]));
  const secilen = (g.secilen || []).map(id => harita[id]).filter(Boolean);
  const gr = {banko: [], sistem: [], surpriz: [], kupon: []};
  const gorulen = new Set();
  secilen.forEach(m => {
    gr.banko.push(secimSonucu(m, m.secim, v, true));
    (m.secenekler || []).forEach(s => {
      const tur = s.sistem ? "sistem" : s.surpriz ? "surpriz" : null;
      if (!tur || s.metin === (m.secim_metin || m.secim)) return;
      gorulen.add(m.id + "|" + s.metin);
      gr[tur].push(secimSonucu(m, s.metin, v));
    });
  });
  (g.sistem_kuponlari || []).forEach(k => {
    const sonuclar = (k.bacaklar || []).map(b => {
      const m = harita[b.id] || {id: b.id, ev: b.ev, dep: b.dep};
      const r = secimSonucu(m, b.metin, v);
      if (!gorulen.has(b.id + "|" + b.metin)) { gorulen.add(b.id + "|" + b.metin); gr.sistem.push(r); }
      return r;
    });
    const kmin = Math.min(...(k.ks || [2])), tut = sonuclar.filter(x => x === true).length, yat = sonuclar.filter(x => x === false).length;
    gr.kupon.push(tut >= kmin ? true : sonuclar.length - yat < kmin ? false : null);
  });
  (g.kuponlar || []).forEach(k => gr.kupon.push(kombineSonuc((k.idler || []).map(id => harita[id]).filter(Boolean).map(m => secimSonucu(m, m.secim, v, true)))));
  return gr;
}
function canliGruplari(v) {
  const c = v.canli || {}; const th = Object.fromEntries((c.tahminler || []).map(t => [t.anahtar, t]));
  const gr = {banko: [], sistem: [], surpriz: [], kupon: [], diger: []};
  (c.tahminler || []).forEach(t => { const k = canliTur(t); if (k === "yuksek") gr.diger.push(sonucMu(t.sonuc)); else if (k !== "kupon") gr[k].push(sonucMu(t.sonuc)); });
  (c.canli_kuponlar || []).forEach(k => gr.kupon.push(kombineSonuc((k.bacaklar || []).map(a => th[a] ? sonucMu(th[a].sonuc) : null))));
  return gr;
}

// ---------- TAHMİNLER
function macKarti(m, v) {
  const anaMetin = m.secim_metin || m.secim;
  const anaSonuc = secimSonucu(m, m.secim, v, true);
  const skor = macSkoru(m, v);
  const oran = m.piyasa_oran || tahminiOran(m.ihtimal);
  const ek = (m.secenekler || []).filter(s => s.metin !== anaMetin);
  const fav = favoriMac(m);
  return `<div class="kart tikla" onclick="sayfaAc('mac',{gun:'${durum.gun}',id:'${m.id}'})">
    <div class="satir"><span class="kucuk ara">${fav ? "⭐ " : ""}${h(m.lig || "")} · ${saat(m.baslama)}</span>${rozetGuven(m.guven)}${anaSonuc !== null ? " " + rozetSonuc(anaSonuc, skor) : ""}</div>
    <div class="takim">${h(m.ev)} – ${h(m.dep)}</div>
    <div class="secim"><span class="m">${h(anaMetin)}</span>
      <span class="oran">${m.piyasa_oran ? "" : "≈"}${sayi(oran)}</span><span class="yuzde">${yz(m.ihtimal)}</span>${eylem(sabahObj(m, m.secim, m.ihtimal, oran, "banko"), true)}</div>
    ${cubuk(m.ihtimal)}
    ${kaynakOzetCipi(durum.gun, m)}
    <div class="kucuk" style="margin-top:6px">değerli ≥ <b style="color:var(--yazi)">${sayi(m.en_dusuk_oran)}</b>${ek.length ? ` · +${ek.length} seçenek` : ""}${ek.some(s => s.sistem) ? " · " + rozetTur("sistem") : ""}${ek.some(s => s.surpriz) ? " " + rozetTur("surpriz") : ""} · <span class="mavi">detay ›</span></div>
  </div>`;
}
const favoriMac = m => (durum.favori.takimlar || []).some(t => benzer(t, m.ev) >= 1 || benzer(t, m.dep) >= 1);
function filtrele(liste) {
  const f = durum.filtre;
  const favLig = durum.favori.ligler || [];
  let l = liste.filter(m => {
    if (f.ara && !(sade(m.ev).includes(sade(f.ara)) || sade(m.dep).includes(sade(f.ara)) || sade(m.lig || "").includes(sade(f.ara)))) return false;
    if (f.spor !== "hepsi" && (m.spor || "futbol") !== f.spor) return false;
    if (f.guven !== "hepsi" && m.guven !== f.guven) return false;
    if (f.lig !== "hepsi" && m.lig !== f.lig) return false;
    if (f.fav && favLig.length && !favLig.includes(m.lig_kodu) && !favoriMac(m)) return false;
    return true;
  });
  if (f.sira === "yuzde") l = l.slice().sort((a, b) => b.ihtimal - a.ihtimal);
  else l = l.slice().sort((a, b) => (a.baslama || "").localeCompare(b.baslama || ""));
  return l.sort((a, b) => favoriMac(b) - favoriMac(a));
}
function filtreSec(k, v) { durum.filtre[k] = v; ciz(); }
function aramaYaz(el) {
  durum.filtre.ara = el.value;
  clearTimeout(aramaYaz.z);
  aramaYaz.z = setTimeout(() => {
    const v = durum.veri[durum.gun]; if (!v) return;
    kayit = [];
    document.getElementById("liste").innerHTML = bugunListesi(v);
  }, 200);
}
function cip(k, v, ad) { return `<button class="cip${durum.filtre[k] === v ? " secili" : ""}" onclick="filtreSec('${k}','${v}')">${ad}</button>`; }
function cizBugun(v) {
  const g = v.gunluk, k = v.komut;
  if (!g && !(k && k.tum && k.tum.length)) {
    return `<div class="bos">📭 Bu gün için tahmin yok.<br><span class="kucuk">Bot her sabah 09:30 civarında günün seçimlerini hazırlar.</span></div>`;
  }
  const tum = tumMaclar(v);
  const ligler = [...new Set(tum.map(m => m.lig).filter(Boolean))].sort((a, b) => a.localeCompare(b, "tr"));
  const sporlar = [...new Set(tum.map(m => m.spor || "futbol"))];
  const SPOR = {futbol: "⚽ Futbol", basketbol: "🏀 Basketbol", hokey: "🏒 Hokey", tenis: "🎾 Tenis"};
  let html = g ? karneTablosu(sabahGruplari(v), "Sabah tahminleri karnesi") : "";
  html += `<div class="filtre">
    <input class="ara-kutu" type="search" placeholder="🔍 Takım ya da lig ara" value="${h(durum.filtre.ara)}" oninput="aramaYaz(this)">
    <div class="cipler">${cip("guven", "hepsi", "Hepsi")}${cip("guven", "GÜÇLÜ", "Güçlü")}${cip("guven", "ORTA", "Orta")}
      <span class="ayrac"></span>${cip("sira", "saat", "🕒 Saat")}${cip("sira", "yuzde", "% Yüzde")}
      ${sporlar.length > 1 ? `<span class="ayrac"></span>${cip("spor", "hepsi", "Tüm sporlar")}${sporlar.map(s => cip("spor", s, SPOR[s] || s)).join("")}` : ""}
      ${(durum.favori.ligler || []).length ? `<span class="ayrac"></span><button class="cip${durum.filtre.fav ? " secili" : ""}" onclick="filtreSec('fav',${!durum.filtre.fav})">⭐ Favori ligler</button>` : ""}</div>
    <select class="secici" onchange="filtreSec('lig',this.value)"><option value="hepsi">Tüm ligler</option>${ligler.map(l => `<option ${durum.filtre.lig === l ? "selected" : ""}>${h(l)}</option>`).join("")}</select>
  </div>`;
  html += `<div id="liste">${bugunListesi(v)}</div>`;
  return html;
}
function bugunListesi(v) {
  const g = v.gunluk || {}, k = v.komut;
  const harita = Object.fromEntries((g.tum || []).map(m => [m.id, m]));
  const secilen = filtrele((g.secilen || []).map(id => harita[id]).filter(Boolean));
  const diger = filtrele((g.tum || []).filter(m => !(g.secilen || []).includes(m.id)));
  let html = `<div class="ipucu"><b>＋</b> kendi kuponuna ekler · <b>☆</b> maçı Takip'e alır · karta dokun: maç detayı</div>`;
  html += `<h2>Günün seçimleri (${secilen.length})</h2>`;
  html += secilen.length ? secilen.map(m => macKarti(m, v)).join("") : `<div class="kart kucuk">Filtreye uyan seçim yok.</div>`;
  if (diger.length) html += `<details${durum.filtre.ara ? " open" : ""}><summary class="katla">▸ Analiz edilen diğer ${diger.length} maç</summary>${diger.map(m => macKarti(m, v)).join("")}</details>`;
  if (k && k.tum && k.tum.length) {
    const l = filtrele(k.tum);
    if (l.length) html += `<h2>Komutla istenen maçlar (${l.length})</h2>` + l.map(m => macKarti(m, v)).join("");
  }
  return html;
}

// ---------- KUPONLAR
function kuponKutusu(ad, guven, ayaklar, alt, sonuc, idler) {
  const toplamOran = ayaklar.reduce((x, a) => x * (a.oran || 1), 1);
  const hepsiTakipte = idler && idler.length && idler.every(i => takipVar(kayit[i].a));
  return `<div class="kupon">
    <div class="bas">
      <div class="guven"><span class="ad">${ad}</span>${sonuc || ""}<span class="y">${yz(guven)}</span></div>
      <div class="kucuk">Kupon güveni · toplam oran ≈ <b style="color:var(--yazi)">${sayi(toplamOran)}</b></div>
      <div class="gcubuk"><i style="width:${Math.max(2, (guven || 0) * 100)}%"></i></div>
    </div>
    ${ayaklar.map(a => `<div class="ayak">
      <div class="ust2"><span class="t">${h(a.baslik)}</span>${a.sonuc !== undefined ? rozetSonuc(a.sonuc) : ""}<span class="y">${yz(a.p)}</span></div>
      <div class="m">${h(a.metin)} <span class="kucuk">· oran ≈ <b style="color:var(--yazi)">${sayi(a.oran)}</b>${a.ek ? " · " + h(a.ek) : ""}</span></div>
      ${cubuk(a.p, true)}
    </div>`).join("")}
    <div class="alt"><span class="ara">${alt}</span></div>
    ${idler && idler.length ? `<div class="kupondug">
      <button class="btn kucukbtn ikincil" onclick='topluTakip(event,${JSON.stringify(idler)})'>${hepsiTakipte ? "★ Takipte" : "☆ Takip et"}</button>
      <button class="btn kucukbtn ikincil" onclick='kuponuKopyala(event,${JSON.stringify(idler)})'>＋ Kuponuma kopyala</button>
      <button class="btn kucukbtn ikincil" onclick="kuponPaylas(${JSON.stringify(idler)},${h(JSON.stringify(ad))})">↗ Paylaş</button></div>` : ""}
  </div>`;
}
function kuponSonucu(ayaklar) {
  const r = kombineSonuc(ayaklar.map(a => a.sonuc));
  return r === null ? "" : rozetSonuc(r) + " ";
}
function cizKupon(v) {
  let html = "";
  const g = v.gunluk;
  const harita = Object.fromEntries(((g && g.tum) || []).map(m => [m.id, m]));
  html += `<div class="kart tikla" onclick="sayfaAc('kuponlarim')"><div class="satir"><span class="ara"><b>🎟️ Kuponlarım</b> · ${durum.kuponlarim.length ? durum.kuponlarim.length + " kupon canlı takipte" : "oynadığın kuponun ekran görüntüsünü yükle"}</span><span class="mavi">aç ›</span></div></div>`;
  if (durum.kuponum.length) html += `<div class="kart tikla" onclick="sayfaAc('kuponum')"><div class="satir"><span class="ara"><b>🧾 Kuponum</b> · ${durum.kuponum.length} maç</span><span class="mavi">aç ›</span></div></div>`;
  if (g) html += karneTablosu(sabahGruplari(v), "Sabah karnesi");
  const sabah = (g && g.kuponlar) || [];
  if (sabah.length) {
    html += `<h2>Sabah kombineleri</h2>`;
    sabah.forEach(k => {
      const maclar = (k.idler || []).map(id => harita[id]).filter(Boolean);
      const idler = [];
      const ayaklar = maclar.map(m => {
        const o = m.piyasa_oran || tahminiOran(m.ihtimal);
        idler.push(kayit.push(sabahObj(m, m.secim, m.ihtimal, o, "kupon")) - 1);
        return {baslik: `${m.ev} – ${m.dep}`, metin: m.secim_metin || m.secim, p: m.ihtimal, oran: o, ek: saat(m.baslama), sonuc: secimSonucu(m, m.secim, v, true)};
      });
      html += kuponKutusu(kac(k.boyut || ayaklar.length) + " Kombine", k.ihtimal, ayaklar,
        `Değerli toplam oran ≥ <b style="color:var(--yazi)">${sayi(k.asgari_oran)}</b>`, kuponSonucu(ayaklar), idler);
    });
  }
  const sistem = (g && g.sistem_kuponlari) || [];
  if (sistem.length) {
    html += `<h2>Sistem kuponları</h2>`;
    sistem.forEach(k => {
      const idler = [];
      const ayaklar = (k.bacaklar || []).map(b => {
        const m = harita[b.id] || {id: b.id, ev: b.ev, dep: b.dep, baslama: b.baslama};
        idler.push(kayit.push(sabahObj(m, b.metin, b.p, b.oran, "sistem")) - 1);
        return {baslik: `${b.ev} – ${b.dep}`, metin: b.metin, p: b.p, oran: b.oran, ek: saat(b.baslama), sonuc: secimSonucu(m, b.metin, v)};
      });
      html += kuponKutusu(h(k.ad), k.p_kazanc, ayaklar, `${k.kolon} kolon · kazanç ${sayi(k.min_kat)}x – ${sayi(k.max_kat)}x`, "", idler)
        .replace("toplam oran ≈", "kombine oranı ≈");
    });
  }
  html += ortakKuponlar(durum.gun);
  const c = v.canli;
  const ck = (c && c.canli_kuponlar) || [];
  if (ck.length) {
    const th = Object.fromEntries(((c && c.tahminler) || []).map(t => [t.anahtar, t]));
    html += `<h2>Canlı kombineler</h2>`;
    ck.slice().reverse().forEach(k => {
      const idler = [];
      const ayaklar = (k.bacaklar || []).map(a => th[a]).filter(Boolean).map(t => {
        idler.push(kayit.push({...canliObj(t, v), tur: "kupon"}) - 1);
        return {baslik: `${t.ev} – ${t.dep}`, metin: t.metin, p: t.ihtimal, oran: tahminiOran(t.ihtimal), ek: `${t.dakika}' ${t.skor}`, sonuc: sonucMu(t.sonuc)};
      });
      html += kuponKutusu(kac(k.boyut || ayaklar.length) + " Canlı Kombine", k.ihtimal, ayaklar,
        `${saat(k.zaman)} · değerli oran ≥ <b style="color:var(--yazi)">${sayi(k.asgari_oran)}</b>`, kuponSonucu(ayaklar), idler);
    });
  }
  if (!sabah.length && !sistem.length && !ck.length && !ortakKuponlar(durum.gun)) html += `<div class="bos">🎟️ Bu gün için kupon yok.<br><span class="kucuk">Kombineler sabah seçimlerinden ve canlı tahminlerden kurulur. Kendi kuponunu kurmak için tahminlerin yanındaki ＋'ya dokun.</span></div>`;
  else html += `<div class="kucuk" style="padding:0 4px">📉 iddaa marjı her maçta katlanır: uzun vadede 2'li ≈ %77, 3'lü ≈ %68, 4'lü ≈ %60, 5'li ≈ %53 geri döner.</div>`;
  return html;
}

// ---------- CANLI
function cizCanli(v) {
  const c = v.canli;
  const t = ((c && c.tahminler) || []).slice().sort((a, b) => (b.zaman || "").localeCompare(a.zaman || ""));
  if (!t.length) return `<div class="bos">⚡ Bu gün henüz canlı tahmin yok.<br><span class="kucuk">Bot maçları takip ediyor; uygun an gelince tahmin düşer ve sana bildirim gelir.</span></div>`;
  let html = karneTablosu(canliGruplari(v), "Canlı tahminler karnesi");
  const simge = {gol: "⚽", kart: "🟨", korner: "🚩", iy: "⏱️", kg: "🥅", sonuc: "🏁"};
  html += `<h2>Canlı tahminler (${t.length})</h2>`;
  html += t.map(x => {
    const tur = canliTur(x);
    const o = tahminiOran(x.ihtimal);
    return `<div class="kart">
    <div class="satir"><span class="kucuk ara">${simge[x.kategori] || "⚡"} ${saat(x.zaman)} · ${x.dakika}' · ${h(x.skor)} iken</span>${rozetSonuc(sonucMu(x.sonuc), x.sonuc != null ? x.bitis_skor : null)}</div>
    <div class="takim">${h(x.ev)} – ${h(x.dep)}</div>
    <div class="secim"><span class="m">${h(x.metin)} ${rozetTur(tur === "sistem" || tur === "surpriz" || tur === "yuksek" ? tur : null)}</span>
      <span class="oran">≈${sayi(o)}</span><span class="yuzde">${yz(x.ihtimal)}</span>${eylem(canliObj(x, v), true)}</div>
    ${cubuk(x.ihtimal)}
  </div>`;
  }).join("");
  return html;
}

// ---------- TAKİP
async function takipYenile(sessiz) {
  const l = takipListe();
  if (!l.length) { if (durum.sekme === "takip") ciz(); return; }
  if (!sessiz) { durum.takipYukleniyor = true; ciz(); }
  const gunler = [...new Set(l.map(x => x.gun).filter(Boolean))];
  await Promise.all(gunler.map(g => gunYukle(g)));
  let degisti = false;
  const maclar = {};
  l.forEach(x => (maclar[x.mid] = maclar[x.mid] || []).push(x));
  await Promise.all(Object.values(maclar).map(async kalem => {
    const o = await macOlayi(kalem[0]);
    if (o && !kalem[0].eid) { kalem.forEach(x => x.eid = o.id); degisti = true; }
  }));
  if (degisti) takipKaydet(l);
  durum.takipSon = new Date();
  durum.takipYukleniyor = false;
  widgetGonder();
  if (durum.sekme === "takip" && !durum.sayfalar.length) ciz();
}
function karsilastir(ad, a, b, yuzde, ea, eb) {
  const t = (a + b) || 1;
  return `<div class="ist"><span class="sa">${yuzde ? Math.round(a) + "%" : a}${ea || ""}</span>
    <div class="orta"><div class="ad">${ad}</div><div class="ikiz"><i style="width:${a / t * 100}%"></i><b style="width:${b / t * 100}%"></b></div></div>
    <span class="sa">${yuzde ? Math.round(b) + "%" : b}${eb || ""}</span></div>`;
}
function skorKarti(it, s, icerik) {
  let ust;
  if (!s) ust = `<span class="durumr r-bekle">${it.ekod ? (durum.takipYukleniyor ? "yükleniyor…" : "canlı veri bulunamadı") : "bu lig için canlı veri yok"}</span>`;
  else if (s.durum === "in") ust = `<span class="durumr canli"><i></i>CANLI ${h(s.ad === "STATUS_HALFTIME" ? "Devre arası" : s.dk)}</span>`;
  else if (s.durum === "pre") ust = `<span class="durumr r-bekle">${saat(it.bas)} başlıyor</span>`;
  else ust = `<span class="durumr bitti">Bitti</span>`;
  const olayListe = s ? s.olaylar.filter(d => /Goal|Red Card|Penalty/i.test((d.type && d.type.text) || "")).map(d => {
    const ev_ = d.team && d.team.id === s.evId;
    const tip = /Red/i.test(d.type.text) ? "🟥" : "⚽";
    const kim = (d.athletesInvolved && d.athletesInvolved[0] && d.athletesInvolved[0].shortName) || "";
    return `<div class="olay ${ev_ ? "sol" : "sag"}">${ev_ ? `${tip} ${h(d.clock && d.clock.displayValue)} ${h(kim)}` : `${h(kim)} ${h(d.clock && d.clock.displayValue)} ${tip}`}</div>`;
  }).join("") : "";
  return `<div class="tkart${s && s.durum === "in" ? " canli" : ""}">
    <div class="satir"><span class="kucuk ara">${h(it.ligAd || "")}${it.bas ? " · " + saat(it.bas) : ""}</span>${ust}</div>
    <div class="skor">
      <div class="tk">${h(it.ev)}</div>
      <div class="sk">${s && s.durum !== "pre" ? `${s.ev} - ${s.dep}` : "vs"}${s && s.iy && s.durum !== "pre" && (s.periyot >= 2 || s.durum === "post") ? `<small>İY ${s.iy[0]}-${s.iy[1]}</small>` : ""}</div>
      <div class="tk sagt">${h(it.dep)}</div>
    </div>
    ${olayListe ? `<div class="olaylar">${olayListe}</div>` : ""}
    ${s && s.durum !== "pre" ? zamanCizelgesi(s) : ""}
    ${s && s.durum !== "pre" ? `<div class="istler">
      ${karsilastir("Şut (isabetli)", s.sut[0], s.sut[1], false, ` (${s.isabet[0]})`, ` (${s.isabet[1]})`)}
      ${karsilastir("Korner", s.korner[0], s.korner[1])}
      ${karsilastir("Kart" + (s.kirmizi[0] + s.kirmizi[1] ? " (🟥 " + (s.kirmizi[0] + s.kirmizi[1]) + ")" : ""), s.kart[0], s.kart[1])}
      ${s.top[0] + s.top[1] ? karsilastir("Topla oynama", s.top[0], s.top[1], true) : ""}
    </div>` : ""}
    ${icerik || ""}
  </div>`;
}
function cizTakip() {
  const l = takipListe();
  if (!l.length) return `<div class="bos">⭐ Takip listen boş.<br><br><span class="kucuk">Oynadığın tahminin yanındaki <b>☆</b> işaretine dokun (Tahminler, Canlı ya da Kuponlar sekmesinde). Seçtiğin maçlar burada canlı skor, dakika, şut, korner ve kartlarla anlık güncellenir; gol ve maç sonunda bildirim gelir.</span></div>`;
  const maclar = {};
  l.forEach(x => (maclar[x.mid] = maclar[x.mid] || []).push(x));
  const sira = Object.values(maclar).sort((a, b) => {
    const r = o => !o ? 2 : o.status.type.state === "in" ? 0 : o.status.type.state === "pre" ? 1 : 3;
    return r(durum.olay[a[0].mid]) - r(durum.olay[b[0].mid]) || (a[0].bas || "").localeCompare(b[0].bas || "");
  });
  const tumSonuc = [];
  const govde = sira.map(kalem => {
    const it = kalem[0];
    const o = durum.olay[it.mid];
    const s = o ? olaySayilari(o) : null;
    const secimler = kalem.map(x => {
      const d = canliDurum(x, s); tumSonuc.push(d.sonuc);
      const sinif = d.sonuc === true ? "tuttu" : d.sonuc === false ? "yatti" : "";
      return `<div class="tsecim ${sinif}">
        <div class="ara"><div class="sm">${h(x.metin)} ${rozetTur(x.tur === "diger" ? null : x.tur)}</div>
          <div class="kucuk">${yz(x.p)} · oran ≈ ${sayi(x.oran)}${x.kaynak === "canli" && x.dakika != null ? ` · ${x.dakika}' (${h(x.skor)}) verildi` : ""}${d.not ? " · " + h(d.not) : ""}</div></div>
        ${d.sonuc === true ? `<span class="rozet r-tuttu">✓ TUTTU</span>` : d.sonuc === false ? `<span class="rozet r-yatti">✗ YATTI</span>` : `<span class="rozet r-bekle">⏳</span>`}
        <button class="sil" onclick="takipSil(${kayit.push(x) - 1})" aria-label="Takipten çıkar">✕</button></div>`;
    }).join("");
    return skorKarti(it, s, `<div class="tsecimler">${secimler}</div>`);
  }).join("");
  const t = tumSonuc.filter(x => x === true).length, y = tumSonuc.filter(x => x === false).length;
  return `<div class="ozet">
      <div><b>${l.length}</b><span>seçim</span></div>
      <div><b style="color:var(--yesil)">${t}</b><span>tuttu</span></div>
      <div><b style="color:var(--kirmizi)">${y}</b><span>yattı</span></div>
      <div><b>${l.length - t - y}</b><span>bekliyor</span></div></div>
    <div class="satir kucuk" style="margin:6px 4px 4px"><span class="ara">${durum.takipSon ? "Güncellendi " + durum.takipSon.toLocaleTimeString("tr-TR") + " · 20 sn'de bir yenilenir" : ""}</span>
      <button class="btn ikincil kucukbtn" onclick="bitenleriTemizle()">Bitenleri temizle</button></div>` + govde;
}
function takipSil(i) {
  const a = kayit[i] && kayit[i].a;
  takipKaydet(takipListe().filter(x => x.a !== a));
  tost("Takipten çıkarıldı"); ciz();
}
function bitenleriTemizle() {
  const l = takipListe().filter(x => {
    const o = durum.olay[x.mid];
    const eski = x.bas && Date.now() - Date.parse(x.bas) > 6 * 3600e3;
    return !(o && o.status.type.state === "post") && !eski;
  });
  takipKaydet(l); ciz();
}

// ---------- MENÜ
const MENU = [
  ["Kuponlar", [["kuponlarim", "🎟️", "Kuponlarım", "Ekran görüntüsünden ekle, canlı takip ve tutma olasılığı"], ["makine", "🎰", "Kupon makinesi", "Ölçütlerini seç, sana uygun kombineyi kursun"]]],
  ["Oyun", [["kuponum", "🧾", "Kuponum", "Kendi kombineni kur, güven ve değerini gör"], ["defter", "📒", "Oynadıklarım", "Oynadığın kuponlar, kâr/zarar ve kasa"],
    ["performans", "📊", "Performans", "Botun geçmiş isabeti, ROI ve kalibrasyon"], ["kaynakkarne", "🏅", "Kaynak karnesi", "Model, siteler, videolar: kim ne kadar tuttu?"], ["deger", "💰", "Değer hesapla", "iddaa oranı + bot yüzdesi → değerli mi?"]]],
  ["Kişisel", [["favoriler", "⭐", "Favori lig ve takımlar", "Sadece sevdiğin ligler, favori takım bildirimi"],
    ["bildirimler", "🔔", "Bildirimler", "Hangi bildirimler gelsin"], ["alarmlar", "⏰", "Alarmlar", "Yalnızca yüksek yüzdeli canlı tahminler, favori ligler"], ["gorunum", "🎨", "Görünüm", "Açık/koyu tema, yazı boyutu"]]],
  ["Güvenlik", [["sorumlu", "🛡️", "Sorumlu oyun", "Limitler, mola hatırlatıcı, kendini dışlama"]]],
  ["Uygulama", [["geribildirim", "✉️", "Geri bildirim", "Hata bildir, öneri gönder"], ["hakkinda", "ℹ️", "Hakkında", "Model, veri kaynakları, sürüm"],
    ["gizlilik", "🔒", "Gizlilik politikası", ""], ["sartlar", "📄", "Kullanım şartları", ""]]]
];
function cizMenu() {
  const net = defterOzeti().net;
  return MENU.map(([baslik, l]) => `<h2>${baslik}</h2><div class="kart menu">${l.map(([ad, i, b, a]) =>
    `<button class="menusatir" onclick="sayfaAc('${ad}')"><span class="mi">${i}</span><span class="ara"><b>${b}</b>${a ? `<small>${a}</small>` : ""}</span>
      ${ad === "kuponum" && durum.kuponum.length ? `<span class="rozet r-guclu">${durum.kuponum.length}</span>` : ""}${ad === "kuponlarim" && durum.kuponlarim.length ? `<span class="rozet r-guclu">${durum.kuponlarim.length}</span>` : ""}
      ${ad === "defter" && durum.defter.length ? `<span class="kucuk" style="color:${net >= 0 ? "var(--yesil)" : "var(--kirmizi)"}">${isaretliTl(net)}</span>` : ""}<span class="ok">›</span></button>`).join("")}</div>`).join("");
}

// maç zaman çizelgesi: goller ve kartlar dakikasına göre, ev sahibi üstte
function zamanCizelgesi(s) {
  const G = 340, Y = 54, orta = 27;
  const dk = d => { const t = (d.clock && d.clock.displayValue) || ""; const r = t.match(/(\d+)(?:'\+(\d+))?/); return r ? Math.min(95, +r[1]) : null; };
  const x = m => 8 + m / 95 * (G - 16);
  let simdi = parseInt(String(s.dk)) || (s.durum === "post" ? 95 : 0); if (s.ad === "STATUS_HALFTIME") simdi = 45;
  const isaret = s.olaylar.map(d => {
    const m = dk(d); if (m == null) return "";
    const tip = (d.type && d.type.text) || ""; const ev_ = d.team && d.team.id === s.evId;
    const y = ev_ ? 10 : Y - 10;
    if (/Goal|Penalty - Scored/i.test(tip)) return `<circle cx="${x(m)}" cy="${y}" r="6" fill="var(--yesil)"/><text x="${x(m)}" y="${y + 3.5}" text-anchor="middle" class="gd" fill="#052e16" style="font-size:8px">⚽</text>`;
    if (/Red/i.test(tip)) return `<rect x="${x(m) - 3}" y="${y - 5}" width="6" height="9" rx="1" fill="var(--kirmizi)"/>`;
    if (/Yellow/i.test(tip)) return `<rect x="${x(m) - 3}" y="${y - 5}" width="6" height="9" rx="1" fill="#FACC15"/>`;
    return "";
  }).join("");
  return `<svg viewBox="0 0 ${G} ${Y}" class="grafik zaman" role="img" aria-label="Maç zaman çizelgesi">
    <line x1="8" x2="${G - 8}" y1="${orta}" y2="${orta}" stroke="var(--cizgi)" stroke-width="4" stroke-linecap="round"/>
    <line x1="8" x2="${x(simdi)}" y1="${orta}" y2="${orta}" stroke="var(--yesil)" stroke-width="4" stroke-linecap="round" opacity=".6"/>
    <line x1="${x(45)}" x2="${x(45)}" y1="${orta - 6}" y2="${orta + 6}" stroke="var(--soluk)"/>
    <text x="${x(45)}" y="${orta + 16}" text-anchor="middle" class="gy">İY</text>${isaret}</svg>`;
}
