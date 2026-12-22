# Preview cycle

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

A custom button cycles the rear screen's preview through wider shapes in movie mode: C3 on the A7 IV, the A1, the A1 II and the
A7S III, C2 on the A7C II and the ZV-E1, which have no C3. The shapes are 3:2, 2:1, 2.25:1 and 2.4:1 (each body's file says which it has).

**How to use it:** In movie mode press C3 (C2 on the A7C II and the ZV-E1, which have no C3): each press moves the rear screen's preview to the next shape the body has (3:2, 2:1, 2.25:1, 2.4:1).

**What it changes:** It writes a short routine into the camera application (the rest of its first segment's last page, past the
code: zeros on the A7 IV; on the A1 and the A7S III a copy of the next segment's first bytes that nothing reads at that address;
on other bodies another place, which each body's file and its note name) and hooks the button's handler, so in movie mode the button no longer does what it is set to; the av-cam image is only guarded. A card carries it only
on a body whose coprocessor facts are read (`platform.json`), because of those guards.

**Where the records come from.** The kit's design (`lcdcycle_v7` on the A7 IV; each body's file names its own) already says where every place is. Its card records are made by the
loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/screen-cycle/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
