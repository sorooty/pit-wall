"""Strategy panel: one band per followed driver with the next stop, the race plans and the finish chances."""

import arcade
import numpy as np
from arcade.types import LBWH, Color, Rect

from pit_wall.replay_app import theme as t
from pit_wall.replay_app.advisor import Advice, Advisor
from pit_wall.replay_app.motion import Motion
from pit_wall.replay_app.scene import Scene
from pit_wall.replay_app.widgets import STATUS_LABELS, tyre_badge

BAND = Color(28, 36, 66)
HEADER_H = 18
BAND_GAP = 5
LARGE_BAND_H, SMALL_BAND_H = 110, 50
# Below this width the panel keeps the essential: smaller columns and no bad day
WIDE = 760
# Seconds lost against the favourite: green under the first limit (a tie), orange under the second, red above
LOST_LIMITS = (1.0, 5.0)
BAD_DAY_LIMITS = (5.0, 15.0)
CHANCES = [("WIN", "win"), ("PODIUM", "podium"), ("POINTS", "points")]


def _loss_colour(seconds: float, limits: tuple[float, float]) -> Color:
    return t.GOOD if seconds < limits[0] else t.FAIR if seconds < limits[1] else t.BAD


def stop_call(best: dict, lap: int, safety_car: bool = False) -> tuple[str, str, Color]:
    """Headline, explanation and colour for the next stop of the favourite plan, lap is the lap being driven."""
    if best["stops"] == 0:
        return "NO STOP", "These tyres go to the flag", t.GOOD
    window = f"Window lap {best['window_start']} to {best['window_end']}"
    if best["stop_1"] <= lap:
        return "PIT NOW", "Cheap stop, safety car" if safety_car else window, t.BAD
    return f"PIT LAP {best['stop_1']}", window, t.FAIR if best["window_start"] <= lap else t.TEXT


def _columns(inner: Rect) -> dict[str, tuple[float, float]]:
    """Left and right edge of each column, shared by the header and every band."""
    wide = inner.width >= WIDE
    stop_w, chances_w, figures = (158, 204, ("lost", "best", "bad")) if wide else (122, 138, ("lost", "best"))
    figure_w = 60 if wide else 48
    left, right = inner.left + 14, inner.right - 8
    columns = {"stop": (left, left + stop_w), "chances": (right - chances_w, right)}
    x = right - chances_w - 18 - figure_w * len(figures)
    columns["plan"] = (left + stop_w, x - 2)
    for name in figures:
        columns[name] = (x, x + figure_w)
        x += figure_w
    return columns


def _draw_header(columns: dict, y: float, text: t.TextPool) -> None:
    labels = {"stop": "NEXT STOP", "plan": "PLANS TO THE FLAG, BEST FIRST", "lost": "TIME LOST", "best": "BEST IN", "bad": "BAD DAY"}
    if "bad" not in columns:
        labels |= {"plan": "PLANS, BEST FIRST", "lost": "LOST"}
    for name, (left, right) in columns.items():
        if name in ("stop", "plan"):
            text.put(f"st:head:{name}", labels[name], left, y, t.DIM, size=8, anchor_y="center")
        elif name != "chances":
            text.put(f"st:head:{name}", labels[name], right, y, t.DIM, size=8, anchor_x="right", anchor_y="center")
    left, right = columns["chances"]
    for i, (label, _) in enumerate(CHANCES):
        x = left + (right - left) * (i + 0.5) / len(CHANCES)
        text.put(f"st:head:{label}", label, x, y, t.DIM, size=8, anchor_x="center", anchor_y="center")


def _draw_plan(plan: dict, first: bool, start: int, end: int, rect: Rect, text: t.TextPool, key: str, grow: float) -> None:
    """One plan as a bar from now to the flag: a block per set of tyres, with its badge and the lap it goes on."""
    stops = [int(plan[name]) for name, needed in (("stop_1", 1), ("stop_2", 2)) if plan["stops"] >= needed]
    edges = [start, *stops, end]
    per_lap = rect.width / max(end - start, 1) * grow
    for i, compound in enumerate(plan["strategy"].split(" > ")):
        x, width = rect.left + (edges[i] - start) * per_lap, (edges[i + 1] - edges[i]) * per_lap - 2
        colour = t.TYRE_COLOURS.get(compound, t.DIM)
        # Here the favourite is bright, the others stay in the background
        block = LBWH(x, rect.bottom, max(width, 1), rect.height)
        arcade.draw_rect_filled(block, Color(colour.r, colour.g, colour.b, 215 if first else 80))
        tyre_badge(x + rect.height / 2, rect.y, compound, text, f"{key}:tyre{i}", radius=rect.height / 2 + 1)
        if i and width > rect.height + 30:
            ink = t.BG if first and compound != "SOFT" else t.TEXT  # dark on red is hard to read
            text.put(f"{key}:lap{i}", f"L{edges[i]}", x + rect.height + 6, rect.y, ink, size=9, anchor_y="center")
    if first and stops:
        # Then a green line under the bar shows the pit window
        x0, x1 = (rect.left + (int(plan[name]) - start) * per_lap for name in ("window_start", "window_end"))
        arcade.draw_rect_filled(LBWH(x0, rect.bottom - 5, max(x1 - x0, 4), 3), t.GOOD)


def _draw_figures(plan: dict, first: bool, columns: dict, y: float, text: t.TextPool, key: str) -> None:
    """Time lost against the favourite, how often the plan wins, and its loss on a bad day."""
    lost, bad = max(plan["median_gap"], 0.0), plan["worst_10%"]
    verdict = "BEST" if first else "EQUAL" if lost < LOST_LIMITS[0] else f"+{lost:.1f} s"
    figures = {
        "lost": (verdict, _loss_colour(lost, LOST_LIMITS)),
        "best": (f"{plan['p_best']:.0%}", t.TEXT if first else t.DIM),
        "bad": ("-", t.DIM) if first else (f"+{bad:.0f} s", _loss_colour(bad, BAD_DAY_LIMITS)),
    }
    for name, (value, colour) in figures.items():
        if name in columns:
            text.put(f"{key}:{name}", value, columns[name][1], y, colour, size=11, anchor_x="right", anchor_y="center")


def _draw_chances(
    chances: dict, driver: int, column: tuple[float, float], band: Rect, text: t.TextPool, key: str, motion: Motion
) -> None:
    """Three gauges: chance to win, to be on the podium and to score points."""
    large = band.height > LARGE_BAND_H
    step = (column[1] - column[0]) / len(CHANCES)
    y = band.y + (2 if large else 5)
    for i, (_, event) in enumerate(CHANCES):
        shown = motion.to(f"chance:{driver}:{event}", chances[event])
        colour, x = t.chance_colour(chances[event]), column[0] + step * (i + 0.5)
        size, font = (19, t.FONT_PIXEL) if large else (14, t.FONT_BODY)
        text.put(f"{key}:{event}", f"{shown:.0%}", x, y, colour, size=size, anchor_x="center", anchor_y="center", font=font)
        bar = LBWH(x - step / 2 + 6, y - (26 if large else 17), step - 12, 6 if large else 4)
        arcade.draw_rect_filled(bar, t.BAR_OFF)
        if shown * bar.width >= 1:
            arcade.draw_rect_filled(LBWH(bar.left, bar.bottom, bar.width * shown, bar.height), colour)
    if large:
        middle = (column[0] + column[1]) / 2
        label = f"Expected finish  P{chances['expected']:.0f}"
        text.put(f"{key}:expected", label, middle, band.y + 46, t.TEXT, size=12, anchor_x="center", anchor_y="center")


def _draw_call(advice: Advice, lap: int, left: float, lines: tuple[float, float, float], band: Rect, text: t.TextPool, key: str) -> None:
    """What to do at the next stop, and the window to do it."""
    large, small = band.height > LARGE_BAND_H, band.height < SMALL_BAND_H
    headline, reason, colour = stop_call(advice.plans[0], lap, advice.safety_car)
    size = 20 if large else 12 if small else 14
    text.put(f"{key}:call", headline, left, lines[1], colour, size=size, anchor_y="center", font=t.FONT_PIXEL)
    if not small:
        # Green like the line under the bar, so both read as the window
        text.put(f"{key}:why", reason, left, lines[2], t.GOOD, size=10 if large else 9, anchor_y="center")


def _draw_band(
    scene: Scene, frame: int, slot: int, band: Rect, columns: dict, advice: Advice | None, forecast: Advice | None,
    text: t.TextPool, key: str, motion: Motion,
) -> None:
    """One driver: next stop on the left, plans in the middle, finish chances on the right."""
    driver, status = scene.numbers[slot], scene.txt["status"][frame, slot]
    large, small = band.height > LARGE_BAND_H, band.height < SMALL_BAND_H
    plans = advice.plans if advice else []
    arcade.draw_rect_filled(band, BAND)
    if plans:
        # Here the band lights up for a second when the advice changes
        glow = motion.flash(f"call:{driver}", f"{plans[0]['strategy']} {plans[0]['stop_1']}")
        arcade.draw_rect_filled(band, Color(255, 255, 255, int(45 * glow)))
    arcade.draw_rect_filled(LBWH(band.left, band.bottom, 5, band.height), scene.colours[slot])

    # Three text lines on the left: who, what to do, why
    left = columns["stop"][0]
    lines = tuple(band.y + offset for offset in ((46, 8, -26) if large else (12, -8, 0) if small else (20, 1, -18)))
    text.put(f"{key}:name", scene.acronyms[slot], left, lines[0], t.TEXT, size=16 if large else 11, anchor_y="center")
    if not plans:
        waiting = "Computing" + "." * (1 + int(motion.clock * 3) % 3)
        message = {"OUT": "Retired", "FIN": "Finished"}.get(status) or (advice.message if advice else waiting)
        text.put(f"{key}:message", message, columns["plan"][0], band.y, t.DIM, size=12, anchor_y="center")
        return
    _draw_call(advice, int(np.nan_to_num(scene.num["lap"][frame, slot])), left, lines, band, text, key)
    shown = plans[: 3 if large else 2]
    line_h = min(band.height / len(shown), 46)
    bar_h = 20 if large else 12 if small else 14
    grow = motion.to(f"plans:{driver}", 1.0)
    x0, x1 = columns["plan"]
    for i, plan in enumerate(shown):
        y = band.y + line_h * ((len(shown) - 1) / 2 - i)
        rect = LBWH(x0, y - bar_h / 2, x1 - x0, bar_h)
        _draw_plan(plan, i == 0, advice.lap, scene.total_laps, rect, text, f"{key}:{i}", grow)
        _draw_figures(plan, i == 0, columns, y, text, f"{key}:{i}")
    if forecast and driver in forecast.chances:
        _draw_chances(forecast.chances[driver], driver, columns["chances"], band, text, key, motion)


def draw_strategy(
    scene: Scene, frame: int, rect: Rect, text: t.TextPool, selected: list[int], advisor: Advisor, motion: Motion
) -> None:
    """One band per followed driver sharing the height of the panel, so one driver alone gets the full detail."""
    inner = t.draw_panel(rect, "Strategy", text)
    status = scene.track_status[frame]
    # Here I say what the model does not know. A safety car only counts in the plans, on the lap it comes out
    if status == "SC":
        note = "SAFETY CAR NOT COUNTED IN THE CHANCES"
    elif status in ("VSC", "RED"):
        note = f"{STATUS_LABELS[status]} NOT TAKEN INTO ACCOUNT"
    else:
        note = "MODEL NOT TESTED ON THIS CIRCUIT" if advisor.untested else ""
    text.put("st:note", note, inner.right, rect.top - 3 - t.TITLE_H / 2, t.FAIR, size=10, anchor_x="right", anchor_y="center")
    if not selected:
        hint = "Click a driver in the leaderboard to see the strategy"
        text.put("st:empty", hint, inner.x, inner.y, t.DIM, size=13, anchor_x="center", anchor_y="center")
        return
    columns = _columns(inner)
    _draw_header(columns, inner.top - HEADER_H / 2, text)
    count = len(selected)
    band_h = (inner.height - HEADER_H - BAND_GAP * (count - 1)) / count
    advices = []
    for slot in selected:
        racing = scene.txt["status"][frame, slot] not in ("OUT", "FIN")
        lap = int(np.nan_to_num(scene.num["lap"][frame, slot])) - 1
        advices.append(advisor.strategies(scene.numbers[slot], lap, scene.safety_car_just_out(frame, slot)) if racing else None)
    forecast = advisor.forecast(*scene.completed_lap(frame))
    for i, (slot, advice) in enumerate(zip(selected, advices)):
        band = LBWH(inner.left, inner.top - HEADER_H - (i + 1) * band_h - i * BAND_GAP, inner.width, band_h)
        # The key holds the number of bands, text sizes change with it
        _draw_band(scene, frame, slot, band, columns, advice, forecast, text, f"st:{count}:{i}", motion)
