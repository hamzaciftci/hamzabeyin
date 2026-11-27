"""HamzaBeyin firm (firma) isolation gate, docs/hamzabeyin/MIMARI.md section 3. Stdlib only, no models.

The vault-root registry .hamzabeyin.json names firms, their isolation level, projects and folders.
Without the file every function here keeps upstream behavior (store_gate returns None). With it:

- A record of a strict ("kati") firm F is visible only while the active scope is firm F, or to an
  explicit all_firms request (CLI and web only; the hook never passes it).
- Records of open ("acik") firms and records without a firm keep upstream visibility.
- A registry that is present but unreadable or invalid fails closed: every record that carries a
  firm marker (a "firma" field or a source under firmalar/) is hidden, and so is every record the
  last valid registry (state/hamzabeyin-registry-lastgood.json) ties to a firm; without that copy
  every record with a project field is hidden.

A record's firm markers are: its "firma" field, its project field (and the project that
.beyin-projects.json or the conventional project folder gives its source), and its source path
under a firm's klasorler, under firmalar/<firm>/ or under notes/<project>/. Keys are read in any
case (Firma:, Proje:) and ids are compared after NFKC, a Turkish-aware casefold and dash
unification; a project value that is not a plain id is strict-unknown (visible only to its exact
project scope or all_firms). A record whose markers name more than one strict firm is visible to
none of them (only all_firms shows it).

Receipts are stamped with firma/project when written (receipt_stamp) and gated by that stamp, by
their refs and, as defense in depth, by a summary that names a hidden strict firm.

Delivered text is redacted too: a line that links ([[wikilink]], a Markdown .md link with or
without a title, <a href> or a reference definition) to a note of a hidden strict firm is dropped
from otherwise visible records, companion files and the receipt.
"""
import copy
import json
import os
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote

REGISTRY_FILE = ".hamzabeyin.json"
FIRM_DIR = "firmalar"
SCHEMA = 1
MAX_REGISTRY_BYTES = 1 << 20
FIRM_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
ISOLATIONS = ("kati", "acik")
DEFAULT_ISOLATION = "kati"  # a consulting client is strict unless the registry says otherwise
INVALID_MARKER = "\x00invalid"  # a firma field that is not a string: never matches an active firm
CLOSED_MARKER = "\x00closed"  # fail-closed mode: any firm marker
UNKNOWN_PROJECT = "\x00project:"  # + key: a project value that is not a plain id (strict-unknown)
FIRMA_KEYS = frozenset({"firma"})  # frontmatter keys compared through _key: Firma:, FIRMA: ...
PROJECT_KEYS = frozenset({"project", "proje"})
LASTGOOD_FILE = "hamzabeyin-registry-lastgood.json"  # state-dir copy of the last valid registry
# A read-only process (beyin_v3_mcp) sets this: the gate then never writes the last-good copy.
READ_ONLY = False
PROJECT_PARENTS = ("projects", "projeler", "\U0001f3f0 300-projects", "300-projects")
PROJECT_PARENT_SUFFIXES = ("-projects", "-projeler", "_projects", "_projeler")
LEGAL_SUFFIXES = ("a.s.", "a.s", "as", "ltd.", "ltd", "sti.", "sti", "inc.", "inc", "llc", "gmbh", "co.", "co")
WITHHELD_TEXT = ("[HamzaBeyin kapsam: firma kayit defteri (.hamzabeyin.json) okunamadi; bu companion icerigi "
                 "fail-closed gizlendi. `beyin.py doctor` calistir ve kaynagi dogrudan oku.]\n")

WIKILINK = re.compile(r"\[\[([^\[\]|#\n]+)(?:#[^\[\]|\n]*)?(?:\|[^\[\]\n]*)?\]\]")
# [t](path.md), [t](<path.md>), [t](path.md#h "title"), [t](path.md 'title') and [t](path.md (title))
MDLINK = re.compile(r"\]\(\s*<?([^)<>\s]+?\.md)(?:#[^)\s>]*)?>?(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)",
                    re.IGNORECASE)
HTMLLINK = re.compile(r"<a\b[^>]*?\bhref\s*=\s*(?:\"([^\"]+)\"|'([^']+)'|([^\s>\"']+))", re.IGNORECASE)
REFLINK = re.compile(r"^\s{0,3}\[[^\]\n]+\]:\s*<?([^\s>]+)>?")
LINK_HINTS = ("[[", "](", "href", "]:")
CARD_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
LIST_ITEM = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s")


class KapsamHatasi(ValueError):
    """The registry is present but invalid or unreadable, or a firm name is unknown."""


def _key(value):
    """Comparison key for paths, project names and firm ids: NFKC (full-width forms), '/'
    separators, a Turkish-aware casefold (I, İ, ı and i are one letter) and every Unicode dash
    as '-'."""
    text = unicodedata.normalize("NFKC", str(value)).replace("\\", "/").replace("İ", "i").replace("ı", "i")
    text = text.casefold().replace("̇", "")
    if not text.isascii():
        text = "".join("-" if unicodedata.category(ch) == "Pd" else ch for ch in text)
    return text.strip()


def _unlink(value):
    """'[[acme]]' or '[[acme|Acme]]' as written in a YAML field -> 'acme'."""
    text = value.strip()
    if text.startswith("[[") and text.endswith("]]"):
        text = text[2:-2].split("|", 1)[0].split("#", 1)[0]
    return text


def _field_values(record, names):
    """Non-empty values of every record key whose _key is in names (firma, Firma:, Proje: ...)."""
    found = []
    if not isinstance(record, dict):
        return found
    for name, value in record.items():
        if isinstance(name, str) and value is not None and value != "" and value != [] and _key(name) in names:
            found.append(value)
    return found


def _firma_markers(record):
    """Firm markers of the firma fields: a normalized id, else INVALID_MARKER (never an active firm)."""
    markers = set()
    for value in _field_values(record, FIRMA_KEYS):
        for item in (value if isinstance(value, list) else [value]):
            if isinstance(item, str) and item.strip():
                ident = _key(_unlink(item))
                markers.add(ident if FIRM_ID.match(ident) else INVALID_MARKER)
            else:
                markers.add(INVALID_MARKER)
    return markers


def _project_values(record):
    """Every project value of the record (project / proje keys in any case, lists flattened)."""
    values = []
    for value in _field_values(record, PROJECT_KEYS):
        for item in (value if isinstance(value, list) else [value]):
            if isinstance(item, str):
                item = _unlink(item)
                if not item.strip():
                    continue
            values.append(item)
    return values


def _project_markers(registry, value):
    """A registered project gives its firm; an unregistered plain id gives nothing; any other value
    (a sub path, a space, punctuation, a non-string) is strict-unknown: hidden unless the active
    project is exactly that value (Scope) or all firms are shown."""
    if not isinstance(value, str):
        return {INVALID_MARKER}
    firm = firm_of_project(registry, value)
    if firm:
        return {firm}
    key = _key(value)
    return set() if FIRM_ID.match(key) else {UNKNOWN_PROJECT + key}


def registered_project(registry, value):
    """The registry's own spelling of a project value, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    wanted = _key(_unlink(value))
    for entry in _firms(registry).values():
        for project in entry.get("projeler", []):
            if _key(project) == wanted:
                return project
    return None


def _text_fold(value):
    """Case, Turkish and diacritic insensitive fold for free-text matching (thread headings)."""
    decomposed = unicodedata.normalize("NFKD", str(value).replace("ı", "i").replace("İ", "I"))
    plain = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return plain.casefold()


# --------------------------------------------------------------------------- registry

def registry_path(vault_root):
    return Path(vault_root) / REGISTRY_FILE


def registry_present(vault_root):
    path = registry_path(vault_root)
    return path.is_symlink() or path.exists()


def _empty():
    return {"schema": SCHEMA, "firmalar": {}}


def _folder(value):
    if not isinstance(value, str):
        raise KapsamHatasi("klasorler entries must be strings")
    folder = unicodedata.normalize("NFC", value).strip()
    if (not folder or "\\" in folder or folder.startswith("/") or re.match(r"[A-Za-z]:", folder)
            or "\x00" in folder):
        raise KapsamHatasi(f"klasorler entry must be a vault-relative POSIX prefix: {value!r}")
    folder = folder.rstrip("/")
    parts = folder.split("/")
    if not folder or any(part in ("", ".", "..") for part in parts):
        raise KapsamHatasi(f"klasorler entry must be a vault-relative POSIX prefix: {value!r}")
    return folder


def validate_registry(data):
    """Validate a parsed registry; returns it unchanged or raises KapsamHatasi."""
    if not isinstance(data, dict):
        raise KapsamHatasi("registry must be a JSON object")
    if type(data.get("schema")) is not int or data.get("schema") != SCHEMA:
        raise KapsamHatasi("registry schema must be 1")
    firms = data.get("firmalar", {})
    if not isinstance(firms, dict):
        raise KapsamHatasi("firmalar must be an object")
    owners, folders = {}, {}
    for firm, entry in firms.items():
        if not isinstance(firm, str) or not FIRM_ID.match(firm):
            raise KapsamHatasi(f"invalid firm id: {firm!r}")
        if not isinstance(entry, dict):
            raise KapsamHatasi(f"firm {firm} must be an object")
        if "ad" in entry and not isinstance(entry["ad"], str):
            raise KapsamHatasi(f"firm {firm}: ad must be a string")
        if entry.get("izolasyon", DEFAULT_ISOLATION) not in ISOLATIONS:
            raise KapsamHatasi(f"firm {firm}: izolasyon must be kati or acik")
        projects = entry.get("projeler", [])
        if not isinstance(projects, list) or not all(isinstance(p, str) and p.strip() for p in projects):
            raise KapsamHatasi(f"firm {firm}: projeler must be a list of non-empty strings")
        for project in projects:
            owner = owners.setdefault(_key(project), firm)
            if owner != firm:
                raise KapsamHatasi(f"project {project!r} belongs to more than one firm ({owner}, {firm})")
        paths = entry.get("klasorler", [])
        if not isinstance(paths, list):
            raise KapsamHatasi(f"firm {firm}: klasorler must be a list")
        for raw in paths:
            owner = folders.setdefault(_key(_folder(raw)), firm)
            if owner != firm:
                raise KapsamHatasi(f"folder {raw!r} belongs to more than one firm ({owner}, {firm})")
    return data


_CACHE = {}


def _load_cached(vault_root):
    """Parsed and validated registry, shared read-only within this process; None when absent."""
    path = registry_path(vault_root)
    if path.is_symlink():
        raise KapsamHatasi("registry must be a regular vault-local file")
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise KapsamHatasi("registry is unreadable") from exc
    if not path.is_file() or stat.st_size > MAX_REGISTRY_BYTES:
        raise KapsamHatasi("registry must be a regular file of at most 1 MiB")
    signature = (str(path), stat.st_mtime_ns, stat.st_size)
    cached = _CACHE.get(str(path))
    if cached and cached[0] == signature:
        return cached[1]

    def unique(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise KapsamHatasi(f"duplicate key in registry: {name!r}")
            result[name] = value
        return result

    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    except KapsamHatasi:
        raise
    except (OSError, ValueError) as exc:
        raise KapsamHatasi("registry is not valid JSON") from exc
    validate_registry(data)
    data.setdefault("firmalar", {})
    _CACHE[str(path)] = (signature, data)
    return data


def load_registry(vault_root):
    """The registry as a dict; an empty registry when the file is missing. KapsamHatasi when invalid."""
    data = _load_cached(vault_root)
    return _empty() if data is None else copy.deepcopy(data)


def _firms(registry):
    firms = (registry or {}).get("firmalar") or {}
    return firms if isinstance(firms, dict) else {}


# --------------------------------------------------------------------------- firm resolution

def is_strict(registry, firm):
    """True for a strict firm; also for an unknown non-empty firm id (fail closed)."""
    if not firm:
        return False
    entry = _firms(registry).get(firm)
    if entry is None:
        return True
    return entry.get("izolasyon", DEFAULT_ISOLATION) != "acik"


def firm_of_project(registry, project):
    if not isinstance(project, str) or not project.strip():
        return None
    wanted = _key(project)
    for firm, entry in _firms(registry).items():
        if any(_key(p) == wanted for p in entry.get("projeler", [])):
            return firm
    return None


def _firm_id(value):
    key = _key(value)
    return key if key else None


def firm_of_label(registry, label):
    """Firm of a free-form handoff card label: a project id or '<project>-...', else a firm id or
    '<firm>-...'; the longest match wins and projects come first."""
    if not isinstance(label, str) or not label.strip():
        return None
    wanted = _key(label)
    best = None
    for firm, entry in _firms(registry).items():
        for project in entry.get("projeler", []):
            key = _key(project)
            if key and (wanted == key or wanted.startswith(key + "-")) and (best is None or len(key) > best[0]):
                best = (len(key), firm)
    if best:
        return best[1]
    for firm in _firms(registry):
        if (wanted == firm or wanted.startswith(firm + "-")) and (best is None or len(firm) > best[0]):
            best = (len(firm), firm)
    return best[1] if best else None


def _path_firms(registry, source, is_dir=False):
    """Firm markers a vault-relative path carries: firmalar/<firm>/, a firm folder prefix, a project folder."""
    if not isinstance(source, str) or not source:
        return set()
    key = _key(source).strip("/")
    parts = key.split("/")
    found = set()
    if parts[0] == FIRM_DIR and len(parts) >= (2 if is_dir else 3) and parts[1]:
        found.add(parts[1])
    if parts[0] == FIRM_DIR and not is_dir and len(parts) == 2 and parts[1].endswith(".md") and parts[1][:-3] in _firms(registry):
        found.add(parts[1][:-3])  # firmalar/<firm>.md beside the firm folder
    if parts[0] == "notes" and len(parts) >= (2 if is_dir else 3):
        firm = firm_of_project(registry, parts[1])  # notes/<project>/ is a direct project marker
        if firm:
            found.add(firm)
    best = None
    for firm, entry in _firms(registry).items():
        for raw in entry.get("klasorler", []):
            try:
                prefix = _key(_folder(raw))
            except KapsamHatasi:
                continue
            if (key == prefix or key.startswith(prefix + "/")) and (best is None or len(prefix) > best[0]):
                best = (len(prefix), firm)
    if best:
        found.add(best[1])
    if len(parts) >= (2 if is_dir else 3) and (parts[0] in PROJECT_PARENTS or parts[0].endswith(PROJECT_PARENT_SUFFIXES)):
        firm = firm_of_project(registry, parts[1])
        if firm:
            found.add(firm)
    return found


def firms_of_record(registry, record, scope_of=None):
    """Every firm marker of a record (see the module docstring)."""
    markers = _firma_markers(record)
    for value in _project_values(record):
        markers |= _project_markers(registry, value)
    if scope_of is not None:
        try:
            mapped = scope_of(record)
        except Exception:
            mapped = None
        firm = firm_of_project(registry, mapped) if isinstance(mapped, str) else None
        if firm:
            markers.add(firm)
    markers |= _path_firms(registry, record.get("source"))
    return markers


def firm_of_record(registry, record, scope_of=None):
    """The record's firm in MIMARI.md 3.2 order: firma field, project, source folder; None without one."""
    for value in _field_values(record, FIRMA_KEYS):
        first = value[0] if isinstance(value, list) and value else value
        if isinstance(first, str) and first.strip():
            return _firm_id(_unlink(first))
    for value in _project_values(record):
        firm = firm_of_project(registry, value) if isinstance(value, str) else None
        if firm:
            return firm
    if scope_of is not None:
        try:
            firm = firm_of_project(registry, scope_of(record))
        except Exception:
            firm = None
        if firm:
            return firm
    found = sorted(_path_firms(registry, record.get("source")))
    return found[0] if found else None


def _hidden(registry, markers, active_firm, all_firms=False):
    strict = {firm for firm in markers if is_strict(registry, firm)}
    if not strict or all_firms:
        return False
    return strict != {active_firm}


def allowed(registry, record, active_firm, all_firms=False, scope_of=None):
    """MIMARI.md 3.4: open or unaffiliated records always; a strict firm's only in its own scope."""
    return not _hidden(registry, firms_of_record(registry, record, scope_of), active_firm, all_firms)


def has_firm_marker(record):
    if _field_values(record, FIRMA_KEYS):
        return True
    return _key(record.get("source") or "").startswith(FIRM_DIR + "/")


def closed_marker(record, lastgood=None, scope_of=None):
    """Fail-closed (corrupt registry): a record is hidden when it carries a firma field or a
    firmalar/ path, or any firm marker of the last known good registry (project field, notes/<p>/,
    klasorler, project folders). Without a last-good copy every record with a project is hidden."""
    if has_firm_marker(record):
        return True
    if lastgood is not None:
        return bool(firms_of_record(lastgood, record, scope_of))
    return bool(_project_values(record))


def allowed_fail_closed(record, lastgood=None):
    """Corrupt registry: hide every record that carries a firm marker (see closed_marker)."""
    return not closed_marker(record, lastgood)


def resolve_active_firm(vault_root, project=None, firma=None):
    """Active firm for CLI/web: an explicit firma (must exist), else the firm of project, else None."""
    registry = _load_cached(vault_root) or _empty()
    return _active(registry, project, firma)


def _active(registry, project=None, firma=None):
    if firma is not None:
        if not isinstance(firma, str) or _firm_id(firma) not in _firms(registry):
            raise KapsamHatasi(f"unknown firma: {firma!r}")
        return _firm_id(firma)
    return firm_of_project(registry, project) if project is not None else None


# --------------------------------------------------------------------------- scope object

def _project_scope_resolver(vault_root):
    """record -> project from .beyin-projects.json folders, or None; never prints, never raises."""
    if not (Path(vault_root) / ".beyin-projects.json").is_file():
        return None
    try:
        import contextlib
        import io
        from beyin_v3 import read_project_scopes, record_scope
        with contextlib.redirect_stderr(io.StringIO()):
            scopes = read_project_scopes(vault_root)
    except Exception:
        return None
    if not scopes:
        return None
    return lambda record: record_scope(record, scopes)


class Scope:
    """One resolved firm scope: record gate, text redaction, companion filters, receipt gate."""

    def __init__(self, registry, active, all_firms=False, closed=False, scope_of=None, records=None,
                 project=None, lastgood=None):
        self.registry = registry or _empty()
        self.active = active
        self.all_firms = bool(all_firms) and not closed
        self.closed = bool(closed)
        self.scope_of = scope_of
        self._records = records  # callable returning every indexed record, for link resolution
        self._links = None
        # The exact active project: a strict-unknown project value is visible only there.
        self.project_key = _key(project) if isinstance(project, str) and project.strip() else None
        self.lastgood = lastgood if closed else None  # fail-closed: last valid registry, or None
        self._patterns = None

    # records -------------------------------------------------------------
    def markers(self, record):
        if self.closed:
            return {CLOSED_MARKER} if closed_marker(record, self.lastgood, self.scope_of) else set()
        markers = firms_of_record(self.registry, record, self.scope_of)
        if self.project_key is not None:
            markers.discard(UNKNOWN_PROJECT + self.project_key)
        return markers

    def hides(self, markers):
        if self.closed:
            return bool(markers)
        return _hidden(self.registry, markers, self.active, self.all_firms)

    def record_ok(self, record):
        try:
            return not self.hides(self.markers(record))
        except Exception:
            return False

    __call__ = record_ok

    # links ---------------------------------------------------------------
    def _link_index(self):
        if self._links is None:
            index = {}
            records = []
            try:
                records = self._records() if self._records is not None else []
            except Exception:
                records = []
            for record in records:
                try:
                    markers = self.markers(record)
                except Exception:
                    markers = {INVALID_MARKER}
                if not markers:
                    continue
                for key in self._record_keys(record):
                    index.setdefault(key, set()).update(markers)
            self._links = index
        return self._links

    @staticmethod
    def _record_keys(record):
        keys = set()
        source = record.get("source")
        if isinstance(source, str) and source:
            key = _key(source)
            keys.update({key, key[:-3] if key.endswith(".md") else key, Path(key).stem})
        for field in ("id", "title"):
            if isinstance(record.get(field), str) and record[field].strip():
                keys.add(_key(record[field]))
        aliases = record.get("aliases")
        if isinstance(aliases, list):
            keys.update(_key(alias) for alias in aliases if isinstance(alias, str) and alias.strip())
        keys.discard("")
        return keys

    def link_firms(self, target):
        target = _key(unquote(target)).strip("/")
        if not target:
            return set()
        while target.startswith("./") or target.startswith("../"):
            target = target.split("/", 1)[1] if "/" in target else ""
        bare = target[:-3] if target.endswith(".md") else target
        found = set()
        index = self._link_index()
        for key in {target, bare, bare + ".md", Path(bare).name}:
            found |= index.get(key, set())
        if self.closed:
            if _key(bare).startswith(FIRM_DIR + "/") or (
                    self.lastgood is not None and _path_firms(self.lastgood, bare + ".md")):
                found.add(CLOSED_MARKER)
        else:
            found |= _path_firms(self.registry, bare + ".md")
        return found

    @staticmethod
    def _targets(line):
        """Link targets of a line: [[wikilinks]] (embeds too), Markdown links with or without a
        title, <a href> and reference-style '[t]: path' definitions."""
        targets = WIKILINK.findall(line) + MDLINK.findall(line)
        targets += [next(group for group in found if group) for found in HTMLLINK.findall(line)]
        targets += REFLINK.findall(line)
        return [target.split("#", 1)[0].split("?", 1)[0] for target in targets if target]

    def _line_hidden(self, line):
        targets = self._targets(line)
        if not targets:
            return False
        markers = set()
        for target in targets:
            markers |= self.link_firms(target)
        if self.hides(markers):
            return True
        if self.closed:
            return False
        # A [[wikilink]] by a free title ("[[Acme strateji]]") that names a hidden strict firm.
        patterns = self._thread_patterns()
        return bool(patterns) and any(pattern.search(" ".join(_text_fold(target).split()))
                                      for target in WIKILINK.findall(line) for pattern in patterns)

    def redact_text(self, text):
        """Drop lines (and a list item's indented continuation) that link to a hidden strict firm."""
        if not isinstance(text, str) or not any(hint in text for hint in LINK_HINTS) or self.all_firms:
            return text
        try:
            out, skip_indent, changed = [], None, False
            for line in text.splitlines(keepends=True):
                if skip_indent is not None:
                    indent = len(line) - len(line.lstrip(" \t"))
                    if line.strip() and indent > skip_indent:
                        changed = True
                        continue
                    skip_indent = None
                if any(hint in line for hint in LINK_HINTS) and self._line_hidden(line):
                    changed = True
                    item = LIST_ITEM.match(line)
                    skip_indent = len(item[1]) if item else None
                    continue
                out.append(line)
            return "".join(out) if changed else text
        except Exception:
            return ""  # fail closed: a text that cannot be checked is not delivered

    def redact(self, record):
        """The record as it may be delivered: hidden-firm links dropped, and a Threads.md or
        Last-Session.md (retrievable like any note) filtered like the companion opening."""
        text = record.get("text")
        new = self.redact_text(text)
        name = Path(str(record.get("source") or "")).name
        if name in ("Threads.md", "Last-Session.md") and isinstance(new, str):
            try:
                new = self.filter_companion(name, new)
            except Exception:
                new = WITHHELD_TEXT
        return record if new is text else dict(record, text=new)

    # companion -----------------------------------------------------------
    def _hidden_firms(self):
        if self.all_firms:
            return []
        return [firm for firm in _firms(self.registry) if is_strict(self.registry, firm) and firm != self.active]

    def _thread_patterns(self):
        if self._patterns is None:
            self._patterns = name_patterns(self.registry, self._hidden_firms())
        return self._patterns

    def summary_hidden(self, text):
        """Defense in depth for receipt summaries: text that names a hidden strict firm (id, ad
        without its legal suffix, a project id; Turkish-aware fold) is not delivered. Fail-closed
        uses the last good registry's strict firms; without one the summary is not inspected."""
        if not isinstance(text, str) or not text.strip() or self.all_firms:
            return False
        if self.closed:
            if self.lastgood is None:
                return False
            patterns = name_patterns(self.lastgood, [firm for firm in _firms(self.lastgood)
                                                     if is_strict(self.lastgood, firm)])
        else:
            patterns = self._thread_patterns()
        folded = " ".join(_text_fold(text).split())
        return any(pattern.search(folded) for pattern in patterns)

    def card_hidden(self, heading):
        """A dated '## date · label · session' handoff card of another strict firm."""
        title = heading.lstrip("#").strip()
        if not CARD_STAMP.search(title):
            return False
        segments = [part.strip() for part in re.split(r"\s+[·|]\s+", title)]
        if len(segments) < 2:
            return False
        firm = firm_of_label(self.registry, segments[1])
        return bool(firm) and self.hides({firm})

    def filter_companion(self, name, text):
        if not isinstance(text, str):
            return text
        if name not in ("Last-Session.md", "Threads.md"):
            return text
        if self.closed:
            return WITHHELD_TEXT
        if self.all_firms:
            return text
        if name == "Last-Session.md":
            return _filter_sections(text, 2, lambda heading, first: self.card_hidden(heading))
        patterns = self._thread_patterns()
        if not patterns:
            return text

        def thread_hidden(heading, first):
            folded = " ".join(_text_fold(heading.lstrip("#") + "\n" + first).split())
            return any(pattern.search(folded) for pattern in patterns)

        return _filter_sections(text, 3, thread_hidden)

    def firm_directory(self):
        """firmalar/<active firm> when a registered firm scope is active, else None."""
        if self.closed or not self.active or self.active not in _firms(self.registry):
            return None
        return FIRM_DIR + "/" + self.active

    # receipts ------------------------------------------------------------
    def receipt_markers(self, db, event):
        """Firm markers of a receipt: its write-time stamp (firma / project) and every ref, both
        as a path and as the indexed record it names."""
        markers = set()
        stamp = {"firma": event.get("firma"), "project": event.get("project")}
        if self.closed:
            if closed_marker(stamp, self.lastgood):
                markers.add(CLOSED_MARKER)
        else:
            markers |= self.markers(stamp)
        refs = event.get("refs") if isinstance(event.get("refs"), list) else []
        refs = [ref for ref in refs if isinstance(ref, str) and ref]
        for ref in refs:
            if self.closed:
                if _key(ref).startswith(FIRM_DIR + "/") or (
                        self.lastgood is not None and _path_firms(self.lastgood, ref)):
                    markers.add(CLOSED_MARKER)
            else:
                markers |= _path_firms(self.registry, ref)
        for start in range(0, len(refs), 500):
            chunk = refs[start:start + 500]
            try:
                rows = db.execute("SELECT r.payload FROM markdown_sources m JOIN records r ON r.id = m.id "
                                  "WHERE m.source IN (" + ",".join("?" * len(chunk)) + ")", chunk).fetchall()
            except Exception:
                rows = []
            for (payload,) in rows:
                markers |= self.markers(json.loads(payload))
        return markers

    def receipt_firm(self, db, event):
        """The firm a receipt belongs to, for a label: its stamp, else its only registered firm."""
        try:
            stamped = _firma_markers({"firma": event.get("firma")})
            if len(stamped) == 1 and next(iter(stamped)) in _firms(self.registry):
                return next(iter(stamped))
            found = {m for m in self.receipt_markers(db, event) if m in _firms(self.registry)}
            return next(iter(found)) if len(found) == 1 else None
        except Exception:
            return None

    def receipt_ok(self, db, event):
        """A receipt is delivered when its markers pass the gate and its summary names no hidden
        strict firm (summary_hidden)."""
        try:
            if self.hides(self.receipt_markers(db, event)):
                return False
            return not self.summary_hidden(event.get("summary"))
        except Exception:
            return False


def name_patterns(registry, firms):
    """Folded name regexes of firms: id, id with spaces, ad (also without its legal suffix), projects."""
    names = set()
    for firm in firms:
        entry = _firms(registry).get(firm) or {}
        candidates = {firm, firm.replace("-", " ")}
        candidates.update(entry.get("projeler", []))
        ad = entry.get("ad")
        if isinstance(ad, str) and ad.strip():
            candidates.add(ad)
            words = _text_fold(ad).split()
            while words and words[-1] in LEGAL_SUFFIXES:
                words.pop()
            if words:
                candidates.add(" ".join(words))
        for name in candidates:
            folded = " ".join(_text_fold(name).split())
            if len(folded) >= 3:
                names.add(folded)
    return [re.compile(r"(?<![0-9a-z])" + re.escape(name) + r"(?![0-9a-z])") for name in sorted(names)]


def _filter_sections(text, level, hidden):
    """Drop level-N heading sections (to the next heading of level <= N) for which hidden(heading,
    first_body_line) is true. Fenced code blocks never start a section."""
    lines = text.splitlines(keepends=True)
    heading_re = re.compile(r"^#{1,%d} " % level)
    exact = re.compile(r"^#{%d} \S" % level)
    out, fence, dropping, changed = [], None, False, False
    index = 0
    while index < len(lines):
        line = lines[index]
        match = FENCE.match(line)
        if fence:
            if match and match[1][0] == fence[0] and len(match[1]) >= len(fence):
                fence = None
        elif match:
            fence = match[1]
        elif heading_re.match(line):
            dropping = False
            if exact.match(line):
                first = next((item.strip() for item in lines[index + 1:index + 6] if item.strip()
                              and not heading_re.match(item)), "")
                if hidden(line.strip(), first):
                    dropping, changed = True, True
        if not dropping:
            out.append(line)
        index += 1
    return "".join(out) if changed else text


def _state_dir(store):
    state = getattr(store, "state_dir", None)
    return Path(state) if state is not None else None


_SNAPSHOTS = {}


def remember_registry(state_dir, registry):
    """Keep a copy of the last valid registry in the state directory (written only when it
    changed). A later corrupt registry still knows which projects and folders were a firm's."""
    if state_dir is None or registry is None or READ_ONLY:
        return
    try:
        state_dir = Path(state_dir)
        path = state_dir / LASTGOOD_FILE
        text = json.dumps(registry, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
        if _SNAPSHOTS.get(str(path)) == text or not state_dir.is_dir() or path.is_symlink():
            return
        try:
            current = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            current = None
        if current != text:
            temporary = path.with_name(path.name + "." + str(os.getpid()) + ".tmp")
            temporary.write_bytes(text.encode("utf-8"))
            os.replace(temporary, path)
        _SNAPSHOTS[str(path)] = text
    except Exception:
        pass  # a cache must never break a read


def last_good(state_dir):
    """The last valid registry remembered in the state directory, or None."""
    if state_dir is None:
        return None
    try:
        path = Path(state_dir) / LASTGOOD_FILE
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_REGISTRY_BYTES:
            return None
        data = json.loads(path.read_bytes().decode("utf-8"))
        validate_registry(data)
        data.setdefault("firmalar", {})
        return data
    except Exception:
        return None


def _load_remembered(vault_root, state_dir):
    data = _load_cached(vault_root)
    if data is not None:
        remember_registry(state_dir, data)
    return data or _empty()


def _fail_closed_scope(state_dir=None, records=None, scope_of=None):
    scope = Scope(None, None, closed=True, lastgood=last_good(state_dir), scope_of=scope_of)
    scope._records = records
    return scope


def _effective(registry, store, project=None, firma=None):
    if firma is not None or project is not None:
        return _active(registry, project, firma)
    firm = getattr(store, "kapsam_firma", None)
    if firm is not None:
        return firm
    return firm_of_project(registry, getattr(store, "kapsam_project", None))


def store_scope(store, project=None, firma=None, all_firms=False, records=None):
    """Scope for a MemoryStore call, or None without a registry (upstream behavior).

    The active firm is an explicit firma, else the explicit project's firm, else the scope the hook
    bound on the store (kapsam_firma / kapsam_project). Corrupt registry or store.kapsam_fail_closed
    gives a fail-closed scope (with the state's last good registry). An unknown explicit firma
    raises KapsamHatasi.
    """
    vault_root = store.vault_root
    if not registry_present(vault_root):
        return None
    provider = records if records is not None else store._records
    state_dir = _state_dir(store)
    if getattr(store, "kapsam_fail_closed", False):
        return _fail_closed_scope(state_dir, provider, _project_scope_resolver(vault_root))
    try:
        registry = _load_remembered(vault_root, state_dir)
    except Exception:
        return _fail_closed_scope(state_dir, provider, _project_scope_resolver(vault_root))
    active = _effective(registry, store, project, firma)
    active_project = project if project is not None else (getattr(store, "kapsam_project", None) if firma is None else None)
    return Scope(registry, active, all_firms=all_firms, scope_of=_project_scope_resolver(vault_root), records=provider,
                 project=active_project)


def store_gate(store, project=None, firma=None, all_firms=False, records=None):
    """Record predicate for MemoryStore._eligible, or None without a registry."""
    return store_scope(store, project, firma, all_firms, records)


def vault_scope(vault_root, project=None, firma=None, records=None, state_dir=None):
    """Scope without a MemoryStore (global bridge). Never raises: errors give a fail-closed scope."""
    if not registry_present(vault_root):
        return None
    try:
        registry = _load_remembered(vault_root, state_dir)
        active = _active(registry, project, firma)
    except Exception:
        return _fail_closed_scope(state_dir, records)
    return Scope(registry, active, scope_of=_project_scope_resolver(vault_root), records=records, project=project)


def doctor_status(vault_root, state_dir=None):
    """Registry health for `beyin.py doctor`; None without a registry (upstream output unchanged)."""
    if not registry_present(vault_root):
        return None
    try:
        data = _load_cached(vault_root) or _empty()
    except Exception as exc:
        snapshot = last_good(state_dir) is not None
        return {"status": "warning", "error": str(exc), "last_good_snapshot": snapshot,
                "message": (".hamzabeyin.json okunamadi: fail-closed. Firma isaretli kayitlar" +
                            (", son gecerli kopyadaki firma projeleri ve klasorleri" if snapshot else
                             " ve project alani olan her kayit (son gecerli kopya yok)") +
                            " gizlendi. Dosyayi duzeltin.")}
    return {"status": "ok", "firmalar": len(_firms(data))}


def _record_projects(record, scope_of=None):
    """Project names a record points at: project fields, the .beyin-projects.json folder and the
    notes/<p>/ or project-folder segment of its source."""
    names = [value for value in _project_values(record) if isinstance(value, str)]
    if scope_of is not None:
        try:
            mapped = scope_of(record)
        except Exception:
            mapped = None
        if isinstance(mapped, str):
            names.append(mapped)
    source = record.get("source")
    if isinstance(source, str):
        parts = _key(source).strip("/").split("/")
        if len(parts) >= 3 and (parts[0] == "notes" or parts[0] in PROJECT_PARENTS
                                or parts[0].endswith(PROJECT_PARENT_SUFFIXES)):
            names.append(parts[1])
    return names


def receipt_stamp(vault_root, state_dir, refs, db=None, cwd=None):
    """Write-time firm attribution of a receipt: {'firma': F, 'project': P?}, {} when it cannot
    be attributed, None without a registry (the receipt bytes stay upstream's).

    The firm comes from the refs first (their paths and indexed records; exactly one strict firm),
    else from the active project of the writing command's working directory
    (resolve_active_project) or the firm folder it is in, else from the refs' only open firm."""
    if not registry_present(vault_root):
        return None
    try:
        registry = _load_remembered(vault_root, state_dir)
    except Exception:
        return {}  # corrupt registry: nothing to attribute to; the gate is fail-closed anyway
    firms = _firms(registry)
    scope_of = _project_scope_resolver(vault_root)
    refs = [ref for ref in refs or [] if isinstance(ref, str) and ref]
    candidates = [{"source": ref} for ref in refs]
    if db is not None:
        for start in range(0, len(refs), 500):
            chunk = refs[start:start + 500]
            try:
                rows = db.execute("SELECT r.payload FROM markdown_sources m JOIN records r ON r.id = m.id "
                                  "WHERE m.source IN (" + ",".join("?" * len(chunk)) + ")", chunk).fetchall()
            except Exception:
                rows = []
            for (payload,) in rows:
                try:
                    candidates.append(json.loads(payload))
                except ValueError:
                    continue
    found, projects = set(), set()
    for record in candidates:
        found |= {marker for marker in firms_of_record(registry, record, scope_of) if marker in firms}
        projects |= {name for name in (registered_project(registry, value) for value in _record_projects(record, scope_of))
                     if name}
    strict = {firm for firm in found if is_strict(registry, firm)}
    if len(strict) > 1:
        return {}  # refs of two strict firms: the ref gate already hides it from both
    pick = next(iter(strict)) if strict else None
    if pick is None and cwd is not None:
        resolved = None
        try:
            from beyin_v3_projects import resolve_active_project
            resolved = registered_project(registry, resolve_active_project(vault_root, cwd))
        except Exception:
            resolved = None
        firm = firm_of_project(registry, resolved) if resolved else None
        if firm:
            return {"firma": firm, "project": resolved}
        firm = _cwd_firm(registry, vault_root, cwd)
        if firm:
            return {"firma": firm}
    if pick is None and len(found) == 1:
        pick = next(iter(found))
    if pick is None:
        return {}
    stamp = {"firma": pick}
    own = sorted(name for name in projects if firm_of_project(registry, name) == pick)
    if len(own) == 1:
        stamp["project"] = own[0]
    return stamp


def receipt_view(store, firma=None, all_firms=False):
    """(keep(db, event), redact(text), firm_of(db, event)) for a receipt listing (recap, panel);
    None without a registry. An unknown firma raises KapsamHatasi."""
    scope = store_scope(store, firma=firma, all_firms=all_firms)
    if scope is None:
        return None
    return scope.receipt_ok, scope.redact_text, scope.receipt_firm


def _cwd_firm(registry, vault_root, cwd):
    try:
        root = Path(vault_root).resolve()
        current = Path(cwd).resolve()
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    if current.is_relative_to(root):
        if current == root:
            return None
        found = {firm for firm in _path_firms(registry, current.relative_to(root).as_posix(), is_dir=True)}
        return next(iter(found)) if len(found) == 1 else None
    names = [current.name] + [parent.name for parent in list(current.parents)[:3] if parent.name]
    for name in names:
        firm = firm_of_project(registry, name)
        if firm is None and _key(name) in _firms(registry):
            firm = _key(name)
        if firm:
            return firm
    return None


def bind_hook_scope(store, vault_root, cwd, project=None):
    """Bind the hook's active scope on the store: the payload project, else the project resolved
    from the working directory (resolve_active_project), else the firm folder the working directory
    is in. Never widens to all firms. Unreadable registry: fail closed. Returns the active firm."""
    if not registry_present(vault_root):
        return None
    store.kapsam_project, store.kapsam_firma = None, None
    try:
        registry = _load_remembered(vault_root, _state_dir(store))
    except Exception:
        store.kapsam_fail_closed = True
        return None
    resolved = project
    if resolved is None and cwd is not None:
        try:
            from beyin_v3_projects import resolve_active_project
            resolved = resolve_active_project(vault_root, cwd)
        except Exception:
            resolved = None
    firm = firm_of_project(registry, resolved) if resolved else None
    if firm is None and project is None and cwd is not None:
        firm = _cwd_firm(registry, vault_root, cwd)
    store.kapsam_project, store.kapsam_firma = resolved, firm
    return firm


def companion_filter(store, project=None):
    """text_transform helper for companion files: (name, text) -> text. Identity without a registry."""
    try:
        scope = store_scope(store, project)
    except Exception:
        scope = _fail_closed_scope()
    if scope is None:
        return lambda name, text: text

    def guarded(name, text):
        try:
            return scope.filter_companion(name, text)
        except Exception:
            return WITHHELD_TEXT if name in ("Last-Session.md", "Threads.md") else text

    return guarded


def firm_companion_sections(store, project=None, transform=None):
    """(label, text, name) sections for firmalar/<active>/Threads.md and Kurallar.md, if present."""
    try:
        scope = store_scope(store, project)
    except Exception:
        return []
    directory = scope.firm_directory() if scope is not None else None
    if directory is None:
        return []
    snapshot = store.source_snapshot(["Kurallar.md", "Threads.md"], source_directory=directory,
                                     budget_chars=200000, text_transform=transform)
    return [(f"\n[{record['source']}]\n", record["text"], Path(record["source"]).name)
            for record in snapshot["records"] if record["text"].strip()]
