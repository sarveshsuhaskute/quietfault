"""Search, shrinking, explanations and the full pipeline."""

import json

import numpy as np
import pytest

from quietfault import analysis
from quietfault.analysis import analyse, load_result, make_runner
from quietfault.explain import ACT0, T, explain
from quietfault.faults import Fault, Space
from quietfault.runner import LOUD, SAFE, SILENT, RunSpec
from quietfault.search import (_floor, annealing_search, exhaustive_search, genetic_search, grid_search, pareto,
                               quietfault_search, random_search)


@pytest.fixture(scope="module")
def tank_result():
    return analyse("tank", budget=1500, seed=1)


def test_budget_is_respected(tank):
    r = make_runner(tank, tank.shipped)
    sp = Space.fine(tank, ["normal"])
    for method in (quietfault_search, genetic_search, annealing_search, random_search, grid_search):
        res = method(r, sp, 500)
        assert 450 <= res.runs <= 500, method.__name__
        assert sum(res.counts.values()) == res.runs
        for h in res.hits[:10]:
            assert sp.contains(h.scenario, h.fault)


def test_rival_methods_are_reproducible(tank):
    r = make_runner(tank, tank.shipped)
    sp = Space.fine(tank, ["normal"])
    for method in (genetic_search, annealing_search):
        a, b = method(r, sp, 400, seed=3), method(r, sp, 400, seed=3)
        assert [h.fault for h in a.hits] == [h.fault for h in b.hits] and a.curve == b.curve


def test_pruning_never_drops_a_fault_that_could_win(device):
    """The search skips points whose lowest possible severity is not better
    than the best one so far. That is only valid if no silent fault is ever
    less severe than this bound. Checked on random points of every type."""
    r = make_runner(device, {})
    sp = Space.fine(device)
    rng = np.random.default_rng(5)
    specs, floors = [], []
    for lane in sp.lanes:
        for _ in range(12):
            i, j, k = (int(rng.integers(0, n)) for n in lane.shape)
            specs.append(RunSpec(lane.scenario, (lane.fault(i, j, k),), 1))
            floors.append(_floor(lane, j, k, device.max_duration_s))
    checked = 0
    for s, o, low in zip(specs, r.run_many(specs), floors):
        if o.verdict == SILENT:
            checked += 1
            assert low <= r.severity(s, o) + 1e-9, s
    assert checked > 5


def test_wording_depends_on_full_coverage(tank):
    r = make_runner(tank, tank.shipped)
    sp = Space.small(tank, "normal", 4, 4, ["stuck_last", "offset"])
    assert quietfault_search(r, sp, 50).wording == "smallest found"
    full = quietfault_search(r, sp, sp.size)
    assert full.wording == "smallest on this grid" and full.runs == sp.size


def test_search_is_close_to_the_true_minimum(tank):
    """On a small grid the full search gives the answer key."""
    r = make_runner(tank, tank.shipped)
    sp = Space.small(tank, "normal")
    truth = exhaustive_search(r, sp)
    found = quietfault_search(r, sp, sp.size // 5)
    assert truth.best and found.best
    assert found.best.severity >= truth.best.severity - 1e-9
    assert found.best.severity <= truth.best.severity * 1.25


def test_every_hit_is_on_the_grid_and_really_silent(tank):
    r = make_runner(tank, tank.shipped)
    sp = Space.fine(tank)
    res = quietfault_search(r, sp, 800)
    for h in res.hits[:50]:
        assert sp.contains(h.scenario, h.fault)
        assert r.run(RunSpec(h.scenario, (h.fault,), 1)).verdict == SILENT


def test_large_fault_can_be_loud_while_small_one_is_silent(tank):
    """The reason why the search must not assume that bigger is worse."""
    r = make_runner(tank, {"range": {}, "rate": {"max_step": 25.0}})
    small = r.run(RunSpec("normal", (Fault("offset", "level", 90, 80, -0.23),), 1))
    large = r.run(RunSpec("normal", (Fault("offset", "level", 90, 80, -0.45),), 1))
    assert small.verdict == SILENT and large.verdict != SILENT


def test_pareto_front(tank):
    r = make_runner(tank, tank.shipped)
    res = quietfault_search(r, Space.fine(tank), 800)
    front = pareto(res.hits)
    d, m = [h.fault.duration_s for h in front], [h.magnitude for h in front]
    assert d == sorted(d) and m == sorted(m, reverse=True)
    for h in res.hits:
        assert not any(h.fault.duration_s < a and h.magnitude < b for a, b in
                       [(min(d), min(m))])
        assert any(a <= h.fault.duration_s and b <= h.magnitude + 1e-9 for a, b in zip(d, m))


def test_wrong_decision_comes_from_the_trace(tank):
    r = make_runner(tank, {})
    f = Fault("stuck_last", "level", 100, 60)
    e = explain(r, "normal", (f,), 1)
    assert e["verdict"] == SILENT and e["hazard"]["name"] == "overflow"
    wd = e["wrong_decision"]
    _, h = r.trace(RunSpec("normal", (), 1), max_points=10**9)
    off = h[np.flatnonzero((h[:-1, ACT0] > 0.5) & (h[1:, ACT0] < 0.5) & (h[1:, T] > 100))[0] + 1, T]
    assert wd["t"] == pytest.approx(off, abs=0.2)
    assert "kept the pump on" in wd["text"]
    assert f.start_s < wd["t"] < e["hazard"]["t"]
    kinds = [m["kind"] for m in e["markers"]]
    assert kinds.index("fault_start") < kinds.index("wrong_decision") < kinds.index("hazard")


def test_check_report_uses_measured_numbers(tank):
    r = make_runner(tank, {"max_on": {"limit_s": 200}})
    e = explain(r, "normal", (Fault("stuck_last", "level", 100, 60),), 1)
    rows = {c["check"]: c for c in e["checks"]}
    assert rows["max_on"]["status"] == "limit not reached" and "200 s" in rows["max_on"]["limit"]
    assert rows["stuck"]["status"] == "missing" and "frozen" in rows["stuck"]["measured"]


def test_result_is_complete_and_stored(tank_result):
    r, n = load_result(tank_result["id"])
    assert n == 0 and r["findings"] and json.dumps(r)
    f = r["findings"][0]
    assert f["explain"]["verdict"] == SILENT
    assert f["reproduction"]["seeds"] >= 15
    assert f["guards"]["text"]
    assert r["map"]["cells"] and {c["v"] for row in r["map"]["cells"] for c in row} <= {SAFE, LOUD, SILENT}
    with pytest.raises(ValueError):
        load_result("../etc/passwd")
    with pytest.raises(ValueError):
        load_result(tank_result["id"] + ".99")


def test_fix_is_searched_again(tank_result):
    fix = tank_result["fix"]
    assert fix["guards"] and fix["search"]["runs"] >= 1400
    assert fix["change"]["status"] in ("closed", "reduced", "moved", "unchanged", "missed before")


def test_results_do_not_depend_on_the_answer_key():
    """Only the scoring step may read the key file."""
    from pathlib import Path

    src = Path(analysis.__file__).parent
    users = [p.name for p in src.glob("*.py") if "answer_key" in p.read_text()]
    assert users in ([], ["score.py"])
