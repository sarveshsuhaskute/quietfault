"""Every fault type does what its name says, and a zero-size fault does nothing."""

import numpy as np
import pytest

from quietfault.explain import CODE, READ0, T, TRUTH0
from quietfault.faults import ANALOG_TYPES, TYPES, Fault, Space, describe, param_levels, severity, types_for, validate
from quietfault.runner import RunSpec

START, DUR = 40.0, 30.0


def traces(runner, fault, scenario=None, seed=3):
    d = runner.device
    sc = scenario or next(iter(d.scenarios))
    _, f = runner.trace(RunSpec(sc, (fault,), seed), max_points=10**9)
    _, h = runner.trace(RunSpec(sc, (), seed), max_points=10**9)
    n = min(len(f), len(h))
    return f[:n], h[:n]


@pytest.fixture
def times(device):
    """start and duration that are a whole number of steps on every device"""
    return 40 * device.dt, 30 * device.dt


def reading(device, trace):
    return trace[:, READ0]


def window(trace, t0, dur):
    t = trace[:, T]
    return (t >= t0 - 1e-6) & (t < t0 + dur - 1e-6)


def test_stuck_last(device, runner, times):
    t0, dur = times
    f, h = traces(runner, Fault("stuck_last", device.sensors[0].name, t0, dur))
    w = window(f, t0, dur)
    last = reading(device, h)[np.flatnonzero(w)[0] - 1]
    assert np.all(f[w, CODE] == f[w, CODE][0])
    assert f[w, READ0][0] == pytest.approx(last)


def test_stuck_value(device, runner, times):
    t0, dur = times
    s = device.sensors[0]
    f, _ = traces(runner, Fault("stuck_value", s.name, t0, dur, 0.25))
    w = window(f, t0, dur)
    assert f[w, READ0] == pytest.approx(s.lo + 0.25 * s.span, abs=s.span / 800)


def test_offset(device, runner, times):
    t0, dur = times
    s = device.sensors[0]
    f, h = traces(runner, Fault("offset", s.name, t0, dur, 0.1))
    w = window(f, t0, dur)
    # noise is the same in both runs, so before the control reacts the
    # difference is the offset to within one ADC step
    first = np.flatnonzero(w)[:3]
    assert f[first, READ0] - h[first, READ0] == pytest.approx(0.1 * s.span, abs=s.span / 400)
    assert not np.allclose(f[w, READ0], h[w, READ0])
    before = f[:, T] < t0 - 1e-6
    assert np.array_equal(f[before], h[before])


def test_drift_grows_linearly(device, runner, times):
    t0, dur = times
    s = device.sensors[0]
    f, _ = traces(runner, Fault("drift", s.name, t0, dur, -0.2))
    w = np.flatnonzero(window(f, t0, dur))
    err = f[w, READ0] - f[w, TRUTH0]
    slope = np.polyfit(f[w, T] - t0, err, 1)[0]
    assert slope == pytest.approx(-0.2 * s.span / dur, rel=0.15)
    assert abs(err[0]) < abs(err[-1])


def test_scale(device, runner, times):
    t0, dur = times
    s = device.sensors[0]
    f, _ = traces(runner, Fault("scale", s.name, t0, dur, -0.3))
    w = window(f, t0, dur)
    want = s.lo + (f[w, TRUTH0] - s.lo) * 0.7
    assert np.abs(f[w, READ0] - want).mean() < 4 * s.noise_sd + s.span / 500


@pytest.mark.parametrize("param,code", [(0.0, 0), (1.0, 1023)])
def test_disconnected(device, runner, times, param, code):
    t0, dur = times
    f, _ = traces(runner, Fault("disconnected", device.sensors[0].name, t0, dur, param))
    assert np.all(f[window(f, t0, dur), CODE] == code)


def test_spikes_hit_some_samples_only(device, runner, times):
    t0, _ = times
    dur = 200 * device.dt
    s = device.sensors[0]
    f, _ = traces(runner, Fault("spikes", s.name, t0, dur, 0.1))
    w = window(f, t0, dur)
    err = np.abs(f[w, READ0] - f[w, TRUTH0])
    hit = (err > 0.05 * s.span).mean()
    assert 0.1 < hit < 0.45


def test_delay(device, runner, times):
    t0, dur = times
    late = 10 * device.dt
    f, h = traces(runner, Fault("delay", device.sensors[0].name, t0, dur, late))
    w = np.flatnonzero(window(f, t0, dur))[:5]
    assert np.array_equal(f[w, CODE], h[w - 10, CODE])


def test_stuck_switch(device, runner):
    digital = [s for s in device.sensors if not s.analog]
    if not digital:
        pytest.skip("no switch on this device")
    s = digital[0]
    for level in (0.0, 1.0):
        f, _ = traces(runner, Fault("stuck_digital", s.name, 10 * device.dt, 30 * device.dt, level))
        assert np.all(f[window(f, 10 * device.dt, 30 * device.dt), READ0 + s.index] == level)


def test_zero_size_fault_is_exactly_the_healthy_run(device, runner):
    for sc in device.scenarios:
        healthy = runner.run(RunSpec(sc, (), 5))
        zero = [Fault(t, s.name, 60 * device.dt, 0.0, 0.5) for s in device.sensors for t in types_for(s)]
        zero += [Fault(t, device.sensors[0].name, 60 * device.dt, 50 * device.dt, 0.0)
                 for t in ("offset", "drift", "scale", "spikes", "delay")]
        for f, o in zip(zero, runner.run_many([RunSpec(sc, (f,), 5) for f in zero])):
            assert o == healthy, f


def test_zero_size_fault_trace_is_identical(device, runner):
    f, h = traces(runner, Fault("offset", device.sensors[0].name, 60 * device.dt, 50 * device.dt, 0.0))
    assert np.array_equal(f, h)


def test_magnitude_is_the_measured_error(device, runner, times):
    t0, dur = times
    sc = next(iter(device.scenarios))
    o = runner.run(RunSpec(sc, (Fault("offset", device.sensors[0].name, t0, dur, 0.1),), 1))
    assert o.peak_error == pytest.approx(0.1, abs=1e-6)


def test_severity_is_normalised(tank):
    assert severity(0, 0, tank) == 0
    assert severity(1, tank.max_duration_s, tank) == 1
    assert severity(1, 10 * tank.max_duration_s, tank) == 1
    assert severity(0.2, 48, tank) == pytest.approx(0.2)


def test_types_and_levels(device):
    for t in TYPES:
        assert list(param_levels(t, device)) == sorted(param_levels(t, device))
    for t in ("offset", "drift", "scale", "spikes", "delay"):
        assert 0 not in param_levels(t, device)
    assert set(ANALOG_TYPES) | {"stuck_digital"} == set(TYPES)


def test_space_covers_every_type_and_describe_works(device):
    sp = Space.fine(device)
    seen = {(l.sensor, l.type) for l in sp.lanes}
    assert seen == {(s.name, t) for s in device.sensors for t in types_for(s)}
    for lane in sp.lanes:
        text = describe(lane.fault(0, 0, 0), device)
        assert device.sensor(lane.sensor).title in text


def test_validate_rejects_nonsense(tank):
    sc = tank.scenarios["normal"]
    good = Fault("offset", "level", 10, 20, 0.1)
    validate(good, tank, sc)
    for bad in (Fault("stuck_digital", "level", 10, 20, 0), Fault("offset", "float", 10, 20, 0.1),
                Fault("offset", "level", -1, 20, 0.1), Fault("offset", "level", 1, 1e9, 0.1),
                Fault("offset", "level", 1, 20, float("nan")), Fault("offset", "level", 1, 20, 7)):
        with pytest.raises(ValueError):
            validate(bad, tank, sc)
