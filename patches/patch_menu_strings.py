#!/usr/bin/env python3
"""
Patch menu string labels from abbreviated SJIS fullwidth to readable ASCII.

ASCII hooks (6-8) in FUN_088cd3b4 handle single-byte ASCII, so replacing
2-byte SJIS fullwidth characters with 1-byte ASCII fits more text in the
same slot. Each slot is null-padded to its fixed size.

Patches both EBOOT.BIN and BOOT.BIN copies in the ISO.

Run with --revert to restore original SJIS strings (from a fresh ISO copy).
"""

ISO = "../isos/Nanatama_VWF_v2.iso"
BOOT_DELTA = 0x6D60000 - 0x10000  # 0x6D50000

# EBOOT data range for global replacements
EBOOT_START = 0x10000
EBOOT_END   = 0x500000

def ascii_padded(text, slot_size):
    """Encode ASCII string with null padding to fill slot."""
    encoded = text.encode('ascii') + b'\x00'
    assert len(encoded) <= slot_size, f"'{text}' ({len(encoded)}B) exceeds slot ({slot_size}B)"
    return encoded.ljust(slot_size, b'\x00')

# SJIS fullwidth encoding helpers
def sjis_char(ch):
    if ch == ' ':
        return bytes([0x81, 0x40])
    elif 'A' <= ch <= 'Z':
        return bytes([0x82, 0x60 + ord(ch) - ord('A')])
    elif ch == '&':
        return bytes([0x81, 0x95])
    elif ch == '.':
        return bytes([0x81, 0x42])
    raise ValueError(f"Unsupported char: {ch}")

def sjis_string(s):
    return b''.join(sjis_char(c) for c in s)

# --- Fixed-offset patches: (eboot_offset, old_sjis_text, new_ascii_text, slot_size) ---
FIXED_PATCHES = [
    # Food shop menu table at 0x00401D88
    (0x00401D88, "BY",      "BUY",        8),
    (0x00401D90, "BY ACC",  "BUY ACC",   16),
    (0x00401DA0, "BY FD",   "BUY FOOD",  12),
    (0x00401DAC, "SL",      "SELL",       8),
    (0x00401DB4, "SL FD",   "SELL FOOD", 12),
    (0x00401DC0, "SL RTM",  "SELL MATRL",16),
    (0x00401DD0, "SL ARM",  "SELL ARMOR",16),
    (0x00401DE0, "SL BM",   "SELL BOMB", 12),

    # Weapon/armor shop labels
    (0x00401CC4, "SELL BM", "SELL BOMB",  16),
    (0x00401CD4, "BY WP",   "BUY WPN",   12),
    (0x00401CE0, "BY AR",   "BUY ARMOR", 12),
    (0x00401CEC, "SL ITEM", "SELL ITEM",  16),
    (0x00401D2C, "BY M",    "BUY MAGIC", 12),

    # Second copy set (different shop contexts)
    (0x00402050, "BY WP",   "BUY WPN",   12),
    (0x0040205C, "BY AR",   "BUY ARMOR", 12),
    (0x00402068, "BY M",    "BUY MAGIC", 12),
    (0x00402074, "BY ACC",  "BUY ACC",   16),

    # Sub-menu / confirmation strings
    (0x00401E10, "BUY BM ", "BUY BOMB",  16),
    (0x00401E20, "SELL BM", "SELL BOMB",  16),
    (0x00401E40, "SL ITEM", "SELL ITEM",  16),
    (0x00401E64, "SL RT MT","SELL RAW MT",20),
    (0x00401E8C, "SL AR MT","SELL ARMOR", 20),
    (0x00401EA0, "BY FD",   "BUY FOOD",  12),
    (0x00401EAC, "SL FD",   "SELL FOOD", 12),
]

# --- Multi-line string patches (newline-separated menu options) ---
# These use 0x0A as line separator within a single null-terminated string.
MULTILINE_PATCHES = [
    # Buy confirmation: BUY&EQP / BUY&BAG / CANCL
    (0x003E701C, 44,
     "BUY&EQP\nBUY&BAG \nCANCL",
     "BUY EQUIP\nBUY TO BAG\nCANCEL"),
]

# --- Global find-and-replace patterns ---
# These replace ALL occurrences of a SJIS pattern (followed by null) with ASCII.
# Searched within EBOOT range and corresponding BOOT range.
GLOBAL_REPLACEMENTS = [
    # BK → BACK: SJIS "BK" is 4 bytes, ASCII "BACK" is also 4 bytes — exact size match
    (sjis_string("BK"), b'BACK'),
    # CANCL → CANCEL: SJIS 10 bytes → ASCII 6 bytes + 4 null padding
    (sjis_string("CANCL"), b'CANCEL\x00\x00\x00\x00'),
]


def apply_fixed_patches(data):
    """Apply patches at known fixed offsets."""
    count = 0
    for eboot_off, old_text, new_text, slot_size in FIXED_PATCHES:
        old_sjis = sjis_string(old_text)

        # Check if already patched (ASCII) or still original (SJIS)
        actual = data[eboot_off:eboot_off + len(old_sjis)]
        if actual != old_sjis:
            # Maybe already patched from previous run
            ascii_check = data[eboot_off:eboot_off + len(new_text)]
            if ascii_check == new_text.encode('ascii'):
                continue  # Already patched, skip silently
            actual_hex = ' '.join(f'{b:02X}' for b in actual)
            print(f"  WARNING: 0x{eboot_off:08X} mismatch for '{old_text}': {actual_hex}")
            continue

        new_bytes = ascii_padded(new_text, slot_size)
        boot_off = eboot_off + BOOT_DELTA
        for off in [eboot_off, boot_off]:
            data[off:off + slot_size] = new_bytes
        print(f"  0x{eboot_off:08X}: '{old_text}' -> '{new_text}'")
        count += 1
    return count


def apply_multiline_patches(data):
    """Patch multi-line newline-separated menu strings."""
    count = 0
    for eboot_off, slot_size, old_text, new_text in MULTILINE_PATCHES:
        # Build old bytes: SJIS-encode each line, join with \n
        old_lines = old_text.split('\n')
        old_bytes = b'\x0A'.join(sjis_string(line) for line in old_lines)

        actual = data[eboot_off:eboot_off + len(old_bytes)]
        if actual != old_bytes:
            # Check if already patched
            new_bytes_check = new_text.encode('ascii')
            if data[eboot_off:eboot_off + len(new_bytes_check)] == new_bytes_check:
                continue
            actual_hex = ' '.join(f'{b:02X}' for b in actual[:20])
            print(f"  WARNING: multiline at 0x{eboot_off:08X} mismatch: {actual_hex}...")
            continue

        # Build new ASCII bytes with \n separators
        new_bytes = new_text.encode('ascii')
        new_padded = new_bytes + b'\x00' * (slot_size - len(new_bytes))

        boot_off = eboot_off + BOOT_DELTA
        for off in [eboot_off, boot_off]:
            data[off:off + slot_size] = new_padded
        preview = new_text.replace('\n', ' / ')
        print(f"  0x{eboot_off:08X}: multiline -> '{preview}'")
        count += 1
    return count


def apply_global_replacements(data):
    """Find and replace all occurrences of SJIS patterns with ASCII equivalents."""
    total = 0
    for old_pattern, new_pattern in GLOBAL_REPLACEMENTS:
        assert len(new_pattern) == len(old_pattern), \
            f"Global replacement size mismatch: {len(old_pattern)} vs {len(new_pattern)}"

        # Require null byte after pattern to avoid partial matches
        needle = old_pattern + b'\x00'
        replacement = new_pattern + b'\x00'

        count = 0
        # Search EBOOT range
        offset = EBOOT_START
        while offset < EBOOT_END:
            pos = data.find(needle, offset, EBOOT_END)
            if pos == -1:
                break
            data[pos:pos + len(old_pattern)] = new_pattern
            # Also patch BOOT copy
            boot_pos = pos + BOOT_DELTA
            if data[boot_pos:boot_pos + len(needle)] == needle or \
               data[boot_pos:boot_pos + len(old_pattern)] == old_pattern:
                data[boot_pos:boot_pos + len(old_pattern)] = new_pattern
            count += 1
            offset = pos + len(old_pattern)

        old_text = ''.join(chr(b) if 32 <= b < 127 else '?' for b in old_pattern)
        new_text = new_pattern.rstrip(b'\x00').decode('ascii', errors='replace')
        print(f"  Global: '{old_text}' -> '{new_text}': {count} replacements")
        total += count
    return total


def main():
    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    print("\nFixed-offset patches:")
    n1 = apply_fixed_patches(data)

    print("\nMulti-line patches:")
    n2 = apply_multiline_patches(data)

    print("\nGlobal replacements:")
    n3 = apply_global_replacements(data)

    with open(ISO, "wb") as f:
        f.write(data)

    print(f"\nDone! {n1} fixed + {n2} multiline + {n3} global = {n1+n2+n3} total patches.")


if __name__ == "__main__":
    main()
