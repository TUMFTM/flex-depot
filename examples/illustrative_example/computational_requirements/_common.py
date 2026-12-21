"""
Shared helpers for the computational-requirements and scalability analysis of the
illustrative example.

Collects everything the runtime-overview, horizon-sweep, flexibility-scaling and
plotting scripts have in common: repo-relative paths, reading the per-step
diagnostics written by the MPC workflow, per-step timing statistics, a booktabs
LaTeX table writer, the flexibility-band scaling helper, the minimum-horizon
derivation from the configured gate closures, solver availability checks and a
small resumable run executor.

All paths are derived with `pathlib` relative to the repository root; nothing is
hard-coded to an absolute location.
"""

from __future__ import annotations

import subprocess
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pandas as pd

from flex_dep_opt.config.settings import Settings
from flex_dep_opt.io.inputs import load_inputs, simulation_window
from flex_dep_opt.io.time import LOCAL_TIMEZONE
from flex_dep_opt.workflows.mpc_workflow import simulate
from flex_dep_opt.workflows.postprocessing_workflow import postprocess_mpc_results

# --- Repository-relative paths ------------------------------------------------
HERE = Path(__file__).resolve().parent
EXAMPLE_DIR = HERE.parent
REPO_ROOT = EXAMPLE_DIR.parent.parent
RESULTS_ROOT = REPO_ROOT / "results" / "illustrative_example" / "computational_requirements"
FIGURES_DIR = RESULTS_ROOT / "figures"
TABLES_DIR = RESULTS_ROOT / "tables"

# Scenario config files (reused verbatim as the sweep bases).
SCENARIO_TOML = {
    "s1": EXAMPLE_DIR / "settings_s1.toml",
    "s2": EXAMPLE_DIR / "settings_s2.toml",
    "s3": EXAMPLE_DIR / "settings_s3.toml",
    "s4": EXAMPLE_DIR / "settings_s4.toml",
}
# The quick-start 4-day detail window is the base period for the horizon and
# flexibility sweeps (same parameters as S3).
QUICKSTART_TOML = REPO_ROOT / "src" / "flex_dep_opt" / "config" / "settings_quickstart.toml"

# Flexibility-band columns scaled with the fleet size (power/energy bounds and the
# reference driving energy per step). The time column is left untouched.
_BAND_SCALE_COLUMNS = (
    "Power_lower_kW",
    "Power_upper_kW",
    "Capacity_lower_kWh",
    "Capacity_upper_kWh",
    "Ref_driving_energy_kWh",
)


# =============================================================================
# Gate-closure-derived minimum horizon
# =============================================================================
def _parse_hhmm(value: str) -> float:
    hh, mm = value.split(":")
    return int(hh) + int(mm) / 60.0


def min_horizon_hours(settings: Settings) -> float:
    """
    Smallest MPC horizon (hours) that still lets every enabled gate close on a
    full window: from the gate-closure time to the end of the delivery day.

    For a gate that closes on D-1 at HH:MM the window must reach the end of day
    D, i.e. ``(24 - HH:MM) + 24`` hours (DA 12:00 -> 36 h, FCR 08:00 -> 40 h). A
    same-day gate needs ``24 - HH:MM`` hours. The binding bound is the maximum
    over the enabled gated markets.
    """
    opt = settings.optimization
    bounds: list[float] = []

    if opt.markets.dayahead.enabled:
        da = opt.trading.dayahead
        gate = _parse_hhmm(da.gate_closure_hour)
        bounds.append((24.0 - gate) + (24.0 if da.closes_previous_day else 0.0))

    if opt.trading.fcr.enabled:
        fcr = opt.trading.fcr
        gate = _parse_hhmm(fcr.gate_closure_hour)
        bounds.append((24.0 - gate) + (24.0 if fcr.gate_closure_closes_previous_day else 0.0))

    return max(bounds) if bounds else 24.0


# =============================================================================
# Flexibility-band scaling
# =============================================================================
def scale_flexibility_bands(bounds: pd.DataFrame, k: float) -> pd.DataFrame:
    """
    Return a copy of the flexibility bands scaled by factor `k`.

    Power bounds, energy bounds and the reference driving energy are multiplied
    by `k`; the time column is unchanged. FCR block size, prices, efficiencies,
    cycling costs and penalties are configuration scalars and are scaled
    elsewhere (grid connection, reference peak) or left as is.
    """
    scaled = bounds.copy()
    for col in _BAND_SCALE_COLUMNS:
        if col in scaled.columns:
            scaled[col] = scaled[col].astype(float) * float(k)
    return scaled


def write_scaled_bands(source_csv: Path, k: float, out_csv: Path) -> Path:
    """Read the band CSV, scale it by `k` and write it as a derived input file."""
    bounds = pd.read_csv(source_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    scale_flexibility_bands(bounds, k).to_csv(out_csv, index=False)
    return out_csv


def apply_flexibility_scale(settings: Settings, k: float, bounds_file: str | Path) -> Settings:
    """
    Point `settings` at the scaled band file and scale the grid connection limit
    and the reference peak by `k`, so the grid connection does not artificially
    cap the scaled fleet. Mutates and returns `settings`.
    """
    settings.optimization.flexibility.bounds_file = str(bounds_file)
    settings.optimization.depot.grid_connection_limit *= k
    nt = settings.optimization.net_tariff
    if nt.reference_peak_kw is not None:
        nt.reference_peak_kw *= k
    return settings


# =============================================================================
# Reading the per-step diagnostics
# =============================================================================
def load_step_diagnostics(run_dir: str | Path) -> pd.DataFrame:
    """Load `step_diagnostics.csv` with the timestamp parsed to UTC."""
    path = Path(run_dir) / "step_diagnostics.csv"
    if not path.exists():
        raise FileNotFoundError(f"No step_diagnostics.csv in {run_dir}")
    df = pd.read_csv(path)
    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    if "is_warmup" in df.columns:
        df["is_warmup"] = df["is_warmup"].astype(bool)
    if "pass2_invoked" in df.columns:
        df["pass2_invoked"] = df["pass2_invoked"].astype(bool)
    return df


def full_window_steps(
    diagnostics: pd.DataFrame,
    *,
    report_start: pd.Timestamp | None = None,
    window_end: pd.Timestamp | None = None,
    include_warmup: bool = False,
) -> pd.DataFrame:
    """
    Keep only steps whose optimization window was not truncated (the common,
    full-length window of the run), optionally restricted to a reporting window.

    Restricting to `[report_start, window_end]` and dropping the truncated
    end-of-simulation steps makes the evaluated step set identical across
    horizons / scaling factors.
    """
    df = diagnostics
    if not include_warmup and "is_warmup" in df.columns:
        df = df[~df["is_warmup"]]
    if report_start is not None:
        df = df[df["timestamp"] >= report_start]
    if window_end is not None:
        df = df[df["timestamp"] <= window_end]
    if df.empty:
        return df
    full = int(df["window_length_steps"].max())
    return df[df["window_length_steps"] == full]


# =============================================================================
# Per-step timing statistics
# =============================================================================
def _dist_stats(series: pd.Series, prefix: str) -> dict[str, float]:
    return {
        f"{prefix}_mean_s": float(series.mean()),
        f"{prefix}_median_s": float(series.median()),
        f"{prefix}_p5_s": float(series.quantile(0.05)),
        f"{prefix}_p95_s": float(series.quantile(0.95)),
        f"{prefix}_max_s": float(series.max()),
    }


def step_time_stats(diagnostics: pd.DataFrame) -> dict[str, Any]:
    """
    Summarize the per-step timing and model size of a set of diagnostic rows.

    Returns step counts, per-step time distributions (total and build / solve /
    other), the median solver-reported time, the total runtime, the number of
    PASS2 steps and the median model size.
    """
    out: dict[str, Any] = {"n_steps": int(len(diagnostics))}
    if diagnostics.empty:
        return out

    solve = diagnostics["t_solve_pass1_s"].fillna(0.0) + diagnostics["t_solve_pass2_s"].fillna(0.0)
    out.update(_dist_stats(diagnostics["t_step_total_s"], "total"))
    out.update(_dist_stats(diagnostics["t_build_s"], "build"))
    out.update(_dist_stats(solve, "solve"))
    out.update(_dist_stats(diagnostics["t_other_s"], "other"))

    out["solver_reported_median_s"] = float(diagnostics["t_solver_reported_s"].median())
    out["total_runtime_s"] = float(diagnostics["t_step_total_s"].sum())
    out["pass2_steps"] = int(diagnostics["pass2_invoked"].sum())

    for col in ("n_variables", "n_continuous", "n_binary", "n_integer", "n_constraints"):
        if col in diagnostics.columns and diagnostics[col].notna().any():
            out[f"{col}_median"] = float(diagnostics[col].median())
    return out


# =============================================================================
# LaTeX (booktabs) table writer
# =============================================================================
def _latex_escape(text: str) -> str:
    for old, new in (("_", r"\_"), ("%", r"\%"), ("&", r"\&"), ("#", r"\#")):
        text = text.replace(old, new)
    return text


def booktabs_latex(
    df: pd.DataFrame,
    *,
    caption: str | None = None,
    label: str | None = None,
    float_format: str = "%.3f",
) -> str:
    """Render a DataFrame as a booktabs LaTeX table string."""
    cols = list(df.columns)
    lines = [r"\begin{table}[htbp]", r"\centering"]
    if caption:
        lines.append(rf"\caption{{{caption}}}")
    if label:
        lines.append(rf"\label{{{label}}}")
    lines.append(r"\begin{tabular}{" + "l" * len(cols) + "}")
    lines.append(r"\toprule")
    lines.append(" & ".join(_latex_escape(str(c)) for c in cols) + r" \\")
    lines.append(r"\midrule")
    for _, row in df.iterrows():
        cells = []
        for col in cols:
            value = row[col]
            if isinstance(value, float):
                cells.append(float_format % value)
            else:
                cells.append(_latex_escape(str(value)))
        lines.append(" & ".join(cells) + r" \\")
    lines.append(r"\bottomrule")
    lines.append(r"\end{tabular}")
    lines.append(r"\end{table}")
    return "\n".join(lines)


def write_table(df: pd.DataFrame, csv_path: Path, *, caption: str, label: str) -> None:
    """Write a summary table as both CSV and a booktabs LaTeX file."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(csv_path, index=False)
    tex_path = csv_path.with_suffix(".tex")
    tex_path.write_text(booktabs_latex(df, caption=caption, label=label), encoding="utf-8")


# =============================================================================
# Solver availability
# =============================================================================
def solver_available(solver_name: str) -> bool:
    """
    True if the named solver can actually solve a trivial model.

    A probe solve is used (not just Pyomo's `available()`) so an installed but
    unlicensed solver — e.g. Gurobi with an expired license — is detected and
    skipped cleanly instead of failing every run of the sweep.
    """
    import pyomo.environ as pyo

    from flex_dep_opt.opt.solve import _apply_solver_options, _make_solver

    try:
        opt = _make_solver(solver_name)
        m = pyo.ConcreteModel()
        m.x = pyo.Var(bounds=(0, 1))
        m.obj = pyo.Objective(expr=m.x, sense=pyo.maximize)
        _apply_solver_options(opt, solver_name.lower(), silent=True)
        opt.solve(m)
        return True
    except Exception:
        return False


def resolve_solvers(requested: list[str]) -> list[str]:
    """
    Filter the requested solvers to the available ones.

    Unavailable solvers are skipped with a note (e.g. Gurobi without a license,
    or CBC not on PATH) so a sweep still runs on whatever is installed.
    """
    resolved: list[str] = []
    for solver in requested:
        if solver_available(solver):
            resolved.append(solver)
        else:
            print(f"NOTE: solver '{solver}' not available -- skipping its runs.")
    return resolved


# =============================================================================
# Resumable run executor
# =============================================================================
def quickstart_report_window(settings: Settings) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Return `(report_start, report_end)` in UTC for a settings object."""
    _, report_start, report_end = simulation_window(settings)
    return report_start, report_end


def execute_run(
    settings: Settings,
    run_dir: Path,
    *,
    postprocess_settings: Settings | None = None,
    require_coverage_until: pd.Timestamp | None = None,
    force: bool = False,
    progress: bool = False,
) -> dict[str, Any]:
    """
    Run one simulation point (sim + postprocess) into `run_dir`, resumable.

    Skips the run when `kpis.csv` already exists unless `force`. On failure the
    traceback is written to `FAILED.txt` and a `failed` status is returned so a
    sweep can continue. When `postprocess_settings` is given it is used for the
    evaluation (e.g. to settle KPIs on the quick-start window while the sim ran
    on an extended window so the evaluated steps keep full horizons).
    """
    run_dir = Path(run_dir)
    kpis_csv = run_dir / "kpis.csv"
    if kpis_csv.exists() and not force:
        return {"status": "skipped", "run_dir": str(run_dir)}

    run_dir.mkdir(parents=True, exist_ok=True)
    try:
        inputs = load_inputs(settings)
        if require_coverage_until is not None:
            last = inputs.index[-1]
            if last < require_coverage_until:
                raise ValueError(
                    f"Input data ends at {last.tz_convert(LOCAL_TIMEZONE)} but the analysis needs "
                    f"coverage until {require_coverage_until.tz_convert(LOCAL_TIMEZONE)}; "
                    "shorten the horizon/factor or extend the input series."
                )
        result = simulate(settings, inputs, progress=progress)
        result.save(run_dir)
        postprocess_mpc_results(postprocess_settings or settings, run_dir=run_dir)
        return {"status": "ok", "run_dir": str(run_dir)}
    except Exception as exc:  # noqa: BLE001 - one failed point must not abort the sweep
        tb = traceback.format_exc()
        (run_dir / "FAILED.txt").write_text(f"Error: {exc}\n\n{tb}", encoding="utf-8")
        return {"status": "failed", "run_dir": str(run_dir), "error": str(exc)}


def read_kpis(run_dir: str | Path) -> dict[str, Any]:
    """Return the single-row kpis.csv as a dict, or {} if absent."""
    path = Path(run_dir) / "kpis.csv"
    if not path.exists():
        return {}
    return pd.read_csv(path).iloc[0].to_dict()


def dispatch_isolated_runs(
    script: Path,
    n_tasks: int,
    child_argv: list[str],
    *,
    parallel: int = 1,
    force: bool = False,
) -> None:
    """
    Run each sweep task in its own subprocess for full solver isolation.

    HiGHS (appsi) and Gurobi must not share a process: once Gurobi is initialized
    in a process, subsequent HiGHS solves fail. Each task therefore runs in a
    fresh `python <script> --run-one <i> <child_argv>` subprocess that only ever
    touches that task's solver. `child_argv` must deterministically rebuild the
    same task list in the child (same scenarios/horizons/factors/solvers/out/
    repeats), so index `i` selects the same task.
    """
    base = [sys.executable, str(script)]
    extra = ["--force"] if force else []
    commands = [base + ["--run-one", str(i)] + child_argv + extra for i in range(n_tasks)]

    if parallel > 1:
        with ThreadPoolExecutor(max_workers=parallel) as pool:
            list(pool.map(lambda cmd: subprocess.run(cmd, check=False), commands))
    else:
        for cmd in commands:
            subprocess.run(cmd, check=False)
