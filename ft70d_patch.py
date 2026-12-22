#!/usr/bin/env python3
"""Apply user-interface patches to an FT-70D main-CPU image (EXP v1.11 or USA v1.11).

This file contains only new code written for the patches, as H8SX machine code with the
assembly text next to each instruction. It contains no bytes of the manufacturer's firmware:
the image to patch has to be obtained by the user (see README.md).

Usage:
    python3 ft70d_patch.py --list
    python3 ft70d_patch.py --patches names        INPUT.bin OUTPUT.bin
    python3 ft70d_patch.py --patches names,rfsql  INPUT.bin OUTPUT.bin
    python3 ft70d_patch.py --patches mars_mod      INPUT.bin OUTPUT.bin

INPUT.bin is a decrypted main-CPU image, either the full 1 MiB file or the same file with
only a trailing 0xFF tail removed. names and rfsql require EXP v1.11; mars_mod requires USA
v1.11. The tool refuses any other input. OUTPUT.bin is written truncated to 0x073180 for
EXP (the first 128-byte boundary after the new code) and to 0x072B00 for USA (the first
128-byte boundary after the stock image; mars_mod adds no bytes). It is ready for a flashing
tool that writes the user flash in boot mode. The tool prints the 32-bit sum the radio
reports after flashing.

The EXP patches are explained in the book "FT-70DE Internals", part "Patches". mars_mod is
described in README.md: the USA image places the same routine at a different address.
"""
import argparse
import hashlib
import sys

FLASH = 0x100000                    # user flash of the MCU, 1 MiB

# sha256 of the full 1 MiB image -> (id, label, first unused byte, output length).
# EXP's output length is the first 128-byte boundary after the new code. USA's is the
# first 128-byte boundary after the stock image, because mars_mod adds no bytes.
IMAGES = {
    "18d16a485a6cc5a7f6e00a666664da01f50e4f1c11ca3cbeeb5058dd47023089":
        ("exp", "EXP v1.11", 0x072D8E, 0x073180),
    "ab078a8e665069da1ed44ffea522560ab935eb5d4d573534af386447747f0dc4":
        ("usa", "USA v1.11", 0x072AB6, 0x072B00),
}

# Expected results, per image and combination: SHA-256 of OUTPUT.bin, and the 32-bit sum of
# all bytes of the 1 MiB user flash after programming it (unprogrammed bytes read 0xFF).
EXPECTED = {
    ("exp", ("names",)): ("66040928ce988f00cefadef6c55d793dc0dda6bed510315d3e99bad14341ee2c", 0x0B16E041),
    ("exp", ("names", "rfsql")): ("878293e8f30222886bf5121f8f5874550c2c3921a7c386e605d13b858abeabd6", 0x0B16CFC6),
    ("usa", ("mars_mod",)): ("797b1f827ba6c7fb0d9c0d6994abc9ced584450d945f2e440fdf7f1cb2226e1b", 0x0B1C60F9),
}

BRANCH = {"bra": 0x40, "bhi": 0x42, "bls": 0x43, "bcc": 0x44, "bcs": 0x45, "bne": 0x46, "beq": 0x47}


def a32(x):
    return "%08x" % x


def assemble(block, base):
    """Return (bytes, labels) for a block of (label, hex | ("branch", mnemonic, label), text).

    Short branches are resolved by label in a second pass; their displacement must fit 8 bits.
    """
    off, labels, pos = 0, {}, []
    for label, code, _ in block:
        if label:
            labels[label] = base + off
        pos.append(base + off)
        off += 2 if isinstance(code, tuple) else len(code) // 2
    out = bytearray()
    for (label, code, _), addr in zip(block, pos):
        if isinstance(code, tuple):
            _, mnemonic, dest = code
            d = labels[dest] - (addr + 2)
            if not -128 <= d <= 127:
                raise SystemExit("branch out of range at 0x%06X" % addr)
            out += bytes([BRANCH[mnemonic], d & 0xFF])
        else:
            out += bytes.fromhex(code)
    return bytes(out), labels


# ---------------------------------------------------------------- patch "names" --------------
# Long memory names scroll on the display. Two hooks:
#   0x00B374  the routine that copies the memory name into the display message now jumps to
#             NL_NAME, which copies a 16-character window name[pos .. pos+15] instead of the
#             whole name (pos comes from the firmware's text-scrolling engine).
#   0x00B07E  the call to the message commit (0x009842) at the end of a redraw now goes to
#             NL_COMMIT, which starts, restarts or stops the scrolling engine for the name,
#             then continues into 0x009842.
# New code in free flash at 0x073000; four RAM cells at 0xFF5000-0xFF5003 (an area that no
# absolute reference uses and that is cleared at start-up). No EEPROM access.

CODE_NAMES = 0x073000
NL_L, NL_S, NL_SP, NL_MINE = 0xFF5000, 0xFF5001, 0xFF5002, 0xFF5003
MSG_TYPE = 0xFF3154                  # type byte of the message being composed

NL_NAME = [
    ("NL_NAME", "01006df1", "mov.l er1,@-er7"),
    (None, "01006df2", "mov.l er2,@-er7"),
    (None, "01006df3", "mov.l er3,@-er7"),
    # name length (last character that is neither 0xFF nor a space, + 1) in r2l,
    # sum of the 16 characters in r2h
    (None, "0fd1", "mov.l er5,er1"),
    (None, "0b81", "adds #2,er1"),
    (None, "fa00", "mov.b #0x0,r2l"),
    (None, "f200", "mov.b #0x0,r2h"),
    (None, "fb00", "mov.b #0x0,r3l"),
    ("loop", "6c1c", "mov.b @er1+,r4l"),
    (None, "08c2", "add.b r4l,r2h"),
    (None, "0a0b", "inc r3l"),
    (None, "acff", "cmp.b #0xff,r4l"),
    (None, ("branch", "beq", "blank"), "beq blank"),
    (None, "ac20", "cmp.b #0x20,r4l"),
    (None, ("branch", "beq", "blank"), "beq blank"),
    (None, "0cba", "mov.b r3l,r2l"),
    ("blank", "ab10", "cmp.b #0x10,r3l"),
    (None, ("branch", "bcs", "loop"), "bcs loop"),
    (None, "6aaa" + a32(NL_L), "mov.b r2l,@0x%x:32" % NL_L),
    (None, "6aa2" + a32(NL_S), "mov.b r2h,@0x%x:32" % NL_S),
    # window position: 0, or the engine position 0xFFAA05 if the engine belongs to this
    # patch, is running (0xFFAA07), is not owned by an animation (0xFFAA4C/0xFFAA4D), and is
    # scrolling this very name (same length 0xFFAA06, same sum)
    (None, "f300", "mov.b #0x0,r3h"),
    (None, "6a2c" + a32(NL_MINE), "mov.b @0x%x:32,r4l" % NL_MINE),
    (None, ("branch", "beq", "copy"), "beq copy"),
    (None, "6a0caa07", "mov.b @0xaa07:16,r4l"),
    (None, ("branch", "beq", "copy"), "beq copy"),
    (None, "6a0caa4c", "mov.b @0xaa4c:16,r4l"),
    (None, ("branch", "bne", "copy"), "bne copy"),
    (None, "6a0caa4d", "mov.b @0xaa4d:16,r4l"),
    (None, ("branch", "bne", "copy"), "bne copy"),
    (None, "6a0caa06", "mov.b @0xaa06:16,r4l"),
    (None, "1cac", "cmp.b r2l,r4l"),
    (None, ("branch", "bne", "copy"), "bne copy"),
    (None, "6a2c" + a32(NL_SP), "mov.b @0x%x:32,r4l" % NL_SP),
    (None, "1c2c", "cmp.b r2h,r4l"),
    (None, ("branch", "bne", "copy"), "bne copy"),
    (None, "6a03aa05", "mov.b @0xaa05:16,r3h"),
    # the two character-set bytes, then the 16-character window (0xFF past the end)
    ("copy", "01006b06bc44", "mov.l @0xbc44:16,er6"),
    (None, "7a160000001d", "add.l #0x1d,er6"),
    (None, "685c", "mov.b @er5,r4l"),
    (None, "68ec", "mov.b r4l,@er6"),
    (None, "6e5c0001", "mov.b @(0x1:16,er5),r4l"),
    (None, "6eec0001", "mov.b r4l,@(0x1:16,er6)"),
    (None, "0b86", "adds #2,er6"),
    (None, "fb00", "mov.b #0x0,r3l"),
    ("window", "0c3c", "mov.b r3h,r4l"),
    (None, "08bc", "add.b r3l,r4l"),
    (None, "ac10", "cmp.b #0x10,r4l"),
    (None, ("branch", "bcc", "pad"), "bcc pad"),
    (None, "0fd1", "mov.l er5,er1"),
    (None, "0b81", "adds #2,er1"),
    (None, "1aa2", "sub.l er2,er2"),
    (None, "0cca", "mov.b r4l,r2l"),
    (None, "0aa1", "add.l er2,er1"),
    (None, "681c", "mov.b @er1,r4l"),
    (None, ("branch", "bra", "store"), "bra store"),
    ("pad", "fcff", "mov.b #0xff,r4l"),
    ("store", "68ec", "mov.b r4l,@er6"),
    (None, "0b06", "adds #1,er6"),
    (None, "0a0b", "inc r3l"),
    (None, "ab10", "cmp.b #0x10,r3l"),
    (None, ("branch", "bcs", "window"), "bcs window"),
    # exit state as left by the original routine: r4 = 1, er5 = source + 0x12, er6 = message
    (None, "01006d73", "mov.l @er7+,er3"),
    (None, "01006d72", "mov.l @er7+,er2"),
    (None, "01006d71", "mov.l @er7+,er1"),
    (None, "7a1500000012", "add.l #0x12,er5"),
    (None, "79040000", "mov.w #0x0,r4"),
    (None, "01006b06bc44", "mov.l @0xbc44:16,er6"),
    (None, "7a1600000000", "add.l #0x0,er6"),
    (None, "fc01", "mov.b #0x1,r4l"),
    (None, "68ec", "mov.b r4l,@er6"),
    (None, "5470", "rts"),
]

NL_COMMIT = [
    # length of the name composed in this redraw (0 if none), then clear it for the next one
    ("NL_COMMIT", "6a2a" + a32(NL_L), "mov.b @0x%x:32,r2l" % NL_L),
    (None, "fc00", "mov.b #0x0,r4l"),
    (None, "6aac" + a32(NL_L), "mov.b r4l,@0x%x:32" % NL_L),
    # only the main frequency/name message (type 0xF1) decides
    (None, "6a2c" + a32(MSG_TYPE), "mov.b @0x%x:32,r4l" % MSG_TYPE),
    (None, "acf1", "cmp.b #0xf1,r4l"),
    (None, ("branch", "bne", "done"), "bne done"),
    # the engine is in use by an animation: give it up
    (None, "6a0caa4c", "mov.b @0xaa4c:16,r4l"),
    (None, ("branch", "bne", "yield"), "bne yield"),
    (None, "6a0caa4d", "mov.b @0xaa4d:16,r4l"),
    (None, ("branch", "bne", "yield"), "bne yield"),
    # six characters or fewer: nothing to scroll
    (None, "aa06", "cmp.b #0x6,r2l"),
    (None, ("branch", "bls", "short"), "bls short"),
    # long name: take the engine, unless it already scrolls this same name
    (None, "6a2c" + a32(NL_MINE), "mov.b @0x%x:32,r4l" % NL_MINE),
    (None, ("branch", "beq", "take"), "beq take"),
    (None, "6a0caa07", "mov.b @0xaa07:16,r4l"),
    (None, ("branch", "beq", "take"), "beq take"),
    (None, "6a0caa06", "mov.b @0xaa06:16,r4l"),
    (None, "1cac", "cmp.b r2l,r4l"),
    (None, ("branch", "bne", "take"), "bne take"),
    (None, "6a2c" + a32(NL_S), "mov.b @0x%x:32,r4l" % NL_S),
    (None, "6a24" + a32(NL_SP), "mov.b @0x%x:32,r4h" % NL_SP),
    (None, "1c4c", "cmp.b r4h,r4l"),
    (None, ("branch", "beq", "done"), "beq done"),
    # last position = name length (the name leaves the window entirely), request a start
    ("take", "6a8aaa06", "mov.b r2l,@0xaa06:16"),
    (None, "6a2c" + a32(NL_S), "mov.b @0x%x:32,r4l" % NL_S),
    (None, "6aac" + a32(NL_SP), "mov.b r4l,@0x%x:32" % NL_SP),
    (None, "fc01", "mov.b #0x1,r4l"),
    (None, "6aac" + a32(NL_MINE), "mov.b r4l,@0x%x:32" % NL_MINE),
    (None, "6a18817e7030", "bset #0x3,@0x817e:16"),
    (None, ("branch", "bra", "done"), "bra done"),
    # short or no name: if the engine is ours, request a stop
    ("short", "6a2c" + a32(NL_MINE), "mov.b @0x%x:32,r4l" % NL_MINE),
    (None, ("branch", "beq", "done"), "beq done"),
    (None, "6a18817e7060", "bset #0x6,@0x817e:16"),
    ("yield", "fc00", "mov.b #0x0,r4l"),
    (None, "6aac" + a32(NL_MINE), "mov.b r4l,@0x%x:32" % NL_MINE),
    # continue into the original message commit
    ("done", "5a009842", "jmp @0x9842:24"),
]


def patch_names():
    """[(address, new bytes, description)] for the scrolling-names patch."""
    b_name, l_name = assemble(NL_NAME, CODE_NAMES)
    base_commit = CODE_NAMES + len(b_name) + (len(b_name) & 1)
    b_commit, l_commit = assemble(NL_COMMIT, base_commit)
    return [
        (0x00B374, bytes.fromhex("5a%06x" % l_name["NL_NAME"] + "0000"),
         "jmp @NL_NAME + nop (was: mov.l @0xbc44:16,er6)"),
        (0x00B07E, bytes.fromhex("5e%06x" % l_commit["NL_COMMIT"]),
         "jsr @NL_COMMIT (was: jsr @0x9842)"),
        (CODE_NAMES, b_name, "NL_NAME"),
        (base_commit, b_commit, "NL_COMMIT"),
    ]


# ---------------------------------------------------------------- patch "rfsql" --------------
# [F] then [GM] opens the RF SQL setting, and the noise squelch gets a fixed hysteresis.
#   0x01028A  entry for [GM] in the key row used after [F] (was the "no action" handler
#             0x037976) now points to SQL_GM.
#   0x02BBFC  in the noise-squelch decision, the hysteresis byte H5 read from the calibration
#             copy is replaced by a constant: "mov.b #8,r6h" + "nop". The decision is
#             unchanged: open at threshold - 4, close above threshold + 4. The calibration in
#             the EEPROM is not touched; it is just no longer read for this value.
# New code at 0x073160; it writes only the RAM cell 0xFFB1D4 (set-mode position).

CODE_RFSQL = 0x073160
HYSTERESIS = 8                      # A/D counts, about two squelch levels
OPEN_ITEM, END_SHIFT, BEEP_AND_END = 0x012AD6, 0x01D598, 0x01D5A4

SQL_GM = [
    # context + 5 = 0 (memory-only mode): beep and end the [F] shift, like [F]+digit
    ("SQL_GM", "6e0c0005", "mov.b @(0x5:16,er0),r4l"),
    (None, "ac00", "cmp.b #0x0,r4l"),
    (None, ("branch", "bne", "open"), "bne open"),
    (None, "5a%06x" % BEEP_AND_END, "jmp @0x%x:24" % BEEP_AND_END),
    # open set-mode state 0x5D (RF SQL) at list position 0x36; key code 0xFF (no real key)
    ("open", "fb5d", "mov.b #0x5d,r3l"),
    (None, "f3ff", "mov.b #0xff,r3h"),
    (None, "fc36", "mov.b #0x36,r4l"),
    (None, "6a8cb1d4", "mov.b r4l,@0xb1d4:16"),
    (None, "5e%06x" % OPEN_ITEM, "jsr @0x%x:24" % OPEN_ITEM),
    (None, "5a%06x" % END_SHIFT, "jmp @0x%x:24" % END_SHIFT),
]


def patch_rfsql():
    """[(address, new bytes, description)] for the [F]+GM / hysteresis patch."""
    b, labels = assemble(SQL_GM, CODE_RFSQL)
    return [
        (0x01028A, labels["SQL_GM"].to_bytes(4, "big"), "key row after [F], entry GM -> SQL_GM"),
        (0x02BBFC, bytes([0xF6, HYSTERESIS, 0x00, 0x00]),
         "mov.b #%d,r6h + nop (was: H5 from the calibration copy)" % HYSTERESIS),
        (CODE_RFSQL, b, "SQL_GM"),
    ]


# ---------------------------------------------------------------- patch "mars_mod" -----------
# USA v1.11. The debounce at 0x00CED2 samples PORTD bit 3 (the SELECT strap) twice and
# returns that bit in r5l. bst copies the sampled bit; bist copies its opposite. Changing
# both copies leaves the comparison intact, so every return carries the inverted bit and
# the same Z flag as before. The EXP image has this routine at 0x00CEC4, so the address
# is not the one in the book. Nothing is relocated, and the patch writes no RAM and no
# EEPROM. Startup compares a stable result with the value stored at 0xFF8011 and, on a
# mismatch, jumps to the EEPROM re-initialization at 0x00CCEE.

def patch_mars_mod():
    """[(address, new bytes, description)] for the inverted SELECT read."""
    return [
        (0x00CED8, bytes.fromhex("678d"), "bist #0,r5l (was: bst #0,r5l)"),
        (0x00CEE0, bytes.fromhex("6785"), "bist #0,r5h (was: bst #0,r5h)"),
    ]


PATCHES = {
    "exp": {
        "names": ("long memory names scroll on the display", patch_names),
        "rfsql": ("[F]+[GM] opens RF SQL; fixed noise-squelch hysteresis (needs names)", patch_rfsql),
    },
    "usa": {
        "mars_mod": ("the SELECT strap is read inverted (USA v1.11)", patch_mars_mod),
    },
}


def load_input(path):
    data = open(path, "rb").read()
    if len(data) > FLASH:
        raise SystemExit("input: longer than the 1 MiB user flash")
    full = data + b"\xff" * (FLASH - len(data))
    found = IMAGES.get(hashlib.sha256(full).hexdigest())
    if not found:
        raise SystemExit("input: SHA-256 does not match the decrypted EXP v1.11 or USA v1.11 image")
    image_id, label, free, end = found
    if any(b != 0xFF for b in data[free:]):
        raise SystemExit("input: not a truncated or full %s image (tail)" % label)
    return image_id, label, free, end, bytearray(full)


def apply(img, image_id, chosen, free, end):
    used = set()
    for name in chosen:
        for addr, new, desc in PATCHES[image_id][name][1]():
            span = set(range(addr, addr + len(new)))
            if span & used:
                raise SystemExit("patches overlap at 0x%06X" % addr)
            if addr >= free and any(b != 0xFF for b in img[addr:addr + len(new)]):
                raise SystemExit("free flash at 0x%06X is not empty" % addr)
            used |= span
            img[addr:addr + len(new)] = new
            print("  0x%06X  %3d bytes  %s" % (addr, len(new), desc))
    if any(b != 0xFF for b in img[end:]):
        raise SystemExit("patched image extends past 0x%06X" % end)
    return bytes(img)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--list", action="store_true", help="list the patches and exit")
    ap.add_argument("--patches", help="comma-separated: names | names,rfsql | mars_mod")
    ap.add_argument("input", nargs="?")
    ap.add_argument("output", nargs="?")
    a = ap.parse_args()
    if a.list:
        for image_id, patches in PATCHES.items():
            print(image_id.upper())
            for k, (desc, _) in patches.items():
                print("  %-6s %s" % (k, desc))
        return
    if not (a.patches and a.input and a.output):
        ap.error("--patches, INPUT and OUTPUT are required")
    chosen = tuple(p.strip() for p in a.patches.split(","))
    image_id, label, free, end, img = load_input(a.input)
    if (image_id, chosen) not in EXPECTED:
        accepted = ", ".join(",".join(k) for img_id, k in EXPECTED if img_id == image_id)
        raise SystemExit("%s accepts: %s" % (label, accepted))
    print("input: %s, SHA-256 verified" % label)
    full = apply(img, image_id, chosen, free, end)
    out = full[:end]
    sha, flash_sum = EXPECTED[(image_id, chosen)]
    if hashlib.sha256(out).hexdigest() != sha:
        raise SystemExit("output: SHA-256 differs from the expected result; nothing written")
    assert (sum(full) & 0xFFFFFFFF) == flash_sum
    open(a.output, "wb").write(out)
    print("written %s: %d bytes (0x%06X)" % (a.output, len(out), len(out)))
    print("SHA-256 %s" % sha)
    print("after flashing, the radio must report the user-flash sum 0x%08X" % flash_sum)


if __name__ == "__main__":
    sys.exit(main())
