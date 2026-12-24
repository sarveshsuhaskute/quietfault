"""ctypes mirror of sim/qfsim.h."""

from __future__ import annotations

import ctypes as C
from functools import lru_cache

import numpy as np

from .build import Build
from .devices import Device, Scenario
from .faults import TYPES, Fault

TRACE_COLS = 20
WARN_KINDS = {0: None, 1: "alarm output", 2: "UART error code", 3: "safe state"}


class SensorCfg(C.Structure):
    _fields_ = [("kind", C.c_int32), ("channel", C.c_int32), ("lo", C.c_double), ("hi", C.c_double),
                ("noise_sd", C.c_double)]


class HazardCfg(C.Structure):
    _fields_ = [("state", C.c_int32), ("above", C.c_int32), ("limit", C.c_double), ("hold_s", C.c_double),
                ("act", C.c_int32), ("pad", C.c_int32)]


class EventCfg(C.Structure):
    _fields_ = [("t", C.c_double), ("param", C.c_int32), ("pad", C.c_int32), ("value", C.c_double)]


class FaultCfg(C.Structure):
    _fields_ = [("type", C.c_int32), ("sensor", C.c_int32), ("start_s", C.c_double), ("duration_s", C.c_double),
                ("param", C.c_double)]


class Config(C.Structure):
    _fields_ = [
        ("dt_s", C.c_double), ("end_s", C.c_double), ("grace_s", C.c_double), ("noise_seed", C.c_uint64),
        ("n_sensors", C.c_int32), ("n_hazards", C.c_int32), ("n_events", C.c_int32), ("n_faults", C.c_int32),
        ("run_to_end", C.c_int32), ("trace_every", C.c_int32), ("warn_mask", C.c_int32), ("pad", C.c_int32),
        ("params", C.c_double * 16), ("sensors", SensorCfg * 3), ("hazards", HazardCfg * 4),
        ("events", EventCfg * 24), ("faults", FaultCfg * 2),
    ]


class RawResult(C.Structure):
    _fields_ = [
        ("hazard", C.c_int32), ("warn_kind", C.c_int32), ("hazard_s", C.c_double), ("warn_s", C.c_double),
        ("peak_error", C.c_double), ("end_s", C.c_double), ("error_code", C.c_int32),
        ("watchdog_resets", C.c_int32), ("switches", C.c_int32), ("trace_rows", C.c_int32),
        ("error_codes", C.c_uint64), ("output_hash", C.c_uint64),
    ]


def make_config(device: Device, scenario: Scenario, faults: tuple[Fault, ...], seed: int,
                run_to_end: bool = False, trace_every: int = 1) -> Config:
    if len(faults) > 2:
        raise ValueError("at most two faults per run")
    c = Config()
    c.dt_s, c.end_s, c.grace_s, c.noise_seed = device.dt, scenario.length_s, device.grace_s, seed
    c.run_to_end, c.trace_every, c.warn_mask = int(run_to_end), trace_every, device.warn_mask
    for i, v in enumerate(scenario.params):
        c.params[i] = v
    c.n_sensors = len(device.sensors)
    for i, s in enumerate(device.sensors):
        c.sensors[i] = SensorCfg(0 if s.analog else 1, s.channel, s.lo, s.hi, s.noise_sd)
    c.n_hazards = len(device.hazards)
    for i, h in enumerate(device.hazards):
        c.hazards[i] = HazardCfg(h.state, int(h.above), h.limit, h.hold_s, h.while_on, 0)
    c.n_events = len(scenario.events)
    for i, (t, p, v) in enumerate(scenario.events):
        c.events[i] = EventCfg(t, p, 0, v)
    c.n_faults = len(faults)
    for i, f in enumerate(faults):
        c.faults[i] = FaultCfg(TYPES[f.type], device.sensor(f.sensor).index, f.start_s, f.duration_s, f.param)
    return c


@lru_cache(maxsize=64)
def load(lib: str, hexfile: str = "") -> C.CDLL:
    dll = C.CDLL(lib)
    sizes = (C.c_int32 * 4)()
    dll.qf_struct_sizes(sizes)
    expected = [C.sizeof(Config), C.sizeof(RawResult), TRACE_COLS, C.sizeof(FaultCfg)]
    if list(sizes) != expected:
        raise RuntimeError(f"C and Python structs differ: {list(sizes)} vs {expected}")
    dll.qf_run.argtypes = [C.POINTER(Config), C.POINTER(RawResult), C.POINTER(C.c_float), C.c_int32]
    dll.qf_run.restype = C.c_int32
    if hexfile:
        dll.qf_load_hex.argtypes = [C.c_char_p]
        dll.qf_load_hex.restype = C.c_int32
    return dll


def run_raw(build: Build, cfg: Config, trace_rows: int = 0) -> tuple[RawResult, np.ndarray | None]:
    dll = load(build.lib, build.hex)
    if build.hex and dll.qf_load_hex(build.hex.encode()) != 0:
        raise RuntimeError(f"could not load {build.hex}")
    res = RawResult()
    trace, ptr = None, None
    if trace_rows:
        trace = np.zeros((trace_rows, TRACE_COLS), dtype=np.float32)
        ptr = trace.ctypes.data_as(C.POINTER(C.c_float))
    if dll.qf_run(C.byref(cfg), C.byref(res), ptr, trace_rows) != 0:
        raise RuntimeError("simulation could not start")
    return res, (trace[: res.trace_rows] if trace is not None else None)
