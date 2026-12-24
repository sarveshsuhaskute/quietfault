"""Compiles the same firmware source for the two backends.

native:  firmware + model + world -> shared library, run with virtual time
avr:     firmware -> avr-gcc -> Intel HEX; model + world + simavr -> shared library

A build is identified by a hash of every source file and every flag, so a
changed file can never be served from an old build or an old cached result.
"""

from __future__ import annotations

import fcntl
import hashlib
import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .devices import GUARDS, ROOT, Device

BUILD_DIR = Path(os.environ.get("QF_BUILD_DIR", ROOT / "build"))
TOOLCHAIN = Path(os.environ.get("QF_TOOLCHAIN", Path.home() / ".quietfault" / "toolchain"))
LIB_EXT = "dylib" if sys.platform == "darwin" else "so"

FW_COMMON = ("firmware/kernel.c", "firmware/guards.c")
WARNINGS = ["-Wall", "-Wextra", "-Werror", "-Wshadow", "-Wstrict-prototypes"]


class BuildError(RuntimeError):
    """The compiler failed, or a tool is missing."""


@dataclass(frozen=True)
class GuardSet:
    """Which guards are compiled in, with their limits. Hashable and ordered."""

    items: tuple[tuple[str, tuple[tuple[str, object], ...]], ...] = field(default=())

    @staticmethod
    def of(device: Device, guards: dict[str, dict]) -> "GuardSet":
        out = []
        for name in GUARDS:
            if name in guards:
                params = device.guard_params(name, guards[name])
                defines = params.pop("defines", {})
                flat = sorted(params.items()) + sorted((k, v) for k, v in defines.items())
                out.append((name, tuple(flat)))
        return GuardSet(tuple(out))

    @property
    def names(self) -> list[str]:
        return [n for n, _ in self.items]

    def params(self, name: str) -> dict:
        return dict(dict(self.items)[name])

    def label(self) -> str:
        return " + ".join(self.names) if self.items else "no guards"

    def as_dict(self) -> dict[str, dict]:
        return {n: dict(p) for n, p in self.items}


def firmware_defines(device: Device, guards: GuardSet, extra: tuple[str, ...] = ()) -> list[str]:
    fw = device.raw["firmware"]
    main = device.sensors[0]
    out = [
        f"-DFW_TICK_MS={fw['tick_ms']}",
        f"-DFW_SAMPLE_TICKS={fw['sample_ms'] // fw['tick_ms']}",
        f"-DFW_SAMPLES_PER_CONTROL={fw['samples_per_control']}",
        f"-DFW_SENSOR_LO={round(main.lo * 100)}",
        f"-DFW_SENSOR_HI={round(main.hi * 100)}",
    ]
    if fw.get("own_main_loop"):
        out.append("-DFW_OWN_MAIN_LOOP=1")
    names = {
        "range": {"lo_code": "QF_RANGE_LO_CODE", "hi_code": "QF_RANGE_HI_CODE", "steps": "QF_RANGE_STEPS"},
        "rate": {"max_step": "QF_RATE_MAX_STEP"},
        "stuck": {"limit_s": "QF_STUCK_S"},
        "response": {"window_s": "QF_RESPONSE_S", "min_change": "QF_RESPONSE_MIN"},
        "max_on": {"limit_s": "QF_MAX_ON_S"},
        "cross": {"hold_s": "QF_CROSS_S"},
    }
    in_hundredths = {"max_step", "min_change"}
    for name, params in guards.items:
        out.append(f"-DQF_GUARD_{name.upper()}=1")
        for key, value in params:
            define = names[name].get(key, key)
            number = round(float(value) * 100) if key in in_hundredths else round(float(value))
            out.append(f"-D{define}=({number})" if number < 0 else f"-D{define}={number}")
    out.extend(f"-D{e}" for e in extra)
    return out


def _run(cmd: list[str]) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise BuildError(f"command failed: {' '.join(cmd)}\n{proc.stderr or proc.stdout}")
    return proc.stdout


def _digest(files: list[Path], flags: list[str]) -> str:
    h = hashlib.blake2b(digest_size=10)
    for f in files:
        h.update(str(f.relative_to(ROOT)).encode() + b"\0" + f.read_bytes() + b"\0")
    h.update("\0".join(flags).encode())
    return h.hexdigest()


def _once(out: Path, make) -> Path:
    """Build `out` exactly once, also when several processes want it."""
    if out.exists():
        return out
    locks = out.parent / ".locks"
    locks.mkdir(parents=True, exist_ok=True)
    with open(locks / out.name, "w") as lock:  # one lock per output, so builds run in parallel
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not out.exists():
            tmp = out.with_name(f"tmp-{os.getpid()}-{threading.get_ident()}-{out.name}")
            make(tmp)
            tmp.replace(out)
    return out


def _headers(device: Device) -> list[Path]:
    """Every other file that a build of this device can include."""
    inside = [p for p in sorted(device.dir.rglob("*.[ch]")) if p.name not in ("firmware.c", "model.c")]
    return sorted((ROOT / "firmware").glob("*.h")) + [ROOT / "sim/qfsim.h"] + inside


@lru_cache(maxsize=1)
def _cc() -> str:
    cc = os.environ.get("CC") or shutil.which("clang") or shutil.which("cc")
    if not cc:
        raise BuildError("no C compiler found. On macOS run: xcode-select --install")
    return cc


@dataclass(frozen=True)
class Build:
    """One compiled firmware for one backend."""

    device: str
    backend: str  # "native" or "avr"
    id: str
    lib: str
    hex: str = ""
    guards: GuardSet = GuardSet()
    flash_bytes: int = 0
    ram_bytes: int = 0


@lru_cache(maxsize=None)
def _build_native(name: str, guards: GuardSet, extra: tuple[str, ...], sanitize: bool) -> Build:
    from .devices import load_device

    device = load_device(name)
    sources = [ROOT / s for s in FW_COMMON] + [device.dir / "firmware.c", device.dir / "model.c",
                                               ROOT / "sim/qfsim.c", ROOT / "sim/backend_native.c"]
    flags = ["-std=c11", "-O2", "-flto", "-ffp-contract=off", *WARNINGS, *firmware_defines(device, guards, extra)]
    if sanitize:
        flags += ["-fsanitize=undefined", "-fno-sanitize-recover=undefined"]
    digest = _digest(sources + _headers(device), ["native", *flags])
    out = BUILD_DIR / "native" / f"{name}-{digest}.{LIB_EXT}"
    _once(out, lambda tmp: _run([_cc(), *flags, "-fPIC", "-shared", "-o", str(tmp), *map(str, sources), "-lm"]))
    return Build(name, "native", digest, str(out), guards=guards)


def build_native(device: Device, guards: GuardSet, extra: tuple[str, ...] = (), sanitize: bool = False) -> Build:
    return _build_native(device.name, guards, extra, sanitize)


# ---------------------------------------------------------------- AVR side


def avr_missing() -> str | None:
    """None when the confirm backend can be built, else what is missing."""
    gcc = TOOLCHAIN / "bin" / "avr-gcc"
    if not gcc.exists():
        return f"avr-gcc not found at {gcc}. Run scripts/setup_avr.sh"
    if not (TOOLCHAIN / "simavr/lib/libsimavr.a").exists():
        return "simavr library not found. Run scripts/setup_avr.sh"
    return None


@lru_cache(maxsize=None)
def _build_avr(name: str, guards: GuardSet, extra: tuple[str, ...]) -> Build:
    from .devices import load_device

    missing = avr_missing()
    if missing:
        raise BuildError(missing)
    device = load_device(name)
    tool = lambda t: str(TOOLCHAIN / "bin" / f"avr-{t}")  # noqa: E731

    fw_src = [ROOT / s for s in FW_COMMON] + [device.dir / "firmware.c", ROOT / "firmware/hal_avr.c"]
    fw_flags = ["-mmcu=atmega328p", "-DF_CPU=16000000UL", "-std=c11", "-Os", "-ffunction-sections",
                "-fdata-sections", "-Wl,--gc-sections", *WARNINGS, *firmware_defines(device, guards, extra)]
    fw_id = _digest(fw_src + _headers(device), fw_flags)
    elf = BUILD_DIR / "avr" / f"{name}-{fw_id}.elf"
    _once(elf, lambda tmp: _run([tool("gcc"), *fw_flags, "-o", str(tmp), *map(str, fw_src)]))
    hexfile = elf.with_suffix(".hex")
    _once(hexfile, lambda tmp: _run([tool("objcopy"), "-O", "ihex", "-R", ".eeprom", str(elf), str(tmp)]))
    text, data, bss = (int(v) for v in _run([tool("size"), str(elf)]).splitlines()[1].split()[:3])

    host_src = [device.dir / "model.c", ROOT / "sim/qfsim.c", ROOT / "sim/backend_avr.c"]
    host_flags = ["-std=gnu11", "-O2", "-ffp-contract=off", "-Wall", "-Wextra", "-Wno-unused-parameter",
                  f"-DFW_TICK_MS={device.raw['firmware']['tick_ms']}"]
    sv = TOOLCHAIN / "simavr"
    host_id = _digest(host_src + _headers(device), ["avr-host", *host_flags])
    lib = BUILD_DIR / "avr" / f"{name}-host-{host_id}.{LIB_EXT}"
    _once(lib, lambda tmp: _run([_cc(), *host_flags, f"-I{sv}/include", "-fPIC", "-shared", "-o", str(tmp),
                                 *map(str, host_src), str(sv / "lib/libsimavr.a"), "-lm"]))
    return Build(name, "avr", f"{fw_id}-{host_id}", str(lib), str(hexfile), guards, text + data, data + bss)


def build_avr(device: Device, guards: GuardSet, extra: tuple[str, ...] = ()) -> Build:
    return _build_avr(device.name, guards, extra)
