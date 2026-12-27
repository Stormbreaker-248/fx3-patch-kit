# Open Gate menu

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

An Open Gate item in the camera's own movie menu: choose Off, or a size that records the whole 3:2 picture of the sensor, on the camera itself.

**How to use it:** Open Gate is in Movie Settings (FX6: Project › Rec Format, started at 23.98p). First set XAVC S 4K at a rate in the size's name (24p: or XAVC HS 4K; 50p, 60p: XAVC HS 4K; HD: XAVC S HD, 10-bit: 100M), Super 35 off, no S&Q. Choose the size in stills, then switch to movie. FX6: XAVC-I or L. FX3, FX3A, ZV-E10 II: in movie, then playback and back; again after each start. If its name says "go to ...", go there and back. Untried: if yours restarts, leave it Off. In the camera play only 4K, 5.7K clips with that size chosen (FX3, FX3A, FX6: none; ZV-E10 II: 4K); 5.7K: 10-bit, dial on stills. No Recover Image DB with clips above 4K. SteadyShot: FX3, FX3A, 50p, 60p Off; FX30, A7S III Off or Standard.

## The sizes

| Size | Pixels | What it is |
|---|---|---|
| 4K 3:2 | 3840 x 2560 | the whole picture, scaled to 4K width. The A7R V's 60p and 50p are softer (below) |
| 4K 3:2 300M | 3840 x 2560 | the same picture with up to three times the bits. ZV-E1 only (below) |
| 4K 3:2 Dist.Off | 3840 x 2560 | the same picture without the camera's correction of lens distortion. FX6 only, for clips with a black strip at the top (below) |
| 4.2K 3:2 | 4224 x 2816 | the 12-megapixel sensors pixel for pixel |
| 5K 3:2 | 4992 x 3328 | the largest 3:2 size with square pixels that keeps up at 29.97p |
| 5.7K 3:2 | 5760 x 3840 | the most detail. On the ZV-E10 II it is an enlargement: no more detail than 4K 3:2 |
| 6.9K 1.6x | 6912 x 2880 | for 1.6x anamorphic lenses: the whole picture with its height reduced 1.6 times, so such a lens needs no de-squeeze afterwards. With any other lens the clip looks stretched sideways |
| HD 10-bit | 1920 x 1080 | no open gate: Sony's own 16:9 picture in Full HD at 100p, with a finer read-out of the sensor and in 4:2:2 10-bit. PAL only (below) |
| HD from 6K | 1920 x 1080 | no open gate: Sony's own 16:9 picture in Full HD at 60p, on PAL at 50p, made from all of the sensor's 6K pixels. Sharper, with less noise. FX30 and A6700 only (below) |
| 4K 16:9 300M | 3840 x 2160 | no open gate: Sony's own 16:9 picture in 4K with up to three times the bits. ZV-E1 only (below) |

| Camera | Where the item is | Set to NTSC | Set to PAL |
|---|---|---|---|
| A7 IV 6.02, A7C II 2.01, FX2 1.01 | Movie Settings | 4K 3:2 (24/30p), 5.7K 3:2 (24p), 6.9K 1.6x (24p), 5K 3:2 (30p) | 4K 3:2 (25p), 5.7K 3:2 (25p), 6.9K 1.6x (25p), HD 10-bit (100p) |
| A7R V 4.00 | Movie Settings | 4K 3:2 (24/30p), 4K 3:2 (60p) | 4K 3:2 (25p), 4K 3:2 (50p) |
| A7CR 2.01 | Movie Settings | 4K 3:2 (24/30p) | 4K 3:2 (25p) |
| A7S III 5.01 | Movie Settings | 4K 3:2 (24/30p), 4.2K 3:2 (24/30p) | 4K 3:2 (25p), 4.2K 3:2 (25p) |
| ZV-E1 2.02 | Movie Settings | 4K 3:2 (24/30p), 4K 3:2 300M (24/30p), 4.2K 3:2 (24/30p), 4K 16:9 300M (24/30p) | 4K 3:2 (25p), 4K 3:2 300M (25p), 4.2K 3:2 (25p), 4K 16:9 300M (25p) |
| FX3 7.02, FX3A 2.02 | Movie Settings, in place of the hidden Viewfinder Magnifi. | 4K 3:2 (24/30p), 4.2K 3:2 (24/30p) | 4K 3:2 (25p), 4.2K 3:2 (25p) |
| FX30 6.01 | as the FX3 | 4K 3:2 (24/30p), 5.7K 3:2 (24p), HD from 6K (60p) | 4K 3:2 (25/50p), 5.7K 3:2 (25p), HD from 6K (50p) |
| A6700 2.00 | Movie Settings | 4K 3:2 (24/30p), 5.7K 3:2 (24p), HD from 6K (60p) | 4K 3:2 (25/50p), 5.7K 3:2 (25p), HD from 6K (50p) |
| ZV-E10 II 1.02 | Movie Settings | 4K 3:2 (24p), 5.7K 3:2 (24p) | 4K 3:2 (25p), 5.7K 3:2 (25p) |
| FX6 6.02 | Project › Rec Format, listed last | 4K 3:2 (24p), 4K 3:2 Dist.Off (24p) | no such setting: Frequency 23.98 only |

**The rates in a size's name are the only ones it takes.** 24p, 30p and 60p are Sony's 23.98, 29.97 and 59.94. **XAVC S 4K takes every size,
at every rate in its name**, except the A7R V's 60p and 50p and the two Full HD ones. The other formats take less:

| File Format | Sizes |
|---|---|
| XAVC HS 4K | the sizes with 24p in the name, at 24p only: Sony's menu has no 25p or 30p in this format. Also 50p on the FX30 and A6700. And the A7R V's 60p and 50p, which take this format only. FX30: change to this format in stills mode only (below) |
| XAVC S-I 4K (needs a V90 card) | 4K 3:2 on the A7 IV, A7C II, FX2, A7R V, A7CR, ZV-E1, FX3, FX3A, FX30 and A6700; also 5.7K 3:2 on the A7 IV, A7C II, FX2 and A6700; and 4.2K 3:2 on the ZV-E1. At 24p, 25p and 30p, not faster. The 300M sizes do not take it. Not on the A7S III and ZV-E10 II |
| XAVC S HD | HD 10-bit at 100p, with Record Setting on 100M; HD from 6K at 60p, on PAL at 50p, with any Record Setting |
| the FX6's Codec | XAVC-I or XAVC-L, 3840x2160, scan mode FF, S&Q Motion and Proxy Rec off |

**Why not every size at every rate.** Max-Sum measured what an A7 IV can write (a7iv-open-gate-test, pull request 36): up to 567 million pixels a
second recordings are smooth, from 574 million on some pictures are held, whatever the rate and the codec. 5.7K is 530 million at 24p and 553 at 25p;
at 29.97p it would be 663. So 29.97p gets 4992 x 3328, which is 498, and on the FX30 and A6700 4K 3:2. The ZV-E10 II has the time for 30p, but its restarts
(below) come first. For 50p and faster Sony's 4K modes read a cut of the sensor, or the camera has no encoder setting for the taller picture; so far that has
been worked out for the A7R V, and for 50p on the FX30 and A6700.

**60p on the A7R V, by lynchseattle** (a7rv-open-gate-test, pull request 10). Sony's 4K 60p mode there reads a cut of the sensor. Three more steps
make that mode read the whole height the way Sony's Full HD does, three by three pixels together (3168 x 2112), and scale the picture up to 3840 x
2560: smooth motion, softer than 24p. They are the mode's tables with its stored record (`og60`), the encoder's rows for the rate
(`ogfile2560_60p`), and one word that gives the encoder a larger block of its memory (`encmem`): without that word a 4:2:2 10-bit recording
restarted the camera. It is 589 million pixels a second, more than an A7 IV could write; this A7R V lost no picture. Set SteadyShot and Proxy
Recording to Off, as they were on that camera; nothing else was tried. PAL's 50p has the same steps with that rate's own values.

**30p on the FX30 and A6700, by gudelgado1** ([their own project](https://github.com/gudelgado1/fx30-opengate-4k)). At 29.97p these cameras give a picture 16.7
milliseconds, and the full height of their sensor takes 19.6. gudelgado1 found the byte that says how many of the sensor's periods a picture lasts. With two of them it has
33.4 milliseconds, more than enough. Their FX30 recorded that way in XAVC S 4K 4:2:2 10-bit and in XAVC
S-I 4K, no picture lost. The step here (`ogsq880n30`) is that byte and the timing that the camera's own calculator then gives. From this menu turbojosh22's FX30
recorded a clip of 285 pictures with it (issue 44). Nobody has run it on an A6700.

**50p on the FX30 and A6700** set to PAL, in the 4K 3:2 row beside 25p. resaviewsgit, who ported open gate to the A6700, worked out the encoder's settings for it
(a6700-open-gate-test, `open_gate_50p_apply`), and t2r05 brought them to the FX30: 11 minutes 46 seconds in one take, 35,304 pictures, none lost (fx30-open-gate-test,
issues 13 and 29, pull request 14). The picture is the same as at 25p. Reading it leaves 0.4 of the 20 milliseconds a picture lasts, so there is no 60p.
- *With four older lenses the picture is about 6% tighter at 50p:* the E PZ 16-50mm F3.5-5.6 OSS, E 16-70mm F4, E 10-18mm F4 and E 35mm F1.8. With these the camera reads
  5612 of the sensor's 5952 columns at 50p. The step for that (`ogsq50`, on the FX30 `ogsq830`) makes it 3:2 too.
- *XAVC HS 4K in 4:2:2 10-bit restarted t2r05's FX30 at 50p,* in 4:2:0 it recorded. The likely reason: 4:2:0 needs 44.3 megabytes of the encoder's memory there and 4:2:2 needs 59.0,
  and the USB kit's settings give it 50.8. `encmem` gives it the larger block. On an A6700 4:2:2 recorded with that; no FX30 has shown it yet.

**Full HD from the whole 6K width, by gudelgado1** (fx30-open-gate-test, pull request 34), on the FX30 and A6700. For Full HD at 60p and 50p Sony skips lines and columns of
the sensor. HD from 6K lets the camera read all of them, as in its 4K 60p, and scale the picture down. On gudelgado1's FX30, at 59.94p, that gave about a third more
sharpness in the centre and a third less flickering noise, with the same field of view. The picture stays Sony's 16:9. Set XAVC S HD at 60p (on PAL 50p); 120p and the other rates are
as before. jeromykovatana brought it to the A6700 (a6700-open-gate-test, pull request 21), where it has not run; nor has 50p on either.

**XAVC HS 4K at 24p in the FX30's 4K size is new in this version.** Up to 0.3.1 the size left this format out: with the USB kit's settings, three testers' FX30s restarted when they
changed from XAVC S 4K to XAVC HS 4K in movie (that kit's issues 1, 5 and 10). One recorded in it (issue 12), and gudelgado1's FX30 does, with settings of their own. The item now has
the encoder settings that the kit's lack beside theirs, and the cure for the band below, which may be the reason for the restart. No camera has shown that. **So change the
File Format in stills mode on an FX30, not in movie.**

**XAVC S-I 4K on the FX30, after idontcare001 and gudelgado1.** idontcare001 had moved our FX3 step to the FX30, and the camera froze as soon as the format was chosen; their
tests one byte at a time showed where (fx30-open-gate-test, issue 18). gudelgado1's settings record on their FX30 at 23.98p, 25p and 29.97p. The step here (`ogfilesi2560`) has the same values.

**Full HD at 100p in 10-bit, by Max-Sum** (a7iv-open-gate-test, pull request 37), on the A7 IV, A7C II and FX2 set to PAL. For Full HD at 100p Sony reads the
sensor in 10 bits and records 4:2:0 8-bit. HD 10-bit reads it in 12 bits, as Sony does at 50p, and records 4:2:2 10-bit at the same 100 Mb/s. On Max-Sum's A7
IV that was a third less noise in the shadows (35 to 37 %), and no bands in them. The picture stays 16:9, on the rear screen too. Set XAVC S HD, 100p, Record
Setting 100M and Proxy Recording Off, as on that camera; at 60M the clip gets the finer read-out but stays 4:2:0 8-bit. The read-out leaves 0.016 of the 10
milliseconds a picture lasts, so there is no such row at 120p. The other two cameras have the same sensor and get the A7 IV's timing: their own is 0.2
milliseconds too long for it.

**300 megabits a second on the ZV-E1, by Maximapple** (zve1-open-gate-test, pull request 38). With a size that has 300M in its name, the camera's 4K recordings
at 24p, 25p and 30p get more bits: about 300 Mb/s when Record Setting is 100M or 140M, about 200 with the smaller settings. The camera's menu goes on
showing Sony's numbers. 4K 3:2 300M is the whole 3:2 picture, 4K 16:9 300M is Sony's own picture without open gate. The encoder gets the values with which
the 4.2K size records at 300 Mb/s on this camera. That is 38 megabytes a second: use a V60 card or a faster one, and expect it to be full three times as soon
as at 100M. On Maximapple's ZV-E1, over USB, two short clips in XAVC S 4K 140M 4:2:2 10-bit had 299.5 Mb/s (3:2 at 25p) and 301.4 (16:9 at 29.97p). XAVC HS
4K, 24p, the smaller settings, long clips and heat have not been tried. The other cameras' tables could be changed the same way; that has not run on any.

**XAVC S-I 4K at 4.2K on the ZV-E1, after Jungly78's step** (zve1-open-gate-test, issue 60). A 4.2K picture has 1.43 times the pixels of Sony's 4K and gets
that many times the bits, so each pixel has as many as Sony gives it: about 345 Mb/s at 24p, 360 at 25p and 430 at 30p, where the menu says 240M, 250M and
300M. The step here is Arcane Lantern's own (`ogfilesi4224`), made by the rule of its 5.7K one for the A7 IV. Jungly78's step recorded on their own ZV-E1 at
25p and on i30mb1's at 23.98p; 30p, the most of the three, has not run. It needs a V90 card.

**The A6700 reads the exact 3:2 picture now, and its 5.7K is no enlargement any more.** Up to 0.3.1 this item had the USB kit's usual window, 5952 x 3876
pixels; stored as 3:2, everything came out 2.4% too tall. Both sizes now read 5952 x 3968, as the FX30 does (the kit's `open_gate_3x2_test`). The kit's 5.7K
enlarges a picture 4,336 pixels wide. The one here is TaoirTTV's design (`og57n32`; a6700-open-gate-test, pull request 8), unchanged: the camera scales the
sensor's picture once, to 5760 x 3840, with the values the FX30's 5.7K records with. TaoirTTV's camera recorded 372 pictures with it and got very hot, so keep
takes short. antodellarte's recorded with it from the card, in XAVC S 4K, and stuttered heavily while the lens zoomed (issue 41): do not zoom while you record. Whether one sees more detail than in the enlarged picture is still open: their comparison did not show it clearly.

**5.7K on the A6700 records without B pictures.** resaviewsgit recommends XAVC S-I 4K for this size, because XAVC S and XAVC HS may lose
pictures. The A7 IV's first 5.7K repeated 2 pictures of every 12, until its encoder setting had no B pictures any more. The A6700's kit still has them; here
the size has the A7 IV's cure in both formats (`ogfile57m1`). antodellarte's A6700 recorded with it in XAVC S 4K at 25p (issue 41); nobody has counted its pictures yet.
In XAVC S-I 4K, which has no B pictures anyway, garethharman's recorded two clips at 24p, of 4 and 16 seconds: every picture decoded, none repeated (issue 43).

**The A7R V and A7CR read the whole height of their sensor by lynchseattle's step** (`vwin`; a7rv-open-gate-test, pull request 6). Without it the A7R V's
open gate read the 16:9 band only. The A7CR has the same sensor and had no such step, neither in this item up to 0.3.1 nor in its USB kit. Here it has
one, made for its places. No open gate has run on an A7CR yet.

## What ran on a camera, and what has not

**What this version corrects, the place of the camera's mode (the next chapter), has run on two cameras,** each in a try in RAM: on an FX3 with 4K 3:2 at 25p (Stormbreaker-248, issue 22; the
chapter on the way through playback has the details), and on an FX30 with 5.7K 3:2 at 24p (turbojosh22, issue 44). Both had corrected the first test build's item on their own. The longer name of a
choice that waits came in after that. All the rest is emulated (`catalogue.py matrix` has each camera's state). What is known from cameras:

| Size | From this menu (the FX3's clips and the FX30's last 5.7K clip with the corrected place, the others with earlier versions) | The same steps over USB, by the kits' reports |
|---|---|---|
| 4K 3:2 at 24p or 25p | A7 IV (17 December 2026), FX30 (issues 21, 34 and 44), ZV-E1 (issue 30), A7C II in a try in RAM (issue 28), FX3 at 25p in a try in RAM (issue 22; by the way in it had up to 0.3.1, it restarted that FX3), A6700 on PAL in a try in RAM (issue 41), A7S III in a try in RAM, in the tester's words, with no size named; opening the item crashed there sometimes, with 0.3.1's version (issue 36) | A7 IV, A7C II, FX2, A7S III, FX3, FX3A (ImweBa and Sanm7r, issues 6 and 8 of the FX3's kit), FX30, ZV-E1, A7R V, FX6, two of ten ZV-E10 IIs, and one more with VariadAgency's own port, in XAVC HS 4K at 24p, whose sensor step is the one here, byte for byte (a6700-open-gate-test, issue 13); two A6700s at 25p with the window this item has now (TaoirTTV, 696 pictures, pull request 8 there; antodellarte, in XAVC S-I 4K, pull request 27 there), and at 24p with the kit's older window by the words of resaviewsgit, who ported it |
| 4K 3:2 at 29.97p | an FX30 on NTSC in a try in RAM: one clip of 285 pictures, 4:2:2 10-bit (turbojosh22, issue 44) | A7 IV: 14 minutes, 25,320 pictures, none lost (Max-Sum, pull request 36 there); A7S III (mlafx, pull request 32 there); ZV-E1: XAVC S-I 4K for about a minute (LK-Filmmaker, issue 66 there) with Maximapple's steps, whose encoder bytes are the ones here; FX3A: sizzune, with ImweBa's loader; FX2: one clip of 50 seconds in XAVC S 4K 4:2:0 8-bit, 1,500 pictures, none lost (yanispap, pull request 36 there). The sensor and encoder bytes of that run are the ones this item writes. FX30: gudelgado1's, with their own tool, in XAVC S 4K 4:2:2 10-bit and XAVC S-I 4K, none lost. No A6700, and no FX3 at this size |
| 4K 3:2 at 59.94p (A7R V) | not yet | an A7R V on NTSC (lynchseattle, pull request 10 there), XAVC HS 4K 4:2:2 10-bit: one clip of 6 minutes 20 seconds, 22,800 pictures, none lost, no restart. 50p has not run |
| 4K 3:2 at 50p (FX30, A6700) | not yet | FX30 on PAL (t2r05, issues 13 and 29 there): on firmware 6.00 XAVC S 4K for up to 2 minutes 49 seconds and XAVC HS 4K 4:2:0 10-bit for up to 11 minutes 46 seconds, on 6.01 25 clips in XAVC HS 4K 4:2:0 10-bit of up to 50 seconds; no picture lost. Two A6700s on PAL, with the kit's older window: XAVC HS 4K 4:2:2 10-bit, one clip of 18 seconds with all its 912 pictures (InhyukChoi03, issue 28 there), and XAVC S 4K 4:2:2 10-bit (TaoirTTV, issue 3 there); no long clips |
| 4.2K 3:2 | not yet | ZV-E1: two on NTSC at 24p (lostfoundead, AndrewCis), two at 29.97p with Maximapple's steps (ff-mish, and LK-Filmmaker for about a minute at 295 Mb/s; issue 66 there), three on PAL (Maximapple, Jungly78, and danyelurdea777 with one take of 4 minutes, 6,012 pictures, none lost); A7S III at 24p and 29.97p (mlafx); FX3 at 24p and 29.97p (SamuelAleks, issue 15 there) and at 25p, 17 seconds (Titu63); FX3A at 29.97p, 375 pictures, none lost (Sanm7r, issue 8 of the FX3's kit) |
| 5K 3:2 | not yet | A7 IV (Max-Sum), with an earlier form of one step |
| 5.7K 3:2 | A7 IV (17 December 2026), A7C II in a try in RAM (issue 28), A6700 on PAL in a try in RAM (issue 41): smooth at one focal length, it stuttered heavily while the lens zoomed; another A6700 on NTSC in a try in RAM, at 24p in XAVC S-I 4K: two clips of 4 and 16 seconds, 4:2:2 10-bit, none repeated (garethharman, issue 43); an FX30 on NTSC in a try in RAM, at 24p in XAVC HS 4K 4:2:2 10-bit: four clips, the longest 10 minutes 49 seconds on a V60 card, 15,552 pictures, none repeated (turbojosh22, issue 44) | A7 IV and A7C II at 24p and 25p (an A7C II for more than six minutes: lucacuzzavaglio, issue 3 there); FX2s at 24p (zayday2255, Khromabberation) and at 25p (yanispap, 912 pictures); two ZV-E10 IIs at 24p; FX30s at 24p (one clip of 75 minutes, one of 57 in XAVC HS 4K) and at 25p; an A6700 at 25p with the read-out this item has now, in XAVC S-I 4K: 372 pictures, none lost (TaoirTTV, pull request 8 there), and A6700s with the kit's enlarged one (resaviewsgit, antodellarte) |
| 6.9K 1.6x | not yet | A7 IV at 24p (20 November 2026), with an earlier encoder step; the one here has not run |
| XAVC HS 4K at 24p on the FX30 | 4K 3:2, three clips of up to 720 pictures, and 5.7K (its own row), in a try in RAM (turbojosh22, issue 44). Nobody has reported a change to this format in movie mode | 4K 3:2: one FX30 recorded with the kit (ae-stardust, issue 12 there), three restarted when the format was changed in movie; gudelgado1's records with their own tool. 5.7K: 57 minutes 42 seconds in one take, 83,004 pictures, none lost (turbojosh22, issue 49 there) |
| XAVC S-I 4K | 5.7K at 24p on an A6700 (garethharman, issue 43; the row of 5.7K). Another A6700, with a card the camera calls too slow, stopped at once, with and without Open Gate (issue 41; the reason is on the page of `cardspeed-off`) | 5.7K at 24p on an A7 IV, and at 25p on an FX2, as 4K 3:2 too (yanispap, issue 7 there); 4K 3:2 on FX3s at 24p (Seibeltron, Titu63) and 25p (Stepz97, 1,428 pictures), and on ZV-E1s, NTSC and PAL, at 29.97p too (the row above); an A6700 on PAL with a V60 card and Maximapple's change to the recorder's card check (antodellarte, pull request 27 there): 4K 3:2 at 25p for up to ten minutes, and the kit's enlarged 5.7K at 25p, which started but lost pictures while zooming in; 4K 3:2 on gudelgado1's FX30 at 23.98p, 25p and 29.97p, with their own tool; 4.2K 3:2 on two ZV-E1s, by Jungly78's step: 84 seconds at 25p with all 2,100 pictures (Jungly78) and 14 at 23.98p with all 336 (i30mb1) |
| 4K 3:2 300M, 4K 16:9 300M (ZV-E1) | not yet | one ZV-E1, both in XAVC S 4K 140M 4:2:2 10-bit: 3:2 at 25p for 6 seconds, 16:9 at 29.97p for 5.5 seconds (Maximapple, pull request 38 there). Nothing else |
| HD from 6K | A6700 on PAL in a try in RAM: good clips with File Format on XAVC S HD, in the tester's words (issue 41). With XAVC S-I set the item did not take the choice: this size is made for XAVC S HD only | one FX30 at 59.94p: two clips of 6 seconds, with gudelgado1's own tool (pull request 34 there). Not at 50p, and not on an A6700 |
| the FX6 without `E95-311` | not yet | one FX6 with zayday2255's step (pull request 3 there), which also leaves out the lens correction, by other means than 4K 3:2 Dist.Off here |
| HD 10-bit (PAL) | not yet | A7 IV: 100 pictures a second, none repeated, the sound in step; the clips read as High 4:2:2 10-bit (Max-Sum, pull request 37 there) |

Everything the table does not name, a rate, a format or a camera, is emulated only.

## A size steps aside for settings it is not made for (issues 16 and 28)

A size changes what Sony's own mode of the rates in its name reads, over the whole width of the sensor, for normal recording. The table with the
picture's width and height serves every rate, though. So with a 24p size in place and 60p set, Sony's recorder looks for an encoder setting for 3840 x
2560 at 60p, finds none and does not open. On the way from stills into movie Sony takes that as fatal and the camera restarts; in movie it only does
not record. A tester's A7C II did both, and a tester's FX30 restarted at the moment 30p was chosen with its USB kit's 5.7K (that kit's issue 16).
The A7 IV's own matching code, run over its 4K recordings, shows it: with Off every one opens; with a size in place only those at the size's own rates,
and none in S&Q. Super 35 makes the sensor run in another mode, which a size does not change, while the recording side still expects the 3:2 picture.
Up to 0.3.1 the item looked at the File Format alone. Now it

- **takes a size only when everything fits:** the File Format, a frame rate that this size has in that format, no S&Q or time-lapse, no
  Super 35 on the bodies that can crop these modes (A7 IV, A7C II, A7CR, A7R V, FX2), and no RAW output to a recorder on the bodies that have it
  (below). A size chosen with other settings is refused, and not remembered;
- **goes Off by itself, before Sony's own step,** when one of these is changed, or movie is entered, with settings that do not fit. The camera
  then records as it does without the item;
- **remembers the size it had** and puts it in place again on the next way from stills into movie with settings that fit, or on stills when the
  menu is opened (FX3, FX3A and ZV-E10 II: on the next way from movie into playback). Until then the item reads Off, and in movie its name says where to go (below). Choosing Off, or taking the battery out, ends that.

How it steps in: Sony changes modes and formats through step objects, one after the other on a thread of their own. Each class of steps has a
table of functions, and the module points the one that runs the step at the block, for three classes (`sequence_mode_transition`,
`sequence_set_movie_format`, `sequence_set_movie_rec_param`) and on the bodies that crop also `sequence_set_apsc_mode`. The block does its
part and calls Sony's own function. None of Sony's code is changed. `src/steps.py` works out every setting, value and step from Sony's own
names in the body's file, and a wrong address in a body file ends the build. Which mode a step goes to is read out of the step itself. That place is checked twice: in Sony's function that
runs the step, and in the one that makes it.

What to know (the first three points are not for the FX3, FX3A and ZV-E10 II, whose way in is the next chapter):

- **Nothing is switched on while movie mode runs.** A size chosen there (the item shows it), or one that went Off there, is in place after stills
  and back to movie. An Off chosen there waits in the same way: the size still records until then.
- **While a choice waits, the item's name says where to go:** `Open Gate: go to stills` (on the FX3, FX3A and ZV-E10 II `Open Gate: go to playback`, on the
  FX6 `Open Gate: go to thumbnails`). Go there and back. In movie the plain name, `Open Gate`, means that the camera records with what the item shows.
- **After a switch-on with the dial on movie** the size is Off until you go to stills and back: Sony enters movie before the coprocessor's
  memory can take it.
- **From playback to movie** a size stays as it is or goes Off; it is not put in place there, because the 5.7K state changes the player.
- **Super 35 on Auto:** an APS-C lens put on in movie mode is seen on the next way into movie.
- **Only the rear screen shows a 3:2 size in its true shape.** The viewfinder of the A7 IV, A7C II, A7CR, A7R V, A6700 and FX2 shows the whole picture squeezed
  into 16:9, about a fifth too wide, and so does a monitor on HDMI, but not on the FX30 (next point). The recording is not affected. Measured on an FX2's viewfinder (yanispap, that kit's
  pull request 23) and seen on an FX30 over HDMI (that kit's issue 27). On the A7S III the item sets the viewfinder too. On the FX6 it leaves the camera's own
  screen alone, which shows the picture too wide as well: the USB kit's step for it gave a broken picture on two cameras.
- **On the FX30 HDMI shows the true 3:2 picture too,** by gudelgado1's step (`hdmi32`; fx30-open-gate-test, pull request 38), with the frames for focus and tracking. With HDMI Info. Display
  Off it has the monitor's full height and black at both sides; with it On it is smaller, between the camera's information. It ran on gudelgado1's FX30 with a recorder on HDMI, and on
  turbojosh22's through 57 minutes at 5.7K (issue 49 there). While a 3:2 size is on, Sony's De-Squeeze Display does nothing on HDMI with HDMI Info. Display On.
- **RAW output to a recorder** (over HDMI, on the FX6 over SDI) runs the sensor in modes of its own, and on several bodies these share their records with
  the ones a size changes. So the item goes Off when RAW Output is on and a recorder that takes it is connected. Connect the recorder before you go
  to movie, or set the item to Off first: what a size does when the recorder is plugged in during movie is not known. Two bodies have no RAW output: the A7 IV and A7C II.
- **ZV-E1: after a change from XAVC S-I 4K to XAVC HS 4K in movie,** go to stills and back before you record. One ZV-E1 restarted once in a recording after such
  a change (i30mb1, over USB). The cause is not known.
- Another File Format or rate that the size takes too, chosen in movie, can leave the sensor in the mode it was in. How the picture looks then,
  until movie is entered again, is not known.
- In the narrow list of a custom key the end of a row's name, the rate, is cut off.

This is emulated, but for one thing: on an FX30 a size chosen in movie went in after stills and back (turbojosh22, issue 44). No camera has shown yet that a size goes Off in time. It does not explain the FX3's restart (below), where the rate was right. `loader/DESIGN.md`
section 37 has the details, section 38 those of the new sizes and rates.

**The first test build of 0.3.2 (26 December 2026) did not see a change of mode, on any of the 13 bodies.** The item looked for the mode at a wrong place in Sony's step. On the FX3, FX3A, FX6 and ZV-E10 II a
chosen size never went in. On the other nine nothing was checked on the way from stills into movie, and a size that was waiting came back only when the item was opened on stills. Stormbreaker-248 found it
on their FX3 and in its program (issue 22). The versions here have the right place. turbojosh22 compared the two on an FX30 (issue 44): with that build a 5.7K chosen in movie was never recorded, with the right place
it went in after stills and back, without opening the menu. `loader/DESIGN.md` section 47 has the details.

**A waiting choice used to look like one that is in place.** With that test build a tester's A7R V showed `4K 3:2 (25p)` and recorded 3840 x 2160 (alexdknv, issue 16). We looked for every way in which
the item can show a size while the recorder runs at 16:9: in some hundred random orders of choices, dial turns, settings and sleeps, each one was a choice that still waited, made in movie or put
off by the wrong place above. So the item's name now says it. This too has only been emulated.

## The FX3, FX3A and ZV-E10 II: into open gate through playback

On these three a size does not go in on the way from stills into movie. That way restarted testers' FX3s and ZV-E10 IIs. Instead:

1. Set the camera to movie, then the File Format, the frame rate and SteadyShot (FX3 and FX3A: Off).
2. Choose the size. The item shows it, its name becomes `Open Gate: go to playback`, and nothing else has changed yet.
3. Press the playback button. Now the size goes in, while the sensor's picture is stopped.
4. Press the shutter button halfway to go back to movie, and record. The item's name is plain `Open Gate` again: the size is in place. Do not start an open-gate clip on the playback screen (below).

**Do steps 3 and 4 again after each switch-on and after each time in a stills mode.** The camera is then in its own 16:9 mode and the item reads Off, but it
remembers the size (its name says `go to playback`) until you choose Off or take the battery out. On stills no size is ever in place on these bodies. Everything else is as on the others: with settings a size is not
made for it is not taken, or goes Off.

**Why this way.** The coprocessor's program restarts the camera when eleven pictures of the sensor did not finish. By the reports of people who ran the USB kits, on the FX3
that depends on how movie is entered:

| Way into movie, FX3 7.02 | What happened |
|---|---|
| Steps put in place on stills, then movie | SamuelAleks: a restart three times of three (that kit's issue 15). Titu63: 16:9 or a green picture and a restart (the same issue). ProjectFaceroll: a restart twice of four times. From this menu: a restart each time (issue 22) |
| The same, after a few seconds in movie first | SamuelAleks: records. Titu63: a restart |
| Steps put in place with the camera in movie; the playback screen opens; the shutter button halfway | Titu63: "it worked every time", on NTSC and PAL, with clips at 24p and 25p. ProjectFaceroll: a clip at 25p, in the one try made. From this menu, the FX3 of issue 22 on PAL: two clips at 25p, no restart |

The third way is what the item does now. The FX3A has it as a precaution: its program is nearly the same and has the same stop at the same place. ImweBa and Sanm7r recorded on
theirs, over USB. sizzune goes from stills into movie, with [ImweBa's own loader](https://github.com/ImweBa/fx3a-open-gate/issues/5), which writes the same values: the live view
turns purple until the shutter button is pressed halfway (the next section's fault, by the look of it), and then it records at 24p and 30p. That camera did restart when open gate
went in on stills before the picture had settled after USB, and, with the USB kit's steps, in some recordings.

**On the ZV-E10 II do not expect too much.** Two cameras record when the state is put in place with the dial on movie and left there (Liancycling, giovaaaaar), and both crashed
after stills and back. The other eight with a clear report restarted, two of them also when it was put in place in movie (donisioloswijk122-oss, filmedbyroachy): for such a
camera the new way may change nothing. An eleventh one records in XAVC HS 4K at 24p with its owner's port (VariadAgency; a6700-open-gate-test, issue 13), whose sensor step is the
same, byte for byte; that port restarted donisioloswijk122-oss's camera. Why they differ is not known. With a monitor on HDMI, and two steps for HDMI that this item does not have
yet, a change of mode no longer crashed giovaaaaar's camera (that kit's issue 14).

**SteadyShot.** SonyHax found on their own FX3 that with SteadyShot Off in movies the restart did not come ([fx3-open-gate-research](https://github.com/SonyHax/fx3-open-gate-research)).
The FX3 of issue 22 was on Standard when it restarted, and on Off when it recorded. So start with Off. Titu63's and ProjectFaceroll's reports do not say what theirs was set to.

**One camera has run this way from the menu: the FX3 of issue 22** (Stormbreaker-248, 26 December 2026; 7.02, PAL, XAVC S 4K at 25p, SteadyShot Off, a try in RAM with this item alone). 4K 3:2 went
in with the four steps above. The camera recorded 3840 x 2560 twice, 456 and 984 pictures, all complete down to the last line, and with the item Off again a normal 16:9 clip. No pink picture, no restart.
Which of the three keeps the restart away there is not known: the way in, the cure for the receiver (next section) or SteadyShot Off. Not tried yet: 4.2K, NTSC, long takes and the installed loader. No FX3A and no ZV-E10 II has run it.

If yours restarts, set the item to Off, and tell us. The app can read why, before you switch the
camera off: *Read the log*, after the loader's three steps. `loader/DESIGN.md` sections 44 and 47 have the details.

## A band or a purple picture after going from stills to movie

With a size in place, up to 0.3.1 and in every USB kit so far, the live view could go wrong on the way from stills into movie: a pink strip above a black band at the
bottom (A6700), or a purple picture with a black bar (FX3: that kit's issue 9, MattMillerDP; A7S III: that kit's issue 3, aumenfilmco). Starting or
stopping a recording, or going from the screen to the viewfinder, cleared it until the next time. The recordings were not affected.

**Himpq found the cause and the cure** (a6700-open-gate-test, pull request 32). The receiver of the sensor's data has to be told how many lines a picture has. Two parts of
the coprocessor's program tell it: the picture's controller, and after it the one for the sensor's focus rows, from a table of its own (`ZafSgcTable`). Open
gate had changed the first one's table only, so the second gave the receiver the stock number of lines again. Himpq changed seven words of that table on their A6700,
set to PAL, and the picture stayed right through repeated changes, at both sizes.

`zafrec` does that on all 13 bodies. Sony's own pairs of records follow one rule, and by it the second record follows from the first one of each size. On the
A6700, with its USB kit's window, that gives exactly Himpq's seven words; the item's taller window has its own by the same rule. Sony's own two routines, taken from each body's program and run in an emulator, then give the receiver
the same numbers both times; without the step they differ in every 3:2 size. **Himpq's A6700 has run it, and from this
menu the FX3 of issue 22,** with no pink picture. It was in place on two more A6700s and an FX30 (issues 41, 43 and 44), whose testers name no such picture. Please tell us what your
live view does on the way from stills into movie.

**The FX6's item is offered when the camera starts with Rec Format's Frequency on 23.98.** The FX6 has no NTSC/PAL setting:
Frequency is the one setting, and 23.98 is the one rate the state is made for, so that is the module's condition. Started at
another frequency, the loader leaves the module out and says so; set 23.98 and start the camera again. The first module
(`ogmenu_fx6_v1`, in 0.3.0 and 0.3.1) tested the word of another setting, the flicker-reduction frequency, and was left out on a
tester's FX6V at 25p and at 23.98p (issue 18; the word was identified by Maximapple). Since `ogmenu_fx6_v2` the module reads the Frequency word,
and the builder checks that word against the camera's own file. Nothing of the FX6's menu has run on a camera yet.
`loader/DESIGN.md` section 35 has the details.

The FX6 has no stills mode. A choice is remembered there, and put in place on the next way from the thumbnails or from playback back to the
picture; until then the item's name reads `Open Gate: go to thumbnails`. The picture is stopped then, as when its USB kit writes; up to `ogmenu_fx6_v2` the block wrote while it ran. The steps go in in the
kit's order and come out in the reverse order. Formatting a card does not put a size in place. No menu yet on the A1, A1 II and A9 III, where no
3840 x 2560 clip has come out right so far (the A1 II's had colour bands; an A9 III recorded the whole 3:2 picture, but squeezed into a 16:9 file and
with manual focus), nor on the A7C (no open-gate state) and the A7 III (no start-up loader). `loader/DESIGN.md` section 29 has the details.

## Playing the clips in the camera

A 3:2 clip is taller than the clips Sony's player is made for. What stops it depends on the body and the size, so the steps are part of the
state that records the clip: they are in place while that size is chosen, and gone with Off. A clip of a size that is not chosen is refused by
Sony's own check, as before. **Play only the sizes in this table.** After "Unable to display" do not try the same clip again: on testers' cameras
a second try froze the player until the battery was out.

| Body | Clips | Steps in the state | What ran |
|---|---|---|---|
| FX2 | 5.7K 3:2 | `play57`, `play57end` (yanispap) | one 10-bit XAVC HS clip, 23.98p, 300 pictures, played to its end on one FX2 on NTSC, over USB (the FX2 kit's pull request 37) |
| A7 IV | 5.7K 3:2 | the same two, at its own places | emulated only |
| FX30 | 5.7K 3:2 | the same two, and `avdec8k` | one FX30 from this menu, in a try in RAM: its clip plays (turbojosh22, issue 44) |
| A7C II, A6700 | 5.7K 3:2 | the same two, and `avdec8k` | emulated only |
| ZV-E10 II | 5.7K 3:2 | the same two | **play them on a computer.** They play only while the size is in place and the dial on stills, and on this body no size is in place on stills (above). The two steps stay in the size for a clip that is started by mistake on the way through playback: without them a 5.7K clip froze a tester's camera (that kit's issue 14) |
| FX30 | 4K 3:2 | `avdec8k` | one FX30, over USB: the clips play and recording works afterwards; HDMI shows the picture stretched to 16:9 (that kit's issue 27). Two FX30s from this menu, each in a try in RAM: they play (issues 34 and 44) |
| ZV-E10 II | 4K 3:2 | none needed | one ZV-E10 II plays them, over USB (that kit's issue 14) |
| A7C II, A7CR, A6700 | 4K 3:2 | `avdec8k` | emulated only |
| ZV-E1 | 4K 3:2 | `avdec32` (Maximapple) | one ZV-E1 on PAL, over USB: a clip played at 3:2 (that kit's pull request 43) |
| A7S III | 4K 3:2 | `avdec32` (Maximapple) | emulated only |
| A7 IV, FX2 | 4K 3:2 | none needed | they play: the player opens its 8K decoder, which these clips fit |
| A7R V | 4K 3:2 | none | the player opens the same 8K decoder as the A7 IV's. 24p: not tried. 60p: on the one camera that played such clips they stopped at random with "Movie file error"; the files are whole and play on a computer |
| FX3, FX3A | any | none | **do not play them in the camera**: a second try after "Unable to display" froze testers' FX3s until the battery was out. The way into open gate opens the playback screen: go straight back |
| A7C II | 5K, 6.9K | `avdec8k`, as in its other sizes | **do not play them in the camera**, as on the others below |
| A7 IV, A7C II, FX2 | HD 10-bit | none | nobody has tried: play them on a computer |
| FX30, A6700 | HD from 6K | none needed | not tried. Apart from the sharper picture these are Sony's own Full HD clips |
| ZV-E1 | 4K 3:2 300M, 4K 16:9 300M | as 4K 3:2: `avdec32`; for the 16:9 one none | nobody has tried a clip with that many bits: play them on a computer |
| all others | 4.2K, 5K, 6.9K | none | **do not play them in the camera**: a tester's ZV-E1 could not show its 4.2K clips, and a repeat hung it |
| FX6 | 4K 3:2 | none | nobody has tried: play them on a computer |

- `play57` changes one word of `libmpr.so`, so that a 5760-pixel-wide clip gets the decoder's 8K type. `play57end` changes three
  instructions of the camera's running kernel image (av-cam), so that one late picture at the end of a clip is not an error.
- `avdec8k` gives the player the A7 IV's own 8K decode channel in place of one for 4096 x 2160: four instructions and one table entry
  of av-cam. `avdec32` makes that channel tall enough for 2560 rows: ten instructions.
- The block's code for these (`menu.c`, area `A_CODE`) is the FX3 kit's: one aligned 32-bit store per instruction through the
  kernel's own view, the cache cleaned and the instruction cache invalidated, the word read back, and the whole rest of the page as
  guard. It is memory only: a battery pull undoes it.
- The A7CR and A6700 kits have three more playback steps (`pbaspect`, `pbformat`, `pbmpr`). They are left out: the routines they
  change are the same, word for word, on the A7 IV, which plays 3840 x 2560 clips as it is, and on the FX30, which plays them with
  `avdec8k` alone.

**Two warnings come from the emulation, not from a camera.** An 8-bit (4:2:0) 5.7K clip can cost the camera its large picture
buffers until the battery is out, and no single place was found that refuses such a clip when it is opened. And with the dial on
movie the 5.7K recording state holds the same buffers the player needs. So: record 5.7K in 10-bit, and play 5.7K clips with the
dial on stills (ZV-E10 II: on a computer). The FX2 kit's own list adds: never use Recover Image DB on a card with 5.7K clips.

## What a clip says about itself

Beside the picture, a clip carries two descriptions of it: Sony's information file (`M01.XML` on the card, with a copy inside the MP4) and the codec
level in the MP4's header. In open gate both described Sony's own 16:9 picture. Every open gate size now carries two steps that put them right:

| | without the steps | with them, for example at 4K 3:2 |
|---|---|---|
| the information file | 3840 x 2160, `16:9` | 3840 x 2560, no aspect ratio (the FX3 of issue 22 wrote it so) |
| the level, XAVC S 4K (H.264) | 4.0 | the recording's own, 5.1 |
| the level, XAVC HS 4K (HEVC) | 4.1 | the recording's own, 5.0 |

- The width and the lines come from the camera's own table, where the size's encoder step has put them, and the level from the recording's own
  parameter set. So the same two steps serve every size, and a clip in one of Sony's own sizes stays as it was, byte for byte.
- **There is no aspect ratio, on purpose.** Sony's own reader of these files knows five: `4:3`, `16:9`, `256:135`, `512:389` and `mixed`. With
  `3:2` in the file, every question that reader is asked about the clip ends in an error, on all twelve bodies; without the text all is read as with
  `16:9`. The two numbers say what the picture is: 3840 x 2560 is 3:2.
- How: three calls inside `libmpr.so` lead to a short routine first (224 bytes; 168 on the ZV-E10 II, 88 on the A7S III), which does its part and goes
  on to the function Sony calls there. The A7S III has room for two of the three; its HEVC level comes from three changed words of Sony's own
  function. The routines lie in the unused end of the library's last code page. They go in before the calls and come out after them, like the
  hot-pixel step's (`hooks`). Memory only. The source and its emulator are in [src/clipinfo](src/clipinfo/README.md).
- Clips recorded before do not change, and the FX6 has none of this.
- HD 10-bit and HD from 6K have neither step: their picture is one of Sony's sizes, and size, shape and level are right without them. One thing is not in HD 10-bit. The MP4's header
  still calls the clip High, 4:2:0 8-bit, as Sony's 100p clips are; the picture stream itself says High 4:2:2 10-bit. ffmpeg goes by the stream. How other
  programs take it is not known.
- 4K 16:9 300M has neither step either. Size and shape are right; the MP4's header keeps Sony's level, 5.1 (5.0 in
  XAVC HS 4K), while the stream says 6.1, or 6.0 at 200 Mb/s.

**This form has not run on a camera.** jeromykovatana was the first to publish where the camera writes these things (zve1-open-gate-test, pull request 10).
Two forms made there have run, over USB, and this one is made from both: lynchseattle's on two A7R Vs (a7rv-open-gate-test, pull request 9) and Maximapple's `xml3x2` on a ZV-E1 and an A7 IV (their pull requests in nine kits). The files then said 3840 x 2560, and an ordinary
clip recorded afterwards was as usual.

## Known problems

**The FX3: the restart on the way into movie (issue 22).** A tester's FX3 7.02 on PAL, with the loader installed and XAVC S 4K at 25p: 4K 3:2 chosen in a still mode was
taken, and entering Movie then flashed pink, went black and the camera restarted, each time. After the restart the camera is stock again and the loader is still installed. The
item's 4K state is the USB kit's default one byte for byte, and the item put it in place the way that had restarted FX3s over USB too. It now has the way that held there (above:
into open gate through playback). The same report shows two more faults. The item took 4K 3:2 at 59.94p, a rate its state is not made for: it now looks at the rate too (above). And
it never says why it refuses a choice: that is still so.

The tester read the camera's log after another such restart, on 25 December 2026. It is the stop described for the ZV-E10 II below: eleven frames did not finish, and the
coprocessor's program stopped the camera on purpose. What keeps them from finishing is not shown. One candidate is the focus rows' table (above): on the FX3 it tells the receiver to expect 2,515
lines where open gate sends 3,059, and the restarts came with a pink picture. The item has the cure for that table. The other is SteadyShot, by SonyHax's finding (above). Whether the
restarts are gone, only a camera can show.

**The ZV-E10 II: most of these cameras restart with open gate.** The item puts its USB kit's default state in place, the taller sensor window with it. Over USB that window
restarted eight of the ten cameras with a clear report; two record (that kit's issues 2, 3, 4, 6, 7, 9, 14 and 17). The cameras' own logs name the reason: with the taller window
some frames do not finish, and after eleven of those the coprocessor's program stops the camera on purpose, which starts again at stock (read in that program by jeromykovatana and
donisioloswijk122-oss, issue 3 there, and by preston-inter, issue 9). The two that record have the state put in place with the dial on movie, and left there: on both, stills and back
to movie ended in a crash. So the item no longer goes in that way here, and no size is in place on stills. That may help a camera like those two. On one of the two the default
window, which the item has, gave a stretched 16:9 picture, and only the A6700's window a taller one. Liancycling adds: use 24p only, put the lens on first (a manual one without contacts is safest), and
do not change SteadyShot with a size in place. What makes it hold on some cameras is not known. The settings are not the reason: these cameras were set to 24p or 25p.

**The FX6: the error `E95-311`, and a black strip at the top.** With its USB kit's open gate both FX6s that recorded showed `E95-311`, with beeps and a blinking lamp, until they
were switched off: right after the sensor's step, after the last step, or ten seconds into a recording. Both went on recording (that kit's issues 1 and 2, zayday2255 and
Mininoob). Read in the FX6's coprocessor program, it is Sony's notice that a picture of the sensor did not come through in time; the program then starts the sensor's link
again. It comes once after each switch-on. The other cameras with this menu have the same routine but no code for this event, so nothing is shown there.
- **Both sizes keep the notice from being shown.** That is zayday2255's step (`e95quiet`; fx6-open-gate-test, pull request 3), which ran on their FX6. It does not bring a lost picture
  back, so look at your clips.
- **`4K 3:2 Dist.Off` is for clips with a black strip at the top.** On zayday2255's camera two of every four pictures had one, about 260 of the 2,560 lines; a clip of Mininoob's, checked here in all its 472 pictures, has none.
  zayday2255's step also leaves out the camera's correction of lens distortion, and so does this row (`nodist`). Straight lines can then look bent with a wide lens. That the
  correction makes the strip has not been shown. If your lens lets you switch off Sony's own Distortion Comp. setting, try that first, with `4K 3:2`.
- **The kit's `--fix` option leaves a setting behind.** It switches the correction off with a byte that the camera saves when it is switched off, so it stays off after a battery pull
  too. The row here changes three instructions instead, in memory only; in an emulator Sony's own code does the same with either. To clear the byte: choose a size, open the
  thumbnails and go back to the picture, set the item to Off the same way, then switch the camera off with the power switch.

**The FX30: the white line around the live picture can sit in the wrong place.** With the USB kit's 4K state on, a tester's FX30 showed
the thin white line that normally follows the whole 16:9 picture as a shallow rectangle at the top of it (that kit's issue 51). It is not in
the recordings, and it comes without the kit's screen and playback steps too. The item puts the same state in place, so expect the same.
None of the places this feature writes hold that line. Read in the FX30's own coprocessor program: it is not the focus area's frame and
not the shutter timing line for stills. The frame for auto framing is drawn the same way, a thin light line with a black edge, and it
scales its rectangle for 3840 x 2160 pictures only; but nothing found so far shows that frame on an FX30. The cause is open.

**SteadyShot: a rule the item left out, and a lead that did not hold.** The FX30's kit tells its users to keep SteadyShot on
Off or Standard, because Active asks for a larger picture than the open-gate records hold; the FX3 and A7S III kits ask for
"SteadyShot not on Active" when a dump of the 4K state is taken. The item's words say Off or Standard on the FX30 and A7S III, and since SonyHax's finding (above) Off on the FX3 and FX3A. On a ZV-E1 set to PAL,
4.2K clips were clean with SteadyShot on Off, Standard, Active and Dynamic Active (that kit's report).

For a day this was also a lead on the restart. The FX3's coprocessor picks a second set of drive modes (`0x28c0` and `0x2820`
beside `0x8c0` and `0x820`) when one word of its state is 2 (read in the FX3 7.02's own program, first pointed out by
Maximapple on issue 22), and one kit's notes name that set SteadyShot Active. It did not hold: the tester's camera was on
Standard at both restarts, Maximapple found nothing in the FX3's program that sets that word, and the A7R V kit's notes read
the same set as the raw modes. It is the set for RAW output to a
recorder: the camera's own menu code asks for it with RAW Output on and such a recorder connected.

## A setting the 5.7K choice used to leave behind

5.7K, 5K and 6.9K need the coprocessor's four scaler units where 4K takes two. The kits' 5.7K step asks for them with a byte of the
coprocessor's settings block, and so did this item up to 0.3.1. The camera saves that
block at a normal switch-off and loads it at each start, so the byte outlived a battery pull. With it still set, the coprocessor's rule for
the scaler units ends in an error for modes that run on fewer: on a tester's FX30, S&Q in HD at 240 fps restarted the camera until the
byte was put back (fx30-open-gate-test issue 31; jeromykovatana found the cause). That camera's dump showed the byte at 3 with every
other place at stock; with 0 written over USB and a normal switch-off, 240 fps worked again. Two things are different now:

- the states leave the byte alone. They change one instruction of that rule in the coprocessor's memory, so it answers "four"
  for full-frame 4K movies, and for nothing else. The rule was run on each body's own code for 2,400 inputs: every other answer it
  gives is as before, and no input ends in the error that did not before. Memory only, so a battery pull undoes it. Two A6700s and an
  FX30 have recorded 5.7K with it (issues 41, 43 and 44). On the FX30 the byte read 0 after that, with the item on Off, the power switch and a battery pull;
- a byte left at 3 is accepted when the item looks at the camera, and the next choice you make puts the camera's own 0 back. This is on
  the A7 IV, A7C II, FX2, FX30, A6700 and ZV-E10 II, whose USB kits leave the same byte. The FX6's item does it for another byte, which its USB kit's `--fix` option leaves (above).

**To clear a left-over byte:** choose any size once, set the item back to Off, and switch the camera off with the power switch, so
that the camera saves the 0. On the ZV-E10 II do both in movie, and open playback and go back after each: that is when a choice is written there. From the menu this is
emulated only; the same two steps over USB cured that FX30. The block's emulator also refuses any state that writes into one of the coprocessor's saved areas.

## Hot and dead pixels

Every sensor has pixels that are always too bright or too dark. The camera keeps lists of them and hides them in every picture. Its lists for movies
hold the rows of the 16:9 picture only, so in open gate they miss, and dead and hot pixels show. Several USB kits have an optional step for it,
`ddxbase` by Maximapple: a short routine in a free place of the coprocessor's program, then the branches that send the camera's own code into it. In open
gate the camera then takes its lists of the whole sensor; its own modes are left alone. Every open gate size of the bodies below carries it. A body file puts
those two steps into a state:

- the state's level 16 names them after the output size (`l16 = [output size, cave, commit]`);
- `order` keeps the kit's order, the routine before the branches, and the block writes in that order toward a gate and in the
  reverse toward Off and when a write fails (`menu.c` RANKED, as on the FX6);
- `hooks = [[cave, commit]]` names the pair: the builder refuses an order that has the branches first, and the block's emulator
  looks after every write of every case that no branch is in place without the whole routine (a control with the order
  turned round is caught).

**The A7R V, A7CR, A6700 and ZV-E10 II have a second step with it (`ddxcopy`),** because `ddxbase` alone corrects the wrong pixels there:

- On the two 61-megapixel bodies 4K joins 2 x 2 pixels of the sensor to one. The lists name the single ones, so the places are wrong all over the picture.
- On the other two the picture begins at column 134, and the hardware counts that edge in fours. Every correction lands 2 pixels too far to the right.

This came out when the contributed steps (a7rv-open-gate-test pull request 7, a6700-open-gate-test 26, zve10ii-open-gate-test 12) were run in the cameras'
own programs. Maximapple had met the second fault on the FX30 and cured it in that kit's step. `ddxcopy` is Arcane Lantern's, written after it: it moves
the places by those 2 pixels, and on the 61-megapixel bodies first takes each to the joined pixel it belongs to, by the rule of Sony's own code. Its
source, its emulator and what they showed are in [src/hotpixel](src/hotpixel/README.md).

| Body | What ran over USB, by the kits' reports |
|---|---|
| FX30 | testers' FX30s (that kit's issues 46 and 49) |
| ZV-E1 | its author's camera, 25p: the very bright pixels of a dark clip went from 92 to 0 (that kit's pull request 49) |
| A7S III | a tester's camera, one body, 3840 x 2560, applied from the Mac kit: "the pixel fix seems to work", with a clip (that kit's issue 31, interlandim) |
| FX2, A7 IV, A7C II, A7R V, A7CR, A6700, ZV-E10 II | emulated only |

On the A7R V it serves 24p, 25p and 30p. It leaves the mode of 60p and 50p alone, so there such pixels can still show.

On the FX30 three words of Maximapple's routine are changed. With the four older lenses named above the camera uses another sensor mode at 50p, which the routine did not know: run in
the camera's own program, nearly every correction missed there. With the change they are right, and every other mode comes out as before.

From the menu the steps were in place on two FX30s and two A6700s, each in a try in RAM (issues 34, 41, 43 and 44); their testers do not mention such
pixels. On the other bodies the menu's step is emulated only. The FX3 has a design for it that is not in the menu yet (it waits for
issue 22); the FX3A and FX6 have none.

**The FX2 has its own routine.** The places are those of the FX2 kit's pull request 31 (Maximapple). The routine proposed there takes over
from 2,408 rows on, which is the normal 16:9 read-out of the 12-megapixel cameras. The FX2 reads 3,958 rows in normal 16:9 movies, so run in
the FX2's own code that routine acts there as well. The one in the menu keeps the A7C II's conditions, whose rows are the same: only above
3,958 rows (open gate reads 4,688), only when the stored list was made for another height, never when it is a full-sensor list already. It
is not a copy of the A7C II's either: the FX2's table key has a sixth byte that the routine must write. In the camera's own code, run in an
emulator, every marked pixel is found in open gate, NTSC and PAL, in all parts of the picture and all four flips; normal movies, the crop
mode and stills come out exactly as without it.

## How it is built

**What it changes (the A7 IV):** the card holds two modules, one for NTSC and one for PAL: the camera applies the one for its own setting (each
starts with a WHEN record on the camera's NTSC/PAL state). The item's block keeps the chosen state, puts it back after the power switch, takes it
out for settings it is not made for (above), and puts the raw write buffer's words itself. Every open gate state also carries the kit's hot-pixel step and
the steps for the clip's information, and 5.7K 3:2 the two steps that let its clips play in the camera.

**Every body.** `ogmenu_v7` on the A7 IV was the first design. Every module since is built by `src/ogmenu.py` from a body file
(`src/bodies/<MODEL>-<FW>.toml`: every place the block uses in that body's camera application, each checked against the body's own files when it
is built) and the body's USB kit (its steps, as states with their own status). `src/menu.c` is one source for every body; a body's layout says
how its menu code keeps leaves and rows. Each body's modules pass its block cases (`src/emu_block.py`), Sony's own menu code of that body run in
an emulator with the block (Arcane Lantern's research tools), and the start-up loader's emulation with the menu on its card (`loader/emu/`).
`ogmenu_v7` stays in this repository's history as the way back on the A7 IV. The checks when it is built and each time the recipe runs:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file: a guard's bytes and a write's old
  bytes are read back from it, a pointer's old value is the file's relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here. The tables of
  the sizes lie in data pages behind the block's own, with a sum the block checks before it uses them.

**Which formats and rates a size takes** stands in the body file, per state:
`takes = { "XAVC HS 4K" = ["24P"], "XAVC S 4K" = ["24P", "30P"] }`. The row's name in the menu ends with these rates, and the emulator tries every
rate of every format against it.

**A row in Sony's own shape** has `shape = "16:9"` in the body file (HD 10-bit, HD from 6K, 4K 16:9 300M). It has no output size step, and the block then leaves the rear screen and the
raw write buffer as they are at Off (`menu.c` TALL). HD from 6K changes the coprocessor's memory alone. The power switch clears that, so on stills, or on the next way into movie, the item
puts it in place again.

**The way in through playback** (FX3, FX3A, ZV-E10 II) is one line of a body file, `way_in = "playback"`. The block is then compiled with another run function for Sony's mode step
(`menu.c`, FROM_PLAYBACK). The builder takes the line only for a body whose sizes leave the player's instructions alone, or name the one step that changes them (`[player]`, on the ZV-E10 II). The
emulator runs all the other cases on a block with the usual way in, and cases of its own on the block that goes on the card.

**The third row on the FX3, FX3A and FX30.** These bodies have no free leaf in Movie Settings, so the item takes over a hidden one, Viewfinder
Magnifi., which has two rows. The third row, and the FX30's fourth, is borrowed from another hidden leaf of Sony's menu (`moved` in the body file). That leaf stays
hidden: Sony's own menu code, run with the item in place, does not show it.

**The item waits in every File Format Sony waits in (issue 27, found by Maximapple).** The item follows the greyed-out state of
Sony's own Rec Frame Rate, which the camera application keeps as one word per File Format. It read the words of XAVC HS 8K and
XAVC HS 4K and not the one of XAVC S 4K, so in that format the item could be changed while the camera recorded. All bodies with
Movie Settings now read the third word as well (the FX6 has its own rule and is not touched). XAVC S-I 4K, which came in after that, needed its own word in the
same way: our own check found that before any version with it was published. Without it a choice made while such a clip was being recorded would have been
noted for later instead of refused (nothing is switched on in movie). So the item now reads the word of every File Format the camera has. The builder looks
in the camera's own file which format each one belongs to, and finds every one Sony has there: a list that lacks one ends the build.

**The getter's short memory (the A6700 and the FX30).** Sony's menu asks the item for its value each time
it draws the page. Each answer set the block up to read the camera: it opened `/dev/mem`, took a transfer buffer and read the
coprocessor (138 transfers on the A6700, in the version before). A tester's A6700 was slow to scroll Movie Settings with the item listed (issue 4). On a
tester's FX30 the item took seconds from one option to the next, and a choice sometimes needed a second press (grlessa, issue 40; 111 transfers
there, 84 up to 0.3.1). A body file can ask the block to keep its answer for a short time (`appfw.get_cache_ms`). The A6700's asked for one second first.
With that, another A6700's menu was fine at first and slow after movie and back (antodellarte, issue 41): on an open page the block still read the camera once a
second, 191 transfers each time on PAL. Both bodies ask for half a minute now:

- the answer is kept only after a whole read that found one settled state (no error, the three levels equal, nothing put right
  in that call, no commit running or started meanwhile);
- it is dropped when Sony builds the main menu, at every change of the camera's mode (the power switch is two of them), when a
  commit starts and when a commit fails; a commit that is taken keeps its own state;
- it is given only while the choice and the settings ask for the same as when it was read. So a File Format that does not fit still
  puts the item Off at once;
- when the camera's clock cannot be read, or went back, the camera is read each time, as before.

Confirming a size on stills still takes a moment: the item then reads every place of the size, also when it is in place already. On turbojosh22's FX30 that was a second or two (issue 44), for 165
transfers in the emulator. So the 111 of one answer may well be what made the pages slow on the other FX30. A choice in movie reads nothing; it is only remembered.

The idea of keeping the answer is Maximapple's (their branch `feat/ogmenu-cache-get`). The code here is a smaller form of it: one
word of the data page, compiled only for a body that asks. It is
not shown on a camera yet, neither that the reads are what makes the pages slow nor that half a minute cures it. `loader/DESIGN.md`
sections 33.2 and 47.1 have the details.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/open-gate-menu/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
