"""
Flexibility-scaling sweep of the illustrative example: how the per-step runtime,
model size and FCR integer range scale with the size of the flexibility.

Takes the quick-start window with the S3 configuration at the standard horizon and
scales the flexibility by factors k. Scaled with k are the power bounds, the energy
bounds, the reference driving energy, the grid connection limit and the reference
peak, so the grid connection does not artificially cap the larger fleet. The FCR
block size (1 MW), prices, efficiencies, cycling costs and penalties stay fixed, so
the FCR bid (integer number of 1 MW blocks z_j) spans a wider range as k grows.

The scaled bands are written as a derived input CSV in the results folder. End-of-
simulation window truncation is handled as in the horizon sweep (extend the end by
the horizon, evaluate only the quick-start steps; KPIs settled on the quick-start
window).

Solvers: HiGHS and Gurobi (skipped if unavailable). Runs are sequential by default
and resumable; a failed run is logged and does not abort the sweep.

Usage:
    python examples/illustrative_example/computational_requirements/run_flexibility_scaling.py
    python .../run_flexibility_scaling.py --factors 1 2 5 10 --solvers highs gurobi
"""

from __future__ import annotations

import argparse
import math
from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from _common import (
    QUICKSTART_TOML,
    RESULTS_ROOT,
    apply_flexibility_scale,
    dispatch_isolated_runs,
    execute_run,
    full_window_steps,
    load_step_diagnostics,
    quickstart_report_window,
    read_kpis,
    resolve_solvers,
    step_time_stats,
    write_scaled_bands,
    write_table,
)

from flex_dep_opt.config.settings import Settings
from flex_dep_opt.io.inputs import simulation_window

DEFAULT_FACTORS = (1, 2, 5, 10)
DEFAULT_SOLVERS = ("highs", "gurobi")
OUT_DIR = RESULTS_ROOT / "flexibility_scaling"
_KPI_COLUMNS = ("gross_profit_eur", "fcr_revenue_eur", "fcr_slots_committed", "pass2_steps")


def _fcr_block_report(run_dir: Path, scaled_bands_csv: Path, *, block_kw: float, window) -> dict[str, Any]:
    """
    Report the FCR integer range: the per-step power-capacity bound on the bid
    (indicative upper bound on z_j in 1 MW blocks) and the blocks actually bid.
    """
    report_start, report_end = window
    bands = pd.read_csv(scaled_bands_csv)
    ts = pd.to_datetime(bands["time"], utc=True)
    in_window = (ts >= report_start) & (ts <= report_end)
    cap_kw = pd.concat(
        [bands.loc[in_window, "Power_upper_kW"], -bands.loc[in_window, "Power_lower_kW"]], axis=1
    ).min(axis=1)
    ub_blocks = (cap_kw / block_kw).apply(math.floor)
    out: dict[str, Any] = {
        "z_ub_blocks_max": int(ub_blocks.max()) if not ub_blocks.empty else 0,
        "z_ub_blocks_median": float(ub_blocks.median()) if not ub_blocks.empty else 0.0,
    }

    fcr_commit = run_dir / "fcr_commit.csv"
    if fcr_commit.exists():
        commits = pd.read_csv(fcr_commit)
        bid_blocks = (commits.get("x_fcr_mw", pd.Series(dtype=float)) / (block_kw / 1000.0)).round()
        committed = bid_blocks[bid_blocks > 0]
        out["z_bid_blocks_max"] = int(committed.max()) if not committed.empty else 0
        out["z_bid_blocks_mean"] = float(committed.mean()) if not committed.empty else 0.0
    return out


def _build_tasks(args: argparse.Namespace, solvers: list[str], out_dir: Path) -> list[dict[str, Any]]:
    base = Settings.from_toml(QUICKSTART_TOML)
    qs_start = base.simulation.start
    qs_end = base.simulation.end
    qs_warmup = base.simulation.warmup_hours
    step_hours = float(base.simulation.timestep_hours)
    horizon = float(base.optimization.mpc.da_horizon_hours)
    block_kw = float(base.optimization.trading.fcr.bid_block_mw) * 1000.0
    source_bands = Path(base.optimization.flexibility.bounds_file)  # repo-relative path

    inputs_dir = out_dir / "inputs"
    tasks: list[dict[str, Any]] = []
    for k in args.factors:
        scaled_csv = write_scaled_bands(source_bands, k, inputs_dir / f"vb_bounds_k{k}.csv")
        for solver in solvers:
            for repeat in range(args.repeats):
                settings = Settings.from_toml(QUICKSTART_TOML)
                settings.simulation.start = qs_start
                settings.simulation.end = qs_end + timedelta(hours=horizon)
                settings.simulation.warmup_hours = qs_warmup
                settings.simulation.solver = solver
                settings.simulation.name = f"compreq_flex_k{k}_{solver}"
                apply_flexibility_scale(settings, k, scaled_csv.resolve())

                post_settings = settings.model_copy(deep=True)
                post_settings.simulation.end = qs_end

                _, _, ext_end_utc = simulation_window(settings)
                require = ext_end_utc - pd.Timedelta(hours=step_hours)

                tasks.append(
                    {
                        "factor": k,
                        "solver": solver,
                        "repeat": repeat,
                        "settings": settings,
                        "post_settings": post_settings,
                        "scaled_bands": scaled_csv,
                        "block_kw": block_kw,
                        "run_dir": out_dir / f"k{k}_{solver}_r{repeat}",
                        "require": require,
                    }
                )
    return tasks


def _execute_task(task: dict[str, Any], force: bool) -> dict[str, Any]:
    label = f"k={task['factor']} {task['solver']} r{task['repeat']}"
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
    window = quickstart_report_window(task["post_settings"])
    sub = full_window_steps(diag, report_start=window[0], window_end=window[1])
    stats = step_time_stats(sub)

    row: dict[str, Any] = {
        "factor": task["factor"],
        "solver": task["solver"],
        "repeat": task["repeat"],
        **stats,
        **_fcr_block_report(run_dir, task["scaled_bands"], block_kw=task["block_kw"], window=window),
    }
    kpis = read_kpis(run_dir)
    for col in _KPI_COLUMNS:
        if col in kpis:
            row[col] = kpis[col]
    return row


def _summarize(runs: pd.DataFrame) -> pd.DataFrame:
    keys = ["factor", "solver"]
    numeric = [c for c in runs.select_dtypes("number").columns if c not in {*keys, "repeat"}]
    return runs.groupby(keys)[numeric].median().reset_index().sort_values(keys)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--factors", nargs="+", type=int, default=list(DEFAULT_FACTORS))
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

    # Each task runs in its own subprocess: HiGHS and Gurobi must not share a
    # process (once Gurobi is initialized, later HiGHS solves fail).
    if args.parallel > 1:
        print(
            f"WARNING: running {args.parallel} runs in parallel -- the measured per-step times are "
            "distorted by resource contention. Use --parallel 1 for timing-accurate results."
        )
    child_argv = [
        "--factors",
        *[str(k) for k in args.factors],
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

    runs = pd.DataFrame(rows).sort_values(["factor", "solver", "repeat"])
    args.out.mkdir(parents=True, exist_ok=True)
    runs.to_csv(args.out / "flexibility_scaling_runs.csv", index=False)

    summary = _summarize(runs)
    write_table(
        summary,
        args.out / "flexibility_scaling_summary.csv",
        caption="Per-step runtime, model size and FCR integer range vs. flexibility scale (S3).",
        label="tab:flexibility-scaling",
    )
    print(summary.to_string(index=False))
    print(f"\nWrote {args.out / 'flexibility_scaling_summary.csv'} (+ .tex) and flexibility_scaling_runs.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
