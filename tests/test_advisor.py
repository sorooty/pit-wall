"""Background advice tests, the simulator is replaced by a fake and runs in a thread."""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest

from pit_wall.core.ingestion import DataError
from pit_wall.replay_app import advisor as ad
from pit_wall.replay_app.motion import Motion


@pytest.fixture
def advisor() -> ad.Advisor:
    return ad.Advisor(1, "Jeddah", pool=ThreadPoolExecutor(max_workers=1))


def _wait(ask: Callable[[], ad.Advice | None], lap: int) -> ad.Advice:
    # Here I ask again like the window does at every frame, 5 s at most
    for _ in range(500):
        answer = ask()
        if answer is not None and answer.lap == lap:
            return answer
        time.sleep(0.01)
    raise AssertionError("no answer")


def test_advice_is_computed_once_and_errors_become_messages(advisor: ad.Advisor, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake(session_key: int, circuit: str, lap: int, driver_number: int, safety_car: bool) -> pd.DataFrame:
        calls.append((driver_number, lap))
        if driver_number == 2:
            raise DataError("Wet tyres")
        if driver_number == 4:
            raise KeyError("bug")
        return pd.DataFrame({"strategy": ["HARD"]} if driver_number == 1 else {})

    monkeypatch.setattr(ad, "driver_strategies", fake)
    assert "after lap" in advisor.strategies(1, ad.FIRST_LAP - 1).message
    assert advisor.strategies(1, 10) is None
    assert _wait(lambda: advisor.strategies(1, 10), 10).plans == [{"strategy": "HARD"}]
    assert _wait(lambda: advisor.strategies(2, 10), 10).message == "Wet tyres"
    assert _wait(lambda: advisor.strategies(3, 10), 10).message == "Too late for another stop"
    assert "failed" in _wait(lambda: advisor.strategies(4, 10), 10).message
    advisor.strategies(1, 10)
    assert calls == [(1, 10), (2, 10), (3, 10), (4, 10)]


def test_old_answer_stays_while_computing_but_never_one_from_the_future(
    advisor: ad.Advisor, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ad, "driver_strategies", lambda *_, **__: pd.DataFrame({"strategy": ["HARD"]}))
    _wait(lambda: advisor.strategies(1, 10), 10)
    assert advisor.strategies(1, 11).lap == 10
    _wait(lambda: advisor.strategies(1, 11), 11)
    assert advisor.strategies(1, 9) is None
    assert advisor.strategies(1, 11 + ad.STALE_LAPS + 1) is None


def test_safety_car_gets_its_own_answer(advisor: ad.Advisor, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ad, "driver_strategies", lambda *_, safety_car: pd.DataFrame({"safety_car": [safety_car]}))
    _wait(lambda: advisor.strategies(1, 10), 10)
    # Here the calm answer stays until the new one is ready
    assert advisor.strategies(1, 10, safety_car=True).safety_car is False
    for _ in range(500):
        if advisor.strategies(1, 10, safety_car=True).safety_car:
            break
        time.sleep(0.01)
    assert advisor.strategies(1, 10, safety_car=True).plans == [{"safety_car": True}]
    # Then going back before the safety car gives the calm answer again
    assert advisor.strategies(1, 10).plans == [{"safety_car": False}]


def test_motion_glides_to_the_target_and_flashes_on_change() -> None:
    motion = Motion()
    assert motion.to("bar", 1.0) == 0
    motion.tick(0.1)
    assert 0 < motion.to("bar", 1.0) < 1
    for _ in range(100):
        motion.tick(0.1)
    assert motion.to("bar", 1.0) == 1
    assert motion.flash("call", "HARD") == 0
    assert motion.flash("call", "SOFT") == 1
    motion.tick(0.2)
    assert 0 < motion.flash("call", "SOFT") < 1
