#!/usr/bin/env python3
"""
Patch 16: Full Lowercase Support
Injects T4 pixel data for 8 missing lowercase letters (b,j,l,q,s,w,y,z)
directly into the font atlas texture buffer at runtime.

Architecture:
- Loads glyph images from lowercase_glyphs.png (144x18, 8 cells of 18x18)
  or falls back to PIL rendering with Liberation Sans Bold
- Encodes as T4 (4bpp) pixel data matching the game's CLUT
- Stores T4 data in the code cave
- MIPS hook copies glyph data to texture buffer after font load
- Updates Hook 4 to map lowercase SJIS codes to new glyph positions (776-783)
- Updates VWF width and left-margin tables

Glyph image format:
  144x18 grayscale PNG, white glyphs on black background.
  8 cells (18x18 each), left-to-right order: b, j, l, q, s, w, y, z
  Use reference_lowercase.png and reference_uppercase_BJLQSWYZ.png for style.

Must be applied AFTER vwf_patch_v2.py and all other VWF patches.
"""

import struct
import os
from PIL import Image, ImageDraw, ImageFont

# =============================================================================
# Constants
# =============================================================================

ISO = "../isos/Nanatama_VWF_v2.iso"
EBOOT_OFFSET = 0x10000
BOOT_OFFSET = 0x6D60000
VA_BASE = 0x08804000
VA_TO_FILE = 0x54  # ELF segment offset (matches p_offset from ELF header)

# Font atlas layout
GRID_SIZE = 28       # 28 columns per row
CELL_SIZE = 18       # 18 pixels per glyph cell
TEX_WIDTH = 512      # texture width in pixels
TEX_STRIDE = 256     # T4 stride: 512 / 2 bytes per row

# Target glyph positions (page 0, row 27, cols 20-27)
# These positions are beyond the current JP font data but within
# the allocated texture buffer (which spans 0x22000 bytes)
GLYPH_START = 776    # first glyph index
GLYPH_ROW = 27       # row in the 28-row grid
GLYPH_COL_START = 20 # starting column

# The 8 missing lowercase letters and their new glyph positions
LOWERCASE_GLYPHS = [
    ('b', 776), ('j', 777), ('l', 778), ('q', 779),
    ('s', 780), ('w', 781), ('y', 782), ('z', 783),
]

# Pixel coordinates for the glyph strip
STRIP_Y = GLYPH_ROW * CELL_SIZE      # 486
STRIP_X = GLYPH_COL_START * CELL_SIZE  # 360
STRIP_WIDTH = 8 * CELL_SIZE           # 144 pixels
STRIP_BYTES = STRIP_WIDTH // 2         # 72 bytes per row at T4

# T4 byte offset in texture buffer for strip start
# offset = Y * stride + X / 2
STRIP_TEX_OFFSET = STRIP_Y * TEX_STRIDE + STRIP_X // 2  # 124,596 = 0x1E714

# Code cave addresses (VA)
ROUTINE16_VA = 0x08A98890   # Start of injection routine
ROUTINE16_SIZE = 24 * 4     # 24 instructions = 96 bytes
GLYPH_DATA_VA = ROUTINE16_VA + ROUTINE16_SIZE  # 0x08A988F0
GLYPH_DATA_SIZE = 18 * STRIP_BYTES  # 18 rows * 72 bytes = 1,296 bytes

# Hook 4 Routine 4 address (for updating glyph mappings)
ROUTINE4_VA = 0x08A97EC4

# Width table and left-margin table addresses
WIDTH_TABLE_VA = 0x08A97854
LEFT_MARGIN_TABLE_VA = 0x08A9818C

# FUN_088cf8e0 JP path branch (to be replaced with our hook)
# After memcpy + texture ptr setup, the JP path does beq $0,$0 to epilogue.
# We replace that branch with j ROUTINE16, which copies glyph data then jumps to epilogue.
HOOK_SITE_VA = 0x088CF960     # beq $zero,$zero,epilogue → j ROUTINE16
EPILOGUE_VA = 0x088CF9B0      # lw $ra,0xC($sp) — function epilogue

# _DAT_08c5dbe4 BSS address (texture buffer base pointer)
DAT_08c5dbe4_ADDR = 0x08c5dbe4  # lui 0x8C6 + lw offset -9244

# MIPS register numbers
ZERO, AT, V0, V1 = 0, 1, 2, 3
A0, A1 = 4, 5
T0, T1 = 8, 9
RA = 31


# =============================================================================
# MIPS Instruction Encoding
# =============================================================================

def mips_lui(rt, imm16):
    return struct.pack('<I', (0x0F << 26) | (rt << 16) | (imm16 & 0xFFFF))

def mips_ori(rt, rs, imm16):
    return struct.pack('<I', (0x0D << 26) | (rs << 21) | (rt << 16) | (imm16 & 0xFFFF))

def mips_addiu(rt, rs, imm16):
    return struct.pack('<I', (0x09 << 26) | (rs << 21) | (rt << 16) | (imm16 & 0xFFFF))

def mips_addu(rd, rs, rt):
    return struct.pack('<I', (rs << 21) | (rt << 16) | (rd << 11) | 0x21)

def mips_lw(rt, offset, rs):
    return struct.pack('<I', (0x23 << 26) | (rs << 21) | (rt << 16) | (offset & 0xFFFF))

def mips_sw(rt, offset, rs):
    return struct.pack('<I', (0x2B << 26) | (rs << 21) | (rt << 16) | (offset & 0xFFFF))

def mips_bne(rs, rt, offset):
    return struct.pack('<I', (0x05 << 26) | (rs << 21) | (rt << 16) | (offset & 0xFFFF))

def mips_j(target):
    return struct.pack('<I', (0x02 << 26) | ((target >> 2) & 0x03FFFFFF))

def mips_jr(rs):
    return struct.pack('<I', (rs << 21) | 0x08)

def mips_nop():
    return struct.pack('<I', 0)


# =============================================================================
# Glyph Rendering
# =============================================================================

GLYPH_IMAGE = "lowercase_glyphs.png"  # User-provided glyph image (144x18)
GLYPH_IMAGE_DIRS = ["../fonts"]       # Additional directories to search


def load_glyphs_from_image(image_path):
    """
    Load 8 glyph cells from a user-provided 144x18 PNG image.
    Each cell is 18x18 pixels, grayscale, white-on-black.
    Returns list of (letter, Image, pixel_width) tuples.
    """
    img = Image.open(image_path).convert('L')
    w, h = img.size
    if w != 8 * CELL_SIZE or h != CELL_SIZE:
        raise ValueError(
            f"Expected {8 * CELL_SIZE}x{CELL_SIZE} image, got {w}x{h}. "
            f"Image should be 8 cells of {CELL_SIZE}x{CELL_SIZE} side by side."
        )

    results = []
    for i, (letter, glyph_idx) in enumerate(LOWERCASE_GLYPHS):
        cell = img.crop((i * CELL_SIZE, 0, (i + 1) * CELL_SIZE, CELL_SIZE))

        # Calculate pixel width from non-zero columns
        pixels = cell.load()
        min_x, max_x = CELL_SIZE, 0
        for px in range(CELL_SIZE):
            for py in range(CELL_SIZE):
                if pixels[px, py] > 0:
                    min_x = min(min_x, px)
                    max_x = max(max_x, px)
        pixel_width = max_x - min_x + 1 if max_x >= min_x else 8

        results.append((letter, cell, pixel_width))

    return results


def render_lowercase_glyphs():
    """
    Load glyphs from user-provided image, or fall back to PIL rendering.
    Returns list of (letter, Image, pixel_width) tuples.
    """
    # Check for user-provided glyph image in script dir, CWD, and fonts dir
    script_dir = os.path.dirname(os.path.abspath(__file__))
    search_dirs = [script_dir, os.getcwd()]
    search_dirs += [os.path.join(script_dir, d) for d in GLYPH_IMAGE_DIRS]
    for search_dir in search_dirs:
        candidate = os.path.join(search_dir, GLYPH_IMAGE)
        if os.path.isfile(candidate):
            # Verify it's not all-black (empty template)
            test_img = Image.open(candidate).convert('L')
            if test_img.getextrema()[1] > 0:  # max pixel > 0 means has content
                print(f"  Loading glyphs from: {candidate}")
                return load_glyphs_from_image(candidate)
            else:
                print(f"  Found {GLYPH_IMAGE} but it's empty (all black), using fallback")

    print("  No glyph image found, rendering with Liberation Sans Bold (fallback)")
    font_candidates = [
        '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
        'C:/Windows/Fonts/arialbd.ttf',
    ]
    font_path = None
    for c in font_candidates:
        if os.path.isfile(c):
            font_path = c
            break
    if not font_path:
        raise FileNotFoundError("No suitable bold font found")

    font = ImageFont.truetype(font_path, 14)
    results = []

    for letter, glyph_idx in LOWERCASE_GLYPHS:
        img = Image.new('L', (CELL_SIZE, CELL_SIZE), 0)
        draw = ImageDraw.Draw(img)

        bbox = draw.textbbox((0, 0), letter, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]

        x = (CELL_SIZE - tw) // 2 - bbox[0]
        y = (CELL_SIZE - th) // 2 - bbox[1] + 1

        draw.text((x, y), letter, fill=255, font=font)

        pixels = img.load()
        min_x, max_x = CELL_SIZE, 0
        for px in range(CELL_SIZE):
            for py in range(CELL_SIZE):
                if pixels[px, py] > 0:
                    min_x = min(min_x, px)
                    max_x = max(max_x, px)
        pixel_width = max_x - min_x + 1 if max_x >= min_x else 8

        results.append((letter, img, pixel_width))

    return results


def quantize_to_t4(img):
    """
    Quantize an 18x18 grayscale image to 16 levels (T4 indices 0-15).
    Returns 18x18 array of index values.
    """
    pixels = img.load()
    indices = []
    for y in range(CELL_SIZE):
        row = []
        for x in range(CELL_SIZE):
            gray = pixels[x, y]
            # Map 0 → 0, 1-255 → 1-15 linearly
            if gray == 0:
                idx = 0
            else:
                idx = max(1, min(15, round(gray * 15 / 255)))
            row.append(idx)
        indices.append(row)
    return indices


def pack_t4_strip(all_glyph_indices):
    """
    Pack 8 side-by-side glyphs into T4 byte data.
    Input: list of 8 glyphs, each a 18x18 array of indices.
    Output: bytes (18 rows * 72 bytes per row = 1296 bytes)

    T4 nibble order: low nibble = even X pixel, high nibble = odd X pixel
    """
    data = bytearray()
    for row in range(CELL_SIZE):  # 18 rows
        row_pixels = []
        for glyph_idx_arr in all_glyph_indices:
            row_pixels.extend(glyph_idx_arr[row])  # 18 pixels per glyph

        # Pack 144 pixels into 72 bytes
        for i in range(0, len(row_pixels), 2):
            lo = row_pixels[i] & 0xF
            hi = row_pixels[i + 1] & 0xF if i + 1 < len(row_pixels) else 0
            data.append((hi << 4) | lo)

    assert len(data) == GLYPH_DATA_SIZE, f"Expected {GLYPH_DATA_SIZE}, got {len(data)}"
    return bytes(data)


# =============================================================================
# MIPS Routine Generation
# =============================================================================

def generate_injection_routine():
    """
    Generate MIPS code for Routine 16: copy glyph T4 data from code cave
    to the texture buffer after JP font load.

    Register usage: $v0, $v1, $a0, $a1, $at, $t0, $t1 (all caller-saved)
    """
    code = bytearray()

    # [0-1] Load _DAT_08c5dbe4 (texture buffer base pointer)
    # Address 0x08c5dbe4: lui 0x8C6 (= 0x08C60000), lw offset = 0xdbe4 - 0x10000 = -9244
    code += mips_lui(V0, 0x8C6)                 # [0]
    code += mips_lw(V0, -9244, V0)              # [1] $v0 = _DAT_08c5dbe4

    # [2-3] Add 0x840000 to get texture buffer base
    code += mips_lui(AT, 0x84)                  # [2]
    code += mips_addu(V0, V0, AT)               # [3] $v0 = texture_base

    # [4-6] Add offset for row 27, col 20 (byte offset 0x1E714)
    # 0x1E714 = 0x10000 + 0xE714
    code += mips_lui(AT, 1)                     # [4] $at = 0x10000
    code += mips_ori(AT, AT, 0xE714)            # [5] $at = 0x1E714
    code += mips_addu(A0, V0, AT)               # [6] $a0 = dest ptr

    # [7-8] Load source address (glyph data in code cave)
    glyph_hi = (GLYPH_DATA_VA >> 16) & 0xFFFF
    glyph_lo = GLYPH_DATA_VA & 0xFFFF
    # If lo >= 0x8000, lui needs +1 due to sign extension of addiu/ori
    # ori doesn't sign extend, so we're fine
    code += mips_lui(A1, glyph_hi)              # [7]
    code += mips_ori(A1, A1, glyph_lo)          # [8] $a1 = glyph data ptr

    # [9] Row counter = 18
    code += mips_addiu(T0, ZERO, 18)            # [9]

    # [10] ROW_LOOP: Word counter = 18 (72 bytes = 18 words per row)
    code += mips_addiu(T1, ZERO, 18)            # [10] ROW_LOOP

    # [11-17] WORD_LOOP: Copy one word
    code += mips_lw(V1, 0, A1)                  # [11] WORD_LOOP: load
    code += mips_sw(V1, 0, A0)                  # [12] store
    code += mips_addiu(A1, A1, 4)               # [13] src += 4
    code += mips_addiu(A0, A0, 4)               # [14] dst += 4
    code += mips_addiu(T1, T1, -1)              # [15] word_count--
    code += mips_bne(T1, ZERO, -6)              # [16] bne to WORD_LOOP (instr 11)
    code += mips_nop()                           # [17]

    # [18] Advance dest by (stride - bytes_copied) = 256 - 72 = 184
    code += mips_addiu(A0, A0, 184)             # [18]

    # [19-21] Decrement row counter, loop
    code += mips_addiu(T0, T0, -1)              # [19]
    code += mips_bne(T0, ZERO, -11)             # [20] bne to ROW_LOOP (instr 10)
    code += mips_nop()                           # [21]

    # [22-23] Jump to epilogue of FUN_088cf8e0
    code += mips_j(EPILOGUE_VA)                 # [22]
    code += mips_nop()                           # [23]

    assert len(code) == ROUTINE16_SIZE, f"Expected {ROUTINE16_SIZE}, got {len(code)}"
    return bytes(code)


def generate_hook4_updates():
    """
    Generate patches for Routine 4's match handlers to use new glyph positions.
    Returns list of (offset_within_routine4, new_instruction_bytes) tuples.

    Routine 4 layout:
      [0]     lui $at, 0xFFFF
      [1-24]  8 comparison blocks (3 instructions each)
      [25-27] no-match fallthrough
      [28-51] 8 match handlers (3 instructions each)

    Each match handler at [28+i*3]:
      addiu $v0, $zero, glyph_index * 2
      jr $ra
      nop
    """
    patches = []
    for i, (letter, glyph_idx) in enumerate(LOWERCASE_GLYPHS):
        handler_offset = (28 + i * 3) * 4  # byte offset within routine 4
        return_val = glyph_idx * 2  # FUN_088ccd74 returns glyph_index * 2
        new_instr = mips_addiu(V0, ZERO, return_val)
        patches.append((handler_offset, new_instr))
    return patches


# =============================================================================
# ISO Patching
# =============================================================================

def va_to_file_offset(va):
    """Convert virtual address to file offset within EBOOT/BOOT."""
    return va - VA_BASE + VA_TO_FILE


def patch_at(f, iso_base, va, data):
    """Write data at a virtual address within an ELF binary in the ISO."""
    offset = iso_base + va_to_file_offset(va)
    f.seek(offset)
    f.write(data)


def main():
    if not os.path.isfile(ISO):
        print(f"Error: {ISO} not found")
        return

    print("=" * 60)
    print("  Patch 16: Full Lowercase Support")
    print("  Injecting b, j, l, q, s, w, y, z glyphs")
    print("=" * 60)
    print()

    # Step 1: Render glyphs
    print("[1/5] Rendering lowercase glyphs...")
    glyph_results = render_lowercase_glyphs()
    for letter, img, pw in glyph_results:
        print(f"  '{letter}' pixel_width={pw}")

    # Step 2: Encode as T4
    print("\n[2/5] Encoding as T4 (4bpp)...")
    all_indices = []
    for letter, img, pw in glyph_results:
        indices = quantize_to_t4(img)
        all_indices.append(indices)

    t4_data = pack_t4_strip(all_indices)
    print(f"  T4 data: {len(t4_data)} bytes")

    # Step 3: Generate MIPS code
    print("\n[3/5] Generating MIPS injection routine...")
    routine_code = generate_injection_routine()
    print(f"  Routine 16: {len(routine_code)} bytes at VA 0x{ROUTINE16_VA:08X}")
    print(f"  Glyph data: {len(t4_data)} bytes at VA 0x{GLYPH_DATA_VA:08X}")

    # Step 4: Generate Hook 4 updates
    print("\n[4/5] Generating Hook 4 mapping updates...")
    hook4_patches = generate_hook4_updates()
    for i, (offset, instr) in enumerate(hook4_patches):
        letter, glyph_idx = LOWERCASE_GLYPHS[i]
        print(f"  '{letter}' → glyph {glyph_idx} (return {glyph_idx * 2})")

    # Step 5: Calculate VWF widths and left margins
    print("\n[5/5] Calculating VWF widths and left margins...")
    width_patches = []
    margin_patches = []
    for letter, img, pixel_width in glyph_results:
        glyph_idx = [g for l, g in LOWERCASE_GLYPHS if l == letter][0]
        advance = max(pixel_width + 1, 7)
        margin = max(0, (16 - pixel_width) // 2)
        width_patches.append((glyph_idx, advance))
        margin_patches.append((glyph_idx, margin))
        print(f"  '{letter}' glyph {glyph_idx}: width={pixel_width}, advance={advance}, margin={margin}")

    # Apply all patches
    print(f"\nApplying patches to {ISO}...")

    with open(ISO, 'r+b') as f:
        for iso_base, label in [(EBOOT_OFFSET, "EBOOT"), (BOOT_OFFSET, "BOOT")]:
            print(f"\n  Patching {label}...")

            # A: Write injection routine to code cave
            patch_at(f, iso_base, ROUTINE16_VA, routine_code)
            print(f"    Routine 16 at 0x{ROUTINE16_VA:08X} ({len(routine_code)} bytes)")

            # B: Write T4 glyph data to code cave
            patch_at(f, iso_base, GLYPH_DATA_VA, t4_data)
            print(f"    Glyph data at 0x{GLYPH_DATA_VA:08X} ({len(t4_data)} bytes)")

            # C: Install hook in FUN_088cf8e0 JP path
            # Replace: beq $zero, $zero, 0x088CF984 → j ROUTINE16_VA
            hook_instr = mips_j(ROUTINE16_VA)
            patch_at(f, iso_base, HOOK_SITE_VA, hook_instr)
            # Also NOP the delay slot (already a NOP, but be safe)
            patch_at(f, iso_base, HOOK_SITE_VA + 4, mips_nop())
            print(f"    Hook at 0x{HOOK_SITE_VA:08X} → j 0x{ROUTINE16_VA:08X}")

            # D: Update Hook 4 match handlers
            for offset, instr in hook4_patches:
                patch_at(f, iso_base, ROUTINE4_VA + offset, instr)
            print(f"    Hook 4 updated (8 glyph mappings → 776-783)")

            # E: Update VWF width table
            for glyph_idx, advance in width_patches:
                width_va = WIDTH_TABLE_VA + glyph_idx
                patch_at(f, iso_base, width_va, bytes([advance & 0xFF]))
            print(f"    Width table updated (8 entries)")

            # F: Update left-margin table
            for glyph_idx, margin in margin_patches:
                margin_va = LEFT_MARGIN_TABLE_VA + glyph_idx
                patch_at(f, iso_base, margin_va, bytes([margin & 0xFF]))
            print(f"    Left-margin table updated (8 entries)")

    print("\n" + "=" * 60)
    print("  Patch applied successfully!")
    print(f"  8 lowercase glyphs injected at positions {GLYPH_START}-{GLYPH_START+7}")
    print("=" * 60)

    # Print glyph preview
    print("\nGlyph preview (T4 indices, 0=transparent, F=brightest):")
    for letter, img, pw in glyph_results:
        indices = quantize_to_t4(img)
        print(f"\n  '{letter}' (width={pw}):")
        for row in indices:
            print("    " + "".join(f"{v:X}" for v in row))


if __name__ == "__main__":
    main()
