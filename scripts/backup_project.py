#!/usr/bin/env python3
"""Back up one or all EP-133 K.O. II projects (TAR + triggered sample WAVs + project_info.json)."""

import argparse
import datetime
import json
import os
import re
import struct
import subprocess
import sys
import tarfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP_ROOT = Path(os.environ.get("EP133_BACKUP_ROOT") or ROOT)
PYTHON = Path(sys.executable)
KRATE = PYTHON.parent / "krate"
READ_PROJECT = ROOT / "scripts" / "ep-series-sysex" / "tools" / "read_project.py"


def emit_progress(pct: int, msg: str) -> None:
    print(f"PROGRESS:{max(0, min(100, pct))}:{msg}", flush=True)


def safe_filename(name: str) -> str:
    base = re.sub(r"\.(pcm|wav|aif|aiff)$", "", name, flags=re.IGNORECASE)
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("_")
    return base or "sample"


def fetch_catalog() -> dict[int, dict]:
    res = subprocess.run(
        [str(KRATE), "--json", "ls", "--all"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout)
    return {s["slot"]: s for s in data.get("samples", [])}


def parse_project_tar(tar_path: Path) -> tuple[dict[str, int], set[str], list[str], int]:
    """Return (pad_to_slot, triggered_pads, pattern_ids, total_note_events)."""
    pad_to_slot: dict[str, int] = {}
    triggered_pads: set[str] = set()
    patterns: list[str] = []
    total_note_events = 0

    with tarfile.open(tar_path, "r") as tf:
        for m in sorted(tf.getmembers(), key=lambda x: x.name):
            if m.name.startswith("pads/") and m.isfile():
                raw = tf.extractfile(m).read()
                if len(raw) >= 3:
                    slot = struct.unpack_from("<H", raw, 1)[0]
                    if 1 <= slot <= 999:
                        pad_id = m.name.replace("pads/", "").upper()
                        pad_to_slot[pad_id] = slot
            elif m.name.startswith("patterns/") and m.isfile():
                pat_id = m.name.replace("patterns/", "").upper()
                patterns.append(pat_id)
                group = pat_id[0]
                raw = tf.extractfile(m).read()
                if len(raw) >= 4:
                    count = raw[2]
                    offset = 4
                    for _ in range(count):
                        if offset + 8 > len(raw):
                            break
                        pad_byte = raw[offset + 2]
                        velocity = raw[offset + 4]
                        if pad_byte != 1 and (pad_byte % 8 == 0) and velocity > 0:
                            pad_num = (pad_byte // 8) + 1
                            if 1 <= pad_num <= 12:
                                triggered_pads.add(f"{group}/P{pad_num:02d}")
                                total_note_events += 1
                        offset += 8

    return pad_to_slot, triggered_pads, patterns, total_note_events


def backup_one(
    project_num: int,
    label: str | None,
    date_str: str,
    catalog: dict[int, dict],
    triggered_only: bool = True,
    progress_base: int = 0,
    progress_span: int = 100,
) -> Path:
    suffix = f"_{safe_filename(label)}" if label else f"_{date_str}"
    out_dir = BACKUP_ROOT / "projects" / f"project_{project_num:02d}{suffix}"
    samples_dir = out_dir / "samples"
    samples_dir.mkdir(parents=True, exist_ok=True)

    tar_path = out_dir / "project.tar"
    emit_progress(progress_base + int(progress_span * 0.05), f"Reading Project {project_num}...")
    subprocess.run(
        [str(PYTHON), str(READ_PROJECT), "--project", str(project_num), "--product", "ep133", "--out", str(tar_path)],
        check=True,
    )

    pad_to_slot, triggered_pads, patterns, total_events = parse_project_tar(tar_path)

    selected_slots: dict[int, list[str]] = {}
    all_assigned_slots: dict[int, list[str]] = {}
    for pad_id, slot in sorted(pad_to_slot.items()):
        all_assigned_slots.setdefault(slot, []).append(pad_id)
        if not triggered_only or pad_id in triggered_pads:
            selected_slots.setdefault(slot, []).append(pad_id)

    expected_prefixes = {f"{sl:03d}_" for sl in selected_slots}
    for old_wav in samples_dir.glob("*.wav"):
        if not any(old_wav.name.startswith(p) for p in expected_prefixes):
            old_wav.unlink(missing_ok=True)

    sample_entries = []
    errors = []
    total = len(selected_slots)
    emit_progress(
        progress_base + int(progress_span * 0.15),
        f"Project {project_num}: {total} used sounds ({len(all_assigned_slots)} assigned, {total_events} notes)",
    )

    for idx, slot in enumerate(sorted(selected_slots), 1):
        pct = progress_base + int(progress_span * (0.15 + 0.80 * (idx - 1) / max(1, total)))
        info = catalog.get(slot)
        if not info:
            errors.append({"slot": slot, "error": "Slot not found on device"})
            continue

        fname = f"{slot:03d}_{safe_filename(info['name'])}.wav"
        out_wav = samples_dir / fname
        emit_progress(pct, f"Project {project_num}: [{idx}/{total}] Downloading slot {slot:03d}...")
        dl = subprocess.run(
            [str(KRATE), "get", "-y", str(slot), str(out_wav)],
            capture_output=True,
            text=True,
        )
        if dl.returncode != 0:
            err = dl.stderr.strip() or dl.stdout.strip()
            errors.append({"slot": slot, "error": err})
            continue

        duration_sec = None
        try:
            with wave.open(str(out_wav), "rb") as wf:
                duration_sec = round(wf.getnframes() / wf.getframerate(), 3)
        except Exception:
            pass

        sample_entries.append({
            "slot": slot,
            "pads": selected_slots[slot],
            "device_name": info["name"],
            "file": f"samples/{fname}",
            "size_bytes": out_wav.stat().st_size,
            "samplerate": info["samplerate"],
            "channels": info["channels"],
            "duration_sec": duration_sec,
        })

    project_info = {
        "project": project_num,
        "date": date_str,
        "label": label,
        "triggered_only": triggered_only,
        "tar_file": "project.tar",
        "tar_size_bytes": tar_path.stat().st_size,
        "patterns": patterns,
        "total_note_events": total_events,
        "triggered_pads": sorted(triggered_pads),
        "assigned_slot_count": len(all_assigned_slots),
        "sample_count": len(sample_entries),
        "samples": sample_entries,
        "errors": errors,
    }
    (out_dir / "project_info.json").write_text(
        json.dumps(project_info, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    emit_progress(progress_base + progress_span, f"Project {project_num} complete ({len(sample_entries)} sounds)")
    return out_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Back up EP-133 K.O. II project(s) with used sample WAVs.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--project", type=int, help="Single project number (1-9)")
    group.add_argument("--all", action="store_true", help="Back up all projects (1-9)")
    parser.add_argument("--name", type=str, default=None, help="Optional folder label for single project")
    parser.add_argument("--date", type=str, default=datetime.date.today().isoformat(), help="Date stamp (YYYY-MM-DD)")
    parser.add_argument("--all-assigned", action="store_true", help="Include all assigned pads even if never triggered")
    args = parser.parse_args()

    emit_progress(2, "Scanning EP-133 sample library...")
    catalog = fetch_catalog()
    triggered_only = not args.all_assigned

    if args.all:
        for i, p in enumerate(range(1, 10)):
            base = 5 + int(95 * i / 9)
            span = int(95 / 9)
            backup_one(p, None, args.date, catalog, triggered_only=triggered_only, progress_base=base, progress_span=span)
        emit_progress(100, "All projects (1-9) backed up")
    else:
        backup_one(args.project, args.name, args.date, catalog, triggered_only=triggered_only, progress_base=5, progress_span=95)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
