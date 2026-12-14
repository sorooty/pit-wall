"""Small animations: values that glide to their target, and flashes when something changes."""

import math

GLIDE = 9.0  # per second, most of the way is done in a quarter of a second
FADE = 1.0  # per second, a flash lasts one second


class Motion:
    """Animated numbers kept by key between frames."""

    def __init__(self) -> None:
        self.clock = 0.0
        self._now: dict[str, float] = {}
        self._target: dict[str, float] = {}
        self._seen: dict[str, object] = {}
        self._flash: dict[str, float] = {}

    def to(self, key: str, target: float, start: float = 0.0) -> float:
        """Value to draw this frame, it begins at start the first time then glides to target."""
        self._target[key] = target
        return self._now.setdefault(key, start)

    def flash(self, key: str, value: object) -> float:
        """1 right after value changed, then fades to 0. No flash the first time."""
        if self._seen.setdefault(key, value) != value:
            self._seen[key], self._flash[key] = value, 1.0
        return self._flash.get(key, 0.0)

    def tick(self, delta_time: float) -> None:
        """Move everything by delta_time seconds."""
        self.clock += delta_time
        share = 1 - math.exp(-GLIDE * delta_time)
        for key, target in self._target.items():
            gap = target - self._now[key]
            self._now[key] = target if abs(gap) < 0.002 else self._now[key] + gap * share
        lost = FADE * delta_time
        self._flash = {key: left - lost for key, left in self._flash.items() if left > lost}
