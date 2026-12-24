#!/bin/bash
# Runs the tests as independent jobs side by side: one per test file, and one
# per device for the slow end-to-end tests. Extra arguments go to pytest.
cd "$(dirname "$0")/.." || exit 1
PY="${PYTHON:-.venv/bin/python}"
out=$(mktemp -d); pids=(); names=()
job() { # name, pytest arguments...
  local name="$1"; shift
  QF_WORKERS="${QF_WORKERS:-2}" "$PY" -m pytest -q --tb=short "$@" > "$out/$name.log" 2>&1 &
  pids+=($!); names+=("$name")
}
for f in tests/test_*.py; do
  name=$(basename "$f" .py)
  if [ "$name" = test_end_to_end ]; then
    for d in devices/*/; do d=$(basename "$d"); job "$name-$d" "$f" -k "$d" "$@"; done
  else
    job "$name" "$f" "$@"
  fi
done
rc=0
for i in "${!pids[@]}"; do
  log="$out/${names[$i]}.log"
  if wait "${pids[$i]}"; then echo "ok    ${names[$i]}: $(tail -1 "$log")"
  else rc=1; echo "FAIL  ${names[$i]}"; cat "$log"; fi
done
rm -r "$out"; exit $rc
