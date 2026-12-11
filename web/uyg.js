'use strict';
/* Duruş Kamera arayüzü: tek sayfa, veriler /api/... adreslerinden gelir. */

const S = { durum: null, katalog: null, gun: 1, tarih: '', kamera: '', vardiya: '', etiketsiz: false, cizim: null, alindi: 0, plan: null };
const $ = (s, k = document) => k.querySelector(s);
const h = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const AYLAR = ['Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara'];

async function api(yol, govde) {
  const r = await fetch(yol, govde ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(govde) } : {});
  const j = await r.json().catch(() => ({ hata: 'Yanıt okunamadı.' }));
  if (!r.ok || j.hata) throw new Error(j.hata || 'İstek başarısız.');
  return j;
}
function tarih(iso, saniye) {
  if (!iso) return '–';
  const [g, s] = iso.split('T');
  const [, a, d] = g.split('-');
  return (yerelGun() === g ? 'Bugün' : `${+d} ${AYLAR[+a - 1]}`) + ' ' + (s || '').slice(0, saniye ? 8 : 5);
}
function yerelGun(d = new Date()) { return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; }
function sure(sn) {
  sn = Math.round(sn || 0);
  if (sn < 60) return `${sn} sn`;
  if (sn < 3600) return `${Math.floor(sn / 60)} dk${sn % 60 ? ' ' + (sn % 60) + ' sn' : ''}`;
  return `${Math.floor(sn / 3600)} sa ${Math.floor(sn % 3600 / 60)} dk`;
}
function sayac(sn) {  // Kontrol Odası: 01:23:45
  sn = Math.max(0, Math.round(sn || 0));
  const p = n => String(n).padStart(2, '0');
  return `${p(Math.floor(sn / 3600))}:${p(Math.floor(sn % 3600 / 60))}:${p(sn % 60)}`;
}
const yuzde = x => x == null ? '–' : `%${(100 * x).toFixed(1).replace('.', ',')}`;
function bildir(metin) {
  const e = document.createElement('div');
  e.className = 'bildirim'; e.textContent = metin; document.body.appendChild(e);
  setTimeout(() => e.remove(), 4200);
}
const dAd = d => S.katalog?.durumlar?.[d]?.ad || d || '–';
const dRenk = d => S.katalog?.durumlar?.[d]?.renk || '#5b6270';
const dRozet = d => `<span class="rozet" style="background:${dRenk(d)};color:#111">${h(dAd(d))}</span>`;
const ipucu = n => S.katalog?.ipuclari?.[n] || n || '';
const ikon = d => `<svg viewBox="0 0 24 24">${d}</svg>`;
const IKON = {
  kontrol: ikon('<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="5" rx="2"/><rect x="13" y="11" width="8" height="10" rx="2"/><rect x="3" y="14" width="8" height="7" rx="2"/>'),
  durus: ikon('<circle cx="12" cy="12" r="9"/><path d="M10 9v6M14 9v6"/>'),
  rapor: ikon('<path d="M4 20V10M10 20V4M16 20v-7M21 20H3"/>'),
  vardiya: ikon('<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M8 3v4M16 3v4"/>'),
  yardim: ikon('<circle cx="12" cy="12" r="9"/><path d="M9.3 9.3a2.8 2.8 0 115 1.7c-.9 1-2.3 1.4-2.3 3"/><path d="M12 17.2v.1"/>'),
  ayar: ikon('<circle cx="12" cy="12" r="3"/><path d="M12 3v2.5M12 18.5V21M3 12h2.5M18.5 12H21M5.6 5.6l1.8 1.8M16.6 16.6l1.8 1.8M5.6 18.4l1.8-1.8M16.6 7.4l1.8-1.8"/>'),
};
const SAYFALAR = [['', 'kontrol', 'Kontrol'], ['duruslar', 'durus', 'Duruşlar'], ['raporlar', 'rapor', 'Raporlar'], ['vardiya', 'vardiya', 'Vardiya']];
const MARKA = '<svg viewBox="0 0 32 32" width="26" height="26"><rect x="11" y="3" width="10" height="22" rx="3" fill="#262b33"/><circle cx="16" cy="8" r="3" fill="#e5484d"/><circle cx="16" cy="14" r="3" fill="#f5b301"/><circle cx="16" cy="20" r="3" fill="#2fbf71"/><rect x="15" y="25" width="2" height="4" fill="#565d69"/></svg>';

function rayCiz() {
  const yol = konum().yol;
  const etiketsiz = (S.durum?.kameralar || []).reduce((t, k) => t + (k.bugun?.etiketsiz || 0), 0);
  const calisan = S.durum?.is?.durum === 'calisiyor' || Object.values(S.durum?.izlemeler || {}).some(i => i.hal === 'izleniyor');
  $('#ray').innerHTML = `<div class="marka" title="Duruş Kamera">${MARKA}</div>`
    + SAYFALAR.map(([y, i, ad]) => `<a href="#/${y}" class="${yol === y ? 'secili' : ''}">${IKON[i]}${ad}${y === 'duruslar' && etiketsiz ? `<span class="rozet" title="Bugün nedeni girilmemiş duruş">${etiketsiz > 99 ? '99+' : etiketsiz}</span>` : ''}</a>`).join('')
    + `<div class="bosluk"></div><a href="#" data-is="rehber" title="Tanıtım turu">${IKON.yardim}Tur</a><a href="#/ayarlar" class="${yol === 'ayarlar' || yol.startsWith('kamera') ? 'secili' : ''}">${IKON.ayar}Ayarlar${calisan ? '<span class="rozet">•</span>' : ''}</a>`;
}
function konum() {
  const ham = location.hash.replace(/^#\/?/, '');
  const [yol, sorgu] = ham.split('?');
  return { yol: yol || '', q: Object.fromEntries(new URLSearchParams(sorgu || '')) };
}
function git(yol, q) { const s = new URLSearchParams(q || {}).toString(); location.hash = '#/' + yol + (s ? '?' + s : ''); }
const donemSec = () => `<select class="cip" data-degis="donem" title="Dönem">${[[1, 'Bugün'], [7, 'Son 7 gün'], [30, 'Son 30 gün'], [90, 'Son 90 gün']].map(([g, a]) => `<option value="${g}" ${!S.tarih && S.gun === g ? 'selected' : ''}>${a}</option>`).join('')}${S.tarih ? '<option selected>Tek gün</option>' : ''}</select><input type="date" class="cip" data-degis="tarih" value="${S.tarih || ''}" max="${yerelGun()}" title="Tek gün">`;
const kameraSec = () => `<select class="cip" data-degis="kamera" title="Makine"><option value="">Bütün makineler</option>${(S.durum?.kameralar || []).map(k => `<option value="${h(k.kod)}" ${S.kamera === k.kod ? 'selected' : ''}>${h(k.ad)}</option>`).join('')}</select>`;
const ust = (baslik, alt, sag = '') => `<div class="ust"><h1>${h(baslik)}<small>${alt}</small></h1>${sag}</div>`;
const sorgu = (ek = {}) => new URLSearchParams(Object.fromEntries(Object.entries({ ...(S.tarih ? { bas: S.tarih, bit: S.tarih } : { gun: S.gun }), kamera: S.kamera, vardiya: S.vardiya, ...ek }).filter(([, v]) => v !== '' && v != null && v !== false))).toString();
const kameraAdi = kod => (S.durum?.kameralar || []).find(k => k.kod === kod)?.ad || kod;

/* ------------------------------------------------------------ Kontrol Odası */
function izlemeHali(k) {
  const is = S.durum?.is, iz = S.durum?.izlemeler?.[k.kod];
  if (iz?.hal === 'izleniyor') return ['yesil', 'canlı'];
  if (is?.durum === 'calisiyor' && is.kod === k.kod && is.tur !== 'test') return ['yesil', 'analiz'];
  if (iz?.hal === 'sifre') return ['sari', 'şifre bekleniyor'];
  if (iz?.hal === 'mudahale' || iz?.hal === 'hata') return ['kirmizi', 'izleme hatası'];
  if (iz?.istenen) return ['gri', 'bekliyor'];
  return ['gri', 'izlenmiyor'];
}
function karo(k) {
  const durum = k.durum || 'BILINMIYOR', kare = k.son_kare || k.ayar_karesi, b = k.bugun || {};
  const gecen = k.acik && k.sure_sn != null ? k.sure_sn + (Date.now() - S.alindi) / 1000 : k.sure_sn;
  const [ir, ia] = izlemeHali(k);
  return `<div class="karo ${durum === 'ARIZA' ? 'ariza' : ''}" style="--renk:${dRenk(durum)}" data-is="karo-ac" data-kod="${h(k.kod)}" data-karo="${h(k.kod)}">
    <div class="ust-s"><span class="ad" title="${h(k.ad)}">${h(k.ad)}</span><span class="hal">${h(dAd(durum))}</span></div>
    <div class="buyuk"><b data-sayac="${h(k.kod)}">${gecen != null ? sayac(gecen) : '--:--:--'}</b><span class="ipucu" title="Motorun ipucu">${h(k.neden || '')}</span></div>
    <div class="resim">${kare ? `<img src="${h(kare)}" alt="" loading="lazy">` : '<div class="bos">görüntü yok</div>'}
      <div class="rozetler"><span class="rozet ${ir}">${ia}</span>${k.ornek ? '<span class="rozet gri">örnek</span>' : ''}</div></div>
    <div class="alt"><span title="Bugünkü kullanılabilirlik (ölçülen)">KULL.</span><span class="yuzde">${yuzde(b.kullanilabilirlik)}</span>
      <span class="mini"><i style="width:${Math.round(100 * (b.kullanilabilirlik || 0))}%"></i></span>
      <span title="Bugünkü duruş sayısı · nedeni girilmemiş">${b.durus_sayisi || 0} duruş${b.etiketsiz ? ` · <span style="color:var(--vurgu)">${b.etiketsiz} etiketsiz</span>` : ''}</span></div></div>`;
}
function sayaclariYenile() {
  for (const k of S.durum?.kameralar || []) {
    const e = document.querySelector(`[data-sayac="${CSS.escape(k.kod)}"]`);
    if (e && k.acik && k.sure_sn != null) e.textContent = sayac(k.sure_sn + (Date.now() - S.alindi) / 1000);
  }
}
function karolariYenile() {
  const z = $('#karolar');
  if (z) z.innerHTML = (S.durum.kameralar || []).map(karo).join('');
}
async function sayfaKontrol() {
  const ks = S.durum.kameralar || [];
  const say = {};
  ks.forEach(k => { say[k.durum || 'BILINMIYOR'] = (say[k.durum || 'BILINMIYOR'] || 0) + 1; });
  const lejant = Object.keys(S.katalog.durumlar).filter(d => say[d]).map(d => `<span><i class="nokta" style="--renk:${dRenk(d)}"></i>${h(dAd(d))} <b>${say[d]}</b></span>`).join('');
  $('#sayfa').innerHTML = ust('Kontrol Odası', `${h(S.durum.genel.tesis)} · ${ks.length} makine`, `<div class="lejant">${lejant}</div>`) + modelUyarisi()
    + (ks.length ? `<div class="karolar" id="karolar">${ks.map(karo).join('')}</div>` : bosDurum());
}

/* ------------------------------------------------------------ AugeLab Studio kurulum sihirbazı
   Adım adım: Studio'yu kur → AugeLab hesabı → lisans kodu → hazır. Studio penceresi hiç açılmaz:
   Duruş Kamera Studio'yu arayüzsüz kullanır (lisans kodu da Studio'nun kendi komutuyla arayüzsüz kaydedilir).
   Kurulum sürerken AugeLab hesap sayfası pencerenin içinde açılır (hesabı olmayan o sırada üye olur). Var olan hesapla
   girişi çerçevede yapmaz: Google/Microsoft girişi çerçevede çalışmaz, lisans kodu ayrı bir pencerede alınır. */
const SH = { kapatildi: false, cevrimdisi: 0, hesapVar: false, zamanlayici: null, kod: '', hata: '', otoDeneme: false };
try { SH.hesapVar = localStorage.getItem('durus-augelab-hesap') === '1'; } catch (x) { /* depolama kapalı */ }
const SH_KURULUM = ['indiriliyor', 'vc', 'kuruluyor', 'pencere'];
const shMb = b => (b / 1048576).toFixed(1).replace('.', ',');
function shHesapUrl() { return S.durum?.hesap_url || 'https://account.augelab.com/'; }
function shDeniyor(d) { return d?.is?.tur === 'studio-dene' && d?.is?.durum === 'calisiyor'; }
function shAdim(d) {
  const k = d?.studio_kurulum || {};
  const kuruluyor = (d?.is?.tur === 'studio-kurulum' && d?.is?.durum === 'calisiyor') || SH_KURULUM.includes(k.asama);
  if (!d?.studio_kurulu || kuruluyor) return 0;
  if (d?.studio?.bagli && !shDeniyor(d)) return 3;
  if (!SH.hesapVar && !d?.studio?.lisans_kaydedildi && !shDeniyor(d)) return 1;
  return 2;
}
function shHesap(adim, d) {
  const k = d?.studio_kurulum || {};
  const goster = !SH.hesapVar && (adim === 1 || (adim === 0 && SH_KURULUM.includes(k.asama)));
  $('#sh-hesap').hidden = !goster;
  $('#sihirbaz').classList.toggle('genis', goster);
  if (!goster) return;
  const url = shHesapUrl() + '?p=signup';
  const cerceve = $('#sh-iframe');
  if (cerceve.dataset.url !== url) {
    cerceve.src = url; cerceve.dataset.url = url;
    $('#sh-cerceve').classList.remove('tam'); $('#sh-ust').textContent = 'Sayfanın üstünü göster';
    $('#sh-kaydir').classList.remove('gitti');
  }
  $('#sh-hesap-bag').href = url;
  $('#sh-hesap-yazi').innerHTML = adim === 0
    ? '<b>AugeLab hesabınız yoksa kurulum sürerken burada oluşturun.</b> Lisans kodu için gerekli.'
    : '<b>AugeLab hesabınızı burada oluşturun</b> (e-postanıza gelen bağlantıyla onaylayın). Hesabınız varsa “Hesabım var”a basın.';
}
function shSonDeneme(d) {
  // Son "Studio'yu dene" işi hatayla bittiyse nedeni (lisans yok, kurulum bozuk...).
  const is = d?.is;
  if (is?.tur !== 'studio-dene' || is.durum === 'calisiyor' || d?.studio?.bagli) return '';
  return is.durum === 'hata' ? (is.satirlar || []).slice(-1)[0] || 'Lisans bulunamadı.' : '';
}
function shCiz() {
  const d = S.durum;
  if (!d || !$('#sihirbaz').open) return;
  const k = d.studio_kurulum || {};
  const adim = shAdim(d);
  document.querySelectorAll('#sihirbaz .sh-adimlar li').forEach((li, i) => { li.className = i < adim ? 'bitti' : i === adim ? 'su' : ''; });
  let govde = '', eylem = '';
  if (adim === 0 && SH_KURULUM.includes(k.asama)) {
    // "Studio'yu kur" adımının alt adımları, bittikçe işaretlenir.
    const sira = { indiriliyor: 0, vc: 1, kuruluyor: 2, pencere: 2 }[k.asama];
    const yuzde = k.toplam ? Math.round(100 * k.indirilen / k.toplam) : 0;
    const indirme = k.toplam ? `<div class="sh-cubuk"><i style="width:${yuzde}%"></i></div><div class="sh-bekle">${h(k.ne)} · ${shMb(k.indirilen)} / ${shMb(k.toplam)} MB · %${yuzde}</div>` : '';
    const sure = `${Math.floor((k.gecen || 0) / 60)}:${String((k.gecen || 0) % 60).padStart(2, '0')}`;
    const satir = (i, yazi, ek = '') => `<li style="list-style:none;margin-left:-20px">${i < sira ? '✓' : i === sira ? '▶' : '○'} ${i === sira ? `<b>${yazi}</b>` : yazi}${i === sira ? ek : ''}</li>`;
    govde = `<h2>AugeLab Studio kuruluyor</h2><ol class="yap">
      ${satir(0, 'AugeLab kurulum dosyasını indir', k.asama === 'indiriliyor' ? indirme : '')}
      ${satir(1, 'Visual C++ bileşenini kur (Microsoft)', k.asama === 'vc' ? (indirme || '<div class="sh-bekle"><span class="sh-don"></span>Kuruluyor. Windows izin sorarsa <b>Evet</b> deyin.</div>') : '')}
      ${satir(2, k.asama === 'pencere' ? 'AugeLab Studio’yu kurulum penceresinde kur' : 'AugeLab Studio’yu kur (birkaç dakika sürer)',
        `<div class="sh-bekle"><span class="sh-don"></span>${k.asama === 'pencere' ? 'Kurulum penceresindeki adımları tamamlayın. ' : ''}${sure}</div>`)}
    </ol>`;
  } else if (adim === 0) {
    govde = `<h2>AugeLab Studio kurulu değil</h2><p>Duruş Kamera görüntüleri bu bilgisayardaki <b>AugeLab Studio</b> ile analiz eder; görüntüler internete gönderilmez. Studio arka planda çalışır, penceresi açılmaz.</p>
      <p>Duruş Kamera, AugeLab Studio’yu AugeLab’den indirip bu bilgisayara kuracak; Visual C++ bileşeni eksikse onu da Microsoft’tan kurar.</p>
      ${k.asama === 'hata' && k.hata ? `<p class="hata">${h(k.hata)}</p>` : ''}`;
    eylem = `<button class="dug ana" data-is="studio-kurulum" data-tur="kur"${d.is?.durum === 'calisiyor' ? ' disabled' : ''}>${k.asama === 'hata' ? 'Tekrar dene' : 'İndir ve kur'} →</button>`;
  } else if (adim === 1) {
    govde = '<h2>AugeLab hesabı</h2><p>AugeLab Studio kuruldu. Duruş Kamera için arayüzsüz kullanıma izin veren etkin bir AugeLab Studio lisansı gerekir; lisans kodu AugeLab hesabınızda görünür.</p>';
    eylem = '<button class="dug ana" id="sh-hesap-tamam" type="button">Hesabım hazır →</button>';
  } else if (adim === 2) {
    const deniyor = shDeniyor(d);
    const hata = SH.hata || shSonDeneme(d);
    govde = `<h2>Lisans kodu</h2>
      <ol class="yap">
        <li>AugeLab hesabınıza giriş yapın (Google, Microsoft ya da e-posta) ve lisans kodunu kopyalayın.
          <div style="margin-top:8px"><button class="dug" data-is="hesap-ac">Lisans kodumu al ↗</button></div></li>
        <li>Kodu buraya yapıştırın. Duruş Kamera kodu yalnızca AugeLab Studio’ya verir; saklamaz.
          <div class="sh-kod"><input id="sh-kod" autocomplete="off" spellcheck="false" placeholder="Lisans kodu" value="${h(SH.kod)}"${deniyor ? ' disabled' : ''}></div></li>
      </ol>
      ${deniyor ? '<div class="sh-bekle"><span class="sh-don"></span>Lisans kontrol ediliyor…</div>' : ''}
      ${hata ? `<p class="hata">${h(hata)}</p>` : ''}
      ${d.studio?.lisans_kaydedildi || deniyor ? '' : '<p class="soluk" style="font-size:13px">Studio bu bilgisayarda zaten etkinse kod girmeden <a href="#" id="sh-dene">lisansı kontrol edin</a>.</p>'}`;
    eylem = `<button class="dug ana" id="sh-kaydet" type="button"${deniyor ? ' disabled' : ''}>Kaydet →</button>`;
  } else {
    govde = `<h2>Hazır</h2><p>AugeLab Studio ${h(d.studio?.surum || '')} arka planda çalışmaya hazır; penceresi açılmaz. Kameralarınızı ekleyip analizi başlatabilir ya da Ayarlar’dan örnek analizi çalıştırabilirsiniz.</p>`;
    eylem = '<button class="dug ana" data-is="sihirbaz-kapat">Bitir</button>';
  }
  const odak = document.activeElement?.id === 'sh-kod';
  $('#sh-govde').innerHTML = govde; $('#sh-eylem').innerHTML = eylem;
  const model = modelIndirme(d);  // Studio adımlarından bağımsız: algılama modeli indirmesi
  $('#sh-model').hidden = !model; $('#sh-model').innerHTML = model;
  if (adim === 2) {
    const girdi = $('#sh-kod');
    girdi.oninput = () => { SH.kod = girdi.value; SH.hata = ''; };
    girdi.onkeydown = e => { if (e.key === 'Enter') $('#sh-kaydet').click(); };
    if (odak) { girdi.focus(); girdi.setSelectionRange(girdi.value.length, girdi.value.length); }
    $('#sh-kaydet').onclick = shKaydet;
    const dene = $('#sh-dene');
    if (dene) dene.onclick = async e => { e.preventDefault(); SH.hata = ''; try { await api('/api/studio/dene', {}); } catch (x) { SH.hata = x.message; } await durumAl(); };
  }
  if (adim === 1) $('#sh-hesap-tamam').onclick = () => $('#sh-hesabim-var').click();
  // Lisans kodu kurulum dosyasında girildiyse Studio bir kez kendiliğinden denenir (pencere açılmaz).
  if (adim === 2 && d.studio?.lisans_kaydedildi && d.studio?.hazir !== true && !shDeniyor(d) && !SH.otoDeneme && d.is?.durum !== 'calisiyor' && !d.model_indirme?.eksik) {
    SH.otoDeneme = true;
    api('/api/studio/dene', {}).then(durumAl).catch(x => { SH.hata = x.message; shCiz(); });
  }
  shHesap(adim, d);
  $('#sh-sonra').style.visibility = adim === 3 ? 'hidden' : 'visible';
}
async function shKaydet() {
  const kod = (SH.kod || '').trim();
  if (!kod) { SH.hata = 'Lisans kodunu yapıştırın.'; shCiz(); return; }
  SH.hata = '';
  $('#sh-kaydet').disabled = true;
  try {
    await api('/api/studio/lisans', { kod });
    SH.kod = '';  // kod sayfada da tutulmaz
  } catch (x) {
    SH.hata = x.message;
  }
  await durumAl();
}
function sihirbazAc() {
  SH.kapatildi = false;
  if (!$('#sihirbaz').open) $('#sihirbaz').showModal();
  shCiz();
  clearInterval(SH.zamanlayici);
  SH.zamanlayici = setInterval(async () => { try { await durumAl(); } catch (x) { /* program kapanmış olabilir */ } }, 1500);
}
function sihirbazKapat() { $('#sihirbaz').close(); clearInterval(SH.zamanlayici); }
function sihirbazIzle() {
  // Studio hazır değilse (kurulu değil, lisans girilmedi, deneme geçmedi) sihirbaz kendiliğinden açılır (tanıtım turu açıkken beklenir).
  const bagli = !!S.durum?.studio?.bagli;
  SH.cevrimdisi = bagli ? 0 : SH.cevrimdisi + 1;
  if (!bagli && SH.cevrimdisi >= 2 && !SH.kapatildi && !$('#sihirbaz').open && !document.getElementById('rehber')) sihirbazAc();
  shCiz();
}
$('#sh-sonra').onclick = () => { SH.kapatildi = true; sihirbazKapat(); };
$('#sh-hesabim-var').onclick = () => { SH.hesapVar = true; try { localStorage.setItem('durus-augelab-hesap', '1'); } catch (x) { /* depolama kapalı */ } shCiz(); };
$('#sh-ust').onclick = () => { const tam = $('#sh-cerceve').classList.toggle('tam'); $('#sh-ust').textContent = tam ? 'Formu öne getir' : 'Sayfanın üstünü göster'; };
$('#sh-cerceve').addEventListener('mouseenter', () => setTimeout(() => $('#sh-kaydir').classList.add('gitti'), 4000));
$('#sihirbaz').addEventListener('cancel', () => { SH.kapatildi = true; clearInterval(SH.zamanlayici); });

let otoDenemeYapildi = false;
function studioOtoDene(d) {
  // Studio kurulu ama henüz denenmemişse (ör. lisans kodu kurulum dosyasında girildi) deneme bir kez kendiliğinden başlar.
  // Deneme modeli açar: algılama modeli indirilene kadar beklenir.
  if (otoDenemeYapildi || !d?.studio_kurulu || d?.studio?.kurulu === false || d?.studio?.hazir != null || d?.is?.durum === 'calisiyor' || d?.model_indirme?.eksik) return;
  otoDenemeYapildi = true;
  api('/api/studio/dene', {}).then(durumAl).catch(() => { /* iş çalışıyor olabilir; sihirbazdan yeniden denenir */ });
}
function studioUyarisi() {
  // Studio bağlı değilken sayfanın üstünde kısa bir şerit: adımlar kurulum sihirbazında (yukarıda).
  const d = S.durum;
  if (d?.studio?.bagli) return '<div data-studio-kurulum hidden></div>';
  const kuruluyor = d?.is?.tur === 'studio-kurulum' && d?.is?.durum === 'calisiyor';
  const deniyor = d?.is?.tur === 'studio-dene' && d?.is?.durum === 'calisiyor';
  if (deniyor || (d?.studio_kurulu && d?.studio?.hazir == null && !kuruluyor)) {
    return '<div data-studio-kurulum class="uyari-seridi"><b>Lisans kontrol ediliyor</b> Lütfen bekleyin.</div>';
  }
  const baslik = kuruluyor ? 'AugeLab Studio kuruluyor' : d?.studio_kurulu ? 'Lisans bulunamadı' : 'AugeLab Studio kurulu değil';
  const ek = d?.studio_kurulu && d?.studio?.hata ? h(d.studio.hata) + ' ' : 'Analiz için AugeLab Studio gerekir (arka planda çalışır, penceresi açılmaz). ';
  return '<div data-studio-kurulum class="uyari-seridi"><b>' + baslik + '</b> ' + ek
    + '<button class="dug kucuk ana" data-is="sihirbaz-ac">Kurulum sihirbazı</button></div>';
}
function modelIndirme(d) {
  // Algılama modeli kurulumda indirilemediyse panel indirir: ilerleme, hata ve "Yeniden dene".
  const m = d?.model_indirme;
  if (!m?.eksik) return '';
  if (m.asama === 'dogrulaniyor') return '<b>Algılama modeli hazırlanıyor…</b> Dosya doğrulanıyor; birkaç saniye sürer.';
  if (m.asama === 'indiriliyor') {
    const yuzde = m.toplam ? Math.round(100 * m.indirilen / m.toplam) : 0;
    return `<b>Algılama modeli indiriliyor… %${yuzde}</b> ${shMb(m.indirilen)} / ${shMb(m.toplam)} MB. İndirme bitince analiz başlatılabilir.<div class="sh-cubuk"><i style="width:${yuzde}%"></i></div>`;
  }
  const dugme = `<button class="dug kucuk ana" data-is="model-indir">${m.asama === 'hata' ? 'Yeniden dene' : 'İndir'}</button>`;
  if (m.asama === 'hata') return `<b>Algılama modeli indirilemedi.</b> ${h(m.hata)} ${dugme}`;
  return `<b>Kişi algılama modeli yok.</b> Operatör bölgesi için gerekir. ${dugme}`;
}
function modelIndirmeSeridi() {
  const m = modelIndirme(S.durum);
  return m ? `<div data-model-indirme class="uyari-seridi">${m}</div>` : '<div data-model-indirme hidden></div>';
}
function modelUyarisi() {
  const d = S.durum, k = d?.model_kilidi;
  let model = '';
  if (d?.model_indirme?.eksik) model = modelIndirmeSeridi();
  else if (k?.sifreli && k.durum !== 'studio_kosusunda_dogrulanir') model ='<div class="uyari-seridi"><b>Model paketi</b> ' + h(k.mesaj || 'Model paketi açılamıyor.') + '</div>';
  else if (d && !d.model) model = '<div class="uyari-seridi"><b>Kişi modeli yok.</b> Operatör bölgesi çalışmaz; lamba ve hareket çalışır.</div>';
  return studioUyarisi() + model;
}
function bosDurum() {
  return `<div class="bos-durum"><h3>Henüz makine yok</h3><p>Makineyi ve ışık kulesini gören bir kamera ekleyin.</p>
    <p><a class="dug ana" href="#/kamera/yeni">Kamera ekle</a> ${S.durum?.ornek_var ? '<button class="dug" data-is="ornek">Örneği çalıştır</button>' : ''}</p></div>`;
}

/* ------------------------------------------------------------ Duruşlar */
async function sayfaDuruslar() {
  const d = await api('/api/duruslar?' + sorgu({ etiketsiz: S.etiketsiz ? 1 : '' }));
  S.nedenler = d.nedenler;
  const satir = x => `<tr class="durus" data-id="${x.id}"><td>${x.kare ? `<img src="/cikti/${h(x.kare)}" loading="lazy" alt="">` : '<img alt="">'}</td>
    <td><b>${h(x.kamera_ad)}</b><div class="not">${tarih(x.bas, true)} → ${x.suruyor ? '<b style="color:var(--vurgu)">sürüyor</b>' : tarih(x.bit, true).replace(/^Bugün /, '')}</div></td>
    <td class="s"><b>${sure(x.sure_sn)}</b></td><td>${dRozet(x.durum)}<div class="not">${h(x.ipucu || '')}</div></td>
    <td><div class="etiketler">${d.nedenler.map(n => `<button class="${x.etiket === n ? 'secili' : ''}" data-is="etiketle" data-id="${x.id}" data-etiket="${h(n)}">${h(n)}</button>`).join('')}</div>
      <input class="not-kutu" data-not="${x.id}" value="${h(x.etiket_notu || '')}" placeholder="not" style="margin-top:5px;width:100%;border:1px solid var(--cizgi);border-radius:7px;padding:3px 7px;background:var(--zemin)"></td></tr>`;
  const esik = Math.round((S.katalog.varsayilan.durus_en_az_sn || 120) / 60);
  $('#sayfa').innerHTML = ust('Duruşlar', `en az ${esik} dk · kamera ayarında değişir`, `${donemSec()}${kameraSec()}<label class="cip" style="cursor:pointer"><input type="checkbox" data-degis="etiketsiz" ${S.etiketsiz ? 'checked' : ''}> Yalnız etiketsiz</label>`)
    + `<div class="kart">${d.duruslar.length ? `<table><tr><th></th><th>Makine</th><th class="s">Süre</th><th>Durum</th><th>Neden</th></tr>${d.duruslar.map(satir).join('')}</table>` : '<div class="not">Bu dönemde duruş yok.</div>'}</div>`;
}

/* ------------------------------------------------------------ Raporlar */
function cizelgeCiz(c) {
  const bas = new Date(c.gun + 'T00:00:00').getTime(), gun = 86400000;
  const x = iso => 100 * (new Date(iso).getTime() - bas) / gun;
  return `<div class="cizelge" title="${h(c.gun)}">${c.planli.map(p => `<span class="plan" style="left:${x(p.bas)}%;width:${x(p.bit) - x(p.bas)}%"></span>`).join('')}
    ${c.parcalar.map(p => `<i style="left:${x(p.bas)}%;width:${Math.max(0.05, x(p.bit) - x(p.bas))}%;background:${dRenk(p.durum)}" title="${h(dAd(p.durum))} · ${p.bas.slice(11, 16)}–${p.bit.slice(11, 16)}${p.etiket ? ' · ' + h(p.etiket) : ''}"></i>`).join('')}</div>`;
}
async function sayfaRaporlar() {
  const r = await api('/api/rapor?' + sorgu());
  const vardiyaSec = r.vardiyalar.length ? `<select class="cip" data-degis="vardiya" title="Vardiya"><option value="">Bütün vardiyalar</option>${r.vardiyalar.map(v => `<option ${S.vardiya === v ? 'selected' : ''}>${h(v)}</option>`).join('')}</select>` : '';
  const m = r.makineler;
  const toplam = k => m.reduce((t, x) => t + (x[k] || 0), 0);
  const izlenen = toplam('izlenen_sn'), calisma = toplam('calisma_sn');
  const kartlar = `<div class="izgara dortlu" style="margin-bottom:14px">
    <div class="kart"><div class="et">Kullanılabilirlik <span class="olculen">ölçülen</span></div><div class="sayi">${yuzde(izlenen ? calisma / izlenen : null)}</div><div class="not">${sure(calisma)} çalışma / ${sure(izlenen)} izlenen</div></div>
    <div class="kart"><div class="et">Duruş</div><div class="sayi">${toplam('durus_sayisi')}<small>${sure(toplam('durus_sn'))}</small></div><div class="not">${toplam('etiketsiz')} etiketsiz</div></div>
    <div class="kart"><div class="et">Planlı süre</div><div class="sayi">${sure(toplam('planli_sn'))}</div><div class="not">kapsam ${yuzde(toplam('planli_sn') ? izlenen / toplam('planli_sn') : null)}</div></div>
    <div class="kart"><div class="et">Çevrim <span class="girilen" title="${h(S.katalog.deneysel.cevrim)}">deneysel</span></div><div class="sayi">${m.some(x => x.cevrim != null) ? toplam('cevrim') : '–'}</div><div class="not">çevrim sayacı açık makineler</div></div></div>`;
  const tablo = `<div class="kart" style="margin-bottom:14px"><div class="et" style="margin-bottom:6px">Makineler · OEE</div><table>
    <tr><th>Makine</th><th class="s">Kullanılabilirlik <span class="olculen">ö</span></th><th class="s">Duruş</th><th class="s">Çevrim/sa</th><th class="s">Performans <span class="girilen" title="ideal çevrim süresi girilen">g</span></th><th class="s">Kalite <span class="girilen">g</span></th><th class="s">OEE</th><th></th></tr>
    ${m.map(x => `<tr><td><b>${h(x.ad)}</b><div class="not">${sure(x.planli_sn)} planlı · kapsam ${yuzde(x.kapsam)}</div></td><td class="s">${yuzde(x.kullanilabilirlik)}</td>
      <td class="s">${x.durus_sayisi} · ${sure(x.durus_sn)}</td><td class="s">${x.cevrim_saat ?? '–'}</td>
      <td class="s" title="${x.ideal_cevrim_sn ? `ideal ${x.ideal_cevrim_sn} sn` : 'İdeal çevrim süresi kamera ayarında girilir'}">${yuzde(x.performans)}</td>
      <td class="s" title="${x.kalite_girdi ? `${x.kalite_girdi.toplam ?? '–'} adet, ${x.kalite_girdi.hatali ?? 0} hatalı` : 'Hatalı adet girilmedi'}">${yuzde(x.kalite)}</td>
      <td class="s"><b>${yuzde(x.oee)}</b></td><td class="s"><button class="dug kucuk" data-is="kalite-pencere" data-kod="${h(x.kod)}" title="Toplam ve hatalı adet gir">Adet</button></td></tr>`).join('')}</table>
    <p class="not" style="margin:8px 0 0"><span class="olculen">ö</span> kameradan ölçülen · <span class="girilen">g</span> elle girilen. OEE yalnızca üçü de varsa.</p></div>`;
  const pareto = `<div class="kart"><div class="et" style="margin-bottom:10px">Duruş nedenleri · Pareto</div>${r.pareto.length ? `<div class="pareto">${r.pareto.map(p => `<div><span>${h(p.etiket)}</span><span class="cubuk"><i style="width:${Math.round(100 * p.oran)}%"></i></span><span class="not" style="text-align:right">${sure(p.sn)} · ${p.n}</span></div>`).join('')}</div>` : '<div class="not">Duruş yok.</div>'}</div>`;
  const ciz = Object.entries(r.cizelgeler || {});
  const lejant = `<div class="lejant" style="margin-bottom:8px">${Object.keys(S.katalog.durumlar).map(d => `<span><i class="nokta" style="--renk:${dRenk(d)}"></i>${h(dAd(d))}</span>`).join('')}<span><i class="nokta" style="--renk:#2a2f38;border:1px dashed #555"></i>planlı süre</span></div>`;
  const cizelgeler = `<div class="kart"><div class="et" style="margin-bottom:8px">Zaman çizelgesi</div>${ciz.length ? lejant + ciz.map(([kod, gunler]) => `<div style="margin-bottom:12px"><b>${h(kameraAdi(kod))}</b>${gunler.map(c => `<div style="display:grid;grid-template-columns:70px 1fr;gap:8px;align-items:center;margin-top:5px"><span class="not">${tarih(c.gun + 'T').replace(/ $/, '')}</span><div>${cizelgeCiz(c)}</div></div>`).join('')}</div>`).join('')
    + '<div class="saatler" style="margin-left:78px"><span>00</span><span>06</span><span>12</span><span>18</span><span>24</span></div>' : '<div class="not">7 günden uzun dönemde gösterilmez.</div>'}</div>`;
  $('#sayfa').innerHTML = ust('Raporlar', `${h(r.tesis || '')} · ${tarih(r.bas)} – ${tarih(r.bit)}`, `${donemSec()}${kameraSec()}${vardiyaSec}<a class="dug" href="/api/rapor.xlsx?${sorgu()}" title="Excel">Excel</a>`)
    + kartlar + tablo + `<div class="izgara iki">${cizelgeler}${pareto}</div>`;
}
function kalitePenceresi(kod) {
  const vs = [...new Set(Object.values(S.durum.genel.vardiya_plani?.gunler || {}).flat().map(v => v.ad).filter(Boolean))];
  $('#katman').innerHTML = `<div class="perde"><div class="pencere form"><h2 style="margin:0 0 4px">${h(kameraAdi(kod))} · adet</h2>
    <div class="satir"><div><label>Tarih</label><input type="date" id="q-tarih" value="${yerelGun()}"></div>
      <div><label>Vardiya</label><select id="q-vardiya"><option value="">Bütün gün</option>${vs.map(v => `<option>${h(v)}</option>`).join('')}</select></div></div>
    <div class="satir"><div><label>Toplam adet <span class="not">(boş: çevrim sayısı)</span></label><input type="number" min="0" id="q-toplam"></div><div><label>Hatalı adet</label><input type="number" min="0" id="q-hatali" value="0"></div></div>
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px"><button class="dug" data-is="katman-kapat">Vazgeç</button><button class="dug ana" data-is="kalite-kaydet" data-kod="${h(kod)}">Kaydet</button></div></div></div>`;
}

/* ------------------------------------------------------------ Vardiya planı */
function planKopya() { return JSON.parse(JSON.stringify(S.durum.genel.vardiya_plani || { gunler: {} })); }
function sayfaVardiya() {
  if (!S.plan) S.plan = planKopya();
  const g = S.plan.gunler;
  const molaSatir = (gi, vi, mi, m) => `<span class="vardiya-satir" style="margin:0"><span class="not">mola</span><input type="time" value="${h(m.bas)}" data-plan="${gi}.${vi}.m${mi}.bas"><input type="time" value="${h(m.bit)}" data-plan="${gi}.${vi}.m${mi}.bit"><button class="dug kucuk" data-is="plan-mola-sil" data-g="${gi}" data-v="${vi}" data-m="${mi}" title="Molayı sil">×</button></span>`;
  const vardiyaSatir = (gi, vi, v) => `<div class="vardiya-satir"><input value="${h(v.ad)}" placeholder="ad" data-plan="${gi}.${vi}.ad" style="width:110px"><input type="time" value="${h(v.bas)}" data-plan="${gi}.${vi}.bas"><span class="not">–</span><input type="time" value="${h(v.bit)}" data-plan="${gi}.${vi}.bit">
    ${(v.molalar || []).map((m, mi) => molaSatir(gi, vi, mi, m)).join('')}<button class="dug kucuk" data-is="plan-mola" data-g="${gi}" data-v="${vi}">+ mola</button><button class="dug kucuk tehlike" data-is="plan-sil" data-g="${gi}" data-v="${vi}" title="Vardiyayı sil">×</button></div>`;
  $('#sayfa').innerHTML = ust('Vardiya planı', 'planlı süre = vardiya − mola · vardiya dışı KAPALI', '<button class="dug" data-is="plan-kopyala" title="Pazartesiyi hafta içine kopyala">Pzt → hafta içi</button><button class="dug ana" data-is="plan-kaydet">Kaydet</button>')
    + `<div class="kart">${S.katalog.gunler.map((ad, gi) => `<div class="vardiya-gun"><b>${ad}</b><div>${(g[gi] || []).map((v, vi) => vardiyaSatir(gi, vi, v)).join('') || '<span class="not">çalışılmıyor</span> '}<button class="dug kucuk" data-is="plan-ekle" data-g="${gi}">+ vardiya</button></div></div>`).join('')}
      <p class="not" style="margin-bottom:0">Plan boşsa her saat planlı sayılır. Gece vardiyası ertesi güne geçebilir (22:00 – 06:00).</p></div>`;
}
function planOku() {
  document.querySelectorAll('[data-plan]').forEach(e => {
    const [gi, vi, a, b] = e.dataset.plan.split('.');
    const v = S.plan.gunler[gi][+vi];
    if (a.startsWith('m')) v.molalar[+a.slice(1)][b] = e.value; else v[a] = e.value;
  });
}

/* ------------------------------------------------------------ Ayarlar */
function isKarti() {
  const i = S.durum.is;
  if (!i) return '<div class="not">Henüz iş yok.</div>';
  const ad = { calisiyor: 'çalışıyor', bitti: 'bitti', hata: 'hata', durduruldu: 'durduruldu' }[i.durum];
  return `<div style="display:flex;align-items:center;gap:8px;margin-bottom:8px"><b>${h(i.baslik)}</b><span class="rozet ${i.durum === 'calisiyor' ? 'sari' : i.durum === 'hata' ? 'kirmizi' : 'yesil'}">${ad}</span><span class="not">${sure(i.sure)}</span><span style="flex:1"></span>
    ${i.durum === 'calisiyor' ? `<button class="dug kucuk tehlike" data-is="is-durdur">${i.durduruluyor ? 'Durduruluyor…' : 'Durdur'}</button>` : ''}</div><div class="kayit" id="kayit">${h(i.satirlar.join('\n'))}</div>`;
}
/* Canlı izleme kamera başına ayrı çalışır: her kameranın kendi durumu, düğmesi ve kaydı vardır. */
const IZLEME_HALI = { izleniyor: ['yesil', 'izleniyor'], bekliyor: ['sari', 'bekliyor'], sifre: ['kirmizi', 'şifre bekleniyor'], hata: ['kirmizi', 'hata'], mudahale: ['kirmizi', 'ilgilenmeniz gerekiyor'] };
function izlemeDurumu(kod) {
  const i = S.durum.izlemeler?.[kod];
  if (!i || !IZLEME_HALI[i.hal]) return '';
  const [renk, ad] = IZLEME_HALI[i.hal];
  const metin = i.hal === 'izleniyor' ? (i.durduruluyor ? 'durduruluyor' : `izleniyor · ${sure(i.sure)}`) : i.hal === 'hata' && i.istenen ? 'hata · yeniden denenecek' : ad;
  return `<span class="rozet ${renk}" title="${h(i.bekleme || '')}">${h(metin)}</span>`;
}
function izlemeDugmesi(k) {
  const i = S.durum.izlemeler?.[k.kod];
  const baslat = `<button class="dug kucuk ana" data-is="is" data-tur="izle" data-kod="${h(k.kod)}">İzle</button>`;
  const durdur = (sinif, metin) => `<button class="dug kucuk ${sinif}" data-is="izleme-durdur" data-kod="${h(k.kod)}" data-ad="${h(k.ad)}" title="İzlenmesin; program açılınca da başlamasın">${metin}</button>`;
  if (i?.hal === 'izleniyor') return durdur('tehlike', i.durduruluyor ? 'Durduruluyor…' : 'Durdur');
  // istenen ama çalışmıyor (başlatılıyor, şifre bekleniyor, hata sonrası): şifreyle ya da hemen yeniden başlatılabilir, istek kaldırılabilir
  if (i?.istenen) return (['sifre', 'hata', 'mudahale'].includes(i.hal) ? baslat : '') + durdur('', 'Durdur');
  return baslat;
}
function izlemeKarti() {
  const liste = Object.entries(S.durum.izlemeler || {});
  if (!liste.length) return '<div class="not">Canlı izlenen kamera yok.</div>';
  const calisan = liste.filter(([, i]) => i.hal === 'izleniyor').length;
  return `<div class="not" style="margin-bottom:8px">${calisan} kamera izleniyor · aynı anda en çok ${S.durum.en_cok_canli} · izlenen kameralar program açılınca kendiliğinden yeniden başlar.</div>`
    + liste.map(([kod, i]) => `<details class="izleme" data-kod="${h(kod)}" ${['hata', 'sifre', 'mudahale'].includes(i.hal) ? 'open' : ''}><summary><b>${h(kameraAdi(kod))}</b> ${izlemeDurumu(kod) || '<span class="rozet gri">durdu</span>'}</summary>
      ${i.bekleme ? `<div class="not" style="margin:6px 0">${h(i.bekleme)}</div>` : ''}${(i.satirlar || []).length ? `<div class="kayit" style="margin-top:6px;max-height:160px">${h(i.satirlar.join('\n'))}</div>` : ''}</details>`).join('');
}
function izlemeleriYenile() {
  // Sayfa yeniden çizilmeden: açık bırakılan kayıtlar açık kalır, şifre kutusuna yazılan silinmez.
  const z = $('#izleme-karti');
  if (z) {
    const acik = [...document.querySelectorAll('#izleme-karti details[open]')].map(d => d.dataset.kod);
    z.innerHTML = izlemeKarti();
    document.querySelectorAll('#izleme-karti details').forEach(d => { if (acik.includes(d.dataset.kod)) d.open = true; });
  }
  document.querySelectorAll('[data-izleme-durum]').forEach(e => { const y = izlemeDurumu(e.dataset.izlemeDurum); if (e.dataset.son !== y) { e.innerHTML = y; e.dataset.son = y; } });
  document.querySelectorAll('[data-izleme-dugme]').forEach(e => {
    const kam = S.durum.kameralar.find(c => c.kod === e.dataset.izlemeDugme);
    const y = kam ? izlemeDugmesi(kam) : '';
    if (e.dataset.son !== y) { e.innerHTML = y; e.dataset.son = y; }
  });
}
async function sayfaAyarlar() {
  const d = S.durum, g = d.genel;
  const kal = k => [k.lamba ? `${k.lamba} lamba${k.kalibre?.lamba === false ? ' <span class="rozet sari" title="Lamba kalibrasyonu yapılmadı">kalibre değil</span>' : ''}` : '',
    k.hareket ? `${k.hareket} hareket${k.kalibre?.hareket === false ? ' <span class="rozet sari" title="Boştayken kalibrasyon yapılmadı">kalibre değil</span>' : ''}` : '', k.operator ? 'operatör' : ''].filter(Boolean).join(' · ') || '<span class="rozet kirmizi">bölge yok</span>';
  const kam = k => `<tr><td><span class="nokta" style="--renk:${dRenk(k.durum)}"></span> <b>${h(k.ad)}</b> <span data-izleme-durum="${h(k.kod)}">${izlemeDurumu(k.kod)}</span><div class="not">${{ rtsp: 'IP kamera', onvif: 'ONVIF', http: 'HTTP', dosya: 'video dosyası' }[k.tur] || k.tur} · ${kal(k)}${k.ornek ? ' · örnek' : ''}</div></td>
    <td style="white-space:nowrap;text-align:right">${k.sifre ? `<input type="password" placeholder="kamera şifresi" autocomplete="off" data-sifre="${h(k.kod)}" style="width:130px;border:1px solid var(--cizgi2);border-radius:8px;padding:5px 8px;background:var(--zemin)">` : ''}
      <button class="dug kucuk" data-is="is" data-tur="test" data-kod="${h(k.kod)}" title="Bağlan ve bir kare al">Dene</button>
      ${k.tur === 'dosya' ? `<button class="dug kucuk ana" data-is="is" data-tur="video" data-kod="${h(k.kod)}">Analiz et</button>` : `<span data-izleme-dugme="${h(k.kod)}" style="display:inline-flex;gap:6px">${izlemeDugmesi(k)}</span>`}
      <a class="dug kucuk" href="#/kamera/${h(k.kod)}">Düzenle</a><button class="dug kucuk tehlike" data-is="kamera-sil" data-kod="${h(k.kod)}" data-ad="${h(k.ad)}" title="Sil">×</button></td></tr>`;
  $('#sayfa').innerHTML = ust('Ayarlar', `Duruş Kamera ${h(d.surum)} · AugeLab Studio ${d.studio?.bagli ? h(d.studio.surum || '') + ' hazır' : 'hazır değil'}`, '<button class="dug" data-is="klasor">Veri klasörü</button><button class="dug tehlike" data-is="kapat">Programı kapat</button>')
    + modelUyarisi()
    + `<div class="izgara iki"><div class="kart" id="a-kameralar"><div style="display:flex;align-items:center;margin-bottom:8px"><div class="et" style="flex:1">Makineler (kameralar)</div>
        ${d.ornek_var ? '<button class="dug kucuk" data-is="ornek" title="Sentetik torna videosunu Studio\'da analiz et">Örnek</button> ' : ''}<a class="dug kucuk ana" href="#/kamera/yeni" style="margin-left:6px">Ekle</a></div>
        ${d.kameralar.length ? `<table>${d.kameralar.map(kam).join('')}</table>` : '<div class="not">Henüz kamera yok.</div>'}</div>
      <div><div class="kart"><div class="et" style="margin-bottom:8px">Canlı izleme</div><div id="izleme-karti">${izlemeKarti()}</div></div>
      <div class="kart" style="margin-top:14px"><div class="et" style="margin-bottom:8px">İşlem</div><div id="is-karti">${isKarti()}</div></div></div></div>
    <div class="izgara iki" style="margin-top:14px"><div class="kart form"><div class="et">Tesis ve duruş nedenleri</div>
        <label>Tesis adı</label><input id="tesis" value="${h(g.tesis)}">
        <label>Duruş nedenleri (her satıra bir neden)</label><textarea id="nedenler" rows="7">${h((g.nedenler || []).join('\n'))}</textarea>
        <p><button class="dug ana" data-is="genel-kaydet">Kaydet</button> <a class="dug" href="#/vardiya">Vardiya planı</a></p></div>
      <div class="kart"><div style="display:flex;align-items:center;margin-bottom:6px"><div class="et" style="flex:1">Çıkışlar</div><button class="dug kucuk ana" data-is="baglanti-pencere" data-i="-1">Ekle</button></div>
        ${g.baglantilar.length ? `<table>${g.baglantilar.map((b, i) => `<tr><td><b>${h(b.ad)}</b> ${b.acik === false ? '<span class="rozet gri">kapalı</span>' : ''}<div class="not">${h(S.katalog.baglanti_turleri[b.tur] || b.tur)} · ${h(baglantiOzeti(b))}</div></td>
          <td style="white-space:nowrap;text-align:right"><button class="dug kucuk" data-is="baglanti-dene" data-i="${i}">Dene</button> <button class="dug kucuk" data-is="baglanti-pencere" data-i="${i}">Düzenle</button> <button class="dug kucuk tehlike" data-is="baglanti-sil" data-i="${i}">×</button></td></tr>`).join('')}</table>` : '<div class="not">Telefona duruş uyarısı (Telegram), durum değişimi ve özet: PLC (Modbus, OPC UA), MQTT, webhook, Slack/Teams, e-posta.</div>'}
        <p class="not" style="margin-bottom:0">Bilgi ve kayıt içindir; <b>emniyet devresi olarak kullanılamaz</b>. Görüntü gönderilmez; şifre ortam değişkeninden okunur.</p></div></div>
    <div class="kart" style="margin-top:14px"><div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px"><div class="et" style="flex:1">API (yalnızca okuma)</div>
        <label class="cip" style="cursor:pointer"><input type="checkbox" data-degis="ag-erisimi" ${g.ag_erisimi ? 'checked' : ''}> Ağdan anahtarla</label>
        ${g.api_anahtari ? '<button class="dug kucuk" data-is="anahtar-yenile">Anahtarı yenile</button>' : ''}</div>
      <table>${Object.entries(S.katalog.api).map(([u, a]) => `<tr><td style="font-family:var(--mono);font-size:12.5px;white-space:nowrap">GET ${h(u)}</td><td class="not">${h(a)}</td></tr>`).join('')}</table>
      <p class="not">Bu bilgisayardan: <code>http://127.0.0.1:${d.dinlenen.port}/api/v1/duruslar</code>. ${g.ag_erisimi ? (d.dinlenen.adres === '0.0.0.0'
        ? `Ağdan: ${d.dinlenen.ag.map(ip => `<code>http://${h(ip)}:${d.dinlenen.port}/api/v1/…</code>`).join(', ') || 'bu bilgisayarın adresi'} · <code>X-API-Key</code> başlığıyla. HTTP şifrelenmez: yalnızca güvenilir yerel ağda açın.`
        : '<b>Geçerli olması için programı yeniden açın.</b>') : (d.dinlenen.adres === '0.0.0.0' ? 'Ağ erişimi kapatıldı; program yeniden açılana kadar istekler reddedilir.' : 'Ağ erişimi kapalı.')}</p>
      ${g.ag_erisimi && g.api_anahtari ? `<div class="form"><label>API anahtarı</label><input readonly value="${h(g.api_anahtari)}" onfocus="this.select()" style="font-family:var(--mono)"></div>` : ''}</div>`;
  const k = $('#kayit'); if (k) k.scrollTop = k.scrollHeight;
}
const UYARI_TURLERI = ['telegram', 'eposta', 'webhook', 'slack', 'teams'];
const B_ORTAK = [['kullanici', 'Kullanıcı adı (gerekmiyorsa boş)', ''], ['sifre_degiskeni', 'Şifrenin ortam değişkeni', 'ör. DURUS_SIFRE']];
const B_ALAN = {
  webhook: [['adres', 'Adres (JSON POST)', 'https://…']],
  slack: [['adres', 'Gelen webhook adresi', 'https://hooks.slack.com/…']],
  teams: [['adres', 'Gelen webhook adresi', 'https://…']],
  mqtt: [['sunucu', 'MQTT sunucusu', 'ör. 10.0.0.5'], ['port', 'Port', 1883, 'sayi'], ['konu', 'Konu kökü (<kök>/<kamera>/durum, <kök>/ozet)', 'atolye'], ['qos', 'QoS (0 ya da 1)', 0, 'sayi'], ...B_ORTAK],
  modbus: [['sunucu', 'PLC adresi', 'ör. 10.0.0.20'], ['port', 'Port', 502, 'sayi'], ['birim', 'Birim (slave) no', 1, 'sayi'],
    ['hedef', 'Yazılacak yer', 'yazmac', 'secim', [['yazmac', 'Yazmaç: durum kodu (0-5)'], ['bobin', 'Bobin: seçili durumlarda 1']]],
    ['adres', 'Başlangıç adresi (+ makine sırası; 40001 → 0)', 0, 'sayi'], ['ozet_adres', 'Özet adresi (+ sıra; kullanılabilirlik ‰)', 100, 'sayi']],
  opcua: [['adres', 'Sunucu adresi', 'opc.tcp://10.0.0.20:4840'], ['dugum', 'Düğüm (durum kodu yazılır)', 'ns=2;s=Pres1Durum'], ...B_ORTAK],
  telegram: [['token', 'Bot anahtarı (BotFather)', '123456:ABC…', 'gizli'], ['sohbet', 'Sohbet kimliği (chat id)', 'ör. 123456789 ya da -100…']],
  eposta: [['sunucu', 'SMTP sunucusu', 'smtp.ornek.com'], ['port', 'Port', 587, 'sayi'], ['gonderen', 'Gönderen adres', ''], ['alicilar', 'Alıcılar (virgülle)', '', 'liste'], ...B_ORTAK],
};
function baglantiOzeti(b) {
  const hedef = { webhook: b.adres, slack: b.adres, teams: b.adres, mqtt: `${b.sunucu}:${b.port} · ${b.konu}`, modbus: `${b.sunucu}:${b.port} · ${b.hedef === 'bobin' ? 'bobin' : 'yazmaç'} ${b.adres}`,
    opcua: `${b.adres} · ${b.dugum}`, eposta: `${b.sunucu} → ${(b.alicilar || []).join(', ')}`, telegram: `sohbet ${b.sohbet} · anahtar ${b.token_ipucu || 'yok'}` }[b.tur] || '';
  const suzgec = [b.durus_uyarisi ? `duruş uyarısı ${b.gecikme_dk ?? 2} dk` : '', b.durum_degisimi === false ? '' : (b.durumlar || []).length ? b.durumlar.map(dAd).join(', ') : 'her değişim',
    b.ozet_dk ? `${b.ozet_dk} dk özet` : '', (b.kameralar || []).length ? `${b.kameralar.length} makine` : ''].filter(Boolean).join(' · ');
  return hedef + ' · ' + suzgec;
}
function baglantiPenceresi(i, tur) {
  const eski = i >= 0 ? S.durum.genel.baglantilar[i] : null;
  const yeniTur = tur || 'telegram';
  const b = eski && (!tur || tur === eski.tur) ? eski : { tur: yeniTur, ad: '', acik: true, durum_degisimi: yeniTur !== 'telegram', durus_uyarisi: yeniTur === 'telegram', gecikme_dk: 2, durumlar: [], kameralar: [], ozet_dk: 0 };
  const alan = ([ad, etiket, varsayilan, tip, secenekler]) => {
    const deger = b[ad] ?? (tip === 'sayi' || tip === 'secim' ? varsayilan : '');
    if (tip === 'gizli') return `<div><label>${etiket}</label><input data-b="${ad}" data-tip="gizli" type="password" autocomplete="off" placeholder="${h(b.token_ipucu ? 'kayıtlı ' + b.token_ipucu + ' (değiştirmek için yazın)' : varsayilan)}"></div>`;
    if (tip === 'secim') return `<div><label>${etiket}</label><select data-b="${ad}">${secenekler.map(([v, a]) => `<option value="${v}" ${deger === v ? 'selected' : ''}>${a}</option>`).join('')}</select></div>`;
    return `<div><label>${etiket}</label><input data-b="${ad}" data-tip="${tip || ''}" ${tip === 'sayi' ? 'type="number"' : ''} value="${h(Array.isArray(deger) ? deger.join(', ') : deger)}" placeholder="${h(tip === 'sayi' ? '' : varsayilan)}" autocomplete="off"></div>`;
  };
  const isaretler = (ad, secenekler) => `<div style="display:flex;gap:6px;flex-wrap:wrap">${secenekler.map(([v, a]) => `<label class="cip" style="cursor:pointer;margin:0"><input type="checkbox" data-b-liste="${ad}" value="${h(v)}" ${(b[ad] || []).includes(v) ? 'checked' : ''}>${h(a)}</label>`).join('')}</div>`;
  $('#katman').innerHTML = `<div class="perde"><div class="pencere form" style="width:min(640px,100%)"><h2 style="margin:0 0 4px">${eski ? 'Çıkışı düzenle' : 'Çıkış ekle'}</h2>
    <div class="satir"><div><label>Tür</label><select data-degis="baglanti-tur" data-i="${i}">${Object.entries(S.katalog.baglanti_turleri).map(([t, a]) => `<option value="${t}" ${b.tur === t ? 'selected' : ''}>${h(a)}</option>`).join('')}</select></div>
      <div><label>Ad</label><input data-b="ad" value="${h(b.ad || '')}" placeholder="ör. Hat PLC"></div></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0 8px">${B_ALAN[b.tur].map(alan).join('')}</div>
    ${UYARI_TURLERI.includes(b.tur) ? `<div class="satir"><div><label>&nbsp;</label><label class="cip" style="cursor:pointer;margin:0" title="Makine ARIZA ya da DURUYOR durumunda bu kadar kalınca bir kez; yeniden çalışınca bir kez"><input type="checkbox" data-b-kutu="durus_uyarisi" ${b.durus_uyarisi ? 'checked' : ''}> Duruş uyarısı</label></div>
      <div><label>Gecikme (dk)</label><input data-b="gecikme_dk" data-tip="sayi" type="number" min="0" max="1440" value="${b.gecikme_dk ?? 2}"></div><div></div></div>` : ''}
    <div class="satir"><div><label>&nbsp;</label><label class="cip" style="cursor:pointer;margin:0"><input type="checkbox" data-b-kutu="durum_degisimi" ${b.durum_degisimi !== false ? 'checked' : ''}> Durum değişiminde</label></div>
      <div><label>Özet (dk; 0 = yok)</label><input data-b="ozet_dk" data-tip="sayi" type="number" min="0" max="1440" value="${b.ozet_dk ?? 0}"></div>
      <div><label>&nbsp;</label><label class="cip" style="cursor:pointer;margin:0"><input type="checkbox" data-b-kutu="acik" ${b.acik !== false ? 'checked' : ''}> Açık</label></div></div>
    <label>Durumlar (boş: hepsi${b.tur === 'modbus' ? '; bobinde 1 olanlar' : ''})</label>${isaretler('durumlar', Object.entries(S.katalog.durumlar).map(([k, v]) => [k, v.ad]))}
    <label>Makineler (boş: hepsi; Modbus'ta sıra bu listedir)</label>${isaretler('kameralar', S.durum.kameralar.map(k => [k.kod, k.ad])) || '<span class="not">Kamera yok.</span>'}
    <p class="not">Durum kodları: ${Object.entries(S.katalog.durum_kodlari).map(([k, v]) => `${v} ${h(dAd(k))}`).join(' · ')}</p>
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px"><button class="dug" data-is="katman-kapat">Vazgeç</button><button class="dug" data-is="baglanti-dene" data-i="form">${b.tur === 'telegram' ? 'Test mesajı gönder' : 'Dene'}</button>
      <button class="dug ana" data-is="baglanti-kaydet" data-i="${i}">Kaydet</button></div></div></div>`;
}
function baglantiFormu() {
  const b = { tur: $('[data-degis="baglanti-tur"]').value };
  const i = +$('[data-degis="baglanti-tur"]').dataset.i, eski = i >= 0 ? S.durum.genel.baglantilar[i] : null;
  if (eski && eski.tur === b.tur) { b.kimlik = eski.kimlik; b.token_ipucu = eski.token_ipucu; }  // kayıtlı anahtar korunur
  document.querySelectorAll('[data-b]').forEach(e => { const tip = e.dataset.tip; b[e.dataset.b] = tip === 'sayi' ? (e.value === '' ? undefined : +e.value) : tip === 'liste' ? e.value.split(',').map(x => x.trim()).filter(Boolean) : e.value.trim(); });
  document.querySelectorAll('[data-b-kutu]').forEach(e => { b[e.dataset.bKutu] = e.checked; });
  for (const ad of ['durumlar', 'kameralar']) b[ad] = [...document.querySelectorAll(`[data-b-liste="${ad}"]`)].filter(e => e.checked).map(e => e.value);
  return b;
}

/* ------------------------------------------------------------ Kamera düzenleme: bağlantı, lamba / hareket / operatör bölgeleri, kalibrasyon */
const ROL_RENK = { yesil: '#2fbf71', sari: '#f5b301', kirmizi: '#e5484d', mavi: '#5b8def', beyaz: '#e8eaee' };
const ARACLAR = { lamba: 'Lamba', hareket: 'Hareket', operator: 'Operatör' };
async function sayfaKamera(kod) {
  const K = S.katalog, yeni = kod === 'yeni';
  let ayar = { ad: '', kod: '', kamera: { tur: 'rtsp', marka: 'hikvision', port: 554, kanal: 1, akis: 'alt', kullanici: 'admin' } };
  if (!yeni) ayar = await api('/api/ayar/' + encodeURIComponent(kod));
  ayar.lambalar = ayar.lambalar || []; ayar.hareket = ayar.hareket || [];
  const bilgi = S.durum.kameralar.find(k => k.kod === kod);
  S.cizim = { ayar, noktalar: [], kare: bilgi?.ayar_karesi || bilgi?.son_kare || null, arac: S.cizim?.arac || 'lamba', rol: S.cizim?.rol || 'yesil', canli: null };
  const k = ayar.kamera || {}, p = { ...K.varsayilan, ...(ayar.durus || {}) }, u = ayar.uretim || {};
  const sayiAlan = (id, etiket, deger, ipucu_, ek = '') => `<div><label title="${h(ipucu_)}">${etiket}</label><input id="${id}" type="number" step="any" min="0" value="${h(deger ?? '')}" ${ek}></div>`;
  $('#sayfa').innerHTML = ust(yeni ? 'Kamera ekle' : ayar.ad || kod, 'lamba · hareket · operatör', '<a class="dug" href="#/ayarlar">← Ayarlar</a><button class="dug ana" data-is="kamera-kaydet">Kaydet</button>')
    + `<div class="izgara iki"><div><div class="kart" id="k-bolgeler">
        <div class="araclar">${Object.entries(ARACLAR).map(([a, ad]) => `<button class="dug kucuk ${S.cizim.arac === a ? 'secili' : ''}" data-is="arac" data-arac="${a}">${ad}</button>`).join('')}
          <select id="b-rol" class="cip" data-degis="rol" title="Lamba rengi" ${S.cizim.arac === 'lamba' ? '' : 'hidden'}>${Object.entries(K.lamba_rolleri).map(([r, x]) => `<option value="${r}" ${S.cizim.rol === r ? 'selected' : ''}>${h(x.ad)}</option>`).join('')}</select>
          <span style="flex:1"></span><button class="dug kucuk ana" data-is="bolge-kapat" title="Köşelere tıklayıp kapatın">Kapat</button><button class="dug kucuk" data-is="bolge-geri" title="Son noktayı sil">↶</button>
          <label class="dug kucuk" style="cursor:pointer;margin:0" title="Kare yoksa bir görüntü seçin">Görüntü<input type="file" accept="image/*" id="kare-dosya" hidden></label></div>
        <div id="cizim-alani"></div><div id="bolge-listesi" style="margin-top:8px"></div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:10px">
          <button class="dug kucuk" data-is="kalibre-pencere" data-tur="lamba" ${yeni ? 'disabled title="Önce kaydedin"' : 'title="O an yanan lambaları işaretleyin; birkaç saniye ölçülür"'}>Lambaları kalibre et</button>
          <button class="dug kucuk" data-is="kalibre-pencere" data-tur="hareket" ${yeni ? 'disabled title="Önce kaydedin"' : 'title="Makine dururken: boştaki titreşim ve ışık oynaması ölçülür"'}>Boştayken kalibre et</button></div></div></div>
      <div><div class="kart form" id="k-baglanti"><div class="et">Bağlantı</div>
        <div class="satir"><div><label>Makine adı</label><input id="k-ad" value="${h(ayar.ad || '')}" placeholder="ör. Torna 3"></div><div><label>Kısa kod</label><input id="k-kod" value="${h(ayar.kod || (yeni ? '' : kod))}" ${yeni ? '' : 'disabled'} placeholder="torna3"></div></div>
        <label>Bağlantı türü</label><select id="k-tur" data-degis="kamera-tur">${[['rtsp', 'IP kamera / kayıt cihazı (RTSP)'], ['onvif', 'ONVIF'], ['http', 'HTTP akışı (MJPEG)'], ['dosya', 'Video dosyası']].map(([t, a]) => `<option value="${t}" ${k.tur === t ? 'selected' : ''}>${a}</option>`).join('')}</select>
        <div data-tur="rtsp"><label>Marka</label><select id="k-marka">${Object.entries(K.markalar).map(([m, a]) => `<option value="${m}" ${k.marka === m && !k.adres ? 'selected' : ''}>${h(a)}</option>`).join('')}<option value="" ${k.adres ? 'selected' : ''}>Diğer (tam adres)</option></select>
          <div class="satir"><div><label>IP adresi</label><input id="k-ip" value="${h(k.ip || '')}"></div><div style="flex:.5"><label>Port</label><input id="k-port" value="${h(k.port ?? 554)}"></div></div>
          <div class="satir"><div><label title="Kayıt cihazında kameranın sırası">Kanal</label><input id="k-kanal" value="${h(k.kanal ?? 1)}"></div><div><label>Akış</label><select id="k-akis"><option value="alt" ${k.akis !== 'ana' ? 'selected' : ''}>Alt (önerilen)</option><option value="ana" ${k.akis === 'ana' ? 'selected' : ''}>Ana</option></select></div></div>
          <div class="satir" style="align-items:flex-end"><div style="flex:.5"><label>NVR kanal sayısı</label><input id="k-kanal-sayisi" type="number" min="2" max="64" placeholder="ör. 8"></div>
            <div><button class="dug kucuk" data-is="nvr-kanallari-ekle" title="Her kanal ayrı makine olarak eklenir">Kanalları ekle</button></div></div></div>
        <div data-tur="rtsp http"><label title="Şifre yerine {sifre} yazın">Tam adres (marka seçiliyse boş)</label><input id="k-adres" value="${h(k.adres || '')}" placeholder="rtsp://{kullanici}:{sifre}@IP:554/...">
          <label>Kullanıcı adı</label><input id="k-kullanici" value="${h(k.kullanici || 'admin')}" autocomplete="off"></div>
        <div data-tur="onvif"><div class="satir"><div><label>Cihaz IP</label><input id="o-ip" value="${h(k.ip || '')}"></div><div style="flex:.5"><label title="Çoğunlukla 80, 8000, 8080 ya da 8899">ONVIF portu</label><input id="o-port" value="${h(k.tur === 'onvif' ? k.port ?? 80 : 80)}"></div>
            <div style="flex:none;align-self:flex-end"><button class="dug kucuk" data-is="onvif-kesfet">Ağda ara</button></div></div>
          <div class="satir"><div><label>Kullanıcı adı</label><input id="o-kullanici" value="${h(k.kullanici || 'admin')}" autocomplete="off"></div>
            <div style="flex:.5"><label>Kanal</label><input id="o-kanal" type="number" min="1" value="${h(k.kanal ?? 1)}"></div>
            <div><label>Akış</label><select id="o-akis"><option value="alt" ${k.akis !== 'ana' ? 'selected' : ''}>Alt</option><option value="ana" ${k.akis === 'ana' ? 'selected' : ''}>Ana</option></select></div></div>
          <label>Profil</label><select id="o-profil"><option value="">Kendiliğinden (tek kanallı kamera)</option>${k.tur === 'onvif' && k.profil ? `<option value="${h(k.profil)}" data-ad="${h(k.profil_ad || '')}" data-kaynak="${h(k.kaynak || '')}" selected>${h(k.profil_ad || k.profil)}</option>` : ''}</select>
          <div class="satir" style="align-items:flex-end;margin-top:8px"><div><label title="Kaydedilmez">Şifre (yalnızca listelemek için)</label><input id="o-sifre" type="password" autocomplete="off"></div>
            <div style="flex:none"><button class="dug kucuk" data-is="onvif-profiller">Profilleri listele</button></div></div>
          <div id="o-sonuc" style="margin-top:8px"></div></div>
        <div data-tur="dosya"><label>Video dosyası (tam yol ya da veri klasörüne göre)</label><input id="k-yol" value="${h(k.yol || '')}" placeholder="videolar/kayit.mp4">
          <label title="Raporda videonun başı bu an sayılır">Kaydın başlangıç zamanı</label><input id="k-baslangic" type="datetime-local" value="${h((k.baslangic || '').slice(0, 16))}"></div>
        <p class="not">Kamera şifresi kaydedilmez; Ayarlar'daki kutuya yazılır.</p></div>
      <div class="kart form" style="margin-top:14px"><div class="et">Durum</div>
        <div class="satir">${sayiAlan('d-debounce', 'Debounce (sn)', p.debounce_sn, 'Yeni durum en az bu kadar sürmeden geçilmez')}${sayiAlan('d-durus', 'Duruş en az (sn)', p.durus_en_az_sn, 'Duruşlar listesine girecek en kısa süre')}${sayiAlan('d-kapali', 'Kapalı sayılma (sn)', p.kapali_sn, 'Lambalar sönük ve hareket yokken bu süreden sonra KAPALI')}</div>
        <div class="satir"><div><label>&nbsp;</label><label class="cip" style="cursor:pointer;margin:0" title="Kaydedilen karelerde kişiler bulanıklaştırılır"><input type="checkbox" id="d-gizle" ${p.kisi_gizle ? 'checked' : ''}> Kişileri gizle</label></div>
          <div><label>&nbsp;</label><label class="cip" style="cursor:pointer;margin:0" title="${h(K.deneysel.cevrim)}"><input type="checkbox" id="d-cevrim" ${p.cevrim ? 'checked' : ''}> Çevrim sayacı <span class="girilen">deneysel</span></label></div>
          ${sayiAlan('d-cevrim-sn', 'En kısa atım (sn)', p.cevrim_en_az_sn, 'Bundan kısa hareket çevrim sayılmaz')}</div>
        <div class="satir">${sayiAlan('u-ideal', 'İdeal çevrim (sn)', u.ideal_cevrim_sn, 'OEE performansı için (girilen)')}<div></div><div></div></div></div></div></div>`;
  kameraTuruGoster(); cizimCiz();
  if (!yeni) canliYenile();
}
function kameraTuruGoster() {
  const t = $('#k-tur').value;
  document.querySelectorAll('[data-tur]').forEach(e => { if (e.tagName === 'DIV') e.style.display = e.dataset.tur.split(' ').includes(t) ? '' : 'none'; });
}
async function canliYenile() {
  const kod = konum().yol.slice(7);
  if (!S.cizim || !kod || kod === 'yeni') return;
  try { S.cizim.canli = await api('/api/canli/' + encodeURIComponent(kod)); } catch (x) { S.cizim.canli = null; }
  document.querySelectorAll('[data-canli]').forEach(e => { e.innerHTML = canliMetni(e.dataset.canli); });
}
function canliMetni(id) {
  const c = S.cizim?.canli;
  if (!c || !c.an) return '';
  const lm = (c.lambalar || []).find(x => x.id === id), hb = (c.hareket || []).find(x => x.id === id);
  if (lm) return `<span class="duzey" title="Motorun son ölçümü">şimdi ${Math.round(lm.v)}/${Math.round(lm.s)} ${lm.yanik ? '● yanık' : '○ sönük'}${lm.yanip_sonuyor ? ' · yanıp sönüyor' : ''}</span>`;
  if (hb) return `<span class="duzey" title="Motorun son ölçümü">şimdi ${hb.puan} / eşik ${hb.esik} ${hb.var ? '● hareket' : ''}</span>`;
  return '';
}
const nokta = p => `${p[0] * 1000},${p[1] * 1000}`;
function cizimCiz() {
  const C = S.cizim, a = C.ayar;
  const poli = (poly, renk, ad, kesik) => `<polygon points="${poly.map(nokta).join(' ')}" fill="${renk}22" stroke="${renk}" stroke-width="2" ${kesik ? 'stroke-dasharray="6 4"' : ''} vector-effect="non-scaling-stroke"><title>${h(ad)}</title></polygon>`;
  const aracRenk = C.arac === 'lamba' ? ROL_RENK[C.rol] : C.arac === 'hareket' ? '#f5b301' : '#5b8def';
  const acik = C.noktalar.length ? `<polyline points="${C.noktalar.map(nokta).join(' ')}" fill="none" stroke="${aracRenk}" stroke-width="2.5" vector-effect="non-scaling-stroke"/>`
    + C.noktalar.map(p => `<line x1="${p[0] * 1000}" y1="${p[1] * 1000}" x2="${p[0] * 1000}" y2="${p[1] * 1000}" stroke="${aracRenk}" stroke-width="9" stroke-linecap="round" vector-effect="non-scaling-stroke"/>`).join('') : '';
  $('#cizim-alani').innerHTML = `<div class="sahne cizim" id="cizim">${C.kare ? `<img src="${h(C.kare)}" alt="" style="filter:none">` : '<div class="bosyazi"><span>Kare yok: Ayarlar\'da <b>Dene</b> ya da <b>Görüntü</b>.</span></div>'}
    <svg viewBox="0 0 1000 1000" preserveAspectRatio="none">${a.lambalar.map(l => poli(l.poly, ROL_RENK[l.rol] || '#fff', l.ad)).join('')}${a.hareket.map(b => poli(b.poly, '#f5b301', b.ad, true)).join('')}
      ${a.operator?.poly?.length ? poli(a.operator.poly, '#5b8def', 'Operatör bölgesi', true) : ''}${acik}</svg></div>`;
  const K = S.katalog;
  const kalMetni = l => l.kal?.kapali ? `<span class="duzey" title="sönük / yanık parlaklık (V)">V ${Math.round(l.kal.kapali.v)}${l.kal.acik ? ' → ' + Math.round(l.kal.acik.v) : ''}</span>` : '<span class="rozet sari">kalibre değil</span>';
  const lamba = (l, i) => `<div class="bolge-satir"><span class="nokta" style="--renk:${ROL_RENK[l.rol]}"></span><input type="text" value="${h(l.ad)}" data-lm="${i}.ad" style="width:110px">
    <select data-lm="${i}.rol">${Object.entries(K.lamba_rolleri).map(([r, x]) => `<option value="${r}" ${l.rol === r ? 'selected' : ''}>${h(x.ad)}</option>`).join('')}</select>
    ${K.lamba_rolleri[l.rol]?.durum ? `<span class="not">→ ${h(dAd(K.lamba_rolleri[l.rol].durum))}</span>` : `<select data-lm="${i}.durum" title="Bu lamba hangi durumu gösterir">${['CALISIYOR', 'BEKLIYOR', 'ARIZA', 'KAPALI'].map(d => `<option value="${d}" ${(l.durum || 'CALISIYOR') === d ? 'selected' : ''}>${h(dAd(d))}</option>`).join('')}</select>`}
    ${kalMetni(l)} <span data-canli="${h(l.id)}">${canliMetni(l.id)}</span><span style="flex:1"></span><button class="dug kucuk tehlike" data-is="bolge-sil" data-tur="lambalar" data-i="${i}">×</button></div>`;
  const hareket = (b, i) => `<div class="bolge-satir"><span class="nokta" style="--renk:#f5b301"></span><input type="text" value="${h(b.ad)}" data-hb="${i}.ad" style="width:110px">
    <span class="not" title="Boş: kalibrasyondan">eşik</span><input type="number" step="0.1" min="0" value="${h(b.esik ?? '')}" data-hb="${i}.esik" placeholder="${b.kal ? b.kal.esik.toFixed(2) : 'oto'}" style="width:70px;border:1px solid var(--cizgi2);border-radius:7px;padding:4px 7px;background:var(--zemin)">
    ${b.kal ? `<span class="duzey" title="Boştaki ortalama · hesaplanan eşik">boşta ${b.kal.ort.toFixed(2)} → ${b.kal.esik.toFixed(2)}</span>` : '<span class="rozet sari">kalibre değil</span>'} <span data-canli="${h(b.id)}">${canliMetni(b.id)}</span>
    <span style="flex:1"></span><button class="dug kucuk tehlike" data-is="bolge-sil" data-tur="hareket" data-i="${i}">×</button></div>`;
  const op = a.operator?.poly?.length ? `<div class="bolge-satir"><span class="nokta" style="--renk:#5b8def"></span><b>Operatör bölgesi</b><span class="not">kişi ayakları ya da ortası bu alanda → BEKLİYOR</span><span style="flex:1"></span><button class="dug kucuk tehlike" data-is="bolge-sil" data-tur="operator">×</button></div>` : '';
  $('#bolge-listesi').innerHTML = a.lambalar.map(lamba).join('') + a.hareket.map(hareket).join('') + op
    || '<div class="not">Işık kulesindeki her lambanın üstüne bir <b>Lamba</b>, dönen ya da gidip gelen parçaya <b>Hareket</b>, operatörün durduğu yere <b>Operatör</b> çizin.</div>';
}
function yeniId(liste, on) { let n = liste.length + 1; while (liste.some(x => x.id === on + n)) n++; return on + n; }
function kameraFormu() {
  const C = S.cizim, v = id => $('#' + id)?.value.trim() ?? '', s = id => { const x = parseFloat(v(id)); return isNaN(x) ? undefined : x; };
  const tur = v('k-tur');
  const kamera = { tur };
  if (tur === 'rtsp') {
    if (v('k-adres')) Object.assign(kamera, { adres: v('k-adres') });
    else Object.assign(kamera, { marka: v('k-marka') || 'hikvision', ip: v('k-ip'), port: +v('k-port') || 554, kanal: +v('k-kanal') || 1, akis: v('k-akis') });
    kamera.kullanici = v('k-kullanici') || 'admin';
  } else if (tur === 'onvif') {
    Object.assign(kamera, { ip: v('o-ip'), port: +v('o-port') || 80, kullanici: v('o-kullanici') || 'admin', kanal: +v('o-kanal') || 1, akis: v('o-akis') });
    const secili = $('#o-profil').selectedOptions[0];
    if (secili?.value) Object.assign(kamera, { profil: secili.value, profil_ad: secili.dataset.ad || secili.textContent }, secili.dataset.kaynak ? { kaynak: secili.dataset.kaynak } : {});
  } else if (tur === 'http') Object.assign(kamera, { adres: v('k-adres'), kullanici: v('k-kullanici') || 'admin' });
  else { kamera.yol = v('k-yol'); if (v('k-baslangic')) kamera.baslangic = v('k-baslangic') + ':00'; }
  const durus = { ...(C.ayar.durus || {}), kisi_gizle: $('#d-gizle').checked, cevrim: $('#d-cevrim').checked };
  for (const [id, a] of [['d-debounce', 'debounce_sn'], ['d-durus', 'durus_en_az_sn'], ['d-kapali', 'kapali_sn'], ['d-cevrim-sn', 'cevrim_en_az_sn']]) { const x = s(id); if (x != null) durus[a] = x; }
  const uretim = { ...(C.ayar.uretim || {}) };
  if (s('u-ideal') != null) uretim.ideal_cevrim_sn = s('u-ideal'); else delete uretim.ideal_cevrim_sn;
  return { ...C.ayar, ad: v('k-ad') || v('k-kod'), kod: v('k-kod'), kamera, durus, uretim };
}
async function kameraKaydet(yonlen = true) {
  const ayar = kameraFormu();
  if (!ayar.kod) throw new Error('Kısa kod yazın (ör. torna3).');
  const yeni = konum().yol === 'kamera/yeni';
  const r = await api('/api/ayar', yeni ? { ayar, yeni: true } : { ayar });
  await durumAl();
  if (yonlen) { bildir(['Kaydedildi.', ...(r.notlar || [])].join(' ')); git(yeni ? 'kamera/' + r.kod : 'ayarlar'); }
  return r;
}
function kalibrePenceresi(tur) {
  const C = S.cizim, dosya = $('#k-tur').value === 'dosya';
  const liste = tur === 'lamba' ? C.ayar.lambalar : C.ayar.hareket;
  if (!liste.length) return bildir(tur === 'lamba' ? 'Önce bir lamba çizin.' : 'Önce bir hareket bölgesi çizin.');
  const sifre = S.durum.kameralar.find(k => k.kod === C.ayar.kod)?.sifre;
  $('#katman').innerHTML = `<div class="perde"><div class="pencere form"><h2 style="margin:0 0 6px">${tur === 'lamba' ? 'Lamba kalibrasyonu' : 'Boştayken kalibrasyon'}</h2>
    ${tur === 'lamba' ? `<p class="not">Şu an <b>yanan</b> lambaları işaretleyin. Öbürleri sönük kaydedilir. Her lamba için biri yanarken biri sönükken iki kez yapmak en iyisidir.</p>
      <div class="etiketler">${C.ayar.lambalar.map(l => `<label class="cip" style="cursor:pointer;margin:0"><input type="checkbox" data-yanik="${h(l.id)}"><i class="nokta" style="--renk:${ROL_RENK[l.rol]}"></i>${h(l.ad)}</label>`).join('')}</div>`
      : '<p class="not">Makine <b>dururken</b> (ışık ve titreşim olağan) birkaç saniye ölçülür; eşik boştaki oynamanın üstüne konur.</p>'}
    ${dosya ? '<label>Videonun kaçıncı saniyesi</label><input type="number" id="kal-an" min="0" step="0.5" value="0">' : ''}
    ${sifre ? '<label>Kamera şifresi</label><input type="password" id="kal-sifre" autocomplete="off">' : ''}
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px"><button class="dug" data-is="katman-kapat">Vazgeç</button><button class="dug ana" data-is="kalibre-baslat" data-tur="${tur}">Ölç ve kaydet</button></div></div></div>`;
}

/* ------------------------------------------------------------ olaylar (tıklama / değişiklik) */
const IS = {
  'studio-kurulum': async e => {
    const tur = e.dataset.tur;
    if (tur === 'kur' && !confirm('Resmî AugeLab Studio kurucusu indirilsin ve çalıştırılsın mı?')) return;
    await api('/api/studio/' + tur, {});
    await durumAl();
    await ciz();
  },
  'model-indir': async () => { await api('/api/model/indir', {}); await durumAl(); shCiz(); },
  'sihirbaz-ac': () => sihirbazAc(),
  'sihirbaz-kapat': () => sihirbazKapat(),
  'hesap-ac': () => {
    const url = S.durum?.hesap_url || 'https://account.augelab.com/';
    if (!window.open(url, 'augelab-hesap', 'width=560,height=820')) window.open(url, '_blank');
  },
  'katman-kapat': () => { $('#katman').innerHTML = ''; },
  'karo-ac': e => { S.kamera = e.dataset.kod; git('raporlar'); },
  'etiketle': async e => {
    const secili = e.classList.contains('secili');
    await api('/api/durus/etiket', { idler: [+e.dataset.id], etiket: secili ? null : e.dataset.etiket });
    e.parentElement.querySelectorAll('button').forEach(b => b.classList.toggle('secili', !secili && b === e));
    durumAl().then(rayCiz);
  },
  'kalite-pencere': e => kalitePenceresi(e.dataset.kod),
  'kalite-kaydet': async e => {
    await api('/api/kalite', { kod: e.dataset.kod, tarih: $('#q-tarih').value, vardiya: $('#q-vardiya').value, toplam: $('#q-toplam').value === '' ? null : +$('#q-toplam').value, hatali: +$('#q-hatali').value || 0 });
    $('#katman').innerHTML = ''; bildir('Kaydedildi.'); ciz();
  },
  'plan-ekle': e => { planOku(); (S.plan.gunler[e.dataset.g] ||= []).push({ ad: '', bas: '08:00', bit: '17:00', molalar: [] }); sayfaVardiya(); },
  'plan-sil': e => { planOku(); S.plan.gunler[e.dataset.g].splice(+e.dataset.v, 1); sayfaVardiya(); },
  'plan-mola': e => { planOku(); S.plan.gunler[e.dataset.g][+e.dataset.v].molalar.push({ bas: '12:00', bit: '12:30' }); sayfaVardiya(); },
  'plan-mola-sil': e => { planOku(); S.plan.gunler[e.dataset.g][+e.dataset.v].molalar.splice(+e.dataset.m, 1); sayfaVardiya(); },
  'plan-kopyala': () => { planOku(); const pzt = S.plan.gunler[0] || []; for (const g of [1, 2, 3, 4]) S.plan.gunler[g] = JSON.parse(JSON.stringify(pzt)); sayfaVardiya(); },
  'plan-kaydet': async () => { planOku(); await api('/api/genel', { vardiya_plani: S.plan }); await durumAl(); S.plan = planKopya(); bildir('Vardiya planı kaydedildi.'); sayfaVardiya(); },
  'ornek': async () => { await api('/api/is/ornek', {}); await durumAl(); git('ayarlar'); },
  'is': async e => {
    const sifre = document.querySelector(`[data-sifre="${e.dataset.kod}"]`);
    await api('/api/is/' + e.dataset.tur, { kod: e.dataset.kod, sifre: sifre ? sifre.value : undefined });
    await durumAl(); ciz();
  },
  'is-durdur': async () => { await api('/api/is/durdur', {}); await durumAl(); ciz(); },
  'izleme-durdur': async e => {
    if (!confirm(`${e.dataset.ad}: izleme durdurulsun mu? Program açılınca da başlamaz.`)) return;
    await api('/api/izleme/durdur', { kod: e.dataset.kod }); bildir('İzleme durduruluyor.'); await durumAl(); ciz();
  },
  'kamera-sil': async e => { if (confirm(`"${e.dataset.ad}" ve bütün kayıtları silinsin mi? Geri alınamaz.`)) { await api('/api/ayar/sil', { kod: e.dataset.kod }); await durumAl(); ciz(); } },
  'klasor': () => api('/api/klasor', {}),
  'kapat': async () => { if (confirm('Program kapatılsın mı? İzlemeler durur; açılınca kendiliğinden başlar.')) { await api('/api/kapat', {}); document.body.innerHTML = '<div style="padding:40px;font:16px Segoe UI;color:#e8eaee">Duruş Kamera kapatıldı.</div>'; } },
  'genel-kaydet': async () => {
    await api('/api/genel', { tesis: $('#tesis').value, nedenler: $('#nedenler').value.split('\n').map(x => x.trim()).filter(Boolean) });
    bildir('Kaydedildi.'); await durumAl();
  },
  'baglanti-pencere': e => baglantiPenceresi(+e.dataset.i),
  'baglanti-kaydet': async e => {
    const liste = [...S.durum.genel.baglantilar], i = +e.dataset.i, b = baglantiFormu();
    if (i >= 0) liste[i] = b; else liste.push(b);
    await api('/api/genel', { baglantilar: liste }); $('#katman').innerHTML = ''; bildir('Çıkış kaydedildi.'); await durumAl(); ciz();
  },
  'baglanti-sil': async e => {
    const liste = [...S.durum.genel.baglantilar];
    if (!confirm(`"${liste[+e.dataset.i].ad}" çıkışı silinsin mi?`)) return;
    liste.splice(+e.dataset.i, 1); await api('/api/genel', { baglantilar: liste }); await durumAl(); ciz();
  },
  'baglanti-dene': async e => {
    const b = e.dataset.i === 'form' ? baglantiFormu() : S.durum.genel.baglantilar[+e.dataset.i];
    if (!b.token) delete b.token;
    bildir('Deneme iletisi gönderiliyor…');
    const r = await api('/api/baglanti/dene', { baglanti: b });
    bildir(r.tamam ? `${b.ad || 'Çıkış'}: ${r.mesaj}` : `Gönderilemedi: ${r.mesaj}`);
  },
  'anahtar-yenile': async () => { if (confirm('Yeni anahtar üretilsin mi? Eski anahtarı kullanan sistemler okuyamaz.')) { await api('/api/genel', { anahtar_yenile: true }); await durumAl(); ciz(); } },
  'arac': e => { S.cizim.arac = e.dataset.arac; S.cizim.noktalar = []; document.querySelectorAll('[data-is="arac"]').forEach(b => b.classList.toggle('secili', b === e)); $('#b-rol').hidden = S.cizim.arac !== 'lamba'; cizimCiz(); },
  'bolge-kapat': () => {
    const C = S.cizim, a = C.ayar;
    if (C.noktalar.length < 3) return bildir('En az üç köşe gerekir.');
    const poly = C.noktalar.map(p => [+p[0].toFixed(4), +p[1].toFixed(4)]);
    if (C.arac === 'lamba') a.lambalar.push({ id: yeniId(a.lambalar, 'l'), ad: S.katalog.lamba_rolleri[C.rol].ad, rol: C.rol, poly, ...(S.katalog.lamba_rolleri[C.rol].durum ? {} : { durum: 'CALISIYOR' }) });
    else if (C.arac === 'hareket') a.hareket.push({ id: yeniId(a.hareket, 'h'), ad: `Hareket ${a.hareket.length + 1}`, poly, esik: null });
    else a.operator = { poly };
    C.noktalar = []; cizimCiz();
  },
  'bolge-geri': () => { S.cizim.noktalar.pop(); cizimCiz(); },
  'bolge-sil': e => { const a = S.cizim.ayar; if (e.dataset.tur === 'operator') a.operator = null; else a[e.dataset.tur].splice(+e.dataset.i, 1); cizimCiz(); },
  'kamera-kaydet': () => kameraKaydet(true),
  'kalibre-pencere': e => kalibrePenceresi(e.dataset.tur),
  'kalibre-baslat': async e => {
    const tur = e.dataset.tur;
    const yanik = [...document.querySelectorAll('[data-yanik]')].filter(x => x.checked).map(x => x.dataset.yanik);
    const an = +($('#kal-an')?.value || 0), sifre = $('#kal-sifre')?.value;
    await kameraKaydet(false);  // çizilen bölgeler önce kaydedilir: kalibrasyon kayıtlı ayardan ölçer
    $('#katman').innerHTML = '';
    await api('/api/kalibre', { kod: S.cizim.ayar.kod, tur, yanik, an, sifre });
    S.kalibrasyon = S.cizim.ayar.kod;
    bildir('Ölçülüyor…'); await durumAl();
  },
};
/* Kayıt cihazının kanalları: formdaki bağlantı, her kanal için ayrı bir kamera olarak kaydedilir (lamba ve hareket bölgeleri sonradan çizilir). */
async function kanallariEkle(kanallar, profiller) {
  const taban = kameraFormu();
  if (!taban.kod) return bildir('Önce kısa kodu yazın (ör. nvr1): kanallar nvr1-k1, nvr1-k2… olarak eklenir.');
  if (!taban.kamera.ip) return bildir('Önce kayıt cihazının IP adresini yazın.');
  if (!kanallar.length || kanallar.length > 64) return bildir('Kanal sayısı 2 ile 64 arasında olmalı.');
  const kodlar = kanallar.map(n => `${taban.kod}-k${n}`);
  const varolan = kodlar.filter(k => (S.durum.kameralar || []).some(c => c.kod === k));
  if (varolan.length) return bildir(`Bu kodlarla kamera zaten var: ${varolan.join(', ')}. Üstlerine yazılmaz; başka bir kısa kod yazın.`);
  if (!confirm(`${kanallar.length} kanal ayrı kameralar olarak eklenecek: ${kodlar[0]} … ${kodlar[kodlar.length - 1]}. Bölgeler her kamerada ayrıca çizilir. Devam edilsin mi?`)) return;
  try {  // sunucu kanalların ayarını üretir (ONVIF'te profil ve kaynak belirteçleriyle) ve hepsini tek işlemde oluşturur: ya hepsi eklenir ya hiçbiri
    const r = await api('/api/ayar/kanallar', { taban, kanallar, ...(profiller ? { profiller } : {}) });
    bildir(`${r.kodlar.length} kanal eklendi.`);
  } catch (x) { await durumAl(); return bildir(x.message); }
  await durumAl(); git('ayarlar');
}
Object.assign(IS, {
  'nvr-kanallari-ekle': () => { const n = +$('#k-kanal-sayisi').value; return kanallariEkle(n >= 2 && n <= 64 ? Array.from({ length: n }, (_, i) => i + 1) : []); },
  'onvif-kesfet': async () => {
    $('#o-sonuc').innerHTML = '<div class="not">Ağda ONVIF cihazı aranıyor (yaklaşık 3 saniye)…</div>';
    const d = await api('/api/onvif/kesfet', {}).catch(x => ({ hata: x.message }));
    $('#o-sonuc').innerHTML = d.hata ? `<div class="not">${h(d.hata)}</div>` : d.cihazlar.length
      ? `<table>${d.cihazlar.map(c => `<tr><td><b>${h(c.ip)}</b>:${c.port}<div class="not">${h([c.ad, c.model].filter(Boolean).join(' · ') || 'ONVIF cihazı')}</div></td><td style="text-align:right"><button class="dug kucuk" data-is="onvif-cihaz-sec" data-ip="${h(c.ip)}" data-port="${c.port}">Seç</button></td></tr>`).join('')}</table>`
      : '<div class="not">Bu ağda yanıt veren ONVIF cihazı bulunamadı. Cihaz başka bir ağdaysa ya da keşfe kapalıysa IP adresini elle yazın.</div>';
  },
  'onvif-cihaz-sec': e => { $('#o-ip').value = e.dataset.ip; $('#o-port').value = e.dataset.port; $('#o-sonuc').innerHTML = '<div class="not">Cihaz seçildi. Kullanıcı adını ve şifreyi yazıp kanalları listeleyin.</div>'; },
  'onvif-profiller': async () => {
    $('#o-sonuc').innerHTML = '<div class="not">Cihaza bağlanılıyor…</div>';
    const d = await api('/api/onvif/profiller', { ip: $('#o-ip').value.trim(), port: +$('#o-port').value || 80, kullanici: $('#o-kullanici').value.trim() || 'admin', sifre: $('#o-sifre').value }).catch(x => ({ hata: x.message }));
    if (d.hata) { $('#o-sonuc').innerHTML = `<div class="uyari-seridi" style="margin:0">${h(d.hata)}</div>`; return; }
    S.onvifProfiller = d.profiller;
    const kanallar = [...new Set(d.profiller.map(p => p.kanal))];
    const cihaz = [d.cihaz?.uretici, d.cihaz?.model].filter(Boolean).join(' ');
    $('#o-sonuc').innerHTML = `<div class="not" style="margin-bottom:4px">${h(cihaz || 'Cihaz')} · ${kanallar.length} kanal · ${d.profiller.length} profil</div>
      <table>${d.profiller.map(p => `<tr><td>Kanal ${p.kanal}</td><td><b>${h(p.ad || p.belirtec)}</b><div class="not">${h(p.kodlama)} ${p.en}×${p.boy}</div></td>
        <td style="text-align:right"><button class="dug kucuk" data-is="onvif-profil-sec" data-belirtec="${h(p.belirtec)}" data-kanal="${p.kanal}" data-kaynak="${h(p.kaynak)}" data-ad="${h(`Kanal ${p.kanal} · ${p.ad || p.belirtec} · ${p.kodlama} ${p.en}×${p.boy}`)}">Seç</button></td></tr>`).join('')}</table>
      ${kanallar.length > 1 ? `<p style="margin:8px 0 0"><button class="dug kucuk" data-is="onvif-kanallari-ekle" data-kanallar="${kanallar.join(',')}">${kanallar.length} kanalı ayrı kameralar olarak ekle</button></p>` : ''}`;
  },
  'onvif-profil-sec': e => {
    const s = $('#o-profil');
    [...s.options].filter(o => o.value).forEach(o => o.remove());
    const o = new Option(e.dataset.ad, e.dataset.belirtec, true, true);
    o.dataset.ad = e.dataset.ad;
    o.dataset.kaynak = e.dataset.kaynak || '';
    s.add(o);
    $('#o-kanal').value = e.dataset.kanal;
    bildir('Profil seçildi. Kaydet\'e basınca kamera bu profille bağlanır.');
  },
  'onvif-kanallari-ekle': e => kanallariEkle(e.dataset.kanallar.split(',').map(Number), S.onvifProfiller || []),
});
document.addEventListener('click', async ev => {
  const e = ev.target.closest('[data-is]');
  if (e) { ev.preventDefault(); try { await IS[e.dataset.is](e); } catch (x) { bildir(x.message); } return; }
  const c = ev.target.closest('#cizim');
  if (c && S.cizim) {
    const r = c.getBoundingClientRect();
    S.cizim.noktalar.push([Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (ev.clientY - r.top) / r.height))]);
    cizimCiz();
  }
});
document.addEventListener('change', ev => {
  const e = ev.target, d = e.dataset.degis;
  if (d === 'donem') { if (+e.value) { S.gun = +e.value; S.tarih = ''; } ciz(); }
  else if (d === 'tarih') { S.tarih = e.value; ciz(); }
  else if (d === 'kamera') { S.kamera = e.value; ciz(); }
  else if (d === 'vardiya') { S.vardiya = e.value; ciz(); }
  else if (d === 'etiketsiz') { S.etiketsiz = e.checked; ciz(); }
  else if (d === 'kamera-tur') kameraTuruGoster();
  else if (d === 'rol') { S.cizim.rol = e.value; cizimCiz(); }
  else if (d === 'baglanti-tur') baglantiPenceresi(+e.dataset.i, e.value);
  else if (d === 'ag-erisimi') api('/api/genel', { ag_erisimi: e.checked }).then(durumAl).then(ciz).catch(x => bildir(x.message));
  else if (e.dataset.not) api('/api/durus/etiket', { idler: [+e.dataset.not], etiket: e.closest('tr').querySelector('.etiketler .secili')?.dataset.etiket || null, not: e.value }).then(() => bildir('Not kaydedildi.')).catch(x => bildir(x.message));
  else if (e.dataset.lm) { const [i, a] = e.dataset.lm.split('.'); S.cizim.ayar.lambalar[+i][a] = e.value; if (a === 'rol') cizimCiz(); }
  else if (e.dataset.hb) { const [i, a] = e.dataset.hb.split('.'); S.cizim.ayar.hareket[+i][a] = a === 'esik' ? (e.value === '' ? null : +e.value) : e.value; }
  else if (e.id === 'kare-dosya' && e.files[0]) { const o = new FileReader(); o.onload = () => { S.cizim.kare = o.result; cizimCiz(); }; o.readAsDataURL(e.files[0]); }
});
document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && $('#katman').innerHTML) IS['katman-kapat'](); });

/* ------------------------------------------------------------ yönlendirme */
let durumIstegi = null;
function durumAl() {
  // Aynı anda tek durum isteği: süren bir istek varsa onu bekle (yoklamalar üst üste yığılmasın).
  if (!durumIstegi) durumIstegi = durumuYenile().finally(() => { durumIstegi = null; });
  return durumIstegi;
}
async function durumuYenile() {
  const modelEksikti = S.durum?.model_indirme?.eksik;
  S.durum = await api('/api/durum');
  S.alindi = Date.now();
  rayCiz();
  studioOtoDene(S.durum);
  document.querySelectorAll('[data-studio-kurulum]').forEach(e => { e.outerHTML = studioUyarisi(); });
  document.querySelectorAll('[data-model-indirme]').forEach(e => { e.outerHTML = modelIndirmeSeridi(); });
  if (modelEksikti && !S.durum.model_indirme?.eksik) {
    S.katalog = await api('/api/katalog');
    bildir('Algılama modeli indirildi ve doğrulandı.');
  }
  sihirbazIzle();
}
async function ciz() {
  const { yol } = konum();
  rayCiz();
  $('#katman').innerHTML = '';
  if (yol !== 'vardiya') S.plan = null;
  try {
    if (yol === '') await sayfaKontrol();
    else if (yol === 'duruslar') await sayfaDuruslar();
    else if (yol === 'raporlar') await sayfaRaporlar();
    else if (yol === 'vardiya') sayfaVardiya();
    else if (yol === 'ayarlar') await sayfaAyarlar();
    else if (yol.startsWith('kamera/')) await sayfaKamera(decodeURIComponent(yol.slice(7)));
    else git('');
  } catch (x) { $('#sayfa').innerHTML = `<div class="bos-durum"><h3>Sayfa açılamadı</h3><p>${h(x.message)}</p></div>`; }
}
async function nabiz() {
  try {
    const once = S.durum?.is, oncekiIzleme = S.durum?.izlemeler || {};
    const imza = k => (k || []).map(x => `${x.kod}:${x.durum}:${x.bugun?.durus_sayisi}`).join(',');
    const oncekiImza = imza(S.durum?.kameralar);
    await durumAl();
    for (const [kod, i] of Object.entries(S.durum.izlemeler || {})) {
      const once_ = oncekiIzleme[kod];
      if (once_ && once_.hal !== 'mudahale' && i.hal === 'mudahale') bildir(`${kameraAdi(kod)}: ilgilenmeniz gerekiyor. ${(i.satirlar || []).slice(-1)[0] || ''}`);
      else if (once_?.hal === 'izleniyor' && i.hal !== 'izleniyor' && i.durum === 'hata') bildir(`${kameraAdi(kod)}: izleme hata verdi. ${(i.satirlar || []).slice(-1)[0] || ''}`);
    }
    const simdi = S.durum.is, yol = konum().yol, katmanAcik = !!document.querySelector('.perde');
    if (yol === 'ayarlar' && simdi) { const k = $('#is-karti'); if (k) { k.innerHTML = isKarti(); const y = $('#kayit'); if (y) y.scrollTop = y.scrollHeight; } }
    if (yol === 'ayarlar') izlemeleriYenile();
    if (yol === '' && oncekiImza !== imza(S.durum.kameralar)) karolariYenile();
    if (yol.startsWith('kamera/')) canliYenile();
    const bitti = once?.durum === 'calisiyor' && simdi?.durum !== 'calisiyor';
    if (bitti) {
      bildir(`${simdi.baslik}: ${{ bitti: 'bitti', hata: 'hata verdi', durduruldu: 'durduruldu' }[simdi.durum] || simdi.durum}.`);
      if (simdi.tur === 'kalibrasyon' && yol.startsWith('kamera/') && !katmanAcik) await ciz();
      else if (!yol.startsWith('kamera/') && !katmanAcik) await ciz();
      if (simdi.tur === 'test' && simdi.durum === 'bitti' && simdi.sonuc?.kare && !katmanAcik) karePenceresi(simdi.sonuc);
    }
  } catch (x) { /* program kapanmış olabilir */ }
}
function karePenceresi(sonuc) {
  $('#katman').innerHTML = `<div class="perde"><div class="pencere" style="width:min(820px,100%)"><h2 style="margin:0 0 10px">Bağlantı kuruldu</h2>
    <img src="${h(sonuc.kare)}" alt="" style="width:100%;border-radius:12px;display:block;background:#07080a">
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px"><button class="dug" data-is="katman-kapat">Kapat</button><a class="dug ana" href="#/kamera/${h(sonuc.kod)}">Bölge çiz</a></div></div></div>`;
}
window.addEventListener('hashchange', ciz);
(async () => {
  try {
    [S.durum, S.katalog] = await Promise.all([api('/api/durum'), api('/api/katalog')]);
    S.alindi = Date.now();
    await ciz();
    setInterval(nabiz, 2500);
    setInterval(sayaclariYenile, 1000);
  } catch (x) { $('#sayfa').innerHTML = `<div class="bos-durum"><h3>Program yanıt vermiyor</h3><p>${h(x.message)}</p></div>`; }
})();
