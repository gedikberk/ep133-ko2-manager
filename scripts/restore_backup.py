#!/usr/bin/env python3
"""Restore a local backup (project, records, or library) back to the EP-133 K.O. II."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP_ROOT = Path(os.environ.get("EP133_BACKUP_ROOT") or ROOT)
PYTHON = Path(sys.executable)
KRATE = PYTHON.parent / "krate"
SEND_PROJECT = ROOT / "scripts" / "ep-series-sysex" / "tools" / "send_project.py"


def emit_progress(pct: int, msg: str) -> None:
    print(f"PROGRESS:{max(0, min(100, pct))}:{msg}", flush=True)


def parse_slot_from_filename(path: Path) -> int | None:
    m = re.match(r"^(\d{3})_", path.name)
    if not m:
        return None
    slot = int(m.group(1))
    return slot if 1 <= slot <= 999 else None


def upload_wavs(items: list[tuple[int, Path]], base_pct: int, span_pct: int, label: str) -> int:
    total = len(items)
    errors = 0
    for idx, (slot, wav_path) in enumerate(items, 1):
        pct = base_pct + int(span_pct * (idx - 1) / max(1, total))
        emit_progress(pct, f"{label}: [{idx}/{total}] Uploading slot {slot:03d}...")
        res = subprocess.run(
            [str(KRATE), "put", "-y", str(wav_path), str(slot)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            # Fallback argument order if krate expects `put <slot> <file>`
            res2 = subprocess.run(
                [str(KRATE), "put", "-y", str(slot), str(wav_path)],
                capture_output=True,
                text=True,
            )
            if res2.returncode != 0:
                errors += 1
    return errors


def restore_project(name: str, target_project: int) -> int:
    proj_dir = BACKUP_ROOT / "projects" / name
    tar_path = proj_dir / "project.tar"
    if not tar_path.exists():
        emit_progress(0, f"Missing project.tar in {name}")
        return 1

    emit_progress(5, f"Preparing Project {target_project} restore...")
    samples_dir = proj_dir / "samples"
    wav_items: list[tuple[int, Path]] = []
    if samples_dir.exists():
        for wav in sorted(samples_dir.glob("*.wav")):
            slot = parse_slot_from_filename(wav)
            if slot:
                wav_items.append((slot, wav))

    errors = 0
    if wav_items:
        errors = upload_wavs(wav_items, 10, 65, f"P{target_project:02d}")

    emit_progress(80, f"Writing project.tar to Project {target_project}...")
    send = subprocess.run(
        [str(PYTHON), str(SEND_PROJECT), "--tar", str(tar_path), "--project", str(target_project), "--product", "ep133"],
        capture_output=True,
        text=True,
    )
    if send.returncode != 0:
        err = (send.stderr or send.stdout).strip().splitlines()[-1] if (send.stderr or send.stdout).strip() else "send_project failed"
        emit_progress(80, f"Error: {err}")
        return 1

    emit_progress(100, f"Restored {name} -> P{target_project:02d} ({len(wav_items)} samples)")
    return 1 if errors else 0


def restore_records(name: str) -> int:
    rec_dir = BACKUP_ROOT / "archive" / "records" / name
    if not rec_dir.exists():
        emit_progress(0, f"Recordings folder not found: {name}")
        return 1
    wav_items = []
    for wav in sorted(rec_dir.glob("*.wav")):
        slot = parse_slot_from_filename(wav)
        if slot:
            wav_items.append((slot, wav))
    emit_progress(5, f"Restoring {len(wav_items)} recordings from {name}...")
    errors = upload_wavs(wav_items, 8, 90, "Records")
    emit_progress(100, f"Restored {len(wav_items) - errors}/{len(wav_items)} recordings")
    return 1 if errors else 0


def restore_set(name: str) -> int:
    set_dir = BACKUP_ROOT / "archive" / "set" / name
    if not set_dir.exists():
        emit_progress(0, f"Library folder not found: {name}")
        return 1
    wav_items = []
    for wav in sorted(set_dir.rglob("*.wav")):
        slot = parse_slot_from_filename(wav)
        if slot:
            wav_items.append((slot, wav))
    emit_progress(5, f"Restoring {len(wav_items)} library samples from {name}...")
    errors = upload_wavs(wav_items, 8, 90, "Library")
    emit_progress(100, f"Restored {len(wav_items) - errors}/{len(wav_items)} library samples")
    return 1 if errors else 0


def restore_full(date_str: str) -> int:
    emit_progress(2, f"Starting Full Restore for {date_str}...")
    errors = 0
    set_dir = BACKUP_ROOT / "archive" / "set" / date_str
    rec_dir = BACKUP_ROOT / "archive" / "records" / date_str
    proj_dirs = sorted((BACKUP_ROOT / "projects").glob(f"project_*_{date_str}")) if (BACKUP_ROOT / "projects").exists() else []

    if set_dir.exists():
        wavs = [(s, w) for w in sorted(set_dir.rglob("*.wav")) if (s := parse_slot_from_filename(w))]
        errors += upload_wavs(wavs, 5, 45, "Library")

    if rec_dir.exists():
        wavs = [(s, w) for w in sorted(rec_dir.glob("*.wav")) if (s := parse_slot_from_filename(w))]
        errors += upload_wavs(wavs, 50, 25, "Records")

    total_p = len(proj_dirs)
    for idx, pdir in enumerate(proj_dirs, 1):
        tar_path = pdir / "project.tar"
        m = re.match(r"^project_(\d{2})_", pdir.name)
        if not tar_path.exists() or not m:
            continue
        pnum = int(m.group(1))
        pct = 75 + int(22 * (idx - 1) / max(1, total_p))
        emit_progress(pct, f"Writing Project P{pnum:02d} ({idx}/{total_p})...")
        send = subprocess.run(
            [str(PYTHON), str(SEND_PROJECT), "--tar", str(tar_path), "--project", str(pnum), "--product", "ep133"],
            capture_output=True,
            text=True,
        )
        if send.returncode != 0:
            errors += 1

    emit_progress(100, f"Full Restore complete ({date_str})")
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore a local backup to EP-133 K.O. II.")
    parser.add_argument("--kind", choices=["project", "records", "set", "full"], required=True)
    parser.add_argument("--name", required=True, help="Backup folder name or YYYY-MM-DD date")
    parser.add_argument("--target-project", type=int, default=1, help="Target project slot (1-9) when kind=project")
    args = parser.parse_args()

    if args.kind == "full":
        return restore_full(args.name)
    if args.kind == "project":
        return restore_project(args.name, args.target_project)
    if args.kind == "records":
        return restore_records(args.name)
    return restore_set(args.name)


if __name__ == "__main__":
    raise SystemExit(main())
