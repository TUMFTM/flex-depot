"""Count the size of a built Pyomo model (variables and constraints).

Used by the per-step diagnostics of the rolling-horizon workflow to record how
large the optimization problem is at each MPC step. Only the components the
solver actually sees are counted: `active=True` skips deactivated constraints
(e.g. the hard terminal-energy equality that is active only at the last step).
"""

from __future__ import annotations

import pyomo.environ as pyo


def count_model_size(model: pyo.ConcreteModel) -> dict[str, int]:
    """
    Count active variables and constraints of a built Pyomo model.

    Returns
    -------
    dict
        ``n_variables`` (total), ``n_binary``, ``n_integer`` (non-binary
        integers), ``n_continuous`` and ``n_constraints``. The variable classes
        are mutually exclusive and sum to ``n_variables``.
    """
    n_variables = 0
    n_binary = 0
    n_integer = 0
    for var in model.component_data_objects(pyo.Var, active=True):
        n_variables += 1
        if var.is_binary():
            n_binary += 1
        elif var.is_integer():
            n_integer += 1

    n_constraints = sum(1 for _ in model.component_data_objects(pyo.Constraint, active=True))

    return {
        "n_variables": n_variables,
        "n_binary": n_binary,
        "n_integer": n_integer,
        "n_continuous": n_variables - n_binary - n_integer,
        "n_constraints": n_constraints,
    }
