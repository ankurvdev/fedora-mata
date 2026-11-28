import struct, sys, re
db = {}
for line in open(sys.argv[2], errors="replace"):
    parts = line.rstrip("\n").split(":", 5)
    if len(parts) == 6 and parts[0].isdigit():
        db[int(parts[0])] = (parts[4], parts[5])
def fmt_args(fmt, args):
    out, ai = [], 0
    def rep(m):
        nonlocal ai
        v = args[ai] if ai < len(args) else 0; ai += 1
        c = m.group(0)[-1]
        return ("%x" % v) if c in "xXp" else str(v)
    return re.sub(r"%[-#0-9.]*(?:l|ll|h|hh|z)?[diuxXcsp]", rep, fmt)
def dec99(p):
    nsz, n = p[2] >> 4, p[2] & 0xf
    ts = struct.unpack_from("<Q", p, 4)[0]
    h = struct.unpack_from("<I", p, 12)[0]
    off, args = 18, []
    for _ in range(n):
        args.append(int.from_bytes(p[off:off + nsz], "little")); off += nsz
    f, fmt = db.get(h, ("?", "<hash %d>" % h))
    return ts, f, fmt_args(fmt, args)
d = open(sys.argv[1], "rb").read(); i = 0
while i + 4 <= len(d):
    n = struct.unpack_from("<I", d, i)[0]; p = d[i+4:i+4+n]; i += 4 + n
    if p[0] == 0x98 and len(p) > 8 and p[8] == 0x99: p = p[8:]
    if p[0] != 0x99: continue
    ts, f, msg = dec99(p)
    print("%12d %-28s %s" % (ts & 0xffffffffff, f[-28:], msg))
