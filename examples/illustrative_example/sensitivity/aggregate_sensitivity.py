"""
Aggregate a sensitivity batch into relative-sensitivity series.

Reads the manifest written by `python -m flex_dep_opt run-batch` over
`examples/illustrative_example/sensitivity/configs` (one KPI row per swept run),
takes the `base_s3` run as the baseline, and computes for every swept run point
the relative deviation of the gross-profit advantage over the static-price
reference S0:

    delta(x) = advantage(x) / advantage(S3) - 1          [in %]

where `advantage` is the `total_potential_gross_profit_delta_eur` KPI (the same
quantity shown in the comparison figure's panel (a)). A deviation of -100 %
denotes break-even with S0.

Run points are identified by the override TOML stem (see make_configs.py):
    base_s3            -> baseline
    eta_<v*100>        -> efficiency eta = v
    ccyc_<v*100>       -> cycling cost v EUR/kWh
    k(da|id)_<k*10>_s<seed> -> forecast-error level k, given seed

The baseline point of each series (eta 0.98, ccyc 0.02, k 0) is emitted
explicitly with delta = 0 so `sensitivity.csv` is self-contained for plotting.

Usage:
    python examples/illustrative_example/sensitivity/aggregate_sensitivity.py [manifest.csv]
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ADVANTAGE_KPI = "total_potential_gross_profit_delta_eur"

# Baseline parameter values (coincide with S3); the baseline run carries them.
BASE_POINTS = {"eta": 0.98, "ccyc": 0.02, "kda": 0.0, "kid": 0.0}


def _parse_stem(stem: str) -> tuple[str, float, float] | None:
    """Map a config stem to (param, x, seed). Returns None for the baseline/default."""
    if stem in ("base_s3", "default"):
        return None
    parts = stem.split("_")
    fam = parts[0]
    if fam == "eta":
        return "eta", int(parts[1]) / 100.0, float("nan")
    if fam == "ccyc":
        return "ccyc", int(parts[1]) / 100.0, float("nan")
    if fam in ("kda", "kid"):
        seed = float(parts[2][1:]) if len(parts) > 2 and parts[2].startswith("s") else float("nan")
        return fam, int(parts[1]) / 10.0, seed
    raise ValueError(f"unrecognized sensitivity config stem: {stem!r}")


def build_sensitivity(manifest: pd.DataFrame) -> pd.DataFrame:
    """Return the long-form sensitivity table (param, x, seed, advantage_eur, delta_pct)."""
    manifest = manifest.copy()
    manifest["stem"] = manifest["config"].map(lambda p: Path(str(p)).stem)

    failed = manifest[manifest.get("status", "ok") != "ok"]
    if len(failed):
        print(
            f"WARNING: {len(failed)} run(s) failed and are skipped: {', '.join(sorted(failed['stem']))}",
            file=sys.stderr,
        )
    ok = manifest[manifest.get("status", "ok") == "ok"]

    base = ok[ok["stem"] == "base_s3"]
    if base.empty:
        raise ValueError("no successful 'base_s3' run in the manifest - cannot normalize")
    advantage_base = float(base.iloc[0][ADVANTAGE_KPI])
    if advantage_base == 0.0:
        raise ValueError("baseline advantage is zero - relative sensitivity is undefined")

    rows: list[dict] = []
    # Baseline point for every swept series (delta = 0 by construction).
    for param, x in BASE_POINTS.items():
        rows.append(
            {"param": param, "x": x, "seed": float("nan"), "advantage_eur": advantage_base, "delta_pct": 0.0}
        )

    for _, r in ok.iterrows():
        parsed = _parse_stem(str(r["stem"]))
        if parsed is None:
            continue
        param, x, seed = parsed
        advantage = float(r[ADVANTAGE_KPI])
        rows.append(
            {
                "param": param,
                "x": x,
                "seed": seed,
                "advantage_eur": advantage,
                "delta_pct": 100.0 * (advantage / advantage_base - 1.0),
            }
        )

    df = pd.DataFrame(rows).sort_values(["param", "x", "seed"]).reset_index(drop=True)
    return df


def _print_summary(df: pd.DataFrame) -> None:
    label = {
        "eta": "efficiency eta",
        "ccyc": "cycling cost EUR/kWh",
        "kda": "DA forecast level k",
        "kid": "ID forecast level k",
    }
    for param in ("eta", "ccyc", "kda", "kid"):
        sub = df[df["param"] == param]
        if sub.empty:
            continue
        # Mean over seeds (forecast series) or the single value (eta/ccyc).
        agg = sub.groupby("x")["delta_pct"].mean()
        print(f"\n{label[param]}:")
        for x, d in agg.items():
            print(f"  {x:>6.2f} -> {d:+7.2f} %")


def main() -> int:
    default_manifest = sorted(Path("results/batches").glob("configs__*/manifest.csv"), reverse=True)
    if len(sys.argv) > 1:
        manifest_path = Path(sys.argv[1])
    elif default_manifest:
        manifest_path = default_manifest[0]
    else:
        print(
            "ERROR: no manifest given and none found under results/batches/configs__*/",
            file=sys.stderr,
        )
        return 1
    if not manifest_path.exists():
        print(f"ERROR: manifest not found: {manifest_path}", file=sys.stderr)
        return 1

    manifest = pd.read_csv(manifest_path)
    df = build_sensitivity(manifest)

    out_csv = manifest_path.parent / "sensitivity.csv"
    df.to_csv(out_csv, index=False)
    print(f"Sensitivity table written -> {out_csv}")
    _print_summary(df)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
