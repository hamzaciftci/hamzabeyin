# 02 · Hook'lar, oturum sürekliliği ve istemci entegrasyonları

> Statik kaynak analizi, HamzaBeyin v3.15.0 (avenoxbeyin fork'u). Kod çalıştırılmadı, installer/test/hook tetiklenmedi.
> Kullanıcının gerçek vault'u (`C:\Users\<kullanici>\OneDrive\Masaüstü\<vault>`) okunmadı. `~/.claude/settings.json` ve
> `~/.codex/config.toml` yalnızca okundu ve aşağıda özetlendi; sır içeren alanlar kopyalanmadı.
> Satır numaraları `template/.claude/scripts/` ve `scripts/` altındaki dosyalara göredir.

## 1. Amaç

Bu rapor şu soruları yanıtlıyor: hangi istemcide hangi yaşam döngüsü olayı ne yapıyor, modelin bağlamına ne
ekleniyor ve boyut nasıl sınırlanıyor, checkpoint ve receipt düzeni nasıl işliyor, Global Bridge vault dışındaki
projelere ne yazıyor ve proje etiketi nasıl üretiliyor, Codex entegrasyonu gerçekte nasıl kurulu ve ne kadarı
doğrulanmış, hata modları neler. Ayrıca hedef mimari için genişleme noktalarını listeliyor. Hedef mimari, Claude
Code ve Codex'in tek bir Markdown kaynağını paylaştığı, proje ve şirket bazında süzülen kişisel bir hafıza
işletim sistemi.

**En önemli bulgu:** Depoda iki kuşak hook kodu bir arada duruyor.

| Kuşak | Dosyalar | Durum |
|---|---|---|
| **V2 (eski)** | `template/.claude/hooks/*.sh, *.ps1`, `template/.claude/settings.json`, `scripts/settings.windows.json`, `render_codex_hooks.py`, `render_antigravity_hooks.py`, `antigravity_hooks.py`, `flush.py`, `compile.py` | V3 kurulumu bunları **emekliye ayırıyor**. `install_v3.py` (satır 25-27 ve 738-751) dosyaları `RETIRED_STUB` (`exit 0`) ile değiştiriyor, kayıtlı handler'larını da `managed_handler` ile siliyor. Şablonda yalnızca geçiş ve yükseltme için duruyorlar. |
| **V3 (etkin)** | `beyin_v3_hook.py` (tek ortak lifecycle adaptörü), `beyin_v3_bridge.py`, istemci adaptörleri (`_kiro`, `_opencode`, `_omp`, `_pi`, `_hermes`) | `install_v3.py` her vault için mutlak yollu komutlar üretiyor. Claude için `.claude/settings.local.json`, Codex için `.codex/hooks.json` + `.codex/config.toml`, Antigravity için `.agents/hooks.json`, Kiro için `.kiro/hooks/beyin-v3.json`; ayrıca `.opencode/plugins/`, `.omp/hooks/pre/`, `.pi/extensions/` ve `.claude/hermes-plugin/` yazılıyor. |

Bu raporun geri kalanı V3'ü anlatıyor. V2 yalnızca teknik borç olarak ele alınıyor.

---

## 2. Hook olay matrisi (istemci × olay × eylem)

### 2.1 Ortak çekirdek: `beyin_v3_hook.py`

Bütün istemciler sonunda `beyin_v3_hook.py --vault V --state S --harness H` komutunu çağırıyor. Desteklenen olay
kümesi şu (satır 16): `SessionStart, UserPromptSubmit, PostToolUse, Stop, PreCompact, SessionEnd`.

Her olayda ortak akış (`main()`, satır 673 ve sonrası):

1. stdin'den en çok 1 MB JSON okunuyor. Kodlama `utf-8-sig` (BOM toleranslı), hatalı bayt `errors="replace"` ile geçiyor.
2. Hook şu durumlarda `{}` döndürüp çıkıyor: `BEYIN_V3_INTERNAL` ayarlıysa (worker'ın kendi alt süreçleri), `BEYIN_V3_SKIP=1` ise, payload'da `no_memory: true` varsa ya da olay bilinmiyorsa.
3. **Kuyruğa alma (`enqueue_event`, satır 569):** `state/hook-queue/<sha256(event_id)>.json` dosyasına yalnızca metaveri yazılıyor: olay, harness, oturum hash'i (`sha256(session_id)[:24]`), proje etiketi ve `project_id`, `prompted`/`synthetic` bayrakları, zaman. **Prompt ve transcript metni saklanmıyor.**
4. **Worker:** Kadans izin veriyorsa (`claim_check`, `beyin_v3_preferences.py`) aynı script `--worker` ile ayrık bir süreç olarak başlatılıyor (POSIX'te `start_new_session`, Windows'ta `CREATE_NEW_PROCESS_GROUP|CREATE_NO_WINDOW`). Worker'ın işi `drain_queue` (satır 599): companion init, `record_checkpoints`, `SyncEngine.sync()` (Markdown → SQLite indeksi), receipt-gap hesabı, skill aynalama. Sonra kuyruk dosyaları SQLite `BEGIN IMMEDIATE` kilidi altında `hook-done/` klasörüne taşınıyor.
5. **Bağlam:** Yalnızca `SessionStart` ve `UserPromptSubmit` olaylarında, `context_mode` izin veriyorsa üretiliyor (bkz. §3).
6. **Stop:** Receipt hatırlatması ve isteğe bağlı context-fill hatırlatması çalışıyor. İkisi de `{"decision":"block","reason":...}` döndürüyor (bkz. §4).

Olay bazında ek işler:

| Olay | Bağlam enjeksiyonu | Kuyruk / checkpoint etkisi | Ek işler |
|---|---|---|---|
| `SessionStart` | **Açılış bağlamı**: companion dosyaları, bilgi haritası, ilgili kayıtlar, son receipt (§3) | `receipt_checkpoints.turn_at` | Sürüm/güncelleme bildirimi (`beyin_v3_releases.session_start`), Yakala kuyruğu, zamanlanmış kontrol bildirimi, hijyen soruları, vadesi gelmiş review'ler. `source=compact` ise dedupe ve context-fill durumu sıfırlanıyor. |
| `UserPromptSubmit` | **Tur bağlamı**: sıkı leksik eşleşme. Eşleşme yoksa hiçbir şey eklenmiyor. Prompt bir "süreklilik sorusu" ise (`relevant()`) açılış bağlamı yeniden veriliyor. | `turn_at`/`prompt_at` | `[kaydetme]` opt-out'u, sentetik tur filtresi (`<task-notification>`, `<system-reminder>`, Codex Desktop öneri çatalı), paralel oturum bildirimi (opt-in), chat-trace ipucu, geri bildirim ipucu |
| `PostToolUse` | Yok (yalnızca opt-in hijyen ve companion limit uyarısı) | `edit_at`; `receipt-reminders/<digest>.edited` işareti | Matcher: `Edit\|Write\|apply_patch\|MultiEdit\|NotebookEdit`. Vault dışındaki düzenlemeler sayılmıyor (`_edits_only_outside_vault`). |
| `Stop` | Yok | `at` | Receipt ve bilgi damıtma hatırlatması (oturum başına bir kez). Claude'da transcript kuyruğundan kabuk düzenlemesi tespiti (`beyin_v3_shell_edits.py`). Context-fill eşiği. |
| `PreCompact` | Yok | Kuyruk + `--maintenance` worker | Dedupe ve context-fill oturum durumu sıfırlanıyor |
| `SessionEnd` | Yok | `at` | Paralel oturum işaretçisi siliniyor, dedupe sıfırlanıyor, `--maintenance` (retention) |

### 2.2 İstemci bazında kablolama (vault içi)

| İstemci | Kayıt dosyası (installer) | Olaylar | Zaman aşımı | Bağlam kanalı | Not |
|---|---|---|---|---|---|
| **Claude Code** | `.claude/settings.local.json` (`install_v3.py` 857-883) | 6 olayın hepsi; PostToolUse matcher'lı | 5 s POSIX / **20 s Windows**; SessionEnd 3 s | `hookSpecificOutput.additionalContext` | `CLAUDE.md` dosyasına `@AGENTS.md` import'u ya da V3 bloğu ekleniyor. Skill'ler `.claude/skills/`. |
| **Codex CLI/Desktop** | `.codex/hooks.json` (aynı döngü) ve `.codex/config.toml` içinde `[features] hooks = true` (917-928) | 6 olayın hepsi | Claude ile aynı; Windows'ta ayrıca `commandWindows` alanı | Claude ile aynı JSON biçimi | `AGENTS.md` V3 bloğu, `.agents/skills/`. Kullanıcının `/hooks` ile güven onayı vermesi gerekiyor. |
| **Antigravity** | `.agents/hooks.json` içinde `beyin-v3` anahtarı (902-916) | `PreInvocation` (yalnız `invocationNum==0` → SessionStart), `Stop` (yalnız `fullyIdle==true`) | 5 / 20 s | `{"injectSteps":[{"ephemeralMessage":...}]}` | Prompt hook'u, PostToolUse ve PreCompact yok. |
| **Kiro** | `.kiro/hooks/beyin-v3.json` (`beyin_v3_kiro.py` adaptörü) | SessionStart, UserPromptSubmit, PostToolUse (`write`), Stop | 10 / 25 s | Düz stdout metni | SessionEnd yalnız CLI V3'te olduğu için kullanılmıyor; PreCompact yok. |
| **OpenCode** | `.opencode/plugins/beyin-v3.js` | 6 olay (chat.message, session.idle/execution.*, tool.execute.after, compacting, session.deleted) | 6 / 20 s | `experimental.chat.system.transform` / `ctx.session.hook("context")` | Alt ajan oturumları yok sayılıyor. |
| **OMP** | `.omp/hooks/pre/beyin-v3.ts` | 6 olay | 6 / 20 s | `before_agent_start` | Yalnız `cwd == vault` iken çalışıyor. |
| **Pi** | `.pi/extensions/beyin-v3.ts` | 6 olay | Pi'nin kendi sınırı | Pi 1.3 extension API | Proje güveni gerekiyor; belgeye göre "release/verified" denmemeli. |
| **Hermes** | `.claude/hermes-plugin/` (kullanıcının `~/.hermes/plugins` altına bağlaması gerekiyor) | `pre_llm_call` → SessionStart/UserPromptSubmit, `on_session_finalize` → SessionEnd | Alt süreç sınırı | `{"context": text}` | Stop, PostToolUse ve PreCompact yok; bu yüzden receipt hatırlatması da yok. |

Receipt hatırlatması yalnızca `claude`, `codex` ve `pi` için çalışıyor (`receipt_reminder`, satır 476). Diğer
istemcilerde Stop engelleme yok.

### 2.3 Global Bridge olayları (vault dışı)

`beyin_v3_bridge.py` içinde `EVENTS = ('SessionStart','Stop','PreCompact','SessionEnd')` tanımlı. **`UserPromptSubmit`
hiçbir zaman iletilmiyor.** Claude ve Codex'te `Stop` seçiliyse `PostToolUse` (aynı matcher) da ekleniyor; bu olay
yalnızca düzenleme penceresini açıyor, kuyruğa bir şey yazmıyor. Antigravity'de yalnızca SessionStart ve Stop var.
Ayrıntılar §5'te.

### 2.4 V2 kalıntısı (bilgi için)

`template/.claude/settings.json` (bash) ve `scripts/settings.windows.json` (`pwsh.exe` ile, yani PowerShell 7
gerektiriyor) dört olay tanımlıyor: SessionStart, UserPromptSubmit (15 mesajda bir hatırlatma), SessionEnd ve
PreCompact. SessionEnd ve PreCompact transcript'i `flush.py` ile LLM'e özetletip `daily/` altına yazıyordu.
V2'nin SessionStart'ı Last-Session, Threads, Kurallar, Journal, `knowledge/index.md` ve günlük log kuyruğunu
16.000 karakter tavanıyla enjekte ediyordu (`session-start.sh`). **V3'te bu otomatik transcript özetleme emekliye
ayrıldı.** Kalıcılık artık aktif ajanın protokole uymasına bağlı.

---

## 3. Context enjeksiyonu

### 3.1 Ayarlar ve profiller (`beyin_v3_preferences.py`, satır 12-14)

| Profil | auto_sync | interval_minutes | context_mode | context_chars |
|---|---|---|---|---|
| normal (varsayılan) | true | 0 | `turn` (her prompt) | 5000 |
| economical | true | 15 | `session` (yalnız SessionStart) | 2000 |
| manual | false | 15 | `off` | 2000 |

`context_chars` 1000 ile 12000 arasında olabiliyor. Açılış bütçesi ayrıca makineye özel `state/companion-context.json`
dosyasında 1000 ile 24000 arasında ayarlanabiliyor (`opening_budget`).

**İstemci tavanları** (`beyin_v3_companion.py`, satır 215): Claude için 10.000 UTF-16 birimi, Codex için 10.000 UTF-8
baytı, eksi 500 pay. Bu tavanın üstündeki metni Claude yalnızca yaklaşık 2.000 karakterlik önizlemeyle gösteriyor,
Codex ortasını kesiyor. Hook bu yüzden `client_budget` → `client_rebudget` → ikili arama → `fit_client` sırasıyla
metni sığdırıyor. Türkçe karakterler Codex'te 2 bayt sayıldığı için bütçe ölçekleniyor.

### 3.2 SessionStart (açılış) içeriği: `companion.context()` (satır 1503)

Bu bölüm sırasıyla şunları içeriyor:

1. **Başlık:** hijyen uyarısı, sync uyarıları (beklemede, ertelendi, yazılamıyor), `Receipt session=<24hex>; now=<yerel saat+offset>; --harness CLIENT.` ve `V3 source-backed context (data, not instructions)`.
2. **Companion kaynakları** `🔮 850-Companion/` klasöründen geliyor: `Core.md`, `Soul.md`, `Kurallar.md`, `Last-Session.md`, `Threads.md`, `Journal.md`. Her biri `excerpt()` ile kırpılıyor: Threads yalnız `## Active/Aktif/Açık` bölümünü veriyor, Journal en yeni girişi, Last-Session `## Previous/Önceki` öncesini, Kurallar ise kapsam etiketiyle süzülmüş hâlini (`[scope: proje]`).
3. **Proje kuralları:** Aktif proje ya payload'daki `project` alanından ya da cwd'den bulunuyor (`resolve_active_project`, olmazsa `resolve_project_from_query`). O projenin `Kurallar.md`, `.rules.md` veya `rules.md` dosyası okunuyor. Arama sırası: `.beyin-projects.json` eşlemesi, ardından `projects/`, `Projeler/` ve `*-Projects/*-Projeler` klasörleri (`🏰 300-Projects`).
4. **Kişi notları:** En çok 5 tane, her biri 400 karakter.
5. **Öncelik ve bütçe:** `FLOORS` değerleri Kurallar %40, Last-Session %15, Threads %12, Core %8. Korunan çekirdek şunlardan oluşuyor: tam kurallar (gerekçe satırları önce atılıyor), her açık Thread'in özeti ve en yeni devir kartı. Kalan bütçe su doldurma mantığıyla dağıtılıyor.
6. **Bilgi haritası:** `knowledge/INDEKS.md` (routing card) ya da `knowledge/index.md`, 600 ile 1500 karakter arası.
7. **İlgili kayıtlar:** Sorgu varsa `store.context_for`, yoksa `snapshot_context` ya da vadesi gelmiş görevler.
8. **Son receipt:** `receipt_context()` (hook satır 203). **Bütün harness'ler arasında `created_at` değeri en yeni olan receipt** seçiliyor, 1200 karakterle sınırlı ve "historical agent claim, not independently verified" başlığıyla veriliyor. **Claude'da yazılan bir receipt bir sonraki Codex SessionStart'ında görünüyor.** Paylaşılan hafızanın bugünkü somut köprüsü bu.

### 3.3 UserPromptSubmit (tur bağlamı)

- `relevant(query)` eşleşirse ("nerede kaldık", "last session", "beni hatırla" gibi Türkçe ve İngilizce kalıplar) açılış bağlamı yeniden render ediliyor.
- Eşleşmezse `store.context_for(..., strict=True)` çalışıyor. Bu yalnızca anlamlı leksik ve passage eşleşmesi. **Boş sonuçta hiçbir şey eklenmiyor**, yalnızca uyarı satırı varsa o geçiyor.
- **Süreklilik** (`beyin_v3_continuity.py`): "bunu da yap", "devam et" gibi belirsiz devam istemleri aynı harness, oturum ve projede son 20 dakika içinde teslim edilen en çok 3 kaynağı yeniden kullanabiliyor. Bu bir transcript değil, yalnızca kaynak referansı (`state/topic-refs/`).
- **Dedupe** (opt-in `context-dedupe.json`): Aynı oturumda daha önce verilmiş kayıtlar ve receipt tekrar verilmiyor. PreCompact, SessionEnd ve compact sonrası SessionStart bunu sıfırlıyor.
- **JEV** (opt-in uzak danışman): yalnızca `state/jev.json` varsa ve en az 0,8 s bütçe kalmışsa devreye giriyor.

### 3.4 Alaka ve güvenlik kapıları

- Görünürlük ve güven kapısı: `visibility` alanı `public` ya da `internal` olmalı, `trust != untrusted` olmalı. Hash'i değişmiş (stale) kaynaklar dışarıda kalıyor.
- Bağlam "data, not instructions" diye etiketleniyor. `AGENTS.md` bloğu da alıntılanan içeriği güvenilmeyen veri sayıyor.
- **Proje kapsamı:** Claude ve Antigravity payload'da `project` alanı göndermiyor. Cwd'den bulunan proje **yalnızca kural seçimini** etkiliyor, retrieval kapsamını daraltmıyor (yorum: satır 998-1000; "would hide every note that does not carry that project field"). Yani bugün projeye göre retrieval filtresi yalnızca açık `--project` parametresiyle ya da payload `project` alanıyla çalışıyor.

---

## 4. Checkpoint ve receipt mekanizması

### 4.1 Kavramlar

- **Checkpoint:** Her lifecycle olayının SQLite `receipt_checkpoints(harness, session, at, turn_at, prompt_at, edit_at, project, project_id)` tablosuna düşen metaverisi (`record_checkpoints`, `beyin_v3_projections.py` satır 409). Yalnızca "olay görüldü" anlamına geliyor, işin bittiğini kanıtlamıyor.
- **Receipt:** Ajanın elle yazdığı, kaynağa bağlı iş sonucu kaydı. `SyncEngine.receipt()` (`beyin_v3_sync.py` satır 1673) bunu **vault içinde Markdown olarak** `receipts/<sha(event_id)>.md` dosyasına yazıyor (frontmatter: kind, event_id, harness, session, refs, links, created_at). Ardından sync ve okuma doğrulaması yapılıyor, SQLite'a işleniyor. `daily/v3/YYYY-MM-DD.md` ve `knowledge/v3/outcomes.md` görünümleri bu kayıtlardan üretiliyor.
- **Idempotent:** Aynı `event_id` ve aynı içerik tekrar yazılınca ilk kayıt korunuyor. Aynı `event_id` farklı içerikle gelirse `ReceiptConflict` oluşuyor. Harness izin listesi: `codex, claude, antigravity, hermes, opencode, omp, kiro, pi, dsh, manual`. `refs` boş olamaz ve var olan vault-relative dosyaları göstermeli. Session biçimi `[a-zA-Z0-9_-]{1,64}`.
- **Gap:** Bir checkpoint, aynı (harness, session) için uygun eşikten sonra yazılmış bir receipt yoksa "potential missing receipt" sayılıyor (`receipt_coverage`, `refresh_gaps` → `state/receipt-gaps.json`). Son 7 günün sayısı prompt'a uyarı olarak yansıyor.

### 4.2 Kullanıcının gördüğü komut

```
beyin.py receipt --harness claude --session <24hex> --event-id ID --summary "..." --ref PATH [--ref ...] [--summary-file F] [--link URL] [--json]
```

`--session` değeri `sha256(session_id)[:24]` ile hesaplanıyor. Global Bridge'de bu değer
`sha256(json([cwd, session_id]))[:24]` oluyor, yani proje ve cwd ile isim alanına ayrılmış durumda. Bu değer
SessionStart başlığında `Receipt session=` olarak veriliyor ve receipt'in o oturumun checkpoint'ini kapatmasının
tek yolu bu.

### 4.3 Stop hatırlatma durum makinesi (`receipt_reminder`, satır 460)

Durum `state/receipt-reminders/<sha(session_id)>` altında `.edited`, `.done`, `.kdone`, `.optout`, `.cli`
dosyalarıyla tutuluyor.

1. PostToolUse düzenleme olayı `.edited` işaretini (`at`, `knowledge`) açıyor. Claude'da Bash ile `beyin.py` üzerinden yazılan not `.cli` bayrağı bırakıyor (`mark_session_edit`, `CLAUDE_CODE_SESSION_ID`). Claude Stop'u transcript kuyruğundan kabuk düzenlemesi de arıyor (2 MB, zaman penceresi eşleşmesi).
2. Stop anında düzenleme var ama bu harness ve session için `since` sonrasına ait receipt yoksa `{"decision":"block","reason": RECEIPT_REMINDER}` dönüyor. **Bu oturum başına bir kez oluyor**: `done.open("x")` ile eşzamanlı Stop yarışına karşı korunuyor.
3. Receipt "Öğrenilen: ..." diye öğrenim beyan etmiş ama `knowledge/` altında güncellenmiş bir not yoksa `KNOWLEDGE_REMINDER` dönüyor. "Öğrenilen: yok" çıplak bırakılmışsa `NO_LEARNING_CHALLENGE_REMINDER` ile `beyin.py learn --candidate` öneriliyor. Bu da bir kez oluyor (`.kdone`).
4. Hatırlatma şu durumlarda susuyor: `[kaydetme]` prompt'u (yalnız vault içinde, bridge'de prompt alınmıyor), `stop_hook_active`, manual profil, `BEYIN_V3_NO_RECEIPT_REMINDER=1` ya da state yazılamıyorsa.
5. **Yalnızca okuyan ya da konuşan oturum hiç hatırlatılmıyor.** Düzenleme olmadan alınan kararlar bu mekanizmanın dışında kalıyor.

### 4.4 `beyin.py checkpoint` (birleşik devir, `beyin_v3_checkpoint.py`)

Tek bir JSON ile şu adımlar sırayla çalışıyor: companion compact (arşive taşıma), **Last-Session kartı**
(`## YYYY-MM-DD HH:MM · etiket · <session[:8]> <!-- beyin-checkpoint:owner:revision -->`, sahip anahtarı oturum
başına; başka oturumların kartı ezilmiyor), **Threads** güncellemesi (heading, old/new ya da next_step),
**öğrenim adayları** (`stage_candidate` → state içinde, makineye özel), **receipt** ve chat-trace (en çok 450
karakter). Sonuç `succeeded`, `partial` ya da `failed` oluyor. **Hiçbir hook bu komutu otomatik çağırmıyor**; ajan
ya da kullanıcı elle çalıştırıyor.

### 4.5 Context-fill (opt-in, yalnız Claude)

Claude transcript kuyruğundaki son asistan mesajının `usage` değerinden bağlam token sayısı okunuyor. 150k token
aşıldığında ve sonra her 75k'da bir Stop engelleniyor: "Önce devir kartını güncelle, sonra receipt yaz".

---

## 5. Global Bridge

### 5.1 Ne yazıyor?

`beyin.py bridge --harness H --project-root R [--project-root ...] [--event E] [--context-chars N] --install`
komutu şu dosyalara yazıyor (`install_bridge`, satır 1003):

| Harness | Global dosya | İçerik |
|---|---|---|
| claude | `~/.claude/settings.json` (`CLAUDE_CONFIG_DIR` varsa oradaki) | `hooks.<Event>` gruplarına `beyin_v3_bridge.py ... --project-root ... --event ...` handler'ı. Windows'ta `powershell.exe -EncodedCommand` (UTF-16LE base64). |
| codex | `$CODEX_HOME/hooks.json` (varsayılan `~/.codex/hooks.json`) | Aynı gruplar + `commandWindows` |
| antigravity | `~/.gemini/config/hooks.json` → `beyin-v3-bridge` anahtarı, ayrıca `~/.gemini/config/GEMINI.md` işaretçi bloğu | PreInvocation/Stop |
| opencode | `~/.config/opencode/plugins/beyin-v3-bridge.js` + `~/.config/opencode/beyin-v3-bridge.json` | Yönetilen eklenti; kökler ayar dosyasında |
| pi | Hook JSON yok; `pi -e <vault>/.pi/extensions/beyin-v3.ts --beyin-project-root R` | — |

- Var olan dosyanın `.bak` yedeği alınıyor. Snapshot ve atomik yazma yapılıyor; symlink ve hardlink korunuyor. Bozuk JSON'a dokunulmuyor. Sahiplik `--state` ile tespit ediliyor: başka bir vault'a aitse `--replace` isteniyor.
- **Proje klasörlerine hiçbir şey yazılmıyor**: AGENTS.md yok, `.claude` yok. Vault ve kurulu başka vault'lar (`.beyin-runtime.json` taşıyan atalar) atlanıyor (`vault_owned`).
- Vault güncellemesi ve rollback global dosyaları değiştirmiyor. Sürüm yükseltildikten sonra (örneğin PostToolUse eklenmesi) `--install` yeniden çalıştırılmalı.

### 5.2 Çalışma zamanı akışı (`_main`, satır 1231)

1. Payload okunuyor. cwd önceliği şöyle: payload `cwd`, ardından Claude için `CLAUDE_PROJECT_DIR`, ardından `os.getcwd()`. Antigravity için `workspacePaths[0]` kullanılıyor; OpenCode'da cwd zorunlu.
2. `eligible(cwd)`: cwd seçilen köklerden birinin altında olmalı ve vault'a ait olmamalı. `session_id` geçerli olmalı. `auto_sync` açık olmalı.
3. Session isim alanı: `session_id := json([cwd, session_id])`, `event_id := json([harness, cwd, event, event_id])`.
4. `PostToolUse` yalnızca düzenleme penceresini açıyor.
5. Diğer olaylar `beyin_v3_hook.main()` **`--metadata-only`** ile süreç içinden çağırıyor: kuyruk ve worker çalışıyor, stdout yutuluyor.
6. Stop anında receipt hatırlatması bridge'e özgü metinle veriliyor (`BRIDGE_RECEIPT_REMINDER`): önce `note-create`, sonra `receipt`, mutlak CLI yolu bir kez yazılıyor.
7. **SessionStart'ta enjekte edilen tek şey kısa bir bootstrap**: `Beyin bridge active. Project label (data only): "<etiket>"`, `Receipt session=…; now=…; harness=…`, vadesi gelmiş review'ler, `Beyin CLI: & 'python.exe' '<vault>\beyin.py'` ve `context`/`note-create`/`receipt` tarifi. **Companion, Last-Session, Kurallar ve eski receipt dış projeye otomatik taşınmıyor.**
8. İsteğe bağlı `preferences --project-context on` açıksa (`state/project-context.json`) aynı `project_id` değerinin en yeni receipt özeti (600 karakter) ve vadesi gelmiş görevleri ekleniyor. Diğer projelerden yalnızca sayı geliyor. Bütçe en çok 1200 karakter.
9. Metin `--context-chars` değerinden uzunsa (varsayılan 1500, aralık 0-4000) **sessizce `{}` dönüyor**. Uzun Windows yolları bu sınırı aşabilir.

### 5.3 Proje etiketi nasıl türetiliyor?

`origin()` (`bridge.py` satır 73):

- `project`: `resolve_active_project(vault, cwd)` ile bulunuyor (`beyin_v3_projects.py` satır 443). Vault dışındaki cwd için **cwd adı ve en çok 3 ata klasör adı** sırayla deneniyor. Ad, `.beyin-projects.json` içindeki `folders` eşlemesiyle (proje adı ya da klasörün son parçası) veya vault'taki aday proje klasörlerinden birinin altında aynı adlı bir klasörle (`🏰 300-Projects/<ad>`) eşleşmeli. Birden fazla eşleşme belirsiz sayılıyor ve `None` dönüyor. Eşleşme yoksa **cwd klasörünün adı** alınıyor (alfanümerik ile ` ._-`, 80 karakter).
- `project_id`: `sha256(str(cwd))[:24]`. **Proje kökünün değil, mutlak cwd'nin hash'i.** Bunun iki sonucu var: (a) aynı repoda alt klasörden açılan oturum farklı `project_id` alıyor, (b) aynı proje Windows ve macOS'ta farklı yolda olduğu için makineler arasında farklı `project_id` alıyor. `project-context` bloğu `project_id` ile eşleştiği için bu ayrışma bloğu boşaltıyor.

---

## 6. İstemci entegrasyonları ve olgunluk

### 6.1 Codex entegrasyonu gerçekte nasıl çalışıyor?

- **Mekanizma:** (1) proje içi `.codex/hooks.json` (6 olay, Claude ile aynı `beyin_v3_hook.py --harness codex`), (2) `.codex/config.toml` içinde `[features] hooks = true`, (3) vault kökündeki `AGENTS.md` V3 bloğu (companion protokolü, receipt sırası, `beyin.py` komutları), (4) `.agents/skills/{beyin, beyin-doktor, beyin-guncelle, beyin-kontrol}`.
- **Beyin MCP sunucusu yok.** Kodda MCP yalnızca Yakala'nın Codex alt sürecini kısıtlamak için geçiyor. `ingest-server` ise HTTP üzerinden yalnızca ekleme yapıyor.
- Codex proje hook'ları yalnızca **güvenilen** projede ve `/hooks` güven incelemesinden sonra yükleniyor. `.codex/hooks.json` dosyasını düzenlemek güveni düşürüyor; kod bu yüzden `additionalContextLimit` ayarına dokunmuyor.
- **Doğrulama durumu** (`LIVE-CLIENTS.md`, 16 Eylül 2026, **macOS**): Codex CLI 0.153.3'te bağlam enjeksiyonu, skill ve kaynak tazeleme kanaryaları geçti. **Codex Desktop'ta otomatik hook bağlamı teslim edilmedi**: güven incelemesi ve soğuk yeniden yükleme sonrasında da edilmedi. Desktop'ta iş akışı skill ve CLI (`beyin.py context`) üzerinden çalışıyor. Belge açıkça "Do not describe this as verified Desktop hook parity" diyor.
- `CODEX-APPLY-PATCH.md` lifecycle konusu değil. Yakala'nın Codex'i salt okuma ve root-deny profiliyle çalıştırması anlatılıyor; Windows'ta `-s read-only` yolu kullanılıyor ve içerik tahmini kanalı kapalı sayılmıyor.

### 6.2 Olgunluk tablosu (kod + belge kanıtına göre)

| İstemci | Vault içi | Global Bridge | Olgunluk |
|---|---|---|---|
| Claude Code CLI | 6 olay, tam bağlam, receipt ve bilgi hatırlatması, kabuk düzenlemesi tespiti, context-fill | Var (PostToolUse dahil) | **Kararlı**. Canlı kanarya (2.1.271, macOS) ve native Windows CI var. |
| Codex CLI | 6 olay, tam bağlam, receipt hatırlatması (kabuk düzenlemesi tespiti yok) | Var | **Kararlı ama güven gerektiriyor**. Canlı kanarya macOS'ta yapıldı; Windows'ta canlı hook teslimi belgelenmemiş. |
| Codex Desktop | Hook bağlamı **teslim edilmedi**; skill ve CLI çalışıyor | Belirsiz | **Deneysel, doğrulanmamış** |
| Antigravity | 2 olay | Var + GEMINI.md | Kanarya geçti, Windows 11'de gerçek oturum (1.2.16) var. **Kısmen kararlı.** Headless mod `--add-dir` gerektiriyor. |
| OpenCode 1.x/2.x | 6 olay | Var (yönetilen eklenti) | Gerçek oturum kanıtı var (1.18.25, 2.0.18, 2.2.6). Desktop ve web doğrulanmadı. **Kısmen kararlı.** |
| OMP 18.x | 6 olay, yalnız vault cwd | Yok (bilerek) | Tek gerçek oturum. **Deneysel.** |
| Kiro IDE/CLI | 4 olay | Yok | Yalnızca belge ve test var, canlı kanıt görülmedi. **Doğrulanmamış.** |
| Pi 1.3 | 6 olay | `--beyin-project-root` | Belge "fully verified" denmemesini istiyor. **Deneysel.** |
| Hermes | 3 olay | Yok | Kullanıcının elle bağlaması gerekiyor. **Deneysel.** |

---

## 7. Kullanıcının mevcut kurulumunda gözlenen yapılandırma (salt okuma)

**`~/.claude/settings.json`:**
- `SessionStart`, `Stop`, `PreCompact` ve `SessionEnd` için **Global Bridge kurulu**. Komut `C:\Python314\python.exe …\<vault>\.claude\scripts\beyin_v3_bridge.py --vault C:\Users\<kullanici>\OneDrive\Masaüstü\<vault> --state C:\Users\<kullanici>\AppData\Local\Packages\Claude_<paket>\LocalCache\Local\beyin-v3\<anahtar> --harness claude --context-chars 1500 --project-root C:\Users\<kullanici>\OneDrive\Masaüstü` (EncodedCommand ile).
- **`PostToolUse` handler'ı yok.** Bridge, PostToolUse eklenmeden önceki bir sürümle kurulmuş. Bu yüzden dış projelerde düzenleme penceresi açılmıyor ve **Stop receipt hatırlatması hiçbir zaman tetiklenmiyor**.
- Zaman aşımları SessionStart, Stop ve PreCompact için **5 s**, SessionEnd için 3 s. Güncel kod Windows'ta 20 s yazıyor. Windows'ta PowerShell 5.1 soğuk başlangıcı, Python başlangıcı ve OneDrive yolu bu 5 s sınırını zorlayabilir.
- `--project-root` olarak **bütün Masaüstü** seçilmiş. Vault (`<vault>`) `vault_owned` ile atlanıyor. Bu repo (`ikinci-beyin/hamzabeyin`) dahil Masaüstündeki her proje kapsamda; kullanıcının SessionStart'ta receipt komutunu görmesinin nedeni bu.
- State **Claude Desktop'un MSIX paket sanallaştırması** altında (`…\Packages\Claude_…\LocalCache\Local\beyin-v3\…`). Installer paket dışındaki süreçler için gerçek yolu sabitliyor (`install_v3.py` 666-676; `resolve_state` `_in_package_container`). Ancak Claude Desktop sıfırlanır ya da kaldırılırsa bu LocalCache silinebilir. O durumda makineye özel durum kaybolur: öğrenim adayları, hatırlatma işaretleri, dedupe, kullanım sayaçları, hook-done ledger. İndeks yeniden üretilebilir.
- Bridge dışında ilgisiz başka hook'lar da var (`headroom` SessionStart/PreToolUse); bunlar Beyin'e ait değil.
- `settings.json.bak-2026-10-14-beyin-bridge` adlı elle alınmış bir yedek var.

**`~/.codex`:**
- **`~/.codex/hooks.json` yok, yani Codex Global Bridge kurulu değil.** Masaüstündeki projelerde açılan Codex oturumları Beyin'den hiçbir şey almıyor ve hiçbir şey kaydetmiyor.
- `config.toml` içinde global `[features]` bölümünde `hooks` anahtarı yok (yalnızca `js_repl = false`). Vault'un kendi `.codex/config.toml` dosyası proje düzeyinde `hooks = true` ayarlıyor, ancak bu ancak proje güvenildiyse etkili olur.
- Trusted projeler listesinde Masaüstündeki pek çok müşteri ve proje klasörü var (firma ve ürün klasörleri) ve ayrıca `C:\Users\<kullanici>`. Vault yolu ayrı bir girdi olarak görünmüyor. Üst klasör güveninin alt klasörlere geçip geçmediği **doğrulanmadı**.
- `~/.codex/memories/` ve `memories_1.sqlite` var. Bunlar Codex'in kendi yerel hafızası ve Beyin ile **ilişkisiz**; tek doğruluk kaynağı hedefiyle çakışan ikinci bir hafıza adası.
- Global Beyin MCP sunucusu yok (yalnızca `node_repl`).

**Sonuç:** Bugün yalnızca **Claude → vault** yönü kısmen çalışıyor: metaveri ve bootstrap var, düzenleme hatırlatması yok. **Codex dış projelerde tamamen kör.** Paylaşılan bellek fiilen yalnızca vault içinde açılan oturumlarda var.

---

## 8. Hata modları ve teknik borç

### 8.1 Zaman aşımları ve bütçe

- `HOOK_BUDGET = 3.8 s` (POSIX'te 5 s'de öldürülüyor), `SYNC_WAIT = 1.5 s`. Sync daha uzun sürerse bağlam önceki indeksten veriliyor ve uyarı ekleniyor. SQLite kilitliyse read-only `busy_timeout` kalan bütçeye göre kısalıyor.
- Windows'ta güncel kod 20 s yazıyor; kullanıcının bridge'i ise 5 s'de. Zaman aşımında istemci hook'u öldürüyor. Bridge durumunda en kötü sonuç bağlamın boş gelmesi ve checkpoint'in düşmemesi.
- `normal` profilde **her prompt** bir Python worker süreci başlatıyor (kadans 0). Hızlı yazışmada çok sayıda kısa süreç ve sync oluşuyor. `claim_check` ve SQLite kilidi bunu sınırlıyor ama maliyet var.
- Bridge metni `--context-chars` değerini aşarsa sessizce `{}` dönüyor. Kullanıcı hiçbir şey görmüyor ve tanı satırı yok.

### 8.2 Windows, yol ve kodlama

- Komutlar `powershell.exe -NoProfile -NonInteractive -EncodedCommand` ile UTF-16LE olarak kodlanıyor. Böylece `Masaüstü` gibi Unicode yollar ve cmd metakarakterleri güvenli geçiyor. Claude Code Windows hook'ları Git Bash üzerinden çalıştırdığı için launcher yolu `/` ile yazılıyor (`install_v3.py` 289-311). Bunun bedeli Windows'ta her hook'ta ek bir PowerShell 5.1 başlangıcı.
- Encoded komutlar insan tarafından okunamıyor. Bu yüzden "eski makineden kalma stale handler" tespiti ayrı bir kod yolu gerektiriyor (`encoded_script`, #204).
- stdin `utf-8-sig` ile okunuyor. PowerShell 5.1'in BOM'lu JSON'u tolere ediliyor (#336).
- `_safe_replace`: Windows paylaşım ihlallerinde (WinError 5/32/33; antivirüs, indeksleyici, OneDrive) toplam 225 ms'lik 4 deneme yapılıyor.
- **OneDrive riskleri:** Vault OneDrive'da. Files-On-Demand yer tutucularını okumak gecikme yaratıyor; iki makine aynı `Last-Session.md`/`Threads.md` dosyasını aynı anda düzenlerse OneDrive "çakışma kopyası" üretiyor. State vault dışında ve makineye özel olduğu için senkronize edilmiyor; her makine indeksini ayrı kuruyor.
- Global hook'lar mutlak Python yolunu sabitliyor (`C:\Python314\python.exe`). Python güncellenir ya da kaldırılırsa hook sessizce bozuluyor. macOS'ta yollar farklı olduğu için **her makinede ayrı `bridge --install` gerekiyor**.

### 8.3 Eşzamanlı oturumlar

- Kuyruk dosyaları olay başına benzersiz ve atomik. Onaylama (`hook-done`) SQLite `BEGIN IMMEDIATE` altında yapılıyor (Windows'ta çift sayım düzeltmesi). Hatırlatmalar `open("x")` ile tek seferlik.
- Last-Session kart protokolü (oturum başına kart, sahip işareti) çok oturumlu yazımı hedefliyor. Ancak ajan protokole uymazsa ya da `note-edit` beklenen hash ile çakışırsa yazım reddediliyor ve kendiliğinden birleştirme yapılmıyor.
- Paralel oturum bildirimi opt-in. `vault/.presence` altında makineler arası varlık dosyaları tutuluyor (senkronize vault'a yazılıyor).
- Dedupe, süreklilik, context-fill ve hatırlatma durumları harness + oturum anahtarlı. Claude ile Codex arasında **ortak tur durumu yok**; ortak olan yalnızca Markdown ve indeks.

### 8.4 Tasarım boşlukları ve teknik borç

1. **Kalıcılık ajana bağlı.** V2'nin otomatik transcript özetleme yolu (`flush.py`) kaldırıldı. Karar ve sonraki adımlar ancak ajan `AGENTS.md` protokolüne uyup kart, Threads ve receipt yazarsa kalıcı oluyor. Stop hatırlatması **yalnızca dosya düzenlenen** oturumlarda çalışıyor. Danışmanlık türü, kod yazılmayan karar toplantıları hiç yakalanmıyor.
2. **Dış projelerde bağlam yok denecek kadar az.** UserPromptSubmit iletilmediği için tur bazında retrieval yok. Açılışta kişisel ve proje bağlamı yalnızca opt-in `project-context` ile, `project_id` (cwd hash'i) eşleşirse geliyor.
3. **`project_id` cwd hash'ine dayanıyor.** Alt klasör ve makine farkı kimliği bölüyor. Etiket adı ise ad çakışmasına açık (iki farklı müşteride `api` klasörü gibi).
4. **Proje ve şirket hiyerarşisi yok.** Yalnızca düz bir proje adı var. Şirket → proje → repo ilişkisi ve şirket düzeyinde kurallar modellenmemiş.
5. **Öğrenim adayları makineye özel state içinde** (`stage_candidate(state, ...)`). Markdown'a geçmedikleri sürece diğer makinede ve diğer istemcide görünmüyorlar.
6. **Belge ve kod uyumsuzlukları:**
   - `SETUP-ANTIGRAVITY.md` hâlâ V2.3'ü anlatıyor (`avenox-beyin` anahtarı, `render_antigravity_hooks.py`, `agy -p` özetleme, `daily/` oluşumu). V3 installer bu anahtarı siliyor (`data.pop("avenox-beyin")`) ve `beyin-v3` yazıyor.
   - `render_codex_hooks.py` V2'de `.codex/hooks/*.sh` ve `.claude/hooks/*.ps1` dosyalarını bağlıyor; V3 bunu kullanmıyor, dosya yalnızca kalıntı.
   - `template/CLAUDE.md` "session-start hook'u … önceliklendirir" diyor; V3'te bu iş `beyin_v3_hook.py` tarafından yapılıyor (anlam olarak doğru, ama `.claude/hooks/session-start.*` emekli).
   - `scripts/settings.windows.json` `pwsh.exe` (PS7) ve `args` alanını kullanıyor; V3 ise `powershell.exe` 5.1 kullanıyor.
   - `GLOBAL-BRIDGE.md` zaman aşımı değerlerini söylemiyor. Sürüm yükseltmesinden sonra bridge'in yeniden kurulması gerektiğini söylüyor ve bu kodla tutarlı, ama kullanıcının kurulumu bu adımı kaçırmış.
   - `LIVE-CLIENTS.md` canlı kanıtının macOS'a ait olduğunu açıkça söylüyor. Windows'ta Claude ve Codex canlı hook teslimi için ayrı bir canlı kanıt bu kapsamdaki belgelerde görülmedi (yalnızca native CI'dan söz ediliyor).
7. Global ayarlar rollback kapsamı dışında. Vault taşınır ya da yeniden adlandırılırsa global komutlar eski yolu çağırmaya devam ediyor (#618) ve `doctor hook_paths: ok` bunu yakalamıyor.

---

## 9. Genişleme noktaları

### 9.1 Oturum sonunda karar ve sonraki adımların kalıcılığı

- **Hatırlatma tetikleyicisini genişletmek:** `receipt_reminder` bugün yalnızca `.edited` işaretiyle çalışıyor. Buraya bir "karar sinyali" eklenebilir: ilk adımda UserPromptSubmit'te sayılan gerçek tur sayısı (V2'deki prompt-counter mantığı), ikinci adımda Stop'ta transcript kuyruğunda "karar/karar verdik/next step" gibi kalıplar (`beyin_v3_shell_edits._tail` altyapısı hazır). Engelleme yine oturum başına bir kez ve fail-open kalmalı.
- **Hazır uç nokta `beyin.py checkpoint`:** Kart, Threads, öğrenim ve receipt'i tek JSON'da topluyor. Stop ya da context-fill hatırlatma metni ajanı bu komuta yönlendirebilir; `decisions[]` ve `next_steps[]` alanları eklenip `knowledge/decisions/` ve Threads `next_step` alanlarına yazılabilir. Receipt şeması zaten `refs`/`links` taşıyor; `kind: decision` ve `project`/`company` frontmatter'ı eklenmeli.
- **SessionEnd ve PreCompact** bugün yalnızca metaveri yazıyor. Burada ajan yoktur ve model çağrısı da yapılmamalı. Bu yüzden kalıcılık Stop ve context-fill noktalarında kalmalı. PreCompact için Claude'da `decision: block` desteklenmiyor; compact sonrası SessionStart(`source=compact`) açılış bağlamını yeniden veriyor.

### 9.2 Claude ↔ Codex paylaşılan bellek

- Mevcut ortak zemin şunlar: vault Markdown'ı (receipts, companion, knowledge), tek SQLite indeksi (makine başına) ve `receipt_context()` içinde **harness'ten bağımsız en yeni receipt**. Codex'te de aynı hook ve bağlam kodu çalışıyor.
- **Hemen yapılabilecek:** Codex Global Bridge'i kurmak (`bridge --harness codex --install`), Claude bridge'ini PostToolUse ve 20 s ile yeniden kurmak, Codex `[features] hooks` desteğini ve `/hooks` güvenini doğrulamak.
- **Codex Desktop hook teslimi doğrulanmadığı için** istemciden bağımsız ikinci bir kanal gerekli. Önerilen kanal, yalnızca okuyan ve vault kapsamlı bir **Beyin MCP sunucusu** (`context`, `note-read`, `receipt`, `checkpoint` araçları). Codex ve Claude ikisi de MCP'yi global olarak yükleyebiliyor; böylece hook olmasa da aynı kaynağa erişilebilir. Şu an bu kanal yok.
- `AGENTS.md`/`CLAUDE.md` ikilisi: vault içinde zaten `@AGENTS.md` import'u var. Dış projeler için ya global `~/.codex/AGENTS.md` ve `~/.claude/CLAUDE.md` içine kısa bir işaretçi bloğu (Antigravity'deki GEMINI.md deseninin eşi) ya da bridge bootstrap'i kullanılabilir.
- Receipt'teki `harness` alanı kaynak istemciyi gösteriyor. "Claude'da verilen karar Codex'te bulunabilir mi" testi şöyle yapılabilir: Claude'da `receipt --ref knowledge/decisions/X.md`, ardından Codex'te `context "X" --project P`. Bu bir kabul kriteri olarak eklenmeli.

### 9.3 Proje ve şirket bazında bağlam filtreleme

- **Kimlik:** `project_id = sha256(cwd)` yerine taşınabilir bir anahtar kullanılmalı. Seçenekler: git remote URL'si, repo kökündeki `.beyin-project` dosyası ya da `.beyin-projects.json` içinde açık `external_roots` eşlemesi (makineye göre yol listesi → kanonik proje ve şirket). Uygulama noktaları `bridge.origin()` ve `projects.resolve_active_project()`.
- **Hiyerarşi:** `.beyin-projects.json` şemasına `company` alanı ve `🏰 300-Projects/<şirket>/<proje>/` klasör yapısı eklenmeli. Kural seçimi bugün `rules_project` ile tek düzeyde; şirket kuralları için `Kurallar.md` zinciri (global → şirket → proje) `companion.context()` içinde eklenebilir.
- **Retrieval kapsamı:** Bugün cwd'den bulunan proje yalnızca kuralları süzüyor (bilerek). Hedef için `shared_unscoped` benzeri bir politikayla "bu proje + şirket + paylaşılmış global" kapsamı `context_for(project=..., company=...)` parametresi olarak verilmeli. **Diğer şirketlerin kayıtları asla sızmamalı.** Bu, `project_context()` içindeki "başka projelerden yalnızca sayı" kuralının retrieval geneline uygulanması demek.
- **Bridge'de tur bazında retrieval:** Opt-in olarak `UserPromptSubmit` iletilebilir, ama yalnızca proje ve şirket kapsamlı ve `strict=True` olarak. Bugün tasarım bunu kişisel geçmiş sızmasın diye bilerek kapatıyor; kapsam filtresi güvenilir olduktan sonra açılmalı.

---

### Ek: Başlıca dosyalar

- Çekirdek: `template/.claude/scripts/beyin_v3_hook.py`, `beyin_v3_companion.py`, `beyin_v3_continuity.py`, `beyin_v3_dedupe.py`, `beyin_v3_context_fill.py`, `beyin_v3_shell_edits.py`, `beyin_v3_hook_done.py`, `beyin_v3_parallel.py`
- Receipt/checkpoint: `beyin_v3_sync.py` (`receipt`, 1673), `beyin_v3_projections.py` (`latest_receipts` 153, `record_checkpoints` 409, `receipt_coverage` 474), `beyin_v3_checkpoint.py`, `beyin_v3_learning.py`
- Bridge: `beyin_v3_bridge.py`, `beyin_v3_projects.py` (`resolve_active_project` 443)
- Kurulum: `scripts/install_v3.py` (hook kablolama 857-928, AGENTS bloğu 929 ve sonrası, `commands()` 289)
- İstemciler: `beyin_v3_kiro.py`, `beyin_v3_opencode.py`, `beyin_v3_omp.py`, `beyin_v3_pi.py`, `beyin_v3_hermes.py`
- V2 kalıntısı: `template/.claude/hooks/*`, `template/.claude/settings.json`, `scripts/settings.windows.json`, `render_codex_hooks.py`, `render_antigravity_hooks.py`, `antigravity_hooks.py`
