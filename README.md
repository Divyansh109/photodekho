# Claude Photo Organizer

Point an AI assistant at your camera roll. It looks at every photo and video, sorts them into folders, detects duplicates, **groups photos by face recognition locally**, and displays everything in a live local dashboard.

![The dashboard sorting a camera roll](docs/preview.gif)

<sub>The demo above uses drawn placeholder images, not real photos.</sub>

> **No Antigravity / No Claude login / No API key?**
> Use the [**`opensource` branch**](https://github.com/Divyansh109/Claude-Photo-Organizer-/tree/opensource) — it adds **100% local open-source sorting** via **Ollama** (e.g. `llava`, `qwen2.5vl`) or **offline zero-shot CLIP** (`openai/clip-vit-base-patch32`), alongside local **YuNet + SFace** face recognition:
> ```powershell
> git clone -b opensource https://github.com/Divyansh109/Claude-Photo-Organizer-.git
> ```

## Features

- **Connect AI modal (one-click setup):** click the provider pill in the top bar to switch between **Antigravity (`agy`)**, **Claude (`claude`)**, and **Open Source** (**Ollama** local vision model or **Offline CLIP**). Missing Ollama is installed, started, and the model pulled automatically in the background (with `num_ctx: 1024` stability tuning for 4 GB GPUs); missing CLIP packages install in the background and optionally trigger analysis immediately.
- **Native multi-folder picker:** click **Browse folder** / **Add folder** (native dialog on Windows, macOS, and Linux `zenity`) to select multiple folders at once, view combined totals, detect cross-folder duplicates, and sort everything into one dashboard.
- **Safe copy-only delete:** remove unwanted duplicate copies (`_Review/duplicates`), whole folders, `By Person` groups, or individual photos directly from the dashboard. Path-traversal guards guarantee **only sorted copies** are deleted — original source folders are never touched.
- **AI sorting (Antigravity CLI, Claude Code, Ollama, or Offline CLIP):** sorts photos and videos into folders like Selfies, People & family, Food, Travel, Screenshots, Talking videos, and Screen recordings.
- **Local face recognition ("By person"):** detects and clusters faces 100% locally on CPU using OpenCV's **YuNet** detector + **SFace** recognizer. Copies photos into `By Person/Person 1/`, `Person 2/`, etc., shows face avatars and preview strips right on the dashboard, lets you **rename** person folders from the UI, and generates a `people_guide.jpg` contact sheet and `faces.csv`.
- **Duplicate detection:** finds exact duplicates (`sha256`) and near-duplicates (bursts / re-saved screenshots via perceptual hash + pixel check) and copies extras to `_Review/duplicates`.
- **Never touches your originals:** your source folder is strictly read-only. All sorted folders and `By Person/` folders are created as copies in a separate output folder.
- **100% local dashboard:** runs on `http://127.0.0.1:8765` only. No photo data or models are ever committed to Git.

---

## Requirements

- **Python 3.9+** (tested on Windows with Python 3.15 and macOS)
- **One AI CLI for photo labeling:**
  - **Antigravity CLI (`agy`)** — used automatically when installed (uses your signed-in Antigravity account; no Claude login or API key needed), **or**
  - **Claude Code (`claude`)** — set `LABEL_BACKEND=claude` to force Claude Code, **or**
  - **Jev (optional, paid)** — add `JEV_KEY=your-key` to `.env` and select Jev under **Advanced**
  - **No login / 100% local?** Switch to the [**`opensource` branch**](https://github.com/Divyansh109/Claude-Photo-Organizer-/tree/opensource) for **Ollama** or **offline CLIP**.
- **ffmpeg** *(optional, recommended)* — enables video thumbnail previews (without it, videos get grey placeholder previews)

---

## How to Run

### Windows (PowerShell)

```powershell
# 1. Clone the repository
git clone https://github.com/Divyansh109/Claude-Photo-Organizer-.git
cd Claude-Photo-Organizer-

# 2. Create a virtual environment and install dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3. Start with the interactive folder prompt (recommended — supports 1 or multiple folders)
.\.venv\Scripts\python.exe run.py

# Or start the dashboard directly
.\.venv\Scripts\python.exe scripts\server.py
```

Open **http://127.0.0.1:8765** in your browser. `run.py` prompts you for one or more photo folders (one per line), asks for the output folder, starts the server, and opens the dashboard pre-filled and ready to sort.

> If you previously updated the files and see an older cached UI, press **`Ctrl + Shift + R`** to hard-refresh.

### macOS / Linux

```bash
# 1. Clone the repository
git clone https://github.com/Divyansh109/Claude-Photo-Organizer-.git
cd Claude-Photo-Organizer-

# 2. One-time setup (creates .venv/ and installs requirements.txt)
./setup.sh

# 3. Start the dashboard (opens http://127.0.0.1:8765)
./start.sh
```

Want to preview with drawn placeholder images (no real photos)? Run:

```bash
./start.sh --demo
```

---

## Using the Dashboard

1. **Choose your photos:** paste **one folder or multiple folders** (one path per line) into the box and click **Use folders**.
2. **Choose output folder:** pick where the sorted copies should go (default is `<your folder> (sorted)` for one folder, or `Sorted Photos` next to the first folder for multiple folders).
3. **Start sorting:** runs **Scan → Duplicates → Label → Folders** live while animating every photo into its folder.
4. **Group by face (By person):**
   - Click **Group by face** (or open the **By person** tab).
   - On the first run, `scripts/faces.py` automatically downloads the two small OpenCV Zoo ONNX models (~39 MB total) into `models/` (gitignored).
   - Browse the **By person** avatar strip on the main view or switch to the **By person** tab to see all detected people, click any card to view their photos full size, and click the **pencil** icon to rename `Person 1` → a real name (renames only the copied folder inside `By Person/` and updates `faces.json` / `faces.csv`).
   - Group photos containing multiple people are copied into **each** recognized person's folder.
   - Click **People guide** to open `By Person/people_guide.jpg` or **Open By Person** to open the folder directly.

### Getting your photos onto your computer

- **Google Photos:** go to [takeout.google.com](https://takeout.google.com), select only Google Photos, download, and unzip into one folder.
- **iPhone / Apple Photos:** select all in Photos on Mac, then **File → Export → Export Unmodified Originals** into a new folder.

---

## Running Individual Scripts by Hand

Replace `.venv/Scripts/python.exe` with `.venv/bin/python` on macOS/Linux.

| Step | Command |
|---|---|
| Scan one or more folders | `.venv\Scripts\python.exe scripts\scan.py "D:\Trip 1" "D:\Trip 2" [--limit 200]` |
| Find duplicates | `.venv\Scripts\python.exe scripts\dupes.py` |
| Generate contact sheets | `.venv\Scripts\python.exe scripts\sheets.py` |
| Label with Antigravity / Claude | `.venv\Scripts\python.exe scripts\label_claude.py` |
| Label with Jev (paid, estimate first) | `.venv\Scripts\python.exe scripts\label_jev.py --estimate` |
| Copy into sorted folders | `.venv\Scripts\python.exe scripts\apply.py "D:\My Photos (sorted)"` |
| Group by face recognition | `.venv\Scripts\python.exe scripts\faces.py [--threshold 0.38] [--min-photos 2]` |

### Face recognition tuning flags

```powershell
.venv\Scripts\python.exe scripts\faces.py --threshold 0.38 --min-photos 2 --score 0.78
```

- `--threshold` (default `0.38`): cosine similarity threshold (`0.32–0.50`). Lower values merge more angled shots; higher values are stricter.
- `--min-photos` (default `2`): minimum photos required to create a dedicated `Person N` folder (smaller clusters go to `_Other faces`).
- `--score` (default `0.78`): YuNet face detection confidence threshold.
- `--dry-run`: detects, clusters, and generates `work/faces/people_guide.jpg` without copying photos.

---

## Configuration (Environment Variables)

| Variable | Default | Description |
|---|---|---|
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Local Ollama server URL |
| `OLLAMA_MODEL` | `llava` | Ollama vision model (`llava`, `moondream`, `qwen2.5vl`, etc.) |
| `OLLAMA_NUM_CTX` | `1024` | Context window for Ollama (prevents VRAM overflow on 4 GB GPUs) |
| `CLIP_MODEL` | `openai/clip-vit-base-patch32` | Hugging Face CLIP model for offline zero-shot sorting |
| `PORT` | `8765` | Local dashboard port |
| `LABEL_BACKEND` | auto (`agy` then `claude`) | Force `agy` or `claude` |
| `AGY_MODEL` | `gemini-4-hydrogen-low` | Antigravity CLI model used for contact-sheet labeling |
| `CLAUDE_MODEL` | `sonnet` | Claude Code model when `LABEL_BACKEND=claude` |
| `CLAUDE_WORKERS` | `4` | Parallel labeling batches |
| `JEV_KEY` | unset | Optional TypeSafe Jev API key (can also live in `.env`) |

> **Antigravity CLI note:** if `~/.gemini/antigravity-cli/settings.json` sets `"modelProvider": "gemini"` without `GEMINI_API_KEY` in the environment, `scripts/label_claude.py` automatically passes a local override (`work/agy_settings_override.json`) with `{"modelProvider": ""}` so it uses your signed-in Antigravity backend without modifying your global settings.

---

## Project Structure

```text
dashboard/
  index.html, app.js, app.css, components.css, tokens.css   Local web UI (Folders + By person views)
scripts/
  server.py          Local HTTP server & API (127.0.0.1 only)
  scan.py            Inventory, sha256, perceptual hash & thumbnails (read-only)
  dupes.py           Exact & near-duplicate detection
  sheets.py          Contact-sheet generator (30 thumbnails/sheet)
  label_claude.py    Headless batch labeler (Antigravity `agy` or Claude `claude`)
  label_local.py     100% local open-source labeler (Ollama or Offline CLIP)
  label_jev.py       Optional Jev API labeler
  apply.py           Copies files into sorted folders + sorted.csv / duplicates.csv
  faces.py           Local YuNet + SFace face clustering + By Person folders
  demo.py            Generates synthetic demo library
run.py               Interactive launcher (prompts for 1+ folders, opens dashboard)
categories.json      Folder definitions and labeling rules
requirements.txt     Python dependencies
```

## Privacy

- The dashboard binds strictly to `127.0.0.1`.
- Your personal library data (`dashboard/data/`, `dashboard/peek/`, `work/`), downloaded face models (`models/*.onnx`), `.venv/`, logs (`start.log`), and `.env` are all listed in `.gitignore`.
- Face detection and recognition run 100% locally on your CPU.
- With Antigravity CLI or Claude Code, only small contact-sheet previews are read by the CLI; original files never leave your computer.

## License

MIT
