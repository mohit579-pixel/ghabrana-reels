# Ghabrana Mat 🔦 – automated survival-story reels

Hinglish survival stories, drawn by code, voiced by a free Hindi neural voice, and
published to **Instagram (@ghabrana.mat)**, **YouTube Shorts (Ghabrana Mat)** and the
**Ghabrana Mat Facebook Page** through Buffer.

## How the pipeline works

```
reels/<series>/partN.json   ──push──▶  GitHub Actions (render.yml)
   (story script)                        ffmpeg + edge-tts + make_reel.py
                                              │
                                              ▼
                          published/<series>/partN.mp4  (committed back)
                                              │  raw.githubusercontent.com link
                                              ▼
                     Buffer ──▶ Instagram Reel · YouTube Short · Facebook Reel
```

1. **Write** – Claude writes the next `partN.json` (Roman-Hinglish captions + Devanagari voice lines).
2. **Render** – pushing it triggers `.github/workflows/render.yml`, which renders the
   vertical 1080×1920 reel in the cloud and commits it to `published/`.
3. **Publish** – Claude schedules it on all three platforms with the Buffer connector,
   using the public raw link of the MP4. Nothing to upload by hand.

## Layout

| Path | What |
|---|---|
| `make_reel.py` | Code-drawn reel renderer (HUD clock, word captions, tagline, scenes) |
| `make_video.py` | Long-form 16:9 video maker (AI images + voice) – used for the Roopkund video |
| `reels/metro/partN.json` | Metro Flood series scripts |
| `published/metro/` | Final videos + post captions |
| `scripts/render_missing.py` | Renders any script without a published video |
| `assets/fonts/` | Anton + Inter (SIL Open Font License) |

## Run locally (optional)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # also needs ffmpeg (brew install ffmpeg)
python3 make_reel.py reels/metro/part1.json
python3 scripts/render_missing.py        # render everything not yet published
```

Re-render a part in the cloud: **Actions → Render new reels → Run workflow** and give the script path.
