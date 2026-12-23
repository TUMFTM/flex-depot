"""
build_fallback_events.py -- per-event table of imbalance-fallback (PASS2) steps.

Scans one or more simulation runs and emits ONE row per fallback step, so the
cause and magnitude of every fallback is traceable rather than only counted. For
each PASS2 step it reports, from the raw per-step artefacts:

  * timestamp and the covering 4 h FCR slot        <- dispatch.csv + fcr_commit.csv
  * committed FCR capacity and the slot price       <- dispatch.csv / fcr_commit.csv
  * FCR activation power p_droop (signed)           <- dispatch.csv
  * first-pass solver termination + its cause class <- dispatch.csv (pass1_termination)
  * imbalance volume and its import/export split     <- dispatch.csv
  * imbalance (reBAP) settlement cashflow            <- cashflow.csv

The termination cause distinguishes physical infeasibility, a time limit, a
numerical failure, and any other non-optimal termination, as recorded per step by
the workflow. Runs produced before that diagnostic existed carry no
``pass1_termination`` column; their cause is reported as "unknown (pre-diagnostics
run)".

Outputs (to the given --output-dir, default results/illustrative_example/feasibility/):
  * fallback_events.csv        machine-readable, one row per event
  * fallback_events_table.tex  compact LaTeX table for the appendix

Usage (from repo root):
    PYTHONPATH=src python \
        examples/illustrative_example/feasibility/build_fallback_events.py
    # custom runs:
    python .../build_fallback_events.py --runs S3=results/illustrative_example/s3 \
        S4=results/illustrative_example/s4
"""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RES = REPO / "results" / "illustrative_example"
LOCAL_TZ = "Europe/Berlin"
FCR_PRODUCT_HOURS = 4.0

# Default runs: the two scenarios that invoke the fallback.
DEFAULT_RUNS = {"S3": RES / "s3", "S4": RES / "s4"}


def _rel(path: Path) -> str:
    """Repo-relative path for printing, or the absolute path if outside the repo."""
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def classify_cause(termination: object) -> str:
    """Map a solver termination condition to the reviewer's cause categories."""
    if termination is None or (isinstance(termination, float) and pd.isna(termination)):
        return "unknown (pre-diagnostics run)"
    t = str(termination).strip().lower()
    if t in ("", "nan"):
        return "unknown (pre-diagnostics run)"
    if "infeasible" in t:
        return "physical infeasibility"
    if "time" in t and "limit" in t or "maxtime" in t:
        return "time limit"
    if any(k in t for k in ("numeric", "error", "fail")):
        return "numerical failure"
    return f"other termination ({termination})"


def _slot_start(ts: pd.Timestamp) -> pd.Timestamp:
    """Floor a timestamp to its covering FCR product slot (4 h grid from midnight)."""
    hour_block = (ts.hour // int(FCR_PRODUCT_HOURS)) * int(FCR_PRODUCT_HOURS)
    return ts.normalize() + pd.Timedelta(hours=hour_block)


def fallback_events(scenario: str, run_dir: Path) -> pd.DataFrame:
    """Return one row per fallback (PASS2) step of a single run."""
    dispatch = pd.read_csv(run_dir / "dispatch.csv")
    dispatch["time"] = pd.to_datetime(dispatch["time"], utc=True).dt.tz_convert(LOCAL_TZ)
    if "used_rebap" not in dispatch.columns:
        return pd.DataFrame()
    dt_h = 0.25
    if len(dispatch) > 1:
        dt_h = (dispatch["time"].iloc[1] - dispatch["time"].iloc[0]).total_seconds() / 3600.0

    fb = dispatch[dispatch["used_rebap"].fillna(False).astype(bool)].copy()
    if fb.empty:
        return pd.DataFrame()

    # Per-step reBAP settlement cashflow, joined by timestamp when available.
    imb_cashflow = {}
    cf_path = run_dir / "cashflow.csv"
    if cf_path.exists():
        cf = pd.read_csv(cf_path)
        if "time" in cf.columns and "IMB Cashflow [€/step]" in cf.columns:
            cf["time"] = pd.to_datetime(cf["time"], utc=True).dt.tz_convert(LOCAL_TZ)
            imb_cashflow = dict(zip(cf["time"], cf["IMB Cashflow [€/step]"]))

    # Slot price, joined on the covering slot start when available.
    slot_price = {}
    fc_path = run_dir / "fcr_commit.csv"
    if fc_path.exists():
        fc = pd.read_csv(fc_path)
        if "slot_start" in fc.columns and "fcr_price" in fc.columns:
            fc["slot_start"] = pd.to_datetime(fc["slot_start"], utc=True).dt.tz_convert(LOCAL_TZ)
            slot_price = dict(zip(fc["slot_start"], fc["fcr_price"]))

    rows = []
    for _, r in fb.iterrows():
        ts = r["time"]
        slot = _slot_start(ts)
        p_droop = float(r.get("p_droop_kw", 0.0))
        p_imb_pos = float(r.get("p_imb_pos_kw", 0.0))
        p_imb_neg = float(r.get("p_imb_neg_kw", 0.0))
        imb_volume = float(r.get("imb_volume_kwh", (abs(p_imb_pos) + abs(p_imb_neg)) * dt_h))
        rows.append(
            {
                "scenario": scenario,
                "timestamp": ts.strftime("%Y-%m-%d %H:%M"),
                "slot_start": slot.strftime("%Y-%m-%d %H:%M"),
                "x_fcr_kw": round(float(r.get("x_fcr_kw", 0.0)), 1),
                "fcr_price_eur_per_mw": (round(float(slot_price[slot]), 2) if slot in slot_price else ""),
                "p_droop_kw": round(p_droop, 3),
                # FCR convention: p_droop > 0 => activation requires depot import (charge).
                "activation": "import" if p_droop > 0 else ("export" if p_droop < 0 else "none"),
                "pass1_termination": r.get("pass1_termination", ""),
                "cause": classify_cause(r.get("pass1_termination")),
                "imb_volume_kwh": round(imb_volume, 3),
                # Signed net imbalance power (+ = additional import, - = export).
                "p_imb_net_kw": round(p_imb_pos - p_imb_neg, 3),
                "imb_cashflow_eur": (round(float(imb_cashflow[ts]), 4) if ts in imb_cashflow else ""),
            }
        )
    return pd.DataFrame(rows)


def to_latex(events: pd.DataFrame) -> str:
    """Manuscript-ready fallback-event table (siunitx, fits \\textwidth).

    Emits the full floating ``table`` environment in the house style of the other
    generated illustrative-example tables: ``\\small`` inside a group, a
    ``tabular*`` stretched to ``\\textwidth`` via ``\\extracolsep{\\fill}`` so the
    table never runs past the text block, and ``siunitx`` ``S`` columns for the
    numeric quantities (decimal-aligned, fixed precision). The scenario label is
    printed once per group, with ``\\addlinespace`` between groups. Only the data
    cells are generated; caption, label, header and column layout are fixed.
    """
    # Per-column numeric formatting for the siunitx S columns (fixed precision so
    # the table-format specifiers in the preamble match the printed cells).
    num_fmt = {
        "x_fcr_kw": "{:.0f}",
        "p_droop_kw": "{:.3f}",
        "imb_volume_kwh": "{:.3f}",
        "imb_cashflow_eur": "{:.4f}",
    }

    def cell(col: str, val: object) -> str:
        if col in num_fmt:
            if val == "" or (isinstance(val, float) and pd.isna(val)):
                return ""
            return num_fmt[col].format(float(val))
        return str(val)

    body_cols = ["timestamp", "x_fcr_kw", "p_droop_kw", "cause", "imb_volume_kwh", "imb_cashflow_eur"]
    right_aligned = {"x_fcr_kw", "p_droop_kw", "imb_volume_kwh", "imb_cashflow_eur"}

    # Format every cell, then pad each column to a common width so the raw .tex is
    # readable and sign-aligned (purely cosmetic; siunitx aligns regardless).
    formatted = [{c: cell(c, r[c]) for c in body_cols} for _, r in events.iterrows()]
    width = {c: max((len(f[c]) for f in formatted), default=0) for c in body_cols}
    scenarios = list(events["scenario"])
    scen_w = max((len(s) for s in scenarios), default=0)

    body: list[str] = []
    prev: str | None = None
    for scen, f in zip(scenarios, formatted):
        if prev is not None and scen != prev:
            body.append(r"    \addlinespace")
        scen_cell = (scen if scen != prev else "").ljust(scen_w)
        cells = [(f[c].rjust(width[c]) if c in right_aligned else f[c].ljust(width[c])) for c in body_cols]
        body.append("    " + scen_cell + " & " + " & ".join(cells) + r" \\")
        prev = scen

    lines = [
        "% Auto-generated by build_fallback_events.py -- do not edit by hand.",
        r"\begin{table}[!ht]",
        r"    \centering",
        r"    \begingroup",
        r"    \small",
        r"    \setlength{\tabcolsep}{3pt}",
        r"    \caption{Imbalance-fallback (PASS2) events over the one-month run, one row per "
        r"fallback step. $x^{\mathrm{FCR}}$: \gls{FCR} capacity committed in the covering 4\,h "
        r"slot; $p^{\mathrm{dr}}$: signed \gls{FCR} activation power (positive = depot import, "
        r"negative = export); Cause: termination class of the rejected first-pass solve; Imb.: "
        r"imbalance volume settled at the reBAP; Settlement: resulting imbalance settlement "
        r"cashflow.}",
        r"    \label{tab:fallback_events}",
        r"    %BEGIN DIFNOMARKUP",
        r"    \begin{tabular*}{\textwidth}{@{\extracolsep{\fill}}",
        r"        l l",
        r"        S[table-format=4.0]",
        r"        S[table-format=-2.3]",
        r"        l",
        r"        S[table-format=1.3]",
        r"        S[table-format=-1.4]",
        r"        @{}}",
        r"    \toprule",
        r"    \textbf{Scen.} & \textbf{Timestamp} & {$x^{\mathrm{FCR}}$} & {$p^{\mathrm{dr}}$} & "
        r"\textbf{Cause} & {\textbf{Imb.}} & {\textbf{Settlement}} \\",
        r"     & (local) & {(kW)} & {(kW)} & & {(kWh)} & {(\euro)} \\",
        r"    \midrule",
        *body,
        r"    \bottomrule",
        r"    \end{tabular*}",
        r"    %END DIFNOMARKUP",
        r"    \endgroup",
        r"\end{table}",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = ArgumentParser(description="Build the imbalance-fallback event table.")
    parser.add_argument(
        "--runs",
        nargs="+",
        default=None,
        help="LABEL=run_dir pairs (default: S3 and S4 base runs).",
    )
    parser.add_argument("--output-dir", type=Path, default=RES / "feasibility")
    args = parser.parse_args()

    if args.runs:
        runs = {}
        for item in args.runs:
            label, _, path = item.partition("=")
            runs[label] = Path(path)
    else:
        runs = DEFAULT_RUNS

    frames = []
    for label, run_dir in runs.items():
        if not (run_dir / "dispatch.csv").exists():
            print(f"skip {label}: no dispatch.csv at {run_dir}")
            continue
        frames.append(fallback_events(label, run_dir))

    events = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "fallback_events.csv"
    tex_path = args.output_dir / "fallback_events_table.tex"
    events.to_csv(csv_path, index=False)
    tex_path.write_text(to_latex(events) if not events.empty else "% no fallback events\n", encoding="utf-8")

    if events.empty:
        print("no fallback events found in the scanned runs.")
    else:
        with pd.option_context("display.width", 200, "display.max_columns", 40):
            print(events.to_string(index=False))
        print(f"\n{len(events)} fallback event(s) across {events['scenario'].nunique()} scenario(s)")
    print(f"wrote -> {_rel(csv_path)}")
    print(f"wrote -> {_rel(tex_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
