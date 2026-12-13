"""
Aggregate the ablation runs into a single contribution table.

Reads the run index written by run_ablation.sh / run_ablation.bat
(run_id, run_dir, runtime_s, exit_code), collects kpis.csv, step_diagnostics.csv,
dispatch.csv and the settings.toml snapshot from each run directory, and writes

    results/illustrative_example/ablation/ablation_table.{csv,md,tex}

One row per run with: run_id, label, capability removed, reference run, cost advantage
(EUR and % of |ref_gross_profit_eur|, same KPI/normalization as aggregate_results.py),
delta vs. the reference run (advantage/advantage_ref - 1), status, abort time/step,
PASS2 steps (reporting period and incl. warm-up), imbalance volume, energy-band slack,
clipping, and runtime.

Each ablation run removes one capability from a reference scenario on identical inputs:

  * market access        -- ref_s1 (DA) and ref_s2 (DA+ID) measured against ref_s3 (full)
  * gate-closure binding  -- s2_no_gate_closure (trading.mode="none") vs. ref_s2
  * imbalance fallback    -- s3_no_fallback (imbalance.enabled=false) vs. ref_s3

Aborted runs (e.g. s3_no_fallback, which stops at the first PASS1 infeasibility) carry an
empty advantage/delta: a partial window is never extrapolated to a monthly value.

Usage:
    python examples/illustrative_example/ablation/aggregate_ablation.py [run_index.csv]
"""

from __future__ import annotations

import importlib.util
import sys
import tomllib
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
EXAMPLE_DIR = HERE.parent
DEFAULT_INDEX = REPO_ROOT / "results/illustrative_example/ablation/run_index.csv"

# Reuse the feasibility diagnostics helpers without changing that file's behaviour.
_feas_spec = importlib.util.spec_from_file_location(
    "feasibility_extract_diagnostics", EXAMPLE_DIR / "feasibility" / "extract_diagnostics.py"
)
_feas = importlib.util.module_from_spec(_feas_spec)
# Register before exec so the module's @dataclass can resolve its own types via sys.modules.
sys.modules[_feas_spec.name] = _feas
_feas_spec.loader.exec_module(_feas)
BERLIN = _feas.BERLIN
expected_dispatch_rows = _feas.expected_dispatch_rows
dispatch_diag = _feas._dispatch_diag

# run_id -> (label, capability removed, reference run)
META: dict[str, tuple[str, str, str]] = {
    "ref_s1": ("S1 reference (DA only)", "market access", "ref_s3"),
    "ref_s2": ("S2 reference (DA+ID)", "market access", "ref_s3"),
    "ref_s3": ("S3 reference (DA+ID+FCR)", "(full reference)", ""),
    "s2_no_gate_closure": ("S2, gate closures off (mode=none)", "gate-closure binding", "ref_s2"),
    "s3_no_gate_closure": ("S3, gate closures off", "gate-closure binding", "ref_s3"),
    "s3_no_fallback": ("S3, PASS2 imbalance fallback off", "imbalance fallback", "ref_s3"),
}


def _pass2_counts(run_dir: Path) -> tuple[str | int, str | int]:
    """Return (pass2 steps in the reporting period, pass2 steps incl. warm-up)."""
    step_p = run_dir / "step_diagnostics.csv"
    if not step_p.exists():
        return "", ""
    sd = pd.read_csv(step_p)
    if "pass2_invoked" not in sd.columns:
        return "", ""
    incl = int(sd["pass2_invoked"].astype(bool).sum())
    if "is_warmup" in sd.columns:
        rep = sd[~sd["is_warmup"].astype(bool)]
        rep_n = int(rep["pass2_invoked"].astype(bool).sum())
    else:
        rep_n = incl
    return rep_n, incl


def _run_metrics(run_id: str, run_dir: Path, runtime_s, exit_code: int) -> dict:
    kpi_p = run_dir / "kpis.csv"
    set_p = run_dir / "settings.toml"
    disp_p = run_dir / "dispatch.csv"

    kpis = pd.read_csv(kpi_p).iloc[0].to_dict() if kpi_p.exists() else {}

    # Expected reporting rows from the settings snapshot (DST-aware, both ends inclusive).
    expected = None
    if set_p.exists():
        sim = tomllib.loads(set_p.read_text(encoding="utf-8")).get("simulation", {})
        try:
            expected = expected_dispatch_rows(sim["start"], sim["end"])
        except Exception:
            expected = None

    n_rows = 0
    dispatch = None
    if disp_p.exists():
        dispatch = pd.read_csv(disp_p)
        n_rows = len(dispatch)

    # status: aborted if the runner reported a non-zero exit or the dispatch is short.
    aborted = bool(exit_code) or (expected is not None and n_rows < expected - 1)
    status = "aborted" if aborted else "completed"

    abort_step = ""
    abort_time = ""
    if aborted and dispatch is not None and n_rows:
        abort_step = n_rows
        try:
            ts = pd.to_datetime(dispatch["time"]).iloc[-1]
            ts = ts.tz_convert(BERLIN) if ts.tzinfo else ts.tz_localize("UTC").tz_convert(BERLIN)
            abort_time = str(ts)
        except Exception:
            abort_time = ""

    # Economic advantage: only for completed runs; a partial window is never extrapolated.
    advantage = ""
    advantage_pct = ""
    ref_base = None
    if not aborted and "total_potential_gross_profit_delta_eur" in kpis:
        advantage = float(kpis["total_potential_gross_profit_delta_eur"])
        ref_base = abs(float(kpis["ref_gross_profit_eur"])) if "ref_gross_profit_eur" in kpis else None
        advantage_pct = 100.0 * advantage / ref_base if ref_base else ""

    # Feasibility diagnostics (raw, not extrapolated): prefer kpis, fall back to dispatch.
    if kpis:
        imb_volume = float(kpis.get("imb_volume_kwh", 0.0))
        eslack = float(kpis.get("eslack_kwh", 0.0))
        clip = float(kpis.get("clip_kwh_lb", 0.0)) + float(kpis.get("clip_kwh_ub", 0.0))
    elif dispatch is not None:
        d = dispatch_diag(dispatch)
        imb_volume = d["imb_import_kwh"] + d["imb_export_kwh"]
        eslack = d["eslack_sum_kwh"]
        clip = d["clip_sum_kwh"]
    else:
        imb_volume = eslack = clip = ""

    pass2_rep, pass2_incl = _pass2_counts(run_dir)

    label, capability, reference = META.get(run_id, (run_id, "", ""))
    return {
        "run_id": run_id,
        "label": label,
        "capability_removed": capability,
        "reference_run": reference,
        "cost_advantage_eur": advantage,
        "cost_advantage_pct": advantage_pct,
        "delta_vs_reference_pct": "",  # filled in the second pass (needs the reference row)
        "status": status,
        "abort_time_berlin": abort_time,
        "abort_step": abort_step,
        "pass2_steps_reporting": pass2_rep,
        "pass2_steps_incl_warmup": pass2_incl,
        "imb_volume_kwh": imb_volume,
        "eslack_kwh": eslack,
        "clip_kwh": clip,
        "runtime_s": float(runtime_s) if str(runtime_s).strip() not in ("", "nan") else "",
    }


def _print_markdown(df: pd.DataFrame) -> None:
    def fmt(v) -> str:
        if isinstance(v, float):
            if pd.isna(v):
                return ""
            return f"{v:.4f}" if 0 < abs(v) < 0.1 else f"{v:.2f}"
        return "" if (v is None or (isinstance(v, str) and not v)) else str(v)

    cols = list(df.columns)
    cells = [[fmt(v) for v in row] for row in df.itertuples(index=False)]
    widths = [max(len(c), *(len(r[i]) for r in cells)) for i, c in enumerate(cols)]
    print("| " + " | ".join(c.ljust(w) for c, w in zip(cols, widths)) + " |")
    print("|" + "|".join("-" * (w + 2) for w in widths) + "|")
    for row in cells:
        print("| " + " | ".join(v.ljust(w) for v, w in zip(row, widths)) + " |")


def _to_tex(df: pd.DataFrame) -> str:
    cols = [
        "run_id",
        "capability_removed",
        "reference_run",
        "cost_advantage_eur",
        "cost_advantage_pct",
        "delta_vs_reference_pct",
        "status",
        "pass2_steps_incl_warmup",
        "imb_volume_kwh",
        "runtime_s",
    ]
    hdr = {
        "run_id": "Run",
        "capability_removed": "Capability removed",
        "reference_run": "Ref.",
        "cost_advantage_eur": "Adv.\\ [EUR]",
        "cost_advantage_pct": "Adv.\\ [\\%]",
        "delta_vs_reference_pct": "$\\Delta$ vs ref [\\%]",
        "status": "Status",
        "pass2_steps_incl_warmup": "PASS2 (incl.\\ warm-up)",
        "imb_volume_kwh": "Imb.\\ [kWh]",
        "runtime_s": "Runtime [s]",
    }

    def esc(v) -> str:
        if isinstance(v, float):
            return "" if pd.isna(v) else f"{v:.2f}"
        return str(v).replace("%", "\\%").replace("_", "\\_").replace("&", "\\&")

    lines = [
        "% Auto-generated by aggregate_ablation.py -- do not edit by hand.",
        "\\begin{table}[htbp]",
        "\\centering",
        "\\small",
        "\\caption{Contribution of individual framework capabilities on the illustrative "
        "example (February 2026). Each ablation run removes one capability from a reference "
        "scenario on identical inputs. Aborted runs carry no monthly value.}",
        "\\label{tab:ablation}",
        "\\begin{tabular}{lllrrrlrrr}",
        "\\toprule",
        " & ".join(hdr[c] for c in cols) + " \\\\",
        "\\midrule",
    ]
    for _, r in df.iterrows():
        lines.append(" & ".join(esc(r[c]) for c in cols) + " \\\\")
    lines += ["\\bottomrule", "\\end{tabular}", "\\end{table}"]
    return "\n".join(lines) + "\n"


def main() -> int:
    index_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_INDEX
    if not index_path.exists():
        print(f"ERROR: run index not found: {index_path}", file=sys.stderr)
        return 1

    index = pd.read_csv(index_path)
    rows: list[dict] = []
    for _, r in index.iterrows():
        run_dir = Path(str(r["run_dir"]))
        if not run_dir.is_absolute():
            run_dir = REPO_ROOT / run_dir
        exit_code = int(r["exit_code"]) if "exit_code" in index.columns and pd.notna(r["exit_code"]) else 0
        rows.append(_run_metrics(str(r["run_id"]), run_dir, r.get("runtime_s", ""), exit_code))

    # Order rows by the canonical run order for readability.
    order = {rid: i for i, rid in enumerate(META)}
    rows.sort(key=lambda d: order.get(d["run_id"], len(order)))

    # Second pass: delta vs. the reference run's advantage (advantage/advantage_ref - 1).
    adv_by_id = {d["run_id"]: d["cost_advantage_eur"] for d in rows}
    for d in rows:
        ref = d["reference_run"]
        a, aref = d["cost_advantage_eur"], adv_by_id.get(ref, "")
        if ref and isinstance(a, float) and isinstance(aref, float) and aref != 0.0:
            d["delta_vs_reference_pct"] = 100.0 * (a / aref - 1.0)

    df = pd.DataFrame(rows)
    out_dir = index_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_dir / "ablation_table.csv", index=False)
    (out_dir / "ablation_table.tex").write_text(_to_tex(df), encoding="utf-8")

    # Markdown table to a file and to stdout.
    import io
    from contextlib import redirect_stdout

    buf = io.StringIO()
    with redirect_stdout(buf):
        _print_markdown(df)
    md = buf.getvalue()
    (out_dir / "ablation_table.md").write_text(md, encoding="utf-8")

    print(f"Ablation table written -> {out_dir / 'ablation_table.csv'} (+ .md, .tex)\n")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
