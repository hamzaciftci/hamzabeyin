# 01 · Firma (kapsam) izolasyonu: uygulama notu

Kaynak şartname: [MIMARI.md §3](../MIMARI.md). Bu not neyin değiştiğini, upstream dosyalarındaki dikişleri ve test sonuçlarını kaydeder.

## Ne değişti

- **Yeni modül:** `template/.claude/scripts/beyin_v3_kapsam.py`. Yalnız stdlib kullanır. Kayıt defterini okur ve doğrular, kaydın firmasını bulur, kapı kuralını uygular. Metin karartma, companion süzgeçleri ve receipt kapısı da bu modülde.
- **Kayıt defteri yoksa** (`.hamzabeyin.json` yoksa) upstream çıktısı bayt bayt aynı kalır. `store_gate()` `None` döner ve hiçbir dikiş devreye girmez. Bunu test kilitliyor.
- **Bozuk veya okunamayan kayıt defteri fail-closed çalışır.** Firma işareti taşıyan her kayıt gizlenir; firma işareti `firma` alanı ya da `firmalar/` altındaki bir yoldur. Companion `Last-Session.md` ve `Threads.md` içeriği bir uyarı satırıyla değiştirilir. Firma işareti taşıyan ref'leri olan receipt'ler atlanır. `all_firms` bozuk kayıt defterini aşamaz.

### Genel API (diğer mühendisler buna dayanır)

```
REGISTRY_FILE = ".hamzabeyin.json";  class KapsamHatasi(ValueError)
load_registry(vault_root) -> dict              # dosya yoksa {"schema":1,"firmalar":{}}; geçersizse KapsamHatasi
validate_registry(data) -> dict
firm_of_project(registry, project) -> str|None
firm_of_record(registry, record, scope_of=None) -> str|None    # firma alanı → project → klasör
firms_of_record(registry, record, scope_of=None) -> set         # kapının kullandığı tüm işaretler
firm_of_label(registry, label) -> str|None     # Last-Session kart etiketi
is_strict(registry, firm) -> bool              # bilinmeyen firma id'si → True (fail-closed)
allowed(registry, record, active_firm, all_firms=False, scope_of=None) -> bool   # §3.4 tablosu
allowed_fail_closed(record) -> bool;  has_firm_marker(record) -> bool
resolve_active_firm(vault_root, project=None, firma=None) -> str|None   # bilinmeyen firma → KapsamHatasi
store_scope / store_gate(store, project=None, firma=None, all_firms=False) -> Scope|None
vault_scope(vault_root, project=None, firma=None) -> Scope|None         # store'suz (bridge), asla raise etmez
bind_hook_scope(store, vault_root, cwd, project=None) -> firma|None
```

`MemoryStore` artık şu keyword parametreleri alıyor: `retrieve`, `_retrieve`, `candidates`, `snapshot_context`, `due_tasks_context`, `history`, `_eligible` ve `beyin_v3_passage.context_for` için `firma=None, all_firms=False`. `context_for` ile `shared_context` bu parametreleri `**kwargs` üzerinden zaten geçiriyor. CLI'deki `--firma` / `--tum-firmalar` bayrakları doğrudan bu parametrelere bağlanır. Bilinmeyen bir `firma`, `KapsamHatasi` fırlatır (`ValueError` alt sınıfı).

### Kuralın ayrıntıları

- **Kaydın firma işaretleri.** Bir kaydın firması şu kaynaklardan toplanır:
  - Frontmatter'daki `firma` alanı (string ya da string listesi; başka bir tip geçersiz işaret sayılır).
  - `project` alanının firması.
  - `.beyin-projects.json` klasör eşlemesinden gelen projenin firması.
  - Kaynak yolu `Projeler/<proje>/...` gibi geleneksel bir proje klasöründeyse o projenin firması.
  - Kaynak yolu bir firmanın `klasorler` önekiyle eşleşiyorsa o firma (en uzun önek kazanır).
  - Kaynak yolu `firmalar/<id>/` altındaysa `<id>`.
- **Görünürlük kuralı.** Kaydın işaretlerindeki katı firmalar tam olarak `{aktif firma}` ise kayıt görünür. Çelişen iki katı firma işareti taşıyan kayıt iki firmada da görünmez; yalnız `all_firms` ile açılır.
- **Aktif firma nasıl seçilir.** Sırayla:
  1. Açık `firma` parametresi.
  2. Açık `project` parametresinin firması.
  3. Hook'un store'a bağladığı kapsam (`store.kapsam_firma` / `store.kapsam_project`).
  4. Bunların hiçbiri yoksa kapsamsız sayılır. Kapsamsız durumda bütün katı firmalar görünmez.
- **Metin karartma.** Görünür bir kaydın metninde, gizli bir katı firmanın notuna bağlantı veren satırlar teslim edilen metinden çıkarılır. Bağlantı `[[wikilink]]` ya da `.md` uzantılı bir Markdown linki olabilir; satır bir liste maddesiyse girintili devam satırları da çıkar. Kaynak dosyaya dokunulmaz.
  - Kapsadığı yerler: bilgi haritası (`knowledge/index.md`), toplama notları, companion dosyaları ve receipt içeriği.
  - Bağlantının hedefi şu yollarla bulunur: kaynak yolu (`.md` uzantılı ya da uzantısız), not adı, `id`, `title`, `aliases` ve hedefin yol önekleri.
- **Companion (§3.5).**
  - `Last-Session.md`: Kart başlığı `## tarih · etiket · oturum` biçimindedir. Etiket şu kurallarla bir katı firmaya çözülür: bir proje id'siyle aynıysa, `<proje>-` ile başlıyorsa, firma id'siyle aynıysa ya da `<firma>-` ile başlıyorsa. En uzun eşleşme kazanır ve projelere önce bakılır. Başka bir katı firmaya çözülen kartlar düşer.
  - `Threads.md`: Bir `###` bölümünün başlığı ya da ilk gövde satırı başka bir katı firmanın id'sini, `ad`ını (hukuki ek atılmış hâliyle de) ya da proje id'sini içeriyorsa bölüm düşer. Karşılaştırma büyük/küçük harf, Türkçe karakter ve aksan farkını yok sayar. Kapsamsız durumda bütün katı firmaların bölümleri düşer.
  - Bu iki süzgeç, dosyalar normal not olarak retrieval'dan geldiğinde de uygulanır.
  - Aktif firma F ise `firmalar/F/Kurallar.md` ve `firmalar/F/Threads.md` mevcut companion bütçesinin içinde enjekte edilir. Kurallar paylarını kurallarla, Threads paylarını Threads ile paylaşır.
- **Receipt.**
  - SessionStart'ta ref'lerinden biri başka bir katı firmaya ait olan receipt atlanır. Onun yerine uygun olan en yeni receipt gösterilir.
  - Global bridge `project_context`'te aynı kapı hem receipt özetini hem de vadesi gelen görevleri süzer.
- **Hook.**
  - Store oluşturulduktan hemen sonra `_kapsam_bind` çalışır ve aktif firmayı belirler. Sırayla şunlara bakar:
    1. Payload'daki `project`.
    2. `resolve_active_project(cwd)`.
    3. Cwd vault içindeyse yolun firma klasörü.
    4. Cwd vault dışındaysa klasör adı ve en çok 3 ata klasör adı; kayıt defterindeki proje id'leriyle ya da firma id'leriyle karşılaştırılır.
  - Retrieval daraltılmaz; yalnız diğer katı firmalar dışlanır. Hook `all_firms`'ü hiçbir zaman kullanmaz.
  - Kapsam kodunda oluşan her istisna `kapsam_fail_closed` bayrağını açar. Hook çökmez ve açık davranışa düşmez.

## Dikişler (`# HAMZABEYIN:`)

| Dosya:satır | Dikiş |
|---|---|
| `beyin_v3.py:1135` | `_KapsamFailClosed`. Modül yüklenemezken kayıt defteri varsa devreye giren fail-closed kapı. |
| `beyin_v3.py:1375-1422` | `history()` kapısı: hem sınır kaydı hem olay snapshot'ları için. |
| `beyin_v3.py:1457-1499` | `retrieve`, `candidates`, `snapshot_context` ve `due_tasks_context` kwargs'ları. |
| `beyin_v3.py:1539-1550` | `source_snapshot()` kapısı ve karartma. Companion, bilgi haritası ve kişi notları buradan geçer. |
| `beyin_v3.py:1838-1852` | `MemoryStore._kapsam_gate()`. Modülü lazy olarak import eder. |
| `beyin_v3.py:1854-1903` | `_eligible()` kapısı. Görünürlük ve güven kapılarından sonra, proje kapısından önce çalışır. Ardından `redact` uygulanır. |
| `beyin_v3.py:1911-1918` | `_retrieve()` kwargs'ları. |
| `beyin_v3_passage.py:593,608` | Hook'un per-turn strict pasaj araması `_eligible`'a `firma` ve `all_firms` geçiriyor. |
| `beyin_v3_hook.py:203-262` | `_kapsam_bind`, `_kapsam_receipt` ve `receipt_context(store=...)`. Receipt'i atlar ve karartır. |
| `beyin_v3_hook.py:950,1023` | Kapsamı bağlar ve receipt'e store'u verir. |
| `beyin_v3_companion.py:1503,1537,1607` | Last-Session ve Threads süzgeci, firma companion dosyaları. |
| `beyin_v3_bridge.py:112,187-210` | Bridge `project_context` için receipt ve görev kapısı. |

`beyin_v3_continuity.py` ve `beyin_v3_jev.py` değiştirilmedi. İkisi de `store._eligible` / `store._retrieve` üzerinden geçtiği için hook'un bağladığı kapsamı otomatik alıyor. `beyin_v3_web.py` (başka mühendisin dosyası) da `_eligible` kullanıyor; açık `firma` verilmedikçe kapsamsız çalışır, yani katı firmalar gizlenir.

## Bilinen sınırlar

- ~~Kayıt defteri bozukken yalnız `project` alanıyla bağlı not görünür kalır~~ ve ~~receipt özetindeki firma adı yakalanmaz~~: ikisi de aşağıdaki inceleme düzeltmeleriyle kapandı (6 ve 1).
- Proje kimliği taşıyan ama kayıt defterinde ve proje klasörü kalıplarında olmayan bir üst klasör (`work/<proje>/`) firma işareti sayılmaz.
- `Journal.md` girişleri firma süzgecinden geçmez. Yalnız wikilink karartması uygulanır.
- Karartılmış kayıtlarda continuity anchor'ı ve Jev kanıt doğrulaması, kaynak ile metin farklı olduğu için yalnız o kayıt için devre dışı kalır. Bu güvenli tarafta kalan bir bozulma.
- Firma companion dosyaları `firmalar/<id>/` altında aranır, `klasorler` ayarından bağımsızdır.

## Testler

`tests/v3_hb_kapsam_test.py` (29 test) şunları kapsar:

- Kayıt defteri doğrulaması.
- §3.4 tablosu.
- CLI API'de firma A, firma B, kapsamsız ve `all_firms` durumları.
- Tüm retrieval yolları: `retrieve`, `candidates`, `snapshot_context`, strict `context_for`, `history`, `source_snapshot`.
- Karartma.
- Fail-closed davranış.
- Kayıt defteri yokken çıktının bayt bayt aynı kalması.
- Companion kartları, Threads ve firma dosyaları.
- Gerçek hook alt süreciyle SessionStart ve UserPromptSubmit: cwd firma B klasörü, firma B'nin dış reposu, vault kökü, firma A ve payload project.
- Receipt ve bridge kapsamı, bridge `project_context` görev süzgeci dahil.
- Canary testi: `ACMECANARY7F3Q` firma B'de ve kapsamsız çalışmada hiçbir hook çıktısında görünmüyor.

Çalıştırma (izole ortam):

```
HOME=… USERPROFILE=… LOCALAPPDATA=… APPDATA=… PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8 BEYIN_V3_NO_SPAWN=1 \
  python -m unittest tests.v3_hb_kapsam_test
```

Sonuçlar (2026-11-24, Windows, Python 3.14, izole HOME/LOCALAPPDATA/APPDATA/TEMP):

- `tests.v3_hb_kapsam_test`: 29 test, OK.
- Etkilenebilecek mevcut suite'ler 99 modül hâlinde, modül başına ayrı izole HOME ile paralel çalıştırıldı. Dahil olanlar: hook, project_scopes, continuity, bridge, passage, strict, companion, jev, receipt, homepage, usage, dedupe, triage, web, selftest, evidence ve unscoped. Toplam 1402 test; 1401'i geçti, 52'si atlandı.
- Tek hata `v3_homepage_create_test.test_reject_unsupported_private_untrusted_identity_and_symlink`. Bu ortamda Windows symlink oluşturmaya izin vermiyor (`WinError 1314`); kapsam değişikliğiyle ilgisi yok.

## İnceleme düzeltmeleri (2026-11-24)

Bağımsız incelemenin doğrulanmış bulguları. Kayıt defteri yokken çıktı yine upstream ile aynı: receipt baytlarında damga yok, `recap` öğelerinde `firma` anahtarı yok, `doctor` yeni anahtar eklemez.

1. **Receipt damgası (YÜKSEK).** `SyncEngine.receipt` yeni receipt'e yazarken `firma` ve çözülebiliyorsa `project` ekler (`beyin_v3_kapsam.receipt_stamp`). Sıra: ref'lerin tek katı firması (yol ve indeksteki kayıt), yoksa komutun çalışma dizini (`resolve_active_project`, sonra firma klasörü / dış repo adı), yoksa ref'lerin tek açık firması. Atfedilemeyen receipt damgasız kalır. Damga kaynak frontmatter'ında da durur, `_receipt_event` yeniden kurarken okur; tekrar (replay) ilk yazanın baytlarını korur. Kapı: damgalı katı firma receipt'i firması dışında gizlenir. Ek savunma olarak özeti gizli bir katı firmanın id'sini, `ad`ını (hukuki eksiz) ya da proje id'sini anan receipt de (Türkçe katlama, Threads süzgeciyle aynı desenler) kapsamsız ve başka firma bağlamında gösterilmez. Hook oturumunun bağlı kapsamı state'e yazılmadığı için damgada kullanılmaz. Dikişler: `beyin_v3_sync.py` `_hb_receipt_stamp`, `receipt()`, `_receipt_event()`.
2. **`recap` ve `/api/makbuzlar` (YÜKSEK).** `recent_receipts(keep=, redact=, label=)` dikişi kapıyı limitten önce uygular. `recap --firma F` / `--tum-firmalar`; bilinmeyen firma hata verir. Panel varsayılanı kapsamsız kapıdır; sahibi oturumlu panelde `?firma=F` ya da `?tum_firmalar=1` verebilir (bilinmeyen firma 400). Her satır `firma`, `firma_ad`, `kati` rozeti taşır. Kontrol merkezinin toplu görünümü açıkça `all_firms`, firma görünümü o firmanın kapsamıyla çağırır.
3. **`hb` okuma komutları (ORTA).** `karar goster/gecmis` `liste` ile aynı görünürlük işlevinden geçer (`--firma`, `--tum-firmalar`); bozuk kayıt defteri reddedilir. `proje liste` katı firma projelerinin not içeriğini gizler. Denetim: `fikir/arastirma/otomasyon liste` zaten kapılıydı, `otomasyon goster` yok; `guncelle/calisma/dogrula` yazma komutlarıdır ve içerik döndürmez; `proje goster/durum` açık proje kimliğini kapsam sayar, `proje durum` artık receipt'in kendi damgasını ve özetini de denetler.
4. **`notes/<proje>/` (ORTA).** Klasör segmenti kayıt defterindeki projeyse doğrudan firma işaretidir (`.beyin-projects.json` gerekmez). `firmalar/<firma>.md` da o firmanındır.
5. **Kimlik normalizasyonu (ORTA).** `_key`: NFKC, Türkçe katlama (I/İ/ı/i), her Unicode tire `-`. `Firma:`, `FIRMA:`, `proje:`, `Proje:` anahtarları okunur; `firma: "[[acme]]"` bağlantısı çözülür. Normalize edilmiş değeri düz kimlik olmayan proje (`acme-tasima-yonetim/sub`, boşluklu ad) katı-bilinmeyen sayılır: yalnız tam o proje kapsamında ya da `all_firms` ile görünür. Kayıtsız düz kimlik (ör. `duz-proje`) firmasız kalır. Uyarı: kayıt defteri olan bir vault'ta boşluklu proje adları kapsamsız bağlamda gizlenir.
6. **Bozuk kayıt defteri (ORTA).** Her geçerli yüklemede state'e `hamzabeyin-registry-lastgood.json` yazılır (değiştiyse). Kayıt defteri bozulunca kapalı kapsam bu kopyadaki projeleri, `notes/<proje>/` ve proje klasörlerini, `klasorler` öneklerini ve özetteki firma adlarını da gizler. Kopya yoksa `project` alanı dolu her kayıt gizlenir. `beyin.py doctor` çıktısına `hamzabeyin_kapsam` uyarısı eklendi (`scripts/beyin_v3.py`, işaretli). Bridge kapalı kapsamı da aynı kopyayı kullanır.
7. **`hb senkron` (ORTA).** Her çalıştırmada fetch/push öncesi `origin` adresi ve `remote.origin.pushurl` kayıtlı uzakla karşılaştırılır; GitHub deposu `gh` ile yeniden sorulur (PUBLIC → ret; `gh` varken doğrulanamayan → ret, kurulumda bilinçli onay verilmediyse). Push'tan hemen önce adres tekrar denetlenir. Ret çıkışı 1, durum `reddedildi`.
8. **Senkron klasörleri (DÜŞÜK).** `hb` ve kontrol merkezi Google Drive (`My Drive`, `Google Drive`, `GoogleDrive-<hesap>`), pCloud, Nextcloud, ownCloud, MEGA, Box, Synology Drive ve Syncthing (`.stfolder` içeren ata klasör) tanır.
10. **Gizli bilgi süzgeci (DÜŞÜK).** `şifre/sifre/parola/password/passwd/pwd` anahtar-değer çiftlerinin değeri `[sifre]` olur; boşluk ya da tireyle gruplanmış TCKN checksum doğrulanarak `[TCKN]` olur.
11. **Bağlantı karartma (DÜŞÜK).** Başlıklı Markdown bağlantısı `[t](yol.md "başlık")`, `<a href="...">`, referans tanımı `[t]: yol.md` ve gizli firmayı anan serbest başlıklı `[[wikilink]]` satırları da düşer.
12. **İşaretler (DÜŞÜK).** `beyin_v3_update.py` silinen `OFFICIAL` sabitinin yeri ve `scripts/beyin_v3.py` belge URL satırları `# HAMZABEYIN:` taşır.

Testler: `tests/v3_hb_inceleme_test.py` (her bulgu için en az bir regresyon testi); `v3_hb_kayit_test` `karar goster/gecmis` beklentisi yeni kapıya göre güncellendi.
