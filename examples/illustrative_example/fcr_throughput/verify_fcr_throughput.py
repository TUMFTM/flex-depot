"""Verify the hidden-FCR cycling-throughput approximation against 1 Hz activation.

The optimization and the reported metrics approximate the extra battery throughput
from sub-interval FCR activation as

    extra_approx[t] = hidden_droop[t] * x_fcr[t] * dt,
    hidden_droop[t] = max(mean|droop|[t] - |mean droop[t]|, 0),

independently of the scheduled power. The true grid-side throughput of an interval
is the integral of the absolute physical power over the second-by-second trajectory

    extra_exact[t] = ( mean_k |p_spot[t] - droop_k * x_fcr[t]| - |p_net[t]| ) * dt,

where ``p_spot = p_net - p_droop`` is the (constant) scheduled power and ``droop_k``
the per-second normalized activation. When the schedule is far from zero the battery
stays one-directional and the activation adds little throughput, so the approximation
overestimates; when the schedule is near zero the two agree.

This script reconstructs ``extra_exact`` from a per-interval droop-quantile table
(``mean_k`` is evaluated as the unweighted mean over the midpoint quantiles) and the
realized dispatch, and compares it to the approximation for scenarios S3 and S4. It
also quantifies the intra-interval efficiency effect on the energy state:

    dE_exact[t] = mean_k ( eta_c * max(p_k, 0) - max(-p_k, 0) / eta_d ) * dt,  p_k = p_spot - droop_k * x,

against the mean-power update ``dE_approx = (eta_c * p_ch - p_dis / eta_d) * dt``.

Everything is evaluated ex post on existing run outputs; no re-simulation is needed.

Usage:
    python examples/illustrative_example/fcr_throughput/verify_fcr_throughput.py \
        --quantiles-file path/to/droop_quantiles_2026-01-29_2026-03-01.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
EXAMPLE_DIR = HERE.parent
REPO_ROOT = EXAMPLE_DIR.parent.parent
# Prefer this repository's source over any editable-installed flex_dep_opt, so the
# analysis runs against the code that produced the results under results/.
sys.path.insert(0, str(REPO_ROOT / "src"))

from flex_dep_opt.config.settings import Settings  # noqa: E402
from flex_dep_opt.io.inputs import simulation_window  # noqa: E402

RESULTS_DIR = REPO_ROOT / "results" / "illustrative_example"
OUT_DIR = RESULTS_DIR / "fcr_throughput"

SCENARIO_TOML = {
    "s3": EXAMPLE_DIR / "settings_s3.toml",
    "s4": EXAMPLE_DIR / "settings_s4.toml",
}


def load_quantile_table(path: Path) -> tuple[pd.DataFrame, np.ndarray]:
    """Load the droop-quantile table (UTC index) and the quantile matrix."""
    df = pd.read_csv(path)
    df["DATETIME"] = pd.to_datetime(df["DATETIME"], utc=True)
    df = df.set_index("DATETIME").sort_index()
    q_cols = [c for c in df.columns if c.startswith("Q")]
    if not q_cols:
        raise ValueError(f"No quantile columns (Q0000, ...) in {path}")
    return df, df[q_cols].to_numpy(dtype=float)


def _scenario_metrics(
    scenario: str,
    quant_df: pd.DataFrame,
    quant_mat: np.ndarray,
) -> dict[str, Any]:
    settings = Settings.from_toml(SCENARIO_TOML[scenario])
    dt = float(settings.simulation.timestep_hours)
    eta_c = float(settings.optimization.depot.eta_grid2depot)
    eta_d = float(settings.optimization.depot.eta_depot2grid)
    c_deg = float(settings.optimization.flexibility.cycle_regularization.cost_eur_per_kwh_throughput)
    _, report_start, report_end = simulation_window(settings)

    run_dir = RESULTS_DIR / scenario
    dispatch = pd.read_csv(run_dir / "dispatch.csv")
    dispatch["time"] = pd.to_datetime(dispatch["time"], utc=True)
    dispatch = dispatch.set_index("time").sort_index()
    dispatch = dispatch[(dispatch.index >= report_start) & (dispatch.index < report_end)]

    # Align the quantile rows to the dispatch index (both 15-min, UTC).
    nearest = quant_df.index.get_indexer(dispatch.index, method="nearest")
    q_rows = quant_df.iloc[nearest]
    q_mat = quant_mat[nearest]

    x = dispatch["x_fcr_kw"].to_numpy(dtype=float)
    fcr = x > 0.0
    n_fcr = int(fcr.sum())

    p_net = dispatch["p_net_kw"].to_numpy(dtype=float)
    p_droop = dispatch["p_droop_kw"].to_numpy(dtype=float)
    p_ch = dispatch["p_ch_kw"].to_numpy(dtype=float)
    p_dis = dispatch["p_dis_kw"].to_numpy(dtype=float)
    p_spot = p_net - p_droop

    droop_mean = q_rows["DROOP_MEAN"].to_numpy(dtype=float)
    droop_abs_mean = q_rows["DROOP_ABS_MEAN"].to_numpy(dtype=float)
    hidden = np.maximum(droop_abs_mean - np.abs(droop_mean), 0.0)

    # Per-interval second-by-second physical power P[t, k] = p_spot[t] - droop_k * x[t].
    P = p_spot[:, None] - q_mat * x[:, None]

    # Throughput: approximation vs exact (both include the common |p_net| baseline).
    extra_approx = hidden * x * dt
    extra_exact = (np.mean(np.abs(P), axis=1) - np.abs(p_net)) * dt
    extra_exact = np.where(fcr, extra_exact, 0.0)
    extra_approx = np.where(fcr, extra_approx, 0.0)

    # Energy-state effect of applying efficiencies to the sub-interval trajectory.
    dE_exact = np.mean(eta_c * np.clip(P, 0, None) - np.clip(-P, 0, None) / eta_d, axis=1) * dt
    dE_approx = (eta_c * p_ch - p_dis / eta_d) * dt
    err_dE = np.where(fcr, dE_exact - dE_approx, 0.0)
    drift = np.cumsum(err_dE)

    # Reconstruction fidelity: quantile mean-abs vs the exact stored statistic.
    recon_abs = np.mean(np.abs(q_mat), axis=1)
    max_recon_err = float(np.max(np.abs(recon_abs - droop_abs_mean)))

    kpis = pd.read_csv(run_dir / "kpis.csv").iloc[0]

    extra_approx_kwh = float(extra_approx.sum())
    extra_exact_kwh = float(extra_exact.sum())
    delta_kwh = extra_approx_kwh - extra_exact_kwh
    delta_cost = c_deg * delta_kwh

    return {
        "scenario": scenario.upper(),
        "fcr_steps": n_fcr,
        "extra_approx_kwh": extra_approx_kwh,
        "extra_exact_kwh": extra_exact_kwh,
        "extra_overestimate_kwh": delta_kwh,
        "extra_overestimate_pct": (100.0 * delta_kwh / extra_approx_kwh) if extra_approx_kwh else 0.0,
        "hidden_cost_approx_eur": c_deg * extra_approx_kwh,
        "hidden_cost_exact_eur": c_deg * extra_exact_kwh,
        "cost_overestimate_eur": delta_cost,
        "cost_overestimate_pct_of_fcr_rev": (
            100.0 * delta_cost / float(kpis["fcr_revenue_eur"])
            if kpis.get("fcr_revenue_eur")
            else float("nan")
        ),
        "energy_drift_max_abs_kwh": float(np.max(np.abs(drift))) if n_fcr else 0.0,
        "energy_drift_final_kwh": float(drift[-1]) if len(drift) else 0.0,
        "kpi_hidden_cost_eur": float(kpis.get("cycling_cost_hidden_fcr_eur", float("nan"))),
        "max_quantile_recon_err": max_recon_err,
    }


def _write_outputs(table: pd.DataFrame) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / "fcr_throughput_verification.csv"
    table.to_csv(csv_path, index=False)

    # Transposed booktabs table (metrics as rows, scenarios as columns) so it stays
    # within the page width for any number of scenarios. Each metric: (column, label, format).
    metrics = [
        ("extra_approx_kwh", "Extra throughput, approximation [kWh]", "{:.0f}"),
        ("extra_exact_kwh", "Extra throughput, exact (1\\,Hz) [kWh]", "{:.0f}"),
        ("extra_overestimate_pct", "Overestimate [\\%]", "{:.1f}"),
        ("cost_overestimate_eur", "Cycling-cost overestimate [\\unit{\\EUR}]", "{:.2f}"),
        ("cost_overestimate_pct_of_fcr_rev", "\\quad as share of FCR revenue [\\%]", "{:.2f}"),
        ("energy_drift_final_kwh", "Energy-state drift [kWh]", "{:.1f}"),
    ]

    def _cell(value: float, fmt: str) -> str:
        s = fmt.format(value)
        return f"$-${s[1:]}" if s.startswith("-") else s  # proper minus sign in math mode

    scenarios = list(table["scenario"])
    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        r"\caption{Hidden-FCR cycling throughput over the one-month run: the "
        r"schedule-independent approximation versus the exact second-by-second throughput "
        r"reconstructed from the 1\,Hz activation. ``Extra'' is the throughput beyond the "
        r"scheduled baseline; the energy-state drift is the accumulated difference between the "
        r"mean-power and sub-interval energy updates.}",
        r"\label{tab:fcr-throughput-verification}",
        r"\begin{tabular}{l" + "r" * len(scenarios) + "}",
        r"\toprule",
        " & ".join([""] + [str(s) for s in scenarios]) + r" \\",
        r"\midrule",
    ]
    for key, label, fmt in metrics:
        cells = [_cell(row[key], fmt) for _, row in table.iterrows()]
        lines.append(" & ".join([label] + cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    (OUT_DIR / "fcr_throughput_verification.tex").write_text("\n".join(lines), encoding="utf-8")
    print(f"\nWrote {csv_path} and {csv_path.with_suffix('.tex')}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--quantiles-file",
        type=Path,
        required=True,
        help="Droop-quantile CSV produced by the crawler's droop_quantiles.py.",
    )
    parser.add_argument("--scenarios", nargs="+", default=list(SCENARIO_TOML))
    args = parser.parse_args()

    quant_df, quant_mat = load_quantile_table(args.quantiles_file)

    rows: list[dict[str, Any]] = []
    for scenario in args.scenarios:
        if scenario not in SCENARIO_TOML:
            print(f"SKIP {scenario}: not one of {sorted(SCENARIO_TOML)}.")
            continue
        if not (RESULTS_DIR / scenario / "dispatch.csv").exists():
            print(f"SKIP {scenario}: no dispatch.csv under {RESULTS_DIR / scenario}.")
            continue
        rows.append(_scenario_metrics(scenario, quant_df, quant_mat))

    if not rows:
        print("No scenario outputs found. Run the monthly scenarios first.")
        return 1

    table = pd.DataFrame(rows)
    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 50)
    print(table.to_string(index=False))
    _write_outputs(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
