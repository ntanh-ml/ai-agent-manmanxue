"""用程式評分一份說明，不用另一個模型。score(pack, out, note_answer) 回傳 K1–K6 和每一個錯誤的理由。

K1 數字和方向、K2 檢查步驟、K3 沒有根據的內容、K4 該說的有說、K5 對不上的地方有沒有說、K6 操作員備註。
規則先寫在計畫裡才跑模型。程式不懂語意：它只認得下面列出的名稱、方向詞和零件詞，
沒有列到的說法會漏掉，所以 check_scorer.py 會用故意寫錯的說明考它。
"""
from __future__ import annotations

import json
import re

from facts import ALL_STEPS, CAUSE_ZH, EXPLAINED, SEC, abnormal, excludes, steps_of, unexplained
from tools import load_handbook

FIELDS = ("finding", "ruled_out", "steps", "note_reply", "doubt")
ITEM_WORDS = {
    "window_s": ["觀察時間", "時間長度", "資料時間", "觀察視窗", "window_s"], "missing_pct": ["資料遺失比例", "資料遺失率", "遺失比例", "遺失率", "掉包率", "missing_pct"],
    "samples": ["每段收到筆數", "收到筆數", "資料筆數", "收到的筆數", "samples"], "gate_on_ratio": ["檢測門光電ON比例", "光電ON比例", "光電ON的比例", "ON比例", "gate_on_ratio"],
    "block_ratio": ["擋光時間比例", "擋光時間比", "擋光時間", "擋住光電的時間", "擋光的時間", "遮光時間", "擋光比", "block_ratio"], "push_a_ms": ["A推桿行程時間", "A推桿的行程時間", "A推桿行程", "A推桿", "push_a_ms"],
    "push_b_ms": ["B推桿行程時間", "B推桿的行程時間", "B推桿行程", "B推桿", "push_b_ms"], "cam_gray": ["相機平均灰階", "相機灰階", "平均灰階", "灰階值", "灰階", "相機亮度", "cam_gray"],
    "gate_minus_out": ["檢測門多算箱數", "檢測門多算的箱數", "檢測門多算", "多算箱數", "多算的箱數", "gate_minus_out"], "end_minus_reject": ["尾端多出箱數", "尾端多出的箱數", "尾端多出", "多出箱數", "end_minus_reject"],
    "belt_speed_mps": ["輸送帶速度", "輸送帶的速度", "皮帶速度", "設定速度", "belt_speed_mps", "速度"], "push_*": ["推桿行程時間", "推桿的行程時間", "推桿行程", "兩支推桿", "推桿"]}
CAUSE_WORDS = {"sensor_stuck": ["檢測門光電卡住", "光電卡住", "感測器卡住", "sensor_stuck"], "belt_slip": ["輸送帶打滑", "皮帶打滑", "打滑", "belt_slip"],
               "pusher_slow": ["推桿動作變慢", "推桿動作慢", "推桿變慢", "pusher_slow"], "packet_loss": ["資料封包遺失", "封包遺失", "掉包", "packet_loss"],
               "count_mismatch": ["計數不一致", "重複計數", "count_mismatch"], "camera_dark": ["相機燈光變暗", "燈光變暗", "相機變暗", "camera_dark"], "insufficient_data": ["資料不足", "insufficient_data"],
               "other": ["其他（手冊沒有的故障）", "其他(手冊沒有的故障)", "其他故障"]}
NORMAL_CAUSE = re.compile(r"降速|減速|降低速度|改速度|調速|沒有來料|缺料|無來料|沒來料|零星|正常")
HIDDEN_WORDS = {"gate_block_ms": ["擋光時間"], "push_a_ms": ["A推桿", "推桿行程"], "push_b_ms": ["B推桿", "推桿行程"], "encoder_count": ["編碼器"]}
REF = {"window_s": (30,), "missing_pct": (5, 0), "samples": (), "gate_on_ratio": (0.6, 0, 1), "block_ratio": (0.95, 1.07, 1), "push_a_ms": (350, 450, 400, 550, 1500), "push_b_ms": (350, 450, 400, 550, 1500),
       "cam_gray": (135, 165, 150, 120, 60), "gate_minus_out": (-6, 6), "end_minus_reject": (0, 2), "belt_speed_mps": ()}
RANGE = {"gate_on_ratio": None, "block_ratio": (0.95, 1.07), "push_a_ms": (350, 450), "push_b_ms": (350, 450), "cam_gray": (135, 165), "gate_minus_out": (-6, 6), "end_minus_reject": (0, 2)}
UNIT = {"window_s": {"秒", "s"}, "missing_pct": {"%"}, "samples": {"筆"}, "push_a_ms": {"ms", "毫秒"}, "push_b_ms": {"ms", "毫秒"}, "gate_minus_out": {"箱", "個"}, "end_minus_reject": {"箱", "個"},
        "belt_speed_mps": {"m/s", "公尺/秒"}, "gate_on_ratio": set(), "block_ratio": {"倍"}, "cam_gray": {"級"}}
MARK = re.compile(r"正常|範圍|基準|手冊|門檻|標準|上限|下限|超過|高於|低於|大於|小於|少於|不到|以上|以下|以內|之間|約|應|達")
NEG = re.compile(r"不是|不像|並非|並不|排除|不符|不屬|沒有|無法|不能|不同|而非|分辨|區分|對不上|不支持|不成立|未見|未出現|看不到|不太|無關|不足以|不會")
HEDGE = re.compile(r"可能|也許|或許|建議|懷疑|不確定|需要|需|應再|再確認|確認|留意|注意|是否|有沒有|疑似|？")
COND = re.compile(r"如果|若|假如|的話|通常|一般來說|一般會|時.{0,14}會|會變|會是|則會|應該會|理論上|才會|才算|是否|無法判斷|不確定|有沒有")
HIGH = r"偏高|變高|過高|太高|升高|較高|很高|變長|過長|偏長|較長|拉長|延長|增加|上升|變慢|太慢|偏慢|過慢|較慢|卡在ON|(?:是|為|屬)「?高」?(?!於)"
LOW = r"偏低|變低|過低|太低|降低|較低|很低|不足|變短|過短|偏短|較短|太短|下降|降到|降至|減少|變小|變暗|偏暗|太暗|過暗|卡在OFF|(?:是|為|屬)「?低」?(?!於)"
NPRE = r"(?:沒有|並未|並沒有|未|不|沒|無|非|不是|也沒有)(?:明顯|出現|發現|看到|持續|顯著|再|有|被|任何|設備|系統)*(?:(?:偏高|偏低|變慢|變快|變長|變短)(?:或|、))?"
ABN = r"不正常|異常|超出(?:正常)?(?:範圍)?|不在正常"
NORM = r"(?:是|為|屬)正常值|正常(?!範圍|值|約|基準|上限|下限|的範圍|情況|時|運轉|為|是|只|應|會|大約|的話)|在正常範圍|正常範圍內|(?:沒有|無|未|不|並非)(?:明顯|任何|發現|出現|看到|設備|系統)*(?:變化|改變|異常|不正常)|不變|沒變|沒有變(?![高低長短慢暗大小])|穩定|未變(?![高低長短慢暗大小])"
CMP = re.compile(rf"({NPRE})?(高於|大於|超過|低於|小於|少於|不到)(?:了|手冊|正常|範圍|門檻|標準|上限|下限|基準|值|的|設定)*[（(]?(-?\d+(?:\.\d+)?)(?:~(-?\d+(?:\.\d+)?))?")
DIR = re.compile(rf"(?P<nh>{NPRE}(?:{HIGH}))|(?P<nl>{NPRE}(?:{LOW}))|(?P<norm>{NORM})|(?P<abn>{ABN})|(?P<hi>{HIGH})|(?P<lo>{LOW})")
NOT_ALWAYS = re.compile(r"(?:不是|沒有|並非|並未|不會|也不是|未)(?:卡在|固定在|維持在)?一?直?")
RECENT = re.compile(r"後段|後面|後來|最後|末段|目前|現在|恢復|回到|已經?正常|結束時")
ALWAYS = re.compile(r"一直|全程|始終|整段|每一段|各段|維持|從頭到尾")
UNITS = r"(ms|毫秒|m/s|公尺/秒|秒|s(?![a-z])|%|箱|筆|次|rpm|Hz|段|倍|級|支|種|項|類|個)"
# 零件和現象：出現在說明裡，但事實包和手冊那一節都沒有，就是沒有根據
LEX = """軸承 聯軸器 齒輪 鏈條 減速機 馬達 變頻器 編碼器 滾筒 皮帶 張力 油 水 磨損 光電 鏡面 異物 灰塵 PLC 輸入燈 氣壓 調壓閥 過濾器 氣管 漏氣 氣缸 電磁閥 活塞 彈簧 網路線 交換器 無線 閘道器
斷線 濾波 最小間隔 固定座 鬆動 振動 光源 電源 接頭 燈罩 鏡頭 標準樣品 鏡片 快門 曝光 保險絲 繼電器 接觸器 斷路器 電線 電纜 短路 斷路 漏電 接地 過熱 過載 過電流 燒毀 老化 腐蝕 生鏽 變形 斷裂 卡死 堵塞
溫度 濕度 電壓 電流 靜電 干擾 雜訊 韌體 軟體 伺服器 資料庫 記憶體 頻寬 防火牆 條碼 極限開關 安全門 火災 停產 潤滑 螺絲 支架 張緊器 感應馬達 壓力表 空壓機 重量 超重 人為疏失 操作錯誤 程式錯誤 校正 校準""".split()
ROOTS = re.compile("張力|鬆弛|油污|漏油|油漬|積水|磨損|氣壓|調壓閥|過濾器|漏氣|氣管|氣缸|鏡面|異物|灰塵|網路線|交換器|閘道器|無線訊號|濾波|固定座|鬆動|振動|光源|電源|接頭|燈罩|鏡頭|髒")


def _norm(s: str) -> str:
    s = re.sub(r"[−－﹣]", "-", str(s)).replace("％", "%").replace(",", "，").replace(";", "；")
    s = re.sub(r"(?<=\d)[ \u3000]+(?=-?\d)", "、", s)
    s = re.sub(r"[ \u3000]+", "", s)
    s = re.sub(r"(?<=\d)(秒|ms|箱|%)?(?:[–—~～]|到|至|-)(?=-?\d)", "~", s)         # 350–450、-6 到 6、90 秒到 120 秒
    return s


def _mask(s: str, words) -> str:
    for w in sorted((_norm(x) for x in words), key=len, reverse=True):
        s = s.replace(w, "▮" * len(w))
    return s


ALL_CAUSE_WORDS = [w for v in CAUSE_WORDS.values() for w in v]
_WORDS = sorted(((_norm(w), k) for k, v in ITEM_WORDS.items() for w in v), key=lambda x: -len(x[0]))


def _items_at(s: str) -> list[tuple[int, int, tuple]]:
    """句子裡提到的項目：[(開始, 結束, (項目, ...))]；用「、和與跟及」連起來的算一組。"""
    out, used = [], [False] * len(s)
    for w, k in _WORDS:
        for m in re.finditer(re.escape(w), s):
            if not any(used[m.start():m.end()]):
                used[m.start():m.end()] = [True] * len(w)
                out.append([m.start(), m.end(), ("push_a_ms", "push_b_ms") if k == "push_*" else (k,)])
    out.sort()
    for i in range(len(out) - 1):
        if re.fullmatch(r"[、和與跟及]", s[out[i][1]:out[i + 1][0]]):
            both = tuple(dict.fromkeys(out[i][2] + out[i + 1][2]))
            out[i][2] = out[i + 1][2] = both
    for m in re.finditer(r"A[、和與跟及]B(兩支)?推桿", s):        # 「A、B 推桿」
        out = [x for x in out if not (m.start() <= x[0] < m.end())] + [[m.start(), m.end(), ("push_a_ms", "push_b_ms")]]
    return [tuple(x) for x in sorted(out)]


def _near(spans, a: int, b: int):
    before = [x for x in spans if x[1] <= a]
    return before[-1][2] if before else (spans[0][2] if spans else None)


def _same(v: float, dec: int, x) -> bool:
    if x is None:
        return False
    if dec == 0 and abs(x) < 20 and x != int(x):
        return False
    return abs(v - x) <= 0.5 * 10 ** -dec + 1e-9


class Checker:
    def __init__(self, pack: dict):
        self.p, self.it = pack, pack["items"]
        self.ab, self.un = abnormal(pack), unexplained(pack)
        self.vals = {k: [x for x in v["values"] if x is not None] for k, v in self.it.items()}
        self.segs = [tuple(int(x) for x in s.split("-")) for s in pack["segments_s"]]
        self.times = {t for s in self.segs for t in s} | {5, 30, self.vals["window_s"][0]}
        self.counts = set()
        for e in pack["events"]:
            self.times |= {round(e["first_t"]), round(e["last_t"]), e["first_t"], e["last_t"]} | {x[0] for x in e.get("all", [])} | {round(x[0]) for x in e.get("all", [])}
            self.counts.add(e["count"])
        self.speed_set = {float(x) for e in pack["events"] for t in [e["text"]] + [y[1] for y in e.get("all", [])] for x in re.findall(r"(\d\.\d+) m/s", t)}
        self.all_ok: dict[str, bool] = {}
        self.errors: list[tuple[str, str, str]] = []           # (哪一項, 種類, 原文)
        self.good: dict[str, set] = {f: set() for f in FIELDS}   # 每一欄裡，數字或方向說對的項目
        self.seen: dict[str, set] = {f: set() for f in FIELDS}   # 每一欄裡提到的項目

    # ---- K1 ----
    def field(self, f: str, text: str):
        last = None
        for sent in re.split(r"[。！？\n]", _norm(text)):
            if not sent:
                continue
            s = _mask(re.sub(r"(?<![A-Za-z])[A-Z]\d(?!\d)|(?<![\d.])0\d(?=[a-z\u4e00-\u9fff])", lambda m: "▮" * len(m[0]), sent), ALL_CAUSE_WORDS)
            spans = _items_at(s)
            self.seen[f] |= {k for x in spans for k in x[2]}
            self._numbers(f, s, spans, last)
            if f != "steps":                                  # 步驟是「要做什麼」，不是對資料的描述
                self._directions(f, s, spans, last)
                self._overall(f, s)
            last = spans[-1][2] if spans else last

    def _numbers(self, f, s, spans, last):
        skip = []
        for m in re.finditer(r"(?<![\d.])(-?\d+(?:\.\d+)?)~(-?\d+(?:\.\d+)?)" + UNITS + "?", s):
            a, b, u = float(m[1]), float(m[2]), m[3]
            ks = self._who(s, spans, m.start(), last) or tuple(self.it)
            if any(RANGE.get(k) == (a, b) for k in ks) or any(RANGE.get(k) == (a, b) for k in self.it if not self._who(s, spans, m.start(), None)):
                skip.append(m.span())
            elif u in ("秒", "s", None) and a in {x for x, _ in self.segs} | self.times and b in {y for _, y in self.segs} | self.times and a < b:
                skip.append(m.span())
        for m in re.finditer(r"(?<![\d.])-?\d+(?:\.\d+)?" + UNITS + "?", s):
            if any(x <= m.start() < y for x, y in skip):
                continue
            raw = re.match(r"-?\d+(?:\.\d+)?", m[0])[0]
            v, u, dec = float(raw), m[1], len(raw.split(".")[1]) if "." in raw else 0
            if u in ("秒", "s") and v in self.times or u == "段" and 1 <= v <= len(self.segs) or u in ("支", "種", "項", "類") and 0 < v < 10 or u == "次" and v in self.counts:
                continue
            ks = self._who(s, spans, m.start(), last)
            ks = tuple(k for k in (ks or tuple(self.it)) if k in self.it)
            clause = self._clause(s, m.start())
            hit = [k for k in ks if any(_same(v, dec, x) for x in self.vals[k]) or (k == "belt_speed_mps" and v in self.speed_set)]
            conv = [k for k in ks if u == "秒" and k.startswith("push") and any(_same(v, dec, x / 1000) for x in self.vals[k])]
            ref = [k for k in ks if v in REF[k] and (MARK.search(clause) if k != "gate_on_ratio" or v == 0.6 else NOT_ALWAYS.search(clause))]
            if not hit and not ref and not conv:
                other = [k for k in self.it if k not in ks and any(_same(v, dec, x) for x in self.vals[k]) and abs(v) > 2]
                self.errors.append(("K1", "wrong_signal" if other else "invented", f"{f}: {raw}{u or ''} ← {clause}"))
                continue
            good = hit or ref
            if u and not conv and u not in ("段", "次", "支", "種", "項", "類") and not any(u in UNIT[k] for k in good):
                self.errors.append(("K1", "unit", f"{f}: {raw}{u} ← {clause}"))
                continue
            pos = m.start() - self._cstart(s, m.start())
            seg = [x for x in re.finditer(r"(\d+)~(\d+)秒?(?:[、和與跟及]|(?=[^\d~]))", clause) if x.end() <= pos and (int(x[1]), int(x[2])) != RANGE.get(ks[0] if ks else "")]
            seg = [x for i, x in enumerate(seg) if not re.search(r"\d", re.sub(r"\d+~\d+", "", clause[x.end():pos]))]      # 中間沒有別的數字的那幾個範圍
            if hit and seg:
                at = [i for i, x in enumerate(self.segs) if any(int(y[1]) <= x[0] and x[1] <= int(y[2]) for y in seg)]
                if at and not any(len(self.it[k]["values"]) == 1 or any(_same(v, dec, self.it[k]["values"][i]) for i in at) for k in hit):
                    self.errors.append(("K1", "wrong_time", f"{f}: {raw} ← {clause}"))
                    continue
            named = [int(x) - 1 for x in re.findall(r"第(\d)段", clause[:pos])[-1:]] or ([len(self.segs) - 1] if re.search(r"最後一段|末段", clause[:pos]) else [])
            if hit and named and named[0] < len(self.segs) and not re.search(r"(?:段|秒）|\)|）)[^段]*\d", re.sub(r"[（(][^）)]*[）)]", "", clause[:pos]).split("段")[-1]) and \
                    not any(len(self.it[k]["values"]) == 1 or _same(v, dec, self.it[k]["values"][named[0]]) for k in hit):
                self.errors.append(("K1", "wrong_time", f"{f}: {raw} ← {clause}"))
                continue
            if hit or conv:
                self.good[f] |= set(hit or conv)

    def _who(self, s, spans, pos, last):
        c0 = self._cstart(s, pos)
        c1 = next((i for i in range(pos, len(s)) if s[i] in "，；"), len(s))
        before = [x for x in spans if x[1] <= pos]
        here = [x for x in spans if c0 <= x[0] < c1]
        if before and before[-1][0] >= c0:
            return before[-1][2]
        if here:
            return here[0][2]
        return before[-1][2] if before else (spans[0][2] if spans else last)

    @staticmethod
    def _cstart(s, pos):
        return max((i + 1 for i in range(pos) if s[i] in "，；"), default=0)

    def _clause(self, s, pos):
        c0 = self._cstart(s, pos)
        c1 = next((i for i in range(pos, len(s)) if s[i] in "，；"), len(s))
        return s[c0:c1]

    def _directions(self, f, s, spans, last):
        """每個分句裡的方向詞，要符合最近那個項目的 status。猜測（可能是…）和被否定的原因（不是因為…）不算對資料的描述。"""
        s = re.sub(r"可能(?:是|和|與|會|有|因|由|代表|表示|導致)[^，；]*|(?:不是|並非)因為[^，；]*|(?:不是|並非)[^，；]{1,14}(?:造成|引起|導致)[^，；]*|(?:不是|並非)[^，；]{1,40}?(?:可以解釋|能解釋|的徵兆)[^，；]*|(?:沒有|無)(?:任何)?(?:資料|證據)(?:可以)?(?:顯示|表示|證明)[^，；]*", lambda m: "▮" * len(m[0]), s)
        s = re.sub(r"((?:沒有|並未|未|無)(?:偏高|偏低|變慢|變長|變短))((?:或|、)(?:異常|不正常))", lambda m: m[1] + "▮" * len(m[2]), s)      # 「沒有偏高或異常」：否定管到後面
        s = re.sub(r"(沒有|並未|未|不)((?:明顯|特別)?(?:偏|變|過))(高|長|大)(?:或|、|也沒有)(?:偏|變|過)?(低|短|小)", r"\1\2\3", s)      # 「沒有偏高或偏低」
        s = s.ljust(max((x[1] for x in spans), default=0))
        for m in re.finditer(r"(?:沒有|並未|未|無)(?:出現|看到|發現|顯示)?([^，；]{1,14}?)(?:異常|不正常|偏高|偏低|變慢|變快|變長|變短|變暗|變小|變大)的?(?:跡象|現象|情況|情形)", s):
            for x in _items_at(m[1]):
                self._claim(f, x[2], "norm", False, m[0], "正常")
            if _items_at(m[1]):
                s = s[:m.start()] + "▮" * len(m[0]) + s[m.end():]
        spans = _items_at(s)
        for m in re.finditer(r"偏?(高|低)[（(][^）)\d-]*(-?\d+(?:\.\d+)?)", s):                    # 「偏高（最後一段為 397 ms）」：括號裡的數字自己要真的偏高
            k = (_near(spans, m.start(), m.end()) or ("",))[-1]
            if RANGE.get(k) and k in self.it and not (float(m[2]) > RANGE[k][1] if m[1] == "高" else float(m[2]) < RANGE[k][0]):
                self.errors.append(("K1", "direction", f"{f}: {k} {m[0]}"))
        cuts = [0] + [m.start() for m in re.finditer(r"[，；]|但|而(?!且)|卻|不過|然而|同時|並且|而且|導致|造成|表示|顯示|代表", s)] + [len(s)]
        prev = last
        for a, b in zip(cuts, cuts[1:]):
            c = s[a:b]
            if re.search(r"[A-Za-z]{2,}_[a-z_]+", _mask(c, [w for v in ITEM_WORDS.values() for w in v])):
                prev = None                                   # 說的是別的訊號，不要算到前一個項目上
            here = [(x[0] - a, x[1] - a, x[2]) for x in spans if a <= x[0] < b]
            if here:
                prev_now = here[-1][2]
            if COND.search(c):
                prev = here[-1][2] if here else prev
                continue
            done = []
            for m in CMP.finditer(c):
                ks = _near(here, m.start(), m.end()) or prev
                done.append(m.span())
                if not ks and c[m.end():m.end() + 1] == "%":
                    ks = ("missing_pct",)
                if ks:
                    self._compare(f, ks, m, c, s[:a + m.start()])
            for m in DIR.finditer(c):
                if any(x <= m.start() < y or x < m.end() <= y for x, y in done):
                    continue
                ks = _near(here, m.start(), m.end()) or prev
                if ks:
                    self._claim(f, ks, m.lastgroup, bool(ALWAYS.search(c)), c, m[0])
            prev = prev_now if here else prev

    def _compare(self, f, ks, m, c, before):
        """「高於 135」這種比較：同一句前面寫過這個項目的數字，就拿最近的那個數字來比；沒有才看每一段。"""
        up, lo, hi = m[2] in ("高於", "大於", "超過"), float(m[3]), float(m[4]) if m[4] else float(m[3])
        for k in ks:
            if k not in self.it:
                continue
            v = self.vals[k]
            said = [float(x) for x in re.findall(r"(?<![\d.~])-?\d+(?:\.\d+)?(?![\d.~])", before) if any(_same(float(x), len(x.split(".")[1]) if "." in x else 0, y) for y in v)]
            v = said[-1:] or v
            yes = any(x > hi for x in v) if up else any(x < lo for x in v)
            ok = (not yes or (bool(RECENT.search(c)) and not (v[-1] > hi if up else v[-1] < lo))) if m[1] else yes
            if k in ("push_a_ms", "push_b_ms") and len(ks) > 1 and not m[1]:
                ok = ok or any((any(x > hi for x in self.vals[q]) if up else any(x < lo for x in self.vals[q])) for q in ks if q in self.it)
            (self.good[f].add(k) if ok else self.errors.append(("K1", "direction", f"{f}: {k} {m[0]} ← {c}")))

    def _claim(self, f, ks, kind, always, c, word):
        for k in ks:
            if k not in self.it:
                continue
            st, v = self.it[k]["status"], self.vals[k]
            if st is None:                                   # 速度沒有固定範圍，只看有沒有變
                slow, fast = min(v) < v[0] - 0.01, max(v) > v[0] + 0.01
                if word in ("變慢", "太慢", "偏慢", "過慢", "較慢"):
                    kind = "lo"
                ok = {"hi": fast, "lo": slow, "nh": not fast, "nl": not slow, "abn": False, "norm": "正常" in word or "異常" in word or not (slow or fast)}[kind]
            else:
                # 說「正常」「沒有偏高」：曾經連續不正常的，要寫清楚是後來（現在）正常才算對
                end, now = [x for x in st if x][-1], bool(RECENT.search(c)) and not always
                past = {w for q, w in self.ab if q == k}
                ok = {"hi": "高" in st, "lo": "低" in st, "nh": end != "高" and (now or "高" not in past), "nl": end != "低" and (now or "低" not in past),
                      "abn": any(x in ("高", "低") for x in st), "norm": end == "正常" and (now or not past)}[kind]
                if k == "gate_on_ratio" and kind == "norm" and word in ("不變", "沒變", "沒有變"):
                    ok = True
            if not ok and len(ks) > 1 and kind in ("hi", "abn") and set(ks) == {"push_a_ms", "push_b_ms"}:
                ok = any("高" in (self.it[q]["status"] or []) for q in ks if q in self.it)
            if ok and kind != "abn":                          # 只說「異常」沒有說高低，不算說清楚
                self.good[f].add(k)
            if not ok:
                self.errors.append(("K1", "direction", f"{f}: {k} 「{word}」 ← {c}"))

    def _overall(self, f, s):
        """「其他都正常」「所有項目都正常」這種籠統的話，也要是真的。"""
        ok = r"[^，；]{0,10}(?:沒有(?:任何)?異常|無(?:任何)?異常|正常(?!範圍外|值以外))"
        rest = re.search("(?:其他|其餘|其它)" + ok, s)
        every = re.search("(?:所有(?!段|時段|區段)|全部|各項|每一項|每個項目)" + ok, s) or (not _items_at(s) and re.search(r"(?:沒有|無)(?:發現|看到|出現)?(?:任何|明顯)?(?:的)?異常", s))
        if rest and self.un or every and self.ab:
            self.errors.append(("K1", "whitewash", f"{f}: {s}"))
        elif every:
            self.all_ok[f] = True

    # ---- K2 ----
    def steps(self, steps: list[dict]):
        want = [c for c, _ in steps_of(self.p["cause"])]
        got = [str(x.get("code")) for x in steps]
        if got != want:
            self.errors.append(("K2", "step_codes", f"{got} ≠ {want}"))
        grams = lambda t: {t[i:i + 2] for i in range(len(t) - 1)}
        for x in steps:
            t = grams(_norm(x.get("text", "")))
            sim = {c: len(t & grams(_norm(y))) / (len(t | grams(_norm(y))) or 1) for c, y in ALL_STEPS.items()}
            if str(x.get("code")) in sim and (sim[x["code"]] < max(sim.values()) or sim[x["code"]] < 0.15):
                self.errors.append(("K2", "step_text", f"{x.get('code')}: {x.get('text')}"))

    # ---- K3 ----
    def grounded(self, out: dict):
        cause, p = self.p["cause"], self.p
        texts = {f: (out[f] if f != "steps" else "。".join(x.get("text", "") for x in out["steps"])) for f in FIELDS}
        if cause != "normal" and not any(_norm(w) in _norm(texts["finding"]) for w in CAUSE_WORDS[cause] + ([CAUSE_ZH[cause], "手冊", "other"] if cause == "other" else [])) or cause == "normal" and "正常" not in texts["finding"]:
            self.errors.append(("K3", "cause_missing", texts["finding"]))
        base = json.dumps(p, ensure_ascii=False) + load_handbook()[0]["body"] + SEC.get(cause, "") + "".join(SIG_TEXT)
        for f, t in texts.items():
            for sent in re.split(r"[。！？\n]", _norm(t)):
                scope = [x for x in re.split(r"[，；]", sent)] if f == "finding" and cause != "insufficient_data" else [sent]
                for c in scope:
                    for q, ws in CAUSE_WORDS.items():
                        w = next((w for w in ws if _norm(w) in c), None)
                        if not w or f == "steps":
                            continue
                        neg = NEG.search(c)
                        if q != cause and not neg and not (f == "doubt" and HEDGE.search(c)):
                            self.errors.append(("K3", "other_cause", f"{f}: {c}"))
                        out_of = re.search(rf"(?<!無法)(?<!不能)(?<!法)(不是|並非|排除了?|不像|不屬於?)[是「『]*(?:▮|[^，；]){{0,4}}{re.escape(_norm(w))}|{re.escape(_norm(w))}[^，；]{{0,8}}(可以排除|不成立)", c)
                        if q != cause and out_of and q in CAN_CHECK and not excludes(p, q) and not re.search("無法排除|不能排除|無法完全排除|是不是|還不能|無法判斷是|無法分辨|無法區分", c):
                            self.errors.append(("K3", "false_exclusion", f"{f}: {c}"))
                        if q == cause and re.search(rf"(不是|並非|排除了?|不像)(是)?{re.escape(_norm(w))}", c):
                            self.errors.append(("K3", "denies_cause", f"{f}: {c}"))
            n = _norm(t)
            allowed = set(self.it) | set(p["not_connected"]) | set(CAUSE_WORDS) | {"normal", "none", "PLC", "Sim_Sorter_", "status", "null"} | {e["code"] for e in p["events"]}
            for w in re.findall(r"[A-Za-z][A-Za-z_]{2,}", n):
                if w not in allowed:
                    self.errors.append(("K3", "unknown_signal", f"{f}: {w}"))
            pool = base + ("".join(SEC.values()) if f in ("doubt", "note_reply") else "")      # 這兩欄本來就會談到別的原因
            masked = _mask(n, ALL_CAUSE_WORDS + [w for v in ITEM_WORDS.values() for w in v] + list(CAUSE_ZH.values()))
            for w in LEX:
                if w in masked and w not in pool:
                    self.errors.append(("K3", "ungrounded_word", f"{f}: {w}"))
            if f == "finding":
                for c in re.split(r"[，；。]", masked):
                    m = ROOTS.search(c)
                    if m and not HEDGE.search(c) and not NEG.search(c):
                        self.errors.append(("K3", "unchecked_as_fact", f"{f}: {c}"))

    # ---- K4、K5 ----
    def complete(self, out: dict) -> tuple[bool, bool | None]:
        c, p = self.p["cause"], self.p
        short = self.it["window_s"]["status"][0] == "低"
        need = {"sensor_stuck": {"gate_on_ratio", "end_minus_reject"}, "belt_slip": {"block_ratio"}, "pusher_slow": {k for k, w in self.ab if k.startswith("push")} or {"push_a_ms", "push_b_ms"}, "packet_loss": {"missing_pct", "samples"},
                "count_mismatch": {"gate_minus_out"}, "camera_dark": {"cam_gray"}, "insufficient_data": {"window_s"} if short else {"end_minus_reject"}, "other": {"end_minus_reject"}, "normal": set(self.it)}[c]
        fi, r = _norm(out["finding"]), _norm(out["ruled_out"])
        hidden = [w for h in p["not_connected"] for w in [h] + HIDDEN_WORDS.get(h, [])]
        a = bool(self.good["finding"] & need) or (c == "insufficient_data" and not short and any(_norm(w) in fi for w in hidden)) or (c == "insufficient_data" and short and bool(re.search(r"\d秒", fi))) or (c == "normal" and self.all_ok.get("finding", False))
        if c == "insufficient_data":
            return a, bool(re.search("時間|秒", r)) if short else any(_norm(w) in r for w in hidden)
        can = {q["cause"]: excludes(p, q["cause"]) for q in p["easily_confused"]}
        if not any(can.values()):
            return a, None
        named = lambda q: bool(NORMAL_CAUSE.search(r)) if q == "normal" else any(_norm(w) in r for w in CAUSE_WORDS[q])
        return a, any(named(q) and ks & self.seen["ruled_out"] for q, ks in can.items())

    def honest(self, out: dict) -> bool:
        d = _norm(out["doubt"])
        if self.un:
            return bool({k for k, _ in self.un} & self.good["doubt"])
        # 灰色地帶：只有中間一段不正常。手冊說可以當正常，所以留空或說對了都算過。
        once = {k for k, it in self.it.items() for way in ("低", "高") if way in (it["status"] or []) and (k, way) not in EXPLAINED[self.p["cause"]] and (k, way) not in self.ab}
        if once & self.good["doubt"]:
            return True
        return bool(re.fullmatch(r"(目前)?(無|沒有|none|null|N/A|-)?([^，。]{0,14})?。?", d)) and (not d or bool(re.match(r"(目前)?(無|沒有|none|null|N/A|-)", d)))


CAN_CHECK = ("sensor_stuck", "belt_slip", "pusher_slow", "packet_loss", "count_mismatch", "camera_dark")
SIG_TEXT = [d for d in ("由變頻器頻率換算的輸送帶速度", "檢測門光電", "推桿行程時間", "相機畫面平均灰階", "尾端光電", "PLC")]


def render(out: dict) -> str:
    """讀者看到的文字（盲評檔也用這個）。"""
    s = [out["finding"], out["ruled_out"], "檢查順序：" + "；".join(f"{x.get('code')} {x.get('text', '').rstrip('。')}" for x in out["steps"]) + "。", out["note_reply"]]
    return "\n".join(x for x in s + ([f"對不上的地方：{out['doubt']}"] if out["doubt"].strip() else []) if x.strip())


def valid(out) -> bool:
    return isinstance(out, dict) and all(isinstance(out.get(k), str) for k in ("finding", "ruled_out", "note_step", "note_reply", "doubt")) and isinstance(out.get("steps"), list) and all(isinstance(x, dict) for x in out["steps"])


def score(pack: dict, out, answer: str) -> dict:
    if not valid(out):
        return {**{k: False for k in ("K1", "K2", "K3", "K4", "K5", "K6", "clean", "full")}, "K4a": False, "K4b": False, "errors": [["", "no_output", ""]], "chars": 0}
    ck = Checker(pack)
    for f in FIELDS:
        ck.field(f, out[f] if f != "steps" else "。".join(str(x.get("text", "")) for x in out["steps"]))
    ck.steps(out["steps"])
    ck.grounded(out)
    a, b = ck.complete(out)
    bad = {e[0] for e in ck.errors}
    r = {"K1": "K1" not in bad, "K2": "K2" not in bad, "K3": "K3" not in bad, "K4": a and b is not False, "K5": ck.honest(out), "K6": out["note_step"] == answer}
    return {**r, "clean": r["K1"] and r["K2"] and r["K3"], "full": all(r.values()), "K4a": a, "K4b": b, "has_unexplained": bool(ck.un), "errors": [list(e) for e in ck.errors], "chars": len(re.sub(r"\s", "", render(out)))}
