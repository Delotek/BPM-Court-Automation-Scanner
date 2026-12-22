"""Central responsive-scaling engine for the GUI."""

from __future__ import annotations

from typing import Sequence

# Reference design window. Values in theme.py and the widgets were
# authored at this size.
REFERENCE_WIDTH = 1440
REFERENCE_HEIGHT = 900

SCALE_MIN = 0.72
_MAX_SCALE = 1.0

def scale_px(px: float, scale: float = 1.0) -> int:
    """Scale an authored pixel value, keeping at least 1px."""
    if px == 0:
        return 0
    return max(1, round(px * scale))


def scale_pt(pt: float, scale: float) -> float:
    """Scale an authored point size (fonts). Qt accepts fractional pt."""
    return round(pt * scale, 2)


def compute_ui_scale(screen, window_size=None) -> float:
    """Compute the UI scale for a screen and a window size.

    ``screen`` is a QScreen (or anything exposing a geometry()/size()
    via duck typing; ``None`` means "use the reference baseline").
    ``window_size`` is a QSize-like object with width()/height().
    """
    width = window_size.width() if window_size is not None else REFERENCE_WIDTH
    height = window_size.height() if window_size is not None else REFERENCE_HEIGHT

    screen_w = REFERENCE_WIDTH
    screen_h = REFERENCE_HEIGHT
    if screen is not None:
        geometry = getattr(screen, "availableGeometry", None)
        if geometry is None:
            geometry = screen.geometry
        geo = geometry()
        screen_w = geo.width()
        screen_h = geo.height()

    # The window should never be asked to exceed its screen; scale against
    # the more constraining of window size and available screen size so a
    # maximized window on a small laptop still compresses.
    eff_w = min(width, screen_w)
    eff_h = min(height, screen_h)

    limiting_ratio = min(
        eff_w / REFERENCE_WIDTH,
        eff_h / REFERENCE_HEIGHT,
    )
    scale = 1.0 + (limiting_ratio - 1.0) * 0.9
    return max(SCALE_MIN, min(_MAX_SCALE, scale))


def scale_margins(margins: Sequence[int], scale: float) -> tuple[int, int, int, int]:
    """Scale a (left, top, right, bottom) margin tuple."""
    left, top, right, bottom = margins
    return (
        scale_px(left, scale),
        scale_px(top, scale),
        scale_px(right, scale),
        scale_px(bottom, scale),
    )
