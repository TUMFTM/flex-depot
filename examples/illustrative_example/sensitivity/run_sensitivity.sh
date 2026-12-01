#!/bin/bash
# ================================
# Flex-Depot illustrative example: sensitivity analysis.
# Takes scenario S3 (DA+ID+FCR, bidirectional, perfect foresight) as the baseline
# and varies one parameter at a time (efficiency eta, battery-cycling cost, DA and
# ID forecast-error level), then reports the relative change of the gross-profit
# advantage over the static-price reference S0.
#
#   1. (re)generate the override TOMLs from make_configs.py
#   2. run-batch over configs/ (default.toml = S3 is the deep-merge base)
#   3. aggregate the KPI manifest into relative-sensitivity series
#   4. plot the four-panel sensitivity figure
#
# ~45 runs x ~30-45 min with HiGHS (1-month window); run-batch parallelizes over
# all CPU cores (override with --jobs). All outputs land in
# results/illustrative_example/sensitivity/.
# ================================

set -u

# Go to the repository root (data paths in the TOMLs are repo-relative)
cd "$(dirname "$0")/../../.." || exit 1

# Pin the interpreter to THIS repo's venv (see run_all.sh for the rationale).
if [ -x ".venv/Scripts/python.exe" ]; then
    PY=".venv/Scripts/python.exe"          # Windows (Git Bash) venv layout
elif [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"                   # POSIX venv layout
else
    echo "ERROR: flex-depot venv interpreter not found under $PWD/.venv" >&2
    exit 1
fi

CONFIGS="examples/illustrative_example/sensitivity/configs"
OUT="results/illustrative_example/sensitivity"
MANIFEST="$OUT/manifest.csv"
mkdir -p "$OUT"

echo "=== [1/4] Generating sensitivity configs ==="
"$PY" examples/illustrative_example/sensitivity/make_configs.py || exit 1

echo "=== [2/4] Running batch (expect several hours with HiGHS) ==="
"$PY" -m flex_dep_opt run-batch "$CONFIGS" --manifest "$MANIFEST" || exit 1

echo "=== [3/4] Aggregating relative sensitivities ==="
"$PY" examples/illustrative_example/sensitivity/aggregate_sensitivity.py "$MANIFEST" || exit 1

echo "=== [4/4] Plotting sensitivity figure ==="
"$PY" examples/illustrative_example/sensitivity/plot_sensitivity.py "$OUT/sensitivity.csv" || exit 1

echo "=== Done -> $OUT ==="
