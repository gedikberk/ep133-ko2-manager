#!/usr/bin/env python3
"""Back up user recordings (SAMPLE / mic recordings) from EP-133 K.O. II to archive/records/YYYY-MM-DD/."""

import argparse
import datetime
import json
import os
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP_ROOT = Path(os.environ.get("EP133_BACKUP_ROOT") or ROOT)
KRATE = Path(sys.executable).parent / "krate"


def emit_progress(pct: int, msg: str) -> None:
    print(f"PROGRESS:{max(0, min(100, pct))}:{msg}", flush=True)


def is_user_recording(sample: dict) -> bool:
    name = sample.get("name", "")
    sr = sample.get("samplerate", 0)
    return name.endswith(".pcm") or sr == 46875


def main() -> int:
    parser = argparse.ArgumentParser(description="Back up user recordings from EP-133.")
    parser.add_argument("date", nargs="?", default=datetime.date.today().isoformat(), help="Backup date folder (YYYY-MM-DD)")
    parser.add_argument("--slot", type=int, default=None, help="Optional single recording slot number to back up")
    args = parser.parse_args()

    date_str = args.date
    out_dir = BACKUP_ROOT / "archive" / "records" / date_str
    out_dir.mkdir(parents=True, exist_ok=True)

    emit_progress(2, f"Scanning EP-133 recordings ({date_str})...")
    res = subprocess.run(
        [str(KRATE), "--json", "ls", "--all"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout)
    samples = data.get("samples", [])
    records = [s for s in samples if is_user_recording(s)]
    if args.slot is not None:
        records = [s for s in records if int(s.get("slot", -1)) == args.slot]
        if not records:
            emit_progress(100, f"Recording slot {args.slot:03d} not found")
            return 1
    total = len(records)
    total_mb = sum(s.get("size_bytes", 0) for s in records) / (1024 * 1024)
    if args.slot is not None:
        emit_progress(5, f"Backing up recording slot {args.slot:03d} ({total_mb:.2f} MB)")
    else:
        emit_progress(5, f"Found {total} recordings ({total_mb:.1f} MB)")

    manifest = {
        "date": date_str,
        "count": total,
        "total_bytes": sum(s.get("size_bytes", 0) for s in records),
        "files": [],
        "errors": [],
    }

    for idx, s in enumerate(records, 1):
        slot = s["slot"]
        filename = f"{slot:03d}_SAMPLE_{slot:03d}.wav"
        out_path = out_dir / filename
        pct = 5 + int(90 * (idx - 1) / max(1, total))

        if not out_path.exists() or out_path.stat().st_size == 0:
            emit_progress(pct, f"[{idx}/{total}] Downloading slot {slot:03d} ({s['size_bytes']/1024:.0f} KB)...")
            dl = subprocess.run(
                [str(KRATE), "get", "-y", str(slot), str(out_path)],
                capture_output=True,
                text=True,
            )
            if dl.returncode != 0:
                err = dl.stderr.strip() or dl.stdout.strip()
                manifest["errors"].append({"slot": slot, "error": err})
                continue
        else:
            emit_progress(pct, f"[{idx}/{total}] Cached: {filename}")

        duration_sec = None
        try:
            with wave.open(str(out_path), "rb") as w:
                duration_sec = round(w.getnframes() / w.getframerate(), 3)
        except Exception:
            pass

        manifest["files"].append({
            "slot": slot,
            "device_name": s["name"],
            "file": filename,
            "size_bytes": out_path.stat().st_size,
            "samplerate": s["samplerate"],
            "channels": s["channels"],
            "duration_sec": duration_sec,
        })

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    emit_progress(100, f"Done: {len(manifest['files'])}/{total} recordings ({date_str})")
    return 1 if manifest["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
