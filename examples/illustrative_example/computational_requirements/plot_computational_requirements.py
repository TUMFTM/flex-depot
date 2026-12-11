"""
Computational-requirements figure of the illustrative example.

Two panels in the shared paper style:
  (a) per-step time vs. MPC horizon length (S2 and S3)
  (b) per-step time vs. flexibility scaling factor gamma (S3)

Each solver gets its own colour and each scenario its own marker. For every
series the median total per-step time is drawn as a solid line with a P5-P95
band. The model size is not a measured series but a deterministic function of
the x variable, so it is shown as a secondary *top* x-axis that relabels the
same tick positions in model terms (variable count in panel a, FCR bid integer
range in blocks in panel b) — no competing right-hand y-axis is needed.

Panel (b) uses a broken y-axis: a HiGHS outlier at gamma=10 (median ~9 s, P95 ~70 s)
would otherwise flatten every other point onto the zero line. The lower segment
resolves the medians, the upper segment keeps the P5-P95 band visible.

Reads the summary CSVs produced by `run_horizon_sweep.py` and
`run_flexibility_scaling.py` and writes the figure as PDF and PNG.

Usage:
    python examples/illustrative_example/computational_requirements/plot_computational_requirements.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from _common import FIGURES_DIR, RESULTS_ROOT

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib.pyplot as plt  # noqa: E402 - after the sys.path insert for figure_style
from figure_style import (  # noqa: E402
    BASE_FONT_PT,
    FULL_WIDTH_MM,
    GRID_KW,
    MM_TO_INCH,
    SMALL_FONT_PT,
    apply_paper_style,
)
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

# Per-solver colours (TUM palette) and display names.
SOLVER_COLORS = {"highs": "#0065BD", "gurobi": "#E37222", "cbc": "#A2AD00"}
SOLVER_LABELS = {"highs": "HiGHS", "gurobi": "Gurobi", "cbc": "CBC"}
SCENARIO_MARKERS = {"s2": "s", "s3": "o"}
SIZE_COLOR = "#6A757E"  # tum-grey-4, reserved for the model-size top axis

HORIZON_SUMMARY = RESULTS_ROOT / "horizon_sweep" / "horizon_sweep_summary.csv"
FLEX_SUMMARY = RESULTS_ROOT / "flexibility_scaling" / "flexibility_scaling_summary.csv"


def _draw_series(ax, df: pd.DataFrame, xcol: str, *, color: str, marker: str, label: str | None) -> None:
    """Median total per-step time with a P5-P95 band.

    Drawn identically on every axis it is called with so it can be layered onto
    both halves of a broken axis (the axis y-limits do the clipping).
    """
    df = df.sort_values(xcol)
    x = df[xcol].to_numpy()
    ax.fill_between(x, df["total_p5_s"], df["total_p95_s"], color=color, alpha=0.15, linewidth=0)
    ax.plot(x, df["total_median_s"], color=color, marker=marker, markersize=3.5, linewidth=1.2, label=label)


def _size_top_axis(ax, positions, labels, xlabel: str) -> None:
    """Relabel the same x positions in model-size terms on a secondary top axis.

    The model size is a deterministic function of the x variable (horizon or
    flexibility scale factor gamma), so it belongs on the axis, not on a
    competing data series.
    """
    ax2 = ax.twiny()
    ax2.set_xlim(ax.get_xlim())
    ax2.set_xticks(list(positions))
    ax2.set_xticklabels([str(label) for label in labels])
    ax2.set_xlabel(xlabel, color=SIZE_COLOR, fontsize=7)
    ax2.tick_params(axis="x", colors=SIZE_COLOR, labelsize=7, length=2)
    for spine in ax2.spines.values():
        spine.set_color(SIZE_COLOR)


def _panel_horizon(ax, horizon: pd.DataFrame) -> None:
    for scenario in sorted(horizon["scenario"].unique()):
        for solver in sorted(horizon["solver"].unique()):
            sub = horizon[(horizon["scenario"] == scenario) & (horizon["solver"] == solver)]
            if sub.empty:
                continue
            _draw_series(
                ax,
                sub,
                "horizon_hours",
                color=SOLVER_COLORS.get(solver, "#333333"),
                marker=SCENARIO_MARKERS.get(scenario, "o"),
                label=f"{scenario.upper()} / {SOLVER_LABELS.get(solver, solver)}",
            )
    ax.set_xlabel("MPC horizon [h]")
    ax.set_ylabel("Time per step [s]")
    ax.set_ylim(bottom=0)
    ax.grid(**GRID_KW)
    ax.set_axisbelow(True)
    ax.legend(fontsize=SMALL_FONT_PT, frameon=False, loc="upper left")

    # Top axis: model size (variables) for the richest scenario (S3), a
    # deterministic function of the horizon.
    s3 = (
        horizon[horizon["scenario"] == "s3"]
        .groupby("horizon_hours")["n_variables_median"]
        .median()
        .sort_index()
    )
    if not s3.empty:
        labels = [f"{v / 1000:.1f}k" for v in s3.to_numpy()]
        _size_top_axis(ax, s3.index.to_numpy(), labels, "Variables (S3)")


def _panel_flexibility(ax_top, ax_bot, flex: pd.DataFrame) -> None:
    """Flexibility panel on a broken y-axis (ax_top = P95-band tail, ax_bot = medians)."""
    for solver in sorted(flex["solver"].unique()):
        sub = flex[flex["solver"] == solver]
        if sub.empty:
            continue
        color = SOLVER_COLORS.get(solver, "#333333")
        # Lower half carries the legend labels; upper half repeats the same artists.
        _draw_series(
            ax_bot, sub, "factor", color=color, marker="o", label=f"S3 / {SOLVER_LABELS.get(solver, solver)}"
        )
        _draw_series(ax_top, sub, "factor", color=color, marker="o", label=None)

    # Break between the resolved-median region and the P95-band tail. The upper
    # limit tracks the largest P95 (not the extreme max) so the tail segment is
    # filled rather than mostly empty.
    break_lo = float(flex["total_median_s"].max()) * 1.25
    top_hi = float(flex["total_p95_s"].max()) * 1.12
    ax_bot.set_ylim(0, break_lo)
    ax_top.set_ylim(break_lo, top_hi)

    for ax in (ax_top, ax_bot):
        ax.grid(**GRID_KW)
        ax.set_axisbelow(True)

    # Hide the facing spines and draw the diagonal break marks.
    ax_top.spines["bottom"].set_visible(False)
    ax_bot.spines["top"].set_visible(False)
    ax_top.tick_params(axis="x", which="both", bottom=False, labelbottom=False)
    mark = dict(
        marker=[(-1, -0.5), (1, 0.5)],
        markersize=6,
        linestyle="none",
        color="k",
        mec="k",
        mew=0.6,
        clip_on=False,
    )
    ax_top.plot([0, 1], [0, 0], transform=ax_top.transAxes, **mark)
    ax_bot.plot([0, 1], [1, 1], transform=ax_bot.transAxes, **mark)

    ax_bot.set_xlabel(r"Flexibility scale factor $\gamma$")
    ax_bot.set_ylabel("Time per step [s]")
    ax_bot.legend(fontsize=SMALL_FONT_PT, frameon=False, loc="upper left")

    # Top axis: the FCR bid integer range widens with k (the actual MILP
    # difficulty driver); the integer *count* is k-invariant and misleading here.
    if "z_ub_blocks_max" in flex.columns:
        blocks = flex.groupby("factor")["z_ub_blocks_max"].max().sort_index()
        _size_top_axis(
            ax_top, blocks.index.to_numpy(), [int(v) for v in blocks.to_numpy()], "FCR bid range [blocks]"
        )


def _center_broken_ylabel(ax_bot, ax_top, ax_ref) -> None:
    """Centre the broken panel's y-label over the full panel height, aligned with ax_ref."""
    pos_ref = ax_ref.get_position()
    pos_bot = ax_bot.get_position()
    center_fig_y = (pos_ref.y0 + pos_ref.y1) / 2.0
    y_axesfrac = (center_fig_y - pos_bot.y0) / pos_bot.height
    ax_bot.yaxis.set_label_coords(-0.165, y_axesfrac)


def _encoding_legend(fig) -> None:
    """Figure-top key for the per-series encoding shared by both panels."""
    handles = [
        Line2D([0], [0], color="0.3", linewidth=1.2, label="Median total"),
        Patch(facecolor="0.3", alpha=0.15, label="P5–P95 band"),
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        ncol=2,
        fontsize=7,
        frameon=False,
        bbox_to_anchor=(0.5, 1.0),
        columnspacing=1.6,
        handletextpad=0.5,
    )


def main() -> int:
    apply_paper_style()
    have_horizon = HORIZON_SUMMARY.exists()
    have_flex = FLEX_SUMMARY.exists()
    if not (have_horizon or have_flex):
        print(f"No summary CSVs found under {RESULTS_ROOT}. Run the sweeps first.")
        return 1

    width_in = FULL_WIDTH_MM * MM_TO_INCH
    fig = plt.figure(figsize=(width_in, width_in * 0.50))
    gs = fig.add_gridspec(2, 2, height_ratios=[1.0, 2.6], hspace=0.08, wspace=0.26)

    ax_a = fig.add_subplot(gs[:, 0])
    ax_b_top = fig.add_subplot(gs[0, 1])
    ax_b_bot = fig.add_subplot(gs[1, 1], sharex=ax_b_top)

    if have_horizon:
        _panel_horizon(ax_a, pd.read_csv(HORIZON_SUMMARY))
    else:
        ax_a.set_axis_off()
    if have_flex:
        _panel_flexibility(ax_b_top, ax_b_bot, pd.read_csv(FLEX_SUMMARY))
    else:
        ax_b_top.set_axis_off()
        ax_b_bot.set_axis_off()

    _encoding_legend(fig)
    fig.subplots_adjust(left=0.08, right=0.98, top=0.78, bottom=0.11)

    # Panel letters, bold at the top-left of each column (paper convention).
    pos_a = ax_a.get_position()
    pos_bt = ax_b_top.get_position()
    letter_y = 0.885
    fig.text(
        pos_a.x0 - 0.055, letter_y, "(a)", fontweight="bold", fontsize=BASE_FONT_PT, va="center", ha="left"
    )
    fig.text(
        pos_bt.x0 - 0.055, letter_y, "(b)", fontweight="bold", fontsize=BASE_FONT_PT, va="center", ha="left"
    )

    # Lift the broken panel's y-label to the same height as panel (a)'s.
    if have_flex:
        _center_broken_ylabel(ax_b_bot, ax_b_top, ax_a)

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    pdf = FIGURES_DIR / "computational_requirements.pdf"
    png = FIGURES_DIR / "computational_requirements.png"
    fig.savefig(pdf)
    fig.savefig(png, dpi=300)
    plt.close(fig)
    print(f"Wrote {pdf} and {png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
