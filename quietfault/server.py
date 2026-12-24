"""Local web server for the dashboard. Listens on this computer only and needs
no internet connection."""

from __future__ import annotations

import itertools
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import DISCLAIMER, __version__
from .analysis import (DEFAULT_BUDGET, analyse, fault_map, list_results, load_result, make_runner, save_result,
                       try_fault)
from .build import avr_missing
from .devices import GUARD_TITLES, ROOT, Device, list_devices, load_device
from .faults import PARAM_TITLE, TYPE_TITLES, Fault, types_for
from .fixes import false_alarms
from .report import render_html

app = FastAPI(title="QuietFault", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])

DIST = ROOT / "web" / "dist"


@app.exception_handler(ValueError)
async def bad_value(_: Request, e: ValueError):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(RuntimeError)
async def broken(_: Request, e: RuntimeError):
    return JSONResponse({"detail": str(e)[:2000]}, status_code=500)


# ------------------------------------------------------------------ jobs


class Jobs:
    """Long work runs one after the other in the background."""

    def __init__(self):
        self.pool = ThreadPoolExecutor(1)
        self.items: dict[int, dict] = {}
        self.ids = itertools.count(1)
        self.lock = threading.Lock()

    def start(self, kind: str, work) -> int:
        with self.lock:
            n = next(self.ids)
            self.items[n] = {"id": n, "kind": kind, "state": "waiting", "stage": "waiting", "share": 0.0}

        def go():
            job = self.items[n]
            job["state"] = "running"
            try:
                job["result"] = work(lambda stage, share: job.update(stage=stage, share=round(share, 3)))
                job.update(state="done", share=1.0)
            except Exception as e:  # the browser must learn about every failure
                job.update(state="failed", error=str(e)[:2000] or type(e).__name__)

        self.pool.submit(go)
        return n


jobs = Jobs()


# --------------------------------------------------------------- devices


def _type_info(device: Device, sensor, ftype: str) -> dict:
    """Slider settings for one fault type, in units a person understands."""
    s, delay = sensor, float(device.raw["faults"]["max_delay_s"])
    lo, hi, step, scale, unit, default = {
        "stuck_last": (0, 0, 1, 1, "", 0),
        "stuck_value": (0, 1, 0.01, s.span, s.unit, 0.5),
        "offset": (-0.5, 0.5, 0.01, s.span, s.unit, -0.2),
        "drift": (-0.5, 0.5, 0.01, s.span, s.unit, -0.2),
        "scale": (-0.5, 0.5, 0.01, 100, "%", -0.2),
        "disconnected": (0, 1, 1, 1, "", 0),
        "spikes": (0, 1, 0.01, s.span, s.unit, 0.3),
        "delay": (0, delay, delay / 100, 1, "s", delay / 2),
        "stuck_digital": (0, 1, 1, 1, "", 1),
    }[ftype]
    choices = {"disconnected": ["minimum", "maximum"], "stuck_digital": list(s.labels)}.get(ftype)
    return {"type": ftype, "title": TYPE_TITLES[ftype], "param_title": PARAM_TITLE[ftype], "min": lo, "max": hi,
            "step": step, "scale": scale, "shift": s.lo if ftype == "stuck_value" else 0, "unit": unit,
            "default": default, "choices": choices}


def device_info(name: str) -> dict:
    d = load_device(name)
    f = d.raw["faults"]
    return {
        "name": name, "title": d.title, "summary": d.raw["summary"], "dt_s": d.dt, "grace_s": d.grace_s,
        "scenarios": [{"name": s.name, "title": s.title, "length_s": s.length_s} for s in d.scenarios.values()],
        "sensors": [{"name": s.name, "title": s.title, "kind": s.kind, "unit": s.unit, "lo": s.lo, "hi": s.hi,
                     "labels": list(s.labels), "types": [_type_info(d, s, t) for t in types_for(s)]}
                    for s in d.sensors],
        "actuators": d.raw["actuators"], "fw_states": d.fw_states,
        "hazards": [{"name": h.name, "title": h.title, "state": h.state_name, "above": h.above, "limit": h.limit,
                     "hold_s": h.hold_s, "main": h.state == d.main_state} for h in d.hazards],
        "main_state": d.raw["model"]["main_state"], "max_duration_s": d.max_duration_s,
        "duration_step_s": f["duration_step_s"], "start_step_s": f["start_step_s"],
        "guards": [{"name": g, "title": GUARD_TITLES[g], "limits": d.guard_params(g)} for g in d.guard_names],
        "shipped": d.shipped,
    }


@app.get("/api/info")
def info() -> dict:
    return {"version": __version__, "disclaimer": DISCLAIMER, "confirm_missing": avr_missing(),
            "default_runs": DEFAULT_BUDGET, "devices": [device_info(n) for n in list_devices()]}


# ---------------------------------------------------------------- search


class SearchBody(BaseModel):
    device: str
    scenario: str | None = None
    runs: int = Field(DEFAULT_BUDGET, ge=100, le=50_000)
    seed: int = Field(1, ge=0, le=2**31)


@app.post("/api/search")
def search(body: SearchBody) -> dict:
    device = load_device(body.device)
    if body.scenario is not None and body.scenario not in device.scenarios:
        raise ValueError(f"unknown scenario '{body.scenario}'")
    scenarios = [body.scenario] if body.scenario else None
    return {"job": jobs.start("search", lambda say: analyse(
        body.device, scenarios, budget=body.runs, seed=body.seed, progress=say)["id"])}


@app.get("/api/jobs/{n}")
def job(n: int) -> dict:
    if n not in jobs.items:
        raise HTTPException(404, "no such job")
    return jobs.items[n]


@app.get("/api/results")
def results() -> list[dict]:
    return list_results()


@app.get("/api/results/{rid}")
def result(rid: str) -> dict:
    return load_result(rid)[0]


@app.post("/api/results/{rid}/confirm")
def confirm(rid: str) -> dict:
    result, _ = load_result(rid)

    def work(say) -> str:
        from .confirm import confirm_result

        say("running AVR machine code in simavr", 0.1)
        result["confirm"] = confirm_result(load_device(result["device"]), result)
        save_result(result)
        return result["id"]

    return {"job": jobs.start("confirm", work)}


# ------------------------------------------------------------ try and fix


class FaultBody(BaseModel):
    type: str
    sensor: str
    start_s: float
    duration_s: float
    param: float = 0.0


class TryBody(BaseModel):
    device: str
    scenario: str
    faults: list[FaultBody] = Field(max_length=2)
    guards: dict[str, dict] | None = None
    seed: int = Field(1, ge=0, le=2**31)


def _guards(device: Device, guards: dict[str, dict] | None) -> dict[str, dict]:
    """Limits from the browser: only known names, only plain numbers."""
    if guards is None:
        return device.shipped
    for name, params in guards.items():
        known = device.guard_params(name)
        for k, v in params.items():
            if k not in known or isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"'{k}' is not a limit of the {name} guard")
    return guards


@app.post("/api/try")
def try_it(body: TryBody) -> dict:
    device = load_device(body.device)
    faults = [Fault.from_dict(f.model_dump()) for f in body.faults]
    return try_fault(body.device, body.scenario, faults, _guards(device, body.guards), body.seed)


class MapBody(BaseModel):
    device: str
    scenario: str
    sensor: str
    type: str
    start_s: float = Field(ge=0)
    guards: dict[str, dict] | None = None
    seed: int = Field(1, ge=0, le=2**31)


@app.post("/api/map")
def make_map(body: MapBody) -> dict:
    device = load_device(body.device)
    if body.scenario not in device.scenarios:
        raise ValueError(f"unknown scenario '{body.scenario}'")
    return fault_map(device, _guards(device, body.guards), body.scenario, body.sensor, body.type, body.start_s,
                     body.seed)


class GuardBody(BaseModel):
    device: str
    guards: dict[str, dict]


@app.post("/api/false-alarms")
def alarms(body: GuardBody) -> dict[str, Any]:
    device = load_device(body.device)
    return false_alarms(make_runner(device, _guards(device, body.guards)), 40)


# ---------------------------------------------------------------- report


@app.get("/api/report/{rid}.json")
def report_json(rid: str) -> JSONResponse:
    result, _ = load_result(rid)
    return JSONResponse(result, headers={"Content-Disposition": f'attachment; filename="{result["id"]}.json"'})


@app.get("/api/report/{rid}.html")
def report_html(rid: str, download: bool = False) -> HTMLResponse:
    result, _ = load_result(rid)
    head = {"Content-Disposition": f'attachment; filename="{result["id"]}.html"'} if download else {}
    return HTMLResponse(render_html(result), headers=head)


@app.api_route("/api/{rest:path}", methods=["GET", "POST"])
def unknown(rest: str):
    raise HTTPException(404, "no such address")


if (DIST / "index.html").exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
else:
    @app.get("/")
    def not_built() -> HTMLResponse:
        return HTMLResponse("<h1>QuietFault</h1><p>The dashboard is not built yet. Run: <code>make web</code></p>")

