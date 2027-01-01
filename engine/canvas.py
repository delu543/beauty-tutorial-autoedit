"""Layout and cadence belong to the project, never mutable module globals."""

from dataclasses import dataclass
from fractions import Fraction

from .paths import require


@dataclass(frozen=True)
class Canvas:
    aspect: str = "16:9"
    fps: int = 25

    def __post_init__(self):
        require(
            self.aspect in ("16:9", "9:16") and type(self.fps) is int and self.fps in (25, 30),
            "Choose 16:9 or 9:16, 25 or 30 fps",
        )

    @property
    def vertical(self):
        return self.aspect == "9:16"

    @property
    def size(self):
        return (2160, 3840) if self.vertical else (3840, 2160)

    @property
    def width(self):
        return self.size[0]

    @property
    def height(self):
        return self.size[1]

    def at(self, long_edge):
        return (
            (long_edge * 9 // 16, long_edge) if self.vertical else (long_edge, long_edge * 9 // 16)
        )


def suggest(track):
    sides = track.get("side_data_list", [])
    rotation = next(
        (s["rotation"] for s in sides if "rotation" in s), track.get("tags", {}).get("rotate", 0)
    )
    w, h = track["width"], track["height"]
    if round(float(rotation) / 90) % 2:
        w, h = h, w

    def rate(key):
        try:
            return float(Fraction(track.get(key, "0")))
        except (TypeError, ValueError, ZeroDivisionError):
            return 0

    avg, base = rate("avg_frame_rate"), rate("r_frame_rate")
    cadence = avg or base
    fps = (
        30
        if cadence
        and min(abs(cadence - x) for x in (30, 60, 120))
        < min(abs(cadence - x) for x in (25, 50, 100))
        else 25
    )
    return dict(
        aspect="9:16" if h > w else "16:9",
        fps=fps,
        rotation=rotation,
        variable_rate_hint=abs(avg - base) > 0.01,
    )
