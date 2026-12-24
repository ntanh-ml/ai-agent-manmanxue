# 分揀線故障診斷 AI Agent 🐌 Fault-diagnosis agent for a sorting line

> **狀態 Status：** 已評分（2026-12-23）。測試集 96 題，Agent 答對 49 題，手寫規則答對 95 題：**規則贏**。Scored on 2026-12-23. On the 96 test cases the agent got 49 right and the hand-written rules 95: **the rules win**.
> **模擬資料，非實廠數據。** 設備、故障和手冊都是為了練習自行編寫的。Simulated data only; the line, the faults and the handbook were written for this exercise.

## 中文

### 這是什麼
一個在自己電腦上執行的診斷助理：讀分揀線每秒一筆的資料，讀警報，查故障手冊，然後交出四樣東西：可能的原因、證據（真的讀到的數字）、下一步檢查什麼，或者「資料不足，不能判斷」。

- 模型是 `qwen3:14b`，用 Ollama 在本機執行，不需要付費 API，資料不離開電腦。
- Agent 只有五個**唯讀**工具。加減、比例，還有「比手冊的範圍高還是低」都由程式算好；模型負責選工具、查手冊、把不正常的項目對應到一個原因，再寫出說明。
- 交件前程式會檢查三件事：有沒有查過手冊那一節、下一步代碼是不是屬於它自己寫的原因、證據的數字是不是真的讀到過。不符合就退回一次，不會透露答案。整個專案沒有任何會控制設備的程式。
- 旁邊放一組**手寫規則**當對照。規則如果比較好，就照實寫。

### 工具
| 工具 | 做什麼 |
|---|---|
| `list_signals` | 時間長度、收到幾筆、哪些訊號沒有接 |
| `overview` | 切成幾段，一個項目一列：數值、手冊的正常範圍，以及每一段是低、正常還是高 |
| `read_signal` | 讀一個訊號，切成幾段，回傳每段的最小、平均、最大或增加量 |
| `read_alarms` | 讀警報和操作紀錄 |
| `search_handbook` | 查故障手冊，回傳最相關的一節（徵兆對照表一開始就在提示詞裡） |

### 怎麼評分（打開測試集之前就寫好並鎖定）
1. **測試集 96 題**：六種故障各 10 題、正常 20 題（包含改速度、暫停、緊急停止、缺料、零星掉包）、資料不足 10 題、手冊裡沒有的故障 6 題。每題 180 秒資料；只有太短的題目是 8–15 秒。
2. **U 組 30 題**：手寫規則完成並凍結之後才設計，分成故障自己恢復、最後才發生、和操作同時發生。這一組是故意挑規則可能比較弱的地方，所以**分開報告，不和 96 題合計**。
3. 主要分數是原因答對的比例，附 95% 信賴區間；和規則用同一批題目，用配對的 McNemar 檢定比較。
4. 另外記錄：正常被說成故障、故障被說成正常、證據的數字是不是工具真的回傳過、下一步代碼對不對、花多少時間。
5. **交件檢查只退回一次。** 沒查過手冊那一節、下一步代碼不屬於自己寫的原因，或證據數字和讀到的不同，程式會退回一次，只說哪裡不合，不透露答案。這會讓「證據數字正確」和「下一步正確」比模型自己做的好看，所以另外報告**第一次交件就全對**的題數。
6. 沒有在 180 秒內交出結果，或格式不對，都算答錯，不重跑。
7. 程式、手冊、提示詞先用 `python evaluate.py --lock` 鎖定，之後才能打開測試集，而且只評一次。提示詞、工具的排列方式和手冊的對照表，只用 38 題的開發集調整，最多三輪。

### 結果
<!-- RESULT_ZH -->
#### 測試集 96 題

| 項目 | Agent | 手寫規則 |
|---|---|---|
| **原因答對** | **49/96（51.0%）** | **95/96（99.0%）** |
| 95% 信賴區間 | 41.2%–60.8% | 94.3%–99.8% |
| 正常被說成故障 | 6/20 | 0/20 |
| 故障被說成正常 | 1/66 | 1/66 |
| 下一步正確 | 47/96 | 95/96 |
| 證據數字正確 | 191/198 | — |
| 第一次交件就全對（沒有被退回） | 33/96 | — |
| 第一次交件的原因答對 | 49/96 | — |
| 第一次交件被退回 | 43/96 | — |
| 沒有交出結果 | 0 | 0 |
| 每題平均時間 | 37.8 s | < 0.1 s |

| 類別 | Agent | 手寫規則 |
|---|---|---|
| 光電卡住 | 0/10 | 10/10 |
| 輸送帶打滑 | 6/10 | 10/10 |
| 推桿變慢 | 10/10 | 10/10 |
| 封包遺失 | 9/10 | 9/10 |
| 計數不一致 | 0/10 | 10/10 |
| 相機燈光變暗 | 10/10 | 10/10 |
| 正常 | 14/20 | 20/20 |
| 資料不足 | 0/10 | 10/10 |
| 手冊沒有的故障 | 0/6 | 6/6 |

配對比較：只有 Agent 答對 0 題，只有規則答對 46 題，McNemar 精確檢定 p < 0.0001。

#### U 組 30 題

| 項目 | Agent | 手寫規則 |
|---|---|---|
| **原因答對** | **15/30（50.0%）** | **20/30（66.7%）** |
| 95% 信賴區間 | 33.2%–66.8% | 48.8%–80.8% |
| 正常被說成故障 | — | — |
| 故障被說成正常 | 1/30 | 4/30 |
| 下一步正確 | 14/30 | 20/30 |
| 證據數字正確 | 68/68 | — |
| 第一次交件就全對（沒有被退回） | 12/30 | — |
| 第一次交件的原因答對 | 15/30 | — |
| 第一次交件被退回 | 11/30 | — |
| 沒有交出結果 | 0 | 0 |
| 每題平均時間 | 39.4 s | < 0.1 s |

| 分組 | Agent | 手寫規則 |
|---|---|---|
| 自己恢復 | 4/10 | 1/10 |
| 最後才發生 | 5/10 | 9/10 |
| 和操作同時 | 6/10 | 10/10 |

配對比較：只有 Agent 答對 4 題，只有規則答對 9 題，McNemar 精確檢定 p = 0.2668。
<!-- /RESULT_ZH -->

### 結果怎麼看
**手寫規則贏，而且差很多。** 測試集裡沒有任何一題是只有 Agent 答對的。在這組模擬資料裡，實際要用的話應該選規則。

- **大多不是讀錯數字，是對應到錯的原因。** 評分之後用 `analyze_errors.py` 比對：答錯的 47 題裡，有 40 題交出來的 `checks` 表每一項都填對了，結論還是錯。
- **退回檢查沒有救回任何一題。** 被退回的 43 題，沒有一題改了原因；模型只是補查手冊，或把下一步代碼改成對得上原因的代碼。
- **最弱的是「承認不知道」。** 資料不足 0/10，手冊沒有的故障 0/6。
- **U 組的差距沒有測試集那麼大。** Agent 15/30，規則 20/30，只有 30 題，p = 0.2668，不能說兩者有差別，也不能說一樣好。故障自己恢復的 10 題，Agent 對 4 題，規則對 1 題，因為規則的大部分條件只看最後 30 秒。
- **答案很穩定，但穩定不等於正確。** 測試集前 20 題再跑兩次，原因完全沒變，三次都是答對 10 題（溫度設為 0）。

### 三個例子
| 題目 | 資料裡的現象 | Agent 的回答 | 判斷 |
|---|---|---|---|
| S010 推桿變慢 | A 推桿行程 785 ms，B 推桿 402 ms（正常 350–450） | 推桿變慢，下一步量氣壓（P1） | 對 |
| S009 計數不一致 | `block_ratio` 是低（0.56），`gate_minus_out` 是高 | 輸送帶打滑。它把「低」寫成「擋光時間變長」，方向相反；這一類 10 題都錯在同一個地方 | 錯 |
| S014 資料不足 | 尾端多出 24 箱，但擋光時間和推桿行程的訊號都沒有接，分不出原因 | 計數不一致。它在表裡寫了「沒有接」，還是硬選了一個原因 | 錯 |

### 學到什麼
可以算清楚的判斷，寫成規則比較準，也比較快。接著試了另一種分工：規則負責判斷原因，模型只負責查手冊和寫說明。**模型還是輸給寫得仔細的固定範本**（54 題全部合格的，16 題對 41 題），做法和結果在 [`v2/`](v2/README.md)。

### 自己跑一次
需要 Python 3.10 以上（只用標準函式庫）、[Ollama](https://ollama.com/)。模型檔約 9.3 GB；這裡測試用的顯示卡是 GTX 1080 Ti（11 GB），顯示記憶體不夠時會用到 CPU，比較慢。

```powershell
python -m unittest discover -s tests          # 不需要模型
python evaluate.py --who rules --set dev      # 手寫規則
ollama pull qwen3:14b
python evaluate.py --who agent --set dev --limit 3
```

GTX 10 系列如果出現 `CUDA error: too many resources requested for launch`，可以改用 Vulkan：

```powershell
powershell -ExecutionPolicy Bypass -File chay_ollama_vulkan.ps1
$env:OLLAMA_URL = 'http://127.0.0.1:11500'
```

### 限制
- **這份考題量的是「會不會照表判斷」，不是「會不會推理」。** 徵兆對照表就寫在提示詞裡，高低也由程式比好。事後用 `table_check.py` 不靠模型、直接照表由上往下比，測試集對 95/96；所以模型只對 49 題，是沒有把給它的表照著做完。U 組照表做是 20/30 或 12/30，看「幾段不正常才算」怎麼解釋，表格本身在這裡就不夠用。
- 故障是程式放進去的，一次只有一種。真實設備的故障會混在一起，訊號也比較亂。
- 模擬器、手冊和規則是同一個專案寫的，所以規則很占便宜。
- 沒有接真實設備，也沒有給維修人員試用過。
- 只測了一個模型、一組提示詞。
- 前兩輪調整時，模型常常比錯大小（例如把 0.31 當成超過 1.07），所以第三輪改由程式比大小。這表示分數裡有一部分是程式的功勞，不全是模型的推理能力。

## English

### What it is
A diagnosis assistant that runs on one PC. It reads one record per second from a sorting line, reads the alarms, looks things up in a fault handbook, and hands back a likely cause, the evidence (numbers it really read), the next thing to check, or "not enough data to tell".

- The model is `qwen3:14b` running locally in Ollama: no paid API, and data never leaves the machine.
- The agent has five **read-only** tools. Code computes the differences and ratios and marks each value as below, within or above the handbook range. The model chooses which tools to call, looks up the handbook, maps the abnormal items to one cause and writes the explanation.
- Before an answer is accepted, code checks that the matching handbook section was read, that the next-step code belongs to the cause it gave, and that every cited number was really returned. A failed check sends the answer back once, without hinting at the right one.
- Nothing in this project can control equipment.
- A set of **hand-written rules** is scored next to it. If the rules do better, the table says so.

### Tools
| Tool | What it does |
|---|---|
| `list_signals` | Duration, number of samples received, signals that are not connected |
| `overview` | Splits the data into segments, one item per row: values, the handbook's normal range, and low / normal / high for each segment |
| `read_signal` | One signal split into segments: minimum, mean, maximum or increase in each |
| `read_alarms` | Alarms and operator actions |
| `search_handbook` | Returns the most relevant handbook section (the symptom table is already in the prompt) |

### How it is scored (written and locked before the test sets were opened)
1. **Test set, 96 cases:** 10 for each of six faults, 20 normal (including speed changes, pauses, emergency stops, no incoming boxes and a few lost packets), 10 with too little data, 6 with a fault that is not in the handbook. Each case is 180 seconds long, except the "too short" ones at 8–15 seconds.
2. **Set U, 30 cases:** designed only after the rules were finished and frozen: faults that recover by themselves, faults that start near the end, and faults that coincide with an operator action. They were picked on purpose where rules might be weak, so they are **reported separately and never added to the 96**.
3. The main score is the share of correct causes with a 95% confidence interval, compared with the rules on the same cases using McNemar's paired test.
4. Also recorded: false alarms, missed faults, whether each cited number was really returned by a tool, whether the next step is right, and time per case.
5. **The checks send an answer back once.** If the agent has not opened the handbook section for its cause, gives a next step that does not belong to that cause, or cites a number it never read, the program returns the answer once and says what does not match, never the solution. This makes "cited numbers" and "next step" look better than the model alone, so the number of cases **right on the first submission** is reported too.
6. No answer within 180 seconds, or a malformed one, counts as wrong and is not retried.
7. Code, handbook and prompt are locked with `python evaluate.py --lock` before the test sets are opened, and each is scored once. The prompt, the layout of the tool output and the symptom table in the handbook were tuned on the 38 development cases only, in at most three rounds.

### Results
<!-- RESULT_EN -->
#### Test set, 96 cases

| Measure | Agent | Rules |
|---|---|---|
| **Correct cause** | **49/96 (51.0%)** | **95/96 (99.0%)** |
| 95% confidence interval | 41.2%–60.8% | 94.3%–99.8% |
| False alarms on normal cases | 6/20 | 0/20 |
| Faults called normal | 1/66 | 1/66 |
| Right next step | 47/96 | 95/96 |
| Cited numbers that are real | 191/198 | — |
| Right on the first submission, not sent back | 33/96 | — |
| Correct cause in the first submission | 49/96 | — |
| First answer sent back by the checks | 43/96 | — |
| No answer | 0 | 0 |
| Mean time per case | 37.8 s | < 0.1 s |

| Class | Agent | Rules |
|---|---|---|
| Sensor stuck | 0/10 | 10/10 |
| Belt slip | 6/10 | 10/10 |
| Slow pusher | 10/10 | 10/10 |
| Packet loss | 9/10 | 9/10 |
| Count mismatch | 0/10 | 10/10 |
| Dark camera | 10/10 | 10/10 |
| Normal | 14/20 | 20/20 |
| Not enough data | 0/10 | 10/10 |
| Fault not in handbook | 0/6 | 6/6 |

Paired comparison: only the agent was right in 0 cases, only the rules in 46; exact McNemar p < 0.0001.

#### Set U, 30 cases

| Measure | Agent | Rules |
|---|---|---|
| **Correct cause** | **15/30 (50.0%)** | **20/30 (66.7%)** |
| 95% confidence interval | 33.2%–66.8% | 48.8%–80.8% |
| False alarms on normal cases | — | — |
| Faults called normal | 1/30 | 4/30 |
| Right next step | 14/30 | 20/30 |
| Cited numbers that are real | 68/68 | — |
| Right on the first submission, not sent back | 12/30 | — |
| Correct cause in the first submission | 15/30 | — |
| First answer sent back by the checks | 11/30 | — |
| No answer | 0 | 0 |
| Mean time per case | 39.4 s | < 0.1 s |

| Group | Agent | Rules |
|---|---|---|
| Recovers by itself | 4/10 | 1/10 |
| Starts near the end | 5/10 | 9/10 |
| With operator action | 6/10 | 10/10 |

Paired comparison: only the agent was right in 4 cases, only the rules in 9; exact McNemar p = 0.2668.
<!-- /RESULT_EN -->

### Reading the results
**The hand-written rules win, by a wide margin.** There is no test case that only the agent got right. On this simulated data, the rules are the ones to use.

- **Most errors are not misread numbers but the wrong cause.** Checked after scoring with `analyze_errors.py`: in 40 of the 47 wrong answers, every entry in the submitted `checks` table was correct and the conclusion was still wrong.
- **Sending answers back rescued nothing.** Of the 43 answers returned, none changed its cause; the model only read the missing handbook section or corrected the next-step code.
- **It is weakest at admitting it does not know:** 0/10 on "not enough data" and 0/6 on faults that are not in the handbook.
- **The gap is smaller on set U:** 15/30 against 20/30. With 30 cases and p = 0.2668 this shows neither a difference nor equality. On the 10 faults that recover by themselves the agent got 4 and the rules 1, because most of the rules only look at the last 30 seconds.
- **Stable is not the same as correct.** The first 20 test cases were run two more times: no cause changed, and all three runs got 10 right (temperature 0).

### Three cases
| Case | What the data shows | Agent's answer | Verdict |
|---|---|---|---|
| S010 slow pusher | Pusher A stroke 785 ms, pusher B 402 ms (normal 350–450) | Slow pusher, next step: measure air pressure (P1) | Right |
| S009 count mismatch | `block_ratio` low (0.56), `gate_minus_out` high | Belt slip. It described "low" as "blocked for longer", which is the opposite; all 10 cases of this class fail at the same point | Wrong |
| S014 not enough data | 24 extra boxes at the end, but the blocking-time and pusher signals are not connected, so the cause cannot be told | Count mismatch. It wrote "not connected" in the table and still picked a cause | Wrong |

### What I learned
Decisions that can be computed are more accurate and faster as rules. I then tried another split: the rules decide the cause, and the model only looks up the handbook and writes the explanation. **The model still lost to a careful fixed template** (16 of 54 cases fully passed, against 41); method and results are in [`v2/`](v2/README.md).

### Run it yourself
You need Python 3.10 or later (standard library only) and [Ollama](https://ollama.com/). The model file is about 9.3 GB; these tests ran on a GTX 1080 Ti with 11 GB. With less video memory part of it runs on the CPU and is slower.

```powershell
python -m unittest discover -s tests          # no model needed
python evaluate.py --who rules --set dev      # hand-written rules
ollama pull qwen3:14b
python evaluate.py --who agent --set dev --limit 3
```

If a GTX 10-series card reports `CUDA error: too many resources requested for launch`, use Vulkan instead:

```powershell
powershell -ExecutionPolicy Bypass -File chay_ollama_vulkan.ps1
$env:OLLAMA_URL = 'http://127.0.0.1:11500'
```

### Limits
- **This test measures whether the model can follow a table, not whether it can reason.** The symptom table is in the prompt and code has already marked each value high or low. Checked after scoring with `table_check.py`: applying the table mechanically, without a model, gets 95/96 on the test set, so the 49 means the model did not carry out the table it was given. On set U the table gives 20/30 or 12/30, depending on how many abnormal segments are required, so there the table itself falls short.
- Faults are injected by code, one at a time. Real faults overlap and real signals are messier.
- The simulator, the handbook and the rules come from the same project, which strongly favours the rules.
- It has never been connected to real equipment or tried by maintenance staff.
- One model and one prompt were tested.
- In the first two tuning rounds the model often compared numbers the wrong way (reading 0.31 as above 1.07, for example), so in the third round that comparison was moved into code. Part of the score is therefore the code's work, not the model's reasoning.

## 檔案 Files
| 檔案 | 內容 |
|---|---|
| `sorter_sim.py` | 分揀線模擬器（工業物聯網圖解 實作 05）The simulator from the IIoT series |
| `sorter_faults.py` | 感測訊號、預設故障、題庫 Sensor signals, injected faults, case sets |
| `tools.py`, `handbook/handbook.md` | 唯讀工具和故障手冊 Read-only tools and the fault handbook |
| `rules.py` | 手寫規則 Hand-written rules |
| `agent.py` | 呼叫工具的迴圈 The tool-calling loop |
| `evaluate.py`, `make_report.py`, `analyze_errors.py` | 評分、產生結果表、錯誤分析 Scoring, result tables, error analysis |
| `table_check.py` | 事後補充：不用模型，直接照表判斷 Added after scoring: the table applied without a model |
| `tests/` | 自動測試（不需要模型）Automated tests, no model needed |
| `v2/` | 第二版：規則判斷、模型寫說明 Version 2: rules decide, the model explains |

程式、手冊與說明都有 AI 協助製作。授權：MIT。Code, handbook and text were made with AI assistance. License: MIT.
