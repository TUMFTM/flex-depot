#!/bin/bash
# ================================
# Flex-Depot illustrative example: wholesale-reference (S0*) supplementary analysis.
# Re-expresses the uncontrolled-charging reference S0 against wholesale day-ahead
# prices (S0*) to separate the retail-vs-wholesale spread from the flexibility /
# multi-market value, and reproduces Figure 2 against that baseline for the appendix.
#
#   1. compute the wholesale reference and write comparison_s0star.csv
#   2. plot the appendix figure (identical layout to Figure 2, baseline relabeled S0*)
#
# Pure post-processing: reuses the existing S1-S4 run outputs, no MILP solve.
# Requires results/illustrative_example/ to be populated (run run_all first).
# All outputs land in results/illustrative_example/wholesale_reference/.
# ================================

set -u

# Go to the repository root (data paths are repo-relative)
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

BASE="examples/illustrative_example/wholesale_reference"

echo "=== [1/2] Computing wholesale reference (S0*) ==="
"$PY" "$BASE/compute_wholesale_reference.py" || exit 1

echo "=== [2/2] Plotting appendix figure ==="
"$PY" "$BASE/plot_wholesale.py" || exit 1

echo "=== Done -> results/illustrative_example/wholesale_reference/ ==="