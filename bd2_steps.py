"""Reusable screen actions and the flows that compose them."""

import time
from dataclasses import dataclass


PURCHASE_ERROR = "purchase_error"
RESOURCE_UPDATE = "resource_update"
TITLE = "title"
FIELD = "mirror_wars"
STORY_FIELD = "story_field"
STORY_MOVEMENT = "story_movement"
RANK_PROMOTION = "rank_promotion"
RANK_DEMOTION = "rank_demotion"
SEASON_REWARD = "season_reward"
GROWTH_CHECK_IN = "growth_check_in"
ANNIVERSARY_CHECK_IN = "anniversary_check_in"
LOGIN_BONUS = "login_bonus"
HOME_NOTICES = "home_notices"
HOME = "home"
CABIN = "cabin"
GUILD = "guild"
GUILD_CHECK_IN = "guild_check_in"
MAIL = "mail"
MAIL_EMPTY = "mail_empty"
MAIL_CLAIM_BUTTON = "mail_claim_button"
PASS = "pass_screen"
PASS_TASK_ICON = "pass_task_icon"
PASS_CLAIM_BUTTON = "pass_claim_button"
DAILY = "daily_collection"
DAILY_PROGRESS = "daily_progress"
DAILY_REWARD = "daily_reward"
CRYSTAL_PANEL = "crystal_settings"
DAILY_PROCEED_BUTTON = "daily_proceed_button"
INVENTORY = "inventory"
EQUIPMENT = "equipment"
EQUIPMENT_FILTER = "equipment_filter"
REFINE_DETAIL = "refine_detail"
REFINE_PANEL = "refine_panel"
REFINE_FINISHED_PANEL = "refine_finished_panel"
REFINE_COMPLETED = "refine_completed"
FILTER_APPLIED = "filter_applied"
FIRST_UR = "first_ur"
REFINE_BUTTON = "refine_button"
ENHANCE_SELECT = "enhance_select"
ENHANCE_SETTINGS = "enhance_settings"
ENHANCE_RESULT = "enhance_result"
ENHANCE_ZERO = "enhance_zero"
ENHANCE_ONE = "enhance_one"
ENHANCE_TARGET_SIX = "enhance_target_six"
ENHANCE_ATTEMPTS_MAX = "enhance_attempts_max"
ENHANCE_BUDGET_KNOB = "enhance_budget_knob"
ENHANCE_AUTO_ON = "enhance_auto_on"
ENHANCE_RESULT_ONE = "enhance_result_one"
FIRST_R = "first_r"
FIRST_R_MARKED = "first_r_marked"
CHALLENGES = "challenges"
MIRROR_LOBBY = "mirror_lobby"
MIRROR_AUTO = "mirror_auto"
MIRROR_MULTIPLIER = "mirror_multiplier"
MIRROR_SUMMARY = "mirror_summary"
MIRROR_RESULT = "mirror_result"
MIRROR_FORTY = "mirror_forty"
MIRROR_ONCE = "mirror_once"
MIRROR_ENTRY = "mirror_entry"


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
ENTER_HOME_FROM_STORY = TapStep(STORY_FIELD, "从剧情地图点击小房子", ENTER_HOME.point, 7)
DISMISS_RANK_PROMOTION = TapStep(RANK_PROMOTION, "确认段位晋级提示", (1200, 968), 7)
DISMISS_RANK_DEMOTION = TapStep(RANK_DEMOTION, "确认段位变化提示", (1200, 968), 7)
DISMISS_SEASON_REWARD = TapStep(SEASON_REWARD, "关闭赛季奖励", (1900, 985), 7)
DISMISS_MIRROR_NOTICES = (DISMISS_RANK_PROMOTION, DISMISS_RANK_DEMOTION, DISMISS_SEASON_REWARD)
DISMISS_HOME_POPUPS = tuple(
    TapStep(screen, "点击弹窗外侧空白", (70, 590), retry_after=3, extra_wait=20)
    for screen in (GROWTH_CHECK_IN, ANNIVERSARY_CHECK_IN, LOGIN_BONUS, HOME_NOTICES)
)
RETURN_HOME = TapStep(DAILY, "Return from Daily Collection to Home", (258, 76), 7)
ENTER_DAILY = TapStep(HOME, "Open Daily Collection from Home", (248, 385), 7)
ENTER_CABIN = TapStep(HOME, "点击「我的小屋」", (248, 225), max_attempts=1)
RETURN_FROM_CABIN = TapStep(CABIN, "从我的小屋返回", (258, 76), max_attempts=1)
ENTER_GUILD = TapStep(HOME, "点击「公会」", (541, 225), max_attempts=1)
DISMISS_GUILD_CHECK_IN = TapStep(GUILD_CHECK_IN, "关闭公会签到提示", (258, 76), max_attempts=1)
RETURN_FROM_GUILD = TapStep(GUILD, "从公会返回", (258, 76), max_attempts=1)
ENTER_MAIL = TapStep(HOME, "打开邮件", (1930, 85), max_attempts=1)
CLAIM_MAIL = TapStep(MAIL, "点击邮件「全部领取」", (2045, 970), max_attempts=1)
RETURN_FROM_MAIL = TapStep(MAIL, "从邮箱返回主界面", (258, 76), max_attempts=1)
ENTER_PASS = TapStep(HOME, "打开通行证", (2010, 385), max_attempts=1)
RETURN_FROM_PASS = TapStep(PASS, "从通行证返回主界面", (258, 76), max_attempts=1)
DAILY_PROCEED = TapStep(DAILY, "点击「一键进行」", (1940, 1000))
DISMISS_DAILY_REWARD = TapStep(DAILY_REWARD, "点击奖励画面的外侧蒙版", (70, 850), max_attempts=1)
ENTER_INVENTORY = TapStep(HOME, "点击「背包」", (555, 935), max_attempts=1)
ENTER_EQUIPMENT = TapStep(INVENTORY, "切换到「装备」", (262, 375), max_attempts=1)
OPEN_EQUIPMENT_FILTER = TapStep(EQUIPMENT, "打开装备筛选", (2085, 150), max_attempts=1)
RESET_EQUIPMENT_FILTER = TapStep(EQUIPMENT_FILTER, "初始化装备筛选", (1343, 947))
REFINE_FILTER_OPTIONS = (
    TapStep(EQUIPMENT_FILTER, "筛选部位「武器」", (538, 299)),
    TapStep(EQUIPMENT_FILTER, "筛选分类「专用」", (583, 470)),
    TapStep(EQUIPMENT_FILTER, "筛选级别 UR", (1080, 644)),
    TapStep(EQUIPMENT_FILTER, "筛选稀有度三星", (1080, 817)),
    TapStep(EQUIPMENT_FILTER, "筛选强化阶段 +9", (1815, 285)),
)
SAVE_EQUIPMENT_FILTER = TapStep(EQUIPMENT_FILTER, "保存装备筛选", (1584, 946))
CONFIRM_EQUIPMENT_FILTER = TapStep(EQUIPMENT_FILTER, "确认装备筛选", (1824, 946))
OPEN_FIRST_EQUIPMENT = TapStep(EQUIPMENT, "打开筛选结果的第一件装备", (1167, 310))
OPEN_REFINE = TapStep(REFINE_DETAIL, "进入精炼面板", (1803, 833))
REFINE_ONCE = TapStep(REFINE_PANEL, "点击右下角「精炼」一次", (1915, 968))
EXIT_REFINE_PANEL = TapStep(REFINE_PANEL, "从精炼返回装备列表", (258, 76), max_attempts=1)
EXIT_EQUIPMENT = TapStep(EQUIPMENT, "从装备列表返回主界面", (258, 76), max_attempts=1)
FILTER_R = TapStep(EQUIPMENT_FILTER, "筛选级别 R", (731, 644))
TOGGLE_WORN_EQUIPMENT = TapStep(EQUIPMENT_FILTER, "取消「查看穿戴中的装备」", (1124, 907))
OPEN_ENHANCE = TapStep(EQUIPMENT, "点击「一键强化」", (1750, 968))
SELECT_FIRST_ENHANCE = TapStep(ENHANCE_SELECT, "只选中第一件 R 装备", (1167, 310))
OPEN_ENHANCE_SETTINGS = TapStep(ENHANCE_SELECT, "确认并打开强化设置", (2187, 968))
SET_ENHANCE_TARGET = TapStep(ENHANCE_SETTINGS, "设置单个目标强化值为 6", (1448, 315))
MAX_ENHANCE_ATTEMPTS = TapStep(ENHANCE_SETTINGS, "强化尝试次数设为 Max", (1640, 497))
ADD_ENHANCE_BUDGET = TapStep(ENHANCE_SETTINGS, "金额上限增加 100,000", (1640, 681))
TOGGLE_AUTO_DISMANTLE = TapStep(ENHANCE_SETTINGS, "切换自动分解", (1705, 789))
ENHANCE_ONCE = TapStep(ENHANCE_SETTINGS, "提交一次强化并自动分解", (1328, 973))
CLOSE_ENHANCE_RESULT = TapStep(ENHANCE_RESULT, "确认强化与分解结果", (1200, 931), max_attempts=1)
OPEN_CHALLENGES = TapStep(DAILY, "打开挑战玩法", (263, 375), retry_after=3)
GO_MIRROR_FIELD = TapStep(CHALLENGES, "前往镜中之战", (2080, 232), max_attempts=1)
OPEN_MIRROR_AUTO = TapStep(MIRROR_LOBBY, "打开自动战斗", (1800, 910), max_attempts=1)
OPEN_MULTIPLIER = TapStep(MIRROR_AUTO, "设置鲜血鸡尾酒消耗量", (1725, 245), max_attempts=1)
MAX_MULTIPLIER = TapStep(MIRROR_MULTIPLIER, "选择 40 倍", (1540, 535), max_attempts=1)
CONFIRM_MULTIPLIER = TapStep(MIRROR_MULTIPLIER, "确认消耗倍数", (1320, 865), max_attempts=1)
MIN_MIRROR_BATTLES = TapStep(MIRROR_AUTO, "设置自动战斗一次", (800, 704), max_attempts=1)
START_MIRROR_BATTLE = TapStep(MIRROR_AUTO, "开始一次 40 倍镜中之战", (1320, 965), max_attempts=1)
CLOSE_MIRROR_SUMMARY = TapStep(MIRROR_SUMMARY, "关闭战斗结果汇总", (1545, 188), max_attempts=1)
LEAVE_MIRROR_RESULT = TapStep(MIRROR_RESULT, "离开战斗结果", (2100, 975), max_attempts=1)


@dataclass(frozen=True)
class Flow:
    target: str
    steps: tuple[TapStep, ...]
    launch_game: bool = False
    final_tap: tuple[TapStep, str] | None = None
    return_step: TapStep | None = None
    equipment_tasks: tuple[str, ...] = ()


LOGIN_FLOW = Flow(
    HOME,
    (ACKNOWLEDGE_PURCHASE_ERROR, DOWNLOAD_UPDATE, START_GAME, *DISMISS_MIRROR_NOTICES,
     ENTER_HOME, ENTER_HOME_FROM_STORY, *DISMISS_HOME_POPUPS, RETURN_HOME),
    launch_game=True,
)
DAILY_FLOW = Flow(DAILY, (ENTER_DAILY,))
DAILY_PROCEED_FLOW = Flow(DAILY, (ENTER_DAILY,), final_tap=(DAILY_PROCEED, DAILY_PROCEED_BUTTON))
RETURN_HOME_FLOW = Flow(HOME, (RETURN_HOME,))
CABIN_FLOW = Flow(CABIN, (ENTER_CABIN,), return_step=RETURN_FROM_CABIN)
GUILD_FLOW = Flow(GUILD, (ENTER_GUILD, DISMISS_GUILD_CHECK_IN), return_step=RETURN_FROM_GUILD)
MAIL_FLOW = Flow(MAIL, (ENTER_MAIL,))
PASS_FLOW = Flow(PASS, (ENTER_PASS,))
MIRROR_FLOW = Flow(CHALLENGES, (ENTER_DAILY, OPEN_CHALLENGES))
EQUIPMENT_STEPS = (ENTER_INVENTORY, ENTER_EQUIPMENT, OPEN_EQUIPMENT_FILTER)
REFINE_FLOW = Flow(EQUIPMENT_FILTER, EQUIPMENT_STEPS, equipment_tasks=("refine",))
DISMANTLE_FLOW = Flow(EQUIPMENT_FILTER, EQUIPMENT_STEPS, equipment_tasks=("dismantle",))
DAILY_EQUIPMENT_FLOW = Flow(EQUIPMENT_FILTER, EQUIPMENT_STEPS, equipment_tasks=("refine", "dismantle"))

FLOWS = {
    "login": LOGIN_FLOW,
    "daily": DAILY_FLOW,
    "daily-proceed": DAILY_PROCEED_FLOW,
    "return-home": RETURN_HOME_FLOW,
    "cabin": CABIN_FLOW,
    "guild": GUILD_FLOW,
    "mail": MAIL_FLOW,
    "pass": PASS_FLOW,
    "mirror": MIRROR_FLOW,
    "daily-refine": REFINE_FLOW,
    "daily-dismantle": DISMANTLE_FLOW,
    "daily-equipment": DAILY_EQUIPMENT_FLOW,
}

FLOW_SEQUENCES = {
    "all": ("login", "daily"),
    "daily-routine": (
        "login", "cabin", "guild", "daily-equipment", "mirror", "daily-proceed", "pass", "mail",
    ),
}
