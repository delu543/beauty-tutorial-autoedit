#!/bin/sh
# Even dirname must work when launched from a GUI with PATH unset or empty.
export PATH="${PATH:+$PATH:}/usr/bin:/bin"
. "$(dirname "$0")/env.sh"
cd "$ROOT"
case "${1:-}" in
 --check)
    if [ ! -x "$PY" ]; then echo 'FAIL · independent Python missing, run scripts/setup.sh' >&2; exit 1; fi
    exec "$PY" -I -B scripts/environment.py --check ;;
 "") ;;
 *) echo 'usage: scripts/setup.sh [--check]' >&2; exit 2 ;;
esac
# During install search the venv and media fallback before any previously
# pinned host binary, so a broken/incompatible link can be repaired.
export PATH="$BEAUTY_HOME/bin:$BEAUTY_HOME/venv/bin:$PATH"
mkdir -p "$BEAUTY_HOME/bin"
if [ ! -x "$PY" ]; then
    py=""
    for x in "${BEAUTY_PYTHON:-python3.12}" python3.12 python3.11 python3; do
        if "$x" -c 'import sys; sys.exit(sys.version_info[:2] not in ((3,11),(3,12)))' 2>/dev/null; then py="$x"; break; fi
    done
    if [ -z "$py" ] || ! "$py" -m venv "$BEAUTY_HOME/venv"; then
        if ! command -v uv >/dev/null; then
            python3 -m pip install --target "$BEAUTY_HOME/bootstrap" 'uv==0.9.7' || { echo 'Install uv or Python 3.12 with venv and retry.' >&2; exit 1; }
            export PATH="$BEAUTY_HOME/bootstrap/bin:$PATH"
        fi
        uv venv --seed --python 3.12 "$BEAUTY_HOME/venv"
    fi
fi
"$PY" -I -m pip install --quiet --only-binary=:all: -r requirements.txt
if ! node -e 'process.exit(Number(process.versions.node.split(".")[0])<20?1:0)' 2>/dev/null || ! npm -v >/dev/null 2>&1; then
    "$PY" -m pip install --quiet 'nodejs-wheel==22.20.0'
    hash -r
fi
mkdir -p "$BEAUTY_HOME/node"
cp package.json package-lock.json "$BEAUTY_HOME/node/"
npm ci --include=optional --prefix "$BEAUTY_HOME/node" --ignore-scripts --no-fund --no-audit
if ! ffmpeg -hide_banner -filters 2>/dev/null | grep -q ' zscale ' || ! ffmpeg -hide_banner -filters 2>/dev/null | grep -q ' tonemap ' || ! ffmpeg -hide_banner -h full 2>/dev/null | grep -q -- "-fps_mode" || ! ffprobe -version >/dev/null 2>&1 || ! ffmpeg -hide_banner -encoders 2>/dev/null | grep -q libx264; then
    "$PY" -m pip install --quiet --only-binary=:all: 'imageio-ffmpeg==0.6.0'
    "$PY" -I -B scripts/environment.py --media
    hash -r
fi
if ! node scripts/browser.cjs --probe >/dev/null 2>&1; then
    node "$NODE_PATH/playwright/cli.js" install chromium --only-shell || echo "Trying Chrome for Testing"
    if ! node scripts/browser.cjs --probe >/dev/null 2>&1; then
        npm exec --yes --package=@puppeteer/browsers@2.10.13 -- browsers install chrome-headless-shell@stable --path "$BEAUTY_HOME/chrome"
    fi
fi
"$PY" -I -B scripts/environment.py --install
# Cross the same clean PATH boundary as a GUI before reporting success.
exec env PATH=/usr/bin:/bin "$ROOT/scripts/setup.sh" --check
