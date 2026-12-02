#!/usr/bin/env python3
"""Enable the firmware's hidden timed VOL mode in a CHIRP clone image of an FT-70D.

The stock firmware has a timed volume mode: with bit 7 of EEPROM 0x0622 set, pressing and
releasing VOL makes the dial control the volume until 3 s pass without a dial step. No menu
item changes that bit, but the byte is part of the clone, at offset 0x4EC of a CHIRP .img.
This script changes only that bit and the clone checksum. It does not modify the firmware
and does not talk to the radio.

Usage:
    python3 timed_vol.py READ.img                 (check the file, show the current state)
    python3 timed_vol.py READ.img --on  COPY.img  (write a copy with timed VOL enabled)
    python3 timed_vol.py READ.img --off COPY.img  (write a copy with timed VOL disabled)

READ.img is the file CHIRP saves after reading the radio, unchanged. The input file is never
modified; the copy differs from it in exactly two bytes (0x4EC and the checksum).
"""
import argparse
import pathlib
import sys

STREAM = 65227                      # clone stream: 10-byte header + EEPROM 0x0140-0xFFFF + sum
OFFSET, BIT = 0x4EC, 7              # EEPROM 0x0622 = .img 0x0622 - 0x136
CHIRP_TAG = b"\x00\xffchirp\xeeimg\x00\x01"   # CHIRP metadata that follows the stream


def check(data):
    """Return a list of problems with the content of a CHIRP .img of an FT-70D."""
    problems = []
    if not data.startswith(b"AH51G"):
        problems.append("does not start with AH51G: not an FT-70D clone image")
    if len(data) < STREAM:
        problems.append("%d bytes long, at least %d expected" % (len(data), STREAM))
    elif data[STREAM:] and not data[STREAM:].startswith(CHIRP_TAG):
        problems.append("no CHIRP metadata after byte %d: unknown format" % STREAM)
    elif sum(data[:STREAM - 1]) & 0xFF != data[STREAM - 1]:
        problems.append("wrong checksum: not a good read of the radio")
    return problems


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("img")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--on", metavar="COPY")
    g.add_argument("--off", metavar="COPY")
    a = ap.parse_args()
    data = pathlib.Path(a.img).read_bytes()
    problems = check(data)
    if problems:
        for p in problems:
            print("  x " + p)
        sys.exit("image refused")
    v = data[OFFSET]
    print("checksum OK; byte 0x%X = 0x%02X: timed VOL %s, WX ALT %s"
          % (OFFSET, v, "ON" if v >> BIT & 1 else "off", "ON" if v & 0x10 else "off"))
    print("check: WX ALT shown here must match the WX ALT item in the radio's set mode")
    out = a.on or a.off
    if not out:
        return
    out = pathlib.Path(out)
    if out.exists():
        sys.exit("%s already exists: not overwritten" % out)
    new = bytearray(data)
    if a.on:
        new[OFFSET] |= 1 << BIT
    else:
        new[OFFSET] &= ~(1 << BIT) & 0xFF
    new[STREAM - 1] = sum(new[:STREAM - 1]) & 0xFF
    if new == data:
        print("the bit is already in the requested state: no copy written")
        return
    out.write_bytes(bytes(new))
    back = out.read_bytes()
    changed = [k for k in range(len(data)) if back[k] != data[k]]
    if check(back) or not set(changed) <= {OFFSET, STREAM - 1} or OFFSET not in changed:
        out.unlink()
        sys.exit("verification of the copy failed: copy deleted")
    print("written %s: byte 0x%X 0x%02X -> 0x%02X, checksum 0x%02X -> 0x%02X"
          % (out, OFFSET, data[OFFSET], back[OFFSET], data[STREAM - 1], back[STREAM - 1]))


if __name__ == "__main__":
    main()
