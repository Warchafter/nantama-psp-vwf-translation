#!/usr/bin/env python3
"""
Hook 13/14: ASCII support for the dialog box text renderer (FUN_08886644).

The dialog renderer has its own text parsing loop separate from FUN_088cd3b4.
Without these hooks, ASCII bytes in dialog strings get misinterpreted as
wrong glyph indices (showing as down arrows or garbage).

Hook 13 — Dialog byte advance (VA 0x08886D10):
  Original: addiu $s4, $s4, 2 (always advance 2 bytes per char)
  Patched:  Check if current byte < 0x80 (ASCII) → advance 1, else 2.

Hook 14 — Dialog glyph lookup (VA 0x08886938):
  Original: jal FUN_088ccd74 (2-byte SJIS → glyph index)
  Patched:  If ASCII byte, redirect $a0 to ASCII→SJIS lookup table entry,
            then call original lookup.

Reuses the ASCII→SJIS lookup table from patch_ascii.py (at VA 0x08A9808C).

Register map at hook entry (FUN_08886644):
  $s0 = pcVar9 (current char pointer)
  $s4 = iVar12 (byte index into text string)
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
R0, AT, V0, V1, A0 = 0, 1, 2, 3, 4
S0, S4 = 16, 20
SP = 29

# Instruction helpers
def nop():         return to_le(0)
def j(va):         return to_le(j_type(2, va))
def jal(va):       return to_le(j_type(3, va))
def beq(rs, rt, offset): return to_le(i_type(4, rs, rt, offset))
def bne(rs, rt, offset): return to_le(i_type(5, rs, rt, offset))
def addiu(rt, rs, imm):  return to_le(i_type(9, rs, rt, imm))
def slti(rt, rs, imm):   return to_le(i_type(0xA, rs, rt, imm))
def ori(rt, rs, imm):    return to_le(i_type(0xD, rs, rt, imm))
def lui(rt, imm):        return to_le(i_type(0xF, 0, rt, imm))
def lbu(rt, offset, base): return to_le(i_type(0x24, base, rt, offset))
def addu(rd, rs, rt):    return to_le(r_type(rs, rt, rd, 0, 0x21))
def sll(rd, rt, sa):     return to_le(r_type(0, rt, rd, sa, 0x00))

# --- Code cave addresses ---
# Available space starts at 0x08A987FC (from MEMORY.md)
HOOK13_VA = 0x08A987FC  # Dialog byte advance
HOOK14_VA = 0x08A98824  # Dialog glyph lookup

# Reuse existing ASCII→SJIS lookup table from patch_ascii.py
TABLE_VA = 0x08A9808C
TABLE_HI = (TABLE_VA >> 16) & 0xFFFF  # 0x08A9
TABLE_LO = TABLE_VA & 0xFFFF          # 0x808C

# --- Hook 13: Dialog ASCII-aware byte advance ---
# Entered from VA 0x08886D10 (j HOOK13_VA)
# Delay slot at 0x08886D14 (lw $v0, 0x48($sp)) already executes
# $s0 = current char pointer, $s4 = byte index
# Return to VA 0x08886D18 (addu $s0, $v0, $s4)
HOOK13_CODE = b''.join([
    # +0x00: lbu $at, 0($s0)          — load current byte
    lbu(AT, 0, S0),
    # +0x04: slti $at, $at, 0x80      — ASCII if < 128
    slti(AT, AT, 0x80),
    # +0x08: beq $at, $r0, +4         — if SJIS (≥ 0x80), jump to SJIS path
    beq(AT, R0, 4),
    # +0x0C: nop
    nop(),
    # +0x10: addiu $s4, $s4, 1        — ASCII: advance 1 byte
    addiu(S4, S4, 1),
    # +0x14: j 0x08886D18             — return
    j(0x08886D18),
    # +0x18: nop
    nop(),
    # +0x1C: addiu $s4, $s4, 2        — SJIS: advance 2 bytes
    addiu(S4, S4, 2),
    # +0x20: j 0x08886D18             — return
    j(0x08886D18),
    # +0x24: nop
    nop(),
])
assert len(HOOK13_CODE) == 40, f"Hook 13: expected 40 bytes, got {len(HOOK13_CODE)}"

# --- Hook 14: Dialog ASCII glyph lookup ---
# Entered from VA 0x08886938 (jal HOOK14_VA)
# $a0 = char pointer (set by addu $a0, $s0, $r0 at 0x08886934)
# Redirects ASCII bytes through lookup table, then calls FUN_088ccd74.
# Returns to VA 0x0888693C (instruction after original jal)
HOOK14_CODE = b''.join([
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
    # +0x38: j 0x0888693C             — return to instruction after original jal
    j(0x0888693C),
    # +0x3C: nop
    nop(),
])
assert len(HOOK14_CODE) == 64, f"Hook 14: expected 64 bytes, got {len(HOOK14_CODE)}"

# --- Patch points in original code ---

# Patch H: VA 0x08886D10 — replace byte advance with jump to Hook 13
PH_VA  = 0x08886D10
PH_OLD = addiu(S4, S4, 2)             # addiu $s4, $s4, 2
PH_NEW = j(HOOK13_VA)                  # j Hook 13

# Patch I: VA 0x08886938 — redirect glyph lookup to Hook 14
PI_VA  = 0x08886938
PI_OLD = jal(0x088CCD74)              # jal FUN_088ccd74
PI_NEW = jal(HOOK14_VA)               # jal Hook 14


def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    # Write hook code to code cave
    code_cave_entries = [
        ("Hook 13 (dialog byte advance)",  HOOK13_VA, HOOK13_CODE),
        ("Hook 14 (dialog glyph lookup)",  HOOK14_VA, HOOK14_CODE),
    ]

    for label, va, code in code_cave_entries:
        eboot_off, boot_off = va_to_offsets(va)
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            data[off:off+len(code)] = code
            print(f"  {name} at 0x{off:X}: {label} ({len(code)} bytes)")

    # Apply redirect patches
    patches = [
        ("Patch H: dialog byte advance → Hook 13", PH_VA, PH_OLD, PH_NEW),
        ("Patch I: dialog glyph lookup → Hook 14",  PI_VA, PI_OLD, PI_NEW),
    ]

    print()
    for label, va, old, new in patches:
        eboot_off, boot_off = va_to_offsets(va)
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            actual = data[off:off+len(old)]
            if actual != old:
                actual_hex = ' '.join(f'{b:02X}' for b in actual)
                expected_hex = ' '.join(f'{b:02X}' for b in old)
                print(f"  WARNING: {name} at 0x{off:X}: expected {expected_hex}, got {actual_hex}")
            data[off:off+len(new)] = new
            print(f"  {name} at 0x{off:X}: {label}")

    with open(ISO, "wb") as f:
        f.write(data)

    total = len(HOOK13_CODE) + len(HOOK14_CODE)
    print(f"\nDone! Dialog ASCII support: 2 hooks ({total} bytes in code cave)")
    print(f"  Hook 13: {len(HOOK13_CODE)} bytes at VA 0x{HOOK13_VA:08X}")
    print(f"  Hook 14: {len(HOOK14_CODE)} bytes at VA 0x{HOOK14_VA:08X}")


if __name__ == "__main__":
    main()
