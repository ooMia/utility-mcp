#!/usr/bin/env bash
# TB-002: Interleaved worker scheduling comparison on one source state.
set -euo pipefail

readonly -a CONDITIONS=(0:no 2:load 2:loadscope 2:worksteal 3:load 3:loadscope 3:worksteal)
readonly ROUNDS=${#CONDITIONS[@]}
readonly EXPECTED_PASSED=41

if [[ $# -ne 1 || ! "$1" =~ ^PERF-[0-9]{3,}$ ]]; then
    echo "Usage: bash TB-002.sh PERF-NNN" >&2
    exit 2
fi

experiment_id="$1"
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
script_id="$(basename -- "${BASH_SOURCE[0]}" .sh)"
repo_root="$(git -C "$script_dir" rev-parse --show-toplevel)"
log_dir="$script_dir/../logs/$experiment_id"
mkdir -p -- "$log_dir"
log_file="$(mktemp --suffix=.log "$log_dir/$script_id-standalone-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")"

cd -- "$repo_root"
# Keep the command's test selection and scheduling options explicit.
export PYTEST_ADDOPTS=""

source_snapshot() {
    git rev-parse HEAD
    git ls-files -z --cached --others --exclude-standard -- src tests pyproject.toml uv.lock |
        sort -zu | xargs -0 -r sha256sum
    sha256sum "$script_dir/$script_id.sh"
}

run_test() {
    local condition="$1"
    local phase="$2"
    local workers="${condition%%:*}"
    local scheduler="${condition#*:}"
    local output status=0
    local verbosity=-q
    if [[ "$phase" == trace ]]; then
        verbosity=-v
    fi

    local -a command=(
        uv run --locked pytest tests/integration
        -m integration -o addopts=
        -n "$workers" --dist="$scheduler"
        --max-worker-restart=0 --color=no "$verbosity"
    )

    echo "Phase: $phase; Workers: $workers; Scheduler: $scheduler"
    printf 'Command:'
    printf ' %q' "${command[@]}"
    printf '\n'
    output="$("${command[@]}" 2>&1)" || status=$?
    printf '%s\n' "$output"
    echo "Exit: $status"
    if (( status != 0 )); then
        return 1
    fi
    if ! grep -Eq "(^|[[:space:]])$EXPECTED_PASSED passed(, [0-9]+ warnings?)? in [0-9.]+s([[:space:]]|$)" <<< "$output"; then
        echo "Invalid result: expected $EXPECTED_PASSED passing tests" >&2
        return 1
    fi
}

run_benchmark() {
    local condition round slot idx before after
    local failures=0 trace_failures=0

    echo "Use case: $script_id"
    echo "Experiment: $experiment_id"
    echo "Conditions: ${CONDITIONS[*]}"
    echo "Warm-up: 1 per condition; Rounds: $ROUNDS; Expected passed: $EXPECTED_PASSED"
    echo "Order: cyclic rotation; trace runs excluded from timing"
    date -Iseconds
    uname -sr
    echo "Logical CPUs: $(nproc)"
    LC_ALL=C lscpu | grep '^Model name:' || true
    git status --short
    git diff --stat HEAD -- src tests pyproject.toml uv.lock
    uv --version
    uv run --locked python -VV
    uv run --locked python -c 'from importlib.metadata import version; print({p: version(p) for p in ("pytest", "pytest-xdist", "anyio", "mcp")})'
    before="$(source_snapshot)"
    printf 'Source snapshot (before):\n%s\n' "$before"

    for condition in "${CONDITIONS[@]}"; do
        if ! run_test "$condition" warmup; then
            echo "Benchmark incomplete: warm-up failed"
            return 1
        fi
    done

    for ((round = 0; round < ROUNDS; round++)); do
        echo "Round: $((round + 1))/$ROUNDS"
        for ((slot = 0; slot < ${#CONDITIONS[@]}; slot++)); do
            idx=$(((round + slot) % ${#CONDITIONS[@]}))
            if ! run_test "${CONDITIONS[idx]}" measured; then
                failures=$((failures + 1))
            fi
        done
    done

    echo "Measurements: $((${#CONDITIONS[@]} * ROUNDS)); Failures: $failures"

    # Observe worker assignment separately, without changing the timing runs.
    if (( failures == 0 )); then
        for condition in "${CONDITIONS[@]:1}"; do
            if ! run_test "$condition" trace; then
                trace_failures=$((trace_failures + 1))
            fi
        done
    else
        echo "Trace skipped: measured run failed"
    fi
    echo "Trace failures: $trace_failures"

    after="$(source_snapshot)"
    printf 'Source snapshot (after):\n%s\n' "$after"
    date -Iseconds
    if [[ "$before" != "$after" ]]; then
        echo "Benchmark invalid: source snapshot changed during execution" >&2
        return 1
    fi
    (( failures == 0 && trace_failures == 0 ))
}

echo "Log: $log_file"
run_benchmark 2>&1 | tee "$log_file"
