#!/usr/bin/env python3
"""staleshape.py — find (and repair) a Sim whose face flashes blue after aging
back into an age it was aged down from.

The engine's age-down re-bake re-mints a made Sim's custom face parts for the
new age and every later one: a fresh `ss_customPart_0x<id>_<age>_<gender>_cmpm`
TXMT per age, and each SHPE repointed at it — except the SHPE of the age the
Sim was AT, which keeps naming its old, now-deleted material. Nothing draws
that shape while the Sim is younger; when it grows back into that age the
face renders with the blue "unknown material name" shader, and no save or
reload rebuilds it. Stock behaviour: a 2020 hood made years before this mod
carries it (found 2026-11-30).

    staleshape.py <Characters-dir | package> ...
        one line per Sim with a SHPE naming a missing face material, then a
        total; exit 0 if none, 1 if any
    staleshape.py --fix <out-dir> <package> ...
        write a repaired copy of each listed package into <out-dir>: every
        stale reference is repointed at the one material of the same
        <age>_<gender> that no shape names. Refuses (and writes nothing for
        that package) when that material is not unique or the names differ
        in length. The output is uncompressed (lib/dbpf_write.py); the
        game recompresses on its next save. Never writes over its input.

Install the repaired file with the game closed, over the original in
`Neighborhoods/<hood>/Characters/`, keeping a backup.

Calibration (2026-11-30): over 4,786 made Sims in our test neighborhoods, 5
flagged — all of them aged-down Sims (three 2020 teens, two setage-baby
babies) — and 4,781 clean; a case read by hand beforehand flags.
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lib'))
import dbpf  # noqa: E402

SHPE, TXMT = 0xFC6EB1F7, 0x49596978
REF = re.compile(rb'face!(ss_custompart_0x[0-9a-f]+_(\d+_\d+)_cmpm)', re.I)
MAT = re.compile(rb'!(ss_custompart_0x[0-9a-f]+_(\d+_\d+)_cmpm)_txmt', re.I)


def scan(path):
    """-> (pkg, shapes [(entry, data, [(name, suffix)])], mats {name: suffix})"""
    pkg = dbpf.Package(path)
    shapes, mats = [], {}
    for e in pkg.entries:
        if e.type_id == SHPE:
            d = pkg.read(e)
            refs = [(m.group(1).lower().decode(), m.group(2).decode())
                    for m in REF.finditer(d)]
            if refs:
                shapes.append((e, d, refs))
        elif e.type_id == TXMT:
            for m in MAT.finditer(pkg.read(e)):
                mats[m.group(1).lower().decode()] = m.group(2).decode()
    return pkg, shapes, mats


def stale(shapes, mats):
    return [(e, n, s) for e, d, refs in shapes for n, s in refs if n not in mats]


def plan_fix(shapes, mats):
    """-> {(type, group, instance, instance_hi): new data}, or raise ValueError"""
    named = {n for _, _, refs in shapes for n, _ in refs}
    out = {}
    for e, d, refs in shapes:
        new = d
        for n, s in refs:
            if n in mats:
                continue
            cands = [m for m, ms in mats.items() if ms == s and m not in named]
            if len(cands) != 1:
                raise ValueError(f'{n}: {len(cands)} unreferenced {s} materials')
            if len(cands[0]) != len(n):
                raise ValueError(f'{n} -> {cands[0]}: length differs')
            i = new.lower().find(n.encode())
            assert i >= 0
            new = new[:i] + cands[0].encode() + new[i + len(n):]
            print(f'   {n} -> {cands[0]}')
        if new is not d:
            out[(e.type_id, e.group, e.instance, e.instance_hi)] = new
    return out


def expand(args):
    for a in args:
        if os.path.isdir(a):
            for f in sorted(os.listdir(a)):
                if f.lower().endswith('.package'):
                    yield os.path.join(a, f)
        else:
            yield a


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('paths', nargs='+')
    ap.add_argument('--fix', metavar='OUT_DIR')
    a = ap.parse_args()
    sims = bad = 0
    for p in expand(a.paths):
        pkg, shapes, mats = scan(p)
        if not shapes:
            continue
        sims += 1
        st = stale(shapes, mats)
        if not st:
            continue
        bad += 1
        print(f'{p}: {len(shapes)} face shapes, stale: '
              + ' '.join(n for _, n, _ in st))
        if a.fix:
            dst = os.path.join(a.fix, os.path.basename(p))
            if os.path.abspath(dst) == os.path.abspath(p):
                sys.exit('refusing to write over the input')
            try:
                repl = plan_fix(shapes, mats)
            except ValueError as ex:
                print(f'   REFUSED: {ex}')
                continue
            import dbpf_write as w
            res = []
            for e in pkg.entries:
                if e.type_id == 0xE86B1EEF:      # DIR: output is uncompressed
                    continue
                k = (e.type_id, e.group, e.instance, e.instance_hi)
                res.append(k + (repl.get(k) or pkg.read(e),))
            os.makedirs(a.fix, exist_ok=True)
            w.write_package(dst, res)
            _, s2, m2 = scan(dst)
            assert not stale(s2, m2), 'repair did not take'
            print(f'   wrote {dst}')
    print(f'{sims} Sims with face parts, {bad} with a stale face shape')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
