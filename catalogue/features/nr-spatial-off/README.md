# Spatial noise reduction off

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Turns the camera's spatial noise reduction off for movies.

**How to use it:** Nothing to choose: while it is in place the camera's spatial noise reduction is off for movies. To see it, compare a clip at a high ISO with one recorded without it.

**What it changes:** The spatial noise reduction word. One word in the coprocessor's RAM: applied at each start and again after every switch-on.

**Where the records come from.** The kit's design `nrsoff_v1` already says where every place is. Its card records are made by the
loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/nr-spatial-off/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
