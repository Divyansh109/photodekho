# Claude Photo Organizer

A local photo and video organizer with a live web dashboard. Pick **one or multiple folders**, connect your preferred AI backend (**Antigravity**, **Claude**, **Ollama**, or **Offline CLIP**), detect duplicates, **group photos by face recognition**, and safely clean up unwanted **copies** — all without ever touching your original files.

![The dashboard sorting a camera roll](docs/preview.gif)

<sub>The demo above uses drawn placeholder images, not real photos.</sub>

> **100% Local / No-Login Mode:** you can run **everything** locally right from **`main`** (click **Connect AI → Open Source** for **Ollama** or **Offline CLIP**). A dedicated open-source-first branch is also available at [**`opensource`**](https://github.com/Divyansh109/Claude-Photo-Organizer-/tree/opensource).

---

## Features

- **Connect AI modal (in-dashboard setup):** click the provider pill in the top bar (e.g., `● Antigravity`, `● Ollama`, `● Claude`, `● Local CLIP`, or `● Connect AI`) to configure any backend and run analysis in the background:
  - **Antigravity (`agy`):** uses your signed-in Antigravity CLI account (no API key needed); choose model (`gemini-4-hydrogen-low`, `gemini-4-hydrogen-medium`, `gemini-helium-medium`, `gemini-helium-high`) and parallel batches.
  - **Claude (`claude`):** uses Claude Code CLI; choose model (`sonnet`, `haiku`, `opus`), parallel batches, and launch `/login` directly via **Open Claude login**.
  - **Open Source — Ollama (local vision LLM):** configures server URL + vision model (`llava`, `moondream`, `qwen2.5vl`, etc.). If Ollama isn't installed yet, clicking **Install Ollama & run** automatically installs Ollama (`winget` / silent installer fallback on Windows, `brew` on macOS, official script on Linux), starts `ollama serve`, pulls the model, and runs background labeling. Includes **`num_ctx: 1024`** tuning (with `num_ctx: 512` retry on HTTP 500) so 4 GB GPUs (e.g. GTX 1650) run stably.
  - **Open Source — Offline CLIP (zero-shot):** installs `torch` + `transformers` (`requirements-clip.txt`) in the background and labels thumbnails offline with no login or API key.
- **Native multi-folder picker:** click **Browse folder** / **Add folder** (native Windows `FolderBrowserDialog`, macOS `osascript`, or Linux `zenity`) or paste paths + **Add**. Build a removable queue of multiple folders, view combined totals, catch **cross-folder duplicates**, and sort everything into one dashboard.
- **Local face recognition (`By person`):** 100% local on CPU using OpenCV **YuNet** (detector) + **SFace** (recognizer). Copies photos into `By Person/Person 1/`, `Person 2/`, etc., shows a **`BY PERSON`** avatar strip on the main view plus a full **By person** tab, lets you **rename** person folders inline (synced to `faces.json` and `faces.csv`), and generates `people_guide.jpg`.
- **Duplicate detection:** finds exact copies (`sha256`) and near-duplicates (perceptual hash + pixel check for screenshots) and places extras in `_Review/duplicates`.
- **Safe copy-only delete:** delete duplicate copies (`_Review/duplicates`), entire category folders, `By Person` folders, or individual photos (hover trash icon or **Delete copy** inside the lightbox). Every action shows a confirmation modal and is protected by path-traversal guards — **only sorted copies are deleted; original source folders are never touched.**
- **Interactive CLI launcher (`run.py`):** prompts for one or more photo folders and an output folder, starts the server, and opens the dashboard pre-filled.
- **100% local privacy:** dashboard listens strictly on `127.0.0.1:8765`. User data, face models, config, and logs are gitignored.

---

## Requirements

- **Python 3.9+** (tested on Windows with Python 3.15)
- **At least one labeling backend** (configurable right inside the dashboard's **Connect AI** button):
  - **Ollama** (100% local, zero login, auto-installable from the dashboard)
  - **Offline CLIP** (`requirements-clip.txt`, zero login, ~600 MB one-time model download)
  - **Antigravity CLI (`agy`)** (uses your signed-in Antigravity account)
  - **Claude Code (`claude`)** (uses your Claude plan)
  - **Jev by TypeSafe** *(optional, paid API)* — add `JEV_KEY=your-key` to `.env`
- **Face recognition (`By person`):** requires **no login, no Ollama, no CLIP, and no API key** — auto-downloads YuNet + SFace ONNX models (~39 MB total, gitignored) on first run.
- **ffmpeg** *(optional, recommended)* — enables video thumbnail previews.

---

## How to Run

### Windows (PowerShell)

```powershell
# 1. Clone this repository
git clone https://github.com/Divyansh109/Claude-Photo-Organizer-.git
cd Claude-Photo-Organizer-

# 2. Create a virtual environment and install dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Start with the interactive multi-folder launcher
.\.venv\Scripts\python.exe run.py

# Or start the dashboard directly
.\.venv\Scripts\python.exe scripts\server.py
```

Open **http://127.0.0.1:8765** in your browser. Press **`Ctrl + Shift + R`** after updates if your browser cached an older copy.

### macOS / Linux

```bash
git clone https://github.com/Divyansh109/Claude-Photo-Organizer-.git
cd Claude-Photo-Organizer-
./setup.sh
./start.sh
```

Preview with synthetic placeholder images:

```bash
./start.sh --demo
```

---

## Using the Dashboard

1. **Connect AI:** click the provider status pill in the top bar (green dot = ready, amber dot = needs setup). Pick **Antigravity**, **Claude**, or **Open Source** (**Ollama** / **Offline CLIP**). Missing Ollama or CLIP dependencies can be installed in the background directly from the modal.
2. **Choose your photos (1 or multiple folders):**
   - Click **Browse folder** (then **Add folder** for more), or paste paths and click **Add**.
   - Remove any queued folder with its **×** button. Combined photo/video/size counts update live.
   - Click **Continue**.
3. **Choose output folder:** click **Use default folder** (`<folder> (sorted)` for one folder, or `Sorted Photos` next to the first folder for multiple folders), **Choose another folder**, or type a path.
4. **Start sorting:** runs **Scan → Duplicates → Label → Folders** live while animating photos into folders.
5. **Group by face (`By person`):**
   - Click **Group by face** (or open the **By person** tab).
   - Browse the **By person** avatar strip on the main view or the full grid, click any card to inspect photos full size, click the **pencil** icon to rename `Person N`, or click **People guide** to open `By Person/people_guide.jpg`.
   - Group photos containing multiple people are copied into **each** recognized person's folder.
6. **Delete unwanted copies:**
   - Click the trash icon on the **Duplicates** card (or any folder / person card) to remove all copies in that folder.
   - Hover any photo thumbnail inside a modal (or open the full-size lightbox) to delete an individual copy.
   - Every delete removes **only copies inside the sorted output folder** — originals stay untouched.

---

## Running Individual Scripts by Hand

Replace `.venv\Scripts\python.exe` with `.venv/bin/python` on macOS/Linux.

| Step | Command |
|---|---|
| Scan 1 or more folders | `.venv\Scripts\python.exe scripts\scan.py "D:\Trip 1" "D:\Trip 2" [--limit 200]` |
| Find duplicates | `.venv\Scripts\python.exe scripts\dupes.py` |
| Generate contact sheets | `.venv\Scripts\python.exe scripts\sheets.py` |
| Label with Antigravity / Claude | `.venv\Scripts\python.exe scripts\label_claude.py` |
| Label locally with Ollama | `.venv\Scripts\python.exe scripts\label_local.py --backend ollama` |
| Label offline with CLIP | `.venv\Scripts\python.exe scripts\label_local.py --backend clip` |
| Label with Jev (paid, estimate first) | `.venv\Scripts\python.exe scripts\label_jev.py --estimate` |
| Build sorted copy folders | `.venv\Scripts\python.exe scripts\apply.py "D:\Sorted Photos"` |
| Group by face recognition | `.venv\Scripts\python.exe scripts\faces.py [--threshold 0.38] [--min-photos 2]` |

### Face recognition tuning flags

```powershell
.venv\Scripts\python.exe scripts\faces.py --threshold 0.38 --min-photos 2 --score 0.78
```

- `--threshold` (default `0.38`): cosine similarity threshold (`0.32–0.50`; lower merges more angled shots, higher is stricter).
- `--min-photos` (default `2`): minimum photos required for a dedicated `Person N` folder (smaller clusters go to `_Other faces`).
- `--score` (default `0.78`): YuNet face detection confidence threshold.
- `--dry-run`: detects, clusters, and generates `work/faces/people_guide.jpg` without copying photos.

---

## Configuration (Environment Variables & Local Config)

Settings chosen in the **Connect AI** modal are stored locally in `work/config.json` (gitignored). You can also override defaults with environment variables:

| Variable | Default | Description |
|---|---|---|
| `PORT` | `8765` | Local dashboard port |
| `LABEL_BACKEND` | auto | Force `agy` or `claude` in `label_claude.py` |
| `AGY_MODEL` | `gemini-4-hydrogen-low` | Antigravity CLI model |
| `CLAUDE_MODEL` | `sonnet` | Claude Code model |
| `CLAUDE_WORKERS` | `4` | Parallel batch count for CLI labeling |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Local Ollama server URL |
| `OLLAMA_MODEL` | `llava` | Ollama vision model (`llava`, `moondream`, `qwen2.5vl`, etc.) |
| `OLLAMA_NUM_CTX` | `1024` | Ollama context window (prevents VRAM overflow on 4 GB GPUs) |
| `CLIP_MODEL` | `openai/clip-vit-base-patch32` | Hugging Face CLIP model for offline zero-shot sorting |
| `JEV_KEY` | unset | Optional TypeSafe Jev API key (can also be placed in `.env`) |

> **Antigravity CLI note:** if `~/.gemini/antigravity-cli/settings.json` sets `"modelProvider": "gemini"` without `GEMINI_API_KEY` set, `scripts/label_claude.py` automatically passes a local override (`work/agy_settings_override.json`) with `{"modelProvider": ""}` so it uses your signed-in Antigravity backend without modifying global settings.

> **Ollama 4 GB GPU note:** `llava:latest` (7B) runs reliably with `num_ctx: 1024` on a 4 GB GPU (e.g. GTX 1650, ~16s/photo warm). For faster local sorting on 4 GB VRAM, set the model to `moondream` (~1.7 GB) or use **Offline CLIP**.

---

## Project Structure

```text
dashboard/
  index.html, app.js, app.css, components.css, tokens.css   Web UI (Folders, By person, Connect AI, Delete)
scripts/
  server.py          Local HTTP server & API (127.0.0.1 only)
  scan.py            Multi-folder inventory, sha256, phash & thumbnails (read-only)
  dupes.py           Exact & near-duplicate detection across all selected folders
  sheets.py          Contact-sheet generator (30 thumbnails/sheet)
  label_claude.py    Headless batch labeler (Antigravity `agy` or Claude `claude`)
  label_local.py     100% local open-source labeler (Ollama or Offline CLIP)
  label_jev.py       Optional Jev API labeler
  apply.py           Copies files into sorted folders + sorted.csv / duplicates.csv
  faces.py           Local YuNet + SFace face clustering + By Person folders
  demo.py            Generates synthetic demo library
run.py               Interactive multi-folder launcher
categories.json      Folder definitions and labeling rules
requirements.txt     Core Python dependencies (pillow, pillow-heif, imagehash, opencv-python-headless)
requirements-clip.txt Optional Offline CLIP dependencies (torch, transformers)
```

---

## API Endpoints (Local Only)

| Endpoint | Purpose |
|---|---|
| `GET /api/state` | Library status, active provider, Ollama/CLIP/CLI readiness, live job log |
| `GET /api/labels` | Live labels written so far during sorting |
| `GET /api/file/<id>` | Serves original photo/video for the lightbox (converts HEIC/TIFF to JPEG) |
| `POST /api/pick` | Opens native folder picker (Windows, macOS, Linux `zenity`) |
| `POST /api/peek` | Counts photos/videos/size and builds previews across 1 or more folders |
| `POST /api/sort` | Runs scan → duplicates → label → apply across selected folders |
| `POST /api/connect` | Saves provider config, runs background setup (Ollama install/pull or CLIP install), optionally runs analysis |
| `POST /api/claude-login` | Opens a terminal window to run `claude` (`/login`) |
| `POST /api/run` | Runs a single step (`scan`, `dupes`, `claude`, `ollama`, `clip`, `faces`, `apply`, `jev`, `estimate`) |
| `POST /api/move` | Moves a file's label to another folder |
| `POST /api/rename-person` | Renames a copied `By Person/<name>` folder and updates `faces.json` / `faces.csv` |
| `POST /api/delete` | Safely deletes **only copies** inside the sorted output folder (blocks path traversal) |
| `POST /api/categories` | Saves custom folder definitions |
| `POST /api/open` | Opens a folder/file in Explorer/Finder or reveals an original |

---

## Privacy & Safety

- The server binds strictly to `127.0.0.1`.
- Original source folders are strictly read-only — sorting, face grouping, renaming, and deleting operate **only** on copies inside the output folder.
- `dashboard/data/`, `dashboard/peek/`, `work/` (including `work/config.json`), `models/*.onnx`, `.venv/`, `start.log`, and `.env` are excluded via `.gitignore`.
- Face recognition (`YuNet + SFace`) and local sorting (`Ollama` / `Offline CLIP`) never upload your photos anywhere.

## License

MIT
