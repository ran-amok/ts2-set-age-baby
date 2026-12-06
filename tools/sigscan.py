#!/usr/bin/env python3
"""Would set-age-baby.asi arm on this exe?  A static replica of its resolve().

    sigscan.py <exe> [<exe> ...]
    sigscan.py --selftest <legacy-p8-exe> <uc-exe>

Per file, prints how many times each signature occurs in the executable
sections (what scan() walks) and the verdict the ASI's own checks would
reach for each of its four edits:

    legacy: branch 1 arm 1 exit 1 life 1  UC: branch 0 arm 0 life 0
      branch: legacy, jle at +00xxxxxx -> shared exit, would retarget  ...

The byte strings are read out of src/set-age-baby.c (the `pat_t *_SIG`
arrays, `ANY` a wildcard, and the exact `unsigned char` ones) on every run,
so this cannot drift from the ASI. The order and the post-match checks (the
appearance branch's signature names the build, Legacy tried first, and the
life section and the stale-face fix use that build's set; the jle must
target the same exit the sibling `jz` does; the life section immediate must
be 0 or 1; the UC bail block must start `8b 4c`; the UC arm must be stock or
patched and end in `jmp rel8`; the Set Age/Baby row goes in only where the
branch and the life section are both in, its string and push pair must each
be unique with a call after them, and the Toddler and Child rows must call
the same registrar; the stale-face fix's Age primitive must hold the
life-section arm within 0x600 bytes, have exactly one direct caller preceded
by the build's operand-byte push (`AGE_CALL_PRE` / `U_AGE_CALL_PRE`), and
RequestPreload must sit in exactly one aligned data slot) are re-implemented
here by hand -- keep them in step with the C.

ON DISK is the caveat: a wrapped
exe (SteamStub `.bind`, EA app `.ooa`) reads zero everywhere until its stub
decrypts .text at run time; `.text` entropy is printed so the two cases can
be told apart (~6.6 plaintext code, 8.000 ciphertext). A zero on a wrapped
exe says nothing about the build.

--selftest takes two exes whose live behaviour is on record -- an unwrapped
(decrypted) Legacy patch-8 Sims2EP9.exe, which the .asi armed as Legacy, and
the Ultimate Collection 1.17.0.66 Sims2EP9.exe, which it armed as UC -- and
fails unless each resolves to its own profile and only that one.
"""
import collections
import math
import os
import re
import struct
import sys

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src', 'set-age-baby.c')
SELFTEST_WANT = ('legacy', 'UC')     # --selftest's two exes, in that order


def arrays(src):
    """{name: [byte | None, ...]} for the `pat_t` signatures (None = ANY) and
    {name: bytes} for the exact `unsigned char` strings."""
    out = {}
    for kind, name, body in re.findall(r'static const (pat_t|unsigned char) (\w+)\[\]\s*=\s*\{(.*?)\};', src, re.S):
        body = re.sub(r'/\*.*?\*/', '', body, flags=re.S)
        toks = [None if t == 'ANY' else int(t, 0) for t in re.findall(r'ANY|0x[0-9a-fA-F]+|\b\d+\b', body)]
        out[name] = toks if kind == 'pat_t' else bytes(toks)
    return out


def regex(pat):
    assert pat[0] is not None, 'scan() compares pat[0] unmasked'
    return re.compile(b''.join(b'.' if b is None else re.escape(bytes([b])) for b in pat), re.S)


class PE:
    def __init__(self, d):
        self.d = d
        pe = struct.unpack_from('<I', d, 0x3c)[0]
        nsec = struct.unpack_from('<H', d, pe + 6)[0]
        opt = struct.unpack_from('<H', d, pe + 20)[0]
        so = pe + 24 + opt
        self.secs = []
        for i in range(nsec):
            name = d[so + 40 * i: so + 40 * i + 8].rstrip(b'\0').decode('latin-1')
            vs, va, rs, ra = struct.unpack_from('<IIII', d, so + 40 * i + 8)
            ch = struct.unpack_from('<I', d, so + 40 * i + 36)[0]
            self.secs.append((name, vs, va, rs, ra, ch))
        self.base = struct.unpack_from('<I', d, pe + 24 + 28)[0]

    def code(self, exec_=True):
        """(rva, bytes) of every executable section (exec_=False: every other
        section), as scan_sections() sees it (VirtualSize long; the tail past
        the raw data reads as zeros)."""
        for name, vs, va, rs, ra, ch in self.secs:
            if bool(ch & 0x20000000) == exec_:
                raw = self.d[ra:ra + min(rs, vs)]
                yield va, raw + b'\0' * max(0, vs - len(raw))

    def text_entropy(self):
        for name, vs, va, rs, ra, ch in self.secs:
            if name == '.text':
                t = self.d[ra:ra + rs]
                c = collections.Counter(t)
                return -sum(v / len(t) * math.log2(v / len(t)) for v in c.values())
        return float('nan')


def hits(pe, rx, exec_=True):
    """[(rva, bytes-from-match)] for every match, overlapping included."""
    out = []
    for va, b in pe.code(exec_):
        pos = 0
        while True:
            m = rx.search(b, pos)
            if not m:
                break
            out.append((va + m.start(), b, m.start()))
            pos = m.start() + 1
    return out


def s32(b, o):
    return struct.unpack_from('<i', b, o)[0]


def scan(path, A):
    pe = PE(open(path, 'rb').read())
    R = lambda n: regex(A[n + '_SIG'])
    h = {n: hits(pe, R(n)) for n in ('BRANCH', 'ARM', 'EXIT', 'LIFESEC', 'U_BRANCH', 'U_ARM', 'U_LIFESEC',
                                     'AGE', 'REQ', 'U_AGE', 'U_REQ')}
    counts = {n: len(v) for n, v in h.items()}
    verdict = {}

    # 1. appearance branch -- branch_attempt(), falling to the UC set only on 0 hits;
    #    whichever branch signature matches once names the build for parts 2 and 4
    if counts['BRANCH'] == 1:
        if counts['ARM'] != 1 or counts['EXIT'] != 1:
            verdict['branch'] = ('legacy', 'FAIL arm %d exit %d' % (counts['ARM'], counts['EXIT']))
        else:
            rva, b, o = h['BRANCH'][0]
            rel_at = o + 13 + 2
            target = rva + 13 + 2 + 4 + s32(b, rel_at)
            erva, eb, eo = h['EXIT'][0]
            exit_target = erva + 7 + 4 + s32(eb, eo + 7)
            baby = h['ARM'][0][0] + 5
            if target == baby:
                verdict['branch'] = ('legacy', 'ok, already patched (jle at +%08x)' % (rva + 13))
            elif target == exit_target:
                verdict['branch'] = ('legacy', 'ok, jle at +%08x -> shared exit +%08x, would retarget to Baby arm +%08x'
                                     % (rva + 13, exit_target, baby))
            else:
                verdict['branch'] = ('legacy', 'REFUSE: jle targets +%08x, neither exit +%08x nor arm +%08x'
                                     % (target, exit_target, baby))
    elif counts['BRANCH'] > 1:
        verdict['branch'] = ('legacy', 'FAIL ambiguous (%d)' % counts['BRANCH'])
    elif counts['U_BRANCH'] == 1 and counts['U_ARM'] == 1:
        rva, b, o = h['U_BRANCH'][0]
        bail = rva + 18
        baby = h['U_ARM'][0][0] + 4
        rel = baby - (bail + 2)
        first = b[o + 18:o + 20]
        if not -128 <= rel <= 127:
            verdict['branch'] = ('UC', 'REFUSE: rel8 out of range (%d)' % rel)
        elif first == bytes([0xeb, rel & 0xff]):
            verdict['branch'] = ('UC', 'ok, already patched (bail +%08x)' % bail)
        elif first == b'\x8b\x4c':
            verdict['branch'] = ('UC', 'ok, bail block +%08x would jmp to Baby arm +%08x' % (bail, baby))
        else:
            verdict['branch'] = ('UC', 'REFUSE: bail starts %s' % first.hex(' '))
    else:
        verdict['branch'] = (None, 'not found (legacy 0; UC branch %d arm %d)' % (counts['U_BRANCH'], counts['U_ARM']))

    # 2. life section -- lifesec_attempt(), the set of the build the branch named
    build = verdict['branch'][0]
    if build is None:
        verdict['life'] = (None, 'not attempted (no build named)')
    elif build == 'legacy':
        if counts['LIFESEC'] != 1:
            verdict['life'] = ('legacy', 'FAIL signature found %d times' % counts['LIFESEC'])
        else:
            rva, b, o = h['LIFESEC'][0]
            imm = struct.unpack_from('<I', b, o + 3)[0]
            verdict['life'] = ('legacy', {0: 'ok, imm at +%08x is 0, would write 1', 1: 'ok, already patched (+%08x)'}
                               .get(imm, 'REFUSE: imm %d at +%%08x' % imm) % (rva + 3))
    elif counts['U_LIFESEC'] != 1:
        verdict['life'] = ('UC', 'FAIL signature found %d times' % counts['U_LIFESEC'])
    else:
        rva, b, o = h['U_LIFESEC'][0]
        arm = b[o + 23:o + 32]
        if arm[8] != 0xeb:
            verdict['life'] = ('UC', 'REFUSE: arm does not end in jmp rel8')
        elif arm[:8] == A['U_LIFESEC_WANT']:
            verdict['life'] = ('UC', 'ok, already patched (+%08x)' % (rva + 23))
        elif arm[:8] == A['U_LIFESEC_STOCK']:
            verdict['life'] = ('UC', 'ok, arm at +%08x stock, would rewrite' % (rva + 23))
        else:
            verdict['life'] = ('UC', 'REFUSE: arm neither stock nor patched')

    # 3. the Set Age/Baby row -- row_attempt(); one method for every build, and only
    #    where parts 1 and 2 are both in (the row leads to the Baby case)
    def row_call(label, ident):
        s = hits(pe, re.compile(re.escape(label.encode() + b'\0')), exec_=False)
        if len(s) != 1:
            return None, 'string %r found %d times' % (label, len(s))
        sig = b'\x68' + struct.pack('<I', ident) + b'\x68' + struct.pack('<I', pe.base + s[0][0])
        ph = hits(pe, re.compile(re.escape(sig)))
        if len(ph) != 1:
            return None, 'push pair for %r found %d times' % (label, len(ph))
        rva, b, o = ph[0]
        k = b.find(b'\xe8', o + 10, o + 42)
        if k < 0:
            return None, 'no call within 32 bytes of the %r pushes' % label
        return (rva + k - o, rva + k - o + 5 + s32(b, k + 1)), None
    tod, why = row_call('Set Age/Toddler', 0x2010)
    chi, why2 = row_call('Set Age/Child', 0x2011)
    if not (verdict['branch'][1].startswith('ok') and verdict['life'][1].startswith('ok')):
        verdict['row'] = ('any', 'not added: the Baby case is not armed')
    elif not tod:
        verdict['row'] = ('any', 'not found: ' + why)
    elif not chi:
        verdict['row'] = ('any', 'REFUSE: ' + why2)
    elif tod[1] != chi[1]:
        verdict['row'] = ('any', 'REFUSE: Toddler row calls +%08x, Child row +%08x' % (tod[1], chi[1]))
    else:
        verdict['row'] = ('any', 'ok, call at +%08x -> registrar +%08x, would go through the stub'
                          % (tod[0], tod[1]))

    # 4. the stale-face fix -- stale_attempt(); the branch's build picks the set, and it
    #    runs once the life section has settled (its site is the cross-check)
    verdict['stale'] = stale(pe, h, counts, A, build)

    return pe, counts, verdict


def stale(pe, h, counts, A, profile):
    if profile is None:
        return (None, 'not attempted (no build named)')
    if profile == 'UC':
        p, AGE, REQ, LIFE, PRE = 'UC', 'U_AGE', 'U_REQ', 'U_LIFESEC', 'U_AGE_CALL_PRE'
    else:
        p, AGE, REQ, LIFE, PRE = 'legacy', 'AGE', 'REQ', 'LIFESEC', 'AGE_CALL_PRE'
    if counts[AGE] != 1 or counts[REQ] != 1:
        return (p, 'FAIL age prologue %d, RequestPreload %d' % (counts[AGE], counts[REQ]))
    age = h[AGE][0][0]
    req = h[REQ][0][0]
    if counts[LIFE] != 1 or not age <= h[LIFE][0][0] < age + 0x600:
        return (p, 'REFUSE: life-section arm not within 0x600 after the prologue +%08x' % age)
    pre = A[PRE]
    calls = []
    for va, b in pe.code():
        for m in re.finditer(b'\xe8', b):
            k = m.start()
            if k + 5 <= len(b) and va + k + 5 + s32(b, k + 1) == age:
                calls.append((va + k, b[max(0, k - len(pre)):k]))
    if len(calls) != 1:
        return (p, 'REFUSE: %d direct calls to the Age primitive +%08x' % (len(calls), age))
    if calls[0][1] != pre:
        return (p, 'REFUSE: the call +%08x is preceded by %s' % (calls[0][0], calls[0][1].hex(' ')))
    slots = [r for r, _, _ in hits(pe, re.compile(re.escape(struct.pack('<I', pe.base + req))), exec_=False)]
    if len(slots) != 1 or slots[0] & 3:
        return (p, 'REFUSE: RequestPreload +%08x in %d data slots %s' % (req, len(slots), [hex(x) for x in slots]))
    return (p, 'ok, Age primitive +%08x (call +%08x) and RequestPreload +%08x (slot +%08x) would be hooked'
            % (age, calls[0][0], req, slots[0]))


def resolved(verdict):
    """The profile every edit resolved to with an ok verdict, else None
    (the row edit is build-agnostic and does not vote)."""
    p = {v[0] for v in verdict.values() if v[0] != 'any'}
    ok = all(v[1].startswith('ok') for v in verdict.values())
    return p.pop() if ok and len(p) == 1 else None


def report(path, A):
    pe, c, v = scan(path, A)
    print('%s  [.text H %.3f]' % (path, pe.text_entropy()))
    print('  legacy: branch %d arm %d exit %d life %d age %d req %d   UC: branch %d arm %d life %d age %d req %d'
          % (c['BRANCH'], c['ARM'], c['EXIT'], c['LIFESEC'], c['AGE'], c['REQ'],
             c['U_BRANCH'], c['U_ARM'], c['U_LIFESEC'], c['U_AGE'], c['U_REQ']))
    for k in ('branch', 'life', 'row', 'stale'):
        print('  %-6s %-6s %s' % (k + ':', v[k][0] or '-', v[k][1]))
    r = resolved(v)
    print('  => %s' % ('ARMS (%s)' % r if r else 'stands down'))
    return r


def main(argv):
    A = arrays(open(SRC).read())
    if argv[:1] == ['--selftest']:
        if len(argv) != 3:
            print(__doc__.strip().splitlines()[3].strip(), file=sys.stderr)
            return 2
        bad = 0
        for path, want in zip(argv[1:], SELFTEST_WANT):
            got = report(path, A)
            if got != want:
                print('SELFTEST FAIL: %s resolved %r, want %r' % (path, got, want))
                bad += 1
        print('selftest: %s' % ('ok' if not bad else '%d failed' % bad))
        return 1 if bad else 0
    if not argv:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    for f in argv:
        report(f, A)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
