#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SKILL_DIR="$ROOT/.agents/skills/story-studio"

sudo apt-get update
sudo apt-get install -y --no-install-recommends ffmpeg git curl ca-certificates
python -m pip install --user --upgrade pip
python -m pip install --user edge-tts

mkdir -p "$ROOT/.agents/skills"
if [ -d "$SKILL_DIR/.git" ]; then
  git -C "$SKILL_DIR" pull --ff-only
else
  git clone --depth 1 https://github.com/konlu/story-studio.git "$SKILL_DIR"
fi

echo
echo "Story Studio source installed at: $SKILL_DIR"
echo "FFmpeg: $(ffmpeg -version | head -n 1)"
echo "Python: $(python --version)"
echo "Node: $(node --version)"
echo
echo "No paid API keys or paid services were configured."
