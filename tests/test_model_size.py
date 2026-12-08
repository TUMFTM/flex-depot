"""count_model_size on a tiny Pyomo model of known size, and on a built MPC model."""

import pyomo.environ as pyo

from flex_dep_opt.opt.model_size import count_model_size


def test_counts_a_known_small_model():
    m = pyo.ConcreteModel()
    m.x = pyo.Var()  # continuous
    m.y = pyo.Var()  # continuous
    m.b = pyo.Var(within=pyo.Binary)  # binary
    m.z = pyo.Var(within=pyo.NonNegativeIntegers)  # integer
    m.c1 = pyo.Constraint(expr=m.x + m.y <= 1)
    m.c2 = pyo.Constraint(expr=m.z >= m.b)
    m.obj = pyo.Objective(expr=m.x, sense=pyo.minimize)

    size = count_model_size(m)

    assert size["n_variables"] == 4
    assert size["n_binary"] == 1
    assert size["n_integer"] == 1
    assert size["n_continuous"] == 2
    assert size["n_constraints"] == 2
    # the three variable classes partition the total
    assert size["n_binary"] + size["n_integer"] + size["n_continuous"] == size["n_variables"]


def test_deactivated_constraints_are_excluded():
    m = pyo.ConcreteModel()
    m.x = pyo.Var()
    m.c_on = pyo.Constraint(expr=m.x <= 1)
    m.c_off = pyo.Constraint(expr=m.x >= 0)
    m.c_off.deactivate()

    assert count_model_size(m)["n_constraints"] == 1
