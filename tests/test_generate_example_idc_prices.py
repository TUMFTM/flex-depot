"""Golden-file test: the synthetic IDC-price generator reproduces the bundled CSV.

Guards the reproducibility of the synthetic intraday example series. If the
stochastic model in ``scripts/generate_example_idc_prices.py`` (or its seed)
ever drifts, this test fails instead of the mismatch going unnoticed.
"""

import importlib.util
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "generate_example_idc_prices.py"


def _load_generator():
    spec = importlib.util.spec_from_file_location("generate_example_idc_prices", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_generator_reproduces_bundled_series():
    generator = _load_generator()

    generated_text = generator.generate(seed=42).to_csv(index=False, lineterminator="\n")
    expected_text = generator.OUT_PATH.read_text().replace("\r\n", "\n")

    assert generated_text == expected_text, (
        f"{SCRIPT_PATH.name} no longer reproduces {generator.OUT_PATH.name} exactly. "
        "Regenerate with `python scripts/generate_example_idc_prices.py` "
        "or investigate the drift."
    )
