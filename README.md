# FT-70D firmware patches

User-interface patches for the main-CPU firmware of the Yaesu FT-70D family (FT-70DE / FT-70DR),
**EXP image, version 1.11**. They are applied by a small script to an image that the user
obtains from the official updater; this repository contains no manufacturer firmware.

| patch | what it changes |
|---|---|
| `names` | memory names longer than six characters scroll on the display, up to the 16 characters the memory record holds |
| `names,rfsql` | the above, plus: [F] then [GM] opens the RF SQL setting, and the noise squelch gets a fixed hysteresis of 8 A/D counts instead of the calibration value |

Two more scripts work on the codeplug (a CHIRP `.img` file), not on the firmware:

- `long_names.py` writes memory names of up to 16 characters, which the `names` patch needs
  (see [Long names](#long-names));
- `timed_vol.py` enables a timed VOL mode that the stock firmware already contains, by changing
  one bit. CHIRP can now do the same (see [Timed VOL](#timed-vol-codeplug-only)).

How each patch works (hooks, new code, RAM cells, what was verified) is explained in the book
**FT-70DE Internals**, part *Patches*: <https://fede-26.github.io/ft70de-internals/patches/>.

## Disclaimer

This is independent work, not affiliated with or endorsed by Yaesu. The software is provided
"as is", without warranty of any kind (see `LICENSE`). Modifying the firmware of a radio
may void its warranty and may affect its type approval. You use these patches entirely at
your own risk; the authors are not liable for any damage to equipment, loss of data, or
consequence of use. Check the rules that apply to your licence and country before using a
modified radio.

## Requirements

- Python 3 (standard library only).
- The decrypted main-CPU image **EXP v1.11** (1,048,576 bytes, SHA-256
  `18d16a485a6cc5a7f6e00a666664da01f50e4f1c11ca3cbeeb5058dd47023089`). It can be extracted
  from the official updater with the open-source tool
  [porkchop](https://github.com/landaire/porkchop). The image is not distributed here.
- A tool that writes a plain image to the radio in boot mode (program switch), for example
  [radio_tool](https://github.com/v0l/radio_tool). See the book's page
  [Flashing and recovery](https://fede-26.github.io/ft70de-internals/image/flashing/).

Other versions and the USA image are different compilations: the script refuses them.

## Use

```sh
python3 ft70d_patch.py --list
python3 ft70d_patch.py --patches names,rfsql decrypted.bin patched.bin
```

The script:

1. checks the SHA-256 of the input (the full 1 MiB image, or the same image truncated with
   only `0xFF` removed);
2. checks that the free flash used by the new code is empty, and that no two patches overlap;
3. writes the hooks and the new code;
4. compares the result with the expected SHA-256 and writes nothing if it differs;
5. writes the output truncated to `0x073180` bytes (the first 128-byte boundary after the new
   code) and prints the 32-bit sum the radio must report after programming.

| combination | output SHA-256 | sum reported by the radio |
|---|---|---|
| `names` | `66040928ce988f00cefadef6c55d793dc0dda6bed510315d3e99bad14341ee2c` | `0x0B16E041` |
| `names,rfsql` | `878293e8f30222886bf5121f8f5874550c2c3921a7c386e605d13b858abeabd6` | `0x0B16CFC6` |

The sum is that of the whole 1 MiB user flash, including the erased tail. Some versions of the
flashing tool compute a different expected value and report a mismatch for any file shorter
than the flash; compare the radio's reply with the table above.

## Long names

The memory record holds 16 characters, but the radio's own name editor stops at six, and
**CHIRP does not support 16-character names yet**: its FT-70D driver shows and edits six.
`long_names.py` writes all 16 into a CHIRP image. The memories must already exist: create them
with CHIRP or on the radio first.

1. In CHIRP, **download from the radio** and save the image (`READ.img`). Keep this file as a
   backup.
2. Export the current names, and edit the `name` column with a text editor or a spreadsheet:

   ```sh
   python3 long_names.py READ.img --export names.csv
   ```

   ```csv
   memory,name
   1,"CALL VHF 145,500"
   2,CORNIZZOLO
   ```

   The columns must be separated by a comma, and a name that contains a comma must be in double
   quotes. Memories that are not listed keep their name; an empty name clears it.
3. Write the names into a copy of the image:

   ```sh
   python3 long_names.py READ.img --names names.csv LONG.img
   ```

   Names are converted to uppercase, because the display has no lowercase letters. The allowed
   characters are `A`-`Z`, `0`-`9`, space and `$ % * + , - / : < = > ? @ [ \ ] _`; the display
   shows nothing for the others. If any row is wrong, the script lists the problems and writes
   nothing. Only the names and the clone checksum change; `READ.img` is not modified.
4. Open `LONG.img` in CHIRP and **upload it to the radio**.

**Renaming a memory in CHIRP cuts its name to six characters.** Other edits in CHIRP keep the
long name (in versions from 8 December 2026). Without the `names` patch the radio shows only
the first six characters.

## Before flashing

- **Save the codeplug** with a clone read (CHIRP or similar). An update can trigger an
  all-reset.
- The patches do not touch the EEPROM, the calibration or any transmit path. The calibration
  is not part of the clone and cannot be restored if lost; nothing in this procedure writes it.
- Flash the **unmodified official image** at least once first, with the same tool and the same
  procedure, so that the procedure itself is known to work on the radio.
- The boot ROM is in mask ROM and is selected by the program switch: a failed or wrong flash
  can always be repeated. To go back, flash the official image again.

## Timed VOL (codeplug only)

The stock firmware has a timed volume mode: with bit 7 of EEPROM `0x0622` set, pressing and
releasing VOL makes the dial control the volume, with VOL shown on the display, until 3 s pass
without a dial step. No menu item changes that bit, but the byte is part of the clone image
(offset `0x4EC` of a CHIRP `.img`). The firmware is not modified.

**With CHIRP from 8 December 2026 or later** ([pull request 1782](https://github.com/kk7ds/chirp/pull/1782)),
the mode is the *Timed VOL key* setting of the FT-70D: download from the radio, enable it, upload.
The script is not needed.

With an older CHIRP, use the script:

1. In CHIRP, **download from the radio** and save the image (`READ.img`). Do not change
   anything in it.
2. Make a copy with the bit set:

   ```sh
   python3 timed_vol.py READ.img --on TIMED.img
   ```

   The script checks the file (FT-70D header, length, checksum, CHIRP metadata), prints the
   current state, and writes a copy that differs in exactly two bytes: `0x4EC` and the clone
   checksum. The input file is not modified. As a check of the offset, the WX ALT state it
   prints (bit 4 of the same byte) must match the WX ALT item in the radio's set mode.
3. Open `TIMED.img` in CHIRP, **do not change anything**, and **upload it to the radio**.

Changing nothing in CHIRP between the two steps keeps the upload identical to what the radio
sent, apart from the one bit. To turn the mode off, repeat with `--off`. Writing a codeplug
later with a tool that does not preserve this byte turns the mode off again.

## What was verified

For each patch the new instructions were decoded back by GNU objdump and checked against the
instruction-set manual, the hooks were checked for branches from elsewhere into the replaced
bytes, and the new code was executed on a model of the CPU against the original routines
(identical results whenever nothing has to change). Both combinations were flashed on a radio:
long names scroll, and [F]+[GM] opens RF SQL. Not yet observed on a radio: the effect of the
hysteresis with a weak, noisy signal, and how the RF SQL item opened by [F]+[GM] is best
closed. The timed VOL copy was uploaded to a radio and the mode works as described. Details
and limits are in the book.

`long_names.py` was tested on images read from a radio: only the name fields and the checksum
change, and wrong input is refused. Names of 16 characters stored in the same form were
uploaded to a radio and are shown; an image written by this script has not been uploaded yet.

## Licence

GPL-3.0-or-later, see `LICENSE`. The documentation in the book is CC BY-SA 4.0.
