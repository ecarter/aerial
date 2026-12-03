"""Check that the wallpaper player can switch UP a temporal layer at every frame.

macOS's Aerial player slows down at login by dropping temporal layers, then
speeds the desktop back up by adding them again. Adding a layer is only legal at
a TSA (temporal sub-layer access) picture. For every picture at layer L > 0, this
builds the stream a player would decode when switching from L-1 to L at that
picture, decodes it with ffmpeg, and counts missing-reference errors.

usage: python3 -I switch_test.py <stream.hevc | file.mov> [max_frames]
Exits 1 if any switch point fails to decode.
"""
import re
import subprocess
import sys
import tempfile

src = sys.argv[1]
max_frames = int(sys.argv[2]) if len(sys.argv) > 2 else 600

if src.endswith('.hevc'):
    data = open(src, 'rb').read()
else:
    with tempfile.NamedTemporaryFile(suffix='.hevc') as tmp:
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', src, '-c', 'copy',
                        '-bsf:v', 'hevc_mp4toannexb', '-frames:v', str(max_frames), '-f', 'hevc', tmp.name], check=True)
        data = open(tmp.name, 'rb').read()

starts = [m.start() for m in re.finditer(b'\x00\x00\x01', data)]
nals = []
for k, s in enumerate(starts):
    e = starts[k + 1] if k + 1 < len(starts) else len(data)
    while e > s and data[e - 1] == 0:  # leading zero of the next 4-byte start code
        e -= 1
    nal = data[s:e]
    nals.append(((nal[3] >> 1) & 0x3f, (nal[4] & 7) - 1, nal))

# Access units: parameter sets and SEI attach to the following slice.
aus, pending = [], []
for nal_type, tid, nal in nals:
    if nal_type < 32:
        aus.append((nal_type, tid, b''.join(pending) + nal))
        pending = []
    else:
        pending.append(nal)
aus = aus[:max_frames]


def decode_errors(keep):
    stream = b''.join(au[2] for i, au in enumerate(aus) if keep(i, au))
    r = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 'hevc', '-i', '-',
                        '-f', 'null', '-fps_mode', 'passthrough', '-'], input=stream, capture_output=True)
    return [line for line in r.stderr.decode().splitlines() if 'hevc @' in line]


if decode_errors(lambda i, au: True):
    sys.exit('the full stream does not decode cleanly')

tested = failed = 0
for j, (nal_type, tid, _) in enumerate(aus):
    if tid == 0:
        continue
    tested += 1
    errs = decode_errors(lambda i, au, j=j, level=tid: au[1] <= (level if i >= j else level - 1))
    if errs:
        failed += 1
        if failed <= 5:
            print(f'switch up at decode index {j} (nal {nal_type}, layer {tid}): {errs[0][:90]}')

print(f'{len(aus)} frames, {tested} switch points tested, {failed} failed')
sys.exit(1 if failed or tested == 0 else 0)
