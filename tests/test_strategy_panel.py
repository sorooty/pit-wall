"""Strategy panel logic tests, nothing is drawn."""

import numpy as np

from pit_wall.replay_app import theme as t
from pit_wall.replay_app.scene import Scene
from pit_wall.replay_app.strategy_panel import stop_call


def _scene(laps: list[float], status: list[str]) -> Scene:
    # Here I skip the constructor, one frame with laps and status is enough
    scene = Scene.__new__(Scene)
    scene.numbers = list(range(1, len(laps) + 1))
    scene.num = {"lap": np.array([laps], dtype=float)}
    scene.txt = {"status": np.array([status], dtype=object)}
    return scene


def test_completed_lap_waits_for_every_racing_car() -> None:
    # The leader is on lap 21, car 2 still has to finish lap 20: only lap 19 is known for everybody
    assert _scene([21, 20, 21], ["RUN", "RUN", "PIT"]).completed_lap(0) == (19, (1, 2, 3))


def test_completed_lap_leaves_out_retired_and_very_late_cars() -> None:
    assert _scene([21, 5, 12, np.nan], ["RUN", "OUT", "RUN", "RUN"]).completed_lap(0) == (20, (1,))


def test_safety_car_counts_only_on_the_lap_it_comes_out() -> None:
    scene = _scene([9, 9], ["RUN", "RUN"])
    # Here 60 frames a lap: the safety car comes out at frame 70, on lap 9. Car 2 ends this lap 5 s later
    scene.num["lap"] = np.column_stack([8 + np.arange(240) // 60, np.where(np.arange(240) < 90, 9, 10)]).astype(float)
    scene.track_status = np.where(np.arange(240) >= 70, "SC", "GREEN").astype(object)
    scene.status_runs = [(0, 70, "GREEN"), (70, 240, "SC")]
    assert [scene.safety_car_just_out(frame, 0) for frame in (69, 71, 119, 121)] == [False, True, True, False]
    # It had less than 10 s to react, so its next lap still counts
    assert scene.safety_car_just_out(200, 1)


def test_no_forecast_once_the_flag_is_out() -> None:
    assert _scene([50, 50], ["FIN", "RUN"]).completed_lap(0) == (0, ())


def test_stop_call_tells_when_to_stop() -> None:
    plan = {"stops": 1, "stop_1": 30, "window_start": 27, "window_end": 33}
    assert stop_call(plan, 20) == ("PIT LAP 30", "Window lap 27 to 33", t.TEXT)
    assert stop_call(plan, 28)[2] == t.FAIR
    assert stop_call(plan, 30)[0] == "PIT NOW"
    assert stop_call({"stops": 0}, 40)[0] == "NO STOP"


def test_chance_colour_follows_the_number_shown() -> None:
    assert [t.chance_colour(p) for p in (0.9, 0.148, 0.02, 0.004)] == [t.GOOD, t.FAIR, t.BAD, t.DIM]
