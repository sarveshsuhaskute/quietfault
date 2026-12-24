"""Hazard and warning rules, and the promises about repeatability."""

import dataclasses

import numpy as np
import pytest

from quietfault.analysis import analyse, make_runner, try_fault
from quietfault.build import GuardSet, build_native
from quietfault.explain import ACT0, ALARM, STATE0, T
from quietfault.faults import Fault, Space
from quietfault.runner import LOUD, SAFE, SILENT, Runner, RunSpec, classify
from quietfault.search import quietfault_search


@pytest.mark.parametrize("hazard,hazard_s,warn_s,want", [
    (-1, -1, -1, SAFE),
    (-1, -1, 50, SAFE),      # a warning without a hazard is still safe
    (0, 100, -1, SILENT),
    (0, 100, 40, LOUD),      # before the hazard
    (0, 100, 100, LOUD),
    (0, 100, 110, LOUD),     # exactly at the end of the grace period
    (0, 100, 110.1, SILENT),  # too late
    (0, 100, 0, LOUD),
])
def test_classify(hazard, hazard_s, warn_s, want):
    assert classify(hazard, hazard_s, warn_s, 10) == want


def test_hazard_needs_the_full_hold_time(tank):
    """Overflow counts only after the TRUE level was above 100 % for 2 s."""
    r = make_runner(tank, {})
    o, tr = r.trace(RunSpec("normal", (Fault("stuck_value", "level", 0, 240, 0.3),), 1), max_points=10**9)
    assert tank.hazard(o.hazard).name == "overflow"
    crossed = tr[np.flatnonzero(tr[:, STATE0] > 100)[0], T]
    assert o.hazard_s == pytest.approx(crossed + 2, abs=0.11)


def test_hazard_uses_true_state_not_reading(tank):
    """The sensor claims 100 % for a while: nothing dangerous really happens."""
    r = make_runner(tank, {})
    o = r.run(RunSpec("normal", (Fault("stuck_value", "level", 100, 30, 1.0),), 1))
    assert o.hazard == -1


def test_dry_run_needs_the_pump_on(tank):
    """The sump is empty from the start, but the hazard only begins to count
    when the pump is switched on (the level reaches 40 % after about 300 s)."""
    raw = dataclasses.replace(tank.scenarios["normal"], name="x", params=(1.0, 0.1, 0.0, 70.0, 0.0, 100.0))
    r = make_runner(tank, {})
    tank.scenarios["x"] = raw
    try:
        o, tr = r.trace(RunSpec("x", (), 1), max_points=10**9)
        pump_on = tr[np.flatnonzero(tr[:, ACT0] > 0.5)[0], T]
        assert pump_on > 250
        assert tank.hazard(o.hazard).name == "dry_run"
        assert o.hazard_s == pytest.approx(pump_on + 5, abs=0.21)
    finally:
        del tank.scenarios["x"]


def test_warning_channels(tank):
    """The alarm pin, the UART and the safe state are all seen by the harness."""
    r = make_runner(tank, {"range": {}})
    o, tr = r.trace(RunSpec("normal", (Fault("disconnected", "level", 50, 30, 1.0),), 1), max_points=10**9)
    assert o.warned and o.error_code in (10, 20)
    assert tr[-1, ALARM] == 1
    row = np.flatnonzero(tr[:, ALARM] > 0.5)[0]
    assert tr[row, T] == pytest.approx(o.warn_s, abs=0.11)


def test_warning_mask(tank):
    """Only the channels listed in device.yaml count as a warning."""
    r = make_runner(tank, {})
    spec = RunSpec("normal", (Fault("disconnected", "level", 50, 30, 1.0),), 1)
    assert r.run(spec).warned
    old = tank.raw["warnings"]
    tank.raw["warnings"] = []
    try:
        r.cache = None
        assert not r.run(spec).warned
    finally:
        tank.raw["warnings"] = old


def test_healthy_runs_are_safe_and_quiet(device, runner):
    for sc in device.scenarios:
        for o in runner.run_many([RunSpec(sc, (), s) for s in range(1, 21)]):
            assert o.verdict == SAFE and not o.warned, (sc, o)
            assert o.watchdog_resets == 0


def test_actuator_cycles_in_healthy_runs(device, runner):
    """The scenarios really exercise the controller."""
    assert max(runner.run(RunSpec(s, (), 1)).switches for s in device.scenarios) >= 2


def test_same_seed_same_result(device, runner):
    sc = list(device.scenarios)[-1]
    f = Fault("spikes", device.sensors[0].name, 50 * device.dt, 100 * device.dt, 0.4)
    a, b = runner.run(RunSpec(sc, (f,), 7)), runner.run(RunSpec(sc, (f,), 7))
    assert a == b
    assert runner.run(RunSpec(sc, (f,), 8)).output_hash != a.output_hash or device.name != "tank"


def test_search_is_reproducible(tank):
    def go():
        r = make_runner(tank, tank.shipped)
        r.cache = None
        res = quietfault_search(r, Space.fine(tank, ["normal"]), 600, seed=4)
        return [(h.fault, h.severity) for h in res.hits], res.counts

    assert go() == go()


def test_one_run_never_affects_the_next(device, runner):
    """A run gives the same answer alone, after a crash into the safe state,
    and after a run of another scenario - in the same process."""
    scs = list(device.scenarios)
    clean = [runner.trace(RunSpec(s, (), 2))[1] for s in scs]
    name = device.sensors[0].name
    for nasty in (Fault("disconnected", name, 0, 100 * device.dt, 1.0), Fault("spikes", name, 0, 500 * device.dt, 1.0),
                  Fault("stuck_value", name, 0, device.max_duration_s, 0.2)):
        runner.trace(RunSpec(scs[0], (nasty,), 9))
        for s, want in zip(scs, clean):
            assert np.array_equal(runner.trace(RunSpec(s, (), 2))[1], want)


def test_cache_returns_the_same_outcome(tank):
    r = make_runner(tank, tank.shipped)
    spec = RunSpec("normal", (Fault("offset", "level", 100, 60, -0.3),), 1)
    first = r.run(spec)
    n = r.simulated
    assert r.run(spec) == first and r.simulated == n
    r.cache = None
    assert r.run(spec) == first


def test_a_loud_failure_is_never_reported_as_silent(device):
    """Every hit of a real search is checked again against its own trace."""
    r = make_runner(device, device.shipped)
    res = quietfault_search(r, Space.fine(device), 800, seed=2)
    assert res.counts[LOUD] + res.counts[SAFE] + res.counts[SILENT] == res.runs
    for h in res.hits[:40]:
        o, tr = r.trace(RunSpec(h.scenario, (h.fault,), 2), max_points=10**9)
        assert o.hazard >= 0
        until = tr[:, T] <= o.hazard_s + device.grace_s + 1e-6
        assert tr[until, ALARM].max() == 0, h


def test_unsafe_baseline_is_a_firmware_bug():
    """A pump time limit shorter than a normal fill trips in healthy runs, and
    a scenario that empties the sump on its own is dangerous without a fault."""
    from quietfault.devices import load_device

    d = load_device("tank")
    sc = d.scenarios["normal"]
    d.scenarios["broken"] = dataclasses.replace(sc, name="broken", params=(1.0, 0.25, 0.0, 45.0, 20.0, 100.0))
    try:
        r = analyse("tank", ["broken", "normal"], budget=300, save=False, fix=False, maps=False)
        bugs = r["search"]["bugs"]
        assert [b["scenario"] for b in bugs] == ["broken"]
        assert all(f["scenario"] == "normal" for f in r["findings"])
        t = try_fault("tank", "broken", [Fault("stuck_last", "level", 10, 50)])
        assert t["firmware_bug"] and not t["counts_as_silent"]
        only = analyse("tank", ["broken"], budget=300, save=False, fix=False, maps=False)
        assert only["findings"] == [] and only["search"]["bugs"]
    finally:
        del d.scenarios["broken"]


def test_no_undefined_behaviour_in_c(device):
    """Runs firmware and world with the undefined-behaviour sanitizer."""
    b = build_native(device, GuardSet.of(device, {g: {} for g in device.guard_names}), sanitize=True)
    r = Runner(device, b, cache=False)
    for sc in device.scenarios:
        for f in (Fault("disconnected", device.sensors[0].name, 0, 200 * device.dt, 1.0),
                  Fault("spikes", device.sensors[0].name, 0, 200 * device.dt, 1.0)):
            r.trace(RunSpec(sc, (f,), 1))


def test_pump_stops_in_the_safe_state(device):
    r = make_runner(device, {"range": {}})
    f = Fault("disconnected", device.sensors[0].name, 100 * device.dt, 100 * device.dt, 1.0)
    o, tr = r.trace(RunSpec(next(iter(device.scenarios)), (f,), 1), max_points=10**9)
    after = tr[:, T] > o.warn_s + 2 * device.control_s
    assert o.warned and tr[after, ACT0].max() == 0
