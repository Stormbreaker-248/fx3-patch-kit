#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work: the FX3 kit's helper
# readcheck.c, and the layout of its build_battpct_fx3.py by Maximapple.
"""The look of Battery Warning Patch - Custom Style: a smaller percentage inside Sony's own battery frame (design battpct_inside_fx3_v4).

Goes on top of battpct_fx3_v1 and battpct_gallery_fx3_v1 and shares none of their places. ILME-FX3 7.02, appFw.so, first segment only.

view_battery draws one of five sizes. The shooting screen (scr0132_0001) has one display for stills and one of movie's two
layouts, No48_BatteryLevel, size 0 (icon, number beside it), and another for movie's other layout, No1020_BatteryLevel, size 2:
Sony's own wide frame with the number inside. Size 4, on the movie menu screen scr7286_0001, is drawn like size 2. Each place
where the widget reads its size now calls a small routine that answers 2 for 0 and leaves every other size alone; no table and
no picture is changed. So that all of them look the same, every display of an even size also
  - keeps its number while the camera is plugged in (Sony hides it) and then always shows Sony's picture 0x2004350, the wide
    battery with one small stripe and the plug (the empty battery's orange picture stays);
  - has its number's box moved over the frame's free inside (50 wide without a plug, 40 with it), and the number centred in it:
    Sony's wide frame puts the number at the right (text style 0x2066027), and the style before it, 0x2066026, is the centred one
    (lang_cmn.uxc: horizontal alignment 2 and 1);
  - has its number drawn smaller, so that "100%" stays inside: view_string adds height and width to the font attribute it makes
    itself and merges last, for the battery's number only. These are the two fields that setFontSize and its neighbour set.
    The number is known by three fields every text has: the percent text 0x204e189, the style 0x207a01a of Sony's wide frame, and
    the centred alignment, which only this design gives that style. Until v3 a mark in byte 0x20f of view_string said it. Sony's
    code leaves that byte unset in many texts, so whatever stood in the memory before could make a menu's text small, too: seen
    on an FX3 on 27 December 2026.

Playback and the menus' headers have a view_battery of size 2 through battpct_gallery_fx3_v1, so all of this holds there too;
one more place, at the end of their translator, keeps their number while plugged in.

The routines lie in the two blocks of translator_battery_using that only print an assert message, for a plug state that is
neither 0 nor 1 and for a slot kind above 3. The last one lies in such a block of
the constructor of scr7110_0017_presenter, for a fifth kind of that screen. Each block's first word now goes where the block itself ends, so neither can ever
run into them.

Every stock byte is read from the camera's own appFw.so, whose SHA-256 is pinned:
    build_battpct_inside_fx3.py <appFw.so> <header to write>
"""
import hashlib
import struct
import sys

DESIGN = "battpct_inside_fx3_v4"
APPFW_SHA256 = "545c5053a74e04ffbf2bbaaf80f558092dd545ed2298b2395ca547dbba58290f"
# The assert blocks (first word, end) and where each goes on.
ROOMS = [(0x26C33C0, 0x26C344C, 0x26C3500), (0x26C346C, 0x26C34F8, 0x26C33B0), (0x2129628, 0x21296B4, 0x21295D4)]
SIZE, PLUG, LEVEL = 0x1FC, 0x1F0, 0x1EC  # view_battery's fields; its param area starts at +0x1b8
PERCENT, STYLE, CENTRED = 0x204E189, 0x207A01A, 0x2066026  # the number's text, style and alignment: view_string +0x1e8, +0x1fc, +0x204
FONT_H, FONT_W = 19, 13  # Sony's own number in this frame: 24 high, 18 wide
LEFT, LEFT_PLUG = 1, 5  # the number's way to the left, and the further way while plugged

RET = 0xD65F03C0


def rel(at, to, bits): return ((to - at) >> 2) & ((1 << bits) - 1)
def b(at, to, link=False): return (0x94000000 if link else 0x14000000) | rel(at, to, 26)
def ldrsw(rt, rn, off): return 0xB9800000 | (off // 4) << 10 | rn << 5 | rt
def ldr_w(rt, rn, off): return 0xB9400000 | (off // 4) << 10 | rn << 5 | rt
def cbz(rt, at, to): return 0x34000000 | rel(at, to, 19) << 5 | rt
def cbnz(rt, at, to): return 0x35000000 | rel(at, to, 19) << 5 | rt
def tbnz0(rt, at, to): return 0x37000000 | rel(at, to, 14) << 5 | rt  # taken for an odd number
def mov(rt, imm): return 0x52800000 | imm << 5 | rt
def sub(rd, imm): return 0x51000000 | imm << 10 | rd << 5 | rd


CSET_W0_EQ = 0x1A9F17E0
LDR_W6_RECT = 0xB8616A86  # ldr w6, [x20, x1]
LDR_W1_PLACE = 0xB8647821  # ldr w1, [x1, x4, lsl #2]
LDR_X0_ATTR = 0xF9406BA0  # ldr x0, [x29, #0xd0]


def routines():
    """The words of each room, and the place each call goes to."""
    at, rooms = {}, []

    def room(k):
        w = [b(ROOMS[k][0], ROOMS[k][2])]
        rooms.append(w)
        return w, lambda: ROOMS[k][0] + 4 * len(w)
    w, here = room(0)

    def size(name, reg, base):
        at[name] = here()
        w.append(ldrsw(reg, base, SIZE))
        w.append(cbnz(reg, here(), here() + 8))
        w.append(mov(reg, 2))
        w.append(RET)
    size("x1_19", 1, 19)
    at["x1_20"] = here()
    w.append(ldrsw(1, 20, SIZE))
    w.append(b(here(), at["x1_19"] + 4))
    size("x4_19", 4, 19)
    size("x0_19", 0, 19)
    # The icon's level: at most 2 for a plugged even size display, whose picture in that row is 0x2004350.
    at["level"] = s = here()
    end = s + 32
    w += [ldrsw(4, 19, LEVEL), ldr_w(5, 19, SIZE), tbnz0(5, s + 8, end), ldr_w(5, 19, PLUG), cbz(5, s + 16, end),
          mov(5, 2), 0x6B05009F, 0x1A85B084, RET]  # cmp w4, w5; csel w4, w4, w5, lt
    # Whether the number is shown: as stock (not while plugged), but always for an even size display. x19 is the param area.
    at["number"] = s = here()
    w += [CSET_W0_EQ, ldr_w(1, 19, SIZE - 0x1B8), tbnz0(1, s + 8, s + 16), mov(0, 1), RET]
    # The number's alignment: the frame's own style, and for an even size display the centred one before it.
    at["centre"] = s = here()
    w += [LDR_W1_PLACE, ldr_w(2, 19, SIZE), tbnz0(2, s + 8, s + 16), sub(1, 1), RET]
    w, here = room(1)
    # The number's left edge.
    at["left"] = s = here()
    end = s + 28
    w += [LDR_W6_RECT, ldr_w(5, 19, SIZE), tbnz0(5, s + 8, end), sub(6, LEFT), ldr_w(5, 19, PLUG), cbz(5, s + 20, end),
          sub(6, LEFT_PLUG), RET]
    # The font of the battery's number: height and width, and the two flags that say they are given. x1 and x2 are free there.
    at["font"] = s = here()
    end = s + 21 * 4
    w.append(LDR_X0_ATTR)
    for field, value in ((0x1E8, PERCENT), (0x1FC, STYLE), (0x204, CENTRED)):
        w += [ldr_w(1, 19, field), mov(2, value & 0xFFFF), 0x72A00002 | value >> 16 << 5, 0x6B02003F]  # movk w2, lsl #16; cmp w1, w2
        w.append(0x54000001 | rel(here(), end, 19) << 5)  # b.ne end
    w += [0x79400001, 0x321F0421, 0x79000001, mov(1, FONT_W << 8 | FONT_H), 0x79000401, RET]
    # ldrh w1, [x0]; orr w1, w1, #6; strh w1, [x0]; mov; strh w1, [x0, #2]
    # Playback and menus: the number while plugged in too, wherever the display shows and the percentage is known.
    from build_battpct_gallery_fx3 import is_battery
    w, here = room(2)
    at["keep"] = s = here()
    end = s + 48
    w += is_battery(s, end)
    w += [ldr_w(2, 21, 0x48), 0x7100005F, 0x5400004D | 1 << 5, 0x394132A2, 0x39013AA2, 0xA9425BF5, RET]
    # cmp w2, #0; b.le end; ldrb w2, [x21, #0x4c]; strb w2, [x21, #0x4e]; end: ldp x21, x22, [sp, #0x20]
    for r, (start, stop, _) in zip(rooms, ROOMS):
        if start + 4 * len(r) > stop:
            raise SystemExit("the routines do not fit")
    return rooms, at


# place, the stock instruction it must hold, the routine
CALLS = [
    (0x1734664, ldrsw(1, 19, SIZE), "x1_19", "the whole display's place and size"),
    (0x17347F4, ldrsw(1, 20, SIZE), "x1_20", "a picture's place and size"),
    (0x173491C, ldrsw(1, 19, SIZE), "x1_19", "the number's place and size"),
    (0x1734948, LDR_W6_RECT, "left", "the number's left edge"),
    (0x17349D0, ldrsw(4, 19, SIZE), "x4_19", "the number's style"),
    (0x1734A24, LDR_W1_PLACE, "centre", "the number's alignment"),
    (0x1734AA8, ldrsw(0, 19, SIZE), "x0_19", "the icon's picture"),
    (0x1734AD4, ldrsw(4, 19, LEVEL), "level", "the icon's level"),
    (0x26C33A4, CSET_W0_EQ, "number", "the number while plugged"),
    (0x1778468, LDR_X0_ATTR, "font", "the number's font"),
    (0x26C3014, 0xA9425BF5, "keep", "playback's number while plugged"),
]
GUARDS = [
    (0x0, "ELF header"),
    (0x1734648, "view_battery: place function"),
    (0x1734804, "view_battery: picture function"),
    (0x1734A74, "view_battery: draw function"),
    (0x1778454, "view_string: the font attribute"),
    (0x26C33B0, "translator_battery_using: before the first room"),
    (0x26C344C, "translator_battery_using: between the rooms"),
    (0x26C3500, "translator_battery_using: after the second room"),
    (0x26C3018, "the header picture's translator: its end"),
    (0x21295D4, "scr7110_0017: where the third room goes on"),
    (0x2FC9060 + 24 * 4, "icon table, size 2 without a plug"),
    (0x2FC9060 + 30 * 4, "icon table, size 2 with a plug"),
    (0x2FC8F68, "text tables: placement"),
    (0x2FC8F80, "text tables: style"),
]


def entries_of(raw, made, room_list, calls, guard_list):
    if hashlib.sha256(raw).hexdigest() != APPFW_SHA256:
        raise SystemExit("this is not the appFw.so of the ILME-FX3 7.02")
    rooms, at = made
    # Written in this order and put back in the reverse one: a call is there only while its routine is.
    sites = []
    for words, (start, _, _) in zip(rooms, room_list):
        new = struct.pack(f"<{len(words)}I", *words)
        sites += [(start + o, raw[start + o:start + o + len(new[o:o + 16])], new[o:o + 16], "routines") for o in range(0, len(new), 16)]
    for place, stock, name, note in calls:
        if raw[place:place + 4] != struct.pack("<I", stock):
            raise SystemExit(f"{place:#x} does not hold the instruction this patch replaces")
        sites.append((place, raw[place:place + 4], struct.pack("<I", b(place, at[name], True)), note))
    guards = [(g, raw[g:g + 16], note) for g, note in guard_list]
    taken = sorted([(s[0], s[0] + len(s[1])) for s in sites] + [(g, g + 16) for g, _, _ in guards])
    if any(x[1] > y[0] for x, y in zip(taken, taken[1:])):
        raise SystemExit("two entries overlap")
    return guards, sites


def header_of(made, name, maker):
    guards, sites = made
    c = lambda d: "{ " + ", ".join(f"0x{x:02x}" for x in d.ljust(16, b"\0")) + " }"
    rows = [f"    {{ {g:#x}, 16, 0, {c(d)}, {c(b'')} }}, /* {n} */" for g, d, n in guards]
    rows += [f"    {{ {o:#x}, {len(s)}, 1, {c(s)}, {c(n)} }}, /* {t} */" for o, s, n, t in sites]
    return "\n".join([
        "/* SPDX-License-Identifier: GPL-3.0-only */",
        f"/* Made by {maker} from the camera's own appFw.so. Do not edit. */",
        f'#define PB_DESIGN "{name}"', '#define PB_LIB "appFw.so"', f"#define PB_N_S0 {len(rows)}",
        "#define PB_N_DS 0", "#define PB_N_PTR 0", "#define PB_N_TREE 0", "#define PB_BLOCK_BYTES 0", "#define PB_MAX 64",
        "static const struct pb_site pb_s0[PB_N_S0] = {", *rows, "};",
        "static const struct pb_site pb_ds[1] = { { 0 } };", "static const u32 pb_ds_foff[1] = { 0 };",
        "static const struct pb_ptr pb_ptr[1] = { { 0 } };", "static const struct pb_treev pb_trees[1] = { { 0 } };",
        "static const u8 pb_block[1] = { 0 };", ""])


def entries(raw): return entries_of(raw, routines(), ROOMS, CALLS, GUARDS)
def header(raw): return header_of(entries(raw), DESIGN, "build_battpct_inside_fx3.py")


def main(make, usage):
    if len(sys.argv) != 3:
        raise SystemExit(usage)
    with open(sys.argv[1], "rb") as f:
        text = make(f.read())
    with open(sys.argv[2], "w", encoding="utf8", newline="\n") as f:
        f.write(text)


if __name__ == "__main__":
    main(header, __doc__)
