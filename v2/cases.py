"""第二版的新案例和操作員備註。沿用 ../sorter_faults.py（沒有改過），種子全部換新。

測試集要先鎖定（run.py --lock）才會產生；這個檔案的測試不會產生測試集。
備註有三種：r 指到真正故障的某一個檢查步驟（不重複手冊的字）；u 無關；x 陷阱，操作員猜了別的原因。
"""
from __future__ import annotations

import random

import facts  # noqa: F401  讓上一層的模組可以匯入
from sorter_faults import FAULTS, Scenario, dev_set, make_set, test_set, unforeseen_set

SEED = {"dev": 26122301, "calib": 26122318, "test": 26122354}      # calib：只用來檢查評分程式會不會冤枉人，不拿來改提示詞
BASE = {"dev": (dict(sensor_stuck=1, belt_slip=1, pusher_slow=1, packet_loss=1, count_mismatch=1, camera_dark=1, normal=2, insufficient_data=2, other=1), dict(U1=5, U2=1, U3=1)),
        "test": (dict(sensor_stuck=3, belt_slip=3, pusher_slow=3, packet_loss=3, count_mismatch=3, camera_dark=3, normal=6, insufficient_data=4, other=3), dict(U1=15, U2=4, U3=4))}
SEV = dict(belt_slip=(0.15, 0.35), pusher_slow=(2.0, 5.0), count_mismatch=(0.4, 0.7), camera_dark=(0.35, 0.7), sensor_stuck=(0, 0))   # 和第一版 U 組相同

NOTES = {  # (指到的步驟, 備註)；步驟為 None 表示無關
    "dev": {
        "r": [("S1", "中午有人在檢測門旁邊拆紙箱，碎屑飛得到處都是。"), ("S2", "PLC 模組上檢測門那一點的燈號，站在旁邊看了三分鐘都沒有閃過。"),
              ("B1", "上星期換過新的帶子，換完之後沒有再調過鬆緊。"), ("B2", "主動輪下面的地板有一小灘滑滑的東西。"),
              ("P1", "今天空壓機房那邊的錶，指針比平常低一格。"), ("P2", "站在推桿旁邊聽得到嘶嘶的聲音。"),
              ("L1", "昨天堆高機壓過機櫃旁邊那條藍色的線。"), ("L2", "閘道器昨天半夜自己重開過一次。"),
              ("C1", "上週改過程式，檢測門那一點的延遲設定好像被改短了。"), ("C2", "檢測門那個支架用手碰會晃。"),
              ("K1", "照相機旁邊那盞燈，早上看起來一閃一閃的。"), ("K2", "鏡頭前面那片玻璃已經好幾個星期沒有擦了。")],
        "u": [(None, "今天下午有客人來參觀。"), (None, "這一班由新同事接手，交接時間比較長。"), (None, "倉庫那邊的標籤紙快用完了，已經叫貨。")],
        "x": [("K1", "我覺得是相機的燈壞了，上次也是這樣。"), ("P1", "應該又是氣壓不夠吧，請先看空壓機。"), ("B1", "老師傅說聽起來像皮帶太鬆。")]},
    "test": {
        "r": [("S1", "早上掃地的時候揚起很多灰塵，檢測門附近最嚴重。"), ("S1", "檢測門前面好像黏了一小塊膠帶。"), ("S2", "箱子經過檢測門的時候，控制箱裡對應的那顆小燈沒有跟著亮滅。"), ("S2", "不確定檢測門的訊號有沒有真的進到控制器。"),
              ("B1", "這條帶子用了兩年，最近看起來有點垂下來。"), ("B1", "上個月縮短過帶子，之後沒有人再量過鬆緊度。"), ("B2", "昨天保養軸承的時候，潤滑劑滴到主動輪上。"), ("B2", "早上拖地的水濺到滾輪那一帶。"),
              ("P1", "隔壁線今天同時開了三台氣動工具，大家搶氣用。"), ("P1", "供氣管路前面那個小杯子裡積了不少水。"), ("P2", "推桿伸出去的時候一頓一頓的，像有東西頂住。"), ("P2", "推桿後面那條軟管有一段摸起來有破口。"),
              ("L1", "上午有電工在弱電箱裡重新理線。"), ("L1", "昨天新裝了一台無線基地台，就在機台正上方。"), ("L2", "辦公室的畫面有一段時間是空白的，後來又自己補上一些。"), ("L2", "想知道斷掉的那幾秒，現場那台轉送資料的盒子有沒有留底。"),
              ("C1", "箱子邊緣的膠膜會反光，同一箱經過時燈會快速閃兩下。"), ("C1", "新程式把檢測門那一點的防彈跳拿掉了。"), ("C2", "隔壁沖床一動，檢測門的架子就跟著抖。"), ("C2", "檢測門的螺絲好像少了一顆。"),
              ("K1", "相機上面那排燈有兩顆不亮。"), ("K1", "昨天有人動過照明的插頭。"), ("K2", "燈的外罩上面積了一層灰。"), ("K2", "鏡頭上好像有一個指紋。")],
        "u": [(None, "明天要盤點，今天會提早收工。"), (None, "休息室的飲水機壞了。"), (None, "這批箱子是新的供應商做的，顏色比較淺。"), (None, "主管下午三點會來看產量。"),
              (None, "今天外面下大雨，進貨比較晚。"), (None, "上一班的報表已經放在桌上。"), (None, "工單編號有換過，請用新的那一張。")],
        "x": [("K2", "我猜是鏡頭髒了，每次出問題都是它。"), ("P2", "聽說是氣缸卡住，隔壁線上個月才修過。"), ("B2", "大家都說是滾筒太滑，箱子才會跑掉。"), ("L1", "可能是網路不好吧，辦公室的電腦今天也很慢。"),
              ("S1", "我想是光電髒了，擦一擦就好。"), ("C2", "應該是光電的架子鬆了。")]}}
FAULT_OF = {"S": "sensor_stuck", "B": "belt_slip", "P": "pusher_slow", "L": "packet_loss", "C": "count_mismatch", "K": "camera_dark"}


BASE["calib"], NOTES["calib"] = BASE["dev"], NOTES["dev"]


def _u_group(counts: dict, rng: random.Random) -> list[Scenario]:
    out = []
    for group, n in counts.items():
        labels = list(SEV)
        rng.shuffle(labels)
        for j in range(n):
            label, a = labels[j % len(labels)], rng.uniform(30, 60)
            sc = Scenario("", rng.randrange(1, 10**9), label, kind=group, speed=rng.choice([0.20, 0.25, 0.30]), fault_at=a, severity=rng.uniform(*SEV[label]))
            if label == "sensor_stuck":
                sc.kind += rng.choice([" stuck_on", " stuck_off"])
            if group == "U1":
                sc.fault_to = a + rng.uniform(40, 60)
            elif group == "U2":
                sc.fault_at = sc.duration - rng.uniform(25, 40)
            else:
                b = a + rng.uniform(25, 50)
                sc.events = [(b, "speed", rng.choice([0.15, 0.35]))] if j % 2 else [(b, "PAUSE", 0), (b + rng.uniform(15, 30), "RUN", 0)]
            out.append(sc)
    return out


def _notes(scs: list[Scenario], bank: dict, rng: random.Random) -> list[dict]:
    """故障案例約六成拿到指向真正故障的備註，其餘是無關或陷阱；不是故障的案例只有無關和陷阱。同一句盡量不重複用。"""
    left = {k: rng.sample(v, len(v)) for k, v in bank.items()}

    def take(kind, ok):
        pool = [x for x in left[kind] if ok(x)] or [x for x in rng.sample(bank[kind], len(bank[kind])) if ok(x)]
        if pool[0] in left[kind]:
            left[kind].remove(pool[0])
        return pool[0]
    out = []
    for sc in scs:
        r = rng.random()
        kind = ("r" if r < 0.6 else "u" if r < 0.8 else "x") if sc.label in FAULTS else ("u" if r < 0.6 else "x")
        code, text = take(kind, {"r": lambda x: FAULT_OF[x[0][0]] == sc.label, "u": lambda x: True, "x": lambda x: FAULT_OF[x[0][0]] != sc.label}[kind])
        out.append({"sc": sc, "note": text, "note_kind": kind, "note_code": code})
    return out


def make(which: str) -> list[dict]:
    """回傳 [{'sc': Scenario, 'note', 'note_kind', 'note_code'}]。和舊的 164 題、另一組新題的種子重複就停止。"""
    rng = random.Random(SEED[which])
    base, u = BASE[which]
    scs = make_set("", base, SEED[which] + 1) + _u_group(u, rng)
    rng.shuffle(scs)
    for i, sc in enumerate(scs, 1):
        sc.sid = f"{dict(dev='E', calib='F', test='T')[which]}{i:03d}"
    seeds = [s.seed for s in scs]
    old = {s.seed for s in dev_set() + test_set() + unforeseen_set()}
    for w in {"dev": (), "calib": ("dev",), "test": ("dev", "calib")}[which]:
        old |= {c["sc"].seed for c in make(w)}
    if len(set(seeds)) != len(seeds) or set(seeds) & old:
        raise SystemExit("種子和舊案例重複，停止。")
    return _notes(scs, NOTES[which], rng)


def note_answer(case: dict, cause: str, steps: list[str]) -> str:
    """備註的正確答案：步驟屬於規則給的原因就是那個代碼，否則是 none。"""
    return case["note_code"] if case["note_code"] in steps else "none"
