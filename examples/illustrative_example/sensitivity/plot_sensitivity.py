"""
Four-panel sensitivity figure for the illustrative example (170 mm full page).

Each panel sweeps one parameter of the S3 configuration (DA+ID+FCR, bidirectional)
and shows the relative deviation of the gross-profit advantage over the static-price
reference S0, delta(x) = advantage(x)/advantage(S3) - 1, in percent. The dashed
reference marks the S3 baseline (delta = 0):

  (a) charging/discharging efficiency eta
  (b) battery-cycling cost
  (c) day-ahead forecast-error level k = sigma / RMSE_naive
  (d) intraday forecast-error level k = sigma / RMSE_naive

For the stochastic forecast panels (c, d) the line is the mean over seeds and the
shaded band the seed min-max range; the null-skill forecast (k = 1) is marked.
Every panel shares the same S3 baseline, so the four sweeps are directly comparable.

Style and palette are shared via figure_style.py.

Requires the optional plotting dependency:  pip install -e .[paper]

Usage:
    python examples/illustrative_example/sensitivity/plot_sensitivity.py [sensitivity.csv]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    import matplotlib.pyplot as plt
    from figure_style import (
        BASE_FONT_PT,
        FULL_WIDTH_MM,
        GRID_KW,
        MARKET_COLORS,
        MM_TO_INCH,
        SMALL_FONT_PT,
        apply_paper_style,
    )
except ImportError:
    sys.exit("matplotlib is required for the figure scripts: pip install -e .[paper]")

NEUTRAL_DARK = "#6A757E"  # tum-grey-4, for the technical/economic panels
BASE_X = {"eta": 0.98, "ccyc": 0.02, "kda": 0.0, "kid": 0.0}

# (param, color, x-label, mark-null-skill?)
PANELS = [
    ("eta", NEUTRAL_DARK, "Charging/discharging efficiency $\\eta$", False),
    ("ccyc", NEUTRAL_DARK, "Battery-cycling cost (€/kWh)", False),
    ("kda", MARKET_COLORS["DA"], "DA forecast-error level $k=\\sigma/\\mathrm{RMSE_{naive}}$", True),
    ("kid", MARKET_COLORS["ID"], "ID forecast-error level $k=\\sigma/\\mathrm{RMSE_{naive}}$", True),
]


def _plot_panel(ax, df: pd.DataFrame, param: str, color: str, xlabel: str, mark_null: bool) -> None:
    sub = df[df["param"] == param]
    agg = sub.groupby("x")["delta_pct"].agg(["mean", "min", "max"]).sort_index()
    x = agg.index.to_numpy()

    has_band = (agg["max"] - agg["min"]).abs().to_numpy().sum() > 0
    if has_band:
        ax.fill_between(x, agg["min"], agg["max"], color=color, alpha=0.18, linewidth=0)
    ax.plot(x, agg["mean"], color=color, lw=1.2, marker="o", ms=2.8, zorder=4)

    # S3 baseline reference (delta = 0 at the base parameter value).
    ax.axhline(0.0, color="black", lw=0.5)
    ax.axvline(BASE_X[param], color="black", lw=0.7, ls="--", zorder=2)
    ax.annotate(
        "S3",
        (BASE_X[param], 0.0),
        textcoords="offset points",
        xytext=(3, 3),
        fontsize=SMALL_FONT_PT,
        ha="left",
        va="bottom",
    )
    if mark_null:
        ax.annotate(
            "null-skill ($k=1$)",
            (1.0, float(agg["mean"].loc[1.0])),
            textcoords="offset points",
            xytext=(-3, -2),
            fontsize=SMALL_FONT_PT,
            ha="right",
            va="top",
        )

    ax.set_xlabel(xlabel)
    ax.grid(**GRID_KW)
    ax.set_axisbelow(True)


def main() -> int:
    default = sorted(Path("results/batches").glob("configs__*/sensitivity.csv"), reverse=True)
    if len(sys.argv) > 1:
        csv_path = Path(sys.argv[1])
    elif default:
        csv_path = default[0]
    else:
        print(
            "ERROR: no sensitivity.csv given and none found under results/batches/configs__*/",
            file=sys.stderr,
        )
        return 1
    if not csv_path.exists():
        print(f"ERROR: sensitivity table not found: {csv_path} (run aggregate first)", file=sys.stderr)
        return 1

    df = pd.read_csv(csv_path)

    apply_paper_style()
    fig, axes = plt.subplots(2, 2, figsize=(FULL_WIDTH_MM * MM_TO_INCH, 110 * MM_TO_INCH))
    for ax, (param, color, xlabel, mark_null), tag in zip(axes.flat, PANELS, ("(a)", "(b)", "(c)", "(d)")):
        _plot_panel(ax, df, param, color, xlabel, mark_null)
        ax.set_title(tag, fontsize=BASE_FONT_PT, loc="left", fontweight="bold")
    for ax in axes[:, 0]:
        ax.set_ylabel("Relative advantage deviation\nfrom baseline S3 (%)")

    fig.tight_layout(w_pad=1.2, h_pad=1.4)

    fig_dir = csv_path.parent / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    failed = False
    for ext in ("pdf", "svg", "png"):
        out = fig_dir / f"sensitivity.{ext}"
        try:
            fig.savefig(out)
            print(f"saved -> {out}")
        except PermissionError:
            print(f"ERROR: cannot write {out} (file open in another program?)", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
