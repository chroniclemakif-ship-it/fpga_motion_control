"""Generate synthetic STEP/DIR captures and their analyzed counterparts.

Run from the project root with `python -m scripts.generate_examples`.
Use the exact half-step crossing times of the ideal curves, then quantize
timestamps to 100 ps for the synthetic CSV. No motor or sampler is simulated.
"""

import csv
import json
from collections import defaultdict
from collections.abc import Iterable, Iterator
from math import asin, pi
from pathlib import Path


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
TICKS_PER_SECOND = 10_000_000_000
PULSE_WIDTH = TICKS_PER_SECOND // 100_000  # 10 µs
DURATION = 8
Step = tuple[float, int]  # time in seconds, DIR level


def sine_steps(
    amplitude_steps: int, period: float, quarters: int, first_quarter: int = 0
) -> Iterator[Step]:
    """Invert each monotone quarter of a sinusoid in pulse coordinates."""
    for quarter in range(quarters):
        phase = (quarter + first_quarter) % 4
        positive = int(phase in (0, 3))
        for i in range(amplitude_steps):
            if phase % 2:
                # From an extremum to zero, the crossings occur in reverse order.
                angle = pi / 2 - asin((amplitude_steps - i - 0.5) / amplitude_steps)
            else:
                angle = asin((i + 0.5) / amplitude_steps)
            yield period * (quarter / 4 + angle / (2 * pi)), positive


def line_steps() -> Iterator[Step]:
    # 0.5 s idle, 3 s to +24 mm, 1 s idle, 3 s back to 0 mm, 0.5 s idle.
    for time, direction in sine_steps(12 * 50, 6, 4, first_quarter=3):
        yield time + (0.5 if direction else 1.5), direction


def write_capture(name: str, channels: dict[str, tuple[int, float, Iterable[Step]]]) -> None:
    """Combine all channel changes on the same tick into a single level row."""
    changes = defaultdict(dict)
    levels = {}
    mapping = {}
    for axis, (scale, initial, pulses) in channels.items():
        step, direction = f"{axis}_step", f"{axis}_dir"
        mapping[axis] = {
            "step": step, "dir": direction, "edge": "rising",
            "positive": 1, "scale": scale, "initial": initial,
        }
        previous_dir = None
        previous_end = 0
        for time, level in pulses:
            tick = round(time * TICKS_PER_SECOND)
            if tick <= previous_end + 1 or tick + PULSE_WIDTH >= DURATION * TICKS_PER_SECOND:
                raise ValueError(f"{name}/{axis}: invalid pulse time {time}")
            if previous_dir is None:
                levels[step] = 0
                levels[direction] = level
            elif level != previous_dir:
                # Keep DIR stable on both active and inactive STEP edges.
                changes[(previous_end + tick) // 2][direction] = level
            changes[tick][step] = 1
            changes[tick + PULSE_WIDTH][step] = 0
            previous_dir = level
            previous_end = tick + PULSE_WIDTH

    path = EXAMPLES / name
    config = {
        "axes": list(channels), "mode": "raw", "time": "time_s", "unit": "s",
        "sample_rate": None, "channels": mapping,
    }
    path.with_suffix(".json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    with path.with_suffix(".csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["time_s", *levels.keys()])
        writer.writerow([0.0, *levels.values()])
        for tick in sorted(changes):
            levels.update(changes[tick])
            writer.writerow([tick / TICKS_PER_SECOND, *levels.values()])
        writer.writerow([float(DURATION), *levels.values()])


def generate_captures() -> None:
    EXAMPLES.mkdir(exist_ok=True)
    write_capture("line", {"x": (50, 0, line_steps())})
    # x = 32 sin(πt/4), y = 14 sin(πt/2). Equal initial pulse rates.
    write_capture("infinity", {
        "x": (56, 0, sine_steps(32 * 56, 8, 4)),
        "y": (64, 0, sine_steps(14 * 64, 4, 8)),
    })
    # Two turns at radius 12 mm and a steady +4 mm/s along Z.
    z_steps = (((i + 0.5) / 160, 1) for i in range(32 * 40))
    write_capture("helix", {
        "x": (40, 12, sine_steps(12 * 40, 4, 8, first_quarter=1)),
        "y": (40, 0, sine_steps(12 * 40, 4, 8)),
        "z": (40, 0, z_steps),
    })


if __name__ == "__main__":
    from motion.analysis import analyze

    generate_captures()
    for stem in ("line", "infinity", "helix"):
        config = json.loads((EXAMPLES / f"{stem}.json").read_text(encoding="utf-8"))
        analyze(EXAMPLES / f"{stem}.csv", config, EXAMPLES / f"{stem}_motion.csv")
