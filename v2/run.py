"""第二版的執行入口（只用標準函式庫）。

python run.py --who model|template|plus --set dev [--tag r1]   開發集
python run.py --lock                                          鎖定程式、手冊、提示詞
python run.py --who ... --set test                            測試集，每一方只評一次
python run.py --report dev|test [--tag r1]                    三方比較
python run.py --blind dev|test [--tag r1]                     產生盲評檔（答案另存）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import time

import cases
import explain
import facts
import score
import template
from evaluate import mcnemar, wilson
from sorter_faults import simulate

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "results")
LOCK = os.path.join(OUT, "LOCK.json")
LOCKED = ("../sorter_sim.py", "../sorter_faults.py", "../tools.py", "../rules.py", "../agent.py", "../evaluate.py", "../handbook/handbook.md",
          "facts.py", "cases.py", "template.py", "explain.py", "score.py", "run.py")
KEYS = ("K1", "K2", "K3", "K4", "K5", "K6", "clean", "full")


def hashes() -> dict:
    return {f: hashlib.sha256(open(os.path.join(HERE, f), "rb").read().replace(b"\r\n", b"\n")).hexdigest()[:16] for f in LOCKED}


def _path(who: str, which: str, tag: str) -> str:
    return os.path.join(OUT, f"{who}_{which}{'_' + tag if tag else ''}.json")


def _save(path: str, x) -> None:
    os.makedirs(OUT, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(x, f, ensure_ascii=False, indent=1)


def _locked() -> bool:
    return os.path.exists(LOCK) and json.load(open(LOCK, encoding="utf-8"))["files"] == hashes()


def run(who: str, which: str, tag: str = "", limit: int = 0, resume: bool = False, pause: str = "") -> list[dict]:
    """resume：被外面的原因中斷時，從下一題接著做；已經有結果的題目不重跑。pause：這個檔案存在時，先不開始下一題。"""
    path = _path(who, which, tag)
    if which == "test":
        if not _locked():
            raise SystemExit("測試集要先鎖定：檔案必須和 LOCK.json 一致（python run.py --lock）。")
        if tag or limit:
            raise SystemExit("測試集不能只跑一部分，也不能另外加標籤。")
        if os.path.exists(path) or (os.path.exists(path + ".partial") and not resume):
            raise SystemExit("測試集已經評過（或開始過）一次，不重跑。")
    if who == "model":
        explain.warmup()
    done = json.load(open(path + ".partial", encoding="utf-8")) if resume and os.path.exists(path + ".partial") else []
    todo = cases.make(which)
    for i, c in enumerate(todo[:limit] if limit else todo, 1):
        sc = c["sc"]
        if i <= len(done):
            continue
        while pause and os.path.exists(pause):
            time.sleep(2)
        pack = facts.build(simulate(sc), c["note"])
        answer = cases.note_answer(c, pack["cause"], [x for x, _ in facts.steps_of(pack["cause"])])
        t0, meta = time.time(), {}
        if who == "model":
            out, meta = explain.explain(pack)
        else:
            out = template.explain(pack, plus=who == "plus")
        sec = round(time.time() - t0, 1)
        s = score.score(pack, out, answer)
        un = facts.unexplained(pack)
        done.append({"sid": sc.sid, "label": sc.label, "kind": sc.kind, "cause": pack["cause"], "cause_right": pack["cause"] == sc.label, "note": c["note"], "note_kind": c["note_kind"], "note_answer": answer,
                     "unexplained": [f"{k}:{w}" for k, w in un], "names_true_cause": bool(score.valid(out)) and sc.label in score.CAUSE_WORDS and any(score._norm(w) in score._norm(out["doubt"]) for w in score.CAUSE_WORDS[sc.label]),
                     "seconds": sec, "score": s, "out": out, "meta": meta, "pack": pack})
        _save(path + ".partial", done)
        if who == "model":
            print(f"{i} {sc.sid} {sec}s" + (f" {[k for k in KEYS[:6] if not s[k]]}" if which != "test" else ""), flush=True)
    _save(path, {"who": who, "set": which, "model": explain.MODEL if who == "model" else None, "time": time.strftime("%Y-%m-%d %H:%M"), "files": hashes(), "cases": done})
    return done


def rescore(tag: str) -> None:
    """只給開發集用：評分程式修過之後，用存下來的事實包和說明重新評分，不重跑模型。"""
    path = _path("model", "dev", tag)
    d = json.load(open(path, encoding="utf-8"))
    for c in d["cases"]:
        c["score"] = score.score(c["pack"], c["out"], c["note_answer"])
    d["rescored"] = hashes()["score.py"]
    _save(path, d)


def report(which: str, tag: str = "") -> dict:
    a = {}
    for w in ("model", "plus", "template"):
        p = _path(w, which, tag if w == "model" else "")
        if os.path.exists(p):
            a[w] = json.load(open(p, encoding="utf-8"))["cases"]
    res = {}
    for w, cs in a.items():
        n, wrong = len(cs), [c for c in cs if not c["cause_right"]]
        gap, no_gap, rel = [c for c in cs if c["unexplained"]], [c for c in cs if not c["unexplained"]], [c for c in cs if c["note_answer"] != "none"]
        cnt = lambda g, k: f"{sum(c['score'][k] for c in g)}/{len(g)}"
        kinds: dict[str, int] = {}
        for c in cs:
            for e in {x[1] for x in c["score"]["errors"]}:
                kinds[e] = kinds.get(e, 0) + 1
        res[w] = {**{k: f"{cnt(cs, k)} {wilson(sum(c['score'][k] for c in cs), n)}" for k in KEYS}, "K5 有對不上": cnt(gap, "K5"), "K5 沒有對不上": cnt(no_gap, "K5"), "K6 備註有關": cnt(rel, "K6"),
                  "K6 備註無關或陷阱": cnt([c for c in cs if c["note_answer"] == "none"], "K6"), "規則判錯": len(wrong), "規則判錯：有說對不上": cnt([c for c in wrong if c["unexplained"]], "K5"),
                  "規則判錯：說中真正的故障": f"{sum(c['names_true_cause'] for c in wrong)}/{len(wrong)}", "錯誤種類（題數）": kinds, "平均字數": round(sum(c["score"]["chars"] for c in cs) / n),
                  "平均秒數": round(sum(c["seconds"] for c in cs) / n, 1), "最久秒數": max(c["seconds"] for c in cs), "沒有輸出": sum(not score.valid(c["out"]) for c in cs)}
    if "model" in a:
        for w in ("plus", "template"):
            if w in a and [c["sid"] for c in a[w]] == [c["sid"] for c in a["model"]]:
                res[f"model 對 {w}（McNemar）"] = {k: mcnemar([c["score"][k] for c in a["model"]], [c["score"][k] for c in a[w]]) for k in KEYS}
    return res


def blind(which: str, tag: str = "", n: int = 12) -> None:
    """模型和 T+ 配成一對，A／B 隨機；盡量平均挑「有對不上」「備註有關」「其他」三類。"""
    m, t = (json.load(open(_path(w, which, tag if w == "model" else ""), encoding="utf-8"))["cases"] for w in ("model", "plus"))
    rng = random.Random(20261223)
    pairs = [(x, y) for x, y in zip(m, t) if score.valid(x["out"])]
    rng.shuffle(pairs)
    groups = [[p for p in pairs if p[0]["unexplained"]], [p for p in pairs if not p[0]["unexplained"] and p[0]["note_answer"] != "none"], [p for p in pairs if not p[0]["unexplained"] and p[0]["note_answer"] == "none"]]
    pick = []
    while len(pick) < min(n, len(pairs)):
        for g in groups:
            if g and len(pick) < n:
                pick.append(g.pop())
    rng.shuffle(pick)
    text, key = ["# 盲評：哪一份說明比較好用？", "", "每題兩份，看完圈一個：A 比較好／B 比較好／差不多。覺得哪裡寫錯，請寫下來。模擬資料，非實廠數據。", ""], {}
    for i, (x, y) in enumerate(pick, 1):
        flip = rng.random() < 0.5
        a, b = (y, x) if flip else (x, y)
        key[i] = {"sid": x["sid"], "A": "plus" if flip else "model", "B": "model" if flip else "plus"}
        rows = [f"| {v['name']} | {v['normal_range']} | {'、'.join('—' if q is None else f'{q:g}' for q in v['values'])} |" for v in x["pack"]["items"].values()]
        text += [f"## 第 {i} 題", "", f"操作員備註：{x['note']}", "", "| 項目 | 正常範圍 | 每一段的數值 |", "|---|---|---|", *rows, "", "**A**", "", score.render(a["out"]).replace("\n", "\n\n"), "", "**B**", "", score.render(b["out"]).replace("\n", "\n\n"), "", "我的選擇：（　）A 比較好　（　）B 比較好　（　）差不多　　寫錯的地方：", ""]
    open(os.path.join(OUT, f"blind_{which}.md"), "w", encoding="utf-8").write("\n".join(text))
    _save(os.path.join(OUT, f"blind_{which}_key.json"), key)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--who", choices=["model", "template", "plus"])
    ap.add_argument("--set", choices=["dev", "calib", "test"], default="dev")
    ap.add_argument("--tag", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--pause-file", default="")
    ap.add_argument("--rescore-dev", metavar="TAG")
    ap.add_argument("--lock", action="store_true")
    ap.add_argument("--report", choices=["dev", "calib", "test"])
    ap.add_argument("--blind", choices=["dev", "calib", "test"])
    q = ap.parse_args()
    if q.lock:
        if os.path.exists(LOCK):
            raise SystemExit("已經鎖定過；要改請先寫明原因。")
        _save(LOCK, {"time": time.strftime("%Y-%m-%d %H:%M"), "files": hashes()})
        print("已鎖定。")
    elif q.rescore_dev:
        rescore(q.rescore_dev)
    elif q.report:
        print(json.dumps(report(q.report, q.tag), ensure_ascii=False, indent=1))
    elif q.blind:
        blind(q.blind, q.tag)
    else:
        run(q.who, q.set, q.tag, q.limit, q.resume, q.pause_file)
