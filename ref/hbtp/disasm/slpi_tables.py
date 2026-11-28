#!/usr/bin/env python3
"""Dump the SLPI touch-driver data tables from a reassembled slpi_v2 ELF
(mdt2elf.py fw/modem_a/slpi_v2.mdt slpi.elf; addresses are for this exact image,
slpi_v2.b04 sha256 as in fw/modem_a).
Usage: slpi_tables.py slpi.elf"""
import struct, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from vstr import loads, rd
d, segs = loads(sys.argv[1])
def w(va, n=1): return struct.unpack('<%dI' % n, rd(d, segs, va, 4 * n))
def s(va):
    b = rd(d, segs, va, 80)
    return b.split(b'\0')[0].decode('latin1') if b else None
print('rcinit entry for "improvetouch" @0xb0212c34: name=%r hash=%#x type=%d fn=%#x' %
      ((s(w(0xb0212c34)[0]),) + w(0xb0212c38, 3)))
print('  fn 0xb0178144 = qurt_qdi_devname_register("%s", opener)' % s(0xb0214f08))
names = {0x101: 'PLATFORM_GET_VERSION', 0x102: 'PLATFORM_OPEN', 0x103: 'PLATFORM_CLOSE',
         0x104: 'SPI_OPEN', 0x105: 'SPI_CLOSE', 0x106: 'SPI_XFER', 0x107: 'SPI_SUSPEND',
         0x108: 'GPIO_CONFIG', 0x109: 'GPIO_SET', 0x10a: 'GPIO_GET', 0x10b: 'IRQ_OPEN',
         0x10c: 'IRQ_CLOSE', 0x10d: 'IRQ_ENABLE', 0x10e: 'IRQ_DISABLE', 0x10f: 'IRQ_WAIT',
         0x110: 'NPA_OPEN', 0x111: 'NPA_CLOSE', 0x112: 'NPA_SET', 0x113: 'QDSS_TRACER_REGISTER',
         0x114: 'QDSS_TRACER_UNREGISTER', 0x115: 'QDSS_TRACER_SEND_DATA', 0x116: 'TIMER_OPEN',
         0x117: 'TIMER_CLOSE', 0x118: 'TIMER_START', 0x119: 'TIMER_STOP', 0x11a: 'SET_TIMEOUT',
         0x11b: 'GET_TIME', 0x11c: 'GET_TIMEDIFF', 0x11e: 'NPA_OPEN_UIMAGE',
         0x11f: 'VOTE_UIMAGE_ENTER', 0x120: 'VOTE_UIMAGE_EXIT'}
print('TOUCH_DRIVER QDI invoke: method 2 = open (client object), 0x101.. via table @0xb0214e54')
for i, t in enumerate(w(0xb0214e54, 45)):
    print('  %#x -> %#x %s' % (0x101 + i, t, names.get(0x101 + i, '')))
print('PMIC NPA node /pmic/client/touch_screen (@0xb0282700):')
name, a, b, deps, node, _, _, deptab, ndeps = w(0xb0282700, 9)
print('  name=%r node=%r deps=%d' % (s(name), s(node), ndeps))
for i in range(ndeps):
    r, val, _ = w(deptab + 12 * i, 3)
    print('   ', s(r), hex(val))
