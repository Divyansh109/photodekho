# Claude Photo Organizer — Agent Instructions

This repository (`https://github.com/Divyansh109/Claude-Photo-Organizer-`) organizes one or more photo/video folders into categorized folders, detects cross-folder duplicates, groups photos by **local face recognition (`By person`)**, and displays everything in a live local dashboard at `http://127.0.0.1:8765`.

## Ground rules (never break these)

1. **Never move, rename, or delete the user's original photos.** All sorting, face grouping, renaming, and dashboard deletes operate strictly on **copies** inside the separate sorted output folder.
2. **Ask before anything that costs money.** Jev (`scripts/label_jev.py`) is billed per file. Run `--estimate` first and wait for explicit confirmation.
3. **Keep user data private.** Never commit `dashboard/data/`, `dashboard/peek/`, `work/` (including `work/config.json`), `models/*.onnx`, `.venv/`, `start.log`, or `.env`.
4. **Test locally before pushing.** Verify syntax (`py_compile`, `node --check`) and API/UI behavior before pushing commits.

## Setup & Launch

### Windows (PowerShell)
```powershell
git clone https://github.com/Divyansh109/Claude-Photo-Organizer-.git
cd Claude-Photo-Organizer-
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py   # or scripts\server.py
```

### macOS / Linux
```bash
./setup.sh
./start.sh
```

## Key Capabilities & Scripts

| Area | Files | Notes |
|---|---|---|
| Interactive launcher | `run.py` | Prompts for 1+ folders and output folder, starts server, opens browser |
| Dashboard server & API | `scripts/server.py` | Native folder picker (`/api/pick`), multi-folder `/api/peek` & `/api/sort`, `/api/connect`, `/api/rename-person`, safe copy-only `/api/delete` |
| Multi-folder scan | `scripts/scan.py` | Accepts `sources` (`nargs="+"`), skips ` (sorted)` dirs, read-only |
| Duplicates | `scripts/dupes.py` | Exact (`sha256`) + near-duplicate (`phash` + pixel check) across all folders |
| CLI labeling | `scripts/label_claude.py` | Uses Antigravity (`agy`) by default when available (with local `work/agy_settings_override.json` if `modelProvider="gemini"` has no `GEMINI_API_KEY`), or Claude (`LABEL_BACKEND=claude`) |
| Local open-source labeling | `scripts/label_local.py` | `--backend ollama` (`num_ctx: 1024`, `keep_alive: 10m`, HTTP 500 retry with `num_ctx: 512`) or `--backend clip` (`requirements-clip.txt`) |
| Apply sorted copies | `scripts/apply.py` | Guards against output inside any source folder; writes `sorted.csv` and `duplicates.csv` |
| Face recognition | `scripts/faces.py` | OpenCV YuNet + SFace (auto-downloads ONNX models into `models/`), writes `By Person/`, `people_guide.jpg`, `faces.csv`, `dashboard/data/faces.json` |
| Dashboard UI | `dashboard/index.html`, `app.js`, `app.css` | **Connect AI** modal, multi-folder queue, **Folders / By person** views, avatar strip, inline rename, copy-only delete buttons & confirm modals |

## Troubleshooting

- **Stale browser UI:** hard-refresh with `Ctrl + Shift + R`.
- **Port 8765 busy:** set `PORT=8766` (check `netstat -ano | findstr 8765` on Windows to ensure only one server is bound).
- **Ollama `0xc0000409` crash on 4 GB GPUs:** `scripts/label_local.py` already sets `num_ctx: 1024` (override via `OLLAMA_NUM_CTX=512`), or switch model to `moondream` / **Offline CLIP**.
- **Claude `Not logged in`:** click **Connect AI → Claude → Open Claude login** (or switch to **Antigravity** / **Open Source**).
