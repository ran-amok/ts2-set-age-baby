#!/usr/bin/env python3
"""Add "Age To Baby" to twojeffs' Sim Blender (0.94.3) Aging menu.

The Blender's `Aging.../Set Age (MA)` submenu is a dynamic pie menu: its
guardian `Interaction - Aging - Set Age - Test` (0x10F4) walks the Sims on the
lot and, for each, calls Add/Change Action String (prim 0x0032) once per
destination age with Temp 0 = the destination's life section taken from global
BCON "Person Ages" (0x7FD46CD0/0x0110: Toddler 2, Child 3, Teen 16, Adult 19,
Elder 51, Baby 1).  Choosing an entry pushes `*Force Age` onto that Sim, whose
action `Interaction - Aging - Set Age` (0x10F6) switches Param 1 — the same
life section — onto an Age primitive (0x0075) carrying the engine's operand
for that stage, then runs the Age Controller's `Sub - Set Next Age Data`.

Baby is absent from both switches, and only from them.  This adds it:

  STR# 0x012E  one new action-string line  `Aging.../Age To Baby.../$fullname`
  BHAV 0x10F4  two nodes appended: Temp0 := Const[Person Ages:5]; Add/Change
               Action String (that line) — wired in before the Toddler entry
  BHAV 0x10F6  two nodes appended: Param1 == Const[Person Ages:5] -> Age(13)
               -> the shared post-transition path — wired in before the
               Young Adult test; plus six more (below) that every Age arm,
               stock and new, now exits through on its way to node 46,
               and nine after them that every arm passes (THE RING)

Age(13) is the engine's Baby (two stringifiers in the patch-8 exe agree, and
EA's `DEBUG - Force Aging` calls it).  Every other resource is copied byte for
byte.  The output is uncompressed (the input's DIR is dropped because nothing
in the output is compressed), so it is larger than the original; it is
otherwise the same object with the same GUID (0x00006F3B) — saves that hold a
Blender keep it.

THE HEIGHT FLAGS (2026-10-22).  A Sim's Data[4] "allowed height flags" are
set once, at instantiation, by the global `Function - Init Person`
(0x7F01EC29/0x2000): entries 4, 6 and 7 of BCON `Standard Heights`
(0x7FD46CD0/0x0101) unconditionally, entry 5 (bit 0x10) only if the Sim is a
Baby or a Toddler, and Data[8] flag 16 (bit 0x8000, "strikable") on the
other arm.  Nothing in the game re-runs it on an age change, so a Sim ridden
down to Baby keeps the adult value 0x61 where a born baby reads 0x71 — and
`Snap Into` refuses to seat it in a carry slot (failure code 0x25: the
object's Data[4] shares no bit with the slot's height mask), which is the
"cannot be picked up" break (measured 2026-09-23).  The
same block that 0.94.3's arms share at node 46 now runs Init Person's rule
over again from the destination age in Param 1, so riding down sets the bit
and riding back up out of Baby clears it:

  BHAV 0x10F6  six nodes appended, every Age arm's exit rewired through them:
               MyObj[4] clrflag Const[Standard Heights:5];
               MyObj[8] setflag Lit[16];
               Param1 == Baby or Param1 == Toddler ->
                   MyObj[4] setflag Const[Standard Heights:5];
                   MyObj[8] clrflag Lit[16];
               -> node 46

THE RING (2026-12-04). A married or engaged Sim wears its ring as an object
snapped into its slot 13; ridden down to Baby, the ring hangs under the baby
and a lot load keeps it there; nor does a lot load give a married adult
resident without one a new ring (measured 2026-12-05). A Toddler or Child
keeps it on the hand, but sized for an adult's (seen in play, 2026-12-05). So after
the height block every arm goes through `ring_block`: if Param 1 is Baby,
Toddler or Child, a wedding or engagement ring in slot 13 is deleted
(`ring_drop`), as `Marriage - Break Up` deletes it. The marriage itself is
kept, so for any other destination it calls `Put Ring on Finger if Needed`
(0x032B, the ring's maker, which itself gives a ring only to an Adult or
older) on the Sim (`ring_put`): aged back up to Adult or Elder, a married or
engaged Sim has its ring again at once. For anyone else, and for a Sim still
wearing one, it does nothing. (Until 2026-12-05 16:00 the drop was on the
Baby arm only.)

A BABY AS THE SOURCE (2026-12-05). 0.94.3 never lists a Baby: the guardian
offers its user at any age but another Sim only when `Person Age > Baby`
(node 5), the action's pre-transition animation switch (nodes 11..20) has no
Baby arm and returns false for one, and `*Force Age` (TTAB item 7, pushed
onto the Sim being aged, hidden by `Hide Menu`) lacks the Baby life-stage
bit (0x10000 = flags2 bit 0) that the queue pickup tests. So:

  BHAV 0x10F4  node 5's `>` becomes `>=`: a Baby is listed. The Age To Baby
               entry goes through one more test, Local[2] == Baby, and for a
               Baby is added with flags 0x0200, as 0.94.3 adds every
               other entry for the Sim's own age.
  BHAV 0x10F6  node 19's false exit goes to one new node, MyPerson[58] ==
               Baby ? node 21 (the destination switch) : false. A Baby plays
               no pre-transition animation (there is no Baby arm to take).
  TTAB 0x0081  item 7's flags2 0x0030 -> 0x0031 (the Baby bit). The item is
               still hidden from every menu by its guard 0x0109 Hide Menu.

THE ENGINE MUST BE PATCHED OR THIS CRASHES THE GAME.  Age(13) on a living Sim
faults in the CAS outfit rebuild on every stock build; set-age-baby.asi (this
repo) is the fix for the Legacy Collection patch 8.  Without it, the menu entry
is a crash button.

The script fits exactly one input — Sim Blender 0.94.3 (`Sim Blender.package`,
sha256 8f57b734…), the final release from simbology.com, Wayback capture
2016-09-01 — and refuses anything else: the three resources it edits are
checked by hash before a byte is changed, because the node numbers it rewires
are positions in those exact trees (and the TTAB edit is at a fixed offset).

usage:
  simblender-baby.py <Sim Blender.package> <out.package>
"""

import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, 'lib'))
import bhav                                    # noqa: E402
import dbpf                                    # noqa: E402
import dbpf_write                              # noqa: E402

BHAV, STR, TTAB, DIR = 0x42484156, 0x53545223, 0x54544142, 0xE86B1EEF
LOCAL = 0xFFFFFFFF
GUARD, ACTION, ACTION_STRINGS, MENU = 0x10F4, 0x10F6, 0x012E, 0x0081

# What 0.94.3 ships, and the whole reason node numbers below can be literal.
EXPECT = {
    (BHAV, GUARD):          ('fb0920745d385c7fefb3ec92412e4ece', 37),
    (BHAV, ACTION):         ('e894b0797cc8be8afe6c9cc67ad7e2ab', 71),
    (STR, ACTION_STRINGS):  ('200e76bc9debf9bf9cd9faf4dc69eda9', 252),
    (TTAB, MENU):           ('620f2a6ee78da20523a66d9a545b1a80', 81),
}
# TTAB format 0x54, item 7 (`*Force Age`): action u2, guard u2, flags u2,
# flags2 u2 at this offset (found by walking the items in format 0x54).
FORCE_AGE_ITEM = 456
FORCE_AGE_STOCK = struct.pack('<HHHH', 0x10F6, 0x0109, 0x0E71, 0x0030)
TTAB_BABY_BIT2 = 0x0001                     # flag word bit 16 = life stage Baby

# Const operand, pjse packing: scope 2 (global) << 13 | table 0x10 << 7 | entry
PERSON_AGES_BABY = (2 << 13) | (0x10 << 7) | 5          # 0x4805
PERSON_AGES_TODDLER = (2 << 13) | (0x10 << 7) | 0       # 0x4800
PERSON_AGES_CHILD = (2 << 13) | (0x10 << 7) | 1         # 0x4801
# BCON `Standard Heights` 0x7FD46CD0/0x0101, entry 5 = bit number 5 (1-based,
# so Data[4] bit 4 = 0x10): the height class the carry slot accepts.
STANDARD_HEIGHTS_BABYTODDLER = (2 << 13) | (0x01 << 7) | 5   # 0x4085
STRIKABLE_FLAG = 16                                     # Data[8] bit 15, 1-based
AGE_BABY = 13
POST_TRANSITION = 46                                    # the arms' shared join
NEW_LINE = b'Aging.../Age To Baby.../$fullname'

T_RETURN_FALSE = 0xFFFE


def node(op, t, f, nv, operands):
    assert len(operands) <= 16
    return struct.pack('<HHHB', op, t, f, nv) + operands.ljust(16, b'\0')


def expr(lhs_owner, lhs, operator, rhs_owner, rhs):
    """Expression (0x0002) operands: lhs u2, rhs u2, flags u1, op u1, owners."""
    return struct.pack('<HHBBBB', lhs, rhs, 0, operator, lhs_owner, rhs_owner)


MYOBJ, LIT, TEMP, PARAM, STACKOBJID = 0x03, 0x07, 0x08, 0x09, 0x0A
MYPERSON, SOPERSON, MYSLOT, LOCALVAR, CONST = 0x12, 0x13, 0x14, 0x19, 0x1A
OP_GT, OP_ASSIGN, OP_EQ, OP_SETFLAG, OP_CLRFLAG, OP_GE = 0x00, 0x05, 0x02, 0x09, 0x0A, 0x0E
PERSON_AGE = 58                                         # Person Data: life section
OWN_AGE_FLAGS = 0x0200    # prim 0x0032 flags: what 0.94.3 gives the Sim's own age

# The marriage ring is an object of its own, snapped into the Sim's slot 13
# by `Init - Sim - Put Ring on Finger if Needed` (global 0x032B: married or
# engaged, Adult or older; its one caller is Init Person) and deleted from
# that slot by `Marriage - Break Up` (0x013B nodes 22..25).  Nothing touches
# it on an age change: on a Baby it hangs under the baby, and a lot load
# keeps it there.  Nor does a lot load give a married adult resident who has
# none a new one (measured 2026-12-05; why is not read).
WEDDING_RING, ENGAGEMENT_RING = 0xACD9F5FA, 0x8CB96585
RING_SLOT = 13
RING_PUT = 0x032B


def ring_drop(first, out):
    """Five nodes at `first`: delete a wedding or engagement ring in My slot
    13, Break Up's test and Remove Object Instance; -> `out` on every path.
    `ring_put` gives it back when the Sim is aged up again."""
    def test_type(guid):
        return struct.pack('<IHB', guid, 0, STACKOBJID)
    a = first
    return [
        node(0x0002, a + 1, a + 1, 0, expr(STACKOBJID, 0, OP_ASSIGN, MYSLOT, RING_SLOT)),
        node(0x0002, out, a + 2, 0, expr(STACKOBJID, 0, OP_EQ, LIT, 0)),
        node(0x0020, a + 4, a + 3, 0, test_type(ENGAGEMENT_RING)),
        node(0x0020, a + 4, out, 0, test_type(WEDDING_RING)),
        node(0x0012, out, out, 0, bytes([0x01, 0x00, 0x03])),   # stack object, as 0x013B
    ]


def ring_put(out):
    """One node: gosub 0x032B on Me, exactly as Init Person calls it (its node
    28, args MyObj[11]); -> `out` either way.  0x032B adds the ring to a
    married or engaged Sim of Adult or older and does nothing to anyone else;
    with the slot already holding a ring, its new one fails to snap and is
    deleted, so a second ring is never made."""
    return [node(RING_PUT, out, out, 1, bytes.fromhex('030b000a00000a00000a000001'))]


def ring_block(first, param, out):
    """Nine nodes at `first`, the block every Age arm passes after the height
    rule: Param[param] (the destination age) is Baby, Toddler or Child ?
    `ring_drop` : `ring_put`; -> `out` on every path.  Below Adult the ring
    goes (it floats under a Baby and is adult-sized on a Toddler's or Child's
    hand); 0x032B would not make one there anyway."""
    a, drop, put = first, first + 3, first + 8
    gate = [
        node(0x0002, drop, a + 1, 0, expr(PARAM, param, OP_EQ, CONST, PERSON_AGES_BABY)),
        node(0x0002, drop, a + 2, 0, expr(PARAM, param, OP_EQ, CONST, PERSON_AGES_TODDLER)),
        node(0x0002, drop, put, 0, expr(PARAM, param, OP_EQ, CONST, PERSON_AGES_CHILD)),
    ]
    block = gate + ring_drop(drop, out) + ring_put(out)
    assert len(block) == 9
    return block


def patch_bhav(data, appended, rewire, operands=None):
    """Append nodes (already packed), rewrite (node, field) -> target, and
    replace whole operand blocks {node: 16 bytes}."""
    name, fmt, nodes = bhav.decode(bytes(data))
    assert fmt == 0x8009, f'{name}: format {fmt:#x}, expected 0x8009'
    off, size = 77, 23
    out = bytearray(data[:off + len(nodes) * size])       # drop any trailer
    for idx, ops in (operands or {}).items():
        assert len(ops) == 16
        out[off + idx * size + 7:off + idx * size + 23] = ops
    for (idx, field), tgt in rewire.items():
        at = off + idx * size + (2 if field == 'T' else 4)
        struct.pack_into('<H', out, at, tgt)
    out += b''.join(appended)
    struct.pack_into('<H', out, 0x42, len(nodes) + len(appended))
    return bytes(out)


def patch_str(data, new_line):
    name = data[:64]
    fmt, cnt = struct.unpack_from('<HH', data, 64)
    out = bytearray(data)
    struct.pack_into('<H', out, 66, cnt + 1)
    out += b'\x01' + new_line + b'\0' + b'\0'              # lang 1 (US English)
    return bytes(out)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    src, dst = sys.argv[1:]
    pkg = dbpf.Package(src)
    resources = []
    edited = {}
    for e in pkg.entries:
        if e.type_id == DIR:
            continue
        data = pkg.read(e)
        key = (e.type_id, e.instance)
        if e.group == LOCAL and key in EXPECT:
            want_sha, want_n = EXPECT[key]
            got = hashlib.md5(data).hexdigest()
            if got != want_sha:
                sys.exit(f'{src}: resource {e.type_id:08X}/{e.instance:04X} is not the 0.94.3 '
                         f'one (md5 {got}, expected {want_sha}); this script fits only Sim '
                         f'Blender 0.94.3 and refuses to guess at anything else')
            edited[key] = (e, data)
        resources.append([e.type_id, e.group, e.instance, e.instance_hi, data])
    pkg.close()
    if len(edited) != len(EXPECT):
        sys.exit(f'{src}: the {len(EXPECT)} Set Age resources were not all found — is this Sim Blender?')

    # --- guardian: Baby entry before the Toddler one ------------------------
    g_entry, g_data = edited[(BHAV, GUARD)]
    _, _, g_nodes = bhav.decode(g_data)
    n = len(g_nodes)                                       # 37
    # node 11 `Local[1] += 1` flows into node 12 (Temp0 := Toddler); insert here
    assert g_nodes[11][0] == 0x0002 and g_nodes[11][1] == 12 and g_nodes[11][2] == 12
    assert g_nodes[12][4][:8] == expr(TEMP, 0, OP_ASSIGN, CONST, 0x4800), 'node 12 is not Temp0 := Toddler'
    str_fmt, str_cnt = struct.unpack_from('<HH', edited[(STR, ACTION_STRINGS)][1], 64)
    new_index = str_cnt                                    # 0-based line of the appended string
    word = new_index + 1                                   # prim 0x0032 stores index+1
    # node 5 lets another Sim in only above Baby; node 13 is the stock shape
    # of the own-age test the Baby entry copies (Local[2] = the Sim's age)
    assert g_nodes[5][4] == expr(SOPERSON, PERSON_AGE, OP_GT, CONST, PERSON_AGES_BABY).ljust(16, b'\0')
    assert g_nodes[13][4][:8] == expr(LOCALVAR, 2, OP_EQ, CONST, 0x4800)
    assert g_nodes[15][4][2:4] == struct.pack('<H', OWN_AGE_FLAGS)
    guard_new = [
        node(0x0002, n + 2, n + 2, 0, expr(TEMP, 0, OP_ASSIGN, CONST, PERSON_AGES_BABY)),
        node(0x0032, 12, 12, 2, bytes(14) + struct.pack('<H', word)),
        node(0x0002, n + 3, n + 1, 0, expr(LOCALVAR, 2, OP_EQ, CONST, PERSON_AGES_BABY)),
        node(0x0032, 12, 12, 2, bytes(2) + struct.pack('<H', OWN_AGE_FLAGS)
             + bytes(10) + struct.pack('<H', word)),
    ]
    g_out = patch_bhav(g_data, guard_new, {(11, 'T'): n, (11, 'F'): n}, {
        5: expr(SOPERSON, PERSON_AGE, OP_GE, CONST, PERSON_AGES_BABY).ljust(16, b'\0')})

    # --- action: Baby arm before the Young Adult test -----------------------
    a_entry, a_data = edited[(BHAV, ACTION)]
    _, _, a_nodes = bhav.decode(a_data)
    m = len(a_nodes)                                       # 71
    # node 34 `Param1 == Elder` falls through (F) to node 37 `Param1 == 64` (YA)
    assert a_nodes[34][4][:8] == expr(PARAM, 1, OP_EQ, CONST, 0x4804) and a_nodes[34][2] == 37
    assert a_nodes[37][4][:8] == expr(PARAM, 1, OP_EQ, 0x07, 64)
    # the Toddler arm's shape: Age(2) -> 46 (post-transition path), F -> return false
    assert a_nodes[22][0] == 0x0075 and a_nodes[22][4][0] == 2 and a_nodes[22][1] == 46 \
        and a_nodes[22][2] == T_RETURN_FALSE
    # Every arm joins at node 46; the height re-bake goes in front of it. Find
    # the edges by scanning rather than listing them, and assert the set is the
    # one 0.94.3 has, so a different tree cannot be half-rewired.
    assert a_nodes[POST_TRANSITION][4][:8] == expr(TEMP, 0, OP_ASSIGN, LIT, 23083)
    into_46 = {(i, f) for i, nd in enumerate(a_nodes)
               for f, link in (('T', nd[1]), ('F', nd[2])) if link == POST_TRANSITION}
    assert into_46 == {(22, 'T'), (25, 'T'), (25, 'F'), (29, 'T'), (29, 'F'), (30, 'T'),
                       (30, 'F'), (33, 'T'), (33, 'F'), (36, 'T'), (36, 'F'), (45, 'T')}, into_46
    h = m + 2                                              # the re-bake block
    action_new = [
        node(0x0002, m + 1, 37, 0, expr(PARAM, 1, OP_EQ, CONST, PERSON_AGES_BABY)),
        node(0x0075, h, T_RETURN_FALSE, 0, bytes([AGE_BABY])),
        # h+0..h+5: Init Person's height rule, re-run from the destination age
        node(0x0002, h + 1, h + 1, 0, expr(MYOBJ, 4, OP_CLRFLAG, CONST, STANDARD_HEIGHTS_BABYTODDLER)),
        node(0x0002, h + 2, h + 2, 0, expr(MYOBJ, 8, OP_SETFLAG, LIT, STRIKABLE_FLAG)),
        node(0x0002, h + 4, h + 3, 0, expr(PARAM, 1, OP_EQ, CONST, PERSON_AGES_BABY)),
        node(0x0002, h + 4, h + 6, 0, expr(PARAM, 1, OP_EQ, CONST, PERSON_AGES_TODDLER)),
        node(0x0002, h + 5, h + 5, 0, expr(MYOBJ, 4, OP_SETFLAG, CONST, STANDARD_HEIGHTS_BABYTODDLER)),
        node(0x0002, h + 6, h + 6, 0, expr(MYOBJ, 8, OP_CLRFLAG, LIT, STRIKABLE_FLAG)),
    ] + ring_block(h + 6, 1, POST_TRANSITION)              # h+6..h+14, every arm
    # A Baby as the source: node 19 (`MyPerson[58] == Elder`, the last arm of
    # the pre-transition animation switch) returns false on a miss.
    assert a_nodes[19][4][:8] == expr(MYPERSON, PERSON_AGE, OP_EQ, CONST, 0x4804) \
        and a_nodes[19][2] == T_RETURN_FALSE and a_nodes[20][1] == 21
    b = m + len(action_new)
    action_new.append(node(0x0002, 21, T_RETURN_FALSE, 0,
                           expr(MYPERSON, PERSON_AGE, OP_EQ, CONST, PERSON_AGES_BABY)))
    rewire = {(34, 'F'): m, (19, 'F'): b}
    rewire.update({edge: h for edge in into_46})
    a_out = patch_bhav(a_data, action_new, rewire)

    # --- the string ---------------------------------------------------------
    s_entry, s_data = edited[(STR, ACTION_STRINGS)]
    s_out = patch_str(s_data, NEW_LINE)

    # --- *Force Age may be queued on a Baby -----------------------------------
    t_entry, t_data = edited[(TTAB, MENU)]
    at = FORCE_AGE_ITEM
    assert t_data[at:at + 8] == FORCE_AGE_STOCK, t_data[at:at + 8].hex()
    t_out = bytearray(t_data)
    struct.pack_into('<H', t_out, at + 6, 0x0030 | TTAB_BABY_BIT2)
    t_out = bytes(t_out)

    for r in resources:
        k = (r[0], r[2])
        if r[1] == LOCAL and k in edited:
            r[4] = {(BHAV, GUARD): g_out, (BHAV, ACTION): a_out,
                    (STR, ACTION_STRINGS): s_out, (TTAB, MENU): t_out}[k]
    resources = [tuple(r) for r in resources]
    dbpf_write.write_package(dst, resources)
    dbpf_write.verify(dst, resources)

    print(f'source   {src}')
    print(f'         sha256 {hashlib.sha256(open(src, "rb").read()).hexdigest()}')
    print(f'guardian 0x{GUARD:04X}  {n} -> {n + len(guard_new)} nodes; node 5: SOPerson[58] >= Baby '
          f'(was >); node 11 -> {n}; {n}: Temp0 := Const[G:0x0110:5]; {n + 2}: Local[2] == Baby ? '
          f'{n + 3} : {n + 1}; {n + 1}/{n + 3}: AddActionString line {new_index} (flags 0 / '
          f'{OWN_AGE_FLAGS:#06x}) -> 12')
    print(f'action   0x{ACTION:04X}  {m} -> {m + len(action_new)} nodes; node 34.F -> {m}; {m}: Param1 == '
          f'Const[G:0x0110:5] ? {m + 1} : 37; {m + 1}: Age({AGE_BABY}) -> {h}')
    print(f'         {h + 6}..{h + 8}: Param1 == Baby|Toddler|Child ? {h + 9} : {h + 14}; '
          f'{h + 9}..{h + 13}: My slot {RING_SLOT} holds a wedding or engagement ring ? '
          f'Remove Object Instance -> 46')
    print(f'         {h + 14}: gosub {RING_PUT:#06x} (Put Ring on Finger if Needed) on Me -> 46')
    print(f'         node 19.F -> {b}: MyPerson[58] == Baby ? 21 : false (a Baby source, no animation)')
    print(f'         {h}..{h + 5}: height re-bake (MyObj[4] clr/set Const[G:0x0101:5], MyObj[8] '
          f'set/clr Lit[16], on Param1 == Baby|Toddler) -> {h + 6}; '
          f'{len(into_46)} stock edges into 46 rewired -> {h}')
    print(f'strings  0x{ACTION_STRINGS:04X}  {str_cnt} -> {str_cnt + 1} lines; [{new_index}] {NEW_LINE.decode()!r}')
    print(f'ttab     0x{MENU:04X}  item 7 (*Force Age) flags2 0x0030 -> {0x0030 | TTAB_BABY_BIT2:#06x} (Baby)')
    print(f'wrote    {dst}  ({os.path.getsize(dst)} B, {len(resources)} resources, read-back OK)')
    print(f'         sha256 {hashlib.sha256(open(dst, "rb").read()).hexdigest()}')


if __name__ == '__main__':
    main()
