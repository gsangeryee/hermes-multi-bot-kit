# Hermes 1.0 多 Bot 實戰｜旗旗學 AI

> 搭配完整實測教學影片：[Hermes 1.0 多 Bot 實戰：把 Grok Bot 團隊搬回本地，真的能取代嗎？](https://youtu.be/jhfIBKVUIWE)

在手機交代一次工作，讓 News 整理三則消息、Invest 對照電腦上的觀察清單，最後由主管 Seven 把結果交回來。第一次試跑可以全程用虛構資料，免串接 X。

| 想做的事 | 從這裡開始 | 成功時會看到 |
| --- | --- | --- |
| 用對話設定三個 Bot | [快速設定提示詞](quick-setup-prompts.md) | 三個角色各自回報分工與設定位置 |
| 測試跨 Bot 接力 | [示範觀察清單](demo-portfolio.md) · [派單提示詞](demo-pipeline-prompt.md) | News 完成後 Invest 才開始，最後收到一份有依據的報告 |
| 排查卡片停住、審批或重跑 | [Kanban 排查清單](kanban-checklist.md) | 找到缺少的負責人、前置結果或授權 |
| 看完整晨報範例 | [晨報腳本與操作說明](x-ai-brief/README.md) | 本機產生 Markdown 和 HTML 晨報 |
| 新增常設角色 | [建隊技能](hermes-bot-architect/SKILL.md) | 主管先問四個問題，再提出設定建議 |

## 先跑一次

1. 在 Hermes Desktop 切到 **Bots**。影片把預設主管改名為 Seven，識別名稱仍是 `@hermes`。你可以沿用自己的主管名稱。為 News 和 Invest 各建一份空白 Profile，分別選好可用的模型。
2. 在 **Capabilities → Plugins** 搜尋 `kanban`，啟用內建的 **Kanban (Bundled)**，逐一檢查三個角色的工具權限。先在桌面測試，手機通知另需連線與通知權限。
3. 選一種設定方式。用聊天就依序貼上快速設定提示詞。手動設定則在各自的 **Edit profile → Advanced → SOUL.md** 末尾加入 [Seven](souls/hermes-chief-SOUL.md)、[News](souls/news-SOUL.md)、[Invest](souls/invest-SOUL.md) 的對應內容，保留原有的溝通風格。重複設定時合併同名段落。
4. 把 `demo-portfolio.md` 複製到 Mac 桌面，將派單提示詞的第一段送給主管。如果路徑不同，改成實際位置。只授予 Invest 讀取這份示範檔的權限。
5. 打開看板，核對兩張卡的負責人、前置依賴和結果。完成後再接上自己的晨報。若要重現完整建隊訪談，將 `hermes-bot-architect` 資料夾交給主管，請它依 [快速設定](quick-setup-prompts.md) 匯入並試用。

## 先看一份離線晨報

在解壓縮後的專案根目錄執行以下指令。使用 macOS 或 Linux 與 Python 3.10 以上版本。

```sh
cd x-ai-brief
python3 demo.py
```

示範使用內附資料。要抓自己的 X 清單，請依 [晨報說明](x-ai-brief/README.md) 設定 OpenCLI、登入狀態和清單 ID。實際選題、核對原文與撰寫摘要由 News 負責。先手動跑通，再設定每日排程。

## 資料邊界

空白 Profile 可以避免複製主管的個人資料。檔案存放在本機，使用雲端模型時，送進對話的內容仍可能傳給模型供應商。示範只用虛構資料，請自行確認工具的讀寫範圍與模型的資料處理設定。登入資訊、個人清單、真實持倉與產出的晨報都留在自己的工作目錄。
