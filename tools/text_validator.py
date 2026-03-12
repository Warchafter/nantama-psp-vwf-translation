#!/usr/bin/env python3
"""
Text Width Validator for Nanatama VWF Translation

Measures translated strings' pixel widths using VWF advance values and reports
which ones would overflow their available display space.

Modes:
  check     - Validate all translated strings in the ISO against width limits
  measure   - Measure a single text string's pixel width
  report    - Generate a CSV report of all strings with pixel widths

Usage:
  python3 text_validator.py check [iso_path]
  python3 text_validator.py measure "Hello, world!"
  python3 text_validator.py report [iso_path] [output.csv]
"""

import sys
import os
import csv

# ── VWF Width Data ──────────────────────────────────────────────────────────

# Measured pixel widths from font atlas (same as patch_vwf_widths.py)
MEASURED_WIDTHS = {
    # Uppercase A-Z (glyph indices 152-177)
    152: ('A', 14), 153: ('B', 13), 154: ('C', 14), 155: ('D', 13),
    156: ('E', 12), 157: ('F', 12), 158: ('G', 14), 159: ('H', 12),
    160: ('I',  4), 161: ('J', 12), 162: ('K', 12), 163: ('L', 12),
    164: ('M', 14), 165: ('N', 12), 166: ('O', 14), 167: ('P', 13),
    168: ('Q', 14), 169: ('R', 13), 170: ('S', 12), 171: ('T', 14),
    172: ('U', 12), 173: ('V', 14), 174: ('W', 16), 175: ('X', 14),
    176: ('Y', 14), 177: ('Z', 12),
    # Lowercase (available glyphs)
    44: ('a', 11), 45: ('c', 11), 46: ('d', 11), 47: ('e', 11),
    48: ('f',  8), 49: ('g', 12), 50: ('h', 10), 51: ('i',  4),
    52: ('k', 11), 53: ('m', 14), 54: ('n', 10), 55: ('o', 12),
    56: ('p', 11), 57: ('r',  8), 58: ('t',  9), 59: ('u', 10),
    60: ('v', 12), 61: ('x', 12),
    # Digits 0-9 (glyph indices 142-151)
    142: ('0', 12), 143: ('1',  8), 144: ('2', 12), 145: ('3', 12),
    146: ('4', 13), 147: ('5', 12), 148: ('6', 12), 149: ('7', 12),
    150: ('8', 13), 151: ('9', 12),
    # Punctuation
    21: (',',  5), 22: ('.',  4), 24: (':',  4), 25: ('?', 14),
    26: ('!',  4), 30: ('/', 16), 35: ('(',  7), 36: (')',  7),
    42: ('-', 12),
}

# Missing lowercase → uppercase mapping (Hook 4)
LOWERCASE_TO_UPPERCASE = {
    'b': 'B', 'j': 'J', 'l': 'L', 'q': 'Q',
    's': 'S', 'w': 'W', 'y': 'Y', 'z': 'Z',
}

# VWF advance formula: max(pixel_width + 1, 7)
def compute_advance(pixel_width):
    return max(pixel_width + 1, 7)

# Build ASCII char → advance width mapping
CHAR_ADVANCE = {}

# Map measured glyphs by character
_char_to_glyph = {}
for glyph_idx, (char, pixel_w) in MEASURED_WIDTHS.items():
    _char_to_glyph[char] = (glyph_idx, pixel_w)

# Uppercase A-Z
for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
    if c in _char_to_glyph:
        _, pw = _char_to_glyph[c]
        CHAR_ADVANCE[c] = compute_advance(pw)

# Lowercase with atlas glyphs
for c in 'acdefghikmnoprtuvx':
    if c in _char_to_glyph:
        _, pw = _char_to_glyph[c]
        CHAR_ADVANCE[c] = compute_advance(pw)

# Missing lowercase → use uppercase advance
for lower, upper in LOWERCASE_TO_UPPERCASE.items():
    if upper in CHAR_ADVANCE:
        CHAR_ADVANCE[lower] = CHAR_ADVANCE[upper]

# Digits
for c in '0123456789':
    if c in _char_to_glyph:
        _, pw = _char_to_glyph[c]
        CHAR_ADVANCE[c] = compute_advance(pw)

# Punctuation
for glyph_idx, (char, pixel_w) in MEASURED_WIDTHS.items():
    if char not in CHAR_ADVANCE:
        CHAR_ADVANCE[char] = compute_advance(pixel_w)

# Space: hardcoded 8px in Routine 5
CHAR_ADVANCE[' '] = 8

# Default advance for unmeasured characters (original fixed width)
DEFAULT_ADVANCE = 14


# ── Pixel width measurement ────────────────────────────────────────────────

def measure_text_pixels(text):
    """Measure a text string's total pixel width using VWF advances.

    Returns (total_pixels, char_details) where char_details is a list of
    (char, advance) tuples.
    """
    total = 0
    details = []
    for ch in text:
        if ch == '\n' or ch == '\r':
            details.append((ch, 0))
            continue
        adv = CHAR_ADVANCE.get(ch, DEFAULT_ADVANCE)
        total += adv
        details.append((ch, adv))
    return total, details


def measure_lines(text, max_pixel_width):
    """Simulate word wrapping and return list of (line_text, line_pixel_width).

    Uses the same logic as Routine 5: wrap at spaces when line exceeds max width.
    Hard-wrap mid-word if a word is wider than max_pixel_width.
    """
    if max_pixel_width <= 0:
        return [(text, measure_text_pixels(text)[0])]

    lines = []
    words = text.split(' ')
    current_line = ''
    current_width = 0

    for wi, word in enumerate(words):
        word_width, _ = measure_text_pixels(word)

        if current_width == 0:
            # Start of line
            current_line = word
            current_width = word_width
        else:
            # Space + word
            space_adv = CHAR_ADVANCE[' ']
            test_width = current_width + space_adv + word_width
            if test_width <= max_pixel_width:
                current_line += ' ' + word
                current_width = test_width
            else:
                # Wrap: finish current line, start new one
                lines.append((current_line, current_width))
                current_line = word
                current_width = word_width

        # Hard-wrap if single word exceeds max (character-by-character)
        while current_width > max_pixel_width and len(current_line) > 1:
            # Find how many chars fit
            fit_width = 0
            fit_idx = 0
            for i, ch in enumerate(current_line):
                adv = CHAR_ADVANCE.get(ch, DEFAULT_ADVANCE)
                if fit_width + adv > max_pixel_width and i > 0:
                    break
                fit_width += adv
                fit_idx = i + 1
            lines.append((current_line[:fit_idx], fit_width))
            current_line = current_line[fit_idx:]
            current_width, _ = measure_text_pixels(current_line)

    if current_line:
        lines.append((current_line, current_width))

    return lines


# ── Display context definitions ─────────────────────────────────────────────

# Available pixel widths for different text contexts
# These are approximate and based on analysis of the rendering code
CONTEXTS = {
    'dialog': {
        'name': 'Dialog box (NPC conversations)',
        'max_pixels': 380,      # ~24 chars avg
        'max_lines': 3,
        'description': 'FUN_08886644 dialog renderer',
    },
    'popup_desc': {
        'name': 'Popup description line',
        'max_pixels': 200,      # X starts at 0x48, box ~280px wide
        'max_lines': 1,
        'description': 'Item/monster info popup (per text slot)',
    },
    'intro': {
        'name': 'Intro scroll text',
        'max_pixels': 432,      # 27 chars * 16px original width
        'max_lines': 2,
        'description': 'FUN_088cd3b4 with max_chars=27',
    },
    'menu_label': {
        'name': 'Menu label (short)',
        'max_pixels': 96,       # ~6 fullwidth chars
        'max_lines': 1,
        'description': 'Top menu bar, shop labels',
    },
    'rulebook': {
        'name': 'Rulebook page text',
        'max_pixels': 400,
        'max_lines': 10,
        'description': 'In-game rulebook pages',
    },
}


# ── ISO scanning ────────────────────────────────────────────────────────────

ISO = "Nanatama_VWF_v2.iso"
EBOOT_BASE = 0x10000
BOOT_DELTA = 0x6D50000
MIN_EBOOT_OFFSET = 0x00270000

# SJIS→ASCII map (same as bulk_patcher.py)
SJIS_TO_ASCII = {}
for i in range(26):
    SJIS_TO_ASCII[(0x82, 0x60 + i)] = ord('A') + i
for i in range(26):
    SJIS_TO_ASCII[(0x82, 0x81 + i)] = ord('a') + i
for i in range(10):
    SJIS_TO_ASCII[(0x82, 0x4F + i)] = ord('0') + i
SJIS_TO_ASCII[(0x81, 0x40)] = 0x20
SJIS_TO_ASCII[(0x81, 0x42)] = 0x2E
SJIS_TO_ASCII[(0x81, 0x43)] = 0x2C
SJIS_TO_ASCII[(0x81, 0x44)] = 0x2E
SJIS_TO_ASCII[(0x81, 0x46)] = 0x3A
SJIS_TO_ASCII[(0x81, 0x48)] = 0x3F
SJIS_TO_ASCII[(0x81, 0x49)] = 0x21
SJIS_TO_ASCII[(0x81, 0x5E)] = 0x2F
SJIS_TO_ASCII[(0x81, 0x69)] = 0x28
SJIS_TO_ASCII[(0x81, 0x6A)] = 0x29
SJIS_TO_ASCII[(0x81, 0x7B)] = 0x2B
SJIS_TO_ASCII[(0x81, 0x7C)] = 0x2D
SJIS_TO_ASCII[(0x81, 0x81)] = 0x3D
SJIS_TO_ASCII[(0x81, 0x95)] = 0x26
SJIS_TO_ASCII[(0x81, 0x60)] = 0x7E
SJIS_TO_ASCII[(0x81, 0x93)] = 0x25
SJIS_TO_ASCII[(0x81, 0x41)] = 0x2C


def decode_game_string(data, start):
    """Decode a null-terminated game string to displayable text.

    Handles both ASCII and SJIS sequences. Returns (text, byte_length) or None.
    """
    end = start
    while end < len(data) and data[end] != 0:
        end += 1
    if end == start:
        return None

    raw = data[start:end]
    chars = []
    has_english = False
    i = 0
    while i < len(raw):
        b = raw[i]
        if b < 0x80:
            # ASCII
            if 0x20 <= b < 0x7F:
                chars.append(chr(b))
                has_english = True
            elif b == 0x0A:
                chars.append('\n')
            i += 1
        elif i + 1 < len(raw):
            pair = (b, raw[i + 1])
            if pair in SJIS_TO_ASCII:
                chars.append(chr(SJIS_TO_ASCII[pair]))
                has_english = True
            else:
                chars.append(f'[{b:02X}{raw[i+1]:02X}]')
            i += 2
        else:
            i += 1

    if not has_english:
        return None

    return ''.join(chars), end - start


def scan_translated_strings(data, docs_dir):
    """Find all translated strings using translation file offsets.

    Returns list of (eboot_offset, text, byte_len) tuples.
    """
    import re
    import glob

    hex_pattern = re.compile(
        r'^Hex lines:\s*([0-9A-Fa-f]{6,8})\s*(?:-\s*([0-9A-Fa-f]{6,8}))?\s*\.?\s*$'
    )

    all_offsets = set()
    txt_files = glob.glob(os.path.join(docs_dir, '*.txt'))
    for filepath in sorted(txt_files):
        basename = os.path.basename(filepath)
        if basename in ('Text Table.txt', 'Glossary.txt', 'Translation Tests.txt'):
            continue
        with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
            for line in f:
                m = hex_pattern.match(line.strip())
                if m:
                    start = int(m.group(1), 16)
                    all_offsets.add(start)

    results = []
    for eboot_off in sorted(all_offsets):
        if eboot_off < MIN_EBOOT_OFFSET:
            continue
        iso_off = eboot_off + EBOOT_BASE
        if iso_off >= len(data):
            continue

        decoded = decode_game_string(data, iso_off)
        if decoded is None:
            continue

        text, byte_len = decoded
        # Skip strings that are purely SJIS placeholders
        clean = text.replace('[', '').replace(']', '')
        ascii_chars = sum(1 for c in clean if c.isascii() and c.isprintable())
        if ascii_chars < 2:
            continue

        results.append((eboot_off, text, byte_len))

    return results


# ── Commands ────────────────────────────────────────────────────────────────

def cmd_measure(text):
    """Measure a single text string."""
    total, details = measure_text_pixels(text)

    print(f"Text: \"{text}\"")
    print(f"Total width: {total}px")
    print()

    # Show per-character breakdown
    print("Character breakdown:")
    for ch, adv in details:
        if ch == ' ':
            print(f"  [space]  {adv:2d}px")
        elif ch == '\n':
            print(f"  [newline]")
        else:
            print(f"  '{ch}'      {adv:2d}px")

    print()
    print("Context fit analysis:")
    for ctx_id, ctx in CONTEXTS.items():
        lines = measure_lines(text, ctx['max_pixels'])
        num_lines = len(lines)
        fits = num_lines <= ctx['max_lines']
        status = "OK" if fits else "OVERFLOW"
        print(f"  {ctx['name']:35s}: {num_lines} line(s) [{status}]")
        if not fits:
            print(f"    Max: {ctx['max_lines']} lines at {ctx['max_pixels']}px")
        for i, (line_text, line_width) in enumerate(lines):
            pct = line_width / ctx['max_pixels'] * 100
            bar = '#' * min(int(pct / 5), 20)
            print(f"    L{i+1}: {line_width:3d}px/{ctx['max_pixels']}px ({pct:5.1f}%) {bar} \"{line_text}\"")


def cmd_check(iso_path, docs_dir):
    """Validate all translated strings against width limits."""
    print(f"Reading {iso_path}...")
    with open(iso_path, 'rb') as f:
        data = bytearray(f.read())

    print(f"Scanning translation offsets from {docs_dir}...")
    strings = scan_translated_strings(data, docs_dir)
    print(f"Found {len(strings)} translated strings\n")

    # Compute width stats
    widths = []
    overflow_count = 0
    warning_count = 0

    # Default context: popup_desc is the tightest constraint
    default_max = CONTEXTS['popup_desc']['max_pixels']

    print(f"{'Offset':>12s}  {'Pixels':>6s}  {'Chars':>5s}  {'Avg':>4s}  Text")
    print(f"{'─'*12}  {'─'*6}  {'─'*5}  {'─'*4}  {'─'*50}")

    for eboot_off, text, byte_len in strings:
        # Skip strings with SJIS markers (not fully converted)
        clean_text = ''
        for ch in text:
            if ch not in '[]' and not (len(ch) == 1 and ord(ch) > 127):
                clean_text += ch

        # Measure per-line (split on newlines if any)
        text_lines = text.split('\n') if '\n' in text else [text]

        for line in text_lines:
            # Remove SJIS markers for measurement
            measurable = ''
            i = 0
            while i < len(line):
                if line[i] == '[':
                    # Skip [XXYY] SJIS markers — count as DEFAULT_ADVANCE
                    end = line.find(']', i)
                    if end != -1:
                        measurable += '\x00'  # placeholder for SJIS char
                        i = end + 1
                    else:
                        i += 1
                else:
                    measurable += line[i]
                    i += 1

            total_px, _ = measure_text_pixels(measurable)
            num_chars = len(measurable)
            avg = total_px / num_chars if num_chars > 0 else 0

            # Flag issues
            flag = ''
            if total_px > 400:
                flag = ' << OVERFLOW'
                overflow_count += 1
            elif total_px > 300:
                flag = ' << WARNING'
                warning_count += 1

            widths.append(total_px)

            # Truncate display text
            display = line[:60] + ('...' if len(line) > 60 else '')
            print(f"  0x{eboot_off:08X}  {total_px:5d}  {num_chars:5d}  {avg:4.1f}  {display}{flag}")

    print(f"\n{'='*70}")
    print(f"Total strings:  {len(strings)}")
    print(f"Overflow (>400px): {overflow_count}")
    print(f"Warning (>300px):  {warning_count}")
    if widths:
        print(f"Width range: {min(widths)}-{max(widths)}px")
        print(f"Average width: {sum(widths)/len(widths):.0f}px")

    print(f"\n--- VWF Character Width Reference ---")
    print(f"{'Char':>6s} {'Advance':>7s}   {'Char':>6s} {'Advance':>7s}   {'Char':>6s} {'Advance':>7s}")
    chars_sorted = sorted(CHAR_ADVANCE.items(), key=lambda x: x[0])
    cols = 3
    rows = (len(chars_sorted) + cols - 1) // cols
    for r in range(rows):
        parts = []
        for c in range(cols):
            idx = r + c * rows
            if idx < len(chars_sorted):
                ch, adv = chars_sorted[idx]
                display_ch = 'SPC' if ch == ' ' else ch
                parts.append(f"  {display_ch:>5s} {adv:5d}px")
            else:
                parts.append('')
        print(''.join(parts))


def cmd_report(iso_path, docs_dir, output_file):
    """Generate CSV report of all strings with pixel widths."""
    print(f"Reading {iso_path}...")
    with open(iso_path, 'rb') as f:
        data = bytearray(f.read())

    print(f"Scanning...")
    strings = scan_translated_strings(data, docs_dir)

    with open(output_file, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow([
            'EBOOT Offset', 'Text', 'Byte Length', 'Pixel Width',
            'Char Count', 'Avg Char Width',
            'Lines@200px', 'Lines@380px', 'Lines@432px',
            'Status'
        ])

        for eboot_off, text, byte_len in strings:
            total_px, _ = measure_text_pixels(text)
            num_chars = len(text)
            avg = total_px / num_chars if num_chars > 0 else 0

            lines_popup = len(measure_lines(text, 200))
            lines_dialog = len(measure_lines(text, 380))
            lines_intro = len(measure_lines(text, 432))

            status = 'OK'
            if total_px > 400:
                status = 'OVERFLOW'
            elif total_px > 300:
                status = 'WARNING'

            writer.writerow([
                f'0x{eboot_off:08X}', text, byte_len, total_px,
                num_chars, f'{avg:.1f}',
                lines_popup, lines_dialog, lines_intro,
                status
            ])

    print(f"Report written to {output_file} ({len(strings)} entries)")


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        print("Nanatama Text Width Validator")
        print()
        print("Usage:")
        print('  python3 text_validator.py measure "YOUR TEXT HERE"')
        print("    Measure a single string's pixel width and context fit")
        print()
        print("  python3 text_validator.py check [iso_path]")
        print("    Validate all translated strings against width limits")
        print()
        print("  python3 text_validator.py report [iso_path] [output.csv]")
        print("    Generate CSV report of all strings with pixel widths")
        print()
        print("  python3 text_validator.py widths")
        print("    Print the VWF character width reference table")
        print()
        print(f"Defaults: ISO={ISO}")
        sys.exit(1)

    mode = sys.argv[1].lower()
    default_docs = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "translation efforts", "Nanatama - Day 165 Demo", "Docs"
    )

    if mode == 'measure':
        if len(sys.argv) < 3:
            print("Usage: python3 text_validator.py measure \"YOUR TEXT HERE\"")
            sys.exit(1)
        text = ' '.join(sys.argv[2:])
        cmd_measure(text)

    elif mode == 'check':
        iso_path = sys.argv[2] if len(sys.argv) > 2 else ISO
        cmd_check(iso_path, default_docs)

    elif mode == 'report':
        iso_path = sys.argv[2] if len(sys.argv) > 2 else ISO
        output = sys.argv[3] if len(sys.argv) > 3 else 'text_widths_report.csv'
        cmd_report(iso_path, default_docs, output)

    elif mode == 'widths':
        print("VWF Character Width Reference")
        print("(advance = pixels cursor moves per character)")
        print()
        groups = [
            ("Uppercase", 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'),
            ("Lowercase (atlas)", 'acdefghikmnoprtuvx'),
            ("Lowercase (→uppercase)", 'bjlqswyz'),
            ("Digits", '0123456789'),
            ("Punctuation", ' ,.!?:/-()'),
        ]
        for group_name, chars in groups:
            print(f"  {group_name}:")
            for ch in chars:
                adv = CHAR_ADVANCE.get(ch, DEFAULT_ADVANCE)
                display = 'SPACE' if ch == ' ' else ch
                print(f"    {display:>5s} = {adv:2d}px")
            print()

    else:
        print(f"Unknown mode: {mode}")
        print("Valid modes: measure, check, report, widths")
        sys.exit(1)


if __name__ == '__main__':
    main()
