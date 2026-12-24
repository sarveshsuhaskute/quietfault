"""Finds the smallest silent fault.

The search works on a fixed grid (faults.Space) and has three stages:

1. sweep    a spread-out sample of every lane (scenario x sensor x fault type)
2. boundary points between silent, loud and safe cells of the sweep, because
            silent regions can be thin and can lie BELOW loud ones
3. shrink   from the best silent points of every separate silent region, step
            down in duration and magnitude, move the start time, and keep a
            move only if the fault is still silent. Steps halve until even the
            direct neighbours are no smaller. After every round some runs go to
            random points of the whole grid that could still beat the best
            one, so that new regions join the next round. Leftover runs
            re-check the surroundings of the best points in the same mix.

A bigger fault is never assumed to be worse: every point that is reported was
run, and nothing is inferred between points.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from .faults import Fault, Lane, Space
from .runner import LOUD, SAFE, SILENT, Outcome, Runner, RunSpec

Progress = Callable[[str, int, int], None]


class UnsafeBaseline(Exception):
    """The healthy run is already dangerous: an ordinary firmware bug."""

    def __init__(self, scenario: str, outcome: Outcome):
        super().__init__(f"healthy run of scenario '{scenario}' is already dangerous")
        self.scenario, self.outcome = scenario, outcome


@dataclass(frozen=True)
class Point:
    lane: int
    i: int
    j: int
    k: int

    @property
    def idx(self) -> tuple[int, int, int]:
        return self.i, self.j, self.k


@dataclass
class Hit:
    scenario: str
    fault: Fault
    outcome: Outcome
    severity: float
    point: Point | None = None

    @property
    def magnitude(self) -> float:
        return self.outcome.peak_error


@dataclass
class SearchResult:
    method: str
    runs: int
    space_size: int
    exhaustive: bool
    counts: dict[str, int]
    best: Hit | None
    hits: list[Hit]
    regions: list[dict] = field(default_factory=list)
    curve: list[tuple[int, float]] = field(default_factory=list)  # (runs, best severity)
    bugs: list[dict] = field(default_factory=list)

    @property
    def wording(self) -> str:
        return "smallest on this grid" if self.exhaustive else "smallest found"

    def best_per_type(self) -> dict[tuple[str, str], Hit]:
        out: dict[tuple[str, str], Hit] = {}
        for h in self.hits:
            key = (h.fault.sensor, h.fault.type)
            if key not in out or _order(h) < _order(out[key]):
                out[key] = h
        return out


def _order(h: Hit) -> tuple:
    """Total order, so ties never depend on the order of the runs."""
    f = h.fault
    return h.severity, f.duration_s, h.magnitude, h.scenario, f.type, f.sensor, f.start_s, f.param


def pareto(hits: list[Hit]) -> list[Hit]:
    """Trade-off curve: no other silent fault is both weaker and shorter."""
    front, best_m = [], float("inf")
    for h in sorted(hits, key=lambda h: (h.fault.duration_s, h.magnitude, _order(h))):
        if h.magnitude < best_m - 1e-9:
            front.append(h)
            best_m = h.magnitude
    return front


class Evaluator:
    """Runs grid points, counts them and remembers every verdict."""

    def __init__(self, runner: Runner, space: Space, budget: int, seed: int, progress: Progress | None = None):
        self.runner, self.space, self.budget, self.seed = runner, space, budget, seed
        self.progress = progress
        self.seen: dict[Point, tuple[Outcome, float]] = {}
        self.curve: list[tuple[int, float]] = []
        self.best = float("inf")
        self.stage = ""

    @property
    def left(self) -> int:
        return self.budget - len(self.seen)

    def fault(self, p: Point) -> Fault:
        return self.space.lanes[p.lane].fault(p.i, p.j, p.k)

    def inside(self, p: Point) -> bool:
        a, b, c = self.space.lanes[p.lane].shape
        return 0 <= p.i < a and 0 <= p.j < b and 0 <= p.k < c

    def run(self, points: list[Point]) -> list[Point]:
        """Runs the new points among `points` (as far as the budget allows)."""
        fresh = [p for p in dict.fromkeys(points) if p not in self.seen and self.inside(p)][: max(self.left, 0)]
        for a in range(0, len(fresh), 384):
            part = fresh[a:a + 384]
            specs = [RunSpec(self.space.lanes[p.lane].scenario, (self.fault(p),), self.seed) for p in part]
            for p, s, o in zip(part, specs, self.runner.run_many(specs)):
                sev = self.runner.severity(s, o)
                self.seen[p] = (o, sev)
                if o.verdict == SILENT and sev < self.best:
                    self.best = sev
                    self.curve.append((len(self.seen), sev))
            if self.progress:
                self.progress(self.stage, len(self.seen), self.budget)
        return fresh

    def silent(self, p: Point) -> bool:
        return p in self.seen and self.seen[p][0].verdict == SILENT

    def sev(self, p: Point) -> float:
        return self.seen[p][1]

    def hit(self, p: Point) -> Hit:
        o, s = self.seen[p]
        return Hit(self.space.lanes[p.lane].scenario, self.fault(p), o, s, p)

    def result(self, method: str) -> SearchResult:
        counts = {SAFE: 0, LOUD: 0, SILENT: 0}
        for o, _ in self.seen.values():
            counts[o.verdict] += 1
        hits = sorted((self.hit(p) for p in self.seen if self.silent(p)), key=_order)
        return SearchResult(method, len(self.seen), self.space.size, len(self.seen) >= self.space.size, counts,
                            hits[0] if hits else None, hits, curve=self.curve)


def check_baselines(runner: Runner, scenarios: list[str], seed: int) -> dict[str, Outcome]:
    outs = runner.run_many([RunSpec(s, (), seed) for s in scenarios])
    return dict(zip(scenarios, outs))


def split_baselines(runner: Runner, space: Space, seed: int) -> tuple[Space, list[dict]]:
    """Drops scenarios whose healthy run is dangerous and lists them as bugs."""
    names = list(dict.fromkeys(l.scenario for l in space.lanes))
    base = check_baselines(runner, names, seed)
    bugs = [{"scenario": s, "hazard": runner.device.hazard(o.hazard).title, "hazard_s": o.hazard_s,
             "warned": o.verdict == LOUD} for s, o in base.items() if o.verdict != SAFE]
    bad = {b["scenario"] for b in bugs}
    return Space([l for l in space.lanes if l.scenario not in bad], space.name), bugs


# ------------------------------------------------------------- the search


def _spread(n: int, want: int) -> list[int]:
    if n <= want:
        return list(range(n))
    return sorted({int(round(v)) for v in np.linspace(0, n - 1, want)})


def _sweep_points(lane_no: int, lane: Lane, want: int, rng: np.random.Generator) -> list[Point]:
    """About `want` points: durations spaced by factors of two, magnitudes
    evenly, start times shifted from cell to cell so they cover the scenario."""
    a, b, c = lane.shape
    durations = sorted({max(0, int(round(b / f)) - 1) for f in (1, 2, 4, 8)})
    n_k = min(c, max(2, int(round((want / len(durations)) ** 0.5))))
    ks = _spread(c, n_k)
    n_i = max(1, int(round(want / (len(durations) * len(ks)))))
    # a fault that is there from power-on makes no jump, so it is a case of its own
    out = [Point(lane_no, 0, j, k) for j in durations[-2:] for k in ks]
    for j in durations:
        for k in ks:
            shift = float(rng.random())
            for z in range(n_i):
                out.append(Point(lane_no, min(a - 1, int((z + shift) / n_i * a)), j, k))
    return out


def _regions(ev: Evaluator) -> list[list[Point]]:
    """Groups silent points into separate regions. Two silent points of one
    lane belong together when no non-silent run lies between them (checked on
    the points that were really run, inside the box they span)."""
    by_lane: dict[int, list[Point]] = defaultdict(list)
    other: dict[int, list[tuple[int, int, int]]] = defaultdict(list)
    for p in ev.seen:
        (by_lane[p.lane] if ev.silent(p) else other[p.lane]).append(p if ev.silent(p) else p.idx)
    out = []
    for lane_no in sorted(by_lane):
        pts = sorted(by_lane[lane_no], key=lambda p: (ev.sev(p), p.idx))
        blockers = np.array(other[lane_no]) if other[lane_no] else np.empty((0, 3))
        groups: list[list[Point]] = []
        for p in pts:
            home = None
            for g in groups:
                q = np.array(g[0].idx)
                lo, hi = np.minimum(q, p.idx), np.maximum(q, p.idx)
                inside = ((blockers >= lo) & (blockers <= hi)).all(axis=1) if len(blockers) else np.array([False])
                if not inside.any():
                    home = g
                    break
            if home is None:
                groups.append([p])
            else:
                home.append(p)
        out += groups
    return out


def _moves(ev: Evaluator, p: Point, step: int) -> list[Point]:
    lane = ev.space.lanes[p.lane]
    a, b, c = lane.shape
    si, sj, sk = (max(1, round(step * n / 32)) for n in (a, b, c))  # step 0 = one cell
    # which directions make this fault weaker
    val = lane.params[p.k]
    if lane.type == "stuck_value":
        dks = (-sk, sk)
    elif lane.type in ("disconnected", "stuck_digital", "stuck_last"):
        dks = ()
    else:
        dks = (-sk,) if val > 0 else (sk,)
    out = [Point(p.lane, p.i, p.j - sj, p.k)]
    # end time fixed: start later, shorter
    later = max(1, round(lane.durations[sj - 1] / max(lane.starts[1] - lane.starts[0], 1e-9))) if a > 1 else 0
    out += [Point(p.lane, p.i + later, p.j - sj, p.k), Point(p.lane, p.i - si, p.j - sj, p.k),
            Point(p.lane, p.i + si, p.j - sj, p.k)]
    for dk in dks:
        out += [Point(p.lane, p.i, p.j, p.k + dk), Point(p.lane, p.i, p.j - sj, p.k + dk),
                Point(p.lane, p.i, p.j + sj, p.k + 2 * dk), Point(p.lane, p.i + si, p.j, p.k + dk),
                Point(p.lane, p.i - si, p.j, p.k + dk)]
        out.append(Point(p.lane, p.i, p.j - 2 * sj, p.k - dk))
    # start time matters most for faults that freeze a reading
    out += [Point(p.lane, p.i + si, p.j, p.k), Point(p.lane, p.i - si, p.j, p.k)]
    return [q for q in out if ev.inside(q)]


def _key(ev: Evaluator, p: Point) -> tuple:
    return ev.sev(p), p.j, p.lane, p.i, p.k


def _shrink(ev: Evaluator, starts: list[Point], cap: int) -> list[Point]:
    """Shrinks several points side by side; returns where each one ended."""
    state = [[p, 8] for p in starts]
    stop = len(ev.seen) + cap
    while any(s[1] >= 0 for s in state) and ev.left > 0 and len(ev.seen) < stop:
        live = [s for s in state if s[1] >= 0]
        plans = [_moves(ev, p, step) for p, step in live]
        ev.run([q for plan in plans for q in plan])
        for s, plan in zip(live, plans):
            better = [q for q in plan if ev.silent(q) and _key(ev, q) < _key(ev, s[0])]
            if better:
                s[0] = min(better, key=lambda q: _key(ev, q))
            else:
                s[1] = s[1] // 2 if s[1] else -1
    return [s[0] for s in state]


def _around(ev: Evaluator, p: Point, n: int, rng: np.random.Generator) -> list[Point]:
    """Random points near p that could be smaller, including jumps."""
    lane = ev.space.lanes[p.lane]
    a, b, c = lane.shape
    out = []
    for _ in range(n):
        wide = rng.random() < 0.35
        i = int(rng.integers(0, a)) if wide else p.i + int(rng.integers(-3, 4))
        j = p.j + 2 - int(rng.integers(0, max(3, p.j // 2 + 3)))
        k = p.k if c == 1 else p.k + int(rng.integers(-3, 4))
        out.append(Point(p.lane, i, j, k))
    return [q for q in out if ev.inside(q)]


def _floor(lane: Lane, j: int, k: int, top: float) -> float:
    """The smallest severity this grid point can possibly have. The duration
    is known before the run. An offset shifts the reading by its own size, but
    the reading stops at the supply rails, which are only a little beyond the
    sensor range, so just 8 % of the span is certain. For the other types the
    error depends on the run, so only the duration counts."""
    error = min(abs(lane.params[k]), 0.08) if lane.type == "offset" else 0.0
    return 0.5 * min(1.0, lane.durations[j] / top) + 0.5 * error


def _promising(ev: Evaluator, n: int, rng: np.random.Generator, power_on: float = 0.15) -> list[Point]:
    """Random points from the whole grid, but only such that could still beat
    the best silent fault of the search. This escapes a wrong region without
    wasting runs on faults that are too big anyway."""
    top = ev.runner.device.max_duration_s
    out: list[Point] = []
    lanes = ev.space.lanes
    for _ in range(40 * n):
        if len(out) >= n:
            break
        m = int(rng.integers(0, len(lanes)))
        a, b, c = lanes[m].shape
        i = 0 if rng.random() < power_on else int(rng.integers(0, a))
        p = Point(m, i, int(rng.integers(0, b)), int(rng.integers(0, c)))
        if p not in ev.seen and _floor(lanes[m], p.j, p.k, top) < ev.best:
            out.append(p)
    return out


# Tuned on the development variants only.
SWEEP_SHARE = 0.20    # of all runs, for the first spread-out sample
EXPLORE_SHARE = 0.15  # extra runs elsewhere, per run spent on shrinking
RECHECK_SPLIT = 0.5   # neighbours of the best points against promising points anywhere


def quietfault_search(runner: Runner, space: Space, budget: int, seed: int = 1,
                      progress: Progress | None = None, search_seed: int | None = None) -> SearchResult:
    """`seed` fixes the sensor noise and, unless `search_seed` is given, also
    the random choices of the search."""
    rng = np.random.default_rng(seed if search_seed is None else search_seed)
    space, bugs = split_baselines(runner, space, seed)
    ev = Evaluator(runner, space, min(budget, space.size), seed, progress)
    if not space.lanes:
        res = ev.result("quietfault")
        res.bugs, res.exhaustive = bugs, False
        return res

    if budget >= space.size:
        ev.stage = "searching the full grid"
        ev.run(all_points(space))
    else:
        ev.stage = "coarse sweep"
        share = SWEEP_SHARE * ev.budget / len(space.lanes)
        batch = []
        for n, lane in enumerate(space.lanes):
            want = min(lane.size, max(3, int(share)))
            if lane.size <= want:
                batch += _lane_points(n, lane)
            else:
                batch += _sweep_points(n, lane, want, rng)
        ev.run(batch)

        ev.stage = "checking boundaries"
        mids = []
        for n in range(len(space.lanes)):
            pts = [p for p in ev.seen if p.lane == n]
            loud = [p for p in pts if ev.seen[p][0].verdict == LOUD]
            quiet = [p for p in pts if ev.seen[p][0].verdict == SAFE]
            for p in loud:
                near = sorted(quiet, key=lambda q: (sum(abs(x - y) for x, y in zip(p.idx, q.idx)), q.idx))[:1]
                mids += [Point(n, *((x + y) // 2 for x, y in zip(p.idx, q.idx))) for q in near]
        rng.shuffle(mids)
        ev.run(mids[: int(0.10 * ev.budget)])

        ev.stage = "shrinking"
        tried: set[Point] = set()
        while ev.left > 0:
            seeds = [g[0] for g in _regions(ev)]
            seeds = [p for p in sorted(seeds, key=lambda p: _key(ev, p)) if p not in tried]
            # one per lane first, then further regions of the same lane
            first, rest, used = [], [], set()
            for p in seeds:
                (rest if p.lane in used else first).append(p)
                used.add(p.lane)
            picked = (first + rest)[:16]
            if not picked:
                break
            tried.update(picked)
            before = len(ev.seen)
            ends = _shrink(ev, picked, cap=max(64, ev.left // 2))
            tried.update(ends)
            if len(ev.seen) == before or len(tried) > 200:
                break
            # look elsewhere too, so that new regions join the next round
            ev.run(_promising(ev, int(EXPLORE_SHARE * (len(ev.seen) - before)), rng))

        ev.stage = "re-checking neighbours"
        idle = 0
        while ev.left > 0 and idle < 12:
            silent = sorted((p for p in ev.seen if ev.silent(p)), key=lambda p: _key(ev, p))
            if not silent:  # nothing yet: keep exploring the whole grid
                size = [l.size for l in space.lanes]
                lanes = rng.choice(len(size), size=min(256, ev.left), p=np.array(size) / sum(size))
                got = ev.run([Point(int(n), *(int(rng.integers(0, m)) for m in space.lanes[n].shape))
                              for n in lanes])
                idle = 0 if got else idle + 1
                continue
            best_by_lane = {}
            for p in silent:
                best_by_lane.setdefault(p.lane, p)
            tops = sorted(best_by_lane.values(), key=lambda p: _key(ev, p))[:8]
            room = min(96, ev.left)
            n = max(2, int(room * (1 - RECHECK_SPLIT)) // len(tops))
            old = ev.best
            got = ev.run([q for p in tops for q in _around(ev, p, n, rng)]
                         + _promising(ev, int(room * RECHECK_SPLIT), rng))
            idle = 0 if got else idle + 1
            if ev.best < old and ev.left > 0:
                _shrink(ev, [min((p for p in ev.seen if ev.silent(p)), key=lambda p: _key(ev, p))], cap=ev.left)

    res = ev.result("quietfault")
    res.bugs = bugs
    res.regions = [{
        "scenario": space.lanes[g[0].lane].scenario, "sensor": space.lanes[g[0].lane].sensor,
        "type": space.lanes[g[0].lane].type, "points": len(g), "severity": ev.sev(g[0]),
        "fault": ev.fault(g[0]).as_dict(),
    } for g in sorted(_regions(ev), key=lambda g: _key(ev, g[0]))]
    return res


# -------------------------------------------------------------- baselines


def _lane_points(n: int, lane: Lane) -> list[Point]:
    a, b, c = lane.shape
    return [Point(n, i, j, k) for i in range(a) for j in range(b) for k in range(c)]


def all_points(space: Space) -> list[Point]:
    return [p for n, lane in enumerate(space.lanes) for p in _lane_points(n, lane)]


def random_search(runner: Runner, space: Space, budget: int, seed: int = 1,
                  noise_seed: int = 1) -> SearchResult:
    """Uniform over fault types first, then over the grid of that lane, so
    types with a small grid get a fair share."""
    rng = np.random.default_rng(seed + 10_000)
    space, bugs = split_baselines(runner, space, noise_seed)
    ev = Evaluator(runner, space, min(budget, space.size), noise_seed)
    misses = 0
    while space.lanes and ev.left > 0 and misses < 50:
        lanes = rng.integers(0, len(space.lanes), size=min(ev.left, 512))
        got = ev.run([Point(int(n), *(int(rng.integers(0, m)) for m in space.lanes[n].shape)) for n in lanes])
        misses = 0 if got else misses + 1
    res = ev.result("random")
    res.bugs = bugs
    return res


def grid_search(runner: Runner, space: Space, budget: int, seed: int = 1) -> SearchResult:
    """Plain grid search: the same number of evenly spaced points per lane."""
    space, bugs = split_baselines(runner, space, seed)
    ev = Evaluator(runner, space, min(budget, space.size), seed)
    if space.lanes:
        room, todo = ev.budget, sorted(range(len(space.lanes)), key=lambda n: (space.lanes[n].size, n))
        batch: list[Point] = []
        for pos, n in enumerate(todo):
            lane = space.lanes[n]
            want = min(lane.size, room // (len(todo) - pos))
            pts = _even(n, lane, want)
            batch += pts
            room -= len(pts)
        # the points are fixed; a shuffled order makes "runs until found" fair
        np.random.default_rng(seed).shuffle(batch)
        ev.run([Point(*map(int, (p.lane, p.i, p.j, p.k))) if isinstance(p, Point) else Point(*map(int, p))
                for p in batch])
    res = ev.result("grid")
    res.bugs = bugs
    return res


def _even(n: int, lane: Lane, want: int) -> list[Point]:
    """Largest evenly spaced sub-grid with at most `want` points, filled up
    with evenly spaced leftovers so the whole share is used."""
    if want >= lane.size:
        return _lane_points(n, lane)
    counts = [1, 1, 1]
    while True:
        grow = [d for d in range(3) if counts[d] < lane.shape[d]
                and np.prod([counts[e] + (e == d) for e in range(3)]) <= want]
        if not grow:
            break
        d = min(grow, key=lambda d: (counts[d] / lane.shape[d] ** 0.5, d))
        counts[d] += 1
    axes = [[int((z + 0.5) / cnt * size) for z in range(cnt)] for cnt, size in zip(counts, lane.shape)]
    pts = dict.fromkeys(Point(n, i, j, k) for i in axes[0] for j in axes[1] for k in axes[2])
    if len(pts) < want:
        rest = [p for p in _lane_points(n, lane) if p not in pts] if lane.size < 200_000 else []
        extra = want - len(pts)
        if rest:
            pts.update(dict.fromkeys(rest[int((z + 0.5) / extra * len(rest))] for z in range(extra)))
    return list(pts)


def _fitness(ev: Evaluator, p: Point) -> float:
    """Smaller is better. Silent faults rank by severity. For the others the
    value still points towards silent ones: loud before safe, and among safe
    faults the stronger ones first, because those are closer to a hazard."""
    o, sev = ev.seen[p]
    return sev if o.verdict == SILENT else (1.0 + sev if o.verdict == LOUD else 3.0 - sev)


def _random_points(space: Space, rng: np.random.Generator, n: int) -> list[Point]:
    lanes = rng.integers(0, len(space.lanes), size=n)
    return [Point(int(m), *(int(rng.integers(0, k)) for k in space.lanes[m].shape)) for m in lanes]


def _mutate(space: Space, p: Point, rng: np.random.Generator, scale: float) -> Point:
    """A random step whose size is a share of each axis; at least one cell."""
    shape = space.lanes[p.lane].shape
    idx = [min(n - 1, max(0, v + int(round(rng.normal(0, max(1.0, scale * n)))))) if rng.random() < 0.7 else v
           for v, n in zip(p.idx, shape)]
    return Point(p.lane, *idx)


def genetic_search(runner: Runner, space: Space, budget: int, seed: int = 1, noise_seed: int = 1,
                   size: int | None = None, step: float = 0.15) -> SearchResult:
    """A standard genetic algorithm: tournament selection, uniform crossover
    inside one lane, mutation with a shrinking step, elitism, and a share of
    newcomers in every generation so that it does not lose diversity."""
    rng = np.random.default_rng(seed + 20_000)
    space, bugs = split_baselines(runner, space, noise_seed)
    ev = Evaluator(runner, space, min(budget, space.size), noise_seed)
    size = size or 48  # best of the sizes tried on the development variants
    pop = ev.run(_random_points(space, rng, 3 * size)) if space.lanes else []
    idle = 0
    while pop and ev.left > 0 and idle < 20:
        pop = sorted(dict.fromkeys(pop), key=lambda p: (_fitness(ev, p), p.lane, p.idx))[:size]
        progress = len(ev.seen) / ev.budget
        children = _random_points(space, rng, size // 8)
        while len(children) < size:
            a, b = (min((pop[int(rng.integers(0, len(pop)))] for _ in range(3)),
                        key=lambda p: (_fitness(ev, p), p.lane, p.idx)) for _ in range(2))
            if a.lane == b.lane and rng.random() < 0.7:
                a = Point(a.lane, *(x if rng.random() < 0.5 else y for x, y in zip(a.idx, b.idx)))
            children.append(_mutate(space, a, rng, step * (1 - progress) + 0.005))
        fresh = ev.run(children)
        idle = 0 if fresh else idle + 1
        pop += fresh
    res = ev.result("genetic")
    res.bugs = bugs
    return res


def annealing_search(runner: Runner, space: Space, budget: int, seed: int = 1, noise_seed: int = 1,
                     chains: int | None = None, hot: float = 0.15) -> SearchResult:
    """Simulated annealing with several chains side by side. A tenth of the
    runs picks the starting points; chains that end up far behind restart
    from the best point of another chain."""
    rng = np.random.default_rng(seed + 30_000)
    space, bugs = split_baselines(runner, space, noise_seed)
    ev = Evaluator(runner, space, min(budget, space.size), noise_seed)
    chains = chains or 12  # best of the numbers tried on the development variants
    first = ev.run(_random_points(space, rng, max(chains, budget // 10))) if space.lanes else []
    rank = lambda p: (_fitness(ev, p), p.lane, p.idx)  # noqa: E731
    state = sorted(first, key=rank)[:chains]
    idle = 0
    while state and ev.left > 0 and idle < 60:
        progress = len(ev.seen) / ev.budget
        heat = hot * (0.01 / hot) ** progress
        steps = [_mutate(space, p, rng, 0.12 * (1 - progress) + 0.004) for p in state]
        idle = 0 if ev.run(steps) else idle + 1
        for n, q in enumerate(steps):
            if q in ev.seen:
                worse = _fitness(ev, q) - _fitness(ev, state[n])
                if worse <= 0 or rng.random() < np.exp(-worse / heat):
                    state[n] = q
        if rng.random() < 0.05:
            order = sorted(range(len(state)), key=lambda n: rank(state[n]))
            state[order[-1]] = state[order[0]]
    res = ev.result("annealing")
    res.bugs = bugs
    return res


def exhaustive_search(runner: Runner, space: Space, seed: int = 1, progress: Progress | None = None) -> SearchResult:
    space, bugs = split_baselines(runner, space, seed)
    ev = Evaluator(runner, space, space.size, seed, progress)
    ev.stage = "searching the full grid"
    ev.run(all_points(space))
    res = ev.result("exhaustive")
    res.bugs = bugs
    return res


def robust_version(runner: Runner, res: SearchResult, hit: Hit, seeds: range, share: float = 0.9,
                   limit: int = 240) -> tuple[Hit, dict] | None:
    """The smallest silent fault of the same type that stays silent with at
    least `share` of the noise seeds. The smallest one of a single seed often
    sits right at the edge, where a little noise changes the outcome."""
    same = [h for h in res.hits if (h.fault.type, h.fault.sensor) == (hit.fault.type, hit.fault.sensor)][:limit]
    names = sorted({h.scenario for h in same})
    base = {n: runner.run_many([RunSpec(n, (), s) for s in seeds]) for n in names}
    for a in range(0, len(same), 24):
        part = same[a:a + 24]
        outs = runner.run_many([RunSpec(h.scenario, (h.fault,), s) for h in part for s in seeds])
        for n, h in enumerate(part):
            ok = [o.verdict for b, o in zip(base[h.scenario], outs[n * len(seeds):]) if b.verdict == SAFE]
            silent = ok.count(SILENT)
            if ok and silent >= share * len(ok):
                return h, {"seeds": len(ok), "silent": silent, "loud": ok.count(LOUD), "safe": ok.count(SAFE)}
    return None


def reproduce(runner: Runner, scenario: str, faults: tuple[Fault, ...], seeds: range) -> dict:
    """Re-runs a fault with other sensor noise. A seed counts only when its own
    healthy run is safe."""
    base = runner.run_many([RunSpec(scenario, (), s) for s in seeds])
    outs = runner.run_many([RunSpec(scenario, faults, s) for s in seeds])
    ok = [o for b, o in zip(base, outs) if b.verdict == SAFE]
    return {"seeds": len(ok), "silent": sum(o.verdict == SILENT for o in ok),
            "loud": sum(o.verdict == LOUD for o in ok), "safe": sum(o.verdict == SAFE for o in ok)}
