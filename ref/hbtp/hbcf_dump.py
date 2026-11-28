#!/usr/bin/env python3
"""Dump an HBTP config (.dat, magic 'ImTc') as nested TLVs.

Layout (reverse engineered): 16-byte header ('ImTc', ...), a 'meta' chunk
(u32 length; parameter descriptions with obfuscated names), then a flat TLV
list. Each TLV: u16 id, u8 group, u8 type, u32 total length (incl. 8-byte
header), value. Types: 1 u32, 2 i32, 3 u16, 4 i16, 5 f32, 6/10 u8, 7 string,
8 container, 9 array; anything whose payload parses as TLVs is shown nested.

usage: hbcf_dump.py file.dat [start end]   (offsets default to the data part)
"""
import struct, sys

d = open(sys.argv[1], 'rb').read()
data_start = 0x18 + struct.unpack_from('<I', d, 0x14)[0]
lo = int(sys.argv[2], 0) if len(sys.argv) > 2 else data_start
hi = int(sys.argv[3], 0) if len(sys.argv) > 3 else len(d)

def fmt(typ, val):
    if typ == 1 and len(val) == 4: return f'u32 {struct.unpack("<I", val)[0]}'
    if typ == 2 and len(val) == 4: return f'i32 {struct.unpack("<i", val)[0]}'
    if typ == 3 and len(val) == 2: return f'u16 {struct.unpack("<H", val)[0]}'
    if typ == 4 and len(val) == 2: return f'i16 {struct.unpack("<h", val)[0]}'
    if typ == 5 and len(val) == 4: return f'f32 {struct.unpack("<f", val)[0]:.6g}'
    if typ in (6, 10) and len(val) == 1: return f'u8 {val[0]}'
    if typ == 7: return 'str ' + repr(val.rstrip(b"\0")[:80])
    return None

def valid(off, end):
    if off >= end: return False
    while off < end:
        if off + 8 > end: return False
        ln = struct.unpack_from('<I', d, off + 4)[0]
        if ln < 8 or off + ln > end: return False
        off += ln
    return True

def walk(off, end, depth):
    while off + 8 <= end:
        id_, grp, typ, ln = struct.unpack_from('<HBBI', d, off)
        if ln < 8 or off + ln > end:
            print('  ' * depth + f'@{off:#x} unparsed {d[off:off+16].hex()}')
            return
        val = d[off + 8:off + ln]
        f = fmt(typ, val)
        pre = '  ' * depth + f'@{off:#x} id={id_:#06x} g={grp} '
        if f is not None and typ not in (8, 9):
            print(pre + f)
        elif valid(off + 8, off + ln):
            print(pre + f't={typ} {{ len={ln:#x}')
            walk(off + 8, off + ln, depth + 1)
        else:
            print(pre + f't={typ} raw[{ln - 8}] {val[:24].hex()}')
        off += ln

walk(lo, hi, 0)
