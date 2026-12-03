"""Decode a file's whole stream at each reduced temporal-layer count, the way the wallpaper
player does (the desktop plays a lower layer count, e.g. 30 fps), and report decode errors.

usage: python3 -I layer_test.py <file.mov>
Exits 1 if any layer count fails to decode cleanly.
"""
import re
import subprocess
import sys
import tempfile

src = sys.argv[1]
with tempfile.NamedTemporaryFile(suffix='.hevc') as tmp:
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', src, '-c', 'copy',
                    '-bsf:v', 'hevc_mp4toannexb', '-f', 'hevc', tmp.name], check=True)
    data = open(tmp.name, 'rb').read()

starts = [m.start() for m in re.finditer(b'\x00\x00\x01', data)]
aus, pending = [], []
for k, s in enumerate(starts):
    e = starts[k + 1] if k + 1 < len(starts) else len(data)
    while e > s and data[e - 1] == 0:
        e -= 1
    nal = data[s:e]
    nal_type, tid = (nal[3] >> 1) & 0x3f, (nal[4] & 7) - 1
    if nal_type < 32:
        aus.append((tid, b''.join(pending) + nal))
        pending = []
    else:
        pending.append(nal)

failed = False
for level in range(5):
    stream = b''.join(au for tid, au in aus if tid <= level)
    frames = sum(1 for tid, _ in aus if tid <= level)
    r = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'hevc', '-i', '-',
                        '-f', 'null', '-fps_mode', 'passthrough', '-'], input=stream, capture_output=True)
    errs = [line for line in r.stderr.decode().splitlines() if 'hevc @' in line]
    print(f'layers 0..{level}: {frames} frames, {len(errs)} decode errors' + (f'  e.g. {errs[0][:90]}' if errs else ''))
    failed |= bool(errs)
sys.exit(1 if failed else 0)
