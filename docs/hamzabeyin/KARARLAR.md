# HamzaBeyin teknik kararları

Her karar tarih, gerekçe ve etkiyle kaydedilir. Bir karar değişirse eski satır silinmez; yeni karar eskisinin yerini aldığını belirtir. Kişisel ve ticari kararlar burada değil, private vault'taki `kararlar/` klasöründe tutulur.

| # | Tarih | Karar | Gerekçe | Durum |
|---|---|---|---|---|
| T-01 | 2026-11-24 | Upstream V3 çekirdeği yeniden yazılmayacak; HamzaBeyin ayrı `beyin_v3_*` modülleri ve `# HAMZABEYIN:` işaretli küçük dikişlerle genişleyecek. | Upstream olgun (≈4.300 test, 3 OS CI). Merge çakışma yüzeyi küçük kalmalı. | aktif |
| T-02 | 2026-11-24 | Firma izolasyonu tek kapıda uygulanacak: `MemoryStore._eligible()`, fail-closed. | Bütün retrieval yolları bu kapıdan geçiyor (analiz 01). Hook proje kapsamı vermediği için firmalar karışıyordu; izole test vault'unda doğrulandı. | aktif |
| T-03 | 2026-11-24 | Danışmanlık firmalarının tamamı `kati` izolasyonla başlayacak. | Kullanıcı kararı: listelenen firmaların hiçbiri izolasyonsuz değil. | aktif |
| T-04 | 2026-11-24 | Yeni ayarlar `.beyin-preferences.json` yerine `.hamzabeyin.json` dosyasında tutulacak. | Upstream bilinmeyen tercih anahtarlarını reddediyor; rollback bozulmamalı. | aktif |
| T-05 | 2026-11-24 | Updater yalnız `hamzaciftci/hamzabeyin` release'lerine güvenecek, kaynak ortam değişkeniyle değiştirilemeyecek. Bunu bir koruma testi kilitleyecek. | Upstream'e sabit updater fork değişikliklerini sessizce ezebilirdi (analiz 05 R1, güvenlik HB-02). | aktif |
| T-06 | 2026-11-24 | Sürüm şeması `<upstream>.1xx` (ilk sürüm `3.15.100`). | Katı semver korunur, upstream sayı uzayıyla çakışma olmaz. | aktif |
| T-07 | 2026-11-24 | Cihazlar arası senkron, private `hamzabeyin-vault` Git deposuyla yapılacak. `.git` dizini vault'un dışında tutulacak (`--git-dir`). | Kullanıcı Mac'te OneDrive kullanmıyor. Upstream, iki işletim sisteminin aynı OneDrive vault'unu paylaşmasını desteklemiyor (analiz 05 R6). OneDrive içinde `.git` risklidir (R11). | aktif |
| T-08 | 2026-11-24 | Makineye özel dosyalar (runtime pin, hook dosyaları, kurulu script'ler) senkrona girmeyecek; her cihaz HamzaBeyin'i fork'tan kendisi kuracak. | Bu dosyalar mutlak yol taşıyor ve öteki işletim sisteminde hook'ları bozuyor. | aktif |
| T-09 | 2026-11-24 | Gizli bilgi ve kişisel veri filtresi varsayılan olarak açık olacak; Türkçe desenler (TCKN, IBAN, VKN, telefon) eklenecek. | Upstream'de varsayılan kapalı (HB-03). Firma verisi işleniyor. | aktif |
| T-10 | 2026-11-24 | Ham Yakala kartları `trust: untrusted` olacak ve `isle` / `bitti` işleminden geçene kadar otomatik bağlama girmeyecek. | Prompt injection riski (HB-04). | aktif |
| T-11 | 2026-11-24 | Web paneli Markdown'ın alternatifi değil, yönetim ve görüntüleme katmanı olacak. Yeni görünümler salt-okunur başlayacak. | Obsidian birincil arayüz olarak kalıyor. Yazma yüzeyi küçük kalmalı. | aktif |
| T-12 | 2026-11-24 | Jev uzak danışmanı ve Yakala açık ağ modu kapalı kalacak. | Firma verisi üçüncü taraf API'ye gitmemeli (HB-08, HB-09). | aktif |
| T-13 | 2026-11-24 | Global Claude izin listesindeki riskli kurallar kullanıcıya bırakıldı; HamzaBeyin bu ayara dokunmayacak. | Kullanıcı kararı. Risk ve önerilen değişiklik [security/01](security/01-upstream-baseline-denetimi.md) HB-01'de belgelendi. | aktif |
| T-14 | 2026-11-24 | Mythos modeli araçta bulunmadığı için güvenlik denetimi bağımsız bir Opus ajanıyla yapıldı. | Model erişilebilirliği doğrulandı: Fable, Opus, Sonnet ve Haiku var; Mythos yok. | aktif |
| T-15 | 2026-11-24 | Kişisel katman (profil, hedefler) `notes/kisisel/` altında tutulacak; `hb doktor` bu klasörü proje saymayacak. | Upstream yeni anlamsal notları yalnız `notes/` ve `knowledge/` altına kabul ediyor; ayrı bir kök upstream yazma yolunu bozardı. | aktif |
| T-16 | 2026-11-24 | Firmaya özgü açık konular genel `Threads.md` yerine `firmalar/<firma>/Threads.md` dosyasında tutulacak. Hook bunu yalnız aktif firma için enjekte eder; genel Threads'teki firma bölümleri ayrıca süzülür. | Genel Threads tek dosyada bütün firmaları karıştırıyordu; süzgeç yalnız güvenlik ağı olmalı, birincil ayrım dosya düzeyinde. | aktif |
