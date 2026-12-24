"""Each guard: silent on healthy runs, and it fires on the fault it is made for."""

import pytest

from quietfault.analysis import make_runner
from quietfault.build import GuardSet, firmware_defines
from quietfault.devices import GUARD_CODES, load_device
from quietfault.faults import Fault
from quietfault.fixes import NO_FIX, compare, false_alarms, fault_family, test_guards, with_guards
from quietfault.runner import SAFE, RunSpec


def fault_for(device, guard):
    """A fault that this guard alone must notice."""
    s, dt = device.sensors[0], device.dt
    long = device.max_duration_s
    act_at = {"tank": 62.0}.get(device.name)
    return {
        "range": Fault("disconnected", s.name, 100 * dt, 100 * dt, 1.0),
        "rate": Fault("offset", s.name, 100 * dt, 100 * dt, 0.3),
        "stuck": Fault("stuck_last", s.name, 100 * dt, long, 0.0),
    }.get(guard) or (guard, act_at)


@pytest.mark.parametrize("guard", ["range", "rate", "stuck"])
def test_sensor_guards_fire(device, guard):
    r = make_runner(device, {guard: {}})
    o = r.run(RunSpec(next(iter(device.scenarios)), (fault_for(device, guard),), 1))
    assert o.warned and o.error_code in (GUARD_CODES[guard], 20, 21)
    assert make_runner(device, {}).run(RunSpec(next(iter(device.scenarios)), (), 1)).verdict == SAFE


def guard_case(device, guard):
    case = device.raw["guard_tests"].get(guard)
    if case is None:
        pytest.skip(f"{guard} is not used on {device.name}")
    return case


@pytest.mark.parametrize("guard", ["max_on", "response", "cross", "stuck", "rate", "range"])
def test_guard_fires_with_its_own_code(device, guard):
    """guard_tests in device.yaml names one fault per guard."""
    case = guard_case(device, guard)
    f = Fault.from_dict({k: v for k, v in case.items() if k != "scenario"})
    spec = RunSpec(case["scenario"], (f,), 1)
    # full-length runs: some guards are slower than the hazard, by design
    without = make_runner(device, {}).trace(spec)[0]
    with_it = make_runner(device, {guard: {}}).trace(spec)[0]
    assert with_it.sent(GUARD_CODES[guard])
    assert not without.sent(GUARD_CODES[guard])


def test_no_false_alarms_with_every_guard_on(device):
    r = make_runner(device, {g: {} for g in device.guard_names})
    fa = false_alarms(r, 50)
    assert fa["alarms"] == 0 and fa["hazards"] == 0


def test_guards_are_a_build_time_switch(device):
    off = firmware_defines(device, GuardSet.of(device, {}))
    on = firmware_defines(device, GuardSet.of(device, {"stuck": {}}))
    assert not any("QF_GUARD" in d for d in off)
    assert "-DQF_GUARD_STUCK=1" in on
    assert make_runner(device, {}).build.id != make_runner(device, {"stuck": {}}).build.id


def test_family_is_longer_but_never_smaller(tank):
    f = Fault("stuck_last", "level", 300, 40)
    fam = fault_family(tank, "normal", f)
    assert fam[0] == f and [x.duration_s for x in fam] == sorted(x.duration_s for x in fam)
    assert all(x.start_s + x.duration_s <= 400 for x in fam)


def test_recommends_the_simplest_guard_that_works(tank):
    r = test_guards(tank, tank.shipped, [("normal", (Fault("stuck_last", "level", 100, 60),))], seeds=10)
    assert r["recommended"] and len(r["recommended"]) == 1
    row = next(x for x in r["rows"] if x["guards"] == r["recommended"])
    assert row["works"] and row["fixed"] == row["tested"] > 0
    earlier = r["rows"][: r["rows"].index(row)]
    assert not any(x["works"] for x in earlier)


def test_does_not_force_a_fix():
    """A small slow drift on a single sensor looks like real cooling."""
    d = load_device("incubator")
    case = d.raw["undetectable"]
    f = Fault.from_dict({k: v for k, v in case.items() if k != "scenario"})
    r = test_guards(d, d.shipped, [(case["scenario"], (f,))], seeds=5)
    assert r["recommended"] is None and r["text"] == NO_FIX


def test_with_guards_keeps_the_base():
    d = load_device("tank")
    g = with_guards(d, d.shipped, ("rate",))
    assert g["max_on"] == {"limit_s": 200} and g["rate"] == {}
    assert with_guards(d, d.shipped, ("max_on",))["max_on"] == {}


def test_compare_texts():
    from quietfault.runner import Outcome
    from quietfault.search import Hit

    def hit(kind, severity):
        out = Outcome(0, 10.0, -1.0, 0, 0, severity, 0, 0, 0, 0, "silent")
        return Hit("normal", Fault(kind, "level", 0, 10), out, severity)

    assert compare(None, None)["status"] == "nothing to fix"
    assert compare(hit("offset", 0.2), None)["status"] == "closed"
    assert compare(hit("offset", 0.2), hit("offset", 0.3))["status"] == "reduced"
    assert compare(hit("offset", 0.2), hit("drift", 0.3))["status"] == "moved"
    missed = compare(hit("offset", 0.2), hit("drift", 0.1), was_there_before=True)
    assert missed["status"] == "missed before" and "missed it" in missed["text"]
    assert compare(hit("offset", 0.2), hit("drift", 0.1))["status"] == "worse"


test_guards.__test__ = False
