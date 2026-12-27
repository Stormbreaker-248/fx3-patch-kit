# SD card speed check off, not finished (`cardspeed-off`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

**Not finished: leave it off for now. It takes away the camera's warning about a card that is too slow, but the recording then stops at once and leaves no file.**

Clears the marks of the SD card speed check in `appFw.so`, so that movie formats with a high bit rate can be chosen although the card is too slow for them. The recorder has a check of its own, which this does not reach (below).

**How to use it:** Not finished: leave it off for now. On a card that is too slow for a format, the camera lets you choose the format, but the recording stops as soon as it starts and leaves no file (seen on an A6700). The camera checks the card a second time when a recording starts, and this feature does not reach that check yet. Use a card of the speed the camera asks for. With it on, the camera also no longer holds a new recording back while it is still writing the last one: wait until the card light is off before you record again.

## How it works

In `appFw.so`, `mpr::GetMovieRecStatus` passes its bitmask into a 14-instruction mapper (`inhibit_map`):

1. Bit `0x400` indicates an unavailable mode/setting and returns `1`.
2. Bits `0x800`–`0x8000` indicate insufficient SD card transfer speed and return `2`–`6`.

The recipe patches `inhibit_map + 8` to `mov w0, #0; ret` (preserving the `0x400 -> 1` branch at `+0x00..+0x08` while clearing all card-speed returns to `0`), and `nop`s the `ldrb w0, [x21, #0xc]; cmp w0, #0; csel w0, wzr, w6, ne` guard in both the Slot 1 and Slot 2 `GetMovieRecStatus` wrappers so `during_media_writing_inhibit_by_system_and_media_rate` also follows the `inhibit_map` return value instead of latching `w6`.

**That second part does more than the speed check.** By its name, and by the code, that word is also Sony's rule against starting a
recording while the card is still being written to. With the feature on, the rule no longer holds a new recording back for that reason,
which is why the text above says to wait for the card light.

## Why the recording stops

The camera looks at the card's speed in two places. The recorder (`libmpr.so`) keeps a status word for each card slot. When the card is below the class of the
chosen format, its own check (`RateCheck::GetMediaTransferRateInh`) gives one of the marks `0x800` to `0x8000`, and the recorder adds it to that word. The camera
application turns the word into the greyed-out format and the warning, and that is what this feature changes. But when a recording starts, `mpr::RecStart` looks for
a slot whose word is 0 (`mpr::GetStartSlotId`). With a mark in the word there is none, and it ends before a file is made.

- **Read and run in an emulator:** Sony's own function that answers for a slot, from the `libmpr.so` of 15 bodies. With the word 0 it says yes, with any of the
  five marks no. The FX6's recorder is built differently (it calls the speed check at four places, one of them the start of a recording), and the test gave no clean yes there.
- **The same A6700 shows the difference.** Its owner had recorded XAVC S-I 4K for ten minutes on a V60 card over USB, with Maximapple's `cardspeed400`
  (a6700-open-gate-test, pull request 27). That step changes the check inside `libmpr.so`, so the mark is never made. Maximapple's step for the ZV-E1 works the
  same way (zve1-open-gate-test, pull request 32).
- **What is missing:** a card for the start-up loader can change `appFw.so` only. The change in `libmpr.so` needs a small routine of its own that runs in the
  camera application, as the Open Gate item has one. It is not written yet.

## Status

- **Run on one camera, and it does not do its job there:** antodellarte's A6700 on PAL, in a try in RAM on 26 December 2026 (issue 41). The warning was gone
  and XAVC S-I could be chosen. The recording stopped as soon as it had started and left no file, with Open Gate and without.
- Every place, guard and round trip is checked against the unpacked firmware of each body (`catalogue.py check --firmware-root`), and
  the card with every feature of a body on it passes the loader's own interpreter (`loader/tests/test_records.py`).
- The whole emulation of the start-up loader has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one is `test`.

## Attribution

By **Maximapple** (`GPL-3.0-only`), from reading each firmware's `appFw.so`. This `appFw.so` patch is separate from the `libmpr.so` card-speed steps in the public kits (`ArcaneLantern/fx30-open-gate-test`, `ArcaneLantern/zve1-open-gate-test#32`) and from `Erlla/sony-a7m4-custom-firmware` (`GPL-3.0`, `methods/14-bypass-media-speed-check`, which also patches `libmpr.so`).
