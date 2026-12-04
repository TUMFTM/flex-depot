# Wholesale-reference (S0\*) supplementary analysis

This supplementary analysis addresses the comparability of the static-tariff
reference **S0** with optimized market-based operation (Reviewer 2, Comment 9).

The main-text reference S0 values the fleet's uncontrolled charging at a **flat
retail procurement tariff** (0.1142 €/kWh). A flat retail tariff bundles a
supplier margin and risk premium, so the headline reductions in Figure 2 mix two
effects: the **retail-vs-wholesale spread** (disintermediation) and the actual
**flexibility / multi-market value**.

To separate them, this analysis re-expresses the *same* uncontrolled-charging
reference against **wholesale day-ahead prices** (**S0\***) and reproduces
Figure 2 against that baseline for the appendix.

## Why this is pure post-processing (no re-run)

* The optimized scenarios **S1–S4 do not depend on the reference** — S0 is
  computed in post-processing. Their market cash flows (and hence
  `total_energy_cost_eur`) are carried over from `comparison.csv` unchanged.
* `Ref_driving_energy_kWh` is already a time-resolved, grid-side uncontrolled
  charging profile (energy spread uniformly over each vehicle's dwell window,
  see `scripts/generate_example_vb_bounds.py`). S0\* values that very profile at
  the realized day-ahead price instead of the flat tariff:

  ```
  S0  reference energy cost : sum_t  pi^static * E_ref_t
  S0* reference energy cost : sum_t  pi^DA_t    * E_ref_t
  ```

  The reference battery-cycling term (`c_cyc * sum_t E_ref_t`) is identical for
  S0 and S0\* and is carried over unchanged.

No MILP solve is required; the analysis depends only on the existing S1–S4 run
outputs plus `data/example/prices/prices_DA_example.csv`.

## Run

```bash
# from the repository root, after the main runs exist in results/illustrative_example/
python examples/illustrative_example/wholesale_reference/compute_wholesale_reference.py
python examples/illustrative_example/wholesale_reference/plot_wholesale.py
# or:  run_wholesale.bat  (Windows)  /  ./run_wholesale.sh  (Linux/macOS)
```

## Outputs (`results/illustrative_example/wholesale_reference/`)

* `comparison_s0star.csv` — same schema as `comparison.csv`, with the
  S0-dependent columns recomputed against S0\*.
* `figures/comparison_s0star.{pdf,svg,png}` — appendix figure, identical layout
  to Figure 2 (reuses `plot_comparison.build_figure`), reference relabeled S0\*.

The figure layout is shared with the main comparison figure; only the reference
baseline label differs, guaranteeing visual parity with Figure 2.