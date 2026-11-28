#!/usr/bin/env python3
"""Print NUL-terminated strings (or hex words) at virtual addresses of an ELF using its
PT_LOAD program headers (works on section-less Hexagon skels and on .mdt-split images
when given the reassembled ELF). Usage: vstr.py file vaddr [vaddr...]  (prefix w: for 4 words)"""
import struct, sys
def loads(path):
    d = open(path, 'rb').read()
    phoff, = struct.unpack_from('<I', d, 0x1c); phnum, = struct.unpack_from('<H', d, 0x2c)
    segs = []
    for i in range(phnum):
        t, off, va, pa, fs, ms, fl, al = struct.unpack_from('<8I', d, phoff + 32 * i)
        if t == 1 and fs:
            segs.append((va, off, fs))
    return d, segs
def rd(d, segs, va, n):
    for sva, off, fs in segs:
        if sva <= va < sva + fs:
            return d[off + va - sva: off + min(va - sva + n, fs)]
    return None
if __name__ == '__main__':
    d, segs = loads(sys.argv[1])
    for a in sys.argv[2:]:
        words = a.startswith('w:')
        va = int(a[2:] if words else a, 0)
        b = rd(d, segs, va, 64)
        if b is None:
            print(hex(va), '<unmapped>'); continue
        if words:
            print(hex(va), ' '.join('%08x' % w for w in struct.unpack_from('<8I', b.ljust(32, b'\0'))))
        else:
            print(hex(va), repr(b.split(b'\0')[0].decode('latin1')))
