"""
fallback_dependence.py -- how often does each run depend on the PASS2 imbalance fallback?

Scans every simulation run under results/illustrative_example/ that has a
step_diagnostics.csv (base S1-S4, unidirectional companions, MPC horizon sweep,
flexibility scaling, feasibility months, the 4-day detail run), EXCLUDING the ablation
runs (results/illustrative_example/ablation/) and any smoke/ runs, and reports, per run:

  * PASS2 (imbalance-fallback) invocations incl. warm-up
  * the first PASS2 timestamp (Europe/Berlin) and whether it falls in the warm-up
  * a flag "would not complete without fallback" -- true whenever PASS2 is invoked at
    least once (incl. warm-up): with the fallback off, the run would stop at that step.
  * a timing classification, from each run's configured end time:
        none                          -- PASS2 never invoked
        warm-up only                  -- PASS2 only in the warm-up, never in the reporting window
        final simulation step only    -- the only reporting PASS2 is the configured final step
        before end of reporting period-- PASS2 at a reporting step before the final step

Sensitivity sweeps retain only the batch manifest.csv (no per-step diagnostics); those
rows use pass2_fraction_pct > 0, are classified "not classifiable" (a warm-up PASS2 and the
step position are invisible there) and are listed separately.

Output:
    results/illustrative_example/ablation/fallback_dependence.csv

Usage (from repo root):
    python examples/illustrative_example/ablation/fallback_dependence.py
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
RES = REPO_ROOT / "results" / "illustrative_example"
OUT = RES / "ablation" / "fallback_dependence.csv"
BERLIN = ZoneInfo("Europe/Berlin")

NOT_CLASSIFIABLE = "not classifiable"


def _configured_end_berlin(run_dir: Path):
    """The run's configured end time (Europe/Berlin), or None if the snapshot is missing."""
    set_p = run_dir / "settings.toml"
    if not set_p.exists():
        return None
    try:
        end = tomllib.loads(set_p.read_text(encoding="utf-8"))["simulation"]["end"]
        return pd.Timestamp(str(end)).tz_localize(BERLIN)
    except Exception:
        return None


def _classify(sd: pd.DataFrame, end_berlin) -> str:
    """Classify when the run needs the fallback, relative to its configured final step."""
    if "pass2_invoked" not in sd.columns:
        return "none"
    invoked = sd["pass2_invoked"].astype(bool)
    if not invoked.any():
        return "none"
    rep = sd[invoked & ~sd["is_warmup"].astype(bool)] if "is_warmup" in sd.columns else sd[invoked]
    if rep.empty:
        return "warm-up only"
    if end_berlin is None or "timestamp" not in rep.columns:
        return "before end of reporting period"
    ts = pd.to_datetime(rep["timestamp"], utc=True).dt.tz_convert(BERLIN)
    return "final simulation step only" if (ts == end_berlin).all() else "before end of reporting period"


def _from_step_diagnostics(run_dir: Path) -> dict:
    sd = pd.read_csv(run_dir / "step_diagnostics.csv")
    invoked = sd["pass2_invoked"].astype(bool) if "pass2_invoked" in sd.columns else pd.Series([], dtype=bool)
    count = int(invoked.sum())
    first_ts = ""
    first_in_warmup = ""
    if count:
        first = sd[invoked].iloc[0]
        first_ts = str(first["timestamp"]) if "timestamp" in sd.columns else ""
        first_in_warmup = bool(first["is_warmup"]) if "is_warmup" in sd.columns else ""
    return {
        "source": "step_diagnostics",
        "pass2_steps_incl_warmup": count,
        "first_pass2_timestamp": first_ts,
        "first_pass2_in_warmup": first_in_warmup,
        "would_not_complete_without_fallback": bool(count),
        "classification": _classify(sd, _configured_end_berlin(run_dir)),
        "note": "",
    }


def _discover_step_runs() -> list[tuple[str, Path]]:
    """
    (run_id, run_dir) for every run under results/illustrative_example/ with a
    step_diagnostics.csv, EXCLUDING the ablation/ runs and any smoke/ runs.
    """
    runs: list[tuple[str, Path]] = []
    for sd_path in sorted(RES.glob("**/step_diagnostics.csv")):
        run_dir = sd_path.parent
        parts = run_dir.relative_to(RES).parts
        if "ablation" in parts or "smoke" in parts:
            continue
        run_id = run_dir.relative_to(RES).as_posix()
        runs.append((run_id, run_dir))
    return runs


def _sensitivity_rows() -> list[dict]:
    """Manifest-only rows for the sensitivity sweeps (no per-step diagnostics retained)."""
    man_p = RES / "sensitivity" / "manifest.csv"
    if not man_p.exists():
        return []
    man = pd.read_csv(man_p)
    rows: list[dict] = []
    for _, r in man.iterrows():
        stem = Path(str(r.get("config", ""))).stem
        if stem in ("base_s3", "default"):
            continue  # the baseline is the same setup as the base S3 run (already covered)
        frac = float(r["pass2_fraction_pct"]) if pd.notna(r.get("pass2_fraction_pct")) else 0.0
        rows.append(
            {
                "run_id": f"sensitivity/{stem}",
                "run_dir": "sensitivity/manifest.csv",
                "source": "manifest",
                "pass2_steps_incl_warmup": "",  # not retained per run
                "first_pass2_timestamp": "",
                "first_pass2_in_warmup": "",
                "would_not_complete_without_fallback": frac > 0.0,
                "classification": NOT_CLASSIFIABLE,
                "note": "reporting period only (lower bound)",
            }
        )
    return rows


def main() -> int:
    rows: list[dict] = []
    for run_id, run_dir in _discover_step_runs():
        rec = {"run_id": run_id, "run_dir": run_dir.relative_to(REPO_ROOT).as_posix()}
        rec.update(_from_step_diagnostics(run_dir))
        rows.append(rec)
    rows.extend(_sensitivity_rows())

    df = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)

    n_invoke = int(df["would_not_complete_without_fallback"].astype(bool).sum())
    m = len(df)
    print(f"wrote {m} rows -> {OUT.relative_to(REPO_ROOT)}  (ablation/ and smoke/ runs excluded)")
    print(f"{n_invoke} of {m} runs invoke PASS2 at least once (incl. warm-up)")

    classifiable = df[df["classification"] != NOT_CLASSIFIABLE]
    manifest_only = df[df["classification"] == NOT_CLASSIFIABLE]
    if len(classifiable):
        print("\nfallback-timing classification (per-step runs):")
        print(classifiable["classification"].value_counts().to_dict())
    with pd.option_context("display.width", 220, "display.max_columns", 20):
        show = classifiable[classifiable["would_not_complete_without_fallback"].astype(bool)]
        if len(show):
            print("\nruns depending on the fallback:")
            print(
                show[
                    [
                        "run_id",
                        "source",
                        "pass2_steps_incl_warmup",
                        "first_pass2_timestamp",
                        "first_pass2_in_warmup",
                        "classification",
                    ]
                ].to_string(index=False)
            )
        if len(manifest_only):
            print("\nmanifest-only runs (not classifiable; reporting-period lower bound):")
            print(
                manifest_only[["run_id", "source", "would_not_complete_without_fallback", "note"]].to_string(
                    index=False
                )
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
