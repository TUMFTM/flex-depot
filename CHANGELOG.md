# Changelog

All notable changes to FLEX-DEPOT are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Each released version is archived on Zenodo (concept DOI
[10.5281/zenodo.21529546](https://doi.org/10.5281/zenodo.21529546)).

## [Unreleased]

## [2.4.0] - 2026-12-25

### Added

- FCR throughput postprocessing and a throughput-approximation validation
  (`examples/illustrative_example/fcr_throughput/verify_fcr_throughput.py`):
  verifies the intra-interval energy throughput implied by droop activation.
- Reserve stress test (`examples/illustrative_example/feasibility/stress_test_reserve.py`):
  probes how far the energy-reserve headroom protects against unforeseen FCR
  activation.
- Imbalance-vs-activation analysis
  (`examples/illustrative_example/feasibility/imbalance_vs_activation.py`):
  splits settled energy into the share compensated as FCR activation versus the
  share settled at imbalance (reBAP) prices.
- Fallback-provenance reporting: per-step solver outcome (`pass1_termination`)
  recorded through the MPC loop, and a fallback-event table
  (`examples/illustrative_example/feasibility/build_fallback_events.py`,
  `extract_diagnostics.py`) that traces why each imbalance fallback occurred
  (infeasibility versus a time limit or a numerical failure).
- Forecast diagnostics script
  (`examples/illustrative_example/sensitivity/forecast_diagnostics.py`) with
  accompanying tests.
- Efficiency sensitivity analysis: round-trip-efficiency sweep configs
  (`eta_090`…`eta_100`) and matching example virtual-battery flexibility bands.
- Reserve-headroom intrusion diagnostics: the soft FCR energy reserve now
  exports its own `reserve_slack_up/dn_kwh` dispatch columns and KPIs
  (`reserve_slack_steps`, `reserve_slack_kwh`, `reserve_slack_kwh_max`), split
  from the energy-band slack so a buffer intrusion (E stays inside the physical
  band) is distinguished from a band violation (E leaves the band).
- Binary variables included in the computational-size reporting.

### Changed

- FCR energy reserve is now efficiency-aware: the headroom carved out of the
  battery-side state is scaled per end (`eta_c · r` below the upper band for a
  charging down-activation, `r / eta_d` above the lower band for a discharging
  up-activation) instead of a single grid-side `r`.
- Solver-outcome handling reworked: a dedicated `SolveNotAccepted` exception
  carries the solver status and termination condition, and the model is solved
  without auto-loading the solution so an infeasible first pass is reported as
  such rather than masked as a generic error.
- Illustrative-example README restructured; documentation of the publication
  analyses expanded; reserve stress test and imbalance-vs-activation moved out of
  the main illustrative walkthrough.
- Detail and comparison plots refined: transaction fees clarified in the
  comparison-plot legend, detail-plot legend/zoom-window and figure naming
  updated, quickstart figure renamed.
- TeX/table generation updated for month runtimes, ablation outputs, and the
  reliability table.
- Golden/expected KPIs refreshed to reflect the model and analysis changes above.
- Code Ocean capsule link updated.

### Fixed

- End-exclusive simulation window: the realized/forecast price slices and the
  FCR-product slice now use a strict `< end` boundary, so the terminal timestamp
  is no longer dispatched and settled as an extra interval (root-cause fix for
  spurious terminal-step fallbacks).
- Ruff formatting in the reserve stress test and a unit-test bug fix.

## [2.3.0] - 2026-12-15

### Added

- Infeasibility clipping is recorded and settled at imbalance (reBAP) prices,
  with per-step dispatch diagnostics (`dispatch.csv`) exported for inspection.
- Sensitivity analysis example (`examples/illustrative_example/sensitivity/`):
  batch-driven parameter sweeps with a tornado-plot visualization.
- Disaggregation example (`examples/illustrative_example/disaggregation/`):
  projects aggregated depot flexibility back onto individual vehicle sessions
  for the quick-start scenario.
- Feasibility/reliability analysis
  (`examples/illustrative_example/feasibility/`): per-scenario feasibility
  diagnostics across additional monthly windows.
- Computational-requirements analysis
  (`examples/illustrative_example/computational_requirements/`): horizon-sweep
  and flexibility-scaling runtime benchmarks.
- Wholesale-reference comparison
  (`examples/illustrative_example/wholesale_reference/`).
- Capability ablation example (`examples/illustrative_example/ablation/`).

### Changed

- FCR: hard power headroom. In every FCR-covered step the spot position plus or
  minus the full reserve capacity must stay within the power band and the
  grid-connection limit.
- FCR: in FCR-covered steps the physical flow direction (charge/discharge and
  billable grid import) has its own binary, so activation may reverse the
  direction of the spot position.
- FCR: the absolute-activation statistic (`FREQ_DROOP_ABS_MEAN`) is masked
  beyond the frequency horizon, like the signed activation.
- Synthetic intraday price generation reworked; the bundled example intraday
  price series was regenerated accordingly.
- Terminology and notation harmonized across the illustrative-example scripts
  and plots (e.g. `γ` in place of `k`).
- Detail and disaggregation plots annotate the reference peak
  (= grid-connection limit).
- Architecture and control-workflow diagrams refreshed to the current module
  layout.
- Citation metadata, Code Ocean link, and aggregation-pipeline preprint DOI
  updated.

### Fixed

- Information (foresight) leak in the rolling-horizon MPC.
- Gurobi and HiGHS no longer share a process in the computational-requirements
  runners, avoiding solver interference.
- Pinned `highspy` to 1.15.1 so the regression-test golden KPIs stay
  reproducible.
- Various CI and regression-test stabilizations.

## [2.2.0] - 2026-11-06

### Added

- Grid fee (Netzentgelte) component: energy- and peak-power-based network
  tariffs integrated into the market/cost layer (`market/grid_fees.py`).
- Peak shaving as an explicit, editable operating mode; when disabled, the
  scenario comparison is based on a common peak-power grid fee across scenarios.
- Battery cycling cost `c_cyc` carried through postprocessing metrics, the
  scenario comparison plot, and `aggregate_results`.

### Changed

- Reference peak power corrected to 1400 kW in the illustrative example.
- Example flexibility bands and generator helper script updated to track the
  upstream fix in the flex-depot virtual-battery repository.
- Golden/expected KPIs refreshed to reflect the grid-fee, cycling-cost, and
  flexibility-band changes above.

### Fixed

- Imbalance (IMB) sign bug in postprocessing.
- Missing FCR cycling-cost term in postprocessing.

## [2.1.0] - 2026-10-26

Reproducibility & Python API release.

### Added

- Public Python API namespace with a stable surface
  (`simulate`, `evaluate`, `load_inputs`, `run_batch`, `Settings`,
  `SimulationResult`, `SimulationError`, `Evaluation`) and explicit `__all__`.
- Reproducible example pipeline: illustrative unidirectional scenarios S1–S4,
  AR(1) forecast-error generation, and a reproducible generator for the example
  virtual-battery flexibility bands.
- "Warm-up" lead-in to compute the initial day-ahead schedule, eliminating the
  second optimization pass under perfect foresight.
- Runnable Python API example and an extended README, including an
  auto-generated settings/parameter reference.
- `Settings.from_toml` / `from_dict` with per-field descriptions; strict
  (validated) settings model.
- Explicit `SimulationError`, simulation-result loading, and improved batch
  handling.

### Changed

- Minimum supported Python raised to 3.11 (resolves `tomllib` issues on 3.10).
- Modularized logger, evaluation, simulation results, and input handling into
  dedicated modules; renamed `run_mpc` to `simulate` for clarity.
- Switched runtime diagnostics from `print` to the `logging` framework.
- ~~FCR model refined: hard power constraint added, symmetric capacity
  calculation and charge/discharge exclusivity fixed.~~ Reverted before
  release, see [Unreleased].

### Fixed

- Several CI and interpreter-selection bugs affecting the quickstart and
  example scenarios.

## [2.0.1] - 2026-07-29

### Changed

- Zenodo DOI and citation metadata updates; quickstart grid-limit adjustment.

### Added

- `CONTRIBUTING.md`.
- Additional tests: arbitrage, efficiency, and flex-band feasibility.

## [2.0.0] - 2026-07-24

### Added

- FCR activation cashflow objective term (`obj_fcr_activation_cashflow`),
  settling FCR droop energy.
- Zenodo DOI, project logo, and architecture/workflow diagrams.
- IO-layer separation for FCR inputs and other market data.

### Changed

- Virtual arbitrage disabled by default.
- Architecture and postprocessing (`aggregate_results`) reworked.

## [1.0.0] - 2026-02-18

### Added

- Initial public release: rolling-horizon MPC optimization framework for
  energy-flexibility commercialization in logistics depots with electric trucks.

[Unreleased]: https://github.com/TUMFTM/flex-depot/compare/v2.4.0...HEAD
[2.4.0]: https://github.com/TUMFTM/flex-depot/compare/v2.3.0...v2.4.0
[2.3.0]: https://github.com/TUMFTM/flex-depot/compare/v2.2.0...v2.3.0
[2.2.0]: https://github.com/TUMFTM/flex-depot/compare/v2.1.0...v2.2.0
[2.1.0]: https://github.com/TUMFTM/flex-depot/compare/v2.0.1...v2.1.0
[2.0.1]: https://github.com/TUMFTM/flex-depot/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/TUMFTM/flex-depot/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/TUMFTM/flex-depot/releases/tag/v1.0.0
