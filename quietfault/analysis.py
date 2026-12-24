"""The full pipeline: search, explain, fix, search again, store."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import numpy as np

from . import DISCLAIMER, __version__
from .build import GuardSet, build_native
from .devices import GUARD_TITLES, ROOT, Device, load_device
from .explain import explain
from .faults import TYPE_TITLES, Fault, Lane, Space, describe, param_levels, severity, types_for, validate
from .fixes import compare, false_alarms, test_guards, with_guards
from .runner import SILENT, Runner, RunSpec
from .search import Hit, SearchResult, pareto, quietfault_search, reproduce, robust_version

RESULTS_DIR = Path(os.environ.get("QF_RESULTS", ROOT / "results"))
DEFAULT_BUDGET = 3000
REPRO_SEEDS = range(1, 21)

Progress = Callable[[str, float], None]


def make_runner(device: Device, guards: dict[str, dict], extra: tuple[str, ...] = ()) -> Runner:
    return Runner(device, build_native(device, GuardSet.of(device, guards), extra))


def _hit_dict(device: Device, h: Hit) -> dict:
    return {"scenario": h.scenario, "scenario_title": device.scenarios[h.scenario].title,
            "faults": [h.fault.as_dict()], "text": [describe(h.fault, device)],
            "type_title": TYPE_TITLES[h.fault.type], "severity": h.severity, "magnitude": h.magnitude,
            "duration_s": h.fault.duration_s, "hazard": device.hazard(h.outcome.hazard).title,
            "hazard_s": h.outcome.hazard_s}


def search_summary(device: Device, res: SearchResult) -> dict:
    types = sorted(res.best_per_type().values(), key=lambda h: h.severity)
    return {
        "method": res.method, "runs": res.runs, "grid_size": res.space_size, "wording": res.wording,
        "counts": res.counts, "best": _hit_dict(device, res.best) if res.best else None,
        "per_type": [_hit_dict(device, h) for h in types],
        "tradeoff": [{"duration_s": h.fault.duration_s, "magnitude": h.magnitude, "severity": h.severity,
                      "type": h.fault.type, "scenario": h.scenario, "text": describe(h.fault, device)}
                     for h in pareto(res.hits)],
        "regions": res.regions[:60], "region_count": len(res.regions), "curve": res.curve, "bugs": res.bugs,
    }


# --------------------------------------------------------------- fault map


def fault_map(device: Device, guards: dict[str, dict], scenario: str, sensor: str, ftype: str,
              start_s: float, seed: int = 1, n_durations: int = 24, runner: Runner | None = None) -> dict:
    """Duration against magnitude. Fault types without a magnitude setting are
    mapped as duration against start time, and labelled so."""
    runner = runner or make_runner(device, guards)
    s = device.sensor(sensor)
    f = device.raw["faults"]
    if ftype not in types_for(s):
        raise ValueError(f"'{ftype}' does not apply to {s.title}")
    top = f["max_duration_s"]
    q = device.dt
    durations = [round(round(top * k / n_durations / q) * q, 6) for k in range(1, n_durations + 1)]
    levels = list(param_levels(ftype, device))
    by_start = ftype in ("stuck_last",)
    if by_start:
        length = device.scenarios[scenario].length_s
        rows = sorted({round(round(v / q) * q, 6) for v in np.linspace(0, length * 0.95, 20)} | {start_s})
        faults = [[Fault(ftype, sensor, r, d, 0.0) for d in durations] for r in rows]
    else:
        rows = levels
        faults = [[Fault(ftype, sensor, start_s, d, r) for d in durations] for r in rows]
    flat = [RunSpec(scenario, (x,), seed) for row in faults for x in row]
    outs = runner.run_many(flat)
    cells, n = [], len(durations)
    for i in range(len(rows)):
        part = outs[i * n:(i + 1) * n]
        cells.append([{"v": o.verdict, "m": round(o.peak_error, 4), "s": severity(o.peak_error, d, device),
                       "h": round(o.hazard_s, 1)} for o, d in zip(part, durations)])
    unit = "s" if by_start or ftype == "delay" else s.unit
    scale = 1.0 if by_start or ftype == "delay" else (100.0 if ftype == "scale" else s.span)
    if ftype == "scale":
        unit = "%"
    if ftype == "stuck_value":
        shown = [round(s.lo + r * s.span, 3) for r in rows]
    elif ftype in ("disconnected", "stuck_digital"):
        shown = ["minimum", "maximum"] if ftype == "disconnected" else list(s.labels)
    else:
        shown = [round(r * scale, 3) for r in rows]
    from .faults import PARAM_TITLE

    return {"scenario": scenario, "sensor": sensor, "type": ftype, "start_s": start_s, "seed": seed,
            "durations": durations, "rows": rows, "row_labels": shown, "row_unit": unit,
            "row_title": "Start time" if by_start else PARAM_TITLE[ftype], "by_start": by_start, "cells": cells}


# ---------------------------------------------------------------- pipeline


def analyse(name: str, scenarios: list[str] | None = None, guards: dict[str, dict] | None = None,
            budget: int = DEFAULT_BUDGET, seed: int = 1, types: list[str] | None = None, fix: bool = True,
            max_findings: int = 6, progress: Progress | None = None, extra: tuple[str, ...] = (),
            save: bool = True, maps: bool = True) -> dict:
    """Search one device and return the complete result as plain data."""
    device = load_device(name)
    t0 = time.time()
    say = progress or (lambda stage, share: None)
    scenarios = scenarios or list(device.scenarios)
    for s in scenarios:
        if s not in device.scenarios:
            raise ValueError(f"unknown scenario '{s}'. Available: {', '.join(device.scenarios)}")
    guards = device.shipped if guards is None else guards
    say("compiling firmware", 0.01)
    runner = make_runner(device, guards, extra)
    space = Space.fine(device, scenarios, types)
    part = 0.45 if fix else 0.9
    res = quietfault_search(runner, space, budget, seed,
                            lambda stage, n, total: say(stage, 0.02 + part * n / max(total, 1)))

    say("explaining the failures", part + 0.05)
    chosen = sorted(res.best_per_type().values(), key=lambda h: h.severity)[:max_findings]
    findings = []
    for h in chosen:
        item = _hit_dict(device, h)
        item["explain"] = explain(runner, h.scenario, (h.fault,), seed)
        item["reproduction"] = reproduce(runner, h.scenario, (h.fault,), REPRO_SEEDS)
        robust = robust_version(runner, res, h, REPRO_SEEDS)
        item["robust"] = {**_hit_dict(device, robust[0]), "reproduction": robust[1],
                          "same": robust[0].fault == h.fault} if robust else None
        findings.append(item)

    result = {
        "version": __version__, "disclaimer": DISCLAIMER, "device": name, "device_title": device.title,
        "scenarios": scenarios, "seed": seed, "budget": budget, "types": types,
        "guards": guards, "guards_label": GuardSet.of(device, guards).label(),
        "firmware_build": runner.build.id, "search": search_summary(device, res), "findings": findings,
        "false_alarms": false_alarms(runner), "fix": None,
        "severity_rule": "severity = (magnitude + duration / longest allowed duration) / 2; magnitude = largest "
                         "reading error caused, as a share of the sensor span",
    }
    if maps and res.best:
        f = res.best.fault
        result["map"] = fault_map(device, guards, res.best.scenario, f.sensor, f.type, f.start_s, seed, runner=runner)

    if fix and findings:
        for n, item in enumerate(findings):
            say("testing safety checks", 0.52 + 0.2 * n / len(findings))
            cases = [(x["scenario"], tuple(Fault.from_dict(f) for f in x["faults"]))
                     for x in (item, item["robust"]) if x and not x.get("same")]
            item["guards"] = test_guards(device, guards, cases)
        best = findings[0]
        rec = best["guards"]["recommended"]
        if rec:
            result["fix"] = apply_fix(device, guards, tuple(rec), res, budget, seed, scenarios, types,
                                      lambda stage, share: say(stage, 0.74 + 0.24 * share), maps)
        else:
            result["fix"] = {"guards": None, "added": [], "text": best["guards"]["text"]}
    result["seconds"] = round(time.time() - t0, 2)
    if save:
        store(result)
    say("done", 1.0)
    return result


def apply_fix(device: Device, base: dict[str, dict], add: tuple[str, ...], before: SearchResult, budget: int,
              seed: int, scenarios: list[str], types: list[str] | None, say: Progress, maps: bool = True) -> dict:
    """Repeats the whole search with the check switched on, because the check
    may only move the problem to a different fault."""
    guards = with_guards(device, base, add)
    runner = make_runner(device, guards)
    res = quietfault_search(runner, Space.fine(device, scenarios, types), budget, seed,
                            lambda stage, n, total: say("searching again with the check on", n / max(total, 1)))
    known = False
    if res.best:  # was this fault already possible before the fix?
        spec = RunSpec(res.best.scenario, (res.best.fault,), seed)
        known = make_runner(device, base).run(spec).verdict == SILENT
    out = {
        "guards": guards, "added": list(add), "title": " + ".join(GUARD_TITLES[g] for g in add),
        "search": search_summary(device, res), "change": compare(before.best, res.best, known),
        "false_alarms": false_alarms(runner, 100),
    }
    if maps and before.best:
        f = before.best.fault
        out["map"] = fault_map(device, guards, before.best.scenario, f.sensor, f.type, f.start_s, seed, runner=runner)
    return out


# ------------------------------------------------------- one fault, by hand


def try_fault(name: str, scenario: str, faults: list[Fault], guards: dict[str, dict] | None = None,
              seed: int = 1) -> dict:
    device = load_device(name)
    if scenario not in device.scenarios:
        raise ValueError(f"unknown scenario '{scenario}'")
    for f in faults:
        validate(f, device, device.scenarios[scenario])
    runner = make_runner(device, device.shipped if guards is None else guards)
    healthy = runner.run(RunSpec(scenario, (), seed))
    info = explain(runner, scenario, tuple(faults), seed)
    info["healthy_verdict"] = healthy.verdict
    info["firmware_bug"] = healthy.verdict != "safe"
    info["counts_as_silent"] = info["verdict"] == SILENT and not info["firmware_bug"]
    info["severity"] = max((severity(info["magnitude"], f.duration_s, device) for f in faults), default=0.0)
    return info


# -------------------------------------------------------------- pair mode


def pair_search(name: str, scenarios: list[str] | None = None, guards: dict[str, dict] | None = None,
                max_runs: int = 2000, seed: int = 1) -> dict:
    """Optional: two faults at once. Only pairs whose single faults are both
    not silent on their own count. Severity is the sum of both."""
    device = load_device(name)
    guards = device.shipped if guards is None else guards
    runner = make_runner(device, guards)
    rng = np.random.default_rng(seed)
    space = Space.fine(device, scenarios)
    lanes: dict[str, list[Lane]] = {}
    for lane in space.lanes:
        lanes.setdefault(lane.scenario, []).append(lane)
    base = {s: runner.run(RunSpec(s, (), seed)) for s in lanes}
    ok = [s for s in lanes if base[s].verdict == "safe"]
    used, found = 0, []

    def pick(lane: Lane) -> Fault:
        i, _, k = (int(rng.integers(0, n)) for n in lane.shape)
        j = min(int(rng.integers(0, lane.shape[1])), int(rng.integers(0, lane.shape[1])))
        return lane.fault(i, j, k)

    def score(sc: str, fs: tuple[Fault, ...], peak: float) -> float:
        d = sum(f.duration_s for f in fs) / device.max_duration_s
        return round(0.5 * peak + 0.5 * d, 6)

    def judge(cands: list[tuple[str, tuple[Fault, Fault]]]) -> list[tuple[float, str, tuple[Fault, Fault]]]:
        nonlocal used
        cands = cands[: max(0, (max_runs - used) // 3)]
        used += 3 * len(cands)
        specs = [RunSpec(s, x, seed) for s, fs in cands for x in (fs, fs[:1], fs[1:])]
        outs = runner.run_many(specs)
        good = []
        for n, (s, fs) in enumerate(cands):
            both, a, b = outs[3 * n: 3 * n + 3]
            if both.verdict == SILENT and a.verdict != SILENT and b.verdict != SILENT:
                good.append((score(s, fs, both.peak_error), s, fs))
        return good

    while ok and used + 3 <= max_runs * 0.6:
        cands = []
        for _ in range(64):
            s = ok[int(rng.integers(0, len(ok)))]
            a, b = rng.choice(len(lanes[s]), size=2, replace=False)
            cands.append((s, (pick(lanes[s][int(a)]), pick(lanes[s][int(b)]))))
        found += judge(cands)
    found.sort(key=lambda x: (x[0], x[1], x[2]))
    top = found[:4]
    step = device.raw["faults"]["duration_step_s"]
    while top and used + 3 <= max_runs:
        cands = []
        for _, s, fs in top:
            for n in (0, 1):
                for cut in (8, 4, 1):
                    d = round(fs[n].duration_s - cut * step, 6)
                    if d > 0:
                        g = Fault(fs[n].type, fs[n].sensor, fs[n].start_s, d, fs[n].param)
                        cands.append((s, (g, fs[1]) if n == 0 else (fs[0], g)))
        got = judge(cands)
        merged = sorted(set(top) | set(got), key=lambda x: (x[0], x[1], x[2]))[:4]
        if merged == top:
            break
        top = merged
    return {"device": name, "mode": "pairs", "runs": used, "max_runs": max_runs, "seed": seed,
            "pairs_found": len(found), "wording": "smallest found",
            "best": [{"scenario": s, "severity": v, "faults": [f.as_dict() for f in fs],
                      "text": [describe(f, device) for f in fs]} for v, s, fs in top]}


# ----------------------------------------------------------------- storage


def result_id(result: dict) -> str:
    key = json.dumps([result[k] for k in ("device", "scenarios", "seed", "budget", "types", "guards",
                                          "firmware_build")], sort_keys=True)
    return f"{result['device']}-{hashlib.blake2b(key.encode(), digest_size=3).hexdigest()}"


def store(result: dict) -> str:
    result["id"] = result_id(result)
    result.setdefault("created", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    save_result(result)
    return result["id"]


def save_result(result: dict) -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULTS_DIR / f"{result['id']}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result))
    tmp.replace(path)


def load_result(rid: str) -> tuple[dict, int]:
    """Accepts 'tank-1a2b3c' or 'tank-1a2b3c.2' (second finding)."""
    m = re.fullmatch(r"([a-z0-9_]+-[0-9a-f]{6})(?:\.(\d+))?", rid)
    if not m:
        raise ValueError(f"'{rid}' is not a result id. It looks like tank-1a2b3c")
    path = RESULTS_DIR / f"{m[1]}.json"
    if not path.exists():
        raise ValueError(f"no stored result '{m[1]}'. Run: quietfault search <device>")
    result = json.loads(path.read_text())
    n = int(m[2] or 1)
    if result["findings"] and not 1 <= n <= len(result["findings"]):
        raise ValueError(f"{m[1]} has findings 1 to {len(result['findings'])}")
    return result, n - 1


def list_results() -> list[dict]:
    out = []
    for p in RESULTS_DIR.glob("*-*.json"):
        try:
            r = json.loads(p.read_text())
            best = r["search"]["best"]
            out.append({"id": r["id"], "device": r["device"], "device_title": r["device_title"],
                        "created": r["created"], "scenarios": r["scenarios"], "guards_label": r["guards_label"],
                        "best": best["text"][0] if best else None, "severity": best["severity"] if best else None})
        except (KeyError, ValueError):
            continue
    return sorted(out, key=lambda r: r["created"], reverse=True)
