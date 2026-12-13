"""Render a prepared motion timeline to an MP4 with Manim's Cairo renderer."""

from __future__ import annotations

import argparse
from bisect import bisect_right
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import av
import numpy as np


FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
BACKGROUND = "#090f19"
PANEL = "#101a29"
GRID = "#28374a"
FOREGROUND = "#e9f2fa"
MUTED = "#9bacbf"
AQUA = "#39e4cf"
COLORS = {"x": AQUA, "y": "#ffb773", "z": "#c2adff"}
METRICS = {
    "velocity": ("Hız", "mm/s"),
    "acceleration": ("İvme", "mm/s²"),
    "jerk": ("İvme değişimi", "mm/s³"),
}


@dataclass(frozen=True)
class MotionTrace:
    axes: tuple[str, ...]
    time: np.ndarray
    position: np.ndarray
    metrics: dict[str, np.ndarray]
    duration: float

    @classmethod
    def read(cls, path: Path) -> MotionTrace:
        data = json.loads(path.read_text(encoding="utf-8"))
        axes = tuple(data["axes"])
        if axes not in (("x",), ("x", "y"), ("x", "y", "z")):
            raise ValueError("Eksenler X, XY veya XYZ sırasıyla verilmelidir.")
        time = np.asarray(data["time"], dtype=float)
        if time.ndim != 1 or not len(time) or not np.isfinite(time).all():
            raise ValueError("En az bir geçerli zaman damgası gerekir.")
        duration = float(data["duration"])
        if not math.isfinite(duration) or time[0] < 0 or duration < time[-1] or np.any(np.diff(time) <= 0):
            raise ValueError("Zaman damgaları artan sırada ve kayıt süresi içinde olmalıdır.")

        def columns(values):
            result = np.column_stack([np.asarray(values[axis], dtype=float) for axis in axes])
            if result.shape != (len(time), len(axes)):
                raise ValueError("Her eksende zaman damgası sayısı kadar değer bulunmalıdır.")
            return result

        position = columns(data["position"])
        if not np.isfinite(position).all():
            raise ValueError("Konum değerleri sonlu olmalıdır.")
        metrics = {key: columns(data[key]) for key in METRICS if key in data}
        if any(np.isinf(values).any() for values in metrics.values()):
            raise ValueError("Ölçüm değerleri sonlu sayı veya null olmalıdır.")
        return cls(axes, time, position, metrics, duration)

    def index_at(self, elapsed: float) -> int:
        return max(0, bisect_right(self.time, elapsed) - 1)


def project(points: np.ndarray) -> np.ndarray:
    """Map motion into y-up display coordinates with equally long axis vectors."""
    dimension = points.shape[-1]
    if dimension == 1:
        return np.concatenate([points, np.zeros_like(points)], axis=-1)
    if dimension == 2:
        return points
    x, y, z = np.moveaxis(points, -1, 0)
    return np.stack([math.sqrt(3) / 2 * (x - y), z - (x + y) / 2], axis=-1)


def tick_step(span: float, target: int = 6) -> float:
    fraction = span / target
    magnitude = 10 ** math.floor(math.log10(fraction))
    return magnitude * next(factor for factor in (1, 2, 5, 10) if factor * magnitude >= fraction)


def ticks(low: float, high: float, target: int = 6) -> np.ndarray:
    step = tick_step(high - low, target)
    return np.arange(math.ceil(low / step), math.floor(high / step) + 1) * step


def format_tick(number: float) -> str:
    return "0" if number == 0 else f"{number:.4g}"


@dataclass(frozen=True)
class View:
    left: float
    right: float
    bottom: float
    top: float

    def project(self, points: np.ndarray, low: np.ndarray, high: np.ndarray) -> np.ndarray:
        corners = np.array(np.meshgrid(*zip(low, high))).reshape(len(low), -1).T
        bounds = project(corners)
        minimum, maximum = bounds.min(axis=0), bounds.max(axis=0)
        spans = maximum - minimum
        scale = (self.right - self.left) / spans[0]
        if spans[1] > 0:
            scale = min(scale, (self.top - self.bottom) / spans[1])
        center = np.array([(self.left + self.right) / 2, (self.bottom + self.top) / 2])
        mapped = (project(points) - (minimum + maximum) / 2) * scale + center
        return np.concatenate([mapped, np.zeros((*mapped.shape[:-1], 1))], axis=-1)


def axis_bounds(position: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    low, high = position.min(axis=0), position.max(axis=0)
    span = high - low
    padding = np.maximum(span * 0.08, (float(span.max()) or 1.0) * 0.08)
    return low - padding, high + padding


def metric_segments(time: np.ndarray, values: np.ndarray, stop: int) -> tuple[np.ndarray, np.ndarray]:
    """Connect an axis's own observations. Ignore rows belonging to other axes."""
    indices = np.flatnonzero(np.isfinite(values))
    intervals = np.diff(time[indices])
    linked = np.ones(len(intervals), dtype=bool)
    if len(intervals) > 1:
        # Match the browser: break only isolated gaps over 8x both neighbors.
        padded = np.pad(intervals, 1)
        linked = intervals <= 8 * np.maximum(padded[:-2], padded[2:])
    n = np.searchsorted(indices, stop)
    indices = indices[:n]
    linked = linked[:max(0, n - 1)]
    pairs = np.column_stack([indices[:-1][linked], indices[1:][linked]])
    isolated = np.ones(len(indices), dtype=bool)
    if len(indices) > 1:
        isolated[:-1] &= ~linked
        isolated[1:] &= ~linked
    return pairs, indices[isolated]


def trail_ranges(time: np.ndarray, elapsed: float, trail: float, bands: int) -> list[tuple[int, int]]:
    if trail == 0:
        return [(0, 0)] * bands
    times = np.linspace(elapsed - trail, elapsed, bands + 1)
    bounds = np.maximum(1, np.searchsorted(time, times, side="right"))
    return list(zip(bounds[:-1], bounds[1:]))


def bezier_lines(starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
    fractions = np.array([0, 1 / 3, 2 / 3, 1])
    return (starts[:, None, :] + (ends - starts)[:, None, :] * fractions[None, :, None]).reshape(-1, 3)


def scene_class():
    from manim import (
        DecimalNumber, Dot, LEFT, Line, LineJointType, RIGHT, RoundedRectangle, Scene, Text, UP,
        UpdateFromAlphaFunc, VGroup, VMobject, linear,
    )

    def label(text, size=24, color=MUTED, *, bold=False):
        return Text(text, font=FONT, font_size=size, color=color, weight="BOLD" if bold else "NORMAL")

    def numeral(text):
        return Text(text, font=FONT)

    def line(start, end, color=GRID, width=1, opacity=1):
        return Line(start, end, stroke_color=color, stroke_width=width, stroke_opacity=opacity)

    def panel(left, right, bottom, top):
        return RoundedRectangle(
            width=right - left, height=top - bottom, corner_radius=0.17,
            fill_color=PANEL, fill_opacity=1, stroke_color=GRID, stroke_width=1,
        ).move_to([(left + right) / 2, (bottom + top) / 2, 0])

    class MotionScene(Scene):
        def __init__(self, trace, fps, aspect, speed, trail, metric):
            self.trace = trace
            self.fps = fps
            self.aspect = aspect
            self.speed = speed
            self.trail_seconds = trail
            self.metric = metric
            super().__init__()

        def header(self, left, right):
            static = VGroup()
            numbers = VGroup()
            title = label("Hareket izi", 38, FOREGROUND, bold=True)
            title.move_to([left + title.width / 2, 3.96, 0])
            static.add(title)
            static.add(line([left, 3.46, 0], [right, 3.46, 0]))
            names = [(key.upper(), COLORS[key], "mm") for key in self.trace.axes] + [
                ("Zaman", FOREGROUND, self.time_unit)
            ]
            section_left = left + (right - left) * 0.30
            cell_width = (right - section_left) / len(names)
            for i, (name, color, unit) in enumerate(names):
                cell_right = section_left + (i + 1) * cell_width
                title = label(f"{name}  ·  {unit}", 20, color, bold=True)
                title.move_to([cell_right - title.width / 2 - 0.13, 4.26, 0])
                number = DecimalNumber(
                    0, num_decimal_places=3, group_with_commas=False, mob_class=numeral,
                    font_size=31, color=FOREGROUND, edge_to_fix=RIGHT,
                )
                number.move_to([cell_right - 0.13, 3.84, 0], aligned_edge=RIGHT)
                static.add(title)
                numbers.add(number)
            return static, numbers

        def grid(self, view, low, high):
            dimension = len(low)
            output = VGroup()

            def point(*coordinates):
                return view.project(np.asarray(coordinates), low, high)

            def annotate(text, at, direction, color=MUTED, size=19):
                output.add(label(text, size, color).next_to(at, direction, buff=0.11))

            if dimension == 1:
                output.add(line(point(low[0]), point(high[0]), width=2))
                for tick in ticks(low[0], high[0]):
                    at = point(tick)
                    output.add(line(at - UP * 0.09, at + UP * 0.09, MUTED))
                    annotate(format_tick(tick), at - UP * 0.12, -UP)
                annotate("X (mm)", point(high[0]) + UP * 0.16, UP, COLORS["x"])
                return output

            x0, y0 = low[:2]
            x1, y1 = high[:2]
            height = (low[2],) if dimension == 3 else ()
            for tick in ticks(x0, x1, 5):
                output.add(line(point(tick, y0, *height), point(tick, y1, *height)))
                if dimension == 2:
                    annotate(format_tick(tick), point(tick, y0), -UP)
                else:
                    annotate(format_tick(tick), point(tick, y1, *height), LEFT - UP, size=16)
            for tick in ticks(y0, y1, 5):
                output.add(line(point(x0, tick, *height), point(x1, tick, *height)))
                if dimension == 2:
                    annotate(format_tick(tick), point(x0, tick), LEFT)
                else:
                    annotate(format_tick(tick), point(x1, tick, *height), RIGHT - UP, size=16)
            x_edge = y0 if dimension == 2 else y1
            y_edge = x0 if dimension == 2 else x1
            output.add(
                line(point(x0, x_edge, *height), point(x1, x_edge, *height), COLORS["x"], 1.4, 0.55),
                line(point(y_edge, y0, *height), point(y_edge, y1, *height), COLORS["y"], 1.4, 0.55),
            )
            if dimension == 2:
                annotate("X (mm)", point(x1, y0), RIGHT, COLORS["x"])
                annotate("Y (mm)", point(x0, y1), UP, COLORS["y"])
            else:
                annotate("X (mm)", point(x0, y1, low[2]) + LEFT * 0.65, LEFT, COLORS["x"])
                annotate("Y (mm)", point(x1, y0, low[2]) + RIGHT * 0.65, RIGHT, COLORS["y"])
                output.add(line(point(x0, y1, low[2]), point(x0, y1, high[2]), COLORS["z"], 1.4, 0.55))
                for tick in ticks(low[2], high[2], 4):
                    at = point(x0, y1, tick)
                    output.add(line(at, at + RIGHT * 0.10, MUTED))
                    annotate(format_tick(tick), at, LEFT)
                annotate("Z (mm)", point(x0, y1, high[2]), UP, COLORS["z"])
            return output

        def chart(self, bounds):
            static = VGroup(panel(bounds.left, bounds.right, bounds.bottom, bounds.top))
            paths = VGroup(*[VMobject(stroke_color=COLORS[axis], stroke_width=2) for axis in self.trace.axes])
            cursor = VMobject(stroke_color=MUTED, stroke_width=1, stroke_opacity=0.6)
            values = self.trace.metrics.get(self.metric)
            if values is None:
                values = np.full_like(self.trace.position, np.nan)
            name, units = METRICS[self.metric]
            heading = label(f"{name} ({units})", 23, FOREGROUND, bold=True)
            heading.move_to([bounds.left + 0.27 + heading.width / 2, bounds.top - 0.30, 0])
            static.add(heading)
            plot = View(bounds.left + 0.84, bounds.right - 0.39, bounds.bottom + 0.43, bounds.top - 0.65)
            valid = values[np.isfinite(values)]
            lower = min(0, float(valid.min())) if valid.size else 0
            upper = max(0, float(valid.max())) if valid.size else 0
            if lower == upper:
                lower, upper = -1, 1
            pad = (upper - lower) * 0.09
            lower -= pad
            upper += pad
            duration = self.trace.duration or 1.0

            def x_at(time):
                return plot.left + time / duration * (plot.right - plot.left)

            def y_at(value):
                return plot.bottom + (value - lower) / (upper - lower) * (plot.top - plot.bottom)

            for tick in ticks(lower, upper, 3):
                y = y_at(tick)
                static.add(line([plot.left, y, 0], [plot.right, y, 0], MUTED if tick == 0 else GRID, opacity=0.8))
                static.add(label(format_tick(tick), 15).next_to([plot.left, y, 0], LEFT, buff=0.09))
            for tick in ticks(0, duration, 6):
                x = x_at(tick)
                static.add(line([x, plot.bottom, 0], [x, plot.top, 0], opacity=0.65))
                static.add(label(f"{format_tick(tick)} s", 15).next_to([x, plot.bottom, 0], -UP, buff=0.10))
            for i, axis in enumerate(reversed(self.trace.axes)):
                static.add(label(axis.upper(), 19, COLORS[axis], bold=True).move_to([
                    bounds.right - 0.33 - i * 0.44, bounds.top - 0.31, 0,
                ]))
            if not valid.size:
                static.add(label("Bu ölçüm için veri yok", 22).move_to([
                    (plot.left + plot.right) / 2, (plot.bottom + plot.top) / 2, 0,
                ]))

            points = np.zeros((*values.shape, 3))
            points[:, :, 0] = x_at(self.trace.time)[:, None]
            points[:, :, 1] = y_at(values)
            last_stop = 0

            def draw(elapsed, stop):
                nonlocal last_stop
                x = x_at(elapsed if self.trace.duration else 0)
                cursor.set_points_as_corners([[x, plot.bottom, 0], [x, plot.top, 0]])
                if stop == last_stop:
                    return
                last_stop = stop
                dash = np.array([0.023, 0, 0])
                for i, path in enumerate(paths):
                    pairs, singles = metric_segments(self.trace.time, values[:, i], stop)
                    series = points[:, i, :]
                    starts = np.concatenate([series[pairs[:, 0]], series[singles] - dash])
                    ends = np.concatenate([series[pairs[:, 1]], series[singles] + dash])
                    path.set_points(bezier_lines(starts, ends))

            return static, VGroup(paths, cursor), draw

        def construct(self):
            half_width = 4.5 * self.aspect
            left, right = -half_width + 0.48, half_width - 0.48
            self.time_factor, self.time_unit = 1, "s"
            for factor, unit in [(1e3, "ms"), (1e6, "µs"), (1e9, "ns")]:
                if 0 < self.trace.duration * self.time_factor < 0.1:
                    self.time_factor, self.time_unit = factor, unit
            header, numbers = self.header(left, right)
            stage_bottom = -2.00 if self.metric != "none" else -4.03
            stage = View(left, right, stage_bottom, 3.22)
            low, high = axis_bounds(self.trace.position)
            view = View(stage.left + 0.78, stage.right - 0.74, stage.bottom + 0.51, stage.top - 0.48)
            path = view.project(self.trace.position, low, high)
            segments = bezier_lines(path[:-1], path[1:])
            grid = self.grid(view, low, high)
            static = VGroup(header, panel(stage.left, stage.right, stage.bottom, stage.top), grid)

            trails = VGroup()
            bands = 24
            if self.trail_seconds:
                for i in range(bands):
                    intensity = ((i + 1) / bands) ** 1.2
                    trails.add(VGroup(*[
                        VMobject(stroke_color=AQUA, stroke_width=width,
                                 stroke_opacity=opacity * intensity, joint_type=LineJointType.ROUND)
                        for width, opacity in [(18, 0.05), (8, 0.21), (2.8, 0.95)]
                    ]))
            head = VGroup(*[
                Dot(radius=radius, color=color, fill_opacity=opacity, stroke_width=0)
                for radius, color, opacity in [
                    (0.25, AQUA, 0.06), (0.17, AQUA, 0.14), (0.105, AQUA, 0.4), (0.056, "#ffffff", 1),
                ]
            ])
            dynamic = VGroup(trails, head, numbers)
            draw_chart = None
            if self.metric != "none":
                chart_static, chart_dynamic, draw_chart = self.chart(View(left, right, -4.08, -2.23))
                static.add(chart_static)
                dynamic.add(chart_dynamic)

            # The endpoint is visible for one frame. Manim samples [0, run_time).
            # Stop between adjacent ticks to avoid rounding up an extra frame.
            frame_count = math.ceil(self.trace.duration * self.fps / self.speed) + 1
            run_time = max(1, frame_count - 0.5) / self.fps
            last_numbers = [None] * len(numbers)
            last_progress = 0

            def draw(_group, alpha):
                nonlocal last_progress
                frame = round(alpha * run_time * self.fps)
                elapsed = min(self.trace.duration, frame * self.speed / self.fps)
                index = self.trace.index_at(elapsed)
                actual = bisect_right(self.trace.time, elapsed)
                head.move_to(path[index]).set_opacity(1 if actual else 0)
                if actual:
                    for dot, opacity in zip(head, (0.06, 0.14, 0.4, 1)):
                        dot.set_fill(opacity=opacity)
                if self.trail_seconds:
                    for layer, (start, stop) in zip(trails, trail_ranges(self.trace.time, elapsed, self.trail_seconds, bands)):
                        points = segments[4 * (start - 1):4 * (stop - 1)]
                        for stroke in layer:
                            stroke.set_points(points)
                readings = [*self.trace.position[index], elapsed * self.time_factor]
                for i, (number, reading) in enumerate(zip(numbers, readings)):
                    reading = round(float(reading), 3)
                    if reading != last_numbers[i]:
                        number.set_value(reading)
                        last_numbers[i] = reading
                if draw_chart:
                    draw_chart(elapsed, actual)
                percent = min(99, int(100 * frame / frame_count))
                if percent > last_progress:
                    print(f"PROGRESS {percent / 100:.2f}", flush=True)
                    last_progress = percent

            draw(dynamic, 0)
            self.add(static, dynamic)
            self.play(UpdateFromAlphaFunc(dynamic, draw, rate_func=linear), rate_func=linear, run_time=run_time)

    return MotionScene


def faststart(source: Path, output: Path):
    """Move the MP4 index to the front without a separate FFmpeg executable."""
    with av.open(str(source)) as src, av.open(str(output), "w", options={"movflags": "+faststart"}) as dest:
        original = src.streams.video[0]
        video = dest.add_stream_from_template(original)
        dest.metadata.update(src.metadata)
        for packet in src.demux(original):
            if packet.dts is not None:
                packet.stream = video
                dest.mux(packet)


def render_video(trace, output, *, fps, width, height, speed, trail, metric):
    with tempfile.TemporaryDirectory(prefix="motion-render-", dir=output.parent) as scratch:
        # The renderer runs in a dedicated process, including in read-only user profiles.
        os.environ.setdefault("XDG_CACHE_HOME", scratch)
        from manim import tempconfig
        render_path = Path(scratch) / "motion.mp4"
        with tempconfig({
            "renderer": "cairo", "pixel_width": width, "pixel_height": height, "frame_rate": fps,
            "frame_width": 9 * width / height, "frame_height": 9, "background_color": BACKGROUND,
            "media_dir": scratch, "output_file": str(render_path), "format": "mp4", "write_to_movie": True,
            "disable_caching": True, "progress_bar": "none", "verbosity": "WARNING",
        }):
            print("PROGRESS 0.00", flush=True)
            scene_class()(trace, fps, width / height, speed, trail, metric).render()
        ready = Path(scratch) / "ready.mp4"
        faststart(render_path, ready)
        ready.replace(output)
    print("PROGRESS 1.00", flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fps", type=int, default=60)
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--speed", type=float, default=1.0)
    parser.add_argument("--trail", type=float, default=1.5)
    parser.add_argument("--metric", choices=[*METRICS, "none"], default="velocity")
    args = parser.parse_args(argv)
    if args.fps <= 0 or args.width < 2 or args.height < 2 or args.width % 2 or args.height % 2:
        parser.error("Kare hızı pozitif, çözünürlüğün iki boyutu da pozitif çift sayı olmalıdır.")
    if not math.isfinite(args.speed) or args.speed <= 0 or not math.isfinite(args.trail) or args.trail < 0:
        parser.error("Oynatma hızı pozitif, iz süresi sıfır veya daha büyük olmalıdır.")
    if args.output.suffix.lower() != ".mp4":
        parser.error("Video dosyasının uzantısı .mp4 olmalıdır.")
    try:
        trace = MotionTrace.read(args.input)
        render_video(
            trace, args.output, fps=args.fps, width=args.width, height=args.height,
            speed=args.speed, trail=args.trail, metric=args.metric,
        )
    except (ValueError, KeyError, TypeError, OSError, av.error.FFmpegError) as error:
        parser.exit(1, f"Video oluşturulamadı: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
