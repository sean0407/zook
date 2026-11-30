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
# 瀏覽器不會自動下載；缺的話 Playwright 會說要執行：cd tests/e2e && npx playwright install chromium
exec npx playwright test "$@"
