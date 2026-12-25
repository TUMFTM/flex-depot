"""Figure: aggregate depot schedule decomposed into individual-vehicle profiles.

Reads the disaggregation outputs written by ``disaggregate.py``
(``tracking.csv`` and ``per_vehicle_dispatch.csv``) and renders a three-panel,
170 mm full-page figure:

  (a) the aggregate depot net-power schedule and the summed disaggregated vehicle
      deliveries (they coincide; the maximum tracking deviation is annotated),
  (b) the per-vehicle charge (positive) / discharge (negative) power stack, whose
      envelope reconstructs the aggregate schedule,
  (c) the per-vehicle state of charge, each staying within [0, 100 %].

FCR-active and imbalance-fallback steps are shaded so the reconstruction can be
read during reserve activation and fallback operation specifically.

Style and palette are shared via ``figure_style.py``.

Requires the optional plotting dependency:  pip install -e .[paper]

Usage::

    python examples/illustrative_example/disaggregation/plot_disaggregation.py
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
except ImportError as exc:  # pragma: no cover - optional dependency
    raise SystemExit("matplotlib is required: pip install -e .[paper]") from exc

from figure_style import (
    BAND_GRAY,
    BASE_FONT_PT,
    FULL_WIDTH_MM,
    GRID_KW,
    MARKET_COLORS,
    MM_TO_INCH,
    apply_paper_style,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_RESULT_DIR = PROJECT_ROOT / "results" / "illustrative_example" / "disaggregation"
DEFAULT_SETTINGS = PROJECT_ROOT / "src" / "flex_dep_opt" / "config" / "settings_quickstart.toml"

LOCAL_TZ = "Europe/Berlin"
FCR_SHADE = MARKET_COLORS["FCR"]  # olive green, matches the detail figure's FCR shading
FCR_SHADE_ALPHA = 0.18
FALLBACK_SHADE = "#999999"  # gray (fees & imbalance)
FALLBACK_SHADE_ALPHA = 0.30
REFERENCE_PEAK_COLOR = "#444444"


def _reference_peak_kw(settings_path: Path = DEFAULT_SETTINGS) -> float | None:
    """Return the net-tariff reference peak (kW) the dispatch stays within, if set."""
    try:
        with settings_path.open("rb") as handle:
            settings = tomllib.load(handle)
        return float(settings["optimization"]["net_tariff"]["reference_peak_kw"])
    except (OSError, KeyError, TypeError, ValueError):
        return None


def _contiguous_spans(times: pd.DatetimeIndex, mask: np.ndarray) -> list[tuple]:
    """Return (start, end) timestamp spans for each contiguous run of True."""
    spans = []
    start = None
    step = times[1] - times[0] if len(times) > 1 else pd.Timedelta("15min")
    for i, flag in enumerate(mask):
        if flag and start is None:
            start = times[i]
        if (not flag or i == len(mask) - 1) and start is not None:
            end = times[i] + step if flag else times[i]
            spans.append((start, end))
            start = None
    return spans


def _connected_runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Return inclusive (start, end) index pairs for each contiguous run of True."""
    runs = []
    start = None
    for i, flag in enumerate(mask):
        if flag and start is None:
            start = i
        if start is not None and (not flag or i == len(mask) - 1):
            runs.append((start, i if flag else i - 1))
            start = None
    return runs


def _draw_reference_peak(ax, value: float | None) -> None:
    """Draw the symmetric reference-peak power limit on an axis."""
    if value is None:
        return
    for sign in (1.0, -1.0):
        ax.axhline(sign * value, color=REFERENCE_PEAK_COLOR, linewidth=0.8, linestyle=(0, (5, 4)))


def _shade_regimes(ax, times: pd.DatetimeIndex, tracking: pd.DataFrame) -> None:
    """Shade FCR-active and fallback step spans on an axis."""
    for start, end in _contiguous_spans(times, (tracking["regime"] == "fcr").to_numpy()):
        ax.axvspan(start, end, color=FCR_SHADE, alpha=FCR_SHADE_ALPHA, linewidth=0)
    for start, end in _contiguous_spans(times, (tracking["regime"] == "fallback").to_numpy()):
        ax.axvspan(start, end, color=FALLBACK_SHADE, alpha=FALLBACK_SHADE_ALPHA, linewidth=0)


def _load(result_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    tracking = pd.read_csv(result_dir / "tracking.csv")
    tracking["time"] = pd.to_datetime(tracking["time"], utc=True).dt.tz_convert(LOCAL_TZ)
    per_vehicle = pd.read_csv(result_dir / "per_vehicle_dispatch.csv")
    per_vehicle["time"] = pd.to_datetime(per_vehicle["time"], utc=True).dt.tz_convert(LOCAL_TZ)
    return tracking, per_vehicle


def make_figure(result_dir: Path = DEFAULT_RESULT_DIR) -> "plt.Figure":
    """Build the three-panel disaggregation figure."""
    apply_paper_style()
    tracking, per_vehicle = _load(result_dir)
    times = pd.DatetimeIndex(tracking["time"])

    vehicles = sorted(per_vehicle["vehicle_id"].unique())
    colors = plt.cm.tab20(np.linspace(0, 1, len(vehicles)))
    color_of = dict(zip(vehicles, colors))

    # Per-vehicle power (net, charge, discharge) and SoC pivoted onto the grid.
    net = per_vehicle.pivot_table(index="time", columns="vehicle_id", values="p_net_kw").reindex(times)
    soc = per_vehicle.pivot_table(index="time", columns="vehicle_id", values="soc").reindex(times)

    fig, (ax_track, ax_power, ax_soc) = plt.subplots(
        3, 1, sharex=True, figsize=(FULL_WIDTH_MM * MM_TO_INCH, 150 * MM_TO_INCH)
    )

    # (a) Aggregate schedule vs. summed disaggregated deliveries.
    _shade_regimes(ax_track, times, tracking)
    ax_track.plot(
        times, tracking["p_net_ref_kw"], color="black", linewidth=1.1, label="Aggregate depot schedule"
    )
    ax_track.plot(
        times,
        tracking["p_disagg_kw"],
        color=MARKET_COLORS["DA"],
        linewidth=1.1,
        linestyle=(0, (4, 3)),
        label="Sum of disaggregated vehicles",
    )
    reference_peak = _reference_peak_kw()
    _draw_reference_peak(ax_track, reference_peak)
    ax_track.set_ylabel("Power (kW)")

    # (b) Per-vehicle charge (+) / discharge (-) power stack.
    _shade_regimes(ax_power, times, tracking)
    charge = net.clip(lower=0.0).fillna(0.0)
    discharge = net.clip(upper=0.0).fillna(0.0)
    ax_power.stackplot(
        times,
        *[charge[v].to_numpy() for v in vehicles],
        colors=[color_of[v] for v in vehicles],
        linewidth=0,
    )
    ax_power.stackplot(
        times,
        *[discharge[v].to_numpy() for v in vehicles],
        colors=[color_of[v] for v in vehicles],
        linewidth=0,
    )
    ax_power.axhline(0.0, color="black", linewidth=0.4)
    _draw_reference_peak(ax_power, reference_peak)
    ax_power.set_ylabel("Vehicle power (kW)")

    # (c) Per-vehicle state of charge, with markers at true arrivals/departures.
    _shade_regimes(ax_soc, times, tracking)
    ax_soc.axhspan(0.0, 100.0, color=BAND_GRAY, alpha=0.25, linewidth=0)
    times_arr = np.asarray(times)
    for v in vehicles:
        series = soc[v].to_numpy() * 100.0
        ax_soc.plot(times, series, color=color_of[v], linewidth=0.8)
        for i0, i1 in _connected_runs(~np.isnan(series)):
            if i0 > 0:  # a gap precedes this session -> a real depot arrival
                ax_soc.plot(
                    times_arr[i0],
                    series[i0],
                    marker="o",
                    markersize=3.2,
                    color=color_of[v],
                    linestyle="none",
                    zorder=5,
                )
            if i1 < len(series) - 1:  # session ends before the window -> a real departure
                ax_soc.plot(
                    times_arr[i1],
                    series[i1],
                    marker="o",
                    markersize=3.4,
                    markerfacecolor="white",
                    markeredgecolor=color_of[v],
                    markeredgewidth=0.9,
                    linestyle="none",
                    zorder=5,
                )
    ax_soc.set_ylim(-3, 103)
    ax_soc.set_ylabel("SoC (%)")
    ax_soc.set_xlabel(f"Time ({LOCAL_TZ})")
    ax_soc.xaxis.set_major_locator(mdates.DayLocator(tz=LOCAL_TZ))
    ax_soc.xaxis.set_major_formatter(mdates.DateFormatter("%a %d.%m.", tz=LOCAL_TZ))

    for ax, label in zip((ax_track, ax_power, ax_soc), ("(a)", "(b)", "(c)")):
        ax.grid(**GRID_KW)
        ax.set_axisbelow(True)
        ax.set_title(label, fontsize=BASE_FONT_PT, loc="left", y=1.0, fontweight="bold")

    ax_soc.set_xlim(times[0], times[-1])

    # One combined legend above all panels (meaning entries first, then the
    # per-vehicle colour key), matching the detail figure's layout.
    marker_style = {"marker": "o", "linestyle": "none", "markersize": 4, "color": "0.35"}
    departure_handle = plt.Line2D(
        [],
        [],
        markerfacecolor="white",
        markeredgecolor="0.35",
        markeredgewidth=0.9,
        label="Departure",
        **marker_style,
    )
    arrival_handle = plt.Line2D([], [], label="Arrival", **marker_style)
    # Column-major order (matplotlib fills down each column): paired entries sit
    # one above the other, with a blank slot below "Reference peak".
    blank = Patch(facecolor="none", edgecolor="none", label="")
    meaning_handles = [
        plt.Line2D([], [], color="black", linewidth=1.1, label="Aggregate depot schedule"),
        plt.Line2D(
            [],
            [],
            color=MARKET_COLORS["DA"],
            linewidth=1.1,
            linestyle=(0, (4, 3)),
            label="Sum of disaggregated vehicles",
        ),
        plt.Line2D(
            [],
            [],
            color=REFERENCE_PEAK_COLOR,
            linewidth=0.8,
            linestyle=(0, (5, 4)),
            label="Reference peak (=grid limit)",
        ),
        blank,
        Patch(facecolor=FALLBACK_SHADE, alpha=FALLBACK_SHADE_ALPHA, label="Imbalance fallback"),
        Patch(facecolor=FCR_SHADE, alpha=FCR_SHADE_ALPHA, label="FCR activation"),
        departure_handle,
        arrival_handle,
    ]
    vehicle_handles = [Patch(facecolor=color_of[v], label=str(v)) for v in vehicles]

    # Both legends expand across the full figure width, matching the detail figure.
    meaning_legend = fig.legend(
        handles=meaning_handles,
        loc="lower left",
        bbox_to_anchor=(0.02, 0.935, 0.96, 0.05),
        mode="expand",
        ncol=4,
        frameon=False,
        handlelength=1.8,
        columnspacing=1.2,
        handletextpad=0.5,
    )
    vehicle_x0 = 0.12
    vehicle_legend = fig.legend(
        handles=vehicle_handles,
        loc="lower left",
        bbox_to_anchor=(vehicle_x0, 0.895, 0.86, 0.03),
        mode="expand",
        ncol=len(vehicles),
        frameon=False,
        handlelength=1.0,
        handletextpad=0.4,
        fontsize=7,
    )

    # Align the vehicle row to the meaning legend: equal row spacing above and
    # below it, and the "Vehicle ID" label flush with the handles' left edge.
    inv = fig.transFigure.inverted()

    def _box(artist):
        return inv.transform(artist.get_window_extent())

    fig.canvas.draw()
    row_top_y = _box(meaning_legend.get_texts()[0])[:, 1].mean()
    row_bottom_y = _box(meaning_legend.get_texts()[1])[:, 1].mean()
    row_gap = row_top_y - row_bottom_y
    swatch_y = _box(vehicle_legend.legend_handles[0])[:, 1].mean()
    new_y0 = 0.895 + (row_bottom_y - row_gap - swatch_y)
    vehicle_legend.set_bbox_to_anchor((vehicle_x0, new_y0, 0.86, 0.03), transform=fig.transFigure)

    fig.canvas.draw()
    swatch_box = _box(vehicle_legend.legend_handles[0])
    handle_pad = swatch_box[:, 0].min() - vehicle_x0  # legend's internal left padding
    fig.text(
        0.02 + handle_pad,
        swatch_box[:, 1].mean(),
        "Vehicle ID",
        fontsize=7,
        va="center",
        ha="left",
    )

    fig.align_ylabels((ax_track, ax_power, ax_soc))
    # Raise the panels toward the legend so the white gap below it matches the
    # detail figure (~6.4 mm); the legends stay pinned near the figure top.
    fig.tight_layout(rect=(0.0, 0.0, 1.0, 0.9235))
    return fig


def main() -> int:
    result_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_RESULT_DIR
    fig = make_figure(result_dir)
    fig_dir = result_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    failed = False
    for ext in ("pdf", "svg", "png"):
        out = fig_dir / f"disaggregation_4day.{ext}"
        try:
            fig.savefig(out, dpi=300)
            print(f"saved -> {out}")
        except PermissionError:
            print(f"ERROR: cannot write {out} (file open in another program?)", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
