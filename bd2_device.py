"""USB ADB transport and the coordinate system shared by game flows."""

import re
from dataclasses import dataclass

import cv2
import numpy as np

from m0_check import GAME_PACKAGE, run_adb


GAME_ACTIVITY = f"{GAME_PACKAGE}/com.unity3d.player.UnityPlayerActivity"
REFERENCE_WIDTH = 2400
REFERENCE_HEIGHT = 1080
LANDSCAPE_SIZE = (REFERENCE_HEIGHT, REFERENCE_WIDTH)


@dataclass(frozen=True)
class GameDisplay:
    width: int
    height: int

    def __post_init__(self):
        if self.width <= 0 or self.height <= 0 or self.width * REFERENCE_HEIGHT != self.height * REFERENCE_WIDTH:
            raise RuntimeError(
                f"检测到 {self.width} × {self.height} 横屏截图，当前仅支持 20:9 的游戏布局，已停止操作。"
            )

    def normalize(self, frame):
        if frame.shape[:2] == LANDSCAPE_SIZE:
            return frame
        interpolation = cv2.INTER_AREA if self.width > REFERENCE_WIDTH else cv2.INTER_CUBIC
        return cv2.resize(frame, (REFERENCE_WIDTH, REFERENCE_HEIGHT), interpolation=interpolation)

    def to_device(self, point):
        x, y = point
        if not (0 <= x < REFERENCE_WIDTH and 0 <= y < REFERENCE_HEIGHT):
            raise RuntimeError(f"点击坐标 {point} 超出基准画面，已停止操作。")
        return (
            min(self.width - 1, round(x * self.width / REFERENCE_WIDTH)),
            min(self.height - 1, round(y * self.height / REFERENCE_HEIGHT)),
        )


class Device:
    def __init__(self, adb_path, serial):
        self.adb_path = adb_path
        self.serial = serial
        self._display = None

    def adb(self, *args):
        return run_adb(self.adb_path, "-s", self.serial, *args)

    def game_has_focus(self):
        windows = self.adb("shell", "dumpsys", "window", "displays").decode(errors="replace")
        return bool(re.search(rf"mCurrentFocus=Window\{{\S+\s+u\d+\s+{re.escape(GAME_PACKAGE)}/", windows))

    def uses_wifi(self):
        networks = self.adb("shell", "dumpsys", "connectivity").decode(errors="replace")
        active = re.search(r"(?m)^Active default network:\s*(\d+)", networks)
        if not active:
            return False
        for line in networks.splitlines():
            if "NetworkAgentInfo" in line and f"network{{{active[1]}}}" in line:
                transport = re.search(r"\bTransports:\s*(.*?)\s+Capabilities:", line)
                return bool(transport and re.search(r"\bWIFI\b", transport[1]) and re.search(r"\bVALIDATED\b", line))
        return False

    def launch(self, cold_start=False):
        if cold_start:
            self.adb("shell", "am", "force-stop", GAME_PACKAGE)
        elif self.game_has_focus():
            return
        print("Launching Brown Dust 2.", flush=True)
        self.adb("shell", "am", "start", "-W", "-n", GAME_ACTIVITY)

    def screenshot(self):
        self._display = None
        png = self.adb("exec-out", "screencap", "-p")
        frame = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR) if png else None
        if frame is None:
            raise RuntimeError("ADB did not return a decodable screenshot.")
        height, width = frame.shape[:2]
        if width <= height:
            # Android can briefly show the portrait launcher while the game opens.
            return frame
        display = GameDisplay(width, height)
        normalized = display.normalize(frame)
        self._display = display
        return normalized

    def tap(self, point):
        # A short stationary touch also worked when a zero-duration tap did not register.
        self.swipe(point, point, 120)

    def swipe(self, start, end, duration):
        if not self.game_has_focus():
            raise RuntimeError("BD2 lost focus before touch input. Unlock the phone and return to the game.")
        if self._display is None:
            raise RuntimeError("尚未读取支持的横屏游戏画面，已停止点击。")
        start = self._display.to_device(start)
        end = self._display.to_device(end)
        self.adb("shell", "input", "touchscreen", "swipe", *map(str, (*start, *end, duration)))
