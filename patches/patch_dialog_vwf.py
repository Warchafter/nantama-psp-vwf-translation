#!/usr/bin/env python3
"""
Hook 9/10: VWF support for the dialog box text renderer (FUN_08886644).

FUN_08886644 is a SECOND text renderer used for dialog boxes, separate from
FUN_088cd3b4 (intro scroll, labels, menus). It has its own glyph lookup and
fixed-width advance that bypasses the existing VWF hooks 1-3.

Hook 9 — Save glyph index (VA 0x08886940):
  Replaces: sra $v1, $v0, 1 + bgez/addiu/sra block
  Patched:  Compute glyph_idx = $v0>>1, save to 0x30($sp), return to 0x08886954

Hook 10 — VWF advance (VA 0x08886CF4):
  Replaces: andi $v0, $s5, 0x00FF; addu $s3, $s3, $v0 (fixed width advance)
  Patched:  Load saved glyph index, look up width table, $s3 += width

Register map at hook entry (FUN_08886644):
  $s0 = pcVar9 (current char pointer)
  $s1 = iVar10 (char counter)
  $s2 = param_4 (Y position)
  $s3 = sVar11 (cursor X)
  $s5 = in_t0 (fixed char width)
  $v0/$v1 = glyph lookup result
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
S3, S5 = 19, 21
SP = 29

# Instruction helpers
def nop():         return to_le(0)
def j(va):         return to_le(j_type(2, va))
def addiu(rt, rs, imm):  return to_le(i_type(9, rs, rt, imm))
def ori(rt, rs, imm):    return to_le(i_type(0xD, rs, rt, imm))
def lui(rt, imm):        return to_le(i_type(0xF, 0, rt, imm))
def lbu(rt, offset, base): return to_le(i_type(0x24, base, rt, offset))
def lhu(rt, offset, base): return to_le(i_type(0x25, base, rt, offset))
def sh(rt, offset, base):  return to_le(i_type(0x29, base, rt, offset))
def addu(rd, rs, rt):    return to_le(r_type(rs, rt, rd, 0, 0x21))
def sra(rd, rt, sa):     return to_le(r_type(0, rt, rd, sa, 0x03))
def bgez(rs, offset):    return to_le(i_type(1, rs, 1, offset))

# --- Code cave addresses ---
ROUTINE9_VA  = 0x08A9814C  # Save dialog glyph index
ROUTINE10_VA = 0x08A9816C  # Dialog VWF advance
WIDTH_TABLE_VA = 0x08A97854

# --- Routine 9: Save dialog glyph index ---
# Entry from VA 0x08886940 (j ROUTINE9_VA)
# $v0 = FUN_088ccd74 return value
# Saves glyph_idx to 0x30($sp), returns to 0x08886954
ROUTINE9_CODE = b''.join([
    # +0x00: sra $v1, $v0, 1        — glyph_idx = $v0 >> 1
    sra(V1, V0, 1),
    # +0x04: bgez $v0, +3           — if $v0 >= 0, skip to +0x14
    bgez(V0, 3),
    # +0x08: nop
    nop(),
    # +0x0C: addiu $v0, $v0, 1      — correct for negative
    addiu(V0, V0, 1),
    # +0x10: sra $v1, $v0, 1        — recompute
    sra(V1, V0, 1),
    # +0x14: sh $v1, 0x30($sp)      — save glyph index (offset 48)
    sh(V1, 0x30, SP),
    # +0x18: j 0x08886954           — return to lw $v0, 68($sp)
    j(0x08886954),
    # +0x1C: nop
    nop(),
])
assert len(ROUTINE9_CODE) == 32, f"Routine 9: expected 32 bytes, got {len(ROUTINE9_CODE)}"

# --- Routine 10: Dialog VWF advance ---
# Entry from VA 0x08886CF4 (j ROUTINE10_VA)
# Replaces: andi $v0, $s5, 0xFF; addu $s3, $s3, $v0
# Returns to 0x08886CFC
TABLE_HI = (WIDTH_TABLE_VA >> 16) & 0xFFFF  # 0x08A9
TABLE_LO = WIDTH_TABLE_VA & 0xFFFF          # 0x7854

ROUTINE10_CODE = b''.join([
    # +0x00: lhu $v0, 0x30($sp)     — load saved glyph index
    lhu(V0, 0x30, SP),
    # +0x04: lui $at, TABLE_HI      — upper 16 bits of table addr
    lui(AT, TABLE_HI),
    # +0x08: ori $at, $at, TABLE_LO — lower 16 bits
    ori(AT, AT, TABLE_LO),
    # +0x0C: addu $at, $at, $v0     — $at = &width_table[glyph_idx]
    addu(AT, AT, V0),
    # +0x10: lbu $v0, 0($at)        — load width
    lbu(V0, 0, AT),
    # +0x14: addu $s3, $s3, $v0     — cursor X += proportional width
    addu(S3, S3, V0),
    # +0x18: j 0x08886CFC           — return to addiu $s1, $s1, 1
    j(0x08886CFC),
    # +0x1C: nop
    nop(),
])
assert len(ROUTINE10_CODE) == 32, f"Routine 10: expected 32 bytes, got {len(ROUTINE10_CODE)}"

# --- Patch points ---

# Patch D: VA 0x08886940 — replace sra with jump to Routine 9
PD_VA  = 0x08886940
PD_OLD = sra(V1, V0, 1)                    # sra $v1, $v0, 1
PD_NEW = j(ROUTINE9_VA)                     # j routine9

# Patch E: VA 0x08886944 — NOP the bgez (now in j's delay slot)
PE_VA  = 0x08886944
PE_OLD = bgez(V0, 3)                       # bgez $v0, 3
PE_NEW = nop()

# Patch F: VA 0x08886CF4 — replace fixed advance with jump to Routine 10
PF_VA  = 0x08886CF4
PF_OLD = to_le(i_type(0xC, S5, V0, 0x00FF))  # andi $v0, $s5, 0x00FF
PF_NEW = j(ROUTINE10_VA)                       # j routine10

# Patch G: VA 0x08886CF8 — NOP the addu (now in j's delay slot)
PG_VA  = 0x08886CF8
PG_OLD = addu(S3, S3, V0)                  # addu $s3, $s3, $v0
PG_NEW = nop()


def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    # Write routine code to code cave
    code_cave_entries = [
        ("Routine 9 (dialog glyph save)", ROUTINE9_VA, ROUTINE9_CODE),
        ("Routine 10 (dialog VWF advance)", ROUTINE10_VA, ROUTINE10_CODE),
    ]

    for label, va, code in code_cave_entries:
        eboot_off, boot_off = va_to_offsets(va)
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            data[off:off+len(code)] = code
            print(f"  {name} at 0x{off:X}: {label} ({len(code)} bytes)")

    # Apply redirect patches
    patches = [
        ("Patch D: glyph save → Routine 9",     PD_VA, PD_OLD, PD_NEW),
        ("Patch E: NOP bgez delay slot",          PE_VA, PE_OLD, PE_NEW),
        ("Patch F: VWF advance → Routine 10",    PF_VA, PF_OLD, PF_NEW),
        ("Patch G: NOP fixed addu delay slot",    PG_VA, PG_OLD, PG_NEW),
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

    print(f"\nDone! Dialog VWF: 2 routines ({len(ROUTINE9_CODE) + len(ROUTINE10_CODE)} bytes)")
    print(f"  Routine 9:  {len(ROUTINE9_CODE)} bytes at VA 0x{ROUTINE9_VA:08X}")
    print(f"  Routine 10: {len(ROUTINE10_CODE)} bytes at VA 0x{ROUTINE10_VA:08X}")


if __name__ == "__main__":
    main()
