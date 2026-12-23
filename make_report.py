"""把 results/*.json 整理成 README 的結果表：python make_report.py"""
from __future__ import annotations

import json
import os
import re

from evaluate import mcnemar

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {"sensor_stuck": ("光電卡住", "Sensor stuck"), "belt_slip": ("輸送帶打滑", "Belt slip"), "pusher_slow": ("推桿變慢", "Slow pusher"),
         "packet_loss": ("封包遺失", "Packet loss"), "count_mismatch": ("計數不一致", "Count mismatch"), "camera_dark": ("相機燈光變暗", "Dark camera"),
         "normal": ("正常", "Normal"), "insufficient_data": ("資料不足", "Not enough data"), "other": ("手冊沒有的故障", "Fault not in handbook")}


def load(name: str):
    p = os.path.join(HERE, "results", name + ".json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def table(which: str, i: int) -> str:
    r, a = load("rules_" + which), load("agent_" + which)
    if not r or not a:
        return ("（還沒執行）", "(not run yet)")[i]
    assert [c["sid"] for c in r["cases"]] == [c["sid"] for c in a["cases"]] and r["files"] == a["files"]
    R, A, T = r["summary"], a["summary"], lambda *x: x[i]
    f = lambda s: f"{s['right']}/{s['n']}（{s['accuracy']:.1%}）" if i == 0 else f"{s['right']}/{s['n']} ({s['accuracy']:.1%})"
    ci = lambda s: f"{s['ci95'][0]:.1%}–{s['ci95'][1]:.1%}"
    k = lambda v: f"{v[0]}/{v[1]}" if v[1] else "—"
    m = mcnemar([c["right"] for c in a["cases"]], [c["right"] for c in r["cases"]])
    p = "< 0.0001" if m["p"] < 0.0001 else f"= {m['p']}"
    out = [T("| 項目 | Agent | 手寫規則 |", "| Measure | Agent | Rules |"), "|---|---|---|",
           f"| **{T('原因答對', 'Correct cause')}** | **{f(A)}** | **{f(R)}** |", f"| {T('95% 信賴區間', '95% confidence interval')} | {ci(A)} | {ci(R)} |",
           f"| {T('正常被說成故障', 'False alarms on normal cases')} | {k(A['false_alarm'])} | {k(R['false_alarm'])} |",
           f"| {T('故障被說成正常', 'Faults called normal')} | {k(A['missed_fault'])} | {k(R['missed_fault'])} |",
           f"| {T('下一步正確', 'Right next step')} | {k(A['next_step_ok'])} | {k(R['next_step_ok'])} |",
           f"| {T('證據數字正確', 'Cited numbers that are real')} | {k(A['evidence_numbers_ok'])} | — |",
           f"| {T('第一次交件就全對（沒有被退回）', 'Right on the first submission, not sent back')} | {k(A['right_first_try'])} | — |",
           f"| {T('第一次交件的原因答對', 'Correct cause in the first submission')} | {k(A['first_cause_right'])} | — |",
           f"| {T('第一次交件被退回', 'First answer sent back by the checks')} | {k(A['sent_back'])} | — |",
           f"| {T('沒有交出結果', 'No answer')} | {A['no_answer']} | {R['no_answer']} |",
           f"| {T('每題平均時間', 'Mean time per case')} | {A['seconds_mean']} s | < 0.1 s |", ""]
    if which == "test":
        out += [T("| 類別 | Agent | 手寫規則 |", "| Class | Agent | Rules |"), "|---|---|---|"]
        out += [f"| {NAMES[c][i]} | {A['by_class'][c]['right']}/{A['by_class'][c]['n']} | {R['by_class'][c]['right']}/{R['by_class'][c]['n']} |" for c in NAMES if c in A["by_class"]] + [""]
    else:
        g = {"U1": ("自己恢復", "Recovers by itself"), "U2": ("最後才發生", "Starts near the end"), "U3": ("和操作同時", "With operator action")}
        n = lambda d, q: "{}/{}".format(sum(c["right"] for c in d["cases"] if c["kind"].startswith(q)), sum(c["kind"].startswith(q) for c in d["cases"]))
        out += [T("| 分組 | Agent | 手寫規則 |", "| Group | Agent | Rules |"), "|---|---|---|"] + [f"| {v[i]} | {n(a, q)} | {n(r, q)} |" for q, v in g.items()] + [""]
    out.append(T(f"配對比較：只有 Agent 答對 {m['only_first_right']} 題，只有規則答對 {m['only_second_right']} 題，McNemar 精確檢定 p {p}。",
                 f"Paired comparison: only the agent was right in {m['only_first_right']} cases, only the rules in {m['only_second_right']}; exact McNemar p {p}."))
    return "\n".join(out)


if __name__ == "__main__":
    p = os.path.join(HERE, "README.md")
    s = open(p, encoding="utf-8").read()
    for i, tag in enumerate(("ZH", "EN")):
        body = "\n\n".join([("#### 測試集 96 題", "#### Test set, 96 cases")[i], table("test", i), ("#### U 組 30 題", "#### Set U, 30 cases")[i], table("unforeseen", i)])
        s = re.sub(rf"(<!-- RESULT_{tag} -->\n).*?(\n<!-- /RESULT_{tag} -->)", lambda m: m[1] + body + m[2], s, flags=re.S)
    open(p, "w", encoding="utf-8", newline="\n").write(s)
    print("README updated")
