"""Generate the bundled *synthetic* continuous-intraday (ID3) example price series.

The illustrative example (S1-S4) and the quick-start need a 15-min intraday
price series to exercise arbitrage, peak-shaving and imbalance behaviour. The
real DE-LU ID3 market results (EPEX SPOT) are **not redistributable**: EPEX's
licence permits research and teaching use but prohibits passing the data to
third parties, which includes publishing it in a public repository. This script
therefore produces a *synthetic* series.

Model: intraday tracks day-ahead
-------------------------------
Real intraday prices follow the day-ahead price closely (correlation ~0.9) with
a smaller, mean-reverting intraday deviation. The synthetic series reproduces
that structure:

    price_ID(t) = price_DA(t) + spread(t)

where ``price_DA`` is the bundled day-ahead example series and ``spread`` is a
fresh draw from a mean-reverting (AR(1)) process. The AR(1) parameters (mean,
autocorrelation, innovation std) and the rare spike parameters were calibrated
**once** against aggregate statistics of a real ID3-minus-DA spread. Only those
summary parameters live in this file.

Integrity note
--------------
The emitted intraday series equals the (real) bundled day-ahead series plus a
*synthetic* deviation -- it is not a copy, perturbed or otherwise, of any real
intraday price path. It matches the real intraday series *statistically* (level,
volatility, day-ahead correlation, negative-price frequency), not point by
point. If the day-ahead series itself is ever replaced by a synthetic one, this
generator will anchor to that instead with no change needed here.

Output (schema matches the other bundled price CSVs: ``time,price`` in EUR/kWh)::

    data/example/prices/prices_IDC_example.csv

The series is fully reproducible: the index comes from the day-ahead file and
all randomness is seeded (``--seed``, default 42).

Usage::

    python scripts/generate_example_idc_prices.py            # (re)generate the CSV
    python scripts/generate_example_idc_prices.py --check    # verify bundled vs. fresh draw
    python scripts/generate_example_idc_prices.py --stats    # print summary statistics

The script is self-contained (only pandas + numpy) and deliberately lives
outside the ``flex_dep_opt`` package: it is a reproducibility helper, not part
of the commercialisation tool.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

_PRICES_DIR = Path(__file__).resolve().parents[1] / "data" / "example" / "prices"
DA_PATH = _PRICES_DIR / "prices_DA_example.csv"
OUT_PATH = _PRICES_DIR / "prices_IDC_example.csv"

# --- parameters calibrated against aggregate statistics of a real ID3-minus-DA
# spread (EUR/kWh); no real observation is stored here --------------------------
SPREAD_AR_PHI = 0.929     # AR(1) mean-reversion of the spread (stable across months)

# The real intraday-minus-day-ahead spread is strongly seasonal: its magnitude is
# lowest in late winter (Feb ~14 EUR/MWh) and highest in spring/early summer with
# more PV (Jun ~40 EUR/MWh). A single stationary variance would make any single
# month look wrong, so the spread's monthly mean and std are matched to the real
# series month by month. (month -> (mean, std) in EUR/kWh.)
SPREAD_MONTHLY = {
    1:  (0.0088, 0.0357),   # Jan
    2:  (-0.0023, 0.0140),  # Feb
    3:  (-0.0005, 0.0228),  # Mar
    4:  (-0.0025, 0.0332),  # Apr
    5:  (0.0023, 0.0257),   # May
    6:  (0.0023, 0.0397),   # Jun
    12: (-0.0264, 0.0064),  # Dec (series starts 2025-12-31, a few steps)
}

PRICE_MIN, PRICE_MAX = -0.65, 1.00  # clip bounds (EUR/kWh)
DECIMALS = 5


def generate(seed: int = 42, da_path: Path = DA_PATH) -> pd.DataFrame:
    """Return a synthetic ``time,price`` intraday series anchored to day-ahead."""
    rng = np.random.default_rng(seed)
    da = pd.read_csv(da_path, parse_dates=["time"])
    idx = da["time"]
    da_price = da["price"].to_numpy()
    n = len(da_price)
    month = np.asarray(idx.dt.month)

    # per-step seasonal targets (mean, std) for the spread
    mean_t = np.array([SPREAD_MONTHLY[m][0] for m in month])
    std_t = np.array([SPREAD_MONTHLY[m][1] for m in month])
    # AR(1) innovation std that yields the target stationary std in each month
    innov_std_t = std_t * np.sqrt(1.0 - SPREAD_AR_PHI ** 2)

    # AR(1) mean-reverting spread with seasonally varying mean and variance
    dev = np.empty(n)  # deviation from the (time-varying) seasonal mean
    innov = rng.normal(0.0, 1.0, n) * innov_std_t
    dev[0] = innov[0]
    for t in range(1, n):
        dev[t] = SPREAD_AR_PHI * dev[t - 1] + innov[t]
    spread = mean_t + dev

    price = np.clip(da_price + spread, PRICE_MIN, PRICE_MAX).round(DECIMALS)
    return pd.DataFrame({"time": idx, "price": price})


def summary(df: pd.DataFrame, da_path: Path = DA_PATH) -> dict:
    """Aggregate statistics used to sanity-check calibration."""
    p = df["price"].to_numpy()
    t = df["time"]
    wd = t.dt.dayofweek.to_numpy()
    da = pd.read_csv(da_path, parse_dates=["time"])["price"].to_numpy()
    spread = p - da
    return {
        "n": len(p),
        "mean": round(float(p.mean()), 5),
        "std": round(float(p.std()), 5),
        "min": round(float(p.min()), 5),
        "max": round(float(p.max()), 5),
        "frac<0": round(float((p < 0).mean()), 5),
        "weekday_mean": round(float(p[wd < 5].mean()), 5),
        "weekend_mean": round(float(p[wd >= 5].mean()), 5),
        "corr_id_da": round(float(np.corrcoef(p, da)[0, 1]), 4),
        "RMS(id-da)_eur_per_mwh": round(float(np.sqrt((spread ** 2).mean()) * 1000), 2),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    ap.add_argument("--out", type=Path, default=OUT_PATH, help="output CSV path")
    ap.add_argument("--check", action="store_true",
                    help="compare a fresh draw against the bundled CSV and exit")
    ap.add_argument("--stats", action="store_true",
                    help="print summary statistics of the generated series")
    args = ap.parse_args()

    df = generate(args.seed)

    if args.check:
        bundled = pd.read_csv(args.out, parse_dates=["time"])
        same = bundled["price"].round(DECIMALS).equals(df["price"])
        print("MATCH" if same else "DIFFERS", f"(seed={args.seed}, out={args.out})")
        raise SystemExit(0 if same else 1)

    if args.stats:
        for k, v in summary(df).items():
            print(f"{k:>24} = {v}")
        return

    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    print(f"wrote {len(df)} rows -> {args.out}")


if __name__ == "__main__":
    main()
