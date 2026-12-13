"""Checks against a public Smoothieware capture and sigrok's decoder labels."""

import hashlib
import json
from pathlib import Path

import pytest

from motion.analysis import analyze
from scripts.prepare_reference import (
    FIXTURES,
    LABELS_SHA256,
    ROOT,
    SAMPLE_RATE,
    SNIPPET_SHA256,
    write_transitions,
)


def test_sigrok_x_interval_labels(tmp_path: Path):
    capture = (FIXTURES / "smoothieware_snippet.sr").read_bytes()
    assert hashlib.sha256(capture).hexdigest() == SNIPPET_SHA256
    source = tmp_path / "snippet.csv"
    write_transitions(capture, source)
    config = {
        "axes": ["x"],
        "mode": "raw",
        "time": "sample",
        "unit": "sample",
        "sample_rate": SAMPLE_RATE,
        "channels": {
            "x": {
                "step": "x_step",
                "dir": "x_dir",
                "edge": "rising",
                "positive": 1,
                "scale": 100,
                "initial": 0,
            }
        },
    }
    data = analyze(source, config, tmp_path / "x.csv")
    samples = [round(t * SAMPLE_RATE) for t in data["time"]]
    position = data["position"]["x"]
    velocity = data["velocity"]["x"]
    assert samples[:3] == [0, 150, 1596]
    assert samples[-2:] == [1_048_192, 1_048_575]
    assert len(samples) == 739 + 2  # Two capture boundaries.
    assert data["summary"]["x"]["net"] == -739
    assert position[-1] == pytest.approx(-7.39)
    assert velocity[1] is None

    # sigrok annotates [a,b] with the position at a and the unsigned speed
    # between a and b. The app reports the signed interval speed at b.
    labels = hashlib.sha256()
    for i in range(2, len(samples) - 1):
        a, b = samples[i - 1], samples[i]
        assert position[i - 1] == pytest.approx(-(i - 1) / 100)
        assert velocity[i] == pytest.approx(-SAMPLE_RATE / (100 * (b - a)))
        speed = f"{abs(velocity[i]):.2f}"
        previous = f"{position[i - 1]:.2f}"
        labels.update(f'{a}-{b} stepper_motor: speed: "{speed} mm/s" "{speed}"\n'.encode())
        labels.update(f'{a}-{b} stepper_motor: position: "{previous} mm" "{previous}"\n'.encode())
    assert labels.hexdigest() == LABELS_SHA256


def test_full_smoothieware_xy_waypoints(tmp_path: Path):
    source = ROOT / "examples" / "sigrok_xy.csv"
    config = json.loads(source.with_suffix(".json").read_text(encoding="utf-8"))
    data = analyze(source, config, tmp_path / "xy.csv")
    assert data["row_count"] == 128_006
    assert data["duration"] == pytest.approx(99_999_999 / SAMPLE_RATE, abs=1e-12)
    for axis in ("x", "y"):
        counts = data["summary"][axis]
        assert (counts["positive"], counts["negative"], counts["net"]) == (16_000, 16_000, 0)

    # 64,000 distinct step instants and both ends of the capture.
    samples = [round(t * SAMPLE_RATE) for t in data["time"]]
    assert len(samples) == len(set(samples)) == 64_002
    assert samples[:3] == [0, 15_235_195, 15_235_207]
    assert samples[-2:] == [80_709_452, 99_999_999]
    for sample, xy in [
        (0, (0, 0)),
        (15_235_195, (0.0125, 0)),
        (15_235_207, (0.0125, 0.0125)),
        (38_587_188, (200, 200)),
        (46_085_032, (190, 0)),
        (80_709_452, (0, 0)),
        (99_999_999, (0, 0)),
    ]:
        index = samples.index(sample)
        actual = (data["position"]["x"][index], data["position"]["y"][index])
        assert actual == pytest.approx(xy)
