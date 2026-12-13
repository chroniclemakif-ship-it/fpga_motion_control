"""Decode sampled or change-only STEP/DIR traces on their recorded time base.

Each derivative is attached to the row that makes it computable. For order k,
use k! times the divided difference on the last k + 1 active edges of that axis.
Missing derivatives are not zeroes. No interpolation or filtering is applied.
"""

import csv
import math
import re
from contextlib import contextmanager
from decimal import Decimal, DecimalException
from itertools import groupby, islice
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple


class _Point(NamedTuple):
    position: float
    velocity: float | None = None
    acceleration: float | None = None
    jerk: float | None = None


_FIELDS = ("position_mm", "velocity_mm_s", "acceleration_mm_s2", "jerk_mm_s3")
_UNITS = {"s": 1, "ms": 1_000, "us": 1_000_000, "ns": 1_000_000_000}


@contextmanager
def _table(path: Path):
    """Read a UTF-8 CSV, allowing the metadata preamble of sigrok exports."""
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            preamble = []
            for line in stream:
                if line.strip() and not line.lstrip().startswith(("; ", "#")):
                    break
                preamble.append(line)
            else:
                raise ValueError("CSV boş veya sütun başlıkları eksik.")
            try:
                delimiter = csv.Sniffer().sniff(line, delimiters=",;\t").delimiter
            except csv.Error as exc:
                raise ValueError("CSV ayırıcı olarak virgül, noktalı virgül veya sekme kullanın.") from exc
            header = next(csv.reader([line], delimiter=delimiter, strict=True))
            columns = [name.strip() for name in header]
            if not all(columns) or len(columns) != len(set(columns)):
                raise ValueError("CSV sütun adları dolu ve benzersiz olmalı.")
            reader = csv.reader(stream, delimiter=delimiter, strict=True)

            def records():
                for row in reader:
                    if not row:
                        continue
                    line_no = reader.line_num + len(preamble) + 1
                    if len(row) != len(columns):
                        raise ValueError(f"Satır {line_no}: {len(columns)} sütun bekleniyor, {len(row)} bulundu.")
                    yield line_no, row

            yield columns, delimiter, "".join(preamble), records()
    except UnicodeDecodeError as exc:
        raise ValueError("Dosya UTF-8 kodlamasında olmalı.") from exc
    except csv.Error as exc:
        raise ValueError(f"CSV okunamadı: {exc}") from exc


def _infer(columns, preamble):
    names = {re.sub(r"[^a-z0-9]", "", c.lower().replace("µ", "u").replace("μ", "u")): c
             for c in columns}
    units = {"seconds": "s", "milliseconds": "ms", "microseconds": "us", "nanoseconds": "ns",
             "sample": "sample", "samples": "sample", "sampleindex": "sample", "index": "sample"}
    for prefix in ("time", "t", "timestamp", "zaman"):
        for unit in _UNITS:
            units[prefix + unit] = unit
    time_label = next((name for name in ("times", *names)
                       if name in names and (name in units or name in ("time", "t", "timestamp", "zaman"))), None)
    sample_rate = None
    rate = re.search(r"Samplerate:\s*([\d.]+)\s*([kMG]?)Hz", preamble, re.IGNORECASE)
    if rate:
        sample_rate = float(rate[1]) * {"": 1, "k": 1e3, "m": 1e6, "g": 1e9}[rate[2].lower()]
    unit = units.get(time_label)
    if time_label == "time" and sample_rate and "libsigrok" in preamble:
        # sigrok scales time to the first SI subdivision at least as fast as Fs.
        unit = next((key for key, divisor in _UNITS.items() if divisor >= sample_rate), None)

    channels = {}
    for axis in "xyz":
        channels[axis] = {}
        for key, aliases in (("step", ("step", "pulse", "pto")), ("dir", ("dir", "direction"))):
            candidates = [name for alias in aliases for name in (axis + alias, alias + axis)]
            if axis == "x":
                candidates.extend(aliases)
            channels[axis][key] = next((names[name] for name in candidates if name in names), None)
    return {"time": names.get(time_label), "unit": unit, "sample_rate": sample_rate, "channels": channels}


def inspect_csv(path: Path) -> dict:
    """Return a small preview and suggestions, without loading the full trace."""
    with _table(Path(path)) as (columns, delimiter, preamble, records):
        rows = [row for _, row in islice(records, 6)]
        if not rows:
            raise ValueError("CSV başlığından sonra veri satırı bulunamadı.")
        return {"columns": columns, "rows": rows, "delimiter": delimiter, "inferred": _infer(columns, preamble)}


def _number(value, label):
    try:
        result = float(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{label}: geçerli bir sayı gerekli.") from exc
    if not math.isfinite(result):
        raise ValueError(f"{label}: sonlu bir sayı gerekli.")
    return result


def _column(columns, name):
    if not name or name not in columns:
        raise ValueError(f"CSV sütununu kontrol edin: {name or 'seçilmedi'}.")
    return columns.index(name)


def _timeline(records, index, config, delimiter):
    unit = config.get("unit", "s")
    if unit == "sample":
        rate = _number(config.get("sample_rate"), "Örnekleme hızı (Hz)")
        if rate <= 0:
            raise ValueError("Örnekleme hızı pozitif olmalı.")
        divisor = Decimal(str(rate))
    elif unit in _UNITS:
        divisor = _UNITS[unit]
    else:
        raise ValueError("Zaman birimi s, ms, us, ns veya sample olmalı.")
    first = previous = None
    for line, row in records:
        token = row[index].strip()
        if delimiter != ",":
            token = token.replace(",", ".")
        try:
            stamp = Decimal(token)
            if not stamp.is_finite() or (unit == "sample" and stamp != stamp.to_integral_value()):
                raise ValueError
            if first is None:
                first = stamp
            # Subtract the epoch before converting to float to preserve short intervals.
            elapsed = (stamp - first) / divisor
            if not math.isfinite(float(elapsed)):
                raise ValueError
        except (ValueError, DecimalException, OverflowError) as exc:
            raise ValueError(f"Satır {line}: geçersiz zaman veya örnek numarası.") from exc
        if previous is not None and elapsed < previous:
            raise ValueError(f"Satır {line}: zaman geriye gidiyor. Kayıt sırasını kontrol edin.")
        if previous is not None and elapsed > previous and float(elapsed) == float(previous):
            raise ValueError(f"Satır {line}: iki zaman damgası ayırt edilemiyor. Daha kısa kayıt seçin.")
        previous = elapsed
        yield elapsed, line, row


def _level(value, axis, signal, line):
    token = value.strip()
    if token not in ("0", "1"):
        raise ValueError(f"Satır {line}, {axis.upper()} {signal}: 0 veya 1 gerekli.")
    return token == "1"


class _RawAxis:
    """One independent signed pulse counter and its previous divided differences."""

    def __init__(self, axis, settings, columns):
        self.axis = axis
        self.step = _column(columns, settings.get("step"))
        self.direction = _column(columns, settings.get("dir"))
        edge = settings.get("edge", "rising")
        self.positive = settings.get("positive", 1)
        if edge not in ("rising", "falling") or self.positive not in (0, 1):
            raise ValueError(f"{axis.upper()}: STEP kenarı veya pozitif DIR seviyesi geçersiz.")
        self.active = edge == "rising"
        self.scale = _number(settings.get("scale"), f"{axis.upper()} darbe/mm")
        if self.scale <= 0:
            raise ValueError(f"{axis.upper()}: darbe/mm pozitif olmalı.")
        self.initial = _number(settings.get("initial", 0), f"{axis.upper()} başlangıç konumu")
        self.levels = None
        self.count = 0
        self.last_step = None
        self.last_velocity = None
        self.last_acceleration = None

    def read(self, time, group):
        changes = set()
        event = None
        for _, line, row in group:
            step = _level(row[self.step], self.axis, "STEP", line)
            direction = _level(row[self.direction], self.axis, "DIR", line)
            if self.levels is not None:
                for signal, value, old in zip(("STEP", "DIR"), (step, direction), self.levels):
                    if value == old:
                        continue
                    if signal in changes:
                        raise ValueError(f"Satır {line}, {self.axis.upper()}: aynı anda birden fazla {signal} geçişi.")
                    changes.add(signal)
                    if signal == "STEP" and step == self.active:
                        event = line
            self.levels = (step, direction)
        if event is None:
            return _Point(self.initial + self.count / self.scale), None, 0
        if "DIR" in changes:
            raise ValueError(f"Satır {event}, {self.axis.upper()}: DIR ve etkin STEP aynı anda değişti. Yön belirsiz.")
        sign = 1 if direction == self.positive else -1
        self.count += sign
        position = self.initial + self.count / self.scale
        velocity = acceleration = jerk = None
        if self.last_step is not None:
            velocity = (sign / self.scale) / float(time - self.last_step)
            # Store the earliest time contributing to each difference. This
            # keeps the full time span even when pulse intervals are irregular.
            if self.last_velocity is not None:
                two_back, prev_velocity = self.last_velocity
                acceleration = 2 * (velocity - prev_velocity) / float(time - two_back)
                if self.last_acceleration is not None:
                    three_back, prev_acceleration = self.last_acceleration
                    jerk = 3 * (acceleration - prev_acceleration) / float(time - three_back)
                self.last_acceleration = two_back, acceleration
            self.last_velocity = self.last_step, velocity
        self.last_step = time
        point = _Point(position, velocity, acceleration, jerk)
        if any(value is not None and not math.isfinite(value) for value in point):
            raise ValueError(f"Satır {event}: sayısal sınır aşıldı. Darbe/mm ve zamanı kontrol edin.")
        return point, event, sign


class _MotionAxis:
    def __init__(self, axis, columns, delimiter):
        self.axis = axis
        self.decimal_comma = delimiter != ","
        names = [f"{axis}_{suffix}" for suffix in _FIELDS]
        self.indices = [_column(columns, name) if i < 2 or name in columns else None
                        for i, name in enumerate(names)]
        self.previous = None

    def read(self, time, group):
        values = [None] * 4
        for _, line, row in group:
            for i, index in enumerate(self.indices):
                if index is None or (i and not row[index].strip()):
                    continue
                token = row[index].strip()
                if self.decimal_comma:
                    token = token.replace(",", ".")
                value = _number(token, f"Satır {line}, {self.axis}_{_FIELDS[i]}")
                if values[i] is not None and values[i] != value:
                    raise ValueError(f"Satır {line}: aynı anda çelişkili {self.axis}_{_FIELDS[i]} değerleri.")
                values[i] = value
        point = _Point(*values)
        sign = 0
        if self.previous is not None:
            sign = int(point.position > self.previous) - int(point.position < self.previous)
        self.previous = point.position
        event = line if sign or any(v is not None for v in point[1:]) else None
        return point, event, sign


def _same_number(original, calculated, delimiter):
    if original == calculated:
        return True
    if delimiter != ",":
        original = original.replace(",", ".")
    try:
        return Decimal(original) == Decimal(calculated)
    except DecimalException:
        return False


def _publish(staged, output, columns, additions, delimiter, warnings, inactive):
    """Resolve name collisions without losing old values or duplicating identical fields."""
    duplicates = [(columns.index(name), len(columns) + i)
                  for i, name in enumerate(additions) if name in columns]
    if not duplicates and not inactive:
        staged.replace(output)
        return
    with staged.open(encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream, delimiter=delimiter)
        header = next(reader)
        changed = set()
        for row in reader:
            for old, new in duplicates:
                if old not in changed and not _same_number(row[old], row[new], delimiter):
                    changed.add(old)
        omit = set()
        for old, new in duplicates:
            if old not in changed:
                omit.add(new)
        for old in sorted(changed | inactive):
            original = header[old]
            name = "original_" + original
            while name in header:
                name = "original_" + name
            header[old] = name
            warnings.append(f"Mevcut {original} sütunu {name} adıyla korundu.")
        target = staged.with_name("resolved.csv")
        stream.seek(0)
        next(reader)
        with target.open("w", encoding="utf-8", newline="") as result:
            writer = csv.writer(result, delimiter=delimiter, lineterminator="\n")
            writer.writerow([name for i, name in enumerate(header) if i not in omit])
            for row in reader:
                writer.writerow([value for i, value in enumerate(row) if i not in omit])
    target.replace(output)


def _decoders(axes, config, columns, delimiter, time_index):
    if config["mode"] == "motion":
        return {a: _MotionAxis(a, columns, delimiter) for a in axes}
    channels = config.get("channels")
    if not isinstance(channels, dict) or any(not isinstance(channels.get(a), dict) for a in axes):
        raise ValueError("Her eksen için STEP ve DIR sütunlarını seçin.")
    decoders = {a: _RawAxis(a, channels[a], columns) for a in axes}
    used = [time_index]
    for decoder in decoders.values():
        used.extend((decoder.step, decoder.direction))
    if len(used) != len(set(used)):
        raise ValueError("Zaman, STEP ve DIR için farklı sütunlar seçin.")
    return decoders


def analyze(path: Path, config: dict, output: Path) -> dict:
    """Stream all source rows to the CSV, keeping only motion events for playback."""
    axes = config.get("axes")
    if axes not in (["x"], ["x", "y"], ["x", "y", "z"]):
        raise ValueError("Eksenler X, XY veya XYZ olmalı.")
    if config.get("mode") not in ("raw", "motion"):
        raise ValueError("Giriş türü raw veya motion olmalı.")
    raw = config["mode"] == "raw"
    output = Path(output)
    if Path(path).resolve() == output.resolve():
        raise ValueError("Çıktı için giriş dosyasından farklı bir yol seçin.")
    summary = {a: {"positive": 0, "negative": 0, "net": 0} for a in axes}
    warnings = []
    result = {"axes": axes, "time": [], "warnings": warnings, "summary": summary,
              "summary_kind": "pulses" if raw else "changes"}
    for field in _Point._fields:
        result[field] = {a: [] for a in axes}

    def append_point(time, points):
        result["time"].append(float(time))
        for axis, point in points.items():
            for field, value in zip(_Point._fields, point):
                result[field][axis].append(value)

    row_count = 0
    repeated_times = 0
    with _table(Path(path)) as (columns, delimiter, _, records), TemporaryDirectory(dir=output.parent) as folder:
        time_index = _column(columns, config.get("time", "time_s"))
        decoders = _decoders(axes, config, columns, delimiter, time_index)
        additions = ["time_s"]
        if raw:
            additions.extend(f"{a}_{suffix}" for a in axes for suffix in _FIELDS)
        staged = Path(folder) / "analysis.csv"
        with staged.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter=delimiter, lineterminator="\n")
            writer.writerow(columns + additions)
            timeline = _timeline(records, time_index, config, delimiter)
            for time, items in groupby(timeline, key=lambda item: item[0]):
                group = list(items)
                repeated_times += int(len(group) > 1)
                row_count += len(group)
                points = {}
                events = {}
                for axis, decoder in decoders.items():
                    try:
                        point, event, sign = decoder.read(time, group)
                    except ArithmeticError as exc:
                        raise ValueError(f"Satır {group[0][1]}: sayısal hassasiyet yetersiz.") from exc
                    points[axis] = point
                    if event is not None:
                        events[axis] = event
                    if sign:
                        summary[axis]["positive" if sign > 0 else "negative"] += 1
                        summary[axis]["net"] += sign
                if events or not result["time"]:
                    append_point(time, points)
                for _, line, row in group:
                    extra = [float(time)]
                    if raw:
                        for axis, point in points.items():
                            extra.extend(point if events.get(axis) == line else _Point(point.position))
                    writer.writerow(row + extra)
        if not row_count:
            raise ValueError("CSV başlığından sonra veri satırı bulunamadı.")
        if result["time"][-1] != float(time):
            append_point(time, points)
        result.update(row_count=row_count, duration=float(time))
        if repeated_times:
            warnings.append(f"{repeated_times} zaman damgasında eşzamanlı satırlar birlikte işlendi.")
        if raw:
            for axis, counts in summary.items():
                if counts["positive"] + counts["negative"] < 2:
                    warnings.append(f"{axis.upper()}: hız hesabı için en az iki etkin STEP kenarı gerekli.")
        # A previously exported XYZ file can be reprocessed as X. Keep Y/Z
        # columns as source data without reactivating them on a later import.
        unused = {f"{a}_{suffix}" for a in "xyz" if a not in axes for suffix in _FIELDS}
        inactive = {i for i, name in enumerate(columns) if name in unused}
        _publish(staged, output, columns, additions, delimiter, warnings, inactive)
    return result
