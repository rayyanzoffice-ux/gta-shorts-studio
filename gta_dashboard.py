"""Small localhost-only link-to-GTA-clips UI. No external automation services."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs
import html
import json
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parent
STATE = {"status": "idle", "logs": [], "manifest": "", "job": ""}
LOCK = threading.Lock()


def worker(command, name):
    with LOCK:
        STATE.update(status="working", logs=[name], job=name)
    try:
        manifest = ""
        proc = subprocess.Popen(command, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        for line in proc.stdout:
            if line.startswith("COMPLETE "):
                manifest = line.strip()[9:]
            with LOCK:
                STATE["logs"] = (STATE["logs"] + [line.strip().replace(str(ROOT), ".")])[-80:]
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"Process failed with exit code {ret}")
        with LOCK:
            if manifest:
                STATE["manifest"] = str(Path(manifest).relative_to(ROOT))
            STATE["logs"].append("Clip rendering completed")
        with LOCK:
            STATE["status"] = "complete"
            STATE["logs"].append("Job finished")
    except Exception as e:
        with LOCK:
            STATE["status"] = "failed"
            STATE["logs"].append(str(e))


PAGE = r"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GTA Shorts — Local Studio</title>
<style>
*{box-sizing:border-box}body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;background:#101319;color:#f4f5f8;margin:0}
main{max-width:880px;margin:55px auto;padding:0 20px}
h1{font-size:34px;margin:0 0 8px}p{color:#b4bac9;line-height:1.6}
section{background:#1c212d;padding:25px;border:1px solid #353d4a;border-radius:16px;margin:20px 0}
label{display:block;margin-bottom:8px;font-weight:600}input[type=url]{width:100%;padding:14px;border-radius:8px;border:1px solid #586075;background:#0e111a;color:white;font-size:16px}
input[type=checkbox]{width:18px;height:18px;vertical-align:middle;margin-right:9px}button{padding:13px 20px;border:none;border-radius:9px;background:#f43e4d;color:white;font-size:15px;font-weight:700;cursor:pointer;margin-top:16px}
button:disabled{opacity:.5;cursor:default}.secondary{background:#344052}
small{color:#9ca5b7}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:380px;overflow:auto;padding:16px;background:#0e111a;color:#cdd5e1;border-radius:8px}
.status{font-weight:600;color:#e7ba68}a{color:#9fc4ff}
</style></head><body><main>
<h1>GTA Shorts Studio</h1>
<p>One YouTube gameplay link in, candidate vertical clips out. Runs locally with FFmpeg and Ollama vision. No n8n, Zapier or paid AI API.</p>
<section>
<form action="/create" method="POST">
<label for="url">YouTube gameplay link (or local file below)</label>
<input id="url" type="url" name="url" placeholder="https://www.youtube.com/watch?v=...">
<label for="video" style="margin-top:16px">Local video file path</label><input id="video" type="text" name="video" placeholder="C:/Videos/gameplay.mp4" style="width:100%;padding:12px;background:#0e111a;color:white;border:1px solid #586075;border-radius:8px">
<p>Clip count <select name="clips"><option>1</option><option>3</option><option selected>5</option><option>10</option></select> &nbsp; Resolution <select name="width"><option>360</option><option>720</option><option selected>1080</option></select> &nbsp; Vision checks <select name="vision"><option>0</option><option selected>3</option><option>8</option></select></p>
<p><label style="font-weight:400"><input type="checkbox" name="rights" value="yes" required>
I have the creator's permission, a suitable license, or other legal authorization to reuse this footage.</label></p>
<button id="create" type="submit">Find GTA highlights and render clips</button>
<p><small>Produces candidate vertical 9:16 clips. Visual highlight detection is experimental; review every result before public release.</small></p>
</form></section>
<section>
<h2>Publishing</h2>
<p>Upload generated videos <b>privately</b> for review. Google OAuth is needed once, using your own Google Cloud Desktop-app credentials.</p>
<form action="/private-upload" method="POST">
<label style="font-weight:400"><input type="checkbox" name="review" value="yes" required> I reviewed all clips and their reuse rights and want a private upload.</label>
<button class="secondary" type="submit">Upload clips privately to YouTube</button>
</form>
<p><small>Public scheduled uploads are intentionally disabled until your channel OAuth and a review of rights and quality are complete.</small></p>
</section>
<section><h2>Job status: <span id="status" class="status">idle</span></h2>
<pre id="logs">No job started.</pre><p id="manifest"></p>
</section>
<p>Independent open-source project. Not affiliated with Rockstar Games or YouTube.</p>
</main>
<script>
async function refresh(){try{let r=await fetch('/status');let j=await r.json();
document.getElementById('status').textContent=j.status;
document.getElementById('logs').textContent=(j.logs||[]).join('\n')||'No job started.';
document.getElementById('manifest').textContent=j.manifest?'Latest manifest: '+j.manifest:'';
document.querySelectorAll('button').forEach(b=>b.disabled=j.status==='working');
}catch(e){}}
refresh();setInterval(refresh,3000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body, typ="text/html; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") not in ("127.0.0.1:8766", "localhost:8766"):
            return self.reply(403, "Untrusted host")
        if self.path == "/":
            return self.reply(200, PAGE)
        if self.path == "/status":
            with LOCK:
                obj = json.dumps(STATE)
            return self.reply(200, obj, "application/json")
        return self.reply(404, "Not found")

    def do_POST(self):
        if self.path not in ("/create", "/private-upload"):
            return self.reply(404, "Not found")
        origin = self.headers.get("Origin", "")
        if self.headers.get("Host") not in ("127.0.0.1:8766", "localhost:8766") or origin not in ("http://127.0.0.1:8766", "http://localhost:8766"):
            return self.reply(403, "Untrusted origin")
        size = int(self.headers.get("Content-Length", 0))
        if not (0 <= size < 4096) or (self.path == "/create" and size == 0):
            return self.reply(400, "Invalid input")
        fields = parse_qs(self.rfile.read(size).decode("utf-8", "replace"))
        with LOCK:
            if STATE["status"] == "working":
                return self.reply(409, "A job is already running")
        if self.path == "/create":
            url = fields.get("url", [""])[0].strip()
            video = fields.get("video", [""])[0].strip()
            if fields.get("rights", [""])[0] != "yes" or bool(url) == bool(video):
                return self.reply(400, "Confirm rights and provide exactly one source")
            if url and not url.startswith("https://"):
                return self.reply(400, "Use an HTTPS YouTube URL")
            clips = fields.get("clips", ["5"])[0]
            width = fields.get("width", ["1080"])[0]
            vision = fields.get("vision", ["3"])[0]
            if clips not in ("1","3","5","10") or width not in ("360","720","1080") or vision not in ("0","3","8"):
                return self.reply(400, "Invalid clip settings")
            cmd = [sys.executable, "-u", str(ROOT / "gta_vision.py"), "--authorized",
                   "--clips", clips, "--vision-checks", vision, "--vision-timeout", "45", "--width", width]
            cmd += ["--url", url] if url else ["--video", video]
            name = "Generate clips"
        else:
            if fields.get("review", [""])[0] != "yes":
                return self.reply(400, "Review confirmation required")
            with LOCK:
                manifest = STATE.get("manifest")
            if not manifest or not (ROOT / manifest).is_file():
                return self.reply(400, "Generate clips before uploading")
            cmd = [sys.executable, "-u", str(ROOT / "gta_youtube_upload.py"),
                   "--manifest", manifest, "--daily-limit", "10", "--confirm-review"]
            name = "Private YouTube upload"
        with LOCK:
            if STATE["status"] == "working":
                return self.reply(409, "A job is already running")
            STATE["status"] = "working"
            if name == "Generate clips":
                STATE["manifest"] = ""
        threading.Thread(target=worker, args=(cmd, name), daemon=True).start()
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()

    def log_message(self, fmt, *args):
        print(fmt % args, flush=True)


if __name__ == "__main__":
    print("GTA Studio: http://127.0.0.1:8766", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8766), Handler).serve_forever()
