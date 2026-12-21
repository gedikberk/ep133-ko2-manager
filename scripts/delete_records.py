#!/usr/bin/env python3
"""Delete user recordings or selected sample groups from EP-133 K.O. II to free storage space."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

KRATE = Path(sys.executable).parent / "krate"


def emit_progress(pct: int, msg: str) -> None:
    print(f"PROGRESS:{max(0, min(100, pct))}:{msg}", flush=True)


def classify_sample(sample: dict) -> str:
    name = sample.get("name", "")
    sr = sample.get("samplerate", 0)
    if name.endswith(".pcm") or sr == 46875:
        return "RECORDINGS"
    slot = int(sample.get("slot", 0))
    if 1 <= slot <= 99:
        return "KICK"
    if 100 <= slot <= 199:
        return "SNARE"
    if 200 <= slot <= 299:
        return "CYMB"
    if 300 <= slot <= 399:
        return "PERC"
    if 400 <= slot <= 499:
        return "BASS"
    if 500 <= slot <= 599:
        return "MELOD"
    if 600 <= slot <= 699:
        return "LOOP"
    if 700 <= slot <= 899:
        return "USER"
    return "SFX"


def main() -> int:
    parser = argparse.ArgumentParser(description="Delete recordings or selected groups from EP-133 K.O. II.")
    parser.add_argument("--yes", action="store_true", required=True, help="Confirm deletion")
    parser.add_argument("--groups", type=str, default="RECORDINGS", help="Comma-separated group keys (default: RECORDINGS)")
    args = parser.parse_args()

    target_groups = {g.strip().upper() for g in args.groups.split(",") if g.strip()}
    label = ", ".join(sorted(target_groups))

    emit_progress(2, f"Scanning EP-133 for {label}...")
    res = subprocess.run(
        [str(KRATE), "--json", "ls", "--all"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout)
    targets = [s for s in data.get("samples", []) if classify_sample(s) in target_groups]
    total = len(targets)
    if total == 0:
        emit_progress(100, f"No samples found in {label}")
        return 0

    freed_bytes = 0
    errors = 0
    emit_progress(5, f"Deleting {total} samples ({label})...")
    for idx, s in enumerate(targets, 1):
        slot = s["slot"]
        pct = 5 + int(90 * (idx - 1) / max(1, total))
        emit_progress(pct, f"[{idx}/{total}] Deleting slot {slot:03d} ({s['size_bytes']/1024:.0f} KB)...")
        rm = subprocess.run(
            [str(KRATE), "delete", "-y", str(slot)],
            capture_output=True,
            text=True,
        )
        if rm.returncode != 0:
            rm = subprocess.run(
                [str(KRATE), "delete", str(slot)],
                input="y\n",
                capture_output=True,
                text=True,
            )
        if rm.returncode == 0:
            freed_bytes += s.get("size_bytes", 0)
        else:
            errors += 1

    freed_mb = freed_bytes / (1024 * 1024)
    emit_progress(100, f"Deleted {total - errors}/{total} samples (freed {freed_mb:.1f} MB)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
