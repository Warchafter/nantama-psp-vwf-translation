#!/usr/bin/env python3
"""
Hook 5 v2: Improved word wrap with hard-wrap fallback for non-spaces.

Fixes: long words that exceed max pixel width now wrap before the overflowing
character instead of rendering off-screen.

Only updates Routine 5 (Patch 3). Patches 1 and 2 are already applied.
"""

ISO = "../isos/Nanatama_VWF_v2.iso"

BASE = 0x08803FAC
EBOOT_BASE = 0x10000
BOOT_BASE  = 0x6D60000

def va_to_offsets(va):
    elf_off = va - BASE
    return (EBOOT_BASE + elf_off, BOOT_BASE + elf_off)

# Routine 5 v2 at VA 0x08A97F94 (27 instructions, 108 bytes)
#
# Logic:
#   1. Compute max_pixel_width = max_chars * char_width
#   2. Compute line_width = cursor_x - initial_x
#   3. If line_width >= max_pixel_width (overflowing):
#      a. Perform wrap (reset counter, cursor, advance Y)
#      b. If space: skip rendering, jump to byte index increment
#      c. If not space: render character on the new line (hard wrap)
#   4. If line_width < max_pixel_width (fits):
#      a. If space: route to original space handler
#      b. If not space: route to original non-space handler
#
# Registers: $v0 = space result (0=space), $s2=cursorX, $fp=initialX,
#   $s1=charcount, $s4=param4, $s5=Y, $s6=height, $s7=spacing
#   $a0, $v1, $at used as temporaries (safe — recalculated downstream)

SPACE_WIDTH = 8  # pixels to advance for space characters (vs 16px original)

P3_VA = 0x08A97F94
P3_CODE = bytes([
    # +0x00: lw $v1, 0x30($sp)              # max_chars
    0x30, 0x00, 0xA3, 0x8F,
    # +0x04: addiu $at, $r0, 0xFF
    0xFF, 0x00, 0x01, 0x24,
    # +0x08: beq $v1, $at, width_ok (+19)   # skip if no-wrap mode (0xFF)
    0x13, 0x00, 0x61, 0x10,
    # +0x0C: andi $at, $s4, 0xFF            # DELAY: char_width (safe for both paths)
    0xFF, 0x00, 0x81, 0x32,
    # +0x10: multu $v1, $at                 # max_chars * char_width
    0x19, 0x00, 0x61, 0x00,
    # +0x14: mflo $at                       # $at = max_pixel_width
    0x12, 0x08, 0x00, 0x00,
    # +0x18: subu $a0, $s2, $fp             # $a0 = line_width
    0x23, 0x20, 0x5E, 0x02,
    # +0x1C: slt $a0, $a0, $at              # line_width < max?
    0x2A, 0x20, 0x81, 0x00,
    # +0x20: bne $a0, $r0, width_ok (+13)   # if fits, skip wrap
    0x0D, 0x00, 0x80, 0x14,
    # +0x24: nop
    0x00, 0x00, 0x00, 0x00,

    # --- WRAP (line exceeds max pixel width) ---
    # +0x28: addiu $s1, $r0, 0              # reset char counter
    0x00, 0x00, 0x11, 0x24,
    # +0x2C: addu $s2, $fp, $r0             # reset cursor X = initial X
    0x21, 0x90, 0xC0, 0x03,
    # +0x30: andi $a0, $s6, 0xFF            # height & 0xFF
    0xFF, 0x00, 0xC4, 0x32,
    # +0x34: andi $v1, $s7, 0xFF            # spacing & 0xFF
    0xFF, 0x00, 0xE3, 0x32,
    # +0x38: addu $a0, $a0, $v1             # height + spacing
    0x21, 0x20, 0x83, 0x00,
    # +0x3C: addu $s5, $s5, $a0             # Y += height + spacing
    0x21, 0xA8, 0xA4, 0x02,
    # +0x40: bne $v0, $r0, goto_render (+3) # not space? render on new line
    0x03, 0x00, 0x40, 0x14,
    # +0x44: nop
    0x00, 0x00, 0x00, 0x00,
    # +0x48: j 0x088CDA18                   # space: skip to byte index inc
    0x86, 0x36, 0x23, 0x0A,
    # +0x4C: nop
    0x00, 0x00, 0x00, 0x00,

    # --- goto_render: non-space rendering path ---
    # +0x50: j 0x088CD6E0
    0xB8, 0x35, 0x23, 0x0A,
    # +0x54: nop
    0x00, 0x00, 0x00, 0x00,

    # --- width_ok: line fits ---
    # +0x58: bne $v0, $r0, goto_render (-3) # not space? render normally
    0xFD, 0xFF, 0x40, 0x14,
    # +0x5C: nop
    0x00, 0x00, 0x00, 0x00,
    # +0x60: addiu $s2, $s2, SPACE_WIDTH    # space: advance cursor by 8px
    0x08, 0x00, 0x52, 0x26,
    # +0x64: j 0x088CDA18                   # skip to byte index inc
    0x86, 0x36, 0x23, 0x0A,
    # +0x68: addiu $s1, $s1, 1              # DELAY: increment char counter
    0x01, 0x00, 0x31, 0x26,
])

assert len(P3_CODE) == 108, f"Routine 5 v2 should be 108 bytes, got {len(P3_CODE)}"

def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    eboot_off, boot_off = va_to_offsets(P3_VA)

    for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
        data[off:off+len(P3_CODE)] = P3_CODE
        print(f"  {name} patched at ISO 0x{off:X} (VA 0x{P3_VA:08X}): {len(P3_CODE)} bytes")

    print(f"Writing {ISO}...")
    with open(ISO, "wb") as f:
        f.write(data)
    print("Done! Routine 5 v2 applied (27 instructions, 108 bytes)")

if __name__ == "__main__":
    main()
