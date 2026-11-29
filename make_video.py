#!/usr/bin/env python3
"""
Faceless Studio - turns a script.json into a finished YouTube video, 3 Shorts,
a thumbnail and upload text.

Usage:
    python3 make_video.py projects/roopkund            # real run (free by default)
    python3 make_video.py projects/roopkund --dry-run  # test run, no API calls

Own voice: put voice/scene_01.mp3, scene_02.mp3 ... in the project folder and
they are used instead of AI voice. Same for images/scene_01.png etc.
Music: put any royalty-free track at assets/music.mp3 (e.g. YouTube Audio Library).
"""
import argparse, base64, json, os, subprocess, sys, textwrap
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FONT_DIR = ROOT / "assets" / "fonts"
FONT = FONT_DIR / "Anton-Regular.ttf"
MUSIC = ROOT / "assets" / "music.mp3"
W, H, FPS = 1920, 1080, 30


# ---------------------------------------------------------------- helpers
def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


def run(cmd, cwd=None):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-2000:])
        raise SystemExit(f"ffmpeg failed: {' '.join(map(str, cmd[:6]))} ...")


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True)
    return float(out.stdout.strip())


def api_headers():
    return {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}


# ---------------------------------------------------------------- voice
# VOICE_PROVIDER in .env: edge (free, default) | elevenlabs | openai
def make_voice(text, out, cfg, dry):
    if out.exists():
        return
    provider = os.environ.get("VOICE_PROVIDER", "edge").lower()
    if dry:  # silent track, ~2.5 words per second
        secs = max(3, len(text.split()) / 2.5)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
             "-t", f"{secs:.2f}", "-q:a", "4", str(out)])
        return
    if provider == "edge":
        import asyncio, edge_tts
        voice = os.environ.get("EDGE_VOICE", "en-US-ChristopherNeural")
        rate = os.environ.get("EDGE_RATE", "-8%")
        asyncio.run(edge_tts.Communicate(text, voice, rate=rate).save(str(out)))
        return
    if provider == "elevenlabs":
        vid = os.environ.get("ELEVENLABS_VOICE_ID", "KMLpM4tgKxYUlv81Ue0p")  # Christian - Warm Documentary Narrator
        r = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{vid}",
            headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}, timeout=180,
            json={"text": text, "model_id": os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")})
        if r.status_code != 200:
            raise SystemExit(f"ElevenLabs error {r.status_code}: {r.text[:300]}")
        out.write_bytes(r.content)
        return
    r = requests.post(  # openai
        "https://api.openai.com/v1/audio/speech", headers=api_headers(), timeout=180,
        json={"model": os.environ.get("TTS_MODEL", "gpt-4o-mini-tts"),
              "voice": cfg.get("voice", "onyx"), "input": text,
              "instructions": cfg.get("voice_instructions", ""),
              "response_format": "mp3"})
    r.raise_for_status()
    out.write_bytes(r.content)


# ---------------------------------------------------------------- images
def placeholder(prompt, out, size=(1536, 1024)):
    img = Image.new("RGB", size)
    d = ImageDraw.Draw(img)
    for y in range(size[1]):  # dark blue -> amber gradient
        t = y / size[1]
        d.line([(0, y), (size[0], y)],
               fill=(int(15 + 90 * t), int(25 + 40 * t), int(60 - 30 * t)))
    f = ImageFont.truetype(str(FONT), 44)
    d.multiline_text((80, 380), "\n".join(textwrap.wrap(prompt, 50)[:5]),
                     font=f, fill=(235, 225, 200), spacing=12)
    img.save(out)


def pollinations_image(prompt, out, size):
    """Free, no-key image API. Anonymous use is rate-limited (~1 image / 15 s)."""
    import io, time, urllib.parse, zlib
    w, h = size.split("x")
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt[:900])
    params = {"width": w, "height": h, "nologo": "true", "model": "flux",
              "seed": zlib.crc32(prompt.encode()) % 100000}
    if os.environ.get("POLLINATIONS_TOKEN"):
        params["token"] = os.environ["POLLINATIONS_TOKEN"]
    for attempt in range(6):
        try:
            r = requests.get(url, params=params, timeout=180)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                Image.open(io.BytesIO(r.content)).convert("RGB").save(out)
                time.sleep(float(os.environ.get("POLLINATIONS_WAIT", "16")))
                return
            print(f"   image API said {r.status_code}, retrying ...")
        except requests.RequestException as e:
            print(f"   image API error ({e.__class__.__name__}), retrying ...")
        time.sleep(20 * (attempt + 1))
    raise SystemExit(f"Could not get image for {out.name}. Run again later; finished scenes are kept.")


_last_call = [0.0]


def make_image(prompt, out, cfg, dry, size="1536x1024"):
    """IMAGE_PROVIDER in .env: pollinations (free, default) | openai"""
    if out.exists():
        return
    full = f"{prompt}. Style: {cfg.get('style', '')}"
    w, h = map(int, size.split("x"))
    if dry:
        placeholder(prompt, out, (w, h))
        return
    if os.environ.get("IMAGE_PROVIDER", "pollinations").lower() == "pollinations":
        import time, urllib.parse
        token = os.environ.get("POLLINATIONS_TOKEN", "")
        gap = 3 if token else 16          # free anonymous tier: ~1 image / 15 s
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        q = urllib.parse.quote(full, safe="")
        params = f"width={w}&height={h}&model=flux&nologo=true&seed={abs(hash(prompt)) % 100000}"
        if token:   # account key -> newer endpoint, higher limits
            url = f"https://gen.pollinations.ai/image/{q}?{params}&key={token}"
        else:       # anonymous legacy endpoint
            url = f"https://image.pollinations.ai/prompt/{q}?{params}"
        for attempt in range(6):
            wait = gap - (time.time() - _last_call[0])
            if wait > 0:
                time.sleep(wait)
            _last_call[0] = time.time()
            try:
                r = requests.get(url, headers=headers, timeout=180)
                if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                    Image.open(__import__("io").BytesIO(r.content)).convert("RGB").save(out)
                    return
                why = {402: "free limit hit", 429: "too many requests", 401: "key rejected"}.get(r.status_code, "busy")
                print(f"   image {why} ({r.status_code}), waiting and retrying ...")
                if r.status_code == 401:
                    raise SystemExit("Pollinations key rejected - check POLLINATIONS_TOKEN in .env")
                time.sleep(60 if r.status_code in (402, 429) else 20)
            except requests.RequestException as e:
                print(f"   image error ({e.__class__.__name__}), retrying ...")
                time.sleep(20)
        raise SystemExit(f"Could not get image for: {prompt[:60]}\nWait 10 min and run the same command again - it resumes. A free key from enter.pollinations.ai stops this.")
    r = requests.post(
        "https://api.openai.com/v1/images/generations", headers=api_headers(), timeout=300,
        json={"model": os.environ.get("IMAGE_MODEL", "gpt-image-1"),
              "prompt": full, "size": size, "quality": os.environ.get("IMAGE_QUALITY", "medium"),
              "n": 1})
    r.raise_for_status()
    out.write_bytes(base64.b64decode(r.json()["data"][0]["b64_json"]))


# ---------------------------------------------------------------- subtitles
def srt_time(t):
    h, m = int(t // 3600), int(t % 3600 // 60)
    s, ms = int(t % 60), int((t - int(t)) * 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(scenes, durs, out, words_per_line=6):
    lines, start, idx = [], 0.0, 1
    for sc, d in zip(scenes, durs):
        words = sc["narration"].split()
        chunks = [words[i:i + words_per_line] for i in range(0, len(words), words_per_line)]
        t = start
        for c in chunks:
            seg = d * len(c) / len(words)
            lines.append(f"{idx}\n{srt_time(t)} --> {srt_time(t + seg)}\n{' '.join(c)}\n")
            idx, t = idx + 1, t + seg
        start += d
    out.write_text("\n".join(lines))


def caption_chunks(text, dur, words_per_line):
    """split narration into timed chunks: [(text, start, end)]"""
    words = text.split()
    chunks = [words[i:i + words_per_line] for i in range(0, len(words), words_per_line)]
    out, t = [], 0.0
    for c in chunks:
        seg = dur * len(c) / len(words)
        out.append((" ".join(c), t, t + seg))
        t += seg
    return out


def caption_png(text, path, w, h, size, y):
    """transparent full-frame PNG with outlined caption text (no libass needed)"""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(FONT), size)
    lines = textwrap.wrap(text, 44 if w > h else 16)
    lh = int(size * 1.2)
    top = y - lh * len(lines) // 2
    for k, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        d.text(((w - tw) / 2, top + k * lh), ln, font=f, fill="white",
               stroke_width=max(3, size // 12), stroke_fill="black")
    img.save(path)


# ---------------------------------------------------------------- clips
def ken_burns(img, audio, out, i, w=W, h=H, text=None, words_per_line=6):
    speech = duration(audio)
    d = speech + 0.4  # small breath between scenes
    frames = int(d * FPS)
    if i % 2 == 0:   # slow zoom in
        z = "min(1+0.0009*on,1.25)"
    else:            # slow zoom out
        z = "max(1.25-0.0009*on,1.0)"
    base = (f"[0:v]scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},"
            f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={FPS},"
            f"fade=t=in:st=0:d=0.4,fade=t=out:st={d-0.4:.2f}:d=0.4,format=yuv420p[v0]")
    inputs = ["-loop", "1", "-i", str(img), "-i", str(audio)]
    graph, last = [base], "v0"
    if text:
        vertical = h > w
        size, y = (78, int(h * 0.72)) if vertical else (64, int(h * 0.86))
        for k, (txt, s0, s1) in enumerate(caption_chunks(text, speech, words_per_line), 1):
            png = out.parent / f"{out.stem}_cap{k:02}.png"
            caption_png(txt, png, w, h, size, y)
            inputs += ["-i", str(png)]
            graph.append(f"[{last}][{k + 1}:v]overlay=0:0:enable='between(t,{s0:.2f},{s1:.2f})'[v{k}]")
            last = f"v{k}"
    run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(graph),
         "-map", f"[{last}]", "-map", "1:a", "-af", "apad", "-t", f"{d:.2f}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", str(out)])
    return d


def concat(clips, out):
    lst = out.parent / f"{out.stem}_list.txt"
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])


def finish(raw, out):
    """mix background music (captions are already burned in per scene)"""
    if MUSIC.exists():
        run(["ffmpeg", "-y", "-i", str(raw), "-stream_loop", "-1", "-i", str(MUSIC),
             "-filter_complex", "[1:a]volume=0.12[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", str(out)])
    else:
        run(["ffmpeg", "-y", "-i", str(raw), "-c", "copy", "-movflags", "+faststart", str(out)])


# ---------------------------------------------------------------- shorts
def vertical_frame(img, out):
    """9:16 frame: blurred background + full image in the middle"""
    src = Image.open(img).convert("RGB")
    bg = src.resize((int(src.width * 1920 / src.height), 1920)).filter(ImageFilter.GaussianBlur(40))
    left = (bg.width - 1080) // 2
    bg = bg.crop((left, 0, left + 1080, 1920))
    fg = src.resize((1080, int(src.height * 1080 / src.width)))
    bg.paste(fg, (0, (1920 - fg.height) // 2))
    bg.save(out)


def hook_overlay(text, out):
    img = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(FONT), 86)
    lines = textwrap.wrap(text.upper(), 18)
    y = 260
    for ln in lines:
        tw = d.textlength(ln, font=f)
        d.text(((1080 - tw) / 2, y), ln, font=f, fill="white", stroke_width=6, stroke_fill="black")
        y += 110
    img.save(out)


def make_short(spec, scenes, proj, work, durs_map):
    sw = work / spec["name"]
    sw.mkdir(exist_ok=True)
    clips = []
    for n in spec["scenes"]:
        img = proj / "images" / f"scene_{n:02}.png"
        vimg = sw / f"v_{n:02}.png"
        vertical_frame(img, vimg)
        aud = proj / "voice" / f"scene_{n:02}.mp3"
        c = sw / f"clip_{n:02}.mp4"
        d = ken_burns(vimg, aud, c, n, 1080, 1920, text=scenes[n - 1]["narration"], words_per_line=3)
        clips.append(c)
    raw = sw / "raw.mp4"
    concat(clips, raw)
    hook = sw / "hook.png"
    hook_overlay(spec["hook"], hook)
    hooked = sw / "hooked.mp4"
    run(["ffmpeg", "-y", "-i", str(raw), "-i", str(hook), "-filter_complex",
         "[0:v][1:v]overlay=0:0:enable='lt(t,4)'", "-c:a", "copy",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(hooked)])
    out = sw / "final.mp4"
    finish(hooked, out)
    return out


# ---------------------------------------------------------------- thumbnail
def make_thumbnail(cfg, proj, dry):
    base = proj / "images" / "thumbnail_base.png"
    make_image(cfg["thumbnail_prompt"], base, cfg, dry)
    img = Image.open(base).convert("RGB").resize((1280, 720))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(FONT), 150)
    text = cfg["thumbnail_text"].upper()
    tw = d.textlength(text, font=f)
    d.text(((1280 - tw) / 2, 470), text, font=f, fill=(255, 214, 0),
           stroke_width=10, stroke_fill="black")
    out = proj / "output" / "thumbnail.jpg"
    img.save(out, quality=92)
    return out


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--dry-run", action="store_true", help="no API calls, placeholder visuals + silence")
    ap.add_argument("--no-shorts", action="store_true")
    a = ap.parse_args()

    load_env()
    vp = os.environ.get("VOICE_PROVIDER", "edge").lower()
    ip = os.environ.get("IMAGE_PROVIDER", "pollinations").lower()
    if not a.dry_run:
        if "openai" in (vp, ip) and not os.environ.get("OPENAI_API_KEY"):
            sys.exit("Add OPENAI_API_KEY to .env, or switch providers to the free ones.")
        if vp == "elevenlabs" and not os.environ.get("ELEVENLABS_API_KEY"):
            sys.exit("Add ELEVENLABS_API_KEY to .env, or set VOICE_PROVIDER=edge.")
    print(f"Voice: {vp} | Images: {ip}")

    proj = Path(a.project).resolve()
    cfg = json.loads((proj / "script.json").read_text())
    scenes = cfg["scenes"]
    for sub in ("voice", "images", "work", "output"):
        (proj / sub).mkdir(exist_ok=True)
    work = proj / "work"

    clips, durs = [], []
    for i, sc in enumerate(scenes, 1):
        print(f"[{i}/{len(scenes)}] voice + image + motion")
        aud = proj / "voice" / f"scene_{i:02}.mp3"
        img = proj / "images" / f"scene_{i:02}.png"
        make_voice(sc["narration"], aud, cfg, a.dry_run)
        make_image(sc["image"], img, cfg, a.dry_run)
        c = work / f"clip_{i:02}.mp4"
        durs.append(ken_burns(img, aud, c, i, text=sc["narration"]))
        clips.append(c)

    print("Assembling long video ...")
    raw = work / "raw.mp4"
    concat(clips, raw)
    write_srt(scenes, durs, proj / "output" / "captions.srt")  # optional upload to YouTube as CC
    long_out = work / "final.mp4"
    finish(raw, long_out)
    (proj / "output" / "video.mp4").write_bytes(long_out.read_bytes())

    if not a.no_shorts:
        for s in cfg.get("shorts", []):
            print(f"Short: {s['name']}")
            o = make_short(s, scenes, proj, work, None)
            (proj / "output" / f"{s['name']}.mp4").write_bytes(o.read_bytes())

    print("Thumbnail ...")
    make_thumbnail(cfg, proj, a.dry_run)
    (proj / "output" / "upload.txt").write_text(
        f"TITLE:\n{cfg['title']}\n\nOTHER TITLE OPTIONS:\n" + "\n".join(cfg.get("alt_titles", [])) +
        f"\n\nDESCRIPTION:\n{cfg['description']}\n\nTAGS:\n{', '.join(cfg['tags'])}\n")
    total = sum(durs)
    print(f"\nDone. {total/60:.1f} min video -> {proj/'output'}")


if __name__ == "__main__":
    main()
