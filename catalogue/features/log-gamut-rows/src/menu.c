// SPDX-License-Identifier: GPL-3.0-only
// Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

/* Log and gamut rows: four new Picture Profile rows, Gamma "Log R" and "Log A4", Color Mode "Wide Gamut R" and "Wide Gamut A4".
 * Built for one body at a time by pp.py: consts.h (written from bodies/<MODEL>-<FIRMWARE>.toml and the body's own files) holds every
 * place and value of that body; this file is the same for all. Which published curve and primaries each row follows: README.md.
 *
 * Each list ends with TWO alias rows, Gamma "Log R" then "Log A4", Color Mode "Wide Gamut R" then "Wide Gamut A4". Each alias stores
 * what Sony's row does (S-Log3 / S-Gamut3), and the profile's flag says WHICH row was chosen (0 Sony's row, 1 the R row, 2 the A4 row).
 * The switch (the ninth jump, Sony's PID_SET_PICTURE_PROFILE sender) writes for the active profile, in the coprocessor's memory:
 *   curve   the S-Log3 table (number 31, variant 6): the Log R words for flag 1, the Log A4 words for flag 2, when the profile stores
 *           S-Log3; Sony's otherwise
 *   colour  the S-Gamut3 table: the Wide Gamut R words for flag 1, the Wide Gamut A4 words for flag 2, when the profile stores
 *           S-Gamut3; Sony's otherwise. The S-Gamut3.Cine table always Sony's (Wide Gamut R words found there are put back).
 *   save    while the S-Gamut3 table is not Sony's, id 13 of the colour shadow list is 0, so no save writes the colour item.
 *           Guard on BEFORE a foreign table goes in (then 20 ms), off AFTER Sony's is back. Wide Gamut R <-> Wide Gamut A4 keeps it on.
 *   ask     on a body whose curve module computes only when one of its inputs has changed (KEPT): after a new curve table, and last of
 *           all, one of the inputs it keeps is changed, so that it computes the curve again at the next picture (ask()).
 *   again   the power switch and the camera's own sleep stop the coprocessor, and it starts again with Sony's tables, while the main
 *           processor's memory, this block's too, stays as it was. So once a row of ours has been in use the switch reads what is in the
 *           tables each time (look()), and it runs once more after Sony's mode change step, which follows every switch-on (the tenth
 *           jump, pp_mode()). Without that the rows still name a curve that is no longer there, and the save guard is believed to be on.
 *           (That gap: Maximapple, and a tester's clips from an A7C II, issue 32.)
 * Every span has up to three known contents (Sony's, the R one, the A4 one); anything else found at the first read stops the switch
 * for good (dead). Found later, nothing is written until the span can be told again.
 *
 * The lists: when the filter leaves room for both alias entries (Sony's rows + 2 <= capacity) they are written in place as the last
 * two entries; otherwise the count says Sony's rows + 2 and the LAST TWO indexes are virtual, served by the getter from the data page.
 * Sony's own rows, and everything with no labels, are exactly as Sony's helpers have them.
 *
 * The block module goes in first (the block, and the gamma rows' RELRO slot -> the block's exact copy of Sony's rows, so with the
 * pointer alone the camera is stock); the jumps module reads that slot, so it goes in only after it.
 * Freestanding and position independent: no relocations, no data section. */
typedef unsigned long u64;
typedef long s64;
typedef unsigned int u32;
typedef int s32;
typedef unsigned char u8;

typedef void *(*dlsym_t)(void *handle, const char *name);
typedef int (*mktext_t)(void *table, const char *text, void *record_ptr);
typedef u32 (*u32fn)(void);
typedef const volatile u32 *(*word_t)(void);
typedef u32 (*filt_t)(u32 id, u32 key, u32 mode, u32 zero);
typedef void (*assert_t)(u64 file, u32 line, u64 expr);
typedef u64 (*getfail_t)(void);
typedef u64 (*alloc_t)(u32 size, u32 *handle);
typedef u64 (*free_t)(u32 handle);
typedef u32 (*xfer_t)(u32 dir, u64 src, u64 dst, u32 size);

struct cspan { u32 addr; u32 len; u32 off; };     /* a coprocessor span: address, bytes, offset of its Sony / our bytes in the pools */
struct cguard { u32 addr; u32 len; u32 off; };    /* coprocessor bytes that must be Sony's: offset in GPOOL */

#include "consts.h"
#ifndef SCR2_REG
#define SCR2_REG "x24"                     /* the register Sony's second PP screen keeps profile - 1 in */
#endif

struct hdr {
    u32 magic, version;
    u64 base;                  /* load base of appFw.so in this process (helper) */
    u64 data;                  /* address of the data page (helper) */
    u32 e[10];                 /* +24: the ten entries (the build writes them) */
    u32 grows[3 * G_NROWS];             /* +64: Sony's 15 gamma rows {key, list id, text}, byte for byte (the build writes them); the RELRO slot points here */
};
__attribute__((section(".text.0hdr"), used)) static const volatile struct hdr H = { MAGIC, 1, 0, 0, { 0 }, { 0 } };

struct ent { u32 id, text; };
/* the data page (level 36 of ppitems_blk_v4 prints its first PB_DATA_WORDS words):
 *   +0    label (0 not tried, 9 in progress, 1 made, 2 libObj not found or not the 6.02 code, 3 no text record), gamma fills, colour fills,
 *         alias rows shown, commits seen, calls from a return address the block does not know, the last such address, gamma text (Log R),
 *         colour text (Wide Gamut R), alias commits
 *   +40   ag[2], ac[2]: the alias entries {list id, runtime text}: Log R, Log A4, Wide Gamut R, Wide Gamut A4
 *   +72   fg[16], fc[16]: per profile 1..11, which alias row was chosen (0 Sony's row, 1 the R one, 2 the A4 one)
 *   +104  libObj's four text records    +168  gamma text 2 (Log A4), colour text 2 (Wide Gamut A4)
 *   +176  lock      0 free, 1 a switch runs        sends     sender calls          switches  switches that wrote      err  the last error (E_*)
 *         state     as last read or written: bits 0-1 the curve in (0 Sony's, 1 Log R, 2 Log A4), bits 2-3 the S-Gamut3 table (0 Sony's,
 *                   1 Wide Gamut R, 2 Wide Gamut A4), bit 4 save guard on, bit 5 Wide Gamut R words in the S-Gamut3.Cine table, bit 6
 *                   the first read is done and all was known, bit 7 the curve's table is new and the camera is still to be asked
 *                   (KEPT); bits 8-13 the first six bits as the first read found them
 *         dead      1 + span, or 1 for a guard: something was neither Sony's nor ours at the first read: nothing is written any more
 *         last_pp / last_g / last_c   the active profile and its stored gamma / colour mode, as the last sender call had them (pp 0: PP off)
 *         last_in   the last switch: pp | gamma << 8 | colour << 16 | wanted curve << 24 | wanted colour << 26 | asked by << 28 (0 the
 *                   sender, 1 a commit, 2 a mode change)
 *         waits     lock waits (1 ms)     commit_sw  switches asked by a commit     writes  spans written     reads  reads of all the spans
 *         asks      (KEPT) curves asked for     modes  mode change steps Sony has ended */
struct data {
    u32 label, fills_g, fills_c, shown, commits, unknown;
    u32 last_unknown, gtext, ctext, alias_commits;
    struct ent ag[NALIAS], ac[NALIAS];     /* the alias entries: {list id, runtime text} */
    u8 fg[16], fc[16];                     /* per profile 1..11: 0 Sony's row, 1 / 2 the alias row chosen */
    u64 rec[2 * 2 * NALIAS];               /* libObj's text records */
    u32 gtext2, ctext2;
    u32 lock, sends, switches, err, state, dead;
    u32 last_pp, last_g, last_c, last_in, waits, commit_sw, writes, reads;
    u32 asks, modes;
};
enum { E_OK, E_SETUP, E_MEM, E_READ, E_GUARD, E_OTHER, E_WRITE, E_BUSY, E_DEAD, E_KEPT };
#define S_SAVEG 0x10u
#define S_SG3C 0x20u
#define S_KNOWN 0x40u
#define S_ASK 0x80u                        /* only with KEPT: a body that computes its curve at every picture shows a new table by itself */

#define FN(type, addr) ((type)(H.base + (addr)))
#define DATA() ((volatile struct data *)H.data)

/* ------------------------------------------------------------------ system calls, the coprocessor, the switch */

static inline long sc1(long n, long a)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8) : "memory", "cc");
    return x0;
}
static inline long sc2(long n, long a, long b)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1) : "memory", "cc");
    return x0;
}
static inline long sc3(long n, long a, long b, long c)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory", "cc");
    return x0;
}
static inline long sc6(long n, long a, long b, long c, long d, long e, long f)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d, x4 __asm__("x4") = e, x5 __asm__("x5") = f;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}
#define MAPPED(m) (((m) & 0xfff) == 0 && (unsigned long)(m) < 0xfffffffffffff000UL)

/* the lock: an exclusive load / store pair (no library call); 1 when taken */
static u32 lock_try(volatile u32 *l)
{
    u32 old, fail;
    __asm__ volatile("1: ldaxr %w0, [%2]\n"
                     "   cbnz %w0, 2f\n"
                     "   stxr %w1, %w3, [%2]\n"
                     "   cbnz %w1, 1b\n"
                     "2:\n"
                     : "=&r"(old), "=&r"(fail) : "r"(l), "r"(1u) : "memory");
    return old == 0;
}
static void lock_drop(volatile u32 *l) { __asm__ volatile("stlr wzr, [%0]" : : "r"(l) : "memory"); }

struct io { xfer_t xfer; free_t dfree; u32 handle; u64 phys; volatile u8 *buf; long bfd; u64 bmap, blen; };

static void io_close(struct io *io)
{
    if (io->bmap) sc2(215, (long)io->bmap, (long)io->blen);
    if (io->bfd >= 0) sc1(57, io->bfd);
    if (io->handle) io->dfree(io->handle);
}

/* libsencore's dmm_alloc / dmm_free / sen_dma_transfer (as ogmenu and dsqmenu find them) and a 4 KB buffer mapped through /dev/mem O_SYNC */
__attribute__((noinline)) static u32 io_open(struct io *io)
{
    static const char s_alloc[] = "_Z9dmm_allocjPj", s_free[] = "_Z8dmm_freej", s_xfer[] = "sen_dma_transfer";
    static const char s_mem[] __attribute__((aligned(8))) = "/dev/mem";
    dlsym_t dl = FN(dlsym_t, APPFW_DLSYM);
    for (u32 k = 0; k < sizeof *io; k++) ((volatile u8 *)io)[k] = 0;
    io->bfd = -1;
    alloc_t alloc = (alloc_t)dl(0, s_alloc);
    io->dfree = (free_t)dl(0, s_free);
    io->xfer = (xfer_t)dl(0, s_xfer);
    if (!alloc || !io->dfree || !io->xfer) return E_SETUP;
    u64 phys = io->phys = alloc(4096, &io->handle);
    if (!phys || (phys & 0x3f) || phys < 0x400000000UL || phys + 4096 > 0x500000000UL) return E_SETUP;
    io->bfd = sc3(56, -100, (long)s_mem, 2 | 0x101000);                         /* O_RDWR | O_SYNC */
    if (io->bfd < 0) return E_MEM;
    u64 lead = phys & 0xfff;
    io->blen = (lead + 4096 + 0xfff) & ~0xfffUL;
    long m = sc6(222, 0, (long)io->blen, 3, 1, io->bfd, (long)(phys - lead));
    if (!MAPPED(m)) return E_MEM;
    io->bmap = (u64)m;
    io->buf = (volatile u8 *)(m + (long)lead);
    return E_OK;
}

/* `n` bytes of coprocessor memory at `a` into the buffer (whole 64-byte lines); 0 on success */
__attribute__((noinline)) static u32 cp_lines(struct io *io, u64 a, u32 n, u64 *first)
{
    u64 base = a & ~63UL, end = (a + n + 63) & ~63UL;
    if (a < CP_LO || a + n > CP_HI || end - base > 4096) return 1;
    for (u32 k = 0; k < end - base; k++) io->buf[k] = 0xee;
    *first = base;
    return io->xfer(0, base, io->phys, (u32)(end - base)) != 0;
}
static u32 same(const volatile u8 *a, const u8 *b, u32 n) { for (u32 i = 0; i < n; i++) if (a[i] != b[i]) return 0; return 1; }

/* the lines of one span as just read, with the span's bytes replaced, written and read back */
__attribute__((noinline)) static u32 cp_write(struct io *io, u64 a, u32 n, const u8 *src)
{
    u64 base;
    if (cp_lines(io, a, n, &base)) return 1;
    u64 end = (a + n + 63) & ~63UL;
    for (u32 i = 0; i < n; i++) io->buf[a - base + i] = src[i];
    if (io->xfer(1, io->phys, base, (u32)(end - base))) return 1;
    if (cp_lines(io, a, n, &base)) return 1;
    return !same(io->buf + (a - base), src, n);
}

/* each span's known contents: POOLS holds Sony's bytes, then the first variant's (the R one / guard on), then the second's (the A4 one), same layout */
enum { C_OTHER = 0xfe, C_UNREAD = 0xff };
static u32 classify(struct io *io, u32 k)
{
    const struct cspan *s = &SPANS[k];
    u64 base;
    if (cp_lines(io, s->addr, s->len, &base)) return C_UNREAD;
    const volatile u8 *p = io->buf + (s->addr - base);
    for (u32 v = 0; v <= NVAR[k]; v++)
        if (same(p, POOLS + v * POOL_BYTES + s->off, s->len)) return v;
    return C_OTHER;
}
static u32 put(struct io *io, u32 k, u32 v)
{
    const struct cspan *s = &SPANS[k];
    DATA()->writes++;
    return cp_write(io, s->addr, s->len, POOLS + v * POOL_BYTES + s->off);
}

/* each span's field in the state word (SP_* order: curve bits 0-1, S-Gamut3 bits 2-3, save id bit 4, S-Gamut3.Cine bit 5) */
static const u8 SSHIFT[NSPANS] = { 0, 2, 4, 5 }, SMASK[NSPANS] = { 3, 3, 1, 1 };
static u32 sget(u32 st, u32 k) { return (st >> SSHIFT[k]) & SMASK[k]; }
static u32 sset(u32 st, u32 k, u32 v) { return (st & ~((u32)SMASK[k] << SSHIFT[k])) | (v & SMASK[k]) << SSHIFT[k]; }

/* What the camera holds in every span, into `state`. The first time the guards too, and anything that is neither Sony's nor ours: dead. Later
 * such a span (one the camera is just filling, or one a failed write left half done) is no reason to give up: nothing is written, and the
 * next call reads again. */
__attribute__((noinline)) static u32 look(struct io *io)
{
    volatile struct data *d = DATA();
    u32 was = d->state, first = !(was & S_KNOWN), st = 0;
    u64 base;
    d->reads++;
    for (u32 g = 0; first && g < NGUARDS; g++) {
        if (cp_lines(io, GUARDS[g].addr, GUARDS[g].len, &base)) return E_READ;
        if (!same(io->buf + (GUARDS[g].addr - base), GPOOL + GUARDS[g].off, GUARDS[g].len)) { d->dead = 1; return E_GUARD; }
    }
    for (u32 k = 0; k < NSPANS; k++) {
        u32 c = classify(io, k);
        if (c == C_UNREAD) return E_READ;
        if (c == C_OTHER) { if (first) d->dead = 1 + k; return E_OTHER; }
        st = sset(st, k, c);
    }
    st |= S_KNOWN | (first ? (st & 0x3fu) << 8 : was & 0x3f00u);    /* found: bits 8-13 */
#ifdef KEPT
    if ((first && sget(st, SP_CURVE)) || (was & S_ASK)) st |= S_ASK; /* ours was in already, or a request is still open: ask */
#endif
    d->state = st;
    return E_OK;
}

#ifdef KEPT
/* Sony's curve module on this body computes the curve only when one of its inputs is not what it was at the last picture. A new table is
 * no input: without this the picture keeps the curve it had, until the user changes something else. KEPT is one of the inputs it keeps
 * from picture to picture: the number of a scene, which has a say only while Sony's automatic gamma is on. Sony's one caller hands over
 * 8 or 9 there, never 1. With 1 in the kept copy, Sony's own compare finds a change at the next picture, puts its own number back and
 * computes the curve from the table as it is then. A 1 that is still there is a request still open: nothing to write. The line goes back
 * whole; what Sony's code changed in it in between, it changes again at the next picture. */
__attribute__((noinline)) static u32 ask(struct io *io)
{
    for (u32 k = 0;; k++) {
        u64 base;
        if (cp_lines(io, KEPT, 4, &base)) return E_READ;
        volatile u32 *n = (volatile u32 *)(io->buf + (KEPT - base));
        if (*n > 15) return E_KEPT;
        if (k || *n == 1) return E_OK;                                  /* read back: ours, or Sony's own again: it has been there */
        *n = 1;
        if (io->xfer(1, io->phys, base, 64)) return E_WRITE;
    }
}
#endif

static void rest(long ns) { struct { long s, ns; } t = { 0, ns }; sc2(101, (long)&t, 0); }      /* nanosleep */

/* the writes, in the only safe order: curve; S-Gamut3.Cine back to Sony's; a foreign colour table wanted: save guard, wait, table (Wide
 * Gamut R <-> Wide Gamut A4 keeps the guard on); Sony's wanted: table, save guard. With every table in: ask for the curve (KEPT) */
__attribute__((noinline)) static u32 apply(struct io *io, u32 wc, u32 wr)
{
    volatile struct data *d = DATA();
    u32 st = d->state;
#define PUT(k, v) do { if (put(io, (k), (v))) { d->state = st; return E_WRITE; } \
                       st = sset(st, (k), (v)); d->state = st; } while (0)
    if (sget(st, SP_CURVE) != wc) {
#ifdef KEPT
        st |= S_ASK;
#endif
        PUT(SP_CURVE, wc);
    }
    if (sget(st, SP_SG3C)) PUT(SP_SG3C, 0);
    if (wr) {
        if (!sget(st, SP_SAVEID)) {
            PUT(SP_SAVEID, 1);
            rest(20000000);                                          /* 20 ms: a save already past the list ends first */
        }
        if (sget(st, SP_SG3) != wr) {
            PUT(SP_SG3, wr);
            u32 on = classify(io, SP_SAVEID);                        /* gone when the coprocessor started again in between */
            if (!on) PUT(SP_SAVEID, 1);
            else if (on != 1) return on == C_OTHER ? E_OTHER : E_READ;
        }
    } else {
        if (sget(st, SP_SG3)) PUT(SP_SG3, 0);
        if (sget(st, SP_SAVEID)) PUT(SP_SAVEID, 0);
    }
#undef PUT
#ifdef KEPT
    if (st & S_ASK) {
        u32 e = ask(io);
        if (e) return e;                                             /* the bit stays: the next call asks again */
        d->state = st & ~S_ASK;
        d->asks++;
    }
#endif
    return E_OK;
}

static u32 settled(u32 st, u32 wc, u32 wr)
{
#ifdef KEPT
    if (st & S_ASK) return 0;
#endif
    return sget(st, SP_CURVE) == wc && sget(st, SP_SG3) == wr && sget(st, SP_SAVEID) == (wr != 0) && !sget(st, SP_SG3C);
}

/* What the profile in use asks for: the wanted curve | the wanted colour << 2 */
enum { BY_SENDER, BY_COMMIT, BY_MODE };
static u32 wanted(u32 by)
{
    volatile struct data *d = DATA();
    u32 pp = d->last_pp, g = d->last_g, c = d->last_c, wc = 0, wr = 0;
    if (pp >= 1 && pp <= 11) {
        if (g == G_KEY && d->fg[pp] <= NALIAS) wc = d->fg[pp];
        if (c == C_KEY && d->fc[pp] <= NALIAS) wr = d->fc[pp];
    }
    d->last_in = (pp & 0xff) | (g & 0xff) << 8 | (c & 0xff) << 16 | wc << 24 | wr << 26 | by << 28;
    return wc | wr << 2;
}

/* The switch for the profile in use (last_pp, 1..11, 0 PP off, with the gamma and colour mode it stores). It goes by what the camera holds now, not
 * by what this block wrote last. Only where no row of ours was ever in use (none wanted now, none written, none found) is the camera read once
 * and then left alone, and not even that for a mode change. Two threads may come at once: each waits longer than a switch takes, and what is
 * wanted is read again under the lock, so the last one through leaves what is wanted last. */
__attribute__((noinline)) static void do_switch(u32 by)
{
    volatile struct data *d = DATA();
    u32 w = wanted(by), got = 0;
    if (d->dead) { d->err = E_DEAD; return; }
    if (!(w | d->writes | (d->state & 0x3f00u)) && (by == BY_MODE || (d->state & S_KNOWN))) return;
    for (u32 k = 0; k < 400 && !(got = lock_try(&d->lock)); k++) { d->waits++; rest(1000000); }
    if (!got) { d->err = E_BUSY; return; }
    if (!d->dead) {
        struct io io;
        u32 e = io_open(&io), n = 0;
        w = wanted(by);
        if (!e) e = look(&io);
        if (!e && !settled(d->state, w & 3, w >> 2)) { n = 1; e = apply(&io, w & 3, w >> 2); }
        io_close(&io);
        d->err = e;
        if (!e) d->switches += n;
    }
    lock_drop(&d->lock);
}

/* The ninth entry's C part: Sony's PID_SET_PICTURE_PROFILE sender was called with x0 = the sequence's data: +4 the active profile, then 25
 * arrays of 11 u32 (gamma +0x34, colour mode +0x194) */
__attribute__((used, visibility("hidden"))) void pp_send(const volatile u8 *x0)
{
    volatile struct data *d = DATA();
    d->sends++;
    if (!x0) return;
    u32 pp = *(const volatile u32 *)(x0 + 4), g = 0xff, c = 0xff;
    if (pp > 11) return;                                             /* Sony asserts on it anyway: leave everything as it is */
    if (pp) {
        g = *(const volatile u32 *)(x0 + SEQ_GAMMA + 4 * (pp - 1));
        c = *(const volatile u32 *)(x0 + SEQ_COLOUR + 4 * (pp - 1));
    }
    d->last_pp = pp;
    d->last_g = g;
    d->last_c = c;
    do_switch(BY_SENDER);
}

/* The tenth entry's C part: Sony's thread has run a mode change step and is deleting it. One follows every switch-on, and by then the
 * coprocessor may have started again with Sony's tables. The sender need not be called for that, because the coprocessor keeps the profile
 * itself. So the switch runs again, with the profile as it was sent last, when the camera is on stills or in movie mode (2, 3) and the outer
 * state is the normal one (0). */
__attribute__((used, visibility("hidden"))) void pp_mode(void)
{
    volatile struct data *d = DATA();
    d->modes++;
    if ((*FN(word_t, F_MODE_IN)() & ~1u) == 2 && !*FN(word_t, F_OUTER)()) do_switch(BY_MODE);
}

/* a commit of the active profile switches at once (kind 0 gamma, 1 colour; v the value Sony is about to store) */
static void commit_switch(u32 kind, u32 v)
{
    volatile struct data *d = DATA();
    s32 pp = *(const volatile s32 *)(H.base + V_EDIT_PP);
    if (!d->last_pp || pp != (s32)d->last_pp) return;
    if (kind == 0) d->last_g = v; else d->last_c = v;
    d->commit_sw++;
    do_switch(BY_COMMIT);
}

static inline u32 get32(const volatile u8 *p) { return *(const volatile u32 *)p; }
static inline void put32(volatile u8 *p, u32 v) { *(volatile u32 *)p = v; }
static inline const volatile u32 *grows(void) { return (const volatile u32 *)(H.base + G_ROWS); }
static inline const volatile u32 *crows(void) { return (const volatile u32 *)(H.base + C_ROWS); }
static inline u32 mode(void) { return FN(u32fn, F_MODE)(); }
static inline u32 passes(u32 id, u32 key) { return FN(filt_t, F_FILTER)(id, key, mode(), 0) & 0xffu; }

/* The two runtime texts (libObj's own maker), once. Returns the label code. */
__attribute__((noinline)) static u32 label_make(void)
{
    static const char s_inst[] = "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv";
    static const char s_g[] __attribute__((aligned(8))) = LABEL_G;
    static const char s_c[] __attribute__((aligned(8))) = LABEL_C;
    static const char s_g2[] __attribute__((aligned(8))) = LABEL_G2;
    static const char s_c2[] __attribute__((aligned(8))) = LABEL_C2;
    volatile struct data *d = DATA();
    u64 a = (u64)FN(dlsym_t, APPFW_DLSYM)(0, s_inst);
    u64 lb = a - LIBOBJ_INST;
    if (!a || (lb & 0xfff)) return 2;
    for (u32 k = 0; k < 7; k++)
        if (((const volatile u32 *)(lb + LIBOBJ_INST))[k] != G_INST[k]) return 2;
    for (u32 k = 0; k < 8; k++)
        if (((const volatile u32 *)(lb + LIBOBJ_MKTEXT))[k] != G_MKTEXT[k]) return 2;
    u64 impl = *(const volatile u64 *)(lb + LIBOBJ_IMPL);
    u64 table = impl ? *(const volatile u64 *)(impl + 0x20) : 0;
    if (!table) return 3;
    int g = ((mktext_t)(lb + LIBOBJ_MKTEXT))((void *)table, s_g, (void *)&d->rec[0]);
    if (g == -1 || ((u32)g >> 24) != 1) return 3;
    int c = ((mktext_t)(lb + LIBOBJ_MKTEXT))((void *)table, s_c, (void *)&d->rec[2]);
    if (c == -1 || ((u32)c >> 24) != 1) return 3;
    int g2 = ((mktext_t)(lb + LIBOBJ_MKTEXT))((void *)table, s_g2, (void *)&d->rec[4]);
    if (g2 == -1 || ((u32)g2 >> 24) != 1) return 3;
    int c2 = ((mktext_t)(lb + LIBOBJ_MKTEXT))((void *)table, s_c2, (void *)&d->rec[6]);
    if (c2 == -1 || ((u32)c2 >> 24) != 1) return 3;
    d->gtext = (u32)g;
    d->ctext = (u32)c;
    d->gtext2 = (u32)g2;
    d->ctext2 = (u32)c2;
    d->ag[0].id = ALIAS_G;
    d->ag[0].text = (u32)g;
    d->ag[1].id = ALIAS_G2;
    d->ag[1].text = (u32)g2;
    d->ac[0].id = ALIAS_C;
    d->ac[0].text = (u32)c;
    d->ac[1].id = ALIAS_C2;
    d->ac[1].text = (u32)c2;
    return 1;
}

static u32 labels_ok(void)
{
    volatile struct data *d = DATA();
    if (!d->label) {
        d->label = 9;
        d->label = label_make();
    }
    return d->label == 1;
}

/* The profile a display call is about, from its return address (0: a caller the block does not know: Sony's answer). A body whose
 * profile list does not show the rows through these helpers has no LR_LIST_*: its list keeps Sony's text (S-Log3 / S-Gamut3). */
static u32 ctx_pp(u64 lr, u64 x19, u64 pm1)
{
    volatile struct data *d = DATA();
    u64 o = lr - H.base;
    s32 pp;
#ifndef LR_LIST_G
    (void)x19;
#endif
    if (o == LR_EDIT_G || o == LR_EDIT_C)
        pp = *(const volatile s32 *)(H.base + V_EDIT_PP);           /* PP edit top: the profile being edited */
    else if (o == LR_SCR2_G || o == LR_SCR2_C)
        pp = (s32)(u32)pm1 + 1;                                      /* second PP screen: its SCR2_REG holds the profile - 1 */
#ifdef LR_LIST_G
    else if (o == LR_LIST_G || o == LR_LIST_C)
        pp = *(const volatile s32 *)(x19 + LIST_PP_OFF);           /* PP1..PP11 rows: [this + LIST_PP_OFF] is the profile */
#endif
    else {
        d->unknown++;
        d->last_unknown = (u32)o;
        return 0;
    }
    return (pp >= 1 && pp <= 11) ? (u32)pp : 0;
}

static const u32 GIDS[NALIAS] = { ALIAS_G, ALIAS_G2 }, CIDS[NALIAS] = { ALIAS_C, ALIAS_C2 };

/* alias k's index in a filled table, or -1: both virtual (count above the capacity: the last two indexes) or both in place as the last two
 * entries */
static s32 alias_at(const volatile u8 *t, u32 count_off, u32 ent_off, u32 cap, u32 k, const u32 *ids)
{
    u32 n = get32(t + count_off);
    if (n < NALIAS || n > cap + NALIAS) return -1;
    if (n > cap) return (s32)(n - NALIAS + k);
    if (get32(t + ent_off + 8 * (n - NALIAS + k)) == ids[k]) return (s32)(n - NALIAS + k);
    return -1;
}
/* which alias row `row` is (1, 2), 0 for any other row */
static u32 alias_of(const volatile u8 *t, u32 count_off, u32 ent_off, u32 cap, s32 row, const u32 *ids)
{
    for (u32 k = 0; k < NALIAS; k++) {
        s32 ai = alias_at(t, count_off, ent_off, cap, k, ids);
        if (ai >= 0 && row == ai) return k + 1;
    }
    return 0;
}
/* how many entries Sony's search may read: the count, less the virtual pair, never above the capacity */
static u32 sony_n(const volatile u8 *t, u32 count_off, u32 cap)
{
    u32 n = get32(t + count_off);
    if (n > cap) n -= NALIAS;
    return n > cap ? cap : n;
}

__attribute__((used, visibility("hidden"))) void pp_gfill(volatile u8 *h)
{
    volatile struct data *d = DATA();
    const volatile u32 *r = grows();
    u32 n = 0, seen = 0;
    for (u32 i = 0; i < G_NROWS; i++) {
        u32 key = r[3 * i];
        if (passes(F_GAMMA_ID, key)) {
            put32(h + 0x14 + 8 * n, r[3 * i + 1]);
            put32(h + 0x18 + 8 * n, r[3 * i + 2]);
            n++;
            if (key == G_KEY) seen = 1;
        }
    }
    if (seen && labels_ok()) {
        if (n + NALIAS <= G_CAP)
            for (u32 k = 0; k < NALIAS; k++) { put32(h + 0x14 + 8 * (n + k), d->ag[k].id); put32(h + 0x18 + 8 * (n + k), d->ag[k].text); }
        n += NALIAS;
    }
    put32(h + 0x10, n);
    put32(h + 0x00, 1);
    put32(h + 0x04, G_TITLE);
    put32(h + 0x08, G_HELP);
    put32(h + 0x0c, HDR_WORD);
    d->fills_g++;
}

__attribute__((used, visibility("hidden"))) void pp_cfill(volatile u8 *h)
{
    volatile struct data *d = DATA();
    const volatile u32 *r = crows();
    u32 n = 0, seen = 0;
#ifdef F_CMODE
    u32 alt = 0;
    if (FN(u32fn, F_CMODE)() == 1) alt = mode() != 2;
#endif
    for (u32 i = 0; i < C_NROWS; i++) {
        u32 key = r[3 * i];
        if (passes(F_COLOUR_ID, key)) {
            u32 id = r[3 * i + 1];
            put32(h + 0x14 + 8 * n, id);
#ifdef F_CMODE
            put32(h + 0x18 + 8 * n, (id == C_ALT_ID && alt) ? C_ALT_TEXT : r[3 * i + 2]);
#else
            put32(h + 0x18 + 8 * n, r[3 * i + 2]);           /* a body whose colour list has no other text (its fill has no such check) */
#endif
            n++;
            if (key == C_KEY) seen = 1;
        }
    }
    if (seen && labels_ok()) {
        if (n + NALIAS <= C_CAP)
            for (u32 k = 0; k < NALIAS; k++) { put32(h + 0x14 + 8 * (n + k), d->ac[k].id); put32(h + 0x18 + 8 * (n + k), d->ac[k].text); }
        n += NALIAS;
    }
    put32(h + 0x00, 4);
    put32(h + 0x10, n);
    put32(h + 0x04, C_TITLE);
    put32(h + 0x08, C_TITLE + 1);
    put32(h + 0x0c, HDR_WORD);
    d->fills_c++;
}

/* one flag byte per listed colour row: the profile record's byte +0x15 + key; both alias rows get S-Gamut3's (Sony's two callers keep the
 * flags in a 12-byte zeroed buffer with at least 2 more bytes of their own frame after it, which pp.py checks on each body; on the
 * A7 IV 6.02 at x29+0xa8 and x29+0x70). A body whose own helper writes the flags in a fixed order (CFL_SONY_I0: its first four
 * instructions) gets Sony's helper first, through the thunk below, then the alias rows' two flags after the listed rows. */
#ifdef CFL_SONY_I0
void pp_sony_cflags(volatile u8 *flags, const volatile u8 *rec);
#endif
__attribute__((used, visibility("hidden"))) void pp_cflags(volatile u8 *flags, const volatile u8 *rec)
{
    const volatile u32 *r = crows();
    u32 n = 0, seen = 0;
#ifdef CFL_SONY_I0
    pp_sony_cflags(flags, rec);
    for (u32 i = 0; i < C_NROWS; i++) {
        if (passes(F_COLOUR_ID, r[3 * i])) {
            if (r[3 * i] == C_KEY) seen = 1;
            n++;
        }
    }
#else
    for (u32 i = 0; i < C_NROWS; i++) {
        if (passes(F_COLOUR_ID, r[3 * i])) {
            u32 key = r[3 * i];
            if (key <= 0xb) flags[n] = rec[CFL_BASE + key];
            if (key == C_KEY) seen = 1;
            n++;
        }
    }
#endif
    if (seen && labels_ok())
        for (u32 k = 0; k < NALIAS; k++) flags[n + k] = rec[CFL_BASE + C_KEY];
}

__attribute__((used, visibility("hidden"))) volatile u8 *pp_get(volatile u8 *t, u32 kind, s32 idx)
{
    if (kind > 10) {
#ifdef F_GET_FAIL
        return (volatile u8 *)FN(getfail_t, F_GET_FAIL)();         /* the getter's own failure path, as it is (it returns 0) */
#else
        FN(assert_t, F_ASSERT)(H.base + A_FILE, A_LINE, H.base + A_EXPR);
        return 0;
#endif
    }
    if (kind == 1) {
        u32 n = get32(t + 0x2c);
        if (n > G_CAP && n <= G_CAP + NALIAS && idx >= (s32)(n - NALIAS) && idx < (s32)n) return (volatile u8 *)&DATA()->ag[idx - (s32)(n - NALIAS)];
    }
    if (kind == 4) {
        u32 n = get32(t + 0xf0);
        if (n > C_CAP && n <= C_CAP + NALIAS && idx >= (s32)(n - NALIAS) && idx < (s32)n) return (volatile u8 *)&DATA()->ac[idx - (s32)(n - NALIAS)];
    }
    return t + (s64)idx * 8 + CB0_OFF[kind];
}

__attribute__((used, visibility("hidden"))) u32 pp_gtorow(volatile u8 *t, s32 value, u64 x19, u64 pm1, u64 lr)
{
    volatile struct data *d = DATA();
    if (value == (s32)G_KEY && alias_at(t, 0x2c, 0x30, G_CAP, 0, GIDS) >= 0) {
        u32 pp = ctx_pp(lr, x19, pm1);
        u32 f = pp ? d->fg[pp] : 0;
        if (f >= 1 && f <= NALIAS) {
            s32 ai = alias_at(t, 0x2c, 0x30, G_CAP, f - 1, GIDS);
            if (ai >= 0) { d->shown++; return (u32)ai; }
        }
    }
    const volatile u32 *r = grows();
    u32 id = 0, n = sony_n(t, 0x2c, G_CAP);
    for (u32 j = 0; j < G_NROWS; j++)
        if ((s32)r[3 * j] == value) { id = r[3 * j + 1]; break; }
    for (u32 i = 0; i < n; i++)
        if (get32(t + 0x30 + 8 * i) == id) return i;
    return 0;
}

__attribute__((used, visibility("hidden"))) u32 pp_ctorow(volatile u8 *t, s32 value, u64 x19, u64 pm1, u64 lr)
{
    volatile struct data *d = DATA();
    if (value == (s32)C_KEY && alias_at(t, 0xf0, 0xf4, C_CAP, 0, CIDS) >= 0) {
        u32 pp = ctx_pp(lr, x19, pm1);
        u32 f = pp ? d->fc[pp] : 0;
        if (f >= 1 && f <= NALIAS) {
            s32 ai = alias_at(t, 0xf0, 0xf4, C_CAP, f - 1, CIDS);
            if (ai >= 0) { d->shown++; return (u32)ai; }
        }
    }
    const volatile u32 *r = crows();
    u32 w6 = 0, n = sony_n(t, 0xf0, C_CAP);
    for (u32 j = 0; j < C_NROWS; j++) {
        if ((s32)r[3 * j] != value) continue;
        for (u32 i = 0; i < n; i++)
            if (get32(t + 0xf4 + 8 * i) == r[3 * j + 1]) w6 = r[3 * j + 1];
    }
    for (u32 i = 0; i < n; i++)
        if (get32(t + 0xf4 + 8 * i) == w6) return i;
    return 0;
}

static void commit_flag(volatile u8 *flags, u32 alias)
{
    volatile struct data *d = DATA();
    s32 pp = *(const volatile s32 *)(H.base + V_EDIT_PP);
    d->commits++;
    if (alias) d->alias_commits++;
    if (pp >= 1 && pp <= 11) flags[pp] = (u8)alias;
}

__attribute__((used, visibility("hidden"))) u32 pp_gval(volatile u8 *t, s32 row, u64 lr)
{
    u32 alias = alias_of(t, 0x2c, 0x30, G_CAP, row, GIDS);
    u32 v = 0;
    if (alias) v = G_KEY;
    else {
        const volatile u32 *r = grows();
        u32 id = get32(t + 0x30 + (s64)row * 8);
        for (u32 j = 0; j < G_NROWS; j++)
            if (r[3 * j + 1] == id) { v = r[3 * j]; break; }
    }
    if (lr - H.base == LR_COMMIT_G) {
        commit_flag(DATA()->fg, alias);
        commit_switch(0, v);
    }
    return v;
}

__attribute__((used, visibility("hidden"))) u32 pp_cval(volatile u8 *t, s32 row, u64 lr)
{
    u32 alias = alias_of(t, 0xf0, 0xf4, C_CAP, row, CIDS);
    u32 v = 0;
    if (alias) v = C_KEY;
    else {
        const volatile u32 *r = crows();
        u32 id = get32(t + 0xf4 + (s64)row * 8);
        for (u32 j = 0; j < C_NROWS; j++)
            if (r[3 * j + 1] == id) { v = r[3 * j]; break; }
    }
    if (lr - H.base == LR_COMMIT_C) {
        commit_flag(DATA()->fc, alias);
        commit_switch(1, v);
    }
    return v;
}

/* The entries the jumps reach (in the order of struct hdr's e[]): the display helpers also pass x19, the second screen's profile register
 * (SCR2_REG) and the return address; the commit helpers the return address. */
__asm__(".section .text.1thunk,\"ax\",@progbits\n"
        ".p2align 2\n"
        ".global pp_t_gfill\npp_t_gfill:\n  b pp_gfill\n"
        ".global pp_t_cfill\npp_t_cfill:\n  b pp_cfill\n"
        ".global pp_t_cflags\npp_t_cflags:\n  b pp_cflags\n"
        ".global pp_t_get\npp_t_get:\n  b pp_get\n"
        ".global pp_t_gtorow\npp_t_gtorow:\n  mov x2, x19\n  mov x3, " SCR2_REG "\n  mov x4, x30\n  b pp_gtorow\n"
        ".global pp_t_ctorow\npp_t_ctorow:\n  mov x2, x19\n  mov x3, " SCR2_REG "\n  mov x4, x30\n  b pp_ctorow\n"
        ".global pp_t_gval\npp_t_gval:\n  mov x2, x30\n  b pp_gval\n"
        ".global pp_t_cval\npp_t_cval:\n  mov x2, x30\n  b pp_cval\n"
        /* the ninth: Sony's sender, entered through its first 16 bytes (x16 used). pp_send(x0), then Sony's first four
         * instructions (position independent: the build checks them) and on at the sender + 16 with every argument register and x30 as they came */
        ".global pp_t_send\npp_t_send:\n"
        "  stp x29, x30, [sp, #-32]!\n  mov x29, sp\n  stp x0, x1, [sp, #16]\n"
        "  bl pp_send\n"
        "  ldp x0, x1, [sp, #16]\n  ldp x29, x30, [sp], #32\n"
        "  .inst " SEND_I0 "\n  .inst " SEND_I1 "\n  .inst " SEND_I2 "\n  .inst " SEND_I3 "\n"
        "  adr x16, H\n  ldr x16, [x16, #8]\n"
        "  movz x17, #" SEND_RET_LO "\n  movk x17, #" SEND_RET_HI ", lsl #16\n  add x16, x16, x17\n  br x16\n"
        /* the tenth, the same way: Sony's function that deletes a mode change step */
        ".global pp_t_mode\npp_t_mode:\n"
        "  stp x0, x30, [sp, #-16]!\n  bl pp_mode\n  ldp x0, x30, [sp], #16\n"
        "  .inst " GONE_I0 "\n  .inst " GONE_I1 "\n  .inst " GONE_I2 "\n  .inst " GONE_I3 "\n"
        "  adr x16, H\n  ldr x16, [x16, #8]\n"
        "  movz x17, #" GONE_RET_LO "\n  movk x17, #" GONE_RET_HI ", lsl #16\n  add x16, x16, x17\n  br x16\n"
        ".text\n");
#ifdef CFL_SONY_I0
/* Sony's colour flags helper as it is: its first four instructions (position independent: the build checks them), then on at its + 16,
 * with x0, x1 and x30 as pp_cflags called it */
__asm__(".text\n.p2align 2\n"
        ".global pp_sony_cflags\npp_sony_cflags:\n"
        "  .inst " CFL_SONY_I0 "\n  .inst " CFL_SONY_I1 "\n  .inst " CFL_SONY_I2 "\n  .inst " CFL_SONY_I3 "\n"
        "  adr x16, H\n  ldr x16, [x16, #8]\n"
        "  movz x17, #" CFL_RET_LO "\n  movk x17, #" CFL_RET_HI ", lsl #16\n  add x16, x16, x17\n  br x16\n");
#endif
