# HamzaBeyin: geliştirici talimatları

Bu depo HamzaBeyin'in **kaynak kodudur** ve public bir repodur. Kişisel vault burada değildir.

- **Gizlilik:** Gerçek kişi, firma, proje, müşteri adı, yerel kullanıcı yolu, e-posta ve token bu depoya girmez. Test ve belgelerde yalnız kurgusal adlar (`kuzey`, `guney`, `acme`) ve `example.com` adresleri kullanılır. Commit'ten önce şunu çalıştır:

  ```
  python scripts/hb_sizinti_kontrol.py --staged
  ```

  Git kancalarını kurmak için: `python scripts/hb_git_hooks_kur.py`.
- **Upstream uyumu:** Mimari [docs/hamzabeyin/MIMARI.md](docs/hamzabeyin/MIMARI.md) dosyasında.
  - Yeni özellik yeni bir `template/.claude/scripts/beyin_v3_<ad>.py` modülüne gider. Ad yalnız küçük harf ve `_` içerir, modül yalnız stdlib kullanır.
  - Upstream dosyasındaki her değişiklik küçük tutulur ve `# HAMZABEYIN:` yorumuyla işaretlenir.
- **Güncelleme kanalı:** `beyin_v3_releases.RELEASE_REPO` yalnız `hamzaciftci/hamzabeyin` olabilir. `tests/v3_hb_fork_guard_test.py` bunu kilitler.
- **Testler:** Testler izole ortamda koşar (HOME, USERPROFILE, LOCALAPPDATA ve APPDATA geçici bir dizine, `BEYIN_V3_NO_SPAWN=1`).
  - Tam paket: `python -m unittest discover -s tests -p "v3_*test.py"`. Windows'ta yaklaşık 2 saat sürer.
  - HamzaBeyin testleri: `python -m unittest discover -s tests -p "v3_hb_*test.py"` ve `tests/v3_merkez_test.py`.
- **Satır sonları:** Kaynak dosyalar LF olmalıdır. Windows'ta Python ile metin modunda yazarken dikkat et.
- **Sürümler:** `<upstream>.1xx` şeması kullanılır (ör. `3.15.100`). Upstream birleştirme akışı [docs/hamzabeyin/GUNCELLEME.md](docs/hamzabeyin/GUNCELLEME.md) dosyasında.
- **Yayın:** Release'ler Ed25519 ile imzalanır. CI yalnız taslak açar; imza ve yayın bakımcı makinesinde `scripts/hb_release_yayinla.py` ile yapılır ([GUNCELLEME.md](docs/hamzabeyin/GUNCELLEME.md) §4.1). Gizli anahtar depoya, vault'a ya da CI'a girmez.
- **Kararlar:** Teknik kararlar [docs/hamzabeyin/KARARLAR.md](docs/hamzabeyin/KARARLAR.md) dosyasına eklenir; eski kararlar silinmez.
