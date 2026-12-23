"""評分：python evaluate.py --who rules|agent --set dev|test|unforeseen [--repeat 1] [--limit N]
結果寫到 results/<who>_<set>[_rN].json。評分方法先寫好才執行（見 README「怎麼評分」）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import time

import agent
import rules
from sorter_faults import CLASSES, FAULTS, dev_set, simulate, test_set, unforeseen_set
from tools import VALID_STEPS

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = os.path.join(HERE, "results", "LOCK.json")
LOCKED_FILES = ("sorter_sim.py", "sorter_faults.py", "tools.py", "rules.py", "agent.py", "evaluate.py", "handbook/handbook.md")


def hashes() -> dict:
    return {f: hashlib.sha256(open(os.path.join(HERE, f), "rb").read().replace(b"\r\n", b"\n")).hexdigest()[:16] for f in LOCKED_FILES}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - h) / d, 3), round((c + h) / d, 3)]


def mcnemar(a: list[bool], b: list[bool]) -> dict:
    """配對精確檢定：只看兩者答得不一樣的案例。"""
    x, y = sum(p and not q for p, q in zip(a, b)), sum(q and not p for p, q in zip(a, b))
    n = x + y
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(x, y) + 1)) / 2 ** n) if n else 1.0
    return {"only_first_right": x, "only_second_right": y, "p": round(p, 4)}


def cited_ok(ans: dict, seen: dict) -> tuple[int, int]:
    """證據裡的每個數字，要等於該訊號被工具回傳過的某個值（容許四捨五入）。"""
    return sum(agent.cited(e, seen) for e in ans["evidence"]), len(ans["evidence"])


def score(cases: list[dict]) -> dict:
    n = len(cases)
    right = sum(c["right"] for c in cases)
    by = {}
    for k in CLASSES:
        g = [c for c in cases if c["label"] == k]
        if g:
            by[k] = {"n": len(g), "right": sum(c["right"] for c in g), "answers": {a: sum(c["cause"] == a for c in g) for a in {c["cause"] for c in g}}}
    norm, fault = [c for c in cases if c["label"] == "normal"], [c for c in cases if c["label"] in FAULTS + ("other",)]
    ev = [c for c in cases if c["cited_total"]]
    return {"n": n, "right": right, "accuracy": round(right / n, 3), "ci95": wilson(right, n), "by_class": by,
            "false_alarm": [sum(c["cause"] not in ("normal", "insufficient_data") for c in norm), len(norm)],
            "missed_fault": [sum(c["cause"] == "normal" for c in fault), len(fault)],
            "evidence_numbers_ok": [sum(c["cited_ok"] for c in cases), sum(c["cited_total"] for c in cases)],
            "cases_with_wrong_number": [sum(c["cited_ok"] < c["cited_total"] for c in ev), len(ev)],
            "next_step_ok": [sum(c["step_ok"] for c in cases), n],
            "right_first_try": [sum(c["right"] and not c["sent_back"] for c in cases), n],
            "first_cause_right": [sum((c["sent_back"]["cause"] if c["sent_back"] else c["cause"]) == c["label"] for c in cases), n],
            "sent_back": [sum(bool(c["sent_back"]) for c in cases), n],
            "no_answer": sum(c["cause"] is None for c in cases),
            "seconds_mean": round(sum(c["seconds"] for c in cases) / n, 1), "seconds_max": max(c["seconds"] for c in cases),
            "calls_mean": round(sum(c["n_calls"] for c in cases) / n, 1)}


def run(who: str, which: str, repeat: int = 1, limit: int = 0) -> dict:
    if which != "dev":
        lock = json.load(open(LOCK, encoding="utf-8")) if os.path.exists(LOCK) else None
        if not lock or lock["files"] != hashes():
            raise SystemExit("測試集要先鎖定：程式、手冊、提示詞和 LOCK.json 必須一致（python evaluate.py --lock）。")
    scs = {"dev": dev_set, "test": test_set, "unforeseen": unforeseen_set}[which]()
    scs = scs[:limit] if limit else scs
    name = f"{who}_{which}" + (f"_r{repeat}" if repeat > 1 else "")
    path, cases = os.path.join(HERE, "results", name + ".json"), []
    if which != "dev" and os.path.exists(path):
        raise SystemExit(f"{name} 已經評過一次，不重跑。")
    for i, sc in enumerate(scs, 1):
        data = simulate(sc)
        t0 = time.time()
        a = rules.diagnose(data) if who == "rules" else agent.diagnose(data)
        good, total = cited_ok(a, a.get("seen", {})) if who == "agent" else (len(a["evidence"]), len(a["evidence"]))
        cases.append({"sid": sc.sid, "label": sc.label, "kind": sc.kind, "severity": round(sc.severity, 3), "cause": a["cause"], "right": a["cause"] == sc.label,
                      "evidence": a["evidence"], "cited_ok": good, "cited_total": total, "next_step": a["next_step"],
                      "step_ok": str(a["next_step"]) in VALID_STEPS[sc.label], "explanation": a.get("explanation", ""), "checks": a.get("checks"), "match": a.get("match", ""), "ctx_max": a.get("ctx_max"), "error": a.get("error"), "sent_back": a.get("sent_back"),
                      "calls": a.get("calls", []), "n_calls": len(a.get("calls", [])), "seconds": a.get("seconds", round(time.time() - t0, 3))})
        if who == "agent":
            c = cases[-1]
            print(f"{i}/{len(scs)} {c['sid']} {c['seconds']}s calls={c['n_calls']}" + ("" if which != "dev" else f" {c['label']} -> {c['cause']} {'OK' if c['right'] else 'X'} {c['error'] or ''}"), flush=True)
        os.makedirs(os.path.dirname(path), exist_ok=True)      # 每題存一次，中途停止也看得到做到哪裡
        json.dump(cases, open(path + ".partial", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    res = {"who": who, "set": which, "model": agent.MODEL if who == "agent" else None, "time": time.strftime("%Y-%m-%d %H:%M"), "files": hashes(), "summary": score(cases), "cases": cases}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(res, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--who", choices=["rules", "agent"])
    ap.add_argument("--set", choices=["dev", "test", "unforeseen"], default="dev")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--lock", action="store_true", help="鎖定目前的程式、手冊、提示詞，之後才能評測試集")
    q = ap.parse_args()
    if q.lock:
        if os.path.exists(LOCK):
            raise SystemExit("已經鎖定過；要改請先在 README 寫明原因。")
        json.dump({"time": time.strftime("%Y-%m-%d %H:%M"), "files": hashes()}, open(LOCK, "w", encoding="utf-8"), indent=1)
        print("已鎖定。")
    else:
        print(json.dumps(run(q.who, q.set, q.repeat, q.limit)["summary"], ensure_ascii=False, indent=1))
