#!/usr/bin/env python3
"""HamzaBeyin kontrol merkezi: a plugin for the local panel (`beyin.py web ac`).

The panel imports this module optionally and merges GET_ROUTES and POST_ROUTES under
/api/merkez/ and STATIC (/merkez.js, /merkez.css); every route therefore runs behind the panel's
own Host/Origin, session, CSRF, read-only and runtime-change checks. This module never imports
the panel (the dependency runs one way only). The Markdown vault stays the only source of truth
and Obsidian the primary editor: the few writes here (add or supersede a decision, add or update
an idea, record an automation run) run the `hb` command itself, and every change carries the
sha256 of the file the page showed, so an edit made meanwhile is a 409, never overwritten.

Every read goes through the core index and MemoryStore's own gates (visibility, trust,
sensitive folders, exclusions, source freshness), exactly as the core panel reads. On top of
that the firm registry (.hamzabeyin.json, MIMARI 3.1) decides each record's firm:

* Aggregate lists are an explicit owner action in this local panel, so they include every firm
  (all_firms) but label each item with its firm, strict firms with a lock.
* The per-firm and per-project views pass that firm's scope and keep only that firm's records:
  a project of firm A never lists a record of firm B.
* A registry that cannot be read is fail-closed: every record that carries a firm marker
  (a `firma` field or a path under firmalar/) is withheld and the health card says why.

The registry API (beyin_v3_kapsam) is imported lazily; without it a small reader that follows
MIMARI 3.2 stands in, so the panel degrades instead of failing.
"""
import hashlib
import importlib
import inspect
import json
import os
from pathlib import Path
import re
import time
import unicodedata
import urllib.parse

import beyin_v3_merkez_ui as ui

REGISTRY = '.hamzabeyin.json'
MAX_ITEMS = 300
MAX_TEXT = 6000
RECENT = 12
OPEN_TASK = ('inbox', 'active', 'waiting', 'blocked')
FAILED = ('hata', 'basarisiz', 'başarısız', 'failed', 'error', 'fail')
SYNC_FOLDERS = ('onedrive', 'dropbox', 'icloud', 'icloud drive', 'iclouddrive', 'mobile documents',
                'google drive', 'googledrive', 'my drive', 'box', 'box sync', 'pcloud', 'pclouddrive', 'mega',
                'megasync', 'nextcloud', 'owncloud', 'synologydrive', 'synology drive', 'syncthing')
# Index kinds, upstream English names and the Turkish aliases a hand-written note may use.
KIND = {'firma': 'firma', 'company': 'firma', 'proje': 'proje', 'project': 'proje',
        'decision': 'karar', 'karar': 'karar', 'idea': 'fikir', 'fikir': 'fikir',
        'research': 'arastirma', 'arastirma': 'arastirma', 'automation': 'otomasyon', 'otomasyon': 'otomasyon',
        'task': 'gorev'}
CARD = re.compile(r'^## (\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}) · (.+?) · ([A-Za-z0-9_-]{4,})\s*$')


class MerkezHatasi(Exception):
    """A request the panel answers with this status and Turkish message (400-499)."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


# --- small helpers -------------------------------------------------------------
def _metin(value, limit=300):
    if value is None:
        return None
    if isinstance(value, bool):
        return 'evet' if value else 'hayır'
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        text = unicodedata.normalize('NFC', ' '.join(value.split()))
    else:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text[:limit] if text else None


def _ilk(record, *names):
    for name in names:
        value = record.get(name)
        if value not in (None, '', [], {}):
            return value
    return None


def _baslik(record):
    title = record.get('title') or record.get('ad')
    if isinstance(title, str) and title.strip():
        return _metin(title, 200)
    for line in str(record.get('text') or '').splitlines():
        line = line.strip().lstrip('#').strip()
        if line:
            return line[:200]
    return Path(str(record.get('source') or '')).stem[:200] or record.get('id')


def _tur(record):
    return KIND.get(str(record.get('kind') or '').casefold())


def _sayi(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _parametre(query, name, limit=80):
    values = query.get(name) if isinstance(query, dict) else None
    value = values[0] if isinstance(values, list) and values else ''
    return unicodedata.normalize('NFC', str(value).strip())[:limit]


def _obsidian(vault, source):
    if not isinstance(source, str) or not source:
        return None
    path = source[:-3] if source.casefold().endswith('.md') else source
    return ('obsidian://open?vault=' + urllib.parse.quote(vault.name, safe='') +
            '&file=' + urllib.parse.quote(path, safe=''))


def _yol(value):
    return str(value or '').replace('\\', '/').strip('/')


def _firma_klasoru(source):
    """firmalar/<id>/... is a firm marker whatever the registry says (MIMARI 3.4)."""
    parts = _yol(source).split('/')
    return parts[1] if len(parts) > 2 and parts[0].casefold() == 'firmalar' and parts[1] else None


def _iso(seconds):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(seconds))


def senkron_klasoru(path):
    """The sync-service folder a path lies in (OneDrive, Dropbox, iCloud...), or None."""
    path = Path(path)
    for name in ('OneDrive', 'OneDriveConsumer', 'OneDriveCommercial'):
        root = os.environ.get(name)
        if root:
            try:
                path.resolve().relative_to(Path(root).resolve())
                return 'OneDrive'
            except (ValueError, OSError):
                pass
    for part in path.parts:
        folded = part.casefold()
        for marker in SYNC_FOLDERS:
            if folded == marker or folded.startswith(marker + ' - ') or (len(marker) > 4 and folded.startswith(marker)):
                return part
    try:  # Syncthing marks every shared folder with .stfolder
        for parent in [path, *path.parents]:
            if (parent / '.stfolder').exists():
                return 'Syncthing (' + parent.name + ')'
    except OSError:
        pass
    return None


# --- firm registry ---------------------------------------------------------------
def _gate_module():
    try:  # a dynamic import: the module is written alongside and may be absent in a checkout
        return importlib.import_module('beyin_v3_kapsam')
    except Exception:
        return None


def _yedek_yukle(vault):
    path = Path(vault) / REGISTRY
    if not path.is_file():
        return {'schema': 1, 'firmalar': {}}
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('firmalar', {}), dict):
        raise ValueError('kayıt defteri bir nesne olmalı')
    for ident, info in data.get('firmalar', {}).items():
        if not isinstance(ident, str) or not isinstance(info, dict):
            raise ValueError('firma kaydı geçersiz')
    return data


class Kapsam:
    """Registry access with the gate module when present, MIMARI 3.2 rules otherwise."""

    def __init__(self, vault):
        self.vault = Path(vault)
        self.module = _gate_module()
        self.reg = None
        present = (self.vault / REGISTRY).is_file()
        self.durum = 'gecerli' if present else 'yok'
        try:
            reg = self.module.load_registry(self.vault) if self.module else _yedek_yukle(self.vault)
        except Exception:  # KapsamHatasi, a JSON or schema error: fail closed
            reg = None if present else {'schema': 1, 'firmalar': {}}
        self.reg = reg if isinstance(reg, dict) else None
        if self.reg is None:
            self.durum = 'gecersiz'
        raw = (self.reg or {}).get('firmalar') or {}
        self.firmalar = {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, dict)} \
            if isinstance(raw, dict) else {}

    @property
    def gecerli(self):
        return self.reg is not None

    def firma(self, record):
        """The record's firm id or None; raises when the gate cannot decide (the caller withholds it)."""
        if self.reg is None:
            if (isinstance(record.get('firma'), str) and record['firma'].strip()) or _firma_klasoru(record.get('source')):
                raise LookupError('kayıt defteri geçersiz')
            return None
        if self.module:
            firm = self.module.firm_of_record(self.reg, record)
        else:
            firm = record.get('firma') if isinstance(record.get('firma'), str) and record['firma'].strip() else None
            firm = firm.strip() if firm else None
            if firm is None and isinstance(record.get('project'), str) and record['project']:
                firm = self.proje_firmasi(record['project'])
            if firm is None:
                source = _yol(record.get('source'))
                for ident, info in self.firmalar.items():
                    for folder in info.get('klasorler') or []:
                        folder = _yol(folder)
                        if folder and (source == folder or source.startswith(folder + '/')):
                            firm = ident
                            break
                    if firm:
                        break
        if firm is not None and not isinstance(firm, str):
            raise LookupError('firma kimliği geçersiz')
        return firm or _firma_klasoru(record.get('source'))

    def proje_firmasi(self, project):
        if self.reg is None or not isinstance(project, str) or not project:
            return None
        if self.module:
            firm = self.module.firm_of_project(self.reg, project)
            return firm if isinstance(firm, str) and firm else None
        for ident, info in self.firmalar.items():
            if project in (info.get('projeler') or []):
                return ident
        return None

    def etiket_firmasi(self, label):
        """Firm of a Last-Session card label, as the gate reads it (a project id or '<project>-...')."""
        if self.reg is None:
            return None
        if self.module and hasattr(self.module, 'firm_of_label'):
            firm = self.module.firm_of_label(self.reg, label)
            return firm if isinstance(firm, str) and firm else None
        return self.proje_firmasi(label)

    def kati(self, firm):
        if not firm:
            return False
        if self.module and self.reg is not None:
            try:
                return bool(self.module.is_strict(self.reg, firm))
            except Exception:
                return True
        info = self.firmalar.get(firm)
        return True if info is None else info.get('izolasyon', 'kati') != 'acik'  # unknown firm: strict

    def ad(self, firm):
        info = self.firmalar.get(firm) if firm else None
        return _metin(info.get('ad'), 120) if info and info.get('ad') else firm


def _gate_kwargs(store, firm):
    """Scope arguments the engine's gate accepts: this firm's scope, else the explicit all-firms view."""
    try:
        params = inspect.signature(store._eligible).parameters
    except (TypeError, ValueError):
        return {}
    if firm:
        for name in ('firma', 'firm'):
            if name in params:
                return {name: firm}
    for name in ('all_firms', 'tum_firmalar'):
        if name in params:
            return {name: True}
    return {}


class Baglam:
    """One request's view of the index: eligible records, each with its firm."""

    def __init__(self, core, firm=None):
        self.core = core
        self.kapsam = Kapsam(core.vault)
        store = core.store()
        records = store._records()
        self.toplam = len(records)
        self.tum = records  # every index row, gates not applied: only a write's revision check reads it
        self.superseded = store._superseded_ids(records)
        eligible, self.eski = store._eligible('internal', records=records, **_gate_kwargs(store, firm))
        self.hepsi, self.firma_of, self.gizlenen = [], {}, 0
        for record in eligible:
            try:
                self.firma_of[record['id']] = self.kapsam.firma(record)
            except Exception:  # undecidable firm: never shown
                self.gizlenen += 1
                continue
            self.hepsi.append(record)
        self.kayitlar = [r for r in self.hepsi if r['id'] not in self.superseded]

    def firma_param(self, query, name='firma'):
        firm = _parametre(query, name)
        if not firm:
            return None
        if not self.kapsam.gecerli:
            raise MerkezHatasi(400, 'Kayıt defteri (.hamzabeyin.json) okunamadığı için firma süzgeci kullanılamıyor')
        if firm not in self.kapsam.firmalar:
            raise MerkezHatasi(400, 'Bilinmeyen firma')
        return firm

    def secili(self, firm=None, kind=None, records=None):
        out = []
        for record in self.kayitlar if records is None else records:
            if kind and _tur(record) != kind:
                continue
            if firm and self.firma_of.get(record['id']) != firm:
                continue
            out.append(record)
        return out

    def oge(self, record):
        firm = self.firma_of.get(record['id'])
        return {'id': record['id'], 'baslik': _baslik(record), 'tur': _tur(record) or _metin(record.get('kind'), 40),
                'durum': _metin(_ilk(record, 'durum', 'status'), 40), 'proje': _metin(record.get('project'), 80),
                'firma': firm, 'firma_ad': self.kapsam.ad(firm), 'kati': self.kapsam.kati(firm),
                'kaynak': record.get('source'), 'obsidian': _obsidian(self.core.vault, record.get('source')),
                'tarih': _metin(_ilk(record, 'tarih', 'updated_at', 'created_at', 'created', 'modified'), 40),
                # the revision a change request carries back (a 409 when the file changed meanwhile)
                'sha256': record.get('source_sha256') if isinstance(record.get('source_sha256'), str) else None}

    def projeler(self, firm=None):
        """Registry projects, proje notes and projects named by open work, each with its firm."""
        found = {}

        def add(name, origin, firm_hint=None):
            if not isinstance(name, str) or not name.strip():
                return
            name = name.strip()[:80]
            entry = found.setdefault(name, {'id': name, 'firma': None, 'kaynak_turu': origin, 'not': None})
            entry['firma'] = entry['firma'] or self.kapsam.proje_firmasi(name) or firm_hint
        for ident, info in self.kapsam.firmalar.items():
            for name in info.get('projeler') or []:
                add(name, 'kayit-defteri', ident)
        for record in self.kayitlar:
            kind = _tur(record)
            if kind == 'proje':
                name = str(record.get('project') or record.get('id')).strip()[:80]
                add(name, 'not', self.firma_of.get(record['id']))
                if name in found:
                    found[name]['not'] = record
            elif kind in ('gorev', 'karar', 'fikir', 'arastirma', 'otomasyon') and record.get('project'):
                add(record['project'], 'kayit', self.firma_of.get(record['id']))
        out = []
        for name, entry in sorted(found.items(), key=lambda pair: pair[0].casefold()):
            if firm and entry['firma'] != firm:
                continue
            note = entry['not']
            tasks = [r for r in self.kayitlar if _tur(r) == 'gorev' and r.get('project') == name
                     and r.get('status') in OPEN_TASK and self.firma_of.get(r['id']) == entry['firma']]
            out.append({'id': name, 'baslik': _baslik(note) if note else name, 'firma': entry['firma'],
                        'firma_ad': self.kapsam.ad(entry['firma']), 'kati': self.kapsam.kati(entry['firma']),
                        'durum': _metin(_ilk(note, 'durum', 'status'), 40) if note else None,
                        'acik_gorev': len(tasks), 'kaynak_turu': entry['kaynak_turu'],
                        'kaynak': note.get('source') if note else None,
                        'obsidian': _obsidian(self.core.vault, note.get('source')) if note else None})
        return out

    def oturumlar(self, firm=None, project=None, limit=10):
        """Last-Session cards (`## YYYY-MM-DD HH:MM · <etiket> · <id>`), newest first."""
        cards = []
        for record in self.kayitlar:
            if Path(str(record.get('source') or '')).name != 'Last-Session.md':
                continue
            lines = str(record.get('text') or '').splitlines()
            current = None
            for line in lines:
                match = CARD.match(line.strip())
                if match:
                    current = {'zaman': match.group(1), 'etiket': _metin(match.group(2), 80),
                               'oturum': match.group(3)[:12], 'satirlar': [], 'kaynak': record.get('source'),
                               'obsidian': _obsidian(self.core.vault, record.get('source'))}
                    cards.append(current)
                elif line.startswith('# ') or line.startswith('## '):
                    current = None
                elif current is not None:
                    current['satirlar'].append(line)
        out = []
        for card in sorted(cards, key=lambda c: c['zaman'], reverse=True):
            label = card['etiket'] or ''
            card_firm = self.kapsam.etiket_firmasi(label)
            if project is not None and label.casefold() != project.casefold():
                continue
            if firm and card_firm != firm:
                continue
            card['firma'], card['firma_ad'], card['kati'] = card_firm, self.kapsam.ad(card_firm), self.kapsam.kati(card_firm)
            card['ozet'] = '\n'.join(card.pop('satirlar')).strip()[:800]
            out.append(card)
            if len(out) >= limit:
                break
        return out


def _sinirli(items, key=None):
    if key:
        items.sort(key=key)
    return items[:MAX_ITEMS], len(items) > MAX_ITEMS


def _yeni_once(item):
    return (-_zaman_sirasi(item.get('tarih')), str(item.get('baslik') or '').casefold())


def _zaman_sirasi(value):
    digits = re.sub(r'\D', '', str(value or ''))[:14]
    return int(digits.ljust(14, '0')) if digits else 0


# --- kind-specific views -----------------------------------------------------------
def _karar_listesi(b, records):
    decisions = [r for r in b.hepsi if _tur(r) == 'karar']
    by_id = {r['id']: r for r in decisions}
    by_path = {}
    for r in decisions:  # a supersedes value is an id, a vault path or a file name, as upstream resolves it
        source = _yol(r.get('source'))
        stem = (source[:-3] if source.casefold().endswith('.md') else source).casefold()
        by_path[stem] = r['id']
        by_path.setdefault(stem.rsplit('/', 1)[-1], r['id'])
    previous, following = {}, {}
    for r in decisions:
        values = r.get('supersedes') or []
        values = [values] if isinstance(values, str) else values if isinstance(values, list) else []
        for raw in values:
            key = str(raw).strip().strip('[]').strip()
            key = key[:-3] if key.casefold().endswith('.md') else key
            target = key if key in by_id else by_path.get(key.casefold())
            if target and target != r['id']:
                previous.setdefault(r['id'], []).append(target)
                following.setdefault(target, []).append(r['id'])
    wanted = {r['id'] for r in records}
    out = []
    for r in records:
        if r['id'] in b.superseded and not any(s in by_id for s in following.get(r['id'], [])):
            continue  # retired by a record this view cannot show: upstream retires it, so do we
        item = b.oge(r)
        item['onceki'] = [{'id': i, 'baslik': _baslik(by_id[i])} for i in previous.get(r['id'], []) if i in wanted]
        item['sonraki'] = [{'id': i, 'baslik': _baslik(by_id[i])} for i in following.get(r['id'], []) if i in wanted]
        item['degisti'] = bool(following.get(r['id']))
        out.append(item)
    return out


def _fikir(b, r):
    item = b.oge(r)
    item['fikir_turu'] = _metin(_ilk(r, 'tur', 'type'), 40)
    return item


def _arastirma(b, r):
    item = b.oge(r)
    item['konu'] = _metin(r.get('konu'), 200)
    sources = r.get('kaynaklar') or []
    sources = [sources] if isinstance(sources, str) else sources if isinstance(sources, list) else []
    item['kaynaklar'] = [_metin(s, 200) for s in sources[:8] if _metin(s, 200)]
    item['kaynak_sayisi'] = len(sources)
    return item


def _onay_var(value):
    return isinstance(value, dict) and bool(value.get('kim')) and bool(value.get('ne_zaman'))


def _otomasyon(b, r):
    item = b.oge(r)
    state = str(_ilk(r, 'durum', 'status') or 'plan').casefold()
    external = r.get('dis_sistem') is True or str(r.get('dis_sistem')).casefold() in ('true', 'evet')
    approved = _onay_var(r.get('yetki_onayi'))
    scheduler = _metin(r.get('zamanlayici'), 200)
    failures = _sayi(r.get('hata_sayisi'))
    result = _metin(r.get('son_sonuc'), 120)
    if state == 'aktif' and external and not approved:
        sinif = 'onaysiz'
    elif state == 'aktif' and scheduler:
        sinif = 'dogrulanmis'
    elif state == 'aktif':
        sinif = 'dogrulanmamis'
    elif state in ('duraklatildi', 'durduruldu', 'paused'):
        sinif = 'duraklatildi'
    else:
        sinif = 'plan'
    item.update({'amac': _metin(r.get('amac'), 300), 'siklik': _metin(r.get('siklik'), 80),
                 'calisma_alani': _metin(r.get('calisma_alani'), 200), 'zamanlayici': scheduler,
                 'son_calisma': _metin(r.get('son_calisma'), 40), 'son_sonuc': result, 'hata_sayisi': failures,
                 'dis_sistem': external, 'onay': approved,
                 'onay_kim': _metin(r.get('yetki_onayi', {}).get('kim'), 80) if approved else None,
                 'fayda': _metin(r.get('fayda'), 200), 'sinif': sinif,
                 'hatali': failures > 0 or (result or '').casefold() in FAILED})
    return item


def _otomasyon_sayim(items):
    counts = {'plan': 0, 'dogrulanmis': 0, 'dogrulanmamis': 0, 'onaysiz': 0, 'duraklatildi': 0, 'hatali': 0}
    for item in items:
        counts[item['sinif']] += 1
        counts['hatali'] += 1 if item['hatali'] else 0
    return counts


def _sayim(items, field):
    counts = {}
    for item in items:
        key = item.get(field) or 'belirsiz'
        counts[key] = counts.get(key, 0) + 1
    return counts


# --- system health --------------------------------------------------------------
def _saglik(b):
    core = b.core
    # The full doctor command runs the update check and every hook probe (seconds, sometimes more than
    # the page timeout). The page loads it separately from the upstream /api/doktor route.
    doctor = {'ertelendi': True, 'kaynak': '/api/doktor'}
    index = core.state / 'memory.sqlite3'
    try:
        updated = _iso(index.stat().st_mtime)
    except OSError:
        updated = None
    folder = senkron_klasoru(core.state)
    registry = {'durum': b.kapsam.durum, 'modul': 'beyin_v3_kapsam' if b.kapsam.module else 'yedek okuyucu',
                'firma': len(b.kapsam.firmalar), 'gizlenen': b.gizlenen}
    registry['mesaj'] = {'gecerli': 'Kayıt defteri geçerli.',
                         'yok': 'Kayıt defteri yok; firma ayrımı uygulanmıyor (beyin.py hb firma ekle).',
                         'gecersiz': 'Kayıt defteri okunamadı: firma işaretli kayıtlar gizlendi. Dosyayı düzeltin.'}[b.kapsam.durum]
    return {'doktor': doctor,
            'dizin': {'kayit': b.toplam, 'eski': b.eski, 'guncelleme': updated},
            'cihaz': {'uyari': folder is not None, 'klasor': folder,
                      'mesaj': ('State klasörü bir senkron klasöründe (' + folder + '); SQLite ve state her cihazda '
                                'yerel olmalı.') if folder else 'State klasörü bu cihaza yerel.'},
            'kayit_defteri': registry}


def _makbuzlar(b, firm, limit=5):
    try:  # the firm view passes its scope; the aggregate view is the owner's explicit all-firms view
        try:
            receipts = b.core.receipts(firma=firm, all_firms=not firm).get('makbuzlar') or []
        except TypeError:  # an older panel without the firm gate
            receipts = b.core.receipts().get('makbuzlar') or []
    except Exception:
        return []
    by_source = {r.get('source'): b.firma_of.get(r['id']) for r in b.hepsi}
    out = []
    for receipt in receipts:
        firms = set()
        for ref in receipt.get('kaynaklar') or []:
            ref = str(ref)
            if ref in by_source:
                firms.add(by_source[ref])
                continue
            try:
                firms.add(b.kapsam.firma({'source': ref}))
            except Exception:
                firms.add('?')
        if '?' in firms or (firm and firm not in firms):
            continue
        firms.discard(None)
        out.append(dict(receipt, firmalar=[{'id': f, 'ad': b.kapsam.ad(f), 'kati': b.kapsam.kati(f)}
                                           for f in sorted(firms)]))
        if len(out) >= limit:
            break
    return out


# --- routes ---------------------------------------------------------------------
def ozet(core, query):
    b = Baglam(core)
    firm = b.firma_param(query)
    records = b.secili(firm)
    kinds = {}
    for record in records:
        kinds.setdefault(_tur(record), []).append(record)
    open_tasks = [r for r in kinds.get('gorev', []) if r.get('status') in OPEN_TASK]
    active = [r for r in kinds.get('karar', []) if str(_ilk(r, 'status', 'durum') or '').casefold() == 'aktif']
    ideas = [_fikir(b, r) for r in kinds.get('fikir', [])]
    automations = [_otomasyon(b, r) for r in kinds.get('otomasyon', [])]
    recent = [b.oge(r) for r in records if _tur(r) in ('gorev', 'karar', 'fikir', 'arastirma', 'otomasyon', 'proje', 'firma')]
    recent.sort(key=_yeni_once)
    return {'firma': firm, 'firma_ad': b.kapsam.ad(firm), 'kati': b.kapsam.kati(firm),
            'sayilar': {'firma': 1 if firm else len(b.kapsam.firmalar), 'proje': len(b.projeler(firm)),
                        'acik_gorev': len(open_tasks), 'aktif_karar': len(active),
                        'arastirma': len(kinds.get('arastirma', [])), 'fikir': len(ideas),
                        'fikir_durum': _sayim(ideas, 'durum'), 'otomasyon': _otomasyon_sayim(automations)},
            'son_etkinlik': recent[:RECENT], 'son_oturumlar': b.oturumlar(firm, limit=5),
            'son_makbuzlar': _makbuzlar(b, firm), 'saglik': _saglik(b)}


def firmalar(core, query):
    b = Baglam(core)
    projects = b.projeler()
    firms = []
    for ident, info in sorted(b.kapsam.firmalar.items(), key=lambda pair: str(pair[1].get('ad') or pair[0]).casefold()):
        own = [p for p in projects if p['firma'] == ident]
        firms.append({'id': ident, 'ad': b.kapsam.ad(ident), 'tur': _metin(info.get('tur'), 60),
                      'izolasyon': _metin(info.get('izolasyon') or 'kati', 20), 'kati': b.kapsam.kati(ident),
                      'proje_sayisi': len(own), 'acik_gorev': sum(p['acik_gorev'] for p in own)})
    return {'firmalar': firms, 'projeler': projects, 'kayit_defteri': b.kapsam.durum,
            'firmasiz': [p for p in projects if not p['firma']]}


def _genel_bakis(b, record):
    if not record:
        return None
    text = str(record.get('text') or '')
    return {'metin': text[:MAX_TEXT], 'kisaltildi': len(text) > MAX_TEXT, 'kaynak': record.get('source'),
            'obsidian': _obsidian(b.core.vault, record.get('source'))}


def firma(core, query):
    ident = _parametre(query, 'id')
    probe = Baglam(core)
    if not probe.kapsam.gecerli:
        raise MerkezHatasi(400, 'Kayıt defteri (.hamzabeyin.json) okunamadı')
    if ident not in probe.kapsam.firmalar:
        raise MerkezHatasi(404, 'Firma bulunamadı')
    b = Baglam(core, ident)  # this firm's scope
    info = b.kapsam.firmalar[ident]
    records = b.secili(ident)
    overview = next((r for r in records if _tur(r) == 'firma'), None)
    open_tasks = [b.oge(r) for r in records if _tur(r) == 'gorev' and r.get('status') in OPEN_TASK]
    return {'id': ident, 'ad': b.kapsam.ad(ident), 'tur': _metin(info.get('tur'), 60),
            'izolasyon': _metin(info.get('izolasyon') or 'kati', 20), 'kati': b.kapsam.kati(ident),
            'klasorler': [_metin(k, 200) for k in (info.get('klasorler') or [])[:20]],
            'genel_bakis': _genel_bakis(b, overview), 'projeler': b.projeler(ident),
            'acik_gorevler': sorted(open_tasks, key=_yeni_once)[:50],
            'kararlar': sorted(_karar_listesi(b, b.secili(ident, 'karar', records=b.hepsi)), key=_yeni_once)[:20],
            'fikirler': [_fikir(b, r) for r in b.secili(ident, 'fikir')][:20],
            'arastirmalar': [_arastirma(b, r) for r in b.secili(ident, 'arastirma')][:20],
            'otomasyonlar': [_otomasyon(b, r) for r in b.secili(ident, 'otomasyon')][:20],
            'son_oturumlar': b.oturumlar(ident, limit=5)}


def proje(core, query):
    ident = _parametre(query, 'id')
    probe = Baglam(core)
    known = {p['id']: p for p in probe.projeler()}
    if not ident or ident not in known:
        raise MerkezHatasi(404, 'Proje bulunamadı')
    firm = known[ident]['firma']
    b = Baglam(core, firm) if firm else probe  # the project's firm scope
    # Only this project's records of this project's firm: another firm's note never appears here.
    mine = [r for r in b.kayitlar if (r.get('project') == ident or (_tur(r) == 'proje' and r.get('id') == ident))
            and b.firma_of.get(r['id']) == firm]
    overview = next((r for r in mine if _tur(r) == 'proje'), None)
    tasks = [b.oge(r) for r in mine if _tur(r) == 'gorev' and r.get('status') in OPEN_TASK]
    decisions = [r for r in b.hepsi if _tur(r) == 'karar' and r.get('project') == ident and b.firma_of.get(r['id']) == firm]
    return {'id': ident, 'baslik': known[ident]['baslik'], 'firma': firm, 'firma_ad': b.kapsam.ad(firm),
            'kati': b.kapsam.kati(firm), 'durum': known[ident]['durum'],
            'genel_bakis': _genel_bakis(b, overview), 'acik_gorevler': sorted(tasks, key=_yeni_once),
            'kararlar': sorted(_karar_listesi(b, decisions), key=_yeni_once),
            'arastirmalar': sorted((_arastirma(b, r) for r in mine if _tur(r) == 'arastirma'), key=_yeni_once),
            'fikirler': sorted((_fikir(b, r) for r in mine if _tur(r) == 'fikir'), key=_yeni_once),
            'otomasyonlar': [_otomasyon(b, r) for r in mine if _tur(r) == 'otomasyon'],
            'son_oturumlar': b.oturumlar(project=ident, limit=8)}


def kararlar(core, query):
    b = Baglam(core)
    firm = b.firma_param(query)
    state = _parametre(query, 'durum', 20).casefold()
    project = _parametre(query, 'proje')
    records = [r for r in b.secili(firm, 'karar', records=b.hepsi) if not project or r.get('project') == project]
    items = _karar_listesi(b, records)
    counts = _sayim(items, 'durum')
    if state:
        items = [i for i in items if (i['durum'] or '').casefold() == state]
    items, cut = _sinirli(items, _yeni_once)
    return {'kararlar': items, 'durumlar': counts, 'kisaltildi': cut, 'firma': firm}


def fikirler(core, query):
    b = Baglam(core)
    firm = b.firma_param(query)
    items = [_fikir(b, r) for r in b.secili(firm, 'fikir')]
    counts, types = _sayim(items, 'durum'), _sayim(items, 'fikir_turu')
    items, cut = _sinirli(items, _yeni_once)
    return {'fikirler': items, 'durumlar': counts, 'turler': types, 'kisaltildi': cut, 'firma': firm}


def arastirmalar(core, query):
    b = Baglam(core)
    firm = b.firma_param(query)
    items, cut = _sinirli([_arastirma(b, r) for r in b.secili(firm, 'arastirma')], _yeni_once)
    return {'arastirmalar': items, 'kisaltildi': cut, 'firma': firm}


def otomasyonlar(core, query):
    b = Baglam(core)
    firm = b.firma_param(query)
    items = [_otomasyon(b, r) for r in b.secili(firm, 'otomasyon')]
    counts = _otomasyon_sayim(items)
    items, cut = _sinirli(items, lambda i: (i['sinif'] != 'dogrulanmis', not i['hatali'], str(i['baslik']).casefold()))
    return {'otomasyonlar': items, 'sayilar': counts, 'kisaltildi': cut, 'firma': firm}


def kayit(core, query):
    """One record's text for the preview: the lists' own rules (all firms, decision history)."""
    ident = _parametre(query, 'id', 200)
    b = Baglam(core)
    record = next((r for r in b.hepsi if r['id'] == ident), None) if ident else None
    if record is not None and record['id'] in b.superseded:
        history = _karar_listesi(b, [record]) if _tur(record) == 'karar' else []
        record = record if history else None
    if record is None:
        raise MerkezHatasi(404, 'Kayıt bulunamadı ya da bu görünümde gösterilmiyor')
    text = str(record.get('text') or '')
    return dict(b.oge(record), metin=text[:MAX_TEXT * 3], kisaltildi=len(text) > MAX_TEXT * 3)


# --- writes ---------------------------------------------------------------------
# Every write runs the `hb` command itself (the CLI in this process, as `beyin.py hb ...`), so the
# vault rules stay in one place: hb's validation, its registry checks, note_create and note_edit
# with expected_sha256. This layer adds what a page needs on top: input limits, the panel's firm
# filter as a write scope, and the revision the page saw (sha256 of the file) on every change.
ID_DESENI = re.compile(r'[a-z0-9][a-z0-9-]{0,62}')  # hb's own id rule; hb's parser checks it again
SHA_DESENI = re.compile(r'[0-9a-f]{64}')
FIKIR_TURLERI = ('is', 'saas', 'yatirim', 'gelistirme', 'strateji')  # mirrors hb; hb's choices check again
FIKIR_DURUMLARI = ('ham', 'degerlendiriliyor', 'kabul', 'red', 'uygulandi')
SONUCLAR = ('ok', 'hata')
KOKLER = {'karar': 'kararlar/', 'fikir': 'fikirler/', 'otomasyon': 'otomasyonlar/'}
# An agent shell that started the server must not get this person's page edit marked as its own (#212).
SESSION_VARIABLES = ('CLAUDE_CODE_SESSION_ID', 'PI_SESSION_ID')
HB_KULLANICI_HATASI = ('HbHatasi', 'KapsamHatasi', 'ValueError', 'KeyError', 'SystemExit', 'ArgumentTypeError')
CAKISMA = 'Kayıt siz gördükten sonra değişti; sayfayı yenileyip yeniden deneyin.'
# A Git merge marker line in a note makes sync refuse the file and hb senkron stop (its CAKISMA_ISARETI).
BIRLESME_ISARETI = re.compile(r'^(<{7}|>{7}|={7})(\s|$)')


def _alan(data, name, what, limit, required=False, multiline=False):
    """One text field: NFC, no control characters, trimmed, bounded."""
    value = data.get(name)
    if value is None or value == '':
        if required:
            raise MerkezHatasi(400, what + ' gerekli')
        return None
    if not isinstance(value, str):
        raise MerkezHatasi(400, what + ' metin olmalı')
    value = unicodedata.normalize('NFC', value).replace('\r\n', '\n').replace('\r', '\n')
    value = ''.join(c for c in value if c in '\n\t' or unicodedata.category(c) != 'Cc')
    if multiline:
        lines = [' '.join(line.split()) for line in value.split('\n')]
        if any(line.startswith('#') for line in lines):
            raise MerkezHatasi(400, what + ' başlık satırı (#) içeremez')
        if any(BIRLESME_ISARETI.match(line) for line in lines):
            raise MerkezHatasi(400, what + ' Git birleştirme işareti satırı (<<<<<<<, =======, >>>>>>>) içeremez')
        value = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    else:
        value = ' '.join(value.split())
    if not value:
        if required:
            raise MerkezHatasi(400, what + ' gerekli')
        return None
    if len(value) > limit:
        raise MerkezHatasi(400, what + ' en fazla ' + str(limit) + ' karakter olabilir')
    return value


def _liste_alani(data, name, what, limit, count):
    values = data.get(name)
    if values in (None, '', []):
        return []
    if not isinstance(values, list):
        raise MerkezHatasi(400, what + ' bir liste olmalı')
    out = []
    for value in values:
        item = _alan({'v': value}, 'v', what, limit)
        if item and item not in out:
            out.append(item)
    if len(out) > count:
        raise MerkezHatasi(400, what + ' en fazla ' + str(count) + ' tane olabilir')
    return out


def _kimlik(data, name, what, required=False):
    value = data.get(name)
    if value in (None, ''):
        if required:
            raise MerkezHatasi(400, what + ' gerekli')
        return None
    if not isinstance(value, str) or not ID_DESENI.fullmatch(value):
        raise MerkezHatasi(400, what + ' geçersiz: küçük harf, rakam ve tire (en fazla 63 karakter)')
    return value


def _secim(data, name, what, allowed, required=False):
    value = data.get(name)
    if value in (None, ''):
        if required:
            raise MerkezHatasi(400, what + ' gerekli')
        return None
    if value not in allowed:
        raise MerkezHatasi(400, what + ' geçersiz; izinli değerler: ' + ', '.join(allowed))
    return value


def _suzgec(kapsam, data):
    """The panel's active firm filter (`suzgec`), with the GET filter's rules: fail-closed, known firm."""
    value = data.get('suzgec')
    if value in (None, ''):
        return None
    if not isinstance(value, str):
        raise MerkezHatasi(400, 'Firma süzgeci metin olmalı')
    if not kapsam.gecerli:
        raise MerkezHatasi(400, 'Kayıt defteri (.hamzabeyin.json) okunamadığı için firma süzgeciyle yazılamaz')
    if value not in kapsam.firmalar:
        raise MerkezHatasi(400, 'Bilinmeyen firma')
    return value


def _kapsam_izni(kapsam, filtre, firms):
    """With a firm filter on, only that firm's or unaffiliated records are written (403 otherwise)."""
    for firm in firms:
        if filtre and firm not in (None, filtre):
            raise MerkezHatasi(403, 'Seçili firma süzgeci (' + str(kapsam.ad(filtre)) + ') dışındaki bir firmanın '
                               'kaydına ya da projesine yazılamaz')


def _yeni_kayit_kapsami(core, data):
    """Scope of a new record: (filter, project, firm). A registry that cannot be read refuses firm-marked writes."""
    kapsam = Kapsam(core.vault)
    filtre = _suzgec(kapsam, data)
    project = _kimlik(data, 'proje', 'Proje')
    firm = _kimlik(data, 'firma', 'Firma')
    if (project or firm) and not kapsam.gecerli:
        raise MerkezHatasi(400, 'Kayıt defteri (.hamzabeyin.json) okunamadı; firmaya ya da projeye bağlı kayıt yazılamaz')
    if firm and firm not in kapsam.firmalar:
        raise MerkezHatasi(400, 'Bilinmeyen firma')
    _kapsam_izni(kapsam, filtre, (firm, kapsam.proje_firmasi(project)))
    return kapsam, filtre, project, firm


def _kaynak_kapsami(core, kapsam, filtre, refs):
    """Under a firm filter a source may not belong to another firm either (its link lands in the note)."""
    if not filtre or not refs:
        return
    b = Baglam(core)
    by_source = {_yol(r.get('source')): r for r in b.hepsi}
    for ref in refs:
        key = _yol(ref)
        try:
            record = by_source.get(key)
            firm = b.firma_of.get(record['id']) if record is not None else None
            if record is None:  # not in this view (not synced yet, or gated): the file's own markers decide
                record = _kaynak_kaydi(core, key)
                firm = kapsam.firma(record)
            project_firm = kapsam.proje_firmasi(record.get('project')) if isinstance(record.get('project'), str) else None
        except Exception:  # unreadable, unparsable or undecidable: fail closed while a filter is on
            raise MerkezHatasi(400, 'Kaynağın firması belirlenemedi; süzgeç açıkken bu kaynak bağlanamaz: ' + ref) from None
        _kapsam_izni(kapsam, filtre, (firm, project_firm))


def _kaynak_kaydi(core, key):
    """A source file's firm-relevant fields read from its own frontmatter (only inside the vault)."""
    vault = Path(core.vault).resolve()
    parts = Path(key).parts
    if not key or Path(key).is_absolute() or re.match(r'^[A-Za-z]:', key) or '..' in parts:
        raise ValueError('kaynak vault içinde göreli olmalı')
    path = (vault / key).resolve()
    if not path.is_relative_to(vault) or not path.is_file():
        raise ValueError('kaynak bir dosya olmalı')
    record = {'source': key}
    if key.casefold().endswith('.md'):  # a non-Markdown file carries no frontmatter: its path decides
        parse = importlib.import_module('beyin_v3_sync').parse
        metadata, _ = parse(path.read_text(encoding='utf-8'))
        if not isinstance(metadata, dict):
            raise ValueError('frontmatter bir nesne olmalı')
        record.update({k: metadata[k] for k in ('firma', 'project', 'kind', 'visibility') if k in metadata})
    return record


def _hedef(core, data, kind):
    """The record a change targets, as this panel shows it; firm scope and the page's revision checked."""
    ident = _kimlik(data, 'id', 'Kayıt kimliği', required=True)
    expected = data.get('sha256')
    if not isinstance(expected, str) or not SHA_DESENI.fullmatch(expected):
        raise MerkezHatasi(400, 'Kaydın sürümü (sha256) gerekli; sayfayı yenileyin')
    b = Baglam(core)
    filtre = _suzgec(b.kapsam, data)
    record = next((r for r in b.hepsi if r['id'] == ident and _tur(r) == kind), None)
    if record is None:
        if not b.kapsam.gecerli:  # the gate withholds firm-marked records: fail closed, whatever the id
            raise MerkezHatasi(400, 'Kayıt defteri (.hamzabeyin.json) okunamadı; firma işaretli kayıtlar yazılamaz')
        # Edited since the last sync, the record left the view as stale. The page proves it saw this
        # revision only by sending the index's own hash back; then the honest answer is a conflict.
        seen = next((r for r in b.tum if r.get('id') == ident and r.get('source_sha256') == expected), None)
        if seen is not None and _tur(seen) == kind and _dosya_ozeti(core, seen.get('source')) != expected:
            raise MerkezHatasi(409, CAKISMA)
        raise MerkezHatasi(404, 'Kayıt bulunamadı ya da bu görünümde gösterilmiyor')
    source = _yol(record.get('source'))
    if not source.startswith(KOKLER[kind]):
        raise MerkezHatasi(400, 'Bu kayıt ' + KOKLER[kind] + ' altında değil; panelden değil Obsidian’da düzenleyin')
    _kapsam_izni(b.kapsam, filtre, (b.firma_of.get(ident), b.kapsam.proje_firmasi(record.get('project'))))
    if _dosya_ozeti(core, source) != expected:
        raise MerkezHatasi(409, CAKISMA)
    return record


def _dosya_ozeti(core, source):
    """sha256 of the vault file's bytes, as note-read reports it; None when it cannot be read."""
    try:
        return hashlib.sha256((Path(core.vault) / _yol(source)).read_bytes()).hexdigest()
    except (OSError, ValueError):
        return None


def _hb(core, *argv):
    """`beyin.py hb <argv>` in this process; hb's refusal is a 400, a conflict a 409, anything else a 500."""
    hidden = {name: os.environ.pop(name) for name in SESSION_VARIABLES if name in os.environ}
    try:  # the server is single-threaded: no other request sees the variables gone
        result, code = core.cli.main(['--vault', str(core.vault), '--state', str(core.state), 'hb', *argv],
                                     return_result=True)
    finally:
        os.environ.update(hidden)
    if not code:
        return result if isinstance(result, dict) else {}
    error = result if isinstance(result, dict) else {}
    name = str(error.get('error') or '')
    if 'Conflict' in name:
        raise MerkezHatasi(409, CAKISMA)
    if name in HB_KULLANICI_HATASI:
        raise MerkezHatasi(400, _metin(error.get('message'), 300) or 'İstek reddedildi')
    raise RuntimeError('hb ' + ' '.join(argv[:2]) + ' failed: ' + name)  # detail only in the private log


def _tekrar(option, values):
    return ['--' + option + '=' + value for value in values]


def karar_ekle(core, data):
    kapsam, filtre, project, firm = _yeni_kayit_kapsami(core, data)
    title = _alan(data, 'baslik', 'Başlık', 160, required=True)
    text = _alan(data, 'karar', 'Karar metni', 4000, required=True, multiline=True)
    reason = _alan(data, 'gerekce', 'Gerekçe', 4000, multiline=True)
    options = _liste_alani(data, 'alternatifler', 'Alternatif', 300, 10)
    refs = _liste_alani(data, 'kaynaklar', 'Kaynak', 300, 20)
    tags = _liste_alani(data, 'etiketler', 'Etiket', 40, 10)
    _kaynak_kapsami(core, kapsam, filtre, refs)
    argv = ['karar', 'ekle', '--baslik=' + title, '--karar=' + text]
    argv += ['--gerekce=' + reason] if reason else []
    argv += ['--proje=' + project] if project else []
    argv += ['--firma=' + firm] if firm else []
    argv += _tekrar('alternatif', options) + _tekrar('kaynak', refs) + _tekrar('etiket', tags)
    result = _hb(core, *argv)
    return {'durum': 'eklendi', 'id': result.get('id'), 'kaynak': result.get('source'), 'sha256': result.get('sha256')}


def karar_degistir(core, data):
    """A new decision record that supersedes this one; the old record stays (status degisti)."""
    text = _alan(data, 'karar', 'Yeni karar metni', 4000, required=True, multiline=True)
    title = _alan(data, 'baslik', 'Başlık', 160)
    reason = _alan(data, 'gerekce', 'Gerekçe', 4000, multiline=True)
    options = _liste_alani(data, 'alternatifler', 'Alternatif', 300, 10)
    refs = _liste_alani(data, 'kaynaklar', 'Kaynak', 300, 20)
    tags = _liste_alani(data, 'etiketler', 'Etiket', 40, 10)
    record = _hedef(core, data, 'karar')
    kapsam = Kapsam(core.vault)
    _kaynak_kapsami(core, kapsam, _suzgec(kapsam, data), refs)
    argv = ['karar', 'degistir', record['id'], '--karar=' + text]
    argv += ['--baslik=' + title] if title else []
    argv += ['--gerekce=' + reason] if reason else []
    argv += _tekrar('alternatif', options) + _tekrar('kaynak', refs) + _tekrar('etiket', tags)
    result = _hb(core, *argv)
    return {'durum': 'degistirildi', 'eski': result.get('eski'), 'id': result.get('yeni'), 'kaynak': result.get('source'),
            'eski_guncellendi': bool(result.get('eski_guncellendi'))}


def fikir_ekle(core, data):
    _, _, project, firm = _yeni_kayit_kapsami(core, data)
    title = _alan(data, 'baslik', 'Başlık', 160, required=True)
    kind = _secim(data, 'tur', 'Fikir türü', FIKIR_TURLERI, required=True)
    state = _secim(data, 'durum', 'Fikir durumu', FIKIR_DURUMLARI) or 'ham'
    body = _alan(data, 'aciklama', 'Açıklama', 4000, multiline=True)
    remark = _alan(data, 'not', 'Not', 500)
    tags = _liste_alani(data, 'etiketler', 'Etiket', 40, 10)
    argv = ['fikir', 'ekle', '--baslik=' + title, '--tur=' + kind, '--durum=' + state]
    argv += ['--aciklama=' + body] if body else []
    argv += ['--not=' + remark] if remark else []
    argv += ['--proje=' + project] if project else []
    argv += ['--firma=' + firm] if firm else []
    argv += _tekrar('etiket', tags)
    result = _hb(core, *argv)
    return {'durum': 'eklendi', 'id': result.get('id'), 'kaynak': result.get('source'), 'sha256': result.get('sha256')}


def fikir_guncelle(core, data):
    state = _secim(data, 'durum', 'Fikir durumu', FIKIR_DURUMLARI)
    kind = _secim(data, 'tur', 'Fikir türü', FIKIR_TURLERI)
    remark = _alan(data, 'not', 'Not', 500)
    if not (state or kind or remark):
        raise MerkezHatasi(400, 'Güncellenecek alan yok (durum, tür ya da not)')
    record = _hedef(core, data, 'fikir')
    argv = ['fikir', 'guncelle', record['id']]
    argv += ['--durum=' + state] if state else []
    argv += ['--tur=' + kind] if kind else []
    argv += ['--not=' + remark] if remark else []
    result = _hb(core, *argv)
    return {'durum': 'guncellendi', 'id': record['id'], 'kaynak': result.get('source'),
            'yazildi': bool(result.get('yazildi'))}


def otomasyon_calisma(core, data):
    outcome = _secim(data, 'sonuc', 'Çalışma sonucu', SONUCLAR, required=True)
    summary = _alan(data, 'ozet', 'Özet', 500, required=True)
    record = _hedef(core, data, 'otomasyon')
    result = _hb(core, 'otomasyon', 'calisma', record['id'], '--sonuc=' + outcome, '--ozet=' + summary)
    return {'durum': 'kaydedildi', 'id': record['id'], 'sonuc': result.get('sonuc'),
            'hata_sayisi': result.get('hata_sayisi')}


GET_ROUTES = {
    '/api/merkez/kayit': kayit,
    '/api/merkez/ozet': ozet,
    '/api/merkez/firmalar': firmalar,
    '/api/merkez/firma': firma,
    '/api/merkez/proje': proje,
    '/api/merkez/kararlar': kararlar,
    '/api/merkez/fikirler': fikirler,
    '/api/merkez/arastirmalar': arastirmalar,
    '/api/merkez/otomasyonlar': otomasyonlar,
}
# The panel runs these behind its Origin, session, JSON, X-Beyin-CSRF and read-only (403) checks.
POST_ROUTES = {
    '/api/merkez/karar/ekle': karar_ekle,
    '/api/merkez/karar/degistir': karar_degistir,
    '/api/merkez/fikir/ekle': fikir_ekle,
    '/api/merkez/fikir/guncelle': fikir_guncelle,
    '/api/merkez/otomasyon/calisma': otomasyon_calisma,
}
STATIC = {'/merkez.css': ui.MERKEZ_CSS, '/merkez.js': ui.MERKEZ_JS}
