"""Local browser console for the USB-connected BD2 Daily Runner."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import parse_qs, urlsplit

from bd2_device import Device
from bd2_flow import WIFI_REQUIRED_EXIT
from bd2_steps import FLOWS, FLOW_SEQUENCES, WifiRequired
from bd2_sweeps import RESOURCE_PER_SWEEP, RICE_LIMIT, TORCH_LIMIT, load_settings, save_settings
from m0_check import GAME_PACKAGE, run_adb


ROOT = Path(__file__).resolve().parent
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/media/twilight.webp": ("media/twilight.webp", "image/webp"),
    "/media/compass.png": ("media/compass.png", "image/png"),
}
LABELS = {
    "launch": "打开 DB2",
    "all": "登录 → 打开每日结算",
    "daily-routine": "完整每日流程",
    "login": "登录到主界面",
    "daily": "打开每日结算",
    "daily-proceed": "每日结算 · 一键进行",
    "return-home": "返回主界面",
    "cabin": "我的小屋",
    "guild": "公会",
    "mail": "领取邮件",
    "pass": "领取通行证任务奖励",
    "mirror": "镜中之战",
    "daily-refine": "每日精炼任务",
    "daily-dismantle": "每日分解装备任务",
    "daily-equipment": "每日装备任务 · 精炼和分解",
}


def usb_device():
    adb = shutil.which("adb")
    if not adb:
        return "missing-adb", None
    try:
        serial = run_adb(adb, "-d", "get-serialno").decode().strip()
    except RuntimeError as error:
        message = str(error).lower()
        for keyword, status in (
            ("unauthorized", "unauthorized"), ("offline", "offline"),
            ("more than one", "multiple"), ("no devices", "disconnected"),
            ("no usb", "disconnected"), ("not found", "disconnected"),
        ):
            if keyword in message:
                return status, None
        raise
    devices = run_adb(adb, "devices").decode()
    entries = dict(line.split() for line in devices.splitlines()[1:] if line.strip())
    state = entries.get(serial)
    if state == "device":
        return "ready", Device(adb, serial)
    return state if state in ("unauthorized", "offline") else "disconnected", None


def device_status():
    connection, device = usb_device()
    if device is None:
        return {"usb": connection, "game": "unknown"}
    if device.game_has_focus():
        return {"usb": connection, "game": "foreground"}
    pids = device.adb("shell", f"pidof {GAME_PACKAGE} || true").strip()
    return {"usb": connection, "game": "background" if pids else "closed"}


class Console:
    def __init__(self):
        self.lock = Lock()
        self.lines = deque(maxlen=500)
        self.sequence = 0
        self.job = {"action": None, "state": "idle"}
        self.process = None
        self.closing = False

    def snapshot(self, after):
        with self.lock:
            return {"job": self.job.copy(), "lines": [line for line in self.lines if line["id"] > after]}

    def append(self, message, level="info"):
        with self.lock:
            self.sequence += 1
            self.lines.append({
                "id": self.sequence, "time": datetime.now().strftime("%H:%M:%S"),
                "message": message, "level": level,
            })

    def start(self, action):
        with self.lock:
            if self.closing or self.job["state"] == "running":
                return False
            self.job = {"action": action, "state": "running"}
        Thread(target=self.run, args=(action,), daemon=True).start()
        return True

    def run(self, action):
        self.append(f"开始 · {LABELS[action]}")
        state = "failed"
        try:
            connection, device = usb_device()
            if device is None:
                raise RuntimeError(f"USB ADB 尚未就绪（{connection}）。请查看设备状态。")
            if action == "launch":
                device.launch()
                self.append("DB2 启动指令已完成。", "success")
            else:
                self.run_flow(action, device.serial)
                message = "每日结算已完成，已确认奖励并返回主界面。" if action == "daily-proceed" else "流程完成，已确认目标画面。"
                self.append(message, "success")
            state = "success"
        except WifiRequired:
            state = "waiting-wifi"
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            self.append(str(error), "error")
        finally:
            with self.lock:
                self.process = None
                self.job["state"] = state

    def run_flow(self, action, serial):
        command = [sys.executable, "-u", str(ROOT / "bd2_flow.py"), action, "--serial", serial]
        with self.lock:
            if self.closing:
                raise RuntimeError("控制面板正在关闭。")
            process = self.process = subprocess.Popen(
                command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
        with process.stdout as output:
            for line in output:
                self.append(line.rstrip("\r\n"))
        exit_code = process.wait()
        if exit_code == WIFI_REQUIRED_EXIT:
            raise WifiRequired()
        if exit_code:
            raise RuntimeError(f"流程已停止，退出码 {exit_code}。请查看上方日志。")

    def close(self):
        with self.lock:
            self.closing = True
            process = self.process
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait(timeout=5)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def send_data(self, status, payload, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, status, payload):
        self.send_data(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def local_host(self):
        port = self.server.server_port
        return self.headers.get("Host", "").lower() in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.local_host():
            self.send_json(403, {"error": "请使用本地面板地址。"})
            return
        url = urlsplit(self.path)
        if url.path in STATIC:
            name, content_type = STATIC[url.path]
            self.send_data(200, (ROOT / "web" / name).read_bytes(), content_type)
        elif url.path == "/api/health":
            self.send_json(200, {"service": "bd2-daily-runner"})
        elif url.path == "/api/status":
            try:
                self.send_json(200, device_status())
            except (OSError, RuntimeError, subprocess.SubprocessError):
                self.send_json(200, {"usb": "error", "game": "unknown"})
        elif url.path == "/api/logs":
            try:
                after = int(parse_qs(url.query).get("after", ["0"])[0])
            except ValueError:
                self.send_json(400, {"error": "日志游标无效。"})
                return
            self.send_json(200, self.server.console.snapshot(after))
        elif url.path == "/api/sweep-settings":
            try:
                settings = load_settings()
            except (ValueError, OSError) as error:
                self.send_json(500, {"error": f"读取扫荡设置失败：{error}"})
                return
            self.send_json(200, {
                "settings": settings, "riceLimit": RICE_LIMIT, "torchLimit": TORCH_LIMIT,
                "resourcePerSweep": RESOURCE_PER_SWEEP,
            })
        else:
            self.send_json(404, {"error": "页面不存在。"})

    def do_POST(self):
        origin = f"http://{self.headers.get('Host', '')}"
        if not self.local_host() or self.headers.get("Origin") != origin:
            self.send_json(403, {"error": "请从本地面板发起操作。"})
            return
        if self.path == "/api/sweep-settings":
            self.save_sweep_settings()
            return
        action = urlsplit(self.path).path.removeprefix("/api/action/")
        if action not in ("launch", *FLOW_SEQUENCES, *FLOWS) or self.path != f"/api/action/{action}":
            self.send_json(404, {"error": "未知操作。"})
        elif not self.server.console.start(action):
            self.send_json(409, {"error": "已有操作在运行，请等待完成。"})
        else:
            self.send_json(202, {"accepted": True})

    def save_sweep_settings(self):
        if self.headers.get_content_type() != "application/json":
            self.send_json(415, {"error": "扫荡设置需使用 JSON。"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2048:
                raise ValueError("扫荡设置请求大小无效。")
            settings = save_settings(json.loads(self.rfile.read(size)))
        except (json.JSONDecodeError, UnicodeError):
            self.send_json(400, {"error": "扫荡设置格式无效。"})
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        except OSError as error:
            self.send_json(500, {"error": f"保存扫荡设置失败：{error}"})
        else:
            self.send_json(200, {"settings": settings})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.console = Console()
        print(f"BD2 控制面板：http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.console.close()


if __name__ == "__main__":
    main()
