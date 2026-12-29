#!/usr/bin/env python3
"""Generate MTK GM30 battery0_profile_t0..t4 dtsi from a supplier ZCV Excel file.

Source sheet layout (per temperature group, 7 columns):
    OCV, VC, mAh, R(battery)[Ohm], DOD, R(x1000)[mOhm]
Output columns (GM30 standard):
    Q(0.1mAh), OCV(0.1mV), R(0.1mOhm) [+ optional second R column]
"""

import argparse
import os
import openpyxl

GPL_HEADER = """/*
 * Copyright (C) 2018 MediaTek Inc.
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License version 2 as
 * published by the Free Software Foundation.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
 * See http://www.gnu.org/licenses/gpl-2.0.html for more details.
 */
"""


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument('--xlsx', required=True, help='Path to ZCV curve .xlsx')
    p.add_argument('--sheet', default='ZCV', help='Worksheet name')
    p.add_argument('--out', required=True, help='Output dtsi path')
    p.add_argument('--info', default='battery0_profile_info = "gm30,zcv,5table";',
                   help='battery0_profile_info string line')
    p.add_argument('--cmax', type=float, default=None,
                   help='Cmax in mAh (default: read Cmax cell or max mAh in sheet)')
    p.add_argument('--rows', type=int, default=100, help='Rows per temperature table')
    p.add_argument('--cols', type=int, choices=[3, 4], default=3)
    p.add_argument('--col4-ratio', type=float, default=0.75,
                   help='col4 = round(col3 * ratio) when --cols 4')
    p.add_argument('--groups', type=int, default=5, help='Number of temperature groups')
    p.add_argument('--start-col', type=int, default=2, help='OCV column of first group (1-based)')
    p.add_argument('--group-step', type=int, default=7, help='Column stride between groups')
    p.add_argument('--data-start', type=int, default=2, help='First data row (1-based)')
    p.add_argument('--data-end', type=int, default=None, help='Last data row (inclusive)')
    p.add_argument('--temp-names', default='50,25,10,0,-10',
                   help='Comma-separated temperatures for T0..T4 (comment only)')
    p.add_argument('--note', default='', help='Extra comment line(s) in file header')
    return p.parse_args()


def read_cmax(ws, args):
    if args.cmax is not None:
        return args.cmax
    for row in ws.iter_rows():
        for cell in row:
            if isinstance(cell.value, str) and cell.value.strip() == 'Cmax':
                for c in range(cell.column + 1, min(cell.column + 8, ws.max_column + 1)):
                    v = ws.cell(cell.row, c).value
                    if isinstance(v, (int, float)) and v > 100:
                        return float(v)
    max_mah = 0.0
    for g in range(args.groups):
        col = args.start_col + args.group_step * g + 2
        for r in range(args.data_start, ws.max_row + 1):
            v = ws.cell(r, col).value
            if isinstance(v, (int, float)):
                max_mah = max(max_mah, float(v))
    if max_mah <= 0:
        raise ValueError('Cmax not found: pass --cmax explicitly')
    return max_mah


def load_group(ws, g, args, cmax):
    ocv_col = args.start_col + args.group_step * g
    mah_col = ocv_col + 2
    res_col = ocv_col + 5
    end = args.data_end or ws.max_row
    pts = []
    for row in range(args.data_start, end + 1):
        ocv = ws.cell(row, ocv_col).value
        mah = ws.cell(row, mah_col).value
        res = ws.cell(row, res_col).value
        if not isinstance(ocv, (int, float)) or not isinstance(res, (int, float)):
            continue
        q = 0.0 if (row == args.data_start or not isinstance(mah, (int, float))) else float(mah)
        if q > cmax:
            continue
        if pts and q <= pts[-1][0]:
            continue
        pts.append((q, float(ocv), float(res)))
    if not pts:
        raise ValueError('No data points for temperature group %d' % g)
    return pts


def interp(pts, q):
    if q <= pts[0][0]:
        return pts[0][1], pts[0][2]
    for i in range(1, len(pts)):
        q1, o1, r1 = pts[i]
        q0, o0, r0 = pts[i - 1]
        if q <= q1:
            t = (q - q0) / (q1 - q0)
            return o0 + t * (o1 - o0), r0 + t * (r1 - r0)
    return pts[-1][1], pts[-1][2]


def main():
    args = parse_args()
    wb = openpyxl.load_workbook(args.xlsx, data_only=True)
    ws = wb[args.sheet]
    cmax = read_cmax(ws, args)
    groups = [load_group(ws, g, args, cmax) for g in range(args.groups)]
    temps = args.temp_names.split(',')
    note = ('\n' + args.note + '\n') if args.note else ''
    lines = [
        GPL_HEADER + '\n',
        '/* GM30 ZCV profile generated from %s (sheet %s) */\n' % (
            os.path.basename(args.xlsx), args.sheet),
        '/* Cmax=%.1fmAh (3.4V shutdown), %d rows per temperature, cols: Q(0.1mAh), OCV(0.1mV), R(0.1mOhm)%s */\n' % (
            cmax, args.rows, ' + col4(0.1mOhm)' if args.cols == 4 else ''),
        note,
        '/* T0..T4 = %s C */\n' % ', '.join(temps[:args.groups]),
        args.info.strip() + '\n',
    ]
    qmax = int(round(cmax * 10))
    for g in range(args.groups):
        t = 't%d' % g
        lines.append('battery0_profile_%s_num = <%d>;\n' % (t, args.rows))
        lines.append('battery0_profile_%s_col = <%d>;\n' % (t, args.cols))
        lines.append('battery0_profile_%s =\n<\n' % t)
        prev = -1
        for i in range(args.rows):
            q = i * qmax / (args.rows - 1)
            q_int = int(round(q))
            if q_int <= prev:
                q_int = prev + 1
            prev = q_int
            ocv, res = interp(groups[g], q / 10.0)
            c2 = int(round(ocv * 10))
            c3 = int(round(res * 10))
            if args.cols == 4:
                lines.append('%-7d %-7d %-7d %d\n' % (
                    q_int, c2, c3, int(round(c3 * args.col4_ratio))))
            else:
                lines.append('%-7d %-7d %d\n' % (q_int, c2, c3))
        lines.append('>;\n')
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    with open(args.out, 'w') as f:
        f.write(''.join(lines))
    print('wrote %s (Cmax=%.1fmAh, %d groups x %d rows)' % (
        args.out, cmax, args.groups, args.rows))


if __name__ == '__main__':
    main()
