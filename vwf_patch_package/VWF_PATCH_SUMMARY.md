# Nanatama VWF Patch — Summary for JPlays786

Hey! I've been working on the variable-width font system you mentioned needing
in your Readme. Here's what's been built, what it means for the translation,
and some questions about how to best integrate it with your existing work.

---

## What's Been Done

12 MIPS assembly hooks injected into the game binary via Python patch scripts.
No external tools needed — just Python 3 and your ISO.

### The Hooks

| Hook | What It Does |
|------|-------------|
| **1-3** | VWF for the main text renderer (intro scroll, labels, menus, popups) |
| **4** | Missing lowercase letters — b, j, l, q, s, w, y, z now display (as uppercase fallback) |
| **5** | Pixel-width word wrap — English words no longer break mid-word |
| **6-8** | **ASCII support** — single-byte characters (1 byte instead of 2 per letter) |
| **9-10** | VWF for the dialog box renderer (NPC conversations) |
| **11-12** | Left-aligned glyph rendering — eliminates gaps between letters |

### Menu String Cleanup

A separate patch expands abbreviated menu labels now that ASCII frees up space:

| Before | After |
|--------|-------|
| BY | BUY |
| SL | SELL |
| BK | BACK |
| BY FD | BUY FOOD |
| SL ARM | SELL ARMOR |
| BY WP | BUY WPN |
| BY M | BUY MAGIC |
| CANCL | CANCEL |
| BUY&EQP | BUY EQUIP |
| BUY&BAG | BUY TO BAG |

71 menu strings patched total (including all BK and CANCL instances across the game).

---

## What This Means for Translation

### The Big Change: 2x Text Capacity

Your Readme says: *"The game currently only supports the standard full-length fonts,
which makes translating all aspects difficult due to the severe limitations it
places on sentences and words."*

This patch directly solves that.

**Before (SJIS fullwidth):** Each English letter = 2 bytes (same as one Japanese character).
16 Japanese characters = 16 English letters max.

**After (ASCII + VWF):** Each English letter = 1 byte.
16 Japanese characters (32 bytes) = up to 32 English letters.

Plus VWF means narrow letters (I, l, i, !, .) take less screen space than wide ones
(W, M), so even more fits visually.

### Real Examples from Elena's Script

**Step 1** — Japanese: 16 chars (32 bytes)
- Old: `ADVENTURER, YES?` (squeezed to 16 chars, meaning lost)
- New: `Hello, adventurer, right?` (25 chars, natural English, 7 bytes spare)

**Step 3** — Japanese: 24 chars (48 bytes)
- Old: `NOW, ADD YOUR NAME HERE.` (24 chars, barely fits)
- New: `Now, please add your name to this list.` (39 chars, room to breathe)

**Step 8** — Japanese: 27+6 chars across 2 lines (66 bytes)
- Old: `ITS GOOD TO HAVE YOU,` / `HERE.` (split awkwardly)
- New: `Its good to have the dungeon maker here.` (one natural sentence)

**Step 6** — Japanese: 14+17+13 chars across 3 lines
- Old: `WOW, I HEARD` / `THE DUNGEON MAKER` / `WAS COMING...`
- New: `Wow, Im so happy. I had heard that the dungeon maker would be coming here...`

### What Changes in the Workflow

**Before:**
1. Count Japanese characters exactly
2. Squeeze English into that exact count
3. Manually encode every letter as SJIS hex (A = `82 60`, B = `82 61`...)
4. Sacrifice grammar, abbreviate everything

**After:**
1. Write natural English (up to ~2x the Japanese character count)
2. Encode as ASCII (A = `41`, B = `42`, space = `20` — much simpler hex)
3. Pad remaining bytes with `00`

Or even better — a script could read translations from a text file and patch
them automatically, eliminating manual hex editing entirely.

### Mixed Encoding Works

You don't have to convert everything at once. ASCII and SJIS can coexist in the
same string. The hooks detect byte values automatically:
- Byte >= 0x80 → SJIS (2-byte character, original behavior)
- Byte < 0x80 → ASCII (1-byte character, new behavior)

So your existing SJIS translations still work perfectly. You can convert strings
to ASCII one at a time, or leave old ones as-is.

---

## Where to Grab Screenshots

These in-game locations clearly demonstrate the improvements:

### Shop Menus (shows expanded labels)
1. **Food shop** (pink-haired girl) — "BUY", "SELL", "BACK" menu
2. **Food shop > Buy** — "BUY FOOD" header, "BACK" button
3. **Weapon shop** (blacksmith) — "BUY WPN", "BUY ARMOR", "SELL ITEM", "BACK"
4. **Weapon shop > Buy weapon > Select item** — "BUY EQUIP" / "BUY TO BAG" / "CANCEL"
5. **Magic shop** (witch) — "BUY MAGIC", "BACK"
6. **Fortune teller** — "FORTUNE", "BACK"

### VWF + Word Wrap (shows proportional spacing)
7. **Game intro scroll** — English text with proportional widths, word wrap working
8. **Any NPC dialog** — Dialog box text with VWF active
9. **Item descriptions** — "DRIED VEGETABLES.", "WHEAT. COMMON INGREDIENT"
10. **Rulebook pages** — Long text passages showing word wrap

### Compare Before/After
- Take a screenshot of any dialog with the old EBOOT.BIN (fixed width)
- Same dialog with the new patched ISO (VWF) — the difference is obvious

---

## Questions for You

1. **Your hex offsets** — Your Translation Attempt.txt uses offsets like `0040A750`.
   Are these offsets into the decrypted EBOOT.BIN file directly? Or into the ISO?
   (This matters for building an automated patching tool.)

2. **Translation file format** — Would you be open to a script that reads your
   "Done (as ...)" entries from the text files and patches them into the ISO
   automatically? That could replace manual hex editing entirely.

3. **BOOT.BIN vs EBOOT.BIN** — The game loads code from two places in the ISO:
   EBOOT.BIN (at ISO offset 0x10000) and BOOT.BIN (at ISO offset 0x6D60000).
   Both need identical patches. Have you been patching both, or just EBOOT?
   (Your Readme mentions only replacing EBOOT.BIN — if BOOT.BIN isn't patched
   too, some code paths may use the unpatched copy.)

4. **Item names** — Items like "DGR", "SHT. SWD", "VEGE", "WT", "HRB" are in
   separate data tables from the menu labels. With ASCII, these could become
   "DAGGER", "SHORT SWD", "VEGETABLE", "WHEAT", "HERB". Want me to locate
   and expand those too?

5. **Conversation scripts** — Your character files (Elena.txt, Sophia.txt, etc.)
   have thousands of entries with hex offsets. A bulk patching tool could
   re-encode all of these as ASCII automatically, letting you rewrite the
   translations with natural English. Would that be useful?

6. **Testing priority** — What areas of the game should I focus on testing?
   Are there known problem spots where text overflows or displays wrong?

7. **Abbreviation style** — For menu labels with limited space (like the top-right
   bar that only fits 2-3 Japanese characters), what abbreviation style do you
   prefer? Current examples: "LAB", "MK", "BLD", "PS", "SMI".

---

## What's Included

The patch package contains these Python scripts:

| Script | Hooks | Purpose |
|--------|-------|---------|
| `vwf_patch_v2.py` | 1-4 | Core VWF + missing lowercase |
| `patch_wordwrap_v2.py` | 5 | Pixel-width word wrap |
| `patch_ascii.py` | 6-8 | ASCII single-byte support |
| `patch_dialog_vwf.py` | 9-10 | Dialog box VWF |
| `patch_left_align.py` | 11-12 | Left-align glyph rendering |
| `patch_vwf_widths.py` | — | Proportional width table |
| `patch_menu_strings.py` | — | Menu label expansion |

### How to Apply (in order)

```
# All scripts expect the ISO in the same directory, named in the ISO variable
# Edit the ISO filename in each script if yours differs

python3 vwf_patch_v2.py
python3 patch_wordwrap_v2.py
python3 patch_ascii.py
python3 patch_dialog_vwf.py
python3 patch_left_align.py
python3 patch_vwf_widths.py
python3 patch_menu_strings.py
```

Each script patches both EBOOT.BIN and BOOT.BIN within the ISO.
Scripts are idempotent — running them again won't break anything.

### Requirements
- Python 3.6+
- A copy of the Nanatama ISO (ULJM05434)
- No other dependencies

---

## Ideas for Next Steps

1. **Automated translation patcher** — A script that reads your translation docs
   and patches strings in bulk, converting SJIS to ASCII automatically.

2. **Item name expansion** — Weapon, armor, food, and material names are still
   abbreviated. With ASCII these can all be expanded.

3. **Image text** — Your Readme mentions needing help with image-based text
   screens. That's a separate challenge (texture editing) but worth exploring.

4. **Full lowercase** — Currently 8 lowercase letters show as uppercase.
   With font atlas editing (if texture replacement can be made to work),
   all 26 could have proper lowercase glyphs.

---

*Built by ksolis with Claude Code, March 2026*
