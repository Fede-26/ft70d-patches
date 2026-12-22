#!/usr/bin/env python3
"""Write memory names of up to 16 characters into a CHIRP clone image of an FT-70D.

The memory record holds 16 characters, but the radio's editor and CHIRP stop at six. This
script reads the names from a CSV file and writes them into a copy of the image. It changes
only the names of memories that already exist, and the clone checksum. It does not talk to
the radio. The `names` firmware patch is needed to see more than the first six characters.

Usage:
    python3 long_names.py READ.img --export names.csv            (save the current names)
    python3 long_names.py READ.img --names names.csv LONG.img    (write a copy with new names)

names.csv has two columns, `memory` (1-900) and `name`. Memories that are not listed keep
their name; an empty name clears it. READ.img is the file CHIRP saves after reading the radio.
The input file is never modified.
"""
import argparse
import csv
import pathlib
import sys

from timed_vol import STREAM, check

MEMORIES = 900
FLAGS = 0x280A                      # EEPROM 0x2940: one flag byte per memory
RECORDS, RECORD = 0x2D4A, 32        # EEPROM 0x2E80: one 32-byte record per memory
CHARSET, NAME, LENGTH = 6, 8, 16    # in the record: 2 character-set bytes, then the name
# Printable ASCII without the characters that the display font leaves blank. Lowercase is
# blank too: names are converted to uppercase.
ALLOWED = set("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+,-/:<=>?@[\\]_")


def record(n):
    return RECORDS + RECORD * (n - 1)


def exists(data, n):
    return data[FLAGS + n - 1] & 3 == 3     # the firmware wants both bits


def read_name(data, n):
    start = record(n) + NAME
    # latin-1 maps every byte to one character, so an unusual name survives export and reuse
    return data[start:start + LENGTH].rstrip(b"\xff").decode("latin-1")


def load_csv(path):
    """Return ({memory: name}, problems)."""
    names, problems = {}, []
    with open(path, newline="", encoding="utf-8-sig") as f:     # -sig: Excel writes a BOM
        rows = csv.DictReader(f)
        if not {"memory", "name"} <= set(rows.fieldnames or ()):
            return {}, ["the first line must be: memory,name (separated by a comma)"]
        for row in rows:
            where = "line %d: " % rows.line_num
            number = (row["memory"] or "").strip()
            if not (number.isascii() and number.isdigit() and 1 <= int(number) <= MEMORIES):
                problems.append(where + "memory %r is not a number from 1 to 900" % number)
            elif row["name"] is None or None in row:
                problems.append(where + "two columns expected (quote names with a comma)")
            elif int(number) in names:
                problems.append(where + "memory %s is listed twice" % number)
            else:
                names[int(number)] = row["name"]
    return names, problems


def apply(data, names):
    """Return (new image, changed memories, problems)."""
    new, changed, problems = bytearray(data), [], []
    for n, name in sorted(names.items()):
        if not exists(data, n):
            problems.append("memory %d does not exist in the image" % n)
            continue
        old = read_name(data, n)
        if name == old:
            continue                # before the checks: an unchanged name is always accepted
        name = name.rstrip().upper()
        bad = "".join(sorted(set(name) - ALLOWED))
        if len(name) > LENGTH:
            problems.append("memory %d: %r is longer than %d characters" % (n, name, LENGTH))
        elif bad:
            problems.append("memory %d: %r has characters the radio cannot show: %s"
                            % (n, name, bad))
        elif name != old:
            start = record(n)
            new[start + CHARSET:start + NAME] = b"\0\0"     # as CHIRP does on a rename
            new[start + NAME:start + NAME + LENGTH] = name.encode("ascii").ljust(LENGTH, b"\xff")
            changed.append(n)
    new[STREAM - 1] = sum(new[:STREAM - 1]) & 0xFF
    return bytes(new), changed, problems


def refuse(problems, what):
    if problems:
        for p in problems:
            print("  x " + p)
        sys.exit(what)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("img")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--export", metavar="CSV")
    g.add_argument("--names", nargs=2, metavar=("CSV", "COPY"))
    a = ap.parse_args()
    data = pathlib.Path(a.img).read_bytes()
    refuse(check(data), "image refused")
    out = pathlib.Path(a.export or a.names[1])
    if out.exists():
        sys.exit("%s already exists: not overwritten" % out)

    if a.export:
        found = [n for n in range(1, MEMORIES + 1) if exists(data, n)]
        with open(out, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["memory", "name"])
            w.writerows([n, read_name(data, n)] for n in found)
        print("written %s: %d memories" % (out, len(found)))
        return

    names, problems = load_csv(a.names[0])
    refuse(problems, "names refused, nothing written")
    new, changed, problems = apply(data, names)
    refuse(problems, "names refused, nothing written")
    if not changed:
        print("all names are already as requested: no copy written")
        return
    out.write_bytes(new)
    for n in changed:
        print("%3d  %-16s -> %s" % (n, read_name(data, n), read_name(new, n)))
    print("written %s: %d names changed" % (out, len(changed)))


if __name__ == "__main__":
    main()
