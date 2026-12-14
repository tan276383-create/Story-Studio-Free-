#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# Codespaces may be recreated without the system FFmpeg package. Try the
# standard free Ubuntu package automatically when non-interactive sudo exists.
if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  if command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
    echo "FFmpeg missing; attempting automatic installation from Ubuntu packages..."

    # A stale Yarn apt source can fail signature verification and abort apt
    # update even though Ubuntu's own package indexes are healthy. Temporarily
    # move only Yarn source-list files aside, then restore them on exit.
    YARN_BACKUP="$(mktemp -d)"
    restore_yarn_sources() {
      for saved in "$YARN_BACKUP"/*; do
        [ -e "$saved" ] || continue
        sudo -n mv "$saved" /etc/apt/sources.list.d/
      done
      rmdir "$YARN_BACKUP" 2>/dev/null || true
    }
    shopt -s nullglob
    YARN_FILES=(/etc/apt/sources.list.d/*yarn*)
    shopt -u nullglob
    for source_file in "${YARN_FILES[@]}"; do
      sudo -n mv "$source_file" "$YARN_BACKUP/"
    done
    trap restore_yarn_sources EXIT

    sudo -n apt-get update -qq
    sudo -n apt-get install -y -qq --no-install-recommends ffmpeg
    restore_yarn_sources
    trap - EXIT
  else
    echo "WARNING: FFmpeg/ffprobe missing and automatic installation is unavailable (sudo permission required)."
    echo "If rendering is blocked, run: bash scripts/install.sh"
  fi
fi

# Install the free Edge TTS client automatically when voiceover is enabled.
# This uses the same Python interpreter that runs the production pipeline.
if ! python3 -c 'import edge_tts' >/dev/null 2>&1; then
  echo "edge-tts missing; attempting automatic installation..."
  if python3 -m pip install --user edge-tts >/dev/null; then
    echo "edge-tts installed successfully."
  else
    echo "WARNING: edge-tts could not be installed; continuing without voiceover."
  fi
fi

python3 "$ROOT/scripts/auto_production.py" "$@"
