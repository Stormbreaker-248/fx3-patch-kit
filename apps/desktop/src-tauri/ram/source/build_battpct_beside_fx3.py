#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work: the FX3 kit's helper
# readcheck.c, and the layout of its build_battpct_fx3.py by Maximapple.
"""The look of Battery Warning Patch - OEM Style in movie, playback and menus (design battpct_beside_fx3_v1).

Goes on top of battpct_fx3_v1 and battpct_gallery_fx3_v1 and shares no place with them or with battpct_inside_fx3, the other
patch's look. ILME-FX3 7.02, appFw.so, first segment only.

In movie Sony draws an empty wide frame with the number in it (view_battery's sizes 2 and 4), at x 575, 65 wide. Stills have
the battery with bars and the number beside it (size 0), but that is 105 wide and would lie on movie's remaining time (up to
x 583). Sony has the same battery smaller, with the number beside it: size 1, 74 wide. Here a display of size 2 or 4 is drawn as size 1,
9 pixels further left, so that it ends at the screen's right edge, and 6 lower, so that it stands in the middle of its row.

The size is changed in the registers only, right after each place where the widget has read it. Nothing is written into the
widget itself. The routines lie in a block that only prints an assert message, in the constructor of scr0135_0004_presenter
for a fifth kind of that screen. The block's first word goes where the block ends.

    build_battpct_beside_fx3.py <appFw.so> <header to write>
"""
import build_battpct_inside_fx3 as base
from build_battpct_inside_fx3 import LEVEL, PLUG, RET, SIZE, b, cbz, ldr_w, ldrsw, mov, sub, tbnz0

DESIGN = "battpct_beside_fx3_v1"
ROOMS = [(0x2129F34, 0x2129FC0, 0x2129EEC)]
LEFT, DOWN = 9, 6
LDR_X0_PLACES = 0xF942AC00  # ldr x0, [x0, #0x558]
ADD_W3_Y = 0x0B020063  # add w3, w3, w2
STP_W1 = 0x291BFC41  # stp w1, wzr, [x2, #0xdc]


def routines():
    at, w = {}, [b(ROOMS[0][0], ROOMS[0][2])]

    def here(): return ROOMS[0][0] + 4 * len(w)

    def small(reg):
        """An even size other than 0 becomes 1; then the way back."""
        s = here()
        w.extend([cbz(reg, s, s + 12), tbnz0(reg, s + 4, s + 12), mov(reg, 1), RET])
        return s
    at["place"] = here()
    w.append(LDR_X0_PLACES)
    x1 = small(1)
    at["part"] = here()
    w += [mov(2, 5), b(here() + 4, x1)]
    at["style"] = here()
    w.append(STP_W1)
    small(4)
    at["icon"] = here()
    w.append(ldrsw(1, 19, PLUG))
    x0 = small(0)
    at["icon2"] = here()
    w += [ldrsw(1, 19, LEVEL), b(here() + 4, x0)]
    # x19 is the widget, w3 its y so far, w0 the size's own x; w2 is read anew right after.
    at["shift"] = s = here()
    end = s + 24
    w += [ADD_W3_Y, ldr_w(2, 19, SIZE), cbz(2, s + 8, end), tbnz0(2, s + 12, end), 0x11000063 | DOWN << 10, sub(0, LEFT), RET]
    if ROOMS[0][0] + 4 * len(w) > ROOMS[0][1]:
        raise SystemExit("the routines do not fit")
    return [w], at


CALLS = [
    (0x1734668, LDR_X0_PLACES, "place", "the whole display's size"),
    (0x1734690, ADD_W3_Y, "shift", "the whole display's place"),
    (0x17347F8, mov(2, 5), "part", "a picture's size"),
    (0x1734920, mov(2, 5), "part", "the number's size"),
    (0x17349D4, STP_W1, "style", "the number's style"),
    (0x1734ACC, ldrsw(1, 19, PLUG), "icon", "the icon's size"),
    (0x1734B48, ldrsw(1, 19, LEVEL), "icon2", "the icon's size, a battery without a percentage"),
]
GUARDS = [
    (0x0, "ELF header"),
    (0x1734648, "view_battery: place function"),
    (0x1734804, "view_battery: picture function"),
    (0x1734A74, "view_battery: draw function"),
    (0x1734AE0, "view_battery: the icon's picture"),
    (0x2129EEC, "scr0135_0004: where the room goes on"),
    (0x2FC9060 + 12 * 4, "icon table, size 1 without a plug"),
    (0x2FC9060 + 18 * 4, "icon table, size 1 with a plug"),
    (0x2FC8F68, "text tables: placement"),
    (0x2FC8F80, "text tables: style"),
]


def entries(raw): return base.entries_of(raw, routines(), ROOMS, CALLS, GUARDS)
def header(raw): return base.header_of(entries(raw), DESIGN, "build_battpct_beside_fx3.py")


if __name__ == "__main__":
    base.main(header, __doc__)
