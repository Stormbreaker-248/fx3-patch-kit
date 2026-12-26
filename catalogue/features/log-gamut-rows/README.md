# Log and gamut rows

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Picture Profile gains Log R and Log A4 under Gamma, and Wide Gamut R and Wide Gamut A4 under Color Mode.

**How to use it:** Open a Picture Profile: Gamma now lists Log R and Log A4, and Color Mode lists Wide Gamut R and Wide Gamut A4. Choose one and record. The new rows are never kept in the camera's saved settings.

**What it changes:** Four new rows in Picture Profile: Log R and Log A4 (Gamma), Wide Gamut R and Wide Gamut A4 (Color Mode). Two modules: a block in the loader's code slot that holds the rows' tables, then the rows that go through it. Log R follows the published Log3G10 curve and Wide Gamut R the published REDWideGamutRGB primaries; Log A4 follows the published LogC4 curve and Wide Gamut A4 the published ARRI Wide Gamut 4 primaries. The rows are never saved: a guard keeps a gamut out of the camera's settings backup.

**Where the records come from.** `src/pp.py` builds the rows' block from `src/menu.c` for each body, with that body's file in
`src/bodies/` and its own tables (`src/tables.py`), and the recipe takes its records through the shared records recipe
(`catalogue/tools/records.py`). Before anything is built, every place the body file names is checked against the camera's own
files (the list is at the top of `src/pp.py`): Sony's eight list helpers and the rows they read, the return addresses the block
knows, the sender, libObj.so's text maker; in the coprocessor program, the S-Log3 table and the save list; in the settings backup,
the S-Gamut3 and S-Gamut3.Cine tables, which must be what the published primaries say they are. The block's writes to the
coprocessor happen at run time, guarded; no card record touches the coprocessor.

**Bodies.** The rows are built for the A7 IV 6.02, A7C II 2.01, A7CR 2.01, FX2 1.01, A7S III 5.01, A7R V 4.00, ZV-E1 2.02,
ZV-E10 II 1.02, A1 4.00, A1 II 4.00 and A9 III 4.00. For each, Arcane Lantern's research tools ran the A7 IV's block cases on that
body's block beside Sony's own list helpers of that firmware, and on its coprocessor program proved three things: the S-Log3 curve
becomes Log R or Log A4 and nothing else changes; the S-Gamut3 matrices become Wide Gamut R or Wide Gamut A4 at every white balance
tried and no other gamut moves; and the save guard keeps the colour item from ever being saved while every other item still saves.
The loader's whole emulation then applied both modules on each body's own files. Each body's run record says what passed.

Three forms differ between bodies, all handled by the same builder:
- On the ZV-E1, ZV-E10 II, A1, A1 II and A9 III the profile list does not show the rows through the list helpers. There a profile
  set to a new row keeps Sony's name in the list (S-Log3 / S-Gamut3); its edit screens show the new name.
- On those five, Sony's colour flags helper writes a profile's flags in a fixed order (11 or 12, by the mode and one feature); the
  block runs it as it is and adds the new rows' flags after it. The builder checks that both of Sony's callers keep room for them.
- The FX2, ZV-E10 II, A1 II and A9 III save 21 items, not 19. The two more are second copies of calibration data that the program
  only reads, so a save of all that stops early while the guard is on loses nothing.

**Not built.** The A6700, FX3, FX30 and FX3A: their Picture Profile menu is another, without these gamma and colour rows. The FX6:
its coprocessor has no S-Log3 table of the form the rows replace. The A7 III and A7C: no loader this release.

**Still open.** Which S-Log3 variant each body's movie picture uses at each ISO has been read on an A7 IV only (variant 6 at
ISO 800 and above); the other bodies are argued from the same tables and code. The A7 IV's two modules applied on an A7 IV on 16 December 2026
(the start-up loader's RAM-only try, then the installed loader, from the app); on 17 December 2026 the owner reported them working
from the card (loader 1.9), so they are `works` there. On 23 December 2026 a tester reported them on a ZV-E1 2.02, from the card too: the rows
appear in Picture Profile and the picture is visibly log-like; nobody has measured it there yet (issue 30). For the other bodies no result
has been reported.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/log-gamut-rows/src/pp.py build catalogue/features/log-gamut-rows/src/bodies/ILCE-7M4-6.02.toml --firmware <extracted update> --out inputs.json
    python catalogue/features/log-gamut-rows/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
