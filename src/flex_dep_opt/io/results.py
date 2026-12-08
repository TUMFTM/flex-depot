from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from flex_dep_opt.config.settings import Settings
from flex_dep_opt.io.time import LOCAL_TIMEZONE


def _as_path(path: str | Path) -> Path:
    """Normalize path input and ensure parent directory exists."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def save_dispatch_to_csv(
    df: pd.DataFrame,
    path: str | Path,
    *,
    include_time_column: bool = True,
    time_col: str = "time",
    output_tz: str = LOCAL_TIMEZONE,
) -> str:
    """
    Save a dispatch-like DataFrame to CSV with the timestamp as a dedicated
    column named `time_col` (not an unnamed index column).

    The DataFrame must have a DatetimeIndex or already carry a `time_col` column.

    Returns
    -------
    str
        Absolute path to the written file.
    """
    out = _as_path(path)

    out_df = df
    if include_time_column:
        if isinstance(df.index, pd.DatetimeIndex):
            out_df = df.copy()
            if out_df.index.tz is not None and output_tz:
                out_df.index = out_df.index.tz_convert(output_tz)
            out_df = out_df.reset_index().rename(columns={"index": time_col})
        elif time_col not in df.columns:
            raise ValueError(
                f"include_time_column=True, but df has no DatetimeIndex and no '{time_col}' column."
            )

    out_df.to_csv(out, index=False)
    return str(out.resolve())


def save_table_to_csv(df: pd.DataFrame, path: str | Path, *, output_tz: str = LOCAL_TIMEZONE) -> str:
    """
    Save any table-like DataFrame to CSV exactly as provided (index not written).

    Use this for tables where the index has no semantic meaning (e.g. commit logs).
    """
    out = _as_path(path)
    out_df = df.copy()
    if output_tz:
        for col in out_df.columns:
            if pd.api.types.is_datetime64_any_dtype(out_df[col]):
                series = out_df[col]
                if getattr(series.dt, "tz", None) is not None:
                    out_df[col] = series.dt.tz_convert(output_tz)
    out_df.to_csv(out, index=False)
    return str(out.resolve())


def save_summary_to_csv(summary: Mapping[str, Any], path: str | Path) -> str:
    """
    Save a summary/metrics dict (KPIs) to a single-row CSV file.

    Parameters
    ----------
    summary:
        Mapping of KPI name -> value.
    path:
        Output path.

    Returns
    -------
    str
        Absolute path to the written file.
    """
    out = _as_path(path)
    pd.DataFrame([dict(summary)]).to_csv(out, index=False)
    return str(out.resolve())


def _slugify(name: str) -> str:
    """Make a filesystem-friendly run name."""
    s = name.strip()
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"[^A-Za-z0-9_\-]", "", s)
    return s or "run"


def make_run_dir(base_dir: str | Path, run_name: str, *, tz: str = "Europe/Berlin") -> Path:
    """
    Create a unique run directory: <base>/<run_name>__<YYYY-MM-DD_HH-MM-SS>.

    Returns the created directory path.
    """
    base = Path(base_dir)
    base.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(ZoneInfo(tz)).strftime("%Y-%m-%d_%H-%M-%S")
    folder = base / f"{_slugify(run_name)}__{ts}"
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def write_latest_run_pointer(run_dir: str | Path, results_root: str | Path = "results") -> str:
    """
    Write a pointer file results/LATEST.txt containing the absolute path to the latest run directory.
    """
    run_dir = Path(run_dir).resolve()

    root = Path(results_root)
    root.mkdir(parents=True, exist_ok=True)

    latest_path = root / "LATEST.txt"
    latest_path.write_text(str(run_dir), encoding="utf-8")
    return str(latest_path.resolve())


def read_latest_run_pointer(results_root: str | Path = "results") -> Path:
    """
    Read results/LATEST.txt and return the referenced run directory.
    """
    root = Path(results_root)
    latest_path = root / "LATEST.txt"

    if not latest_path.exists():
        raise FileNotFoundError(
            f"No latest run pointer found at {latest_path.resolve()}. Run `run-sim` first."
        )

    run_dir = Path(latest_path.read_text(encoding="utf-8").strip())

    if not run_dir.exists():
        raise FileNotFoundError(f"Latest run directory from LATEST.txt does not exist: {run_dir}")

    return run_dir


def save_run_info_txt(
    *,
    run_dir: str | Path,
    simulation_name: str,
    config_path: str | Path | None,
    solver_name: str,
    start_time: datetime,
    end_time: datetime,
    tz: str = "Europe/Berlin",
) -> str:
    """
    Save run metadata into run_info.txt.
    """
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)

    tzinfo = ZoneInfo(tz)

    # Ensure timezone-aware timestamps
    if start_time.tzinfo is None:
        start_time = start_time.replace(tzinfo=tzinfo)
    if end_time.tzinfo is None:
        end_time = end_time.replace(tzinfo=tzinfo)

    duration_s = (end_time - start_time).total_seconds()

    lines = [
        f"simulation.name: {simulation_name}",
        f"solver: {solver_name}",
        f"config_path: {Path(config_path).resolve() if config_path else '(not provided)'}",
        f"started_at: {start_time.astimezone(tzinfo).isoformat()}",
        f"finished_at: {end_time.astimezone(tzinfo).isoformat()}",
        f"duration_seconds: {duration_s:.2f}",
    ]

    out_path = run_dir / "run_info.txt"
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(out_path.resolve())


@dataclass
class SimulationResult:
    settings: Settings
    dispatch: pd.DataFrame
    commits: pd.DataFrame
    fcr_commits: pd.DataFrame
    started_at: datetime
    finished_at: datetime
    # Per-step timing and model-size diagnostics and run-level reproducibility
    # metadata. Both are optional instrumentation: they are written only when
    # present, so a result built without them keeps the original file set.
    step_diagnostics: pd.DataFrame = field(default_factory=pd.DataFrame)
    metadata: dict[str, Any] | None = None

    def save(self, run_dir: str | Path) -> Path:
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)

        self.settings.save_to_toml(run_dir / "settings.toml")

        if not self.dispatch.empty:
            save_dispatch_to_csv(
                self.dispatch, run_dir / "dispatch.csv", include_time_column=True, output_tz=LOCAL_TIMEZONE
            )
        if not self.commits.empty:
            save_table_to_csv(self.commits, run_dir / "commit.csv", output_tz=LOCAL_TIMEZONE)
        if not self.fcr_commits.empty:
            save_table_to_csv(self.fcr_commits, run_dir / "fcr_commit.csv", output_tz=LOCAL_TIMEZONE)
        if self.step_diagnostics is not None and not self.step_diagnostics.empty:
            save_table_to_csv(
                self.step_diagnostics, run_dir / "step_diagnostics.csv", output_tz=LOCAL_TIMEZONE
            )
        if self.metadata is not None:
            (run_dir / "run_metadata.json").write_text(
                json.dumps(self.metadata, indent=2, default=str), encoding="utf-8"
            )

        save_run_info_txt(
            run_dir=run_dir,
            simulation_name=self.settings.simulation.name.strip(),
            config_path=self.settings.get_source_path(),
            solver_name=self.settings.simulation.solver,
            start_time=self.started_at,
            end_time=self.finished_at,
            tz=LOCAL_TIMEZONE,
        )
        return run_dir

    @classmethod
    def load(cls, run_dir: str | Path, settings: Settings | None = None) -> SimulationResult:
        run_dir = Path(run_dir)

        if settings is None:
            settings_path = run_dir / "settings.toml"
            if not settings_path.exists():
                raise FileNotFoundError(
                    f"No settings.toml found in {run_dir}. Pass an explicit config with --config."
                )
            settings = Settings.from_toml(settings_path)

        dispatch_csv = run_dir / "dispatch.csv"
        commit_csv = run_dir / "commit.csv"
        fcr_commit_csv = run_dir / "fcr_commit.csv"
        if not dispatch_csv.exists():
            raise FileNotFoundError(f"Dispatch CSV not found: {dispatch_csv.resolve()}")
        if not commit_csv.exists():
            raise FileNotFoundError(f"Commit CSV not found: {commit_csv.resolve()}")

        dispatch = pd.read_csv(dispatch_csv)
        if "time" not in dispatch.columns:
            raise ValueError(f"{dispatch_csv} must contain a 'time' column.")
        dispatch = dispatch.set_index(pd.to_datetime(dispatch.pop("time"), utc=True))

        commits = pd.read_csv(commit_csv)
        for col in ("delivery_time", "current_time"):
            if col in commits.columns:
                commits[col] = pd.to_datetime(commits[col], utc=True)

        fcr_commits = pd.DataFrame()
        if fcr_commit_csv.exists():
            fcr_commits = pd.read_csv(fcr_commit_csv)
            for col in ("slot_start", "committed_at"):
                if col in fcr_commits.columns:
                    fcr_commits[col] = pd.to_datetime(fcr_commits[col], utc=True).dt.tz_convert(
                        LOCAL_TIMEZONE
                    )

        run_info = _read_run_info(run_dir / "run_info.txt")
        return cls(
            settings=settings,
            dispatch=dispatch,
            commits=commits,
            fcr_commits=fcr_commits,
            started_at=datetime.fromisoformat(run_info["started_at"]),
            finished_at=datetime.fromisoformat(run_info["finished_at"]),
        )


def _read_run_info(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split(": ", 1) for line in lines if ": " in line)
