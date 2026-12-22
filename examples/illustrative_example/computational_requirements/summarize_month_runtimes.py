"""
Runtime overview of the one-month scenarios S1-S4 of the illustrative example.

Reads the per-step diagnostics (`step_diagnostics.csv`) of the regular monthly
runs and reports, per scenario, the total runtime and step count (with and
without warm-up), the per-step time distribution split into build / solve /
other, the median model size over full-window steps and the number of PASS2
steps. The summary is written as CSV and a booktabs LaTeX table.

By default only existing run outputs under `results/illustrative_example/<sid>`
are evaluated. With `--run` the scenarios are first simulated sequentially (one
after another, so the timings are not distorted by parallel load).

Usage:
    python examples/illustrative_example/computational_requirements/summarize_month_runtimes.py
    python .../summarize_month_runtimes.py --run --solver highs
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import pandas as pd
from _common import (  # noqa: E402 - sibling module, run as a script
    EXAMPLE_DIR,
    RESULTS_ROOT,
    SCENARIO_TOML,
    full_window_steps,
    load_step_diagnostics,
    read_kpis,
    step_time_stats,
)

from flex_dep_opt.config.settings import Settings
from flex_dep_opt.io.inputs import load_inputs
from flex_dep_opt.workflows.mpc_workflow import simulate
from flex_dep_opt.workflows.postprocessing_workflow import postprocess_mpc_results

DEFAULT_RESULTS_DIR = RESULTS_ROOT.parent  # results/illustrative_example
DEFAULT_SCENARIOS = ("s1", "s2", "s3", "s4")

# Market stack per scenario, rendered with glossary macros for the manuscript table.
MARKETS = {
    "s1": r"\gls{DA}",
    "s2": r"\gls{DA}+\gls{ID}",
    "s3": r"\gls{DA}+\gls{ID}+\gls{FCR}",
    "s4": r"\gls{DA}+\gls{ID}+\gls{FCR}",
}

PERFORMANCE_CAPTION = (
    r"Computational performance for scenarios S1--S4 (HiGHS solver; laptop with a "
    r"13th-gen Intel Core~i7 at \qty{1.90}{\giga\hertz} and \qty{32}{\giga\byte} RAM). "
    r"``Cont.'', ``Bin.''\ and ``Int.''\ are the median numbers of continuous, binary "
    r"and integer variables over full-window rolling-horizon steps, taken on the built "
    r"model before presolve; they sum to the total model size. The binary variables "
    r"enforce directional exclusivity (charge/discharge, buy/sell) and are present in all "
    r"scenarios, so the problem is a \gls{MILP} throughout; S3 and S4 additionally carry "
    r"the integer \gls{FCR} capacity bids and a per-step physical-direction binary, "
    r"driving their longer runtimes. Runtime is the wall-clock time over the 2880 "
    r"quarter-hourly steps (incl.\ warm-up); ``Per step'' and ``Solve'' are median "
    r"per-step total and solve times."
)

_PERFORMANCE_TEMPLATE = r"""\begin{table}[!ht]
  \centering
  \begingroup
  \caption{<<CAPTION>>}
  \label{tab:example_performance}
  \begin{tabular*}{\textwidth}{@{\extracolsep{\fill}}llrrrrrr@{}}
  \toprule
  \textbf{Scenario} & \textbf{Markets} & \textbf{Cont.} & \textbf{Bin.} & \textbf{Int.} & \textbf{Runtime [s]} & \textbf{Per step [s]} & \textbf{Solve [s]} \\
  \midrule
<<BODY>>
  \bottomrule
  \end{tabular*}
  \endgroup
\end{table}
"""


def _performance_latex(df: pd.DataFrame) -> str:
    """Render the computational-performance table in the manuscript format.

    Columns map as: Cont./Bin./Int. -> median variable counts, Runtime [s] ->
    total wall-clock over all 2880 steps, Per step / Solve [s] -> median per-step
    total and solve time.
    """
    markets = [MARKETS.get(str(s), "") for s in df["scenario"]]
    mwidth = max((len(m) for m in markets), default=0)
    lines = []
    for (_, r), mkt in zip(df.iterrows(), markets, strict=False):
        lines.append(
            f"  {str(r['scenario']).upper()} & {mkt:<{mwidth}} & "
            f"{int(round(r['n_continuous_median']))} & "
            f"{int(round(r['n_binary_median']))} & "
            f"{int(round(r['n_integer_median']))} & "
            f"{int(round(r['runtime_total_s']))} & "
            f"{float(r['total_median_s']):.2f} & "
            f"{float(r['solve_median_s']):.2f} \\\\"
        )
    return _PERFORMANCE_TEMPLATE.replace("<<CAPTION>>", PERFORMANCE_CAPTION).replace(
        "<<BODY>>", "\n".join(lines)
    )


def _scenario_row(scenario: str, run_dir: Path) -> dict[str, Any]:
    diag = load_step_diagnostics(run_dir)
    reporting = diag[~diag["is_warmup"]]
    full = full_window_steps(diag)  # non-warmup, full window

    row: dict[str, Any] = {
        "scenario": scenario,
        "steps_total": int(len(diag)),
        "steps_reporting": int(len(reporting)),
        "runtime_total_s": float(diag["t_step_total_s"].sum()),
        "runtime_reporting_s": float(reporting["t_step_total_s"].sum()),
    }
    stats = step_time_stats(full)
    # Per-step distributions (build / solve / other) over full-window steps.
    for key in (
        "total_mean_s",
        "total_median_s",
        "total_p95_s",
        "total_max_s",
        "build_median_s",
        "solve_median_s",
        "other_median_s",
        "solve_p95_s",
        "solve_max_s",
        # Variable classes are mutually exclusive and sum to n_variables; reporting the
        # continuous / binary / general-integer split separately makes the model class of
        # each scenario explicit (the directional-exclusivity binaries are present even
        # without FCR, so every scenario is a MILP).
        "n_continuous_median",
        "n_binary_median",
        "n_integer_median",
        "n_variables_median",
        "n_constraints_median",
    ):
        row[key] = stats.get(key)
    row["pass2_steps"] = int(diag["pass2_invoked"].sum())

    kpis = read_kpis(run_dir)
    if "gross_profit_eur" in kpis:
        row["gross_profit_eur"] = float(kpis["gross_profit_eur"])
    return row


def _run_scenario(scenario: str, run_dir: Path, solver: str) -> None:
    toml = SCENARIO_TOML[scenario]
    settings = Settings.from_toml(toml)
    settings.simulation.solver = solver
    print(f"=== Running {scenario} ({toml.name}) with {solver} -> {run_dir} ===")
    result = simulate(settings, load_inputs(settings))
    result.save(run_dir)
    postprocess_mpc_results(settings, run_dir=run_dir)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--scenarios", nargs="+", default=list(DEFAULT_SCENARIOS))
    parser.add_argument(
        "--results-dir",
        type=Path,
        default=DEFAULT_RESULTS_DIR,
        help="Directory holding one run subdirectory per scenario (default: results/illustrative_example).",
    )
    parser.add_argument("--out", type=Path, default=RESULTS_ROOT / "month_runtimes")
    parser.add_argument("--run", action="store_true", help="Simulate the scenarios sequentially first.")
    parser.add_argument("--solver", default="highs", help="Solver used only with --run.")
    args = parser.parse_args()

    rows: list[dict[str, Any]] = []
    for scenario in args.scenarios:
        run_dir = args.results_dir / scenario
        if args.run:
            if scenario not in SCENARIO_TOML:
                print(f"SKIP {scenario}: no scenario TOML (expected one of {sorted(SCENARIO_TOML)}).")
                continue
            _run_scenario(scenario, run_dir, args.solver)
        if not (run_dir / "step_diagnostics.csv").exists():
            print(f"SKIP {scenario}: no step_diagnostics.csv under {run_dir} (run the scenario first).")
            continue
        rows.append(_scenario_row(scenario, run_dir))

    if not rows:
        print("No scenario diagnostics found. Run the monthly scenarios (or pass --run) first.")
        return 1

    table = pd.DataFrame(rows)
    args.out.mkdir(parents=True, exist_ok=True)
    out_csv = args.out / "month_runtimes.csv"
    table.to_csv(out_csv, index=False)  # full diagnostics kept for the record
    out_tex = out_csv.with_suffix(".tex")
    out_tex.write_text(_performance_latex(table), encoding="utf-8")  # manuscript table
    print(table.to_string(index=False))
    print(f"\nWrote {out_csv} and {out_tex}")
    _ = EXAMPLE_DIR  # keep the import meaningful for path context
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
