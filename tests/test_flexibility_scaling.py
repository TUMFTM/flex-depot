"""Flexibility-scaling and gate-closure helpers of the computational-requirements analysis."""

import sys
from pathlib import Path

import pandas as pd

from flex_dep_opt.config.settings import Settings

REPO_ROOT = Path(__file__).parent.parent
CR_DIR = REPO_ROOT / "examples/illustrative_example/computational_requirements"
sys.path.insert(0, str(CR_DIR))

from _common import (  # noqa: E402 - path inserted above
    apply_flexibility_scale,
    min_horizon_hours,
    scale_flexibility_bands,
)

QUICKSTART_TOML = REPO_ROOT / "src/flex_dep_opt/config/settings_quickstart.toml"
BANDS_CSV = REPO_ROOT / "data/example/flexibility/vb_bounds_example.csv"


def test_scale_flexibility_bands_multiplies_bands_by_k():
    original = pd.read_csv(BANDS_CSV)
    k = 5
    scaled = scale_flexibility_bands(original, k)

    for col in (
        "Power_lower_kW",
        "Power_upper_kW",
        "Capacity_lower_kWh",
        "Capacity_upper_kWh",
        "Ref_driving_energy_kWh",
    ):
        pd.testing.assert_series_equal(scaled[col], original[col] * k, check_names=False)
    # the time column is untouched
    pd.testing.assert_series_equal(scaled["time"], original["time"])


def test_apply_flexibility_scale_scales_grid_limit_and_reference_peak():
    settings = Settings.from_toml(QUICKSTART_TOML)
    orig_grid = settings.optimization.depot.grid_connection_limit
    orig_peak = settings.optimization.net_tariff.reference_peak_kw
    k = 10

    apply_flexibility_scale(settings, k, "data/example/flexibility/vb_bounds_k10.csv")

    assert settings.optimization.depot.grid_connection_limit == orig_grid * k
    assert settings.optimization.net_tariff.reference_peak_kw == orig_peak * k
    assert settings.optimization.flexibility.bounds_file.endswith("vb_bounds_k10.csv")


def test_min_horizon_from_gate_closures():
    # Quick-start is S3-like: FCR gate 08:00 D-1 -> 40 h is binding (DA 12:00 -> 36 h).
    s3 = Settings.from_toml(QUICKSTART_TOML)
    assert min_horizon_hours(s3) == 40.0

    # Without FCR the day-ahead gate (12:00 D-1) governs: 36 h.
    s3.optimization.trading.fcr.enabled = False
    assert min_horizon_hours(s3) == 36.0
