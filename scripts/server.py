"""The dashboard app.  python scripts/server.py   ->  http://127.0.0.1:8765

Serves dashboard/ plus a small local API so the page can do everything itself:
pick folders, peek at a folder, run the whole sort (scan, duplicates, Claude labels,
build folders) with live progress, edit folders, browse photos at full size, move a
photo to another folder, and open folders in Finder.
Listens on 127.0.0.1 only: nothing is reachable from other computers.
"""
import glob, hashlib, importlib.util, io, json, mimetypes, os, random, re, shutil, subprocess, sys, threading, time, urllib.parse, urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(__file__))
from common import CATEGORIES, DATA, IMG, JEV_OUT, LABELS, ROOT, VID, WORK, load, save
import gphotos

PORT = int(os.environ.get("PORT", 8765))
DASH = os.path.join(ROOT, "dashboard")
PEEK = os.path.join(DASH, "peek")
OVERRIDES = os.path.join(WORK, "overrides.json")
CONFIG_PATH = os.path.join(WORK, "config.json")
SCRIPTS = os.path.join(ROOT, "scripts")
PY = sys.executable
DEFAULT_CONFIG = {
    "provider": "auto",  # "auto" | "agy" | "claude" | "ollama" | "clip"
    "agy_model": "gemini-4-hydrogen-low",
    "claude_model": "sonnet",
    "workers": 4,
    "ollama_host": "http://127.0.0.1:11434",
    "ollama_model": "llava",
    "clip_model": "openai/clip-vit-base-patch32",
}
_ollama_cache = {"ts": 0.0, "host": "", "ok": False, "models": []}
job = {"step": None, "running": False, "log": [], "code": None, "phase": None, "phases": [], "done": 0, "total": 0,
       "started": None, "phase_started": None, "timings": {}}


def has_jev_key():
    if os.environ.get("JEV_KEY") or os.environ.get("TYPESAFE_API_KEY"):
        return True
    env = os.path.join(ROOT, ".env")
    return os.path.exists(env) and bool(re.search(r"^(JEV_KEY|TYPESAFE_API_KEY)=\S", open(env).read(), re.M))


def find_agy():
    p = shutil.which("agy")
    if p:
        return p
    if sys.platform.startswith("win"):
        candidate = os.path.expandvars(r"%LOCALAPPDATA%\agy\bin\agy.exe")
        if os.path.isfile(candidate):
            return candidate
    return None


def parse_sources(args):
    """Accept a single folder string, newline/semicolon-separated string, or a list of folder paths."""
    raw = args.get("sources") if args.get("sources") is not None else args.get("source", "")
    parts = raw if isinstance(raw, list) else re.split(r"[\r\n;]+", str(raw or ""))
    out = []
    for p in parts:
        s = os.path.expanduser(str(p).strip().strip('"').strip("'"))
        if not s:
            continue
        s = os.path.abspath(s)
        if s not in out:
            out.append(s)
    return out


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    saved = load(CONFIG_PATH, {})
    if isinstance(saved, dict):
        cfg.update({k: v for k, v in saved.items() if k in DEFAULT_CONFIG and v is not None})
    return cfg


def save_config(patch):
    cfg = load_config()
    for k, v in patch.items():
        if k in DEFAULT_CONFIG and v is not None:
            cfg[k] = v
    cfg["workers"] = max(1, min(8, int(cfg.get("workers") or 4)))
    cfg["ollama_host"] = str(cfg.get("ollama_host") or "http://127.0.0.1:11434").strip().rstrip("/")
    save(CONFIG_PATH, cfg)
    return cfg


def has_clip():
    return bool(importlib.util.find_spec("torch") and importlib.util.find_spec("transformers"))


def find_ollama():
    p = shutil.which("ollama")
    if p:
        return p
    if sys.platform.startswith("win"):
        for candidate in (
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
            r"C:\Program Files\Ollama\ollama.exe",
        ):
            if os.path.isfile(candidate):
                return candidate
    return None


def wait_for_ollama(host, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        ok, models = ollama_status(host, force=True)
        if ok:
            return True, models
        time.sleep(1.0)
    return False, []


def ollama_status(host=None, force=False):
    cfg = load_config()
    h = (host or cfg.get("ollama_host") or "http://127.0.0.1:11434").rstrip("/")
    now = time.time()
    if not force and _ollama_cache["host"] == h and now - _ollama_cache["ts"] < 4.0:
        return _ollama_cache["ok"], _ollama_cache["models"]
    ok, models = False, []
    try:
        with urllib.request.urlopen(f"{h}/api/tags", timeout=0.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            ok = True
    except Exception:
        pass
    _ollama_cache.update(ts=now, host=h, ok=ok, models=models)
    return ok, models


def provider_env(cfg, force_provider=None):
    env = os.environ.copy()
    prov = force_provider or cfg.get("provider") or "auto"
    if prov in ("agy", "claude"):
        env["LABEL_BACKEND"] = prov
    env["AGY_MODEL"] = str(cfg.get("agy_model") or "gemini-4-hydrogen-low")
    env["CLAUDE_MODEL"] = str(cfg.get("claude_model") or "sonnet")
    env["CLAUDE_WORKERS"] = str(cfg.get("workers") or 4)
    env["OLLAMA_HOST"] = str(cfg.get("ollama_host") or "http://127.0.0.1:11434")
    env["OLLAMA_MODEL"] = str(cfg.get("ollama_model") or "llava")
    env["CLIP_MODEL"] = str(cfg.get("clip_model") or "openai/clip-vit-base-patch32")
    env["PYTHONUTF8"] = "1"
    return env


def resolve_provider(cfg):
    prov = cfg.get("provider") or "auto"
    if prov != "auto":
        return prov
    ok, models = ollama_status()
    if ok and models:
        return "ollama"
    if has_clip():
        return "clip"
    if find_agy():
        return "agy"
    if shutil.which("claude"):
        return "claude"
    return None


def state():
    inv = load(os.path.join(DATA, "inventory.json"), [])
    src = load(os.path.join(DATA, "source.json"), {})
    sources = src.get("sources") or ([src["source"]] if src.get("source") else [])
    claude_files = glob.glob(os.path.join(LABELS, "*.json"))
    faces = load(os.path.join(DATA, "faces.json"), None)
    cfg = load_config()
    agy_ok = bool(find_agy())
    claude_raw_ok = bool(shutil.which("claude"))
    ollama_ok, ollama_models = ollama_status(cfg.get("ollama_host"))
    clip_ok = has_clip()
    active = resolve_provider(cfg)
    return {
        "categories": load(CATEGORIES, []),
        "source": src.get("source"), "sources": sources, "limit": src.get("limit"), "sorted": src.get("sorted"),
        "files": len(inv), "bytes": sum(r["bytes"] for r in inv),
        "steps": {
            "scan": bool(inv),
            "dupes": os.path.exists(os.path.join(DATA, "dupes.json")),
            "label": bool(claude_files) or os.path.exists(JEV_OUT),
            "jev_labels": os.path.exists(JEV_OUT),
            "apply": bool(src.get("sorted")) and os.path.exists(os.path.join(DATA, "labels.json")),
            "faces": faces is not None,
        },
        "faces_count": len(faces.get("people", [])) if faces else 0,
        "jev_key": has_jev_key(),
        "config": cfg,
        "agy_cli": agy_ok,
        "claude_raw_cli": claude_raw_ok,
        "claude_cli": claude_raw_ok or agy_ok,
        "ollama_cli": bool(find_ollama()),
        "ollama_ok": ollama_ok,
        "ollama_models": ollama_models[:12],
        "clip_ok": clip_ok,
        "label_backend": active,
        "gphotos": gphotos.status_summary(),
        "can_pick": sys.platform == "darwin" or sys.platform.startswith("win") or bool(shutil.which("zenity")),
        "overrides": len(load(OVERRIDES, {})),
        "job": {k: job[k] for k in ("step", "running", "code", "phase", "phases", "done", "total", "started", "phase_started", "timings")}
               | {"log": job["log"][-40:], "now": time.time()},
        "platform": sys.platform,
    }


def live_labels():
    """Labels written so far (Claude batches + confident Jev answers), for the live animation."""
    out = {}
    for f in sorted(glob.glob(os.path.join(LABELS, "*.json"))):
        out.update({str(k): v for k, v in load(f, {}).items()})
    for k, v in load(JEV_OUT, {}).items():
        if "key" in v and (v.get("confidence", 0) >= 0.7 or k not in out):
            out[k] = v["key"]
    return out


def clear_library():
    """A new folder (or sample size) means the old labels no longer match."""
    for f in (os.path.join(DATA, "labels.json"), os.path.join(DATA, "dupes.json"), os.path.join(DATA, "faces.json"), JEV_OUT, OVERRIDES):
        if os.path.exists(f):
            os.remove(f)
    for d in (LABELS, os.path.join(WORK, "sheets"), os.path.join(DATA, "face_crops"), os.path.join(WORK, "faces")):
        shutil.rmtree(d, ignore_errors=True)


def categories_fingerprint():
    return hashlib.sha1(open(CATEGORIES, "rb").read()).hexdigest()[:12]


ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def stream(cmd, env=None):
    """Run one command, keep its output for the log, and read PROGRESS lines."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", cwd=ROOT, env=env)
    for line in p.stdout:
        line = ANSI_RE.sub("", line).strip()
        if not line:
            continue
        m = re.match(r"PROGRESS (\d+) (\d+)", line)
        if m:
            job["done"], job["total"] = int(m.group(1)), int(m.group(2))
        else:
            job["log"].append(line)
    return p.wait()


def start_job(step, phases, body):
    if job["running"]:
        raise RuntimeError("Something is already running. Wait for it to finish.")
    now = time.time()
    job.update(step=step, running=True, log=[f"$ {step}"], code=None, phase=None, phases=phases, done=0, total=0,
               started=now, phase_started=now, timings={})
    threading.Thread(target=body, daemon=True).start()


def run_phase(name, cmd, env=None, raw_cmd=False):
    job.update(phase=name, done=0, total=0, phase_started=time.time())
    full = cmd if raw_cmd else ([PY, "-u"] + cmd)
    code = stream(full, env=env)
    job["timings"][name] = round(time.time() - job["phase_started"], 1)
    return code


def label_cmd_for(labeler):
    if labeler == "jev":
        return [os.path.join(SCRIPTS, "label_jev.py")]
    if labeler == "ollama":
        return [os.path.join(SCRIPTS, "label_local.py"), "--backend", "ollama"]
    if labeler == "clip":
        return [os.path.join(SCRIPTS, "label_local.py"), "--backend", "clip"]
    return [os.path.join(SCRIPTS, "label_claude.py")]


def connect_provider(args):
    """Save AI provider settings, run any needed setup in background, and optionally run analysis."""
    provider = (args.get("provider") or "").strip().lower()
    if provider not in ("agy", "claude", "ollama", "clip"):
        raise ValueError("Choose Antigravity, Claude, Ollama, or Offline CLIP.")
    run_analysis = bool(args.get("run_analysis", False))
    force_relabel = bool(args.get("force_relabel", False))

    cfg = save_config({
        "provider": provider,
        "agy_model": args.get("agy_model"),
        "claude_model": args.get("claude_model"),
        "workers": args.get("workers"),
        "ollama_host": args.get("ollama_host"),
        "ollama_model": args.get("ollama_model"),
        "clip_model": args.get("clip_model"),
    })
    env = provider_env(cfg, force_provider=provider)
    setup_cmd = None
    setup_raw = False

    if provider == "agy":
        if not find_agy():
            raise ValueError("Antigravity CLI (agy) was not found on this computer. Install it first or choose Open Source.")
    elif provider == "claude":
        if not shutil.which("claude"):
            raise ValueError("Claude Code (claude) was not found on this computer. Install it from claude.com/claude-code or choose Open Source.")
    elif provider == "ollama":
        ok, models = ollama_status(cfg["ollama_host"], force=True)
        want = cfg["ollama_model"]
        have_model = any(m == want or m.startswith(want + ":") for m in models)
        ollama_bin = find_ollama()
        need_install_ollama = not ok and not ollama_bin
        need_start_ollama = not ok
        need_pull_ollama = not have_model

        if need_install_ollama:
            if sys.platform.startswith("win"):
                if not shutil.which("winget"):
                    # Direct installer fallback runs inside the background thread
                    setup_cmd = None
                else:
                    setup_cmd = [shutil.which("winget"), "install", "--id", "Ollama.Ollama", "-e",
                                 "--accept-package-agreements", "--accept-source-agreements"]
                    setup_raw = True
            elif sys.platform == "darwin":
                brew = shutil.which("brew")
                if not brew:
                    raise ValueError("Homebrew not found. Install Ollama from https://ollama.com/download and try again.")
                setup_cmd = [brew, "install", "ollama"]
                setup_raw = True
            else:
                setup_cmd = ["sh", "-c", "curl -fsSL https://ollama.com/install.sh | sh"]
                setup_raw = True
        elif need_pull_ollama and ollama_bin:
            setup_cmd = [ollama_bin, "pull", want]
            setup_raw = True
    elif provider == "clip":
        if not has_clip():
            req = os.path.join(ROOT, "requirements-clip.txt")
            if not os.path.isfile(req):
                raise ValueError("requirements-clip.txt is missing.")
            setup_cmd = [PY, "-m", "pip", "install", "-r", req]
            setup_raw = True

    has_scan = os.path.exists(os.path.join(DATA, "inventory.json"))
    do_analyze = run_analysis and has_scan
    need_ollama_bg = (provider == "ollama") and (need_install_ollama or need_start_ollama or need_pull_ollama)
    phases = (["setup"] if (setup_cmd or need_ollama_bg) else []) + (["label", "apply"] if do_analyze else [])
    if not phases:
        return {"connected": True, "started_job": False, "state": state()}

    src_info = load(os.path.join(DATA, "source.json"), {})
    dest = src_info.get("sorted") or ""

    def body():
        def fail(code):
            job.update(running=False, code=code)

        if provider == "ollama" and need_ollama_bg:
            job.update(phase="setup", done=0, total=3, phase_started=time.time())
            t0 = time.time()
            # Step 1: Install Ollama if missing
            if need_install_ollama:
                if setup_cmd:
                    job["log"].append("Installing Ollama in background…")
                    if stream(setup_cmd, env=env):
                        return fail(1)
                elif sys.platform.startswith("win"):
                    job["log"].append("Downloading OllamaSetup.exe from ollama.com…")
                    installer = os.path.join(WORK, "OllamaSetup.exe")
                    os.makedirs(WORK, exist_ok=True)
                    try:
                        urllib.request.urlretrieve("https://ollama.com/download/OllamaSetup.exe", installer)
                        job["log"].append("Running silent Ollama installer…")
                        if stream([installer, "/VERYSILENT", "/NORESTART"], env=env):
                            return fail(1)
                    except Exception as e:
                        job["log"].append(f"Failed to install Ollama: {e}")
                        return fail(1)
                    finally:
                        if os.path.exists(installer):
                            try:
                                os.remove(installer)
                            except OSError:
                                pass
            job["done"] = 1

            # Step 2: Ensure Ollama server is running
            ok_now, models_now = ollama_status(cfg["ollama_host"], force=True)
            ob = find_ollama()
            if not ok_now:
                if not ob:
                    job["log"].append("Ollama executable not found after install. Restart the dashboard or install from https://ollama.com.")
                    return fail(1)
                job["log"].append("Starting Ollama server in background…")
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform.startswith("win") else 0
                subprocess.Popen([ob, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 creationflags=flags)
                ok_now, models_now = wait_for_ollama(cfg["ollama_host"], timeout=25)
                if not ok_now:
                    job["log"].append(f"Ollama did not respond at {cfg['ollama_host']} after starting.")
                    return fail(1)
            job["done"] = 2

            # Step 3: Pull requested model if missing
            want = cfg["ollama_model"]
            if not any(m == want or m.startswith(want + ":") for m in models_now):
                if not ob:
                    ob = find_ollama()
                job["log"].append(f"Pulling Ollama model '{want}' (one-time download)…")
                if stream([ob, "pull", want], env=env):
                    return fail(1)
            job["done"] = 3
            job["timings"]["setup"] = round(time.time() - t0, 1)
            _ollama_cache["ts"] = 0.0
        elif setup_cmd:
            job["log"].append(f"Setting up {provider}: {' '.join(setup_cmd)}")
            if run_phase("setup", setup_cmd, env=env, raw_cmd=setup_raw):
                return fail(1)
            _ollama_cache["ts"] = 0.0

        if do_analyze:
            if force_relabel:
                shutil.rmtree(LABELS, ignore_errors=True)
                os.makedirs(LABELS, exist_ok=True)
                save(os.path.join(LABELS, ".categories"), categories_fingerprint())
            if run_phase("label", label_cmd_for(provider), env=env):
                total = len(load(os.path.join(DATA, "inventory.json"), []))
                if not total or len(live_labels()) < 0.95 * total:
                    return fail(1)
                job["log"].append("A few files could not be labelled; they go to the catch-all folders.")
            if run_phase("apply", [os.path.join(SCRIPTS, "apply.py"), dest], env=env):
                return fail(1)
        job.update(running=False, code=0, phase="done")

    start_job("connect", phases, body)
    return {"connected": True, "started_job": True, "state": state()}


def open_claude_login():
    if not shutil.which("claude"):
        raise ValueError("Claude Code (claude) is not installed on this computer.")
    if sys.platform.startswith("win"):
        subprocess.Popen(["cmd", "/c", "start", "Claude Login", "cmd", "/k", "claude"], cwd=ROOT)
    elif sys.platform == "darwin":
        subprocess.Popen(["osascript", "-e", 'tell application "Terminal" to do script "claude"'])
    else:
        raise ValueError("Open a terminal and run: claude   then type /login")
    return {"opened": True}


def sort_all(args):
    sources = parse_sources(args)
    dest = (args.get("dest") or "").strip()
    limit = int(args.get("limit") or 0)
    cfg = load_config()
    raw_labeler = (args.get("labeler") or "").strip().lower()
    if raw_labeler in ("", "auto"):
        labeler = resolve_provider(cfg) or "agy"
    elif raw_labeler == "claude" and cfg.get("provider") in ("agy", "claude", "ollama", "clip"):
        labeler = cfg["provider"]
    else:
        labeler = raw_labeler
    if not sources:
        raise ValueError("Choose at least one folder with your photos first.")
    missing = [s for s in sources if not os.path.isdir(s)]
    if missing:
        raise ValueError(f"Folder not found: {missing[0]}")
    if labeler == "ollama":
        ok, models = ollama_status(cfg.get("ollama_host"))
        if not ok or not models:
            raise ValueError("Ollama isn't ready yet. Click Connect AI in the top bar to set it up.")
    elif labeler == "clip":
        if not has_clip():
            raise ValueError("Offline CLIP isn't installed yet. Click Connect AI in the top bar to install it.")
    elif labeler in ("agy", "claude") and not (find_agy() if labeler == "agy" else (shutil.which("claude") or find_agy())):
        raise ValueError("Connect Antigravity, Claude, or Open Source using the Connect AI button first.")
    elif labeler == "jev" and not has_jev_key():
        raise ValueError("Add JEV_KEY=your-key to a .env file in this folder to use Jev.")
    env = provider_env(cfg, force_provider=labeler if labeler in ("agy", "claude", "ollama", "clip") else None)
    src = load(os.path.join(DATA, "source.json"), {})
    prev_sources = [os.path.abspath(s) for s in (src.get("sources") or ([src["source"]] if src.get("source") else []))]
    have = os.path.exists(os.path.join(DATA, "inventory.json"))
    need_scan = not have or prev_sources != sources or int(src.get("limit") or 0) != limit
    phases = (["scan"] if need_scan else []) + ["dupes", "label", "apply"]

    def body():
        def fail(code):
            job.update(running=False, code=code)
        if need_scan:
            clear_library()
            if run_phase("scan", [os.path.join(SCRIPTS, "scan.py")] + sources + (["--limit", str(limit)] if limit else []), env=env):
                return fail(1)
        if run_phase("dupes", [os.path.join(SCRIPTS, "dupes.py")], env=env):
            return fail(1)
        marker = os.path.join(LABELS, ".categories")
        if load(marker) != categories_fingerprint():  # folders changed since the last labels
            shutil.rmtree(LABELS, ignore_errors=True)
            if os.path.exists(JEV_OUT):
                os.remove(JEV_OUT)
        os.makedirs(LABELS, exist_ok=True)
        save(marker, categories_fingerprint())
        if run_phase("label", label_cmd_for(labeler), env=env):
            total = len(load(os.path.join(DATA, "inventory.json"), []))
            if not total or len(live_labels()) < 0.95 * total:
                return fail(1)
            job["log"].append(f"A few files could not be labelled; they go to the catch-all folders.")
        if run_phase("apply", [os.path.join(SCRIPTS, "apply.py"), dest], env=env):
            return fail(1)
        job.update(running=False, code=0, phase="done")
    start_job("sort", phases, body)


def run_single(step, args):
    scan_sources = parse_sources(args)
    cfg = load_config()
    env = provider_env(cfg)
    cmds = {
        "scan": ["scan.py"] + scan_sources + (["--limit", str(args["limit"])] if args.get("limit") else []),
        "dupes": ["dupes.py"], "estimate": ["label_jev.py", "--estimate"], "jev": ["label_jev.py"],
        "claude": ["label_claude.py"],
        "ollama": ["label_local.py", "--backend", "ollama"],
        "clip": ["label_local.py", "--backend", "clip"],
        "apply": ["apply.py", args.get("dest", "")],
        "faces": ["faces.py"] + (["--threshold", str(args["threshold"])] if args.get("threshold") else [])
                              + (["--min-photos", str(args["min_photos"])] if args.get("min_photos") else []),
    }
    if step not in cmds:
        raise ValueError("unknown step")

    def body():
        if step == "scan":
            clear_library()
        code = run_phase(step, [os.path.join(SCRIPTS, cmds[step][0])] + cmds[step][1:], env=env)
        job.update(running=False, code=code, phase="done" if code == 0 else step)
    start_job(step, [step], body)


def peek(raw_sources):
    """Count what is in one or more folders and make a few tiny previews, right after they are picked."""
    sources = parse_sources({"sources": raw_sources} if isinstance(raw_sources, list) else {"source": raw_sources})
    if not sources:
        raise ValueError("Enter at least one folder path.")
    for s in sources:
        if not os.path.isdir(s):
            raise ValueError(f"That folder does not exist: {s}")
    photos, videos, size, pics, seen = 0, 0, 0, [], set()
    for source in sources:
        for dp, dirs, fs in os.walk(source):
            dirs[:] = [d for d in dirs if not d.startswith(".") and not d.endswith(" (sorted)")]
            for f in fs:
                ext = os.path.splitext(f)[1].lower()
                if f.startswith("._"):
                    continue
                full = os.path.normpath(os.path.join(dp, f))
                key = os.path.normcase(full)
                if key in seen:
                    continue
                if ext in IMG:
                    photos += 1
                    seen.add(key)
                    if ext in (".jpg", ".jpeg", ".png", ".heic", ".webp"):
                        pics.append(full)
                elif ext in VID:
                    videos += 1
                    seen.add(key)
                else:
                    continue
                try:
                    size += os.path.getsize(full)
                except OSError:
                    pass
    shutil.rmtree(PEEK, ignore_errors=True)
    os.makedirs(PEEK)
    from PIL import Image, ImageOps
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except ImportError:
        pass
    out, stamp = [], int(time.time())
    for i, p in enumerate(random.Random(3).sample(pics, min(60, len(pics)))):
        try:
            with Image.open(p) as im:
                im.draft("RGB", (160, 160))
                im = ImageOps.exif_transpose(im).convert("RGB")
                s = min(im.size)
                im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2)).resize((64, 64))
                im.save(os.path.join(PEEK, f"{i}.jpg"), quality=70)
                out.append(f"peek/{i}.jpg?{stamp}")
        except Exception:
            pass
    display = sources[0] if len(sources) == 1 else f"{sources[0]} (+{len(sources) - 1} more)"
    suggested = (
        os.path.join(os.path.dirname(sources[0].rstrip("/\\")), "Sorted Photos")
        if len(sources) > 1
        else sources[0] + " (sorted)"
    )
    return {"source": display, "sources": sources, "photos": photos, "videos": videos, "bytes": size, "previews": out,
            "suggested_dest": suggested}


def rename_person(old_label, new_label):
    """Rename a copied folder inside By Person/ and keep faces.json & faces.csv in sync."""
    import csv as _csv
    old_label = (old_label or "").strip()
    new_label = re.sub(r'[<>:"/\\|?*]+', " ", (new_label or "").strip()).strip(" .")
    if not old_label or not new_label:
        raise ValueError("Enter a valid folder name.")
    if old_label in ("_Other faces", "_No face detected"):
        raise ValueError("That system group cannot be renamed.")
    if old_label == new_label:
        return
    faces_path = os.path.join(DATA, "faces.json")
    meta = load(faces_path)
    if not meta:
        raise ValueError("Run face recognition first.")
    people = meta.get("people", [])
    target = next((p for p in people if p["label"] == old_label), None)
    if not target:
        raise ValueError(f"Person not found: {old_label}")
    if any(p["label"].lower() == new_label.lower() and p is not target for p in people):
        raise ValueError(f'A group named "{new_label}" already exists.')
    dest = meta.get("dest") or ""
    old_dir = os.path.join(dest, old_label)
    new_dir = os.path.join(dest, new_label)
    if os.path.isdir(old_dir):
        if os.path.exists(new_dir):
            raise ValueError(f'Folder "{new_label}" already exists in By Person.')
        os.rename(old_dir, new_dir)
    target["label"] = new_label
    save(faces_path, meta)
    csv_path = os.path.join(dest, "faces.csv")
    if os.path.isfile(csv_path):
        rows = []
        with open(csv_path, encoding="utf-8") as f:
            reader = _csv.DictReader(f)
            fields = reader.fieldnames
            for row in reader:
                parts = [new_label if x.strip() == old_label else x.strip() for x in row["folders"].split(";") if x.strip()]
                row["folders"] = "; ".join(parts)
                rows.append(row)
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = _csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)


def _resolve_inside(root, rel_path):
    """Return absolute path strictly inside root (blocks path traversal and root itself)."""
    root_abs = os.path.abspath(root)
    rel = (rel_path or "").replace("/", os.sep).lstrip(os.sep)
    target = os.path.abspath(os.path.join(root_abs, rel))
    if target == root_abs or os.path.commonpath([root_abs, target]) != root_abs:
        raise ValueError("Invalid path: can only delete inside the sorted output folder.")
    return target


def _safe_remove_file(path):
    if os.path.isfile(path):
        size = os.path.getsize(path)
        os.remove(path)
        return 1, size
    return 0, 0


def _rewrite_csv(path, keep_fn):
    import csv as _csv
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        reader = _csv.DictReader(f)
        fields = reader.fieldnames
        rows = [r for r in reader if keep_fn(r)]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = _csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def _prune_empty_dirs(root, target_dir):
    root_abs = os.path.abspath(root)
    cur = os.path.abspath(target_dir)
    while cur != root_abs and os.path.commonpath([root_abs, cur]) == root_abs:
        if os.path.isdir(cur) and not os.listdir(cur):
            os.rmdir(cur)
            cur = os.path.dirname(cur)
        else:
            break


def delete_sorted(args):
    """Delete ONLY copied files/folders inside the sorted output folder. Originals are NEVER touched."""
    src_info = load(os.path.join(DATA, "source.json"), {})
    sorted_root = src_info.get("sorted")
    if not sorted_root or not os.path.isdir(sorted_root):
        raise ValueError("No sorted output folder found.")

    # Extra guard: make sure sorted_root is never one of the user's source folders
    src_dirs = src_info.get("sources") or ([src_info["source"]] if src_info.get("source") else [])
    for sd in src_dirs:
        if os.path.abspath(sorted_root) == os.path.abspath(sd):
            raise ValueError("Refusing to delete: output folder matches an original source folder.")

    mode = args.get("mode")
    deleted_files, freed_bytes = 0, 0
    sorted_csv = os.path.join(sorted_root, "sorted.csv")
    dupes_csv = os.path.join(sorted_root, "duplicates.csv")
    labels_path = os.path.join(DATA, "labels.json")
    dupes_path = os.path.join(DATA, "dupes.json")
    inv_path = os.path.join(DATA, "inventory.json")
    faces_path = os.path.join(DATA, "faces.json")

    if mode == "photo":
        pid = int(args["id"])
        kind = args.get("kind") or "category"
        folder = args.get("folder") or ""
        inv = load(inv_path, [])
        rec = next((r for r in inv if r["id"] == pid), None)
        if not rec:
            raise ValueError("Photo not found in library.")

        if kind == "person":
            meta = load(faces_path)
            if not meta:
                raise ValueError("No face groups found.")
            dest = meta.get("dest") or os.path.join(sorted_root, "By Person")
            person_dir = _resolve_inside(sorted_root, os.path.join(os.path.relpath(dest, sorted_root), folder))
            target = _resolve_inside(sorted_root, os.path.join(os.path.relpath(person_dir, sorted_root), rec["name"]))
            cnt, b = _safe_remove_file(target)
            deleted_files += cnt
            freed_bytes += b
            _prune_empty_dirs(sorted_root, person_dir)
            if folder == "_Other faces":
                meta["other_photo_ids"] = [i for i in meta.get("other_photo_ids", []) if i != pid]
            elif folder == "_No face detected":
                meta["no_face_ids"] = [i for i in meta.get("no_face_ids", []) if i != pid]
            else:
                for p in meta.get("people", []):
                    if p["label"] == folder:
                        p["photo_ids"] = [i for i in p.get("photo_ids", []) if i != pid]
                        p["photo_count"] = len(p["photo_ids"])
            save(faces_path, meta)
            _rewrite_csv(os.path.join(dest, "faces.csv"),
                         lambda r: not (r["file"] == rec["name"] and folder in [x.strip() for x in r["folders"].split(";")]))
            return {"deleted_files": deleted_files, "freed_bytes": freed_bytes, "state": state()}

        # Category or Duplicates copy inside sorted_root
        rel_dir = "_Review/duplicates" if kind == "dupes" else folder
        folder_abs = _resolve_inside(sorted_root, rel_dir)
        # Match exact copied path via sorted.csv first (handles renamed __id collisions)
        import csv as _csv
        matched_rels = []
        if os.path.isfile(sorted_csv):
            with open(sorted_csv, encoding="utf-8") as f:
                for row in _csv.DictReader(f):
                    if os.path.normcase(os.path.abspath(row["original_path"])) == os.path.normcase(os.path.abspath(rec["path"])):
                        matched_rels.append(row["file"])
        if matched_rels:
            for rel in matched_rels:
                target = _resolve_inside(sorted_root, rel)
                cnt, b = _safe_remove_file(target)
                deleted_files += cnt
                freed_bytes += b
                _prune_empty_dirs(sorted_root, os.path.dirname(target))
        else:
            target = _resolve_inside(sorted_root, os.path.join(rel_dir, rec["name"]))
            cnt, b = _safe_remove_file(target)
            deleted_files += cnt
            freed_bytes += b
            _prune_empty_dirs(sorted_root, folder_abs)

        orig_norm = os.path.normcase(os.path.abspath(rec["path"]))
        _rewrite_csv(sorted_csv, lambda r: os.path.normcase(os.path.abspath(r["original_path"])) != orig_norm)
        _rewrite_csv(dupes_csv, lambda r: os.path.normcase(os.path.abspath(r["duplicate_path"])) != orig_norm)

        dupes = load(dupes_path, [])
        new_dupes = []
        for g in dupes:
            rem = [i for i in g["dupes"] if i != pid]
            if rem:
                g["dupes"] = rem
                new_dupes.append(g)
        save(dupes_path, new_dupes)

        labels = load(labels_path, {})
        labels.pop(str(pid), None)
        save(labels_path, labels)
        save(inv_path, [r for r in inv if r["id"] != pid])
        return {"deleted_files": deleted_files, "freed_bytes": freed_bytes, "state": state()}

    if mode == "photos":
        ids = sorted({int(x) for x in (args.get("ids") or [])})
        if not ids:
            raise ValueError("Select at least one photo to delete.")
        kind = args.get("kind") or "category"
        folder = args.get("folder") or ""
        inv = load(inv_path, [])
        by_id = {r["id"]: r for r in inv}
        targets = [by_id[i] for i in ids if i in by_id]
        if not targets:
            raise ValueError("Selected photos were not found in library.")

        if kind == "person":
            meta = load(faces_path)
            if not meta:
                raise ValueError("No face groups found.")
            dest = meta.get("dest") or os.path.join(sorted_root, "By Person")
            person_dir = _resolve_inside(sorted_root, os.path.join(os.path.relpath(dest, sorted_root), folder))
            del_names = set()
            for rec in targets:
                target = _resolve_inside(sorted_root, os.path.join(os.path.relpath(person_dir, sorted_root), rec["name"]))
                cnt, b = _safe_remove_file(target)
                deleted_files += cnt
                freed_bytes += b
                del_names.add(rec["name"])
            _prune_empty_dirs(sorted_root, person_dir)
            id_set = set(ids)
            if folder == "_Other faces":
                meta["other_photo_ids"] = [i for i in meta.get("other_photo_ids", []) if i not in id_set]
            elif folder == "_No face detected":
                meta["no_face_ids"] = [i for i in meta.get("no_face_ids", []) if i not in id_set]
            else:
                for p in meta.get("people", []):
                    if p["label"] == folder:
                        p["photo_ids"] = [i for i in p.get("photo_ids", []) if i not in id_set]
                        p["photo_count"] = len(p["photo_ids"])
            save(faces_path, meta)
            _rewrite_csv(os.path.join(dest, "faces.csv"),
                         lambda r: not (r["file"] in del_names and folder in [x.strip() for x in r["folders"].split(";")]))
            return {"deleted_files": deleted_files, "freed_bytes": freed_bytes, "state": state()}

        import csv as _csv
        rel_dir = "_Review/duplicates" if kind == "dupes" else folder
        folder_abs = _resolve_inside(sorted_root, rel_dir)
        dupes = load(dupes_path, [])
        if kind == "dupes":
            allowed_dupe_ids = {i for g in dupes for i in g.get("dupes", [])}
            targets = [r for r in targets if r["id"] in allowed_dupe_ids]
            if not targets:
                raise ValueError("Selected photos are not duplicate copies.")
        orig_norms = {os.path.normcase(os.path.abspath(r["path"])) for r in targets}
        id_set = {r["id"] for r in targets}

        matched_rels = []
        if os.path.isfile(sorted_csv):
            with open(sorted_csv, encoding="utf-8") as f:
                for row in _csv.DictReader(f):
                    if os.path.normcase(os.path.abspath(row["original_path"])) in orig_norms:
                        if kind == "dupes":
                            rel_norm = row["file"].replace("\\", "/")
                            if not rel_norm.startswith("_Review/duplicates/"):
                                continue
                        matched_rels.append(row["file"])
        if matched_rels:
            for rel in matched_rels:
                target = _resolve_inside(sorted_root, rel)
                cnt, b = _safe_remove_file(target)
                deleted_files += cnt
                freed_bytes += b
                _prune_empty_dirs(sorted_root, os.path.dirname(target))
        else:
            for rec in targets:
                target = _resolve_inside(sorted_root, os.path.join(rel_dir, rec["name"]))
                cnt, b = _safe_remove_file(target)
                deleted_files += cnt
                freed_bytes += b
            _prune_empty_dirs(sorted_root, folder_abs)

        _rewrite_csv(sorted_csv, lambda r: os.path.normcase(os.path.abspath(r["original_path"])) not in orig_norms)
        _rewrite_csv(dupes_csv, lambda r: os.path.normcase(os.path.abspath(r["duplicate_path"])) not in orig_norms)

        new_dupes = []
        for g in dupes:
            rem = [i for i in g["dupes"] if i not in id_set]
            if rem and g["keep"] not in id_set:
                g["dupes"] = rem
                new_dupes.append(g)
        save(dupes_path, new_dupes)

        labels = load(labels_path, {})
        for pid in id_set:
            labels.pop(str(pid), None)
        save(labels_path, labels)
        save(inv_path, [r for r in inv if r["id"] not in id_set])
        return {"deleted_files": deleted_files, "freed_bytes": freed_bytes, "state": state()}

    if mode == "folder":
        kind = args.get("kind") or "category"
        folder = args.get("folder") or ""
        if not folder:
            raise ValueError("Missing folder name.")

        if kind == "person":
            meta = load(faces_path)
            if not meta:
                raise ValueError("No face groups found.")
            dest = meta.get("dest") or os.path.join(sorted_root, "By Person")
            rel = os.path.join(os.path.relpath(dest, sorted_root), folder)
            target_dir = _resolve_inside(sorted_root, rel)
            if os.path.isdir(target_dir):
                for dp, _, fs in os.walk(target_dir):
                    for fn in fs:
                        deleted_files += 1
                        try:
                            freed_bytes += os.path.getsize(os.path.join(dp, fn))
                        except OSError:
                            pass
                shutil.rmtree(target_dir)
            if folder == "_Other faces":
                meta["other_photo_ids"] = []
            elif folder == "_No face detected":
                meta["no_face_ids"] = []
            else:
                meta["people"] = [p for p in meta.get("people", []) if p["label"] != folder]
            save(faces_path, meta)
            _rewrite_csv(os.path.join(dest, "faces.csv"),
                         lambda r: folder not in [x.strip() for x in r["folders"].split(";")])
            return {"deleted_files": deleted_files, "freed_bytes": freed_bytes, "state": state()}

        rel_dir = "_Review/duplicates" if kind == "dupes" else folder
        target_dir = _resolve_inside(sorted_root, rel_dir)
        removed_ids = set()
        if kind == "dupes":
            dupes = load(dupes_path, [])
            removed_ids = {d for g in dupes for d in g["dupes"]}
            save(dupes_path, [])
            _rewrite_csv(dupes_csv, lambda r: False)
        else:
            cats = load(CATEGORIES, [])
            cat_key = args.get("key")
            if cat_key:
                labels = load(labels_path, {})
                dupes = load(dupes_path, [])
                dupe_ids = {d for g in dupes for d in g["dupes"]}
                removed_ids = {int(k) for k, v in labels.items() if v == cat_key and int(k) not in dupe_ids}

        if os.path.isdir(target_dir):
            for dp, _, fs in os.walk(target_dir):
                for fn in fs:
                    deleted_files += 1
                    try:
                        freed_bytes += os.path.getsize(os.path.join(dp, fn))
                    except OSError:
                        pass
            shutil.rmtree(target_dir)
            _prune_empty_dirs(sorted_root, os.path.dirname(target_dir))

        norm_rel = os.path.normcase(rel_dir.replace("/", os.sep))
        _rewrite_csv(sorted_csv, lambda r: os.path.normcase(r["folder"].replace("/", os.sep)) != norm_rel)

        if removed_ids:
            inv = load(inv_path, [])
            save(inv_path, [r for r in inv if r["id"] not in removed_ids])
            labels = load(labels_path, {})
            for rid in removed_ids:
                labels.pop(str(rid), None)
            save(labels_path, labels)
            if kind != "dupes":
                dupes = load(dupes_path, [])
                new_dupes = []
                for g in dupes:
                    rem = [i for i in g["dupes"] if i not in removed_ids]
                    if rem and g["keep"] not in removed_ids:
                        g["dupes"] = rem
                        new_dupes.append(g)
                save(dupes_path, new_dupes)

        return {"deleted_files": deleted_files, "freed_bytes": freed_bytes, "state": state()}

    raise ValueError("Unknown delete mode.")


def start_gphotos_setup(args):
    """Save Cloudflare Relay URL OR local OAuth credentials, then launch loopback PKCE OAuth flow."""
    mode = (args.get("mode") or "").strip().lower()
    if mode == "relay" or args.get("relay_url"):
        gphotos.save_relay_url(args.get("relay_url", ""))
    else:
        if mode == "local":
            gphotos.save_relay_url("")
        cid = (args.get("client_id") or "").strip()
        csec = (args.get("client_secret") or "").strip()
        raw = (args.get("credentials_json") or "").strip()
        if cid or csec or raw or not gphotos.load_creds():
            if not raw and cid and not csec:
                saved = gphotos.load_creds()
                if saved and saved.get("client_id") == cid:
                    csec = saved["client_secret"]
            gphotos.save_client_credentials(client_id=cid, client_secret=csec, raw_json=raw)
    if args.get("save_only"):
        return gphotos.status_summary()

    def _auth_worker():
        try:
            gphotos.start_oauth_flow(timeout=180, open_browser=True)
        except Exception as e:
            gphotos._update_status(stage=None, error=str(e))

    threading.Thread(target=_auth_worker, daemon=True).start()
    time.sleep(0.25)  # give callback server a moment to populate auth_url
    return gphotos.status_summary()


def start_gphotos_pipeline(args):
    """Single automatic pipeline: (sign in if needed) -> pick -> stream+scan -> dupes -> label -> apply."""
    dest = (args.get("dest") or "").strip()
    if not dest:
        dest = os.path.join(os.path.expanduser("~"), "Pictures", "Google Photos (sorted)")
    cfg = load_config()
    labeler = resolve_provider(cfg) or "agy"
    if labeler == "ollama":
        ok, models = ollama_status(cfg.get("ollama_host"))
        if not ok or not models:
            raise ValueError("Ollama isn't ready yet. Click Connect AI in the top bar first.")
    elif labeler == "clip" and not has_clip():
        raise ValueError("Offline CLIP isn't installed yet. Click Connect AI in the top bar first.")
    elif labeler == "agy" and not find_agy():
        raise ValueError("Connect Antigravity, Claude, or Open Source using Connect AI first.")
    elif labeler == "claude" and not shutil.which("claude"):
        raise ValueError("Claude Code isn't installed. Connect another provider in Connect AI first.")

    need_auth = not bool(gphotos.load_token())
    env = provider_env(cfg, force_provider=labeler)
    phases = (["gphotos_auth"] if need_auth else []) + ["gphotos_pick", "gphotos_stream", "dupes", "label", "apply"]

    def body():
        session = None
        token = None

        def fail(code):
            job.update(running=False, code=code)

        try:
            # 1) Automatically sign in with Google if not already connected
            if need_auth:
                job.update(phase="gphotos_auth", done=0, total=0, phase_started=time.time())
                job["log"].append("Opening Google sign-in in your browser…")
                gphotos.start_oauth_flow(timeout=180, open_browser=True)
                job["log"].append("Google Photos signed in! Opening photo picker automatically…")
                job["timings"]["gphotos_auth"] = round(time.time() - job["phase_started"], 1)

            token = gphotos.get_access_token()

            # 2) Immediately open Google Photos Picker and wait for selection
            job.update(phase="gphotos_pick", done=0, total=0, phase_started=time.time())
            session = gphotos.create_session(token)
            job["log"].append(f"Opened Google Photos Picker: {session['pickerUri']}")
            import webbrowser
            webbrowser.open(session["pickerUri"])
            job["log"].append("Select your photos/albums in Google Photos and click Done…")
            gphotos.poll_session(session["id"], token)
            items = gphotos.list_media_items(session["id"], token)
            job["log"].append(f"Selected {len(items)} items from Google Photos.")
            job["timings"]["gphotos_pick"] = round(time.time() - job["phase_started"], 1)

            # 3) Concurrent download + immediate scan/hash/thumbnail pipeline
            clear_library()
            job.update(phase="gphotos_stream", done=0, total=len(items), phase_started=time.time())

            def on_prog(processed, total, downloaded, skipped):
                job["done"] = processed
                job["total"] = total
                if (processed + downloaded) == 1 or (processed % 10 == 0 and processed > 0) or processed == total:
                    job["log"].append(f"Streamed: {downloaded}/{total} downloaded · {processed}/{total} scanned ({skipped} skipped)")

            gphotos.download_and_scan(
                items, token, session_id=session["id"],
                dl_workers=int(args.get("workers") or 12),
                proc_workers=6,
                fast_mode=not bool(args.get("full_res", False)),
                log_fn=lambda m: job["log"].append(m),
                progress_fn=on_prog,
            )
            job["timings"]["gphotos_stream"] = round(time.time() - job["phase_started"], 1)
        except Exception as e:
            job["log"].append(f"Google Photos error: {e}")
            gphotos._update_status(stage=None, error=str(e))
            return fail(1)
        finally:
            if session and token:
                gphotos.delete_session(session["id"], token)

        # 4) Seamlessly run dupes -> label -> apply
        if run_phase("dupes", [os.path.join(SCRIPTS, "dupes.py")], env=env):
            return fail(1)
        os.makedirs(LABELS, exist_ok=True)
        save(os.path.join(LABELS, ".categories"), categories_fingerprint())
        if run_phase("label", label_cmd_for(labeler), env=env):
            total = len(load(os.path.join(DATA, "inventory.json"), []))
            if not total or len(live_labels()) < 0.95 * total:
                return fail(1)
            job["log"].append("A few files could not be labelled; they go to the catch-all folders.")
        if run_phase("apply", [os.path.join(SCRIPTS, "apply.py"), dest], env=env):
            return fail(1)
        job.update(running=False, code=0, phase="done")

    start_job("sort", phases, body)
    return {"started": True, "dest": dest, "state": state()}


def open_path(path, reveal=False):
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", path] if reveal else ["open", path])
    elif sys.platform.startswith("win"):
        subprocess.run(["explorer", "/select," + path] if reveal else ["explorer", path])
    else:
        subprocess.run(["xdg-open", os.path.dirname(path) if reveal else path])


def pick_folder(prompt):
    """Native folder picker on macOS, Windows, and Linux (zenity), shown in front of the browser."""
    prompt = (prompt or "Choose a photo folder").replace('"', "'").replace("`", "'")[:120]
    if sys.platform == "darwin":
        script = ('tell application (path to frontmost application as text)\n'
                  f'  POSIX path of (choose folder with prompt "{prompt}")\n'
                  'end tell')
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        return r.stdout.strip().rstrip("/") or None
    if sys.platform.startswith("win"):
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$f = New-Object System.Windows.Forms.Form; $f.TopMost = $true; $f.StartPosition = 'CenterScreen'; "
            "$f.Width = 0; $f.Height = 0; $f.ShowInTaskbar = $false; "
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog; "
            f"$d.Description = '{prompt}'; $d.ShowNewFolderButton = $true; "
            "if ($d.ShowDialog($f) -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::WriteLine($d.SelectedPath) }; "
            "$f.Dispose()"
        )
        r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        return r.stdout.strip().rstrip("\\/") or None
    if shutil.which("zenity"):
        r = subprocess.run(["zenity", "--file-selection", "--directory", f"--title={prompt}"],
                           capture_output=True, text=True)
        return r.stdout.strip().rstrip("/") or None
    return None


class H(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        super().__init__(*a, directory=DASH, **k)

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def end_headers(self):
        if self.path.startswith(("/data/", "/peek/")) or self.path.endswith((".js", ".css", ".html")) or self.path == "/":
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/state":
            return self.send_json(state())
        if u.path == "/api/labels":
            return self.send_json(live_labels())
        if u.path == "/api/gphotos/status":
            return self.send_json(gphotos.status_summary())
        m = re.match(r"^/api/file/(\d+)$", u.path)
        if m:
            return self.send_original(int(m.group(1)))
        return super().do_GET()

    def send_original(self, i):
        inv = load(os.path.join(DATA, "inventory.json"), [])
        rec = next((r for r in inv if r["id"] == i), None)
        if not rec or not os.path.exists(rec["path"]):
            return self.send_error(404)
        path = rec["path"]
        if rec["ext"] in (".heic", ".heif", ".tif", ".tiff", ".bmp"):  # browsers can't show these: convert
            from PIL import Image, ImageOps
            try:
                from pillow_heif import register_heif_opener
                register_heif_opener()
            except ImportError:
                pass
            im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
            im.thumbnail((2400, 2400))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=88)
            b = buf.getvalue()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            return self.wfile.write(b)
        size = os.path.getsize(path)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if rec["ext"] == ".mov":
            ctype = "video/mp4"  # most iPhone .mov files play fine as mp4
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                start = int(m.group(1) or 0)
                end = min(int(m.group(2)) if m.group(2) else size - 1, size - 1)
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_POST(self):
        if self.headers.get("Origin") not in (None, f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"):
            return self.send_json({"error": "forbidden"}, 403)  # only this page may call the API
        n = int(self.headers.get("Content-Length", 0) or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        p = urllib.parse.urlparse(self.path).path
        try:
            if p == "/api/sort":
                sort_all(body)
            elif p == "/api/run":
                run_single(body.get("step"), body)
            elif p == "/api/peek":
                return self.send_json(peek(body.get("sources") if body.get("sources") is not None else body.get("source", "")))
            elif p == "/api/categories":
                cats = body["categories"]
                keys = [c["key"] for c in cats]
                if len(keys) != len(set(keys)) or not all(c.get("label") and c.get("kind") in ("photo", "video") for c in cats):
                    raise ValueError("Every folder needs a name.")
                if not any(c["kind"] == "photo" for c in cats) or not any(c["kind"] == "video" for c in cats):
                    raise ValueError("Keep at least one photo folder and one video folder.")
                save(CATEGORIES, cats)
                save(os.path.join(DATA, "categories.json"), cats)
            elif p == "/api/move":
                ov = load(OVERRIDES, {})
                ov[str(body["id"])] = body["key"]
                save(OVERRIDES, ov)
                labels = load(os.path.join(DATA, "labels.json"), {})
                labels[str(body["id"])] = body["key"]
                save(os.path.join(DATA, "labels.json"), labels)
            elif p == "/api/rename-person":
                rename_person(body.get("old_label"), body.get("new_label"))
            elif p == "/api/connect":
                return self.send_json(connect_provider(body))
            elif p == "/api/claude-login":
                return self.send_json(open_claude_login())
            elif p == "/api/gphotos/setup":
                return self.send_json(start_gphotos_setup(body))
            elif p == "/api/gphotos/pick" or p == "/api/gphotos/start":
                return self.send_json(start_gphotos_pipeline(body))
            elif p == "/api/gphotos/disconnect":
                return self.send_json(gphotos.disconnect())
            elif p == "/api/delete":
                return self.send_json(delete_sorted(body))
            elif p == "/api/open":
                src = load(os.path.join(DATA, "source.json"), {})
                if body.get("id") is not None:
                    rec = next(r for r in load(os.path.join(DATA, "inventory.json")) if r["id"] == int(body["id"]))
                    open_path(rec["path"], reveal=True)
                elif src.get("sorted"):
                    folder = body.get("folder")
                    path = os.path.join(src["sorted"], folder) if folder else src["sorted"]
                    if os.path.isfile(path):
                        open_path(path)
                    else:
                        open_path(path if os.path.isdir(path) else src["sorted"])
                else:
                    raise ValueError("Sort first, then the folders can be opened.")
            elif p == "/api/pick":
                return self.send_json({"path": pick_folder(body.get("prompt") or "Choose the folder with your photos")})
            else:
                return self.send_json({"error": "not found"}, 404)
        except Exception as e:
            return self.send_json({"error": str(e)}, 400)
        return self.send_json(state())


if __name__ == "__main__":
    os.makedirs(DATA, exist_ok=True)
    print(f"Claude Photo Organizer running at http://127.0.0.1:{PORT}  (Ctrl+C to stop)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
