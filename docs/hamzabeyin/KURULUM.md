# Kurulum ve günlük kullanım

Bu rehber HamzaBeyin'i bir vault'a kurmayı, ilk ayarları ve günlük kullanımı anlatır. Yer tutucular:

- `<kaynak>`: bu deponun klonu
- `<vault>`: kişisel vault klasörü (Obsidian vault'u)

Windows'ta `python` yerine `py -3` kullanılabilir. Komutlar vault içinden `python beyin.py …` olarak çalışır.

## 1. Ön koşullar

- Python 3.11 veya üstü (yalnız standart kütüphane)
- Git (senkron için)
- İsteğe bağlı olarak `gh` CLI. Senkron deposunun private olduğunu doğrulamak için kullanılır.
- Claude Code ve/veya Codex CLI

## 2. Kurulum

Kurulum kaynaktan yapılır. Fork için henüz bir release paketi yayınlanmadı (bkz. [YOL-HARITASI.md](YOL-HARITASI.md)).

```
git clone https://github.com/hamzaciftci/hamzabeyin.git <kaynak>
cd <kaynak>
python scripts/install_v3.py --vault <vault> --version 3.15.100 --plan
python scripts/install_v3.py --vault <vault> --version 3.15.100
```

- `--plan` hiçbir şey yazmaz. Yazılacak dosyaları ve varsa çakışmaları listeler. Kullanıcı notlarına dokunulmaz; yalnız çalışma zamanı dosyaları (`beyin.py`, `.claude/scripts/`, companion şablonları) yazılır.
- Var olan bir vault'a kurmadan önce yedek alın: `python beyin.py hb yedek al`. Henüz kurulu bir `beyin.py` yoksa vault klasörünü elle zipleyin.
- State (SQLite indeksi) her zaman vault dışındadır. Windows'ta `%LOCALAPPDATA%\beyin-v3\<hash>`, macOS'ta `~/Library/Application Support/beyin-v3/<hash>`. Bu klasör senkron edilmez; her cihaz kendi indeksini kurar.

## 3. İstemci köprüleri

```
python beyin.py bridge --harness claude --install
python beyin.py bridge --harness codex --install
python beyin.py bridge --harness claude --print-config
```

İlk iki komut Claude Code (`~/.claude/settings.json`) ve Codex (`~/.codex/hooks.json`) için global hook'ları kurar; önceki dosyanın yedeği alınır. Üçüncüsü kurmadan yalnız yazılacak JSON'u gösterir. Başka bir vault'a ait köprü varsa kurulum reddedilir (`--replace` ile bilerek değiştirilir). Hook'lar şunları yapar:

- oturum başında ve her istemde ilgili bağlamı enjekte eder
- çalışma klasöründen aktif projeyi ve firmayı belirler (firma izolasyonu, [MIMARI.md](MIMARI.md) §3)
- oturum sonunda receipt yazar

Köprü izin (permissions) ayarlarına dokunmaz. İzinler kullanıcının sorumluluğundadır (güvenlik HB-01).

## 4. Firma ve proje kaydı

```
python beyin.py hb firma ekle kurgu-ajans --ad "Kurgu Ajans" --tur danismanlik
python beyin.py hb proje ekle kurgu-site --ad "Kurgu Site" --firma kurgu-ajans --yol D:/kod/kurgu-site
python beyin.py hb proje ekle kisisel-arac --ad "Kişisel Araç" --yol D:/kod/kisisel-arac
python beyin.py hb doktor
```

- Danışmanlık, marka ve mağaza firmaları varsayılan olarak **katı** izolasyonludur. Bir projede çalışırken diğer katı firmaların kayıtları bağlama girmez.
- `--yol`, proje klasörünü çalışma dizini olarak tanır. Böylece o klasörde açılan Claude/Codex oturumu doğru firmayı bilir.
- Firmaya özgü kurallar ve süren işler `firmalar/<firma>/` altında tutulur (ör. `firmalar/<firma>/Threads.md`).
- Kayıt defteri `<vault>/.hamzabeyin.json` dosyasıdır. Bozulursa sistem **fail-closed** çalışır: katı firma kayıtları hiç enjekte edilmez ve `hb doktor` hatayı gösterir.

## 5. Yedek

```
python beyin.py hb yedek al --tut 14
python beyin.py hb yedek dogrula <zip>
python beyin.py hb yedek geri-yukle <zip> --hedef <bos-klasor>
```

Yedekler `%USERPROFILE%\.hamzabeyin\yedekler` altına yazılır (macOS: `~/Library/Application Support/hamzabeyin/yedekler`). OneDrive, iCloud ve benzeri senkron klasörlerine yedek yazılmaz. Geri yükleme yalnız boş bir klasöre yapılır.

## 6. Cihazlar arası senkron (private Git)

```
python beyin.py hb senkron kur --uzak https://github.com/<kullanici>/<private-vault-deposu>.git
python beyin.py hb senkron
python beyin.py hb senkron durum
```

- Uzak depo **private** olmalıdır. Public bir depo `gh` ile tespit edilirse reddedilir ve her push'tan önce yeniden kontrol edilir.
- Git dizini vault dışındadır (`%USERPROFILE%\.hamzabeyin\vault.git`). Vault'a `.git` klasörü girmez.
- Çakışmada sistem durur ve çakışan dosyaları listeler; hiçbir sürümü atmaz.
- İkinci cihaz (macOS) kurulumu tek betikle: `bash scripts/hb_mac_kurulum.sh --uzak <private-depo> --uzak-surumu-al`. Ayrıntı: [CIHAZLAR.md](CIHAZLAR.md).

Vault aynı anda hem OneDrive hem Git ile senkron edilmemelidir. Biri seçilmelidir; ayrıntı CIHAZLAR.md'de.

## 7. Günlük kullanım

| İş | Komut |
|---|---|
| Bir konu hakkında bağlam | `python beyin.py context "konu" --project <proje> --json` |
| Karar kaydı | `python beyin.py hb karar ekle --baslik … --karar … --gerekce … --proje <proje>` |
| Kararın değişmesi | `python beyin.py hb karar degistir <id> --karar …` (eski kayıt silinmez) |
| Fikir | `python beyin.py hb fikir ekle --baslik … --tur saas` |
| Araştırma ve kaynak | `python beyin.py hb arastirma ekle --baslik … --kaynak <url>` |
| Proje özeti | `python beyin.py hb proje durum <proje>` |
| Otomasyon kaydı | `python beyin.py hb otomasyon ekle …`, ardından `hb otomasyon dogrula <id> --aktif-et` |
| Kontrol merkezi | `python beyin.py web ac` (ilk sayfa *Merkez*; `--read-only` ile yazma kapalı) |
| Sağlık kontrolü | `python beyin.py doctor` ve `python beyin.py hb doktor` |
| Günlük bakım (doktor, otomasyon doğrulama, yedek, senkron durumu) | `python beyin.py hb gunluk` |
| Günlük bakımı her gün 09:00'da çalıştırmak | `python beyin.py hb gunluk zamanla --saat 09:00` (plan), ardından aynı komut `--uygula` ile |
| Hafızayı MCP istemcilerine açmak (salt okunur) | `python beyin.py mcp [--proje P]` ([uygulama/05](uygulama/05-mcp.md)) |
| Kontrol merkezinde karar, fikir ve otomasyon sonucu yazmak | `python beyin.py web ac` (yazma açık); salt okunur için `--read-only` |

Otomasyonlar `plan` durumunda başlar. Gerçek zamanlayıcıda (Görev Zamanlayıcı, launchd, cron) bulunmadıkça `aktif` olmazlar. Dış sistemlere dokunan otomasyonlar ayrıca açık yetki onayı ister (`--yetki-onayi-kim`, `--yetki-onayi-kapsam`).

## 8. Güncelleme

```
python beyin.py update
```

Güncellemeler yalnız `hamzaciftci/hamzabeyin` fork'undan alınır. Release yayınlanana kadar güncelleme şöyle yapılır: kaynak depoda `git pull`, ardından 2. adımdaki `install_v3.py` komutu. Upstream değişikliklerinin fork'a alınması: [GUNCELLEME.md](GUNCELLEME.md).

## 9. Sorun giderme

| Belirti | Neden ve çözüm |
|---|---|
| Hook bağlam enjekte etmiyor | `python beyin.py doctor`. Köprü kurulu değilse `python beyin.py bridge --harness claude --install` (Codex için `--harness codex`). |
| Bir firma projesinde kayıtlar görünmüyor | Kayıt defteri hatalı olabilir (fail-closed). `hb doktor` hatayı gösterir. Proje `hb proje ekle --yol` ile kayıtlı mı, kontrol edin. |
| Claude Desktop'tan kurulumdan sonra state yolu `Packages\…\LocalCache` altında | MSIX sanallaştırması; `hb cihaz kontrol` uyarı verir. Kaynak depoda `python scripts/hb_state_tasi.py --vault <vault> --uygula` state'i `%USERPROFILE%\.hamzabeyin\state` altına taşır ve köprüleri günceller. |
| `hb senkron` çıkış kodu 3 | Çakışma veya inceleme bekleyen dosya var. `hb senkron durum` dosyaları listeler. |
| Dosyalarda CRLF satır sonları | Kaynak depoda `.gitattributes` LF ister. Windows'ta düzenleyicinin satır sonu ayarını LF yapın. |
| Public repoya kişisel veri gitme riski | Kaynak depoda `python scripts/hb_git_hooks_kur.py`. Commit öncesi sızıntı taraması otomatik çalışır. |
