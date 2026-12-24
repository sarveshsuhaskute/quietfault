"""Loads devices/<name>/device.yaml. Everything device specific comes from there."""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(os.environ.get("QF_ROOT", Path(__file__).resolve().parent.parent))
DEVICES_DIR = ROOT / "devices"

GUARDS = ("range", "max_on", "rate", "stuck", "response", "cross")
"""All guards, simplest first. The order is the tie-break when several work."""

GUARD_TITLES = {
    "range": "Range check",
    "max_on": "Maximum actuator-on time",
    "rate": "Rate-of-change check",
    "stuck": "Stuck-sensor check",
    "response": "Actuator-response check",
    "cross": "Cross-check between two sensors",
}

GUARD_CODES = {"range": 10, "rate": 11, "stuck": 12, "response": 13, "max_on": 14, "cross": 15}

WARNING_BITS = {"alarm": 1, "uart": 2, "safe_state": 3}

MAX_PARAMS, MAX_STATES, MAX_SENSORS, MAX_HAZARDS, MAX_EVENTS = 16, 8, 3, 4, 24


class DeviceError(ValueError):
    """device.yaml is wrong or incomplete."""


@dataclass(frozen=True)
class Sensor:
    index: int
    name: str
    title: str
    kind: str  # "adc" or "digital"
    channel: int
    unit: str = ""
    lo: float = 0.0
    hi: float = 1.0
    noise_sd: float = 0.0
    labels: tuple[str, str] = ("0", "1")

    @property
    def analog(self) -> bool:
        return self.kind == "adc"

    @property
    def span(self) -> float:
        return self.hi - self.lo


@dataclass(frozen=True)
class Hazard:
    index: int
    name: str
    title: str
    state: int
    state_name: str
    above: bool
    limit: float
    hold_s: float
    while_on: int  # -1 when it does not depend on an actuator
    driver_act: int
    driver_on: bool


@dataclass(frozen=True)
class Scenario:
    name: str
    title: str
    length_s: float
    params: tuple[float, ...]
    events: tuple[tuple[float, int, float], ...]


@dataclass
class Device:
    name: str
    raw: dict[str, Any]
    dir: Path
    sensors: list[Sensor] = field(default_factory=list)
    hazards: list[Hazard] = field(default_factory=list)
    scenarios: dict[str, Scenario] = field(default_factory=dict)

    @property
    def title(self) -> str:
        return self.raw["title"]

    @property
    def dt(self) -> float:
        return float(self.raw["model"]["dt_s"])

    @property
    def states(self) -> list[str]:
        return self.raw["model"]["states"]

    @property
    def main_state(self) -> int:
        return self.states.index(self.raw["model"]["main_state"])

    @property
    def grace_s(self) -> float:
        return float(self.raw["grace_s"])

    @property
    def actuators(self) -> list[str]:
        return [a["name"] for a in self.raw["actuators"]]

    @property
    def fw_states(self) -> dict[int, str]:
        return {int(k): v for k, v in self.raw["firmware"]["states"].items()}

    @property
    def max_duration_s(self) -> float:
        return float(self.raw["faults"]["max_duration_s"])

    @property
    def control_s(self) -> float:
        fw = self.raw["firmware"]
        return max(fw["sample_ms"] * fw["samples_per_control"] / 1000.0, self.dt)

    @property
    def warn_mask(self) -> int:
        return sum(1 << WARNING_BITS[w] for w in self.raw["warnings"])

    @property
    def guard_names(self) -> list[str]:
        """Guards this device can use, simplest first."""
        return [g for g in GUARDS if g in self.raw["guards"]]

    @property
    def shipped(self) -> dict[str, dict]:
        return copy.deepcopy(self.raw["shipped"])

    def guard_params(self, name: str, override: dict | None = None) -> dict:
        if name not in self.raw["guards"]:
            raise DeviceError(f"{self.name} has no guard '{name}'")
        params = copy.deepcopy(self.raw["guards"][name])
        params.update(override or {})
        return params

    def sensor(self, name: str) -> Sensor:
        for s in self.sensors:
            if s.name == name:
                return s
        raise DeviceError(f"{self.name} has no sensor '{name}'")

    def hazard(self, index: int) -> Hazard:
        return self.hazards[index]


def _parse(name: str, folder: Path, model: dict[str, float] | None = None) -> Device:
    raw = yaml.safe_load((folder / "device.yaml").read_text())
    unknown = set(model or {}) - set(raw["model"]["params"])
    if unknown:
        raise DeviceError(f"{name}: unknown model parameters {sorted(unknown)}")
    raw["model"]["params"].update(model or {})
    dev = Device(name=name, raw=raw, dir=folder)
    spec = raw["model"]
    states, param_names = spec["states"], list(spec["params"])
    if len(states) > MAX_STATES or len(param_names) > MAX_PARAMS:
        raise DeviceError(f"{name}: too many model states or parameters")
    acts = [a["name"] for a in raw["actuators"]]

    for i, s in enumerate(raw["sensors"]):
        dev.sensors.append(Sensor(
            index=i, name=s["name"], title=s["title"], kind=s["kind"], channel=int(s["channel"]),
            unit=s.get("unit", ""), lo=float(s.get("lo", 0)), hi=float(s.get("hi", 1)),
            noise_sd=float(s.get("noise_sd", 0)), labels=(s.get("open", "0"), s.get("closed", "1"))))
    for i, h in enumerate(raw["hazards"]):
        if ("above" in h) == ("below" in h):
            raise DeviceError(f"{name}: hazard {h['name']} needs either 'above' or 'below'")
        dev.hazards.append(Hazard(
            index=i, name=h["name"], title=h["title"], state=states.index(h["state"]), state_name=h["state"],
            above="above" in h, limit=float(h.get("above", h.get("below"))), hold_s=float(h["hold_s"]),
            while_on=acts.index(h["while_on"]) if "while_on" in h else -1,
            driver_act=acts.index(h["driver"]["actuator"]), driver_on=bool(h["driver"]["active"])))
    for key, sc in raw["scenarios"].items():
        values = {**spec["params"], **sc.get("params", {})}
        unknown = set(values) - set(param_names)
        if unknown:
            raise DeviceError(f"{name}/{key}: unknown model parameters {sorted(unknown)}")
        events = tuple((float(e["t"]), param_names.index(e["param"]), float(e["value"]))
                       for e in sc.get("events", []))
        dev.scenarios[key] = Scenario(key, sc["title"], float(sc["length_s"]),
                                      tuple(float(values[p]) for p in param_names), events)
    if len(dev.sensors) > MAX_SENSORS or len(dev.hazards) > MAX_HAZARDS:
        raise DeviceError(f"{name}: too many sensors or hazards")
    if any(len(s.events) > MAX_EVENTS for s in dev.scenarios.values()):
        raise DeviceError(f"{name}: too many events in a scenario")
    for g in list(raw["guards"]) + list(raw["shipped"]):
        if g not in GUARDS:
            raise DeviceError(f"{name}: unknown guard '{g}'")
    sample, dt_ms = raw["firmware"]["sample_ms"], spec["dt_s"] * 1000
    if abs(dt_ms / sample - round(dt_ms / sample)) > 1e-9 or round(dt_ms / sample) < 1:
        raise DeviceError(f"{name}: the physics step ({dt_ms} ms) must be a whole number of samples")
    if dt_ms != sample and raw["firmware"]["samples_per_control"] != 1:
        raise DeviceError(f"{name}: with several samples per physics step, use samples_per_control 1")
    return dev


def list_devices() -> list[str]:
    return sorted(p.parent.name for p in DEVICES_DIR.glob("*/device.yaml"))


@lru_cache(maxsize=None)
def load_device(name: str) -> Device:
    folder = DEVICES_DIR / name
    if name not in list_devices():
        raise DeviceError(f"unknown device '{name}'. Available: {', '.join(list_devices())}")
    return _parse(name, folder)


def changed_device(name: str, model: dict[str, float] | None) -> Device:
    """The same device with other physical parameters, for the evaluation. The
    firmware is unchanged. A value set by a scenario itself still wins."""
    return _parse(name, load_device(name).dir, model) if model else load_device(name)
