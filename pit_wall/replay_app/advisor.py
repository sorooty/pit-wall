"""Strategy advice computed in the background while the replay is paused, so the window never waits."""

from concurrent.futures import Future, ThreadPoolExecutor

from pit_wall.core.ingestion import DataError
from pit_wall.core.strategy import UNTESTED_CIRCUITS, driver_strategies

FIRST_LAP = 5  # laps a driver must complete before any advice


class Advisor:
    """Best strategies per driver and lap, one computation at a time, results are kept."""

    def __init__(self, session_key: int, circuit: str) -> None:
        self.session_key, self.circuit = session_key, circuit
        self.untested = circuit in UNTESTED_CIRCUITS
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._running: tuple[tuple[int, int], Future] | None = None
        self._done: dict[tuple[int, int], list[dict] | str] = {}

    def ask(self, driver_number: int, lap: int) -> list[dict] | str | None:
        """Strategies once lap is completed (rows of driver_strategies), a message if there are none, None while computing.

        Call it at every frame: nothing queues up, so dragging the timeline only computes where it stops.
        """
        if lap < FIRST_LAP:
            return f"Advice starts after lap {FIRST_LAP}"
        key = (driver_number, lap)
        # Here I collect the finished computation, then start the one asked now if the worker is free
        if self._running and self._running[1].done():
            self._done[self._running[0]] = self._running[1].result()
            self._running = None
        if key not in self._done and self._running is None:
            self._running = key, self._pool.submit(self._compute, *key)
        return self._done.get(key)

    def _compute(self, driver_number: int, lap: int) -> list[dict] | str:
        try:
            table = driver_strategies(self.session_key, self.circuit, lap, driver_number)
        except DataError as exc:
            return str(exc)
        return table.to_dict("records") or "Too late for another stop"

    def close(self) -> None:
        """Drop waiting work, the window is closing."""
        self._pool.shutdown(wait=False, cancel_futures=True)
