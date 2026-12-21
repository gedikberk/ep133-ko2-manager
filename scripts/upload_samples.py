#!/usr/bin/env python3
"""Upload local WAV file(s) or a folder of WAVs into an EP-133 K.O. II category group."""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

KRATE = Path(sys.executable).parent / "krate"

GROUP_RANGES = {
    "KICK": (1, 99),
    "SNARE": (100, 199),
    "CYMB": (200, 299),
    "PERC": (300, 399),
    "BASS": (400, 499),
    "MELOD": (500, 599),
    "LOOP": (600, 699),
    "USER": (700, 899),
    "SFX": (900, 999),
    "RECORDINGS": (700, 899),
}


def emit_progress(pct: int, msg: str) -> None:
    print(f"PROGRESS:{max(0, min(100, pct))}:{msg}", flush=True)


def parse_slot_prefix(name: str) -> int | None:
    m = re.match(r"^(\d{3})[_\-\s]", name)
    if not m:
        return None
    slot = int(m.group(1))
    return slot if 1 <= slot <= 999 else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Upload staged WAV files to EP-133 K.O. II.")
    parser.add_argument("--staging-dir", required=True, help="Directory containing WAV files to upload")
    parser.add_argument("--group", default="AUTO", help="Target group (AUTO, KICK, SNARE, CYMB, PERC, BASS, MELOD, LOOP, USER, SFX)")
    parser.add_argument("--cleanup", action="store_true", help="Remove staging directory after upload")
    args = parser.parse_args()

    staging = Path(args.staging_dir)
    group = args.group.upper()
    wavs = sorted(p for p in staging.rglob("*") if p.is_file() and p.suffix.lower() == ".wav")
    if not wavs:
        emit_progress(100, "No WAV files found to upload")
        if args.cleanup:
            shutil.rmtree(staging, ignore_errors=True)
        return 1

    emit_progress(3, "Checking free slots on EP-133...")
    res = subprocess.run([str(KRATE), "--json", "ls", "--all"], capture_output=True, text=True, check=True)
    used_slots = {int(s["slot"]) for s in json.loads(res.stdout).get("samples", [])}

    lo, hi = GROUP_RANGES.get(group, (700, 899))
    free_in_range = [s for s in range(lo, hi + 1) if s not in used_slots]

    plan: list[tuple[int, Path]] = []
    skipped = 0
    for wav in wavs:
        if group == "AUTO":
            pref = parse_slot_prefix(wav.name)
            if pref is not None:
                plan.append((pref, wav))
                continue
        if free_in_range:
            slot = free_in_range.pop(0)
            plan.append((slot, wav))
        else:
            skipped += 1

    total = len(plan)
    if total == 0:
        emit_progress(100, f"No free slots available in {group} ({lo:03d}-{hi:03d})")
        if args.cleanup:
            shutil.rmtree(staging, ignore_errors=True)
        return 1

    errors = 0
    emit_progress(8, f"Uploading {total} WAV file(s) to {group}...")
    for idx, (slot, wav) in enumerate(plan, 1):
        pct = 8 + int(88 * (idx - 1) / max(1, total))
        emit_progress(pct, f"[{idx}/{total}] Uploading {wav.name} -> slot {slot:03d}...")
        up = subprocess.run([str(KRATE), "put", "-y", str(wav), str(slot)], capture_output=True, text=True)
        if up.returncode != 0:
            up2 = subprocess.run([str(KRATE), "put", "-y", str(slot), str(wav)], capture_output=True, text=True)
            if up2.returncode != 0:
                errors += 1

    if args.cleanup:
        shutil.rmtree(staging, ignore_errors=True)

    extra = f" ({skipped} skipped: group full)" if skipped else ""
    emit_progress(100, f"Uploaded {total - errors}/{total} WAVs to {group}{extra}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
