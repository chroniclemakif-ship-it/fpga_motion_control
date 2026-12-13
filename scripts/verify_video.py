"""Check the delivered 1080p XY video against its CSV, independently of Manim."""

import csv
from fractions import Fraction
from pathlib import Path

import av
import numpy as np


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
FPS = 60
# Inner XY viewport in the 1920×1080 layout, excluding tick labels and the chart.
LEFT, TOP, RIGHT, BOTTOM = 151.2, 211.2, 1773.6, 718.8


def reference_pixels():
    with (EXAMPLES / "infinity_motion.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = [(row["time_s"], row["x_position_mm"], row["y_position_mm"])
                for row in csv.DictReader(file)]
    data = np.asarray(rows, dtype=float)
    time, xy = data[:, 0], data[:, 1:]
    if time[0] != 0 or time[-1] != 8 or np.any(np.diff(time) < 0) or not np.isfinite(data).all():
        raise ValueError("Örnek CSV'de 0–8 s aralığında geçerli bir kayıt bekleniyor.")

    # Uniform calibration, with 8% of the longer axis added on each side.
    span = np.ptp(xy, axis=0)
    extent = span + 0.16 * span.max()
    scale = min((RIGHT - LEFT) / extent[0], (BOTTOM - TOP) / extent[1])
    center = (xy.min(axis=0) + xy.max(axis=0)) / 2
    origin = np.array([(LEFT + RIGHT) / 2, (TOP + BOTTOM) / 2])
    # Hold the last commanded position. Include the sample at the exact endpoint.
    indices = np.searchsorted(time, np.arange(8 * FPS + 1) / FPS, side="right") - 1
    return origin + (xy[indices] - center) * [scale, -scale]


def marker_center(frame):
    plane = frame.planes[0]
    luma = np.frombuffer(plane, dtype=np.uint8).reshape(-1, plane.line_size)
    y, x = np.where(luma[int(TOP):int(BOTTOM), int(LEFT):int(RIGHT)] > 216)
    if len(x) < 20:
        raise ValueError(f"İmleç bulunamadı, t = {float(frame.time):.6f} s")
    return np.array([x.mean() + int(LEFT) + 0.5, y.mean() + int(TOP) + 0.5])


def main():
    expected = reference_pixels()
    errors = []
    with av.open(str(EXAMPLES / "infinity.mp4")) as movie:
        track = movie.streams.video[0]
        codec = track.codec_context
        if (codec.name, codec.width, codec.height, track.average_rate) != ("h264", 1920, 1080, FPS):
            raise ValueError("H.264, 1920×1080, 60 FPS bekleniyor.")
        for i, frame in enumerate(movie.decode(video=0)):
            if i >= len(expected) or frame.pts is None or frame.pts * frame.time_base != Fraction(i, FPS):
                raise ValueError(f"Kare {i} beklenen zamanda değil.")
            error = np.linalg.norm(marker_center(frame) - expected[i])
            if error > 1:
                raise ValueError(f"Kare {i} konum hatası {error:.3f} piksel.")
            errors.append(error)
    if len(errors) != len(expected):
        raise ValueError(f"{len(expected)} kare bekleniyordu, {len(errors)} kare okundu.")
    print(f"{len(errors)} kare doğrulandı. En büyük imleç sapması {max(errors):.4f} piksel.")


if __name__ == "__main__":
    main()
