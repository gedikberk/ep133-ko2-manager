#!/usr/bin/env python3
"""Back up EP-133 K.O. II library samples (full or selected groups) into archive/set/."""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKUP_ROOT = Path(os.environ.get("EP133_BACKUP_ROOT") or ROOT)
KRATE = Path(sys.executable).parent / "krate"

CATEGORIES = [
    (1, 99, "KICK", "001-099_KICK"),
    (100, 199, "SNARE", "100-199_SNARE"),
    (200, 299, "CYMB", "200-299_CYMB"),
    (300, 399, "PERC", "300-399_PERC"),
    (400, 499, "BASS", "400-499_BASS"),
    (500, 599, "MELOD", "500-599_MELOD"),
    (600, 699, "LOOP", "600-699_LOOP"),
    (700, 799, "USER", "700-799_USER_1"),
    (800, 899, "USER", "800-899_USER_2"),
    (900, 999, "SFX", "900-999_SFX"),
]


def emit_progress(pct: int, msg: str) -> None:
    print(f"PROGRESS:{max(0, min(100, pct))}:{msg}", flush=True)


def classify(sample: dict) -> tuple[str, str]:
    name = sample.get("name", "")
    sr = sample.get("samplerate", 0)
    slot = int(sample.get("slot", 0))
    folder = "other"
    group = "SFX"
    for lo, hi, grp, cat_dir in CATEGORIES:
        if lo <= slot <= hi:
            group = grp
            folder = cat_dir
            break
    if name.endswith(".pcm") or sr == 46875:
        group = "RECORDINGS"
    return group, folder


def safe_filename(name: str) -> str:
    base = re.sub(r"\.(pcm|wav|aif|aiff)$", "", name, flags=re.IGNORECASE)
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("_")
    return base or "sample"


def main() -> int:
    parser = argparse.ArgumentParser(description="Back up EP-133 sample library (all or selected groups).")
    parser.add_argument("date", nargs="?", default=datetime.date.today().isoformat(), help="Date stamp (YYYY-MM-DD)")
    parser.add_argument("--groups", type=str, default=None, help="Comma-separated group keys (e.g. MELOD or KICK,BASS)")
    args = parser.parse_args()

    selected_groups = None
    if args.groups:
        selected_groups = {g.strip().upper() for g in args.groups.split(",") if g.strip()}

    suffix = "_" + "_".join(sorted(selected_groups)) if selected_groups else ""
    out_dir = BACKUP_ROOT / "archive" / "set" / f"{args.date}{suffix}"
    out_dir.mkdir(parents=True, exist_ok=True)

    emit_progress(2, f"Scanning EP-133 library ({args.date})...")
    res = subprocess.run(
        [str(KRATE), "--json", "ls", "--all"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(res.stdout)
    all_samples = data.get("samples", [])

    if selected_groups:
        samples = [s for s in all_samples if classify(s)[0] in selected_groups]
    else:
        samples = all_samples

    total = len(samples)
    label = ", ".join(sorted(selected_groups)) if selected_groups else "full library"
    emit_progress(5, f"Preparing {total} samples ({label})...")

    manifest = {
        "date": args.date,
        "groups": sorted(selected_groups) if selected_groups else "ALL",
        "count": total,
        "files": [],
        "errors": [],
    }

    for idx, s in enumerate(samples, 1):
        slot = s["slot"]
        grp, cat_dir_name = classify(s)
        cat_dir = out_dir / cat_dir_name
        cat_dir.mkdir(parents=True, exist_ok=True)
        fname = f"{slot:03d}_{safe_filename(s['name'])}.wav"
        out_path = cat_dir / fname
        pct = 5 + int(90 * (idx - 1) / max(1, total))

        if not out_path.exists() or out_path.stat().st_size == 0:
            emit_progress(pct, f"[{idx}/{total}] Downloading slot {slot:03d} ({grp})...")
            dl = subprocess.run(
                [str(KRATE), "get", "-y", str(slot), str(out_path)],
                capture_output=True,
                text=True,
            )
            if dl.returncode != 0:
                manifest["errors"].append({"slot": slot, "error": dl.stderr.strip() or dl.stdout.strip()})
                continue
        else:
            emit_progress(pct, f"[{idx}/{total}] Cached: {fname}")

        manifest["files"].append({
            "slot": slot,
            "group": grp,
            "category": cat_dir_name,
            "device_name": s["name"],
            "file": f"{cat_dir_name}/{fname}",
            "size_bytes": out_path.stat().st_size,
        })

    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not selected_groups:
        (BACKUP_ROOT / "catalog.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    emit_progress(100, f"Done: {len(manifest['files'])}/{total} samples ({label})")
    return 1 if manifest["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
