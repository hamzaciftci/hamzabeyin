#!/usr/bin/env bash
# HamzaBeyin: second-device (macOS / Linux) setup from the fork and the private vault repository.
#
#   bash scripts/hb_mac_kurulum.sh --uzak https://github.com/<kullanici>/<private-vault>.git \
#        [--vault ~/HamzaBeyin] [--kaynak ~/Developer/hamzabeyin] [--proje-koku ~/Projeler] \
#        [--uzak-surumu-al] [--onayla-gizlilik] [--kaynak-guncelleme-yok]
#
# Steps (each one is safe to rerun):
#   1. checks python3 (3.11+) and git;
#   2. clones or fast-forwards the HamzaBeyin source (the public fork) into --kaynak;
#   3. installs HamzaBeyin into an empty or existing --vault folder (never inside iCloud/OneDrive);
#   4. connects the vault to the private repository (hb senkron kur) and pulls it (hb senkron);
#      files the install wrote that differ from the remote are listed and nothing is pushed until
#      they are reviewed; --uzak-surumu-al keeps the remote version of exactly those files;
#   5. optionally installs the Claude/Codex global bridges for --proje-koku;
#   6. runs hb cihaz kontrol.
# PYTHON overrides the interpreter (default python3). Nothing is deleted.
set -euo pipefail

PY="${PYTHON:-python3}"
FORK="https://github.com/hamzaciftci/hamzabeyin.git"
KAYNAK="$HOME/Developer/hamzabeyin"
VAULT="$HOME/HamzaBeyin"
UZAK=""
KOK=""
UZAK_SURUMU=0
GUNCELLE=1
GIZLILIK=()

while [ $# -gt 0 ]; do
  case "$1" in
    --uzak) UZAK="$2"; shift 2 ;;
    --vault) VAULT="$2"; shift 2 ;;
    --kaynak) KAYNAK="$2"; shift 2 ;;
    --proje-koku) KOK="$2"; shift 2 ;;
    --uzak-surumu-al) UZAK_SURUMU=1; shift ;;
    --kaynak-guncelleme-yok) GUNCELLE=0; shift ;;
    --onayla-gizlilik) GIZLILIK=(--onayla-gizlilik); shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "hb-mac: bilinmeyen secenek: $1" >&2; exit 2 ;;
  esac
done

adim() { printf '\n== %s\n' "$*"; }
hata() { echo "hb-mac: $*" >&2; exit 1; }

[ -n "$UZAK" ] || hata "--uzak (private vault deposu) zorunlu"

adim "1/6 Gereksinimler"
command -v git >/dev/null || hata "git yok (macOS: xcode-select --install)"
command -v "$PY" >/dev/null || hata "$PY yok (macOS: brew install python@3.12)"
"$PY" - <<'PYEOF' || hata "Python 3.11 veya ustu gerekli"
import sys
sys.exit(0 if sys.version_info >= (3, 11) else 1)
PYEOF
echo "python: $("$PY" --version 2>&1), git: $(git --version)"

adim "2/6 Kaynak kod: $KAYNAK"
if [ ! -e "$KAYNAK" ]; then
  mkdir -p "$(dirname "$KAYNAK")"
  git clone --quiet "$FORK" "$KAYNAK"
fi
if [ -d "$KAYNAK/.git" ] && [ "$GUNCELLE" -eq 1 ]; then
  # Install the latest release tag, never an unreleased commit of main: the stamped version then
  # matches the published (signed) package and later `beyin.py update` runs keep working.
  [ -z "$(git -C "$KAYNAK" status --porcelain --untracked-files=no)" ] \
    || hata "$KAYNAK icinde commit edilmemis degisiklik var; once onlari ele al"
  git -C "$KAYNAK" fetch --quiet --tags origin || hata "kaynak depo guncellenemedi"
  ETIKET="$(git -C "$KAYNAK" tag --list 'v[0-9]*.[0-9]*.[0-9]*' --sort=-v:refname | head -n 1)"
  [ -n "$ETIKET" ] || hata "kaynak depoda release etiketi yok"
  git -C "$KAYNAK" -c advice.detachedHead=false checkout --quiet "$ETIKET" || hata "$ETIKET etiketine gecilemedi"
  echo "etiket: $ETIKET"
elif [ -f "$KAYNAK/scripts/install_v3.py" ]; then
  echo "kaynak klasoru oldugu gibi kullaniliyor"
else
  hata "$KAYNAK bir HamzaBeyin kaynak klasoru degil"
fi
SURUM="$(tr -d '[:space:]' < "$KAYNAK/VERSION")"
echo "surum: $SURUM"

adim "3/6 Kurulum: $VAULT"
case "$VAULT" in
  *"Mobile Documents"*|*CloudStorage*|*OneDrive*|*Dropbox*|*"Google Drive"*)
    hata "vault bir senkron klasorunde olamaz (git ile eslenir): $VAULT" ;;
esac
mkdir -p "$VAULT"
"$PY" "$KAYNAK/scripts/install_v3.py" --vault "$VAULT" --version "$SURUM" >/dev/null
echo "kuruldu"

adim "4/6 Private senkron"
cd "$VAULT"
KUR_CIKTI="$("$PY" beyin.py hb senkron kur --uzak "$UZAK" ${GIZLILIK[@]+"${GIZLILIK[@]}"})" || { echo "$KUR_CIKTI"; hata "hb senkron kur basarisiz"; }
echo "$KUR_CIKTI"
set +e
SENKRON="$("$PY" beyin.py hb senkron)"; KOD=$?
set -e
if [ "$KOD" -eq 3 ] && [ "$UZAK_SURUMU" -eq 1 ]; then
  echo "inceleme bekleyen dosyalarda uzak surum aliniyor"
  KUR_CIKTI="$KUR_CIKTI" SENKRON="$SENKRON" "$PY" - "$VAULT" <<'PYEOF'
import json, os, subprocess, sys
# git_dir comes from "hb senkron kur", the file list from the refused "hb senkron" (status: inceleme).
git_dir = json.loads(os.environ['KUR_CIKTI'])['git_dir']
files = json.loads(os.environ['SENKRON']).get('yerel_farkli_dosyalar') or []
if files:
    subprocess.run(['git', '--git-dir', git_dir, '--work-tree', sys.argv[1], 'checkout', '--', *files], check=True)
print('uzak surume donen dosya:', len(files))
PYEOF
  set +e
  SENKRON="$("$PY" beyin.py hb senkron)"; KOD=$?
  set -e
fi
echo "$SENKRON"
if [ "$KOD" -eq 3 ]; then
  echo "Inceleme bekleyen dosyalar var; hicbir sey gonderilmedi. Ayrinti: docs/hamzabeyin/CIHAZLAR.md"
  echo "Uzak surumu almak icin betigi --uzak-surumu-al ile yeniden calistir."
  exit 3
fi
[ "$KOD" -eq 0 ] || hata "hb senkron basarisiz (cikis $KOD)"

adim "5/6 Istemci kopruleri"
if [ -n "$KOK" ]; then
  mkdir -p "$KOK"
  "$PY" beyin.py bridge --harness claude --install --project-root "$KOK" >/dev/null \
    && echo "claude koprusu kuruldu" || echo "UYARI: claude koprusu kurulamadi (beyin.py bridge --harness claude --install)" >&2
  if command -v codex >/dev/null; then
    "$PY" beyin.py bridge --harness codex --install --project-root "$KOK" >/dev/null \
      && echo "codex koprusu kuruldu" || echo "UYARI: codex koprusu kurulamadi (beyin.py bridge --harness codex --install)" >&2
  else
    echo "codex yok; atlandi"
  fi
else
  echo "--proje-koku verilmedi; atlandi"
fi

adim "6/6 Cihaz kontrolu"
"$PY" beyin.py hb cihaz kontrol
echo
echo "Tamam. Gunluk kullanim: calismaya baslarken ve bitirirken 'python3 beyin.py hb senkron'."
