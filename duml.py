#!/usr/bin/env python3
"""Send one DUML command to DJI Goggles 3 over the USB serial port and print the replies.

  duml.py <dst> <cmd_set> <cmd_id> [hex payload]      e.g. duml.py 0x0e 0x00 0x01
  duml.py --sdr "help"                                 text command to the Sparrow2 radio shell

Framing from grom-labs/toolya core/src/lib.rs. Port: the CDC serial the goggles expose next to ADB.
"""
import glob, os, select, sys, termios, time, tty

HOST = 0x2A  # PC, as toolya sends


def _table(poly, width):
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ poly if c & 1 else c >> 1
        t.append(c & ((1 << width) - 1))
    return t


T8, T16 = _table(0x8C, 8), _table(0x8408, 16)


def crc8(b, c=0x77):
    for x in b:
        c = T8[c ^ x]
    return c


def crc16(b, c=0x3692):
    for x in b:
        c = T16[(c ^ x) & 0xFF] ^ (c >> 8)
    return c


def packet(dst, cmd_set, cmd_id, payload=b"", ack=0x40, seq=0x2711):
    body = bytes([HOST, dst, seq & 0xFF, seq >> 8, ack, cmd_set, cmd_id]) + payload
    n = len(body) + 6
    hdr = bytes([0x55, n & 0xFF, ((n >> 8) & 3) | 4])
    f = hdr + bytes([crc8(hdr)]) + body
    c = crc16(f)
    return f + bytes([c & 0xFF, c >> 8])


# toolya's verified ADB-enable packet: if this fails our framing is wrong, so never send.
assert packet(0x1B, 0x07, 0x64, b"\x01").hex() == "550e04662a1b112740076401349d"


def frames(buf):
    """Yield (frame, rest) for every CRC-valid DUML frame in buf."""
    i = 0
    while (i := buf.find(b"\x55", i)) != -1 and i + 4 <= len(buf):
        n = buf[i + 1] | (buf[i + 2] & 3) << 8
        f = buf[i:i + n]
        if n >= 13 and len(f) == n and crc8(f[:3]) == f[3] and crc16(f[:-2]) == f[-2] | f[-1] << 8:
            yield f
            i += n
        else:
            i += 1


def send(dst, cmd_set, cmd_id, payload=b"", wait=2.0):
    port = (glob.glob("/dev/cu.usbmodem*") or sys.exit("no /dev/cu.usbmodem* - goggles plugged in?"))[0]
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
    try:
        tty.setraw(fd)
        termios.tcflush(fd, termios.TCIOFLUSH)
        seq = int(time.time()) & 0xFFFF
        os.write(fd, packet(dst, cmd_set, cmd_id, payload, seq=seq))
        buf, end = b"", time.time() + wait
        while time.time() < end:
            if select.select([fd], [], [], 0.1)[0]:
                buf += os.read(fd, 65536)
    finally:
        os.close(fd)
    replies = []
    for f in frames(buf):
        src, rdst, rseq, rtype, rset, rid, pl = f[4], f[5], f[6] | f[7] << 8, f[8], f[9], f[10], f[11:-2]
        mine = rseq == seq and rset == cmd_set and rid == cmd_id and rtype & 0x80
        print(f"{'>> ' if mine else '   '}src={src:#04x} dst={rdst:#04x} seq={rseq:#06x} type={rtype:#04x} "
              f"set={rset:#04x} id={rid:#04x} payload={pl.hex()}")
        if mine:
            replies.append(pl)
    if not buf:
        print("no bytes back")
    return replies


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--sdr"]:
        # sdr_shell's own framing: cmd set 0x9, id 0x55, payload 00640018 + text + \r, to host 14 (own S2)
        for r in send(0x0E, 0x09, 0x55, bytes.fromhex("00640018") + (" ".join(a[1:]) + "\r").encode(), wait=3):
            print(r[1:].decode("ascii", "replace"))  # first byte is the return code
    elif len(a) >= 3:
        send(int(a[0], 0), int(a[1], 0), int(a[2], 0), bytes.fromhex(a[3] if len(a) > 3 else ""))
    else:
        sys.exit(__doc__)
