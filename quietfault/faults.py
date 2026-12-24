"""Fault types, their settings and the grid of faults that a search covers.

A fault is (type, sensor, start, duration, param). `param` means something
different for each type (see PARAM_TITLE). Faults of different types are
compared with one common yardstick, the *severity*:

    magnitude m = largest reading error the fault caused, as a fraction of the
                  sensor span (0..1; 1 for a switch that reads the wrong
                  way). It is measured until the outcome of the run is decided,
                  so what a long drift would do after the hazard and the grace
                  period does not count.
    duration  d = fault duration / longest duration allowed for the device
    severity    = (m + d) / 2
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from .devices import Device, Scenario, Sensor

TYPES = {
    "stuck_last": 1, "stuck_value": 2, "offset": 3, "drift": 4, "scale": 5,
    "disconnected": 6, "spikes": 7, "delay": 8, "stuck_digital": 9,
}
ANALOG_TYPES = tuple(t for t in TYPES if t != "stuck_digital")

TYPE_TITLES = {
    "stuck_last": "Stuck at last value", "stuck_value": "Stuck at a fixed value", "offset": "Constant offset",
    "drift": "Slow drift", "scale": "Wrong scale", "disconnected": "Disconnected",
    "spikes": "Random spikes", "delay": "Delayed readings", "stuck_digital": "Stuck switch",
}
PARAM_TITLE = {
    "stuck_last": None, "stuck_value": "Stuck reading", "offset": "Offset", "drift": "Drift reached at the end",
    "scale": "Gain error", "disconnected": "Reads", "spikes": "Spike height", "delay": "Delay",
    "stuck_digital": "Stuck at",
}

W_MAGNITUDE = 0.5
W_DURATION = 0.5


@dataclass(frozen=True, order=True)
class Fault:
    type: str
    sensor: str
    start_s: float
    duration_s: float
    param: float = 0.0

    def as_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "Fault":
        if d["type"] not in TYPES:
            raise ValueError(f"unknown fault type '{d['type']}'")
        return Fault(d["type"], d["sensor"], float(d["start_s"]), float(d["duration_s"]), float(d.get("param", 0)))


def severity(magnitude: float, duration_s: float, device: Device) -> float:
    d = min(duration_s / device.max_duration_s, 1.0)
    return round(W_MAGNITUDE * magnitude + W_DURATION * d, 6)


def _num(v: float) -> str:
    return f"{v:.6g}"


def describe(fault: Fault, device: Device) -> str:
    """One plain-English line, e.g. 'Level sensor reads 12 % too low for 34 s'."""
    s = device.sensor(fault.sensor)
    p, unit = fault.param, (s.unit and " " + s.unit)
    span = p * s.span
    what = {
        "stuck_last": lambda: "stuck at its last value",
        "stuck_value": lambda: f"stuck at {_num(s.lo + span)}{unit}",
        "offset": lambda: f"reads {_num(abs(span))}{unit} too {'high' if p > 0 else 'low'}",
        "drift": lambda: f"drifts {'up' if p > 0 else 'down'} by {_num(abs(span))}{unit}",
        "scale": lambda: f"reads with a gain error of {p * 100:+.0f} %",
        "disconnected": lambda: f"disconnected, reads {'maximum' if p >= 0.5 else 'minimum'}",
        "spikes": lambda: f"has random spikes of {_num(abs(span))}{unit}",
        "delay": lambda: f"readings arrive {_num(p)} s late",
        "stuck_digital": lambda: f"stuck showing '{s.labels[1] if p >= 0.5 else s.labels[0]}'",
    }[fault.type]()
    return f"{s.title} {what} for {_num(fault.duration_s)} s (from t = {_num(fault.start_s)} s)"


def types_for(sensor: Sensor) -> tuple[str, ...]:
    return ANALOG_TYPES if sensor.analog else ("stuck_digital",)


def param_levels(ftype: str, device: Device, coarse: bool = False) -> tuple[float, ...]:
    """Allowed settings per type, sorted. Zero (no fault) is never included."""
    n = 5 if coarse else 20
    sym = lambda top: [round(top * k / n, 5) for k in range(-n, n + 1) if k != 0]  # noqa: E731
    pos = lambda top: [round(top * k / n, 5) for k in range(1, n + 1)]  # noqa: E731
    delay = float(device.raw["faults"]["max_delay_s"])
    return tuple({
        "stuck_last": [0.0],
        "stuck_value": [round(k / (8 if coarse else 40), 5) for k in range(0, (8 if coarse else 40) + 1)],
        "offset": sym(0.5),
        "drift": sym(0.5),
        "scale": sym(0.5),
        "disconnected": [0.0, 1.0],
        "spikes": pos(1.0),
        "delay": pos(delay),
        "stuck_digital": [0.0, 1.0],
    }[ftype])


@dataclass(frozen=True)
class Lane:
    """All faults of one type on one sensor in one scenario: a 3-D grid."""

    scenario: str
    sensor: str
    type: str
    starts: tuple[float, ...]
    durations: tuple[float, ...]
    params: tuple[float, ...]

    @property
    def shape(self) -> tuple[int, int, int]:
        return len(self.starts), len(self.durations), len(self.params)

    @property
    def size(self) -> int:
        a, b, c = self.shape
        return a * b * c

    def fault(self, i: int, j: int, k: int) -> Fault:
        return Fault(self.type, self.sensor, self.starts[i], self.durations[j], self.params[k])


class Space:
    """The grid that a search may use. Every method compared in the evaluation
    draws from the same Space, so none can use a finer grid than another."""

    def __init__(self, lanes: list[Lane], name: str):
        self.lanes = lanes
        self.name = name

    @property
    def size(self) -> int:
        return sum(lane.size for lane in self.lanes)

    @staticmethod
    def _steps(step: float, top: float) -> tuple[float, ...]:
        return tuple(round(step * k, 6) for k in range(1, int(round(top / step)) + 1))

    @classmethod
    def fine(cls, device: Device, scenarios: list[str] | None = None, types: list[str] | None = None) -> "Space":
        f = device.raw["faults"]
        lanes = []
        for sc in scenarios or list(device.scenarios):
            length = device.scenarios[sc].length_s
            starts = tuple(float(v) for v in np.arange(0, length, f["start_step_s"]))
            durations = cls._steps(f["duration_step_s"], f["max_duration_s"])
            lanes += cls._lanes(device, sc, types, starts, durations, coarse=False)
        return cls(lanes, "fine")

    @classmethod
    def small(cls, device: Device, scenario: str, n_starts: int = 12, n_durations: int = 12,
              types: list[str] | None = None) -> "Space":
        """A grid small enough to search completely."""
        f = device.raw["faults"]
        length = device.scenarios[scenario].length_s
        q = device.dt
        starts = tuple(round(round(v / q) * q, 6) for v in np.linspace(0, length * 0.75, n_starts))
        durations = tuple(round(round(f["max_duration_s"] * k / n_durations / q) * q, 6)
                          for k in range(1, n_durations + 1))
        return cls(cls._lanes(device, scenario, types, starts, durations, coarse=True), "small")

    @staticmethod
    def _lanes(device, sc, types, starts, durations, coarse) -> list[Lane]:
        return [Lane(sc, s.name, t, starts, durations, param_levels(t, device, coarse))
                for s in device.sensors for t in types_for(s) if types is None or t in types]

    def contains(self, scenario: str, fault: Fault) -> bool:
        return any(l.scenario == scenario and l.sensor == fault.sensor and l.type == fault.type
                   and fault.start_s in l.starts and fault.duration_s in l.durations and fault.param in l.params
                   for l in self.lanes)


def validate(fault: Fault, device: Device, scenario: Scenario) -> None:
    """Rejects nonsense from the command line or the dashboard."""
    s = device.sensor(fault.sensor)
    if fault.type not in types_for(s):
        raise ValueError(f"'{fault.type}' does not apply to {s.title}")
    if not (0 <= fault.start_s <= scenario.length_s) or not (0 <= fault.duration_s <= scenario.length_s):
        raise ValueError("start and duration must lie inside the scenario")
    if not np.isfinite(fault.param) or abs(fault.param) > (device.raw["faults"]["max_delay_s"]
                                                          if fault.type == "delay" else 1.0):
        raise ValueError("fault size is out of range")
