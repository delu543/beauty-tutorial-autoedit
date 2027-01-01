#!/bin/sh
# Standalone macOS entry point. The installed copy also launches start and resume.
set -eu
umask 077
export PATH="/usr/bin:/bin:/usr/sbin:/sbin"
unset PYTHONHOME PYTHONPATH VIRTUAL_ENV
[ "$(uname -s)" = Darwin ] || { echo "Use scripts/client.py on Linux." >&2; exit 2; }
offline=0
if [ "${1:-}" = --installed ]; then
  for arg in "$@"; do
    [ "$arg" != -- ] || break
    case "$arg" in --offline|resume|recent) offline=1 ;; esac
  done
fi
TOOLS="${CODEX_HOME:-$HOME/.codex}/beauty-tutorial-autoedit/launcher"
case "$TOOLS" in /*) ;; *) echo "Absolute CODEX_HOME needed" >&2; exit 2;; esac
mkdir -p "$TOOLS"
d=$(mktemp -d "$TOOLS/.install.XXXXXXXX")
clean() { rm -f "$d/wheel" "$d/uv" "$d/client.py"; rmdir "$d" 2>/dev/null || true; }
trap clean EXIT
fetch() {
  [ "$offline" = 0 ] || { echo "Offline launcher missing. Repair install online first." >&2; exit 1; }
  /usr/bin/curl -qfsSL --proto '=https' --proto-redir '=https' --retry 3 --max-time 360 --connect-timeout 15 -o "$2" "$1"
}
hash() { /usr/bin/openssl dgst -sha256 "$1" | awk '{print $NF}'; }
ROOT=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)
arch=$(uname -m)
case "$arch" in
 arm64) url='https://files.pythonhosted.org/packages/f5/7d/b618174d8a8216af350398ace03805b2b2df6267b1745abf45556c2fda58/uv-0.9.7-py3-none-macosx_11_0_arm64.whl'
 checksum=0fdbfad5b367e7a3968264af6da5bbfffd4944a90319042f166e8df1a2d9de09 ;;
 x86_64) url='https://files.pythonhosted.org/packages/6f/b7/1b1ff8dfde05e9d27abf29ebf22da48428fe1e16f0b4d65a839bd2211303/uv-0.9.7-py3-none-macosx_10_12_x86_64.whl'
 checksum=1aaf79b4234400e9e2fbf5b50b091726ccbb0b6d4d032edd3dfd4c9673d89dca ;;
 *) echo "Unsupported CPU" >&2; exit 2 ;;
esac
if [ "$offline" = 1 ]; then
  release=$(sed -n 's/^[[:space:]]*"version":[[:space:]]*"\([0-9.]*\)".*/\1/p' "$ROOT/../package.json")
  installed="${XDG_CACHE_HOME:-$HOME/.cache}/beauty-tutorial-autoedit/$release-Darwin-$arch/venv/bin/python"
  if [ -x "$installed" ]; then
    shift
    exec "$installed" -I -B "$ROOT/client.py" "$@"
  fi
fi
export UV_PYTHON_INSTALL_DIR="$TOOLS/python-$arch"
export UV_NO_CONFIG=1
wheel="$TOOLS/uv-$arch-0.9.7.whl"
if ! [ -f "$wheel" ] || [ "$(hash "$wheel")" != "$checksum" ]; then
  echo "Preparing a private Python launcher…"
  fetch "$url" "$d/wheel"
  [ "$(hash "$d/wheel")" = "$checksum" ] || { echo "Invalid uv wheel" >&2; exit 1; }
  mv -f "$d/wheel" "$wheel"
fi
unzip -p "$wheel" 'uv-0.9.7.data/scripts/uv' > "$d/uv"
chmod 700 "$d/uv"
uv="$TOOLS/uv-$arch"
if ! cmp -s "$d/uv" "$uv"; then mv -f "$d/uv" "$uv"; fi
if ! py=$("$uv" python find --no-project --managed-python --offline 3.12.12 2>/dev/null); then
  [ "$offline" = 0 ] || { echo "Offline Python missing. Repair install online first." >&2; exit 1; }
  "$uv" python install --no-bin 3.12.12
  py=$("$uv" python find --no-project --managed-python --offline 3.12.12)
fi
export BEAUTY_PYTHON="$py" BEAUTY_TRANSPORT=archive
if [ "${1:-}" = "--installed" ]; then
  shift
  "$py" -I -B "$ROOT/client.py" "$@"
else
  fetch "https://raw.githubusercontent.com/delu543/beauty-tutorial-autoedit/v1.3.0/scripts/client.py" "$d/client.py"
  [ "$(hash "$d/client.py")" = "d66c72d96052e4b4a9136927bbf6a91449f859459ba820868fda184fc51fbf47" ] || { echo "Unexpected installer. Check the official release." >&2; exit 1; }
  "$py" -I -B "$d/client.py" install "$@"
fi
