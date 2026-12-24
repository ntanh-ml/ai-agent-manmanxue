"""對照組：事先寫好的句子，不用模型。輸入和輸出的格式跟 explain.py 一樣。

explain(pack)             T ：每個原因一組固定句子，填入數字；不看備註，也不提對不上的地方。
explain(pack, plus=True)  T+：再加上「這個原因沒有解釋到的項目」和「備註跟檢查步驟的字重疊」兩段程式。
"""
from __future__ import annotations

from facts import CAUSE_ZH, POINTS_TO, abnormal, excludes, steps_of, unexplained

STOP = set("的是有沒了在看和一")


def _num(x) -> str:
    return f"{x:g}"


def _val(pack: dict, k: str, at: int | None = None) -> str:
    """某個項目的一個數字（預設最後一個有值的段），含單位。"""
    it = pack["items"][k]
    v = it["values"][at] if at is not None else [x for x in it["values"] if x is not None][-1]
    return f"{_num(v)}{' ' + it['unit'] if it['unit'] not in ('', '%') else it['unit']}"


def _name(pack, k):
    return pack["items"][k]["name"]


def finding(p: dict) -> str:
    c, it, ab = p["cause"], p["items"], abnormal(p)
    head = f"判斷為{CAUSE_ZH[c]}（{c}）："
    if c == "sensor_stuck":
        v = [x for x in it["gate_on_ratio"]["values"] if x is not None][-1]
        return head + f"光電 ON 比例後段是 {_num(v)}，尾端多出箱數 {_val(p, 'end_minus_reject')}，高於正常範圍 0–2 箱。"
    if c == "belt_slip":
        return head + f"擋光時間比 {_val(p, 'block_ratio')}，高於正常範圍 0.95–1.07，輸送帶速度 {_val(p, 'belt_speed_mps')}。"
    if c == "pusher_slow":
        k = next((k for k in ("push_a_ms", "push_b_ms") if (k, "高") in ab), "push_a_ms")
        return head + f"{_name(p, k)} {_val(p, k)}，高於正常範圍 350–450 ms。"
    if c == "packet_loss":
        return head + f"資料遺失比例 {_val(p, 'missing_pct')}，超過 5%。"
    if c == "count_mismatch":
        return head + f"檢測門多算箱數 {_val(p, 'gate_minus_out')}，高於正常範圍 −6 到 6 箱。"
    if c == "camera_dark":
        return head + f"相機平均灰階 {_val(p, 'cam_gray')}，低於正常範圍 135–165。"
    if c == "insufficient_data":
        if it["window_s"]["status"][0] == "低":
            return head + f"觀察時間只有 {_val(p, 'window_s')}，不到 30 秒。"
        return head + f"尾端多出箱數 {_val(p, 'end_minus_reject')}，高於正常範圍 0–2 箱，但是分辨原因要用的訊號沒有接。"
    if c == "other":
        return head + f"尾端多出箱數 {_val(p, 'end_minus_reject')}，高於正常範圍 0–2 箱，和手冊的六種故障都對不上。"
    return f"判斷為正常（normal）：尾端多出箱數 {_val(p, 'end_minus_reject')}，在正常範圍 0–2 箱內。"


def ruled_out(p: dict) -> str:
    c = p["cause"]
    if c == "insufficient_data":
        if p["items"]["window_s"]["status"][0] == "低":
            return "時間太短，還不能分辨是哪一種故障，也不能說是正常。"
        return "還不能分辨是輸送帶打滑還是推桿動作變慢，因為這些訊號沒有接：" + "、".join(p["not_connected"]) + "。"
    for q in (x["cause"] for x in p["easily_confused"]):
        ok = excludes(p, q)
        if q == "normal":
            if "belt_speed_mps" in ok:
                return "不是操作員降速：輸送帶速度沒有變。"
            if "end_minus_reject" in ok:
                return f"不是上游沒有來料：沒有來料時尾端不會多出箱子，這裡尾端多出箱數 {_val(p, 'end_minus_reject')}，是偏高的。"
            if "missing_pct" in ok:
                return f"不是零星少一兩筆：資料遺失比例 {_val(p, 'missing_pct')}，超過 5%。"
        elif q == "insufficient_data" and ok:
            return f"不是資料不足：觀察時間 {_val(p, 'window_s')}，超過 30 秒。"
        elif q == "pusher_slow" and ok:
            return f"不是推桿動作變慢：A 推桿行程時間 {_val(p, 'push_a_ms')}、B 推桿行程時間 {_val(p, 'push_b_ms')}，後段都正常。"
        elif ok:
            k = sorted(ok)[0]
            return f"不是{CAUSE_ZH[q]}：{_name(p, k)} {_val(p, k)}，" + ("沒有偏高。" if q == "belt_slip" else "後段正常。")
    return ""


def doubt(p: dict) -> str:
    out = []
    for (k, way), at in unexplained(p).items():
        q = POINTS_TO.get((k, way))
        seg = "整段時間" if len(p["items"][k]["values"]) == 1 else f"{p['segments_s'][at[0]]} 秒那一段"
        out.append(f"{_name(p, k)}在{seg}是 {_val(p, k, at[0])}，偏{way}" + (f"，可能和{CAUSE_ZH[q]}有關" if q and q != p["cause"] else ""))
    return "這個原因沒有解釋到：" + "；".join(out) + "。建議到現場再確認。" if out else ""


def match_note(note: str, steps: list[tuple[str, str]]) -> str:
    """備註和步驟文字有幾組相同的兩字詞；一組都沒有就是 none。"""
    bi = lambda s: {s[i:i + 2] for i in range(len(s) - 1) if all("\u4e00" <= c <= "\u9fff" for c in s[i:i + 2]) and not set(s[i:i + 2]) & STOP}
    best = max(((len(bi(note) & bi(t)), -i, c) for i, (c, t) in enumerate(steps)), default=(0, 0, "none"))
    return best[2] if best[0] else "none"


def explain(pack: dict, plus: bool = False) -> dict:
    steps = steps_of(pack["cause"])
    code = match_note(pack["operator_note"], steps) if plus else "none"
    return {"finding": finding(pack), "ruled_out": ruled_out(pack), "steps": [{"code": c, "text": t} for c, t in steps], "note_step": code,
            "note_reply": f"操作員的備註和 {code} 有關，檢查時請一起看。" if code != "none" else "", "doubt": doubt(pack) if plus else ""}
