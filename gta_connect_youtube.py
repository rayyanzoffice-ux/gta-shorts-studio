"""Connect YouTube upload scope once and save OAuth token locally."""
from gta_youtube_upload import oauth, TOKEN
print("Opening Google authorization for YouTube uploads...",flush=True)
svc=oauth()
print("YOUTUBE_OAUTH_SUCCESS",TOKEN.exists(),flush=True)
