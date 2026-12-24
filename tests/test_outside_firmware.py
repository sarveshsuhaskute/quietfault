"""The STC-1000+ firmware from outside: unchanged logic, factory behaviour."""

import hashlib

import numpy as np
import pytest

from quietfault.analysis import make_runner
from quietfault.devices import changed_device, load_device
from quietfault.explain import ACT0, ALARM, FWSTATE, T, TRUTH0
from quietfault.faults import Fault
from quietfault.runner import SILENT, RunSpec

ORIGINAL_PAGE0 = "b55b2dd0405a9314684a9e01bbcfd0cf82716b447d843e4f9bdffe8ad806ab5d"


@pytest.fixture(scope="module")
def stc():
    return load_device("stc1000")


def test_only_the_documented_line_was_changed(stc):
    """Undoing the one syntax change gives the published file, byte for byte."""
    text = (stc.dir / "third_party" / "page0.c").read_bytes()
    assert text.count(b"__interrupt(0)") == 1
    assert hashlib.sha256(text.replace(b"__interrupt(0)", b"__interrupt 0")).hexdigest() == ORIGINAL_PAGE0


def test_factory_settings_control_at_20_degrees(stc):
    """Setpoint 20.0, hysteresis 0.5: cooling starts above 20.5 and stops at 20.0."""
    _, tr = make_runner(stc, {}).trace(RunSpec("warm_room", (), 1), max_points=10**9)
    on = np.flatnonzero(np.diff(tr[:, ACT0]) > 0) + 1
    off = np.flatnonzero(np.diff(tr[:, ACT0]) < 0) + 1
    assert len(on) > 5
    assert tr[on[1:], TRUTH0].mean() == pytest.approx(20.55, abs=0.25)
    assert tr[off[1:], TRUTH0].mean() == pytest.approx(20.0, abs=0.25)
    pause = tr[on[1:], T] - tr[off[: len(on) - 1], T]
    assert pause.min() >= 280  # factory compressor delay of 5 minutes


def test_its_own_sensor_alarm_works(stc):
    """A broken wire sounds the original alarm and switches both relays off."""
    f = Fault("disconnected", "probe", 3000, 2000, 1.0)
    o, tr = make_runner(stc, {}).trace(RunSpec("warm_room", (f,), 1), max_points=10**9)
    during = (tr[:, T] > 3100) & (tr[:, T] < 4900)
    assert o.warned and 3000 <= o.warn_s < 3100
    assert tr[during, ALARM].min() == 1 and tr[during, ACT0].max() == 0
    assert set(tr[during, FWSTATE]) == {4.0}
    assert tr[tr[:, T] > 5200, ALARM].max() == 0  # the original alarm does not latch


def test_a_frozen_probe_is_silent_as_published(stc):
    f = Fault("stuck_value", "probe", 3000, 9000, 0.525)  # 22 degrees
    assert make_runner(stc, {}).run(RunSpec("cold_garage", (f,), 1)).verdict == SILENT
    assert make_runner(stc, {"stuck": {}}).run(RunSpec("cold_garage", (f,), 1)).verdict != SILENT


def test_changed_physics_leaves_the_device_alone():
    a, b = load_device("tank"), changed_device("tank", {"pump_rate": 1.4})
    assert b.scenarios["normal"].params[0] == 1.4 and a.scenarios["normal"].params[0] == 1.0
    assert load_device("tank").scenarios["normal"].params[0] == 1.0
    with pytest.raises(ValueError):
        changed_device("tank", {"nonsense": 1})
