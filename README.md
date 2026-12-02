# FT-70D firmware patches

User-interface patches for the main-CPU firmware of the Yaesu FT-70D family (FT-70DE / FT-70DR),
**EXP image, version 1.11**. They are applied by a small script to an image that the user
obtains from the official updater; this repository contains no manufacturer firmware.

| patch | what it changes |
|---|---|
| `names` | memory names longer than six characters scroll on the display, up to the 16 characters the memory record holds |
| `names,rfsql` | the above, plus: [F] then [GM] opens the RF SQL setting, and the noise squelch gets a fixed hysteresis of 8 A/D counts instead of the calibration value |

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

## Before flashing

- **Save the codeplug** with a clone read (CHIRP or similar). An update can trigger an
  all-reset.
- The patches do not touch the EEPROM, the calibration or any transmit path. The calibration
  is not part of the clone and cannot be restored if lost; nothing in this procedure writes it.
- Flash the **unmodified official image** at least once first, with the same tool and the same
  procedure, so that the procedure itself is known to work on the radio.
- The boot ROM is in mask ROM and is selected by the program switch: a failed or wrong flash
  can always be repeated. To go back, flash the official image again.

## What was verified

For each patch the new instructions were decoded back by GNU objdump and checked against the
instruction-set manual, the hooks were checked for branches from elsewhere into the replaced
bytes, and the new code was executed on a model of the CPU against the original routines
(identical results whenever nothing has to change). Both combinations were flashed on a radio:
long names scroll, and [F]+[GM] opens RF SQL. Not yet observed on a radio: the effect of the
hysteresis with a weak, noisy signal, and how the RF SQL item opened by [F]+[GM] is best
closed. Details and limits are in the book.

## Licence

GPL-3.0-or-later, see `LICENSE`. The documentation in the book is CC BY-SA 4.0.
