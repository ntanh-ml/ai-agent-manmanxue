"""模型只負責寫說明：原因已經由規則決定，模型不能改。一題只呼叫一次，不退回、不重試。

輸入是 facts.build() 的事實包，和範本拿到的一樣；手冊全文放在提示詞裡，要用哪一節由模型自己找。
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request

from facts import ALL_STEPS, ITEMS
from tools import load_handbook

MODEL = "qwen3:14b"
URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11500") + "/api/chat"
NUM_CTX = 8192
TIME_LIMIT_S = 180

SYSTEM = """你替分揀線的維修人員寫故障說明，用台灣的繁體中文。設備是模擬的 Sim_Sorter_01。
原因（cause）已經由規則決定。你不能換成別的原因；但是規則有時候會錯，資料裡如果有對不上的地方，要老實寫在 doubt。

輸入是一個 JSON：
- cause 是規則給的原因；easily_confused 是容易和它混淆的原因。
- items 是每個項目的名稱、單位、正常範圍、每一段的數值 values，和程式比好的 status（低、正常、高）。values 和 status 依時間順序，對應 segments_s 的每一段。
- not_connected 是沒有接的訊號，events 是警報和操作紀錄，operator_note 是操作員隨手寫的一句話，可能有用，可能無關，也可能猜錯。

先填 work（草稿，讀者看不到）：只列出 status 裡真的有「低」或「高」的項目，全部正常的不要列。
- way 是低或高；bad_segments 是不正常的段數；last_bad 是最後一段是不是不正常。
- explained：這個原因已經解釋的項目才是 true，查下面這張表，表上沒有的一律 false：
  sensor_stuck：光電 ON 比例（低、高）、尾端多出箱數（高）、檢測門多算箱數（低）
  belt_slip：擋光時間比（高）、尾端多出箱數（高）、檢測門多算箱數（低）
  pusher_slow：A／B 推桿行程時間（高）、尾端多出箱數（高）、檢測門多算箱數（低）
  packet_loss：資料遺失比例（高）、每段收到筆數（低）
  count_mismatch：檢測門多算箱數（高）、擋光時間比（低）
  camera_dark：相機平均灰階（低）
  insufficient_data、other：尾端多出箱數（高）、檢測門多算箱數（低）、觀察時間（低）
  normal：沒有任何項目
再填 note_about（草稿）：用手冊的字，把操作員備註講的零件或事情重說一次，並寫出它是手冊哪一個代碼要檢查的東西；和設備無關就寫「無關」。

再填給維修人員看的欄位：
1. finding：一到兩句。寫出原因的名稱，再寫決定性的項目和它的一個數值（用最後一段的數值，寫「最後一段」就好，不用寫秒數，加上單位）。cause 是 normal 而 work 不是空的，不能寫全部正常，要說曾經有哪一項不正常、後來恢復。cause 是 other，或 insufficient_data 而觀察時間夠長時，決定性的項目是尾端多出箱數。
2. ruled_out：一到兩句。從 easily_confused 挑一個，到徵兆對照表找出「那個原因要看哪一個項目」，再說這個項目在這裡沒有那個徵兆，所以不是它。例如要排除輸送帶打滑，看的是擋光時間比有沒有偏高，不是推桿，也不是速度。如果那個項目在 work 裡真的不正常，就不能排除，換一個。要排除 normal，就說哪一個項目不是降速、缺料或零星掉包可以解釋的。
   cause 是 insufficient_data 時，任何原因都不能排除：用「還不能分辨」開頭，寫缺了什麼（觀察時間太短，或哪些訊號沒有接）。
3. steps：手冊裡這個原因的「下一步」，每一個代碼都要寫，順序照手冊，內容照手冊。normal 只有 N1，insufficient_data 只有 N2，other 只有 N3。
4. note_step：看 note_about 的代碼在不在 steps 裡；在就填那個代碼，不在就填 none。備註提到的東西就是那一步要檢查的東西，就算相關，不需要確定它就是原因。
5. note_reply：一句話回覆這則備註；和設備無關就留空字串。備註猜的原因和 cause 不同時，不要跟著改。
6. doubt：只寫 work 裡 explained 是 false，而且 bad_segments 至少 2 或 last_bad 是 true 的項目；explained 是 true 的絕對不要寫。每個項目寫：項目名稱、偏高還是偏低、其中一個不正常的數值、在哪一段時間，再說可能是什麼。一個都沒有就填空字串，不要把 cause 已經解釋的項目寫進來。

規則：
- 只能用 items 裡的項目，用中文名稱寫（例如「擋光時間比」，不要寫 block_ratio）。手冊提到的 gate_block_ms、gate_count、end_count、fifo_len 這些原始訊號，這裡沒有給數值，不要引用。
- 數字照抄，不要自己加減或換算，也不要把整排數字都列出來。
- status 是高就寫高，是低就寫低，不要自己重新判斷。只要有一個項目不正常，就不能寫「所有項目都正常」。
- 還沒檢查的事情（例如張力不足、漏氣、鏡頭髒）不能在 finding 寫成事實，只能寫在 steps。
- 不要寫輸入和手冊裡都沒有的零件或原因。

手冊全文：
""" + "\n\n".join(f"## {s['title']}\n{s['body']}" for s in load_handbook())

_S, _B = {"type": "string"}, {"type": "boolean"}
_WORK = {"type": "array", "items": {"type": "object", "properties": {"item": {"type": "string", "enum": list(ITEMS)}, "way": {"type": "string", "enum": ["低", "高"]}, "bad_segments": {"type": "integer"}, "last_bad": _B, "explained": _B},
                                    "required": ["item", "way", "bad_segments", "last_bad", "explained"]}}
FORMAT = {"type": "object", "properties": {
    "work": _WORK, "note_about": _S,
    "finding": _S, "ruled_out": _S, "steps": {"type": "array", "items": {"type": "object", "properties": {"code": {"type": "string", "enum": sorted(ALL_STEPS)}, "text": _S}, "required": ["code", "text"]}},
    "note_step": {"type": "string", "enum": ["none"] + sorted(ALL_STEPS)}, "note_reply": _S, "doubt": _S}, "required": ["work", "note_about", "finding", "ruled_out", "steps", "note_step", "note_reply", "doubt"]}


def prompt(pack: dict) -> str:
    """每個項目一行，數字和 status 都在同一行；內容和事實包相同，只是比較好讀。"""
    return json.dumps(pack, ensure_ascii=False, separators=(",", ":")).replace('},"', '},\n"')


def _chat(user: str, timeout: float, predict: int = 900) -> dict:
    body = {"model": MODEL, "stream": False, "think": False, "keep_alive": "10m", "format": FORMAT, "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
            "options": {"temperature": 0, "seed": 0, "num_ctx": NUM_CTX, "num_predict": predict, "use_mmap": False}}
    req = urllib.request.Request(URL, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def warmup() -> None:
    """先把模型載入，載入時間不算在第一題。"""
    _chat("測試", 600, 5)


def explain(pack: dict) -> tuple[dict | None, dict]:
    t0 = time.time()
    try:
        d = _chat(prompt(pack), TIME_LIMIT_S)
        text = re.sub(r"<think>.*?</think>", "", d["message"]["content"], flags=re.S)
        return json.loads(text), {"tokens_in": d.get("prompt_eval_count"), "tokens_out": d.get("eval_count"), "seconds": round(time.time() - t0, 1)}
    except Exception as e:  # 逾時、格式錯都算這題沒有輸出，不重跑
        return None, {"error": f"{type(e).__name__}: {e}"}
