import struct, sys
CONTAINERS = {b'moov', b'trak', b'mdia', b'minf', b'stbl', b'dinf', b'edts', b'udta', b'meta', b'ilst', b'tref', b'gmhd', b'mvex', b'sinf', b'schi', b'stsd', b'hvc1', b'keys'}
SKIP = {b'stsd': 8, b'hvc1': 78, b'meta': 0}
def walk(f, start, end, depth):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        size, typ = struct.unpack('>I4s', f.read(8))
        hdr = 8
        if size == 1:
            size = struct.unpack('>Q', f.read(8))[0]; hdr = 16
        elif size == 0:
            size = end - pos
        if size < 8: break
        extra = ''
        if typ in (b'stss', b'stsz', b'stts', b'ctts', b'sdtp', b'stco', b'co64', b'stsc', b'elst', b'sgpd', b'sbgp', b'cslg'):
            f.seek(pos + hdr + 4); n = struct.unpack('>I', f.read(4))[0]; extra = f' entries={n}'
        if typ == b'hdlr':
            f.seek(pos + hdr + 8); extra = ' ' + f.read(4).decode('latin1') + ' ' + f.read(min(size-hdr-12, 60))[12:].decode('latin1', 'replace').strip('\x00')
        if typ == b'mdhd' or typ == b'mvhd':
            f.seek(pos + hdr); v = f.read(1)[0]; f.seek(pos + hdr + (20 if v == 1 else 12)); extra = f' timescale={struct.unpack(">I", f.read(4))[0]}'
        print('  ' * depth + typ.decode('latin1') + f' ({size})' + extra)
        if typ in CONTAINERS and typ != b'mdat':
            skip = SKIP.get(typ, 0)
            if typ == b'meta':
                f.seek(pos + hdr); peek = f.read(8)
                skip = 0 if peek[4:8] == b'hdlr' else 4
            walk(f, pos + hdr + skip, pos + size, depth + 1)
        pos += size
with open(sys.argv[1], 'rb') as f:
    f.seek(0, 2); walk(f, 0, f.tell(), 0)
