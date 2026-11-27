"""HamzaBeyin kayitlari ve bakim komutlari: `beyin.py hb ...` (yalniz standart kutuphane).

Bu modul upstream V3 cekirdegini degistirmez. Vault Markdown'una her yazim motorun kendi yazma
yollarindan gecer (SyncEngine.note_create ve beklenen SHA-256 ile note_edit), boylece kilit,
niyet journal'i, gizli bilgi filtresi ve sync aynen uygulanir. Dogrudan yazilan tek vault dosyasi
`.hamzabeyin.json` kayit defteridir: atomik yazilir, ardindan beyin_v3_kapsam.load_registry ile
dogrulanir, gecersizse onceki hali geri konur.

Alanlar: firma, proje, karar, fikir, arastirma, otomasyon, yedek, cihaz, doktor, sizinti-tara,
senkron, calisma-sistemi. Ayrinti: docs/hamzabeyin/uygulama/02-hb-komutlari.md ve
docs/hamzabeyin/CALISMA-SISTEMI.md.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unicodedata
import zipfile

REGISTRY_FILE = '.hamzabeyin.json'
FIRMA_TURLERI = ('danismanlik', 'kendi', 'marka', 'magaza', 'diger')
KATI_VARSAYILAN = ('danismanlik', 'marka', 'magaza')
IZOLASYONLAR = ('kati', 'acik')
KARAR_DURUMLARI = ('aktif', 'degisti', 'iptal')
FIKIR_TURLERI = ('is', 'saas', 'yatirim', 'gelistirme', 'strateji')
FIKIR_DURUMLARI = ('ham', 'degerlendiriliyor', 'kabul', 'red', 'uygulandi')
OTOMASYON_DURUMLARI = ('plan', 'aktif', 'duraklatildi')
ZAMANLAYICILAR = ('schtasks', 'launchd', 'cron', 'claude-scheduled', 'yok')
ACIK_GOREV = ('done', 'cancelled')
KOKLER = {'firma': 'firmalar', 'decision': 'kararlar', 'idea': 'fikirler', 'research': 'arastirmalar',
          'automation': 'otomasyonlar'}
ID_DESENI = re.compile(r'[a-z0-9][a-z0-9-]{0,62}')
ZAMANLAYICI_ADI = re.compile(r'[\w .:\\/-]{1,200}')
KOMUT_SURESI = 15
GIT_SURESI = 120
YEDEK_ONEKI = 'hamzabeyin-yedek-'
YEDEK_UZANTILARI = ('.md', '.json', '.canvas', '.txt')
SIZINTI_KELIMELERI = 'sizinti-kelimeleri.txt'
SIZINTI_ISARETI = 'hb-sizinti: izinli'
CAKISMA_ISARETI = re.compile(r'^(<{7}|>{7})( |$)', re.M)

# Git'e girmeyen, makineye ozgu ya da yeniden uretilebilen yollar (info/exclude; vault'a dosya yazilmaz).
# daily/v3/ ve knowledge/v3/*.md receipts/ kaynaklarindan sync ile yeniden uretilir (docs/v3/MULTI-MACHINE.md);
# knowledge/v3/selftest.json insan yazimidir ve izlenir.
GIT_HARIC = (
    '.beyin-runtime.json', '.beyin-version', '/beyin.py', '/Beyni Guncelle.cmd', '/Beyni Guncelle.command',
    '/Beyni Güncelle.sh', '/Beyni Güncelle.command', '/Beyni Güncelle.desktop',  # macOS/Linux launchers
    '.claude/scripts/', '.claude/settings.local.json', '.claude/hermes-plugin/', '.codex/', '.agents/hooks.json',
    '.omp/', '.opencode/', '.kiro/', '.pi/', '.obsidian/workspace*.json', '.beyin-note-write/', '.presence/',
    '*.lock', '**/.ham/', '/daily/v3/', '/knowledge/v3/*', '!/knowledge/v3/selftest.json',
    '**/.beyin-compact.lock', '.trash/', '__pycache__/', '*.pyc', '*.tmp', '.DS_Store', 'Thumbs.db',
)
GIT_NITELIKLER = ('receipts/** -text', '*.md.view-provenance.json -text')


class HbHatasi(ValueError):
    """Kullaniciya gosterilen, hicbir sey yazilmadan (ya da geri alinarak) reddedilen istek."""


# ---------------------------------------------------------------- argparse

def _id(value):
    if not isinstance(value, str) or not ID_DESENI.fullmatch(value):
        raise argparse.ArgumentTypeError('gecersiz kimlik %r: kucuk harf, rakam ve tire (en fazla 63 karakter)' % value)
    return value


def add_parser(sub):
    """`hb` alt komutunu ust CLI'ye ekler. Ust parser'in sinifi (JSON hata davranisi) devralinir."""
    hb = sub.add_parser('hb', help='HamzaBeyin kayitlari: firma, proje, karar, fikir, arastirma, otomasyon, yedek, '
                                   'cihaz, doktor, sizinti-tara, senkron, calisma-sistemi, gunluk')
    alan = hb.add_subparsers(dest='hb_alan', required=True, metavar='ALAN')

    def eylemler(name, help_text):
        parser = alan.add_parser(name, help=help_text)
        return parser.add_subparsers(dest='hb_eylem', required=True, metavar='EYLEM')

    def kapsam(parser, proje=True):
        if proje:
            parser.add_argument('--proje', type=_id, help='Proje kimligi')
        parser.add_argument('--firma', type=_id, help='Firma kimligi')

    def liste_kapsami(parser):
        kapsam(parser)
        parser.add_argument('--tum-firmalar', action='store_true',
                            help='Kati firmalarin kayitlarini da listele (yalniz bilincli CLI kullanimi)')

    def okuma_kapsami(parser):
        parser.add_argument('--firma', type=_id, help='Aktif firma kapsami (kati firma kaydi yalniz kendi kapsaminda)')
        parser.add_argument('--tum-firmalar', action='store_true',
                            help='Kati firmalarin kayitlarini da goster (yalniz bilincli CLI kullanimi)')

    # firma
    firma = eylemler('firma', 'Firma kayit defteri (.hamzabeyin.json) ve firmalar/<id>/genel-bakis.md')
    p = firma.add_parser('ekle', help='Yeni firma ekle')
    p.add_argument('id', type=_id)
    p.add_argument('--ad', required=True, help='Gorunen ad')
    p.add_argument('--tur', choices=FIRMA_TURLERI, required=True, help='Firma turu')
    p.add_argument('--izolasyon', choices=IZOLASYONLAR,
                   help='kati: kayitlar yalniz firma kapsaminda gorunur (danismanlik/marka/magaza icin varsayilan); acik: her yerde')
    p.add_argument('--klasor', action='append', default=[], help='Firmaya ait ek vault klasoru; tekrarlanabilir')
    firma.add_parser('liste', help='Firmalari listele')
    p = firma.add_parser('goster', help='Bir firmayi goster')
    p.add_argument('id', type=_id)
    p = firma.add_parser('guncelle', help='Firma alanlarini guncelle')
    p.add_argument('id', type=_id)
    p.add_argument('--ad')
    p.add_argument('--tur', choices=FIRMA_TURLERI)
    p.add_argument('--izolasyon', choices=IZOLASYONLAR)
    p.add_argument('--klasor', action='append', default=[], help='Eklenecek klasor; tekrarlanabilir')
    p.add_argument('--klasor-cikar', action='append', default=[], help='Cikarilacak klasor; tekrarlanabilir')

    # proje
    proje = eylemler('proje', 'Projeler: kayit defteri + notes/<id>/genel-bakis.md')
    p = proje.add_parser('ekle', help='Yeni proje ekle (var olan genel-bakis notuna asla yazmaz)')
    p.add_argument('id', type=_id)
    p.add_argument('--ad', help='Gorunen ad')
    p.add_argument('--firma', type=_id, help='Bagli firma')
    p.add_argument('--repo', help='Depo URL veya yolu')
    p.add_argument('--yol', help='Yerel calisma klasoru')
    p.add_argument('--durum', default='aktif', help='Proje durumu (varsayilan aktif)')
    p.add_argument('--kapsam-yok', action='store_true', help='notes/<id> klasorunu proje kapsamina (.beyin-projects.json) ekleme')
    okuma_kapsami(proje.add_parser('liste', help='Projeleri listele'))
    p = proje.add_parser('goster', help='Bir projeyi goster')
    p.add_argument('id', type=_id)
    p = proje.add_parser('bagla', help='Projeyi bir firmaya bagla veya repo/yol/durum guncelle')
    p.add_argument('id', type=_id)
    p.add_argument('--firma', type=_id)
    p.add_argument('--firmasiz', action='store_true',
                   help='Projeyi her firmadan ayir ve bilincli firmasiz olarak kaydet (hb doktor uyarmaz)')
    p.add_argument('--repo')
    p.add_argument('--yol')
    p.add_argument('--durum')
    p = proje.add_parser('durum', help='Tek seferlik proje ozeti (kapsam kapisindan gecer)')
    p.add_argument('id', type=_id)
    p.add_argument('--limit', type=int, default=5, help='Her bolumde en fazla kayit (varsayilan 5)')

    # karar
    karar = eylemler('karar', 'Karar kayitlari (kararlar/<id>.md, kind decision)')
    p = karar.add_parser('ekle', help='Yeni karar')
    _karar_alanlari(p, kapsam, required=True)
    p.add_argument('--id', type=_id, dest='kayit_id', help='Kalici kimlik (varsayilan k-YYYYMMDD-<baslik>)')
    p = karar.add_parser('liste', help='Kararlari listele')
    liste_kapsami(p)
    p.add_argument('--durum', choices=KARAR_DURUMLARI)
    p = karar.add_parser('goster', help='Bir karari goster')
    p.add_argument('id', type=_id)
    okuma_kapsami(p)
    p = karar.add_parser('degistir', help='Karari yeni bir kayitla degistir; eski kayit degisti olur')
    p.add_argument('id', type=_id)
    _karar_alanlari(p, kapsam, required=False)
    p.add_argument('--yeni-id', type=_id, help='Yeni kaydin kimligi')
    p = karar.add_parser('gecmis', help='Karar zincirini goster')
    p.add_argument('id', type=_id)
    okuma_kapsami(p)

    # fikir
    fikir = eylemler('fikir', 'Fikir kayitlari (fikirler/<id>.md, kind idea)')
    p = fikir.add_parser('ekle', help='Yeni fikir')
    p.add_argument('--baslik', required=True)
    p.add_argument('--tur', choices=FIKIR_TURLERI, required=True)
    p.add_argument('--durum', choices=FIKIR_DURUMLARI, default='ham')
    p.add_argument('--aciklama', help='Fikrin metni')
    p.add_argument('--not', dest='not_', help='Tarihli gecmis satiri')
    p.add_argument('--etiket', action='append', default=[])
    p.add_argument('--id', type=_id, dest='kayit_id')
    kapsam(p)
    p = fikir.add_parser('liste', help='Fikirleri listele')
    liste_kapsami(p)
    p.add_argument('--durum', choices=FIKIR_DURUMLARI)
    p.add_argument('--tur', choices=FIKIR_TURLERI)
    p = fikir.add_parser('guncelle', help='Fikri guncelle; --not tarihli gecmis satiri ekler')
    p.add_argument('id', type=_id)
    p.add_argument('--durum', choices=FIKIR_DURUMLARI)
    p.add_argument('--tur', choices=FIKIR_TURLERI)
    p.add_argument('--not', dest='not_')

    # arastirma
    arastirma = eylemler('arastirma', 'Arastirma kayitlari (arastirmalar/<id>.md, kind research)')
    p = arastirma.add_parser('ekle', help='Yeni arastirma')
    p.add_argument('--baslik', required=True)
    p.add_argument('--konu', required=True)
    p.add_argument('--kaynak', action='append', default=[], help='http(s) URL veya var olan vault yolu; tekrarlanabilir')
    p.add_argument('--ozet', help='Bulgular / ozet metni')
    p.add_argument('--etiket', action='append', default=[])
    p.add_argument('--id', type=_id, dest='kayit_id')
    kapsam(p)
    p = arastirma.add_parser('liste', help='Arastirmalari listele')
    liste_kapsami(p)

    # otomasyon
    otomasyon = eylemler('otomasyon', 'Otomasyon kayitlari (otomasyonlar/<id>.md, kind automation)')
    p = otomasyon.add_parser('ekle', help='Yeni otomasyon (durum her zaman plan baslar)')
    p.add_argument('id', type=_id)
    p.add_argument('--baslik', help='Gorunen ad')
    p.add_argument('--amac', required=True)
    _otomasyon_alanlari(p)
    kapsam(p)
    p = otomasyon.add_parser('liste', help='Otomasyonlari listele')
    liste_kapsami(p)
    p.add_argument('--durum', choices=OTOMASYON_DURUMLARI)
    p = otomasyon.add_parser('guncelle', help='Otomasyonu guncelle; aktif icin dogrula + gerekirse yetki onayi sart')
    p.add_argument('id', type=_id)
    p.add_argument('--amac')
    p.add_argument('--durum', choices=OTOMASYON_DURUMLARI)
    _otomasyon_alanlari(p, guncelle=True)
    p = otomasyon.add_parser('calisma', help='Bir calismanin sonucunu kaydet')
    p.add_argument('id', type=_id)
    p.add_argument('--sonuc', choices=('ok', 'hata'), required=True)
    p.add_argument('--ozet', required=True, help='Kisa sonuc ozeti')
    p = otomasyon.add_parser('dogrula', help='Gorevi gercek OS zamanlayicisinda ara (hicbir zamanlayici girdisi olusturmaz)')
    p.add_argument('id', type=_id, nargs='?', help='Otomasyon kimligi (--hepsi ile verilmez)')
    p.add_argument('--hepsi', action='store_true', help='Butun otomasyon kayitlarini dogrula; biri hata verse de digerleri devam eder')
    p.add_argument('--aktif-et', action='store_true', help='Bulunursa (ve yetki kurali saglaniyorsa) durumu aktif yap')

    # yedek
    yedek = eylemler('yedek', 'Vault + indeks yedegi (zip + manifest.json)')
    p = yedek.add_parser('al', help='Zaman damgali yedek al')
    p.add_argument('--hedef', type=Path, help='Yedek klasoru (senkron klasoru veya vault icinde olamaz)')
    p.add_argument('--tut', type=int, help='Hedefte en fazla N yedek tut (eskiler silinir)')
    p = yedek.add_parser('liste', help='Yedekleri listele')
    p.add_argument('--hedef', type=Path)
    p = yedek.add_parser('dogrula', help='Yedekteki tum dosya hash degerlerini dogrula')
    p.add_argument('zip', type=Path)
    p = yedek.add_parser('geri-yukle', help='Yedegi bos/yeni bir klasore geri yukle (var olan vault ustune asla)')
    p.add_argument('zip', type=Path)
    p.add_argument('--hedef', type=Path, required=True, help='Bos veya var olmayan klasor')
    p.add_argument('--durum-hedef', type=Path, help='memory.sqlite3 kopyasinin yazilacagi bos klasor (istege bagli)')

    cihaz = eylemler('cihaz', 'Bu cihazin kurulum kontrolu')
    cihaz.add_parser('kontrol', help='State/yedek/senkron yollari, Python ve runtime pini; sorun varsa cikis 1')

    alan.add_parser('doktor', help='Kayit defteri, kapsam ve otomasyon tutarliligi + cihaz kontrolu')

    p = alan.add_parser('sizinti-tara', help='Kisisel veri izi tara (yerel kelime listesi, e-posta, anahtar desenleri); bulgu varsa cikis 1')
    p.add_argument('--yol', type=Path, help='Taranacak klasor (varsayilan kaynak depo, vault degil)')
    p.add_argument('--kelimeler', type=Path, help='Kelime listesi dosyasi (varsayilan ~/.config/hamzabeyin/sizinti-kelimeleri.txt)')

    senkron = alan.add_parser('senkron', help='Vault icin private git senkronu (git dizini vault disinda)')
    senkron.add_argument('senkron_eylem', nargs='?', choices=('kur', 'durum', 'calistir'), default='calistir',
                         help='kur | durum | calistir (varsayilan: calistir)')
    senkron.add_argument('--uzak', help='kur: private git deposu URL veya yolu')
    senkron.add_argument('--git-dir', type=Path, help='kur: vault disindaki git dizini')
    senkron.add_argument('--onayla-gizlilik', action='store_true',
                         help='kur: uzak deponun gizli oldugu dogrulanamadiginda bilincli onay')
    senkron.add_argument('--yerel-onayla', action='store_true',
                         help='calistir: kurulumda uzak surumden farkli bulunan yerel dosyalari bilincli olarak gonder')

    # Claude Code + Codex calisma sistemi (beyin_v3_worksystem): yazan eylemler --uygula olmadan onizlemedir.
    cs = eylemler('calisma-sistemi', 'Claude Code + Codex calisma sistemi: skill, ajan ve global talimat blogu')

    def istemci(parser):
        parser.add_argument('--istemci', default='claude,codex', help='claude, codex veya ikisi (varsayilan: claude,codex)')

    p = cs.add_parser('plan', help='Bu vault icin kurulumda ne yazilacagini goster (hicbir sey yazmaz)')
    istemci(p)
    p.add_argument('--python', help='Global blokta kullanilacak Python (varsayilan: bu yorumlayici)')
    p = cs.add_parser('kur', help='Kur veya guncelle; --uygula olmadan yalniz onizleme')
    istemci(p)
    p.add_argument('--python', help='Global blokta kullanilacak Python (varsayilan: bu yorumlayici)')
    p.add_argument('--uygula', action='store_true', help='Dosyalari gercekten yaz')
    cs.add_parser('durum', help='Kurulu dosyalarda sapma var mi; sorun varsa cikis 1')
    p = cs.add_parser('kaldir', help='Yalniz kurulumun yazdiklarini kaldir; --uygula olmadan onizleme')
    istemci(p)
    p.add_argument('--uygula', action='store_true', help='Gercekten kaldir')
    p = cs.add_parser('proje-bagla', help='Proje deposuna kisa AGENTS.md blogu ve CLAUDE.md @AGENTS.md satiri yaz')
    p.add_argument('klasor', type=Path, help='Proje klasoru')
    p.add_argument('--proje', type=_id, required=True, help='HamzaBeyin proje kimligi')
    p.add_argument('--kaldir', action='store_true', help='Blogu ve kurulumun ekledigi @AGENTS.md satirini kaldir')
    p.add_argument('--uygula', action='store_true', help='Gercekten yaz')

    # gunluk bakim (beyin_v3_gunluk): eksik/bozuk modul diger hb komutlarini durdurmaz.
    try:
        import beyin_v3_gunluk
        beyin_v3_gunluk.add_parser(alan)
    except Exception:
        pass
    return hb


def _karar_alanlari(parser, kapsam, required):
    parser.add_argument('--baslik', required=required)
    parser.add_argument('--karar', required=required, help='Karar metni')
    parser.add_argument('--gerekce', help='Gerekce')
    parser.add_argument('--alternatif', action='append', default=[], help='Degerlendirilen alternatif; tekrarlanabilir')
    parser.add_argument('--kaynak', action='append', default=[], help='Var olan vault yolu; tekrarlanabilir')
    parser.add_argument('--etiket', action='append', default=[])
    kapsam(parser)


def _otomasyon_alanlari(parser, guncelle=False):
    parser.add_argument('--calisma-alani', help='Calistigi klasor/depo/sistem')
    parser.add_argument('--yetki', action='append', default=[], help='Gereken yetki; tekrarlanabilir')
    parser.add_argument('--siklik', help='Ornek: gunluk 09:00, saatlik')
    parser.add_argument('--zamanlayici-tur', choices=ZAMANLAYICILAR)
    parser.add_argument('--zamanlayici-ad', help='Zamanlayicidaki gorev adi / etiket')
    parser.add_argument('--dis-sistem', choices=('evet', 'hayir'), help='Dis sisteme yazar/gonderir mi')
    parser.add_argument('--fayda', help='Beklenen fayda')
    parser.add_argument('--yetki-onayi-kim', help='Dis sistem yetkisini onaylayan kisi')
    parser.add_argument('--yetki-onayi-kapsam', help='Onaylanan yetki kapsami')
    if guncelle:
        parser.add_argument('--yetki-onayi-kaldir', action='store_true', help='Kayitli yetki onayini kaldir')


# ---------------------------------------------------------------- yardimcilar

def _kapsam():
    try:
        import beyin_v3_kapsam
    except ImportError as exc:
        raise HbHatasi('beyin_v3_kapsam.py bulunamadi; HamzaBeyin kapsam modulu kurulu olmali') from exc
    return beyin_v3_kapsam


def _parse(text):
    from beyin_v3_sync import parse
    return parse(text)


def _render(metadata, body):
    from beyin_v3_sync import render
    return render(metadata, body)


def _bugun():
    return date.today().isoformat()


def _simdi():
    return datetime.now().astimezone().isoformat(timespec='seconds')


_FOLD = str.maketrans({'ş': 's', 'ğ': 'g', 'ü': 'u', 'ö': 'o', 'ç': 'c', 'ı': 'i', 'â': 'a', 'î': 'i', 'û': 'u'})


def _slug(text, limit=48):
    text = unicodedata.normalize('NFC', str(text)).replace('İ', 'i').replace('I', 'i').lower().translate(_FOLD)
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii')
    text = re.sub(r'[^a-z0-9]+', '-', text).strip('-')[:limit].strip('-')
    return text or 'kayit'


def _hassas(name):
    from beyin_v3_hygiene import sensitive_excluded
    return sensitive_excluded(name)


def _goreli(vault, value, *, must_exist=True, what='yol'):
    """Vault icinde kalan, goreli bir POSIX yolu; '..' ve mutlak yol reddedilir."""
    if not isinstance(value, str) or not value.strip():
        raise HbHatasi(what + ' bos olamaz')
    raw = value.strip().replace('\\', '/')
    path = PurePosixPath(raw)
    if path.is_absolute() or re.match(r'^[A-Za-z]:', raw) or '..' in path.parts:
        raise HbHatasi(what + ' vault icinde goreli olmali: ' + value)
    full = (vault / path.as_posix())
    try:
        resolved = full.resolve()
    except OSError as exc:
        raise HbHatasi(what + ' cozumlenemedi: ' + value) from exc
    if not resolved.is_relative_to(vault):
        raise HbHatasi(what + ' vault disina cikiyor: ' + value)
    if must_exist and not full.exists():
        raise HbHatasi(what + ' vault icinde bulunamadi: ' + value)
    return path.as_posix().rstrip('/')


def _atomik(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as out:
            out.write(data if isinstance(data, bytes) else data.encode('utf-8'))
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def _kilit(vault):
    from beyin_v3_notes import vault_locked
    with vault_locked(vault) as folder:
        yield folder


def hamzabeyin_kok(environ=None):
    """Makineye yerel HamzaBeyin klasoru (yedekler, vault.git, senkron ayari).

    Windows'ta %LOCALAPPDATA% DEGIL %USERPROFILE%\\.hamzabeyin: MSIX paketli bir uygulamadan (Claude Desktop)
    baslayan surecin %LOCALAPPDATA% altinda actigi yeni klasor Packages\\<paket>\\LocalCache altina
    sessizce yonlendirilir; Codex, git hook'lari ve Gorev Zamanlayici onu goremez ve uygulama
    sifirlaninca silinir."""
    environ = os.environ if environ is None else environ
    if sys.platform == 'win32':
        return Path(environ.get('USERPROFILE') or Path.home()) / '.hamzabeyin'
    if sys.platform == 'darwin':
        return Path.home() / 'Library/Application Support/hamzabeyin'
    return Path(environ.get('XDG_DATA_HOME') or (Path.home() / '.local/share')) / 'hamzabeyin'


def msix_sanal(path, environ=None):
    """MSIX sanallastirilmis bir yol mu (%LOCALAPPDATA%\\Packages\\... veya ...\\Packages\\*\\LocalCache)."""
    environ = os.environ if environ is None else environ
    # Ayni klasorun farkli yazimlari esit sayilir: cihaz_kontrol state'i resolve() eder, %LOCALAPPDATA% ise
    # ham kalir (macOS /var -> /private/var, Windows 8.3 kisa adi RUNNER~1, '..' iceren yollar).
    yollar = _yol_bicimleri(path)
    yereller = _yol_bicimleri(environ.get('LOCALAPPDATA') or '')
    for text in yollar:
        if any(local and text.startswith(local + '/packages/') for local in yereller):
            return True
        if re.search(r'/appdata/local/packages/[^/]+/localcache(/|$)', text):
            return True
    return False


def _yol_bicimleri(value):
    """Bir yolun karsilastirma bicimleri: yazildigi hali ve cozulmus hali (/ ayracli, casefold)."""
    if not str(value):
        return set()
    bicimler = {str(value)}
    try:
        bicimler.add(os.path.realpath(str(value)))
    except (OSError, ValueError):
        pass
    return {b.replace('\\', '/').rstrip('/').casefold() for b in bicimler}


# Upstream sync_location'in tanimadigi servisler: klasor adi (casefold) -> servis.
EK_SENKRON = (('my drive', 'google-drive'), ('google drive', 'google-drive'), ('googledrive', 'google-drive'),
              ('pcloud', 'pcloud'), ('pcloud drive', 'pcloud'), ('pclouddrive', 'pcloud'),
              ('nextcloud', 'nextcloud'), ('owncloud', 'owncloud'), ('mega', 'mega'), ('megasync', 'mega'),
              ('mega downloads', 'mega'), ('box', 'box'), ('box sync', 'box'), ('box drive', 'box'),
              ('synologydrive', 'synology-drive'), ('synology drive', 'synology-drive'), ('syncthing', 'syncthing'))


def _ek_senkron(path):
    """Google Drive (G:/My Drive, GoogleDrive-<hesap>), pCloud, Nextcloud, ownCloud, MEGA, Box,
    Synology Drive ve Syncthing (.stfolder iceren ata klasor)."""
    path = Path(path)
    for part in path.parts:
        folded = part.casefold().rstrip('/\\')
        if folded.startswith('googledrive-'):
            return 'google-drive'
        for name, service in EK_SENKRON:
            if folded == name or folded.startswith(name + ' - ') or folded.startswith(name + ' ('):
                return service
    try:
        for parent in [path, *path.parents]:
            if (parent / '.stfolder').exists():
                return 'syncthing'
    except OSError:
        pass
    return None


def senkron_klasoru(path):
    """Yolun bir dosya senkron servisinde olup olmadigi (yalniz yol incelemesi; Syncthing icin
    ata klasorlerde .stfolder aranir)."""
    ek = _ek_senkron(path)
    try:
        from beyin_v3_devices import sync_location
        service = sync_location(path)['service'] or ek
    except Exception:
        text = Path(path).as_posix() + '/'
        service = next((name for marker, name in (('/OneDrive', 'onedrive'), ('/Dropbox/', 'dropbox'),
                                                    ('/iCloudDrive/', 'icloud'), ('Library/Mobile Documents/', 'icloud'),
                                                    ('/Google Drive/', 'google-drive'), ('Library/CloudStorage/', 'cloud'))
                        if marker in text), None) or ek
    return service


def _guvenli_hedef(path, vault, what):
    """Vault icinde ya da bir senkron klasorunde olan hedefi reddeder; cozumlenmis yolu dondurur."""
    resolved = Path(path).expanduser().resolve()
    if resolved == vault or resolved.is_relative_to(vault):
        raise HbHatasi(what + ' vault icinde olamaz: ' + str(resolved))
    service = senkron_klasoru(resolved)
    if service:
        raise HbHatasi(what + ' bir senkron klasorunde (' + service + ') olamaz: ' + str(resolved))
    return resolved


class Baglam:
    """Bir hb komutunun vault/state/motor baglami. SyncEngine yalniz gerektiginde acilir."""

    def __init__(self, vault, state, load_sync):
        self.vault = Path(vault).resolve()
        self.state = Path(state)
        self._load_sync = load_sync
        self._sync = None
        self.yazilan = []

    @property
    def sync(self):
        if self._sync is None:
            self._sync = self._load_sync()(self.vault, self.state)
        return self._sync

    # -- kayit defteri
    def defter(self):
        """(ham veri, ham baytlar). Dosya yoksa bos defter. Gecersizse KapsamHatasi yukari cikar."""
        path = self.vault / REGISTRY_FILE
        if not path.exists():
            return {'schema': 1, 'firmalar': {}}, None
        if path.is_symlink() or not path.is_file():
            raise HbHatasi(REGISTRY_FILE + ' vault icinde normal bir dosya olmali')
        raw = path.read_bytes()
        _kapsam().load_registry(self.vault)  # bozuk defter hicbir degisiklikle ezilmez
        data = json.loads(raw.decode('utf-8-sig'))
        data.setdefault('firmalar', {})
        return data, raw

    def defter_yaz(self, data, eski):
        path = self.vault / REGISTRY_FILE
        text = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
        with _kilit(self.vault):
            current = path.read_bytes() if path.exists() else None
            if current != eski:
                raise HbHatasi(REGISTRY_FILE + ' okunduktan sonra degisti; komutu yeniden calistir')
            _kapsam().validate_registry(json.loads(text))  # yazmadan once
            _atomik(path, text)
            try:
                _kapsam().load_registry(self.vault)
            except Exception as exc:
                self._defter_geri(current)
                raise HbHatasi('kayit defteri dogrulanamadi, degisiklik geri alindi: ' + str(exc)) from exc
        self.yazilan.append(REGISTRY_FILE)
        return text.encode('utf-8')

    def defter_geri_al(self, yazilan, eski):
        """Sonraki adim basarisiz olursa defteri, baskasi degistirmediyse, eski haline dondurur."""
        path = self.vault / REGISTRY_FILE
        with _kilit(self.vault):
            if (path.read_bytes() if path.exists() else None) == yazilan:
                self._defter_geri(eski)

    def _defter_geri(self, eski):
        path = self.vault / REGISTRY_FILE
        if eski is None:
            if path.exists():
                path.unlink()
        else:
            _atomik(path, eski)

    def kayit(self):
        """Kapsam kapisi icin dogrulanmis defter (load_registry ciktisi)."""
        return _kapsam().load_registry(self.vault)

    # -- notlar
    def not_olustur(self, source, text, metadata):
        if (self.vault / source).exists():
            raise HbHatasi('kaynak zaten var, uzerine yazilmaz: ' + source)
        for part in PurePosixPath(source).parts[:-1]:
            if _hassas(part):
                raise HbHatasi('klasor adi hassas kelime iceriyor ve indeks disinda kalir: ' + part)
        result = self.sync.note_create(source, text, metadata)
        self.yazilan.append(source)
        return result

    def not_oku(self, source):
        read = self.sync.note_read(source)
        if not read.get('exists'):
            raise HbHatasi('kaynak bulunamadi: ' + source)
        metadata, body = _parse(read['content'])
        return read, metadata, body

    def not_guncelle(self, source, degistir, satir=None, bolum=None):
        """Beklenen SHA-256 ile tum metni hedefli tek duzenlemeyle degistirir (note_edit)."""
        read, metadata, body = self.not_oku(source)
        yeni = degistir(dict(metadata))
        yeni['updated_at'] = _bugun()
        if satir:
            body = _bolume_ekle(body, bolum, satir)
        content = _render(yeni, body)
        if content == read['content']:
            return {'status': 'unchanged', 'source': source}
        result = self.sync.note_edit({'source': source, 'expected_sha256': read['sha256'],
                                      'edits': [{'old': read['content'], 'new': content}]})
        self.yazilan.append(source)
        return result


def _bolume_ekle(body, bolum, satir):
    """'## bolum' basliginin sonuna bir satir ekler; baslik yoksa sona acar."""
    lines = body.rstrip('\n').split('\n') if body.strip() else []
    heading = '## ' + bolum
    if heading in lines:
        index = lines.index(heading) + 1
        while index < len(lines) and not lines[index].startswith('## '):
            index += 1
        while index > 0 and not lines[index - 1].strip():
            index -= 1
        lines.insert(index, satir)
    else:
        lines += ['', heading, '', satir]
    return '\n'.join(lines) + '\n'


def kayitlar(vault, klasor, kind=None):
    """Bir klasordeki Markdown kayitlari (salt okuma; ayrisamayan dosya atlanir)."""
    vault = Path(vault)
    base = vault / klasor
    out = []
    if not base.is_dir():
        return out
    for path in sorted(base.rglob('*.md')):
        relative = path.relative_to(vault)
        if path.is_symlink() or any(part.startswith('.') for part in relative.parts):
            continue
        try:
            metadata, body = _parse(path.read_text(encoding='utf-8'))
        except (OSError, ValueError, UnicodeError):
            continue
        if kind is not None and metadata.get('kind') != kind:
            continue
        out.append(dict(metadata, source=relative.as_posix(), text=body))
    return out


def _bul(vault, kind, kayit_id):
    for record in kayitlar(vault, KOKLER[kind], kind):
        if record.get('id') == kayit_id:
            return record
    raise HbHatasi(kind + ' kaydi bulunamadi: ' + kayit_id)


def _yeni_id(vault, kind, onek, baslik, verilen):
    root = KOKLER[kind]
    if verilen:
        if (vault / root / (verilen + '.md')).exists() or any(r.get('id') == verilen for r in kayitlar(vault, root)):
            raise HbHatasi('kimlik zaten kullaniliyor: ' + verilen)
        return verilen
    base = onek + date.today().strftime('%Y%m%d') + '-' + _slug(baslik, 40)
    taken = {r.get('id') for r in kayitlar(vault, root)}
    candidate, n = base, 2
    while candidate in taken or (vault / root / (candidate + '.md')).exists():
        candidate, n = base + '-' + str(n), n + 1
    return candidate


def _gorunur(k, reg, record, aktif_firma, tum_firmalar=False, scope_of=None):
    """MIMARI 3.4 kapi kurali (beyin_v3_kapsam.allowed): kati firma kaydi yalniz kendi kapsaminda gorunur."""
    try:
        return k.allowed(reg, record, aktif_firma, all_firms=tum_firmalar, scope_of=scope_of)
    except Exception:
        return False  # fail-closed


def _scope_of(k, vault):
    resolver = getattr(k, '_project_scope_resolver', None)
    try:
        return resolver(vault) if resolver else None
    except Exception:
        return None


def _kapsam_firmasi(baglam, proje, firma):
    """--proje/--firma'dan aktif firmayi cozer; celiskiyi reddeder."""
    if proje:
        bagli = _kapsam().firm_of_project(baglam.kayit(), proje)
        if firma and bagli and bagli != firma:
            raise HbHatasi('proje ' + proje + ' firmaya ' + bagli + ' bagli; --firma ' + firma + ' ile celisiyor')
        return firma or bagli
    return firma


def _firma_var(data, firma):
    if firma and firma not in data.get('firmalar', {}):
        raise HbHatasi('firma kayit defterinde yok: ' + firma + ' (once hb firma ekle)')


def _kaynaklar(vault, values, url_izinli=False):
    out = []
    for value in values or ():
        if url_izinli and re.match(r'^https?://\S+$', value.strip()):
            out.append(value.strip())
        else:
            ref = _goreli(vault, value, what='kaynak')
            if not (vault / ref).is_file():
                raise HbHatasi('kaynak bir dosya olmali: ' + value)
            out.append(ref)
    return list(dict.fromkeys(out))


def _ozet(record, *fields):
    return {key: record.get(key) for key in ('id', 'title', 'source') + fields if record.get(key) is not None}


def _liste(baglam, kind, args, filtre=None, fields=()):
    k = _kapsam()
    reg = baglam.kayit()
    aktif = _kapsam_firmasi(baglam, getattr(args, 'proje', None), getattr(args, 'firma', None))
    scope_of = _scope_of(k, baglam.vault)
    out, gizli = [], 0
    for record in kayitlar(baglam.vault, KOKLER[kind], kind):
        if args.proje and record.get('project') != args.proje:
            continue
        if args.firma and record.get('firma') not in (None, args.firma):
            continue
        if args.firma and record.get('firma') is None and k.firm_of_record(reg, record, scope_of) != args.firma:
            continue
        if filtre and not filtre(record):
            continue
        if not _gorunur(k, reg, record, aktif, args.tum_firmalar, scope_of):
            gizli += 1
            continue
        out.append(_ozet(record, 'status', 'durum', 'project', 'firma', 'tarih', 'updated_at', *fields))
    result = {'status': 'ok', 'kayitlar': out, 'sayi': len(out)}
    if gizli:
        result['kapsam_disi'] = gizli
        result['not'] = str(gizli) + ' kayit kati firma kapsami nedeniyle gizlendi; --firma veya --tum-firmalar kullan'
    return result


def _okuma_kapisi(baglam, args):
    """Tek kayit okuyan komutlarin kapisi (liste ile ayni kural): record -> gorunur mu.

    Aktif firma yalniz acik --firma (ya da --proje) ile secilir; --tum-firmalar kati firmalari da acar.
    Bozuk kayit defteri komutu reddeder (KapsamHatasi), fail-closed."""
    k = _kapsam()
    reg = baglam.kayit()
    firma_arg = getattr(args, 'firma', None)
    if firma_arg:
        _firma_var(reg, firma_arg)
    aktif = _kapsam_firmasi(baglam, getattr(args, 'proje', None), firma_arg)
    tum = bool(getattr(args, 'tum_firmalar', False))
    scope_of = _scope_of(k, baglam.vault)
    return lambda record: _gorunur(k, reg, record, aktif, tum, scope_of)


KAPSAM_DISI = ' (yoksa kati firma kapsami disinda olabilir: --firma <id> veya --tum-firmalar)'


def _ortak_meta(baglam, args, kind, kayit_id, baslik):
    data, _ = baglam.defter()
    firma = getattr(args, 'firma', None)
    proje = getattr(args, 'proje', None)
    _firma_var(data, firma)
    firma = _kapsam_firmasi(baglam, proje, firma) if proje else firma
    meta = {'id': kayit_id, 'kind': kind, 'title': baslik}
    if proje:
        meta['project'] = proje
    if firma:
        meta['firma'] = firma
    meta['tarih'] = _bugun()
    meta['updated_at'] = _bugun()
    if getattr(args, 'etiket', None):
        meta['tags'] = list(dict.fromkeys(args.etiket))
    return meta


# ---------------------------------------------------------------- firma

def firma(baglam, args):
    eylem = args.hb_eylem
    if eylem == 'liste':
        data, _ = baglam.defter()
        out = [{'id': key, 'ad': value.get('ad'), 'tur': value.get('tur'), 'izolasyon': value.get('izolasyon'),
                'projeler': value.get('projeler', []), 'klasorler': value.get('klasorler', [])}
               for key, value in sorted(data['firmalar'].items())]
        return {'status': 'ok', 'firmalar': out, 'sayi': len(out)}
    if eylem == 'goster':
        data, _ = baglam.defter()
        if args.id not in data['firmalar']:
            raise HbHatasi('firma bulunamadi: ' + args.id)
        source = 'firmalar/' + args.id + '/genel-bakis.md'
        return {'status': 'ok', 'firma': dict(data['firmalar'][args.id], id=args.id),
                'not': source if (baglam.vault / source).exists() else None}
    if eylem == 'ekle':
        return _firma_ekle(baglam, args)
    return _firma_guncelle(baglam, args)


def _klasor_listesi(baglam, values):
    out = []
    for value in values:
        folder = _goreli(baglam.vault, value, must_exist=False, what='klasor')
        if any(_hassas(part) for part in PurePosixPath(folder).parts):
            raise HbHatasi('klasor adi hassas kelime iceriyor ve indeks disinda kalir: ' + folder)
        out.append(folder)
    return out


def _firma_ekle(baglam, args):
    if _hassas(args.id):
        raise HbHatasi('firma kimligi hassas bir kelime iceriyor (klasoru indeks disinda kalir): ' + args.id)
    data, eski = baglam.defter()
    if args.id in data['firmalar']:
        raise HbHatasi('firma zaten var: ' + args.id + ' (hb firma guncelle)')
    izolasyon = args.izolasyon or ('kati' if args.tur in KATI_VARSAYILAN else 'acik')
    klasorler = list(dict.fromkeys(['firmalar/' + args.id] + _klasor_listesi(baglam, args.klasor)))
    data['firmalar'][args.id] = {'ad': args.ad, 'tur': args.tur, 'izolasyon': izolasyon,
                                 'projeler': [], 'klasorler': klasorler}
    data.setdefault('schema', 1)
    yazilan = baglam.defter_yaz(data, eski)
    source = 'firmalar/' + args.id + '/genel-bakis.md'
    note = None
    if not (baglam.vault / source).exists():
        meta = {'id': 'firma-' + args.id, 'kind': 'firma', 'title': args.ad, 'firma': args.id, 'ad': args.ad,
                'tur': args.tur, 'izolasyon': izolasyon, 'updated_at': _bugun()}
        body = ('# ' + args.ad + '\n\n- Tur: ' + args.tur + '\n- Izolasyon: ' + izolasyon +
                '\n\n## Notlar\n\n')
        try:
            note = baglam.not_olustur(source, body, meta)
        except Exception:
            baglam.defter_geri_al(yazilan, eski)
            raise
    return {'status': 'ok', 'eylem': 'eklendi', 'firma': dict(data['firmalar'][args.id], id=args.id),
            'not': source, 'not_olusturuldu': note is not None}


def _firma_guncelle(baglam, args):
    data, eski = baglam.defter()
    entry = data['firmalar'].get(args.id)
    if entry is None:
        raise HbHatasi('firma bulunamadi: ' + args.id)
    for key in ('ad', 'tur', 'izolasyon'):
        if getattr(args, key) is not None:
            entry[key] = getattr(args, key)
    klasorler = list(entry.get('klasorler', []))
    for folder in _klasor_listesi(baglam, args.klasor):
        if folder not in klasorler:
            klasorler.append(folder)
    for value in args.klasor_cikar:
        folder = _goreli(baglam.vault, value, must_exist=False, what='klasor')
        if folder not in klasorler:
            raise HbHatasi('klasor firmada kayitli degil: ' + folder)
        klasorler.remove(folder)
    entry['klasorler'] = klasorler
    onceki = json.loads(eski.decode('utf-8-sig'))['firmalar'].get(args.id) if eski else None
    if onceki == entry:
        return {'status': 'ok', 'eylem': 'degismedi', 'firma': dict(entry, id=args.id)}
    yazilan = baglam.defter_yaz(data, eski)
    source = 'firmalar/' + args.id + '/genel-bakis.md'
    note = None
    if (baglam.vault / source).exists():
        try:
            _, meta, _ = baglam.not_oku(source)
            if meta.get('kind') == 'firma':
                note = baglam.not_guncelle(source, lambda m: dict(m, title=entry['ad'], ad=entry['ad'],
                                                                  tur=entry['tur'], izolasyon=entry['izolasyon']))
        except Exception:
            baglam.defter_geri_al(yazilan, eski)
            raise
    return {'status': 'ok', 'eylem': 'guncellendi', 'firma': dict(entry, id=args.id),
            'not_guncellendi': bool(note and note.get('status') == 'written')}


# ---------------------------------------------------------------- proje

def _proje_firmasi(data, proje):
    for key, value in data['firmalar'].items():
        if proje in value.get('projeler', []):
            return key
    return None


def _proje_kapsami(vault, proje):
    """notes/<proje> klasorunu .beyin-projects.json'a ekler (mevcut proje kapsami mekanizmasi)."""
    import beyin_v3_projects as projects
    folder = 'notes/' + proje
    report = projects.check_project_scopes(vault)
    folders = report.get('folders') if isinstance(report.get('folders'), dict) else {}
    if folders.get(folder) == proje:
        return 'mevcut'
    if folder in folders:
        return 'baska-projeye-bagli'
    try:
        projects.manage(vault, 'add', folder=folder, project=proje)
    except (ValueError, OSError) as exc:
        return 'eklenemedi: ' + str(exc)
    return 'eklendi'


def proje(baglam, args):
    eylem = args.hb_eylem
    if eylem == 'liste':
        return _proje_liste(baglam, args)
    if eylem == 'goster':
        return _proje_goster(baglam, args.id)
    if eylem == 'durum':
        return proje_durum(baglam, args.id, args.limit)
    if eylem == 'ekle':
        return _proje_ekle(baglam, args)
    return _proje_bagla(baglam, args)


def _proje_notu(vault, proje):
    return 'notes/' + proje + '/genel-bakis.md'


def _bilincli_firmasiz(data):
    """Kayit defterindeki `firmasiz_projeler` listesi; bicimi bozuksa bos kume (doktor ayrica uyarir)."""
    value = (data or {}).get('firmasiz_projeler')
    if not isinstance(value, list):
        return set()
    return {item for item in value if isinstance(item, str) and item}


def _firmasiz_bicimi_gecerli(data):
    value = (data or {}).get('firmasiz_projeler', [])
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def _katla_id(value):
    return unicodedata.normalize('NFC', value).strip().casefold()


def _firmasizdan_cikar(data, proje_id):
    """Proje bir firmaya yazilirken bilincli firmasiz listesinden cikarilir; degistiyse True."""
    bilincli = _bilincli_firmasiz(data)
    kalan = {p for p in bilincli if _katla_id(p) != _katla_id(proje_id)}
    if kalan == bilincli:
        return False
    data['firmasiz_projeler'] = sorted(kalan)
    return True


def _proje_meta(vault, proje):
    path = vault / _proje_notu(vault, proje)
    if not path.is_file():
        return None
    try:
        return _parse(path.read_text(encoding='utf-8'))[0]
    except (OSError, ValueError, UnicodeError):
        return {}


def _proje_liste(baglam, args=None):
    data, _ = baglam.defter()
    k = _kapsam()
    firma_arg = getattr(args, 'firma', None)
    _firma_var(data, firma_arg)
    tum = bool(getattr(args, 'tum_firmalar', False))
    ids = {p: key for key, value in data['firmalar'].items() for p in value.get('projeler', [])}
    notes = baglam.vault / 'notes'
    if notes.is_dir():
        for child in notes.iterdir():
            if child.is_dir() and not child.name.startswith('.') and (child / 'genel-bakis.md').is_file():
                ids.setdefault(child.name, None)
    out = []
    for proje_id in sorted(ids):
        meta = _proje_meta(baglam.vault, proje_id)
        firma_id = ids[proje_id]
        if firma_id and k.is_strict(data, firma_id) and not tum and firma_id != firma_arg:
            # Kayit defterindeki kimlik gorunur; kati firmanin not icerigi (ad/durum) kapsam disi.
            out.append({'id': proje_id, 'firma': firma_id, 'not': meta is not None, 'kapsam_disi': True})
            continue
        out.append({'id': proje_id, 'firma': firma_id, 'not': meta is not None,
                    'ad': (meta or {}).get('title'), 'durum': (meta or {}).get('durum')})
    return {'status': 'ok', 'projeler': out, 'sayi': len(out)}


def _proje_goster(baglam, proje_id):
    data, _ = baglam.defter()
    meta = _proje_meta(baglam.vault, proje_id)
    firma_id = _proje_firmasi(data, proje_id)
    if meta is None and firma_id is None:
        raise HbHatasi('proje bulunamadi: ' + proje_id)
    fields = {key: meta.get(key) for key in ('title', 'kind', 'project', 'firma', 'repo', 'yol', 'durum', 'updated_at')
              if meta and meta.get(key) is not None}
    return {'status': 'ok', 'proje': dict(fields, id=proje_id, firma=firma_id),
            'not': _proje_notu(baglam.vault, proje_id) if meta is not None else None}


def _proje_ekle(baglam, args):
    data, eski = baglam.defter()
    _firma_var(data, args.firma)
    mevcut = _proje_firmasi(data, args.id)
    if mevcut:
        raise HbHatasi('proje zaten ' + mevcut + ' firmasina kayitli: ' + args.id + ' (hb proje bagla)')
    source = _proje_notu(baglam.vault, args.id)
    not_var = (baglam.vault / source).exists()
    # Firmasiz ve notu zaten olan proje: notun baytlarina dokunulmaz, yalniz proje kapsami eklenir
    # (hb doktor "kayit defterinde olmayan proje klasorleri" uyarisinin onerdigi duzeltme).
    yazilan = None
    if args.firma:
        if not _firmasiz_bicimi_gecerli(data):
            raise HbHatasi('kayit defterinde firmasiz_projeler gecersiz (liste ve yalniz metin olmali); '
                           '.hamzabeyin.json dosyasini duzeltin')
        data['firmalar'][args.firma].setdefault('projeler', []).append(args.id)
        _firmasizdan_cikar(data, args.id)
        yazilan = baglam.defter_yaz(data, eski)
    note = None
    if not not_var:
        meta = {'kind': 'proje', 'project': args.id, 'title': args.ad or args.id, 'durum': args.durum,
                'updated_at': _bugun()}
        for key in ('firma', 'repo', 'yol'):
            if getattr(args, key):
                meta[key] = getattr(args, key)
        body = ('# ' + (args.ad or args.id) + '\n\n' + ('- Firma: ' + args.firma + '\n' if args.firma else '') +
                ('- Repo: ' + args.repo + '\n' if args.repo else '') + ('- Yerel klasor: ' + args.yol + '\n' if args.yol else '') +
                '\n## Genel bakis\n\n')  # durum yalniz frontmatter'da; hb proje bagla --durum govdeyle celismez
        try:
            note = baglam.not_olustur(source, body, meta)
        except Exception:
            if yazilan is not None:
                baglam.defter_geri_al(yazilan, eski)
            raise
    scope = 'atlandi' if args.kapsam_yok else _proje_kapsami(baglam.vault, args.id)
    return {'status': 'ok', 'eylem': 'eklendi', 'proje': args.id, 'firma': args.firma, 'not': source,
            'not_olusturuldu': note is not None, 'not_korundu': not_var, 'proje_kapsami': scope}


def _proje_bagla(baglam, args):
    if args.firma and args.firmasiz:
        raise HbHatasi('--firma ve --firmasiz birlikte kullanilamaz')
    data, eski = baglam.defter()
    _firma_var(data, args.firma)
    onceki = _proje_firmasi(data, args.id)
    source = _proje_notu(baglam.vault, args.id)
    if onceki is None and not (baglam.vault / source).exists():
        raise HbHatasi('proje bulunamadi: ' + args.id + ' (hb proje ekle)')
    yazilan = None
    hedef = None if args.firmasiz else (args.firma or onceki)
    degisti = hedef != onceki
    if degisti:
        for value in data['firmalar'].values():
            if args.id in value.get('projeler', []):
                value['projeler'].remove(args.id)
        if hedef:
            data['firmalar'][hedef].setdefault('projeler', []).append(args.id)
    # Bilincli firmasiz projeler kayit defterinde tutulur: not bicimine dokunulmaz, izolasyon kapisi
    # bu listeyi okumaz (firmasiz proje zaten acik kapsamdadir); yalniz hb doktor uyarisini susturur.
    if (args.firmasiz or hedef) and not _firmasiz_bicimi_gecerli(data):
        raise HbHatasi('kayit defterinde firmasiz_projeler gecersiz (liste ve yalniz metin olmali); '
                       '.hamzabeyin.json dosyasini duzeltin')
    bilincli = _bilincli_firmasiz(data)
    if args.firmasiz and _katla_id(args.id) not in {_katla_id(p) for p in bilincli}:
        data['firmasiz_projeler'] = sorted(bilincli | {args.id})
        degisti = True
    elif hedef and _firmasizdan_cikar(data, args.id):
        degisti = True
    if degisti:
        yazilan = baglam.defter_yaz(data, eski)
    note = None
    meta = _proje_meta(baglam.vault, args.id)
    changes = {key: getattr(args, key) for key in ('repo', 'yol', 'durum') if getattr(args, key) is not None}
    if meta is not None and meta.get('kind') == 'proje' and (changes or meta.get('firma') != hedef):
        def degistir(m):
            m.update(changes)
            if hedef:
                m['firma'] = hedef
            else:
                m.pop('firma', None)
            return m
        try:
            note = baglam.not_guncelle(source, degistir)
        except Exception:
            if yazilan is not None:
                baglam.defter_geri_al(yazilan, eski)
            raise
    elif changes and meta is not None:
        # Elle yazilmis bir proje notunun frontmatter bicimine dokunulmaz.
        return {'status': 'ok', 'eylem': 'baglandi', 'proje': args.id, 'firma': hedef, 'onceki_firma': onceki,
                'not_guncellendi': False,
                'not': 'proje notu hb ile olusturulmadi (kind proje degil); repo/yol/durum notta elle guncellenmeli'}
    return {'status': 'ok', 'eylem': 'baglandi', 'proje': args.id, 'firma': hedef, 'onceki_firma': onceki,
            'not_guncellendi': bool(note and note.get('status') == 'written')}


def _companion_last_session(vault):
    for child in sorted(Path(vault).iterdir()):
        if child.is_dir() and 'companion' in child.name.casefold() and (child / 'Last-Session.md').is_file():
            return child / 'Last-Session.md'
    return None


def _kartlar(text):
    starts = [m.start() for m in re.finditer(r'(?m)^## ', text)]
    return [text[start:(starts[i + 1] if i + 1 < len(starts) else len(text))].strip() for i, start in enumerate(starts)]


def _kelime(text, word):
    return re.search(r'(?<![\w-])' + re.escape(word) + r'(?![\w-])', text, re.I) is not None


def proje_durum(baglam, proje_id, limit=5):
    """Proje ozeti: genel bakis + acik gorevler + aktif kararlar + son receipt ve Last-Session kartlari.

    Her parca kapsam kapisindan projenin firmasiyla gecer; private ve untrusted kayitlar alinmaz."""
    k = _kapsam()
    reg = baglam.kayit()
    data, _ = baglam.defter()
    firma_id = k.firm_of_project(reg, proje_id)
    scope_of = _scope_of(k, baglam.vault)
    meta = _proje_meta(baglam.vault, proje_id)
    if meta is None and _proje_firmasi(data, proje_id) is None:
        raise HbHatasi('proje bulunamadi: ' + proje_id)
    limit = max(1, min(int(limit), 50))

    def uygun(record):
        if record.get('visibility') == 'private' or 'untrusted' in (record.get('kind'), record.get('status'), record.get('trust')):
            return False
        return _gorunur(k, reg, record, firma_id, scope_of=scope_of)

    def tarih(record):
        return str(record.get('updated_at') or record.get('created_at') or record.get('tarih') or '')

    genel = None
    source = _proje_notu(baglam.vault, proje_id)
    if meta is not None:
        record = dict(meta, source=source)
        record.setdefault('project', proje_id)
        if uygun(record):
            body = _parse((baglam.vault / source).read_text(encoding='utf-8'))[1]
            genel = {'source': source, 'title': meta.get('title'), 'durum': meta.get('durum'),
                     'repo': meta.get('repo'), 'metin': body.strip()[:2000]}
    gorevler = [r for r in kayitlar(baglam.vault, 'tasks', 'task')
                if r.get('project') == proje_id and r.get('status') not in ACIK_GOREV and uygun(r)]
    gorevler.sort(key=tarih, reverse=True)
    kararlar = [r for r in kayitlar(baglam.vault, 'kararlar', 'decision')
                if r.get('project') == proje_id and r.get('status', 'aktif') == 'aktif' and uygun(r)]
    kararlar.sort(key=tarih, reverse=True)
    # Receipt: refs bu projenin notlarina ya da projesi bu olan kaynaklara isaret eder; her ref kapidan gecmeli.
    receipts = []
    ozet_kapisi = k.Scope(reg, firma_id)
    proje_onekleri = ('notes/' + proje_id + '/',)
    for record in kayitlar(baglam.vault, 'receipts'):
        if record.get('kind') != 'receipt':
            continue
        refs = [ref for ref in record.get('refs', []) if isinstance(ref, str)]
        if not (record.get('project') == proje_id or any(ref.startswith(proje_onekleri) for ref in refs)):
            continue
        if not uygun(record) or not all(uygun(_ref_kaydi(baglam.vault, ref)) for ref in refs):
            continue  # receipt'in kendi firma/project damgasi da kapidan gecer
        if ozet_kapisi.summary_hidden(record.get('text')):
            continue  # ozet baska bir kati firmayi aniyor
        receipts.append({'source': record['source'], 'created_at': record.get('created_at'),
                         'ozet': record['text'].strip()[:600], 'refs': refs})
    receipts.sort(key=lambda r: str(r.get('created_at') or ''), reverse=True)
    # Last-Session kartlari: projeyi anan, baska bir kati firmanin projesini/firmasini anmayan kartlar.
    yabanci = set()
    for key, value in data['firmalar'].items():
        if key != firma_id and value.get('izolasyon') == 'kati':
            yabanci.add(key)
            yabanci.update(value.get('projeler', []))
    yabanci.discard(proje_id)
    kartlar = []
    last = _companion_last_session(baglam.vault)
    if last is not None:
        try:
            text = _parse(last.read_text(encoding='utf-8'))[1]
        except (OSError, ValueError, UnicodeError):
            text = ''
        for card in _kartlar(text):
            if _kelime(card, proje_id) and not any(_kelime(card, other) for other in yabanci):
                kartlar.append(card[:1500])
    return {'status': 'ok', 'proje': proje_id, 'firma': firma_id, 'genel_bakis': genel,
            'acik_gorevler': [_ozet(r, 'status', 'owner', 'due_at', 'next_action', 'priority') for r in gorevler[:limit]],
            'aktif_kararlar': [_ozet(r, 'tarih', 'firma') for r in kararlar[:limit]],
            'son_receiptler': receipts[:limit], 'last_session_kartlari': kartlar[:limit]}


def _ref_kaydi(vault, ref):
    record = {'source': ref}
    path = Path(vault) / ref
    if ref.endswith('.md') and path.is_file():
        try:
            meta = _parse(path.read_text(encoding='utf-8'))[0]
            record.update({key: meta[key] for key in ('project', 'firma', 'visibility', 'kind', 'status', 'trust')
                           if key in meta})
        except (OSError, ValueError, UnicodeError):
            record['visibility'] = 'private'  # okunamayan ref: kapiyi acmaz
    return record


# ---------------------------------------------------------------- karar

def _karar_govdesi(baslik, karar, gerekce, alternatifler, kaynaklar, supersedes=None):
    lines = ['# ' + baslik, '', '## Karar', '', karar.strip(), '', '## Gerekce', '', (gerekce or '-').strip(), '',
             '## Alternatifler', '']
    lines += ['- ' + a.strip() for a in alternatifler] or ['-']
    lines += ['', '## Sonuc', '', 'Durum: aktif' + (' (onceki: [[' + supersedes + ']])' if supersedes else ''), '']
    if kaynaklar:
        lines += ['## Kaynaklar', ''] + ['- [[' + ref[:-3] + ']]' if ref.endswith('.md') else '- ' + ref for ref in kaynaklar] + ['']
    return '\n'.join(lines)


def karar(baglam, args):
    eylem = args.hb_eylem
    if eylem == 'liste':
        return _liste(baglam, 'decision', args, (lambda r: r.get('status', 'aktif') == args.durum) if args.durum else None,
                      ('supersedes', 'yerine'))
    if eylem == 'goster':
        gorunur = _okuma_kapisi(baglam, args)
        record = next((r for r in kayitlar(baglam.vault, KOKLER['decision'], 'decision')
                       if r.get('id') == args.id and gorunur(r)), None)
        if record is None:
            raise HbHatasi('decision kaydi bulunamadi: ' + args.id + KAPSAM_DISI)
        return {'status': 'ok', 'karar': record}
    if eylem == 'gecmis':
        return _karar_gecmis(baglam, args.id, _okuma_kapisi(baglam, args))
    if eylem == 'ekle':
        kaynaklar = _kaynaklar(baglam.vault, args.kaynak)
        kayit_id = _yeni_id(baglam.vault, 'decision', 'k-', args.baslik, args.kayit_id)
        meta = _ortak_meta(baglam, args, 'decision', kayit_id, args.baslik)
        meta.update(status='aktif', supersedes=[], kaynaklar=kaynaklar)
        source = 'kararlar/' + kayit_id + '.md'
        result = baglam.not_olustur(source, _karar_govdesi(args.baslik, args.karar, args.gerekce, args.alternatif, kaynaklar), meta)
        return {'status': 'ok', 'eylem': 'eklendi', 'id': kayit_id, 'source': source, 'sha256': result.get('sha256')}
    return _karar_degistir(baglam, args)


def _karar_degistir(baglam, args):
    eski = _bul(baglam.vault, 'decision', args.id)
    if eski.get('status', 'aktif') != 'aktif':
        raise HbHatasi('yalniz aktif bir karar degistirilebilir; ' + args.id + ' durumu: ' + str(eski.get('status')))
    if not args.karar:
        raise HbHatasi('--karar (yeni karar metni) zorunlu')
    baslik = args.baslik or eski.get('title') or args.id
    args.proje = args.proje or eski.get('project')
    args.firma = args.firma or eski.get('firma')
    args.etiket = args.etiket or list(eski.get('tags', []))
    kaynaklar = _kaynaklar(baglam.vault, args.kaynak) if args.kaynak else list(eski.get('kaynaklar', []))
    yeni_id = _yeni_id(baglam.vault, 'decision', 'k-', baslik, args.yeni_id)
    meta = _ortak_meta(baglam, args, 'decision', yeni_id, baslik)
    meta.update(status='aktif', supersedes=[args.id], kaynaklar=kaynaklar)
    source = 'kararlar/' + yeni_id + '.md'
    baglam.not_olustur(source, _karar_govdesi(baslik, args.karar, args.gerekce, args.alternatif, kaynaklar, args.id), meta)
    try:
        edit = baglam.not_guncelle(eski['source'], lambda m: dict(m, status='degisti', yerine=yeni_id),
                                   satir='Durum: degisti -> [[' + yeni_id + ']] (' + _bugun() + ')', bolum='Sonuc')
    except Exception as exc:
        raise HbHatasi('yeni karar ' + source + ' yazildi ama eski kayit guncellenemedi (' + str(exc) + '); '
                       'yeni kayit supersedes ile eskisini zaten emekli eder, eski kaydi elle kontrol et') from exc
    return {'status': 'ok', 'eylem': 'degistirildi', 'eski': args.id, 'yeni': yeni_id, 'source': source,
            'eski_guncellendi': edit.get('status') == 'written'}


def _karar_gecmis(baglam, kayit_id, gorunur=None):
    tum = [r for r in kayitlar(baglam.vault, 'kararlar', 'decision') if isinstance(r.get('id'), str)]
    records = {r['id']: r for r in tum if gorunur is None or gorunur(r)}
    gizli = len({r['id'] for r in tum}) - len(records)
    if kayit_id not in records:
        raise HbHatasi('decision kaydi bulunamadi: ' + kayit_id + KAPSAM_DISI)
    sonraki = {}
    for record in records.values():
        for old in record.get('supersedes') or []:
            sonraki.setdefault(old, record['id'])
    current, seen = kayit_id, {kayit_id}
    while True:  # zincirin basina git
        previous = next((old for old in records[current].get('supersedes') or [] if old in records), None)
        if previous is None or previous in seen:
            break
        seen.add(previous)
        current = previous
    zincir, seen = [], set()
    while current and current in records and current not in seen:
        seen.add(current)
        record = records[current]
        zincir.append(_ozet(record, 'status', 'tarih', 'supersedes', 'yerine'))
        current = record.get('yerine') if record.get('yerine') in records else sonraki.get(current)
    result = {'status': 'ok', 'id': kayit_id, 'zincir': zincir, 'guncel': zincir[-1]['id'] if zincir else None}
    if gizli:
        result['kapsam_disi'] = gizli  # zincirde kapsam disi halka varsa gosterilmez
    return result


# ---------------------------------------------------------------- fikir / arastirma

def fikir(baglam, args):
    eylem = args.hb_eylem
    if eylem == 'liste':
        def filtre(r):
            return (not args.durum or r.get('durum') == args.durum) and (not args.tur or r.get('tur') == args.tur)
        return _liste(baglam, 'idea', args, filtre, ('tur',))
    if eylem == 'ekle':
        kayit_id = _yeni_id(baglam.vault, 'idea', 'f-', args.baslik, args.kayit_id)
        meta = _ortak_meta(baglam, args, 'idea', kayit_id, args.baslik)
        meta.update(tur=args.tur, durum=args.durum)
        body = '# ' + args.baslik + '\n\n' + ((args.aciklama or '').strip() + '\n\n' if args.aciklama else '')
        body += '## Gecmis\n\n- ' + _bugun() + ': olusturuldu (' + args.durum + ')' + (' - ' + args.not_.strip() if args.not_ else '') + '\n'
        source = 'fikirler/' + kayit_id + '.md'
        result = baglam.not_olustur(source, body, meta)
        return {'status': 'ok', 'eylem': 'eklendi', 'id': kayit_id, 'source': source, 'sha256': result.get('sha256')}
    record = _bul(baglam.vault, 'idea', args.id)
    if args.durum is None and args.tur is None and not args.not_:
        raise HbHatasi('guncellenecek alan yok (--durum, --tur veya --not)')
    parcalar = []
    if args.durum and args.durum != record.get('durum'):
        parcalar.append('durum ' + str(record.get('durum')) + ' -> ' + args.durum)
    if args.tur and args.tur != record.get('tur'):
        parcalar.append('tur ' + str(record.get('tur')) + ' -> ' + args.tur)
    if args.not_:
        parcalar.append(args.not_.strip())
    satir = '- ' + _bugun() + ': ' + '; '.join(parcalar) if parcalar else None

    def degistir(m):
        if args.durum:
            m['durum'] = args.durum
        if args.tur:
            m['tur'] = args.tur
        return m
    result = baglam.not_guncelle(record['source'], degistir, satir=satir, bolum='Gecmis')
    return {'status': 'ok', 'eylem': 'guncellendi', 'id': args.id, 'source': record['source'],
            'yazildi': result.get('status') == 'written'}


def arastirma(baglam, args):
    if args.hb_eylem == 'liste':
        return _liste(baglam, 'research', args, None, ('konu',))
    kaynaklar = _kaynaklar(baglam.vault, args.kaynak, url_izinli=True)
    kayit_id = _yeni_id(baglam.vault, 'research', 'a-', args.baslik, args.kayit_id)
    meta = _ortak_meta(baglam, args, 'research', kayit_id, args.baslik)
    meta.update(konu=args.konu, kaynaklar=kaynaklar)
    body = '# ' + args.baslik + '\n\nKonu: ' + args.konu + '\n\n## Bulgular\n\n' + ((args.ozet or '-').strip()) + '\n'
    if kaynaklar:
        body += '\n## Kaynaklar\n\n' + ''.join('- ' + (('[[' + r[:-3] + ']]') if r.endswith('.md') and '://' not in r else r) + '\n'
                                             for r in kaynaklar)
    source = 'arastirmalar/' + kayit_id + '.md'
    result = baglam.not_olustur(source, body, meta)
    return {'status': 'ok', 'eylem': 'eklendi', 'id': kayit_id, 'source': source, 'sha256': result.get('sha256')}


# ---------------------------------------------------------------- otomasyon

def _yetki_onayi(meta):
    onay = meta.get('yetki_onayi')
    return isinstance(onay, dict) and all(isinstance(onay.get(k), str) and onay[k].strip() for k in ('kim', 'ne_zaman', 'kapsam'))


def _aktif_engeli(meta):
    """Aktif durumun on kosullari; sorun yoksa None."""
    zamanlayici = meta.get('zamanlayici') or {}
    if meta.get('dis_sistem') is True and not _yetki_onayi(meta):
        return 'dis_sistem true: aktif icin yetki onayi (--yetki-onayi-kim ve --yetki-onayi-kapsam) gerekli'
    if zamanlayici.get('tur') == 'claude-scheduled':
        return 'claude-scheduled gorevler yerelde dogrulanamaz; kayit plan kalir'
    dogrulama = meta.get('dogrulama') or {}
    if not (dogrulama.get('bulundu') is True and dogrulama.get('tur') == zamanlayici.get('tur')
            and dogrulama.get('ad') == zamanlayici.get('ad')):
        return 'aktif icin once hb otomasyon dogrula gorevi gercek zamanlayicida bulmali'
    return None


def _otomasyon_degisiklikleri(args, meta):
    changes = {}
    for key, field in (('calisma_alani', 'calisma_alani'), ('siklik', 'siklik'), ('fayda', 'fayda'), ('amac', 'amac')):
        value = getattr(args, key, None)
        if value is not None:
            changes[field] = value
    if args.yetki:
        changes['yetkiler'] = list(dict.fromkeys(args.yetki))
    if args.dis_sistem is not None:
        changes['dis_sistem'] = args.dis_sistem == 'evet'
    zamanlayici = dict(meta.get('zamanlayici') or {'tur': 'yok', 'ad': None})
    if args.zamanlayici_tur is not None:
        zamanlayici['tur'] = args.zamanlayici_tur
    if args.zamanlayici_ad is not None:
        if not ZAMANLAYICI_ADI.fullmatch(args.zamanlayici_ad):
            raise HbHatasi('gecersiz zamanlayici adi: ' + args.zamanlayici_ad)
        zamanlayici['ad'] = args.zamanlayici_ad
    if zamanlayici != meta.get('zamanlayici'):
        changes['zamanlayici'] = zamanlayici
    if (args.yetki_onayi_kim is None) != (args.yetki_onayi_kapsam is None):
        raise HbHatasi('yetki onayi icin --yetki-onayi-kim ve --yetki-onayi-kapsam birlikte verilmeli')
    if args.yetki_onayi_kim is not None:
        changes['yetki_onayi'] = {'kim': args.yetki_onayi_kim, 'ne_zaman': _simdi(), 'kapsam': args.yetki_onayi_kapsam}
    if getattr(args, 'yetki_onayi_kaldir', False):
        changes['yetki_onayi'] = None
    return changes


def otomasyon(baglam, args):
    eylem = args.hb_eylem
    if eylem == 'liste':
        return _liste(baglam, 'automation', args, (lambda r: r.get('durum') == args.durum) if args.durum else None,
                      ('zamanlayici', 'son_calisma', 'hata_sayisi'))
    if eylem == 'ekle':
        source = 'otomasyonlar/' + args.id + '.md'
        if (baglam.vault / source).exists() or any(r.get('id') == args.id for r in kayitlar(baglam.vault, 'otomasyonlar')):
            raise HbHatasi('otomasyon zaten var: ' + args.id)
        meta = _ortak_meta(baglam, args, 'automation', args.id, args.baslik or args.id)
        meta.pop('tarih', None)
        meta.update({'amac': args.amac, 'calisma_alani': None, 'yetkiler': [], 'siklik': None, 'durum': 'plan',
                     'zamanlayici': {'tur': 'yok', 'ad': None}, 'dis_sistem': False, 'yetki_onayi': None,
                     'son_calisma': None, 'son_sonuc': None, 'hata_sayisi': 0, 'fayda': None})
        meta.update(_otomasyon_degisiklikleri(args, meta))
        body = ('# ' + (args.baslik or args.id) + '\n\nAmac: ' + args.amac + '\n\n'
                'Durum plan olarak baslar; aktif icin `hb otomasyon dogrula ' + args.id + ' --aktif-et`.\n\n## Calismalar\n\n')
        result = baglam.not_olustur(source, body, meta)
        return {'status': 'ok', 'eylem': 'eklendi', 'id': args.id, 'source': source, 'durum': 'plan',
                'sha256': result.get('sha256')}
    if eylem == 'dogrula' and (args.hepsi == bool(args.id)):
        raise HbHatasi('dogrula icin ya bir otomasyon kimligi ya da --hepsi verilmeli (ikisi birden degil)')
    if eylem == 'dogrula' and args.hepsi:
        return otomasyon_dogrula_hepsi(baglam, args.aktif_et)
    record = _bul(baglam.vault, 'automation', args.id)
    if eylem == 'guncelle':
        changes = _otomasyon_degisiklikleri(args, record)
        planned = dict(record, **changes)
        if any(key in changes for key in ('zamanlayici',)):
            planned['dogrulama'] = None  # zamanlayici degisti: eski dogrulama gecmez
            changes['dogrulama'] = None
        if args.durum == 'aktif' or (record.get('durum') == 'aktif' and args.durum is None and changes):
            engel = _aktif_engeli(planned)
            if engel:
                if args.durum == 'aktif':
                    raise HbHatasi(engel)
                changes['durum'] = 'plan'
        elif args.durum:
            changes['durum'] = args.durum
        if args.durum == 'aktif':
            changes['durum'] = 'aktif'
        if not changes:
            raise HbHatasi('guncellenecek alan yok')
        result = baglam.not_guncelle(record['source'], lambda m: dict(m, **changes))
        return {'status': 'ok', 'eylem': 'guncellendi', 'id': args.id, 'durum': changes.get('durum', record.get('durum')),
                'yazildi': result.get('status') == 'written'}
    if eylem == 'calisma':
        hata = args.sonuc == 'hata'
        ozet = ' '.join(args.ozet.split())[:500]
        zaman = _simdi()

        def degistir(m):
            m['son_calisma'] = zaman
            m['son_sonuc'] = {'durum': args.sonuc, 'ozet': ozet}
            m['hata_sayisi'] = int(m.get('hata_sayisi') or 0) + (1 if hata else 0)
            return m
        result = baglam.not_guncelle(record['source'], degistir, satir='- ' + zaman + ' ' + args.sonuc + ': ' + ozet,
                                     bolum='Calismalar')
        return {'status': 'ok', 'eylem': 'calisma-kaydedildi', 'id': args.id, 'sonuc': args.sonuc,
                'hata_sayisi': int(record.get('hata_sayisi') or 0) + (1 if hata else 0),
                'yazildi': result.get('status') == 'written'}
    return _otomasyon_dogrula(baglam, record, args.aktif_et)


def zamanlayici_sorgula(tur, ad, platform_name=None):
    """Gercek OS zamanlayicisini salt okunur sorgular. Hicbir girdi olusturmaz veya degistirmez.

    Donus: {'bulundu': bool, 'komut': str|None, 'not': str}."""
    platform_name = platform_name or sys.platform
    if tur == 'claude-scheduled':
        return {'bulundu': False, 'komut': None, 'not': 'Claude zamanlanmis gorevleri yerel olarak dogrulanamaz; kayit plan kalir'}
    if tur in (None, 'yok') or not ad:
        return {'bulundu': False, 'komut': None, 'not': 'zamanlayici turu ve adi tanimli degil'}
    if not ZAMANLAYICI_ADI.fullmatch(ad):
        return {'bulundu': False, 'komut': None, 'not': 'gecersiz zamanlayici adi'}
    if tur == 'schtasks':
        if platform_name != 'win32':
            return {'bulundu': False, 'komut': None, 'not': 'schtasks yalniz Windows uzerinde sorgulanabilir'}
        command = ['schtasks', '/Query', '/TN', ad, '/FO', 'LIST']
    elif tur == 'launchd':
        if platform_name != 'darwin':
            return {'bulundu': False, 'komut': None, 'not': 'launchd yalniz macOS uzerinde sorgulanabilir'}
        command = ['launchctl', 'list']
    elif tur == 'cron':
        if platform_name == 'win32':
            return {'bulundu': False, 'komut': None, 'not': 'cron Windows uzerinde yok'}
        command = ['crontab', '-l']
    else:
        return {'bulundu': False, 'komut': None, 'not': 'bilinmeyen zamanlayici turu'}
    text = ' '.join(command)
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=KOMUT_SURESI)
    except FileNotFoundError:
        return {'bulundu': False, 'komut': text, 'not': command[0] + ' bulunamadi'}
    except subprocess.TimeoutExpired:
        return {'bulundu': False, 'komut': text, 'not': 'zamanlayici sorgusu zaman asimina ugradi'}
    except OSError as exc:
        return {'bulundu': False, 'komut': text, 'not': 'zamanlayici sorgulanamadi: ' + type(exc).__name__}
    output = result.stdout or ''
    if tur == 'schtasks':
        found = result.returncode == 0
    elif tur == 'launchd':
        found = result.returncode == 0 and any(line.split()[-1:] == [ad] for line in output.splitlines())
    else:
        found = result.returncode == 0 and any(ad in line for line in output.splitlines()
                                               if line.strip() and not line.lstrip().startswith('#'))
    return {'bulundu': found, 'komut': text, 'not': 'gorev zamanlayicida bulundu' if found else 'gorev zamanlayicida bulunamadi'}


def _otomasyon_dogrula(baglam, record, aktif_et):
    zamanlayici = record.get('zamanlayici') or {}
    sonuc = zamanlayici_sorgula(zamanlayici.get('tur'), zamanlayici.get('ad'))
    dogrulama = {'zaman': _simdi(), 'tur': zamanlayici.get('tur'), 'ad': zamanlayici.get('ad'),
                 'bulundu': sonuc['bulundu'], 'not': sonuc['not']}
    planned = dict(record, dogrulama=dogrulama)
    durum = record.get('durum')
    engel = _aktif_engeli(planned)
    if aktif_et and engel is None:
        durum = 'aktif'
    elif durum == 'aktif' and engel:
        durum = 'plan'  # gercek zamanlayicida bulunmayan otomasyon aktif sayilmaz
    result = baglam.not_guncelle(record['source'], lambda m: dict(m, dogrulama=dogrulama, durum=durum))
    out = {'status': 'ok', 'eylem': 'dogrulandi', 'id': record['id'], 'bulundu': sonuc['bulundu'], 'komut': sonuc['komut'],
           'not': sonuc['not'], 'durum': durum, 'yazildi': result.get('status') == 'written'}
    if aktif_et and engel:
        out['aktif_edilmedi'] = engel
    return out


def otomasyon_dogrula_hepsi(baglam, aktif_et=False):
    """Butun otomasyon kayitlarini sirayla dogrular; bir kaydin hatasi digerlerini durdurmaz.

    (sonuc, cikis kodu): kayit basina sonuc ve ozet sayilar; herhangi bir kayit hata verirse cikis 1."""
    sonuclar = []
    ozet = {'toplam': 0, 'bulundu': 0, 'bulunamadi': 0, 'hata': 0, 'aktif_edilen': 0, 'plana_cekilen': 0,
            'durumlar': {}}
    for record in kayitlar(baglam.vault, 'otomasyonlar', 'automation'):
        ozet['toplam'] += 1
        onceki = record.get('durum')
        try:
            out = _otomasyon_dogrula(baglam, record, aktif_et)
        except Exception as exc:
            ozet['hata'] += 1
            sonuclar.append({'id': record.get('id'), 'source': record.get('source'), 'status': 'hata',
                             'hata': type(exc).__name__ + ': ' + str(exc)[:300], 'durum': onceki})
            ozet['durumlar'][str(onceki)] = ozet['durumlar'].get(str(onceki), 0) + 1
            continue
        ozet['bulundu' if out['bulundu'] else 'bulunamadi'] += 1
        if out['durum'] == 'aktif' and onceki != 'aktif':
            ozet['aktif_edilen'] += 1
        if onceki == 'aktif' and out['durum'] != 'aktif':
            ozet['plana_cekilen'] += 1
        ozet['durumlar'][str(out['durum'])] = ozet['durumlar'].get(str(out['durum']), 0) + 1
        sonuclar.append(dict(out, onceki_durum=onceki))
    return ({'status': 'ok' if not ozet['hata'] else 'hata', 'eylem': 'hepsi-dogrulandi', 'ozet': ozet,
             'sonuclar': sonuclar}, 1 if ozet['hata'] else 0)


# ---------------------------------------------------------------- yedek

def varsayilan_yedek_klasoru():
    return hamzabeyin_kok() / 'yedekler'


def _sha256_dosya(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _yedek_dosyalari(vault):
    for current, dirs, files in os.walk(vault):
        here = Path(current)
        relative_dir = here.relative_to(vault)
        dirs[:] = sorted(d for d in dirs if d not in ('.git', '.beyin-note-write', 'node_modules', '__pycache__', '.trash')
                         and not (here / d).is_symlink())
        for name in sorted(files):
            path = here / name
            relative = (relative_dir / name).as_posix()
            if path.is_symlink() or not name.lower().endswith(YEDEK_UZANTILARI):
                continue
            if relative.startswith('.obsidian/') and re.fullmatch(r'workspace.*\.json', name):
                continue
            if name.endswith(('.tmp', '.lock')) or name.startswith('.beyin-note-'):
                continue
            yield relative, path


def yedek_al(vault, state, hedef=None, tut=None, now=None):
    vault = Path(vault).resolve()
    hedef = _guvenli_hedef(hedef or varsayilan_yedek_klasoru(), vault, 'yedek hedefi')
    if tut is not None and tut < 1:
        raise HbHatasi('--tut en az 1 olmali')
    hedef.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now()).strftime('%Y%m%d-%H%M%S')
    name = YEDEK_ONEKI + stamp + '.zip'
    target = hedef / name
    n = 2
    while target.exists():
        target, n = hedef / (YEDEK_ONEKI + stamp + '-' + str(n) + '.zip'), n + 1
    manifest = {'schema': 1, 'olusturma': _simdi(), 'cihaz': socket.gethostname(), 'vault': str(vault),
                'dosyalar': {}, 'sqlite': None}
    fd, temporary = tempfile.mkstemp(prefix='.hb-yedek-', suffix='.zip.tmp', dir=hedef)
    os.close(fd)
    try:
        with tempfile.TemporaryDirectory(prefix='hb-yedek-') as work, \
                zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for relative, path in _yedek_dosyalari(vault):
                try:
                    data = path.read_bytes()
                except OSError:
                    continue
                arcname = 'vault/' + relative
                archive.writestr(arcname, data)
                manifest['dosyalar'][arcname] = {'sha256': hashlib.sha256(data).hexdigest(), 'boyut': len(data)}
            database = Path(state) / 'memory.sqlite3'
            if database.is_file():
                copy = Path(work) / 'memory.sqlite3'
                source = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
                destination = sqlite3.connect(copy)
                try:
                    source.backup(destination)  # tutarli anlik kopya (WAL dahil)
                finally:
                    destination.close()
                    source.close()
                archive.write(copy, 'state/memory.sqlite3')
                manifest['dosyalar']['state/memory.sqlite3'] = {'sha256': _sha256_dosya(copy), 'boyut': copy.stat().st_size}
                manifest['sqlite'] = 'state/memory.sqlite3'
            archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    silinen = []
    if tut is not None:
        mevcut = sorted(p for p in hedef.glob(YEDEK_ONEKI + '*.zip') if p.is_file())
        for old in mevcut[:-tut] if len(mevcut) > tut else []:
            old.unlink()
            silinen.append(old.name)
    return {'status': 'ok', 'eylem': 'yedeklendi', 'zip': str(target), 'dosya_sayisi': len(manifest['dosyalar']),
            'sqlite': manifest['sqlite'] is not None, 'silinen_eski_yedekler': silinen}


def yedek_liste(vault, hedef=None):
    hedef = Path(hedef or varsayilan_yedek_klasoru()).expanduser()
    out = []
    if hedef.is_dir():
        for path in sorted(hedef.glob(YEDEK_ONEKI + '*.zip')):
            out.append({'zip': str(path), 'boyut': path.stat().st_size})
    return {'status': 'ok', 'hedef': str(hedef), 'yedekler': out, 'sayi': len(out)}


def _guvenli_ad(name):
    """Zip girdi adi: goreli, '..' yok, surucu/kok yok, ters bolu yok."""
    if not isinstance(name, str) or not name or '\\' in name or '\0' in name:
        return False
    path = PurePosixPath(name)
    # ':' bir bilesende Windows'ta surucu degistirir (Path('D:/a') / 'C:/x') ya da NTFS akisi acar.
    if path.is_absolute() or ':' in name or any(part in ('..', '.', '') for part in name.split('/')):
        return False
    return path.parts[0] in ('vault', 'state') and len(path.parts) >= 2


def yedek_dogrula(zip_path):
    zip_path = Path(zip_path).expanduser()
    if not zip_path.is_file():
        raise HbHatasi('yedek bulunamadi: ' + str(zip_path))
    hatalar = []
    try:
        archive = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise HbHatasi('gecerli bir zip degil: ' + str(zip_path)) from exc
    with archive:
        try:
            manifest = json.loads(archive.read('manifest.json').decode('utf-8'))
            files = manifest['dosyalar']
            if not isinstance(files, dict):
                raise TypeError
        except (KeyError, ValueError, TypeError) as exc:
            raise HbHatasi('manifest.json eksik veya gecersiz') from exc
        names = set(archive.namelist()) - {'manifest.json'}
        for name in sorted(set(files) | names):
            if not _guvenli_ad(name):
                hatalar.append({'dosya': name, 'hata': 'guvensiz yol'})
            elif name not in names:
                hatalar.append({'dosya': name, 'hata': 'zipte yok'})
            elif name not in files:
                hatalar.append({'dosya': name, 'hata': 'manifestte yok'})
            else:
                digest = hashlib.sha256()
                with archive.open(name) as stream:
                    for chunk in iter(lambda: stream.read(1 << 20), b''):
                        digest.update(chunk)
                if digest.hexdigest() != files[name].get('sha256'):
                    hatalar.append({'dosya': name, 'hata': 'sha256 uyusmuyor'})
        sqlite_ok = None
        if not hatalar and 'state/memory.sqlite3' in files:
            with tempfile.TemporaryDirectory(prefix='hb-dogrula-') as work:
                copy = Path(work) / 'memory.sqlite3'
                copy.write_bytes(archive.read('state/memory.sqlite3'))
                connection = sqlite3.connect(copy)
                try:
                    sqlite_ok = connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                finally:
                    connection.close()
                if not sqlite_ok:
                    hatalar.append({'dosya': 'state/memory.sqlite3', 'hata': 'sqlite integrity_check basarisiz'})
    return {'status': 'ok' if not hatalar else 'bozuk', 'zip': str(zip_path), 'dosya_sayisi': len(files),
            'hatalar': hatalar, 'sqlite_butunluk': sqlite_ok}


def _bos_hedef(path, what):
    path = Path(path).expanduser().resolve()
    if path.exists():
        if not path.is_dir():
            raise HbHatasi(what + ' bir klasor olmali: ' + str(path))
        if any(path.iterdir()):
            raise HbHatasi(what + ' bos degil; var olan bir vault ya da klasorun ustune geri yukleme yapilmaz: ' + str(path))
    return path


def yedek_geri_yukle(zip_path, hedef, vault=None, durum_hedef=None):
    rapor = yedek_dogrula(zip_path)
    if rapor['status'] != 'ok':
        raise HbHatasi('yedek dogrulanamadi; geri yukleme yapilmadi: ' + json.dumps(rapor['hatalar'][:5], ensure_ascii=False))
    hedef = _bos_hedef(hedef, 'geri yukleme hedefi')
    if vault is not None:
        vault = Path(vault).resolve()
        if hedef == vault or hedef.is_relative_to(vault) or vault.is_relative_to(hedef):
            raise HbHatasi('geri yukleme hedefi calisan vault ile ic ice olamaz: ' + str(hedef))
    durum = _bos_hedef(durum_hedef, 'durum hedefi') if durum_hedef else None
    if durum is not None and (durum == hedef or durum.is_relative_to(hedef)):
        raise HbHatasi('durum hedefi geri yuklenen vault icinde olamaz (state vault disinda tutulur)')
    yazilan = 0
    with zipfile.ZipFile(Path(zip_path).expanduser()) as archive:
        manifest = json.loads(archive.read('manifest.json').decode('utf-8'))
        for name, info in sorted(manifest['dosyalar'].items()):
            if not _guvenli_ad(name):
                raise HbHatasi('guvensiz zip girdisi: ' + name)
            top, rest = name.split('/', 1)
            if top == 'state':
                if durum is None:
                    continue
                base = durum
            else:
                base = hedef
            target = (base / rest).resolve()
            if not target.is_relative_to(base):
                raise HbHatasi('zip girdisi hedef disina cikiyor: ' + name)
            data = archive.read(name)
            if hashlib.sha256(data).hexdigest() != info['sha256']:
                raise HbHatasi('sha256 uyusmuyor: ' + name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, 'xb') as out:  # var olan dosyanin ustune asla
                out.write(data)
            yazilan += 1
    return {'status': 'ok', 'eylem': 'geri-yuklendi', 'hedef': str(hedef), 'dosya_sayisi': yazilan,
            'durum_hedef': str(durum) if durum else None,
            'not': 'Indeks yeni vault icin sync --full ile yeniden kurulur; geri yuklenen memory.sqlite3 eski vault yoluna baglidir.'}


def yedek(baglam, args):
    eylem = args.hb_eylem
    if eylem == 'al':
        return yedek_al(baglam.vault, baglam.state, args.hedef, args.tut)
    if eylem == 'liste':
        return yedek_liste(baglam.vault, args.hedef)
    if eylem == 'dogrula':
        result = yedek_dogrula(args.zip)
        return result, (0 if result['status'] == 'ok' else 1)
    return yedek_geri_yukle(args.zip, args.hedef, baglam.vault, args.durum_hedef)


# ---------------------------------------------------------------- cihaz / doktor

def cihaz_kontrol(vault, state):
    vault = Path(vault).resolve()
    state = Path(state).resolve()
    sorunlar, uyarilar = [], []
    state_service = senkron_klasoru(state)
    if state_service:
        sorunlar.append('state bir senkron klasorunde (' + state_service + '): SQLite bozulabilir; state yerel olmali')
    if state == vault or state.is_relative_to(vault):
        sorunlar.append('state vault icinde')
    yedek_klasoru = varsayilan_yedek_klasoru()
    yedek_service = senkron_klasoru(yedek_klasoru)
    if yedek_service:
        sorunlar.append('varsayilan yedek klasoru bir senkron klasorunde (' + yedek_service + ')')
    runtime = vault / '.beyin-runtime.json'
    pin = {'dosya': runtime.is_file(), 'state': None, 'bu_cihazda_var': None}
    if runtime.is_file():
        try:
            config = json.loads(runtime.read_text(encoding='utf-8'))
            raw = config.get('state') if isinstance(config, dict) else None
        except (OSError, ValueError):
            raw = None
            sorunlar.append('.beyin-runtime.json okunamadi')
        if isinstance(raw, str):
            pin['state'] = raw
            pinned = Path(raw).expanduser()
            pin['bu_cihazda_var'] = pinned.is_absolute() and pinned.is_dir()
            pin['msix_sanal'] = msix_sanal(raw)
            if pin['msix_sanal']:
                uyarilar.append('runtime state yolu MSIX sanallastirilmis (%LOCALAPPDATA%\\Packages\\...): calisir ama '
                                'uygulama sifirlaninca silinir ve paket disi surecler (Codex, git hook, Gorev Zamanlayici) '
                                'goremez. Kalici cozum (kaynak depoda): python scripts/hb_state_tasi.py --vault <vault> --uygula')
            if not pin['bu_cihazda_var']:
                sorunlar.append('.beyin-runtime.json icindeki state yolu bu cihazda yok (baska cihazdan esitlenmis olabilir; '
                                'bu cihazda install_v3.py calistir)')
    else:
        uyarilar.append('.beyin-runtime.json yok (kurulu bir vault degil ya da kaynak checkout)')
    senkron = senkron_ayari(vault)
    if senkron:
        git_service = senkron_klasoru(senkron['git_dir'])
        if git_service:
            sorunlar.append('senkron git dizini bir senkron klasorunde (' + git_service + ')')
    if msix_sanal(state) and not pin.get('msix_sanal'):
        uyarilar.append('state yolu MSIX sanallastirilmis (%LOCALAPPDATA%\\Packages\\...): uygulama sifirlaninca silinir. '
                        'Kalici cozum (kaynak depoda): python scripts/hb_state_tasi.py --vault <vault> --uygula')
    kok = hamzabeyin_kok()
    if msix_sanal(kok):
        sorunlar.append('HamzaBeyin klasoru MSIX sanallastirilmis bir yolda: ' + str(kok))
    return {'status': 'ok' if not sorunlar else 'sorunlu', 'cihaz': socket.gethostname(),
            'isletim_sistemi': platform.platform(), 'python': sys.executable, 'python_surum': platform.python_version(),
            'vault': str(vault), 'vault_senkron_servisi': senkron_klasoru(vault), 'state': str(state),
            'state_var': state.is_dir(), 'state_senkron_servisi': state_service, 'state_msix_sanal': msix_sanal(state),
            'hamzabeyin_klasoru': str(kok), 'yedek_klasoru': str(yedek_klasoru),
            'runtime_pini': pin, 'senkron_git_dir': senkron['git_dir'] if senkron else None,
            'sorunlar': sorunlar, 'uyarilar': uyarilar}


def doktor(baglam):
    sorunlar, uyarilar = [], []
    vault = baglam.vault
    data = {'firmalar': {}}
    try:
        data, _ = baglam.defter()
    except Exception as exc:
        sorunlar.append('kayit defteri gecersiz (' + type(exc).__name__ + '): ' + str(exc) +
                        ' - firma isareti tasiyan kayitlar gizlenir (fail-closed)')
    firmalar = data.get('firmalar', {})
    kayitli = {p: key for key, value in firmalar.items() for p in value.get('projeler', [])}
    bilincli = _bilincli_firmasiz(data)
    if not _firmasiz_bicimi_gecerli(data):
        uyarilar.append('kayit defterinde firmasiz_projeler gecersiz (liste ve yalniz metin olmali); yok sayildi')
    kayitli_anahtar = {_katla_id(p): firma for p, firma in kayitli.items()}
    bilincli_anahtar = {_katla_id(p) for p in bilincli}
    celisen = sorted(p for p in bilincli if _katla_id(p) in kayitli_anahtar)
    for proje_id in celisen:
        firma = kayitli_anahtar[_katla_id(proje_id)]
        uyarilar.append('proje ' + proje_id + ' hem firmasiz isaretli hem firma ' + firma +
                        ' altinda; firma gecerli (hb proje bagla ' + proje_id + ' --firma ' + firma + ')')
    notes = vault / 'notes'
    eslenmemis, firmasiz = [], []
    try:  # hb proje ekle ile firmasiz kaydedilen elle yazilmis notlar proje kapsaminda durur
        kapsamli = set(json.loads((vault / '.beyin-projects.json').read_text(encoding='utf-8')).get('folders', {}))
    except Exception:
        kapsamli = set()
    if notes.is_dir():
        for child in sorted(notes.iterdir()):
            if not child.is_dir() or child.name.startswith('.') or child.name in ('kisiler', 'kisisel'):  # kisi notlari ve kisisel profil proje degildir
                continue
            meta = _proje_meta(vault, child.name)
            if child.name in kayitli:
                continue
            if (meta is not None and meta.get('kind') == 'proje') or 'notes/' + child.name in kapsamli:
                if _katla_id(child.name) not in bilincli_anahtar:
                    firmasiz.append(child.name)
            else:
                eslenmemis.append('notes/' + child.name)
    if eslenmemis:
        uyarilar.append('kayit defterinde olmayan proje klasorleri: ' + ', '.join(eslenmemis[:20]) +
                        ' (hb proje ekle <id> [--firma F] ile kaydet)')
    if firmasiz:
        uyarilar.append('firmaya bagli olmayan projeler: ' + ', '.join(firmasiz[:20]) +
                        ' (firmaya bagla: hb proje bagla <id> --firma F; bilincli firmasizsa: --firmasiz)')
    for key, value in sorted(firmalar.items()):
        if value.get('izolasyon') == 'kati' and not value.get('klasorler'):
            uyarilar.append('kati firma ' + key + ' icin klasorler bos: yalniz firma/proje alanli kayitlar izole edilir')
        for proje_id in value.get('projeler', []):
            if not (vault / 'notes' / proje_id).is_dir():
                uyarilar.append('firma ' + key + ' projesi ' + proje_id + ' icin notes/' + proje_id + ' klasoru yok')
    for record in kayitlar(vault, 'otomasyonlar', 'automation'):
        if record.get('durum') == 'aktif' and _aktif_engeli(record):
            sorunlar.append('otomasyon ' + str(record.get('id')) + ' aktif gorunuyor ama dogrulanmamis: ' + _aktif_engeli(record))
    cihaz = cihaz_kontrol(vault, baglam.state)
    sorunlar += ['cihaz: ' + s for s in cihaz['sorunlar']]
    uyarilar += ['cihaz: ' + s for s in cihaz['uyarilar']]
    calisma = calisma_sistemi_ozet(vault)
    uyarilar += ['calisma-sistemi: ' + s for s in calisma.pop('uyarilar')]
    return {'status': 'ok' if not sorunlar else 'sorunlu', 'firma_sayisi': len(firmalar), 'proje_sayisi': len(kayitli),
            'bilincli_firmasiz': sorted(set(bilincli) - set(celisen)),
            'sorunlar': sorunlar, 'uyarilar': uyarilar, 'cihaz': cihaz, 'calisma_sistemi': calisma}


def calisma_sistemi_ozet(vault, env=None):
    """Doktor icin calisma sistemi ozeti. Kurulu degilse uyari yoktur (istege bagli bilesen); kuruluysa her
    sapma bir uyaridir, doktorun cikis kodunu degistirmez."""
    try:
        import beyin_v3_worksystem as ws
        durum = ws.status(env)
    except Exception as exc:  # bozuk sahiplik kaydi doktoru dusurmez
        return {'kurulu': None, 'uyarilar': ['durum okunamadi (' + type(exc).__name__ + '): ' + str(exc)[:200]]}
    ozet = {'kurulu': durum['installed'], 'surum': durum.get('version'), 'kayit': durum['manifest'], 'uyarilar': []}
    if not durum['installed']:
        return ozet
    kurulu_vault = durum.get('vault')
    if kurulu_vault and ws.key(kurulu_vault) != ws.key(vault):
        ozet['uyarilar'].append('baska bir vault icin kurulu (' + str(kurulu_vault) + '); bu vault icin '
                                'hb calisma-sistemi kur --uygula')
    ozet['sorun_sayisi'] = len(durum['problems'])
    # Modul kendi CLI'sinin komutunu onerir; hb kullanicisi icin karsiligi gosterilir.
    ozet['uyarilar'] += [p.replace('install --apply', 'hb calisma-sistemi kur --uygula')
                         for p in durum['problems'][:10]]
    if len(durum['problems']) > 10:
        ozet['uyarilar'].append('ve ' + str(len(durum['problems']) - 10) + ' sorun daha: hb calisma-sistemi durum')
    return ozet


# ---------------------------------------------------------------- sizinti taramasi

_EMAIL = re.compile(r'(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})(?![A-Za-z0-9-])')
_IZINLI_EPOSTA = {'noreply@anthropic.com', 'noreply@github.com', 'git@github.com', 'action@github.com'}
_IZINLI_ALAN = ('users.noreply.github.com', 'example.com', 'example.org', 'example.net')
_AYRILMIS_TLD = ('.test', '.example', '.invalid', '.localhost', '.local')
_ANAHTARLAR = (
    ('github-token', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}\b')),
    ('github-token', re.compile(r'\bgithub_pat_[A-Za-z0-9_]{22,}\b')),
    ('api-key', re.compile(r'(?<![A-Za-z0-9_-])sk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{20,}')),
    ('aws-key', re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b')),
    ('slack-token', re.compile(r'\bxox[abposr]-[A-Za-z0-9-]{10,}')),
    ('google-key', re.compile(r'\bAIza[0-9A-Za-z_-]{35}\b')),
    ('private-key', re.compile(r'-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----')),
)
_ATLA = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', '.mypy_cache', '.pytest_cache'}


def _katla(value):
    value = unicodedata.normalize('NFC', value).replace('İ', 'i').replace('I', 'i').replace('ı', 'i')
    return unicodedata.normalize('NFC', value.casefold())


def _maskele(value):
    value = value.strip()
    return value[:1] + '***' if len(value) <= 4 else value[:4] + '***(' + str(len(value)) + ')'


def _eposta_izinli(address):
    address = address.lower()
    domain = address.rsplit('@', 1)[1]
    return (address in _IZINLI_EPOSTA or any(domain == d or domain.endswith('.' + d) for d in _IZINLI_ALAN)
            or domain.endswith(_AYRILMIS_TLD))


def sizinti_kelime_yollari(environ=None):
    """Kelime listesinin aranacagi yollar; scripts/hb_sizinti_kontrol.word_list_paths ile ayni sira:
    %LOCALAPPDATA%/hamzabeyin/, sonra $XDG_CONFIG_HOME veya ~/.config/hamzabeyin/ (varsayilan)."""
    environ = os.environ if environ is None else environ
    paths = []
    if environ.get('LOCALAPPDATA'):
        paths.append(Path(environ['LOCALAPPDATA']) / 'hamzabeyin' / SIZINTI_KELIMELERI)
    base = environ.get('XDG_CONFIG_HOME') or (str(Path(environ['HOME']) / '.config') if environ.get('HOME') else None)
    if base:
        paths.append(Path(base) / 'hamzabeyin' / SIZINTI_KELIMELERI)
    if not environ.get('HOME') and not environ.get('XDG_CONFIG_HOME'):
        paths.append(Path.home() / '.config' / 'hamzabeyin' / SIZINTI_KELIMELERI)
    return paths


def sizinti_kelimeleri(paths=None):
    """Yerel kelime listesi (repo'ya girmez). Satir basina bir terim, # yorum; tum yollar birlesir."""
    if paths is None:
        paths = sizinti_kelime_yollari()
    elif isinstance(paths, (str, Path)):
        paths = [paths]
    words = set()
    for path in paths:
        try:
            raw = Path(path).read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError):
            continue
        words.update(_katla(line.strip()) for line in raw.splitlines() if line.strip() and not line.strip().startswith('#'))
    return sorted(words, key=lambda w: (-len(w), w))


def _metni_tara(name, text, words):
    hits = []
    for number, line in enumerate(text.splitlines(), 1):
        if SIZINTI_ISARETI in line:
            continue
        for match in _EMAIL.finditer(line):
            if not _eposta_izinli(match.group(0)):
                hits.append({'dosya': name, 'satir': number, 'tur': 'email', 'eslesme': _maskele(match.group(0))})
        for kind, pattern in _ANAHTARLAR:
            for match in pattern.finditer(line):
                hits.append({'dosya': name, 'satir': number, 'tur': kind, 'eslesme': _maskele(match.group(0))})
        if words:
            folded = _katla(line)
            for word in words:
                if word in folded:
                    hits.append({'dosya': name, 'satir': number, 'tur': 'local-word', 'eslesme': _maskele(word)})
    return hits


def _koruma_betigi():
    """Kaynak depodaki scripts/hb_sizinti_kontrol.py (CI/git hook korumasi); kurulu vault'ta None."""
    repo = kaynak_depo()
    path = repo / 'scripts' / 'hb_sizinti_kontrol.py' if repo else None
    if path is None or not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location('hb_sizinti_kontrol_hb', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name in ('scan', 'iter_tree', 'fold', 'load_allowlist'):
            getattr(module, name)
        return module
    except Exception:
        return None


def scan(path, words):
    """Bir klasoru (veya dosyayi) kisisel veri izleri icin tarar; eslesmeler maskelenir.

    Kaynak depoda scripts/hb_sizinti_kontrol.py varsa onun kurallari (JWT, Windows profil yolu ve
    depo izinli listesi dahil) kullanilir; yoksa ayni tur adlariyla yerel kurallar.
    Donus: [{'dosya', 'satir', 'tur', 'eslesme'}]. `hb-sizinti: izinli` iceren satir atlanir."""
    root = Path(path)
    guard = _koruma_betigi()
    if guard is not None:
        try:
            base = root if root.is_dir() else root.parent
            folded = sorted({guard.fold(w.strip()) for w in words if w and w.strip()}, key=lambda w: (-len(w), w))
            allow = guard.load_allowlist() if base.resolve() == kaynak_depo() else frozenset()
            hits = guard.scan(guard.iter_tree(root, base), folded, allow)
            return [{'dosya': name, 'satir': line, 'tur': kind, 'eslesme': masked} for name, line, kind, masked in hits]
        except Exception:
            pass  # betik API'si degistiyse yerel kurallar
    return _scan_yerel(root, words)


def _scan_yerel(root, words):
    root = Path(root)
    words = [_katla(w) for w in words if w and w.strip()]
    items = [root] if root.is_file() else []
    if root.is_dir():
        for current, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in _ATLA)
            items += [Path(current) / name for name in sorted(files)]
    hits = []
    for item in items:
        if item.is_symlink():
            continue
        try:
            data = item.read_bytes()
        except OSError:
            continue
        if b'\0' in data[:8192] or len(data) > 5 * 1024 * 1024:
            continue
        name = item.name if item == root else item.relative_to(root).as_posix()
        hits += _metni_tara(name, data.decode('utf-8', errors='replace'), words)
    return hits


def kaynak_depo():
    """Bu modulun icinde bulundugu kaynak depo (template/.claude/scripts -> depo koku); kurulu vault'ta None."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / 'scripts' / 'install_v3.py').is_file() and (parent / 'template').is_dir():
            return parent
    return None


def sizinti_tara(vault, yol=None, kelimeler=None):
    root = Path(yol).expanduser().resolve() if yol else kaynak_depo()
    if root is None:
        raise HbHatasi('kaynak depo bulunamadi; --yol ile taranacak klasoru ver (vault varsayilan olarak taranmaz)')
    if not root.exists():
        raise HbHatasi('taranacak yol yok: ' + str(root))
    paths = [Path(kelimeler).expanduser()] if kelimeler else sizinti_kelime_yollari()
    if kelimeler and not paths[0].is_file():
        raise HbHatasi('kelime listesi bulunamadi: ' + str(paths[0]))
    words = sizinti_kelimeleri(paths)
    hits = scan(root, words)
    result = {'status': 'temiz' if not hits else 'bulgu', 'yol': str(root),
              'kelime_listesi': any(Path(p).is_file() for p in paths),
              'kelime_sayisi': len(words), 'bulgular': hits[:500], 'bulgu_sayisi': len(hits)}
    return result, (0 if not hits else 1)


# ---------------------------------------------------------------- senkron (private git)

def _senkron_dosyasi():
    return hamzabeyin_kok() / 'senkron.json'


def senkron_ayari(vault):
    path = _senkron_dosyasi()
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    entry = data.get('vaultlar', {}).get(str(Path(vault).resolve())) if isinstance(data, dict) else None
    return entry if isinstance(entry, dict) and isinstance(entry.get('git_dir'), str) else None


def _senkron_kaydet(vault, entry):
    path = _senkron_dosyasi()
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data.setdefault('schema', 1)
    data.setdefault('vaultlar', {})[str(Path(vault).resolve())] = entry
    _atomik(path, json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def _git_env():
    env = dict(os.environ)
    env.update(GIT_TERMINAL_PROMPT='0', LC_ALL='C', GIT_OPTIONAL_LOCKS='0')
    for key in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE'):
        env.pop(key, None)
    return env


def _git(git_dir, vault, *args, check=True, timeout=GIT_SURESI):
    command = ['git', '--git-dir=' + str(git_dir), '--work-tree=' + str(vault), *args]
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', errors='replace',
                                timeout=timeout, env=_git_env(), cwd=str(vault))
    except FileNotFoundError as exc:
        raise HbHatasi('git bulunamadi; senkron icin git kurulu olmali') from exc
    except subprocess.TimeoutExpired as exc:
        raise HbHatasi('git ' + args[0] + ' zaman asimina ugradi') from exc
    if check and result.returncode:
        raise HbHatasi('git ' + ' '.join(args[:2]) + ' basarisiz (cikis ' + str(result.returncode) + '): ' +
                       (result.stderr or result.stdout).strip()[-800:])
    return result


def github_slug(url):
    patterns = (r'^https?://(?:[^@/]+@)?github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$',
                r'^(?:ssh://)?git@github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$')
    for pattern in patterns:
        match = re.match(pattern, url.strip(), re.I)
        if match:
            return match.group(1) + '/' + match.group(2)
    return None


def uzak_gizlilik(url):
    """'gizli' | 'acik' | 'yerel' | 'bilinmiyor'. GitHub icin gh ile gorunurluk sorulur (salt okuma)."""
    text = url.strip()
    if text.startswith('file://') or (not re.match(r'^[\w+.-]+://', text) and not re.match(r'^[\w.-]+@[\w.-]+:', text)
                                       and Path(text).expanduser().exists()):
        return 'yerel'
    slug = github_slug(text)
    if slug is None or shutil.which('gh') is None:
        return 'bilinmiyor'
    try:
        result = subprocess.run(['gh', 'repo', 'view', slug, '--json', 'visibility'], capture_output=True, text=True,
                                timeout=30, env=_git_env())
        visibility = json.loads(result.stdout).get('visibility') if result.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired, AttributeError):
        visibility = None
    if not isinstance(visibility, str):
        return 'bilinmiyor'
    return 'acik' if visibility.upper() == 'PUBLIC' else 'gizli' if visibility.upper() in ('PRIVATE', 'INTERNAL') else 'bilinmiyor'


def varsayilan_git_dir():
    return hamzabeyin_kok() / 'vault.git'


def senkron_kur(vault, uzak, git_dir=None, onayla_gizlilik=False):
    vault = Path(vault).resolve()
    if not uzak or not uzak.strip():
        raise HbHatasi('--uzak (private git deposu) zorunlu')
    if shutil.which('git') is None:
        raise HbHatasi('git bulunamadi; senkron icin git kurulu olmali')
    git_dir = _guvenli_hedef(git_dir or varsayilan_git_dir(), vault, 'git dizini')
    gizlilik = uzak_gizlilik(uzak)
    if gizlilik == 'acik':
        raise HbHatasi('uzak depo PUBLIC: kisisel vault public bir depoya asla gonderilmez (' + uzak + ')')
    if gizlilik == 'bilinmiyor' and not onayla_gizlilik:
        raise HbHatasi('uzak deponun gizli oldugu dogrulanamadi; private oldugundan eminsen --onayla-gizlilik ekle')
    if (vault / '.git').exists():
        raise HbHatasi('vault icinde .git var; HamzaBeyin senkronu git dizinini vault disinda tutar (' + str(vault / '.git') + ')')
    mevcut = senkron_ayari(vault)
    if git_dir.exists() and any(git_dir.iterdir()):
        if not (git_dir / 'HEAD').is_file():
            raise HbHatasi('git dizini bos degil ve bir git deposu degil: ' + str(git_dir))
        worktree = _git(git_dir, vault, 'config', '--get', 'core.worktree', check=False).stdout.strip()
        if worktree and Path(worktree).resolve() != vault:
            raise HbHatasi('git dizini baska bir vault icin kurulmus: ' + worktree)
        yeni = False
    else:
        git_dir.mkdir(parents=True, exist_ok=True)
        _git(git_dir, vault, 'init', '--quiet')
        yeni = True
    for key, value in (('core.bare', 'false'), ('core.worktree', str(vault)), ('core.autocrlf', 'false'),
                       ('core.quotepath', 'false'), ('pull.rebase', 'true'), ('rebase.autoStash', 'true'),
                       ('push.default', 'simple')):
        _git(git_dir, vault, 'config', key, value)
    if _git(git_dir, vault, 'config', '--get', 'user.email', check=False).returncode:
        _git(git_dir, vault, 'config', 'user.email', 'hamzabeyin@' + _slug(socket.gethostname(), 40) + '.local')
    if _git(git_dir, vault, 'config', '--get', 'user.name', check=False).returncode:
        _git(git_dir, vault, 'config', 'user.name', 'hamzabeyin ' + socket.gethostname())
    if yeni:
        _git(git_dir, vault, 'symbolic-ref', 'HEAD', 'refs/heads/main')
    _git_kurallari_yaz(git_dir)
    if _git(git_dir, vault, 'remote', 'get-url', 'origin', check=False).returncode:
        _git(git_dir, vault, 'remote', 'add', 'origin', uzak.strip())
    else:
        _git(git_dir, vault, 'remote', 'set-url', 'origin', uzak.strip())
    _git(git_dir, vault, 'fetch', '--quiet', 'origin')
    uzak_var = _git(git_dir, vault, 'rev-parse', '--verify', '--quiet', 'refs/remotes/origin/main', check=False).returncode == 0
    yerel_commit = _git(git_dir, vault, 'rev-parse', '--verify', '--quiet', 'HEAD', check=False).returncode == 0
    alinan, farkli = 0, []
    if uzak_var and not yerel_commit:
        # Ikinci cihaz: HEAD ve index uzak dala gelir, calisma agaci korunur; yalniz eksik dosyalar acilir.
        _git(git_dir, vault, 'reset', '--quiet', '--mixed', 'refs/remotes/origin/main')
        _git(git_dir, vault, 'branch', '--quiet', '--set-upstream-to=origin/main', 'main', check=False)
        deleted = [n for n in _git(git_dir, vault, 'ls-files', '--deleted', '-z').stdout.split('\0') if n]
        for start in range(0, len(deleted), 200):
            _git(git_dir, vault, 'checkout', '--', *deleted[start:start + 200])
        alinan = len(deleted)
        farkli = [n for n in _git(git_dir, vault, 'diff', '--name-only', '-z').stdout.split('\0') if n]
    entry = {'git_dir': str(git_dir), 'uzak': uzak.strip(), 'gizlilik': gizlilik, 'kurulum': _simdi()}
    if farkli:
        entry['inceleme'] = farkli[:1000]  # hb senkron bunlari onaysiz gondermez
    _senkron_kaydet(vault, entry)
    result = {'status': 'ok', 'eylem': 'kuruldu', 'git_dir': str(git_dir), 'uzak': uzak.strip(), 'gizlilik': gizlilik,
              'uzak_dal_var': uzak_var, 'alinan_dosya': alinan, 'yerel_farkli_dosyalar': farkli[:100],
              'onceki_kurulum': bool(mevcut),
              'sonraki_adim': 'beyin.py hb senkron (commit + pull --rebase + push + indeks sync)'}
    if farkli:
        result['not'] = ('Bu cihazdaki ' + str(len(farkli)) + ' dosya uzak surumden farkli; hicbiri ezilmedi. '
                         'hb senkron bunlari onaysiz gondermez: uzak surumu istiyorsan dosyayi git checkout ile geri al, '
                         'yerel surumu istiyorsan hb senkron --yerel-onayla.')
    return result


def _cakismalar(git_dir, vault):
    return [n for n in _git(git_dir, vault, 'diff', '--name-only', '--diff-filter=U', '-z', check=False).stdout.split('\0') if n]


def _islem_suruyor(git_dir):
    git_dir = Path(git_dir)
    if (git_dir / 'rebase-merge').exists() or (git_dir / 'rebase-apply').exists():
        return 'rebase'
    if (git_dir / 'MERGE_HEAD').exists():
        return 'merge'
    return None


def senkron_durum(vault):
    vault = Path(vault).resolve()
    entry = senkron_ayari(vault)
    if entry is None:
        return {'status': 'kurulmamis', 'not': 'once: beyin.py hb senkron kur --uzak <private git URL>'}
    git_dir = Path(entry['git_dir'])
    status = _git(git_dir, vault, '--no-optional-locks', 'status', '--porcelain=v1', '-z', check=False)
    degisen = [item[3:] for item in status.stdout.split('\0') if len(item) > 3]
    ileri = geri = None
    counts = _git(git_dir, vault, 'rev-list', '--left-right', '--count', 'HEAD...refs/remotes/origin/main', check=False)
    if counts.returncode == 0 and counts.stdout.split():
        ileri, geri = (int(x) for x in counts.stdout.split()[:2])
    islem = _islem_suruyor(git_dir)
    return {'status': 'ok' if not islem else 'cakisma', 'git_dir': str(git_dir), 'uzak': entry.get('uzak'),
            'degisen_dosyalar': degisen[:200], 'degisen_sayisi': len(degisen), 'ileride': ileri, 'geride': geri,
            'suren_islem': islem, 'cakisan_dosyalar': _cakismalar(git_dir, vault) if islem else [],
            'not': 'salt okunur; uzak depoya baglanilmadi (ileride/geride son fetch durumuna gore)'}


def _isaretli_dosyalar(vault, names):
    out = []
    for name in names:
        path = Path(vault) / name
        try:
            if path.is_file() and CAKISMA_ISARETI.search(path.read_text(encoding='utf-8', errors='replace')):
                out.append(name)
        except OSError:
            continue
    return out


def _gonderim_engeli(git_dir, vault, entry, gizlilik_sor=True):
    """Her push oncesi: origin (ve varsa pushurl) kayitli uzakla ayni mi, GitHub deposu hala private mi.
    Sorun varsa Turkce bir neden, yoksa None. gh yoksa gorunurluk yeniden sorulamaz; kurulumdaki karar gecer."""
    kayitli = str(entry.get('uzak') or '').strip()
    origin = _git(git_dir, vault, 'remote', 'get-url', 'origin', check=False)
    url = origin.stdout.strip() if origin.returncode == 0 else ''
    if not kayitli or url != kayitli:
        return ('origin adresi kayitli uzaktan farkli (' + (url or 'yok') + ' != ' + (kayitli or 'yok') +
                '); gonderilmedi. Bilerek degistirdiysen hb senkron kur --uzak ile yeniden kur')
    pushurl = [line.strip() for line in _git(git_dir, vault, 'config', '--get-all', 'remote.origin.pushurl',
                                              check=False).stdout.splitlines() if line.strip()]
    if any(item != kayitli for item in pushurl):
        return 'remote.origin.pushurl kayitli uzaktan farkli; gonderilmedi (' + ', '.join(pushurl) + ')'
    if not gizlilik_sor:
        return None
    gizlilik = uzak_gizlilik(kayitli)
    if gizlilik == 'acik':
        return 'uzak depo artik PUBLIC: kisisel vault public bir depoya gonderilmez (' + kayitli + ')'
    if (gizlilik == 'bilinmiyor' and github_slug(kayitli) and shutil.which('gh') is not None
            and entry.get('gizlilik') != 'bilinmiyor'):
        return 'uzak deponun hala private oldugu gh ile dogrulanamadi; gonderilmedi (ag/gh oturumunu kontrol et)'
    return None


def _git_kurallari_yaz(git_dir):
    """info/exclude ve info/attributes: kurulumda ve her senkronda guncel listeyle yeniden yazilir."""
    info = Path(git_dir) / 'info'
    info.mkdir(exist_ok=True)
    _atomik(info / 'exclude', '# HamzaBeyin: makineye ozgu ve yeniden uretilebilir yollar (vault\'a dosya yazilmaz)\n' +
            '\n'.join(GIT_HARIC) + '\n')
    _atomik(info / 'attributes', '\n'.join(GIT_NITELIKLER) + '\n')


def senkron_calistir(vault, state, load_sync, yerel_onayla=False):
    vault = Path(vault).resolve()
    entry = senkron_ayari(vault)
    if entry is None:
        raise HbHatasi('senkron kurulmamis; once: beyin.py hb senkron kur --uzak <private git URL>')
    git_dir = Path(entry['git_dir'])
    if not (git_dir / 'HEAD').is_file():
        raise HbHatasi('git dizini bulunamadi: ' + str(git_dir))
    _git_kurallari_yaz(git_dir)  # eski kurulumlar da guncel haric listesini alir
    host = socket.gethostname()
    adimlar = []
    if entry.get('inceleme'):
        bekleyen = [n for n in _git(git_dir, vault, 'diff', '--name-only', '-z', 'HEAD', '--', *entry['inceleme'][:200],
                                    check=False).stdout.split('\0') if n]
        if bekleyen and not yerel_onayla:
            return {'status': 'inceleme', 'yerel_farkli_dosyalar': bekleyen,
                    'not': 'Kurulumda uzak surumden farkli bulunan dosyalar var. Uzak surum icin: git --git-dir <git_dir> '
                           '--work-tree <vault> checkout -- <dosya>; yerel surumu gondermek icin: hb senkron --yerel-onayla'}, 3
        entry = {key: value for key, value in entry.items() if key != 'inceleme'}
        _senkron_kaydet(vault, entry)
        adimlar.append('kurulum incelemesi kapandi')
    islem = _islem_suruyor(git_dir)
    if islem == 'rebase':
        return {'status': 'cakisma', 'suren_islem': 'rebase', 'cakisan_dosyalar': _cakismalar(git_dir, vault),
                'not': 'yarim kalmis bir rebase var; git --git-dir ile cozup tamamla ya da iptal et, sonra tekrar calistir'}, 3
    if islem == 'merge':
        unmerged = _cakismalar(git_dir, vault)
        changed = [n for n in _git(git_dir, vault, 'diff', '--name-only', '-z', 'HEAD', check=False).stdout.split('\0') if n]
        marked = _isaretli_dosyalar(vault, set(unmerged) | set(changed))
        if marked:
            return {'status': 'cakisma', 'suren_islem': 'merge', 'cakisan_dosyalar': sorted(set(unmerged) | set(marked)),
                    'not': 'cakisma isaretleri (<<<<<<< / >>>>>>>) duruyor; dosyalari elle birlestir, sonra hb senkron'}, 3
        _git(git_dir, vault, 'add', '-A')
        _git(git_dir, vault, 'commit', '--quiet', '--no-edit')
        adimlar.append('birlestirme tamamlandi')
    _git(git_dir, vault, 'add', '-A')
    if _git(git_dir, vault, 'diff', '--cached', '--quiet', check=False).returncode:
        _git(git_dir, vault, 'commit', '--quiet', '-m', 'hb: ' + host + ' ' + _simdi())
        adimlar.append('yerel degisiklikler commit edildi')
    engel = _gonderim_engeli(git_dir, vault, entry)  # fetch/push oncesi uzak ve gizlilik yeniden dogrulanir
    if engel:
        return {'status': 'reddedildi', 'adimlar': adimlar, 'not': engel}, 1
    _git(git_dir, vault, 'fetch', '--quiet', 'origin')
    uzak_var = _git(git_dir, vault, 'rev-parse', '--verify', '--quiet', 'refs/remotes/origin/main', check=False).returncode == 0
    yerel_var = _git(git_dir, vault, 'rev-parse', '--verify', '--quiet', 'HEAD', check=False).returncode == 0
    if uzak_var and yerel_var:
        pulled = _git(git_dir, vault, 'pull', '--quiet', '--rebase', '--autostash', 'origin', 'main', check=False)
        if pulled.returncode:
            if _islem_suruyor(git_dir) == 'rebase':
                _git(git_dir, vault, 'rebase', '--abort', check=False)
            merged = _git(git_dir, vault, 'merge', '--no-edit', '--quiet', 'refs/remotes/origin/main', check=False)
            if merged.returncode:
                conflicts = _cakismalar(git_dir, vault)
                return {'status': 'cakisma', 'suren_islem': 'merge', 'cakisan_dosyalar': conflicts, 'adimlar': adimlar,
                        'not': 'Iki cihaz ayni dosyalari farkli degistirdi. Hicbir surum atilmadi: dosyalardaki '
                               '<<<<<<< / >>>>>>> bolumlerini elle birlestir, sonra tekrar beyin.py hb senkron.'}, 3
            adimlar.append('uzak degisiklikler birlestirildi (merge)')
        else:
            adimlar.append('uzak degisiklikler alindi (rebase)')
    elif uzak_var and not yerel_var:
        _git(git_dir, vault, 'reset', '--quiet', '--mixed', 'refs/remotes/origin/main')
        adimlar.append('uzak dal alindi')
    if _git(git_dir, vault, 'rev-parse', '--verify', '--quiet', 'HEAD', check=False).returncode == 0:
        engel = _gonderim_engeli(git_dir, vault, entry, gizlilik_sor=False)  # pull sirasinda degisti mi
        if engel:
            return {'status': 'reddedildi', 'adimlar': adimlar, 'not': engel}, 1
        pushed = _git(git_dir, vault, 'push', '--quiet', 'origin', 'HEAD:refs/heads/main', check=False)
        if pushed.returncode:
            return {'status': 'gonderilemedi', 'adimlar': adimlar,
                    'not': 'push reddedildi (force-push yapilmaz); baska cihaz yeni degisiklik gonderdiyse hb senkron tekrar calistir',
                    'git': (pushed.stderr or '').strip()[-400:]}, 1
        _git(git_dir, vault, 'branch', '--quiet', '--set-upstream-to=origin/main', check=False)
        adimlar.append('gonderildi')
    indeks = None
    try:
        refreshed = load_sync()(vault, state).sync()
        indeks = {'status': refreshed.get('status'), 'uyari_sayisi': len(refreshed.get('warnings', [])),
                  'cakisma_sayisi': len(refreshed.get('conflicts', []))}
    except Exception as exc:
        indeks = {'status': 'hata', 'hata': type(exc).__name__ + ': ' + str(exc)[:300]}
    return {'status': 'ok', 'adimlar': adimlar, 'indeks': indeks}, 0


def calisma_sistemi(baglam, args):
    """beyin_v3_worksystem islemleri bu vault ile; sonuc modulun kendi raporudur."""
    import beyin_v3_worksystem as ws
    eylem = args.hb_eylem
    try:
        if eylem in ('plan', 'kur'):
            result = ws.install(baglam.vault, ws.parse_clients(args.istemci), args.python,
                                apply=eylem == 'kur' and args.uygula)
            return result, 1 if result['conflicts'] else 0
        if eylem == 'durum':
            result = ws.status()
            return result, 1 if result['problems'] else 0
        if eylem == 'kaldir':
            result = ws.uninstall(ws.parse_clients(args.istemci), apply=args.uygula)
            return result, 1 if any(a['result'] == 'hata' for a in result['actions']) else 0
        return ws.link_project(args.klasor, args.proje, apply=args.uygula, remove=args.kaldir), 0
    except (ws.WorksystemError, OSError) as exc:
        raise HbHatasi('calisma-sistemi: ' + str(exc)) from exc


def senkron(baglam, args):
    if args.senkron_eylem == 'kur':
        if args.yerel_onayla:
            raise HbHatasi('--yerel-onayla yalniz hb senkron (calistir) ile kullanilir')
        return senkron_kur(baglam.vault, args.uzak, args.git_dir, args.onayla_gizlilik)
    if args.uzak or args.git_dir or args.onayla_gizlilik:
        raise HbHatasi('--uzak, --git-dir ve --onayla-gizlilik yalniz hb senkron kur ile kullanilir')
    if args.senkron_eylem == 'durum':
        if args.yerel_onayla:
            raise HbHatasi('--yerel-onayla yalniz hb senkron (calistir) ile kullanilir')
        return senkron_durum(baglam.vault)
    return senkron_calistir(baglam.vault, baglam.state, baglam._load_sync, args.yerel_onayla)


# ---------------------------------------------------------------- dispatch

ALANLAR = {'firma': firma, 'proje': proje, 'karar': karar, 'fikir': fikir, 'arastirma': arastirma,
           'otomasyon': otomasyon, 'yedek': yedek, 'senkron': senkron, 'calisma-sistemi': calisma_sistemi}


def run(args, vault, state, load_sync):
    """`hb` komutunu calistirir; (sonuc, cikis kodu) dondurur. HbHatasi ve motor hatalari yukari cikar."""
    baglam = Baglam(vault, state, load_sync)
    alan = args.hb_alan
    if alan == 'cihaz':
        result = cihaz_kontrol(baglam.vault, baglam.state)
        code = 0 if result['status'] == 'ok' else 1
    elif alan == 'doktor':
        result = doktor(baglam)
        code = 0 if result['status'] == 'ok' else 1
    elif alan == 'sizinti-tara':
        result, code = sizinti_tara(baglam.vault, args.yol, args.kelimeler)
    elif alan == 'gunluk':
        import beyin_v3_gunluk
        result, code = beyin_v3_gunluk.run(baglam, args)
    else:
        result = ALANLAR[alan](baglam, args)
        code = 0
        if isinstance(result, tuple):
            result, code = result
    if baglam.yazilan:
        result.setdefault('yazilan', baglam.yazilan)
    return result, code
