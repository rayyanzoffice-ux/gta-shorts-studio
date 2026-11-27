# GTA Shorts Studio — Local AI Gameplay Clipper

Turn authorized GTA or other gaming footage into vertical short-form video candidates using local AI and FFmpeg. A self-hosted, open-source gameplay highlight generator for YouTube Shorts, TikTok and Reels workflows. No paid AI API required.

**MIT licensed · Local-first · Human review before publishing**

## What it does

| Capability | How it works |
|---|---|
| Authorized source ingestion | HTTPS YouTube video URL via yt-dlp, or a local video |
| Highlight detection | Frame sampling and motion scoring, optionally enriched by local Qwen3-VL vision via Ollama |
| Vertical video rendering | FFmpeg H.264/AAC, 9:16 output with a blurred background that preserves the original gameplay |
| Local web dashboard | Source selection, clip count, resolution, vision checks, live job status |
| Job manifests | Timestamps, candidate title, scores and review status |
| Optional YouTube publishing | Your own OAuth credentials, channel verification, explicit review, private upload, duplicate detection and daily cap |
| CLI scheduling | Optional future publish times after explicit review and schedule confirmation |

Single-frame AI scoring is experimental. It cannot reliably prove that an event happened, nor guarantee an engaging clip. No automatic public publishing or monetization guarantee.

## Quick start

Install Python 3.10+, FFmpeg and FFprobe (on PATH). For optional local AI, install Ollama and pull the model:

```sh
ollama pull qwen3-vl:4b-instruct
python -m pip install -r requirements.txt
python gta_dashboard.py
```

Open **http://127.0.0.1:8766** on your own computer. Windows users can run START_GTA_SHORTS.bat instead. This dashboard is designed for localhost only; do not expose it to the Internet.

1. Enter a local video path or an authorized YouTube URL (not both).
2. Confirm that you have reuse rights.
3. Choose clip count, resolution and optional AI vision checks. Zero vision checks uses motion-only selection.
4. Generate candidates, locate the manifest in gta-data, and manually review the output files.
5. Only after reviewing clips and rights, optionally configure YouTube and upload privately.

## Command line

```sh
python gta_vision.py --video gameplay.mp4 --authorized --clips 5 --width 720 --vision-checks 3
python gta_vision.py --url "https://www.youtube.com/watch?v=VIDEO_ID" --authorized --clips 5
python gta_vision.py --help
```

Outputs are saved to gta-data/JOB/ as gta_short_*.mp4 and manifest.json. Clip count is an upper target, not a guarantee. Local vision failures fall back to motion scoring.

## Optional YouTube publishing

Create your own Google Cloud project, enable YouTube Data API v3, configure the OAuth consent screen and download an OAuth **Desktop app** client JSON as youtube-oauth-client.json into the project root. Never commit this file or generated tokens. Then:

```sh
python verify_youtube.py
python gta_youtube_upload.py --manifest gta-data/JOB/manifest.json --confirm-review --daily-limit 10
```

Verify the displayed channel and confirm that the generated videos have the correct rights, content and privacy settings. The uploader checks the verified channel, skips duplicate file hashes and uses a local upload ledger. Google API restrictions and quotas may apply.

The CLI supports --schedule with an ISO-8601 future timestamp including timezone, --interval-minutes and --confirm-schedule; --confirm-review is still required. Scheduling is intentionally unavailable in the web dashboard. Always review YouTube Studio.

## Screenshots and demo

Screenshots use synthetic FFmpeg test footage, not private gameplay or account data.

![Local dashboard showing a completed synthetic clipping job](docs/dashboard.png)

![Rendered 9:16 clip preview generated from synthetic footage](docs/vertical-output.png)

**Verified locally:** five automated unit tests passed; dashboard generated a 30-second H.264 clip at 360x640; rights and review checks rejected unconfirmed requests. Live YouTube download/upload and scheduled publishing were not exercised in this clean release test.

## Testing

```sh
python -m unittest discover -s tests -v
ffmpeg -f lavfi -i testsrc2=size=640x360:rate=30 -t 35 -c:v libx264 -pix_fmt yuv420p demo.mp4
python gta_vision.py --video demo.mp4 --authorized --clips 1 --width 360 --vision-checks 0
```

## Privacy and responsible use

Local processing does not require a paid AI API. YouTube download and optional YouTube uploads do require network access. Use only footage you own or have permission to reuse, follow applicable service terms and avoid uploading repetitive or misleading content. Cropping, subtitles or AI selection alone do not grant rights or guarantee monetization. No real credentials, personal account records, original footage, or runtime jobs belong in the repository.

## Lessons and limitations

- A single frame is not reliable evidence of a complete event; use motion scores as a fallback and review the clip.
- Distributed sampling improves coverage of long videos; temporal separation reduces near-duplicate candidates.
- Preserving the whole gameplay frame is preferable to an aggressive center crop for HUD-heavy games.
- A private-first publishing workflow with a verified destination and explicit approval reduces accidental uploads.
- The current tool has no automatic subtitles, multi-frame narrative verification, or direct TikTok/Instagram upload. These are possible future contributions.

## Contributing

Open an issue describing the problem, platform and reproducible steps (with all credentials and personal data redacted). Pull requests for tests, better clip ranking, accessible UI and additional local processing workflows are welcome.

## License and attribution

MIT; see LICENSE and NOTICE. This standalone project derives from [OpenShorts](https://github.com/mutonby/openshorts) and excludes its commercially licensed cloud directory. GTA is a trademark of its respective owner; this independent project is not affiliated with Rockstar Games, Take-Two or YouTube.

