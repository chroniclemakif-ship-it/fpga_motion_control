"""Verify projection, sparse observations and the actual timed Manim export."""

import json
from pathlib import Path
import subprocess
import sys

import av
import numpy as np
import pytest

from motion.render import MotionTrace, View, axis_bounds, metric_segments, project, trail_ranges


def save_trace(folder, **updates):
    data = {
        "axes": ["x"],
        "time": [0, 0.15, 0.4],
        "position": {"x": [0, 1, 2]},
        "velocity": {"x": [None, None, 4]},
        "duration": 0.4,
    }
    data.update(updates)
    path = folder / "trace.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_last_known_position_at_each_timestamp(tmp_path):
    trace = MotionTrace.read(save_trace(tmp_path))
    times = [0, 0.1499, 0.15, 0.3999, 0.4]
    assert [trace.index_at(t) for t in times] == [0, 0, 1, 1, 2]
    assert np.isnan(trace.metrics["velocity"][1, 0])


@pytest.mark.parametrize("invalid", [
    {"time": [0, 0, 0.4]},
    {"time": [0, 0.15, 0.14]},
    {"time": [0, 0.15, 0.5]},
    {"position": {"x": [0, None, 2]}},
    {"velocity": {"x": [None, None]}},
    {"axes": ["z"]},
])
def test_invalid_trace_rejected(tmp_path, invalid):
    with pytest.raises(ValueError):
        MotionTrace.read(save_trace(tmp_path, **invalid))


def test_metric_ignores_other_axes_without_showing_future_values():
    observations = np.array([np.nan, 2, 3, np.nan, 4, 5])
    pairs, singles = metric_segments(np.arange(6), observations, stop=5)
    assert pairs.tolist() == [[1, 2], [2, 4]]
    assert singles.tolist() == []
    pairs, singles = metric_segments(np.array([0, 1, 2, 3, 51, 52]), observations, stop=5)
    assert pairs.tolist() == [[1, 2]]
    assert singles.tolist() == [4]


def test_fading_trail_excludes_future_and_expired_steps():
    time = np.array([0, 0.05, 0.5, 0.51, 0.75, 1.25])
    intervals = trail_ranges(time, elapsed=0.75, trail=0.5, bands=2)
    assert intervals == [(2, 3), (3, 5)]
    assert trail_ranges(time, elapsed=0.0, trail=0.5, bands=2) == [(1, 1), (1, 1)]


@pytest.mark.parametrize("n", [1, 2, 3])
def test_plot_scale_and_stationary_position(n):
    assert np.allclose(np.linalg.norm(project(np.eye(n)), axis=1), 1)
    positions = np.ones((3, n))
    view = View(left=-3, right=3, bottom=-1.5, top=1.5)
    assert np.allclose(view.project(positions, *axis_bounds(positions)), 0)


def test_manim_mp4_follows_measured_positions_at_double_speed(tmp_path):
    source = save_trace(tmp_path)
    target = tmp_path / "video.mp4"
    result = subprocess.run(
        [sys.executable, "-m", "motion.render", str(source), str(target),
         "--width", "640", "--height", "360", "--fps", "20", "--speed", "2",
         "--metric", "none", "--trail", "0.25"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stderr
    assert "PROGRESS 1.00" in result.stdout
    content = target.read_bytes()
    assert 0 < content.index(b"moov") < content.index(b"mdat")
    with av.open(str(target)) as movie:
        track = movie.streams.video[0]
        codec = track.codec_context
        assert (codec.width, codec.height, track.average_rate) == (640, 360, 20)
        assert codec.name == "h264"
        markers = []
        for i, frame in enumerate(movie.decode(video=0)):
            assert frame.pts * frame.time_base * 20 == i
            # Identify the bright white head within the chart. Ignore the header.
            chart = frame.to_ndarray(format="rgb24")[165:220]
            _, x = np.where(chart.min(axis=2) > 205)
            assert len(x) > 0
            markers.append(np.mean(x))
    # Recording timestamps 0, 0.1, 0.2, 0.3, 0.4. The first pulse occurs at 0.15.
    assert len(markers) == 5
    assert markers[0] == pytest.approx(markers[1], abs=1)
    assert markers[0] < markers[2] < markers[4]
    assert markers[2] == pytest.approx(markers[3], abs=1)
    assert markers[2] == pytest.approx((markers[0] + markers[4]) / 2, abs=1)
