#!/usr/bin/env python3
"""
Hook 6/7/8: Single-byte ASCII encoding support for the VWF text renderer.

Three hooks in FUN_088cd3b4 (text rendering loop):

Hook 6 — Byte advance (VA 0x088CDA18):
  Original: addiu $s3, $s3, 2 (always advance 2 bytes per char)
  Patched:  Check if current byte < 0x80 (ASCII) → advance 1, else 2.

Hook 7 — Space detection (VA 0x088CD67C):
  Original: j 0x08A97F94 (Hook 5 / word wrap, after SJIS space check)
  Patched:  Also check for ASCII space (0x20) before entering Hook 5.

Hook 8 — Glyph lookup (VA 0x088CD7EC):
  Original: jal FUN_088ccd74 (2-byte SJIS → glyph index)
  Patched:  If ASCII byte, redirect pointer to lookup table entry
            (ASCII → fullwidth SJIS), then call original lookup.

Plus: 192-byte ASCII-to-SJIS lookup table (96 entries × 2 bytes).

Register map at hook entry:
  $s0 = current char pointer (text_base + byte_index)
  $s3 = byte index into text string
  $v0 = space check result (0 = space, non-zero = not space)
  $a0 = char pointer (for glyph lookup)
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
R0, AT, V0, V1, A0, A1, A2 = 0, 1, 2, 3, 4, 5, 6
S0, S1, S2, S3, S4, S5, S6, S7 = 16, 17, 18, 19, 20, 21, 22, 23
FP, RA, SP = 30, 31, 29

# Instruction helpers
def nop():         return to_le(0)
def j(va):         return to_le(j_type(2, va))
def jal(va):       return to_le(j_type(3, va))
def beq(rs, rt, offset): return to_le(i_type(4, rs, rt, offset))
def bne(rs, rt, offset): return to_le(i_type(5, rs, rt, offset))
def addiu(rt, rs, imm):  return to_le(i_type(9, rs, rt, imm))
def slti(rt, rs, imm):   return to_le(i_type(0xA, rs, rt, imm))
def andi(rt, rs, imm):   return to_le(i_type(0xC, rs, rt, imm))
def ori(rt, rs, imm):    return to_le(i_type(0xD, rs, rt, imm))
def lui(rt, imm):        return to_le(i_type(0xF, 0, rt, imm))
def lbu(rt, offset, base): return to_le(i_type(0x24, base, rt, offset))
def addu(rd, rs, rt):    return to_le(r_type(rs, rt, rd, 0, 0x21))
def sll(rd, rt, sa):     return to_le(r_type(0, rt, rd, sa, 0x00))

# --- Code cave addresses ---
# Hook 5 (word wrap) is at VA 0x08A97F94, 108 bytes → ends at 0x08A98000
HOOK6_VA = 0x08A98000  # Byte advance hook
HOOK7_VA = 0x08A98028  # Space detection hook
HOOK8_VA = 0x08A9804C  # Glyph lookup hook
TABLE_VA = 0x08A9808C  # ASCII-to-SJIS lookup table

# --- Hook 6: ASCII-aware byte advance ---
# Entered from VA 0x088CDA18 (j HOOK6_VA)
# Delay slot at 0x088CDA1C (lw $v1, 60($sp)) already executed
# Return to VA 0x088CDA20 (addu $s0, $v1, $s3)
HOOK6_CODE = b''.join([
    # +0x00: lbu $at, 0($s0)          — load current byte
    lbu(AT, 0, S0),
    # +0x04: slti $at, $at, 0x80      — ASCII if < 128
    slti(AT, AT, 0x80),
    # +0x08: beq $at, $r0, +4         — if SJIS (≥ 0x80), jump to SJIS path
    beq(AT, R0, 4),
    # +0x0C: nop
    nop(),
    # +0x10: addiu $s3, $s3, 1        — ASCII: advance 1 byte
    addiu(S3, S3, 1),
    # +0x14: j 0x088CDA20             — return to loop
    j(0x088CDA20),
    # +0x18: nop
    nop(),
    # +0x1C: addiu $s3, $s3, 2        — SJIS: advance 2 bytes
    addiu(S3, S3, 2),
    # +0x20: j 0x088CDA20             — return to loop
    j(0x088CDA20),
    # +0x24: nop
    nop(),
])
assert len(HOOK6_CODE) == 40, f"Hook 6: expected 40 bytes, got {len(HOOK6_CODE)}"

# --- Hook 7: ASCII space detection ---
# Entered from VA 0x088CD67C (j HOOK7_VA)
# $v0 = result from FUN_08a21478 (0 = SJIS space match)
# After check, jump to Hook 5 (word wrap) at VA 0x08A97F94
HOOK7_CODE = b''.join([
    # +0x00: beq $v0, $r0, +6         — if SJIS space detected, skip to Hook 5
    beq(V0, R0, 6),
    # +0x04: nop
    nop(),
    # +0x08: lbu $at, 0($s0)          — load current byte
    lbu(AT, 0, S0),
    # +0x0C: addiu $v1, $r0, 0x20     — ASCII space = 0x20
    addiu(V1, R0, 0x20),
    # +0x10: bne $at, $v1, +2         — if not ASCII space, keep $v0 as-is
    bne(AT, V1, 2),
    # +0x14: nop
    nop(),
    # +0x18: addiu $v0, $r0, 0        — IS ASCII space: set $v0 = 0
    addiu(V0, R0, 0),
    # +0x1C: j 0x08A97F94             — jump to Hook 5 (word wrap)
    j(0x08A97F94),
    # +0x20: nop
    nop(),
])
assert len(HOOK7_CODE) == 36, f"Hook 7: expected 36 bytes, got {len(HOOK7_CODE)}"

# --- Hook 8: ASCII glyph lookup ---
# Entered from VA 0x088CD7EC (jal HOOK8_VA)
# $a0 = char pointer (set by instruction at 0x088CD7E8)
# Calls FUN_088ccd74 internally, returns to VA 0x088CD7F4
TABLE_HI = (TABLE_VA >> 16) & 0xFFFF  # 0x08A9
TABLE_LO = TABLE_VA & 0xFFFF          # 0x808C

HOOK8_CODE = b''.join([
    # +0x00: lbu $at, 0($a0)          — load first byte of char
    lbu(AT, 0, A0),
    # +0x04: slti $v0, $at, 0x80      — ASCII if < 128
    slti(V0, AT, 0x80),
    # +0x08: beq $v0, $r0, +9         — if SJIS, skip to .call
    beq(V0, R0, 9),
    # +0x0C: nop
    nop(),
    # +0x10: slti $v0, $at, 0x20      — control char if < 0x20
    slti(V0, AT, 0x20),
    # +0x14: bne $v0, $r0, +6         — if control char, skip to .call
    bne(V0, R0, 6),
    # +0x18: nop
    nop(),
    # +0x1C: addiu $at, $at, -0x20    — table index (0x20 → 0)
    addiu(AT, AT, -0x20),
    # +0x20: sll $at, $at, 1          — × 2 bytes per entry
    sll(AT, AT, 1),
    # +0x24: lui $a0, TABLE_HI        — upper 16 bits of table address
    lui(A0, TABLE_HI),
    # +0x28: ori $a0, $a0, TABLE_LO   — lower 16 bits
    ori(A0, A0, TABLE_LO),
    # +0x2C: addu $a0, $a0, $at       — $a0 = &table[ascii - 0x20]
    addu(A0, A0, AT),
    # .call:
    # +0x30: jal FUN_088ccd74          — call original glyph lookup
    jal(0x088CCD74),
    # +0x34: nop
    nop(),
    # +0x38: j 0x088CD7F4             — return to instruction after original jal
    j(0x088CD7F4),
    # +0x3C: nop
    nop(),
])
assert len(HOOK8_CODE) == 64, f"Hook 8: expected 64 bytes, got {len(HOOK8_CODE)}"

# --- ASCII-to-SJIS Lookup Table ---
# 96 entries (ASCII 0x20 - 0x7F), each 2 bytes [high, low] in SJIS byte order.
# FUN_088ccd74 reads: byte[0]*256 + byte[1] to form the SJIS code.

def build_ascii_table():
    """Build 192-byte lookup table: ASCII 0x20-0x7F → fullwidth SJIS."""
    table = bytearray(192)

    # Manual mappings for characters that need special handling
    manual = {
        0x20: 0x8140,  # space → ideographic space
        0x22: 0x8168,  # " → double quotation mark
        0x27: 0x8166,  # ' → single quotation mark
        0x2D: 0x817C,  # - → minus sign
        0x7E: 0x8160,  # ~ → wave dash
        0x7F: 0x8140,  # DEL → space (shouldn't appear)
    }

    for ascii_code in range(0x20, 0x80):
        idx = (ascii_code - 0x20) * 2

        if ascii_code in manual:
            sjis = manual[ascii_code]
        else:
            # Use Unicode fullwidth equivalents
            fw_unicode = 0xFEE0 + ascii_code
            try:
                sjis_bytes = chr(fw_unicode).encode('shift_jis')
                sjis = (sjis_bytes[0] << 8) | sjis_bytes[1]
            except Exception:
                sjis = 0x8140  # fallback to space

        # Store as [high_byte, low_byte] — big-endian SJIS order
        table[idx]     = (sjis >> 8) & 0xFF
        table[idx + 1] = sjis & 0xFF

    return bytes(table)

TABLE_DATA = build_ascii_table()
assert len(TABLE_DATA) == 192, f"Table: expected 192 bytes, got {len(TABLE_DATA)}"

# --- Patch points in original code ---

# Patch A: VA 0x088CDA18 — replace byte advance with jump to Hook 6
PA_VA  = 0x088CDA18
PA_OLD = struct.pack('<I', 0x26730002)  # addiu $s3, $s3, 2
PA_NEW = j(HOOK6_VA)                     # j 0x08A98000

# Patch B: VA 0x088CD67C — redirect Hook 5 entry to Hook 7 (ASCII space pre-check)
PB_VA  = 0x088CD67C
PB_OLD = j(0x08A97F94)                  # j 0x08A97F94 (current Patch 2)
PB_NEW = j(HOOK7_VA)                     # j 0x08A98028

# Patch C: VA 0x088CD7EC — redirect glyph lookup to Hook 8
PC_VA  = 0x088CD7EC
PC_OLD = jal(0x088CCD74)                # jal FUN_088ccd74
PC_NEW = jal(HOOK8_VA)                   # jal 0x08A9804C


def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    # Write hook code to code cave
    code_cave_entries = [
        ("Hook 6 (byte advance)",  HOOK6_VA, HOOK6_CODE),
        ("Hook 7 (space detect)",  HOOK7_VA, HOOK7_CODE),
        ("Hook 8 (glyph lookup)",  HOOK8_VA, HOOK8_CODE),
        ("ASCII→SJIS table",       TABLE_VA, TABLE_DATA),
    ]

    for label, va, code in code_cave_entries:
        eboot_off, boot_off = va_to_offsets(va)
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            data[off:off+len(code)] = code
            print(f"  {name} at 0x{off:X}: {label} ({len(code)} bytes)")

    # Apply redirect patches
    patches = [
        ("Patch A: byte advance → Hook 6",  PA_VA, PA_OLD, PA_NEW),
        ("Patch B: space check → Hook 7",   PB_VA, PB_OLD, PB_NEW),
        ("Patch C: glyph lookup → Hook 8",  PC_VA, PC_OLD, PC_NEW),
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

    total = len(HOOK6_CODE) + len(HOOK7_CODE) + len(HOOK8_CODE) + len(TABLE_DATA)
    print(f"\nDone! ASCII support: 3 hooks + lookup table ({total} bytes in code cave)")
    print(f"  Hook 6: {len(HOOK6_CODE)} bytes at VA 0x{HOOK6_VA:08X}")
    print(f"  Hook 7: {len(HOOK7_CODE)} bytes at VA 0x{HOOK7_VA:08X}")
    print(f"  Hook 8: {len(HOOK8_CODE)} bytes at VA 0x{HOOK8_VA:08X}")
    print(f"  Table:  {len(TABLE_DATA)} bytes at VA 0x{TABLE_VA:08X}")


if __name__ == "__main__":
    main()
