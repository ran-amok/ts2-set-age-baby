#!/usr/bin/env python3
"""BHAV disassembler + global-call census over DBPF packages.

Reads BHAV resources via dbpf.py (beside this file) and decodes the
instruction list using the format ladder: per-node
opcode u2, true/false link targets u1 each below format 0x8007 and u2 at
>=0x8007, node-version byte at >=0x8005, operands 8 bytes below 0x8003 and
16 at >=0x8003; instructions start at 76, or 77 at 0x8009 (the header
cache-flags byte).

Opcodes < 0x0100 are primitives; >= 0x0100 name a global BHAV instance, which
is how `callers` finds every tree that gosubs a given global.

Usage:
  bhav.py dis <pkg> [--group G] [--instance I]        disassemble matching BHAVs
  bhav.py callers <target> <pkg>...                   list BHAVs calling global <target>

Examples:
  # what does the "Lot - Full of Sims?" global look like in shipping data
  bhav.py dis TSData/Res/Objects/objects.package \
      --group 0x7FD46CD0 --instance 0x177

  # every tree in an EP's objects.package that calls it
  bhav.py callers 0x177 TSData/Res/Objects/objects.package
"""

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dbpf  # noqa: E402

BHAV_TYPE = 0x42484156

# Expression (0x0002) operand decoding. Operators calibrated against shipping
# data: 0x05 is := (every out-param store), 0x03 is += (the counter increments
# in "Lot - Full of Sims?"), 0x01 is < (the litter-size threshold ladder in
# "Pregnancy - Pet - Birth How Many?"). The rest are left as raw hex rather
# than guessed.
OPERATORS = {0x00: '>', 0x01: '<', 0x02: '==', 0x03: '+=', 0x04: '-=',
             0x05: ':=', 0x06: '*=', 0x07: '/=', 0x08: 'flag?', 0x09: 'setflag',
             0x0A: 'clrflag', 0x0B: '++<', 0x0C: 'mod=', 0x0D: 'and=', 0x0E: '>=',
             0x0F: '<=', 0x10: '!=', 0x11: '-->', 0x12: 'or=', 0x13: 'xor=',
             0x14: 'abs', 0x15: ':=32'}
# Data owners per the 52-row simswiki operand table.
# 0x08 is Temp and 0x09 is Param — an earlier revision here had them swapped.
OWNERS = {0x00: 'MyAttr', 0x01: 'SOAttr', 0x02: 'MySemiAttr', 0x03: 'MyObj',
          0x04: 'StackObj', 0x06: 'Global', 0x07: 'Lit', 0x08: 'Temp',
          0x09: 'Param', 0x0A: 'StackObjID', 0x0B: 'Temp[Temp]', 0x0E: 'MyMotive',
          0x0F: 'SOMotive', 0x10: 'SOSlot', 0x12: 'MyPerson', 0x13: 'SOPerson',
          0x14: 'MySlot', 0x15: 'SODef', 0x18: 'Room[Temp0]', 0x19: 'Local',
          0x1A: 'Const'}

SPECIAL = {0xFFFC: 'ERROR', 0xFFFD: 'TRUE', 0xFFFE: 'FALSE'}


def decode(data):
    """-> (name, format, [(opcode, true, false, nodever, operands), ...]) or None."""
    if len(data) < 0x4C:
        return None
    fmt, count = struct.unpack_from('<HH', data, 0x40)
    if not 0x8000 <= fmt <= 0x8009:
        return None
    if fmt >= 0x8007:
        size, off, wide = 23, (77 if fmt >= 0x8009 else 76), True
    elif fmt >= 0x8005:
        size, off, wide = 21, 76, False
    elif fmt >= 0x8003:
        size, off, wide = 20, 76, False
    else:
        size, off, wide = 12, 76, False
    nodes = []
    for i in range(count):
        b = data[off + i * size:off + (i + 1) * size]
        if len(b) < size:
            return None
        if wide:
            op, t, f = struct.unpack_from('<HHH', b, 0)
            nodes.append((op, t, f, b[6], b[7:]))
        else:
            op = struct.unpack_from('<H', b, 0)[0]
            t, f = (SPECIAL.get(0xFF00 | x, x) if x >= 0xFC else x for x in (b[2], b[3]))
            t = {0xFC: 0xFFFC, 0xFD: 0xFFFD, 0xFE: 0xFFFE}.get(b[2], b[2])
            f = {0xFC: 0xFFFC, 0xFD: 0xFFFD, 0xFE: 0xFFFE}.get(b[3], b[3])
            nodes.append((op, t, f, b[4] if fmt >= 0x8005 else 0,
                          b[5:] if fmt >= 0x8005 else b[4:]))
    return data[:64].split(b'\0')[0].decode('latin1'), fmt, nodes


def const_ref(v):
    """Render a Const (owner 0x1A) operand as <scope>:<BCON instance>:<entry>."""
    entry = v & 0x7F
    table = ((v >> 7) & 0x3F) | ((v >> 9) & 0x40)
    scope = (v >> 13) & 0x3
    base = {0: 0x1000, 1: 0x2000, 2: 0x0100}.get(scope)
    if base is None:
        return f'Const[?{v:#06x}]'
    return f'Const[{"PSG"[scope]}:{base + table:#06x}:{entry}]'


def operand_ref(owner, value):
    if owner == 0x1A:
        return const_ref(value)
    return f'{OWNERS.get(owner, hex(owner))}[{value}]'


def target(x):
    return SPECIAL.get(x, str(x))


def each_bhav(paths, group=None, instance=None):
    for path in paths:
        try:
            pkg = dbpf.Package(path)
        except Exception as exc:                       # noqa: BLE001
            print(f'skip {path}: {exc}', file=sys.stderr)
            continue
        for e in pkg.entries:
            if e.type_id != BHAV_TYPE:
                continue
            if group is not None and e.group != group:
                continue
            if instance is not None and e.instance != instance:
                continue
            try:
                data = pkg.read(e)
            except Exception:                          # noqa: BLE001
                continue
            got = decode(data)
            if got:
                yield path, e, got
        pkg.close()


def cmd_dis(args):
    for _, e, (name, fmt, nodes) in each_bhav(args.pkg, args.group, args.instance):
        print(f'=== {name!r}  0x{e.group:08X}/0x{e.instance:04X} '
              f'fmt=0x{fmt:04X} nodes={len(nodes)}')
        for i, (op, t, f, nv, ops) in enumerate(nodes):
            extra = ''
            if op == 0x0002 and len(ops) >= 8:
                lhs, rhs = struct.unpack_from('<HH', ops, 0)
                extra = (f'   {operand_ref(ops[6], lhs)} '
                         f'{OPERATORS.get(ops[5], hex(ops[5]))} '
                         f'{operand_ref(ops[7], rhs)}')
            print(f'  {i:3}: op=0x{op:04X} nv={nv} T={target(t)} F={target(f)}{extra}')
        print()


def cmd_callers(args):
    seen = {}
    for path, e, (name, _fmt, nodes) in each_bhav(args.pkg):
        if any(op == args.target for op, *_ in nodes):
            seen.setdefault((e.group, e.instance, name), set()).add(os.path.basename(path))
    for (g, i, name), _where in sorted(seen.items()):
        print(f'0x{g:08X}/0x{i:04X}  {name!r}')
    print(f'\n{len(seen)} distinct BHAVs call global 0x{args.target:04X}')


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    d = sub.add_parser('dis')
    d.add_argument('pkg', nargs='+')
    d.add_argument('--group', type=lambda s: int(s, 0))
    d.add_argument('--instance', type=lambda s: int(s, 0))
    d.set_defaults(func=cmd_dis)
    c = sub.add_parser('callers')
    c.add_argument('target', type=lambda s: int(s, 0))
    c.add_argument('pkg', nargs='+')
    c.set_defaults(func=cmd_callers)
    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
