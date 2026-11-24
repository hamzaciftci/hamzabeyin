# 06 · Web paneli ve test haritası

> Kapsam: `template/.claude/scripts/beyin_v3_web.py`, `beyin_v3_web_ui.py`, giriş noktası
> `scripts/beyin_entry.py`, `docs/v3/WEB.md`, `docs/assets/`, `tests/` (tam harita).
> Yöntem: yalnız statik okuma. Sunucu başlatılmadı, test çalıştırılmadı. Sürüm: v3.15.0.

## Amaç

Panelin bugün nasıl çalıştığını çıkarmak ve "kişisel kontrol merkezi" (projeler, şirketler, görevler,
hafıza, son işler, kararlar, araştırma, fikirler, otomasyonlar, sistem sağlığı) için upstream ile
birleştirmeyi bozmayan bir genişletme yolu önermek. Obsidian birincil kalır; panel Markdown ve
dizin üzerinde bir görüntüleme/yönetim katmanıdır.

Kısa cevap: panel tamamen stdlib, tek iş parçacıklı, vanilla JS ile yazılmış, Türkçe sabit metinli,
güçlü sertleştirilmiş bir loopback sunucusu. Bugün **eklenti noktası yok**: rotalar `do_GET`/`do_POST`
içindeki yerel sözlükler, menü HTML'e gömülü, JS tek bir IIFE içinde kapalı. Bu yüzden önerilen yol,
upstream'e de önerilebilecek küçük bir "kayıt defteri (registry) dikişi" ve tüm yeni kodu ayrı
`beyin_v3_merkez*.py` modüllerine koymak.

---

## Sunucu yapısı

### Başlatma zinciri

```
beyin.py web ac [--port N] [--read-only] [--no-browser] [--json]
  -> scripts/beyin_entry.py:967  (argv[0] == 'web')
     import beyin_v3_web as web; web.main(argv[1:], vault, state, cli)
  -> beyin_v3_web.main()  (argparse; alt komutlar: ac | durum | durdur; varsayılan 'ac')
  -> Core(vault, state, cli)  -> serve() -> bind() -> WebServer.serve_forever(poll_interval=0.5)
```

- Kurulum, güncelleme ve hook'lar sunucuyu **hiç başlatmaz** (test ile kilitli:
  `WebInstalledEntryTest.test_installed_entry_runs_web_and_install_never_starts_or_wires_it`).
- `Core` CLI'yi `load_cli()` ile yükler: kurulu kasada `.claude/scripts/beyin_v3_cli.py`,
  checkout'ta `scripts/beyin_v3.py` (dosya yolundan `importlib` ile).
- state kasanın içindeyse reddedilir (`state klasörü vault dışında olmalı`).

### Ağ ve süreç modeli

| Konu | Değer |
| --- | --- |
| Bind adresi | `HOST = '127.0.0.1'` (sabit, IPv6 yok, 0.0.0.0 seçeneği yok) |
| Port | `PORTS = 7373..7393`, hepsi doluysa `0` (OS seçer); `--port` 1024-65535 |
| Sunucu sınıfı | `WebServer(HTTPServer)` -> **tek iş parçacıklı** (ThreadingHTTPServer değil) |
| `allow_reuse_address` | Windows'ta kapalı (aynı portu iki dinleyici almasın) |
| `server_bind` | `getfqdn()` DNS gecikmesini önlemek için override |
| Soket zaman aşımı | bağlantı başına 10 sn (`Handler.setup`) |
| Boşta kapanma | `IDLE_SECONDS = 30*60`; ayrı daemon `watchdog` iş parçacığı 15 sn'de bir bakar |
| Kapanma | Ctrl+C, `beyin.py web durdur` (Bearer ile `POST /api/kapat`), sayfadaki "Sunucuyu kapat" |
| Çalışma kaydı | `<state>/web/running.json` (schema, port, pid, token, read_only, started_at), atomik yazım, POSIX'te 0600 |
| Sürüm koruması | Her API isteğinde `Core.runtime_changed()`: `.beyin-version` değiştiyse ya da `update-journal.json` varsa 409 + sunucu kendini kapatır |
| Loglama | `log_message` susturulmuş (istek satırı launch token taşıyabilir) |

Tek iş parçacıklı model bilinçli: `Core.run()` CLI'yi aynı süreçte çağırırken
`CLAUDE_CODE_SESSION_ID` / `PI_SESSION_ID` ortam değişkenlerini geçici olarak `os.environ`'dan
çıkarıyor (#212: sayfadan yapılan yazma ajan oturumunun düzenlemesi sayılmasın). Bu hile
**yalnız tek iş parçacığında güvenli**; ThreadingHTTPServer'a geçmek bu değişmezi bozar.

### Kimlik/oturum akışı

1. `WebServer.__init__`: `token` (Bearer, running.json'a yazılır) ve tek kullanımlık `launch_token` üretir.
2. Tarayıcı `GET /?token=<launch>` ile gelir -> doğruysa launch token `None` yapılır, yeni oturum
   (`cookie -> csrf` sözlüğü, en çok 16, en eski atılır) açılır, `303 Location: /` +
   `Set-Cookie: beyin_web_<port>=...; HttpOnly; SameSite=Strict; Path=/` (Max-Age yok, oturum çerezi).
3. `GET /` çerezle -> `ui.index_page(csrf, read_only)`; CSRF `<meta name="beyin-csrf">` içinde.
4. `beyin.py web ac` sunucu zaten çalışıyorsa Bearer ile `POST /api/ac` yapıp yeni launch token alır.

---

## Endpoint tablosu

Tüm istekler önce `_guard()` denetiminden geçer (Host/Origin/Sec-Fetch-Site; aşağıda). `/api/*` GET
için oturum çerezi **veya** Bearer gerekir; POST yazma için çerez + Origin + JSON + CSRF gerekir.

| Yöntem | Yol | Kimlik | Ne okur / ne yapar | Kasaya yazar mı |
| --- | --- | --- | --- | --- |
| GET | `/app.css`, `/app.js` | yok (yalnız guard) | `ui.APP_CSS` / `ui.APP_JS` (Python string) | hayır |
| GET | `/` | çerez; yoksa kilit sayfası (401) | `ui.index_page` | hayır |
| GET | `/?token=…` | launch token | oturum açar, 303 | hayır (yalnız bellekte oturum) |
| GET | `/api/durum` | çerez/Bearer | sürüm, kasa adı, salt_okunur, boşta dakika | hayır |
| GET | `/api/doktor` | çerez/Bearer | `cli doctor` özeti (durum, bekleyen olay, ayıklanan sır, güncelleme, katı görev sorunu, hafıza sınırı) | hayır |
| GET | `/api/gorevler` | çerez/Bearer | `store._records()` -> `kind=task`, supersede ve `_eligible('internal')` süzgeci; en çok 500; durum sırası + bitiş + başlık | hayır |
| GET | `/api/ara?q=` | çerez/Bearer | `store.candidates(q, audience='internal', limit=20)` + snippet | hayır |
| GET | `/api/kayit?id=` | çerez/Bearer | tek kayıt; `_eligible` + supersede yeniden denetlenir; metin en çok 20.000 karakter | hayır |
| GET | `/api/makbuzlar` | çerez/Bearer | `beyin_v3_projections.recent_receipts(db, days=14, limit=30)`; gizli kaynak özetleri saklanır | hayır |
| GET | `/api/hafiza` | çerez/Bearer | `cli companion-compact --dry-run` planı | hayır |
| GET | `/api/gozden-gecir` | çerez/Bearer | `cli triage` + tüm kayıt taraması: inbox klasör sayıları, bayat konular, bayat görevler (önizlenebilirse `record_id`), taslaklar (`status in taslak/draft/proposed`) | hayır |
| POST | `/api/ac` | **Bearer, Origin yok** | yeni launch token döner (terminalden yeniden açma) | hayır |
| POST | `/api/kapat` | Bearer (Origin yok) **veya** çerez+CSRF | sunucuyu kapatır | hayır |
| POST | `/api/etkinlik` | çerez+CSRF | boşta saatini sıfırlar (JS en çok dakikada bir) | hayır |
| POST | `/api/gorev` | çerez+CSRF, read-only'de 403 | `cli task-create --file` (state/web/istek-*.json geçici dosya); `tasks/<slug>-<hex6>.md`, id `web-YYYYMMDD-<hex6>` | **evet** |
| POST | `/api/gorev/durum` | çerez+CSRF, read-only'de 403 | önce `visible_task` (gizli görev 404), sonra `cli task-update` (expected_revision; çakışmada 409) | **evet** |
| POST | `/api/esitle` | çerez+CSRF, read-only'de 403 | `cli sync` | dizin/state (+ CLI'nin projeksiyonları) |
| POST | `/api/hafiza/sikistir` | çerez+CSRF, read-only'de 403 | `cli companion-compact` (Last-Session/Threads eski girdileri özel arşive aynen taşır) | **evet** (companion dosyaları) |
| diğer | HEAD/PUT/DELETE/OPTIONS | – | `BaseHTTPRequestHandler` 501; güvenlik başlıkları yine eklenir | – |

Vaulta dokunan dört eylem: **görev oluştur, görev durumu, eşitle, hafıza sıkıştır**. Hepsi CLI
komutunun kendisi; modül hiçbir kasa dosyasını kendisi yazmaz (docstring sözleşmesi).

---

## Güvenlik durumu

### Güçlü yanlar

- **Yalnız loopback**: `127.0.0.1` sabit.
- **DNS rebinding savunması**: tek `Host` başlığı ve yalnız `127.0.0.1:<port>` veya
  `localhost:<port>` (büyük/küçük harf duyarsız); iki Host başlığı 403. Statik dosyalar dahil her
  şeyden önce çalışır.
- **Origin / Sec-Fetch-Site**: varsa aynı kaynak olmalı (`same-origin` veya `none`); `null`,
  `same-site`, `cross-site` 403.
- **Tek kullanımlık launch token** -> ayrı HttpOnly + SameSite=Strict oturum çerezi; token adres
  çubuğundan 303 ile hemen silinir; insan çıktısında token basılmaz (#691.1). Bearer token sorgu
  parametresi olarak kabul edilmez.
- **CSRF**: oturuma özel `X-Beyin-CSRF`, `hmac.compare_digest`; ayrıca yazmada Origin zorunlu ve
  `Content-Type: application/json` zorunlu (basit form POST'ları elenir).
- **CORS hiç yok**; preflight cevaplanmaz.
- **Gövde sınırı**: 64 KB, `Transfer-Encoding` reddi, Content-Length zorunlu; gövde reddetmeden
  önce okunur (Windows soket reset sorunu).
- **Başlıklar**: katı CSP (`default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:;
  connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`), nosniff,
  `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, CORP/COOP same-origin, `no-store`.
- **XSS**: JS her düğümü `textContent` ile kurar; `innerHTML`, `eval`, inline script/style/handler
  yok (testle kilitli). CSRF meta değeri `html.escape`.
- **Gizlilik kapısı**: her okuma `MemoryStore(read_only=True)` + `_eligible('internal')` +
  `_superseded_ids()`; `visibility: private`, `trust: untrusted`, kasa sınıfı klasörler (Kasa, Şifre,
  Müşteri, Finans… NFD dahil), dizin dışı ve kaynağı değişmiş (bayat hash) kayıtlar servis edilmez.
  Keyfi dosya yolu okunamaz; yalnız dizin kimliği ile.
- **Salt okunur mod** (`--read-only`): yazma rotalarında 403.
- **Sürüm değişince kapanma**: farklı sürümün motoru farklı sürümün dosyalarına karşı çalışmaz.
- **Ajan oturumu karışmaz**: oturum env değişkenleri CLI çağrısı süresince gizlenir.
- **Ağdan hiçbir şey yüklenmez** (CDN/font/görsel yok; testle kilitli).

### Zayıf yanlar / riskler

| Risk | Ayrıntı | Ağırlık |
| --- | --- | --- |
| Çerez porta göre ayrılmaz | Tarayıcı `beyin_web_<port>` çerezini 127.0.0.1'deki **başka portlara** da yollar; aynı makinede başka bir yerel sunucu (dev server, konteyner) oturumu çalabilir. WEB.md'de belgelenmiş; önlem: `--read-only` ve iş bitince `durdur`. | orta |
| running.json = tam yetki | Bearer token ile tüm `/api/*` GET'leri okunur ve `POST /api/ac` ile yeni launch token alınıp tam (yazma) oturum açılabilir. POSIX'te 0600; **Windows'ta ACL uygulanmaz** (LOCALAPPDATA kullanıcı profili korumasına dayanır). | orta (yerel kullanıcı modeli) |
| Hata metni sızıntısı | Beklenmeyen istisnada `TypeName: mesaj` (300 karakter) istemciye gider; mutlak yol vb. içerebilir. | düşük |
| Oturum süresi | Çerez sunucu ömrü boyunca geçerli; ayrı oturum zaman aşımı yok (boşta 30 dk sunucuyu kapatır). | düşük |
| Launch token ömrü | Kullanılana kadar süresiz geçerli; tarayıcı geçmişinde kalabilir (sunucu kapanınca işe yaramaz). | düşük |
| Tek iş parçacığı DoS | Uzun `sync`/`doctor` sırasında diğer istekler bekler; 10 sn soket timeout. Yerel tek kullanıcı için kabul edilebilir. | düşük |
| Kilit sayfası metni | "yazdırdığı adresteki belirteci gir" diyor ama #691.1'den beri insan çıktısı token basmıyor; kullanıcı `web ac --no-browser --json` kullanmalı (yanıltıcı UX, güvenlik açığı değil). | düşük |

Bitişik HTTP yüzeyi (bu panelin parçası değil): `beyin_v3_ingest_server.py` (`beyin.py ingest-server`,
`ThreadingHTTPServer`, varsayılan 127.0.0.1:8484, yalnız ekleme, inbox'a `trust: untrusted` not yazar,
kasa dosyası servis etmez). `beyin_v3_yakala.py` içindeki "pano" **pano = clipboard**
(Windows pano görseli -> dosya kartı, `pano_sira`, `pano_uyarisi`); web UI ile ilgisi yok.

---

## UI yapısı

- **Framework yok**: vanilla JS (ES2017+, `async/await`, `??`), vanilla CSS. Derleme adımı yok.
- **Tek dosya, Python string**: `beyin_v3_web_ui.py` içinde `APP_CSS`, `APP_JS`, `_INDEX`, `_UNLOCK`.
  Neden: güncelleme paketi yalnız `beyin_v3*.py` taşır (updater allowlist
  `template/\.claude/scripts/beyin_v3(?:_[a-z]+)*\.py`); test, pakette `.html/.css/.png` olmamasını da
  denetliyor.
- **Sunum**: `/app.css`, `/app.js` statik rotaları (`STATIC` sözlüğü) + `index_page()` / `unlock_page()`
  `str.format` ile (yalnız `{csrf}`, `{read_only}`, `{message}`).
- **SPA, hash yönlendirme**: `#kokpit`, `#gorevler`, `#gozden-gecir`, `#arama`, `#makbuzlar`, `#hafiza`.
  Her görünüm `<section id="gorunum-<ad>" class="gorunum">`; `goster()` `YUKLE` sözlüğüne göre
  bölümü açar ve yükleyiciyi çağırır. Bilinmeyen hash `kokpit`'e düşer.
- **Yardımcılar** (IIFE içinde, dışarı açık değil): `el(tag, props, ...children)`, `bosalt`, `$`,
  `zaman` (tr-TR), `bildir` (toast), `api(path, body)` (GET/POST, CSRF başlığı, 401'de `/`'a döner).
- **Tema**: "Citrus" (#423) koyu slate + limon; CSS değişkenleri Türkçe adlı (`--zemin`, `--limon`…);
  `@media (max-width:760px)` tek sütun. Açık tema yok.
- **Durum kalıcılığı yok**: localStorage kullanılmıyor; her görünüm açılışta yeniden çeker.
- **Yarış koruması**: Gözden geçir görünümünde istek sayaçları (`sonGozdenYukleme`,
  `sonGozdenOnizleme`); Node ile ayrı JS testi (`tests/v3_web_review_navigation_test.js`).

### i18n

Yok; **Türkçe sabit**. `<html lang="tr">`, tüm etiketler, hata mesajları ve JSON alan adları Türkçe
ASCII (`baslik`, `durum`, `sorumlu`, `oncelik`, `bitis`, `revizyon`, `kaynak`, `ozet`…). Durum
etiketleri JS haritalarında: `DURUM`, `TUR`, `DOKTOR`, `ESITLEME`, `HAFIZA`. Test
(`test_turkish_interface_text`) Türkçe metinleri, doctor/sync durum etiketlerinin tamlığını ve
en/em tire yasağını denetliyor. NFC normalizasyonu ve `ı/İ` duyarlı slug/snippet mantığı var.
Not: `review()` triage çıktısını ham aktardığı için o uçta İngilizce anahtarlar da var
(`inbox`, `folders`, `stale_tasks`, `path`, `title`, `age_days`, `record_id`).

---

## Mevcut gösterilen veriler

| Görünüm | İçerik | Eylem |
| --- | --- | --- |
| Kokpit | Doktor durumu rozeti, bekleyen hook olayı, ayıklanan gizli bilgi, sınırı aşan hafıza dosyaları, açık görev sayısı (aktif/engellenmiş), son 5 receipt | – |
| Görevler | Kanban: `inbox, active, waiting, blocked, done, cancelled` sütunları; proje filtresi; kart: başlık, #proje, @sorumlu, bitiş, öncelik, "kanıtlı kapanış" | yeni görev formu (başlık, sorumlu, proje, durum, açıklama); kart üstünde durum seçici |
| Gözden geçir | Inbox klasör sayıları ve en eski gün, bayat konular (Threads), açık/bayat görevler, taslak notlar; sağda salt okunur önizleme | – |
| Arama | Dizin araması (ajanların gördüğü), tür/kaynak/snippet; tıklayınca önizleme | – |
| Receipt'ler | Son 14 gün, en çok 30; zaman, kaynaklar (6), gizli kaynak sayısı, özet | – |
| Hafıza | `companion-compact --dry-run`: dosya başına karakter/sınır `meter`, taşınacak karakter | Sıkıştır (onaylı) |
| Kenar çubuğu | kasa adı + sürüm, mod rozeti, Eşitle, Sunucuyu kapat, boşta kapanma notu | – |

Markdown/dizin okuma yolu: panel **Markdown dosyasını doğrudan okumaz**. Her şey SQLite dizinindeki
`records` tablosunun JSON `payload`'undan (`kind`, `title`, `text`, `status`, `project`, `owner`,
`priority`, `due_at`, `revision`, `source`, `source_sha256`, `completion_contract`…) gelir; bayatlık
`_eligible` içinde kaynak hash'i ile denetlenir. Diskteki değişiklik Eşitle'ye (`sync`) kadar
görünmez (bayat sayısı "Eşitle ile güncelle" notuyla gösterilir).

`docs/assets/readme/`: `cover.png`, `cover-prompt.txt`, `web-tasks.png` (görevler ekran görüntüsü),
`README.md`. Panel bunları kullanmaz.

---

## Genişletme stratejisi

### Kısıtlar (testlerden ve paketlemeden)

1. **Modül adı**: paketlenip güncellenebilmesi için `template/.claude/scripts/beyin_v3_<küçük harf ve _>.py`
   olmalı (rakam yok). `v3_stdlib_imports_test.test_packaged_list_matches_the_builder_and_the_updater_allowlist`
   glob ile allowlist'in eşleşmesini zorunlu kılıyor.
2. **Yalnız stdlib**: `v3_stdlib_imports_test` her `beyin_v3*.py` için üçüncü parti importu yasaklıyor.
3. **Ters bağımlılık yasağı**: `WebInstalledEntryTest.test_no_runtime_path_imports_the_web_view`
   `beyin_v3_web.py`/`beyin_v3_web_ui.py` dışındaki hiçbir `beyin_v3*.py` dosyasının `beyin_v3_web`
   kelimesini içermesine izin vermiyor; `beyin_entry.py` içinde `import beyin_v3_web` tam 1 kez.
   => Yeni modül `beyin_v3_web`'i **import edemez, adını bile anamaz**; bağımlılık yönü web -> eklenti olmalı.
4. **Varlık dosyası yok**: JS/CSS Python string olarak kalmalı; paket `.html/.css/.png` içeremez.
5. **CSP**: inline script/style yok; ek JS/CSS yalnız aynı kaynaktan ayrı rota olarak.
6. **Gizlilik değişmezi**: her yeni okuma `_eligible('internal')` + `_superseded_ids()` süzgecinden
   geçmeli; her yazma bir CLI komutu (`note-create`, `note-edit --expected sha`, `task-create`,
   `task-update`, `homepage-create`…) üzerinden, `Core.run`/`Core.run_json` ile.
7. **Tek iş parçacığı**: env gizleme hilesi nedeniyle ThreadingHTTPServer'a geçilmemeli.

### Seçenekler

| Seçenek | Upstream çakışma yüzeyi | Değerlendirme |
| --- | --- | --- |
| A. `beyin_v3_web.py` ve `_ui.py` içine doğrudan yeni sayfalar | Her upstream değişikliğinde büyük çakışma (rota sözlükleri, `_INDEX`, `APP_JS`) | önerilmez |
| B. Ayrı sunucu/komut (`beyin.py merkez`) | `beyin_entry.py` düzenlemesi + `Handler` alt sınıfı `beyin_v3_web` import eder -> test 3 kırılır; güvenlik kodu kopyalanır | önerilmez |
| **C. Küçük registry dikişi + ayrı eklenti modülleri** | ~25 satır `beyin_v3_web.py`, ~10 satır `beyin_v3_web_ui.py`; upstream'e PR olarak da önerilebilir | **önerilen** |

### Önerilen dikiş (C), somut

**1) `beyin_v3_web.py` (tek seferlik, küçük yama):**

- Modül seviyesinde opsiyonel eklenti yükleme (web -> eklenti yönü, test 3 ile uyumlu):
  ```python
  try:
      import beyin_v3_merkez as merkez   # kişisel kontrol merkezi; yoksa panel aynen çalışır
  except ImportError:
      merkez = None
  EXTRA_GET  = dict(getattr(merkez, 'GET_ROUTES', {}))   # '/api/merkez/...' -> fn(core, query)
  EXTRA_POST = dict(getattr(merkez, 'POST_ROUTES', {}))  # '/api/merkez/...' -> fn(core, data)
  STATIC.update(getattr(merkez, 'STATIC', {}))           # '/merkez.js', '/merkez.css'
  ```
- `Handler.do_GET` içinde `routes` sözlüğü kurulduktan sonra (satır ~541):
  `routes.update({p: (lambda f=f: f(core, query)) for p, f in EXTRA_GET.items() if p not in routes})`
  -> mevcut `_guard`, oturum/Bearer, `_runtime_changed`, `touch`, `_route` hata yakalaması aynen geçerli.
- `Handler.do_POST` içinde `routes` (satır ~622) sonrasında aynı biçimde
  `routes.update({p: (lambda d, f=f: f(core, d)) for p, f in EXTRA_POST.items() if p not in routes})`
  -> **salt okunur denetimi otomatik** uygulanır (`if path in routes and self.server.read_only`), CSRF/Origin/JSON
  denetimleri zaten önce çalışıyor.
- Ön ek kuralı: eklenti rotaları yalnız `/api/merkez/` altında; çekirdek rotayı ezemez (`if p not in routes`).

**2) `beyin_v3_web_ui.py` (tek seferlik, küçük yama):**

- `_INDEX` `<head>` içine `{extra_head}` yer tutucusu; `index_page()` eklenti varsa
  `<link rel="stylesheet" href="/merkez.css"><script src="/merkez.js" defer></script>` ekler
  (CSP `'self'` izin verir; inline değil).
- `APP_JS` IIFE sonunda küçük bir genel API:
  ```js
  window.BeyinWeb = Object.freeze({ api: api, el: el, bosalt: bosalt, bildir: bildir, zaman: zaman,
    saltOkunur: SALT_OKUNUR, gorunumEkle: function (ad, baslik, yukle) { /* nav <a> + <section class="gorunum">, YUKLE[ad]=yukle */ } });
  ```
  ve `goster()`'in eklenen görünümleri tanıması için `YUKLE`'ye kayıt. Böylece eklenti CSRF'li
  `api()` ve güvenli `el()` yardımcılarını yeniden yazmaz; `innerHTML` yasağı korunur.
  (Sıra: `app.js` ve `merkez.js` ikisi de `defer`; `merkez.js` DOMContentLoaded'da `gorunumEkle` çağırır,
  `goster()` ilk çağrıdan önce kayıt olması için `app.js`'teki ilk `goster()` bir mikro görev sonraya
  alınabilir ya da `gorunumEkle` o anki hash'i yeniden değerlendirir.)

**3) Yeni dosyalar (tamamen fork'a ait, çakışmasız):**

- `template/.claude/scripts/beyin_v3_merkez.py`: `GET_ROUTES`, `POST_ROUTES`, `STATIC`; okuma
  fonksiyonları `fn(core, query)` biçiminde. `beyin_v3_web`'i import etmez; `WebError` yerine kendi
  `ValueError`/`LookupError`'ını atar (ya da web tarafı genel `Exception`'ı 500'e çevirir; 400/404
  ayrımı için eklenti `(status, mesaj)` taşıyan basit bir istisna tanımlayıp web yaması bunu
  `WebError`'a çevirebilir). Tüm dizin erişimi tek bir adaptörde toplanmalı:
  `kayitlar(core)` = `store._records()` -> supersede düş -> `_eligible('internal')`, çünkü bunlar
  motorun **özel** metotları ve upstream değiştirirse tek yerden düzeltilir.
- `template/.claude/scripts/beyin_v3_merkez_ui.py`: `MERKEZ_JS`, `MERKEZ_CSS` (string).
- Aday sayfalar ve veri kaynakları: Projeler/Şirketler (`project` alanı, `workspace`, `project-scope`
  CLI), Kararlar/Araştırma/Fikirler (`kind`/`type`/klasör bazlı `_eligible` süzgeçli listeler),
  Son işler (`recap`, `recent_receipts`), Otomasyonlar (`scheduled-check`, `preferences`), Sistem
  sağlığı (`doctor`, `audit`, `lint` CLI). Yazma gerektiren her şey mevcut CLI komutu ile.
- `tests/v3_merkez_test.py`: `from v3_web_test import WebFixture` ile gerçek dizin satırları üzerinde
  gizlilik testleri (gizli/untrusted/kasa klasörü yeni sayfalarda da görünmemeli), read-only 403,
  CSRF; ayrıca `test_no_runtime_path_imports_the_web_view` ile uyum (merkez dosyalarında
  `beyin_v3_web` geçmemeli).

### Fork bakımı notu

- Updater `OFFICIAL = avenoxai/avenoxbeyin` sürümlerine bağlı. Kurulu kasada `beyin.py update`
  upstream paketini uygularsa yamalanmış `beyin_v3_web*.py` üzerine yazılır; eski manifestte olup yeni
  pakette olmayan yönetilen dosyalar silinebilir (`beyin_v3_update.py:483` `after is None -> unlink`).
  Fork kendi paketini üretmeli ya da kasada upstream güncellemesi kapatılmalı (`BEYIN_UPDATES_OFF`).
- Dikiş upstream'e PR olarak gönderilirse (opsiyonel eklenti, varsayılan davranış değişmez), fork
  yaması sıfıra iner.

---

## Test haritası

Toplam: ~299 dosya, **~4.354 test metodu** (`def test_` sayımı; `v3_search_benchmark.py` dahil).
CI (`.github/workflows/v3.yml`): ubuntu/macos/windows x Python 3.11/3.13,
`python -m unittest discover -s tests -p "v3_*test.py"` + `scripts/evaluate_v3.py`;
`windows.yml`: `Test-Preflight.ps1`, `entrypoint_test.py`, `Test-CleanInstall.ps1`,
`scripts_test_windows.py`, `antigravity_test.py`; ubuntu'da `scripts_test.py`.

| Alt sistem | Dosya | Test | Öne çıkan dosyalar (test sayısı) |
| --- | --- | --- | --- |
| **Web paneli** | 2 (+1 JS) | 41 | `v3_web_test.py` (36), `v3_homepage_subset_test.py` (5, `Core` kullanır), `v3_web_review_navigation_test.js` (Node, opsiyonel) |
| Ingest sunucusu | 2 | 25 | `v3_ingest_server_test.py` (19), `v3_ingest_batch_test.py` (6) |
| Yakala (yakalama aracı) | 45 | 1.220 | `v3_yakala_ajan_test.py` (195), `v3_yakala_test.py` (126), `browser_windows` (73), `pano` (63), `muzik` (59), `completion` (57), `windows` (56), `toplu_ajan` (53), `browser_mac` (53), `browser_linux` (51) |
| Sync / dizin / state | 18 | 376 | `v3_sync_test.py` (64), `v3_sync_stat_test.py` (49), `v3_mutation_queue_test.py` (53), `v3_excluded_dirs_test.py` (30), `v3_state_location` (25), `v3_state_retention` (24) |
| Arama / getirme / strict | 31 | 363 | `v3_turkish_test.py` (42), `v3_passage_test.py` (41), `v3_decision_quality_test.py` (37), `v3_context_dedupe` (30) |
| Companion / hafıza | 27 | 339 | `v3_companion_hygiene_test.py` (66), `v3_hygiene_test.py` (40), `v3_compact_retention` (34), `v3_checkpoint` (20) |
| Kurulum / güncelleme / release | 15 | 231 | `v3_migration_test.py` (43), `v3_install_legacy` (36), `v3_update_test.py` (34), `v3_runtime` (31), `v3_releases` (21) |
| Tercih / zamanlama / kullanım / diğer | 17 | 212 | `v3_scheduled_check` (27), `v3_chat_backfill` (28), `v3_chat_trace` (24), `v3_preferences` (23), `v3_instruction_block` (21) |
| Receipt / recap / daily | 16 | 207 | `v3_receipt_view_isolation` (32), `v3_receipt_newline_identity` (31), `v3_daily_layout` (30) |
| İstemci köprüleri | 10 | 206 | `v3_bridge_test.py` (91), `v3_hermes` (24+20), `v3_pi` (24) |
| JEV (uzak danışman) | 11 | 182 | `v3_jev_laya` (34), `v3_jev_auto_context` (32), `v3_jev_client` (28) |
| Homepage / workspace / proje | 12 | 173 | `v3_project_scopes_test.py` (48), `v3_workspace_builder` (26), `v3_workspaces` (20) |
| Öğrenme / bilgi / lint / audit | 9 | 164 | `v3_knowledge_lint_test.py` (57), `v3_audit_test.py` (28), `v3_learning_candidate` (24) |
| Hook | 8 | 163 | `v3_hook_test.py` (98), `v3_shell_edit_reminder` (20) |
| Not / referans | 8 | 147 | `v3_note_edit_test.py` (35), `v3_note_policy` (29), `v3_note_review` (26) |
| Görev / triage | 13 | 117 | `v3_triage_test.py` (29), `v3_task_completion` (16) |
| Güvenlik / sır | 7 | 68 | `v3_secret_filter` (23), `v3_secret_env_assignments` (12), `v3_edge_cases_audit` (12) |
| Legacy v1/v2 motoru | 2 | 64 | `scripts_test.py` (36, POSIX), `scripts_test_windows.py` (28) |
| Giriş / CLI sözleşmesi | 10 | 56 | `v3_cli_json_test.py` (14), `v3_entry_test.py` (12), `v3_error_reporting` (12), `v3_stdlib_imports` (4) |

Discovery dışı / elle: `manual_browser_capture.py`, `manual_windows_capture.py`,
`release_baseline_download_test.py` (4), kabuk testleri `hooks_test.sh`, `upgrade_settings_test.sh`,
`upgrade_transaction_test.sh`, PowerShell `Test-CleanInstall.ps1`, `Test-Preflight.ps1`.

### `v3_web_test.py` sınıfları

| Sınıf | Test | Ne kilitler |
| --- | --- | --- |
| `WebGuardTest` | 8 | yabancı Host/Origin/Sec-Fetch-Site 403 (statik dahil), çift Host, launch token -> HttpOnly/SameSite çerez + tek kullanım, Bearer/launch token sorgu kimliği değil, CSP/başlıklar/CORS yok, yazma için çerez+Origin+JSON+oturum CSRF, gövde sınırları, boşta saati statik dosyada ilerlemez |
| `WebPrivacyTest` | 4 | gizli/untrusted/kasa klasörü arama, görev, kayıt ve durum değişikliğinde görünmez; supersede sonrası eski kayıt 404; gizli/untrusted halef kuralları; sonradan gizli yapılan not bayat hash ile hemen saklanır |
| `WebWriteTest` | 5 | `task-create`/`task-update` gerçek dosya ve revizyon; 409 çakışma; geçersiz girdiler 400; istek dosyası kalmaz; `CLAUDE_CODE_SESSION_ID`/`PI_SESSION_ID` receipt hatırlatıcısı açmaz; sync ve compact |
| `WebRuntimeChangeTest` | 3 | `.beyin-version` değişimi veya `update-journal.json` -> 409 ve sunucu kapanır |
| `WebReadOnlyTest` | 1 | dört yazma rotası 403, okumalar çalışır |
| `WebAssetTest` | 4 | ağ URL'si yok, `innerHTML`/`eval` yok, inline yok, CSRF kaçışı, Türkçe metinler ve durum etiketi tamlığı, `[hidden]` kuralı |
| `WebLifecycleTest` | 4 | başlat/durum/durdur, running.json 0600 (POSIX), eski kayıt temizliği, port/state doğrulama, cp1252 pipe, duyurulamayan başlatma port bırakmaz |
| `WebInstalledEntryTest` | 4 | kurulum web'i başlatmaz/hook'a bağlamaz, kurulu `beyin.py web` cp1252 altında, release paketi web dosyalarını taşır ve varlık dosyası yok, **runtime'da başka modül web'i import etmez** |
| `WebReviewTest` | 2 | triage önizleme bağları yalnız uygun kayıtlara, taslak sıralaması ve gizlilik |
| `WebReviewNavigationTest` | 1 | Node varsa eski navigasyon yanıtlarının yok sayılması |

Eksik kapsam: `/api/doktor`, `/api/makbuzlar` yanıt biçimi ve `/api/hafiza` içeriği doğrudan
doğrulanmıyor (yalnız durum kodu); kokpit JS mantığı testsiz.

### Fixture ve yardımcılar

- `tests/__init__.py`: `tests/` dizinini `sys.path`'e ekler.
- `tests/v3_package_helpers.py`: `clean_environ()`, `inherited_env()`, `isolated_env(home)`,
  `isolated_path()`, `windows_runtime_env()`, `install()` (`install_v3.py --version 3.0.0`),
  `build_package()`, `snapshot()`, `rewrite_zip()`, `without_hook_clock()`.
- `tests/v3_evidence_helpers.py`, `tests/v3_search_benchmark.py`.
- `tests/fixtures/v3/`: `decision_quality.json`, `search_benchmark.json`, `semantic_scenarios.json`,
  `turkish_query_pairs.json`, `turkish_query_variants.json` (+ `.sha256` dondurma), `pi-runner.ts`,
  `legacy-v2/`, `released-skills/v3.0.0..v3.0.2`. `tests/fixtures/v1_vault.sh`.
- Web fixture'ı (`WebFixture`): geçici kasa + state, açık/gizli/untrusted/NFD kasa klasörü notları,
  `sync`, bir açık bir gizli görev, `WebServer(0, ...)` (OS portu) daemon iş parçacığında; `login()`
  launch token -> çerez -> CSRF; `request()` ham `http.client` ile Host başlığını kendisi koyar.

---

## Test izolasyonu

- **Ortam temizliği**: `v3_package_helpers` import anında miras alınan tüm `BEYIN_*` değişkenlerini ve
  `CLAUDE_CODE_SESSION_ID`/`PI_SESSION_ID`'yi kaydeder; `clean_environ()` (`patch.dict(os.environ, ...,
  clear=True)`) bunları süreç içi testlerde düşürür, `inherited_env()` alt süreçler için aynısını yapar.
- **HOME izolasyonu** (`isolated_env(home)`): `HOME`, `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `TEMP`,
  `TMP` geçici dizine; `PATH` yalnız Python dizini + OS varsayılanı (+ Windows System32);
  `PYTHONDONTWRITEBYTECODE=1`, `PYTHONIOENCODING=utf-8`, **`BEYIN_V3_NO_SPAWN=1`**; Windows için
  `SYSTEMROOT/WINDIR/SystemDrive/ProgramData` korunur. state varsayılanı
  (`default_state`: Windows'ta `LOCALAPPDATA`, macOS'ta `~/Library/Application Support`, Linux'ta XDG)
  böylece gerçek kullanıcı dizinine düşmez.
- **`BEYIN_V3_NO_SPAWN=1`** (85 kullanım; CI'da global): hook'un arka plan worker'ı ve
  `beyin_v3_releases` güncelleme worker'ı süreç başlatmaz.
- Diğer sık bayraklar: `BEYIN_UPDATES_OFF` (38, ağ/güncelleme kapalı), `BEYIN_TEST_*` (çıktı, repo,
  compile action, sleep, timeout scale…), `BEYIN_FAKE_HOUR`/`BEYIN_FAKE_NOW` (saat),
  `BEYIN_V3_NO_RECEIPT_REMINDER`, `BEYIN_V3_FILTER_HARNESS_TURNS`, `BEYIN_V3_LEGACY_RETIRED`,
  `BEYIN_V3_SKIP`, `BEYIN_INVOKED_BY`, `BEYIN_PYTHON`, `BEYIN_JEV_DISABLE`, `BEYIN_YAKALA_SNAPSHOT`.
  Gerçek donanım/pano testleri isteğe bağlı: `BEYIN_TEST_PANO=1`, `BEYIN_TEST_WGC=1`.
- Her test `tempfile.TemporaryDirectory()` altında kasa ve state kurar; gerçek kasa ya da `~/.claude`
  okunmaz. Ağ yok (paket testleri çevrimdışı `build_v3_release`).

### İşletim sistemine özgü testler

- **Yalnız Windows**: `v3_background_window_test` (konsol API), `v3_scheduled_check_test` (PowerShell 5.1),
  `v3_update_redirect_test` / `v3_note_edit_test` / `v3_yakala_file_card_test` / `v3_yakala_security_test`
  (junction), `v3_yakala_review_test` (bayt aralığı kilidi), `v3_yakala_ajan_test` (CreateProcessW),
  `v3_yakala_muzik_test` (DPAPI), `v3_yakala_pano_test` (gerçek pano; CI veya `BEYIN_TEST_PANO`),
  `v3_yakala_wgc_test` (`BEYIN_TEST_WGC=1`), `v3_bridge_test` (bazı dosya işlemleri),
  `scripts_test_windows.py`, `*.ps1`.
- **Yalnız POSIX** (çoğu izin bitleri / fsync / flock): `v3_state_retention` (6), `v3_sync_stat` (5),
  `v3_hook_test` (8), `v3_migration` (4), `v3_receipt_view_isolation`, `v3_daily_layout`,
  `v3_triage_*_errors`, `v3_learning_*_errors`, `v3_lint_read_errors`, `v3_reference_*`,
  `v3_inbox_file_errors`, `v3_mutation_queue`, `v3_runtime`, `v3_update_test`, `v3_preferences`,
  `v3_companion_hygiene`, `v3_companion_identity_notice`, `v3_context_dedupe`, `v3_global_bridge_diagnostics`,
  `v3_hermes_turn_state`, `v3_jev_client`, `v3_knowledge_lint`, `v3_note_review`, `v3_note_create_invalid_name`,
  `v3_entry_test`, `v3_sync_test` (symlink), birçok `v3_yakala_*` (flock, realpath, wl-paste), `scripts_test.py`.
- **Yalnız macOS**: `v3_bridge_test` (ACL/xattr), `v3_yakala_test` (tuş kodları).
  **Yalnız Linux**: `v3_yakala_linux_image_test` (Wayland), `v3_yakala_ajan_lifecycle_test` (procfs).
- **Araç bağımlı**: `git` (`v3_backup_advisory`, `v3_template_gitignore`, `v3_tracked_machine_files`,
  `v3_receipt_line_endings`), `node` (web JS testi), `pdftotext`, `openssl`.
- `v3_yakala_browser_{windows,mac,linux}_test` OS kontrolü içermiyor: platform API'leri sahte
  nesnelerle her OS'ta koşar.
- Web: tek OS farkı running.json 0600 denetiminin Windows'ta atlanması.

---

## Teknik borç

1. **Eklenti noktası yok**: GET/POST rota sözlükleri metot içinde yerel; menü `_INDEX`'te sabit; JS
   yardımcıları ve `YUKLE` IIFE içinde kapalı. Her yeni sayfa upstream dosyalarına dokunmayı gerektirir.
2. **Motorun özel API'lerine bağımlılık**: `store._connect`, `_records`, `_eligible`, `_superseded_ids`,
   `Core._row` (ham SQL). Upstream iç yapıyı değiştirirse panel sessizce kırılabilir.
3. **Tek iş parçacığı + env gizleme hilesi**: eşzamanlılık eklemek #212 değişmezini bozar; uzun `sync`
   paneli kilitler. Çözüm CLI'ye açık bir "oturum yok" parametresi olurdu.
4. **Her istekte tam tarama**: `tasks()` ve `review()` tüm `records` tablosunu okur; `review()` ayrıca
   `triage` CLI'sini çalıştırır. Büyük kasada kontrol merkezi panoları için önbellek gerekecek.
5. **Sayfalama yok**: görevler 500'de kesilir, arama 20, receipt 30.
6. **Karışık JSON adları**: Türkçe alanlar ile triage'dan gelen İngilizce anahtarlar aynı yanıtta.
7. **Kopya kod**: `onizle` ve `gozdenOnizle` neredeyse aynı.
8. **Yanıltıcı kilit sayfası metni** (#691.1 sonrası token basılmıyor).
9. **Hata metni** 500'de istisna türü ve mesajı istemciye gidiyor.
10. **JS/CSS Python string içinde**: lint/biçimlendirme/editör desteği yok; JS testi yalnız Node varsa.
11. **Test boşlukları**: doktor, receipt ve hafıza yanıt biçimleri ile kokpit JS'i doğrulanmıyor.
12. **i18n yok**: Türkçe sabit (fork için sorun değil, ama yeni sayfalar da aynı haritalama desenini
    kullanmalı: JS'te `DURUM`/`TUR` benzeri sözlükler).
13. **Fork/updater gerilimi**: updater yalnız upstream sürümlerine bağlı; yamalı web dosyaları upstream
    güncellemesiyle ezilir, fork'a özgü yönetilen dosyalar silinebilir.
