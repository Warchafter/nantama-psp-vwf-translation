#!/usr/bin/env python3
"""
Hook 5 v3: Dual-threshold word wrap.

- Hard limit (100% of max_pixel_width): forces wrap for non-space characters
- Soft limit (max - 2*char_width): wraps at spaces with margin for next word

This prevents orphaned punctuation like "TEA." -> "TEA" / "." by wrapping
earlier at word boundaries while keeping the full line width for hard wraps.
"""

ISO = "../isos/Nanatama_VWF_v2.iso"
BASE = 0x08803FAC
EBOOT_BASE = 0x10000
BOOT_BASE  = 0x6D60000

def va_to_offsets(va):
    elf_off = va - BASE
    return (EBOOT_BASE + elf_off, BOOT_BASE + elf_off)

P3_VA = 0x08A97F94
P3_CODE = bytes([
    # +0x00: lw $v1, 0x30($sp)              # max_chars
    0x30, 0x00, 0xA3, 0x8F,
    # +0x04: addiu $at, $r0, 0xFF
    0xFF, 0x00, 0x01, 0x24,
    # +0x08: beq $v1, $at, width_ok (+32)   # skip if no-wrap (0xFF)
    0x20, 0x00, 0x61, 0x10,
    # +0x0C: nop
    0x00, 0x00, 0x00, 0x00,
    # +0x10: andi $at, $s4, 0xFF            # char_width
    0xFF, 0x00, 0x81, 0x32,
    # +0x14: multu $v1, $at                 # max_chars * char_width
    0x19, 0x00, 0x61, 0x00,
    # +0x18: mflo $at                       # $at = max_pixel_width (hard limit)
    0x12, 0x08, 0x00, 0x00,
    # +0x1C: subu $a0, $s2, $fp             # $a0 = line_width
    0x23, 0x20, 0x5E, 0x02,
    # +0x20: bne $v0, $r0, check_hard (+9)  # not space → hard check only
    0x09, 0x00, 0x40, 0x14,
    # +0x24: nop
    0x00, 0x00, 0x00, 0x00,

    # --- Space path: soft limit check (max - 2*char_width) ---
    # +0x28: andi $v1, $s4, 0xFF            # reload char_width
    0xFF, 0x00, 0x83, 0x32,
    # +0x2C: sll $v1, $v1, 1                # 2 * char_width
    0x40, 0x18, 0x03, 0x00,
    # +0x30: subu $v1, $at, $v1             # soft_limit = max - 2*char
    0x23, 0x18, 0x23, 0x00,
    # +0x34: slt $v1, $a0, $v1              # line_width < soft_limit?
    0x2A, 0x18, 0x83, 0x00,
    # +0x38: bne $v1, $r0, normal_space (+18)  # under soft → no wrap
    0x12, 0x00, 0x60, 0x14,
    # +0x3C: nop
    0x00, 0x00, 0x00, 0x00,
    # +0x40: beq $r0, $r0, do_wrap (+4)     # over soft → wrap at space
    0x04, 0x00, 0x00, 0x10,
    # +0x44: nop
    0x00, 0x00, 0x00, 0x00,

    # --- check_hard: non-space hard limit (100%) ---
    # +0x48: slt $v1, $a0, $at              # line_width < hard limit?
    0x2A, 0x18, 0x81, 0x00,
    # +0x4C: bne $v1, $r0, goto_render (+11) # under → render normally
    0x0B, 0x00, 0x60, 0x14,
    # +0x50: nop
    0x00, 0x00, 0x00, 0x00,

    # --- do_wrap (shared by soft and hard wrap) ---
    # +0x54: addiu $s1, $r0, 0              # reset char counter
    0x00, 0x00, 0x11, 0x24,
    # +0x58: addu $s2, $fp, $r0             # reset cursor X
    0x21, 0x90, 0xC0, 0x03,
    # +0x5C: andi $a0, $s6, 0xFF            # height
    0xFF, 0x00, 0xC4, 0x32,
    # +0x60: andi $v1, $s7, 0xFF            # spacing
    0xFF, 0x00, 0xE3, 0x32,
    # +0x64: addu $a0, $a0, $v1             # height + spacing
    0x21, 0x20, 0x83, 0x00,
    # +0x68: addu $s5, $s5, $a0             # Y += height + spacing
    0x21, 0xA8, 0xA4, 0x02,
    # +0x6C: bne $v0, $r0, goto_render (+3) # not space → render on new line
    0x03, 0x00, 0x40, 0x14,
    # +0x70: nop
    0x00, 0x00, 0x00, 0x00,
    # +0x74: j 0x088CDA18                   # space: skip to byte index inc
    0x86, 0x36, 0x23, 0x0A,
    # +0x78: nop
    0x00, 0x00, 0x00, 0x00,

    # --- goto_render ---
    # +0x7C: j 0x088CD6E0                   # non-space rendering path
    0xB8, 0x35, 0x23, 0x0A,
    # +0x80: nop
    0x00, 0x00, 0x00, 0x00,

    # --- normal_space ---
    # +0x84: j 0x088CD684                   # original space handler
    0xA1, 0x35, 0x23, 0x0A,
    # +0x88: nop
    0x00, 0x00, 0x00, 0x00,

    # --- width_ok (0xFF / no-wrap mode) ---
    # +0x8C: bne $v0, $r0, goto_render (-5) # not space → render
    0xFB, 0xFF, 0x40, 0x14,
    # +0x90: nop
    0x00, 0x00, 0x00, 0x00,
    # +0x94: j 0x088CD684                   # space → normal handler
    0xA1, 0x35, 0x23, 0x0A,
    # +0x98: nop
    0x00, 0x00, 0x00, 0x00,
])

assert len(P3_CODE) == 156, f"Expected 156 bytes, got {len(P3_CODE)}"

def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    eboot_off, boot_off = va_to_offsets(P3_VA)
    for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
        data[off:off+len(P3_CODE)] = P3_CODE
        print(f"  {name} at 0x{off:X}: {len(P3_CODE)} bytes")

    with open(ISO, "wb") as f:
        f.write(data)
    print("Done! Routine 5 v3: dual-threshold (39 instructions, 156 bytes)")

if __name__ == "__main__":
    main()
