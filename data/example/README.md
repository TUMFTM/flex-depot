# Example data

Bundled input data for the quick-start example and the illustrative example
(S1-S4). All series cover **2026-01-01 to 2026-06-30** (German market time) at
15-min resolution unless noted otherwise. The files double as format
references for the expected input schemas (see "Input data formats" in the
repository README).

## Provenance

| File(s) | Content | Source |
|---------|---------|--------|
| `prices/prices_DA_example.csv` | Day-ahead auction prices, German bidding zone (DE-LU), 15-min products | market results of EPEX SPOT, retrieved via [Energy-Charts](https://www.energy-charts.info/) (Fraunhofer ISE) |
| `prices/prices_IDC_example.csv` | Continuous intraday index prices (ID3), German bidding zone, 15-min products | **synthetic**: the bundled day-ahead series plus a synthetic, mean-reverting intraday deviation, reproducible with `scripts/generate_example_idc_prices.py`; the deviation's parameters are calibrated against aggregate statistics of a real DE-LU ID3-minus-DA spread (see note below) |
| `prices/prices_reBAPpos_example.csv`, `prices_reBAPneg_example.csv` | Imbalance settlement prices (reBAP), positive/negative | German TSOs (netztransparenz.de) |
| `prices/prices_FCR_example.xlsx` | FCR capacity auction results (4 h products), unmodified tender-result export | German TSOs (regelleistung.net) |
| `frequency/frequency_example.csv` | Grid frequency of the Continental European synchronous area: 1 Hz measurements aggregated to 15-min statistics, including the normalized FCR droop signal (`FREQ_DROOP_MEAN`) derived per the droop parameters of the example config | German TSOs (netztransparenz.de) |
| `flexibility/vb_bounds_example.csv` (bidirectional / V2G) and `flexibility/vb_bounds_example_uni.csv` (unidirectional) | Depot-level virtual-battery flexibility bands (power/energy bounds, reference driving energy) of an electrified truck fleet | aggregated from public truck-fleet data ([TUMFTM/truck_fleet_electrification](https://github.com/TUMFTM/truck_fleet_electrification)) via the method of Park et al.; fully reproducible with `scripts/generate_example_vb_bounds.py` — see `flexibility/source/README.md` for source data, parameters, and provenance |

All price series except the intraday (ID3) one are real, unmodified market
outcomes; the only processing applied to those CSVs is reformatting to the
`time,price` schema and unit conversion to **EUR/kWh** (divide published
EUR/MWh values by 1000).

The intraday series `prices_IDC_example.csv` is **synthetic**. The real DE-LU
ID3 market results (EPEX SPOT) are licensed for research and teaching use but
**must not be redistributed**, so they cannot be bundled here. Real intraday
prices track the day-ahead price closely (correlation ~0.9) with a smaller,
mean-reverting deviation, so the synthetic series is built as

    price_ID(t) = price_DA(t) + spread(t)

where `price_DA` is the bundled day-ahead series and `spread` is a fresh draw
from a mean-reverting (AR(1)) process whose parameters are calibrated against
aggregate statistics of a real ID3-minus-DA spread (level, volatility,
autocorrelation, spike and negative-price frequency). The result matches the
real intraday series *statistically* — level, volatility, day-ahead
correlation, negative-price frequency — but is **not** a copy, perturbed or
otherwise, of any real intraday price path. Regenerate it with
`python scripts/generate_example_idc_prices.py`.

To reproduce results against real intraday prices, obtain the ID3 series
directly from the original source (e.g. [Energy-Charts](https://www.energy-charts.info/),
Fraunhofer ISE) under its terms and place it at
`data/example/prices/prices_IDC_example_real.csv` (git-ignored).

## Terms of use

These files are included solely to make the bundled examples runnable and to
document the expected input formats. Rights to the underlying market results
remain with their originators (EPEX SPOT SE and the German transmission
system operators). For any use beyond running the bundled examples — in
particular redistribution or commercial use — obtain the data directly from
the original sources under their respective terms.
