# Raw buffer for open gate

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Makes the camera's raw write buffer tall enough for the 3:2 open-gate read-out. Open gate and the Open Gate menu need it.

**How to use it:** Nothing to choose: it makes room for the 3:2 picture, and the Open Gate menu needs it. It is put in place in stills mode; with the camera already in movie mode it is refused, so start the camera in stills.

**What it changes:** The raw write buffer's size, made tall enough for the 3:2 read-out. Four words in the coprocessor's memory manager, after a check compiled into the loader that no unit of the present division is in force. In movie mode one is, and the check refuses: a card puts this feature after the ones that do not need it, since the loader tries no module after a refused one. Leaving movie mode frees the units, so it can be put on stills.

**Where the records come from.** The kit's design `dmmwb4688_v1` already says where every place is. Its card records are made by the
loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/open-gate-memory/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
