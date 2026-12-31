"""Organize photos by face recognition (100% local using OpenCV YuNet + SFace).

  python scripts/faces.py                         # group faces from the current scan
  python scripts/faces.py --threshold 0.38        # cosine similarity threshold (higher = stricter)
  python scripts/faces.py --min-photos 2          # minimum photos to get its own Person N folder

Reads dashboard/data/inventory.json and copies photos into:
  <sorted_folder>/By Person/Person 1/
  <sorted_folder>/By Person/Person 2/
  ...
  <sorted_folder>/By Person/_Other faces/        (faces seen in fewer than --min-photos photos)
  <sorted_folder>/By Person/_No face detected/   (photos with no detected face)
  <sorted_folder>/By Person/people_guide.jpg     (visual legend showing who each Person N is)
  <sorted_folder>/By Person/faces.csv

Never moves, renames, or deletes original photos.
"""
import argparse, csv, json, os, shutil, sys, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

import cv2

sys.path.insert(0, os.path.dirname(__file__))
from common import DATA, ROOT, WORK, load, save

MODELS_DIR = os.path.join(ROOT, "models")
YUNET = os.path.join(MODELS_DIR, "face_detection_yunet_2023mar.onnx")
SFACE = os.path.join(MODELS_DIR, "face_recognition_sface_2021dec.onnx")
MODEL_URLS = {
    YUNET: "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    SFACE: "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
FACES_WORK = os.path.join(WORK, "faces")
CROPS_DIR = os.path.join(DATA, "face_crops")


def ensure_models():
    os.makedirs(MODELS_DIR, exist_ok=True)
    for path, url in MODEL_URLS.items():
        if os.path.isfile(path) and os.path.getsize(path) > 10000:
            continue
        name = os.path.basename(path)
        print(f"Downloading {name} from OpenCV Zoo (one-time)...", flush=True)
        tmp = path + ".tmp"
        urllib.request.urlretrieve(url, tmp)
        os.replace(tmp, path)


def load_bgr(path, max_side=1280):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        w, h = im.size
        if max(w, h) > max_side:
            scale = max_side / max(w, h)
            im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
        rgb = np.asarray(im)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def save_crop(bgr, face, out_path, size=112):
    h, w = bgr.shape[:2]
    x, y, fw, fh = face[:4]
    cx, cy = x + fw / 2, y + fh / 2
    side = max(fw, fh) * 1.45
    x0 = max(0, int(cx - side / 2))
    y0 = max(0, int(cy - side / 2))
    x1 = min(w, int(cx + side / 2))
    y1 = min(h, int(cy + side / 2))
    crop = bgr[y0:y1, x0:x1]
    if crop.size == 0:
        return False
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    Image.fromarray(rgb).resize((size, size), Image.Resampling.LANCZOS).save(out_path, quality=88)
    return True


def font(size):
    for p in ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf",
              "/System/Library/Fonts/Helvetica.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def build_guide(clusters, all_faces, out_path):
    """Create a labeled contact sheet showing up to 5 sample face crops per Person N."""
    if not clusters:
        return
    cols = 5
    cell = 112
    pad = 12
    label_w = 210
    row_h = cell + pad
    W = label_w + cols * (cell + pad) + pad
    H = len(clusters) * row_h + pad + 44
    sheet = Image.new("RGB", (W, H), (24, 24, 27))
    draw = ImageDraw.Draw(sheet)
    f_title = font(20)
    f_name = font(18)
    f_sub = font(14)

    draw.text((pad + 6, 12), "People Guide  (rename folders in By Person/ as you like)", fill=(244, 244, 245), font=f_title)
    y = 44 + pad // 2
    for label, info in clusters:
        draw.text((pad + 6, y + 26), label, fill=(255, 255, 255), font=f_name)
        draw.text((pad + 6, y + 52), f"{info['photo_count']} photos  ({info['face_count']} faces)", fill=(161, 161, 170), font=f_sub)
        for j, fidx in enumerate(info["sample_indices"][:cols]):
            cp = all_faces[fidx]["crop_path"]
            if os.path.exists(cp):
                im = Image.open(cp).convert("RGB").resize((cell, cell))
                sheet.paste(im, (label_w + j * (cell + pad), y))
        y += row_h
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    sheet.save(out_path, quality=88)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default="", help="output root folder (defaults to <sorted_folder>/By Person)")
    ap.add_argument("--threshold", type=float, default=0.38, help="cosine similarity threshold (0.32-0.50; higher=stricter)")
    ap.add_argument("--min-photos", type=int, default=2, help="min photos to create a dedicated Person N folder")
    ap.add_argument("--score", type=float, default=0.75, help="YuNet face detection confidence threshold")
    ap.add_argument("--min-face", type=int, default=36, help="minimum face size in pixels (on 1280px resized image)")
    ap.add_argument("--dry-run", action="store_true", help="cluster and generate guide without copying photos")
    args = ap.parse_args()

    ensure_models()

    inv = load(os.path.join(DATA, "inventory.json"), [])
    src_info = load(os.path.join(DATA, "source.json"), {})
    if not inv:
        sys.exit("No scanned library found. Run Scan in the dashboard first.")

    src_dirs = src_info.get("sources") or ([src_info["source"]] if src_info.get("source") else [])
    first_src = src_dirs[0] if src_dirs else ""
    default_sorted = (
        os.path.join(os.path.dirname(first_src.rstrip("/\\")), "Sorted Photos")
        if len(src_dirs) > 1
        else first_src.rstrip("/\\") + " (sorted)"
    )
    sorted_root = src_info.get("sorted") or default_sorted
    dest = os.path.expanduser(args.dest) if args.dest else os.path.join(sorted_root, "By Person")
    dest_abs = os.path.abspath(dest)
    for sd in src_dirs:
        if dest_abs.startswith(os.path.abspath(sd) + os.sep) or dest_abs == os.path.abspath(sd):
            sys.exit("Output folder must be outside your original photos folders.")

    photos = [r for r in inv if r.get("kind") == "photo" and "error" not in r and os.path.exists(r["path"])]
    print(f"Scanning {len(photos)} photos for faces (YuNet + SFace, local CPU)...", flush=True)

    detector = cv2.FaceDetectorYN.create(YUNET, "", (320, 320), score_threshold=args.score, nms_threshold=0.3, top_k=5000)
    recognizer = cv2.FaceRecognizerSF.create(SFACE, "")

    shutil.rmtree(CROPS_DIR, ignore_errors=True)
    os.makedirs(CROPS_DIR, exist_ok=True)
    os.makedirs(FACES_WORK, exist_ok=True)

    all_faces = []
    photo_faces = {r["id"]: [] for r in photos}
    for n, r in enumerate(photos, 1):
        try:
            bgr = load_bgr(r["path"], max_side=1280)
        except Exception as e:
            print(f"  skipped {r['name']}: {e}", flush=True)
            continue
        h, w = bgr.shape[:2]
        detector.setInputSize((w, h))
        _, dets = detector.detect(bgr)
        if dets is not None:
            for face in dets:
                fw, fh = float(face[2]), float(face[3])
                if min(fw, fh) < args.min_face:
                    continue
                aligned = recognizer.alignCrop(bgr, face)
                feat = recognizer.feature(aligned).reshape(-1).astype(np.float32)
                norm = np.linalg.norm(feat)
                if norm == 0:
                    continue
                feat /= norm
                fidx = len(all_faces)
                crop_path = os.path.join(CROPS_DIR, f"{fidx}.jpg")
                save_crop(bgr, face, crop_path)
                all_faces.append({
                    "fidx": fidx,
                    "photo_id": r["id"],
                    "name": r["name"],
                    "area": fw * fh,
                    "score": float(face[14]),
                    "crop_path": crop_path,
                    "feat": feat,
                })
                photo_faces[r["id"]].append(fidx)
        if n % 10 == 0 or n == len(photos):
            print(f"PROGRESS {n} {len(photos)}", flush=True)

    print(f"Detected {len(all_faces)} faces across {sum(bool(v) for v in photo_faces.values())}/{len(photos)} photos.", flush=True)

    clusters = []
    other_photo_ids = set()
    no_face_ids = [r["id"] for r in photos if not photo_faces[r["id"]]]

    if len(all_faces) == 1:
        raw_labels = np.array([1])
    elif len(all_faces) > 1:
        embs = np.stack([f["feat"] for f in all_faces], axis=0)
        sim = np.clip(embs @ embs.T, -1.0, 1.0)
        dist = np.clip(1.0 - sim, 0.0, 2.0)
        np.fill_diagonal(dist, 0.0)
        Z = linkage(squareform(dist, checks=False), method="average")
        raw_labels = fcluster(Z, t=(1.0 - args.threshold), criterion="distance")
    else:
        raw_labels = np.array([], dtype=int)

    groups = {}
    for fidx, cid in enumerate(raw_labels):
        groups.setdefault(int(cid), []).append(fidx)

    ranked = []
    for cid, fidxs in groups.items():
        pids = sorted({all_faces[i]["photo_id"] for i in fidxs})
        if len(pids) < args.min_photos:
            other_photo_ids.update(pids)
            continue
        # Rank sample face crops by centrality * size so guide shows clear front-facing portraits
        if len(fidxs) > 1:
            sub = np.stack([all_faces[i]["feat"] for i in fidxs], axis=0)
            avg_sim = (sub @ sub.T).mean(axis=1)
        else:
            avg_sim = np.array([1.0])
        sample_order = [fidxs[k] for k in np.argsort(-avg_sim)]
        ranked.append((len(pids), len(fidxs), pids, fidxs, sample_order))

    ranked.sort(key=lambda x: (-x[0], -x[1]))
    named_clusters = []
    photo_to_people = {r["id"]: [] for r in photos}
    for i, (pcount, fcount, pids, fidxs, sample_order) in enumerate(ranked, 1):
        label = f"Person {i}"
        named_clusters.append((label, {
            "photo_count": pcount,
            "face_count": fcount,
            "photo_ids": pids,
            "sample_indices": sample_order,
        }))
        for pid in pids:
            photo_to_people[pid].append(label)

    # Only put a photo in _Other faces if it isn't already assigned to a named Person N folder
    other_only_ids = sorted(pid for pid in other_photo_ids if not photo_to_people[pid])

    guide_work = os.path.join(FACES_WORK, "people_guide.jpg")
    build_guide(named_clusters, all_faces, guide_work)

    # Save structured metadata for dashboard/tools
    meta = {
        "threshold": args.threshold,
        "min_photos": args.min_photos,
        "total_photos": len(photos),
        "total_faces": len(all_faces),
        "dest": dest,
        "people": [
            {
                "label": lbl,
                "photo_count": info["photo_count"],
                "face_count": info["face_count"],
                "photo_ids": info["photo_ids"],
                "samples": [f"face_crops/{idx}.jpg" for idx in info["sample_indices"][:5]],
            }
            for lbl, info in named_clusters
        ],
        "other_photo_ids": other_only_ids,
        "no_face_ids": no_face_ids,
    }
    save(os.path.join(DATA, "faces.json"), meta)

    print(f"Found {len(named_clusters)} people groups ({len(other_only_ids)} other-face photos, {len(no_face_ids)} no-face photos):", flush=True)
    for lbl, info in named_clusters:
        print(f"  {lbl:14} {info['photo_count']:3d} photos ({info['face_count']} faces)", flush=True)

    if args.dry_run:
        print(f"Dry run complete. Guide saved to: {guide_work}", flush=True)
        return

    os.makedirs(dest, exist_ok=True)
    old_csv = os.path.join(dest, "faces.csv")
    if os.path.exists(old_csv):
        with open(old_csv, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                for folder in [x.strip() for x in row["folders"].split(";") if x.strip()]:
                    p = os.path.join(dest, folder, row["file"])
                    if os.path.isfile(p):
                        os.remove(p)
        for d, _, _ in os.walk(dest, topdown=False):
            if d != dest and not os.listdir(d):
                os.rmdir(d)

    byid = {r["id"]: r for r in photos}
    with open(old_csv, "w", newline="", encoding="utf-8") as fc:
        w = csv.writer(fc)
        w.writerow(["file", "folders", "face_count", "original_path"])
        for r in photos:
            pid = r["id"]
            folders = list(photo_to_people[pid])
            if not folders:
                if pid in other_only_ids:
                    folders = ["_Other faces"]
                else:
                    folders = ["_No face detected"]
            for folder in folders:
                out_dir = os.path.join(dest, folder)
                os.makedirs(out_dir, exist_ok=True)
                target = os.path.join(out_dir, r["name"])
                if not os.path.exists(target):
                    shutil.copy2(r["path"], target)
            w.writerow([r["name"], "; ".join(folders), len(photo_faces[pid]), r["path"]])

    if os.path.exists(guide_work):
        shutil.copy2(guide_work, os.path.join(dest, "people_guide.jpg"))

    print(f"Done! Copies written to: {dest}", flush=True)
    print(f"Visual guide: {os.path.join(dest, 'people_guide.jpg')}", flush=True)


if __name__ == "__main__":
    main()
