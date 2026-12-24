"""quietfault demo: the whole story on the water tank, in well under 3 minutes."""

from __future__ import annotations

import argparse
import time

from . import DISCLAIMER


def _title(n: int, text: str) -> None:
    print(f"\n{'=' * 78}\nStep {n}. {text}\n{'=' * 78}")


def demo() -> int:
    from .analysis import analyse, make_runner, save_result
    from .cli import _bar, cmd_replay, print_confirm, print_finding
    from .confirm import confirm_result
    from .devices import load_device
    from .explain import explain, verdict_text
    from .faults import Fault, describe
    from .fixes import test_guards
    from .runner import RunSpec

    t0 = time.time()
    print("QuietFault demo.", DISCLAIMER)
    tank = load_device("tank")

    _title(1, "The healthy water tank is safe")
    runner = make_runner(tank, tank.shipped)
    for s in tank.scenarios.values():
        o = runner.run(RunSpec(s.name))
        print(f"  {s.title:<28} {o.verdict}, {o.switches} pump switches, warning: {'yes' if o.warned else 'no'}")

    _title(2, "Search for the smallest silent sensor fault (normal day)")
    result = analyse("tank", ["normal"], budget=3000, seed=1, progress=_bar)
    c = result["search"]["counts"]
    print(f"  {result['search']['runs']} runs: {c['safe']} safe, {c['loud']} loud, {c['silent']} silent")
    print_finding(result, 0)

    _title(3, "Replay it")
    cmd_replay(argparse.Namespace(result=result["id"]))

    _title(4, "Add the recommended check and search again")
    for row in result["findings"][0]["guards"]["rows"]:
        if len(row["guards"]) == 1:
            print(f"  {row['title']:<34} {'works' if row['works'] else 'does not help enough':<22}"
                  f" fixed {row['fixed']}/{row['tested']}, false alarms {row['false_alarms']['alarms']}"
                  f"/{row['false_alarms']['runs']}")
    fix = result["fix"]
    if fix.get("search"):
        print(f"\n  {fix['change']['text']}")
        if fix["search"]["best"]:
            print(f"  Smallest silent fault now: {fix['search']['best']['text'][0]}")
    else:
        print(f"\n  {fix['text']}")

    _title(5, "Confirm on ATmega328P machine code in simavr")
    result["confirm"] = confirm_result(tank, result)
    save_result(result)
    print_confirm(result["confirm"])

    _title(6, "An honest limit: a fault that software cannot see")
    inc = load_device("incubator")
    case = inc.raw["undetectable"]
    f = Fault.from_dict({k: v for k, v in case.items() if k != "scenario"})
    info = explain(make_runner(inc, inc.shipped), case["scenario"], (f,), 1)
    print(f"  {inc.title}: {describe(f, inc)}")
    print(f"  {verdict_text(info['verdict'])}.")
    print(f"  {test_guards(inc, inc.shipped, [(case['scenario'], (f,))], seeds=10)['text']}")

    print(f"\nDemo finished in {time.time() - t0:.0f} s. Stored result: {result['id']}")
    print("Open the dashboard with: quietfault dashboard")
    return 0
