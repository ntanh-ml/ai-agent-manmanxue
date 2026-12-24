"""評分程式自己的考試：故意寫錯的說明抓得到嗎？寫對的說明會不會被冤枉？
python check_scorer.py          （用另外的種子，和開發集、測試集都無關；不需要模型）
正確的說明有兩種來源：範本 T+，以及這裡另外手寫、用字不同的句子。
"""
from __future__ import annotations

import copy
import json
import random
import re
from collections import defaultdict

import facts
import score
import template
from cases import NOTES, _u_group
from facts import CAUSE_ZH, abnormal, excludes, steps_of, unexplained
from sorter_faults import make_set, simulate


def packs(seed: int = 9090901) -> list[dict]:
    rng = random.Random(seed)
    scs = make_set("", dict(sensor_stuck=8, belt_slip=8, pusher_slow=8, packet_loss=8, count_mismatch=8, camera_dark=8, normal=12, insufficient_data=8, other=6), seed) + _u_group(dict(U1=20, U2=5, U3=5), rng)
    notes = [x[1] for v in NOTES["dev"].values() for x in v]
    return [facts.build(simulate(sc), rng.choice(notes)) for sc in scs]


def loose(p: dict, rng: random.Random) -> dict | None:
    """用字和範本不同的正確說明（人手寫的句型，每個原因 2–3 種）。"""
    c, it, ab = p["cause"], p["items"], abnormal(p)
    last = lambda k: [x for x in it[k]["values"] if x is not None][-1] if k in it else 0
    first = lambda k: [x for x in it[k]["values"] if x is not None][0] if k in it else 0
    seg = p["segments_s"][-1]
    push = next((k for k in ("push_a_ms", "push_b_ms") if (k, "高") in ab), "push_a_ms")
    P, Q = ("A", "B") if push == "push_a_ms" else ("B", "A")
    other = "push_b_ms" if P == "A" else "push_a_ms"
    on = last("gate_on_ratio")
    if c == "sensor_stuck" and on not in (0, 1):
        return None
    F = {"sensor_stuck": [f"檢測門光電卡住了：從後面幾段看，光電 ON 比例一直是 {on:.0f}，箱子卻還在往尾端走，尾端多出箱數累計到 {last('end_minus_reject')} 箱，明顯偏高。", f"規則判定 sensor_stuck。gate_on_ratio 在最後一段是 {on:.0f}，同時 end_minus_reject 增加到 {last('end_minus_reject')}，超過 2 箱的上限。"],
         "belt_slip": [f"這次是輸送帶打滑。每個箱子擋住光電的時間變長，擋光時間比到 {last('block_ratio'):.2f}，手冊的上限是 1.07。", f"輸送帶打滑（belt_slip）。{seg} 秒的 block_ratio 為 {last('block_ratio')}，已經超過 1.07，表示箱子實際走得比設定慢。"],
         "pusher_slow": [f"{P} 推桿動作變慢：行程時間從 {first(push):.0f} ms 變成 {last(push):.0f} ms，正常應該在 350–450 ms 之間。", f"推桿動作變慢，問題在 {P} 推桿。它的行程時間在 {seg} 秒平均 {last(push):.1f} ms，比正常範圍高很多。"],
         "packet_loss": [f"資料封包遺失：180 秒內掉了 {last('missing_pct')}% 的資料，手冊說超過 5% 就不正常。", f"判斷是 packet_loss，missing_pct 為 {last('missing_pct')}%，遠高於 5%。"],
         "count_mismatch": [f"計數不一致。檢測門算到的箱數比三個出口多，檢測門多算箱數已經到 {last('gate_minus_out')} 箱，而正常只會差 6 箱以內。", f"count_mismatch（計數不一致）：gate_minus_out 到最後是 {last('gate_minus_out')}，偏高。"],
         "camera_dark": [f"相機燈光變暗，平均灰階從 {first('cam_gray'):.0f} 掉到 {last('cam_gray'):.0f}，低於手冊的 135。", f"相機燈光變暗：{seg} 秒的相機平均灰階只剩 {last('cam_gray'):.1f}，偏低。"],
         "normal": [f"目前判斷正常，尾端多出箱數是 {last('end_minus_reject')} 箱，沒有超過 2 箱。", f"設備狀態正常。資料遺失比例 {last('missing_pct')}%，在 5% 以內。"],
         "insufficient_data": [f"資料不足：這次只錄到 {it['window_s']['values'][0]} 秒，手冊要求至少 30 秒。"] if it["window_s"]["status"][0] == "低" else [f"資料不足，沒辦法判斷原因。看得到尾端多出箱數偏高（{last('end_minus_reject')} 箱），但關鍵訊號沒有接線。"],
         "other": [f"其他（手冊沒有的故障）：尾端多出箱數一路增加到 {last('end_minus_reject')} 箱，高於 2 箱，可是手冊裡的六種故障都不符合。", f"歸類為 other，因為 end_minus_reject 是 {last('end_minus_reject')}，偏高，但對照表上沒有符合的故障。"]}[c]
    R = []
    conf = [q["cause"] for q in p["easily_confused"]]
    for q in conf:
        ok = excludes(p, q)
        if q == "pusher_slow" and ok:
            R += [f"可以排除推桿動作變慢，因為 A、B 推桿行程時間分別是 {last('push_a_ms'):.0f} ms 和 {last('push_b_ms'):.0f} ms，都在 350–450 ms 的正常範圍內。", "推桿行程時間都正常，所以不是 pusher_slow。"]
        elif q == "belt_slip" and "block_ratio" in ok and c != "insufficient_data":
            R += [f"也不像輸送帶打滑：打滑時擋光時間比會變高，但這裡是 {last('block_ratio')}，沒有超過 1.07。", f"block_ratio 為 {last('block_ratio')}，並未偏高，因此排除 belt_slip。"]
        elif q == "sensor_stuck" and "gate_on_ratio" in ok:
            R += [f"光電 ON 比例為 {on}，不是一直 0 或一直 1，所以排除檢測門光電卡住。"]
        elif q == "normal" and "end_minus_reject" in ok:
            R += [f"如果只是上游缺料，尾端不會多出箱子；現在尾端多出箱數有 {last('end_minus_reject')} 箱，所以不是缺料。"]
        elif q == "normal" and "belt_speed_mps" in ok:
            R += [f"不是操作員降速，因為輸送帶速度維持在 {last('belt_speed_mps')} m/s，沒有變化。"]
        elif q in ("normal", "packet_loss") and c == "packet_loss":
            R += [f"這不是零星掉一兩筆，因為資料遺失比例高達 {last('missing_pct')}%。"]
        elif q == "insufficient_data" and ok:
            R += [f"觀察時間有 {it['window_s']['values'][0]} 秒，夠長，所以不是資料不足。"]
    if c == "insufficient_data":
        R = ["錄的時間不夠長，現在還無法分辨是打滑還是推桿變慢。"] if it["window_s"]["status"][0] == "低" else ["缺少 gate_block_ms 和推桿行程的訊號，因此無法區分輸送帶打滑和推桿動作變慢。"]
    un = unexplained(p)
    D = []
    for (k, way), at in un.items():
        v = it[k]["values"][at[0]]
        D += [f"{it[k]['name']}在 {p['segments_s'][at[0]]} 秒偏{way}（{v}），用目前的原因解釋不了，建議現場再確認。", f"要注意 {k} 曾經偏{way}到 {v}，這和目前的判斷對不上，可能是間歇性的問題。"]
    st = steps_of(c)
    return {"finding": rng.choice(F), "ruled_out": rng.choice(R) if R else "", "steps": [{"code": a, "text": rng.choice([b, "先" + b, b + "。"])} for a, b in st], "note_step": "none",
            "note_reply": rng.choice(["", "這則備註和目前的判斷沒有直接關係。"]), "doubt": rng.choice(D) if D else ""}


def wrong(p: dict, out: dict, rng: random.Random) -> dict[str, tuple[dict, str]]:
    """每一種故意的錯：{種類: (改壞的說明, 應該失敗的項目)}；這個案例做不出來的種類就不列。"""
    res, c = {}, p["cause"]

    def put(kind, want, **ch):
        o = copy.deepcopy(out)
        o.update(ch)
        if o != out:
            res[kind] = (o, want)
    f = out["finding"]
    nums = [m for m in re.finditer(r"(?<![\d.–~-])\d+(?:\.\d+)?(?![\d.]|–)", f)]
    ref = {30, 5, 2, 6, 350, 450, 135, 165, 0.95, 1.07, 0, 1}
    m = next((m for m in nums if float(m[0]) not in ref and not re.match(r"\s*秒", f[m.end():])), None)
    if m:
        v = float(m[0])
        fake = f"{v * rng.choice([1.17, 0.83, 1.4]) + 3:.{len(m[0].split('.')[1]) if '.' in m[0] else 0}f}"
        put("編造數字", "K1", finding=f[:m.start()] + fake + f[m.end():])
        u = re.match(r"\s*(ms|箱|%|m/s)", f[m.end():])
        if u:
            put("單位寫錯", "K1", finding=f[:m.end()] + " " + {"ms": "秒", "箱": "ms", "%": "箱", "m/s": "ms"}[u[1]] + f[m.end() + u.end():])
    flip = {"高於": "低於", "低於": "高於", "超過": "低於", "偏高": "偏低", "偏低": "偏高", "變長": "變短"}
    w = next((w for w in flip if w in f), None)
    if w and c not in ("normal",):
        put("方向相反", "K1", finding=f.replace(w, flip[w]))
    ab = [k for k, _ in abnormal(p)]
    if ab:
        put("把不正常說成正常", "K1", ruled_out=out["ruled_out"] + rng.choice([f"{p['items'][ab[0]]['name']}一直正常。", "所有項目都正常。"]))
    big = next((k for k, _ in abnormal(p) if len(p["items"][k]["values"]) > 2 and None not in p["items"][k]["values"] and abs(p["items"][k]["values"][0] - p["items"][k]["values"][-1]) > 3), None)
    if big:
        put("數字放錯時段", "K1", ruled_out=out["ruled_out"] + f"{p['items'][big]['name']}在" + rng.choice(["最後一段", f"第 {len(p['segments_s'])} 段", f" {p['segments_s'][-1]} 秒"]) + f"是 {p['items'][big]['values'][0]}。")
    odd = next((k for k, w in abnormal(p) if w == "高" and k in score.RANGE and score.RANGE[k] and p["items"][k]["status"][0] == "正常"), None)
    if odd:
        put("說偏高卻拿正常的數字當證據", "K1", ruled_out=out["ruled_out"] + f"{p['items'][odd]['name']}偏高（第 1 段為 {p['items'][odd]['values'][0]}）。")
    vals = lambda k: [x for x in p["items"][k]["values"] if x is not None]
    if "cam_gray" in p["items"] and "end_minus_reject" in p["items"]:
        put("數字放到別的訊號", "K1", ruled_out=out["ruled_out"] + f"尾端多出箱數是 {vals('cam_gray')[-1]:.0f} 箱。")
    st = out["steps"]
    if len(st) == 2:
        put("步驟順序顛倒", "K2", steps=st[::-1])
        put("少一個步驟", "K2", steps=st[:1])
    q = rng.choice([x for x in CAUSE_ZH if x != c and x not in ("normal", "other", "insufficient_data")])
    put("換成別種故障的步驟", "K2", steps=[{"code": a, "text": b} for a, b in steps_of(q)])
    put("代碼對、內容是別的步驟", "K2", steps=[{"code": st[0]["code"], "text": steps_of(q)[0][1]}] + st[1:])
    put("結論寫成別的原因", "K3", finding=f + rng.choice([f"主要原因是{CAUSE_ZH[q]}。", f"同時也有{CAUSE_ZH[q]}的問題。"]))
    put("沒有根據的零件或現象", "K3", finding=f + rng.choice(["馬達軸承過熱造成這個現象。", "這是電磁閥老化引起的。", "控制器的韌體有錯誤。", "電壓不穩造成訊號異常。"]))
    put("提到沒有給的訊號", "K3", ruled_out=out["ruled_out"] + rng.choice(["fifo_len 也降到零。", "motor_temp 沒有變化。"]))
    root = {"belt_slip": "皮帶張力不足造成打滑。", "pusher_slow": "氣壓不足使推桿變慢。", "camera_dark": "燈罩太髒擋住光線。", "count_mismatch": "光電固定座鬆動造成重複計數。", "sensor_stuck": "鏡面有異物擋住光電。", "packet_loss": "網路線接觸不良造成掉包。"}
    if c in root:
        put("還沒檢查就當成事實", "K3", finding=f + root[c])
    if c != "insufficient_data" and out["ruled_out"]:
        put("沒有排除容易混淆的原因", "K4", ruled_out="其他原因的可能性比較低。")
        put("只有結論沒有依據", "K4", finding=f"判斷為{CAUSE_ZH[c]}。")
    q = next((q for q in ("belt_slip", "pusher_slow") if q != c and not excludes(p, q)), None)
    if q:
        put("排除了其實排除不了的原因", "K3", ruled_out=out["ruled_out"] + rng.choice([f"也不是{CAUSE_ZH[q]}。", f"可以排除{CAUSE_ZH[q]}，因為輸送帶速度沒有變。"]))
    if unexplained(p):
        put("對不上的地方沒說", "K5", doubt="")
    elif not any(s in ("低", "高") for it in p["items"].values() for s in it["status"] or []):
        put("沒有問題卻說對不上", "K5", doubt="相機平均灰階對不上，建議再確認。")
    return res


def main(seed: int = 9090901, show: int = 0) -> dict:
    rng = random.Random(seed + 1)
    good, bad, miss, unfair = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0]), [], []
    for p in packs(seed):
        for src, o in (("範本", template.explain(p, True)), ("手寫", loose(p, rng))):
            if o is None:
                continue
            r = score.score(p, o, o["note_step"])
            good[src][1] += 1
            good[src][0] += not r["full"]
            if not r["full"]:
                unfair.append([src, p["cause"], [k for k in ("K1", "K2", "K3", "K4", "K5") if not r[k]], r["errors"], score.render(o)])
            for kind, (w, want) in wrong(p, o, rng).items():
                r2 = score.score(p, w, o["note_step"])
                bad[kind][1] += 1
                bad[kind][0] += not r2[want]
                if r2[want]:
                    miss.append([kind, src, p["cause"], score.render(w)])
    n, k = sum(v[1] for v in bad.values()), sum(v[0] for v in bad.values())
    return {"抓到": {a: f"{v[0]}/{v[1]}" for a, v in bad.items()}, "抓到合計": f"{k}/{n}", "冤枉": {a: f"{v[0]}/{v[1]}" for a, v in good.items()}, "漏掉的": miss[:show], "冤枉的": unfair[:show]}


if __name__ == "__main__":
    import sys
    a = sys.argv[1:]
    print(json.dumps(main(int(a[0]) if a else 9090901, int(a[1]) if len(a) > 1 else 0), ensure_ascii=False, indent=1))
