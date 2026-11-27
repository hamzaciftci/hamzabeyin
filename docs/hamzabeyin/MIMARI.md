# HamzaBeyin mimarisi

HamzaBeyin, [avenoxai/avenoxbeyin](https://github.com/avenoxai/avenoxbeyin) v3.15.0 üzerine kurulmuş kişisel bir fork'tur.
Upstream'in V3 çekirdeğini (Markdown kaynak doğruluğu, makineye yerel SQLite indeksi, ortak hook adaptörü, receipt, companion) **değiştirmeden korur**. Kişisel kullanım için gereken katmanları ayrı modüllerde ekler. Upstream dosyalarına yalnız küçük "dikiş" (seam) çağrıları koyar.

Kaynak analizler: [analysis/](analysis/). Güvenlik: [security/](security/). Kararlar: [KARARLAR.md](KARARLAR.md).

## 1. Katmanlar

```
┌──────────────────────────── İstemciler ────────────────────────────┐
│ Claude Code · Codex CLI · (OpenCode/OMP/Pi… upstream olgunluğunda)  │
└───────────────┬───────────────────────────────┬───────────────────┘
                │ hook (beyin_v3_hook.py)        │ CLI (beyin.py …, beyin.py hb …)
┌───────────────▼───────────────────────────────▼───────────────────┐
│ Kapsam kapısı  beyin_v3_kapsam.py   ← firma/proje izolasyonu       │
│   MemoryStore._eligible() içinde tek dikiş, fail-closed            │
├────────────────────────────────────────────────────────────────────┤
│ Upstream V3 çekirdeği (MemoryStore, retrieval, receipt, companion) │
├────────────────────────────────────────────────────────────────────┤
│ HamzaBeyin kayıtları beyin_v3_hamzabeyin.py  (beyin.py hb …)       │
│   firma · proje · karar · fikir · araştırma · otomasyon · yedek ·  │
│   cihaz · sızıntı taraması                                         │
├────────────────────────────────────────────────────────────────────┤
│ Kontrol merkezi  beyin_v3_merkez.py (+_ui)  ← web panel eklentisi  │
└────────────────────────────────────────────────────────────────────┘
        Markdown vault (tek doğruluk kaynağı, Obsidian)  +  makineye yerel state
```

## 2. Veri ayrımı

| Varlık | Nerede | Git |
|---|---|---|
| Kaynak kod | `hamzaciftci/hamzabeyin` (public fork) | public |
| Kişisel vault (Markdown) | Kullanıcının Obsidian vault'u | **private** yedek deposu (`hamzabeyin-vault`), public fork'a asla |
| Çalışan indeks/state | `%LOCALAPPDATA%\beyin-v3\<anahtar>` / `~/Library/Application Support/beyin-v3/<anahtar>` | hiçbir yere; her cihazda yeniden üretilir |
| Yedek arşivleri | `%USERPROFILE%\.hamzabeyin\yedekler` / `~/Library/Application Support/hamzabeyin/yedekler` (senkron klasörü dışında; MSIX sanallaştırmasından etkilenmez) | yok |
| Vault Git dizini (senkron) | `%USERPROFILE%\.hamzabeyin\vault.git` (vault'un dışında) | private `hamzabeyin-vault` |
| Sızıntı kelime listesi | `~/.config/hamzabeyin/sizinti-kelimeleri.txt` | yok (public repo'ya girmez) |

Public fork'ta yalnız jenerik kod, jenerik belgeler ve sahte (fixture) firmalar bulunur. Gerçek firma, proje ve kişi adları yalnız vault'ta tutulur.

## 3. Firma ve proje izolasyonu

### 3.1 Kayıt defteri

Vault kökünde `.hamzabeyin.json` dosyası bulunur. `beyin.py hb firma …` ve `hb proje …` komutları bu dosyayı yönetir; elle düzenlenebilir. Her firma Obsidian'da `firmalar/<firma>/genel-bakis.md` notuyla da görünür.

```json
{
  "schema": 1,
  "firmalar": {
    "ornek-firma": {
      "ad": "Örnek Firma A.Ş.",
      "tur": "danismanlik",
      "izolasyon": "kati",
      "projeler": ["ornek-firma-site", "ornek-firma-reklam"],
      "klasorler": ["firmalar/ornek-firma"]
    }
  }
}
```

- `izolasyon: "kati"`: Firmaya ait kayıtlar yalnız o firmanın kapsamında görülür. Danışmanlık yapılan firmalar için varsayılan budur.
- `izolasyon: "acik"`: Kayıtlar her yerde görülür. Kendi ürünlerim ve kişisel projeler için kullanılır.
- Bir projenin hiçbir firmaya bağlı olmaması mümkündür. Bu durumda upstream davranışı aynen geçerlidir.
- İsteğe bağlı üst düzey `firmasiz_projeler` listesi (`["kisisel-arac"]`), bilinçli olarak firmasız tutulan projeleri kaydeder (`hb proje bagla <id> --firmasiz`). Yalnız `hb doktor` uyarısını etkiler. Kapsam kapısı bu listeyi okumaz; bir proje hem listede hem bir firmada görünürse firma geçerlidir.

### 3.2 Kaydın firması (tenant)

Bir kaydın firması şu sırayla belirlenir:

1. Frontmatter'daki `firma` alanı.
2. `project` alanının kayıt defterindeki firması.
3. Kaynak yolunun bir firmanın `klasorler` önekiyle eşleşmesi.

### 3.3 Aktif kapsam

- **CLI ve web:** Aktif kapsam `--project X` (firması X'in firması) ya da `--firma F` ile belirlenir.
- **Hook:** Aktif kapsam `resolve_active_project(cwd)` ile çözülür. Upstream'de bu yalnız kuralları süzer; HamzaBeyin'de kapı için de kullanılır.

### 3.4 Kapı kuralı

Kural `_eligible()` içinde, upstream görünürlük ve güven kapılarından sonra uygulanır:

| Kaydın firması | Aktif kapsam | Sonuç |
|---|---|---|
| yok veya `acik` | herhangi | görünür (upstream davranışı) |
| `kati` F | firma F | görünür |
| `kati` F | başka firma, firmasız proje veya kapsamsız | **görünmez** |
| `kati` F | açık `--tum-firmalar` (yalnız CLI ve web; hook'ta asla) | görünür |

**Fail-closed davranışı:** `.hamzabeyin.json` bozuk veya okunamıyorsa firma işareti taşıyan her kayıt gizlenir ve `doctor` uyarı verir. Firma işareti, `firma` alanı ya da `firmalar/` altındaki bir yoldur.

### 3.5 Companion ve receipt bağlamı

Companion kartları ve receipt'ler de aynı kapıdan geçer:

- `Last-Session` kartlarının etiketi başka bir katı firmanın projesiyse, kart o oturuma enjekte edilmez.
- SessionStart'ta gösterilen "en son receipt", ref'leri başka bir katı firmaya aitse atlanır.

## 4. Kayıt türleri

Hepsi upstream'in JSON frontmatter ve revision modeliyle yazılır (`beyin.py hb …`):

| Tür (`kind`) | Klasör | Temel alanlar |
|---|---|---|
| `firma` | `firmalar/<id>/genel-bakis.md` | ad, tur, izolasyon |
| `proje` | `notes/<proje>/genel-bakis.md` (upstream yerleşimi) | project, firma, repo, durum |
| kişisel katman | `notes/kisisel/` (`profil.md`, `hedefler.md`, …) | firmasız; `hb doktor` proje klasörü saymaz. Upstream yeni notları yalnız `notes/` ve `knowledge/` altına kabul eder. |
| `decision` | `kararlar/<id>.md` | title, status (aktif/degisti/iptal), project, firma, tarih, supersedes, kaynaklar; gövdede Karar / Gerekçe / Alternatifler / Sonuç |
| `idea` | `fikirler/<id>.md` | tur (is/saas/yatirim/gelistirme/strateji), durum (ham/degerlendiriliyor/kabul/red/uygulandi) |
| `research` | `arastirmalar/<id>.md` | konu, kaynaklar, project/firma |
| `automation` | `otomasyonlar/<id>.md` | amac, calisma_alani, yetkiler, siklik, durum (plan/aktif/duraklatildi), zamanlayici, dis_sistem, yetki_onayi, son_calisma, son_sonuc, hata_sayisi, fayda |

Bu türlerin uyduğu kurallar:

- **Karar geçmişi:** Bir kararı değiştirmek yeni bir karar kaydı oluşturur. Eski kaydın durumu `degisti` olur ve yeni kayıt `supersedes` ile eskisine bağlanır. `hb karar gecmis <id>` zinciri gösterir.
- **Otomasyonlar:**
  - Bir otomasyon ancak `hb otomasyon dogrula` gerçek zamanlayıcıyı (schtasks / launchctl / crontab) sorgulayıp görevi bulursa `aktif` sayılır. Aksi halde `plan` kalır.
  - `dis_sistem: true` olan bir otomasyon, kullanıcının açık onayı (`yetki_onayi: {kim, ne_zaman, kapsam}`) yoksa `aktif` yapılamaz.

## 5. Oturum sürekliliği

Upstream'in companion protokolü (Last-Session kartı, Threads, Kurallar, receipt) korunur. HamzaBeyin'in ekledikleri:

- Kararlar ayrı `decision` kayıtları olarak tutulur. Böylece Codex, Claude Code'un aldığı kararı kaynak yoluyla bulur.
- Codex için global bridge kurulur. Kullanıcının makinesinde bu eksikti, Codex dış projelerde Beyin'i görmüyordu.

## 6. Cihazlar arası kullanım

Bkz. [CIHAZLAR.md](CIHAZLAR.md). Özetle:

- Markdown, vault klasörüyle (OneDrive) senkronize olur.
- State ve SQLite her cihazda yerel tutulur ve senkron klasöründe olamaz (`hb cihaz kontrol`).
- Versiyonlu yedek, `.git` klasörü vault'un dışında tutulan private depoya gider.

## 7. Güncelleme

Bkz. [GUNCELLEME.md](GUNCELLEME.md):

- Updater yalnız `hamzaciftci/hamzabeyin` release'lerine güvenir. Bunu bir koruma testi kilitler.
- Upstream değişiklikleri `sync/upstream-<sürüm>` dalında merge edilir ve test edilir.
- Sürüm şeması `<upstream>.1xx` biçimindedir (ör. `3.15.100`).

## 8. Uzantı ilkeleri

- Yeni modüller `beyin_v3_<ad>.py` biçiminde adlandırılır. Updater bu desene izin verir, stdlib dışı bağımlılık yasaktır.
- Upstream dosyalarına yapılan her dikiş `# HAMZABEYIN:` yorumuyla işaretlenir; merge sırasında `git grep HAMZABEYIN` ile bulunur.
- Yeni ayarlar `.beyin-preferences.json` dosyasına değil `.hamzabeyin.json` dosyasına yazılır, çünkü upstream bilinmeyen anahtarları reddeder.
