# Reliability analysis 

Preparation and tooling for a reliability / admissibility
diagnostics across **all** simulation configurations plus **two new market periods**
(March and April 2026). The table reports, per swept dimension: run completed,
imbalance-fallback (PASS2) frequency, energy-band slack, state clipping, and solve
time — **no economic figures**.

Everything here is **additive and self-contained**: no existing results, configs or
framework code were modified. New outputs land only under this folder.

## Workflow

```
verify data  ->  run the 4 new months  ->  extract diagnostics  ->  build reliability table
                 (+ optional disaggregation & economic cross-checks)
```

1. **Verify input coverage (no solve):**
   `python verify_data_coverage.py` — checks every input series covers each run's
   window + 48 h warm-up on a gap-free, duplicate-free UTC axis (incl. the
   2026-03-29 DST change) and prints the expected reporting-step counts.
2. **Run the four new months:** `run_feasibility.sh` / `.bat` (see `RUN_PLAN.md`).
3. **Extract per-run diagnostics:** `python extract_diagnostics.py` →
   `per_run_diagnostics.csv` (runs today on existing outputs; re-run after the new months).
4. **Build the table:** `python build_reliability_table.py` →
   `reliability_table.csv` + `.tex` (+ caption draft in `reliability_table_caption.txt`).
5. **Optional:** `run_disaggregation_feasibility.sh` + `summarize_disaggregation.py`
   (per-vehicle feasibility share); `internal_economic_sanity_check.py`
   (INTERNAL cost-reduction cross-check, not for the table).

All Python entry points assume the repo venv and `PYTHONPATH=src`, e.g.
`PYTHONPATH=src .venv/Scripts/python.exe examples/illustrative_example/feasibility/extract_diagnostics.py`.

## Further ex-post feasibility checks

Two additional checks read the committed S3/S4 dispatch (no re-solve) and write
their outputs next to the reliability table under
`results/illustrative_example/feasibility/`; both default to S3 and S4 (override
with `--runs LABEL=run_dir …`):

- **Reserve stress test** — tests whether a synthetic sustained full FCR activation held over a 15- and a 30-minute window would push the battery energy outside its hard band at any FCR-covered step.
  `python examples/illustrative_example/feasibility/stress_test_reserve.py`
- **Imbalance vs. FCR activation** — quantifies what share of the reported FCR activation energy is physically delivered by the depot versus compensated through the imbalance (reBAP) mechanism at fallback steps.
  `python examples/illustrative_example/feasibility/imbalance_vs_activation.py`

## Files

| File | Role |
|------|------|
| `inventory.csv` | every existing run: metadata, window, solver, code version, diagnostic availability |
| `configs/settings_s{3,4}_{mar,apr}.toml` | the four new month configs (S3/S4 × Mar/Apr) |
| `verify_data_coverage.py` | input-coverage + DST + reporting-step check (no solve) |
| `run_feasibility.sh` / `.bat` | launch the new month runs (skip-completed, select, bounded parallel) |
| `RUN_PLAN.md` | run table, exact commands, runtime estimates, order |
| `extract_diagnostics.py` → `per_run_diagnostics.csv` | one diagnostics row per run |
| `build_reliability_table.py` → `reliability_table.csv/.tex`, `reliability_table_caption.txt` | grouped reliability table |
| `run_disaggregation_feasibility.sh`/`.bat`, `summarize_disaggregation.py` → `disaggregation_feasibility.csv` | per-vehicle feasibility share |
| `internal_economic_sanity_check.py` → `internal_economic_sanity_check.csv` | INTERNAL economic cross-check |
| `stress_test_reserve.py` → `stress_test_{steps,summary}.csv`, `stress_test_table.tex` | ex-post reserve-deliverability stress test |
| `imbalance_vs_activation.py` → `imbalance_vs_activation_{events,summary}.csv`, `..._table.tex` | physical delivery vs. reBAP compensation of FCR activation |
| `REPORT.md` | findings, what remains to run, anomalies, open decisions |

**Generated outputs live under `results/illustrative_example/feasibility/`** (next to the
other analyses `sensitivity/`, `computational_requirements/`), not in this folder:
the per-run output directories `feasibility_s{3,4}_{mar,apr}/` (each with `dispatch.csv`,
`kpis.csv`, `step_diagnostics.csv`, `run_metadata.json`, `run.log`, …), plus the derived
`per_run_diagnostics.csv`, `reliability_table.csv`/`.tex`, `disaggregation_feasibility.csv`
and `internal_economic_sanity_check.csv`. The scripts here write there automatically.
This folder keeps only the tooling (scripts, `configs/`), the static `inventory.csv`
catalog, and the docs (`README.md`, `REPORT.md`, `RUN_PLAN.md`, `reliability_table_caption.txt`).

## Configs and the diff to the February base

The four new configs are **byte-for-byte identical** to the base `settings_s3.toml`
/ `settings_s4.toml` **except** `[simulation].start`, `[simulation].end` and
`[simulation].name` (verified by parsing both and comparing every other key):

| run | start | end | name |
|-----|-------|-----|------|
| `feasibility_s3_mar` | 2026-03-01 00:00 | 2026-04-01 00:00 | feasibility_s3_mar |
| `feasibility_s4_mar` | 2026-03-01 00:00 | 2026-04-01 00:00 | feasibility_s4_mar |
| `feasibility_s3_apr` | 2026-04-01 00:00 | 2026-05-01 00:00 | feasibility_s3_apr |
| `feasibility_s4_apr` | 2026-04-01 00:00 | 2026-05-01 00:00 | feasibility_s4_apr |

Unchanged (per the base scenario configuration): 48 h warm-up, HiGHS, DT-Cargo Fleet 3 "high home"
bidirectional band, gate closures (DA 12:00 D-1, ID −5 min, FCR 08:00 D-1), 48 h
MPC horizons, penalty weights, net-tariff settings. S4 keeps the same forecast-error
model (σ_DA = 12.5, σ_ID = 6.0 EUR/MWh, ρ = 0.944, **seed 1 DA / seed 2 ID**). All four
validate under the repo's pydantic model (`Settings.from_toml`) without solving.

## Data

**No data preparation or downloads are required.** The bundled input series already
cover **2026-01-01 … 2026-06-30** at 15-min resolution (prices/frequency on a UTC
axis, flexibility band / FCR on Europe/Berlin), so March and April — including the
48 h warm-up (from 2026-02-27) and the 48 h MPC look-ahead — are fully covered. The
synthetic ID3 series is the same file used for February, generated by
`scripts/generate_example_idc_prices.py` with the built-in **monthly** calibration
(same seed = 42); March/April simply read their own months of that file. `verify_data_coverage.py`
confirms gap-free, duplicate-free coverage across the 2026-03-29 spring-forward.

Expected reporting intervals (15-min, DST-aware): **March = 2972** (23-h day on
03-29), **April = 2880**; the framework writes one extra terminal-boundary dispatch
row (2973 / 2881), matching how February yields 2689.

## Conventions / caveats

- **`IMB` (imbalance) is the PASS2 reliability fallback, enabled in every scenario** —
  it is not a proactively traded market. The `markets` strings in `inventory.csv`
  list it for completeness; S1–S4 differ in the *traded* markets (DA / DA+ID / DA+ID+FCR).
- Environment for the new runs: git `v2.2.0-32-g90846f8` (`90846f8`), Python 3.12.0,
  Pyomo 6.9.5, HiGHS 1.15.1 — the same Python/Pyomo/solver as the existing runs, on
  a newer commit. See `REPORT.md` for the code-version status of the *existing* runs.
