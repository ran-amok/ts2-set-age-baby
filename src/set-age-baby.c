/* set-age-baby.asi — make The Sims 2's Baby life stage reachable from Set Age.
 *
 * The engine's Age primitive (SimAntics 0x0075) has a Baby case: operand 13.
 * EA's own data calls it (DEBUG - Force Aging in the Pets SemiGlobal), and the
 * stringifiers name it.  But sending a living Sim there CRASHES the game, and
 * with the crash fixed it raises an object error.  Each is one comparison in
 * the executable.  This makes four edits, in memory at load, none on disk:
 *
 *   1. the appearance branch    the crash
 *   2. the life section         the object error
 *   3. the Set Age/Baby row     the way in, on `agesimscheat`'s own menu
 *   4. the stale face           a stock bug of every age change, prevented
 *
 * 1 and 2 together are the Baby case; 3 leads to it, so it goes in only where
 * both are in; 4 stands on its own.
 *
 * ===================================================================
 * 1. THE APPEARANCE BRANCH (the crash)
 * ===================================================================
 *
 * When the primitive changes a Sim's age it first asks the Sim to build a
 * pending per-life-stage appearance object (nTSSG::cPerson vf6 ->
 * FUN_a028bb20 in the patch-8 image), then hands that object to the CAS
 * outfit rebuild (cTSSimOutfitData::vf95) WITHOUT a null check.  The builder
 * has two ladders, picked by a species byte:
 *
 *      if (simData->vf38()) {                   // seven-stage ladder (humans)
 *          if (lifeSection == -1)  mask = 0x40;         // Young Adult
 *          else if (lifeSection <= 1) return;           // <-- BABY BAILS HERE
 *          else if (lifeSection <= 2) mask = 0x01;      // Toddler
 *          ...
 *      } else {                                 // three-stage ladder (pets)
 *          if (lifeSection <= 1) mask = 0x20;           // <-- and here it does NOT
 *          ...
 *      }
 *
 * 0x20 is the Baby age bit in both ladders (0x08 adult and 0x10 elder are
 * shared between them with the same threshold), so the pet ladder's arm is
 * exactly the one the human ladder is missing.  The early return is the null
 * the outfit code then dereferences (c0000005 reading 0 in
 * cTSSimOutfitData::vf13, measured on UC 1.17.0.66 and Legacy patch 8).
 *
 *      83 f8 01  0f 8e <rel32>      cmp eax,1 ; jle <shared exit, builds nothing>
 *      83 f8 01  0f 8e <rel32>      cmp eax,1 ; jle <the pet ladder's mov ebx,0x20>
 *
 * Only the rel32 changes.  Nothing lengthens or moves.
 *
 * ===================================================================
 * 2. THE LIFE SECTION (the object error)
 * ===================================================================
 *
 * With that alone the transition completes and the Sim IS a baby — and
 * SimAntics then hits `Tree break encountered` in the Age Controller's
 * `Get in Temp 0 - Age Duration`, a Break Point reached when the Sim's life
 * section matches none of global BCON `Person Ages` (0x7FD46CD0/0x0110):
 *
 *      Toddler 2 | Child 3 | Teen 16 | Adult 19 | Elder 51 | Baby 1
 *
 * EA's table says Baby is life section 1.  The primitive's operand switch
 * emits 0 for it — the arm was never executed by shipping code, so nobody
 * noticed the two disagree:
 *
 *      c7 45 08 00 00 00 00   mov [ebp+8],0        lifeSection = 0
 *      c7 45 08 01 00 00 00   mov [ebp+8],1        lifeSection = 1 = Person Ages[5]
 *      c7 45 ec 20 00 00 00   mov [ebp-0x14],0x20  the age mask; identifies the arm, untouched
 *
 * So this is not an invention: it makes the primitive agree with the constant
 * table every shipped tree indexes.  The two patches compose — the branch
 * above takes `lifeSection <= 1`, so 1 reaches the Baby arm exactly as 0 did.
 * Measured 2026-08-22 on Legacy patch 8: with both in, Set Age -> Baby gives
 * a fully rendered baby, Baby-stage UI and outfit rules, no crash, no error.
 *
 * ===================================================================
 * 3. THE SET AGE/BABY ROW (the way in; measured 2026-11-16)
 * ===================================================================
 *
 * `agesimscheat on` makes the pie menu builder register five debug rows,
 * Set Age/Toddler .. Elder, each with one call to one registrar.  The Toddler
 * row's call (its rel32, nothing else) goes through row_stub, which registers
 * "Set Age/Baby" first and then the Toddler row.  The site is found by
 * content — the label string, the pushes that name it, the call after them —
 * so it has no per-build signature; the rest is at the code.  The row's tree
 * gets its Baby arm from setagebaby.package.
 *
 * ===================================================================
 * 4. THE STALE FACE (a stock bug, any age change; measured 2026-12-01)
 * ===================================================================
 *
 * An age change re-bakes the Sim's face parts for the new age and every
 * later one (cTSSimOutfitData::SaveAllOutfitParts), the age just left
 * included.  That age's face SHPE and CRES are written into the character
 * file only if nobody has them open: the segment refuses a writer, and a
 * delete, while any record of the key is open (DoOpenRecordForWrite,
 * a09a9d80).  Inside the same Age-primitive call, a moment before the
 * re-bake, PreloadShapes asks the speculative loader for the drawn age's
 * face set with KEEP-OPEN set (RequestPreload's third argument), and the
 * loader's thread opens those records for read and holds them for about a
 * second.  When it wins that race the write is refused, the old SHPE stays,
 * and it names a material the save just removed: the blue face once the Sim
 * grows back into that age.
 *
 * The fix drops those keep-open requests, and only those, while the Age
 * primitive runs on this thread.  The loader is speculative by contract (a
 * lot load drops its whole queue), and the bytes it would hold are the ones
 * the re-bake is about to replace.  Two hooks, no code bytes rewritten
 * beyond one call's rel32:
 *
 *   - the Age primitive's one caller (`movzx eax,[eax+4]; push eax; call`)
 *     goes through age_wrap, which marks a live frame for this thread;
 *   - cTSPersistSpeculativeLoader's vftable slot 5 (RequestPreload, found as
 *     the one data word holding its address) becomes req_hook, which returns
 *     1 (what the persist system returns when there is no loader) for a
 *     keep-open request inside that frame and passes everything else on.
 *
 * Measured on patch 8.  UC 1.17 has the same two sites, with its own
 * signatures (read 2026-12-01): the Age primitive
 * FUN_00aed420 (thiscall, RET 4) has one caller, at 00aeda07, and
 * RequestPreload FUN_0074ddd0 sits in vftable slot 5 (data word 01214248),
 * with keep-open as its third argument and RET 0x18, the same as patch 8.
 *
 * ===================================================================
 * ANCHORS, BUILDS, LOADING
 * ===================================================================
 *
 * Nothing is addressed by RVA.  Every site is found by a byte signature
 * (ANY is a wildcard byte) required to match EXACTLY ONCE in the executable
 * sections; any other count means a build this does not understand, and the
 * part writes nothing.  What is found is then checked against what stock
 * code holds there, with no saved original.  For part 1 that takes four
 * signatures: the branch (with the sibling instructions around it), the pet
 * ladder's Baby arm (the new target), the shared exit (reached through a
 * sibling `call [eax+0x58]; cmp eax,ebx; jz` that jumps to the same place,
 * which is how the stock target is known), and for part 2 the life-section
 * arm (identified by the 0x20 mask store beside it).
 *
 * Fits the Legacy Collection patch 8 (1.18.0.187, 2025 recompile) AND the 2008
 * Ultimate Collection (1.17.0.66, VS2003 codegen).  Same two functions, same
 * shape, different instruction selection, so UC carries its own signature set
 * and its own edits (measured 2026-08-22):
 *
 *   builder FUN_00ae92d0: the human ladder's `cmp eax,ebx(=1); jg` FALLS
 *   THROUGH into its bail block rather than jumping to a shared exit, and the
 *   bail block is reached from nowhere else — so a 2-byte `jmp` over its first
 *   instruction sends Baby to the pet ladder's `mov ebp,0x20`:
 *
 *      3b c3 7f 3c  8b 4c 24 14   cmp eax,ebx ; jg ; mov ecx,[esp+0x14]  (bail)
 *      3b c3 7f 3c  eb 72 24 14   cmp eax,ebx ; jg ; jmp <mov ebp,0x20> (24 14 dead)
 *
 *   Age primitive FUN_00aed420: the Baby arm never writes the life section;
 *   it inherits the 0 that EBX holds as the function's zero register (used as
 *   0 everywhere, so that cannot change).  EBP is loaded with constant 1 before
 *   the switch and is still 1 at the arm, so the 10-byte arm is rewritten:
 *
 *      c7 44 24 50 20 00 00 00  eb 52   mov [esp+0x50],0x20 ; jmp   (EBX stays 0)
 *      8b dd  6a 20  8f 44 24 50  eb 52   mov ebx,ebp ; push 0x20 ; pop [esp+0x50] ; jmp
 *
 *   (POP with an ESP-relative operand addresses after the increment — SDM
 *   vol.2 POP — so that is the same slot as the stock MOV.)  The jmp is the
 *   stock byte, carried over.
 *
 * The appearance branch's signature is what tells the builds apart: Legacy's
 * is tried first, UC's if that is absent, and parts 2 and 4 then use the set
 * of the build it named.  A build matching neither is refused with a log line
 * per set, and nothing at all is written.
 *
 * The Steam exe's .text is encrypted at rest inside its SteamStub wrapper, so
 * at DLL attach the signatures are not visible; a thread polls until the stub
 * has unpacked it (every 50 ms, up to two minutes), then patches.  Loaded by
 * Ultimate ASI Loader (wininet.dll in TSBin).  One line per decision in
 * set-age-baby.log beside the .asi.  No configuration.
 *
 * sigscan.py (under tools/) reads the signature arrays out of this file and replays
 * the checks on an exe on disk; keep its copy of the checks in step.
 */
#include <windows.h>
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdarg.h>

/* The release this file was built as: the Makefile passes the git tag or
 * commit (make BUILD_ID=...), and the log's second line prints it. */
#ifndef SETAGEBABY_BUILD
#define SETAGEBABY_BUILD "unknown"
#endif

#define WAIT_MS 120000
#define POLL_MS 50

#define BABY_LIFE_SECTION 1             /* global BCON "Person Ages"[5] */

#define LEN(a) (sizeof(a) / sizeof *(a))

static char g_log[MAX_PATH];

static void logf_(const char *fmt, ...)
{
    SYSTEMTIME t;
    va_list ap;
    FILE *f = g_log[0] ? fopen(g_log, "a") : NULL;
    if (!f)
        return;
    GetLocalTime(&t);
    fprintf(f, "%02d:%02d:%02d.%03d  ", t.wHour, t.wMinute, t.wSecond, t.wMilliseconds);
    va_start(ap, fmt);
    vfprintf(f, fmt, ap);
    va_end(ap);
    fputc('\n', f);
    fclose(f);
}

/* ------------------------------------------------------- the game's image */

static unsigned char *g_img;                    /* the exe as mapped; never an RVA from a project */
static const IMAGE_SECTION_HEADER *g_sec;
static int g_nsec;

static void image_init(void)
{
    const IMAGE_NT_HEADERS *nt;
    g_img = (unsigned char *)GetModuleHandleA(NULL);
    nt = (const IMAGE_NT_HEADERS *)(g_img + ((const IMAGE_DOS_HEADER *)g_img)->e_lfanew);
    g_sec = IMAGE_FIRST_SECTION(nt);
    g_nsec = nt->FileHeader.NumberOfSections;
}

static unsigned long rva_of(const void *p)
{
    return (unsigned long)((const unsigned char *)p - g_img);
}

/* The executable sections (exec=1) or the others (exec=0), one per call:
 * start *s at 0; returns 0 when there are no more. */
static int next_section(int *s, int exec, unsigned char **b, size_t *size)
{
    while (*s < g_nsec) {
        const IMAGE_SECTION_HEADER *h = &g_sec[(*s)++];
        if (!(h->Characteristics & IMAGE_SCN_MEM_EXECUTE) == !exec) {
            *b = g_img + h->VirtualAddress;
            *size = h->Misc.VirtualSize;
            return 1;
        }
    }
    return 0;
}

static int in_code(const unsigned char *p)
{
    unsigned char *b;
    size_t size;
    int s;
    for (s = 0; next_section(&s, 1, &b, &size); )
        if (p >= b && p < b + size)
            return 1;
    return 0;
}

/* where the rel32 at `at` (a jcc's or a call's) lands */
static unsigned char *rel32_target(const unsigned char *at)
{
    int32_t rel;
    memcpy(&rel, at, 4);
    return (unsigned char *)at + 4 + rel;
}

typedef short pat_t;                            /* a signature byte, or ANY */
#define ANY (-1)
#define PAT(sig) (sig), LEN(sig)

/* How often a signature occurs in the executable sections (exec=1) or the
 * others (exec=0); *first is the first match.  pat[0] is never ANY. */
static int scan(const pat_t *pat, size_t len, int exec, unsigned char **first)
{
    unsigned char *b, *p;
    size_t size, i;
    int s, n = 0;

    *first = NULL;
    for (s = 0; next_section(&s, exec, &b, &size); ) {
        if (size < len)
            continue;
        for (p = b; p <= b + size - len; p++) {
            if (*p != pat[0])
                continue;
            for (i = 1; i < len && (pat[i] == ANY || p[i] == pat[i]); i++)
                ;
            if (i < len)
                continue;
            if (!n)
                *first = p;
            n++;
        }
    }
    return n;
}

/* the same for an exact byte string of up to 32 bytes (a label, an address) */
static int scan_bytes(const void *bytes, size_t len, int exec, unsigned char **first)
{
    pat_t pat[32];
    size_t i;

    for (i = 0; i < len && i < LEN(pat); i++)
        pat[i] = ((const unsigned char *)bytes)[i];
    return scan(pat, i, exec, first);
}

/* How many E8 calls in the code go to `to`; *first is the first. */
static int calls_to(const unsigned char *to, unsigned char **first)
{
    unsigned char *b, *p;
    size_t size;
    int s, n = 0;

    *first = NULL;
    for (s = 0; next_section(&s, 1, &b, &size); ) {
        if (size < 5)
            continue;
        for (p = b; p <= b + size - 5; p++)
            if (*p == 0xe8 && rel32_target(p + 1) == to) {
                if (!n)
                    *first = p;
                n++;
            }
    }
    return n;
}

/* Overwrite code; a failure is logged against `what`. */
static int write_code(const char *what, unsigned char *at, const void *bytes, size_t n)
{
    DWORD old;
    if (!VirtualProtect(at, n, PAGE_EXECUTE_READWRITE, &old)) {
        logf_("%s: VirtualProtect refused image+%08lx (error %lu); not written",
              what, rva_of(at), GetLastError());
        return 0;
    }
    memcpy(at, bytes, n);
    VirtualProtect(at, n, old, &old);
    FlushInstructionCache(GetCurrentProcess(), at, n);
    if (memcmp(at, bytes, n) != 0) {
        logf_("%s: patch at image+%08lx did not take", what, rva_of(at));
        return 0;
    }
    return 1;
}

/* Point the rel32 at `at` at `target`. */
static int retarget(const char *what, unsigned char *at, const void *target)
{
    int32_t rel = (int32_t)((const unsigned char *)target - (at + 4));
    return write_code(what, at, &rel, 4);
}

/* What an attempt at a part comes to.  Zero is "not settled yet". */
enum {
    RETRY,          /* a signature is absent: the code may not be decrypted yet */
    REFUSED,        /* not a build this understands; logged, nothing written */
    ARMED,          /* patched, or found already patched */
    FOUND           /* of a search only: exactly one match */
};

/* A match count as an outcome: FOUND for one, REFUSED for several (logged),
 * RETRY for none (logged when final). */
static int one(const char *what, int n, int final)
{
    if (n == 1)
        return FOUND;
    if (n > 1) {
        logf_("%s: signature matched %d times — not a build this understands; nothing written", what, n);
        return REFUSED;
    }
    if (final)
        logf_("%s: signature not found — not a build this understands, or its code never "
              "decrypted; nothing written", what);
    return RETRY;
}

static int find_one(const char *what, const pat_t *pat, size_t len, unsigned char **at, int final)
{
    return one(what, scan(pat, len, 1, at), final);
}

/* --------------------------------------------------- 1. appearance branch */

enum { BUILD_UNKNOWN, BUILD_LEGACY, BUILD_UC };
static int g_build;                     /* whose branch signature matched; parts 2 and 4 key on it */

/* cmp eax,-1 ; jnz +5 ; lea ebx,[eax+0x41] ; jmp ?? ; cmp eax,1 ; jle rel32
 * (the jmp's rel8 measures the ladder below it, so it is wildcarded) */
static const pat_t BRANCH_SIG[] = { 0x83,0xf8,0xff, 0x75,0x05, 0x8d,0x58,0x41, 0xeb,ANY, 0x83,0xf8,0x01, 0x0f,0x8e };
#define BRANCH_JLE 13                       /* offset of the jle's 0F in the match */
/* cmp eax,1 ; jg +7 ; mov ebx,0x20   — the pet ladder's Baby arm */
static const pat_t ARM_SIG[] = { 0x83,0xf8,0x01, 0x7f,0x07, 0xbb,0x20,0x00,0x00,0x00 };
#define ARM_MOV 5                           /* offset of the mov in the match */
/* call [eax+0x58] ; cmp eax,ebx ; jz rel32 — a sibling branch to the same
 * shared exit, which is how the stock target is verified without a saved
 * original */
static const pat_t EXIT_SIG[] = { 0xff,0x50,0x58, 0x3b,0xc3, 0x0f,0x84 };

/* UC: cmp eax,edi(-1) ; jnz +10 ; mov ebp,0x40 ; jmp rel32 ; cmp eax,ebx(1) ;
 * jg ?? ; [mov ecx,[esp+0x14] | jmp rel8] 24 14 ; cmp ecx,esi ;
 * mov byte [esp+0x54],0 — the two bytes rewritten are wildcarded so the
 * signature matches stock and patched images alike */
static const pat_t U_BRANCH_SIG[] = { 0x3b,0xc7, 0x75,0x0a, 0xbd,0x40,0x00,0x00,0x00, 0xe9,ANY,ANY,ANY,ANY,
                                      0x3b,0xc3, 0x7f,ANY, ANY,ANY,0x24,0x14, 0x3b,0xce, 0xc6,0x44,0x24,0x54,0x00 };
#define U_BAIL 18                           /* offset of the bail block's first byte */
/* UC: cmp eax,ebx ; jg +7 ; mov ebp,0x20 ; jmp — the pet ladder's Baby arm */
static const pat_t U_ARM_SIG[] = { 0x3b,0xc3, 0x7f,0x07, 0xbd,0x20,0x00,0x00,0x00, 0xeb };
#define U_ARM_MOV 4

static int branch_legacy(unsigned char *br, int final)
{
    unsigned char *arm, *ex, *rel_at, *target, *exit_target, *baby_arm;
    int r;

    if ((r = find_one("pet Baby arm", PAT(ARM_SIG), &arm, final)) != FOUND)
        return r;
    if ((r = find_one("shared exit", PAT(EXIT_SIG), &ex, final)) != FOUND)
        return r;

    rel_at = br + BRANCH_JLE + 2;
    target = rel32_target(rel_at);
    exit_target = rel32_target(ex + LEN(EXIT_SIG));
    baby_arm = arm + ARM_MOV;

    if (target == baby_arm) {
        logf_("appearance branch: jle at image+%08lx already targets the Baby arm; nothing to do",
              rva_of(br + BRANCH_JLE));
        return ARMED;
    }
    if (target != exit_target) {
        logf_("appearance branch: jle at image+%08lx targets image+%08lx, which is neither the "
              "shared exit (image+%08lx) nor the Baby arm (image+%08lx); refusing",
              rva_of(br + BRANCH_JLE), rva_of(target), rva_of(exit_target), rva_of(baby_arm));
        return REFUSED;
    }
    if (!retarget("appearance branch", rel_at, baby_arm))
        return REFUSED;
    logf_("appearance branch: jle at image+%08lx retargeted image+%08lx (builds nothing) -> "
          "image+%08lx (mov ebx,0x20: the Baby arm)",
          rva_of(br + BRANCH_JLE), rva_of(exit_target), rva_of(baby_arm));
    return ARMED;
}

static int branch_uc(unsigned char *br, int final)
{
    unsigned char *arm, *bail, *baby_arm, want[2];
    long rel;
    int r;

    if ((r = find_one("pet Baby arm (UC)", PAT(U_ARM_SIG), &arm, final)) != FOUND)
        return r;

    bail = br + U_BAIL;
    baby_arm = arm + U_ARM_MOV;
    rel = baby_arm - (bail + 2);
    if (rel < -128 || rel > 127) {
        logf_("appearance branch (UC): Baby arm is %ld bytes from the bail block, out of rel8 range; refusing", rel);
        return REFUSED;
    }
    want[0] = 0xeb;
    want[1] = (unsigned char)rel;
    if (bail[0] == want[0] && bail[1] == want[1]) {
        logf_("appearance branch (UC): bail block at image+%08lx already jumps to the Baby arm; nothing to do",
              rva_of(bail));
        return ARMED;
    }
    if (bail[0] != 0x8b || bail[1] != 0x4c) {
        logf_("appearance branch (UC): bail block at image+%08lx starts %02x %02x, neither "
              "mov ecx,[esp+0x14] nor the patch; refusing", rva_of(bail), bail[0], bail[1]);
        return REFUSED;
    }
    if (!write_code("appearance branch (UC)", bail, want, 2))
        return REFUSED;
    logf_("appearance branch (UC): bail block at image+%08lx now jumps to image+%08lx "
          "(mov ebp,0x20: the Baby arm)", rva_of(bail), rva_of(baby_arm));
    return ARMED;
}

static int branch_attempt(int final)
{
    unsigned char *br;
    int r;

    if ((r = find_one("appearance branch", PAT(BRANCH_SIG), &br, final)) == FOUND) {
        g_build = BUILD_LEGACY;
        return branch_legacy(br, final);
    }
    if (r == RETRY &&
        (r = find_one("appearance branch (UC)", PAT(U_BRANCH_SIG), &br, final)) == FOUND) {
        g_build = BUILD_UC;
        return branch_uc(br, final);
    }
    return r;
}

/* ------------------------------------------------------- 2. life section */

/* mov [ebp+8],imm32 ; mov [ebp-0x14],0x20 — the operand switch's Baby arm;
 * the 0x20 age mask identifies it and is not touched */
static const pat_t LIFESEC_SIG[] = { 0xc7,0x45,0x08, ANY,ANY,ANY,ANY, 0xc7,0x45,0xec, 0x20,0x00,0x00,0x00 };
#define LIFESEC_IMM 3
#define LIFESEC_STOCK 0u

/* UC: cmp eax,0xe ; ja rel32 ; movzx eax,[eax+tbl] ; jmp [eax*4+tbl] ;
 * <10-byte Baby arm> ; mov ebx,2 ; mov [esp+0x50],ebp ; jmp ?? ; mov ebx,3
 * — the arm is wildcarded for the same reason as above; the Toddler arm
 * beside it is the witness that EBP holds 1 here (it is the Toddler mask) */
static const pat_t U_LIFESEC_SIG[] = { 0x83,0xf8,0x0e, 0x0f,0x87,ANY,ANY,ANY,ANY, 0x0f,0xb6,0x80,ANY,ANY,ANY,ANY, 0xff,0x24,0x85,ANY,ANY,ANY,ANY,
                                       ANY,ANY,ANY,ANY,ANY,ANY,ANY,ANY,ANY,ANY,
                                       0xbb,0x02,0x00,0x00,0x00, 0x89,0x6c,0x24,0x50, 0xeb,ANY, 0xbb,0x03,0x00,0x00,0x00 };
#define U_LIFESEC_ARM 23                    /* offset of the Baby arm in the match */
static const unsigned char U_LIFESEC_STOCK[] = { 0xc7,0x44,0x24,0x50,0x20,0x00,0x00,0x00 };  /* mov [esp+0x50],0x20 */
static const unsigned char U_LIFESEC_WANT[]  = { 0x8b,0xdd, 0x6a,0x20, 0x8f,0x44,0x24,0x50 }; /* mov ebx,ebp ; push 0x20 ; pop [esp+0x50] */

static unsigned char *g_lifesec_at;     /* where the build's signature matched: inside the Age primitive (part 4's cross-check) */

static int lifesec_legacy(int final)
{
    unsigned char *site;
    uint32_t imm, want = BABY_LIFE_SECTION;
    int r;

    if ((r = find_one("Baby life section", PAT(LIFESEC_SIG), &site, final)) != FOUND)
        return r;
    g_lifesec_at = site;
    memcpy(&imm, site + LIFESEC_IMM, 4);
    if (imm == want) {
        logf_("Baby life section: arm at image+%08lx already emits %u; nothing to do",
              rva_of(site), imm);
        return ARMED;
    }
    if (imm != LIFESEC_STOCK) {
        logf_("Baby life section: arm at image+%08lx emits %u, neither stock (%u) nor patched (%u); refusing",
              rva_of(site), imm, LIFESEC_STOCK, want);
        return REFUSED;
    }
    if (!write_code("Baby life section", site + LIFESEC_IMM, &want, 4))
        return REFUSED;
    logf_("Baby life section: arm at image+%08lx now emits %u (Person Ages[5]) instead of %u",
          rva_of(site), want, LIFESEC_STOCK);
    return ARMED;
}

static int lifesec_uc(int final)
{
    unsigned char *site, *arm;
    int r;

    if ((r = find_one("Baby life section (UC)", PAT(U_LIFESEC_SIG), &site, final)) != FOUND)
        return r;
    g_lifesec_at = site;
    arm = site + U_LIFESEC_ARM;
    if (arm[sizeof U_LIFESEC_WANT] != 0xeb) {
        logf_("Baby life section (UC): arm at image+%08lx does not end in jmp rel8; refusing", rva_of(arm));
        return REFUSED;
    }
    if (memcmp(arm, U_LIFESEC_WANT, sizeof U_LIFESEC_WANT) == 0) {
        logf_("Baby life section (UC): arm at image+%08lx already emits 1; nothing to do", rva_of(arm));
        return ARMED;
    }
    if (memcmp(arm, U_LIFESEC_STOCK, sizeof U_LIFESEC_STOCK) != 0) {
        logf_("Baby life section (UC): arm at image+%08lx is neither stock nor patched; refusing", rva_of(arm));
        return REFUSED;
    }
    if (!write_code("Baby life section (UC)", arm, U_LIFESEC_WANT, sizeof U_LIFESEC_WANT))
        return REFUSED;
    logf_("Baby life section (UC): arm at image+%08lx now emits 1 (Person Ages[5]) via mov ebx,ebp "
          "instead of leaving 0 in ebx", rva_of(arm));
    return ARMED;
}

static int lifesec_attempt(int final)
{
    return g_build == BUILD_UC ? lifesec_uc(final) : lifesec_legacy(final);
}

/* ------------------------------------------- 3. the Set Age/Baby menu row */

/* The registrar both builds call once per debug row:
 *   (menu, obj, sim, short scope, 0x32, const char *label, u16 bhav), cdecl;
 * it copies the label into a std::string and appends the row to the menu's
 * vector, so rows appear in call order. */
typedef void (__cdecl *row_reg_fn)(void *, void *, void *, int, int, const char *, int);
static row_reg_fn g_row_reg;

#define BABY_ROW_LABEL "Set Age/Baby"
/* The stock rows are one-node trees (0x2010 ...) that gosub `DEBUG - Set Age -
 * Push or Run` (Person SemiGlobal 0x22EF) with a Person Ages constant as
 * Param 0.  A NEW instance in that group did not work as a row's tree
 * (measured once, 2026-11-16: a row naming 0x2BAB, shipped in a Downloads
 * package, enqueued and silently did nothing, where the same row re-pointed at
 * 0x22EF with Param 0 = 1 worked), so the Baby row names 0x22EF itself and
 * carries the constant as its own Param 0, set on the interaction the
 * registrar just appended.  setagebaby.package gives 0x22EE its Baby arm. */
#define BABY_ROW_BHAV  0x22EF
#define IA_TREE  0x24                  /* cTSInteraction: the action tree id (u16), both builds */
#define IA_SLOT_ARGS 15                /* cTSInteraction slot 15: -> the four int16 Param 0..3 */

typedef short *(__attribute__((thiscall)) *ia_args_fn)(void *);
static int g_row_warned;

/* Sits in the Toddler row's call: registers Baby with the Toddler row's own
 * arguments (same menu, Sim, scope), gives it Param 0 = Baby, then registers
 * the Toddler row itself.  menu is the std::vector<cTSInteraction*> the
 * registrar push_backs into: begin +0, end +4. */
static void __cdecl row_stub(void *menu, void *obj, void *sim, int scope, int p5,
                             const char *label, int bhav)
{
    void ***vec = (void ***)menu;
    size_t n0 = (size_t)(vec[1] - vec[0]);
    g_row_reg(menu, obj, sim, scope, p5, BABY_ROW_LABEL, BABY_ROW_BHAV);
    if ((size_t)(vec[1] - vec[0]) == n0 + 1) {
        void *ia = vec[1][-1];
        if (ia && *(unsigned short *)((char *)ia + IA_TREE) == BABY_ROW_BHAV) {
            short *args = ((ia_args_fn)(*(void ***)ia)[IA_SLOT_ARGS])(ia);
            if (args)
                args[0] = BABY_LIFE_SECTION;
        } else if (!g_row_warned++) {
            logf_("Set Age/Baby row: the appended row does not carry tree 0x%04X; Param 0 not set",
                  BABY_ROW_BHAV);
        }
    } else if (!g_row_warned++) {
        logf_("Set Age/Baby row: the menu did not grow by one row; Param 0 not set");
    }
    g_row_reg(menu, obj, sim, scope, p5, label, bhav);
}

/* A stock row's call to the registrar: the label string (once in the data),
 * `push imm32 <tree> ; push imm32 <the string's VA>` (once in the code), then
 * the first E8 within 32 bytes of the pushes. */
static int row_call(const char *label, uint32_t tree, int final, unsigned char **call)
{
    unsigned char *str, *push, pair[10];
    char what[64];
    uint32_t va;
    int r, i;

    snprintf(what, sizeof what, "Set Age/Baby row: the \"%s\" row", label);
    if ((r = one(what, scan_bytes(label, strlen(label) + 1, 0, &str), final)) != FOUND)
        return r;
    va = (uint32_t)(uintptr_t)str;
    pair[0] = 0x68; memcpy(pair + 1, &tree, 4);
    pair[5] = 0x68; memcpy(pair + 6, &va, 4);
    if ((r = one(what, scan_bytes(pair, sizeof pair, 1, &push), final)) != FOUND)
        return r;
    for (i = 0; i < 32; i++)
        if (push[sizeof pair + i] == 0xe8) {
            *call = push + sizeof pair + i;
            return FOUND;
        }
    logf_("%s: no call within 32 bytes of its pushes (image+%08lx); nothing written", what, rva_of(push));
    return REFUSED;
}

static int row_attempt(int final)
{
    unsigned char *toddler, *child, *reg;
    int r;

    if ((r = row_call("Set Age/Toddler", 0x2010, final, &toddler)) != FOUND)
        return r;
    if ((r = row_call("Set Age/Child", 0x2011, final, &child)) != FOUND)
        return r;
    reg = rel32_target(child + 1);
    if (rel32_target(toddler + 1) != reg || !in_code(reg)) {
        logf_("Set Age/Baby row: the Toddler row calls image+%08lx and the Child row "
              "image+%08lx — not the one registrar; refusing",
              rva_of(rel32_target(toddler + 1)), rva_of(reg));
        return REFUSED;
    }
    g_row_reg = (row_reg_fn)reg;
    if (!retarget("Set Age/Baby row", toddler + 1, row_stub))
        return REFUSED;
    logf_("Set Age/Baby row: call at image+%08lx (Toddler row -> registrar image+%08lx) now "
          "goes through a stub that registers \"" BABY_ROW_LABEL "\" -> BHAV 0x%04X, Param 0 = %d, first",
          rva_of(toddler), rva_of(reg), BABY_ROW_BHAV, BABY_LIFE_SECTION);
    return ARMED;
}

/* ---------------------------------------- 4. the stale face (keep-open) */

/* The Age primitive's prologue (patch 8 FUN_a028fd40): the SEH frame, sub
 * esp,0x44, this in EBX, the operand fetch, and the push of an interface id
 * (0x5a69d3d5).  The handler address and the call's rel32 are wildcarded. */
static const pat_t AGE_SIG[] = { 0x55, 0x8b,0xec, 0x6a,0xff, 0x68,ANY,ANY,ANY,ANY, 0x64,0xa1,0x00,0x00,0x00,0x00, 0x50,
                                 0x64,0x89,0x25,0x00,0x00,0x00,0x00, 0x83,0xec,0x44, 0x53, 0x8b,0xd9, 0x56,
                                 0x89,0x5d,0xcc, 0xe8,ANY,ANY,ANY,ANY, 0x8b,0xf0, 0x8b,0xce, 0x8b,0x16, 0xff,0x52,0x0c,
                                 0xc7,0x45,0xf0,0x00,0x00,0x00,0x00, 0x8b,0x43,0x04, 0x8d,0x4b,0x04, 0x8d,0x55,0xf0,
                                 0xc7,0x45,0xfc,0x00,0x00,0x00,0x00, 0x52, 0x68,0xd5,0xd3,0x69,0x5a };
#define AGE_SPAN 0x600                  /* the life-section arm must lie this close after the entry */
/* the one caller's call: movzx eax,byte [eax+4] ; push eax ; call <the primitive> */
static const unsigned char AGE_CALL_PRE[] = { 0x0f,0xb6,0x40,0x04, 0x50 };

/* cTSPersistSpeculativeLoader slot 5 (patch 8 a01f8450, Mac RequestPreload):
 * the SEH frame, sub esp,0x50, this to [ebp-0x14], the resource manager
 * lookup (service 0x056b906e, iid 0x656b8efc) and its vf 0x2c test. */
static const pat_t REQ_SIG[] = { 0x55, 0x8b,0xec, 0x6a,0xff, 0x68,ANY,ANY,ANY,ANY, 0x64,0xa1,0x00,0x00,0x00,0x00, 0x50,
                                 0x64,0x89,0x25,0x00,0x00,0x00,0x00, 0x83,0xec,0x50, 0x89,0x4d,0xec,
                                 0xc7,0x45,0xf0,0x00,0x00,0x00,0x00, 0xe8,ANY,ANY,ANY,ANY, 0x85,0xc0, 0x74,0x15,
                                 0x8b,0x10, 0x8d,0x4d,0xf0, 0x51, 0x68,0xfc,0x8e,0x6b,0x65, 0x68,0x6e,0x90,0x6b,0x05,
                                 0x8b,0xc8, 0xff,0x52,0x14, 0x56, 0x8b,0x4d,0xf0, 0x8b,0x75,0x08, 0x56,
                                 0xc7,0x45,0xfc,0x00,0x00,0x00,0x00, 0x8b,0x01, 0x8b,0x40,0x2c, 0xff,0xd0 };

/* UC 1.17 (VS2003, ESP frames).  The Age primitive FUN_00aed420: SEH frame,
 * sub esp,0x30, push ebx/esi/edi, this in ESI, the same operand fetch and the
 * same interface id push; RET 4, so the same thiscall(prim, op) shape. */
static const pat_t U_AGE_SIG[] = { 0x6a,0xff, 0x68,ANY,ANY,ANY,ANY, 0x64,0xa1,0x00,0x00,0x00,0x00, 0x50,
                                   0x64,0x89,0x25,0x00,0x00,0x00,0x00, 0x83,0xec,0x30, 0x53, 0x56, 0x57,
                                   0x8b,0xf1, 0xe8,ANY,ANY,ANY,ANY, 0x8b,0xf8, 0x8b,0x07, 0x8b,0xcf, 0xff,0x50,0x0c,
                                   0x33,0xdb, 0x89,0x5c,0x24,0x0c, 0x8b,0x4e,0x04, 0x8b,0x51,0x04,
                                   0x8b,0x44,0x32,0x04, 0x8d,0x4c,0x32,0x04, 0x8d,0x54,0x24,0x0c, 0x52,
                                   0x68,0xd5,0xd3,0x69,0x5a };
/* UC's one caller (00aed9f0, at 00aeda07): movzx ecx,byte [eax+4] ; add esp,4 ;
 * push ecx ; mov ecx,esi ; call — it ignores the result (mov eax,1 after) */
static const unsigned char U_AGE_CALL_PRE[] = { 0x0f,0xb6,0x48,0x04, 0x83,0xc4,0x04, 0x51, 0x8b,0xce };
/* UC RequestPreload FUN_0074ddd0 (the loader's vftable slot 5 again, the one
 * data word 01214248): SEH frame, sub esp,0x3c, the same resource manager
 * lookup and vf 0x2c test, the key from [esp+0x58] = the first argument.
 * keep-open is the third ([esp+0x60] there -> request +0x31), RET 0x18:
 * the patch-8 argument order. */
static const pat_t U_REQ_SIG[] = { 0x6a,0xff, 0x68,ANY,ANY,ANY,ANY, 0x64,0xa1,0x00,0x00,0x00,0x00, 0x50,
                                   0x64,0x89,0x25,0x00,0x00,0x00,0x00, 0x83,0xec,0x3c, 0x53, 0x56, 0x57,
                                   0x33,0xdb, 0x8b,0xf9, 0x89,0x5c,0x24,0x0c, 0xe8,ANY,ANY,ANY,ANY, 0x3b,0xc3, 0x74,0x16,
                                   0x8b,0x10, 0x8d,0x4c,0x24,0x0c, 0x51, 0x68,0xfc,0x8e,0x6b,0x65,
                                   0x68,0x6e,0x90,0x6b,0x05, 0x8b,0xc8, 0xff,0x52,0x14, 0x8b,0x4c,0x24,0x0c,
                                   0x8b,0x74,0x24,0x58, 0x8b,0x11, 0x56, 0x89,0x5c,0x24,0x54, 0xff,0x52,0x2c };

/* one set per build: the procedure is the same, only the bytes differ */
struct stale_set {
    const char *what, *age_what, *req_what;         /* log prefixes */
    const pat_t *age; size_t age_n;                 /* the Age primitive's prologue */
    const pat_t *req; size_t req_n;                 /* RequestPreload's */
    const unsigned char *pre; size_t pre_n;         /* the bytes before the primitive's one call */
};
#define STALE_SET(tag, AGE, REQ, PRE) { \
    "stale-face fix" tag, "stale-face fix" tag ": Age primitive", "stale-face fix" tag ": RequestPreload", \
    PAT(AGE), PAT(REQ), PRE, sizeof PRE }
static const struct stale_set STALE_LEGACY = STALE_SET("", AGE_SIG, REQ_SIG, AGE_CALL_PRE);
static const struct stale_set STALE_UC = STALE_SET(" (UC)", U_AGE_SIG, U_REQ_SIG, U_AGE_CALL_PRE);

/* RequestPreload(key*, char a2, char keepOpen, u32, u32 lifetime, u32), thiscall, ret 0x18 */
typedef char (__attribute__((thiscall)) *req_fn)(void *, const uint32_t *, int, int,
                                                  unsigned, unsigned, unsigned);
/* the Age primitive: thiscall, one stack argument (the operand byte), ret 4.
 * UC's returns a value in EAX (its caller discards it); passed through. */
typedef int (__attribute__((thiscall)) *age_fn)(void *, int);
static req_fn g_req;
static age_fn g_age;

/* "This thread is inside the Age primitive" = a live frame of age_wrap.  A
 * C++ throw out of the primitive (SimAntics errors are thrown) unwinds past
 * age_wrap without running its tail, so the frame is checked rather than
 * trusted: its cookie must still be on the stack, unique per call, and the
 * asking frame must be below it. */
static uint32_t *g_age_mark;            /* the live age_wrap frame's cookie; NULL outside one */
static uint32_t g_age_cookie, g_age_seq;
static DWORD g_age_tid;
static long g_dropped;                  /* by req_hook, which in_age() puts on age_wrap's thread */

static int in_age(const void *here)
{
    const uint32_t *mark = g_age_mark;
    return mark && GetCurrentThreadId() == g_age_tid && here < (const void *)mark &&
           *mark == g_age_cookie;
}

static int __attribute__((thiscall)) age_wrap(void *prim, int op)
{
    uint32_t cookie;
    int ret;

    if (in_age(__builtin_frame_address(0)))         /* nested: the outer call owns the state */
        return g_age(prim, op);
    cookie = (++g_age_seq * 0x9e3779b1u) ^ 0x5ab7c0deu;
    g_age_tid = GetCurrentThreadId();
    g_age_cookie = cookie;
    g_dropped = 0;
    g_age_mark = &cookie;
    ret = g_age(prim, op);
    g_age_mark = NULL;
    if (g_dropped)
        logf_("Age primitive: dropped %ld keep-open preload request(s) — the outgoing age's "
              "face set stays closed, so the re-bake can write it", g_dropped);
    return ret;
}

static char __attribute__((thiscall)) req_hook(void *self, const uint32_t *key, int a2, int keep,
                                              unsigned a4, unsigned life, unsigned a6)
{
    if ((char)keep && in_age(__builtin_frame_address(0))) {
        g_dropped++;
        if (key)
            logf_("  dropped keep-open preload %08lx/%08lx/%08lx%08lx (lifetime %u)",
                  (unsigned long)key[0], (unsigned long)key[1], (unsigned long)key[2],
                  (unsigned long)key[3], life);
        return 1;                       /* what cTSPersistSystem vf6 returns with no loader */
    }
    return g_req(self, key, a2, keep, a4, life, a6);
}

/* A vftable slot another thread may be calling through: one aligned
 * interlocked store, never a byte copy. */
static int write_slot(const char *what, void **slot, void *fn)
{
    DWORD old;
    if (!VirtualProtect(slot, sizeof *slot, PAGE_READWRITE, &old)) {
        logf_("%s: VirtualProtect refused image+%08lx (error %lu); not written",
              what, rva_of(slot), GetLastError());
        return 0;
    }
    InterlockedExchangePointer(slot, fn);
    VirtualProtect(slot, sizeof *slot, old, &old);
    if (*slot != fn) {
        logf_("%s: vftable slot at image+%08lx did not take", what, rva_of(slot));
        return 0;
    }
    return 1;
}

static int stale_attempt(int final)
{
    const struct stale_set *S = g_build == BUILD_UC ? &STALE_UC : &STALE_LEGACY;
    unsigned char *age, *call, *req, *slot;
    int r, n;

    if ((r = find_one(S->age_what, S->age, S->age_n, &age, final)) != FOUND)
        return r;
    if ((r = find_one(S->req_what, S->req, S->req_n, &req, final)) != FOUND)
        return r;
    /* the life-section arm (part 2's site) is inside the same function: a cross-check
     * that the prologue signature found the Age primitive and not a sibling */
    if (g_lifesec_at < age || g_lifesec_at >= age + AGE_SPAN) {
        logf_("%s: the Age primitive's prologue (image+%08lx) is not followed by its "
              "life-section arm within 0x%x bytes; refusing", S->what, rva_of(age), AGE_SPAN);
        return REFUSED;
    }
    if ((n = calls_to(age, &call)) != 1) {
        logf_("%s: %d direct calls to the Age primitive (image+%08lx), want 1; refusing",
              S->what, n, rva_of(age));
        return REFUSED;
    }
    if (memcmp(call - S->pre_n, S->pre, S->pre_n) != 0) {
        logf_("%s: the call at image+%08lx is not preceded by the operand-byte push "
              "this build's caller makes; refusing", S->what, rva_of(call));
        return REFUSED;
    }
    if ((n = scan_bytes(&req, sizeof req, 0, &slot)) != 1) {
        logf_("%s: RequestPreload (image+%08lx) is referenced from %d data slots, "
              "want 1 (the loader's vftable); refusing", S->what, rva_of(req), n);
        return REFUSED;
    }
    if (((uintptr_t)slot & 3) != 0) {
        logf_("%s: the RequestPreload slot at image+%08lx is unaligned; refusing",
              S->what, rva_of(slot));
        return REFUSED;
    }

    g_req = (req_fn)req;
    g_age = (age_fn)age;
    if (!write_slot(S->what, (void **)slot, (void *)req_hook))
        return REFUSED;
    if (!retarget(S->what, call + 1, age_wrap)) {
        logf_("%s: the vftable slot stays hooked but never drops", S->what);
        return REFUSED;
    }
    logf_("%s: Age primitive image+%08lx (its call at image+%08lx now goes through a "
          "wrapper), RequestPreload image+%08lx (vftable slot image+%08lx hooked): keep-open "
          "preloads are dropped while the primitive runs",
          S->what, rva_of(age), rva_of(call), rva_of(req), rva_of(slot));
    return ARMED;
}

/* ---------------------------------------------------------------- driver */

static int g_branch, g_lifesec, g_row, g_stale;         /* RETRY until settled */

/* One pass over what is not settled yet; 1 when nothing is left to wait for.
 * The order is the dependencies: part 1 names the build for 2 and 4, part 4
 * cross-checks against part 2's site, and part 3 wants 1 and 2 both in. */
static int attempt(int final)
{
    if (g_branch == RETRY)
        g_branch = branch_attempt(final);
    if (g_build == BUILD_UNKNOWN)
        return g_branch != RETRY;       /* refused with no build named: nothing else to try */
    if (g_lifesec == RETRY)
        g_lifesec = lifesec_attempt(final);
    if ((g_branch == RETRY || g_lifesec == RETRY) && !final)
        return 0;                       /* parts 3 and 4 wait for both to settle */
    if (g_stale == RETRY)
        g_stale = stale_attempt(final);
    if (g_row == RETRY) {
        if (g_branch == ARMED && g_lifesec == ARMED) {
            g_row = row_attempt(final);
        } else {
            logf_("Set Age/Baby row: not added — the Baby case it leads to is not armed on this build");
            g_row = REFUSED;
        }
    }
    return g_stale != RETRY && g_row != RETRY;
}

static DWORD WINAPI worker(LPVOID p)
{
    DWORD t0 = GetTickCount();
    (void)p;
    for (;;) {
        Sleep(POLL_MS);
        if (attempt(0))
            return 0;
        if (GetTickCount() - t0 > WAIT_MS) {
            attempt(1);
            return 0;
        }
    }
}

BOOL APIENTRY DllMain(HMODULE mod, DWORD reason, LPVOID reserved)
{
    (void)reserved;
    if (reason == DLL_PROCESS_ATTACH) {
        char *dot;
        HANDLE th;
        DisableThreadLibraryCalls(mod);
        image_init();
        if (GetModuleFileNameA(mod, g_log, sizeof g_log) &&
            (dot = strrchr(g_log, '.')) != NULL && strchr(dot, '\\') == NULL)
            strcpy(dot, ".log");
        else
            g_log[0] = 0;
        logf_("--- set-age-baby attached to pid %lu, module base %p ---",
              (unsigned long)GetCurrentProcessId(), (void *)g_img);
        logf_("build %s", SETAGEBABY_BUILD);
        if (!attempt(0)) {
            logf_("code not visible at attach (encrypted .text?) — waiting for it");
            if ((th = CreateThread(NULL, 0, worker, NULL, 0, NULL)) != NULL)
                CloseHandle(th);
        }
    }
    return TRUE;
}
