"""Tests the safety checks on a silent failure and recommends the simplest one
that really works."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from itertools import combinations

from .build import GuardSet, build_native
from .devices import GUARD_TITLES, Device
from .faults import Fault
from .runner import SAFE, SILENT, Outcome, Runner, RunSpec, run_groups
from .search import Hit

NO_FIX = "No tested software check catches this; consider a second sensor."
MAX_FALSE_ALARMS = 0.01
CHECK_SEEDS = range(1, 6)


def with_guards(device: Device, base: dict[str, dict], add: tuple[str, ...]) -> dict[str, dict]:
    """The base protection plus the named guards at their recommended limits."""
    return {**base, **{g: {} for g in add}}


def healthy_specs(device: Device, seeds: int) -> list[RunSpec]:
    return [RunSpec(s, (), 1000 + n) for s in device.scenarios for n in range(seeds)]


def false_alarms(runner: Runner, seeds: int = 40) -> dict:
    """Share of healthy noisy runs in which the firmware warned."""
    return _alarm_rate(runner.run_many(healthy_specs(runner.device, seeds)))


def _alarm_rate(outs: list[Outcome]) -> dict:
    bad = sum(o.warned for o in outs)
    return {"runs": len(outs), "alarms": bad, "rate": bad / len(outs), "hazards": sum(o.verdict != SAFE for o in outs)}


def fault_family(device: Device, scenario: str, fault: Fault) -> list[Fault]:
    """The fault itself and the same fault lasting 1.5 and 2 times longer. A
    check that only notices the moment the sensor recovers would pass on the
    shortest fault and fail on these."""
    length = device.scenarios[scenario].length_s
    top = min(device.max_duration_s, length - fault.start_s)
    out = [fault]
    for k in (1.5, 2.0):
        d = min(round(fault.duration_s * k / device.dt) * device.dt, top)
        if d > out[-1].duration_s:
            out.append(Fault(fault.type, fault.sensor, fault.start_s, round(d, 6), fault.param))
    return out


def _judge(before: list[Outcome], after: list[Outcome]) -> dict:
    """Compares the same runs without and with the guard."""
    pairs = [(b, a) for b, a in zip(before, after) if b.verdict == SILENT]
    fixed = sum(a.verdict != SILENT for _, a in pairs)
    first = after[0]
    return {"tested": len(pairs), "fixed": fixed, "works": bool(pairs) and fixed == len(pairs),
            "verdict": first.verdict, "code": first.error_code, "warn_s": first.warn_s}


def test_guards(device: Device, base_guards: dict[str, dict], cases: list[tuple[str, tuple[Fault, ...]]],
                pairs: bool = True, seeds: int = 40) -> dict:
    """Tests all guards singly, then in pairs, and picks the simplest one that
    handles every case: normally the smallest fault and its robust version."""
    base_set = GuardSet.of(device, base_guards)
    base = Runner(device, build_native(device, base_set))
    family = []
    for sc, faults in cases:
        family += [(sc, (f,)) for f in fault_family(device, sc, faults[0])] if len(faults) == 1 else [(sc, faults)]

    usable = [g for g in device.guard_names
              if GuardSet.of(device, with_guards(device, base_guards, (g,))) != base_set]
    combos: list[tuple[str, ...]] = [(g,) for g in usable]
    if pairs:
        combos += list(combinations(usable, 2))
    sets = [GuardSet.of(device, with_guards(device, base_guards, c)) for c in combos]
    with ThreadPoolExecutor() as tp:  # the compiler is the slow part
        builds = list(tp.map(lambda s: build_native(device, s), sets))

    specs = [RunSpec(sc, f, s) for sc, f in family for s in CHECK_SEEDS]
    before = base.run_many(specs)
    healthy = healthy_specs(device, seeds)
    results = run_groups([(Runner(device, b), specs + healthy) for b in builds])

    rows = []
    for combo, outs in zip(combos, results):
        row = {"guards": list(combo), "title": " + ".join(GUARD_TITLES[g] for g in combo),
               "tightened": [g for g in combo if g in base_guards],
               **_judge(before, outs[: len(specs)]), "false_alarms": _alarm_rate(outs[len(specs):])}
        rows.append(row)
    good = [r for r in rows if r["works"] and r["false_alarms"]["rate"] <= MAX_FALSE_ALARMS]
    best = good[0] if good else None  # rows are ordered: singles first, simplest first
    return {
        "rows": rows, "recommended": best["guards"] if best else None,
        "text": recommendation(best) if best else NO_FIX,
        "not_available": [g for g in GUARD_TITLES if g not in device.guard_names],
    }


# pytest would otherwise try to collect this function as a test
test_guards.__test__ = False


def recommendation(row: dict) -> str:
    verb = "Tighten" if set(row["guards"]) <= set(row["tightened"]) else "Add"
    result = "the fault no longer leads to a hazard" if row["verdict"] == SAFE else "the hazard is no longer silent"
    return (f"{verb}: {row['title']}. With it {result} "
            f"({row['fixed']} of {row['tested']} test runs, {row['false_alarms']['alarms']} false alarms in "
            f"{row['false_alarms']['runs']} healthy runs).")


def compare(before: Hit | None, after: Hit | None, was_there_before: bool = False) -> dict:
    """What the guard did to the smallest silent fault of the whole device.
    `was_there_before`: the fault found now is also silent without the guard."""
    if before is None:
        return {"status": "nothing to fix", "text": "No silent failure was found before the fix."}
    if after is None:
        return {"status": "closed", "text": "With the check on, the repeated search found no silent failure."}
    f = after.fault
    if after.severity < before.severity - 1e-9:
        why = ("It is silent in the original firmware too, so the first search missed it."
               if was_there_before else "It is not silent in the original firmware, so the check made this worse.")
        return {"status": "missed before" if was_there_before else "worse",
                "text": f"The repeated search found an even smaller silent fault, severity {after.severity:.3f} "
                        f"instead of {before.severity:.3f}. {why}"}
    same = (f.type, f.sensor) == (before.fault.type, before.fault.sensor)
    change = after.severity - before.severity
    size = f"smallest severity went from {before.severity:.3f} to {after.severity:.3f}"
    if same:
        text = f"The same kind of fault is still possible, but {size}."
        status = "reduced" if change > 1e-9 else "unchanged"
    else:
        text = f"The problem moved to a different fault; {size}."
        status = "moved"
    return {"status": status, "text": text}
