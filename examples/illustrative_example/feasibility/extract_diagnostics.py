"""
extract_diagnostics.py -- per-run reliability / feasibility diagnostics.

Scans every simulation run relevant to the reliability analysis and writes ONE row
per run to feasibility/per_run_diagnostics.csv. It reads the
raw per-step artefacts, so it is correct regardless of KPI-summary quirks:

  * PASS2 (imbalance fallback) count / fraction / longest consecutive streak
        <- step_diagnostics.csv  (pass2_invoked over non-warm-up steps)
  * per-step runtime (total/median/P95/max)
        <- step_diagnostics.csv  (t_step_total_s over non-warm-up steps)
  * imbalance import/export volume + cost, energy-band slack, clipping
        <- dispatch.csv          (per-step reporting series; the source of the KPIs)

Runs covered (auto-discovered on the filesystem + the four prepared month runs):
  - base S1-S4 (Feb)                 results/illustrative_example/s{1..4}
  - unidirectional S1-S4 (Feb)       results/illustrative_example/s{1..4}_uni
  - MPC horizon sweep                .../computational_requirements/horizon_sweep/*
  - flexibility scaling gamma        .../computational_requirements/flexibility_scaling/*
  - 4-day detail quickstart          results/illustrative_example/detail_4day
  - NEW month runs S3/S4 x Mar/Apr   results/illustrative_example/feasibility/<run_id>  (pending until run)
  - sensitivity sweeps eta/ccyc/kda/kid  (manifest.csv only; per-run dirs not retained)

status per run:
  completed             -> dispatch present with the expected number of reporting steps
  aborted               -> dispatch present but shorter than expected (infeasible / timeout / error)
  incomplete_diagnostics-> finished but some diagnostic files missing (e.g. no step_diagnostics,
                           or sensitivity runs for which only the batch manifest survives)
  pending               -> run directory does not exist yet (not computed)

This script runs NOW on the existing outputs and again, unchanged, after new runs.

Usage (from repo root):
    PYTHONPATH=src .venv/Scripts/python.exe \
        examples/illustrative_example/feasibility/extract_diagnostics.py
"""

from __future__ import annotations

import json
import subprocess
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

BERLIN = ZoneInfo("Europe/Berlin")
HEAD = "90846f8"
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RES = REPO / "results" / "illustrative_example"
RESULTS_FEAS = RES / "feasibility"  # all feasibility run outputs + derived tables live here
RUNS_DIR = RESULTS_FEAS  # new month runs: results/illustrative_example/feasibility/<run_id>/
OUT = RESULTS_FEAS / "per_run_diagnostics.csv"

_commit_cache: dict[str, str] = {}


def commit_status(c: str | None) -> str:
    if not c:
        return "unknown"
    key = c[:12]
    if key not in _commit_cache:
        is_obj = (
            subprocess.run(
                ["git", "cat-file", "-t", c], cwd=REPO, capture_output=True, text=True
            ).stdout.strip()
            == "commit"
        )
        if not is_obj:
            _commit_cache[key] = f"OUTDATED/UNRESOLVABLE ({c[:8]} not in repo)"
        else:
            anc = subprocess.run(["git", "merge-base", "--is-ancestor", c, "HEAD"], cwd=REPO).returncode == 0
            _commit_cache[key] = (
                f"current-lineage ({c[:8]})" if anc else f"OUTDATED ({c[:8]} not ancestor of {HEAD})"
            )
    return _commit_cache[key]


def expected_dispatch_rows(start: str, end: str) -> int:
    """Reporting dispatch rows the framework writes = 15-min points inclusive of both ends (DST-aware)."""
    s = pd.Timestamp(str(start)).tz_localize(BERLIN)
    e = pd.Timestamp(str(end)).tz_localize(BERLIN)
    return len(pd.date_range(s, e, freq="15min", inclusive="both"))


def longest_true_streak(mask: np.ndarray) -> int:
    best = cur = 0
    for v in mask:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best


@dataclass
class RunRef:
    run_id: str
    category: str
    varied_dim: str
    varied_value: str
    scenario: str
    solver: str
    window: str
    run_dir: Path | None = None  # filesystem run dir (may not exist yet)
    manifest_stem: str | None = None  # sensitivity: row in manifest.csv
    extra: dict = field(default_factory=dict)


def _dispatch_diag(dispatch: pd.DataFrame) -> dict:
    n = len(dispatch)
    dt_h = 0.25
    try:
        t = pd.to_datetime(dispatch["time"], utc=True)
        if len(t) > 1:
            dt_h = (t.iloc[1] - t.iloc[0]).total_seconds() / 3600.0
    except Exception:
        pass

    def col(name):
        return (
            dispatch[name].astype(float).fillna(0.0) if name in dispatch.columns else pd.Series(np.zeros(n))
        )

    clip = col("clip_lb_kwh").add(col("clip_ub_kwh"), fill_value=0.0)
    eslack = col("e_slack_up_kwh").add(col("e_slack_dn_kwh"), fill_value=0.0)
    reserve = col("reserve_slack_up_kwh").add(col("reserve_slack_dn_kwh"), fill_value=0.0)
    if "imb_volume_kwh" in dispatch.columns:
        imp = col("p_imb_pos_kw").clip(lower=0).abs() * dt_h
        exp = (-col("p_imb_neg_kw")).clip(lower=0).abs() * dt_h
        # fall back to generic magnitude split if signed cols absent
        if (imp.abs().sum() + exp.abs().sum()) == 0 and col("imb_volume_kwh").sum() > 0:
            imp = col("p_imb_pos_kw").abs() * dt_h
            exp = col("p_imb_neg_kw").abs() * dt_h
    else:
        imp = col("p_imb_pos_kw").abs() * dt_h
        exp = col("p_imb_neg_kw").abs() * dt_h
    return {
        "imb_import_kwh": round(float(imp.sum()), 3),
        "imb_export_kwh": round(float(exp.sum()), 3),
        "imb_volume_kwh": round(float(imp.sum() + exp.sum()), 3),
        "eslack_steps": int((eslack > 1e-6).sum()),
        "eslack_sum_kwh": round(float(eslack.sum()), 3),
        "eslack_max_kwh": round(float(eslack.max()) if n else 0.0, 3),
        "reserve_slack_steps": int((reserve > 1e-6).sum()),
        "reserve_slack_sum_kwh": round(float(reserve.sum()), 3),
        "reserve_slack_max_kwh": round(float(reserve.max()) if n else 0.0, 3),
        "clip_events": int((clip > 1e-9).sum()),
        "clip_sum_kwh": round(float(clip.sum()), 3),
        "clip_max_kwh": round(float(clip.max()) if n else 0.0, 3),
    }


def _empty_metrics() -> dict:
    keys = [
        "n_reporting_steps",
        "pass2_steps",
        "pass2_pct",
        "pass2_longest_streak",
        "imb_import_kwh",
        "imb_export_kwh",
        "imb_volume_kwh",
        "imb_cost_eur",
        "eslack_steps",
        "eslack_sum_kwh",
        "eslack_max_kwh",
        "reserve_slack_steps",
        "reserve_slack_sum_kwh",
        "reserve_slack_max_kwh",
        "clip_events",
        "clip_sum_kwh",
        "clip_max_kwh",
        "runtime_total_s",
        "runtime_median_s",
        "runtime_p95_s",
        "runtime_max_s",
    ]
    return {k: "" for k in keys}


def extract_rundir(ref: RunRef) -> dict:
    rd = ref.run_dir
    row = {
        "status": "",
        "abort_step": "",
        "abort_time": "",
        "abort_reason": "",
        "code_version": "",
        **_empty_metrics(),
    }
    if rd is None or not rd.exists():
        row["status"] = "pending"
        return row

    meta_p, set_p = rd / "run_metadata.json", rd / "settings.toml"
    disp_p, step_p, kpi_p = rd / "dispatch.csv", rd / "step_diagnostics.csv", rd / "kpis.csv"
    commit = None
    expected = None
    if meta_p.exists():
        meta = json.loads(meta_p.read_text())
        commit = meta.get("git_commit")
    row["code_version"] = commit_status(commit)
    if set_p.exists():
        cfg = tomllib.loads(set_p.read_text())
        sim = cfg.get("simulation", {})
        try:
            expected = expected_dispatch_rows(sim["start"], sim["end"])
        except Exception:
            expected = None

    if not disp_p.exists():
        row["status"] = "incomplete_diagnostics"
        row["abort_reason"] = "no dispatch.csv"
        return row

    dispatch = pd.read_csv(disp_p)
    n = len(dispatch)
    row["n_reporting_steps"] = n
    row.update(_dispatch_diag(dispatch))
    if kpi_p.exists():
        kpis = pd.read_csv(kpi_p)
        if "imb_cost_eur" in kpis.columns:
            row["imb_cost_eur"] = round(float(kpis.iloc[0]["imb_cost_eur"]), 3)

    # PASS2 + runtime from step_diagnostics (non-warm-up)
    if step_p.exists():
        sd = pd.read_csv(step_p)
        rep = sd[~sd["is_warmup"].astype(bool)] if "is_warmup" in sd.columns else sd
        p2 = (
            rep["pass2_invoked"].astype(bool).to_numpy()
            if "pass2_invoked" in rep.columns
            else np.zeros(len(rep), bool)
        )
        row["pass2_steps"] = int(p2.sum())
        row["pass2_pct"] = round(100.0 * p2.sum() / len(rep), 4) if len(rep) else 0.0
        row["pass2_longest_streak"] = longest_true_streak(p2)
        if "t_step_total_s" in rep.columns:
            tt = rep["t_step_total_s"].astype(float)
            row["runtime_total_s"] = round(float(tt.sum()), 2)
            row["runtime_median_s"] = round(float(tt.median()), 4)
            row["runtime_p95_s"] = round(float(tt.quantile(0.95)), 4)
            row["runtime_max_s"] = round(float(tt.max()), 4)
        step_ok = True
    else:
        # no step_diagnostics: fall back to kpis aggregate pass2 count; no per-step timing/streak
        step_ok = False
        if kpi_p.exists():
            kpis = pd.read_csv(kpi_p)
            if "pass2_steps" in kpis.columns:
                row["pass2_steps"] = int(kpis.iloc[0]["pass2_steps"])
            if "pass2_fraction_pct" in kpis.columns:
                row["pass2_pct"] = float(kpis.iloc[0]["pass2_fraction_pct"])
        row["pass2_longest_streak"] = ""

    # status
    if expected is not None and n < expected - 1:
        row["status"] = "aborted"
        row["abort_step"] = n
        try:
            row["abort_time"] = str(pd.to_datetime(dispatch["time"]).iloc[-1])
        except Exception:
            pass
        row["abort_reason"] = (
            f"dispatch has {n}/{expected} reporting steps (infeasible/timeout/error - see run log)"
        )
    elif not step_ok:
        row["status"] = "incomplete_diagnostics"
        row["abort_reason"] = "no step_diagnostics.csv (per-step timing & PASS2 streak unavailable)"
    else:
        row["status"] = "completed"
        if expected is not None and n != expected:
            row["abort_reason"] = f"note: {n} dispatch rows vs expected {expected}"
    return row


def extract_manifest(ref: RunRef, manifest: pd.DataFrame) -> dict:
    row = {
        "status": "incomplete_diagnostics",
        "abort_step": "",
        "abort_time": "",
        "abort_reason": "sensitivity per-run dir not retained; manifest-level diagnostics only",
        "code_version": "unknown (batch per-run metadata deleted)",
        **_empty_metrics(),
    }
    m = manifest[manifest["config"].map(lambda p: Path(str(p)).stem) == ref.manifest_stem]
    if m.empty:
        row["status"] = "pending"
        row["abort_reason"] = "not found in manifest"
        return row
    r = m.iloc[0]
    if str(r.get("status", "ok")) != "ok":
        row["status"] = "aborted"
        row["abort_reason"] = f"manifest status={r.get('status')}"
    if "pass2_steps" in r:
        row["pass2_steps"] = int(r["pass2_steps"]) if pd.notna(r["pass2_steps"]) else ""
    if "pass2_fraction_pct" in r and pd.notna(r["pass2_fraction_pct"]):
        row["pass2_pct"] = float(r["pass2_fraction_pct"])
    if "imb_cost_eur" in r and pd.notna(r["imb_cost_eur"]):
        row["imb_cost_eur"] = round(float(r["imb_cost_eur"]), 3)
    if "runtime_s" in r and pd.notna(r["runtime_s"]):
        row["runtime_total_s"] = round(float(r["runtime_s"]), 2)

    # Fallback KPIs carried in the batch manifest (one value per run, no import/export
    # split and no per-step timing). Only the sum is available for the imbalance volume.
    # Any KPI absent from the manifest is left blank.
    def _kpi(name):
        return float(r[name]) if name in r and pd.notna(r[name]) else None

    def _put(dst, value, kind="round"):
        if value is not None:
            row[dst] = int(value) if kind == "int" else round(value, 3)

    _put("imb_volume_kwh", _kpi("imb_volume_kwh"))
    _put("eslack_steps", _kpi("eslack_steps"), kind="int")
    _put("eslack_sum_kwh", _kpi("eslack_kwh"))
    _put("reserve_slack_steps", _kpi("reserve_slack_steps"), kind="int")
    _put("reserve_slack_sum_kwh", _kpi("reserve_slack_kwh"))
    _put("reserve_slack_max_kwh", _kpi("reserve_slack_kwh_max"))
    _put("clip_events", _kpi("clip_steps"), kind="int")
    clip_lb, clip_ub = _kpi("clip_kwh_lb"), _kpi("clip_kwh_ub")
    if clip_lb is not None or clip_ub is not None:
        row["clip_sum_kwh"] = round((clip_lb or 0.0) + (clip_ub or 0.0), 3)
    _put("clip_max_kwh", _kpi("clip_kwh_max"))
    return row


def discover() -> list[RunRef]:
    refs: list[RunRef] = []
    # base + uni (Feb)
    for s in ["s1", "s2", "s3", "s4"]:
        refs.append(
            RunRef(
                f"base_{s}",
                "Fleet config: bidirectional (Feb)",
                "scenario",
                s.upper(),
                s.upper(),
                "highs",
                "Feb 2026",
                run_dir=RES / s,
            )
        )
    for s in ["s1", "s2", "s3", "s4"]:
        refs.append(
            RunRef(
                f"uni_{s}",
                "Fleet config: unidirectional (Feb)",
                "scenario",
                s.upper() + "_uni",
                s.upper(),
                "highs",
                "Feb 2026",
                run_dir=RES / f"{s}_uni",
            )
        )
    # NEW month runs
    for mo, lab in [("mar", "Mar 2026"), ("apr", "Apr 2026")]:
        for s in ["s3", "s4"]:
            rid = f"feasibility_{s}_{mo}"
            refs.append(
                RunRef(
                    rid, "Market period (new)", "month", lab, s.upper(), "highs", lab, run_dir=RUNS_DIR / rid
                )
            )
    # horizon sweep
    hz = RES / "computational_requirements" / "horizon_sweep"
    for d in sorted(hz.glob("s*_H*_*_r0")):
        sc, H, solver = d.name.split("_")[:3]
        refs.append(
            RunRef(
                f"hz_{d.name}",
                "MPC horizon",
                "horizon_h",
                H.replace("H", ""),
                sc.upper(),
                solver,
                "quickstart 8d",
                run_dir=d,
            )
        )
    # flexibility scaling
    fx = RES / "computational_requirements" / "flexibility_scaling"
    for d in sorted(fx.glob("k*_*_r0")):
        g, solver = d.name.split("_")[:2]
        refs.append(
            RunRef(
                f"flex_{d.name}",
                "Flexibility scale gamma",
                "gamma",
                g.replace("k", ""),
                "S3",
                solver,
                "quickstart 6d",
                run_dir=d,
            )
        )
    # detail 4-day
    refs.append(
        RunRef(
            "detail_4day",
            "4-day detail quickstart",
            "window",
            "4-day",
            "S3",
            "highs",
            "quickstart 4d",
            run_dir=RES / "detail_4day",
        )
    )
    # sensitivity (manifest)
    man_p = RES / "sensitivity" / "manifest.csv"
    if man_p.exists():
        man = pd.read_csv(man_p)
        fam = {
            "eta": "Efficiency eta",
            "ccyc": "Cycling cost c_cyc",
            "kda": "Forecast-error k_DA",
            "kid": "Forecast-error k_ID",
        }
        for stem in man["config"].map(lambda p: Path(str(p)).stem):
            f = stem.split("_")[0]
            if f in ("base", "default"):
                dim = "Sensitivity baseline (=S3)"
            else:
                dim = fam.get(f, f)
            refs.append(RunRef(f"sens_{stem}", dim, f, stem, "S3", "highs", "Feb 2026", manifest_stem=stem))
    return refs


def main() -> int:
    refs = discover()
    man_p = RES / "sensitivity" / "manifest.csv"
    manifest = pd.read_csv(man_p) if man_p.exists() else pd.DataFrame()
    rows = []
    for ref in refs:
        base = {
            "run_id": ref.run_id,
            "category": ref.category,
            "varied_dim": ref.varied_dim,
            "varied_value": ref.varied_value,
            "scenario": ref.scenario,
            "window": ref.window,
            "solver": ref.solver,
        }
        if ref.manifest_stem is not None:
            m = extract_manifest(ref, manifest)
        else:
            m = extract_rundir(ref)
        rows.append({**base, **m})
    df = pd.DataFrame(rows)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT, index=False)

    # console summary
    print(f"wrote {len(df)} rows -> {OUT.relative_to(REPO)}")
    print("\nstatus tally:", df["status"].value_counts().to_dict())
    done = df[df["status"] == "completed"]
    if len(done):
        with pd.option_context("display.width", 200, "display.max_columns", 40):
            print("\ncompleted runs (key diagnostics):")
            print(
                done[
                    [
                        "run_id",
                        "scenario",
                        "solver",
                        "n_reporting_steps",
                        "pass2_pct",
                        "pass2_longest_streak",
                        "eslack_steps",
                        "clip_events",
                        "imb_import_kwh",
                        "imb_export_kwh",
                        "runtime_median_s",
                    ]
                ].to_string(index=False)
            )
    pend = df[df["status"] == "pending"]["run_id"].tolist()
    if pend:
        print("\npending (not yet run):", ", ".join(pend))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
