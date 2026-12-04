"""
Appendix figure for the wholesale-reference (S0*) supplementary analysis.

Renders ``comparison_s0star.csv`` (written by compute_wholesale_reference.py)
with the EXACT layout of the main-text Figure 2, but with the reference baseline
replaced by uncontrolled charging valued at wholesale day-ahead prices (S0*). The
figure therefore isolates the flexibility and multi-market value from the
retail-vs-wholesale spread embedded in the static-tariff reference S0.

Layout parity is guaranteed by reusing ``plot_comparison.build_figure``; only the
reference labels differ (``baseline_label="wholesale day-ahead"``, tag ``S0*``).

Requires the optional plotting dependency:  pip install -e .[paper]

Usage:
    python examples/illustrative_example/wholesale_reference/plot_wholesale.py [comparison_s0star.csv]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

# Make the sibling illustrative-example modules (plot_comparison, figure_style)
# importable regardless of the current working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from plot_comparison import build_figure
except ImportError:
    sys.exit("matplotlib is required for the figure scripts: pip install -e .[paper]")

DEFAULT_CSV = (
    Path(__file__).resolve().parents[3]
    / "results"
    / "illustrative_example"
    / "wholesale_reference"
    / "comparison_s0star.csv"
)


def main() -> int:
    csv_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CSV
    if not csv_path.exists():
        print(
            f"ERROR: {csv_path} not found - run compute_wholesale_reference.py first.",
            file=sys.stderr,
        )
        return 1

    df = pd.read_csv(csv_path)
    # Drop the unidirectional overlay in the appendix figure: against the
    # wholesale reference the unidirectional markers can fall below zero because
    # S0* values an idealized uniform-charging profile that is not itself
    # disaggregation-feasible (it violates the tightened aggregated bands the
    # optimized fleet must respect). This appendix isolates the retail-vs-wholesale
    # spread, for which the bidirectional bars are the relevant quantity; omitting
    # the unidirectional overlay avoids conflating that baseline artifact with the
    # price-basis comparison. _panel_advantage skips the overlay when the column
    # is absent.
    df = df.drop(columns=["cost_advantage_uni_eur", "cost_advantage_uni_pct"], errors="ignore")
    fig = build_figure(df, baseline_label="wholesale day-ahead", baseline_tag="S0*")

    fig_dir = csv_path.parent / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    failed = False
    for ext in ("pdf", "svg", "png"):
        out = fig_dir / f"comparison_s0star.{ext}"
        try:
            fig.savefig(out)
            print(f"saved -> {out}")
        except PermissionError:
            print(f"ERROR: cannot write {out} (file open in another program?)", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
