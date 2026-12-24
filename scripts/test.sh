#!/bin/bash
# Runs the tests as independent jobs side by side: one per test file, and for
# the slow files one per device plus one for the tests that belong to no
# device, so that no test is left out. Extra arguments go to pytest.
cd "$(dirname "$0")/.." || exit 1
PY="${PYTHON:-.venv/bin/python}"
out=$(mktemp -d); pids=(); names=()
job() { # name, pytest arguments...
  local name="$1"; shift
  QF_WORKERS="${QF_WORKERS:-$( [ "$name" = test_confirm-stc1000 ] && echo 5 || echo 2 )}" "$PY" -m pytest -q --tb=short "$@" > "$out/$name.log" 2>&1 &
  pids+=($!); names+=("$name")
}
for f in tests/test_*.py; do
  name=$(basename "$f" .py)
  if [ "$name" = test_end_to_end ] || [ "$name" = test_confirm ]; then
    all=""
    for d in devices/*/; do
      d=$(basename "$d"); all="$all${all:+ or }[$d]"
      job "$name-$d" "$f" -k "[$d]" "$@"
    done
    job "$name-rest" "$f" -k "not ($all)" "$@"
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
