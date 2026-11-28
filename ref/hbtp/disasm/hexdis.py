#!/usr/bin/env python3
"""Annotated Hexagon disassembly (runs inside mata-build: needs rizin).
Linear-disassembles each named function (symbol size from rz-bin) with rizin and appends
the string/word that each `Rn = add(PC,##imm)` points at (PC = packet start).
Usage: hexdis.py ELF sym1 [sym2 ...]   (or 0xADDR:LEN)"""
import re, subprocess, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from vstr import loads, rd
elf = sys.argv[1]
d, segs = loads(elf)
syms = {}
out = subprocess.run(['rz-bin', '-s', elf], capture_output=True, text=True).stdout
for l in out.splitlines():
    f = l.split()
    if len(f) >= 7 and f[2].startswith('0x'):
        try:
            syms[f[-1]] = (int(f[2], 16), int(f[5]))
        except ValueError:
            pass
addr2sym = {v[0]: k for k, v in syms.items()}
def sval(va):
    b = rd(d, segs, va, 96)
    if b is None:
        return None
    s = b.split(b'\0')[0]
    if len(s) >= 3 and all(32 <= c < 127 or c in (9, 10) for c in s):
        return repr(s.decode())
    if va in addr2sym:
        return '&' + addr2sym[va]
    w = int.from_bytes(b[:4], 'little')
    return 'data@%#x=[%#x]' % (va, w)
for name in sys.argv[2:]:
    if ':' in name and name.startswith('0x'):
        a, n = name.split(':'); a = int(a, 16); n = int(n, 0)
    else:
        a, n = syms[name]
    print('=' * 20, name, hex(a), n)
    dis = subprocess.run(['rizin', '-q', '-e', 'scr.color=0', '-e', 'asm.bytes=false',
                          '-e', 'asm.lines=false', '-e', 'asm.comments=false', '-e', 'asm.xrefs=false',
                          '-c', 'pD %d @ %d' % (n, a), elf], capture_output=True, text=True).stdout
    # packet starts from the parse bits (15:14): 11 or 00 (duplex) end a packet
    starts = set(); p = a
    while p < a + n:
        starts.add(p)
        while p < a + n:
            w = int.from_bytes(rd(d, segs, p, 4), 'little'); p += 4
            if ((w >> 14) & 3) in (0, 3):
                break
    pkt = None
    for l in dis.splitlines():
        m = re.match(r'\s*(0x[0-9a-f]+)\s+(\S)\s+(.*)', l)
        if not m:
            print(l); continue
        va = int(m.group(1), 16); mark = m.group(2); ins = m.group(3)
        if va in starts or pkt is None:
            pkt = va
        note = ''
        for mm in re.finditer(r'add\(PC,##(0x[0-9a-f]+)\)', ins):
            t = pkt + int(mm.group(1), 16)
            note += '  ; -> %#x %s' % (t, sval(t))
        for mm in re.finditer(r'(?:call|jump) (?:sym\.|fcn\.)?(0x[0-9a-f]+)', ins):
            t = int(mm.group(1), 16)
            if t in addr2sym:
                note += '  ; ' + addr2sym[t]
        print('%#07x %s %s%s' % (va, mark, ins, note))
