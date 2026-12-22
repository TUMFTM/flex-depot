#!/bin/bash
# =============================================================================
# Reliability analysis -- launch the prepared runs.
#
# Default set = the four NEW month runs (S3/S4 x March/April 2026, HiGHS, ~35-40
# min each). Each run writes to results/illustrative_example/feasibility/<run_id>/ with a run.log; an
# already-completed run (kpis.csv present) is skipped. After the runs it rebuilds the
# reliability table automatically (extract_diagnostics.py + build_reliability_table.py);
# runs from other runners that are not present yet are reported as pending/not available.
#
# Usage (from anywhere):
#   bash run_feasibility.sh                     # all four month runs, sequential
#   bash run_feasibility.sh s3_mar s4_apr       # only the named run(s)
#   bash run_feasibility.sh --jobs 2            # all four, <=2 in parallel
#   bash run_feasibility.sh --force s3_mar      # re-run even if already completed
#
# run_id tokens: s3_mar s4_mar s3_apr s4_apr  (prefix "feasibility_" is implied)
#
# NOTE: each HiGHS run uses 8 solver threads; keep --jobs small (2 recommended on
# a 20-logical-core machine) to avoid oversubscription. See RUN_PLAN.md.
# =============================================================================
set -u

cd "$(dirname "$0")/../../.." || exit 1   # repo root (configs use repo-relative data paths)

if [ -x ".venv/Scripts/python.exe" ]; then PY=".venv/Scripts/python.exe"
elif [ -x ".venv/bin/python" ];     then PY=".venv/bin/python"
else echo "ERROR: flex-depot venv interpreter not found under $PWD/.venv" >&2; exit 1; fi

FEAS="examples/illustrative_example/feasibility"            # configs + scripts
RESFEAS="results/illustrative_example/feasibility"          # run outputs (like sensitivity/, computational_requirements/)
ALL="s3_mar s4_mar s3_apr s4_apr"

JOBS=1
FORCE=0
SEL=""
while [ $# -gt 0 ]; do
    case "$1" in
        --jobs) JOBS="$2"; shift 2;;
        --jobs=*) JOBS="${1#*=}"; shift;;
        --force) FORCE=1; shift;;
        -h|--help) sed -n '2,20p' "$0"; exit 0;;
        *) SEL="$SEL $1"; shift;;
    esac
done
[ -z "$SEL" ] && SEL="$ALL"

run_one() {
    local tok="$1"
    local rid="feasibility_${tok}"
    local cfg="$FEAS/configs/settings_${tok}.toml"
    local dir="$RESFEAS/$rid"
    if [ ! -f "$cfg" ]; then echo "SKIP $rid: config $cfg missing" >&2; return 1; fi
    if [ "$FORCE" = "0" ] && [ -f "$dir/kpis.csv" ]; then
        echo "=== [$rid] already completed ($dir/kpis.csv exists) -- skipping ==="; return 0
    fi
    mkdir -p "$dir"
    local log="$dir/run.log"
    echo "=== [$(date '+%F %T')] [$rid] starting -> $dir (log: $log) ==="
    {
        echo "# $rid  $(date '+%F %T')"
        "$PY" -m flex_dep_opt run-sim  --config "$cfg" --run-dir "$dir" && \
        "$PY" -m flex_dep_opt run-post --config "$cfg" --run-dir "$dir"
    } >"$log" 2>&1
    local rc=$?
    if [ $rc -ne 0 ]; then
        echo "=== [$rid] FAILED (rc=$rc) -- see $log (likely infeasibility/timeout; diagnostics still extracted) ==="
    else
        echo "=== [$rid] done -> $dir ==="
    fi
    return $rc
}

echo "Selected runs:$SEL   (jobs=$JOBS, force=$FORCE)"
if [ "$JOBS" -le 1 ]; then
    for tok in $SEL; do run_one "$tok"; done
else
    # bounded parallelism
    pids=""
    n=0
    for tok in $SEL; do
        run_one "$tok" &
        pids="$pids $!"
        n=$((n+1))
        if [ $((n % JOBS)) -eq 0 ]; then wait; fi
    done
    wait
fi

echo ""
echo "All selected runs processed. Building the reliability table (runs from other"
echo "runners that are not present yet are reported as pending/not available) ..."
"$PY" "$FEAS/extract_diagnostics.py" || exit 1
"$PY" "$FEAS/build_reliability_table.py" || exit 1