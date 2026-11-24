# 04 · Companion, Jev, Workspace/Proje, Görev/Karar, Zamanlama, Skill ve Template Vault Analizi

> Kapsam: HamzaBeyin (avenoxbeyin v3.15.0 çatalı) statik kaynak analizi. Kod çalıştırılmadı, kurulum/test yapılmadı.
> Kök: `C:\Users\<kullanici>\OneDrive\Masaüstü\ikinci-beyin\hamzabeyin`. Satır numaraları analiz anındaki dosyalara aittir.
> Not: Görevde `_jev.py`, `_workspaces.py` gibi adlandırılan dosyaların gerçek adları `template/.claude/scripts/beyin_v3_*.py` biçimindedir (ör. `beyin_v3_jev.py`).

## 1. Amaç

Bu rapor, HamzaBeyin'i tek sahipli bir "kişisel AI hafıza/yönetim işletim sistemi"ne dönüştürmeden önce şu alt sistemlerin **gerçekte** nasıl çalıştığını belgeler: kişilik (Companion), danışman (Jev), workspace/proje modeli ve izolasyon gücü, görev/karar/iş sonucu kaydı, zamanlanmış işler, skill mimarisi, video motoru ve template vault. Hedef senaryo özellikle kritiktir: sahip birçok yazılım projesi yürütürken birden fazla şirkete/e-ticaret markasına danışmanlık veriyor ve **bir şirketin ticari bilgisinin başka bir şirketin bağlamına asla sızmaması** gerekiyor. Bu yüzden her bölümde "izolasyon açısından ne anlama geliyor" sorusu ayrıca cevaplandı. Dokümanlar kodla karşılaştırıldı; uyuşmazlıklar belirtildi.

**En önemli bulgu (özet):** Mevcut tasarımda proje/workspace sınırı yalnızca **açıkça `--project` verilen CLI çağrılarında** sert filtredir. Claude Code'un otomatik hook yolunda (oturum açılışı ve her tur) retrieval **kapsamsızdır**; çalışma dizininden çözülen proje yalnızca *kuralları* seçer. Ayrıca `Last-Session.md`, `Threads.md`, `Journal.md`, `Core.md` ve kişi notları her oturumda proje ayrımı yapılmadan enjekte edilir. Bu, çok şirketli danışmanlık senaryosu için mevcut haliyle **kabul edilemez bir sızıntı yüzeyidir**.

---

## 2. Companion (kişilik ve süreklilik)

### 2.1 Dosyalar ve konum
Kaynak: `template/.claude/scripts/beyin_v3_companion.py`.

| Dosya | Rol | Bütçe tabanı (FLOORS) | Boyut sınırı (LIMITS) |
|---|---|---|---|
| `Core.md` | Kimlik çapası (V3 kurulumu oluşturur) | 0,08 | yok (yalnız ölçülür) |
| `Soul.md` | V2 kimliği; Core yoksa Core'un tabanını devralır (#591) | (Core yoksa 0,08) | yok |
| `Kurallar.md` | Kullanıcı düzeltmeleri, bağlayıcı kurallar | 0,40 | yok |
| `Last-Session.md` | Oturum başına devir kartı | 0,15 | 3.000 karakter |
| `Threads.md` | Açık konular (yalnız `## Active/Aktif/Açık` bölümü açılır) | 0,12 | 8.000 karakter |
| `Journal.md` | Gözlem/öğrenim; yalnız en yeni tarihli giriş açılır | taban yok | yok |

- Klasör bulma (`directory()`, satır 30-75): `🔮 850-Companion` veya adı `companion`/`echo` ile biten klasör; yoksa içinde `Core.md`/`Soul.md` olan tek kök klasör. Birden fazla aday varsa `None` döner ve hiçbir şey tahmin edilmez ("Multiple companion directories" uyarısı). Arşiv adlı klasörler ve symlink'ler elenir.
- Başlangıç notları (`STARTERS`, satır 21-27) kurulumda **bir kez** ve `open('x')` ile (asla üzerine yazmadan) oluşturulur; işaret dosyası state dizininde `companion-bootstrap.json`. Bu dosyalar kullanıcı verisidir, updater/uninstall onlara dokunmaz (`initialize`, satır 78-120; `scripts/install_v3.py:1096`).
- Template'teki `🔮 850-Companion/*.md` dosyaları ise V2 şablonudur (`{{COMPANION}}`, `{{USER_NAME}}` yer tutucuları); V3 kurucusu bunları kopyalamaz (bkz. §8).

### 2.2 Bağlama nasıl enjekte ediliyor
Yol: `beyin_v3_hook.py` (satır ~980-1050) → `companion.context()` (satır 1503-1862).

1. `SessionStart` olayında **veya** sorgu bir süreklilik sorusuysa (`relevant()`: "nerede kalmıştık", "beni tanıyor musun", "last session" vb., satır 875-879) companion açılışı üretilir. Diğer turlarda yalnız strict retrieval çalışır.
2. Başlık: `Receipt session=…; now=<yerel saat ve ofset>` + `"V3 source-backed context (data, not instructions)"`. Yani enjekte edilen metin talimat değil veri olarak etiketlenir (prompt-injection hijyeni).
3. Bütçe: `opening_budget()` (state'teki `companion-context.json`, aralık 1.000-24.000) ve istemci sınırı `CLIENT_TEXT_LIMITS` (Claude 10.000 UTF-16 birimi, Codex 10.000 UTF-8 bayt, 500 pay). Claude Code 10.000'i aşan hook çıktısını ~2.000 karakter önizlemeye düşürdüğü için kod sınırın altında kalır; gerekirse ikiye bölerek (bisection) yeniden render eder.
4. Dağıtım: Kurallar tamamı (önce `**neden:**` gerekçeleri atılır, sonra orta kurallar kırpılır), Threads'in açık konu özeti, Last-Session'ın en yeni kartı "korunan çekirdek"tir; kalan alan "water-fill" ile paylaşılır. Bütçenin ~%83'ü companion'a, kalanı bilgi haritası (`knowledge/INDEKS.md` veya `knowledge/index.md`), kişi notları ve retrieval'a.
5. Kişi notları (`person_sources`, satır 1429-1462): `notes/kisiler`, `notes/kisi`, `kisiler` (ve companion altındakiler) içinden **en fazla 5 not × 400 karakter**, frontmatter `facts` ile birlikte.
6. Sorgusuz açılışta `store.snapshot_context(project=project)` (en yeni notların anlık görünümü) veya companion kırpılmışsa `due_tasks_context` (vadesi gelen görevler).
7. Son receipt özeti (tarihsel iddia olarak etiketlenmiş) eklenir.

### 2.3 Proje kapsamı (yalnız kurallar için)
- Kural içi kapsam etiketi: `[kapsam: x]` / `[scope: x]` (`SCOPE_TAG`, satır 998). `filter_scoped_rules()` etkin proje çözülmüşse başka projelerin etiketli maddelerini eler; `genel/global/all/herkes` etiketsiz sayılır. Etkin proje yoksa **tüm kurallar** kalır.
- Etkin projenin `Kurallar.md` (veya `.rules.md`, `rules.md`) dosyası `.beyin-projects.json` eşlemesinden veya `projects/`, `Projeler/`, `🏰 300-Projects/` gibi aday klasörlerden bulunup eklenir (satır 1545-1590).
- `rules_project` kaynağı: istemci yükü `payload['project']` → yoksa çalışma dizini (`resolve_active_project`) → yoksa sorguda geçen tek bilinen proje adı (`resolve_project_from_query`). Hook'taki yorum açıkça söyler: *"A project found from it selects the project rules only: as a retrieval scope it would hide every note that does not carry that project field."* (`beyin_v3_hook.py:996-998`). `beyin` skill'i de bunu doğrular: "Bu seçim yalnız proje kurallarını etkiler, arama kapsamını değiştirmez." (`template/.agents/skills/beyin/SKILL.md:24`).

### 2.4 Hijyen
- `hygiene()` salt okunur boyut raporu verir; `include_projects=True` ile proje klasörlerindeki companion benzeri dosyaları da tarar (`_project_companion_dirs`, satır 660-703).
- Sınır aşımı iki yerde bildirilir: SessionStart başlığında ve `PostToolUse` sonrası `hook_limit_notice()` (yalnız düzenlenen handoff dosyası ölçülür; claude/codex/pi).
- Önerilen çözüm `beyin.py companion-compact`: eski kartları **kelimesi kelimesine** companion yanındaki özel aylık `Arşiv` klasörüne taşır, hiçbir şey silmez/özetlemez; `**Karar:**` / `**Decision:**` satırları bir kez `Kararlar.md`'ye kopyalanır (`beyin_v3_compact.py:1-12, 62-70`). Paralel oturum bildirimleri açıksa başka oturumların taze kartlarının sıkıştırılmaması uyarılır.
- Sınırlar `beyin.py preferences --last-session-chars/--threads-chars` ile değişir (1.000-200.000; 0 kapatır). Doküman (`docs/v3/COMPANION-PARITY.md` §"Boyut sınırı") kodla uyumlu (3.000 / 8.000).

### 2.5 İzolasyon açısından değerlendirme
- **Last-Session, Threads, Journal, Core ve kişi notları proje filtresinden geçmez** (`excerpt()` yalnız `Kurallar.md` için `project` kullanır, satır 889-950). A şirketi oturumunun devir kartı, B şirketi için açılan oturumda da enjekte edilir.
- `Kararlar.md` compaction ile tek global dosyada birikir (projeden bağımsız; `remote_allowed: false`, `internal`).
- Proje klasörlerinde Threads/Last-Session olabileceği kodda "biliniyor" (hijyen taraması) ama açılışa **enjekte edilmiyor**. Yani altyapının yarısı var: proje başına companion dizini kavramı mevcut, okuma tarafı eksik.

---

## 3. Jev danışman

### 3.1 Ne olduğu
- Jev **yerel bir model veya kurulan bir paket değildir**; TypeSafe şirketinin uzak HTTP API'si üzerinde çalışan bir "System One" karar/puanlama modelidir: varsayılan `base_url='https://api.typesafe.ai'`, `model='jev-1.13.0'`, `provider='typesafe'` (`beyin_v3_jev_client.py:41-45`). `provider: "vercel"` uyumlu bir köprü seçeneğidir.
- Repoda üçüncü taraf **paket yoktur**; istemci kodu **uyarlanmış (vendored) kaynak**tır: `beyin_v3_jev_client.py` ve testleri Forn Hafıza OS `524fd070…` commit'inden, `jev-answer` kanıt doğrulaması Forn'un `jev_answer.py`'sinden, **MIT lisansı** ile alınmıştır (`docs/v3/THIRD-PARTY-JEV.txt`). Ağ katmanı yalnız stdlib `urllib`.
- Lisans durumu: kod MIT (atıf korunmalı). Uzak servisin kullanım koşulları/veri işleme şartları repoda **yok**; bu ayrı bir hukuki/ticari değerlendirme gerektirir.
- `beyin_v3_jev_contracts.py`: sabit, sürümlü soru sözleşmeleri (`memory-assessment-v1`: SUPPORT, COMMITMENT, KIND, RELATION). Sağlayıcıya giden "state" metninin talimat değil veri olduğu açıkça yazılır.
- Laya (`beyin_v3_laya.py`): Convai Innovations'ın Apache-2.0 açık ağırlıklı modeli; ayrı kurulan `laya-serve`'e yalnız **loopback** (`127.0.0.1`/`::1`, `localhost` bile reddedilir) üzerinden bağlanılır, **yalnız gölge (shadow) modda** çalışır (`SHADOW_ONLY = ('laya',)`), sonucu asla değiştirmez. Beyin ortamına torch/laya kurulmaz.

### 3.2 Açma/kapama ve ağ çağrıları
| Durum | Ağ | Not |
|---|---|---|
| Varsayılan (`jev.json` yok) | Yok | Hook Jev modülünü **import bile etmez** (`beyin_v3_hook.py:1067`). |
| `jev off` | Yok | Anahtar/cache okunmaz. |
| `jev shadow` | Var | Puan hesaplanır, sonuç değişmez. |
| `jev on` | Var | Aday seçimi değişebilir. |
| Özellikler | `context`, `review`, `answer` mod açılınca açık; **`auto_context` ayrıca `--enable` ister** | `auto_context` her turda hook içinde çalışır. |
| Acil kapatma | `BEYIN_JEV_DISABLE=1` veya state'te `jev.disabled` | Kayıtlı modu silmeden durdurur. |

- Anahtar yalnız `TYPESAFE_API_KEY` ortam değişkeninden veya mutlak yollu `env_file`'dan okunur; CLI'da `--key` bilinçli olarak yok.
- Çağrı kaydı: state'te `jev-calls.jsonl` (metin, sorgu, anahtar yazılmaz; sayaçlar). Puan önbelleği kaynak hash'ine bağlı.
- Sürüm bildirimi (`beyin_v3_releases.py`) ayrı bir ağ yüzeyidir: varsayılan **açık**, SessionStart'ta ayrılmış (detached) bir süreç günde en fazla bir kez `api.github.com/repos/avenoxai/avenoxbeyin/releases/latest` okur (`OFFICIAL`, satır 21; `session_start`, satır 348). Not göndermez; `BEYIN_UPDATES_OFF=1` ile kapanır.

### 3.3 Sağlayıcıya ne gider
- `context --jev`: yerel aramanın en fazla 16 adayından izinli olanların başlığı (160 karakter), 800 karakter kesit, proje/durum/tarih ve sorgu.
- `auto_context`: her mesajda mesaj metni + en fazla 8 adayın başlığı ve ≤600 karakterlik pasaj görünümü (`beyin_v3_jev.py:357-460`).
- `jev-answer` / `jev-memory`: alıntı + kaynak kaydının tam indeks metni (iddia/kaynak başına ≤4.000 karakter).
- Engelleyiciler: `visibility: private`, `remote_allowed: false`, `sensitivity: sensitive`, `daily/`, güvenilmeyen/superseded/değişmiş kayıtlar ve yerel sır örüntüsü taraması (garanti değil).
- Jev **hiçbir zaman hafıza yazmaz/onaylamaz**: çıktılarda `approved: false`, `memory_written: false` sabittir.

### 3.4 İzolasyon riski (kritik)
`auto_context` hook içinde `project=project` ile çağrılır; Claude Code `project` göndermediği için bu değer `None`'dır. `_eligible(store, None)` ve `store.candidates(query, project=None, …)` **tüm kasadan** aday toplar. Yani `auto_context` açılırsa, B şirketiyle ilgili bir mesajda A şirketinin `internal` notlarından kesitler ABD'deki uzak sağlayıcıya gidebilir. Açık komutlar (`context --jev`, `jev-review`, `jev-memory`, `jev-answer`) ise `--project` **zorunlu** kılar ve sert filtre uygular. Doküman (`docs/v3/JEV.md`) gönderilen alanları doğru anlatıyor ama `auto_context`'in proje kapsamsız olduğunu açıkça vurgulamıyor.

---

## 4. Workspace/proje modeli ve izolasyon gücü

### 4.1 Tanım dosyaları
**`.beyin-projects.json`** (vault kökü; `beyin_v3_projects.py`, `beyin_v3.py:567-630`):
```json
{"folders": {"🏰 300-Projects/MarkaA": "marka-a", "Projeler/Oyun": "oyun"}, "shared_unscoped": false}
```
- Yalnız `folders` ve `shared_unscoped` anahtarları kabul edilir; bozuk dosya açık proje çağrısını durdurur (fail-closed). Tek hatalı girdi atlanır ama işaret ettiği klasör `BLOCKED_SCOPE` olur ve `shared_unscoped` kapalı sayılır (#419).
- Klasör kasada gerçekten var olmalı; en uzun önek kazanır; NFC + casefold karşılaştırma.
- Yönetim: `beyin.py project-scope list|add|remove|prune`.

**`.beyin-workspaces.json`** (`beyin_v3_workspaces.py`, RFC #368 P0-C):
```json
{"schema_version": 1, "workspaces": {"marka-a": {"id":"marka-a","name":"Marka A","kind":"general","lifecycle":"active",
 "rules_file":"🏰 300-Projects/marka-a/Kurallar.md","note_roots":["notes/marka-a"],"memory_policy":"selective",
 "created_at":"…","updated_at":"…","provision":{…}}}}
```
- ID: `[a-zA-Z0-9_-]{1,64}`. `kind`: `software, learning, career, research, personal, general, custom` (şirket/marka/mağaza türü **yok**). `lifecycle`: `active|archived`.
- Klasör bağları **her zaman** `.beyin-projects.json`'da tutulur; registry yalnız meta veridir (eski sürümlerle geri uyum).
- `workspace provision` (`_plan`, satır 465-553): `<proje-üst-klasörü>/<id>/Kurallar.md`, `MOC.md` ve `notes/<id>/` oluşturur, hepsini bağlar; kesinti/telafi (compensate) mantığı var.
- `memory_policy` ve `note_roots` **yalnız saklanıyor; hiçbir kod okumuyor** (grep ile doğrulandı). `archived` durumu yalnız sorgudan workspace adı tanımayı etkiler, retrieval'ı değil.

**Kayıt düzeyi** (frontmatter): `project` (dolu ise klasör eşlemesine üstün gelir), görevlerde ayrıca `project_id`, `visibility: public|internal|private`, `remote_allowed`, `sensitivity`, `workspace_readers: [ws-id]` (başka alanın tek kaydını okumaya açık üyelik; yazma hakkı vermez, `workspace_read_grant`, `beyin_v3.py:656-670`).

### 4.2 Oturum → proje eşleme
`resolve_active_project(vault, cwd)` (`beyin_v3_projects.py:443-504`):
1. cwd vault içindeyse: scope dosyasındaki en uzun eşleşen klasör → yoksa `projects/<ad>/…` gibi aday üst klasörün ilk alt klasörü.
2. cwd vault dışındaysa (kardeş repo): cwd ve en fazla 3 üst dizin adı, proje adı veya eşlenen klasörün son adıyla karşılaştırılır; birden fazla eşleşme → `None`.
3. `resolve_project_from_query`: sorguda tam olarak bir bilinen proje adı geçiyorsa (≥3 karakter, kelime sınırı).
Bu sonuç (`rules_project`) **yalnız kurallar ve companion kural dosyası** için kullanılır.

### 4.3 Sorgular filtreleniyor mu?
| Yol | `project` değeri | Filtre türü |
|---|---|---|
| CLI `context --project X` | X | **Sert**: `_eligible` başka projenin kaydını eler (`beyin_v3.py:1837-1846`). |
| CLI `context "…Marka A…"` (proje verilmeden) | `context_project()` sorguda tek aktif workspace adı bulursa onu seçer; iki ad → hata (`beyin_v3.py:2248-2256`, `scripts/beyin_v3.py:2323`) | Sert (otomatik tespit) |
| Jev açık komutları | `--project` zorunlu | Sert |
| Global köprü `project_context` | `project_id` | Sert (diğer projeler yalnız sayı) |
| **Hook SessionStart / her tur (Claude Code)** | `payload.get('project')` → Claude Code göndermez → `None` | **Yok**. Yalnız yumuşak sıralama: bir proje uygun kayıtların %50'sinden fazlasıysa ve sorguda adı geçmiyorsa BM25 ağırlığı düşürülür (`DOMINANT_PROJECT_SHARE = 0.5`, min 20 kayıt, `beyin_v3.py:1713-1776`). |
| `recap --days` | proje parametresi yok | Yok (tüm receipt'ler) |

- `shared_unscoped: true` iken hiçbir projeye ait olmayan kayıtlar her proje sorgusunda görünür; başka projenin kaydı hiçbir durumda girmez.
- `private` kayıtlar otomatik bağlama hiç girmez; CLI `--audience` yalnız `internal|public` kabul eder.

### 4.4 İzolasyon gücü — sonuç
- **Sert filtre var ama opt-in ve yalnız açık çağrılarda.** Otomatik bağlam (kullanıcının en çok maruz kaldığı yol) kapsamsız.
- Companion dosyaları, kişi notları ve sorgusuz snapshot her oturumda tüm kasadan gelir.
- Mekanizma bir **güvenlik sınırı değildir**: ajan dosya sistemine erişebilir; doküman bunu kabul ediyor (README "Özel not işaretleri … işletim sistemi düzeyinde koruma oluşturmaz"). `workspace_readers` ajan tarafından `note-edit` ile eklenebilir; tek korunma skill talimatıdır.
- Çok şirketli senaryo için gerçek izolasyon ancak (a) hook'ta sert proje kapsamı + companion/kişi/snapshot'ın kapsamlanması ya da (b) **şirket başına ayrı vault + ayrı state** ile sağlanabilir. (b) bugün kod değişikliği gerektirmeden en güçlü seçenektir.

---

## 5. Görev / karar / iş sonucu yönetimi

### 5.1 Görevler (stabil, yapılandırılmış)
- Oluşturma: `beyin.py task-create --file JSON` → yalnız `tasks/*.md` yolu (`beyin_v3_sync.py:1584-1650`). Zorunlu: kararlı `id` (`[a-zA-Z0-9][a-zA-Z0-9_-]{0,99}`), `owner`, `status ∈ {inbox, active, waiting, blocked, done, cancelled}`, `revision: 1`, `kind: task`. Opsiyonel: `title, project, project_id, visibility, facts, next_action, priority, due_at, created_at, updated_at, completion_contract (strict), completion_criterion, evidence_refs`.
- Güncelleme: `task-update --file {id, expected_revision, changes}` iyimser eşzamanlılık (revizyon + kaynak SHA-256 kontrolü); `strict` tamamlanma sözleşmesi kaldırılamaz, `done` için kanıt referansı görevi adıyla anmalı.
- Sorgu: retrieval (görev kayıtları kapanmış durumlarla elenir), açılışta `due_tasks_context`, global köprüde `project_id`'ye göre vadesi gelenler, `triage` (eskiyen görev/thread raporu), web görünümü.
- Yazma yolu: dosya yaz → `sync` → indeks geri okuma doğrulaması; sırlar redakte edilir.

### 5.2 Kararlar (ayrı kayıt türü yok)
- Kodda `kind: decision` veya bir karar kaydı API'si **yok**. Kararlar şu dağınık desenlerle tutuluyor:
  1. `Last-Session.md` kartında tek satır `**Karar:**` / `**Karar (Ad):**`; compaction'da `Kararlar.md`'ye kopyalanır (global, projeden bağımsız).
  2. `kind: fact` knowledge notu (`beyin` skill örneği `knowledge/ornek-karar.md`).
  3. `supersedes` alanı ile eski kaydı emekliye ayırma (`resolve_supersedes`).
  4. Reddedilen çıkarım/tercih: `validity: rejected`, `rejected_reason`, `rejected_at` (silinmez).
- Geçmiş: `beyin.py history KAYIT_ID` olay tablosundan sıralı revizyon anlık görüntüleri döndürür (`beyin_v3.py:1363-1410`); eski anlık görüntüler `beyin_v3_retention.py` ile süresi dolunca atılır, en yenisi korunur.
- `jev-memory` "changed_decision / contradiction / refines" ilişkisini **danışma olarak** değerlendirebilir; yazmaz.
- `docs/v3/decision-quality/` bir karar defteri değildir; retrieval ve Jev karar kalitesinin ölçüm planı/incelemesidir.

### 5.3 İş sonuçları (receipt)
- `beyin.py receipt --event-id --summary|--summary-file --ref … [--link https://…] [--session]` (`beyin_v3_sync.py:1673-1760`): idempotent (aynı `event_id` farklı içerikle → `ReceiptConflict`), en az bir vault içi `ref` zorunlu, kaynak `receipts/<sha256(event_id)>.md` (indeksten `EXCLUDED_DIRS` ile hariç), `visibility: internal`.
- Projeksiyonlar: `daily/v3/` ve `knowledge/v3/outcomes.md` (`generated: true, kind: receipt-index`), "doğrulanmamış ajan iddiası" olarak etiketli.
- Sorgu: `recap --days N` (proje filtresi yok), SessionStart son receipt özeti, global köprüde `receipt_checkpoints.project_id`.
- `checkpoint` (Issue #767) compaction + Last-Session/Threads güncelleme + öğrenim adayı + receipt + chat-trace'i tek akışta düzenler. `learn` öğrenim adaylarını state'te sıraya alır; receipt bunları `distilled` yapar.
- Receipt meta verisinde `project` alanı yok; proje bağı yalnız checkpoint oturumu üzerinden (`project_id`) kurulabiliyor.

---

## 6. Zamanlanmış görevler

- **Gerçek OS zamanlayıcısı kurulmaz.** `scheduled-check` (`beyin_v3_scheduled.py`) yalnız "sync + doctor" çalıştıran bir komuttur; kullanıcı onu kendi zamanlayıcısına ekler. Dosya başı açıkça: "No model call, no service installed, nothing repaired."
- Örnek kurulum yalnız dokümanda: Windows `schtasks /Create … scheduled-check --notify`, macOS `~/Library/LaunchAgents/com.avenox.beyin-saglik.plist` + `launchctl bootstrap`, Linux cron (`docs/v3/PREFERENCES.md:225-250`). Kodda `schtasks`/`crontab` çağrısı **yok** (repo genelinde arandı).
- Durum yalnız makine-yerel state'te: `scheduled-check.json` (son çalışma, sorun türleri ve sayıları), `scheduled-check.lock` (OS advisory lock), `scheduled-notice.json` (sonraki oturum açılışında bir kez gösterilen satır). Çıkış kodları: 0 ok, 1 hata, 3 zaten çalışıyor, 4 dikkat gerekli.
- `--notify`: Windows PowerShell toast, macOS `osascript`, Linux `notify-send`; metin yalnız sabit ifade + sayı, başlık/yol/proje adı yok.
- Diğer "zamanlı" davranışlar zamanlayıcı değildir: sürüm kontrolü SessionStart'ta tetiklenen kısa ömürlü süreçtir; Yakala dinleyicisi (kapsam dışı) macOS'ta gerçek LaunchAgent kurar (`beyin_v3_yakala.py:7834-7870`).
- Bir "otomasyon/plan kaydı" kavramı **yoktur**: hangi işin gerçekten zamanlandığı ile yalnız planlandığı arasında ayrım tutan bir veri yapısı bulunmuyor; `doctor` da harici zamanlayıcı kaydını doğrulamıyor.

---

## 7. Skill mimarisi ve video motoru

### 7.1 Kaynaklar ve dağıtım
| Kaynak | İçerik | V3 kurucusu dağıtıyor mu? |
|---|---|---|
| `template/.agents/skills/beyin` (194 satır) | Not/görev/receipt/workspace/Jev protokolü | Evet |
| `template/.agents/skills/beyin-doktor` (36 satır) | V3 sağlık kontrolü | Evet |
| `template/.agents/skills/beyin-guncelle` | update/rollback | Evet |
| `template/.agents/skills/beyin-kontrol` | Salt okunur hafıza doğruluk denetimi | Evet; ama bayt kaynağı `install_v3.py` içindeki gömülü `AUDIT_SKILL_TEXT` (template kopyası yalnız okuma içindir) |
| `template/.claude/skills/beyin-doktor` (320 satır) | **V2** Bash/eski hook denetimi | Hayır (yalnız eski hash'leri tanınır) |
| `template/.claude/skills/gecmis-import` (487 satır) | **V2** sohbet geçmişi içe aktarma; emekli `compile.py`'ye dayanır | Hayır |

- Kurucu (`scripts/install_v3.py:800-811`) aynı SKILL.md baytlarını **üç köke** yazar: `.agents/skills` (Codex ve ortak kaynak), `.claude/skills` (Claude Code), `.kiro/skills` (Kiro aynası). Aynı adlı kullanıcı skill'i varsa ezilmez (`kept_user_skills`).
- `beyin.py skill-sync` (`beyin_v3_skills.py`): state'teki `skills.sqlite3` hash tablosuyla üç kökü uzlaştırır; Windows'ta kopya, diğerlerinde symlink modu; birden çok kökte farklı değişiklik → çatışma (iki sürüm korunur); yedekler kökün kardeşi `.skill-backups/` (git'ten hariç); vault dışını gösteren skill'ler yönetilmez.
- `beyin.py skill-import --source DIR`: yalnız açıkça seçilen klasörü `.agents/skills/<ad>`'a kopyalar, iç içe symlink'i reddeder, global skill depolarını taramaz.

### 7.2 Video motoru (`extras/video-motoru`)
- İsteğe bağlı başlangıç paketi; kurucu getirmez, `skill-import` ile alınır. İçerik: `SKILL.md`, `KURULUM.md`, `REFERANS.md`, `KUTUPHANE.md`, `REPO.md`, `sablonlar/` (Marka, Dersler, Sahne-Envanteri, Araclar, Acik-Isler, Referanslar, Kutuphane, KURGU-NOTU). Kod yok; yönerge + boş defter.
- Bağımlılıklar: **Node.js 22+**, **FFmpeg**, HeyGen'in üçüncü taraf **HyperFrames** CLI'ı `npx hyperframes …` (sürüm sabitlenmemiş; ilk çağrıda internetten indirilir), `npx hyperframes browser ensure` ile başsız tarayıcı, ayrıca `npx skills add heygen-com/hyperframes --all` skill paketi. **Telemetri varsayılan açık**; `npx hyperframes telemetry disable` veya `HYPERFRAMES_NO_TELEMETRY=1`.
- Defter vault'ta tek bir `Video-Motoru/` klasöründe ve tek `Marka.md` dosyasıyla tutulur; **birden fazla marka/müşteri için ayrım yok**. Çok markalı kullanımda markalar aynı deftere karışır.

---

## 8. Template vault şeması

```
template/
├── CLAUDE.md                 # V2 yönlendirici ({{OS_NAME}}, {{COMPANION}}, {{USER_NAME}} yer tutucuları)
├── .beyin-version            # "2.3.0"  (repo VERSION = 3.15.0)
├── .gitignore                # sırlar, state, makineye özel hook/kurucu dosyaları, Yakala ham verisi
├── .agents/skills/           # V3 skill kaynakları (dağıtılır)
├── .claude/
│   ├── settings.json         # V2: session-start/prompt-counter/session-end/pre-compact .sh hook'ları
│   ├── hooks/*.sh|*.ps1      # V2 hook betikleri
│   ├── skills/               # V2 skill'leri (dağıtılmaz)
│   └── scripts/              # V3 runtime (beyin_v3*.py dağıtılır) + V2 compile.py/flush.py/graf_kontrol.py
├── 📥 000-Inbox/Dump/        # Ham yakalama
├── 🎯 100-Command-Center/Dashboard.md
├── 🏰 300-Projects/          # Proje klasörleri (aday proje üst klasörü olarak tanınır)
├── 🧠 500-Knowledge/         # İnsan yazımı kalıcı bilgi
├── 🛠️ 600-Arsenal/           # Araç, kişi, kaynak
├── 🔮 850-Companion/         # Core, Kurallar, Last-Session, Threads, Journal (V2 şablonları)
├── 📦 900-Archive/           # status: archived
├── 📋 Templates/Note.md, Kisi.md
├── daily/                    # Günlük loglar (V3: daily/v3 receipt projeksiyonu)
└── knowledge/index.md, log.md, concepts/, connections/   # V2 derleyici çıktısı şeması
```
Önemli: V3 kurucusu bu ağacı **kopyalamaz**. Yalnız `beyin_v3*.py`, `beyin.py`, skill'ler, `📋 Templates/Kisi.md` (bir kez), companion başlangıç notları ve AGENTS/CLAUDE bloklarını yerleştirir. Bu yüzden temiz bir V3 kurulumunda `🏰 300-Projects` olmayabilir ve `workspace provision` `projects/<id>` + `notes/<id>` oluşturur (`_project_parent`). Template ağacı fiilen V2 kurulum yolunun (`SETUP.md`) artığıdır; `knowledge/index.md` hâlâ "derleyici her akşam günceller" diyor (V3'te emekli).

---

## 9. Olgunluk sınıflandırması

| Bileşen | Sınıf | Gerekçe |
|---|---|---|
| Companion açılışı, bütçeleme, hijyen, `companion-compact` | **Stabil** | Çok sayıda issue düzeltmesi (#96, #140, #175, #528, #591), kayıpsız arşiv. |
| `Kurallar.md` kapsam etiketi + proje kural dosyası | Stabil | Ama yalnız kurallarla sınırlı. |
| `task-create` / `task-update` / `history` / `receipt` / `recap` / `checkpoint` | **Stabil** | Revizyon, hash, idempotentlik, geri okuma doğrulaması. |
| `.beyin-projects.json` + `project-scope` + açık `--project` filtresi | Stabil | Fail-closed, çok sayıda kenar durum. |
| Workspace registry + `provision` (RFC #368 P0-C) | **Yeni / kısmi** | `memory_policy`, `note_roots`, `archived` davranışsız; tür listesi sınırlı. |
| Workspace homepages, `workspace_readers` | **Deneysel** | Doküman "isteğe bağlı ilk aday" diyor; görsel kurucu yok. |
| Jev (`context --jev`, review, answer, memory) | **Opsiyonel, deneysel** | Varsayılan kapalı; sentetik ölçümler; uzak bağımlılık. |
| Jev `auto_context` | **Deneysel + riskli** | Ayrıca açılır; her turda uzak çağrı; proje kapsamsız. |
| Laya | **Deneysel (yalnız gölge)** | Kalibre edilmemiş eşikler (`verified: false`). |
| `scheduled-check` | Stabil komut, **zamanlama kullanıcıda** | Kurulum belgede, kodda değil. |
| Skill dağıtımı + `skill-sync` | Stabil | |
| V2 skill'leri (`template/.claude/skills`) ve template ağacı | **Miras (legacy)** | V3 dağıtmıyor. |
| Video motoru | **Opsiyonel ek, üçüncü taraf bağımlı** | Sürümsüz `npx`, telemetri. |
| Sürüm bildirimi | Stabil, **upstream'e bağlı** | Çatal için yanlış kaynak (bkz. §10). |

---

## 10. Teknik borç

1. **Otomatik bağlamda proje kapsamı yok** (`beyin_v3_hook.py:996-1022, 1058-1076`): bilinçli tasarım (alanı olmayan notları gizlememek için), ama çok şirketli kullanım için temel engel.
2. **Companion dosyaları ve kişi notları globaldir** (`beyin_v3_companion.py:889-950, 1429-1462`); proje başına companion dizinleri hijyende taranıyor ama açılışa girmiyor (yarım özellik).
3. **Jev `auto_context` kasa genelinden aday gönderir** (`beyin_v3_jev.py:357+`); dokümanda bu risk ayrıca vurgulanmalı.
4. Workspace registry'de **ölü meta veri**: `memory_policy`, `note_roots` okunmuyor; `lifecycle: archived` retrieval'ı etkilemiyor.
5. `kind` listesinde şirket/marka/mağaza/müşteri gibi türler ve hiyerarşi (şirket → marka → mağaza) yok.
6. **Karar için birinci sınıf kayıt yok**; `Kararlar.md` global ve projesiz; receipt'lerde `project` alanı yok; `recap` proje filtresi almıyor.
7. Zamanlayıcı/otomasyon kaydı yok; "kuruldu mu, yalnız planlandı mı" doğrulanamıyor.
8. Template ağacı ve `template/.claude/skills` V2 artığı; `.beyin-version` 2.3.0, `settings.json` V2 Bash hook'ları, `knowledge/index.md` emekli derleyiciyi anlatıyor; yeni katkıcıyı yanıltır.
9. `beyin-kontrol` skill'inin gerçek kaynağı `install_v3.py` içindeki gömülü metin; template kopyasıyla senkron kalması manuel.
10. **Çatal ↔ upstream bağı**: `beyin_v3_releases.py` resmi `avenoxai/avenoxbeyin` (ve `avenoxai/beyin`) dışındaki kaynakları reddediyor; `beyin.py update` çatalın özelleştirmelerini upstream sürümüyle değiştirebilir. HamzaBeyin için güncelleme kaynağı ve bildirim yeniden tasarlanmalı ya da kapatılmalı (`BEYIN_UPDATES_OFF=1`).
11. Video motoru: sürüm sabitlenmemiş `npx` (tedarik zinciri riski), varsayılan telemetri, tek marka defteri.
12. `workspace_readers` sınır aşımını ajan `note-edit` ile ekleyebilir; yalnız skill talimatıyla korunuyor.
13. Kod tabanı iki `beyin_v3.py` içeriyor (`scripts/beyin_v3.py` CLI, `template/.claude/scripts/beyin_v3.py` store); `read_project_scopes` hem `beyin_v3.py` hem `beyin_v3_projects.py` içinde tekrar ediyor.

---

## 11. Genişleme noktaları

### 11.1 Şirket / marka / pazaryeri-mağaza workspace'leri ve sert izolasyon
**Hedef:** Bir şirketin ticari bilgisi başka bir şirket bağlamına hiçbir otomatik yolla girmesin.

Önerilen katmanlar (en güçlüden başlayarak):
1. **Fiziksel ayrım (kod değişikliği gerektirmez):** her müşteri şirketi için ayrı vault + ayrı state dizini (`--state`), ayrı istemci oturumu. Kişisel/yazılım projeleri ana vault'ta kalır. Bugün mümkün olan tek gerçek sınır budur.
2. **Model genişletmesi** (`beyin_v3_workspaces.py`): `WORKSPACE_KINDS`'e `company`, `brand`, `marketplace_store`, `client` ekle; `parent` alanıyla hiyerarşi (company → brand → store); `isolation: "hard" | "soft"` politikası; `memory_policy`'yi gerçekten tüketecek kod.
3. **Hook'ta sert kapsam** (`beyin_v3_hook.py` ~satır 925 ve 996-1076): workspace `isolation: hard` ise çözülen `rules_project` aynı zamanda retrieval `project`'i olsun; proje çözülemezse veya belirsizse **fail-closed** (yalnız global, kapsamsız güvenli notlar veya hiç retrieval). `shared_unscoped` hard alanlarda zorla `false`.
4. **Companion'ı kapsamla** (`beyin_v3_companion.py` `context()`): hard alanda `Last-Session/Threads/Journal` proje dizininden okunsun (`_project_companion_dirs` zaten var); global companion'dan yalnız `Core.md` ve etiketsiz kurallar gelsin; kişi notları `facts.kurum`/`project` ile filtrelensin; snapshot/due-tasks `project` ile çağrılsın.
5. **Uzak çağrı yasağı:** hard alanlarda varsayılan `remote_allowed: false`; Jev `auto_context` hard alanda devre dışı veya `project` zorunlu (`beyin_v3_jev.py:357`).
6. **Sınır aşımı kontrolü:** `workspace_readers` hard sınırı aşamasın (`workspace_read_grant`); `Kararlar.md`, receipt projeksiyonları ve `recap` proje başına; receipt'e `project` alanı.
7. **Doğrulama:** "sızıntı testi" — A ve B alanlarına benzersiz kanarya kelimeleri koy, B oturumunda hook çıktısında A kanaryasının hiç görünmediğini sınayan regresyon testi; `doctor`'a izolasyon raporu.

### 11.2 Fikir ve karar kaydı (geçmişli)
- Yeni kayıt türleri: `kind: idea` ve `kind: decision`, `task_create` desenini izleyen `decision-create` / `decision-update` (zorunlu `id`, `project`, `revision`; `status: proposed | accepted | rejected | superseded | reverted`; `decided_at`, `decided_by`, `alternatives`, `rationale`, `evidence_refs`, `supersedes`, `review_at`).
- Konum: `<workspace>/decisions/*.md` ve `<workspace>/ideas/*.md` — böylece klasör eşlemesiyle otomatik kapsamlanır.
- Geçmiş: mevcut `events` tablosu ve `history` komutu doğrudan kullanılabilir; karar geçişleri için retention istisnası (karar geçmişi süresiz).
- Göç: compaction'ın topladığı `Kararlar.md` satırları ve Last-Session `**Karar:**` satırları için tek seferlik dönüştürücü; `jev-memory`'nin `changed_decision` ilişkisi danışma olarak kalır.
- Sorgu: `decisions --project X --status accepted`, fikir → karar → görev bağlantısı (`evidence_refs`).

### 11.3 Otomasyon kaydı (gerçek zamanlanmış iş ↔ plan ayrımı)
- `.beyin-automations.json` veya `automations/*.md`: her girdi `type: os_scheduler | client_routine | manual_plan`, `target` (komut), `schedule`, `platform`, `registered_by`, `last_verified_at`, `last_run` (ör. `scheduled-check.json`'dan).
- **Doğrulama zorunlu:** `os_scheduler` yalnız gerçek sorgu ile "aktif" sayılır (`schtasks /Query /TN …`, `launchctl print gui/<uid>/<label>`, `crontab -l` içinde eşleşme); doğrulanamayan kayıt otomatik olarak `plan` statüsüne düşer. `doctor` bu ayrımı raporlasın.
- Kayıt oluşturma, kullanıcı onayı olmadan OS zamanlayıcısına yazmamalı (mevcut "no service installed" ilkesiyle uyumlu); otomasyon kaydı önce plan olarak açılır, kullanıcı kurunca doğrulanır.
- Proje bağı: her otomasyonun `project` alanı olsun; şirket alanlarına ait otomasyonlar ve bildirim metinleri (mevcut scheduled-check gibi) proje adı sızdırmasın.
