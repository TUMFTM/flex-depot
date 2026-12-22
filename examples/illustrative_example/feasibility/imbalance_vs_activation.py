"""
imbalance_vs_activation.py -- how much FCR activation energy is physically
delivered by the depot versus compensated through the imbalance (reBAP) mechanism.

When a droop activation cannot be physically absorbed (battery at a band edge), the
second pass settles the shortfall at the imbalance price rather than with energy
from the battery. The reviewer asks what share of the reported FCR activation is
genuine physical delivery and what share is merely financial compensation. This
script quantifies that, ex post, from the committed dispatch:

  * FCR activation energy per step:   |p_droop| * dt            <- dispatch.csv
  * imbalance volume at a fallback:   imb_volume_kwh            <- dispatch.csv
  * signed net imbalance power:       p_imb_pos - p_imb_neg     <- dispatch.csv
  * fallback steps:                   used_rebap == True        <- dispatch.csv

Per run it reports total activation energy, the activation energy that occurred at
fallback steps, the imbalance energy at those steps, and the share of activation
energy compensated by imbalance (= imbalance energy / total activation energy). A
per-event table lists each fallback step so the direction (import/export) of the
unmet activation can be read against the sign of the net imbalance.

Outputs (to --output-dir, default results/illustrative_example/feasibility/):
  * imbalance_vs_activation_events.csv    one row per fallback step
  * imbalance_vs_activation_summary.csv   one row per run
  * imbalance_vs_activation_table.tex     compact LaTeX summary for the appendix

Usage (from repo root):
    PYTHONPATH=src python \
        examples/illustrative_example/feasibility/imbalance_vs_activation.py
    python .../imbalance_vs_activation.py --runs S3=results/illustrative_example/s3
"""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RES = REPO / "results" / "illustrative_example"
LOCAL_TZ = "Europe/Berlin"

# Default runs: the two scenarios that commit FCR capacity.
DEFAULT_RUNS = {"S3": RES / "s3", "S4": RES / "s4"}


def _rel(path: Path) -> str:
    """Repo-relative path for printing, or the absolute path if outside the repo."""
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def analyse_run(scenario: str, run_dir: Path) -> tuple[pd.DataFrame, dict]:
    """Return (per-fallback-event rows, per-run summary) for one run."""
    dispatch = pd.read_csv(run_dir / "dispatch.csv")
    dispatch["time"] = pd.to_datetime(dispatch["time"], utc=True).dt.tz_convert(LOCAL_TZ)

    dt_h = 0.25
    if len(dispatch) > 1:
        dt_h = (dispatch["time"].iloc[1] - dispatch["time"].iloc[0]).total_seconds() / 3600.0

    p_droop = dispatch.get("p_droop_kw", pd.Series(0.0, index=dispatch.index)).fillna(0.0)
    total_activation_kwh = float((p_droop.abs() * dt_h).sum())

    if "used_rebap" not in dispatch.columns:
        summary = {
            "scenario": scenario,
            "fcr_activation_total_kwh": round(total_activation_kwh, 3),
            "fallback_steps": 0,
            "activation_at_fallback_kwh": 0.0,
            "imbalance_kwh": 0.0,
            "share_via_imbalance_pct": 0.0,
            "note": "no used_rebap column (pre-diagnostics run)",
        }
        return pd.DataFrame(), summary

    fb = dispatch[dispatch["used_rebap"].fillna(False).astype(bool)].copy()

    rows = []
    for _, r in fb.iterrows():
        pd_kw = float(r.get("p_droop_kw", 0.0))
        act_kwh = abs(pd_kw) * dt_h
        p_imb_pos = float(r.get("p_imb_pos_kw", 0.0))
        p_imb_neg = float(r.get("p_imb_neg_kw", 0.0))
        imb_kwh = float(r.get("imb_volume_kwh", (abs(p_imb_pos) + abs(p_imb_neg)) * dt_h))
        rows.append(
            {
                "scenario": scenario,
                "timestamp": r["time"].strftime("%Y-%m-%d %H:%M"),
                "x_fcr_kw": round(float(r.get("x_fcr_kw", 0.0)), 1),
                "p_droop_kw": round(pd_kw, 3),
                "activation": "import" if pd_kw > 0 else ("export" if pd_kw < 0 else "none"),
                "activation_kwh": round(act_kwh, 4),
                "p_imb_net_kw": round(p_imb_pos - p_imb_neg, 3),
                "imbalance_kwh": round(imb_kwh, 4),
                # Share of THIS step's activation energy that leaked to imbalance (capped at 1).
                "imb_share_of_step": round(min(imb_kwh / act_kwh, 1.0), 4) if act_kwh > 1e-9 else "",
            }
        )
    events = pd.DataFrame(rows)

    imbalance_kwh = float(events["imbalance_kwh"].sum()) if not events.empty else 0.0
    activation_at_fb = float(events["activation_kwh"].sum()) if not events.empty else 0.0
    summary = {
        "scenario": scenario,
        "fcr_activation_total_kwh": round(total_activation_kwh, 3),
        "fallback_steps": int(len(events)),
        "activation_at_fallback_kwh": round(activation_at_fb, 3),
        "imbalance_kwh": round(imbalance_kwh, 3),
        "share_via_imbalance_pct": (
            round(100.0 * imbalance_kwh / total_activation_kwh, 4) if total_activation_kwh > 1e-9 else 0.0
        ),
        "note": "",
    }
    return events, summary


def to_latex(summary: pd.DataFrame) -> str:
    """Compact LaTeX tabular of the per-run imbalance-vs-activation summary."""
    cols = [
        ("scenario", "Scen."),
        ("fcr_activation_total_kwh", "Activation (kWh)"),
        ("fallback_steps", "Fallback steps"),
        ("imbalance_kwh", "Imbalance (kWh)"),
        ("share_via_imbalance_pct", r"Via imbalance (\%)"),
    ]
    header = " & ".join(h for _, h in cols) + r" \\"
    lines = [r"\begin{tabular}{lrrrr}", r"\toprule", header, r"\midrule"]
    for _, r in summary.iterrows():
        cells = [str(r[c]) for c, _ in cols]
        lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines)


def main() -> int:
    parser = ArgumentParser(description="FCR activation energy: physical delivery vs imbalance compensation.")
    parser.add_argument("--runs", nargs="+", default=None, help="LABEL=run_dir pairs (default: S3, S4).")
    parser.add_argument("--output-dir", type=Path, default=RES / "feasibility")
    args = parser.parse_args()

    if args.runs:
        runs = {}
        for item in args.runs:
            label, _, path = item.partition("=")
            runs[label] = Path(path)
    else:
        runs = DEFAULT_RUNS

    event_frames = []
    summaries = []
    for label, run_dir in runs.items():
        if not (run_dir / "dispatch.csv").exists():
            print(f"skip {label}: no dispatch.csv at {run_dir}")
            continue
        events, summary = analyse_run(label, run_dir)
        event_frames.append(events)
        summaries.append(summary)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    events = pd.concat(event_frames, ignore_index=True) if event_frames else pd.DataFrame()
    summary = pd.DataFrame(summaries)
    events_path = args.output_dir / "imbalance_vs_activation_events.csv"
    summary_path = args.output_dir / "imbalance_vs_activation_summary.csv"
    tex_path = args.output_dir / "imbalance_vs_activation_table.tex"
    events.to_csv(events_path, index=False)
    summary.to_csv(summary_path, index=False)
    tex_path.write_text(to_latex(summary) if not summary.empty else "% no runs\n", encoding="utf-8")

    if not summary.empty:
        with pd.option_context("display.width", 200, "display.max_columns", 40):
            print(summary.to_string(index=False))
    print(f"wrote -> {_rel(events_path)}")
    print(f"wrote -> {_rel(summary_path)}")
    print(f"wrote -> {_rel(tex_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
