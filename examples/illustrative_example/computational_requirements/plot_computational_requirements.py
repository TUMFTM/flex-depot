"""
Computational-requirements figure of the illustrative example.

Two panels in the shared paper style:
  (a) per-step time vs. MPC horizon length (S2 and S3)
  (b) per-step time vs. flexibility scaling factor k (S3)

Each solver gets its own colour; the median is drawn with a P5-P95 band and the
maximum as a marker. Total per-step time and solver-reported time are drawn as
distinct line styles. The model size (variables in panel a, integer variables in
panel b) is shown on a secondary axis.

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
    FULL_WIDTH_MM,
    MM_TO_INCH,
    apply_paper_style,
)

# Per-solver colours (TUM palette).
SOLVER_COLORS = {"highs": "#0065BD", "gurobi": "#E37222", "cbc": "#A2AD00"}
SCENARIO_MARKERS = {"s2": "s", "s3": "o"}

HORIZON_SUMMARY = RESULTS_ROOT / "horizon_sweep" / "horizon_sweep_summary.csv"
FLEX_SUMMARY = RESULTS_ROOT / "flexibility_scaling" / "flexibility_scaling_summary.csv"


def _plot_time_series(ax, df: pd.DataFrame, xcol: str, *, color: str, marker: str, label: str) -> None:
    """Median total time with P5-P95 band + max markers, plus the solver-time median."""
    df = df.sort_values(xcol)
    x = df[xcol].to_numpy()
    ax.fill_between(x, df["total_p5_s"], df["total_p95_s"], color=color, alpha=0.15, linewidth=0)
    ax.plot(x, df["total_median_s"], color=color, marker=marker, markersize=3.5, linewidth=1.2, label=label)
    ax.plot(x, df["total_max_s"], color=color, marker="x", markersize=4, linestyle="none", alpha=0.8)
    if "solve_median_s" in df.columns:
        ax.plot(x, df["solve_median_s"], color=color, linestyle=":", linewidth=1.0, alpha=0.7)


def _secondary_size_axis(ax, df: pd.DataFrame, xcol: str, sizecol: str, ylabel: str) -> None:
    """Draw the median model size on a secondary y-axis (one neutral grey line)."""
    if sizecol not in df.columns:
        return
    agg = df.groupby(xcol)[sizecol].median().sort_index()
    ax2 = ax.twinx()
    ax2.plot(agg.index, agg.to_numpy(), color="#6A757E", linestyle="--", linewidth=0.8)
    ax2.set_ylabel(ylabel, color="#6A757E")
    ax2.tick_params(axis="y", labelcolor="#6A757E")


def _panel_horizon(ax, horizon: pd.DataFrame) -> None:
    for scenario in sorted(horizon["scenario"].unique()):
        for solver in sorted(horizon["solver"].unique()):
            sub = horizon[(horizon["scenario"] == scenario) & (horizon["solver"] == solver)]
            if sub.empty:
                continue
            _plot_time_series(
                ax,
                sub,
                "horizon_hours",
                color=SOLVER_COLORS.get(solver, "#333333"),
                marker=SCENARIO_MARKERS.get(scenario, "o"),
                label=f"{scenario.upper()} / {solver}",
            )
    ax.set_xlabel("MPC horizon [h]")
    ax.set_ylabel("Time per step [s]")
    ax.set_title("(a) Horizon sweep")
    ax.legend(fontsize=6, frameon=False)
    _secondary_size_axis(ax, horizon, "horizon_hours", "n_variables_median", "Variables (median)")


def _panel_flexibility(ax, flex: pd.DataFrame) -> None:
    for solver in sorted(flex["solver"].unique()):
        sub = flex[flex["solver"] == solver]
        if sub.empty:
            continue
        _plot_time_series(
            ax,
            sub,
            "factor",
            color=SOLVER_COLORS.get(solver, "#333333"),
            marker="o",
            label=f"S3 / {solver}",
        )
    ax.set_xlabel("Flexibility scale factor k")
    ax.set_ylabel("Time per step [s]")
    ax.set_title("(b) Flexibility scaling")
    ax.legend(fontsize=6, frameon=False)
    _secondary_size_axis(ax, flex, "factor", "n_integer_median", "Integer vars (median)")


def main() -> int:
    apply_paper_style()
    have_horizon = HORIZON_SUMMARY.exists()
    have_flex = FLEX_SUMMARY.exists()
    if not (have_horizon or have_flex):
        print(f"No summary CSVs found under {RESULTS_ROOT}. Run the sweeps first.")
        return 1

    width_in = FULL_WIDTH_MM * MM_TO_INCH
    fig, axes = plt.subplots(1, 2, figsize=(width_in, width_in * 0.42))

    if have_horizon:
        _panel_horizon(axes[0], pd.read_csv(HORIZON_SUMMARY))
    else:
        axes[0].set_axis_off()
    if have_flex:
        _panel_flexibility(axes[1], pd.read_csv(FLEX_SUMMARY))
    else:
        axes[1].set_axis_off()

    fig.tight_layout()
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
