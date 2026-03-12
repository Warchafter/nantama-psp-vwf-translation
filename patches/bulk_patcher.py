#!/usr/bin/env python3
"""
Bulk Translation Patcher for Nanatama: Chronicle of Dungeon Maker

Converts existing SJIS fullwidth English translations to ASCII single-byte,
doubling the available text capacity in every translated string.

Modes:
  convert  - Convert existing SJIS fullwidth translations to ASCII in the ISO
  apply    - Apply new translations from a simple text file
  scan     - Scan and report all translatable strings at known offsets

The patcher reads JPlays786's translation files to find which strings have been
translated, then converts fullwidth SJIS (2 bytes/char) to ASCII (1 byte/char).

Patches both EBOOT.BIN and BOOT.BIN copies in the ISO.
"""

import sys
import os
import re
import glob

ISO = "../isos/Nanatama_VWF_v2.iso"
EBOOT_BASE = 0x10000       # EBOOT.BIN starts here in the ISO
BOOT_BASE  = 0x6D60000     # BOOT.BIN starts here in the ISO
BOOT_DELTA = BOOT_BASE - EBOOT_BASE  # 0x6D50000

# EBOOT data section range (approximate, for safety)
# Only convert strings in this ISO offset range to avoid corrupting code
EBOOT_DATA_START = 0x10000    # ISO offset
EBOOT_DATA_END   = 0x500000   # ISO offset

# Minimum EBOOT file offset for safe conversion (skip code section)
# String data lives in the .rodata/.data sections at higher offsets
MIN_EBOOT_OFFSET = 0x00270000  # Below this is mostly code

# EBOOT file offset ranges to SKIP (structured SJIS data, not free text)
SKIP_RANGES = [
    (0x2E7D64, 0x2E7E0E),  # Name entry grid (VA 0x08AEBD10, 170 bytes of 2-byte SJIS char codes)
]

# ── SJIS → ASCII conversion tables ──────────────────────────────────────────

# SJIS 2-byte sequences that map to ASCII single bytes
SJIS_TO_ASCII = {}

# Fullwidth A-Z: SJIS 82 60-82 79 → ASCII A-Z
for i in range(26):
    SJIS_TO_ASCII[(0x82, 0x60 + i)] = ord('A') + i

# Fullwidth a-z: SJIS 82 81-82 9A → ASCII a-z
for i in range(26):
    SJIS_TO_ASCII[(0x82, 0x81 + i)] = ord('a') + i

# Fullwidth 0-9: SJIS 82 4F-82 58 → ASCII 0-9
for i in range(10):
    SJIS_TO_ASCII[(0x82, 0x4F + i)] = ord('0') + i

# Fullwidth punctuation and symbols
SJIS_TO_ASCII[(0x81, 0x40)] = 0x20  # Fullwidth space → space
SJIS_TO_ASCII[(0x81, 0x42)] = 0x2E  # 。→ .
SJIS_TO_ASCII[(0x81, 0x43)] = 0x2C  # ，→ ,
SJIS_TO_ASCII[(0x81, 0x44)] = 0x2E  # ．→ .
SJIS_TO_ASCII[(0x81, 0x46)] = 0x3A  # ：→ :
SJIS_TO_ASCII[(0x81, 0x48)] = 0x3F  # ？→ ?
SJIS_TO_ASCII[(0x81, 0x49)] = 0x21  # ！→ !
SJIS_TO_ASCII[(0x81, 0x5E)] = 0x2F  # ／→ /
SJIS_TO_ASCII[(0x81, 0x69)] = 0x28  # （→ (
SJIS_TO_ASCII[(0x81, 0x6A)] = 0x29  # ）→ )
SJIS_TO_ASCII[(0x81, 0x7B)] = 0x2B  # ＋→ +
SJIS_TO_ASCII[(0x81, 0x7C)] = 0x2D  # －→ -
SJIS_TO_ASCII[(0x81, 0x81)] = 0x3D  # ＝→ =
SJIS_TO_ASCII[(0x81, 0x95)] = 0x26  # ＆→ &
SJIS_TO_ASCII[(0x81, 0x60)] = 0x7E  # ～→ ~
SJIS_TO_ASCII[(0x81, 0x93)] = 0x25  # ％→ %
SJIS_TO_ASCII[(0x81, 0x41)] = 0x2C  # 、→ , (Japanese comma → ASCII comma)

# Game variable tokens — these MUST stay as SJIS sequences.
# The game engine recognizes these specific byte patterns for variable substitution.
GAME_TOKENS = [
    bytes([0x81, 0x97, 0x82, 0x6F, 0x82, 0x6B, 0x82, 0x78, 0x82, 0x64, 0x82, 0x71]),  # ＠ＰＬＹＥＲ
    bytes([0x81, 0x97, 0x82, 0x6C, 0x82, 0x6E, 0x82, 0x6D]),                            # ＠ＭＯＮ
    bytes([0x81, 0x97, 0x82, 0x66, 0x82, 0x68, 0x82, 0x6B]),                            # ＠ＧＩＬ
    bytes([0x81, 0x97, 0x82, 0x6F, 0x82, 0x60, 0x82, 0x72, 0x82, 0x72]),                # ＠ＰＡＳＳ
]


def is_english_string(data, start, end):
    """Check if a null-terminated string is predominantly English (worth converting)."""
    english_bytes = 0
    total_chars = 0
    i = start
    while i < end:
        b = data[i]
        if b == 0:
            break
        if b >= 0x80 and i + 1 < end:
            pair = (b, data[i + 1])
            if pair in SJIS_TO_ASCII:
                english_bytes += 2
            total_chars += 1
            i += 2
        else:
            # Already ASCII
            if 0x20 <= b < 0x7F:
                english_bytes += 1
            total_chars += 1
            i += 1
    return english_bytes > 0 and total_chars > 0


def convert_string_to_ascii(data, start):
    """Convert a null-terminated SJIS string at `start` to mixed ASCII/SJIS.

    Returns (new_bytes, old_len, new_len, text_before, text_after) or None if no conversion needed.
    """
    # Find string boundaries
    end = start
    while end < len(data) and data[end] != 0:
        end += 1
    if end == start:
        return None

    old_bytes = bytes(data[start:end])
    old_len = end - start

    # Skip strings that are too long (likely binary data, not text)
    if old_len > 512:
        return None

    # Pre-scan: count convertible vs non-convertible SJIS pairs
    convertible_pairs = 0
    non_convertible_pairs = 0
    ascii_chars = 0
    control_chars = 0
    i = 0
    while i < old_len:
        b = old_bytes[i]
        if b >= 0x80 and i + 1 < old_len:
            if (b, old_bytes[i + 1]) in SJIS_TO_ASCII:
                convertible_pairs += 1
            else:
                non_convertible_pairs += 1
            i += 2
        elif 0x20 <= b < 0x7F or b == 0x0A:
            ascii_chars += 1
            i += 1
        else:
            control_chars += 1
            i += 1

    # Skip if mostly binary/control data
    total_meaningful = convertible_pairs + non_convertible_pairs + ascii_chars
    if total_meaningful == 0 or control_chars > total_meaningful:
        return None

    # Skip if no convertible pairs
    if convertible_pairs == 0:
        return None

    # Skip if the string is mostly non-convertible SJIS (Japanese text with
    # a few stray convertible chars like numbers or spaces)
    if non_convertible_pairs > convertible_pairs * 3:
        return None

    # Convert: walk through SJIS pairs, convert known ones to ASCII
    # But preserve game variable tokens (＠ＰＬＹＥＲ etc.) as-is
    new_bytes = bytearray()
    text_before = []
    text_after = []
    converted_any = False

    i = 0
    while i < old_len:
        # Check for game token match at current position
        token_matched = False
        for token in GAME_TOKENS:
            if old_bytes[i:i + len(token)] == token:
                new_bytes.extend(token)
                # Display token name
                token_name = {12: '@PLAYER', 8: '@MON', 10: '@PASS'}.get(
                    len(token), f'@GIL' if len(token) == 8 else '@?')
                if token == GAME_TOKENS[0]:
                    token_name = '@PLAYER'
                elif token == GAME_TOKENS[1]:
                    token_name = '@MON'
                elif token == GAME_TOKENS[2]:
                    token_name = '@GIL'
                elif token == GAME_TOKENS[3]:
                    token_name = '@PASS'
                text_before.append(token_name)
                text_after.append(token_name)
                i += len(token)
                token_matched = True
                break

        if token_matched:
            continue

        b = old_bytes[i]
        if b >= 0x80 and i + 1 < old_len:
            pair = (b, old_bytes[i + 1])
            # Decode for display
            if pair in SJIS_TO_ASCII:
                ascii_byte = SJIS_TO_ASCII[pair]
                new_bytes.append(ascii_byte)
                text_before.append(chr(ascii_byte) if ascii_byte >= 0x20 else '?')
                text_after.append(chr(ascii_byte))
                converted_any = True
            else:
                # Keep as SJIS
                new_bytes.append(b)
                new_bytes.append(old_bytes[i + 1])
                text_before.append(f'[{b:02X}{old_bytes[i+1]:02X}]')
                text_after.append(f'[{b:02X}{old_bytes[i+1]:02X}]')
            i += 2
        elif b == 0x0A:
            # Newline separator — keep as-is
            new_bytes.append(b)
            text_before.append('\\n')
            text_after.append('\\n')
            i += 1
        else:
            # Already single-byte (ASCII or control)
            new_bytes.append(b)
            ch = chr(b) if 0x20 <= b < 0x7F else f'[{b:02X}]'
            text_before.append(ch)
            text_after.append(ch)
            i += 1

    if not converted_any:
        return None

    new_len = len(new_bytes)
    saved = old_len - new_len

    return (bytes(new_bytes), old_len, new_len, ''.join(text_before), ''.join(text_after), saved)


def find_string_at_offset(data, approx_offset):
    """Find the null-terminated string containing or nearest to approx_offset.

    Returns (string_start, string_end) or None.
    """
    iso_offset = approx_offset + EBOOT_BASE

    if iso_offset < 0 or iso_offset >= len(data):
        return None

    # If we're sitting on a null, scan forward to find the next string
    if data[iso_offset] == 0:
        while iso_offset < len(data) and data[iso_offset] == 0:
            iso_offset += 1
        if iso_offset >= len(data):
            return None

    # Scan backward to find string start (first null before current position)
    string_start = iso_offset
    while string_start > 0 and data[string_start - 1] != 0:
        string_start -= 1

    # Scan forward to find string end
    string_end = iso_offset
    while string_end < len(data) and data[string_end] != 0:
        string_end += 1

    return (string_start, string_end)


def find_strings_in_range(data, eboot_start, eboot_end):
    """Find ALL null-terminated strings within an EBOOT offset range.

    Returns list of (iso_start, iso_end) tuples.
    """
    iso_start = eboot_start + EBOOT_BASE
    iso_end = eboot_end + EBOOT_BASE

    if iso_start < 0 or iso_start >= len(data):
        return []

    strings = []
    pos = iso_start
    while pos < iso_end and pos < len(data):
        # Skip nulls
        while pos < iso_end and pos < len(data) and data[pos] == 0:
            pos += 1
        if pos >= iso_end or pos >= len(data):
            break

        # Found string start
        str_start = pos
        while pos < len(data) and data[pos] != 0:
            pos += 1
        str_end = pos

        if str_end > str_start:
            strings.append((str_start, str_end))

    return strings


# ── Translation file parser ─────────────────────────────────────────────────

def parse_hex_offsets(docs_dir):
    """Parse all translation files and extract hex offset ranges.

    Returns list of (eboot_start, eboot_end) tuples.
    """
    offsets = []
    hex_pattern = re.compile(
        r'^Hex lines:\s*([0-9A-Fa-f]{6,8})\s*(?:-\s*([0-9A-Fa-f]{6,8}))?\s*\.?\s*$'
    )

    txt_files = glob.glob(os.path.join(docs_dir, '*.txt'))
    for filepath in sorted(txt_files):
        basename = os.path.basename(filepath)
        # Skip non-translation files
        if basename in ('Text Table.txt', 'Glossary.txt', 'Translation Tests.txt'):
            continue

        with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                m = hex_pattern.match(line.strip())
                if m:
                    start = int(m.group(1), 16)
                    end = int(m.group(2), 16) if m.group(2) else start + 0x10
                    offsets.append((start, end, basename))

    return offsets


# ── Mode: Convert existing translations ─────────────────────────────────────

def cmd_convert(iso_path, docs_dir, dry_run=False):
    """Convert existing SJIS fullwidth translations to ASCII."""
    print(f"Reading ISO: {iso_path}")
    with open(iso_path, 'rb') as f:
        data = bytearray(f.read())

    print(f"Parsing translation files from: {docs_dir}")
    offsets = parse_hex_offsets(docs_dir)
    print(f"Found {len(offsets)} hex offset entries\n")

    # Resolve all offsets to actual string positions using range scanning
    # Safety: cap range size to avoid typos in translation files creating huge scans
    MAX_RANGE = 0x100  # 256 bytes max between start and end
    resolved = {}  # string_start_iso_offset -> (eboot_off, source)
    for eboot_start, eboot_end, source in offsets:
        range_size = eboot_end - eboot_start
        if range_size > MAX_RANGE or range_size < 0:
            # Typo in translation file — treat as single offset
            eboot_end = eboot_start + 0x20

        # Scan all strings within the hex range
        strings = find_strings_in_range(data, eboot_start, eboot_end)
        for str_start, str_end in strings:
            if str_start not in resolved:
                resolved[str_start] = (eboot_start, source)

        # Also check the string AT the start offset (may extend before the range)
        result = find_string_at_offset(data, eboot_start)
        if result is not None:
            str_start, str_end = result
            if str_start not in resolved:
                resolved[str_start] = (eboot_start, source)

    unique_strings = sorted(resolved.keys())
    print(f"Unique strings to process: {len(unique_strings)}\n")

    converted = 0
    skipped = 0
    total_bytes_saved = 0

    for str_start in unique_strings:
        eboot_start, source = resolved[str_start]

        # Safety: skip strings outside the data section
        eboot_file_off = str_start - EBOOT_BASE
        if eboot_file_off < MIN_EBOOT_OFFSET:
            skipped += 1
            continue

        # Skip structured SJIS data (name entry grid, etc.)
        skip = False
        for skip_start, skip_end in SKIP_RANGES:
            if skip_start <= eboot_file_off < skip_end:
                skip = True
                break
        if skip:
            skipped += 1
            continue

        conv = convert_string_to_ascii(data, str_start)
        if conv is None:
            skipped += 1
            continue

        new_bytes, old_len, new_len, text_before, text_after, saved = conv

        eboot_off = str_start - EBOOT_BASE
        if not dry_run:
            # Write converted string + null padding to EBOOT location
            data[str_start:str_start + old_len] = new_bytes + b'\x00' * (old_len - new_len)

            # Write same to BOOT location
            boot_start = str_start + BOOT_DELTA
            if boot_start + old_len <= len(data):
                data[boot_start:boot_start + old_len] = new_bytes + b'\x00' * (old_len - new_len)

        converted += 1
        total_bytes_saved += saved
        if saved > 0:
            print(f"  0x{eboot_off:08X} [{source:20s}]: \"{text_before}\"")
            print(f"  {'':10s} -> \"{text_after}\" (saved {saved}B)")

    print(f"\n{'='*60}")
    print(f"Converted: {converted} strings")
    print(f"Skipped:   {skipped} (already ASCII or no data)")
    print(f"Bytes saved: {total_bytes_saved} ({total_bytes_saved/1024:.1f} KB)")

    if not dry_run and converted > 0:
        print(f"\nWriting {iso_path}...")
        with open(iso_path, 'wb') as f:
            f.write(data)
        print("Done!")
    elif dry_run:
        print("\n(Dry run — no changes written)")


# ── Mode: Apply new translations ────────────────────────────────────────────

def parse_new_translations(filepath):
    """Parse a simple translation file.

    Format (one entry per block, separated by blank lines):
        0x0040A750  Hello, adventurer, right?
        0x0040A770  Want to register your license?

    Or with explicit slot size:
        0x0040A750:32  Hello, adventurer, right?
    """
    entries = []
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue

            # Parse: OFFSET[:SLOT_SIZE]  TEXT
            m = re.match(r'(?:0x)?([0-9A-Fa-f]+)(?::(\d+))?\s+(.*)', line)
            if m:
                offset = int(m.group(1), 16)
                slot_size = int(m.group(2)) if m.group(2) else None
                text = m.group(3)
                entries.append((offset, slot_size, text))

    return entries


def encode_ascii_text(text):
    """Encode a translation string as ASCII bytes.

    Handles special tokens:
      @PLAYER  → SJIS ＠ＰＬＹＥＲ encoding
      @MON     → SJIS ＠ＭＯＮ encoding
      @GIL     → SJIS ＠ＧＩＬ encoding
      @PASS    → SJIS ＠ＰＡＳＳ encoding
      %s       → kept as ASCII %s (already works)
      \\n      → 0x0A (newline for multi-line strings)
    """
    # Special token SJIS encodings
    # ＠ = not in standard table, check actual encoding
    # From game data: ＠ is likely SJIS 81 97 based on the fullwidth @ position
    # Actually ＠ in SJIS JIS X 0208 is at row 1, cell 87 → 0x8197
    TOKENS = {
        '@PLAYER': b'\x81\x97\x82\x6f\x82\x6b\x82\x78\x82\x64\x82\x71',  # ＠ＰＬＹＥＲ
        '@MON':    b'\x81\x97\x82\x6c\x82\x6e\x82\x6d',                    # ＠ＭＯＮ
        '@GIL':    b'\x81\x97\x82\x66\x82\x68\x82\x6b',                    # ＠ＧＩＬ
        '@PASS':   b'\x81\x97\x82\x6f\x82\x60\x82\x72\x82\x72',            # ＠ＰＡＳＳ
    }

    result = bytearray()
    i = 0
    text_upper = text.upper()

    while i < len(text):
        # Check for special tokens
        matched_token = False
        for token, sjis_bytes in TOKENS.items():
            if text_upper[i:i+len(token)] == token:
                result.extend(sjis_bytes)
                i += len(token)
                matched_token = True
                break

        if matched_token:
            continue

        ch = text[i]
        if ch == '\\' and i + 1 < len(text) and text[i + 1] == 'n':
            result.append(0x0A)
            i += 2
        elif 0x20 <= ord(ch) < 0x7F:
            result.append(ord(ch))
            i += 1
        else:
            # Non-ASCII character — try to encode as SJIS
            try:
                sjis = ch.encode('shift_jis')
                result.extend(sjis)
            except UnicodeEncodeError:
                print(f"  WARNING: Cannot encode '{ch}' (U+{ord(ch):04X}), skipping")
            i += 1

    return bytes(result)


def cmd_apply(iso_path, translation_file):
    """Apply new translations from a file."""
    print(f"Reading ISO: {iso_path}")
    with open(iso_path, 'rb') as f:
        data = bytearray(f.read())

    entries = parse_new_translations(translation_file)
    print(f"Loaded {len(entries)} translation entries from {translation_file}\n")

    applied = 0
    for eboot_offset, slot_size, text in entries:
        iso_offset = eboot_offset + EBOOT_BASE
        encoded = encode_ascii_text(text)

        # Determine slot size
        if slot_size is None:
            # Find the original string's null terminator to determine slot
            end = iso_offset
            while end < len(data) and data[end] != 0:
                end += 1
            # Include any trailing nulls that are part of the slot padding
            while end < len(data) and data[end] == 0 and (end - iso_offset) < 128:
                end += 1
                # Stop at next non-null (start of next string)
                if end < len(data) and data[end] != 0:
                    break
            slot_size = end - iso_offset

        if len(encoded) >= slot_size:
            print(f"  WARNING: 0x{eboot_offset:08X}: text too long ({len(encoded)}B > {slot_size}B slot)")
            print(f"           \"{text}\"")
            continue

        # Null-terminate and pad
        padded = encoded + b'\x00' * (slot_size - len(encoded))

        # Write to EBOOT
        data[iso_offset:iso_offset + slot_size] = padded
        # Write to BOOT
        boot_offset = iso_offset + BOOT_DELTA
        if boot_offset + slot_size <= len(data):
            data[boot_offset:boot_offset + slot_size] = padded

        print(f"  0x{eboot_offset:08X}: \"{text}\" ({len(encoded)}B / {slot_size}B slot)")
        applied += 1

    print(f"\n{'='*60}")
    print(f"Applied: {applied} / {len(entries)} entries")

    if applied > 0:
        print(f"\nWriting {iso_path}...")
        with open(iso_path, 'wb') as f:
            f.write(data)
        print("Done!")


# ── Mode: Scan strings ──────────────────────────────────────────────────────

def cmd_scan(iso_path, docs_dir):
    """Scan and report all translatable strings at known offsets."""
    with open(iso_path, 'rb') as f:
        data = bytearray(f.read())

    offsets = parse_hex_offsets(docs_dir)
    print(f"Scanning {len(offsets)} entries...\n")

    already_ascii = 0
    sjis_fullwidth = 0
    japanese = 0
    empty = 0

    for eboot_start, eboot_end, source in offsets:
        result = find_string_at_offset(data, eboot_start)
        if result is None:
            empty += 1
            continue

        str_start, str_end = result
        str_data = data[str_start:str_end]

        # Classify: count ASCII vs SJIS fullwidth English vs other SJIS
        ascii_count = sum(1 for b in str_data if 0x20 <= b < 0x7F)
        sjis_english = 0
        other_sjis = 0
        i = 0
        while i < len(str_data):
            b = str_data[i]
            if b >= 0x80 and i + 1 < len(str_data):
                if (b, str_data[i + 1]) in SJIS_TO_ASCII:
                    sjis_english += 1
                else:
                    other_sjis += 1
                i += 2
            else:
                i += 1

        eboot_off = str_start - EBOOT_BASE
        if sjis_english > 0 and other_sjis == 0:
            sjis_fullwidth += 1
        elif sjis_english == 0 and ascii_count > 0:
            already_ascii += 1
        elif other_sjis > 0:
            japanese += 1
        else:
            empty += 1

    print(f"Results:")
    print(f"  SJIS fullwidth English (convertible): {sjis_fullwidth}")
    print(f"  Already ASCII:                        {already_ascii}")
    print(f"  Contains Japanese/special SJIS:        {japanese}")
    print(f"  Empty/not found:                      {empty}")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print("Nanatama Bulk Translation Patcher")
        print()
        print("Usage:")
        print("  python3 bulk_patcher.py convert [--dry-run] [iso_path] [docs_dir]")
        print("    Convert existing SJIS fullwidth translations to ASCII")
        print()
        print("  python3 bulk_patcher.py apply <translation_file> [iso_path]")
        print("    Apply new translations from a text file")
        print()
        print("  python3 bulk_patcher.py scan [iso_path] [docs_dir]")
        print("    Scan and report string types at known offsets")
        print()
        print("Defaults:")
        print(f"  ISO: {ISO}")
        print(f"  Docs: translation efforts/Nanatama - Day 165 Demo/Docs/")
        sys.exit(1)

    mode = sys.argv[1].lower()
    default_docs = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "translation efforts", "Nanatama - Day 165 Demo", "Docs"
    )

    if mode == 'convert':
        dry_run = '--dry-run' in sys.argv
        args = [a for a in sys.argv[2:] if a != '--dry-run']
        iso_path = args[0] if len(args) > 0 else ISO
        docs_dir = args[1] if len(args) > 1 else default_docs
        cmd_convert(iso_path, docs_dir, dry_run)

    elif mode == 'apply':
        if len(sys.argv) < 3:
            print("Error: translation file required")
            print("Usage: python3 bulk_patcher.py apply <translation_file> [iso_path]")
            sys.exit(1)
        translation_file = sys.argv[2]
        iso_path = sys.argv[3] if len(sys.argv) > 3 else ISO
        cmd_apply(iso_path, translation_file)

    elif mode == 'scan':
        args = sys.argv[2:]
        iso_path = args[0] if len(args) > 0 else ISO
        docs_dir = args[1] if len(args) > 1 else default_docs
        cmd_scan(iso_path, docs_dir)

    else:
        print(f"Unknown mode: {mode}")
        print("Valid modes: convert, apply, scan")
        sys.exit(1)


if __name__ == '__main__':
    main()
