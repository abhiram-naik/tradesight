"""Shared chart styling so every figure looks the same and is labelled properly.

Palette: fixed categorical order (never cycled), one-hue sequential, two-hue
diverging with a neutral midpoint. Validated with the dataviz palette checker.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import FuncFormatter, PercentFormatter

CATEGORICAL = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
BLUE, ORANGE, AQUA, YELLOW, MAGENTA, GREEN, VIOLET, RED = CATEGORICAL
NEUTRAL = "#9c9c9c"
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
SEQUENTIAL = LinearSegmentedColormap.from_list("ts_seq", ["#eaf2fc", "#9cc3f0", "#257de0", "#0b3d78"])
DIVERGING = LinearSegmentedColormap.from_list("ts_div", ["#b4282a", "#ec8a8a", "#f2f2f2", "#8fbcee", "#1d5fae"])


def setup() -> None:
    mpl.rcParams.update({
        "figure.figsize": (10, 5), "figure.dpi": 110, "savefig.dpi": 150, "savefig.bbox": "tight",
        "axes.prop_cycle": mpl.cycler(color=CATEGORICAL), "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": "#bdbdbd", "axes.labelcolor": TEXT_2, "axes.titleweight": "bold", "axes.titlesize": 13,
        "axes.titlelocation": "left", "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
        "xtick.color": TEXT_2, "ytick.color": TEXT_2, "lines.linewidth": 2.0, "legend.frameon": False,
        "font.size": 10.5, "text.color": TEXT,
    })


def pct_axis(ax, axis: str = "y", decimals: int = 0) -> None:
    fmt = PercentFormatter(1.0, decimals=decimals)
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(fmt)


def multiple_axis(ax, axis: str = "y") -> None:
    f = FuncFormatter(lambda v, _: f"{v:.0f}x")
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(f)


def source_note(fig, text: str = "Source: Yahoo Finance via yfinance (adjusted close, total return), "
                                 "FRED DTB3. Hypothetical portfolio; past returns do not predict future returns.") -> None:
    fig.text(0.0, -0.02, text, fontsize=8, color=TEXT_2, ha="left", va="top")


def save(fig, name: str, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{name}.png"
    fig.savefig(p)
    return p
