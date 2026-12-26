/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 * Copyright (C) 2026 Maximapple (contributor; see NOTICE)
 *
 * hotpixel.c: hands the list of the sensor's bad pixels to the hardware that corrects them, for an open gate picture.
 *
 * The camera keeps two lists for every read-out of its sensor (one from the factory, one from the camera's own pixel mapping). They hold the pixels of
 * the normal, lower picture only. Maximapple's step (ddxbase) hands open gate the lists of the whole sensor instead. Sony's code then sets the
 * picture's place in those lists as an origin, and copies the entries that lie in the picture. That is right for a read-out whose pixels are the
 * sensor's own and whose left edge is a multiple of 4. This file is for the two other cases:
 *
 *   SHIFT  the left edge is no multiple of 4 (24p and 25p of the APS-C bodies: 134, 2 past one). An entry holds four pixels, and the hardware's origin
 *          counts in fours, so every correction would land 2 pixels too far right. Maximapple found this on the FX30 and cured it there with a copying
 *          routine; this is the same work for the A6700 and the ZV-E10 II.
 *   BIN2   the sensor joins its pixels 2 x 2 (4K on the 61-megapixel bodies). A pixel of the sensor is then a quarter of one of the picture's, and lies
 *          at half its place: Sony's own rule for that read-out (its code 4) takes column X to 2 * (X / 4) + X % 2, and row Y the same way. Two rows of
 *          the sensor become one of the picture. The left edge there is 10, so the shift by 2 is needed too.
 *
 * An entry: bits 0-3 one bit per pixel of a group of four, bits 4-15 the group's column / 4, bits 16-29 the row. A list is in the order of rows, then
 * columns, and ends with 0x3ffeffe0.
 */
typedef unsigned int u32;

struct place { u32 at, room, name; };                   /* Sony's own table: where the hardware's memory for a list is, its size, its name for the hardware */
#define PLACES  ((const struct place *)PLACE_TABLE)
#define ROW(e)  ((e) >> 16 & 0x3fff)
#define COL(e)  ((e) >> 4 & 0xfff)
#define LAST    0x3ffeffe0u                             /* the end mark: past every row of every picture */

struct out { volatile u32 *at, *end; u32 held; };       /* held: the entry being put together (0: none; an entry always has a pixel) */

static inline void flush(struct out *o)
{
    if (o->held && o->at < o->end)
        *o->at++ = o->held;
}

/* One more entry in the list's order; pixels of the same group go into one entry. */
static inline void put(struct out *o, u32 row, u32 col, u32 pixels)
{
    const u32 e = row << 16 | col << 4;
    if ((o->held & ~15u) == e && o->held) {
        o->held |= pixels;
        return;
    }
    flush(o);
    o->held = e | pixels;
}

/* In place of Sony's copying routine, for one list. unit: the sensor interface; where: gets the list's name for the hardware; src: the list of the whole
 * sensor. f: the calling function's own values, which it has just laid out for Sony's routine (0-3) and keeps for itself (CACHE: what it remembers of
 * the read-out; the picture's left edge is there). Returns the bytes written, a multiple of 8. */
u32 hotpixel(const u32 *unit, u32 *where, const u32 *src, const u32 *f)
{
    const u32 rows = f[0] & 0xffff, wide = f[0] >> 16, top = f[1], left = f[2], used = f[3];
    const u32 past = ((const u32 *)f[CACHE])[5] & 3;    /* pixels the left edge is past a multiple of 4 */
    const struct place *p = &PLACES[unit[1] == 0xf3510000u ? 1 : unit[1] == 0xf3c10000u ? 2 : 0];
    volatile u32 *const start = (volatile u32 *)(p->at + used);
    struct out o = { start, (volatile u32 *)(p->at + p->room), 0 };

    *where = p->name + used;
#ifdef BIN2
    for (;;) {
        const u32 four = ROW(*src) >> 2, *q[5];         /* four rows of the sensor: 0 and 2 make one row of the picture, 1 and 3 the next */
        u32 i;
        if (2 * four >= top + rows)
            break;
        q[0] = src;
        for (i = 1; i < 5; i++) {
            while (ROW(*src) < 4 * four + i)
                src++;
            q[i] = src;
        }
        for (i = 0; i < 2; i++) {
            const u32 *a = q[i], *b = q[i + 2], row = 2 * four + i;
            if (row - top >= rows)
                continue;
            while (a < q[i + 1] || b < q[i + 3]) {
                const u32 e = b == q[i + 3] || (a < q[i + 1] && COL(*a) <= COL(*b)) ? *a++ : *b++;
                const u32 half = COL(e) - past / 2;     /* below 0 for the first group of a shifted list: then the column is far outside */
                if ((half >> 1) - left < wide)
                    put(&o, row, half >> 1, ((e | e >> 2) & 3) << (half & 1) * 2);
            }
        }
    }
#else
    for (; ROW(*src) < top + rows; src++) {
        const u32 e = *src, col = COL(e);
        if (ROW(e) < top)
            continue;
        if ((e << (4 - past) & 15) && col - 1 - left < wide)        /* the pixels that belong to the group before */
            put(&o, ROW(e), col - 1, e << (4 - past) & 15);
        if ((e & 15) >> past && col - left < wide)
            put(&o, ROW(e), col, (e & 15) >> past);
    }
#endif
    flush(&o);
    if ((o.at - start) & 1)                             /* the hardware takes entries in pairs; the room is a whole number of them */
        *o.at++ = LAST;
    return (o.at - start) * 4;
}
