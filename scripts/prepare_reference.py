"""Recreate the sigrok examples from pinned, checksum-verified public captures."""

import csv
import hashlib
import io
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
DUMPS = (
    "https://raw.githubusercontent.com/sigrokproject/sigrok-dumps/"
    "0ad13477abc959d37fc9a5acbd23901c371c9c76/stepper_motor/smoothieware/"
)
REFERENCE = (
    "https://raw.githubusercontent.com/sigrokproject/sigrok-test/"
    "fc52cda196a4ee9fa536393dacd58eacde1f0754/decoder/test/stepper_motor/"
    "smoothieware_snippet_mm.output"
)
FULL_SHA256 = "c06d817e58af61caa8ea3166e998d679e2628fe0f1fdc9722f64bfc0deba8576"
SNIPPET_SHA256 = "889be77c86993a0663be858388241ad1a4a24dca05fd01c2e31e84dabb435571"
LABELS_SHA256 = "62cb7a6bd89a8dbe9ec7651951359b3d49383a3a8944c14d4318e17cb77c97a3"
SAMPLE_RATE = 12_000_000


def download(url: str, digest: str) -> bytes:
    with urlopen(url, timeout=30) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 doğrulaması başarısız: {url}")
    return data


def write_transitions(capture: bytes, destination: Path) -> None:
    """Keep the endpoints and every change on D5/D6 (X) and D3/D4 (Y)."""
    with ZipFile(io.BytesIO(capture)) as archive:
        blocks = [name for name in archive.namelist() if name.startswith("logic-1")]
        blocks.sort(key=lambda name: int(name.rsplit("-", 1)[1]))
        # The full dump is split across 96 blocks. Compare consecutive samples
        # across block boundaries as well as inside each block.
        with destination.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["sample", "x_step", "x_dir", "y_step", "y_dir"])
            offset = 0
            previous = None
            for name in blocks:
                samples = np.frombuffer(archive.read(name), dtype=np.uint8) & 0b01111000
                changed = np.empty(samples.size, dtype=bool)
                changed[0] = previous is None or samples[0] != previous
                changed[1:] = samples[1:] != samples[:-1]
                if name == blocks[-1]:
                    changed[-1] = True
                for index in np.flatnonzero(changed):
                    value = int(samples[index])
                    writer.writerow([offset + index, *((value >> pin) & 1 for pin in (5, 6, 3, 4))])
                previous = samples[-1]
                offset += samples.size


def main() -> None:
    full = download(DUMPS + "smoothieware.sr", FULL_SHA256)
    snippet = download(DUMPS + "smoothieware_snippet.sr", SNIPPET_SHA256)
    # Tests reconstruct the exact upstream labels and compare the same digest.
    # Only public-domain captures are redistributed.
    download(REFERENCE, LABELS_SHA256)
    FIXTURES.mkdir(parents=True, exist_ok=True)
    (FIXTURES / "smoothieware_snippet.sr").write_bytes(snippet)
    examples = ROOT / "examples"
    examples.mkdir(exist_ok=True)
    write_transitions(full, examples / "sigrok_xy.csv")


if __name__ == "__main__":
    main()
