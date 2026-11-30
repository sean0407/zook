#!/bin/bash
# 一鍵跑關鍵使用者旅程的瀏覽器測試（tests/e2e，Playwright）。約 30 秒。
#   bash scripts/e2e.sh            全部
#   bash scripts/e2e.sh -g J04     只跑名稱含 J04 的
# 失敗時的截圖與 trace 在 tests/e2e/test-results/；看 trace：cd tests/e2e && npx playwright show-trace <trace.zip>
set -euo pipefail
cd "$(dirname "$0")/../tests/e2e"
command -v node >/dev/null || export PATH="$HOME/.local/bin:$PATH"
command -v node >/dev/null || { echo "找不到 node，請先安裝 Node.js。" >&2; exit 1; }
[ -d node_modules/@playwright/test ] || npm ci --no-audit --no-fund
# Zook 專用的瀏覽器資料夾：別的專案用另一版 Playwright 安裝時，會清掉共用資料夾裡其他版本的瀏覽器（#389）
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$HOME/Library/Caches/zook-playwright}"
# 瀏覽器不自動下載；缺的話印出安裝指令後停下
if ! node -e 'process.exit(require("fs").existsSync(require("@playwright/test").chromium.executablePath()) ? 0 : 1)'; then
  echo "缺少 Playwright 的 Chromium。安裝：cd tests/e2e && PLAYWRIGHT_BROWSERS_PATH=\"$PLAYWRIGHT_BROWSERS_PATH\" npx playwright install chromium" >&2
  exit 1
fi
exec npx playwright test "$@"
