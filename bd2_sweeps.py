"""Local sweep settings and verified adjustments on the Daily Collection screen."""

import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


ROOT = Path(__file__).resolve().parent
SETTINGS_PATH = ROOT / "sweep-settings.local.json"
ASSETS = ROOT / "assets" / "navigation"
RICE_LIMIT = 30
TORCH_LIMIT = 10
RESOURCE_PER_SWEEP = 6
ROW_MARGIN = 12
GLYPH_SIZE = (24, 32)


@dataclass(frozen=True)
class Dungeon:
    key: str
    label: str
    y: int
    limit: int


DUNGEONS = (
    Dungeon("hunting", "狩猎场", 199, RICE_LIMIT),
    Dungeon("goblin", "哥布林遗迹", 380, RICE_LIMIT),
    Dungeon("slime", "史莱姆王国", 560, RICE_LIMIT),
    Dungeon("crystal", "圣石洞穴", 741, TORCH_LIMIT),
)


def validate_settings(settings):
    if not isinstance(settings, dict) or settings.keys() != {row.key for row in DUNGEONS}:
        raise ValueError("请设置四个副本各自的扫荡次数。")
    for row in DUNGEONS:
        value = settings[row.key]
        if type(value) is not int or not 0 <= value <= row.limit:
            raise ValueError(f"{row.label}的扫荡次数需为 0–{row.limit} 的整数。")
    if sum(settings[row.key] for row in DUNGEONS[:3]) > RICE_LIMIT:
        raise ValueError("狩猎场、哥布林遗迹和史莱姆王国合计最多扫荡 30 次。")
    return settings


def load_settings():
    try:
        return validate_settings(json.loads(SETTINGS_PATH.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return None


def save_settings(settings):
    settings = validate_settings(settings)
    with tempfile.NamedTemporaryFile(dir=SETTINGS_PATH.parent, prefix=".sweep-settings-", suffix=".tmp",
                                     mode="w", encoding="utf-8", delete=False) as temp:
        path = Path(temp.name)
    try:
        path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
        os.replace(path, SETTINGS_PATH)
    finally:
        path.unlink(missing_ok=True)
    return settings


def row_bounds(row):
    return 445, row.y - 23, 646, row.y + 26


def read_gray(path):
    image = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise RuntimeError(f"无法加载扫荡识别模板：{path.name}。")
    return image


def load_sweep_templates():
    row_images = {row.key: read_gray(ASSETS / f"sweep_row_{row.key}.png") for row in DUNGEONS}
    return row_images, load_digit_templates()


def load_digit_templates():
    atlas = read_gray(ASSETS / "sweep_digits.png")
    width, height = GLYPH_SIZE
    if atlas.shape != (height, width * 11):
        raise RuntimeError("扫荡次数数字模板尺寸有误。")
    return [glyph > 0 for glyph in np.split(atlas, 11, axis=1)]


def count_mask(gray, dx, y):
    roi = gray[y - 21:y + 22, 1725 + dx:1850 + dx]
    return cv2.threshold(roi, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]


def split_glyphs(mask):
    columns = (mask > 0).sum(axis=0) >= 2
    edges = np.flatnonzero(np.diff(np.r_[False, columns, False]))
    return [mask[:, start:end] for start, end in zip(edges[::2], edges[1::2]) if end - start >= 3]


def normalize_glyph(glyph):
    rows = np.flatnonzero((glyph > 0).sum(axis=1) >= 2)
    if len(rows) < 10:
        raise ValueError("数字高度有误。")
    return cv2.resize(glyph[rows[0]:rows[-1] + 1], GLYPH_SIZE, interpolation=cv2.INTER_NEAREST) > 0


def similarity(first, second):
    return np.count_nonzero(first & second) / np.count_nonzero(first | second)


def recognize_digit(symbol, glyphs):
    binary = normalize_glyph(symbol)
    scores = [similarity(binary, glyph) for glyph in glyphs[:10]]
    best, next_best = sorted(range(10), key=scores.__getitem__, reverse=True)[:2]
    if scores[best] < .77 or scores[best] - scores[next_best] < .035:
        raise ValueError("数字匹配置信度不足。")
    return str(best)


def read_count(mask, glyphs):
    symbols = split_glyphs(mask)
    if len(symbols) not in (2, 3) or similarity(normalize_glyph(symbols[-1]), glyphs[10]) < .77:
        raise ValueError("未识别到完整的「次数」文字。")
    return int("".join(recognize_digit(symbol, glyphs) for symbol in symbols[:-1]))


@dataclass(frozen=True)
class SweepRow:
    count: int
    minus: tuple[int, int]
    plus: tuple[int, int]


def read_rows(frame, templates, is_daily):
    if not is_daily(frame):
        raise ValueError("当前画面不在每日结算页。")
    row_images, glyphs = templates
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    rows = {}
    for dungeon in DUNGEONS:
        x1, y1, x2, y2 = row_bounds(dungeon)
        region = gray[y1 - ROW_MARGIN:y2 + ROW_MARGIN, x1 - ROW_MARGIN:x2 + ROW_MARGIN]
        scores = cv2.matchTemplate(region, row_images[dungeon.key], cv2.TM_CCOEFF_NORMED)
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score < .88:
            raise ValueError(f"找不到{dungeon.label}这一行，请确认列表停在顶部。")
        dx, y = x - ROW_MARGIN, dungeon.y + y - ROW_MARGIN
        try:
            count = read_count(count_mask(gray, dx, y), glyphs)
        except ValueError as error:
            raise ValueError(f"无法读取{dungeon.label}的扫荡次数。") from error
        if not 0 <= count <= dungeon.limit:
            raise ValueError(f"{dungeon.label}的画面次数异常：{count}。")
        rows[dungeon.key] = SweepRow(count, (1527 + dx, y), (2042 + dx, y))
    return rows


def wait_for_count(device, templates, is_daily, current, expected, label):
    deadline = time.monotonic() + 3
    while True:
        frame = device.screenshot()
        unchanged = False
        try:
            rows = read_rows(frame, templates, is_daily)
        except ValueError:
            pass
        else:
            observed = {name: row.count for name, row in rows.items()}
            if observed == expected:
                return frame, rows, False
            unchanged = observed == current
            if not unchanged:
                raise RuntimeError(f"点击后{label}的次数未按预期变化，已停止调整。")
        if time.monotonic() >= deadline:
            return frame, None, unchanged
        time.sleep(.15)


def wait_for_sweep_rows(device, frame, templates, is_daily, timeout):
    try:
        return frame, read_rows(frame, templates, is_daily)
    except ValueError:
        print("等待每日结算的四个副本及次数显示。", flush=True)

    deadline = time.monotonic() + timeout
    while True:
        time.sleep(.3)
        frame = device.screenshot()
        try:
            return frame, read_rows(frame, templates, is_daily)
        except ValueError as error:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"等待每日结算副本列表超时：{error}") from error


def sweep_adjustment(dungeon, row, target, direction, current):
    x, y = row.plus
    if direction < 0 and target == 0:
        return (x - 470, y + 70), 0, "MIN"

    remaining = dungeon.limit
    if dungeon.key != "crystal":
        remaining -= sum(current[other.key] for other in DUNGEONS[:3] if other.key != dungeon.key)
    if direction > 0 and target == remaining:
        return (x - 43, y + 70), target, "MAX"

    return (row.plus if direction == 1 else row.minus), row.count + direction, None


def apply_sweep_settings(device, frame, settings, is_daily, *, ready_timeout=120):
    settings = validate_settings(settings)
    templates = load_sweep_templates()
    frame, rows = wait_for_sweep_rows(device, frame, templates, is_daily, ready_timeout)
    current = {key: row.count for key, row in rows.items()}
    for dungeon in DUNGEONS:
        key = dungeon.key
        print(f"{dungeon.label}：当前 {current[key]} 次，目标 {settings[key]} 次。", flush=True)

    for direction in (-1, 1):
        for dungeon in DUNGEONS:
            key = dungeon.key
            while direction * (settings[key] - current[key]) > 0:
                control, target, shortcut = sweep_adjustment(dungeon, rows[key], settings[key], direction, current)
                expected = {**current, key: target}
                if shortcut:
                    print(f"{dungeon.label}：使用 {shortcut} 调到 {target} 次。", flush=True)
                device.tap(control)
                frame, checked_rows, unchanged = wait_for_count(device, templates, is_daily, current, expected, dungeon.label)
                if unchanged:
                    print(f"{dungeon.label}的次数未变化，重试一次。", flush=True)
                    device.tap(control)
                    frame, checked_rows, _ = wait_for_count(device, templates, is_daily, current, expected, dungeon.label)
                if checked_rows is None:
                    raise RuntimeError(f"未能核对{dungeon.label}达到 {expected[key]} 次。请检查资源余额和游戏画面。")
                rows, current = checked_rows, expected
                print(f"{dungeon.label}：已核对 {current[key]} 次。", flush=True)
    print("已核对四个副本的扫荡次数。", flush=True)
    return frame
