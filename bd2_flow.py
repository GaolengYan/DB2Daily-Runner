"""Run Brown Dust 2 navigation flows over USB ADB."""

import argparse
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from bd2_crystals import select_lowest_crystal_cave
from bd2_steps import (
    ANNIVERSARY_CHECK_IN, CABIN, CRYSTAL_PANEL, DAILY, DAILY_FLOW, DAILY_PROCEED_BUTTON, DAILY_PROGRESS,
    DAILY_REWARD, DISMISS_DAILY_REWARD, FIELD, FLOWS,
    GROWTH_CHECK_IN, GUILD, GUILD_CHECK_IN, HOME, HOME_NOTICES, LOGIN_BONUS, LOGIN_FLOW, PURCHASE_ERROR,
    RESOURCE_UPDATE, RETURN_HOME_FLOW, TITLE, WifiRequired, await_frame,
)
from bd2_sweeps import apply_sweep_settings, load_settings, load_sweep_templates, wait_for_sweep_rows
from m0_check import CAPTURE_DIR, GAME_PACKAGE, run_adb, select_device


GAME_ACTIVITY = f"{GAME_PACKAGE}/com.unity3d.player.UnityPlayerActivity"
ASSET_DIR = Path(__file__).resolve().parent / "assets" / "navigation"
LANDSCAPE_SIZE = (1080, 2400)
SEARCH_MARGIN = 18
WIFI_REQUIRED_EXIT = 3

@dataclass(frozen=True)
class Anchor:
    bounds: tuple[int, int, int, int]
    minimum_score: float
    white_cutoff: int | None = None


ANCHORS = {
    PURCHASE_ERROR: Anchor((913, 356, 1486, 612), 0.84),
    RESOURCE_UPDATE: Anchor((1010, 176, 1390, 314), 0.91),
    GROWTH_CHECK_IN: Anchor((430, 494, 828, 570), 0.89),
    ANNIVERSARY_CHECK_IN: Anchor((476, 316, 948, 624), 0.89),
    LOGIN_BONUS: Anchor((431, 558, 704, 819), 0.89),
    HOME_NOTICES: Anchor((828, 100, 1771, 252), 0.90),
    CRYSTAL_PANEL: Anchor((1050, 100, 1349, 157), 0.91),
    DAILY_PROGRESS: Anchor((1038, 319, 1340, 365), 0.92),
    DAILY_REWARD: Anchor((1060, 187, 1340, 275), 0.91),
    GUILD_CHECK_IN: Anchor((1140, 350, 1260, 388), 0.85, white_cutoff=225),
    CABIN: Anchor((237, 44, 613, 109), 0.91, white_cutoff=190),
    GUILD: Anchor((237, 44, 526, 109), 0.91, white_cutoff=190),
    DAILY: Anchor((353, 45, 636, 113), 0.85),
    HOME: Anchor((194, 358, 304, 465), 0.85, white_cutoff=235),
    FIELD: Anchor((2010, 41, 2255, 124), 0.80),
    TITLE: Anchor((1558, 744, 2131, 825), 0.80),
}
BUTTON_ANCHORS = {DAILY_PROCEED_BUTTON: Anchor((1860, 972, 2020, 1022), 0.90)}


def match_anchor(gray, anchor, template, horizontal_margin=SEARCH_MARGIN):
    x1, y1, x2, y2 = anchor.bounds
    area = gray[y1 - SEARCH_MARGIN:y2 + SEARCH_MARGIN, x1 - horizontal_margin:x2 + horizontal_margin]
    if anchor.white_cutoff is not None:
        area = cv2.inRange(area, anchor.white_cutoff, 255)
    scores = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(scores)
    return score, (x - horizontal_margin, y - SEARCH_MARGIN)


def classify(frame, templates):
    if frame.shape[:2] != LANDSCAPE_SIZE:
        return None, (0, 0)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    for state, anchor in ANCHORS.items():
        score, offset = match_anchor(gray, anchor, templates[state])
        if score >= anchor.minimum_score:
            return state, offset
    return None, (0, 0)


def load_templates():
    templates = {}
    for state, anchor in {**ANCHORS, **BUTTON_ANCHORS}.items():
        path = ASSET_DIR / f"{state}.png"
        template = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        x1, y1, x2, y2 = anchor.bounds
        if template is None or template.shape != (y2 - y1, x2 - x1):
            raise RuntimeError(f"Invalid navigation template: {path}")
        if anchor.white_cutoff is not None:
            template = cv2.inRange(template, anchor.white_cutoff, 255)
            if np.ptp(template) == 0:
                raise RuntimeError(f"No contrasting detail in navigation template: {path}")
        templates[state] = template
    return templates


class Device:
    def __init__(self, adb_path, serial):
        self.adb_path = adb_path
        self.serial = serial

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
        png = self.adb("exec-out", "screencap", "-p")
        frame = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR) if png else None
        if frame is None:
            raise RuntimeError("ADB did not return a decodable screenshot.")
        return frame

    def tap(self, point):
        # A short stationary touch also worked when a zero-duration tap did not register.
        self.swipe(point, point, 120)

    def swipe(self, start, end, duration):
        if not self.game_has_focus():
            raise RuntimeError("BD2 lost focus before touch input. Unlock the phone and return to the game.")
        self.adb("shell", "input", "touchscreen", "swipe", *map(str, (*start, *end, duration)))


def save_frame(frame, label):
    CAPTURE_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = CAPTURE_DIR / f"flow_{label}_{stamp}.png"
    saved, png = cv2.imencode(".png", frame)
    if not saved:
        raise RuntimeError("Could not encode the navigation screenshot.")
    path.write_bytes(png.tobytes())
    print(f"Saved {path}", flush=True)


def navigate(device, templates, target, actions, timeout):
    deadline = time.monotonic() + timeout
    last_state = None
    attempts = 0
    next_tap = 0.0
    frame = None
    while time.monotonic() < deadline:
        frame = device.screenshot()
        state, offset = classify(frame, templates)
        if state == target and device.game_has_focus():
            print(f"Reached {target}.", flush=True)
            return frame
        if state is not None:
            if state != last_state:
                last_state, attempts, next_tap = state, 0, 0.0
                print(f"Detected {state}.", flush=True)
            step = actions.get(state)
            if step is None:
                raise RuntimeError(f"Cannot reach {target} from {state}. Run the login flow first.")
            if attempts < step.max_attempts and time.monotonic() >= next_tap:
                try:
                    step.execute(device, offset)
                except WifiRequired:
                    if device.game_has_focus():
                        save_frame(frame, "waiting_wifi")
                    raise
                attempts += 1
                next_tap = time.monotonic() + step.retry_after
                deadline = max(deadline, time.monotonic() + step.extra_wait)
        time.sleep(0.5)
    if frame is not None and device.game_has_focus():
        save_frame(frame, f"timeout_{target}")
    label = last_state or "unrecognized screen"
    raise RuntimeError(f"Timed out waiting for {target}. Last recognized screen: {label}.")


def run_flow(device, templates, flow, timeout, cold_start=False):
    if flow.launch_game:
        device.launch(cold_start)
    elif not device.game_has_focus():
        raise RuntimeError("Put BD2 in the foreground, or run the login flow first.")
    actions = {step.screen: step for step in flow.steps}
    frame = navigate(device, templates, flow.target, actions, timeout)
    if flow.return_step is not None:
        actions[flow.target] = flow.return_step
        return navigate(device, templates, HOME, actions, timeout)
    if flow.target == DAILY:
        try:
            settings = load_settings()
        except ValueError as error:
            raise RuntimeError(f"扫荡设置无效：{error}") from error
        if settings is not None:
            is_daily = lambda shot: classify(shot, templates)[0] == DAILY
            try:
                frame = apply_sweep_settings(device, frame, settings, is_daily, ready_timeout=timeout)
                if settings["crystal"]:
                    sweep_templates = load_sweep_templates()
                    frame, rows = wait_for_sweep_rows(device, frame, sweep_templates, is_daily, timeout)
                    x, y = rows["crystal"].plus
                    is_panel = lambda shot: classify(shot, templates)[0] == CRYSTAL_PANEL
                    frame = select_lowest_crystal_cave(device, (493 + x - 2042, y + 63), is_panel, is_daily)
                    frame, rows = wait_for_sweep_rows(device, frame, sweep_templates, is_daily, timeout)
                    if any(row.count != settings[key] for key, row in rows.items()):
                        print("读取到洞穴检查后的次数变化，重新应用扫荡设置。", flush=True)
                        frame = apply_sweep_settings(device, frame, settings, is_daily, ready_timeout=timeout)
            except RuntimeError:
                if device.game_has_focus():
                    save_frame(device.screenshot(), "sweep_adjustment_failed")
                raise
    if flow.final_tap is None:
        return frame

    step, template_name = flow.final_tap
    anchor = BUTTON_ANCHORS[template_name]
    template = templates[template_name]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    # Showing all resource costs can move the label up to 174 px left.
    score, (dx, dy) = match_anchor(gray, anchor, template, horizontal_margin=210)
    x1, y1, x2, y2 = anchor.bounds
    button = gray[y1 + dy:y2 + dy, x1 + dx:x2 + dx]
    if score < anchor.minimum_score or np.median(button) < 0.8 * np.median(template):
        save_frame(frame, f"missing_{template_name}")
        raise RuntimeError("未识别到亮起的「一键进行」按钮，请检查游戏画面。")
    step.execute(device, (dx, dy))
    print("「一键进行」点击已发送，等待游戏显示奖励。", flush=True)
    return finish_daily_proceed(device, templates, timeout)


def finish_daily_proceed(device, templates, timeout):
    try:
        frame = await_frame(
            device, lambda shot: classify(shot, templates)[0] == DAILY_REWARD and device.game_has_focus(),
            "已提交一键进行，但在等待时间内未看到奖励画面。请核对游戏状态。", timeout=timeout,
        )
    except RuntimeError:
        if device.game_has_focus():
            save_frame(device.screenshot(), "waiting_daily_reward")
        raise
    print("已确认每日结算奖励画面。", flush=True)
    save_frame(frame, DAILY_REWARD)
    DISMISS_DAILY_REWARD.execute(device, (0, 0))
    await_frame(
        device, lambda shot: classify(shot, templates)[0] == DAILY,
        "点击蒙版后未回到每日结算页。", timeout=timeout,
    )
    return return_home_from_daily(device, templates, timeout)


def login_to_home(device, templates, timeout, cold_start=False):
    return run_flow(device, templates, LOGIN_FLOW, timeout, cold_start)


def open_daily_collection(device, templates, timeout):
    return run_flow(device, templates, DAILY_FLOW, timeout)


def return_home_from_daily(device, templates, timeout):
    return run_flow(device, templates, RETURN_HOME_FLOW, timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("flows", nargs="+", choices=(*FLOWS, "all"), help="Runs flows in the listed order")
    parser.add_argument("--serial", help="Select an authorized ADB device")
    parser.add_argument("--cold-start", action="store_true", help="Restart BD2 before the login flow")
    parser.add_argument("--timeout", type=int, default=120, help="Maximum seconds per flow")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be at least 1")
    if "all" in args.flows and args.flows != ["all"]:
        parser.error("Run all by itself or list individual flows")
    flow_names = ["login", "daily"] if args.flows == ["all"] else args.flows
    if args.cold_start and flow_names[0] != "login":
        parser.error("--cold-start requires login first or all")

    adb_path = shutil.which("adb")
    if not adb_path:
        raise RuntimeError("adb was not found on PATH.")
    device = Device(adb_path, select_device(adb_path, args.serial))
    templates = load_templates()
    for index, name in enumerate(flow_names):
        flow = FLOWS[name]
        print(f"Running flow: {name}.", flush=True)
        frame = run_flow(device, templates, flow, args.timeout, args.cold_start and index == 0)
        save_frame(frame, name.replace("-", "_") if flow.final_tap or flow.return_step else flow.target)


if __name__ == "__main__":
    try:
        main()
    except WifiRequired as error:
        print(error, file=sys.stderr)
        sys.exit(WIFI_REQUIRED_EXIT)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"BD2 navigation failed: {error}")
