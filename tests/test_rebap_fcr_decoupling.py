"""reBAP loading is decoupled from the PASS2 imbalance fallback switch.

The reBAP (imbalance) price series serve two independent purposes:

  * they settle the PASS2 imbalance fallback (gated on ``optimization.imbalance.enabled``), and
  * they value FCR activation energy in PASS1 (``obj_fcr_activation_cashflow``), which depends
    only on ``optimization.trading.fcr.enabled``.

``build_prices_from_settings`` therefore loads the reBAP series whenever *either* the fallback
or FCR is enabled, so disabling the fallback (``imbalance.enabled = false``) no longer silently
removes the FCR activation valuation. These tests guard that decoupling at the IO layer; the
model-level valuation itself (nonzero ``obj_fcr_activation_cashflow`` with ``allow_imbalance=False``)
is covered by ``tests/test_fcr.py``.
"""

from pathlib import Path

import pytest

from flex_dep_opt.config.settings import Settings
from flex_dep_opt.io.inputs import load_inputs
from flex_dep_opt.io.prices import build_prices_from_settings

REPO_ROOT = Path(__file__).parent.parent
S3_TOML = REPO_ROOT / "examples/illustrative_example/settings_s3.toml"
S1_TOML = REPO_ROOT / "examples/illustrative_example/settings_s1.toml"


def test_rebap_loaded_when_fcr_enabled_and_fallback_disabled(monkeypatch):
    """FCR on + PASS2 fallback off: reBAP series are still loaded, and the PASS2 gate stays off."""
    monkeypatch.chdir(REPO_ROOT)
    settings = Settings.from_toml(S3_TOML)
    settings.optimization.imbalance.enabled = False  # disable only the PASS2 fallback

    assert settings.optimization.trading.fcr.enabled is True
    prices = build_prices_from_settings(settings)

    # reBAP series present -> FCR activation can be valued at the reBAP in PASS1 ...
    assert "IMB_POS" in prices and "IMB_NEG" in prices
    # ... while the PASS2 fallback stays disabled (the two are decoupled).
    assert settings.optimization.imbalance.enabled is False


def test_load_inputs_exposes_rebap_with_fallback_disabled(monkeypatch):
    """The decoupling survives the full input-loading path (load_inputs)."""
    monkeypatch.chdir(REPO_ROOT)
    settings = Settings.from_toml(S3_TOML)
    settings.optimization.imbalance.enabled = False

    inputs = load_inputs(settings)

    assert inputs.imbalance_prices_pos is not None
    assert inputs.imbalance_prices_neg is not None
    assert inputs.imbalance_prices_pos.index.equals(inputs.index)


def test_rebap_not_loaded_when_fcr_and_fallback_both_disabled(monkeypatch):
    """Without FCR and without the fallback, the reBAP series are not loaded (unchanged behaviour)."""
    monkeypatch.chdir(REPO_ROOT)
    settings = Settings.from_toml(S1_TOML)  # DA only: FCR off
    settings.optimization.imbalance.enabled = False

    assert settings.optimization.trading.fcr.enabled is False
    prices = build_prices_from_settings(settings)

    assert "IMB_POS" not in prices and "IMB_NEG" not in prices


def test_rebap_loaded_when_fallback_enabled_without_fcr(monkeypatch):
    """The original path is preserved: fallback on loads the reBAP series even without FCR."""
    monkeypatch.chdir(REPO_ROOT)
    settings = Settings.from_toml(S1_TOML)  # FCR off, imbalance.enabled = true in the base config

    assert settings.optimization.imbalance.enabled is True
    prices = build_prices_from_settings(settings)

    assert "IMB_POS" in prices and "IMB_NEG" in prices


def test_warns_when_fcr_enabled_but_rebap_sources_missing(monkeypatch):
    """FCR on, fallback off, no reBAP sources configured: warn and skip (do not raise)."""
    monkeypatch.chdir(REPO_ROOT)
    settings = Settings.from_toml(S3_TOML)
    settings.optimization.imbalance.enabled = False
    settings.optimization.imbalance.source_pos = ""
    settings.optimization.imbalance.source_neg = ""

    with pytest.warns(UserWarning, match="FCR activation energy will not be valued"):
        prices = build_prices_from_settings(settings)

    assert "IMB_POS" not in prices and "IMB_NEG" not in prices
