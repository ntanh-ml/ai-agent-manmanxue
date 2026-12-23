"""實作 05 公開模擬程式：分揀線（Sim_Sorter_01）透過 MQTT 每秒送 9 個遙測欄位到本機 ThingsBoard（127.0.0.1:1884）。
模擬資料，非實廠數據；只連本機隔離實驗環境。純數值一維模型（不含 3D 繪圖程式）。

先把 Sim_Sorter_01 的存取權杖放進環境變數（不要寫進檔案）：
    pip install paho-mqtt==2.2.0
    $env:TB_SORTER_TOKEN = '<Sim_Sorter_01 的存取權杖>'
    python sorter_sim.py

執行中可輸入指令再按 Enter：
    estop         切換成緊急停止（machine_state = ESTOP，輸送帶立即停止）
    reset         緊急停止後復歸（machine_state = RUN）
    pause         暫停（machine_state = PAUSE）
    run           暫停後恢復運轉（machine_state = RUN）
    speed 0.35    調整輸送帶速度（範圍 0.10–0.40 m/s）
    q             結束程式

常用測試參數：
    python sorter_sim.py --dry-run --seconds 10
    python sorter_sim.py --seconds 90 --estop-at 35 --reset-at 60 --no-stdin
"""
import argparse
import json
import math
import os
import sys
import threading
import time

HOST_DEFAULT = "127.0.0.1"
PORT_DEFAULT = 1884
TOPIC = "v1/devices/me/telemetry"
ENV_TOKEN = "TB_SORTER_TOKEN"

# 公開示意尺寸與傳動參數（與 PLC 圖解 EP24 相同，皆為教學假設值）
BELT_LEN_MM = 4000.0
GATE_X_MM = 1000.0
PUSH_A_X_MM = 2000.0
PUSH_B_X_MM = 2800.0
PITCH_MM = 500.0
ROLLER_D_M = 0.10        # 主動滾筒直徑 100 mm
GEAR_RATIO = 20.0        # 減速比 i = 20
MOTOR_RATED_RPM = 1740.0 # 4P 馬達額定轉速（60 Hz）
GRID_HZ = 60.0
ENCODER_PPR = 1000.0     # 滾筒軸編碼器每圈 1000 脈波
SPEED_MIN, SPEED_MAX = 0.10, 0.40

# 16 箱循環目的地（A=矮箱, B=高箱, R=紅標剔除；8A / 6B / 2R）
PATTERN = ("A", "B", "A", "A", "B", "R", "A", "B", "A", "B", "A", "A", "B", "R", "A", "B")


class SorterLineSim:
    """簡化一維分揀輸送帶狀態機，輸出與 ThingsBoard 儀表板一致的 9 個欄位。"""

    def __init__(self, speed_mps: float = 0.25, warmup_mm: float = 3600.0):
        self.set_speed = max(SPEED_MIN, min(SPEED_MAX, speed_mps))
        self.state = "RUN"  # RUN | PAUSE | ESTOP
        self.belt_mm = 0.0
        self.next_spawn_mm = 0.0
        self.seq_idx = 0
        self.boxes: list[dict] = []  # [{"x": mm, "dest": "A"|"B"|"R", "in_fifo": bool}]
        self.counts = {"A": 0, "B": 0, "R": 0}
        # 暖機：先讓輸送帶上已有箱子在線，開跑幾秒內就會看到計數變化；暖機完計數歸零
        if warmup_mm > 0:
            step_mm = 50.0
            n_steps = int(warmup_mm / step_mm)
            for _ in range(n_steps):
                self._advance_belt(step_mm)
            self.counts = {"A": 0, "B": 0, "R": 0}
            self.belt_mm = 0.0
            self.next_spawn_mm = PITCH_MM - (warmup_mm % PITCH_MM)

    def _advance_belt(self, dx_mm: float) -> None:
        if dx_mm <= 0:
            return
        self.belt_mm += dx_mm
        for b in self.boxes:
            b["x"] += dx_mm
        while self.belt_mm >= self.next_spawn_mm:
            dest = PATTERN[self.seq_idx % len(PATTERN)]
            self.seq_idx += 1
            self.boxes.append({"x": self.belt_mm - self.next_spawn_mm, "dest": dest, "in_fifo": False})
            self.next_spawn_mm += PITCH_MM

        remain = []
        for b in self.boxes:
            x, dest = b["x"], b["dest"]
            if not b["in_fifo"] and x >= GATE_X_MM and dest in ("A", "B"):
                b["in_fifo"] = True
            if dest == "A" and x >= PUSH_A_X_MM:
                self.counts["A"] += 1
            elif dest == "B" and x >= PUSH_B_X_MM:
                self.counts["B"] += 1
            elif dest == "R" and x >= BELT_LEN_MM:
                self.counts["R"] += 1
            else:
                remain.append(b)
        self.boxes = remain

    def step(self, dt_s: float) -> dict:
        v = self.set_speed if self.state == "RUN" else 0.0
        self._advance_belt(v * 1000.0 * dt_s)
        return self.telemetry()

    def telemetry(self) -> dict:
        v = self.set_speed if self.state == "RUN" else 0.0
        roller_rpm = (v * 60.0) / (math.pi * ROLLER_D_M)
        motor_rpm = roller_rpm * GEAR_RATIO
        vfd_hz = (motor_rpm / MOTOR_RATED_RPM) * GRID_HZ
        encoder_count = int(self.belt_mm / (math.pi * (ROLLER_D_M * 1000.0)) * ENCODER_PPR)
        fifo_len = sum(1 for b in self.boxes if b["in_fifo"])
        return {
            "belt_speed_mps": round(v, 3),
            "motor_rpm": round(motor_rpm),
            "vfd_hz": round(vfd_hz, 1),
            "encoder_count": encoder_count,
            "count_a": self.counts["A"],
            "count_b": self.counts["B"],
            "count_reject": self.counts["R"],
            "fifo_len": fifo_len,
            "machine_state": self.state,
        }

    def command(self, cmd: str) -> str:
        parts = cmd.strip().lower().split()
        if not parts:
            return ""
        op = parts[0]
        if op == "estop":
            self.state = "ESTOP"
            return "狀態切換為 ESTOP（緊急停止，輸送帶停止）"
        if op == "reset":
            if self.state == "ESTOP":
                self.state = "RUN"
                return "已復歸，狀態回到 RUN"
            return f"目前狀態是 {self.state}（只有 ESTOP 需要復歸）"
        if op == "pause":
            if self.state == "RUN":
                self.state = "PAUSE"
                return "狀態切換為 PAUSE（暫停）"
            return f"目前狀態是 {self.state}，無法暫停"
        if op == "run":
            if self.state == "PAUSE":
                self.state = "RUN"
                return "狀態回到 RUN（運轉）"
            if self.state == "ESTOP":
                return "目前為 ESTOP，請先輸入 reset 復歸"
            return "目前已在 RUN"
        if op == "speed" and len(parts) == 2:
            try:
                nv = float(parts[1])
            except ValueError:
                return "速度格式錯誤，例如：speed 0.30"
            self.set_speed = max(SPEED_MIN, min(SPEED_MAX, nv))
            return f"設定速度 {self.set_speed:.2f} m/s"
        return "可用指令：estop / reset / pause / run / speed <0.10-0.40> / q"


def connect_mqtt(host: str, port: int, token: str):
    import paho.mqtt.client as mqtt

    connected = threading.Event()
    conn_err: list[str] = []

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-sorter-01-{os.getpid()}")
    client.username_pw_set(token)

    def on_connect(_c, _u, _f, rc, _p):
        if rc.is_failure:
            conn_err.append(f"MQTT 連線被拒（{rc}：Not authorized，請檢查環境變數 {ENV_TOKEN} 權杖是否正確）")
        connected.set()

    client.on_connect = on_connect
    try:
        client.connect(host, port, keepalive=30)
    except OSError as e:
        sys.exit(f"連不到 {host}:{port}（{e}：Connection refused，請檢查埠號是否為 {PORT_DEFAULT} 或 ThingsBoard 是否已啟動）")

    client.loop_start()
    if not connected.wait(timeout=5.0):
        client.loop_stop()
        sys.exit(f"連線 {host}:{port} 逾時，請檢查 ThingsBoard MQTT 服務。")
    if conn_err:
        client.loop_stop()
        client.disconnect()
        sys.exit(conn_err[0])
    print(f"已連上 MQTT {host}:{port}（主題：{TOPIC}）", flush=True)
    return client


def main() -> None:
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass

    ap = argparse.ArgumentParser(description="實作 05：Sim_Sorter_01 公開模擬程式（MQTT → ThingsBoard）")
    ap.add_argument("--host", default=HOST_DEFAULT, help=f"MQTT 主機（預設 {HOST_DEFAULT}）")
    ap.add_argument("--port", type=int, default=PORT_DEFAULT, help=f"MQTT 埠號（預設 {PORT_DEFAULT}）")
    ap.add_argument("--interval", type=float, default=1.0, help="發送間隔秒數（預設 1.0）")
    ap.add_argument("--seconds", type=int, default=0, help="執行總秒數（0 = 持續執行直到 q 或 Ctrl+C）")
    ap.add_argument("--speed", type=float, default=0.25, help="初始速度 m/s（0.10–0.40，預設 0.25）")
    ap.add_argument("--estop-at", type=int, default=None, help="選用：第幾秒自動送出 ESTOP")
    ap.add_argument("--reset-at", type=int, default=None, help="選用：第幾秒自動復歸回 RUN")
    ap.add_argument("--dry-run", action="store_true", help="只印出 JSON，不連 MQTT")
    ap.add_argument("--no-stdin", action="store_true", help="不啟動鍵盤互動（給自動腳本使用）")
    args = ap.parse_args()

    token = os.environ.get(ENV_TOKEN, "").strip()
    if not args.dry_run and not token:
        sys.exit(f"缺少環境變數 {ENV_TOKEN}。請先在 PowerShell 設定：$env:{ENV_TOKEN} = '<裝置存取權杖>'")

    client = None if args.dry_run else connect_mqtt(args.host, args.port, token)
    sim = SorterLineSim(speed_mps=args.speed)
    lock = threading.Lock()
    stop_flag = {"quit": False}

    if not args.no_stdin and sys.stdin is not None and not sys.stdin.closed:
        def keyboard_loop() -> None:
            try:
                for line in sys.stdin:
                    cmd = line.strip().lower()
                    if cmd == "q":
                        stop_flag["quit"] = True
                        return
                    with lock:
                        msg = sim.command(cmd)
                    if msg:
                        print(f">> {msg}", flush=True)
            except OSError:
                pass

        threading.Thread(target=keyboard_loop, daemon=True).start()
        print("開始送資料（輸入 estop / reset / pause / run / speed <值> / q 再按 Enter）。", flush=True)
    else:
        print("開始送資料。", flush=True)

    t0 = time.monotonic()
    tick = 0
    estop_fired = False
    reset_fired = False
    try:
        while not stop_flag["quit"]:
            elapsed_f = tick * args.interval
            elapsed_s = int(round(elapsed_f))
            if args.seconds > 0 and elapsed_f >= args.seconds - 1e-9:
                break
            with lock:
                if args.estop_at is not None and not estop_fired and elapsed_f >= args.estop_at - 1e-9:
                    estop_fired = True
                    print(f">> [t={elapsed_s}s] {sim.command('estop')}", flush=True)
                if args.reset_at is not None and not reset_fired and elapsed_f >= args.reset_at - 1e-9:
                    reset_fired = True
                    print(f">> [t={elapsed_s}s] {sim.command('reset')}", flush=True)
                payload = sim.telemetry() if tick == 0 else sim.step(args.interval)

            raw = json.dumps(payload, ensure_ascii=False)
            if client is not None:
                info = client.publish(TOPIC, raw, qos=1)
                info.wait_for_publish(timeout=5.0)
            print(f"[t={elapsed_s:03d}s] {raw}", flush=True)

            tick += 1
            wait_s = t0 + tick * args.interval - time.monotonic()
            if wait_s > 0:
                time.sleep(wait_s)
    except KeyboardInterrupt:
        pass
    finally:
        if client is not None:
            client.loop_stop()
            client.disconnect()
        print("結束。", flush=True)


if __name__ == "__main__":
    main()
