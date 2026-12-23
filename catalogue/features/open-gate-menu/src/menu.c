/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 *
 * The code block behind the Open Gate menu item: a new item in Movie Settings with one row per open-gate state (Off, 4K 3:2, ...).
 * Built for one body and one family (NTSC or PAL) by ogmenu.py, which writes pool.h from the body's places (bodies/) and the kit's step
 * tables; dmm.h is the kit's table of the raw write buffer's words, included as it is.
 *
 * A state is every byte the kit's proven steps of that state write:
 *   level 19  av-cam.bin through /dev/mem (a mapping without O_SYNC; each write read back through the mapping and through the kernel's own
 *             view, a pread of /dev/mem) and libmpr.so through /proc/self/mem (read back in this process's memory)
 *   level 16  coprocessor RAM words, level 5  the 13 sensor table sites and the stored drive-parameter record of the family's mode (found
 *             through the sensor control object's pointers): both as 64-byte line transfers (sen_dma_transfer) through a 4 KB buffer from
 *             dmm_alloc
 * A commit: stills or movie; the File Format the state needs; every level in a known state; every guard as in the files; for any state but
 * Off the raw write buffer's words in place (the block puts them itself where the camera allows it). Then level 19, 16, 5, each from its own
 * state to the target, only the spans that differ; each write read back; on any failure everything this commit wrote is put back (reverse
 * order).
 * Freestanding and position independent: no relocations, no data section; the images are decoded into an anonymous mapping per call.
 */
typedef unsigned long u64;
typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

typedef void *(*dlsym_t)(void *handle, const char *name);
typedef u32 *(*mode_t_)(void);
typedef u64 (*alloc_t)(u32 size, u32 *handle);
typedef u64 (*free_t)(u32 handle);
typedef u32 (*xfer_t)(u32 dir, u64 src, u64 dst, u32 size);
typedef int (*mktext_t)(void *table, const char *text, void *record_ptr);

struct span { u32 addr; u16 len; u8 area; u8 level; };
struct gspan { u32 addr; u8 len; u8 area; u16 off; };
struct dmmw { u32 addr; u8 val[4]; };
struct label { u32 at_text, at_help, text, help; char s[12]; };
/* the rear-screen step's words: stock = the 16:9 letterbox, fill = the 3:2 view */
struct scrw { u32 addr; u8 stock[4]; u8 fill[4]; };
struct sguard { u32 addr; u8 len; u8 b[16]; };
#define A_CP 0
#define A_REC 1
#define A_REC2 4                    /* MODE_ID2's stored record (a body whose kit writes the records of two modes, such as the A7R V's) */
                                    /* with NMORE: A_REC2 + j is MORE_ID[j]'s stored record (the ZV-E10 II's kit writes five) */
#define A_AV 2
#define A_LM 3
#include "pool.h"

/* A NEW item in Movie Settings (its own item number, menu id and option numbers; descriptor and rows in the data page), registered through
 * Sony's own container inserters the first time Sony builds the main menu (the block is the page's visibility function, +0x20), then
 * appended to the page's child list. */
struct hdr {
    u32 magic, version;
    u64 base;                  /* load base of appFw.so in this process (helper) */
    u64 data;                  /* address of the data page (helper) */
    u32 e_avail, e_get, e_set, e_commit, e_cond, e_vis;
    u32 pad[6];
};
/* The data page: staged, gets, commits, the last state shown; `label` the install state (0 not tried, 9 in progress, 1 registered and
 * listed; 2 libObj not found or not the code expected, 3 no text record made, 6 the page not as expected, 7 its next child slot is not
 * free, 8 the item is already registered, 10 a registration did not read back, 11 /proc/self/mem not open, 12 the child entry or count
 * did not read back); the state of each level (19, 16, 5; 0xff none); err (0 ok, see E_*); spans written by the last commit; 1 when an
 * undo did not complete; `vis` counts the calls of the page's visibility function; `inst` is 1 once the item is listed; the RecordPtrs */
struct data { u32 staged, gets, commits, last, label, dbg, lv[3], err, wrote, undo_failed, fmt, pad, vis, inst, tid, gerr, unit_prev, keyst; u64 rec[2 * NLABELS]; };
/* The first six words, as a reader of the data page sees them: staged, gets, commits, last, label, dbg.
 *   commits  low 16 bits: how many times Sony called the commit; high 16 bits: the option number it passed last
 *   last     the state the getter last read (0 Off, 1.. a gate)
 *   dbg      the last commit's report: bits 0-7 the error (E_*), 8-11 the level 5 state, 12-15 level 16, 16-19 level 19 (0xf: none of the
 *            states), 20-25 the File Format, 26-29 the target state (0xf: not a row), 30-31 the system mode - 1
 * and the getter's own error is `gerr`, the title's text id `tid`. */
__attribute__((section(".text.0hdr"), used)) static const volatile struct hdr H = { MAGIC, 1, 0, 0, 0, 0, 0, 0, 0, 0, { 0, 0, 0, 0, 0, 0 } };

#define FN(type, addr) ((type)(H.base + (addr)))
#define DATA() ((volatile struct data *)H.data)
#define NONE 0xffu
enum { E_OK, E_MODE, E_ALIAS, E_FORMAT, E_DMM, E_UNKNOWN, E_GUARD, E_SETUP, E_RECORD, E_MEM, E_WRITE, E_UNDO, E_LIBMPR };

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
static inline long sc4(long n, long a, long b, long c, long d)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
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

#ifdef NO_SYSMODE
static u32 sysmode(void) { return 3u; }          /* a body without stills (the FX6's branch): always movie */
#else
static u32 sysmode(void)
{
    u32 *m = FN(mode_t_, APPFW_SYSTEM_MODE)();
    return m ? *m : 0;
}
#endif
#ifdef FMT_WORDS
/* A body whose state needs several settings (the FX6's: codec, video format, frame rate, scan mode, S&Q off, proxy off): pool.h's FMTW_AT
 * names each setting's word in appFw.so's memory, FMTW[k] the values state k takes. Bit i: word i holds a value state k does not take. */
static u32 fmt_fails(u32 k)
{
    u32 r = 0;
    for (u32 i = 0; i < FMT_WORDS; i++) {
        u32 v = *(const volatile u32 *)(H.base + FMTW_AT[i]);
        if (v >= 32 || !(FMTW[k][i] >> v & 1)) r |= 1u << i;
    }
    return r;
}
static u32 format_now(void) { return fmt_fails(NST > 1 ? 1 : 0); }   /* the data page's `fmt`: the words the first gate does not take */
#else
static u32 format_now(void) { return *(const volatile u32 *)(H.base + APPFW_FILE_FORMAT); }
#endif

/* After the rear-screen words changed in movie mode, ask VDF for a fresh automatic layout (RELAYOUT; off on every body so far: the sensor
 * tables are read when movie mode is entered, so the picture follows at the next entry anyway). appFw's vdf_set_yuv_layout wrapper (lock,
 * layout, unlock) with an all-zero request, which is case 0, an automatic layout, as on entering movie mode. */
typedef void (*layout_t)(void *in, void *out);
__attribute__((noinline)) static void relayout(void)
{
    volatile u32 io[16];
    for (u32 k = 0; k < 16; k++) io[k] = 0;                              /* request 48 bytes, answer 16 (a loop, not an initializer: no memset call) */
    FN(layout_t, APPFW_VDF_LAYOUT)((void *)io, (void *)(io + 12));
}

/* In movie mode a choice waits while the Rec Frame Rate item the camera shows is greyed (while recording, ...): Sony's own predicate
 * (+0x70, which variant is listed) and availability (+0xa8) of its two Rec Frame Rate items, called as they are. */
#define OK_MODE 3u
typedef u32 (*u32fn)(void);
static u32 sony_inhibit(void)
{
    u32 r = 0;
    if (FN(u32fn, RFR_A_COND)() & 0xff) r |= FN(u32fn, RFR_A_AVAIL)() & 0xff;
    if (FN(u32fn, RFR_B_COND)() & 0xff) r |= FN(u32fn, RFR_B_AVAIL)() & 0xff;
    return r != 0;
}
/* A choice is taken in stills (2) and in movie (3); in movie not while Sony's own Rec Frame Rate item is greyed. The item and its rows are
 * never greyed: Sony explains a greyed row with a dialog (dlg_etc051) that knows only the menu ids of its own movie-format items. */
#define BLOCKED() ((sysmode() != 2u && sysmode() != 3u) || (sysmode() == 3u && sony_inhibit()))

struct io {
    xfer_t xfer; free_t dfree; u32 handle; u64 phys; volatile u8 *buf; long bfd; u64 bmap, blen;
    u64 rec;
#ifdef MODE_ID2
    u64 rec2;
#endif
#ifdef NMORE
    u64 recm[NMORE];
#endif
    long mfd; volatile u8 *av; u64 avmap;
    long pm; u64 lm;
    u8 *scr; u64 scrlen;
};

static void cpy(u8 *d, const volatile u8 *s, u32 n) { for (u32 i = 0; i < n; i++) d[i] = s[i]; }
static u32 same(const volatile u8 *a, const u8 *b, u32 n) { for (u32 i = 0; i < n; i++) if (a[i] != b[i]) return 0; return 1; }

/* `n` bytes of coprocessor memory at `a` into the buffer (whole lines); 0 on success. Pointers outside CP_LO..CP_HI are refused. */
__attribute__((noinline)) static u32 cp_lines(struct io *io, u64 a, u32 n, u64 *first)
{
    u64 base = a & ~63UL, end = (a + n + 63) & ~63UL;
    if (a < CP_LO || a + n > CP_HI || end - base > 4096) return 1;
    for (u32 k = 0; k < end - base; k++) io->buf[k] = 0xee;
    *first = base;
    return io->xfer(0, base, io->phys, (u32)(end - base)) != 0;
}
static u32 cp_read(struct io *io, u64 a, u32 n, u8 *dst)
{
    u64 base;
    if (cp_lines(io, a, n, &base)) return 1;
    cpy(dst, io->buf + (a - base), n);
    return 0;
}
/* THE TRANSFERS TOWARDS THE COPROCESSOR: the lines of one span as just read, with the span's bytes replaced; read back and compared. */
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
static u32 le32(const u8 *p) { return (u32)p[0] | (u32)p[1] << 8 | (u32)p[2] << 16 | (u32)p[3] << 24; }
static u32 bad_pointer(u32 v) { return (v & 3) || v < CP_LO || v >= CP_HI; }

/* The stored record of MODE_ID, as level 5 finds it (IMAGER -> control +CTRL_DRVPARAM -> object -> mode ids, records). 0 on success. */
__attribute__((noinline)) static u32 find_record(struct io *io)
{
    u8 t[256];
    if (cp_read(io, IMAGER, 4, t)) return 1;
    u32 ctrl = le32(t);
    if (bad_pointer(ctrl) || cp_read(io, (u64)ctrl + CTRL_DRVPARAM, 4, t)) return 1;
    u32 obj = le32(t);
    if (bad_pointer(obj) || cp_read(io, obj, 0x18, t)) return 1;
    u32 count = le32(t + 4), ids = le32(t + 8), base = le32(t + 0x10);
    if (count == 0 || count > 64 || bad_pointer(ids) || bad_pointer(base) || cp_read(io, ids, count * 4, t)) return 1;
    u32 index = 0xff;
    for (u32 i = 0; i < count; i++) if (le32(t + 4 * i) == MODE_ID && index == 0xff) index = i;
    if (index == 0xff) return 1;
    io->rec = (u64)base + index * REC;
#ifdef MODE_ID2
    u32 index2 = 0xff;
    for (u32 i = 0; i < count; i++) if (le32(t + 4 * i) == MODE_ID2 && index2 == 0xff) index2 = i;
    if (index2 == 0xff) return 1;
    io->rec2 = (u64)base + index2 * REC;
    if (io->rec2 + REC > CP_HI) return 1;
#endif
#ifdef NMORE
    for (u32 j = 0; j < NMORE; j++) {
        u32 ix = 0xff;
        for (u32 i = 0; i < count; i++) if (le32(t + 4 * i) == MORE_ID[j] && ix == 0xff) ix = i;
        if (ix == 0xff) return 1;
        io->recm[j] = (u64)base + ix * REC;
        if (io->recm[j] + REC > CP_HI) return 1;
    }
#endif
    return io->rec + REC > CP_HI;
}

static u32 rd_span(struct io *io, u32 area, u32 addr, u32 n, u8 *dst)
{
    if (area == A_CP) return cp_read(io, addr, n, dst);
    if (area == A_REC) return addr + n > REC || cp_read(io, io->rec + addr, n, dst);
#ifdef MODE_ID2
    if (area == A_REC2) return addr + n > REC || cp_read(io, io->rec2 + addr, n, dst);
#endif
#ifdef NMORE
    if (area >= A_REC2 && area < A_REC2 + NMORE) return addr + n > REC || cp_read(io, io->recm[area - A_REC2] + addr, n, dst);
#endif
    if (area == A_AV) { cpy(dst, io->av + (addr - AV_LO), n); return 0; }
    cpy(dst, (const volatile u8 *)(io->lm + addr), n);
    return 0;
}
/* One span written and read back (two views for av-cam.bin). 0 on success. */
__attribute__((noinline)) static u32 wr_span(struct io *io, const struct span *s, const u8 *src)
{
    if (s->area == A_CP) return cp_write(io, s->addr, s->len, src);
    if (s->area == A_REC) return cp_write(io, io->rec + s->addr, s->len, src);
#ifdef MODE_ID2
    if (s->area == A_REC2) return cp_write(io, io->rec2 + s->addr, s->len, src);
#endif
#ifdef NMORE
    if (s->area >= A_REC2 && s->area < A_REC2 + NMORE) return cp_write(io, io->recm[s->area - A_REC2] + s->addr, s->len, src);
#endif
    if (s->area == A_AV) {
        volatile u8 *at = io->av + (s->addr - AV_LO);
        for (u32 i = 0; i < s->len; i++) at[i] = src[i];
        u8 kv[64];
        for (u32 o = 0; o < s->len; o += 64) {
            u32 n = s->len - o < 64 ? s->len - o : 64;
            if (sc4(67, io->mfd, (long)kv, n, (long)(AVCAM_PHYS + s->addr + o)) != (long)n || !same(at + o, src + o, n)) return 1;
            for (u32 i = 0; i < n; i++) if (kv[i] != src[o + i]) return 1;
        }
        return 0;
    }
    if (sc4(68, io->pm, (long)src, s->len, (long)(io->lm + s->addr)) != (long)s->len) return 1;
    return !same((const volatile u8 *)(io->lm + s->addr), src, s->len);
}

static void io_close(struct io *io)
{
    if (io->avmap) sc2(215, (long)io->avmap, AV_LEN);
    if (io->mfd >= 0) sc1(57, io->mfd);
    if (io->pm >= 0) sc1(57, io->pm);
    if (io->bmap) sc2(215, (long)io->bmap, (long)io->blen);
    if (io->bfd >= 0) sc1(57, io->bfd);
    if (io->handle) io->dfree(io->handle);
    if (io->scr) sc2(215, (long)io->scr, (long)io->scrlen);
}

#include "dmm.h"                           /* the kit's table of the raw write buffer's words (dmm_sites, dmm_recs, dmm_parents, dmm_busy_keys, dmm_fit) */
#if HAVE_DMM
#define POOL (DMM_N_OBJ * DMM_OBJ)         /* the memory manager's unit objects, copied out by dmm_put() */
#else
#define POOL 0                             /* a body whose states need no raw write buffer (pool.h HAVE_DMM 0): no copy */
#endif
#define SCR_FIRST (((u64)IMGLEN * (NST + 1) + 2 * NSPAN + 0xfff) & ~0xfffUL)
#if HAVE_DMM
static u8 *pool(struct io *io) { return io->scr + SCR_FIRST; }
#endif
/* Everything a read or a commit needs; with `writes` also /proc/self/mem. Returns an E_* code (E_OK on success); io_close always. */
__attribute__((noinline)) static u32 io_open(struct io *io, u32 writes)
{
    static const char s_alloc[] = "_Z9dmm_allocjPj", s_free[] = "_Z8dmm_freej", s_xfer[] = "sen_dma_transfer", s_lm[] = LM_SYM;
    static const char s_mem[] __attribute__((aligned(8))) = "/dev/mem";
    static const char s_pm[] __attribute__((aligned(8))) = "/proc/self/mem";
    dlsym_t dl = FN(dlsym_t, APPFW_DLSYM);
    for (u32 k = 0; k < sizeof *io; k++) ((volatile u8 *)io)[k] = 0;
    io->bfd = io->mfd = io->pm = -1;
    alloc_t alloc = (alloc_t)dl(0, s_alloc);
    io->dfree = (free_t)dl(0, s_free);
    io->xfer = (xfer_t)dl(0, s_xfer);
    u64 lm = (u64)dl(0, s_lm);
    if (!alloc || !io->dfree || !io->xfer) return E_SETUP;
    if (!lm || ((lm - LM_SYMVAL) & 0xfff)) return E_LIBMPR;
    io->lm = lm - LM_SYMVAL;
    io->scrlen = SCR_FIRST + ((POOL + 0xfffUL) & ~0xfffUL);
    long sm = sc6(222, 0, (long)io->scrlen, 3, 0x22, -1, 0);                   /* mmap(0, len, READ|WRITE, PRIVATE|ANONYMOUS) */
    if (!MAPPED(sm)) return E_SETUP;
    io->scr = (u8 *)sm;
    u64 phys = io->phys = alloc(4096, &io->handle);
    if (!phys || (phys & 0x3f) || phys < BUF_PHYS_LO || phys + 4096 > BUF_PHYS_HI) return E_SETUP;
    io->bfd = sc3(56, -100, (long)s_mem, 2 | 0x101000);                         /* the buffer: /dev/mem O_RDWR | O_SYNC */
    if (io->bfd < 0) return E_MEM;
    u64 lead = phys & 0xfff;
    io->blen = (lead + 4096 + 0xfff) & ~0xfffUL;
    long m = sc6(222, 0, (long)io->blen, 3, 1, io->bfd, (long)(phys - lead));
    if (!MAPPED(m)) return E_MEM;
    io->bmap = (u64)m;
    io->buf = (volatile u8 *)(m + (long)lead);
    io->mfd = sc3(56, -100, (long)s_mem, 2 | 0x80000);                          /* av-cam.bin: /dev/mem O_RDWR | O_CLOEXEC, cached */
    if (io->mfd < 0) return E_MEM;
    m = sc6(222, 0, AV_LEN, 3, 1, io->mfd, (long)(AVCAM_PHYS + AV_LO));
    if (!MAPPED(m)) return E_MEM;
    io->avmap = (u64)m;
    io->av = (volatile u8 *)m;
    if (writes && (io->pm = sc3(56, -100, (long)s_pm, 2)) < 0) return E_MEM;
    if (find_record(io)) return E_RECORD;
    return E_OK;
}

static u8 *image(struct io *io, u32 k) { return io->scr + (u64)IMGLEN * k; }
static u8 *cur(struct io *io) { return io->scr + (u64)IMGLEN * NST; }
static u16 *written(struct io *io) { return (u16 *)(io->scr + (u64)IMGLEN * (NST + 1)); }

/* Every state's image from the stock image and the delta streams. */
__attribute__((noinline)) static void decode(struct io *io)
{
    for (u32 k = 0; k < NST; k++) {
        u8 *d = image(io, k);
        const u8 *b = k ? image(io, DBASE[k]) : IMG0;
        for (u32 i = 0; i < IMGLEN; i++) d[i] = b[i];
        for (u32 p = DOFF[k]; p < DOFF[k + 1];) {
            u32 o = (u32)DELTA[p] | (u32)DELTA[p + 1] << 8 | (u32)DELTA[p + 2] << 16 | (u32)DELTA[p + 3] << 24;
            u32 n = (u32)DELTA[p + 4] | (u32)DELTA[p + 5] << 8;
            for (u32 i = 0; i < n; i++) d[o + i] = DELTA[p + 6 + i];
            p += 6 + n;
        }
    }
}

/* A byte the camera sets itself (on the A7 IV the scaler unit-count byte) may hold its alternative value in the states that leave it alone. */
static u32 free_ok(u32 k, u32 off, u8 live)
{
    for (u32 i = 0; i < NFREE; i++)
        if (FREEOFF[i] == off && live == FREEALT[i] && (FREEMASK[i] >> k & 1)) return 1;
    return 0;
}

/* What memory holds now into cur, and the state of each level (NONE when no state's bytes). 0 on success. */
__attribute__((noinline)) static u32 read_now(struct io *io, u32 lv[3])
{
    u8 *c = cur(io);
    u32 off = 0;
    for (u32 i = 0; i < NSPAN; i++) {
        if (rd_span(io, SPANS[i].area, SPANS[i].addr, SPANS[i].len, c + off)) return 1;
        off += SPANS[i].len;
    }
    for (u32 l = 0; l < 3; l++) {
        lv[l] = NONE;
        for (u32 k = 0; k < NST && lv[l] == NONE; k++) {
            const u8 *img = image(io, k);
            u32 ok = 1;
            off = 0;
            for (u32 i = 0; i < NSPAN && ok; i++) {
                if (SPANS[i].level == l)
                    for (u32 j = 0; j < SPANS[i].len; j++) if (c[off + j] != img[off + j] && !free_ok(k, off + j, c[off + j])) { ok = 0; break; }
                off += SPANS[i].len;
            }
            if (ok) lv[l] = k;
        }
    }
    return 0;
}

static u32 guards_ok(struct io *io)
{
    u8 t[256];
    for (u32 i = 0; i < NGSPAN; i++) {
        const struct gspan *g = &GSPANS[i];
        if (rd_span(io, g->area, g->addr, g->len, t)) return 0;
        for (u32 j = 0; j < g->len; j++) if (t[j] != GBYTES[g->off + j]) return 0;
    }
    return 1;
}

#if HAVE_DMM
static u32 dmm_ok(struct io *io)
{
    u8 t[4];
    for (u32 i = 0; i < NDMMW; i++)                                    /* the A7 IV's four words, the ZV-E1's one */
        if (cp_read(io, DMM[i].addr, 4, t) || !same(t, DMM[i].val, 4)) return 0;
    return 1;
}

/* THE RAW WRITE BUFFER'S FOUR WORDS, PUT BY THE BLOCK ITSELF when a state needs them and they are not in place. The step that puts them
 * (the kit's, the loader's module) is refused once movie mode has been entered; after a switch-on or a cold boot with the dial on MOVIE
 * the item would then refuse every state until the next switch-on on stills. Read on an A7 IV (2026-12-13): on STILLS after such a
 * switch-on the step is accepted. The camera gives the movie units back when it leaves movie mode, and the memory manager merges a
 * divided block once all its units are free.
 * dmm_put() is that step, as the kit's library does it (precheck and three passes), with the kit's own table (dmm.h):
 *   - the manager's two pointers as the kit requires; its pool of unit objects copied out; no object of a listed key may belong to a
 *     division still in force (its parent's "divided" flag), anything unexpected counting as in force;
 *   - the four records the words lie in as in the file in every byte but the word; the parent's four records as in the file, and two
 *     units of the new size must fit;
 *   - every word its file value or already the new one; then one word at a time, written and read back; on a failure every word written
 *     is put back.
 * Used by a commit of a state (in place of the refusal E_DMM, which stays when dmm_put refuses, as in movie mode it does) and by the
 * getter's putting right of the half state on stills ("the words, then the state again"). Data page +0x3fc `dmmput`:
 * how many times the words were put << 8 | the last answer (0 put, 1 the pointers, 2 a unit in force, 3 a record, 4 the parent or the
 * fit, 5 a word that is neither value, 6 a write failed and all was put back, 7 the putting back failed too). */
#define DMM_NSITE (sizeof dmm_sites / sizeof dmm_sites[0])
__attribute__((noinline)) static u32 dmm_put(struct io *io)
{
    volatile u32 *w = (volatile u32 *)(H.data + 0x3fc);
    u8 t[32], st[DMM_NSITE], *pl = pool(io);
    u32 ws, units, r = 0;
#define DMM_SAY(code) do { *w = (*w & ~0xffu) | (u32)(code); return (u32)(code); } while (0)
    if (cp_read(io, DMM_GLOBALS + DMM_G_WORKSPACE, 4, t)) DMM_SAY(1);
    ws = le32(t);
    if (cp_read(io, DMM_GLOBALS + DMM_G_UNITS, 4, t)) DMM_SAY(1);
    units = le32(t);
    if (bad_pointer(ws) || units != ws + DMM_WS_UNITS_AT || (u64)units + POOL > CP_HI) DMM_SAY(1);
    for (u32 at = 0; at < POOL;) {                                             /* the unit objects copied out, whole lines at a time */
        u64 a = (u64)units + at, base;
        u32 n = POOL - at, lead = (u32)(a & 63);
        if (lead + n > 4096) n = 4096 - lead;
        if (cp_lines(io, a, n, &base)) DMM_SAY(1);
        cpy(pl + at, io->buf + (a - base), n);
        at += n;
    }
    for (u32 i = 0; i < DMM_N_OBJ; i++) {                                      /* +2 flags (bit 0: divided), +0x14 size, +0x20 parent object, +0x24 key */
        const u8 *o = pl + i * DMM_OBJ;
        u32 key = le32(o + 0x24), size = le32(o + 0x14), parent = le32(o + 0x20), listed = 0, live = 1;
        for (u32 k = 0; k < sizeof dmm_busy_keys / sizeof dmm_busy_keys[0]; k++) if (key == dmm_busy_keys[k]) listed = 1;
        if (!listed || !(key || size)) continue;
        if (parent >= units && parent < units + POOL && (parent - units) % DMM_OBJ == 0) live = pl[(parent - units) + 2] & 1;
        if (live) DMM_SAY(2);                                                  /* a block is divided from the present records */
    }
    for (u32 k = 0; k < sizeof dmm_recs / sizeof dmm_recs[0]; k++) {
        if (cp_read(io, dmm_recs[k].address, 20, t)) DMM_SAY(3);
        for (u32 j = 0; j < 20; j++)
            if ((j < dmm_recs[k].site_off || j >= dmm_recs[k].site_off + 4) && t[j] != dmm_recs[k].file[j]) DMM_SAY(3);
    }
    for (u32 k = 0; k < sizeof dmm_parents / sizeof dmm_parents[0]; k++) {
        if (cp_read(io, dmm_parents[k].address, 20, t) || !same(t, dmm_parents[k].file, 20)) DMM_SAY(4);
        if ((u64)dmm_fit[1] * dmm_fit[0] > le32(t + 12)) DMM_SAY(4);
    }
    for (u32 k = 0; k < DMM_NSITE; k++) {                                      /* pass 1: nothing is written unless every word is known */
        if (cp_read(io, dmm_sites[k].address, 4, t)) DMM_SAY(5);
        st[k] = same(t, dmm_sites[k].changed, 4) ? 2 : same(t, dmm_sites[k].stock, 4) ? 1 : 0;
        if (!st[k]) DMM_SAY(5);
    }
    for (u32 k = 0; k < DMM_NSITE && !r; k++)                                  /* pass 2: one word at a time, written and read back */
        if (st[k] == 1) { st[k] = 3; if (cp_write(io, dmm_sites[k].address, 4, dmm_sites[k].changed)) r = 6; }
    for (u32 k = 0; k < DMM_NSITE && !r; k++)                                  /* pass 3 */
        if (cp_read(io, dmm_sites[k].address, 4, t) || !same(t, dmm_sites[k].changed, 4)) r = 6;
    if (r) {
        for (u32 k = DMM_NSITE; k-- > 0;) if (st[k] == 3 && cp_write(io, dmm_sites[k].address, 4, dmm_sites[k].stock)) r = 7;
        DMM_SAY(r);
    }
#undef DMM_SAY
    *w = (*w & ~0xffu) + 0x100u;
    return 0;
}
#else
static u32 dmm_ok(struct io *io) { (void)io; return 1; }       /* no raw write buffer: never missing, never put */
static u32 dmm_put(struct io *io) { (void)io; return 0; }
#endif

/* A free byte holds what the camera holds in the states that leave it alone; when a state that writes it is left, it goes back to what the
 * camera held before this block wrote it (data page `unit_prev`, 0 if the block never saw it). The images of the states are the block's
 * scratch copies. */
static void unit_adjust(struct io *io, const u32 lv[3], volatile struct data *d)
{
    const u8 *c = cur(io);
    for (u32 i = 0; i < NFREE; i++) {
        u32 off = FREEOFF[i], from = lv[1];
        u8 live = c[off];
        u32 in_alt = from < NST && (FREEMASK[i] >> from & 1);
        if (in_alt) {
            d->unit_prev = live;
            image(io, from)[off] = live;
        }
        for (u32 s = 0; s < NST; s++)
            if (FREEMASK[i] >> s & 1) image(io, s)[off] = in_alt ? live : (u8)d->unit_prev;
    }
}

#if RANKED
/* A body whose kit writes its steps in an order of its own (the FX6's: memory, sensor, encoder, output size, with the picture stopped by
 * the USB session; the block writes while it runs): SPANS are in that order (pool.h), each span from its own level's state. Toward a gate
 * every span in the table's order, toward Off in the reverse order (the kit's put back); on a failure every span written is put back,
 * last first. */
static u32 span_off(u32 i) { u32 off = 0; for (u32 j = 0; j < i; j++) off += SPANS[j].len; return off; }
__attribute__((noinline)) static u32 switch_to(struct io *io, const u32 from[3], u32 t, volatile struct data *d)
{
    u16 *w = written(io);
    u32 nw = 0, fail = 0;
    const u8 *to = image(io, t);
    for (u32 q = 0; q < NSPAN && !fail; q++) {
        u32 i = t ? q : NSPAN - 1 - q, off = span_off(i);
        const struct span *s = &SPANS[i];
        if (from[s->level] == t) continue;
        const u8 *fr = image(io, from[s->level]);
        u32 diff = 0;
        for (u32 j = 0; j < s->len; j++) if (fr[off + j] != to[off + j]) { diff = 1; break; }
        if (diff) {
            w[nw++] = (u16)i;
            if (wr_span(io, s, to + off)) fail = 1;
        }
    }
    d->wrote = nw;
    if (!fail) return E_OK;
    for (u32 k = nw; k-- > 0;) {
        u32 i = w[k];
        if (wr_span(io, &SPANS[i], image(io, from[SPANS[i].level]) + span_off(i))) d->undo_failed = 1;
    }
    return d->undo_failed ? E_UNDO : E_WRITE;
}
#else
/* Level by level (19, 16, 5) from state from[l] to state t; on a failure every span written is put back, last first. */
__attribute__((noinline)) static u32 switch_to(struct io *io, const u32 from[3], u32 t, volatile struct data *d)
{
    u16 *w = written(io);
    u32 nw = 0, fail = 0;
    const u8 *to = image(io, t);
    for (u32 l = 0; l < 3 && !fail; l++) {
        if (from[l] == t) continue;
        const u8 *fr = image(io, from[l]);
        u32 off = 0;
        for (u32 i = 0; i < NSPAN && !fail; i++) {
            const struct span *s = &SPANS[i];
            if (s->level == l) {
                u32 diff = 0;
                for (u32 j = 0; j < s->len; j++) if (fr[off + j] != to[off + j]) { diff = 1; break; }
                if (diff) {
                    w[nw++] = (u16)i;
                    if (wr_span(io, s, to + off)) fail = 1;
                }
            }
            off += s->len;
        }
    }
    d->wrote = nw;
    if (!fail) return E_OK;
    for (u32 k = nw; k-- > 0;) {
        u32 i = w[k], off = 0;
        for (u32 j = 0; j < i; j++) off += SPANS[j].len;
        if (wr_span(io, &SPANS[i], image(io, from[SPANS[i].level]) + off)) d->undo_failed = 1;
    }
    return d->undo_failed ? E_UNDO : E_WRITE;
}
#endif

/* The rear screen with the state: 3:2 fill with a gate, the stock 16:9 letterbox at Off; only when the screen words hold exactly the
 * other one of those two (a C3 / De-Squeeze state is left alone). Returns 0 left alone, 1 written, 2 already right, 3 a guard not as in the
 * file (nothing written), 4 a write failed (the words written put back). */
__attribute__((noinline)) static u32 screen_to(struct io *io, u32 fill)
{
    u8 t[16];
    u32 st = 1, fl = 1;
    for (u32 i = 0; i < NSCR; i++) {
        if (cp_read(io, SCR[i].addr, 4, t)) return 4;
        if (!same(t, SCR[i].stock, 4)) st = 0;
        if (!same(t, SCR[i].fill, 4)) fl = 0;
    }
    if (fill ? fl : st) return 2;
    if (!(fill ? st : fl)) return 0;
    for (u32 i = 0; i < NSGUARD; i++)
        if (cp_read(io, SGUARD[i].addr, SGUARD[i].len, t) || !same(t, SGUARD[i].b, SGUARD[i].len)) return 3;
    for (u32 i = 0; i < NSCR; i++)
        if (cp_write(io, SCR[i].addr, 4, fill ? SCR[i].fill : SCR[i].stock)) {
            for (u32 k = 0; k <= i; k++) cp_write(io, SCR[k].addr, 4, fill ? SCR[k].stock : SCR[k].fill);
            return 4;
        }
    return 1;
}

static void label(void) {}                       /* the labels are made once, in install() */

/* ---- the new item. ---------------------------------------------------------------------------------------------------------------------
 * Sony builds its menu from eight containers (std::map / multimap) that its start-up code fills by calling one inserter per container with
 * (container, begin, end) over a static array. install() calls the same inserters on the live containers with arrays of its own, for the
 * item D_A / menu id M_A / options OPT0.. . The descriptor and rows are in the data page (descriptor and rows are plain memory; nothing
 * indexes leaves by address). Last, the item is appended to Movie Settings (PAGE_VA): the child entry, then the count, both through
 * /proc/self/mem (the page record is in the read-only part of the data segment).
 * On the FX3's branch (HAVE_TAKEOVER) Sony finds a leaf and an option by number in two plain arrays, full to their last number: the item
 * takes over a leaf the body never shows (D_A, with its rows OPT0..), whose entries install() points at the descriptor and rows here, after
 * checking that they still point at the hidden leaf's own records; the leaf's page in the read-only number -> page table becomes Movie
 * Settings' children's (through /proc/self/mem, with the child entry, the count last). A failure on the way puts every entry back. */
typedef void (*ins_t)(u64 container, const void *begin, const void *end);
struct wide { int k; u32 pad; u64 v; };                 /* a 16-byte entry: leaf index, option index */
struct narrow { int k; int v; };                        /* an 8-byte entry */
__attribute__((visibility("hidden"))) u32 og_avail(void);
__attribute__((visibility("hidden"))) u32 og_cond(void);
__attribute__((visibility("hidden"))) u32 og_get(void);
__attribute__((visibility("hidden"))) void og_set(u32 raw);
__attribute__((visibility("hidden"))) u32 og_commit(u32 alias);

#if !HAVE_TAKEOVER
/* The node of `key` in the std::map / multimap at `container` (root at +0x10, left +0x10, right +0x18, key +0x20), 0 when there is none. */
static u64 tfind(u64 container, int key)
{
    u64 n = *(const volatile u64 *)(container + 0x10);
    for (u32 guard = 0; n && guard < 100000; guard++) {
        int k = *(const volatile int *)(n + 0x20);
        if (k == key) return n;
        n = *(const volatile u64 *)(n + (key < k ? 0x10 : 0x18));
    }
    return 0;
}
static u32 nval(u64 container, int key, int want)       /* a narrow entry reads back */
{
    u64 n = tfind(container, key);
    return n && *(const volatile int *)(n + 0x24) == want;
}
static u32 wval(u64 container, int key, u64 want)       /* a wide entry reads back */
{
    u64 n = tfind(container, key);
    return n && *(const volatile u64 *)(n + 0x28) == want;
}
#endif
static void put32(u8 *p, u32 v) { *(volatile u32 *)p = v; }
static void put64(u8 *p, u64 v) { *(volatile u64 *)p = v; }

/* The item in the camera's custom-key lists (as the De-Squeeze menu does for De-Squeeze Display): a key assigned to it opens Sony's compact
 * selector with the item's rows. Three things, none of them Sony code:
 *   - the event -> menu id multimap (C_EV): the press and release events EV_ON / EV_OFF (a hidden leaf's, on no menu of the body and
 *     assignable nowhere) map to M_A instead of to its menu id EV_OLD; the descriptor's +0x18 / +0x1c hold the same events (TPL_DESC);
 *   - the custom-key table CK_BASE: one slot of CK_ITEM bytes = a data index (D_A) and, from CK_COL19 on, the 14 key-type bytes of the body's
 *     column (the bytes of a known slot CK_REF_SLOT of Display Option, which Sony offers on stills and movie keys);
 *   - where the slot is (the group is the heading the camera shows):
 *       route A: the group "Image Quality/Rec" (id 0, text CK_G0_NAME, tab 0), when all of its CK_G0_SLOTS slots are used: its first DEAD
 *         slot (the body's column and every other byte zero) is taken over. The count stays. The column bytes go last: with them zero the
 *         slot is not offered, so the key entry appears only when it is whole;
 *       route B, the fallback: the next free slot of "Display Option" (group id CK_HDR_ID), the group's count + 1 written last.
 * Everything is checked first: the table's tab count, the known slot of Display Option with its known bytes, both event nodes present with
 * their known value, the chosen group's header and slot. A failing check writes nothing. The key state is returned: 1 done in Image Quality/Rec; 5 done
 * in Display Option (route A did not fit); 2 the table not as expected; 3 the event nodes not as expected; 4 a write failed or did not read back. */
#if HAVE_CKEY
__attribute__((noinline)) static u32 ckey_install(long fd)
{
    static const u8 gamma_col[14] = CK_REF_COLUMNS;
    const u64 cnt = H.base + CK_COUNT, gamma = cnt + 4 + CK_REF_SLOT * CK_ITEM, g0 = H.base + CK_G0;
    if (*(const volatile u32 *)(H.base + CK_BASE) != CK_TABS) return 2;
    if (*(const volatile u32 *)gamma != CK_REF_INDEX || !same((const volatile u8 *)(gamma + CK_COL19), gamma_col, 14)) return 2;
    u64 slot = 0;                                                       /* route A: the first dead slot of Image Quality/Rec */
    if (*(const volatile u32 *)g0 == 0 && *(const volatile u32 *)(g0 + 4) == CK_G0_NAME && *(const volatile u32 *)(g0 + 8) == CK_G0_SLOTS) {
        u32 here = 0;
        for (u32 i = 0; i < CK_G0_SLOTS; i++)
            if (*(const volatile u32 *)(g0 + 12 + (u64)i * CK_ITEM) == D_A) here = 1;
        for (u32 i = 0; i < CK_G0_SLOTS && !slot && !here; i++) {
            const u64 s = g0 + 12 + (u64)i * CK_ITEM;
            u32 dead = 1;
            for (u32 o = 4; o < CK_ITEM; o += 4)
                if (*(const volatile u32 *)(s + o)) { dead = 0; break; }
            if (dead) slot = s;
        }
    }
    u32 route = slot ? 1 : 5, c = 0;
    if (!slot) {                                                        /* route B: the next free slot of Display Option */
        if (*(const volatile u32 *)(H.base + CK_HDR) != CK_HDR_ID) return 2;
        c = *(const volatile u32 *)cnt;
        if (c < CK_COUNT_MIN || c > CK_COUNT_MAX) return 2;
        slot = cnt + 4 + (u64)c * CK_ITEM;
        for (u32 i = 0; i < CK_ITEM; i += 4)
            if (*(const volatile u32 *)(slot + i)) return 2;
    }
    const u64 n1 = tfind(H.base + C_EV, EV_ON), n2 = tfind(H.base + C_EV, EV_OFF);
    if (!n1 || !n2 || n1 == n2 || *(const volatile int *)(n1 + 0x24) != EV_OLD || *(const volatile int *)(n2 + 0x24) != EV_OLD) return 3;
    u32 idx = D_A, c1 = c + 1;
    *(volatile int *)(n1 + 0x24) = M_A;
    *(volatile int *)(n2 + 0x24) = M_A;
    if (*(const volatile int *)(n1 + 0x24) != M_A || *(const volatile int *)(n2 + 0x24) != M_A) return 4;
    u32 good = sc4(68, fd, (long)&idx, 4, (long)slot) == 4 && *(const volatile u32 *)slot == idx;
    if (good) good = sc4(68, fd, (long)gamma_col, 14, (long)(slot + CK_COL19)) == 14 && same((const volatile u8 *)(slot + CK_COL19), gamma_col, 14);
    if (good && route == 5) good = sc4(68, fd, (long)&c1, 4, (long)cnt) == 4 && *(const volatile u32 *)cnt == c1;      /* the count last: listed only now */
    return good ? route : 4;
}
#endif

#if HAVE_TAKEOVER
/* The two arrays' entries of the hidden leaf: the leaf's and each row's (written in place: the arrays are in the writable data). */
static volatile u64 *tk_leaf(void) { return (volatile u64 *)(H.base + LEAF_ARR + 8UL * D_A); }
static volatile u64 *tk_opt(u32 k) { return (volatile u64 *)(H.base + OPT_ARR + 8UL * (OPT0 + k)); }
static void tk_putback(void)
{
    for (u32 k = 0; k < NST; k++) *tk_opt(k) = H.base + HOST_ROW_VA[k];
    *tk_leaf() = H.base + HOST_LEAF_VA;
}
#endif

#ifdef MKTEXT_SYM
/* The FX6's branch has no libObj.so: the resource manager is libuxengine.so's (its getInstance, the static pointer at LIBOBJ_IMPL) and the
 * text maker liblibra.so's own export (MKTEXT_SYM, the same code as the A7 IV's maker), each found by dlsym and checked word for word.
 * The descriptor's help is at +0x04 there (DESC_HELP_AT). */
__attribute__((noinline)) static u32 label5(u8 *desc, u8 *rows)
{
    static const char s_inst[] = "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv", s_mk[] = MKTEXT_SYM;
    volatile struct data *d = DATA();
    u64 a = (u64)FN(dlsym_t, APPFW_DLSYM)(0, s_inst), mk = (u64)FN(dlsym_t, APPFW_DLSYM)(0, s_mk);
    u64 lb = a - LIBOBJ_INST;
    if (!a || (lb & 0xfff) || !mk || ((mk - MKTEXT_VAL) & 0xfff)) return 2;
    for (u32 k = 0; k < 7; k++)
        if (((const volatile u32 *)(lb + LIBOBJ_INST))[k] != G_INST[k]) return 2;
    for (u32 k = 0; k < 8; k++)
        if (((const volatile u32 *)mk)[k] != G_MKTEXT[k]) return 2;
    u64 impl = *(const volatile u64 *)(lb + LIBOBJ_IMPL);
    u64 table = impl ? *(const volatile u64 *)(impl + 0x20) : 0;
    if (!table) return 3;
    for (u32 k = 0; k < NLABELS; k++) {
        int id = ((mktext_t)mk)((void *)table, LABELS[k].s, (void *)&d->rec[2 * k]);
        if (id == -1 || ((u32)id >> 24) != 1) return 3;
        if (!k) { d->tid = (u32)id; put32(desc + 0x00, (u32)id); put32(desc + DESC_HELP_AT, (u32)id); }
        else { put32(rows + ROW_BYTES * k + ROW_TEXT_AT, (u32)id); put32(rows + ROW_BYTES * k + ROW_HELP_AT, (u32)id); }
    }
    return 1;
}
#else
/* One runtime text record per label (libObj's own maker): the title into the descriptor (title and help), each row's into its text and help. */
__attribute__((noinline)) static u32 label5(u8 *desc, u8 *rows)
{
    static const char s_inst[] = "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv";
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
    for (u32 k = 0; k < NLABELS; k++) {
        int id = ((mktext_t)(lb + LIBOBJ_MKTEXT))((void *)table, LABELS[k].s, (void *)&d->rec[2 * k]);
        if (id == -1 || ((u32)id >> 24) != 1) return 3;
        if (!k) { d->tid = (u32)id; put32(desc + 0x00, (u32)id); put32(desc + 0x0c, (u32)id); }
        else { put32(rows + ROW_BYTES * k + ROW_TEXT_AT, (u32)id); put32(rows + ROW_BYTES * k + ROW_HELP_AT, (u32)id); }
    }
    return 1;
}
#endif

#if HAVE_SUBPAGE
/* ---- the FX6's branch (layout "fx6"). Sony's start-up fills the same kind of containers with the same inserters (leaf, option, option ->
 * leaf, leaf -> group; a menu id is its data index), so the item goes in as on the ZV-E10 II's branch. The differences:
 *   - the item's page is a sub-page record of 24 bytes {u32 id, u32 title, u32 count, u32 0, u64 children} whose children are 24-byte
 *     entries {u64 leaf id, u64 leaf, u64 0} in the read-only data. Its list is full (the next sub-page's follows), so the block copies it
 *     into the data page with the item's entry last (KIDS_OFF) and points the record at the copy, then raises the count, both through
 *     /proc/self/mem (Sony's page walker reads the count and the list again at each child);
 *   - Sony keeps a cache of each leaf's flags and value (LC: 0x18 bytes per leaf number) and of each option's (RC), filled once at start-up
 *     from the containers (and a leaf's flags again for the leaves something has read): the block fills the item's entries as that fill
 *     would (they must be all zero first), and keeps the value current;
 *   - the hook is the Back leaf of the sub-page (its predicate +0x68, "always", becomes og_page_vis): Sony calls it when the sub-page is
 *     listed, before the item's place in the list is reached. */
static volatile u8 *lcache(u32 id) { return (volatile u8 *)(*(const volatile u64 *)(H.base + LC_GOT) + 0x18UL * id); }
static volatile u8 *rcache(u32 id) { return (volatile u8 *)(*(const volatile u64 *)(H.base + RC_GOT) + 0x18UL * id); }
static u32 zero24(volatile u8 *p) { for (u32 i = 0; i < 0x18; i++) if (p[i]) return 0; return 1; }
static void cache_value(u32 v) { if (DATA()->inst) *(volatile u32 *)(lcache(D_A) + 8) = v; }
__attribute__((visibility("hidden"))) u32 og_val(void);

__attribute__((noinline)) static u32 install(void)
{
    static const char s_pm[] __attribute__((aligned(8))) = "/proc/self/mem";
    u8 *desc = (u8 *)(H.data + DESC_OFF), *rows = (u8 *)(H.data + ROWS_OFF), *kids = (u8 *)(H.data + KIDS_OFF);
    const u64 pg = H.base + PAGE_VA, kids0 = H.base + KIDS0_VA;
    if (*(const volatile u32 *)(pg + PAGE_COUNT_OFF) != PAGE_COUNT0 || *(const volatile u64 *)(pg + PAGE_KIDS_AT) != kids0) return 6;
    if (*(const volatile u64 *)(H.base + LC_GOT) != H.base + LC_VA || *(const volatile u64 *)(H.base + RC_GOT) != H.base + RC_VA) return 6;
    if (*(const volatile u64 *)(kids0 + 24 * (PAGE_COUNT0 - 1)) != LAST_KID) return 6;
    if (tfind(H.base + C_LEAF, D_A) || tfind(H.base + C_OPT, OPT0) || !zero24(lcache(D_A))) return 8;
    for (u32 k = 0; k < NST; k++)
        if ((k && tfind(H.base + C_OPT, (int)(OPT0 + k))) || !zero24(rcache(OPT0 + k))) return 8;
    for (u32 i = 0; i < DESCLEN; i++) desc[i] = TPL_DESC[i];
    for (u32 i = 0; i < NST * ROW_BYTES; i++) rows[i] = TPL_ROWS[i];
    for (u32 k = 0; k < NST; k++) {                     /* rows: listed (og_cond), never greyed (og_avail) */
        put64(rows + ROW_BYTES * k + ROW_COND_AT, (u64)&og_cond);
        put64(rows + ROW_BYTES * k + ROW_INHIBIT_AT, (u64)&og_avail);
    }
    u32 r = label5(desc, rows);
    if (r != 1) return r;
    /* the leaf: its rows, predicate, value, set (the confirmed row's value: the state written), the two value reads, availability */
    put64(desc + LEAF_ROWS_AT, (u64)rows);
    put64(desc + 0x68, (u64)&og_cond);
    put64(desc + 0x70, (u64)&og_get);
    put64(desc + 0x78, (u64)&og_set);
    put64(desc + 0x80, (u64)&og_val);
    put64(desc + 0x88, (u64)&og_val);
    put64(desc + 0xc8, (u64)&og_avail);
    struct wide w_leaf[1] = { { D_A, 0, (u64)desc } }, w_opt[NST];
    struct narrow n_om[NST], n_dg[1] = { { D_A, GROUP_A } };
    for (u32 k = 0; k < NST; k++) {
        w_opt[k] = (struct wide){ (int)(OPT0 + k), 0, (u64)(rows + ROW_BYTES * k) };
        n_om[k] = (struct narrow){ (int)(OPT0 + k), M_A };
    }
    FN(ins_t, I_LEAF)(H.base + C_LEAF, w_leaf, w_leaf + 1);
    FN(ins_t, I_OPT)(H.base + C_OPT, w_opt, w_opt + NST);
    FN(ins_t, I_OM)(H.base + C_OM, n_om, n_om + NST);
    FN(ins_t, I_DG)(H.base + C_DG, n_dg, n_dg + 1);
    u32 ok = wval(H.base + C_LEAF, D_A, (u64)desc) && nval(H.base + C_DG, D_A, GROUP_A);
    for (u32 k = 0; k < NST && ok; k++)
        ok = wval(H.base + C_OPT, (int)(OPT0 + k), (u64)(rows + ROW_BYTES * k)) && nval(H.base + C_OM, (int)(OPT0 + k), M_A);
    if (!ok) return 10;
    /* the caches, as Sony's start-up fill and its per-leaf refresh write them: leaf +0 settable with an availability function, +1 none
     * for a leaf without a setter, +2 the predicate, +3 the availability (0: selectable), +4 a getter, +8 the value, +0xc listed, +0x10
     * the first row's cache entry; each row +0 settable with a row availability, +1 a row availability, +2 the row's predicate */
    volatile u8 *lc = lcache(D_A);
    lc[0] = 1; lc[2] = 1; lc[4] = 1; lc[0xc] = 1;
    *(volatile u32 *)(lc + 8) = og_val();
    *(volatile u64 *)(lc + 0x10) = (u64)rcache(OPT0);
    for (u32 k = 0; k < NST; k++) { volatile u8 *rc = rcache(OPT0 + k); rc[0] = 1; rc[1] = 1; rc[2] = 1; }
    for (u32 i = 0; i < 24 * PAGE_COUNT0; i++) kids[i] = ((const volatile u8 *)kids0)[i];
    put64(kids + 24 * PAGE_COUNT0, D_A);
    put64(kids + 24 * PAGE_COUNT0 + 8, (u64)desc);
    put64(kids + 24 * PAGE_COUNT0 + 16, 0);
    long fd = sc3(56, -100, (long)s_pm, 2);
    if (fd < 0) return 11;
    u64 kp = (u64)kids, at = pg + PAGE_KIDS_AT;
    u32 cnt = PAGE_COUNT0 + 1;
    u32 good = sc4(68, fd, (long)&kp, 8, (long)at) == 8 && *(const volatile u64 *)at == kp;      /* the copy first: the same children */
    if (good) good = sc4(68, fd, (long)&cnt, 4, (long)(pg + PAGE_COUNT_OFF)) == 4 && *(const volatile u32 *)(pg + PAGE_COUNT_OFF) == cnt;
    if (!good && *(const volatile u64 *)at != kids0) sc4(68, fd, (long)&kids0, 8, (long)at);   /* not listed: the record as it was */
    sc1(57, fd);
    if (good) DATA()->inst = 1;
    return good ? 1 : 12;
}
#else
__attribute__((noinline)) static u32 install(void)
{
    static const char s_pm[] __attribute__((aligned(8))) = "/proc/self/mem";
    u8 *desc = (u8 *)(H.data + DESC_OFF), *rows = (u8 *)(H.data + ROWS_OFF);
    const u64 pg = H.base + PAGE_VA;
    if (*(const volatile u32 *)(pg + PAGE_COUNT_OFF) != PAGE_COUNT0) return 6;
    if (*(const volatile u64 *)(pg + PAGE_KIDS_AT + 16 * PAGE_COUNT0) || *(const volatile u64 *)(pg + PAGE_KIDS_AT + 8 + 16 * PAGE_COUNT0)) return 7;
#if HAVE_TAKEOVER                                        /* the hidden leaf's entries and page as in the file: taken over by nothing yet */
    if (*tk_leaf() != H.base + HOST_LEAF_VA || *(const volatile u32 *)(H.base + GROUP_AT) != GROUP_OLD) return 8;
    for (u32 k = 0; k < NST; k++)
        if (*tk_opt(k) != H.base + HOST_ROW_VA[k]) return 8;
#elif HAVE_DMMAP
    if (tfind(H.base + C_LEAF, D_A) || tfind(H.base + C_MD, M_A) || tfind(H.base + C_OPT, OPT0)) return 8;
#else                                                    /* a menu id is its data index (the ZV-E10 II's branch): no {M, D} map */
    if (tfind(H.base + C_LEAF, D_A) || tfind(H.base + C_OPT, OPT0)) return 8;
#endif
    for (u32 i = 0; i < DESCLEN; i++) desc[i] = TPL_DESC[i];
    for (u32 i = 0; i < NST * ROW_BYTES; i++) rows[i] = TPL_ROWS[i];
#if ROW_FNS
    for (u32 k = 0; k < NST; k++) {                     /* rows whose functions are pointers: listed (og_cond), never greyed (og_avail) */
        put64(rows + ROW_BYTES * k + ROW_COND_AT, (u64)&og_cond);
        put64(rows + ROW_BYTES * k + ROW_INHIBIT_AT, (u64)&og_avail);
    }
#endif
    u32 r = label5(desc, rows);
    if (r != 1) return r;
    /* the rows pointer and the functions: +0x58, +0x70.. on most branches, 0x10 earlier on the A6700's (pool.h) */
    put64(desc + LEAF_ROWS_AT, (u64)rows);
    put64(desc + LEAF_FN_AT, (u64)&og_cond);
    put64(desc + LEAF_FN_AT + 0x08, (u64)&og_get);
    put64(desc + LEAF_FN_AT + 0x10, (u64)&og_set);
    put64(desc + LEAF_FN_AT + 0x18, (u64)&og_commit);
    put64(desc + LEAF_FN_AT + 0x38, (u64)&og_avail);
#if HAVE_TAKEOVER                                        /* the rows first, the leaf last: the item is the hidden leaf's number */
    for (u32 k = 0; k < NST; k++) *tk_opt(k) = (u64)(rows + ROW_BYTES * k);
    *tk_leaf() = (u64)desc;
    u32 ok = *tk_leaf() == (u64)desc;
    for (u32 k = 0; k < NST && ok; k++) ok = *tk_opt(k) == (u64)(rows + ROW_BYTES * k);
    if (!ok) tk_putback();
#else
    struct wide w_leaf[1] = { { D_A, 0, (u64)desc } }, w_opt[NST];
    /* Two texts of the same steps, so that each compiles as it did when it was emulated (the A7 IV's ran on the owner's camera): rows with
     * an alias word fill the option / alias maps too; rows without one (the ZV-E1's) have neither map. */
#if HAVE_ALIAS
    struct narrow n_om[NST], n_oa[NST], n_al[NST + 1], n_dm[1] = { { D_A, M_A } }, n_md[1] = { { M_A, D_A } }, n_dg[1] = { { D_A, GROUP_A } };
    for (u32 k = 0; k < NST; k++) {
        w_opt[k] = (struct wide){ (int)(OPT0 + k), 0, (u64)(rows + ROW_BYTES * k) };
        n_om[k] = (struct narrow){ (int)(OPT0 + k), M_A };
        n_oa[k] = (struct narrow){ (int)(OPT0 + k), (int)(OPT0 + k) };
        n_al[k] = (struct narrow){ (int)(OPT0 + k), (int)(OPT0 + k) };
    }
    n_al[NST] = (struct narrow){ SEP_ALIAS, SEP_OPTION };
    FN(ins_t, I_LEAF)(H.base + C_LEAF, w_leaf, w_leaf + 1);
    FN(ins_t, I_OPT)(H.base + C_OPT, w_opt, w_opt + NST);
    FN(ins_t, I_OM)(H.base + C_OM, n_om, n_om + NST);
    FN(ins_t, I_OA)(H.base + C_OA, n_oa, n_oa + NST);
    FN(ins_t, I_AL)(H.base + C_AL, n_al, n_al + NST + 1);
    FN(ins_t, I_DM)(H.base + C_DM, n_dm, n_dm + 1);
    FN(ins_t, I_MD)(H.base + C_MD, n_md, n_md + 1);
    FN(ins_t, I_DG)(H.base + C_DG, n_dg, n_dg + 1);
    u32 ok = wval(H.base + C_LEAF, D_A, (u64)desc) && nval(H.base + C_DM, D_A, M_A) && nval(H.base + C_MD, M_A, D_A) && nval(H.base + C_DG, D_A, GROUP_A)
             && nval(H.base + C_AL, SEP_ALIAS, SEP_OPTION);
    for (u32 k = 0; k < NST && ok; k++)
        ok = wval(H.base + C_OPT, (int)(OPT0 + k), (u64)(rows + ROW_BYTES * k)) && nval(H.base + C_OM, (int)(OPT0 + k), M_A)
             && nval(H.base + C_OA, (int)(OPT0 + k), (int)(OPT0 + k)) && nval(H.base + C_AL, (int)(OPT0 + k), (int)(OPT0 + k));
#elif HAVE_DMMAP
    struct narrow n_om[NST], n_dm[1] = { { D_A, M_A } }, n_md[1] = { { M_A, D_A } }, n_dg[1] = { { D_A, GROUP_A } };
    for (u32 k = 0; k < NST; k++) {
        w_opt[k] = (struct wide){ (int)(OPT0 + k), 0, (u64)(rows + ROW_BYTES * k) };
        n_om[k] = (struct narrow){ (int)(OPT0 + k), M_A };
    }
    FN(ins_t, I_LEAF)(H.base + C_LEAF, w_leaf, w_leaf + 1);
    FN(ins_t, I_OPT)(H.base + C_OPT, w_opt, w_opt + NST);
    FN(ins_t, I_OM)(H.base + C_OM, n_om, n_om + NST);
    FN(ins_t, I_DM)(H.base + C_DM, n_dm, n_dm + 1);
    FN(ins_t, I_MD)(H.base + C_MD, n_md, n_md + 1);
    FN(ins_t, I_DG)(H.base + C_DG, n_dg, n_dg + 1);
    u32 ok = wval(H.base + C_LEAF, D_A, (u64)desc) && nval(H.base + C_DM, D_A, M_A) && nval(H.base + C_MD, M_A, D_A) && nval(H.base + C_DG, D_A, GROUP_A);
    for (u32 k = 0; k < NST && ok; k++) {
        ok = wval(H.base + C_OPT, (int)(OPT0 + k), (u64)(rows + ROW_BYTES * k)) && nval(H.base + C_OM, (int)(OPT0 + k), M_A);
    }
#else                                                    /* neither: no alias word and a menu id is its data index (the ZV-E10 II) */
    struct narrow n_om[NST], n_dg[1] = { { D_A, GROUP_A } };
    for (u32 k = 0; k < NST; k++) {
        w_opt[k] = (struct wide){ (int)(OPT0 + k), 0, (u64)(rows + ROW_BYTES * k) };
        n_om[k] = (struct narrow){ (int)(OPT0 + k), M_A };
    }
    FN(ins_t, I_LEAF)(H.base + C_LEAF, w_leaf, w_leaf + 1);
    FN(ins_t, I_OPT)(H.base + C_OPT, w_opt, w_opt + NST);
    FN(ins_t, I_OM)(H.base + C_OM, n_om, n_om + NST);
    FN(ins_t, I_DG)(H.base + C_DG, n_dg, n_dg + 1);
    u32 ok = wval(H.base + C_LEAF, D_A, (u64)desc) && nval(H.base + C_DG, D_A, GROUP_A);
    for (u32 k = 0; k < NST && ok; k++) {
        ok = wval(H.base + C_OPT, (int)(OPT0 + k), (u64)(rows + ROW_BYTES * k)) && nval(H.base + C_OM, (int)(OPT0 + k), M_A);
    }
#endif
#endif
    if (!ok) return 10;
    long fd = sc3(56, -100, (long)s_pm, 2);
#if HAVE_TAKEOVER
    if (fd < 0) { tk_putback(); return 11; }
#else
    if (fd < 0) return 11;
#endif
    u64 entry[2] = { D_A, (u64)desc }, at = pg + PAGE_KIDS_AT + 16 * PAGE_COUNT0;
    u32 cnt = PAGE_COUNT0 + 1;
    u32 good = sc4(68, fd, (long)entry, 16, (long)at) == 16 && same((const volatile u8 *)at, (const u8 *)entry, 16);
#if HAVE_TAKEOVER                                        /* the leaf's page: Movie Settings' children's (the count stays last) */
    u32 grp = GROUP_A, gold = GROUP_OLD;
    const u64 ga = H.base + GROUP_AT;
    if (good) good = sc4(68, fd, (long)&grp, 4, (long)ga) == 4 && *(const volatile u32 *)ga == grp;
#endif
    if (good) good = sc4(68, fd, (long)&cnt, 4, (long)(pg + PAGE_COUNT_OFF)) == 4 && *(const volatile u32 *)(pg + PAGE_COUNT_OFF) == cnt;
#if HAVE_CKEY
    u32 keyst = good ? ckey_install(fd) : 0;
#else
    u32 keyst = 0;                                       /* no custom-key tables known on this branch */
#endif
#if HAVE_TAKEOVER
    if (!good) {                                         /* not listed: the page, the table word and the arrays as they were */
        u64 zero[2] = { 0, 0 };
        if (*(const volatile u32 *)ga != gold) sc4(68, fd, (long)&gold, 4, (long)ga);
        if (!same((const volatile u8 *)at, (const u8 *)zero, 16)) sc4(68, fd, (long)zero, 16, (long)at);
        tk_putback();
    }
#endif
    sc1(57, fd);
    if (good) { DATA()->inst = 1; DATA()->keyst = keyst; }
    return good ? (1 | keyst << 8) : 12;        /* bits 8-11 = the custom-key state (ckey_install); the item is listed whatever it is */
}
#endif

#ifdef GET_CACHE_MS
/* THE GETTER'S SHORT MEMORY (a body file's appfw.get_cache_ms; not compiled for a body that does not ask for it). Sony's menu asks the
 * item for its value each time it draws the page, and each answer opens /dev/mem, takes a transfer buffer and reads the coprocessor. On
 * the A6700 that made Movie Settings slow to scroll (a tester's report, issue 4). The answer of a whole read is kept for GET_CACHE_MS;
 * the idea of keeping it is Maximapple's (their branch feat/ogmenu-cache-get).
 * Data page +0x3ec `seen`: 0 nothing kept; else the kernel's clock in ms (its low 28 bits) << 4 | the state + 1. It is one word, so a
 * reader never sees half of it. It is kept only after a whole read that found one settled state: no error, the three levels equal,
 * nothing put right in that call, and no commit running or started meanwhile. It is dropped when Sony builds the main menu (og_page_vis),
 * when a commit starts and when a commit fails; a commit that is taken keeps its own state. A kept answer is given only while no commit
 * runs and it is younger than GET_CACHE_MS on the loader's clock (CLOCK_BOOTTIME, loader/core/algate.c); when the clock cannot be read
 * or went back, the camera is read as before. So a state changed behind the block (the power switch) is seen at most that much later. */
#define SEEN_AT 0x3ec
_Static_assert(NST < 15u, "the kept word holds the state + 1 in four bits");
static volatile u32 *seen_word(void) { return (volatile u32 *)(H.data + SEEN_AT); }
static u32 now_ms(u32 *ms)
{
    long ts[2] = { 0, 0 };
    if (sc2(113, 7, (long)ts)) return 0;                            /* clock_gettime(CLOCK_BOOTTIME, &ts) */
    *ms = (u32)((u64)ts[0] * 1000u + (u64)ts[1] / 1000000u) & 0x0fffffffu;
    return 1;
}
static u32 seen_get(u32 *s)
{
    u32 w = *seen_word(), ms;
    if (!w || (w & 15u) > NST || !now_ms(&ms)) return 0;
    if (((ms - (w >> 4)) & 0x0fffffffu) >= GET_CACHE_MS) return 0;      /* too old, or the clock went back */
    *s = (w & 15u) - 1u;
    return 1;
}
static void seen_put(u32 s)
{
    u32 ms;
    *seen_word() = now_ms(&ms) ? ms << 4 | (s + 1u) : 0u;
}
#define SEEN_DROP() (*seen_word() = 0u)
#else
#define SEEN_DROP() ((void)0)
#endif

/* Movie Settings' visibility function (+0x20), called by Sony each time it builds the main menu: the first call installs the item. */
u32 og_page_vis(void)
{
    volatile struct data *d = DATA();
    d->vis++;
    SEEN_DROP();
    if (!d->label) {
        d->label = 9;
        d->label = install();
    }
    return 1;
}

static u32 fmt_allows(u32 k)
{
#ifdef FMT_WORDS
    return !fmt_fails(k);
#else
    u32 f = format_now();
    return f < 32 && (FMT[k] >> f & 1);
#endif
}

/* AFTER A WAKE. The power switch puts the camera to sleep; when it wakes, the coprocessor has
 * started again with its own memory, while the main processor's side has kept its own. A state chosen before the switch-off is then HALF
 * there: level 19 (av-cam.bin and libmpr.so) still holds it, levels 16 and 5 (the coprocessor) are stock again, and the item reads Off (the
 * getter reads level 5). The same after anything else that makes the camera load its coprocessor tables anew (a File Format change). Seen
 * on an A7 IV with the start-up loader (2026-12-13): after the power switch every choice was refused (the raw write buffer's words were
 * stock too; the loader puts those back some seconds after a switch-on), and the encoder side was left in the old state.
 * The getter that finds the half state, where a choice may be made (BLOCKED) and no commit runs, puts it right:
 *   1. the raw write buffer's words are in place and the File Format allows the state: THE STATE AGAIN, as a choice of it now would do
 *      (levels 16 and 5 written, the screen words with it). In movie mode as any choice made there: the tables are read when movie mode is
 *      entered, so the picture follows at the next entry;
 *   2. the words are in place, the File Format does not allow the state: OFF (level 19 put back to stock, the screen words with it);
 *   3. the words are not in place and the camera is in movie mode: OFF. They can not come any more: they only count before the first movie
 *      entry of a coprocessor's life, and whoever puts them (the loader, the kit) refuses after it;
 *   4. the words are not in place and the camera is on stills: LEFT, they may still be put (the loader does it some seconds after a
 *      switch-on); the item reads Off until then, and a later call of the getter does 1, 2 or 3.
 * A commit that is refused for those words (E_DMM) in the half state leaves OFF, in either mode: the person asked for something.
 * After three tries in a row that did not end in one state (a guard not as in the files, a write that failed) the getter leaves the half
 * state alone; a commit that is taken starts the count again.
 * (+0x3ec `seen` is the getter's short memory, where a body has it: see GET_CACHE_MS.)
 * Data page +0x3f0 `wake`: how many times a state was put right << 8 | the last outcome (1 the state again, 2 Off, 3 a guard not as in the
 * files: nothing written, 4 a write failed: everything written was put back); +0x3f4 `busy`: 1 while a commit runs; +0x3f8 `wtries`. */
#define WAKE_AT 0x3f0
#define WAKE_TRIES 3u
#define HALF(lv) ((lv)[0] != NONE && (lv)[0] != 0 && (lv)[1] == 0 && (lv)[2] == 0)
static volatile u32 *wake_word(void) { return (volatile u32 *)(H.data + WAKE_AT); }
/* 0 leave it, 1 the state again, 2 Off (the rules above; the caller has checked BLOCKED: stills or movie) */
static u32 wake_plan(struct io *io, u32 k)
{
    if (dmm_ok(io)) return fmt_allows(k) ? 1 : 2;
    if (sysmode() == 2u) return fmt_allows(k) ? 3 : 2;            /* on stills: 3 = the words by the block itself, then the state again */
    return sysmode() == 3u ? 2 : 0;
}
__attribute__((noinline)) static void wake_repair(struct io *io, u32 lv[3], volatile struct data *d, u32 off_only)
{
    volatile u32 *w = wake_word();
    u32 p = off_only ? 2 : wake_plan(io, lv[0]), t, r;
    if (!p) return;
    if (!guards_ok(io)) { *w = (*w & ~0xffu) | 3u; w[2]++; return; }
    if (p == 3) {                                                  /* outcome 5 = the words could not be put (dmmput says why): left */
        if (dmm_put(io)) { *w = (*w & ~0xffu) | 5u; w[2]++; return; }
        p = 1;
    }
    t = p == 1 ? lv[0] : 0;
    unit_adjust(io, lv, d);
    r = switch_to(io, lv, t, d);
    if (r != E_OK) { *w = (*w & ~0xffu) | 4u; w[2]++; return; }
    lv[0] = lv[1] = lv[2] = t;
    d->pad = 10 + screen_to(io, t != 0);
    *w = ((*w & ~0xffu) + 0x100u) | (t ? 1u : 2u);
    w[2] = 0;
}

u32 og_avail(void) { return 0; }                 /* +0xa8: never greyed (see BLOCKED) */
/* +0x70: the leaf's own predicate (Sony's tests file format and frame rate): always listed */
u32 og_cond(void) { return 1; }

/* +0x78: the value staged while browsing, else the state level 5 holds (the sensor side decides what is recorded); on a body with the
 * getter's short memory, the answer kept from the last whole read while it is young enough. */
u32 og_get(void)
{
    volatile struct data *d = DATA();
    label();
    d->gets++;
    if (d->staged) return VALUE[d->staged - 1];
#ifdef GET_CACHE_MS
    u32 was = d->commits, kept, put_right = 0;
    if (!wake_word()[1] && seen_get(&kept)) {
#if HAVE_SUBPAGE
        cache_value(VALUE[kept]);
#endif
        return VALUE[kept];
    }
#endif
    struct io io;
    u32 lv[3] = { NONE, NONE, NONE }, r = io_open(&io, 0);
    if (r == E_OK) {
        decode(&io);
        if (read_now(&io, lv)) r = E_MEM;
    }
    if (r == E_OK && HALF(lv) && !wake_word()[1] && wake_word()[2] < WAKE_TRIES && !BLOCKED() && wake_plan(&io, lv[0])) {
        io_close(&io);                                                  /* half there after a wake: put right (see wake_repair) */
        r = io_open(&io, 1);                                            /* with /proc/self/mem, for libmpr.so */
        if (r == E_OK) {
            decode(&io);
            if (read_now(&io, lv)) r = E_MEM;
            else if (HALF(lv)) {
                wake_repair(&io, lv, d, 0);
#ifdef GET_CACHE_MS
                put_right = 1;
#endif
            }
        }
    }
    io_close(&io);
    for (u32 l = 0; l < 3; l++) d->lv[l] = lv[l];
    u32 s = lv[2] < NST ? lv[2] : 0;
    d->last = s;
    d->gerr = r;
#ifdef GET_CACHE_MS
    if (r == E_OK && !put_right && lv[0] < NST && lv[0] == lv[1] && lv[1] == lv[2] && !wake_word()[1] && d->commits == was) seen_put(lv[0]);
    else SEEN_DROP();
#endif
#if HAVE_SUBPAGE
    cache_value(VALUE[s]);
#endif
    return VALUE[s];
}

#if HAVE_SUBPAGE
/* +0x78 on the FX6's branch: Sony calls the leaf's set once, with the confirmed row's value (there is no browsing stage): that state,
 * written as a commit of its row (og_commit). */
void og_set(u32 raw)
{
    u32 alias = NONE;
    label();
    for (u32 k = 0; k < NST; k++)
        if (VALUE[k] == raw) alias = ALIAS[k];
    og_commit(alias);
}
#else
/* +0x80: the menu stages the browsed value. */
void og_set(u32 raw)
{
    label();
    for (u32 k = 0; k < NST; k++)
        if (VALUE[k] == raw) DATA()->staged = k + 1;
}
#endif

/* +0x88: the confirmed row's alias -> the state, written. Returns 1 when the camera holds it. */
static u32 commit_core(u32 alias, u32 *tp)
{
    volatile struct data *d = DATA();
    label();
    u32 t = NONE;
    for (u32 k = 0; k < NST; k++)
        if (ALIAS[k] == alias) t = k;
    d->staged = 0;
    SEEN_DROP();
    *tp = t;
    d->commits = ((d->commits + 1) & 0xffffu) | (alias << 16);
    d->wrote = 0;
    d->pad = 0;
    d->fmt = format_now();
    if (t == NONE) { d->err = E_ALIAS; return 0; }
    if (BLOCKED()) { d->err = E_MODE; return 0; }
    if (t && !fmt_allows(t)) { d->err = E_FORMAT; return 0; }
    struct io io;
    wake_word()[1] = 1;                                                 /* a commit runs: the getter leaves a half state alone */
    u32 lv[3] = { NONE, NONE, NONE }, r = io_open(&io, 1);
    if (r == E_OK) {
        decode(&io);
        if (read_now(&io, lv)) r = E_MEM;
        else if (lv[0] == NONE || lv[1] == NONE || lv[2] == NONE) r = E_UNKNOWN;
        else if (!guards_ok(&io)) r = E_GUARD;
        else if (t && !dmm_ok(&io) && dmm_put(&io)) r = E_DMM;      /* the block puts the words itself when they may be put */
        else {
            unit_adjust(&io, lv, d);
            r = switch_to(&io, lv, t, d);
            if (r == E_OK) lv[0] = lv[1] = lv[2] = t;
            if (r == E_OK) d->pad = 10 + screen_to(&io, t != 0);         /* the data page's word 13 = 10 + the screen's code */
        }
    }
    if (r == E_DMM && HALF(lv)) wake_repair(&io, lv, d, 1);            /* refused in the half state after a wake: at least one state, Off */
    io_close(&io);
    wake_word()[1] = 0;
    if (r == E_OK) wake_word()[2] = 0;
    for (u32 l = 0; l < 3; l++) d->lv[l] = lv[l];
    d->err = r;
    d->last = lv[2];
#ifdef GET_CACHE_MS
    if (r == E_OK) seen_put(t);                                         /* before the layout call below, which asks the item again */
    else SEEN_DROP();
#endif
    if (RELAYOUT && r == E_OK && d->pad == 11 && sysmode() == 3) relayout();   /* the screen words were written (pad = 10 + 1) in movie mode: lay out again */
    return r == E_OK;
}
u32 og_commit(u32 alias)
{
    volatile struct data *d = DATA();
    u32 t = NONE;
    u32 r = commit_core(alias, &t);
    d->dbg = (d->err & 0xffu) | (d->lv[2] & 0xfu) << 8 | (d->lv[1] & 0xfu) << 12 | (d->lv[0] & 0xfu) << 16 | (d->fmt & 0x3fu) << 20 | (t & 0xfu) << 26
             | ((sysmode() - 1u) & 3u) << 30;
#if HAVE_SUBPAGE
    cache_value(og_val());
#endif
    return r;
}
#if HAVE_SUBPAGE
/* +0x80 and +0x88 on the FX6's branch (Sony's read its model's value words there): the value of the state last read or written */
u32 og_val(void)
{
    u32 s = DATA()->last;
    return VALUE[s < NST ? s : 0];
}
#endif
