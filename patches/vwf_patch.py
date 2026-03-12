#!/usr/bin/env python3
"""
VWF (Variable Width Font) Patch for Nanatama: Chronicle of Dungeon Maker
Patches the EBOOT.BIN to replace fixed-width character rendering with
per-glyph width lookups from a width table.

Key addresses:
  - FUN_088cd3b4: Core text rendering function
  - $s4 = fixed character width parameter
  - $s2 = cursor X position
  - Glyph index computed at 0x088CD7F4 (after FUN_088ccd74 call)

Patch strategy:
  1. Save glyph index to stack after it's computed
  2. At cursor advance, look up per-glyph width from table instead of using fixed width
  3. Width table stored in free space at 0x08A97854
"""

import struct
import shutil
import sys
import os

# === CONSTANTS ===
ELF_BASE     = 0x08804000   # PSP ELF load address
FILE_OFFSET  = 0x54         # ELF segment file offset

# Free space in the binary for our patch code + width table
# File offset 0x2938A8, 8320 bytes available
CODE_CAVE_FOFF = 0x2938A8
CODE_CAVE_VA   = CODE_CAVE_FOFF - FILE_OFFSET + ELF_BASE  # 0x08A97854

GLYPHS_PER_PAGE = 0x310  # 784 glyphs per atlas page
WIDTH_TABLE_SIZE = GLYPHS_PER_PAGE * 2  # 2 pages worth = 1568 bytes

# Width table goes first in the code cave
WIDTH_TABLE_VA = CODE_CAVE_VA
# Patch code goes after the width table
PATCH_CODE_VA  = WIDTH_TABLE_VA + WIDTH_TABLE_SIZE

def va_to_foff(va):
    return va - ELF_BASE + FILE_OFFSET

def foff_to_va(foff):
    return foff - FILE_OFFSET + ELF_BASE

# === MIPS INSTRUCTION ENCODING ===
def mips_j(target):
    """Encode MIPS J instruction"""
    return struct.pack('<I', (0x02 << 26) | ((target >> 2) & 0x03FFFFFF))

def mips_jal(target):
    """Encode MIPS JAL instruction"""
    return struct.pack('<I', (0x03 << 26) | ((target >> 2) & 0x03FFFFFF))

def mips_nop():
    return struct.pack('<I', 0x00000000)

def mips_lui(rt, imm16):
    """LUI rt, imm16"""
    return struct.pack('<I', (0x0F << 26) | (rt << 16) | (imm16 & 0xFFFF))

def mips_ori(rt, rs, imm16):
    """ORI rt, rs, imm16"""
    return struct.pack('<I', (0x0D << 26) | (rs << 21) | (rt << 16) | (imm16 & 0xFFFF))

def mips_addu(rd, rs, rt):
    """ADDU rd, rs, rt"""
    return struct.pack('<I', (rs << 21) | (rt << 16) | (rd << 11) | 0x21)

def mips_lbu(rt, offset, base):
    """LBU rt, offset(base)"""
    return struct.pack('<I', (0x24 << 26) | (base << 21) | (rt << 16) | (offset & 0xFFFF))

def mips_sw(rt, offset, base):
    """SW rt, offset(base)"""
    return struct.pack('<I', (0x2B << 26) | (base << 21) | (rt << 16) | (offset & 0xFFFF))

def mips_lw(rt, offset, base):
    """LW rt, offset(base)"""
    return struct.pack('<I', (0x23 << 26) | (base << 21) | (rt << 16) | (offset & 0xFFFF))

def mips_sra(rd, rt, sa):
    """SRA rd, rt, sa"""
    return struct.pack('<I', (rt << 16) | (rd << 11) | (sa << 6) | 0x03)

def mips_andi(rt, rs, imm16):
    """ANDI rt, rs, imm16"""
    return struct.pack('<I', (0x0C << 26) | (rs << 21) | (rt << 16) | (imm16 & 0xFFFF))

# Register numbers
ZERO, AT, V0, V1, A0, A1, A2, A3 = 0, 1, 2, 3, 4, 5, 6, 7
S0, S1, S2, S3, S4, S5, S6, S7 = 16, 17, 18, 19, 20, 21, 22, 23
FP, SP, RA = 30, 29, 31

# Stack slot to save glyph index (0x38 appears unused in the function)
GLYPH_SAVE_OFFSET = 0x38


def build_width_table(default_width=14):
    """
    Build the width table. One byte per glyph index.
    For now, use a default width for all glyphs.
    This can be customized later per-glyph once the English font atlas is designed.
    """
    table = bytearray([default_width] * (GLYPHS_PER_PAGE * 2))
    return bytes(table)


def build_patch_code():
    """
    Build the code cave MIPS routines.

    Routine 1 (save_glyph_index): Called from 0x088CD7F4
      - Performs the original: sra $a0, $v0, 1
      - Saves glyph index to stack: sw $a0, 0x38($sp)
      - Returns to 0x088CD7F8

    Routine 2 (vwf_fullwidth): Called from 0x088CDA0C
      - Loads saved glyph index from stack
      - Looks up width from width table
      - Adds to cursor X ($s2)
      - Returns to 0x088CDA14

    Routine 3 (vwf_halfwidth): Called from 0x088CD9DC
      - Same as routine 2 (for English, we use same table; no need for 75% scaling)
      - Returns to 0x088CDA04 (skips the branch at 0x088CDA00 and goes to 0x088CDA04)
    """
    code = bytearray()

    # --- Routine 1: save_glyph_index ---
    # Located at PATCH_CODE_VA + 0
    routine1_va = PATCH_CODE_VA
    code += mips_sra(A0, V0, 1)            # sra $a0, $v0, 1  (original instruction)
    code += mips_sw(A0, GLYPH_SAVE_OFFSET, SP)  # sw $a0, 0x38($sp)  (save glyph index)
    code += mips_j(0x088CD7F8)             # j 0x088CD7F8  (return)
    code += mips_nop()                     # delay slot

    # --- Routine 2: vwf_fullwidth ---
    # Located at PATCH_CODE_VA + 16
    routine2_va = PATCH_CODE_VA + 16
    code += mips_lw(V1, GLYPH_SAVE_OFFSET, SP)  # lw $v1, 0x38($sp)  (load glyph index)
    code += mips_lui(AT, (WIDTH_TABLE_VA >> 16) & 0xFFFF)  # lui $at, hi(width_table)
    code += mips_ori(AT, AT, WIDTH_TABLE_VA & 0xFFFF)      # ori $at, $at, lo(width_table)
    code += mips_addu(AT, AT, V1)          # addu $at, $at, $v1  (table + index)
    code += mips_lbu(V1, 0, AT)            # lbu $v1, 0($at)  (load width)
    code += mips_addu(S2, S2, V1)          # addu $s2, $s2, $v1  (cursor_x += width)
    code += mips_j(0x088CDA14)             # j 0x088CDA14  (skip original advance, go to s1++)
    code += mips_nop()                     # delay slot

    # --- Routine 3: vwf_halfwidth ---
    # Located at PATCH_CODE_VA + 48
    # For English translation, use same width table (no 75% scaling needed)
    routine3_va = PATCH_CODE_VA + 48
    code += mips_lw(V1, GLYPH_SAVE_OFFSET, SP)  # lw $v1, 0x38($sp)
    code += mips_lui(AT, (WIDTH_TABLE_VA >> 16) & 0xFFFF)
    code += mips_ori(AT, AT, WIDTH_TABLE_VA & 0xFFFF)
    code += mips_addu(AT, AT, V1)
    code += mips_lbu(V1, 0, AT)
    code += mips_addu(S2, S2, V1)
    code += mips_j(0x088CDA04)             # j past the branch to s1++ increment path
    code += mips_nop()

    return bytes(code), routine1_va, routine2_va, routine3_va


def apply_patch(input_path, output_path):
    """Apply the VWF patch to the EBOOT.BIN"""

    with open(input_path, 'rb') as f:
        data = bytearray(f.read())

    print(f"Loaded {input_path}: {len(data)} bytes")

    # Verify we're patching the right binary
    assert data[:4] == b'\x7fELF', "Not an ELF file!"

    # Build the width table and patch code
    width_table = build_width_table(default_width=14)
    patch_code, r1_va, r2_va, r3_va = build_patch_code()

    print(f"\nWidth table: {len(width_table)} bytes at VA 0x{WIDTH_TABLE_VA:08X}")
    print(f"Patch code:  {len(patch_code)} bytes at VA 0x{PATCH_CODE_VA:08X}")
    print(f"  Routine 1 (save glyph index): 0x{r1_va:08X}")
    print(f"  Routine 2 (VWF fullwidth):    0x{r2_va:08X}")
    print(f"  Routine 3 (VWF halfwidth):    0x{r3_va:08X}")

    # === Write width table to free space ===
    wt_foff = va_to_foff(WIDTH_TABLE_VA)
    print(f"\nWriting width table at file offset 0x{wt_foff:06X}...")
    data[wt_foff:wt_foff + len(width_table)] = width_table

    # === Write patch code after width table ===
    pc_foff = va_to_foff(PATCH_CODE_VA)
    print(f"Writing patch code at file offset 0x{pc_foff:06X}...")
    data[pc_foff:pc_foff + len(patch_code)] = patch_code

    # === Hook 1: Save glyph index after FUN_088ccd74 returns ===
    # Original at 0x088CD7F4: sra $a0, $v0, 1
    # Replace with: j routine1
    hook1_foff = va_to_foff(0x088CD7F4)
    print(f"\nHook 1 at 0x088CD7F4 (file 0x{hook1_foff:06X}): save glyph index")
    print(f"  Original: {data[hook1_foff:hook1_foff+4].hex()}")
    data[hook1_foff:hook1_foff + 4] = mips_j(r1_va)
    # The next instruction (0x088CD7F8) stays as-is
    print(f"  Patched:  {data[hook1_foff:hook1_foff+4].hex()}")

    # === Hook 2: VWF for fullwidth glyph advance ===
    # Original at 0x088CDA0C-0x088CDA10:
    #   andi $v1, $s4, 0xff
    #   addu $s2, $s2, $v1
    # Replace with: j routine2 + nop
    hook2_foff = va_to_foff(0x088CDA0C)
    print(f"\nHook 2 at 0x088CDA0C (file 0x{hook2_foff:06X}): VWF fullwidth advance")
    print(f"  Original: {data[hook2_foff:hook2_foff+8].hex()}")
    data[hook2_foff:hook2_foff + 4] = mips_j(r2_va)
    data[hook2_foff + 4:hook2_foff + 8] = mips_nop()
    print(f"  Patched:  {data[hook2_foff:hook2_foff+8].hex()}")

    # === Hook 3: VWF for halfwidth glyph advance ===
    # Original at 0x088CD9DC: andi $a0, $s4, 0xff (start of half-width calc)
    # Replace with: j routine3 + nop
    hook3_foff = va_to_foff(0x088CD9DC)
    print(f"\nHook 3 at 0x088CD9DC (file 0x{hook3_foff:06X}): VWF halfwidth advance")
    print(f"  Original: {data[hook3_foff:hook3_foff+8].hex()}")
    data[hook3_foff:hook3_foff + 4] = mips_j(r3_va)
    data[hook3_foff + 4:hook3_foff + 8] = mips_nop()
    print(f"  Patched:  {data[hook3_foff:hook3_foff+8].hex()}")

    # === Write output ===
    with open(output_path, 'wb') as f:
        f.write(data)

    print(f"\nPatched EBOOT written to: {output_path}")
    print(f"Width table is at VA 0x{WIDTH_TABLE_VA:08X} ({WIDTH_TABLE_SIZE} bytes)")
    print(f"Edit the width table to set per-glyph widths once you have the English font atlas.")

    return True


if __name__ == '__main__':
    input_file = os.path.join(os.path.dirname(__file__), "EBOOT.BIN")
    output_file = os.path.join(os.path.dirname(__file__), "EBOOT_VWF.BIN")

    if not os.path.exists(input_file):
        print(f"Error: {input_file} not found")
        sys.exit(1)

    print("=== Nanatama VWF Patch ===")
    print(f"Input:  {input_file}")
    print(f"Output: {output_file}")
    print()

    apply_patch(input_file, output_file)

    print("\n=== Done! ===")
    print("Next steps:")
    print("  1. Replace EBOOT.BIN in the ISO with EBOOT_VWF.BIN")
    print("  2. Design your English font atlas (512x512, 18px grid)")
    print("  3. Update the width table with per-glyph pixel widths")
    print("  4. Test in PPSSPP")
