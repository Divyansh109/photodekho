"""Label every file using Antigravity CLI (`agy`) or Claude Code (`claude`) headless.

  python scripts/label_claude.py            # all batches (resumes where it stopped)
  python scripts/label_claude.py --only 1   # just the first batch, to test

Prefers Antigravity CLI (`agy`) when installed (uses your signed-in Antigravity
account, no Claude login or API key needed); set LABEL_BACKEND=claude to force
Claude Code. Contact sheets of 30 previews are grouped 3 per batch (about 90 files)
and up to 4 batches run at once. Each batch's answer is saved to
work/labels/claude_NN.json, so the dashboard can show progress and fly those photos
into their folders.
"""
import glob, json, os, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, LABELS, WORK, categories, load, save

SHEETS_PER_BATCH = 3
WORKERS = int(os.environ.get("CLAUDE_WORKERS", 4))


def find_agy():
    p = shutil.which("agy")
    if p:
        return p
    if sys.platform.startswith("win"):
        candidate = os.path.expandvars(r"%LOCALAPPDATA%\agy\bin\agy.exe")
        if os.path.isfile(candidate):
            return candidate
    return None


def agy_settings_override():
    """Avoid GEMINI_API_KEY error when user's global settings.json sets modelProvider='gemini'."""
    if os.environ.get("GEMINI_API_KEY"):
        return None
    settings_path = os.path.expanduser(os.path.join("~", ".gemini", "antigravity-cli", "settings.json"))
    try:
        cfg = json.load(open(settings_path, encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if cfg.get("modelProvider") == "gemini":
        os.makedirs(WORK, exist_ok=True)
        override = os.path.join(WORK, "agy_settings_override.json")
        save(override, {"modelProvider": ""})
        return override
    return None


backend = os.environ.get("LABEL_BACKEND", "").lower().strip()
agy = find_agy() if backend in ("", "agy", "antigravity") else None
claude = shutil.which("claude") if backend in ("", "claude") else None

if backend in ("agy", "antigravity"):
    USE_AGY = True
elif backend == "claude":
    USE_AGY = False
else:
    USE_AGY = bool(agy)

if USE_AGY:
    if not agy:
        sys.exit("The `agy` command was not found. Install Antigravity CLI, or set LABEL_BACKEND=claude.")
    MODEL = os.environ.get("AGY_MODEL", "gemini-4-hydrogen-low")
    AGY_SETTINGS = agy_settings_override()
    CLI_NAME = "Antigravity"
else:
    if not claude:
        sys.exit("Neither `agy` nor `claude` command was found. Install Antigravity or Claude Code, "
                 "or label with Jev under Advanced.")
    MODEL = os.environ.get("CLAUDE_MODEL", "sonnet")
    AGY_SETTINGS = None
    CLI_NAME = "Claude"

sheet_dir = os.path.join(WORK, "sheets")
if not glob.glob(os.path.join(sheet_dir, "sheet_*.jpg")):
    subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "sheets.py")], check=True)
sheets = sorted(glob.glob(os.path.join(sheet_dir, "sheet_*.jpg")))
inv = load(os.path.join(DATA, "inventory.json"))
cats = categories()
os.makedirs(LABELS, exist_ok=True)

folders = "\n".join(f"- {c['key']} ({c['kind']}): {c['rule']}" for c in cats)
batches = [sheets[i:i + SHEETS_PER_BATCH] for i in range(0, len(sheets), SHEETS_PER_BATCH)]
if "--only" in sys.argv:
    batches = batches[:int(sys.argv[sys.argv.index("--only") + 1])]


def ids_in(batch):
    first = int(re.search(r"sheet_(\d+)", batch[0]).group(1)) * 30
    last = (int(re.search(r"sheet_(\d+)", batch[-1]).group(1)) + 1) * 30
    return [str(r["id"]) for r in inv[first:last]]


def run(n, batch):
    out = os.path.join(LABELS, f"claude_{n:02d}.json")
    want = ids_in(batch)
    if os.path.exists(out) and set(want) <= set(load(out, {})):
        return n, len(want), 0.0, "cached"
    read_tool = "read_file" if USE_AGY else "Read"
    prompt = (
        "You sort a camera roll into folders. These are the folders, as key (kind): what goes in it\n"
        f"{folders}\n\n"
        f"Use the {read_tool} tool to look at each of these contact sheet images:\n" + "\n".join(batch) + "\n\n"
        "Each sheet shows up to 30 square previews, each tagged in yellow with a number (its id). "
        "A tag with VIDEO is a video and must get a (video) folder. Every other tile is a photo and must get a "
        "(photo) folder. PNG usually means a screenshot. Give every id you see exactly one folder key from the list.\n\n"
        "Reply with only a JSON object mapping id to folder key, like {\"12\": \"food\", \"13\": \"selfies\"}. No other text.")
    t0, why = time.time(), ""
    for attempt in range(4):  # model sometimes answers early (busy, rate limit): wait and ask again
        if attempt:
            time.sleep(8 * attempt)
        try:
            if USE_AGY:
                cmd = [agy]
                if AGY_SETTINGS:
                    cmd += ["--settings", AGY_SETTINGS]
                cmd += ["--model", MODEL, "--add-dir", WORK, "--no-server",
                        "--disable-slash-commands", "--output-format", "json", "-p", prompt]
            else:
                cmd = [claude, "-p", prompt, "--model", MODEL, "--allowedTools", "Read", "--strict-mcp-config",
                       "--setting-sources", "project", "--no-session-persistence", "--output-format", "json"]
            r = subprocess.run(cmd, cwd=WORK, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=900)
        except subprocess.TimeoutExpired:
            why = "took longer than 15 minutes"
            continue
        try:
            res = json.loads(r.stdout)
        except ValueError:
            res = {"result": r.stdout or r.stderr}
        text = str(res.get("response") if "response" in res else res.get("result", ""))
        m = re.search(r"\{[^{}]*\}", text, re.S)
        try:
            labels = {str(k): v for k, v in json.loads(m.group(0)).items() if str(k) in want} if m else {}
        except ValueError:
            labels = {}
        if len(labels) >= 0.9 * len(want):
            save(out, labels)
            return n, len(labels), res.get("total_cost_usd", 0) or 0, f"{time.time() - t0:.0f}s" + (f", try {attempt + 1}" if attempt else "")
        why = " ".join(text.split())[:160] or (r.stderr or "").strip()[:160] or "empty answer"
        with open(os.path.join(WORK, f"claude_failed_{n:02d}.txt"), "w", encoding="utf-8") as f:  # keep the raw answer for debugging
            f.write(r.stdout or r.stderr or "")
        print(f"  batch {n + 1}: try {attempt + 1} gave no usable labels ({why}), retrying", flush=True)
    raise RuntimeError(f"batch {n + 1} failed after 4 tries: {why}")


print(f"{CLI_NAME} is labelling {len(inv)} files in {len(batches)} batches ({WORKERS} at a time, model {MODEL})...", flush=True)
t0, done, cost, failed = time.time(), 0, 0.0, []
with ThreadPoolExecutor(WORKERS) as ex:
    futs = [ex.submit(run, n, b) for n, b in enumerate(batches)]
    for f in as_completed(futs):
        try:
            n, k, c, how = f.result()
            done += 1
            cost += c
            print(f"PROGRESS {done} {len(batches)}", flush=True)
            print(f"  batch {done}/{len(batches)} done: {k} files ({how})", flush=True)
        except Exception as e:
            failed.append(str(e))
            print(f"  {e}", flush=True)

labelled = set()
for f in glob.glob(os.path.join(LABELS, "*.json")):
    labelled |= set(load(f, {}))
missing = len(inv) - len(labelled & {str(r["id"]) for r in inv})
print(f"Done in {time.time() - t0:.0f}s: {len(inv) - missing} labelled, {missing} missing"
      + (f", {len(failed)} batches failed (run again to retry)" if failed else ""), flush=True)
sys.exit(1 if failed else 0)
