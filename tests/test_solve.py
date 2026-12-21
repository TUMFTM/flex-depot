"""The structured solver-termination exception."""

from flex_dep_opt.opt.solve import SolveNotAccepted


def test_solve_not_accepted_is_a_runtimeerror_with_fields():
    err = SolveNotAccepted("highs", "ok", "infeasible")

    # subclassing RuntimeError keeps existing broad handlers working
    assert isinstance(err, RuntimeError)
    assert err.solver_name == "highs"
    assert err.status == "ok"
    assert err.termination_condition == "infeasible"
    assert "infeasible" in str(err)
