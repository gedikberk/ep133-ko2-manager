# EP-133 K.O. II Local Manager — Project Rules

## Directory Layout
- `archive/set/YYYY-MM-DD/` — Full library backups organized by EP-133 category folders.
- `archive/records/YYYY-MM-DD/` — Date-stamped backups of user mic / `SAMPLE` button recordings (`46.875 kHz`).
- `projects/project_XX_<date_or_label>/` — Project backups (`project.tar`, `project_info.json`, and `samples/`). By default, only samples actually triggered in patterns are backed up.
- `library/` — Local 1:1 sample library matching EP-133 slot numbers (`001–999`):
  - `001-099_KICK`, `100-199_SNARE`, `200-299_CYMB`, `300-399_PERC`, `400-499_BASS`, `500-599_MELOD`, `600-699_LOOP`, `700-799_USER_1`, `800-899_USER_2`, `900-999_SFX`.
- `inbox/op1_fun/` — Raw downloads from `op1.fun` and other sources.
- `scripts/` — Portable English Python scripts for backup, cleanup, audio prep, and the local web panel.

## Audio Preparation Standards
- Target format: **16-bit WAV, 46.875 kHz** (EP-133 native sample rate).
- Drums / one-shots: **mono**; synths / loops / pads: **stereo** (unless requested otherwise).
- Trim leading/trailing silence and apply zero-crossing / micro-fade to prevent clicks/pops.
- Slice `op1.fun` `.aif` drum kits cleanly using their embedded OP-1 `APPL` metadata.

## Workflow
- Keep all code, UI, logs, and documentation in **English** and **portable** (relative paths) for open-source GitHub release.
- When asked to open the panel, keep `scripts/panel_server.py` running at `http://127.0.0.1:8133`.
- Manage sample library curation and `op1.fun` research interactively in chat.
