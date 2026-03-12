#!/usr/bin/env python3
"""
Hook 5: Space-based pixel-width word wrap for English VWF text.

Three patches:
1. Disable character-count wrap (always skip) at VA 0x088CD520
2. Hook space detection branch at VA 0x088CD67C -> jump to Routine 5
3. Routine 5 at VA 0x08A97F94 (code cave) - wrap at spaces when line exceeds max pixel width

Register map in FUN_088cd3b4:
  $s1 = char counter, $s2 = cursor X, $s4 = param_4 (char width in low byte)
  $s5 = Y position, $s6 = char height, $s7 = line spacing, $fp = initial X
  0x30($sp) = max_chars
"""

import shutil
import sys

ISO = "../isos/Nanatama_VWF_v2.iso"

# VA-to-ELF offset: ELF_off = VA - 0x08803FAC
# EBOOT in ISO at offset 0x10000, BOOT at offset 0x6D60000
BASE = 0x08803FAC
EBOOT_BASE = 0x10000
BOOT_BASE  = 0x6D60000

def va_to_offsets(va):
    elf_off = va - BASE
    return (EBOOT_BASE + elf_off, BOOT_BASE + elf_off)

# --- Patch 1: Disable character-count wrap ---
# VA 0x088CD520: beq $v0,$v1,+0x2E -> beq $r0,$r0,+0x2E (always skip)
# Original: 0x1043002E -> 0x1000002E (change rs/rt from $v0/$v1 to $r0/$r0)
P1_VA = 0x088CD520
P1_OLD = bytes([0x2E, 0x00, 0x43, 0x10])  # beq $v0, $v1, +0x2E
P1_NEW = bytes([0x2E, 0x00, 0x00, 0x10])  # beq $r0, $r0, +0x2E

# --- Patch 2: Hook 5 jump ---
# VA 0x088CD67C: bne $v0,$r0,+0x18 -> j 0x08A97F94
# Original: 0x14400018 -> 0x0A2A5FE5
P2_VA = 0x088CD67C
P2_OLD = bytes([0x18, 0x00, 0x40, 0x14])  # bne $v0, $r0, +0x18
P2_NEW = bytes([0xE5, 0x5F, 0x2A, 0x0A])  # j 0x08A97F94

# --- Patch 3: Routine 5 code at VA 0x08A97F94 ---
P3_VA = 0x08A97F94
P3_CODE = bytes([
    # bne $v0, $r0, not_space (+22)  -- if not space, skip to original non-space path
    0x16, 0x00, 0x40, 0x14,
    # nop
    0x00, 0x00, 0x00, 0x00,
    # lw $v1, 0x30($sp)              -- load max_chars
    0x30, 0x00, 0xA3, 0x8F,
    # addiu $at, $r0, 0xFF
    0xFF, 0x00, 0x01, 0x24,
    # beq $v1, $at, no_wrap (+16)    -- if max==0xFF, wrapping disabled
    0x10, 0x00, 0x61, 0x10,
    # nop
    0x00, 0x00, 0x00, 0x00,
    # andi $at, $s4, 0xFF            -- $at = char_width
    0xFF, 0x00, 0x81, 0x32,
    # multu $v1, $at                 -- max_chars * char_width
    0x19, 0x00, 0x61, 0x00,
    # mflo $at                       -- $at = max_pixel_width
    0x12, 0x08, 0x00, 0x00,
    # subu $v0, $s2, $fp             -- $v0 = line_width (cursor - initial)
    0x23, 0x10, 0x5E, 0x02,
    # slt $v0, $v0, $at              -- $v0 = (line_width < max) ? 1 : 0
    0x2A, 0x10, 0x41, 0x00,
    # bne $v0, $r0, no_wrap (+9)     -- if under limit, don't wrap
    0x09, 0x00, 0x40, 0x14,
    # nop
    0x00, 0x00, 0x00, 0x00,
    # --- WRAP ---
    # addiu $s1, $r0, 0              -- reset char counter
    0x00, 0x00, 0x11, 0x24,
    # addu $s2, $fp, $r0             -- reset cursor X to initial
    0x21, 0x90, 0xC0, 0x03,
    # andi $v0, $s6, 0xFF            -- height & 0xFF
    0xFF, 0x00, 0xC2, 0x32,
    # andi $v1, $s7, 0xFF            -- spacing & 0xFF
    0xFF, 0x00, 0xE3, 0x32,
    # addu $v0, $v0, $v1             -- height + spacing
    0x21, 0x10, 0x43, 0x00,
    # addu $s5, $s5, $v0             -- Y += height + spacing
    0x21, 0xA8, 0xA2, 0x02,
    # j 0x088CDA18                   -- jump to loop bottom (byte index inc, skip char inc)
    0x86, 0x36, 0x23, 0x0A,
    # nop
    0x00, 0x00, 0x00, 0x00,
    # --- no_wrap: continue to original space handling ---
    # j 0x088CD684
    0xA1, 0x35, 0x23, 0x0A,
    # nop
    0x00, 0x00, 0x00, 0x00,
    # --- not_space: continue to original non-space path ---
    # j 0x088CD6E0
    0xB8, 0x35, 0x23, 0x0A,
    # nop
    0x00, 0x00, 0x00, 0x00,
])

assert len(P3_CODE) == 100, f"Routine 5 should be 100 bytes, got {len(P3_CODE)}"

def apply_patch(data, va, old_bytes, new_bytes, label):
    eboot_off, boot_off = va_to_offsets(va)
    for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
        if old_bytes is not None:
            actual = data[off:off+len(old_bytes)]
            if actual != old_bytes:
                print(f"  WARNING: {name} at 0x{off:X} expected {old_bytes.hex()} got {actual.hex()}")
        data[off:off+len(new_bytes)] = new_bytes
        print(f"  {name} patched at ISO 0x{off:X} (VA 0x{va:08X}): {label}")

def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    print(f"ISO size: {len(data)} bytes")

    print("\nPatch 1: Disable character-count wrap")
    apply_patch(data, P1_VA, P1_OLD, P1_NEW, "beq $v0,$v1 -> beq $r0,$r0 (always skip)")

    print("\nPatch 2: Hook 5 jump at space detection")
    apply_patch(data, P2_VA, P2_OLD, P2_NEW, "bne -> j 0x08A97F94")

    print("\nPatch 3: Routine 5 (space-based pixel-width word wrap)")
    apply_patch(data, P3_VA, None, P3_CODE, f"{len(P3_CODE)} bytes of MIPS code")

    print(f"\nWriting {ISO}...")
    with open(ISO, "wb") as f:
        f.write(data)
    print("Done!")

if __name__ == "__main__":
    main()
