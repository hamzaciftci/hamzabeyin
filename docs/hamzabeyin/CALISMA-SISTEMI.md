# HamzaBeyin çalışma sistemi

HamzaBeyin artık yalnız hafıza değil, bütün AI çalışmalarının merkezi. "Hamza AI Worksystem" paketi
ayrı bir sistem olarak kurulmadı. Skill'leri, ajanları ve çalışma prensipleri HamzaBeyin'e
uyarlandı; hafıza katmanı tamamen vault'a bağlandı.

## Günlük kullanım (kısa rehber)

Basit işte normal konuşman yeterli. Aşağıdaki komutlar Claude Code'da `/komut`, Codex'te
`$komut` ya da adıyla çağrılır:

| Ne zaman | Komut | Ne yapar |
|---|---|---|
| Yeni projeye ilk kez giriyorsun | `/hamza-bootstrap` | Projeyi tanır, HamzaBeyin'e proje kaydı ve mimari notu yazar, projeye kısa `AGENTS.md` bloğu koyar |
| İş belirsiz ya da uzun | `/hamza-goal <istek>` | Amaç, sınırlar, bitti ölçütü ve durma koşuluyla kısa bir hedef metni çıkarır |
| İş karmaşık / çok parçalı | `/hamza-orchestrate <hedef>` | Ana oturum yönetir, Opus/Sonnet ajanlarına dağıtır, bağımsız doğrulamayla kapatır |
| "Nerede kaldık?" | `/hamza-status` | Gerçek ilerleme, sapma, engel, sıradaki adım |
| "Gerçekten bitti mi?" | `/hamza-verify <teslimat>` | Bağımsız inceleyici + gerçek test; kritik işte Codex/GPT ile çapraz kontrol |
| "Daha önce nasıl yapmıştık?" | `/hamza-recall <konu>` | Önce HamzaBeyin, gerekirse eski Claude/Codex oturumları |
| Bir şey öğrenildi | `/hamza-learn` | Tercih → Kurallar, karar → `kararlar/`, ders → `knowledge/`, tekrar eden iş → skill |
| Tekrarlanan iş operasyonu | `/hamza-automate <iş>` | Firma izolasyonu, bütçe sınırı, onay ve mükerrer işlem korumasıyla otomasyon tasarlar ve `hb otomasyon` kaydı açar |
| Güvenlik denetimi | `/hamza-security <kapsam>` | Yetki ve kapsamı doğrular, uygun modeli ve uzman skill'i seçer |
| "Analiz yap" | `/hamza-analiz` | Kod değiştirmeden numaralı, öncelikli öneri listesi; seçtiklerin `hamza-orchestrate` ile uygulanır |
| "Canlıya al" | `/hamza-canliya-al` | PR → CI → birleştirme → migration günlüğü → `/api/health` → salt okunur duman testi |
| Yeni tasarım | `/hamza-tasarim-lab` | 4 yapısal olarak farklı alternatif, seçim, ürüne giydirme |

Son üç skill paketten gelmedi. Geçmiş oturumlarında en sık tekrarlanan iş akışlarından üretildi
(analiz turu en az 5 projede, "canlıya al" yaklaşık 50 kez, tasarım laboratuvarı 3 projede).

İpuçları:

- Model seçicide ana oturum için **Fable**'ı seç. Ajanlar `opus` / `sonnet` takma adlarını kullanır,
  yani her zaman en güncel Opus ve Sonnet'e gider.
- Uzun bir işi başlatırken uzun prompt yazma: `/hamza-goal` ile hedefi çıkar, sonra
  `/hamza-orchestrate` ile ver. Proje kuralları ve geçmiş kararlar HamzaBeyin'den kendiliğinden gelir.
- Bir ajanın "bitti" demesi kanıt değildir. Önemli işlerin sonunda `/hamza-verify` iste.
- Mythos bu kurulumda yok (2026-11-24, KARARLAR T-14). `/hamza-security` bunu söyler ve bağımsız
  Opus inceleyiciyle devam eder. Erişim gelirse ek bir kurulum gerekmez.

## Kurulum, durum, kaldırma

Komutlar vault'un `beyin` CLI'sindedir ve o vault için çalışır (`beyin` = `python <vault>/beyin.py`).
Yazan komutlar `--uygula` verilmeden yalnız önizleme gösterir.

```powershell
beyin hb calisma-sistemi plan                 # ne yazılacağını göster
beyin hb calisma-sistemi kur --uygula         # Claude Code + Codex'e kur veya güncelle
beyin hb calisma-sistemi durum                # sapma var mı? (sorun varsa çıkış 1)
beyin hb calisma-sistemi kaldir --uygula      # yalnız kendi yazdıklarını kaldırır
beyin hb calisma-sistemi proje-bagla <proje-klasörü> --proje <id> --uygula
```

`--istemci claude` ya da `--istemci codex` ile tek istemci seçilebilir. `hb doktor` da kurulum durumunu
gösterir (`calisma_sistemi`). Sapmalar orada uyarı olarak çıkar, doktorun çıkış kodunu değiştirmez.
Kurulu değilse uyarı da yoktur.

Aynı işlemler modülün kendi CLI'siyle de yapılabilir:
`python <vault>/.claude/scripts/beyin_v3_worksystem.py plan|install|status|uninstall|proje-bagla`
(`--vault`, `--client`, `--apply`, `--project`).

Nereye ne yazılır:

| İstemci | Dosyalar |
|---|---|
| Claude Code (`$CLAUDE_CONFIG_DIR` ya da `~/.claude`) | `skills/hamza-*/SKILL.md`, `agents/hamza-{builder,routine,reviewer}.md`, `CLAUDE.md` içinde işaretli blok |
| Codex (`$CODEX_HOME` ya da `~/.codex`) | `skills/hamza-*/SKILL.md`, `AGENTS.md` içinde işaretli blok |

Güvenlik kuralları:

- Sahiplik kaydı makineye yereldir: Windows `%USERPROFILE%\.hamzabeyin\calisma-sistemi\kurulum.json`,
  macOS `~/Library/Application Support/hamzabeyin/calisma-sistemi/kurulum.json`.
- Kayıtta olmayan ya da kurulumdan sonra senin değiştirdiğin bir dosyanın üzerine yazılmaz ve silinmez.
  Bu durum "çakışma" olarak raporlanır.
- `CLAUDE.md` / `AGENTS.md` içindeki kendi içeriğin korunur. Yalnız
  `<!-- hamzabeyin-calisma-sistemi:start -->` ile `...:end -->` arasındaki blok yönetilir.
  İlk değişiklikten önce dosyanın yedeği `calisma-sistemi/yedek/` altına alınır.
- Global blok bu makinenin vault ve Python yollarını taşır. Yeni cihazda (Mac) kurulumu o cihazda
  çalıştır; dosyaları kopyalama.
- `proje-bagla`, proje deposuna yalnız proje kimliğini ve HamzaBeyin'e yönlendirmeyi yazar. Vault yolu,
  firma adı veya kişisel bilgi depoya girmez.

## Paket → HamzaBeyin eşlemesi

| Paket bileşeni | HamzaBeyin'deki karşılığı | Neden |
|---|---|---|
| `global/CLAUDE.md` | Claude `CLAUDE.md` ve Codex `AGENTS.md` içinde aynı işaretli blok (tek kaynak: modül) | İki istemci aynı kuralları okur, kopukluk olmaz |
| `brain/` → `~/.hamza-brain` | **Kaldırıldı.** Vault kullanılır | Tek doğruluk kaynağı |
| `brain/PROFILE.md` | Companion `Core.md` + `Kurallar.md` | Upstream companion protokolü zaten yüklüyor |
| `brain/PROJECTS.md` | `.hamzabeyin.json` kayıt defteri + `notes/<proje>/genel-bakis.md` (`hb proje`) | Firma izolasyonu kapısından geçer |
| `brain/decisions/` | `kararlar/<id>.md` (`hb karar`, `supersedes` zinciri) | Codex de kaynak yoluyla bulur |
| `brain/LEARNINGS.md` | `knowledge/concepts/*.md` + `knowledge/index.md` | Mevcut bilgi tabanı |
| `brain/OPERATIONS.md` | `otomasyonlar/` (`hb otomasyon`) + `firmalar/<firma>/` | Yetki onayı ve zamanlayıcı doğrulaması var |
| `templates/` + proje içi `.worksystem/` | **Kaldırıldı.** PROJECT → proje notu, DECISIONS → `kararlar/`, LEARNINGS → `knowledge/`, RUN.md → `tasks/` görev kaydı, AGENTS/CLAUDE şablonu → `proje-bagla` | Proje depolarına özel not dağılmasın |
| 10 skill | 9 paket skill'i (`hamza-crosscheck`, `hamza-verify` içine birleşti) + geçmişten 3 yeni skill = 12 | Doğrulama tek yerden; sık işler skill oldu |
| 4 ajan | 3 ajan: `hamza-researcher` yerine yerleşik `Explore` | Aynı işi yapan yerleşik ajan var |
| `install.py` (yalnız ekler) | `beyin_v3_worksystem.py`: plan, install, status, uninstall, sahiplik kaydı, yedek | Güncelleme ve geri alma güvenli |

Skill ve ajan metinleri modülün içinde durur. HamzaBeyin release'i yalnız `beyin_v3*.py`
modüllerini taşıdığı için ayrı şablon dosyası güncellemeyle gitmezdi.

## Codex nasıl hatırlar?

- Codex'in global `AGENTS.md` bloğu iki şeyi söyler: `beyin context` komutunu ve companion
  `Kurallar.md` dosyasının yolunu. Codex hafızayı her oturumda buradan okur. Hafıza Claude Code ile
  aynı vault'tur, ikinci bir kopya yoktur.
- Oturum başı bağlamı global bridge'in hook'ları getirir (`~/.codex/hooks.json`: SessionStart,
  Stop, PreCompact, SessionEnd, PostToolUse). Bunun için Codex **0.172 veya üstü** gerekir. 0.104 gibi
  eski sürümler hem hook çalıştırmaz hem de sunucunun güncel model listesini çözemez.
- Kurulum: `beyin_v3_bridge.py --harness codex --project-root <kök> --install`. Bağlam yalnız
  `--project-root` altındaki klasörlerde verilir. Başka bir klasörde açılan Codex oturumuna hafıza
  enjekte edilmez; bu bilinçli bir sınırdır.
- **Hook onayı şarttır.** Codex onaylanmamış hook'ları çalıştırmaz. Kurulumdan sonra terminalde bir kez
  `codex` aç, "Hooks need review" ekranında "Trust all and continue" seç ya da `/hooks` ile onayla.
  Onay `~/.codex/config.toml` içinde `[hooks.state]` / `trusted_hash` olarak saklanır. Masaüstü
  uygulamasında verilen onay bu dosyaya yazılmayabilir; onay sonrası bu bölümü kontrol et. Hook komutu
  değişirse onay düşer ve yeniden istenir.
- Doğrulama: kök altındaki bir klasörde `codex exec` çıktısında `hook: SessionStart Completed`
  görünmeli. Codex de oturum başında Beyin bağlamı aldığını söylemeli.
- Bilinen sınır: Codex'in güvenlik kutusunda (`-s read-only`) elle çalıştırılan `beyin context`
  runtime klasörüne yazamadığı için hata verebilir. Hook'lar kutunun dışında çalıştığından günlük
  kullanımı etkilemez. Gerekirse Codex vault Markdown'unu doğrudan okur.
- `config.toml` içinde artık desteklenmeyen bir model sabitlenmişse (`model = "..."`) Codex
  "model is not supported" hatası verir. Satırı kaldırınca hesabın varsayılan modeli kullanılır.
- Skill'ler `~/.codex/skills/hamza-*` altındadır. Codex'in skill yükleyicisinin
  `$CODEX_HOME/skills` dizinini okuduğu, ikili dosyadaki kendi kurulum yardımcısından doğrulandı.
  Codex 0.172'de 12 skill'in tamamı listelendi (2026-11-24).

## Geçmişten aktarılanlar (2026-11-24)

231 Claude Code hafıza dosyası ve transkriptlerdeki kullanıcı mesajları tarandı. Codex hafızası boştu.
Yalnız Hamza'nın açıkça söylediği ya da düzelttiği bilgiler alındı. Gizli değerler, kişisel ve
iletişim verisi, firma rakamları ve geçici durum satırları alınmadı.

- **Kurallar.md:** her işte geçerli 13 çalışma tercihi. Kanıtları
  `knowledge/concepts/genel-calisma-tercihleri-kaynaklari.md` notunda.
- **Projeler arası dersler** (`knowledge/concepts/genel-*`): canlıya alma ve migration, paralel oturum
  ve ajan izolasyonu, Next/React tuzakları, Claude tarayıcıları, Windows tuzakları, müşteri iletişimi
  ve KVKK.
- **Skill'ler:** `hamza-orchestrate`, `hamza-goal` ve yeni üç skill bu derslerle güncellendi.
- **Açık soru:** "commit'te AI atfı yok" kuralı yalnız bir projede söylendi. Genel kural yapılmadı.

## Yeni skill ekleme (kendini geliştiren sistem)

`/hamza-learn` tekrarlanan bir iş gördüğünde skill önerir:

- **Projeye özel:** projenin `.claude/skills/` ya da `.agents/skills/` klasörüne.
- **Projeler arası:** modüldeki `SKILLS` sözlüğüne ekle, `tests/v3_worksystem_test.py`'yi çalıştır,
  sonra `hb calisma-sistemi kur --uygula`. İki istemci de aynı metni alır.

## Kararlar ve yol haritası

İlgili teknik kararlar `KARARLAR.md` dosyasındaki T-17…T-20 satırlarıdır:
- T-17: hafıza tek kaynakta.
- T-18: projelerde `.worksystem` yok.
- T-19: crosscheck verify'a birleşti.
- T-20: Codex hook'ları ve onayı.

Bekleyen tek iş şu: HamzaBeyin 3.15.100 canlı vault'a kurulunca `hb calisma-sistemi` ve
`hb karar` / `hb otomasyon` komutları orada da çalışır. O zamana kadar canlı vault'ta skill'ler
Markdown yazma yoluna düşer ve modül doğrudan çalıştırılır.
