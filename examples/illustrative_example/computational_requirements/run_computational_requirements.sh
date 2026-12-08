#!/bin/bash
# ================================
# Flex-Depot illustrative example: computational requirements and scalability.
# Runs the horizon sweep (S2/S3) and the flexibility-scaling sweep (S3) on the
# quick-start window, then plots the two-panel figure.
#
#   1. horizon sweep   (per-step runtime/model size vs. MPC horizon)
#   2. flexibility scaling (per-step runtime/model size/FCR integer range vs. k)
#   3. plot the computational-requirements figure
#
# Timings are hardware-dependent; run on an otherwise idle machine and keep the
# runs sequential (the sweep scripts default to --parallel 1). Gurobi runs are
# skipped automatically when no license is available. All outputs land in
# results/illustrative_example/computational_requirements/.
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

CR="examples/illustrative_example/computational_requirements"

echo "=== [1/3] Horizon sweep (S2, S3) ==="
"$PY" "$CR/run_horizon_sweep.py" || exit 1

echo "=== [2/3] Flexibility scaling (S3) ==="
"$PY" "$CR/run_flexibility_scaling.py" || exit 1

echo "=== [3/3] Plotting computational-requirements figure ==="
"$PY" "$CR/plot_computational_requirements.py" || exit 1

echo "=== Done -> results/illustrative_example/computational_requirements/ ==="