#!/usr/bin/env python3
"""
STM32 Memory Map Visualizer
Parse ARM Linker .map file and generate a self-contained HTML dashboard.

Usage:
  python3 parse_map.py output/atk_f103.map
  python3 parse_map.py output/atk_f103.map --htm output/atk_f103.htm
  python3 parse_map.py output/atk_f103.map -o dashboard.html
"""

import argparse
import json
import os
import re
import sys
import webbrowser
from html import escape


# =============================================================================
#  MAP File Parser
# =============================================================================

class MapParser:
    """Parse ARM Linker .map file into structured data."""

    def __init__(self, text):
        self.text = text
        self.lines = text.split('\n')

    def parse(self):
        return {
            'totals': self._parse_grand_totals(),
            'files': self._parse_image_component_sizes(),
            'functions': self._parse_global_symbols(),
            'memory_map': self._parse_memory_map(),
            'removed': self._parse_removed_sections(),
        }

    # ---- Grand Totals ----

    def _parse_grand_totals(self):
        """Extract totals from the end of the .map file."""
        result = {'total_ro': 0, 'total_rw': 0, 'total_rom': 0,
                  'flash_max': 0x80000, 'ram_max': 0x10000,
                  'flash_max_kb': 512, 'ram_max_kb': 64}

        # Total RO Size (Code + RO Data)                6148 (   6.00kB)
        m = re.search(r'Total RO\s+Size\s+\(Code \+ RO Data\)\s+(\d+)\s+\(\s*([\d.]+)kB\)', self.text)
        if m:
            result['total_ro'] = int(m.group(1))
            result['total_ro_kb'] = float(m.group(2))

        # Total RW Size (RW Data + ZI Data)              1928 (   1.88kB)
        m = re.search(r'Total RW\s+Size\s+\(RW Data \+ ZI Data\)\s+(\d+)\s+\(\s*([\d.]+)kB\)', self.text)
        if m:
            result['total_rw'] = int(m.group(1))
            result['total_rw_kb'] = float(m.group(2))

        # Total ROM Size (Code + RO Data + RW Data)       6176 (   6.03kB)
        m = re.search(r'Total ROM\s+Size\s+\(Code \+ RO Data \+ RW Data\)\s+(\d+)\s+\(\s*([\d.]+)kB\)', self.text)
        if m:
            result['total_rom'] = int(m.group(1))
            result['total_rom_kb'] = float(m.group(2))

        # Detect chip from max sizes in Memory Map
        # Load Region LR_IROM1 (Base: 0x08000000, Size: 0x00001820, Max: 0x00080000, ABSOLUTE)
        m = re.search(r'LR_IROM1.*?Max:\s*(0x[0-9a-fA-F]+)', self.text)
        if m:
            flash_max = int(m.group(1), 16)
            result['flash_max'] = flash_max
            result['flash_max_kb'] = flash_max // 1024

        # Execution Region RW_IRAM1 (Exec base: 0x20000000, ... Max: 0x00010000, ABSOLUTE)
        m = re.search(r'RW_IRAM1.*?Max:\s*(0x[0-9a-fA-F]+)', self.text)
        if m:
            ram_max = int(m.group(1), 16)
            result['ram_max'] = ram_max
            result['ram_max_kb'] = ram_max // 1024

        return result

    # ---- Image Component Sizes ----

    def _parse_image_component_sizes(self):
        """
        Parse per-file breakdown. Two tables:
        - Object files (user code)
        - Library members (standard lib)
        Returns combined list with a 'group' field.
        """
        files = []

        # Find the "Image component sizes" section
        idx = self.text.find('Image component sizes')
        if idx < 0:
            return files

        section_text = self.text[idx:]

        # Find first table: Code (inc. data)   RO Data    RW Data    ZI Data      Debug   Object Name
        # Example:   880         40          0          0          0       4700   stm32f1xx_hal_gpio.o
        table_start = section_text.find('Code (inc. data)')
        if table_start < 0:
            return files

        # Find the end of this table (before "Library Member Name" or "======")
        lib_start = section_text.find('Library Member Name')
        sep_start = section_text.find('======', table_start)
        table_end = min(lib_start if lib_start > 0 else float('inf'),
                        sep_start if sep_start > 0 else float('inf'))

        table_lines = section_text[table_start:table_end].split('\n')[1:]  # skip header

        obj_pattern = re.compile(
            r'^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(.+\.o)\s*$'
        )

        for line in table_lines:
            line = line.strip()
            if not line or line.startswith('---') or line.startswith('==='):
                continue
            m = obj_pattern.match(line)
            if m:
                files.append({
                    'object': m.group(7).strip(),
                    'code': int(m.group(1)),
                    'code_inc_data': int(m.group(2)),
                    'ro_data': int(m.group(3)),
                    'rw_data': int(m.group(4)),
                    'zi_data': int(m.group(5)),
                    'debug': int(m.group(6)),
                    'total': int(m.group(1)) + int(m.group(3)) + int(m.group(4)) + int(m.group(5)),
                    'group': 'user',
                })

        # Parse library members
        if lib_start > 0:
            lib_section = section_text[lib_start:]
            lib_lines = lib_section.split('\n')[1:]  # skip header
            lib_end = lib_section.find('======')
            lib_pattern = re.compile(
                r'^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(.+)$'
            )
            for line in lib_lines:
                line = line.strip()
                if not line or line.startswith('---') or line.startswith('==='):
                    if line.startswith('---') or line.startswith('==='):
                        break
                    continue
                m = lib_pattern.match(line)
                if m:
                    name = m.group(7).strip()
                    # Skip the "Library Totals" line
                    if 'Totals' in name:
                        break
                    files.append({
                        'object': name,
                        'code': int(m.group(1)),
                        'code_inc_data': int(m.group(2)),
                        'ro_data': int(m.group(3)),
                        'rw_data': int(m.group(4)),
                        'zi_data': int(m.group(5)),
                        'debug': int(m.group(6)),
                        'total': int(m.group(1)) + int(m.group(3)) + int(m.group(4)) + int(m.group(5)),
                        'group': 'library',
                    })

        # Sort: user first, then by code size descending
        files.sort(key=lambda f: (0 if f['group'] == 'user' else 1, -f['code']))
        return files

    # ---- Global Symbols (Functions) ----

    def _parse_global_symbols(self):
        """
        Extract function-sized symbols from Global Symbols table.
        We look for lines like:
            HAL_GPIO_Init    0x08000479   Thumb Code   792  stm32f1xx_hal_gpio.o(i.HAL_GPIO_Init)
        Filter for 'Thumb Code' entries with size > 0.
        """
        functions = []

        # Find "Global Symbols" heading
        idx = self.text.find('\n    Global Symbols\n')
        if idx < 0:
            idx = self.text.find('\nGlobal Symbols\n')
        if idx < 0:
            return functions

        gs_text = self.text[idx:]

        # Find end — either next "======" or end of text
        end_idx = gs_text.find('\n\n=====', gs_text.find('\n', 5))
        if end_idx < 0:
            end_idx = len(gs_text)
        gs_text = gs_text[:end_idx]

        # Pattern: SymbolName  Value  Ov Type  Size  Object(Section)
        # Example lines:
        #   HAL_GPIO_Init                            0x08000479   Thumb Code   792  stm32f1xx_hal_gpio.o(i.HAL_GPIO_Init)
        #   main                                     0x080016d5   Thumb Code   134  main.o(i.main)
        # We skip entries where Size is 0 or not Thumb Code
        symbol_pattern = re.compile(
            r'^\s{4}(\S.*?)\s{20,}(0x[0-9a-fA-F]+)\s+(Thumb Code|Data)\s+(\d+)\s+(.+)'
        )

        # Alternate pattern for shorter names
        alt_pattern = re.compile(
            r'^\s{4}(\S+)\s+(0x[0-9a-fA-F]+)\s+(Thumb Code|Data)\s+(\d+)\s+(.+)'
        )

        for line in gs_text.split('\n'):
            m = alt_pattern.match(line)
            if not m:
                continue

            name = m.group(1).strip()
            addr = m.group(2)
            typ = m.group(3)
            size = int(m.group(4))
            obj = m.group(5).strip()

            if typ == 'Thumb Code' and size > 0:
                # Extract object filename from "xxx.o(section)"
                obj_m = re.match(r'(.+\.o)', obj)
                obj_name = obj_m.group(1) if obj_m else obj

                functions.append({
                    'name': name,
                    'addr': addr,
                    'size': size,
                    'object': obj_name,
                })

        # Remove duplicates by (name, addr) — some symbols appear twice
        seen = set()
        unique = []
        for f in functions:
            key = (f['name'], f['addr'])
            if key not in seen:
                seen.add(key)
                unique.append(f)

        # Sort by size descending
        unique.sort(key=lambda f: -f['size'])
        return unique

    # ---- Memory Map ----

    def _parse_memory_map(self):
        """
        Parse the Memory Map of the image section.
        Returns flash and RAM region info with section details.
        """
        result = {'flash_region': None, 'ram_region': None}

        idx = self.text.find('Memory Map of the image')
        if idx < 0:
            return result

        mm_text = self.text[idx:]
        end_idx = mm_text.find('Image component sizes')
        if end_idx > 0:
            mm_text = mm_text[:end_idx]

        # Parse Flash region (ER_IROM1)
        # Execution Region ER_IROM1 (Exec base: 0x08000000, Load base: 0x08000000, Size: 0x00001804, Max: 0x00080000, ABSOLUTE)
        flash_header = re.search(
            r'Execution Region (ER_\S+)\s+\(Exec base: (0x[0-9a-fA-F]+), Load base: (0x[0-9a-fA-F]+), Size: (0x[0-9a-fA-F]+), Max: (0x[0-9a-fA-F]+)',
            mm_text
        )
        flash_sections = []
        if flash_header:
            # Find the table after this header
            header_end = flash_header.end()
            # Next line is table header, then data lines
            table_text = mm_text[header_end:]
            flash_sections = self._parse_memory_sections(table_text)

        # Parse RAM region (RW_IRAM1)
        ram_header = re.search(
            r'Execution Region (RW_\S+)\s+\(Exec base: (0x[0-9a-fA-F]+), Load base: (0x[0-9a-fA-F]+), Size: (0x[0-9a-fA-F]+), Max: (0x[0-9a-fA-F]+)',
            mm_text
        )
        ram_sections = []
        if ram_header:
            header_end = ram_header.end()
            table_text = mm_text[header_end:]
            ram_sections = self._parse_memory_sections(table_text)

        if flash_header:
            result['flash_region'] = {
                'name': flash_header.group(1),
                'base': flash_header.group(2),
                'size': flash_header.group(4),
                'max': flash_header.group(5),
                'base_int': int(flash_header.group(2), 16),
                'size_int': int(flash_header.group(4), 16),
                'max_int': int(flash_header.group(5), 16),
                'sections': flash_sections,
            }

        if ram_header:
            result['ram_region'] = {
                'name': ram_header.group(1),
                'base': ram_header.group(2),
                'size': ram_header.group(4),
                'max': ram_header.group(5),
                'base_int': int(ram_header.group(2), 16),
                'size_int': int(ram_header.group(4), 16),
                'max_int': int(ram_header.group(5), 16),
                'sections': ram_sections,
            }

        return result

    def _parse_memory_sections(self, table_text):
        """
        Parse section table lines like:
            0x08000000   0x08000000   0x00000130   Data   RO    3    RESET    startup_stm32f103xe.o
        Stop at blank line or next "Execution Region".
        """
        sections = []
        section_pattern = re.compile(
            r'^\s*(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(\S+)\s+(\S+)\s+\S+\s+(.+\.o)\s*$'
        )
        alt_section_pattern = re.compile(
            r'^\s*(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(\S+)\s+(\S+)\s+\S+\s+\S+\s+(.+)$'
        )

        for line in table_text.split('\n'):
            line = line.strip()
            if not line:
                continue
            # Stop at next region or separator
            if line.startswith('Execution Region') or line.startswith('====='):
                break

            m = section_pattern.match(line)
            if m:
                sections.append({
                    'addr': m.group(1),
                    'load_addr': m.group(2),
                    'size': m.group(3),
                    'size_int': int(m.group(3), 16),
                    'type': m.group(4),
                    'attr': m.group(5),
                    'name': m.group(6).strip() if len(m.groups()) >= 7 else '',
                })
        return sections

    # ---- Removed Sections ----

    def _parse_removed_sections(self):
        """
        Parse "Removing Unused input sections" to find dead code.
        Collects entries like: Removing stm32f1xx_hal_dma.o(i.HAL_DMA_PollForTransfer), (1620 bytes).
        """
        idx = self.text.find('Removing Unused input sections')
        if idx < 0:
            return {'total_removed': 0, 'unused_count': 0, 'entries': []}

        section_text = self.text[idx:]
        end_idx = section_text.find('Image Symbol Table')
        if end_idx > 0:
            section_text = section_text[:end_idx]

        entries = []
        pattern = re.compile(
            r'Removing\s+(.+\.o)\((.*?)\),\s*\((\d+)\s*bytes?\)'
        )

        for line in section_text.split('\n'):
            m = pattern.search(line)
            if m:
                obj = m.group(1)
                section = m.group(2)
                size = int(m.group(3))

                # Extract function name from section like "i.HAL_DMA_PollForTransfer"
                func_name = section.replace('i.', '') if section.startswith('i.') else section

                entries.append({
                    'object': obj,
                    'section': section,
                    'function': func_name,
                    'size': size,
                })

        # Count: find "N unused section(s) (total X bytes) removed"
        total_m = re.search(r'(\d+)\s+unused section.*?total\s+(\d+)\s+bytes', section_text)
        total_removed = int(total_m.group(2)) if total_m else sum(e['size'] for e in entries)
        unused_count = int(total_m.group(1)) if total_m else len(entries)

        # Sort by size descending
        entries.sort(key=lambda e: -e['size'])

        return {
            'total_removed': total_removed,
            'unused_count': unused_count,
            'entries': entries,
        }


# =============================================================================
#  HTM File Parser (for stack info)
# =============================================================================

def parse_htm(filepath):
    """Extract stack-related info from Keil build .htm file."""
    if not filepath or not os.path.exists(filepath):
        return None

    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        text = f.read()

    result = {
        'max_stack_depth': 0,
        'max_depth_chain': '',
        'functions_without_stack': [],
    }

    # Maximum Stack Usage = 152 bytes
    m = re.search(r'Maximum Stack Usage\s*=\s*(\d+)\s*bytes', text)
    if m:
        result['max_stack_depth'] = int(m.group(1))

    # Call chain for Maximum Stack Depth:
    # __rt_entry_main &rArr; main &rArr; ...
    m = re.search(r'Call chain for Maximum Stack Depth:</H3>\s*\n\s*(.*)', text)
    if m:
        chain = m.group(1).strip()
        chain = re.sub(r'&rArr;', '→', chain)
        chain = re.sub(r'<[^>]+>', '', chain)
        result['max_depth_chain'] = chain.strip()

    # Functions with no stack information
    fns_match = re.search(r'Functions with no stack information</H3>\s*\n(.*?)</UL>', text, re.DOTALL)
    if fns_match:
        names = re.findall(r'<LI>(.*?)</LI>', fns_match.group(1))
        result['functions_without_stack'] = [re.sub(r'<[^>]+>', '', n).strip() for n in names]

    return result


# =============================================================================
#  HTML Template
# =============================================================================

HTML_TEMPLATE = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>STM32 Memory Dashboard</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js">
</script>
<style>
/* ===== Reset & Base ===== */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

:root {
  --bg: #f0f2f5;
  --card-bg: #ffffff;
  --text: #1a1a2e;
  --text-secondary: #6b7280;
  --accent: #002052;
  --accent-light: #e8edf5;
  --green: #10b981;
  --yellow: #f59e0b;
  --red: #ef4444;
  --blue: #3b82f6;
  --border: #e5e7eb;
  --shadow: 0 1px 3px rgba(0,0,0,.08), 0 1px 2px rgba(0,0,0,.06);
  --shadow-lg: 0 4px 6px rgba(0,0,0,.07), 0 2px 4px rgba(0,0,0,.06);
  --radius: 10px;
}

body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
    "Helvetica Neue", Arial, "Noto Sans SC", sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.6;
  min-height: 100vh;
}

/* ===== Header ===== */
.header {
  background: linear-gradient(135deg, #002052 0%, #003380 100%);
  color: #fff;
  padding: 24px 32px;
  text-align: center;
}
.header h1 { font-size: 1.6rem; font-weight: 700; margin-bottom: 4px; }
.header .subtitle { font-size: .88rem; opacity: .8; }

/* ===== Container ===== */
.container { max-width: 1280px; margin: 0 auto; padding: 20px 24px; }

/* ===== Summary Cards ===== */
.summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 16px; margin-bottom: 24px; }
.summary .card {
  background: var(--card-bg); border-radius: var(--radius);
  padding: 20px 24px; box-shadow: var(--shadow);
  display: flex; flex-direction: column; align-items: center;
  transition: transform .15s, box-shadow .15s;
}
.summary .card:hover { transform: translateY(-2px); box-shadow: var(--shadow-lg); }
.card .label { font-size: .82rem; color: var(--text-secondary);
  text-transform: uppercase; letter-spacing: .5px; margin-bottom: 4px; }
.card .value { font-size: 1.8rem; font-weight: 700; color: var(--accent); }
.card .pct { font-size: .82rem; margin-top: 4px; }
.card .pct.green { color: var(--green); }
.card .pct.yellow { color: var(--yellow); }
.card .pct.red { color: var(--red); }

/* tooltip for stack chain */
.has-tooltip { cursor: help; border-bottom: 1px dashed var(--text-secondary); }
.has-tooltip:hover .tooltip-text { display: block; }
.tooltip-text {
  display: none; position: absolute; background: #1f2937; color: #fff;
  padding: 8px 12px; border-radius: 6px; font-size: .78rem; max-width: 420px;
  white-space: normal; line-height: 1.5; z-index: 100;
  margin-top: 4px; word-break: break-all;
}

/* ===== Chart Row ===== */
.charts { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px; }
.charts .chart-card {
  background: var(--card-bg); border-radius: var(--radius);
  padding: 20px; box-shadow: var(--shadow);
}
.charts .chart-card h3 { font-size: .95rem; margin-bottom: 12px; color: var(--accent); }
.charts .chart-wrap { position: relative; width: 100%; }
.charts .chart-wrap canvas { max-height: 350px; }

/* ===== Memory Bars ===== */
.membar-section { margin-bottom: 24px; }
.membar-card {
  background: var(--card-bg); border-radius: var(--radius);
  padding: 20px; box-shadow: var(--shadow);
}
.membar-card h3 { font-size: .95rem; margin-bottom: 16px; color: var(--accent); }
.memory-bar { margin-bottom: 20px; }
.memory-bar .bar-label { display: flex; justify-content: space-between;
  font-size: .82rem; margin-bottom: 6px; }
.memory-bar .bar-label .used { font-weight: 600; }
.memory-bar .bar-track {
  height: 28px; background: #f3f4f6; border-radius: 6px; overflow: hidden;
  display: flex; position: relative;
}
.memory-bar .bar-segment { height: 100%; transition: width .3s; position: relative; }
.memory-bar .bar-segment:hover { filter: brightness(.9); }
.bar-legend { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 8px; }
.bar-legend span { display: flex; align-items: center; gap: 4px; font-size: .75rem; }
.bar-legend .swatch { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }

/* ===== Tables ===== */
.table-section { margin-bottom: 24px; }
.table-card {
  background: var(--card-bg); border-radius: var(--radius);
  padding: 20px; box-shadow: var(--shadow); overflow: hidden;
}
.table-card h3 { font-size: .95rem; margin-bottom: 12px; color: var(--accent); }
.table-toolbar { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
.table-toolbar input {
  flex: 1; min-width: 200px; padding: 8px 12px; border: 1px solid var(--border);
  border-radius: 6px; font-size: .85rem; outline: none;
}
.table-toolbar input:focus { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-light); }
.table-toolbar select, .table-toolbar button {
  padding: 8px 12px; border: 1px solid var(--border); border-radius: 6px;
  font-size: .85rem; background: #fff; cursor: pointer;
}

table { width: 100%; border-collapse: collapse; font-size: .84rem; }
th { background: #f9fafb; padding: 10px 12px; text-align: left; font-weight: 600;
  color: var(--text-secondary); border-bottom: 2px solid var(--border);
  cursor: pointer; user-select: none; white-space: nowrap; }
th:hover { color: var(--accent); }
th .sort-arrow { font-size: .7rem; margin-left: 4px; }
th.num { text-align: right; }
td { padding: 8px 12px; border-bottom: 1px solid var(--border); }
tr:hover td { background: #f9fafb; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
td.mono { font-family: "SF Mono", "Fira Code", "Consolas", monospace; font-size: .8rem; }
.size-bar { display: inline-block; height: 6px; border-radius: 3px;
  background: var(--accent-light); vertical-align: middle; margin-left: 8px; }
.size-bar .fill { height: 100%; border-radius: 3px; background: var(--accent); }

.group-toggle { margin-bottom: 8px; }
.group-toggle button {
  padding: 6px 14px; border: 1px solid var(--border); border-radius: 20px;
  font-size: .8rem; cursor: pointer; background: #fff; margin-right: 4px;
  transition: all .15s;
}
.group-toggle button.active { background: var(--accent); color: #fff; border-color: var(--accent); }

.fn-big { color: var(--red); font-weight: 600; }
.fn-med  { color: var(--yellow); font-weight: 600; }

/* ===== Footer ===== */
.footer { text-align: center; padding: 24px; color: var(--text-secondary);
  font-size: .78rem; }

/* ===== Responsive ===== */
@media (max-width: 768px) {
  .charts { grid-template-columns: 1fr; }
  .summary { grid-template-columns: repeat(2, 1fr); }
  .header h1 { font-size: 1.3rem; }
  table { font-size: .76rem; }
  th, td { padding: 6px 8px; }
}

@media print {
  body { background: #fff; }
  .header { background: var(--accent) !important; -webkit-print-color-adjust: exact; }
}
</style>
</head>
<body>

<div class="header">
  <h1>🎯 STM32 Memory Dashboard</h1>
  <div class="subtitle">
    Project: <span id="project-name"></span> ·
    MCU: STM32F103ZE ·
    Flash: <span id="flash-kb"></span>KB ·
    RAM: <span id="ram-kb"></span>KB
  </div>
</div>

<div class="container">

  <!-- Summary Cards -->
  <div class="summary">
    <div class="card">
      <span class="label">📦 ROM 总占用</span>
      <span class="value" id="card-rom"></span>
      <span class="pct" id="card-rom-pct"></span>
    </div>
    <div class="card">
      <span class="label">💾 RAM 总占用</span>
      <span class="value" id="card-ram"></span>
      <span class="pct" id="card-ram-pct"></span>
    </div>
    <div class="card" style="position:relative">
      <span class="label">📚 最大栈深度</span>
      <span class="value" id="card-stack"></span>
      <span class="pct has-tooltip" style="font-size:.75rem;margin-top:4px">
        查看调用链
        <span class="tooltip-text" id="stack-chain"></span>
      </span>
    </div>
    <div class="card">
      <span class="label">⚡ Flash 使用率</span>
      <span class="value" id="card-flash-pct"></span>
      <span class="pct" id="card-flash-bar"></span>
    </div>
  </div>

  <!-- Charts Row -->
  <div class="charts">
    <div class="chart-card">
      <h3>📊 各模块内存占比</h3>
      <div class="chart-wrap"><canvas id="pieChart"></canvas></div>
    </div>
    <div class="chart-card">
      <h3>🏆 函数代码大小 Top 15</h3>
      <div class="chart-wrap"><canvas id="barChart"></canvas></div>
    </div>
  </div>

  <!-- Memory Map Visualization -->
  <div class="membar-section">
    <div class="membar-card">
      <h3>📐 内存布局可视化</h3>
      <div id="flash-bar" class="memory-bar"></div>
      <div id="ram-bar" class="memory-bar"></div>
    </div>
  </div>

  <!-- File Details Table -->
  <div class="table-section">
    <div class="table-card">
      <h3>📋 文件内存详情</h3>
      <div class="group-toggle" id="group-btns"></div>
      <div class="table-toolbar">
        <input type="text" id="file-search" placeholder="🔍 搜索文件名...">
      </div>
      <div style="overflow-x:auto"><table id="file-table"></table></div>
    </div>
  </div>

  <!-- Function Details Table -->
  <div class="table-section">
    <div class="table-card">
      <h3>🔍 函数大小详情 <span style="font-weight:400;font-size:.8rem;color:var(--text-secondary)" id="fn-count"></span></h3>
      <div class="table-toolbar">
        <input type="text" id="fn-search" placeholder="🔍 搜索函数名...">
        <select id="fn-sort">
          <option value="size-desc">按大小 ↓</option>
          <option value="size-asc">按大小 ↑</option>
          <option value="name">按名称</option>
          <option value="file">按文件</option>
        </select>
      </div>
      <div style="overflow-x:auto"><table id="fn-table"></table></div>
    </div>
  </div>

  <div class="footer">
    Generated by STM32 Memory Map Visualizer · Chart.js · All data from ARM Linker .map
  </div>

</div>

<!-- ===== Inline Data (injected by Python) ===== -->
<script>
const DATA = {{DATA_JSON}};
</script>

<script>
// ===== Utility Functions =====
function fmtBytes(bytes) {
  if (bytes >= 1024) return (bytes / 1024).toFixed(2) + ' KB';
  return bytes.toLocaleString() + ' B';
}
function hexToInt(h) { return parseInt(h, 16); }

// ===== Set Header Info =====
(function initHeader() {
  const t = DATA.totals;
  document.getElementById('project-name').textContent =
    (DATA.filename || 'STM32 Project');
  document.getElementById('flash-kb').textContent = t.flash_max_kb;
  document.getElementById('ram-kb').textContent = t.ram_max_kb;
})();

// ===== Summary Cards =====
(function initCards() {
  const t = DATA.totals;
  document.getElementById('card-rom').textContent = fmtBytes(t.total_rom);
  document.getElementById('card-ram').textContent = fmtBytes(t.total_rw);

  const flashPct = (t.total_rom / t.flash_max * 100);
  const ramPct = (t.total_rw / t.ram_max * 100);

  const romPctEl = document.getElementById('card-rom-pct');
  romPctEl.textContent = flashPct.toFixed(2) + '% of ' + t.flash_max_kb + 'KB Flash';
  romPctEl.className = 'pct ' + (flashPct < 50 ? 'green' : flashPct < 80 ? 'yellow' : 'red');

  const ramPctEl = document.getElementById('card-ram-pct');
  ramPctEl.textContent = ramPct.toFixed(2) + '% of ' + t.ram_max_kb + 'KB RAM';
  ramPctEl.className = 'pct ' + (ramPct < 50 ? 'green' : ramPct < 80 ? 'yellow' : 'red');

  const flashPctEl = document.getElementById('card-flash-pct');
  flashPctEl.textContent = flashPct.toFixed(2) + '%';
  flashPctEl.className = 'pct ' + (flashPct < 50 ? 'green' : flashPct < 80 ? 'yellow' : 'red');

  const barEl = document.getElementById('card-flash-bar');
  const blocks = 20;
  const filled = Math.round(flashPct / 100 * blocks);
  barEl.innerHTML = '█'.repeat(filled) + '░'.repeat(blocks - filled);
  barEl.style.fontSize = '.75rem';
  barEl.style.letterSpacing = '-1px';

  // Stack
  const stack = DATA.stack || {};
  document.getElementById('card-stack').textContent =
    stack.max_stack_depth ? stack.max_stack_depth + ' B' : 'N/A';
  document.getElementById('stack-chain').textContent =
    stack.max_depth_chain || 'No data';
  if (!stack.max_depth_chain) {
    document.querySelector('.has-tooltip').style.display = 'none';
  }
})();

// ===== Pie Chart =====
(function initPie() {
  const files = DATA.files.filter(f => f.group === 'user');
  // Group small ones (< 2% of total user code)
  const totalCode = files.reduce((s, f) => s + f.total, 0);
  const threshold = totalCode * 0.02;
  let others = files.filter(f => f.total < threshold);
  let main = files.filter(f => f.total >= threshold);

  // Sort by total descending
  main.sort((a, b) => b.total - a.total);
  const otherSum = others.reduce((s, f) => s + f.total, 0);

  const labels = main.map(f => f.object.replace('.o', ''));
  const values = main.map(f => f.total);
  if (otherSum > 0) { labels.push('Other'); values.push(otherSum); }

  const colors = [
    '#002052','#2563eb','#7c3aed','#db2777','#ea580c','#16a34a',
    '#0891b2','#ca8a04','#9333ea','#dc2626','#059669','#4f46e5',
    '#b45309','#0d9488','#be185d','#1d4ed8'
  ];

  new Chart(document.getElementById('pieChart'), {
    type: 'doughnut',
    data: {
      labels: labels,
      datasets: [{
        data: values,
        backgroundColor: colors.slice(0, labels.length),
        borderWidth: 2,
        borderColor: '#fff',
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: true,
      plugins: {
        legend: {
          position: 'right',
          labels: { padding: 16, usePointStyle: true, font: { size: 11 } }
        },
        tooltip: {
          callbacks: {
            label: function(ctx) {
              const pct = (ctx.raw / totalCode * 100).toFixed(1);
              return ' ' + fmtBytes(ctx.raw) + ' (' + pct + '%)';
            }
          }
        }
      }
    }
  });
})();

// ===== Bar Chart =====
(function initBar() {
  const topFns = DATA.functions.slice(0, 15);
  const labels = topFns.map(f => f.name);
  const sizes = topFns.map(f => f.size);

  new Chart(document.getElementById('barChart'), {
    type: 'bar',
    data: {
      labels: labels,
      datasets: [{
        label: 'Code Size (bytes)',
        data: sizes,
        backgroundColor: sizes.map((_, i) => {
          const hue = 215 + (i * 17) % 50;
          return 'hsl(' + hue + ', 70%, 45%)';
        }),
        borderRadius: 4,
      }]
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: true,
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: ctx => ' ' + fmtBytes(ctx.raw) } }
      },
      scales: {
        x: {
          ticks: { callback: v => fmtBytes(v), font: { size: 10 } },
          grid: { color: '#f3f4f6' }
        },
        y: {
          ticks: { font: { size: 10 } }
        }
      }
    }
  });
})();

// ===== Memory Map Bars =====
(function initMemBars() {
  const mm = DATA.memory_map;

  // Color palette for sections
  const sectionColors = {
    '.text': '#2563eb', 'RESET': '#1d4ed8', '!!!main': '#3b82f6',
    '!!handler': '#60a5fa', '.ARM.Collect': '#93c5fd',
    '.constdata': '#7c3aed', 'Region$$Table': '#a78bfa',
    'i.': '#0891b2',
    '.data': '#ea580c', '.bss': '#f59e0b',
    'HEAP': '#ef4444', 'STACK': '#dc2626',
  };
  function getColor(name) {
    for (const [k, v] of Object.entries(sectionColors)) {
      if (name.includes(k)) return v;
    }
    return '#6b7280';
  }

  function renderBar(region, containerId, label) {
    if (!region) return;
    const container = document.getElementById(containerId);
    const used = region.size_int;
    const max = region.max_int;
    const free = max - used;
    const pct = (used / max * 100).toFixed(2);

    // Group small sections for display
    const displaySections = [];
    let otherSize = 0;
    region.sections.forEach(s => {
      const p = s.size_int / max * 100;
      if (p > 0.5) {
        displaySections.push(s);
      } else {
        otherSize += s.size_int;
      }
    });
    if (otherSize > 0) {
      displaySections.push({name: 'Others', size_int: otherSize});
    }

    let html = '<div class="bar-label"><span>' + label + ' · Used: ' +
      fmtBytes(used) + ' / ' + fmtBytes(max) + '</span>' +
      '<span class="used">' + pct + '%</span></div>';
    html += '<div class="bar-track">';
    displaySections.forEach(s => {
      const w = (s.size_int / max * 100).toFixed(2);
      const c = getColor(s.name);
      html += '<div class="bar-segment" style="width:' + w + '%;background:' + c +
        '" title="' + s.name + ': ' + fmtBytes(s.size_int) + '"></div>';
    });
    html += '<div class="bar-segment" style="flex:1;background:#f3f4f6" title="Free: ' +
      fmtBytes(free) + '"></div>';
    html += '</div>';

    // Legend
    html += '<div class="bar-legend">';
    displaySections.forEach(s => {
      html += '<span><span class="swatch" style="background:' + getColor(s.name) +
        '"></span>' + s.name + ' ' + fmtBytes(s.size_int) + '</span>';
    });
    html += '<span><span class="swatch" style="background:#f3f4f6;border:1px solid #ddd"></span>Free ' + fmtBytes(free) + '</span>';
    html += '</div>';

    container.innerHTML = html;
  }

  renderBar(mm.flash_region, 'flash-bar', '📦 Flash (0x08000000)');
  renderBar(mm.ram_region, 'ram-bar', '💾 RAM (0x20000000)');
})();

// ===== File Table =====
(function initFileTable() {
  const allFiles = DATA.files;
  let currentGroup = 'all';
  let sortCol = 'code';
  let sortDir = 'desc';

  function renderTable(filterText) {
    filterText = (filterText || '').toLowerCase();
    let filtered = allFiles.filter(f => {
      if (currentGroup === 'user') return f.group === 'user';
      if (currentGroup === 'library') return f.group === 'library';
      return true;
    });
    if (filterText) {
      filtered = filtered.filter(f => f.object.toLowerCase().includes(filterText));
    }

    // Sort
    filtered.sort((a, b) => {
      let va = a[sortCol] || 0, vb = b[sortCol] || 0;
      if (typeof va === 'string') { va = va.toLowerCase(); vb = vb.toLowerCase(); }
      const cmp = va > vb ? 1 : va < vb ? -1 : 0;
      return sortDir === 'asc' ? cmp : -cmp;
    });

    const maxTotal = Math.max(...filtered.map(f => f.total), 1);
    const tbody = filtered.map(f => {
      const barW = (f.total / maxTotal * 100).toFixed(1);
      return '<tr>' +
        '<td>' + f.object + '</td>' +
        '<td class="num">' + f.code.toLocaleString() + '</td>' +
        '<td class="num">' + f.ro_data.toLocaleString() + '</td>' +
        '<td class="num">' + f.rw_data.toLocaleString() + '</td>' +
        '<td class="num">' + f.zi_data.toLocaleString() + '</td>' +
        '<td class="num">' + f.debug.toLocaleString() + '</td>' +
        '<td class="num">' + fmtBytes(f.total) +
          '<span class="size-bar" style="width:60px"><span class="fill" style="width:' + barW + '%"></span></span>' +
        '</td>' +
        '</tr>';
    }).join('');

    const totalCode = filtered.reduce((s, f) => s + f.code, 0);
    const totalRO = filtered.reduce((s, f) => s + f.ro_data, 0);
    const totalRW = filtered.reduce((s, f) => s + f.rw_data, 0);
    const totalZI = filtered.reduce((s, f) => s + f.zi_data, 0);
    const totalAll = filtered.reduce((s, f) => s + f.total, 0);

    document.getElementById('file-table').innerHTML =
      '<thead><tr>' +
      '<th data-col="object">Source File <span class="sort-arrow"></span></th>' +
      '<th data-col="code" class="num">Code <span class="sort-arrow"></span></th>' +
      '<th data-col="ro_data" class="num">RO Data <span class="sort-arrow"></span></th>' +
      '<th data-col="rw_data" class="num">RW Data <span class="sort-arrow"></span></th>' +
      '<th data-col="zi_data" class="num">ZI Data <span class="sort-arrow"></span></th>' +
      '<th data-col="debug" class="num">Debug <span class="sort-arrow"></span></th>' +
      '<th data-col="total" class="num">Total <span class="sort-arrow">▼</span></th>' +
      '</tr></thead><tbody>' + tbody +
      '<tfoot><tr style="font-weight:700;background:#f9fafb">' +
      '<td>Total (' + filtered.length + ' files)</td>' +
      '<td class="num">' + totalCode.toLocaleString() + '</td>' +
      '<td class="num">' + totalRO.toLocaleString() + '</td>' +
      '<td class="num">' + totalRW.toLocaleString() + '</td>' +
      '<td class="num">' + totalZI.toLocaleString() + '</td>' +
      '<td class="num">—</td>' +
      '<td class="num">' + fmtBytes(totalAll) + '</td>' +
      '</tr></tfoot>';
  }

  function setSort(col) {
    if (sortCol === col) { sortDir = sortDir === 'desc' ? 'asc' : 'desc'; }
    else { sortCol = col; sortDir = 'desc'; }
    renderTable(document.getElementById('file-search').value);
  }

  // Group toggle
  const groupBtns = document.getElementById('group-btns');
  groupBtns.innerHTML =
    '<button class="active" data-g="all">全部</button>' +
    '<button data-g="user">用户代码</button>' +
    '<button data-g="library">标准库</button>';
  groupBtns.addEventListener('click', function(e) {
    if (e.target.tagName === 'BUTTON') {
      currentGroup = e.target.dataset.g;
      groupBtns.querySelectorAll('button').forEach(b => b.classList.remove('active'));
      e.target.classList.add('active');
      renderTable(document.getElementById('file-search').value);
    }
  });

  // Search
  document.getElementById('file-search').addEventListener('input', function() {
    renderTable(this.value);
  });

  // Sort on header click
  document.getElementById('file-table').addEventListener('click', function(e) {
    const th = e.target.closest('th');
    if (th && th.dataset.col) setSort(th.dataset.col);
  });

  renderTable('');
})();

// ===== Function Table =====
(function initFnTable() {
  let allFns = DATA.functions;
  let sortMode = 'size-desc';

  document.getElementById('fn-count').textContent =
    '(' + allFns.length + ' functions)';

  function renderTable(filterText) {
    filterText = (filterText || '').toLowerCase();
    let filtered = allFns;
    if (filterText) {
      filtered = filtered.filter(f =>
        f.name.toLowerCase().includes(filterText) ||
        f.object.toLowerCase().includes(filterText)
      );
    }

    // Sort
    if (sortMode === 'size-desc') filtered.sort((a, b) => b.size - a.size);
    else if (sortMode === 'size-asc') filtered.sort((a, b) => a.size - b.size);
    else if (sortMode === 'name') filtered.sort((a, b) => a.name.localeCompare(b.name));
    else if (sortMode === 'file') filtered.sort((a, b) => a.object.localeCompare(b.object) || b.size - a.size);

    const render = filtered.slice(0, 200).map(f => {
      let cls = '';
      if (f.size > 500) cls = 'fn-big';
      else if (f.size > 200) cls = 'fn-med';
      return '<tr>' +
        '<td class="' + cls + '">' + f.name + '</td>' +
        '<td class="num ' + cls + '">' + f.size.toLocaleString() + '</td>' +
        '<td class="mono">' + f.addr + '</td>' +
        '<td>' + f.object + '</td>' +
        '</tr>';
    }).join('');

    let note = '';
    if (filtered.length > 200) {
      note = '<tr><td colspan="4" style="text-align:center;color:var(--text-secondary)">Showing first 200 of ' + filtered.length + ' functions. Use search to narrow down.</td></tr>';
    }

    document.getElementById('fn-table').innerHTML =
      '<thead><tr>' +
      '<th>Function Name</th>' +
      '<th class="num">Size (Bytes)</th>' +
      '<th>Address</th>' +
      '<th>Source File</th>' +
      '</tr></thead><tbody>' + render + note + '</tbody>';
  }

  document.getElementById('fn-search').addEventListener('input', function() {
    renderTable(this.value);
  });
  document.getElementById('fn-sort').addEventListener('change', function() {
    sortMode = this.value;
    renderTable(document.getElementById('fn-search').value);
  });

  renderTable('');
})();
</script>

</body>
</html>'''


# =============================================================================
#  Generator
# =============================================================================

def generate(input_map, input_htm=None, output_path=None):
    """Main entry: parse files and generate HTML dashboard."""

    # Read .map file
    if not os.path.exists(input_map):
        print(f"Error: .map file not found: {input_map}")
        sys.exit(1)

    with open(input_map, 'r', encoding='utf-8', errors='ignore') as f:
        map_text = f.read()

    # Parse .map
    parser = MapParser(map_text)
    data = parser.parse()

    # Add filename
    data['filename'] = os.path.basename(input_map).replace('.map', '')

    # Parse .htm for stack info
    if input_htm and os.path.exists(input_htm):
        data['stack'] = parse_htm(input_htm)
    else:
        data['stack'] = {'max_stack_depth': 0, 'max_depth_chain': '', 'functions_without_stack': []}

    # Determine output path
    if not output_path:
        base = os.path.splitext(os.path.basename(input_map))[0]
        output_path = base + '_dashboard.html'

    # Ensure output directory exists
    out_dir = os.path.dirname(output_path)
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir)

    # Inject data into template
    json_data = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    html = HTML_TEMPLATE.replace('{{DATA_JSON}}', json_data)

    # Write output
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)

    # Verbose output
    totals = data['totals']
    files = data['files']
    functions = data['functions']
    n_user = len([f for f in files if f['group'] == 'user'])
    n_lib = len([f for f in files if f['group'] == 'library'])

    print(f"✅ Dashboard generated: {output_path}")
    print()
    print(f"📦 ROM: {fmt(totals['total_rom'])} ({totals['total_rom_kb']:.2f} KB) "
          f"— {totals['total_rom'] / totals['flash_max'] * 100:.1f}% of {totals['flash_max_kb']}KB Flash")
    print(f"💾 RAM: {fmt(totals['total_rw'])} ({totals['total_rw_kb']:.2f} KB) "
          f"— {totals['total_rw'] / totals['ram_max'] * 100:.1f}% of {totals['ram_max_kb']}KB RAM")
    print(f"📁 {n_user} user files + {n_lib} library files")
    print(f"🔧 {len(functions)} functions extracted")

    if data['stack'] and data['stack'].get('max_stack_depth'):
        print(f"📚 Max stack depth: {data['stack']['max_stack_depth']} B")

    removed = data.get('removed', {})
    if removed.get('total_removed'):
        print(f"🗑️  {removed['unused_count']} unused sections removed "
              f"({fmt(removed['total_removed'])} saved)")

    print()
    print(f"👉 Open {output_path} in your browser to view the dashboard.")
    return output_path


def fmt(n):
    if n >= 1024:
        return f"{n} B ({n / 1024:.2f} KB)"
    return f"{n} B"


# =============================================================================
#  GUI Mode (tkinter)
# =============================================================================

def gui_mode():
    """Launch graphical file picker and generate dashboard."""
    try:
        import tkinter as tk
        from tkinter import ttk, filedialog, messagebox
    except ImportError as e:
        print("=" * 60)
        print("  GUI mode requires tkinter (Python GUI toolkit).")
        print("  It's not available in this environment.")
        print()
        print("  On Linux, install it with:")
        print("    sudo apt install python3-tk    (Debian/Ubuntu)")
        print("    sudo yum install python3-tkinter (Fedora/RHEL)")
        print()
        print("  Use CLI mode instead:")
        print("    python3 parse_map.py file.map")
        print("=" * 60)
        sys.exit(1)

    root = tk.Tk()
    root.title("STM32 Memory Map Visualizer")
    root.geometry("620x400")
    root.resizable(True, True)
    root.configure(bg='#f0f2f5')

    # --- Style ---
    style = ttk.Style()
    style.theme_use('clam')
    style.configure('Title.TLabel', font=('Segoe UI', 16, 'bold'),
                    foreground='#002052', background='#f0f2f5')
    style.configure('Card.TFrame', background='#ffffff', relief='solid', borderwidth=1)
    style.configure('TButton', font=('Segoe UI', 10), padding=6)
    style.configure('Generate.TButton', font=('Segoe UI', 12, 'bold'),
                    background='#002052', foreground='white', padding=12)
    style.map('Generate.TButton',
              background=[('active', '#003380'), ('!active', '#002052')])

    # --- Variables ---
    map_path = tk.StringVar()
    htm_path = tk.StringVar()
    output_path = tk.StringVar()
    status_text = tk.StringVar(value="Ready. Select a .map file to begin.")

    # --- Last directory persistence ---
    config_file = os.path.expanduser('~/.stm32memviz.json')
    last_dir = os.path.expanduser('~')

    def load_last_dir():
        nonlocal last_dir
        try:
            if os.path.exists(config_file):
                with open(config_file) as f:
                    cfg = json.load(f)
                    d = cfg.get('last_dir', '')
                    if os.path.isdir(d):
                        last_dir = d
        except Exception:
            pass

    def save_last_dir(d):
        try:
            with open(config_file, 'w') as f:
                json.dump({'last_dir': d}, f)
        except Exception:
            pass

    load_last_dir()

    # --- Callbacks ---
    def browse_map():
        nonlocal last_dir
        path = filedialog.askopenfilename(
            title="Select .map file",
            filetypes=[("Map files", "*.map"), ("All files", "*.*")],
            initialdir=last_dir
        )
        if path:
            map_path.set(path)
            last_dir = os.path.dirname(path)
            save_last_dir(last_dir)
            # Auto-fill output path
            base = os.path.splitext(path)[0]
            out_dir = os.path.join(os.path.dirname(path), 'dashboard')
            auto_out = os.path.join(out_dir, os.path.basename(base) + '_dashboard.html')
            output_path.set(auto_out)
            # Auto-detect .htm
            htm_candidate = os.path.splitext(path)[0] + '.htm'
            if os.path.exists(htm_candidate):
                htm_path.set(htm_candidate)
            update_status()

    def browse_htm():
        nonlocal last_dir
        path = filedialog.askopenfilename(
            title="Select .htm build info file (optional)",
            filetypes=[("HTML files", "*.htm"), ("HTML files", "*.html"), ("All files", "*.*")],
            initialdir=last_dir if map_path.get() else last_dir
        )
        if path:
            htm_path.set(path)
            last_dir = os.path.dirname(path)
            save_last_dir(last_dir)

    def browse_output():
        nonlocal last_dir
        path = filedialog.asksaveasfilename(
            title="Save dashboard as",
            defaultextension=".html",
            filetypes=[("HTML files", "*.html"), ("All files", "*.*")],
            initialdir=os.path.dirname(output_path.get()) if output_path.get() else last_dir,
            initialfile=os.path.basename(output_path.get()) if output_path.get() else 'dashboard.html'
        )
        if path:
            output_path.set(path)
            last_dir = os.path.dirname(path)
            save_last_dir(last_dir)

    def update_status():
        if not map_path.get():
            status_text.set("Select a .map file to begin.")
        elif not os.path.exists(map_path.get()):
            status_text.set("⚠ .map file not found at the selected path.")
        else:
            size = os.path.getsize(map_path.get())
            status_text.set(f"Found .map file ({size:,} bytes). Click Generate to create dashboard.")

    def do_generate():
        mp = map_path.get().strip()
        if not mp:
            messagebox.showwarning("Missing file", "Please select a .map file first.")
            return
        if not os.path.exists(mp):
            messagebox.showerror("File not found", f"Cannot find .map file:\n{mp}")
            return

        hp = htm_path.get().strip() or None
        op = output_path.get().strip() or None

        status_text.set("⏳ Parsing .map file...")
        root.update()

        try:
            result_path = generate(mp, hp, op)
            status_text.set(f"✅ Dashboard saved to: {result_path}")
            # Ask to open
            if messagebox.askyesno("Success", f"Dashboard generated!\n\n{result_path}\n\nOpen in browser now?"):
                webbrowser.open('file://' + os.path.abspath(result_path))
        except Exception as e:
            status_text.set(f"❌ Error: {str(e)}")
            messagebox.showerror("Generation failed", str(e))

    def do_open_folder():
        op = output_path.get().strip()
        if op and os.path.exists(os.path.dirname(op)):
            webbrowser.open(os.path.dirname(op))
        elif op and os.path.exists(op):
            webbrowser.open(op)
        else:
            messagebox.showinfo("Info", "Generate the dashboard first.")

    # --- Build UI ---
    # Title
    title_frame = tk.Frame(root, bg='#f0f2f5')
    title_frame.pack(fill='x', padx=20, pady=(16, 4))
    tk.Label(title_frame, text="🎯 STM32 Memory Map Visualizer",
             font=('Segoe UI', 16, 'bold'), fg='#002052', bg='#f0f2f5').pack(anchor='w')
    tk.Label(title_frame, text="Parse ARM Linker .map files into an interactive HTML dashboard",
             font=('Segoe UI', 9), fg='#6b7280', bg='#f0f2f5').pack(anchor='w')

    # Main form
    form = ttk.Frame(root, style='Card.TFrame')
    form.pack(fill='both', expand=True, padx=20, pady=12, ipadx=8, ipady=8)

    # --- .map file row ---
    row1 = ttk.Frame(form)
    row1.pack(fill='x', padx=12, pady=(14, 6))
    ttk.Label(row1, text="📄 .map file:", font=('Segoe UI', 11)).pack(anchor='w')
    entry_row1 = ttk.Frame(form)
    entry_row1.pack(fill='x', padx=12, pady=(0, 6))
    map_entry = ttk.Entry(entry_row1, textvariable=map_path, font=('Segoe UI', 10))
    map_entry.pack(side='left', fill='x', expand=True, padx=(0, 8))
    ttk.Button(entry_row1, text="Browse...", command=browse_map).pack(side='right')

    # --- .htm file row ---
    row2 = ttk.Frame(form)
    row2.pack(fill='x', padx=12, pady=(10, 6))
    ttk.Label(row2, text="📘 .htm file (optional, for stack info):",
              font=('Segoe UI', 11)).pack(anchor='w')
    entry_row2 = ttk.Frame(form)
    entry_row2.pack(fill='x', padx=12, pady=(0, 6))
    htm_entry = ttk.Entry(entry_row2, textvariable=htm_path, font=('Segoe UI', 10))
    htm_entry.pack(side='left', fill='x', expand=True, padx=(0, 8))
    ttk.Button(entry_row2, text="Browse...", command=browse_htm).pack(side='right')

    # --- Output row ---
    row3 = ttk.Frame(form)
    row3.pack(fill='x', padx=12, pady=(10, 6))
    ttk.Label(row3, text="💾 Output:", font=('Segoe UI', 11)).pack(anchor='w')
    entry_row3 = ttk.Frame(form)
    entry_row3.pack(fill='x', padx=12, pady=(0, 12))
    out_entry = ttk.Entry(entry_row3, textvariable=output_path, font=('Segoe UI', 10))
    out_entry.pack(side='left', fill='x', expand=True, padx=(0, 8))
    ttk.Button(entry_row3, text="Browse...", command=browse_output).pack(side='right')

    # --- Buttons ---
    btn_frame = ttk.Frame(form)
    btn_frame.pack(fill='x', padx=12, pady=(8, 4))
    generate_btn = tk.Button(btn_frame, text="🚀  Generate Dashboard",
                             font=('Segoe UI', 12, 'bold'),
                             bg='#002052', fg='white', activebackground='#003380',
                             activeforeground='white', relief='flat',
                             padx=20, pady=8, cursor='hand2',
                             command=do_generate)
    generate_btn.pack(side='left', padx=(0, 10))
    ttk.Button(btn_frame, text="📂 Open Folder", command=do_open_folder).pack(side='left')

    # --- Status bar ---
    status_frame = tk.Frame(root, bg='#e5e7eb', height=36)
    status_frame.pack(fill='x', side='bottom')
    status_label = tk.Label(status_frame, textvariable=status_text,
                            font=('Segoe UI', 9), fg='#374151', bg='#e5e7eb',
                            anchor='w', padx=16, pady=6)
    status_label.pack(fill='x')

    # --- Keyboard shortcuts ---
    root.bind('<Control-o>', lambda e: browse_map())
    root.bind('<Control-g>', lambda e: do_generate())

    # --- Center window ---
    root.update_idletasks()
    w = root.winfo_width()
    h = root.winfo_height()
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    x = (sw - w) // 2
    y = (sh - h) // 2
    root.geometry(f'+{x}+{y}')

    root.mainloop()


# =============================================================================
#  CLI
# =============================================================================

def main():
    # If no arguments, launch GUI
    if len(sys.argv) <= 1:
        gui_mode()
        return

    parser = argparse.ArgumentParser(
        description='STM32 Memory Map Visualizer — parse .map and generate HTML dashboard',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  python3 parse_map.py Output/atk_f103.map
  python3 parse_map.py Output/atk_f103.map --htm Output/atk_f103.htm
  python3 parse_map.py Output/atk_f103.map -o dashboard.html

Run without arguments to launch the graphical interface.
        '''
    )
    parser.add_argument('mapfile', help='Path to .map file (ARM Linker output)')
    parser.add_argument('--htm', '-H', default=None,
                        help='Path to .htm build info file (optional, for stack info)')
    parser.add_argument('--output', '-o', default=None,
                        help='Output HTML path (default: <mapfile>_dashboard.html)')
    parser.add_argument('--gui', '-g', action='store_true',
                        help='Force launch GUI mode')

    args = parser.parse_args()

    if args.gui:
        gui_mode()
    else:
        generate(args.mapfile, args.htm, args.output)


if __name__ == '__main__':
    main()
