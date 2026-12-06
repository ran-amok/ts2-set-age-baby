#!/usr/bin/env python3
"""Build setagebaby.package: the data half of `agesimscheat on` -> Set Age -> Baby.

The cheat's pie menu rows are registered by the exe; every stock row is a
one-node tree in the Person SemiGlobal (group 0x7F01EC29) that gosubs
`DEBUG - Set Age - Push or Run` (0x22EF) with a Person Ages constant, and
that tree runs `DEBUG - Set Age` (0x22EE) on the target Sim, which switches
the constant onto an Age primitive.  set-age-baby.asi adds the sixth row,
`Set Age/Baby`, naming 0x22EF directly with Param 0 = 1 (Person Ages[5]) —
a new row tree in that group would be the obvious shape, but a row naming a
new SemiGlobal instance (0x2BAB) enqueued and silently did nothing (measured
once, 2026-11-16).  So one resource:

  BHAV 0x7F01EC29/0x22EE        `DEBUG - Set Age`, overridden:
        node 8 (Param0 == Elder)'s false exit -> 27;
        27: Param0 == Const[Person Ages:5] ? 28 : return false
        28: Age(13) -> 29
        29..34: Init Person's height rule re-run from the destination age
                (MyObj[4] clr/set Const[Standard Heights:5], MyObj[8]
                set/clr Lit[16]; Baby or Toddler set the carry bit) -> 35
        35..37: Param0 == Baby, Toddler or Child ? 38 : 43
        38..42: a wedding or engagement ring in My slot 13 is deleted
                (simblender-baby.py's `ring_drop`, Break Up's test) -> 25
        43: gosub `Init - Sim - Put Ring on Finger if Needed` (0x032B) on
            Me, Init Person's own call (`ring_put`) -> 25
        and the five stock Age arms' exits (nodes 3, 9-12 -> 25) go through
        29 as well, so riding back up out of Baby clears the bit.

The height rule is the same one simblender-baby.py adds to the Blender, and
for the same reason (README, "Being carried"): a Sim ridden down keeps its
adult Data[4] and cannot be carried.
The ring block is the Blender's too (simblender-baby.py, THE RING): a married
Sim's ring is an object in its slot 13, which hangs under a baby and survives
a lot load, and is adult-sized on a Toddler's or Child's hand, so it is
deleted below Adult; 0x032B, the ring's maker, gives it back on the way up
(it acts only on a married or engaged Sim of Adult or older without one).

The source is EA's 0x22EE as SP9 ships it (identical bytes on
Legacy and the Ultimate Collection, pinned by hash below; it has been the same
since Pets); anything else is refused, since the node numbers here are
positions in that exact tree.

usage:
  cheat-baby-package.py <objects.package (SP9)> <out.package>
"""

import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'lib'))
import bhav                                    # noqa: E402
import dbpf                                    # noqa: E402
import dbpf_write                              # noqa: E402
from importlib import import_module            # noqa: E402
sb = import_module('simblender-baby')          # node/expr encoders, constants

BHAV = 0x42484156
PERSON_SG = 0x7F01EC29
SET_AGE = 0x22EE

EXPECT = {
    SET_AGE:     ('b90c056048ee', 27),
}
JOIN = 25                                      # Temp0 := 23083, the arms' shared exit
ELDER_TEST = 8
T_RETURN_FALSE, T_ERROR = 0xFFFE, 0xFFFC
PARAM0 = 0


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1], sys.argv[2]
    pkg = dbpf.Package(src)
    got = {}
    for e in pkg.entries:
        if e.type_id == BHAV and e.group == PERSON_SG and e.instance in EXPECT:
            got[e.instance] = (e, pkg.read(e))
    for inst, (h, n) in EXPECT.items():
        if inst not in got:
            sys.exit(f'{src}: no BHAV {PERSON_SG:#x}/{inst:#x} — not an SP9 objects.package')
        data = got[inst][1]
        if hashlib.sha256(data).hexdigest()[:12] != h:
            sys.exit(f'{src}: BHAV {inst:#x} is not the SP9 tree this was written against; refusing')
        assert bhav.decode(bytes(data))[2].__len__() == n

    # --- DEBUG - Set Age ----------------------------------------------------
    data = got[SET_AGE][1]
    _, _, nodes = bhav.decode(bytes(data))
    m = len(nodes)                                         # 27
    h = m + 2
    assert nodes[ELDER_TEST][4][:8] == sb.expr(sb.PARAM, PARAM0, sb.OP_EQ, sb.CONST, 0x4804)
    assert nodes[ELDER_TEST][2] == T_RETURN_FALSE
    assert nodes[JOIN][4][:8] == sb.expr(sb.TEMP, 0, sb.OP_ASSIGN, sb.LIT, 23083)
    into_join = {(i, f) for i, nd in enumerate(nodes)
                 for f, tgt in (('T', nd[1]), ('F', nd[2])) if tgt == JOIN}
    arms = {i for i, nd in enumerate(nodes) if nd[0] == 0x0075}
    assert {i for i, _ in into_join} == arms == {3, 9, 10, 11, 12}, (into_join, arms)

    E, MYOBJ, LIT, PARAM, CONST = sb.expr, sb.MYOBJ, sb.LIT, sb.PARAM, sb.CONST
    SH5, BABY, TODDLER, STRIKE = (sb.STANDARD_HEIGHTS_BABYTODDLER, sb.PERSON_AGES_BABY,
                                  sb.PERSON_AGES_TODDLER, sb.STRIKABLE_FLAG)
    new = [
        sb.node(0x0002, m + 1, T_RETURN_FALSE, 0, E(PARAM, PARAM0, sb.OP_EQ, CONST, BABY)),
        sb.node(0x0075, h, T_ERROR, 0, bytes([sb.AGE_BABY])),
        sb.node(0x0002, h + 1, h + 1, 0, E(MYOBJ, 4, sb.OP_CLRFLAG, CONST, SH5)),
        sb.node(0x0002, h + 2, h + 2, 0, E(MYOBJ, 8, sb.OP_SETFLAG, LIT, STRIKE)),
        sb.node(0x0002, h + 4, h + 3, 0, E(PARAM, PARAM0, sb.OP_EQ, CONST, BABY)),
        sb.node(0x0002, h + 4, h + 6, 0, E(PARAM, PARAM0, sb.OP_EQ, CONST, TODDLER)),
        sb.node(0x0002, h + 5, h + 5, 0, E(MYOBJ, 4, sb.OP_SETFLAG, CONST, SH5)),
        sb.node(0x0002, h + 6, h + 6, 0, E(MYOBJ, 8, sb.OP_CLRFLAG, LIT, STRIKE)),
    ] + sb.ring_block(h + 6, PARAM0, JOIN)                 # every arm
    rewire = {(ELDER_TEST, 'F'): m}
    rewire.update({edge: h for edge in into_join})
    set_age = sb.patch_bhav(data, new, rewire)

    e = got[SET_AGE][0]
    resources = [
        (BHAV, PERSON_SG, SET_AGE, e.instance_hi, set_age),
    ]
    dbpf_write.write_package(dst, resources)
    dbpf_write.verify(dst, resources)

    print(f'source   {src}')
    print(f'set age  {PERSON_SG:#010x}/{SET_AGE:#06x} {m} -> {m + len(new)} nodes; node {ELDER_TEST}.F -> {m}; '
          f'{m}: Param0 == Const[G:0x0110:5] ? {m + 1}; {m + 1}: Age({sb.AGE_BABY}) -> {h}; '
          f'{h}..{h + 5}: height re-bake -> {h + 6}; {h + 6}..{h + 8}: Param0 == Baby|Toddler|Child ? '
          f'{h + 9} : {h + 14}; {h + 9}..{h + 13}: ring in My slot {sb.RING_SLOT} deleted -> {JOIN}; '
          f'{h + 14}: gosub {sb.RING_PUT:#06x} on Me -> {JOIN}; '
          f'{len(into_join)} arm exits rewired -> {h}')
    print(f'wrote    {dst}  ({os.path.getsize(dst)} B, read-back OK)')
    print(f'         sha256 {hashlib.sha256(open(dst, "rb").read()).hexdigest()}')


if __name__ == '__main__':
    main()
