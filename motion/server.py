"""Local HTTP interface. Each upload, analysis and render gets an independent ID."""

import json
import logging
import mimetypes
from contextlib import asynccontextmanager
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
from typing import Literal
from uuid import UUID, uuid4

import plotly
from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .analysis import analyze, inspect_csv

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT.parent / "examples"
STATIC = ROOT / "static"
# ES modules require a JavaScript MIME type. Windows can register .js as
# text/plain when a local editor changes its file association.
mimetypes.add_type("text/javascript", ".js")
SAMPLES = {"line", "infinity", "helix", "sigrok_xy"}
log = logging.getLogger(__name__)


class RenderOptions(BaseModel):
    speed: float = Field(ge=0.01, le=100)
    trail: float = Field(gt=0, allow_inf_nan=False)
    metric: Literal["velocity", "acceleration", "jerk", "none"] = "velocity"
    quality: Literal["1080p", "720p"] = "1080p"


@asynccontextmanager
async def lifespan(app: FastAPI):
    with TemporaryDirectory(prefix="pto-") as folder, ThreadPoolExecutor(max_workers=1) as workers:
        app.state.folder = Path(folder)
        app.state.workers = workers
        app.state.renders = {}
        app.state.lock = Lock()
        yield
        with app.state.lock:
            for job in app.state.renders.values():
                job["cancelled"] = True
                if job.get("process"):
                    job["process"].terminate()
        workers.shutdown(wait=True, cancel_futures=True)


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/plotly.min.js")
def plotly_js():
    return FileResponse(Path(plotly.__file__).parent / "package_data" / "plotly.min.js",
                        media_type="text/javascript")


def source_info(source: Path, label: str):
    try:
        return {"id": source.stem, "name": label, **inspect_csv(source)}
    except (ValueError, UnicodeError) as error:
        raise HTTPException(422, str(error)) from error


def existing(identifier: UUID, suffix: str) -> Path:
    path = app.state.folder / f"{identifier}{suffix}"
    if not path.is_file():
        raise HTTPException(404, "Bu oturumdaki dosya bulunamadı. Lütfen kaydı tekrar açın.")
    return path


@app.post("/api/uploads")
def upload(file: UploadFile):
    path = app.state.folder / f"{uuid4()}.csv"
    try:
        with path.open("wb") as dest:
            shutil.copyfileobj(file.file, dest)
        return source_info(path, file.filename or "kayit.csv")
    except Exception:
        path.unlink(missing_ok=True)
        raise


@app.post("/api/examples/{name}")
def example(name: str):
    if name not in SAMPLES:
        raise HTTPException(404, "Örnek bulunamadı.")
    path = app.state.folder / f"{uuid4()}.csv"
    shutil.copyfile(EXAMPLES / f"{name}.csv", path)
    config = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    return {**source_info(path, f"{name}.csv"), "config": config}


@app.get("/api/sources/{identifier}")
def raw_csv(identifier: UUID):
    return FileResponse(existing(identifier, ".csv"), filename="step_dir.csv")


@app.post("/api/analyze/{identifier}")
def calculate(identifier: UUID, config: dict):
    source = existing(identifier, ".csv")
    analysis_id = uuid4()
    output = app.state.folder / f"{analysis_id}.motion.csv"
    result = app.state.folder / f"{analysis_id}.json"
    try:
        data = analyze(source, config, output)
        data["id"] = str(analysis_id)
        result.write_text(json.dumps(data, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    except (ValueError, TypeError, KeyError, OverflowError) as error:
        output.unlink(missing_ok=True)
        result.unlink(missing_ok=True)
        raise HTTPException(422, str(error)) from error
    return FileResponse(result, media_type="application/json")


@app.get("/api/analysis/{identifier}/csv")
def download_csv(identifier: UUID):
    return FileResponse(existing(identifier, ".motion.csv"), filename="hareket.csv")


def render_video(identifier: UUID, source: Path, options: RenderOptions):
    job = app.state.renders[identifier]
    size = ["1920", "1080", "60"] if options.quality == "1080p" else ["1280", "720", "30"]
    video = app.state.folder / f"{identifier}.mp4"
    args = [
        sys.executable, "-u", "-m", "motion.render", str(source), str(video),
        "--width", size[0], "--height", size[1], "--fps", size[2],
        "--speed", str(options.speed), "--trail", str(options.trail), "--metric", options.metric,
    ]
    try:
        with app.state.lock:
            if job["cancelled"]:
                return
            process = subprocess.Popen(args, cwd=ROOT.parent, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True,
                                       encoding="utf-8", errors="replace")
            job.update(process=process, state="running")
        with process:
            for line in process.stdout:
                if line.startswith("PROGRESS "):
                    job["progress"] = float(line.split()[1])
                else:
                    log.info("Manim %s", line.rstrip())
        if job["cancelled"]:
            return
        if process.returncode or not video.is_file() or video.stat().st_size == 0:
            raise RuntimeError("Video oluşturulamadı. Manim kurulumunu ve terminal çıktısını kontrol edin.")
        job.update(state="ready", progress=1.0)
    except Exception as error:
        log.exception("Video görevi tamamlanamadı")
        job.update(state="error", error=str(error))
    finally:
        with app.state.lock:
            job.pop("process", None)
            if job["cancelled"]:
                job["state"] = "cancelled"
                video.unlink(missing_ok=True)


def find_job(identifier: UUID):
    job = app.state.renders.get(identifier)
    if job is None:
        raise HTTPException(404, "Video görevi bulunamadı.")
    return job


@app.post("/api/analysis/{identifier}/render")
def start_video(identifier: UUID, options: RenderOptions):
    source = existing(identifier, ".json")
    job_id = uuid4()
    app.state.renders[job_id] = {"state": "queued", "progress": 0.0, "cancelled": False}
    app.state.workers.submit(render_video, job_id, source, options)
    return {"id": str(job_id)}


@app.get("/api/video/{identifier}")
def poll_video(identifier: UUID):
    job = find_job(identifier)
    return {key: job.get(key) for key in ("state", "progress", "error")}


@app.delete("/api/video/{identifier}")
def cancel_video(identifier: UUID):
    with app.state.lock:
        job = find_job(identifier)
        if job["state"] in {"queued", "running"}:
            job.update(cancelled=True, state="cancelled")
            if job.get("process"):
                job["process"].terminate()
    return {"state": job["state"]}


@app.get("/api/video/{identifier}/file")
def download_video(identifier: UUID):
    if find_job(identifier)["state"] != "ready":
        raise HTTPException(409, "Video henüz hazır değil.")
    return FileResponse(existing(identifier, ".mp4"), filename="hareket.mp4", media_type="video/mp4")
