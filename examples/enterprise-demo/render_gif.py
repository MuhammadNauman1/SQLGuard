#!/usr/bin/env python3
"""Record the Contoso Retail end-to-end demo as an animated GIF and one PNG per step.

    python examples/enterprise-demo/render_gif.py --print   # run the seven commands and print the transcript
    python examples/enterprise-demo/render_gif.py           # also write output/demo.gif and output/step1-7.png (needs Pillow)

Every scene runs a real command in the Contoso Retail repository built by run_demo.py (on the
pull-request branch). Output is wrapped to fit the frame and never edited. Scene 3 shows the
rendered dependency graph (output/03-dependency-graph.png, produced by run_demo.py).
"""
from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tarfile
import tempfile
import textwrap
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "output"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "docs" / "demo"))

import run_demo  # noqa: E402
from render_demo import BG, CYAN, DIM, FG, GREEN, spans  # noqa: E402

W, H = 1280, 800
PAD_X, TOP = 22, 74
FONT_SIZE, LINE_H = 15, 21
COLS = 132
TOTAL = 7

SCENES = [
    ("1/7  Sara changes two stored procedures and drops a column",
     "git diff -U0 main -- database/procedures/sales/usp_GetOrderSummary.sql database/procedures/inventory/usp_ReserveStock.sql "
     "database/tables/sales.sql | grep -E '^[-+@]' | grep -vE '^(\\+\\+\\+|---)'", None),
    ("2/7  SQL Change Guardian finds every caller: C#, Node.js, Java and Python",
     "python $S/find_dependencies.py --repo . sales.usp_GetOrderSummary inventory.usp_ReserveStock --column LegacyRef "
     "--format text | grep -vE 'definition|sql-drop'", None),
    ("3/7  The dependency graph shows the blast radius across four services",
     "python $S/dependency_graph.py --repo . --base main -o graph.html", "03-dependency-graph.png"),
    ("4/7  Compatibility analysis: which callers break, and why",
     "python $S/proc_compat.py --git-base main database/procedures/inventory/usp_ReserveStock.sql --repo . --format text", None),
    ("5/7  The CI gate blocks the pull request on confirmed violations",
     "python $S/ci_gate.py --base main | grep -E '^(ERROR|WAIVED)|^Result' | cut -c1-128", None),
    ("6/7  Contract history: last compatible release and who broke what, when",
     "python $S/contract_history.py --repo . --format text", None),
    ("7/7  Migration plan, release sequencing and draft rollback",
     "python $S/migration_plan.py plan database/migrations/V2026.12.15.1__order_api_v3.sql "
     "database/procedures/sales/usp_GetOrderSummary.sql --before $MAIN/tables --before $MAIN/procedures "
     "--format text --rollback-out rollback.sql && grep -A3 'Step 4' rollback.sql", None),
]


def run_scenes(repo: Path, main_schema: Path) -> list[str]:
    env = {**os.environ, "S": str(ROOT / "skills" / "sql-change-guardian" / "scripts"), "MAIN": str(main_schema),
           "PYTHONIOENCODING": "utf-8", "GITHUB_ACTIONS": "", "GITHUB_STEP_SUMMARY": ""}
    outs = []
    for _, cmd, _ in SCENES:
        shell = cmd.replace("python ", f'"{sys.executable}" ', 1) if cmd.startswith("python ") else cmd
        res = subprocess.run(["bash", "-c", shell], cwd=repo, env=env, capture_output=True, text=True)
        outs.append((res.stdout + res.stderr).rstrip("\n"))
    return outs


def wrap(text: str) -> list[str]:
    lines = []
    for raw in text.splitlines():
        lines.extend(textwrap.wrap(raw, COLS, subsequent_indent="      ", break_on_hyphens=False) or [""]
                     if len(raw) > COLS else [raw])
    return lines


def draw(caption, step, cmd, lines, fonts, image=None):
    from PIL import Image, ImageDraw
    font, bold, small = fonts
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 36], fill=(22, 27, 34))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([16 + i * 22, 12, 28 + i * 22, 24], fill=c)
    d.text((W // 2, 18), "SQL Change Guardian  -  Contoso Retail end-to-end demo (real output)", fill=DIM, font=small, anchor="mm")
    d.text((PAD_X, 46), caption, fill=(240, 246, 252), font=bold)
    for i in range(TOTAL):
        x = W - PAD_X - (TOTAL - i) * 24
        d.rounded_rectangle([x, 50, x + 16, 58], radius=3, fill=CYAN if i < step else (48, 54, 61))
    y = TOP + 4
    for i, cl in enumerate(textwrap.wrap(cmd, COLS - 2, subsequent_indent="    ", break_on_hyphens=False) or [""]):
        if i == 0:
            d.text((PAD_X, y), "$ ", fill=GREEN, font=bold)
            d.text((PAD_X + font.getlength("$ "), y), cl, fill=(240, 246, 252), font=font)
        else:
            d.text((PAD_X, y), cl, fill=(240, 246, 252), font=font)
        y += LINE_H
    y += 6
    is_diff = cmd.startswith("git diff")
    for line in lines:
        if y > H - LINE_H:
            break
        pos = 0
        for s, e, color in spans(line, is_diff):
            if s > pos:
                d.text((PAD_X + font.getlength(line[:pos]), y), line[pos:s], fill=FG, font=font)
            d.text((PAD_X + font.getlength(line[:s]), y), line[s:e], fill=color, font=font)
            pos = e
        if pos < len(line):
            d.text((PAD_X + font.getlength(line[:pos]), y), line[pos:], fill=FG, font=font)
        y += LINE_H
    if image is not None:
        box_w, box_h = W - 2 * PAD_X, H - y - 12
        im = image.copy()
        im.thumbnail((box_w, box_h))
        img.paste(im, (PAD_X + (box_w - im.width) // 2, y + 4))
    return img


def render(outputs):
    from PIL import Image, ImageFont
    font_path = next(p for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", "C:/Windows/Fonts/consola.ttf",
                                 "/System/Library/Fonts/Menlo.ttc"] if Path(p).exists())
    bold_path = next((p for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", "C:/Windows/Fonts/consolab.ttf"]
                      if Path(p).exists()), font_path)
    fonts = (ImageFont.truetype(font_path, FONT_SIZE), ImageFont.truetype(bold_path, FONT_SIZE + 1), ImageFont.truetype(font_path, 12))
    frames, durations = [], []
    for step, ((caption, cmd, image_name), out) in enumerate(zip(SCENES, outputs), 1):
        lines = wrap(out)
        image = Image.open(OUT / image_name).convert("RGB") if image_name else None
        for k in range(0, len(cmd) + 1, max(8, len(cmd) // 8)):
            frames.append(draw(caption, step, cmd[:k] + "\u2588", [], fonts))
            durations.append(40)
        frames.append(draw(caption, step, cmd, [], fonts))
        durations.append(400)
        if image is None:
            for k in range(4, len(lines) + 4, 4):
                frames.append(draw(caption, step, cmd, lines[:k], fonts))
                durations.append(90)
        final = draw(caption, step, cmd, lines, fonts, image)
        frames.append(final)
        durations.append(6500 if step in (3, 5, 6) else 4500)
        final.save(OUT / f"step{step}.png", optimize=True)
    pal = [f.convert("P", palette=1, colors=48) for f in frames]
    pal[0].save(OUT / "demo.gif", save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True, disposal=1)
    print(f"wrote {OUT / 'demo.gif'} ({(OUT / 'demo.gif').stat().st_size // 1024} KB, {len(frames)} frames, "
          f"{sum(durations) / 1000:.0f}s) and step1-{TOTAL}.png")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--print", action="store_true", help="Print the transcript instead of rendering")
    args = ap.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="sqlguard-gif-") as tmp:
        repo = run_demo.build_repo(Path(tmp))
        archive = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", "main", "database"],
                                 capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(Path(tmp) / "main")
        outputs = run_scenes(repo, Path(tmp) / "main" / "database")
    if args.print:
        for (caption, cmd, _), out in zip(SCENES, outputs):
            print(f"\n## {caption}\n$ {cmd}\n{out}")
        return 0
    render(outputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
