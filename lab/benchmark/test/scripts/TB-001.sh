#!/usr/bin/env bash
# TB-001: Fixed-worker integration timing of one source state.
set -euo pipefail

readonly -a WORKERS=(0 2 3)
readonly -a SCHEDULERS=(load)
readonly WARMUP=1
readonly REPEAT=5

if [[ $# -ne 2 || ! "$1" =~ ^PERF-[0-9]{3,}$ ]]; then
    echo "Usage: bash TB-001.sh PERF-NNN baseline|candidate|standalone" >&2
    exit 2
fi

experiment_id="$1"
variant="$2"
case "$variant" in
    baseline|candidate|standalone) ;;
    *) echo "Invalid variant: $variant" >&2; exit 2 ;;
esac

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
script_id="$(basename -- "${BASH_SOURCE[0]}" .sh)"
repo_root="$(git -C "$script_dir" rev-parse --show-toplevel)"
log_dir="$script_dir/../logs/$experiment_id"
mkdir -p -- "$log_dir"
log_file="$(mktemp --suffix=.log "$log_dir/$script_id-$variant-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")"

cd -- "$repo_root"

run_test() {
    local workers="$1"
    local scheduler="$2"
    local status=0
    local -a command=(
        uv run --locked pytest tests/integration
        -m integration
        -n "$workers"
        --dist="$scheduler"
        -q
    )

    printf 'Command:'
    printf ' %q' "${command[@]}"
    printf '\n'
    "${command[@]}" || status=$?
    echo "Exit: $status"
    return "$status"
}

run_benchmark() {
    local workers scheduler warmup repeat
    local failures=0

    echo "Use case: $script_id"
    echo "Experiment: $experiment_id"
    echo "Variant: $variant"
    echo "Workers: ${WORKERS[*]}; Schedulers: ${SCHEDULERS[*]}; Warm-up: $WARMUP; Repeats: $REPEAT"
    date -Iseconds
    uname -sr
    echo "Logical CPUs: $(nproc)"
    LC_ALL=C lscpu | grep '^Model name:' || true
    git rev-parse HEAD
    git status --short
    git diff --stat HEAD
    sha256sum uv.lock pyproject.toml "$script_dir/$script_id.sh"
    uv --version
    uv run --locked python -VV
    uv run --locked python -c 'from importlib.metadata import version; print({p: version(p) for p in ("pytest", "pytest-xdist", "anyio", "mcp")})'

    for workers in "${WORKERS[@]}"; do
        for scheduler in "${SCHEDULERS[@]}"; do
            echo "Workers: $workers; Scheduler: $scheduler"

            for ((warmup = 1; warmup <= WARMUP; warmup++)); do
                echo "Warm-up: $warmup/$WARMUP (excluded from measurements)"
                if ! run_test "$workers" "$scheduler"; then
                    echo "Benchmark incomplete: warm-up failed"
                    return 1
                fi
            done

            for ((repeat = 1; repeat <= REPEAT; repeat++)); do
                echo "Run: $repeat"
                if ! run_test "$workers" "$scheduler"; then
                    failures=$((failures + 1))
                fi
            done
        done
    done

    echo "Measurements: $((${#WORKERS[@]} * ${#SCHEDULERS[@]} * REPEAT)); Failures: $failures"
    date -Iseconds
    (( failures == 0 ))
}

echo "Log: $log_file"
run_benchmark 2>&1 | tee "$log_file"
