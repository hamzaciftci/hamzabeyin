"""HamzaBeyin gunluk bakim: `beyin.py hb gunluk` ve `beyin.py hb gunluk zamanla` (yalniz standart kutuphane).

`hb gunluk` sirayla doktor ozeti, otomasyon dogrulamasi (--hepsi), yerel yedek (--tut 14) ve senkron durumunu
calistirir. Her adim bagimsizdir: biri hata verirse digerleri yine calisir. Hicbir dis sisteme yazmaz ve aga
cikmaz (senkron durumu yalniz yerel git sorgusudur). Rapor vault disinda
<hamzabeyin klasoru>/gunluk/YYYY-MM-DD-<vault anahtari>.json olarak saklanir; vault basina en yeni RAPOR_TUT rapor kalir.

`hb gunluk zamanla` isletim sisteminin zamanlayicisina `beyin.py hb gunluk` calistiran gunluk bir gorev
kaydeder (--kaldir ile kaldirir). Gorev adi vault anahtarini icerir (zamanlayici_adlari). --uygula verilmezse
yalniz ne yapilacagini gosterir, hicbir sey yazmaz.
Ayrinti: docs/hamzabeyin/uygulama/02-hb-komutlari.md.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import subprocess
import sys
import xml.etree.ElementTree as ET

import beyin_v3_hamzabeyin as hb

YEDEK_TUT = 14
RAPOR_TUT = 30
RAPOR_DESENI = re.compile(r'\d{4}-\d{2}-\d{2}(-[0-9a-f]{8})?\.json')  # tarih-<vault anahtari>.json
SAAT_DESENI = re.compile(r'([01]?\d|2[0-3]):([0-5]\d)')
VARSAYILAN_SAAT = '09:00'
OTOMASYON_ID = 'gunluk-bakim'
SCHTASKS_AD = 'HamzaBeyin Gunluk Bakim'
LAUNCHD_ETIKET = 'com.hamzabeyin.gunluk'
CRON_ISARETI = 'hamzabeyin-gunluk-bakim'
TR_SINIRI = 261  # schtasks /TR en fazla 261 karakter kabul eder
TEMIZ = ('ok', 'atlandi')
BASARISIZ = ('hata', 'sorun')  # cikis kodu 1 yalniz bunlarda; uyarilar raporlanir ama gorevi dusurmez


def add_parser(alan):
    """`hb gunluk [calistir|zamanla]` alt komutunu hb ALAN listesine ekler."""
    p = alan.add_parser('gunluk', help='Gunluk bakim: doktor, otomasyon dogrula --hepsi, yedek al --tut 14, senkron durum')
    p.add_argument('gunluk_eylem', nargs='?', choices=('calistir', 'zamanla'), default='calistir',
                   help='calistir (varsayilan) | zamanla')
    p.add_argument('--saat', help='zamanla: gunluk calisma saati HH:MM (varsayilan ' + VARSAYILAN_SAAT + ')')
    p.add_argument('--kaldir', action='store_true', help='zamanla: kayitli gunluk gorevi kaldir')
    p.add_argument('--uygula', action='store_true', help='zamanla: gercekten kaydet/kaldir (yoksa yalniz plan)')
    p.add_argument('--python', help='zamanla: gorevde kullanilacak Python (varsayilan: bu yorumlayici)')
    return p


def run(baglam, args):
    """(sonuc, cikis kodu)."""
    if args.gunluk_eylem == 'zamanla':
        return zamanla(baglam, saat=args.saat, kaldir=args.kaldir, uygula=args.uygula, python=args.python)
    if args.saat or args.kaldir or args.uygula or args.python:
        raise hb.HbHatasi('--saat, --kaldir, --uygula ve --python yalniz hb gunluk zamanla ile kullanilir')
    return gunluk(baglam)


# ---------------------------------------------------------------- gunluk rapor

def rapor_klasoru():
    return hb.hamzabeyin_kok() / 'gunluk'


def _hata(exc):
    return {'status': 'hata', 'hata': type(exc).__name__ + ': ' + str(exc)[:500]}


def _adim_doktor(baglam):
    result = hb.doktor(baglam)
    sorunlar, uyarilar = result.get('sorunlar', []), result.get('uyarilar', [])
    status = 'sorun' if sorunlar else 'uyari' if uyarilar else 'ok'
    return {'status': status, 'sorun_sayisi': len(sorunlar), 'uyari_sayisi': len(uyarilar),
            'sorunlar': sorunlar[:20], 'uyarilar': uyarilar[:20]}


def _adim_otomasyon(baglam):
    result, _ = hb.otomasyon_dogrula_hepsi(baglam, aktif_et=False)
    ozet = result['ozet']
    status = 'hata' if ozet['hata'] else 'uyari' if ozet['plana_cekilen'] else 'ok'
    return {'status': status, 'ozet': ozet, 'sonuclar': result['sonuclar']}


def _adim_yedek(baglam):
    result = hb.yedek_al(baglam.vault, baglam.state, None, YEDEK_TUT)
    return {'status': 'ok' if result.get('status') == 'ok' else 'hata', 'zip': result.get('zip'),
            'dosya_sayisi': result.get('dosya_sayisi'), 'sqlite': result.get('sqlite'), 'tut': YEDEK_TUT,
            'silinen_eski_yedekler': result.get('silinen_eski_yedekler', [])}


def _adim_senkron(baglam):
    if hb.senkron_ayari(baglam.vault) is None:
        return {'status': 'atlandi', 'not': 'senkron kurulu degil'}
    result = hb.senkron_durum(baglam.vault)  # salt okunur, uzak depoya baglanmaz
    status = 'ok' if result.get('status') == 'ok' else 'uyari'
    return {'status': status, 'durum': result.get('status'), 'degisen_sayisi': result.get('degisen_sayisi'),
            'ileride': result.get('ileride'), 'geride': result.get('geride'), 'suren_islem': result.get('suren_islem'),
            'cakisan_dosyalar': result.get('cakisan_dosyalar', [])}


ADIMLAR = (('doktor', _adim_doktor), ('otomasyon_dogrula', _adim_otomasyon), ('yedek', _adim_yedek),
           ('senkron_durum', _adim_senkron))


def vault_anahtari(vault):
    return hashlib.sha256(str(Path(vault).resolve()).encode('utf-8')).hexdigest()[:8]


def _rapor_yaz(vault, result, today):
    klasor = hb._guvenli_hedef(rapor_klasoru(), vault, 'gunluk rapor klasoru')
    anahtar = vault_anahtari(vault)  # ayni makinedeki iki vault ayni gunun raporunu ezmez
    path = klasor / (today.isoformat() + '-' + anahtar + '.json')
    result['rapor'] = str(path)
    hb._atomik(path, json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    raporlar = sorted(p for p in klasor.iterdir() if p.is_file() and RAPOR_DESENI.fullmatch(p.name)
                      and p.name.endswith('-' + anahtar + '.json'))
    silinen = []
    for old in raporlar[:-RAPOR_TUT] if len(raporlar) > RAPOR_TUT else []:
        old.unlink()
        silinen.append(old.name)
    return silinen


def gunluk(baglam, today=None):
    today = today or date.today()
    result = {'status': 'ok', 'eylem': 'gunluk-bakim', 'tarih': today.isoformat(),
              'baslangic': datetime.now().astimezone().isoformat(timespec='seconds'),
              'vault': str(baglam.vault), 'adimlar': []}
    for ad, adim in ADIMLAR:
        try:
            sonuc = adim(baglam)
        except Exception as exc:  # bir adimin hatasi digerlerini durdurmaz
            sonuc = _hata(exc)
        result['adimlar'].append(dict({'ad': ad}, **sonuc))
    temiz = not any(a['status'] in BASARISIZ for a in result['adimlar'])
    result['status'] = 'ok' if all(a['status'] in TEMIZ for a in result['adimlar']) else 'uyari'
    result['ozet'] = {a['ad']: a['status'] for a in result['adimlar']}
    result['bitis'] = datetime.now().astimezone().isoformat(timespec='seconds')
    if baglam.yazilan:
        result['yazilan'] = list(baglam.yazilan)
    try:
        silinen = _rapor_yaz(baglam.vault, result, today)
    except Exception as exc:
        result.pop('rapor', None)
        result['rapor_hatasi'] = type(exc).__name__ + ': ' + str(exc)[:500]
        result['status'] = 'uyari'
        temiz = False
    else:
        result['silinen_eski_raporlar'] = silinen
    return result, 0 if temiz else 1


# ---------------------------------------------------------------- zamanla

# " tirnaklamayi bozar; % cmd/Gorev Zamanlayici ortam degiskeni ve cron'da satir sonudur; & | < > ^ gosterilen
# cmd satirini guvensiz yapar (calistirma kabuksuz olsa da plan ile uygulama ayni yollari kabul eder).
YASAK_YOL_KARAKTERLERI = '"%&|<>^\n\r'


def zamanlayici_adlari(vault):
    """Vault'a ozgu zamanlayici adlari: ayni makinedeki iki vault birbirinin gorevini ezmez veya silmez.

    SCHTASKS_AD, LAUNCHD_ETIKET ve CRON_ISARETI eski (vault anahtarsiz) adlardir; yalniz ayni vault'a
    ait oldugu komut satirindan dogrulanirsa temizlenir."""
    anahtar = vault_anahtari(vault)
    return {'schtasks': SCHTASKS_AD + ' ' + anahtar, 'launchd': LAUNCHD_ETIKET + '.' + anahtar,
            'cron': CRON_ISARETI + '-' + anahtar}


def _saat(value):
    match = SAAT_DESENI.fullmatch((value or VARSAYILAN_SAAT).strip())
    if not match:
        raise hb.HbHatasi('gecersiz --saat %r: HH:MM bekleniyor (00:00-23:59)' % value)
    return int(match.group(1)), int(match.group(2))


def _yol_kontrol(path, what):
    text = str(path)
    if not Path(text).is_absolute():
        raise hb.HbHatasi(what + ' mutlak bir yol olmali: ' + text)
    bad = sorted({c for c in text if c in YASAK_YOL_KARAKTERLERI})
    if bad:
        raise hb.HbHatasi(what + ' icinde desteklenmeyen karakter var (' + ' '.join(repr(c) for c in bad) + '): ' + text)
    return text


def windows_tr(python, beyin):
    """schtasks /TR degeri: iki yol da her zaman cift tirnakli (bosluk, Turkce karakter, tek tirnak guvenli)."""
    return '"' + python + '" "' + beyin + '" hb gunluk'


def windows_komutlari(python, beyin, saat, ad, kaldir=False):
    if kaldir:
        return [['schtasks', '/Delete', '/TN', ad, '/F']]
    tr = windows_tr(python, beyin)
    if len(tr) > TR_SINIRI:
        raise hb.HbHatasi('schtasks /TR en fazla %d karakter olabilir (%d): Python veya vault yolu cok uzun'
                          % (TR_SINIRI, len(tr)))
    return [['schtasks', '/Create', '/SC', 'DAILY', '/TN', ad, '/TR', tr, '/ST', '%02d:%02d' % saat, '/F']]


def windows_komut_satirlari(argv):
    """Gosterim icin: cmd ve PowerShell'de aynen calisan satirlar. Uygulama kabuk kullanmaz (subprocess listesi)."""
    cmd = subprocess.list2cmdline(argv)
    # PowerShell 5.1 yerel komutlara \" kacisini bozar; --% (stop-parsing) satirin geri kalanini aynen iletir.
    return {'cmd': cmd, 'powershell': argv[0] + '.exe --% ' + subprocess.list2cmdline(argv[1:])}


def launchagents_klasoru():
    return Path.home() / 'Library/LaunchAgents'


def launchd_plist_yolu(etiket):
    return launchagents_klasoru() / (etiket + '.plist')


def launchd_log_yolu(etiket):
    return rapor_klasoru() / (etiket + '.hata.log')


def launchd_plist(python, beyin, saat, etiket):
    data = {'Label': etiket, 'ProgramArguments': [python, beyin, 'hb', 'gunluk'],
            'StartCalendarInterval': {'Hour': saat[0], 'Minute': saat[1]}, 'RunAtLoad': False,
            'StandardErrorPath': str(launchd_log_yolu(etiket))}
    return plistlib.dumps(data, sort_keys=True)


def _uid():
    return os.getuid()


def cron_satiri(python, beyin, saat, isaret):
    return ('%d %d * * * %s %s hb gunluk >/dev/null 2>&1 # %s'
            % (saat[1], saat[0], shlex.quote(python), shlex.quote(beyin), isaret))


def _cron_isaretli(line, isaret):
    return line.rstrip().endswith('# ' + isaret)


def _calistir(command, input_text=None, tolere=False):
    """Zamanlayici komutu: kabuksuz, zaman asimli, check'li. tolere=True ise basarisiz sonucu dondurur."""
    try:
        return subprocess.run(command, input=input_text, capture_output=True, text=True, errors='replace',
                              timeout=hb.KOMUT_SURESI, check=True)
    except subprocess.CalledProcessError as exc:
        if tolere:
            return exc
        detay = ((exc.stderr or '') + (exc.stdout or '')).strip()[-500:]
        raise hb.HbHatasi(command[0] + ' ' + ' '.join(command[1:2]) + ' basarisiz (cikis ' + str(exc.returncode) +
                          '): ' + detay) from exc
    except FileNotFoundError as exc:
        raise hb.HbHatasi(command[0] + ' bulunamadi') from exc
    except subprocess.TimeoutExpired as exc:
        raise hb.HbHatasi(command[0] + ' zaman asimina ugradi') from exc


def _cron_oku():
    result = _calistir(['crontab', '-l'], tolere=True)
    if result.returncode:
        if 'no crontab' in (result.stderr or '').lower():
            return ''
        raise hb.HbHatasi('crontab -l basarisiz (cikis ' + str(result.returncode) + '): ' +
                          (result.stderr or '').strip()[-300:])
    return result.stdout or ''


def _schtasks_eylemi(ad):
    """Kayitli gorevin (Command, Arguments) cifti; okunamazsa None. Salt okunur (schtasks /Query /XML)."""
    try:
        result = subprocess.run(['schtasks', '/Query', '/TN', ad, '/XML'], capture_output=True,
                                timeout=hb.KOMUT_SURESI, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    raw = result.stdout or b''
    encodings = ('utf-16',) if raw[:2] in (b'\xff\xfe', b'\xfe\xff') or b'\x00' in raw[:200] else ('utf-8', 'oem', 'mbcs')
    for encoding in encodings:
        try:
            text = raw.decode(encoding)
            break
        except (LookupError, UnicodeError):
            continue
    else:
        return None
    text = re.sub(r'^\s*<\?xml[^>]*\?>', '', text.lstrip('﻿'))
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    namespace = {'t': 'http://schemas.microsoft.com/windows/2004/02/mit/task'}
    command = root.find('.//t:Actions/t:Exec/t:Command', namespace)
    arguments = root.find('.//t:Actions/t:Exec/t:Arguments', namespace)
    if command is None:
        return None
    return (command.text or '').strip(), (arguments.text or '').strip() if arguments is not None else ''


# Kayit kontrolleri: /Create, bootstrap veya crontab yazimindan sonra saklanan komutu geri okur ve bu vault'un
# beyin.py yolunu (ve Python'u) icerdigini dogrular. 'farkli' ise otomasyon aktif edilmez.

def _windows_kontrol(python, beyin, ad):
    okunan = _schtasks_eylemi(ad)
    if okunan is None:
        return {'durum': 'okunamadi', 'not': 'schtasks /Query /XML okunamadi; elle kontrol et'}
    command, arguments = okunan
    ayni = (os.path.normcase(command.strip('"')) == os.path.normcase(python)
            and os.path.normcase(arguments) == os.path.normcase('"' + beyin + '" hb gunluk'))
    return {'durum': 'eslesti' if ayni else 'farkli', 'command': command, 'arguments': arguments}


def _macos_kontrol(python, beyin, path):
    try:
        arguments = plistlib.loads(Path(path).read_bytes()).get('ProgramArguments')
    except (OSError, ValueError, plistlib.InvalidFileException, AttributeError):
        return {'durum': 'okunamadi', 'not': 'plist okunamadi: ' + str(path)}
    ayni = arguments == [python, beyin, 'hb', 'gunluk']
    return {'durum': 'eslesti' if ayni else 'farkli', 'program_arguments': arguments}


def _linux_kontrol(python, beyin, isaret):
    try:
        satirlar = [line for line in _cron_oku().splitlines() if _cron_isaretli(line, isaret)]
    except hb.HbHatasi as exc:
        return {'durum': 'okunamadi', 'not': str(exc)}
    beklenen = shlex.quote(python) + ' ' + shlex.quote(beyin) + ' hb gunluk'
    ayni = len(satirlar) == 1 and beklenen in satirlar[0]
    return {'durum': 'eslesti' if ayni else 'farkli', 'satirlar': satirlar}


# Eski (vault anahtarsiz) adla kaydedilmis gorev: yalniz komut satirinda BU vault'un beyin.py yolu geciyorsa
# kaldirilir. Okunamayan ya da baska bir vault'a ait gorevlere dokunulmaz, yalniz raporlanir.

def _eski_windows(beyin):
    if not hb.zamanlayici_sorgula('schtasks', SCHTASKS_AD)['bulundu']:
        return None
    okunan = _schtasks_eylemi(SCHTASKS_AD)
    if okunan is None:
        return {'ad': SCHTASKS_AD, 'durum': 'dokunulmadi', 'not': 'komutu okunamadi; bu vault\'a ait oldugu dogrulanamadi'}
    if os.path.normcase('"' + beyin + '"') not in os.path.normcase(okunan[1]):
        return {'ad': SCHTASKS_AD, 'durum': 'dokunulmadi', 'not': 'baska bir vault\'a ait', 'arguments': okunan[1]}
    _calistir(['schtasks', '/Delete', '/TN', SCHTASKS_AD, '/F'])
    return {'ad': SCHTASKS_AD, 'durum': 'kaldirildi'}


def _eski_macos(beyin, hedef):
    path = launchd_plist_yolu(LAUNCHD_ETIKET)
    yuklu = hb.zamanlayici_sorgula('launchd', LAUNCHD_ETIKET)['bulundu']
    if not yuklu and not path.exists():
        return None
    try:
        arguments = plistlib.loads(path.read_bytes()).get('ProgramArguments') or []
    except (OSError, ValueError, plistlib.InvalidFileException, AttributeError):
        return {'ad': LAUNCHD_ETIKET, 'durum': 'dokunulmadi', 'not': 'plist okunamadi; bu vault\'a ait oldugu dogrulanamadi'}
    if beyin not in arguments:
        return {'ad': LAUNCHD_ETIKET, 'durum': 'dokunulmadi', 'not': 'baska bir vault\'a ait'}
    if yuklu:
        _calistir(['launchctl', 'bootout', hedef + '/' + LAUNCHD_ETIKET], tolere=True)
    path.unlink()
    return {'ad': LAUNCHD_ETIKET, 'durum': 'kaldirildi'}


def _isletim():
    return sys.platform


def _platform():
    name = _isletim()
    if name == 'win32':
        return 'windows', 'schtasks'
    if name == 'darwin':
        return 'macos', 'launchd'
    if name.startswith('linux'):
        return 'linux', 'cron'
    raise hb.HbHatasi('desteklenmeyen isletim sistemi: ' + name)


def _plan(platform_name, python, beyin, saat, kaldir, ad):
    plan = {}
    if platform_name == 'windows':
        komutlar = windows_komutlari(python, beyin, saat, ad, kaldir)
        plan['komutlar'] = komutlar
        plan['komut_satirlari'] = [windows_komut_satirlari(k) for k in komutlar]
        if not kaldir:
            plan['tr'] = windows_tr(python, beyin)
        plan['eski_ad'] = SCHTASKS_AD
    elif platform_name == 'macos':
        hedef = 'gui/%s' % ('<uid>' if not hasattr(os, 'getuid') else _uid())
        plan['plist_yolu'] = str(launchd_plist_yolu(ad))
        if kaldir:
            plan['komutlar'] = [['launchctl', 'bootout', hedef + '/' + ad]]
        else:
            plan['plist'] = launchd_plist(python, beyin, saat, ad).decode('utf-8')
            plan['komutlar'] = [['launchctl', 'bootout', hedef + '/' + ad],
                                ['launchctl', 'bootstrap', hedef, str(launchd_plist_yolu(ad))]]
        plan['eski_ad'] = LAUNCHD_ETIKET
    else:
        plan['komutlar'] = [['crontab', '-l'], ['crontab', '-']]
        if not kaldir:
            plan['crontab_satiri'] = cron_satiri(python, beyin, saat, ad)
        plan['isaret'] = '# ' + ad
        plan['eski_ad'] = CRON_ISARETI
    plan['not_eski'] = ('eski (vault anahtarsiz) adla kayitli gorev yalniz bu vault\'un beyin.py yolunu iceriyorsa '
                        '--uygula ile kaldirilir; digerlerine dokunulmaz')
    return plan


def _uygula_windows(python, beyin, saat, kaldir, ad):
    if kaldir:
        if hb.zamanlayici_sorgula('schtasks', ad)['bulundu']:
            _calistir(windows_komutlari(python, beyin, saat, ad, True)[0])
            out = {'degisiklik': True}
        else:
            out = {'degisiklik': False, 'not': 'gorev zaten yok'}
    else:
        _calistir(windows_komutlari(python, beyin, saat, ad)[0])
        out = {'degisiklik': True, 'kayit_kontrol': _windows_kontrol(python, beyin, ad)}
    eski = _eski_windows(beyin)
    if eski:
        out['eski_gorev'] = eski
        out['degisiklik'] = out['degisiklik'] or eski['durum'] == 'kaldirildi'
    return out


def _uygula_macos(python, beyin, saat, kaldir, ad):
    path = launchd_plist_yolu(ad)
    hedef = 'gui/%d' % _uid()
    if kaldir:
        yuklu = hb.zamanlayici_sorgula('launchd', ad)['bulundu']
        var = path.exists()
        if yuklu:
            _calistir(['launchctl', 'bootout', hedef + '/' + ad])
        if var:
            path.unlink()
        out = {'degisiklik': True} if (yuklu or var) else {'degisiklik': False, 'not': 'gorev zaten yok'}
    else:
        launchd_log_yolu(ad).parent.mkdir(parents=True, exist_ok=True)  # launchd klasoru kendisi acmaz
        hb._atomik(path, launchd_plist(python, beyin, saat, ad))
        _calistir(['launchctl', 'bootout', hedef + '/' + ad], tolere=True)  # yuklu degilse hata normal
        _calistir(['launchctl', 'bootstrap', hedef, str(path)])
        out = {'degisiklik': True, 'plist_yolu': str(path), 'kayit_kontrol': _macos_kontrol(python, beyin, path)}
    eski = _eski_macos(beyin, hedef)
    if eski:
        out['eski_gorev'] = eski
        out['degisiklik'] = out['degisiklik'] or eski['durum'] == 'kaldirildi'
    return out


def _uygula_linux(python, beyin, saat, kaldir, ad):
    mevcut = _cron_oku().splitlines()
    satirlar, eski_kalan, eski_silinen = [], 0, 0
    for line in mevcut:
        if _cron_isaretli(line, ad):
            continue
        if _cron_isaretli(line, CRON_ISARETI):  # eski isaret: yalniz bu vault'un satiri silinir
            if shlex.quote(beyin) in line:
                eski_silinen += 1
                continue
            eski_kalan += 1
        satirlar.append(line)
    if not kaldir:
        satirlar.append(cron_satiri(python, beyin, saat, ad))
    if satirlar == mevcut:
        out = {'degisiklik': False, 'not': 'gorev zaten yok' if kaldir else 'crontab zaten guncel'}
    else:
        _calistir(['crontab', '-'], input_text='\n'.join(satirlar) + ('\n' if satirlar else ''))
        out = {'degisiklik': True}
    if not kaldir:
        out['kayit_kontrol'] = _linux_kontrol(python, beyin, ad)
    if eski_silinen or eski_kalan:
        out['eski_gorev'] = {'ad': CRON_ISARETI, 'durum': 'kaldirildi' if eski_silinen else 'dokunulmadi',
                             'silinen': eski_silinen, 'dokunulmayan': eski_kalan}
    return out


UYGULAYICILAR = {'windows': _uygula_windows, 'macos': _uygula_macos, 'linux': _uygula_linux}


def _otomasyon_ns(**values):
    base = dict(hb_eylem='ekle', id=OTOMASYON_ID, baslik=None, amac=None, calisma_alani=None, yetki=[], siklik=None,
                zamanlayici_tur=None, zamanlayici_ad=None, dis_sistem=None, fayda=None, yetki_onayi_kim=None,
                yetki_onayi_kapsam=None, yetki_onayi_kaldir=False, durum=None, proje=None, firma=None, etiket=[],
                aktif_et=False, hepsi=False)
    base.update(values)
    return argparse.Namespace(**base)


def _otomasyon_kaydi(baglam, tur, ad, saat):
    """gunluk-bakim kaydi yoksa olusturur (varsa zamanlayici/siklik farkini gunceller) ve dogrula --aktif-et."""
    siklik = 'gunluk %02d:%02d' % saat
    record = next((r for r in hb.kayitlar(baglam.vault, 'otomasyonlar', 'automation') if r.get('id') == OTOMASYON_ID), None)
    eylem = 'var'
    if record is None:
        hb.otomasyon(baglam, _otomasyon_ns(
            baslik='Gunluk bakim', amac='Gunluk bakim: doktor ozeti, otomasyon dogrulama, yerel yedek, senkron durumu',
            calisma_alani='yerel vault ve vault disi HamzaBeyin klasoru', yetki=['vault-okuma', 'yerel-yedek'],
            siklik=siklik, zamanlayici_tur=tur, zamanlayici_ad=ad, dis_sistem='hayir',
            fayda='Sorunlar ve yedek her gun kendiliginden kontrol edilir'))
        eylem = 'olusturuldu'
    elif (record.get('zamanlayici') or {}) != {'tur': tur, 'ad': ad} or record.get('siklik') != siklik:
        hb.otomasyon(baglam, _otomasyon_ns(hb_eylem='guncelle', siklik=siklik, zamanlayici_tur=tur, zamanlayici_ad=ad))
        eylem = 'guncellendi'
    record = hb._bul(baglam.vault, 'automation', OTOMASYON_ID)
    dogrulama = hb._otomasyon_dogrula(baglam, record, True)
    return {'eylem': eylem, 'id': OTOMASYON_ID, 'dogrulama': dogrulama}


def zamanla(baglam, saat=None, kaldir=False, uygula=False, python=None):
    if kaldir and saat:
        raise hb.HbHatasi('--saat ve --kaldir birlikte kullanilmaz')
    platform_name, tur = _platform()
    ad = zamanlayici_adlari(baglam.vault)[tur]
    saat_degeri = _saat(saat)
    python = _yol_kontrol(Path(python).expanduser() if python else Path(sys.executable), 'Python yolu')
    beyin_path = baglam.vault / 'beyin.py'
    beyin = _yol_kontrol(beyin_path, 'beyin.py yolu')
    result = {'status': 'plan' if not uygula else 'ok', 'eylem': 'kaldir' if kaldir else 'kaydet',
              'platform': platform_name, 'zamanlayici': {'tur': tur, 'ad': ad},
              'vault_anahtari': vault_anahtari(baglam.vault),
              'saat': None if kaldir else '%02d:%02d' % saat_degeri, 'python': python, 'beyin': beyin}
    result.update(_plan(platform_name, python, beyin, saat_degeri, kaldir, ad))
    uyarilar = []
    if not beyin_path.is_file():
        uyarilar.append('vault icinde beyin.py yok: kurulu bir vault degil')
    if not Path(python).is_file():
        uyarilar.append('Python yolu bulunamadi: ' + python)
    if not uygula:
        result['not'] = 'Yalniz plan: hicbir sey kaydedilmedi. Uygulamak icin --uygula ekle (komutlar kabuksuz calisir).'
        result['uyarilar'] = uyarilar
        return result, 0
    if not kaldir and uyarilar:
        raise hb.HbHatasi('; '.join(uyarilar))
    result['zamanlayici_sonucu'] = UYGULAYICILAR[platform_name](python, beyin, saat_degeri, kaldir, ad)
    code = 0
    kontrol = result['zamanlayici_sonucu'].get('kayit_kontrol')
    if kontrol and kontrol['durum'] == 'farkli':
        result['status'] = 'uyari'
        result['not'] = 'kaydedilen gorev komutu beklenenden farkli; otomasyon aktif edilmedi'
        return result, 1
    try:
        if kaldir:
            record = next((r for r in hb.kayitlar(baglam.vault, 'otomasyonlar', 'automation')
                           if r.get('id') == OTOMASYON_ID), None)
            result['otomasyon'] = ({'eylem': 'dogrulandi', 'dogrulama': hb._otomasyon_dogrula(baglam, record, False)}
                                   if record else {'eylem': 'yok'})
        else:
            result['otomasyon'] = _otomasyon_kaydi(baglam, tur, ad, saat_degeri)
            if result['otomasyon']['dogrulama'].get('durum') != 'aktif':
                result['status'] = 'uyari'
                code = 1
    except Exception as exc:
        result['status'] = 'uyari'
        result['otomasyon_hatasi'] = type(exc).__name__ + ': ' + str(exc)[:500]
        code = 1
    return result, code
