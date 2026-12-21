# FCR throughput verification

Checks the hidden-FCR cycling-throughput approximation used in the optimization and
the reported metrics against the true second-by-second throughput reconstructed from
the 1 Hz grid-frequency activation.

## Background

For an interval with committed FCR capacity `x`, the model adds an extra
charge/discharge throughput

    extra_approx = max(mean|droop| - |mean droop|, 0) * x * dt,

which does **not** depend on the scheduled power. The true grid-side throughput is the
integral of the absolute physical power over the sub-interval trajectory
`p(τ) = p_spot - droop(τ) * x`:

    extra_exact = ( mean_k |p_spot - droop_k * x| - |p_net| ) * dt.

When the schedule `p_spot` is near zero (pure FCR) the two agree exactly; when the
schedule is far from zero the battery stays one-directional and the activation adds
little real throughput, so the approximation overestimates. The script quantifies this
difference, the resulting cycling-cost difference, and the intra-interval efficiency
effect on the energy-state trajectory.

## Inputs

1. **Droop-quantile table** — per-15-min sorted quantiles of the normalized FCR
   activation, produced from the 1 Hz series by `droop_quantiles.py` in the
   `netztransparenz-crawler` repository:

   ```
   python droop_quantiles.py --start 2026-01-29 --end 2026-03-01 --out output/ --quantiles 256
   ```

   The mean over the midpoint quantiles reproduces the aggregated
   `FREQ_DROOP_MEAN` / `FREQ_DROOP_ABS_MEAN` used elsewhere (the script prints the
   reconstruction error as a check).

2. **Existing run outputs** — `dispatch.csv` and `kpis.csv` under
   `results/illustrative_example/<scenario>` for S3 and S4. No re-simulation is needed;
   the schedule (`p_spot = p_net - p_droop`) and committed capacity are read from the
   realized dispatch.

## Run

```
python examples/illustrative_example/fcr_throughput/verify_fcr_throughput.py \
    --quantiles-file path/to/droop_quantiles_2026-01-29_2026-03-01.csv
```

Writes `results/illustrative_example/fcr_throughput/fcr_throughput_verification.{csv,tex}`
with, per scenario: the approximate and exact extra throughput, the overestimate
(kWh and %), the cycling-cost difference (absolute and as a share of gross profit),
and the maximum accumulated energy-state drift. `kpi_hidden_cost_eur` cross-checks the
approximation against the value reported in `kpis.csv` (`cycling_cost_hidden_fcr_eur`).