#!/usr/bin/env python3
"""
Build standalone executable for STM32 Memory Visualizer.
Works on Linux / macOS / Windows (with Python + PyInstaller).

Usage:
  python3 build_exe.py          # Build for current platform
  python3 build_exe.py --clean  # Clean build artifacts only

Output:
  dist/STM32_MemoryViz          (Linux / macOS)
  dist/STM32_MemoryViz.exe      (Windows)
"""

import os
import sys
import shutil
import subprocess
import platform

PROJECT_NAME = "STM32_MemoryViz"
MAIN_SCRIPT = "stm32_viz_standalone.py"


def check_pyinstaller():
    try:
        subprocess.run([sys.executable, '-m', 'PyInstaller', '--version'],
                       capture_output=True, check=True)
        return True
    except (subprocess.CalledProcessError, FileNotFoundError):
        return False


def build():
    print("=" * 60)
    print("  STM32 Memory Visualizer — Build Executable")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print("=" * 60)
    print()

    if not os.path.exists(MAIN_SCRIPT):
        print(f"ERROR: {MAIN_SCRIPT} not found in current directory.")
        print("Run this script from the project root.")
        sys.exit(1)

    if not check_pyinstaller():
        print("Installing PyInstaller...")
        subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'pyinstaller'])
        print()

    is_windows = platform.system() == 'Windows'
    cmd = [
        sys.executable, '-m', 'PyInstaller',
        '--onefile',
        '--windowed' if is_windows else '--console',
        '--name', PROJECT_NAME,
        '--clean',
        '--noconfirm',
        MAIN_SCRIPT,
    ]

    print(f"Building: {' '.join(cmd)}")
    print()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    result = subprocess.run(cmd, cwd=script_dir)

    if result.returncode != 0:
        print("\nBuild failed! Try: pip install --upgrade pyinstaller")
        sys.exit(1)

    dist_dir = os.path.join(script_dir, 'dist')
    exe_name = PROJECT_NAME + ('.exe' if is_windows else '')
    exe_path = os.path.join(dist_dir, exe_name)

    if not os.path.exists(exe_path):
        print(f"\nERROR: Expected output not found: {exe_path}")
        sys.exit(1)

    size_mb = os.path.getsize(exe_path) / (1024 * 1024)

    print()
    print("=" * 60)
    print("  BUILD SUCCESSFUL!")
    print("=" * 60)
    print(f"  Output: {exe_path}")
    print(f"  Size:   {size_mb:.1f} MB")
    print()
    print("  How to use:")
    print("    1. Copy this file to your STM32 project folder")
    print("       (same level as the 'Output' folder)")
    print("    2. Double-click to run")
    print("    3. Dashboard auto-opens in your browser!")
    print()
    print("  Layout:")
    print("    your_project/")
    print(f"    ├── {exe_name}     ← place here")
    print("    ├── Output/              ← Keil build output")
    print("    │   ├── project.map")
    print("    │   └── project.htm")
    print("    └── dashboard/           ← generated here")
    print()

    # Cleanup
    for d in ['build', '__pycache__']:
        path = os.path.join(script_dir, d)
        if os.path.exists(path):
            shutil.rmtree(path)
    spec = os.path.join(script_dir, PROJECT_NAME + '.spec')
    if os.path.exists(spec):
        os.remove(spec)
    print("  Cleaned up build artifacts.")


def clean():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    for d in ['build', 'dist', '__pycache__']:
        path = os.path.join(script_dir, d)
        if os.path.exists(path):
            shutil.rmtree(path)
    spec = os.path.join(script_dir, PROJECT_NAME + '.spec')
    if os.path.exists(spec):
        os.remove(spec)
    print("Cleaned.")


if __name__ == '__main__':
    if '--clean' in sys.argv:
        clean()
    else:
        build()
