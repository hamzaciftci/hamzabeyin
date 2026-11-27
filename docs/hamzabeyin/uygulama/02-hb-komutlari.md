# 02 · `beyin.py hb` komutları: kullanım ve uygulama notu

Kaynak şartname: [MIMARI.md §3.1, §4, §6](../MIMARI.md). Cihazlar arası kurulum: [CIHAZLAR.md](../CIHAZLAR.md).
Örneklerdeki firma ve proje adları kurgudur.

## Ne eklendi

- **Yeni modül:** `template/.claude/scripts/beyin_v3_hamzabeyin.py`. Yalnız stdlib kullanır. `add_parser(sub)` ile `hb` alt komutunu kurar, `run(args, vault, state, load_sync)` ile çalıştırır. `run` `(sonuç, çıkış kodu)` döndürür.
- **CLI dikişleri** (`scripts/beyin_v3.py`, hepsi `# HAMZABEYIN:` ile işaretli):
  - `context` komutuna `--firma FIRMA` ve `--tum-firmalar` eklendi. Bu bayraklar verilince `retrieve(firma=..., all_firms=...)` parametrelerine iletilir. Verilmezlerse istek upstream ile aynıdır.
  - `parser()` sonunda `beyin_v3_hamzabeyin.add_parser(sub)` çağrılır. Çağrı `try/except` içindedir: modül bozuk ya da eksikse upstream komutları çalışmaya devam eder, yalnız `hb` bilinmeyen komut olur.
  - `main()` içinde, `--state` doğrulamasından hemen sonra `hb` dalı vardır. Motor (`load_engine`) açılmaz. Not yazan alt komutlar `SyncEngine`'i tembel olarak açar. Claude/Pi oturumunda yazılan bir not, upstream'deki gibi `mark_session_edit` ile receipt hatırlatıcısına bağlanır.
- **Yazma kökleri** (`template/.claude/scripts/beyin_v3_sync.py`, `note_create`): `kararlar/`, `fikirler/`, `arastirmalar/`, `otomasyonlar/` ve `firmalar/` kökleri `notes/` ile `knowledge/` köklerinin yanına eklendi. Hata mesajı değişmedi. Bu adlar hassas klasör listesine (`kasa, finans, musteri, fatura, ozel, gizli …`) takılmaz. Testler bu kayıtların indekslendiğini ve `context` ile bulunduğunu doğrular.

### Yazma kuralları

- **Vault Markdown'u** her zaman motorun kendi yazma yolundan geçer:
  - Yeni kayıt `SyncEngine.note_create` ile yazılır. Üzerine yazmaz, var olan kaynağı reddeder.
  - Güncelleme `SyncEngine.note_edit` ile yapılır: önce `note_read`, sonra beklenen SHA-256 ile tek bir hedefli düzenleme. Arada dosya değiştiyse `NoteConflict` döner ve hiçbir şey yazılmaz.
  - Kilit, niyet journal'ı, gizli bilgi filtresi, tam sync ve readback aynen uygulanır.
  - Frontmatter JSON olarak yazılır. `updated_at` her değişiklikte bugünün tarihine çekilir.
- **`.hamzabeyin.json`** doğrudan yazılan tek vault dosyasıdır. Sıra şöyle:
  1. Vault yazar kilidi alınır.
  2. Dosyanın okunduktan sonra değişmediği kontrol edilir.
  3. Yeni içerik `kapsam.validate_registry` ile doğrulanır.
  4. Dosya atomik olarak yazılır (tmp + fsync + `os.replace`).
  5. `kapsam.load_registry` ile tekrar okunur. Geçersizse önceki baytlar geri konur.
  6. Kayıt defterinden sonra not yazımı başarısız olursa kayıt defteri de geri alınır.
  7. Bozuk bir kayıt defteri hiçbir komutla ezilmez. Önce elle düzeltilmesi gerekir; `hb doktor` bunu bildirir.
- **Kapsam kapısı:** Listeler (`karar/fikir/arastirma/otomasyon liste`) ve `proje durum`, `beyin_v3_kapsam.allowed` üzerinden geçer. Kapı `.beyin-projects.json` klasör eşlemesini de dikkate alır.
  - Katı bir firmanın kayıtları yalnız `--firma F` ile, ya da firması F olan `--proje P` ile görünür.
  - `--tum-firmalar` bu kuralı bilinçli olarak aşar.
  - Gizlenen kayıtların yalnız sayısı (`kapsam_disi`) gösterilir.
  - `karar goster` ve `karar gecmis` de aynı kapıdan geçer: katı firmanın kararı yalnız `--firma F` (ya da `--tum-firmalar`) ile görünür; zincirdeki kapsam dışı halkalar `kapsam_disi` sayısıyla atlanır. Bozuk kayıt defteriyle bütün okuma komutları reddedilir.
  - `proje liste` katı firmaların projelerini kimlik ve firma ile listeler; not içeriği (ad/durum) yalnız `--firma F` ya da `--tum-firmalar` ile gelir. `proje goster/durum <id>` açık proje kimliğini kapsam sayar (`context --project` ve `liste --proje` gibi).

### Çıktı ve çıkış kodları

- CLI her zaman JSON basar (`--json` ile aynı sözleşme). Hatalar stderr'e `{"error", "message"}` olarak yazılır ve çıkış kodu 1'dir.
- `hb doktor`, `hb cihaz kontrol` ve `hb yedek dogrula` sorun bulursa 1 döner. `hb calisma-sistemi durum` sapma varsa, `plan`/`kur` çakışma varsa, `kaldir` bir dosyada hata olursa 1 döner. `hb sizinti-tara` bulgu varsa 1 döner. `hb senkron` çakışmada 3, reddedilen push'ta 1 döner. `hb otomasyon dogrula --hepsi` bir kayıt hata verirse, `hb gunluk` bir adım `hata` ya da `sorun` ise ya da rapor yazılamazsa 1 döner (uyarılar 0).
- **Bilinen sınır:** Kurulu `beyin.py` terminalde (`--json` olmadan) bilmediği komutları `Islem sonucu: <status>` satırına indirir. `hb` için ayrıntılı insan çıktısı istenirse `scripts/beyin_entry.py` dosyasının `human_result` işlevine küçük bir dikiş gerekir. Bu dosya başka bir mühendisin sahipliğinde. O zamana kadar `--json` kullan.

## Komut başvurusu

Tümü `python3 beyin.py hb …` (Windows'ta `py -3 beyin.py hb …`). Kimlikler küçük harf, rakam ve tire içerir (en fazla 63 karakter).

### Firma

```
hb firma ekle kurgu-ajans --ad "Kurgu Ajans A.Ş." --tur danismanlik [--izolasyon kati|acik] [--klasor ek/klasor]
hb firma liste
hb firma goster kurgu-ajans
hb firma guncelle kurgu-ajans [--ad …] [--tur …] [--izolasyon …] [--klasor X] [--klasor-cikar Y]
```

- `--tur`: `danismanlik | kendi | marka | magaza | diger`. İzolasyon varsayılanı `danismanlik`, `marka` ve `magaza` için `kati`, diğerleri için `acik`.
- `klasorler` her zaman `firmalar/<id>` ile başlar. `firmalar/<id>/genel-bakis.md` notu (`kind: firma`) yoksa oluşturulur.
- Şunlar reddedilir: hassas kelime içeren kimlik veya klasör (`ozel-firma`, `musteriler/…`), vault dışına çıkan klasör, başka bir firmaya ait klasör. Sonuncusunu kapsam doğrulaması yakalar ve değişiklik geri alınır.

### Proje

```
hb proje ekle kurgu-site --ad "Kurgu Site" --firma kurgu-ajans --repo https://example.com/kurgu-site.git --yol D:/kod/kurgu-site [--durum aktif] [--kapsam-yok]
hb proje liste
hb proje goster kurgu-site
hb proje bagla kurgu-site --firma diger-firma | --firmasiz [--repo …] [--yol …] [--durum …]
hb proje durum kurgu-site [--limit 5]
```

- `ekle` projeyi firmanın `projeler` listesine ekler.
  - `notes/<id>/genel-bakis.md` dosyası (`kind: proje`, `project`, `firma`, `repo`, `yol`, `durum`) **yalnız yoksa** oluşturulur. Var olan notun baytlarına dokunulmaz.
  - `notes/<id>` klasörü `.beyin-projects.json` dosyasına proje kapsamı olarak eklenir. Böylece elle yazılmış eski notlar da projeye, dolayısıyla firmaya bağlanır. `--kapsam-yok` bunu atlar.
  - `--firma` verilmezse proje firmasız kaydedilir. Notu zaten olan bir klasörde bu yalnız proje kapsamını ekler; `hb doktor`'un "kayıt defterinde olmayan proje klasörleri" uyarısının çözümü budur.
  - Proje durumu yalnız frontmatter'da (`durum`) tutulur. Gövdeye yazılmaz, böylece `bagla --durum` ile çelişmez. Durumu bilinmeyen proje için `--durum bilinmiyor` kullanılır.
- `bagla` projeyi firmalar arasında taşır.
  - Notun frontmatter'ı yalnız not hb ile oluşturulmuşsa (`kind: proje`) güncellenir. Elle yazılmış notun biçimine dokunulmaz; sonuçta buna dair bir not döner.
  - `--firmasiz`, projeyi her firmadan ayırır. Proje kayıt defterinin `firmasiz_projeler` listesine "bilinçli olarak firmasız" diye eklenir; `hb doktor` bu projeler için "firmaya bağlı olmayan projeler" uyarısı vermez, onları `bilincli_firmasiz` alanında listeler. Liste yalnız bu uyarıyı etkiler; firma kapsamı ve izolasyon kapısı listeyi okumaz. Proje sonradan `bagla --firma F` ya da `ekle --firma F` ile firmaya yazılınca listeden çıkar. Bir proje hem listede hem bir firmada görünürse (harf farkı gözetilmez) firma geçerlidir ve doktor uyarır. İşaret "kayıt defterinde olmayan proje klasörleri" uyarısını susturmaz; o klasör önce `hb proje ekle` ile kapsama alınmalıdır. Liste bozuksa (liste değilse ya da metin olmayan öğe içeriyorsa) doktor uyarır ve listeye yazan komutlar dosya elle düzeltilene kadar reddedilir.
- `durum` tek seferlik proje özetidir. Bölümleri:
  - genel bakış
  - açık görevler (`tasks/`, `project` eşleşen, `done` veya `cancelled` olmayan)
  - aktif kararlar
  - son receipt'ler (ref'leri `notes/<proje>/` altında; **her** ref kapıdan geçmeli)
  - `Last-Session` kartları (projeyi anan ve başka bir katı firmanın projesini ya da firmasını anmayan kartlar)

  Hepsi projenin firmasıyla kapsam kapısından geçer. `private` ve `untrusted` kayıtlar alınmaz.

### Karar (MIMARI §4)

```
hb karar ekle --baslik "Veritabanı seçimi" --karar "SQLite kullan" --gerekce "Tek dosya" \
    --alternatif PostgreSQL --alternatif "Düz dosya" --proje kurgu-site \
    --kaynak notes/kurgu-site/genel-bakis.md --etiket mimari [--id k-veritabani]
hb karar liste [--proje P] [--firma F] [--durum aktif|degisti|iptal] [--tum-firmalar]
hb karar goster k-veritabani
hb karar degistir k-veritabani --karar "PostgreSQL kullan" [--gerekce …] [--baslik …] [--yeni-id …]
hb karar gecmis k-veritabani
```

- Kayıt `kararlar/<id>.md` olarak yazılır. Frontmatter: `kind: decision`, `title`, `status`, `project`, `firma`, `tarih`, `supersedes`, `kaynaklar`, `tags`.
- Gövde bölümleri: `## Karar`, `## Gerekce`, `## Alternatifler`, `## Sonuc`, `## Kaynaklar`.
- Varsayılan kimlik `k-YYYYMMDD-<başlık>` biçimindedir. Aynı gün aynı başlık gelirse sona `-2`, `-3` eklenir.
- `--firma` verilmezse firma `--proje`'den türetilir. İkisi çelişirse istek reddedilir.
- `--kaynak` var olan bir vault dosyası olmalıdır. `..` ve mutlak yol reddedilir.
- `degistir` şu sırayla çalışır:
  1. Yeni bir karar kaydı yazar. Kayıt `supersedes: [eski]` taşır, proje, firma ve etiketleri eskisinden devralır. Upstream bu bağla eski kaydı bağlamdan zaten emekli eder.
  2. Eski kaydı beklenen SHA ile düzenler: `status: degisti`, `yerine: <yeni>` ve `## Sonuc` bölümüne tarihli bir satır.

  Yalnız `aktif` bir karar değiştirilebilir. İkinci adım başarısız olursa hata mesajı yeni kaydın yazıldığını açıkça söyler.
- `gecmis` zinciri eskiden yeniye listeler (`supersedes` / `yerine`). `guncel` alanı zincirin son halkasıdır.

### Fikir

```
hb fikir ekle --baslik "Kurgu abonelik kutusu" --tur saas [--durum ham] [--aciklama …] [--not "ilk düşünce"] [--proje …] [--firma …]
hb fikir liste [--durum …] [--tur …] [--proje …] [--firma …] [--tum-firmalar]
hb fikir guncelle <id> [--durum degerlendiriliyor] [--tur …] [--not "pazar araştırması"]
```

`--tur`: `is | saas | yatirim | gelistirme | strateji`. `--durum`: `ham | degerlendiriliyor | kabul | red | uygulandi`. Her güncelleme `## Gecmis` bölümüne tarihli bir satır ekler, örneğin `- 2026-11-24: durum ham -> degerlendiriliyor; pazar araştırması`.

### Araştırma

```
hb arastirma ekle --baslik "Rakip analizi" --konu "kurgu pazar" --kaynak https://example.com/rapor --kaynak notes/kaynak.md [--ozet …] [--proje …] [--firma …]
hb arastirma liste [...]
```

`--kaynak` iki biçim alır: `http(s)` URL ya da var olan bir vault yolu. Diğer şemalar (`ftp://` vb.) reddedilir.

### Otomasyon

```
hb otomasyon ekle gunluk-rapor --amac "Günlük özet üret" --zamanlayici-tur schtasks --zamanlayici-ad "HB Gunluk Rapor" \
    --siklik "günlük 09:00" --yetki vault-okuma [--calisma-alani …] [--dis-sistem evet|hayir] [--fayda …]
hb otomasyon liste [--durum plan|aktif|duraklatildi]
hb otomasyon dogrula gunluk-rapor [--aktif-et]
hb otomasyon dogrula --hepsi [--aktif-et]
hb otomasyon guncelle gunluk-rapor [--durum aktif|plan|duraklatildi] [--yetki-onayi-kim "Ad" --yetki-onayi-kapsam "…"] [--yetki-onayi-kaldir] [alanlar…]
hb otomasyon calisma gunluk-rapor --sonuc ok|hata --ozet "rapor yazıldı"
```

- Frontmatter alanları: `amac`, `calisma_alani`, `yetkiler`, `siklik`, `durum`, `zamanlayici {tur, ad}`, `dis_sistem`, `yetki_onayi {kim, ne_zaman, kapsam}`, `son_calisma`, `son_sonuc {durum, ozet}`, `hata_sayisi`, `fayda`, `dogrulama {zaman, tur, ad, bulundu, not}`.
- **Durum her zaman `plan` olarak başlar.** `aktif` olabilmesi için iki koşul gerekir:
  1. `dogrula` görevi gerçek OS zamanlayıcısında bulmuş olmalı, ve kayıttaki `zamanlayici {tur, ad}` doğrulanan değerle aynı kalmalı.
  2. `dis_sistem: true` ise `yetki_onayi` dolu olmalı. Onay `--yetki-onayi-kim` ve `--yetki-onayi-kapsam` ile verilir; `ne_zaman` otomatik yazılır.
- Zamanlayıcı değişirse eski doğrulama düşer ve kayıt `plan`'a döner. Bulunamayan bir doğrulama da `aktif` kaydı `plan`'a çeker.
- Sorgular salt okunurdur; `subprocess` ile 15 sn zaman aşımıyla çalışır ve **hiçbir zamanlayıcı girdisi oluşturmaz veya değiştirmez**:

  | Zamanlayıcı | Sorgu | Bulundu sayılması için |
  |---|---|---|
  | Windows | `schtasks /Query /TN <ad> /FO LIST` | çıkış kodu 0 |
  | macOS | `launchctl list` | son sütun etikete tam eşit |
  | Linux | `crontab -l` | yorum olmayan bir satırda geçmesi |
  | `claude-scheduled` | yerelde doğrulanamaz | kayıt `plan` kalır, sonuçta not döner |

- `dogrula --hepsi` bütün otomasyon kayıtlarını aynı salt okunur sorguyla sırayla doğrular. Kimlikle birlikte verilemez.
  - Sonuç kayıt başına satır (`onceki_durum`, `durum`, `bulundu`, `not`) ve `ozet` sayıları (`toplam`, `bulundu`, `bulunamadi`, `hata`, `aktif_edilen`, `plana_cekilen`, `durumlar`) döner.
  - Bulunamayan `aktif` kayıt tek kayıttaki kurala göre `plan`'a çekilir. `--aktif-et` kurallara uyanları aktif eder.
  - Bir kaydın hatası (ör. okunamayan not) diğerlerini durdurmaz; o kayıt `status: hata` ile listelenir ve çıkış kodu 1 olur.
- `calisma` şunları günceller: `son_calisma` (ISO zaman), `son_sonuc`, `hata_sayisi` (`hata` sonuçlarının toplamı) ve `## Calismalar` bölümüne bir satır.
- `hb doktor` doğrulanmamış `aktif` kaydı (ör. elle düzenlenmiş) sorun olarak bildirir.

### Yedek

```
hb yedek al [--hedef DIR] [--tut N]
hb yedek liste [--hedef DIR]
hb yedek dogrula <zip>
hb yedek geri-yukle <zip> --hedef YENI_KLASOR [--durum-hedef BOS_KLASOR]
```

- Varsayılan hedef (tümü `--hedef` ile değiştirilebilir):
  - Windows: `%USERPROFILE%\.hamzabeyin\yedekler`. `%LOCALAPPDATA%` bilerek kullanılmaz: MSIX paketli bir uygulamadan (Claude Desktop) başlatılan süreç orada yeni bir klasör açtığında, klasör sessizce `Packages\<paket>\LocalCache` altına yönlendirilir. Paket dışı süreçler onu göremez ve uygulama sıfırlanınca silinir.
  - macOS: `~/Library/Application Support/hamzabeyin/yedekler`
  - Linux: `$XDG_DATA_HOME/hamzabeyin/yedekler`
- Vault içindeki ya da bir senkron klasöründeki (OneDrive, Dropbox, iCloud, Google Drive; `beyin_v3_devices.sync_location`) hedef **reddedilir**.
- Arşiv `hamzabeyin-yedek-YYYYMMDD-HHMMSS.zip` adını alır ve şunları içerir:
  - `vault/…`: `.md`, `.json`, `.canvas`, `.txt` dosyaları. Hariç tutulanlar: `.git/`, `.beyin-note-write/`, `.obsidian/workspace*.json`, `.trash/`, symlink'ler, `*.tmp` ve `*.lock`.
  - `state/memory.sqlite3`: SQLite backup API ile alınmış tutarlı anlık kopya.
  - `manifest.json`: dosya başına `sha256` ve `boyut`.
- `--tut N` hedefte en yeni N yedeği bırakır, eskilerini siler.
- `dogrula` dört şeyi denetler: her hash, manifestte olmayan girdi, güvensiz yol, SQLite `integrity_check`. Bozuksa çıkış kodu 1'dir.
- `geri-yukle`:
  - Önce yedeği doğrular.
  - Yalnız boş ya da var olmayan bir klasöre yazar; var olan dosyanın üstüne asla yazmaz (`open(…, 'xb')`). Çalışan vault ile iç içe hedefleri reddeder.
  - Zip-slip'e karşı güvenlidir: `..`, mutlak yol, `:` içeren bileşen (Windows sürücü değişimi, NTFS akışı) ve `vault/`/`state/` dışı girdi reddedilir.
  - İndeksi varsayılan olarak geri yüklemez, çünkü yeni vault için `sync --full` ile yeniden kurulur. `--durum-hedef` verilirse SQLite kopyası o boş klasöre yazılır.

### Cihaz ve doktor

```
hb cihaz kontrol
hb doktor
```

- `cihaz kontrol` şunları raporlar: makine adı, işletim sistemi, Python yolu ve sürümü, vault ve state yolları, ve bunların senkron servisi.
  - **Sorun sayılanlar** (çıkış kodu 1):
    - state vault içinde ya da bir senkron klasöründe
    - varsayılan yedek klasörü bir senkron klasöründe
    - `.beyin-runtime.json` içindeki state yolu bu cihazda yok
    - senkron git dizini bir senkron klasöründe
    - HamzaBeyin klasörü (`%USERPROFILE%\.hamzabeyin`) MSIX sanallaştırılmış bir yolda
  - `.beyin-runtime.json` dosyasının hiç olmaması yalnız uyarıdır.
  - State yolu `%LOCALAPPDATA%\Packages\…\LocalCache` altındaysa (MSIX sanallaştırması, ör. Claude Desktop'tan başlatılan kurulum) uyarı verilir. Bu durumda kurulum çalışır, ama uygulama sıfırlanınca silinir ve paket dışı süreçler (Codex, git hook'ları, Görev Zamanlayıcı) bu yolu göremez. Düzenli `hb yedek al` önerilir.
- `doktor` şunları denetler:
  - kayıt defterinin geçerliliği (`KapsamHatasi`, fail-closed uyarısıyla)
  - kayıt defterinde ya da proje kapsamında olmayan `notes/<klasör>` klasörleri (`kisiler` ve `kisisel` hariç)
  - firmasız projeler
  - `klasorler` listesi boş olan katı firmalar
  - firmada kayıtlı ama klasörü olmayan projeler
  - doğrulanmamış `aktif` otomasyonlar
  - cihaz kontrolünün tüm bulguları
  - çalışma sistemi kurulumu (`calisma_sistemi`): kurulu değilse sessiz. Kuruluysa sapmalar, başka bir vault için kurulmuş olması ya da okunamayan sahiplik kaydı yalnız uyarıdır, çıkış kodunu değiştirmez. En fazla 10 sapma satırı gösterilir.

### Çalışma sistemi (Claude Code + Codex)

```
hb calisma-sistemi plan [--istemci claude,codex] [--python YOL]
hb calisma-sistemi kur [--istemci ...] [--python YOL] [--uygula]
hb calisma-sistemi durum
hb calisma-sistemi kaldir [--istemci ...] [--uygula]
hb calisma-sistemi proje-bagla KLASOR --proje kuzey-panel [--kaldir] [--uygula]
```

- `beyin_v3_worksystem.py` işlemlerini bu vault ile çalıştırır. Skill'ler, ajanlar ve global talimat bloğu bu komutla kurulur. Ayrıntı: [CALISMA-SISTEMI.md](../CALISMA-SISTEMI.md).
- Yazan eylemler `--uygula` verilmeden yalnız önizleme döner. `plan` hiçbir şey yazmaz.
- Sahiplik kaydında olmayan ya da kurulumdan sonra elle değiştirilmiş bir dosyanın üzerine yazılmaz ve silinmez; "çakışma" olarak raporlanır.
- `proje-bagla` için kimlik, hb kimlik kuralına uyar. Kaldırma, blokta saklanan kayıtla byte düzeyinde geri döner.

### Sızıntı taraması

```
hb sizinti-tara [--yol DIR] [--kelimeler DOSYA]
```

- Varsayılan yol kaynak depodur (`template/` ve `scripts/install_v3.py` bulunan üst klasör). Vault hiçbir zaman varsayılan olarak taranmaz. Kurulu bir vault'ta kaynak depo yoksa `--yol` zorunludur.
- Aranan izler:
  - Yerel kelime listesindeki terimler: satır başına bir terim, `#` yorum. Liste repoya girmez. Arama sırası `scripts/hb_sizinti_kontrol.py` ile aynıdır: önce `%LOCALAPPDATA%/hamzabeyin/sizinti-kelimeleri.txt` (varsa), sonra varsayılan yer olan `~/.config/hamzabeyin/sizinti-kelimeleri.txt` (`$XDG_CONFIG_HOME` varsa onun altı). Bulunan listeler birleşir. `--kelimeler` başka bir dosya verir. Eşleşme büyük/küçük harfe ve Türkçe I/ı/İ farkına duyarsızdır.
  - İzinli liste dışındaki e-posta adresleri (`example.*`, `.test` gibi ayrılmış TLD'ler, GitHub/Anthropic noreply izinlidir).
  - GitHub, `sk-…`, AWS, Slack ve Google anahtar biçimleri ve özel anahtar başlıkları.
- `hb-sizinti: izinli` içeren satır atlanır.
- Çıktıda eşleşmeler maskelenir (`ilk4***(uzunluk)`); kelime listesi asla yazdırılmaz. Bulgu varsa çıkış kodu 1'dir.
- Mantık `scan(path, words) -> list` işlevindedir. Kaynak depoda `scripts/hb_sizinti_kontrol.py` (git hook/CI koruması) varsa `scan` onun kurallarını kullanır: JWT ve Windows kullanıcı profili yolları dahil, depo kökü taranırken kalıcı izinli liste `hb_sizinti_izinli.txt` de uygulanır. Böylece yerel komut ile CI aynı sonucu verir. Betik yoksa (kurulu vault) aynı tür adları ve işaretle yerel kurallar (`_scan_yerel`) çalışır.

### Senkron (private git, git dizini vault dışında)

```
hb senkron kur --uzak <private git URL veya yol> [--git-dir DIR] [--onayla-gizlilik]
hb senkron [--yerel-onayla]   # = hb senkron calistir
hb senkron durum
```

Ayrıntı ve iki cihaz kurulumu: [CIHAZLAR.md](../CIHAZLAR.md). Özet:

- **`kur`:**
  - Varsayılan git dizini `%USERPROFILE%\.hamzabeyin\vault.git` (macOS'ta `~/Library/Application Support/hamzabeyin/vault.git`). Git dizini vault içinde ya da bir senkron klasöründe olamaz. Vault içinde `.git` varsa istek reddedilir.
  - Git her zaman `--git-dir/--work-tree` ile çalışır. Ayarlar: `core.worktree`, `core.autocrlf=false`, `pull.rebase=true`, `rebase.autoStash=true`. Global git kimliği yoksa yerel bir kullanıcı adı ve e-posta yazılır.
  - Hariç tutma listesi vault'a `.gitignore` olarak değil, git dizinindeki `info/exclude` dosyasına yazılır. `info/attributes` dosyasına `receipts/** -text` yazılır.
  - Uzak dal varsa ve yerelde commit yoksa (ikinci cihaz), HEAD ve index uzak dala çekilir. Yalnız eksik dosyalar açılır, farklı yerel dosyalar **ezilmez** ve sonuçta listelenir.
  - Bu liste `senkron.json` dosyasına `inceleme` olarak yazılır. Dosyalar uzak sürümden farklı kaldıkça `hb senkron` hiçbir şey göndermez: `status: inceleme` ve çıkış kodu 3 döner. Böylece yeni kurulumun şablonları öbür cihazdaki gerçek dosyaları ezemez. Kullanıcı ya dosyayı `git checkout -- <dosya>` ile uzak sürüme döndürür ya da `hb senkron --yerel-onayla` ile yerel sürümü bilerek gönderir.
- **Hariç tutulanlar:** `.beyin-runtime.json`, `.beyin-version`, `beyin.py`, `Beyni Guncelle.cmd`, `.claude/scripts/`, `.claude/settings.local.json`, `.claude/hermes-plugin/`, `.codex/`, `.agents/hooks.json`, `.omp/`, `.opencode/`, `.kiro/`, `.pi/`, `.obsidian/workspace*.json`, `.beyin-note-write/`, `.presence/`, `*.lock`, `**/.ham/`, `daily/v3/`, `knowledge/v3/*`, `.trash/`, geçici dosyalar.
  - `knowledge/v3/selftest.json` izlenir, çünkü insan yazımıdır.
  - `daily/v3/` ve `knowledge/v3/outcomes.md` hariç tutulur, çünkü değişmez `receipts/` kaynaklarından her cihazda sync ile yeniden üretilirler (`beyin_v3_projections.project_receipts`, `docs/v3/MULTI-MACHINE.md`). Git'e alınırlarsa öbür cihaz bunları "elle düzenlenmiş görünüm" sayar ve dondurur.
- **Gizlilik denetimi:**
  - URL `github.com` ise ve `gh` kuruluysa `gh repo view <sahip/depo> --json visibility` çalıştırılır. Sonuç `PUBLIC` ise istek reddedilir; `--onayla-gizlilik` bunu aşamaz.
  - Görünürlük belirlenemezse (`gh` yok, GitHub dışı bir sunucu) `--onayla-gizlilik` zorunludur.
  - Yerel yol ya da `file://` uzak depo `yerel` sayılır.
- **`calistir`** şu adımları sırayla yürütür:
  1. `add -A` ve commit (`hb: <makine> <zaman>`).
  2. `fetch`, ardından `pull --rebase --autostash`.
  3. Rebase çatışırsa `rebase --abort` ve `merge` denenir.
  4. Merge de çatışırsa **durur**: çıkış kodu 3, `cakisan_dosyalar` listesi döner. Hiçbir sürüm atılmaz; merge durumu kullanıcının dosyaları birleştirmesi için bırakılır.
  5. Sonraki `hb senkron` çağrısı çakışma işaretleri (`<<<<<<<` / `>>>>>>>`) kalmışsa yine durur. Kalmamışsa birleştirmeyi commit edip devam eder.
  6. `push origin HEAD:main`. **Force-push asla yapılmaz**; push reddedilirse çıkış kodu 1 döner.
  7. Son olarak motorun `sync()` çağrısıyla yerel indeks yenilenir.
- **`durum`** salt okunurdur: `--no-optional-locks status`, son fetch'e göre ileride/geride sayıları, süren işlem ve çakışan dosyalar. Uzak depoya bağlanmaz.
- Cihaz başına ayarlar (git dizini, uzak depo, gizlilik sonucu) `%USERPROFILE%\.hamzabeyin\senkron.json` dosyasında vault yoluna göre tutulur. Bu dosya vault'a girmez.

### Günlük bakım

```
hb gunluk               # = hb gunluk calistir
```

- Modül: `template/.claude/scripts/beyin_v3_gunluk.py` (stdlib). `hb` ayrıştırıcısına `beyin_v3_hamzabeyin.add_parser` içinden eklenir; modül eksik ya da bozuksa diğer `hb` komutları çalışmaya devam eder.
- Sırayla dört adım çalışır. Her adım bağımsızdır: biri hata verirse diğerleri yine çalışır.

  | Adım | Ne yapar | `status` |
  |---|---|---|
  | `doktor` | `hb doktor` özeti (ilk 20 sorun/uyarı) | `sorun`, `uyari` ya da `ok` |
  | `otomasyon_dogrula` | `hb otomasyon dogrula --hepsi` (`--aktif-et` olmadan) | kayıt hatası `hata`, plan'a çekilen varsa `uyari` |
  | `yedek` | `hb yedek al --tut 14` (varsayılan yedek klasörü) | `ok` |
  | `senkron_durum` | `hb senkron durum` (yalnız senkron kuruluysa) | kurulu değilse `atlandi`, çakışma varsa `uyari` |

  Yakalanan bir istisna adımı `status: hata` ve `hata` metniyle kapatır.
- Hiçbir dış sisteme yazmaz ve ağa çıkmaz. Zamanlayıcı sorguları salt okunurdur. Senkron durumu yalnız yerel git sorgusudur; fetch ya da push yapmaz.
  - Vault'a yazılanlar yalnız otomasyon kayıtlarıdır: her kaydın `dogrulama` alanı güncellenir. Bulunamayan `aktif` kaydın `durum` alanı `plan` olur.
  - Vault dışına yazılanlar: yedek zip'i ve rapor.
- Tek bir JSON rapor döner: `adimlar` (adım başına `ad`, `status`, ayrıntı), `ozet` (adım → status), `rapor`, `silinen_eski_raporlar`.
  - Bütün adımlar `ok` ya da `atlandi` ise rapor `status: ok`, değilse `uyari` olur.
  - **Çıkış kodu** yalnız bir adım `hata` ya da `sorun` ise ve rapor yazılamazsa 1'dir. Uyarılar (doktor uyarısı, plan'a çekilen otomasyon, senkron çakışması) raporlanır ama çıkış kodu 0 kalır.
- Rapor vault dışında `<HamzaBeyin klasörü>/gunluk/YYYY-MM-DD-<vault anahtarı>.json` olarak saklanır.
  - Klasör: Windows'ta `%USERPROFILE%\.hamzabeyin\gunluk`, macOS'ta `~/Library/Application Support/hamzabeyin/gunluk`, Linux'ta `$XDG_DATA_HOME/hamzabeyin/gunluk`.
  - Vault anahtarı, çözümlenmiş vault yolunun SHA-256 özetinin ilk 8 onaltılık karakteridir (`beyin_v3_gunluk.vault_anahtari`). Böylece aynı makinedeki iki vault birbirinin raporunu ezmez.
  - Aynı gün yeniden çalışırsa dosya atomik olarak yenilenir. **Vault başına** en yeni 30 rapor tutulur. Başka vault'ların raporlarına ve desene uymayan dosyalara dokunulmaz.
  - Klasör vault ya da bir senkron klasörü içindeyse rapor yazılmaz, `rapor_hatasi` döner ve çıkış kodu 1 olur.

### Günlük bakımı zamanlama

```
hb gunluk zamanla [--saat 09:00] [--python YOL] [--uygula]
hb gunluk zamanla --kaldir [--uygula]
```

- **`--uygula` yoksa yalnız plan gösterilir**, hiçbir şey kaydedilmez ve hiçbir alt süreç çalışmaz. Plan şunları içerir: komutlar (`argv` listesi), Windows için `cmd` ve PowerShell satırları, macOS için plist metni, Linux için crontab satırı.
- Görev `<python> <vault>/beyin.py hb gunluk` çalıştırır. Python varsayılan olarak bu yorumlayıcıdır.
  - `--uygula` için `beyin.py` vault'ta bulunmalı ve iki yol da mutlak olmalıdır.
  - `"`, `%`, `&`, `|`, `<`, `>`, `^` ya da satır sonu içeren yollar plan ve uygulama modunda reddedilir. Gerçek çalıştırma kabuksuzdur, ama gösterilen `cmd` satırı bu karakterlerle güvenli olmaz.
- **Zamanlayıcı adları vault'a özgüdür** (`<anahtar>` = vault anahtarı). Böylece aynı makinedeki iki vault birbirinin görevini ezmez ya da silmez:

  | Sistem | Kayıt | Zamanlayıcı adı |
  |---|---|---|
  | Windows | `schtasks /Create /SC DAILY /TN "HamzaBeyin Gunluk Bakim <anahtar>" /TR "\"<python>\" \"<vault>\beyin.py\" hb gunluk" /ST HH:MM /F` | `HamzaBeyin Gunluk Bakim <anahtar>` |
  | macOS | `~/Library/LaunchAgents/com.hamzabeyin.gunluk.<anahtar>.plist`; günlük klasörü (`StandardErrorPath`) önceden açılır, ardından `launchctl bootout` (yüklüyse) ve `launchctl bootstrap gui/<uid> <plist>` | `com.hamzabeyin.gunluk.<anahtar>` |
  | Linux | `crontab -l` + `crontab -` ile `M H * * * '<python>' '<beyin.py>' hb gunluk >/dev/null 2>&1 # hamzabeyin-gunluk-bakim-<anahtar>` | `hamzabeyin-gunluk-bakim-<anahtar>` |

- **Tırnaklama (Windows):** Komutlar kabuk olmadan `subprocess` listesiyle çalışır (15 sn zaman aşımı, `check=True`). `/TR` içinde iki yol da her zaman çift tırnaklıdır, bu yüzden boşluk, Türkçe karakter (`Masaüstü`) ve tek tırnak güvenlidir. `/TR` 261 karakteri aşarsa istek reddedilir.
  - `cmd` satırı `subprocess.list2cmdline` çıktısıdır (`\"` kaçışı).
  - PowerShell 5.1 yerel komutlarda `\"` kaçışını bozar. Bu yüzden PowerShell satırı `schtasks.exe --% …` biçimindedir.
- **Kayıt kontrolü (`zamanlayici_sonucu.kayit_kontrol`):** Kayıttan sonra saklanan komut geri okunur ve bu vault'un `beyin.py` yolu ile Python'u içerip içermediğine bakılır.
  - Windows'ta `schtasks /Query /TN … /XML` ile `Command`/`Arguments` okunur.
  - macOS'ta plist'in `ProgramArguments` alanı okunur.
  - Linux'ta `crontab -l` ile işaretli tek satır okunur.
  - Sonuç `farkli` ise otomasyon aktif edilmez ve çıkış kodu 1 olur. `okunamadi` yalnız bildirilir.
- Linux'ta yalnız bu vault'un işaretiyle biten satır eklenir, değiştirilir ya da silinir. Kullanıcının diğer satırları korunur.
- **Eski (vault anahtarsız) adlar:** `HamzaBeyin Gunluk Bakim`, `com.hamzabeyin.gunluk` ve `# hamzabeyin-gunluk-bakim` için `--uygula` (kayıt ya da `--kaldir`) şunu yapar:
  - Görevin komut satırında **bu vault'un** `beyin.py` yolu geçiyorsa görev kaldırılır.
  - Okunamayan ya da başka bir vault'a ait görevlere dokunulmaz. Bunlar `eski_gorev` (`dokunulmadi`, Linux'ta `silinen`/`dokunulmayan` sayıları) ile raporlanır.
- **Otomasyon kaydı:** `--uygula` ile kayıttan sonra vault'ta `gunluk-bakim` otomasyonu yoksa oluşturulur.
  - Değerleri: `--zamanlayici-tur schtasks|launchd|cron`, yukarıdaki vault'a özgü ad, `--dis-sistem hayir`, `--yetki vault-okuma --yetki yerel-yedek`, `--siklik "gunluk HH:MM"`.
  - Kayıt varsa ve zamanlayıcısı ya da sıklığı farklıysa güncellenir. Eski anahtarsız adı taşıyan kayıt da bu yolla yeni ada geçer.
  - Ardından `dogrula --aktif-et` çalışır. Böylece kayıt ancak gerçek zamanlayıcıda bulunursa `aktif` olur.
- `--kaldir --uygula` bu vault'un görevini kaldırır (görev yoksa değişiklik yapmaz). Kayıt varsa `dogrula` çalışır ve kayıt `plan`'a döner.
- **Bilinen sınır:** Vault anahtarı yola bağlıdır ve `gunluk-bakim` kaydı tek bir zamanlayıcı adı taşır. Senkronlanan bir vault iki cihazda farklı yollarda (ya da farklı işletim sistemlerinde) duruyorsa:
  - Kayıt yalnız en son `zamanla --uygula` çalışan cihazda `aktif` doğrulanır.
  - Öbür cihazın günlük `dogrula --hepsi` adımı kaydı `plan`'a çeker. Görevin kendisi iki cihazda da çalışmaya devam eder.

## Testler

| Dosya | Kapsam |
|---|---|
| `tests/v3_hb_kayit_test.py` (18 test) | firma (ekle, liste, göster, güncelle, red durumları, geçersiz kayıt defterinin ezilmemesi ve geri alma), proje (ekle, var olan notun korunması, kapsam bağlama, bağla, liste, göster, durum özeti ve kapı), karar (ekle, değiştir zinciri, geçmiş, red durumları, katı firma listeleme, `context --firma/--tum-firmalar`), fikir, araştırma, otomasyon (`schtasks`, `launchd` ve `cron` sorgusu taklit edilir; `claude-scheduled`, dış sistem onayı, çalışma kaydı, doktor), cihaz kontrolü, alt süreç CLI'si (JSON ve çıkış kodu) |
| `tests/v3_hb_gunluk_test.py` (21 test) | `dogrula --hepsi` (bulundu/bulunamadı/hata karışık, hata izolasyonu, kimlikle dışlama), `hb gunluk` (adım sırası, bağımsız adımlar, çıkış kodu, vault dışı ve vault başına rapor, 30 sınırı, ağ ve git çağrısı olmaması), `gunluk zamanla` plan modunun hiçbir şey yazmaması, Windows/macOS/Linux `--uygula` (zamanlayıcı taklit edilir; gerçek zamanlayıcıya görev eklenmez), vault'a özgü adlar ve aynı makinede iki vault, eski anahtarsız görevin yalnız bu vault'unki ise kaldırılması, kayıt kontrolü (`farkli` aktif etmez), launchd günlük klasörünün önceden açılması, `/TR` tırnaklaması (boşluk, Türkçe karakter, tek tırnak; Windows'ta `CommandLineToArgvW`, cmd ve PowerShell `--%` ile argv geri dönüşü), `& | < > ^` içeren yolların reddi, `gunluk-bakim` otomasyon kaydının oluşturulması ve aktif edilmesi |
| `tests/v3_hb_yedek_test.py` (14 test) | yedek → doğrula → geri yükle turu ve hash eşitliği, SQLite kopyası, saklama sayısı (`--tut`), vault ve senkron klasörü hedeflerinin reddi, dolu hedefin ve kurcalanmış arşivin reddi, zip-slip (beş girdi biçimi), sızıntı taraması (bulgu, temiz dosya, maskeleme, yerel liste, çıkış kodu), iki çalışma ağacıyla senkron (bare uzak depo; info/exclude kapsamı, ikinci cihaz kurulumu, çift yön, farklı yerel dosyaların inceleme kapısı ve `--yerel-onayla`), çakışmada durma ve çözüm sonrası devam, red durumları, public uzak deponun reddi (`gh` taklit edilir) |

Çalıştırma (izole ortam):

```
HOME=<tmp> USERPROFILE=<tmp> LOCALAPPDATA=<tmp>/la APPDATA=<tmp>/ad PYTHONDONTWRITEBYTECODE=1 \
PYTHONIOENCODING=utf-8 BEYIN_V3_NO_SPAWN=1 python -m unittest v3_hb_kayit_test v3_hb_yedek_test
```

Senkron testleri git ister; git yoksa atlanır. Bu testlerin ortamı tamamen temizlenir. Bunun nedeni: Git Bash'ten devralınan `MSYSTEM`, yalıtılmış `PATH` ile birlikte Windows'ta `git fetch` sürecini çökertir (0xC0000005).
