"""Exercise the local API with real CSV uploads and a controllable render process."""

import csv
import io
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from motion import server


RAW = b"time_ms,x_step,x_dir,note\n0,0,1,a\n5,1,1,b\n6,0,1,c\n10,1,1,d\n12,0,1,e\n"


@pytest.fixture
def client():
    with TestClient(server.app) as browser:
        yield browser


def upload(client, data=RAW):
    response = client.post("/api/uploads", files={"file": ("test.csv", data, "text/csv")})
    assert response.status_code == 200, response.text
    return response.json()


def calculate(client, source, scale=100):
    config = {
        "mode": "raw", "axes": ["x"], "time": "time_ms", "unit": "ms",
        "channels": {"x": {"step": "x_step", "dir": "x_dir", "scale": scale}},
    }
    response = client.post(f"/api/analyze/{source['id']}", json=config)
    assert response.status_code == 200, response.text
    return response.json()


def test_independent_analyses_and_csv_roundtrip(client):
    source = upload(client)
    assert source["name"] == "test.csv"
    assert source["rows"][1] == ["5", "1", "1", "b"]
    assert source["inferred"]["unit"] == "ms"
    assert source["inferred"]["channels"]["x"] == {"step": "x_step", "dir": "x_dir"}
    first = calculate(client, source)
    second = calculate(client, source, scale=50)
    assert first["id"] != second["id"]
    assert first["time"] == [0, 0.005, 0.01, 0.012]
    assert first["position"]["x"] == [0, 0.01, 0.02, 0.02]
    assert first["velocity"]["x"] == [None, None, 2, None]
    assert second["position"]["x"][-1] == 0.04
    assert client.get(f"/api/sources/{source['id']}").content == RAW

    download = client.get(f"/api/analysis/{first['id']}/csv")
    assert download.status_code == 200
    assert "attachment" in download.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(download.text)))
    assert [row["note"] for row in rows] == list("abcde")
    assert float(rows[-1]["x_position_mm"]) == 0.02
    enriched = upload(client, download.content)
    reloaded = client.post(
        f"/api/analyze/{enriched['id']}",
        json={"mode": "motion", "axes": ["x"], "time": "time_s", "unit": "s"},
    )
    assert reloaded.status_code == 200, reloaded.text
    for field in ("time", "position", "velocity", "row_count", "duration"):
        assert reloaded.json()[field] == first[field]


def test_motion_csv_needs_no_raw_file(client):
    source = upload(client, b"time_s,x_position_mm,x_velocity_mm_s\n0,4,\n1,2,-2\n")
    data = client.post(f"/api/analyze/{source['id']}", json={"mode": "motion", "axes": ["x"]})
    assert data.status_code == 200
    assert data.json()["position"]["x"] == [4, 2]
    assert data.json()["velocity"]["x"] == [None, -2]


def test_errors_leave_the_uploaded_source_usable(client):
    empty = client.post("/api/uploads", files={"file": ("empty.csv", b"", "text/csv")})
    assert empty.status_code == 422
    source = upload(client)
    invalid = client.post(f"/api/analyze/{source['id']}", json={"axes": ["x"], "mode": "raw", "time": "time_ms"})
    assert invalid.status_code == 422
    assert "STEP" in invalid.json()["detail"]
    assert calculate(client, source)["row_count"] == 5
    assert client.get(f"/api/analysis/{uuid4()}/csv").status_code == 404
    assert client.get(f"/api/video/{uuid4()}").status_code == 404
    assert client.post("/api/examples/missing").status_code == 404


@pytest.mark.parametrize("cancel", [False, True])
def test_video_job_lifecycle(client, monkeypatch, cancel):
    result = calculate(client, upload(client))
    endpoint = f"/api/analysis/{result['id']}/render"
    assert client.post(endpoint, json={"speed": 0, "trail": 1}).status_code == 422
    progress_seen, resume = Event(), Event()
    process = MagicMock()
    process.returncode = 0
    process.terminate.side_effect = resume.set

    def fake_renderer(args, **kwargs):
        def progress():
            yield "PROGRESS 0.4\n"
            progress_seen.set()
            assert resume.wait(timeout=5)
            Path(args[5]).write_bytes(b"render stub")

        process.stdout = progress()
        return process

    monkeypatch.setattr(server.subprocess, "Popen", fake_renderer)
    response = client.post(endpoint, json={"speed": 1, "trail": 1})
    assert response.status_code == 200
    video = f"/api/video/{response.json()['id']}"
    try:
        assert progress_seen.wait(timeout=5)
        status = client.get(video).json()
        assert status["state"] == "running"
        assert status["progress"] == 0.4
        assert client.get(video + "/file").status_code == 409
        if cancel:
            assert client.delete(video).json()["state"] == "cancelled"
            process.terminate.assert_called_once()
    finally:
        resume.set()
    # A single worker processes renders in order, so this waits for final cleanup.
    server.app.state.workers.submit(lambda: None).result(timeout=5)
    if cancel:
        assert client.get(video).json()["state"] == "cancelled"
        assert client.get(video + "/file").status_code == 409
    else:
        assert client.get(video).json()["state"] == "ready"
        assert client.get(video + "/file").content == b"render stub"
