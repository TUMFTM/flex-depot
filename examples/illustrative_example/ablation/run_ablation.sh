#!/bin/bash
# =============================================================================
# Flex-Depot illustrative example: capability ablation.
#
# Runs the reference scenarios (ref_s1 DA, ref_s2 DA+ID, ref_s3 DA+ID+FCR) and the
# ablation variants that each remove one capability on identical inputs:
#   s2_no_gate_closure  trading.mode="none"     (gate-closure binding removed)
#   s3_no_fallback      imbalance.enabled=false (PASS2 imbalance fallback removed)
# plus the gate-closure comparison under imperfect price foresight (3 seed pairs):
#   s2_fc_ref_<seed>              DA+ID forecast errors, mode="realistic"
#   s2_fc_no_gate_closure_<seed>  DA+ID forecast errors, mode="none"
#   s2_fc_ref_1_reveal_off        as s2_fc_ref_1 but DA auction reveal off (verification)
# Each run does run-sim + run-post into results/illustrative_example/ablation/<run_id>/
# with stdout/stderr in run.log, then aggregate_ablation.py + fallback_dependence.py.
# run_index.csv is MERGED (rows keyed by run_id), never truncated, so running a subset of
# scenarios never drops earlier runs; aggregate_ablation.py also discovers all run dirs.
#
# Fail fast on every run EXCEPT s3_no_fallback: that run is expected to stop at the
# first step where the market-balanced PASS1 is infeasible (a non-zero exit code is a
# valid result, not an error); it is logged and the batch continues, running run-post
# on the partial outputs. All other non-zero exits abort the batch.
#
# Usage:
#   bash run_ablation.sh                        # all runs, full Feb window
#   bash run_ablation.sh ref_s3 s3_no_fallback  # only the named run(s)
#   bash run_ablation.sh --force ref_s3         # re-run even if kpis.csv present
#   bash run_ablation.sh --smoke                # all runs on the 4-day smoke window
#
# run_id tokens: ref_s1 ref_s2 ref_s3 s2_no_gate_closure s3_no_fallback
#                s2_fc_ref_{1,2,3} s2_fc_no_gate_closure_{1,2,3} s2_fc_ref_1_reveal_off
# Expect ~30-45 min per full-window run with HiGHS; smoke runs a few minutes each.
# =============================================================================
set -u

cd "$(dirname "$0")/../../.." || exit 1   # repo root (configs use repo-relative data paths)

if [ -x ".venv/Scripts/python.exe" ]; then PY=".venv/Scripts/python.exe"
elif [ -x ".venv/bin/python" ];     then PY=".venv/bin/python"
else echo "ERROR: flex-depot venv interpreter not found under $PWD/.venv" >&2; exit 1; fi

ABL="examples/illustrative_example/ablation"
SMOKE=0
FORCE=0
SEL=""
while [ $# -gt 0 ]; do
    case "$1" in
        --smoke) SMOKE=1; shift;;
        --force) FORCE=1; shift;;
        -h|--help) sed -n '2,27p' "$0"; exit 0;;
        *) SEL="$SEL $1"; shift;;
    esac
done
[ -z "$SEL" ] && SEL="ref_s1 ref_s2 ref_s3 s2_no_gate_closure \
s2_fc_ref_1 s2_fc_no_gate_closure_1 s2_fc_ref_2 s2_fc_no_gate_closure_2 \
s2_fc_ref_3 s2_fc_no_gate_closure_3 s2_fc_ref_1_reveal_off s3_no_fallback"

if [ "$SMOKE" = "1" ]; then
    CFGDIR="$ABL/configs/smoke"
    OUT="results/illustrative_example/ablation/smoke"
else
    CFGDIR="$ABL/configs"
    OUT="results/illustrative_example/ablation"
fi
mkdir -p "$OUT"
INDEX="$OUT/run_index.csv"
# Merge, never truncate: keep the header, drop any prior row for this run_id, append the new
# one. A subset re-run therefore preserves the earlier runs' rows (and their runtimes).
[ -f "$INDEX" ] || echo "run_id,run_dir,runtime_s,exit_code" > "$INDEX"

index_put() {  # run_id run_dir runtime_s exit_code
    local tmp="$INDEX.tmp"
    grep -v "^$1," "$INDEX" > "$tmp" 2>/dev/null || true
    mv "$tmp" "$INDEX"
    echo "$1,$2,$3,$4" >> "$INDEX"
}

run_one() {
    local rid="$1"
    local cfg="$CFGDIR/$rid.toml"
    local dir="$OUT/$rid"
    if [ ! -f "$cfg" ]; then echo "ERROR: config $cfg missing." >&2; return 1; fi
    if [ "$FORCE" = "0" ] && [ -f "$dir/kpis.csv" ]; then
        echo "=== [$rid] already completed -- skipping (use --force to re-run) ==="
        index_put "$rid" "$dir" "" 0
        return 0
    fi
    mkdir -p "$dir"
    local log="$dir/run.log"
    echo "=== [$(date '+%F %T')] [$rid] starting -> $dir (log: $log) ==="
    local t0 t1 rc
    t0=$(date +%s)
    "$PY" -m flex_dep_opt run-sim --config "$cfg" --run-dir "$dir" > "$log" 2>&1
    rc=$?
    if [ "$rid" = "s3_no_fallback" ]; then
        if [ "$rc" -ne 0 ]; then
            echo "=== [$rid] run-sim stopped early (exit $rc) -- expected: PASS1 infeasible with the fallback off; continuing ==="
        fi
        if ! "$PY" -m flex_dep_opt run-post --config "$cfg" --run-dir "$dir" >> "$log" 2>&1; then
            echo "=== [$rid] run-post on partial outputs failed -- continuing ==="
        fi
    else
        if [ "$rc" -ne 0 ]; then
            echo "ERROR: [$rid] run-sim failed (exit $rc) -- aborting." >&2
            return 1
        fi
        if ! "$PY" -m flex_dep_opt run-post --config "$cfg" --run-dir "$dir" >> "$log" 2>&1; then
            echo "ERROR: [$rid] run-post failed -- aborting." >&2
            return 1
        fi
    fi
    t1=$(date +%s)
    index_put "$rid" "$dir" "$((t1 - t0))" "$rc"
    echo "=== [$rid] done (exit $rc) -> $dir in $((t1 - t0)) s ==="
    return 0
}

for rid in $SEL; do
    run_one "$rid" || { echo "Batch aborted before aggregation." >&2; exit 1; }
done

echo "=== Aggregating ablation table ==="
"$PY" "$ABL/aggregate_ablation.py" "$INDEX" || exit 1
"$PY" "$ABL/fallback_dependence.py" || exit 1