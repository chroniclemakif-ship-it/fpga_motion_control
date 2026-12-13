"""User-facing workflows against a real local server and headless Chromium."""

import io
import json
from pathlib import Path
import signal
import shutil
import subprocess
import sys

import av
import numpy as np
from PIL import Image
from playwright.sync_api import expect, sync_playwright
import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        executable = shutil.which("chromium") or p.chromium.executable_path
        if not Path(executable).is_file():
            pytest.skip("Chromium gerekli. python -m playwright install chromium")
        chromium = p.chromium.launch(executable_path=executable)
        with subprocess.Popen(
            [sys.executable, "-m", "motion", "--no-browser"], stdout=subprocess.PIPE,
            text=True, errors="replace", cwd=ROOT,
        ) as process:
            try:
                url = process.stdout.readline().split()[1]
                assert url.startswith("http://127.0.0.1:")
                yield chromium, url
            finally:
                chromium.close()
                if sys.platform == "win32":
                    process.terminate()
                else:
                    process.send_signal(signal.SIGINT)
                    assert process.wait(timeout=10) == 0


@pytest.fixture
def page(browser):
    chromium, url = browser
    page = chromium.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("request", lambda req: errors.append(req.url) if not req.url.startswith(url) else None)
    page.goto(url)
    expect(page.locator("#position-x")).to_be_visible(timeout=15000)
    expect(page.locator("#busy")).to_be_hidden()
    yield page
    page.close()
    assert not errors


def seek(page, fraction):
    page.locator("#seek").evaluate(
        "(e, value) => { e.value = value; e.dispatchEvent(new Event('input')); }", fraction,
    )


def example(page, name):
    group = "gercek" if name == "sigrok_xy" else "sentetik"
    source = ROOT / "Ornekler" / group / f"{name}.csv"
    data = json.loads(source.with_suffix(".json").read_text())
    page.set_input_files("#raw-file", source)
    expect(page.locator("#raw-name")).to_have_text(source.name)
    if data["sample_rate"]:
        page.fill("#rate", str(data["sample_rate"]))
    page.click("#advanced summary")
    for axis, cfg in data["channels"].items():
        page.fill("#scale-" + axis, str(cfg["scale"]))
        page.select_option("#positive-" + axis, str(cfg["positive"]))
        page.fill("#initial-" + axis, str(cfg["initial"]))
    page.click("#advanced summary")
    page.click("#calculate")
    expect(page.locator("#output-name")).to_have_text(f"{name}_motion.csv", timeout=20000)
    expect(page.locator("#busy")).to_be_hidden()
    page.click("#send")


def test_raw_csv_to_download_and_reload(page, tmp_path):
    page.set_input_files("#raw-file", ROOT / "examples/line.csv")
    expect(page.locator("#raw-name")).to_have_text("line.csv")
    expect(page.locator("#send")).to_be_disabled()
    expect(page.locator("#step-x")).to_have_value("x_step")
    expect(page.locator("#step-y")).to_have_count(0)
    page.click("#preview")
    expect(page.locator("table tr")).to_have_count(7)
    page.click("#close")
    page.fill("#scale-x", "50")
    page.click("#calculate")
    expect(page.locator("#output-name")).to_have_text("line_motion.csv")
    page.click("#send")
    for ratio, location in [(0, 0), (.25, 12), (.5, 24), (1, 0)]:
        seek(page, ratio)
        expect(page.locator("#position-x")).to_have_text(f"{location},000")
    with page.expect_download() as download:
        page.click("#csv")
    output = tmp_path / "import.csv"
    download.value.save_as(output)
    assert output.read_bytes() == (ROOT / "examples/line_motion.csv").read_bytes()
    page.select_option("#axis-count", "3")
    expect(page.locator("#raw-name")).to_have_text("line.csv")
    expect(page.locator("#scale-x")).to_have_value("50")
    expect(page.locator("#csv")).to_be_disabled()
    page.set_input_files("#motion-file", output)
    expect(page.locator("#output-name")).to_have_text("import.csv")
    page.click("#send")
    seek(page, .5)
    expect(page.locator("#position-x")).to_have_text("24,000")
    expect(page.locator("#position-y")).to_have_count(0)


def test_playback_helix_and_metric_switch(page):
    seek(page, .25)
    expect(page.locator("#position-x")).to_have_text("32,000")
    expect(page.locator("#position-y")).to_have_text("0,000")
    page.click("#reset")
    expect(page.locator("#elapsed")).to_have_text("0,000 s")
    page.select_option("#speed", "2")
    page.click("#play")
    page.wait_for_function("Number(document.querySelector('#seek').value) > .02")
    page.click("#play")
    expect(page.locator("#play")).to_have_attribute("aria-label", "Oynat")
    example(page, "helix")
    seek(page, 1)
    expect(page.locator("#position-x")).to_have_text("12,000")
    expect(page.locator("#position-y")).to_have_text("0,000")
    expect(page.locator("#position-z")).to_have_text("32,000")
    for metric, unit in [("acceleration", "mm/s²"), ("jerk", "mm/s³")]:
        page.click(f'[data-metric="{metric}"]')
        expect(page.locator("#unit-label")).to_have_text(unit)
        expect(page.locator("#legend span")).to_have_count(3)
    page.click("#settings")
    page.fill("#trail", "1.25")
    page.click("#trail-form button")
    page.click("#maximize")
    expect(page.locator(".expanded")).to_be_visible()
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator("#scene")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def test_sigrok_capture(page):
    example(page, "sigrok_xy")
    expect(page.locator("#rate")).to_have_value("12000000")
    expect(page.locator("#positive-x")).to_have_value("0")
    seek(page, 3.216 / (99_999_999 / 12_000_000))
    for axis in "xy":
        expect(page.locator(f"#position-{axis}")).to_have_text("200,000")
    page.click("#statistics")
    expect(page.locator("table tr").nth(1)).to_contain_text("16.000")
    page.click("#close")
    # The capture starts and ends at rest. A clip measured from the trace
    # bounding box instead of the timeline would stop well before the cursor.
    seek(page, .781)
    plot = page.locator("#plot")
    cursor = page.locator("#cursor").bounding_box()["x"] - plot.bounding_box()["x"]
    pixels = np.asarray(Image.open(io.BytesIO(plot.screenshot()))).astype(int)
    red, green, blue = pixels[:, :, :3].transpose(2, 0, 1)
    _, trace_x = np.where((green - red > 70) & (blue - red > 60) & (abs(blue - green) < 22))
    assert max(trace_x) == pytest.approx(cursor, abs=4)
    seek(page, 1)
    for axis in "xy":
        expect(page.locator(f"#position-{axis}")).to_have_text("0,000")


def test_sparse_history_and_error_recovery(page):
    page.set_input_files("#raw-file", {
        "name": "bad.csv", "mimeType": "text/csv", "buffer": b"time_s,step,dir\n0,0,0\n1,1,1\n",
    })
    expect(page.locator("#raw-name")).to_have_text("bad.csv")
    page.fill("#scale-x", "100")
    page.click("#calculate")
    expect(page.locator("#notice")).to_contain_text("Yön belirsiz")
    expect(page.locator("#send")).to_be_disabled()
    page.set_input_files("#motion-file", {
        "name": "short.csv", "mimeType": "text/csv",
        "buffer": b"time_s,x_position_mm,x_velocity_mm_s\n0,0,0\n.00001,1,1\n.00002,2,100\n",
    })
    expect(page.locator("#output-name")).to_have_text("short.csv")
    page.click("#send")
    expect(page.locator("#end")).to_have_text("20,000 µs")
    clip = page.locator("#history-x rect")
    expect(clip).to_have_count(1)
    seek(page, .5)
    halfway = float(clip.get_attribute("width"))
    assert halfway > 0
    seek(page, .75)
    assert float(clip.get_attribute("width")) == halfway
    expect(page.locator("#position-x")).to_have_text("1,000")
    box = page.locator("#plot").bounding_box()
    page.mouse.move(box["x"] + box["width"] * .6, box["y"] + 50)
    expect(page.locator("#graph-values")).to_contain_text("1,000 mm/s")
    page.mouse.move(box["x"] + box["width"] * .9, box["y"] + 50)
    expect(page.locator("#graph-values")).to_be_hidden()
    seek(page, 1)
    assert float(clip.get_attribute("width")) == pytest.approx(2 * halfway)
    expect(page.locator("#position-x")).to_have_text("2,000")


def test_download_real_manim_video(page, tmp_path):
    page.select_option("#speed", "8")
    page.click("#render")
    page.select_option("#quality", "720p")
    page.click("#start-video")
    expect(page.locator("#percent")).to_be_visible()
    expect(page.locator("#video-download")).to_be_visible(timeout=120000)
    with page.expect_download() as download:
        page.click("#video-download")
    target = tmp_path / "browser.mp4"
    download.value.save_as(target)
    with av.open(str(target)) as video:
        track = video.streams.video[0]
        assert (track.codec_context.width, track.codec_context.height, track.average_rate) == (1280, 720, 30)
        assert track.codec_context.name == "h264"
        assert sum(1 for _ in video.decode(video=0)) == 31
