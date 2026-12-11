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
    DAILY_REWARD, DISMISS_DAILY_REWARD, FIELD, FLOWS, FLOW_SEQUENCES,
    GROWTH_CHECK_IN, GUILD, GUILD_CHECK_IN, HOME, HOME_NOTICES, LOGIN_BONUS, LOGIN_FLOW, PURCHASE_ERROR,
    RESOURCE_UPDATE, RETURN_HOME_FLOW, TITLE, RANK_PROMOTION, REFINE_FINISHED_PANEL, WifiRequired, await_frame,
    MAIL, MAIL_EMPTY, MAIL_CLAIM_BUTTON, MAIL_FLOW, CLAIM_MAIL, RETURN_FROM_MAIL,
    PASS, PASS_FLOW, PASS_TASK_ICON, PASS_CLAIM_BUTTON, RETURN_FROM_PASS,
)
from bd2_steps import (
    CHALLENGES, MIRROR_FLOW, MIRROR_LOBBY, MIRROR_AUTO, MIRROR_MULTIPLIER,
    MIRROR_SUMMARY, MIRROR_RESULT, MIRROR_FORTY, MIRROR_ONCE, GO_MIRROR_FIELD,
    OPEN_MIRROR_AUTO, OPEN_MULTIPLIER, MAX_MULTIPLIER, CONFIRM_MULTIPLIER,
    MIN_MIRROR_BATTLES, START_MIRROR_BATTLE, CLOSE_MIRROR_SUMMARY, LEAVE_MIRROR_RESULT,
    DISMISS_MIRROR_NOTICES, STORY_FIELD, STORY_MOVEMENT,
    RANK_DEMOTION, SEASON_REWARD, ENTER_HOME, MIRROR_ENTRY, FIRST_R_MARKED,
)
from bd2_steps import (
    ADD_ENHANCE_BUDGET, CLOSE_ENHANCE_RESULT, ENHANCE_ATTEMPTS_MAX, ENHANCE_AUTO_ON,
    ENHANCE_BUDGET_KNOB, ENHANCE_ONCE, ENHANCE_ONE, ENHANCE_RESULT, ENHANCE_RESULT_ONE,
    ENHANCE_SELECT, ENHANCE_SETTINGS, ENHANCE_TARGET_SIX, ENHANCE_ZERO, FILTER_R, FIRST_R,
    MAX_ENHANCE_ATTEMPTS, OPEN_ENHANCE, OPEN_ENHANCE_SETTINGS, OPEN_EQUIPMENT_FILTER, SELECT_FIRST_ENHANCE,
    SET_ENHANCE_TARGET, TOGGLE_AUTO_DISMANTLE, TOGGLE_WORN_EQUIPMENT,
)
from bd2_steps import (
    CONFIRM_EQUIPMENT_FILTER, EQUIPMENT, EQUIPMENT_FILTER, EXIT_EQUIPMENT, EXIT_REFINE_PANEL,
    FILTER_APPLIED, FIRST_UR, INVENTORY,
    OPEN_FIRST_EQUIPMENT, OPEN_REFINE, REFINE_BUTTON, REFINE_COMPLETED, REFINE_DETAIL,
    REFINE_FILTER_OPTIONS, REFINE_ONCE, REFINE_PANEL, RESET_EQUIPMENT_FILTER, SAVE_EQUIPMENT_FILTER,
)
from bd2_sweeps import apply_sweep_settings, load_settings, load_sweep_templates, split_glyphs, wait_for_sweep_rows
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
    RANK_PROMOTION: Anchor((1115, 851, 1287, 896), 0.91),
    RANK_DEMOTION: Anchor((1115, 851, 1287, 896), 0.91),
    SEASON_REWARD: Anchor((1528, 67, 1820, 151), 0.92),
    GROWTH_CHECK_IN: Anchor((430, 494, 828, 570), 0.89),
    ANNIVERSARY_CHECK_IN: Anchor((476, 316, 948, 624), 0.89),
    LOGIN_BONUS: Anchor((431, 558, 704, 819), 0.89),
    HOME_NOTICES: Anchor((828, 100, 1771, 252), 0.90),
    CRYSTAL_PANEL: Anchor((1050, 100, 1349, 157), 0.91),
    DAILY_PROGRESS: Anchor((1038, 319, 1340, 365), 0.92),
    DAILY_REWARD: Anchor((1060, 187, 1340, 275), 0.91),
    EQUIPMENT_FILTER: Anchor((1103, 104, 1295, 158), 0.95),
    REFINE_COMPLETED: Anchor((1488, 52, 1730, 94), 0.91),
    REFINE_PANEL: Anchor((342, 43, 714, 111), 0.91, white_cutoff=180),
    REFINE_FINISHED_PANEL: Anchor((1390, 947, 1550, 991), 0.92),
    REFINE_DETAIL: Anchor((1742, 810, 1870, 854), 0.92),
    MAIL: Anchor((342, 43, 618, 112), 0.91, white_cutoff=180),
    PASS: Anchor((350, 43, 570, 110), 0.91, white_cutoff=180),
    CHALLENGES: Anchor((350, 44, 620, 112), 0.91, white_cutoff=180),
    MIRROR_MULTIPLIER: Anchor((980, 205, 1424, 258), 0.93),
    MIRROR_AUTO: Anchor((651, 103, 833, 159), 0.93),
    MIRROR_SUMMARY: Anchor((1054, 212, 1348, 274), 0.93),
    MIRROR_RESULT: Anchor((1990, 942, 2202, 1003), 0.92),
    MIRROR_LOBBY: Anchor((1740, 935, 1870, 990), 0.90),
    INVENTORY: Anchor((353, 45, 566, 110), 0.92, white_cutoff=180),
    ENHANCE_RESULT: Anchor((1109, 137, 1292, 190), 0.94),
    ENHANCE_SETTINGS: Anchor((652, 87, 889, 142), 0.94),
    ENHANCE_SELECT: Anchor((1068, 923, 1379, 972), 0.94),
    EQUIPMENT: Anchor((354, 45, 522, 110), 0.92, white_cutoff=180),
    GUILD_CHECK_IN: Anchor((1140, 350, 1260, 388), 0.85, white_cutoff=225),
    CABIN: Anchor((237, 44, 613, 109), 0.91, white_cutoff=190),
    GUILD: Anchor((237, 44, 526, 109), 0.91, white_cutoff=190),
    DAILY: Anchor((353, 45, 636, 113), 0.85),
    HOME: Anchor((194, 358, 304, 465), 0.85, white_cutoff=235),
    FIELD: Anchor((2010, 41, 2255, 124), 0.80),
    STORY_FIELD: Anchor((2194, 62, 2246, 116), 0.87, white_cutoff=221),
    TITLE: Anchor((1558, 744, 2131, 825), 0.80),
}
BUTTON_ANCHORS = {
    STORY_MOVEMENT: Anchor((310, 658, 554, 899), 0.85, white_cutoff=185),
    DAILY_PROCEED_BUTTON: Anchor((1860, 972, 2020, 1022), 0.90),
    FILTER_APPLIED: Anchor((2058, 112, 2124, 168), 0.90),
    FIRST_UR: Anchor((1200, 232, 1246, 268), 0.80),
    REFINE_BUTTON: Anchor((1848, 946, 1924, 988), 0.92),
    MAIL_EMPTY: Anchor((1406, 572, 1648, 616), 0.90),
    MAIL_CLAIM_BUTTON: Anchor((1975, 947, 2110, 985), 0.90),
    PASS_TASK_ICON: Anchor((2115, 711, 2182, 782), 0.85, white_cutoff=180),
    PASS_CLAIM_BUTTON: Anchor((1851, 851, 1988, 905), 0.90),
    MIRROR_FORTY: Anchor((1618, 220, 1702, 264), 0.92),
    MIRROR_ONCE: Anchor((1108, 762, 1302, 808), 0.92),
    MIRROR_ENTRY: Anchor((386, 178, 598, 225), 0.91),
    FIRST_R: Anchor((1214, 231, 1248, 268), 0.86),
    FIRST_R_MARKED: Anchor((1214, 231, 1248, 268), 0.86),
    ENHANCE_ZERO: Anchor((1069, 980, 1194, 1020), 0.97),
    ENHANCE_ONE: Anchor((1069, 980, 1194, 1020), 0.97),
    ENHANCE_TARGET_SIX: Anchor((654, 266, 686, 302), 0.96),
    ENHANCE_ATTEMPTS_MAX: Anchor((654, 440, 731, 478), 0.96),
    ENHANCE_BUDGET_KNOB: Anchor((1038, 599, 1061, 623), 0.91),
    ENHANCE_AUTO_ON: Anchor((1665, 767, 1743, 813), 0.96),
    ENHANCE_RESULT_ONE: Anchor((809, 361, 1574, 409), 0.95),
}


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
            if state == CHALLENGES:
                entry_score, _ = match_anchor(gray, BUTTON_ANCHORS[MIRROR_ENTRY], templates[MIRROR_ENTRY])
                if entry_score < BUTTON_ANCHORS[MIRROR_ENTRY].minimum_score:
                    continue
            if state == STORY_FIELD:
                movement = BUTTON_ANCHORS[STORY_MOVEMENT]
                movement_score, _ = match_anchor(gray, movement, templates[STORY_MOVEMENT])
                if movement_score < movement.minimum_score:
                    continue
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


def navigate(device, templates, target, actions, timeout, *, login_started=None):
    deadline = time.monotonic() + timeout
    last_state = None
    attempts = 0
    next_tap = 0.0
    frame = None
    next_login_notice = login_started + 30 if login_started is not None else None
    update_wait_notice = None
    while time.monotonic() < deadline:
        frame = device.screenshot()
        state, offset = classify(frame, templates)
        if next_login_notice is not None:
            now = time.monotonic()
            if state is not None:
                next_login_notice = None
            elif now >= next_login_notice:
                print(f"正在等待游戏登录界面，已等待 {int(now - login_started)} 秒。", flush=True)
                next_login_notice = now + 30
        if update_wait_notice is not None and state in (None, RESOURCE_UPDATE):
            if time.monotonic() >= update_wait_notice:
                print("资源更新或游戏加载中，继续等待。", flush=True)
                update_wait_notice = time.monotonic() + 30
        elif state is not None and state != RESOURCE_UPDATE:
            update_wait_notice = None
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
                if state == RESOURCE_UPDATE:
                    update_wait_notice = time.monotonic() + 30
                next_tap = time.monotonic() + step.retry_after
                deadline = max(deadline, time.monotonic() + step.extra_wait)
        time.sleep(0.5)
    if frame is not None and device.game_has_focus():
        save_frame(frame, f"timeout_{target}")
    label = last_state or "unrecognized screen"
    raise RuntimeError(f"Timed out waiting for {target}. Last recognized screen: {label}.")


def run_flow(device, templates, flow, timeout, cold_start=False):
    login_started = None
    if flow.launch_game:
        login_started = time.monotonic()
        device.launch(cold_start)
    elif not device.game_has_focus():
        raise RuntimeError("Put BD2 in the foreground, or run the login flow first.")
    actions = {step.screen: step for step in flow.steps}
    frame = navigate(device, templates, flow.target, actions, timeout, login_started=login_started)
    if flow is MIRROR_FLOW:
        try:
            return mirror_battle(device, templates, timeout)
        except RuntimeError:
            if device.game_has_focus():
                save_frame(device.screenshot(), "mirror_stopped")
            raise
    if flow is MAIL_FLOW:
        return claim_mail(device, templates, frame, timeout)
    if flow is PASS_FLOW:
        try:
            return claim_passes(device, templates, timeout)
        except RuntimeError:
            if device.game_has_focus():
                save_frame(device.screenshot(), "pass_stopped")
            raise
    if flow.equipment_tasks:
        return run_equipment_tasks(device, templates, timeout, flow.equipment_tasks)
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


def claim_mail(device, templates, frame, timeout):
    def can_claim(shot):
        return matches_button(shot, templates, MAIL_CLAIM_BUTTON) and enabled(shot, 1940, 970)

    def claim_finished(shot):
        state = classify(shot, templates)[0]
        finished = state == DAILY_REWARD or (state == MAIL and matches_button(shot, templates, MAIL_EMPTY))
        return finished and device.game_has_focus()

    if matches_button(frame, templates, MAIL_EMPTY):
        print("普通邮箱没有待领取邮件。", flush=True)
    else:
        if not can_claim(frame):
            raise RuntimeError("未识别到可用的邮件「全部领取」按钮。")
        for attempt in range(2):
            CLAIM_MAIL.execute(device, (0, 0))
            try:
                result = await_frame(
                    device, claim_finished, "已点击全部领取，但未确认邮件领取结果。", timeout=timeout,
                )
                break
            except RuntimeError:
                if not device.game_has_focus():
                    raise
                frame = device.screenshot()
                save_frame(frame, "mail_claim_timeout")
                if claim_finished(frame):
                    result = frame
                    break
                if attempt or classify(frame, templates)[0] != MAIL or not can_claim(frame):
                    raise
                print("普通邮箱仍有可领取邮件，再试一次。", flush=True)
        if classify(result, templates)[0] == DAILY_REWARD:
            save_frame(result, "mail_reward")
            DISMISS_DAILY_REWARD.execute(device, (0, 0))
            await_frame(device, lambda shot: device.game_has_focus() and classify(shot, templates)[0] == MAIL,
                        "关闭邮件奖励后未返回邮箱。", timeout=timeout)
        else:
            print("普通邮箱已清空。", flush=True)
    return navigate(device, templates, HOME, {MAIL: RETURN_FROM_MAIL}, timeout)


def claim_passes(device, templates, timeout):
    wait_for = equipment_waiter(device, templates, timeout)
    seen = []
    for page in range(12):
        frame = wait_for(PASS, "未识别到通行证页面。")
        cards = []
        for y in (145, 305, 465, 625, 785):
            card = frame[y:y + 110, 250:500]
            if card.shape[:2] != (110, 250) or np.std(card) < 18:
                break
            cards.append((y, card.copy()))
        if not cards:
            raise RuntimeError("未识别到通行证列表，请检查页面。")
        for y, card in cards:
            if any(cv2.matchTemplate(card, previous, cv2.TM_CCOEFF_NORMED)[0, 0] > 0.97
                   for previous in seen):
                continue
            current = wait_for(PASS, "选择通行证前页面已变化。")
            if cv2.matchTemplate(current[y:y + 110, 250:500], card, cv2.TM_CCOEFF_NORMED)[0, 0] < 0.95:
                raise RuntimeError("通行证列表发生变化，请重新运行。")
            print(f"检查第 {len(seen) + 1} 个通行证。", flush=True)
            device.tap((380, y + 55))
            wait_for(PASS, "选择通行证后页面未就绪。")
            device.tap((2150, 750))
            frame = wait_for(PASS, "未确认进入通行证任务页面。",
                             lambda shot: matches_button(shot, templates, PASS_TASK_ICON))
            if enabled(frame, 1830, 880):
                if not matches_button(frame, templates, PASS_CLAIM_BUTTON):
                    raise RuntimeError("未识别到任务页的「全部获得」按钮。")
                print("领取通行证任务奖励。", flush=True)
                device.tap((1900, 880))
                reward = await_frame(device, lambda shot: device.game_has_focus()
                                     and classify(shot, templates)[0] == DAILY_REWARD,
                                     "已点击全部获得，但未识别到奖励画面。", timeout=timeout)
                save_frame(reward, "pass_reward")
                DISMISS_DAILY_REWARD.execute(device, (0, 0))
                wait_for(PASS, "关闭奖励后未返回通行证页面。",
                         lambda shot: matches_button(shot, templates, PASS_TASK_ICON))
            else:
                print("该通行证当前没有可领取的任务奖励。", flush=True)
            seen.append(card)
        frame = wait_for(PASS, "通行证列表不可见。")
        before = frame[140:920, 245:540]
        device.swipe((390, 700), (390, 240), 650)
        time.sleep(1)
        after = wait_for(PASS, "滑动通行证列表后页面不可见。")[140:920, 245:540]
        if np.mean(cv2.absdiff(before, after)) < 3:
            return navigate(device, templates, HOME, {PASS: RETURN_FROM_PASS}, timeout)
    raise RuntimeError("通行证列表滚动次数过多，请检查列表。")


def mirror_battle(device, templates, timeout):
    wait_for = equipment_waiter(device, templates, timeout)
    dismiss_notices = {step.screen: step for step in DISMISS_MIRROR_NOTICES}
    navigate(device, templates, FIELD, {CHALLENGES: GO_MIRROR_FIELD, **dismiss_notices}, timeout)
    print("向左下移动进入镜中之战。", flush=True)
    device.swipe((435, 784), (345, 880), 1200)
    wait_for(MIRROR_LOBBY, "移动后未进入镜中之战界面。")
    OPEN_MIRROR_AUTO.execute(device, (0, 0))
    wait_for(MIRROR_AUTO, "未打开自动战斗设置。")
    OPEN_MULTIPLIER.execute(device, (0, 0))
    wait_for(MIRROR_MULTIPLIER, "未打开鲜血鸡尾酒消耗设置。")
    MAX_MULTIPLIER.execute(device, (0, 0))
    wait_for(MIRROR_MULTIPLIER, "未确认消耗倍数设置。")
    CONFIRM_MULTIPLIER.execute(device, (0, 0))
    wait_for(MIRROR_AUTO, "未确认鲜血鸡尾酒消耗为 40 倍。",
             lambda shot: matches_button(shot, templates, MIRROR_FORTY))
    MIN_MIRROR_BATTLES.execute(device, (0, 0))
    wait_for(MIRROR_AUTO, "未确认 40 倍、自动战斗 1 次。",
             lambda shot: matches_button(shot, templates, MIRROR_FORTY)
             and matches_button(shot, templates, MIRROR_ONCE))
    START_MIRROR_BATTLE.execute(device, (0, 0))
    result = await_frame(
        device,
        lambda shot: device.game_has_focus() and classify(shot, templates)[0] in (MIRROR_SUMMARY, MIRROR_RESULT),
        "战斗已开始，但未识别到战斗结果，请检查游戏画面。", timeout=timeout,
    )
    save_frame(result, "mirror_battle_result")
    return navigate(
        device, templates, HOME,
        {MIRROR_SUMMARY: CLOSE_MIRROR_SUMMARY, MIRROR_RESULT: LEAVE_MIRROR_RESULT,
         **dismiss_notices, FIELD: ENTER_HOME},
        timeout,
    )


def equipment_waiter(device, templates, timeout):
    def wait_for(state, message, ready=None):
        return await_frame(
            device,
            lambda shot: classify(shot, templates)[0] == state
            and (ready is None or ready(shot))
            and device.game_has_focus(),
            message,
            timeout=timeout,
        )

    return wait_for


def run_equipment_tasks(device, templates, timeout, tasks):
    actions = {"refine": refine_equipment, "dismantle": dismantle_equipment}
    for index, task in enumerate(tasks):
        try:
            if index:
                navigate(device, templates, EQUIPMENT_FILTER, {EQUIPMENT: OPEN_EQUIPMENT_FILTER}, timeout)
            actions[task](device, templates, timeout)
        except RuntimeError:
            if device.game_has_focus():
                save_frame(device.screenshot(), f"daily_{task}_stopped")
            raise
    return navigate(device, templates, HOME, {EQUIPMENT: EXIT_EQUIPMENT}, timeout)


def matches_button(shot, templates, name):
    anchor = BUTTON_ANCHORS[name]
    score, _ = match_anchor(cv2.cvtColor(shot, cv2.COLOR_BGR2GRAY), anchor, templates[name])
    return score >= anchor.minimum_score


def enabled(shot, x, y):
    return np.median(shot[y - 5:y + 5, x - 5:x + 5]) > 150


def apply_equipment_filter(device, wait_for, options, exclude_worn=False):
    def selected(shot, step):
        x, y = step.point
        blue, _, red = np.median(shot[y - 25:y - 15, x - 40:x - 30], axis=(0, 1))
        return blue >= 75 and blue - red >= 25

    def worn_checked(shot):
        blue, _, red = np.median(shot[894:902, 1110:1118], axis=(0, 1))
        return red - blue > 60

    def filter_ready(shot):
        return (all(selected(shot, step) for step in options)
                and (not exclude_worn or not worn_checked(shot)))

    wait_for(EQUIPMENT_FILTER, "未识别到装备筛选面板。")
    RESET_EQUIPMENT_FILTER.execute(device, (0, 0))
    wait_for(EQUIPMENT_FILTER, "未确认筛选条件已初始化。",
             lambda shot: not any(selected(shot, step) for step in options))
    for step in options:
        step.execute(device, (0, 0))
        wait_for(EQUIPMENT_FILTER, f"未确认已选中：{step.label}。", lambda shot: selected(shot, step))

    frame = wait_for(EQUIPMENT_FILTER, "未识别到装备筛选面板。")
    if exclude_worn and worn_checked(frame):
        TOGGLE_WORN_EQUIPMENT.execute(device, (0, 0))
    frame = wait_for(EQUIPMENT_FILTER, "未核对到设定的筛选条件和可用的确认按钮。", filter_ready)
    if not exclude_worn and enabled(frame, 1520, 956):
        SAVE_EQUIPMENT_FILTER.execute(device, (0, 0))
        wait_for(EQUIPMENT_FILTER, "未确认筛选已保存。",
                 lambda shot: filter_ready(shot) and not enabled(shot, 1520, 956))
    frame = wait_for(EQUIPMENT_FILTER, "未核对到筛选条件。", filter_ready)
    if enabled(frame, 1750, 956):
        CONFIRM_EQUIPMENT_FILTER.execute(device, (0, 0))
    else:
        print("筛选条件已应用，关闭筛选面板。", flush=True)
        device.tap((1950, 90))


def refine_equipment(device, templates, timeout):
    def gold_digits(shot):
        return np.all(shot[62:108, 1990:2210] >= 180, axis=2)

    wait_for = equipment_waiter(device, templates, timeout)
    apply_equipment_filter(device, wait_for, REFINE_FILTER_OPTIONS)
    wait_for(EQUIPMENT, "未找到筛选后的第一件 UR 装备。",
             lambda shot: matches_button(shot, templates, FILTER_APPLIED)
             and matches_button(shot, templates, FIRST_UR))
    OPEN_FIRST_EQUIPMENT.execute(device, (0, 0))
    wait_for(REFINE_DETAIL, "第一件装备没有可用的「精炼」按钮。",
             lambda shot: enabled(shot, 1750, 840))
    OPEN_REFINE.execute(device, (0, 0))
    frame = wait_for(REFINE_PANEL, "未找到右下角可用的单次「精炼」按钮。",
                     lambda shot: matches_button(shot, templates, REFINE_BUTTON) and enabled(shot, 2050, 968))
    before = gold_digits(frame)
    REFINE_ONCE.execute(device, (0, 0))
    result = await_frame(
        device,
        lambda shot: device.game_has_focus() and (
            classify(shot, templates)[0] == REFINE_COMPLETED
            or (classify(shot, templates)[0] == REFINE_PANEL
                and np.count_nonzero(before != gold_digits(shot)) >= 30)
        ),
        "已点击一次「精炼」，但未确认任务提示或金币扣除。请核对游戏画面。",
        timeout=timeout,
    )
    print("已确认完成一次装备精炼。", flush=True)
    save_frame(result, "daily_refine_result")
    panel = await_frame(
        device,
        lambda shot: classify(shot, templates)[0] in (REFINE_PANEL, REFINE_FINISHED_PANEL) and device.game_has_focus(),
        "精炼已完成，但未确认精炼面板的返回入口。",
        timeout=timeout,
    )
    state, offset = classify(panel, templates)
    if state == REFINE_FINISHED_PANEL:
        offset = (0, 0)
    EXIT_REFINE_PANEL.execute(device, offset)
    return wait_for(EQUIPMENT, "精炼已完成，但返回后未识别到装备列表。")


def dismantle_equipment(device, templates, timeout):
    wait_for = equipment_waiter(device, templates, timeout)

    def matches(shot, name):
        return matches_button(shot, templates, name)

    def budget_knob(shot):
        anchor = BUTTON_ANCHORS[ENHANCE_BUDGET_KNOB]
        gray = cv2.cvtColor(shot, cv2.COLOR_BGR2GRAY)
        score, (dx, _) = match_anchor(gray, anchor, templates[ENHANCE_BUDGET_KNOB], horizontal_margin=610)
        return 1049 + dx if score >= anchor.minimum_score and -4 <= dx <= 605 else None

    def budget_amount(shot):
        return np.all(shot[638:678, 703:1070] >= 170, axis=2)

    def estimate_within_budget(shot):
        # Auto-dismantle replaces the slider with a fixed displayed cost.
        amount = np.all(shot[682:721, 703:1060] >= 170, axis=2)
        digits = [glyph for glyph in split_glyphs(amount) if glyph.any(axis=1).sum() >= 16]
        return 1 <= len(digits) <= 5

    apply_equipment_filter(device, wait_for, (FILTER_R,), exclude_worn=True)
    wait_for(EQUIPMENT, "没找到未穿戴的 R 装备。",
             lambda shot: matches(shot, FILTER_APPLIED)
             and (matches(shot, FIRST_R) or matches(shot, FIRST_R_MARKED)))
    OPEN_ENHANCE.execute(device, (0, 0))
    wait_for(ENHANCE_SELECT, "未确认强化列表从 0 件开始，或首件装备不是 R。",
             lambda shot: matches(shot, ENHANCE_ZERO)
             and (matches(shot, FIRST_R) or matches(shot, FIRST_R_MARKED)))
    SELECT_FIRST_ENHANCE.execute(device, (0, 0))
    wait_for(ENHANCE_SELECT, "未确认只选中一件装备。", lambda shot: matches(shot, ENHANCE_ONE))
    OPEN_ENHANCE_SETTINGS.execute(device, (0, 0))

    frame = wait_for(ENHANCE_SETTINGS, "未打开强化设置。")
    if matches(frame, ENHANCE_AUTO_ON):
        TOGGLE_AUTO_DISMANTLE.execute(device, (0, 0))
        wait_for(ENHANCE_SETTINGS, "无法恢复金额上限设置。", lambda shot: budget_knob(shot) is not None
                 and not matches(shot, ENHANCE_AUTO_ON))
    SET_ENHANCE_TARGET.execute(device, (0, 0))
    wait_for(ENHANCE_SETTINGS, "未确认目标强化值为 6。", lambda shot: matches(shot, ENHANCE_TARGET_SIX))
    MAX_ENHANCE_ATTEMPTS.execute(device, (0, 0))
    frame = wait_for(ENHANCE_SETTINGS, "未确认尝试次数已设为 Max 或无法定位金额滑块。",
                     lambda shot: matches(shot, ENHANCE_ATTEMPTS_MAX) and budget_knob(shot) is not None)
    device.swipe((budget_knob(frame), 611), (1025, 611), 500)
    frame = wait_for(ENHANCE_SETTINGS, "未确认金额滑块已拉到最低。",
                     lambda shot: (budget_knob(shot) or 2000) <= 1053)
    minimum_amount = budget_amount(frame)
    ADD_ENHANCE_BUDGET.execute(device, (0, 0))
    wait_for(ENHANCE_SETTINGS, "点击 +100,000 后未确认金额更新。",
             lambda shot: np.count_nonzero(budget_amount(shot) != minimum_amount) >= 30)
    TOGGLE_AUTO_DISMANTLE.execute(device, (0, 0))
    wait_for(ENHANCE_SETTINGS, "未核对到自动分解、目标 +6 或低于 100,000 金币的预计费用。",
             lambda shot: matches(shot, ENHANCE_AUTO_ON) and matches(shot, ENHANCE_TARGET_SIX)
             and estimate_within_budget(shot) and enabled(shot, 1236, 970))
    ENHANCE_ONCE.execute(device, (0, 0))

    return finish_daily_dismantle(device, templates, timeout)


def finish_daily_dismantle(device, templates, timeout):
    result = equipment_waiter(device, templates, timeout)(
        ENHANCE_RESULT, "未确认恰好一件装备达到目标并已自动分解，请核对游戏结果。",
        lambda shot: matches_button(shot, templates, ENHANCE_RESULT_ONE),
    )
    print("已确认一件 R 装备强化并分解。", flush=True)
    save_frame(result, "daily_dismantle_result")
    CLOSE_ENHANCE_RESULT.execute(device, (0, 0))
    return equipment_waiter(device, templates, timeout)(EQUIPMENT, "关闭强化结果后未识别到装备列表。")


def login_to_home(device, templates, timeout, cold_start=False):
    return run_flow(device, templates, LOGIN_FLOW, timeout, cold_start)


def open_daily_collection(device, templates, timeout):
    return run_flow(device, templates, DAILY_FLOW, timeout)


def return_home_from_daily(device, templates, timeout):
    return run_flow(device, templates, RETURN_HOME_FLOW, timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("flows", nargs="+", choices=(*FLOWS, *FLOW_SEQUENCES), help="Runs flows in the listed order")
    parser.add_argument("--serial", help="Select an authorized ADB device")
    parser.add_argument("--cold-start", action="store_true", help="Restart BD2 before the login flow")
    parser.add_argument("--timeout", type=int, default=120, help="Maximum seconds per flow")
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be at least 1")
    if "all" in args.flows and args.flows != ["all"]:
        parser.error("Run all by itself or list individual flows")
    flow_names = [step for name in args.flows for step in FLOW_SEQUENCES.get(name, (name,))]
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
        save_frame(frame, name.replace("-", "_") if flow.final_tap or flow.return_step or flow.equipment_tasks
                   else flow.target)


if __name__ == "__main__":
    try:
        main()
    except WifiRequired as error:
        print(error, file=sys.stderr)
        sys.exit(WIFI_REQUIRED_EXIT)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"BD2 navigation failed: {error}")
