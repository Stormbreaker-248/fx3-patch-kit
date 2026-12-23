<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work: https://github.com/ArcaneLantern -->

# Libraries of the RAM patch over USB

`ILME-FX3/7.02/libJit_fx3_j36.so` (check), `j37` (apply) and `j38` (put back) are unchanged copies from the FX3 kit
[fx3-open-gate-test](https://github.com/ArcaneLantern/fx3-open-gate-test) with the design `battpct_fx3_v1` by Maximapple
([pull request 34](https://github.com/ArcaneLantern/fx3-open-gate-test/pull/34)), GPL-3.0-only with the terms in NOTICE. Their source is
that kit's `windows/tools/camera_tests/CT6_memory_read_check/helper/readcheck.c` with `expected_pb_battpct_fx3_v1.h`, built by
`helper_fx3/build_fx3_write.sh --only-battpct`. `src/ram.rs` pins each by SHA-256 and says what it does.

They have passed the kit's own tests in the emulator, and check and apply have run on an ILME-FX3 7.02 (23 December 2026): the
percentage shows beside the icon and counts down, and the third-party warning stays away after switching off and on.

## Version 2: the number inside the battery

`libJit_fx3_i36.so` (check), `i37` (apply) and `i38` (put back) carry a design of this repository, `battpct_inside_fx3_v1`, in the same
helper `readcheck.c`, unchanged. It goes on top of version 1 and shares none of its places. `source/` holds all of it:

- `build_battpct_inside_fx3.py` says what is changed and why, and makes the header from the camera's own `appFw.so`;
- `expected_pb_battpct_inside_fx3_v1.h` is that header; `build_libraries.sh` builds the libraries from it;
- `test_battpct_inside_fx3.py` runs the libraries on the real `appFw.so` and then Sony's own battery code from the patched memory.

Its first build's check and apply ran on an ILME-FX3 7.02 on 23 December 2026: the number shows inside the icon with and without the
cable, but it was small (17 high, 12 wide) and stood at the right edge of the frame, over the stripe in the plug picture. This build
draws it 19 high and 13 wide and centred, with Sony's own centred text style. It has passed those tests, and its check and apply ran on
the same camera the same day: all 27 places written and read back, the number centred with and without the cable (seen at 98 %). Put
back has run in the emulator only, for both versions.

Seen on that FX3 with version 1: after 10 seconds without the battery the percentage was still there at first; then the third-party
warning came and the percentage was gone. So the patch is gone for certain only once that warning has shown again.
