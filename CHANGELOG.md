# Nanatama VWF Translation — Progress Log

## January–February 2025
- Game ISO dumped, Ghidra 11.3 decompilation of BOOT.BIN (182K lines)
- Identified font atlas format (T4 4bpp, 512x512, 28x28 grid, 18px cells)
- Mapped two text renderers: FUN_088cd3b4 (main) and FUN_08886644 (dialog)
- Located code cave at 0x08A97854 (8320 bytes of free space in ELF)

## March 9, 2026
- **vwf_patch.py** — initial VWF framework, Hooks 1-3 in FUN_088cd3b4
  - Hook 1: save glyph index after lookup
  - Hook 2: VWF fullwidth advance (width table lookup)
  - Hook 3: VWF halfwidth advance
- **vwf_patch_v2.py** — added Hook 4 (missing lowercase SJIS interception)
  - Maps b,j,l,q,s,w,y,z SJIS codes to glyph positions via binary comparison
- Width table (1568 bytes) and font atlas generation with DejaVu Sans Bold
- First working VWF ISO produced

## March 10, 2026
- **Hook 5**: pixel-width word wrap replacing character-count wrapping
  - v1: space-based wrap with max_pixel_width = max_chars * char_width
  - v2: added hard-wrap fallback for non-space characters
- **Hooks 6-8**: single-byte ASCII support for main text renderer
  - Hook 6: byte advance (1 for ASCII, 2 for SJIS)
  - Hook 7: ASCII space (0x20) detection before word wrap
  - Hook 8: ASCII-to-SJIS lookup table redirect (192 bytes, 96 entries)
- **patch_menu_strings.py** — expanded 71 menu labels (e.g. "BY"→"BUY", "SL"→"SELL")
- **patch_vwf_widths.py** — proportional width table with per-glyph measurements
- **Hooks 9-10**: VWF for dialog box renderer (NPC conversations)
- First package (v1) sent to translator
- 13 progress screenshots taken

## March 11, 2026
- **Hooks 11-12**: left-align rendering with margin tables
  - Eliminates visible gaps from centered-in-cell glyphs
  - Left margin table: 1568 bytes, margin = floor((16 - pixel_width) / 2)
- **Hooks 13-14**: ASCII support for dialog renderer
- **Hook 15**: dialog reveal animation fix (ASCII-aware byte counter)
  - Three patch points in FUN_0888761c state machine
- **bulk_patcher.py** — converts SJIS fullwidth to ASCII in ~5500 translation strings
- **text_validator.py** — measures rendered text widths, detects overflow
- **apply_patches.py** — unified patch pipeline (runs hooks 5-16 in order)
- **vwf_patch_package_v2.zip** sent to translator

## March 12, 2026
- **Hook 16**: runtime lowercase glyph injection
  - Renders b,j,l,q,s,w,y,z as T4 pixel data, copies to texture buffer row 27
  - Glyph positions 776-783, Hook 4 updated to use proper lowercase indices
- **Critical bug fixes** in patch_lowercase.py:
  - VA_TO_FILE: 0x80 → 0x54 (was 0x2C bytes off, corrupted Routine 5 word wrap)
  - HOOK_SITE_VA: 0x088CF934 → 0x088CF960 (was a delay slot NOP, not a branch)
  - EPILOGUE_VA: 0x088CF984 → 0x088CF9B0 (was the EN path memcpy, not epilogue)
- **apply_patches.py** bug fixes:
  - Added missing patch_wordwrap.py (v1) to pipeline — Hook 5 jump was never installed
  - Fixed `__name__` from `'__run__'` to `'__main__'` — scripts' main() never ran
- **vwf_patch_v2.py** fix: encrypted EBOOT handling
  - Skips EBOOT with warning if bytes don't match (retail ISOs have encrypted EBOOT)
  - Patches BOOT.BIN which PPSSPP uses; texture replacement made non-fatal
- **patch_lowercase.py**: added external glyph image support
  - Loads from lowercase_glyphs.png (144x18, 8 cells) if present
  - Falls back to PIL rendering if image is missing or empty
- **Project reorganization**: flat directory → structured layout
  - patches/, fonts/, tools/, analysis/, isos/, game_data/, releases/, etc.
  - All patch scripts updated with new ISO paths
- **Git repository initialized**, pushed to GitHub
- **vwf_patch_package_v3.zip** sent to translator
