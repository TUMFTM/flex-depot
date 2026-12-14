"""
summarize_disaggregation.py -- report the share of feasible per-vehicle trajectories
for the new month runs (individual-vehicle disaggregation check), AFTER you have run
run_disaggregation_feasibility.(sh|bat).

For each new-month run it reads (from feasibility/disaggregation/<run_id>/):
  * band_violations_month.csv  (solver-free month-wide band-containment check;
      produced by the repo's disaggregation/band_diagnostics.py). The aggregation
      method of Park et al. guarantees that ANY aggregate trajectory contained in
      the robust band disaggregates into feasible per-vehicle schedules, so the
      share of in-band steps is a lower bound on the share of feasible trajectories.
  * disagg_stats.csv           (optional; produced by disaggregation/disaggregate.py,
      the explicit per-vehicle LP). A near-zero tracking delta certifies an explicit
      feasible per-vehicle realization.

Writes feasibility/disaggregation_feasibility.csv (one row per run) with the feasible
share and the explicit-LP verdict where available. Runs NOW and reports "pending" for
runs whose disaggregation outputs do not exist yet; re-run unchanged afterwards.

Usage (from repo root):
    PYTHONPATH=src .venv/Scripts/python.exe \
        examples/illustrative_example/feasibility/summarize_disaggregation.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RESULTS_FEAS = REPO / "results" / "illustrative_example" / "feasibility"
DISAGG = RESULTS_FEAS / "disaggregation"
OUT = RESULTS_FEAS / "disaggregation_feasibility.csv"
RUN_IDS = ["feasibility_s3_mar", "feasibility_s4_mar", "feasibility_s3_apr", "feasibility_s4_apr"]


def main() -> int:
    rows = []
    for rid in RUN_IDS:
        d = DISAGG / rid
        bv = d / "band_violations_month.csv"
        ds = d / "disagg_stats.csv"
        row = {
            "run_id": rid,
            "status": "pending",
            "n_steps": "",
            "contained_steps": "",
            "feasible_share_pct": "",
            "energy_max_violation_kwh": "",
            "power_max_violation_kw": "",
            "fcr_active_steps": "",
            "fallback_steps": "",
            "explicit_lp_delta_max_kw": "",
            "verdict": "not yet run",
        }
        if bv.exists():
            b = pd.read_csv(bv).iloc[0]
            n = int(b["n_steps"])
            oob = int(b["energy_out_of_band_steps"]) + int(b["power_out_of_band_steps"])
            contained = n - oob if oob <= n else n  # steps clean on BOTH axes (upper bound on violations)
            row.update(
                {
                    "status": "done",
                    "n_steps": n,
                    "contained_steps": contained,
                    "feasible_share_pct": round(100.0 * contained / n, 4) if n else "",
                    "energy_max_violation_kwh": float(b["energy_max_violation_kwh"]),
                    "power_max_violation_kw": float(b["power_max_violation_kw"]),
                    "fcr_active_steps": int(b["fcr_active_steps"]),
                    "fallback_steps": int(b["fallback_steps"]),
                    "verdict": "all steps in band -> fully disaggregable (Park et al. guarantee)"
                    if oob == 0
                    else f"{oob} out-of-band step(s) -> inspect",
                }
            )
        if ds.exists():
            s = pd.read_csv(ds)
            allrow = s[s["regime"] == "all"]
            if len(allrow):
                dmax = float(allrow.iloc[0]["delta_max_kw"])
                row["explicit_lp_delta_max_kw"] = dmax
                row["verdict"] += f"; explicit per-vehicle LP delta_max={dmax:.2e} kW"
        rows.append(row)

    df = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)
    print(f"wrote {OUT.relative_to(REPO)}")
    print(
        df[["run_id", "status", "n_steps", "feasible_share_pct", "fallback_steps", "verdict"]].to_string(
            index=False
        )
    )
    pend = df[df.status == "pending"]["run_id"].tolist()
    if pend:
        print("\npending (run run_disaggregation_feasibility first):", ", ".join(pend))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
