# EP-133 K.O. II Local Manager

![EP-133 K.O. II Local Manager](assets/screenshot-main.png)

<p align="center">
  <a href="https://gedikberk.github.io/ep133-ko2-manager/"><img src="https://img.shields.io/badge/OPEN_WEB_APP-GitHub_Pages-ff4800?style=flat-square" height="24" alt="Open Web App" /></a>
  <a href="https://gedikberk.github.io/ep133-ko2-manager/"><img src="https://img.shields.io/badge/Browser-Chrome_%2F_Edge_WebMIDI-2c2d30?style=flat-square" height="24" alt="Chrome or Edge WebMIDI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-747578?style=flat-square" height="24" alt="MIT License" /></a>
</p>

A free, open-source backup, restore, and sample storage manager for the **Teenage Engineering EP-133 K.O. II** (64 MB & 128 MB).

Use it **directly in your browser** via WebMIDI with zero installation, or run it **locally** on macOS, Linux, or Windows. Everything stays 100% on your own machine: no cloud, no accounts, no tracking.

> **Disclaimer:** Unofficial community tool. Not affiliated with Teenage Engineering.

---

## Features

- **Auto USB-C Detection & Hardware Display:** Automatically detects your EP-133 over USB-C and breaks down storage across all sample groups (`Recordings`, `Kick`, `Snare`, `Cymb`, `Perc`, `Bass`, `Melod`, `Loop`, `SFX`, `Free`) with a color-coded segmented bar and K.O. II-style LCD icons.
- **One-Click Backups:**
  - **Backup All:** Saves your recordings, all 9 projects, and the full sample library in one go.
  - **Backup Records:** Automatically detects on-device mic and `SAMPLE`-button recordings (`46.875 kHz`) and saves them as WAVs into date-stamped folders (`archive/records/YYYY-MM-DD/`). Use the inline slot selector (`ALL` or any individual recording slot number) to back up all recordings at once or pull a single recording.
  - **Smart Project Backups:** Back up all 9 projects or a single project (`P01`-`P09`) with its `project.tar` (patterns, notes, scenes, pad settings, FX) plus WAV samples. Enable **Used Sounds Only** to skip unused pad samples and only back up sounds actually triggered in patterns.
  - **Backup Library:** Archives your entire sample library into category folders (`001-099_KICK` to `900-999_SFX`).
- **Per-Group Backup & Delete:** Click any lit group icon on the LCD screen (single or multi-select) to back up or delete only those selected group(s) to free up space.
- **In-LCD Restore & WAV/Folder Upload:**
  - Open **Restore / Log** to restore any saved Project, Recordings, Library, or Full Backup back to its original slots.
  - Switch to the **UPLOAD** tab to upload individual `.wav` files or an entire local folder directly into any sample group (no `.zip` required).
- **Custom Backup Folder:** Choose your preferred local backup folder on your first backup, and change it anytime using the **FOLDER** button in the top bar.
- **Local Activity Log:** Live progress (`%`), cancellation (`CANCEL ×`), and activity logs stored locally in your browser (`localStorage`).

---

## How to Use

### Option 1: Use Directly in Browser (Recommended, Zero Install)

1. Connect your **EP-133 K.O. II** via a **USB-C data cable** and power it on.
2. Close Teenage Engineering's official EP Sample Tool tab if it is open (only one app can use the USB-MIDI port at a time).
3. Open **[https://gedikberk.github.io/ep133-ko2-manager/](https://gedikberk.github.io/ep133-ko2-manager/)** in **Chrome** or **Edge**.
4. Grant MIDI (SysEx) access when prompted. The cable animates into place and your storage breakdown loads automatically.
5. Click any backup button. On your first backup, your browser will ask you to pick a local folder where backups will be saved. You can change this folder anytime with the **FOLDER** button at the top.

### Option 2: Run Locally (macOS / Linux / Windows)

#### Prerequisites
- Python **3.10+** (or [`uv`](https://docs.astral.sh/uv/))
- USB-C data cable connected to your EP-133 K.O. II

#### macOS / Linux (One-Command Launcher)

```bash
git clone https://github.com/gedikberk/ep133-ko2-manager.git
cd ep133-ko2-manager
chmod +x start.sh
./start.sh
```

Then open **http://127.0.0.1:8133** in your browser.

#### Windows / Manual Setup

```bash
git clone https://github.com/gedikberk/ep133-ko2-manager.git
cd ep133-ko2-manager
python3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python scripts/panel_server.py
```

---

## Backup Folder Structure

All backups are saved cleanly inside the folder you choose:

```text
<your-backup-folder>/
├── archive/
│   ├── records/
│   │   └── 2026-12-21/              # Date-stamped mic / SAMPLE recordings (WAV + manifest.json)
│   └── set/
│       └── 2026-12-21/              # Full or per-group sample library organized by category
│           ├── 001-099_KICK/
│           ├── 100-199_SNARE/
│           ├── 200-299_CYMB/
│           ├── 300-399_PERC/
│           ├── 400-499_BASS/
│           ├── 500-599_MELOD/
│           ├── 600-699_LOOP/
│           ├── 700-799_USER_1/
│           ├── 800-899_USER_2/
│           └── 900-999_SFX/
└── projects/
    └── project_08_2026-12-21/       # project.tar + project_info.json + used sample WAVs
        ├── project.tar
        ├── project_info.json
        └── samples/
```

---

## Quick Tips

- **Select specific groups:** Click any lit icon on the black LCD screen (e.g., `Melod` or `Cymb`) to switch **Backup Library** and **Delete Records** to target only your selected group(s). Click the icon again or press `Esc` to clear.
- **Button tooltips:** Toggle the **TIPS** switch in the top bar to enable minimal hover descriptions on every control.
- **Do not unplug USB-C** while a restore or upload is in progress.

---

## Built With

- [`ep133-krate`](https://github.com/icherniukh/ep133-krate): USB-MIDI sample I/O for EP-133 K.O. II
- [`ep-series-sysex`](https://github.com/kmorrill/ep-series-sysex): EP-133 SysEx project archive protocol & tooling

## License

MIT License. See [LICENSE](LICENSE).
