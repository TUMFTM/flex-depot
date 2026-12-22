# Illustrative example

Four scenarios of increasing capability, all on the bundled example depot
(identical flexibility bands, fees, penalties, terminal condition, HiGHS
solver) over the same one-month window **2026-02-01 to 2026-03-01** (the first
full calendar month covered by every bundled data series). All scenarios are
evaluated against the uncontrolled-charging reference cost S0, which the
postprocessing computes as `reference_driving_energy_costs` (identical across
scenarios by construction).

| Scenario | Markets      | Price foresight | Config              |
|----------|--------------|-----------------|---------------------|
| S1       | DA           | perfect         | `settings_s1.toml`  |
| S2       | DA + ID      | perfect         | `settings_s2.toml`  |
| S3       | DA + ID + FCR| perfect         | `settings_s3.toml`  |
| S4       | DA + ID + FCR| forecast        | `settings_s4.toml`  |

Gate-closure logic (`trading.mode = "realistic"`) is always enabled; it is not
a scenario variable.

Each scenario also has a **unidirectional companion** (`settings_s1_uni.toml` …
`settings_s4_uni.toml`), identical except that it points at the unidirectional
flexibility band (`vb_bounds_example_uni.csv`, no discharge/export).
The runner computes all eight; `aggregate_results.py` pairs each `*_uni` run
into its bidirectional row so the comparison figure can overlay the
unidirectional result (the gap = value of bidirectionality).

The bundled quick-start config (`src/flex_dep_opt/config/settings_quickstart.toml`,
run via `run_quickstart.sh` / `run_quickstart.bat`) is a fast **standalone 4-day
S3 run** over Fri 2026-02-06 to Tue 2026-02-10 (two weekdays, two weekend days).
It runs in a few minutes and doubles as the golden-KPI regression test
(`tests/test_example_regression.py`). A 48-hour warm-up (`warmup_hours = 48`)
precedes the 4-day window so that its first reported day commits on a full
receding horizon (DA/FCR gates included) instead of starting "cold"; the warm-up
is excluded from the results and KPIs. With its own warm-up and terminal target it
is a self-contained demo, distinct from the paper's time-series detail figure,
which is cut directly from the monthly S3 run as a true excerpt (analysis 3 below).

## Analyses at a glance

Each analysis in this folder is numbered below; the matching **numbered section
under [Analyses in detail](#analyses-in-detail)** gives its purpose, prerequisites
and output paths. **All commands are given from the repository root.** The table
shows the Windows `*.bat` runners; on Linux/macOS/Git Bash use the equivalent
`*.sh` next to each one (e.g. `bash examples/illustrative_example/run_all.sh`). The
figure scripts need the optional plotting extra (`pip install -e .[paper]`).

| # | Analysis | Configuration | Run command | Main output | Requires |
|---|----------|---------------|-------------|-------------|----------|
| 1 | Scenarios S1–S4 (+ unidirectional) | `settings_s{1..4}.toml`, `settings_s{1..4}_uni.toml` | `examples\illustrative_example\run_all.bat` | `results/illustrative_example/s{1..4}/`, `…_uni/`, `comparison.csv` | HiGHS |
| 2 | Scenario comparison figure | S1–S4 KPIs | `python examples/illustrative_example/plot_comparison.py` | `results/illustrative_example/figures/comparison.{pdf,svg,png}` | 1; `[paper]` |
| 3 | 4-day time-series detail | S3 excerpt 2026-02-12…16 | `python examples/illustrative_example/plot_detail.py results/illustrative_example/s3 --start 2026-02-12 --end 2026-02-16 --output-name detail_s3_excerpt` | `results/illustrative_example/figures/detail_s3_excerpt.{pdf,svg,png}` | 1 (S3); `[paper]` |
| 4 | Sensitivity (η, c_cyc, DA/ID forecast error) | regenerated from `sensitivity/make_configs.py` (S3 base) | `examples\illustrative_example\sensitivity\run_sensitivity.bat` | `results/illustrative_example/sensitivity/figures/sensitivity.{pdf,svg,png}` | HiGHS; `[paper]` |
| 5 | Scalability (horizon, flexibility) | `computational_requirements/*` sweeps (S2/S3) | `examples\illustrative_example\computational_requirements\run_computational_requirements.bat` | `results/illustrative_example/computational_requirements/figures/computational_requirements.{pdf,png}` | HiGHS; Gurobi optional (12/24 runs skipped without it); `[paper]` |
| 6 | Monthly runtime overview | S1–S4 step diagnostics | `python examples/illustrative_example/computational_requirements/summarize_month_runtimes.py` | `results/illustrative_example/computational_requirements/month_runtimes/month_runtimes.{csv,tex}` | 1 |
| 7 | Capability ablation | `ablation/configs/*.toml` | `examples\illustrative_example\ablation\run_ablation.bat` | `results/illustrative_example/ablation/ablation_table.{csv,md,tex}`, `fallback_dependence.csv` | HiGHS |
| 8 | Reliability table (76 runs) | `feasibility/configs/settings_s{3,4}_{mar,apr}.toml` + existing runs | `examples\illustrative_example\feasibility\run_feasibility.bat` (rebuilds the table automatically) | `results/illustrative_example/feasibility/reliability_table.{csv,tex}` | 1 (+uni), 5, 4; HiGHS |
| 9 | Fallback-event table | — (reads S3/S4 dispatch) | `python examples/illustrative_example/feasibility/build_fallback_events.py` | `results/illustrative_example/feasibility/fallback_events.csv`, `fallback_events_table.tex` | 1 (S3, S4) |
| 10 | Reserve stress test | — (reads S3/S4 dispatch) | `python examples/illustrative_example/feasibility/stress_test_reserve.py` | `results/illustrative_example/feasibility/stress_test_{steps,summary}.csv`, `stress_test_table.tex` | 1 (S3, S4) |
| 11 | Imbalance vs. FCR activation | — (reads S3/S4 dispatch) | `python examples/illustrative_example/feasibility/imbalance_vs_activation.py` | `results/illustrative_example/feasibility/imbalance_vs_activation_{events,summary}.csv`, `…_table.tex` | 1 (S3, S4) |
| 12 | Wholesale reference (S0*) | — (reuses S1–S4 outputs) | `examples\illustrative_example\wholesale_reference\run_wholesale.bat` | `results/illustrative_example/wholesale_reference/comparison_s0star.csv` + figure | 1; `[paper]` |
| 13 | Vehicle-level disaggregation | S3 excerpt 2026-02-12…16 | `examples\illustrative_example\disaggregation\run_disaggregation.bat` | `results/illustrative_example/disaggregation/figures/disaggregation_4day.{pdf,svg,png}` | 1 (S3); HiGHS; `[paper]` |
| 14 | FCR throughput verification | — (reads S3/S4 dispatch) | `python examples/illustrative_example/fcr_throughput/verify_fcr_throughput.py --quantiles-file <file>` | `results/illustrative_example/fcr_throughput/fcr_throughput_verification.{csv,tex}` | 1 (S3, S4); external droop-quantile file (not in repo) |

The "Requires" column references other analyses by their number; `1` is the base
S1–S4 run that nearly everything builds on.

## Background concepts

Three cross-cutting concepts the analyses below refer to.

### S4 forecast calibration

S4 models imperfect price foresight synthetically, without any external forecast
CSV. Each scheduled market carries a `forecast_error` block that perturbs only
the **decision** prices the MPC optimizes on, while settlement (cashflows, KPIs)
always uses the realized series:

```
decision[t] = settlement[t] + sigma * z[t],   z ~ AR(1) with unit variance
```

`z` is a stationary AR(1) shape with lag-1 autocorrelation `rho = 0.944` per
15-min step — an error-autocorrelation half-life of about three hours
(`rho^12 ≈ 0.5`) — so the error path is persistent (realistic) rather than white
noise, which avoids spurious high-frequency arbitrage churn against phantom
step-to-step price swings. `sigma` is the forecast RMSE in EUR/MWh, set within the
state-of-the-art literature band (DA ~5–20 → **12.5**, ID ~3–9 → **6.0** EUR/MWh):
12.5 is the upper end of calm-period day-ahead errors and 6.0 the hourly-intraday
level (true 15-min continuous intraday errors are higher). Over the simulated
February window this is ≈ 0.4× each market's null-skill ceiling — std(p_DA) for DA,
RMS(p_ID − p_DA) for ID — and ≈ 0.2× over the full six-month bundled price series.
DA and ID use distinct seeds so they draw independent
shapes. `sigma = 0` (or `enabled = false`) reproduces perfect foresight (S3)
bit-for-bit.

The implementation lives in `src/flex_dep_opt/market/forecast_error.py`
(`draw_ar1_shape`, `perturb_prices`, `reveal_published_prices`);
`tests/test_forecast_error.py` guards the reproducibility, unit-variance, target-RMSE and
autocorrelation properties.

The day-ahead `forecast_error` block carries an optional auction-reveal extension
(`reveal_after_publication`, off by default and unused by S4): once a delivery interval's
day-ahead auction result has been published — derived from the DA auction calendar (gate
closure + `publication_offset_minutes`, default 45, independent of the trading mode) — the
MPC decides on the realized day-ahead price for that interval instead of the perturbed
forecast. The intraday forecast error is unaffected (day-ahead only). The capability
ablation (analysis 7) uses it to compare the gate-closure binding under imperfect
foresight; see that folder's README.

### Modelling note: FCR activation energy and reBAP

FCR activation changes the fleet's grid power flow relative to its scheduled
DA/ID position. This deviation — `p_droop = -droop_signal × x_fcr` in the
model (import-positive convention) — creates a balancing-group (BKV)
imbalance that settles at the reBAP price every quarter-hour:

- **Upward FCR** (f < 50 Hz, export): BKV Überdeckung → earns `IMB_NEG` price
- **Downward FCR** (f > 50 Hz, import): BKV Unterdeckung → pays `IMB_POS` price

The optimizer prices this in PASS-1 via `obj_fcr_activation_cashflow`
(using the same reBAP series as PASS-2 imbalance settlement), so the
dispatch correctly accounts for the settlement cost/revenue on every step
with active FCR. The aggregate is reported as `fcr_activation_cf_eur` in
`kpis.csv` and shown as the "FCR activation" component in panel (b) of the
comparison figure.

Over a full frequency cycle, upward and downward activations roughly balance
in energy (FCR is a symmetric product). The net reBAP cashflow is therefore
small relative to the FCR capacity revenue; its sign depends on the actual
frequency profile of the simulation window. Not modelled (and thus
conservative): pre-scheduling of expected FCR activation energy on the ID
market (which would reduce reBAP exposure), deadband utilization and
permitted over-fulfilment (up to 120 %) for SoC steering during delivery,
and pooling across several depots.

### Feasibility diagnostics

The rolling-horizon fallback can depart from the scheduled, market-balanced plan
in three distinct ways. These are reported as separate diagnostics so that
genuine admissibility (staying inside the original flexibility region) is not
conflated with mere mathematical solvability of the rolling-horizon problem. All
three are zero under energy-conserving operation.

- **Imbalance procurement** — when FCR activation makes the market-balanced PASS1
  infeasible, PASS2 settles the shortfall at the reBAP. Reported as `imb_steps`
  (steps) and `imb_volume_kwh` (cumulative volume), alongside the existing
  `imb_cost_eur` and `pass2_steps`.
- **Energy-band slack** — if even PASS2 cannot keep the virtual-battery state
  inside `[E_lower, E_upper]`, a heavily penalized slack relaxes the band as a
  last resort. Reported as `eslack_steps` and `eslack_kwh` (cumulative
  relaxation).
- **State clipping** — if the carried energy state still lands outside the band
  at the start of a step, it is clamped onto the band edge. That correction
  carries no physical flow, so the clipped energy is booked as imbalance at the
  reBAP (`clip_settlement_eur`, already folded into gross profit) to leave no
  energy unaccounted. Reported as `clip_steps`, `clip_kwh_lb` / `clip_kwh_ub`
  (split by band edge) and `clip_kwh_max`.

The per-step series (`clip_lb_kwh`, `clip_ub_kwh`, `e_slack_up_kwh`,
`e_slack_dn_kwh`, `imb_volume_kwh`) are written to `dispatch.csv`; the aggregates
land in `kpis.csv` and the comparison table. On the bundled quick-start window
the fallback uses imbalance only — the state is never clipped and the band is
never relaxed — so clipping and slack stay at zero (guarded by the regression
test).

## Analyses in detail

The numbers match the "Analyses at a glance" table above.

### 1. Scenarios S1–S4 (+ unidirectional companions)

The runner executes S1 → S4 and their unidirectional companions S1_uni → S4_uni
sequentially via `python -m flex_dep_opt run-sim / run-post` (the same entry
point as `run_quickstart.sh`), aborts on the first failure, and wall-clock-times
each scenario. Expect **~30–45 min per scenario**, i.e. ~4–6 h for all eight,
with HiGHS.

```bash
bash examples/illustrative_example/run_all.sh     # Linux/macOS/Git Bash
examples\illustrative_example\run_all.bat         # Windows cmd
```

All outputs land in `results/illustrative_example/`:

```
results/illustrative_example/
    s1/ s2/ s3/ s4/               # bidirectional run directories
    s1_uni/ s2_uni/ s3_uni/ s4_uni/   # unidirectional companions
    run_index.csv         # scenario -> run dir + runtime
    comparison.csv        # aggregated comparison table (uni paired in)
    figures/              # paper figures (PDF/SVG)
```

`aggregate_results.py` (invoked automatically, re-runnable standalone) writes
`comparison.csv` and prints a markdown table with, per scenario: markets,
foresight, total energy cost, reference cost S0, cost advantage vs. S0 (EUR
and %), DA/ID cashflows, FCR capacity revenue, trading fees, imbalance cost,
PASS2 statistics, the feasibility diagnostics (imbalance volume, energy-band
slack and clipping counts/energy; see "Feasibility diagnostics" above),
forecast MAEs (S4), solver and runtime.

A single scenario can be run standalone, e.g.:

```bash
python -m flex_dep_opt run-sim  --config examples/illustrative_example/settings_s2.toml --run-dir results/illustrative_example/s2
python -m flex_dep_opt run-post --config examples/illustrative_example/settings_s2.toml --run-dir results/illustrative_example/s2
```

### 2. Scenario comparison figure

Two-panel bar chart S1–S4 (170 mm): (a) gross profit vs. static-price charging in
EUR and %, (b) stacked cashflow composition per market.

```bash
python examples/illustrative_example/plot_comparison.py
```

Prerequisites: the S1–S4 runs (analysis 1) and `[paper]`.
Output: `results/illustrative_example/figures/comparison.{pdf,svg,png}`.

### 3. 4-day time-series detail

4-day time-series detail (positions, energy state in band, cumulative profit), cut
from the monthly S3 run as a true excerpt (end-exclusive, local-time window). The
run directory is the positional argument; `--output-name` sets the figure's base
filename.

```bash
python examples/illustrative_example/plot_detail.py results/illustrative_example/s3 --start 2026-02-12 --end 2026-02-16 --output-name detail_s3_excerpt
```

Prerequisites: the S3 run (analysis 1) and `[paper]`.
Output: `results/illustrative_example/figures/detail_s3_excerpt.{pdf,svg,png}`
(`--output-name` defaults to `detail_4day`, used by the bundled quick-start detail run).

### 4. Sensitivity figure

Four-panel one-parameter-at-a-time sensitivity of the S3 gross-profit advantage
(charging efficiency, battery-cycling cost, DA/ID forecast-error level). The
runner regenerates the configs, runs the ~45-run batch (**several hours** with
HiGHS), aggregates the KPI manifest and renders the figure:

```bash
bash examples/illustrative_example/sensitivity/run_sensitivity.sh   # Linux/macOS/Git Bash
examples\illustrative_example\sensitivity\run_sensitivity.bat       # Windows cmd
```

Output: `results/illustrative_example/sensitivity/figures/sensitivity.{pdf,svg,png}`
(the figure needs `[paper]`). See `sensitivity/README.md` for the swept grids, the
`k → sigma` calibration and the standalone steps.

### 5. Scalability (computational requirements)

Two-panel scalability analysis of the per-step MPC runtime: (a) over the MPC
horizon length (S2, S3) and (b) over the flexibility scaling factor k (S3), per
solver, with model size on a secondary axis. Driven by the per-step diagnostics
(`step_diagnostics.csv`) the workflow writes for every run:

```bash
bash examples/illustrative_example/computational_requirements/run_computational_requirements.sh   # Linux/macOS/Git Bash
examples\illustrative_example\computational_requirements\run_computational_requirements.bat        # Windows cmd
```

The two sweeps comprise 24 runs: the horizon sweep (S2/S3 × 4 horizons × 2 solvers
= 16) and the flexibility-scaling sweep (4 factors × 2 solvers = 8). Half of them
(12) are solved with Gurobi and require a Gurobi license; they are skipped
automatically when none is available. The other 12 use HiGHS, as does every other
analysis in this folder.

Output: `results/illustrative_example/computational_requirements/figures/computational_requirements.{pdf,png}`
(the figure needs `[paper]`). See `computational_requirements/README.md` for the
sweeps, options and output columns.

### 6. Monthly runtime overview

Per-step runtime and model-size summary of the one-month scenarios S1–S4, read
from their `step_diagnostics.csv`. Reports, per scenario, the total runtime and
step count (with/without warm-up), the per-step time split (build/solve/other),
the median model size and the PASS2 count.

```bash
python examples/illustrative_example/computational_requirements/summarize_month_runtimes.py
# optionally simulate the scenarios sequentially first:
python examples/illustrative_example/computational_requirements/summarize_month_runtimes.py --run --solver highs
```

Prerequisites: the S1–S4 runs (analysis 1, unless `--run` is passed).
Output: `results/illustrative_example/computational_requirements/month_runtimes/month_runtimes.{csv,tex}`.

### 7. Capability ablation

Quantifies the contribution of individual framework capabilities by removing one
capability at a time from a reference scenario on identical inputs (February 2026):
market access (S1/S2 vs. S3), gate-closure binding (`trading.mode = "none"` on S2),
and the PASS2 imbalance fallback (`imbalance.enabled = false` on S3). The runner
executes the reference and ablation runs, then aggregates a contribution table and a
PASS2-dependence table across all existing runs:

```bash
bash examples/illustrative_example/ablation/run_ablation.sh    # Linux/macOS/Git Bash
examples\illustrative_example\ablation\run_ablation.bat        # Windows cmd
```

Output: `results/illustrative_example/ablation/ablation_table.{csv,md,tex}` and
`fallback_dependence.csv`. See `ablation/README.md` for the runs, the exact config
diffs, the metric definition and the interpretation notes (the no-gate-closure
advantage is not realizable; an aborted run has no monthly value).

The `s3_no_fallback` run deliberately removes the PASS2 imbalance fallback and
**stops early** at the first step where the market-balanced PASS1 is infeasible.
That early abort is the expected result: the runner logs it, still runs `run-post`
on the partial outputs and continues the batch, whereas any other run aborting is
treated as a failure.

### 8. Reliability analysis

Groups all simulation configurations by varied dimension and reports, per
dimension, how often the rolling-horizon fallback is used (PASS2 fraction,
imbalance volume, energy-band slack, state clipping) and the median solve time —
no economic figures. The table summarizes **76 runs** that come from several
runners; `run_feasibility.sh` itself only computes the four new March/April month
runs, the rest are reused from the other analyses:

| Dimension | Runs | Runner |
|---|---|---|
| Market period (S3/S4, March/April) | 4 | `feasibility/run_feasibility.sh` |
| Unidirectional fleet (S1–S4) | 4 | `run_all.sh` |
| Flexibility scaling | 8 | `computational_requirements/run_computational_requirements.sh` |
| MPC horizon | 16 | `computational_requirements/run_computational_requirements.sh` |
| Efficiency | 10 | `sensitivity/run_sensitivity.sh` |
| Cycling cost | 10 | `sensitivity/run_sensitivity.sh` |
| DA forecast error | 12 | `sensitivity/run_sensitivity.sh` |
| ID forecast error | 12 | `sensitivity/run_sensitivity.sh` |

Full command sequence (prerequisite runs first, then the four month runs;
`run_feasibility.sh` rebuilds the table automatically at the end):

```bash
bash examples/illustrative_example/run_all.sh                                                      # S1–S4 (+uni), Feb
bash examples/illustrative_example/computational_requirements/run_computational_requirements.sh    # horizon + flexibility sweeps
bash examples/illustrative_example/sensitivity/run_sensitivity.sh                                  # η, cycling cost, DA/ID forecast error
bash examples/illustrative_example/feasibility/run_feasibility.sh                                  # S3/S4 × March/April, then extract + build the table
```

`run_feasibility.sh` finishes by running `extract_diagnostics.py` and
`build_reliability_table.py` itself; run them standalone only to rebuild the table
without new month runs. Prerequisite runs that are not present yet are reported as
pending / not available, and the table is still produced. Each HiGHS month run uses
8 solver threads; `run_feasibility.sh --jobs N` runs up to N of the four in parallel
(2 recommended on a 20-core machine). The 12 Gurobi scaling/horizon runs are skipped
without a license, in which case those rows of the table fall back to HiGHS only. The
four sensitivity dimensions survive only as the batch manifest, which carries the
fallback KPIs (imbalance volume, band/reserve slack, clipping) but not per-step
timing, so only their median-time cell reads "n/a".
Output: `results/illustrative_example/feasibility/per_run_diagnostics.csv` and
`reliability_table.{csv,tex}`. See `feasibility/README.md` and `feasibility/RUN_PLAN.md`.

### 9. Fallback-event table

One row per imbalance-fallback (PASS2) step across the given runs, tracing the
cause (solver termination class) and magnitude (FCR activation, imbalance volume
and its import/export split, reBAP cashflow) of every fallback.

```bash
python examples/illustrative_example/feasibility/build_fallback_events.py
# custom runs:
python examples/illustrative_example/feasibility/build_fallback_events.py \
    --runs S3=results/illustrative_example/s3 S4=results/illustrative_example/s4
```

Prerequisites: the S3 and S4 runs (analysis 1). Output (default `--output-dir`):
`results/illustrative_example/feasibility/fallback_events.csv` and
`fallback_events_table.tex`.

### 10. Reserve stress test

Ex-post reserve-deliverability check: starting from the committed energy state at
every FCR-covered step, it asks whether a synthetic sustained full activation held
over a 15- and a 30-minute window would keep the battery energy inside the hard
band, or spill (energy that would settle at the reBAP price). No re-solve.

```bash
python examples/illustrative_example/feasibility/stress_test_reserve.py
# custom runs / windows:
python examples/illustrative_example/feasibility/stress_test_reserve.py \
    --runs S3=results/illustrative_example/s3 --windows 15 30
```

Prerequisites: the S3 and S4 runs (analysis 1). Output (default `--output-dir`):
`results/illustrative_example/feasibility/stress_test_steps.csv`,
`stress_test_summary.csv` and `stress_test_table.tex`.

### 11. Imbalance vs. FCR activation

Quantifies, ex post from the committed dispatch, what share of the reported FCR
activation energy is physically delivered by the depot versus compensated through
the imbalance (reBAP) mechanism at fallback steps.

```bash
python examples/illustrative_example/feasibility/imbalance_vs_activation.py
# custom runs:
python examples/illustrative_example/feasibility/imbalance_vs_activation.py \
    --runs S3=results/illustrative_example/s3
```

Prerequisites: the S3 and S4 runs (analysis 1). Output (default `--output-dir`):
`results/illustrative_example/feasibility/imbalance_vs_activation_events.csv`,
`imbalance_vs_activation_summary.csv` and `imbalance_vs_activation_table.tex`.

### 12. Wholesale reference

Re-expresses the uncontrolled-charging reference S0 against wholesale day-ahead
prices (S0*) to separate the retail-vs-wholesale spread from the flexibility /
multi-market value, and reproduces the comparison figure against that baseline.
Pure post-processing — it reuses the existing S1–S4 run outputs, no MILP solve.

```bash
bash examples/illustrative_example/wholesale_reference/run_wholesale.sh   # Linux/macOS/Git Bash
examples\illustrative_example\wholesale_reference\run_wholesale.bat       # Windows cmd
```

Prerequisites: the S1–S4 runs (analysis 1). Output:
`results/illustrative_example/wholesale_reference/comparison_s0star.csv` and the
appendix figure (the figure step needs `[paper]`). See `wholesale_reference/README.md`.

### 13. Vehicle-level disaggregation

Three-panel individual-vehicle feasibility check on a 4-day excerpt
(2026-02-12 to 2026-02-16, end-exclusive) of the monthly S3 run
(aggregate-vs-summed tracking, per-vehicle power composition, per-vehicle SoC).
The runner requires the monthly S3 run (analysis 1), solves the per-vehicle
tracking LP (**seconds** with HiGHS) on the window, computes the month-wide band
diagnostics and renders the figure:

```bash
bash examples/illustrative_example/disaggregation/run_disaggregation.sh   # Linux/macOS/Git Bash
examples\illustrative_example\disaggregation\run_disaggregation.bat       # Windows cmd
```

Output: `results/illustrative_example/disaggregation/figures/disaggregation_4day.{pdf,svg,png}`
(the figure needs `[paper]`). See `disaggregation/README.md` for what is checked
and the expected result.

### 14. FCR throughput verification

Checks the hidden-FCR cycling-throughput approximation used in the optimization
against the true second-by-second throughput reconstructed from the 1 Hz
grid-frequency activation, for S3 and S4. Ex post on existing outputs — no
re-simulation.

```bash
python examples/illustrative_example/fcr_throughput/verify_fcr_throughput.py \
    --quantiles-file path/to/droop_quantiles_2026-01-29_2026-03-01.csv
```

Prerequisites: the S3 and S4 runs (analysis 1; reads their `dispatch.csv` /
`kpis.csv`), **and** a droop-quantile table passed via `--quantiles-file`. That
table is a per-15-min set of sorted quantiles of the normalized FCR activation; it
is **not** in this repository. It is produced from the 1 Hz frequency series by
`droop_quantiles.py` in the separate `netztransparenz-crawler` repository, e.g.
`python droop_quantiles.py --start 2026-01-29 --end 2026-03-01 --out output/ --quantiles 256`.
Output: `results/illustrative_example/fcr_throughput/fcr_throughput_verification.{csv,tex}`.
See `fcr_throughput/README.md`.

## Expected results

Produced with HiGHS on 2026-12-09 (runtimes on a standard desktop machine: 13th Gen Intel(R) Core(TM) i7 1.90 GHz, 32 GB RAM);
regenerate with `aggregate_results.py`. The two tables below are a curated split
of its output: the economic comparison first, then the feasibility diagnostics it
also emits as additional columns. Small deviations across HiGHS versions/platforms
are possible (near-degenerate optima); the qualitative ordering S1 < S2 < S4 < S3
should be robust. The last two economic columns carry each scenario's cost
advantage for the unidirectional companion run (`*_uni`); the bidirectional −
unidirectional gap is the value of bidirectionality.

| scenario | markets   | price_foresight | total_energy_cost_eur | cycling_cost_eur | ref_cost_s0_eur | ref_gross_profit_eur | cost_advantage_eur | cost_advantage_pct | da_cashflow_eur | id_cashflow_eur | fcr_revenue_eur | fcr_activation_cf_eur | fees_eur | imb_cost_eur | da_forecast_mae_eur_per_kwh | id_forecast_mae_eur_per_kwh | solver | runtime_s | cost_advantage_uni_eur | cost_advantage_uni_pct |
|----------|-----------|-----------------|-----------------------|------------------|-----------------|----------------------|--------------------|--------------------|-----------------|-----------------|-----------------|-----------------------|----------|--------------|-----------------------------|-----------------------------|--------|-----------|------------------------|------------------------|
| S1       | DA        | perfect         | 3128.02               | 1274.19          | 3168.82         | -3723.78             | 595.76             | 16.00              | -1850.64        | 0.00            | 0.00            | 0.00                  | -3.19    | 0.00         |                             |                             | highs  | 652.00    | 152.67                 | 4.10                   |
| S2       | DA+ID     | perfect         | 2476.89               | 1663.44          | 3168.82         | -3723.78             | 1246.90            | 33.48              | 205.74          | -1012.26        | 0.00            | 0.00                  | -6.92    | 0.00         |                             |                             | highs  | 983.00    | 350.78                 | 9.42                   |
| S3       | DA+ID+FCR | perfect         | 1156.69               | 1725.37          | 3168.82         | -3723.78             | 2567.09            | 68.94              | -217.69         | -1074.51        | 1899.31         | -33.10                | -6.35    | 1.01         |                             |                             | highs  | 2105.00   | 350.78                 | 9.42                   |
| S4       | DA+ID+FCR | forecast        | 1480.02               | 2133.78          | 3168.82         | -3723.78             | 2243.77            | 60.26              | 143.83          | -1342.21        | 1887.34         | -27.47                | -7.57    | -0.16        | 0.0100                      | 0.0047                      | highs  | 2140.00   | 307.91                 | 8.27                   |

Reading aid: `total_energy_cost_eur` is the depot's net operating cost after
market earnings and the battery-cycling (aging) cost; it stays well below the
S0 reference (3168.82 EUR) in every scenario, so the cost advantage is positive
throughout. `cycling_cost_eur` is that battery-cycling (aging) cost, already
subtracted inside `total_energy_cost_eur`; it is carried as its own column so the
composition figure's panel (b) can show it as a stacked component that reconciles
to the net-profit marker. The table carries two S0 anchors: `ref_cost_s0_eur`
(driving-energy cost only, 3168.82 EUR, the cross-scenario consistency check) and
`ref_gross_profit_eur` (-3723.78 EUR, the S0 gross profit including the reference
battery-cycling wear). `cost_advantage_pct` (and `cost_advantage_uni_pct`) is
normalized to |`ref_gross_profit_eur`|, the same cycling-inclusive base as the
comparison figure's panel-(a) bar heights and panel-(b) S0 line. The imperfect-foresight scenario S4 lands below S3 (the same setup
with perfect foresight): the AR(1) forecast error triggers modestly more
trading throughput and thus higher aging cost — the price of imperfect
foresight. The negative `fcr_activation_cf_eur` in S3/S4 reflects that the actual
frequency profile of February 2026 resulted in a net reBAP cost from FCR
activation (symmetric product, but skewed frequency distribution); the optimizer
accounts for this cost in PASS1 via `obj_fcr_activation_cashflow`. The
unidirectional advantage for S3 equals S2's (FCR adds essentially no value
without discharge capability).

### Feasibility diagnostics

The three fallback mechanisms (see "Feasibility diagnostics" above) reported
separately per scenario:

| scenario | pass2_steps | pass2_fraction_pct | imb_steps | imb_volume_kwh | eslack_steps | eslack_kwh | clip_steps | clip_kwh_max | clip_settlement_eur |
|----------|-------------|--------------------|-----------|----------------|--------------|------------|------------|--------------|---------------------|
| S1       | 0           | 0.00               | 0         | 0.00           | 0            | 0.00       | 0          | 0.00         | 0.00                |
| S2       | 0           | 0.00               | 0         | 0.00           | 0            | 0.00       | 0          | 0.00         | 0.00                |
| S3       | 4           | 0.15               | 4         | 39.34          | 0            | 0.00       | 0          | 0.00         | 0.00                |
| S4       | 1           | 0.04               | 1         | 21.83          | 0            | 0.00       | 0          | 0.00         | 0.00                |

The S3/S4 fallback steps arise from FCR activation: droop energy creates a net
reBAP imbalance that can make the market-balanced PASS1 constraint infeasible,
triggering the PASS2 imbalance fallback (`pass2_steps`, equal to `imb_steps`
here). Over the full month this is the *only* correction used: the energy band is
never relaxed (`eslack_steps = 0`) and the carried virtual-battery state is never
clipped (`clip_steps = 0`, `clip_settlement_eur = 0`). The schedule therefore
stays admissible within the original flexibility region, not merely solvable, and
no energy is left unaccounted. S1/S2 (no FCR) never trigger the fallback at all.