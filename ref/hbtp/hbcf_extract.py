#!/usr/bin/env python3
"""hbcf_extract.py - extract the exact blobs the vendor HBTP stack feeds the DSP skel.

The vendor flow (reverse engineered from libhbtpfrmwk.so / libhbtpdsp.so, 2026-10):

  PA_DownloadFirmware(ctx, qtc800s_dsp.bin)   # file passed verbatim, 20480 bytes
  PA_Init(ctx)                                 # no config argument
  setPAParam(map) -> PA_SetParams(ctx, pkt)    # pkt = HBCFWriter re-serialization
                                               #       of the whole parsed config map

So only ONE blob has to be derived here: the SetParams packet. The AFE firmware
(qtc800s_dsp.bin) is already a standalone file and is handed to DownloadFirmware
unchanged.

The config container format ('ImTc') is confirmed against the file's own CkSm
sub-packet (each data sub-packet carries SHA1(salt || subpacket); all 10 verify).

This script can emit, for hbtpcfg_qtc800s.dat:
  --setparams-raw   : the original file bytes (simplest; the skel parser ignores
                      the trailing CkSm sub-packet, so this is a safe SetParams arg)
  --setparams-reser : a HBCFWriter-faithful re-serialization (meta + data
                      sub-packets, CkSm dropped), matching what the vendor daemon
                      actually passes. Use if the skel rejects the raw file.

Usage:
  hbcf_extract.py <hbtpcfg_qtc800s.dat> --setparams-raw   > setparams.bin
  hbcf_extract.py <hbtpcfg_qtc800s.dat> --setparams-reser > setparams.bin
  hbcf_extract.py <hbtpcfg_qtc800s.dat> --dump            # structure summary
  hbcf_extract.py <hbtpcfg_qtc800s.dat> --verify          # re-check SHA1 checksums
"""
import struct, sys, hashlib

# salt used by HBCFParser::verifyWithChecksum (libhbtpfrmwk.so @0x2d5a4, 13 bytes)
SHA1_SALT = bytes.fromhex('a013da84a49b6b1aa5020356cc')
MAGIC = b'ImTc'
PKT_ID = 0xa000          # top packet id (HBCFWriter::open)
CKSM = 0x6d536b43        # 'CkSm' sub-packet id (checksums, not sent to the DSP)

# wire type (top byte of the entry id word) -> name
WIRE = {0: 'blob', 1: 'u32', 2: 'i32', 3: 'u16', 4: 'i16', 5: 'f32',
        6: 'bool', 7: 'str', 8: 'set', 9: 'array', 10: 'u8', 11: 'i8'}
FIXED = {'u32': 4, 'i32': 4, 'u16': 2, 'i16': 2, 'f32': 4, 'bool': 1, 'u8': 1, 'i8': 1}


def _val(d, p):
    w0, ln = struct.unpack_from('<II', d, p)
    t = w0 >> 24
    data = bytes(d[p + 8:p + ln])
    typ = WIRE.get(t, 'raw%d' % t)
    if typ in FIXED:
        data = data[:FIXED[typ]]
    return (typ, data)


def _entries(d, p, end):
    """Parse a flat entry list into an ordered dict keyed by entry id (int)."""
    m = {}
    q = p
    while q + 8 <= end:
        w0, ln = struct.unpack_from('<II', d, q)
        t = w0 >> 24
        i = w0 & 0xffffff
        if ln < 8 or q + ln > end:
            break
        if i != 0xffffff:
            if t == 8:
                m[i] = ('set', _entries(d, q + 8, q + ln))
            elif t == 9:
                m[i] = ('array', _arr(d, q + 8, q + ln))
            else:
                m[i] = _val(d, q)
        q += ln
    return m


def _arr(d, p, end):
    out = []
    q = p
    while q + 8 <= end:
        w0, ln = struct.unpack_from('<II', d, q)
        t = w0 >> 24
        if t == 8:
            out.append(('set', _entries(d, q + 8, q + ln)))
        elif t == 9:
            out.append(('array', _arr(d, q + 8, q + ln)))
        else:
            out.append(_val(d, q))
        q += ln
    return out


def parse(d):
    assert d[:4] == MAGIC, 'not an ImTc config'
    pid, _z, tot = struct.unpack_from('<III', d, 4)
    assert pid == PKT_ID, 'bad packet id %#x' % pid
    subs = []           # (sub_id, offset, length)
    q = 16
    while q + 8 <= len(d):
        sid, ln = struct.unpack_from('<II', d, q)
        subs.append((sid, q, ln))
        q += ln
    return subs


def verify(d):
    subs = parse(d)
    want = {}
    for sid, q, ln in subs:
        if sid != CKSM:
            continue
        arr = _entries(d, q + 8, q + ln).get(2)
        if arr and arr[0] == 'array':
            for el in arr[1]:
                m = el[1]
                k = next(v for kk, v in m.items() if v[0] == 'u32')
                b = next(v for kk, v in m.items() if v[0] == 'blob')
                want[struct.unpack('<I', k[1])[0]] = b[1]
    ok = True
    for sid, q, ln in subs:
        if sid == CKSM:
            continue
        h = hashlib.sha1(SHA1_SALT + d[q:q + ln]).digest()
        good = want.get(sid) == h
        ok = ok and (good or sid not in want)
        print('%#010x %-10s %s' % (sid, struct.pack('<I', sid), 'OK' if good else 'NO-CKSM'))
    return ok


# ---- HBCFWriter-faithful re-serializer (drops CkSm, keeps everything else) ----
def _w_value(typ, data, ident):
    wt = {v: k for k, v in WIRE.items()}[typ]
    return struct.pack('<II', (wt << 24) | (ident & 0xffffff), len(data) + 8) + data


def _w_set(m, ident):
    body = b''.join(_w_any(v, k) for k, v in m.items())
    return struct.pack('<II', 0x08000000 | (ident & 0xffffff), len(body) + 8) + body


def _w_array(a, ident):
    body = b''.join(_w_any(v, 0) for v in a)
    return struct.pack('<II', 0x09000000 | (ident & 0xffffff), len(body) + 8) + body


def _w_any(v, ident):
    if v[0] == 'set':
        return _w_set(v[1], ident)
    if v[0] == 'array':
        return _w_array(v[1], ident)
    return _w_value(v[0], v[1], ident)


def reserialize(d):
    """Re-emit meta + data sub-packets (CkSm dropped), as HBCFWriter would."""
    subs = parse(d)
    out = b''
    for sid, q, ln in subs:
        if sid == CKSM:
            continue
        m = _entries(d, q + 8, q + ln)
        body = b''.join(_w_any(v, k) for k, v in m.items())
        out += struct.pack('<II', sid, len(body) + 8) + body
    return MAGIC + struct.pack('<III', PKT_ID, 0, len(out) + 12) + out


def dump(d):
    subs = parse(d)
    for sid, q, ln in subs:
        tag = {0x6174656d: 'meta', CKSM: 'CkSm'}.get(sid, '')
        print('sub %#010x %-10r len %6d  %s' % (sid, struct.pack('<I', sid), ln, tag))


if __name__ == '__main__':
    path = sys.argv[1]
    mode = sys.argv[2] if len(sys.argv) > 2 else '--dump'
    d = open(path, 'rb').read()
    if mode == '--verify':
        sys.exit(0 if verify(d) else 1)
    elif mode == '--dump':
        dump(d)
    elif mode == '--setparams-raw':
        sys.stdout.buffer.write(d)
    elif mode == '--setparams-reser':
        sys.stdout.buffer.write(reserialize(d))
    else:
        sys.exit('unknown mode ' + mode)
