"""Reusable screen actions and the flows that compose them."""

import time
from dataclasses import dataclass


PURCHASE_ERROR = "purchase_error"
RESOURCE_UPDATE = "resource_update"
TITLE = "title"
FIELD = "mirror_wars"
GROWTH_CHECK_IN = "growth_check_in"
ANNIVERSARY_CHECK_IN = "anniversary_check_in"
LOGIN_BONUS = "login_bonus"
HOME_NOTICES = "home_notices"
HOME = "home"
CABIN = "cabin"
GUILD = "guild"
GUILD_CHECK_IN = "guild_check_in"
DAILY = "daily_collection"
DAILY_PROGRESS = "daily_progress"
DAILY_REWARD = "daily_reward"
CRYSTAL_PANEL = "crystal_settings"
DAILY_PROCEED_BUTTON = "daily_proceed_button"


class WifiRequired(RuntimeError):
    """A resource update needs an active Wi-Fi connection."""


def await_frame(device, ready, message, timeout=10):
    deadline = time.monotonic() + timeout
    while True:
        frame = device.screenshot()
        if ready(frame):
            return frame
        if time.monotonic() >= deadline:
            raise RuntimeError(message)
        time.sleep(.3)


@dataclass(frozen=True)
class TapStep:
    screen: str
    label: str
    point: tuple[int, int]
    retry_after: float = 0
    max_attempts: int = 2
    extra_wait: float = 0

    def execute(self, device, offset):
        point = (self.point[0] + offset[0], self.point[1] + offset[1])
        print(f"{self.label} at {point}.", flush=True)
        device.tap(point)


class DownloadUpdateStep(TapStep):
    def execute(self, device, offset):
        if not device.uses_wifi():
            raise WifiRequired("检测到游戏资源更新。请连接 Wi-Fi 后重新运行登录。")
        print("已确认手机当前使用 Wi-Fi，开始下载游戏资源。", flush=True)
        super().execute(device, offset)


ACKNOWLEDGE_PURCHASE_ERROR = TapStep(
    PURCHASE_ERROR, "Dismiss the startup PurchasingUnavailable alert", (1200, 710), 5
)
DOWNLOAD_UPDATE = DownloadUpdateStep(RESOURCE_UPDATE, "点击资源更新的「下载」", (1327, 890), max_attempts=1, extra_wait=600)
START_GAME = TapStep(TITLE, "Touch to Start", (1845, 785), 30)
ENTER_HOME = TapStep(FIELD, "Open Home from Mirror Wars", (2219, 88), 7)
DISMISS_HOME_POPUPS = tuple(
    TapStep(screen, "点击弹窗外侧空白", (70, 590), retry_after=3)
    for screen in (GROWTH_CHECK_IN, ANNIVERSARY_CHECK_IN, LOGIN_BONUS, HOME_NOTICES)
)
RETURN_HOME = TapStep(DAILY, "Return from Daily Collection to Home", (258, 76), 7)
ENTER_DAILY = TapStep(HOME, "Open Daily Collection from Home", (248, 385), 7)
ENTER_CABIN = TapStep(HOME, "点击「我的小屋」", (248, 225), max_attempts=1)
RETURN_FROM_CABIN = TapStep(CABIN, "从我的小屋返回", (258, 76), max_attempts=1)
ENTER_GUILD = TapStep(HOME, "点击「公会」", (541, 225), max_attempts=1)
DISMISS_GUILD_CHECK_IN = TapStep(GUILD_CHECK_IN, "关闭公会签到提示", (258, 76), max_attempts=1)
RETURN_FROM_GUILD = TapStep(GUILD, "从公会返回", (258, 76), max_attempts=1)
DAILY_PROCEED = TapStep(DAILY, "点击「一键进行」", (1940, 1000))
DISMISS_DAILY_REWARD = TapStep(DAILY_REWARD, "点击奖励画面的外侧蒙版", (70, 850), max_attempts=1)


@dataclass(frozen=True)
class Flow:
    target: str
    steps: tuple[TapStep, ...]
    launch_game: bool = False
    final_tap: tuple[TapStep, str] | None = None
    return_step: TapStep | None = None


LOGIN_FLOW = Flow(
    HOME,
    (ACKNOWLEDGE_PURCHASE_ERROR, DOWNLOAD_UPDATE, START_GAME, ENTER_HOME, *DISMISS_HOME_POPUPS, RETURN_HOME),
    launch_game=True,
)
DAILY_FLOW = Flow(DAILY, (ENTER_DAILY,))
DAILY_PROCEED_FLOW = Flow(DAILY, (ENTER_DAILY,), final_tap=(DAILY_PROCEED, DAILY_PROCEED_BUTTON))
RETURN_HOME_FLOW = Flow(HOME, (RETURN_HOME,))
CABIN_FLOW = Flow(CABIN, (ENTER_CABIN,), return_step=RETURN_FROM_CABIN)
GUILD_FLOW = Flow(GUILD, (ENTER_GUILD, DISMISS_GUILD_CHECK_IN), return_step=RETURN_FROM_GUILD)

FLOWS = {
    "login": LOGIN_FLOW,
    "daily": DAILY_FLOW,
    "daily-proceed": DAILY_PROCEED_FLOW,
    "return-home": RETURN_HOME_FLOW,
    "cabin": CABIN_FLOW,
    "guild": GUILD_FLOW,
}
