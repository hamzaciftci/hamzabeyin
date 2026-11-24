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
