"""Compare the decoder with ideal paths and inverse-time pulse trains."""

import json
from bisect import bisect_right
from math import cbrt, cos, pi, sin, sqrt
from pathlib import Path

import pytest

from motion.analysis import analyze


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def example(name, tmp_path):
    config = json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))
    return analyze(EXAMPLES / f"{name}.csv", config, tmp_path / "result.csv")


def test_line_holds_and_returns(tmp_path):
    data = example("line", tmp_path)
    assert data["summary"]["x"] == {"positive": 1200, "negative": 1200, "net": 0}
    times = [0, .5, 2, 3.5, 4, 4.5, 6, 7.5, 8]
    indices = [bisect_right(data["time"], t) - 1 for t in times]
    assert [data["position"]["x"][i] for i in indices] == [0, 0, 12, 24, 24, 24, 12, 0, 0]
    assert indices[3] == indices[5]  # No pulses throughout the one-second hold.


@pytest.mark.parametrize(("name", "ideal", "scales", "end"), [
    ("infinity", lambda t: (32 * sin(pi * t / 4), 14 * sin(pi * t / 2)), (56, 64), (0, 0)),
    ("helix", lambda t: (12 * cos(pi * t / 2), 12 * sin(pi * t / 2), 4 * t), (40, 40, 40), (12, 0, 32)),
])
def test_path_within_half_a_step(name, ideal, scales, end, tmp_path):
    data = example(name, tmp_path)
    assert data["duration"] == 8
    assert tuple(data["position"][a][-1] for a in data["axes"]) == end
    for k in range(801):
        t = k / 100
        i = bisect_right(data["time"], t) - 1
        for a, x, scale in zip(data["axes"], ideal(t), scales, strict=True):
            assert abs(data["position"][a][i] - x) <= .5 / scale + 1e-9
    if name == "helix":
        speeds = [v for v in data["velocity"]["z"] if v is not None]
        assert speeds == pytest.approx([4] * 1279)


def pulses(tmp_path, times, scale=16):
    """Use different high durations so only rising edges define the speed."""
    source = tmp_path / "trace.csv"
    rows = ["time_s,step,dir", "0,0,1"]
    for i, t in enumerate(times):
        rows.extend([f"{t},1,1", f"{t + (i % 3 + 1) * .001},0,1"])
    source.write_text("\n".join(rows), encoding="utf-8")
    config = {"mode": "raw", "axes": ["x"],
              "channels": {"x": {"step": "step", "dir": "dir", "scale": scale}}}
    return analyze(source, config, tmp_path / "result.csv")


def test_constant_speed_is_independent_of_pulse_width(tmp_path):
    data = pulses(tmp_path, [i / 32 for i in range(1, 17)])
    assert data["velocity"]["x"][2:-1] == [2] * 15
    assert data["acceleration"]["x"][3:-1] == [0] * 14
    assert data["jerk"]["x"][4:-1] == [0] * 13


def test_trapezoidal_speed_profile(tmp_path):
    # Invert x(t) = t², 2t−1, 4−(3−t)² on three one-second intervals.
    def crossing(x):
        if x <= 1:
            return sqrt(x)
        if x <= 3:
            return (x + 1) / 2
        return 3 - sqrt(4 - x)

    data = pulses(tmp_path, [crossing(i / 16) for i in range(1, 65)])
    assert data["position"]["x"][-1] == 4
    assert data["velocity"]["x"][17:49] == [2] * 32
    # Check only stencils entirely within one constant-acceleration region.
    for start, stop, acceleration in [(3, 17, 2), (18, 49, 0), (50, 65, -2)]:
        assert data["acceleration"]["x"][start:stop] == pytest.approx([acceleration] * (stop - start))
        assert data["jerk"]["x"][start + 1:stop] == pytest.approx([0] * (stop - start - 1), abs=1e-9)


def test_cubic_path_has_constant_jerk_at_irregular_times(tmp_path):
    data = pulses(tmp_path, [cbrt(i) for i in range(1, 17)], scale=1)
    assert data["jerk"]["x"][4:-1] == pytest.approx([6] * 13, abs=1e-8)
