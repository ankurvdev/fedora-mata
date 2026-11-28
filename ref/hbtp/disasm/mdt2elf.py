#!/usr/bin/env python3
"""Reassemble a split Qualcomm PIL image (name.mdt + name.bNN) into one ELF.
Usage: mdt2elf.py /path/to/slpi_v2.mdt out.elf"""
import struct, sys, os
mdt = sys.argv[1]; out = sys.argv[2]
d = bytearray(open(mdt, 'rb').read())
phoff, = struct.unpack_from('<I', d, 0x1c); phnum, = struct.unpack_from('<H', d, 0x2c)
base = mdt[:-4]
size = len(d)
segs = []
for i in range(phnum):
    t, off, va, pa, fs, ms, fl, al = struct.unpack_from('<8I', d, phoff + 32 * i)
    segs.append((i, t, off, va, fs, fl))
    size = max(size, off + fs)
img = bytearray(size)
img[:len(d)] = d
for i, t, off, va, fs, fl in segs:
    p = '%s.b%02d' % (base, i)
    if fs and os.path.exists(p):
        b = open(p, 'rb').read()
        img[off:off + len(b)] = b
        print('seg %2d type %#x off %#x va %#010x filesz %#x flags %#x <- %s (%d)' % (i, t, off, va, fs, fl, os.path.basename(p), len(b)))
    else:
        print('seg %2d type %#x off %#x va %#010x filesz %#x flags %#x' % (i, t, off, va, fs, fl))
open(out, 'wb').write(img)
