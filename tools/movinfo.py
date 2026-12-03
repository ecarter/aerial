"""Print the timing and sample-table details of .mov files that matter to the wallpaper
player, so a file can be compared with Apple's line by line.

usage: python3 -I movinfo.py <file.mov>...
"""
import struct
import sys
from collections import Counter

CONTAINERS = ('moov', 'trak', 'mdia', 'minf', 'stbl', 'edts', 'udta', 'dinf')


def boxes(data, start, end, path=''):
    pos = start
    while pos + 8 <= end:
        size, typ = struct.unpack('>I4s', data[pos:pos + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack('>Q', data[pos + 8:pos + 16])[0]
            hdr = 16
        if size == 0:
            size = end - pos
        t = typ.decode('latin1')
        yield path + '/' + t, data[pos + hdr:pos + size]
        if t in CONTAINERS:
            yield from boxes(data, pos + hdr, pos + size, path + '/' + t)
        pos += size


def info(path):
    data = open(path, 'rb').read()
    b = {}
    for p, body in boxes(data, 0, len(data)):
        b.setdefault(p, []).append(body)
    stbl = '/moov/trak/mdia/minf/stbl/'
    out = [f'== {path}']
    elst = b['/moov/trak/edts/elst'][0]
    n = struct.unpack('>I', elst[4:8])[0]
    fmt, step = ('>IiI', 12) if elst[0] == 0 else ('>QqI', 20)
    out.append(f'elst (duration, media_time, rate): {[struct.unpack(fmt, elst[8 + step * i:8 + step * (i + 1)]) for i in range(n)]}')
    if stbl + 'cslg' in b:
        out.append(f'cslg (shift, least, greatest, start, end): {struct.unpack(">iiiii", b[stbl + "cslg"][0][4:24])}')
    ctts = b[stbl + 'ctts'][0]
    offs = [struct.unpack('>Ii', ctts[8 + 8 * i:16 + 8 * i])[1] for i in range(8)]
    out.append(f'ctts first offsets (signed): {offs}')
    out.append(f'stts: {struct.unpack(">III", b[stbl + "stts"][0][4:16])}')
    out.append(f'sdtp values: {sorted(Counter(b[stbl + "sdtp"][0][4:]).items())}')
    out.append(f'sample groups: {[body[4:8].decode() for body in b.get(stbl + "sgpd", [])]}')
    return '\n'.join(out)


def check(path):
    """Gate: the container must be laid out like Apple's Aerial files. Files that differed
    (shifted timeline + edit list, extra 'stsa' group, extra 'sdtp' bits) played and ramped
    fine but left the desktop grey after login. Returns a list of failures."""
    data = open(path, 'rb').read()
    b = {}
    for p, body in boxes(data, 0, len(data)):
        b.setdefault(p, []).append(body)
    stbl = '/moov/trak/mdia/minf/stbl/'
    fails = []
    elst = b['/moov/trak/edts/elst'][0]
    media_time = struct.unpack('>i' if elst[0] == 0 else '>q', elst[12:16] if elst[0] == 0 else elst[16:24])[0]
    if media_time != 0:
        fails.append(f'edit list starts at media time {media_time}, want 0 (timeline must start at 0)')
    groups = sorted(body[4:8].decode() for body in b.get(stbl + 'sgpd', []))
    if groups != ['tsas', 'tscl']:
        fails.append(f'sample groups {groups}, want exactly tscl + tsas')
    if stbl + 'sdtp' not in b:
        fails.append('no sdtp')
    else:
        extra = set(b[stbl + 'sdtp'][0][4:]) - {0, 8}
        if extra:
            fails.append(f'sdtp has flag values {sorted(extra)}, want only 0 and 8')
    return fails


if sys.argv[1] == '--check':
    problems = check(sys.argv[2])
    for p in problems:
        print('  ' + p)
    sys.exit(1 if problems else 0)
for f in sys.argv[1:]:
    print(info(f))
