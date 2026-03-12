# `BOOT.BIN` Reverse-Engineering Findings

## Purpose

This document is a deliberately exhaustive record of what has been identified so far from the current workspace, centered on the decompiled `BOOT.BIN` binary. The goal is to preserve both conclusions and the raw evidence that led to them, so later passes can refine names and behavior without losing already surfaced artifacts.

This is not a final clean design document. It is a working reverse-engineering dossier.

## Evidence Base

The findings below are based on the following project-local artifacts:

- `BOOT.BIN.c`
- `export/BOOT.BIN.c`
- `export/BOOT.BIN_test.c`

Additional context:

- The workspace also contains a full `ghidra_11.3_PUBLIC` tree. That appears to be tooling/vendor material, not part of the game binary itself.
- There was no existing project-specific Markdown notes file in the workspace to extend.
- The currently available prior chat transcript did not contain earlier technical findings to merge; it only reflected the start of this documentation request.

## Scope And Limits

These findings are derived from decompiled C output and symbolized string labels, not from a clean symbol map or source code.

That means:

- Many functions remain named as `FUN_<address>`.
- Many globals remain named as `DAT_<address>` or `_DAT_<address>`.
- Some string labels are truncated by Ghidra export naming.
- Wrapper calls around PSP SDK functions are present, but the wrappers themselves are still unnamed.
- Some interpretations below are high-confidence, while others are best-effort evidence-backed inferences.

Where a statement is interpretive rather than certain, it is described as likely, apparent, observed, or inferred.

## High-Confidence Identification

### Platform

The binary is clearly a PSP executable:

- The decompilation starts with MIPS/PSP ELF header definitions.
- `Elf_SectionHeaderType_MIPS` includes PSP-specific values such as `SHT_MIPS_PSPREL`.
- `Elf_ProgramHeaderType_MIPS` includes PSP-specific values such as `PT_MIPS_PSPREL1` and `PT_MIPS_PSPREL2`.
- The binary references many PSP kernel, utility, networking, media, and display APIs through wrapper functions and diagnostic strings.

### Title Identification

The game is very likely:

`Nanatama: Chronicle of Dungeon Maker`

Evidence:

- The string `NANATAMA/ chronicles of dungeon` appears in the decompiled data labels.
- The save-data/game ID `ULJM05434` is embedded in the binary.
- External lookup for `ULJM-05434` matches `Nanatama: Chronicle of Dungeon Maker`, a PSP title.

This is the strongest current identification and should be treated as the working title unless contradicted by later evidence.

## Decompilation Characteristics

The current main artifact, `BOOT.BIN.c`, is a very large decompilation export:

- The file has 182,202 lines.
- It contains auto-generated type definitions for ELF structures.
- It contains many `WARNING` comments from Ghidra, especially:

  - overlapping globals
  - unreachable code removal

- It uses address-based function names and data names instead of recovered symbols.

The most useful recovered semantic information currently comes from:

- string symbol names such as `s_disc0__PSP_GAME_USRDIR_data_dat_...`
- pointer-to-string labels such as `PTR_s_NANATAMA___chronicles_of_dungeon_...`
- debug/error strings embedded in the binary
- thread names
- callback names
- save-data identifiers
- UI labels and gameplay text

## Project Artifact Inventory

### `BOOT.BIN.c`

Primary decompilation target and current best source of truth.

### `export/BOOT.BIN.c`

Appears to be another exported copy of the same binary decompilation.

### `export/BOOT.BIN_test.c`

Appears to be a variant export of the same binary. The inspected portion begins with the same ELF scaffolding and similar decompiled content. It has not yet been exhaustively diffed against `BOOT.BIN.c`, so any divergences remain undocumented.

## Boot And Process Model

### Process Entry

The exported `entry` function is present as:

- `processEntry entry(void)`

Observed startup behavior:

- Calls a wrapper likely configuring process or module state.
- Creates a thread named `user_main`.
- Starts that thread immediately.
- Uses stack/priority values from data symbols rather than hardcoded literals for all parameters.

This strongly suggests the executable uses a standard PSP thread-based startup model where the true game logic runs in a created main thread rather than directly inside the entry stub.

### Lifecycle / Exit / Device Callbacks

Observed callback names and behaviors:

- `exit callback`
- `ms callback`
- `pwr callback`

Observed callback logging strings:

- `<< (in) [ms]`
- `out >> [ms]`
- `standingby...`
- `resume comp.`
- `resuming...`
- `suspending...`

Interpretation:

- The game installs an exit callback.
- It installs a Memory Stick insertion/removal callback.
- It installs a power-management callback for suspend/resume/standby transitions.

Behavior seen in code:

- On certain suspend/standby cases the code disables or shuts down an active subsystem before returning.
- The callback handlers update shared state fields passed by pointer.

### Threads Created Explicitly

Recovered thread names:

- `user_main`
- `file io thread`
- `ATRAC3 play thread`

Observed behavior:

- `file io thread` is created with priority `0x15` and stack size `0x800`.
- `ATRAC3 play thread` is created with priority `0x10` and stack size `0x8000`.

This is strong evidence for a threaded architecture with dedicated file I/O and background music playback.

## Memory And Runtime Artifacts

### Large DDR Buffer

One early initializer allocates:

- `0x1180000` bytes

The log string for failure is:

- `error/ memalign ddr buf`

Behavior:

- If allocation fails, the code logs the error and enters an infinite loop.
- If allocation succeeds, the entire region is zeroed.

This appears to be a critical working buffer, likely for streaming, decompression, or large resource storage.

### Newlib / Libc / Heap Artifacts

Miscellaneous low-level strings indicate standard runtime plumbing is present:

- `libc/ %s/ should be called from m...`
- `_exit`
- `_getmodreent`
- `no reent structure`
- `UserSbrk`

Interpretation:

- The executable includes or links against a libc/newlib-style runtime.
- Heap extension and per-module reentrancy support are present.
- These are runtime support artifacts, not game logic, but they are useful for understanding startup and memory behavior.

### GPU / Signal Artifact

One notable string near low-level setup is:

- `2222222IDDDSceGuSignal`

This suggests at least one graphics-related synchronization or signaling path involving GU state, but that path has not yet been mapped semantically.

## Disc And Core Data Loading

### UMD Activation

The binary repeatedly attempts to activate the UMD device:

- `disc0:`
- `fatal error/ sceUmdActivate/ 0`

Observed behavior:

- It loops until activation succeeds.
- On negative return values it logs the failure.
- It yields between retries.

### `data.dat` Load

This is one of the clearest and most important startup behaviors currently recovered.

Observed strings:

- `load data dat`
- `disc0:/PSP_GAME/USRDIR/data.dat`
- `fatal error/ strFileOpen`
- `fatal error/ strFileRead`
- `load data dat finish`

Observed behavior:

- After UMD activation, the game opens `disc0:/PSP_GAME/USRDIR/data.dat`.
- It retries until open succeeds.
- It reads a `0x4000` byte block into memory at `0x8c84c64`.
- It closes the file and logs completion.

This makes `data.dat` one of the central packed data resources for the title and an obvious high-value extraction target for future work.

### UMD Retry Helpers

Recovered related helper string names:

- `UMD SAMPLE IO SEMA`
- `umd1`
- `ERROR/DvdUmdRetryReadCB/x//d`
- `WAITTING/ s/d`
- `DvdUmdRetryOpenCB`
- `DvdUmdRetryReadCB`

Interpretation:

- There is explicit retry logic around UMD reads.
- The code uses a semaphore for serialized or coordinated disc I/O.
- The naming suggests a reusable open/read callback path for optical media access.

## Dynamically Loaded Modules

### PSP System Module Loading

One loader function repeatedly ensures several system modules are present, using numeric module IDs and bitflags.

Observed failure strings:

- `fatal error/ load Module av avc`
- `fatal error/ load Module av mpe`
- `fatal error/ load Module av lib`
- `fatal error/ load Module av sas`
- `fatal error/ load Module SCE UT`

Observed numeric IDs:

- `0x300`
- `0x303`
- `0x302`
- `0x301`
- `0x100`
- `0x101`

Interpretation:

- The game depends on PSP AV-related system modules.
- It also depends on utility modules from the `0x100` and `0x101` range.
- The exact official module names behind those numeric IDs should be validated later, but the string labels already indicate broad purpose.

### Game-Provided Module Load

The binary also loads a module from disc:

- `disc0:/PSP_GAME/USRDIR/MODULES/...`
- `fatal error/ sceKernelLoadModul`
- `fatal error/ sceKernelStartModu`
- `fatal error/ load Module libccc`

Interpretation:

- The game ships at least one additional module under `USRDIR/MODULES`.
- One such module is likely named or associated with `libccc`.
- The loader opens the module path, loads it, starts it, and treats failure as fatal.

This is a major future investigation area because external modules may contain networking, media, DRM, localization, or engine support logic not fully visible in the main binary.

## Audio, ATRAC, Wave, And Movie Playback

### Background Music / ATRAC

Recovered indicators:

- `AT3BGMFLAG`
- `ATRAC3 play thread`
- `cannot get ATRAC ID/error code 0`
- `cannot get ATRAC 2`
- `status/ 0x x in sceAtracLoopNum`

Interpretation:

- ATRAC3 is used for background music.
- Playback is handled in a dedicated thread.
- The game checks ATRAC loop state.

### MPEG / AVC Movie Pipeline

This is one of the densest clearly recoverable technical subsystems.

Observed error/log strings:

- `PlayMovie`
- `movie heap over error`
- `av heap over error`
- `DisplaySetMode error`
- `malloc error`
- `memalign error/ size/d`
- `pts malloc error`
- `fatal error/ dispbuf create`
- `fatal error soundbuf create`
- `fatal error avsync create`
- `fatal error/ decode videoDecode`
- `fatal error/ decode audioDecode`
- `fatal error/ sceMpegGetAvcAu`

Observed API-related strings:

- `sceMpegInit`
- `sceMpegRingbufferQ`
- `sceMpegQueryMemSiz`
- `sceMpegCreate`
- `sceMpegRegistStrea`
- `sceMpegMallocAvcEs`
- `sceMpegInitAu`
- `sceMpegQueryAtracE`
- `sceMpegAtracDecode`
- `sceMpegAvcDecodeYC`
- `sceMpegAvcDecodeSt`
- `sceMpegAvcInitYCbC`
- `sceMpegAvcQueryYCb`
- `sceMpegAvcCsc`

Observed additional synchronization objects:

- `sound lock sema`
- `sound status eventflag`

Observed display dimensions:

- `0x1e0` by `0x110`

That corresponds to:

- `480 x 272`

Interpretation:

- The title has a full PSP MPEG playback pipeline.
- It supports AVC video decode and ATRAC audio decode for movies.
- It allocates dedicated display buffers, sound buffers, and AV-sync structures.
- It explicitly configures the display to PSP native resolution during at least one playback path.

This indicates the game almost certainly contains one or more in-engine or startup movie/cutscene playback sequences.

### Wave / SAS Audio

Observed strings:

- `sceWaveInit error/08X`
- `Error sceSasInit`

Interpretation:

- The title uses PSP wave/synth or SAS audio functionality in addition to ATRAC/MPEG.
- This may cover sound effects, voices, or lower-level mixing separate from streamed BGM/movie playback.

## Save Data System

### Confirmed PSP Utility Save Usage

Recovered strings:

- `sceUtilitySavedataInitStart fail`
- `sceUtilitySavedataUpdate failed`
- `sceUtilitySavedataShutdownStart f`

Interpretation:

- Save/load operations use the PSP Utility Savedata dialog/system service rather than only custom file I/O.
- The code contains a state machine that progresses through init, update, and shutdown phases.

### Game ID

Recovered save ID:

- `ULJM05434`

This is used repeatedly when populating savedata parameter structures.

### Save Filenames / Naming Patterns

Recovered identifiers:

- `DATA00`
- `DATA_%02d`
- `NORMAL.BIN`
- `DATA.BIN`
- `DUNGEON_%02d`
- `NEW DATA`

What can be said confidently:

- The save system uses at least one fixed save identifier `DATA00`.
- It also uses generated numbered identifiers such as `DATA_%02d`.
- It also uses numbered dungeon-related identifiers `DUNGEON_%02d`.
- The binary distinguishes between `NORMAL.BIN` and `DATA.BIN`.
- There is an explicit `NEW DATA` label.

Likely interpretation:

- The game supports multiple save slots or slot-like records.
- It likely stores different payload types or modes into `NORMAL.BIN` versus `DATA.BIN`.
- Dungeon-related records may be stored or enumerated separately from general save records.

### Savedata Parameter Buffer

The code zeroes and configures a savedata structure of size:

- `0x600`

It also writes several mode-related fields before calling the savedata utility init wrapper.

Interpretation:

- This is almost certainly a populated PSP `SceUtilitySavedataParam`-style buffer or a close wrapper around one.

### Savedata Mode Variants

One function selects behavior based on a mode value loaded from a table.

Observed cases:

- `0`
- `1`
- `2`
- `3`
- `4`
- `5`
- `6`
- `8`
- `9`
- `10`

What is currently visible:

- Some modes build records around `DATA00`.
- Some modes generate `DATA_%02d`.
- Some modes generate `DUNGEON_%02d`.
- Mode `8` leads into a separate setup path.
- Modes `9` and `10` currently only show partial setup in the inspected snippet.

Exact semantics for each mode still need mapping, but the overall save system is unquestionably nontrivial and multi-mode.

## Network, Ad Hoc, And Matching

### Confirmed PSP Network Stack Usage

Recovered strings and behavior show a full PSP networking path:

- `sceNetInit`
- `sceNetAdhocInit`
- `sceNetAdhocctlInit`
- `sceNetAdhocctlAddHandler`
- `sceNetAdhocPdpCreate`
- `sceNetAdhocGetPdpStat`
- `sceNetAdhocctlScan`
- `sceNetAdhocctlDisconnect`
- `sceNetAdhocMatchingInit`
- `sceNetAdhocMatchingCreate`
- `sceNetAdhocMatchingStart`
- `sceNetAdhocMatchingStop`
- `sceNetAdhocMatchingDelete`
- `sceNetAdhocMatchingTerm`
- `sceNetAdhocMatchingSelectTarget`
- `sceNetAdhocMatchingCancelTargetW`

This is strong evidence for local wireless multiplayer functionality using PSP Ad Hoc.

### Product / Group Strings

One initialization path combines:

- `ABCD00000`
- `ULJM05434`

Interpretation:

- `ABCD00000` is very likely an Ad Hoc matching or product/game identifier string.
- `ULJM05434` is passed alongside it in the same path.

### Handler And Cleanup Behavior

Observed behavior:

- Network init failure triggers cleanup.
- An Ad Hoc control handler is installed.
- Cleanup paths tear down PDP, handler, control, Ad Hoc, and Net state in orderly sequence.

### PDP Socket / Port Artifact

One PDP creation path uses:

- a copied 6-byte address or MAC-like value
- the value `0x309`
- a size of `0x400`

Interpretation:

- A PDP endpoint is created with a fixed service/port-like numeric constant.
- Buffer sizing is explicit.

### Session / Token Generation

One helper creates a random-length uppercase string:

- length randomized from `1` to `8`
- characters randomized from `A` to `Z`

This may be used for room names, passcodes, temporary session labels, or debug/test identifiers.

### Network UI / Utility Integration

Recovered utility strings:

- `sceUtilityNetconfInitStart faile`
- `sceUtilityNetconfUpdate/ failed`
- `sceUtilityNetconfShutdownStart`
- `sceMsgDialogDialogInit failed`
- `sceUtilityMsgDialogUpdate/ fail`
- `sceUtilityMsgDialogShutdownStart`
- `sceUtilityGetSystemParamString`

Interpretation:

- The game uses PSP utility dialogs for network configuration and message dialogs.
- It also queries system strings, likely for nickname or system settings used in multiplayer.

## User-Facing Text And Gameplay Clues

The binary contains a meaningful amount of gameplay-facing text. This is some of the best evidence for game identity and internal feature coverage.

### Title / Branding

- `NANATAMA/ chronicles of dungeon`

### Challenge / Result / Statistics Labels

- `trick room challenge`
- `best time`
- `clear time`
- `total damage`
- `player damage`
- `floor %d`

### Character Progression

- `Lv`
- `Lv %d %s`
- `Level Up`
- `Level Up/ New Skill is learned`
- `Skill Level Up`
- `Skill Lv Up/ New Skill is learn`

### Character / Class / Party Labels

- `Player`
- `Fighter`
- `friend`
- `player name entry`
- `password entry`

### Attribute / Category Labels

- `Normal`
- `Elemental`
- `Water`
- `Earth`
- `Depth`

### Enemy / Encounter Labels

- `Goblin`
- `Kobold`
- `Gardian`
- `black bat`
- `chestrap beast`

Note:

- `Gardian` is spelled that way in the recovered string label and should be preserved exactly until the live text or extracted resources confirm whether this is a typo in the data or an artifact of extraction.

### Location / Dungeon Labels

- `dense forest`
- `krete ruin`
- `ancient city remains of flame`
- `ancient city remains of water`
- `ancient city remains in the air`
- `underground ancient city remains`

### Currency-Like Label

- `%dGIL`

Interpretation:

- The game uses `GIL` as a currency label or formatting token somewhere in the UI.

## Recovered PSP API Name Inventory

The following PSP API names are currently recoverable from the binary's strings. This list is useful as a subsystem checklist.

- `sceAtracLoopNum`
- `sceKernelCreaeMbx`
- `sceKernelCreateThread`
- `sceKernelLoadModul`
- `sceKernelPollEv`
- `sceKernelSetEve`
- `sceKernelStartModu`
- `sceKernelStartThread`
- `sceMpegAtracDecode`
- `sceMpegAvcCsc`
- `sceMpegAvcDecodeSt`
- `sceMpegAvcDecodeYC`
- `sceMpegAvcInitYCbC`
- `sceMpegAvcQueryYCb`
- `sceMpegCreate`
- `sceMpegGetAvcAu`
- `sceMpegInit`
- `sceMpegInitAu`
- `sceMpegMallocAvcEs`
- `sceMpegQueryAtracE`
- `sceMpegQueryMemSiz`
- `sceMpegRegistStrea`
- `sceMpegRingbufferC`
- `sceMpegRingbufferQ`
- `sceMsgDialogDialogInit`
- `sceNetAdhocGetPdpStat`
- `sceNetAdhocInit`
- `sceNetAdhocMatchingCancelTargetW`
- `sceNetAdhocMatchingCreate`
- `sceNetAdhocMatchingDelete`
- `sceNetAdhocMatchingInit`
- `sceNetAdhocMatchingSelectTarget`
- `sceNetAdhocMatchingStart`
- `sceNetAdhocMatchingStop`
- `sceNetAdhocMatchingTerm`
- `sceNetAdhocPdpCreate`
- `sceNetAdhocctlAddHandler`
- `sceNetAdhocctlDisconnect`
- `sceNetAdhocctlInit`
- `sceNetAdhocctlScan`
- `sceNetInit`
- `sceSasInit`
- `sceUmdActivate`
- `sceUtilityGetSystemParamString`
- `sceUtilityMsgDialogShutdownStart`
- `sceUtilityMsgDialogUpdate`
- `sceUtilityNetconfInitStart`
- `sceUtilityNetconfShutdownStart`
- `sceUtilityNetconfUpdate`
- `sceUtilitySavedataInitStart`
- `sceUtilitySavedataShutdownStart`
- `sceUtilitySavedataUpdate`
- `sceWaveInit`

## Raw Recovered File And Identifier Strings

These are worth preserving exactly because they tend to map directly to assets, slots, or subsystems.

- `disc0:`
- `fatms0:`
- `disc0:/PSP_GAME/USRDIR/data.dat`
- `disc0:/PSP_GAME/USRDIR/MODULES/...`
- `ULJM05434`
- `ABCD00000`
- `DATA00`
- `DATA_%02d`
- `NORMAL.BIN`
- `DATA.BIN`
- `DUNGEON_%02d`
- `NEW DATA`

## Raw Recovered Thread / Callback / Synchronization Labels

- `user_main`
- `file io thread`
- `ATRAC3 play thread`
- `exit callback`
- `ms callback`
- `pwr callback`
- `UMD SAMPLE IO SEMA`
- `sound lock sema`
- `sound status eventflag`

## Raw Recovered Diagnostic / Debug Labels

- `fatal error/ sceUmdActivate/ 0`
- `fatal error/ strFileOpen`
- `fatal error/ strFileRead`
- `fatal error/ sceKernelLoadModul`
- `fatal error/ sceKernelStartModu`
- `fatal error/ load Module av avc`
- `fatal error/ load Module av mpe`
- `fatal error/ load Module av lib`
- `fatal error/ load Module av sas`
- `fatal error/ load Module SCE UT`
- `fatal error/ load Module libccc`
- `fatal error/ sceMpegAtracDecode`
- `fatal error/ sceMpegAvcDecodeYC`
- `fatal error/ sceMpegAvcDecodeSt`
- `fatal error/ sceMpegAvcInitYCbC`
- `fatal error/ sceMpegAvcQueryYCb`
- `fatal error/ sceMpegInit`
- `fatal error/ sceMpegRingbufferQ`
- `fatal error/ sceMpegQueryMemSiz`
- `fatal error/ malloc pPSPStream`
- `fatal error/ malloc pWorkBuf`
- `fatal error/ sceMpegRingbufferC`
- `fatal error/ sceMpegCreate`
- `fatal error/ sceMpegRegistStrea`
- `fatal error/ sceMpegMallocAvcEs`
- `fatal error/ sceMpegInitAu/ AV`
- `fatal error/ sceMpegQueryAtracE`
- `fatal error/ memalign audioEsSi`
- `fatal error/ sceMpegInitAu`
- `fatal error/ dispbuf create`
- `fatal error soundbuf create`
- `fatal error avsync create`
- `fatal error/ decode videoDecode`
- `fatal error/ decode audioDecode`
- `fatal error/ sceMpegGetAvcAu`
- `DisplaySetMode error`
- `malloc error`
- `memalign error/ size/d`
- `pts malloc error`
- `movie heap over error`
- `av heap over error`
- `sceWaveInit error/08X`
- `Error sceSasInit`
- `sceUtilitySavedataInitStart fail`
- `sceUtilitySavedataUpdate failed`
- `sceUtilitySavedataShutdownStart f`
- `sceNetInit/ failed/ret/ 0x x`
- `sceNetAdhocInit/ failed/ret/ 0`
- `sceNetAdhocctlInit/ failed/ret`
- `sceNetAdhocctlAddHandler/ faile`
- `sceNetAdhocPdpCreate/ failed/r`
- `sceNetAdhocGetPdpStat/ failed/r`
- `sceNetAdhocGetPdpStat/ invalid d`
- `sceNetAdhocctlScan/ failed/ret`
- `sceNetAdhocctlDisconnect/ faile`
- `sceNetAdhocMatchingCreate/ fail`
- `sceNetAdhocMatchingStart/ faile`
- `sceNetAdhocMatchingInit/ failed`
- `sceNetAdhocMatchingStop/ failed`
- `sceNetAdhocMatchingDelete/ fail`
- `sceNetAdhocMatchingTerm/ failed`
- `sceNetAdhocMatchingSelectTarget`
- `sceNetAdhocMatchingCancelTargetW`
- `sceUtilityNetconfInitStart faile`
- `sceUtilityNetconfUpdate/ failed`
- `sceUtilityNetconfShutdownStart`
- `sceMsgDialogDialogInit failed`
- `sceUtilityMsgDialogUpdate/ fail`
- `sceUtilityMsgDialogShutdownStart`

## Raw Recovered Gameplay / UI Labels

- `NANATAMA/ chronicles of dungeon`
- `trick room challenge`
- `best time`
- `clear time`
- `total damage`
- `player damage`
- `floor %d`
- `Lv`
- `Lv %d %s`
- `Player`
- `Level Up`
- `Level Up/ New Skill is learned`
- `Skill Level Up`
- `Skill Lv Up/ New Skill is learn`
- `Normal`
- `Elemental`
- `Water`
- `Earth`
- `Depth`
- `Goblin`
- `Kobold`
- `Gardian`
- `Fighter`
- `friend`
- `player name entry`
- `password entry`
- `shortcut`
- `black bat`
- `chestrap beast`
- `dense forest`
- `krete ruin`
- `ancient city remains of flame`
- `ancient city remains of water`
- `ancient city remains in the air`
- `underground ancient city remains`
- `%dGIL`

## What We Can Say With Confidence Right Now

1. This is a PSP game binary, not a generic MIPS executable.
2. The game is very likely `Nanatama: Chronicle of Dungeon Maker`.
3. Startup is thread-based and centers around a `user_main` thread.
4. The game installs exit, Memory Stick, and power callbacks.
5. It depends on `disc0:/PSP_GAME/USRDIR/data.dat` during startup.
6. It contains dedicated file I/O and ATRAC playback threads.
7. It dynamically loads both PSP system modules and at least one disc-provided module under `USRDIR/MODULES`.
8. It has a substantial movie playback subsystem using MPEG/AVC/ATRAC.
9. It uses PSP Utility Savedata APIs and has a multi-mode save system with named slot/file patterns.
10. It contains PSP Ad Hoc networking and matching support, implying multiplayer or local wireless features.
11. It contains enough gameplay text to recover dungeon/location/category/enemy/UI terminology directly from the binary.

## Open Questions And Unresolved Areas

### Exact Module Names

The numeric system module IDs are visible, and one disc path under `MODULES` is visible, but the exact PRX/module filenames and responsibilities still need extraction.

### `data.dat` Format

We know the file is loaded immediately and appears important. We do not yet know:

- whether it is compressed
- whether it is encrypted
- whether it is a packed archive
- whether the initial `0x4000` read is just a header or a full table of contents block

### Save Mode Semantics

The save utility mode table clearly branches into multiple setup styles, but each mode still needs a name such as load, save, delete, list, auto-save, dungeon export, or new game.

### Full Network Flow

We know the title uses Ad Hoc and matching, but not yet:

- how rooms are created
- how peers are selected in UI
- what game states synchronize over the network
- whether the `password entry` string is used for multiplayer sessions or a different subsystem

### Graphics And Rendering

We have one concrete GU-adjacent string and movie display setup, but the main gameplay rendering pipeline has not yet been mapped.

### `BOOT.BIN_test.c`

This file has not yet been compared against `BOOT.BIN.c` in a way that would let us say whether it contains different analysis quality, manual edits, or recovered names.

## Recommended Next Investigation Targets

These are the most valuable follow-ups based on what has already been surfaced.

1. Map the `data.dat` loader and follow all consumers of the startup buffer at `0x8c84c64`.
2. Enumerate the exact contents of `USRDIR/MODULES` and identify `libccc`.
3. Rename the thread startup routines for `user_main`, `file io thread`, and `ATRAC3 play thread`.
4. Fully map the save-data mode table and assign names to each mode.
5. Trace the Ad Hoc matching state machine and determine what multiplayer features exist.
6. Locate movie file references or PMF-like asset usage to confirm how cutscenes are stored.
7. Extract more UI string groups to reconstruct menus, quests, dungeon names, and progression systems.

## Current Documentation Status

This file now captures the currently surfaced findings from the available workspace evidence without discarding uncertain areas. It should be updated as names are recovered and unknown wrappers are resolved.
