#!/usr/bin/env python3
"""
STM32 Memory Visualizer — One-Click Launcher
============================================
Place this script (or its compiled .exe) at the SAME LEVEL as your
Keil/MDK 'Output' folder. Double-click to auto-discover .map files and
generate an interactive HTML dashboard.

Directory layout expected:
    your_project/
    ├── stm32_viz.exe        <-- you are here
    ├── Output/              <-- Keil build output
    │   ├── project.map
    │   ├── project.htm       (optional)
    │   └── ...
    └── dashboard/           <-- generated HTML goes here

Works on Windows / Linux / macOS. Requires Python 3 (or use the .exe).
"""

import os
import sys
import glob
import webbrowser

# Add current dir to path so we can import parse_map
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

from parse_map import MapParser, parse_htm, generate as gen_html


# =============================================================================
#  Auto-Discovery
# =============================================================================

def find_map_files(base_dir):
    """Find all .map files in Output/ directory."""
    output_dir = os.path.join(base_dir, 'Output')
    if not os.path.isdir(output_dir):
        return []
    maps = glob.glob(os.path.join(output_dir, '*.map'))
    return sorted(maps)


def find_htm_for_map(map_path):
    """Find matching .htm file for a .map file."""
    base = os.path.splitext(map_path)[0]
    for ext in ['.htm', '.html']:
        candidate = base + ext
        if os.path.exists(candidate):
            return candidate
    # Also try common names
    output_dir = os.path.dirname(map_path)
    for name in ['build_log.htm', 'output.htm']:
        candidate = os.path.join(output_dir, name)
        if os.path.exists(candidate):
            return candidate
    return None


def check_project(base_dir):
    """Check if the project structure looks valid.
    Returns (is_valid, message, map_files)."""
    output_dir = os.path.join(base_dir, 'Output')

    if not os.path.isdir(output_dir):
        return False, (
            "Cannot find 'Output' folder.\n\n"
            f"Expected location: {output_dir}\n\n"
            "Please make sure:\n"
            "  1. This tool is placed next to the 'Output' folder\n"
            "  2. The project has been compiled in Keil/IAR/ARM GCC\n\n"
            "Expected structure:\n"
            "  your_project/\n"
            "  ├── stm32_viz.exe\n"
            "  └── Output/\n"
            "      ├── project.map\n"
            "      └── ..."
        ), []

    map_files = find_map_files(base_dir)
    if not map_files:
        return False, (
            "No .map file found in the Output folder.\n\n"
            f"Looked in: {output_dir}\n\n"
            "Please compile your project first.\n\n"
            "In Keil MDK:  Project → Build Target (F7)\n"
            "In IAR:       Project → Make (F7)\n"
            "In ARM GCC:   make all\n\n"
            "Then run this tool again."
        ), []

    return True, f"Found {len(map_files)} .map file(s) in Output/", map_files


# =============================================================================
#  Command-Line Mode (for .exe that receives args)
# =============================================================================

def cli_run():
    """Handle CLI invocation with optional arguments."""
    base_dir = SCRIPT_DIR

    # Filter out flags
    args = [a for a in sys.argv[1:] if not a.startswith('-')]

    if len(args) >= 1:
        # User passed a specific .map file
        map_path = args[0]
        htm_path = args[1] if len(args) > 1 else find_htm_for_map(map_path)
        output = args[2] if len(args) > 2 else None
        if not output:
            out_dir = os.path.join(base_dir, 'dashboard')
            os.makedirs(out_dir, exist_ok=True)
            base_name = os.path.splitext(os.path.basename(map_path))[0]
            output = os.path.join(out_dir, base_name + '_dashboard.html')
        gen_html(map_path, htm_path, output)
        return

    # No args: auto-discover
    valid, msg, map_files = check_project(base_dir)
    if not valid:
        print("=" * 60)
        print("  STM32 Memory Map Visualizer")
        print("=" * 60)
        print()
        print("  ❌ " + msg.replace('\n', '\n  '))
        print()
        print("=" * 60)
        try:
            input("  Press Enter to exit...")
        except (EOFError, KeyboardInterrupt):
            pass
        sys.exit(1)

    # If one .map file, use it directly
    if len(map_files) == 1:
        map_path = map_files[0]
    else:
        # Multiple: pick the largest (usually the main project output)
        map_path = max(map_files, key=os.path.getsize)
        print(f"Multiple .map files found. Using: {os.path.basename(map_path)}")

    htm_path = find_htm_for_map(map_path)
    out_dir = os.path.join(base_dir, 'dashboard')
    os.makedirs(out_dir, exist_ok=True)
    base_name = os.path.splitext(os.path.basename(map_path))[0]
    output = os.path.join(out_dir, base_name + '_dashboard.html')

    print("=" * 60)
    print("  STM32 Memory Map Visualizer")
    print("=" * 60)
    print(f"  .map:  {map_path}")
    print(f"  .htm:  {htm_path or '(not found)'}")
    print(f"  output: {output}")
    print("=" * 60)
    print()

    gen_html(map_path, htm_path, output)

    # Open in browser
    abs_output = os.path.abspath(output)
    print(f"\nOpening {abs_output} in browser...")
    webbrowser.open('file://' + abs_output)
    sys.exit(0)


# =============================================================================
#  GUI Mode (tkinter)
# =============================================================================

def gui_run():
    """Launch graphical interface for file discovery and generation."""
    try:
        import tkinter as tk
        from tkinter import ttk, messagebox
    except ImportError:
        # Fall back to CLI if tkinter unavailable
        print("GUI mode unavailable (tkinter not installed). Using CLI mode.\n")
        cli_run()
        return

    base_dir = SCRIPT_DIR

    # ---- Check project structure ----
    valid, msg, map_files = check_project(base_dir)

    # ---- Build UI ----
    root = tk.Tk()
    root.title("STM32 Memory Visualizer")
    root.geometry("580x420")
    root.resizable(True, True)
    root.configure(bg='#f0f2f5')

    # ---- Variables ----
    selected_map = tk.StringVar(value=map_files[0] if map_files else '')
    selected_htm = tk.StringVar()
    output_path = tk.StringVar()
    status_text = tk.StringVar()

    # ---- Auto-select ----
    if map_files:
        if len(map_files) == 1:
            selected_map.set(map_files[0])
        else:
            # Pick largest file as default
            selected_map.set(max(map_files, key=os.path.getsize))

        htm = find_htm_for_map(selected_map.get())
        if htm:
            selected_htm.set(htm)

        out_dir = os.path.join(base_dir, 'dashboard')
        base_name = os.path.splitext(os.path.basename(selected_map.get()))[0]
        output_path.set(os.path.join(out_dir, base_name + '_dashboard.html'))

        if valid:
            status_text.set(f"Ready. Found {len(map_files)} .map file(s). Click Generate to create dashboard.")
        else:
            status_text.set(msg)
    else:
        status_text.set(msg)

    # ---- Styles ----
    style = ttk.Style()
    style.theme_use('clam')

    # ---- Title ----
    title_frame = tk.Frame(root, bg='#002052')
    title_frame.pack(fill='x')
    title_label = tk.Label(title_frame,
                           text="   🎯  STM32 Memory Map Visualizer",
                           font=('Segoe UI', 15, 'bold'),
                           fg='white', bg='#002052', anchor='w', padx=16, pady=14)
    title_label.pack(fill='x')

    # ---- Main content ----
    content = tk.Frame(root, bg='#f0f2f5')
    content.pack(fill='both', expand=True, padx=20, pady=16)

    # ---- Status (error or success) ----
    if not valid:
        status_card = tk.Frame(content, bg='#fef2f2', bd=1, relief='solid',
                               highlightbackground='#fca5a5', highlightthickness=1)
        status_card.pack(fill='x', pady=(0, 16))

        tk.Label(status_card, text="❌  " + msg.split('\n')[0],
                 font=('Segoe UI', 11, 'bold'), fg='#dc2626',
                 bg='#fef2f2', justify='left', wraplength=500
                 ).pack(anchor='w', padx=14, pady=(12, 4))

        detail = '\n'.join(msg.split('\n')[1:])
        if detail.strip():
            tk.Label(status_card, text=detail,
                     font=('Segoe UI', 9), fg='#991b1b',
                     bg='#fef2f2', justify='left', wraplength=500
                     ).pack(anchor='w', padx=14, pady=(0, 12))
        tk.Label(status_card, text="Fix the issues above, then re-run this tool.",
                 font=('Segoe UI', 9, 'italic'), fg='#6b7280', bg='#fef2f2'
                 ).pack(anchor='w', padx=14, pady=(0, 12))

    # ---- .map file dropdown (if multiple) ----
    if len(map_files) > 1:
        row = tk.Frame(content, bg='#f0f2f5')
        row.pack(fill='x', pady=(0, 8))
        tk.Label(row, text="📄 .map file:", font=('Segoe UI', 10, 'bold'),
                 bg='#f0f2f5').pack(side='left', padx=(0, 10))
        map_menu = ttk.Combobox(row, textvariable=selected_map, values=map_files,
                                state='readonly', width=50)
        map_menu.pack(side='left', fill='x', expand=True)
        map_menu.bind('<<ComboboxSelected>>', lambda e: [
            selected_htm.set(find_htm_for_map(selected_map.get()) or '')
        ])
    elif len(map_files) == 1:
        row = tk.Frame(content, bg='#f0f2f5')
        row.pack(fill='x', pady=(0, 8))
        tk.Label(row, text="📄 .map file:", font=('Segoe UI', 10, 'bold'),
                 bg='#f0f2f5').pack(side='left', padx=(0, 10))
        tk.Label(row, text=os.path.basename(selected_map.get()),
                 font=('Segoe UI', 10), bg='#f0f2f5', fg='#002052'
                 ).pack(side='left')

    # ---- .htm status ----
    if selected_htm.get():
        htm_row = tk.Frame(content, bg='#f0f2f5')
        htm_row.pack(fill='x', pady=(0, 8))
        tk.Label(htm_row, text="📘 Stack info:", font=('Segoe UI', 10, 'bold'),
                 bg='#f0f2f5').pack(side='left', padx=(0, 10))
        tk.Label(htm_row, text="✅ Found (stack analysis enabled)",
                 font=('Segoe UI', 10), bg='#f0f2f5', fg='#16a34a'
                 ).pack(side='left')
    elif valid:
        htm_row = tk.Frame(content, bg='#f0f2f5')
        htm_row.pack(fill='x', pady=(0, 8))
        tk.Label(htm_row, text="📘 Stack info:", font=('Segoe UI', 10, 'bold'),
                 bg='#f0f2f5').pack(side='left', padx=(0, 10))
        tk.Label(htm_row, text="⚠ Not found (stack analysis skipped)",
                 font=('Segoe UI', 10), bg='#f0f2f5', fg='#d97706'
                 ).pack(side='left')

    # ---- Output preview ----
    if output_path.get():
        out_row = tk.Frame(content, bg='#f0f2f5')
        out_row.pack(fill='x', pady=(0, 16))
        tk.Label(out_row, text="💾 Output:", font=('Segoe UI', 10, 'bold'),
                 bg='#f0f2f5').pack(side='left', padx=(0, 10))
        tk.Label(out_row, text=output_path.get(),
                 font=('Segoe UI', 9), bg='#f0f2f5', fg='#6b7280'
                 ).pack(side='left')

    # ---- Buttons ----
    btn_frame = tk.Frame(content, bg='#f0f2f5')
    btn_frame.pack(fill='x', pady=(8, 0))

    if valid:
        def do_generate():
            mp = selected_map.get()
            hp = selected_htm.get() or None
            op = output_path.get()

            if not mp or not os.path.exists(mp):
                messagebox.showerror("Error", "No valid .map file selected.")
                return

            os.makedirs(os.path.dirname(op), exist_ok=True)
            status_text.set("⏳ Generating dashboard...")
            root.update()

            try:
                gen_html(mp, hp, op)
                status_text.set("✅ Done! Opening in browser...")
                root.update()
                webbrowser.open('file://' + os.path.abspath(op))
                status_text.set("✅ Dashboard generated! You can close this window.")
            except Exception as e:
                status_text.set(f"❌ Error: {e}")
                messagebox.showerror("Generation Failed", str(e))

        gen_btn = tk.Button(btn_frame, text="🚀  Generate Dashboard",
                            font=('Segoe UI', 13, 'bold'),
                            bg='#002052', fg='white',
                            activebackground='#003380', activeforeground='white',
                            relief='flat', padx=24, pady=10, cursor='hand2',
                            command=do_generate)
        gen_btn.pack(side='left', padx=(0, 10))

        def do_open_folder():
            op = output_path.get()
            d = os.path.dirname(op) if op else os.path.join(base_dir, 'dashboard')
            os.makedirs(d, exist_ok=True)
            webbrowser.open(d)

        ttk.Button(btn_frame, text="📂 Open Output Folder",
                   command=do_open_folder).pack(side='left')

    # ---- Status bar ----
    status_frame = tk.Frame(root, bg='#e5e7eb', height=32)
    status_frame.pack(fill='x', side='bottom')
    tk.Label(status_frame, textvariable=status_text,
             font=('Segoe UI', 9), fg='#374151', bg='#e5e7eb',
             anchor='w', padx=16, pady=6).pack(fill='x')

    # ---- Center window ----
    root.update_idletasks()
    w = root.winfo_width()
    h = root.winfo_height()
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    root.geometry(f'+{(sw-w)//2}+{(sh-h)//2}')

    # ---- Keyboard shortcuts ----
    root.bind('<Return>', lambda e: do_generate() if valid else None)
    root.bind('<Control-g>', lambda e: do_generate() if valid else None)

    root.mainloop()


# =============================================================================
#  Main
# =============================================================================

def main():
    if len(sys.argv) > 1 and sys.argv[1] in ('--cli', '-c'):
        # Force CLI mode
        cli_run()
    else:
        # Try GUI first, fall back to CLI
        gui_run()


if __name__ == '__main__':
    main()
