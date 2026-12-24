"""The whole pipeline on every device, and the optional pair mode."""

from quietfault.analysis import analyse, make_runner, pair_search
from quietfault.faults import Fault
from quietfault.runner import SAFE, SILENT, RunSpec


def test_end_to_end_on_each_device(device):
    r = analyse(device.name, budget=1200, seed=1, save=False, maps=False)
    assert r["search"]["runs"] <= 1200
    assert r["search"]["bugs"] == []
    assert r["search"]["counts"][SILENT] > 0
    best = r["findings"][0]
    runner = make_runner(device, r["guards"])
    fs = tuple(Fault.from_dict(x) for x in best["faults"])
    assert runner.run(RunSpec(best["scenario"], fs, 1)).verdict == SILENT
    assert runner.run(RunSpec(best["scenario"], (), 1)).verdict == SAFE


def test_tank_pair_mode_respects_the_limit_and_the_rule(tank):
    r = pair_search("tank", ["normal"], max_runs=600)
    assert r["runs"] <= 600
    runner = make_runner(tank, tank.shipped)
    for b in r["best"]:
        fs = tuple(Fault.from_dict(x) for x in b["faults"])
        assert runner.run(RunSpec(b["scenario"], fs, 1)).verdict == SILENT
        for f in fs:
            assert runner.run(RunSpec(b["scenario"], (f,), 1)).verdict != SILENT
