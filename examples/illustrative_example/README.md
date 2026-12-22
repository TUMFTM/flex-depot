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
which is cut directly from the monthly S3 run as a true excerpt (see "Paper
figures").

## S4 forecast calibration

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
ablation (`ablation/`) uses it to compare the gate-closure binding under imperfect
foresight; see that folder's README.

## Modelling note: FCR activation energy and reBAP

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

## Feasibility diagnostics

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

## How to run

From the repository root (activated environment):

```bash
bash examples/illustrative_example/run_all.sh     # Linux/macOS/Git Bash
examples\illustrative_example\run_all.bat         # Windows cmd
```

The runner executes S1 → S4 and their unidirectional companions S1_uni → S4_uni
sequentially via `python -m flex_dep_opt run-sim / run-post` (the same entry
point as `run_quickstart.sh`), aborts on the first failure, and wall-clock-times
each scenario. Expect **~30–45 min per scenario**, i.e. ~4–6 h for all eight,
with HiGHS. All outputs land in `results/illustrative_example/`:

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

## Paper figures

All figure scripts need the optional plotting extra: `pip install -e .[paper]`

```bash
# Two-panel bar chart S1-S4 (170 mm): (a) gross profit vs. static price charging
# in EUR and %, (b) stacked cashflow composition per market
python examples/illustrative_example/plot_comparison.py

# 4-day time-series detail (positions, energy state in band, cumulative profit),
# cut from the monthly S3 run as a true excerpt (end-exclusive, local-time window;
# requires the S3 run from run_all.sh):
python examples/illustrative_example/plot_detail.py --run-dir results/illustrative_example/s3 --start 2026-02-12 --end 2026-02-16
```

### Sensitivity figure

Four-panel one-parameter-at-a-time sensitivity of the S3 gross-profit advantage
(charging efficiency, battery-cycling cost, DA/ID forecast-error level). The
runner regenerates the configs, runs the ~45-run batch (**several hours** with
HiGHS), aggregates the KPI manifest and renders the figure:

```bash
bash examples/illustrative_example/sensitivity/run_sensitivity.sh   # Linux/macOS/Git Bash
examples\illustrative_example\sensitivity\run_sensitivity.bat       # Windows cmd
```

Output: `results/illustrative_example/sensitivity/figures/sensitivity.{pdf,svg,png}`.
See `sensitivity/README.md` for the swept grids, the `k → sigma` calibration and
the standalone steps.

### Disaggregation figure

Three-panel individual-vehicle feasibility check on a 4-day excerpt
(2026-02-12 to 2026-02-16, end-exclusive) of the monthly S3 run
(aggregate-vs-summed tracking, per-vehicle power composition, per-vehicle SoC).
The runner requires the monthly S3 run (`run_all.sh`), solves the per-vehicle
tracking LP (**seconds** with HiGHS) on the window, computes the month-wide band
diagnostics and renders the figure:

```bash
bash examples/illustrative_example/disaggregation/run_disaggregation.sh   # Linux/macOS/Git Bash
examples\illustrative_example\disaggregation\run_disaggregation.bat       # Windows cmd
```

Output: `results/illustrative_example/disaggregation/figures/disaggregation_4day.{pdf,svg,png}`.
See `disaggregation/README.md` for what is checked and the expected result.

### Computational requirements figure

Two-panel scalability analysis of the per-step MPC runtime: (a) over the MPC
horizon length (S2, S3) and (b) over the flexibility scaling factor k (S3), per
solver, with model size on a secondary axis. Driven by the per-step diagnostics
(`step_diagnostics.csv`) the workflow now writes for every run:

```bash
bash examples/illustrative_example/computational_requirements/run_computational_requirements.sh   # Linux/macOS/Git Bash
examples\illustrative_example\computational_requirements\run_computational_requirements.bat        # Windows cmd
```

Output: `results/illustrative_example/computational_requirements/figures/computational_requirements.{pdf,png}`.
See `computational_requirements/README.md` for the sweeps, options and output columns.

### Capability ablation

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
