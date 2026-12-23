"""分揀線模擬資料＋預設故障（模擬資料，非實廠數據）。

以 sorter_sim.py（工業物聯網圖解 實作 05 的公開程式）的尺寸與箱子順序為基礎，
用 20 ms 的小步長重算一次，補上診斷需要的感測訊號，並可在指定時間放入一種故障。
同一個 seed 一定得到同一份資料。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from sorter_sim import (BELT_LEN_MM, ENCODER_PPR, GATE_X_MM, GEAR_RATIO, GRID_HZ, MOTOR_RATED_RPM, PATTERN,
                        PITCH_MM, PUSH_A_X_MM, PUSH_B_X_MM, ROLLER_D_M)

BOX_LEN_MM = 300.0        # 箱長：擋住檢測門光電的長度
STROKE_MS = 400.0         # 推桿正常行程時間（下命令到碰到極限開關）
HIT_WINDOW_MM = 150.0     # 推桿碰到箱子的容許位置誤差
CAM_GRAY = 150.0          # 相機畫面正常平均灰階
DT = 0.02                 # 模擬步長（秒）
ROLLER_C_MM = math.pi * ROLLER_D_M * 1000.0

FAULTS = ("sensor_stuck", "belt_slip", "pusher_slow", "packet_loss", "count_mismatch", "camera_dark")
CLASSES = FAULTS + ("normal", "insufficient_data", "other")

SIGNALS = {  # 名稱: (單位, 說明, 是否為累計值)
    "seq": ("", "資料封包序號，每送一筆加 1", True),
    "belt_speed_mps": ("m/s", "由變頻器頻率換算的輸送帶速度", False),
    "motor_rpm": ("rpm", "馬達轉速", False),
    "vfd_hz": ("Hz", "變頻器輸出頻率", False),
    "encoder_count": ("脈波", "主動滾筒編碼器累計脈波", True),
    "count_a": ("箱", "A 推桿動作完成次數", True),
    "count_b": ("箱", "B 推桿動作完成次數", True),
    "count_reject": ("箱", "PLC 預期走到尾端的剔除箱數", True),
    "fifo_len": ("箱", "等待推出的箱數（A、B 兩列合計）", False),
    "gate_count": ("箱", "檢測門光電累計次數", True),
    "gate_on_ratio": ("", "這一秒內檢測門光電為 ON 的比例", False),
    "gate_block_ms": ("ms", "最近一箱擋住檢測門光電的時間", False),
    "push_a_ms": ("ms", "A 推桿最近一次行程時間", False),
    "push_b_ms": ("ms", "B 推桿最近一次行程時間", False),
    "cam_gray": ("", "相機畫面平均灰階（0–255）", False),
    "cam_red_count": ("箱", "相機認出紅標的累計次數", True),
    "end_count": ("箱", "尾端光電累計次數（所有走到尾端的箱子）", True),
    "machine_state": ("", "RUN / PAUSE / ESTOP", False),
}


@dataclass
class Scenario:
    sid: str
    seed: int
    label: str                       # 正確答案（CLASSES 之一），不給診斷程式看
    kind: str = ""                   # 細分類，只用來分析結果
    duration: int = 180
    speed: float = 0.25
    fault_at: float = 0.0
    fault_to: float = 1e9                           # 間歇故障：到這一秒恢復正常
    severity: float = 0.0
    events: list = field(default_factory=list)      # [(秒, 指令, 值)]
    hidden: tuple = ()                              # 這次沒有接到的訊號
    drop_single: int = 0                            # 正常情況下零星掉的封包數


class Line:
    def __init__(self, sc: Scenario):
        self.sc, self.rng = sc, random.Random(sc.seed)
        self.t, self.speed, self.state, self.starved = 0.0, sc.speed, "RUN", False
        self.enc, self.phys = 0.0, 0.0
        self.next_spawn, self.i = 0.0, self.rng.randrange(len(PATTERN))
        self.boxes, self.fa, self.fb = [], [], []
        self.n = dict(gate=0, a=0, b=0, rej=0, red=0, end=0)
        self.rej_wait = 0
        self.gate_prev, self.on_t, self.block_ms, self.on_acc, self.last_edge = False, 0.0, 0.0, 0.0, -9.0
        self.push = {"a": STROKE_MS, "b": STROKE_MS}
        self.pending = []            # [(完成時間, 'a'/'b', 行程 ms)]
        self.alarms, self.muted = [], {}
        self.gray_base = CAM_GRAY + self.rng.uniform(-6, 6)
        self.pusher = self.rng.choice("ab")
        self.stuck_on = "stuck_on" in sc.kind

    # ---- 小工具 ----
    def bad(self, name: str) -> bool:
        sc = self.sc
        return (sc.label == name or sc.kind.startswith(name + ":")) and sc.fault_at <= self.t < sc.fault_to

    def alarm(self, code: str, text: str, every: float = 20.0):
        if self.t - self.muted.get(code, -1e9) >= every and self.t >= 0:
            self.muted[code] = self.t
            self.alarms.append({"t": round(self.t, 1), "code": code, "text": text})

    def gray(self) -> float:
        g = self.gray_base + self.rng.gauss(0, 1.5)
        return g * (1 - self.sc.severity) if self.bad("camera_dark") else g

    # ---- 一個小步 ----
    def step(self):
        v = self.speed * 1000.0 if self.state == "RUN" else 0.0
        d = v * DT
        enc_gain = 1.0
        if self.bad("other"):        # 編碼器聯軸器鬆動：滾筒在轉，編碼器跟不上
            enc_gain = 1 - self.sc.severity * self.rng.uniform(0.7, 1.3)
        self.enc += d / ROLLER_C_MM * ENCODER_PPR * enc_gain
        dp = d * (1 - self.sc.severity * self.rng.uniform(0.8, 1.2)) if self.bad("belt_slip") else d
        self.phys += dp
        for b in self.boxes:
            b["x"] += dp
        while self.phys >= self.next_spawn:
            if not self.starved:
                self.boxes.append({"x": self.phys - self.next_spawn, "kind": PATTERN[self.i % len(PATTERN)], "seen": False})
                self.i += 1
            self.next_spawn += PITCH_MM + self.rng.uniform(-15, 15)
        self._gate()
        self._pushers()
        keep = []
        for b in self.boxes:
            if b["x"] >= BELT_LEN_MM:
                self.n["end"] += 1
                if self.rej_wait > 0 and b.get("flag") == "R":
                    self.rej_wait -= 1
                    self.n["rej"] += 1
                else:
                    self.alarm("ALM_END_UNEXPECTED", "尾端出現非預期的箱子")
            else:
                keep.append(b)
        self.boxes = keep
        self.t += DT

    def _gate(self):
        at = next((b for b in self.boxes if GATE_X_MM <= b["x"] < GATE_X_MM + BOX_LEN_MM), None)
        on = at is not None
        if self.bad("sensor_stuck"):
            on = self.stuck_on
        if on:
            self.on_acc += DT
        if on and not self.gate_prev:
            self.on_t = self.t
            self.n["gate"] += 1
            if at is not None and not at["seen"]:
                at["seen"] = True
                self._judge(at)
            if self.bad("count_mismatch") and self.rng.random() < self.sc.severity:
                self.n["gate"] += 1                      # 光電抖動：同一箱多算一次
                at_ms = self.rng.uniform(40, 120)
                self.short = at_ms
            else:
                self.short = None
        if not on and self.gate_prev:
            ms = (self.t - self.on_t) * 1000.0
            self.block_ms = self.short if getattr(self, "short", None) else ms + self.rng.gauss(0, 8)
        if on and self.state == "RUN" and self.t - self.on_t > 5.0:
            self.alarm("ALM_GATE_BLOCKED", "檢測門光電持續 ON 超過 5 秒")
        self.gate_prev = on

    def _judge(self, b):
        red = False
        if b["kind"] == "R":
            p = min(1.0, max(0.0, (self.gray() - 45.0) / 40.0))
            red = self.rng.random() < p
        if red:
            self.n["red"] += 1
            self.rej_wait += 1
            b["flag"] = "R"
            return
        dest = "B" if b["kind"] == "B" else "A"          # 沒認出紅標，就照高度走
        b["flag"] = dest
        lead = (PUSH_A_X_MM if dest == "A" else PUSH_B_X_MM) - GATE_X_MM
        (self.fa if dest == "A" else self.fb).append(self.enc + lead / ROLLER_C_MM * ENCODER_PPR)

    def _pushers(self):
        for key, q in (("a", self.fa), ("b", self.fb)):
            if q and self.enc >= q[0] and self.state == "RUN":
                q.pop(0)
                ms = STROKE_MS + self.rng.gauss(0, 12)
                if self.bad("pusher_slow") and key == self.pusher:
                    ms *= self.sc.severity
                self.pending.append((self.t + ms / 1000.0, key, ms))
                x0 = PUSH_A_X_MM if key == "a" else PUSH_B_X_MM
                drift = self.speed * 1000.0 * (ms - STROKE_MS) / 2000.0
                for b in self.boxes:
                    if b.get("flag") == key.upper() and abs(b["x"] + drift - x0) <= HIT_WINDOW_MM:
                        self.boxes.remove(b)
                        break
        done = [p for p in self.pending if p[0] <= self.t]
        for p in done:
            self.pending.remove(p)
            self.n[p[1]] += 1
            self.push[p[1]] = p[2]
            if p[2] > 1500:
                self.alarm(f"ALM_PUSH_{p[1].upper()}_SLOW", f"{p[1].upper()} 推桿行程超過 1500 ms")

    def row(self, seq: int) -> dict:
        v = self.speed if self.state == "RUN" else 0.0
        rpm = v * 60.0 / (math.pi * ROLLER_D_M) * GEAR_RATIO
        g = self.gray()
        if g < 60:
            self.alarm("ALM_CAM_LOW_LIGHT", "相機畫面平均灰階低於 60")
        n, r = self.n, self.rng
        out = {"t": int(round(self.t)), "seq": seq, "belt_speed_mps": round(v + (r.gauss(0, 0.0015) if v else 0), 3),
               "motor_rpm": round(rpm + (r.gauss(0, 4) if v else 0)), "vfd_hz": round(rpm / MOTOR_RATED_RPM * GRID_HZ, 1),
               "encoder_count": int(self.enc), "count_a": n["a"], "count_b": n["b"], "count_reject": n["rej"],
               "fifo_len": len(self.fa) + len(self.fb), "gate_count": n["gate"], "gate_on_ratio": round(min(1.0, self.on_acc), 2),
               "gate_block_ms": round(self.block_ms), "push_a_ms": round(self.push["a"]), "push_b_ms": round(self.push["b"]),
               "cam_gray": round(g, 1), "cam_red_count": n["red"], "end_count": n["end"], "machine_state": self.state}
        self.on_acc = 0.0
        return out


def simulate(sc: Scenario) -> dict:
    """回傳 {'rows': [...], 'alarms': [...]}；rows 每秒一筆，掉包的那幾秒不會出現。"""
    ln = Line(sc)
    fault_at, sc_t = sc.fault_at, 20.0
    ln.t = -sc_t                                          # 先暖機 20 秒，讓線上有箱子
    while ln.t < -1e-6:
        ln.step()
    ln.t = 0.0
    ln.enc -= (base := ln.enc)
    ln.fa, ln.fb = [q - base for q in ln.fa], [q - base for q in ln.fb]
    ln.n = {k: 0 for k in ln.n}
    ln.alarms.clear()
    ln.muted.clear()
    ev = sorted(sc.events)
    rows, lost, k = [], set(), int(round(1 / DT))
    burst = 0
    singles = set(ln.rng.sample(range(5, max(6, sc.duration - 5)), sc.drop_single)) if sc.drop_single else set()
    last_ok = 0
    for s in range(1, sc.duration + 1):
        while ev and ev[0][0] < s:
            _, op, val = ev.pop(0)
            if op == "speed":
                ln.speed = val
                ln.alarm("INFO_SPEED", f"設定速度改為 {val:.2f} m/s", 0)
            elif op in ("PAUSE", "ESTOP", "RUN"):
                ln.state = op
                ln.alarm("INFO_STATE", {"PAUSE": "操作員暫停", "ESTOP": "緊急停止按下", "RUN": "恢復運轉"}[op], 0)
            elif op == "starve":
                ln.starved = bool(val)
        for _ in range(k):
            ln.step()
        r = ln.row(s)
        drop = s in singles
        if ln.bad("packet_loss"):
            if burst > 0:
                burst -= 1
                drop = True
            elif ln.rng.random() < sc.severity / 2.5:
                burst = ln.rng.randint(1, 3)
                drop = True
        if drop:
            lost.add(s)
            continue
        if s - last_ok > 5 and last_ok:
            ln.alarms.append({"t": s, "code": "ALM_COMM_TIMEOUT", "text": "超過 5 秒沒有收到資料"})
        last_ok = s
        r = {a: b for a, b in r.items() if a not in sc.hidden}
        r["seq"] = s
        rows.append(r)
    ln.alarms.sort(key=lambda a: a["t"])
    if "ALM" in sc.hidden:
        ln.alarms = []
    return {"rows": rows, "alarms": ln.alarms, "duration": sc.duration, "hidden": [h for h in sc.hidden if h in SIGNALS]}


# ---- 產生題庫 ----
def make_set(name: str, counts: dict, seed0: int) -> list[Scenario]:
    rng, out = random.Random(seed0), []
    normals = ["steady", "speed", "pause", "estop", "starve", "few_lost"]
    for label, n in counts.items():
        for j in range(n):
            u = (j + rng.random()) / n                    # 嚴重程度由輕到重平均分布
            sc = Scenario("", rng.randrange(1, 10**9), label, speed=rng.choice([0.20, 0.25, 0.25, 0.30]), fault_at=rng.uniform(20, 90))
            if label == "sensor_stuck":
                sc.kind = "stuck_on" if j % 2 else "stuck_off"
            elif label == "belt_slip":
                sc.severity = 0.08 + 0.27 * u
            elif label == "pusher_slow":
                sc.severity = 1.6 + 3.9 * u
            elif label == "packet_loss":
                sc.severity = 0.10 + 0.40 * u
            elif label == "count_mismatch":
                sc.severity = 0.20 + 0.50 * u
            elif label == "camera_dark":
                sc.severity = 0.30 + 0.50 * u
            elif label == "other":
                sc.severity = 0.15 + 0.35 * u
            elif label == "normal":
                sc.kind = normals[j % len(normals)]
                a = rng.uniform(30, 80)
                sc.events = {"speed": [(a, "speed", rng.choice([0.15, 0.35, 0.40]))],
                             "pause": [(a, "PAUSE", 0), (a + rng.uniform(15, 40), "RUN", 0)],
                             "estop": [(a, "ESTOP", 0), (a + rng.uniform(20, 50), "RUN", 0)],
                             "starve": [(a, "starve", 1), (a + rng.uniform(40, 70), "starve", 0)]}.get(sc.kind, [])
                sc.drop_single = rng.randint(1, 2) if sc.kind == "few_lost" else 0
            elif label == "insufficient_data":
                if j % 2 == 0:                            # 視窗太短
                    f = rng.choice(["belt_slip", "pusher_slow", "camera_dark"])
                    sc.kind, sc.duration, sc.fault_at = f"{f}:short", rng.randint(8, 15), 3.0
                    sc.severity = {"belt_slip": 0.2, "pusher_slow": 2.0, "camera_dark": 0.4}[f]
                else:                                     # 看得到尾端多出箱子，但分辨原因要用的訊號沒有接
                    f = rng.choice(["belt_slip", "pusher_slow"])
                    sc.kind, sc.severity = f"{f}:hidden", {"belt_slip": 0.28, "pusher_slow": 5.4}[f]
                    sc.hidden = ("gate_block_ms", "push_a_ms", "push_b_ms", "encoder_count", "ALM")
            out.append(sc)
    rng.shuffle(out)
    for i, sc in enumerate(out, 1):
        sc.sid = f"{name}{i:03d}"
    return out


DEV_COUNTS = dict(sensor_stuck=4, belt_slip=4, pusher_slow=4, packet_loss=4, count_mismatch=4, camera_dark=4, normal=8, insufficient_data=4, other=2)
TEST_COUNTS = dict(sensor_stuck=10, belt_slip=10, pusher_slow=10, packet_loss=10, count_mismatch=10, camera_dark=10, normal=20, insufficient_data=10, other=6)


def unforeseen_set() -> list[Scenario]:
    """U 組：rules.py 寫完、凍結之後才設計的情況，規則和提示詞都沒有針對它調整過。

    U1 間歇：故障維持 40–60 秒後自己恢復。U2 晚發生：最後 25–40 秒才出現。U3 故障同時有操作（改速度或暫停）。
    """
    rng, out = random.Random(20261224), []
    sev = dict(belt_slip=(0.15, 0.35), pusher_slow=(2.0, 5.0), count_mismatch=(0.4, 0.7), camera_dark=(0.35, 0.7), sensor_stuck=(0, 0))
    for group in ("U1", "U2", "U3"):
        for j, label in enumerate(list(sev) * 2):
            a = rng.uniform(30, 60)
            sc = Scenario("", rng.randrange(1, 10**9), label, kind=group, speed=rng.choice([0.20, 0.25, 0.30]), fault_at=a, severity=rng.uniform(*sev[label]))
            if label == "sensor_stuck":
                sc.kind += " stuck_on" if j >= 5 else " stuck_off"
            if group == "U1":
                sc.fault_to = a + rng.uniform(40, 60)
            elif group == "U2":
                sc.fault_at = sc.duration - rng.uniform(25, 40)
            else:
                b = a + rng.uniform(25, 50)
                sc.events = [(b, "speed", rng.choice([0.15, 0.35]))] if j % 2 else [(b, "PAUSE", 0), (b + rng.uniform(15, 30), "RUN", 0)]
            out.append(sc)
    rng.shuffle(out)
    for i, sc in enumerate(out, 1):
        sc.sid = f"U{i:03d}"
    return out


def dev_set() -> list[Scenario]:
    return make_set("D", DEV_COUNTS, 20261222)


def test_set() -> list[Scenario]:
    return make_set("S", TEST_COUNTS, 20261223)
