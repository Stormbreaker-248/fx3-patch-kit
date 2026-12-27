# Tweaks page with battery switch

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).
Local addition of the FX3 Patch Kit, based on Arcane Lantern's work; not in their catalogue. ILME-FX3 7.02 only.

A page of its own in the camera's Shooting tab:

| Tweaks › | Item | Choices |
|---|---|---|
| Sensor | Open Gate Settings | Off, 4K 3:2, 4.2K 3:2: the item of [open-gate-menu](../open-gate-menu/README.md), when it is on the card too |
| Battery Management | Third Battery Patch | Off, OEM Style, CUSTOM Style |

**How to use it:** MENU, Shooting tab, Tweaks. Battery Management › Third Battery Patch: Off is the camera as Sony made it, with its warning; OEM Style shows the percentage beside a small battery, CUSTOM Style inside it. It starts with CUSTOM Style after each battery change. Sensor holds the Open Gate item when that is on the card too.

- **Off** is the camera as Sony made it, with its warning for a third-party battery.
- **OEM Style** shows Sony's small battery with the percentage beside it, **CUSTOM Style** the percentage inside the battery. Both skip the warning.
- The camera starts with CUSTOM Style. The power switch keeps a choice, a battery change brings CUSTOM Style back.
- A battery that is on the screen while you choose changes with the next screen.

It takes the place of [third-party-battery](../third-party-battery/README.md) on the FX3: both write the same places, so a card holds one of them.

**State: works on one FX3** (7.02, PAL, third-party battery, 27 December 2026), in a try in RAM and from the card for every start, together with
`ogmenu_pal_fx3_v8n`. The first version, `tweaks_fx3_v1`, restarted the camera when *Sensor* was opened: its page records were copied from a page of
Sony's that chooses its screen by a function, and that address was not right in memory. The builder now refuses any address of the file.

## How it works

Sony's table of the main menu has a group of two entries in the Shooting tab (number 4, leaves 208 and 209) that the FX3 never shows. The block
(`src/tweaks.c`) gives it a title and makes the two entries sub-pages. The battery item takes over a hidden leaf with three rows (482), as the
Open Gate item does with another. The Open Gate item is moved here from the end of Movie Settings; its own code is not changed.

The routines of both looks lie in the program from the start. A choice changes only the single instructions that call them, 25 places, each checked before
and read back after; if one write fails, all are put back. One call stays with Off: it feeds a battery that is on the screen already.

## Checks

`src/emu_tweaks.py` runs the block and Sony's own menu code from the camera's `appFw.so`: 117 cases, 0 failed. Sony's code lists the page and its
sub-pages, everything else in the menu stays as it was, with the Open Gate module and without, in stills and movie; every way between the three choices;
Off gives Sony's instructions back; every write that can fail; every function of Sony's menu table with the new
entries' numbers, which finds the fault of v1.

    python catalogue/features/tweaks-menu/src/tweaksmenu.py build --firmware DIR --out inputs.json
    python catalogue/features/tweaks-menu/recipe.py build ILME-FX3/7.02 --firmware DIR --inputs inputs.json
    python catalogue/features/tweaks-menu/src/emu_tweaks.py --firmware DIR
