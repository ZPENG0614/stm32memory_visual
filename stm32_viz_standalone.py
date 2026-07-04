#!/usr/bin/env python3
"""
STM32 Memory Visualizer — Standalone Single-File Edition
=========================================================
Place the compiled .exe (or this .py file) at the SAME LEVEL as your
Keil/IAR 'Output' folder. Double-click to auto-discover .map files
and generate an interactive HTML dashboard.

Works without Python when compiled to .exe via PyInstaller.

Directory layout:
    your_project/
    ├── STM32_MemoryViz.exe    <-- place here
    ├── Output/                <-- Keil build output
    │   ├── project.map
    │   └── project.htm        (optional)
    └── dashboard/             <-- generated here
"""

import argparse
import glob
import json
import os
import re
import sys
import webbrowser


# =============================================================================
#  MAP File Parser
# =============================================================================

class MapParser:
    """Parse ARM Linker .map file into structured data."""

    def __init__(self, text):
        self.text = text

    def parse(self):
        return {
            'totals': self._parse_grand_totals(),
            'files': self._parse_image_component_sizes(),
            'functions': self._parse_global_symbols(),
            'memory_map': self._parse_memory_map(),
            'removed': self._parse_removed_sections(),
        }

    def _parse_grand_totals(self):
        result = {'total_ro': 0, 'total_rw': 0, 'total_rom': 0,
                  'flash_max': 0x80000, 'ram_max': 0x10000,
                  'flash_max_kb': 512, 'ram_max_kb': 64}
        m = re.search(r'Total RO\s+Size\s+\(Code \+ RO Data\)\s+(\d+)\s+\(\s*([\d.]+)kB\)', self.text)
        if m:
            result['total_ro'] = int(m.group(1))
            result['total_ro_kb'] = float(m.group(2))
        m = re.search(r'Total RW\s+Size\s+\(RW Data \+ ZI Data\)\s+(\d+)\s+\(\s*([\d.]+)kB\)', self.text)
        if m:
            result['total_rw'] = int(m.group(1))
            result['total_rw_kb'] = float(m.group(2))
        m = re.search(r'Total ROM\s+Size\s+\(Code \+ RO Data \+ RW Data\)\s+(\d+)\s+\(\s*([\d.]+)kB\)', self.text)
        if m:
            result['total_rom'] = int(m.group(1))
            result['total_rom_kb'] = float(m.group(2))
        m = re.search(r'LR_IROM1.*?Max:\s*(0x[0-9a-fA-F]+)', self.text)
        if m:
            flash_max = int(m.group(1), 16)
            result['flash_max'] = flash_max
            result['flash_max_kb'] = flash_max // 1024
        m = re.search(r'RW_IRAM1.*?Max:\s*(0x[0-9a-fA-F]+)', self.text)
        if m:
            ram_max = int(m.group(1), 16)
            result['ram_max'] = ram_max
            result['ram_max_kb'] = ram_max // 1024
        return result

    def _parse_image_component_sizes(self):
        files = []
        idx = self.text.find('Image component sizes')
        if idx < 0:
            return files
        section_text = self.text[idx:]
        table_start = section_text.find('Code (inc. data)')
        if table_start < 0:
            return files
        lib_start = section_text.find('Library Member Name')
        sep_start = section_text.find('======', table_start)
        table_end = min(lib_start if lib_start > 0 else float('inf'),
                        sep_start if sep_start > 0 else float('inf'))
        table_lines = section_text[table_start:table_end].split('\n')[1:]
        obj_pattern = re.compile(
            r'^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(.+\.o)\s*$')
        for line in table_lines:
            line = line.strip()
            if not line or line.startswith('---') or line.startswith('==='):
                continue
            m = obj_pattern.match(line)
            if m:
                files.append({
                    'object': m.group(7).strip(), 'code': int(m.group(1)),
                    'code_inc_data': int(m.group(2)), 'ro_data': int(m.group(3)),
                    'rw_data': int(m.group(4)), 'zi_data': int(m.group(5)),
                    'debug': int(m.group(6)),
                    'total': int(m.group(1)) + int(m.group(3)) + int(m.group(4)) + int(m.group(5)),
                    'group': 'user',
                })
        if lib_start > 0:
            lib_section = section_text[lib_start:]
            lib_lines = lib_section.split('\n')[1:]
            lib_pattern = re.compile(
                r'^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(.+)$')
            for line in lib_lines:
                line = line.strip()
                if not line or line.startswith('---') or line.startswith('==='):
                    if line.startswith('---') or line.startswith('==='):
                        break
                    continue
                m = lib_pattern.match(line)
                if m:
                    name = m.group(7).strip()
                    if 'Totals' in name:
                        break
                    files.append({
                        'object': name, 'code': int(m.group(1)),
                        'code_inc_data': int(m.group(2)), 'ro_data': int(m.group(3)),
                        'rw_data': int(m.group(4)), 'zi_data': int(m.group(5)),
                        'debug': int(m.group(6)),
                        'total': int(m.group(1)) + int(m.group(3)) + int(m.group(4)) + int(m.group(5)),
                        'group': 'library',
                    })
        files.sort(key=lambda f: (0 if f['group'] == 'user' else 1, -f['code']))
        return files

    def _parse_global_symbols(self):
        functions = []
        idx = self.text.find('\n    Global Symbols\n')
        if idx < 0:
            idx = self.text.find('\nGlobal Symbols\n')
        if idx < 0:
            return functions
        gs_text = self.text[idx:]
        end_idx = gs_text.find('\n\n=====', gs_text.find('\n', 5))
        if end_idx < 0:
            end_idx = len(gs_text)
        gs_text = gs_text[:end_idx]
        symbol_pattern = re.compile(
            r'^\s{4}(\S+)\s+(0x[0-9a-fA-F]+)\s+(Thumb Code|Data)\s+(\d+)\s+(.+)')
        for line in gs_text.split('\n'):
            m = symbol_pattern.match(line)
            if not m:
                continue
            name = m.group(1).strip()
            addr = m.group(2)
            typ = m.group(3)
            size = int(m.group(4))
            obj = m.group(5).strip()
            if typ == 'Thumb Code' and size > 0:
                obj_m = re.match(r'(.+\.o)', obj)
                obj_name = obj_m.group(1) if obj_m else obj
                functions.append({'name': name, 'addr': addr, 'size': size, 'object': obj_name})
        seen = set()
        unique = []
        for f in functions:
            key = (f['name'], f['addr'])
            if key not in seen:
                seen.add(key)
                unique.append(f)
        unique.sort(key=lambda f: -f['size'])
        return unique

    def _parse_memory_map(self):
        result = {'flash_region': None, 'ram_region': None}
        idx = self.text.find('Memory Map of the image')
        if idx < 0:
            return result
        mm_text = self.text[idx:]
        end_idx = mm_text.find('Image component sizes')
        if end_idx > 0:
            mm_text = mm_text[:end_idx]
        flash_header = re.search(
            r'Execution Region (\S+)\s+\(Exec base: (0x[0-9a-fA-F]+), Load base: (0x[0-9a-fA-F]+), Size: (0x[0-9a-fA-F]+), Max: (0x[0-9a-fA-F]+)',
            mm_text)
        flash_sections = self._parse_memory_sections(mm_text[flash_header.end():]) if flash_header else []
        ram_header = re.search(
            r'Execution Region (RW_\S+)\s+\(Exec base: (0x[0-9a-fA-F]+), Load base: (0x[0-9a-fA-F]+), Size: (0x[0-9a-fA-F]+), Max: (0x[0-9a-fA-F]+)',
            mm_text)
        ram_sections = self._parse_memory_sections(mm_text[ram_header.end():]) if ram_header else []
        if flash_header:
            result['flash_region'] = {
                'name': flash_header.group(1), 'base': flash_header.group(2),
                'size': flash_header.group(4), 'max': flash_header.group(5),
                'base_int': int(flash_header.group(2), 16),
                'size_int': int(flash_header.group(4), 16),
                'max_int': int(flash_header.group(5), 16),
                'sections': flash_sections,
            }
        if ram_header:
            result['ram_region'] = {
                'name': ram_header.group(1), 'base': ram_header.group(2),
                'size': ram_header.group(4), 'max': ram_header.group(5),
                'base_int': int(ram_header.group(2), 16),
                'size_int': int(ram_header.group(4), 16),
                'max_int': int(ram_header.group(5), 16),
                'sections': ram_sections,
            }
        return result

    def _parse_memory_sections(self, table_text):
        sections = []
        section_pattern = re.compile(
            r'^\s*(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+)\s+(\S+)\s+(\S+)\s+\S+\s+(.+\.o)\s*$')
        for line in table_text.split('\n'):
            line = line.strip()
            if not line:
                continue
            if line.startswith('Execution Region') or line.startswith('====='):
                break
            m = section_pattern.match(line)
            if m:
                sections.append({
                    'addr': m.group(1), 'load_addr': m.group(2),
                    'size': m.group(3), 'size_int': int(m.group(3), 16),
                    'type': m.group(4), 'attr': m.group(5),
                    'name': m.group(6).strip(),
                })
        return sections

    def _parse_removed_sections(self):
        idx = self.text.find('Removing Unused input sections')
        if idx < 0:
            return {'total_removed': 0, 'unused_count': 0, 'entries': []}
        section_text = self.text[idx:]
        end_idx = section_text.find('Image Symbol Table')
        if end_idx > 0:
            section_text = section_text[:end_idx]
        entries = []
        pattern = re.compile(r'Removing\s+(.+\.o)\((.*?)\),\s*\((\d+)\s*bytes?\)')
        for line in section_text.split('\n'):
            m = pattern.search(line)
            if m:
                obj = m.group(1)
                section = m.group(2)
                size = int(m.group(3))
                func_name = section.replace('i.', '') if section.startswith('i.') else section
                entries.append({'object': obj, 'section': section, 'function': func_name, 'size': size})
        total_m = re.search(r'(\d+)\s+unused section.*?total\s+(\d+)\s+bytes', section_text)
        total_removed = int(total_m.group(2)) if total_m else sum(e['size'] for e in entries)
        unused_count = int(total_m.group(1)) if total_m else len(entries)
        entries.sort(key=lambda e: -e['size'])
        return {'total_removed': total_removed, 'unused_count': unused_count, 'entries': entries}


# =============================================================================
#  HTM Parser
# =============================================================================

def parse_htm(filepath):
    if not filepath or not os.path.exists(filepath):
        return None
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        text = f.read()
    result = {'max_stack_depth': 0, 'max_depth_chain': '', 'functions_without_stack': []}
    m = re.search(r'Maximum Stack Usage\s*=\s*(\d+)\s*bytes', text)
    if m:
        result['max_stack_depth'] = int(m.group(1))
    m = re.search(r'Call chain for Maximum Stack Depth:</H3>\s*\n\s*(.*)', text)
    if m:
        chain = m.group(1).strip()
        chain = re.sub(r'&rArr;', '→', chain)
        chain = re.sub(r'<[^>]+>', '', chain)
        result['max_depth_chain'] = chain.strip()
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
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
:root {
  --bg: #f0f2f5; --card-bg: #ffffff; --text: #1a1a2e; --text-secondary: #6b7280;
  --accent: #002052; --accent-light: #e8edf5; --green: #10b981;
  --yellow: #f59e0b; --red: #ef4444; --blue: #3b82f6; --border: #e5e7eb;
  --shadow: 0 1px 3px rgba(0,0,0,.08), 0 1px 2px rgba(0,0,0,.06);
  --shadow-lg: 0 4px 6px rgba(0,0,0,.07), 0 2px 4px rgba(0,0,0,.06);
  --radius: 10px;
}
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans SC", sans-serif; background: var(--bg); color: var(--text); line-height: 1.6; min-height: 100vh; }

.header { background: linear-gradient(135deg, #002052 0%, #003380 100%); color: #fff; padding: 24px 32px; text-align: center; }
.header h1 { font-size: 1.6rem; font-weight: 700; margin-bottom: 4px; }
.header .subtitle { font-size: .88rem; opacity: .8; }
.container { max-width: 1280px; margin: 0 auto; padding: 20px 24px; }

.summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 24px; }
.summary .card { background: var(--card-bg); border-radius: var(--radius); padding: 20px 24px; box-shadow: var(--shadow); display: flex; flex-direction: column; align-items: center; transition: transform .15s, box-shadow .15s; }
.summary .card:hover { transform: translateY(-2px); box-shadow: var(--shadow-lg); }
.card .label { font-size: .82rem; color: var(--text-secondary); text-transform: uppercase; letter-spacing: .5px; margin-bottom: 4px; }
.card .value { font-size: 1.8rem; font-weight: 700; color: var(--accent); }
.card .pct { font-size: .82rem; margin-top: 4px; }
.card .pct.green { color: var(--green); }
.card .pct.yellow { color: var(--yellow); }
.card .pct.red { color: var(--red); }

.has-tooltip { cursor: help; border-bottom: 1px dashed var(--text-secondary); position: relative; }
.has-tooltip .tooltip-text { display: none; position: absolute; background: #1f2937; color: #fff; padding: 8px 12px; border-radius: 6px; font-size: .78rem; max-width: 420px; white-space: normal; line-height: 1.5; z-index: 100; bottom: 100%; left: 50%; transform: translateX(-50%); margin-bottom: 6px; word-break: break-all; }
.has-tooltip:hover .tooltip-text { display: block; }

.charts { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px; }
.charts .chart-card { background: var(--card-bg); border-radius: var(--radius); padding: 20px; box-shadow: var(--shadow); }
.charts .chart-card h3 { font-size: .95rem; margin-bottom: 12px; color: var(--accent); }
.charts .chart-wrap { position: relative; width: 100%; }
.charts .chart-wrap canvas { max-height: 350px; }

.membar-section { margin-bottom: 24px; }
.membar-card { background: var(--card-bg); border-radius: var(--radius); padding: 20px; box-shadow: var(--shadow); }
.membar-card h3 { font-size: .95rem; margin-bottom: 16px; color: var(--accent); }
.memory-bar { margin-bottom: 20px; }
.memory-bar .bar-label { display: flex; justify-content: space-between; font-size: .82rem; margin-bottom: 6px; }
.memory-bar .bar-label .used { font-weight: 600; }
.memory-bar .bar-track { height: 28px; background: #f3f4f6; border-radius: 6px; overflow: hidden; display: flex; position: relative; }
.memory-bar .bar-segment { height: 100%; transition: width .3s; position: relative; }
.memory-bar .bar-segment:hover { filter: brightness(.9); }
.bar-legend { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 8px; }
.bar-legend span { display: flex; align-items: center; gap: 4px; font-size: .75rem; }
.bar-legend .swatch { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }

.table-section { margin-bottom: 24px; }
.table-card { background: var(--card-bg); border-radius: var(--radius); padding: 20px; box-shadow: var(--shadow); overflow: hidden; }
.table-card h3 { font-size: .95rem; margin-bottom: 12px; color: var(--accent); }
.table-toolbar { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
.table-toolbar input { flex: 1; min-width: 200px; padding: 8px 12px; border: 1px solid var(--border); border-radius: 6px; font-size: .85rem; outline: none; }
.table-toolbar input:focus { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent-light); }
.table-toolbar select, .table-toolbar button { padding: 8px 12px; border: 1px solid var(--border); border-radius: 6px; font-size: .85rem; background: #fff; cursor: pointer; }

table { width: 100%; border-collapse: collapse; font-size: .84rem; }
th { background: #f9fafb; padding: 10px 12px; text-align: left; font-weight: 600; color: var(--text-secondary); border-bottom: 2px solid var(--border); cursor: pointer; user-select: none; white-space: nowrap; }
th:hover { color: var(--accent); }
th .sort-arrow { font-size: .7rem; margin-left: 4px; }
th.num { text-align: right; }
td { padding: 8px 12px; border-bottom: 1px solid var(--border); }
tr:hover td { background: #f9fafb; }
td.num { text-align: right; font-variant-numeric: tabular-nums; }
td.mono { font-family: "SF Mono", "Fira Code", "Consolas", monospace; font-size: .8rem; }
.size-bar { display: inline-block; height: 6px; border-radius: 3px; background: var(--accent-light); vertical-align: middle; margin-left: 8px; }
.size-bar .fill { height: 100%; border-radius: 3px; background: var(--accent); }

.group-toggle { margin-bottom: 8px; }
.group-toggle button { padding: 6px 14px; border: 1px solid var(--border); border-radius: 20px; font-size: .8rem; cursor: pointer; background: #fff; margin-right: 4px; transition: all .15s; }
.group-toggle button.active { background: var(--accent); color: #fff; border-color: var(--accent); }
.fn-big { color: var(--red); font-weight: 600; }
.fn-med  { color: var(--yellow); font-weight: 600; }
.footer { text-align: center; padding: 24px; color: var(--text-secondary); font-size: .78rem; }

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
  <h1>STM32 Memory Dashboard</h1>
  <div class="subtitle">
    Project: <span id="project-name"></span> ·
    MCU: STM32F103ZE ·
    Flash: <span id="flash-kb"></span>KB ·
    RAM: <span id="ram-kb"></span>KB
  </div>
</div>
<div class="container">
  <div class="summary">
    <div class="card"><span class="label">ROM Total</span><span class="value" id="card-rom"></span><span class="pct" id="card-rom-pct"></span></div>
    <div class="card"><span class="label">RAM Total</span><span class="value" id="card-ram"></span><span class="pct" id="card-ram-pct"></span></div>
    <div class="card" style="position:relative"><span class="label">Max Stack Depth</span><span class="value" id="card-stack"></span><span class="pct has-tooltip" style="font-size:.75rem;margin-top:4px">View call chain<span class="tooltip-text" id="stack-chain"></span></span></div>
    <div class="card"><span class="label">Flash Usage</span><span class="value" id="card-flash-pct"></span><span class="pct" id="card-flash-bar"></span></div>
  </div>
  <div class="charts">
    <div class="chart-card"><h3>Module Memory Distribution</h3><div class="chart-wrap"><canvas id="pieChart"></canvas></div></div>
    <div class="chart-card"><h3>Top 15 Functions by Code Size</h3><div class="chart-wrap"><canvas id="barChart"></canvas></div></div>
  </div>
  <div class="membar-section"><div class="membar-card"><h3>Memory Layout</h3><div id="flash-bar" class="memory-bar"></div><div id="ram-bar" class="memory-bar"></div></div></div>
  <div class="table-section"><div class="table-card"><h3>File Memory Details</h3><div class="group-toggle" id="group-btns"></div><div class="table-toolbar"><input type="text" id="file-search" placeholder="Search file name..."></div><div style="overflow-x:auto"><table id="file-table"></table></div></div></div>
  <div class="table-section"><div class="table-card"><h3>Function Size Details <span style="font-weight:400;font-size:.8rem;color:var(--text-secondary)" id="fn-count"></span></h3><div class="table-toolbar"><input type="text" id="fn-search" placeholder="Search function name..."><select id="fn-sort"><option value="size-desc">By Size ↓</option><option value="size-asc">By Size ↑</option><option value="name">By Name</option><option value="file">By File</option></select></div><div style="overflow-x:auto"><table id="fn-table"></table></div></div></div>
  <div class="footer">Generated by STM32 Memory Visualizer · Chart.js · ARM Linker .map</div>
</div>
<script>
const DATA = {{DATA_JSON}};
</script>
<script>
function fmtBytes(bytes) { if (bytes >= 1024) return (bytes / 1024).toFixed(2) + ' KB'; return bytes.toLocaleString() + ' B'; }
(function initHeader() { var t = DATA.totals; document.getElementById('project-name').textContent = (DATA.filename || 'STM32 Project'); document.getElementById('flash-kb').textContent = t.flash_max_kb; document.getElementById('ram-kb').textContent = t.ram_max_kb; })();
(function initCards() { var t = DATA.totals; document.getElementById('card-rom').textContent = fmtBytes(t.total_rom); document.getElementById('card-ram').textContent = fmtBytes(t.total_rw); var flashPct = (t.total_rom / t.flash_max * 100); var ramPct = (t.total_rw / t.ram_max * 100); var romPctEl = document.getElementById('card-rom-pct'); romPctEl.textContent = flashPct.toFixed(2) + '% of ' + t.flash_max_kb + 'KB Flash'; romPctEl.className = 'pct ' + (flashPct < 50 ? 'green' : flashPct < 80 ? 'yellow' : 'red'); var ramPctEl = document.getElementById('card-ram-pct'); ramPctEl.textContent = ramPct.toFixed(2) + '% of ' + t.ram_max_kb + 'KB RAM'; ramPctEl.className = 'pct ' + (ramPct < 50 ? 'green' : ramPct < 80 ? 'yellow' : 'red'); document.getElementById('card-flash-pct').textContent = flashPct.toFixed(2) + '%'; var barEl = document.getElementById('card-flash-bar'); var blocks = 20; var filled = Math.round(flashPct / 100 * blocks); barEl.innerHTML = '█'.repeat(filled) + '░'.repeat(blocks - filled); barEl.style.fontSize = '.75rem'; barEl.style.letterSpacing = '-1px'; var stack = DATA.stack || {}; document.getElementById('card-stack').textContent = stack.max_stack_depth ? stack.max_stack_depth + ' B' : 'N/A'; document.getElementById('stack-chain').textContent = stack.max_depth_chain || 'No data'; if (!stack.max_depth_chain) { document.querySelector('.has-tooltip').style.display = 'none'; } })();
(function initPie() { var files = DATA.files.filter(function(f) { return f.group === 'user'; }); var totalCode = files.reduce(function(s, f) { return s + f.total; }, 0); var threshold = totalCode * 0.02; var others = files.filter(function(f) { return f.total < threshold; }); var main = files.filter(function(f) { return f.total >= threshold; }); main.sort(function(a, b) { return b.total - a.total; }); var otherSum = others.reduce(function(s, f) { return s + f.total; }, 0); var labels = main.map(function(f) { return f.object.replace('.o', ''); }); var values = main.map(function(f) { return f.total; }); if (otherSum > 0) { labels.push('Other'); values.push(otherSum); } var colors = ['#002052','#2563eb','#7c3aed','#db2777','#ea580c','#16a34a','#0891b2','#ca8a04','#9333ea','#dc2626','#059669','#4f46e5','#b45309','#0d9488','#be185d','#1d4ed8']; new Chart(document.getElementById('pieChart'), { type: 'doughnut', data: { labels: labels, datasets: [{ data: values, backgroundColor: colors.slice(0, labels.length), borderWidth: 2, borderColor: '#fff' }] }, options: { responsive: true, maintainAspectRatio: true, plugins: { legend: { position: 'right', labels: { padding: 16, usePointStyle: true, font: { size: 11 } } }, tooltip: { callbacks: { label: function(ctx) { var pct = (ctx.raw / totalCode * 100).toFixed(1); return ' ' + fmtBytes(ctx.raw) + ' (' + pct + '%)'; } } } } } }); })();
(function initBar() { var topFns = DATA.functions.slice(0, 15); var labels = topFns.map(function(f) { return f.name; }); var sizes = topFns.map(function(f) { return f.size; }); new Chart(document.getElementById('barChart'), { type: 'bar', data: { labels: labels, datasets: [{ label: 'Code Size (bytes)', data: sizes, backgroundColor: sizes.map(function(_, i) { var hue = 215 + (i * 17) % 50; return 'hsl(' + hue + ', 70%, 45%)'; }), borderRadius: 4 }] }, options: { indexAxis: 'y', responsive: true, maintainAspectRatio: true, plugins: { legend: { display: false }, tooltip: { callbacks: { label: function(ctx) { return ' ' + fmtBytes(ctx.raw); } } } }, scales: { x: { ticks: { callback: function(v) { return fmtBytes(v); }, font: { size: 10 } }, grid: { color: '#f3f4f6' } }, y: { ticks: { font: { size: 10 } } } } } }); })();
(function initMemBars() { var mm = DATA.memory_map; var sectionColors = { '.text': '#2563eb', 'RESET': '#1d4ed8', '!!!main': '#3b82f6', '!!handler': '#60a5fa', '.ARM.Collect': '#93c5fd', '.constdata': '#7c3aed', 'Region$$Table': '#a78bfa', 'i.': '#0891b2', '.data': '#ea580c', '.bss': '#f59e0b', 'HEAP': '#ef4444', 'STACK': '#dc2626' }; function getColor(name) { for (var k in sectionColors) { if (name.indexOf(k) >= 0) return sectionColors[k]; } return '#6b7280'; } function renderBar(region, containerId, label) { if (!region) return; var container = document.getElementById(containerId); var used = region.size_int; var max = region.max_int; var free = max - used; var pct = (used / max * 100).toFixed(2); var displaySections = []; var otherSize = 0; region.sections.forEach(function(s) { var p = s.size_int / max * 100; if (p > 0.5) { displaySections.push(s); } else { otherSize += s.size_int; } }); if (otherSize > 0) { displaySections.push({name: 'Others', size_int: otherSize}); } var html = '<div class="bar-label"><span>' + label + ' · Used: ' + fmtBytes(used) + ' / ' + fmtBytes(max) + '</span><span class="used">' + pct + '%</span></div>'; html += '<div class="bar-track">'; displaySections.forEach(function(s) { var w = (s.size_int / max * 100).toFixed(2); var c = getColor(s.name); html += '<div class="bar-segment" style="width:' + w + '%;background:' + c + '" title="' + s.name + ': ' + fmtBytes(s.size_int) + '"></div>'; }); html += '<div class="bar-segment" style="flex:1;background:#f3f4f6" title="Free: ' + fmtBytes(free) + '"></div>'; html += '</div>'; html += '<div class="bar-legend">'; displaySections.forEach(function(s) { html += '<span><span class="swatch" style="background:' + getColor(s.name) + '"></span>' + s.name + ' ' + fmtBytes(s.size_int) + '</span>'; }); html += '<span><span class="swatch" style="background:#f3f4f6;border:1px solid #ddd"></span>Free ' + fmtBytes(free) + '</span>'; html += '</div>'; container.innerHTML = html; } renderBar(mm.flash_region, 'flash-bar', 'Flash (0x08000000)'); renderBar(mm.ram_region, 'ram-bar', 'RAM (0x20000000)'); })();
(function initFileTable() { var allFiles = DATA.files; var currentGroup = 'all'; var sortCol = 'code'; var sortDir = 'desc'; function renderTable(filterText) { filterText = (filterText || '').toLowerCase(); var filtered = allFiles.filter(function(f) { if (currentGroup === 'user') return f.group === 'user'; if (currentGroup === 'library') return f.group === 'library'; return true; }); if (filterText) { filtered = filtered.filter(function(f) { return f.object.toLowerCase().indexOf(filterText) >= 0; }); } filtered.sort(function(a, b) { var va = a[sortCol] || 0, vb = b[sortCol] || 0; if (typeof va === 'string') { va = va.toLowerCase(); vb = vb.toLowerCase(); } return (va > vb ? 1 : va < vb ? -1 : 0) * (sortDir === 'asc' ? 1 : -1); }); var maxTotal = Math.max.apply(null, filtered.map(function(f) { return f.total; }).concat([1])); var tbody = filtered.map(function(f) { var barW = (f.total / maxTotal * 100).toFixed(1); return '<tr><td>' + f.object + '</td><td class="num">' + f.code.toLocaleString() + '</td><td class="num">' + f.ro_data.toLocaleString() + '</td><td class="num">' + f.rw_data.toLocaleString() + '</td><td class="num">' + f.zi_data.toLocaleString() + '</td><td class="num">' + f.debug.toLocaleString() + '</td><td class="num">' + fmtBytes(f.total) + '<span class="size-bar" style="width:60px"><span class="fill" style="width:' + barW + '%"></span></span></td></tr>'; }).join(''); var tCode = filtered.reduce(function(s, f) { return s + f.code; }, 0); var tRO = filtered.reduce(function(s, f) { return s + f.ro_data; }, 0); var tRW = filtered.reduce(function(s, f) { return s + f.rw_data; }, 0); var tZI = filtered.reduce(function(s, f) { return s + f.zi_data; }, 0); var tAll = filtered.reduce(function(s, f) { return s + f.total; }, 0); document.getElementById('file-table').innerHTML = '<thead><tr><th data-col="object">Source File <span class="sort-arrow"></span></th><th data-col="code" class="num">Code <span class="sort-arrow"></span></th><th data-col="ro_data" class="num">RO Data <span class="sort-arrow"></span></th><th data-col="rw_data" class="num">RW Data <span class="sort-arrow"></span></th><th data-col="zi_data" class="num">ZI Data <span class="sort-arrow"></span></th><th data-col="debug" class="num">Debug <span class="sort-arrow"></span></th><th data-col="total" class="num">Total <span class="sort-arrow">▼</span></th></tr></thead><tbody>' + tbody + '<tfoot><tr style="font-weight:700;background:#f9fafb"><td>Total (' + filtered.length + ' files)</td><td class="num">' + tCode.toLocaleString() + '</td><td class="num">' + tRO.toLocaleString() + '</td><td class="num">' + tRW.toLocaleString() + '</td><td class="num">' + tZI.toLocaleString() + '</td><td class="num">—</td><td class="num">' + fmtBytes(tAll) + '</td></tr></tfoot>'; } function setSort(col) { if (sortCol === col) { sortDir = sortDir === 'desc' ? 'asc' : 'desc'; } else { sortCol = col; sortDir = 'desc'; } renderTable(document.getElementById('file-search').value); } document.getElementById('group-btns').innerHTML = '<button class="active" data-g="all">All</button><button data-g="user">User Code</button><button data-g="library">Standard Library</button>'; document.getElementById('group-btns').addEventListener('click', function(e) { if (e.target.tagName === 'BUTTON') { currentGroup = e.target.dataset.g; var btns = document.getElementById('group-btns').querySelectorAll('button'); btns.forEach(function(b) { b.classList.remove('active'); }); e.target.classList.add('active'); renderTable(document.getElementById('file-search').value); } }); document.getElementById('file-search').addEventListener('input', function() { renderTable(this.value); }); document.getElementById('file-table').addEventListener('click', function(e) { var th = e.target.closest('th'); if (th && th.dataset.col) setSort(th.dataset.col); }); renderTable(''); })();
(function initFnTable() { var allFns = DATA.functions; var sortMode = 'size-desc'; document.getElementById('fn-count').textContent = '(' + allFns.length + ' functions)'; function renderTable(filterText) { filterText = (filterText || '').toLowerCase(); var filtered = allFns; if (filterText) { filtered = filtered.filter(function(f) { return f.name.toLowerCase().indexOf(filterText) >= 0 || f.object.toLowerCase().indexOf(filterText) >= 0; }); } if (sortMode === 'size-desc') filtered.sort(function(a, b) { return b.size - a.size; }); else if (sortMode === 'size-asc') filtered.sort(function(a, b) { return a.size - b.size; }); else if (sortMode === 'name') filtered.sort(function(a, b) { return a.name.localeCompare(b.name); }); else if (sortMode === 'file') filtered.sort(function(a, b) { return a.object.localeCompare(b.object) || b.size - a.size; }); var render = filtered.slice(0, 200).map(function(f) { var cls = ''; if (f.size > 500) cls = 'fn-big'; else if (f.size > 200) cls = 'fn-med'; return '<tr><td class="' + cls + '">' + f.name + '</td><td class="num ' + cls + '">' + f.size.toLocaleString() + '</td><td class="mono">' + f.addr + '</td><td>' + f.object + '</td></tr>'; }).join(''); var note = ''; if (filtered.length > 200) { note = '<tr><td colspan="4" style="text-align:center;color:var(--text-secondary)">Showing first 200 of ' + filtered.length + ' functions. Use search to narrow down.</td></tr>'; } document.getElementById('fn-table').innerHTML = '<thead><tr><th>Function Name</th><th class="num">Size (Bytes)</th><th>Address</th><th>Source File</th></tr></thead><tbody>' + render + note + '</tbody>'; } document.getElementById('fn-search').addEventListener('input', function() { renderTable(this.value); }); document.getElementById('fn-sort').addEventListener('change', function() { sortMode = this.value; renderTable(document.getElementById('fn-search').value); }); renderTable(''); })();
</script>
</body>
</html>'''


# =============================================================================
#  Generator
# =============================================================================

def generate_dashboard(input_map, input_htm=None, output_path=None):
    """Parse .map file and generate HTML dashboard."""
    if not os.path.exists(input_map):
        raise FileNotFoundError(f".map file not found: {input_map}")

    with open(input_map, 'r', encoding='utf-8', errors='ignore') as f:
        map_text = f.read()

    parser = MapParser(map_text)
    data = parser.parse()
    data['filename'] = os.path.basename(input_map).replace('.map', '')

    if input_htm and os.path.exists(input_htm):
        data['stack'] = parse_htm(input_htm)
    else:
        data['stack'] = {'max_stack_depth': 0, 'max_depth_chain': '', 'functions_without_stack': []}

    if not output_path:
        base = os.path.splitext(os.path.basename(input_map))[0]
        output_path = base + '_dashboard.html'

    out_dir = os.path.dirname(output_path)
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir)

    json_data = json.dumps(data, indent=2, ensure_ascii=False, default=str)
    html = HTML_TEMPLATE.replace('{{DATA_JSON}}', json_data)

    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(html)

    # Print summary
    totals = data['totals']
    files = data['files']
    functions = data['functions']
    n_user = len([f for f in files if f['group'] == 'user'])
    n_lib = len([f for f in files if f['group'] == 'library'])

    print(f"\nDashboard saved to: {output_path}")
    print(f"ROM: {totals['total_rom']} B ({totals['total_rom_kb']:.2f} KB) "
          f"— {totals['total_rom'] / totals['flash_max'] * 100:.1f}% of {totals['flash_max_kb']}KB Flash")
    print(f"RAM: {totals['total_rw']} B ({totals['total_rw_kb']:.2f} KB) "
          f"— {totals['total_rw'] / totals['ram_max'] * 100:.1f}% of {totals['ram_max_kb']}KB RAM")
    print(f"Files: {n_user} user + {n_lib} library")
    print(f"Functions: {len(functions)} extracted")

    if data['stack'] and data['stack'].get('max_stack_depth'):
        print(f"Max stack: {data['stack']['max_stack_depth']} B")

    removed = data.get('removed', {})
    if removed.get('total_removed'):
        print(f"Removed: {removed['unused_count']} unused sections "
              f"({removed['total_removed']} bytes)")

    return output_path


# =============================================================================
#  Auto-Discovery
# =============================================================================

def get_script_dir():
    """Get the directory where this script/exe is located."""
    if getattr(sys, 'frozen', False):
        # Running as PyInstaller bundle
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def find_map_files(base_dir):
    """Find all .map files in Output/ directory."""
    output_dir = os.path.join(base_dir, 'Output')
    if not os.path.isdir(output_dir):
        return []
    return sorted(glob.glob(os.path.join(output_dir, '*.map')))


def find_htm_for_map(map_path):
    """Find matching .htm file for a .map file."""
    base = os.path.splitext(map_path)[0]
    for ext in ['.htm', '.html']:
        candidate = base + ext
        if os.path.exists(candidate):
            return candidate
    output_dir = os.path.dirname(map_path)
    for name in ['build_log.htm', 'output.htm']:
        candidate = os.path.join(output_dir, name)
        if os.path.exists(candidate):
            return candidate
    return None


def check_project(base_dir):
    """Check if the project structure looks valid."""
    output_dir = os.path.join(base_dir, 'Output')
    if not os.path.isdir(output_dir):
        return False, (
            "Cannot find 'Output' folder.\n\n"
            f"Expected: {output_dir}\n\n"
            "Please make sure:\n"
            "  1. This tool is placed next to the 'Output' folder\n"
            "  2. The project has been compiled in Keil/IAR/ARM GCC\n\n"
            "Expected structure:\n"
            "  your_project/\n"
            "  ├── STM32_MemoryViz.exe\n"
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
            "  Keil MDK:  Project → Build Target (F7)\n"
            "  IAR:       Project → Make (F7)\n"
            "  ARM GCC:   make all\n\n"
            "Then run this tool again."
        ), []

    return True, f"Found {len(map_files)} .map file(s)", map_files


# =============================================================================
#  GUI Mode
# =============================================================================

def gui_mode():
    """Launch graphical interface."""
    try:
        import tkinter as tk
        from tkinter import ttk, messagebox
    except ImportError:
        # tkinter not available, try CLI
        print("GUI mode unavailable (tkinter not installed).")
        cli_mode()
        return

    base_dir = get_script_dir()
    valid, msg, map_files = check_project(base_dir)

    root = tk.Tk()
    root.title("STM32 Memory Visualizer")
    root.geometry("580x420")
    root.resizable(True, True)
    root.configure(bg='#f0f2f5')

    # State
    if map_files:
        default_map = max(map_files, key=os.path.getsize) if len(map_files) > 1 else map_files[0]
    else:
        default_map = ''
    selected_map = tk.StringVar(value=default_map)
    selected_htm = tk.StringVar(value=find_htm_for_map(default_map) if default_map else '')
    out_dir = os.path.join(base_dir, 'dashboard')
    base_name = os.path.splitext(os.path.basename(default_map))[0] if default_map else 'dashboard'
    output_path = tk.StringVar(value=os.path.join(out_dir, base_name + '_dashboard.html') if default_map else '')
    status_text = tk.StringVar(value=msg if valid else '')

    # ---- Title bar ----
    title_frame = tk.Frame(root, bg='#002052')
    title_frame.pack(fill='x')
    tk.Label(title_frame, text="   STM32 Memory Visualizer",
             font=('Segoe UI', 15, 'bold'), fg='white', bg='#002052',
             anchor='w', padx=16, pady=14).pack(fill='x')

    content = tk.Frame(root, bg='#f0f2f5')
    content.pack(fill='both', expand=True, padx=20, pady=16)

    # ---- Error display ----
    if not valid:
        err_card = tk.Frame(content, bg='#fef2f2', bd=1, relief='solid',
                            highlightbackground='#fca5a5', highlightthickness=1)
        err_card.pack(fill='x', pady=(0, 16))
        lines = msg.split('\n')
        tk.Label(err_card, text="X  " + lines[0],
                 font=('Segoe UI', 11, 'bold'), fg='#dc2626',
                 bg='#fef2f2', justify='left', wraplength=500
                 ).pack(anchor='w', padx=14, pady=(12, 4))
        detail = '\n'.join(lines[1:])
        if detail.strip():
            tk.Label(err_card, text=detail,
                     font=('Segoe UI', 9), fg='#991b1b',
                     bg='#fef2f2', justify='left', wraplength=500
                     ).pack(anchor='w', padx=14, pady=(0, 12))

    # ---- File info ----
    if len(map_files) > 1:
        row = tk.Frame(content, bg='#f0f2f5')
        row.pack(fill='x', pady=(0, 8))
        tk.Label(row, text=".map file:", font=('Segoe UI', 10, 'bold'),
                 bg='#f0f2f5').pack(side='left', padx=(0, 10))
        cb = ttk.Combobox(row, textvariable=selected_map, values=map_files,
                          state='readonly', width=50)
        cb.pack(side='left', fill='x', expand=True)
        cb.bind('<<ComboboxSelected>>', lambda e: [
            selected_htm.set(find_htm_for_map(selected_map.get()) or ''),
            output_path.set(os.path.join(
                os.path.join(get_script_dir(), 'dashboard'),
                os.path.splitext(os.path.basename(selected_map.get()))[0] + '_dashboard.html'))
        ])
    elif len(map_files) == 1:
        row = tk.Frame(content, bg='#f0f2f5')
        row.pack(fill='x', pady=(0, 8))
        tk.Label(row, text=".map file:", font=('Segoe UI', 10, 'bold'),
                 bg='#f0f2f5').pack(side='left', padx=(0, 10))
        tk.Label(row, text=os.path.basename(selected_map.get()),
                 font=('Segoe UI', 10), bg='#f0f2f5', fg='#002052').pack(side='left')

    # ---- Stack info status ----
    if valid:
        if selected_htm.get():
            row = tk.Frame(content, bg='#f0f2f5')
            row.pack(fill='x', pady=(0, 8))
            tk.Label(row, text="Stack info:", font=('Segoe UI', 10, 'bold'),
                     bg='#f0f2f5').pack(side='left', padx=(0, 10))
            tk.Label(row, text="Found (stack analysis enabled)",
                     font=('Segoe UI', 10), bg='#f0f2f5', fg='#16a34a').pack(side='left')
        else:
            row = tk.Frame(content, bg='#f0f2f5')
            row.pack(fill='x', pady=(0, 8))
            tk.Label(row, text="Stack info:", font=('Segoe UI', 10, 'bold'),
                     bg='#f0f2f5').pack(side='left', padx=(0, 10))
            tk.Label(row, text="Not found (skipped)",
                     font=('Segoe UI', 10), bg='#f0f2f5', fg='#d97706').pack(side='left')

    # ---- Output preview ----
    if output_path.get():
        row = tk.Frame(content, bg='#f0f2f5')
        row.pack(fill='x', pady=(0, 16))
        tk.Label(row, text="Output:", font=('Segoe UI', 10, 'bold'),
                 bg='#f0f2f5').pack(side='left', padx=(0, 10))
        tk.Label(row, text=output_path.get(),
                 font=('Segoe UI', 9), bg='#f0f2f5', fg='#6b7280').pack(side='left')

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
            status_text.set("Generating dashboard...")
            root.update()
            try:
                result = generate_dashboard(mp, hp, op)
                status_text.set("Done! Opening in browser...")
                root.update()
                webbrowser.open('file://' + os.path.abspath(result))
                status_text.set("Dashboard ready! You can close this window.")
            except Exception as e:
                status_text.set(f"Error: {e}")
                messagebox.showerror("Generation Failed", str(e))

        gen_btn = tk.Button(btn_frame, text="Generate Dashboard",
                            font=('Segoe UI', 13, 'bold'),
                            bg='#002052', fg='white',
                            activebackground='#003380', activeforeground='white',
                            relief='flat', padx=24, pady=10, cursor='hand2',
                            command=do_generate)
        gen_btn.pack(side='left', padx=(0, 10))

        def do_open_folder():
            op = output_path.get()
            d = os.path.dirname(op) if op else os.path.join(get_script_dir(), 'dashboard')
            os.makedirs(d, exist_ok=True)
            webbrowser.open(d)

        ttk.Button(btn_frame, text="Open Output Folder",
                   command=do_open_folder).pack(side='left')

    # ---- Status bar ----
    status_frame = tk.Frame(root, bg='#e5e7eb', height=32)
    status_frame.pack(fill='x', side='bottom')
    tk.Label(status_frame, textvariable=status_text,
             font=('Segoe UI', 9), fg='#374151', bg='#e5e7eb',
             anchor='w', padx=16, pady=6).pack(fill='x')

    # Center window
    root.update_idletasks()
    w = root.winfo_width()
    h = root.winfo_height()
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    root.geometry(f'+{(sw-w)//2}+{(sh-h)//2}')

    root.bind('<Return>', lambda e: do_generate() if valid else None)
    root.mainloop()


# =============================================================================
#  CLI Mode
# =============================================================================

def cli_mode():
    """Auto-discover and generate from command line."""
    base_dir = get_script_dir()
    args = [a for a in sys.argv[1:] if not a.startswith('-')]

    if len(args) >= 1:
        # Explicit .map file passed
        map_path = args[0]
        htm_path = args[1] if len(args) > 1 else find_htm_for_map(map_path)
        output = args[2] if len(args) > 2 else None
        if not output:
            out_dir = os.path.join(base_dir, 'dashboard')
            os.makedirs(out_dir, exist_ok=True)
            output = os.path.join(out_dir,
                os.path.splitext(os.path.basename(map_path))[0] + '_dashboard.html')
        result = generate_dashboard(map_path, htm_path, output)
        abs_output = os.path.abspath(result)
        print(f"\nOpening in browser...")
        webbrowser.open('file://' + abs_output)
        return

    # Auto-discover
    valid, msg, map_files = check_project(base_dir)
    if not valid:
        print("=" * 60)
        print("  STM32 Memory Visualizer")
        print("=" * 60)
        print()
        print("  " + msg.replace('\n', '\n  '))
        print()
        print("=" * 60)
        try:
            input("  Press Enter to exit...")
        except (EOFError, KeyboardInterrupt):
            pass
        sys.exit(1)

    map_path = max(map_files, key=os.path.getsize) if len(map_files) > 1 else map_files[0]
    htm_path = find_htm_for_map(map_path)
    out_dir = os.path.join(base_dir, 'dashboard')
    os.makedirs(out_dir, exist_ok=True)
    output = os.path.join(out_dir,
        os.path.splitext(os.path.basename(map_path))[0] + '_dashboard.html')

    print("=" * 60)
    print("  STM32 Memory Visualizer")
    print("=" * 60)
    print(f"  .map:  {map_path}")
    print(f"  .htm:  {htm_path or '(not found)'}")
    print(f"  output: {output}")
    print("=" * 60)

    result = generate_dashboard(map_path, htm_path, output)
    abs_output = os.path.abspath(result)
    print(f"\nOpening in browser...")
    webbrowser.open('file://' + abs_output)


# =============================================================================
#  Main Entry Point
# =============================================================================

def main():
    # If arguments passed, use CLI mode
    if len(sys.argv) > 1:
        if sys.argv[1] in ('--gui', '-g'):
            gui_mode()
        else:
            cli_mode()
    else:
        # No arguments: try GUI, fall back to CLI
        gui_mode()


if __name__ == '__main__':
    main()
