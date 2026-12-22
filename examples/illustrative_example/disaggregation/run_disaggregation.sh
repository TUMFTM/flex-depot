#!/bin/bash
# ================================
# Individual-vehicle disaggregation check for the illustrative example.
# Decomposes the aggregate depot schedule over a 4-day excerpt of the monthly
# S3 run (results/illustrative_example/s3, window 2026-02-12 to 2026-02-16,
# end-exclusive) back into feasible per-vehicle charge/discharge profiles and
# verifies that their sum reproduces the aggregate net-power schedule step for
# step. The window is a genuine cut-out of the month, not a separate short run.
#
# Steps:
#   1) require the monthly S3 run (results/illustrative_example/s3)
#   2) disaggregate.py       -> per-vehicle profiles + tracking deviation (window)
#   3) band_diagnostics.py   -> band containment over the full month
#   4) plot_disaggregation.py-> the three-panel figure
# Fail fast: abort on the first failing step.
# ================================

set -u

# Go to the repository root (data paths in the TOMLs are repo-relative).
cd "$(dirname "$0")/../../.." || exit 1

# Pin the interpreter to THIS repo's venv (see run_all.sh for the rationale).
# A bare `python` fallback could silently run a different flex_dep_opt install,
# so fail fast if the venv is missing instead of guessing.
if [ -x ".venv/Scripts/python.exe" ]; then
    PY=".venv/Scripts/python.exe"          # Windows (Git Bash) venv layout
elif [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"                   # POSIX venv layout
else
    echo "ERROR: flex-depot venv interpreter not found under $PWD/.venv" >&2
    echo "Create it (python -m venv .venv && .venv/*/pip install -e .) or fix the path." >&2
    exit 1
fi

DISAGG_DIR="examples/illustrative_example/disaggregation"
S3_SETTINGS="examples/illustrative_example/settings_s3.toml"
S3_DIR="results/illustrative_example/s3"
WIN_START="2026-02-12"
WIN_END="2026-02-16"   # end-exclusive, local time

# 1) Require the monthly S3 run; the detail window is an excerpt of it.
if [ ! -f "$S3_DIR/dispatch.csv" ]; then
    echo "ERROR: monthly S3 run not found at $S3_DIR -- run run_all.sh (or the S3 scenario) first." >&2
    exit 1
fi
echo "[1/4] using S3 run at $S3_DIR (window $WIN_START..$WIN_END, end-exclusive)"

# 2) Disaggregate the window of the S3 schedule into per-vehicle profiles.
echo "[2/4] disaggregating ..."
"$PY" "$DISAGG_DIR/disaggregate.py" --run-dir "$S3_DIR" --settings "$S3_SETTINGS" \
    --start "$WIN_START" --end "$WIN_END" || exit 1

# 3) Band-containment diagnostics over the full month.
echo "[3/4] band diagnostics ..."
"$PY" "$DISAGG_DIR/band_diagnostics.py" --run-dir "$S3_DIR" || exit 1

# 4) Figure.
echo "[4/4] plotting ..."
"$PY" "$DISAGG_DIR/plot_disaggregation.py" || exit 1

echo "done."
