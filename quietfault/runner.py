"""Runs simulations: many at once on all cores, with a persistent cache."""

from __future__ import annotations

import hashlib
import multiprocessing as mp
import os
import sqlite3
import struct
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import csim
from .build import Build
from .devices import ROOT, Device
from .faults import Fault, severity

CACHE_FILE = Path(os.environ.get("QF_CACHE", ROOT / ".cache" / "runs.sqlite"))
_PACK = struct.Struct("<iidddiiiQ")

SAFE, LOUD, SILENT = "safe", "loud", "silent"


@dataclass(frozen=True)
class RunSpec:
    scenario: str
    faults: tuple[Fault, ...] = ()
    seed: int = 1


@dataclass(frozen=True)
class Outcome:
    """What one run did. `verdict` follows the definitions in the README."""

    hazard: int
    hazard_s: float
    warn_s: float
    warn_kind: int
    error_code: int
    peak_error: float
    watchdog_resets: int
    switches: int
    output_hash: int
    verdict: str

    @property
    def warned(self) -> bool:
        return self.warn_s >= 0


def classify(hazard: int, hazard_s: float, warn_s: float, grace_s: float) -> str:
    """Safe: no hazard. Loud: warned before the hazard or within the grace
    period after it. Silent: everything else."""
    if hazard < 0:
        return SAFE
    if 0 <= warn_s <= hazard_s + grace_s + 1e-9:
        return LOUD
    return SILENT


def _pack(r: csim.RawResult) -> bytes:
    return _PACK.pack(r.hazard, r.warn_kind, r.hazard_s, r.warn_s, r.peak_error, r.error_code,
                      r.watchdog_resets, r.switches, r.output_hash)


def _unpack(blob: bytes, grace_s: float) -> Outcome:
    hz, kind, hz_s, w_s, peak, code, wdt, sw, h = _PACK.unpack(blob)
    return Outcome(hz, hz_s, w_s, kind, code, peak, wdt, sw, h, classify(hz, hz_s, w_s, grace_s))


def _work(args: tuple[Build, list[bytes]]) -> list[bytes]:
    build, configs = args
    return [_pack(csim.run_raw(build, csim.Config.from_buffer_copy(c))[0]) for c in configs]


_pool: ProcessPoolExecutor | None = None


def workers() -> int:
    return int(os.environ.get("QF_WORKERS", os.cpu_count() or 1))


def _get_pool() -> ProcessPoolExecutor:
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(workers(), mp_context=mp.get_context("spawn"))
    return _pool


def shutdown() -> None:
    global _pool
    if _pool is not None:
        _pool.shutdown()
        _pool = None


class Cache:
    """Results on disk, keyed by the build hash and the exact run settings."""

    def __init__(self, path: Path = CACHE_FILE):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=OFF")
        self.db.execute("CREATE TABLE IF NOT EXISTS runs (k BLOB PRIMARY KEY, v BLOB) WITHOUT ROWID")

    def get(self, keys: list[bytes]) -> dict[bytes, bytes]:
        out: dict[bytes, bytes] = {}
        for i in range(0, len(keys), 500):
            part = keys[i:i + 500]
            out.update(self.db.execute(f"SELECT k, v FROM runs WHERE k IN ({','.join('?' * len(part))})", part))
        return out

    def put(self, items: list[tuple[bytes, bytes]]) -> None:
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO runs VALUES (?, ?)", items)


class Runner:
    """Runs one firmware build. Results never depend on the number of cores."""

    def __init__(self, device: Device, build: Build, cache: bool = True):
        self.device, self.build = device, build
        self.cache = Cache() if cache and not os.environ.get("QF_NO_CACHE") else None
        self.simulated = 0  # runs really executed, cache hits not counted

    def _config(self, spec: RunSpec, **kw) -> csim.Config:
        return csim.make_config(self.device, self.device.scenarios[spec.scenario], spec.faults, spec.seed, **kw)

    def run_many(self, specs: list[RunSpec]) -> list[Outcome]:
        configs = [bytes(self._config(s)) for s in specs]
        keys = [hashlib.blake2b(self.build.id.encode() + c, digest_size=16).digest() for c in configs]
        found = self.cache.get(keys) if self.cache else {}
        todo = {k: c for k, c in zip(keys, configs) if k not in found}
        if todo:
            fresh = self._execute(list(todo.values()))
            new = list(zip(todo, fresh))
            found.update(new)
            self.simulated += len(new)
            if self.cache:
                self.cache.put(new)
        return [_unpack(found[k], self.device.grace_s) for k in keys]

    def _execute(self, configs: list[bytes]) -> list[bytes]:
        if len(configs) < 8 or workers() == 1:
            if self.build.backend == "native":
                return _work((self.build, configs))
        size = max(1, min(32, -(-len(configs) // workers())))
        chunks = [(self.build, configs[i:i + size]) for i in range(0, len(configs), size)]
        return [b for part in _get_pool().map(_work, chunks) for b in part]

    def run(self, spec: RunSpec) -> Outcome:
        return self.run_many([spec])[0]

    def trace(self, spec: RunSpec, max_points: int = 4000, run_to_end: bool = True) -> tuple[Outcome, np.ndarray]:
        """One run with the full recording. Never cached."""
        sc = self.device.scenarios[spec.scenario]
        steps = int((sc.length_s + self.device.grace_s) / self.device.dt) + 8
        every = max(1, -(-steps // max_points))
        cfg = self._config(spec, run_to_end=run_to_end, trace_every=every)
        raw, trace = csim.run_raw(self.build, cfg, steps // every + 2)
        return _unpack(_pack(raw), self.device.grace_s), trace

    def severity(self, spec: RunSpec, out: Outcome) -> float:
        return severity(out.peak_error, max((f.duration_s for f in spec.faults), default=0.0), self.device)


