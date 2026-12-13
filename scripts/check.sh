#!/usr/bin/env bash
set -euo pipefail
echo "=== Runtime check ==="
python --version
node --version
git --version
ffmpeg -version | head -n 1
echo
if [ -f ".agents/skills/story-studio/SKILL.md" ]; then
  echo "Story Studio skill: PRESENT"
else
  echo "Story Studio skill: MISSING (run bash scripts/install.sh)"
  exit 1
fi
echo
echo "No API keys are required for text-only writing and storyboard/prompt workflows."
