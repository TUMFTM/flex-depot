"""Collect reproducibility metadata for a simulation run.

Captures the compute environment (CPU, memory, OS, Python/Pyomo/solver
versions), the solver options in force, the git state of the working tree and
the wall-clock timing totals of the rolling-horizon loop. Written next to the
per-step diagnostics as ``run_metadata.json`` so a run's timings can be read
back together with the hardware they were measured on.
"""

from __future__ import annotations

import platform
import subprocess
import sys
from datetime import datetime
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import pandas as pd

    from flex_dep_opt.config.settings import Settings

# Timing columns of step_diagnostics whose per-run sums are reported in the metadata.
_TIME_SUM_COLUMNS = (
    "t_build_s",
    "t_solve_pass1_s",
    "t_solve_pass2_s",
    "t_other_s",
    "t_step_total_s",
)


def _git_info(repo_dir: Path) -> dict[str, Any]:
    """Return the current git commit hash and whether the working tree is dirty."""
    info: dict[str, Any] = {"git_commit": None, "git_dirty": None}
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        ).stdout
        info["git_commit"] = commit
        info["git_dirty"] = bool(status.strip())
    except (subprocess.SubprocessError, OSError):
        # Not a git checkout, or git unavailable: leave the defaults (None).
        pass
    return info


def _package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _solver_version(solver_name: str) -> str | None:
    """Best-effort version of the solver backend's Python package."""
    pkg_by_solver = {"highs": "highspy", "gurobi": "gurobipy", "cbc": "pyomo"}
    pkg = pkg_by_solver.get(solver_name.lower())
    return _package_version(pkg) if pkg else None


def _hardware_info() -> dict[str, Any]:
    """CPU model, logical core count and total RAM (RAM via optional psutil)."""
    info: dict[str, Any] = {
        "cpu_model": platform.processor() or None,
        "cpu_count_logical": None,
        "ram_total_gb": None,
    }
    try:
        import os

        info["cpu_count_logical"] = os.cpu_count()
    except Exception:
        pass
    try:
        import psutil  # optional; not a hard dependency

        info["ram_total_gb"] = round(psutil.virtual_memory().total / 1024**3, 2)
    except Exception:
        # psutil not installed: RAM stays None (reported as null in JSON).
        pass
    return info


def collect_run_metadata(
    settings: Settings,
    step_diagnostics: pd.DataFrame,
    *,
    started_at: datetime,
    finished_at: datetime,
    repo_dir: Path | None = None,
) -> dict[str, Any]:
    """
    Build the run-metadata dict written as ``run_metadata.json``.

    Combines the compute environment, solver options, git state, the overall
    wall-clock time and the per-run sums of the step-timing columns.
    """
    sim = settings.simulation
    repo_dir = repo_dir or Path.cwd()

    env = {
        "os": platform.platform(),
        "python_version": sys.version.split()[0],
        "pyomo_version": _package_version("pyomo"),
        "solver": sim.solver,
        "solver_version": _solver_version(sim.solver),
        **_hardware_info(),
    }

    solver_options = {
        "mip_gap": sim.solver_mip_gap,
        "time_limit_s": sim.solver_time_limit_s,
        "threads": sim.solver_threads,
    }

    wall_clock_s = (finished_at - started_at).total_seconds()
    time_sums = {}
    if step_diagnostics is not None and not step_diagnostics.empty:
        time_sums = {
            f"sum_{col}": float(step_diagnostics[col].sum())
            for col in _TIME_SUM_COLUMNS
            if col in step_diagnostics.columns
        }

    return {
        "simulation_name": sim.name.strip(),
        "n_steps": int(len(step_diagnostics)) if step_diagnostics is not None else 0,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "wall_clock_s": wall_clock_s,
        "environment": env,
        "solver_options": solver_options,
        **_git_info(repo_dir),
        "time_sums": time_sums,
    }
