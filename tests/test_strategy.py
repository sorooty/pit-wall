"""Strategy simulator tests on synthetic data, no network."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from pit_wall.core import race_state as rs
from pit_wall.core import strategy as st
from pit_wall.core.ingestion import UTC_DATE, DataError

T0 = pd.Timestamp("2024-03-02 15:00:00", tz="UTC")
N_LAPS = 20


def _model(**changes) -> st.Model:
    # Here nothing is random: no safety car, no retirement, no noise, so every result can be computed by hand
    same = dict.fromkeys(rs.TYRES, 0.0)
    values = dict(
        slopes={"SOFT": 0.3, "MEDIUM": 0.2, "HARD": 0.1}, corrections={}, slope_sd=0.0, stay=same, fresh=same, gap_sd=same,
        use={"average": dict.fromkeys(rs.TYRES, 0.33)}, pit={}, pit_default=20.0, pit_noise=np.zeros(1),
        pit_factor=np.array([1.0, 0.5, 0.5]), start_rate={"average": {"SC": 0.0, "VSC": 0.0}},
        durations={"SC": np.array([3]), "VSC": np.array([2])}, slow=np.array([1.0, 1.5, 1.2]),
        max_stint=dict.fromkeys(rs.TYRES, 0.9), level_sd=0.0, lap_sd=0.0, pass_rate={}, pass_default=1.0, retire_rate=1e-12,
    )
    return st.Model(**{**values, **changes})


def _car(**changes) -> SimpleNamespace:
    return SimpleNamespace(**{
        "lap": 10, "race_length": 40, "compound": "MEDIUM", "tyre_age": 9, "used": frozenset({"MEDIUM"}), **changes,
    })


def _field(levels: list[float], gaps: list[float]) -> pd.DataFrame:
    return pd.DataFrame({
        "lap": 10, "race_length": 40, "compound": "HARD", "tyre_age": 2, "used": [frozenset({"MEDIUM", "HARD"})] * len(levels),
        "level_any": levels, "line_time": T0 + pd.to_timedelta(gaps, unit="s"),
    })


@pytest.fixture
def race(monkeypatch: pytest.MonkeyPatch) -> dict[str, pd.DataFrame]:
    """Two cars 5 s apart over 20 laps, they swap mediums for hards at the end of lap 12."""
    laps = pd.concat([
        pd.DataFrame({
            "driver_number": car, "lap_number": range(1, N_LAPS + 1),
            "date_start": pd.Series(T0 + pd.to_timedelta(np.arange(N_LAPS) * 90.0 + 5 * (car - 1), unit="s")).astype(UTC_DATE),
            "lap_duration": 90.0,
        }) for car in (1, 2)
    ], ignore_index=True)
    stints = pd.DataFrame([
        (car, number, start, end, tyre, 0) for car in (1, 2) for number, start, end, tyre in ((1, 1, 12, "MEDIUM"), (2, 13, 20, "HARD"))
    ], columns=["driver_number", "stint_number", "lap_start", "lap_end", "compound", "tyre_age_at_start"])
    data = {
        "get_laps": laps, "get_stints": stints,
        "get_weather": pd.DataFrame({"date": pd.Series([T0]).astype(UTC_DATE), "rainfall": [0]}),
        "get_race_control": pd.DataFrame({"date": pd.Series([], dtype=UTC_DATE), "flag": [], "scope": [], "message": []}),
        "get_drivers": pd.DataFrame({"driver_number": [1, 2], "name_acronym": ["AAA", "BBB"]}),
    }
    for name in data:
        monkeypatch.setattr(rs, name, lambda _, name=name: data[name].copy())
    return data


def test_state_removes_fuel_and_wear(race: dict[str, pd.DataFrame]) -> None:
    state = rs.race_state(1, 10, {"SOFT": 0.0, "MEDIUM": 0.2, "HARD": 0.0})
    assert state["name_acronym"].tolist() == ["AAA", "BBB"]
    assert state["tyre_age"].tolist() == [9, 9]
    assert state["n_clean"].tolist() == [9, 9]
    # Here the last 5 laps are 6 to 10, so mean lap 8 and mean tyre age 7
    fuel = rs.FUEL_S * (1 - 7.5 / N_LAPS)
    assert state["level"].tolist() == pytest.approx([90 - fuel - 0.2 * 7] * 2)


def test_state_ignores_the_future(race: dict[str, pd.DataFrame]) -> None:
    before = rs.race_state(1, 10, dict.fromkeys(rs.TYRES, 0.1))
    # Here I rewrite everything after the pause: times, tyres, rain
    laps, stints = race["get_laps"], race["get_stints"]
    laps.loc[laps["lap_number"] > 10, "lap_duration"] = 300.0
    stints.loc[stints["stint_number"] == 2, "compound"] = "SOFT"
    late = pd.DataFrame({"date": pd.Series([T0 + pd.Timedelta(minutes=25)]).astype(UTC_DATE), "rainfall": [1]})
    race["get_weather"] = pd.concat([race["get_weather"], late], ignore_index=True)
    pd.testing.assert_frame_equal(before, rs.race_state(1, 10, dict.fromkeys(rs.TYRES, 0.1)))


def test_wet_tyres_and_bad_laps_are_refused(race: dict[str, pd.DataFrame]) -> None:
    with pytest.raises(DataError, match="outside the race"):
        rs.known_laps(1, N_LAPS)
    laps = race["get_laps"]
    race["get_laps"] = laps[laps["lap_number"] > 12]
    with pytest.raises(DataError, match="No data for lap 10"):
        rs.known_laps(1, 10)
    race["get_laps"] = laps
    race["get_stints"].loc[0, "compound"] = "INTERMEDIATE"
    with pytest.raises(DataError, match="Wet tyres"):
        rs.race_state(1, 10, dict.fromkeys(rs.TYRES, 0.1))


def test_plans_respect_the_rules() -> None:
    model = _model(use={"average": {"SOFT": 0.05, "MEDIUM": 0.4, "HARD": 0.55}})
    plans = st.list_plans(_car(), model, "unknown")
    used = [{"MEDIUM", a, b} - {""} for a, b in zip(plans["c1"], plans["c2"])]
    assert min(len(tyres) for tyres in used) == 2
    assert "SOFT" not in set(plans["c1"]) | set(plans["c2"])
    two = plans[plans["stops"] == 2]
    assert (two["s2"] - two["s1"]).min() >= st.MIN_STINT
    assert plans["s1"].min() == 11


def test_plan_cost_matches_a_lap_by_lap_count() -> None:
    model, car = _model(stay={"SOFT": 0.0, "MEDIUM": 0.5, "HARD": 0.0}, fresh={"SOFT": 0.0, "MEDIUM": 0.0, "HARD": 0.7}), _car()
    plans = pd.DataFrame([(1, 18, 40, "HARD", "")], columns=["stops", "s1", "s2", "c1", "c2"])
    rng = np.random.default_rng(0)
    cost = st._plan_costs(car, plans, model, st._draw_day(model, "x", 3, rng), np.zeros((3, 42), dtype=np.int8))
    # Laps 11 to 18 on mediums aged 10 to 17, then 22 laps on new hards
    expected = sum(0.5 + 0.2 * age for age in range(10, 18)) + 20 + sum(0.7 + 0.1 * age for age in range(22))
    assert cost[0] == pytest.approx([expected] * 3)


def test_safety_car_brings_a_close_stop_forward_only() -> None:
    status = np.zeros((1, 42), dtype=np.int8)
    status[0, 15:18] = st.SC
    plans = pd.DataFrame({"s1": [20, 30, 40], "s2": [40, 40, 40]})
    s1, _ = st._stop_laps(plans, status, now=10, end=40)
    assert s1[:, 0].tolist() == [15, 30, 40]


def test_strategies_are_ranked_from_the_favourite() -> None:
    # Here a stop costs 60 s, so one stop on hards beats two
    table = st.car_strategies(_car(), _model(pit_default=60.0), "x", n=50)
    assert table["strategy"].iloc[0] == "MEDIUM > HARD"
    assert table["median_gap"].iloc[0] == 0 and table["median_gap"].is_monotonic_increasing
    assert table["p_best"].iloc[0] == 1
    assert table["window_start"].iloc[0] <= table["stop_1"].iloc[0] <= table["window_end"].iloc[0]


def test_driver_and_field_entry_points(race: dict[str, pd.DataFrame], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(st, "load_model", _model)
    table = st.driver_strategies(1, "x", 10, 1, n=20)
    assert table["strategy"].str.startswith("MEDIUM > ").all()
    field = st.field_forecast(1, "x", 10, n=20)
    assert field["position"].tolist() == [1, 2]
    assert field["win"].sum() == pytest.approx(1)
    with pytest.raises(DataError, match="not running"):
        st.driver_strategies(1, "x", 10, 99)


def test_car_that_just_stopped_plans_from_its_new_tyres(race: dict[str, pd.DataFrame], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(st, "load_model", _model)
    # Here both cars swap mediums for hards as lap 12 ends
    state = rs.race_state(1, 12, dict.fromkeys(rs.TYRES, 0.1))
    assert state["compound"].tolist() == ["MEDIUM"] * 2 and state["new_compound"].tolist() == ["HARD"] * 2
    table = st.driver_strategies(1, "x", 12, 1, n=20)
    assert table["strategy"].str.startswith("HARD").all()
    assert table["stops"].iloc[0] == 0


def test_worn_tyres_can_reach_the_flag_when_a_stop_costs_more() -> None:
    used = frozenset({"MEDIUM", "HARD"})
    close = st.car_strategies(_car(lap=33, compound="HARD", tyre_age=36, used=used), _model(pit_default=30.0), "x", n=10)
    far = st.list_plans(_car(lap=20, compound="HARD", tyre_age=36, used=used), _model(), "x")
    assert close["stops"].iloc[0] == 0
    assert far["stops"].min() == 1


def test_safety_car_makes_an_early_stop_worth_it() -> None:
    model = _model(pit_default=60.0)
    calm = st.car_strategies(_car(), model, "x", n=10)
    out = st.car_strategies(_car(), model, "x", n=10, safety_car=True)
    assert calm["stop_1"].iloc[0] > 11
    assert out["stop_1"].iloc[0] == 11


def test_no_legal_plan_left_gives_an_empty_table() -> None:
    assert st.car_strategies(_car(lap=38, tyre_age=37), _model(), "x", n=10).empty


def test_bunch_up_closes_gaps_and_keeps_order() -> None:
    clock = np.array([[30.0], [0.0], [np.inf], [0.4]])
    assert st._bunch_up(clock)[:, 0].tolist() == pytest.approx([1.4, 0.0, np.inf, 0.4])


def test_blocked_car_stays_behind_unless_it_passes() -> None:
    clock, wanted = np.array([[0.0], [0.5]]), np.array([[90.0], [89.0]])
    away = np.zeros((2, 1), dtype=bool)
    blocked = st._hold_behind(clock, wanted, away, np.zeros((2, 1), dtype=bool))
    passed = st._hold_behind(clock, wanted, away, np.ones((2, 1), dtype=bool))
    assert blocked[:, 0].tolist() == [90.0, 90.5]
    assert passed[:, 0].tolist() == [90.0, 89.0]


def test_field_gives_each_position_once_and_rewards_pace() -> None:
    states = _field(levels=[91.0, 90.0, 92.0], gaps=[0.0, 3.0, 4.0])
    finish = st.simulate_field(states, _model(), "x", n=40)
    assert (np.sort(finish, axis=0) == np.array([[1], [2], [3]])).all()
    assert np.median(finish, axis=1).tolist() == [2, 1, 3]


def test_shipped_model_is_complete() -> None:
    model = st.load_model()
    assert set(model.slopes) == set(rs.TYRES)
    assert all(slope > 0 for slope in model.wear("a circuit never seen").values())
    assert model.pit_factor[0] == model.slow[0] == 1
    assert "average" in model.use and "average" in model.start_rate
