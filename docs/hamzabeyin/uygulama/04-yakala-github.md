# 04 · Yakala: GitHub deposu kartları

Kaynak: [analysis/03-yakala-kaynak-sohbet.md](../analysis/03-yakala-kaynak-sohbet.md) §11.1 ("GitHub reposu"), [security/02-duzeltmeler-gizlilik-yakala.md](../security/02-duzeltmeler-gizlilik-yakala.md) (HB-04).

## Ne yapar

`yakala isle`, `kaynak_turu: github` olan ve bir depoyu gösteren kartta (`https://github.com/<sahip>/<depo>`, `/tree/...`, `/blob/...`, `/issues/...` gibi alt yollar ve `.git` uzantısı dahil) sayfa HTML'i yerine GitHub REST API'sini okur:

- `GET https://api.github.com/repos/<sahip>/<depo>`: açıklama, yıldız, fork sayısı, ana dil, konular (topics), lisans, son push, arşivli mi, ana dal, fork mu (ve kaynağı).
- `GET https://api.github.com/repos/<sahip>/<depo>/readme` (`Accept: application/vnd.github.raw`): README'nin ham Markdown'u. **32 KB** ile sınırlanır, satır sonunda kesilir, açık kalan kod çiti kapatılır ve kartta "kırpıldı" notu düşülür.

Sonuç `.ham/<kart>.md` dosyasına `yontem: github-api` ile yazılır. Kart başlığı `sahip/depo: açıklama` olur, `site: GitHub` eklenir. Alt yoldan yakalansa bile README depo kökünden (ana dal) alınır; alt yol ham metinde not edilir.

Kod: `template/.claude/scripts/beyin_v3_yakala_github.py` (yalnız stdlib). Upstream dikişi: `beyin_v3_yakala.py` içinde `_github_reader()` ve `extract()` başındaki `# HAMZABEYIN:` bloğu. Testler: `tests/v3_hb_yakala_github_test.py` (ağsız).

## Hata davranışı

Hiçbir durumda `isle` kuyruğu durmaz.

| Durum | Sonuç |
|---|---|
| Meta veri ve README alındı | Kart `cikarildi`, uyarı yok (önceki uyarı temizlenir) |
| README 404 / hız sınırı / zaman aşımı | Meta veriyle `cikarildi`; ham metinde "Eksik alanlar", kartta `uyari` |
| API alanı eksik veya biçimi bozuk | Alan "bilinmiyor" yazılır, uydurulmaz |
| Depo 404 (yok ya da özel) | Kart `hata`; sayfa yolu denenmez (o da herkese açık değildir) |
| Meta veri: hız sınırı (403/429), 403, 5xx, ağ hatası, zaman aşımı, geçersiz JSON | Eski sayfa yolu (Defuddle → stdlib) çalışır; API notu karta `uyari` olarak, ikisi de başarısızsa `hata` alanına eklenir |
| GitHub deposu olmayan `github.com` bağlantısı (`/features`, `/topics`, `/orgs` …) ya da modül yok | Upstream davranışı aynen |

## Ağ politikası

- Yalnız `https://api.github.com` istenir. Bu sınır yönlendirmeler ve son yanıt adresi için de denetlenir; başka bir hosta (ör. `raw.githubusercontent.com`) giden yönlendirme reddedilir ve sayfa yoluna düşülür.
- Her istek Yakala'nın mevcut korumalı yolundan geçer: `_safe_network_url` (yalnız herkese açık DNS cevapları) ve `_public_opener` (denetlenen IP'ye sabitlenmiş bağlantı, kullanıcı proxy'si korumanın arkasında). Yeni bir indirme yolu yoktur.
- Kimlik doğrulama yoktur: token gönderilmez, ortamdan (`GITHUB_TOKEN`, `GH_TOKEN`) okunmaz. Bu yüzden saatlik anonim hız sınırı geçerlidir; özel depolar okunamaz.
- T-12 (Yakala açık ağ modu kapalı) değişmez: bu özellik arka plan ajanının açık ağ modunu açmaz, yalnız `isle`'nin zaten yaptığı kaynak getirmeyi GitHub için API'ye yönlendirir. GitHub'a giden bilgi, sayfa yolunun da gönderdiği sahip/depo adıdır.

## Güvenilmezlik

- README ve API alanları **güvenilmeyen veridir**. Ham dosya `kaynak_guveni: guvenilmeyen`, `visibility: private`, uyarı başlığı ve rastgele 128 bitlik başlangıç/bitiş çiti taşır (mevcut mekanizma). Kart `trust: untrusted` kalır (HB-04).
- README karta girmez, yalnız ham dosyaya yazılır. Karta yalnız tek satıra indirilmiş, uzunluğu sınırlı başlık gelir.
- API alanları doğrulanır: sayılar yalnız negatif olmayan tam sayı, konular GitHub konu biçimi (en çok 20), tarih ISO biçimi, metinler tek satır ve kontrol karakterlerinden arındırılmış. API'nin verdiği `html_url` kullanılmaz; adres `sahip/depo`'dan kurulur. HTTP hata gövdesi hiçbir yere yazılmaz.

## Sınırlar

- README dışında dosya, release, issue veya kod okunmaz; `git clone` yoktur.
- `/tree/<dal>/...` alt yolundaki dalın README'si değil, ana dalın README'si alınır.
- Web Clipper ile gelen `## Icerik` metni varsa (200 karakterden uzun) upstream'deki gibi o tercih edilir; API çağrılmaz.
- Kısayol dinleyicisinin state'teki tek dosyalık kopyası bu modülü taşımaz; `isle` vault'taki runtime'dan çalıştığı için etkilenmez.
- Canlı GitHub API'siyle uçtan uca deneme yapılmadı; davranış sahte taşıma katmanıyla test edildi.
