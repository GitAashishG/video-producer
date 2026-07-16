#!/usr/bin/env bash
# video-producer installer (idempotent). Cost-insensitive, quality-biased.
set -euo pipefail
HOME_DIR="${VIDEO_PRODUCER_HOME:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
cd "$HOME_DIR"
echo "==> video-producer install ($HOME_DIR)"

# 0. prerequisites
if ! command -v brew >/dev/null 2>&1; then
  echo "ERROR: Homebrew is required but not found." >&2
  echo "       Install it from https://brew.sh then re-run this script." >&2
  exit 1
fi

# 1. brew tools
echo "==> Homebrew tools"
brew_pkgs=(ffmpeg whisper-cpp espeak-ng tesseract)
for p in "${brew_pkgs[@]}"; do
  if brew list "$p" >/dev/null 2>&1; then echo "  [ok] $p"; else echo "  [install] $p"; brew install "$p"; fi
done
brew upgrade ffmpeg >/dev/null 2>&1 || true   # best-effort: drawtext/libass if available

# 2. python venv (needs Python >= 3.11; prefer the newest available)
if [ ! -x "venv/bin/python" ]; then
  PYBIN=""
  for cand in python3.13 python3.12 python3.11 python3; do
    command -v "$cand" >/dev/null 2>&1 || continue
    if "$cand" -c 'import sys; sys.exit(0 if sys.version_info[:2] >= (3, 11) else 1)' 2>/dev/null; then
      PYBIN="$cand"; break
    fi
  done
  if [ -z "$PYBIN" ]; then
    echo "ERROR: need Python >= 3.11 (tried python3.13/3.12/3.11/python3)." >&2
    echo "       Install one, e.g. 'brew install python@3.13', then re-run." >&2
    exit 1
  fi
  echo "==> venv ($PYBIN $("$PYBIN" -V 2>&1 | awk '{print $2}'))"; "$PYBIN" -m venv venv
fi
echo "==> python deps"
./venv/bin/python -m pip install -q --upgrade pip
./venv/bin/python -m pip install -q -r requirements.txt

# 3. models (default tier)
mkdir -p models/kokoro
fetch() { # name url dest
  if [ -f "$3" ]; then echo "  [ok] $1"; else echo "  [fetch] $1"; curl -L --fail -o "$3" "$2"; fi
}
fetch whisper-small "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small.en.bin" "models/ggml-small.en.bin"
fetch kokoro "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx" "models/kokoro/kokoro-v1.0.onnx"
fetch voices "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin" "models/kokoro/voices-v1.0.bin"

# 4. link CLI
mkdir -p "$HOME/.local/bin"
chmod +x bin/vid
ln -sf "$HOME_DIR/bin/vid" "$HOME/.local/bin/vid"
echo "==> linked vid -> $HOME/.local/bin/vid"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) : ;;
  *) echo "NOTE: $HOME/.local/bin is not on your PATH. Add it so 'vid' is found:"
     echo "      echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.zshrc && exec zsh" ;;
esac

# 4b. install the Copilot skill (repo is the source of truth)
SKILL_SRC="$HOME_DIR/skill"
SKILL_DST="$HOME/.copilot/skills/video-producer"
if [ -d "$SKILL_SRC" ]; then
  mkdir -p "$(dirname "$SKILL_DST")"
  rm -rf "$SKILL_DST"
  cp -R "$SKILL_SRC" "$SKILL_DST"
  echo "==> installed Copilot skill -> $SKILL_DST"
else
  echo "NOTE: no skill/ dir at $SKILL_SRC; skipping Copilot skill install."
fi

# 5. health check
echo "==> doctor"
"$HOME/.local/bin/vid" doctor || true
echo "==> done. Heavy models on demand: vid install whisper-large"
