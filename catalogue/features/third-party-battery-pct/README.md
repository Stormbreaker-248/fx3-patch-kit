# Third-party battery percentage display (`third-party-battery-pct`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

> **Local change in the FX3 Patch Kit (2026-12-26):** this repository leaves this feature out for the ILME-FX3 only. Its own card feature
> `third-party-battery` writes the same places, and one catalogue can not hold both for a body. The other bodies are as Arcane Lantern has them.

Shows the percentage that a third-party NP-FZ100 battery reports, on **15/16** unpacked firmwares. On the FX3, FX3A and FX30 it shows on every screen that has a battery: playback and the menus too.

**Scope:** percentage display only. This feature does **not** disable, bypass, or silence any non-InfoLITHIUM battery caution popups, authentication setters, charging protection, temperature protection, or low-voltage shutdown protection. The contributions this is made from also silenced Sony's battery caution; that part was left out both times, and there is no option for it. Every changed place was looked at on all 15 bodies: each belongs to the code that prepares or draws a screen, none to the caution or charging code.

**How to use it:** Use a third-party NP-FZ100 battery that reports its charge over its contacts. The shooting screens then show the percentage the battery reports, which the camera otherwise hides. On the FX3, FX3A and FX30 playback and the menus show it too, as Sony's small battery with its bars and the number beside it. While they are powered over USB these three show no number, with any battery, so check it with the cable out. A battery that reports nothing gets no number. With a Sony battery everything looks as before. Sony's battery warning stays: it still comes, and you still confirm it.

## How it works

Each profile changes the places where the functions `translator_battery_using`, `translator_battery_sub` and (where present) `translator_battery_total_amount` ask whether the battery is not Sony's, before they show its number. The `ldrb` that reads the answer becomes `mov wD, #0`, so the percentage the battery reports is shown. The answer itself, which the rest of the camera reads, is not changed.

| Variant | Sites | Bodies |
|---|---|---|
| `pct_12` (default) | 12 (`#0x1a0`, `#0x48`, `#0xb0`) | `ILCE-1M2/4.00`, `ILCE-7CM2/2.01`, `ILCE-7CR/2.01`, `ILCE-7M4/6.02`, `ILCE-7RM5/4.00`, `ILCE-7SM3/5.01`, `ILME-FX2/1.01`, `ZV-E1/2.02`, `ZV-E10M2/1.02` |
| `pct_12_48` | 12 (`#0x48`, `#0xb0`) | `ILCE-1/4.00`, `ILCE-9M3/4.00` |
| `pct_10` | 10 (`#0x24`, `#0x50`) | `ILCE-6700/2.00` |
| `pct_3_screens` | 3 (`#0x24`, `#0x24`, `#0x30`; no `total_amount` translator), two pointers and a block of 912 bytes: the next section | `ILME-FX3/7.02`, `ILME-FX3A/2.02`, `ILME-FX30/6.01` |
| `pct_2` | the first two sites of `pct_3_screens` alone | none now: the first form of those three bodies |

A battery that cannot report percentage over its contacts does not gain fabricated telemetry.

## On every screen: FX3, FX3A and FX30

| Where | A third-party battery on Sony's own camera | With this feature |
|---|---|---|
| the movie layout with the wide battery (`No1020_BatteryLevel`) and the Home screen (`scr7286_0001`) | a wide, empty frame | Sony's small battery with its bars, and the number beside it |
| the other shooting screens | the battery, no number | the number, exactly where a Sony battery has it |
| playback, the clip index, the menus, network and other screens: 193 of them | a plain picture of a battery with its bars | Sony's small battery with its bars, and the number beside it |
| 11 screens that show the percentage as text | no text | the text, where a Sony battery has it |
| the battery in the list of shooting settings | a wide, empty frame | the number inside that frame, as with a Sony battery |

The look is Sony's own: the camera has this small battery and its number for another layout and draws both itself. No picture is added.

**Only a third-party battery that has a number to show looks different.** With a Sony battery, with a battery that reports nothing, at 0 %, while
the camera is powered over USB, and where the camera shows slot numbers instead, each of these displays is as Sony draws it.

### What is changed

| Place | What it is in Sony's program | What it becomes |
|---|---|---|
| three words | where the battery in use, the second battery, and the text screens ask whether the battery is not Sony's | the answer read there is "no" |
| one pointer in the table of functions that make a screen's parts | the function that makes a plain picture | `bp_icon` in the block. A picture that stands exactly where those 193 screens have their battery is made as Sony's battery display, which can hold a number. Every other picture goes on to Sony's function |
| one pointer in the battery display's own table of functions | "bring yourself up to date" | `bp_update` in the block. It gives the displays above their small battery and number, by calling Sony's own functions with Sony's own size, picture and place. Every other display goes on to Sony's function |

The block is in the start-up loader's code slot ([docs/extensions/FORMAT.md](../../../docs/extensions/FORMAT.md), section 3.5) and is reached by these two pointers only. It takes no
data slot. Nothing is written over Sony's code but the three words.

**Sony's battery caution is not touched.** The program asks in four places whether the owner has confirmed that the battery is not Sony's: two while the
camera is on, two when it starts. The recipe finds all four in the camera's own file, writes them down (`caution_left_alone`) and refuses to
build when anything it guards or writes would be there.

**How a place is found.** No address is taken on trust. The 16 routines of Sony's this rests on are recognised by their own code: with its
addresses blanked, exactly one place in the file must have the SHA-256 the routine has on the FX3 7.02, where it was read and run in an
emulator. Every address is then read out of those routines and out of the file's own pointers. One changed instruction in one of them, and the
recipe refuses the file. That is also how the FX3A's and the FX30's places were found; no other body has been tried.

### How it is built and checked

`src/battery.c` is the block, one source for all three bodies. `src/battery_screens.py` finds the places, builds the block (zig cc, the ziglang
package 0.13.0) and holds the recipe's checks. The recipe itself needs no compiler: it takes the block from the inputs, and refuses it when
`battery.c` is no longer the source it was built from.

    python catalogue/features/third-party-battery-pct/src/battery_screens.py inputs ILME-FX3/7.02 --firmware <extracted update> --design <name> --out inputs.json
    python catalogue/features/third-party-battery-pct/recipe.py build ILME-FX3/7.02 --firmware <extracted update> --inputs inputs.json
    python catalogue/features/third-party-battery-pct/src/battery_screens.py block
    python catalogue/features/third-party-battery-pct/src/emu_battery.py ILME-FX3/7.02 --firmware <extracted update>

The last one runs the body's own display code (appFw.so) in an emulator, as Sony made it and with this feature's records applied as the loader
applies them, and compares what is on the screen:

- all 193 screens with a plain battery picture, made by Sony's own function, in every state of the battery: the percentage from none to 100, Sony's
  or not, powered over USB or not, slot numbers or not, the header's small and hidden forms. The rest of each screen must be the same. 167 of
  them can also be refreshed whole by Sony's own function, with the same result;
- all 10 battery displays of Sony's own in every size and number mode, the 11 text screens, and the list of shooting settings. With a Sony
  battery the 10 displays make exactly the calls they make without the feature; with the new look every part of a display is as in Sony's own
  small one;
- one display through hundreds of changes of battery against a new one in each state, and the change arriving while a screen is on;
- Sony's battery caution before and after, on and at the start: byte for byte the same code, the same question, the same dialog;
- wrong changes, 20 of them, each of which the comparison must notice.

**What that does not show:** the pictures and texts themselves are not drawn, only which one is shown, where and how large; the widget library is
stood in for; and which screen the camera brings up when is not run. So a small overlap with a neighbour would show on a camera only. Two things
were read in the program, not run: all 204 kinds of screen that show the header's battery ask to be told of a new percentage, so an open
screen renews its number; and none of them touches that display's settings but through the one function that is run here.

### What to look at on a camera

With a third-party battery and no USB cable: a movie and a stills screen, then playback, the clip index and a menu page. Each should show the
same percentage. See whether the number touches anything beside it, and whether it counts down while a screen stays open. Plug in USB power:
the number goes, as with a Sony battery. Put a Sony battery in: everything is as before. Sony's warning about the battery must still come.

## Omitted / N/A (1/16)

- **`ILME-FX6/6.02`:** lacks `translator_battery_using`, `translator_battery_sub`, and `translator_battery_total_amount` (BP-U cinema battery platform).

Not on the other 12 bodies: the block and its two pointers. Whether playback and the menus lack the number there was not looked at.

## Status

- **The form the FX3, FX3A and FX30 have here has run in an emulator only.** No camera has run it yet.
- **What ran on a camera is another, larger set:** on 23 December 2026 Stormbreaker-248's FX3 (7.02) ran Maximapple's and their own changes
  over USB (issue 29): the percentage in stills, movie, playback and the menus, with Sony's small battery and the number beside it, counting
  down as it should. That set holds two of the three words here and the same idea for the screens, but its code is written over some of
  Sony's error routines, it gives a Sony battery the new look too, and it answers Sony's battery caution. So it is a proof of the idea and no
  result for this feature. In the emulator used here that set shows the same small battery and the same number in the same sizes, one pixel
  further to the right and five higher. The third word (the text screens) and four of the 193 screens were not in that set.
- **The first form, the two words alone, has run on one FX30** (6.01), in a try in RAM on 24 December 2026: the "battery indicators" work, in
  the tester's words (issue 34). Such a try counts for the start-up loader only, so it makes no run record here.
- Every place, guard and round trip is checked against the unpacked firmware of each body (`catalogue.py check --firmware-root`), and
  the card with every feature of a body on it passes the loader's own interpreter (`loader/tests/test_records.py`).
- The whole emulation of the start-up loader has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one for its present design is `test`.

## Attribution

- Battery-percentage display patch mechanism: **Erlla**, [`Erlla/sony-a7m4-custom-firmware`](https://github.com/Erlla/sony-a7m4-custom-firmware) (`methods/04-third-party-battery`, `GPL-3.0`).
- Cross-body `appFw.so` recipe and 15-body ports: **Maximapple** (`GPL-3.0-only`). Companion open kit PRs: `ArcaneLantern/zve1-open-gate-test#55`, `ArcaneLantern/a7iv-open-gate-test#27`, `ArcaneLantern/a7siii-open-gate-test#23`, `ArcaneLantern/fx30-open-gate-test#43`.
- The display on every screen: **Stormbreaker-248**, [`Stormbreaker-248/fx3-patch-kit`](https://github.com/Stormbreaker-248/fx3-patch-kit)
  (`GPL-3.0`; `build_battpct_gallery_fx3.py`, `build_battpct_beside_fx3.py`, issue 29 of this repository). They found that playback and the
  menus show a plain picture, that Sony's battery display can stand in its place, and the look with the small battery and the number beside
  it, and ran both on their FX3. The block here is Arcane Lantern's own code for the same idea.
