# De-Squeeze menu

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Sony's De-Squeeze Display in the camera's own menu, for anamorphic lenses: choose the ratio on the camera, and the preview follows.

**How to use it:** The camera's menu now has De-Squeeze Display with its ratios. Choose the ratio of your anamorphic lens and the preview is stretched to match; Off puts it back.

**What it changes:** The De-Squeeze Display item and its ratios in the camera's own menu. It adds the item to the menu, a block in the loader's code slot that answers it, and the hooks that call the block. Where a
body's firmware has no De-Squeeze item of its own (the ZV-E10 II), the item takes the place of a hidden one; each body's note
says which. The ZV-E1's design is Maximapple's port and the A7R V's is lynchseattle's (each body's file and [NOTICE](../../../NOTICE)
say so); on the A7R V, cover the eye sensor for a moment after picking a ratio, and the rear screen then shows the picture unsqueezed. Its movie lines need the kit's rear-screen step, which writes the coprocessor, on the bodies whose note says so.

**Where the records come from.** The kit's design (`dsqmenu_v5` on the A7 IV; each body's file names its own) already says where every place is. Its card records are made by the
loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/desqueeze-menu/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
