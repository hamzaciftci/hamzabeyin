# 03 · Kontrol merkezi (web paneli eklentisi): uygulama notu

Kaynak: [analysis/06-web-panel-testler.md](../analysis/06-web-panel-testler.md) (seçenek C, registry dikişi), [MIMARI.md §3-4](../MIMARI.md), [01-kapsam.md](01-kapsam.md).

Kontrol merkezi, yerel web panelinin (`beyin.py web ac`) üzerine eklenen bir yönetim ve görüntüleme katmanıdır. Markdown kasası tek doğruluk kaynağı olarak kalır, Obsidian da birincil düzenleyicidir. Görünümler salt okurdur; birkaç küçük yazma eylemi (karar ekle/değiştir, fikir ekle/güncelle, otomasyon çalışma sonucu) doğrudan `hb` komutunu çalıştırır (bkz. [Yazma eylemleri](#yazma-eylemleri)). Görev oluşturma, durum değiştirme, eşitleme ve sıkıştırma çekirdek panelin kendi yazma yollarıdır.

## Nasıl açılır

```
python beyin.py web ac                      # tarayıcıda açılır; ilk sayfa artık "Merkez"
python beyin.py web ac --read-only          # yazma kapalı; merkez görünümleri aynen çalışır
python beyin.py web ac --no-browser --json  # tek kullanımlık giriş bağlantısı JSON içinde
python beyin.py web durdur
```

Sunucu yalnız `127.0.0.1` üzerinde dinler ve 30 dakika kullanılmazsa kendiliğinden kapanır. Eklenti modülü yoksa ya da yüklenemiyorsa panel upstream'deki çekirdek panelle birebir aynı çalışır.

## Görünümler

| Görünüm (hash) | İçerik |
|---|---|
| **Merkez** (`#merkez`, varsayılan) | Sayılar: firmalar, projeler, açık görevler, aktif kararlar, duruma göre fikirler, araştırmalar, otomasyonlar (doğrulanmış / plan / doğrulanmamış / onaysız / hatalı). Ayrıca son etkinlik, son Last-Session kartları ve son receipt'ler. **Sistem sağlığı** kartı dört satır gösterir: doctor özeti (sayfayı bekletmemesi için upstream `/api/doktor` rotasından ayrıca yüklenir; gerçek bir vault'ta `doctor` bir dakikayı bulabiliyor), dizin tazeliği (kayıt sayısı, bayat kaynak, son yazım), cihaz uyarısı (state bir senkron klasöründe mi) ve kayıt defteri durumu (`gecerli` / `yok` / `gecersiz`, hangi okuyucunun kullanıldığı, gizlenen kayıt sayısı). |
| **Firmalar & Projeler** (`#firmalar`, `#firmalar/<firma>`) | Kayıt defterindeki firmalar listelenir; katı firmaların yanında 🔒 vardır. Firma sayfası şunları gösterir: genel bakış notu, projeleri, açık görevleri, kararları, fikirleri, araştırmaları, otomasyonları ve oturum kartları. Firmasız projeler de listelenir. |
| **Proje** (`#proje/<proje>`) | Genel bakış metni (`kind: proje`), açık görevler, kararlar (geçmiş dahil), araştırmalar, fikirler, otomasyonlar ve bu projenin Last-Session kartları. |
| **Kararlar** (`#kararlar`) | Karar günlüğü `aktif`, `degisti` ve `iptal` durumlarına göre süzülür. Her kararda "Yerini aldığı" ve "Yerini alan" zinciri gösterilir. |
| **Fikirler** (`#fikirler`) | Fikirler duruma göre sütunlarda (ham, değerlendiriliyor, kabul, red, uygulandı) gösterilir ve türe göre süzülebilir. |
| **Araştırmalar** (`#arastirmalar`) | Her araştırmanın konusu, kaynak sayısı ve ilk 8 kaynağı listelenir. |
| **Otomasyonlar** (`#otomasyonlar`) | Gerçek zamanlayıcıda doğrulanmış işler ile planlar ve doğrulanmamış işler **ayrı bölümlerde** gösterilir. Her işin zamanlayıcısı, sıklığı, son çalışması, son sonucu, hata sayısı, dış sistem bilgisi ve onay durumu görünür. |
| Kokpit, Görevler, Gözden geçir, Arama, Receipt'ler, Hafıza | Çekirdek görünümler değişmeden kalır; menüde "Beyin" başlığının altında yer alır. |

Kenar çubuğundaki **Firma** seçici bütün liste görünümlerini süzer: Merkez, Kararlar, Fikirler, Araştırmalar, Otomasyonlar ve firma listesi. Firma ve proje sayfaları seçiciden bağımsızdır, her biri kendi kapsamıyla açılır.

Her öğe şunları gösterir:

- firma rozeti (katı firmalarda 🔒) ve proje bağlantısı,
- kasa yolu,
- **Obsidian'da aç** bağlantısı (`obsidian://open?vault=<kasa klasörü>&file=<yol .md'siz>`),
- **Önizle** düğmesi (salt okunur metin penceresi).

Tasarım için ayrı bir tema yazılmadı. Koyu görünüm çekirdek panelin "Citrus" paletini kullanır. `prefers-color-scheme: light` olduğunda aynı CSS değişkenleri açık bir palete geçer. Dar ekranda (≤760px) menü yatay düğmelere dönüşür ve ızgaralar tek sütuna iner. Her bölümün yükleniyor (iskelet), boş ve hata durumu ("Yeniden dene" düğmesiyle) vardır. Bütün metinler Türkçedir.

## Endpoint'ler (GET, salt okunur)

| Yol | Parametre | Döner |
|---|---|---|
| `/api/merkez/ozet` | `firma` | sayılar, son etkinlik, son oturumlar, son receipt'ler, sağlık |
| `/api/merkez/firmalar` | | firmalar (`kati`, proje sayısı, açık görev), projeler, firmasız projeler, kayıt defteri durumu |
| `/api/merkez/firma` | `id` | firma ayrıntısı; **o firmanın kapsamıyla** (`firma=<id>`) okunur |
| `/api/merkez/proje` | `id` | proje ayrıntısı; projenin firmasının kapsamıyla okunur ve yalnız `project == id` **ve** firması o firma olan kayıtları içerir |
| `/api/merkez/kararlar` | `firma`, `durum`, `proje` | kararlar ve zincirleri (`onceki`, `sonraki`, `degisti`), duruma göre sayım |
| `/api/merkez/fikirler` | `firma` | fikirler, duruma ve türe göre sayım |
| `/api/merkez/arastirmalar` | `firma` | araştırmalar |
| `/api/merkez/otomasyonlar` | `firma` | otomasyonlar (`sinif`: `dogrulanmis` / `plan` / `dogrulanmamis` / `onaysiz` / `duraklatildi`, `hatali`) ve sayılar |
| `/api/merkez/kayit` | `id` | önizleme metni; listelerle aynı kurallar uygulanır |

Ortak öğe alanları: `id, baslik, tur, durum, proje, firma, firma_ad, kati, kaynak, obsidian, tarih`. Bilinmeyen bir `firma` 400, bilinmeyen bir firma ya da proje kimliği 404 döner.

**Otomasyon sınıfı** kayıttaki alanlardan türetilir, gerçek zamanlayıcı sorgulanmaz (o iş `hb otomasyon dogrula` komutunundur):

- `durum: aktif` ve `zamanlayici` dolu ise kayıt `dogrulanmis` sınıfına girer.
- `aktif` olup zamanlayıcısı boş olan kayıt `dogrulanmamis` sayılır.
- `dis_sistem: true` olan ve geçerli bir `yetki_onayi` (`kim` + `ne_zaman`) taşımayan aktif kayıt `onaysiz` sayılır.
- `hata_sayisi > 0` olan ya da `son_sonuc` değeri hata bildiren kayıt `hatali` olarak işaretlenir.

## Yazma eylemleri

Bütün yazmalar `POST /api/merkez/...` rotalarıdır ve çekirdek panelin yazma kurallarından geçer: Origin başlığı, oturum çerezi, `Content-Type: application/json`, `X-Beyin-CSRF` (yoksa ya da yanlışsa 403), sürüm değişikliği koruması ve `--read-only` modunda 403. Sunucu tek iş parçacıklıdır. Eklenti her yazmayı `beyin.py hb …` komutunu bu süreçte çalıştırarak yapar (`core.cli.main([... 'hb', ...])`): doğrulama, kayıt defteri denetimi, `note_create` ve `expected_sha256` ile `note_edit` hb'nin kendi kod yolundadır. Çağrı sırasında `CLAUDE_CODE_SESSION_ID` ve `PI_SESSION_ID` görünmez, böylece sayfadan yapılan düzenleme ajan oturumunun düzenlemesi sayılmaz.

| Rota | Karşılığı | Alanlar |
|---|---|---|
| `/api/merkez/karar/ekle` | `hb karar ekle` | `baslik`*, `karar`*, `gerekce`, `alternatifler[]`, `proje`, `firma`, `kaynaklar[]`, `etiketler[]` |
| `/api/merkez/karar/degistir` | `hb karar degistir` | `id`*, `sha256`*, `karar`*, `gerekce`, `alternatifler[]`, `baslik`, `kaynaklar[]`, `etiketler[]` |
| `/api/merkez/fikir/ekle` | `hb fikir ekle` | `baslik`*, `tur`* (is/saas/yatirim/gelistirme/strateji), `durum` (varsayılan ham), `aciklama`, `not`, `proje`, `firma`, `etiketler[]` |
| `/api/merkez/fikir/guncelle` | `hb fikir guncelle` | `id`*, `sha256`*, en az biri: `durum`, `tur`, `not` |
| `/api/merkez/otomasyon/calisma` | `hb otomasyon calisma` | `id`*, `sha256`*, `sonuc`* (ok/hata), `ozet`* |

Her istek isteğe bağlı `suzgec` alanını da taşır: kenar çubuğundaki firma süzgeci (firma ve proje sayfasında o sayfanın firması).

- **Revizyon:** Liste öğeleri `sha256` alanını taşır (dizindeki `source_sha256`). Değiştirme ve güncelleme istekleri bu değeri geri gönderir. Sunucu dosyanın baytlarının SHA-256 değerini hesaplar; farklıysa **409** döner ve hiçbir şey yazılmaz. Dosya dışarıda düzenlenip henüz eşitlenmediyse kayıt bayat sayılıp görünümden çıkar. Sayfanın gördüğü revizyon dizindekiyle aynıysa yanıt yine 409'dur, değilse 404. hb'nin kendi okuması ile yazması arasında oluşan çakışma (`NoteConflict`) da 409 olur. Panelin denetimi ile hb'nin okuması arasındaki kısa aralık için bkz. [Bilinen sınırlar](#bilinen-sınırlar).
- **Firma kapsamı:** `suzgec` doluysa yalnız o firmanın ya da firmasız kayıtlara ve projelere yazılır. Hedefin firması, projesinin firması ya da (karar eklerken) bir kaynağın firması veya projesinin firması başka bir firmaysa **403** döner. Kaynak bu görünümün dizininde yoksa (ör. henüz eşitlenmemiş bir not), firması dosyanın kendi frontmatter'ındaki `firma` ve `project` alanlarından ve yolundan kapsam modülüyle belirlenir. Dosya okunamıyor, ayrıştırılamıyor ya da vault dışını gösteriyorsa, süzgeç açıkken istek 400 ile reddedilir (fail-closed). Süzgeç yokken panel sahibin tüm firmalar görünümüdür ve kural uygulanmaz. Bilinmeyen süzgeç 400 döner.
- **Fail-closed:** Kayıt defteri okunamıyorsa firma ya da proje işaretli her yazma, süzgeçli her istek ve görünümde bulunamayan her hedef 400 döner. hb de bozuk kayıt defteriyle yeni kayıt yazmaz. Firma işareti taşımayan bir kaydın güncellenmesi sürer.
- **Girdi:** Zorunlu alanlar, uzunluk sınırları (başlık 160, metin 4000, not ve özet 500, etiket 40 karakter; en fazla 10 alternatif, 20 kaynak, 10 etiket) ve enum değerleri denetlenir. Çok satırlı metinde `#` ile başlayan satır kabul edilmez, çünkü kayıt bölümlerini bozar. Git birleştirme işareti satırları (`<<<<<<<`, tek başına `=======`, `>>>>>>>`) da kabul edilmez: böyle bir notu eşitleme reddeder, `hb senkron` de çakışma sayıp durur. Kimlikler hb'nin desenine uyar. Kaynak yolu (vault içinde, var olan dosya) hb tarafından denetlenir ve hb'nin ret mesajı 400 olarak kullanıcıya döner. Beklenmeyen bir hata 500 döner ve ayrıntı yalnız `web/hata.log` dosyasına yazılır.
- **Hedef:** Yalnız bu görünümde gösterilen (gizli, güvenilmeyen ya da kasa sınıfı olmayan) ve hb'nin klasöründe (`kararlar/`, `fikirler/`, `otomasyonlar/`) duran kayıtlar değiştirilebilir. Değiştirilen kararın eski kaydı silinmez: hb onu `degisti` yapar ve yenisine bağlar. Yalnız `aktif` karar değiştirilebilir.
- **Arayüz:** Kararlar görünümünde "Karar ekle", her aktif kararda "Değiştir" düğmesi bulunur. Fikirler görünümünde "Fikir ekle", her fikirde "Durumu güncelle" düğmesi bulunur. Her otomasyonda "Çalışma sonucu gir" düğmesi vardır. Formlar açılır kapanır ve salt okunur modda hiç kurulmaz. Başarıda görünüm yenilenir; hata mesajı bildirim olarak gösterilir.

## Veri erişimi ve firma kuralı

Bütün okumalar çekirdek panelin kullandığı yoldan geçer: `Core.store()` → `MemoryStore(read_only=True)` → `_records()` → `_eligible('internal')` → `_superseded_ids()`. Görünürlük, güven, kasa sınıfı klasörler, dışlamalar ve kaynak tazeliği motorun kendi kapılarıyla uygulanır. Gizli, güvenilmeyen ve kasa sınıfı içerik hiçbir merkez yanıtında yer almaz; testler bunu her endpoint için ayrı ayrı denetler.

Firma kuralı (MIMARI §3.4):

- **Toplu listeler** `all_firms=True` ile okunur. Yerel ve yalnız sahibine açık bu panelde listeyi görüntülemek açık bir kullanıcı eylemi sayılır. Her öğe firma rozetini taşır, katı firmalarda kilit simgesi bulunur.
- **Firma ve proje sayfaları** `_eligible` çağrısına `firma=<F>` geçirir. Bu durumda kapı, başka katı firmalara dokunan kayıtları (ör. firması B olup katı A firmasının projesini anan bir kaydı) ve onlara giden bağlantı satırlarını kendisi çıkarır. Panel bunun üstüne yalnız firması F olan kayıtları gösterir. Böylece A firmasının proje sayfasında B firmasından hiçbir kayıt görünmez.
- **Kayıt defteri okunamıyorsa** sistem fail-closed davranır: firma işareti taşıyan her kayıt gizlenir (`firma` alanı olan ya da `firmalar/` altında bulunan kayıtlar). Firma süzgeci ve firma sayfası 400 döner, sağlık kartı da durumu `gecersiz` gösterir.
- **Kayıt defteri yoksa** upstream davranışı geçerlidir.
- **Kayıt defteri API'si** (`beyin_v3_kapsam`) `importlib` ile tembel yüklenir. Modül yoksa MIMARI §3.2 sırasını izleyen küçük bir yedek okuyucu devreye girer; sağlık kartında "yedek okuyucu" olarak görünür. Panel `hb` CLI modülüne (`beyin_v3_hamzabeyin`) dayanmaz.
- **Last-Session kartlarının** firması kapının `firm_of_label` işleviyle bulunur. Proje sayfası yalnız etiketi o proje olan kartları gösterir.
- **Karar geçmişi:** yerini başka bir karar almış eski karar, halefi bu görünümde görünür durumdaysa geçmiş olarak listelenir. Gizli bir kayıt tarafından emekliye ayrılmış karar listelenmez; upstream'in emeklilik kuralı aynen uygulanır.
- Çekirdek `/api/kayit` kapsamsız okur. Bu yüzden kapı ona katı firma kayıtlarını vermez. Merkezdeki önizleme bu nedenle `/api/merkez/kayit` üzerinden yapılır.

## Dikişler (`# HAMZABEYIN:` ile işaretli)

`git grep HAMZABEYIN -- template/.claude/scripts/beyin_v3_web*.py`

**`beyin_v3_web.py`**

- `_load_plugin()` (~satır 70-100): `beyin_v3_merkez` modülünü isteğe bağlı olarak içe aktarır. Herhangi bir istisnada eklenti yokmuş gibi davranılır. Bu adımda yalnız şunlar alınır:
  - `/api/merkez/` önekli rotalar,
  - `/[a-z][a-z0-9_-]*.(js|css)` adlı statik dosyalardan çekirdekte bulunmayanlar,
  - `MerkezHatasi`.
- `_plugin_call()`: eklentinin `MerkezHatasi(status 4xx, mesaj)` istisnasını `WebError`'a çevirir.
- `do_GET` ve `do_POST`: eklenti rotaları `routes.setdefault(...)` ile eklenir, dolayısıyla çekirdek rota hiçbir zaman ezilmez. Host/Origin, oturum/Bearer, CSRF, JSON ve salt okunur denetimleri ile sürüm değişikliği koruması aynen uygulanır.
- `_page`: `ui.index_page(..., PLUGIN_ASSETS)`.

**`beyin_v3_web_ui.py`**

- `_INDEX` `{extra_head}` yer tutucusunu alır. `index_page(csrf, read_only, extra=())` bu yer tutucuyu `app.js` satırından sonra gelen `<link>` ve `<script defer>` etiketleriyle doldurur; etiketler inline değildir ve CSP `'self'` kuralına uyar.
- `APP_JS` içinde `window.BeyinWeb` (dondurulmuş) tanımlanır: `api` (CSRF'li), `el`, `bosalt`, `bildir`, `zaman`, `saltOkunur`, `gorunumEkle(ad, baslik, yukle, {ilk, gizli})`.
- `goster()` artık `#ad/parca` biçimini tanır ve `parca` dizisini yükleyiciye verir. Bilinmeyen hash `VARSAYILAN` görünüme düşer; eklenti bu değeri `merkez` yapar.

**Yeni dosyalar:** `beyin_v3_merkez.py` (rotalar, kapsam adaptörü, görünüm verisi) ve `beyin_v3_merkez_ui.py` (`MERKEZ_JS`, `MERKEZ_CSS`). İkisi de yalnız stdlib kullanır ve `beyin_v3_web` adını hiç anmaz; bağımlılık yalnız web → eklenti yönündedir.

## Güvenlik

- Eklenti rotaları çekirdek rotalarla aynı korumalardan geçer:
  - Host/Origin/Sec-Fetch-Site denetimi (DNS rebinding savunması),
  - oturum çerezi ya da Bearer,
  - sürüm değişikliğinde 409 ve kapanma.
- Eklentinin POST rotaları (yazma eylemleri) CSRF, Origin, JSON ve salt okunur 403 kurallarını çekirdekten alır; testler bunu hem sahte bir eklentiyle hem gerçek rotalarla denetliyor.
- JS her düğümü `textContent` ve DOM API'leriyle kurar. `innerHTML`, `eval` ve inline stil kullanılmaz, ağdan hiçbir şey yüklenmez.
- `obsidian://` bağlantılarını sunucu kurar ve istemci yalnız `obsidian://open?` önekiyle başlayanları kabul eder.
- **500 yanıtları artık istisna metni taşımıyor.** İstemciye yalnız kısa bir başvuru kodu gider. Ayrıntı (yöntem, yol ve traceback; sorgu dizesi hariç, çünkü arama metni içerebilir) `<state>/web/hata.log` dosyasına yazılır. Dosya 256 KB'ı aşınca `hata.log.1` olarak döndürülür.
- **running.json, Windows:** `chmod 0600` dosyaya Windows ACL'i uygulamaz. Bu yüzden kalıtılmış girdiler `icacls /inheritance:r /grant:r <kullanıcı>:F` ile kaldırılır (System32'deki mutlak yol kullanılır, PATH'e güvenilmez). Bu en iyi çaba esaslıdır: ACL temiz uygulanamazsa ya da dosya okunamaz hale gelirse `icacls /reset` ile kalıtılmış varsayılana dönülür.
- **Çerez:** adı zaten porta bağlı (`beyin_web_<port>`). Tarayıcılar çerezleri porta göre ayırmadığı için aynı makinedeki başka bir yerel sunucu bu çerezi alabilir. Bu kalan risk belgelenmiştir: iş bitince `web durdur` çalıştırılmalı, gerekirse `--read-only` ile açılmalıdır.

## Testler

`tests/v3_merkez_test.py` dosyası 39 test içerir. Fixture iki kurgusal firma kurar: Kuzey Yazılım (katı) ve Güney Stüdyo (açık). Bunlara projeler, kararlar (zincir, gizli ve çapraz firmalı kararlar dahil), fikirler, araştırma, üç otomasyon, Last-Session kartları ve görevler eklenir. Testlerin kapsadıkları:

- Her endpoint 401 (oturum yok ya da sahte çerez), 403 (yabancı Host/Origin) ve 200 durumlarında beklendiği gibi yanıt veriyor ve CSP başlığı taşıyor.
- Sayılar, rozetler ve sağlık alanları doğru.
- Firma süzgeci her listede çalışıyor; bilinmeyen firma 400 dönüyor.
- A firmasının proje ve firma sayfasında B firmasından hiçbir iz yok.
- Karar zinciri doğru kuruluyor.
- Otomasyonlar doğru sınıflandırılıyor.
- Gizli, güvenilmeyen ve kasa sınıfı içerik hiçbir yanıtta görünmüyor.
- Bozuk kayıt defteri fail-closed çalışıyor, eksik kayıt defteri upstream gibi davranıyor.
- Önizleme listelerle aynı kuralları izliyor.
- Eklenti yokken ya da bozukken çekirdek panel değişmeden çalışıyor.
- Çekirdek rota ve statik dosya ezilemiyor; ezilmeye çalışılsa bile dispatch aşamasında korunuyor.
- Eklenti POST rotaları CSRF ve salt okunur kurallarına uyuyor.
- 500 yanıtında istisna metni sızmıyor ve ayrıntı yerel loga yazılıyor.
- Varlık dosyaları denetleniyor: ağ yok, `innerHTML` yok, en/em tire yok.
- Windows ACL kalıtılmış girdi bırakmıyor.
- Aynı veri testleri `beyin_v3_kapsam` olmadan, yedek okuyucuyla da koşuyor.

Çalıştırma (izole ortam):

```
HOME=… USERPROFILE=… LOCALAPPDATA=… APPDATA=… PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8 BEYIN_V3_NO_SPAWN=1 \
  python -m unittest tests.v3_merkez_test tests.v3_web_test tests.v3_homepage_subset_test
```

Yazma eylemlerini `tests/v3_merkez_yazma_test.py` sınar: her eylem için başarılı yazma ve dosya içeriği, CSRF ya da Origin yokken 403, oturum yokken 401, salt okunur modda 403, revizyon çakışmasında 409 (dosya değiştirilip eşitlenmemiş durum dahil), başka firmaya yazmada 403, geçersiz kayıt defterinde 400, hatalı girdide 400, gizli kayıtta 404 ve oturum değişkenlerinin hb çağrısından gizlenmesi.

## Bilinen sınırlar

- Her istek dizini baştan tarar. Firma ve proje sayfaları iki kez tarar: önce bütün firmalarla, sonra o firmanın kapsamıyla. Kişisel bir kasa için bu yeterli; çok büyük kasalarda önbellek gerekebilir.
- Merkez özeti `doctor` CLI'sini beklemez; sağlık kartı onu upstream `/api/doktor` rotasından ayrıca yükler, bu rota da her açılışta `doctor` çalıştırır.
- Panelin revizyon denetimi (dosyanın SHA-256 değeri sayfanın gönderdiğiyle aynı mı) ile hb'nin dosyayı kendi okuması arasında, aynı süreçte milisaniyelik bir aralık kalır. hb'nin `expected_sha256` değeri sayfadan değil hb'nin kendi okumasından gelir. Bu yüzden başka bir sürecin (Obsidian, CLI, senkron) tam bu aralıkta yaptığı değişikliği hb fark etmez: güncelleme o değişikliğin üzerine yazılabilir. hb yalnız kendi okuması ile yazması arasındaki değişikliği yakalar (409). `karar degistir` yeni kaydı eski kaydı güncellemeden önce yazar; bu iki adım arasında bir çakışma olursa yeni kayıt kalır ve hb'nin mesajı (400) bunu açıkça söyler. Aralığı tamamen kapatmak için hb'nin çağıranın beklediği revizyonu (`expected_sha256`) kabul etmesi gerekir. Bu değişiklik `beyin_v3_hamzabeyin.py` dosyasına aittir ve henüz yapılmadı.
- Upstream güncellemesi yamalı `beyin_v3_web*.py` dosyalarının üzerine yazar (bkz. [GUNCELLEME.md](../GUNCELLEME.md)). Dikiş küçük ve işaretli olduğu için yeniden uygulanması kolaydır; upstream'e PR olarak da önerilebilir.
