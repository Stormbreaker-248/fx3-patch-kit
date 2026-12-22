# Third-party battery percentage

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

> **Local change, not part of Arcane Lantern's catalogue.** Based on Arcane Lantern's work. The design `battpct_fx3_v1` is by
> Maximapple, from [fx3-open-gate-test PR #34](https://github.com/ArcaneLantern/fx3-open-gate-test/pull/34) (a port of the ZV-E1
> kit's `battpct_zv_v1`). It was brought into this catalogue as a card feature for one FX3 7.02 on 2026-12-18.

With a battery the camera doesn't count as genuine, it keeps showing the battery percentage and doesn't show the third-party
battery caution message (`0x3c3`). The camera's own checks of the battery are otherwise unchanged: use batteries you trust.

**What it changes:** six instructions in the camera application (`appFw.so`), four bytes each, in its memory only:

| Record | Place | Stock | Changed to |
|---|---|---|---|
| PCT-using-1 | `0x26c338c`, translator_battery_using::translate | `ldrb w0, [x20, #0x24]` | `mov w0, #0` |
| PCT-sub-1 | `0x26c3628`, translator_battery_sub::translate | `ldrb w1, [x20, #0x24]` | `mov w1, #0` |
| CTN-using | `0x1d29664` | `ldrb w0, [x0]` | `mov w0, #1` |
| CTN-sub | `0x1d296d8` | `ldrb w0, [x0]` | `mov w0, #1` |
| CTN-start-A | `0x2324f24` | `ldrb w22, [x0]` | `mov w22, #1` |
| CTN-start-B | `0x2325380` | `ldrb w26, [x0]` | `mov w26, #1` |

Seven guards come first: the ELF header and the 16 bytes before each place's function step. The records are the design's own
(`windows/tools/modding/designs/battpct_fx3_v1.json` in the kit); every guard and every stock word is read back from the camera's own
`appFw.so` each time the recipe runs. No library of the kit's pull request is used: the loader applies the records.

**Status:** by the run records of each camera (`catalogue.py matrix`). The design was emulated by its author only; a body without a
run record is `test`.

    python catalogue/features/third-party-battery/recipe.py build ILME-FX3/7.02 --firmware <extracted update> --inputs inputs.json
