# 02 · Düzeltmeler: gizlilik filtresi, Yakala güveni ve kapsamı (HB-03, HB-04, HB-14)

> Kaynak bulgu: `01-upstream-baseline-denetimi.md`. Satır numaraları bu düzeltmeden sonraki
> `template/.claude/scripts/` dosyalarına aittir. Bütün test verileri uydurmadır; TCKN, IBAN ve kart
> numaraları testte geçerli sağlama ile üretilir ve kimseye ait değildir.

## 1. HB-03 · Sır ve kişisel veri filtresi

### Ne değişti

| Değişiklik | Yer |
|---|---|
| Yeni kategori `pii` (varsayılan açık): TCKN (resmî sağlama), IBAN (ülke uzunluğu + mod-97, TR dahil 80 ülke), etiketli VKN ve etiketli TCKN, kredi kartı (Luhn + kart ağı öneki ve uzunluğu: Visa, Mastercard, Amex, Troy, Discover, JCB, UnionPay, Diners), Türk telefonları (`+90`, `0090`, `0`, parantezli alan kodu, `5xx xxx xx xx`) | `beyin_v3_secrets.py:95-266` (`PII_PATTERNS` 247) |
| Doğrulamalı eşleştirici `_Checked`: aday regex + doğrulayıcı. Gruplu numarada token sonlarını uzundan kısaya dener, bu yüzden "kart 4000 … 0002 2027" yalnız kartı maskeler | `beyin_v3_secrets.py:115-157` |
| E-posta ayrı ve isteğe bağlı kategori: `redact(..., email=True)` | `beyin_v3_secrets.py:269-276`, `redact` 364 |
| Türüne göre yer tutucu: `[TCKN]`, `[IBAN]`, `[VKN]`, `[kart]`, `[telefon]`, `[e-posta]`. Sırlar eskisi gibi `[REDACTED]` | aynı dosya, `label` alanı |
| `secret_filter` çatalda varsayılan açık (`SECRET_FILTER_DEFAULT = True`, üç profil) | `beyin_v3_preferences.py:11-20` |

VKN'de resmî sağlama uygulanmadı. 10 haneli çıplak bir sayı Unix zaman damgası veya telefon da
olabilir. Bu yüzden VKN yalnız `VKN`, `V.K.N.`, `vergi no`, `vergi kimlik no/numarası` etiketinden
sonra maskeleniyor. Etiketli TCKN (`TC kimlik no`, `TCKN`, `kimlik no`) sağlama tutmasa da maskeleniyor.

Yanlış pozitife karşı önlemler:

- Sayının önünde ve arkasında harf, rakam veya `_` olamaz. Bu kural hash ve kimlikleri dışarıda tutar.
- Ondalık devam (`3.1234…`, `1,000,000`) eşleşmez.
- Kart için yalnız bilinen ağ öneki kabul edilir. 13 haneli ms zaman damgaları (`17…`) eşleşmez.
- Tek haneli uzun sayı dizileri doğrusal sürede taranır (test: 200 KB, 10 sn sınırı).

### Varsayılanın davranışı

- Vault dosyasında `secret_filter` anahtarı yoksa filtre açıktır.
- Kullanıcının açıkça yazdığı `"secret_filter": false` korunur. Profil değişimi bunu değiştirmez (upstream kuralı).
- `beyin.py preferences --secret-filter off` ile kapatılabilir.

Etkilenen yazım yolları upstream'deki gibi `SyncEngine._protect` üzerinden geçer: note-create, task ve
receipt özetleri. note-edit filtre açıkken eşleşme bulursa yazımı reddeder. Kişisel veri desenleri
`redact` çağıran her yere uygulanır: JEV `_safe` (eşleşme varsa danışmana gönderim reddi), learning
adayları ve backfill dökümü.

### Legacy V2 `flush.py`

V3 kurulumları `flush.py`'yi kullanmıyor. `template/.claude/settings.json` bu dosyayı çağırmıyor.
`scripts/install_v3.py:28` onu `LEGACY_RUNNERS` listesine alıyor ve bilinen sürüm hash'leriyle
(`:68-74`) emekli kabuğa çeviriyor. `--keep-customized-legacy` ile bilerek tutulan kopya bu kuralın
dışında kalır. Dosyaya dokunulmadı; durum `v3_hb_guvenlik_test.LegacyFlushTest` ile sabitlendi.

## 2. HB-04 · Yakala kartlarında güvenilmez içerik

| Değişiklik | Yer |
|---|---|
| Her yeni kart `trust: "untrusted"` taşır. Çekirdek kapı (`_eligible`, `retrieve`, arama) bu kartı hiçbir kitleye, `private` dahil, otomatik bağlam olarak vermez | `beyin_v3_yakala.py:937`, `_capture` 1218 |
| Yeniden yakalanan eski kart işareti alır | `:1199` |
| `isle` eski şablonla yazılmış Web Clipper kartlarına ve eski kartlara işareti ekler (`setdefault`; elle yazılmış bir değer korunur) | `:2326` |
| `bitti` kartı güvenilmez bırakır. Kartta sayfa başlığı ve seçim hâlâ duruyor | `finish` 2398-2411 |
| Web Clipper şablonuna `trust: untrusted` özelliği eklendi | `clipper_template` 8027 |
| Bilgi notu (`bitti --bilgi`) hiçbir zaman `trust` almaz; yalnız proje/firma eklenir | `_knowledge_scope` 1057 |
| Embedded skill metni: kartın bağlama girmediği ve `maskelenen` alanı anlatıldı | `SKILL_MD` |

Yakalama da filtrelenir. `_capture` seçim metnini, `## Neden` alanını ve başlığı, `bitti` ise
`--ozet` metnini sırlardan, kişisel veriden ve e-postadan temizler (`_filter_capture`, `:1042`).
Kart, kaç değer maskelendiğini `maskelenen` alanında söyler.

Kısayol dinleyicisi state'teki tek dosyalık kopyadan çalışır. Filtre modülünü orada bulamazsa
`<vault>/.claude/scripts` dizinine bakar. Orada da yoksa kart yine yazılır ve `sir_suzgeci: "calismadi"`
işareti alır, çünkü yakalamayı kaybetmek daha kötü. Geçersiz bir `secret-patterns.txt` ise diğer
yazım yollarında olduğu gibi yakalamayı durdurur.

**Ingest sunucusu doğrulandı.** Kayıtlar zaten `untrusted: true` ve `trust: untrusted` ile yazılıyordu
(`beyin_v3_ingest_server.py:146-147`). Buna iki ekleme yapıldı:

- Aynı gizlilik filtresi metne ve başlığa uygulanıyor (`_privacy` 84).
- İsteğe bağlı `project`/`proje` ve `firma` alanları geliyor (`_scope` 68). Geçersiz kimlik 400 döner.

## 3. Yakalama → proje/firma bağı

- `yakala ekle ... --proje <id> [--firma <id>]` ve `yakala bitti <id> ... --proje <id> [--firma <id>]`
  eklendi (`beyin_v3_yakala.py:13548`, `:13566`). Python API'sinde karşılığı `capture(..., project=, firma=)`
  ve `finish(..., project=, firma=)`.
- Kimlikler `^[a-z0-9][a-z0-9-]{0,63}$` ile doğrulanır (`SCOPE_ID`). Geçersiz kimlik hiçbir şey yazmadan reddedilir.
- Yalnız `--proje` verilirse firma, `beyin_v3_kapsam.load_registry` ve `firm_of_project` ile kayıt
  defterinden bulunur (`capture_scope` 969). Modül tembel olarak yüklenir. Modül yoksa veya kayıt defteri bozuksa
  tahmin yapılmaz. Kapı kayıt firmasını `project` alanından zaten çözer. `--firma` kayıt defteriyle
  çelişirse yakalama reddedilir.
- Kartta başka bir proje veya firma varsa yeni değer üzerine yazılmaz, hata verilir.
- `bitti`, kartın kapsamını her `--bilgi` notunun frontmatter'ına ekler:
  - JSON frontmatter yeniden yazılır.
  - YAML frontmatter'a satır eklenir (CRLF korunur).
  - Frontmatter'ı olmayan nota küçük bir blok eklenir.
  - Notta farklı bir değer varsa not değişmez ve sonuç `bilgi_kapsami: {"not": "cakisma: project"}` olur.
  - Dosya bu sırada değiştiyse yazım yapılmaz (`degisti`).

## 4. HB-14 · PowerShell tek tırnak kaçışı

`beyin_v3_yakala.py:_ps_quote` U+2018–U+201B karakterlerini zaten ikiliyor. Aşağıdaki yerler yalnız
`'` karakterini ikiliyor. Bunlar bu görevin sahiplik alanı dışında kaldığı için değiştirilmedi:

| Dosya:satır | Sahibi |
|---|---|
| `scripts/install_v3.py:297` | kurulum/güncelleme |
| `scripts/beyin_v3.py:640` | çekirdek CLI |
| `template/.claude/scripts/beyin_v3_bridge.py:287`, `:1399` | köprü (başka mühendis) |
| `template/.claude/scripts/beyin_v3_launchers.py:33` | başlatıcı (güncelleme yolu) |
| `template/.claude/scripts/beyin_v3_scheduled.py:164` | zamanlanmış görev |

Önerilen yama, her satırda aynı:

```python
# önce
"'" + str(value).replace("'", "''") + "'"
# sonra (PowerShell ‘ ’ ‚ ‛ karakterlerini de tek tırnak sayar)
"'" + re.sub("(['‘’‚‛])", r"\1\1", str(value)) + "'"
```

`beyin_v3_launchers.py` dosyasında `re` içe aktarılmalı. Güncelleme sırasında cmd.exe eski bayt ofsetinden devam ediyor (dosyadaki uyarı).
Yama yalnız EncodedCommand içeriğini değiştirir, `.cmd` dosyasının düzenini değiştirmez.

## 5. Testler

- Yeni: `tests/v3_hb_guvenlik_test.py` (23 test). Kapsamı:
  - Desenler ve yanlış pozitif listesi
  - Sıfır genişlikli karakter
  - Performans
  - Varsayılan tercih
  - note-create maskelemesi
  - Kartın bağlama girmemesi ve bilgi notunun girmesi (gerçek indeks)
  - Eski Clipper kartı
  - CLI `--proje/--firma`
  - JSON/YAML/çıplak not yayılımı, çakışma ve geçersiz kimlik
  - Kayıt defteri çıkarımı (sahte modül) ve bozuk kayıt defteri
  - Ingest
  - Legacy flush
- Güncellenen eski testler:
  - `v3_preferences_test` (varsayılan artık açık)
  - `v3_secret_filter_test.test_default_off_preserves_text` (kapalı yol açıkça seçiliyor)
  - `v3_yakala_extra_links_test` ve `v3_yakala_popup_v2_test`: private kitle de kartı artık almıyor. İndeks satırında `private` + `untrusted` doğrulanıyor.

## 6. Kalan risk

- Desenler kapsamlı değil. Adres, ad-soyad, pasaport, plaka, IBAN'ın bölünmüş veya noktalı yazımı,
  boşluklu TCKN ve yazıyla yazılmış sayılar maskelenmiyor. Müşteri adları için `secret-patterns.txt` literal listesi kullanılmalı.
- Seyrek yanlış pozitif: rastgele 11 haneli bir sayı yaklaşık %1 olasılıkla TCKN sağlamasını tutar.
  Filtre açıkken note-edit böyle bir sayıyı reddeder, JEV de gönderimi reddeder.
- E-posta yalnız Yakala ve ingest'te maskeleniyor. Chat-trace yazımı `SyncEngine._protect` üzerinden
  e-postasız filtreleniyor. Önerilen yama `beyin_v3_sync.py` dosyasında (sahibi başka):
  chat-trace kaynağı için `redact_secrets(text, self.state, email=True)` çağrılmalı.
- `.ham/` ham metni maskelenmiyor. Ham metin kaynağın birebir kopyası olarak kalıyor (private, noktalı klasör, indeks dışı),
  ama OneDrive ve Git ile eşitleniyor.
- Ajan sonuç notları (`yakala-ajan-sonucu`, `private`) güvenilmez kaynaktan üretiliyor, buna rağmen `trust` işareti
  almıyor (upstream davranışı). Private kitlede bağlama girebilirler.
- Güven işareti bir frontmatter alanı. Kartı elle düzenleyen veya senkronla gelen biri `trust` satırını silebilir.
  `isle` ve `bitti` yalnız eksik işareti geri koyuyor.
- Kart artık private aramada da görünmüyor. Kaynağa bilgi notundaki bağlantıdan veya `yakala liste` ile ulaşılır.
- HB-14 yaması uygulanana kadar `’` içeren bir vault veya state yolu kurulum, köprü ve güncelleme
  başlatıcısında komut kırılmasına yol açabilir.
