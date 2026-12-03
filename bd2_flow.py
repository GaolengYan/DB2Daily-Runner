"""Open the Brown Dust 2 home screen and Daily Collection over USB ADB."""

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

from bd2_steps import DAILY, DAILY_FLOW, FIELD, FLOWS, HOME, LOGIN_FLOW, PURCHASE_ERROR, RETURN_HOME_FLOW, TITLE
from m0_check import CAPTURE_DIR, GAME_PACKAGE, run_adb, select_device


GAME_ACTIVITY = f"{GAME_PACKAGE}/com.unity3d.player.UnityPlayerActivity"
ASSET_DIR = Path(__file__).resolve().parent / "assets" / "navigation"
LANDSCAPE_SIZE = (1080, 2400)
SEARCH_MARGIN = 18

@dataclass(frozen=True)
class Anchor:
    bounds: tuple[int, int, int, int]
    minimum_score: float
    white_cutoff: int | None = None


ANCHORS = {
    PURCHASE_ERROR: Anchor((913, 356, 1486, 612), 0.84),
    DAILY: Anchor((353, 45, 636, 113), 0.85),
    HOME: Anchor((194, 358, 304, 465), 0.85, white_cutoff=235),
    FIELD: Anchor((2010, 41, 2255, 124), 0.80),
    TITLE: Anchor((1558, 744, 2131, 825), 0.80),
}


def classify(frame, templates):
    if frame.shape[:2] != LANDSCAPE_SIZE:
        return None, (0, 0)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    for state, anchor in ANCHORS.items():
        x1, y1, x2, y2 = anchor.bounds
        area = gray[y1 - SEARCH_MARGIN:y2 + SEARCH_MARGIN, x1 - SEARCH_MARGIN:x2 + SEARCH_MARGIN]
        if anchor.white_cutoff is not None:
            area = cv2.inRange(area, anchor.white_cutoff, 255)
        scores = cv2.matchTemplate(area, templates[state], cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score >= anchor.minimum_score:
            return state, (x - SEARCH_MARGIN, y - SEARCH_MARGIN)
    return None, (0, 0)


def load_templates():
    templates = {}
    for state, anchor in ANCHORS.items():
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
        if not self.game_has_focus():
            raise RuntimeError("BD2 lost focus before the tap. Unlock the phone and return to the game.")
        x, y = map(str, point)
        # A short stationary touch also worked when a zero-duration tap did not register.
        self.adb("shell", "input", "touchscreen", "swipe", x, y, x, y, "120")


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
            if attempts < 2 and time.monotonic() >= next_tap:
                step.execute(device, offset)
                attempts += 1
                next_tap = time.monotonic() + step.retry_after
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
    return navigate(device, templates, flow.target, actions, timeout)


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
        save_frame(frame, flow.target)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"BD2 navigation failed: {error}")
