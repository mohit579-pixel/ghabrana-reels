#!/usr/bin/env python3
"""
Render every reels/<series>/partN.json that has no published/<series>/partN.mp4 yet.
Runs in GitHub Actions on every push that adds or changes a script; also works locally.

    python3 scripts/render_missing.py            # render missing parts
    python3 scripts/render_missing.py --force reels/metro/part3.json   # re-render one
"""
import json, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def render(script: Path):
    series = script.parent.name
    out_dir = ROOT / "published" / series
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"==> rendering {script.relative_to(ROOT)}", flush=True)
    subprocess.run([sys.executable, str(ROOT / "make_reel.py"), str(script)], check=True, cwd=ROOT)
    built = script.parent / "output" / f"{script.stem}.mp4"
    shutil.copy(built, out_dir / f"{script.stem}.mp4")
    caption = json.loads(script.read_text()).get("post_caption", "")
    (out_dir / f"{script.stem}_caption.txt").write_text(caption)
    print(f"    -> published/{series}/{script.stem}.mp4", flush=True)


def main():
    args = sys.argv[1:]
    if args and args[0] == "--force":
        for p in args[1:]:
            render((ROOT / p).resolve())
        return
    todo = []
    for script in sorted(ROOT.glob("reels/*/part*.json")):
        target = ROOT / "published" / script.parent.name / f"{script.stem}.mp4"
        if not target.exists():
            todo.append(script)
    if not todo:
        print("Nothing to render - every part is already published.")
    for s in todo:
        render(s)


if __name__ == "__main__":
    main()
