# PhotoDekho — Agent Instructions

This repository (`https://github.com/Divyansh109/photodekho`) organizes one or more local photo/video folders — or items selected via **Google Photos Picker** — into categorized folders, detects cross-folder duplicates, groups photos by **local face recognition (`By person`)**, and displays everything in a live local dashboard at `http://127.0.0.1:8765`.

## Ground rules (never break these)

1. **Never move, rename, or delete the user's original photos.** All sorting, face grouping, renaming, and dashboard deletes (single, multi-select `mode: "photos"`, and folder) operate strictly on **copies** inside the separate sorted output folder.
2. **Ask before anything that costs money.** Jev (`scripts/label_jev.py`) is billed per file. Run `--estimate` first and wait for explicit confirmation.
3. **Keep user data private.** Never commit `dashboard/data/`, `dashboard/peek/`, `work/` (including `work/config.json` and `work/google_photos/`), `models/*.onnx`, `.venv/`, `start.log`, or `.env`.
4. **Test locally before pushing.** Verify syntax (`py_compile`, `node --check`) and API/UI behavior before pushing commits.

## Setup & Launch

### Windows (PowerShell)
```powershell
git clone https://github.com/Divyansh109/photodekho.git
cd photodekho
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
| Dashboard server & API | `scripts/server.py` | Native folder picker (`/api/pick`), multi-folder `/api/peek` & `/api/sort`, `/api/gphotos/*`, `/api/connect`, `/api/rename-person`, safe copy-only `/api/delete` (`photo`, `photos`, `folder`) |
| Google Photos Picker | `scripts/gphotos.py` | Loopback PKCE (`S256`), `User-Agent: ClaudePhotoOrganizer/1.0`, Fast Preview Mode (`=w1024-h1024` / `=w512-h512`, optional full-res), concurrent download (`12`) + process (`6`), atomic JSON saves |
| OAuth relay Worker | `cloudflare-worker/` | Free-tier Cloudflare Worker keeping `GOOGLE_CLIENT_SECRET` encrypted; photos never pass through Worker; `TRACK_USERS = "false"` by default |
| Multi-folder scan | `scripts/scan.py` | Accepts `sources` (`nargs="+"`), skips ` (sorted)` dirs, read-only |
| Duplicates | `scripts/dupes.py` | Exact (`sha256`) + near-duplicate (`phash` + pixel check) across all folders |
| CLI labeling | `scripts/label_claude.py` | Uses Antigravity (`agy`) by default when available (with local `work/agy_settings_override.json` if `modelProvider="gemini"` has no `GEMINI_API_KEY`), or Claude (`LABEL_BACKEND=claude`) |
| Local open-source labeling | `scripts/label_local.py` | `--backend clip` (`requirements-clip.txt`, `transformers` 5.x compatible, `batch_size=32` CUDA / `16` CPU) or `--backend ollama` (`num_ctx: 1024`, `keep_alive: 10m`, HTTP 500 retry with `num_ctx: 512`) |
| Apply sorted copies | `scripts/apply.py` | Guards against output inside any source folder; writes `sorted.csv` and `duplicates.csv` |
| Face recognition | `scripts/faces.py` | OpenCV YuNet + SFace (auto-downloads ONNX models into `models/`), writes `By Person/`, `people_guide.jpg`, `faces.csv`, `dashboard/data/faces.json` |
| Dashboard UI | `dashboard/index.html`, `app.js`, `app.css` | **Connect AI** modal, **Google Photos** one-click pipeline, multi-folder queue, **Folders / By person** views, side-by-side **Duplicates** comparison (`Show original`), single & multi-select copy-only delete |
| Policy docs | `PRIVACY.md`, `TERMS.md` | Public privacy policy (Google Photos Limited Use) and terms of service |

## Troubleshooting

- **Stale browser UI:** hard-refresh with `Ctrl + Shift + R`.
- **Port 8765 busy:** set `PORT=8766` (on Windows `SO_REUSEADDR` allows multiple binds; check running `server.py` processes before restarting).
- **Cloudflare `Error 1010` on Python requests:** `scripts/gphotos.py` sends `User-Agent: ClaudePhotoOrganizer/1.0`.
- **Ollama `0xc0000409` crash on 4 GB GPUs:** `scripts/label_local.py` already sets `num_ctx: 1024` (override via `OLLAMA_NUM_CTX=512`), or switch to **Offline CLIP** / `moondream`.
- **Claude `Not logged in`:** click **Connect AI → Claude → Open Claude login** (or switch to **Antigravity** / **Open Source**).
