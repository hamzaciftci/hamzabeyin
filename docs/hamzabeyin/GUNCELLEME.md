# HamzaBeyin · Fork-güvenli güncelleme, upstream merge ve sızıntı koruması

> HamzaBeyin, [avenoxai/avenoxbeyin](https://github.com/avenoxai/avenoxbeyin) (MIT) tabanlı kişisel bir fork'tur. Orijinal telif satırı `LICENSE` dosyasında olduğu gibi kalır; hiçbir merge'de silinmez.
> Arka plan analizi: [analysis/05-kurulum-guncelleme-yedek-senkron.md](analysis/05-kurulum-guncelleme-yedek-senkron.md) §3, §4, §10, §11.

## 1. Kısaca

| Konu | Karar |
|---|---|
| Güncelleme kaynağı | Yalnız `hamzaciftci/hamzabeyin` GitHub stable release'leri. Upstream release'leri reddedilir. |
| Nerede tanımlı | `template/.claude/scripts/beyin_v3_releases.py` → `RELEASE_REPO`. `OFFICIAL`, `WEB`, `OFFICIAL_WEBS` bundan türetilir. |
| Ortam değişkeni | **Yok.** Kaynak env ile değiştirilemez (yönlendirme saldırısı kapısı açmamak için). |
| User-Agent | `hamzabeyin-updater` |
| Kilit | `tests/v3_hb_fork_guard_test.py`. Upstream merge'ü bu ayarları geri alırsa CI kırmızı olur. |
| Sürüm şeması | `<upstream MAJOR.MINOR>.1xx` → upstream 3.15.0 tabanında `3.15.100`, `3.15.101` … |
| Upstream'e push | Kapalı: `git remote set-url --push upstream no_push` (bu çalışma kopyasında uygulandı). |
| Sızıntı koruması | `scripts/hb_sizinti_kontrol.py` + `scripts/hb_git_hooks_kur.py` (pre-commit, pre-push) + CI. |

Neden önemli: Upstream kodu kurulu bir vault'ta `beyin.py update` çalışınca, kaynağı upstream olan updater upstream paketini **çakışma vermeden** fork kodunun üzerine yazardı. Artık kurulu updater yalnız fork'u okur; bir upstream asset URL'i `invalid_asset`, önbellekteki upstream `release_url` değeri `invalid_release_cache` hatası verir.

## 2. Sürüm şeması

- Biçim katı `X.Y.Z` olarak kalır. Updater, builder ve `release.yml` yalnız bunu kabul eder; `-hamza.1` gibi son ekler eski updater'larca reddedilir.
- Fork sürümü = dayandığı upstream sürümünün `MAJOR.MINOR` değeri + `PATCH = 100 + n`.
  - upstream `3.15.0` → fork `3.15.100`, düzeltmeler `3.15.101`, `3.15.102` …
  - upstream `3.15.1` merge edilirse fork PATCH'i `1xx` aralığında artmaya devam eder (ör. `3.15.103`). Taban sürüm sürüm notuna yazılır.
  - upstream `3.16.0` merge edilince fork `3.16.100` olur.
- Böylece fork sürümü dayandığı upstream sürümünden her zaman büyüktür, sayısal sıralama doğru çalışır ve upstream kurulumundan fork'a geçiş "downgrade" sayılmaz.
- Her sürümün notu `docs/v3/releases/<sürüm>.md` dosyasındadır ve **hangi upstream sürümüne dayandığını** yazar. `release.yml` bu dosya yoksa build'i durdurur. Koruma testi `VERSION` değerinin PATCH ≥ 100 olduğunu ve notun var olduğunu denetler.
- Sürüm notlarına kişisel veri (gerçek firma, proje, kişi adı, yol) yazılmaz.

## 3. Upstream merge prosedürü (adım adım)

Önkoşul: çalışma ağacı temiz, `main` fork ürünüdür.

1. **Upstream'i al**
   ```sh
   git fetch upstream --tags
   git log --oneline main..upstream/main | head
   ```
2. **Senkron dalı aç**
   ```sh
   git switch -c sync/upstream-<upstream-sürüm> main
   git merge --no-ff upstream/main
   ```
3. **Çakışmaları çöz.** Fork dikişleri `# HAMZABEYIN:` yorumlarıyla işaretlidir:
   ```sh
   git grep -n "HAMZABEYIN"
   ```
   Kural: fork'un kaynak/güven ayarları (`beyin_v3_releases.py` başı, `beyin.md` kural 4 ve indirme adresleri, README/UPDATE.md kurulum bağlantıları, `release.yml` yayın sonrası kontrolü) **her zaman fork tarafında** kalır. Upstream'in geri kalan değişiklikleri alınır.
4. **Upstream'in yeni bağlantılarını tara.** Upstream yeni bir `avenoxai/avenoxbeyin/releases` ya da `.../blob/main/docs/...` bağlantısı eklemiş olabilir:
   ```sh
   git grep -n "avenoxai/avenoxbeyin" -- beyin.md README.md docs/v3/UPDATE.md scripts template
   ```
   Kurulum/güncelleme yönlendirenleri fork'a çevir; atıf satırlarını ve tarihsel upstream sürüm bağlantılarını koru.
5. **Sürümü yükselt.** `VERSION` → §2'ye göre yeni değer. `docs/v3/releases/<yeni>.md` notunu ekle; taban upstream sürümünü yaz.
6. **Sızıntı taraması.** Upstream yeni test fixture'ları (sahte anahtar, yer tutucu Windows profil yolu) getirmiş olabilir:
   ```sh
   python scripts/hb_sizinti_kontrol.py --tree . --no-local-words
   ```
   Bulgu yalnız upstream'in sentetik fixture'ıysa adayları üret, **her satırı tek tek incele** ve `scripts/hb_sizinti_izinli.txt` dosyasına ekle:
   ```sh
   python scripts/hb_sizinti_kontrol.py --tree . --no-local-words --allowlist-lines
   ```
   Upstream dokümanlarını toplu düzenleme. Fork'a ait içerik allowlist'e eklenmez; bilinçli fixture satırına `hb-sizinti: izinli` işareti konur.
7. **Testler (izole ortam):** `HOME`, `USERPROFILE`, `LOCALAPPDATA`, `APPDATA` geçici bir klasöre; `PYTHONDONTWRITEBYTECODE=1`, `PYTHONIOENCODING=utf-8`, `BEYIN_V3_NO_SPAWN=1`.
   ```sh
   python -m unittest discover -s tests -p "v3_hb_*test.py"      # önce fork korumaları
   python -m unittest discover -s tests -p "v3_*test.py"          # tam paket
   python scripts/evaluate_v3.py
   ```
   `v3_hb_fork_guard_test` kırmızıysa merge fork ayarını geri almıştır: 3. adıma dön.
8. **PR aç** (`sync/upstream-<sürüm>` → `main`, origin üzerinde). `v3.yml`, `release.yml` (verify) ve `hamzabeyin.yml` yeşil olmalı.
9. **Merge ve yayın:** `main`'e al, sonra Actions'ta `Verified V3 release package` iş akışını `main` üzerinde `publish=true` ile elle tetikle. Yayın sonrası adım, updater'ın `RELEASE_REPO` değerinin yayınlanan depo (`GITHUB_REPOSITORY`) olduğunu ve latest'i görebildiğini doğrular.

## 4. Release üretimi ve paketleme

- Paket: `python scripts/build_v3_release.py --version <VERSION> --output dist/beyin-v3-<VERSION>.zip` (yanına `.sha256` yazar).
- Runtime modülleri `template/.claude/scripts/beyin_v3*.py` glob'u ile alınır. Builder, installer dosya planı (`install_v3.py`) ve updater allowlist'i (`beyin_v3(_[a-z]+)*.py`) aynı deseni kullanır. Fork modülleri (`beyin_v3_kapsam.py`, `beyin_v3_hamzabeyin.py`, `beyin_v3_merkez.py`, `beyin_v3_merkez_ui.py`) bu yüzden ek ayar istemez; koruma testi adların desene uyduğunu, var olanların pakete ve kurulum planına girdiğini denetler.
- Modül adında rakam, büyük harf ya da `-` olamaz; olursa eski updater'lar paketi reddeder.
- Skill ya da başka dosya dağıtmak gerekirse `allowed()`, `MANAGED_SKILL_PATHS`, `build_v3_release.py` ve installer planı birlikte genişletilir. Eski updater'lar yeni yolları reddedeceği için o sürüme geçiş bir kez `--package` ile yapılır.

### 4.1 İmzalı yayın (HB-02, KARARLAR T-22)

Güncelleyici yalnız Ed25519 ile imzalanmış paketi kurar. İmza `beyin-v3-<VERSION>.zip.sig` varlığındadır ve `beyin_v3_imza.RELEASE_KEYS` içindeki gömülü anahtarlardan biriyle doğrulanmalıdır. İmza paket adını da kapsar, yani bir imza başka bir dosyaya taşınamaz. İmzasız ya da doğrulanamayan paket indirildiği yerde reddedilir ve diske yazılmaz.

Yayın akışı:

1. `VERSION` ve `docs/v3/releases/<VERSION>.md` güncellenir, `main`'e push edilir.
2. CI derler ve doğrular: `gh workflow run release.yml -f publish=true` bütün platform matrisini, yükseltme, geri alma ve kurtarma denetimlerini çalıştırır ve release'i **taslak** olarak açar. CI hiçbir zaman imza atmaz ve release'i "latest" yapmaz; bunu koruma testi kilitler.
3. Bakımcının makinesinde imzala ve yayınla:

   ```
   python scripts/hb_release_yayinla.py            # plan: engeller, varlıklar, anahtar
   python scripts/hb_release_yayinla.py --uygula
   ```

   Betik şu adımları yürütür:
   1. Taslaktaki baytları indirir.
   2. Baytları CI'ın yazdığı `.sha256` ile karşılaştırır.
   3. Yerel anahtarla imzalar. Anahtar gömülü listede değilse durur.
   4. `.sig` dosyasını yükler ve release'i yayınlar.
   5. Paketi gerçek güncelleyici yoluyla (`_download`: boyut, digest, `.sha256`, imza) herkese açık API'den yeniden indirir ve doğrular.

Anahtar yönetimi:

- Gizli anahtar `~/.hamzabeyin/release-imza/ed25519.seed` dosyasındadır. Dosya yalnız sahibine açıktır. Depoda, vault'ta ve CI'da bulunmaz. Bir parola yöneticisine yedeklenmelidir.
- Anahtar ilk kez `python scripts/hb_release_imzala.py anahtar-olustur` ile üretilir. Açık anahtar `RELEASE_KEYS` listesine eklenir.
- Anahtar değişimi: yeni açık anahtar eskisiyle birlikte listeye eklenip bir sürüm yayınlanır, sonraki sürümde eski anahtar çıkarılır.
- Anahtar kaybolursa: yeni anahtarla imzalanan paketi eski kurulumlar reddeder. Bu kurulumlar bir kez kaynaktan (`install_v3.py`) ya da `--package` ile güncellenir.
- `beyin.py update --package <zip>` yerel bir dosyayı kurar ve **imza denetimi yapmaz** (upstream davranışı). Yalnız kendi derlediğin ya da `hb_release_imzala.py dogrula` ile denetlediğin paket için kullanılır.

## 5. Mevcut upstream kurulumundan fork'a ilk geçiş

Kurulu vault'taki updater hâlâ upstream'i okur (bootstrap sorunu). Bu yüzden geçiş **bir kez yerel paketle** yapılır. Bundan sonra vault'un updater'ı fork'u okur.

1. **Bildirimi kapat** (upstream'in "yeni sürüm" bildirimi kafa karıştırmasın):
   ```sh
   python3 beyin.py preferences --update-notifications off     # Windows: py -3 beyin.py ...
   ```
2. **Paketi edin**
   - Fork release'i yayınlandıysa: `https://github.com/hamzaciftci/hamzabeyin/releases/latest` adresinden `beyin-v3-X.Y.Z.zip` ve `.sha256` indir, SHA-256 değerini karşılaştır.
   - Ya da fork checkout'undan yerelde üret: `python scripts/build_v3_release.py --version "$(cat VERSION)" --output dist/beyin-v3-<sürüm>.zip`.
3. **Yol A: kurulu updater ile (önerilen)**, vault klasöründe:
   ```sh
   python3 beyin.py update --check --package /tam/yol/beyin-v3-3.15.100.zip
   python3 beyin.py update --package /tam/yol/beyin-v3-3.15.100.zip
   ```
   Kurulu upstream updater paketi kendi allowlist'i, checksum'ları ve ön denemesiyle doğrular. Fork sürümü kurulu sürümden büyük olduğu için downgrade sayılmaz. Kurulu upstream sürümü fork'tan **büyükse** (ör. kurulu 3.16.0, fork 3.15.1xx) güncelleme reddedilir; fork o upstream sürümünü merge edip `3.16.100` yayınlayana kadar bekle.
4. **Yol B: kaynak kurulum** (fork checkout'undan ya da açılmış paketten):
   ```sh
   python3 scripts/install_v3.py --vault "/tam/yol/Kasa" --plan    # önce yalnız plan
   python3 scripts/install_v3.py --vault "/tam/yol/Kasa"
   ```
   Checkout'tan kurulumda sürüm `VERSION` dosyasından gelir. Yönetilen bir dosya elle değiştirilmişse installer `Reinstall conflict` ile durur; dosyayı incelemeden zorlama.
5. **Doğrula**
   ```sh
   python3 beyin.py doctor --human
   python3 beyin.py update --check --metadata-only
   ```
   Vault'taki `.claude/scripts/beyin_v3_releases.py` içinde `RELEASE_REPO = 'hamzaciftci/hamzabeyin'` satırı olmalıdır. Fork'ta henüz stable release yoksa metadata kontrolü "unavailable" döner; bu beklenir, güncel olduğun anlamına gelmez.
6. **Bildirimi aç:** `beyin.py preferences --update-notifications on`.
7. Geri dönüş gerekirse tek seviye: `beyin.py rollback`.

Her makinede (Windows ve macOS) ayrı yapılır; state klasörü her makinede yereldir ve senkron klasörüne konmaz.

## 6. Sızıntı koruması (public repo)

`scripts/hb_sizinti_kontrol.py` yalnız standart kütüphane kullanır ve şunları arar:

- izin listesi dışındaki e-posta adresleri (izinli: `noreply@anthropic.com`, GitHub noreply adresleri, `example.com/org/net`, `.test`/`.invalid` gibi ayrılmış alan adları),
- anahtar/token biçimleri: `ghp_`/`gho_`/…, `github_pat_`, `sk-…`, `AKIA…`, `xox…`, Google `AIza…`, özel anahtar başlıkları, JWT benzeri üçlüler,
- gerçek ad taşıyan Windows profil yolları (`C:\Users\<ad>\...`; `<kullanici>`, `%USERNAME%`, `Public` gibi yer tutucular serbest),
- **yerel kelime listesi**: `%LOCALAPPDATA%\hamzabeyin\sizinti-kelimeleri.txt` ya da `~/.config/hamzabeyin/sizinti-kelimeleri.txt`. Her satır bir terim, `#` yorum; büyük/küçük harf duyarsız ve Türkçe uyumlu (I, ı, İ, i eşleşir). Bu dosya **asla** git'e girmez; firma, proje ve kişi adlarını buraya yaz.
- pre-push modunda ayrıca gönderilen commit'lerin yazar/committer e-postaları (gerçek adres yerine GitHub noreply adresi kullan: `git config user.email <id>+<kullanici>@users.noreply.github.com`).

Kullanım:

```sh
python scripts/hb_git_hooks_kur.py                 # pre-commit + pre-push kancalarını kur
python scripts/hb_git_hooks_kur.py --kaldir        # yalnız bu kancaları kaldır
python scripts/hb_sizinti_kontrol.py --staged      # indeksteki içerik (pre-commit bunu çalıştırır)
python scripts/hb_sizinti_kontrol.py --tree .      # bütün ağaç (CI bunu --no-local-words ile çalıştırır)
```

- Çıkış kodu 0 temiz, 1 bulgu var (`dosya:satır: tür: maskeli-değer`), 2 kullanım/git hatası. Bulunan değer çıktıda maskelenir; CI logları temiz kalır.
- Kanca Python yolunu kurulum anında `sys.executable` ile sabitler. Python taşınır ya da güncellenirse kurucuyu yeniden çalıştır. Var olan yabancı bir kanca `--force` olmadan ezilmez (`--force` onu `.hb-yedek` olarak saklar).
- Bilinçli fixture satırı: satıra `hb-sizinti: izinli` ekle.
- Upstream'den gelen sentetik içerik `scripts/hb_sizinti_izinli.txt` dosyasında **yol + tür + değer özeti (SHA-256 ilk 16 hane)** ile tek tek izinlidir; dosya değerin kendisini tekrar etmez.
- pre-push, uzak dallarda olmayan commit'leri tarar. Upstream merge dalını göndermeden önce `git fetch upstream` yap; aksi halde upstream geçmişi de taranır.
- `--no-verify` kancayı atlar; CI'daki `hamzabeyin.yml` yine de ağacı tarar. Kişisel kelimeler CI'da yoktur, onları yalnız yerel kanca yakalar.

## 7. CI

| İş akışı | Fork notu |
|---|---|
| `hamzabeyin.yml` | Her push/PR: ağaç sızıntı taraması (genel desenler) + `v3_hb_*` testleri. `contents: read`, action'lar SHA ile sabitli. |
| `release.yml` | Yayın başlığı "HamzaBeyin". Yayın sonrası kontrol `RELEASE_REPO == GITHUB_REPOSITORY` olduğunu ve updater'ın fork latest'ini gördüğünü doğrular. |
| `release.yml` build + `scripts/download_v3_release_baselines.sh` | Upstream'in tarihsel `3.0.2` ve `3.1.0` paketlerini **salt okunur** indirir. Bunlar yalnız "şuradan yükseltme" baseline'ıdır; fork updater'ı onlara güvenmez, kurmaz. Upstream bu asset'leri silerse fork release'ine aynala ve URL'yi betiğe ilk argüman olarak ver. |
| `jev-quality.yml` | Aynı gerekçeyle upstream `v3.1.0` baseline'ını salt okunur indirir. |

## 8. Push güvenliği

```sh
git remote set-url --push upstream no_push
git remote -v        # upstream (push) satırı "no_push" göstermeli
```

Bu yalnız yerel push adresini değiştirir; fetch çalışmaya devam eder. Yeni bir klonda tekrar uygulanmalıdır.

## 9. Sonraki adımlar (G, kapsam dışı)

- Release imzası (minisign/sigstore) ve updater'a gömülü açık anahtar: checksum bugün aynı yayıncıdan gelir.
- `after_update_steps` için izinli komut listesi.
- Güncelleme öncesi state klasörü ve vault için tarihli yedek alan fork betiği (upstream rollback tek seviyelidir).
