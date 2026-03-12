#!/usr/bin/env python3
"""
Hooks 11-12: Left-align glyph rendering to eliminate centering gaps.

Problem: Glyphs are centered in 16px texture cells. Even with tight VWF
advances, there are visible gaps because each glyph's visible pixels start
at cursor_x + left_margin, not cursor_x.

Solution: At the display list X write, subtract the glyph's left margin
from the rendering position. The cursor advance stays the same (tight VWF),
but the rendered quad shifts left so visible pixels start at the cursor.
Overlapping transparent cell margins cause no visual artifacts (alpha blending).

Hook 11 — Main renderer X adjust (VA 0x088CD828):
  Replaces: sh $s2, 0($v1); lui $v1, 0x08c6
  Patched:  Load glyph margin, display.x = $s2 - margin, return

Hook 12 — Dialog renderer X adjust (VA 0x08886B3C):
  Replaces: sh $t1, 0($a0); lui $a0, 0x08cc
  Patched:  Load glyph margin, display.x = $t1 - margin, return

Left margin table: 1568 bytes at code cave, margin = floor((16 - pixel_width) / 2)
for measured glyphs, 0 for unmeasured (no shift = backwards compatible).
"""

import struct

ISO = "../isos/Nanatama_VWF_v2.iso"
BASE = 0x08803FAC
EBOOT_BASE = 0x10000
BOOT_BASE  = 0x6D60000

def va_to_offsets(va):
    elf_off = va - BASE
    return (EBOOT_BASE + elf_off, BOOT_BASE + elf_off)

# --- MIPS instruction encoders ---

def r_type(rs, rt, rd, sa, funct):
    return (rs << 21) | (rt << 16) | (rd << 11) | (sa << 6) | funct

def i_type(op, rs, rt, imm):
    return (op << 26) | (rs << 21) | (rt << 16) | (imm & 0xFFFF)

def j_type(op, target_va):
    return (op << 26) | ((target_va >> 2) & 0x03FFFFFF)

def to_le(word):
    return struct.pack('<I', word)

# Register numbers
R0, AT, V0, V1 = 0, 1, 2, 3
A0, A1 = 4, 5
T1 = 9
S2, S3 = 18, 19
SP = 29

# Instruction helpers
def nop():              return to_le(0)
def j(va):              return to_le(j_type(2, va))
def addiu(rt, rs, imm): return to_le(i_type(9, rs, rt, imm))
def ori(rt, rs, imm):   return to_le(i_type(0xD, rs, rt, imm))
def lui(rt, imm):       return to_le(i_type(0xF, 0, rt, imm))
def lbu(rt, off, base): return to_le(i_type(0x24, base, rt, off))
def lhu(rt, off, base): return to_le(i_type(0x25, base, rt, off))
def sh(rt, off, base):  return to_le(i_type(0x29, base, rt, off))
def addu(rd, rs, rt):   return to_le(r_type(rs, rt, rd, 0, 0x21))
def subu(rd, rs, rt):   return to_le(r_type(rs, rt, rd, 0, 0x23))

# --- Code cave addresses ---
MARGIN_TABLE_VA = 0x08A9818C   # After Routine 10 ends
MARGIN_TABLE_SIZE = 1568
ROUTINE11_VA = 0x08A9818C + MARGIN_TABLE_SIZE  # 0x08A987AC
ROUTINE12_VA = ROUTINE11_VA + 40               # 0x08A987D4

MARGIN_HI = (MARGIN_TABLE_VA >> 16) & 0xFFFF  # 0x08A9
MARGIN_LO = MARGIN_TABLE_VA & 0xFFFF          # 0x818C

# --- Routine 11: Main renderer left-align ---
# Entry from VA 0x088CD828 (j ROUTINE11_VA)
# $s2 = cursor X, $v1 = display list entry address
# Glyph index saved at 0x38($sp) by Hook 1
# Replaced instructions: sh $s2, 0($v1); lui $v1, 0x08c6
ROUTINE11_CODE = b''.join([
    # +0x00: lhu $a1, 0x38($sp)      — load saved glyph index
    lhu(A1, 0x38, SP),
    # +0x04: lui $at, MARGIN_HI       — upper 16 bits of margin table
    lui(AT, MARGIN_HI),
    # +0x08: ori $at, $at, MARGIN_LO  — lower 16 bits
    ori(AT, AT, MARGIN_LO),
    # +0x0C: addu $at, $at, $a1       — &margin_table[glyph_idx]
    addu(AT, AT, A1),
    # +0x10: lbu $a1, 0($at)          — load left margin
    lbu(A1, 0, AT),
    # +0x14: subu $a1, $s2, $a1       — adjusted_x = cursor_x - margin
    subu(A1, S2, A1),
    # +0x18: sh $a1, 0($v1)           — write adjusted X to display list
    sh(A1, 0, V1),
    # +0x1C: lui $v1, 0x08c6          — replaced instruction (Y addr calc)
    lui(V1, 0x08c6),
    # +0x20: j 0x088CD830             — return to next instruction
    j(0x088CD830),
    # +0x24: nop
    nop(),
])
assert len(ROUTINE11_CODE) == 40, f"Routine 11: expected 40 bytes, got {len(ROUTINE11_CODE)}"

# --- Routine 12: Dialog renderer left-align ---
# Entry from VA 0x08886B3C (j ROUTINE12_VA)
# $t1 = style_offset + cursor_x, $a0 = display list entry address
# Glyph index saved at 0x30($sp) by Hook 9
# Replaced instructions: sh $t1, 0($a0); lui $a0, 0x08cc
ROUTINE12_CODE = b''.join([
    # +0x00: lhu $a1, 0x30($sp)       — load saved glyph index
    lhu(A1, 0x30, SP),
    # +0x04: lui $at, MARGIN_HI        — upper 16 bits of margin table
    lui(AT, MARGIN_HI),
    # +0x08: ori $at, $at, MARGIN_LO   — lower 16 bits
    ori(AT, AT, MARGIN_LO),
    # +0x0C: addu $at, $at, $a1        — &margin_table[glyph_idx]
    addu(AT, AT, A1),
    # +0x10: lbu $a1, 0($at)           — load left margin
    lbu(A1, 0, AT),
    # +0x14: subu $a1, $t1, $a1        — adjusted_x = (offset + cursor_x) - margin
    subu(A1, T1, A1),
    # +0x18: sh $a1, 0($a0)            — write adjusted X to display list
    sh(A1, 0, A0),
    # +0x1C: lui $a0, 0x08cc           — replaced instruction (Y offset load)
    lui(A0, 0x08cc),
    # +0x20: j 0x08886B44              — return to next instruction
    j(0x08886B44),
    # +0x24: nop
    nop(),
])
assert len(ROUTINE12_CODE) == 40, f"Routine 12: expected 40 bytes, got {len(ROUTINE12_CODE)}"

# --- Margin table ---
# Import measured widths from patch_vwf_widths.py
MEASURED_WIDTHS = {
    152: ('A', 14), 153: ('B', 13), 154: ('C', 14), 155: ('D', 13),
    156: ('E', 12), 157: ('F', 12), 158: ('G', 14), 159: ('H', 12),
    160: ('I',  4), 161: ('J', 12), 162: ('K', 12), 163: ('L', 12),
    164: ('M', 14), 165: ('N', 12), 166: ('O', 14), 167: ('P', 13),
    168: ('Q', 14), 169: ('R', 13), 170: ('S', 12), 171: ('T', 14),
    172: ('U', 12), 173: ('V', 14), 174: ('W', 16), 175: ('X', 14),
    176: ('Y', 14), 177: ('Z', 12),
    44: ('a', 11), 45: ('c', 11), 46: ('d', 11), 47: ('e', 11),
    48: ('f',  8), 49: ('g', 12), 50: ('h', 10), 51: ('i',  4),
    52: ('k', 11), 53: ('m', 14), 54: ('n', 10), 55: ('o', 12),
    56: ('p', 11), 57: ('r',  8), 58: ('t',  9), 59: ('u', 10),
    60: ('v', 12), 61: ('x', 12),
    142: ('0', 12), 143: ('1',  8), 144: ('2', 12), 145: ('3', 12),
    146: ('4', 13), 147: ('5', 12), 148: ('6', 12), 149: ('7', 12),
    150: ('8', 13), 151: ('9', 12),
    21: (',',  5), 22: ('.',  4), 24: (':',  4), 25: ('?', 14),
    26: ('!',  4), 30: ('/', 16), 35: ('(',  7), 36: (')',  7),
    42: ('-', 12),
}

CELL_SIZE = 16

# Narrow punctuation: original atlas glyphs are wider than our re-rendered measurements.
# Since PPSSPP texture replacement doesn't work, the game renders original atlas glyphs.
# Reduce margins for narrow characters to prevent overlap with previous characters.
NARROW_GLYPHS = {21, 22, 24, 26}  # comma, period, colon, exclamation (pixel_width <= 5)

def build_margin_table():
    """Build left margin table: margin = floor((16 - pixel_width) / 2), 0 for unmeasured."""
    table = bytearray(MARGIN_TABLE_SIZE)  # default 0 = no shift
    for glyph_idx, (char, pixel_w) in MEASURED_WIDTHS.items():
        if glyph_idx < MARGIN_TABLE_SIZE:
            margin = (CELL_SIZE - pixel_w) // 2
            if glyph_idx in NARROW_GLYPHS:
                margin = max(0, margin - 3)
            table[glyph_idx] = margin
    return bytes(table)

# --- Patch points ---

# Patch H: VA 0x088CD828 — replace sh $s2 with jump to Routine 11
PH_VA  = 0x088CD828
PH_OLD = sh(S2, 0, V1)             # sh $s2, 0($v1)
PH_NEW = j(ROUTINE11_VA)           # j routine11

# Patch I: VA 0x088CD82C — NOP the lui (moved to routine)
PI_VA  = 0x088CD82C
PI_OLD = lui(V1, 0x08c6)           # lui $v1, 0x08c6
PI_NEW = nop()

# Patch J: VA 0x08886B3C — replace sh $t1 with jump to Routine 12
PJ_VA  = 0x08886B3C
PJ_OLD = sh(T1, 0, A0)             # sh $t1, 0($a0)
PJ_NEW = j(ROUTINE12_VA)           # j routine12

# Patch K: VA 0x08886B40 — NOP the lui (moved to routine)
PK_VA  = 0x08886B40
PK_OLD = lui(A0, 0x08cc)           # lui $a0, 0x08cc
PK_NEW = nop()


def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    # Build and write margin table
    margin_table = build_margin_table()
    print(f"\nMargin table ({MARGIN_TABLE_SIZE} bytes at VA 0x{MARGIN_TABLE_VA:08X}):")
    nonzero = sum(1 for b in margin_table if b > 0)
    print(f"  {nonzero} glyphs with non-zero margins")
    for glyph_idx, (char, pixel_w) in sorted(MEASURED_WIDTHS.items()):
        if glyph_idx < MARGIN_TABLE_SIZE:
            margin = margin_table[glyph_idx]
            if margin > 0:
                print(f"    [{glyph_idx:4d}] {char!r:5s}: margin={margin} (pixel_w={pixel_w})")

    eboot_off, boot_off = va_to_offsets(MARGIN_TABLE_VA)
    for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
        data[off:off+len(margin_table)] = margin_table
        print(f"  {name} at 0x{off:X}: margin table ({len(margin_table)} bytes)")

    # Write routine code
    code_cave_entries = [
        ("Routine 11 (main left-align)", ROUTINE11_VA, ROUTINE11_CODE),
        ("Routine 12 (dialog left-align)", ROUTINE12_VA, ROUTINE12_CODE),
    ]

    print()
    for label, va, code in code_cave_entries:
        eboot_off, boot_off = va_to_offsets(va)
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            data[off:off+len(code)] = code
            print(f"  {name} at 0x{off:X}: {label} ({len(code)} bytes)")

    # Apply redirect patches
    patches = [
        ("Patch H: main X → Routine 11",     PH_VA, PH_OLD, PH_NEW),
        ("Patch I: NOP main lui delay",        PI_VA, PI_OLD, PI_NEW),
        ("Patch J: dialog X → Routine 12",    PJ_VA, PJ_OLD, PJ_NEW),
        ("Patch K: NOP dialog lui delay",      PK_VA, PK_OLD, PK_NEW),
    ]

    print()
    for label, va, old, new in patches:
        eboot_off, boot_off = va_to_offsets(va)
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            actual = data[off:off+len(old)]
            if actual != old:
                print(f"  WARNING: {name} at 0x{off:X}: expected {old.hex()}, got {actual.hex()}")
            data[off:off+len(new)] = new
            print(f"  {name} at 0x{off:X}: {label}")

    with open(ISO, "wb") as f:
        f.write(data)

    print(f"\nDone! Left-align hooks: margin table + 2 routines")
    print(f"  Margin table: {MARGIN_TABLE_SIZE} bytes at VA 0x{MARGIN_TABLE_VA:08X}")
    print(f"  Routine 11:   {len(ROUTINE11_CODE)} bytes at VA 0x{ROUTINE11_VA:08X}")
    print(f"  Routine 12:   {len(ROUTINE12_CODE)} bytes at VA 0x{ROUTINE12_VA:08X}")


if __name__ == "__main__":
    main()