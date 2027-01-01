"""Google Photos Picker API integration with concurrent download + scan pipeline.

All credentials, OAuth tokens, and downloaded media stay strictly inside
work/google_photos/ (gitignored). Uses only Python stdlib + Pillow + imagehash.

Official API (2025+):
  Scope:     https://www.googleapis.com/auth/photospicker.mediaitems.readonly
  Endpoint:  https://photospicker.googleapis.com/v1
  Download:  GET {baseUrl}=d   (images)   |   GET {baseUrl}=dv   (videos, when READY)
             with header  Authorization: Bearer <access_token>

Pipeline overlaps downloading and processing:
  Downloader pool (6 threads)  -->  queue.Queue  -->  Processor pool (4 threads)
  Each file is hashed (sha256 + phash), thumbnailed (256px + 72px), and queued
  immediately as soon as it finishes downloading — downloads never block processing.
"""
import argparse, base64, hashlib, json, mimetypes, os, queue, re, secrets, shutil, subprocess
import sys, threading, time, urllib.error, urllib.parse, urllib.request, webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer

from PIL import Image, ImageOps
import imagehash

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, IMG, THUMBS, VID, WORK, load, save

GP_DIR = os.path.join(WORK, "google_photos")
CREDS_PATH = os.path.join(GP_DIR, "client_credentials.json")
RELAY_PATH = os.path.join(GP_DIR, "relay.json")
TOKEN_PATH = os.path.join(GP_DIR, "token.json")
MEDIA_ROOT = os.path.join(GP_DIR, "media")
STATE_PATH = os.path.join(GP_DIR, "status.json")

DEFAULT_RELAY_URL = "https://claude-photo-organizer-oauth-relay.div-dixit192.workers.dev"
SCOPE = "https://www.googleapis.com/auth/photospicker.mediaitems.readonly"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
PICKER_API = "https://photospicker.googleapis.com/v1"

EXT_BY_MIME = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/heic": ".heic",
    "image/heif": ".heif",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
    "image/tiff": ".tif",
    "video/mp4": ".mp4",
    "video/quicktime": ".mov",
    "video/webm": ".webm",
    "video/x-msvideo": ".avi",
    "video/3gpp": ".3gp",
}


def _ensure_dirs():
    os.makedirs(GP_DIR, exist_ok=True)
    os.makedirs(MEDIA_ROOT, exist_ok=True)


def save_client_credentials(client_id="", client_secret="", raw_json=""):
    """Accept either (client_id, client_secret) or pasted Google Cloud credentials.json."""
    _ensure_dirs()
    if raw_json and raw_json.strip():
        obj = json.loads(raw_json)
        section = obj.get("installed") or obj.get("web") or obj
        client_id = (section.get("client_id") or "").strip()
        client_secret = (section.get("client_secret") or "").strip()
    client_id = (client_id or "").strip()
    client_secret = (client_secret or "").strip()
    if not client_id or not client_secret:
        raise ValueError("Both Google OAuth Client ID and Client Secret are required.")
    save(CREDS_PATH, {"client_id": client_id, "client_secret": client_secret})
    return {"configured": True, "client_id_hint": _mask_id(client_id)}


def _mask_id(cid):
    if not cid:
        return ""
    if len(cid) <= 16:
        return cid[:4] + "…"
    return cid[:10] + "…" + cid[-12:]


def load_creds():
    c = load(CREDS_PATH, {})
    if c.get("client_id") and c.get("client_secret"):
        return c
    return None


def load_token():
    t = load(TOKEN_PATH, {})
    return t if t.get("access_token") or t.get("refresh_token") else None


def save_relay_url(relay_url):
    _ensure_dirs()
    url = (relay_url or "").strip().rstrip("/")
    if not url:
        if os.path.exists(RELAY_PATH):
            os.remove(RELAY_PATH)
        return {"relay_url": ""}
    if not (url.startswith("https://") or url.startswith("http://127.0.0.1") or url.startswith("http://localhost")):
        raise ValueError("Relay URL must start with https:// (or http://127.0.0.1 for local testing).")
    save(RELAY_PATH, {"relay_url": url})
    return {"relay_url": url}


def load_relay_url():
    env_url = (os.environ.get("GPHOTOS_RELAY_URL") or "").strip().rstrip("/")
    if env_url:
        return env_url
    cfg = load(RELAY_PATH, {})
    saved = (cfg.get("relay_url") or "").strip().rstrip("/")
    if saved:
        return saved
    # Use default public relay unless user explicitly saved local client_credentials.json
    if os.path.exists(CREDS_PATH):
        return ""
    return DEFAULT_RELAY_URL


UA = "ClaudePhotoOrganizer/1.0"


def _get_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_json(url, payload, timeout=30):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": UA},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"OAuth relay error ({e.code}): {detail}")


def status_summary():
    relay_url = load_relay_url()
    creds = load_creds()
    tok = load_token()
    st = load(STATE_PATH, {})
    return {
        "mode": "relay" if relay_url else ("local" if creds else "unconfigured"),
        "relay_url": relay_url,
        "configured": bool(relay_url or creds),
        "connected": bool(tok),
        "client_id_hint": _mask_id(creds["client_id"]) if creds else "",
        "media_dir": MEDIA_ROOT,
        "picker_uri": st.get("picker_uri"),
        "session_id": st.get("session_id"),
        "stage": st.get("stage"),
        "downloaded": st.get("downloaded", 0),
        "processed": st.get("processed", 0),
        "total": st.get("total", 0),
        "skipped": st.get("skipped", 0),
        "auth_url": st.get("auth_url"),
        "error": st.get("error"),
    }


_status_lock = threading.Lock()
_io_lock = threading.Lock()


def _atomic_save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1)
    os.replace(tmp, path)


def _update_status(**kw):
    _ensure_dirs()
    with _status_lock:
        try:
            st = load(STATE_PATH, {}) or {}
        except Exception:
            st = {}
        st.update(kw)
        _atomic_save(STATE_PATH, st)
        return st


def disconnect():
    if os.path.exists(TOKEN_PATH):
        os.remove(TOKEN_PATH)
    _update_status(picker_uri=None, session_id=None, stage=None, auth_url=None, error=None)
    return status_summary()


def _post_form(url, data):
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Google OAuth error ({e.code}): {detail}")


def _refresh_access_token(creds, tok):
    if not tok.get("refresh_token"):
        raise RuntimeError("Google Photos token expired. Please sign in again.")
    relay_url = load_relay_url()
    if relay_url and (tok.get("auth_mode") == "relay" or not creds):
        res = _post_json(f"{relay_url}/token/refresh", {"refresh_token": tok["refresh_token"]})
    else:
        res = _post_form(TOKEN_URL, {
            "client_id": creds["client_id"],
            "client_secret": creds["client_secret"],
            "refresh_token": tok["refresh_token"],
            "grant_type": "refresh_token",
        })
    tok["access_token"] = res["access_token"]
    tok["expires_at"] = time.time() + int(res.get("expires_in", 3600)) - 60
    if res.get("refresh_token"):
        tok["refresh_token"] = res["refresh_token"]
    save(TOKEN_PATH, tok)
    return tok["access_token"]


def get_access_token():
    relay_url = load_relay_url()
    creds = load_creds()
    if not relay_url and not creds:
        raise RuntimeError("Google Photos OAuth is not configured.")
    tok = load_token()
    if not tok:
        raise RuntimeError("Not signed in to Google Photos. Click Sign in with Google first.")
    if tok.get("access_token") and float(tok.get("expires_at", 0)) > time.time():
        return tok["access_token"]
    return _refresh_access_token(creds, tok)


def start_oauth_flow(timeout=180, open_browser=True):
    """RFC 8252 loopback OAuth2 flow with PKCE (S256). Uses Cloudflare Worker relay when configured."""
    relay_url = load_relay_url()
    creds = None if relay_url else load_creds()
    if relay_url:
        rcfg = _get_json(f"{relay_url}/config")
        client_id = (rcfg.get("client_id") or "").strip()
        scope = (rcfg.get("scope") or SCOPE).strip()
        if not client_id:
            raise RuntimeError("OAuth relay did not return a client_id.")
    elif creds:
        client_id = creds["client_id"]
        scope = SCOPE
    else:
        raise ValueError("Set a Cloudflare Worker Relay URL or save your Google OAuth Client ID and Secret first.")

    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    oauth_state = secrets.token_urlsafe(16)
    result = {"code": None, "error": None}
    done_ev = threading.Event()

    class CallbackHandler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(u.query)
            if qs.get("state", [None])[0] != oauth_state:
                result["error"] = "OAuth state mismatch."
            elif "error" in qs:
                result["error"] = qs["error"][0]
            else:
                result["code"] = qs.get("code", [None])[0]
            html = (
                "<!doctype html><html><body style='font-family:system-ui;padding:40px;text-align:center'>"
                f"<h2>{'Google Photos connected!' if result['code'] else 'Sign-in failed'}</h2>"
                "<p>You can close this tab and return to Claude Photo Organizer.</p></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            done_ev.set()

    srv = HTTPServer(("127.0.0.1", 0), CallbackHandler)
    port = srv.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    auth_url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": scope,
        "access_type": "offline",
        "prompt": "consent",
        "state": oauth_state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    _update_status(stage="auth", auth_url=auth_url, error=None)

    t = threading.Thread(target=srv.handle_request, daemon=True)
    t.start()
    if open_browser:
        webbrowser.open(auth_url)

    finished = done_ev.wait(timeout=timeout)
    srv.server_close()
    if not finished:
        _update_status(stage=None, error="Google sign-in timed out.")
        raise RuntimeError("Google sign-in timed out.")
    if result["error"] or not result["code"]:
        msg = result["error"] or "Missing authorization code."
        _update_status(stage=None, error=msg)
        raise RuntimeError(f"Google sign-in failed: {msg}")

    if relay_url:
        tok = _post_json(f"{relay_url}/token/exchange", {
            "code": result["code"],
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
        })
        tok["auth_mode"] = "relay"
    else:
        tok = _post_form(TOKEN_URL, {
            "client_id": creds["client_id"],
            "client_secret": creds["client_secret"],
            "code": result["code"],
            "code_verifier": verifier,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
        })
        tok["auth_mode"] = "local"
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    save(TOKEN_PATH, tok)
    _update_status(stage="connected", auth_url=None, error=None)
    return status_summary()


def _api_request(method, url, token, body=None, timeout=30):
    headers = {"Authorization": f"Bearer {token}", "User-Agent": UA}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Google Photos API error ({e.code}): {detail}")


def create_session(token):
    res = _api_request("POST", f"{PICKER_API}/sessions", token, body={})
    _update_status(session_id=res["id"], picker_uri=res["pickerUri"], stage="picking",
                   downloaded=0, processed=0, total=0, skipped=0, error=None)
    return res


def poll_session(session_id, token, timeout=600, default_interval=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = _api_request("GET", f"{PICKER_API}/sessions/{urllib.parse.quote(session_id)}", token)
        if res.get("mediaItemsSet"):
            return res
        wait_s = default_interval
        pc = res.get("pollingConfig") or {}
        if pc.get("pollInterval"):
            try:
                wait_s = max(1.0, float(str(pc["pollInterval"]).rstrip("s")))
            except ValueError:
                pass
        time.sleep(wait_s)
    raise RuntimeError("Timed out waiting for you to finish selecting photos in Google Photos.")


def list_media_items(session_id, token, page_size=100):
    items = []
    page_token = None
    while True:
        params = {"sessionId": session_id, "pageSize": str(page_size)}
        if page_token:
            params["pageToken"] = page_token
        url = f"{PICKER_API}/mediaItems?" + urllib.parse.urlencode(params)
        res = _api_request("GET", url, token)
        items.extend(res.get("mediaItems") or [])
        page_token = res.get("nextPageToken")
        if not page_token:
            break
    return items


def delete_session(session_id, token):
    try:
        _api_request("DELETE", f"{PICKER_API}/sessions/{urllib.parse.quote(session_id)}", token)
    except Exception:
        pass


def _safe_filename(raw_name, item_id, mime):
    name = os.path.basename((raw_name or "").strip())
    name = re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .")
    ext = os.path.splitext(name)[1].lower()
    if not ext or (ext not in IMG and ext not in VID):
        ext = EXT_BY_MIME.get((mime or "").lower(), mimetypes.guess_extension(mime or "") or ".jpg")
        stem = os.path.splitext(name)[0] if name else f"gphoto_{item_id[:10]}"
        name = stem + ext
    return name


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _square(im, size=256):
    im = im.convert("RGB")
    s = min(im.size)
    left, top = (im.width - s) // 2, (im.height - s) // 2
    return im.crop((left, top, left + s, top + s)).resize((size, size))


def _video_thumb(path, thumb):
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return 0, 0, 0.0
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height:stream_tags=rotate:format=duration", "-of", "json", path],
                       capture_output=True, text=True)
    j = json.loads(r.stdout or "{}")
    s = (j.get("streams") or [{}])[0]
    w, h = s.get("width", 0), s.get("height", 0)
    if str(s.get("tags", {}).get("rotate", "0")) in ("90", "-90", "270"):
        w, h = h, w
    dur = float(j.get("format", {}).get("duration", 0) or 0)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "1" if dur > 2 else "0", "-i", path, "-frames:v", "1",
                    "-vf", "scale=256:256:force_original_aspect_ratio=increase,crop=256:256", thumb])
    return w, h, dur


def _download_one(item, token, dest_dir, used_names, names_lock, fast_mode=True):
    mf = item.get("mediaFile") or {}
    base_url = mf.get("baseUrl")
    mime = (mf.get("mimeType") or "").lower()
    item_id = str(item.get("id") or secrets.token_hex(4))
    is_video = mime.startswith("video/") or item.get("type") == "VIDEO"
    if not base_url:
        return None, "missing baseUrl"

    if fast_mode:
        # Fast Preview Mode: ~80 KB photo preview / ~30 KB video poster frame (50x faster than full =d / =dv!)
        dl_url = base_url + ("=w512-h512" if is_video else "=w1024-h1024")
        raw_stem = os.path.splitext(_safe_filename(mf.get("filename"), item_id, mime))[0]
        raw_name = f"{raw_stem}.jpg"
    elif is_video:
        vmeta = (mf.get("mediaFileMetadata") or {}).get("videoMetadata") or {}
        if vmeta.get("processingStatus") and vmeta["processingStatus"] != "READY":
            return None, f"video not ready ({vmeta['processingStatus']})"
        dl_url = base_url + "=dv"
        raw_name = _safe_filename(mf.get("filename"), item_id, mime)
    else:
        dl_url = base_url + "=d"
        raw_name = _safe_filename(mf.get("filename"), item_id, mime)

    with names_lock:
        name = raw_name
        if name.lower() in used_names:
            b, e = os.path.splitext(raw_name)
            name = f"{b}__{item_id[:6]}{e}"
        used_names.add(name.lower())

    out_path = os.path.join(dest_dir, name)
    tmp_path = out_path + ".part"
    req = urllib.request.Request(dl_url, headers={"Authorization": f"Bearer {token}", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp_path, "wb") as f:
        shutil.copyfileobj(resp, f, length=1 << 20)
    os.replace(tmp_path, out_path)
    return {
        "path": out_path,
        "name": name,
        "ext": os.path.splitext(name)[1].lower(),
        "kind": "video" if is_video else "photo",
        "preview_only": fast_mode,
        "item": item,
    }, None


def _process_one(idx, entry, mini_dir):
    path = entry["path"]
    ext = entry["ext"]
    kind = entry["kind"]
    rec = {
        "id": idx,
        "path": path,
        "name": entry["name"],
        "ext": ext,
        "kind": kind,
        "bytes": os.path.getsize(path),
        "sha256": _sha256(path),
        "source": "google_photos",
    }
    thumb = os.path.join(THUMBS, f"{idx}.jpg")
    try:
        if kind == "video" and not entry.get("preview_only"):
            rec["w"], rec["h"], rec["duration"] = _video_thumb(path, thumb)
            if not os.path.exists(thumb):
                Image.new("RGB", (256, 256), (60, 60, 66)).save(thumb)
        else:
            with Image.open(path) as im:
                rec["w"], rec["h"] = im.size
                im.draft("RGB", (512, 512))
                _square(ImageOps.exif_transpose(im)).save(thumb, quality=80)
        with Image.open(thumb) as t:
            rec["phash"] = str(imagehash.phash(t))
            t.convert("RGB").resize((72, 72)).save(os.path.join(mini_dir, f"{idx}.jpg"), quality=72)
    except Exception as e:
        rec["error"] = str(e)[:200]
        Image.new("RGB", (256, 256), (230, 228, 222)).save(thumb)
        Image.new("RGB", (72, 72), (230, 228, 222)).save(os.path.join(mini_dir, f"{idx}.jpg"))
    ct = entry["item"].get("createTime")
    if ct:
        try:
            from datetime import datetime
            rec["taken"] = int(datetime.fromisoformat(ct.replace("Z", "+00:00")).timestamp())
        except Exception:
            pass
    return rec


def download_and_scan(items, token, session_id="manual", dl_workers=12, proc_workers=6,
                      fast_mode=True, dest_dir=None, log_fn=None, progress_fn=None):
    """Concurrent producer-consumer pipeline: downloads and scans simultaneously.

    Writes dashboard/data/inventory.json, source.json, thumbs/, and mini/ incrementally
    so processing overlaps downloading instead of blocking until all files download.
    """
    log = log_fn or (lambda m: print(m, flush=True))
    total = len(items)
    if not total:
        raise RuntimeError("No photos or videos were selected in Google Photos.")

    safe_sid = re.sub(r"[^a-zA-Z0-9_-]", "", session_id)[:16] or str(int(time.time()))
    dest_dir = dest_dir or os.path.join(MEDIA_ROOT, f"session_{safe_sid}")
    os.makedirs(dest_dir, exist_ok=True)
    mini_dir = os.path.join(DATA, "mini")
    for d in (THUMBS, mini_dir):
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)

    work_q = queue.Queue()
    recs = []
    recs_lock = threading.Lock()
    names_lock = threading.Lock()
    used_names = set()
    counters = {"downloaded": 0, "processed": 0, "skipped": 0, "next_id": 0}
    cnt_lock = threading.Lock()
    stop_sentinel = object()

    def flush_inventory():
        with _io_lock:
            with recs_lock:
                snap = sorted(recs, key=lambda r: r["id"])
            _atomic_save(os.path.join(DATA, "inventory.json"), snap)
            _atomic_save(os.path.join(DATA, "source.json"), {
                "source": f"Google Photos ({len(snap)} items)",
                "sources": [dest_dir],
                "origin": "google_photos",
                "fast_mode": fast_mode,
                "limit": 0,
            })

    def emit():
        with cnt_lock:
            dl, pr, sk = counters["downloaded"], counters["processed"], counters["skipped"]
        _update_status(stage="streaming", downloaded=dl, processed=pr, skipped=sk, total=total)
        if progress_fn:
            progress_fn(pr, total, dl, sk)
        else:
            print(f"PROGRESS {pr} {total}", flush=True)

    def processor_loop():
        while True:
            entry = work_q.get()
            if entry is stop_sentinel:
                work_q.task_done()
                return
            try:
                with cnt_lock:
                    idx = counters["next_id"]
                    counters["next_id"] += 1
                rec = _process_one(idx, entry, mini_dir)
                with recs_lock:
                    recs.append(rec)
                    should_flush = (len(recs) % 5 == 0)
                with cnt_lock:
                    counters["processed"] += 1
                if should_flush:
                    flush_inventory()
                emit()
            except Exception as e:
                log(f"  process warning ({entry.get('name')}): {e}")
                with cnt_lock:
                    counters["skipped"] += 1
                emit()
            finally:
                work_q.task_done()

    def downloader_task(item):
        try:
            entry, err = _download_one(item, token, dest_dir, used_names, names_lock, fast_mode=fast_mode)
            if err or not entry:
                log(f"  skipped item: {err}")
                with cnt_lock:
                    counters["skipped"] += 1
                emit()
                return
            with cnt_lock:
                counters["downloaded"] += 1
            emit()
            work_q.put(entry)  # Hand straight to processor while other downloads continue!
        except Exception as e:
            log(f"  download warning: {e}")
            with cnt_lock:
                counters["skipped"] += 1
            emit()

    mode_label = "Fast Preview Mode (~50x faster)" if fast_mode else "Full Resolution Mode"
    log(f"Streaming {total} items from Google Photos [{mode_label}] ({dl_workers} downloaders + {proc_workers} processors)...")
    _update_status(stage="streaming", downloaded=0, processed=0, skipped=0, total=total)

    proc_threads = [threading.Thread(target=processor_loop, daemon=True) for _ in range(proc_workers)]
    for t in proc_threads:
        t.start()

    with ThreadPoolExecutor(dl_workers) as dl_ex:
        list(dl_ex.map(downloader_task, items))

    for _ in proc_threads:
        work_q.put(stop_sentinel)
    for t in proc_threads:
        t.join()

    flush_inventory()
    _update_status(stage="done", error=None)
    log(f"Done streaming: {counters['processed']} processed, {counters['skipped']} skipped -> {dest_dir}")
    return dest_dir, counters


def main():
    ap = argparse.ArgumentParser(description="Pull selected photos from Google Photos with concurrent scan.")
    ap.add_argument("--workers", type=int, default=6, help="concurrent download threads")
    args = ap.parse_args()

    token = get_access_token()
    session = create_session(token)
    print(f"Open Google Photos Picker: {session['pickerUri']}", flush=True)
    webbrowser.open(session["pickerUri"])
    print("Waiting for you to finish selecting photos/videos in your browser...", flush=True)
    poll_session(session["id"], token)
    items = list_media_items(session["id"], token)
    print(f"Selected {len(items)} items from Google Photos.", flush=True)
    try:
        download_and_scan(items, token, session_id=session["id"], dl_workers=args.workers)
    finally:
        delete_session(session["id"], token)


if __name__ == "__main__":
    main()
