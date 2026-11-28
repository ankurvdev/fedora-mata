#!/usr/bin/env python3
"""View a range of a rizin linear SLPI listing, annotating ##0xb0...-style constants with the
string at that address. Usage: slpiview.py ELF LISTING start end"""
import re, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from vstr import loads, rd
d, segs = loads(sys.argv[1])
lo, hi = int(sys.argv[3], 16), int(sys.argv[4], 16)
pending = {}
def s_at(v):
    b = rd(d, segs, v, 120)
    if not b: return None
    s = b.split(b'\0')[0]
    if len(s) >= 3 and all(32 <= c < 127 or c in (9, 10) for c in s):
        return repr(s.decode())
    return None
for l in open(sys.argv[2]):
    m = re.match(r'\s*(0x[0-9a-f]+)\s+(\S)\s+(.*)', l)
    if not m: continue
    va = int(m.group(1), 16)
    if va < lo: continue
    if va > hi: break
    ins = m.group(3); note = ''
    for mm in re.finditer(r'##(-?0x[0-9a-f]+)', ins):
        v = int(mm.group(1), 16) & 0xffffffff
        if 0xb0000000 <= v < 0xb3000000 and v & 0x3f:
            s = s_at(v)
            if s: note += '  ; ' + s
        elif 0xb0000000 <= v < 0xb3000000:
            s = s_at(v)
            if s: note += '  ; ' + s
    print('%#x %s %s%s' % (va, m.group(2), ins, note))
