# Battery display with a third-party battery

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

> **Local change, not part of Arcane Lantern's catalogue.** Based on Arcane Lantern's work. The design `battpct_fx3_v1` is by
> Maximapple, from [fx3-open-gate-test PR #34](https://github.com/ArcaneLantern/fx3-open-gate-test/pull/34) (a port of the ZV-E1
> kit's `battpct_zv_v1`). It was brought into this catalogue as a card feature for one FX3 7.02 on 2026-12-18.

With a battery the camera doesn't count as genuine, it keeps showing the battery percentage and doesn't show the third-party
battery caution message (`0x3c3`). The camera's own checks of the battery are otherwise unchanged: use batteries you trust.

**Version 2 (2026-12-27): the looks of the battery patches over USB, from a card.** The feature now holds everything the *Battery Warning Patch -
Custom Style* writes: `battpct_fx3_v1`, `battpct_gallery_fx3_v1` and `battpct_inside_fx3_v4` as one module, 31 guards and 24 writes. The camera's memory
is byte for byte the same as with that patch, whose v3 look ran on an FX3 over USB on 23 December 2026 and from a card, in RAM, on
27 December 2026: the display was right in stills, movie and playback, but texts in the menu's side pages became small. `battpct_custom_fx3_v2` with
the v4 look puts that right. It ran there the same day, in RAM and from the card for every start, with a third-party battery and no warning.
OEM Style is ready as well (`looks/`), but one catalogue holds one of the two: both write the same places. [`styles.py`](styles.py) makes
either from the patches' own sources, whose pages say what each place does: [ram/README.md](../../../apps/desktop/src-tauri/ram/README.md).

    python catalogue/features/third-party-battery/recipe.py build ILME-FX3/7.02 --firmware <extracted update> --inputs catalogue/features/third-party-battery/looks/ILME-FX3-7.02-oem.json

**What `battpct_fx3_v1`, the first of the three, changes:** six instructions in the camera application (`appFw.so`), four bytes each, in its memory only:

| Record | Place | Stock | Changed to |
|---|---|---|---|
| PCT-using-1 | `0x26c338c`, translator_battery_using::translate | `ldrb w0, [x20, #0x24]` | `mov w0, #0` |
| PCT-sub-1 | `0x26c3628`, translator_battery_sub::translate | `ldrb w1, [x20, #0x24]` | `mov w1, #0` |
| CTN-using | `0x1d29664` | `ldrb w0, [x0]` | `mov w0, #1` |
| CTN-sub | `0x1d296d8` | `ldrb w0, [x0]` | `mov w0, #1` |
| CTN-start-A | `0x2324f24` | `ldrb w22, [x0]` | `mov w22, #1` |
| CTN-start-B | `0x2325380` | `ldrb w26, [x0]` | `mov w26, #1` |

Its own seven guards come first: the ELF header and the 16 bytes before each place's function step. The records are the design's own
(`windows/tools/modding/designs/battpct_fx3_v1.json` in the kit); every guard and every stock word is read back from the camera's own
`appFw.so` each time the recipe runs. No library of the kit's pull request is used: the loader applies the records.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/third-party-battery/recipe.py build ILME-FX3/7.02 --firmware <extracted update> --inputs inputs.json
