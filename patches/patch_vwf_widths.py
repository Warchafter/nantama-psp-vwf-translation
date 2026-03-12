#!/usr/bin/env python3
"""
Update VWF width table with proportional widths measured from the font atlas.

The width table at VA 0x08A97854 has 1568 entries (one byte per glyph).
Currently most entries are 14 (fixed width). This patch sets measured
proportional widths for English letters, digits, and punctuation.

Width formula (aggressive):
  advance = max(pixel_width + 1, 7)
Tighter spacing that ignores centering overhead. May have slight overlap
when very narrow chars (I, !) precede very wide ones (W), but looks
much more proportional. Range: 7 (I,!,.) to 17 (W).
Japanese characters remain at their current values.

Run with --revert to restore all entries to 14 (fixed width).
"""

import sys
import math

ISO = "../isos/Nanatama_VWF_v2.iso"
BASE = 0x08803FAC
EBOOT_BASE = 0x10000
BOOT_BASE  = 0x6D60000

WIDTH_TABLE_VA = 0x08A97854
WIDTH_TABLE_SIZE = 1568

def va_to_offsets(va):
    elf_off = va - BASE
    return (EBOOT_BASE + elf_off, BOOT_BASE + elf_off)

# Measured pixel widths from font atlas analysis
# Format: glyph_index: (char, pixel_width)
MEASURED_WIDTHS = {
    # Uppercase A-Z (glyph indices 152-177)
    152: ('A', 14), 153: ('B', 13), 154: ('C', 14), 155: ('D', 13),
    156: ('E', 12), 157: ('F', 12), 158: ('G', 14), 159: ('H', 12),
    160: ('I',  4), 161: ('J', 12), 162: ('K', 12), 163: ('L', 12),
    164: ('M', 14), 165: ('N', 12), 166: ('O', 14), 167: ('P', 13),
    168: ('Q', 14), 169: ('R', 13), 170: ('S', 12), 171: ('T', 14),
    172: ('U', 12), 173: ('V', 14), 174: ('W', 16), 175: ('X', 14),
    176: ('Y', 14), 177: ('Z', 12),

    # Lowercase a-z (available glyphs only; missing ones use Hook 4 → uppercase)
    44: ('a', 11), 45: ('c', 11), 46: ('d', 11), 47: ('e', 11),
    48: ('f',  8), 49: ('g', 12), 50: ('h', 10), 51: ('i',  4),
    52: ('k', 11), 53: ('m', 14), 54: ('n', 10), 55: ('o', 12),
    56: ('p', 11), 57: ('r',  8), 58: ('t',  9), 59: ('u', 10),
    60: ('v', 12), 61: ('x', 12),

    # Digits 0-9 (glyph indices 142-151)
    142: ('0', 12), 143: ('1',  8), 144: ('2', 12), 145: ('3', 12),
    146: ('4', 13), 147: ('5', 12), 148: ('6', 12), 149: ('7', 12),
    150: ('8', 13), 151: ('9', 12),

    # Punctuation
    21: (',',  5), 22: ('.',  4), 24: (':',  4), 25: ('?', 14),
    26: ('!',  4), 30: ('/', 16), 35: ('(',  7), 36: (')',  7),
    42: ('-', 12),
}

# Aggressive advance: just pixel width + 1px gap, min 7
def compute_advance(pixel_width):
    return max(pixel_width + 1, 7)


def main():
    revert = '--revert' in sys.argv

    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    eboot_off, boot_off = va_to_offsets(WIDTH_TABLE_VA)

    if revert:
        print("Reverting all width table entries to 14 (fixed width)")
        fixed = bytes([14] * WIDTH_TABLE_SIZE)
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            data[off:off+WIDTH_TABLE_SIZE] = fixed
            print(f"  {name} at 0x{off:X}: {WIDTH_TABLE_SIZE} bytes reset to 14")
    else:
        # Read current table
        current = bytearray(data[eboot_off:eboot_off+WIDTH_TABLE_SIZE])

        changes = 0
        print("Setting proportional widths:")
        for glyph_idx, (char, pixel_w) in sorted(MEASURED_WIDTHS.items()):
            if glyph_idx >= WIDTH_TABLE_SIZE:
                continue
            advance = compute_advance(pixel_w)
            old = current[glyph_idx]
            if old != advance:
                current[glyph_idx] = advance
                changes += 1
                print(f"  [{glyph_idx:4d}] {char!r:5s}: {old:2d} -> {advance:2d}  (pixel={pixel_w})")

        # Write updated table to both copies
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            data[off:off+WIDTH_TABLE_SIZE] = current
            print(f"  {name} at 0x{off:X}: {changes} entries updated")

    with open(ISO, "wb") as f:
        f.write(data)
    print(f"Done! {'Reverted to fixed width' if revert else f'{changes} glyphs now proportional'}")


if __name__ == "__main__":
    main()
