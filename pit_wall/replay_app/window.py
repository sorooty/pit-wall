"""Replay window: layout, playback clock, keyboard and mouse controls."""

import arcade
from arcade.types import LBWH, Rect

from pit_wall.core.replay import REPLAY_HZ
from pit_wall.replay_app import theme as t
from pit_wall.replay_app import widgets as w
from pit_wall.replay_app.advisor import Advisor
from pit_wall.replay_app.app_icon import set_app_icon
from pit_wall.replay_app.motion import Motion
from pit_wall.replay_app.scene import Scene
from pit_wall.replay_app.strategy_panel import draw_strategy

SPEEDS = [0.5, 1, 2, 4, 8, 16, 32, 64]
DEFAULT_SPEED = 4
SEEK_S, BIG_SEEK_S = 10, 60
MAX_SELECTED = 3
KEY_ACTIONS = {
    arcade.key.SPACE: "play",
    arcade.key.LEFT: "back",
    arcade.key.RIGHT: "forward",
    arcade.key.UP: "faster",
    arcade.key.DOWN: "slower",
    arcade.key.R: "restart",
}
MARGIN, SIDE_W, INFO_H, WEATHER_H, CONTROLS_H, TIMELINE_H, TRANSPORT_H = 10, 340, 130, 108, 166, 92, 56
# Height of the strategy panel: a share of the middle column, within limits
STRATEGY_SHARE, STRATEGY_MIN_H, STRATEGY_MAX_H = 0.34, 176, 270


class ReplayWindow(arcade.Window):
    """Race replay: track map, leaderboard, driver cards, info panel, timeline and strategies."""

    def __init__(self, scene: Scene, advisor: Advisor | None = None) -> None:
        super().__init__(1600, 900, f"PIT WALL  {scene.title}", resizable=True, vsync=True)
        set_app_icon(self)
        t.load_fonts()
        self.scene = scene
        self.advisor = advisor
        self.text = t.TextPool()
        self.frame = 0.0
        self.speed_idx = SPEEDS.index(DEFAULT_SPEED)
        self.paused = False
        self.board_view = "interval"
        self.strategy_on = advisor is not None
        self.motion = Motion()
        # Here I follow the podium of the first frame by default
        self.selected = [int(s) for s in scene.order(0)[:MAX_SELECTED]]
        self.rows: list[tuple[Rect, int]] = []
        self.seek_bar: Rect | None = None
        self.buttons: list[tuple[Rect, str]] = []
        self.mouse = (0.0, 0.0)
        self.background_color = t.BG

    def _layout(self) -> dict[str, Rect]:
        # Here I split the window: left column info, weather and cards, right column leaderboard and controls,
        # timeline at the bottom
        width, height = self.width, self.height
        body_bottom = MARGIN * 2 + TIMELINE_H
        body_h = height - body_bottom - MARGIN
        top = body_bottom + body_h
        right_x = width - SIDE_W - MARGIN
        # The strategy panel has its own place under the track, so the track only moves when S opens or closes it
        strategy_h = min(max(STRATEGY_SHARE * (body_h - TRANSPORT_H), STRATEGY_MIN_H), STRATEGY_MAX_H) * self._opening()
        track_bottom = body_bottom + TRANSPORT_H + strategy_h
        return {
            "info": LBWH(MARGIN, top - INFO_H, SIDE_W, INFO_H),
            "weather": LBWH(MARGIN, top - INFO_H - MARGIN - WEATHER_H, SIDE_W, WEATHER_H),
            "cards": LBWH(MARGIN, body_bottom, SIDE_W, body_h - INFO_H - WEATHER_H - 2 * MARGIN),
            "board": LBWH(right_x, body_bottom + CONTROLS_H + MARGIN, SIDE_W, body_h - CONTROLS_H - MARGIN),
            "controls": LBWH(right_x, body_bottom, SIDE_W, CONTROLS_H),
            "track": LBWH(SIDE_W + 2 * MARGIN, track_bottom, width - 2 * SIDE_W - 4 * MARGIN, top - track_bottom),
            "strategy": LBWH(SIDE_W + 2 * MARGIN, body_bottom + TRANSPORT_H, width - 2 * SIDE_W - 4 * MARGIN, strategy_h),
            "transport": LBWH(SIDE_W + 2 * MARGIN, body_bottom, width - 2 * SIDE_W - 4 * MARGIN, TRANSPORT_H),
            "timeline": LBWH(MARGIN, MARGIN, width - 2 * MARGIN, TIMELINE_H),
        }

    def _opening(self) -> float:
        # Here 0 is closed and 1 is open, in between the panel slides
        target = float(self.strategy_on)
        return self.motion.to("strategy", target, start=target)

    def on_draw(self) -> None:
        self.clear()
        box = self._layout()
        frame = int(self.frame)
        w.draw_track(self.scene, self.frame, box["track"], self.text, self.selected)
        if self._opening() == 1:
            draw_strategy(self.scene, frame, box["strategy"], self.text, self.selected, self.advisor, self.motion)
        elif self._opening() > 0:
            arcade.draw_rect_filled(box["strategy"], t.PANEL)
        w.draw_info(self.scene, self.frame, box["info"], self.text, SPEEDS[self.speed_idx], self.paused)
        w.draw_weather(self.scene, frame, box["weather"], self.text)
        w.draw_controls(box["controls"], self.text)
        for i, (slot, rect) in enumerate(zip(self.selected, w.card_rects(box["cards"], len(self.selected)))):
            w.draw_driver_card(self.scene, frame, slot, rect, self.text, f"card{i}")
        self.rows = w.draw_leaderboard(self.scene, frame, box["board"], self.text, self.selected, self.board_view, self._chances(frame))
        self.seek_bar = w.draw_timeline(self.scene, self.frame, box["timeline"], self.text)
        self.buttons = w.draw_transport(box["transport"], self.paused, SPEEDS[self.speed_idx], self.text, self.mouse)
        self.text.draw()
        t.draw_scanlines(self.width, self.height)

    def _chances(self, frame: int) -> dict[int, dict]:
        if self.advisor is None or self.board_view != "chances":
            return {}
        forecast = self.advisor.forecast(*self.scene.completed_lap(frame))
        return forecast.chances if forecast else {}

    def _next_view(self) -> None:
        # Here a sprint has no chances to show, the model only knows races
        views = [view for view in w.LEADERBOARD_VIEWS if view != "chances" or self.advisor is not None]
        self.board_view = views[(views.index(self.board_view) + 1) % len(views)]

    def on_update(self, delta_time: float) -> None:
        self.motion.tick(delta_time)
        if self.paused:
            return
        # Here the clock advances in replay frames, speed is a multiple of real time
        self.frame += delta_time * REPLAY_HZ * SPEEDS[self.speed_idx]
        if self.frame >= self.scene.n_frames - 1:
            self.frame = self.scene.n_frames - 1
            self.paused = True

    def _seek(self, seconds: float) -> None:
        self.frame = min(max(self.frame + seconds * REPLAY_HZ, 0), self.scene.n_frames - 1)

    def _act(self, action: str, step: float = SEEK_S) -> None:
        # Here keyboard and playback buttons share the same actions
        match action:
            case "play":
                self.paused = not self.paused
            case "back":
                self._seek(-step)
            case "forward":
                self._seek(step)
            case "faster":
                self.speed_idx = min(self.speed_idx + 1, len(SPEEDS) - 1)
            case "slower":
                self.speed_idx = max(self.speed_idx - 1, 0)
            case "restart":
                self.frame, self.paused = 0.0, False

    def on_key_press(self, symbol: int, modifiers: int) -> None:
        step = BIG_SEEK_S if modifiers & arcade.key.MOD_SHIFT else SEEK_S
        if symbol in KEY_ACTIONS:
            self._act(KEY_ACTIONS[symbol], step)
        elif symbol == arcade.key.G:
            self._next_view()
        elif symbol == arcade.key.S and self.advisor is not None:
            self.strategy_on = not self.strategy_on
        elif symbol == arcade.key.ESCAPE:
            self.close()

    def on_close(self) -> None:
        if self.advisor is not None:
            self.advisor.close()
        super().on_close()

    def _seek_to(self, x: float) -> None:
        bar = self.seek_bar
        if bar is not None:
            share = min(max((x - bar.left) / bar.width, 0), 1)
            self.frame = share * (self.scene.n_frames - 1)

    def on_mouse_press(self, x: int, y: int, button: int, modifiers: int) -> None:
        # Here a click on the timeline seeks, on a playback button acts, on a leaderboard row toggles that driver card
        if self._on_bar(x, y):
            self._seek_to(x)
            return
        for rect, action in self.buttons:
            if rect.point_in_rect((x, y)):
                self._act(action)
                return
        for row, slot in self.rows:
            if row.point_in_rect((x, y)):
                if slot in self.selected:
                    self.selected.remove(slot)
                else:
                    self.selected = (self.selected + [slot])[-MAX_SELECTED:]
                return

    def _on_bar(self, x: float, y: float) -> bool:
        # The bar is thin, I accept clicks a few pixels around it
        bar = self.seek_bar
        return bar is not None and bar.left <= x <= bar.right and bar.bottom - 8 <= y <= bar.top + 8

    def on_mouse_motion(self, x: int, y: int, dx: int, dy: int) -> None:
        self.mouse = (x, y)

    def on_mouse_drag(self, x: int, y: int, dx: int, dy: int, buttons: int, modifiers: int) -> None:
        if self._on_bar(x, y):
            self._seek_to(x)
