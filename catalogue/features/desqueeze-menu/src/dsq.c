/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 *
 * The code block behind De-Squeeze Display on the bodies that never got it from Sony: a hidden item of Sony's menu is shown again with
 * nine choices, Off and eight shapes of the finished picture. dsqmenu.py builds it for one body: it writes pool.h from the body's places
 * (bodies/ here, the Open Gate menu's body file for the menu's common ones) and from the camera's own files.
 *
 * WHAT A CHOICE WRITES. The preview's shape is worked out by two small functions of the coprocessor's program (cpapp-b.bin): one says how
 * a picture is fitted into a screen, one its height and width as a fraction. A choice changes the constants in them, and the table entries
 * that say where the focus frames lie, all in the coprocessor's RAM (pool.h PLACES; dsqmenu.py names each). Sony's own code then does the
 * rest. The picture that is recorded is not touched, and none of these places is a saved setting.
 *
 * WHAT IS NEVER DONE. The block calls none of Sony's De-Squeeze functions and no function that stores a setting: the item and its rows
 * carry the number Sony's items without a setting carry, so nothing about a choice is kept by the camera. The item answers "not here" when
 * the list of items for My Menu is made, and it is offered for no custom key. Where the camera saves an item's number by itself (the one
 * under the cursor when the menu is left), the builder's record makes it the number of the item listed before ours.
 *
 * WHAT A CHOICE LOOKS AT FIRST. Every line it would write must be as in the camera's own file outside our places, and each of our places
 * must hold the bytes of one known state: the camera's own, the Open Gate menu's (its rear screen step uses some of the same words), or one
 * of our choices. The word with the output size says whether the Open Gate menu's item is on: it holds the camera's own size, or one of those
 * that item writes there (pool.h SIZES, out of the item's own records). Anything else in any of these: nothing is written. Off gives back the
 * camera's own bytes, or the Open Gate menu's while its item is on. When a write fails, all that was written is put back as it was found.
 *
 * WHEN. Nothing runs by itself. After the power switch or a battery pull the coprocessor starts again with its own program: Off, and the
 * item says so, for it reads the coprocessor (at most once a second, for Sony's menu asks for the value on every redraw).
 *
 * The code page holds this code and its constants; the data page this block's words and, from ROWS_AT, the list of the nine rows in the
 * order they are shown (the loader's; the block only adds the labels made here). Freestanding and position independent: no relocations, no
 * data section.
 */
typedef unsigned long u64;
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

typedef void *(*dlsym_t)(void *handle, const char *name);
typedef u32 *(*mode_t_)(void);
typedef void (*layout_t)(volatile u32 *in, volatile u32 *out);
typedef u64 (*alloc_t)(u32 size, u32 *handle);
typedef u64 (*free_t)(u32 handle);
typedef u32 (*xfer_t)(u32 dir, u64 src, u64 dst, u32 size);
typedef int (*mktext_t)(void *table, const char *text, void *record_ptr);
typedef u32 (*vis_t)(void);

#define NCHOICE 9u
/* One 64-byte line of the coprocessor's memory: its bytes in the camera's own file, and which of them (a bit each) must be found as they
 * are there. The others are our places, or data beside a table that is not ours to judge; they are written back as they were read. */
struct line { u32 at, pad; u64 keep; u8 b[64]; };
/* n bytes at `at` of LINES[line]. group 0: a movie place, its bytes for each state at `from` in MOVIE[state]; 1: a stills one, in STILLS. */
struct place { u8 line, at, n, group; u16 from, pad; };
#include "pool.h"

struct hdr {
    u32 magic, version;
    u64 base;                  /* load base of appFw.so in this process (the loader's) */
    u64 data;                  /* address of the data page (the loader's) */
};
/* The data page. label: 0 not tried, 9 in progress, 1 the labels are made and in the rows; 2 text library not found or not the code
 * expected, 3 no text record made, 4 a row not as expected, 11 /proc/self/mem not open, 12 a row did not read back. staged: the row browsed
 * to + 1; seen: the last answer kept for a second (see seen_get); err: the last choice's error, gerr the last read's; busy: 1 while one of
 * them runs; wrote: lines written since the start. */
struct data { u32 label, staged, seen, busy, err, gerr, commits, wrote, undo_failed, pad[7]; u64 rec[2 * NLABEL]; };
_Static_assert(sizeof(struct data) <= ROWS_AT, "the block's own words end where the rows begin");
__attribute__((section(".text.0hdr"), used, visibility("hidden"))) const volatile struct hdr H = { MAGIC, 1, 0, 0 };

/* the loader's two words, one instruction each */
__attribute__((const)) static inline u64 appfw(void) { u64 v; __asm__("ldr %0, H + 8" : "=r"(v)); return v; }
__attribute__((const)) static inline u64 page(void) { u64 v; __asm__("ldr %0, H + 16" : "=r"(v)); return v; }
#define FN(type, addr) ((type)(appfw() + (addr)))
#define DATA() ((volatile struct data *)page())
#define RD32(a) (*(const volatile u32 *)(a))
#define RD64(a) (*(const volatile u64 *)(a))
enum { E_OK, E_MODE, E_ALIAS, E_BUSY, E_SETUP, E_MEM, E_UNKNOWN, E_WRITE, E_UNDO };

/* a system call with one to six arguments: one routine under five names (the kernel does not look at the registers a call does not use) */
#define HID __attribute__((visibility("hidden")))
HID long sc1(long n, long a);
HID long sc2(long n, long a, long b);
HID long sc3(long n, long a, long b, long c);
HID long sc4(long n, long a, long b, long c, long d);
HID long sc6(long n, long a, long b, long c, long d, long e, long f);
__asm__(".section .text.sc,\"ax\",%progbits\n.p2align 2\n.hidden sc1\n.hidden sc2\n.hidden sc3\n.hidden sc4\n.hidden sc6\n"
        ".globl sc1\n.globl sc2\n.globl sc3\n.globl sc4\n.globl sc6\nsc1:\nsc2:\nsc3:\nsc4:\nsc6:\n"
        "mov x8, x0\nmov x0, x1\nmov x1, x2\nmov x2, x3\nmov x3, x4\nmov x4, x5\nmov x5, x6\nsvc #0\nret\n.text\n");
#define OPEN(path, flags) sc3(56, -100, (long)(path), (flags))
#define CLOSE(fd) sc1(57, (fd))
#define MAPPED(m) (((m) & 0xfff) == 0 && (unsigned long)(m) < 0xfffffffffffff000UL)
__attribute__((noinline)) static void *sym(const char *name) { return FN(dlsym_t, APPFW_DLSYM)(0, name); }

/* ---- the coprocessor's memory: whole 64-byte lines through a 4 KB buffer of Sony's memory manager, as the Open Gate menu's block. */
struct io { xfer_t xfer; volatile u8 *buf; u64 phys; };

/* the line at `line` into the buffer; 0 on success: a buffer that still holds the filling was not transferred to, whatever the call says */
__attribute__((noinline)) static u32 line_in(struct io *io, u32 line)
{
    u32 k, same = 0;
    for (k = 0; k < 64; k++) io->buf[k] = 0xee;
    if (io->xfer(0, line, io->phys, 64)) return 1;
    for (k = 0; k < 64; k++) same += io->buf[k] == 0xee;
    return same == 64;
}
/* Our places of line i set to their bytes in the line image `img`: the line as just read with them in it, written, read back and compared. */
__attribute__((noinline)) static u32 put(struct io *io, u32 i, const u8 *img)
{
    u32 at = LINES[i].at, bad = line_in(io, at);
    if (bad) return bad;
    for (u32 back = 0; back < 2; back++) {
        for (const struct place *q = PLACES; q < PLACES + NPLACE; q++) {
            if (q->line != i) continue;
            for (u32 k = q->at; k < q->at + (u32)q->n; k++) {
                if (back) bad |= io->buf[k] ^ img[k];
                else io->buf[k] = img[k];
            }
        }
        if (!back && (io->xfer(1, io->phys, at, 64) || line_in(io, at))) return 1;
    }
    return bad;
}
/* The states of its group whose bytes place q holds in the line image `line`, a bit each. 0: something else is there. */
__attribute__((noinline)) static u32 fits(const u8 *line, const struct place *q)
{
    const u8 *s = q->group ? STILLS[0] : MOVIE[0];
    u32 m = 0, step = q->group ? sizeof STILLS[0] : sizeof MOVIE[0], n = q->group ? NCHOICE : NCHOICE + 1u;
    for (u32 t = 0; t < n; t++, s += step) {
        u32 bad = 0;
        for (u32 k = 0; k < q->n; k++) bad |= s[q->from + k] ^ line[q->at + k];
        if (!bad) m |= 1u << t;
    }
    return m;
}

/* The choice the camera holds, read from one place of the mode it is in: the fraction of the movie picture or of the stills one. Movie
 * state 0 is the camera's own, 1 the Open Gate menu's, then ours from choice 1 on; stills states are the choices. */
__attribute__((noinline)) static u32 look(struct io *io, u32 movie, u32 *now)
{
    const struct place *q = &PLACES[movie ? KEY_MOVIE : KEY_STILLS];
    if (line_in(io, LINES[q->line].at)) return E_MEM;
    u8 line[64];
    for (u32 k = 0; k < 64; k++) line[k] = io->buf[k];
    u32 m = fits(line, q), t = 0;
    if (!m) return E_UNKNOWN;
    while (!(m >> t & 1)) t++;
    *now = movie && t ? t - 1u : t;
    return E_OK;
}
/* Choice k, for movie and stills. All lines are read and judged before the first is written. Lines are in the order of the writes: the
 * frames, the constants, and last the line with the switch that makes stills use them; toward Off the other way round. */
__attribute__((noinline)) static u32 go(struct io *io, u32 k)
{
    volatile struct data *d = DATA();
    u8 was[NLINE][64], img[64];
    u32 done = 0, bad = 0, size = 0, gate = 0;
    for (u32 i = 0; i < NLINE; i++) {
        if (line_in(io, LINES[i].at)) return E_MEM;
        for (u32 b = 0; b < 64; b++) {
            was[i][b] = io->buf[b];
            if ((LINES[i].keep >> b & 1) && was[i][b] != LINES[i].b[b]) return E_UNKNOWN;
        }
    }
    for (const struct place *q = PLACES; q < PLACES + NPLACE; q++) if (!fits(was[q->line], q)) return E_UNKNOWN;
    if (line_in(io, OUTSIZE_AT & ~63u)) return E_MEM;
    for (u32 b = 4; b--; ) size = size << 8 | io->buf[(OUTSIZE_AT & 63u) + b];
    while (gate < NSIZE && SIZES[gate] != size) gate++;
    if (gate == NSIZE) return E_UNKNOWN;
    const u8 *to[2] = { MOVIE[k ? k + 1u : gate != 0], STILLS[k] };
    for (u32 j = 0; j < NLINE && !bad; j++) {
        u32 i = k ? j : NLINE - 1u - j, diff = 0;
        for (u32 b = 0; b < 64; b++) img[b] = was[i][b];
        for (const struct place *q = PLACES; q < PLACES + NPLACE; q++) {
            if (q->line != i) continue;
            for (u32 b = 0; b < q->n; b++) {
                u8 v = to[q->group][q->from + b];
                diff |= img[q->at + b] ^ v;
                img[q->at + b] = v;
            }
        }
        if (!diff) continue;
        done |= 1u << i;
        d->wrote++;
        bad = put(io, i, img);
    }
    if (!bad) return E_OK;
    bad = 0;
    for (u32 j = 0; j < NLINE; j++) {
        u32 i = k ? NLINE - 1u - j : j;
        if (done >> i & 1) bad |= put(io, i, was[i]);
    }
    d->undo_failed |= bad;
    return bad ? E_UNDO : E_WRITE;
}

static u32 sysmode(void) { return *FN(mode_t_, APPFW_SYSTEM_MODE)(); }
/* A choice waits off stills and movie, and in movie while Sony's own Rec Frame Rate item is greyed (while recording, ...), as in the Open
 * Gate menu. */
__attribute__((noinline)) static u32 blocked(void)
{
    u32 m = sysmode(), r = 0;
    if (m == 2) return 0;
    if (m != 3) return 1;
    for (u32 k = 0; k < NRFR; k++)
        if (FN(vis_t, RFR[k][0])() & 0xff) r |= FN(vis_t, RFR[k][1])() & 0xff;
    return r;
}

/* LOOK: the choice the camera holds into *k, nothing written. Otherwise choice *k; then one request for a new layout of the preview, as Sony's
 * own De-Squeeze makes it, when anything was written. One at a time: the one that comes second does nothing (E_BUSY). */
enum { LOOK, CHOICE };
__attribute__((noinline)) static u32 work(u32 how, u32 *k)
{
    volatile struct data *d = DATA();
    alloc_t alloc = (alloc_t)sym("_Z9dmm_allocjPj");
    free_t dfree = (free_t)sym("_Z8dmm_freej");
    struct io io;
    u32 handle = 0, r = E_SETUP;
    io.xfer = (xfer_t)sym("sen_dma_transfer");
    if (!alloc || !dfree || !io.xfer) return r;
    if (__atomic_exchange_n((u32 *)&d->busy, 1u, __ATOMIC_ACQUIRE)) return E_BUSY;
    u32 before = d->wrote;
    io.phys = alloc(4096, &handle);
    long fd = OPEN("/dev/mem", 2 | 0x101000), m = -1;                               /* O_RDWR | O_SYNC: a mapping the caches keep out of */
    /* Sony hands the buffer out on a 64-byte line, seldom on a page. One line of it is used: it lies whole in the page mapped here */
    if (fd >= 0 && !(io.phys & 63) && io.phys >= BUF_PHYS_LO && io.phys < BUF_PHYS_HI) m = sc6(222, 0, 4096, 3, 1, fd, (long)(io.phys & ~0xfffUL));
    if (MAPPED(m)) {
        io.buf = (volatile u8 *)m + (io.phys & 0xfff);
        r = how == LOOK ? look(&io, sysmode() != 2, k) : go(&io, *k);
        sc2(215, m, 4096);
    }
    if (fd >= 0) CLOSE(fd);
    if (handle) dfree(handle);
    if (d->wrote != before) {
        volatile u32 req[16];
        for (u32 i = 0; i < 16; i++) req[i] = 0;
        FN(layout_t, APPFW_LAYOUT)(req, req + 12);
    }
    __atomic_store_n((u32 *)&d->busy, 0u, __ATOMIC_RELEASE);
    return r;
}

/* ---- the getter's short memory (as the Open Gate menu's, whose idea is Maximapple's): Sony's menu asks for the value each time it draws the
 * page, and each answer would read the coprocessor. `seen`: 0 nothing kept; else the kernel's clock in ms (its low 28 bits) << 4 | choice
 * + 1. One word, so a reader never sees half of it. When the clock can not be read or went back, the camera is read as before. */
#define KEEP_MS 1000u
static u32 now_ms(u32 *ms)
{
    long ts[2] = { 0, 0 };
    if (sc2(113, 7, (long)ts)) return 0;                                            /* clock_gettime(CLOCK_BOOTTIME, &ts) */
    *ms = (u32)((u64)ts[0] * 1000u + (u64)ts[1] / 1000000u) & 0x0fffffffu;
    return 1;
}
static u32 seen_get(u32 *k)
{
    u32 w = DATA()->seen, ms;
    if (!w || !now_ms(&ms) || ((ms - (w >> 4)) & 0x0fffffffu) >= KEEP_MS) return 0;
    *k = (w & 15u) - 1u;
    return 1;
}
static void seen_put(u32 k)
{
    u32 ms;
    DATA()->seen = now_ms(&ms) ? ms << 4 | (k + 1u) : 0u;
}

/* ---- the labels Sony has no text for: one runtime text record each, made with the camera's own text maker, its number written into the row
 * itself (Sony's menu takes a row's text from there) and into the row's copy in the data page. */

/* `v` over `old` at row + o (appFw.so's records are read-only once loaded) through /proc/self/mem, read back; 0 on success */
__attribute__((noinline)) static u32 poke(long fd, u64 at, u32 old, u32 v)
{
    if (RD32(at) != old) return 1;
    return sc4(68, fd, (long)&v, 4, (long)at) != 4 || RD32(at) != v;
}
__attribute__((noinline)) static u32 label_make(void)
{
    volatile struct data *d = DATA();
    u64 a = (u64)sym("_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv"), lb = a - LIBOBJ_INST;
    if (!a || (lb & 0xfff)) return 2;
    for (u32 k = 0; k < 15; k++) if (RD32((k < 7 ? a : lb + LIBOBJ_MKTEXT - 28) + 4UL * k) != G_TEXT[k]) return 2;
    u64 impl = RD64(lb + LIBOBJ_IMPL), table = impl ? RD64(impl + 0x20) : 0;
    if (!table) return 0;                                                           /* the camera is still starting: again at the next call */
    for (u32 k = 0; k < 2 * NLABEL; k++) if (RD32(appfw() + LABELS[k >> 1].row + (k & 1 ? ROW_HELP : ROW_TEXT)) != LABELS[k >> 1].old[k & 1]) return 4;
    u32 id[NLABEL];
    for (u32 k = 0; k < NLABEL; k++) {
        id[k] = (u32)((mktext_t)(lb + LIBOBJ_MKTEXT))((void *)table, LABELS[k].s, (void *)&d->rec[2 * k]);
        if (id[k] >> 24 != 1) return 3;
    }
    long fd = OPEN("/proc/self/mem", 2);
    if (fd < 0) return 11;
    u32 bad = 0, j;
    for (j = 0; j < 2 * NLABEL && !bad; j++) {
        u32 k = j >> 1, h = j & 1, o = h ? ROW_HELP : ROW_TEXT;
        bad = poke(fd, appfw() + LABELS[k].row + o, LABELS[k].old[h], id[k]);
        *(volatile u32 *)(page() + ROWS_AT + ROW_BYTES * LABELS[k].k + o) = id[k];
    }
    while (bad && j-- > 0) poke(fd, appfw() + LABELS[j >> 1].row + (j & 1 ? ROW_HELP : ROW_TEXT), id[j >> 1], LABELS[j >> 1].old[j & 1]);
    CLOSE(fd);
    return bad ? 12 : 1;
}
/* 1 when the labels are in the rows. Made once, at the first call from Sony's menu. */
__attribute__((noinline)) static u32 label(void)
{
    volatile struct data *d = DATA();
    if (d->label == 0 && __atomic_exchange_n((u32 *)&d->label, 9u, __ATOMIC_ACQUIRE) == 0) d->label = label_make();
    return d->label == 1;
}

/* ---- the item's functions, in the places of Sony's own. A value is the choice's number. */
u32 dsq_one(void) { return 1; }                     /* every row is listed */
u32 dsq_zero(void) { return 0; }                    /* and nothing is ever greyed: a choice that can not be taken now is refused (blocked) */
/* Is the item listed? Not without its labels, and not in the list a My Menu page is filled from: the camera would save the item's number. */
u32 dsq_vis(void)
{
    u64 from = (u64)__builtin_return_address(0);
    DATA()->staged = 0;                             /* the list is built anew: what was browsed and not confirmed is gone */
    return label() && from != appfw() + MYMENU_RET;
}
u32 dsq_get(void)
{
    volatile struct data *d = DATA();
    u32 s = d->staged, k = 0;
    if (s) return s - 1u;
    if (seen_get(&k)) return k;
    u32 r = d->gerr = work(LOOK, &k);
    if (r != E_OK) return 0;
    seen_put(k);
    return k;
}
void dsq_set(u32 v) { if (v < NCHOICE) DATA()->staged = v + 1u; }
/* Sony's confirm: the option number of the row chosen */
u32 dsq_commit(u32 alias)
{
    volatile struct data *d = DATA();
    u32 r = E_ALIAS, k = 0;
    d->staged = 0;
    d->seen = 0;
    d->commits++;
    while (k < NCHOICE && ALIAS[k] != alias) k++;
    if (k < NCHOICE) r = blocked() ? E_MODE : work(CHOICE, &k);
    d->err = r;
    return r == E_OK;
}
