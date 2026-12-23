#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work: the FX3 kit's helper
# readcheck.c, and the layout of its build_battpct_fx3.py by Maximapple.
"""The battery patch in playback and in the menus' headers (design battpct_gallery_fx3_v1). Both battery warning patches have it.

Shares no place with battpct_fx3_v1 or battpct_inside_fx3. ILME-FX3 7.02, appFw.so, first segment only.

The shooting screens draw the battery with view_battery. 189 other screens (playback, the clip index, menus) have a plain
picture instead: a view_icon at x 590, 49 wide, first picture 0x200001c. It can show no number. Two places are changed:
  - view::create_screen, where it takes a row's widget kind: such a row, and no other, gets a view_battery (kind 115 of the
    same table of allocators) at x 575, 65 wide, where movie has its own. Both kinds keep their parameters at +0x1b8 of the
    widget, 0x58 bytes long, and the row keeps its own type, so the screens go on as before;
  - the end of the one translator that picks that picture on all of these screens (0x26c2f0c): for a view_battery it writes
    that widget's parameters from the same battery state: Sony's wide frame (size 2), level, plug, percentage. It is shown
    exactly when the picture would have been, and the number not while plugged in, as Sony does elsewhere.
The picture of the battery's slot (x 576) lies under it; Sony shows that one with a battery grip only.

The two routines lie in blocks that only print an assert message, in the constructors of scr7110_0010_presenter and
scr7110_0016_presenter for a fifth kind of screen that does not exist. Each block's first word goes where the block ends.

    build_battpct_gallery_fx3.py <appFw.so> <header to write>
"""
import sys

import build_battpct_inside_fx3 as base
from build_battpct_inside_fx3 import b, ldr_w, mov

DESIGN = "battpct_gallery_fx3_v1"
ROOMS = [(0x210D928, 0x210D9B4, 0x210D8D4), (0x2128D04, 0x2128D90, 0x2128CB0)]
PICTURE, X = 0x200001C, 590  # the row of a header's battery picture
NEW_X, NEW_WIDTH, BATTERY_KIND = 575, 65, 115
LDRSW_KIND = 0xB9800801  # ldrsw x1, [x0, #8]
LDP_X19 = 0xA94153F3  # ldp x19, x20, [sp, #0x10]


def cmp_imm(rn, imm): return 0x7100001F | imm << 10 | rn << 5
def cmp_reg(rn, rm): return 0x6B00001F | rm << 16 | rn << 5
def bne(at, to): return 0x54000001 | base.rel(at, to, 19) << 5
def str_w(rt, rn, off): return 0xB9000000 | (off // 4) << 10 | rn << 5 | rt
def stp_w(rt, rt2, rn, off): return 0x29000000 | (off // 4) << 15 | rt2 << 10 | rn << 5 | rt


def is_battery(at, out):
    """Goes on only when x21 is the parameters of a view_battery (its vtable: GOT 0x47bd098, + 0x10), else to out."""
    pages = (0x47BD000 >> 12) - ((at + 8) >> 12)
    adrp = 0x90000004 | (pages & 3) << 29 | (pages >> 2 & 0x7FFFF) << 5
    return [0xD106E2A2, 0xF9400042, adrp, 0xF9404C84, 0x91004084, 0xEB04005F, bne(at + 24, out)]
    # sub x2, x21, #0x1b8; ldr x2, [x2]; adrp x4; ldr x4, [x4, #0x98]; add x4, x4, #0x10; cmp x2, x4; b.ne


def routines():
    at = {}
    w = [b(ROOMS[0][0], ROOMS[0][2])]
    at["kind"] = s = ROOMS[0][0] + 4
    out = s + 14 * 4
    # x19 is the row, x29 + 0xa0 the parameters the new widget starts with (x at +0x18, width at +0x20).
    w += [ldr_w(5, 19, 0x34), mov(6, PICTURE & 0xFFFF), 0x72A00006 | (PICTURE >> 16) << 5, cmp_reg(5, 6), bne(s + 16, out),
          ldr_w(5, 19, 0x20), cmp_imm(5, X), bne(s + 28, out), mov(5, NEW_X), str_w(5, 29, 0xB8), mov(5, NEW_WIDTH), str_w(5, 29, 0xC0),
          mov(1, BATTERY_KIND), 0xD65F03C0, LDRSW_KIND, 0xD65F03C0]
    first = w
    w = [b(ROOMS[1][0], ROOMS[1][2])]
    at["state"] = s = ROOMS[1][0] + 4
    out = s + 26 * 4
    # x21 is the widget's parameters, x19 the battery's state, w1 the level (0: none); +0x3c still holds the picture.
    w += is_battery(s, out)
    w += [ldr_w(2, 21, 0x3C), 0x3100045F, 0x1A8103E1,  # cmn w2, #1; csel w1, wzr, w1, eq: no picture, no level
          ldr_w(2, 19, 0x10), cmp_imm(2, 1), 0x1A9F17E2,  # cset w2, eq: plugged in
          stp_w(1, 2, 21, 0x34), str_w(31, 21, 0x30),  # level, plug; no slot number
          mov(4, 2), stp_w(31, 4, 21, 0x3C),  # the pictures' table, number mode 2
          ldr_w(0, 19, 0x20), stp_w(4, 0, 21, 0x44),  # size 2, percentage
          cmp_imm(1, 0), 0x1A9F07E4,  # cset w4, ne: the whole display
          cmp_imm(0, 0), 0x1A9FC080, 0x0A220000,  # csel w0, w4, wzr, gt; bic w0, w0, w2: the number
          0x2A004080, str_w(0, 21, 0x4C),  # orr w0, w4, w0, lsl #16
          LDP_X19, 0xD65F03C0]
    assert len(w) == 1 + 28 and ROOMS[1][0] + 4 + 4 * (len(w) - 3) == out
    for r, (start, stop, _) in zip((first, w), ROOMS):
        if start + 4 * len(r) > stop:
            raise SystemExit("the routines do not fit")
    return [first, w], at


CALLS = [
    (0x1726664, LDRSW_KIND, "kind", "a new widget's kind"),
    (0x26C3010, LDP_X19, "state", "the battery state for it"),
]
GUARDS = [
    (0x0, "ELF header"),
    (0x1726668, "view::create_screen: the table of allocators"),
    (0x1727200, "s_allocate_battery"),
    (0x1734604, "view_battery: its parameters"),
    (0x17346E4, "view_battery: constructor"),
    (0x1734720, "view_battery: its vtable"),
    (0x1734A74, "view_battery: draw function"),
    (0x26C2F0C, "the header picture's translator: start"),
    (0x26C2FC8, "the header picture's translator: the picture"),
    (0x26C2FF8, "the header picture's translator: before its end"),
    (0x210D8D4, "scr7110_0010: where the first room goes on"),
    (0x2128CB0, "scr7110_0016: where the second room goes on"),
    (0x319AFA0, "the header picture's table"),
    (0x2FC9060 + 24 * 4, "icon table, size 2 without a plug"),
    (0x2FC9060 + 30 * 4, "icon table, size 2 with a plug"),
]


def entries(raw): return base.entries_of(raw, routines(), ROOMS, CALLS, GUARDS)
def header(raw): return base.header_of(entries(raw), DESIGN, "build_battpct_gallery_fx3.py")


if __name__ == "__main__":
    base.main(header, __doc__)
