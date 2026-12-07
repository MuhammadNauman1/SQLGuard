#!/usr/bin/env python3
"""Run the README demo scenario and render it as an animated GIF and a PNG screenshot.

Every command shown in the GIF is executed for real against the files in this repository
(docs/demo/db and the sample application in tests/fixtures/app); the output is not edited,
only wrapped to fit the frame.

    python docs/demo/render_demo.py --print     # just run the scenario in your terminal
    python docs/demo/render_demo.py             # regenerate demo.gif and the screenshots (needs Pillow)
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
ENV = {
    "S": "skills/sql-change-guardian/scripts",
    "APP": "tests/fixtures/app",
    "DB": "docs/demo/db",
}
PY = "python"

SCENES = [
    ("1/4  A stored procedure parameter is changed",
     "git diff --no-index -U1 $DB/usp_GetInvoices.sql $DB/V2026_12_10__invoice_branch.sql | tail -n +5 | head -15"),
    ("2/4  The skill finds the C# and Node.js call sites",
     f"{PY} $S/find_dependencies.py --repo $APP dbo.usp_GetInvoices --format text | grep -E '\\.(cs|ts):'"),
    ("3/4  It reports which callers break, and which don't",
     f"{PY} $S/proc_compat.py $DB/usp_GetInvoices.sql $DB/V2026_12_10__invoice_branch.sql --repo $APP --format text"),
    ("4/4  It plans the release and drafts the rollback",
     f"{PY} $S/migration_plan.py plan $DB/V2026_12_10__invoice_branch.sql --before $DB/schema.sql "
     f"--before $DB/usp_GetInvoices.sql --format text --rollback-out rollback.sql && grep -A4 'Step 2' rollback.sql"),
]


def run(cmd: str) -> str:
    env = {**os.environ, **ENV, "PYTHONIOENCODING": "utf-8"}
    if sys.platform != "win32":
        env["PATH"] = f"{Path(sys.executable).parent}:{env.get('PATH', '')}"
    shell_cmd = cmd.replace("python ", f'"{sys.executable}" ', 1) if cmd.startswith("python ") else cmd
    res = subprocess.run(["bash", "-c", shell_cmd], cwd=ROOT, env=env, capture_output=True, text=True)
    out = res.stdout
    (ROOT / "rollback.sql").unlink(missing_ok=True)
    return out.rstrip("\n")


# --------------------------------------------------------------------------- rendering

W, H = 1200, 760
PAD_X, TOP = 22, 74
FONT_SIZE, LINE_H = 15, 21
COLS = 124
BG, FG, DIM = (13, 17, 23), (201, 209, 217), (125, 133, 144)
RED, AMBER, GREEN, CYAN, BLUE, PURPLE = (248, 81, 73), (227, 179, 65), (63, 185, 80), (86, 212, 221), (88, 166, 255), (188, 140, 255)

RULES = [
    (re.compile(r"\bBREAKING\b|\bHIGH\b|\bcontract\b"), RED),
    (re.compile(r"\bWARNING\b|\bMEDIUM\b|\bPOSSIBLE\b|\bUNKNOWN\b"), AMBER),
    (re.compile(r"\bINFO\b|\bCONFIRMED\b|\bLOW\b|\bexpand\b|is compatible|match the new signature"), GREEN),
    (re.compile(r"@\w+"), PURPLE),
    (re.compile(r"[\w./-]+\.(?:cs|ts|java|xml|py|sql):\d+"), BLUE),
    (re.compile(r"\*\*Release N\+?1?:\*\*|Release N(?:\+1)?"), CYAN),
]


def wrap(text: str) -> list[str]:
    lines = []
    for raw in text.splitlines():
        if len(raw) <= COLS:
            lines.append(raw)
        else:
            parts = textwrap.wrap(raw, COLS, subsequent_indent="      ", break_on_hyphens=False)
            lines.extend(parts or [""])
    return lines


def spans(line: str, is_diff: bool):
    """Yield (start, end, color) for highlighted regions; diff lines are coloured whole."""
    if is_diff:  # headers were cut by 'tail -n +5', so every +/- line is content
        if line.startswith("+"):
            return [(0, len(line), GREEN)]
        if line.startswith("-"):
            return [(0, len(line), RED)]
        if line.startswith("@@"):
            return [(0, len(line), CYAN)]
    elif line.lstrip().startswith("--"):
        return [(0, len(line), DIM)]
    taken, out = [False] * len(line), []
    for rx, color in RULES:
        for m in rx.finditer(line):
            if not any(taken[m.start():m.end()]):
                out.append((m.start(), m.end(), color))
                for k in range(m.start(), m.end()):
                    taken[k] = True
    return sorted(out)


def draw_frame(caption, step, cmd_shown, out_lines, font, bold, small):
    is_diff = cmd_shown.startswith("git diff")
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    # window chrome
    d.rectangle([0, 0, W, 36], fill=(22, 27, 34))
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([16 + i * 22, 12, 28 + i * 22, 24], fill=c)
    d.text((W // 2, 18), "SQL Change Guardian  -  live run on the bundled sample app", fill=DIM, font=small, anchor="mm")
    # caption bar
    d.text((PAD_X, 46), caption, fill=(240, 246, 252), font=bold)
    for i in range(4):
        x = W - PAD_X - (4 - i) * 26
        d.rounded_rectangle([x, 50, x + 18, 58], radius=3, fill=CYAN if i < step else (48, 54, 61))
    y = TOP + 4
    # prompt + command (wrapped)
    prompt = "$ "
    cmd_lines = textwrap.wrap(cmd_shown, COLS - 2, subsequent_indent="    ", break_on_hyphens=False) or [""]
    for i, cl in enumerate(cmd_lines):
        if i == 0:
            d.text((PAD_X, y), prompt, fill=GREEN, font=bold)
            d.text((PAD_X + font.getlength(prompt), y), cl, fill=(240, 246, 252), font=font)
        else:
            d.text((PAD_X, y), cl, fill=(240, 246, 252), font=font)
        y += LINE_H
    y += 6
    for line in out_lines:
        if y > H - LINE_H:
            break
        x0 = PAD_X
        pos = 0
        for s, e, color in spans(line, is_diff):
            if s > pos:
                d.text((x0 + font.getlength(line[:pos]), y), line[pos:s], fill=FG, font=font)
            d.text((x0 + font.getlength(line[:s]), y), line[s:e], fill=color, font=font)
            pos = e
        if pos < len(line):
            d.text((x0 + font.getlength(line[:pos]), y), line[pos:], fill=FG, font=font)
        y += LINE_H
    return img


def display_cmd(cmd: str) -> str:
    return cmd


def render(outputs):
    from PIL import ImageFont
    font_path = next((p for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                                  "C:/Windows/Fonts/consola.ttf", "/System/Library/Fonts/Menlo.ttc"] if Path(p).exists()), None)
    bold_path = next((p for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
                                  "C:/Windows/Fonts/consolab.ttf"] if Path(p).exists()), font_path)
    font = ImageFont.truetype(font_path, FONT_SIZE)
    bold = ImageFont.truetype(bold_path, FONT_SIZE + 1)
    small = ImageFont.truetype(font_path, 12)

    frames, durations = [], []
    for step, ((caption, cmd), out) in enumerate(zip(SCENES, outputs), 1):
        shown = display_cmd(cmd)
        lines = wrap(out)
        # type the command
        for k in range(0, len(shown) + 1, max(6, len(shown) // 10)):
            frames.append(draw_frame(caption, step, shown[:k] + "\u2588", [], font, bold, small))
            durations.append(45)
        frames.append(draw_frame(caption, step, shown, [], font, bold, small))
        durations.append(500)
        # reveal output a few lines at a time
        for k in range(3, len(lines) + 3, 3):
            frames.append(draw_frame(caption, step, shown, lines[:k], font, bold, small))
            durations.append(110)
        final = draw_frame(caption, step, shown, lines, font, bold, small)
        frames.append(final)
        durations.append(5200 if step in (3, 4) else 3800)
        final.save(OUT / f"step{step}.png", optimize=True)
    pal = [f.convert("P", palette=1, colors=32) for f in frames]  # 1 = ADAPTIVE
    pal[0].save(OUT / "demo.gif", save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True, disposal=1)
    print(f"wrote {OUT / 'demo.gif'} ({(OUT / 'demo.gif').stat().st_size // 1024} KB, {len(frames)} frames) and step1-4.png")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--print", action="store_true", help="Run the scenario and print the transcript only")
    args = ap.parse_args(argv)
    outputs = [run(cmd) for _, cmd in SCENES]
    if args.print:
        for (caption, cmd), out in zip(SCENES, outputs):
            print(f"\n## {caption}\n$ {cmd}\n{out}")
        return 0
    render(outputs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
