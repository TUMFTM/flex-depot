"""
stress_test_reserve.py -- ex-post reserve-deliverability stress test.

The energy-reserve headroom (model.py, "FCR energy reserve") carves r kWh per kW
of committed FCR capacity out of both ends of the usable energy band, so an
*unforeseen* droop activation does not push the battery energy E through its
physical bounds. r is sized for the product's energy requirement
(``energy_reserve_minutes``, 15 min by default => r = 0.25 kWh/kW). The carve-out
is a SOFT constraint, so a tight schedule may already sit inside the buffer; and a
sustained activation longer than the design duration draws more than r.

This script asks, ex post and without re-solving: starting from the *committed*
energy state at every FCR-covered step, would a synthetic SUSTAINED FULL activation
(droop = +/-1) held over a 15- and a 30-minute window keep E inside the hard band
[E_lower, E_upper], or would it spill? Any overshoot is energy that cannot be
physically delivered and would settle at the imbalance (reBAP) price.

By default (``--baseline schedule``) the activation is superimposed on the committed
spot schedule of the stress window, as in operation; the energy band moves over time
and the schedule follows it. ``--baseline frozen`` sets the scheduled power to zero
instead, which also counts spills caused by the missing schedule. At the design
duration a step can spill where the SOFT buffer was already intruded (reserve_slack
> 0) or where the efficiency losses of the combined power differ from the zero-power
assumption; a 30-minute activation draws twice r and probes the behaviour beyond the
design point. The *combined*
effect of the real (small) activation on top of the running schedule is already
captured by the realised imbalance fallbacks (build_fallback_events.py).

Method (per starting step t0, per direction, per window W):
  * full activation power:   up  (droop=+1) -> p_droop = -x_fcr (export, discharge)
                             down(droop=-1) -> p_droop = +x_fcr (import, charge)
  * walk E forward with the model's efficiency recursion
        dE = eta_c * p_net * dt         (charge, p_net >= 0)
        dE = p_net * dt / eta_d         (discharge, p_net < 0)
    from the committed E[t0] over the W-minute window, re-using x_fcr per step
    (0 past the slot), on top of the selected baseline schedule.
  * up-activation discharges -> stresses the LOWER edge; down-activation charges
    -> stresses the UPPER edge. Shortfall = how far E crosses the edge (kWh).

Efficiencies and the reserve sizing are read from each run's ``settings.toml``.

Outputs (to --output-dir, default results/illustrative_example/feasibility/):
  * stress_test_steps.csv     one row per (step, direction, window) with a shortfall
  * stress_test_summary.csv   per run x window: steps stressed, violations, worst case
  * stress_test_table.tex     compact LaTeX summary for the appendix

Usage (from repo root):
    PYTHONPATH=src python \
        examples/illustrative_example/feasibility/stress_test_reserve.py
    python .../stress_test_reserve.py --runs S3=results/illustrative_example/s3 \
        --windows 15 30
"""

from __future__ import annotations

import tomllib
from argparse import ArgumentParser
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
RES = REPO / "results" / "illustrative_example"
LOCAL_TZ = "Europe/Berlin"

# Default runs: the two scenarios that commit FCR capacity.
DEFAULT_RUNS = {"S3": RES / "s3", "S4": RES / "s4"}
DEFAULT_WINDOWS_MIN = (15.0, 30.0)


def _rel(path: Path) -> str:
    """Repo-relative path for printing, or the absolute path if outside the repo."""
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def _find_key(d: object, key: str) -> object:
    """Depth-first search for ``key`` anywhere in a nested TOML mapping."""
    if isinstance(d, dict):
        if key in d:
            return d[key]
        for v in d.values():
            found = _find_key(v, key)
            if found is not None:
                return found
    return None


def _read_params(run_dir: Path) -> dict:
    """eta_c, eta_d and the reserve sizing from the run's settings.toml (with defaults)."""
    params = {"eta_c": 0.98, "eta_d": 0.98, "reserve_minutes": 15.0}
    toml_path = run_dir / "settings.toml"
    if toml_path.exists():
        cfg = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        for key, name in (
            ("eta_grid2depot", "eta_c"),
            ("eta_depot2grid", "eta_d"),
            ("energy_reserve_minutes", "reserve_minutes"),
        ):
            val = _find_key(cfg, key)
            if val is not None:
                params[name] = float(val)
    return params


def _delta_e(p_net_kw: np.ndarray, dt_h: float, eta_c: float, eta_d: float) -> np.ndarray:
    """Battery-side energy change for a grid flow p_net (import-positive), per model.py."""
    return np.where(p_net_kw >= 0.0, eta_c * p_net_kw * dt_h, p_net_kw * dt_h / eta_d)


def stress_run(
    scenario: str, run_dir: Path, windows_min: tuple[float, ...], baseline: str = "schedule"
) -> tuple[pd.DataFrame, list[dict]]:
    """Stress every FCR-covered step of one run; return (per-step hits, per-window summaries)."""
    dispatch = pd.read_csv(run_dir / "dispatch.csv")
    dispatch["time"] = pd.to_datetime(dispatch["time"], utc=True).dt.tz_convert(LOCAL_TZ)
    dispatch = dispatch.reset_index(drop=True)

    needed = {"E_kWh", "E_lower_kWh", "E_upper_kWh", "x_fcr_kw"}
    missing = needed - set(dispatch.columns)
    if missing:
        raise KeyError(f"{scenario}: dispatch.csv missing columns {sorted(missing)}")

    par = _read_params(run_dir)
    eta_c, eta_d = par["eta_c"], par["eta_d"]

    dt_h = 0.25
    if len(dispatch) > 1:
        dt_h = (dispatch["time"].iloc[1] - dispatch["time"].iloc[0]).total_seconds() / 3600.0

    time = dispatch["time"].to_numpy()
    e_start = dispatch["E_kWh"].to_numpy(dtype=float)  # E[t] at the start of each row
    e_lower = dispatch["E_lower_kWh"].to_numpy(dtype=float)  # bounds on E[t]
    e_upper = dispatch["E_upper_kWh"].to_numpy(dtype=float)
    x_fcr = dispatch["x_fcr_kw"].to_numpy(dtype=float)
    n = len(dispatch)

    # Committed spot power: net power without FCR activation and fallback imbalance.
    p_spot = np.zeros(n)
    if baseline == "schedule":
        p_imb = dispatch["p_imb_pos_kw"].fillna(0.0) - dispatch["p_imb_neg_kw"].fillna(0.0)
        p_spot = (dispatch["p_net_kw"] - dispatch["p_droop_kw"].fillna(0.0) - p_imb).to_numpy(dtype=float)

    fcr_steps = np.flatnonzero(x_fcr > 0.0)
    hit_rows: list[dict] = []
    summaries: list[dict] = []

    for w_min in windows_min:
        w_steps = max(1, int(round(w_min / (dt_h * 60.0))))
        n_stressed = 0
        n_violate = 0
        shortfall_total = 0.0
        worst = {"shortfall": 0.0, "ts": None, "dir": None}

        for t0 in fcr_steps:
            end = min(t0 + w_steps, n - 1)  # need E_lower/upper at t0+w_steps to bound the final E
            if end <= t0:
                continue
            n_stressed += 1
            idx = np.arange(t0, end)  # steps actually advanced
            for direction, droop in (("up", +1.0), ("down", -1.0)):
                # Full sustained activation on top of the baseline schedule.
                p_net_stress = p_spot[idx] - droop * x_fcr[idx]
                e_traj = e_start[t0] + np.cumsum(_delta_e(p_net_stress, dt_h, eta_c, eta_d))
                # After advancing step k (row idx[k]) the energy is E[idx[k]+1],
                # bounded by the next row's band edges.
                nxt = idx + 1
                if direction == "up":  # discharge -> stresses the lower edge
                    breach = e_lower[nxt] - e_traj
                else:  # charge -> stresses the upper edge
                    breach = e_traj - e_upper[nxt]
                shortfall = float(np.max(breach)) if breach.size else 0.0
                if shortfall > 1e-6:
                    n_violate += 1
                    shortfall_total += shortfall
                    k = int(np.argmax(breach))
                    hit_rows.append(
                        {
                            "scenario": scenario,
                            "start_time": pd.Timestamp(time[t0]).strftime("%Y-%m-%d %H:%M"),
                            "window_min": w_min,
                            "direction": direction,
                            "x_fcr_kw": round(float(x_fcr[t0]), 1),
                            "breach_time": pd.Timestamp(time[nxt[k]]).strftime("%Y-%m-%d %H:%M"),
                            "shortfall_kwh": round(shortfall, 4),
                        }
                    )
                    if shortfall > worst["shortfall"]:
                        worst = {
                            "shortfall": shortfall,
                            "ts": pd.Timestamp(time[t0]).strftime("%Y-%m-%d %H:%M"),
                            "dir": direction,
                        }

        summaries.append(
            {
                "scenario": scenario,
                "baseline": baseline,
                "window_min": w_min,
                "reserve_minutes": par["reserve_minutes"],
                "fcr_steps_stressed": n_stressed,
                "violations": n_violate,
                "violation_pct": round(100.0 * n_violate / (2 * n_stressed), 3) if n_stressed else 0.0,
                "shortfall_total_kwh": round(shortfall_total, 3),
                "shortfall_max_kwh": round(worst["shortfall"], 4),
                "worst_step": worst["ts"] or "",
                "worst_direction": worst["dir"] or "",
            }
        )

    return pd.DataFrame(hit_rows), summaries


def to_latex(summary: pd.DataFrame) -> str:
    """Compact LaTeX tabular of the per-run x window stress summary."""
    cols = [
        ("scenario", "Scen."),
        ("window_min", "Window (min)"),
        ("fcr_steps_stressed", "FCR steps"),
        ("violations", "Violations"),
        ("shortfall_max_kwh", "Max shortfall (kWh)"),
        ("shortfall_total_kwh", "Total shortfall (kWh)"),
    ]
    header = " & ".join(h for _, h in cols) + r" \\"
    lines = [r"\begin{tabular}{lrrrrr}", r"\toprule", header, r"\midrule"]
    for _, r in summary.iterrows():
        cells = [str(r[c]) for c, _ in cols]
        lines.append(" & ".join(cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(lines)


def main() -> int:
    parser = ArgumentParser(
        description="Reserve-deliverability stress test (synthetic sustained activation)."
    )
    parser.add_argument("--runs", nargs="+", default=None, help="LABEL=run_dir pairs (default: S3, S4).")
    parser.add_argument(
        "--windows",
        nargs="+",
        type=float,
        default=list(DEFAULT_WINDOWS_MIN),
        help="Activation windows in minutes.",
    )
    parser.add_argument(
        "--baseline",
        choices=("schedule", "frozen"),
        default="schedule",
        help="Scheduled power during the stress window: committed spot schedule or zero.",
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

    windows = tuple(args.windows)
    hit_frames = []
    summaries: list[dict] = []
    for label, run_dir in runs.items():
        if not (run_dir / "dispatch.csv").exists():
            print(f"skip {label}: no dispatch.csv at {run_dir}")
            continue
        hits, summ = stress_run(label, run_dir, windows, args.baseline)
        hit_frames.append(hits)
        summaries.extend(summ)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    steps = pd.concat(hit_frames, ignore_index=True) if hit_frames else pd.DataFrame()
    summary = pd.DataFrame(summaries)
    steps_path = args.output_dir / "stress_test_steps.csv"
    summary_path = args.output_dir / "stress_test_summary.csv"
    tex_path = args.output_dir / "stress_test_table.tex"
    steps.to_csv(steps_path, index=False)
    summary.to_csv(summary_path, index=False)
    tex_path.write_text(to_latex(summary) if not summary.empty else "% no runs\n", encoding="utf-8")

    if summary.empty:
        print("no runs stressed.")
    else:
        with pd.option_context("display.width", 200, "display.max_columns", 40):
            print(summary.to_string(index=False))
    print(f"wrote -> {_rel(steps_path)}")
    print(f"wrote -> {_rel(summary_path)}")
    print(f"wrote -> {_rel(tex_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
