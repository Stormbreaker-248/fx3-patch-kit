# Open Gate menu

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

An Open Gate item in the camera's own movie menu: choose Off or an open-gate state (4K 3:2; 5.7K 3:2 where the body has it) on the camera itself.

**How to use it:** Movie Settings in the camera's menu now has Open Gate (on the FX6 it is under Project › Rec Format). Choose the size in stills (photo) mode, then switch to movie: the picture follows when movie mode is entered. If you choose it while already in movie mode, switch to stills and back before you record, or the clip may not open. Check clips on a computer: nothing here changes how the camera plays 3:2 clips. The FX6 has no stills mode and takes the choice as it is made.

**What it changes (the A7 IV):** An Open Gate item in Movie Settings (Off, 4K 3:2, 5.7K 3:2). The card holds two modules, one for NTSC and one for PAL: the camera applies the one for its own setting (each starts with a WHEN record on the camera's NTSC/PAL state). The item's block keeps the chosen state, puts it back after the power switch, and puts the raw write buffer's words itself when a state is chosen on stills.

**Where the records come from.** The kit's design `ogmenu_v7` already says where every place is. Its card records are made by the
loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

**Every body.** The A7 IV's block is built for each body by `src/ogmenu.py` from a body file (`src/bodies/<MODEL>-<FW>.toml`:
every place the block uses in that body's camera application, each checked against the body's own files when it is built) and
the body's kit (its default apply's steps, as a state with its own status). `src/menu.c` is one source for every body; a body's
layout says how its menu code keeps leaves and rows. Each body's modules pass its block cases (`src/emu_block.py`), Sony's own
menu code of that body run in an emulator with the block (Arcane Lantern's research tools), and the start-up loader's emulation
with the menu on its card (`loader/emu/`). None has run on a camera but the A7 IV, where it works from the card (NTSC; the owner's report, 17 December 2026, loader 1.9);
every other body is `test`.

| Body | Where the item is | States | Families |
|---|---|---|---|
| A7 IV 6.02 | Movie Settings | Off, 4K 3:2, 5.7K 3:2 (NTSC also 6.9K 1.6x) | NTSC, PAL |
| A7C II 2.01, FX2 1.01 | Movie Settings | Off, 4K 3:2, 5.7K 3:2 | NTSC, PAL |
| A7S III 5.01 | Movie Settings | Off, 4K 3:2 | NTSC |
| A7R V 4.00, A7CR 2.01, ZV-E1 2.02 | Movie Settings | Off, 4K 3:2 | NTSC, PAL |
| ZV-E10 II 1.02, A6700 2.00 | Movie Settings | Off, 4K 3:2 | NTSC, PAL |
| FX3 7.02, FX3A 2.02 | Movie Settings (takes over the hidden Viewfinder Magnifi. leaf) | Off, 4K 3:2 | NTSC, PAL |
| FX30 6.01 | as the FX3 | Off, 4K 3:2 (XAVC S 4K only) | NTSC, PAL |
| FX6 6.02 | Project › Rec Format (a new leaf, listed last) | Off, 4K 3:2 (XAVC-I or XAVC-L, 23.98p, FF; S&Q Motion and Proxy Rec off) | NTSC |

The FX6 has no stills mode: its block writes the kit's steps while the picture runs (its USB kit writes with the picture
stopped), in the kit's order, and puts them back in the reverse order. No menu yet on the A1, A1 II and A9 III (no open-gate
state that has not failed on a camera), the A7C (no open-gate state) and the A7 III (no start-up loader). `loader/DESIGN.md`
section 29 has the details.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/open-gate-menu/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
