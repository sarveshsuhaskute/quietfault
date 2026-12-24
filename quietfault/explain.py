"""Explains a run from its recorded trace. No sentence here is free text about
a result: each one is filled in from a measured number or a rule."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .build import GuardSet
from .csim import WARN_KINDS
from .devices import GUARD_TITLES, Device, Hazard
from .faults import Fault, describe
from .runner import LOUD, SAFE, SILENT, Outcome, Runner, RunSpec

# trace columns, see record() in sim/qfsim.c
T, STATE0, TRUTH0, READ0, ACT0, ALARM, FWSTATE, CODE = 0, 1, 9, 12, 15, 17, 18, 19


@dataclass
class Traces:
    outcome: Outcome
    faulty: np.ndarray
    healthy: np.ndarray


def record(runner: Runner, scenario: str, faults: tuple[Fault, ...], seed: int) -> Traces:
    big = 10**9  # full resolution
    out, faulty = runner.trace(RunSpec(scenario, faults, seed), max_points=big)
    _, healthy = runner.trace(RunSpec(scenario, (), seed), max_points=big)
    return Traces(out, faulty, healthy)


def _intervals(mask: np.ndarray, gap: int) -> list[tuple[int, int]]:
    """[start, end) index ranges where mask is true, joining gaps <= gap."""
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    cuts = np.flatnonzero(np.diff(idx) > gap + 1)
    starts = np.r_[idx[0], idx[cuts + 1]]
    ends = np.r_[idx[cuts], idx[-1]] + 1
    return list(zip(starts.tolist(), ends.tolist()))


def wrong_decision(device: Device, tr: Traces, hazard: Hazard, start_s: float) -> dict | None:
    """The start of the longest stretch, between fault start and hazard, in
    which the actuator pushes towards the hazard while it does not do so in the
    healthy run with the same noise."""
    n = min(len(tr.faulty), len(tr.healthy))
    t = tr.faulty[:n, T]
    col = ACT0 + hazard.driver_act
    pushing = (tr.faulty[:n, col] > 0.5) == hazard.driver_on
    healthy = (tr.healthy[:n, col] > 0.5) == hazard.driver_on
    window = (t >= start_s - 1e-6) & (t <= tr.outcome.hazard_s + 1e-6)
    gap = int(round(2 * device.control_s / device.dt))
    spans = _intervals(pushing & ~healthy & window, gap)
    if not spans:
        return None
    a, b = max(spans, key=lambda s: (s[1] - s[0], -s[0]))
    was_pushing = a > 0 and pushing[a - 1]
    name = device.raw["actuators"][hazard.driver_act]["title"].lower()
    word = "on" if hazard.driver_on else "off"
    other = "off" if hazard.driver_on else "on"
    text = (f"kept the {name} {word}, while the healthy firmware switched it {other}" if was_pushing
            else f"switched the {name} {word}, while the healthy firmware kept it {other}")
    row = tr.faulty[a]
    return {"t": float(row[T]), "text": text, "lasted_s": float(t[b - 1] - t[a]),
            "true_value": float(row[TRUTH0]), "reading": float(row[READ0]),
            "fw_state": device.fw_states.get(int(row[FWSTATE]), str(int(row[FWSTATE])))}


def control_readings(device: Device, trace: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(time, average reading, average code) exactly as the firmware saw them:
    one value per control step, starting with the sample of the first tick."""
    n = device.raw["firmware"]["samples_per_control"]
    s = device.sensors[0]
    codes = trace[1:, CODE]
    m = len(codes) // n
    avg = codes[: m * n].reshape(m, n).mean(axis=1)
    value = s.lo + s.span * (avg / 1023.0 - 0.1) / 0.8
    return trace[1:, T][n - 1:: n][:m], value, avg


def _code_to_unit(device: Device, code: float) -> float:
    s = device.sensors[0]
    return s.lo + s.span * (code / 1023.0 - 0.1) / 0.8


def check_report(device: Device, guards: GuardSet, tr: Traces, start_s: float) -> list[dict]:
    """For every check: is it in this firmware, what did it measure up to the
    end of the grace period, and what is its limit."""
    end = tr.outcome.hazard_s + device.grace_s if tr.outcome.hazard >= 0 else tr.faulty[-1, T]
    trace = tr.faulty[tr.faulty[:, T] <= end + 1e-6]
    t, value, code = control_readings(device, trace)
    unit = device.sensors[0].unit
    during = t >= start_s
    if not during.any():
        during = np.ones_like(t, dtype=bool)
    on = trace[1:, ACT0] > 0.5
    out = []

    def add(name: str, title: str, present: bool, measured: str, limit: str, crossed: bool | None):
        if not present:
            status = "missing"
        elif crossed is None:
            status = "not triggered"
        else:
            status = "limit reached" if crossed else "limit not reached"
        out.append({"check": name, "title": title, "present": present, "measured": measured, "limit": limit,
                    "status": status})

    for c in device.raw["firmware"].get("builtin_checks", []):
        if "above" in c:
            m = float(value[during].max())
            add("builtin", c["title"] if "title" in c else c["name"].capitalize(), True,
                f"highest reading {m:.1f} {unit}", f"above {c['above']} {unit}", m > c["above"])
        else:
            m = float(value[during].min())
            add("builtin", c["title"] if "title" in c else c["name"].capitalize(), True,
                f"lowest reading {m:.1f} {unit}", f"below {c['below']} {unit}", m < c["below"])

    for name in device.guard_names:
        present = name in guards.names
        p = guards.params(name) if present else device.guard_params(name)
        crossed: bool | None = None
        if name == "range":
            lo, hi = _code_to_unit(device, p["lo_code"]), _code_to_unit(device, p["hi_code"])
            measured = f"readings from {value[during].min():.1f} to {value[during].max():.1f} {unit}"
            limit = f"allowed {lo:.1f} to {hi:.1f} {unit}"
            crossed = bool((code[during] < p["lo_code"]).any() or (code[during] > p["hi_code"]).any())
        elif name == "rate":
            step = np.abs(np.diff(value, prepend=value[:1]))[during].max()
            measured = f"largest jump {step:.2f} {unit} in {device.control_s:g} s"
            limit = f"{p['max_step']:g} {unit}"
            crossed = bool(step > p["max_step"])
        elif name == "stuck":
            raw = trace[1:, CODE]
            same = _intervals(np.r_[False, raw[1:] == raw[:-1]], 0)
            longest = max((b - a for a, b in same), default=0) * device.dt
            measured = f"reading frozen for at most {longest:.0f} s"
            limit = f"{p['limit_s']:g} s"
            crossed = bool(longest >= p["limit_s"] + device.control_s)
        elif name == "response":
            measured = _response_text(device, t, value, trace, p, unit)
            limit = f"at least {p['min_change']:+g} {unit} every {p['window_s']:g} s"
        elif name == "max_on":
            longest = max((b - a for a, b in _intervals(on, 0)), default=0) * device.dt
            title = device.raw["actuators"][0]["title"].lower()
            measured = f"{title} on for at most {longest:.0f} s"
            limit = f"{p['limit_s']:g} s"
            crossed = bool(longest >= p["limit_s"])
        else:
            measured = "the two sensors did not contradict each other for long enough" if present else ""
            limit = f"contradiction for {p['hold_s']:g} s"
        add(name, GUARD_TITLES[name], present, measured, limit, crossed)
    return out


def _response_text(device: Device, t, value, trace, p: dict, unit: str) -> str:
    """Smallest movement of the reading over one window with the actuator on."""
    n = device.raw["firmware"]["samples_per_control"]
    on = (trace[1:, ACT0] > 0.5)[n - 1:: n][: len(t)]
    w = int(round(p["window_s"] / device.control_s))
    sign = 1 if p["min_change"] >= 0 else -1
    worst = None
    for a, b in _intervals(on, 0):
        for k in range(a, b - w, max(1, w // 4)):
            ch = sign * float(value[k + w] - value[k])
            worst = ch if worst is None else min(worst, ch)
    if worst is None:
        return "actuator was never on for a full window"
    return f"weakest response {sign * worst:+.2f} {unit} in {p['window_s']:g} s"


def explain(runner: Runner, scenario: str, faults: tuple[Fault, ...], seed: int, points: int = 700) -> dict:
    """Everything the report, the replay and the command line show for a run."""
    device, guards = runner.device, runner.build.guards
    tr = record(runner, scenario, faults, seed)
    out = tr.outcome
    start = min((f.start_s for f in faults), default=0.0)
    markers = [{"kind": "fault_start", "t": f.start_s, "label": "Fault starts"} for f in faults if f.duration_s > 0]
    markers += [{"kind": "fault_end", "t": f.start_s + f.duration_s, "label": "Fault ends"}
                for f in faults if f.duration_s > 0]
    info: dict = {
        "scenario": scenario, "faults": [f.as_dict() for f in faults], "seed": seed, "verdict": out.verdict,
        "text": [describe(f, device) for f in faults], "hazard": None, "wrong_decision": None,
        "warning": None, "magnitude": out.peak_error, "checks": [], "chain": [],
    }
    if out.warned:
        info["warning"] = {"t": out.warn_s, "channel": WARN_KINDS[out.warn_kind], "code": out.error_code,
                           "code_text": device.raw["firmware"].get("errors", {}).get(out.error_code)
                           or _code_name(out.error_code),
                           "late": out.verdict == SILENT}
        markers.append({"kind": "warning", "t": out.warn_s, "label": "Warning"})
    if out.hazard >= 0:
        hz = device.hazard(out.hazard)
        info["hazard"] = {"name": hz.name, "title": hz.title, "t": out.hazard_s, "state": hz.state_name,
                          "limit": hz.limit, "above": hz.above, "hold_s": hz.hold_s}
        markers.append({"kind": "hazard", "t": out.hazard_s, "label": hz.title})
        wd = wrong_decision(device, tr, hz, start)
        info["wrong_decision"] = wd
        if wd:
            markers.append({"kind": "wrong_decision", "t": wd["t"], "label": "Wrong decision"})
        info["checks"] = check_report(device, guards, tr, start)
        info["chain"] = [d.split(" (from")[0] for d in info["text"]]
        if wd:
            info["chain"].append("firmware " + wd["text"].split(",")[0])
        end = "warning given" if out.verdict == LOUD else ("warning too late" if out.warned else "no warning")
        info["chain"] += [hz.title.lower(), end]
    info["markers"] = sorted(markers, key=lambda m: m["t"])
    info["series"] = series(device, tr, points)
    return info


def _code_name(code: int) -> str | None:
    from .devices import GUARD_CODES

    names = {v: GUARD_TITLES[k] for k, v in GUARD_CODES.items()}
    names |= {20: "High reading alarm", 21: "Low reading alarm", 22: "Door open alarm", 30: "Missed deadline"}
    return names.get(code)


def series(device: Device, tr: Traces, points: int) -> dict:
    """Thinned traces for drawing. Every row where a pin or state changes is kept."""
    f = tr.faulty
    n = min(len(f), len(tr.healthy))
    keep = np.zeros(len(f), dtype=bool)
    keep[:: max(1, len(f) // points)] = True
    keep[-1] = True
    changes = np.flatnonzero((np.diff(f[:, ACT0:FWSTATE + 1], axis=0) != 0).any(axis=1)) + 1
    keep[changes] = keep[changes - 1] = True
    rows = np.flatnonzero(keep)
    r = lambda a, d=3: np.round(a.astype(float), d).tolist()  # noqa: E731
    out = {"t": r(f[rows, T]), "states": {}, "sensors": {}, "actuators": {}, "alarm": r(f[rows, ALARM], 0),
           "fw_state": [int(v) for v in f[rows, FWSTATE]]}
    for i, name in enumerate(device.states):
        out["states"][name] = r(f[rows, STATE0 + i])
    for s in device.sensors:
        out["sensors"][s.name] = {"true": r(f[rows, TRUTH0 + s.index]), "reading": r(f[rows, READ0 + s.index])}
    for i, name in enumerate(device.actuators):
        out["actuators"][name] = r(f[rows, ACT0 + i], 0)
    hr = np.minimum(rows, n - 1)
    out["healthy"] = {"main": r(tr.healthy[hr, STATE0 + device.main_state]), "actuator": r(tr.healthy[hr, ACT0], 0)}
    return out


def verdict_text(v: str) -> str:
    return {SAFE: "Safe: no hazard happened", LOUD: "Loud: the hazard happened, but a warning was given",
            SILENT: "Silent: the hazard happened and nobody was warned in time"}[v]
