#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Codespaces may be recreated without the system FFmpeg package. Try the
# standard free Ubuntu package automatically when non-interactive sudo exists.
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  if command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
    echo "FFmpeg missing; attempting automatic installation from Ubuntu packages..."
    sudo -n apt-get update -qq
    sudo -n apt-get install -y -qq --no-install-recommends ffmpeg
  else
    echo "WARNING: FFmpeg/ffprobe missing and automatic installation is unavailable (sudo permission required)."
    echo "If rendering is blocked, run: bash scripts/install.sh"
  fi
fi

python3 "$ROOT/scripts/auto_production.py" "$@"
