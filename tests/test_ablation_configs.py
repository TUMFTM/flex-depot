"""Golden-file + validity tests for the illustrative-example ablation configs.

Guards that the committed `examples/illustrative_example/ablation/configs/` (and its
`smoke/` variants) stay in sync with `make_configs.py` (so a changed run set or a drifted
base TOML can never silently diverge from the committed configs), and that every generated
config is a valid Settings object differing from its base only in the intended keys.
"""

import importlib.util
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ABL_DIR = PROJECT_ROOT / "examples/illustrative_example/ablation"
SCRIPT_PATH = ABL_DIR / "make_configs.py"
CONFIGS_DIR = ABL_DIR / "configs"


def _load_generator():
    spec = importlib.util.spec_from_file_location("ablation_make_configs", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _committed_names() -> list[str]:
    full = sorted(p.name for p in CONFIGS_DIR.glob("*.toml"))
    smoke = sorted(f"smoke/{p.name}" for p in (CONFIGS_DIR / "smoke").glob("*.toml"))
    return sorted(full + smoke)


def test_generator_reproduces_committed_configs(tmp_path, monkeypatch):
    generator = _load_generator()
    monkeypatch.setattr(generator, "CONFIGS_DIR", tmp_path)
    monkeypatch.setattr(generator, "SMOKE_DIR", tmp_path / "smoke")

    names = generator.generate()

    assert names == _committed_names(), (
        "generated config set differs from the committed configs/ directory. "
        "Regenerate with `python examples/illustrative_example/ablation/make_configs.py`."
    )
    for name in names:
        generated = (tmp_path / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        expected = (CONFIGS_DIR / name).read_text(encoding="utf-8").replace("\r\n", "\n")
        assert generated == expected, (
            f"make_configs.py no longer reproduces {name} exactly. "
            "Regenerate the configs or investigate the drift."
        )


@pytest.mark.parametrize("variant", ["", "smoke/"])
def test_every_config_validates(variant):
    from flex_dep_opt.config.settings import Settings

    for run_id in ("ref_s1", "ref_s2", "ref_s3", "s2_no_gate_closure", "s3_no_fallback"):
        Settings.from_toml(CONFIGS_DIR / f"{variant}{run_id}.toml")


def test_reference_runs_match_their_base_except_name():
    from flex_dep_opt.config.settings import Settings

    for run_id, base in (
        ("ref_s1", "settings_s1.toml"),
        ("ref_s2", "settings_s2.toml"),
        ("ref_s3", "settings_s3.toml"),
    ):
        base_s = Settings.from_toml(ABL_DIR.parent / base)
        ref_s = Settings.from_toml(CONFIGS_DIR / f"{run_id}.toml")
        assert ref_s.simulation.name != base_s.simulation.name
        # every optimization knob is identical to the base reference
        assert ref_s.optimization.model_dump() == base_s.optimization.model_dump()


def test_s2_no_gate_closure_switches_trading_mode_only():
    from flex_dep_opt.config.settings import Settings

    base = Settings.from_toml(ABL_DIR.parent / "settings_s2.toml")
    run = Settings.from_toml(CONFIGS_DIR / "s2_no_gate_closure.toml")
    assert base.optimization.trading.mode == "realistic"
    assert run.optimization.trading.mode == "none"
    assert run.optimization.trading.fcr.enabled is False  # S2 has no FCR -> "none" is valid
    assert run.optimization.imbalance.enabled is True  # fallback untouched


def test_s3_no_fallback_disables_fallback_but_keeps_fcr():
    from flex_dep_opt.config.settings import Settings

    base = Settings.from_toml(ABL_DIR.parent / "settings_s3.toml")
    run = Settings.from_toml(CONFIGS_DIR / "s3_no_fallback.toml")
    assert base.optimization.imbalance.enabled is True
    assert run.optimization.imbalance.enabled is False  # PASS2 fallback off
    assert run.optimization.trading.fcr.enabled is True  # FCR stays on
    assert run.optimization.trading.mode == "realistic"  # gate closures untouched
    # reBAP sources stay configured so FCR activation is still valued at the reBAP
    assert run.optimization.imbalance.source_pos
    assert run.optimization.imbalance.source_neg
