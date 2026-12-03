"""Draw how an Aerial's temporal layers come and go as the player slows down and speeds
back up, from the layers measured in a real file. (The README's image.)

The layer of every frame, and whether it's a legal switch point, is read from the file;
the order of the steps is a schematic of the ramp, one 16-frame cycle per step.

usage: python3 -I layer_diagram.py <file.mov> <out.svg>
Exits 1 unless the file has five layers and every non-base frame is a TSA picture.
"""
import html
import re
import subprocess
import sys
import tempfile
from pathlib import Path

src, out = sys.argv[1], sys.argv[2]
CYCLE = 16
STEPS = [4, 3, 2, 1, 0, 1, 2, 3, 4]  # highest layer played in each step
FRAMES = CYCLE * len(STEPS)
TSA = (2, 3)                          # HEVC NAL types TSA_N, TSA_R

# ---- measure -------------------------------------------------------------------------
order = [int(x) for x in subprocess.run(
    [sys.executable, '-I', str(Path(__file__).with_name('display_order.py')), src],
    check=True, capture_output=True, text=True).stdout.split()]
with tempfile.NamedTemporaryFile(suffix='.hevc') as tmp:
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-c', 'copy', '-bsf:v', 'hevc_mp4toannexb',
                    '-f', 'hevc', tmp.name], check=True)
    data = open(tmp.name, 'rb').read()
coded = []
for m in re.finditer(b'\x00\x00\x01', data):
    s = m.start()
    nal = (data[s + 3] >> 1) & 0x3f
    if nal < 32 and data[s + 5] & 0x80:       # first slice of a picture
        coded.append(((data[s + 4] & 7) - 1, nal))
if len(coded) != len(order):
    sys.exit(f'{len(coded)} pictures but {len(order)} display indexes')
if {tid for tid, _ in coded} != set(range(5)):
    sys.exit(f'layers are {sorted({tid for tid, _ in coded})}, want 0-4')
bad = [i for i, (tid, nal) in enumerate(coded) if tid > 0 and nal not in TSA]
if bad:
    sys.exit(f'{len(bad)} non-base frames are not TSA pictures (first: decode index {bad[0]})')
shown = dict(zip(order, coded))
frames = [shown[i] for i in range(FRAMES)]
fps = int(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v', '-show_entries', 'stream=r_frame_rate',
                          '-of', 'csv=p=0', src], check=True, capture_output=True, text=True).stdout.split('/')[0])
rate = {}
for top in range(5):                          # a step's playing rate, counted, not assumed
    n = sum(1 for tid, _ in frames if tid <= top)
    if n * fps % FRAMES:
        sys.exit(f'layers 0..{top}: {n} of {FRAMES} frames is not a whole frame rate')
    rate[top] = n * fps // FRAMES

# ---- draw ----------------------------------------------------------------------------
W, H = 1600, 780
X0, SLOT = 222, 9.0
ROW0, ROW = 232, 74                           # y of the top row (layer 4), row pitch
COL = ['#ffd9a0', '#f2a65a', '#e0705e', '#b0578f', '#6f5fc0']  # layer 0..4
DIM, INK, SOFT = '#262a35', '#e9e6df', '#8d92a1'
STEP_W = CYCLE * SLOT
svg = []
add = svg.append


def text(x, y, s, size=20, fill=INK, anchor='start', weight=400, font='Helvetica Neue, Helvetica, Arial'):
    add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{font}" font-size="{size}" font-weight="{weight}" '
        f'fill="{fill}" text-anchor="{anchor}">{html.escape(s)}</text>')


add(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
add(f'<rect width="{W}" height="{H}" fill="#0d0f15"/>')
text(40, 66, 'Slowing down by leaving frames out', 36, weight=500)
text(40, 102, 'An Aerial is five temporal layers. The player drops them to slow the lock screen, then adds them back for the desktop.', 20, SOFT)

down, up = X0, X0 + 5 * STEP_W
for a, b, label in ((down, up - 8, 'login: layers drop'), (up, X0 + 9 * STEP_W, 'desktop: layers return')):
    add(f'<path d="M{a:.1f} 186 V174 H{b:.1f} V186" fill="none" stroke="{SOFT}" stroke-width="1.5"/>')
    text((a + b) / 2, 162, label, 19, INK, 'middle')

for layer in range(5):
    y = ROW0 + (4 - layer) * ROW
    text(40, y + 6, f'layer {layer}', 20, COL[layer], weight=500)
    gain = rate[layer] - (rate[layer - 1] if layer else 0)
    text(40, y + 29, f'{rate[0]} fps base' if layer == 0 else f'+{gain} fps', 16, SOFT)

played = 0
for i, (tid, nal) in enumerate(frames):
    step = i // CYCLE
    x = X0 + i * SLOT
    y = ROW0 + (4 - tid) * ROW
    on = tid <= STEPS[step]
    played += on
    add(f'<rect x="{x + 1.2:.1f}" y="{y - 17}" width="{SLOT - 3.2:.1f}" height="42" rx="2.6" fill="{COL[tid] if on else DIM}"/>')
    # first frame of a layer the step before didn't have: where the player may switch up
    if on and step > 0 and tid > STEPS[step - 1] and not any(
            t == tid for t, _ in frames[step * CYCLE:i]):
        add(f'<rect x="{x - 3.6:.1f}" y="{y - 22.5}" width="{SLOT + 6.4:.1f}" height="53" rx="6" fill="none" stroke="{INK}" stroke-width="2"/>')

for k, top in enumerate(STEPS):
    x = X0 + k * STEP_W
    if k:
        add(f'<path d="M{x - 1:.1f} 204 V{ROW0 + 4 * ROW + 40}" stroke="{DIM}" stroke-width="1.5"/>')
    text(x + STEP_W / 2 - 4, 624, f'{rate[top]}', 34, COL[top], 'middle', 500)
    text(x + STEP_W / 2 - 4, 648, 'fps', 16, SOFT, 'middle')
text(40, 624, 'plays at', 20, INK)

add(f'<rect x="41" y="690" width="13" height="34" rx="5" fill="none" stroke="{INK}" stroke-width="2"/>')
text(66, 714, 'Dropping a layer is always legal. Adding one back is legal only at a TSA frame, so every frame above layer 0 is one.', 19, INK)
text(40, 752, f'Layers measured from an encoded file ({len(coded)} frames, {sum(1 for t, _ in coded if t)} of them TSA). The steps are a schematic, not a recording.', 15, SOFT)
add('</svg>')
Path(out).write_text('\n'.join(svg))
print(f'{out}: {len(coded)} frames, layer rates {[rate[k] for k in range(5)]}, {played} of {FRAMES} frames played')
