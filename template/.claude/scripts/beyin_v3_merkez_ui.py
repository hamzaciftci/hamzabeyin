"""Script and style of the HamzaBeyin control center (beyin_v3_merkez.py), shipped as Python text.

The write forms (add or supersede a decision, add or update an idea, record an automation run)
are built only when the panel is not read-only, post through BeyinWeb.api (X-Beyin-CSRF) with the
active firm filter as `suzgec`, and send back the sha256 the list showed for every change.

Loaded by the local panel as same-origin /merkez.js and /merkez.css after its own app.js, so the
strict CSP needs nothing inline. The script reuses window.BeyinWeb (api with CSRF, el, bosalt,
bildir, zaman, gorunumEkle) and builds every node with textContent: vault text never becomes
markup. Nothing loads from the network; the only outbound links are obsidian://open URIs the
server builds for a record's own vault path. The style follows the panel's palette in dark mode
and switches the same variables to a light palette under prefers-color-scheme: light.
"""

MERKEZ_CSS = r"""
@media (prefers-color-scheme: light) {
  :root { --zemin: #f6f7f9; --panel: #ffffff; --panel-2: #eef1f4; --cizgi: #d5dbe1; --metin: #1b1f24;
    --soluk: #5a636e; --limon: #7c5f00; --limon-koyu: #634c00; --yesil: #1a7f37; --kirmizi: #b42318; --mavi: #1f5fbf; }
  .kapandi { background: rgba(246, 247, 249, .95); }
  .mz-kart.vurgu { background: #fffbe6; }
}
.mz-secici { display: flex; flex-direction: column; gap: 4px; color: var(--soluk); font-size: 12px; }
.mz-secici select { width: 100%; }
.mz-nav-baslik { color: var(--soluk); font-size: 11px; text-transform: uppercase; letter-spacing: .06em; padding: 10px 10px 2px; }
.mz-ust { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.mz-ust .aciklama { max-width: 70ch; }
.mz-kapsam { font-size: 12px; color: var(--soluk); }
.mz-kartlar { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 10px; margin: 4px 0 20px; }
.mz-kart { background: var(--panel); border: 1px solid var(--cizgi); border-radius: 8px; padding: 12px 14px; display: flex;
  flex-direction: column; gap: 4px; text-decoration: none; color: inherit; min-width: 0; }
a.mz-kart:hover, a.mz-kart:focus-visible { border-color: var(--limon); outline: none; }
.mz-kart .etiket { color: var(--soluk); font-size: 11px; text-transform: uppercase; letter-spacing: .05em; }
.mz-kart .deger { font-family: var(--mono); font-size: 24px; font-weight: 650; line-height: 1.1; }
.mz-kart .deger.metin { font-family: var(--yazi); font-size: 16px; overflow-wrap: anywhere; }
.mz-kart .alt-bilgi { color: var(--soluk); font-size: 12px; overflow-wrap: anywhere; }
.mz-kart.vurgu { border-color: var(--limon); }
.mz-izgara { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 18px; align-items: start; }
.mz-bolum { margin-bottom: 22px; min-width: 0; }
.mz-bolum > h2 { display: flex; align-items: center; gap: 8px; }
.mz-bolum > h2 .rozet { font-weight: 400; }
.mz-liste { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.mz-oge { background: var(--panel); border: 1px solid var(--cizgi); border-radius: 8px; padding: 10px 12px; min-width: 0; }
.mz-oge-ust { display: flex; gap: 6px 8px; align-items: center; flex-wrap: wrap; }
.mz-oge-ust strong { overflow-wrap: anywhere; margin-right: 2px; }
.mz-oge-bilgi { display: flex; gap: 4px 12px; flex-wrap: wrap; color: var(--soluk); font-size: 12px; margin-top: 4px; }
.mz-oge-bilgi b { color: var(--metin); font-weight: 600; }
.mz-oge .ozet { margin-top: 6px; color: var(--metin); }
.mz-eylemler { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 8px; }
.mz-eylemler button { padding: 3px 10px; font-size: 12px; }
.mz-yol { font-family: var(--mono); font-size: 11px; color: var(--soluk); overflow-wrap: anywhere; }
.mz-obsidian { font-size: 12px; }
.rozet.mz-firma { color: var(--mavi); border-color: var(--mavi); }
.rozet.mz-kati { color: var(--kirmizi); border-color: var(--kirmizi); }
.rozet.mz-tur { color: var(--metin); }
a.rozet { text-decoration: none; }
a.rozet:hover { border-color: var(--limon); color: var(--limon); }
.mz-zincir { margin-top: 6px; font-size: 12px; color: var(--soluk); display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.mz-zincir button { background: transparent; color: var(--limon); border: 1px dashed var(--cizgi); padding: 1px 8px; font-weight: 500; font-size: 12px; }
.mz-saglik { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
.mz-saglik li { background: var(--panel); border: 1px solid var(--cizgi); border-radius: 8px; padding: 10px 12px; display: grid;
  grid-template-columns: 120px 1fr; gap: 4px 12px; align-items: baseline; }
.mz-saglik li > span:first-child { color: var(--soluk); font-size: 12px; text-transform: uppercase; letter-spacing: .04em; }
.mz-sutunlar { display: grid; grid-auto-flow: column; grid-auto-columns: minmax(230px, 1fr); gap: 10px; overflow-x: auto; padding-bottom: 8px; }
.mz-sutun { background: var(--panel-2); border: 1px solid var(--cizgi); border-radius: 8px; padding: 10px; min-height: 100px; }
.mz-sutun h3 { margin: 0 0 8px; font-size: 12px; color: var(--soluk); text-transform: uppercase; letter-spacing: .05em;
  display: flex; justify-content: space-between; }
.mz-geri { display: inline-block; margin-bottom: 8px; font-size: 13px; }
.mz-metin { background: var(--panel); border: 1px solid var(--cizgi); border-radius: 8px; padding: 12px; white-space: pre-wrap;
  overflow-wrap: anywhere; font-family: var(--mono); font-size: 12px; max-height: 40vh; overflow: auto; margin: 0; }
.mz-hata { background: var(--panel); border: 1px solid var(--kirmizi); border-radius: 8px; padding: 12px; display: flex; gap: 10px;
  align-items: center; flex-wrap: wrap; }
.mz-hata strong { color: var(--kirmizi); }
.mz-iskelet { display: grid; gap: 10px; }
.mz-iskelet div { height: 58px; border-radius: 8px; background: var(--panel); border: 1px solid var(--cizgi); animation: mz-nabiz 1.2s ease-in-out infinite; }
@keyframes mz-nabiz { 50% { opacity: .45; } }
@media (prefers-reduced-motion: reduce) { .mz-iskelet div { animation: none; } }
dialog.mz-dialog { background: var(--panel); color: var(--metin); border: 1px solid var(--cizgi); border-radius: 10px; padding: 0;
  width: min(820px, calc(100vw - 32px)); max-height: calc(100vh - 48px); }
dialog.mz-dialog::backdrop { background: rgba(0, 0, 0, .45); }
.mz-dialog-ust { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 12px 14px;
  border-bottom: 1px solid var(--cizgi); position: sticky; top: 0; background: var(--panel); }
.mz-dialog-ust strong { overflow-wrap: anywhere; }
.mz-dialog pre { margin: 0; padding: 14px; white-space: pre-wrap; overflow-wrap: anywhere; font-family: var(--mono); font-size: 12px; }
.mz-filtre { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 12px; }
.mz-filtre label { display: flex; gap: 6px; align-items: center; color: var(--soluk); font-size: 12px; }
form.form.mz-yazma { margin: 8px 0 0; padding: 10px; background: var(--panel-2); }
form.form.mz-yazma textarea { resize: vertical; }
.mz-yazma .mz-dugmeler { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; grid-column: 1 / -1; }
.mz-yazma .mz-ipucu { color: var(--soluk); font-size: 12px; grid-column: 1 / -1; margin: 0; }
.mz-ekle { margin-bottom: 14px; }
@media (max-width: 760px) {
  main { padding: 16px; }
  .yan { gap: 10px; padding: 12px 16px; }
  .yan nav { flex-direction: row; flex-wrap: wrap; gap: 4px; }
  .yan nav a { padding: 5px 9px; border: 1px solid var(--cizgi); }
  .mz-nav-baslik { display: none; }
  .yan .alt { flex-direction: row; flex-wrap: wrap; align-items: center; }
  .mz-izgara { grid-template-columns: 1fr; }
  .mz-saglik li { grid-template-columns: 1fr; }
  .mz-kartlar { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
"""

MERKEZ_JS = r"""
'use strict';
(function () {
  const B = window.BeyinWeb;
  if (!B) { return; }
  const el = B.el, bosalt = B.bosalt, api = B.api, bildir = B.bildir, zaman = B.zaman;
  const TUR = { firma: 'Firma', proje: 'Proje', karar: 'Karar', fikir: 'Fikir', arastirma: 'Araştırma', otomasyon: 'Otomasyon', gorev: 'Görev' };
  const KARAR = { aktif: 'Aktif', degisti: 'Değişti', iptal: 'İptal' };
  const FIKIR = { ham: 'Ham', degerlendiriliyor: 'Değerlendiriliyor', kabul: 'Kabul', red: 'Red', uygulandi: 'Uygulandı' };
  const FIKIR_TURU = { is: 'İş', saas: 'SaaS', yatirim: 'Yatırım', gelistirme: 'Geliştirme', strateji: 'Strateji' };
  const GOREV = { inbox: 'Gelen', active: 'Aktif', waiting: 'Bekliyor', blocked: 'Engellendi', done: 'Bitti', cancelled: 'İptal' };
  const SINIF = { dogrulanmis: ['Doğrulanmış zamanlanmış iş', 'iyi'], dogrulanmamis: ['Aktif yazıyor, zamanlayıcı doğrulanmadı', 'uyari'],
    onaysiz: ['Dış sistem: onay yok', 'kotu'], duraklatildi: ['Duraklatıldı', ''], plan: ['Plan', ''] };
  const DOKTOR = { observed_metadata: ['Sağlıklı', 'iyi'], pending: ['İşlenmemiş hook olayı var', 'uyari'],
    never_seen: ['Hook henüz çalışmadı', 'uyari'], needs_attention: ['Dikkat gerekiyor', 'kotu'] };
  const DEFTER = { gecerli: 'iyi', yok: 'uyari', gecersiz: 'kotu' };
  let FIRMA = '';
  let sira = 0;

  // --- yardımcılar --------------------------------------------------------
  function sorgu(yol, ek) {
    const parca = [];
    const degerler = Object.assign({ firma: FIRMA }, ek || {});
    Object.keys(degerler).forEach(function (k) {
      if (degerler[k]) { parca.push(encodeURIComponent(k) + '=' + encodeURIComponent(degerler[k])); }
    });
    return yol + (parca.length ? '?' + parca.join('&') : '');
  }
  function coz(deger) { try { return decodeURIComponent(deger || ''); } catch (e) { return ''; } }
  function rozet(metin, sinif, baslik) { return el('span', { class: 'rozet ' + (sinif || ''), text: metin, title: baslik || null }); }
  function iskelet(alan) {
    bosalt(alan).append(el('div', { class: 'mz-iskelet', 'aria-busy': 'true', 'aria-label': 'Yükleniyor' },
      el('div', {}), el('div', {}), el('div', {})));
  }
  function hata(alan, error, tekrar) {
    const kutu = el('div', { class: 'mz-hata', role: 'alert' }, el('strong', { text: 'Yüklenemedi.' }), el('span', { text: error.message }));
    if (tekrar) {
      const dugme = el('button', { type: 'button', class: 'ikincil', text: 'Yeniden dene' });
      dugme.addEventListener('click', tekrar);
      kutu.append(dugme);
    }
    bosalt(alan).append(kutu);
  }
  function bos(metin) { return el('p', { class: 'bos', text: metin }); }
  function firmaRozeti(o) {
    if (!o || !o.firma) { return null; }
    return el('a', { class: 'rozet mz-firma' + (o.kati ? ' mz-kati' : ''), href: '#firmalar/' + encodeURIComponent(o.firma),
      title: o.kati ? 'Katı izolasyon: ajanlara yalnız bu firmanın kapsamında görünür' : 'Açık firma',
      text: (o.kati ? '🔒 ' : '') + (o.firma_ad || o.firma) });
  }
  function projeRozeti(ad) {
    return ad ? el('a', { class: 'rozet', href: '#proje/' + encodeURIComponent(ad), text: '#' + ad }) : null;
  }
  function obsidianBag(o) {
    if (!o || typeof o.obsidian !== 'string' || o.obsidian.indexOf('obsidian://open?') !== 0) { return null; }
    return el('a', { class: 'mz-obsidian', href: o.obsidian, text: 'Obsidian’da aç' });
  }

  // --- önizleme penceresi ---------------------------------------------------
  let pencere = null;
  function pencereyiKur() {
    if (pencere) { return pencere; }
    const baslik = el('strong', { text: 'Önizleme' });
    const kapat = el('button', { type: 'button', class: 'ikincil', text: 'Kapat' });
    const metin = el('pre', {});
    pencere = el('dialog', { class: 'mz-dialog', 'aria-label': 'Kayıt önizleme' }, el('div', { class: 'mz-dialog-ust' }, baslik, kapat), metin);
    pencere.baslik = baslik; pencere.metin = metin;
    kapat.addEventListener('click', function () { pencere.close(); });
    document.body.append(pencere);
    return pencere;
  }
  async function onizle(id) {
    const p = pencereyiKur();
    p.baslik.textContent = 'Önizleme';
    p.metin.textContent = 'Yükleniyor…';
    if (typeof p.showModal === 'function') { if (!p.open) { p.showModal(); } } else { p.setAttribute('open', ''); }
    try {
      const kayit = await api('/api/merkez/kayit?id=' + encodeURIComponent(id));
      p.baslik.textContent = kayit.baslik + ' (' + kayit.kaynak + ')';
      p.metin.textContent = kayit.metin + (kayit.kisaltildi ? '\n\n[Kısaltıldı]' : '');
    } catch (error) { p.metin.textContent = error.message; }
  }

  // --- yazma formları --------------------------------------------------------
  // Salt okunur modda hiçbir form kurulmaz; sunucu da her yazmayı 403 ile reddeder.
  const YAZMA = !B.saltOkunur;
  let KAPSAM = '';  // yazma kapsamı: listelerde kenar çubuğu süzgeci, firma ve proje sayfasında o firma
  const SONUC = { ok: 'Başarılı', hata: 'Hata' };
  function satirlar(metin) { return String(metin || '').split('\n').map(function (s) { return s.trim(); }).filter(Boolean); }
  function virgulle(metin) { return String(metin || '').split(',').map(function (s) { return s.trim(); }).filter(Boolean); }
  function etiketli(etiket, girdi, genis) { return el('label', { class: genis ? 'genis' : null }, etiket, girdi); }
  function metinKutusu(ad, sinir, secenek) {
    secenek = secenek || {};
    return el(secenek.cok ? 'textarea' : 'input', { name: ad, maxLength: sinir, required: !!secenek.zorunlu,
      rows: secenek.cok ? (secenek.satir || 3) : null, placeholder: secenek.ipucu || null });
  }
  function secimKutusu(ad, sozluk, secili, bosEtiket) {
    const kutu = el('select', { name: ad });
    if (bosEtiket !== undefined) { kutu.append(el('option', { value: '', text: bosEtiket })); }
    Object.keys(sozluk).forEach(function (k) { kutu.append(el('option', { value: k, text: sozluk[k], selected: k === secili })); });
    return kutu;
  }
  function firmaSecimi(secili) {
    const sozluk = {};
    firmaListesi.forEach(function (f) { sozluk[f.id] = (f.kati ? '🔒 ' : '') + f.ad; });
    return secimKutusu('firma', sozluk, secili, 'Firmasız (ya da projenin firması)');
  }
  function acilirForm(dugmeMetni, kur) {
    const form = el('form', { class: 'form mz-yazma', hidden: true, autocomplete: 'off' });
    const ac = el('button', { type: 'button', class: 'ikincil', text: dugmeMetni, 'aria-expanded': 'false' });
    const kaydet = el('button', { type: 'submit', text: 'Kaydet' });
    const vazgec = el('button', { type: 'button', class: 'ikincil', text: 'Vazgeç' });
    function goster(acik) { form.hidden = !acik; ac.setAttribute('aria-expanded', acik ? 'true' : 'false'); }
    ac.addEventListener('click', function () { goster(form.hidden); });
    vazgec.addEventListener('click', function () { goster(false); });
    const gonderim = kur(form);
    form.append(el('div', { class: 'mz-dugmeler' }, kaydet, vazgec));
    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      kaydet.disabled = true;
      try {
        const mesaj = await gonderim();
        bildir(mesaj);
        window.dispatchEvent(new Event('hashchange'));
      } catch (error) {
        bildir(error.message, true);
        kaydet.disabled = false;
      }
    });
    return { dugme: ac, form: form };
  }
  function yaz(yol, veri) { return api(yol, Object.assign({ suzgec: KAPSAM }, veri)); }
  function kararEkleFormu() {
    return acilirForm('Karar ekle', function (form) {
      form.append(etiketli('Başlık', metinKutusu('baslik', 160, { zorunlu: true })),
        etiketli('Proje', metinKutusu('proje', 63, { ipucu: 'ör. kuzey-site' })),
        etiketli('Firma', firmaSecimi(KAPSAM)),
        etiketli('Etiketler', metinKutusu('etiketler', 400, { ipucu: 'virgülle ayırın' })),
        etiketli('Karar', metinKutusu('karar', 4000, { cok: true, zorunlu: true }), true),
        etiketli('Gerekçe', metinKutusu('gerekce', 4000, { cok: true }), true),
        etiketli('Alternatifler (satır başına bir)', metinKutusu('alternatifler', 3000, { cok: true, satir: 2 }), true),
        etiketli('Kaynaklar (kasa içi yol, satır başına bir)', metinKutusu('kaynaklar', 6000, { cok: true, satir: 2, ipucu: 'notes/ornek.md' }), true),
        el('p', { class: 'mz-ipucu', text: 'Kayıt hb karar ekle ile kararlar/ altına yazılır.' }));
      return async function () {
        const s = await yaz('/api/merkez/karar/ekle', { baslik: form.baslik.value, karar: form.karar.value, gerekce: form.gerekce.value,
          proje: form.proje.value.trim(), firma: form.firma.value, alternatifler: satirlar(form.alternatifler.value),
          kaynaklar: satirlar(form.kaynaklar.value), etiketler: virgulle(form.etiketler.value) });
        return 'Karar eklendi: ' + s.id;
      };
    });
  }
  function kararDegistirFormu(o) {
    return acilirForm('Değiştir', function (form) {
      form.append(etiketli('Yeni karar metni', metinKutusu('karar', 4000, { cok: true, zorunlu: true }), true),
        etiketli('Gerekçe', metinKutusu('gerekce', 4000, { cok: true, satir: 2 }), true),
        etiketli('Alternatifler (satır başına bir)', metinKutusu('alternatifler', 3000, { cok: true, satir: 2 }), true),
        etiketli('Yeni başlık (boşsa aynı kalır)', metinKutusu('baslik', 160, { ipucu: o.baslik || '' })),
        el('p', { class: 'mz-ipucu', text: 'Eski karar silinmez: durumu "değişti" olur ve yenisine bağlanır.' }));
      return async function () {
        const s = await yaz('/api/merkez/karar/degistir', { id: o.id, sha256: o.sha256, karar: form.karar.value,
          gerekce: form.gerekce.value, alternatifler: satirlar(form.alternatifler.value), baslik: form.baslik.value });
        return 'Karar değiştirildi: ' + s.id;
      };
    });
  }
  function fikirEkleFormu() {
    return acilirForm('Fikir ekle', function (form) {
      form.append(etiketli('Başlık', metinKutusu('baslik', 160, { zorunlu: true })),
        etiketli('Tür', secimKutusu('tur', FIKIR_TURU, 'is')),
        etiketli('Durum', secimKutusu('durum', FIKIR, 'ham')),
        etiketli('Proje', metinKutusu('proje', 63)),
        etiketli('Firma', firmaSecimi(KAPSAM)),
        etiketli('Etiketler', metinKutusu('etiketler', 400, { ipucu: 'virgülle ayırın' })),
        etiketli('Açıklama', metinKutusu('aciklama', 4000, { cok: true }), true),
        etiketli('Not (geçmişe tarihli satır)', metinKutusu('not', 500), true));
      return async function () {
        const s = await yaz('/api/merkez/fikir/ekle', { baslik: form.baslik.value, tur: form.tur.value, durum: form.durum.value,
          proje: form.proje.value.trim(), firma: form.firma.value, aciklama: form.aciklama.value, not: form.not.value,
          etiketler: virgulle(form.etiketler.value) });
        return 'Fikir eklendi: ' + s.id;
      };
    });
  }
  function fikirGuncelleFormu(o) {
    return acilirForm('Durumu güncelle', function (form) {
      form.append(etiketli('Durum', secimKutusu('durum', FIKIR, o.durum)),
        etiketli('Tür', secimKutusu('tur', FIKIR_TURU, o.fikir_turu)),
        etiketli('Not', metinKutusu('not', 500, { ipucu: 'ör. pazar araştırması' }), true));
      return async function () {
        const veri = { id: o.id, sha256: o.sha256, not: form.not.value };
        if (form.durum.value !== (o.durum || '')) { veri.durum = form.durum.value; }
        if (form.tur.value !== (o.fikir_turu || '')) { veri.tur = form.tur.value; }
        await yaz('/api/merkez/fikir/guncelle', veri);
        return 'Fikir güncellendi.';
      };
    });
  }
  function calismaFormu(o) {
    return acilirForm('Çalışma sonucu gir', function (form) {
      form.append(etiketli('Sonuç', secimKutusu('sonuc', SONUC, 'ok')),
        etiketli('Özet', metinKutusu('ozet', 500, { zorunlu: true, ipucu: 'ör. rapor yazıldı' }), true),
        el('p', { class: 'mz-ipucu', text: 'hb otomasyon calisma ile son çalışma, sonuç ve hata sayısı güncellenir.' }));
      return async function () {
        await yaz('/api/merkez/otomasyon/calisma', { id: o.id, sha256: o.sha256, sonuc: form.sonuc.value, ozet: form.ozet.value });
        return 'Çalışma sonucu kaydedildi.';
      };
    });
  }
  function yazilabilir(o, kok) { return YAZMA && !!o.sha256 && typeof o.kaynak === 'string' && o.kaynak.indexOf(kok) === 0; }
  function ekleAlani(form) { return el('div', { class: 'mz-ekle' }, form.dugme, form.form); }

  // --- öğe satırları --------------------------------------------------------
  function ogeSatiri(o, secenek) {
    secenek = secenek || {};
    const ust = el('div', { class: 'mz-oge-ust' }, el('strong', { text: o.baslik || o.id }));
    if (secenek.tur !== false && o.tur) { ust.append(rozet(TUR[o.tur] || o.tur, 'mz-tur')); }
    if (o.durum) {
      const etiket = (secenek.durumlar || {})[o.durum] || GOREV[o.durum] || KARAR[o.durum] || FIKIR[o.durum] || o.durum;
      ust.append(rozet(etiket, o.durum === 'aktif' || o.durum === 'active' ? 'iyi' : ''));
    }
    ust.append(firmaRozeti(o) || '');
    if (o.proje && secenek.proje !== false) { ust.append(projeRozeti(o.proje)); }
    const bilgi = el('div', { class: 'mz-oge-bilgi' });
    if (o.tarih) { bilgi.append(el('span', { text: zaman(o.tarih) })); }
    (secenek.bilgi || []).forEach(function (pair) {
      if (pair[1] !== null && pair[1] !== undefined && pair[1] !== '') { bilgi.append(el('span', {}, pair[0] + ': ', el('b', { text: String(pair[1]) }))); }
    });
    const li = el('li', { class: 'mz-oge' }, ust, bilgi);
    (secenek.ek || []).forEach(function (node) { if (node) { li.append(node); } });
    const eylem = el('div', { class: 'mz-eylemler' });
    if (o.kaynak) { eylem.append(el('code', { class: 'mz-yol', text: o.kaynak })); }
    const bag = obsidianBag(o);
    if (bag) { eylem.append(bag); }
    if (o.id && o.kaynak) {
      const dugme = el('button', { type: 'button', class: 'ikincil', text: 'Önizle' });
      dugme.addEventListener('click', function () { onizle(o.id); });
      eylem.append(dugme);
    }
    li.append(eylem);
    if (secenek.yazma) { eylem.append(secenek.yazma.dugme); li.append(secenek.yazma.form); }
    return li;
  }
  function liste(ogeler, bosMetin, cizici) {
    if (!ogeler || !ogeler.length) { return bos(bosMetin); }
    const ul = el('ul', { class: 'mz-liste' });
    ogeler.forEach(function (o) { ul.append(cizici ? cizici(o) : ogeSatiri(o)); });
    return ul;
  }
  function bolum(baslik, icerik, sayi) {
    const h = el('h2', { text: baslik });
    if (sayi !== undefined && sayi !== null) { h.append(rozet(String(sayi))); }
    return el('div', { class: 'mz-bolum' }, h, icerik);
  }
  function kart(etiket, deger, alt, href, vurgu) {
    const sayisal = /^\d+$/.test(String(deger));
    const govde = [el('span', { class: 'etiket', text: etiket }), el('span', { class: 'deger' + (sayisal ? '' : ' metin'), text: String(deger) })];
    if (alt) { govde.push(el('span', { class: 'alt-bilgi', text: alt })); }
    const node = href ? el('a', { class: 'mz-kart' + (vurgu ? ' vurgu' : ''), href: href }) : el('div', { class: 'mz-kart' + (vurgu ? ' vurgu' : '') });
    govde.forEach(function (g) { node.append(g); });
    return node;
  }
  function kararSatiri(k) {
    const zincir = [];
    if (k.onceki && k.onceki.length) { zincir.push(zincirSatiri('Yerini aldığı:', k.onceki)); }
    if (k.sonraki && k.sonraki.length) { zincir.push(zincirSatiri('Yerini alan:', k.sonraki)); }
    const o = Object.assign({}, k, { durum: k.degisti && k.durum === 'aktif' ? 'degisti' : k.durum });
    const yazma = o.durum === 'aktif' && yazilabilir(o, 'kararlar/') ? kararDegistirFormu(o) : null;
    return ogeSatiri(o, { tur: false, durumlar: KARAR, ek: zincir, yazma: yazma });
  }
  function zincirSatiri(etiket, kayitlar) {
    const satir = el('div', { class: 'mz-zincir' }, el('span', { text: etiket }));
    kayitlar.forEach(function (k) {
      const d = el('button', { type: 'button', text: k.baslik || k.id });
      d.addEventListener('click', function () { onizle(k.id); });
      satir.append(d);
    });
    return satir;
  }
  function fikirSatiri(f) {
    return ogeSatiri(f, { tur: false, durumlar: FIKIR, bilgi: [['Tür', FIKIR_TURU[f.fikir_turu] || f.fikir_turu]],
      yazma: yazilabilir(f, 'fikirler/') ? fikirGuncelleFormu(f) : null });
  }
  function arastirmaSatiri(a) {
    const ek = [];
    if (a.kaynaklar && a.kaynaklar.length) {
      const ul = el('ul', { class: 'mz-oge-bilgi' });
      a.kaynaklar.forEach(function (k) { ul.append(el('li', { class: 'mz-yol', text: k })); });
      ek.push(ul);
    }
    return ogeSatiri(a, { tur: false, bilgi: [['Konu', a.konu], ['Kaynak', a.kaynak_sayisi || null]], ek: ek });
  }
  function otomasyonSatiri(o) {
    const sinif = SINIF[o.sinif] || [o.sinif, ''];
    const ek = [el('div', { class: 'mz-oge-ust' }, rozet(sinif[0], sinif[1]),
      o.hatali ? rozet('Hata: ' + o.hata_sayisi + (o.son_sonuc ? ' · ' + o.son_sonuc : ''), 'kotu') : null,
      o.dis_sistem ? rozet(o.onay ? 'Dış sistem · onaylı' + (o.onay_kim ? ' (' + o.onay_kim + ')' : '') : 'Dış sistem · onay bekliyor', o.onay ? 'iyi' : 'kotu') : null)];
    if (o.amac) { ek.push(el('div', { class: 'ozet', text: o.amac })); }
    return ogeSatiri(Object.assign({}, o, { durum: null }), { tur: false, ek: ek, bilgi: [['Zamanlayıcı', o.zamanlayici || 'yok'],
      ['Sıklık', o.siklik], ['Son çalışma', o.son_calisma ? zaman(o.son_calisma) : null], ['Son sonuç', o.son_sonuc], ['Fayda', o.fayda]],
      yazma: yazilabilir(o, 'otomasyonlar/') ? calismaFormu(o) : null });
  }
  function oturumSatiri(c) {
    const ust = el('div', { class: 'mz-oge-ust' }, el('strong', { text: zaman(c.zaman.replace(' ', 'T')) }), projeRozeti(c.etiket) || '', firmaRozeti(c) || '',
      el('span', { class: 'mz-yol', text: c.oturum }));
    const eylem = el('div', { class: 'mz-eylemler' }, el('code', { class: 'mz-yol', text: c.kaynak || '' }), obsidianBag(c) || '');
    return el('li', { class: 'mz-oge' }, ust, c.ozet ? el('div', { class: 'ozet', text: c.ozet }) : '', eylem);
  }
  function makbuzSatiri(m) {
    const ust = el('div', { class: 'mz-oge-ust' }, el('strong', { text: zaman(m.zaman) }));
    (m.firmalar || []).forEach(function (f) { ust.append(firmaRozeti({ firma: f.id, firma_ad: f.ad, kati: f.kati })); });
    const bilgi = el('div', { class: 'mz-oge-bilgi' });
    (m.kaynaklar || []).slice(0, 6).forEach(function (k) { bilgi.append(el('code', { class: 'mz-yol', text: k })); });
    return el('li', { class: 'mz-oge' }, ust, bilgi, el('div', { class: 'ozet', text: m.ozet_gizli ? 'Özet gizli bir kaynağa bağlı; gösterilmiyor.' : (m.ozet || '') }));
  }

  // --- görünüm iskeleti -----------------------------------------------------
  const GORUNUM = {};
  function kaydet(ad, baslik, aciklama, yukle, secenek) {
    const alan = el('div', { class: 'mz-icerik' });
    const kapsam = el('span', { class: 'mz-kapsam' });
    const bolumNode = B.gorunumEkle(ad, baslik, function (parca) {
      const istek = ++sira;
      parca = parca || [];
      // A firm or project page has its own scope; the sidebar filter applies to the lists.
      kapsam.textContent = ad === 'proje' || parca[0] ? 'Kendi kapsamı' : FIRMA ? 'Süzgeç: ' + firmaAdi(FIRMA) : 'Tüm firmalar';
      KAPSAM = ad === 'proje' || parca[0] ? '' : FIRMA;  // firma ve proje sayfaları kendi firmasını yükleyince koyar
      iskelet(alan);
      const tekrar = function () { window.dispatchEvent(new Event('hashchange')); };
      return yukle(alan, parca, istek).catch(function (error) { if (istek === sira) { hata(alan, error, tekrar); } });
    }, secenek);
    if (!bolumNode) { return; }
    bolumNode.append(el('div', { class: 'mz-ust' }, el('div', {}, el('h1', { text: baslik }), el('p', { class: 'aciklama', text: aciklama })), kapsam), alan);
    GORUNUM[ad] = bolumNode;
  }
  function guncel(istek) { return istek === sira; }

  // --- firma seçici ----------------------------------------------------------
  let firmaListesi = [];
  function firmaAdi(id) {
    const f = firmaListesi.find(function (x) { return x.id === id; });
    return f ? (f.kati ? '🔒 ' : '') + f.ad : id;
  }
  const secim = el('select', { id: 'mz-firma', 'aria-label': 'Firma süzgeci' }, el('option', { value: '', text: 'Tüm firmalar' }));
  const secici = el('label', { class: 'mz-secici' }, 'Firma', secim);
  const nav = document.querySelector('.yan nav');
  if (nav) { nav.before(secici); }
  secim.addEventListener('change', function () { FIRMA = secim.value; window.dispatchEvent(new Event('hashchange')); });
  function seciciyiDoldur(veri) {
    firmaListesi = veri.firmalar || [];
    const onceki = FIRMA;
    bosalt(secim).append(el('option', { value: '', text: 'Tüm firmalar' }));
    firmaListesi.forEach(function (f) { secim.append(el('option', { value: f.id, text: (f.kati ? '🔒 ' : '') + f.ad, selected: f.id === onceki })); });
    if (onceki && !firmaListesi.some(function (f) { return f.id === onceki; })) { FIRMA = ''; }
  }

  // --- Merkez ----------------------------------------------------------------
  async function merkez(alan, parca, istek) {
    const v = await api(sorgu('/api/merkez/ozet'));
    if (!guncel(istek)) { return; }
    bosalt(alan);
    const s = v.sayilar || {};
    const o = s.otomasyon || {};
    const fd = s.fikir_durum || {};
    const fikirAlt = Object.keys(fd).map(function (k) { return (FIKIR[k] || k) + ' ' + fd[k]; }).join(' · ');
    alan.append(el('div', { class: 'mz-kartlar' },
      kart('Firmalar', s.firma ?? 0, null, '#firmalar'),
      kart('Projeler', s.proje ?? 0, null, '#firmalar'),
      kart('Açık görev', s.acik_gorev ?? 0, null, '#gorevler', (s.acik_gorev || 0) > 0),
      kart('Aktif karar', s.aktif_karar ?? 0, null, '#kararlar'),
      kart('Fikirler', s.fikir ?? 0, fikirAlt || null, '#fikirler'),
      kart('Araştırmalar', s.arastirma ?? 0, null, '#arastirmalar'),
      kart('Otomasyon (doğrulanmış)', o.dogrulanmis || 0, (o.plan || 0) + ' plan · ' + (o.dogrulanmamis || 0) + ' doğrulanmamış · ' +
        (o.onaysiz || 0) + ' onaysız · ' + (o.hatali || 0) + ' hatalı', '#otomasyonlar', (o.hatali || 0) + (o.onaysiz || 0) > 0)));
    const sol = el('div', {});
    const sag = el('div', {});
    sol.append(bolum('Son etkinlik', liste(v.son_etkinlik, 'Henüz kayıt yok. Obsidian’da not ekleyip Eşitle’ye basın.')));
    sol.append(bolum('Son oturumlar', liste(v.son_oturumlar, 'Last-Session kartı yok.', oturumSatiri)));
    sag.append(bolum('Sistem sağlığı', saglik(v.saglik || {})));
    sag.append(bolum('Son receipt’ler', liste(v.son_makbuzlar, 'Son günlerde receipt yok.', makbuzSatiri)));
    alan.append(el('div', { class: 'mz-izgara' }, sol, sag));
  }
  function saglik(h) {
    const ul = el('ul', { class: 'mz-saglik' });
    const satir = el('li', {}, el('span', { text: 'Doktor' }), el('div', { class: 'mz-oge-bilgi', text: 'Kontrol ediliyor…' }));
    ul.append(satir);
    const doktor = (d) => {
      const dd = d.okunamadi ? ['Okunamadı', 'kotu'] : (DOKTOR[d.durum] || [d.durum || 'bilinmiyor', 'uyari']);
      const asan = (d.hafiza && d.hafiza.asan) || [];
      satir.replaceChildren(el('span', { text: 'Doktor' }), el('div', {}, rozet(dd[0], dd[1]),
        el('div', { class: 'mz-oge-bilgi', text: d.okunamadi ? 'beyin.py doctor çalıştırılamadı.' :
          'Bekleyen olay ' + (d.bekleyen_olay ?? 0) + ' · ayıklanan gizli ' + (d.ayiklanan_gizli ?? 0) + (asan.length ? ' · sınırı aşan ' + asan.join(', ') : '') })));
    };
    const d = h.doktor || {};
    // Doktor yavaş olabilir (güncelleme kontrolü, hook yoklamaları): sayfayı bekletmeden ayrıca yüklenir.
    if (d.ertelendi) { api('/api/doktor').then(doktor, () => doktor({ okunamadi: true })); }
    else { doktor(d); }
    const x = h.dizin || {};
    ul.append(el('li', {}, el('span', { text: 'Dizin' }), el('div', {}, rozet(x.eski ? x.eski + ' kaynak bayat' : 'Güncel', x.eski ? 'uyari' : 'iyi'),
      el('div', { class: 'mz-oge-bilgi', text: (x.kayit ?? 0) + ' kayıt' + (x.guncelleme ? ' · son yazım ' + zaman(x.guncelleme) : '') +
        (x.eski ? ' · Eşitle ile güncelle' : '') }))));
    const c = h.cihaz || {};
    ul.append(el('li', {}, el('span', { text: 'Cihaz' }), el('div', {}, rozet(c.uyari ? 'Uyarı' : 'Yerel', c.uyari ? 'kotu' : 'iyi'),
      el('div', { class: 'mz-oge-bilgi', text: c.mesaj || '' }))));
    const k = h.kayit_defteri || {};
    ul.append(el('li', {}, el('span', { text: 'Kayıt defteri' }), el('div', {}, rozet(k.durum || '?', DEFTER[k.durum] || 'uyari'),
      el('div', { class: 'mz-oge-bilgi', text: (k.mesaj || '') + ' (' + (k.modul || '') + ', ' + (k.firma ?? 0) + ' firma' +
        (k.gizlenen ? ', ' + k.gizlenen + ' kayıt gizlendi' : '') + ')' }))));
    return ul;
  }

  // --- Firmalar & Projeler -----------------------------------------------------
  function projeKarti(p) {
    const alt = [p.id, p.acik_gorev + ' açık görev'];
    if (p.durum) { alt.push(p.durum); }
    return kart(p.firma ? (p.kati ? '🔒 ' : '') + (p.firma_ad || p.firma) : 'Firmasız', p.baslik || p.id, alt.join(' · '), '#proje/' + encodeURIComponent(p.id));
  }
  async function firmalar(alan, parca, istek) {
    const kimlik = coz(parca[0]);
    if (kimlik) { return firmaDetay(alan, kimlik, istek); }
    const v = await api('/api/merkez/firmalar');
    if (!guncel(istek)) { return; }
    seciciyiDoldur(v);
    bosalt(alan);
    if (v.kayit_defteri === 'gecersiz') {
      alan.append(el('div', { class: 'mz-hata', role: 'alert' }, el('strong', { text: 'Kayıt defteri okunamadı.' }),
        el('span', { text: '.hamzabeyin.json düzeltilene kadar firma işaretli kayıtlar gizli kalır.' })));
    }
    const firmalarListesi = (v.firmalar || []).filter(function (f) { return !FIRMA || f.id === FIRMA; });
    const izgara = el('div', { class: 'mz-kartlar' });
    firmalarListesi.forEach(function (f) {
      izgara.append(kart((f.kati ? '🔒 ' : '') + f.ad, f.proje_sayisi + ' proje',
        [f.tur, f.kati ? 'katı izolasyon' : 'açık', f.acik_gorev + ' açık görev'].filter(Boolean).join(' · '), '#firmalar/' + encodeURIComponent(f.id), f.kati));
    });
    alan.append(bolum('Firmalar', firmalarListesi.length ? izgara :
      bos(v.kayit_defteri === 'yok' ? 'Kayıt defteri yok: .hamzabeyin.json ile firma tanımlayın.' : 'Firma yok.'), firmalarListesi.length));
    const projeler = (v.projeler || []).filter(function (p) { return !FIRMA || p.firma === FIRMA; });
    const pIzgara = el('div', { class: 'mz-kartlar' });
    projeler.forEach(function (p) { pIzgara.append(projeKarti(p)); });
    alan.append(bolum('Projeler', projeler.length ? pIzgara : bos('Proje yok.'), projeler.length));
  }
  async function firmaDetay(alan, kimlik, istek) {
    const v = await api(sorgu('/api/merkez/firma', { firma: '', id: kimlik }));
    if (!guncel(istek)) { return; }
    KAPSAM = v.id || '';
    bosalt(alan);
    alan.append(el('a', { class: 'mz-geri', href: '#firmalar', text: '← Tüm firmalar' }));
    alan.append(el('div', { class: 'mz-oge-ust' }, el('h2', { text: v.ad }), rozet(v.kati ? '🔒 Katı izolasyon' : 'Açık', v.kati ? 'mz-kati' : 'iyi'),
      v.tur ? rozet(v.tur) : '', ...(v.klasorler || []).map(function (k) { return el('code', { class: 'mz-yol', text: k }); })));
    if (v.genel_bakis) {
      alan.append(bolum('Genel bakış', el('div', {}, el('pre', { class: 'mz-metin', text: v.genel_bakis.metin + (v.genel_bakis.kisaltildi ? '\n[Kısaltıldı]' : '') }),
        el('div', { class: 'mz-eylemler' }, el('code', { class: 'mz-yol', text: v.genel_bakis.kaynak }), obsidianBag(v.genel_bakis) || ''))));
    }
    const pIzgara = el('div', { class: 'mz-kartlar' });
    (v.projeler || []).forEach(function (p) { pIzgara.append(projeKarti(p)); });
    alan.append(bolum('Projeler', (v.projeler || []).length ? pIzgara : bos('Bu firmaya bağlı proje yok.'), (v.projeler || []).length));
    const sol = el('div', {}), sag = el('div', {});
    sol.append(bolum('Açık görevler', liste(v.acik_gorevler, 'Açık görev yok.'), (v.acik_gorevler || []).length));
    sol.append(bolum('Kararlar', liste(v.kararlar, 'Karar yok.', kararSatiri)));
    sol.append(bolum('Son oturumlar', liste(v.son_oturumlar, 'Bu firmanın projeleri için oturum kartı yok.', oturumSatiri)));
    sag.append(bolum('Fikirler', liste(v.fikirler, 'Fikir yok.', fikirSatiri)));
    sag.append(bolum('Araştırmalar', liste(v.arastirmalar, 'Araştırma yok.', arastirmaSatiri)));
    sag.append(bolum('Otomasyonlar', liste(v.otomasyonlar, 'Otomasyon yok.', otomasyonSatiri)));
    alan.append(el('div', { class: 'mz-izgara' }, sol, sag));
  }
  async function proje(alan, parca, istek) {
    const kimlik = coz(parca[0]);
    if (!kimlik) { bosalt(alan).append(bos('Proje seçilmedi.')); return; }
    const v = await api(sorgu('/api/merkez/proje', { firma: '', id: kimlik }));
    if (!guncel(istek)) { return; }
    KAPSAM = v.firma || '';
    bosalt(alan);
    alan.append(el('a', { class: 'mz-geri', href: v.firma ? '#firmalar/' + encodeURIComponent(v.firma) : '#firmalar',
      text: '← ' + (v.firma ? (v.firma_ad || v.firma) : 'Firmalar & Projeler') }));
    alan.append(el('div', { class: 'mz-oge-ust' }, el('h2', { text: v.baslik || v.id }), firmaRozeti(v) || rozet('Firmasız'),
      v.durum ? rozet(v.durum) : ''));
    if (v.genel_bakis) {
      alan.append(bolum('Genel bakış', el('div', {}, el('pre', { class: 'mz-metin', text: v.genel_bakis.metin + (v.genel_bakis.kisaltildi ? '\n[Kısaltıldı]' : '') }),
        el('div', { class: 'mz-eylemler' }, el('code', { class: 'mz-yol', text: v.genel_bakis.kaynak }), obsidianBag(v.genel_bakis) || ''))));
    } else {
      alan.append(bolum('Genel bakış', bos('Genel bakış notu yok (kind: proje).')));
    }
    const sol = el('div', {}), sag = el('div', {});
    sol.append(bolum('Açık görevler', liste(v.acik_gorevler, 'Açık görev yok.'), (v.acik_gorevler || []).length));
    sol.append(bolum('Kararlar', liste(v.kararlar, 'Karar yok.', kararSatiri), (v.kararlar || []).length));
    sol.append(bolum('Araştırmalar', liste(v.arastirmalar, 'Araştırma yok.', arastirmaSatiri)));
    sag.append(bolum('Son oturumlar', liste(v.son_oturumlar, 'Bu proje için Last-Session kartı yok.', oturumSatiri)));
    sag.append(bolum('Fikirler', liste(v.fikirler, 'Fikir yok.', fikirSatiri)));
    sag.append(bolum('Otomasyonlar', liste(v.otomasyonlar, 'Otomasyon yok.', otomasyonSatiri)));
    alan.append(el('div', { class: 'mz-izgara' }, sol, sag));
  }

  // --- Kararlar, Fikirler, Araştırmalar, Otomasyonlar ---------------------------
  let kararDurumu = '';
  async function kararlar(alan, parca, istek) {
    const v = await api(sorgu('/api/merkez/kararlar', { durum: kararDurumu }));
    if (!guncel(istek)) { return; }
    bosalt(alan);
    const secici = el('select', { 'aria-label': 'Karar durumu' }, el('option', { value: '', text: 'Tümü' }));
    Object.keys(KARAR).forEach(function (k) { secici.append(el('option', { value: k, text: KARAR[k] + ' (' + ((v.durumlar || {})[k] || 0) + ')', selected: k === kararDurumu })); });
    secici.addEventListener('change', function () { kararDurumu = secici.value; window.dispatchEvent(new Event('hashchange')); });
    alan.append(el('div', { class: 'mz-filtre' }, el('label', {}, 'Durum', secici)));
    if (YAZMA) { alan.append(ekleAlani(kararEkleFormu())); }
    alan.append(liste(v.kararlar, kararDurumu ? 'Bu durumda karar yok.' : 'Henüz karar yok. kararlar/ altındaki notlar burada listelenir.', kararSatiri));
    if (v.kisaltildi) { alan.append(bos('Liste kısaltıldı.')); }
  }
  let fikirTuru = '';
  async function fikirler(alan, parca, istek) {
    const v = await api(sorgu('/api/merkez/fikirler'));
    if (!guncel(istek)) { return; }
    bosalt(alan);
    const secici = el('select', { 'aria-label': 'Fikir türü' }, el('option', { value: '', text: 'Tüm türler' }));
    Object.keys(v.turler || {}).sort().forEach(function (t) { secici.append(el('option', { value: t, text: (FIKIR_TURU[t] || t) + ' (' + v.turler[t] + ')', selected: t === fikirTuru })); });
    secici.addEventListener('change', function () { fikirTuru = secici.value; window.dispatchEvent(new Event('hashchange')); });
    alan.append(el('div', { class: 'mz-filtre' }, el('label', {}, 'Tür', secici)));
    if (YAZMA) { alan.append(ekleAlani(fikirEkleFormu())); }
    const ogeler = (v.fikirler || []).filter(function (f) { return !fikirTuru || (f.fikir_turu || 'belirsiz') === fikirTuru; });
    if (!ogeler.length) { alan.append(bos('Henüz fikir yok. fikirler/ altındaki notlar burada listelenir.')); return; }
    const durumlar = Object.keys(FIKIR);
    ogeler.forEach(function (f) { if (f.durum && durumlar.indexOf(f.durum) < 0) { durumlar.push(f.durum); } });
    if (ogeler.some(function (f) { return !f.durum; })) { durumlar.push(''); }
    const pano = el('div', { class: 'mz-sutunlar' });
    durumlar.forEach(function (d) {
      const grup = ogeler.filter(function (f) { return (f.durum || '') === d; });
      const ul = el('ul', { class: 'mz-liste' });
      grup.forEach(function (f) { ul.append(fikirSatiri(f)); });
      pano.append(el('div', { class: 'mz-sutun' }, el('h3', {}, el('span', { text: d ? (FIKIR[d] || d) : 'Durumsuz' }), el('span', { text: String(grup.length) })), ul));
    });
    alan.append(pano);
  }
  async function arastirmalar(alan, parca, istek) {
    const v = await api(sorgu('/api/merkez/arastirmalar'));
    if (!guncel(istek)) { return; }
    bosalt(alan).append(liste(v.arastirmalar, 'Henüz araştırma yok. arastirmalar/ altındaki notlar burada listelenir.', arastirmaSatiri));
  }
  async function otomasyonlar(alan, parca, istek) {
    const v = await api(sorgu('/api/merkez/otomasyonlar'));
    if (!guncel(istek)) { return; }
    bosalt(alan);
    const s = v.sayilar || {};
    alan.append(el('div', { class: 'mz-kartlar' },
      kart('Doğrulanmış', s.dogrulanmis || 0, 'gerçek zamanlayıcıda bulundu', null, true),
      kart('Plan', s.plan || 0, 'henüz çalışmıyor'),
      kart('Doğrulanmamış', s.dogrulanmamis || 0, 'aktif yazıyor, zamanlayıcı yok'),
      kart('Onay bekleyen', s.onaysiz || 0, 'dış sistem, açık onay yok'),
      kart('Hatalı', s.hatali || 0, 'son çalışma ya da hata sayısı')));
    const gercek = (v.otomasyonlar || []).filter(function (o) { return o.sinif === 'dogrulanmis'; });
    const diger = (v.otomasyonlar || []).filter(function (o) { return o.sinif !== 'dogrulanmis'; });
    alan.append(bolum('Doğrulanmış zamanlanmış işler', liste(gercek, 'Doğrulanmış zamanlanmış iş yok. Bir otomasyon ancak gerçek zamanlayıcıda bulunursa aktif sayılır.', otomasyonSatiri), gercek.length));
    alan.append(bolum('Planlar ve doğrulanmamış işler', liste(diger, 'Plan yok.', otomasyonSatiri), diger.length));
  }

  // --- kayıt ------------------------------------------------------------------
  kaydet('merkez', 'Merkez', 'Firmalar, projeler, açık işler, kararlar ve sistem sağlığı tek bakışta. Kaynak her zaman Markdown kasası; panelden yapılan yazmalar hb komutundan geçer.', merkez, { ilk: true });
  kaydet('firmalar', 'Firmalar & Projeler', 'Kayıt defterindeki (.hamzabeyin.json) firmalar ve projeleri. Kilitli firmalar katı izolasyondadır: ajanlar onları yalnız kendi kapsamında görür.', firmalar);
  kaydet('proje', 'Proje', 'Yalnız bu projenin ve firmasının kayıtları.', proje, { gizli: true });
  kaydet('kararlar', 'Kararlar', 'Karar günlüğü: aktif, değişti ve iptal kararları, yerine geçme zinciriyle.', kararlar);
  kaydet('fikirler', 'Fikirler', 'Fikirler türe ve duruma göre.', fikirler);
  kaydet('arastirmalar', 'Araştırmalar', 'Araştırma notları, konu ve kaynaklarıyla.', arastirmalar);
  kaydet('otomasyonlar', 'Otomasyonlar', 'Gerçek zamanlayıcıda doğrulanmış işler ile planlar ayrı gösterilir. Dış sisteme dokunan bir otomasyon açık onay olmadan aktif sayılmaz.', otomasyonlar);
  if (nav) {
    const kokpit = nav.querySelector('a[data-gorunum="kokpit"]');
    if (kokpit) {
      ['firmalar', 'kararlar', 'fikirler', 'arastirmalar', 'otomasyonlar'].forEach(function (ad) {
        const bag = nav.querySelector('a[data-gorunum="' + ad + '"]');
        if (bag) { nav.insertBefore(bag, kokpit); }
      });
      nav.insertBefore(el('span', { class: 'mz-nav-baslik', text: 'Beyin' }), kokpit);
    }
  }
  api('/api/merkez/firmalar').then(seciciyiDoldur).catch(function (error) { bildir('Firma listesi alınamadı: ' + error.message, true); });
})();
"""
