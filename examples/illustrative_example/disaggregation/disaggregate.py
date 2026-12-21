"""Decompose an aggregate depot schedule back into individual-vehicle profiles.

The depot optimizer operates on a single aggregate virtual-battery (VB) band and
produces a net grid-power schedule ``p_net``. This module checks that the
schedule is physically realizable by the underlying fleet: it reconstructs, for
a chosen simulation window, a feasible per-vehicle charge/discharge dispatch
whose sum tracks the aggregate ``p_net`` while every vehicle stays within its own
power rating, battery capacity, connection window, and departure energy target.

Feasibility is posed exactly as the disaggregation-verification problem of Park
et al. (Sec. 3.2): minimise, over feasible per-vehicle schedules, the absolute
tracking deviation ``delta`` between the aggregate reference and the summed
individual deliveries. A near-zero ``delta`` at every step certifies that the
aggregate schedule disaggregates; the per-vehicle state of charge (SoC) and power
trajectories are a concrete feasible realization.

The aggregate VB energy coordinate is cumulative net throughput, not physical
stored energy, so it is not anchored here. The physical quantity is the per-
vehicle SoC, which this routine reconstructs from each vehicle's known arrival
energy and departure target (identical to how the bands were built). Vehicles
already connected at the window start take a free (bounded) initial SoC, matching
the method's start-from-index-k disaggregation.

The energy/power convention mirrors ``flex_dep_opt.opt.model`` exactly:
``p_net = p_ch - p_dis`` (import-positive) and
``E[t+1] = E[t] + eta_c * p_ch * dt - (1 / eta_d) * p_dis * dt``.

Method reference:
    Park et al., "Scalable EV Flexibility Aggregation with Guaranteed
    Disaggregation via Fast Projection onto Reachable Sets: Application to Real
    Truck Fleet Data" (methods paper, under review).

Usage::

    python examples/illustrative_example/disaggregation/disaggregate.py
    python .../disaggregate.py --run-dir results/illustrative_example/detail_4day
    python .../disaggregate.py --run-dir results/illustrative_example/s3 \
        --start 2026-02-12 --end 2026-02-16

Passing --start/--end cuts a window (end-exclusive, local time) out of a longer
run, e.g. to verify a four-day excerpt of the one-month S3 run. The per-vehicle
sessions span the whole band axis and are clipped to the selected window.
"""

from __future__ import annotations

import sys
import tomllib
from argparse import ArgumentParser
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import pyomo.environ as pyo
import vehicle_sessions as vs

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DEFAULT_RUN_DIR = PROJECT_ROOT / "results" / "illustrative_example" / "detail_4day"
DEFAULT_SETTINGS = PROJECT_ROOT / "src" / "flex_dep_opt" / "config" / "settings_quickstart.toml"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "results" / "illustrative_example" / "disaggregation"

# Default charge/discharge efficiencies and timestep if the settings file lacks
# them; the depot values in the bundled configs are 0.98 / 0.98 at 15 min.
FALLBACK_ETA = 0.98
FALLBACK_TIMESTEP_HOURS = 0.25

# Tiny throughput penalty (EUR-free, per kWh) added to the deviation objective so
# the solver prefers the minimal-action disaggregation and does not return
# spurious simultaneous charge/discharge on the same vehicle. Kept far below the
# per-kW deviation weight so it never trades tracking accuracy for lower
# throughput.
THROUGHPUT_WEIGHT = 1e-3

# FCR activation is considered "active" at a step when the droop power exceeds
# this magnitude (kW); below it the step counts as normal operation.
FCR_ACTIVE_TOLERANCE_KW = 1e-3

GRID_FREQUENCY = "15min"


# --------------------------------------------------------------------------- #
# Depot parameters (efficiencies, timestep) from the run's settings
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class DepotParameters:
    eta_charge: float
    eta_discharge: float
    timestep_hours: float


def load_depot_parameters(settings_path: Path) -> DepotParameters:
    """Read charge/discharge efficiencies and timestep from a settings TOML."""
    if not settings_path.exists():
        return DepotParameters(FALLBACK_ETA, FALLBACK_ETA, FALLBACK_TIMESTEP_HOURS)
    with settings_path.open("rb") as handle:
        settings = tomllib.load(handle)
    depot = settings.get("optimization", {}).get("depot", {})
    simulation = settings.get("simulation", {})
    return DepotParameters(
        eta_charge=float(depot.get("eta_grid2depot", FALLBACK_ETA)),
        eta_discharge=float(depot.get("eta_depot2grid", FALLBACK_ETA)),
        timestep_hours=float(simulation.get("timestep_hours", FALLBACK_TIMESTEP_HOURS)),
    )


# --------------------------------------------------------------------------- #
# Aggregate reference schedule (depot dispatch over the window)
# --------------------------------------------------------------------------- #


def load_dispatch_window(run_dir: Path) -> pd.DataFrame:
    """Load the depot dispatch and label each step's operating regime.

    Regimes (priority order): ``fallback`` when the imbalance/reBAP fallback was
    used, ``fcr`` when FCR droop is active, otherwise ``normal``.
    """
    dispatch = pd.read_csv(run_dir / "dispatch.csv")
    dispatch["time"] = pd.to_datetime(dispatch["time"], utc=True)
    dispatch = dispatch.sort_values("time").reset_index(drop=True)

    used_rebap = dispatch.get("used_rebap", pd.Series(False, index=dispatch.index)).fillna(False).astype(bool)
    fcr_active = dispatch["p_droop_kw"].abs() > FCR_ACTIVE_TOLERANCE_KW
    regime = pd.Series("normal", index=dispatch.index)
    regime[fcr_active] = "fcr"
    regime[used_rebap] = "fallback"
    dispatch["regime"] = regime
    return dispatch


LOCAL_TZ = "Europe/Berlin"


def slice_dispatch_window(dispatch: pd.DataFrame, start: str | None, end: str | None) -> pd.DataFrame:
    """Cut [start, end) out of the dispatch (end-exclusive, local time on the UTC index)."""
    if start is not None:
        start_ts = pd.Timestamp(start, tz=LOCAL_TZ).tz_convert("UTC")
        dispatch = dispatch[dispatch["time"] >= start_ts]
    if end is not None:
        end_ts = pd.Timestamp(end, tz=LOCAL_TZ).tz_convert("UTC")
        dispatch = dispatch[dispatch["time"] < end_ts]
    dispatch = dispatch.reset_index(drop=True)
    if dispatch.empty:
        raise SystemExit(f"ERROR: no dispatch steps in window [start={start}, end={end})")
    return dispatch


# --------------------------------------------------------------------------- #
# Per-vehicle session windows mapped onto the dispatch grid
# --------------------------------------------------------------------------- #


@dataclass
class WindowSession:
    """A vehicle session clipped to the dispatch window and its grid steps."""

    vehicle_id: int
    session_index: int
    capacity_kwh: float
    charge_power_max_kw: float
    discharge_power_max_kw: float
    arrival_energy_kwh: float
    departure_target_energy_kwh: float
    steps: list[int]  # global dispatch-step indices where the vehicle is connected
    arrival_in_window: bool  # SoC at the first step is pinned to arrival energy
    departure_in_window: bool  # departure target enforced at the last step
    step_to_local: dict[int, int] = field(default_factory=dict)


def build_window_sessions(sessions: pd.DataFrame, times: pd.DatetimeIndex) -> list[WindowSession]:
    """Clip each session to the dispatch window and record its connected steps.

    A vehicle is connected over ``[ceil(arrival), floor(departure))`` on the grid
    (the same alignment used to build the bands). Timestamps are compared on the
    shared 15-min grid, so a boolean mask over ``times`` identifies the steps.
    """
    window_start = times[0]
    window_end_exclusive = times[-1] + pd.Timedelta(GRID_FREQUENCY)
    time_index = {ts: i for i, ts in enumerate(times)}

    window_sessions: list[WindowSession] = []
    per_vehicle_counter: dict[int, int] = {}
    for row in sessions.itertuples(index=False):
        arrival_aligned = pd.Timestamp(row.arrival_time).ceil(GRID_FREQUENCY)
        departure_aligned = pd.Timestamp(row.departure_time).floor(GRID_FREQUENCY)
        if departure_aligned <= arrival_aligned:
            continue
        connected = times[(times >= arrival_aligned) & (times < departure_aligned)]
        if len(connected) == 0:
            continue

        steps = [time_index[ts] for ts in connected]
        session_index = per_vehicle_counter.get(int(row.vehicle_id), 0)
        per_vehicle_counter[int(row.vehicle_id)] = session_index + 1
        window_sessions.append(
            WindowSession(
                vehicle_id=int(row.vehicle_id),
                session_index=session_index,
                capacity_kwh=float(row.capacity_kwh),
                charge_power_max_kw=float(row.charge_power_max_kw),
                discharge_power_max_kw=float(row.discharge_power_max_kw),
                arrival_energy_kwh=float(row.arrival_energy_kwh),
                departure_target_energy_kwh=float(row.departure_target_energy_kwh),
                steps=steps,
                arrival_in_window=bool(arrival_aligned >= window_start),
                departure_in_window=bool(departure_aligned <= window_end_exclusive),
                step_to_local={global_step: local for local, global_step in enumerate(steps)},
            )
        )
    return window_sessions


# --------------------------------------------------------------------------- #
# Disaggregation model (Park et al., Sec. 3.2)
# --------------------------------------------------------------------------- #


def build_model(
    window_sessions: list[WindowSession],
    p_ref_kw: list[float],
    depot: DepotParameters,
    throughput_weight: float = THROUGHPUT_WEIGHT,
) -> pyo.ConcreteModel:
    """Build the per-vehicle tracking LP for one dispatch window."""
    n_steps = len(p_ref_kw)
    dt = depot.timestep_hours

    m = pyo.ConcreteModel()
    m.S = pyo.Set(initialize=range(len(window_sessions)))
    m.T = pyo.Set(initialize=range(n_steps))

    # Per-session (charge/discharge over connected steps; energy on step bounds).
    power_index = [(s, k) for s, sess in enumerate(window_sessions) for k in range(len(sess.steps))]
    energy_index = [(s, k) for s, sess in enumerate(window_sessions) for k in range(len(sess.steps) + 1)]
    m.CK = pyo.Set(dimen=2, initialize=power_index)
    m.EK = pyo.Set(dimen=2, initialize=energy_index)

    m.c = pyo.Var(m.CK, within=pyo.NonNegativeReals)
    m.d = pyo.Var(m.CK, within=pyo.NonNegativeReals)
    m.E = pyo.Var(m.EK, within=pyo.NonNegativeReals)
    m.delta = pyo.Var(m.T, within=pyo.NonNegativeReals)

    # Power ratings and capacity bounds.
    for s, sess in enumerate(window_sessions):
        for k in range(len(sess.steps)):
            m.c[s, k].setub(sess.charge_power_max_kw)
            m.d[s, k].setub(sess.discharge_power_max_kw)
        for k in range(len(sess.steps) + 1):
            m.E[s, k].setub(sess.capacity_kwh)

    # Battery energy dynamics (grid-side power, battery-side energy).
    def _energy_balance(mdl, s, k):
        sess = window_sessions[s]
        if k >= len(sess.steps):
            return pyo.Constraint.Skip
        return (
            mdl.E[s, k + 1]
            == mdl.E[s, k]
            + depot.eta_charge * mdl.c[s, k] * dt
            - (1.0 / depot.eta_discharge) * mdl.d[s, k] * dt
        )

    m.energy_balance = pyo.Constraint(m.EK, rule=_energy_balance)

    # Initial SoC: pinned to arrival energy if the vehicle arrives inside the
    # window; otherwise free within [0, capacity] (start-from-index-k).
    def _initial_soc(mdl, s):
        sess = window_sessions[s]
        if sess.arrival_in_window:
            return mdl.E[s, 0] == sess.arrival_energy_kwh
        return pyo.Constraint.Skip

    m.initial_soc = pyo.Constraint(m.S, rule=_initial_soc)

    # Departure energy target, only if the departure falls inside the window.
    def _departure_target(mdl, s):
        sess = window_sessions[s]
        if sess.departure_in_window:
            return mdl.E[s, len(sess.steps)] >= sess.departure_target_energy_kwh
        return pyo.Constraint.Skip

    m.departure_target = pyo.Constraint(m.S, rule=_departure_target)

    # Map each dispatch step to the sessions connected at that step.
    step_members: dict[int, list[tuple[int, int]]] = {t: [] for t in range(n_steps)}
    for s, sess in enumerate(window_sessions):
        for global_step, local in sess.step_to_local.items():
            step_members[global_step].append((s, local))

    def _net_at(mdl, t):
        return pyo.quicksum(mdl.c[s, k] - mdl.d[s, k] for s, k in step_members[t])

    m.track_pos = pyo.Constraint(m.T, rule=lambda mdl, t: mdl.delta[t] >= _net_at(mdl, t) - p_ref_kw[t])
    m.track_neg = pyo.Constraint(m.T, rule=lambda mdl, t: mdl.delta[t] >= p_ref_kw[t] - _net_at(mdl, t))

    tracking = pyo.quicksum(m.delta[t] for t in m.T)
    throughput = pyo.quicksum((m.c[s, k] + m.d[s, k]) * dt for s, k in m.CK)
    m.obj = pyo.Objective(expr=tracking + throughput_weight * throughput, sense=pyo.minimize)
    return m


def solve_model(model: pyo.ConcreteModel, solver_name: str = "appsi_highs") -> None:
    """Solve the disaggregation LP, raising on a non-optimal termination."""
    solver = pyo.SolverFactory(solver_name)
    if not solver.available(exception_flag=False):
        raise RuntimeError(f"Solver {solver_name!r} is not available (install highspy).")
    result = solver.solve(model)
    status = result.solver.termination_condition
    if status not in (pyo.TerminationCondition.optimal, pyo.TerminationCondition.feasible):
        raise RuntimeError(f"Disaggregation LP did not solve to optimality: {status}")


# --------------------------------------------------------------------------- #
# Result extraction
# --------------------------------------------------------------------------- #


def extract_results(
    model: pyo.ConcreteModel,
    window_sessions: list[WindowSession],
    dispatch: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (per_vehicle, tracking) frames from a solved model."""
    times = dispatch["time"].to_numpy()

    per_vehicle_rows = []
    for s, sess in enumerate(window_sessions):
        for k, global_step in enumerate(sess.steps):
            charge = pyo.value(model.c[s, k])
            discharge = pyo.value(model.d[s, k])
            energy = pyo.value(model.E[s, k])
            per_vehicle_rows.append(
                {
                    "time": times[global_step],
                    "vehicle_id": sess.vehicle_id,
                    "session_index": sess.session_index,
                    "c_kw": charge,
                    "d_kw": discharge,
                    "p_net_kw": charge - discharge,
                    "E_kWh": energy,
                    "soc": energy / sess.capacity_kwh,
                }
            )
    per_vehicle = pd.DataFrame(per_vehicle_rows)

    sum_net = (
        per_vehicle.groupby("time")["p_net_kw"].sum() if not per_vehicle.empty else pd.Series(dtype=float)
    )
    n_active = (
        per_vehicle.groupby("time")["vehicle_id"].nunique() if not per_vehicle.empty else pd.Series(dtype=int)
    )
    tracking = dispatch[["time", "p_net_kw", "x_fcr_kw", "p_droop_kw", "regime"]].copy()
    tracking = tracking.rename(columns={"p_net_kw": "p_net_ref_kw"})
    tracking["p_disagg_kw"] = tracking["time"].map(sum_net).fillna(0.0)
    tracking["delta_kw"] = (tracking["p_disagg_kw"] - tracking["p_net_ref_kw"]).abs()
    tracking["n_active_vehicles"] = tracking["time"].map(n_active).fillna(0).astype(int)
    return per_vehicle, tracking


def summarize(tracking: pd.DataFrame, per_vehicle: pd.DataFrame, depot: DepotParameters) -> pd.DataFrame:
    """Build the per-regime tracking-deviation summary table."""
    dt = depot.timestep_hours
    rows = []
    for regime in ["normal", "fcr", "fallback", "all"]:
        subset = tracking if regime == "all" else tracking[tracking["regime"] == regime]
        if subset.empty:
            rows.append({"regime": regime, "n_steps": 0})
            continue
        rows.append(
            {
                "regime": regime,
                "n_steps": int(len(subset)),
                "delta_max_kw": float(subset["delta_kw"].max()),
                "delta_mean_kw": float(subset["delta_kw"].mean()),
                "delta_energy_kwh": float((subset["delta_kw"] * dt).sum()),
            }
        )
    summary = pd.DataFrame(rows)

    # Simultaneous charge/discharge check (should be ~0 for a clean disaggregation).
    if not per_vehicle.empty:
        both = (per_vehicle["c_kw"] * per_vehicle["d_kw"]).abs().max()
        summary.attrs["max_simultaneous_charge_discharge_kw2"] = float(both)
    return summary


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #


def run(
    run_dir: Path = DEFAULT_RUN_DIR,
    settings_path: Path = DEFAULT_SETTINGS,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    case: str = "bidi",
    start: str | None = None,
    end: str | None = None,
) -> pd.DataFrame:
    """End-to-end disaggregation for one simulation run; writes result CSVs."""
    depot = load_depot_parameters(settings_path)
    dispatch = slice_dispatch_window(load_dispatch_window(run_dir), start, end)
    times = pd.DatetimeIndex(dispatch["time"])

    sessions = vs.load_fleet3_sessions(case)
    vs.verify_against_band(sessions, case)
    window_sessions = build_window_sessions(sessions, times)

    model = build_model(window_sessions, dispatch["p_net_kw"].tolist(), depot)
    solve_model(model)
    per_vehicle, tracking = extract_results(model, window_sessions, dispatch)
    summary = summarize(tracking, per_vehicle, depot)

    output_dir.mkdir(parents=True, exist_ok=True)
    per_vehicle.to_csv(output_dir / "per_vehicle_dispatch.csv", index=False)
    tracking.to_csv(output_dir / "tracking.csv", index=False)
    summary.to_csv(output_dir / "disagg_stats.csv", index=False)

    print(f"window: {times[0]} -> {times[-1]}  ({len(times)} steps)")
    print(f"vehicles connected in window: {per_vehicle['vehicle_id'].nunique()}")
    print(summary.to_string(index=False))
    both = summary.attrs.get("max_simultaneous_charge_discharge_kw2", 0.0)
    print(f"max simultaneous charge*discharge: {both:.3g} kW^2 (expect ~0)")
    print(f"outputs -> {output_dir}")
    return summary


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--case", choices=sorted(vs.vb.CASES), default="bidi")
    parser.add_argument(
        "--start", default=None, help="Window start (local time, inclusive), e.g. 2026-02-12."
    )
    parser.add_argument("--end", default=None, help="Window end (local time, exclusive), e.g. 2026-02-16.")
    args = parser.parse_args()
    run(args.run_dir, args.settings, args.output_dir, args.case, args.start, args.end)
    return 0


if __name__ == "__main__":
    sys.exit(main())
