"""Replays results on the ATmega328P machine code in simavr and compares them
with the fast backend. Differences are reported, never hidden."""

from __future__ import annotations

from .build import Build, GuardSet, avr_missing, build_avr, build_native
from .devices import Device
from .faults import Fault
from .runner import Runner, RunSpec


def time_tolerance(device: Device) -> float:
    """Two backends agree in time when they differ by at most one control step."""
    return device.control_s


def compare_outcomes(device: Device, native, avr) -> dict:
    tol = time_tolerance(device) + 1e-6
    same_time = lambda a, b: (a < 0) == (b < 0) and abs(a - b) <= tol  # noqa: E731
    checks = {
        "verdict": native.verdict == avr.verdict,
        "hazard": native.hazard == avr.hazard,
        "hazard_time": same_time(native.hazard_s, avr.hazard_s),
        "warning_time": same_time(native.warn_s, avr.warn_s),
        "error_code": native.error_code == avr.error_code and native.codes == avr.codes,
        "watchdog_resets": native.watchdog_resets == avr.watchdog_resets,
    }
    identical = native.output_hash == avr.output_hash
    differ = [k for k, ok in checks.items() if not ok]
    if not differ:
        note = ("Every pin change and every UART byte happened in the same simulation step."
                if identical else "Same result; some outputs happened in a neighbouring simulation step.")
    else:
        parts = []
        for k in differ:
            attr = {"hazard_time": "hazard_s", "warning_time": "warn_s"}.get(k, k)
            parts.append(f"{k.replace('_', ' ')}: native {getattr(native, attr)}, AVR {getattr(avr, attr)}")
        note = ("The backends disagree on " + "; ".join(parts) + ". The physics, sensors and faults are the same "
                "code on both sides, so the cause is in the firmware: integer width (int is 16 bit on the AVR), "
                "interrupt timing or the HAL.")
    return {"agree": not differ, "identical": identical, "differs": differ, "note": note,
            "native": _brief(native), "avr": _brief(avr)}


def _brief(o) -> dict:
    return {"verdict": o.verdict, "hazard": o.hazard, "hazard_s": o.hazard_s, "warn_s": o.warn_s,
            "error_code": o.error_code, "watchdog_resets": o.watchdog_resets}


def confirm_runs(device: Device, guards: dict[str, dict], specs: list[RunSpec],
                 extra: tuple[str, ...] = ()) -> dict:
    """Runs all specs on both backends."""
    missing = avr_missing()
    if missing:
        return {"done": False, "reason": missing, "items": []}
    gs = GuardSet.of(device, guards)
    avr: Build = build_avr(device, gs, extra)
    a = Runner(device, build_native(device, gs, extra)).run_many(specs)
    b = Runner(device, avr).run_many(specs)
    items = [{"scenario": s.scenario, "faults": [f.as_dict() for f in s.faults], "seed": s.seed,
              **compare_outcomes(device, x, y)} for s, x, y in zip(specs, a, b)]
    return {"done": True, "items": items, "agreed": sum(i["agree"] for i in items), "total": len(items),
            "identical": sum(i["identical"] for i in items), "flash_bytes": avr.flash_bytes,
            "ram_bytes": avr.ram_bytes, "mcu": "ATmega328P at 16 MHz in simavr"}


def confirm_result(device: Device, result: dict) -> dict:
    """Replays every final fault of a stored result, its healthy runs, and the
    worst fault on the repaired firmware."""
    seed = result["seed"]
    guards = result["guards"]
    finals = [(f["scenario"], tuple(Fault.from_dict(x) for x in f["faults"])) for f in result["findings"]]
    healthy = [RunSpec(s, (), seed) for s in result["scenarios"]]
    out = {"original": confirm_runs(device, guards, healthy + [RunSpec(s, f, seed) for s, f in finals])}
    fix = result.get("fix") or {}
    if fix.get("guards") and finals:
        s, f = finals[0]
        out["fixed"] = confirm_runs(device, fix["guards"], [RunSpec(s, (), seed), RunSpec(s, f, seed)])
    parts = [p for p in out.values()]
    out["done"] = all(p["done"] for p in parts)
    if not out["done"]:
        out["reason"] = next(p["reason"] for p in parts if not p["done"])
    out["agreed"] = sum(p.get("agreed", 0) for p in parts)
    out["total"] = sum(p.get("total", 0) for p in parts)
    return out
