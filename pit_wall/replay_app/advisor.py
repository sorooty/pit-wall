"""Strategy advice and finish chances computed in another process, so the replay never waits."""

import traceback
from collections.abc import Callable
from concurrent.futures import Executor, Future, ProcessPoolExecutor
from dataclasses import dataclass, field

from pit_wall.core.ingestion import DataError
from pit_wall.core.strategy import UNTESTED_CIRCUITS, driver_strategies, field_forecast

AnswerKey = tuple[int, bool]  # lap completed, and whether a safety car has just come out

FIRST_LAP = 5  # laps a driver must complete before any advice
STALE_LAPS = 3  # an answer stays on screen this many laps while the next one is computed


@dataclass(frozen=True)
class Advice:
    """Answer computed once lap is completed, message tells why there is none."""

    lap: int
    plans: list[dict] = field(default_factory=list)  # rows of driver_strategies, favourite first
    chances: dict[int, dict] = field(default_factory=dict)  # rows of field_forecast by driver number
    message: str = ""
    safety_car: bool = False  # the plans count on a cheaper stop, a safety car has just come out


def _strategies(session_key: int, circuit: str, lap: int, safety_car: bool, driver_number: int) -> Advice:
    try:
        plans = driver_strategies(session_key, circuit, lap, driver_number, safety_car=safety_car).to_dict("records")
    except DataError as exc:
        return Advice(lap, message=str(exc))
    return Advice(lap, plans, message="" if plans else "Too late for another stop", safety_car=safety_car)


def _forecast(session_key: int, circuit: str, lap: int, _: bool, drivers: tuple[int, ...]) -> Advice:
    # Here the safety car is left out on purpose: in the development races it made the chances worse
    try:
        table = field_forecast(session_key, circuit, lap, drivers=drivers)
    except DataError as exc:
        return Advice(lap, message=str(exc))
    return Advice(lap, chances=table.set_index("driver_number").to_dict("index"))


class Advisor:
    """Answers per lap, one computation at a time, results are kept."""

    def __init__(self, session_key: int, circuit: str, pool: Executor | None = None) -> None:
        self.session_key, self.circuit = session_key, circuit
        self.untested = circuit in UNTESTED_CIRCUITS
        # Here I use a process and not a thread: a busy thread would make the replay stutter
        self._pool = pool or ProcessPoolExecutor(max_workers=1)
        self._running: tuple[str, AnswerKey, Future] | None = None
        self._done: dict[str, dict[AnswerKey, Advice]] = {}

    def strategies(self, driver_number: int, lap: int, safety_car: bool = False) -> Advice | None:
        """Best strategies of a driver after a lap, the last known answer while a new one is computed, None at first.

        safety_car is True when one came out on the lap being driven.
        """
        if lap < FIRST_LAP:
            return Advice(lap, message=f"First advice after lap {FIRST_LAP}")
        return self._ask(f"car {driver_number}", (lap, safety_car), _strategies, driver_number)

    def forecast(self, lap: int, drivers: tuple[int, ...]) -> Advice | None:
        """Finish chances after a lap of the drivers who completed it, same rules as strategies."""
        return None if lap < FIRST_LAP else self._ask("field", (lap, False), _forecast, drivers)

    def _ask(self, question: str, key: AnswerKey, compute: Callable[..., Advice], *args) -> Advice | None:
        # Here I collect the finished computation, then start this one if the worker is free. The window asks at every
        # frame and nothing queues up, so dragging the timeline only computes where it stops
        if self._running and self._running[2].done():
            self._collect()
        answers = self._done.setdefault(question, {})
        if key not in answers and self._running is None:
            self._running = question, key, self._pool.submit(compute, self.session_key, self.circuit, *key, *args)
        if key in answers:
            return answers[key]
        # Then the last known answer stays on screen, never one that already knows about a safety car still to come
        known = [done for done in answers if key[0] - STALE_LAPS <= done[0] <= key[0] and (done[0] < key[0] or not done[1])]
        return answers[max(known)] if known else None

    def _collect(self) -> None:
        question, key, future = self._running
        self._running = None
        try:
            answer = future.result()
        except Exception:
            # The replay goes on without advice, the reason is printed in the terminal
            traceback.print_exc()
            answer = Advice(key[0], message="Computation failed, see the terminal")
        self._done[question][key] = answer

    def close(self) -> None:
        """Drop waiting work, the window is closing."""
        self._pool.shutdown(wait=False, cancel_futures=True)
