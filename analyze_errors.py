"""評分之後的錯誤分析：答錯的題目，是讀錯資料，還是讀對了卻對應到錯的原因？
用法：python analyze_errors.py（只讀 results/agent_test.json，不呼叫模型，也不改分數）
做法：把 Agent 交件時填的 checks 表，跟程式算出來的 status 逐項比對。"""
from __future__ import annotations

import json
import os
from collections import Counter

from sorter_faults import simulate, test_set
from tools import CaseTools

HERE = os.path.dirname(os.path.abspath(__file__))
LOW, HIGH = {"低", "一直是 0"}, {"高", "一直是 1"}


def expected(status) -> str:
    """照提示詞的規定：沒有接填 not_connected；至少兩段不正常才算不正常（整份資料只有一段時，一段就算）。"""
    if status == "沒有接":
        return "not_connected"
    seen = [x for x in status if x is not None]
    need = 1 if len(seen) == 1 else 2
    low, high = sum(x in LOW for x in seen), sum(x in HIGH for x in seen)
    if max(low, high) < need:
        return "normal"
    return "too_high" if high > low else "too_low"


def main() -> None:
    cases = {c["sid"]: c for c in json.load(open(os.path.join(HERE, "results", "agent_test.json"), encoding="utf-8"))["cases"]}
    table, misread, back = Counter(), [], [0, 0]
    for s in test_set():
        c = cases[s.sid]
        want = {q: expected(v["status"]) for q, v in CaseTools(simulate(s)).overview()["compare"].items()}
        wrong = {q: (w, c["checks"].get(q)) for q, w in want.items() if c["checks"].get(q) != w}
        table[(c["right"], not wrong)] += 1
        if wrong and not c["right"]:
            misread.append(f"{s.sid} {c['label']} → {c['cause']} {wrong}")
        if c["sent_back"]:
            back[0] += 1
            back[1] += c["cause"] != c["sent_back"]["cause"]
    print(f"答對 {table[(True, True)] + table[(True, False)]} 題，答錯 {table[(False, True)] + table[(False, False)]} 題")
    print(f"答錯的題目裡：checks 表全部填對 {table[(False, True)]} 題，checks 表有填錯 {table[(False, False)]} 題")
    print(f"被退回 {back[0]} 題，其中改了原因的 {back[1]} 題")
    print("\n".join(misread))


if __name__ == "__main__":
    main()
