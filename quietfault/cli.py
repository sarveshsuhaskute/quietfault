"""Command line: quietfault search | replay | confirm | evaluate | demo | dashboard."""

from __future__ import annotations

import argparse
import sys
import time

from . import DISCLAIMER, __version__


def _bar(stage: str, share: float) -> None:
    if sys.stderr.isatty():
        n = int(share * 30)
        end = "\n" if share >= 1 else ""
        print(f"\r  [{'#' * n}{'.' * (30 - n)}] {share * 100:3.0f} %  {stage:<38}", end=end, file=sys.stderr, flush=True)


def _guards(args, device) -> dict | None:
    if args.guards is None:
        return None
    names = [g for g in args.guards.split(",") if g and g != "none"]
    for g in names:
        device.guard_params(g)
    return {g: {} for g in names}


def print_finding(result: dict, n: int, full: bool = True) -> None:
    f = result["findings"][n]
    e = f["explain"]
    print(f"\n#{n + 1}  {f['text'][0]}")
    print(f"    Scenario: {f['scenario_title']}   severity {f['severity']:.3f} "
          f"(magnitude {f['magnitude'] * 100:.1f} % of span, duration {f['duration_s']:g} s)")
    print(f"    {' -> '.join(e['chain'])}")
    wd = e["wrong_decision"]
    if wd:
        print(f"    Wrong decision at t = {wd['t']:.1f} s: the firmware {wd['text']}.")
        print(f"      It read {wd['reading']:.1f} but the true value was {wd['true_value']:.1f}.")
    print(f"    Hazard at t = {f['hazard_s']:.1f} s: {f['hazard']}.")
    r = f["reproduction"]
    print(f"    Reproduces silently with {r['silent']} of {r['seeds']} noise seeds.")
    rb = f.get("robust")
    if rb and not rb["same"]:
        print(f"    Smallest that is silent with at least 90 % of the seeds: {rb['text'][0]}, "
              f"severity {rb['severity']:.3f} ({rb['reproduction']['silent']} of {rb['reproduction']['seeds']}).")
    if full:
        print("    Why no check fired:")
        for c in e["checks"]:
            if c["present"]:
                print(f"      - {c['title']}: {c['measured']} (limit: {c['limit']})")
        missing = [c["title"] for c in e["checks"] if not c["present"]]
        if missing:
            print(f"      - not in this firmware: {', '.join(missing)}")
    if "guards" in f:
        print(f"    Fix: {f['guards']['text']}")


def print_result(result: dict) -> None:
    s = result["search"]
    print(f"\n{result['device_title']}   protection in firmware: {result['guards_label']}")
    for b in s["bugs"]:
        print(f"  FIRMWARE BUG in scenario '{b['scenario']}': {b['hazard']} at {b['hazard_s']:.0f} s "
              f"without any fault. Fault search skipped there.")
    c = s["counts"]
    print(f"  {s['runs']} runs on a grid of {s['grid_size']:,} faults: "
          f"{c['safe']} safe, {c['loud']} loud, {c['silent']} silent")
    fa = result["false_alarms"]
    print(f"  False alarms in healthy runs: {fa['alarms']} of {fa['runs']}")
    if not result["findings"]:
        print("  No silent failure found.")
    else:
        print(f"\n  Silent failures, best per fault type ({s['wording']}):")
        for n in range(len(result["findings"])):
            print_finding(result, n, full=n == 0)
        print("\n  Trade-off curve (shorter against weaker):")
        for p in s["tradeoff"][:10]:
            print(f"    {p['duration_s']:>7g} s   {p['magnitude'] * 100:5.1f} % of span   {p['type']}")
    fix = result["fix"]
    if fix and fix["guards"]:
        best = fix["search"]["best"]
        print(f"\n  After adding '{fix['title']}': {fix['change']['text']}")
        if best:
            print(f"    Smallest found now: {best['text'][0]} ({best['scenario_title']})")
        fa = fix["false_alarms"]
        print(f"    False alarms with the check on: {fa['alarms']} of {fa['runs']} healthy runs")
    print(f"\n  Result id: {result['id']}   ({result['seconds']} s)")
    print(f"  Next: quietfault replay {result['id']}   |   quietfault confirm {result['id']}")


def cmd_search(args) -> int:
    from .analysis import analyse, pair_search
    from .devices import load_device

    device = load_device(args.device)
    scenarios = [args.scenario] if args.scenario else None
    if args.pairs:
        r = pair_search(args.device, scenarios, _guards(args, device), args.runs, args.seed)
        print(f"Pairs of faults on {device.title}: {r['runs']} runs (limit {r['max_runs']}), "
              f"{r['pairs_found']} silent pairs whose single faults are not silent")
        for b in r["best"]:
            print(f"  severity {b['severity']:.3f}  [{b['scenario']}]  " + "  AND  ".join(b["text"]))
        return 0
    result = analyse(args.device, scenarios, _guards(args, device), args.runs, args.seed, progress=_bar)
    print_result(result)
    return 0


def _plot(series: list[float], lo: float, hi: float, marks: dict[int, str], other: list[float] | None = None,
          height: int = 12) -> list[str]:
    rows = [[" "] * len(series) for _ in range(height)]
    y = lambda v: min(height - 1, max(0, int((hi - v) / (hi - lo) * (height - 1) + 0.5)))  # noqa: E731
    if other:
        for x, v in enumerate(other):
            rows[y(v)][x] = "o"
    for x, v in enumerate(series):
        rows[y(v)][x] = "#"
    for x in marks:
        for r in rows:
            if r[min(x, len(series) - 1)] == " ":
                r[min(x, len(series) - 1)] = "|"
    return ["".join(r) for r in rows]


def cmd_replay(args) -> int:
    import numpy as np

    from .analysis import load_result, make_runner
    from .devices import load_device
    from .explain import explain, verdict_text
    from .faults import Fault

    result, n = load_result(args.result)
    if not result["findings"]:
        print("This result has no silent failure to replay.")
        return 0
    device = load_device(result["device"])
    f = result["findings"][n]
    runner = make_runner(device, result["guards"])
    if runner.build.id != result["firmware_build"]:
        print("Note: the firmware or the model changed since this result was stored.")
    e = explain(runner, f["scenario"], tuple(Fault.from_dict(x) for x in f["faults"]), result["seed"])
    s = device.sensors[0]
    t = np.array(e["series"]["t"])
    width = 100
    grid = np.linspace(t[0], t[-1], width)
    true = np.interp(grid, t, e["series"]["sensors"][s.name]["true"])
    read = np.interp(grid, t, e["series"]["sensors"][s.name]["reading"])
    lo, hi = min(true.min(), read.min()), max(true.max(), read.max())
    pad = (hi - lo) * 0.05 or 1
    x = lambda v: int((v - t[0]) / (t[-1] - t[0]) * (width - 1))  # noqa: E731
    marks = {x(m["t"]): m["label"] for m in e["markers"]}
    print(f"\n{device.title}, {f['scenario_title']}: {f['text'][0]}")
    print(f"{s.title} [{s.unit}]   # true value   o what the firmware reads\n")
    for k, line in enumerate(_plot(true.tolist(), lo - pad, hi + pad, marks, read.tolist())):
        v = hi + pad - (hi - lo + 2 * pad) * k / 11
        print(f"{v:8.1f} |{line}")
    act = np.interp(grid, t, e["series"]["actuators"][device.actuators[0]])
    print(f"{device.actuators[0][:8]:>8} |" + "".join("=" if a > 0.5 else "." for a in act))
    print(" " * 9 + f"0 s{'':<{width - 10}}{t[-1]:.0f} s\n")
    for m in e["markers"]:
        print(f"  t = {m['t']:8.1f} s   {m['label']}")
    print(f"\n{verdict_text(e['verdict'])}")
    if e["wrong_decision"]:
        print(f"The firmware {e['wrong_decision']['text']}.")
    same = e["verdict"] == "silent" and abs(e["hazard"]["t"] - f["hazard_s"]) < 1e-6
    print(f"Matches the stored result: {'yes' if same else 'NO'}")
    return 0 if same else 1


def cmd_confirm(args) -> int:
    from .analysis import load_result, save_result
    from .confirm import confirm_result
    from .devices import load_device

    result, _ = load_result(args.result)
    device = load_device(result["device"])
    print(f"Replaying {result['id']} on ATmega328P machine code in simavr ...")
    conf = confirm_result(device, result)
    result["confirm"] = conf
    save_result(result)
    print_confirm(conf)
    if not conf["done"]:
        return 2
    return 0 if conf["agreed"] == conf["total"] else 1


def _when(o: dict) -> str:
    return o["verdict"] + (f", {o['hazard_s']:.1f} s" if o["hazard_s"] >= 0 else "")


def print_confirm(conf: dict) -> None:
    if not conf["done"]:
        print(f"Confirmation: NOT DONE. {conf['reason']}")
        return
    for part, title in (("original", "Original firmware"), ("fixed", "Repaired firmware")):
        block = conf.get(part)
        if not block:
            continue
        print(f"\n{title}: {block['flash_bytes']} bytes flash, {block['ram_bytes']} bytes RAM ({block['mcu']})")
        for i in block["items"]:
            what = i["faults"][0]["type"] if i["faults"] else "healthy"
            a, b = i["native"], i["avr"]
            print(f"  {'agree   ' if i['agree'] else 'DISAGREE'} {i['scenario']:<13} {what:<14} "
                  f"native {_when(a):<18} | AVR {_when(b):<18}"
                  f"{'   identical outputs' if i['identical'] else ''}")
            if not i["agree"]:
                print(f"           {i['note']}")
    print(f"\nBackends agree on {conf['agreed']} of {conf['total']} runs.")


def cmd_evaluate(args) -> int:
    from .evaluate import evaluate, redraw

    if args.redraw:
        return redraw()
    return evaluate(split=args.split, quick=args.quick)


def cmd_demo(args) -> int:
    from .demo import demo

    return demo()


def cmd_dashboard(args) -> int:
    import uvicorn

    print(f"QuietFault dashboard: http://127.0.0.1:{args.port}   (stop with Ctrl-C)")
    uvicorn.run("quietfault.server:app", host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def cmd_devices(args) -> int:
    from .devices import list_devices, load_device

    for n in list_devices():
        d = load_device(n)
        print(f"{n:<12} {d.title}. Scenarios: {', '.join(d.scenarios)}. Guards: {', '.join(d.guard_names)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="quietfault", description="Finds the smallest silent sensor fault in a small "
                                "embedded device and tests a fix for it.", epilog=DISCLAIMER)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="search one device, explain the result and test a fix")
    s.add_argument("device")
    s.add_argument("--scenario", help="only this scenario (default: all)")
    s.add_argument("--runs", type=int, default=3000, help="number of simulation runs (default 3000)")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--guards", help="comma separated guards instead of the shipped ones, or 'none'")
    s.add_argument("--pairs", action="store_true", help="search pairs of faults; --runs is the limit")
    s.set_defaults(fn=cmd_search)

    s = sub.add_parser("replay", help="show a stored result on a timeline")
    s.add_argument("result", help="result id, for example tank-1a2b3c or tank-1a2b3c.2")
    s.set_defaults(fn=cmd_replay)

    s = sub.add_parser("confirm", help="run a stored result on AVR machine code in simavr")
    s.add_argument("result")
    s.set_defaults(fn=cmd_confirm)

    s = sub.add_parser("evaluate", help="run the full evaluation and write all tables and charts")
    s.add_argument("--split", choices=["dev", "test", "all"], default="all")
    s.add_argument("--quick", action="store_true", help="small run for trying it out; writes to a separate folder")
    s.add_argument("--redraw", action="store_true", help="only write tables and charts again from the stored data")
    s.set_defaults(fn=cmd_evaluate)

    s = sub.add_parser("demo", help="full demo in under 3 minutes")
    s.set_defaults(fn=cmd_demo)

    s = sub.add_parser("dashboard", help="start the web dashboard")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=cmd_dashboard)

    s = sub.add_parser("devices", help="list the devices")
    s.set_defaults(fn=cmd_devices)

    args = p.parse_args(argv)
    t0 = time.time()
    try:
        return args.fn(args)
    except (ValueError, RuntimeError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"\nstopped after {time.time() - t0:.0f} s", file=sys.stderr)
        return 130
    finally:
        from .runner import shutdown

        shutdown()


if __name__ == "__main__":
    sys.exit(main())
