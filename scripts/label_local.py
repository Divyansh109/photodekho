"""Label every photo & video 100% locally with NO login, NO Antigravity, NO Claude, NO API key.

  python scripts/label_local.py --backend ollama   # local Ollama vision model (zero extra pip packages)
  python scripts/label_local.py --backend clip     # offline zero-shot CLIP (pip install -r requirements-clip.txt)

Writes incremental JSON batches to work/labels/local_NN.json so the dashboard animates live.
Originals are never touched (only reads the small 256px thumbnails in dashboard/data/thumbs/).
"""
import argparse, base64, json, os, re, sys, time, urllib.error, urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, LABELS, THUMBS, categories, load, save

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llava")
CLIP_MODEL = os.environ.get("CLIP_MODEL", "openai/clip-vit-base-patch32")


def pick_ollama_model(preferred):
    try:
        with urllib.request.urlopen(f"{OLLAMA_HOST}/api/tags", timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        sys.exit(f"Could not reach Ollama at {OLLAMA_HOST} ({e}). Install Ollama from https://ollama.com and run: ollama pull {preferred}")
    models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    if not models:
        sys.exit(f"Ollama is running, but no models are pulled yet. Run: ollama pull {preferred}")
    for m in models:
        if m == preferred or m.startswith(preferred + ":"):
            return m
    # Prefer a known vision-capable model if user has one installed
    for hint in ("qwen2.5vl", "qwen2.5-vl", "llama3.2-vision", "llava", "moondream", "gemma3", "minicpm-v"):
        for m in models:
            if hint in m.lower():
                return m
    return preferred


def ask_ollama(model, thumb_path, valid_cats):
    with open(thumb_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    valid_keys = [c["key"] for c in valid_cats]
    rules = "\n".join(f"- {c['key']}: {c['label']} — {c['rule']}" for c in valid_cats)
    prompt = (
        "Classify this image into EXACTLY ONE category key from this list:\n"
        f"{rules}\n\n"
        "Reply with ONLY a JSON object like {\"key\": \"food\"}. No other text."
    )
    # Keep num_ctx small (1024) so 4 GB GPUs (e.g. GTX 1650) don't crash llama-server with 0xc0000409
    num_ctx = int(os.environ.get("OLLAMA_NUM_CTX", 1024))
    last_err = None
    for attempt, ctx in enumerate((num_ctx, 512)):
        payload = {
            "model": model,
            "stream": False,
            "keep_alive": "10m",
            "messages": [{"role": "user", "content": prompt, "images": [b64]}],
            "options": {"temperature": 0, "num_ctx": ctx, "num_predict": 32},
        }
        req = urllib.request.Request(
            f"{OLLAMA_HOST}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                res = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as e:
            last_err = e
            if attempt == 0 and e.code >= 500:
                time.sleep(2)
                continue
            raise
    else:
        raise last_err
    text = (res.get("message") or {}).get("content", "")
    try:
        obj = json.loads(text)
        key = str(obj.get("key", "")).strip()
        if key in valid_keys:
            return key
    except ValueError:
        pass
    m = re.search(r'"key"\s*:\s*"([^"]+)"', text)
    if m and m.group(1) in valid_keys:
        return m.group(1)
    low = text.lower()
    for k in valid_keys:
        if re.search(rf"\b{re.escape(k.lower())}\b", low):
            return k
    return valid_cats[-1]["key"]


def run_ollama(inv, cats):
    model = pick_ollama_model(OLLAMA_MODEL)
    print(f"Ollama ({model}) is labelling {len(inv)} files locally...", flush=True)
    by_kind = {
        "photo": [c for c in cats if c["kind"] == "photo"],
        "video": [c for c in cats if c["kind"] == "video"],
    }
    os.makedirs(LABELS, exist_ok=True)
    existing = {}
    for fn in os.listdir(LABELS):
        if fn.startswith("local_") and fn.endswith(".json"):
            existing.update(load(os.path.join(LABELS, fn), {}))

    chunk, chunk_idx = {}, 0
    done = 0
    t0 = time.time()
    for r in inv:
        sid = str(r["id"])
        if sid in existing:
            done += 1
            continue
        thumb = os.path.join(THUMBS, f"{r['id']}.jpg")
        kind_cats = by_kind[r["kind"]]
        if not os.path.exists(thumb):
            key = kind_cats[-1]["key"]
        else:
            try:
                key = ask_ollama(model, thumb, kind_cats)
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="replace")[:200]
                sys.exit(f"Ollama error ({e.code}) with model '{model}': {body}")
            except Exception as e:
                print(f"  warning: {r['name']} failed ({e}); using catch-all", flush=True)
                key = kind_cats[-1]["key"]
        chunk[sid] = key
        done += 1
        if len(chunk) >= 10 or done == len(inv):
            save(os.path.join(LABELS, f"local_{chunk_idx:03d}.json"), chunk)
            chunk = {}
            chunk_idx += 1
        print(f"PROGRESS {done} {len(inv)}", flush=True)
    print(f"Done in {time.time() - t0:.0f}s: {done} labelled locally with Ollama ({model}).", flush=True)


def run_clip(inv, cats):
    try:
        import torch
        from PIL import Image
        from transformers import CLIPModel, CLIPProcessor
    except ImportError:
        sys.exit(
            "Local CLIP requires PyTorch and Transformers.\n"
            "Install them once with: pip install -r requirements-clip.txt\n"
            "Or use --backend ollama (zero extra Python packages)."
        )

    device = "cuda" if torch.cuda.is_available() else ("mps" if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available() else "cpu")
    print(f"Loading local CLIP model {CLIP_MODEL} on {device} (first run downloads ~600 MB)...", flush=True)
    processor = CLIPProcessor.from_pretrained(CLIP_MODEL)
    model = CLIPModel.from_pretrained(CLIP_MODEL).to(device)
    model.eval()

    def to_tensor(out):
        if hasattr(out, "norm"):
            return out
        if hasattr(out, "pooler_output") and out.pooler_output is not None:
            return out.pooler_output
        return out[0]

    os.makedirs(LABELS, exist_ok=True)
    t0 = time.time()
    done = 0
    chunk_idx = 0
    batch_size = 32 if device == "cuda" else 16

    for kind in ("photo", "video"):
        subset = [r for r in inv if r["kind"] == kind]
        if not subset:
            continue
        kind_cats = [c for c in cats if c["kind"] == kind]
        prompts = [f"a {'video frame' if kind == 'video' else 'photo'} of {c['label']}: {c['rule']}" for c in kind_cats]
        keys = [c["key"] for c in kind_cats]

        with torch.no_grad():
            text_inputs = processor(text=prompts, return_tensors="pt", padding=True, truncation=True).to(device)
            text_embeds = to_tensor(model.get_text_features(**text_inputs))
            text_embeds = text_embeds / text_embeds.norm(p=2, dim=-1, keepdim=True)

        for start in range(0, len(subset), batch_size):
            batch = subset[start:start + batch_size]
            imgs, valid_recs = [], []
            chunk = {}
            for r in batch:
                tp = os.path.join(THUMBS, f"{r['id']}.jpg")
                if not os.path.exists(tp):
                    chunk[str(r["id"])] = keys[-1]
                    continue
                try:
                    imgs.append(Image.open(tp).convert("RGB"))
                    valid_recs.append(r)
                except Exception:
                    chunk[str(r["id"])] = keys[-1]

            if imgs:
                with torch.no_grad():
                    img_inputs = processor(images=imgs, return_tensors="pt").to(device)
                    img_embeds = to_tensor(model.get_image_features(**img_inputs))
                    img_embeds = img_embeds / img_embeds.norm(p=2, dim=-1, keepdim=True)
                    sims = (img_embeds @ text_embeds.T).cpu().tolist()
                for r, row in zip(valid_recs, sims):
                    best = max(range(len(keys)), key=lambda idx: row[idx])
                    chunk[str(r["id"])] = keys[best]

            save(os.path.join(LABELS, f"local_{chunk_idx:03d}.json"), chunk)
            chunk_idx += 1
            done += len(batch)
            rate = done / max(0.1, time.time() - t0)
            print(f"PROGRESS {done} {len(inv)}", flush=True)
            if done % 64 == 0 or done == len(inv):
                print(f"  CLIP: {done}/{len(inv)} labelled ({rate:.1f} files/s)", flush=True)

    print(f"Done in {time.time() - t0:.0f}s: {done} labelled locally with CLIP ({CLIP_MODEL}).", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=("ollama", "clip"), default="ollama",
                    help="open-source local backend (default: ollama)")
    args = ap.parse_args()

    inv = load(os.path.join(DATA, "inventory.json"), [])
    if not inv:
        sys.exit("No scanned library found. Run scan first.")
    cats = categories()

    if args.backend == "ollama":
        run_ollama(inv, cats)
    else:
        run_clip(inv, cats)


if __name__ == "__main__":
    main()
