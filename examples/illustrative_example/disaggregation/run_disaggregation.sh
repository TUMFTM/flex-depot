#!/bin/bash
# ================================
# Individual-vehicle disaggregation check for the illustrative example.
# Decomposes the aggregate depot schedule of the 4-day detail window
# (scenario S3 setup, results/illustrative_example/detail_4day) back into
# feasible per-vehicle charge/discharge profiles and verifies that their sum
# reproduces the aggregate net-power schedule step for step.
#
# Steps:
#   1) ensure the 4-day detail run exists (generate it if missing)
#   2) disaggregate.py       -> per-vehicle profiles + tracking deviation
#   3) band_diagnostics.py   -> band containment over the window and, if the
#                               full-month S3 run is present, over the month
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
QUICKSTART_TOML="src/flex_dep_opt/config/settings_quickstart.toml"
DETAIL_DIR="results/illustrative_example/detail_4day"
S3_DIR="results/illustrative_example/s3"

# 1) Ensure the 4-day detail run exists (it is the S3 setup over the detail window).
if [ ! -f "$DETAIL_DIR/dispatch.csv" ]; then
    echo "[1/4] detail run not found; generating $DETAIL_DIR ..."
    "$PY" -m flex_dep_opt run-sim  --config "$QUICKSTART_TOML" --run-dir "$DETAIL_DIR" || exit 1
    "$PY" -m flex_dep_opt run-post --config "$QUICKSTART_TOML" --run-dir "$DETAIL_DIR" || exit 1
else
    echo "[1/4] using existing detail run at $DETAIL_DIR"
fi

# 2) Disaggregate the aggregate schedule into per-vehicle profiles.
echo "[2/4] disaggregating ..."
"$PY" "$DISAGG_DIR/disaggregate.py" --run-dir "$DETAIL_DIR" || exit 1

# 3) Band-containment diagnostics over the window, and over the month if S3 exists.
echo "[3/4] band diagnostics ..."
"$PY" "$DISAGG_DIR/band_diagnostics.py" --run-dir "$DETAIL_DIR" || exit 1
if [ -f "$S3_DIR/dispatch.csv" ]; then
    "$PY" "$DISAGG_DIR/band_diagnostics.py" --run-dir "$S3_DIR" || exit 1
else
    echo "    (full-month S3 run not found; skipping the month-wide statistic)"
fi

# 4) Figure.
echo "[4/4] plotting ..."
"$PY" "$DISAGG_DIR/plot_disaggregation.py" || exit 1

echo "done."