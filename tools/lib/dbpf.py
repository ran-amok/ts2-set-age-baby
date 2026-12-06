#!/usr/bin/env python3
"""DBPF (.package) extractor CLI — pure Python, stdlib only.

Reads TS2-era DBPF v1.x archives (index formats 7.0/7.1), parses the DIR
compressed-file directory, and decompresses QFS/RefPack entries.

Format knowledge re-implemented from the DBPF/DIR formats (
cross-checked against OpenTS2 DBPFFile.cs/QfsCompression.cs and the dbpf
Rust crate). Per the duplicate-TGI finding, compression
status is verified against each entry's leading bytes, not DIR alone.

Usage:
  dbpf.py info  <pkg>...
  dbpf.py ls    <pkg> [--type T] [--group G] [--instance I] [--long]
  dbpf.py cat   <pkg> --type T [--group G] [--instance I] [--raw] [--index N]
  dbpf.py x     <pkg>... -o DIR [--type T] [--group G] [--instance I] [--raw]

Type filters accept a short tag when a catalog is present (e.g. SDNA,
case-insensitive) or a hex type id (with or without 0x).
"""

import argparse
import re
import struct
import sys
from pathlib import Path

QFS_ID = 0x10FB
DIR_TYPE = 0xE86B1EEF


# --- type-name catalog -------------------------------------------------------

def load_catalog():
    """TGI type id -> short tag, read from an optional sibling `wiki/` tree.

    Cosmetic only: it labels types in `ls`/`info` output. With no such tree
    present — the normal case for this copy — the catalog is simply empty and
    types print as bare hex. Nothing else in this module depends on it.
    """
    wiki = Path(__file__).resolve().parent.parent / "wiki"
    names = {}
    try:
        text = (wiki / "concepts" / "FormatCatalog.md").read_text(encoding="utf-8")
    except OSError:
        text = ""
    for line in text.splitlines():
        m = re.match(r"\|\s*(\S+)\s*\|\s*([0-9A-Fa-f, ]+)\|", line)
        if not m or m.group(1) in ("Name", "---"):
            continue
        for tgi in m.group(2).replace(",", " ").split():
            if re.fullmatch(r"[0-9A-Fa-f]{8}", tgi):
                names.setdefault(int(tgi, 16), m.group(1))
    for page in wiki.glob("formats/*.md"):
        try:
            head = page.read_text(encoding="utf-8")[:600]
        except OSError:
            continue
        m = re.search(r'^tgi_type:\s*"0x([0-9A-Fa-f]{8})"', head, re.M)
        if m:
            names[int(m.group(1), 16)] = page.stem
    return names


CATALOG = load_catalog()
CATALOG_REV = {tag.upper(): tid for tid, tag in CATALOG.items()}


def type_name(tid):
    return CATALOG.get(tid, "%08X" % tid)


def parse_type(s):
    t = s.strip().upper()
    if t in CATALOG_REV:
        return CATALOG_REV[t]
    return int(t, 16)


def parse_hex(s):
    return int(s, 16)


# --- QFS / RefPack -----------------------------------------------------------

def qfs_decompress(data):
    """Decompress one QFS/RefPack stream (with or without the u32 size prefix)."""
    if len(data) >= 6 and data[4] & 0x3E == 0x10 and data[5] == 0xFB:
        pos = 4
    elif len(data) >= 2 and data[0] & 0x3E == 0x10 and data[1] == 0xFB:
        pos = 0
    else:
        raise ValueError("no QFS 0x10FB signature")
    flags = data[pos]
    pos += 2
    large = bool(flags & 0x80)  # 4-byte size fields instead of 3-byte
    if flags & 0x01:  # compressed-size field present after the signature
        pos += 4 if large else 3
    width = 4 if large else 3
    out_len = int.from_bytes(data[pos:pos + width], "big")
    pos += width

    out = bytearray()
    n = len(data)
    while pos < n and data[pos] < 0xFC:
        c = data[pos]
        pos += 1
        if c >= 0xE0:  # literal run
            plain, copy, offset = ((c & 0x1F) << 2) + 4, 0, 0
        elif c >= 0xC0:  # 4-byte long copy
            b2, b3, b4 = data[pos:pos + 3]
            pos += 3
            plain = c & 3
            copy = ((c & 0x0C) << 6) + b4 + 5
            offset = ((c & 0x10) << 12) + (b2 << 8) + b3 + 1
        elif c >= 0x80:  # 3-byte copy
            b2, b3 = data[pos:pos + 2]
            pos += 2
            plain = (b2 & 0xC0) >> 6
            copy = (c & 0x3F) + 4
            offset = ((b2 & 0x3F) << 8) + b3 + 1
        else:  # 2-byte copy
            b2 = data[pos]
            pos += 1
            plain = c & 3
            copy = ((c & 0x1C) >> 2) + 3
            offset = ((c & 0x60) << 3) + b2 + 1
        out += data[pos:pos + plain]
        pos += plain
        # byte-at-a-time: offset may overlap the bytes being written
        src = len(out) - offset
        if src < 0:
            raise ValueError("copy offset before start of output")
        for _ in range(copy):
            out.append(out[src])
            src += 1
    if pos < n:  # 0xFC-0xFF trailing-literal op
        plain = data[pos] & 3
        pos += 1
        out += data[pos:pos + plain]
    if len(out) != out_len:
        raise ValueError(f"decompressed {len(out)} bytes, header said {out_len}")
    return bytes(out)


# --- package -----------------------------------------------------------------

class Entry:
    __slots__ = ("type_id", "group", "instance", "instance_hi", "offset", "size",
                 "compressed", "uncompressed_size")

    def __init__(self, type_id, group, instance, instance_hi, offset, size):
        self.type_id, self.group = type_id, group
        self.instance, self.instance_hi = instance, instance_hi
        self.offset, self.size = offset, size
        self.compressed = False
        self.uncompressed_size = None


class Package:
    def __init__(self, path):
        self.path = Path(path)
        self.f = open(path, "rb")
        header = self.f.read(96)
        if header[:4] != b"DBPF":
            raise ValueError(f"{path}: not a DBPF file")
        (self.major, self.minor) = struct.unpack_from("<II", header, 4)
        if self.major >= 2:
            raise ValueError(f"{path}: DBPF v{self.major}.{self.minor} (v2 not supported)")
        (self.date_created, self.date_modified, self.index_major,
         count, index_offset, self.index_size, self.hole_count,
         hole_offset, hole_size, self.index_minor) = struct.unpack_from("<10I", header, 24)
        self.long_index = self.index_minor >= 2  # 7.1: extra instance-high dword

        self.f.seek(index_offset)
        rec = struct.Struct("<6I" if self.long_index else "<5I")
        raw = self.f.read(rec.size * count)
        self.entries = []
        for i in range(count):
            v = rec.unpack_from(raw, i * rec.size)
            if self.long_index:
                t, g, inst, inst_hi, off, size = v
            else:
                (t, g, inst, off, size), inst_hi = v, 0
            self.entries.append(Entry(t, g, inst, inst_hi, off, size))
        self._mark_compressed()

    def _mark_compressed(self):
        dir_entries = [e for e in self.entries if e.type_id == DIR_TYPE]
        listed = {}
        for d in dir_entries:
            data = self.read_raw(d)
            step = 20 if self.long_index else 16
            for off in range(0, len(data) - len(data) % step, step):
                v = struct.unpack_from("<%dI" % (step // 4), data, off)
                if self.long_index:
                    t, g, inst, inst_hi, usize = v
                else:
                    (t, g, inst, usize), inst_hi = v, 0
                listed[(t, g, inst, inst_hi)] = usize
        for e in self.entries:
            usize = listed.get((e.type_id, e.group, e.instance, e.instance_hi))
            if usize is None or e.type_id == DIR_TYPE:
                continue
            # verify leading bytes: DIR is keyed by TGI, duplicates make it lie
            head = self.read_raw(e, limit=9)
            if len(head) >= 6 and head[4] & 0x3E == 0x10 and head[5] == 0xFB:
                e.compressed = True
                e.uncompressed_size = usize

    def read_raw(self, entry, limit=None):
        self.f.seek(entry.offset)
        return self.f.read(entry.size if limit is None else min(limit, entry.size))

    def read(self, entry, raw=False):
        data = self.read_raw(entry)
        if entry.compressed and not raw:
            return qfs_decompress(data)
        return data

    def close(self):
        self.f.close()


# --- CLI ---------------------------------------------------------------------

def matches(e, args):
    if args.type is not None and e.type_id != args.type:
        return False
    if args.group is not None and e.group != args.group:
        return False
    if args.instance is not None and e.instance != args.instance:
        return False
    return True


def cmd_info(args):
    for path in args.package:
        pkg = Package(path)
        by_type = {}
        for e in pkg.entries:
            by_type[e.type_id] = by_type.get(e.type_id, 0) + 1
        ncomp = sum(e.compressed for e in pkg.entries)
        print(f"{path}: DBPF v{pkg.major}.{pkg.minor}, index "
              f"{'7.1' if pkg.long_index else '7.0'} (minor {pkg.index_minor}), "
              f"{len(pkg.entries)} entries ({ncomp} compressed), "
              f"{pkg.hole_count} holes")
        for tid, n in sorted(by_type.items(), key=lambda kv: -kv[1]):
            print(f"  {type_name(tid):>10}  {n}")
        pkg.close()


def cmd_ls(args):
    pkg = Package(args.package)
    print("TYPE        GROUP     INST-HI   INSTANCE  C  SIZE      UNCOMP")
    for e in pkg.entries:
        if not matches(e, args):
            continue
        print(f"{type_name(e.type_id):<10}  {e.group:08X}  {e.instance_hi:08X}  "
              f"{e.instance:08X}  {'C' if e.compressed else '.'}  {e.size:<8}  "
              f"{e.uncompressed_size if e.compressed else ''}")
    pkg.close()


def selected(pkg, args):
    return [e for e in pkg.entries if matches(e, args)]


def cmd_cat(args):
    pkg = Package(args.package)
    sel = selected(pkg, args)
    if not sel:
        sys.exit("no matching entry")
    if args.index is None and len(sel) > 1:
        sys.exit(f"{len(sel)} entries match; narrow with --group/--instance or pick --index 0..{len(sel) - 1}")
    e = sel[args.index or 0]
    sys.stdout.buffer.write(pkg.read(e, raw=args.raw))
    pkg.close()


def cmd_extract(args):
    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    for path in args.package:
        pkg = Package(path)
        sub = outdir / pkg.path.stem if len(args.package) > 1 else outdir
        sub.mkdir(exist_ok=True)
        n = fail = 0
        seen = {}
        for e in selected(pkg, args):
            tag = CATALOG.get(e.type_id, "").lower() or "bin"
            name = f"{e.type_id:08X}-{e.group:08X}-{e.instance_hi:08X}-{e.instance:08X}"
            dup = seen.get(name, 0)
            seen[name] = dup + 1
            if dup:
                name += f"~{dup}"  # duplicate TGIs are legal in real CC
            try:
                data = pkg.read(e, raw=args.raw)
            except ValueError as ex:
                print(f"  FAIL {name}: {ex}", file=sys.stderr)
                fail += 1
                continue
            (sub / f"{name}.{tag}").write_bytes(data)
            n += 1
        print(f"{path}: extracted {n} -> {sub}" + (f" ({fail} failed)" if fail else ""))
        pkg.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_filters(p):
        p.add_argument("--type", "-t", type=parse_type, help="type tag (SDNA) or hex id")
        p.add_argument("--group", "-g", type=parse_hex, help="group id, hex")
        p.add_argument("--instance", "-i", type=parse_hex, help="instance id, hex")

    p = sub.add_parser("info", help="header + per-type entry counts")
    p.add_argument("package", nargs="+")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("ls", help="list index entries")
    p.add_argument("package")
    add_filters(p)
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("cat", help="write one entry to stdout (decompressed)")
    p.add_argument("package")
    add_filters(p)
    p.add_argument("--raw", action="store_true", help="skip decompression")
    p.add_argument("--index", type=int, help="pick nth match when several")
    p.set_defaults(func=cmd_cat)

    p = sub.add_parser("x", help="extract entries to files")
    p.add_argument("package", nargs="+")
    add_filters(p)
    p.add_argument("-o", "--out", required=True, help="output directory")
    p.add_argument("--raw", action="store_true", help="skip decompression")
    p.set_defaults(func=cmd_extract)

    args = ap.parse_args()
    try:
        args.func(args)
    except BrokenPipeError:
        sys.exit(0)


if __name__ == "__main__":
    main()
