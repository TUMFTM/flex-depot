# Individual-vehicle disaggregation check

flex-depot optimizes a depot against a single **aggregate** virtual-battery (VB)
flexibility band and produces a net grid-power schedule. This folder checks that
such an aggregate schedule is physically realizable by the underlying fleet: it
reconstructs a feasible **per-vehicle** charge/discharge dispatch whose sum
reproduces the aggregate schedule step for step, while every vehicle stays within
its own power rating, battery capacity, connection window, and departure energy
target.

The bundled example band aggregates a twelve-vehicle heavy-duty truck fleet
(`fleet_test_id = 3`) built by the aggregation method of **Park et al.**, which
constructs the robust band so that *any* aggregate trajectory inside it is
guaranteed to disaggregate into feasible per-vehicle schedules. This folder
verifies that guarantee on the actual flex-depot dispatch — including steps with
FCR reserve activation and imbalance-fallback operation.

## What is checked

The check reproduces the disaggregation-verification problem of Park et al.
(Sec. 3.2): over feasible per-vehicle schedules, minimise the absolute tracking
deviation `delta` between the aggregate reference `p_net` and the summed
individual deliveries. A near-zero `delta` at every step certifies that the
aggregate schedule disaggregates; the per-vehicle state of charge (SoC) and power
trajectories are a concrete feasible realization.

Scope: the 4-day detail window (scenario S3 setup, Fri 2026-02-06 to Tue
2026-02-10), the same window as the time-series detail figure. Containment of the
committed dispatch inside the robust band — the sufficient condition for
disaggregation feasibility — is additionally checked over the full S3 month, so
the explicit per-vehicle result on the window extends to the whole horizon.

Conventions mirror `flex_dep_opt.opt.model` exactly: `p_net = p_ch - p_dis`
(import-positive) and `E[t+1] = E[t] + eta_c * p_ch * dt - (1 / eta_d) * p_dis * dt`.
The aggregate VB energy coordinate is cumulative net throughput, not physical
stored energy, and is therefore not anchored; the physical quantity is the
per-vehicle SoC, reconstructed from each vehicle's known arrival energy and
departure target (identical to how the bands were built).

## Files

| File | Role |
|------|------|
| `vehicle_sessions.py`   | Reconstruct the fleet-3 per-vehicle sessions on the band time axis (reuses `scripts/generate_example_vb_bounds.py`). A built-in check asserts the summed per-vehicle power limits reproduce the bundled band exactly. |
| `disaggregate.py`       | The per-vehicle tracking LP (Park Sec. 3.2); writes `per_vehicle_dispatch.csv`, `tracking.csv`, `disagg_stats.csv`. |
| `band_diagnostics.py`   | Band-containment statistics for a run (energy/power band, FCR-active and fallback step counts); writes `band_violations_month.csv`. |
| `plot_disaggregation.py`| Three-panel figure: aggregate-vs-summed tracking, per-vehicle power composition, per-vehicle SoC. |
| `run_disaggregation.sh` / `.bat` | Orchestrate the four steps end to end. |

Outputs land in `results/illustrative_example/disaggregation/`: the CSVs directly
in that folder and the figure in
`results/illustrative_example/disaggregation/figures/disaggregation_4day.{pdf,svg,png}`.

## How to run

From the repository root (activated environment):

```bash
bash examples/illustrative_example/disaggregation/run_disaggregation.sh   # Linux/macOS/Git Bash
examples\illustrative_example\disaggregation\run_disaggregation.bat       # Windows cmd
```

The runner regenerates the 4-day detail run if it is missing (the same
`run-sim` / `run-post` entry point as the quick-start), then disaggregates,
computes band diagnostics, and renders the figure. The disaggregation LP solves
in seconds with HiGHS. The figure script needs the plotting extra
(`pip install -e .[paper]`).

Individual steps can be run standalone, e.g.:

```bash
python examples/illustrative_example/disaggregation/disaggregate.py --run-dir results/illustrative_example/detail_4day
python examples/illustrative_example/disaggregation/band_diagnostics.py --run-dir results/illustrative_example/s3
```

## Expected result

Over the 4-day window the summed disaggregated vehicle deliveries reproduce the
aggregate schedule with a maximum tracking deviation on the order of 1e-11 kW
(solver tolerance) at every step — including all FCR-activation and fallback
steps — with every per-vehicle SoC inside `[0, capacity]` and no simultaneous
charge/discharge. The committed dispatch stays inside the robust power and energy
band at every step of both the window and the full S3 month, so the
disaggregation feasibility demonstrated on the window holds horizon-wide.

## Method reference

Park et al., "Scalable EV Flexibility Aggregation with Guaranteed Disaggregation
via Fast Projection onto Reachable Sets: Application to Real Truck Fleet Data"
(methods paper, under review).