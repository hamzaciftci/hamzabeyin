# Test ve doğrulama sonuçları

İlk sürüm (3.15.100), 2026-11-24, Windows 11, Python 3.14.2. Bütün testler izole ortamda koştu: HOME, USERPROFILE, LOCALAPPDATA, APPDATA ve TEMP geçici dizinlere yönlendirildi, `BEYIN_V3_NO_SPAWN=1` ayarlıydı. macOS'ta test koşulmadı.

## 1. Upstream baseline (değiştirilmemiş kod)

`python -m unittest discover -s tests -p "v3_*test.py"`, modül başına ayrı süreç.

| Sonuç | Sayı |
|---|---|
| Test | 4.318 |
| Hata | 2. İkisi de `WinError 1314`: symlink oluşturma yetkisi yok (ortam). |
| Atlanan | 224 |

## 2. HamzaBeyin, tam paket

Kod kopyası (snapshot) 4 paralel parçaya bölündü.

| Parça | Test | Başarısız | Hata | Atlanan |
|---|---|---|---|---|
| 0 | 1.134 | 1 | 2 | 46 |
| 1 | 1.029 | 0 | 6 | 63 |
| 2 | 1.134 | 2 | 3 | 67 |
| 3 | 1.079 | 8 | 3 | 39 |
| **Toplam** | **4.376** | 11 | 14 | 215 |

Bulguların hepsi ortam ya da koşucu kaynaklıdır, hiçbiri kod regresyonu değildir:

- **11 içe aktarma hatası:** parça koşucusu proje kökünü `sys.path`'e eklemiyordu, bu yüzden `from tests.… import` başarısız oldu. Etkilenen 11 modül `discover` ile aynı yol düzeniyle (`PYTHONPATH=tests`) seri olarak yeniden koştu ve geçti.
- **8 kilit ve yarış testi** (`v3_note_compact_lock_test`, `v3_companion_hygiene_test`), 1 gecikme sınırı (`v3_search_benchmark`, 322 ms > 150 ms) ve 1 görünmez konsol testi (`v3_background_window_test`): 4 paralel parçanın yüküyle 20 saniyelik bekleme süreleri ve gecikme sınırı aşıldı. Seri koşuda hepsi geçti.
- **2 Yakala Windows kısayol testi:** `.lnk` argüman alanı yaklaşık 260 karakterde kesiliyor. Bunu tetikleyen, çok uzun geçici dizin yoluydu. Kısa bir TEMP yoluyla koşuda ikisi de geçti.
- **2 symlink hatası** (`WinError 1314`): baseline'daki ortam hatasının aynısı.
- **1 zaman aşımı** (`v3_homepage_create_test`, 40 sn alt süreç): seri koşu aynı makinede başka bir iş yükü sürerken yapıldı. Aynı test paralel parçada geçti.

Seri yeniden koşu: 18 modül, 326 test. Kalan bulgular yalnız symlink hataları (ortam), yükten kaynaklanan homepage zaman aşımı ve kısa TEMP ile geçen kısayol testleridir.

## 3. HamzaBeyin testleri (son kod)

| Paket | Test | Sonuç |
|---|---|---|
| `v3_hb_*test.py` (kapsam, kayıtlar, yedek, güvenlik, sızıntı, fork koruması, inceleme düzeltmeleri) | 129 | OK |
| `v3_merkez_test.py` (kontrol merkezi) | 39 | OK |
| `v3_worksystem_test.py` | tümü | OK |

`v3_merkez_test` arada bir 10 saniyelik soket zaman aşımına düşüyordu. Nedeni, özet rotasının her istekte tam `doctor` komutunu çalıştırmasıydı; gerçek vault'ta bu yaklaşık 63 saniye sürüyor. Doctor artık sayfaya ayrı ve asenkron yükleniyor. Bundan sonra paket iki ardışık koşuda geçti, süresi de yaklaşık 200 saniyeden 80 saniyeye indi. Panel gerçek vault'ta tarayıcıda açılıp doğrulandı.

## 4. İzole test vault'unda orijinal sistem (analiz aşaması)

Kayıt, geri çağırma, receipt ve hook enjeksiyonu çalıştı. Kapsamsız hook'ta iki firmanın gizli notlarının birlikte enjekte edildiği gözlendi. Firma izolasyon kapısı bunun için yazıldı ve bir kanarya testiyle kilitlendi (`tests/v3_hb_kapsam_test.py`).

## 5. Gerçek vault'ta kabul (kişisel veri içermeyen özet)

Vault upstream 3.10.0'dan 3.15.100'e kaynaktan yükseltildi. Kullanıcı notlarına dokunulmadı; yalnız yönetilen 93 çalışma zamanı dosyası yazıldı. Kayıt defterinde 6 katı firma ve 25 proje var.

| Kontrol | Sonuç |
|---|---|
| Kurulumdan önce yedek, hash doğrulaması | tamam (342 dosya + SQLite) |
| Kurulum provası: vault kopyası, izole ortam | tamam |
| `context --project <A firmasının projesi>` | yalnız A firması ve firmasız kayıtlar |
| `context --project <B firmasının projesi>` | yalnız B firması ve firmasız kayıtlar |
| `context`, proje yok / kendi projesi | katı firma kaydı yok |
| Vault hook'u (SessionStart), vault kökünde | katı firma içeriği yok |
| Vault hook'u, A firmasının klasöründe | A firmasının konuları var, B yok |
| Vault hook'u, B firmasının klasöründe | B firmasının konuları var, A yok |
| `hb karar` ile kaydedilen kararın `context` ile geri çağrılması | karar ilk sırada |
| `hb doktor`, `doctor` | sorun yok; uyarılar: firmasız kişisel projeler (beklenen), MSIX state yolu |
| `hb yedek al` → `dogrula` → `geri-yukle` (boş klasöre) | tamam; notlar ve kayıt defteri birebir aynı |
| `hb senkron kur` + ilk `hb senkron` (private depo) | tamam; makineye özel dosyalar gönderilmedi |
| Vault'ta anahtar ve token taraması | bulgu yok (yalnız e-posta adresleri) |
| Codex global bridge | kuruldu (`~/.codex/hooks.json`); gerçek bir Codex oturumunda doğrulanmadı |

## 6. Bağımsız kabul incelemesi

Fable ajanı kodu kabul ölçütlerine göre inceledi. Sonuç: şartlı kabul, 12 bulgu (2 yüksek, 6 orta, 4 düşük). Hepsi düzeltildi ve her birine regresyon testi eklendi (`tests/v3_hb_inceleme_test.py`, [uygulama/01](uygulama/01-kapsam.md)).

Gerçek vault geçişinde üç hata bulunup düzeltildi:

1. `hb proje ekle`, notu zaten olan firmasız bir projeyi reddediyordu. Oysa `hb doktor` tam bu komutu öneriyordu.
2. `hb proje bagla --durum`, frontmatter'ı güncelliyordu ama gövdedeki durum satırını eski halinde bırakıyordu.
3. Kontrol merkezinin ilk sayfası `doctor` komutunu beklediği için gerçek vault'ta bir dakikadan uzun süre takılıyordu.

Üçü için de regresyon testi ya da test doğrulaması var.

## Doğrulanmayanlar

- macOS kurulumu, senkronun ikinci cihazda ilk alımı ve `hb cihaz kontrol` (Mac'e erişim yok).
- Codex hook'larının gerçek bir Codex oturumunda tetiklenmesi.
- GitHub release akışı: fork release'i yayınlanmadı, `beyin.py update` fork paketiyle denenmedi.

## 7. İkinci tur (3.15.101), 2026-11-27

### Yeni ve değişen paketlerin testleri (Windows 11, Python 3.14)

| Paket | Test | Sonuç |
|---|---|---|
| `v3_hb_*test.py` (hepsi: kapsam, kayıt, yedek, senkron, güvenlik, sızıntı, fork koruması, state taşıma, imza, yayın, günlük bakım, Yakala GitHub, MCP) | 229 | OK (2 atlanan: Mac betiği testleri Windows'ta POSIX kabuğu ister) |
| `v3_merkez*test.py` (kontrol merkezi ve yazma eylemleri) | 54 | OK |
| `v3_releases_test`, `v3_web_test`, `v3_public_entry_test` | 73 | OK |
| `v3_update_test`, `v3_releases_test`, `v3_secret_filter_test`, `v3_state_location_test` (imza kapısından sonra) | 104 | OK |
| Mac kurulum betiği, Git Bash ile yerelde (`HB_BASH`) | 2 | OK |

- **Ed25519:** RFC 8032 §7.1 test vektörleri (1-3) geçti. Bağımsız incelemede `cryptography` kütüphanesiyle 30 rastgele anahtar ve mesajda bayt düzeyinde aynı çıktı alındı.
- **CI'ın bulduğu gerçek hata:** Ubuntu'da iki cihazlı Mac kurulum testi, macOS/Linux başlatıcılarının (`Beyni Güncelle.sh`) senkrona girdiğini yakaladı. Hariç tutma listesi düzeltildi, regresyon testi eklendi. Aynı CI koşusunda Ubuntu'da 4.549 testin geri kalanı geçti.
- **Kontrol merkezi:** Geçici kurgusal bir vault'ta tarayıcıda uçtan uca denendi. Karar değiştirme sonrası eski kayıt `degisti`, yenisi `aktif` göründü; yerine geçme zinciri iki yönde de görünüyor; konsolda hata yok.

### Gerçek vault (kişisel veri içermeyen özet)

| Kontrol | Sonuç |
|---|---|
| 207 Claude proje hafızasının aktarımı | 207 yazıldı, 0 hata. Aktarılan notlarda firma izolasyonu `context --project` ile doğrulandı |
| State taşıma | MSIX uyarısı kalktı. Vault hook'ları ve Claude/Codex köprülerinin hepsi yeni state'i gösteriyor. İndeks bütünlüğü `ok` |
| `hb doktor` / `hb cihaz kontrol` | sorun yok |

### Bağımsız kabul incelemesi (R2)

- **Karar:** şartlı kabul. Kritik bulgu yok; 6 orta ve 10 düşük bulgu çıktı. Hepsi düzeltildi:
  - **O-1:** State taşıma ve Mac kurulumu yalnız kurulu sürümle aynı ve temiz kaynaktan (Mac'te son release etiketinden) kurar.
  - **O-2:** Yayın betiği taslağın commit'ini yerel HEAD ile karşılaştırır ve paketi yerelde yeniden derleyip içerik eşitliği arar.
  - **O-3:** Gizli anahtar klasörü ve dosyası yalnız sahibine açıktır ve bu doğrulanır.
  - **O-4:** Zamanlayıcı adları vault'a özgüdür.
  - **O-5:** State kopyası runtime kilidi altında alınır; rapor, istemcilerin yeniden başlatılmasını söyler.
  - **O-6:** Release doğrulama süresi 90/45 dakikadır.
  - **D-1..D-10:** MCP varlık sızıntısı, birleştirme işaretleri, eşitlenmemiş kaynağın firması, belge tutarsızlıkları, güçlendirilmiş CI koruma testi ve diğerleri.
- Düzeltmelerin her biri testle korunuyor. Ajanlar bunu kasıtlı bozma (mutasyon) denemeleriyle de doğruladı.

### Tam paket ve CI (son kod)

| Ortam | Sonuç |
|---|---|
| Yerel Windows, tam paket (3 izole parça, 4.626 test) | 0 başarısız. 2 hata: symlink yetkisi (`WinError 1314`), değiştirilmemiş upstream'de de aynı. 227 atlanan |
| CI `V3 offline platform contracts` (9c4a5ded): Ubuntu, macOS, Windows × Python 3.11, 3.13 | 6/6 başarılı |
| CI `Verified V3 release package` (9c4a5ded): derleme, 6 platformda tam paket, retrieval kapıları, 3.0.2, 3.1.0 ve ara sürümden yükseltme, geri alma ve kurtarma, taslak | hepsi başarılı |
| CI `HamzaBeyin fork guards`, `windows` | başarılı |

CI'ın bu turda yakaladığı iki gerçek hata:

1. Linux'ta platform yamasının yalnız çağrı sırasında geçerli olması (test hatası).
2. macOS'ta `/var` → `/private/var` sembolik bağı yüzünden state taşımanın pin karşılaştırmasının başarısız olması (kod hatası).

İkincisi Windows'ta bir junction üzerinden yerelde yeniden üretildi; ikisi de düzeltildi.

### İmzalı yayın ve gerçek güncelleme

- `v3.15.101` yayınlandı. CI taslağı, yerelde aynı commit'ten derlenen paketle **içerik olarak aynı** çıktı. Paket yerel anahtarla imzalandı (`19bbe894bdd7c33c`). Yayından sonra herkese açık API'den gerçek güncelleyici yoluyla indirildi: boyut, digest, `.sha256` ve imza doğrulandı.
- Kişisel vault `beyin.py update` ile 3.15.100'den 3.15.101'e güncellendi (`status: updated`). Sonraki denetim `noop` döndü.
  - Kurulu kodda imza kapısı ve gömülü açık anahtar var. `hb doktor` sorun bulmadı.
- MCP sunucusunun gerçek vault'ta duman testi:
  - Beş araç listelendi.
  - A firmasının kapsamında B firmasına ait kayıt yok.
  - Bu testte kullanıcının kendi (firmasız) projelerinden birinin altındaki üç notun içeriğinin A firmasına ait olduğu görüldü. Notlara `firma` işareti eklendi ve artık yalnız A firmasının kapsamında görünüyorlar (vault kararı).
- `hb gunluk` gerçek vault'ta elle çalıştırıldı: çıkış 0, bütün adımlar temiz.
  - Tek uyarı firmasız projeler (beklenen). Rapor vault dışında.
- Günlük görev kaydı ilk denemede oturumun izin sistemince engellendi. Kullanıcının açık onayından sonra `hb gunluk zamanla --uygula` ile kaydedildi:
  - Görev Zamanlayıcı'dan geri okunan komut beklenenle eşleşti (`eslesti`).
  - `gunluk-bakim` otomasyon kaydı, görev gerçekten bulunduğu için `aktif` oldu. İlk çalışma ertesi gün 09:00.
