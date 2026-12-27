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

## The two patches

The app offers two patches made of the four designs below, and the person picks one by its look:

| Patch | Designs |
|---|---|
| Battery Warning Patch - OEM Style | `battpct_fx3_v1`, `battpct_gallery_fx3_v1` and `battpct_beside_fx3_v1` |
| Battery Warning Patch - Custom Style | the first two and `battpct_inside_fx3_v4` |

No two designs share a place. Every apply checks all four first and then puts the other patch's look back, should it be on. A put back
of either patch puts all four back, so only the firmware's own bytes are left. The test's part `patches` goes from every state to every other.

## Playback and menus

`libJit_fx3_g36.so` (check), `g37` (apply) and `g38` (put back) carry a design of this repository, `battpct_gallery_fx3_v1`, in the same
helper `readcheck.c`, unchanged. Both patches have it.

Playback, the clip index and the menus (189 screens) do not use the shooting screens' battery display: they show a plain picture that
can hold no number. This design gives them the battery display instead, at the place and in the size movie has it (Sony's wide frame,
the number in it), filled from the same battery state. It stands 15 pixels further left than the picture did, over the place of the
battery slot's number, which Sony shows with a battery grip only. It ran on an ILME-FX3 7.02 on 23 December 2026 as part of Custom Style
and by itself.

## OEM Style: the number beside the battery

`libJit_fx3_o36.so` (check), `o37` (apply) and `o38` (put back) carry a design of this repository, `battpct_beside_fx3_v1`, in the same
helper `readcheck.c`, unchanged. Without it movie, playback and menus show Sony's wide frame with the number in it, which looks like
Custom Style. The big icon of stills with its number is 105 wide and would lie on movie's remaining time, so this design draws those
displays (sizes 2 and 4) as Sony's size 1: the same battery with bars, smaller, the number beside it. It ends at the screen's right
edge and starts 9 pixels further left than the frame did; a Wi-Fi or airplane sign beside it may come that close. While charging Sony's
plug picture stands there without a number. `build_battpct_beside_fx3.py` says what is changed. It ran on an
ILME-FX3 7.02 on 23 December 2026: 14 of 14 places written and read back, the look confirmed in movie and playback, and put back the same day.
How Sony's battery pictures were found and which there are: [tools/uxcpics](../../../../tools/uxcpics/README.md).

## Custom Style: the number inside the battery

`libJit_fx3_i36.so` (check), `i37` (apply) and `i38` (put back) carry a design of this repository, `battpct_inside_fx3_v4`, in the same
helper `readcheck.c`, unchanged. It goes on top of the first two and shares no place with any other. `source/` holds all of our three designs:

- `build_battpct_gallery_fx3.py`, `build_battpct_beside_fx3.py` and `build_battpct_inside_fx3.py` say what is changed and why, and make the headers from the camera's own `appFw.so`;
- `expected_pb_battpct_gallery_fx3_v1.h`, `expected_pb_battpct_beside_fx3_v1.h` and `expected_pb_battpct_inside_fx3_v4.h` are those headers; `build_libraries.sh` builds the libraries from them;
- `test_battpct_inside_fx3.py` runs the libraries on the real `appFw.so` and then Sony's own battery code from the patched memory; it also makes every row of the 189 screens with Sony's own code.

Its first design, `battpct_inside_fx3_v1`, ran on an ILME-FX3 7.02 on 23 December 2026 (check and apply, all 27 places written and
read back): the number showed inside the icon with and without the cable, first too small and at the right edge, then 19 high, 13
wide and centred (seen at 98 %). In movie Sony's own look came back. The shooting screen has two battery displays:
`No48_BatteryLevel` (size 0) for stills and for one of movie's two layouts, and `No1020_BatteryLevel` (size 2, Sony's wide frame)
for the other one, and that design changed size 0 only.

`battpct_inside_fx3_v3` draws the sizes 0, 2 and 4 alike (4 is the movie menu screen's), and so playback's display as well, whose number
it keeps while plugged in (32 places). `battpct_inside_fx3_v2`, without playback, was never published. It ran on that FX3 on 23 December 2026 and was
confirmed in stills, movie and playback. Put back of both patches ran on
that FX3 the same day, every place written and read back as the firmware's own.

**`battpct_inside_fx3_v4` (27 December 2026)** changes no picture and no place of the number. Up to v3 the small number was known by a mark in a
byte that Sony's code leaves unset in many other texts, so a rest in the camera's memory could make a menu's text small as well. An FX3
showed that on 27 December 2026 in the menu's side pages. v4 knows the number by its own text, style and alignment, which every text has.
Emulated only, not run on a camera yet. A cold boot (battery out for 10 seconds) removes v3 with its small menu texts.

After a put back movie shows Sony's wide frame empty. That is the firmware's own display for a third-party battery: Sony's code, run
unchanged in the emulator, gives that frame (0x200434b) at every level above zero, and the number only for a battery of Sony's.

Seen on that FX3 with `battpct_fx3_v1` alone: after 10 seconds without the battery the percentage was still there at first; then the third-party
warning came and the percentage was gone. So the patch is gone for certain only once that warning has shown again.
