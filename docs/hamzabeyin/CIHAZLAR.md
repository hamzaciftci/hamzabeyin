# Cihazlar arası kullanım (Windows + macOS)

Bu belge HamzaBeyin'i iki bilgisayarda aynı vault ile kullanmayı anlatır. Kaynak: [MIMARI.md §6](MIMARI.md), upstream [docs/v3/MULTI-MACHINE.md](../v3/MULTI-MACHINE.md). Komut başvurusu: [uygulama/02-hb-komutlari.md](uygulama/02-hb-komutlari.md#senkron-private-git-git-dizini-vault-dışında). Örneklerdeki adlar kurgudur.

## Düzen

| Cihaz | Vault klasörü | Senkron yolu |
|---|---|---|
| Windows | OneDrive altındaki mevcut vault klasörü (ör. `…\OneDrive\<klasör>\kurgu-vault`) | **Private** git deposu. Git dizini vault dışında: `%USERPROFILE%\.hamzabeyin\vault.git` |
| macOS | Yerel bir klasör (ör. `~/Belgeler/kurgu-vault`); iCloud ve OneDrive dışında olması önerilir | Aynı private depo. Git dizini: `~/Library/Application Support/hamzabeyin/vault.git` |

- Cihazlar arasındaki tek senkron kanalı private git deposudur. Windows vault'u OneDrive'da kalsa da macOS bu vault'u OneDrive üzerinden **açmaz**; depodan alır.
- Vault içinde `.git` klasörü ya da `.gitignore` dosyası bulunmaz.
  - Git verisi her cihazda kendi yerel git dizinindedir. OneDrive git nesnelerini bozamaz, git dizini de buluta gitmez.
  - Hariç tutma kuralları git dizininin `info/exclude` dosyasındadır.
- Uzak depo **gizli** olmalıdır. `hb senkron kur` GitHub deposunun görünürlüğünü `gh` ile sorar ve `PUBLIC` bir depoyu reddeder. Görünürlük belirlenemezse açık onay ister (`--onayla-gizlilik`).
- Kişisel vault public fork'a (`hamzabeyin` kaynak deposu) asla gönderilmez.

## Kurulum

### 1. Windows (ilk cihaz, vault zaten var)

```powershell
# Uzak depo: GitHub'da PRIVATE olarak oluşturulmuş boş bir depo (ör. kurgu-kisi/kurgu-vault)
py -3 beyin.py hb senkron kur --uzak https://github.com/kurgu-kisi/kurgu-vault.git
py -3 beyin.py hb senkron durum      # neyin gideceğini gör (salt okunur)
py -3 beyin.py hb senkron            # commit + pull --rebase + push + indeks sync
```

İlk `hb senkron` öncesinde `hb senkron durum` çıktısındaki `degisen_dosyalar` listesini incele. Orada makineye özgü bir dosya görürsen önce onu dışla.

### 2. macOS (ikinci cihaz)

Kısa yol, bütün adımları yapan betik (tekrar çalıştırmak güvenlidir):

```bash
git clone https://github.com/hamzaciftci/hamzabeyin.git ~/Developer/hamzabeyin
bash ~/Developer/hamzabeyin/scripts/hb_mac_kurulum.sh   --uzak https://github.com/kurgu-kisi/kurgu-vault.git --vault ~/HamzaBeyin   --proje-koku ~/Projeler --uzak-surumu-al
```

Betik sırasıyla şunları yapar: gereksinimleri denetler, kaynağı günceller, kurar, senkronu kurup çeker (kurulum şablonları uzak sürümle değiştirilir), Claude/Codex köprülerini kurar ve `hb cihaz kontrol` çalıştırır. iCloud/OneDrive altındaki bir vault yolunu reddeder. İki cihazlı akış CI'da macOS ve Linux'ta uçtan uca test edilir (`tests/v3_hb_mac_kurulum_test.py`).

Elle kurulum:

1. Boş bir klasör aç (ör. `~/Belgeler/kurgu-vault`).
2. HamzaBeyin'i bu klasöre `install_v3.py` ile kur. Kurulum bu cihazın `beyin.py`, `.beyin-runtime.json`, hook ve state dosyalarını yazar. Bunlar senkrona girmez.
3. Senkronu kur ve çalıştır:

   ```bash
   python3 beyin.py hb senkron kur --uzak https://github.com/kurgu-kisi/kurgu-vault.git
   python3 beyin.py hb senkron
   python3 beyin.py hb cihaz kontrol
   ```

`kur` uzak dal varken şöyle çalışır: HEAD ve index uzak dala çekilir, yalnız eksik dosyalar açılır. Kurulumun yazdığı ya da önceden var olan ve uzak sürümden farklı dosyalar (ör. kurulum şablonundan gelen `CLAUDE.md` ya da companion dosyaları) **ezilmez**; sonuçta `yerel_farkli_dosyalar` olarak listelenir.

Bu liste incelenmeden `hb senkron` hiçbir şey göndermez. Çıkış kodu 3 ve `status: inceleme` döner; böylece yeni kurulumun şablonları öbür cihazdaki gerçek dosyaların üstüne yazılamaz. Her dosya için seçim yap:

- **Uzak sürüm kalsın** (genellikle doğru seçim):

  ```bash
  git --git-dir "<git_dir>" --work-tree "<vault>" checkout -- CLAUDE.md
  ```

  Ardından `hb senkron` çalıştır; liste kendiliğinden kapanır.
- **Bu cihazdaki sürüm gitsin:** `hb senkron --yerel-onayla`.

Sonrasında her iki cihazda düzenli olarak `hb senkron` çalıştır: çalışmaya başlarken ve bitirirken.

## Ne senkronize olur, ne cihaza özgüdür

| Senkronize olur (git) | Cihaza özgü (git dışı) |
|---|---|
| Notlar: `notes/`, `knowledge/` (aşağıdaki istisna hariç), `tasks/`, `kararlar/`, `fikirler/`, `arastirmalar/`, `otomasyonlar/`, `firmalar/`, insan klasörleri | `beyin.py`, `.beyin-runtime.json`, `.beyin-version`, `Beyni Guncelle.cmd` |
| `receipts/` (değişmez; `receipts/** -text` ile satır sonları korunur) | `.claude/scripts/`, `.claude/settings.local.json`, `.claude/hermes-plugin/` |
| Companion dosyaları ve `Arşiv/` | `.codex/`, `.agents/hooks.json`, `.omp/`, `.opencode/`, `.kiro/`, `.pi/` |
| `.hamzabeyin.json`, `.beyin-projects.json`, `.beyin-workspaces.json`, `.beyin-daily-layout.json` | `.obsidian/workspace*.json` (pencere düzeni) |
| `knowledge/v3/selftest.json` (insan yazımı sorular) | `.beyin-note-write/` (yerel kilit ve tam bayt yedekleri), `.presence/`, `*.lock`, `**/.ham/` |
| Diğer `.obsidian/` ayarları (eklenti listesi, görünüm) | `daily/v3/`, `knowledge/v3/*` (receipt'lerden **üretilen** görünümler) |
| | State: `memory.sqlite3`, kuyruklar, tercihler (vault dışında) |
| | Yedekler, sızıntı kelime listesi, `senkron.json` (`%USERPROFILE%\.hamzabeyin`, kelime listesi `~/.config/hamzabeyin/`) |

`daily/v3/` ve `knowledge/v3/outcomes.md`, değişmez `receipts/` kaynaklarından her cihazda `sync` ile yeniden üretilir. Git'e alınırlarsa öbür cihaz gelen dosyayı "elle düzenlenmiş görünüm" sayar ve o görünüm artık güncellenmez. Bu yüzden dışlanırlar. Kaybolan bir görünüm `beyin.py sync --recover-views` ile geri üretilir.

## Her cihazın kendi indeksi

- State ve SQLite indeksi **her cihazda yereldir**:
  - Windows: `%LOCALAPPDATA%\beyin-v3\<anahtar>`
  - macOS: `~/Library/Application Support/beyin-v3/<anahtar>`
  - Anahtar, vault'un o cihazdaki mutlak yolundan türetilir; iki cihazın anahtarı farklıdır.
- **Windows'ta MSIX tuzağı:** Claude Desktop MSIX paketli bir uygulamadır. Ondan başlatılan bir süreç `%LOCALAPPDATA%` altında yeni bir klasör açarsa, klasör sessizce `%LOCALAPPDATA%\Packages\Claude_…\LocalCache\Local\…` altına yönlendirilir.
  - Codex, git hook'ları ve Görev Zamanlayıcı bu klasörü göremez.
  - Claude sıfırlanınca klasör silinir.
  - Bu yüzden HamzaBeyin'in kendi klasörü (yedekler, `vault.git`, `senkron.json`) Windows'ta `%USERPROFILE%\.hamzabeyin` altındadır.
  - `hb cihaz kontrol` state yolu `Packages\…\LocalCache` altındaysa uyarır. Kalıcı çözüm state'i taşımaktır:

    ```powershell
    python scripts/hb_state_tasi.py --vault <vault>            # plan
    python scripts/hb_state_tasi.py --vault <vault> --uygula   # taşı
    ```

    Betik state'i `%USERPROFILE%\.hamzabeyin\state\<anahtar>` altına kopyalar (SQLite yedekleme API'siyle, bütünlük denetimiyle), kurulumu yeni yolla yeniler ve eski state'e bağlı Claude/Codex köprülerini aynı proje kökleriyle yeniden kurar. Eski klasör geri dönüş için silinmez.
- **State, SQLite ve yedek klasörü asla bir senkron klasöründe (OneDrive, iCloud, Dropbox, Google Drive) tutulmaz.** Senkron servisi açık bir SQLite dosyasını yarım kopyalayıp bozabilir. `hb cihaz kontrol` ve `hb doktor` bunu sorun olarak bildirir (çıkış kodu 1). `hb yedek al` ve `hb senkron kur` de böyle bir hedefi reddeder.
- İndeks türetilmiş veridir. `hb senkron` her çalışmada en sonda motorun `sync()` çağrısıyla yerel indeksi günceller. İndeks bozulursa ya da cihaz yenilenirse:

  ```
  beyin.py sync --full
  ```

  Bu komut her şeyi Markdown'dan yeniden kurar; receipt'ler `receipts/` dosyalarından geri gelir.
- `.beyin-runtime.json` her cihazın kendi state yolunu taşır ve senkrona girmez. `hb cihaz kontrol` bu dosyadaki state yolunun bu cihazda var olup olmadığını denetler. Yoksa o cihazda `install_v3.py` yeniden çalıştırılmalıdır.

## Çakışma yönetimi

İki cihaz aynı dosyayı farklı biçimde değiştirip senkronlarsa:

1. `hb senkron` önce `pull --rebase` dener, olmazsa `merge` dener. Merge de çatışırsa **durur**:
   - çıkış kodu 3 ve `status: cakisma`
   - `cakisan_dosyalar` listesi
2. Hiçbir sürüm atılmaz. Çakışan dosyada iki sürüm de `<<<<<<<` / `=======` / `>>>>>>>` işaretleri arasında durur. Kendi commit'in yerel geçmişte kalır.
3. Dosyayı Obsidian'da ya da bir editörde aç, iki sürümü birleştir ve işaretleri sil.
4. Tekrar `hb senkron` çalıştır.
   - İşaret kalmışsa komut yine durur ve dosyaları listeler.
   - Kalmamışsa birleştirmeyi commit eder, gönderir ve indeksi yeniler.
5. Push reddedilirse (öbür cihaz arada gönderdiyse) komut çıkış kodu 1 ile durur. Tekrar `hb senkron` çalıştır. **Force-push yapılmaz.**

İşaretli bir not çözülene kadar indekse alınmaz; sync `degraded` raporlar. Bu bilinçli bir davranıştır: yarım birleşmiş bir not bağlama girmemelidir.

Çakışmayı azaltmak için:

- Çalışmaya başlarken ve bitirirken `hb senkron` çalıştır.
- Aynı notu iki cihazda aynı anda düzenleme.
- Companion'da (`Last-Session.md`) her oturum yalnız kendi kartını yazar; upstream protokolü bunu zaten böyle ister.

## Yedek

Senkron bir yedek değildir: yanlış bir silme de öbür cihaza gider. Bunun için `hb yedek al` kullan.

- Yedek her cihazda yerel klasöre alınır (`%USERPROFILE%\.hamzabeyin\yedekler`). Arşiv vault içeriğini, SQLite'ın tutarlı bir kopyasını ve `manifest.json` (dosya başına sha256) içerir.
- `hb yedek dogrula <zip>` arşivi denetler.
- `hb yedek geri-yukle <zip> --hedef <yeni klasör>` yalnız boş bir klasöre geri yükler.
- `--tut N` ile eski yedekler sınırlanır.

## Kontrol listesi

- [ ] Uzak depo GitHub'da **Private** (ya da kendi sunucunda erişimi kısıtlı).
- [ ] Her cihazda `hb cihaz kontrol` çıkış kodu 0.
- [ ] Vault içinde `.git` yok. Git dizini senkron klasörü dışında.
- [ ] `hb senkron durum` temiz (`degisen_sayisi: 0`, `ileride: 0`, `geride: 0`).
- [ ] State yolu her cihazda yerel ve senkron klasörü dışında.
- [ ] Düzenli `hb yedek al` (isteğe bağlı olarak OS zamanlayıcısıyla; zamanlayıcı girdisini kendin oluştur, sonra `hb otomasyon dogrula` ile kaydet).
