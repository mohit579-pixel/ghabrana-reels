#!/usr/bin/env python3
"""
Story Reels - code-drawn vertical survival-story reels (Instagram Reels + YouTube Shorts).
Free: pictures are drawn by code, voice is Edge Hindi neural voice.

    python3 make_reel.py reels/metro/part1.json            # real
    python3 make_reel.py reels/metro/part1.json --dry-run  # silent test
"""
import argparse, asyncio, json, math, os, random, subprocess, sys, textwrap
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FD = ROOT / "assets" / "fonts"
MUSIC = ROOT / "assets" / "music.mp3"
W, H, FPS = 1080, 1920, 30

NAVY_TOP, NAVY_BOT = (9, 14, 28), (17, 26, 46)
WARM, RED, GREEN, WHITE = (245, 196, 107), (229, 72, 77), (61, 220, 132), (240, 240, 235)
CONCRETE, DARK = (38, 42, 52), (14, 16, 22)


def F(name, size):
    return ImageFont.truetype(str(FD / name), size)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-1500:])
        raise SystemExit("ffmpeg failed")


def duration(p):
    o = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(p)], capture_output=True, text=True)
    return float(o.stdout.strip())


def load_env():
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


# =============================================================== drawing kit
def canvas():
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(NAVY_TOP, NAVY_BOT)))
    return img


def glow(img, shape, box, color, blur=40, strength=1.0):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    a = int(255 * strength)
    (ld.ellipse if shape == "ellipse" else ld.rectangle)(box, fill=color + (a,))
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img.paste(layer, (0, 0), layer)


def embers(img, seed, n=70, color=(120, 160, 255), top=900):
    """floating dust / drizzle specks"""
    rnd = random.Random(seed)
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(n):
        x, y, r = rnd.randint(0, W), rnd.randint(top, H), rnd.choice([2, 2, 3, 4])
        d.ellipse((x - r, y - r, x + r, y + r), fill=color + (rnd.randint(60, 150),))


def tube_lights(img, y=330, broken=(1,), n=4):
    d = ImageDraw.Draw(img)
    gap = W // n
    for i in range(n):
        x = gap * i + gap // 2
        on = i not in broken
        box = (x - 150, y, x + 150, y + 18)
        if on:
            glow(img, "rect", (box[0] - 30, box[1] - 20, box[2] + 30, box[3] + 160), (200, 225, 255), 60, 0.35)
        d.rounded_rectangle(box, 9, fill=(225, 235, 255) if on else (60, 64, 74))


def water(img, level, seed=1):
    """level 0..1 of the lower screen covered with flood water"""
    if level <= 0:
        return
    top = int(H - level * 900)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.rectangle((0, top, W, H), fill=(30, 70, 110, 170))
    rnd = random.Random(seed)
    for k in range(14):
        y = top + 12 + k * rnd.randint(30, 60)
        x = rnd.randint(-100, W)
        d.rounded_rectangle((x, y, x + rnd.randint(120, 320), y + 5), 3, fill=(140, 190, 230, 90))
    d.line((0, top, W, top), fill=(150, 200, 240, 200), width=4)
    img.paste(layer, (0, 0), layer)


def platform(img, edge_y=1240):
    d = ImageDraw.Draw(img)
    d.rectangle((0, 380, W, edge_y), fill=(24, 30, 44))              # back wall
    for x in range(0, W, 120):                                         # wall tiles
        d.line((x, 380, x, edge_y), fill=(30, 37, 54), width=2)
    d.rectangle((0, edge_y, W, H), fill=CONCRETE)                      # floor
    d.rectangle((0, edge_y + 40, W, edge_y + 62), fill=(210, 170, 40))  # yellow safety line
    d.rectangle((0, 300, W, 380), fill=(18, 22, 32))                   # ceiling beam


def board(img, text, x, y, w=560):
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((x, y, x + w, y + 120), 14, fill=(22, 110, 70))
    d.text((x + 34, y + 22), text, font=F("Inter-Black.otf", 52), fill=WHITE)
    d.text((x + 36, y + 82), "UNDERGROUND · LINE 7", font=F("Inter-SemiBold.otf", 24), fill=(190, 235, 210))


def person(img, cx, feet_y, s=1.0, vest=False, look="front"):
    """flat original character: Arjun (blue hoodie, backpack) or worker (orange vest)"""
    d = ImageDraw.Draw(img)
    S = lambda v: int(v * s)
    skin, hair = (214, 168, 128), (34, 26, 22)
    body = (232, 118, 34) if vest else (46, 92, 170)
    # legs
    d.rounded_rectangle((cx - S(38), feet_y - S(190), cx - S(6), feet_y - S(10)), S(10), fill=(36, 44, 66))
    d.rounded_rectangle((cx + S(6), feet_y - S(190), cx + S(38), feet_y - S(10)), S(10), fill=(36, 44, 66))
    d.rounded_rectangle((cx - S(44), feet_y - S(22), cx - S(4), feet_y), S(8), fill=(20, 20, 24))
    d.rounded_rectangle((cx + S(4), feet_y - S(22), cx + S(44), feet_y), S(8), fill=(20, 20, 24))
    # torso + arms
    d.rounded_rectangle((cx - S(70), feet_y - S(400), cx + S(70), feet_y - S(170)), S(34), fill=body)
    d.rounded_rectangle((cx - S(98), feet_y - S(380), cx - S(62), feet_y - S(205)), S(18), fill=body)
    d.rounded_rectangle((cx + S(62), feet_y - S(380), cx + S(98), feet_y - S(205)), S(18), fill=body)
    if vest:
        d.rectangle((cx - S(70), feet_y - S(300), cx + S(70), feet_y - S(284)), fill=(230, 230, 210))
    else:  # backpack straps + pocket
        d.line((cx - S(40), feet_y - S(395), cx - S(30), feet_y - S(250)), fill=(20, 24, 34), width=S(12))
        d.line((cx + S(40), feet_y - S(395), cx + S(30), feet_y - S(250)), fill=(20, 24, 34), width=S(12))
        d.rounded_rectangle((cx - S(40), feet_y - S(230), cx + S(40), feet_y - S(195)), S(10), fill=(38, 76, 140))
    # head
    d.rounded_rectangle((cx - S(16), feet_y - S(430), cx + S(16), feet_y - S(395)), S(6), fill=skin)
    d.ellipse((cx - S(62), feet_y - S(540), cx + S(62), feet_y - S(416)), fill=skin)
    if vest:  # helmet
        d.chord((cx - S(70), feet_y - S(560), cx + S(70), feet_y - S(450)), 180, 360, fill=(250, 200, 40))
    else:
        d.chord((cx - S(66), feet_y - S(552), cx + S(66), feet_y - S(450)), 180, 360, fill=hair)
        d.rectangle((cx - S(66), feet_y - S(502), cx - S(52), feet_y - S(470)), fill=hair)
        d.rectangle((cx + S(52), feet_y - S(502), cx + S(66), feet_y - S(470)), fill=hair)
    ey = feet_y - S(476)
    d.ellipse((cx - S(28), ey - S(7), cx - S(14), ey + S(7)), fill=(25, 20, 20))
    d.ellipse((cx + S(14), ey - S(7), cx + S(28), ey + S(7)), fill=(25, 20, 20))
    d.arc((cx - S(18), ey + S(18), cx + S(18), ey + S(40)), 200, 340, fill=(120, 60, 50), width=max(2, S(4)))


def tunnel(img, level=0.0, beam=False, worker=False, door=None, eyes=False):
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, H), fill=(8, 10, 16))
    cx, cy = W // 2, 980
    for k, r in enumerate(range(900, 150, -110)):  # concentric tunnel rings
        c = 20 + k * 3
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(c, c + 4, c + 12), width=10)
    d.ellipse((cx - 150, cy - 150, cx + 150, cy + 150), fill=(2, 3, 6))
    for off in (-1, 1):  # rails
        d.line((cx + off * 40, cy + 120, cx + off * 520, H), fill=(110, 110, 120), width=14)
    for i in range(10):  # sleepers
        y = cy + 140 + i * i * 9
        half = 60 + (y - cy) * 0.75
        d.line((cx - half, y, cx + half, y), fill=(60, 50, 44), width=6 + i)
    if beam:
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.polygon([(cx - 40, H), (cx + 40, H), (cx + 260, cy - 120), (cx - 260, cy - 120)], fill=(255, 240, 200, 70))
        layer = layer.filter(ImageFilter.GaussianBlur(25))
        img.paste(layer, (0, 0), layer)
    if worker:
        person(img, cx + 40, cy + 330, 0.55, vest=True)
    if door:
        dd = ImageDraw.Draw(img)
        dd.rounded_rectangle((cx + 250, cy - 260, cx + 470, cy + 200), 10, fill=(70, 74, 82), outline=(120, 124, 132), width=6)
        dd.rectangle((cx + 270, cy - 200, cx + 450, cy - 110), fill=(240, 200, 40))
        dd.text((cx + 288, cy - 190), door[0], font=F("Inter-Black.otf", 30), fill=(20, 20, 20))
        dd.text((cx + 288, cy - 150), door[1], font=F("Inter-Bold.otf", 22), fill=(20, 20, 20))
        glow(img, "ellipse", (cx + 240, cy - 300, cx + 480, cy - 40), (255, 210, 60), 50, 0.25)
    if eyes:  # a single far-away helmet lamp in the dark
        glow(img, "ellipse", (cx - 60, cy - 50, cx + 60, cy + 50), (255, 220, 120), 30, 0.7)
        ImageDraw.Draw(img).ellipse((cx - 12, cy - 12, cx + 12, cy + 12), fill=(255, 245, 210))
    water(img, level, seed=7)


# ---------------------------------------------------------------- scene kinds
def k_wide(img, sc):
    platform(img)
    tube_lights(img, broken=(1, 3))
    board(img, sc.get("station", "KESAR BAGH"), 260, 560)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 1300, W, 1420), fill=(10, 12, 18))  # track pit
    embers(img, 3)
    water(img, sc.get("water", 0))


def k_character(img, sc):
    platform(img)
    tube_lights(img, broken=(2,))
    person(img, W // 2, 1560, 1.25)
    embers(img, 5, 40)
    water(img, sc.get("water", 0) * 0.6)


def k_closeup(img, sc):
    img.paste(canvas())
    glow(img, "ellipse", (140, 500, 940, 1300), (60, 90, 160), 120, 0.4)
    person(img, W // 2, 2900, 3.4)


def k_train(img, sc):
    platform(img, 1100)
    tube_lights(img, broken=(0,))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((-40, 620, W + 40, 1250), 30, fill=(190, 196, 205))
    d.rectangle((-40, 1150, W + 40, 1180), fill=(200, 40, 50))
    for x in (60, 620):
        d.rectangle((x, 700, x + 340, 960), fill=(50, 60, 80))
    d.rectangle((430, 700, 600, 1240), fill=(140, 146, 156))  # open door
    d.rectangle((436, 706, 594, 1240), fill=(30, 36, 50))
    water(img, sc.get("water", 0))


def k_phone(img, sc):
    img.paste(canvas())
    d = ImageDraw.Draw(img)
    glow(img, "rect", (250, 520, 830, 1500), (120, 160, 255), 80, 0.35)
    d.rounded_rectangle((280, 480, 800, 1500), 60, fill=(20, 22, 28), outline=(70, 74, 84), width=8)
    d.rounded_rectangle((310, 520, 770, 1460), 40, fill=(26, 34, 56))
    d.text((340, 560), "No Service", font=F("Inter-Bold.otf", 30), fill=(200, 200, 210))
    bat = sc.get("battery", 4)
    d.rounded_rectangle((630, 560, 720, 595), 8, outline=WHITE, width=3)
    d.rectangle((636, 566, 636 + max(4, int(78 * bat / 100)), 589), fill=RED)
    d.text((620, 605), f"{bat}%", font=F("Inter-Bold.otf", 30), fill=RED)
    d.text((340, 700), sc.get("clock", "11:52"), font=F("Inter-Black.otf", 120), fill=WHITE)
    msg = sc.get("message")
    if msg:
        d.rounded_rectangle((330, 930, 750, 1150), 26, fill=(44, 52, 76))
        d.text((360, 955), msg[0], font=F("Inter-Bold.otf", 28), fill=(170, 190, 255))
        d.multiline_text((360, 1000), "\n".join(textwrap.wrap(msg[1], 22)), font=F("Inter-SemiBold.otf", 30), fill=WHITE, spacing=8)


def k_shutter(img, sc):
    platform(img, 1500)
    d = ImageDraw.Draw(img)
    for i in range(9):  # stairs going up
        y = 1500 - i * 70
        d.rectangle((200 + i * 10, y - 70, 880 - i * 10, y), fill=(52 + i * 3, 56 + i * 3, 66 + i * 3))
    d.rectangle((260, 420, 820, 880), fill=(96, 100, 110))  # shutter
    for y in range(430, 880, 26):
        d.line((262, y, 818, y), fill=(70, 74, 84), width=6)
    d.rounded_rectangle((500, 820, 580, 900), 10, fill=(200, 170, 40))
    d.text((290, 340), "EXIT", font=F("Inter-Black.otf", 60), fill=(80, 220, 140))
    d.line((250, 600, 830, 700), fill=RED, width=40)
    d.text((440, 620), "CLOSED", font=F("Inter-Black.otf", 44), fill=WHITE)
    water(img, sc.get("water", 0))


def k_notepad(img, sc):
    img.paste(canvas())
    d = ImageDraw.Draw(img)
    for x in range(0, W, 90):
        d.line((x, 0, x, H), fill=(22, 30, 48), width=3)
    glow(img, "rect", (180, 520, 900, 1420), (245, 200, 120), 70, 0.25)
    paper = Image.new("RGBA", (640, 820), (241, 232, 205, 255))
    pd = ImageDraw.Draw(paper)
    pd.line((70, 0, 70, 820), fill=(220, 110, 110), width=3)
    for y in range(160, 820, 70):
        pd.line((0, y, 640, y), fill=(210, 200, 175), width=2)
    pd.text((100, 40), "ARJUN · SURVIVAL NOTES", font=F("Inter-SemiBold.otf", 20), fill=(140, 130, 110))
    pd.text((100, 80), sc.get("title", "Survival plan"), font=F("Inter-Bold.otf", 48), fill=(40, 36, 30))
    for i, item in enumerate(sc.get("items", [])):
        y = 190 + i * 110
        pd.rectangle((100, y + 4, 136, y + 40), outline=(60, 56, 50), width=4)
        pd.text((160, y), item[0], font=F("Inter-SemiBold.otf", 40), fill=(40, 36, 30))
        mark = item[1] if len(item) > 1 else ""
        col = (40, 160, 80) if mark in ("CHECK", "✓") else RED
        pd.text((470, y + 6), mark, font=F("Inter-Bold.otf", 30), fill=col)
    paper = paper.rotate(-3, expand=True, resample=Image.BICUBIC)
    img.paste(paper, (210, 540), paper)


def k_vending(img, sc):
    platform(img)
    tube_lights(img, broken=(0, 2))
    d = ImageDraw.Draw(img)
    glow(img, "rect", (300, 520, 780, 1500), (120, 200, 255), 70, 0.35)
    d.rounded_rectangle((320, 540, 760, 1480), 20, fill=(180, 30, 40))
    d.rectangle((360, 600, 720, 1260), fill=(30, 40, 56))
    for r in range(4):
        y = 640 + r * 150
        d.line((360, y + 120, 720, y + 120), fill=(90, 100, 120), width=6)
        for c in range(4):
            x = 385 + c * 85
            if r < 2:
                d.rounded_rectangle((x, y + 20, x + 50, y + 118), 12, fill=(90, 170, 230))
            else:
                d.rounded_rectangle((x - 5, y + 40, x + 60, y + 118), 8, fill=(240, 180, 40))
    for k in range(6):  # crack
        d.line((540, 900, 540 + random.Random(k).randint(-200, 200), 900 + random.Random(k + 9).randint(-260, 260)), fill=(220, 230, 240), width=4)
    water(img, sc.get("water", 0))


def k_emergency(img, sc):
    platform(img)
    tube_lights(img, broken=(1, 2))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((300, 620, 780, 1180), 16, fill=(200, 36, 44))
    d.text((360, 650), "EMERGENCY", font=F("Inter-Black.otf", 62), fill=WHITE)
    d.rectangle((340, 760, 740, 1140), fill=(30, 22, 24))
    d.rounded_rectangle((370, 800, 560, 860), 20, fill=(240, 200, 60))       # torch
    d.ellipse((540, 790, 600, 870), fill=(255, 240, 180))
    for k in range(5):                                                          # rope coil
        d.ellipse((400 + k * 6, 900 + k * 6, 560 - k * 6, 1080 - k * 6), outline=(200, 160, 100), width=10)
    d.rounded_rectangle((600, 960, 700, 1000), 14, fill=(200, 200, 210))       # whistle
    water(img, sc.get("water", 0))


def k_map(img, sc):
    img.paste(canvas())
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((90, 480, 990, 1420), 24, fill=(236, 236, 228))
    d.text((140, 520), "LINE 7 · ROUTE MAP", font=F("Inter-Black.otf", 40), fill=(30, 30, 30))
    stations = sc.get("stations", ["Nehru Market", "Kesar Bagh", "Sunder Vihar", "Lake Point"])
    you = sc.get("you", 1)
    y0 = 760
    d.line((170, y0, 910, y0), fill=(22, 110, 70), width=22)
    for i, name in enumerate(stations):
        x = 170 + i * (740 // (len(stations) - 1))
        d.ellipse((x - 26, y0 - 26, x + 26, y0 + 26), fill=WHITE, outline=(22, 110, 70), width=8)
        d.text((x - 70, y0 + 50), name, font=F("Inter-Bold.otf", 26), fill=(40, 40, 40))
        if i == you:
            d.polygon([(x, y0 - 40), (x - 26, y0 - 90), (x + 26, y0 - 90)], fill=RED)
            d.text((x - 85, y0 - 150), "YOU ARE HERE", font=F("Inter-Black.otf", 24), fill=RED)
    note = sc.get("note")
    if note:
        d.rounded_rectangle((140, 1020, 940, 1340), 18, fill=(255, 246, 200))
        d.multiline_text((180, 1060), "\n".join(textwrap.wrap(note, 30)), font=F("Inter-Bold.otf", 40), fill=(60, 50, 20), spacing=14)


def k_tunnel(img, sc):
    tunnel(img, sc.get("water", 0), sc.get("beam", False), sc.get("worker", False), sc.get("door"), sc.get("eyes", False))


def k_sign(img, sc):
    tunnel(img, sc.get("water", 0), beam=True)
    d = ImageDraw.Draw(img)
    d.rectangle((160, 540, 920, 1040), fill=(250, 205, 40))
    d.rectangle((180, 560, 900, 1020), outline=(20, 20, 20), width=10)
    d.polygon([(540, 600), (460, 740), (620, 740)], outline=(20, 20, 20), width=10)
    d.text((525, 640), "!", font=F("Inter-Black.otf", 80), fill=(20, 20, 20))
    lines = sc.get("lines", ["DANGER", "HIGH VOLTAGE"])
    for i, ln in enumerate(lines):
        f = F("Inter-Black.otf", 92 if i == 0 else 60)
        tw = d.textlength(ln, font=f)
        d.text(((W - tw) / 2, 780 + i * 110), ln, font=f, fill=(20, 20, 20))


def k_end(img, sc):
    img.paste(canvas())
    embers(img, 11, 90, top=0)


KINDS = {k[2:]: v for k, v in globals().items() if k.startswith("k_")}


# =============================================================== overlays
def hud_png(sc, meta, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x, y = 60, 90
    d.ellipse((x, y + 8, x + 14, y + 22), fill=RED)
    d.text((x + 24, y), meta.get("day", "DAY 1"), font=F("Inter-Bold.otf", 24), fill=(200, 200, 205))
    t = sc.get("time", "11:42")
    d.text((x - 4, y + 34), t, font=F("Inter-Black.otf", 96), fill=WHITE)
    tw = d.textlength(t, font=F("Inter-Black.otf", 96))
    d.text((x + tw + 6, y + 92), sc.get("ampm", "PM"), font=F("Inter-Bold.otf", 30), fill=WHITE)
    d.text((x, y + 150), meta.get("place", "KESAR BAGH · UNDERGROUND"), font=F("Inter-Bold.otf", 22), fill=(170, 175, 185))
    cx = x
    for chip in sc.get("chips", []):
        f = F("Inter-Bold.otf", 22)
        w = d.textlength(chip, font=f) + 34
        d.rounded_rectangle((cx, y + 192, cx + w, y + 232), 8, outline=GREEN, width=3)
        d.text((cx + 17, y + 199), chip, font=f, fill=GREEN)
        cx += w + 14
    by = y + 270
    if sc.get("badge"):
        f = F("Inter-Bold.otf", 24)
        w = d.textlength(sc["badge"], font=f) + 34
        d.rounded_rectangle((x, by, x + w, by + 44), 8, outline=GREEN, width=3, fill=(10, 40, 24, 200))
        d.text((x + 17, by + 8), sc["badge"], font=f, fill=GREEN)
        by += 70
    if sc.get("alert"):
        a = sc["alert"]
        d.rounded_rectangle((x, by, W - 60, by + 170), 16, outline=RED, width=4, fill=(40, 10, 14, 220))
        d.text((x + 30, by + 22), a.get("from", "CITY ALERT"), font=F("Inter-Bold.otf", 22), fill=RED)
        d.text((x + 30, by + 58), a["title"], font=F("Inter-Black.otf", 44), fill=WHITE)
        d.text((x + 30, by + 120), a.get("sub", ""), font=F("Inter-Bold.otf", 22), fill=(230, 160, 160))
    if sc.get("tag"):
        a, b = meta.get("tagline", ["GHABRANA", "MAT."])
        f = F("Inter-Black.otf", 64)
        wa, wb = d.textlength(a + " ", font=f), d.textlength(b, font=f)
        sx = (W - wa - wb) / 2
        d.text((sx, 1720), a + " ", font=f, fill=WHITE, stroke_width=4, stroke_fill="black")
        d.text((sx + wa, 1720), b, font=f, fill=RED, stroke_width=4, stroke_fill="black")
    if sc.get("big"):  # end-card big text
        f = F("Inter-Black.otf", 96)
        for i, ln in enumerate(sc["big"]):
            tw = d.textlength(ln, font=f)
            d.text(((W - tw) / 2, 760 + i * 120), ln, font=f, fill=WHITE if i == 0 else RED)
    img.save(path)


def word_png(text, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = F("Inter-Black.otf", 72)
    tw = d.textlength(text, font=f)
    d.text(((W - tw) / 2, 1490), text, font=f, fill=WHITE, stroke_width=7, stroke_fill="black")
    img.save(path)


def word_chunks(caption, dur, per=2):
    words = caption.split()
    weights = [len(w) + 3 for w in words]  # longer words take longer to say
    tot, t, out = sum(weights), 0.0, []
    for i in range(0, len(words), per):
        part = words[i:i + per]
        seg = dur * sum(weights[i:i + per]) / tot
        out.append((" ".join(part), t, t + seg))
        t += seg
    return out


# =============================================================== voice
def voice(text, out, dry, caption):
    if out.exists():
        return
    if dry:
        secs = max(2.0, len(caption.split()) / 2.6)
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", f"{secs:.2f}", str(out)])
        return
    if os.environ.get("VOICE_PROVIDER", "edge").lower() == "elevenlabs":
        vid = os.environ.get("ELEVENLABS_VOICE_ID_HI", os.environ.get("ELEVENLABS_VOICE_ID", "MTqBov4zzTaS7e2ZO6wS"))
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{vid}",
                          headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}, timeout=180,
                          json={"text": text, "model_id": os.environ.get("ELEVENLABS_MODEL", "eleven_multilingual_v2")})
        if r.status_code != 200:
            raise SystemExit(f"ElevenLabs error {r.status_code}: {r.text[:300]}")
        out.write_bytes(r.content)
        return
    import edge_tts
    v = os.environ.get("EDGE_VOICE_HI", "hi-IN-MadhurNeural")
    rate = os.environ.get("EDGE_RATE_HI", "+6%")

    async def go():
        try:
            c = edge_tts.Communicate(text, v, rate=rate, boundary="WordBoundary")
        except TypeError:  # older edge-tts
            c = edge_tts.Communicate(text, v, rate=rate)
        audio, marks = bytearray(), []
        async for ch in c.stream():
            if ch["type"] == "audio":
                audio += ch["data"]
            elif ch["type"] == "WordBoundary":
                marks.append([ch["offset"] / 1e7, (ch["offset"] + ch["duration"]) / 1e7])
        if not audio:
            raise RuntimeError("no audio received")
        out.write_bytes(bytes(audio))
        out.with_suffix(".json").write_text(json.dumps(marks))

    import time
    for attempt in range(1, 7):  # the free Edge voice service sometimes drops a request
        try:
            asyncio.run(go())
            return
        except Exception as e:
            if out.exists():
                out.unlink()
            print(f"   voice retry {attempt}/6 ({e.__class__.__name__})", flush=True)
            time.sleep(4 * attempt)
    raise SystemExit("Edge voice failed 6 times - try again later.")


# =============================================================== render
def render_scene(i, sc, meta, work, dry):
    bg = work / f"bg_{i:02}.png"
    img = canvas()
    KINDS[sc["kind"]](img, sc)
    img.save(bg)
    hud = work / f"hud_{i:02}.png"
    hud_png(sc, meta, hud)
    aud = work / f"voice_{i:02}.mp3"
    voice(sc["voice"], aud, dry, sc["caption"])
    speech = duration(aud)
    d = speech + 0.25
    frames = int(d * FPS)
    z = "min(1+0.0007*on,1.12)" if i % 2 else "max(1.12-0.0007*on,1.0)"
    graph = [f"[0:v]scale={W*2}:{H*2},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}[b]",
             "[b][2:v]overlay=0:0[v0]"]
    inputs = ["-loop", "1", "-i", str(bg), "-i", str(aud), "-loop", "1", "-i", str(hud)]
    last = "v0"
    chunks = word_chunks(sc["caption"], speech)
    mk = aud.with_suffix(".json")
    words = sc["caption"].split()
    if mk.exists():  # real word timings from the voice, when word counts line up
        marks = json.loads(mk.read_text())
        if len(marks) == len(words):
            chunks = []
            for j in range(0, len(words), 2):
                end = marks[j + 2][0] if j + 2 < len(marks) else speech
                chunks.append((" ".join(words[j:j + 2]), marks[j][0], end))
    for k, (txt, s0, s1) in enumerate(chunks, 1):
        p = work / f"w_{i:02}_{k:02}.png"
        word_png(txt, p)
        inputs += ["-i", str(p)]
        graph.append(f"[{last}][{k + 2}:v]overlay=0:0:enable='between(t,{s0:.2f},{s1:.2f})'[v{k}]")
        last = f"v{k}"
    clip = work / f"clip_{i:02}.mp4"
    run(["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", f"[{last}]", "-map", "1:a",
         "-af", "apad", "-t", f"{d:.2f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", str(clip)])
    return clip, d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    load_env()
    sp = Path(a.script).resolve()
    meta = json.loads(sp.read_text())
    work = sp.parent / f"work_{sp.stem}"
    work.mkdir(exist_ok=True)
    clips, total = [], 0.0
    for i, sc in enumerate(meta["scenes"], 1):
        print(f"[{i}/{len(meta['scenes'])}] {sc['kind']}")
        c, d = render_scene(i, sc, meta, work, a.dry_run)
        clips.append(c); total += d
    lst = work / "list.txt"
    lst.write_text("".join(f"file '{c}'\n" for c in clips))
    raw = work / "raw.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(raw)])
    out_dir = sp.parent / "output"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{sp.stem}.mp4"
    if MUSIC.exists():
        run(["ffmpeg", "-y", "-i", str(raw), "-stream_loop", "-1", "-i", str(MUSIC), "-filter_complex",
             "[1:a]volume=0.10[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0[a]",
             "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-movflags", "+faststart", str(out)])
    else:
        run(["ffmpeg", "-y", "-i", str(raw), "-c", "copy", "-movflags", "+faststart", str(out)])
    (out_dir / f"{sp.stem}_caption.txt").write_text(meta.get("post_caption", ""))
    print(f"\nDone. {total:.0f}s reel -> {out}")


if __name__ == "__main__":
    main()
