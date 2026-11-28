import struct, sys, re
d = open(sys.argv[1], "rb").read(); i = 0
while i + 4 <= len(d):
    n = struct.unpack_from("<I", d, i)[0]; p = d[i+4:i+4+n]; i += 4 + n
    if p[0] != 0x79: continue
    nargs = p[2]
    ts = struct.unpack_from("<Q", p, 4)[0]
    line, ssid = struct.unpack_from("<HH", p, 12)
    args = struct.unpack_from("<%di" % nargs, p, 20)
    rest = p[20 + 4 * nargs:]
    parts = rest.split(b"\0")
    fmt = parts[0].decode(errors="replace"); fn = parts[1].decode(errors="replace") if len(parts) > 1 else ""
    try:
        msg = re.sub(r"%(?:l|ll|h)?[dxuX]", "%d", fmt.replace("%lu","%u")) % tuple(args[:fmt.count("%")])
    except Exception:
        msg = fmt + " " + str(args)
    print("%-6d %-24s %s" % (ssid, fn[-24:], msg))
