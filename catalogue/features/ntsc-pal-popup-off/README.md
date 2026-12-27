# Skip the NTSC/PAL start message (`ntsc-pal-popup-off`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Some cameras have an NTSC/PAL Selector in their menu. When it is not on the usual system of the camera's region, the camera shows the
message **Running on NTSC.** or **Running on PAL.** while it starts. It only tells you which system is set. It is no warning about the
battery, heat or the card. This feature leaves the message out where it can. That is not at every start: see the table.

**How to use it:** Nothing to set. It is for a camera whose NTSC/PAL Selector is not on the usual system of its region: that camera shows Running on NTSC or Running on PAL when it starts. The first switch-on after a battery change still shows it, because it comes before the card's changes are in place. At a normal switch-on later, Sony's own code leaves it out by itself, as far as we can read, so you will often see no difference. What this takes away is the message coming again, for example when you switch the camera off and straight on again soon after a battery change. NTSC/PAL, your settings and your recordings stay as they are.

## When the message comes, and when it is left out

This is for a camera whose selector is not on its region's usual system. On any other camera there is no message, and nothing to leave out.

| You switch the camera on | Without this feature | With it |
|---|---|---|
| for the first time after a battery change | the message comes | **the message still comes**, before the start-up loader has put the card's changes in place |
| later, after a normal switch-off with the power switch | no message: the camera only slept, and then Sony's own code does not ask for it | the same |
| straight after you switched it off, so soon that it did not go to sleep, and it has not slept since the battery change | the message comes again | no message |
| after a battery change, and the camera first asks you for something, such as the date and time | the message comes after that | no message, if the card's changes are in place by then |

So on most days this feature has nothing to do. **The table is read from the camera's own code. Nobody has watched it on a camera yet.**
If your camera shows the message at every normal switch-on, please [report it](../../../README.md#reporting): then the second line is wrong,
and this feature does more than we say here.

It does not touch NTSC/PAL itself, the selector, any other setting, or what you record, and it saves nothing in the camera. Without the
message, the NTSC/PAL Selector in the menu still tells you which system the camera is on.

## How it works

`rep_boot_controller::init` in the camera application (`appFw.so`) chooses the first screens at each start. The message is a second screen on
top of the first one. Two places in the function can ask for it, one for each of two kinds of start (Sony's start key 0, and start keys 1
to 3). Each of them can ask for either message: the recipe's names for them, `ntsc_cbz` and `pal_cbz`, do not mean one for NTSC and one for
PAL.

At each place Sony's code tests a word that is 0 while the camera is already taking a picture (`cbz w20` or `cbz w21`). Then it leaves the
message out and goes on. The change turns this test into a plain jump (`b`) to the same address, so the message is always left out in Sony's
own way. That is all it writes: two instructions of four bytes.

- The recipe takes a place only when Sony's instructions around it are the expected ones. It guards the start of the file, and the 16 bytes
  before and after each place.
- Sony's code has a few more notices for this moment. On the A7 IV they are: the camera's controls are locked, an accessory is not supported,
  an offer to run pixel mapping, and one screen we have not named. When the NTSC/PAL message is due, Sony's code shows that message and none
  of these. With this feature none of them comes either, so nothing goes missing but the message.
- One exception: at the first place (start key 0) the notice that the controls are locked can come where the message was, as in Sony's own way
  of leaving the message out. The A6700, FX3, FX3A and FX30 do not do this.
- `ILME-FX6/6.02` is left out: its start function does not have this message.

## What the emulation shows, and what it does not

`src/emu_popup.py` runs Sony's function from each body's own `appFw.so` in an emulator, with the stock bytes and with the change: about 1100
cases per body, with every start key, every type of start, and the other values the function looks at. On all 15 bodies:

- where no message is due, the change makes no difference at all;
- where one is due, the changed function does exactly what Sony's own function does when it leaves the message out by itself: the same calls
  with the same arguments, the same memory written, the same end. The message's own code never runs, and neither message screen is opened;
- with nothing else to show, it opens the same screens and writes the same memory as on a camera whose selector is on the usual system. That
  camera is also asked about the other notices named above (`--list` gives their screen numbers);
- with start keys 1 to 3 (the power switch is key 3), Sony's own code asks for the message only when the camera starts from its stored image,
  as it does after the battery was out, and not when it was only asleep. With start key 0 it asks at any start, with other keys never;
- two controls show that the comparison can fail: the stock bytes when the message is due, and a wrong change.

What it does not show: it is one function, not a camera. The functions it calls are stood in for, and get the same in both runs. When a
camera calls it was read, not run: that the camera notes a sleep as a sleep, on every body; the power switch's key and the quick off and on,
on the A7 IV. We do not know what gives start key 0. That the loader's changes come too late for the first start is our conclusion from the
log of one A7 IV, where they were in place about 6 seconds after the loader began.

    python catalogue/features/ntsc-pal-popup-off/src/emu_popup.py --firmware-root <folder with the extracted updates>

It needs the Python package `unicorn`. The catalogue's own check and tests do not need it and do not run it.

## Status

- **Not yet run on a camera.**
- Every place, guard and round trip is checked against the unpacked firmware of each body (`catalogue.py check --firmware-root`).
- The whole emulation of the start-up loader has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one is `test`.

## Attribution

By **Maximapple** (`GPL-3.0-only`), from reading each firmware's `appFw.so`: the recipe, the places on all 15 bodies, and their test
(pull request 35). The idea started from method 13 of [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware)
(`methods/13-suppress-ntsc-pal-popup`, GPL-3.0), for the A7 IV. The emulator run (`src/emu_popup.py`) and this text are by Arcane Lantern.
