"""quietfault evaluate: runs everything in evaluation/ and writes all numbers,
tables and charts. Nothing in evaluation/results is edited by hand."""

from __future__ import annotations

import csv
import json
import multiprocessing as mp
import os
import platform
import re
import statistics as st
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from math import comb
from pathlib import Path

import yaml

from .analysis import make_runner
from .build import avr_missing
from .confirm import confirm_runs
from .devices import ROOT, changed_device
from .faults import Space, describe
from .fixes import false_alarms, test_guards, with_guards
from .runner import RunSpec, workers
from .search import (SearchResult, annealing_search, exhaustive_search, genetic_search, grid_search,
                     quietfault_search, random_search, reproduce, robust_version)

EVAL_DIR = ROOT / "evaluation"
BUDGET, SEEDS, SMALL_SHARE = 3000, range(1, 4), 0.2
METHODS = ("quietfault", "genetic", "annealing", "random", "grid")
SLOW = {"stc1000": 2, "irrigation": 1, "fridge": 1}
SHOWN = ("quietfault", "genetic", "random")  # in the dot charts; the tables have all
NAMES = {"quietfault": "QuietFault", "genetic": "Genetic algorithm", "annealing": "Simulated annealing", "random": "Random search", "grid": "Plain grid"}
COLORS = {"quietfault": "#257de0", "random": "#f47230", "genetic": "#00b894", "annealing": "#f2a600", "grid": "#ee7fac"}
LINES = {"annealing": "--", "grid": "--"}
MARKERS = {"quietfault": "o", "random": "s", "genetic": "^"}


def _kinds(res: SearchResult) -> int:
    """Different silent failures: scenario, fault type and hazard."""
    return len({(h.scenario, h.fault.sensor, h.fault.type, h.outcome.hazard) for h in res.hits})


def _brief(res: SearchResult) -> dict:
    return {"runs": res.runs, "silent_runs": res.counts["silent"], "kinds": _kinds(res),
            "best": res.best.severity if res.best else None, "curve": res.curve}


def _all_methods(runner, space: Space, budget: int, seeds: range, first: SearchResult) -> dict:
    """Every method on the same grid with the same number of runs. Methods
    that make random choices run once per seed; the sensor noise is the same."""
    return {
        "quietfault": [_brief(first)] + [_brief(quietfault_search(runner, space, budget, 1, search_seed=s))
                                         for s in list(seeds)[1:]],
        "genetic": [_brief(genetic_search(runner, space, budget, s)) for s in seeds],
        "annealing": [_brief(annealing_search(runner, space, budget, s)) for s in seeds],
        "random": [_brief(random_search(runner, space, budget, s)) for s in seeds],
        "grid": [_brief(grid_search(runner, space, budget, 1))],
    }


def evaluate_variant(v: dict, budget: int, seeds: range) -> dict:
    device = changed_device(v["device"], v.get("model"))
    guards = v["guards"]
    runner = make_runner(device, guards)
    space = Space.fine(device)
    row: dict = {"id": v["id"], "split": v["split"], "device": v["device"], "guards": guards, "model": v.get("model", {}),
                 "findings": []}

    qf = quietfault_search(runner, space, budget, 1)
    row["bugs"] = qf.bugs
    row["methods"] = _all_methods(runner, space, budget, seeds, qf)

    specs = [RunSpec(s, (), 1) for s in device.scenarios]
    for h in sorted(qf.best_per_type().values(), key=lambda h: h.severity)[:6]:
        robust = robust_version(runner, qf, h, range(1, 21))
        cases = [(h.scenario, (h.fault,))]
        if robust and robust[0].fault != h.fault:
            cases.append((robust[0].scenario, (robust[0].fault,)))
        g = test_guards(device, guards, cases)
        rec = next((r for r in g["rows"] if r["guards"] == g["recommended"]), None)
        row["findings"].append({
            "scenario": h.scenario, "text": describe(h.fault, device), "type": h.fault.type, "severity": h.severity,
            "hazard": device.hazard(h.outcome.hazard).title, "recommended": g["recommended"],
            "reproduction": reproduce(runner, h.scenario, (h.fault,), range(1, 21)),
            "fixed": [rec["fixed"], rec["tested"]] if rec else None})
        specs.append(RunSpec(h.scenario, (h.fault,), 1))
    row["false_alarms_before"] = false_alarms(runner, 100)

    first = next((f for f in row["findings"] if f["recommended"]), None)
    if first:  # switch the check on and search again
        fixed = with_guards(device, guards, tuple(first["recommended"]))
        r2 = make_runner(device, fixed)
        again = quietfault_search(r2, space, budget, 1)
        row["after_fix"] = {"added": first["recommended"], "best_before": qf.best.severity,
                            "best_after": again.best.severity if again.best else None,
                            "text": describe(again.best.fault, device) if again.best else None,
                            "false_alarms": false_alarms(r2, 100)}

    # small grid: the exhaustive search is the answer key for "smallest"
    sc = qf.best.scenario if qf.best else next(iter(device.scenarios))
    small = Space.small(device, sc)
    truth = exhaustive_search(runner, small)
    n = int(small.size * SMALL_SHARE)
    row["small"] = {"scenario": sc, "grid": small.size, "budget": n,
                    "minimum": truth.best.severity if truth.best else None, "silent": truth.counts["silent"],
                    "best": {m: [x["best"] for x in xs] for m, xs in _all_methods(
                        runner, small, n, seeds, quietfault_search(runner, small, n, 1)).items()}}
    row["confirm"] = confirm_runs(device, guards, specs)
    return row


# --------------------------------------------------------------- numbers


def _med(xs: list) -> float | None:
    """Median where 'nothing found' counts as worst."""
    ys = [float("inf") if x is None else x for x in xs]
    m = st.median(ys) if ys else float("inf")
    return None if m == float("inf") else m


def _sign_test(wins: int, losses: int) -> float | None:
    """Two-sided sign test: how likely is such a lopsided score if both
    methods were equally good? Ties are left out."""
    n, k = wins + losses, min(wins, losses)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2**n) if n else None


def _seed_spread(per_variant: list[list[dict]]) -> float | None:
    """How much the result depends on luck: worst seed against best seed,
    averaged over the variants."""
    out = []
    for runs in per_variant:
        best = [x["best"] for x in runs if x["best"] is not None]
        if len(runs) > 1 and best:
            out.append(max(best) / min(best) - 1)
    return st.mean(out) if out else None


def _reach(curve: list, target: float) -> int | None:
    return next((n for n, s in curve if s <= target + 1e-9), None)


def summarise(rows: list[dict], scores: list[dict]) -> dict:
    out: dict = {"variants": len(rows)}
    for m in METHODS:
        runs = [x for r in rows for x in r["methods"][m]]
        ratios, reach = [], []
        for r in rows:
            known = [x["best"] for k in METHODS for x in r["methods"][k] if x["best"] is not None]
            if not known:
                continue
            low = min(known)
            ratios.append(_med([x["best"] / low if x["best"] else None for x in r["methods"][m]]))
            reach.append(_med([_reach(x["curve"], low * 1.10) for x in r["methods"][m]]))
        out[m] = {
            "runs_per_variant": round(st.mean(x["runs"] for x in runs)),
            "found_any": sum(any(x["best"] is not None for x in r["methods"][m]) for r in rows),
            "silent_runs": round(st.mean(x["silent_runs"] for x in runs)),
            "kinds": round(st.mean(x["kinds"] for x in runs), 2),
            "median_ratio_to_best_known": _med(ratios),
            "reached_10pct": sum(x is not None for x in reach), "reach_of": len(reach),
            "median_runs_to_10pct": _med(reach),
            "seed_spread": _seed_spread([r["methods"][m] for r in rows]),
        }
    for other in METHODS[1:]:
        w = t = lo = 0
        for r in rows:
            a, b = _med([x["best"] for x in r["methods"]["quietfault"]]), _med([x["best"] for x in r["methods"][other]])
            if a is None and b is None or (a is not None and b is not None and abs(a - b) < 1e-9):
                t += 1
            elif b is None or (a is not None and a < b):
                w += 1
            else:
                lo += 1
        out[f"versus_{other}"] = {"wins": w, "ties": t, "losses": lo, "p": _sign_test(w, lo)}

    small = [r["small"] for r in rows if r["small"]["minimum"]]
    out["small_grid"] = {"variants": len(small)}
    for m in METHODS:
        gaps = [_med([None if x is None else x / s["minimum"] - 1 for x in s["best"][m]]) for s in small]
        out["small_grid"][m] = {"exact": sum(g is not None and g < 1e-9 for g in gaps), "median_gap": _med(gaps),
                                "worst_gap": None if None in gaps else max(gaps, default=None),
                                "not_found": gaps.count(None)}
    out["diagnosis"] = {"correct": sum(s["correct"] for s in scores), "of": len(scores),
                        "faulty_correct": sum(s["correct"] for s in scores if s["change"] != "none"),
                        "faulty": sum(s["change"] != "none" for s in scores),
                        "complete_correct": sum(s["correct"] for s in scores if s["change"] == "none"),
                        "complete": sum(s["change"] == "none" for s in scores),
                        "in_any_finding": sum(s["in_any_finding"] for s in scores if s["change"] != "none")}
    fnd = [f for r in rows for f in r["findings"]]
    out["guards"] = {"findings": len(fnd), "fixed": sum(bool(f["recommended"]) for f in fnd),
                     "no_software_fix": sum(not f["recommended"] for f in fnd),
                     "by_guard": {}}
    for f in fnd:
        for g in f["recommended"] or []:
            out["guards"]["by_guard"][g] = out["guards"]["by_guard"].get(g, 0) + 1
    out["reproduction"] = {"silent": sum(f["reproduction"]["silent"] for f in fnd),
                           "seeds": sum(f["reproduction"]["seeds"] for f in fnd)}
    after = [r["after_fix"] for r in rows if "after_fix" in r]
    out["after_fix"] = {"variants": len(after), "closed": sum(a["best_after"] is None for a in after),
                        "larger": sum(a["best_after"] is not None and a["best_after"] > a["best_before"] + 1e-9
                                      for a in after),
                        "not_larger": sum(a["best_after"] is not None and a["best_after"] <= a["best_before"] + 1e-9
                                          for a in after)}
    fa = [r["false_alarms_before"] for r in rows]
    fb = [a["false_alarms"] for a in after]
    out["false_alarms"] = {"before": [sum(x["alarms"] for x in fa), sum(x["runs"] for x in fa)],
                           "after": [sum(x["alarms"] for x in fb), sum(x["runs"] for x in fb)]}
    conf = [r["confirm"] for r in rows]
    if conf and all(c["done"] for c in conf):
        out["backends"] = {"done": True, "agreed": sum(c["agreed"] for c in conf), "total": sum(c["total"] for c in conf),
                           "identical": sum(c["identical"] for c in conf)}
    else:
        out["backends"] = {"done": False, "reason": next((c["reason"] for c in conf if not c["done"]), "")}
    return out


# ---------------------------------------------------------------- charts


def _style():
    import matplotlib

    matplotlib.use("svg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.family": "sans-serif", "font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.edgecolor": "#999", "axes.grid": True,
                         "grid.color": "#e8e8e8", "axes.axisbelow": True, "svg.hashsalt": "quietfault",
                         "figure.facecolor": "white", "legend.frameon": False})
    return plt


def charts(rows: list[dict], out: Path, budget: int) -> None:
    plt = _style()
    meta = {"Date": None, "Creator": None}
    n = len(rows)
    y = {r["id"]: n - 1 - i for i, r in enumerate(rows)}

    fig, ax = plt.subplots(figsize=(8, 0.29 * n + 1.5))
    for m in SHOWN:
        pts = [(_med([x["best"] for x in r["methods"][m]]), y[r["id"]]) for r in rows]
        pts = [p for p in pts if p[0] is not None]
        ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=46, marker=MARKERS[m], color=COLORS[m],
                   edgecolor="white", linewidth=0.8, label=NAMES[m], zorder=3)
    ax.set_yticks(list(y.values()), [r["id"] for r in rows])
    ax.set_xlabel("Severity of the smallest silent fault found (smaller is better)")
    ax.set_xlim(left=0)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1), ncol=3)
    fig.tight_layout()
    fig.savefig(out / "severity.svg", metadata=meta)
    plt.close(fig)

    xs = [int(budget * k / 60) for k in range(1, 61)]
    fig, ax = plt.subplots(figsize=(8, 4))
    for m in METHODS:
        ys = []
        for x in xs:
            ratio = []
            for r in rows:
                known = [b["best"] for k in METHODS for b in r["methods"][k] if b["best"] is not None]
                if known:
                    at = [min((s for c, s in b["curve"] if c <= x), default=None) for b in r["methods"][m]]
                    ratio.append(_med([None if a is None else a / min(known) for a in at]))
            ys.append(_med(ratio))
        pts = [(a, b) for a, b in zip(xs, ys) if b is not None]
        if pts:
            ax.plot(*zip(*pts), color=COLORS[m], lw=2, label=NAMES[m], ls=LINES.get(m, "-"))
    ax.set_xlabel("Simulation runs")
    ax.set_ylabel("Best severity so far,\nrelative to the smallest known (median)")
    ax.set_xlim(0, budget)
    ax.set_ylim(0.95, 2.6)
    ax.legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(out / "convergence.svg", metadata=meta)
    plt.close(fig)

    small = [r for r in rows if r["small"]["minimum"]]
    fig, ax = plt.subplots(figsize=(8, 0.29 * len(small) + 1.5))
    for m in SHOWN:
        pts = []
        for i, r in enumerate(small):
            g = _med([None if v is None else 100 * (v / r["small"]["minimum"] - 1) for v in r["small"]["best"][m]])
            if g is not None:
                pts.append((g, len(small) - 1 - i))
        if pts:
            ax.scatter(*zip(*pts), s=46, marker=MARKERS[m], color=COLORS[m], edgecolor="white", linewidth=0.8,
                       label=NAMES[m], zorder=3)
    ax.set_yticks(range(len(small)), [r["id"] for r in reversed(small)])
    ax.set_xlabel(f"Gap from the true grid minimum in percent, using {SMALL_SHARE:.0%} of the grid (0 is perfect)")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1), ncol=3)
    fig.tight_layout()
    fig.savefig(out / "small_grid_gap.svg", metadata=meta)
    plt.close(fig)


# ---------------------------------------------------------------- tables


def _f(v, d=3) -> str:
    return "none" if v is None else f"{v:.{d}f}"


def _pct(v) -> str:
    return "none" if v is None else f"{100 * v:.1f} %"


def _md(head: list[str], rows: list[list]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
                     + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def _versus(v: dict) -> str:
    p = "" if v["p"] is None else (", p < 0.001" if v["p"] < 0.001 else f", p = {v['p']:.3f}")
    return f"{v['wins']} smaller, {v['ties']} equal, {v['losses']} larger{p}"


def headline_table(s: dict) -> str:
    """One column per split."""
    parts = [k for k in ("dev", "test", "all") if k in s]
    b = lambda p: s[p]["backends"]  # noqa: E731
    row = lambda name, f: [name, *(f(s[p]) for p in parts)]  # noqa: E731
    lines = [row("Variants", lambda x: x["variants"])]
    for m in METHODS:
        lines.append(row(f"{NAMES[m]}: variants with a silent failure found", lambda x: x[m]["found_any"]))
    for m in METHODS:
        lines.append(row(f"{NAMES[m]}: different silent failures found (mean)", lambda x: x[m]["kinds"]))
    for m in METHODS:
        lines.append(row(f"{NAMES[m]}: best severity relative to smallest known (median)",
                         lambda x: _f(x[m]["median_ratio_to_best_known"], 2)))
    for m in METHODS:
        lines.append(row(f"{NAMES[m]}: variants that got within 10 % of the smallest known",
                         lambda x: f"{x[m]['reached_10pct']} of {x[m]['reach_of']}"))
    for m in METHODS[:-1]:
        lines.append(row(f"{NAMES[m]}: worst seed against best seed (mean difference)",
                         lambda x: _pct(x[m]["seed_spread"])))
    lines += [
        row("QuietFault: runs needed to get within 10 % (median)",
            lambda x: _f(x["quietfault"]["median_runs_to_10pct"], 0)),
    ]
    for m in METHODS[1:]:
        lines.append(row(f"QuietFault against {NAMES[m].lower()}", lambda x: _versus(x[f"versus_{m}"])))
    for m in METHODS:
        lines.append(row(f"Small grid, {NAMES[m]}: true minimum found",
                         lambda x: f"{x['small_grid'][m]['exact']} of {x['small_grid']['variants']}"))
    for m in METHODS:
        lines.append(row(f"Small grid, {NAMES[m]}: median and worst gap",
                         lambda x: f"{_pct(x['small_grid'][m]['median_gap'])}, {_pct(x['small_grid'][m]['worst_gap'])}"))
    lines += [
        row("Missing check named correctly, all variants", lambda x: f"{x['diagnosis']['correct']} of {x['diagnosis']['of']}"),
        row("... variants with a removed or weakened check",
            lambda x: f"{x['diagnosis']['faulty_correct']} of {x['diagnosis']['faulty']}"),
        row("... complete variants (correct answer: none)",
            lambda x: f"{x['diagnosis']['complete_correct']} of {x['diagnosis']['complete']}"),
        row("Silent failures for which a tested check works",
            lambda x: f"{x['guards']['fixed']} of {x['guards']['findings']}"),
        row("After the fix, smallest silent fault got larger or vanished",
            lambda x: f"{x['after_fix']['larger'] + x['after_fix']['closed']} of {x['after_fix']['variants']}"),
        row("False alarms, variants as they are", lambda x: "{} of {}".format(*x["false_alarms"]["before"])),
        row("False alarms, with the recommended check", lambda x: "{} of {}".format(*x["false_alarms"]["after"])),
        row("Silent again under other noise seeds",
            lambda x: f"{x['reproduction']['silent']} of {x['reproduction']['seeds']}"),
        ["Native and AVR backend agree", *(f"{b(p)['agreed']} of {b(p)['total']}" if b(p)["done"] else "not done"
                                           for p in parts)],
        ["... with identical outputs in every step", *(f"{b(p)['identical']} of {b(p)['total']}" if b(p)["done"]
                                                       else "not done" for p in parts)],
    ]
    return _md(["Measure", *(p if p != "all" else "all" for p in parts)], lines)


def _published(rows: list[dict]) -> list[str]:
    """The case study: firmware from outside, exactly as published."""
    if not rows:
        return []
    r = rows[0]
    c = r["confirm"]
    table = _md(["Smallest silent fault per type", "Scenario", "Hazard", "Severity", "Silent under other noise",
                 "Check that works"],
                [[f["text"], f["scenario"], f["hazard"], _f(f["severity"]),
                  f"{f['reproduction']['silent']} of {f['reproduction']['seeds']}",
                  " + ".join(f["recommended"]) if f["recommended"] else "none"] for f in r["findings"]])
    conf = f"Both backends agree on {c['agreed']} of {c['total']} runs." if c["done"] else "Confirmation not done."
    return ["## Case study: published open-source firmware (STC-1000+)", "",
            f"Unchanged thermostat logic, no added checks. {conf} The firmware uses {c.get('flash_bytes', '?')} bytes of "
            f"flash on the ATmega328P.", "", table, ""]


def results_md(data: dict) -> str:
    rows, scores = data["rows"], {s["id"]: s for s in data["scores"]}
    med = lambda r, m: _med([x["best"] for x in r["methods"][m]])  # noqa: E731
    pub = [r for r in rows if r["split"] == "published"]
    rows = [r for r in rows if r["split"] != "published"]
    t = _md(["Variant", "Split", *(NAMES[m] for m in METHODS), "Expected check", "Named check", "Correct"],
            [[r["id"], r["split"], *(_f(med(r, m)) for m in METHODS),
              scores[r["id"]]["expected"], scores[r["id"]]["named"], "yes" if scores[r["id"]]["correct"] else "no"]
             for r in rows])
    fx = _md(["Variant", "Smallest silent fault", "Severity", "Check added", "Smallest after the fix", "Severity"],
             [[r["id"], r["findings"][0]["text"] if r["findings"] else "none found",
               _f(r["findings"][0]["severity"]) if r["findings"] else "",
               " + ".join(r["after_fix"]["added"]) if "after_fix" in r
               else ("no tested check works" if r["findings"] else "nothing to fix"),
               (r["after_fix"]["text"] or "none found") if "after_fix" in r else "",
               _f(r["after_fix"]["best_after"]) if "after_fix" in r else ""] for r in rows])
    diff = [i | {"id": r["id"]} for r in data["rows"] if r["confirm"]["done"] for i in r["confirm"]["items"] if not i["agree"]]
    out = [
        "# Evaluation results", "",
        f"Generated by `quietfault evaluate` on {data['created']}. Do not edit: every number comes from "
        f"`summary.json`, which is written by the same command.", "",
        f"{data['budget']} runs per method and variant. Methods that make random choices ran with {data['seeds']} seeds; "
        f"their median is shown. Small grids searched with {SMALL_SHARE:.0%} of their size.", "",
        "## Summary", "", headline_table(data["summary"]), "", "## Smallest severity and named check per variant", "", t,
        "", "## Effect of the recommended check", "", fx, "", *_published(pub), "## Backend disagreements", "",
    ]
    if any(not r["confirm"]["done"] for r in data["rows"]):
        out.append("Confirmation on simavr was **not done**: " + next(iter(data["summary"].values()))["backends"].get("reason", ""))
    elif diff:
        out += [f"- {d['id']}, {d['scenario']}: {d['note']}" for d in diff]
    else:
        out.append("None.")
    return "\n".join(out) + "\n"


def write_all(data: dict, out: Path) -> None:
    """Tables, charts and the report block, all from the stored raw data."""
    (out / "summary.json").write_text(json.dumps(data, indent=1))
    scored = [r for r in data["rows"] if r["split"] != "published"]
    with open(out / "variants.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["variant", "split", *METHODS, "small_grid_minimum",
                    "small_grid_quietfault", "expected_check", "named_check", "correct"])
        for r, s in zip(scored, data["scores"]):
            w.writerow([r["id"], r["split"], *(_med([x["best"] for x in r["methods"][m]]) for m in METHODS),
                        r["small"]["minimum"], _med(r["small"]["best"]["quietfault"]), s["expected"], s["named"],
                        s["correct"]])
    test = [r for r in scored if r["split"] == "test"] or scored
    charts(test, out, data["budget"])
    (out / "RESULTS.md").write_text(results_md(data))
    if out.name == "results":
        fill_report(data["summary"], data["budget"], data["created"])


def summaries(rows: list[dict], scores: list[dict]) -> dict:
    out = {}
    for name in ("dev", "test", "all"):
        part = [r for r in rows if r["split"] != "published" and name in ("all", r["split"])]
        if part:
            out[name] = summarise(part, [s for s in scores if name in ("all", s["split"])])
    return out


def redraw() -> int:
    out = EVAL_DIR / "results"
    data = json.loads((out / "summary.json").read_text())
    data["summary"] = summaries(data["rows"], data["scores"])  # derived from the stored runs again
    write_all(data, out)
    print(f"Tables and charts written again from {out.relative_to(ROOT)}/summary.json; nothing was simulated.")
    return 0


def fill_report(summary: dict, budget: int, created: str) -> None:
    """Puts the generated table between the markers in docs/REPORT.md."""
    path = ROOT / "docs" / "REPORT.md"
    if not path.exists():
        return
    block = (f"<!-- results:start (written by `quietfault evaluate`, do not edit) -->\n\n"
             f"Run on {created} with {budget} runs per method and variant.\n\n{headline_table(summary)}\n\n"
             f"<!-- results:end -->")
    text = path.read_text()
    new = re.sub(r"<!-- results:start.*?results:end -->", lambda _: block, text, flags=re.S)
    if new != text:
        path.write_text(new)


def _share_cores(n: int) -> None:
    os.environ["QF_WORKERS"] = str(n)


def _job(args: tuple) -> dict:
    return evaluate_variant(*args)


def evaluate(split: str = "all", quick: bool = False) -> int:
    from .score import score

    t0 = time.time()
    variants = [v for v in yaml.safe_load((EVAL_DIR / "variants.yaml").read_text()) if split in ("all", v["split"])]
    variants.sort(key=lambda v: -SLOW.get(v["device"], 0))  # long jobs first, so that no core waits at the end
    budget, seeds, out = BUDGET, SEEDS, EVAL_DIR / "results"
    if quick or split != "all":
        out = EVAL_DIR / "results-quick"
    if quick:
        variants, budget, seeds = [v for v in variants if v["split"] == "dev"][::7], 800, range(1, 3)
    out.mkdir(parents=True, exist_ok=True)
    if avr_missing():
        print(f"warning: confirmation on simavr will be marked 'not done': {avr_missing()}", file=sys.stderr)
    rows = []
    side = max(1, min(len(variants), workers() // 3))  # variants are independent: several side by side
    with ProcessPoolExecutor(side, mp_context=mp.get_context("spawn"), initializer=_share_cores,
                             initargs=(max(1, workers() // side),)) as pool:
        for n, row in enumerate(pool.map(_job, [(v, budget, seeds) for v in variants]), 1):
            rows.append(row)
            b = row["methods"]["quietfault"][0]["best"]
            print(f"[{n:2}/{len(variants)}] {row['id']:<18} smallest silent severity {_f(b)}", flush=True)

    order = {v["id"]: n for n, v in enumerate(yaml.safe_load((EVAL_DIR / "variants.yaml").read_text()))}
    rows.sort(key=lambda r: order[r["id"]])
    scores = score(rows)  # the key is opened only now
    summary = summaries(rows, scores)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    data = {"created": created, "budget": budget, "seeds": len(seeds), "summary": summary, "scores": scores,
            "machine": {"system": platform.platform(), "python": platform.python_version(), "workers": workers()},
            "seconds": round(time.time() - t0, 1), "rows": rows}
    write_all(data, out)
    print("\n" + headline_table(summary))
    print(f"\n{time.time() - t0:.0f} s. Tables, charts and raw data: {out.relative_to(ROOT)}/")
    return 0


