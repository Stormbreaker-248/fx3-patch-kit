# HEVC at 25p

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

XAVC S 4K 4:2:2 10-bit records as HEVC, the stream XAVC HS 4K 4:2:2 uses: HEVC at 25p on a PAL camera.

**How to use it:** Set File Format to XAVC S 4K and choose a 4:2:2 10-bit record setting. The clip is then recorded as HEVC, the stream XAVC HS 4K 4:2:2 uses: on a PAL camera that gives HEVC at 25p. Check a clip on a computer: its video codec reads HEVC (H.265).

**What it changes:** Two instructions of the camera application. The file format XAVC S 4K picks the recorder's video parameter
set (VideoParamComb) 2 for 4:2:2 10-bit: AVC, 3840 x 2160, Long GOP. Set 7 is the same with HEVC, the one XAVC HS 4K 4:2:2 records.
One instruction is on the record path (`mpr_SetMovieRecParam`), the other on the status and remaining-time path
(`convert2MovieMainParams`); each becomes `mov w0,#7` in place of `mov w0,#2`. On a PAL FX2, XAVC HS 4K is 50p only; with this,
XAVC S 4K 25p 140M 4:2:2 10-bit records HEVC at 25p, the target on every body here. XAVC S 4K 4:2:0 8-bit, XAVC S-I and HD are not touched.

**While it is applied:** do not use XAVC S 4K 24p at 200M or 280M (the encoder has no HEVC 4K 24p at those rates), and do not change
the file format or the frame rate.

**Where it comes from.** yanispap found the two places on a PAL FX2 and recorded with them (FX2 kit, pull request 19, 2026-11-28):
HEVC Rext 3840 x 2160, 4:2:2 10-bit, 25p, about 140 Mb/s, with the container of a real XAVC HS clip; and 5760 x 3840 with the
kit's open gate. The A7 IV and A7C II designs (`hevc25_v1`, `hevc25_c2_v1`) port those two places to their own firmware.

**Where the records come from.**
- **FX2 1.01:** the places and guards of the FX2 kit's two steps (`helper_fx2/rdhevc.c`, `helper_fx2/s25hevc.c`). Each step guards
  one whole function by its SHA-256, with the changed word as stock; here the same function bytes are guard records, the changed
  word left out, and the import checks the SHA-256 the steps hold against the FX2's own file first.
- **A7 IV 6.02, A7C II 2.01:** the kit's design, imported with `catalogue/tools/import_design.py` from the kit's generated tables.
  Their tables also hold two guards in the av-cam image, so a card carries them only on a body whose coprocessor facts are read
  (`platform.json`): the A7 IV, not the A7C II.

Every place in `appFw.so` is checked against the camera's own file when it is imported and each time the recipe runs.

**What has run.** The FX2's two steps work over the FX2 kit (yanispap's camera results, in its run record). The A7 IV's module
applied on an A7 IV on 16 December 2026 (the start-up loader's RAM-only try, then the installed loader, from the app); a
recording with it has not been reported yet, so it stays `test` there. The A7C II's has not run.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/hevc-25p/recipe.py build ILME-FX2/1.01 --firmware <extracted update> --inputs inputs.json
