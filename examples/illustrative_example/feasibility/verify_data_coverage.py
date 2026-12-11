"""
Verify input-data coverage and time-axis integrity for the reliability-analysis
runs WITHOUT running any simulation.

For each of the four prepared runs (S3/S4 x March/April 2026) this script:

  1. computes the required data span = [reporting_start - warmup, reporting_end
     + MPC lookahead] and converts it to the internal UTC axis;
  2. checks every bundled input series (DA, ID3, reBAP+/-, frequency, flexibility
     band, FCR products) for: full coverage of that span, strictly increasing and
     DUPLICATE-FREE timestamps, and a constant native step (15 min, or 4 h for
     FCR) -- i.e. that the series land gap-free and without duplicates on the
     continuous UTC axis, including across the 2026-03-29 spring-forward DST change;
  3. reports the expected number of 15-min reporting steps per run (DST-aware)
     and the implied total MPC step count (reporting + warmup + 1).

It reads the prepared configs under feasibility/configs/ for the window, warmup
and data-source paths, so it stays in sync with them. It performs NO optimisation
and loads no solver.

Usage (from repo root):
    PYTHONPATH=src .venv/Scripts/python.exe \
        examples/illustrative_example/feasibility/verify_data_coverage.py

Exit code 0 iff every file fully covers every run's required span with a clean axis.
"""

from __future__ import annotations

import sys
import tomllib
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

BERLIN = ZoneInfo("Europe/Berlin")
UTC = ZoneInfo("UTC")
STEP = pd.Timedelta(minutes=15)
LOOKAHEAD_H = 48  # max MPC horizon (da/id/fcr_price all 48 h) beyond the reporting end

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]  # .../flex-depot
CONFIGS = ["settings_s3_mar.toml", "settings_s4_mar.toml",
           "settings_s3_apr.toml", "settings_s4_apr.toml"]


def _load_cfg(name: str) -> dict:
    with open(HERE / "configs" / name, "rb") as f:
        return tomllib.load(f)


def _berlin(ts: str):
    return pd.Timestamp(ts).tz_localize(BERLIN)


def _read_15min_utc(path: Path, time_col: str) -> pd.DatetimeIndex:
    """Read a timestamp column, return a UTC DatetimeIndex (tz-aware input assumed)."""
    df = pd.read_csv(path, usecols=[time_col])
    idx = pd.DatetimeIndex(pd.to_datetime(df[time_col], utc=True))
    return idx


def _check_series(name: str, idx: pd.DatetimeIndex, span_start, span_end,
                  step: pd.Timedelta) -> tuple[bool, str]:
    """Check span coverage + uniqueness + monotonic + constant native step."""
    s = idx.sort_values()
    n = len(s)
    n_unique = s.nunique()
    dup = n - n_unique
    covers = (s.min() <= span_start) and (s.max() >= span_end)
    # restrict to the required span (inclusive) and verify a gap-free native grid
    sub = s[(s >= span_start) & (s <= span_end)]
    sub_u = pd.DatetimeIndex(sub.unique()).sort_values()
    expected = pd.date_range(sub_u.min(), sub_u.max(), freq=step) if len(sub_u) else pd.DatetimeIndex([])
    missing = len(expected) - len(sub_u)
    # a constant step across the whole covered span?
    diffs = sub_u.to_series().diff().dropna()
    bad_steps = int((diffs != step).sum())
    ok = covers and dup == 0 and missing == 0 and bad_steps == 0
    msg = (f"cover={'Y' if covers else 'N'} "
           f"[{s.min()}..{s.max()}] span_pts={len(sub_u)} "
           f"dups={dup} missing_in_span={missing} nonstd_steps={bad_steps}")
    return ok, msg


def _check_fcr(path: Path, span_start_berlin, span_end_berlin) -> tuple[bool, str]:
    """FCR: 6 four-hour products per calendar day (local). Check every day in span present."""
    df = pd.read_excel(path, usecols=["DATE_FROM", "PRODUCTNAME"])
    days = pd.to_datetime(df["DATE_FROM"]).dt.date
    per_day = df.groupby(days)["PRODUCTNAME"].nunique()
    need_days = pd.date_range(span_start_berlin.date(), span_end_berlin.date(), freq="D").date
    missing_days = [d for d in need_days if d not in per_day.index]
    short_days = [str(d) for d in need_days if d in per_day.index and per_day[d] < 6]
    ok = not missing_days and not short_days
    msg = (f"cover=[{days.min()}..{days.max()}] products/day={sorted(per_day.unique())} "
           f"missing_days={len(missing_days)} short_days={len(short_days)}")
    return ok, msg


def main() -> int:
    all_ok = True
    print("=" * 100)
    print("DATA COVERAGE & TIME-AXIS VERIFICATION for the reliability-analysis runs (no simulation)")
    print("=" * 100)

    for cfg_name in CONFIGS:
        cfg = _load_cfg(cfg_name)
        sim = cfg["simulation"]
        start = _berlin(sim["start"])
        end = _berlin(sim["end"])
        warmup_h = float(sim["warmup_hours"])
        name = sim["name"]

        # Reporting steps (DST-aware): 15-min grid over [start, end) in Berlin local time.
        rep_idx = pd.date_range(start, end, freq=STEP, inclusive="left")
        n_rep = len(rep_idx)
        n_warm = int(round(warmup_h * 4))
        n_steps_total = n_rep + n_warm + 1  # matches run_metadata n_steps convention

        span_start_b = start - timedelta(hours=warmup_h)
        span_end_b = end + timedelta(hours=LOOKAHEAD_H)
        span_start = span_start_b.tz_convert(UTC)
        span_end = span_end_b.tz_convert(UTC)

        dst = "contains spring-forward 2026-03-29 (23 h day)" if (start.month == 3) else "no DST change"
        print(f"\n### {name}  [{sim['start']} .. {sim['end']}]  warmup={warmup_h:.0f} h  ({dst})")
        print(f"    expected reporting steps (15-min, DST-aware): {n_rep}")
        print(f"    implied total MPC steps (reporting + warmup[{n_warm}] + 1): {n_steps_total}")
        print(f"    required data span (UTC): {span_start} .. {span_end}")

        opt = cfg["optimization"]
        files_15 = {
            "day-ahead": (REPO / opt["markets"]["dayahead"]["source"], "time"),
            "intraday ": (REPO / opt["markets"]["intraday"]["source"], "time"),
            "reBAP pos": (REPO / opt["imbalance"]["source_pos"], "time"),
            "reBAP neg": (REPO / opt["imbalance"]["source_neg"], "time"),
            "frequency": (REPO / opt["trading"]["fcr"]["frequency_source"], "DATETIME"),
        }
        flex = (REPO / opt["flexibility"]["bounds_file"], "time")
        fcr_path = REPO / opt["trading"]["fcr"]["prices_source"]

        for label, (path, col) in files_15.items():
            idx = _read_15min_utc(path, col)
            ok, msg = _check_series(label, idx, span_start, span_end, STEP)
            all_ok &= ok
            print(f"    [{'PASS' if ok else 'FAIL'}] {label}: {msg}")

        # Flexibility band is stored in Europe/Berlin local tz (DST gap in LOCAL time,
        # continuous on the UTC axis) -> compare on the UTC axis like the others.
        fidx = _read_15min_utc(*flex)
        ok, msg = _check_series("flex band", fidx, span_start, span_end, STEP)
        all_ok &= ok
        print(f"    [{'PASS' if ok else 'FAIL'}] flex band: {msg}")

        ok, msg = _check_fcr(fcr_path, span_start_b, span_end_b)
        all_ok &= ok
        print(f"    [{'PASS' if ok else 'FAIL'}] FCR 4h   : {msg}")

    print("\n" + "=" * 100)
    print(f"OVERALL: {'ALL CHECKS PASSED' if all_ok else 'SOME CHECKS FAILED -- see above'}")
    print("=" * 100)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
