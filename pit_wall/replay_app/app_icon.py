"""Application icon: red PW over a chequered flag, pixel art like the rest of the window."""

import ctypes
import sys

import numpy as np
import pyglet
from PIL import Image

# One character per pixel: R red letters, W and B flag squares, . background, space outside the rounded corners
PIXELS = [
    " .............. ",
    "................",
    ".RRRR...RR...RR.",
    ".RR.RR..RR...RR.",
    ".RR.RR..RR...RR.",
    ".RRRR...RR.R.RR.",
    ".RR.....RR.R.RR.",
    ".RR.....RRRRRRR.",
    ".RR.....RRR.RRR.",
    ".RR......R...R..",
    "................",
    "WWBBWWBBWWBBWWBB",
    "WWBBWWBBWWBBWWBB",
    "BBWWBBWWBBWWBBWW",
    "BBWWBBWWBBWWBBWW",
    " BWWBBWWBBWWBBW ",
]
COLOURS = {
    "R": (255, 30, 20, 255), "W": (240, 244, 255, 255), "B": (24, 30, 54, 255), ".": (10, 13, 28, 255), " ": (0, 0, 0, 0),
}
SIZES = [16, 32, 48, 64, 256]
APP_ID = "Sensey.PitWall.Replay"


def icon_image(size: int) -> Image.Image:
    """Icon at a given size in pixels, square pixels stay sharp."""
    grid = np.array([[COLOURS[pixel] for pixel in row] for row in PIXELS], dtype=np.uint8)
    return Image.fromarray(grid, "RGBA").resize((size, size), Image.Resampling.NEAREST)


def set_app_icon(window: pyglet.window.Window) -> None:
    """Show the icon in the title bar and the taskbar."""
    images = []
    for size in SIZES:
        # Pyglet reads rows from the bottom, the negative pitch says mine start at the top
        images.append(pyglet.image.ImageData(size, size, "RGBA", icon_image(size).tobytes(), pitch=-4 * size))
    window.set_icon(*images)


def claim_taskbar() -> None:
    """Give the app its own taskbar button on Windows, otherwise it is grouped under Python. Call before the window opens."""
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
