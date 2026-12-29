#!/usr/bin/env python3
"""Verify MTK GM30 battery profile dtsi structure and optional cpp expansion."""

import argparse
import re
import subprocess
import sys


def verify_table(path):
    text = open(path).read()
    errors = []
    for g in range(5):
        t = 't%d' % g
        num = re.search(r'battery0_profile_%s_num\s*=\s*<(\d+)>' % t, text)
        col = re.search(r'battery0_profile_%s_col\s*=\s*<(\d+)>' % t, text)
        arr = re.search(r'battery0_profile_%s\s*=\s*<(.*?)>;' % t, text, re.S)
        if not (num and col and arr):
            errors.append('%s missing num/col/array' % t)
            continue
        n, c = int(num.group(1)), int(col.group(1))
        rows = [list(map(int, line.split())) for line in arr.group(1).strip().splitlines()
                if line.strip()]
        if len(rows) != n:
            errors.append('%s row count %d != num %d' % (t, len(rows), n))
        if any(len(r) != c for r in rows):
            errors.append('%s column count mismatch (expected %d)' % (t, c))
        if any(rows[i][0] <= rows[i - 1][0] for i in range(1, len(rows))):
            errors.append('%s Q not strictly increasing' % t)
        if any(rows[i][1] > rows[i - 1][1] for i in range(1, len(rows))):
            errors.append('%s OCV not monotonic decreasing' % t)
        if any(r[2] <= 0 for r in rows):
            errors.append('%s non-positive resistance' % t)
        print('%s: %d rows x %d cols, Q %d..%d, OCV %d..%d, R %d..%d' % (
            t, len(rows), c, rows[0][0], rows[-1][0],
            rows[0][1], rows[-1][1], rows[0][2], rows[-1][2]))
    return errors


def verify_preprocess(dts_dir, select_dtsi, macro=None):
    cmd = ['gcc', '-E', '-P', '-x', 'assembler-with-cpp', '-I', dts_dir]
    if macro:
        cmd.append('-D' + macro)
    cmd.append(select_dtsi)
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       universal_newlines=True)
    errors = []
    if p.returncode != 0:
        errors.append('cpp failed: ' + p.stderr.strip().splitlines()[0])
        return errors
    nodes = p.stdout.count('bat_gm30: battery')
    info = re.findall(r'battery0_profile_info\s*=\s*"([^"]+)"', p.stdout)
    if nodes != 1:
        errors.append('expected 1 bat_gm30 node, got %d' % nodes)
    print('cpp %s%s: nodes=%d, profile=%s' % (
        select_dtsi, (' -D' + macro) if macro else '', nodes, ', '.join(info)))
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--table', help='Path to table_z316_*.dtsi')
    ap.add_argument('--dts-dir', help='arch/arm64/boot/dts directory for cpp -I')
    ap.add_argument('--select', help='Path to mediatek/bat_setting/battery_select.dtsi')
    ap.add_argument('--macro', help='Optional BATTERY_PACK_xxx macro to pass to cpp')
    a = ap.parse_args()
    if not (a.table or a.select):
        ap.error('provide --table and/or --select')
    errors = []
    if a.table:
        errors += verify_table(a.table)
    if a.select:
        if not a.dts_dir:
            ap.error('--select requires --dts-dir')
        errors += verify_preprocess(a.dts_dir, a.select, a.macro)
    if errors:
        for e in errors:
            print('ERROR:', e, file=sys.stderr)
        return 1
    print('OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
