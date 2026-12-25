"""
Single sensitivity figure for the illustrative example (170 mm full page).


One figure for the whole sensitivity analysis, in two tiers that share the same
quantity -- the relative deviation of the gross-profit advantage over the
static-price reference S0, delta(x) = advantage(x)/advantage(S3) - 1, in percent:

  (a) Tornado overview: one horizontal bar per parameter spanning the delta range
      over its full sweep, sorted by impact -> which parameter moves the advantage
      most, at a glance. The bar ends are annotated with the parameter values that
      produce them, so the direction (which end helps) stays readable.
  (b)-(e) Sweep detail, one parameter each, each with its own y-axis (the delta
      range spans two orders of magnitude across parameters, so the tornado carries
      the cross-parameter comparison and each panel is free to show its curve shape):
      (b) charging/discharging efficiency eta
      (c) battery-cycling cost
      (d) day-ahead forecast-error level k = sigma / RMSE_naive
      (e) intraday forecast-error level k = sigma / RMSE_naive

A star marks the S3 baseline (delta = 0) on each sweep; for the stochastic
forecast panels (d, e) the line is the mean over seeds, the shaded band the seed
min-max range, and the null-skill forecast (k = 1) is marked.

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
        SETUP_GRAYS,
        SMALL_FONT_PT,
        apply_paper_style,
    )
except ImportError:
    sys.exit("matplotlib is required for the figure scripts: pip install -e .[paper]")

# Technical/economic parameters (eta, cycling cost) share the S3 setup gray so
# they read as the same scenario baseline as the comparison figure (DA+ID+FCR).
NEUTRAL_DARK = SETUP_GRAYS["DA+ID+FCR"]  # tum-grey-4
BASE_X = {"eta": 0.98, "ccyc": 0.02, "kda": 0.0, "kid": 0.0}
COLORS = {"eta": NEUTRAL_DARK, "ccyc": NEUTRAL_DARK, "kda": MARKET_COLORS["DA"], "kid": MARKET_COLORS["ID"]}
# Short label per parameter (tornado y-ticks) and endpoint-value formatter.
PRETTY = {"eta": "$\\eta$", "ccyc": "$c_\\mathrm{cyc}$", "kda": "$k_\\mathrm{DA}$", "kid": "$k_\\mathrm{ID}$"}
# S3-star label offset (dx_pt, dy_pt, ha, va) per panel, steered into the clear
# quadrant for the local curve shape so it never crosses the curve or leaves the axes.
S3_LABEL = {
    "eta": (-5, 4, "right", "bottom"),  # rising curve -> clear upper-left
    "ccyc": (5, 4, "left", "bottom"),  # falling curve -> clear upper-right
    "kda": (6, -5, "left", "top"),  # anchored top-left -> drop below the 0-line
    "kid": (6, -5, "left", "top"),
}


BREAKEVEN = "#A52019"  # break-even / negative-potential marker (TUM dark red)


def _fmt_end(param: str, x: float) -> str:
    """Parameter value shown at a tornado bar end."""
    if param in ("kda", "kid"):
        return f"$k$={x:.0f}"
    if param == "ccyc":
        return f"{x:.2f}"
    return f"{x:.2f}"


def _s3_advantage(df: pd.DataFrame) -> float:
    """Absolute gross-profit advantage over S0 at the S3 baseline, in EUR.

    delta_pct = advantage/A_S3 - 1, so A_S3 = advantage / (1 + delta_pct/100) is
    constant across every row; the median guards against float noise.
    """
    return float((df["advantage_eur"] / (1.0 + df["delta_pct"] / 100.0)).median())


def _abs_funcs(a_s3: float):
    """Affine map (relative deviation %) <-> (absolute advantage over S0, EUR).

    advantage = A_S3 * (1 + delta/100); the inverse feeds the secondary axis.
    The 0 EUR level is break-even with S0, reached at delta = -100 %.
    """
    return (lambda d: a_s3 * (1.0 + d / 100.0), lambda e: (e / a_s3 - 1.0) * 100.0)


# (param, x-label, mark-null-skill?) for the sweep panels
PANELS = [
    ("eta", "Charging/discharging efficiency $\\eta$", False),
    ("ccyc", "Battery-cycling cost $c_\\mathrm{cyc}$ (€/kWh)", False),
    ("kda", "DA forecast-error level $k=\\sigma/\\mathrm{RMSE_{naive}}$", True),
    ("kid", "ID forecast-error level $k=\\sigma/\\mathrm{RMSE_{naive}}$", True),
]


def _mean_by_x(df: pd.DataFrame, param: str) -> pd.Series:
    """delta_pct averaged over seeds, indexed by the swept value (sorted)."""
    return df[df["param"] == param].groupby("x")["delta_pct"].mean().sort_index()


def _plot_tornado(ax, df: pd.DataFrame, a_s3: float) -> None:
    """(a) Horizontal bar per parameter = delta range over its sweep, sorted by span."""
    bars = []
    for param in ("eta", "ccyc", "kda", "kid"):
        agg = _mean_by_x(df, param)
        lo_x, hi_x = float(agg.index.min()), float(agg.index.max())
        lo_d, hi_d = float(agg.loc[lo_x]), float(agg.loc[hi_x])
        bars.append((param, lo_x, hi_x, lo_d, hi_d, abs(hi_d - lo_d)))
    bars.sort(key=lambda b: b[5])  # ascending span -> largest ends on top (highest y)

    # Spread the four bars across the panel: push them apart (spacing > 1) and
    # spend the slack above the top / below the bottom bar on the inter-bar gaps,
    # so each bar's endpoint labels clear the neighbouring bar -- without making
    # panel (a) any taller (the y-limits below keep the same vertical extent).
    spacing = 1.3
    ypos = [i * spacing for i in range(len(bars))]

    for y, (param, lo_x, hi_x, lo_d, hi_d, _span) in zip(ypos, bars):
        left, right = min(lo_d, hi_d), max(lo_d, hi_d)
        ax.barh(
            y,
            right - left,
            left=left,
            height=0.62,
            color=COLORS[param],
            edgecolor="black",
            linewidth=0.5,
            zorder=3,
        )
        # Annotate each physical end with the parameter value that produces it.
        # Flank the bar horizontally -- left end label to the left, right end to the
        # right, vertically centred -- so the labels never cross the vertical S3 /
        # break-even lines or the y-axis the way the old above-the-end labels did.
        left_d = min(lo_d, hi_d)
        for d, xval in ((lo_d, lo_x), (hi_d, hi_x)):
            ha, dx = ("right", -4) if d == left_d else ("left", 4)
            ax.annotate(
                _fmt_end(param, xval),
                (d, y),
                textcoords="offset points",
                xytext=(dx, 0),
                ha=ha,
                va="center",
                fontsize=SMALL_FONT_PT,
            )

    ax.axvline(0.0, color="black", lw=0.8, zorder=4)  # S3 baseline
    # Break-even with S0: absolute advantage = 0 EUR corresponds to -100 %. Bars
    # reaching past it (cycling cost) run into negative potential (worse than S0);
    # shade that zone light red to match the sweep panels (c), (d).
    ax.axvspan(-200.0, -100.0, color=BREAKEVEN, alpha=0.06, zorder=0)
    ax.axvline(-100.0, color=BREAKEVEN, lw=0.8, ls=":", zorder=4)
    ax.set_yticks(ypos)
    ax.set_yticklabels([PRETTY[b[0]] for b in bars])
    ax.set_ylim(-0.55, ypos[-1] + 0.75)  # tight top/bottom; extent unchanged
    ax.set_xlabel("Advantage deviation across the parameter sweep vs. S3 (%)")
    ax.set_xlim(-200, 200)  # symmetric about the S3 baseline (zero)
    ax.grid(axis="x", color="#bfbfbf", linewidth=0.5, alpha=0.8)
    ax.set_axisbelow(True)

    # Top axis: the same sweep read as the absolute advantage over S0 (EUR).
    secax = ax.secondary_xaxis("top", functions=_abs_funcs(a_s3))
    secax.set_xlabel("Absolute advantage over S0 (€)")


def _plot_panel(
    ax, df: pd.DataFrame, param: str, xlabel: str, mark_null: bool, a_s3: float, label_abs: bool
) -> None:
    color = COLORS[param]
    agg = df[df["param"] == param].groupby("x")["delta_pct"].agg(["mean", "min", "max"]).sort_index()
    x = agg.index.to_numpy()

    has_band = (agg["max"] - agg["min"]).abs().to_numpy().sum() > 0
    if has_band:
        ax.fill_between(x, agg["min"], agg["max"], color=color, alpha=0.18, linewidth=0)
    ax.plot(x, agg["mean"], color=color, lw=1.2, marker="o", ms=2.8, zorder=4)

    # S3 baseline reference: zero line, a vertical guide at the base parameter
    # value, and a star marker on the curve at (base, 0) so the anchor is explicit.
    ax.axhline(0.0, color="black", lw=0.5)
    ax.axvline(BASE_X[param], color="black", lw=0.7, ls="--", zorder=2)
    ax.plot(
        BASE_X[param],
        0.0,
        marker="*",
        ms=8,
        color="black",
        mec="white",
        mew=0.5,
        zorder=6,
        clip_on=False,
    )
    s3dx, s3dy, s3ha, s3va = S3_LABEL[param]
    ax.annotate(
        "S3",
        (BASE_X[param], 0.0),
        textcoords="offset points",
        xytext=(s3dx, s3dy),
        fontsize=SMALL_FONT_PT,
        ha=s3ha,
        va=s3va,
    )
    if mark_null:
        # The k=1 end sits in a crowded corner (curve + right spine + break-even
        # line all meet there), so park the label in the empty wedge below the
        # curve and draw a thin leader to the end point.
        ax.annotate(
            "benchmark RMSE ($k=1$)",
            xy=(1.0, float(agg["mean"].loc[1.0])),
            xytext=(0.42, 0.32),
            textcoords=ax.transAxes,
            fontsize=SMALL_FONT_PT,
            ha="center",
            va="center",
            arrowprops=dict(arrowstyle="-", lw=0.5, color="0.4"),
        )

    # Break-even with S0 sits at delta = -100 % (= 0 EUR absolute). Where the
    # panel reaches that low (cycling cost, DA forecast), mark it and shade the
    # negative-potential zone so the sign flip is explicit, not just implied.
    lo, hi = ax.get_ylim()
    if lo < -102.0:
        ax.axhspan(lo, -100.0, color=BREAKEVEN, alpha=0.06, zorder=0)
        ax.axhline(-100.0, color=BREAKEVEN, lw=0.8, ls=":", zorder=2)
        # Anchor on the side where the curve is far from the line: the falling
        # cycling-cost curve clears the right end above the line; the forecast
        # curves hug zero at the left, so anchor there. Either way avoids the
        # dashed S3 line and the curve itself.
        if param == "ccyc":
            bx, bha, bdx = x[-1], "right", -2
        else:
            bx, bha, bdx = x[0], "left", 4
        ax.annotate(
            "break-even (0 €)",
            (bx, -100.0),
            textcoords="offset points",
            xytext=(bdx, 3),
            ha=bha,
            va="bottom",
            fontsize=SMALL_FONT_PT,
            color=BREAKEVEN,
        )
        ax.set_ylim(lo, hi)

    ax.set_xlabel(xlabel)
    ax.grid(**GRID_KW)
    ax.set_axisbelow(True)

    # Right axis: the same deviation read as the absolute advantage over S0 (EUR),
    # an exact affine map; its 0 EUR tick is break-even. Label only the outer
    # (right-column) panels so the inter-column gutter stays uncluttered.
    secax = ax.secondary_yaxis("right", functions=_abs_funcs(a_s3))
    if label_abs:
        secax.set_ylabel("Absolute advantage\nover S0 (€)")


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
    a_s3 = _s3_advantage(df)  # absolute advantage over S0 at the S3 baseline (EUR)

    apply_paper_style()
    # One figure: tornado overview (full-width top row) + 2x2 sweep detail below.
    fig = plt.figure(figsize=(FULL_WIDTH_MM * MM_TO_INCH, 150 * MM_TO_INCH), constrained_layout=True)
    gs = fig.add_gridspec(3, 2, height_ratios=[0.9, 1.0, 1.0])

    ax_tornado = fig.add_subplot(gs[0, :])
    _plot_tornado(ax_tornado, df, a_s3)
    ax_tornado.set_title("(a)", fontsize=BASE_FONT_PT, loc="left", fontweight="bold")

    # Sweep detail panels (b)-(e), each with its OWN y-axis: the delta range spans
    # two orders of magnitude across parameters (cycling cost +170%..-120% vs ID
    # forecast only -13%), so a shared y-axis would flatten the small-effect panels
    # into unreadable lines. The tornado (a) carries the cross-parameter magnitude
    # comparison instead; each detail panel is free to show its own curve shape.
    for i, (param, xlabel, mark_null) in enumerate(PANELS):
        row, col = divmod(i, 2)
        ax = fig.add_subplot(gs[row + 1, col])
        _plot_panel(ax, df, param, xlabel, mark_null, a_s3, label_abs=col == 1)
        ax.set_title(f"({chr(ord('b') + i)})", fontsize=BASE_FONT_PT, loc="left", fontweight="bold")
        if col == 0:
            ax.set_ylabel("Relative advantage\ndeviation from S3 (%)")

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
