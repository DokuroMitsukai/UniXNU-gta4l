#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
from io import BytesIO
import math
from pathlib import Path
import sys

import cairosvg
from PIL import Image

if len(sys.argv) not in (3, 4):
    raise SystemExit('usage: generate-gta4l-boot-logo.py SOURCE.svg OUTPUT.h [WIDTH]')
source, output = map(Path, sys.argv[1:3])
width = int(sys.argv[3]) if len(sys.argv) == 4 else 150
png = cairosvg.svg2png(url=str(source), output_width=width)
image = Image.open(BytesIO(png)).convert('RGBA')
mask = [((int(v) + 8) // 17) * 17 for v in image.getchannel('A').tobytes()]
W, H = image.size

# Centre the apple body, not its bounding box: the leaf sits above the
# body, and the bite pulls the visible mass slightly left.  Transparent
# padding moves the body's alpha-weighted centroid to the image centre.
seen = [False] * (W * H)
largest = []
for start in range(W * H):
    if not mask[start] or seen[start]:
        continue
    seen[start] = True
    stack, cells = [start], []
    while stack:
        j = stack.pop()
        cells.append(j)
        x, y = j % W, j // W
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < W and 0 <= ny < H:
                k = ny * W + nx
                if mask[k] and not seen[k]:
                    seen[k] = True
                    stack.append(k)
    if len(cells) > len(largest):
        largest = cells
total = sum(mask[j] for j in largest)
cx = sum((j % W) * mask[j] for j in largest) / total
cy = sum((j // W) * mask[j] for j in largest) / total
WF = 2 * math.ceil(max(cx, W - cx))
HF = 2 * math.ceil(max(cy, H - cy))
pad_left = round(WF / 2 - cx)
pad_top = round(HF / 2 - cy)
pad_right = WF - W - pad_left
pad_bottom = HF - H - pad_top
assert pad_left >= 0 and pad_right >= 0 and pad_top >= 0 and pad_bottom >= 0
rows = []
for y in range(HF):
    row = [0] * WF
    sy = y - pad_top
    if 0 <= sy < H:
        row[pad_left:pad_left + W] = mask[sy * W:(sy + 1) * W]
    rows.append(row)
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(
    f'#define GTA4L_LOGO_WIDTH {WF}\n'
    f'#define GTA4L_LOGO_HEIGHT {HF}\n'
    '#define GTA4L_LOGO_RED 0\n#define GTA4L_LOGO_GREEN 0\n#define GTA4L_LOGO_BLUE 0\n'
    'static const unsigned char mGta4lLogoAlpha[] = {\n'
    + ''.join('  ' + ', '.join(map(str, row)) + ',\n' for row in rows) + '};\n')
print(f'logo {WF}x{HF} (source {W}x{H}, body centroid {cx:.2f},{cy:.2f}, '
      f'padding {pad_left},{pad_top},{pad_right},{pad_bottom})')
