"""
build_reliability_table.py -- aggregate per_run_diagnostics.csv into the grouped
reliability table.

Reads feasibility/per_run_diagnostics.csv and emits ONE row per varied dimension
(not per run):

    Market period (Mar, Apr 2026; S3/S4)
    Fleet configuration (unidirectional, Feb; S1-S4)
    Flexibility scale gamma (S3; HiGHS + Gurobi)
    MPC horizon (S2, S3; HiGHS + Gurobi)
    Efficiency eta (S3)
    Cycling cost c_cyc (S3)
    Forecast-error level k_DA (S3; x3 seeds)
    Forecast-error level k_ID (S3; x3 seeds)

Columns (percentages, no economic figures):
    Varied dimension | Values | Window | Scenario(s) | Solver | Runs | Completed |
    Max. PASS2 steps [%] | Max. imbalance [kWh] | Band slack (runs>0 / max kWh) |
    Clipping (runs>0 / max kWh) | Median time per step [s]

Outputs:
    feasibility/reliability_table.csv    (full, with a notes column + availability flags)
    feasibility/reliability_table.tex    (booktabs, English)

Notes:
 * Groups with not-yet-run members are flagged ("k/N runs available").
 * Sensitivity groups (eta, c_cyc, k_DA, k_ID) only survive as the batch manifest, which
   retained PASS2 fraction but NOT per-step imbalance/slack/clipping/timing; those cells
   read "n/a (manifest only)" and are called out. Re-run them (see RUN_PLAN.md) for full rows.
 * No CBC runs exist in the repository; none are mixed in. (CBC cannot solve a step
   within the per-step time budget.)

Usage (from repo root):
    PYTHONPATH=src .venv/Scripts/python.exe \
        examples/illustrative_example/feasibility/build_reliability_table.py
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RESULTS_FEAS = REPO / "results" / "illustrative_example" / "feasibility"
SRC = RESULTS_FEAS / "per_run_diagnostics.csv"
OUT_CSV = RESULTS_FEAS / "reliability_table.csv"
OUT_TEX = RESULTS_FEAS / "reliability_table.tex"

FINISHED = {"completed", "incomplete_diagnostics"}  # ran to completion (diagnostics maybe partial)


# group -> (label, values, window, scenarios, solver, run_id predicate, full_diag?)
def _groups():
    return [
        (
            "Market period",
            "Mar, Apr 2026",
            "1 month",
            "S3, S4",
            "HiGHS",
            lambda r: r.startswith("feasibility_s"),
            True,
        ),
        (
            "Fleet config. (unidir.)",
            "S1--S4",
            "Feb 2026 (1 month)",
            "S1--S4",
            "HiGHS",
            lambda r: r.startswith("uni_s"),
            True,
        ),
        (
            "Flexibility scale $\\gamma$",
            "1, 2, 5, 10",
            "quickstart 6 d",
            "S3",
            "HiGHS, Gurobi",
            lambda r: r.startswith("flex_k"),
            True,
        ),
        (
            "MPC horizon [h]",
            "40, 48, 72, 96",
            "quickstart 8 d",
            "S2, S3",
            "HiGHS, Gurobi",
            lambda r: r.startswith("hz_"),
            True,
        ),
        (
            "Efficiency $\\eta$",
            "0.90--1.00",
            "Feb 2026 (1 month)",
            "S3",
            "HiGHS",
            lambda r: r.startswith("sens_eta_"),
            False,
        ),
        (
            "Cycling cost $c_{cyc}$ [EUR/kWh]",
            "0.00--0.10",
            "Feb 2026 (1 month)",
            "S3",
            "HiGHS",
            lambda r: r.startswith("sens_ccyc_"),
            False,
        ),
        (
            "Forecast error $k_{DA}$",
            "0.2, 0.4, 0.6, 1.0 ($\\times$3 seeds)",
            "Feb 2026 (1 month)",
            "S3",
            "HiGHS",
            lambda r: r.startswith("sens_kda_"),
            False,
        ),
        (
            "Forecast error $k_{ID}$",
            "0.2, 0.4, 0.6, 1.0 ($\\times$3 seeds)",
            "Feb 2026 (1 month)",
            "S3",
            "HiGHS",
            lambda r: r.startswith("sens_kid_"),
            False,
        ),
    ]


def _num(series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def build(df: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for label, values, window, scen, solver, pred, full in _groups():
        g = df[df["run_id"].map(pred)].copy()
        if label == "Market period":
            # exclude the base Feb S3/S4 (those are 'base_s'); only the new month runs
            g = g[g["run_id"].str.startswith("feasibility_")]
        n = len(g)
        finished = g[g["status"].isin(FINISHED)]
        n_fin = len(finished)
        pending = int((g["status"] == "pending").sum())
        aborted = int((g["status"] == "aborted").sum())

        pass2 = _num(finished["pass2_pct"])
        max_pass2 = f"{pass2.max():.2f}" if pass2.notna().any() else "--"

        if full and n_fin:
            imbtot = _num(finished["imb_import_kwh"]).fillna(0) + _num(finished["imb_export_kwh"]).fillna(0)
            max_imb = f"{imbtot.max():.1f}" if len(imbtot) else "--"
            es = _num(finished["eslack_steps"]).fillna(0)
            esmax = _num(finished["eslack_max_kwh"]).fillna(0)
            band = f"{int((es > 0).sum())} / {esmax.max():.1f}"
            rs = _num(finished["reserve_slack_steps"]).fillna(0)
            rsmax = _num(finished["reserve_slack_max_kwh"]).fillna(0)
            reserve = f"{int((rs > 0).sum())} / {rsmax.max():.1f}"
            cl = _num(finished["clip_events"]).fillna(0)
            clmax = _num(finished["clip_max_kwh"]).fillna(0)
            clip = f"{int((cl > 0).sum())} / {clmax.max():.1f}"
            med = _num(finished["runtime_median_s"])
            median_t = f"{med.max():.2f}" if med.notna().any() else "--"
        elif full and not n_fin:
            max_imb = band = reserve = clip = median_t = "--"
        else:
            # manifest-only sensitivity groups
            max_imb = band = reserve = clip = median_t = "n/a$^{\\dagger}$"

        completed = f"{n_fin}/{n}"
        notes = []
        if pending:
            completed += " (pending)"
            notes.append(f"{n - pending}/{n} runs available")
        if aborted:
            notes.append(f"{aborted} aborted")
        if not full:
            notes.append("manifest-only diagnostics")

        rows.append(
            {
                "Varied dimension": label,
                "Values": values,
                "Window": window,
                "Scenario(s)": scen,
                "Solver": solver,
                "Runs": n,
                "Completed": completed,
                "Max. PASS2 steps [%]": max_pass2,
                "Max. imbalance [kWh]": max_imb,
                "Band slack (runs>0 / max kWh)": band,
                "Reserve slack (runs>0 / max kWh)": reserve,
                "Clipping (runs>0 / max kWh)": clip,
                "Median time per step [s]": median_t,
                "notes": "; ".join(notes),
            }
        )
    return pd.DataFrame(rows)


def to_tex(tab: pd.DataFrame) -> str:
    cols = [
        "Varied dimension",
        "Values",
        "Window",
        "Scenario(s)",
        "Solver",
        "Runs",
        "Completed",
        "Max. PASS2 steps [%]",
        "Max. imbalance [kWh]",
        "Band slack (runs>0 / max kWh)",
        "Reserve slack (runs>0 / max kWh)",
        "Clipping (runs>0 / max kWh)",
        "Median time per step [s]",
    ]
    hdr = {
        "Varied dimension": "Varied dimension",
        "Values": "Values",
        "Window": "Window",
        "Scenario(s)": "Scenario(s)",
        "Solver": "Solver",
        "Runs": "Runs",
        "Completed": "Compl.",
        "Max. PASS2 steps [%]": "Max.\\ PASS2 [\\%]",
        "Max. imbalance [kWh]": "Max.\\ imb.\\ [kWh]",
        "Band slack (runs>0 / max kWh)": "Band slack ($n_{>0}$/max kWh)",
        "Reserve slack (runs>0 / max kWh)": "Reserve slack ($n_{>0}$/max kWh)",
        "Clipping (runs>0 / max kWh)": "Clipping ($n_{>0}$/max kWh)",
        "Median time per step [s]": "Med.\\ time/step [s]",
    }

    def esc(x):
        s = str(x)
        # the Values/labels already contain intentional math ($...$) and LaTeX; only escape bare %, &, _
        return s.replace("%", "\\%").replace("&", "\\&") if "$" not in s else s

    lines = [
        "% Auto-generated by build_reliability_table.py -- do not edit by hand.",
        "\\begin{table}[htbp]",
        "\\centering",
        "\\small",
        "\\caption{Reliability and admissibility diagnostics across all simulation "
        "configurations and the two additional market periods (March and April 2026).}",
        "\\label{tab:reliability}",
        "\\begin{tabular}{llllrrrrrllll}",
        "\\toprule",
        " & ".join(hdr[c] for c in cols) + " \\\\",
        "\\midrule",
    ]
    for _, r in tab.iterrows():
        lines.append(" & ".join(esc(r[c]) for c in cols) + " \\\\")
    lines += [
        "\\bottomrule",
        "\\end{tabular}",
        "\\\\[2pt]\\footnotesize $^{\\dagger}$ Sensitivity batch retained only the "
        "aggregate manifest (PASS2 fraction); per-step imbalance/slack/clipping/timing "
        "were not stored. Re-run for full diagnostics (see RUN\\_PLAN.md).",
        "\\end{table}",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    if not SRC.exists():
        print(f"ERROR: {SRC} not found -- run extract_diagnostics.py first.")
        return 1
    df = pd.read_csv(SRC)
    # Backwards compatibility: diagnostics produced before the reserve-headroom
    # slack export carry no such columns; treat them as zero.
    for c in ("reserve_slack_steps", "reserve_slack_max_kwh"):
        if c not in df.columns:
            df[c] = 0
    tab = build(df)
    tab.to_csv(OUT_CSV, index=False)
    OUT_TEX.write_text(to_tex(tab), encoding="utf-8")
    print(f"wrote {OUT_CSV.relative_to(REPO)}")
    print(f"wrote {OUT_TEX.relative_to(REPO)}")
    with pd.option_context("display.width", 240, "display.max_columns", 40):
        print("\n" + tab.drop(columns=["notes"]).to_string(index=False))
    if (tab["notes"] != "").any():
        print("\nflags:")
        for _, r in tab[tab["notes"] != ""].iterrows():
            print(f"  - {r['Varied dimension']}: {r['notes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
