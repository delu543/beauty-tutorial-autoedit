# Sourced by the POSIX entry points.
set -eu
SCRIPT_DIR=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd)
ROOT=$(CDPATH= cd -P -- "$SCRIPT_DIR/.." && pwd)
# One dependency cache per release protects running edits during an upgrade.
RELEASE=$(sed -n 's/^[[:space:]]*"version":[[:space:]]*"\([0-9.]*\)".*/\1/p' "$ROOT/package.json")
[ -n "$RELEASE" ] || { echo 'Missing release' >&2; exit 1; }
BEAUTY_HOME=${BEAUTY_HOME:-"${XDG_CACHE_HOME:-$HOME/.cache}/beauty-tutorial-autoedit/$RELEASE-$(uname -s)-$(uname -m)"}
case "$BEAUTY_HOME" in /*) ;; *) echo "BEAUTY_HOME must be absolute" >&2; exit 2;; esac
case "$BEAUTY_HOME/" in "$ROOT/"*) echo "Keep the runtime outside the repository." >&2; exit 2;; esac
export BEAUTY_HOME
unset PYTHONPATH PYTHONHOME NODE_OPTIONS
PY="$BEAUTY_HOME/venv/bin/python"
# Use vetted tool links first, then the release's own binaries. The last directories
# help with first install or repair without executing shell profiles.
TOOLS="$BEAUTY_HOME/toolchain"
export PATH="$TOOLS:$BEAUTY_HOME/bin:$BEAUTY_HOME/venv/bin:$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$HOME/.linuxbrew/bin:/usr/sbin:/sbin"
export NODE_PATH="$BEAUTY_HOME/node/node_modules"
if [ -z "${BEAUTY_CHROME:-}" ] && [ -x "$TOOLS/browser" ]; then
    export BEAUTY_CHROME="$TOOLS/browser"
fi
export PLAYWRIGHT_BROWSERS_PATH="$BEAUTY_HOME/browsers" HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 PYTHONNOUSERSITE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
umask 077
