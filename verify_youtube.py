from gta_youtube_upload import oauth
from pathlib import Path
import json
service = oauth()
reply = service.channels().list(part="id,snippet",mine=True).execute()
items = reply.get("items",[])
if not items:
    raise RuntimeError("The authorized Google account has no YouTube channel available")
for channel in items:
    print("CONNECTED_YOUTUBE_CHANNEL:",channel["snippet"]["title"],channel["id"],flush=True)
if len(items)==1:
    Path(__file__).with_name("gta-data").joinpath("verified-channel.json").write_text(json.dumps({"channel_id":items[0]["id"],"channel_name":items[0]["snippet"]["title"]},indent=2),encoding="utf-8")
else:
    print("MULTIPLE CHANNELS: verify selected channel before uploading",flush=True)
