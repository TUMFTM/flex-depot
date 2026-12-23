"""Tests for the supplementary forecast-diagnostics script.

Covers the metric definitions on small synthetic series (so the skill score and the
correlation behave as documented) and the size of the reporting window the script
evaluates. No simulation or price-file I/O beyond reading the settings is required.
"""

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "examples/illustrative_example/sensitivity/forecast_diagnostics.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("forecast_diagnostics", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


diag = _load_script()


@pytest.fixture
def local_index():
    """Eight 15-min intervals on a single local calendar day."""
    return pd.date_range("2026-02-01 00:00", periods=8, freq="15min", tz=diag.LOCAL_TZ)


def test_perfect_forecast(local_index):
    realized = np.array([10.0, 12.0, 9.0, 15.0, 11.0, 13.0, 8.0, 14.0])
    m = diag._metrics(realized.copy(), realized, local_index)
    assert m["rmse_eur_per_mwh"] == pytest.approx(0.0)
    assert m["mae_eur_per_mwh"] == pytest.approx(0.0)
    assert m["bias_eur_per_mwh"] == pytest.approx(0.0)
    assert m["pearson_r"] == pytest.approx(1.0)
    assert m["skill_score"] == pytest.approx(1.0)
    assert m["daily_rank_corr"] == pytest.approx(1.0)


def test_skill_zero_when_rmse_equals_std(local_index):
    """A forecast whose RMSE equals the population std of the realized series scores 0."""
    realized = np.array([10.0, 12.0, 9.0, 15.0, 11.0, 13.0, 8.0, 14.0])
    pop_std = float(np.std(realized))  # population standard deviation
    forecast = realized + pop_std  # constant offset -> RMSE == pop_std
    m = diag._metrics(forecast, realized, local_index)
    assert m["rmse_eur_per_mwh"] == pytest.approx(pop_std)
    assert m["skill_score"] == pytest.approx(0.0)
    assert m["pearson_r"] == pytest.approx(1.0)  # a constant offset does not change correlation


def test_spread_metrics_only_when_da_given(local_index):
    realized = np.array([10.0, 12.0, 9.0, 15.0, 11.0, 13.0, 8.0, 14.0])
    da = np.array([9.0, 11.0, 10.0, 14.0, 12.0, 12.0, 9.0, 13.0])
    without = diag._metrics(realized.copy(), realized, local_index)
    assert np.isnan(without["spread_r"]) and np.isnan(without["spread_sign_hit_rate"])
    with_da = diag._metrics(realized.copy(), realized, local_index, da_realized=da)
    # Perfect ID forecast reproduces the realized spread exactly.
    assert with_da["spread_r"] == pytest.approx(1.0)
    assert with_da["spread_sign_hit_rate"] == pytest.approx(1.0)


def test_reporting_window_has_2688_intervals():
    settings = diag.Settings.from_toml(diag.S4_TOML)
    report_start, end = diag._report_window(settings)
    step = pd.Timedelta(hours=float(settings.simulation.timestep_hours))
    n_intervals = (end - report_start) / step
    assert n_intervals == pytest.approx(2688.0)
    assert int(n_intervals) == 2688
