"""給 Agent 用的五個「唯讀」工具。這裡沒有任何會改變設備或資料的函式。"""
from __future__ import annotations

import os
import re

from sorter_faults import SIGNALS

DERIVED = ("samples", "block_ratio", "gate_minus_out", "end_minus_reject", "missing_pct", "window_s")
RANGES = {"block_ratio": (0.95, 1.07), "push_a_ms": (350, 450), "push_b_ms": (350, 450), "cam_gray": (135, 165),
          "gate_minus_out": (-6, 6), "end_minus_reject": (0, 2)}          # 手冊寫的範圍；只比大小，不判斷原因
HANDBOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "handbook", "handbook.md")


def _num(x):
    return round(float(x), 3) if isinstance(x, float) else x


class CaseTools:
    """綁定一個案例的資料；每次回傳的數字都記在 self.seen，評分時用來核對證據。"""

    def __init__(self, data: dict):
        self.rows, self.alarms, self.duration = data["rows"], data["alarms"], data["duration"]
        self.hidden = set(data["hidden"])
        self.seen: dict[str, set] = {}
        self.calls: list[tuple[str, dict]] = []
        self.sections: set[str] = set()          # 查過手冊哪幾節

    def _note(self, name: str, *vals):
        self.seen.setdefault(name, set()).update(float(v) for v in vals if isinstance(v, (int, float)))

    def list_signals(self) -> dict:
        self.calls.append(("list_signals", {}))
        n = len(self.rows)
        self._note("seq", n, self.duration)
        states = []
        for r in self.rows:
            if "machine_state" in r and (not states or states[-1][1] != r["machine_state"]):
                states.append([r["t"], r["machine_state"]])
        return {"window_s": self.duration, "expected_samples": self.duration, "received_samples": n,
                "machine_state_changes": states,
                "available": {k: f"{d}{'（' + u + '）' if u else ''}{'，累計值' if c else ''}" for k, (u, d, c) in SIGNALS.items()
                              if k not in self.hidden and k != "machine_state"},
                "not_connected": sorted(self.hidden)}

    def overview(self, buckets: int = 6) -> dict:
        """把整段時間切成幾段，一個項目一列；加減和比例都由程式算好，不讓模型自己算。要不要緊、是什麼原因，由模型判斷。"""
        self.calls.append(("overview", {}))
        k, first, segs = max(2, min(9, int(buckets), self.duration // 5)), self.rows[0], []
        w, has = self.duration / k, lambda n: n not in self.hidden
        mean = lambda part, n: round(sum(r[n] for r in part) / len(part), 2) if has(n) and part else None
        plain, totals = ("belt_speed_mps", "gate_on_ratio", "gate_block_ms", "push_a_ms", "push_b_ms", "cam_gray"), ("gate_count", "count_a", "count_b", "end_count", "count_reject")
        for i in range(k):
            lo, hi = i * w, (i + 1) * w
            part = [r for r in self.rows if lo < r["t"] <= hi]
            d = {"t": f"{lo:.0f}-{hi:.0f}", "samples": len(part)}
            if part:
                inc = {n: part[-1][n] - first[n] for n in totals if has(n)}
                run = [r["gate_block_ms"] * r["belt_speed_mps"] / 300 for r in part if r["machine_state"] == "RUN" and r["belt_speed_mps"] > 0.05] if has("gate_block_ms") else []
                d.update({n: mean(part, n) for n in plain})
                d["block_ratio"] = round(sum(run) / len(run), 2) if run else None
                d.update({n + "_total": v for n, v in inc.items()})
                d["end_minus_reject"] = inc["end_count"] - inc["count_reject"]
                d["gate_minus_out"] = inc["gate_count"] - inc["count_a"] - inc["count_b"] - inc["end_count"]
            for n, v in d.items():
                if n != "t" and v is not None:
                    self._note(n[:-6] if n.endswith("_total") else n, v)
                    self._note(n, v)
            segs.append(d)
        src = {"block_ratio": "gate_block_ms"}
        row = lambda n: [d.get(n) for d in segs] if has(src.get(n, n)) else "沒有接"
        n_all = [d["samples"] for d in segs]

        def status(q):
            """跟手冊的範圍比大小，每段寫「低」「正常」「高」。原因由模型判斷。"""
            v = row(q)
            if v == "沒有接":
                return "沒有接"
            if q == "samples":
                return ["低" if x < 0.95 * w - 2 else "正常" for x in n_all]
            if q == "gate_on_ratio":
                return [None if x is None else "一直是 0" if x == 0 else "一直是 1" if x == 1 else "正常" for x in v]
            lo, hi = RANGES[q]
            return [None if x is None else "低" if x < lo else "高" if x > hi else "正常" for x in v]

        n, lost = len(self.rows), round(100 * (1 - len(self.rows) / self.duration), 1)
        self._note("samples", n), self._note("missing_pct", lost), self._note("window_s", self.duration)
        normal = {"samples": f"每段約 {w:.0f} 筆，少 1–2 筆正常", "gate_on_ratio": "約 0.6；一直是 0 或一直是 1 不正常", "block_ratio": "0.95–1.07", "push_a_ms": "350–450", "push_b_ms": "350–450",
                  "cam_gray": "135–165", "gate_minus_out": "−6 到 6", "end_minus_reject": "0–2"}
        about = {"block_ratio": "gate_block_ms × 速度 ÷ 300，大於 1 表示箱子擋光比設定的速度久", "gate_minus_out": "檢測門比三個出口多算的箱數，從開始累計", "end_minus_reject": "尾端比剔除多出來的箱數，從開始累計"}
        return {"window_s": self.duration, "window_status": "不到 30 秒" if self.duration < 30 else "夠長", "received_samples": n, "missing_pct": lost,
                "missing_status": "少 5% 以上" if lost > 5 else "正常", "segments": [d["t"] for d in segs],
                "compare": {q: {"normal_range": r, "values": row(q), "status": status(q), **({"about": about[q]} if q in about else {})} for q, r in normal.items()},
                "reference": {**{q: row(q) for q in ("belt_speed_mps", "gate_block_ms")}, **{q + "_total": ([d.get(q + "_total") for d in segs] if has(q) else "沒有接") for q in totals}},
                "notes": "values 依時間順序，一段一個數字，是那一段的平均。status 是程式把 values 跟 normal_range 比大小的結果，一段一個，低、正常或高；只比大小，不代表原因。null 是那一段沒有資料可以算（例如停機），不是沒有接；沒有接會直接寫「沒有接」。*_total 是從開始累計的增加量。"}

    def read_signal(self, name: str, t_from: float = 0, t_to: float = 1e9, buckets: int = 6) -> dict:
        self.calls.append(("read_signal", {"name": name, "t_from": t_from, "t_to": t_to, "buckets": buckets}))
        if name not in SIGNALS or name == "machine_state":
            if name in DERIVED:
                return {"error": f"{name} 是算出來的項目，不是訊號，也不是沒有接。數值在 overview 的 compare 裡。"}
            return {"error": f"沒有這個訊號：{name}。請用 list_signals 看有哪些。"}
        if name in self.hidden:
            return {"error": f"{name} 這次沒有接線，讀不到資料。"}
        a, b = max(0.0, float(t_from)), min(float(self.duration), float(t_to))
        k = max(1, min(12, int(buckets)))
        rows = [r for r in self.rows if a <= r["t"] <= b]
        if not rows or b <= a:
            return {"error": "這段時間沒有資料。"}
        cum, out, w = SIGNALS[name][2], [], (b - a) / k
        for i in range(k):
            lo, hi = a + i * w, a + (i + 1) * w
            part = [r for r in rows if lo < r["t"] <= hi or (i == 0 and r["t"] == lo)]
            if not part:
                out.append({"t": f"{lo:.0f}-{hi:.0f}", "n": 0})
                continue
            v = [r[name] for r in part]
            if cum:
                d = {"t": f"{lo:.0f}-{hi:.0f}", "n": len(v), "first": v[0], "last": v[-1], "increase": v[-1] - v[0]}
            else:
                d = {"t": f"{lo:.0f}-{hi:.0f}", "n": len(v), "min": _num(min(v)), "mean": _num(round(sum(v) / len(v), 3)), "max": _num(max(v))}
            out.append(d)
            self._note(name, *[x for q, x in d.items() if q != "t"])
        res = {"name": name, "unit": SIGNALS[name][0], "buckets": out}
        if cum:
            res["total_increase"] = rows[-1][name] - rows[0][name]
            self._note(name, res["total_increase"])
        return res

    def read_alarms(self) -> dict:
        self.calls.append(("read_alarms", {}))
        by: dict[str, dict] = {}
        for x in self.alarms:
            q = by.setdefault(x["code"], {"code": x["code"], "text": x["text"], "count": 0, "first_t": x["t"], "last_t": x["t"]})
            q["count"] += 1
            q["last_t"] = x["t"]
            if x["code"].startswith("INFO"):
                q.setdefault("all", []).append([x["t"], x["text"]])
        for q in by.values():
            self._note("alarm", q["count"], q["first_t"], q["last_t"])
        return {"alarms": list(by.values())}

    def search_handbook(self, query: str) -> dict:
        self.calls.append(("search_handbook", {"query": query}))
        secs = load_handbook()
        words = set(re.findall(r"[a-z_]{3,}", query.lower())) | {query[i:i + 2] for i in range(len(query) - 1) if re.match(r"[\u4e00-\u9fff]{2}", query[i:i + 2])}
        score = lambda s: sum(s["body"].lower().count(w) + 20 * (w in s["title"].lower()) for w in words)
        best = [s for s in sorted(secs[2:], key=score, reverse=True)[:1] if score(s) > 0]
        self.sections.update(s["title"].split()[-1] for s in best)
        return {"sections": [{"title": s["title"], "text": s["body"]} for s in best]} if best else {"error": "找不到。query 請寫故障名稱，例如 belt_slip。"}


def load_handbook() -> list[dict]:
    with open(HANDBOOK, encoding="utf-8") as f:
        parts = re.split(r"^## ", f.read(), flags=re.M)[1:]
    return [{"title": p.split("\n", 1)[0].strip(), "body": p.split("\n", 1)[1].strip()} for p in parts]


VALID_STEPS = {"normal": {"N1"}, "insufficient_data": {"N2"}, "other": {"N3"}, "sensor_stuck": {"S1", "S2"}, "belt_slip": {"B1", "B2"},
               "pusher_slow": {"P1", "P2"}, "packet_loss": {"L1", "L2"}, "count_mismatch": {"C1", "C2"}, "camera_dark": {"K1", "K2"}}
