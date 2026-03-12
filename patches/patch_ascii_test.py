#!/usr/bin/env python3
"""
Inject a test ASCII string into the opening story text to verify ASCII support.

Replaces the first line of the intro scroll:
  Original (SJIS): "ＦＡＲＡＷＡＹ，　ＴＨＥ　ＴＯＷＮ　ＯＦ　ＫＲＥＴＥ。"
  Test (ASCII):     "FARAWAY, THE TOWN OF KRETE."

The SJIS line is 36 bytes (18 fullwidth chars × 2 bytes).
The ASCII line is 27 bytes. We pad with SJIS spaces (0x8140) to fill.

Run with --revert to restore the original SJIS text.
"""

import sys

ISO = "../isos/Nanatama_VWF_v2.iso"
EBOOT_BASE = 0x10000
BOOT_BASE  = 0x6D60000
# ELF offset to opening story text
TEXT_ELF_OFF = 0x276F38

# Original SJIS bytes for the first line (before the 0x0A newline)
ORIGINAL_SJIS = bytes([
    0x82, 0x65, 0x82, 0x60, 0x82, 0x71, 0x82, 0x60,  # ＦＡＲＡ
    0x82, 0x76, 0x82, 0x60, 0x82, 0x78, 0x81, 0x43,  # ＷＡＹ，
    0x81, 0x40, 0x82, 0x73, 0x82, 0x67, 0x82, 0x64,  # 　ＴＨＥ
    0x81, 0x40, 0x82, 0x73, 0x82, 0x6E, 0x82, 0x76,  # 　ＴＯＷ
    0x82, 0x6D, 0x81, 0x40, 0x82, 0x6E, 0x82, 0x65,  # Ｎ　ＯＦ
    0x81, 0x40, 0x82, 0x6A, 0x82, 0x71, 0x82, 0x64,  # 　ＫＲＥ
    0x82, 0x73, 0x82, 0x64, 0x81, 0x42,              # ＴＥ。
])

# ASCII test replacement
ASCII_TEXT = b"FARAWAY, THE TOWN OF KRETE."

# Pad ASCII to same length as SJIS original with SJIS spaces (0x8140)
def pad_to_length(ascii_bytes, target_len):
    result = bytearray(ascii_bytes)
    while len(result) < target_len:
        result.extend(b'\x81\x40')  # SJIS space padding
    return bytes(result[:target_len])

TEST_BYTES = pad_to_length(ASCII_TEXT, len(ORIGINAL_SJIS))


def main():
    revert = '--revert' in sys.argv

    print(f"Reading {ISO}...")
    with open(ISO, "rb") as f:
        data = bytearray(f.read())

    if revert:
        new_bytes = ORIGINAL_SJIS
        label = "Reverting to original SJIS"
    else:
        new_bytes = TEST_BYTES
        label = f"Injecting ASCII test: {ASCII_TEXT.decode()!r}"

    print(label)
    print(f"  Original ({len(ORIGINAL_SJIS)} bytes): {ORIGINAL_SJIS.hex()}")
    print(f"  New      ({len(new_bytes)} bytes): {new_bytes.hex()}")

    for name, base in [("EBOOT", EBOOT_BASE), ("BOOT", BOOT_BASE)]:
        off = base + TEXT_ELF_OFF
        actual = data[off:off+len(ORIGINAL_SJIS)]

        if revert:
            # When reverting, the current data should be the test bytes
            pass
        else:
            # When injecting, verify we're replacing the expected SJIS
            if actual != ORIGINAL_SJIS and actual != TEST_BYTES:
                print(f"  WARNING: {name} at 0x{off:X} unexpected: {actual.hex()}")

        data[off:off+len(new_bytes)] = new_bytes
        print(f"  {name} at 0x{off:X}: patched ({len(new_bytes)} bytes)")

    with open(ISO, "wb") as f:
        f.write(data)
    print("Done!")


if __name__ == "__main__":
    main()
