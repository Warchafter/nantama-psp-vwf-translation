# PSP Variable Width Font — Translation Project

## Goal

Implement a variable width font (VWF) system for a Japanese-only PSP game to enable an English fan translation. The original game uses a fixed-width font renderer; the task is to reverse engineer the rendering routine and patch it to support per-glyph widths.

## Previous Experience

- Have done this before on Windows using PPSSPP and Ghidra.
- Reimplementing the workflow on Ubuntu Linux.

---

## Linux Environment Setup

### Emulator — PPSSPP

Used for live debugging: memory viewer, breakpoints, disassembler.

```bash
# Option A: PPA
sudo add-apt-repository ppa:ppsspp/stable
sudo apt update
sudo apt install ppsspp

# Option B: Flatpak / AppImage from https://ppsspp.org
```

Key debug features: `Debug > GE Debugger`, `Debug > Disassembly`, memory breakpoints.

### Reverse Engineering — Ghidra

Primary tool for static analysis of the PSP binary (MIPS Allegrex, 32-bit, little endian).

```bash
# Requires JDK 17+
sudo apt install openjdk-21-jdk

# Download from https://github.com/NationalSecurityAgency/ghidra/releases
# Extract, then:
./ghidraRun
```

- When loading a decrypted EBOOT.BIN: select **MIPS > default > 32 > little endian**.
- Look into the **ghidra-allegrex** plugin (GitHub) for PSP-specific instruction support (VFPU, etc.).

### Hex Editor

```bash
# Bless (lightweight, GTK-based)
sudo apt install bless

# ImHex (more advanced, pattern language support)
# Available via Flatpak or https://github.com/WerWolv/ImHex
```

### Graphics / Font Editing

```bash
sudo apt install gimp
```

- GIMP or Aseprite for editing glyph atlas textures.
- **GimConv** (Sony SDK tool) for GIM texture format — runs under Wine.
- **GIM2PNG** as a native alternative for basic GIM conversion.

### ISO / UMD Manipulation

```bash
sudo apt install xdelta3
```

- **UMDGen** — runs under Wine, for repacking PSP ISOs.
- `mkisofs` for native ISO creation if UMDGen doesn't cooperate.
- `xdelta3` for creating/applying binary patches for distribution.

### Wine (for Windows-only tools)

```bash
sudo apt install wine
```

Needed for: GimConv, UMDGen, CrystalTile2.

### Other Useful Tools

| Tool | Purpose | Platform |
|------|---------|----------|
| Atlas | Script extraction/insertion for PSP games | Python (native) |
| CrystalTile2 | Tile/font editor | Wine |
| all2Tim / Tim2 tools | TIM2 texture conversion | Wine / native varies |
| Table file editor | Byte-to-character mapping (.tbl files) | Any text editor |

---

## VWF Implementation — General Approach

### 1. Locate the Font Rendering Function

- In PPSSPP, set breakpoints on texture upload / draw calls while the game is rendering text.
- Trace back through the call stack to find the function responsible for positioning each glyph.
- Look for a pattern like: `glyph_x = char_index * FIXED_WIDTH` — this is the fixed-width rendering you need to patch.

### 2. Build a Width Table

- Create a byte array where each entry corresponds to a glyph index and holds that glyph's pixel width.
- Find free space in the binary (padding, unused data sections) to inject this table.

### 3. Patch the Renderer

- Replace the fixed-width multiplication with a lookup into your width table.
- Typical MIPS patch: change a `sll` + `addu` (multiply by constant + add) into a `lbu` (load byte unsigned) from your width table base address, indexed by the character code.
- The cursor X position advances by the looked-up width instead of the fixed constant.

### 4. Rebuild the Font Atlas

- Design new glyphs (Latin characters) at varying widths in your image editor.
- Export in the game's native texture format (GIM, TIM2, or raw).
- Replace the original font texture in the ISO.

### 5. Script Extraction & Reinsertion

- Dump game scripts using Atlas or custom Python scripts.
- Translate text.
- Reinsert with pointer table adjustments (VWF usually changes string lengths).

### 6. Test & Iterate

- Load patched ISO in PPSSPP.
- Check for rendering bugs: overlapping glyphs, clipped text, broken line breaks.
- Word wrapping may need a separate patch if the game calculates line breaks using the old fixed width.

---

## Known Quirks & Gotchas

- **Every game is different.** The font rendering function, texture format, and script encoding vary per title. There's no universal approach — expect significant reverse engineering per game.
- **VFPU instructions** — Allegrex (PSP CPU) has vector floating-point instructions that Ghidra may not fully decode without the allegrex plugin.
- **Encrypted EBOOTs** — You need a decrypted EBOOT.BIN to analyze. Use `PSP Decrypter` or dump from a real PSP/PPSSPP.
- **Pointer tables** — Changing string lengths usually means updating pointer tables. Missing pointers = corrupted text or crashes.
- **Line break logic** — The game may calculate line breaks at a higher level using assumed fixed-width. VWF often requires patching the word-wrap routine too.
- **Compressed assets** — Some games compress script or texture data. You'll need to identify and handle the compression (common: LZ77, LZSS, zlib).
- **Text encoding** — Japanese PSP games commonly use Shift-JIS. Your translation will need a custom encoding table or a switch to a subset that fits your Latin glyphs.
- **Testing on real hardware** — PPSSPP is forgiving; real PSP hardware may expose timing or memory issues the emulator hides.

---

## Community Resources

- **romhacking.net** — Forums, documents, utilities, and game-specific hacking notes.
- **GBATemp forums** — Active PSP hacking community.
- **Game-specific Discord servers** — Often the best source for title-specific knowledge.
- **PPSSPP GitHub** — For emulator-specific debugging questions.

---

## Claude's Limitations on This Topic

Claude (AI assistant) can help with:
- Environment setup and tooling
- Ghidra basics, MIPS disassembly reading, cross-references
- General reverse engineering concepts and binary patching logic
- Python scripting for extraction/insertion tools

Claude is less reliable for:
- Game-specific rendering function identification (requires hands-on debugging)
- VFPU instruction interpretation
- Custom/compressed texture format edge cases
- Niche tooling troubleshooting (CrystalTile2, Atlas config, etc.)

Lean on the romhacking community for game-specific guidance.
