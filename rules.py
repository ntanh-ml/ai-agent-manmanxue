"""對照組：手寫規則。只用手冊裡的門檻，依固定順序檢查；和 Agent 看同一份資料。"""
from __future__ import annotations

from statistics import median

NEED = {"gate_block_ms", "push_a_ms", "push_b_ms", "gate_count", "gate_on_ratio", "encoder_count"}


def diagnose(data: dict) -> dict:
    rows, hidden = data["rows"], set(data["hidden"])
    ev: list[dict] = []

    def out(cause, step, *e):
        return {"cause": cause, "next_step": step, "evidence": [{"signal": s, "value": v} for s, v in e]}

    if data["duration"] < 30:
        return out("insufficient_data", "N2", ("seq", data["duration"]))
    first, last = rows[0], rows[-1]
    inc = lambda k: last[k] - first[k] if k in last else 0
    extra_end = inc("end_count") - inc("count_reject")
    if hidden & NEED:
        if extra_end > 2:
            return out("insufficient_data", "N2", ("end_count", inc("end_count")), ("count_reject", inc("count_reject")))
    lost = 1 - len(rows) / data["duration"]
    if lost > 0.05:
        return out("packet_loss", "L1", ("seq", len(rows)))
    tail = rows[-30:]
    run = [r for r in rows if r["machine_state"] == "RUN" and r["belt_speed_mps"] > 0.05]
    if "gate_count" in last:
        dg = tail[-1]["gate_count"] - tail[0]["gate_count"]
        de = tail[-1]["end_count"] - tail[0]["end_count"] - (tail[-1]["count_reject"] - tail[0]["count_reject"])
        if dg == 0 and de > 2:
            return out("sensor_stuck", "S2", ("gate_count", dg), ("end_count", tail[-1]["end_count"]))
    for k, step in (("push_a_ms", "P1"), ("push_b_ms", "P1")):
        if k in last and median(r[k] for r in tail) > 550:
            return out("pusher_slow", step, (k, last[k]))
    if median(r["cam_gray"] for r in tail) < 120:
        return out("camera_dark", "K1", ("cam_gray", last["cam_gray"]))
    if "gate_count" in last:
        gap = inc("gate_count") - inc("count_a") - inc("count_b") - inc("end_count")
        if gap > 6:
            return out("count_mismatch", "C2", ("gate_count", inc("gate_count")))
    if "gate_block_ms" in last and len(run) > 30:
        ratio = median(r["gate_block_ms"] * r["belt_speed_mps"] / 300.0 for r in run[-30:])
        if ratio > 1.07:
            return out("belt_slip", "B1", ("gate_block_ms", last["gate_block_ms"]), ("belt_speed_mps", last["belt_speed_mps"]))
    if extra_end > 2:
        return out("other", "N3", ("end_count", inc("end_count")), ("count_reject", inc("count_reject")))
    return out("normal", "N1")
