"""Forecast diagnostics for the perturbed-price forecasts (S4 and the k_DA/k_ID sweeps).

Scenario S4 and the forecast-error sweeps perturb the realized price into the series the
optimizer decides on, ``decision = settlement + sigma * z`` with ``z`` a unit-variance
AR(1) path. Calling ``k = 1`` "matching a benchmark" refers to the RMSE only: a forecast
can match a benchmark's RMSE and still be far from uninformative. This script quantifies
*how* informative each perturbed forecast is, directly from the input price series — no
MILP solve and no simulation outputs are needed.

For the day-ahead (DA) and intraday (ID) decision prices it evaluates, over the reporting
window of the illustrative example:

  * the S4 forecast,
  * the sweep levels k in {0.2, 0.4, 0.6, 1.0} (metrics computed per seed, then averaged
    over the three seeds),
  * a 24 h-lag previous-day forecast (persistence),
  * and, for ID, the realized DA price used as the ID forecast (the benchmark that
    defines k_ID = 1).

Metrics: RMSE, MAE, bias, Pearson correlation, a skill score against the constant
window-mean forecast, an intraday rank correlation (Spearman per local calendar day,
averaged over days) and — for the ID forecasts — the correlation and sign-hit rate of the
predicted ID-DA spread given the realized DA price.

The forecasts are read through ``load_inputs`` so the exact AR(1) path the optimizer saw
is reproduced (the path starts at the warm-up start; redrawing it over the reporting
window only would give a different realization). This is a supplementary appendix check,
not one of the numbered analyses, and is not required to reproduce the paper.

Usage (from the repository root):
    python examples/illustrative_example/sensitivity/forecast_diagnostics.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
EXAMPLE_DIR = HERE.parent
REPO_ROOT = EXAMPLE_DIR.parent.parent
# Prefer this repository's source over any editable-installed flex_dep_opt, so the
# diagnostics run against the code that produced the paper's forecasts.
sys.path.insert(0, str(REPO_ROOT / "src"))

from flex_dep_opt.batch import _load_merged  # noqa: E402
from flex_dep_opt.config.settings import Settings  # noqa: E402
from flex_dep_opt.io.inputs import load_inputs, simulation_window  # noqa: E402
from flex_dep_opt.io.prices import read_prices_csv  # noqa: E402

S4_TOML = EXAMPLE_DIR / "settings_s4.toml"
CONFIGS_DIR = HERE / "configs"
DEFAULT_TOML = CONFIGS_DIR / "default.toml"
OUT_DIR = REPO_ROOT / "results" / "illustrative_example" / "sensitivity"

LOCAL_TZ = "Europe/Berlin"
EUR_PER_MWH = 1000.0  # input prices are in EUR/kWh
LAG_HOURS = 24.0  # previous-day (persistence) forecast
# Sweep levels as (file code, k); three seeds each (sensitivity/configs/k{da,id}_<code>_s<seed>.toml).
K_LEVELS = [("02", 0.2), ("04", 0.4), ("06", 0.6), ("10", 1.0)]
SEEDS = (1, 2, 3)

# Metric columns carried through the per-forecast rows.
METRIC_KEYS = (
    "rmse_eur_per_mwh",
    "mae_eur_per_mwh",
    "bias_eur_per_mwh",
    "pearson_r",
    "skill_score",
    "daily_rank_corr",
    "spread_r",
    "spread_sign_hit_rate",
)


# =============================================================================
# Metrics
# =============================================================================
def _metrics(
    forecast: np.ndarray,
    realized: np.ndarray,
    local_index: pd.DatetimeIndex,
    da_realized: np.ndarray | None = None,
) -> dict[str, float]:
    """All metrics for one forecast vs. the realized price (arrays already in EUR/MWh).

    ``local_index`` is the Europe/Berlin timestamp of each interval (for the per-day rank
    correlation). If ``da_realized`` is given, the forecast is an ID forecast and the
    ID-DA spread metrics are added (correlation and sign-hit of the predicted spread,
    given the realized DA price).
    """
    err = forecast - realized
    mse = float(np.mean(err**2))
    mse_ref = float(np.mean((realized - realized.mean()) ** 2))  # constant window-mean forecast
    out = {
        "rmse_eur_per_mwh": float(np.sqrt(mse)),
        "mae_eur_per_mwh": float(np.mean(np.abs(err))),
        "bias_eur_per_mwh": float(np.mean(err)),
        "pearson_r": float(np.corrcoef(forecast, realized)[0, 1]),
        "skill_score": 1.0 - mse / mse_ref,
        "daily_rank_corr": _daily_rank_corr(forecast, realized, local_index),
        "spread_r": float("nan"),
        "spread_sign_hit_rate": float("nan"),
    }
    if da_realized is not None:
        spread_forecast = forecast - da_realized  # predicted ID-DA spread
        spread_realized = realized - da_realized  # realized ID-DA spread
        out["spread_r"] = float(np.corrcoef(spread_forecast, spread_realized)[0, 1])
        out["spread_sign_hit_rate"] = float(np.mean(np.sign(spread_forecast) == np.sign(spread_realized)))
    return out


def _daily_rank_corr(forecast: np.ndarray, realized: np.ndarray, local_index: pd.DatetimeIndex) -> float:
    """Mean over local calendar days of the within-day Spearman rank correlation.

    Spearman is the Pearson correlation of the (tie-averaged) ranks; computing it directly
    keeps this script free of a SciPy dependency that pandas' ``method="spearman"`` would pull in.
    """
    df = pd.DataFrame({"f": forecast, "y": realized}, index=local_index)
    corrs = [
        np.corrcoef(day["f"].rank(), day["y"].rank())[0, 1]
        for _, day in df.groupby(df.index.date)
        if len(day) >= 2
    ]
    return float(np.nanmean(corrs)) if corrs else float("nan")


# =============================================================================
# Input access
# =============================================================================
def _report_window(settings: Settings) -> tuple[pd.Timestamp, pd.Timestamp]:
    _, report_start, end = simulation_window(settings)
    return report_start, end


def _window(series: pd.Series, report_start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Slice a UTC series to the reporting window [report_start, end) and convert to EUR/MWh."""
    return series[(series.index >= report_start) & (series.index < end)] * EUR_PER_MWH


def _forecast_window(
    settings: Settings, market: str, report_start: pd.Timestamp, end: pd.Timestamp
) -> np.ndarray:
    """The MPC decision price for `market` ("DA"/"ID") over the reporting window, EUR/MWh."""
    return _window(load_inputs(settings).forecast_prices[market], report_start, end).to_numpy()


def _previous_day_window(
    source: str, index: pd.DatetimeIndex, report_start: pd.Timestamp, end: pd.Timestamp
) -> np.ndarray:
    """24 h-lag persistence forecast on the reporting window, EUR/MWh.

    Read from the full price CSV, because the first reporting day needs the price of the
    day before the reporting window begins.
    """
    full = read_prices_csv(source) * EUR_PER_MWH
    lagged = full.copy()
    lagged.index = lagged.index + pd.Timedelta(hours=LAG_HOURS)  # lagged[t] = price[t - 24 h]
    return lagged.reindex(index).to_numpy()


# =============================================================================
# Row assembly
# =============================================================================
def _sweep_rows(
    market: str,
    realized: np.ndarray,
    local_index: pd.DatetimeIndex,
    report_start: pd.Timestamp,
    end: pd.Timestamp,
    da_realized: np.ndarray | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """One averaged row per k level (metrics computed per seed, then averaged), plus the
    individual per-seed rows."""
    prefix = "kda" if market == "DA" else "kid"
    mean_rows: list[dict[str, Any]] = []
    per_seed_rows: list[dict[str, Any]] = []
    for code, k in K_LEVELS:
        seed_metrics: list[dict[str, float]] = []
        sigma = float("nan")
        for seed in SEEDS:
            settings = _load_merged(str(CONFIGS_DIR / f"{prefix}_{code}_s{seed}.toml"), str(DEFAULT_TOML))
            fe = (
                settings.optimization.markets.dayahead
                if market == "DA"
                else settings.optimization.markets.intraday
            ).forecast_error
            sigma = float(fe.sigma_eur_per_mwh)
            forecast = _forecast_window(settings, market, report_start, end)
            m = _metrics(forecast, realized, local_index, da_realized)
            seed_metrics.append(m)
            per_seed_rows.append(
                {
                    "market": market,
                    "forecast": f"k={k:.1f}",
                    "k": k,
                    "seed": seed,
                    "sigma_eur_per_mwh": sigma,
                    **m,
                }
            )
        averaged = {key: float(np.mean([m[key] for m in seed_metrics])) for key in METRIC_KEYS}
        mean_rows.append(
            {
                "market": market,
                "forecast": f"k={k:.1f}",
                "sigma_eur_per_mwh": sigma,
                "n_seeds": len(SEEDS),
                **averaged,
            }
        )
    return mean_rows, per_seed_rows


def build_rows() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Assemble the diagnostics table and the per-seed sweep table."""
    s4 = Settings.from_toml(S4_TOML)
    report_start, end = _report_window(s4)

    s4_inputs = load_inputs(s4)
    da_realized_s = _window(s4_inputs.prices["DA"], report_start, end)
    id_realized_s = _window(s4_inputs.prices["ID"], report_start, end)
    index = da_realized_s.index
    local_index = index.tz_convert(LOCAL_TZ)
    da_realized = da_realized_s.to_numpy()
    id_realized = id_realized_s.to_numpy()

    da_source = s4.optimization.markets.dayahead.source
    id_source = s4.optimization.markets.intraday.source
    s4_sigma_da = float(s4.optimization.markets.dayahead.forecast_error.sigma_eur_per_mwh)
    s4_sigma_id = float(s4.optimization.markets.intraday.forecast_error.sigma_eur_per_mwh)

    rows: list[dict[str, Any]] = []

    # --- Day-ahead forecasts (realized DA as the target) ---
    rows.append(
        {
            "market": "DA",
            "forecast": "S4",
            "sigma_eur_per_mwh": s4_sigma_da,
            "n_seeds": 1,
            **_metrics(_forecast_window(s4, "DA", report_start, end), da_realized, local_index),
        }
    )
    da_sweep, da_per_seed = _sweep_rows("DA", da_realized, local_index, report_start, end, None)
    rows.extend(da_sweep)
    rows.append(
        {
            "market": "DA",
            "forecast": "Previous day",
            "sigma_eur_per_mwh": float("nan"),
            "n_seeds": 1,
            **_metrics(_previous_day_window(da_source, index, report_start, end), da_realized, local_index),
        }
    )

    # --- Intraday forecasts (realized ID as the target; spread given realized DA) ---
    rows.append(
        {
            "market": "ID",
            "forecast": "S4",
            "sigma_eur_per_mwh": s4_sigma_id,
            "n_seeds": 1,
            **_metrics(_forecast_window(s4, "ID", report_start, end), id_realized, local_index, da_realized),
        }
    )
    id_sweep, id_per_seed = _sweep_rows("ID", id_realized, local_index, report_start, end, da_realized)
    rows.extend(id_sweep)
    rows.append(
        {
            "market": "ID",
            "forecast": "Previous day",
            "sigma_eur_per_mwh": float("nan"),
            "n_seeds": 1,
            **_metrics(_previous_day_window(id_source, index, report_start, end), id_realized, local_index),
        }
    )
    rows.append(
        {
            "market": "ID",
            "forecast": "DA price",
            "sigma_eur_per_mwh": float("nan"),
            "n_seeds": 1,
            **_metrics(da_realized, id_realized, local_index),
        }
    )

    columns = ["market", "forecast", "sigma_eur_per_mwh", "n_seeds", *METRIC_KEYS]
    table = pd.DataFrame(rows)[columns]
    per_seed_cols = ["market", "forecast", "k", "seed", "sigma_eur_per_mwh", *METRIC_KEYS]
    per_seed = pd.DataFrame(da_per_seed + id_per_seed)[per_seed_cols]
    return table, per_seed


# =============================================================================
# Output
# =============================================================================
# (csv key, LaTeX header, applicable-to-all-rows) — bias is intentionally omitted here.
_TEX_METRICS = [
    ("rmse_eur_per_mwh", "RMSE", "{:.3f}"),
    ("mae_eur_per_mwh", "MAE", "{:.3f}"),
    ("pearson_r", "$r$", "{:.3f}"),
    ("skill_score", "Skill", "{:.3f}"),
    ("daily_rank_corr", "Rank corr.", "{:.3f}"),
    ("spread_r", "Spread $r$", "{:.3f}"),
    ("spread_sign_hit_rate", "Sign hit", "{:.3f}"),
]

_FORECAST_TEX_LABEL = {
    "S4": "S4",
    "k=0.2": "$k=0.2$",
    "k=0.4": "$k=0.4$",
    "k=0.6": "$k=0.6$",
    "k=1.0": "$k=1.0$",
    "Previous day": "Previous day",
    "DA price": "DA price",
}


def _tex_cell(value: float, fmt: str) -> str:
    """Formatted cell; an em dash where the metric does not apply, proper math minus."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "--"
    s = fmt.format(value)
    return f"$-${s[1:]}" if s.startswith("-") else s


def _write_tex(table: pd.DataFrame, path: Path) -> str:
    caption = (
        r"Forecast diagnostics for the perturbed decision prices (scenario S4 and the "
        r"forecast-error sweeps), evaluated over the reporting window. RMSE and MAE are in "
        r"\unit{\EUR\per\MWh}; $r$ is the Pearson correlation with the realized price. The "
        r"skill score $1-\mathrm{MSE}/\mathrm{MSE}_0$ compares each forecast to the constant "
        r"window-mean forecast $\mathrm{MSE}_0$ (1 is perfect, 0 is no better than the mean, "
        r"negative is worse). The rank correlation is the within-day Spearman correlation "
        r"averaged over local calendar days; the spread columns (intraday only) give the "
        r"correlation and sign-hit rate of the predicted intraday-minus-day-ahead spread "
        r"given the realized day-ahead price. A dash marks a metric that does not apply. "
        r"The level $k=1$ matches its benchmark in RMSE only, not in the other metrics. "
        r"Computed from the input price series and the forecast-error configurations; no "
        r"simulation required."
    )
    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        r"\caption{" + caption + r"}",
        r"\label{tab:forecast-diagnostics}",
        r"\begin{tabular}{l" + "r" * len(_TEX_METRICS) + "}",
        r"\toprule",
        " & ".join(["Forecast"] + [h for _, h, _ in _TEX_METRICS]) + r" \\",
    ]
    for market, header in (("DA", "Day-ahead forecast"), ("ID", "Intraday forecast")):
        lines.append(r"\midrule")
        lines.append(r"\multicolumn{" + str(len(_TEX_METRICS) + 1) + r"}{l}{\emph{" + header + r"}} \\")
        for _, row in table[table["market"] == market].iterrows():
            label = _FORECAST_TEX_LABEL[row["forecast"]]
            cells = [_tex_cell(row[key], fmt) for key, _, fmt in _TEX_METRICS]
            lines.append(" & ".join([label] + cells) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    text = "\n".join(lines)
    path.write_text(text, encoding="utf-8")
    return text


def _stdout_table(table: pd.DataFrame) -> str:
    """Compact human-readable table (dash where a metric does not apply) for stdout."""
    show = table.copy()
    for key, _, _ in _TEX_METRICS:
        show[key] = show[key].map(lambda v: "--" if pd.isna(v) else f"{v:.3f}")
    header = ["Market", "Forecast", *[h for _, h, _ in _TEX_METRICS]]
    cols = ["market", "forecast", *[k for k, _, _ in _TEX_METRICS]]
    widths = [
        max(
            len(header[i]), *(len(str(show.iloc[r, show.columns.get_loc(cols[i])])) for r in range(len(show)))
        )
        for i in range(len(cols))
    ]
    out = ["  ".join(h.ljust(widths[i]) for i, h in enumerate(header))]
    for _, row in show.iterrows():
        out.append("  ".join(str(row[cols[i]]).ljust(widths[i]) for i in range(len(cols))))
    return "\n".join(out)


def main() -> int:
    # load_inputs reads the repo-relative price CSVs named in the settings; run from the
    # repository root so those paths resolve.
    os.chdir(REPO_ROOT)

    table, per_seed = build_rows()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / "forecast_diagnostics.csv"
    per_seed_path = OUT_DIR / "forecast_diagnostics_per_seed.csv"
    tex_path = OUT_DIR / "forecast_diagnostics.tex"
    table.to_csv(csv_path, index=False)
    per_seed.to_csv(per_seed_path, index=False)
    tex_text = _write_tex(table, tex_path)

    print(_stdout_table(table))
    print()
    print(tex_text)
    print(f"\nWrote {csv_path}")
    print(f"Wrote {per_seed_path}")
    print(f"Wrote {tex_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
