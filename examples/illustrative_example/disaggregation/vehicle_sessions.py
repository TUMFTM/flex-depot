"""Reconstruct per-vehicle depot sessions on the flexibility-band time axis.

The bundled virtual-battery (VB) flexibility bands under
``data/example/flexibility/`` aggregate a twelve-vehicle heavy-duty truck fleet
(``fleet_test_id = 3``) into a single depot-level band. Checking that an
aggregate depot schedule can be decomposed back into feasible individual-vehicle
charge/discharge profiles requires the very same per-vehicle sessions that
produced those bands, expressed on the band's (shifted) time axis.

This module rebuilds exactly that. It reuses the session construction of
``scripts/generate_example_vb_bounds.py`` and applies the identical
weekday-preserving time-axis shift, so the returned sessions line up
step-for-step with ``vb_bounds_example.csv`` and with the simulation dispatch
output. A built-in consistency check reconstructs the aggregate power band from
the individual sessions and asserts that it reproduces the bundled band exactly;
if it does, the session reconstruction is provably aligned.

The module is self-contained (pandas + numpy) and, like the band generator it
builds on, deliberately lives outside the ``flex_dep_opt`` package.

Method reference:
    Park et al., "Scalable EV Flexibility Aggregation with Guaranteed
    Disaggregation via Fast Projection onto Reachable Sets: Application to Real
    Truck Fleet Data" (methods paper, under review, preprint available).

Usage::

    python examples/illustrative_example/disaggregation/vehicle_sessions.py
    python .../vehicle_sessions.py --case uni     # charge-only fleet
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

# --------------------------------------------------------------------------- #
# Reuse the band generator's session construction (single source of truth)
# --------------------------------------------------------------------------- #

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import generate_example_vb_bounds as vb  # noqa: E402

# Output column names (band time axis, UTC tz-aware timestamps).
VEHICLE_ID = "vehicle_id"
ARRIVAL_TIME = "arrival_time"
DEPARTURE_TIME = "departure_time"
ARRIVAL_ENERGY_KWH = "arrival_energy_kwh"
MIN_DEPARTURE_ENERGY_KWH = "min_departure_energy_kwh"
DEPARTURE_TARGET_ENERGY_KWH = "departure_target_energy_kwh"
MIN_ENERGY_KWH = "min_energy_kwh"
MAX_ENERGY_KWH = "max_energy_kwh"
CAPACITY_KWH = "capacity_kwh"
CHARGE_POWER_MAX_KW = "charge_power_max_kw"
DISCHARGE_POWER_MAX_KW = "discharge_power_max_kw"

SESSION_COLUMNS = [
    VEHICLE_ID,
    ARRIVAL_TIME,
    DEPARTURE_TIME,
    ARRIVAL_ENERGY_KWH,
    MIN_DEPARTURE_ENERGY_KWH,
    DEPARTURE_TARGET_ENERGY_KWH,
    MIN_ENERGY_KWH,
    MAX_ENERGY_KWH,
    CAPACITY_KWH,
    CHARGE_POWER_MAX_KW,
    DISCHARGE_POWER_MAX_KW,
]

# Grid alignment used when the bands were built (mirrors the generator):
# a vehicle contributes power over [ceil(arrival), floor(departure)).
ARRIVAL_ALIGNMENT = "ceil"
DEPARTURE_ALIGNMENT = "floor"

# The reconstructed power band must match the bundled file to the last bit.
POWER_BAND_MATCH_TOLERANCE_KW = 1e-9


@dataclass(frozen=True)
class VehicleSession:
    """One depot connection window of a single vehicle on the band time axis."""

    vehicle_id: int
    arrival_time: pd.Timestamp
    departure_time: pd.Timestamp
    arrival_energy_kwh: float
    min_departure_energy_kwh: float
    departure_target_energy_kwh: float
    min_energy_kwh: float
    max_energy_kwh: float
    capacity_kwh: float
    charge_power_max_kw: float
    discharge_power_max_kw: float


# --------------------------------------------------------------------------- #
# Time-axis shift (identical to the band generator's _shift_flexband_start_date)
# --------------------------------------------------------------------------- #


def _axis_shift_delta(raw_sessions: pd.DataFrame, cfg: vb.PaperConfig) -> pd.Timedelta:
    """Whole-day offset that moves fleet 3 onto the band's configured anchor.

    Reproduces the per-fleet shift of ``_shift_flexband_start_date``: the band's
    first grid step (the floored earliest arrival) is moved to the configured
    ``flexband_start_date`` while preserving the weekday, which keeps the
    weekly driving/parking rhythm intact.
    """
    resolution = cfg.resolution_minutes
    fleet_start = pd.to_datetime(raw_sessions[vb.ARRIVAL_TIME], utc=True).min()
    departure_max = pd.to_datetime(raw_sessions[vb.DEPARTURE_TIME], utc=True).max()
    grid = vb.build_time_grid(fleet_start, departure_max, resolution)
    old_start_local = grid[0].tz_convert(vb.FLEXBAND_TIMEZONE)

    new_start = pd.Timestamp(cfg.flexband_start_date)
    if new_start.tzinfo is None:
        new_start = new_start.tz_localize(vb.FLEXBAND_TIMEZONE)
    new_start_local = new_start.tz_convert(vb.FLEXBAND_TIMEZONE)

    days_to_add = (old_start_local.weekday() - new_start_local.weekday()) % 7
    day_offset = (new_start_local.date() - old_start_local.date()).days + days_to_add
    return pd.Timedelta(days=day_offset)


# --------------------------------------------------------------------------- #
# Reachable departure target (mirrors the generator's robust envelope)
# --------------------------------------------------------------------------- #


def _reachable_departure_energy(raw_sessions: pd.DataFrame, cfg: vb.PaperConfig) -> pd.Series:
    """Energy each session is guaranteed to reach by departure, capped as in the band.

    The band generator never requires more charge than a session can physically
    take up within its connection window: ``required_charge = min(target -
    arrival, min(capacity - arrival, P_charge * eta_c * dt * n_steps))``. Pinning
    the disaggregation's departure target to the raw ``min_departure_energy``
    would over-constrain short stops that cannot reach a full battery, so the
    reachable target is reproduced here with identical arithmetic.
    """
    timestep_hours = cfg.resolution_minutes / 60.0
    frequency = f"{cfg.resolution_minutes}min"
    arrival = pd.to_datetime(raw_sessions[vb.ARRIVAL_TIME], utc=True).dt.ceil(frequency)
    departure = pd.to_datetime(raw_sessions[vb.DEPARTURE_TIME], utc=True).dt.floor(frequency)
    n_steps = ((departure - arrival) / pd.Timedelta(frequency)).clip(lower=0)

    arrival_energy = raw_sessions[vb.ARRIVAL_ENERGY_KWH]
    charge_step_kwh = cfg.max_charge_power_kw * cfg.charging_efficiency * timestep_hours
    charge_headroom = raw_sessions[vb.MAX_ENERGY_KWH] - arrival_energy
    max_reachable = pd.concat([charge_headroom, charge_step_kwh * n_steps], axis=1).min(axis=1)
    required_charge = pd.concat(
        [raw_sessions[vb.MIN_DEPARTURE_ENERGY_KWH] - arrival_energy, max_reachable], axis=1
    ).min(axis=1)
    required_charge = required_charge.clip(lower=0.0)
    return arrival_energy + required_charge


# --------------------------------------------------------------------------- #
# Session loading
# --------------------------------------------------------------------------- #


def load_fleet3_sessions(case: str = "bidi") -> pd.DataFrame:
    """Return the fleet-3 depot sessions on the band time axis.

    ``case`` selects the discharge rating: ``"bidi"`` (350 kW, V2G) or
    ``"uni"`` (0 kW, charge-only), matching the two bundled band files.
    """
    if case not in vb.CASES:
        raise ValueError(f"case must be one of {sorted(vb.CASES)}, got {case!r}")

    cfg = vb.PaperConfig(max_discharge_power_kw=vb.CASES[case])
    tracks = pd.read_csv(vb.TRACKS_FILE)
    fleet = pd.read_csv(vb.FLEET_FILE)
    tracks_with_fleets = vb._attach_fleet_ids(tracks, fleet)
    tracks_with_fleets = vb._apply_fleet3_time_filter(tracks_with_fleets, cfg)
    raw = vb.build_depot_sessions(tracks_with_fleets, cfg)

    shift = _axis_shift_delta(raw, cfg)
    arrival = pd.to_datetime(raw[vb.ARRIVAL_TIME], utc=True) + shift
    departure = pd.to_datetime(raw[vb.DEPARTURE_TIME], utc=True) + shift
    departure_target = _reachable_departure_energy(raw, cfg)

    sessions = pd.DataFrame(
        {
            VEHICLE_ID: raw[vb.VEHICLE_ID].astype(int).to_numpy(),
            ARRIVAL_TIME: arrival.to_numpy(),
            DEPARTURE_TIME: departure.to_numpy(),
            ARRIVAL_ENERGY_KWH: raw[vb.ARRIVAL_ENERGY_KWH].to_numpy(),
            MIN_DEPARTURE_ENERGY_KWH: raw[vb.MIN_DEPARTURE_ENERGY_KWH].to_numpy(),
            DEPARTURE_TARGET_ENERGY_KWH: departure_target.to_numpy(),
            MIN_ENERGY_KWH: raw[vb.MIN_ENERGY_KWH].to_numpy(),
            MAX_ENERGY_KWH: raw[vb.MAX_ENERGY_KWH].to_numpy(),
            CAPACITY_KWH: raw[vb.MAX_ENERGY_KWH].to_numpy(),
            CHARGE_POWER_MAX_KW: cfg.max_charge_power_kw,
            DISCHARGE_POWER_MAX_KW: cfg.max_discharge_power_kw,
        }
    )
    sessions = sessions.sort_values([VEHICLE_ID, ARRIVAL_TIME]).reset_index(drop=True)
    return sessions[SESSION_COLUMNS]


def to_records(sessions: pd.DataFrame) -> list[VehicleSession]:
    """Convert a sessions frame into typed :class:`VehicleSession` records."""
    return [
        VehicleSession(
            vehicle_id=int(row.vehicle_id),
            arrival_time=row.arrival_time,
            departure_time=row.departure_time,
            arrival_energy_kwh=float(row.arrival_energy_kwh),
            min_departure_energy_kwh=float(row.min_departure_energy_kwh),
            departure_target_energy_kwh=float(row.departure_target_energy_kwh),
            min_energy_kwh=float(row.min_energy_kwh),
            max_energy_kwh=float(row.max_energy_kwh),
            capacity_kwh=float(row.capacity_kwh),
            charge_power_max_kw=float(row.charge_power_max_kw),
            discharge_power_max_kw=float(row.discharge_power_max_kw),
        )
        for row in sessions.itertuples(index=False)
    ]


# --------------------------------------------------------------------------- #
# Consistency check: rebuild the aggregate power band from the sessions
# --------------------------------------------------------------------------- #


def reconstruct_power_band(sessions: pd.DataFrame, cfg: vb.PaperConfig) -> pd.DataFrame:
    """Rebuild the aggregate power band on the band grid from the sessions.

    Each session contributes ``+charge_power_max`` to the upper and
    ``-discharge_power_max`` to the lower power limit over its connected steps
    ``[ceil(arrival), floor(departure))``, exactly as the band generator sums
    per-vehicle charger limits.
    """
    resolution = cfg.resolution_minutes
    frequency = f"{resolution}min"
    arrival = pd.to_datetime(sessions[ARRIVAL_TIME], utc=True)
    departure = pd.to_datetime(sessions[DEPARTURE_TIME], utc=True)

    grid_start = arrival.min().floor(frequency)
    grid_end = departure.max().ceil(frequency)
    grid = pd.date_range(grid_start, grid_end, freq=frequency, inclusive="both")

    upper = np.zeros(len(grid))
    lower = np.zeros(len(grid))
    for row in sessions.itertuples(index=False):
        start = vb.timestamp_to_index(row.arrival_time, grid_start, resolution, ARRIVAL_ALIGNMENT)
        end = vb.timestamp_to_index(row.departure_time, grid_start, resolution, DEPARTURE_ALIGNMENT)
        if end <= start:
            continue
        upper[start:end] += row.charge_power_max_kw
        lower[start:end] -= row.discharge_power_max_kw

    return pd.DataFrame(
        {
            "time": grid.tz_convert(vb.FLEXBAND_TIMEZONE),
            "Power_upper_kW": upper,
            "Power_lower_kW": lower,
        }
    )


def verify_against_band(sessions: pd.DataFrame, case: str = "bidi") -> None:
    """Assert the reconstructed power band reproduces the bundled band file.

    Raises ``ValueError`` if the per-vehicle power contributions, summed on the
    reconstructed grid, deviate from ``vb_bounds_example*.csv`` anywhere. A clean
    pass proves the sessions are aligned step-for-step with the bundled bands.
    """
    cfg = vb.PaperConfig(max_discharge_power_kw=vb.CASES[case])
    reconstructed = reconstruct_power_band(sessions, cfg)

    reference = pd.read_csv(vb.CASE_OUTPUT[case])
    reference["time"] = pd.to_datetime(reference["time"], utc=True).dt.tz_convert(vb.FLEXBAND_TIMEZONE)

    merged = reconstructed.merge(
        reference[["time", "Power_upper_kW", "Power_lower_kW"]],
        on="time",
        how="outer",
        suffixes=("_calc", "_ref"),
        indicator=True,
    )
    unmatched = merged[merged["_merge"] != "both"]
    if not unmatched.empty:
        raise ValueError(
            f"[{case}] reconstructed power-band grid does not cover the bundled "
            f"band: {len(unmatched)} unmatched timestamps."
        )

    upper_diff = (merged["Power_upper_kW_calc"] - merged["Power_upper_kW_ref"]).abs().max()
    lower_diff = (merged["Power_lower_kW_calc"] - merged["Power_lower_kW_ref"]).abs().max()
    if max(upper_diff, lower_diff) > POWER_BAND_MATCH_TOLERANCE_KW:
        raise ValueError(
            f"[{case}] reconstructed power band does not match the bundled band "
            f"(max |upper diff| = {upper_diff:g} kW, max |lower diff| = {lower_diff:g} kW)."
        )


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=sorted(vb.CASES), default="bidi")
    args = parser.parse_args()

    sessions = load_fleet3_sessions(args.case)
    verify_against_band(sessions, args.case)

    arrival = pd.to_datetime(sessions[ARRIVAL_TIME], utc=True).dt.tz_convert(vb.FLEXBAND_TIMEZONE)
    departure = pd.to_datetime(sessions[DEPARTURE_TIME], utc=True).dt.tz_convert(vb.FLEXBAND_TIMEZONE)
    print(f"[{args.case}] {len(sessions)} sessions, {sessions[VEHICLE_ID].nunique()} vehicles")
    print(f"[{args.case}] span {arrival.min()} -> {departure.max()}")
    print(f"[{args.case}] OK  reconstructed power band matches {vb.CASE_OUTPUT[args.case].name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
