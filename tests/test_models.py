"""Physical models: conservation, limits, direction and step-size convergence."""

import pytest
from util import Model


def test_tank_volume_is_conserved(tank):
    m = Model(tank, demand=0.0, refill=0.0, level0=30, sump0=90)
    m.run(40, act0=True)
    assert m["level"] - 30 == pytest.approx(90 - m["sump"], abs=1e-6)
    assert m["level"] == pytest.approx(30 + 40 - 1.5, abs=0.15)  # flow lags by tau = 1.5 s


def test_tank_drains_at_the_demand(tank):
    m = Model(tank, level0=50)
    m.run(100)
    assert m["level"] == pytest.approx(50 - 25, abs=1e-6)


def test_tank_spills_and_never_goes_negative(tank):
    m = Model(tank, level0=99, sump0=100)
    assert m.run(60, act0=True)["level"] == pytest.approx(104)
    m = Model(tank, level0=1)
    assert m.run(100)["level"] == 0


def test_tank_empty_sump_gives_only_the_refill(tank):
    m = Model(tank, sump0=1, refill=0.0, demand=0.0, level0=20)
    m.run(60, act0=True)
    assert m["sump"] == 0
    assert m["level"] < 23


def test_tank_float_switch_has_hysteresis(tank):
    m = Model(tank, level0=91.5, demand=0.25)
    assert m.sense()[1] == 0
    m.run(5, act0=True)
    assert m["level"] > 92 and m.sense()[1] == 1
    while m["level"] > 90.5:
        m.run(0.1)
    assert m.sense()[1] == 1
    m.run(5)
    assert m.sense()[1] == 0


def test_step_size_does_not_change_the_answer(device):
    """Halving the time step must give nearly the same trajectory."""
    a, b = Model(device), Model(device)
    t = 200 * device.dt
    a.run(t, act0=True)
    b.run(t, act0=True, dt=device.dt / 2)
    span = device.sensors[0].span
    assert a.sense()[0] == pytest.approx(b.sense()[0], abs=0.005 * span)


def test_actuator_moves_the_sensor(device):
    on, off = Model(device), Model(device)
    on.run(300 * device.dt, act0=True)
    off.run(300 * device.dt)
    diff = on.sense()[0] - off.sense()[0]
    want = device.raw["guards"]["response"]["min_change"]
    assert diff * want > 0
