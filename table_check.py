"""事後補充（2026-12-24）：不用模型，直接照提示詞裡的徵兆對照表由上往下比，能對幾題？
表格就在 agent.py 的提示詞裡，overview 也已經把高低比好，所以這個分數是「完全照表做」的上限。
Added after scoring: apply the symptom table from the prompt mechanically, without a model.
執行 Run：python table_check.py
"""
from __future__ import annotations

from sorter_faults import dev_set, simulate, test_set, unforeseen_set
from tools import CaseTools


def follow(data: dict, need: int = 2) -> str:
    """need：最少幾段不正常才算（表格寫「只有一段不正常、後面又恢復的，當作正常」）；最後一段也要不正常。"""
    o = CaseTools(data).overview()
    c = o["compare"]

    def bad(q: str, word: str) -> bool:
        s = c[q]["status"]
        return isinstance(s, list) and s[-1] == word and s.count(word) >= need

    nums = lambda q: [x for x in c[q]["values"] if x is not None]
    if o["window_s"] < 30:
        return "insufficient_data"
    if (bad("gate_on_ratio", "一直是 0") or bad("gate_on_ratio", "一直是 1")) and bad("end_minus_reject", "高"):
        return "sensor_stuck"
    if bad("block_ratio", "高"):
        return "belt_slip"
    if any(bad(q, "高") and max(nums(q)) > 550 for q in ("push_a_ms", "push_b_ms")):
        return "pusher_slow"
    if o["missing_status"] != "正常":
        return "packet_loss"
    if bad("gate_minus_out", "高"):
        return "count_mismatch"
    if bad("cam_gray", "低") and min(nums("cam_gray")) < 120:
        return "camera_dark"
    if bad("end_minus_reject", "高"):
        return "insufficient_data" if any(c[q]["status"] == "沒有接" for q in ("block_ratio", "push_a_ms", "push_b_ms")) else "other"
    return "normal"


if __name__ == "__main__":
    for name, cases in (("dev", dev_set()), ("test", test_set()), ("unforeseen", unforeseen_set())):
        got = [sum(follow(simulate(s), n) == s.label for s in cases) for n in (1, 2)]
        print(f"{name}: {len(cases)} 題，最少 1 段 {got[0]}，最少 2 段 {got[1]}")
