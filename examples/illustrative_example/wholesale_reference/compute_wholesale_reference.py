"""
Wholesale-reference (S0*) supplementary analysis for the illustrative example.

Reviewer 2 (Comment 9) questioned the comparability of the static-tariff
reference S0 with optimized market-based operation: a flat retail procurement
tariff bundles a supplier margin, so the headline reductions in Figure 2 mix the
retail-vs-wholesale spread with the actual flexibility/multi-market value.

This script re-expresses the SAME uncontrolled-charging reference against
wholesale day-ahead prices instead of the static tariff, and writes a
``comparison_s0star.csv`` that `plot_wholesale.py` renders as an appendix figure
with identical layout to Figure 2.

Why this is pure post-processing (no re-run):
  * The optimized scenarios S1-S4 do NOT depend on the reference; S0 is computed
    in post-processing. Only the reference changes, so the scenario market
    cash flows (and thus ``total_energy_cost_eur``) are carried over unchanged.
  * ``Ref_driving_energy_kWh`` is already a time-resolved, grid-side uncontrolled
    charging profile (energy spread uniformly over each vehicle's dwell window,
    see scripts/generate_example_vb_bounds.py). S0* values that very profile at
    the realized day-ahead price pi^DA_t instead of the flat static tariff.

Reference energy cost:
    S0  : sum_t  pi^static      * E_ref_t        (already in comparison.csv)
    S0* : sum_t  pi^DA_t         * E_ref_t
The reference battery-cycling term c_cyc * sum_t E_ref_t is identical for S0 and
S0* (same throughput, same coefficient) and is carried over unchanged, so the
percentages stay normalized to the same cycling-inclusive base convention as the
main figure.

Usage:
    python examples/illustrative_example/wholesale_reference/compute_wholesale_reference.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[3]
RESULTS = REPO / "results" / "illustrative_example"
DA_PRICES = REPO / "data" / "example" / "prices" / "prices_DA_example.csv"
# Any scenario's reference file works: the uncontrolled reference is identical
# across scenarios (same bands, window, and reference energy column).
REF_ENERGY_CSV = RESULTS / "s3" / "reference_driving_energy_costs.csv"
COMPARISON_CSV = RESULTS / "comparison.csv"
OUT_DIR = RESULTS / "wholesale_reference"


def _wholesale_reference_energy_cost(ref_csv: Path, da_csv: Path) -> dict:
    """Value the uncontrolled reference charging profile at realized DA prices."""
    ref = pd.read_csv(ref_csv)
    da = pd.read_csv(da_csv)
    ref_time = pd.to_datetime(ref["time"], utc=True)
    da_time = pd.to_datetime(da["time"], utc=True)

    energy = pd.Series(ref["Ref_grid_energy_kWh"].to_numpy(dtype=float), index=ref_time)
    price = pd.Series(da["price"].to_numpy(dtype=float), index=da_time)  # EUR/kWh
    price_on_ref = price.reindex(energy.index)
    if price_on_ref.isna().any():
        n = int(price_on_ref.isna().sum())
        raise ValueError(
            f"{n} of {len(energy)} reference timestamps have no matching DA price "
            f"(check window/timezone alignment between {ref_csv.name} and {da_csv.name})."
        )

    static_cost = float(ref["Reference Energy Cost [EUR/step]"].sum())
    da_cost = float((energy * price_on_ref).sum())
    total_energy = float(energy.sum())
    return {
        "ref_energy_cost_static_eur": static_cost,
        "ref_energy_cost_da_eur": da_cost,
        "ref_grid_energy_kwh": total_energy,
        "static_price_eur_per_kwh": static_cost / total_energy,
        "profile_weighted_da_eur_per_kwh": da_cost / total_energy,
    }


def _build_comparison_s0star(cmp: pd.DataFrame, ref_energy_cost_da_eur: float) -> pd.DataFrame:
    """Recompute the S0-dependent columns against the wholesale reference S0*."""
    # Reference battery-cycling term (identical across rows): |Pi^S0| - energy cost.
    ref_cycling_eur = float((cmp["ref_gross_profit_eur"].abs() - cmp["ref_cost_s0_eur"]).iloc[0])
    ref_base_s0 = cmp["ref_gross_profit_eur"].abs()  # per-row, constant
    ref_base_star = ref_energy_cost_da_eur + ref_cycling_eur

    # Scenario market cash flows are reference-independent: total_energy_cost_eur
    # carries over unchanged. Back out the unidirectional companion's total cost
    # from its advantage vs. the (identical) S0 base.
    total_cost_uni = ref_base_s0 - cmp["cost_advantage_uni_eur"]

    star = cmp.copy()
    star["ref_cost_s0_eur"] = ref_energy_cost_da_eur
    star["ref_gross_profit_eur"] = -ref_base_star
    star["cost_advantage_eur"] = ref_base_star - cmp["total_energy_cost_eur"]
    star["cost_advantage_pct"] = 100.0 * star["cost_advantage_eur"] / ref_base_star
    star["cost_advantage_uni_eur"] = ref_base_star - total_cost_uni
    star["cost_advantage_uni_pct"] = 100.0 * star["cost_advantage_uni_eur"] / ref_base_star
    return star


def main() -> int:
    for p in (DA_PRICES, REF_ENERGY_CSV, COMPARISON_CSV):
        if not p.exists():
            print(f"ERROR: required input not found: {p}", file=sys.stderr)
            return 1

    wr = _wholesale_reference_energy_cost(REF_ENERGY_CSV, DA_PRICES)
    cmp = pd.read_csv(COMPARISON_CSV)
    star = _build_comparison_s0star(cmp, wr["ref_energy_cost_da_eur"])

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = OUT_DIR / "comparison_s0star.csv"
    star.to_csv(out_csv, index=False)

    retail_premium = wr["ref_energy_cost_static_eur"] - wr["ref_energy_cost_da_eur"]
    print(f"Reference grid energy          : {wr['ref_grid_energy_kwh']:.1f} kWh")
    print(f"Static procurement price (S0)  : {wr['static_price_eur_per_kwh'] * 100:.3f} ct/kWh")
    print(f"Profile-weighted DA price (S0*): {wr['profile_weighted_da_eur_per_kwh'] * 100:.3f} ct/kWh")
    print(f"S0  reference energy cost       : {wr['ref_energy_cost_static_eur']:.0f} EUR")
    print(f"S0* reference energy cost       : {wr['ref_energy_cost_da_eur']:.0f} EUR")
    print(f"Retail premium (S0 - S0*)       : {retail_premium:.0f} EUR\n")
    print(f"comparison_s0star.csv written -> {out_csv}\n")
    cols = ["scenario", "markets", "cost_advantage_eur", "cost_advantage_pct"]
    print(star[cols].to_string(index=False, float_format=lambda v: f"{v:.1f}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
