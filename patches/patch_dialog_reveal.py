#!/usr/bin/env python3
"""
Hook 15: ASCII-aware byte advance for the dialog reveal counter (FUN_0888761c).

The dialog state machine in FUN_0888761c has three identical while loops that
count characters by advancing 2 bytes at a time (assuming SJIS). With ASCII
single-byte text, this miscounts characters, causing the reveal animation to
think there are fewer characters and declare the animation "complete" early.

Hook 15 replaces the `addiu $s2, $s2, 2` at the end of each while loop with
`jal hook15`, which checks the current byte at text_buffer + $s2:
  - If ASCII (< 0x80): advance $s2 by 1
  - If SJIS (>= 0x80): advance $s2 by 2

Three patch points (all `addiu $s2, $s2, 2` → `jal HOOK15_VA`):
  - VA 0x08888FCC (loop 1, line 29373)
  - VA 0x088897C8 (loop 2, line 29511)
  - VA 0x08889F24 (loop 3, line 29662)

The delay slot of each jal is `lui $v1, 0x08D1` (already the next instruction),
which is harmless — the hook doesn't use $v1.

Register usage in hook:
  $at — temporary (caller-saved, safe to clobber)
  $s2 — iVar10 (byte index into dialog text buffer at 0x08D0A33C)
  $ra — set by jal, used by jr $ra to return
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
S2 = 18
RA = 31

# Instruction helpers
def nop():         return to_le(0)
def jal(va):       return to_le(j_type(3, va))
def jr(rs):        return to_le(r_type(rs, 0, 0, 0, 0x08))
def beq(rs, rt, offset): return to_le(i_type(4, rs, rt, offset))
def addiu(rt, rs, imm):  return to_le(i_type(9, rs, rt, imm))
def slti(rt, rs, imm):   return to_le(i_type(0xA, rs, rt, imm))
def lui(rt, imm):        return to_le(i_type(0xF, 0, rt, imm))
def lbu(rt, offset, base): return to_le(i_type(0x24, base, rt, offset))
def addu(rd, rs, rt):    return to_le(r_type(rs, rt, rd, 0, 0x21))

# --- Code cave address ---
# After Hook 14 (ends at 0x08A98864)
HOOK15_VA = 0x08A98864

# Dialog text buffer address
TEXT_BUF = 0x08D0A33C
TEXT_HI = (TEXT_BUF >> 16) & 0xFFFF           # 0x08D1
TEXT_LO = TEXT_BUF & 0xFFFF                    # 0xA33C (sign-extended: -23748)

# --- Hook 15: ASCII-aware byte advance for reveal counter ---
HOOK15_CODE = b''.join([
    # +0x00: lui $at, TEXT_HI              — upper 16 bits of text buffer
    lui(AT, TEXT_HI),
    # +0x04: addiu $at, $at, TEXT_LO       — $at = 0x08D0A33C
    addiu(AT, AT, TEXT_LO),
    # +0x08: addu $at, $at, $s2            — $at = &text[iVar10]
    addu(AT, AT, S2),
    # +0x0C: lbu $at, 0($at)              — load current byte
    lbu(AT, 0, AT),
    # +0x10: slti $at, $at, 0x80          — $at = 1 if ASCII, 0 if SJIS
    slti(AT, AT, 0x80),
    # +0x14: beq $at, $r0, +3             — if SJIS (>= 0x80), branch to .sjis
    beq(AT, R0, 3),
    # +0x18: nop
    nop(),
    # +0x1C: jr $ra                        — ASCII: return
    jr(RA),
    # +0x20: addiu $s2, $s2, 1            — delay slot: advance 1 byte
    addiu(S2, S2, 1),
    # .sjis:
    # +0x24: jr $ra                        — SJIS: return
    jr(RA),
    # +0x28: addiu $s2, $s2, 2            — delay slot: advance 2 bytes
    addiu(S2, S2, 2),
])
assert len(HOOK15_CODE) == 44, f"Hook 15: expected 44 bytes, got {len(HOOK15_CODE)}"

# --- Three patch points ---
# All replace `addiu $s2, $s2, 2` with `jal HOOK15_VA`
PATCH_VAS = [
    0x08888FCC,  # Loop 1 (first dialog state case)
    0x088897C8,  # Loop 2 (second dialog state case)
    0x08889F24,  # Loop 3 (third dialog state case)
]
OLD_INSN = addiu(S2, S2, 2)  # addiu $s2, $s2, 2
NEW_INSN = jal(HOOK15_VA)     # jal hook15


def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    # Write hook code to code cave
    eboot_off, boot_off = va_to_offsets(HOOK15_VA)
    for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
        data[off:off+len(HOOK15_CODE)] = HOOK15_CODE
        print(f"  {name} at 0x{off:X}: Hook 15 (reveal byte advance) ({len(HOOK15_CODE)} bytes)")

    # Apply three redirect patches
    print()
    for i, va in enumerate(PATCH_VAS, 1):
        eboot_off, boot_off = va_to_offsets(va)
        for name, off in [("EBOOT", eboot_off), ("BOOT", boot_off)]:
            actual = data[off:off+4]
            if actual != OLD_INSN:
                actual_hex = ' '.join(f'{b:02X}' for b in actual)
                expected_hex = ' '.join(f'{b:02X}' for b in OLD_INSN)
                print(f"  WARNING: {name} at 0x{off:X}: expected {expected_hex}, got {actual_hex}")
            data[off:off+4] = NEW_INSN
            print(f"  {name} at 0x{off:X}: Patch J{i}: reveal loop {i} → Hook 15")

    with open(ISO, "wb") as f:
        f.write(data)

    print(f"\nDone! Dialog reveal fix: 1 hook, 3 patch points ({len(HOOK15_CODE)} bytes in code cave)")
    print(f"  Hook 15: {len(HOOK15_CODE)} bytes at VA 0x{HOOK15_VA:08X}")
    for i, va in enumerate(PATCH_VAS, 1):
        print(f"  Patch J{i}: VA 0x{va:08X}")


if __name__ == "__main__":
    main()
