"""
Aggregate the ablation runs into a single contribution table.

Discovers every run directory directly under results/illustrative_example/ablation/
(each holding a settings.toml / dispatch.csv; the smoke/ subtree is excluded), collects
kpis.csv, step_diagnostics.csv, dispatch.csv and the settings.toml snapshot from each, and
writes

    results/illustrative_example/ablation/ablation_table.{csv,md,tex}

Filesystem discovery is the source of truth, so running only a subset of scenarios never
drops earlier runs from the tables. run_index.csv, if present, only supplies the per-run
runtime/exit metadata (keyed by run_id); the runtime column falls back to each run's
recorded MPC wall-clock (run_metadata.json) when its run_index row was overwritten by a
later subset re-run, so no row is left without a runtime.

One row per run with: run_id, label, capability removed, reference run, cost advantage
(EUR and % of |ref_gross_profit_eur|, same KPI/normalization as aggregate_results.py),
delta vs. the reference run (advantage/advantage_ref - 1), status, abort time/step/total,
PASS2 steps (reporting period and incl. warm-up), imbalance volume, energy-band slack,
clipping, and runtime. The abort time is the first step without a feasible solution (one
timestep after the last feasible step). The .csv/.md keep every column; the .tex is the
manuscript table (tabularx, grouped by capability), with the three forecast-error seed
pairs collapsed to their mean and the per-pair delta range shown in parentheses.

A reveal-verification block compares s2_fc_ref_1_reveal_off against s2_fc_ref_1: in
realistic mode the DA auction reveal cannot change any KPI, so the two must match within
solver tolerance (reveal_verification.md).

Each ablation run removes one capability from a reference scenario on identical inputs:

  * market access        -- ref_s1 (DA) and ref_s2 (DA+ID) measured against ref_s3 (full)
  * gate-closure binding  -- s2_no_gate_closure (trading.mode="none") vs. ref_s2
  * imbalance fallback    -- s3_no_fallback (imbalance.enabled=false) vs. ref_s3

In addition, a separate block "gate-closure binding under forecast errors" compares
s2_fc_no_gate_closure vs. s2_fc_ref per seed pair (S2 plus DA+ID forecast errors, DA
auction reveal on), with the mean and min/max across seeds, written to
gate_closure_foresight.{csv,md}. The perfect-foresight pair above stays a separate row in
the main table.

Aborted runs (e.g. s3_no_fallback, which stops at the first PASS1 infeasibility) carry an
empty advantage/delta: a partial window is never extrapolated to a monthly value.

Usage:
    python examples/illustrative_example/ablation/aggregate_ablation.py [run_index.csv]
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tomllib
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
EXAMPLE_DIR = HERE.parent
RESULTS_ABL = REPO_ROOT / "results/illustrative_example/ablation"
DEFAULT_INDEX = RESULTS_ABL / "run_index.csv"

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

# Seed pairs of the gate-closure comparison under imperfect price foresight.
FC_SEED_PAIRS = [1, 2, 3]

# run_id -> (label, capability removed, reference run)
META: dict[str, tuple[str, str, str]] = {
    "ref_s1": ("S1 reference (DA only)", "market access", "ref_s3"),
    "ref_s2": ("S2 reference (DA+ID)", "market access", "ref_s3"),
    "ref_s3": ("S3 reference (DA+ID+FCR)", "(full reference)", ""),
    "s2_no_gate_closure": ("S2, gate closures off (mode=none)", "gate-closure binding", "ref_s2"),
    "s3_no_gate_closure": ("S3, gate closures off", "gate-closure binding", "ref_s3"),
    "s3_no_fallback": ("S3, PASS2 imbalance fallback off", "imbalance fallback", "ref_s3"),
}
# Gate-closure comparison under imperfect price foresight: S2 plus DA+ID forecast
# errors (DA auction reveal on), realistic reference vs. mode="none", one pair per seed.
for _s in FC_SEED_PAIRS:
    META[f"s2_fc_ref_{_s}"] = (
        f"S2+fc reference (DA+ID forecast errors), seed {_s}",
        "(foresight reference)",
        "",
    )
    META[f"s2_fc_no_gate_closure_{_s}"] = (
        f"S2+fc, gate closures off (mode=none), seed {_s}",
        "gate-closure binding (forecast errors)",
        f"s2_fc_ref_{_s}",
    )
# Verification run: s2_fc_ref_1 with the DA auction reveal off. In realistic mode this must
# reproduce s2_fc_ref_1 exactly; the delta vs. that reference is the KPI-match check.
META["s2_fc_ref_1_reveal_off"] = (
    "S2+fc reference, DA reveal off (verification), seed 1",
    "(reveal verification)",
    "s2_fc_ref_1",
)


def _discover_run_dirs(root: Path) -> list[tuple[str, Path]]:
    """
    (run_id, run_dir) for every run directly under `root`, sorted by run_id.

    A run directory is an immediate child holding a run artefact (settings.toml or
    dispatch.csv). This excludes the `smoke/` subtree when aggregating the full window
    (smoke/ holds no artefact directly) and makes the tables independent of run_index.csv,
    so running a subset of scenarios never drops earlier runs from the aggregation.
    """
    if not root.exists():
        return []
    runs: list[tuple[str, Path]] = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        if d.name == "smoke":
            continue
        if (d / "settings.toml").exists() or (d / "dispatch.csv").exists():
            runs.append((d.name, d))
    return runs


def _runtime_seconds(run_dir: Path, runtime_s):
    """
    Per-run runtime in seconds: the runner's wall-clock from run_index.csv when available,
    else the MPC wall-clock recorded in run_metadata.json (so a row whose run_index entry
    was overwritten by a later subset re-run still reports a runtime). "" if neither exists.
    """
    if str(runtime_s).strip() not in ("", "nan"):
        return float(runtime_s)
    meta_p = run_dir / "run_metadata.json"
    if meta_p.exists():
        try:
            wall = json.loads(meta_p.read_text(encoding="utf-8")).get("wall_clock_s")
            if wall is not None:
                return float(wall)
        except Exception:
            pass
    return ""


def _last_feasible_timestamp(run_dir: Path, dispatch, n_rows: int):
    """
    UTC timestamp of the last step that solved (the step before the abort).

    Prefers step_diagnostics.csv, which records every step including warm-up, so an abort
    during warm-up is still located; falls back to the last reporting dispatch row.
    """
    step_p = run_dir / "step_diagnostics.csv"
    if step_p.exists():
        sd = pd.read_csv(step_p)
        if len(sd) and "timestamp" in sd.columns:
            return pd.to_datetime(sd["timestamp"].iloc[-1], utc=True)
    if dispatch is not None and n_rows:
        return pd.to_datetime(dispatch["time"].iloc[-1], utc=True)
    return None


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

    # Expected reporting rows and the timestep from the settings snapshot (DST-aware).
    expected = None
    step_hours = 0.25
    if set_p.exists():
        sim = tomllib.loads(set_p.read_text(encoding="utf-8")).get("simulation", {})
        try:
            expected = expected_dispatch_rows(sim["start"], sim["end"])
        except Exception:
            expected = None
        step_hours = float(sim.get("timestep_hours", 0.25) or 0.25)

    n_rows = 0
    dispatch = None
    if disp_p.exists():
        dispatch = pd.read_csv(disp_p)
        n_rows = len(dispatch)

    # status: aborted if the runner reported a non-zero exit or the dispatch is short.
    aborted = bool(exit_code) or (expected is not None and n_rows < expected - 1)
    status = "aborted" if aborted else "completed"

    # Abort instant = the FIRST step without a feasible solution, i.e. one timestep after the
    # last feasible step (the last completed step incl. warm-up, so an abort during warm-up is
    # timed correctly). The reporting-step position is n_rows + 1 out of the expected total.
    abort_step = ""
    abort_time = ""
    report_steps_total = expected if expected is not None else ""
    if aborted:
        last_feasible = _last_feasible_timestamp(run_dir, dispatch, n_rows)
        if last_feasible is not None:
            first_infeasible = last_feasible + pd.Timedelta(hours=step_hours)
            abort_time = str(first_infeasible.tz_convert(BERLIN))
        abort_step = n_rows + 1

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
        "report_steps_total": report_steps_total,
        "pass2_steps_reporting": pass2_rep,
        "pass2_steps_incl_warmup": pass2_incl,
        "imb_volume_kwh": imb_volume,
        "eslack_kwh": eslack,
        "clip_kwh": clip,
        "runtime_s": _runtime_seconds(run_dir, runtime_s),
    }


def _gate_closure_foresight(rows: list[dict], out_dir: Path) -> None:
    """
    Gate-closure binding under forecast errors: s2_fc_no_gate_closure vs. s2_fc_ref per
    seed pair, with the mean and min/max across seeds.

    For each seed pair reports the reference advantage, the no-gate-closure advantage
    (EUR and % of |S0|), the non-realizable look-ahead gain (EUR), and the delta vs. the
    reference (%). The perfect-foresight gate-closure pair (s2_no_gate_closure vs. ref_s2)
    stays a separate row in the main ablation table; this block is the foresight analogue.

    Writes gate_closure_foresight.{csv,md} and prints the table. Seed pairs whose two
    runs are not both completed are skipped (a partial batch never fabricates a value).
    """
    by_id = {d["run_id"]: d for d in rows}
    recs: list[dict] = []
    for s in FC_SEED_PAIRS:
        ref = by_id.get(f"s2_fc_ref_{s}")
        ngc = by_id.get(f"s2_fc_no_gate_closure_{s}")
        if not ref or not ngc:
            continue
        adv_ref = ref["cost_advantage_eur"]
        adv_ngc = ngc["cost_advantage_eur"]
        adv_ngc_pct = ngc["cost_advantage_pct"]
        delta = ngc["delta_vs_reference_pct"]
        if not (isinstance(adv_ref, float) and isinstance(adv_ngc, float)):
            continue
        recs.append(
            {
                "seed_pair": str(s),
                "ref_advantage_eur": adv_ref,
                "no_gate_closure_advantage_eur": adv_ngc,
                "no_gate_closure_advantage_pct": adv_ngc_pct if isinstance(adv_ngc_pct, float) else "",
                "lookahead_gain_eur": adv_ngc - adv_ref,
                "delta_vs_reference_pct": delta if isinstance(delta, float) else "",
            }
        )

    if not recs:
        print(
            "Gate-closure binding under forecast errors: no completed seed pair yet "
            "(need both s2_fc_ref_<seed> and s2_fc_no_gate_closure_<seed>).\n"
        )
        return

    df = pd.DataFrame(recs)
    agg_cols = [
        "ref_advantage_eur",
        "no_gate_closure_advantage_eur",
        "no_gate_closure_advantage_pct",
        "lookahead_gain_eur",
        "delta_vs_reference_pct",
    ]
    summary_rows: list[dict] = []
    for label, fn in (("mean", "mean"), ("min", "min"), ("max", "max")):
        srow: dict = {"seed_pair": label}
        for c in agg_cols:
            vals = pd.to_numeric(df[c], errors="coerce").dropna()
            srow[c] = float(getattr(vals, fn)()) if not vals.empty else ""
        summary_rows.append(srow)
    out = pd.concat([df, pd.DataFrame(summary_rows)], ignore_index=True)

    out.to_csv(out_dir / "gate_closure_foresight.csv", index=False)

    import io
    from contextlib import redirect_stdout

    buf = io.StringIO()
    with redirect_stdout(buf):
        print("### Gate-closure binding under forecast errors (s2_fc_no_gate_closure vs. s2_fc_ref)\n")
        _print_markdown(out)
    md = buf.getvalue()
    (out_dir / "gate_closure_foresight.md").write_text(md, encoding="utf-8")
    print(md)


def _reveal_verification(run_dirs: dict[str, Path], out_dir: Path) -> None:
    """
    Verify that the DA auction reveal does not change any KPI in realistic trading mode:
    compare s2_fc_ref_1_reveal_off against s2_fc_ref_1 KPI-by-KPI.

    Day-ahead positions are committed at their D-1 gate before the auction result is
    published, so switching the reveal off must reproduce s2_fc_ref_1 within solver
    tolerance. Writes reveal_verification.md and prints the verdict; skips (with a note)
    until both runs are present.
    """
    on_dir = run_dirs.get("s2_fc_ref_1")
    off_dir = run_dirs.get("s2_fc_ref_1_reveal_off")
    if (
        on_dir is None
        or off_dir is None
        or not (on_dir / "kpis.csv").exists()
        or not (off_dir / "kpis.csv").exists()
    ):
        print(
            "Reveal verification: pending (need both s2_fc_ref_1 and s2_fc_ref_1_reveal_off with kpis.csv).\n"
        )
        return

    on = pd.read_csv(on_dir / "kpis.csv").iloc[0]
    off = pd.read_csv(off_dir / "kpis.csv").iloc[0]
    common = [k for k in on.index if k in off.index]
    max_rel = 0.0
    mismatches: list[tuple[str, float, float, float]] = []
    for k in common:
        try:
            a, b = float(on[k]), float(off[k])
        except (TypeError, ValueError):
            continue
        if pd.isna(a) and pd.isna(b):
            continue
        denom = max(abs(a), abs(b), 1e-9)
        rel = abs(a - b) / denom
        max_rel = max(max_rel, rel)
        if rel > 1e-6:
            mismatches.append((k, a, b, rel))

    match = not mismatches
    lines = [
        "### Reveal verification (s2_fc_ref_1_reveal_off vs. s2_fc_ref_1)\n",
        f"- compared numeric KPIs: {len(common)}",
        f"- max relative difference: {max_rel:.3e}",
        f"- result: **{'MATCH' if match else 'MISMATCH'}** "
        f"(KPIs {'identical within solver tolerance (<= 1e-6)' if match else 'differ'})",
    ]
    if mismatches:
        lines.append("- differing KPIs (rel > 1e-6):")
        lines += [f"    - {k}: on={a} off={b} (rel {rel:.3e})" for k, a, b, rel in mismatches]
    md = "\n".join(lines) + "\n"
    (out_dir / "reveal_verification.md").write_text(md, encoding="utf-8")
    print(md)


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
    """
    Manuscript-ready ablation table (tabularx, grouped by capability).

    Only the numeric cells are data-driven; the scenario labels, section headers and the
    footnote are fixed layout. The three forecast-error seed pairs are collapsed to their
    mean (s2_fc_ref -> the "Binding gate closures (S2_FE)" reference, s2_fc_no_gate_closure ->
    the look-ahead row), with the min/max of the per-pair delta shown as the parenthesized
    range. Advantages are rounded to whole euro/percent to match the reported precision.
    The imbalance-fallback row shows the aborted run's stop instant and reporting step; the
    denominator is report_steps_total - 1 because the reporting period is counted in 15-min
    intervals (the MPC step convention and the main text), not inclusive dispatch points.
    """
    rows = {str(r["run_id"]): r for _, r in df.iterrows()}

    def num(rid: str, col: str):
        """Numeric cell value for run `rid`, or None if the run or value is absent."""
        r = rows.get(rid)
        if r is None:
            return None
        v = r[col]
        if isinstance(v, (int, float)) and not (isinstance(v, float) and pd.isna(v)):
            return float(v)
        return None

    def mean_over(ids: list[str], col: str):
        vals = [num(i, col) for i in ids]
        vals = [v for v in vals if v is not None]
        return sum(vals) / len(vals) if vals else None

    def ival(v) -> str:
        """Rounded-integer cell; '--' when the value is missing."""
        return "--" if v is None else f"{int(round(v))}"

    def dval(v) -> str:
        """Signed integer in math mode ($+52$ / $-77$ / $0$); '--' when missing."""
        if v is None:
            return "--"
        n = int(round(v))
        return "$0$" if n == 0 else (f"$+{n}$" if n > 0 else f"$-{abs(n)}$")

    # Market-access rows (single runs vs. the full-capability S3 reference).
    r1e, r1p, r1d = (
        num("ref_s1", c) for c in ("cost_advantage_eur", "cost_advantage_pct", "delta_vs_reference_pct")
    )
    r2e, r2p, r2d = (
        num("ref_s2", c) for c in ("cost_advantage_eur", "cost_advantage_pct", "delta_vs_reference_pct")
    )
    r3e, r3p = num("ref_s3", "cost_advantage_eur"), num("ref_s3", "cost_advantage_pct")
    # Gate-closure binding under perfect foresight (single run vs. ref_s2).
    r4e, r4p, r4d = (
        num("s2_no_gate_closure", c)
        for c in ("cost_advantage_eur", "cost_advantage_pct", "delta_vs_reference_pct")
    )
    # Forecast-error seed pairs collapsed to their mean; the delta range comes from min/max.
    fc_ref = [f"s2_fc_ref_{s}" for s in FC_SEED_PAIRS]
    fc_ngc = [f"s2_fc_no_gate_closure_{s}" for s in FC_SEED_PAIRS]
    r5e, r5p = mean_over(fc_ref, "cost_advantage_eur"), mean_over(fc_ref, "cost_advantage_pct")
    r6e, r6p = mean_over(fc_ngc, "cost_advantage_eur"), mean_over(fc_ngc, "cost_advantage_pct")
    d6 = [v for v in (num(x, "delta_vs_reference_pct") for x in fc_ngc) if v is not None]
    if d6:
        r6d_cell = (
            "\\begin{tabular}[t]{@{}r@{}}"
            + dval(sum(d6) / len(d6))
            + f"\\\\({int(round(min(d6)))}--{int(round(max(d6)))})"
            + "\\end{tabular}"
        )
    else:
        r6d_cell = "--"

    # Imbalance-fallback row: the aborted run's stop instant and reporting step.
    ab = rows.get("s3_no_fallback")
    abort_str = "--"
    if ab is not None:
        try:
            dt = pd.to_datetime(str(ab["abort_time_berlin"]))
            step = int(float(ab["abort_step"]))
            total = int(float(ab["report_steps_total"])) - 1
            abort_str = f"{dt.day} {dt:%b}, {dt:%H:%M} (step {step} of {total})"
        except Exception:
            abort_str = "--"

    lines = [
        "% Auto-generated by aggregate_ablation.py -- do not edit by hand.",
        "\\begin{table}[!ht]",
        "    \\centering",
        "    \\begingroup",
        "    \\setlength{\\tabcolsep}{4pt}",
        "    \\caption{Contribution of individual framework capabilities in the illustrative "
        "example (February 2026). Each variant removes one capability from its reference on "
        "otherwise identical inputs. Cost advantage relative to the static-price reference S0; "
        "$\\Delta$: relative change of the cost advantage versus the reference; Compl.: "
        "reporting period completed.}",
        "    \\label{tab:ablation}",
        "    %BEGIN DIFNOMARKUP",
        "    \\begin{tabularx}{\\textwidth}{@{}>{\\raggedright\\arraybackslash}X l r r r c@{}}",
        "    \\toprule",
        "    & & \\multicolumn{2}{c}{\\textbf{Cost advantage}} & & \\\\",
        "    \\cmidrule(lr){3-4}",
        "    \\textbf{Variant} & \\textbf{Ref.} & \\textbf{[\\euro]} & \\textbf{[\\%]} & "
        "\\textbf{$\\Delta$ [\\%]} & \\textbf{Compl.} \\\\",
        "    \\midrule",
        "    \\multicolumn{6}{@{}l}{\\textit{Market access}} \\\\",
        "    \\gls{DA} only (S1)",
        f"        & S3 & {ival(r1e)} & {ival(r1p)} & {dval(r1d)} & yes \\\\",
        "    \\gls{DA} + \\gls{ID} (S2)",
        f"        & S3 & {ival(r2e)} & {ival(r2p)} & {dval(r2d)} & yes \\\\",
        "    \\gls{DA} + \\gls{ID} + \\gls{FCR} (S3)",
        f"        & -- & {ival(r3e)} & {ival(r3p)} & -- & yes \\\\",
        "    \\addlinespace[4pt]",
        "    \\multicolumn{6}{@{}l}{\\textit{Gate-closure binding}} \\\\",
        "    Without binding gate closures\\newline perfect foresight",
        f"        & S2 & {ival(r4e)} & {ival(r4p)} & {dval(r4d)} & yes \\\\",
        "    \\addlinespace[2pt]",
        "    Binding gate closures (S2$_\\mathrm{FE}$)\\newline forecast errors\\textsuperscript{a}",
        f"        & -- & {ival(r5e)} & {ival(r5p)} & -- & yes \\\\",
        "    \\addlinespace[2pt]",
        "    Without binding gate closures\\newline forecast errors\\textsuperscript{a}",
        f"        & S2$_\\mathrm{{FE}}$ & {ival(r6e)} & {ival(r6p)} & {r6d_cell} & yes \\\\",
        "    \\addlinespace[4pt]",
        "    \\multicolumn{6}{@{}l}{\\textit{Imbalance-aware fallback}} \\\\",
        f"    Without fallback\\newline stops {abort_str}",
        "        & S3 & --   & --   & --    & no \\\\",
        "    \\bottomrule",
        "    \\end{tabularx}",
        "    \\par\\smallskip",
        "    {\\footnotesize\\raggedright",
        "    \\textsuperscript{a}\\,S2 with the \\gls{DA} and \\gls{ID} forecast errors of S4 "
        "(S2$_\\mathrm{FE}$). \\gls{DA} decision prices are replaced by realized prices once the "
        "auction result is published, 45\\,min after gate closure. Mean over three seed pairs; "
        "range of $\\Delta$ in parentheses. With binding gate closures, this revelation leaves "
        "the results unchanged (verified for one seed pair), as \\gls{DA} positions are already "
        "committed when prices are published.\\par}",
        "    %END DIFNOMARKUP",
        "    \\endgroup",
        "\\end{table}",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    # The run directories on disk are the source of truth (so a subset re-run never drops
    # earlier runs); run_index.csv, if present, only supplies runtime/exit metadata per run.
    index_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_INDEX
    out_dir = index_path.parent
    meta_by_id: dict[str, tuple] = {}
    if index_path.exists():
        index = pd.read_csv(index_path)
        for _, r in index.iterrows():
            rid = str(r["run_id"])
            ex = int(r["exit_code"]) if "exit_code" in index.columns and pd.notna(r.get("exit_code")) else 0
            meta_by_id[rid] = (r.get("runtime_s", ""), ex)

    discovered = _discover_run_dirs(out_dir)
    if not discovered:
        print(f"ERROR: no run directories found under {out_dir}", file=sys.stderr)
        return 1
    run_dirs = {rid: d for rid, d in discovered}

    rows: list[dict] = []
    for run_id, run_dir in discovered:
        runtime_s, exit_code = meta_by_id.get(run_id, ("", 0))
        rows.append(_run_metrics(run_id, run_dir, runtime_s, exit_code))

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

    # Gate-closure binding under forecast errors (foresight analogue of s2_no_gate_closure).
    _gate_closure_foresight(rows, out_dir)

    # Verification that the DA auction reveal does not change KPIs in realistic mode.
    _reveal_verification(run_dirs, out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
