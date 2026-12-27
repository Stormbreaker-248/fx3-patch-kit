/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 * Local addition (FX3 Patch Kit, 2026-12-27), not in Arcane Lantern's original. Based on Arcane Lantern's work: the menu blocks
 * open-gate-menu/src/menu.c and nr-menu/src/nr.c (how an item takes over a leaf the body never shows, labels, /proc/self/mem).
 *
 * The page "Tweaks" in the Shooting tab of the ILME-FX3 7.02:
 *     Tweaks > Sensor > (the Open Gate menu's item, taken out of Movie Settings; hidden while there is none)
 *     Tweaks > Battery Management > Third Battery Patch: Off, OEM Style, CUSTOM Style
 * Sony's main menu table has a group of two entries (leaves 208 and 209) that this body never shows. The group gets a title of ours, and
 * its two entries become sub-pages: a number is a sub-page when the leaf array has nothing for it and the page array has a record.
 *
 * THE BATTERY SWITCH. The routines of both looks lie in the program from the start (the module's records write them: they are in rooms of
 * their own that nothing of Sony's runs into). A look is only which single instructions call them: SITES, one word for each choice. A
 * choice writes the words that differ through /proc/self/mem, reads each back, and undoes all when one fails. Every word must first be one
 * of the three known ones. One call stays in place with Off: the header's translator, which must go on feeding a battery widget that is on
 * the screen already (it leaves Sony's plain picture alone).
 *
 * Freestanding and position independent: no relocations, no data section. After a battery pull the camera starts with the card's choice. */
typedef unsigned long u64;
typedef unsigned int u32;
typedef unsigned char u8;
typedef void *(*dlsym_t)(void *handle, const char *name);
typedef int (*mktext_t)(void *table, const char *text, void *record_ptr);

struct site { u32 at, word[3]; };
#include "pool.h"

struct hdr { u32 magic, version; u64 base, data; };
__attribute__((section(".text.0hdr"), used, visibility("hidden"))) const volatile struct hdr H = { MAGIC, 1, 0, 0 };

enum { L_TWEAKS, L_SENSOR, L_BATTERY, L_PATCH, L_OEM, L_CUSTOM, NLABELS };
/* label: the install state (0 not tried, 9 in progress, 1 listed; 2 text library not as expected, 3 no text made, 6 the group, 8 a number is not
 * as in the file, 11 /proc/self/mem not open, 12 a write did not read back). moved: the Open Gate item is on Sensor (1), or why not (2..). */
struct data { u32 label, vis, moved, staged, commits, err, wrote, undo_failed; u64 rec[2 * NLABELS]; };
_Static_assert(sizeof(struct data) <= DESC_AT, "the block's own words end where the records begin");
_Static_assert(DESC_AT + DESC_LEN <= ROWS_AT && ROWS_AT + 3 * ROW_BYTES <= PAGES_AT && PAGES_AT + 2 * PAGE_BYTES <= 0x1000, "one data page");
enum { E_OK, E_ALIAS, E_MEM, E_UNKNOWN, E_WRITE, E_UNDO };

#define DATA() ((volatile struct data *)H.data)
#define FN(type, addr) ((type)(H.base + (addr)))
#define RD32(a) (*(const volatile u32 *)(a))
#define RD64(a) (*(const volatile u64 *)(a))
#define WR32(a, v) (*(volatile u32 *)(a) = (v))
#define WR64(a, v) (*(volatile u64 *)(a) = (v))

static long sc4(long n, long a, long b, long c, long d)
{
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3) : "memory", "cc");
    return x0;
}
static const char S_SELF[] = "/proc/self/mem", S_INST[] = "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv";
static long self_open(void) { return sc4(56, -100, (long)S_SELF, 2, 0); }
static void self_close(long fd) { sc4(57, fd, 0, 0, 0); }
/* n bytes at `at` through /proc/self/mem, read back; 0 on success */
__attribute__((noinline)) static u32 poke(long fd, u64 at, const volatile void *src, u32 n)
{
    u32 bad = sc4(68, fd, (long)src, n, (long)at) != (long)n;
    for (u32 i = 0; i < n; i++) bad |= ((const volatile u8 *)at)[i] ^ ((const volatile u8 *)src)[i];
    return bad;
}

/* ---- the battery switch */
/* Which of the three the program holds: 0 Off, 1 OEM, 2 Custom; 3 a mixture of them; 4 a word that is none of them */
__attribute__((noinline)) static u32 found(void)
{
    u32 m = 7;
    for (u32 k = 0; k < NSITE; k++) {
        u32 w = RD32(H.base + SITES[k].at), hit = 0;
        for (u32 c = 0; c < 3; c++) hit |= (u32)(SITES[k].word[c] == w) << c;
        if (!hit) return 4;
        m &= hit;
    }
    return m & 1 ? 0 : m & 2 ? 1 : m & 4 ? 2 : 3;
}
__attribute__((noinline)) static u32 choose(u32 c)
{
    volatile struct data *d = DATA();
    u32 old[NSITE], k, r = E_OK;
    if (found() == 4) return E_UNKNOWN;
    long fd = self_open();
    if (fd < 0) return E_MEM;
    for (k = 0; k < NSITE; k++) {
        const u64 at = H.base + SITES[k].at;
        old[k] = RD32(at);
        if (old[k] == SITES[k].word[c]) continue;
        d->wrote++;
        if (poke(fd, at, &SITES[k].word[c], 4)) { r = E_WRITE; break; }
    }
    if (r != E_OK) {
        u32 bad = 0;
        for (u32 j = k + 1; j-- > 0;) if (RD32(H.base + SITES[j].at) != old[j]) bad |= poke(fd, H.base + SITES[j].at, &old[j], 4);
        if (bad) { d->undo_failed = 1; r = E_UNDO; }
    }
    self_close(fd);
    return r;
}

__attribute__((visibility("hidden"))) u32 tw_one(void) { return 1; }                      /* listed */
__attribute__((visibility("hidden"))) u32 tw_zero(void) { return 0; }                     /* never greyed */
__attribute__((visibility("hidden"))) u32 tw_get(void)
{
    u32 s = DATA()->staged, m = found();
    return s ? s - 1 : m < 3 ? m : 0;
}
__attribute__((visibility("hidden"))) void tw_set(u32 v) { if (v < 3) DATA()->staged = v + 1; }
__attribute__((visibility("hidden"))) u32 tw_commit(u32 option)
{
    volatile struct data *d = DATA();
    u32 k = option - OPTION0;
    d->staged = 0;
    d->commits++;
    d->err = k < 3 ? choose(k) : E_ALIAS;
    return d->err == E_OK;
}

/* ---- the pages */
__attribute__((noinline)) static u32 labels(void)
{
    volatile struct data *d = DATA();
    u64 a = (u64)FN(dlsym_t, APPFW_DLSYM)(0, S_INST), lb = a - LIBOBJ_INST;
    if (!a || (lb & 0xfff)) return 2;
    for (u32 k = 0; k < 7; k++) if (RD32(lb + LIBOBJ_INST + 4UL * k) != G_INST[k]) return 2;
    for (u32 k = 0; k < 8; k++) if (RD32(lb + LIBOBJ_MKTEXT + 4UL * k) != G_MKTEXT[k]) return 2;
    u64 impl = RD64(lb + LIBOBJ_IMPL), table = impl ? RD64(impl + 0x20) : 0;
    if (!table) return 3;
    const char *s = LABELS;
    for (u32 k = 0; k < NLABELS; k++) {
        u32 id = (u32)((mktext_t)(lb + LIBOBJ_MKTEXT))((void *)table, s, (void *)&d->rec[2 * k]);
        if (id >> 24 != 1) return 3;
        TEXT_OF[k] = id;
        while (*s++) { }
    }
    return 1;
}
/* TEXT_OF is a macro on the data page's last words: the labels' numbers */

static void page_record(u64 pg, u32 title, u64 vis, u64 kid)
{
    for (u32 i = 0; i < PAGE_BYTES; i += 4) WR32(pg + i, i < sizeof(TPL_PAGE) ? TPL_PAGE[i / 4] : 0);
    WR32(pg, title);
    WR32(pg + 4, title);
    WR64(pg + 0x20, vis);
    if (kid) { WR32(pg + PAGE_COUNT, 1); WR64(pg + PAGE_KIDS, LEAF); WR64(pg + PAGE_KIDS + 8, kid); }
}

/* The plain arrays this block changes by a store: {place, the file's pointer (0: none), ours (kind 0 none, 1 our data page + v)} */
struct cell { u32 at, old, v; };
static const struct cell CELLS[] = {
    { OPTION_ARRAY + 8 * OPTION0, ROW0_VA, ROWS_AT }, { OPTION_ARRAY + 8 * (OPTION0 + 1), ROW0_VA + ROW_BYTES, ROWS_AT + ROW_BYTES },
    { OPTION_ARRAY + 8 * (OPTION0 + 2), ROW0_VA + 2 * ROW_BYTES, ROWS_AT + 2 * ROW_BYTES }, { LEAF_ARRAY + 8 * LEAF, LEAF_VA, DESC_AT },
    { PAGE_ARRAY + 8 * P_SENSOR, 0, PAGES_AT }, { PAGE_ARRAY + 8 * P_BATTERY, 0, PAGES_AT + PAGE_BYTES },
    { LEAF_ARRAY + 8 * P_SENSOR, P_SENSOR_VA, 0 }, { LEAF_ARRAY + 8 * P_BATTERY, P_BATTERY_VA, 0 } };
#define NCELL (sizeof(CELLS) / sizeof(CELLS[0]))
/* how 0: all as in the file?  1: ours in  2: put back, the last first. 0 when so. */
__attribute__((noinline)) static u32 cells(u32 how)
{
    u32 bad = 0;
    for (u32 i = 0; i < NCELL; i++) {
        const struct cell *c = &CELLS[how == 2 ? NCELL - 1 - i : i];
        u64 at = H.base + c->at, v = how == 1 ? (c->v ? H.data + c->v : 0) : c->old ? H.base + c->old : 0;
        if (how) WR64(at, v);
        bad |= RD64(at) != v;
    }
    return bad;
}

__attribute__((visibility("hidden"))) u32 tw_sensor(void);
__attribute__((noinline)) static u32 install(void)
{
    const u64 g = H.base + GROUP_VA, desc = H.data + DESC_AT, rows = H.data + ROWS_AT, pa = H.data + PAGES_AT, pb = pa + PAGE_BYTES;
    if (RD32(g) != GROUP_ID || RD32(g + 4) != GROUP_TITLE || RD32(g + 8) != 2) return 6;
    if (RD32(g + 0x10) != P_SENSOR || RD64(g + 0x18) != H.base + P_SENSOR_VA || RD64(g + 0x20) || RD32(g + 0x28) != P_BATTERY ||
        RD64(g + 0x30) != H.base + P_BATTERY_VA || RD64(g + 0x38)) return 6;
    if (cells(0) || RD32(H.base + GROUP_TABLE + 4 * LEAF) != LEAF_GROUP) return 8;
    u32 r = labels();
    if (r != 1) return r;
    for (u32 i = 0; i < DESC_LEN; i += 4) WR32(desc + i, TPL_DESC[i / 4]);
    for (u32 i = 0; i < 3 * ROW_BYTES; i += 4) WR32(rows + i, TPL_ROWS[i / 4]);
    WR32(desc, TEXT_OF[L_PATCH]);
    WR32(desc + 0x0c, TEXT_OF[L_PATCH]);
    WR64(desc + LEAF_ROWS, rows);
    WR64(desc + LEAF_FN, (u64)&tw_one);
    WR64(desc + LEAF_FN + 0x08, (u64)&tw_get);
    WR64(desc + LEAF_FN + 0x10, (u64)&tw_set);
    WR64(desc + LEAF_FN + 0x18, (u64)&tw_commit);
    WR64(desc + LEAF_FN + 0x38, (u64)&tw_zero);
    for (u32 k = 0; k < 3; k++) {
        const u64 row = rows + ROW_BYTES * k;
        if (k) { WR32(row + ROW_TEXT, TEXT_OF[L_PATCH + k]); WR32(row + ROW_HELP, TEXT_OF[L_PATCH + k]); }
        WR64(row + ROW_COND, (u64)&tw_one);
        WR64(row + ROW_INHIBIT, (u64)&tw_zero);
    }
    page_record(pa, TEXT_OF[L_SENSOR], (u64)&tw_sensor, 0);
    page_record(pb, TEXT_OF[L_BATTERY], (u64)&tw_one, desc);
    /* the group as a whole: our title, and its two entries sub-pages */
    u64 was[8], now[8];
    for (u32 i = 0; i < 8; i++) was[i] = now[i] = RD64(g + 8 * i);
    now[0] = GROUP_ID | (u64)TEXT_OF[L_TWEAKS] << 32;
    now[3] = 0; now[4] = pa;
    now[6] = 0; now[7] = pb;
    long fd = self_open();
    if (fd < 0) return 11;
    const u32 ours = GROUP_ID, theirs = LEAF_GROUP;
    if (cells(1) || poke(fd, H.base + GROUP_TABLE + 4 * LEAF, &ours, 4) || poke(fd, g, now, 64)) {
        r = 12;
        if (poke(fd, g, was, 64) | poke(fd, H.base + GROUP_TABLE + 4 * LEAF, &theirs, 4) | cells(2)) DATA()->undo_failed = 1;
    }
    self_close(fd);
    return r;
}

/* The Open Gate menu's item from the end of Movie Settings to Sensor. That block has listed it by now: Sony asks for Movie Settings first (this
 * block's hook is a page of the group after it). Its own code goes on as it is: it never looks at its place in the list again. */
__attribute__((noinline)) static u32 adopt(void)
{
    const u64 mv = H.base + MOVIE_VA, pa = H.data + PAGES_AT, leaf = RD64(H.base + LEAF_ARRAY + 8 * OG_LEAF);
    if (leaf == H.base + OG_LEAF_VA) return 2;                          /* no Open Gate item */
    u32 n = RD32(mv + PAGE_COUNT), i = 0;
    if (n <= MOVIE_COUNT || n > MOVIE_COUNT + MOVIE_MORE) return 3;
    while (i < n && RD64(mv + PAGE_KIDS + 16UL * i + 8) != leaf) i++;
    if (i < MOVIE_COUNT || i >= n || RD32(mv + PAGE_KIDS + 16UL * i) != OG_LEAF) return 4;
    long fd = self_open();
    if (fd < 0) return 5;
    const u32 less = n - 1, ours = GROUP_ID;
    const u64 none[2] = { 0, 0 };
    /* on Sensor first (its count last), then out of Movie Settings: the children behind it move up, the count, the last place empty */
    WR64(pa + PAGE_KIDS, OG_LEAF);
    WR64(pa + PAGE_KIDS + 8, leaf);
    WR32(leaf + LEAF_PARENT, P_SENSOR);
    u32 bad = poke(fd, H.base + GROUP_TABLE + 4 * OG_LEAF, &ours, 4);
    WR32(pa + PAGE_COUNT, 1);
    for (; i < less && !bad; i++) {
        u64 e[2] = { RD64(mv + PAGE_KIDS + 16UL * i + 16), RD64(mv + PAGE_KIDS + 16UL * i + 24) };
        bad = poke(fd, mv + PAGE_KIDS + 16UL * i, e, 16);
    }
    if (!bad) bad = poke(fd, mv + PAGE_COUNT, &less, 4) || poke(fd, mv + PAGE_KIDS + 16UL * less, none, 16);
    self_close(fd);
    return bad ? 6 : 1;
}

/* Sensor is listed while it holds an item */
__attribute__((visibility("hidden"))) u32 tw_sensor(void) { return RD32(H.data + PAGES_AT + PAGE_COUNT) == 1; }

/* THE HOOK: the visibility function (Sony's "always") of a page in the group before ours, asked each time Sony builds the main menu */
__attribute__((visibility("hidden"))) u32 tw_hook(void)
{
    volatile struct data *d = DATA();
    d->vis++;
    d->staged = 0;
    if (!d->label) {
        d->label = 9;
        d->label = install();
    }
    if (d->label == 1 && (d->moved == 0 || d->moved == 2)) d->moved = adopt();
    return 1;
}
