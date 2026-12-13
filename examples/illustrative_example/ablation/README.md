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
| **Gate-closure binding** | `trading.mode = "none"` (markets stay open until delivery, no gate closures bind positions) | `ref_s2` | the (non-realizable) value of ignoring gate closures |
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
those four days (see "Expected results").

## Layout

```
ablation/
├── make_configs.py           # single source of truth: generates configs/ + configs/smoke/
├── configs/                  # generated full-window configs (committed; guarded by a test)
│   ├── ref_s1.toml ref_s2.toml ref_s3.toml
│   ├── s2_no_gate_closure.toml s3_no_fallback.toml
│   └── smoke/                #   same runs on the 4-day quick-start window
├── aggregate_ablation.py     # run_index.csv -> ablation_table.{csv,md,tex}
├── fallback_dependence.py    # PASS2 dependence across all existing runs -> fallback_dependence.csv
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
    ablation_table.{csv,md,tex}   # the contribution table (one row per run)
    fallback_dependence.csv       # PASS2 dependence across all existing runs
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
the status, the abort step and abort time (Europe/Berlin), and the feasibility
diagnostics up to the abort.

The table also reports, per run: `status` (completed/aborted), abort time/step,
PASS2 steps (reporting period and incl. warm-up), imbalance volume [kWh],
energy-band slack [kWh], clipping [kWh], and runtime.

`fallback_dependence.py` is complementary: it scans **every** existing run with a
`step_diagnostics.csv` and reports PASS2 invocations **including the warm-up**
(the reporting-period KPI alone undercounts the fallback, since the cold-start
spin-up often relies on it), the first PASS2 timestamp, whether it falls in the
warm-up, and a "would not complete without fallback" flag. Sensitivity sweeps
retain only the batch manifest, so their rows use `pass2_fraction_pct > 0` and
are marked "reporting period only (lower bound)".

## Interpretation notes

- **Gate-closure binding.** `s2_no_gate_closure` keeps the markets open until
  delivery, so its advantage is an **upper bound that is not realizable** under
  real gate closures. A positive delta vs. `ref_s2` therefore measures how much a
  model *without* gate-closure constraints would **overestimate** the attainable
  value — it is the cost of operating under real market timing, not extra value.
- **Market access.** `ref_s1` and `ref_s2` vs. `ref_s3` decompose how much of the
  full advantage comes from each market tier (DA, then +ID, then +FCR).
- **Imbalance fallback.** An aborted `s3_no_fallback` has **no monthly value**:
  the point is that the schedule does not complete without the fallback, i.e. the
  fallback is load-bearing for reliability, not for economics. Read it together
  with `fallback_dependence.csv`.

## Runtime estimates

Full February window with HiGHS: ~30–45 min per run (as in the main scenario
comparison), i.e. ~2.5–3.5 h for all five runs; `s3_no_fallback` is shorter
because it stops early. The 4-day `--smoke` runs take a few minutes each.

## Expected results

_To be filled in after the full-month runs (regenerate with
`aggregate_ablation.py`). The qualitative expectations are: `ref_s1 < ref_s2 <
ref_s3` in advantage; `s2_no_gate_closure` ≥ `ref_s2` (non-realizable
overestimate); `s3_no_fallback` aborts at the first PASS1 infeasibility with no
monthly value._