"""Direct YouTube Data API uploader for reviewed GTA clips. No Zapier/n8n/Composio."""
import argparse
import hashlib
import json
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCOPE = ["https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"]
HERE = Path(__file__).resolve().parent
DB = HERE / "gta-data" / "uploads.sqlite3"
SECRETS = HERE / "youtube-oauth-client.json"
TOKEN = HERE / "gta-data" / "youtube-token.json"


def store():
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB)
    conn.execute("CREATE TABLE IF NOT EXISTS uploads ("
                 "file_sha256 TEXT PRIMARY KEY, youtube_id TEXT NOT NULL,"
                 "uploaded_local TEXT NOT NULL, file_path TEXT NOT NULL, title TEXT NOT NULL)")
    conn.commit()
    return conn


def oauth():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError as e:
        raise RuntimeError("Install: python -m pip install google-api-python-client google-auth-oauthlib") from e
    if not SECRETS.exists():
        raise RuntimeError("Missing youtube-oauth-client.json. Create a Google Cloud OAuth Desktop client "
                           "for YOUR YouTube channel, enable YouTube Data API v3, then save the client JSON here.")
    credentials = None
    if TOKEN.exists():
        credentials = Credentials.from_authorized_user_file(str(TOKEN), SCOPE)
        # Force new consent when an earlier upload-only token lacks read-only channel access.
        original_scopes = set(json.loads(TOKEN.read_text(encoding="utf-8")).get("scopes", []))
        if not set(SCOPE).issubset(original_scopes):
            credentials = None
    if credentials and credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    if not credentials or not credentials.valid:
        flow = InstalledAppFlow.from_client_secrets_file(str(SECRETS), scopes=SCOPE)
        credentials = flow.run_local_server(port=0, open_browser=True, prompt="consent")
    TOKEN.parent.mkdir(parents=True, exist_ok=True)
    TOKEN.write_text(credentials.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=credentials, cache_discovery=False)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(4 * 1024 * 1024)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def upload_one(service, file_path, title, description, scheduled_at=None):
    from googleapiclient.http import MediaFileUpload
    from googleapiclient.errors import HttpError
    status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False}
    if scheduled_at:
        status["publishAt"] = scheduled_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    body = {
        "snippet": {"title": title[:100], "description": description[:5000],
                    "categoryId": "20", "defaultLanguage": "en"},
        "status": status,
    }
    media = MediaFileUpload(str(file_path), mimetype="video/mp4",
                            chunksize=8 * 1024 * 1024, resumable=True)
    request = service.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    retries = 0
    while response is None:
        try:
            _, response = request.next_chunk()
        except HttpError as err:
            if err.resp.status in {429, 500, 502, 503, 504} and retries < 5:
                time.sleep(min(60, 2 ** retries))
                retries += 1
                continue
            raise
    return response["id"]


def run(args):
    if not args.confirm_review:
        raise ValueError("Review every clip and its reuse rights before uploading; pass --confirm-review")
    if not (1 <= args.daily_limit <= 10 and args.interval_minutes >= 1):
        raise ValueError("Daily limit must be 1?10 and interval must be positive")
    manifest_path = Path(args.manifest).resolve()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not data.get("authorized_source"):
        raise ValueError("Manifest has no source reuse authorization; publishing blocked")
    if args.schedule and not args.confirm_schedule:
        raise ValueError("Scheduled public releases need --confirm-schedule after review of rights and quality")
    clips = data.get("clips", [])
    if not clips:
        raise ValueError("Manifest contains no clips")
    conn = store()
    local_date = datetime.now().date().isoformat()
    used = conn.execute("SELECT COUNT(*) FROM uploads WHERE substr(uploaded_local,1,10)=?",
                        (local_date,)).fetchone()[0]
    remaining = max(0, args.daily_limit - used)
    if not remaining:
        print("Daily upload cap reached. Nothing uploaded.")
        return
    tasks = []
    seen = set()
    for clip in clips:
        path = Path(clip["file"])
        if not path.is_file() or not path.stat().st_size:
            print(f"Missing clip: {path}")
            continue
        fingerprint = sha256(path)
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        if conn.execute("SELECT 1 FROM uploads WHERE file_sha256=?", (fingerprint,)).fetchone():
            print(f"Skipping already uploaded clip: {path.name}")
            continue
        tasks.append((clip, path, fingerprint))
    if not tasks:
        print("No new clips to upload")
        return
    print(f"Preparing {min(remaining, len(tasks))} private or scheduled YouTube uploads")
    verified = HERE / "gta-data" / "verified-channel.json"
    if not verified.exists():
        raise RuntimeError("Verify the destination channel first with: python verify_youtube.py")
    service = oauth()
    expected_channel = json.loads(verified.read_text(encoding="utf-8"))["channel_id"]
    channels = service.channels().list(part="id,snippet", mine=True).execute().get("items", [])
    actual_ids = [channel["id"] for channel in channels]
    if expected_channel not in actual_ids:
        raise RuntimeError("Authorized account does not match the verified YouTube channel; upload blocked")
    print("VERIFIED_CHANNEL:", next(channel["snippet"]["title"] for channel in channels if channel["id"] == expected_channel))
    for index, (clip, path, fingerprint) in enumerate(tasks[:remaining]):
        title = clip.get("title") or "GTA Gameplay Short"
        title = (title.replace("\n", " ").strip()[:88] + " #Shorts")[:100]
        source = data.get("source", {})
        if not source.get("source_url"):
            description = "Gameplay or local video highlight. Source footage supplied and reviewed by the uploader.\n#Shorts"
        else:
            description = (f"GTA gameplay highlight.\nSource creator: {source.get('creator','Unknown')}"
                           f"\nOriginal video: {source.get('source_url','')}\n"
                           "\n#GTA5 #GTAShorts #GamingShorts")
        when = None
        if args.schedule:
            start = datetime.fromisoformat(args.schedule.replace("Z", "+00:00"))
            if start.tzinfo is None:
                raise ValueError("--schedule requires an ISO-8601 timezone offset, e.g. 2026-11-16T17:00:00+05:00")
            when = start + timedelta(minutes=args.interval_minutes * index)
            if when <= datetime.now(timezone.utc) + timedelta(minutes=20):
                raise ValueError("Scheduled times must be at least 20 minutes ahead")
        print(f"Uploading: {path.name} -> {title}")
        youtube_id = upload_one(service, path, title, description, when)
        conn.execute("INSERT INTO uploads VALUES (?,?,?,?,?)",
                     (fingerprint, youtube_id, datetime.now().astimezone().isoformat(),
                      str(path), title))
        conn.commit()
        print(f"UPLOADED https://youtu.be/{youtube_id} (private or scheduled)")
    print("Finished. Verify uploads and statuses in YouTube Studio.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Upload authorized, reviewed clips to YouTube")
    ap.add_argument("--manifest", required=True, help="Path to generated manifest.json")
    ap.add_argument("--daily-limit", type=int, default=10)
    ap.add_argument("--schedule", help="Future ISO-8601 time (private upload with publishAt)")
    ap.add_argument("--interval-minutes", type=int, default=90)
    ap.add_argument("--confirm-review", action="store_true", help="Confirm clip quality, reuse rights and destination review")
    ap.add_argument("--confirm-schedule", action="store_true",
                    help="I reviewed content, reuse rights, and want scheduled publication")
    try:
        run(ap.parse_args())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
