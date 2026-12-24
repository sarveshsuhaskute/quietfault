"""Self-contained HTML report: no scripts, no external files, prints well."""

from __future__ import annotations

from html import escape as esc

from .devices import load_device

TRUE_COLOR, READ_COLOR = "#257de0", "#f47230"
MARK = {"fault_start": "Fault starts", "fault_end": "Fault ends", "wrong_decision": "Wrong decision",
        "hazard": "Hazard", "warning": "Warning"}
LETTER = {"safe": "", "loud": "L", "silent": "S"}

CSS = """
body{font:15px/1.5 -apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:#191919;margin:0;background:#fff}
main{max-width:960px;margin:0 auto;padding:32px 20px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:34px 0 8px}h3{font-size:16px;margin:24px 0 6px}
.note{color:#555}.box{border:1px solid #ddd;border-radius:8px;padding:12px 16px;margin:12px 0}
.warn{background:#fff7e5;border-color:#e5c56e}
table{border-collapse:collapse;width:100%;margin:8px 0;font-size:14px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #e5e5e5;vertical-align:top}th{color:#555;font-weight:600}
svg{max-width:100%;height:auto;display:block}svg text{font:12px -apple-system,"Segoe UI",Roboto,sans-serif;fill:#444}
.chain{font-weight:600}.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media(max-width:700px){.two{display:block}}
"""


def _ticks(lo: float, hi: float, n: int = 5) -> list[float]:
    raw = (hi - lo) / n or 1
    mag = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 0.1
    step = min((m * mag for m in (0.1, 0.2, 0.5, 1, 2, 5, 10) if m * mag * n >= (hi - lo)), default=raw)
    k = int(lo // step) + (0 if lo % step == 0 else 1)
    out = []
    while k * step <= hi + 1e-9:
        out.append(round(k * step, 6))
        k += 1
    return out


def timeline_svg(info: dict, device) -> str:
    s = device.sensors[0]
    ser = info["series"]
    t, true, read = ser["t"], ser["sensors"][s.name]["true"], ser["sensors"][s.name]["reading"]
    W, H, L, R, T, B = 900, 330, 52, 14, 58, 62
    lo, hi = min(true + read), max(true + read)
    pad = (hi - lo) * 0.06 or 1
    lo, hi = lo - pad, hi + pad
    X = lambda v: L + (v - t[0]) / (t[-1] - t[0]) * (W - L - R)  # noqa: E731
    Y = lambda v: T + (hi - v) / (hi - lo) * (H - T - B)  # noqa: E731
    path = lambda ys: "M" + "L".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(t, ys))  # noqa: E731
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="True value and sensor reading over time">']
    for v in _ticks(lo, hi):
        out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="#e8e8e8"/>'
                   f'<text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end">{v:g}</text>')
    for v in _ticks(t[0], t[-1], 8):
        out.append(f'<text x="{X(v):.1f}" y="{H - B + 34}" text-anchor="middle">{v:g} s</text>')
    for h in device.hazards:
        if h.state == device.main_state and lo < h.limit < hi:
            out.append(f'<line x1="{L}" x2="{W - R}" y1="{Y(h.limit):.1f}" y2="{Y(h.limit):.1f}" stroke="#666" '
                       f'stroke-width="1.5" stroke-dasharray="6 4"/><text x="{L + 4}" y="{Y(h.limit) - 4:.1f}">'
                       f'danger limit {h.limit:g}</text>')
    marks = sorted(info["markers"], key=lambda m: m["t"])
    for n, m in enumerate(marks):
        x = X(min(m["t"], t[-1]))
        y = 12 + 12 * (n % 4)
        anchor = "end" if x > W * 0.6 else "start"
        dx = -4 if anchor == "end" else 4
        out.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{y}" y2="{H - B}" stroke="#999"/>'
                   f'<text x="{x + dx:.1f}" y="{y + 4}" text-anchor="{anchor}">{esc(MARK[m["kind"]])} '
                   f'{m["t"]:.0f} s</text>')
    out.append(f'<path d="{path(read)}" fill="none" stroke="{READ_COLOR}" stroke-width="1.6"/>')
    out.append(f'<path d="{path(true)}" fill="none" stroke="{TRUE_COLOR}" stroke-width="2"/>')
    act = ser["actuators"][device.actuators[0]]
    for a, b, on in zip(t, t[1:], act):
        if on:
            out.append(f'<rect x="{X(a):.1f}" y="{H - B + 8}" width="{X(b) - X(a) + 0.3:.1f}" height="8" fill="#555"/>')
    y = H - 10
    out.append(f'<text x="{L - 6}" y="{H - B + 16}" text-anchor="end">{esc(device.actuators[0])}</text>'
               f'<line x1="{L}" x2="{L + 22}" y1="{y - 4}" y2="{y - 4}" stroke="{TRUE_COLOR}" stroke-width="2"/>'
               f'<text x="{L + 28}" y="{y}">true value [{esc(s.unit)}]</text>'
               f'<line x1="{L + 170}" x2="{L + 192}" y1="{y - 4}" y2="{y - 4}" stroke="{READ_COLOR}" stroke-width="2"/>'
               f'<text x="{L + 198}" y="{y}">what the firmware reads</text></svg>')
    return "".join(out)


def map_svg(m: dict) -> str:
    cells, nd = m["cells"], len(m["durations"])
    L, T, cw = 84, 8, 15
    ch = max(9, min(26, 240 // len(cells)))
    W, H = L + nd * cw + 10, T + len(cells) * ch + 62
    fill = {"safe": "#e9eef4", "loud": "#fbb315", "silent": "#b3261e"}
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Fault map">'
           '<defs><pattern id="hl" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
           '<rect width="5" height="5" fill="#fbb315"/><rect width="1.5" height="5" fill="#8a5a00"/></pattern></defs>']
    n = len(cells)
    for i, row in enumerate(cells):
        y = T + (n - 1 - i) * ch
        if n <= 12 or i % max(1, n // 8) == 0:
            lab = m["row_labels"][i]
            text = f"{lab:g} {m['row_unit']}" if isinstance(lab, (int, float)) else str(lab)
            out.append(f'<text x="{L - 6}" y="{y + ch / 2 + 4:.1f}" text-anchor="end">{esc(text)}</text>')
        for j, c in enumerate(row):
            f = "url(#hl)" if c["v"] == "loud" else fill[c["v"]]
            out.append(f'<rect x="{L + j * cw}" y="{y}" width="{cw - 1}" height="{ch - 1}" fill="{f}"/>')
            if c["v"] == "silent":
                cx, cy = L + j * cw + (cw - 1) / 2, y + (ch - 1) / 2
                out.append(f'<circle cx="{cx}" cy="{cy}" r="2" fill="#fff"/>')
    for j in range(0, nd, max(1, nd // 6)):
        out.append(f'<text x="{L + j * cw + cw / 2}" y="{T + n * ch + 15}" text-anchor="middle">'
                   f'{m["durations"][j]:g}</text>')
    y = T + n * ch
    out.append(f'<text x="{L + nd * cw / 2}" y="{y + 31}" text-anchor="middle">fault duration [s]</text>')
    x = L
    for v, name in (("safe", "Safe"), ("loud", "Loud (striped)"), ("silent", "Silent (dot)")):
        f = "url(#hl)" if v == "loud" else fill[v]
        out.append(f'<rect x="{x}" y="{y + 42}" width="14" height="14" fill="{f}"/>'
                   + (f'<circle cx="{x + 7}" cy="{y + 49}" r="2" fill="#fff"/>' if v == "silent" else "")
                   + f'<text x="{x + 19}" y="{y + 53}">{name}</text>')
        x += 44 + 7 * len(name)
    return "".join(out) + "</svg>"


def _table(head: list[str], rows: list[list[str]]) -> str:
    return ("<table><thead><tr>" + "".join(f"<th>{esc(h)}</th>" for h in head) + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{esc(str(c))}</td>" for c in r) + "</tr>" for r in rows)
            + "</tbody></table>")


def render_html(r: dict) -> str:
    device = load_device(r["device"])
    s = r["search"]
    c = s["counts"]
    h = [f"<h1>QuietFault report: {esc(r['device_title'])}</h1>",
         f"<p class='note'>Result {esc(r['id'])}, created {esc(r['created'])}. Seed {r['seed']}. "
         f"Protection in this firmware: {esc(r['guards_label'])}.</p>",
         f"<div class='box warn'>{esc(r['disclaimer'])}</div>"]
    for b in s["bugs"]:
        h.append(f"<div class='box warn'><b>Firmware bug:</b> scenario {esc(b['scenario'])} is dangerous without any "
                 f"fault ({esc(b['hazard'])} at {b['hazard_s']:.0f} s). It was left out of the fault search.</div>")
    h.append("<h2>Summary</h2>")
    if s["best"]:
        e = r["findings"][0]["explain"]
        h.append(f"<div class='box'><p>Silent failure, {esc(s['wording'])}:</p>"
                 f"<p class='chain'>{esc(' → '.join(e['chain']))}</p>"
                 f"<p>{esc(r['findings'][0]['guards']['text'] if 'guards' in r['findings'][0] else '')}</p></div>")
    else:
        h.append("<p>No silent failure was found.</p>")
    h.append(f"<p>{s['runs']} simulation runs on a grid of {s['grid_size']:,} faults: {c['safe']} safe, "
             f"{c['loud']} loud, {c['silent']} silent. {esc(r['severity_rule'])}.</p>")

    for n, f in enumerate(r["findings"], 1):
        e = f["explain"]
        h.append(f"<h2>{n}. {esc(f['text'][0])}</h2><p>Scenario: {esc(f['scenario_title'])}. Severity "
                 f"{f['severity']:.3f} (magnitude {f['magnitude'] * 100:.1f} % of span, duration {f['duration_s']:g} s). "
                 f"Silent with {f['reproduction']['silent']} of {f['reproduction']['seeds']} noise seeds.</p>")
        h.append(timeline_svg(e, device))
        wd = e["wrong_decision"]
        if wd:
            h.append(f"<p><b>Wrong decision at {wd['t']:.1f} s:</b> the firmware {esc(wd['text'])}. It read "
                     f"{wd['reading']:.1f} {esc(device.sensors[0].unit)}, the true value was {wd['true_value']:.1f}. "
                     f"Firmware state: {esc(wd['fw_state'])}.</p>")
        h.append(f"<p><b>Hazard at {e['hazard']['t']:.1f} s:</b> {esc(e['hazard']['title'])}.</p>")
        h.append("<h3>Why no check fired</h3>" + _table(
            ["Check", "In this firmware", "Measured in this run", "Limit"],
            [[k["title"], "yes" if k["present"] else "no", k["measured"], k["limit"]] for k in e["checks"]]))
        if "guards" in f:
            g = f["guards"]
            single = [x for x in g["rows"] if len(x["guards"]) == 1]
            pairs = [x for x in g["rows"] if len(x["guards"]) == 2 and x["works"]]
            h.append(f"<h3>Safety checks tested</h3><p><b>{esc(g['text'])}</b></p>" + _table(
                ["Check", "Result", "Runs no longer silent", "False alarms"],
                [[x["title"], "works" if x["works"] else "does not help enough", f"{x['fixed']} of {x['tested']}",
                  f"{x['false_alarms']['alarms']} of {x['false_alarms']['runs']}"] for x in single]))
            h.append(f"<p class='note'>{len(pairs)} of {len(g['rows']) - len(single)} pairs of checks also work.</p>")

    fix = r.get("fix")
    if fix and fix.get("guards"):
        h.append(f"<h2>Search repeated with: {esc(fix['title'])}</h2><p>{esc(fix['change']['text'])}</p>")
        b = fix["search"]["best"]
        if b:
            h.append(f"<p>Smallest silent fault now: {esc(b['text'][0])}, scenario {esc(b['scenario_title'])}.</p>")
        fa = fix["false_alarms"]
        h.append(f"<p>False alarms with the check on: {fa['alarms']} of {fa['runs']} healthy runs.</p>")
    if r.get("map"):
        h.append(f"<h2>Fault map</h2><p>{esc(r['map']['row_title'])} (up) against duration (right).</p><div class='two'>"
                 f"<div><h3>Before</h3>{map_svg(r['map'])}</div>"
                 + (f"<div><h3>After</h3>{map_svg(fix['map'])}</div>" if fix and fix.get("map") else "") + "</div>")
    if s["tradeoff"]:
        h.append("<h2>Trade-off between magnitude and duration</h2><p>No other silent fault found was both weaker and "
                 "shorter than these.</p>" + _table(
                     ["Duration", "Magnitude", "Severity", "Fault"],
                     [[f"{p['duration_s']:g} s", f"{p['magnitude'] * 100:.1f} % of span", f"{p['severity']:.3f}",
                       p["text"]] for p in s["tradeoff"]]))
    h.append("<h2>Confirmation on AVR machine code</h2>")
    conf = r.get("confirm")
    if not conf:
        h.append("<p>Not done yet for this result.</p>")
    elif not conf["done"]:
        h.append(f"<p>Not done: {esc(conf['reason'])}</p>")
    else:
        h.append(f"<p>Both backends agree on {conf['agreed']} of {conf['total']} runs.</p>")
        rows = []
        for part in ("original", "fixed"):
            for i in (conf.get(part) or {}).get("items", []):
                rows.append([part, i["scenario"], i["faults"][0]["type"] if i["faults"] else "healthy",
                             f"{i['native']['verdict']}, {i['native']['hazard_s']:.1f} s",
                             f"{i['avr']['verdict']}, {i['avr']['hazard_s']:.1f} s",
                             ("yes" if i["agree"] else "NO") + ". " + i["note"]])
        h.append(_table(["Firmware", "Scenario", "Fault", "Native", "AVR", "Agree"], rows))
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>QuietFault {esc(r['id'])}</title>"
            f"<style>{CSS}</style></head><body><main>{''.join(h)}</main></body></html>")
