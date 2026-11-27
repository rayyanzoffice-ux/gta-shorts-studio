"""GTA gameplay highlight preselector. Local models only. Authorized footage only."""
import argparse
import base64
import json
import math
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from uuid import uuid4
from pathlib import Path
from urllib.parse import urlparse

import requests
from PIL import Image, ImageChops, ImageStat

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "gta-data"
MODEL = "qwen3-vl:4b-instruct"
ALLOWED = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be"}


def call(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd[:3]))}: {p.stderr[-1400:]}")
    return p.stdout


def duration(path):
    obj = json.loads(call(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                           "-of", "json", str(path)]))
    return float(obj["format"]["duration"])


def download(url, folder):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED:
        raise ValueError("Use an HTTPS YouTube video URL only")
    folder.mkdir(parents=True, exist_ok=True)
    import yt_dlp
    opts = {
        "format": "bv*[height<=1080]+ba/b[height<=1080]/best",
        "merge_output_format": "mp4", "outtmpl": str(folder / "source.%(ext)s"),
        "noplaylist": True, "restrictfilenames": True, "quiet": True,
        "no_warnings": True, "retries": 3,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if info.get("_type") == "playlist":
            raise ValueError("Playlists are not supported")
        if float(info.get("duration") or 0) > 4 * 3600:
            raise ValueError("Source longer than four hours")
        title = str(info.get("title") or "GTA Gameplay")
        creator = str(info.get("uploader") or "")
        video_id = str(info.get("id") or "source")
        ydl.download([url])
    for p in folder.glob("source.*"):
        if p.suffix.lower() in (".mp4", ".mkv", ".webm", ".mov"):
            return p, {"title": title, "creator": creator, "video_id": video_id, "source_url": url}
    raise RuntimeError("Downloaded video file not found")


def make_frames(path, target, step, max_frames):
    target.mkdir(parents=True, exist_ok=True)
    dur = duration(path)
    step = max(step, dur / max_frames)
    times = [min(dur - 0.1, (i + .5) * step) for i in range(min(max_frames, max(1, int(dur // step))))]
    frames = []
    for i, t in enumerate(times):
        out = target / f"{i:04d}.jpg"
        if not out.exists():
            try:
                call(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.2f}",
                      "-i", str(path), "-frames:v", "1", "-vf", "scale=320:-2",
                      "-q:v", "5", "-y", str(out)])
            except RuntimeError:
                continue
        if out.exists():
            frames.append((t, out))
    return frames


def motion_score(previous, current):
    with Image.open(previous) as a, Image.open(current) as b:
        a = a.convert("L").resize((128, 72))
        b = b.convert("L").resize((128, 72))
        diff = ImageChops.difference(a, b)
        return ImageStat.Stat(diff).mean[0] / 255.0


def vision_score(image_path, timeout):
    prompt = (
        "Analyze this single screenshot from GTA gameplay. Score its potential "
        "as part of an engaging YouTube Shorts highlight. A single frame cannot "
        "prove a stunt or crash happened; do not claim events you cannot see. "
        "Prioritize visible action: collisions, airborne vehicles, police pursuit, "
        "chaos, fighting, exceptional stunts. Return ONLY JSON with keys "
        "'score' (integer 0-10), 'reason' (short factual phrase), and "
        "'hook' (short English video title under 65 characters)."
    )
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = {"model": MODEL, "stream": False, "format": "json",
               "prompt": prompt, "images": [encoded],
               "options": {"temperature": 0.1, "num_predict": 140}}
    try:
        resp = requests.post("http://127.0.0.1:11434/api/generate", json=payload, timeout=timeout)
        resp.raise_for_status()
        raw = resp.json().get("response", "{}")
        value = json.loads(raw)
        return max(0, min(10, int(value.get("score", 0)))), str(value.get("reason", "")), str(value.get("hook", ""))
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        print(f"Vision analysis unavailable for {image_path.name}: {exc}", flush=True)
        return 0, "Unverified motion candidate", ""


def select_candidates(frames, desired, visual_checks, timeout):
    if not frames:
        return []
    scored = []
    for i, (timestamp, pic) in enumerate(frames):
        motion = motion_score(frames[i-1][1], pic) if i else 0
        scored.append({"time": timestamp, "image": pic, "motion": motion, "vision": 0,
                       "reason": "", "hook": ""})
    ranked = sorted(scored, key=lambda r: r["motion"], reverse=True)
    checked = 0
    for row in ranked:
        if checked >= visual_checks:
            break
        if any(abs(row["time"] - other["time"]) < 20 for other in ranked if other.get("checked")):
            continue
        print(f"Local vision check at {row['time']:.0f}s", flush=True)
        v, reason, hook = vision_score(row["image"], timeout)
        row.update({"vision": v, "reason": reason, "hook": hook, "checked": True})
        checked += 1
    for r in scored:
        r["score"] = r["motion"] * 3 + (r["vision"] / 10) * 0.7
    output = []
    for row in sorted(scored, key=lambda r: r["score"], reverse=True):
        if len(output) >= desired:
            break
        if any(abs(row["time"] - prev["time"]) < 28 for prev in output):
            continue
        output.append(row)
    return sorted(output, key=lambda r: r["time"])


def render(path, out, start, length, width=720):
    height = round(width * 16 / 9)
    # Keep complete 16:9 gameplay visible above a softly blurred 9:16 backdrop.
    filtergraph = (f"[0:v]split=2[bg0][fg0];"
                   f"[bg0]scale={width}:{height}:force_original_aspect_ratio=increase,"
                   f"crop={width}:{height},boxblur=18:1[bg];"
                   f"[fg0]scale={width}:{height}:force_original_aspect_ratio=decrease[fg];"
                   f"[bg][fg]overlay=(W-w)/2:(H-h)/2,format=yuv420p[v]")
    call(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{start:.2f}",
          "-i", str(path), "-t", f"{length:.2f}",
          "-filter_complex", filtergraph, "-map", "[v]", "-map", "0:a?",
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "24", "-r", "30",
          "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "-y", str(out)])


def process(args):
    if not args.authorized:
        raise ValueError("Confirm you have permission or a valid license for third-party footage using --authorized")
    if not args.url and not args.video:
        raise ValueError("Supply --url or --video")
    if args.url and args.video:
        raise ValueError("Supply only one source")
    if not (1 <= args.clips <= 20 and 15 <= args.clip_length <= 60 and 1 <= args.scan_step <= 120 and 1 <= args.max_frames <= 500 and 0 <= args.vision_checks <= 100 and 1 <= args.vision_timeout <= 300 and args.width in (360, 540, 720, 1080)):
        raise ValueError("Invalid clip, sampling, vision or resolution settings")
    job = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8]
    folder = DATA / job
    folder.mkdir(parents=True, exist_ok=True)
    if args.url:
        print("Downloading authorized source...", flush=True)
        source, meta = download(args.url, folder)
    else:
        source = Path(args.video).resolve()
        if not source.is_file():
            raise FileNotFoundError(source)
        meta = {"title": source.stem, "creator": "", "source_url": "", "video_id": ""}
    dur = duration(source)
    if dur < 15:
        raise ValueError("Video must contain at least 15 seconds")
    print(f"Sampling gameplay ({dur:.0f}s)...", flush=True)
    frames = make_frames(source, folder / "frames", args.scan_step, args.max_frames)
    chosen = select_candidates(frames, args.clips, args.vision_checks, args.vision_timeout)
    if not chosen:
        raise ValueError("No candidate frames found")
    clips = []
    for i, item in enumerate(chosen, 1):
        start = max(0.0, min(dur - args.clip_length, item["time"] - args.clip_length / 3))
        length = min(args.clip_length, dur - start)
        output = folder / f"gta_short_{i:02d}.mp4"
        print(f"Rendering clip {i}/{len(chosen)} ({start:.0f}-{start+length:.0f}s)", flush=True)
        render(source, output, start, length, args.width)
        hook = item["hook"].strip() or f"GTA Gameplay Highlight #{i}"
        hook = re.sub(r"[\r\n]+", " ", hook).strip()[:80]
        clips.append({"file": str(output), "start": round(start, 2), "length": round(length, 2),
                      "title": hook, "reason": item["reason"], "vision_score": item["vision"],
                      "motion_score": round(item["motion"], 3), "upload_status": "pending_review"})
    manifest = {"source": meta, "authorized_source": bool(args.authorized),
                "created_at": datetime.now(timezone.utc).isoformat(), "clips": clips,
                "note": "Visual highlights are candidates, not guaranteed strong moments. Review rights and quality before posting."}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"COMPLETE {folder / 'manifest.json'}", flush=True)
    return manifest


def parser():
    p = argparse.ArgumentParser(description="GTA local vision Short candidate generator")
    p.add_argument("--url", help="YouTube URL for footage licensed to you")
    p.add_argument("--video", help="Local video file for a test")
    p.add_argument("--authorized", action="store_true", help="I hold reuse rights for this footage")
    p.add_argument("--clips", type=int, default=5)
    p.add_argument("--clip-length", type=int, default=30)
    p.add_argument("--scan-step", type=int, default=20)
    p.add_argument("--max-frames", type=int, default=90)
    p.add_argument("--vision-checks", type=int, default=8)
    p.add_argument("--vision-timeout", type=int, default=240)
    p.add_argument("--width", type=int, default=1080)
    return p


if __name__ == "__main__":
    try:
        process(parser().parse_args())
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr, flush=True)
        sys.exit(1)
