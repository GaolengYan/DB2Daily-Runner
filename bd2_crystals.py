"""Select the crystal cave with the lowest visible inventory."""

import re
from dataclasses import dataclass

import cv2

from bd2_steps import await_frame
from bd2_sweeps import ASSETS, load_digit_templates, read_gray, recognize_digit


@dataclass(frozen=True)
class Cave:
    name: str
    stock_y: int


CAVES = (
    Cave("火之洞穴", 149), Cave("水之洞穴", 213), Cave("风之洞穴", 276),
    Cave("光明洞穴", 339), Cave("黑暗洞穴", 402),
)
CHOICE_WIDTH = 61
CHOICE_HEIGHT = 33
CONFIRM_BOUNDS = (1315, 940, 1420, 987)
CANCEL_BOUNDS = (980, 940, 1085, 987)


def read_stock(gray, y, digits):
    mask = cv2.inRange(gray[y - 20:y + 20, 2049:2205], 135, 255)
    _, _, components, _ = cv2.connectedComponentsWithStats(mask)
    text = []
    for x, top, width, height, area in sorted(components[1:], key=lambda bounds: bounds[0]):
        if area < 6:
            continue
        if top >= 24 and 3 <= width <= 8 and 4 <= height <= 10:
            text.append(",")
        elif height >= 18:
            text.append(recognize_digit(mask[top:top + height, x:x + width], digits))
        else:
            raise ValueError("库存数字格式未知。")
    number = "".join(text)
    if not re.fullmatch(r"(?:\d{1,3}(?:,\d{3})+|\d+)", number):
        raise ValueError("库存数量未完整显示。")
    return int(number.replace(",", ""))


def read_inventory(frame, digits):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    inventory = {}
    for cave in CAVES:
        try:
            inventory[cave] = read_stock(gray, cave.stock_y, digits)
        except ValueError as error:
            raise RuntimeError(f"无法确认{cave.name}对应的圣石库存。") from error
    return inventory


def match(gray, box, template):
    x1, y1, x2, y2 = box
    scores = cv2.matchTemplate(gray[y1:y2, x1:x2], template, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(scores)
    return score, (x1 + x, y1 + y)


def locate_choice(gray, template):
    score, (x, y) = match(gray, (708, 310, 792, 858), template)
    return (x - 33, y + 16) if score >= .90 else None


def select_lowest_crystal_cave(device, opener, is_panel, is_daily):
    atlas = read_gray(ASSETS / "crystal_choices.png")
    if atlas.shape != (len(CAVES) * CHOICE_HEIGHT, CHOICE_WIDTH):
        raise RuntimeError("圣石洞穴选项模板尺寸有误。")
    device.tap(opener)
    frame = await_frame(device, is_panel, "未打开圣石洞穴设置面板。")
    inventory = read_inventory(frame, load_digit_templates())
    cave = min(inventory, key=inventory.__getitem__)
    print("圣石库存 · " + "、".join(f"{item.name} {count:,}" for item, count in inventory.items()), flush=True)
    index = CAVES.index(cave)
    template = atlas[index * CHOICE_HEIGHT:(index + 1) * CHOICE_HEIGHT]

    def locate(frame):
        if is_panel(frame):
            return locate_choice(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), template)
        return None

    def selected(frame):
        point = locate(frame)
        if point is None:
            return False
        x, y = point
        return cv2.cvtColor(frame[y - 5:y + 6, x - 5:x + 6], cv2.COLOR_BGR2GRAY).mean() >= 150

    point = locate(frame)
    if point is None:
        top, bottom = (1090, 425), (1090, 810)
        start, end = (bottom, top) if cave == CAVES[-1] else (top, bottom)
        device.swipe(start, end, 420)
        frame = await_frame(device, locate, f"滚动后找不到{cave.name}。")
        point = locate(frame)
    changed = not selected(frame)
    if changed:
        device.tap(point)
        frame = await_frame(device, selected, f"未核对到{cave.name}已选中。")

    button_name = "确认" if changed else "取消"
    button = read_gray(ASSETS / ("crystal_confirm.png" if changed else "crystal_cancel.png"))
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    x1, y1, x2, y2 = CONFIRM_BOUNDS if changed else CANCEL_BOUNDS
    score, (x, y) = match(gray, (x1-8, y1-8, x2+8, y2+8), button)
    if score < .90:
        raise RuntimeError(f"未找到圣石洞穴设置面板的「{button_name}」按钮。")
    device.tap((x + (x2-x1)//2, y + (y2-y1)//2))

    def confirmed(frame):
        if not is_daily(frame):
            return False
        ox, oy = opener[0] - 493, opener[1] - 804
        score, _ = match(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (377+ox, 783+oy, 468+ox, 826+oy), template)
        return score >= .88

    frame = await_frame(device, confirmed, f"返回每日结算后未核对到{cave.name}。")
    if changed:
        print(f"圣石洞穴已确认选择{cave.name}（库存 {inventory[cave]:,}）。", flush=True)
    else:
        print(f"当前{cave.name}的库存已是最低（{inventory[cave]:,}），无需切换。", flush=True)
    return frame
