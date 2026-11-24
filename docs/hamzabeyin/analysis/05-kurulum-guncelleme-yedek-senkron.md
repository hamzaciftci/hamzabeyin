# 05 · Kurulum, güncelleme, yedek, migration ve senkronizasyon analizi

> Kapsam: HamzaBeyin fork'u (v3.15.0, `upstream` = avenoxai/avenoxbeyin, `origin` = hamzaciftci/hamzabeyin).
> Yöntem: Yalnız statik kod/doküman okuması. Hiçbir installer, updater ya da test çalıştırılmadı, ağ çağrısı yapılmadı.
> Satır numaraları bu çalışma kopyasındaki dosyalara göredir (2026-11-24).

---

## 1. Amaç

Bu rapor, fork'un gelecekteki üç zorunlu gereksinimi açısından kurulum/güncelleme zincirini anlatır:

1. Fork'un kendi özelleştirmeleri upstream güncellemelerinden sonra da yaşamalı.
2. Kendi kendini güncelleyen mekanizma upstream'i sessizce fork'un üzerine çekmemeli.
3. Canlı veritabanı (SQLite indeks + state) senkronize edilen bir klasörde (OneDrive) durmamalı.

Ek olarak sahibin Windows ile macOS arasında gidip geldiği ve vault'un OneDrive üzerinde durduğu düşünülerek çoklu cihaz davranışı ayrıca değerlendirildi.

**Kısa sonuç:** Güncelleme motoru mühendislik olarak olgun: transaction journal, çakışma algılama, recover ve rollback var, üç işletim sisteminde CI ile doğrulanıyor. Ancak:

- Güncelleme kaynağı kodda **avenoxai/avenoxbeyin** olarak sabit.
- Fork kodu vault'a kurulduktan sonra çalıştırılan sıradan bir `beyin.py update`, upstream paketini **çakışma vermeden** fork kodunun üzerine yazar.
- Aynı vault'u iki bilgisayarda (Win + Mac) OneDrive üzerinden çalıştırmak upstream'de de **desteklenmeyen** bir düzen.

---

## 2. Kurulum akışı

### 2.1 Giriş noktaları

| Dosya | Rol | Durum |
|---|---|---|
| `beyin.md` | Ajan için "tek komut" kurulum tarifi. Ajan GitHub'dan ZIP indirir, SHA-256 doğrular, `install_v3.py` çalıştırır. | V3, kanonik |
| `SETUP-V3.md` | Açılmış paket ya da repo checkout'u içinden kısa kurulum. | V3 |
| `scripts/install_v3.py` | Asıl V3 installer (1264 satır). | V3 |
| `scripts/install.ps1`, `scripts/settings.windows.json`, `scripts/skill.beyin-doktor.windows.md` | Eski V2 Windows kurucusu (`template/` ağacını kopyalar, `.claude\settings.json` yazar). | **Legacy V2**, V3 akışında kullanılmaz |
| `scripts/upgrade.sh` | V1/V2 → V2.3 yükseltici, yedekleri `~/.avenoxbeyin-yedek` altına alır (`upgrade.sh:30`). | **Legacy V2** |
| `SETUP.md`, `SETUP-WINDOWS.md`, `SETUP-ANTIGRAVITY.md` | V2 dönemi kurulum belgeleri (Homebrew, Obsidian kurulumu vb.). | Legacy |

### 2.2 `beyin.md` ajanı nereye yönlendiriyor?

- Kural 4 (`beyin.md:19`): "Yalnız `avenoxai/avenoxbeyin` deposunun en son kararlı GitHub release paketini kullan."
- 1. yol GitHub API: `https://api.github.com/repos/avenoxai/avenoxbeyin/releases/latest` (`beyin.md:47`). `draft`/`prerelease` false olmalı.
- 2. yol (403/429 durumunda): `https://github.com/avenoxai/avenoxbeyin/releases/latest` yönlendirmesinden etiket okunur (`beyin.md:53-55`).
- Varlıklar: `.../releases/download/vX.Y.Z/beyin-v3-X.Y.Z.zip` ve `.zip.sha256` (`beyin.md:68-69`).
- Ajan SHA-256 değerini kendi karşılaştırır, ZIP'i geçici klasöre açarken path traversal ve symlink reddeder (`beyin.md:71-78`).
- Elle kaçış yolu: `https://avenox.lol/ikincibeyin` (`beyin.md:235`) ve upstream releases sayfası (`beyin.md:239`).
- `.beyin-version` yoksa ya da V1/V2 kuruluysa `install_v3.py` kullanılır (3a). `3.` ile başlıyorsa kurulu `beyin.py update --package <zip>` kullanılır (3b).

### 2.3 `install_v3.py` ne yapar? (kod: `scripts/install_v3.py`)

1. **`main()` (1207-1260):** `--vault` zorunlu. `--state` verilmezse `default_state(vault)` kullanılır. `os.umask(0o077)` ayarlanır.
2. **`install()` (1150-1190):**
   - Paket kökünde `manifest.json` varsa `package_defaults()` (1120-1147) çalışır: açılmış updater'ın hash'ini manifest ile karşılaştırır, dosyaları bellekte yeniden zip'leyip `validate_package` ile denetler, listede olmayan `beyin_v3*.py` modülü varsa reddeder.
   - State'te `update-journal.json` varsa taze kurulum yapmaz, `recover` çağırır (`install_resumed: true`).
   - Diğer durumda `beyin_v3_migrate.migration_guard` altında `_install` çalışır.
3. **`_install()` (661-1118):**
   - Vault ve state `resolve()` edilir. **State vault'un içinde olamaz** (663-675).
   - State klasörü `0700` ile oluşturulur.
   - `v3-install.json` manifesti okunur, gerekirse `--rebind-state` kontrolü yapılır.
   - `.beyin-exclusions.json` uygulanır.
   - Vault'a yazılacak dosyalar planlanır (aşağıdaki tablo).
   - Her yönetilen dosyada çakışma kontrolü yapılır (995-1013).
   - Journal yazılıp updater'ın `_apply`'ı ile uygulanır (1088-1093).
   - Son adımda `beyin_v3_companion.initialize` başlangıç notlarını **bir kez** oluşturur (işaret: `state/companion-bootstrap.json`).

**Vault'a yazılan yönetilen dosyalar** (`_install` içindeki `add()` çağrıları):

| Yol | İçerik |
|---|---|
| `.claude/scripts/beyin_v3*.py` | Tüm runtime modülleri (`template/.claude/scripts/beyin_v3*.py`). |
| `.claude/scripts/beyin_v3_cli.py` | `scripts/beyin_v3.py` dosyasının kopyası. |
| `beyin.py` | `scripts/beyin_entry.py`, vault içi giriş noktası. |
| `.beyin-runtime.json` | `{"state": "<mutlak state yolu>", "schema": 1}`, **makineye özel**. |
| `.beyin-version` | Sürüm damgası. En son yazılır. |
| `.agents/`, `.claude/`, `.kiro/` → `skills/{beyin,beyin-doktor,beyin-guncelle,beyin-kontrol}/SKILL.md` | Başlangıç skill'leri, üç köke aynalanır. `beyin-kontrol` metni installer'a gömülüdür. |
| `📋 Templates/Kisi.md` | Yalnız yoksa bir kez oluşturulur. Sonra kullanıcıya aittir. |
| `Beyni Guncelle.cmd` (Win), `Beyni Güncelle.command` (mac), `Beyni Güncelle.sh` + `.desktop` (Linux) | Kurulu `beyin.py update` komutunu çağıran başlatıcı. İçinde `sys.executable` ve vault yolu vardır (`beyin_v3_launchers.py:19-45`). |
| `.claude/settings.local.json`, `.codex/hooks.json` | 6 olay için hook kaydı: SessionStart, UserPromptSubmit, Stop, PostToolUse, PreCompact, SessionEnd. Komut `<sys.executable> <vault>/.claude/scripts/beyin_v3_hook.py --vault … --state … --harness …` biçimindedir; Windows'ta PowerShell `-EncodedCommand` olarak yazılır. Timeout Windows'ta 20 s, POSIX'te 5 s, SessionEnd için 3 s (857-883). |
| `.kiro/hooks/beyin-v3.json` | Kiro adaptörü (884-894). |
| `.agents/hooks.json` | `beyin-v3` anahtarı altında Antigravity PreInvocation/Stop kaydı (903-916). |
| `.codex/config.toml` | `[features] hooks = true` (917-928). |
| `.claude/settings.json` | Yalnız tanınan legacy handler'lar temizlenir (896-902). |
| `AGENTS.md`, `CLAUDE.md` | `<!-- beyin-v3:start/end -->` arasında yönetilen blok. Makine yolu taşımaz (931-994). |
| `.claude/hermes-plugin/`, `.opencode/plugins/beyin-v3.js`, `.omp/hooks/pre/beyin-v3.ts`, `.pi/extensions/beyin-v3.ts` | Adaptör eklentileri (823-851). |
| `.claude/hooks/*.sh/.ps1`, `.claude/scripts/{flush,compile}.py` | V2 runner'ları "retired stub" ile etkisizleştirilir. |

### 2.4 Vault dışında nereye yazılır?

| Hedef | Kurulum/güncelleme yazıyor mu? | Kaynak |
|---|---|---|
| **State klasörü** | **Evet.** Windows: `%LOCALAPPDATA%\beyin-v3\<sha256(vault yolu)[:16]>`. macOS: `~/Library/Application Support/beyin-v3/<key>`. Linux: `$XDG_STATE_HOME` ya da `~/.local/state/beyin-v3/<key>`. | `scripts/beyin_v3.py:18-27` |
| `~/.claude`, `~/.codex`, `~/.gemini`, `~/.config/opencode` | **Hayır.** Kurulum ve güncelleme global ayara dokunmaz. Yalnız isteğe bağlı `beyin.py bridge --harness …` komutu `~/.claude/settings.json` (`$CLAUDE_CONFIG_DIR`), `~/.codex/hooks.json` (`$CODEX_HOME`), `~/.gemini/config/hooks.json` + `GEMINI.md` ve `~/.config/opencode/plugins/beyin-v3-bridge.js` dosyalarına yazar; önce `.bak` yedeği alır. | `beyin_v3_bridge.py:278-318`, `346-360` |
| `~/.claude/projects` | Yalnız okunur, chat backfill için. | `beyin_v3_chat_backfill.py:100` |
| PATH | **Değiştirilmez.** Yalnız CI'daki poppler betiği `GITHUB_PATH` dosyasına yazar. | `setup_v3_poppler.ps1:35` |
| Zamanlanmış görev / servis | **Kurulmaz.** `scheduled-check` komutu, kullanıcının kendi kuracağı bir OS zamanlayıcısı içindir. SessionStart, günde en fazla bir kez kısa ömürlü ayrık bir worker süreci başlatır (en çok 10 s watchdog). | `beyin_v3_scheduled.py:1-5`, `beyin_v3_releases.py:348-370` |
| Başlangıç ve kısayol entegrasyonu | Yalnız isteğe bağlı **Yakala** (`beyin.py yakala kur`): macOS'ta `~/Library/LaunchAgents/*.plist`, Windows'ta `%APPDATA%\Microsoft\Windows\{Start Menu\Programs, SendTo, Startup}`, Linux'ta `~/.local/share/applications`. | `beyin_v3_yakala.py:7852`, `7878-7880`, `8023` |
| `~/.hermes/plugins` | Bağlantıyı kullanıcı kendisi kurar. | `install_v3.py:823-830` |

**State klasörünün içeriği:** `memory.sqlite3` (indeks), `v3-install.json`, `update-journal.json` / `last-update.json`, `update-lock.sqlite3`, `release-cache.json`, `release-preferences.json`, `release-notices.sqlite3`, `hook-queue/`, `hook-done/`, `markdown-journal/`, `devices.json`, `scheduled-check*.json`, `v2-migration.json`, `v2-preserved-state/`, `companion-bootstrap.json`, `memory-before-rebind*.sqlite3`.

> Not: Hook komutları Python yorumlayıcısının, vault'un ve state'in **mutlak yollarını** gömer. Python taşınır ya da güncellenirse, ya da vault yolu değişirse (ör. OneDrive klasörünün adı değişirse) yeniden kurulum gerekir.

---

## 3. Dış bağlantı envanteri

### 3.1 Kurulum ve güncelleme (çalışma zamanı)

| file:line | URL / host | Amaç | Doğrulama |
|---|---|---|---|
| `template/.claude/scripts/beyin_v3_releases.py:21` (`OFFICIAL`), çağrı `:129` | `https://api.github.com/repos/avenoxai/avenoxbeyin/releases/latest` | Son stable sürüm metadata'sı. Hem `update` hem günlük bildirim worker'ı kullanır. | HTTPS. `safe_url` (`:44-49`) yalnız `api.github.com`, `github.com`, `release-assets.githubusercontent.com` ve `objects.githubusercontent.com` hostlarına, 443 portuna ve kimlik bilgisi içermeyen URL'lere izin verir. Redirect başına aynı denetim yapılır, en çok 3 redirect (`:52-57`). Timeout 5 s, yanıt sınırı 1 MiB. `draft`/`prerelease` false olmalı, tag `vX.Y.Z` olmalı (`:88-123`). ETag/304 desteklenir. |
| `beyin_v3_releases.py:26` (`OFFICIAL_WEBS`), kullanım `:100`, `:224` | `https://github.com/avenoxai/avenoxbeyin/releases/` ve `https://github.com/avenoxai/beyin/releases/` | Asset `browser_download_url` alanının tam eşleşme denetimi. Cache'teki `release_url` de yalnız bu öneklerle kabul edilir. | Slug sabit; başka repo reddedilir (`tests/v3_releases_test.py:116`). |
| `beyin_v3_update.py:270` (`_download`) | `…/releases/download/vX.Y.Z/beyin-v3-X.Y.Z.zip` (github.com → release-assets redirect) | Paket indirme, en çok 32 MiB. | Boyut, API'deki `size` ile eşleşmeli. GitHub API'nin `digest` alanı (`sha256:…`) varsa SHA-256 eşleşmeli (`:271-276`). |
| `beyin_v3_update.py:278` | `…/beyin-v3-X.Y.Z.zip.sha256` | Ayrı checksum dosyası, en çok 1 KiB. | `"<64hex>  <asset adı>"` biçimi ve indirilen ZIP'in SHA-256 değeriyle eşleşme (`:277-287`). Digest ve checksum dosyası ikisi birden yoksa reddedilir (`releases.py:116`, `update.py:286`). |
| `beyin_v3_update.py:195-263` (`validate_package`) | (yerel ZIP) | Paket içi doğrulama. | Allowlist (`:42-43`), mutlak yol/`..`/symlink reddi, `manifest.json` içindeki her dosyanın SHA-256 değeri, schema=1, `min_python`, migration listesi, zorunlu dosyalar. **İmza yok.** |
| `beyin_v3_update.py:543-567` (`_preflight`) | (yerel) | İndirilen paket kodu sentetik vault'ta `init/sync/context/receipt` olarak **çalıştırılır**. Ardından paketin `install_v3.py` dosyası süreç içinde exec edilir (`:595-600`). | Checksum doğrulamasından sonra. Kaynak güveni tamamen GitHub hesabına dayanır. |
| `beyin_v3_releases.py:348-357` (`session_start`) | (worker → `OFFICIAL`) | Her SessionStart hook'unda, günde en fazla bir kez (`next_check_at`, 60 s claim kilidi) ayrık worker başlatılır. Worker yalnız metadata okur, **otomatik kurulum yapmaz**. | `BEYIN_UPDATES_OFF=1` ya da `preferences --update-notifications off` ile kapanır (`:205`). `BEYIN_V3_NO_SPAWN=1` worker başlatmayı durdurur. |
| `beyin_v3_releases.py:62` | — | `User-Agent: avenoxbeyin-updater` | — |
| `beyin_v3_update.py:18` | `https://api.github.com/repos/avenoxai/avenoxbeyin/releases/latest` | **Ölü sabit.** Hiçbir yerde kullanılmıyor; indirme `releases.fetch_metadata` üzerinden yapılır. | — |

### 3.2 Ajan ve doküman tarifleri

| file:line | URL | Amaç | Doğrulama |
|---|---|---|---|
| `beyin.md:19, 47, 53, 55, 68, 69, 239` | `api.github.com/repos/avenoxai/avenoxbeyin/releases/latest`, `github.com/avenoxai/avenoxbeyin/releases/...` | Ajanın ilk kurulumda indirdiği kaynak. | Ajan SHA-256 dosyasıyla karşılaştırır (aynı kaynaktan). |
| `beyin.md:235` | `https://avenox.lol/ikincibeyin` | Elle kurulum sayfası. | Yok (insan). |
| `README.md:9, 64`, `docs/v3/UPDATE.md:7, 39, 249` | upstream releases | İnsan için indirme bağlantıları. | — |

### 3.3 Runtime mesajlarındaki belge bağlantıları (ağa çıkmaz, yalnız metin)

`scripts/beyin_entry.py:104, 107, 115, 129`, `scripts/beyin_v3.py:256, 271, 292, 299, 356, 412, 622` ve `scripts/install_v3.py:591, 602` satırları `https://github.com/avenoxai/avenoxbeyin/blob/main/docs/v3/{UPDATE,MULTI-MACHINE,BACKUP}.md` adreslerini gösterir. Bu metinler `tests/v3_state_location_test.py:86, 326-329` ve `tests/v3_receipt_line_endings_test.py:68, 163` içinde sabitlenmiştir.

### 3.4 CI ve release

| file:line | URL | Amaç | Doğrulama |
|---|---|---|---|
| `scripts/download_v3_release_baselines.sh:4, 11` | `https://github.com/avenoxai/avenoxbeyin/releases/download/v{3.0.2,3.1.0}/…` | Geçiş testleri için gerçek eski paketler. | `sha256sum --check`, aynı kaynaktan (`:15`). |
| `.github/workflows/jev-quality.yml:84` | `gh release download v3.1.0 --repo avenoxai/avenoxbeyin` | Jev paket kanıtı için baseline. | `verify_v3_jev_package.py` içinde dış checksum. |
| `.github/workflows/release.yml:148-149, 153` | `gh release create/edit/download` (repo belirtilmediği için **workflow'un çalıştığı repo**) | Yayın. | Önce draft, sonra latest. Var olan release'in üzerine yazmaz (`:144-147`). Yayından sonra yeniden indirip byte karşılaştırır. |
| `.github/workflows/release.yml:158-170` | `r.fetch_metadata()` → **OFFICIAL (avenoxai)** | Yayınlanan latest'in updater'dan görünüp görünmediğinin son kontrolü. | Fork'ta, OFFICIAL değişmezse **başarısız olur** (upstream sürümünü görür). |
| `.github/workflows/release.yml:65`, `jev-quality.yml:42` | `actions/checkout` + sabit SHA (`cad7953…`, `e112d8a…`) | Ara baseline/karşılaştırma kaynağı. Fork bu commit'leri içerdiği için çalışır. | Commit SHA ile sabitlenmiş. |
| `scripts/setup_v3_poppler.ps1:8, 13` | `github.com/oschwartz10612/poppler-windows/releases/download/v26.09.0-0/…zip` | Yalnız Windows CI'da PDF test aracı. | Sabit SHA-256 (`:9, :15`) ve sürüm denetimi. |
| Tüm workflow'lar | `actions/*@<SHA>` | Actions sabit commit SHA ile sabitlenmiş. | `windows.yml` farklı SHA'lar kullanıyor ("v7" etiketli). |

### 3.5 Kapsam dışı ama dışarı çıkan isteğe bağlı modüller (bilgi için)

- `beyin_v3_jev_client.py:42` → `https://api.typesafe.ai` (Jev, varsayılan kapalı, anahtar gerekir).
- `beyin_v3_yakala.py:11643` → `https://api.audd.io/` (müzik tanıma, opt-in).
- `beyin_v3_laya.py` → yalnız yerel `laya-serve`.

### 3.6 Doğrulama özeti

- **TLS + host allowlist + slug sabitlemesi + boyut + SHA-256** (GitHub API'nin `digest` alanı ve/veya aynı release'teki `.sha256`) + **manifest içi dosya hash'leri**.
- **Kriptografik imza yok** (minisign, sigstore, GPG yok). Checksum aynı yayıncıdan gelir; `docs/v3/UPDATE.md:51` ve `:323` bunu açıkça söyler.
- **Tag sabitlenmiyor.** Her zaman `releases/latest` okunur. Sabit bir sürüm yalnız `--package` ile kurulabilir.
- **GitHub API kimliksiz** çağrılır. Private repoda çalışmaz; IP başına saatte 60 istek sınırı vardır.

---

## 4. Güncelleme mekanizması ve fork'a yönlendirme için gereken değişiklikler

### 4.1 Akış (`beyin_v3_update.update`, `:570-668`)

1. **Giriş:** `beyin.py update [--check] [--package ZIP] [--metadata-only] [--dismiss X.Y.Z]` (`scripts/beyin_entry.py:971-1003`). Kurulu vault'taki `beyin_v3_update.py` ve `beyin_v3_releases.py` kullanılır, yani **indirmeyi kurulu updater yapar**.
2. **Kaynak:** `--package` yoksa `_download()` çalışır: metadata alınır, ZIP ve checksum indirilir, doğrulanır.
3. **Paket doğrulama:** `validate_package()` çalışır. Paketteki sürüm etiketle eşleşmeli.
4. **Ön deneme:** `_preflight()` paket kodunu sentetik vault'ta çalıştırır.
5. **Downgrade reddi:** Daha eski sürüm reddedilir, eşit sürüm `noop` döner.
6. **Kilit:** `update-lock.sqlite3` ve `memory.sqlite3` üzerinde `BEGIN IMMEDIATE` alınır. Çalışan runtime yazarları varsa işlem "busy" ile durur.
7. **Bekleyen journal:** `_recover_locked` ile önce önceki yarım işlem tamamlanır.
8. **Plan:** Yeni paketin `install_v3.install(..., plan_only=True)` çağrısı bütün çakışma kontrollerini yapar. Hook dosyalarındaki değişiklik `trust_review` olarak işaretlenir.
9. **Journal:** Her dosyanın eski ve yeni içeriği base64 olarak `state/update-journal.json` dosyasına yazılır, sonra `_apply` uygulanır. `.beyin-version` yazılmadan önce `_runtime_health` (`PRAGMA quick_check` + şema denetimi) çalışır ve önceki her dosya yeniden doğrulanır. Damga en son yazılır.
10. **Kapanış:** Başarıda journal `last-update.json` olarak saklanır (tek seviyeli rollback yedeği). `after_update_steps` (`after-update.json`) koşula göre süzülüp ajana döndürülür.

### 4.2 Upstream'in kodda sabitlendiği yerler

| # | Dosya:satır | Ne | Fork için zorunlu mu? |
|---|---|---|---|
| 1 | `template/.claude/scripts/beyin_v3_releases.py:21` | `OFFICIAL` API URL | **Evet**, asıl yönlendirme. |
| 2 | `template/.claude/scripts/beyin_v3_releases.py:22` | `WEB` (yalnız testler kullanıyor) | Evet, tutarlılık ve testler için. |
| 3 | `template/.claude/scripts/beyin_v3_releases.py:26` | `OFFICIAL_WEBS` slug listesi (`avenoxai/avenoxbeyin`, `avenoxai/beyin`) | **Evet.** Değişmezse fork asset URL'leri `invalid_asset` ile reddedilir. Upstream slug'ları **çıkarılmalı**. |
| 4 | `template/.claude/scripts/beyin_v3_releases.py:62` | User-Agent `avenoxbeyin-updater` | Hayır, kozmetik. |
| 5 | `template/.claude/scripts/beyin_v3_update.py:18` | Ölü `OFFICIAL` | Hayır. Karışıklığı önlemek için silinmeli ya da eşitlenmeli. |
| 6 | `beyin.md:19, 47, 53, 55, 68, 69, 239` (+ `:235` avenox.lol) | Ajan kurulum tarifi | **Evet.** Kural 4 fork paketini açıkça yasaklıyor. |
| 7 | `.github/workflows/release.yml:148` | Release başlığı "AvenoxBeyin" | Hayır. Repo otomatik olarak workflow'un reposudur. |
| 8 | `.github/workflows/release.yml:158-170` | Yayın sonrası `fetch_metadata` doğrulaması | 1-3 değişmeden fork'ta kırılır. |
| 9 | `scripts/download_v3_release_baselines.sh:4`, `.github/workflows/jev-quality.yml:84` | Eski baseline paketleri upstream'den | Hayır. Upstream'in tarihsel paketleri meşru baseline'dır, ama upstream'e CI bağımlılığı oluşturur. İstenirse fork release'lerine aynalanabilir. |
| 10 | `tests/v3_releases_test.py:97-126`, `tests/v3_update_test.py:548-593` | Slug ve URL beklentileri | 1-3 ile birlikte güncellenmeli. |
| 11 | `README.md:9, 64, 230`, `docs/v3/UPDATE.md:7, 39, 249`, `docs/v3/*.md` ve `docs/v3/releases/*.md` | İnsan bağlantıları | İsteğe bağlı (docs/v3 içinde yaklaşık 30 dosyada geçiyor). |
| 12 | `scripts/beyin_entry.py:104, 107, 115, 129`, `scripts/beyin_v3.py:256, 271, 292, 299, 356, 412, 622`, `scripts/install_v3.py:591, 602` | Uyarı metinlerindeki belge linkleri | İsteğe bağlı. Değişirse `tests/v3_state_location_test.py` ve `tests/v3_receipt_line_endings_test.py` güncellenmeli. |

### 4.3 Yönlendirmeyi engelleyen ya da zorlaştıran yapısal noktalar

1. **Bootstrap sorunu.** Repo değiştiğinde kurulu vault'lar hâlâ eski `beyin_v3_releases.py` dosyasını taşır ve upstream'i okur. İlk geçiş, fork'tan üretilmiş bir paketle **yerel** yapılmalıdır:
   - `beyin.py update --package <fork-zip>` ya da
   - fork paketindeki `install_v3.py`.

   Bu adımdan sonra vault'un updater'ı fork'u okur.
2. **Sürüm şeması katı.** Sürüm yalnız `X.Y.Z` olabilir (`releases.py:38-41`, `update.py:36-39`, `build_v3_release.py:21`, `release.yml:51`). `-hamza.1` gibi bir son ek kabul edilmez. Eşit sürüm `noop`, düşük sürüm "downgrade requires rollback" verir.
3. **Paket allowlist'i** (`update.py:42-43`, `build_v3_release.py:22-25`). Pakete yalnız şunlar girebilir:
   - `scripts/{install_v3,beyin_v3,beyin_entry}.py`
   - `after-update.json`
   - `template/.claude/scripts/beyin_v3(_[a-z]+)*.py` (rakam ya da büyük harf içeremez)
   - `template/.agents/skills/{beyin,beyin-doktor,beyin-guncelle}/SKILL.md`

   Fork'a özel yeni skill'ler, şablon notlar ya da başka dosyalar updater ile **dağıtılamaz**. Bu `allowed()`, `MANAGED_SKILL_PATHS` (`update.py:24-25`, `install_v3.py:34`) ve installer planında birlikte değişiklik ister. Eski updater'lar yeni yolları reddeder; bu yüzden geçişin bir kez `--package` ya da `install_v3.py` ile yapılması gerekir.
4. **Release asset adı sabit:** `beyin-v3-X.Y.Z.zip` (`releases.py:94`).
5. **Repo public olmalı.** API kimliksiz çağrılır; `origin` şu an public.
6. **Fork'ta en az bir stable release yoksa** API 404 döner, durum "unavailable" olur. Kurulum güncel olduğunu söylemez, ama güncelleme de yapılamaz.

### 4.4 "Sessizce upstream çekme" riski bugün nasıl?

- Arka plan worker'ı **yalnız metadata okur ve bildirim üretir**, kurulum yapmaz (`releases.py:303-322`, `:348-360`). Bu iyi bir durum.
- Ancak:
  - Kullanıcı "beynimi güncelle" dediğinde `beyin-guncelle` skill'i (`template/.agents/skills/beyin-guncelle/SKILL.md`) ikinci izin istemeden `beyin.py update` çalıştırır.
  - `Beyni Guncelle.cmd/.command` başlatıcıları da aynı komutu çalıştırır.
  - Bugünkü kodla bu komut **upstream** paketini indirir.
- Fork kodu daha önce fork paketiyle kurulduysa vault'taki yönetilen dosyaların hash'i manifestle eşleşir. Bu durumda upstream paketi **çakışma vermeden** fork değişikliklerinin üzerine yazar. Kayıp yalnız `rollback` ile ve tek seviye geri alınabilir.
- Upstream sürüm numarası fork'unkinden büyük olduğu sürece (örneğin upstream 3.16.0, fork 3.15.x) bu kayıp tetiklenir.

### 4.5 Kullanıcı özelleştirmeleri güncellemede nasıl korunur?

- **Yalnız planlanan yönetilen dosyalar** değişir. Notlar, receipt'ler, companion dosyaları, `.obsidian/`, kullanıcı skill'leri ve diğer her şey pakete dahil değildir (`docs/v3/UPDATE.md:285`).
- **Değiştirilmiş yönetilen dosyada işlem durur.** Mevcut içerik manifestteki `installed_hash` ile eşleşmezse ve semantik olarak eşdeğer değilse `Reinstall conflict: managed file changed <yol> (content differs|deleted)` hatası verilir (`install_v3.py:1003-1007`). Manifestte olmayan bir dosya planlanan içerikten farklıysa `Unmanaged file conflict` verilir.
- **Semantik eşdeğerlik** (`semantic_unchanged`, `:346-408`):
  - Yalnız satır sonu farkı değişiklik sayılmaz.
  - `AGENTS.md`/`CLAUDE.md` için yalnız işaretli blok karşılaştırılır.
  - Hook JSON dosyalarında yalnız Beyin handler'ları karşılaştırılır.
  - `.codex/config.toml` için yalnız `hooks = true` bakılır.
  - `.beyin-runtime.json` için yabancı OS ya da varsayılan düzen pinine tolerans vardır.
- **Kullanıcının kendi skill'i** shipped adla aynıysa korunur (`foreign_skill`). `Kisi.md` ve companion başlangıç notları yalnız bir kez oluşturulur.
- **Rollback'te JSON ayar dosyaları** 3-yollu birleştirilir (`update.py:671-684`, `:710-711`). Diğer değişmiş dosyalarda rollback durur.
- **Bileşen hariç tutma** `.beyin-exclusions.json` dosyasındadır. Değiştirilmiş dosyalar silinmez, `preserved_excluded` olarak bildirilir.
- **Fork açısından sonuç:** Vault'taki bir runtime dosyası elle değiştirilirse güncellemeler **durur**, yani güvenli tarafta kalır ama bakımı zordur. Fork kodu paketle dağıtılırsa korunmaz; resmi kaynak hangisiyse onun kodu kurulur.

---

## 5. Yedekleme ve geri yükleme

| Mekanizma | Ne yedekler | Nerede | Geri yükleme | Test |
|---|---|---|---|---|
| Not kasası yedeği | — (komut **yok**) | — | Elle: tarihli kopya ya da ZIP, veya private Git (`docs/v3/BACKUP.md`). | Yok. BACKUP.md'nin son satırı "otomatik yedekleme veya `backup` komutu yoktur" der; kodla tutarlı. |
| `doctor` → `backup` | Yalnız tavsiye. Yerel git config'te `remote.*.url` var mı diye bakar, `backup_verified` her zaman `false` döner. | — | — | `tests/v3_backup_advisory_test.py` (6 test). Kod: `scripts/beyin_v3.py:296-330`, BACKUP.md ile tutarlı. |
| Güncelleme journal'ı | Her yönetilen dosyanın tam eski ve yeni içeriği (base64) ve modları. | `state/update-journal.json` (işlem sürerken), `state/last-update.json` (son başarılı işlem) | `beyin.py recover` (ileri tamamlar), `beyin.py rollback` (**tek seviye**: rollback `last-update.json` dosyasını siler, `update.py:496-499`). | `tests/v3_update_test.py` (34 test), `v3_update_redirect_test`, `v3_update_after_steps_test`. `scripts/verify_v3_release.py` gerçek paketle temiz kurulum, update, noop, rollback ve kesinti+recover akışını 3 OS × 2 Python üzerinde çalıştırır. |
| Kurulum manifesti | Her yönetilen dosyanın orijinal içeriği ve kurulu içeriği. | `state/v3-install.json` | `install_v3.py --uninstall` | `v3_install_legacy_test`, `v3_uninstall_user_text_test`. |
| V2 geçişi | V2 state dosyalarının kopyası ve hash envanteri. | `state/v2-preserved-state/`, `state/v2-migration.json` | İlk V2 geçişinin rollback'i. | `tests/v3_migration_test.py` (43 test). |
| Vault taşıma (`--rebind-state`) | İndeksin tam kopyası. | `state/memory-before-rebind[.N].sqlite3` | Elle. | `tests/v3_vault_rebind_test.py` (9 test). |
| Not yazımı | Yazma isteği, kilit ve tam bayt yedekleri. | **Vault içinde** `.beyin-note-write/` (OneDrive ile senkronize olur) | Journal yeniden oynatma (`sync`). | `v3_note_edit_test` vb. |
| `companion-compact` | Threads.md ve Last-Session.md taşma metni; aylık arşivde tam ve delta kayıtlar, SHA-256 ile. | `<companion>/Arşiv/<ad>-YYYY-MM.md` | `scripts/restore_v3_compact_backup.py --vault … --name Threads.md [--sha256 H --output <vault dışı>]`. Yalnız okur, kilit almaz. | `tests/v3_compact_retention_test.py`. **Not:** restore betiği release paketinde **yok** (allowlist dışı); çalıştırmak için repo checkout'u gerekir. |
| Global bridge | `~/.claude/settings.json` vb. dosyaların önceki hali. | Aynı klasörde `.bak`, `.bak.N` | Elle. | `v3_global_bridge_diagnostics_test`, `v3_bridge_test`. |
| State retention | — (yedek değil). Olay geçmişi 30 gün ve kayıt başına sınırlı tutulur. | `memory.sqlite3` | — | `v3_state_retention_test`. |
| V2 `upgrade.sh` | V2 dosyaları. | `~/.avenoxbeyin-yedek` | Legacy. | `tests/upgrade_transaction_test.sh`. |

**Tam felaket kurtarma:**

1. Vault'u yedekten geri koy.
2. Yeni ya da aynı makinede `install_v3.py` çalıştır.
3. `beyin.py sync --full` ile indeksi Markdown'dan yeniden kur.

State'teki yerel kuyruk ve tercihler bu yolla geri gelmez (BACKUP.md madde 4). Bu uçtan uca akış için **otomatik test yok**.

---

## 6. Migration ve rollback

- **V1/V2 → V3** (`beyin_v3_migrate.py`, `docs/v3/MIGRATION.md`):
  - `migration_guard` V2 `.claude/scripts/.state/*.lock` kilitlerini nonblocking alır. `inflight`, `running` ve `pending` sentinel'lerini reddeder. Bir saatten eski ve kilidi boşta olan flush sentinel'ini "ölü" sayar.
  - Kaynak Markdown dosyalarının ve V2 state'in hash envanterini çıkarır.
  - `finalize_migration` kaynakların değişmediğini doğrular, V2 state'i `state/v2-preserved-state/` altına kopyalar ve `v2-migration.json` başarı makbuzunu yazar. Bu adım `.beyin-version` yazılmadan **önce** çalışır (`update.py:464-468`).
  - Stok V2 runner'ları hash ile tanınıp stub'lanır.
  - Özelleştirilmiş runner için `--accept-customized-legacy` ya da `--keep-customized-legacy` gerekir, tek tek ve toplu geçiş yoktur.
  - Manifest `migrations` alanı yalnız `[]` ya da `['v2-cutover']` olabilir (`update.py:211`).
- **Sürümler arası:** V3 runtime'ında ayrı şema migration motoru yok. `runtime_schema` alanı 1'de sabit; updater `records`, `receipts` ve `events` tablolarının sütunlarını kontrol eder (`update.py:391-411`). Retention, eski sürümün okuyabilmesi için şemaya kolon eklemez (`beyin_v3_retention.py:17-19`).
- **Rollback** (`update.py:687-733`):
  - `last-update.json` ya da bekleyen journal ters çevrilir.
  - Yalnız satır sonu farkı tolere edilir. Ayar JSON'ları birleştirilir. Başka değişiklik varsa rollback durur.
  - Bağlı homepage işaretleri varsa ve hedef okuyucu bunları korumuyorsa rollback reddedilir (`_homepage_rollback_guard`, `:414-449`).
  - Temiz kuruluma dönülürse sonuç `uninstalled` olur.
  - **Tek seviye:** N-2 sürüme dönmek için o sürümün paketiyle yeniden kurulum gerekir. Eski paketle downgrade `update` ile yapılamaz.
- **Recover:** Journal'daki yeni `.py` dosyaları geçici klasöre açılır, migration guard ile `_apply` tamamlanır (`update.py:519-535`). `install_v3.py` de bekleyen journal görürse recover'a devreder.
- **Doküman ve kod tutarlılığı:** UPDATE.md'deki recover/rollback, downgrade reddi, "sürüm damgası en son" ve "checksum imza değildir" ifadeleri kodla tutarlı. MIGRATION.md'deki "external copy and hash manifest" ifadesi `v2-preserved-state` ve `v2-migration.json` ile doğrulandı. SETUP-V3.md'deki "Installer yerel yedek alır" ifadesi yalnız yönetilen dosyaların journal/manifest yedeği anlamında doğru; not yedeği alınmaz.

---

## 7. Çoklu cihaz ve senkronizasyon

### 7.1 Tasarım

- **Makineler arası senkron kodu yoktur** (`docs/v3/MULTI-MACHINE.md:3`). Senkronizasyon dosya düzeyinde ve kullanıcının seçtiği araçla (git ya da bulut) yapılır.
- `beyin_v3_sync.SyncEngine` "senkron" kelimesini **Markdown → yerel SQLite indeksleme** anlamında kullanır (`beyin_v3_sync.py:1`, `:1140`).
- **Her cihazın kendi indeksi vardır.** State yolu, vault'un o makinedeki **çözümlenmiş mutlak yolunun** SHA-256 önekiyle anahtarlanır (`scripts/beyin_v3.py:26`). Win ve Mac'te OneDrive yolları farklı olduğundan anahtarlar farklıdır ve indeksler ayrıdır.
- İndeks şu noktalarda tazelenir: hook'larda, `sync` çağrısında, `sync --full` ile tam yeniden okumada (stat imzası cache'i atlanır).
- **İndeks vault'a bağlıdır.** `metadata.vault_root` farklıysa "runtime belongs to another vault" hatası verilir (`template/.claude/scripts/beyin_v3.py:1155-1161`). Vault yolu değişirse `--rebind-state` gerekir.

### 7.2 Canlı veritabanı nerede?

- Varsayılan yer **senkron klasörünün dışıdır**: `%LOCALAPPDATA%` ya da `~/Library/Application Support`. Vault içine konamaz (`install_v3.py:664`, runtime `beyin_v3.py:1145`).
- Ama `--state` ile OneDrive altındaki başka bir klasöre konmasını **engelleyen bir kontrol yok**. Yalnız `beyin.py devices --plan` bunu uyarır ("synced SQLite index gets corrupted", `beyin_v3_devices.py:243-244`). `doctor` bu kontrolü kendiliğinden yapmaz.
- `beyin.md:121` ve `docs/v3/UPDATE.md` state'in iCloud/OneDrive/Dropbox'a taşınmamasını söyler. `%LOCALAPPDATA%` yönlendirilmişse (MSIX ya da kurumsal yönlendirme) de uyarır.
- **Senkronize olanlar:** notlar, `receipts/` (değişmez, ad = `event_id` özeti), `.beyin-daily-layout.json`, `.beyin-workspaces.json`, companion `Arşiv/`, `.presence/`, `knowledge/conversations/`.
- **Senkronize OLMAMASI gerekenler** (MULTI-MACHINE önerilen `.gitignore`): `.beyin-runtime.json`, `.beyin-version`, `beyin.py`, başlatıcılar, `.claude/settings.local.json`, `.claude/scripts/`, `.codex/*`, `.agents/hooks.json`, skill kopyaları, adaptörler, `**/.beyin-compact.lock`, `.beyin-note-write/`, `daily/v3/`, `knowledge/v3/`.

### 7.3 Çakışma yönetimi

- **Git çakışma işaretleri** (`<<<<<<<` / `=======` / `>>>>>>>`) içeren dosya indekslenmez; durum `degraded` olur (`beyin_v3_sync.py:206`, `:343`).
- **Senkron servisinin çakışma kopyaları:**
  - `(conflicted copy)`, `(Case Conflict)`, `.sync-conflict-…`, `_conflict-…` ve Türkçe varyantlar indekse alınmaz, uyarı verilir (`:362-368`).
  - Numaralı kopyalar (`Not 2.md`, `Not (1).md`) indekste kalır ve `sync_copy_candidates` altında listelenir.
  - Hiçbir dosya taşınmaz ya da silinmez.
- **Aynı `id` taşıyan iki kaynak** "duplicate source id; all copies quarantined" ile bağlamdan çıkar.
- **Receipt divergence:** Aynı `event_id` farklı içerikle gelirse çakışma kaydı oluşur. Yalnız satır sonu farkı tolere edilir.
- **Kilitler** (`.beyin-compact.lock`, `.beyin-note-write/`) yalnız aynı dosya sistemini gören süreçler arasında koordinasyon sağlar. Makineler arası garanti yoktur (MULTI-MACHINE.md).
- **İsteğe bağlı çevrimdışı mutasyon kuyruğu** vardır: yalnız bu makine, revizyon çakışmasında `.sync-conflict-*.md` kopyası açar.

### 7.4 HamzaBeyin'in düzenine özel riskler (vault OneDrive'da, Win + Mac)

1. **Upstream iki bilgisayarın aynı senkron klasörünü desteklemiyor.** `docs/v3/DEVICES.md:33-35`: "İki bilgisayar aynı dosya eşitleme klasöründen Beyin çalıştırırsa kurulum dosyaları birbirinin yollarını taşır ve yeniden kurulum `Reinstall conflict` ile durur."
   - `.claude/settings.local.json` ve `.codex/hooks.json` mutlak Python, vault ve state yolları taşır. Windows'ta PowerShell `-EncodedCommand`, Mac'te POSIX komutu yazılır.
   - Son kuran makinenin hook'ları ötekinde çalışmaz.
   - Diğer makinede `owned(baseline) != owned(current)` olduğu için update ya da reinstall **çakışmayla durur** (`install_v3.py:397-406`).
   - OneDrive'da `.gitignore` karşılığı bir yol bazlı hariç tutma yok, yani bu dosyalar zorunlu olarak senkronize olur.
2. **`.beyin-runtime.json`** iki tarafta birbirinin pinini taşır. Yabancı pinlere tolerans var (`resolve_state`, `scripts/beyin_v3.py:120-152`), stderr'e uyarı basılır ama hook'lar bozuk kalır.
3. **`.claude/scripts/beyin_v3*.py` sürüm kayması:** Bir makine güncelleyince öteki makinenin manifestiyle uyuşmazlık oluşur ve conflict çıkar.
4. **Üretilen görünümler** (`daily/v3/`, `knowledge/v3/`) her makinede yeniden üretilir. OneDrive bunları taşıdığında öteki makine bunları "manual receipt view edit preserved" sayar ve görünüm donar (`MULTI-MACHINE.md` tablo satırı).
5. **OneDrive'ın çakışma kopyası adlandırması** (bilinen davranış: dosya adına bilgisayar adı eklenir, ör. `Not-BILGISAYARADI.md`) `_STAMPED_COPY` ve `_NUMBERED_COPY` desenlerine **uymuyor**. Böyle bir kopya sıradan not olarak indekslenir; `id` frontmatter'ı varsa iki kopya da bağlamdan çıkar. Gerçek bir OneDrive çakışmasıyla doğrulanmalı.
6. **`.beyin-note-write/` tam bayt yedekleri ve `.presence/`** OneDrive'a, yani buluta gider. Bunlar özel içerik taşıyabilir.
7. **Bu repo checkout'unun kendisi** (`.git` dahil) de OneDrive altında. `docs/v3/DEVICES.md` "dosya eşitleme servisleri git verisini bozabilir" diye uyarıyor.
8. **OneDrive yolu değişirse state anahtarı değişir.** Örnek: hesap adı ya da `OneDrive - Kişisel` biçimine geçiş. Sonuç yeni ve boş bir state ya da "another vault" hatasıdır; `--rebind-state` gerekir.

---

## 8. Test altyapısı ve CI

### 8.1 Yerleşim (`tests/`, 278 öğe)

- **V3 sözleşme testleri:** 258 adet `tests/v3_*test.py` dosyası (`unittest`).
- **Yardımcılar:**
  - `tests/v3_package_helpers.py`: `isolated_env()` alt süreçler için geçici `HOME`, `USERPROFILE`, `APPDATA`, `LOCALAPPDATA`, `TEMP` ve `BEYIN_V3_NO_SPAWN=1` ayarlar (`:61-69`). `inherited_env()` için CONTRIBUTING.md:58'deki `BEYIN_V3_SKIP` uyarısına bakın.
  - `v3_evidence_helpers.py`, `v3_search_benchmark.py`.
- **Fixture'lar:** `tests/fixtures/v3/` altında donmuş fixture'lar ve SHA-256 dosyaları (semantic_scenarios, decision_quality, search_benchmark, turkish_query_*, legacy-v2, released-skills). Ayrıca `fixtures/v1_vault.sh`.
- **Legacy V2 testleri:** `scripts_test.py` (POSIX), `scripts_test_windows.py`, `antigravity_test.py`, `entrypoint_test.py`, `hooks_test.sh`, `upgrade_settings_test.sh`, `upgrade_transaction_test.sh`, `Test-Preflight.ps1`, `Test-CleanInstall.ps1`.
- **Elle çalıştırılan testler:** `manual_browser_capture.py`, `manual_windows_capture.py`.
- **Release testleri:** `release_baseline_download_test.py`, `scripts/verify_v3_release.py`, `scripts/verify_v3_jev_package.py`.

### 8.2 Çalıştırma (CONTRIBUTING.md:54-64, BASELINE.md)

```text
python -m unittest discover -s tests -p "v3_*test.py"     # Windows: py -3 -m unittest ...
python scripts/evaluate_v3.py                               # donmuş geliştirme 10/10 + holdout 6/6 kapıları
python tests/scripts_test_windows.py ; python tests/antigravity_test.py   # Windows legacy
python3 tests/scripts_test.py                               # POSIX legacy
pwsh -NoProfile -File tests/Test-Preflight.ps1              # Windows kurulum
```

- CI ortamında `PYTHONDONTWRITEBYTECODE=1`, `PYTHONIOENCODING=utf-8` ve `BEYIN_V3_NO_SPAWN=1` ayarlıdır. Yerelde de bunlar önerilir.
- `scripts/verify_v3_release.py --package <zip> --baseline <zip>` ağdan indirilmiş baseline paketleri gerektirir.

### 8.3 Süre (ölçülmedi)

- CI zaman aşımı Linux ve macOS'ta 30 dk, Windows'ta 60 dk.
- Workflow yorumuna göre Linux'ta 15 dakikalık bütçe suite sırasında aşılmış (`v3.yml:33-34`, `release.yml:81-82`). Yerel tam koşu muhtemelen 10-30 dk sürer; Windows daha yavaştır.
- `windows.yml` işleri 15 dk sınırlı.

### 8.4 OS'e özgü testler

- Yaklaşık 42 dosyada OS koşullu atlama var:
  - `skipIf(os.name == 'nt')` yaklaşık 50 kez (POSIX izinleri, symlink, fcntl).
  - `skipUnless(os.name == 'nt')` yaklaşık 12 kez (MSIX yönlendirme, salt okunur öznitelik, WinError 32 tekrarları, WGC).
  - `darwin` ve `linux` için az sayıda (Yakala tarayıcı testleri: `v3_yakala_browser_{mac,windows,linux}_test.py`).
- PDF testleri `pdftotext` yoksa atlanır. CI Windows'ta sabitlenmiş poppler kurar.
- `v3_line_endings_test`, `v3_receipt_line_endings_test` ve `v3_state_location_test` satır sonu ile çapraz platform pin davranışını sınar.

### 8.5 CI iş akışları (`.github/workflows/`)

| Workflow | Tetik | İş |
|---|---|---|
| `v3.yml` | PR + `main`/`codex/v3-foundation` push (yol filtreli) | {ubuntu, macos, windows} × {3.11, 3.13}: tüm v3 testleri + `evaluate_v3.py`. Windows'ta poppler kurulur. Checkout'ta `persist-credentials:false` yok. |
| `release.yml` | PR (yol filtreli) + elle `workflow_dispatch` (`publish`) | **build:** VERSION ve `docs/v3/releases/<v>.md` denetlenir, ZIP bir kez üretilir, upstream baseline 3.0.2/3.1.0 indirilir, `cad7953` ara baseline'ı üretilir. **verify:** 6 matris işi aynı ZIP üzerinde tüm testleri, değerlendirmeyi ve üç baseline'dan update/rollback/recover akışını çalıştırır. **publish:** yalnız `main` + `publish=true` ile draft → latest yayınlar, yeniden indirip byte karşılaştırır, `fetch_metadata` ile son doğrulamayı yapar (fork'ta kırılır, §3.4). |
| `jev-quality.yml` | `codex/jev-decision-quality` push + PR (yol filtreli) | Offline karar kalitesi kanıtı; 6 matris işinde Jev paket doğrulaması (upstream v3.1.0 baseline). |
| `windows.yml` | Her PR + `main` push (yol filtresi yok) | V2 dönemi testleri: Preflight, CleanInstall, PowerShell parse, `scripts_test_windows.py`, `antigravity_test.py`, `scripts_test.py`. Diğerlerinden farklı action SHA'ları kullanır. |

Fork'ta Actions'ın etkin olması gerekir. Release için `contents: write` izni ve `main` üzerinde elle tetikleme gerekir.

---

## 9. Olgunluk

| Alan | Değerlendirme | Gerekçe |
|---|---|---|
| Kurulum (V3) | **Yüksek** | Planla/uygula ayrımı (`--plan`), çakışma algılama, MSIX/redirect, Unicode ve boşluklu yol, BOM, CRLF toleransı, legacy tanıma. |
| Güncelleme transaction'ı | **Yüksek** | Journal + fsync + atomik replace, Windows paylaşım ihlali tekrarları, kilit, sürüm damgası en son, runtime sağlık kontrolü, kesinti testi (fault injection seam `transaction_hook`). |
| Tedarik zinciri güvenliği | **Orta** | Host ve slug allowlist, boyut ve SHA-256 var. İmza yok. Kaynak tek GitHub hesabına bağlı. Paket kodu doğrulamadan sonra otomatik çalıştırılır. |
| Rollback | **Orta-yüksek** | Güvenli ve testli ama tek seviye. |
| Yedekleme | **Düşük** | Komut yok, yalnız rehber ve tavsiye var. Compact arşivi ve restore betiği iyi ama dar kapsamlı ve pakette yok. |
| Çoklu cihaz | **Orta (git ile) / Düşük (OneDrive, 2 PC)** | Git akışı belgelenmiş ve doğrulanmış. Aynı senkron klasöründen iki bilgisayar açıkça desteklenmiyor. |
| Test ve CI | **Yüksek** | 258 v3 test dosyası, 3 OS × 2 Python, gerçek released baseline ile paket doğrulaması, sabitlenmiş action SHA'ları. |
| Fork dostu olma | **Düşük** | Kaynak sabit, sürüm şeması katı, paket allowlist'i dar, ajan tarifi fork'u yasaklıyor. |

---

## 10. Teknik borç ve riskler

| # | Risk | Etki | Önem |
|---|---|---|---|
| R1 | Güncelleme kaynağı upstream'e sabit (`beyin_v3_releases.py:21-26`). | `beyin.py update`, başlatıcı ya da "beynimi güncelle" isteği fork kodunu upstream koduyla çakışmasız değiştirir. | **Kritik** |
| R2 | `beyin.md:19` ajanın yalnız avenoxai paketini kullanmasını emrediyor. | Ajan fork paketini reddeder ya da upstream kurar. | Yüksek |
| R3 | İmza yok; checksum aynı kaynaktan geliyor; paket kodu preflight ve plan aşamasında çalıştırılıyor. `after_update_steps` ajana komut önerisi taşıyor. | Repo ya da hesap ele geçirilirse kurulum yapan her vault'ta kod çalıştırılır ve ajana talimat sızar. | Yüksek |
| R4 | Paket allowlist'i ve modül adı deseni dar. | Fork'a özel skill'ler ve dosyalar updater ile dağıtılamaz. | Orta |
| R5 | Katı `X.Y.Z` sürümü; fork ile upstream aynı sayı uzayını paylaşıyor. | Sürüm çakışması, karışıklık, yanlış noop/downgrade. | Orta |
| R6 | Win + Mac aynı OneDrive vault'u desteklenmiyor (hook, pin, script, projeksiyon). | Bir makinede hook'lar bozulur, update çakışmayla durur, `daily/v3` donar. | **Yüksek** |
| R7 | `--state` ile senkron klasörüne konmayı engelleyen bir denetim yok; `doctor` uyarmıyor. | SQLite bozulması. | Orta |
| R8 | OneDrive çakışma kopyası adı tanınmıyor (doğrulanmalı). | Kopyalar indekslenir; `id` varsa iki kopya da karantinaya alınır. | Orta |
| R9 | Tek seviyeli rollback; otomatik not yedeği yok. | Arka arkaya iki kötü sürüm ya da kullanıcı hatası durumunda kurtarma elle yapılır. | Orta |
| R10 | `.beyin-note-write/` ve `.presence/` vault içinde, buluta gidiyor. | Özel içerik ve metadata buluta çıkar. | Düşük-orta |
| R11 | Repo `.git` dizini OneDrive içinde. | Git deposunun bozulması. | Orta |
| R12 | `upstream` remote'unun push URL'i avenoxai'ye açık. | Yanlışlıkla upstream'e push denemesi (yetki yoksa başarısız olur). | Düşük |
| R13 | CI baseline indirmeleri upstream'e bağımlı (`download_v3_release_baselines.sh:4`, `jev-quality.yml:84`). | Upstream release'leri silinirse fork CI'ı kırılır. | Düşük |
| R14 | Ölü sabit `update.py:18`; legacy V2 betikleri (`install.ps1`, `upgrade.sh`, `windows.yml`) hâlâ ağaçta ve CI'da. | Bakım yükü ve yanlış yönlendirme. | Düşük |
| R15 | `restore_v3_compact_backup.py` pakette yok. | Kurulu kullanıcı arşivi kurtarmak için repo checkout'una muhtaç. | Düşük |

---

## 11. Önerilen fork-güvenli güncelleme stratejisi

**A. Kaynak yönlendirmesi (zorunlu, tek PR):**

1. `beyin_v3_releases.py:21-26` dosyasında `OFFICIAL`, `WEB` ve `OFFICIAL_WEBS` değerlerini `hamzaciftci/hamzabeyin` olarak değiştir. **Upstream slug'larını listeden çıkar.**
   - Bunları tek bir sabitten türet (ör. `RELEASE_REPO = 'hamzaciftci/hamzabeyin'`).
   - **Ortam değişkeniyle değiştirilebilir yapma**: bu, yönlendirme saldırısına kapı açar.
2. `beyin_v3_update.py:18` ölü sabitini sil.
3. `tests/v3_releases_test.py` ve `tests/v3_update_test.py` beklentilerini güncelle.
4. Upstream'den her merge sonrası bu sabitin fork değerinde kaldığını doğrulayan bir **koruma testi** ekle. Örneğin `RELEASE_REPO == 'hamzaciftci/hamzabeyin'` kontrolü ve updater dosyalarında `avenoxai` geçmediğini arayan bir grep. Upstream merge'ü sabiti geri çevirirse CI kırmızıya döner.
5. `beyin.md` (19, 47, 53, 55, 68, 69, 235, 239), README ve UPDATE.md bağlantılarını fork'a çevir.
6. Runtime uyarı linklerini fork'un docs'una çevirmek isteğe bağlı; çevrilirse ilgili iki test dosyası da güncellenmeli.

**B. Sürüm şeması:** Upstream tabanını koruyan, monoton ve upstream'den büyük bir şema seç. Örnek: upstream `3.15.0` üstüne fork sürümleri `3.15.1`, `3.15.2` …; upstream `3.16.0` gelince fork `3.16.1`. Daha güvenli seçenek PATCH'i yüz katına çıkarmak: `3.16.100`. Fork'un hangi upstream sürümüne dayandığını `docs/v3/releases/X.Y.Z.md` içinde yaz. Manifeste yeni anahtar eklemeden önce eski updater'ların reddetme davranışını test et.

**C. Branch ve merge akışı:**

- `main` = fork ürünü.
- Upstream'i düzenli aralıkla `git fetch upstream` ile al ve `sync/upstream-<sürüm>` dalına merge et. PR açılınca `v3.yml` ile `release.yml` verify aşaması 6 matris işinde çalışır. Yeşilse `main`'e al, sonra `workflow_dispatch publish=true` ile fork release'i yayınla.
- Upstream'e push'u engelle: `git remote set-url --push upstream no_push`.
- Fork özelleştirmelerini mümkün olduğunca **ayrı modüllerde** tut (ör. `beyin_v3_hamza_*.py`; desen yalnız küçük harf ve `_` kabul eder). Upstream dosyalarına küçük "kanca" çağrıları ekle. Merge çakışma yüzeyi böylece küçülür.
- Skill ya da başka dosya dağıtmak gerekiyorsa `allowed()`, `MANAGED_SKILL_PATHS`, `build_v3_release.py` ve installer planını birlikte genişlet. İlk geçişi `--package` ile yap.

**D. Geçiş (bootstrap):**

1. Hazırlık: `beyin.py preferences --update-notifications off` ya da `BEYIN_UPDATES_OFF=1` ile upstream bildirimini kapat.
2. Fork release'ini yayınla.
3. Her makinede vault'ta `beyin.py update --check --package <fork.zip>`, ardından `beyin.py update --package <fork.zip>` çalıştır.
4. `doctor` ve `update --check --metadata-only` ile kaynağın fork olduğunu doğrula.
5. Bildirimleri yeniden aç.

**E. Canlı veritabanı:**

- Varsayılan state'i koru (`%LOCALAPPDATA%\beyin-v3\…`, `~/Library/Application Support/beyin-v3/…`). OneDrive altına `--state` **verme**.
- Fork'ta `doctor` içine `beyin_v3_devices.sync_location(state)` kontrolünü ekle; state senkron klasöründeyse uyarı ver ya da kurulumu reddet.

**F. Win + Mac çoklu cihaz kararı** (gereksinim gereği tasarım işi gerekiyor):

- **Seçenek 1 (upstream uyumlu, önerilen):** Vault'u OneDrive yerine private bir Git deposuyla senkronize et. MULTI-MACHINE'deki `.gitignore` ve `.gitattributes` önerilerini uygula. Her makine kendi kurulumunu yapar. `.git` senkron klasörünün dışında olmalı.
- **Seçenek 2:** OneDrive'da kal ama Beyin'i **tek bilgisayarda** çalıştır. Öteki cihaz yalnız Obsidian ile okur ve yazar (DEVICES.md'deki `phone` kademesi mantığı).
- **Seçenek 3 (fork geliştirmesi):** Makineye özel dosyaları vault dışına taşı ya da makineden bağımsız hale getir. Örnekler: hook komutunun göreli ve OS'tan bağımsız bir başlatıcıyla yazılması, vault-local hook'lar yerine kullanıcı düzeyinde `bridge` kullanımı (şu an Claude/Codex hook girişleri hariç tutulamıyor, `install_v3.py` COMPONENT_PATHS yorumu), `daily/v3` ve `knowledge/v3` için makine ekli çıktı yolları, OneDrive çakışma kopyası deseninin `_STAMPED_COPY`'ye eklenmesi. Bu seçenek upstream'den en çok sapan seçenektir; ayrı tasarım belgesi gerektirir.

**G. Güvence:** Uzun vadede release için imza ekle; fork bunu bağımsız olarak yapabilir. Örnek: minisign/sigstore ve updater'a gömülü bir açık anahtar. Ayrıca `after_update_steps` için izinli komut listesi tanımla. Upstream'in tek seviyeli rollback'ine karşı güncelleme öncesi state klasörünün ve vault'un tarihli bir yedeğini alan fork betiği eklemek iyi olur.
