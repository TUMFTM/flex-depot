"""Golden-file + merge tests for the illustrative-example sensitivity configs.

Guards that the committed `examples/illustrative_example/sensitivity/configs/` stays
in sync with `make_configs.py` (so a changed grid or k->sigma ceiling can never
silently diverge from the committed batch), and that every generated override still
deep-merges onto the S3 base into a valid Settings object with the intended knob.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SENS_DIR = PROJECT_ROOT / "examples/illustrative_example/sensitivity"
SCRIPT_PATH = SENS_DIR / "make_configs.py"
CONFIGS_DIR = SENS_DIR / "configs"


def _load_generator():
    spec = importlib.util.spec_from_file_location("make_configs", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_generator_reproduces_committed_configs(tmp_path, monkeypatch):
    generator = _load_generator()
    monkeypatch.setattr(generator, "CONFIGS_DIR", tmp_path)

    names = generator.generate()

    committed = sorted(p.name for p in CONFIGS_DIR.glob("*.toml"))
    assert names == committed, (
        "generated config set differs from the committed configs/ directory. "
        "Regenerate with `python examples/illustrative_example/sensitivity/make_configs.py`."
    )
    for name in names:
        generated = (tmp_path / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        expected = (CONFIGS_DIR / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        assert generated == expected, (
            f"make_configs.py no longer reproduces {name} exactly. "
            "Regenerate the configs or investigate the drift."
        )


def test_default_is_s3_and_is_batch_base():
    from flex_dep_opt.config.settings import Settings

    s3 = Settings.from_toml(PROJECT_ROOT / "examples/illustrative_example/settings_s3.toml")
    default = Settings.from_toml(CONFIGS_DIR / "default.toml")
    # default.toml is S3 verbatim: same markets and perfect foresight.
    assert default.optimization.trading.fcr.enabled is s3.optimization.trading.fcr.enabled is True
    assert default.optimization.markets.dayahead.forecast_error.enabled is False
    assert default.optimization.markets.intraday.forecast_error.enabled is False


@pytest.mark.parametrize(
    "stem, check",
    [
        (
            "eta_090",
            lambda s: (
                s.optimization.depot.eta_grid2depot == 0.90 and s.optimization.depot.eta_depot2grid == 0.90
            ),
        ),
        (
            "ccyc_00",
            lambda s: s.optimization.flexibility.cycle_regularization.cost_eur_per_kwh_throughput == 0.0,
        ),
        (
            "kda_10_s1",
            lambda s: (
                s.optimization.markets.dayahead.forecast_error.enabled
                and s.optimization.markets.dayahead.forecast_error.sigma_eur_per_mwh > 0.0
                and s.optimization.markets.intraday.forecast_error.enabled is False
            ),
        ),
        (
            "kid_10_s1",
            lambda s: (
                s.optimization.markets.intraday.forecast_error.enabled
                and s.optimization.markets.intraday.forecast_error.sigma_eur_per_mwh > 0.0
                and s.optimization.markets.dayahead.forecast_error.enabled is False
            ),
        ),
    ],
)
def test_override_merges_onto_s3(stem, check):
    from flex_dep_opt.batch import _load_merged

    default_path = str(CONFIGS_DIR / "default.toml")
    settings = _load_merged(str(CONFIGS_DIR / f"{stem}.toml"), default_path)
    # the override keeps S3's markets (FCR on) and only moves its own knob
    assert settings.optimization.trading.fcr.enabled is True
    assert check(settings)
