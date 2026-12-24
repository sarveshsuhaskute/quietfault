"""The web API that the dashboard uses."""

import time

import pytest
from fastapi.testclient import TestClient

from quietfault.server import app

client = TestClient(app)


def wait(job):
    for _ in range(600):
        j = client.get(f"/api/jobs/{job}").json()
        if j["state"] in ("done", "failed"):
            return j
        time.sleep(0.1)
    raise AssertionError("job did not finish")


@pytest.fixture(scope="module")
def rid():
    j = wait(client.post("/api/search", json={"device": "tank", "scenario": "normal", "runs": 500}).json()["job"])
    assert j["state"] == "done", j
    return j["result"]


def test_info():
    r = client.get("/api/info").json()
    assert "not a certified medical" in r["disclaimer"]
    assert {d["name"] for d in r["devices"]} >= {"tank", "incubator", "fridge", "irrigation"}


def test_search_and_reports(rid):
    r = client.get(f"/api/results/{rid}").json()
    assert r["findings"] and r["map"]
    page = client.get(f"/api/report/{rid}.html")
    assert page.status_code == 200 and "<svg" in page.text and "http" not in page.text.replace("https://", "x")
    assert "<script" not in page.text and "not a certified" in page.text
    assert client.get(f"/api/report/{rid}.json").json()["id"] == rid
    assert any(x["id"] == rid for x in client.get("/api/results").json())


def test_try_a_fault():
    body = {"device": "tank", "scenario": "normal",
            "faults": [{"type": "stuck_last", "sensor": "level", "start_s": 100, "duration_s": 60}]}
    r = client.post("/api/try", json=body).json()
    assert r["verdict"] == "silent" and r["counts_as_silent"] and r["wrong_decision"]
    r = client.post("/api/try", json={**body, "guards": {"stuck": {}}}).json()
    assert r["verdict"] != "silent"
    r = client.post("/api/try", json={**body, "faults": []}).json()
    assert r["verdict"] == "safe"


def test_map_and_false_alarms():
    r = client.post("/api/map", json={"device": "tank", "scenario": "normal", "sensor": "level", "type": "offset",
                                      "start_s": 90}).json()
    assert len(r["cells"]) == len(r["rows"]) and len(r["cells"][0]) == len(r["durations"])
    assert {c["v"] for row in r["cells"] for c in row} >= {"safe", "silent"}
    assert client.post("/api/false-alarms", json={"device": "tank", "guards": {"rate": {}}}).json()["alarms"] == 0


@pytest.mark.parametrize("path,body", [
    ("/api/search", {"device": "nope"}),
    ("/api/search", {"device": "tank", "scenario": "nope"}),
    ("/api/search", {"device": "../../etc", "runs": 200}),
    ("/api/try", {"device": "tank", "scenario": "normal", "faults": [
        {"type": "stuck_digital", "sensor": "level", "start_s": 0, "duration_s": 5}]}),
    ("/api/try", {"device": "tank", "scenario": "normal", "faults": [], "guards": {"max_on": {"limit_s": "1;x"}}}),
    ("/api/try", {"device": "tank", "scenario": "normal", "faults": [], "guards": {"cross": {"defines": {"X": 1}}}}),
    ("/api/map", {"device": "tank", "scenario": "normal", "sensor": "level", "type": "nope", "start_s": 0}),
])
def test_bad_input_is_refused(path, body):
    assert client.post(path, json=body).status_code in (400, 422)


def test_unknown_results_and_hosts():
    assert client.get("/api/results/tank-000000").status_code == 400
    assert client.get("/api/results/..%2F..%2Fsecret").status_code in (400, 404)
    assert client.get("/api/info", headers={"host": "evil.example"}).status_code == 400
