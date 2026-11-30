# Godot 4 Cross-Device Automated QA Bot & Cross-AI Fix Handoff Framework

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Godot 4](https://img.shields.io/badge/Godot-4.x-478cbf.svg)](https://godotengine.org)
[![Platform: macOS](https://img.shields.io/badge/Runner-macOS-black.svg)]()

一套可重複套用於任何 **Godot 4 跨平台遊戲（PC / 平板 / 摺疊機 Duo / iPhone 直式＆橫向動態島）** 的 macOS 自動化測試機器人與跨 AI 修復交接規範。

An open-source macOS automated QA playtest bot and cross-AI bug-handoff framework for Godot 4 games, battle-tested on real iPhone Dynamic Island, iPad, Foldable/Duo, and Desktop builds.

---

## 核心特色 / Key Features

1. **12 種跨裝置解析度矩陣（`devices.json`）**
   - **PC**：`1280×720`、`1920×1080`
   - **iPhone 直式**：iPhone SE (`375×667`)、iPhone 15/16 Pro 動態島 (`393×852`, `safe_top=81`)、iPhone 16 Pro Max (`440×956`)
   - **iPhone 橫向（自動旋轉）**：iPhone 15/16 Pro 橫向 (`852×393`, `safe_left=88 / safe_right=44`)、Pro Max 橫向、SE 橫向
   - **摺疊機 / Duo**：外屏直式 (`466×678`)、展開方屏 (`720×720`)
   - **平板**：iPad 直式 (`768×1024`)、iPad 橫式 (`1024×768`)
2. **實戰提煉的 12 種自動偵測器（`godot_addon/qa_bot_base.gd`）**
   - **動態島四邊安全區**（`SAFE_AREA_TOP/BOTTOM/LEFT/RIGHT_CLIP`）
   - **點擊變白字反差偵測**（`LOW_CONTRAST_STATE`：自動切換核取方塊並檢測 5 態 WCAG 對比度）
   - **文字截斷與過小字體**（`TEXT_TRUNCATED` / `TEXT_ELLIPSIS` / `FONT_TOO_SMALL`）
   - **版面超框與執行期報錯**（`OFFSCREEN_X/Y` / `GODOT_RUNTIME_ERROR` / `PROCESS_CRASH`）
   - **萬用隨機狀態機軟鎖探測器**（`run_stateful_softlock_fuzzer`：連續隨機組合 30～50 步正常與極端操作，每步驗證玩家至少仍有 1 條合法推進路徑，自動挖出**尚未遇過的全新未知軟鎖**並記錄完整 `seed`＋操作路徑重現！）
3. **Mac 掛機持續探索模式（`Run-QA-Bot-Continuous.command`）**
   - 預設無時間或輪數上限，按 `Ctrl+C` 手動停止。內建 `caffeinate -i` 防止 Mac 閒置休眠。
   - 第 1 輪跑實機視窗渲染＋青藍動態島安全區＋紅框標註截圖；第 2 輪起背景無頭換隨機種子持續探索新路線，所有問題自動去重彙整至同一資料夾。
4. **集中審核看板＋跨 AI 通用交接檔（`qa_bot_reports/latest/`）**
   - `index.html`：離線互動式看板（篩選、點擊放大標註截圖、勾選「✅ Fix / ⏭ Skip」後一鍵複製待修清單）。
   - **`AI_FIX_HANDOFF.md`**：自動彙整專案現況、必守工程鐵律（`AI_QA_RULES_TEMPLATE.md`）、驗證指令與依根因歸併的待修 Bug 清單，可直接丟給 **Claude Code、Codex、Cursor、Gemini CLI、Antigravity** 立即修復！
5. **附贈可重用 Godot 4 安全區與自動旋轉 Autoload（`godot_addon/layout_safe_area_helper.gd`）**
   - 支援真實手機動態島四邊安全區換算（`safe_top/bottom/left/right`）＋手機直／橫向自動旋轉（PC 上自動歸零、零影響）。

---

## 5 分鐘套用到你的新 Godot 4 遊戲 / Quick Start

### 1. 安裝依賴（macOS）
```bash
python3 -m pip install pillow
```

### 2. 複製設定檔與 Godot 端基底腳本
1. 複製 `qa_config.example.json` 為 `qa_config.json`，填入你的 Godot 執行檔與專案路徑。
2. 將 `godot_addon/qa_bot_base.gd` 與 `godot_addon/qa_bot_example_routes.gd`（及 `qa_bot_runner.tscn`）放進你遊戲專案的 `tests/` 資料夾。
3. （選用）若你的遊戲需要 PC＋手機直／橫自動旋轉與動態島安全區，將 `godot_addon/layout_safe_area_helper.gd` 註冊為名為 `LayoutMode` 的 Autoload。
4. 在你的子類中覆寫 `run_game_routes()` 寫入你遊戲的操作路線與軟鎖不變量檢查。

### 3. 開始跑測試！
```bash
# 單次完整 12 裝置實機截圖巡檢
./Run-QA-Bot.command

# 快速 5 代表裝置（PC + 動態島直式 + 動態島橫向 + Duo + iPad）
./Run-QA-Bot.command --quick

# Mac 持續掛機探索，按 Ctrl+C 停止
./Run-QA-Bot-Continuous.command

# 無頭極速 CI 模式（不開視窗）
python3 run_qa_bot.py --headless
```

### 4. 審核與交給 AI 修復
- 打開 `qa_bot_reports/latest/index.html` 檢視標註截圖並勾選確認要修的項目。
- 或直接讓你的 AI 助手（Claude Code / Codex / Cursor / Gemini CLI / Antigravity）讀取：
  - `qa_bot_reports/latest/AI_FIX_HANDOFF.md`
  - `AI_QA_RULES_TEMPLATE.md`

---

## 專案結構 / Repository Layout
```text
godot-cross-device-qa-bot/
├── devices.json                    # 12 種裝置解析度與四邊動態島安全區設定
├── qa_config.example.json          # 遊戲設定範本（複製為 qa_config.json 使用）
├── run_qa_bot.py                   # macOS 調度器、截圖標註、HTML 看板與 AI_FIX_HANDOFF 產生器
├── AI_QA_RULES_TEMPLATE.md         # 跨 AI 通用工程與 QA 鐵律範本
├── Run-QA-Bot.command              # macOS 單次巡檢雙擊啟動器
├── Run-QA-Bot-Continuous.command   # macOS 防休眠掛機啟動器
└── godot_addon/
    ├── qa_bot_base.gd              # Godot 4 通用 QA 偵測基底類別（extends Node）
    ├── qa_bot_example_routes.gd    # 遊戲路線範例腳本
    ├── qa_bot_runner.tscn          # 測試執行場景
    └── layout_safe_area_helper.gd  # 可重用動態島四邊安全區＋手機自動旋轉 Autoload
```

## 劇情實跑與人物羈絆 / Story Playthroughs

安裝範例 runner 後，可以用虛構資料試跑一輪。相同裝置與種子會選到同一條角色路線。

```bash
python3 run_qa_bot.py --headless --devices=pc_720p --routes=story --seed=20260101 --no-open
```

- 在遊戲自己的 `run_game_routes()` 呼叫 `await run_playthrough("story", step)`。每次 `step(index)` 經由遊戲的正式入口完成一個操作，回傳 `checkpoint`，並可附上 `checks`（檢查名稱對應布林值）與 `npc_event`（人物、事件和選項 ID）。
- 用實際的任務狀態、結緣結果與存讀檔驗證作為檢查。回傳 `status` 為 `continue`、`cleared`、`defeated` 或 `blocked`。正常戰敗會保留結果，檢查失敗或耗盡操作步數會記為中斷並留下種子與檢查點。
- 將 `story` 加入自己的 `default_routes`，或使用 `./Run-QA-Bot-Continuous.command --routes=story` 在每輪換種子。看板可展開最近每個裝置的 20 次實跑檢查點，原始人物事件記在 `issues.json`。指定 `--max-cycles=N` 可做固定輪數的短測。
- 每個 Godot 子進程使用獨立的暫存使用者資料目錄。遊戲端若有自訂存檔位置，仍須讓測試 runner 使用專案的測試存檔設定（例如 `--test-saves`）。可用 `runner_timeout_seconds` 調整單一裝置的執行上限。

## Cycle 1 Narrative, Naming & Continuity Static Audit (Zero-Token)

On **Cycle 1 only**, `narrative_audit.py` inspects the configured Godot project. Later cycles focus on runtime routes.

- **GDScript `%` Format String Safety**: Catches unescaped `%` (e.g. `-5% `) before `%` format operators that would throw runtime `unsupported format character` errors.
- **Item / Card / Relic / NPC Naming Consistency**: Detects duplicate display names across IDs, empty names, and leftover `TODO`/`FIXME` placeholders.
- **Glossary & Terminology Drift**: Configurable via `narrative_rules.json` (`narrative_rules.example.json` included) to flag deprecated terms or inconsistent localization.
- **Story Flag Continuity Graph** scans flag reads and assignments in the configured scripts directory. List flags supplied by save migrations or outside that directory in `external_story_flags` when the auditor cannot see their writers.
- **Hash-Gated Semantic Review Pack**: Exports `NARRATIVE_AUDIT_PROMPT.md` with a SHA-256 fingerprint of your story files so you only spend AI tokens reviewing tone/lore continuity when scripts actually change.
