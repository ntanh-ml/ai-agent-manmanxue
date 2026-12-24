# 第二版：規則判斷原因，模型只寫說明 · Version 2: rules decide, the model only explains

> **結果（2026-12-23）：** 模型寫的說明輸給寫得仔細的固定範本。54 題裡全部合格的，模型 16 題，範本 41 題。
> **Result:** the explanations written by the model lost to a carefully written template: 16 of 54 cases fully passed, against 41.
> **模擬資料，非實廠數據。** Simulated data only.

## 中文

### 要回答的問題
第一版的結論是「原因交給規則判斷比較準」。那麼語言模型還能做什麼？這一版把工作分開：`rules.py` 決定原因，`qwen3:14b` 只負責查手冊，寫一段給維修人員看的說明。

比較對象有兩個，都不用語言模型：
- **T 基本範本**：把原因、數字、下一步填進固定句子。
- **T+ 仔細的範本**：再加上「哪些數字和這個原因對不上」，以及操作員備註的簡單比對。

模型要有價值，就得比 T+ 好，不是只比 T 好。

### 怎麼評分（執行前寫好並鎖定）
每題檢查六項，全部由程式比對：

| | 檢查什麼 |
|---|---|
| K1 | 數字和高低方向正確 |
| K2 | 檢查步驟來自手冊，而且屬於這個原因 |
| K3 | 沒有寫出資料裡沒有的事 |
| K4 | 該寫的重點有寫到 |
| K5 | 資料和原因對不上時，有說出來 |
| K6 | 正確處理操作員的備註（有關就用，無關就不要用） |

- 「沒有寫錯」＝ K1–K3 都通過；「全部合格」＝六項都通過。
- 開發集 18 題，提示詞最多調整三輪。另外用 18 題檢查評分程式本身，找出四題被誤判，修正後才鎖定。
- 測試集 54 題只評一次。評分後，由沒有寫過評分程式的另一個 AI 讀完模型的 54 份說明，看程式有沒有判錯。

### 結果：測試集 54 題

| 項目 | 模型（程式評分） | 模型（逐題閱讀後） | 仔細的範本 T+ | 基本範本 T |
|---|---|---|---|---|
| K1 數字和方向 | 47 | 43 | 54 | 54 |
| K2 檢查步驟 | 44 | 44 | 54 | 54 |
| K3 沒有多寫 | 46 | 48 | 54 | 54 |
| K4 重點齊全 | 46 | 44 | 54 | 54 |
| K5 說出對不上的地方 | 33 | 33 | 54 | 40 |
| K6 操作員備註 | 26 | 26 | 41 | 40 |
| 沒有寫錯（K1–K3） | 36 | 34 | 54 | 54 |
| **全部合格** | **16（29.6%）** | **14（25.9%）** | **41（75.9%）** | **28（51.9%）** |
| 每題平均時間 | 32 s | — | < 0.1 s | < 0.1 s |

全部合格的 95% 信賴區間：模型 19.1%–42.8%，T+ 63.1%–85.4%。和 T+ 配對比較，只有模型合格 3 題，只有 T+ 合格 28 題，McNemar 精確檢定 p < 0.0001。逐題閱讀後的分數也得到同樣的結論。

### 怎麼看這個結果
- **在這組題目上，幾十行固定句子就夠了，而且不會寫錯數字。**
- **模型會替規則圓場。** 有 14 題的資料和規則給的原因對不上，模型只在 3 題說出來。T034 甚至用打滑的徵兆去排除打滑，而那正是真正的故障。
- **模型讀得懂一部分備註，但也常常硬接。** 備註真的有關的 14 題，它對 7 題，T+ 只對 1 題；備註無關的 40 題，它有 21 題判斷錯。這是看過結果之後才拆開看的，題數也少，只能當成下一次的題目。
- **寫得通順不代表寫對。** 54 份說明裡有 18 份至少有一處和資料或手冊不符。

### 限制
- 模擬器、範本、題目和評分程式都出自同一個專案，對範本有利。操作員備註也是編寫的，不是現場的話。
- 評分只看對錯，沒有量「好不好讀」。
- 逐題閱讀的也是 AI，只有一位。
- T 和 T+ 有一句「和手冊的六種故障都對不上」，在 5 題裡說得太滿，評分程式沒有抓到。把這 5 題都算不合格，模型還是輸。
- 只測一個模型、一組提示詞。

### 自己跑一次
```powershell
cd v2
python -m unittest discover -s tests       # 不需要模型
python run.py --who plus --set dev         # 仔細的範本，結果寫進 results/
python run.py --who model --set dev        # 需要 Ollama 和 qwen3:14b
python run.py --report dev                 # 印出開發集分數；test 是已存的測試結果
```

## English

### The question
Version 1 showed that hand-written rules find the cause better than the agent. So what is left for a language model? Here `rules.py` decides the cause, and `qwen3:14b` only reads the handbook and writes a short explanation for maintenance staff.

It is compared with two baselines that use no language model: **T**, a basic template that fills in the cause, numbers and next step, and **T+**, a careful template that also lists readings the cause does not explain and does simple matching on the operator's note. To be worth using, the model has to beat T+, not just T.

### Scoring, written and locked in advance
Code checks six things per case: K1 numbers and direction, K2 steps that belong to this cause, K3 nothing unsupported, K4 key points present, K5 says so when the data does not fit the cause, K6 handles the operator's note correctly. "No errors" means K1–K3; "fully passed" means all six.

The prompt was tuned on 18 development cases in at most three rounds. Another 18 cases were used to check the scorer itself; it had wrongly failed four of them and was fixed before locking. The 54 test cases were scored once. Afterwards a second AI that had not written the scorer read all 54 model explanations to look for scoring mistakes.

### Results on 54 test cases

| Measure | Model (scored by code) | Model (after reading each case) | Careful template T+ | Basic template T |
|---|---|---|---|---|
| K1 numbers and direction | 47 | 43 | 54 | 54 |
| K2 next steps | 44 | 44 | 54 | 54 |
| K3 nothing unsupported | 46 | 48 | 54 | 54 |
| K4 key points | 46 | 44 | 54 | 54 |
| K5 admits a mismatch | 33 | 33 | 54 | 40 |
| K6 operator's note | 26 | 26 | 41 | 40 |
| No errors (K1–K3) | 36 | 34 | 54 | 54 |
| **Fully passed** | **16 (29.6%)** | **14 (25.9%)** | **41 (75.9%)** | **28 (51.9%)** |
| Mean time per case | 32 s | — | < 0.1 s | < 0.1 s |

95% confidence intervals for "fully passed": model 19.1%–42.8%, T+ 63.1%–85.4%. Paired with T+, only the model passed in 3 cases and only T+ in 28; exact McNemar p < 0.0001. The scores after reading lead to the same conclusion.

### Reading the results
- **On these cases a few dozen lines of fixed sentences are enough, and they never misstate a number.**
- **The model covers for the rules.** In 14 cases the data did not fit the cause it was given; it said so in 3. In T034 it even used the signature of belt slip to rule out belt slip, which was the real fault.
- **It understands some notes and over-reads many.** Of 14 relevant notes it handled 7 correctly and T+ only 1, but it got 21 of the 40 irrelevant ones wrong. This split was made after seeing the results and the numbers are small, so it is a question for next time, not a finding.
- **Fluent is not the same as correct:** 18 of the 54 explanations contained at least one statement that did not match the data or the handbook.

### Limits
- Simulator, templates, cases and scorer come from one project, which favours the templates. The operator notes were invented.
- The scorer measures right and wrong, not how easy the text is to read.
- The case-by-case reader was also an AI, and there was only one.
- One sentence in T and T+ ("matches none of the six faults in the handbook") overstates the case in 5 cases and the scorer missed it. Counting all 5 as failures does not change the outcome.
- One model and one prompt were tested.

程式與說明都有 AI 協助製作。Code and text were made with AI assistance. MIT.
