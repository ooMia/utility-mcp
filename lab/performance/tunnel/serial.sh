#!/usr/bin/env bash
# Run from the checkout root. The lock prevents two writers for one run.
set -euo pipefail
run=${1:?supply a run ID}
[[ $run =~ ^[a-zA-Z0-9][a-zA-Z0-9-]*$ ]] || exit 2
dir=lab/performance/runs/tunnel/$run
mkdir -p "$dir"
exec 9>"$dir/serial.lock"
flock -n 9 || exit 3
exec >>"$dir/serial.log" 2>&1
cmd=(.venv/bin/python -m lab.performance.tunnel)
refresh() {
    "${cmd[@]}" report --run-id "$run" >/dev/null
}
finish() {
    rc=$?
    trap - EXIT
    refresh || rc=1
    printf '%s phase=%s exit=%s\n' "$(date -Is)" "$phase" "$rc" | tee "$dir/status"
    exit "$rc"
}
trap finish EXIT
for phase in smoke capability feedback provider fault load confirm; do
    printf '%s phase=%s running\n' "$(date -Is)" "$phase" | tee "$dir/status"
    "${cmd[@]}" "$phase" --run-id "$run" &
    pid=$!
    next=$((SECONDS+600))
    while kill -0 "$pid" 2>/dev/null; do
        sleep 3
        if (( SECONDS >= next )); then
            refresh || echo 'interim report failed'
            next=$((SECONDS+600))
        fi
    done
    wait "$pid"
    refresh
done
phase=complete
