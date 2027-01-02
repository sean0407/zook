# 衝刺基準（2027-01-02 UTC，雲端 Linux 容器，以 root 執行）

## 環境

| 項目 | 實際值 |
|---|---|
| nproc | 4 |
| 記憶體 | 15 GiB，沒有 swap |
| `python3 -V` | 3.13.18（測試改用 uv 的 3.9.25） |
| `node -v` | v22.24.0 |
| `claude --version` | 2.1.358 |
| `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` | 沒有設定（空的） |

## 單元測試：`$PY scripts/run_tests.py -j 4`

在 `e90df6d`（測試執行器修正＋空模組，還沒有下面六項新測試）上跑。

- 3074 個測試、278 個檔案、794 秒。**19 個檔案失敗（48 個測試）**，單獨重跑仍失敗。
- 同樣 19 個檔案改用 `origin/main`（265ff5b）的程式再跑（執行器用新版）：失敗的測試名稱完全相同，所以不是這次改動造成的。
- 失敗檔案：agy_accounts、browser、check_read、cli_gate、file_quality_347、gate_heredoc、gate_local、gate_perms、gate_scratch、git_commit、grok_quota、knowledge、paths_outputs_57、runtime、scratch_sweep、server_once、skill_names_420、store_safety、worker_file。
- 看得出原因的：沒有 `/usr/bin/security`（agy_accounts）、沒有 CoreGraphics（file_quality_347）、沒有 `/private/tmp`（paths_outputs_57）。這些是 macOS 才有的東西。
- 其他沒有逐一查。推測有些是 root 不受檔案權限限制（例如 git_commit、store_safety），**未驗證**。

衝刺時在這台機器上看單元測試，要和這 19 個檔案比對；macOS 上的結果**未驗證**。

## e2e

- `bash scripts/e2e.sh`（官方做法）：**沒跑成**。鎖定的 Playwright 1.65.1 要 Chromium 1255，下載網站 `cdn.playwright.dev` 被這個環境的網路規則擋掉（403）。
- 補充（不算官方基準）：在暫存資料夾把容器預裝的 Chromium 1243 接成 1255 的路徑，`PLAYWRIGHT_BROWSERS_PATH=<暫存> bash scripts/e2e.sh --trace off`：43 通過、49 秒。沒有改 repo 裡的任何檔案。

## 會失敗的回歸測試：`tests/sprint_regression_test.py`

六項在目前程式上都失敗。修好之前，整套測試會多這一個失敗檔。

| 項目 | 目前實際行為 |
|---|---|
| 復原舊備份後停止同步 | 一般的「還原備份」已經會停；沒停的是對話檔損壞、自動改用舊備份的那條路 |
| 主檔存失敗不留撤回訊息 | 畫面說沒送出，對話檔裡仍留著那則訊息 |
| 外部信件不改派工 | 群組排程由信件觸發時，主旨裡的 `@名字` 會改變誰接工作 |
| 核准期間改名要失效 | 建立排程的卡片等待中，名字換給另一個 Bot，核准後排到那個 Bot |
| 別則附件不能寫 | `zook_workspace_write` 能覆寫別則對話的附件 |
| 寫檔中斷原檔不變 | `zook_workspace_write` 寫到一半失敗，原檔已被截掉 |

情境是照上面的標題和程式現況推斷的（repo、GitHub issue、Notion 搜尋都沒有找到更詳細的描述）。

## 補位演練

10 個背景子代理各執行 `sleep 60`，上限 8。同時最多 8 個，10 個都完成。
第一批 8 個的完成通知是一起到的，第 9、10 個一起補上（之後同時 2 個），沒有演練到「完成一個、立刻補一個」。
