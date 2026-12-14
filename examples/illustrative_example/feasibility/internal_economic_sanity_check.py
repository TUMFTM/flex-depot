"""
internal_economic_sanity_check.py  --  INTERNAL plausibility cross-check (not part
of the reliability table; the reliability table carries no economic figures).

After the new month runs exist, this computes the cost reduction of S3 / S4 over
the uncontrolled static-price reference S0 for March and April, purely as an
internal plausibility check that the extended-month results are economically
sensible (same sign/order of magnitude as the February base case). This file is a
private cross-check and is clearly marked as such.

It reads results/illustrative_example/feasibility/<run_id>/kpis.csv and reports, per run:
  * gross_profit_eur                      -- optimized trading result (import-cost negative)
  * ref_gross_profit_eur                  -- S0 static-price reference over the same window
  * total_potential_gross_profit_delta_eur-- advantage over S0 (the figure-(a) KPI)
  * profit_after_grid_fees_eur / reference_profit_after_grid_fees_eur
  * advantage as % of |S0| (both before and after grid fees)

Output: feasibility/internal_economic_sanity_check.csv (header marks it INTERNAL).

Usage (from repo root):
    PYTHONPATH=src .venv/Scripts/python.exe \
        examples/illustrative_example/feasibility/internal_economic_sanity_check.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RESULTS_FEAS = REPO / "results" / "illustrative_example" / "feasibility"
RUNS = RESULTS_FEAS  # run dirs: results/illustrative_example/feasibility/<run_id>/
OUT = RESULTS_FEAS / "internal_economic_sanity_check.csv"
RUN_IDS = ["feasibility_s3_mar", "feasibility_s4_mar", "feasibility_s3_apr", "feasibility_s4_apr"]

FIELDS = [
    "gross_profit_eur",
    "ref_gross_profit_eur",
    "total_potential_gross_profit_delta_eur",
    "profit_after_grid_fees_eur",
    "reference_profit_after_grid_fees_eur",
    "total_potential_after_grid_fees_eur",
]


def main() -> int:
    rows = []
    for rid in RUN_IDS:
        kpi = RUNS / rid / "kpis.csv"
        row = {"run_id": rid, "status": "pending"}
        if kpi.exists():
            k = pd.read_csv(kpi).iloc[0]
            row["status"] = "done"
            for f in FIELDS:
                row[f] = round(float(k[f]), 2) if f in k else ""
            ref = float(k.get("ref_gross_profit_eur", 0) or 0)
            adv = float(k.get("total_potential_gross_profit_delta_eur", 0) or 0)
            row["advantage_pct_of_S0_gross"] = round(100.0 * adv / abs(ref), 2) if ref else ""
            refg = float(k.get("reference_profit_after_grid_fees_eur", 0) or 0)
            advg = float(k.get("total_potential_after_grid_fees_eur", 0) or 0)
            row["advantage_pct_of_S0_after_fees"] = round(100.0 * advg / abs(refg), 2) if refg else ""
        rows.append(row)
    df = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(
            "# INTERNAL plausibility cross-check -- not part of the reliability table (no economics there).\n"
        )
        df.to_csv(f, index=False)
    print(f"wrote {OUT.relative_to(REPO)}  (INTERNAL -- not for the table)")
    print(df.to_string(index=False))
    pend = df[df.status == "pending"]["run_id"].tolist()
    if pend:
        print("\npending (run the month simulations first):", ", ".join(pend))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
