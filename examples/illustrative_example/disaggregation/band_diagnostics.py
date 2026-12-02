"""Check that a depot dispatch stays inside its robust flexibility band.

The aggregation method guarantees that *any* aggregate trajectory contained in
the robust power and energy band disaggregates into feasible per-vehicle
schedules. Verifying that containment over a full run therefore extends the
explicit, per-vehicle disaggregation check (``disaggregate.py``, run on a short
window) to the entire horizon at negligible cost: if the committed dispatch
never leaves the band, the disaggregation-feasibility it demonstrates on the
window holds at every step.

This module reads a run's ``dispatch.csv`` and reports, over all steps, how often
and by how much the committed net power leaves ``[P_lower, P_upper]`` and the
energy state leaves ``[E_lower, E_upper]``, together with the count of FCR-active
and imbalance-fallback steps. It is pure pandas and runs on any scenario.

Usage::

    python examples/illustrative_example/disaggregation/band_diagnostics.py
    python .../band_diagnostics.py --run-dir results/illustrative_example/s3
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_RUN_DIR = PROJECT_ROOT / "results" / "illustrative_example" / "s3"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "results" / "illustrative_example" / "disaggregation"

# A deviation below this (kW or kWh) is treated as float noise, not a violation.
BAND_TOLERANCE = 1e-6
FCR_ACTIVE_TOLERANCE_KW = 1e-3


def compute_band_diagnostics(run_dir: Path) -> dict[str, float]:
    """Return band-containment and operating-regime statistics for one run."""
    dispatch = pd.read_csv(run_dir / "dispatch.csv")

    energy_below = (dispatch["E_lower_kWh"] - dispatch["E_kWh"]).clip(lower=0.0)
    energy_above = (dispatch["E_kWh"] - dispatch["E_upper_kWh"]).clip(lower=0.0)
    energy_violation = energy_below + energy_above

    power_below = (dispatch["P_lower_kw"] - dispatch["p_net_kw"]).clip(lower=0.0)
    power_above = (dispatch["p_net_kw"] - dispatch["P_upper_kw"]).clip(lower=0.0)
    power_violation = power_below + power_above

    used_rebap = dispatch.get("used_rebap", pd.Series(False, index=dispatch.index)).fillna(False).astype(bool)
    fcr_active = dispatch["p_droop_kw"].abs() > FCR_ACTIVE_TOLERANCE_KW

    return {
        "n_steps": int(len(dispatch)),
        "energy_out_of_band_steps": int((energy_violation > BAND_TOLERANCE).sum()),
        "energy_cum_violation_kwh": float(energy_violation.sum()),
        "energy_max_violation_kwh": float(energy_violation.max()),
        "power_out_of_band_steps": int((power_violation > BAND_TOLERANCE).sum()),
        "power_cum_violation_kw": float(power_violation.sum()),
        "power_max_violation_kw": float(power_violation.max()),
        "fcr_active_steps": int(fcr_active.sum()),
        "fallback_steps": int(used_rebap.sum()),
    }


def run(run_dir: Path = DEFAULT_RUN_DIR, output_dir: Path = DEFAULT_OUTPUT_DIR) -> dict[str, float]:
    """Compute and persist band diagnostics for a run."""
    stats = compute_band_diagnostics(run_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame([{"run": run_dir.name, **stats}])
    frame.to_csv(output_dir / "band_violations_month.csv", index=False)

    print(f"run: {run_dir.name}  ({stats['n_steps']} steps)")
    print(
        f"energy band: {stats['energy_out_of_band_steps']} out-of-band steps, "
        f"cumulative {stats['energy_cum_violation_kwh']:.3g} kWh, "
        f"max {stats['energy_max_violation_kwh']:.3g} kWh"
    )
    print(
        f"power band:  {stats['power_out_of_band_steps']} out-of-band steps, "
        f"cumulative {stats['power_cum_violation_kw']:.3g} kW, "
        f"max {stats['power_max_violation_kw']:.3g} kW"
    )
    print(f"FCR-active steps: {stats['fcr_active_steps']}  |  fallback steps: {stats['fallback_steps']}")
    print(f"outputs -> {output_dir}")
    return stats


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    run(args.run_dir, args.output_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
