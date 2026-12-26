/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
 * Copyright (C) 2026 Stormbreaker-248 (contributor; see NOTICE)
 *
 * The code block behind "the battery percentage on every screen" (FX3, FX3A, FX30). It changes what a third-party battery looks like,
 * and only when the camera has a percentage for it: Sony's small battery with its bars, and the number beside it. With Sony's own
 * battery, with a battery that reports nothing, while the camera is powered over USB, at 0 % and in every other case each display is
 * left to Sony's own code, at Sony's own place.
 *
 * THE TWO WAYS IN, both pointers in appFw.so's data:
 *   bp_icon    in the table of functions that make a screen's parts, at the entry for a plain picture. Sony's playback and menu screens
 *              show their battery as a plain picture, which can not hold a number. A picture that stands exactly where those screens have
 *              their battery is made as Sony's battery display instead (Stormbreaker-248's finding, run on an FX3 over USB); every other
 *              picture goes on to Sony's function untouched.
 *   bp_update  in the battery display's own table of functions, at "bring yourself up to date". It draws the displays bp_icon made, which
 *              keep a picture's settings, and gives the wide displays of movie and of the status screen the small battery.
 *
 * Nothing here answers for Sony's battery caution: whether the battery is Sony's is only read, never written, and only for the look.
 * Sony's code draws everything; this block chooses size, place and picture. The changed settings are put back before it returns, so what
 * Sony's screens wrote is what they read.
 *
 * It needs no memory of its own: two spare bytes of a display's settings, which Sony's code makes zero and never uses, hold what it is
 * (`ours`) and where it stands (`beside`). Position independent, no relocations, no data section. One and the same for every body: the
 * places in appFw.so are the numbers in the header, which recipe.py finds in the camera's own file and writes there.
 */
typedef unsigned long u64;
typedef unsigned int u32;
typedef unsigned char u8;

/* the numbers in the header, in this order (battery_screens.py AT): offsets from where appFw.so is */
enum {
    MAKE_PICTURE,              /* Sony's function that makes a plain picture (what bp_icon replaces in the table) */
    MAKE_BATTERY,              /* the one that makes a battery display */
    PLACE,                     /* battery display: stand where the settings say */
    UPDATE,                    /* battery display: bring yourself up to date (what bp_update replaces) */
    DRAW_PICTURE,              /* battery display: one of its two pictures (0 the slot number, 1 the battery) */
    DRAW_NUMBER,               /* battery display: its number */
    NO_NUMBER,                 /* does this camera's kind of battery have no percentage? Sony asks this before it shows a number */
    PICTURES,                  /* the battery's pictures: 5 sizes, each 6 levels and then 6 levels with the plug */
    PERCENT, FOREIGN, SLOTS,   /* what the camera knows: the percentage, not Sony's battery, slot numbers shown */
    NAT
};
struct hdr { u32 magic, version; u64 base; u32 at[NAT]; };
__attribute__((section(".text.0hdr"), used, visibility("hidden"))) const volatile struct hdr H = { 0x54415042 /* "BPAT" */, 1, 0, { 0 } };

/* the loader's word and the recipe's numbers, one instruction each */
__attribute__((const)) static inline u64 appfw(void) { u64 v; __asm__("ldr %0, H + 8" : "=r"(v)); return v; }
#define AT(k) ({ u32 at_; __asm__("ldr %w0, H + %c1" : "=r"(at_) : "i"(16 + 4 * (k))); appfw() + at_; })

/* a display's settings, 0x1b8 bytes into it. The first 0x30 bytes are the same for a picture and for a battery display. */
struct set {
    u32 number, pad0;
    const char *name, *text;
    int x, y, w, h;
    u32 layer;
    u8 shown, changed, ours, beside;       /* ours, beside: the two spare bytes */
    int slot, level, plug, picture;        /* a battery display: slot number, level 0 to 5, plug, which table. A plain picture: +0x3c its picture */
    int numbers, size, percent;            /* numbers: 0 none, 1 slot, 2 percentage */
    u8 on, slot_on, percent_on, pad1;
    u32 color, last;
};
struct part { void (**does)(void); u8 body[0x1b0]; struct set s; };
_Static_assert(__builtin_offsetof(struct part, s) == 0x1b8 && __builtin_offsetof(struct set, shown) == 0x2c &&
               __builtin_offsetof(struct set, picture) == 0x3c && __builtin_offsetof(struct set, color) == 0x50, "the settings' layout");

typedef struct part *(*make_t)(char *room, u32 *used, const void *res, const struct set *s);
typedef void (*part_t)(struct part *b);
typedef void (*picture_t)(struct part *b, int which, int picture, int shown);
typedef int (*ask_t)(void);
#define OURS 0xb7
enum { SHOWN = 2, HIDDEN = 3 };
#define MODE(b, m) ((void (*)(struct part *, int))(b)->does[0x30 / 8])((b), (m))

/* the percentage of a third-party battery whose number may be shown, 1 to 100; else 0. The conditions are Sony's own for a number, but for
 * the maker. Power over USB is not asked for here: Sony's own settings say it (percent_on, and a picture with the plug). */
__attribute__((noinline)) static int percent(void)
{
    int n = *(const volatile int *)AT(PERCENT);
    if (!*(const volatile u8 *)AT(FOREIGN) || *(const volatile u8 *)AT(SLOTS)) return 0;
    if (n < 1 || n > 100 || ((ask_t)AT(NO_NUMBER))()) return 0;
    return n;
}

/* Put display b beside its number (1: size 1 with the number's end at the screen's edge, its middle on the line's middle) or back where
 * Sony's screen put it (0: a new display has size 0 when it is placed). */
__attribute__((noinline)) static void stand(struct part *b, int beside)
{
    struct set *s = &b->s;
    int x = s->x, y = s->y, size = s->size;
    if (beside == s->beside) return;
    if (beside) {
        s->x = (x > 575 ? 575 : x) - 3;
        s->y = y + 7;
    }
    s->size = beside;
    ((part_t)AT(PLACE))(b);
    s->x = x;
    s->y = y;
    s->size = size;
    s->beside = beside;
}

/* a picture for a screen: a battery display where playback and the menus have their battery, else what Sony's function makes */
__attribute__((visibility("hidden"))) struct part *bp_icon(char *room, u32 *used, const void *res, const struct set *s)
{
    int x = s->x, y = s->y, w = s->w;
    if (s->h == 32 && ((x == 590 && w == 49 && (y == 1 || y == 10)) || (y == 10 && ((x == 575 && w == 65) || (x == 576 && w == 64))))) {
        struct part *b = ((make_t)AT(MAKE_BATTERY))(room, used, res, s);
        if (b) b->s.ours = OURS;
        return b;
    }
    return ((make_t)AT(MAKE_PICTURE))(room, used, res, s);
}

/* a battery display brings itself up to date */
__attribute__((visibility("hidden"))) void bp_update(struct part *b)
{
    struct set *s = &b->s;
    int n = percent(), size = s->size;
    if (s->ours != OURS) {                                   /* one of Sony's own: only its wide forms, and only where it shows a number */
        if (!s->percent_on || s->numbers != 2 || s->picture || (size != 2 && size != 4)) n = 0;
        stand(b, n != 0);
        if (n) s->size = 1;
        ((part_t)AT(UPDATE))(b);
        if (n) s->size = size;
        return;
    }
    const int *pictures = (const int *)AT(PICTURES);
    int picture = s->picture, k = 1;
    if (!s->shown || picture == -1) { MODE(b, HIDDEN); return; }     /* as Sony's plain picture does */
    if (n) {                                                 /* the level Sony chose, from its picture: large or small, without the plug */
        while (k < 6 && picture != pictures[k] && picture != pictures[12 + k]) k++;
        if (k < 6) picture = pictures[12 + k];
        else n = 0;
    }
    stand(b, n != 0);
    MODE(b, SHOWN);
    s->size = n != 0;
    ((picture_t)AT(DRAW_PICTURE))(b, 0, -1, 0);
    ((picture_t)AT(DRAW_PICTURE))(b, 1, picture, 1);
    ((picture_t)AT(DRAW_NUMBER))(b, 2, n, n != 0);
    s->size = size;
}
