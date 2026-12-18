#!/usr/bin/env python3
"""Deny Everything: The Cat on the Keyboard.

One-frame visual gag, drawn with a tiny pure-stdlib rasterizer
(zlib/struct only -- no PIL, which is not in the standard library).

Composition choices (built to read at thumbnail size):
  * The cat's huge orange head fills the left/centre; wide white eyes
    stare straight at the viewer, brows raised, mouth a tiny "o" --
    the classic caught-but-denying face. A tilted halo sells the
    innocence act, and a "ME?!" bubble states the denial outright.
  * One front paw is still planted on the foreground keyboard, right
    on glowing pressed keys -- the evidence. The other paw is raised
    in a "wasn't me" gesture.
  * The glowing monitor behind shows the crime in huge gibberish
    ("ASDFGH / JKL;;;") plus a green "SENT" pill: the message has
    already gone out, which is the twist.
  * Bold dark outlines and flat high-contrast colours keep every
    element legible when shrunk. Everything is drawn at 2x and
    box-downsampled for smooth edges.
"""

import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor

# Palette: deep navy room so the orange cat and pale screen pop.
NAVY = (22, 32, 58)
NAVY2 = (30, 44, 78)
INK = (38, 26, 22)          # warm near-black for outlines
ORANGE = (245, 146, 44)
ORANGE_D = (214, 104, 28)
CREAM = (255, 232, 196)
PINK = (247, 140, 160)
WHITE = (255, 255, 255)
SCREEN = (216, 246, 255)
SCREEN_BAR = (140, 210, 235)
GREEN = (46, 190, 96)
YELLOW = (255, 205, 60)
KEY = (226, 232, 242)
KEY_D = (52, 60, 82)
KB = (34, 40, 60)


class Canvas:
    """Minimal RGB rasterizer: span-filled shapes, no dependencies."""

    def __init__(self, w, h, bg):
        self.w, self.h = w * SS, h * SS
        self.px = bytearray(bytes(bg) * (self.w * self.h))

    def _span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        self.px[i:i + (x1 - x0 + 1) * 3] = bytes(color) * (x1 - x0 + 1)

    def rect(self, x, y, w, h, color):
        x, y, w, h = x * SS, y * SS, w * SS, h * SS
        for yy in range(y, y + h):
            self._span(yy, x, x + w - 1, color)

    def ellipse(self, cx, cy, rx, ry, color):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for yy in range(cy - ry, cy + ry + 1):
            t = (yy - cy) / ry
            dx = int(rx * math.sqrt(max(0.0, 1.0 - t * t)))
            self._span(yy, cx - dx, cx + dx, color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def rrect(self, x, y, w, h, r, color):
        """Rounded rectangle via per-row spans."""
        x, y, w, h, r = x * SS, y * SS, w * SS, h * SS, r * SS
        for yy in range(y, y + h):
            if yy < y + r:
                dy = (y + r) - yy
            elif yy >= y + h - r:
                dy = yy - (y + h - r - 1)
            else:
                dy = 0
            inset = r - int(math.sqrt(max(0, r * r - dy * dy))) if dy else 0
            self._span(yy, x + inset, x + w - 1 - inset, color)

    def polygon(self, pts, color):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(min(ys), max(ys) + 1):
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if y1 == y2:
                    continue
                if min(y1, y2) <= yy < max(y1, y2):
                    nodes.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, int(nodes[i]), int(nodes[i + 1]), color)

    def line(self, x1, y1, x2, y2, width, color):
        """Thick line: stamp circles along the segment."""
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(1, int(dist / max(2, width // 6)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(int(x1 + (x2 - x1) * t),
                        int(y1 + (y2 - y1) * t), width // 2, color)

    def ellipse_outline(self, cx, cy, rx, ry, width, color, tilt=0.0):
        steps = 90
        for i in range(steps + 1):
            a = 2 * math.pi * i / steps
            x = rx * math.cos(a)
            y = ry * math.sin(a)
            xr = x * math.cos(tilt) - y * math.sin(tilt)
            yr = x * math.sin(tilt) + y * math.cos(tilt)
            self.circle(int(cx + xr), int(cy + yr), width // 2, color)

    def text(self, x, y, s, scale, color):
        """5x7 bitmap glyphs, drawn as bold blocks."""
        cx = x
        for ch in s:
            glyph = FONT.get(ch)
            if glyph:
                for row_i, row in enumerate(glyph):
                    for col_i, bit in enumerate(row):
                        if bit == "1":
                            self.rect(cx + col_i * scale,
                                      y + row_i * scale, scale, scale, color)
            cx += 6 * scale
        return cx

    def text_width(self, s, scale):
        return len(s) * 6 * scale - scale

    def downsample_png(self):
        """Box-downsample SSx and encode a PNG with zlib/struct."""
        w, h, px = self.w, self.h, self.px
        raw = bytearray()
        for y in range(H):
            raw.append(0)  # filter: none
            row0 = (2 * y) * w * 3
            row1 = (2 * y + 1) * w * 3
            for x in range(W):
                i0 = row0 + 6 * x
                i1 = row1 + 6 * x
                raw.append((px[i0] + px[i0 + 3] + px[i1] + px[i1 + 3]) >> 2)
                raw.append((px[i0 + 1] + px[i0 + 4] + px[i1 + 1] + px[i1 + 4]) >> 2)
                raw.append((px[i0 + 2] + px[i0 + 5] + px[i1 + 2] + px[i1 + 5]) >> 2)

        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
                + chunk(b"IEND", b""))


FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    ";": ["00000", "00110", "00110", "00000", "00110", "00110", "01100"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "?": ["01110", "10001", "00001", "00010", "00100", "00000", "00100"],
    "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    " ": ["00000"] * 7,
}


def draw():
    c = Canvas(W, H, NAVY)

    # --- room: soft glow disc behind the monitor, desk band ----------
    c.circle(760, 270, 330, NAVY2)
    c.rect(0, 800, W, 224, (16, 22, 42))

    # --- monitor (behind, right): the glowing evidence ---------------
    c.rrect(528, 58, 452, 408, 26, INK)
    c.rrect(548, 78, 412, 368, 16, SCREEN)
    c.rrect(548, 78, 412, 52, 16, SCREEN_BAR)
    c.rect(548, 112, 412, 18, SCREEN_BAR)
    for i, col in enumerate([(240, 90, 90), YELLOW, GREEN]):
        c.circle(582 + i * 40, 104, 13, col)
    # Huge gibberish, exactly what a paw on the home row produces.
    c.text(586, 156, "ASDFGH", 10, (30, 50, 90))
    c.text(586, 244, "JKL;;;", 10, (30, 50, 90))
    # The twist: it has already been sent.
    c.rrect(632, 352, 300, 72, 36, GREEN)
    c.text(660, 366, "SENT", 7, WHITE)
    c.line(844, 390, 866, 408, 13, WHITE)   # check mark
    c.line(866, 408, 902, 368, 13, WHITE)
    # Monitor stand.
    c.rect(724, 466, 60, 90, INK)
    c.rrect(640, 548, 228, 26, 12, INK)

    # --- speech bubble: the denial (tail tucks behind the ear) -------
    c.polygon([(252, 188), (214, 272), (316, 204)], WHITE)

    # --- tail curling up on the left, striped -------------------------
    c.line(150, 760, 84, 620, 64, INK)
    c.line(150, 760, 84, 620, 46, ORANGE)
    c.line(96, 660, 128, 682, 16, ORANGE_D)
    c.line(112, 712, 144, 730, 16, ORANGE_D)

    # --- body ----------------------------------------------------------
    c.ellipse(368, 742, 238, 196, INK)
    c.ellipse(368, 742, 224, 182, ORANGE)
    c.ellipse(368, 780, 128, 128, CREAM)    # chest bib

    # --- ears ----------------------------------------------------------
    for pts, inner in (
        ([(176, 300), (196, 108), (344, 196)], [(216, 262), (228, 160), (308, 208)]),
        ([(560, 300), (540, 108), (392, 196)], [(520, 262), (508, 160), (428, 208)]),
    ):
        c.polygon(pts, INK)
        cx = sum(p[0] for p in pts) // 3
        cy = sum(p[1] for p in pts) // 3
        shrunk = [(cx + (x - cx) * 88 // 100, cy + (y - cy) * 88 // 100)
                  for x, y in pts]
        c.polygon(shrunk, ORANGE)
        c.polygon(inner, PINK)

    # --- head: big, round, front and centre ---------------------------
    c.ellipse(368, 420, 252, 228, INK)
    c.ellipse(368, 420, 238, 214, ORANGE)
    # Forehead tabby stripes.
    for x in (300, 368, 436):
        c.line(x, 222, x, 282, 22, ORANGE_D)
    c.line(168, 420, 222, 436, 18, ORANGE_D)   # cheek stripes
    c.line(568, 420, 514, 436, 18, ORANGE_D)

    # --- the denying face ---------------------------------------------
    # Raised innocent brows.
    c.line(216, 322, 306, 300, 16, INK)
    c.line(520, 322, 430, 300, 16, INK)
    # Huge wide eyes staring at the viewer.
    for ex in (268, 468):
        c.ellipse(ex, 398, 66, 76, INK)
        c.ellipse(ex, 398, 56, 66, WHITE)
        c.ellipse(ex, 404, 34, 44, (70, 170, 90))   # green iris
        c.ellipse(ex, 404, 17, 32, INK)             # pupil
        c.circle(ex - 14, 376, 11, WHITE)           # highlight
    # Cream muzzle, pink nose, tiny "o" mouth of pure innocence.
    c.ellipse(368, 540, 132, 84, CREAM)
    c.polygon([(338, 500), (398, 500), (368, 534)], PINK)
    c.ellipse(368, 576, 24, 30, INK)
    c.ellipse(368, 580, 13, 18, (140, 60, 60))
    # Whiskers.
    for y1, y2 in ((512, 492), (540, 540), (568, 588)):
        c.line(252, y1, 96, y2, 9, WHITE)
        c.line(484, y1, 640, y2, 9, WHITE)
    # One guilty sweat drop.
    c.polygon([(618, 300), (646, 356), (590, 356)], (120, 205, 250))
    c.circle(618, 356, 28, (120, 205, 250))

    # Tilted halo: innocence, slightly crooked.
    c.ellipse_outline(470, 128, 92, 26, 20, YELLOW, tilt=-0.28)

    c.rrect(28, 36, 332, 162, 46, INK)
    c.rrect(40, 48, 308, 138, 38, WHITE)
    label = "ME?!"
    c.text(40 + (308 - c.text_width(label, 12)) // 2, 82, label, 12, INK)

    # --- raised paw: "wasn't me" --------------------------------------
    c.line(196, 700, 108, 540, 92, INK)
    c.line(196, 700, 108, 540, 70, ORANGE)
    c.ellipse(104, 500, 58, 66, INK)
    c.ellipse(104, 500, 47, 55, ORANGE)
    c.ellipse(104, 522, 24, 19, PINK)          # main pad
    for tx in (70, 104, 138):
        c.ellipse(tx, 472, 12, 15, PINK)       # toe beans

    # --- keyboard in the foreground ------------------------------------
    c.polygon([(56, 806), (968, 806), (1004, 1000), (20, 1000)], INK)
    c.polygon([(72, 820), (952, 820), (984, 986), (40, 986)], KB)
    rows = [(838, 44, 13), (896, 48, 12), (952, 30, 9)]  # y, key h, count
    for row_i, (ky, kh, n) in enumerate(rows):
        kw = 60 if row_i < 2 else 84
        gap = 10
        total = n * kw + (n - 1) * gap
        x = (W - total) // 2 + (18 if row_i == 1 else 0)
        for i in range(n):
            # Keys under the planted paw glow: pressed right now.
            pressed = (row_i == 1 and 7 <= i <= 9)
            c.rrect(x, ky, kw, kh, 9, YELLOW if pressed else KEY)
            x += kw + gap

    # --- planted paw, still on the keys --------------------------------
    c.line(520, 700, 668, 862, 104, INK)
    c.line(520, 700, 668, 862, 82, ORANGE)
    c.line(578, 768, 612, 742, 18, ORANGE_D)   # arm stripe
    c.ellipse(692, 896, 96, 62, INK)
    c.ellipse(692, 896, 84, 51, ORANGE)
    for tx in (638, 692, 746):                 # toes gripping keys
        c.line(tx, 862, tx, 900, 11, INK)
    # Little impact stars where paw meets keys.
    for sx, sy in ((566, 856), (818, 848)):
        c.line(sx - 20, sy, sx + 20, sy, 10, YELLOW)
        c.line(sx, sy - 20, sx, sy + 20, 10, YELLOW)

    return c


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    png = draw().downsample_png()
    assert len(png) <= 1024 * 1024, f"entry.png too large: {len(png)} bytes"
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as f:
        f.write(png)
    print(f"wrote {path} ({W}x{H}, {len(png)} bytes)")


if __name__ == "__main__":
    main()
