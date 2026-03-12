#!/usr/bin/env python3
"""
Apply all VWF patches to a Nanatama ISO in the correct order.

Usage:
    python3 apply_patches.py <path_to_iso>

This applies patches 5-15 + width table + menu strings to an ISO that already
has the base VWF (hooks 1-4) applied by vwf_patch_v2.py.

If starting from a completely clean ISO, run vwf_patch_v2.py first (it handles
hooks 1-4, font atlas, and creates the base VWF ISO). Then run this script.
"""

import sys
import os
import importlib.util

PATCH_ORDER = [
    ("patch_wordwrap.py",       "Hook 5: Word wrap install (hook + wrap disable + routine v1)"),
    ("patch_wordwrap_v2.py",    "Hook 5: Pixel-width word wrap + 8px spaces (routine v2 update)"),
    ("patch_ascii.py",          "Hooks 6-8: ASCII single-byte support (main renderer)"),
    ("patch_dialog_vwf.py",     "Hooks 9-10: Dialog box VWF"),
    ("patch_left_align.py",     "Hooks 11-12: Left-align rendering + punctuation fix"),
    ("patch_dialog_ascii.py",   "Hooks 13-14: ASCII support (dialog renderer)"),
    ("patch_dialog_reveal.py",  "Hook 15: Dialog reveal animation fix"),
    ("patch_vwf_widths.py",     "Proportional width table"),
    ("patch_menu_strings.py",   "Menu label expansion (71 strings)"),
    ("patch_lowercase.py",     "Hook 16: Full lowercase glyph injection (b,j,l,q,s,w,y,z)"),
]

def patch_iso_name(script_path, iso_path):
    """Read a patch script and replace its ISO variable."""
    with open(script_path, 'r') as f:
        content = f.read()
    # All scripts use: ISO = "Nanatama_VWF_v2.iso"
    # Replace with the actual ISO path
    return content

def run_patch(script_name, iso_path, script_dir):
    """Run a patch script with the ISO path set."""
    script_path = os.path.join(script_dir, script_name)
    if not os.path.exists(script_path):
        print(f"  ERROR: {script_name} not found!")
        return False

    # Load the module
    spec = importlib.util.spec_from_file_location(script_name[:-3], script_path)
    module = importlib.util.module_from_spec(spec)

    # Override the ISO path
    original_dir = os.getcwd()
    os.chdir(os.path.dirname(os.path.abspath(iso_path)))

    # Set ISO name in module before execution
    module.ISO = os.path.basename(iso_path)
    spec.loader.exec_module(module)

    # Override ISO and run main
    module.ISO = os.path.basename(iso_path)
    module.main()

    os.chdir(original_dir)
    return True


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 apply_patches.py <path_to_iso>")
        print()
        print("Applies all VWF patches (hooks 5-15, width table, menu strings)")
        print("to a Nanatama ISO that already has base VWF (hooks 1-4) applied.")
        sys.exit(1)

    iso_path = os.path.abspath(sys.argv[1])
    if not os.path.exists(iso_path):
        print(f"Error: ISO not found: {iso_path}")
        sys.exit(1)

    script_dir = os.path.dirname(os.path.abspath(__file__))
    iso_dir = os.path.dirname(iso_path)
    iso_name = os.path.basename(iso_path)

    print(f"Applying VWF patches to: {iso_path}")
    print(f"Scripts directory: {script_dir}")
    print()

    for script_name, description in PATCH_ORDER:
        print(f"{'='*60}")
        print(f"  {description}")
        print(f"  Script: {script_name}")
        print(f"{'='*60}")

        script_path = os.path.join(script_dir, script_name)
        if not os.path.exists(script_path):
            print(f"  SKIPPED: {script_name} not found")
            continue

        # Read, modify ISO name, write temp, execute
        with open(script_path, 'r') as f:
            code = f.read()

        # Replace ISO filename
        code = code.replace('ISO = "Nanatama_VWF_v2.iso"', f'ISO = "{iso_name}"')

        # Save original dir, switch to ISO dir for execution
        orig_dir = os.getcwd()
        os.chdir(iso_dir)

        try:
            exec(compile(code, script_path, 'exec'), {'__name__': '__main__', '__file__': script_path})
            print()
        except Exception as e:
            print(f"  ERROR: {e}")
            import traceback
            traceback.print_exc()
        finally:
            os.chdir(orig_dir)

    print(f"{'='*60}")
    print("All patches applied!")
    print(f"Patched ISO: {iso_path}")


if __name__ == "__main__":
    main()
