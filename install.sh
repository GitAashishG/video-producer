#!/usr/bin/env bash
# video-producer installer (idempotent). Cost-insensitive, quality-biased.
set -euo pipefail
HOME_DIR="${VIDEO_PRODUCER_HOME:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
cd "$HOME_DIR"
echo "==> video-producer install ($HOME_DIR)"

# 1. brew tools
echo "==> Homebrew tools"
brew_pkgs=(ffmpeg whisper-cpp espeak-ng tesseract)
for p in "${brew_pkgs[@]}"; do
  if brew list "$p" >/dev/null 2>&1; then echo "  [ok] $p"; else echo "  [install] $p"; brew install "$p"; fi
done
brew upgrade ffmpeg >/dev/null 2>&1 || true   # best-effort: drawtext/libass if available

# 2. python venv
if [ ! -x "venv/bin/python" ]; then
  echo "==> venv (python3.13)"; python3.13 -m venv venv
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

# 5. health check
echo "==> doctor"
"$HOME/.local/bin/vid" doctor || true
echo "==> done. Heavy models on demand: vid install whisper-large"
