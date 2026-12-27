# Log and gamut rows

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Picture Profile gains Log R and Log A4 under Gamma, and Wide Gamut R and Wide Gamut A4 under Color Mode.

**How to use it:** Open a Picture Profile: Gamma now lists Log R and Log A4, and Color Mode lists Wide Gamut R and Wide Gamut A4. Choose one and record, at the camera's base ISO or above: at the expanded ISO values below it (shown between two lines) the curve stays S-Log3. The new rows are never kept in the camera's saved settings.

**What it changes:** Four new rows in Picture Profile: Log R and Log A4 (Gamma), Wide Gamut R and Wide Gamut A4 (Color Mode). Two modules: a block in the loader's code slot that holds the rows' tables, then the rows that go through it. Log R follows the published Log3G10 curve and Wide Gamut R the published REDWideGamutRGB primaries; Log A4 follows the published LogC4 curve and Wide Gamut A4 the published ARRI Wide Gamut 4 primaries. The rows are never saved: a guard keeps a gamut out of the camera's settings backup.

**Where the records come from.** `src/pp.py` builds the rows' block from `src/menu.c` for each body, with that body's file in
`src/bodies/` and its own tables (`src/tables.py`), and the recipe takes its records through the shared records recipe
(`catalogue/tools/records.py`). Before anything is built, every place the body file names is checked against the camera's own
files (the list is at the top of `src/pp.py`): Sony's eight list helpers and the rows they read, the return addresses the block
knows, the sender, the end of a mode change, libObj.so's text maker; in the coprocessor program, the S-Log3 table, the save list and the way Sony's curve is
computed; in the settings backup, the S-Gamut3 and S-Gamut3.Cine tables, which must be what the published primaries say they are. The block's writes to the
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

**On seven bodies the block asks for the curve.** The A7 IV, A1, A7S III and A7R V compute the curve anew for every picture, so a new table shows
by itself. The A7C II, A7CR, FX2, ZV-E1, ZV-E10 II, A1 II and A9 III compute it only when one of the curve's inputs is not what it was at the last picture,
and the table is none of these inputs. The first version of their blocks wrote the table and no more. So a profile with Log R or Log A4 could keep
Sony's S-Log3 curve until something else changed, while the gamut rows showed at once. A tester saw just that on an A7C II (issue 32), and
Sony's own code does it in the emulator on all seven.

Their second version (`_v2`) asks, after a new curve table and last of all. The program keeps the inputs of the last picture to compare them, and the
block changes one of them: the number of a scene, which has a say only while Sony's automatic gamma is on. Sony hands over 8 or 9 there; the
block writes 1. At the next picture Sony's own compare finds a difference, puts its own number back and computes the curve from the new table.
- It is four bytes of a working variable in the coprocessor's memory, not a setting: no save covers the place, and the builder checks that.
- The builder follows Sony's code from the function that takes the inputs to the compare, and refuses any other place. At run time the block
  compares three pieces of that code with the file before it writes anything, and leaves the place alone when a number above 15 stands there.
- With Sony's own profiles only, nothing is written there. When a request fails, the next switch asks again.
- In the emulator the block ran with Sony's curve functions of each body behind it: Log R, Log A4 and Sony's S-Log3 each showed at the next picture. With
  the request falling at any moment of the camera's work, the curve was right from the second picture on at the latest.

**After a sleep the block puts the rows in again, on all 11 bodies.** The power switch and the camera's own sleep stop the coprocessor, and it starts again with Sony's
tables. The block's own memory belongs to the main processor and stays as it was. Up to 0.3.1, and in the first test build of 0.3.2, the block went by what it had written last. So after a sleep with a new
row in use the profile still said Log R or Log A4, the picture was Sony's S-Log3 again, and choosing the same row once more did nothing. cheilladalv-commits saw
in the clips of their A7C II that a counter of the camera had started anew between the good clips and the bad ones; Maximapple found from it that the block never looks again (issue 32). Now:
- Once a new row has been in use, the block reads what the camera holds each time and goes by that.
- It looks once more at the end of Sony's mode change, which follows every switch-on, and puts the tables and the save guard in again.
- A table that is neither Sony's nor one of ours, as while the camera is just filling it, is left alone and looked at again the next time.
- With Sony's own rows only, the block reads once and never again.

The save guard had the same gap: the block believed it was on when the new start had taken it off. In one order of things (a new gamut in use, a sleep, then a profile with the other new
gamut) our gamut table stood there without it, and the camera could have saved it for its S-Gamut3. That is what the emulator showed; no camera has reported it. If S-Gamut3 ever looks wrong
without the card: start with the card, choose any profile, wait a few seconds and switch the camera off with the power switch. The block then finds our table, puts Sony's back, and the camera saves that.

**Not built.** The A6700, FX3, FX30 and FX3A: their Picture Profile menu is another, without these gamma and colour rows. The FX6:
its coprocessor has no S-Log3 table of the form the rows replace. The A7 III and A7C: no loader this release.

**Only at the base ISO and above.** Sony has seven S-Log3 curves, one for the base ISO and all above it, and six for the expanded values below, a third of a stop apart. The rows replace the
first. The code that picks one is the same on all 11 bodies, and run from each body's file it gives the same answers. In a camera's memory it was read on an A7 IV only (base ISO 800).

**What cameras have shown.** The A7 IV's two modules applied on an A7 IV on 16 December 2026
(the start-up loader's RAM-only try, then the installed loader, from the app); on 17 December 2026 the owner reported them working
from the card (loader 1.9), so they are `works` there. On 23 December 2026 a tester reported them on a ZV-E1 2.02, from the card too: the rows
appear in Picture Profile and the picture is visibly log-like; nobody has measured it there yet (issue 30). That was the block's first version, so it
may have been Sony's S-Log3 curve. On 26 December 2026 a tester reported from an A7C II 2.01 that the rows appear and the gamut rows change the colors, but
the curve stays S-Log3 (issue 32). With the first test build of 0.3.2, the same block, clips at ISO 800 and 3200 had the right curves that day, and some minutes later they were
S-Log3 again. After that nothing brought the curves back: not another row in the same profile, not another profile. Only the colors changed. These reports are the reason for the changes above. No camera has run the block as it is now. For the other bodies no result has been reported.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/log-gamut-rows/src/pp.py build catalogue/features/log-gamut-rows/src/bodies/ILCE-7M4-6.02.toml --firmware <extracted update> --out inputs.json
    python catalogue/features/log-gamut-rows/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
