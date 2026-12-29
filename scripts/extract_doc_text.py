#!/usr/bin/env python3
"""Extract text from binary MS-DOC (.doc) battery spec files via OLE piece table.

Useful when LibreOffice silently fails to convert WPS-generated .doc files.
Requires olefile (pip install olefile).
"""

import argparse
import struct
import sys
import olefile


def extract(path):
    ole = olefile.OleFileIO(path)
    wd = ole.openstream('WordDocument').read()
    table_name = '1Table' if (struct.unpack_from('<H', wd, 0x0A)[0] >> 9) & 1 else '0Table'
    tb = ole.openstream(table_name).read()
    csw = struct.unpack_from('<H', wd, 0x20)[0]
    off = 0x22 + csw * 2
    cslw = struct.unpack_from('<H', wd, off)[0]
    off += 2 + cslw * 4
    cb = struct.unpack_from('<H', wd, off)[0]
    off += 2
    rg = wd[off:off + cb * 8]
    fc_clx, lcb_clx = struct.unpack_from('<II', rg, 33 * 8)
    clx = tb[fc_clx:fc_clx + lcb_clx]
    i = 0
    while i < len(clx) and clx[i] == 1:
        i += 3 + struct.unpack_from('<H', clx, i + 1)[0]
    if clx[i] != 2:
        raise ValueError('Unexpected CLX structure')
    lcb = struct.unpack_from('<I', clx, i + 1)[0]
    plc = clx[i + 5:i + 5 + lcb]
    n = (lcb - 4) // 12
    cps = struct.unpack_from('<%dI' % (n + 1), plc, 0)
    out = []
    for k in range(n):
        pcd = plc[4 * (n + 1) + 8 * k:4 * (n + 1) + 8 * k + 8]
        fc = struct.unpack_from('<I', pcd, 2)[0]
        compressed = bool(fc & 0x40000000)
        real = (fc & 0x3FFFFFFF) // 2 if compressed else (fc & 0x3FFFFFFF)
        length = cps[k + 1] - cps[k]
        raw = wd[real:real + (length if compressed else length * 2)]
        out.append(raw.decode('cp1252' if compressed else 'utf-16le', errors='replace'))
    return ''.join(out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('doc', help='Path to binary .doc battery specification')
    p.add_argument('-o', '--out', help='Output text file (default: stdout)')
    a = p.parse_args()
    text = extract(a.doc)
    if a.out:
        with open(a.out, 'w') as f:
            f.write(text)
        print('wrote %s (%d chars)' % (a.out, len(text)), file=sys.stderr)
    else:
        sys.stdout.write(text)


if __name__ == '__main__':
    main()
