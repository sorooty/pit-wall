"""Background strategy advice tests, the simulator is replaced by a fake."""

import time
from collections.abc import Callable

import pandas as pd
import pytest

from pit_wall.core.ingestion import DataError
from pit_wall.replay_app import advisor as ad


def _wait(ask: Callable[[], list[dict] | str | None]) -> list[dict] | str:
    # Here I ask again like the window does at every frame, 5 s at most
    for _ in range(500):
        answer = ask()
        if answer is not None:
            return answer
        time.sleep(0.01)
    raise AssertionError("no answer")


def test_advice_is_computed_once_and_errors_become_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def fake(session_key: int, circuit: str, lap: int, driver_number: int) -> pd.DataFrame:
        calls.append((driver_number, lap))
        if driver_number == 2:
            raise DataError("Wet tyres")
        return pd.DataFrame({"strategy": ["HARD"]} if driver_number == 1 else {})

    monkeypatch.setattr(ad, "driver_strategies", fake)
    advisor = ad.Advisor(1, "Jeddah")
    assert "after lap" in advisor.ask(1, ad.FIRST_LAP - 1)
    assert advisor.ask(1, 10) is None
    assert _wait(lambda: advisor.ask(1, 10)) == [{"strategy": "HARD"}]
    assert _wait(lambda: advisor.ask(2, 10)) == "Wet tyres"
    assert _wait(lambda: advisor.ask(3, 10)) == "Too late for another stop"
    advisor.ask(1, 10)
    assert calls == [(1, 10), (2, 10), (3, 10)]
    advisor.close()
