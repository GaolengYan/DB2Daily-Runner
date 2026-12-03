"""Check the ADB and Airtest screenshot paths on an Android device."""

import argparse
import logging
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


GAME_PACKAGE = "com.neowizgames.game.browndust2"
CAPTURE_DIR = Path(__file__).resolve().parent / "captures"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def run_adb(adb_path, *args):
    result = subprocess.run([adb_path, *args], capture_output=True, timeout=30)
    if result.returncode:
        error = result.stderr or result.stdout
        raise RuntimeError(f"adb {' '.join(args)}: {error.decode(errors='replace').strip()}")
    return result.stdout


def select_device(adb_path, requested):
    output = run_adb(adb_path, "devices").decode().strip()
    devices = dict(line.split() for line in output.splitlines()[1:] if line.strip())
    if requested:
        candidates = [requested]
    else:
        candidates = [serial for serial, state in devices.items() if state == "device"]
    if len(candidates) > 1:
        raise RuntimeError(f"Multiple devices are online. Choose --serial from {', '.join(candidates)}.")
    if not candidates or devices.get(candidates[0]) != "device":
        states = ", ".join(f"{serial} ({state})" for serial, state in devices.items()) or "none"
        raise RuntimeError(f"No matching authorized device. ADB devices: {states}.")
    return candidates[0]


def check_frame(image, source):
    if image is None or image.size == 0:
        raise RuntimeError(f"{source} did not return a decodable screenshot.")
    if image.min() == image.max():
        raise RuntimeError(f"{source} returned a solid-color screenshot. Check the phone display.")
    height, width = image.shape[:2]
    return width, height


def main():
    parser = argparse.ArgumentParser(description="BD2 Daily Runner M0 screenshot check")
    parser.add_argument("--serial", help="Use the specified ADB device")
    parser.add_argument("--require-game", action="store_true", help="Require BD2 in the foreground")
    parser.add_argument("--count", type=int, default=1, help="Capture this many pairs and save the last")
    parser.add_argument("--tap", nargs=2, type=int, metavar=("X", "Y"), help="Optional tap on a safe screen")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be at least 1")

    adb_path = shutil.which("adb")
    if not adb_path:
        raise RuntimeError("adb was not found on PATH.")
    serial = select_device(adb_path, args.serial)

    import cv2
    import numpy as np
    from airtest.core.android.android import Android
    from airtest.core.android.cap_methods.adbcap import AdbCap
    from airtest.core.error import AdbError

    logging.getLogger("airtest").setLevel(logging.WARNING)

    def device_adb(*command):
        return run_adb(adb_path, "-s", serial, *command)

    def shell(*command):
        return device_adb("shell", *command).decode(errors="replace").strip()

    def foreground():
        windows = shell("dumpsys", "window", "displays")
        focus = re.search(r"mCurrentFocus=Window\{\S+\s+u\d+\s+([^\s}]+)", windows)
        return focus[1] if focus else "unknown"

    def check_foreground():
        activity = foreground()
        if args.require_game and activity.split("/", 1)[0] != GAME_PACKAGE:
            raise RuntimeError(f"Open BD2 on the phone before capturing. Foreground: {activity}")
        return activity

    print(f"ADB: {adb_path}")
    print(f"Device: {serial}, {shell('getprop', 'ro.product.model')}")
    print(f"Android: {shell('getprop', 'ro.build.version.release')} (API {shell('getprop', 'ro.build.version.sdk')})")
    print(f"Build: {shell('getprop', 'ro.build.version.incremental')}")
    print(shell("wm", "size"))
    print(shell("wm", "density"))
    print(f"Foreground: {check_foreground()}")

    device = Android(serialno=serial, adb_path=adb_path, ori_method="ADBORI")
    # Select Airtest's native ADB backend directly so it cannot fall back to a phone helper.
    airtest_capture = AdbCap(device.adb)

    def encode_png(frame):
        saved, png = cv2.imencode(".png", frame)
        if not saved:
            raise RuntimeError("Could not encode the Airtest screenshot as PNG.")
        return png.tobytes()

    display = device.get_display_info()
    print(f"Airtest display: {display['width']} x {display['height']}, rotation {display['rotation']}")

    for index in range(1, args.count + 1):
        adb_png = device_adb("exec-out", "screencap", "-p")
        if not adb_png.startswith(PNG_SIGNATURE):
            raise RuntimeError("ADB did not return a PNG screenshot.")
        adb_frame = cv2.imdecode(np.frombuffer(adb_png, dtype=np.uint8), cv2.IMREAD_COLOR)
        adb_size = check_frame(adb_frame, "ADB")
        airtest_frame = airtest_capture.snapshot()
        airtest_size = check_frame(airtest_frame, "Airtest")
        if adb_size != airtest_size:
            raise RuntimeError(f"Screenshot sizes differ: ADB {adb_size}, Airtest {airtest_size}.")
        if args.require_game:
            check_foreground()
        print(f"Capture {index}/{args.count}: ADB and Airtest {adb_size[0]} x {adb_size[1]}")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    CAPTURE_DIR.mkdir(exist_ok=True)

    def save_capture(source, png):
        path = CAPTURE_DIR / f"{source}_{stamp}.png"
        path.write_bytes(png)
        print(f"Saved {path}")

    save_capture("adb", adb_png)
    save_capture("airtest", encode_png(airtest_frame))
    if args.tap:
        x, y = args.tap
        width, height = adb_size
        if not (0 <= x < width and 0 <= y < height):
            raise RuntimeError(f"Tap coordinates must be within {width} x {height}.")
        check_foreground()
        try:
            device.adb.touch((x, y))
        except AdbError as error:
            raise RuntimeError(f"Airtest could not send the tap: {error}") from error
        print(f"Sent Airtest tap at ({x}, {y}).")
        after_tap = airtest_capture.snapshot()
        check_frame(after_tap, "Airtest after tap")
        save_capture("after_tap", encode_png(after_tap))


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"M0 failed: {error}")
