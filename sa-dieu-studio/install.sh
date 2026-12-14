#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP="$ROOT/app"
REPO="https://github.com/wormsun/FunnyAnimationAssitant.git"

if [ ! -d "$APP/.git" ]; then
  if [ -e "$APP" ]; then
    echo "Thư mục $APP đã tồn tại nhưng không phải bản clone git. Dừng để tránh ghi đè."
    exit 1
  fi
  git clone --depth 1 "$REPO" "$APP"
else
  echo "Đã có source app; giữ nguyên để không ghi đè thay đổi của anh."
fi

mkdir -p "$APP/src"
cp "$ROOT/mobile-overrides.css" "$APP/src/mobile-overrides.css"
cp "$ROOT/pwa-register.ts" "$APP/src/pwa-register.ts"
cp "$ROOT/manifest.webmanifest" "$APP/public/manifest.webmanifest"
cp "$ROOT/sw.js" "$APP/public/sw.js"

MAIN="$APP/src/main.ts"
if ! grep -q "mobile-overrides.css" "$MAIN"; then
  printf "\nimport './mobile-overrides.css'\nimport './pwa-register'\n" >> "$MAIN"
fi

if ! grep -q 'manifest.webmanifest' "$APP/index.html"; then
  sed -i 's#</head>#  <link rel="manifest" href="/manifest.webmanifest">\n  <meta name="theme-color" content="#111827">\n</head>#' "$APP/index.html"
fi

cd "$APP"
npm install
echo
echo "Đã chuẩn bị source. Chạy:"
echo "cd sa-dieu-studio/app && npm run dev -- --host 0.0.0.0"
