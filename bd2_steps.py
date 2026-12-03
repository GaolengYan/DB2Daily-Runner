"""Reusable screen actions and the flows that compose them."""

from dataclasses import dataclass


PURCHASE_ERROR = "purchase_error"
TITLE = "title"
FIELD = "mirror_wars"
HOME = "home"
DAILY = "daily_collection"


@dataclass(frozen=True)
class TapStep:
    screen: str
    label: str
    point: tuple[int, int]
    retry_after: float

    def execute(self, device, offset):
        point = (self.point[0] + offset[0], self.point[1] + offset[1])
        print(f"{self.label} at {point}.", flush=True)
        device.tap(point)


ACKNOWLEDGE_PURCHASE_ERROR = TapStep(
    PURCHASE_ERROR, "Dismiss the startup PurchasingUnavailable alert", (1200, 710), 5
)
START_GAME = TapStep(TITLE, "Touch to Start", (1845, 785), 30)
ENTER_HOME = TapStep(FIELD, "Open Home from Mirror Wars", (2219, 88), 7)
RETURN_HOME = TapStep(DAILY, "Return from Daily Collection to Home", (258, 76), 7)
ENTER_DAILY = TapStep(HOME, "Open Daily Collection from Home", (248, 385), 7)


@dataclass(frozen=True)
class Flow:
    target: str
    steps: tuple[TapStep, ...]
    launch_game: bool = False


LOGIN_FLOW = Flow(HOME, (ACKNOWLEDGE_PURCHASE_ERROR, START_GAME, ENTER_HOME, RETURN_HOME), launch_game=True)
DAILY_FLOW = Flow(DAILY, (ENTER_DAILY,))
RETURN_HOME_FLOW = Flow(HOME, (RETURN_HOME,))

FLOWS = {
    "login": LOGIN_FLOW,
    "daily": DAILY_FLOW,
    "return-home": RETURN_HOME_FLOW,
}
