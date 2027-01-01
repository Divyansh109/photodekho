# PhotoDekho

A local-first photo and video organizer with a live web dashboard. Pick **one or multiple local folders** — or stream directly from **Google Photos** — connect your preferred AI backend (**Antigravity**, **Claude**, **Ollama**, or **Offline CLIP**), inspect **side-by-side duplicates**, **group photos by face recognition**, and safely batch-delete unwanted **copies** — all without ever touching your original files.

![The dashboard sorting a camera roll](docs/preview.gif)

<sub>The demo above uses drawn placeholder images, not real photos.</sub>

> **100% Local / No-Login Mode:** you can run **everything** locally right from **`main`** (click **Connect AI → Open Source** for **Offline CLIP** or **Ollama**).
> **Privacy & Terms:** see [PRIVACY.md](PRIVACY.md) and [TERMS.md](TERMS.md).

---

## Features

- **Google Photos Picker integration (one-click pipeline):**
  - Uses the official **Google Photos Picker API** (`photospicker.mediaitems.readonly`) so you only share the items you pick.
  - Powered by a free-tier **Cloudflare Worker OAuth relay** ([`cloudflare-worker/`](cloudflare-worker/README.md)) so end users click **Continue with Google Photos** without pasting any Client ID or Secret. Photos stream directly from Google to your computer and never pass through the Worker.
  - **Concurrent streaming pipeline:** downloads (`12` workers) and scans/hashes/thumbnails (`6` workers) run in parallel, then automatically runs **Duplicates → Label → Folders**.
  - **Fast preview mode** (default): fetches lightweight previews (`=w1024-h1024` photos / `=w512-h512` video frames) for rapid sorting. Turn it off in **Advanced** if you want full-resolution downloads.
- **Connect AI modal (in-dashboard setup):** click the provider pill in the top bar (e.g., `● Antigravity`, `● Ollama`, `● Local CLIP`, `● Claude`, or `● Connect AI`) to configure any backend and run analysis in the background:
  - **Antigravity (`agy`):** uses your signed-in Antigravity CLI account (no API key needed); choose model (`gemini-4-hydrogen-low`, `gemini-4-hydrogen-medium`, `gemini-helium-medium`, `gemini-helium-high`) and parallel batches.
  - **Claude (`claude`):** uses Claude Code CLI; choose model (`sonnet`, `haiku`, `opus`), parallel batches, and launch `/login` directly via **Open Claude login**.
  - **Open Source — Offline CLIP (default open-source option, zero-shot):** installs `torch` + `transformers` (`requirements-clip.txt`) in the background and labels thumbnails offline with no login or API key. Supports `openai/clip-vit-base-patch32` (fast) and `openai/clip-vit-large-patch14` (higher accuracy), `transformers` 5.x compatibility, and live `files/s` progress.
  - **Open Source — Ollama (local vision LLM):** configures server URL + vision model (`llava`, `moondream`, `qwen2.5vl`, etc.). If Ollama isn't installed yet, clicking **Install Ollama & run** automatically installs Ollama (`winget` / silent installer fallback on Windows, `brew` on macOS, official script on Linux), starts `ollama serve`, pulls the model, and runs background labeling. Includes **`num_ctx: 1024`** tuning (with `num_ctx: 512` retry on HTTP 500) so 4 GB GPUs (e.g. GTX 1650) run stably.
- **Native multi-folder picker:** click **Browse folder** / **Add folder** (native Windows `FolderBrowserDialog`, macOS `osascript`, or Linux `zenity`) or paste paths + **Add**. Build a removable queue of multiple folders, view combined totals, catch **cross-folder duplicates**, and sort everything into one dashboard.
- **Local face recognition (`By person`):** 100% local on CPU using OpenCV **YuNet** (detector) + **SFace** (recognizer). Copies photos into `By Person/Person 1/`, `Person 2/`, etc., shows a **`BY PERSON`** avatar strip on the main view plus a full **By person** tab, lets you **rename** person folders inline (synced to `faces.json` and `faces.csv`), and generates `people_guide.jpg`.
- **Side-by-side duplicate comparison:** finds exact copies (`sha256`) and near-duplicates (perceptual hash + pixel check for screenshots) and places extras in `_Review/duplicates`.
  - Toggle **Show original** in the **Duplicates** modal (or full-size lightbox) to compare **Original kept** vs **Duplicate** side by side with `#ID`, filename, size, dimensions, folder, full path, **Open location**, and **Delete duplicate**.
- **Safe copy-only delete (single, batch multi-select, and folder):**
  - Click **Select** inside any folder (**Categories**, **Duplicates**, or **By person**) to select multiple photos (`Select all` / `Clear all`) and click **Delete selected (N)** to remove specific copies in one batch.
  - In **Duplicates** side-by-side mode, selection checkboxes appear **only** on the **Duplicate** side (and the backend refuses deleting kept original IDs in `dupes` mode).
  - Hover any tile to delete a single copy, or use the trash icon on a card/header to delete a whole copied folder.
  - Protected by path-traversal guards — **only sorted copies inside the output folder are deleted; original source folders are never touched.**
- **Interactive CLI launcher (`run.py`):** prompts for one or more photo folders and an output folder, starts the server, and opens the dashboard pre-filled.
- **100% local privacy:** dashboard listens strictly on `127.0.0.1:8765`. User data, face models, OAuth tokens, config, and logs are gitignored.

---

## Requirements

- **Python 3.9+** (tested on Windows with Python 3.15)
- **At least one labeling backend** (configurable right inside the dashboard's **Connect AI** button):
  - **Offline CLIP** (`requirements-clip.txt`, zero login, ~600 MB one-time model download)
  - **Ollama** (100% local, zero login, auto-installable from the dashboard)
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
git clone https://github.com/Divyansh109/photodekho.git
cd photodekho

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
git clone https://github.com/Divyansh109/photodekho.git
cd photodekho
./setup.sh
./start.sh
```

Preview with synthetic placeholder images:

```bash
./start.sh --demo
```

---

## Using the Dashboard

1. **Connect AI:** click the provider status pill in the top bar (green dot = ready, amber dot = needs setup). Pick **Antigravity**, **Claude**, or **Open Source** (**Offline CLIP** / **Ollama**). Missing CLIP or Ollama dependencies can be installed in the background directly from the modal.
2. **Choose your photos:**
   - **Local folders (1 or multiple):** click **Browse folder** (then **Add folder** for more), or paste paths and click **Add**. Remove any queued folder with its **×** button. Combined photo/video/size counts update live.
   - **Google Photos:** click **Google Photos** → keep **Fast preview mode** checked for speed (or expand **Advanced** to switch to full resolution or custom relay URL) → click **Continue with Google Photos**. Sign in, pick your items, and the pipeline automatically streams, scans, finds duplicates, labels, and builds sorted folders.
3. **Choose output folder:** click **Use default folder** (`<folder> (sorted)` for one folder, or `Sorted Photos` next to the first folder for multiple folders), **Choose another folder**, or type a path.
4. **Start sorting:** runs **Scan → Duplicates → Label → Folders** live while animating photos into folders.
5. **Group by face (`By person`):**
   - Click **Group by face** (or open the **By person** tab).
   - Browse the **By person** avatar strip on the main view or the full grid, click any card to inspect photos full size, click the **pencil** icon to rename `Person N`, or click **People guide** to open `By Person/people_guide.jpg`.
   - Group photos containing multiple people are copied into **each** recognized person's folder.
6. **Compare duplicates:**
   - Open **Duplicates** and toggle **Show original** to view **Original kept** and **Duplicate** side by side with `#ID`, file size, dimensions, folder, full path, and **Open location**.
7. **Delete unwanted copies (single, multi-select, or folder):**
   - Click **Select** inside any folder modal to pick specific photos (`Select all` / `Clear all`) and click **Delete selected (N)**.
   - Or hover a single photo for its trash icon, delete inside the full-size lightbox, or click the trash icon on a folder/person card.
   - Every delete removes **only copies inside the sorted output folder** — originals stay untouched.

---

## Deploying Your Own Google Photos OAuth Relay (Optional)

PhotoDekho ships with a free-tier Cloudflare Worker template in [`cloudflare-worker/`](cloudflare-worker/README.md) that holds your encrypted `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` so users get one-click sign-in without entering credentials. Photos never pass through the Worker. See [cloudflare-worker/README.md](cloudflare-worker/README.md) for deployment steps.

---

## Running Individual Scripts by Hand

Replace `.venv\Scripts\python.exe` with `.venv/bin/python` on macOS/Linux.

| Step | Command |
|---|---|
| Scan 1 or more folders | `.venv\Scripts\python.exe scripts\scan.py "D:\Trip 1" "D:\Trip 2" [--limit 200]` |
| Stream from Google Photos Picker | `.venv\Scripts\python.exe scripts\gphotos.py` |
| Find duplicates | `.venv\Scripts\python.exe scripts\dupes.py` |
| Generate contact sheets | `.venv\Scripts\python.exe scripts\sheets.py` |
| Label with Antigravity / Claude | `.venv\Scripts\python.exe scripts\label_claude.py` |
| Label offline with CLIP | `.venv\Scripts\python.exe scripts\label_local.py --backend clip` |
| Label locally with Ollama | `.venv\Scripts\python.exe scripts\label_local.py --backend ollama` |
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
| `CLIP_MODEL` | `openai/clip-vit-base-patch32` | Hugging Face CLIP model for offline zero-shot sorting |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Local Ollama server URL |
| `OLLAMA_MODEL` | `llava` | Ollama vision model (`llava`, `moondream`, `qwen2.5vl`, etc.) |
| `OLLAMA_NUM_CTX` | `1024` | Ollama context window (prevents VRAM overflow on 4 GB GPUs) |
| `GPHOTOS_RELAY_URL` | built-in relay | Optional custom Cloudflare Worker OAuth relay URL |
| `JEV_KEY` | unset | Optional TypeSafe Jev API key (can also be placed in `.env`) |

> **Antigravity CLI note:** if `~/.gemini/antigravity-cli/settings.json` sets `"modelProvider": "gemini"` without `GEMINI_API_KEY` set, `scripts/label_claude.py` automatically passes a local override (`work/agy_settings_override.json`) with `{"modelProvider": ""}` so it uses your signed-in Antigravity backend without modifying global settings.

> **Ollama 4 GB GPU note:** `llava:latest` (7B) runs reliably with `num_ctx: 1024` on a 4 GB GPU (e.g. GTX 1650, ~16s/photo warm). For faster local sorting on 4 GB VRAM, use **Offline CLIP** or set the Ollama model to `moondream` (~1.7 GB).

---

## Project Structure

```text
dashboard/
  index.html, app.js, app.css, components.css, tokens.css   Web UI (Folders, By person, Duplicates compare, Multi-select delete, Connect AI, Google Photos)
scripts/
  server.py          Local HTTP server & API (127.0.0.1 only)
  gphotos.py         Google Photos Picker API client (PKCE + concurrent streaming + Fast Preview Mode)
  scan.py            Multi-folder inventory, sha256, phash & thumbnails (read-only)
  dupes.py           Exact & near-duplicate detection across all selected folders
  sheets.py          Contact-sheet generator (30 thumbnails/sheet)
  label_claude.py    Headless batch labeler (Antigravity `agy` or Claude `claude`)
  label_local.py     100% local open-source labeler (Offline CLIP or Ollama)
  label_jev.py       Optional Jev API labeler
  apply.py           Copies files into sorted folders + sorted.csv / duplicates.csv
  faces.py           Local YuNet + SFace face clustering + By Person folders
  demo.py            Generates synthetic demo library
cloudflare-worker/
  src/index.js       OAuth PKCE relay Worker (keeps client secret encrypted on Cloudflare)
  wrangler.toml      Worker configuration
  README.md          Deployment & analytics setup guide
run.py               Interactive multi-folder launcher
categories.json      Folder definitions and labeling rules
requirements.txt     Core Python dependencies (pillow, pillow-heif, imagehash, opencv-python-headless)
requirements-clip.txt Optional Offline CLIP dependencies (torch, transformers)
PRIVACY.md           Privacy Policy (including Google Photos Limited Use disclosures)
TERMS.md             Terms of Service
```

---

## API Endpoints (Local Only)

| Endpoint | Purpose |
|---|---|
| `GET /api/state` | Library status, active provider, Ollama/CLIP/CLI/Google Photos readiness, live job log |
| `GET /api/labels` | Live labels written so far during sorting |
| `GET /api/file/<id>` | Serves original photo/video for the lightbox (converts HEIC/TIFF to JPEG) |
| `POST /api/pick` | Opens native folder picker (Windows, macOS, Linux `zenity`) |
| `POST /api/peek` | Counts photos/videos/size and builds previews across 1 or more folders |
| `POST /api/sort` | Runs scan → duplicates → label → apply across selected folders |
| `POST /api/gphotos/start` | Runs one-click Google Photos sign-in → Picker → concurrent stream+scan → dupes → label → apply |
| `POST /api/gphotos/config` | Saves optional custom relay URL or Google Desktop credentials locally |
| `POST /api/gphotos/disconnect` | Clears local Google Photos OAuth token |
| `POST /api/connect` | Saves provider config, runs background setup (CLIP install or Ollama install/pull), optionally runs analysis |
| `POST /api/claude-login` | Opens a terminal window to run `claude` (`/login`) |
| `POST /api/run` | Runs a single step (`scan`, `dupes`, `claude`, `ollama`, `clip`, `faces`, `apply`, `jev`, `estimate`) |
| `POST /api/move` | Moves a file's label to another folder |
| `POST /api/rename-person` | Renames a copied `By Person/<name>` folder and updates `faces.json` / `faces.csv` |
| `POST /api/delete` | Safely deletes **only copies** inside the sorted output folder (`mode`: `photo`, `photos`, or `folder`; blocks path traversal and kept-original deletion in `dupes` mode) |
| `POST /api/categories` | Saves custom folder definitions |
| `POST /api/open` | Opens a folder/file in Explorer/Finder or reveals an original |

---

## Privacy & Safety

- The server binds strictly to `127.0.0.1`.
- Original source folders are strictly read-only — sorting, face grouping, renaming, and deleting operate **only** on copies inside the output folder.
- `dashboard/data/`, `dashboard/peek/`, `work/` (including `work/config.json` and `work/google_photos/`), `models/*.onnx`, `.venv/`, `start.log`, and `.env` are excluded via `.gitignore`.
- Face recognition (`YuNet + SFace`) and local sorting (`Offline CLIP` / `Ollama`) never upload your photos anywhere.
- See [PRIVACY.md](PRIVACY.md) and [TERMS.md](TERMS.md) for full details.

## License

MIT
