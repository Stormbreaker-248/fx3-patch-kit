# Disable SD card speed-class gate (`cardspeed-off`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

**Warning: disabling the SD card speed-class check lets you select recording modes faster than the inserted card can sustain, which can drop frames or stop a recording and lose the clip.**

Disables the SD card media-rate inhibit checks in `appFw.so` so high-bitrate movie recording modes stay selectable even when the inserted SD card does not pass the camera's speed-class check.

**How to use it:** Warning: a card slower than the chosen format can drop frames or stop the recording and lose the clip. High-bitrate movie modes stay selectable whatever the SD card's speed class is. The camera also no longer holds a new recording back while it is still writing the last one: wait until the card light is off before you record again. Record a short test clip on your card and play it on a computer first.

## How it works

In `appFw.so`, `mpr::GetMovieRecStatus` passes its bitmask into a 14-instruction mapper (`inhibit_map`):

1. Bit `0x400` indicates an unavailable mode/setting and returns `1`.
2. Bits `0x800`–`0x8000` indicate insufficient SD card transfer speed and return `2`–`6`.

The recipe patches `inhibit_map + 8` to `mov w0, #0; ret` (preserving the `0x400 -> 1` branch at `+0x00..+0x08` while clearing all card-speed returns to `0`), and `nop`s the `ldrb w0, [x21, #0xc]; cmp w0, #0; csel w0, wzr, w6, ne` guard in both the Slot 1 and Slot 2 `GetMovieRecStatus` wrappers so `during_media_writing_inhibit_by_system_and_media_rate` also follows the `inhibit_map` return value instead of latching `w6`.

**That second part does more than the speed check.** By its name, and by the code, that word is also Sony's rule against starting a
recording while the card is still being written to. With the feature on, the rule no longer holds a new recording back for that reason,
which is why the text above says to wait for the card light.

## Status

- **Not yet run on a camera.**
- Every place, guard and round trip is checked against the unpacked firmware of each body (`catalogue.py check --firmware-root`), and
  the card with every feature of a body on it passes the loader's own interpreter (`loader/tests/test_records.py`).
- The whole emulation of the start-up loader has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one is `test`.

## Attribution

By **Maximapple** (`GPL-3.0-only`), from reading each firmware's `appFw.so`. This `appFw.so` patch is separate from the `libmpr.so` card-speed steps in the public kits (`ArcaneLantern/fx30-open-gate-test`, `ArcaneLantern/zve1-open-gate-test#32`) and from `Erlla/sony-a7m4-custom-firmware` (`GPL-3.0`, `methods/14-bypass-media-speed-check`, which also patches `libmpr.so`).
