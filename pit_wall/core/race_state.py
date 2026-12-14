"""What is known about every car when the race is paused at the end of a lap, nothing from later laps."""

import numpy as np
import pandas as pd

from pit_wall.core.ingestion import (
    DataError,
    get_drivers,
    get_laps,
    get_race_control,
    get_stints,
    get_weather,
)
from pit_wall.core.replay import race_laps, track_status_frames

TYRES = ["SOFT", "MEDIUM", "HARD"]
WET_TYRES = ["INTERMEDIATE", "WET"]
N_ANCHOR = 5  # clean laps used to read the level of a driver
TRAFFIC_S = 2.0  # a car closer than this drives at the pace of the car ahead
SLOW_RATIO = 1.07  # above 107 % of the driver's median lap: mistake, damage or local yellow
FUEL_S = 0.03 * 110  # lap time cost of a full tank, 0.03 s per kg


def _neutralised(laps: pd.DataFrame, race_control: pd.DataFrame) -> np.ndarray:
    """True for laps overlapping a safety car, virtual safety car, red flag or track-wide yellow."""
    # Here I sample the track status every second, then count the neutral seconds inside each lap
    start = laps["date_start"].min()
    end = laps["date_start"].max() + pd.Timedelta(minutes=5)
    grid = pd.Series(pd.date_range(start, end, freq="1s", unit="us"), name="date")
    neutral = track_status_frames(grid, race_control)["track_status"].isin(["SC", "VSC", "RED", "YELLOW"])
    total = np.concatenate([[0], neutral.cumsum()])
    first = (laps["date_start"] - start).dt.total_seconds().fillna(0)
    last = first + laps["lap_duration"].fillna(0)
    lo, hi = (np.clip(t.astype(int), 0, len(grid) - 1) for t in (first, last))
    return total[hi + 1] > total[lo]


def _gap_ahead(laps: pd.DataFrame) -> pd.Series:
    """Smallest time (s) to the previous car over the line, at the start and at the end of each lap."""
    ordered = laps.dropna(subset=["date_start"]).sort_values("date_start")
    at_start = ordered["date_start"].diff().dt.total_seconds().reindex(laps.index)
    # Laps are sorted by driver then lap, so the end of a lap is the start of the next row
    at_end = at_start.groupby(laps["driver_number"]).shift(-1)
    return pd.concat([at_start, at_end], axis=1).min(axis=1)


def _with_rain(laps: pd.DataFrame, weather: pd.DataFrame) -> pd.Series:
    # Here each lap takes the last weather sample before its start, the nearest one could come from the future
    dated = laps.dropna(subset=["date_start"]).reset_index().sort_values("date_start")
    samples = weather[["date", "rainfall"]].assign(date=weather["date"].dt.as_unit(dated["date_start"].dt.unit))
    joined = pd.merge_asof(dated, samples, left_on="date_start", right_on="date")
    return joined.set_index("index")["rainfall"].gt(0).reindex(laps.index, fill_value=False)


def known_laps(session_key: int, lap: int) -> tuple[pd.DataFrame, int]:
    """Laps 1 to lap of every driver with tyre, pace and status, and the race distance in laps.

    Columns: driver_number, lap_number, stint_number, compound, tyre_age, pace (s, fuel removed), status
    ("clean", "traffic" or the reason the lap says nothing about pace), line_time (UTC, end of the lap),
    new_compound and new_age (tyres fitted as the lap ends, missing if no stop).
    """
    laps = race_laps(get_laps(session_key)).sort_values(["driver_number", "lap_number"], ignore_index=True)
    # The distance is announced before the race, so it is not a secret from the future
    race_length = int(laps["lap_number"].max())
    if not 1 <= lap < race_length:
        raise DataError(f"Lap {lap} is outside the race (1 to {race_length - 1})")
    # Here I cut the race. I keep the start of the next lap: it is the moment each car crosses the line at the pause
    laps = laps[laps["lap_number"] <= lap + 1].reset_index(drop=True)
    # OpenF1 misses the first laps of a few races
    if not laps["lap_number"].eq(lap).any():
        raise DataError(f"No data for lap {lap} in session {session_key}")
    stints = get_stints(session_key).sort_values("lap_start")
    laps = pd.merge_asof(laps.sort_values("lap_number"), stints, left_on="lap_number", right_on="lap_start", by="driver_number")
    laps = laps.sort_values(["driver_number", "lap_number"], ignore_index=True)
    laps["tyre_age"] = laps["tyre_age_at_start"] + laps["lap_number"] - laps["lap_start"]
    laps["gap_ahead"] = _gap_ahead(laps)
    by_driver = laps.groupby("driver_number")
    next_stint = by_driver["stint_number"].shift(-1)
    in_lap = next_stint.notna() & next_stint.ne(laps["stint_number"])
    laps["in_lap"] = in_lap
    # A car crossing the line in the pit lane is already on its next tyres, I keep them apart from the lap it just did
    laps["new_compound"] = by_driver["compound"].shift(-1).where(in_lap)
    laps["new_age"] = by_driver["tyre_age"].shift(-1).where(in_lap)
    # The line is crossed at the start of the next lap, useful when the lap has no time (red flag)
    end = laps["date_start"] + pd.to_timedelta(laps["lap_duration"], unit="s")
    laps["line_time"] = end.fillna(by_driver["date_start"].shift(-1))

    # Then only the laps already driven remain
    laps = laps[laps["lap_number"] <= lap].reset_index(drop=True)
    median_lap = laps.groupby("driver_number")["lap_duration"].transform("median")
    reasons = {
        "no lap time": laps["lap_duration"].isna(),
        "lap 1": laps["lap_number"].eq(1),
        "unknown tyre": ~laps["compound"].isin(TYRES) | laps["tyre_age"].isna(),
        "in lap": laps["in_lap"],
        "out lap": laps["lap_number"].eq(laps["lap_start"]),
        "neutralised": _neutralised(laps, get_race_control(session_key)),
        "rain": _with_rain(laps, get_weather(session_key)),
        "slow lap": laps["lap_duration"] > SLOW_RATIO * median_lap,
        "traffic": laps["gap_ahead"] < TRAFFIC_S,
    }
    laps["status"] = np.select(list(reasons.values()), list(reasons), default="clean")
    laps["pace"] = laps["lap_duration"] - FUEL_S * (1 - (laps["lap_number"] - 0.5) / race_length)
    columns = ["driver_number", "lap_number", "stint_number", "compound", "tyre_age", "pace", "status", "line_time"]
    columns += ["new_compound", "new_age"]
    return laps[columns], race_length


def race_state(session_key: int, lap: int, wear: dict[str, float]) -> pd.DataFrame:
    """One row per car still running at the end of a lap, wear is the loss in s per lap of age of each compound.

    Columns: driver_number, name_acronym, lap, race_length, compound, tyre_age, used (compounds already used),
    position, line_time, n_clean, level (s, pace of the last clean laps without fuel nor wear, NaN if less than
    5 clean laps), level_any (same with laps in traffic if needed, NaN if nobody raced yet), new_compound and new_age (see known_laps).
    """
    laps, race_length = known_laps(session_key, lap)
    laps["level"] = laps["pace"] - laps["compound"].map(wear).astype(float) * laps["tyre_age"]
    state = laps[laps["lap_number"] == lap].set_index("driver_number")[["compound", "tyre_age", "line_time", "new_compound", "new_age"]]
    state = state.dropna(subset=["line_time"])
    # Here I stop on a wet track: every number of the model comes from dry races
    if state["compound"].isin(WET_TYRES).any():
        raise DataError("Wet tyres on track, dry model only")
    by_driver = laps[laps["status"] == "clean"].groupby("driver_number")
    state["n_clean"] = by_driver.size().reindex(state.index, fill_value=0)
    clean = by_driver.tail(N_ANCHOR).groupby("driver_number")["level"].mean().reindex(state.index)
    state["level"] = clean.where(state["n_clean"] >= N_ANCHOR)
    # A car stuck in traffic since the start still needs a level for the full field
    green = laps[laps["status"].isin(["clean", "traffic"])].groupby("driver_number").tail(2 * N_ANCHOR)
    state["level_any"] = state["level"].fillna(green.groupby("driver_number")["level"].mean())
    state["level_any"] = state["level_any"].fillna(state["level_any"].median())
    state["used"] = laps.dropna(subset=["compound"]).groupby("driver_number")["compound"].agg(frozenset)
    state = state[state["compound"].isin(TYRES)]
    state["position"] = state["line_time"].rank(method="first").astype(int)
    names = get_drivers(session_key).set_index("driver_number")["name_acronym"]
    state = state.assign(lap=lap, race_length=race_length, name_acronym=names.reindex(state.index))
    return state.sort_values("position").reset_index()
