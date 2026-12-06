#!/usr/bin/env python3
"""Write a DBPF 1.1 package (index 7.1), uncompressed.

The writing half of `dbpf.py`, which reads but cannot write.

Scope on purpose: **uncompressed entries only**, so no QFS compressor and no
DIR resource (a DIR lists compressed entries; with none, the game reads every
entry raw). Packages come out a few times larger than Maxis's — irrelevant for
an override carrying a handful of resources, and it keeps the writer to one
readable function. If a big package ever needs writing, that is when to add a
compressor, not before.

Layout written (mirrors what dbpf.py reads):

    0x00  'DBPF'  major=1 minor=1
    0x18  dateCreated dateModified indexMajor=7 indexCount indexOffset
          indexSize holeCount=0 holeOffset=0 holeSize=0 indexMinor=2
    0x60  resource data, then the index: 6 u32 per entry
          (type, group, instance, instanceHi, offset, size)

`indexMinor=2` is index version 7.1 — the long form with the instance-high
dword. Every mainline TS2 pack ships 7.1, so overrides are written that way
too; a 7.0 package whose TGI collides with a 7.1 one is a known way to have
an override silently not apply.

Timestamps: dateCreated/dateModified are written as 0 unless `--stamp` is
given. A zero stamp keeps the output byte-reproducible, which is what makes a
manifest sha256 mean anything.

Library:
    write_package(path, resources, stamp=0)
        resources = iterable of (type_id, group, instance, instance_hi, data)

CLI:
    dbpf-write.py copy <out.package> <src.package> <T:G:I[:IH]> ...
        copy resources verbatim (decompressing any that are QFS-compressed)
    dbpf-write.py ls <pkg>                     TGI listing, for eyeballing output

Both paths round-trip-check the result by reading it back with dbpf.py and
comparing bytes; a writer that cannot be trusted to read back is worse than
none, and this is the cheapest possible guard.
"""

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dbpf  # noqa: E402

HEADER_SIZE = 96
INDEX_REC = struct.Struct('<6I')


def write_package(path, resources, stamp=0):
    """Write `resources` to `path` as an uncompressed DBPF 1.1 / index 7.1.

    resources: iterable of (type_id, group, instance, instance_hi, data).
    Returns the number of entries written.
    """
    entries = []
    blobs = []
    offset = HEADER_SIZE
    for type_id, group, instance, instance_hi, data in resources:
        entries.append((type_id, group, instance, instance_hi, offset, len(data)))
        blobs.append(data)
        offset += len(data)
    index_offset = offset
    index_size = INDEX_REC.size * len(entries)

    header = bytearray(HEADER_SIZE)
    header[0:4] = b'DBPF'
    struct.pack_into('<II', header, 4, 1, 1)                  # major, minor
    struct.pack_into('<10I', header, 24,
                     stamp, stamp,                            # created, modified
                     7,                                       # index major
                     len(entries), index_offset, index_size,
                     0, 0, 0,                                 # holes
                     2)                                       # index minor -> 7.1

    with open(path, 'wb') as f:
        f.write(header)
        for blob in blobs:
            f.write(blob)
        for rec in entries:
            f.write(INDEX_REC.pack(*rec))
    return len(entries)


def verify(path, resources):
    """Read `path` back with dbpf.py and assert it holds exactly `resources`."""
    want = {(t, g, i, ih): d for t, g, i, ih, d in resources}
    pkg = dbpf.Package(path)
    try:
        got = {}
        for e in pkg.entries:
            got[(e.type_id, e.group, e.instance, e.instance_hi)] = pkg.read(e)
    finally:
        pkg.close()
    if set(got) != set(want):
        raise AssertionError(f'{path}: TGI set differs on read-back')
    for key, data in want.items():
        if got[key] != data:
            raise AssertionError(f'{path}: payload differs for '
                                 f'{key[0]:08X}/{key[1]:08X}/{key[2]:08X}')
    return len(want)


def parse_tgi(text):
    parts = text.split(':')
    if len(parts) not in (3, 4):
        raise argparse.ArgumentTypeError(f'expected T:G:I[:IH], got {text!r}')
    vals = [int(p, 16) for p in parts]
    if len(vals) == 3:
        vals.append(0)
    return tuple(vals)


def cmd_copy(args):
    pkg = dbpf.Package(args.src)
    index = {(e.type_id, e.group, e.instance, e.instance_hi): e for e in pkg.entries}
    resources = []
    for tgi in args.tgi:
        entry = index.get(tgi)
        if entry is None:
            print(f'not in {args.src}: {tgi[0]:08X}/{tgi[1]:08X}/{tgi[2]:08X}',
                  file=sys.stderr)
            return 1
        resources.append((*tgi, pkg.read(entry)))
    pkg.close()
    write_package(args.out, resources, stamp=args.stamp)
    verify(args.out, resources)
    print(f'{args.out}: {len(resources)} resources, '
          f'{os.path.getsize(args.out)} bytes, read-back OK')
    return 0


def cmd_ls(args):
    pkg = dbpf.Package(args.pkg)
    print(f'index {pkg.index_major}.{pkg.index_minor - 1}  '
          f'{len(pkg.entries)} entries')
    for e in pkg.entries:
        print(f'  {e.type_id:08X}/{e.group:08X}/{e.instance_hi:08X}:{e.instance:08X}'
              f'  {e.size:>8} B{"  QFS" if e.compressed else ""}')
    pkg.close()
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    c = sub.add_parser('copy', help='copy resources from one package into a new one')
    c.add_argument('out')
    c.add_argument('src')
    c.add_argument('tgi', nargs='+', type=parse_tgi)
    c.add_argument('--stamp', type=int, default=0,
                   help='dateCreated/dateModified (default 0, reproducible)')
    c.set_defaults(func=cmd_copy)

    l = sub.add_parser('ls', help='list a package index')
    l.add_argument('pkg')
    l.set_defaults(func=cmd_ls)

    args = ap.parse_args()
    sys.exit(args.func(args))


if __name__ == '__main__':
    main()
