"""Run a command and render its terminal output, with its real timing, to a GIF.

    python scripts/render_gif.py docs/demo.gif -- python scripts/demo_clip.py

Needs Pillow and a monospace font (macOS Menlo or DejaVu Sans Mono; override with --font).
Understands newlines, carriage returns and the few ANSI colors demo_clip.py uses.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

from PIL import Image, ImageDraw, ImageFont

FONTS = ["/System/Library/Fonts/Menlo.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]
BG, FG = "#0d1117", "#e6edf3"
COLORS = {"90": "#8b949e", "32": "#3fb950", "33": "#d29922", "36": "#58a6ff"}
SIZE, LINE, PAD, COLS = 20, 28, 24, 82
FRAME_MS = 100


def capture(cmd: list) -> list:
    """[(seconds since first output, chunk)]"""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE)
    chunks, t0 = [], None
    while data := os.read(proc.stdout.fileno(), 65536):
        now = time.perf_counter()
        t0 = now if t0 is None else t0
        chunks.append((now - t0, data))
    if proc.wait():
        sys.exit(f"command failed with code {proc.returncode}")
    return chunks


def screen(raw: bytes) -> list:
    """Lines of (char, color) cells after applying newlines, carriage returns and colors."""
    lines, col, color = [[]], 0, FG
    for part in re.split(r"(\x1b\[\d+m|\n|\r)", raw.decode("utf-8", "ignore")):
        if m := re.fullmatch(r"\x1b\[(\d+)m", part):
            color = COLORS.get(m[1], FG if m[1] == "0" else color)
        elif part == "\n":
            lines.append([])
            col = 0
        elif part == "\r":
            col = 0
        else:
            for ch in part:
                lines[-1][col:col + 1] = [(ch, color)]
                col += 1
    return lines


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--font", default=next((f for f in FONTS if os.path.exists(f)), None))
    p.add_argument("cmd", nargs="+")
    a = p.parse_args()
    if not a.font:
        sys.exit("no monospace font found; pass --font")
    font = ImageFont.truetype(a.font, SIZE)
    cell = font.getlength("M")
    chunks = capture(a.cmd)
    rows = max(len(screen(b"".join(c for _, c in chunks))), 1)
    size = (int(cell * COLS) + 2 * PAD, rows * LINE + 2 * PAD)

    frames, durations, last, seen, raw = [], [], None, 0, b""
    for step in range(int(chunks[-1][0] * 1000 / FRAME_MS) + 1):
        while seen < len(chunks) and chunks[seen][0] * 1000 <= (step + 1) * FRAME_MS:
            raw += chunks[seen][1]
            seen += 1
        lines = screen(raw)
        if lines == last:
            durations[-1] += FRAME_MS
            continue
        last = lines
        img = Image.new("RGB", size, BG)
        draw = ImageDraw.Draw(img)
        for y, line in enumerate(lines):
            for x, (ch, color) in enumerate(line):
                if ch != " ":
                    draw.text((PAD + x * cell, PAD + y * LINE), ch, font=font, fill=color)
        frames.append(img.quantize(128, dither=Image.Dither.NONE))
        durations.append(FRAME_MS)
    durations[-1] += 3000
    frames[0].save(a.out, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=True)
    print(f"{a.out}: {len(frames)} frames, {sum(durations) / 1000:.1f} s, {os.path.getsize(a.out) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
