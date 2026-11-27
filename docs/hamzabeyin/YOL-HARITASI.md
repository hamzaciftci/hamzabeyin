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

## v3.15.101

| Alan | Durum |
|---|---|
| Claude Code proje hafızalarının vault'a aktarımı (207 dosya, 29 proje, firmalarına bağlı) | tamam |
| State'in MSIX sanallaştırmasından taşınması (`scripts/hb_state_tasi.py`) | tamam |
| macOS / Linux ikinci cihaz betiği (`scripts/hb_mac_kurulum.sh`), CI'da iki cihazlı uçtan uca test | tamam |
| Release imzası (Ed25519, gömülü açık anahtar), imzasız paketi reddeden güncelleyici (HB-02) | tamam |
| İmzalı yayın akışı: CI taslak, yerel imza ve yayın (`scripts/hb_release_yayinla.py`) | tamam |
| Kontrol merkezinde yazma eylemleri (karar, fikir, otomasyon sonucu; CSRF, revizyon, firma süzgeci) | tamam |
| `hb otomasyon dogrula --hepsi`, `hb gunluk`, `hb gunluk zamanla` | tamam |
| Yakala ile GitHub deposu işleme (API meta verisi ve README) | tamam |
| Salt okunur Beyin MCP sunucusu (`beyin.py mcp`) | tamam |
| Codex bridge'in gerçek bir oturumda doğrulanması | tamam (Codex 0.172, hook onayı) |

## Sırada

1. **Günlük bakım görevinin kaydı:** `hb gunluk zamanla --uygula` kullanıcı tarafından çalıştırılacak (bu oturumda izin verilmedi).
2. **Gerçek Mac'te ilk kurulum:** Betik CI'da macOS'ta test ediliyor. Kullanıcının kendi Mac'inde `hb_mac_kurulum.sh` ile ilk kurulum yapılacak.
3. **MCP sunucusunu istemcilere bağlamak:** Claude Desktop, Claude Code ve Codex yapılandırmasına kullanıcının onayıyla eklenecek ([uygulama/05](uygulama/05-mcp.md)).
4. **Yakala'da GitHub alt yolları:** `/tree/<dal>/<klasör>` için o klasörün README'si. Şimdilik ana dalın README'si alınıyor.
5. **Günlük bakım raporlarının kontrol merkezinde gösterilmesi.**
6. **Upstream merge:** `avenoxai/avenoxbeyin` yeni sürüm çıkardığında [GUNCELLEME.md](GUNCELLEME.md) §3 akışı uygulanacak.

## Fikir

- Upstream'e geri katkı: kapsam dikişinin genel bir "tenant" kancası olarak önerilmesi.
- Büyük vault için FTS indeksi. Upstream her sorguda bütün kaynak dosyaları hash'liyor (analiz 01).
