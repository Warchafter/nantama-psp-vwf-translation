#!/usr/bin/env python3
"""
VWF Patch v2 for Nanatama: Chronicle of Dungeon Maker (ULJM05434)

Three-in-one patch:
  1. Adds 8 missing lowercase letters (b,j,l,q,s,w,y,z) via MIPS code hook
  2. Regenerates font atlas with all English characters (consistent rendering)
  3. Sets accurate per-glyph VWF widths from font measurements

Applied directly to the ISO (patches both EBOOT.BIN and BOOT.BIN copies).
Font atlas installed as PPSSPP texture replacement.
"""

import struct
import os
import shutil
import math
from PIL import Image, ImageDraw, ImageFont

# =============================================================================
# Constants
# =============================================================================

ELF_BASE = 0x08804000
ELF_FILE_OFFSET = 0x54

# ISO sector offsets for the two ELF copies
ISO_EBOOT_OFFSET = 32 * 2048       # extent 32 = 0x10000
ISO_BOOT_OFFSET  = 56000 * 2048    # extent 56000 = 0x6D60000

# Code cave layout (inside the ELF's free space)
WIDTH_TABLE_VA   = 0x08A97854      # 1568-byte width table
GLYPHS_PER_PAGE  = 784             # 28x28 grid
WIDTH_TABLE_SIZE = GLYPHS_PER_PAGE * 2  # 2 pages = 1568 bytes

# New hook goes after existing 3 VWF routines (80 bytes at 0x08A97E74)
HOOK4_VA    = 0x08A97EC4           # start of new hook routine
HOOK4_POINT = 0x088CCD84           # addu $a1, $zero, $zero (replaced)
HOOK4_NOP   = 0x088CCD88           # lui $v0, 0x08C0 (NOP'd, used as delay slot)

# Font atlas parameters
ATLAS_SIZE = 512
GRID_SIZE  = 28
FONT_SIZE  = 14                    # DejaVu Sans Bold point size

# MIPS register numbers
ZERO, AT, V0, V1, A0, A1 = 0, 1, 2, 3, 4, 5
SP, RA = 29, 31

# =============================================================================
# Missing lowercase letters: (SJIS code, glyph index, character)
# These 8 letters have no entry in the game's binary search table at 0x08AEAB30.
# We hook FUN_088ccd74 to intercept their SJIS codes and return new glyph indices.
#
# Mapped to UPPERCASE glyph positions (B=153, J=161, etc.) because:
#   - PPSSPP texture replacement does NOT work for this game
#   - Positions 776-783 contain Japanese kanji in the original atlas
#   - Using uppercase positions shows readable letters instead of kanji
# =============================================================================

MISSING_LETTERS = [
    (0x8282, 153, 'b'),   # b → B glyph (uppercase fallback)
    (0x828A, 161, 'j'),   # j → J glyph
    (0x828C, 163, 'l'),   # l → L glyph
    (0x8291, 168, 'q'),   # q → Q glyph
    (0x8293, 170, 's'),   # s → S glyph
    (0x8297, 174, 'w'),   # w → W glyph
    (0x8299, 176, 'y'),   # y → Y glyph
    (0x829A, 177, 'z'),   # z → Z glyph
]

# =============================================================================
# Character → glyph index mapping (from encoding_table.txt)
# Used for font atlas rendering and width table population.
# =============================================================================

RENDER_MAP = [
    # Common symbols
    (' ',  18),   # blank space (SJIS 0x8140)
    (',',  21),   # ， (0x8143)
    ('.',  22),   # ．(0x8144)
    (':',  24),   # ： (0x8146)
    ('?',  25),   # ？ (0x8148)
    ('!',  26),   # ！ (0x8149)
    ('/',  30),   # ／ (0x815E)
    ('\u201c', 33),  # " left curly quote (0x8167)
    ('\u201d', 34),  # " right curly quote (0x8168)
    ('(',  35),   # （ (0x8169)
    (')',  36),   # ） (0x816A)
    ('+',  41),   # ＋ (0x817B)
    ('-',  42),   # － (0x817C)
    ('~',  31),   # ～ (0x8160)
    ('=',   0),   # ＝ (0x8181)
    ('%',  17),   # (0x81F4) — repurpose for percent if needed

    # Digits 0-9 (glyphs 142-151)
    *[(str(d), 142 + d) for d in range(10)],

    # Uppercase A-Z (glyphs 152-177)
    *[(chr(c), 152 + (c - ord('A'))) for c in range(ord('A'), ord('Z') + 1)],

    # Existing lowercase (already in encoding table)
    ('a', 44),  ('c', 45),  ('d', 46),  ('e', 47),  ('f', 48),
    ('g', 49),  ('h', 50),  ('i', 51),  ('k', 52),  ('m', 53),
    ('n', 54),  ('o', 55),  ('p', 56),  ('r', 57),  ('t', 58),
    ('u', 59),  ('v', 60),  ('x', 61),

    # Missing lowercase → uppercase fallback (same glyph indices as A-Z)
    # These share glyph positions with their uppercase counterparts.
    # Width table uses uppercase widths, which is correct since the same glyph renders.
    ('b', 153), ('j', 161), ('l', 163), ('q', 168),
    ('s', 170), ('w', 174), ('y', 176), ('z', 177),
]

# =============================================================================
# MIPS Instruction Encoding
# =============================================================================

def mips_j(target):
    return struct.pack('<I', (0x02 << 26) | ((target >> 2) & 0x03FFFFFF))

def mips_nop():
    return struct.pack('<I', 0x00000000)

def mips_lui(rt, imm16):
    return struct.pack('<I', (0x0F << 26) | (rt << 16) | (imm16 & 0xFFFF))

def mips_ori(rt, rs, imm16):
    return struct.pack('<I', (0x0D << 26) | (rs << 21) | (rt << 16) | (imm16 & 0xFFFF))

def mips_addu(rd, rs, rt):
    return struct.pack('<I', (rs << 21) | (rt << 16) | (rd << 11) | 0x21)

def mips_addiu(rt, rs, imm16):
    return struct.pack('<I', (0x09 << 26) | (rs << 21) | (rt << 16) | (imm16 & 0xFFFF))

def mips_beq(rs, rt, offset):
    """BEQ rs, rt, offset. offset is in instructions relative to PC+4."""
    return struct.pack('<I', (0x04 << 26) | (rs << 21) | (rt << 16) | (offset & 0xFFFF))

def mips_jr(rs):
    return struct.pack('<I', (rs << 21) | 0x08)

def va_to_elf_offset(va):
    return va - ELF_BASE + ELF_FILE_OFFSET

# =============================================================================
# SJIS signed representation
# =============================================================================

def sjis_to_signed32(sjis_code):
    """
    Convert a 2-byte SJIS code to the 32-bit value that FUN_088ccd74 computes
    via signed byte loads:
      lb byte1 → sign-extend → sll 8
      lb byte2 → sign-extend → addu
    """
    byte1 = (sjis_code >> 8) & 0xFF
    byte2 = sjis_code & 0xFF
    # Simulate lb (signed byte load: values >= 0x80 become negative)
    sb1 = byte1 - 256 if byte1 >= 0x80 else byte1
    sb2 = byte2 - 256 if byte2 >= 0x80 else byte2
    result = (sb1 << 8) + sb2
    return result & 0xFFFFFFFF


# =============================================================================
# 1. MIPS Hook Code: Missing Lowercase Letters
# =============================================================================

def build_lowercase_hook():
    """
    Build MIPS assembly for Hook 4: intercepts FUN_088ccd74 to handle
    8 missing lowercase letter SJIS codes before the binary search runs.

    Hook point: 0x088CCD84 (addu $a1, $zero, $zero → J hook4)
                0x088CCD88 (lui $v0, 0x08C0 → NOP, executed as delay slot)

    On entry:
      $v1 = signed 32-bit SJIS code (computed by prior instructions)
      $ra = return address (caller's JAL set this)

    On match:  $v0 = glyph_index * 2, jr $ra
    On no match: execute replaced instructions, j 0x088CCD8C

    Layout (52 instructions = 208 bytes):
      [0]     lui $at, 0xFFFF           # shared upper half
      [1-3]   ori/beq/nop for 'b'       # 8 comparison blocks
      [4-6]   ori/beq/nop for 'j'
      ...
      [22-24] ori/beq/nop for 'z'
      [25]    addu $a1, $zero, $zero    # no-match: replaced instruction
      [26]    j 0x088CCD8C              # continue original code
      [27]    lui $v0, 0x08C0           # delay slot: replaced instruction
      [28-30] match_b handler
      [31-33] match_j handler
      ...
      [49-51] match_z handler
    """
    code = bytearray()

    # Compute signed representations
    signed_codes = [(sjis_to_signed32(sjis), glyph, char)
                    for sjis, glyph, char in MISSING_LETTERS]

    # [0] lui $at, 0xFFFF — all signed SJIS codes have upper 16 bits = 0xFFFF
    code += mips_lui(AT, 0xFFFF)

    # [1-24] Eight comparison blocks, 3 instructions each
    # BEQ offset: match handlers start at instruction 28, each block is at
    # instruction 1+i*3. All BEQ offsets are 25.
    for i, (signed_val, glyph, char) in enumerate(signed_codes):
        low16 = signed_val & 0xFFFF
        code += mips_ori(A1, AT, low16)   # ori $a1, $at, low16
        code += mips_beq(V1, A1, 25)      # beq $v1, $a1, match_handler
        code += mips_nop()                 # delay slot

    # [25-27] No-match fallthrough: restore replaced instructions and continue
    code += mips_addu(A1, ZERO, ZERO)     # addu $a1, $zero, $zero
    code += mips_j(0x088CCD8C)            # j past both replaced instructions
    code += mips_lui(V0, 0x08C0)          # delay slot: lui $v0, 0x08C0

    # [28-51] Match handlers: 3 instructions each (addiu + jr + nop)
    for i, (signed_val, glyph, char) in enumerate(signed_codes):
        return_val = glyph * 2            # FUN_088ccd74 returns glyph_index * 2
        code += mips_addiu(V0, ZERO, return_val)
        code += mips_jr(RA)
        code += mips_nop()

    assert len(code) == 52 * 4, f"Expected 208 bytes, got {len(code)}"
    return bytes(code)


# =============================================================================
# 2. Font Atlas Generation
# =============================================================================

def generate_font_atlas(project_dir):
    """
    Generate updated font atlas with all English characters re-rendered
    using DejaVu Sans Bold for consistency. Returns (image, glyph_widths).
    """
    fonts_dir = os.path.join(project_dir, '..', 'fonts')
    atlas_path = os.path.join(fonts_dir, 'font_atlas_english.png')
    img = Image.open(atlas_path).convert('RGBA')
    draw = ImageDraw.Draw(img)

    # Try common font paths across platforms
    font_candidates = [
        os.path.join(fonts_dir, 'DejaVuSans-Bold.ttf'),  # bundled with project
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',  # Linux
        'C:/Windows/Fonts/arial.ttf',  # Windows fallback
    ]
    font_path = None
    for candidate in font_candidates:
        if os.path.isfile(candidate):
            font_path = candidate
            break
    if font_path is None:
        raise FileNotFoundError(
            "Could not find a suitable font. Place DejaVuSans-Bold.ttf "
            "in the same folder as this script, or install DejaVu fonts."
        )
    font = ImageFont.truetype(font_path, FONT_SIZE)

    glyph_widths = {}

    for char, glyph_idx in RENDER_MAP:
        row = glyph_idx // GRID_SIZE
        col = glyph_idx % GRID_SIZE

        # Cell boundaries (floating-point for accuracy with non-integer grid)
        x0 = col * ATLAS_SIZE / GRID_SIZE
        y0 = row * ATLAS_SIZE / GRID_SIZE
        x1 = (col + 1) * ATLAS_SIZE / GRID_SIZE
        y1 = (row + 1) * ATLAS_SIZE / GRID_SIZE

        # Clear cell to transparent
        ix0, iy0 = int(x0), int(y0)
        ix1 = min(int(math.ceil(x1)), ATLAS_SIZE)
        iy1 = min(int(math.ceil(y1)), ATLAS_SIZE)
        clear = Image.new('RGBA', (ix1 - ix0, iy1 - iy0), (0, 0, 0, 0))
        img.paste(clear, (ix0, iy0))

        # Measure character advance width for VWF
        advance = font.getlength(char)
        vwf_width = max(3, int(round(advance)) + 1)  # +1 for inter-char gap

        # Special cases
        if char == ' ':
            vwf_width = 5
        elif char in '.,':
            vwf_width = max(4, vwf_width)
        elif char in '!:':
            vwf_width = max(5, vwf_width)

        glyph_widths[glyph_idx] = vwf_width

        # Skip rendering for space (just need the width)
        if char == ' ':
            continue

        # Draw character centered in cell (white on transparent)
        cell_cx = (x0 + x1) / 2
        cell_cy = (y0 + y1) / 2
        draw.text((cell_cx, cell_cy), char, fill=(255, 255, 255, 255),
                  font=font, anchor='mm')

    return img, glyph_widths


# =============================================================================
# 3. Width Table
# =============================================================================

def build_width_table(glyph_widths, default_width=14):
    """Build 1568-byte width table. One byte per glyph index."""
    table = bytearray([default_width] * WIDTH_TABLE_SIZE)
    for glyph_idx, width in glyph_widths.items():
        if 0 <= glyph_idx < len(table):
            table[glyph_idx] = min(max(width, 1), 255)
    return bytes(table)


# =============================================================================
# 4. ISO Patching
# =============================================================================

def patch_elf_in_iso(iso_data, elf_offset, label):
    """Apply hook 4 patches to one ELF copy in the ISO."""

    def read_va(va, size):
        off = elf_offset + va_to_elf_offset(va)
        return bytes(iso_data[off:off + size])

    def write_va(va, data):
        off = elf_offset + va_to_elf_offset(va)
        iso_data[off:off + len(data)] = data

    # Verify original instructions are intact at hook point
    actual = struct.unpack('<I', read_va(HOOK4_POINT, 4))[0]
    expected = 0x00002821  # addu $a1, $zero, $zero
    if actual != expected:
        print(f"  WARNING: {label} instruction at 0x{HOOK4_POINT:08X} is "
              f"0x{actual:08X}, expected 0x{expected:08X}")
        if actual == struct.unpack('<I', mips_j(HOOK4_VA))[0]:
            print(f"  -> Already patched, skipping hook installation")
            return
        else:
            raise ValueError(f"Unexpected instruction, aborting")

    # Build and write hook code to code cave
    hook_code = build_lowercase_hook()
    write_va(HOOK4_VA, hook_code)
    print(f"  Hook code: {len(hook_code)} bytes at VA 0x{HOOK4_VA:08X}")

    # Install jump to hook at 0x088CCD84
    write_va(HOOK4_POINT, mips_j(HOOK4_VA))
    print(f"  J hook4 at VA 0x{HOOK4_POINT:08X}")

    # NOP the delay slot at 0x088CCD88 (was: lui $v0, 0x08C0)
    write_va(HOOK4_NOP, mips_nop())
    print(f"  NOP at VA 0x{HOOK4_NOP:08X}")

    # Verify hook J instruction
    j_bytes = read_va(HOOK4_POINT, 4)
    expected_j = mips_j(HOOK4_VA)
    assert j_bytes == expected_j, f"Hook J mismatch: {j_bytes.hex()} != {expected_j.hex()}"


def main():
    project_dir = os.path.dirname(os.path.abspath(__file__))
    isos_dir = os.path.join(project_dir, '..', 'isos')
    fonts_dir = os.path.join(project_dir, '..', 'fonts')
    iso_path = os.path.join(isos_dir, 'Nanatama_VWF_final.iso')
    output_iso = os.path.join(isos_dir, 'Nanatama_VWF_v2.iso')

    # ---- Step 1: Font Atlas ----
    print("=== Generating font atlas ===")
    atlas_img, glyph_widths = generate_font_atlas(project_dir)

    # Print width summary
    print("\nVWF widths:")
    for char, glyph_idx in sorted(RENDER_MAP, key=lambda x: x[0]):
        w = glyph_widths.get(glyph_idx, 14)
        display = repr(char) if char in (' ', '\u201c', '\u201d') else char
        print(f"  {display:4s} glyph {glyph_idx:4d}  width={w}")

    # ---- Step 2: Width Table ----
    print("\n=== Building width table ===")
    width_table = build_width_table(glyph_widths)
    print(f"Width table: {len(width_table)} bytes, "
          f"default=14, {len(glyph_widths)} custom entries")

    # ---- Step 3: Patch ISO ----
    print(f"\n=== Patching ISO ===")
    print(f"Input:  {iso_path}")
    print(f"Output: {output_iso}")

    # Copy ISO
    shutil.copy2(iso_path, output_iso)
    print(f"Copied {os.path.getsize(iso_path) / 1048576:.1f} MB")

    with open(output_iso, 'r+b') as f:
        iso_data = bytearray(f.read())

    for label, elf_offset in [("EBOOT", ISO_EBOOT_OFFSET),
                               ("BOOT",  ISO_BOOT_OFFSET)]:
        print(f"\nPatching {label} (ISO offset 0x{elf_offset:X})...")

        # Apply hook
        patch_elf_in_iso(iso_data, elf_offset, label)

        # Write width table
        wt_off = elf_offset + va_to_elf_offset(WIDTH_TABLE_VA)
        iso_data[wt_off:wt_off + len(width_table)] = width_table
        print(f"  Width table at ISO offset 0x{wt_off:X}")

    with open(output_iso, 'wb') as f:
        f.write(iso_data)
    print(f"\nPatched ISO written: {output_iso}")

    # ---- Step 4: Install Font Atlas ----
    print("\n=== Installing font atlas ===")
    atlas_out = os.path.join(fonts_dir, 'font_atlas_english_v2.png')
    atlas_img.save(atlas_out)
    print(f"Saved: {atlas_out}")

    replacement_dir = os.path.expanduser(
        '~/.config/ppsspp/PSP/TEXTURES/ULJM05434/replacements/')
    texture_hashes = [
        '096f1940d105523f4f3760a1',
        '096f1940d2f6fe47251c5c49',
        '096f1940d2f6fe474f3760a1',
        '096f1940d2f6fe47c94afb37',
    ]
    for h in texture_hashes:
        dest = os.path.join(replacement_dir, f'{h}.png')
        shutil.copy2(atlas_out, dest)
    print(f"Installed to {replacement_dir} ({len(texture_hashes)} hashes)")

    # ---- Summary ----
    print("\n=== Done! ===")
    print(f"Hook 4: 8 missing lowercase letters at VA 0x{HOOK4_VA:08X}")
    print(f"Width table: {len(glyph_widths)} custom widths at VA 0x{WIDTH_TABLE_VA:08X}")
    print(f"Font atlas: {atlas_out}")
    print(f"\nTest with PPSSPP: {os.path.basename(output_iso)}")


if __name__ == '__main__':
    main()
