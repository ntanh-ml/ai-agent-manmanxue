"""把一個案例整理成「事實包」：模型和範本拿到的輸入完全一樣。

數字只來自第一版的唯讀工具（../tools.py）和規則（../rules.py），這兩個檔案沒有改過。
原因由規則決定；這裡不說規則對不對，也不知道正確答案。
"""
from __future__ import annotations

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import rules  # noqa: E402
from tools import RANGES, CaseTools, load_handbook  # noqa: E402

CAUSE_ZH = {"sensor_stuck": "檢測門光電卡住", "belt_slip": "輸送帶打滑", "pusher_slow": "推桿動作變慢", "packet_loss": "資料封包遺失", "count_mismatch": "計數不一致",
            "camera_dark": "相機燈光變暗", "normal": "正常", "insufficient_data": "資料不足", "other": "其他（手冊沒有的故障）"}
ITEMS = {  # 項目: (中文名稱, 單位)
    "window_s": ("觀察時間", "秒"), "missing_pct": ("資料遺失比例", "%"), "samples": ("每段收到筆數", "筆"), "gate_on_ratio": ("光電 ON 比例", ""),
    "block_ratio": ("擋光時間比", ""), "push_a_ms": ("A 推桿行程時間", "ms"), "push_b_ms": ("B 推桿行程時間", "ms"), "cam_gray": ("相機平均灰階", ""),
    "gate_minus_out": ("檢測門多算箱數", "箱"), "end_minus_reject": ("尾端多出箱數", "箱"), "belt_speed_mps": ("輸送帶速度", "m/s")}
# 容易混淆的原因（依手冊的「容易混淆」和徵兆對照表整理，每個原因固定，和案例無關）
CONFUSED = {"sensor_stuck": ("normal", "pusher_slow"), "belt_slip": ("normal", "pusher_slow"), "pusher_slow": ("belt_slip", "sensor_stuck"), "packet_loss": ("normal", "insufficient_data"),
            "count_mismatch": ("sensor_stuck", "belt_slip"), "camera_dark": ("sensor_stuck", "pusher_slow"), "normal": ("belt_slip", "sensor_stuck", "packet_loss"),
            "insufficient_data": ("belt_slip", "pusher_slow"), "other": ("belt_slip", "pusher_slow", "sensor_stuck")}
# 手冊那一節已經寫到的異常項目和方向；不在這裡的，就是「這個原因沒有解釋到」
EXPLAINED = {"sensor_stuck": {("gate_on_ratio", "低"), ("gate_on_ratio", "高"), ("end_minus_reject", "高"), ("gate_minus_out", "低")},
             "belt_slip": {("block_ratio", "高"), ("end_minus_reject", "高"), ("gate_minus_out", "低")},
             "pusher_slow": {("push_a_ms", "高"), ("push_b_ms", "高"), ("end_minus_reject", "高"), ("gate_minus_out", "低")},
             "packet_loss": {("samples", "低"), ("missing_pct", "高")}, "count_mismatch": {("gate_minus_out", "高"), ("block_ratio", "低")},
             "camera_dark": {("cam_gray", "低")}, "normal": set(), "insufficient_data": {("end_minus_reject", "高"), ("gate_minus_out", "低"), ("window_s", "低")},
             "other": {("end_minus_reject", "高"), ("gate_minus_out", "低")}}
# 徵兆對照表反查：這個項目往這個方向偏，對照表寫的是哪一種故障
POINTS_TO = {("gate_on_ratio", "低"): "sensor_stuck", ("gate_on_ratio", "高"): "sensor_stuck", ("block_ratio", "高"): "belt_slip", ("push_a_ms", "高"): "pusher_slow", ("push_b_ms", "高"): "pusher_slow",
             ("missing_pct", "高"): "packet_loss", ("gate_minus_out", "高"): "count_mismatch", ("cam_gray", "低"): "camera_dark"}
SEC = {s["title"].split()[-1]: s["body"] for s in load_handbook()}


def steps_of(cause: str) -> list[tuple[str, str]]:
    """手冊裡這個原因的下一步，照手冊順序。"""
    if cause in ("normal", "insufficient_data", "other"):
        line, want = next(x for x in load_handbook()[0]["body"].split("\n") if "通用下一步" in x), {"normal": "N1", "insufficient_data": "N2", "other": "N3"}[cause]
    else:
        line, want = next(x for x in SEC[cause].split("\n") if "下一步：" in x), ""
    return [(c, t.strip("。 ")) for c, t in re.findall(r"([A-Z]\d) ([^。]+)。?", line) if not want or c == want]


ALL_STEPS = {c: t for k in CAUSE_ZH for c, t in steps_of(k)}


def build(data: dict, note: str) -> dict:
    """回傳給兩邊的事實包。status 是第一版工具比好的，只把「一直是 0／1」統一寫成 低／高 並保留說明。"""
    box = CaseTools(data)
    ls, ov, al = box.list_signals(), box.overview(), box.read_alarms()
    cause = rules.diagnose(data)["cause"]
    items = {"window_s": {"values": [ov["window_s"]], "normal_range": "30 秒以上", "status": ["低" if ov["window_s"] < 30 else "正常"]},
             "missing_pct": {"values": [ov["missing_pct"]], "normal_range": "5% 以內", "status": ["高" if ov["missing_pct"] > 5 else "正常"]}}
    for k, v in ov["compare"].items():
        if v["values"] == "沒有接":
            continue
        items[k] = {"values": v["values"], "normal_range": v["normal_range"], "status": [{"一直是 0": "低", "一直是 1": "高"}.get(s, s) for s in v["status"]]}
    items["belt_speed_mps"] = {"values": ov["reference"]["belt_speed_mps"], "normal_range": "依設定，沒有固定範圍", "status": None}
    for k in items:
        items[k] = {"name": ITEMS[k][0], "unit": ITEMS[k][1], **items[k]}
    return {"cause": cause, "cause_name": CAUSE_ZH[cause], "easily_confused": [{"cause": c, "name": CAUSE_ZH[c]} for c in CONFUSED[cause]],
            "segments_s": ov["segments"], "items": items, "not_connected": [k for k in ls["not_connected"]],
            "events": al["alarms"], "operator_note": note}


def abnormal(pack: dict) -> dict[tuple[str, str], list[int]]:
    """不正常的項目：{(項目, 方向): 第幾段}。只有中間一段不正常、後面恢復的，照手冊當作正常。"""
    out = {}
    for k, it in pack["items"].items():
        st = it["status"] or []
        for way in ("低", "高"):
            at = [i for i, s in enumerate(st) if s == way]
            if len(at) >= 2 or (at and at[-1] == len(st) - 1):
                out[(k, way)] = at
    return out


def unexplained(pack: dict) -> dict[tuple[str, str], list[int]]:
    """這個原因在手冊裡沒有提到、但資料裡確實不正常的項目。"""
    out = {k: v for k, v in abnormal(pack).items() if k not in EXPLAINED[pack["cause"]]}
    if ("missing_pct", "高") in EXPLAINED[pack["cause"]] or ("missing_pct", "高") in out:
        out.pop(("samples", "低"), None)               # 同一件事只算一次
    return out


def excludes(pack: dict, other: str) -> set[str]:
    """這個案例裡，哪些項目真的可以排除 other（依徵兆對照表）。空集合表示排除不了。"""
    it, ab = pack["items"], {k for k, _ in abnormal(pack)}
    st = lambda k: (it[k]["status"] if k in it else None)
    bad = lambda k, way: st(k) is not None and way in st(k)
    ok = set()
    if other == "sensor_stuck":
        ok |= {k for k in ("gate_on_ratio",) if k in it and k not in ab}
        ok |= {k for k in ("end_minus_reject",) if k in it and not bad(k, "高")}
    elif other == "belt_slip":
        ok |= {k for k in ("block_ratio",) if k in it and (k, "高") not in abnormal(pack)}
    elif other == "pusher_slow":
        if all(k in it and (k, "高") not in abnormal(pack) for k in ("push_a_ms", "push_b_ms")):
            ok |= {"push_a_ms", "push_b_ms"}
    elif other == "packet_loss":
        ok |= {k for k in ("missing_pct",) if not bad(k, "高")} | {k for k in ("samples",) if k in it and not bad("missing_pct", "高")}
    elif other == "count_mismatch":
        ok |= {k for k in ("gate_minus_out",) if k in it and (k, "高") not in abnormal(pack)}
    elif other == "camera_dark":
        ok |= {k for k in ("cam_gray",) if k in it and k not in ab}
    elif other == "insufficient_data":
        ok |= {"window_s"} if not bad("window_s", "低") else set()
    elif other == "normal":            # 不是降速、缺料或零星掉包：看到了「正常」解釋不了的東西
        ok |= {k for k in ("end_minus_reject", "missing_pct") if k in it and bad(k, "高")}
        if pack["cause"] == "belt_slip":
            v = [x for x in it["belt_speed_mps"]["values"] if x is not None]
            ok |= {"belt_speed_mps"} if max(v) - min(v) <= 0.01 else set()
    return ok
