# Computational requirements and scalability

This analysis documents the computational effort of the rolling-horizon MPC of the
illustrative example: the per-step runtimes and their main drivers, and how they
scale with the MPC horizon length and the size of the flexibility.

All timings are **hardware-dependent**. Run the sweeps on an otherwise idle
machine and keep the runs sequential (the default) — parallel runs distort the
measured per-step times. The absolute seconds below are only indicative; the
*relative* scaling is what the analysis reports.

## What produces the data

The MPC workflow writes two instrumentation artifacts per run (controlled by
`simulation.step_diagnostics` / `simulation.step_diagnostics_model_size`, both on
by default; pure instrumentation, results are unaffected):

- `step_diagnostics.csv` — one row per MPC step (incl. warm-up).
- `run_metadata.json` — compute environment, solver options, git state, totals.

### `step_diagnostics.csv` columns

| Column | Meaning |
|---|---|
| `step` | step index in the simulation loop |
| `timestamp` | decision time of the step (local time) |
| `is_warmup` | step lies in the warm-up lead-in (excluded from results/KPIs) |
| `window_length_steps` | length of the optimization window (detects end-of-sim truncation) |
| `pass2_invoked` | the imbalance fallback (PASS2) was solved this step |
| `t_build_s` | time to build / parameterize the model(s) (pass 1 + pass 2) |
| `t_solve_pass1_s` | pass-1 solve time |
| `t_solve_pass2_s` | pass-2 solve time (0 if not invoked) |
| `t_solver_reported_s` | solver-internal solve time, if the interface reports it (else NaN) |
| `t_other_s` | residual: slicing, masks, extraction, commitments, recording, counting |
| `t_step_total_s` | total wall-clock time of the step |
| `n_variables`, `n_binary`, `n_integer`, `n_continuous`, `n_constraints` | pass-1 model size, counted on the model as built (before solver presolve). The three variable classes are mutually exclusive and sum to `n_variables`; `n_binary` holds the directional-exclusivity binaries (present in every scenario, so each is a MILP), `n_integer` the general-integer FCR bid variables |

## Analyses

### A. Monthly runtime overview (`summarize_month_runtimes.py`)

Summarizes the regular one-month runs S1–S4 (reads their `step_diagnostics.csv`
under `results/illustrative_example/<sid>`). Reports, per scenario, the total
runtime and step count (with/without warm-up), the per-step time distribution
(total and build/solve/other), the median model size over full-window steps and
the number of PASS2 steps.

```bash
python examples/illustrative_example/computational_requirements/summarize_month_runtimes.py
# optionally simulate the scenarios first (sequential):
python .../summarize_month_runtimes.py --run --solver highs
```

### B. Horizon sweep (`run_horizon_sweep.py`)

S2 (DA+ID) and S3 (DA+ID+FCR) on the quick-start window for horizons
H ∈ {40, 48, 72, 96} h (all of DA / ID / FCR-price horizon set to H). The minimum
horizon is derived from the configured gate closures (FCR 08:00 D-1 → 40 h,
DA 12:00 D-1 → 36 h); shorter horizons are rejected. The simulation end is
extended by the largest horizon so the evaluated quick-start steps keep a full,
H-independent window; KPIs are settled on the quick-start window.

```bash
python .../run_horizon_sweep.py --solvers highs gurobi --horizons 40 48 72 96
```

### C. Flexibility scaling (`run_flexibility_scaling.py`)

S3 on the quick-start window at the standard horizon, flexibility scaled by
k ∈ {1, 2, 5, 10}. Scaled with k: power/energy bounds, reference driving energy,
grid connection limit and reference peak. Fixed: FCR block size (1 MW), prices,
efficiencies, cycling costs, penalties — so the FCR bid spans a wider integer
range as k grows (reported as `z_ub_blocks_*` and `z_bid_blocks_*`). The scaled
bands are written to `flexibility_scaling/inputs/vb_bounds_k<k>.csv`.

```bash
python .../run_flexibility_scaling.py --factors 1 2 5 10 --solvers highs gurobi
```

### D. Figure (`plot_computational_requirements.py`)

Two panels in the paper style: (a) per-step time vs. horizon (S2, S3), (b) per-step
time vs. scaling factor k (S3). Each solver has its own colour; median with a
P5–P95 band and the max as a marker; total and solver-reported time as distinct
styles; model size on a secondary axis. Exported as PDF and PNG to `figures/`.

### Common options

`--solvers` (HiGHS and Gurobi by default; Gurobi/CBC skipped automatically if
unavailable; CBC only for S2), `--out`, `--repeats` (default 1), `--force`
(re-run existing), `--parallel N` (default 1; N>1 warns that timings are
distorted). Sweeps are resumable — existing runs are skipped — and a single
failed run is logged (`FAILED.txt`) without aborting the sweep.

## Run everything

```bash
bash examples/illustrative_example/computational_requirements/run_computational_requirements.sh   # Linux/macOS/Git Bash
examples\illustrative_example\computational_requirements\run_computational_requirements.bat        # Windows
```

## Outputs

All under `results/illustrative_example/computational_requirements/`:

- `month_runtimes/month_runtimes.{csv,tex}`
- `horizon_sweep/horizon_sweep_runs.csv`, `horizon_sweep_summary.{csv,tex}`, one run dir per point
- `flexibility_scaling/flexibility_scaling_runs.csv`, `flexibility_scaling_summary.{csv,tex}`, scaled-band inputs, one run dir per point
- `figures/computational_requirements.{pdf,png}`

## Expected runtime

Order of magnitude on a recent laptop with HiGHS: the quick-start window (~4 days,
one PASS1 MILP per 15-min step plus warm-up) solves in a few minutes per run. The
horizon sweep is `scenarios × horizons × solvers × repeats` runs, the flexibility
sweep `factors × solvers × repeats`; with the defaults and HiGHS only, budget on
the order of an hour. Larger horizons and scaling factors increase the per-step
solve time (bigger MILP, wider FCR integer range).