# Nanatama VWF Patch v2 — Update for JPlays786

Previous version: VWF_PATCH_SUMMARY.md (12 hooks, March 10)
This version: v2 (15 hooks + tools, March 11)

---

## Changelog Since v1

### Bug Fixes
- **Fixed: Hardcoded Linux paths in vwf_patch_v2.py** — This was causing your
  `FileNotFoundError: '/home/ksolis/Personal/psp project\\font_atlas_english.png'`
  error. The script now auto-detects its own directory and searches for fonts
  across platforms (bundled file > Linux system fonts > Windows fonts).
- **Fixed: Period/comma overlap** — Narrow punctuation (`.` `,` `:` `!`) was
  being shifted too far left by the left-align system. Reduced their margins
  to prevent overlapping the previous character.
- **Fixed: Wide spaces** — Spaces were still using the original 16px fixed width
  even with VWF active. Now 8px, matching proportional text.

### New Hooks (13-15)
| Hook | What It Does |
|------|-------------|
| **13** | ASCII byte advance for dialog renderer (1 byte for ASCII, 2 for SJIS) |
| **14** | ASCII glyph lookup for dialog renderer (single-byte character support) |
| **15** | Dialog reveal animation fix — text reveal no longer cuts off early with ASCII |

Without hooks 13-14, ASCII characters in NPC dialog boxes would display as
garbage. Without hook 15, the letter-by-letter reveal animation would finish
too early (it counted bytes, not characters, so ASCII text looked "shorter").

### New Tools
| Tool | Purpose |
|------|---------|
| `bulk_patcher.py` | Converts existing SJIS fullwidth translations to ASCII automatically. Reads your translation .txt files, finds the hex offsets, and converts all strings in bulk. |
| `text_validator.py` | Measures translated strings' pixel widths using VWF values. Flags strings that would overflow their display area. |

---

## What's Now Included (15 hooks total)

| Script | Hooks | Purpose |
|--------|-------|---------|
| `vwf_patch_v2.py` | 1-4 | Core VWF + missing lowercase fallback |
| `patch_wordwrap_v2.py` | 5 | Pixel-width word wrap + 8px space width |
| `patch_ascii.py` | 6-8 | ASCII support (main renderer) |
| `patch_dialog_vwf.py` | 9-10 | Dialog box VWF |
| `patch_left_align.py` | 11-12 | Left-align rendering + punctuation fix |
| `patch_dialog_ascii.py` | 13-14 | ASCII support (dialog renderer) |
| `patch_dialog_reveal.py` | 15 | Dialog reveal animation fix |
| `patch_vwf_widths.py` | -- | Proportional width table |
| `patch_menu_strings.py` | -- | Menu label expansion (71 strings) |

### Utility Scripts (not patches, just tools)

| Script | Purpose |
|--------|---------|
| `apply_patches.py` | Runs all patch scripts in correct order on any ISO |
| `bulk_patcher.py` | Bulk SJIS-to-ASCII converter for translation strings |
| `text_validator.py` | Text width measurement and overflow detection |

---

## How to Apply (updated)

### Requirements
- Python 3.6+
- Pillow (`pip install Pillow`) — needed only for `vwf_patch_v2.py` (font atlas)
- A copy of the Nanatama ISO (ULJM05434)

### Quick Method (recommended)

```
# Step 1: Apply base VWF (hooks 1-4, font atlas)
python3 vwf_patch_v2.py

# Step 2: Apply all remaining hooks (5-15) + width table + menu strings
python3 apply_patches.py Nanatama_VWF_v2.iso
```

### Manual Method (if you want to run scripts individually)

```
python3 vwf_patch_v2.py
python3 patch_wordwrap_v2.py
python3 patch_ascii.py
python3 patch_dialog_vwf.py
python3 patch_left_align.py
python3 patch_dialog_ascii.py
python3 patch_dialog_reveal.py
python3 patch_vwf_widths.py
python3 patch_menu_strings.py
```

All scripts patch both EBOOT.BIN and BOOT.BIN within the ISO automatically.

---

## Using the New Tools

### Bulk Patcher (bulk_patcher.py)

Converts your existing SJIS fullwidth translations to ASCII single-byte.
Place your translation Docs folder in the expected location, or pass the path:

```
# Convert all existing translations to ASCII
python3 bulk_patcher.py convert

# Preview without making changes
python3 bulk_patcher.py convert --dry-run

# Apply new translations from a simple text file
python3 bulk_patcher.py apply translations.txt
```

Translation file format for `apply` mode:
```
0x0040A750  Hello, adventurer, right?
0x0040A780  Want to register your permit?
0x0040A790  Now, please add your name to this list.
```

### Text Validator (text_validator.py)

Measures text against VWF pixel widths to check if translations fit:

```
# Check a single string
python3 text_validator.py measure "AT THE BLACKSMITH, BUY WEAPONS."

# Validate all translated strings in the ISO
python3 text_validator.py check

# Generate CSV report (opens in Excel/Sheets)
python3 text_validator.py report

# Print character width reference table
python3 text_validator.py widths
```

The `measure` command shows exactly how many pixels wide your text is and
whether it fits in each context (dialog box, popup, intro scroll, menu label).

---

## Text Width Quick Reference

Average character width is ~13px. Space is 8px.

**Approximate limits per context:**

| Context | Max pixels | Approx chars | Notes |
|---------|-----------|-------------|-------|
| Dialog box | ~380px | ~30 | NPC conversations, 3 lines max |
| Popup description | ~200px | ~15 per line | Item/monster info, 2 text slots |
| Intro scroll | ~432px | ~35 | Opening text crawl |
| Menu label | ~96px | ~7 | Top bar, shop labels |
| Rulebook | ~400px | ~32 | In-game manual pages |

Narrow characters (I, i, l, !, ., ,) = 7px.
Wide characters (W, M, w, ?) = 15-17px.
Use `text_validator.py widths` for the full table.

---

## Answers to Your v1 Questions (and follow-ups)

Thanks for the detailed answers! Here's what we've done with them:

### 1. Hex offsets = EBOOT.BIN file offsets
Got it. The bulk_patcher.py now handles these correctly — it adds 0x10000
to convert your EBOOT file offsets to ISO offsets, and patches BOOT.BIN
automatically too.

### 2. Script-based patching
Done! `bulk_patcher.py apply` reads a simple text file of translations and
patches them in. No more manual hex editing needed for new translations.

### 3. BOOT.BIN patching
All scripts now patch both copies automatically. You don't need to think
about BOOT.BIN at all.

### 4. Item name expansion
Noted for later — the menu strings patch already handles shop labels.
Item names in data tables are a separate task we can tackle once the core
translation is further along.

### 5. Bulk conversion
Done! `bulk_patcher.py convert` processes all your translation .txt files
and converts SJIS fullwidth to ASCII in one pass. ~5500 strings found.

### 7. Abbreviation style — Dungeon Maker 2 reference
You mentioned wanting it to match Dungeon Maker 1 & 2's style. Could you
send a few more screenshots of DM2's menus? Specifically:
- The in-dungeon command menu
- The shop menus (buy/sell screens)
- The item/equipment screens

That would help us match the label style exactly.

---

## New Questions

### 8. Popup box text overflow
The item description popups (blacksmith info, monster descriptions, etc.)
have fixed-size boxes that can't grow dynamically — the box sizes are set
by the game's scripting system, not the text content. English descriptions
that are longer than the original Japanese will overflow the box border.

**The practical fix is keeping descriptions short.** Each popup description
slot fits roughly 15-18 characters per line, with 2 description lines available.

The `text_validator.py check` command flags all strings that currently overflow.
Would it help to have a formatted list of "these specific strings need to be
shortened" that you could work through?

### 9. Translation data format going forward
Now that we have `bulk_patcher.py apply`, would you prefer to:
**(a)** Keep editing hex in CrystalTile2 and we periodically run `bulk_patcher.py convert`
**(b)** Switch to editing a plain text file and running `bulk_patcher.py apply`
**(c)** Some mix — hex editing for quick fixes, text file for new translations

Option (b) would be the fastest workflow, but it's your call.

### 10. MAG menu label concern
You mentioned putting "MAG" where the original was 2 characters wide, and
being worried about "putting letters into the void space." With ASCII, "MAG"
is only 3 bytes (vs 4 bytes for 2 SJIS chars), so it actually fits fine with
1 byte to spare. The VWF handles the display width automatically. No memory
issues from this.

However, if any other labels seem visually wrong or overflow their boxes,
let us know which ones and we can measure the exact pixel budget.

### 11. Testing priorities
We've verified the core patches work, but a few areas still need testing
with the full translation data applied:
- Dialog reveal animation (Hook 15) — does text appear letter-by-letter correctly?
- Long NPC conversations — do multi-page dialogs work normally?
- Shop item descriptions — which specific items overflow their boxes?

If you could play through a few shop visits and NPC conversations and note
any visual glitches, that would help us target fixes.

---

## Known Limitations

- **Popup boxes are fixed-size.** Item/monster descriptions must be kept short
  enough to fit. Use `text_validator.py` to check.
- **8 lowercase letters (b,j,l,q,s,w,y,z) render as uppercase.** These use
  uppercase fallback glyphs because PPSSPP texture replacement doesn't work
  for this game. All other lowercase letters have proper atlas glyphs.
- **Font is the original Japanese atlas.** Characters look like the original
  game font, not a custom English font. VWF adjusts spacing only.

---

## Ideas for Next Steps

1. **Overflow report** — Generate a specific list of strings that need shortening
2. **Item name expansion** — DGR->Dagger, SHT.SWD->Short Sword, etc.
3. **Dungeon Maker 2 menu matching** — Match label style to DM2 (need screenshots)
4. **Full lowercase** — If we find a way to modify the font atlas in the game binary
   directly (not via texture replacement), all 26 lowercase could have proper glyphs

---

*Built by ksolis with Claude Code, March 2026*
*v2 — 15 hooks, 3 utility tools, cross-platform support*
