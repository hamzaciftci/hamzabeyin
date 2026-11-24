# HamzaBeyin yol haritası

Durum etiketleri:

- **tamam**: uygulandı ve test edildi.
- **sırada**: planlandı.
- **fikir**: değerlendirilecek.

## v3.15.100 (ilk sürüm)

| Alan | Durum |
|---|---|
| Fork, upstream bağlantısı, referans kopya, MIT atfı | tamam |
| Kaynak kod analizi (6 rapor) ve güvenlik denetimi | tamam |
| Firma/proje izolasyon kapısı, fail-closed | tamam |
| `hb` kayıtları: firma, proje, karar, fikir, araştırma, otomasyon | tamam |
| Yedek alma, doğrulama, geri yükleme; cihaz kontrolü; private Git senkronu | tamam |
| Kontrol merkezi (salt-okunur web eklentisi) | tamam |
| Güncellemenin yalnız fork'tan alınması, sürüm şeması, koruma testi | tamam |
| Public repo sızıntı koruması (git kancaları + CI) | tamam |
| Kişisel veri filtresinin (TCKN, IBAN, kart, telefon, parola) varsayılan açık olması | tamam |
| Yakala: güvenilmez kart işareti, `--proje` / `--firma` | tamam |
| Kişisel vault'un geçişi (kayıt defteri, firma Threads, profil, kararlar), Codex bridge, private senkron | tamam ([TEST-SONUCLARI.md](TEST-SONUCLARI.md) §5) |

## Sırada

1. **macOS doğrulaması:** Mac'te kurulum, `hb senkron kur` ve `hb cihaz kontrol` (bkz. [CIHAZLAR.md](CIHAZLAR.md)). Windows ortamında yapılamadı.
2. **Fork release'i:** GitHub'da `v3.15.100` release'ini yayınlamak. Böylece `beyin.py update` fork paketini kullanabilir. Şimdilik kurulum kaynaktan yapılıyor (`scripts/install_v3.py`).
3. **Release imzası:** minisign veya sigstore ile imza, updater'a gömülü açık anahtar (güvenlik HB-02, kalan risk).
4. **Yakala ile GitHub deposu işleme:** README ve API meta verisi.
5. **Kontrol merkezinde yazma eylemleri:** karar ve fikir ekleme, otomasyon çalışma sonucu girme. Bunlar CSRF ve revision kontrolüyle yapılacak.
6. **Otomasyon takvim doğrulamasının zamanlanması:** `hb otomasyon dogrula --hepsi` komutunu günlük çalıştırmak. İlk adım bunu kendisi bir otomasyon kaydı olarak açmak.
7. **Codex bridge doğrulaması:** bridge kuruldu. İlk gerçek Codex oturumunda bağlamın geldiği ve receipt'in yazıldığı kontrol edilecek.
8. **State klasörünün MSIX dışına taşınması:** Claude Desktop'tan yapılan eski kurulumlarda state `Packages\…\LocalCache` altında kalıyor. Bir taşıma komutu gerekiyor (yeni yol `%USERPROFILE%\.hamzabeyin\state`, indeks yedeği ve runtime pininin güncellenmesi). O zamana kadar indeks `sync --full` ile yeniden kurulabilir, Markdown kaynağı etkilenmez.
9. **Claude proje hafızalarının içe aktarılması:** `~/.claude/projects/*/memory` içinde vault'a henüz alınmamış projeler var. Her proje için kullanıcı onayıyla `hb proje ekle` ve ardından damıtma yapılacak.

## Fikir

- Salt-okunur bir Beyin MCP sunucusu (istemciden bağımsız ikinci kanal).
- Upstream'e geri katkı: kapsam dikişinin genel bir "tenant" kancası olarak önerilmesi.
- Büyük vault için FTS indeksi. Upstream her sorguda bütün kaynak dosyaları hash'liyor (analiz 01).
