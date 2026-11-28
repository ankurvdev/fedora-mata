#!/usr/bin/python3
# diagcap.py <seconds> <outfile> [mask]: enable modem F3 messages through
# diag-router's unix socket (per-SSID-range masks) and dump raw DIAG packets
# (u32 length prefix + packet) to a file.
import socket, struct, sys, time, collections
FIRST = [0, 500, 1000, 2000, 3000, 4000, 4500, 4600, 5000, 5500, 6000, 6500, 7000,
         7100, 7200, 8000, 8500, 9000, 9500, 10200, 10251, 10300, 10350, 10400, 0xC000]
LAST = [120, 506, 1007, 2008, 3014, 4010, 4573, 4615, 5033, 5516, 6081, 6521, 7003,
        7111, 7201, 8000, 8529, 9008, 9510, 10210, 10255, 10300, 10377, 10416, 0xC063]
secs, out = float(sys.argv[1]), sys.argv[2]
mask = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0x1c   # high|error|fatal
s = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
s.connect(b"\0diag" + b"\0" * 103)
s.settimeout(0.5)
def set_masks(m):
    for a, b in zip(FIRST, LAST):
        n = b - a + 1
        s.send(struct.pack("<BBHHH", 0x7D, 0x04, a, b, 0) + struct.pack("<%dI" % n, *([m] * n)))
set_masks(mask)
cnt = collections.Counter()
end = time.time() + secs
with open(out, "wb") as f:
    while time.time() < end:
        try:
            pkt = s.recv(65536)
        except socket.timeout:
            continue
        if not pkt:
            break
        cnt[pkt[0]] += 1
        f.write(struct.pack("<I", len(pkt)) + pkt)
set_masks(0)
print("packet types:", {hex(k): v for k, v in cnt.most_common(12)})
