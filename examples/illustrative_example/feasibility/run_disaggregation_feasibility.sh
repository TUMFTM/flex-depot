#!/bin/bash
# =============================================================================
# Apply the individual-vehicle disaggregation / feasibility check
# to the NEW month runs (S3/S4 x Mar/Apr), AFTER they have been simulated.
#
#   * band_diagnostics.py  -- solver-FREE month-wide band containment. The
#       Park-et-al. aggregation guarantees that any in-band aggregate trajectory
#       disaggregates into feasible per-vehicle schedules, so the in-band share
#       is the headline "share of feasible vehicle trajectories". Cheap; always run.
#   * disaggregate.py      -- explicit per-vehicle LP (SOLVER). Reconstructs a
#       concrete feasible per-vehicle dispatch over the WHOLE run window. For a
#       one-month run this is a large LP and may take a while; enabled only with
#       the --explicit flag.
#
# Outputs land in feasibility/disaggregation/<run_id>/. Then run
# summarize_disaggregation.py to collect feasibility/disaggregation_feasibility.csv.
#
# Usage (from anywhere):
#   bash run_disaggregation_feasibility.sh            # band containment only (fast)
#   bash run_disaggregation_feasibility.sh --explicit # + explicit per-vehicle LP (slow)
# =============================================================================
set -u

cd "$(dirname "$0")/../../.." || exit 1   # repo root

if [ -x ".venv/Scripts/python.exe" ]; then PY=".venv/Scripts/python.exe"
elif [ -x ".venv/bin/python" ];     then PY=".venv/bin/python"
else echo "ERROR: flex-depot venv interpreter not found under $PWD/.venv" >&2; exit 1; fi

EXPLICIT=0
[ "${1:-}" = "--explicit" ] && EXPLICIT=1

FEAS="examples/illustrative_example/feasibility"
DIS="examples/illustrative_example/disaggregation"

for RID in feasibility_s3_mar feasibility_s4_mar feasibility_s3_apr feasibility_s4_apr; do
    RUN_DIR="results/illustrative_example/feasibility/$RID"
    OUT_DIR="results/illustrative_example/feasibility/disaggregation/$RID"
    CFG="$FEAS/configs/settings_${RID#feasibility_}.toml"
    if [ ! -f "$RUN_DIR/dispatch.csv" ]; then
        echo "=== [$RID] run not found at $RUN_DIR -- skipping (simulate it first) ==="
        continue
    fi
    mkdir -p "$OUT_DIR"
    echo "=== [$RID] month-wide band containment (solver-free) ==="
    "$PY" "$DIS/band_diagnostics.py" --run-dir "$RUN_DIR" --output-dir "$OUT_DIR" || exit 1
    if [ "$EXPLICIT" = "1" ]; then
        echo "=== [$RID] explicit per-vehicle disaggregation LP (slow) ==="
        "$PY" "$DIS/disaggregate.py" --run-dir "$RUN_DIR" --settings "$CFG" --output-dir "$OUT_DIR" --case bidi || exit 1
    fi
done

echo "=== collecting summary ==="
"$PY" "$FEAS/summarize_disaggregation.py" || exit 1
echo "done."