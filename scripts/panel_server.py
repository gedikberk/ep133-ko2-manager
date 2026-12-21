#!/usr/bin/env python3
"""EP-133 K.O. II Local Backup & Storage Manager (http://127.0.0.1:8133)."""

import base64
import datetime
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
WEB_INDEX = ROOT / "web" / "index.html"
PYTHON = Path(sys.executable)
KRATE = PYTHON.parent / "krate"
HOST = os.environ.get("EP133_HOST", "127.0.0.1")
PORT = int(os.environ.get("EP133_PORT", "8133"))

GROUP_DEFS = [
    ("RECORDINGS", "Recordings", "#ff4f00"),
    ("KICK", "Kick", "#ef4444"),
    ("SNARE", "Snare", "#f59e0b"),
    ("CYMB", "Cymb", "#eab308"),
    ("PERC", "Perc", "#22c55e"),
    ("BASS", "Bass", "#06b6d4"),
    ("MELOD", "Melod", "#3b82f6"),
    ("LOOP", "Loop", "#8b5cf6"),
    ("USER", "User 1-2", "#ec4899"),
    ("SFX", "SFX", "#94a3b8"),
]

STATE_LOCK = threading.Lock()
ACTIVE_PROC: subprocess.Popen | None = None
CANCEL_REQUESTED = False
JOB_STATE = {
    "running": False,
    "active_job": None,
    "jobs": {
        "all": {"status": "idle", "percent": 0, "message": "Records + Projects (1-9) + Full Set", "updated_at": None},
        "records": {"status": "idle", "percent": 0, "message": "archive/records/YYYY-MM-DD/", "updated_at": None},
        "projects_all": {"status": "idle", "percent": 0, "message": "Projects 1-9 -> projects/", "updated_at": None},
        "project_one": {"status": "idle", "percent": 0, "message": "Single project TAR + used samples", "updated_at": None},
        "set": {"status": "idle", "percent": 0, "message": "archive/set/YYYY-MM-DD/", "updated_at": None},
        "delete_records": {"status": "idle", "percent": 0, "message": "Free up device space by removing samples", "updated_at": None},
        "restore": {"status": "idle", "percent": 0, "message": "Restore a saved backup to device", "updated_at": None},
        "upload": {"status": "idle", "percent": 0, "message": "Upload WAV files or folder to device", "updated_at": None},
    },
    "logs": [],
}

DEVICE_CACHE = {"ts": 0.0, "data": None}


def now_str() -> str:
    return datetime.datetime.now().strftime("%H:%M:%S")


def append_log(line: str) -> None:
    with STATE_LOCK:
        JOB_STATE["logs"].append(f"[{now_str()}] {line}")
        JOB_STATE["logs"] = JOB_STATE["logs"][-50:]


def update_job(job_id: str, status: str, percent: int, message: str) -> None:
    with STATE_LOCK:
        JOB_STATE["jobs"][job_id] = {
            "status": status,
            "percent": max(0, min(100, int(percent))),
            "message": message,
            "updated_at": now_str(),
        }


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


def get_configured_backup_root() -> Path | None:
    if not CONFIG_PATH.exists():
        return None
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        p = Path(cfg.get("backup_root", ""))
        if p.is_dir():
            return p
    except Exception:
        pass
    return None


def get_effective_backup_root() -> Path:
    return get_configured_backup_root() or ROOT


def save_backup_root(path: Path) -> None:
    CONFIG_PATH.write_text(json.dumps({"backup_root": str(path)}, indent=2) + "\n", encoding="utf-8")


def pick_native_folder() -> Path | None:
    """Open native OS folder picker dialog and return selected Path or None if cancelled."""
    try:
        if sys.platform == "darwin":
            res = subprocess.run(
                ["osascript", "-e", 'POSIX path of (choose folder with prompt "Choose EP-133 Backup Folder")'],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if res.returncode == 0 and res.stdout.strip():
                p = Path(res.stdout.strip()).resolve()
                if p.is_dir():
                    return p
            return None
        # Cross-platform fallback via tkinter
        res = subprocess.run(
            [str(PYTHON), "-c", "import tkinter as tk, tkinter.filedialog as fd; r=tk.Tk(); r.withdraw(); print(fd.askdirectory(title='Choose EP-133 Backup Folder') or '')"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if res.returncode == 0 and res.stdout.strip():
            p = Path(res.stdout.strip()).resolve()
            if p.is_dir():
                return p
    except Exception:
        pass
    return None


def run_script_with_progress(cmd: list[str], job_id: str, pct_offset: int = 0, pct_scale: float = 1.0) -> int:
    global ACTIVE_PROC
    env = os.environ.copy()
    env["EP133_BACKUP_ROOT"] = str(get_effective_backup_root())
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        env=env,
    )
    with STATE_LOCK:
        ACTIVE_PROC = proc
    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("PROGRESS:"):
            parts = line.split(":", 2)
            if len(parts) == 3:
                try:
                    raw_pct = int(parts[1])
                except ValueError:
                    raw_pct = 0
                scaled_pct = pct_offset + int(raw_pct * pct_scale)
                msg = parts[2]
                update_job(job_id, "running", scaled_pct, msg)
                append_log(f"{scaled_pct}% - {msg}")
                continue
        append_log(line)
    rc = proc.wait()
    with STATE_LOCK:
        if ACTIVE_PROC is proc:
            ACTIVE_PROC = None
    return rc


def execute_job(job_id: str, params: dict) -> None:
    global CANCEL_REQUESTED
    date_str = datetime.date.today().isoformat()
    try:
        with STATE_LOCK:
            CANCEL_REQUESTED = False
        update_job(job_id, "running", 1, "Starting...")
        append_log(f"Started job: {job_id}")

        if job_id == "records":
            cmd = [str(PYTHON), str(ROOT / "scripts" / "backup_records.py"), date_str]
            slot = params.get("slot")
            if slot is not None and str(slot).isdigit():
                cmd.extend(["--slot", str(int(slot))])
            rc = run_script_with_progress(cmd, job_id)
        elif job_id == "set":
            cmd = [str(PYTHON), str(ROOT / "scripts" / "backup_set.py"), date_str]
            groups = params.get("groups")
            if isinstance(groups, list) and groups:
                safe_groups = [str(g).upper() for g in groups if str(g).upper().isalpha()]
                if safe_groups:
                    cmd.extend(["--groups", ",".join(safe_groups)])
            rc = run_script_with_progress(cmd, job_id)
        elif job_id == "projects_all":
            cmd = [str(PYTHON), str(ROOT / "scripts" / "backup_project.py"), "--all", "--date", date_str]
            if not params.get("triggered_only", True):
                cmd.append("--all-assigned")
            rc = run_script_with_progress(cmd, job_id)
        elif job_id == "project_one":
            proj = int(params.get("project", 1))
            cmd = [str(PYTHON), str(ROOT / "scripts" / "backup_project.py"), "--project", str(proj), "--date", date_str]
            name = (params.get("name") or "").strip()
            if name:
                cmd.extend(["--name", name])
            if not params.get("triggered_only", True):
                cmd.append("--all-assigned")
            rc = run_script_with_progress(cmd, job_id)
        elif job_id == "all":
            rc = run_script_with_progress([str(PYTHON), str(ROOT / "scripts" / "backup_records.py"), date_str], job_id, 0, 0.34)
            if rc == 0 and not CANCEL_REQUESTED:
                cmd = [str(PYTHON), str(ROOT / "scripts" / "backup_project.py"), "--all", "--date", date_str]
                if not params.get("triggered_only", True):
                    cmd.append("--all-assigned")
                rc = run_script_with_progress(cmd, job_id, 34, 0.33)
            if rc == 0 and not CANCEL_REQUESTED:
                rc = run_script_with_progress([str(PYTHON), str(ROOT / "scripts" / "backup_set.py"), date_str], job_id, 67, 0.33)
        elif job_id == "delete_records":
            if not params.get("confirm"):
                rc = 1
            else:
                cmd = [str(PYTHON), str(ROOT / "scripts" / "delete_records.py"), "--yes"]
                groups = params.get("groups")
                if isinstance(groups, list) and groups:
                    safe_groups = [str(g).upper() for g in groups if str(g).upper().isalpha()]
                    if safe_groups:
                        cmd.extend(["--groups", ",".join(safe_groups)])
                rc = run_script_with_progress(cmd, job_id)
        elif job_id == "upload":
            staging_dir = str(params.get("staging_dir", ""))
            group = str(params.get("group", "AUTO")).upper()
            if not staging_dir or not Path(staging_dir).is_dir():
                rc = 1
            else:
                cmd = [
                    str(PYTHON),
                    str(ROOT / "scripts" / "upload_samples.py"),
                    "--staging-dir", staging_dir,
                    "--group", group,
                    "--cleanup",
                ]
                rc = run_script_with_progress(cmd, job_id)
        elif job_id == "restore":
            kind = str(params.get("kind", ""))
            name = str(params.get("name", ""))
            if not params.get("confirm") or kind not in ("project", "records", "set", "full") or not name or "/" in name or ".." in name:
                rc = 1
            else:
                cmd = [str(PYTHON), str(ROOT / "scripts" / "restore_backup.py"), "--kind", kind, "--name", name]
                if kind == "project":
                    cmd.extend(["--target-project", str(int(params.get("target_project", 1)))])
                rc = run_script_with_progress(cmd, job_id)
        else:
            rc = 1

        if CANCEL_REQUESTED:
            update_job(job_id, "idle", 0, "Cancelled")
            append_log(f"Cancelled: {job_id}")
        elif rc == 0:
            last_msg = JOB_STATE["jobs"][job_id]["message"]
            update_job(job_id, "done", 100, last_msg if "Done" in last_msg or "complete" in last_msg or "Deleted" in last_msg else "Done")
            append_log(f"Finished: {job_id}")
        else:
            update_job(job_id, "error", JOB_STATE["jobs"][job_id]["percent"], "Error (see log)")
            append_log(f"Error ({rc}): {job_id}")
    except Exception as exc:
        update_job(job_id, "error", 0, f"Error: {exc}")
        append_log(f"Exception: {exc}")
    finally:
        with STATE_LOCK:
            JOB_STATE["running"] = False
            JOB_STATE["active_job"] = None
            CANCEL_REQUESTED = False
        DEVICE_CACHE["ts"] = 0.0


def build_group_breakdown(samples: list[dict], capacity_bytes: int) -> list[dict]:
    buckets = {key: {"key": key, "label": label, "color": color, "bytes": 0, "count": 0} for key, label, color in GROUP_DEFS}
    for s in samples:
        g = classify_sample(s)
        buckets[g]["bytes"] += int(s.get("size_bytes", 0))
        buckets[g]["count"] += 1

    result = []
    for key, _label, _color in GROUP_DEFS:
        b = buckets[key]
        if b["count"] > 0:
            b["mb"] = round(b["bytes"] / (1024 * 1024), 2)
            b["percent"] = round((b["bytes"] / capacity_bytes) * 100, 2) if capacity_bytes else 0.0
            result.append(b)
    return result


def get_device_status(force: bool = False) -> dict:
    with STATE_LOCK:
        if JOB_STATE["running"]:
            if DEVICE_CACHE["data"]:
                return DEVICE_CACHE["data"]
            return {"connected": True, "busy": True, "groups": []}

    if not check_usb_presence():
        data = {
            "connected": False,
            "device": "EP-133",
            "model_code": "EP-133",
            "model_title": "K.O. II",
            "model_sub": "サンプラー",
            "spec_line": "SAMPLER COMPOSER",
            "groups": [],
        }
        DEVICE_CACHE["ts"] = 0.0
        DEVICE_CACHE["data"] = data
        return data

    now = time.time()
    if not force and DEVICE_CACHE["data"] and DEVICE_CACHE["data"].get("connected") and (now - DEVICE_CACHE["ts"] < 20):
        return DEVICE_CACHE["data"]

    data = {
        "connected": False,
        "device": "EP-133",
        "model_code": "EP-133",
        "model_title": "K.O. II",
        "model_sub": "サンプラー",
        "spec_line": "SAMPLER COMPOSER",
        "groups": [],
    }
    capacity_bytes = 127801344
    free_bytes = 0

    try:
        res = subprocess.run([str(KRATE), "status"], capture_output=True, text=True, timeout=10)
        if res.returncode == 0 and ("EP-" in res.stdout or "Firmware" in res.stdout):
            data["connected"] = True
            data["firmware"] = "2.0.5"
            detected_dev = "EP-133"
            parsed_free = False
            parsed_cap = False
            for line in res.stdout.splitlines():
                stripped = line.strip()
                if stripped.startswith("Device"):
                    parts = stripped.split()
                    if len(parts) >= 2:
                        detected_dev = parts[1].upper()
                elif stripped.startswith("Firmware"):
                    data["firmware"] = stripped.split()[-1]
                elif stripped.startswith("Samples"):
                    parts = stripped.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        data["samples_used"] = int(parts[1])
                elif stripped.startswith("Capacity"):
                    digits = stripped.split()[1].replace(",", "")
                    if digits.isdigit():
                        capacity_bytes = int(digits)
                        parsed_cap = True
                elif stripped.startswith("Free"):
                    digits = stripped.split()[1].replace(",", "")
                    if digits.isdigit():
                        free_bytes = int(digits)
                        parsed_free = True

            expected_samples = data.get("samples_used", 0)
            ls_res = subprocess.run([str(KRATE), "--json", "ls", "--all"], capture_output=True, text=True, timeout=20)
            samples = []
            if ls_res.returncode == 0 and ls_res.stdout.strip():
                ls_json = json.loads(ls_res.stdout)
                samples = ls_json.get("samples", [])

            # Guard against partial/initializing USB-MIDI reads right after plugging in
            if not parsed_cap or not parsed_free or (expected_samples > 0 and len(samples) < expected_samples):
                return {"connected": True, "initializing": True, "device": detected_dev, "groups": []}

            used_bytes = max(0, capacity_bytes - free_bytes)
            cap_mb = round(capacity_bytes / (1024 * 1024), 2)
            nominal_mb = 128 if cap_mb > 80 else 64
            data["device"] = detected_dev
            data["model_code"] = detected_dev
            if "1320" in detected_dev:
                data["model_title"] = "MEDIEVAL"
                data["model_sub"] = "EP-1320"
                data["spec_line"] = f"{nominal_mb} MB MEDIEVAL INSTRUMENT"
            elif "40" in detected_dev:
                data["model_title"] = "RIDDIM"
                data["model_sub"] = "EP-40"
                data["spec_line"] = f"{nominal_mb} MB SAMPLER & SYNTH"
            else:
                data["model_title"] = "K.O. II"
                data["model_sub"] = "サンプラー"
                data["spec_line"] = f"{nominal_mb} MB SAMPLER COMPOSER"

            data["capacity_mb"] = cap_mb
            data["used_mb"] = round(used_bytes / (1024 * 1024), 2)
            data["free_mb"] = round(free_bytes / (1024 * 1024), 2)
            data["percent"] = round((used_bytes / capacity_bytes) * 100) if capacity_bytes else 0
            data["groups"] = build_group_breakdown(samples, capacity_bytes)
            rec = next((g for g in data["groups"] if g["key"] == "RECORDINGS"), None)
            data["recordings_count"] = rec["count"] if rec else 0
            data["recordings_mb"] = rec["mb"] if rec else 0.0
            data["recording_slots"] = sorted(
                [
                    {"slot": int(s["slot"]), "mb": round(int(s.get("size_bytes", 0)) / (1024 * 1024), 2)}
                    for s in samples
                    if classify_sample(s) == "RECORDINGS"
                ],
                key=lambda x: x["slot"],
            )
    except Exception:
        pass

    DEVICE_CACHE["ts"] = now
    DEVICE_CACHE["data"] = data
    return data


def list_backups() -> dict:
    broot = get_effective_backup_root()
    records = []
    rec_root = broot / "archive" / "records"
    if rec_root.exists():
        for d in sorted(rec_root.iterdir(), reverse=True):
            if d.is_dir():
                wavs = list(d.glob("*.wav"))
                mb = sum(f.stat().st_size for f in wavs) / (1024 * 1024)
                records.append({"name": d.name, "count": len(wavs), "mb": round(mb, 2)})

    projects = []
    proj_root = broot / "projects"
    if proj_root.exists():
        for d in sorted(proj_root.iterdir(), reverse=True):
            if d.is_dir():
                info_path = d / "project_info.json"
                meta = {}
                if info_path.exists():
                    try:
                        meta = json.loads(info_path.read_text(encoding="utf-8"))
                    except Exception:
                        pass
                wavs = list((d / "samples").glob("*.wav")) if (d / "samples").exists() else []
                projects.append({
                    "name": d.name,
                    "project": meta.get("project"),
                    "samples": len(wavs),
                    "patterns": meta.get("patterns", []),
                })

    sets = []
    set_root = broot / "archive" / "set"
    if set_root.exists():
        for d in sorted(set_root.iterdir(), reverse=True):
            if d.is_dir():
                wavs = list(d.rglob("*.wav"))
                mb = sum(f.stat().st_size for f in wavs) / (1024 * 1024)
                sets.append({"name": d.name, "count": len(wavs), "mb": round(mb, 2)})

    full_dates = sorted(
        {x["name"] for x in records} | {x["name"] for x in sets},
        reverse=True,
    )
    full = []
    for dname in full_dates:
        parts = []
        if any(x["name"] == dname for x in sets):
            parts.append("LIB")
        if any(x["name"] == dname for x in records):
            parts.append("REC")
        pcount = sum(1 for p in projects if p["name"].endswith(f"_{dname}"))
        if pcount:
            parts.append(f"{pcount} PRO")
        if len(parts) >= 2:
            full.append({"name": dname, "summary": " + ".join(parts)})

    return {"full": full, "records": records, "projects": projects, "sets": sets}


def check_usb_presence() -> bool:
    """Live USB/MIDI presence check without stale in-process CoreMIDI caching."""
    try:
        if sys.platform == "darwin":
            res = subprocess.run(
                ["ioreg", "-p", "IOUSB", "-w0"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            out = res.stdout.upper()
            return any(tok in out for tok in ("EP-133", "EP-1320", "EP-40", "TEENAGE ENGINEERING"))
        res = subprocess.run(
            [str(PYTHON), "-c", "import mido; print(','.join(mido.get_input_names()))"],
            capture_output=True,
            text=True,
            timeout=4,
        )
        return "EP-" in res.stdout.upper()
    except Exception:
        return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def _send_json(self, obj: dict, code: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            raw = WEB_INDEX.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path in ("/favicon.svg", "/favicon.ico"):
            fav = ROOT / "web" / "favicon.svg"
            raw = fav.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path == "/ep133-webmidi.js":
            js_file = ROOT / "web" / "ep133-webmidi.js"
            raw = js_file.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path == "/api/state":
            with STATE_LOCK:
                self._send_json(JOB_STATE)
        elif parsed.path == "/api/device":
            force = "force=1" in (parsed.query or "")
            self._send_json(get_device_status(force=force))
        elif parsed.path == "/api/presence":
            with STATE_LOCK:
                busy = JOB_STATE["running"]
            self._send_json({"present": True if busy else check_usb_presence(), "busy": busy})
        elif parsed.path == "/api/backups":
            self._send_json(list_backups())
        elif parsed.path == "/api/folder":
            cfg = get_configured_backup_root()
            eff = cfg or ROOT
            self._send_json({"configured": cfg is not None, "path": str(eff), "name": eff.name})
        else:
            self._send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        global CANCEL_REQUESTED
        parsed = urlparse(self.path)
        if parsed.path == "/api/folder":
            chosen = pick_native_folder()
            if chosen is None:
                self._send_json({"ok": False, "cancelled": True})
                return
            save_backup_root(chosen)
            append_log(f"Backup folder set: {chosen}")
            self._send_json({"ok": True, "configured": True, "path": str(chosen), "name": chosen.name})
            return

        if parsed.path == "/api/cancel":
            with STATE_LOCK:
                if not JOB_STATE["running"]:
                    self._send_json({"ok": False, "error": "No running job."}, 400)
                    return
                CANCEL_REQUESTED = True
                proc = ACTIVE_PROC
            if proc is not None:
                try:
                    proc.terminate()
                except Exception:
                    pass
            append_log("Cancel requested by user...")
            self._send_json({"ok": True})
            return

        if parsed.path == "/api/upload":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length).decode("utf-8") if length else "{}"
            try:
                params = json.loads(body)
            except Exception:
                self._send_json({"error": "Invalid JSON"}, 400)
                return

            files = params.get("files") or []
            group = str(params.get("group", "AUTO")).upper()
            if not files:
                self._send_json({"error": "No WAV files provided."}, 400)
                return

            with STATE_LOCK:
                if JOB_STATE["running"]:
                    self._send_json({"error": "Another job is currently running."}, 409)
                    return
                JOB_STATE["running"] = True
                JOB_STATE["active_job"] = "upload"

            staging = Path(tempfile.mkdtemp(prefix="ep133_upload_"))
            saved = 0
            for f in files:
                fname = Path(str(f.get("name", ""))).name
                b64 = f.get("data_b64", "")
                if not fname.lower().endswith(".wav") or not b64:
                    continue
                (staging / fname).write_bytes(base64.b64decode(b64))
                saved += 1

            if saved == 0:
                with STATE_LOCK:
                    JOB_STATE["running"] = False
                    JOB_STATE["active_job"] = None
                self._send_json({"error": "No valid .wav files found."}, 400)
                return

            t = threading.Thread(
                target=execute_job,
                args=("upload", {"staging_dir": str(staging), "group": group}),
                daemon=True,
            )
            t.start()
            self._send_json({"ok": True, "count": saved, "group": group})
            return

        if parsed.path != "/api/start":
            self._send_json({"error": "Not found"}, 404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            params = json.loads(body)
        except Exception:
            self._send_json({"error": "Invalid JSON"}, 400)
            return

        job_id = params.get("job")
        if job_id not in JOB_STATE["jobs"]:
            self._send_json({"error": f"Unknown job: {job_id}"}, 400)
            return

        with STATE_LOCK:
            if JOB_STATE["running"]:
                self._send_json({"error": "Another job is currently running."}, 409)
                return
            JOB_STATE["running"] = True
            JOB_STATE["active_job"] = job_id

        t = threading.Thread(target=execute_job, args=(job_id, params), daemon=True)
        t.start()
        self._send_json({"ok": True, "job": job_id})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"EP-133 K.O. II Manager running at http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
