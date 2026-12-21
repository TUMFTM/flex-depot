"""Per-step timing and model-size diagnostics of the MPC workflow."""

from pathlib import Path

import pandas as pd
import pytest

from flex_dep_opt.config.settings import Settings
from flex_dep_opt.io.inputs import load_inputs
from flex_dep_opt.opt.solve import SolveNotAccepted
from flex_dep_opt.workflows import mpc_workflow
from flex_dep_opt.workflows.mpc_workflow import simulate

REPO_ROOT = Path(__file__).parent.parent
EXAMPLE_TOML = REPO_ROOT / "src/flex_dep_opt/config/settings_quickstart.toml"

_TIME_COLUMNS = (
    "t_build_s",
    "t_solve_pass1_s",
    "t_solve_pass2_s",
    "t_other_s",
    "t_step_total_s",
)


@pytest.fixture
def settings(monkeypatch) -> Settings:
    monkeypatch.chdir(REPO_ROOT)
    settings = Settings.from_toml(EXAMPLE_TOML)
    settings.simulation.end = settings.simulation.start + pd.Timedelta(hours=2)
    settings.simulation.warmup_hours = 0.0
    return settings


def test_diagnostics_have_one_row_per_step_with_valid_times(settings):
    inputs = load_inputs(settings)
    result = simulate(settings, inputs, progress=False)
    diag = result.step_diagnostics

    assert len(diag) == len(inputs.index)
    for col in (
        "step",
        "timestamp",
        "is_warmup",
        "window_length_steps",
        "pass2_invoked",
        "pass1_termination",
        "t_solver_reported_s",
        "n_variables",
        "n_constraints",
        *_TIME_COLUMNS,
    ):
        assert col in diag.columns, col

    # Times are non-negative and the parts never exceed the step total.
    for col in _TIME_COLUMNS:
        assert (diag[col] >= 0).all(), col
    parts = diag["t_build_s"] + diag["t_solve_pass1_s"] + diag["t_solve_pass2_s"] + diag["t_other_s"]
    assert (parts <= diag["t_step_total_s"] + 1e-9).all()
    # t_other is the residual, so the parts reconstruct the total exactly.
    assert parts.sub(diag["t_step_total_s"]).abs().max() < 1e-9


def test_model_size_is_counted_and_metadata_written(settings):
    result = simulate(settings, load_inputs(settings), progress=False)
    diag = result.step_diagnostics

    assert (diag["n_variables"] > 0).all()
    assert (diag["n_constraints"] > 0).all()
    assert (diag["n_continuous"] == diag["n_variables"] - diag["n_binary"] - diag["n_integer"]).all()

    assert result.metadata is not None
    assert "environment" in result.metadata
    assert result.metadata["environment"]["solver"] == settings.simulation.solver
    assert result.metadata["n_steps"] == len(diag)


def test_pass1_termination_is_optimal_without_fallback(settings):
    result = simulate(settings, load_inputs(settings), progress=False)

    # the short quick-start slice never triggers the fallback
    assert (result.step_diagnostics["pass1_termination"] == "optimal").all()
    assert "pass1_termination" in result.dispatch.columns
    assert (result.dispatch["pass1_termination"] == "optimal").all()


def test_pass1_termination_records_the_condition_on_fallback(settings, monkeypatch):
    # Reject the third step's strict first pass; imbalance stays enabled so the
    # step recovers through PASS2 and the recorded condition must be preserved.
    inputs = load_inputs(settings)
    real_solve = mpc_workflow.solve_model
    calls = {"n": 0}

    def reject_third_pass1(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 3:  # pass-1 solve of the third step
            raise SolveNotAccepted("highs", "ok", "infeasible")
        return real_solve(*args, **kwargs)

    monkeypatch.setattr(mpc_workflow, "solve_model", reject_third_pass1)
    result = simulate(settings, inputs, progress=False)

    diag = result.step_diagnostics
    assert diag.iloc[2]["pass1_termination"] == "infeasible"
    assert bool(diag.iloc[2]["pass2_invoked"]) is True
    assert bool(result.dispatch.iloc[2]["used_rebap"]) is True
    # every other step solved cleanly on the first pass
    others = diag.index != 2
    assert (diag.loc[others, "pass1_termination"] == "optimal").all()


def test_diagnostics_can_be_disabled(settings):
    settings.simulation.step_diagnostics = False
    result = simulate(settings, load_inputs(settings), progress=False)

    assert result.step_diagnostics.empty
    assert result.metadata is None


def test_model_size_counting_can_be_disabled(settings):
    settings.simulation.step_diagnostics_model_size = False
    result = simulate(settings, load_inputs(settings), progress=False)
    diag = result.step_diagnostics

    # Timing still recorded, but the model-size columns are empty.
    assert not diag.empty
    assert diag["n_variables"].isna().all()
    assert (diag["t_step_total_s"] >= 0).all()
