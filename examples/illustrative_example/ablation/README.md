# Capability ablation

Quantifies the contribution of individual framework capabilities on the
illustrative example by removing one capability at a time from a reference
scenario and comparing against the unmodified reference on **identical inputs**
(the single bundled example depot, February 2026 window **2026-02-01 to
2026-03-01**, 48 h warm-up, HiGHS, bidirectional flexibility band). Everything
else — fees, penalties, terminal condition, gate-closure hours, MPC horizons,
net-tariff settings — is byte-for-byte identical to the base scenario TOML.

Three capabilities are probed:

| Capability | How it is removed | Reference | Reading |
|------------|-------------------|-----------|---------|
| **Market access** | fewer markets enabled (S1 = DA, S2 = DA+ID) vs. the full S3 (DA+ID+FCR) | `ref_s3` | how much of the full advantage each market tier contributes |
| **Gate-closure binding** | `trading.mode = "none"` (markets stay open until delivery, no gate closures bind positions) | `ref_s2` | under perfect foresight ignoring gate closures adds nothing (delta 0); the baseline for the forecast-error comparison below |
| **Gate-closure binding under forecast errors** | `trading.mode = "none"` with DA+ID forecast errors and the DA auction reveal on (3 seed pairs) | `s2_fc_ref_<seed>` | the look-ahead bias of ignoring gate closures once the DA auction result is known |
| **Imbalance fallback** | `imbalance.enabled = false` (the PASS2 imbalance fallback is switched off) | `ref_s3` | whether the schedule completes without the reliability fallback |

This analysis is **additive and self-contained**: no existing config, script,
result or other analysis is modified. New run outputs land only under
`results/illustrative_example/ablation/`.

## Runs

All runs are the base scenario TOML with **only** the listed keys plus
`[simulation].name` changed (`make_configs.py` is the single source of truth and
prints the exact key diff for every generated config):

| run_id | base | config diff vs. base |
|--------|------|----------------------|
| `ref_s1` | `settings_s1.toml` | `[simulation].name` only |
| `ref_s2` | `settings_s2.toml` | `[simulation].name` only |
| `ref_s3` | `settings_s3.toml` | `[simulation].name` only |
| `s2_no_gate_closure` | `settings_s2.toml` | `[optimization.trading].mode = "none"` |
| `s3_no_fallback` | `settings_s3.toml` | `[optimization.imbalance].enabled = false` |
| `s2_fc_ref_<seed>` | `settings_s2.toml` | `+` DA+ID forecast-error blocks (DA reveal on); `mode = "realistic"` |
| `s2_fc_no_gate_closure_<seed>` | `settings_s2.toml` | `+` DA+ID forecast-error blocks (DA reveal on); `mode = "none"` |
| `s2_fc_ref_1_reveal_off` | `settings_s2.toml` | as `s2_fc_ref_1` but `reveal_after_publication = false` (verification) |

The `s2_fc_*` runs add the day-ahead and intraday forecast-error blocks of
`settings_s4.toml` (`sigma = 12.5 / 6.0 EUR/MWh`, `rho = 0.944`) on top of S2, with the
day-ahead auction reveal switched on (`reveal_after_publication = true`). Three seed pairs
(`<seed>` ∈ {1, 2, 3}) draw independent AR(1) shapes; day-ahead and intraday use distinct
seeds (the S4 convention: pair 1 reproduces S4's DA seed 1 / ID seed 2, pairs 2 and 3 use
3/4 and 5/6). `s2_fc_ref` is the realistic reference; `s2_fc_no_gate_closure` is its
`mode = "none"` counterpart. The ID forecast error is unchanged by the reveal (day-ahead
only).

`s2_fc_ref_1_reveal_off` is a verification run: identical to `s2_fc_ref_1` but with the DA
auction reveal off. In realistic trading mode the reveal cannot change any KPI (day-ahead
positions are already committed at their D-1 gate before the auction result is published),
so its KPIs must match `s2_fc_ref_1` within solver tolerance —
`aggregate_ablation.py` writes that check to `reveal_verification.md`.

### Information model (forecast until publication, realized afterwards)

For the `s2_fc_*` runs the MPC decides on **perturbed** DA and ID prices
(`decision = settlement + sigma·z`, `z ~ AR(1)`), exactly as in S4 — **except** that for
the day-ahead market, once a delivery interval's DA auction result has been **published**,
the MPC decides on the **realized** DA price for that interval instead of its forecast. The
publication time is derived from the DA auction calendar (gate closure + 45 min, the
`publication_offset_minutes` default), independent of the trading mode, so it also applies
when `trading.mode = "none"`. The intraday forecast error is unaffected; settlement and all
KPIs always use the realized prices.

`s3_no_fallback` is **expected to stop at the first step where the
market-balanced PASS1 is infeasible**: FCR activation makes PASS1 infeasible and,
with the fallback off, there is no PASS2 to settle the shortfall. The run saves
its partial outputs and exits non-zero — that early stop is a valid result, not
an error, and the runner continues the batch (running `run-post` on the partial
outputs). A partial window is never extrapolated to a monthly value.

### Why there is no `s3_no_gate_closure`

Removing the gate-closure binding from S3 is **not achievable purely by
configuration** and is therefore omitted:

- The always-open mode is `trading.mode = "none"`, but FCR requires
  `trading.mode = "realistic"` (the config validator rejects
  `fcr.enabled = true` with `mode = "none"`: FCR has explicit D-1 product-slot
  gate closures with no "always-open" semantics).
- Staying in `"realistic"` mode, the DA/ID/FCR gate closures cannot be moved to
  delivery / slot start by configuration: the gate-closure hours set *when* a
  gate closes, not *whether* it binds; the commit logic always commits on the
  open→closed transition.

The gate-closure contribution is therefore quantified on S2 only
(`s2_no_gate_closure`), where FCR is not involved.

### Note on the reBAP / fallback decoupling

The reBAP imbalance price series serve two independent purposes: they settle the
PASS2 fallback, and they value FCR activation energy in PASS1
(`obj_fcr_activation_cashflow`). So that `s3_no_fallback` removes **only** the
fallback and keeps the FCR activation valuation identical to `ref_s3`, the input
layer loads the reBAP series whenever FCR is enabled — not only when the fallback
is enabled. The PASS2 fallback itself stays gated on `imbalance.enabled`. A unit
test (`tests/test_rebap_fcr_decoupling.py`) guards this: FCR on + fallback off →
reBAP series loaded, activation valuation present, PASS2 never invoked.

## How to run

From the repository root (activated environment, pinned venv):

```bash
bash examples/illustrative_example/ablation/run_ablation.sh      # Linux/macOS/Git Bash
examples\illustrative_example\ablation\run_ablation.bat          # Windows cmd
```

The runner regenerates nothing (the configs are committed); it runs each
scenario via `python -m flex_dep_opt run-sim / run-post`, writes a per-run
`run.log`, times each run, and finally calls `aggregate_ablation.py` and
`fallback_dependence.py`. Options:

```bash
run_ablation.sh ref_s3 s3_no_fallback   # only the named run(s)
run_ablation.sh --force ref_s3          # re-run even if kpis.csv is present
run_ablation.sh --smoke                 # all runs on the 4-day smoke window
```

Running only a subset never drops earlier runs from the tables: the runner **merges**
`run_index.csv` (rows keyed by `run_id`, header kept) instead of overwriting it, and
`aggregate_ablation.py` discovers **every** run directory under the results folder
(`run_index.csv` only supplies per-run runtimes). So the aggregated table always covers all
runs present on disk, whichever subset was last executed.

A single run can also be executed standalone, e.g.:

```bash
python -m flex_dep_opt run-sim  --config examples/illustrative_example/ablation/configs/s2_no_gate_closure.toml --run-dir results/illustrative_example/ablation/s2_no_gate_closure
python -m flex_dep_opt run-post --config examples/illustrative_example/ablation/configs/s2_no_gate_closure.toml --run-dir results/illustrative_example/ablation/s2_no_gate_closure
```

To regenerate the configs after editing the grid in `make_configs.py`
(`tests/test_ablation_configs.py` guards that the committed configs stay in sync):

```bash
python examples/illustrative_example/ablation/make_configs.py
```

### Smoke window

`--smoke` runs every variant on the 4-day quick-start window (Fri 2026-02-06 to
Tue 2026-02-10, 48 h warm-up) into `results/illustrative_example/ablation/smoke/`.
It runs in a few minutes per variant and exercises the full path end to end,
including the expected early stop of `s3_no_fallback` where applicable. Whether
PASS2 is reached inside the smoke window depends on the frequency profile of
those four days (see "Results").

## Layout

```
ablation/
├── make_configs.py           # single source of truth: generates configs/ + configs/smoke/
├── configs/                  # generated full-window configs (committed; guarded by a test)
│   ├── ref_s1.toml ref_s2.toml ref_s3.toml
│   ├── s2_no_gate_closure.toml s3_no_fallback.toml
│   ├── s2_fc_ref_{1,2,3}.toml s2_fc_no_gate_closure_{1,2,3}.toml s2_fc_ref_1_reveal_off.toml
│   └── smoke/                #   same runs on the 4-day quick-start window
├── aggregate_ablation.py     # discovers run dirs -> ablation_table.{csv,md,tex} (+ gate_closure_foresight, reveal_verification)
├── fallback_dependence.py    # PASS2 dependence across non-ablation/non-smoke runs -> fallback_dependence.csv
├── run_ablation.sh / .bat    # run-sim + run-post per run, then aggregate
└── README.md
```

Generated outputs live under `results/illustrative_example/ablation/` (next to
the other analyses), not in this folder:

```
results/illustrative_example/ablation/
    <run_id>/                 # per-run outputs (dispatch.csv, kpis.csv, step_diagnostics.csv, run.log, ...)
    smoke/<run_id>/           # smoke-window per-run outputs
    run_index.csv             # run_id, run_dir, runtime_s, exit_code
    ablation_table.{csv,md,tex}   # the contribution table (one row per run; .tex drops PASS2/runtime, abort as "stops <time>, step n/total")
    gate_closure_foresight.{csv,md}  # s2_fc_no_gate_closure vs. s2_fc_ref per seed (+mean, min/max)
    reveal_verification.md        # s2_fc_ref_1_reveal_off vs. s2_fc_ref_1 KPI match (realistic mode)
    fallback_dependence.csv       # PASS2 dependence (+timing classification) across non-ablation/non-smoke runs
```

## Metric

The economic metric is the same KPI and normalization as the main comparison
(`aggregate_results.py`):

- **Cost advantage** = `total_potential_gross_profit_delta_eur` (EUR), the
  gross-profit advantage over the uncontrolled-charging reference S0.
- **Cost advantage [%]** = `100 × advantage / |ref_gross_profit_eur|`, normalized
  to the same cycling-inclusive S0 base as the comparison figure.
- **Delta vs. reference [%]** = `100 × (advantage / advantage_ref − 1)`, the
  change in advantage relative to the run's reference (see the runs table).

Aborted runs (e.g. `s3_no_fallback`) carry an **empty** advantage and delta — a
partial window is not extrapolated. For those runs the informative outputs are
the status, the abort step/total and abort time (Europe/Berlin), and the feasibility
diagnostics up to the abort. The abort time is the **first step without a feasible
solution** (one timestep after the last feasible step), and the abort position is reported
as `step <n>/<total>` reporting steps.

The table also reports, per run: `status` (completed/aborted), abort time/step/total,
PASS2 steps (reporting period and incl. warm-up), imbalance volume [kWh],
energy-band slack [kWh], clipping [kWh], and runtime. The `.tex` table omits the PASS2
(incl. warm-up) and runtime columns (kept in the `.csv`) and renders an abort in the status
column as `stops <date time>, step <n>/<total>`.

`fallback_dependence.py` is complementary: it scans **every** existing run with a
`step_diagnostics.csv` and reports PASS2 invocations **including the warm-up**
(the reporting-period KPI alone undercounts the fallback, since the cold-start
spin-up often relies on it), the first PASS2 timestamp, whether it falls in the
warm-up, and a "would not complete without fallback" flag. Sensitivity sweeps
retain only the batch manifest, so their rows use `pass2_fraction_pct > 0` and
are marked "reporting period only (lower bound)".

## Interpretation notes

- **Gate-closure binding (perfect foresight).** `s2_no_gate_closure` keeps the
  markets open until delivery, but under **perfect foresight** this changes nothing:
  the optimizer already knows every price, so being free to revise a position after
  its gate has closed adds no value. The delta vs. `ref_s2` is **0** (both reach the
  same advantage). Removing the gate-closure binding is therefore **not** an
  overestimate on its own — the overestimation only appears once decisions are made
  under forecast error (see the next point).
- **Gate-closure binding under forecast errors.** `s2_fc_no_gate_closure` vs.
  `s2_fc_ref` repeats this comparison under imperfect price foresight. Because the
  day-ahead auction reveal is on, a `mode = "none"` run can place day-ahead positions
  for a delivery interval **after** its auction result is already known, whereas the
  realistic reference must commit at the D-1 gate on the forecast. The difference to
  `s2_fc_ref` is therefore **value that cannot be realized** — it is look-ahead bias, not
  additional attainable value. Reported per seed pair and as the mean and min/max across
  seeds in `gate_closure_foresight.{csv,md}`; the perfect-foresight pair above stays its
  own row in the main table.
- **Market access.** `ref_s1` and `ref_s2` vs. `ref_s3` decompose how much of the
  full advantage comes from each market tier (DA, then +ID, then +FCR).
- **Imbalance fallback.** An aborted `s3_no_fallback` has **no monthly value**:
  the point is that the schedule does not complete without the fallback, i.e. the
  fallback is load-bearing for reliability, not for economics. Read it together
  with `fallback_dependence.csv`.

## Runtime estimates

Full February window with HiGHS: ~30–45 min per run (as in the main scenario
comparison), i.e. ~5.5–8 h for all eleven runs (five capability runs plus the six
`s2_fc_*` foresight runs); `s3_no_fallback` is shorter because it stops early. The 4-day
`--smoke` runs take a few minutes each.

## Results

Full February 2026 window, HiGHS, bidirectional band (regenerate with
`aggregate_ablation.py`). Advantage = gross-profit advantage over the uncontrolled-charging
reference S0; "[%]" normalizes to `|ref_gross_profit_eur|`; delta is relative to each run's
reference.

**Market access** — each market tier adds advantage, `ref_s1 < ref_s2 < ref_s3`:

| run | advantage [EUR] | advantage [%] | delta vs. `ref_s3` |
|-----|-----------------|---------------|--------------------|
| `ref_s1` (DA)        |  595.76 | 16.00 | −76.79 % |
| `ref_s2` (DA+ID)     | 1246.90 | 33.48 | −51.43 % |
| `ref_s3` (DA+ID+FCR) | 2567.09 | 68.94 | (reference) |

DA alone captures ≈ 23 % of the full advantage, +ID ≈ 49 %, +FCR the remainder.

**Gate-closure binding — perfect foresight vs. forecast errors.** Under perfect foresight
removing the binding changes nothing:

| run | advantage [EUR] | delta vs. `ref_s2` |
|-----|-----------------|--------------------|
| `ref_s2`             | 1246.90 | (reference) |
| `s2_no_gate_closure` | 1246.90 | **0.00 %** |

The overestimation appears **only under forecast errors**: with the day-ahead auction
reveal on, `s2_fc_no_gate_closure` can place DA positions after the auction result is
published, which `s2_fc_ref` cannot. Per seed pair (`gate_closure_foresight.csv`):

| seed pair | `s2_fc_ref` adv. [EUR] | `s2_fc_no_gate_closure` adv. [EUR] | look-ahead gain [EUR] | delta |
|-----------|------------------------|------------------------------------|-----------------------|-------|
| 1    | 742.59 | 1185.35 | +442.76 | +59.62 % |
| 2    | 775.35 | 1128.87 | +353.53 | +45.60 % |
| 3    | 729.10 | 1090.79 | +361.69 | +49.61 % |
| mean | 749.01 | 1135.01 | +385.99 | **+51.61 %** |
| min  | —      | 1090.79 | +353.53 | +45.60 % |
| max  | —      | 1185.35 | +442.76 | +59.62 % |

So ignoring gate closures overestimates the attainable advantage by ≈ 52 % on average
(≈ 386 EUR/month) — **look-ahead bias that cannot be realized**, not extra value. The
contrast with the 0 % perfect-foresight delta is the point: the overestimation is a
property of imperfect foresight plus unbound gate closures, not of the gate closures alone.

**Imbalance fallback.** `s3_no_fallback` aborts at the first PASS1 infeasibility
(`stops 2026-02-13 03:15, step 1166/2689`) and carries **no monthly value**: the schedule
does not complete without the fallback — it is load-bearing for reliability, not economics.

**Reveal verification.** `s2_fc_ref_1_reveal_off` reproduces `s2_fc_ref_1` exactly
(54 KPIs, max relative difference 0, `reveal_verification.md`), confirming that in realistic
mode the DA auction reveal changes no KPI — DA positions are committed at their D-1 gate
before the auction result is published.