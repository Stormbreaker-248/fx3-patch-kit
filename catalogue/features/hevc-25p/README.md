# HEVC at 25p

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

XAVC S 4K 4:2:2 10-bit records as HEVC, the stream XAVC HS 4K 4:2:2 uses: HEVC at 25p on a PAL camera.

**How to use it:** Set File Format to XAVC S 4K and choose a 4:2:2 10-bit record setting. The clip is then recorded as HEVC, the stream XAVC HS 4K 4:2:2 uses: on a PAL camera that gives HEVC at 25p. On an NTSC camera it should give HEVC at 30p; no clip at 30p has been reported yet. Check a clip on a computer: its video codec reads HEVC (H.265). Use a V60 card or faster: the camera may not check the card's speed for this.

**What it changes:** Two instructions of the camera application. The file format XAVC S 4K picks the recorder's video parameter
set (VideoParamComb) 2 for 4:2:2 10-bit: AVC, 3840 x 2160, Long GOP. Set 7 is the same with HEVC, the one XAVC HS 4K 4:2:2 records.
One instruction is on the record path (`mpr_SetMovieRecParam`), the other on the status and remaining-time path
(`convert2MovieMainParams`); each becomes `mov w0,#7` in place of `mov w0,#2`. On a PAL FX2, XAVC HS 4K is 50p only; with this,
XAVC S 4K 25p 140M 4:2:2 10-bit records HEVC at 25p, the target on every body here. XAVC S 4K 4:2:0 8-bit, XAVC S-I and HD are not touched.

**While it is applied:** do not use XAVC S 4K 24p at 200M or 280M (the encoder has no HEVC 4K 24p at those rates), and do not change
the file format or the frame rate. By lynchseattle's reading of the A7R V, Sony's card-speed check has no 25p row for this stream, so it lets
any card through: use one rated for the bitrate (V60 for 140M).

**On an NTSC camera, at 30p.** XAVC HS 4K does not offer 30p. The two instructions choose set 7 at every frame rate, and on all 15 bodies the encoder's
own list has HEVC 4:2:2 10-bit at 30p in the quality that XAVC S 4K 140M asks for, beside the one for 25p. So 30p should record as HEVC too. This is read
from the cameras' files; no clip at 30p has been reported. Maximapple has an extension of their own for 30p on NTSC (`ntsc30-hevc`, not run on a camera either). It
changes these two places, and those of 4:2:0 as well, which this feature leaves alone.

**Together with the Open Gate menu.** At every size of the Open Gate item the encoder's list has this HEVC stream too, at the same frame rates: read
from each body's file with the item's bytes in place. The clip is then HEVC at the open-gate size, with File Format on XAVC S 4K. yanispap recorded 5760 x 3840
that way at 25p on an FX2, over USB. No clip made with both from the card has been reported.

**Where it comes from.** yanispap found the two places on a PAL FX2 and recorded with them (FX2 kit, pull request 19, 2026-11-28):
HEVC Rext 3840 x 2160, 4:2:2 10-bit, 25p, about 140 Mb/s, with the container of a real XAVC HS clip; and 5760 x 3840 with the
kit's open gate. The A7 IV and A7C II designs (`hevc25_v1`, `hevc25_c2_v2`) port those two places to their own firmware.

**The other twelve bodies.** Maximapple found the two places on eleven more: A1, A1 II, A6700, A7CR, A7S III, A9 III, FX3, FX3A, FX30,
ZV-E1 and ZV-E10 II (this repository's pull request 7). The A7R V's design is lynchseattle's (`hevc25p_a7r5_v1`, the A7R V kit's pull
request 9). The FX6 has none.

Each body's two places were then checked by what they do: the camera's own code that turns the menu's choice into a parameter set was run
in an emulator for every file format, colour depth and frame rate, with and without the change. On all of them the one answer that
differs is XAVC S 4K at 4:2:2 10-bit, set 2 to set 7.

**Where the records come from.**
- **FX2 1.01:** the places and guards of the FX2 kit's two steps (`helper_fx2/rdhevc.c`, `helper_fx2/s25hevc.c`). Each step guards
  one whole function by its SHA-256, with the changed word as stock; here the same function bytes are guard records, the changed
  word left out, and the import checks the SHA-256 the steps hold against the FX2's own file first.
- **A7 IV 6.02, A7C II 2.01:** the kit's design, imported with `catalogue/tools/import_design.py` from the kit's generated tables.
  Those tables also hold two guards in the av-cam image, which a card can carry only on a body whose coprocessor facts are read
  (`platform.json`): the A7 IV. The A7C II's second version (`hevc25_c2_v2`) leaves the two out, as every other body's file does. They
  only compared two entries of the encoder's lists with the stock ones, and the change writes nothing there. The A7C II's own code that
  chooses the parameter set was then run as described above: in all 675 cases it gives the FX2's answers, with and without the change.

- **The eleven of pull request 7:** the contributed files, built again here from their own places and equal byte for byte. On the A7S III, FX3
  and ZV-E10 II the contributed guards ran 560 to 2,960 bytes past the end of the two functions, into places `cardspeed-off` changes, so
  the two could not be on one card. Their second versions (`hevc25_a7s3_v2`, `hevc25_fx3_v2`, `hevc25_zve10m2_v2`) guard the two whole
  functions and nothing after them. `catalogue.py check` now looks for such an overlap between any two features of a body.
- **A7R V 4.00:** lynchseattle's design, imported with `catalogue/tools/import_design.py` from the tables of the contribution.

Every place in `appFw.so` is checked against the camera's own file when it is imported and each time the recipe runs.

**What has run.** The FX2's two steps work over the FX2 kit (yanispap's camera results, in its run record). On an A7 IV the change
works from the start-up loader's card (17 December 2026, in its run record). In their own kits, over USB, HEVC clips at 25p were also recorded
on an A7R V (lynchseattle, in its run record; the same two places as here) and a ZV-E1 (Maximapple); neither is a run from the start-up
loader's card. The others have not run on a camera.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/hevc-25p/recipe.py build ILME-FX2/1.01 --firmware <extracted update> --inputs inputs.json
