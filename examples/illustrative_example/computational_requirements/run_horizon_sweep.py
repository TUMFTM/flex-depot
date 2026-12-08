"""
Horizon sweep of the illustrative example: how the per-step runtime and model
size scale with the MPC prediction horizon.

Takes the quick-start 4-day window with the S2 (DA+ID) and S3 (DA+ID+FCR)
configurations and runs it for several horizons H. The day-ahead, intraday and
FCR-price horizons are all set to H; the frequency horizon and every other
parameter are left unchanged. Horizons below the minimum the configured gate
closures require (FCR 08:00 D-1 -> 40 h, DA 12:00 D-1 -> 36 h) are rejected.

End-of-simulation window truncation would make the evaluated step set differ
across horizons. To avoid this the simulation end is extended by the largest
horizon, and only the steps inside the quick-start reporting window -- which then
keep a full window for every H -- are evaluated. Economic KPIs are settled on the
quick-start window (identical reporting window across H) as a by-product.

Solvers: HiGHS and Gurobi (skipped if unavailable); CBC optional, only for S2.
Runs are sequential by default and resumable (existing runs are skipped unless
--force); a failed run is logged and does not abort the sweep.

Usage:
    python examples/illustrative_example/computational_requirements/run_horizon_sweep.py
    python .../run_horizon_sweep.py --solvers highs gurobi --horizons 40 48 72 96
"""

from __future__ import annotations

import argparse
from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from _common import (
    QUICKSTART_TOML,
    RESULTS_ROOT,
    SCENARIO_TOML,
    dispatch_isolated_runs,
    execute_run,
    full_window_steps,
    load_step_diagnostics,
    min_horizon_hours,
    quickstart_report_window,
    read_kpis,
    resolve_solvers,
    step_time_stats,
    write_table,
)

from flex_dep_opt.config.settings import Settings
from flex_dep_opt.io.inputs import simulation_window

DEFAULT_SCENARIOS = ("s2", "s3")
DEFAULT_HORIZONS = (40, 48, 72, 96)
DEFAULT_SOLVERS = ("highs", "gurobi")
OUT_DIR = RESULTS_ROOT / "horizon_sweep"

# KPIs carried through as a by-product of each run.
_KPI_COLUMNS = ("gross_profit_eur", "fcr_revenue_eur", "fcr_slots_committed", "pass2_steps")


def _build_tasks(args: argparse.Namespace, solvers: list[str], out_dir: Path) -> list[dict[str, Any]]:
    quickstart = Settings.from_toml(QUICKSTART_TOML)
    qs_start = quickstart.simulation.start
    qs_end = quickstart.simulation.end
    qs_warmup = quickstart.simulation.warmup_hours
    step_hours = float(quickstart.simulation.timestep_hours)
    max_h = max(args.horizons)

    tasks: list[dict[str, Any]] = []
    for scenario in args.scenarios:
        for horizon in args.horizons:
            for solver in solvers:
                if solver == "cbc" and scenario != "s2":
                    print(f"SKIP cbc for {scenario}: CBC is only enabled for S2.")
                    continue
                for repeat in range(args.repeats):
                    settings = Settings.from_toml(SCENARIO_TOML[scenario])
                    settings.simulation.start = qs_start
                    # Extend the end by the largest horizon so the quick-start
                    # steps keep a full window for every H.
                    settings.simulation.end = qs_end + timedelta(hours=max_h)
                    settings.simulation.warmup_hours = qs_warmup
                    settings.simulation.solver = solver
                    settings.simulation.name = f"compreq_{scenario}_H{horizon}_{solver}"
                    settings.optimization.mpc.da_horizon_hours = horizon
                    settings.optimization.mpc.id_horizon_hours = horizon
                    settings.optimization.mpc.fcr_price_horizon_hours = horizon

                    min_h = min_horizon_hours(settings)
                    if horizon < min_h:
                        print(
                            f"REJECT {scenario} H={horizon}h: below the minimum {min_h:.0f}h required "
                            "by the configured gate closures -- skipping."
                        )
                        continue

                    post_settings = settings.model_copy(deep=True)
                    post_settings.simulation.end = qs_end  # KPIs on the quick-start window

                    _, _, ext_end_utc = simulation_window(settings)
                    require = ext_end_utc - pd.Timedelta(hours=step_hours)

                    run_dir = out_dir / f"{scenario}_H{horizon}_{solver}_r{repeat}"
                    tasks.append(
                        {
                            "scenario": scenario,
                            "solver": solver,
                            "horizon": horizon,
                            "repeat": repeat,
                            "settings": settings,
                            "post_settings": post_settings,
                            "run_dir": run_dir,
                            "require": require,
                        }
                    )
    return tasks


def _execute_task(task: dict[str, Any], force: bool) -> dict[str, Any]:
    label = f"{task['scenario']} H={task['horizon']}h {task['solver']} r{task['repeat']}"
    print(f"--- running {label} ---")
    status = execute_run(
        task["settings"],
        task["run_dir"],
        postprocess_settings=task["post_settings"],
        require_coverage_until=task["require"],
        force=force,
    )
    print(f"    {status['status']}: {task['run_dir']}")
    return status


def _analyze(task: dict[str, Any]) -> dict[str, Any] | None:
    run_dir = task["run_dir"]
    if not (run_dir / "step_diagnostics.csv").exists():
        return None
    diag = load_step_diagnostics(run_dir)
    report_start, report_end = quickstart_report_window(task["post_settings"])
    sub = full_window_steps(diag, report_start=report_start, window_end=report_end)
    stats = step_time_stats(sub)

    row: dict[str, Any] = {
        "scenario": task["scenario"],
        "solver": task["solver"],
        "horizon_hours": task["horizon"],
        "repeat": task["repeat"],
        **stats,
    }
    kpis = read_kpis(run_dir)
    for col in _KPI_COLUMNS:
        if col in kpis:
            row[col] = kpis[col]
    return row


def _summarize(runs: pd.DataFrame) -> pd.DataFrame:
    """Aggregate repeats: median of each numeric column per scenario/solver/horizon."""
    keys = ["scenario", "solver", "horizon_hours"]
    numeric = [c for c in runs.select_dtypes("number").columns if c not in {*keys, "repeat"}]
    summary = runs.groupby(keys)[numeric].median().reset_index()
    return summary.sort_values(keys)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--scenarios", nargs="+", default=list(DEFAULT_SCENARIOS))
    parser.add_argument("--horizons", nargs="+", type=int, default=list(DEFAULT_HORIZONS))
    parser.add_argument("--solvers", nargs="+", default=list(DEFAULT_SOLVERS))
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--force", action="store_true", help="Re-run even if outputs already exist.")
    parser.add_argument(
        "--parallel",
        type=int,
        default=1,
        help="Parallel processes (default 1). WARNING: >1 distorts the measured timings.",
    )
    parser.add_argument(
        "--run-one",
        type=int,
        default=None,
        help="Internal: run only task index N in this process (used for subprocess isolation).",
    )
    args = parser.parse_args()

    # Child mode: run exactly one task in this fresh process (solver-isolated) and
    # exit. No solver probing here, so a HiGHS child never initializes Gurobi.
    if args.run_one is not None:
        tasks = _build_tasks(args, args.solvers, args.out)
        _execute_task(tasks[args.run_one], args.force)
        return 0

    solvers = resolve_solvers(args.solvers)
    if not solvers:
        print("No available solvers requested.")
        return 1

    tasks = _build_tasks(args, solvers, args.out)
    if not tasks:
        print("No runs to execute (all horizons rejected?).")
        return 1

    # Each task runs in its own subprocess: HiGHS and Gurobi must not share a
    # process (once Gurobi is initialized, later HiGHS solves fail).
    if args.parallel > 1:
        print(
            f"WARNING: running {args.parallel} runs in parallel -- the measured per-step times are "
            "distorted by resource contention. Use --parallel 1 for timing-accurate results."
        )
    child_argv = [
        "--scenarios",
        *args.scenarios,
        "--horizons",
        *[str(h) for h in args.horizons],
        "--solvers",
        *solvers,
        "--out",
        str(args.out),
        "--repeats",
        str(args.repeats),
    ]
    dispatch_isolated_runs(
        Path(__file__).resolve(), len(tasks), child_argv, parallel=args.parallel, force=args.force
    )

    rows = [r for r in (_analyze(task) for task in tasks) if r is not None]
    if not rows:
        print("No diagnostics produced.")
        return 1

    runs = pd.DataFrame(rows).sort_values(["scenario", "solver", "horizon_hours", "repeat"])
    args.out.mkdir(parents=True, exist_ok=True)
    runs.to_csv(args.out / "horizon_sweep_runs.csv", index=False)

    summary = _summarize(runs)
    write_table(
        summary,
        args.out / "horizon_sweep_summary.csv",
        caption="Per-step runtime and model size vs. MPC horizon (quick-start window, S2 and S3).",
        label="tab:horizon-sweep",
    )
    print(summary.to_string(index=False))
    print(f"\nWrote {args.out / 'horizon_sweep_summary.csv'} (+ .tex) and horizon_sweep_runs.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
