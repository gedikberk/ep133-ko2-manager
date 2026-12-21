# EP-133 K.O. II Local Manager

A free, open-source, local-first backup and storage manager for the **Teenage Engineering EP-133 K.O. II**.

Connect your EP-133 over USB-C and manage backups directly from a K.O. II-inspired local web interface, with no cloud, no browser WebMIDI quirks, and zero external web dependencies.

## Features

- **K.O. II Hardware-Inspired UI** with live USB-MIDI connection status and a **color-coded segmented storage bar** breaking down memory by sample group (`Recordings`, `Kick`, `Snare`, `Cymb`, `Perc`, `Bass`, `Melod`, `Loop`, `User 1-2`, `SFX`, `Free`).
- **Backup Recordings:** Automatically detects on-device `SAMPLE` / mic recordings (`46.875 kHz`) and backs them up as clean WAVs into date-stamped folders (`archive/records/YYYY-MM-DD/`).
- **Smart Project Backups:** Reads any single project (1-9) or all projects (`project.tar` with patterns, notes, scenes, pad settings, and FX) plus the WAV files for **only the sounds actually triggered in your patterns** (optional toggle to include all assigned pads).
- **Full Library Backup:** Archives the entire sample library into category folders (`001-099_KICK` to `900-999_SFX`).
- **In-LCD Restore:** Restore any saved Project, Recordings, Library, or Full Backup directly back to its original slots with confirmation and live progress.
- **Delete Device Recordings:** Safely clear on-device user recordings (with confirmation dialog and live progress bar) to free up storage after backing up.
- **Live Progress (`%`) & Activity Log:** Real-time status, progress bars, and local backup inventory.

## Quick Start

### Option 1: Use Directly in Browser (GitHub Pages URL, Zero Install)

Open **[https://gedikberk.github.io/ep133-ko2-manager/](https://gedikberk.github.io/ep133-ko2-manager/)** in **Chrome** or **Edge** with your EP-133 connected via a USB-C data cable:
- Uses browser **WebMIDI** to talk directly to your EP-133 over USB-C.
- Uses the **File System Access API** (one-time folder permission) to save and restore backups directly in a folder on your computer.
- Activity logs stay in your browser (`localStorage`). No cloud, no server, no account.

### Option 2: Run Locally (macOS / Linux / Windows)

### Prerequisites
- Python **3.10+** (or [`uv`](https://docs.astral.sh/uv/))
- EP-133 K.O. II connected via a **USB-C data cable** *(close Teenage Engineering's EP Sample Tool browser tab while running so the MIDI port isn't locked)*

```bash
git clone https://github.com/gedikberk/ep133-ko2-manager.git
cd ep133-ko2-manager
chmod +x start.sh
./start.sh
```

Then open **http://127.0.0.1:8133** in your browser.

### Manual Setup (macOS / Linux / Windows)

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/panel_server.py
```

## Folder Structure

```text
.
├── archive/
│   ├── records/YYYY-MM-DD/      # Date-stamped mic / SAMPLE recordings
│   └── set/YYYY-MM-DD/          # Full category-organized sample library backups
├── projects/
│   └── project_08_YYYY-MM-DD/   # project.tar + project_info.json + used samples/
├── library/                     # Local 1:1 working sample library (001-999)
├── inbox/                       # Incoming raw downloads (e.g. op1.fun)
├── scripts/
│   ├── panel_server.py          # Local web UI server (http://127.0.0.1:8133)
│   ├── backup_records.py        # Back up user recordings
│   ├── backup_project.py        # Back up single or all projects (triggered sounds only)
│   ├── backup_set.py            # Back up full library by category
│   └── delete_records.py        # Delete user recordings to free space
└── start.sh                     # One-command local setup & launcher
```

## Built With

- [`ep133-krate`](https://github.com/icherniukh/ep133-krate): USB-MIDI sample I/O for EP-133 K.O. II
- [`ep-series-sysex`](https://github.com/kmorrill/ep-series-sysex): EP-133 SysEx project archive reader/writer

## License

MIT License. See [LICENSE](LICENSE).
