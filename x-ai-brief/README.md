# 用 News 製作 AI 晨報

先在終端機進入這個資料夾。macOS、Linux 或 WSL 需要 Python 3.10 以上，離線示範只用 Python 標準函式庫。

```bash
python3 demo.py
```

終端機會列出暫存資料夾內的 `daily-brief.html` 和 `daily-brief.md`。開啟 HTML 就能看到一張完整的選題卡。示範用虛構資料，驗證重複貼文合併、引用編號與輸出格式，全程離線。要留存結果，請另存到自己的資料夾。

## 讓 News 跑一次

把整個 `x-ai-brief` 資料夾放進 News 可讀取的技能目錄，保留 [SKILL.md](SKILL.md) 與同層腳本。連線版要有支援 `list-tweets` 與 `search` 的 OpenCLI、已登入 X 的本機瀏覽器，以及支援 `%{json}` 的 curl。先在同一台機器執行以下命令，從自己的清單找出 ID。

```bash
opencli twitter lists -f yaml
```

將下面的數字換成自己的清單 ID，再於同一個終端機執行。

```bash
export AI_BRIEF_X_LIST_ID="123456789"
python3 prepare-brief-inputs.py --dry-run
```

這一步會連線。預設要求最多 200 則清單貼文，另跑 10 組搜尋，每組最多 20 則。先保留 28 小時的緩衝資料，再用同一個截止時間篩選最近 24 小時，合併重複貼文，並讀取 Hacker News。實際筆數看輸出的 `x_unique` 和 `hn`，抓取失敗或不完整的來源列在 `gaps`。試跑資料在 `run` 指向的目錄，正式日報目錄只在正式存檔時更新。

請在 **News 自己的執行環境** 設定相同的清單 ID 與 PATH。開新終端機、用桌面 App 或排程啟動時，可能需要另外設定。再對 News 說：

> 請使用 x-ai-brief 做一次連線試跑。先比較過去 24 小時的 X 和 Hacker News 消息，再用官方原文核對。最多選三題，列出來源缺口，給我這次 HTML 和 Markdown 的本機路徑。

確認結果後，可以要求 News 每天早上 8 點按你指定的時區正式執行，完成後回到 News 對話。排程由 Hermes 管理。執行時主機要開機、能連網，且瀏覽器登入仍有效。

## 手動執行與除錯

Python 負責收集資料、整理索引、下載原文、核對引用和產生檔案。挑題、判斷官方來源、確認原文是否支持結論和撰寫草稿由 News 或你自己完成。

1. 先執行上面的試跑命令。正式存檔時去掉 `--dry-run` 重新開始。將輸出的 `run` 路徑填入 `RUN="/你的完整路徑"`。每次採集都有獨立目錄。
2. 從 `digest-input.json` 挑候選，從 `signal-details.jsonl` 找對應的 `X1` 或 `H數字`。在該目錄建立 `requests.json`，用實際的第一手文件網址和關鍵字取代下列示例。每批可填 1–12 個網址。

   ```json
   [{"url":"https://example.org/release","find":["export","Markdown"]}]
   ```

3. 執行 `python3 fetch-official.py --run "$RUN"`。在 `official.json` 查看 `status`、最後網址及 `excerpt` 的編號。例如 `"refs":{"W1":[2]}` 代表第一份文件中第 2 段摘錄。完整純文字與字元範圍存於 `W1.txt` 和 `W1.json`。
4. 按 [草稿範例](draft.example.json) 建立 `$RUN/draft.json`。每題引用 1–3 份文件，每份引用 1–8 段。B 軌為常青題材。A 軌須另填含時區的 `origin`（48 小時內）和 `template`（A 新模型、B 新工具、C 用法解析）。同日再次製作須補上頂層 `changes`。沒有符合條件的內容時使用 `{"cards":[],"screen":"本輪沒有可核實的新消息"}`。
5. 執行 `python3 build-brief.py --run "$RUN"`。正式存檔限採集開始後 30 分鐘內完成。試跑會印出 `DRY RUN` 和當次輸出目錄。正式版預設存於 `~/ai-topic-brief/YYYY-MM-DD/`，依 UTC+8 分日。零候選時只存篩選紀錄，保留當天已產生的完整報告。

## 設定與資料範圍

| 變數 | 用途 |
| --- | --- |
| `AI_BRIEF_X_LIST_ID` | 連線時必填，僅限數字 |
| `AI_BRIEF_X_LIST_NAME` | 本機顯示用的清單別名，預設為 `Watchlist` |
| `AI_BRIEF_ARCHIVE` | 請選擇自己的專用目錄，預設為 `~/ai-topic-brief` |
| `AI_BRIEF_X_DROPDIR` | 正式採集的 X 快照，預設為存檔目錄下的 `x-drop` |
| `AI_BRIEF_ALLOW_FAKE_IP` | 預設關閉。只有自己的網路使用 Fake-IP 模式時才設為 `1` |

`fetch-x-opencli.py` 可單獨使用，支援 `--skip-search` 與重複指定 `--query`。若想比對更多舊標題，執行 `python3 sync-topic-pool.py /路徑/topic-snapshot.json` 將標題列在終端機，另存成每行一題的 UTF-8 純文字檔，再於採集時加上 `--topics /路徑/標題.txt`。腳本只讀取你指定的本機標題檔。

`runs`、`x-drop` 與每日目錄可能包含貼文全文、清單識別碼及原文快照，請保存在公開儲存庫外。若 News 使用雲端模型，請先確認所選資料適合傳入該模型。產生的 `chat-delivery.md` 是本機摘要檔，腳本本身沒有發送功能。對外分享前請檢查引用與貼文的公開範圍。
