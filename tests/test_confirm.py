"""The confirm backend: real ATmega328P machine code in simavr."""

import subprocess

import pytest

from quietfault.analysis import make_runner
from quietfault.build import TOOLCHAIN, GuardSet, avr_missing, build_avr
from quietfault.confirm import compare_outcomes, confirm_runs
from quietfault.faults import Fault
from quietfault.runner import Runner, RunSpec

needs_avr = pytest.mark.skipif(avr_missing() is not None, reason=str(avr_missing()))


@needs_avr
def test_simavr_reads_an_injected_adc_value_and_sets_a_pin(tmp_path):
    from pathlib import Path

    src = Path(__file__).parent / "probe"
    tool = lambda t: str(TOOLCHAIN / "bin" / f"avr-{t}")  # noqa: E731
    run = lambda *c: subprocess.run(list(map(str, c)), check=True, capture_output=True, text=True).stdout  # noqa: E731
    run(tool("gcc"), "-mmcu=atmega328p", "-Os", "-Wall", "-Werror", "-o", tmp_path / "p.elf", src / "probe.c")
    run(tool("objcopy"), "-O", "ihex", tmp_path / "p.elf", tmp_path / "p.hex")
    sv = TOOLCHAIN / "simavr"
    run("cc", "-w", f"-I{sv}/include", "-o", tmp_path / "host", src / "host.c", sv / "lib/libsimavr.a", "-lm")
    out = run(tmp_path / "host", tmp_path / "p.hex", 1000, 4000, 2400, 2600)
    assert [line[-1] for line in out.strip().splitlines()] == ["0", "1", "0", "1"]


@needs_avr
def test_both_backends_agree(device):
    """Healthy runs, one fault per guard, and every guard compiled in."""
    healthy = [RunSpec(s, (), 1) for s in device.scenarios]
    faults = [RunSpec(c["scenario"], (Fault.from_dict({k: v for k, v in c.items() if k != "scenario"}),), 1)
              for c in device.raw["guard_tests"].values()]
    r = confirm_runs(device, device.shipped, healthy + faults)
    assert r["done"] and r["agreed"] == r["total"], [i["note"] for i in r["items"] if not i["agree"]]
    r = confirm_runs(device, {g: {} for g in device.guard_names}, faults)
    assert r["agreed"] == r["total"], [i["note"] for i in r["items"] if not i["agree"]]
    assert any(i["avr"]["error_code"] for i in r["items"])


@needs_avr
def test_firmware_fits_the_chip(device):
    b = build_avr(device, GuardSet.of(device, {g: {} for g in device.guard_names}))
    assert 1000 < b.flash_bytes < 32 * 1024 and b.ram_bytes < 1024


@needs_avr
def test_avr_runs_do_not_affect_each_other(tank):
    r = Runner(tank, build_avr(tank, GuardSet.of(tank, tank.shipped)), cache=False)
    clean = r.run(RunSpec("normal", (), 1))
    r.run(RunSpec("normal", (Fault("disconnected", "level", 10, 100, 1.0),), 1))
    assert r.run(RunSpec("normal", (), 1)) == clean


@needs_avr
def test_a_16_bit_overflow_is_reported_as_a_disagreement(tank):
    """The comparison is not a formality: a bug that exists only on the AVR
    must show up as a disagreement with an explanation."""
    r = confirm_runs(tank, tank.shipped, [RunSpec("normal", (), 1)], extra=("QF_TEST_INT16_BUG",))
    item = r["items"][0]
    assert r["done"] and not item["agree"] and r["agreed"] == 0
    assert "disagree" in item["note"] and "16 bit" in item["note"]


def test_compare_never_hides_a_difference(tank):
    r = make_runner(tank, tank.shipped)
    a = r.run(RunSpec("normal", (), 1))
    b = r.run(RunSpec("normal", (Fault("stuck_last", "level", 100, 60),), 1))
    same = compare_outcomes(tank, a, a)
    diff = compare_outcomes(tank, a, b)
    assert same["agree"] and same["identical"]
    assert not diff["agree"] and "verdict" in diff["differs"] and "native safe" in diff["note"]


def test_missing_toolchain_is_marked_not_done(tank, monkeypatch):
    monkeypatch.setattr("quietfault.confirm.avr_missing", lambda: "avr-gcc not found")
    r = confirm_runs(tank, tank.shipped, [RunSpec("normal", (), 1)])
    assert r == {"done": False, "reason": "avr-gcc not found", "items": []}
