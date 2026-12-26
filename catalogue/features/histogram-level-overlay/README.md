# Level on the histogram screen (`histogram-level-overlay`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

The DISP button goes through the camera's shooting screens. One of them has the level, another the histogram, and none has both. This
feature puts the camera's own level on the histogram screen as well.

**How to use it:** Press DISP until the histogram shows: the camera's level is now on that screen too, in the viewfinder and on the rear screen. If the histogram screen never comes, switch it on first in the camera's menu, under DISP (Screen Disp) Set. Right after a battery change the level may be missing there: press DISP until you are round again. It is there as long as this feature is on the card; there is no switch for it in the camera. The other screens, your settings, pictures and clips stay as they are.

It is for twelve cameras: A1, A1 II, A6700, A7 IV, A7C II, A7CR, A7R V, A7S III, A9 III, FX2, ZV-E1 and ZV-E10 II. The ZV-E1 and ZV-E10 II
have no viewfinder, so there you see it on the rear screen only. The FX3, FX3A, FX30 and FX6 are left out: their program has no such tables
(see below).

## How it works

The camera application (`appFw.so`) builds the shooting display from a list of parts, one list for the viewfinder and one for the rear
screen. Beside each list it keeps a table: a row for each part, and in it a byte for each screen of the DISP button, 1 for "shown". The
level's row begins `00 00 01 00`: hidden with all information and with none, shown on the level's own screen, hidden on the histogram's.

The change is that fourth byte, from 00 to 01, once in each table. Two bytes in all, and none of them is code. Nothing is saved in the
camera.

- The recipe finds the level's row by Sony's own names. The names of the parts stand in the file in the order of the rows, and one pointer in
  the file leads to the start of each table. If the names, the pointer, the histogram's row and the rows around the level do not all agree, it
  refuses.
- It guards the start of the file and the rest of both rows.
- The A7 IV, A7C II, A7CR, A7R V, A7S III and FX2 have more screens than these four, one more in the viewfinder and four on the rear screen.
  On those Sony's own tables show the level and the histogram together.

## What the emulation shows, and what it does not

`src/emu_level.py` runs Sony's own functions that read the two tables, from each body's own `appFw.so`, with the stock bytes and with the
change: every way through them, 2,568 cases on the twelve bodies. In every case:

- the level is shown wherever the stock camera shows it, and wherever it shows the histogram, and nowhere else;
- every other part of the display (278 to 585 in each list) is shown exactly as before.

Wrong forms of the change (a byte left out, another screen, another part's row) are noticed, 48 of 48 on three of the bodies.

What it does not show: the picture itself. The camera asks three more things before it shows a part, among them the exposure mode; they do
not ask about the DISP screen, as read on the A7 IV. So the level should come on the histogram screen in the modes in which the camera has it
on its own screen. **Whether it follows the camera there as it does on its own screen, nobody has told us yet. If yours stands still on the
histogram screen, please [report it](../../../README.md#reporting), and do not trust it there.**

    python catalogue/features/histogram-level-overlay/src/emu_level.py --firmware-root <folder with the extracted updates>

It needs the Python package `unicorn`. The catalogue's own check and tests do not need it and do not run it.

## Status

- **Not yet run on a camera in this form.** The same idea with a switch in the camera's menu ran on an A7 IV with Erlla's custom firmware; a
  picture there shows the level and the histogram together.
- The whole emulation of the start-up loader has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one is `test`.

## Attribution

By **Maximapple** (`GPL-3.0-only`): the recipe, the two rows on all twelve bodies, and their test. The idea is the *Level on Histogram* switch
of [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware) (method 20, GPL-3.0), which was ported there from
[Hearts-Ace/sony-a7r5-custom-firmware](https://github.com/Hearts-Ace/sony-a7r5-custom-firmware). Those change the camera's code; this one
changes its tables, and has no code of theirs. The proof by Sony's names (`views` in the recipe), the emulation and this text are by Arcane
Lantern.
