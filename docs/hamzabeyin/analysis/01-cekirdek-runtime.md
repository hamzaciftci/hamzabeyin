# 01 · Çekirdek V3 runtime, CLI motoru ve Markdown veri modeli

> Kapsam: `template/.claude/scripts/beyin_v3.py` (motor), `scripts/beyin_v3.py` (CLI), `scripts/beyin_entry.py` (kurulu `beyin.py`), `beyin_v3_sync.py` (yazma yolu; kapsam dışı listelenmemiş ama çekirdeğin parçası), `beyin_v3_index/_notes/_projections/_passage/_references/_evidence/_mutation/_preferences/_learning/_memory_assessment/_dedupe/_lint/_hygiene/_compact/_retention/_audit/_selftest/_usage/_parallel/_secrets/_exclusions`, `_portalock.py`, V2 kalıntıları (`compile.py`, `flush.py`, `graf_kontrol.py`, `tests/fixtures/v3/legacy-v2`) ve ilgili dokümanlar.
> Yöntem: yalnız statik okuma (v3.15.0). Hiçbir test, installer ya da komut çalıştırılmadı. Satır numaraları bu sürüme göredir.

---

## 1. Amaç

V3 çekirdeği, Obsidian vault'undaki **Markdown dosyalarını tek doğruluk kaynağı** kabul eden, modelsiz ve ağsız (Python stdlib, 3.11+) bir yerel hafıza motorudur. Görevleri:

1. Vault'u tarayıp her `.md` dosyasını bir **record**'a çevirmek ve vault dışındaki SQLite indeksine yansıtmak (`sync`).
2. Ajanların (Claude Code, Codex, Antigravity, Hermes, OpenCode, OMP, Kiro, Pi, DSH) aynı fonksiyonla **kaynaklı bağlam** çekmesi (`context`, hook'larda strict pasaj araması).
3. Ajan yazılarını **kooperatif kilit + niyet journal'ı + atomik replace + readback** ile güvenli yapmak (`note-create`, `note-edit`, `task-create`, `task-update`, `receipt`).
4. Oturum sonuçlarını idempotent **receipt**'ler olarak kaydetmek ve bunları `daily/v3/` ile `knowledge/v3/outcomes.md` görünümlerine yansıtmak.

"Bilgi damıtma" (V2'deki derleyici) artık motorda yok; bunu aktif ajan `beyin` skill'i ile yapar. Motor deterministiktir: semantik çıkarım, embedding veya otomatik görev tamamlama yapmaz.

---

## 2. Gerçek çalışma mantığı

### 2.1 Üç katmanlı giriş zinciri (hangi dosya "kurulu giriş"?)

| Kurulu yol (vault'ta) | Repo kaynağı | Rol |
| --- | --- | --- |
| `beyin.py` | `scripts/beyin_entry.py` | Kullanıcı/ajan girişi. `.beyin-runtime.json`'dan state yolunu okur, insan/JSON çıktı biçimler, `update/rollback/recover`, `yakala`, `web` komutlarını kendisi dağıtır (`beyin_entry.py:906-1040`). Varsayılan komut `doctor`. |
| `.claude/scripts/beyin_v3_cli.py` | `scripts/beyin_v3.py` | argparse CLI + dispatch (`parser()` `scripts/beyin_v3.py:1104-1385`, `main()` `:1433`). Kurulumda yeniden adlandırılır (`install_v3.py:852`). |
| `.claude/scripts/beyin_v3.py` | `template/.claude/scripts/beyin_v3.py` | Asıl motor: `MemoryStore`, sıralama, paketleme (`load_engine()` `scripts/beyin_v3.py:361-371` bitişik dosyayı ya da repo içi template'i yükler). |

`install_v3.py:797-799` vault köküne `beyin.py`, `.beyin-runtime.json` (`{"state": "<mutlak yol>", "schema": 1}`) ve `.beyin-version` yazar. İki "beyin_v3.py" aynı dosya değildir; `MODULE-BOUNDARIES.md:14` de bunu doğrular.

### 2.2 State konumu (vault dışı, makineye özel)

`default_state()` (`scripts/beyin_v3.py:18-27`, motorda `beyin_v3.py:52`):
- Windows: `%LOCALAPPDATA%\beyin-v3\<sha256(resolved_vault_path)[:16]>`
- macOS: `~/Library/Application Support/beyin-v3/<hash>`
- Linux: `$XDG_STATE_HOME` veya `~/.local/state/beyin-v3/<hash>`

`main()` state'in vault içinde olmasını reddeder (`scripts/beyin_v3.py:1478-1479`); `MemoryStore` de aynı kontrolü yapar (`beyin_v3.py:1145-1146`) ve dizini `0700`, DB'yi `0600` yapar. DB `metadata.vault_root` ile vault'a **bağlıdır**; başka vault ile açılırsa `runtime belongs to another vault` (`beyin_v3.py:1181-1187`). `resolve_state()` (`scripts/beyin_v3.py:122`) senkronize vault'ta başka OS'tan gelen pin'i (C:\ yolu POSIX'te vb.) yerel varsayılana düşürür.

### 2.3 İndeks: SQLite ama **FTS yok**

`MemoryStore.__init__` şeması (`beyin_v3.py:1170-1180`):

```sql
records(id TEXT PRIMARY KEY, payload TEXT NOT NULL)      -- record JSON blob
receipts(id TEXT PRIMARY KEY, payload TEXT NOT NULL)
metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL)      -- vault_root, last_sync_time, ...
events(sequence INTEGER PK AUTOINCREMENT, event_type, record_id, revision, record)
```

Sync ek tablolar açar: `markdown_sources`, `markdown_task_revisions` (`beyin_v3_sync.py:528-529`), `source_signatures` (`:452`), `receipt_view_*` (projections), `receipt_checkpoints`, `hook_done_ledger`. Repoda `fts5`/`VIRTUAL TABLE` **hiç yok** (grep ile doğrulandı). Arama tamamen Python'da:

- `_records()` her sorguda tüm `records` satırlarını JSON olarak okur (`beyin_v3.py:1797`).
- `_eligible()` (`:1811-1856`) her kayıt için görünürlük/güven/proje kapısı uygular ve **her kaynak dosyayı diskten okuyup SHA-256'sını** indeksteki `source_sha256` ile karşılaştırır (`:1848-1852`); değişmişse `stale_count`.
- Tokenizasyon: ASCII-fold + Türkçe sonek kırpıcı (`_stem` `:791`), stopword listesi (`:971`), tire bileşikleri, yazım hatası toleransı (`difflib`, yalnız non-strict, `:1949-1970`). Token sayıları `<state>/token-counts.json` (`_CountCache` `:908`) içinde önbelleğe alınır.
- Sıralama:
  - **Açık sorgu (`context` komutu)**: Okapi BM25 (k1=1.5, b=0.75) stem sayıları üzerinde + başlık/ad eşleşmesi (+20), vadesi gelmiş görev (+50), kapalı görev (−50); eşitlikte `updated_at` (`_weighted_rank` `:1668-1700`).
  - **Hook'un per-turn strict yolu**: `beyin_v3_passage.py` Markdown bloklarını (~900 karakter, 200 örtüşme) puanlar; en az 2 ortak terim, eşik `FLOOR=0.20`, kapsama tavanı 4 terim (`beyin_v3_passage.py:40-54`, `context_for` `:592-656`). Pasaj indeksi `<state>/passages.json` (JSON, ≤64 MiB, değişen kayıtlar için yeniden tokenleştirilir, soğuk inşa 1 sn dilimlerle). Hata olursa not düzeyindeki strict yola düşer (`beyin_v3.py:1212-1221`). `daily/` ve `receipts/` varsayılan olarak hariç.
  - Opt-in `retrieval.json` (state): `strict_floor`, `strict_exclude`, `strict_keep`, `unscoped_min_shared`, `unscoped_dominant_weight` (`beyin_v3.py:1700-1738`).

**Yeniden inşa:** İndeks türetilmiş veridir. `sync` (sinyal önbelleği ile artımlı), `sync --full` (hepsini oku). Install/update/rollback imzaları geçersiz kılar. State silinirse ilk sync her şeyi baştan yazar; receipt'ler `receipts/*.md` kaynaklarından geri alınır (`beyin_v3_sync.py:1708-1716`).

### 2.4 Yazma yolu (hafıza nasıl kaydedilir)

Tüm kaynak yazıcıları aynı iskeleti izler (`beyin_v3_sync.py`):

1. **Doğrulama** (kilitten önce): UTF-8 (CESU-8/yalnız surrogate red), kaynak adı (`validate_source_name`), yol hedefi kuralları:
   - `note-create`: yalnız `notes/` veya `knowledge/` altı (`beyin_v3_sync.py:1495-1496`); `kind: task` yasak, `receipt/generated` yasak.
   - `task-create`: yalnız `tasks/` altı, kararlı `id`, `owner`, `status ∈ {inbox,active,waiting,blocked,done,cancelled}` zorunlu (`:1584-1611`).
   - `note-edit`: herhangi bir insan notu, `expected_sha256` önkoşulu ile (`beyin_v3_notes.py:703+`).
   - Dizin index dışlamasında veya "hassas" klasördeyse reddedilir (`_refuse_excluded` `:1364`).
2. **Gizli bilgi filtresi** (`_protect`, yalnız `secret_filter: true` ise; **varsayılan kapalı**, `beyin_v3_preferences.py:11-15`).
3. **Kilit sırası**: vault-yerel OS kilidi `.beyin-note-write/writer.lock` (Windows `msvcrt` bayt-0, POSIX `flock`; `beyin_v3_notes.py:371-466`) → (gerekirse companion kilidi) → SQLite `BEGIN IMMEDIATE`. Farklı state köklerini kullanan istemcileri de serileştirir. Zaman aşımı 15 sn. (`_portalock.py` yalnız V2 betiklerinde kullanılır.)
4. **Niyet journal'ı** (`_intent` `:1373-1387`): `<state>/markdown-journal/<sha(source)>.json` = `{source, old_hash, content, kind, event?}` atomik yazılır, sonra kaynak `atomic()` ile değiştirilir (`:78-103`: tmp + fsync + `os.replace`, Windows paylaşım ihlalinde 4 kez geri çekilme, dizin fsync denemesi).
5. **Tam `sync()`** çağrılır; yeni record indekste aranıp **readback** yapılır (kaynak hash'i ve baytlar niyetle aynı mı). Uyuşmazlık `RevisionConflict`.
6. Çökme kurtarma: sonraki `sync` `_recover` (`:986-1034`) journal'ı tekrar oynatır; dosya `old_hash` ise yazar, ne eski ne yeni ise `.diverged` olarak saklar ve conflict bildirir.
7. **İdempotency**: `note-create/note-edit --idempotency-key` → `.beyin-note-write/idempotency/<hash>.json` (≤256 kayıt, ≤7 gün; `beyin_v3_notes.py:26-27`, `MARKDOWN.md:108-112`).
8. **Görev revizyonu**: `task-update` beklenen revizyonu karşılaştırır, frontmatter'ı kanonik JSON olarak yeniden yazar, gövdeyi korur (`:1389-1455`). Strict completion contract: `done` için kanıt `evidence_refs` ve kanıt dosyasında görev ID'si (ilk 1 MiB) şart.

**Receipt** (`receipt()` `:1673-1754`): `receipts/<sha256(event_id)>.md` deterministik dosya, frontmatter `{kind: receipt, event_id, harness, refs, visibility: internal, created_at, session?, links?}`, `refs` vault içinde var olmalı. Aynı `event_id` + aynı içerik = idempotent; farklı içerik = `ReceiptConflict`. Ardından `MemoryStore.submit_receipt` (`beyin_v3.py:1411-1439`) `receipts` tablosuna yazar; öğrenme adaylarını `distilled` yapar, kullanım sayacını artırır. Projeksiyon modülü bunları `daily/v3/YYYY-MM-DD.md` ve `knowledge/v3/outcomes.md` görünümlerine (`generated: true`, `kind: receipt-index`) render eder (`beyin_v3_projections.py:861-867`); bu görünümler indekslenmez, elle düzenlenirse karantinaya alınır.

**Hook yolu** (`beyin_v3_hook.py`): kısa hook'lar yalnız metadata'yı `<state>/hook-queue/<sha>.json` kuyruğuna yazar (`enqueue_event` `:569-596`; prompt metni yazılmaz). Arka plan worker'ı (`Popen`, `:840`) `drain_queue` ile `SyncEngine.sync()` çalıştırır, sonra olayları `hook-done/`'a taşır ve 7 günden eskileri `hook_done_ledger` tablosuna sıkıştırır; bakım modunda `beyin_v3_retention.maintain` (olay snapshot'ları: kayıt başına ≤10 ve ≤30 gün).

**Çevrimdışı mutasyon kuyruğu** (`beyin_v3_mutation.py`): opt-in, `<state>/mutation-queue.jsonl` + `mutation-queue-settings.json`; eylemler `note_create, note_update, task_create, task_update, receipt`; replay'de vault bağlama özeti kontrol edilir; çakışma `.sync-conflict-*.md` semantiğiyle izole edilir. Varsayılan kapalı.

**Düşük seviye `ingest`**: `MemoryStore.ingest` yalnız SQLite'a yazar, Markdown'a değil (`beyin_v3.py:1329-1342`). `markdown_sources` içinde olmadığı için sync onu silmez; ama kaynak hash'i tutmazsa retrieval'da stale sayılır. Ana akış için kullanılmamalı.

### 2.5 Recall / bağlam paketleme ve boyut sınırı

`pack_context()` (`beyin_v3.py:2129-2193`) bütçeyi **önce rezerve eder, sonra harcar**:
- Bütçe = serileştirilmiş `record + citation` JSON karakteri (token değil). Varsayılan `context`: `--limit 5 --budget-chars 8000`. Hook: tercih `context_chars` (normal profil 5000, aralık 1000-12000; `beyin_v3_preferences.py:11-31`), açılış için ayrı `companion-context-chars` (1000-24000).
- 1. kaynak: max(`TOP_CONTEXT_TEXT`=1100 karakter, bütçenin %40'ı) korunur; sonrakiler en az `MIN_CONTEXT_TEXT`=150 karakterlik taban ister, kısa (≤500) metinler bütün sığarsa bütün alınır (`:2038-2042`). Taban sığmayan kaynak atlanır.
- Kırpma sorguya en uygun bloğun etrafında ortalanır (`_locate_matching_passage` `:2061`, `_clip_to` `:2097`), `[truncated]` işareti ve `text_truncated: true`.
- `pack_widened` (`:2196`) artan bütçeyle aynı notun ikinci pasajını ya da "extension"larını yalnız bütün sığarsa ekler.
- `render_context` (`:2297-2345`) hook zarfını bütçe altına sokana kadar yeniden paketler; `_delivery_view` defter alanlarını (`source_sha256, revision, visibility, supersedes, workspace_readers...`) zarftan çıkarır.
- Çıktı alanları: `records, citations, abstained, truncated, omitted_count, used_chars, budget_chars, stale_count` (+ `context` komutunda `unmatched_terms`).
- Oturum içi tekrar bastırma (opt-in `context-dedupe.json` / `BEYIN_V3_CONTEXT_DEDUPE=1`): `<state>/session-delivery/` (`beyin_v3_dedupe.py`).

### 2.6 Proje / workspace kapsamı (izolasyon açısından kritik)

- Bir record'un projesi: frontmatter `project` alanı **önceliklidir**; yoksa `.beyin-projects.json` `folders` haritasında en uzun eşleşen klasör (`record_scope` `beyin_v3.py:638-653`). Hatalı girdiler "blocked" olur, `shared_unscoped` kapanır (fail-closed, `:567-632`).
- `.beyin-projects.json` şeması: `{"folders": {"<vault-relative klasör>": "<proje>"}, "shared_unscoped": false}`; başka anahtar reddedilir.
- `.beyin-workspaces.json`: workspace metaverisi (ad, `kind ∈ software/learning/career/research/personal/general/custom`, lifecycle, kural dosyası, provision durumu); klasör bağları yine `.beyin-projects.json`'dan türetilir (`beyin_v3_workspaces.py:31-56`).
- `workspace_readers: [ids]` bir kaydı başka bir workspace'e **salt-okuma** üyeliğiyle açar (`workspace_read_grant` `:656-676`); `private` için asla.
- **Kapsam yalnız `project` açıkça verildiğinde uygulanır**: `_eligible` içinde yorum "Read only for an explicit project: the per-turn hook path passes none" (`beyin_v3.py:1827-1828`). `context` komutu `--project` yoksa sorguda tam bir workspace adı geçerse onu seçer (`context_project` `:2248-2256`, `scripts/beyin_v3.py:2322-2323`); birden fazla ad geçerse hata, hiç geçmezse **tüm vault**.
- Hook: `project = payload.get('project')` (`beyin_v3_hook.py:925-926`). Claude Code/Codex bu alanı göndermez; cwd'den bulunan proje yalnız **kural dosyası** (`rules_project`) seçer, retrieval kapsamı yapmaz (`beyin_v3_hook.py:995-1012`, yorum: "as a retrieval scope it would hide every note that does not carry that project field"). Sonuç: **per-turn otomatik bağlam, `private` olmayan tüm projelerden not enjekte edebilir.**
- Global bridge (vault dışı repolar) per-turn bağlam enjekte etmez; yalnız SessionStart'ta bootstrap + opt-in, `project_id` (cwd hash) ile kapsanmış son receipt/vadesi gelen görevler (`beyin_v3_bridge.py:1414-1442`, `project_context` `:151`).

### 2.7 Görünürlük, güven ve hassas klasörler

- `visibility ∈ public | internal | private` (varsayılan internal). `context --audience` yalnız `internal|public` kabul eder (`scripts/beyin_v3.py:1284`); yani `private` hiçbir CLI bağlamına girmez. Jev uzak danışmanına `private` ve `remote_allowed: false` gitmez (`beyin_v3_jev.py:122-124`).
- `kind/status/trust: untrusted` veya `trusted: false` asla bağlama girmez.
- **Hassas klasör adı otomatik dışlama** (`SENSITIVE_WORDS`, `beyin_v3.py:116-135`): yol bileşenlerinden biri `kasa, sifre, parola, kimlik, finans(al), musteri, vergi, fatura, maas, ozel, gizli(lik), private, secret, password, credential` (+ Türkçe çoğul/iyelik ekleri) içerirse klasör **taranmaz, indekslenmez, yazılamaz**. Danışmanlık için "Müşteriler/" gibi bir klasör adı tüm müşteri notlarını hafızadan sessizce düşürür.
- Retired status önekleri (`superseded, archived, deprecated, arşiv, eski, emekli, geçersiz` ...) varsayılan olarak bağlamdan düşer; `supersedes` ID/yol/benzersiz ad ile eski notu emekli eder.

---

## 3. Veri modeli ve klasör şeması

### 3.1 Record (indekste)

Sync bir `.md` dosyasını `record = dict(frontmatter, source=<vault-relative>, text=<gövde>)` olarak üretir (`beyin_v3_sync.py:951-953`). **Bilinmeyen frontmatter anahtarları korunur** ve record'a geçer.

| Alan | Kaynak / varsayılan | Not |
| --- | --- | --- |
| `id` | frontmatter; yoksa `md-` + sha256(relative path)[:24] | Dosya taşınınca ID değişir (açık `id` taşınmaya dayanır). Yinelenen ID → hepsi karantina. |
| `kind` | `note` | Bilinen: `note, task, receipt, receipt-index, inference, preference, fact, person, untrusted`; skill örneklerinde `chat_trace`. |
| `text` | gövde | Frontmatter okunmaz. |
| `source`, `source_sha256` | motor | Taze kontrolü için. |
| `revision` | 1 | Sync değişen kaynakta "effective revision"ı artırır. |
| `visibility` | `internal` | `public/internal/private`. |
| `project`, `status`, `updated_at` | opsiyonel string | `updated_at` yoksa `updated/modified/last_modified/date_modified` ISO veya TR tarih biçimlerinden türetilir (`beyin_v3.py:1258-1287`). |
| `facts` | `{}` | Arama metnine JSON olarak eklenir. |
| `supersedes` | `[]` | ID/yol/`[[link]]`/benzersiz ad. |
| `title`, `aliases`, `tags` | opsiyonel | Ad eşleşmesi bonusu. |
| `validity`, `rejected_reason`, `rejected_at` | inference/preference için | Reddedilen çıkarım bağlama girmez. |
| `review_at`, `due_at`, `owner`, `priority`, `next_action`, `completion_contract`, `completion_criterion`, `evidence_refs` | görev/not | doctor/triage raporları. |
| `workspace_readers`, `remote_allowed`, `trust/trusted` | erişim kapıları | `GATE_KEYS` iç içe (nested) olamaz (`beyin_v3_sync.py:190-201`). |

**Frontmatter ayrıştırıcı** (`parse` `beyin_v3_sync.py:204-287`): JSON nesnesi (kanonik) veya sınırlı YAML (düz skalerler, tek seviye liste/eşleme, satır içi liste, `tags/aliases` virgül listesi). Çok satırlı skaler, iç içe koleksiyon, anchor vb. → uyarı ve dosya indekslenmez (sessiz kayıp yok, `status: degraded`). Git çakışma işaretli dosya reddedilir. Motor yazarken frontmatter'ı **JSON** olarak render eder (`render` `:290`); Obsidian YAML'ını JSON'a çevirebilir.

**Tarama kuralları** (`_scan` `:869-970`): gizli dosya/dizinler, `node_modules`, `receipts`, `__pycache__`, symlink'ler, hassas adlı klasörler, `agents.md, claude.md, skill.md, setup*.md ...` atlanır; kullanıcı `<state>/index.json` `excluded_dirs` ile ad bazlı dışlama ekler (`knowledge`, `notes`, `tasks` ve companion klasörü korumalı, `beyin_v3_index.py:27`). `xxx 2.md` / tarih damgalı kopyalar dosya senkron çakışması olarak raporlanır.

### 3.2 Vault klasörleri (template)

| Klasör | Rol |
| --- | --- |
| `notes/`, `knowledge/` | Motorun `note-create` ile yazabildiği tek iki kök. `knowledge/concepts/`, `knowledge/connections/`, `knowledge/index.md`, `knowledge/v3/outcomes.md` (üretilmiş), `knowledge/conversations/YYYY-MM.md` (chat-trace), `knowledge/v3/selftest.json`. Kişiler: `notes/kisiler/<ad>.md`, `kind: person`. |
| `tasks/` | `task-create`'in tek kökü. |
| `receipts/` | `<sha(event_id)>.md` receipt kaynakları (taranmaz, ayrıca okunur). |
| `daily/`, `daily/v3/` | Receipt günlük görünümleri (üretilmiş) ve V2 günlükleri; strict yoldan hariç. |
| `🔮 850-Companion/` | `Core.md, Kurallar.md, Last-Session.md, Threads.md, Journal.md`, compact sonrası `Kararlar.md` + aylık özel arşiv. |
| `🏰 300-Projects/<proje>/` | Proje notları ve proje `Kurallar.md`'si; workspace provision burada açar. |
| `🎯 100-Command-Center`, `🧠 500-Knowledge`, `🛠️ 600-Arsenal`, `📥 000-Inbox/Dump`, `📦 900-Archive`, `📋 Templates` | İnsan düzeni; ayrıca indekslenir ama motor buraya `note-create` ile yazmaz (yalnız `note-edit`). |
| `.beyin-note-write/` | Vault-yerel yazar kilidi ve idempotency journal'ı (git/bulut dışında tutulmalı). |

Vault kökündeki yapılandırma dosyaları: `.beyin-preferences.json` (yalnız `auto_sync, interval_minutes, context_mode, context_chars, secret_filter`; **bilinmeyen anahtarı reddeder**), `.beyin-daily-layout.json`, `.beyin-projects.json`, `.beyin-workspaces.json`, `.beyin-exclusions.json`, `.beyin-runtime.json`, `.beyin-version`.

### 3.3 State dizini içeriği (makineye özel)

`memory.sqlite3` (indeks), `markdown-journal/`, `hook-queue/`, `hook-done/`, `hook-health.json`, `hook-error.json`, `passages.json`, `token-counts.json`, `retrieval.json`, `index.json`, `note-usage.sqlite3`, `secret-filter.sqlite3`, `secret-patterns.txt`, `learning-state.jsonl`, `mutation-queue.jsonl`, `device.json`, `session-delivery/`, `session-markers/`, `receipt-reminders/`, `context-dedupe.json`, `parallel-sessions.json`, `project-context.json`, `context-fill.json`, `companion-limits.json`, `jev.json`, `.cache/jev/`, `release-cache.json`, `update-journal.json`, `v3-install.json`, `yakala/`, `web/`. Not: yeni anahtarlar `.beyin-preferences.json` yerine state'e konur çünkü eski sürüm bilinmeyen tercihi reddeder (rollback güvenliği deseni, ör. `beyin_v3_parallel.py`, `beyin_v3_mutation.py` docstring'leri).

---

## 4. Veri akışı

```
           ┌────────────── Markdown vault (tek doğruluk kaynağı) ──────────────┐
  insan ──▶│ notes/ knowledge/ tasks/ 🏰 projeler 🔮 companion ...  receipts/  │
  Obsidian │                                                     daily/v3 (gen)│
           └───────▲──────────────────────────────┬────────────────────────────┘
                   │ atomic replace (journal)     │ os.walk + parse + sha256
 ajan CLI ──▶ beyin.py ─▶ beyin_v3_cli.py ─▶ SyncEngine ──BEGIN IMMEDIATE──▶ memory.sqlite3
  (note-create/edit, task-*, receipt)            ▲  (records/events/receipts/metadata)
                                                 │
 hook (SessionStart/Prompt/Stop/...) ─▶ hook-queue/*.json ─▶ worker drain_queue ─▶ sync
        │
        └─▶ (read-only store) context_for(strict) ─▶ passages.json ─▶ pack/render ─▶ istem zarfı
 `beyin.py context "q" [--project P]` ─▶ sync ─▶ _eligible(kapılar + sha) ─▶ BM25 ─▶ pack_context
```

1. **Yaz**: Ajan CLI çağırır → doğrulama → kilit → journal → atomik yazım → tam sync → readback → (receipt ise) projeksiyon görünümleri.
2. **İndeksle**: Elle/Obsidian düzenlemeleri bir sonraki sync'te (hook worker, `context`, `doctor` değil — doctor salt okunur) birleşir. Silinen kaynak `delete` olayı üretir.
3. **Hatırla**: Prompt hook'u strict pasaj araması (kapsamsız) → bütçeli zarf. Açık `context` komutu önce sync yapar, sonra BM25. SessionStart companion dosyalarını + kural dosyasını + son receipt'i bütçeyle yükler.
4. **Bakım**: retention (olay snapshot'ları), `state-compact` (VACUUM), `companion-compact` (Last-Session/Threads arşivleme + `Kararlar.md`).

---

## 5. CLI komut envanteri

Hepsi `python3 beyin.py <komut> ...` (Windows `py -3`). `--json` makine çıktısı; terminalde insan çıktısı varsayılan. Kaynak: `scripts/beyin_v3.py:1119-1385` ve `scripts/beyin_entry.py:963-1002`.

| Komut | Amaç (tek satır) |
| --- | --- |
| `doctor` (varsayılan) | Salt okunur sağlık: hook, indeks, state boyutu, görev/validity/review/supersedes raporları. |
| `init` | State'i başlatır; hook/servis kurmaz. |
| `sync [--full] [--recover-views]` | Markdown'u indekse uzlaştırır. |
| `recover-views` | Çakışan receipt görünümlerini arşivleyip değişmez receipt'lerden yeniden üretir. |
| `skill-sync` / `skill-import --source DIR` | Proje-yerel ortak skill'leri uzlaştırır / tek skill içe aktarır. |
| `scheduled-check [--notify]` | OS zamanlayıcısı için sync + doctor; model çağrısı yok. |
| `hook-reconcile [--force]` | Bayat hook yollarını yedekleyerek düzeltir. |
| `recap [--days|--since|--until] [--limit]` | Son kaynaklı sonuçları (receipt) okur. |
| `triage [--stale-days] [--digest-days]` | Inbox, bayat görev/thread, haftalık bilgi özeti. |
| `audit [target] [--threshold] [--min-shared] [--limit]` | Yakın kopya, bayatlık, durum çelişkisi (danışma). |
| `preferences ...` | Profil, auto-sync, bağlam modu/bütçesi, secret filter, daily layout, hijyen, inbox raporu, index dışlama, paralel oturum, dedupe, Hermes platformları. |
| `companion-compact [--dry-run]` | Eski Last-Session/Threads girdilerini birebir arşive taşır; kararları `Kararlar.md`'ye kopyalar. |
| `state-compact [--dry-run]` | Retention + temp temizliği + VACUUM (vault'a dokunmaz). |
| `chat-trace status|on|off|write|backfill` | Opt-in kısa sohbet kontrol noktaları (transkript saklamaz). |
| `ingest --file` | Ham JSON record'u doğrudan SQLite'a (Markdown'suz, düşük seviye). |
| `note-create --file [--idempotency-key] [--evidence-ref]` | `notes/` veya `knowledge/` altında yeni not (üzerine yazmaz). |
| `note-read SOURCE [--sha-only] [--must-exist]` | İnsan notunu ve bayt SHA-256'sını okur. |
| `note-edit --file` | `expected_sha256` önkoşullu hedefli düzenleme / tam içerik. |
| `homepage-create --file` | Workspace ana sayfası oluşturur/bağlar. |
| `task-create --file` / `task-update --file` | `tasks/` altında görev; beklenen revizyonla güncelleme. |
| `feedback TARGET ok|wrong|stale [--session]` | Sunulan not için yerel geri bildirim sayacı. |
| `checkpoint --file [--dry-run]` | Birleşik oturum devri: compact + kart + Threads + aday + receipt (+chat-trace). |
| `mutation-queue --enable|--disable|--enqueue|--list|--replay|--clear-applied|--retry|--dismiss` | Opt-in çevrimdışı mutasyon kuyruğu. |
| `devices --detect|--plan|--apply [--level solo|phone]` | Opt-in çoklu cihaz düzeni. |
| `context QUERY [--project] [--audience] [--status] [--limit] [--budget-chars] [--no-sync] [--jev]` | Kaynaklı bağlam getirir. |
| `jev status|off|shadow|on`, `jev-audit`, `jev-review`, `jev-memory`, `jev-answer` | Opsiyonel uzak/yerel danışman (varsayılan kapalı). |
| `receipt --file | --event-id --summary(-file) --ref [...] [--link] [--session]` | İdempotent kaynaklı receipt. |
| `history RECORD_ID` | Kaydın revizyon snapshot'ları (önce sync). |
| `project-scope list|add|remove|prune [--folder --project --shared-unscoped]` | `.beyin-projects.json` yönetimi. |
| `selftest [--questions] [--mode] [--add-question ...]` | Vault-yerel salt okunur retrieval testi. |
| `ingest-server [--host 127.0.0.1] [--port 8484] [--token]` | Mobil yakalama için yerel HTTP inbox (token opsiyonel). |
| `bridge --harness ... --install|--uninstall|--print-config --project-root` | Vault dışı repolar için global hook köprüsü. |
| `learn --candidate|--list|--resolve` | Damıtma öncesi öğrenme adayı defteri. |
| `workspace list|create|inspect|connect|disconnect|archive|unarchive|plan|provision` | Workspace kayıt defteri. |
| `lint [--folder]` / `moc [--folder] [--file]` | Kırık wikilink/yetim raporu / MOC notu üretimi. |
| `update [--check|--package|--metadata-only|--dismiss]`, `rollback`, `recover` | Resmî release güncelleme ve geri alma (`beyin_entry.py`). |
| `yakala ...`, `web ...` | Opsiyonel yakalama aracı ve yerel web görünümü (`beyin_entry.py:963-970`). |

### Ortam değişkenleri

| Değişken | Etki |
| --- | --- |
| `LOCALAPPDATA` / `XDG_STATE_HOME` | Varsayılan state kökü. |
| `CLAUDE_CODE_SESSION_ID`, `PI_SESSION_ID` | CLI yazısını oturumun edit penceresine bağlar (`mark_session_edit`, `scripts/beyin_v3.py:38`). |
| `BEYIN_V3_NO_RECEIPT_REMINDER=1` | Bu işaretlemeyi kapatır. |
| `BEYIN_V3_SKIP=1`, `BEYIN_V3_INTERNAL` | Hook/bridge'i tamamen atlatır (iç alt süreçler, no-memory). |
| `BEYIN_V3_NO_SPAWN=1` | Worker/release alt süreci başlatmaz. |
| `BEYIN_V3_CONTEXT_DEDUPE=1` | Oturum içi bağlam tekrarı bastırma. |
| `BEYIN_V3_FILTER_HARNESS_TURNS=0` | Sentetik (insan yazmamış) tur filtresini kapatır. |
| `BEYIN_JEV_DISABLE=1`, `TYPESAFE_API_KEY`, `TYPESAFE_BASE_URL`, `LAYA_API_KEY` | Jev danışmanı. |
| `BEYIN_UPDATES_OFF=1` | Sürüm bildirimleri kapalı. |
| `BEYIN_INGEST_TOKEN` | `ingest-server` Bearer token. |
| `BEYIN_VAULT` | Hermes eklentisinin vault yolu. |
| `CODEX_HOME`, `CLAUDE_CONFIG_DIR`, `CLAUDE_PROJECT_DIR` | İstemci yapılandırma yolları (installer/bridge). |
| `BEYIN_MODEL_RUNNER`, `BEYIN_INVOKED_BY`, `BEYIN_FAKE_NOW/HOUR` | Yalnız V2 `compile.py/flush.py/antigravity_hooks.py` ve testler. |

---

## 6. Diğer modüllerle ilişki

- **Hook katmanı** (`beyin_v3_hook.py`, `_hook_done`, `_continuity`, `_companion`): motoru read-only `MemoryStore` olarak açar, strict `context_for` çağırır, yazımları kuyruğa bırakır. Bütçe 3.8 sn (`HOOK_BUDGET`).
- **Projections** (`beyin_v3_projections.py`): receipt görünümleri, kapsama/eksik receipt (`receipt-gaps.json`), karantina; sync transaction'ı içinde çalışır.
- **Passage + Evidence** (`_passage`, `_evidence`): strict pasaj indeksi; `PackedContext.evidence` hash bağlı aralıklar (zarfa girmez).
- **Notes** (`_notes`): kilit, `note-read/edit`, idempotency, UTF-8 doğrulama; companion/compact/homepages aynı kilidi kullanır.
- **Preferences/Exclusions/Index**: vault-yerel taşınabilir ayarlar vs. makine-yerel state ayarları.
- **Learning/Memory assessment/Audit/Dedupe/Usage/Parallel/Selftest/Lint/Hygiene/References/Retention/Compact/Secrets**: çevresel, çoğu opt-in veya salt okunur; hiçbiri sıralama çekirdeğini değiştirmez (yalnız usage sayar, dedupe filtreler).
- **Workspaces/Projects/Homepages**: kapsam dosyalarını yönetir; motor `read_project_scopes` ile okur.
- **Jev** (`_jev`, `_jev_client`, `_laya`): opsiyonel yeniden sıralama/danışma; kaynak yetkisi yerelde kalır.
- **Installer/Updater** (`install_v3.py`, `beyin_v3_update.py`, `_releases`): yönetilen dosya listesi `beyin_v3(?:_[a-z]+)*.py` deseniyle sınırlı (`MODULE-BOUNDARIES.md:34-37`) — yeni modül adları bu desene uymalı.

---

## 7. V2/V3 ve olgunluk sınıflandırması

### 7.1 V2 kalıntıları (aktif değil)

| Dosya | Durum |
| --- | --- |
| `template/.claude/scripts/compile.py`, `flush.py` | V2 özetleyici/derleyici (Claude CLI'ye model çağrısı). `install_v3.py:26-28,716` bunları `LEGACY_RUNNERS` olarak tanır ve stok hash'leriyle eşleşirse **emekli eder**; özelleştirilmişse `kept_legacy` ile korunabilir. |
| `template/.claude/hooks/*.sh|*.ps1`, `template/.claude/settings.json` | V2 hook'ları. V3 kendi hook'larını `.claude/settings.local.json`'a yazar; stok V2 girdileri emekli edilir (`install_v3.py:895`). |
| `_portalock.py` | Yalnız V2 (`compile.py`, `flush.py`, `antigravity_hooks.py`) kullanır. V3 kilidi `beyin_v3_notes.vault_locked`. |
| `graf_kontrol.py` | V2 wikilink/yetim tarayıcısı; V3 karşılığı `beyin_v3_lint.py` (`lint`, `moc`). |
| `tests/fixtures/v3/legacy-v2/2026-08-29/` | V2 dosyalarının dondurulmuş kopyası; `tests/v3_install_legacy_test.py:29` geçiş/emekli etme testi için. |
| `docs/v3/local-runtime-architecture.md` | Var olmayan `.claude/hooks/vault_runtime/engine.py` yollarına atıf yapıyor; V3 öncesi bir prototipin tarihsel denetimi. Güncel kodu tarif etmez. |
| `docs/v3/public-architecture.md` | V2 (`flush.py/compile.py`) denetimi; tarihsel. |

Template, V2 dosyalarını hâlâ taşıyor (eski `SETUP.md` akışı ve installer hash tanıma için); V3 kurulumunda çalıştırılmazlar.

### 7.2 V3 olgunluk

| Sınıf | Parçalar | Gerekçe |
| --- | --- | --- |
| **Stabil** | `MemoryStore` şeması ve vault bağlama, `SyncEngine.sync/_scan/parse/render/atomic`, niyet journal'ı + kurtarma, note kilidi, `note-read/edit/create`, `task-create/update` (revizyon + strict contract), `receipt` + projeksiyon, BM25 `context`, `pack_context/render_context`, visibility/untrusted/supersedes/validity kapıları, `.beyin-projects.json` açık-proje kapsamı, `preferences`, `doctor`, `recap`, `history`, retention/`state-compact`, `companion-compact`, update/rollback/recover | Çekirdek sürüm kapısı, ayrıntılı sözleşme dokümanları, çok sayıda test (sync 5, passage 4, triage 8 vb.), geriye uyumluluk notları. |
| **Stabil ama ayarlı/opt-in** | Strict pasaj yolu (varsayılan açık ama kalibrasyonu sezgisel, `retrieval.json`), secret filter (varsayılan kapalı, kapsamı sınırlı — kendi docstring'i "not exhaustive"), dedupe, parallel notice, hygiene sinyalleri, chat-trace | Bilinçli varsayılan kapalı; eşikler gerçek bir vault üzerinde kalibre edilmiş (yorumlar `beyin_v3.py:1757-1765`). |
| **Deneysel** | RFC #368 paketleri: `learn`, `workspace` (provision dahil), `lint`/`moc`, `checkpoint`, `mutation-queue`, `devices`, `homepage-create`, `ingest-server`, `audit`, `jev*` (Laya yalnız gölge), unscoped dominant-project ayarları | Yeni, tek/az test dosyası (mutation 1, checkpoint 1, devices 1, ingest_server 1), docstring'lerde "prototype/opt-in/first step"; bazıları dokümanda "off by default because they cost recall". |
| **Doğrulanmamış** | Gerçek Windows+macOS çoklu makine senkronu (OneDrive/iCloud) altında kilit/journal davranışı, büyük vault'ta (binlerce not) per-turn gecikmesi, `local-runtime-architecture.md` iddiaları | `MARKDOWN.md:76` "same-machine cooperative protocol, not distributed"; bu analizde hiçbir test çalıştırılmadı. |

---

## 8. Sınırlamalar ve teknik borç

1. **Ölçeklenme**: FTS/inverted index yok. Her `context`/hook turu tüm `records` JSON'ını okur ve **her uygun kaynak dosyayı diskten okuyup SHA-256 hesaplar** (`beyin_v3.py:1848-1852`). Her yazım (`note-create`, `receipt`...) tam `sync()` tetikler (stat önbellekli de olsa `os.walk` tüm vault). OneDrive üzerindeki bir vault'ta (kullanıcının kurulumu `OneDrive\Masaüstü`) bu dosya okumaları "files on demand" indirmelerini tetikleyebilir. Çok müşterili büyük vault'ta en büyük performans riski.
2. **İzolasyon yumuşak**: Proje kapsamı yalnız açık `--project` ile uygulanır; per-turn hook kapsamsızdır (`beyin_v3_hook.py:925`, `beyin_v3.py:1827`). Frontmatter `project` klasör haritasını ezer, yani yanlış etiketlenmiş bir not başka müşterinin kapsamına girebilir. `shared_unscoped: true` atanmamış notları tüm projelere açar. Tek sert duvar `visibility: private` (ki o zaman not hiç bağlama girmez) ve hassas klasör adları.
3. **Hassas ad dışlaması tuzağı**: "musteri/finans/fatura/ozel/gizli" içeren klasör adları sessizce indeks dışı kalır; danışmanlık klasör adlandırması bu listeyle çakışmamalı (ya da kasıtlı kullanılmalı).
4. **ID'nin yola bağlı olması**: Açık `id` yoksa taşıma/yeniden adlandırma yeni kayıt demek; geçmiş (`history`) eski ID'de kalır. Hygiene modülü bu yüzden otomatik taşıma yapmıyor.
5. **Tek tablo, JSON blob**: `records.payload` sütunsuz; proje/kind/tarih sorguları için SQL index yok, dashboard gibi tüketiciler tüm tabloyu Python'da süzmek zorunda.
6. **Tercih dosyası katı**: `.beyin-preferences.json` bilinmeyen anahtarı reddeder; yeni ayarlar state'e dağılmış (≈20 küçük JSON). Ayar otoritesi parçalı.
7. **YAML alt kümesi**: Obsidian'ın iç içe/çok satırlı YAML'ı dosyayı indeks dışı bırakır (uyarıyla). Motor yazarken JSON frontmatter üretir; Obsidian'da görünüm farkı.
8. **Kilit kapsamı**: Obsidian, OneDrive istemcisi veya düz dosya yazıcıları kilide katılmaz; hash kontrolü ile replace arasında yarış penceresi kalır (`MARKDOWN.md:60,76`). Çoklu makinede `.beyin-note-write/` senkron edilmemeli.
9. **Kod boyutu ve tekrar**: `beyin_v3.py` 2345, `beyin_v3_sync.py` 1754, `beyin_v3_yakala.py` 13518 satır; `default_state`, `atomic`, `_safe_replace` birden çok kopyada (CLI, motor, hook). `MODULE-BOUNDARIES.md` ayrıştırmayı henüz "kabul edilmemiş" olarak işaretliyor.
10. **Secret filter varsayılan kapalı** ve desen tabanlı; danışmanlık verisi için yeterli bir veri sınıflandırması değildir.
11. **Bütçe karakter bazlı**, token değil; Türkçe metinde token oranı farklı olabilir.
12. **Doküman sapması**: `local-runtime-architecture.md` ve `public-architecture.md` güncel kodu yansıtmıyor; `RUNTIME.md` "Project filtering is exact" der ama hook yolunun kapsamsız olduğunu yalnız kod yorumunda belirtir.

---

## 9. Kişiselleştirme için genişleme noktaları

Ana ilke: tasarım zaten **"bilinmeyen frontmatter korunur + kapılar `_eligible`'da toplanır + yeni ayarlar state'te/yeni vault-yerel JSON'da yaşar + modül adı `beyin_v3_<ad>.py`"** desenine dayanıyor. Fork etmeden genişletmek bu desene uymak demek.

### 9.1 Şirket/proje başına sert izolasyon

Hedef: Müşteri A notu, müşteri B bağlamına (otomatik ya da açık) **hiçbir yoldan** girmemeli.

1. **Veri katmanı**: Her müşteri için tek kök klasör, ör. `🏢 400-Clients/<client-id>/...` (adında hassas kelime olmamalı), ve `.beyin-projects.json` `folders` eşlemesi. `shared_unscoped: false` kalmalı.
2. **Yeni zorunlu alan**: frontmatter `tenant: <client-id>` (veya `scope: client:<id>`). Bilinmeyen alan olduğu için sync bozulmadan record'a geçer.
3. **Tek kapı noktası**: `MemoryStore._eligible()` (`beyin_v3.py:1811`) her yolun (BM25 `_retrieve`, strict `beyin_v3_passage.context_for` `:604`, `snapshot_context`, `history`, `rejected_matches`, Jev havuzları) ortak kapısıdır. Buraya, `project` verilmemiş olsa bile **"aktif tenant"** kuralı eklenir:
   - Aktif tenant yoksa: `tenant` alanı taşıyan (veya tenant klasöründeki) kayıtlar **hariç** (fail-closed). Sadece paylaşılan/kişisel kayıtlar görünür.
   - Aktif tenant varsa: yalnız o tenant + açıkça paylaşılmış kayıtlar.
   - Klasör ve alan çelişirse (`record_scope` frontmatter'ı öncelediği için) **reddet**; kapsamı hem klasör hem alan aynı olmalı.
4. **Aktif tenant'ı belirleme**: hook'ta şu an yalnız `rules_project` için kullanılan `resolve_active_project(vault, cwd)` (`beyin_v3_hook.py:1003-1007`) sonucu, tenant haritasında ise retrieval `project`'ine de verilir. Vault dışı müşteri repoları için bridge `origin()`'in `project_id`'si (`beyin_v3_bridge.py:73-83`) bir `tenant` eşlemesiyle bağlanabilir. Claude Code ve Codex aynı hook kodundan geçtiği için iki istemci de aynı kuralı alır.
5. **Yazma kapısı**: `note-create`/`task-create`/`receipt`, aktif tenant varken başka tenant'ın klasörüne veya `refs`'ine yazmayı reddetmeli (`_refuse_excluded` `beyin_v3_sync.py:1364` yanına `_refuse_cross_tenant`). Receipt `refs` farklı tenant'lara karışmamalı (projeksiyon görünümleri de tenant'a göre bölünebilir; `daily/v3` şu an vault-geneli).
6. **Uzak çıkış**: Jev'e giden havuzda tenant notları için `remote_allowed: false` varsayılanı (`beyin_v3_jev.py:122`).
7. **Daha sert seçenek**: müşteri başına **ayrı vault** (DB zaten vault'a bağlı, `metadata.vault_root`) + paylaşılan bilgi için okuma-yalnız ikinci vault. En güçlü izolasyon budur ama tek "doğruluk kaynağı" isteğiyle çelişir; tek vault + `_eligible` kapısı önerilen yol.
8. Kanıt: `selftest` sorularına (`knowledge/v3/selftest.json`) çapraz-tenant "sızmamalı" vakaları eklenip regresyon testi yapılır.

### 9.2 Karar / fikir / otomasyon kayıt türleri

Motor `kind`'e göre özel davranış yalnız `task`, `receipt`, `inference/preference`, `untrusted` için uygular; diğer `kind` değerleri sıradan not gibi indekslenir. Bu yüzden yeni türler **şema değişikliği gerektirmez**:

- `kind: decision` — alanlar: `id` (kalıcı, ör. `dec-2026-11-24-xyz`), `status: proposed|accepted|superseded|rejected`, `decided_at`, `project`/`tenant`, `supersedes`, `evidence_refs`, `review_at`. `supersedes` ve retired status (`superseded`) mevcut mekanizmayla eski kararı bağlamdan düşürür; `review_at` doctor/triage'da görünür. Mevcut `**Karar:**` satırları → `Kararlar.md` (`beyin_v3_compact.py:69-71`) ile köprü kurulabilir.
- `kind: idea` — `status: open|parked|promoted|dropped`, `review_at`; fikir göreve dönünce `task-create` + `supersedes`.
- `kind: automation` — `trigger`, `schedule`, `owner`, `runtime` (claude/codex/os-scheduler), `last_run_at`, `health`, `secrets_ref` (değer değil, referans). `scheduled-check` deseni (state'e yazar, vault'a değil) otomasyon sağlık durumunu tutmak için örnek.
- Yazma yolu: `note-create` yalnız `notes/` veya `knowledge/` kabul ettiği için ya `notes/decisions/`, `notes/ideas/`, `knowledge/automations/` kullanılır ya da `SyncEngine.note_create`'teki kök kontrolüne (`beyin_v3_sync.py:1495`) yeni kökler eklenir. Tür doğrulaması için `task_create` deseninde (`:1584-1611`) `record_create(kind, ...)` yardımcısı + yeni CLI alt komutu (`decision-create`, `idea-create`, `automation-register`) eklenebilir; modül adı `beyin_v3_records.py` gibi updater desenine uymalı.
- Okuma: `--status` filtresi (`_allowed_statuses`) zaten var; `kind` filtresi `context` JSON parametrelerine eklenebilir. Dashboard için `records` tablosunu taramak yerine sync sonrası türetilmiş bir `kind_index` (yeni tablo veya `<state>/records-by-kind.json`) üretmek mantıklı.

### 9.3 Müşteriler arası paylaşılan hafıza (fork etmeden)

- **Mevcut mekanizma**: `workspace_readers: [ws-a, ws-b]` tek bir kanonik kaydı başka workspace'lere salt-okuma açar (`beyin_v3.py:656-676`); `private` olamaz. Paylaşılan bilgi (genel metodoloji, şablonlar, kişisel tercihler) `🧠 500-Knowledge/` veya `knowledge/` altında tenant'sız tutulur.
- Önerilen kural: tenant'sız kayıt = "global paylaşılan"; tenant'lı kayıt yalnız kendi tenant'ında; tenant'lı bir kaydın başka tenant'a açılması **yalnız** `workspace_readers` ile ve yalnız `kind ∈ {fact, decision}` + `visibility: internal` + belki `shareable: true` gibi açık bayrakla. Müşteriye özgü veri (isimler, rakamlar) otomatik olarak paylaşılmaz.
- "Damıtılmış ders" akışı: müşteri notundan genelleştirilmiş, anonim bir `knowledge/concepts/...` notu üretmek (ajan işi) ve `evidence_refs` ile kaynağa bağlamak; ancak paylaşılan notun `evidence_refs`'i tenant klasörünü işaret ettiğinde, `note_evidence_refs` hassas klasör kontrolüne benzer bir **tenant sızıntı kontrolü** eklenmeli (metadata bağlamla birlikte teslim edilir, `MARKDOWN.md:114`).
- Claude Code + Codex tek kaynak: ikisi aynı `beyin.py`/hook kodunu ve aynı state'i kullanır (`shared_context` `beyin_v3.py:2259-2263`, harness seçimi sıralamayı değiştirmez); ek iş gerektirmez. Farklı makinelerde (Windows+macOS) state makineye özel kalır, vault senkronlanır; `.beyin-note-write/` ve state hiçbir zaman senkron klasöre konmamalı.

### 9.4 Diğer küçük kancalar

- Ayar: yeni anahtarları `.beyin-preferences.json`'a değil, vault-yerel yeni bir JSON'a (`.beyin-tenants.json`) ya da state'e koymak (rollback güvenliği).
- Web dashboard: `beyin_v3_web.py` zaten `cli` nesnesini alıyor (`beyin_entry.py:967-970`); kayıt türü indeksleri oradan okunabilir.
- Performans: `_eligible`'daki tam dosya hash'ini `source_signatures` stat önbelleğine dayandırmak (sync'in zaten güvendiği imza) per-turn maliyeti en çok düşürecek değişiklik; ancak tazelik garantisini zayıflatır, testle doğrulanmalı.
