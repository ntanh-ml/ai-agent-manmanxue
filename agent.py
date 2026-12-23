"""故障診斷 Agent：本機 Ollama 模型＋唯讀工具，最後一定要用 submit_diagnosis 交出結構化結果。

模型只能呼叫 tools.py 的五個讀取工具；這個程式沒有任何寫入設備的管道。
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request

from sorter_faults import CLASSES, FAULTS
from tools import VALID_STEPS, CaseTools, load_handbook

MODEL = "qwen3:14b"
URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat"
NUM_CTX = 8192
MAX_CALLS = 12          # 讀取工具最多呼叫幾次
TIME_LIMIT_S = 180      # 每個案例的時間上限

SYSTEM = """你是分揀線的故障診斷助理。設備是模擬的 Sim_Sorter_01，每秒一筆資料。你只能讀資料，不能控制設備。

做法：
1. 呼叫 list_signals，看時間長度、收到幾筆、哪些訊號沒有接。
2. 呼叫 overview。compare 裡每一項都有 normal_range、values 和 status（依時間順序）。status 已經比好大小（低、正常、高），直接用，不要自己重算或重比。
3. 呼叫 read_alarms。警報只是線索，同一個警報可能有好幾種原因。
4. 拿 status 不正常的項目（注意是低還是高），從徵兆對照表最上面一列往下找，找到第一個符合的。是故障就用 search_handbook 查那一節（query 寫故障名稱），把徵兆和數字核對；對不上再往下找。
5. overview 看不清楚才用 read_signal，例如要看異常從哪一秒開始。不要把 compare 的項目再逐一讀一遍。
6. 呼叫 submit_diagnosis：先照 overview 填 checks 表，再寫原因。原因要和 checks 裡不正常的項目一致。

判斷原則：
- 改速度、暫停、緊急停止、沒有來料、零星少一兩筆資料，都算 normal。
- 觀察時間（window_s）不到 30 秒，或看得出異常但分辨原因要用的訊號沒有接：insufficient_data。時間夠長、只是中間掉了很多筆，是 packet_loss，不是 insufficient_data。
- 看得出異常、訊號也都在，但和手冊每一種故障都對不上：other。
- 證據只能填工具真的回傳過的數字，不要自己計算後填進 evidence；推算的過程寫在 explanation。
- 手冊寫的徵兆是「如果是這種故障會看到什麼」，不是這個案例的事實。只有工具回傳的數字才是事實；數字沒有這樣，就不是這種故障。
- 不確定就說不確定，不要硬猜。

手冊的徵兆對照表（checks 裡哪一項不正常，就從哪一列找）：
""" + load_handbook()[1]["body"]

CHECKS = ("samples", "gate_on_ratio", "block_ratio", "push_a_ms", "push_b_ms", "cam_gray", "gate_minus_out", "end_minus_reject")
TOOLS = [
    {"type": "function", "function": {"name": "list_signals", "description": "列出這個案例的時間長度、收到的資料筆數、可讀訊號、沒有接的訊號", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "overview", "description": "把整段時間切成幾段，一個項目一列，列出正常範圍、每一段的數值，以及每一段是低、正常還是高；差值和比例已經算好", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "read_signal", "description": "讀一個訊號，把時間範圍切成幾段，回傳每段的最小、平均、最大。gate_on_ratio 每秒在 0 和 1 之間跳是正常的，要看平均", "parameters": {"type": "object", "properties": {
        "name": {"type": "string"}, "t_from": {"type": "number", "description": "開始秒數，預設 0"}, "t_to": {"type": "number", "description": "結束秒數，預設到最後"},
        "buckets": {"type": "integer", "description": "切成幾段，1–12，預設 6"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "read_alarms", "description": "讀這段時間的警報與操作紀錄", "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {"name": "search_handbook", "description": "查故障手冊，回傳最相關的一節；query 寫故障名稱，例如 belt_slip", "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "submit_diagnosis", "description": "交出診斷結果，結束這個案例", "parameters": {"type": "object", "properties": {
        "checks": {"type": "object", "description": "先照 overview 的 compare 填這張表：照抄 status：後面幾段是低填 too_low，是高填 too_high，都正常（或只有一段不正常）填 normal；gate_on_ratio 一直是 0 填 too_low，一直是 1 填 too_high；只有寫「沒有接」才填 not_connected",
                   "properties": {k: {"type": "string", "enum": ["normal", "too_low", "too_high", "not_connected"]} for k in CHECKS}, "required": list(CHECKS)},
        "match": {"type": "string", "description": "一句話：checks 裡哪一項不正常，對應對照表哪一列，手冊的徵兆有沒有真的出現在數字裡"},
        "cause": {"type": "string", "enum": list(CLASSES), "description": "要和 match、checks 裡不正常的項目一致；全部 normal 就是 normal"},
        "evidence": {"type": "array", "description": "1–4 項，數字必須是工具回傳過的", "items": {"type": "object", "properties": {
            "signal": {"type": "string"}, "value": {"type": "number"}, "meaning": {"type": "string"}}, "required": ["signal", "value", "meaning"]}},
        "next_step": {"type": "string", "description": "只寫手冊的一個下一步代碼，例如 B1、N2"},
        "explanation": {"type": "string", "description": "給維修人員看的說明，三句以內"}}, "required": ["checks", "match", "cause", "evidence", "next_step", "explanation"]}}},
]


def ollama_chat(messages: list[dict], think: bool = False, seed: int = 0, timeout: float = 180.0) -> dict:
    body = {"model": MODEL, "messages": messages, "tools": TOOLS, "stream": False, "think": think, "keep_alive": "10m",
            "options": {"temperature": 0, "seed": seed, "num_ctx": NUM_CTX, "num_predict": 1500, "use_mmap": False}}  # use_mmap=False：模型不另外占系統記憶體
    req = urllib.request.Request(URL, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read())
    return {**d["message"], "tokens": [d.get("prompt_eval_count", 0), d.get("eval_count", 0)]}


def _args(call: dict) -> tuple[str, dict]:
    f = call.get("function", {})
    a = f.get("arguments", {})
    if isinstance(a, str):
        try:
            a = json.loads(a)
        except ValueError:
            a = {}
    return f.get("name", ""), a if isinstance(a, dict) else {}


def check(a: dict, box: CaseTools) -> str:
    """交件前的檢查：故障要先查過手冊那一節；代碼要屬於自己寫的那個原因；證據的數字要真的讀到過。只退回一次，內容不透露答案。"""
    if a.get("cause") not in CLASSES:
        return "cause 必須是列出的其中一個。"
    if a["cause"] in FAULTS and a["cause"] not in box.sections:
        return f"還沒查過手冊的 {a['cause']} 這一節。請先用 search_handbook 查，徵兆都對得上再交；對不上就換一個原因。"
    if a["cause"] == "other" and not box.sections:
        return "回報 other 之前，至少要查過手冊裡最接近的一種故障，確認徵兆真的對不上。"
    step = re.search(r"[A-Z]\d", str(a.get("next_step", "")))
    if not step or step[0] not in VALID_STEPS[a["cause"]]:
        return f"下一步代碼 {a.get('next_step')} 不是手冊裡 {a['cause']} 的代碼。請再看一次手冊那一節，確認原因和代碼一致。"
    bad = [e for e in a.get("evidence") or [] if not cited(e, box.seen)]
    if bad:
        return "這些數字和工具回傳的不一樣，請改成讀到的原始數字：" + json.dumps([[e.get("signal"), e.get("value")] for e in bad if isinstance(e, dict)], ensure_ascii=False)
    return ""


def cited(e: dict, seen: dict) -> bool:
    """這個數字是不是該訊號被工具回傳過的值（容許四捨五入）。"""
    try:
        v, sig = float(e["value"]), str(e["signal"])
    except (KeyError, TypeError, ValueError):
        return False
    pool = seen.get(sig, []) or (seen.get("alarm", []) if sig.startswith(("ALM", "INFO", "alarm")) else [])
    return any(abs(v - x) <= max(0.5 if abs(x) >= 20 else 0.006, abs(x) * 0.001) for x in pool)


def diagnose(data: dict, chat=ollama_chat, **kw) -> dict:
    """跑一個案例。回傳診斷結果、工具呼叫紀錄、時間；失敗時 cause 為 None，評分時算錯。"""
    box, t0 = CaseTools(data), time.time()
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "請診斷這個案例。"}]
    used, nudged, error, answer, ctx, gen, sent_back = 0, 0, None, None, 0, 0, None
    while answer is None:
        left = TIME_LIMIT_S - (time.time() - t0)
        if left <= 0:
            error = "timeout"
            break
        try:
            m = chat(msgs, timeout=left, **kw)
        except Exception as e:  # 連線失敗、逾時都算這個案例失敗
            error = f"{type(e).__name__}: {e}"
            break
        a, b = m.get("tokens", (0, 0))
        ctx, gen = max(ctx, a + b), gen + b
        msgs.append({k: m[k] for k in ("role", "content", "tool_calls") if k in m})
        calls = m.get("tool_calls") or []
        if not calls:
            nudged += 1
            if nudged > 2:
                error = "no_tool_call"
                break
            msgs.append({"role": "user", "content": "請用工具繼續；如果已經有結論，請呼叫 submit_diagnosis。"})
            continue
        for c in calls:
            name, a = _args(c)
            if name == "submit_diagnosis":
                why = check(a, box) if sent_back is None else ""
                if not why:
                    answer = a
                    break
                sent_back = {"cause": a.get("cause"), "why": why}
                msgs.append({"role": "tool", "tool_name": name, "content": json.dumps({"error": why}, ensure_ascii=False)})
                continue
            used += 1
            if used > MAX_CALLS:
                res = {"error": "讀取次數已用完，請立刻呼叫 submit_diagnosis。"}
            else:
                try:
                    res = {"list_signals": box.list_signals, "overview": box.overview, "read_signal": box.read_signal, "read_alarms": box.read_alarms,
                           "search_handbook": box.search_handbook}[name](**a)
                except KeyError:
                    res = {"error": f"沒有這個工具：{name}"}
                except (TypeError, ValueError) as e:
                    res = {"error": f"參數不對：{e}"}
            msgs.append({"role": "tool", "tool_name": name, "content": json.dumps(res, ensure_ascii=False)})
        if used > MAX_CALLS + 3:
            error = "too_many_calls"
            break
    a = answer or {}
    step = re.search(r"[A-Z]\d", str(a.get("next_step", "")))
    return {"cause": a.get("cause"), "evidence": a.get("evidence") or [], "next_step": step[0] if step else None, "checks": a.get("checks") or {}, "match": a.get("match", ""), "explanation": a.get("explanation", ""),
            "error": error, "sent_back": sent_back, "calls": box.calls, "seen": {k: sorted(v) for k, v in box.seen.items()}, "ctx_max": ctx, "tokens_out": gen, "seconds": round(time.time() - t0, 1)}
