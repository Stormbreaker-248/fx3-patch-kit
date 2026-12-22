# Rear screen 3:2

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

The rear screen shows the whole 3:2 open-gate picture (de-squeezed live view) instead of a 16:9 crop.

**How to use it:** Nothing to choose: with an open-gate size chosen, the rear screen shows the whole 3:2 picture instead of a 16:9 crop.

**What it changes:** The rear screen's frame rectangles and fill word, for the 3:2 picture. Words in the coprocessor's RAM: applied at each start and again after every switch-on (the coprocessor starts again with its own memory).

**Where the records come from.** The kit's design `lcdfill_v2` already says where every place is. Its card records are made by the
loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/rear-screen-fill/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
