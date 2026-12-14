"""Monte Carlo strategy simulator: best pit plans for one car, finishing chances for the whole field.

The model is learned and tested in notebooks/03_monte_carlo.ipynb, this module only reads strategy_model.json.
"""

import json
from dataclasses import dataclass
from functools import cache
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from pit_wall.core.ingestion import DataError
from pit_wall.core.race_state import TYRES, race_state

MODEL_FILE = Path(__file__).with_name("strategy_model.json")
MIN_STINT = 5
SOFT_LIMIT = 30  # laps, longer soft stints are too rare to trust the model
MIN_USE = 0.10  # a compound below this share of the stints at a circuit is never advised
STAY_OUT_LAPS = 15  # this close to the flag, 4 cars out of 5 stay out even on tyres over their limit
REACT_WINDOW = 10  # a stop planned in the next 10 laps is done at once under a safety car
# Price of a stop on the lap a safety car comes out, share of a normal one: the field bunches up and gives back most of
# the time, not the places. Chosen on the development races, where teams stop at once or not at all
SC_STOP_PRICE = 0.5
CLOSE_S = 1.0  # stops costing less than this against the best lap are in the pit window
SAFETY_CAR_GAP_S = 1.0
DIRTY_GAP_S = 0.5  # a blocked car finishes its lap this far behind the car ahead
# Circuits left out of the tests: stops there follow a special rule or the track position, not the tyres
UNTESTED_CIRCUITS = {"Monte Carlo", "Lusail"}
EVENTS = {"win": 1, "podium": 3, "points": 10}
GREEN, SC, VSC = 0, 1, 2


@dataclass
class Model:
    """Everything learned from past races. Dicts are keyed by compound or by circuit."""

    slopes: dict[str, float]  # wear, s per lap of age
    corrections: dict[str, float]  # wear correction per circuit
    slope_sd: float
    stay: dict[str, float]  # pace of the current tyre against the level read at the pause, s per lap
    fresh: dict[str, float]  # same for the next tyres
    gap_sd: dict[str, float]
    use: dict[str, dict[str, float]]  # share of the stints per circuit and compound, "average" included
    pit: dict[str, float]  # pit loss per circuit, s
    pit_default: float
    pit_noise: np.ndarray  # past deviations from the pit loss, drawn at random
    pit_factor: np.ndarray  # share of the pit loss paid under green, SC, VSC
    start_rate: dict[str, dict[str, float]]  # chance per lap that a SC or VSC starts, "average" included
    durations: dict[str, np.ndarray]  # past SC and VSC durations in laps, drawn at random
    slow: np.ndarray  # lap time multiplier under green, SC, VSC
    max_stint: dict[str, float]  # longest reasonable stint, share of the race
    level_sd: float
    lap_sd: float
    pass_rate: dict[str, float]  # chance per lap to pass a car less than 1 s ahead
    pass_default: float
    retire_rate: float

    def wear(self, circuit: str) -> dict[str, float]:
        """Wear of each compound at a circuit, s per lap of age. No correction for a circuit never seen."""
        return {c: self.slopes[c] + self.corrections.get(circuit, 0.0) for c in TYRES}


@cache
def load_model() -> Model:
    """The model saved by notebook 03."""
    raw = json.loads(MODEL_FILE.read_text(encoding="utf8"))
    for name in ("pit_noise", "pit_factor", "slow"):
        raw[name] = np.array(raw[name])
    raw["durations"] = {kind: np.array(laps, dtype=int) for kind, laps in raw["durations"].items()}
    return Model(**raw)


def list_plans(car, model: Model, circuit: str, step: int = 2) -> pd.DataFrame:
    """Every allowed plan with 0 to 2 stops: stops, s1, s2 (stop laps, race_length if none), c1, c2 (compounds)."""
    now, end = int(car.lap), int(car.race_length)
    limit = {c: int(model.max_stint[c] * end) for c in TYRES}
    limit["SOFT"] = min(limit["SOFT"], SOFT_LIMIT)
    use = model.use.get(circuit, model.use["average"])
    trusted = [c for c in TYRES if use[c] >= MIN_USE]
    # Here a tyre already over its limit may still stop in the next two laps
    first_max = max(now + limit[car.compound] - int(car.tyre_age), now + 2)
    laps = range(now + 1, end - MIN_STINT + 1)
    rows = []
    # Then I list the plans, each one must use two different compounds over the race
    if (first_max >= end or end - now <= STAY_OUT_LAPS) and len(car.used) >= 2:
        rows.append((0, end, end, "", ""))
    for c1 in trusted:
        if len(car.used | {c1}) >= 2:
            rows += [(1, s1, end, c1, "") for s1 in laps if s1 <= first_max and end - s1 <= limit[c1]]
        for c2 in trusted:
            if len(car.used | {c1, c2}) >= 2:
                rows += [
                    (2, s1, s2, c1, c2) for s1, s2 in combinations(laps[::step], 2)
                    if s1 <= first_max and MIN_STINT <= s2 - s1 <= limit[c1] and end - s2 <= limit[c2]
                ]
    return pd.DataFrame(rows, columns=["stops", "s1", "s2", "c1", "c2"])


def _draw_track(model: Model, circuit: str, now: int, end: int, n: int, rng: np.random.Generator) -> np.ndarray:
    """Track status (GREEN, SC, VSC) of each lap in each future, shape (n, end + 2)."""
    rate = model.start_rate.get(circuit, model.start_rate["average"])
    status = np.full((n, end + 2), GREEN, dtype=np.int8)
    for code, kind in ((VSC, "VSC"), (SC, "SC")):
        begins = rng.random(status.shape) < rate[kind]
        begins[:, : now + 1] = False
        for future, lap in zip(*np.nonzero(begins)):
            status[future, lap : min(lap + rng.choice(model.durations[kind]), end + 1)] = code
    return status


def _draw_day(model: Model, circuit: str, n: int, rng: np.random.Generator) -> dict:
    """What nobody knows about today and that all plans share: wear, gaps between compounds, pit loss."""
    wear_shift = rng.normal(0, model.slope_sd, n)
    gap = {c: rng.normal(0, model.gap_sd[c], n) for c in TYRES}
    return {
        # A tyre never gets faster with age, so the slope stops at zero
        "slope": {c: np.maximum(slope + wear_shift, 0) for c, slope in model.wear(circuit).items()},
        "stay": {c: model.stay[c] + gap[c] for c in TYRES},
        "fresh": {c: model.fresh[c] + gap[c] for c in TYRES},
        "pit": model.pit.get(circuit, model.pit_default) + rng.choice(model.pit_noise, (2, n)),
    }


def _next_neutral(status: np.ndarray) -> np.ndarray:
    """For each lap, the first neutralised lap at or after it, a huge number if none."""
    out = np.full(status.shape, 10_000)
    for lap in range(status.shape[1] - 2, -1, -1):
        out[:, lap] = np.where(status[:, lap] != GREEN, lap, out[:, lap + 1])
    return out


def _react(planned: np.ndarray, earliest: np.ndarray, coming: np.ndarray, end: int) -> np.ndarray:
    """Stop laps once safety cars are taken into account, shape (plans, n)."""
    start = np.clip(np.maximum(earliest, planned - REACT_WINDOW), 0, coming.shape[1] - 1)
    neutral = coming[np.arange(coming.shape[0])[None, :], start]
    return np.where((neutral < planned) & (planned < end), neutral, planned)


def _stop_laps(plans: pd.DataFrame, status: np.ndarray, now: int, end: int) -> tuple[np.ndarray, np.ndarray]:
    coming = _next_neutral(status)
    s1 = _react(plans["s1"].to_numpy()[:, None], np.full((1, 1), now + 1), coming, end)
    return s1, _react(plans["s2"].to_numpy()[:, None], s1 + MIN_STINT, coming, end)


def _tyre_cost(day: dict, kind: str, compound: str, first_age, n_laps):
    """Seconds lost to a tyre over a stint, kind is stay (current tyre) or fresh (next ones)."""
    # Here the sum of the ages has a closed form, so there is no loop over laps
    ages = n_laps * first_age + n_laps * (n_laps - 1) / 2
    return day[kind][compound] * n_laps + day["slope"][compound] * ages


def _plan_costs(car, plans: pd.DataFrame, model: Model, day: dict, status: np.ndarray) -> np.ndarray:
    """Seconds lost to tyres and stops by each plan in each future, shape (plans, n)."""
    now, end, future = int(car.lap), int(car.race_length), np.arange(status.shape[0])[None, :]
    s1, s2 = _stop_laps(plans, status, now, end)
    cost = _tyre_cost(day, "stay", car.compound, int(car.tyre_age) + 1, s1 - now)
    for i, (column, start, stop) in enumerate((("c1", s1, s2), ("c2", s2, np.full_like(s2, end)))):
        for compound in TYRES:
            rows = plans[column].to_numpy() == compound
            if rows.any():
                price = day["pit"][i] * model.pit_factor[status[future, start[rows]]]
                cost[rows] += _tyre_cost(day, "fresh", compound, 0, stop[rows] - start[rows]) + price
    return cost


def car_strategies(
    car, model: Model, circuit: str, n: int = 2000, seed: int = 0, top: int = 3, safety_car: bool = False
) -> pd.DataFrame:
    """Best strategies of one car (a row of race_state), favourite first. Empty when no legal plan is left.

    safety_car is True when one comes out on the lap being driven, stopping at the end of this lap is then cheaper.

    Columns: strategy, stops, stop_1, stop_2, median_gap (s against the favourite), p_best,
    worst_10% (s against the favourite), window_start, window_end (laps for the first stop).
    """
    columns = ["strategy", "stops", "stop_1", "stop_2", "median_gap", "p_best", "worst_10%", "window_start", "window_end"]
    plans = list_plans(car, model, circuit)
    if plans.empty:
        return pd.DataFrame(columns=columns)
    rng = np.random.default_rng(seed)
    status = _draw_track(model, circuit, int(car.lap), int(car.race_length), n, rng)
    day = _draw_day(model, circuit, n, rng)
    cost = _plan_costs(car, plans, model, day, status)
    if safety_car:
        at_once = plans["s1"].to_numpy() == int(car.lap) + 1
        cost[at_once] -= (1 - SC_STOP_PRICE) * day["pit"][0] * model.pit_factor[status[:, int(car.lap) + 1]]
    # Here the same tyres in another order are the same strategy, only its best plan is ranked
    plans["family"] = [" + ".join(sorted(c for c in pair if c)) for pair in zip(plans["c1"], plans["c2"])]
    plans["strategy"] = [" > ".join(c for c in (car.compound, a, b) if c) for a, b in zip(plans["c1"], plans["c2"])]
    plans["median"] = np.median(cost, axis=1)
    best = plans.loc[plans.groupby("family")["median"].idxmin()].sort_values("median")
    rows = cost[best.index]
    # Then every strategy is compared with the favourite, future by future
    delta = rows - rows[0]
    best["median_gap"] = np.median(delta, axis=1)
    best["p_best"] = np.bincount(rows.argmin(axis=0), minlength=len(rows)) / n
    best["worst_10%"] = np.percentile(delta, 90, axis=1)
    # The pit window is every first stop almost as good as the best one
    close = plans[plans["median"] <= plans.groupby("family")["median"].transform("min") + CLOSE_S]
    window = close.groupby("family")["s1"].agg(window_start="min", window_end="max")
    best = best.join(window, on="family").rename(columns={"s1": "stop_1", "s2": "stop_2"})
    for column, needed in (("stop_1", 1), ("stop_2", 2), ("window_start", 1), ("window_end", 1)):
        best[column] = best[column].where(best["stops"] >= needed).astype("Int64")
    return best[columns].head(top).reset_index(drop=True)


def _choose_plans(car, model: Model, circuit: str, status: np.ndarray, rng: np.random.Generator) -> tuple:
    """One plan per future: stop laps and compound indexes, drawn among the plans that win in some futures."""
    n, now, end = status.shape[0], int(car.lap), int(car.race_length)
    plans = list_plans(car, model, circuit, step=3)
    if plans.empty:  # too late for a legal plan, the car stays out
        return np.full(n, end), np.full(n, end), np.zeros(n, int), np.zeros(n, int)
    # Here the plan is chosen in other futures, a team does not know the safety cars to come
    scout = 200
    blind = _draw_track(model, circuit, now, end, scout, rng)
    cost = _plan_costs(car, plans, model, _draw_day(model, circuit, scout, rng), blind)
    chosen = plans.iloc[rng.choice(cost.argmin(axis=0), n)]
    coming = _next_neutral(status)
    s1 = _react(chosen["s1"].to_numpy()[None, :], np.full((1, 1), now + 1), coming, end)
    s2 = _react(chosen["s2"].to_numpy()[None, :], s1 + MIN_STINT, coming, end)
    number = {"": 0, **{c: i for i, c in enumerate(TYRES)}}
    return s1[0], s2[0], chosen["c1"].map(number).to_numpy(), chosen["c2"].map(number).to_numpy()


def _bunch_up(clock: np.ndarray) -> np.ndarray:
    """Field behind the safety car: gaps shrink to 1 s at most, the order does not change."""
    order = np.argsort(clock, axis=0, kind="stable")
    ranked = np.take_along_axis(clock, order, axis=0)
    out = np.isinf(ranked)
    steps = np.minimum(np.diff(np.where(out, 1e9, ranked), axis=0), SAFETY_CAR_GAP_S)
    closed = np.vstack([ranked[:1], ranked[:1] + np.cumsum(steps, axis=0)])
    closed[out] = np.inf
    result = np.empty_like(clock)
    np.put_along_axis(result, order, closed, axis=0)
    return result


def _hold_behind(clock: np.ndarray, wanted: np.ndarray, away: np.ndarray, success: np.ndarray) -> np.ndarray:
    """Line times once blocked cars are held behind the car ahead, away cars (pits, retired) block nobody."""
    future, wall = np.arange(clock.shape[1]), np.full(clock.shape[1], -np.inf)
    held_times = wanted.copy()
    # Here I go through the cars in track order, the car ahead is a wall unless the pass works
    for rank, car in enumerate(np.argsort(clock, axis=0, kind="stable")):
        mine, gone = wanted[car, future], away[car, future]
        held = ~gone & (mine < wall + DIRTY_GAP_S) & ~((mine < wall) & success[rank])
        mine = np.where(held, wall + DIRTY_GAP_S, mine)
        held_times[car, future] = mine
        wall = np.where(gone, wall, np.maximum(wall, mine))
    return held_times


def simulate_field(states: pd.DataFrame, model: Model, circuit: str, n: int = 1000, seed: int = 0) -> np.ndarray:
    """Finishing position on the road of each car of race_state in each future, shape (cars, n)."""
    rng = np.random.default_rng(seed)
    now, end = int(states["lap"].iloc[0]), int(states["race_length"].iloc[0])
    size, future = (len(states), n), np.arange(n)
    status = _draw_track(model, circuit, now, end, n, rng)
    day = _draw_day(model, circuit, n, rng)
    slope, stay, fresh = (np.stack([day[key][c] for c in TYRES]) for key in ("slope", "stay", "fresh"))
    chosen = [_choose_plans(car, model, circuit, status, rng) for car in states.itertuples()]
    s1, s2, c1, c2 = (np.stack(x) for x in zip(*chosen))

    level = states["level_any"].to_numpy()[:, None] + rng.normal(0, model.level_sd, size)
    tyre = np.repeat(states["compound"].map(TYRES.index).to_numpy()[:, None], n, axis=1)
    age = np.repeat(states["tyre_age"].to_numpy()[:, None], n, axis=1)
    gaps = (states["line_time"] - states["line_time"].min()).dt.total_seconds().to_numpy()
    clock = np.repeat(gaps[:, None], n, axis=1)
    stopped = np.zeros(size, dtype=bool)
    retires = now + rng.geometric(model.retire_rate, size)
    pit_loss, p_pass = model.pit.get(circuit, model.pit_default), model.pass_rate.get(circuit, model.pass_default)

    for lap in range(now + 1, end + 1):
        flag, age = status[:, lap], age + 1
        offset = np.where(stopped, fresh[tyre, future], stay[tyre, future])
        free = level + offset + slope[tyre, future] * age + rng.normal(0, model.lap_sd, size)
        # Here everybody drives the same slow lap under a neutralisation
        lap_time = np.where(flag == GREEN, free, np.median(level, axis=0) * model.slow[flag])
        stopping = ((lap == s1) | (lap == s2)) & (lap < end)
        loss = (pit_loss + rng.choice(model.pit_noise, size)) * model.pit_factor[flag]
        wanted = clock + lap_time + np.where(stopping, loss, 0)
        wanted[retires <= lap] = np.inf
        success = (rng.random(size) < p_pass) & (flag == GREEN)
        wanted = _hold_behind(clock, wanted, stopping | np.isinf(wanted), success)
        clock = np.where(flag == SC, _bunch_up(wanted), wanted)
        # Then new tyres for the cars that stopped, age -1 so the next lap is driven at age 0
        tyre = np.where(stopping, np.where(lap == s1, c1, c2), tyre)
        age, stopped = np.where(stopping, -1, age), stopped | stopping

    # Cars out of the race are classified by distance, the first one out is last
    score = np.where(np.isinf(clock), 1e7 - retires * 1e3, clock)
    return score.argsort(axis=0).argsort(axis=0) + 1


def driver_strategies(
    session_key: int, circuit: str, lap: int, driver_number: int, n: int = 2000, safety_car: bool = False
) -> pd.DataFrame:
    """Best strategies of a driver when the race is paused at the end of a lap, see car_strategies."""
    model = load_model()
    states = race_state(session_key, lap, model.wear(circuit))
    car = states[states["driver_number"] == driver_number]
    if car.empty:
        raise DataError(f"Driver {driver_number} is not running at lap {lap}")
    # Here the pace of the driver is not needed, it is the same in every plan and cancels out
    row = next(car.itertuples())
    if isinstance(row.new_compound, str):
        # Then a car that just stopped plans from its new tyres, age minus one so its first lap is driven at their age
        if row.new_compound not in TYRES:
            raise DataError(f"Unknown new tyres at lap {lap}")
        row = row._replace(compound=row.new_compound, tyre_age=row.new_age - 1, used=row.used | {row.new_compound})
    return car_strategies(row, model, circuit, n, safety_car=safety_car)


def field_forecast(
    session_key: int, circuit: str, lap: int, n: int = 1000, drivers: tuple[int, ...] | None = None
) -> pd.DataFrame:
    """Finishing chances of every car when the race is paused at the end of a lap, in track order.

    Columns: driver_number, name_acronym, position, expected (median finish), win, podium, points (0 to 1).
    Finish on the road, penalties are not known. Give drivers to leave out cars that have not completed the lap yet.
    """
    model = load_model()
    states = race_state(session_key, lap, model.wear(circuit))
    if drivers is not None:
        states = states[states["driver_number"].isin(drivers)].reset_index(drop=True)
    if states.empty or states["level_any"].isna().any():
        raise DataError(f"Not enough racing laps before lap {lap}")
    finish = simulate_field(states, model, circuit, n)
    chances = {event: (finish <= last).mean(axis=1) for event, last in EVENTS.items()}
    return states[["driver_number", "name_acronym", "position"]].assign(expected=np.median(finish, axis=1), **chances)
