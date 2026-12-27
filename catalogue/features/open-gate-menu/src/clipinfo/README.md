# Open gate clips that say what they are (clipinfo)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../../../LICENSE) and [NOTICE](../../../../../NOTICE).

Two steps for each of twelve camera bodies. Every open gate size of the Open Gate menu item carries them. (The rows in Sony's own 16:9 shape, HD 10-bit, HD from 6K and the ZV-E1's 4K 16:9 300M, do not: size and shape are right there without them.) They change Sony's `libmpr.so` in the camera's memory only. Nothing is saved.

**Status: one camera has shown the first of the two things.** On Stormbreaker-248's FX3 a 4K 3:2 clip's XML says 3840 x 2560 (this repository, issue 22). Nobody has looked at the level in the header yet. All the rest is emulated on a PC, alone and with the bytes that the finished menu item writes. Two earlier forms by other authors have run on cameras (see "What ran on a real camera").

## What changes

A clip recorded with Open Gate holds, for example, a 3840 x 2560 picture. Without these steps two things in it say something else:

| | without | with the two steps |
|---|---|---|
| the clip's XML (the `M01.XML` file and its copy in the MP4) | `pixel="3840" numOfVerticalLine="2160" aspectRatio="16:9"` | `pixel="3840" numOfVerticalLine="2560"` |
| codec level in the MP4 header, XAVC HS 4K (HEVC, `hvcC`) | 4.1 | the stream's own |
| codec level in the MP4 header, XAVC S 4K (H.264, `avcC`) | 4.0 | the stream's own |
| codec level in the MP4 header, XAVC S-I 4K (H.264, `avcC`) | 5.1 | the stream's own |

The stream's own level, as the encoder's tables have it with the menu item's bytes in them. XAVC HS 4K is at 23.98p; 3840 x 2560 also at 50p and 59.94p on the A7R V, and at 50p on the FX30 and A6700. The other two formats are at 23.98p and 25p; 3840 x 2560 (not on the ZV-E10 II) and 4224 x 2816 at 29.97p too, 4992 x 3328 at 29.97p only. XAVC S 4K at 3840 x 2560 is also at 50p on the FX30 and A6700. Which body has which is in the item's [README](../../README.md).

| size | bodies | XAVC HS 4K | XAVC S 4K | XAVC S-I 4K |
|---|---|---|---|---|
| 3840 x 2560 | all twelve | 5.0; 5.1 at 50p and 59.94p (A7R V); 6.0 at 50p (FX30, A6700) | 5.1; 6.0 at 50p (FX30, A6700) | 5.1; FX30: 6.0 (not on the A7S III and ZV-E10 II) |
| 3840 x 2560, 300M | ZV-E1 | 6.0 or 6.1 | 5.1, 6.0 or 6.1 | - |
| 4224 x 2816 | A7S III, FX3, FX3A, ZV-E1 | 6.0; ZV-E1: 6.0 or 6.1 | 6.0; ZV-E1: 6.0 or 6.1 | 6.0 (ZV-E1 only) |
| 4992 x 3328 | A7 IV, A7C II, FX2 | - | 6.0 or 6.1 | - |
| 5760 x 3840 | A7 IV, A7C II, FX2, FX30, ZV-E10 II, A6700 | 6.0 or 6.1 | 6.0 or 6.1 | 6.0; A6700: 6.1 (not on the FX30 and ZV-E10 II) |
| 6912 x 2880 | A7 IV, A7C II, FX2 | 6.0 or 6.1 | 6.0 or 6.1 | - |

"6.0 or 6.1": 6.1 where the encoder's step goes up to 300 Mb/s, in the highest bit rates of a format. The header now says the same as the stream in every one of these cases. The A7 IV kit's USB steps for 50p and 59.94p (3840 x 2560 and 4672 x 3120) give the stream 6.0 in both codecs; the routines copy that too.

One pair serves every size, rate and format: the routines read the size from the camera's own parameter table, where the encoder's step has put it, and the level from the stream itself (only the A7S III's HEVC level comes another way, see "How it works"). Clips in a size Sony records itself stay as they are, byte for byte: HD, 4K 16:9, DCI 4K, 8K and the proxy clip.

### Why there is no aspect ratio, also for 6912 x 2880

Sony's own XML reader knows five texts: `4:3`, `16:9`, `256:135`, `512:389` and `mixed`. The answer is the same on all twelve bodies:

- With `3:2` or `12:5` the file is read, but every question about it ends in an error (code 3): basic information, shot marks, clip status, writing it back. The function behind the clip list and "Recover Image DB" (`mpr::GetRecordInfo`) then gives no record for the clip.
- Without the text everything is read as with today's `16:9`: the same record, the same marks, and it can be written back.

So the text is left out for every open gate size. The two numbers say it: 3840 x 2560 is 3:2 and 6912 x 2880 is 12:5, with square pixels. Other programs were not tried here.

Clips that already say `3:2` (made with an earlier form on an A7R V) play in the camera, says that report. What the clip list or "Recover Image DB" makes of them on a real camera is not known.

## How it works

Three calls in Sony's code get another target (two on the A7S III). Each routine does its small job and goes on to the function that Sony's code wanted to call.

1. **XML size.** In the function that sets up the clip's XML, once when a recording starts. If the clip is 3840 wide and its parameter row has more than 2160 lines, the routine puts in the row's width and lines and takes the aspect ratio out. XAVC S-I 4K has a row of its own (row 9). XAVC S 4K and XAVC HS 4K share the size of row 0.
2. **H.264 level.** In the function that adds an SPS to a track. The level is the fourth byte of the SPS. This serves XAVC S and XAVC S-I.
3. **HEVC level.** In the function that adds a VPS, SPS or PPS to a track. The level is byte 16 or 17 of the SPS. A value that is no level from 4.0 to 6.2 is not copied.

The source is `clipinfo.S`. Why it is safe in the recording thread:

- No stack, no lock, no loop, and no call that could fail. It changes three scratch registers (x9 to x11), which any called function may change, and the few bytes named above.
- Each entry is one aligned instruction, a `bl` that becomes another `bl`. ARM allows that change while another processor core runs the same place: it sees the old call or the new one.
- The first step puts the routines in place, the second the calls. Taking out goes the other way round. The tables enforce this: the calls are refused without the routines, and the routines can not go while a call leads to them.

**The A7S III** has room for two routines only. There the HEVC level comes from Sony's own level function, with three words changed. That function knows 2160, 4320 and 1080 lines, and says 4.1 for anything else. With the three words it gives its answer for 4320 lines (6.0 at every bit rate of 4K) from 2816 lines on, and its answer for 2160 lines (5.0 up to 29.97p) for any other number it does not know. That is what the stream says at 4224 x 2816 and at 3840 x 2560.

| place | Sony's word | now |
|---|---|---|
| `0x2239e4` | `021c8252` `mov w2, #4320` | `02608152` `mov w2, #2816` |
| `0x2239ec` | `40020054` if the lines are equal to w2: to the answer for 4320 lines | `42020054` if they are equal or more: to the same place |
| `0x2239f4` | `61060054` if they are not 1080: to "4.1" | `21030054` if they are not 1080: to the answer for 2160 lines |

- Sony's own sizes keep their level, 8K too. Only the two functions that fill `avcC` and `hvcC` of a new file call the level function (the proxy clip's file too), and Sony's own set-up of such a file knows 720, 1080, 2160 and 4320 lines only. So nothing of Sony's comes with 2816 to 4319 lines.
- One word is a `mov`, two are conditional branches. For those ARM does not promise a safe change while another core runs the same place. Each is one aligned word, and the menu item writes them only while no movie is being recorded, so the function is not in use then.

### What was taken from which contribution

The first to publish these places was jeromykovatana, on 27 November 2026 for the ZV-E1, A7S III and FX3 and on 2 December for the FX30: where the size goes into the XML, that the aspect ratio can be left out because Sony's list has no 3:2, and the comparison that gives a taller picture too low a level. Both forms below are at these places.

| | lynchseattle (`xmlmeta_a7r5_v1`, `codeclevel_a7r5_v1`) | Maximapple (`xml3x2_*`) | this pair |
|---|---|---|---|
| bodies | A7R V | nine kits, not the A7CR and the FX30 | twelve bodies |
| aspect ratio | `3:2` | left out | left out |
| XAVC S-I size | from its own row | from the row of XAVC S | from its own row |
| level | H.264 and HEVC, as for 2160 lines | H.264 only, as for 2160 lines | H.264 and HEVC, copied from the stream (A7S III: HEVC from Sony's level function, see above) |
| entry | a load and a store that become branches | a load that becomes a branch | a call that becomes another call |
| place of the code | relocation records | relocation records | the empty end of the code's last memory page |

"As for 2160 lines" is right for the menu item's 3840 x 2560, on the A7R V at 50p and 59.94p too. It is not right for 50p on the FX30 and A6700 and for XAVC S-I on the FX30, where the stream says 6.0, or for the larger sizes, where it says 6.0 or 6.1. They need another answer.

## Places

Every body's `libmpr.so` is a different file. All addresses are file offsets, which are the addresses in the library's first segment too.

| body | `libmpr.so` (SHA-256, start) | free place | room | used |
|---|---|---|---|---|
| A7 IV 6.02 | `1a7a8007828810f9` | `0x2e9e44` | 444 | 224 |
| A7C II 2.01 | `4fb6d886c1ac6203` | `0x2e4534` | 2764 | 224 |
| A7CR 2.01 | `f6f8682705bff072` | `0x2e4534` | 2764 | 224 |
| FX2 1.01 | `c749bfaf0bf66421` | `0x2e465c` | 2468 | 224 |
| A7S III 5.01 | `59ea134f5a401663` | `0x2eafa4` | 92 | 88 |
| FX3 7.02 | `9aeef3b9edb3d011` | `0x2e192c` | 1748 | 224 |
| FX3A 2.02 | `db4e1734f0f40f73` | `0x2e192c` | 1748 | 224 |
| ZV-E1 2.02 | `e45dde41291cf45d` | `0x2c7ee4` | 284 | 224 |
| A7R V 4.00 | `ba1aa289a142c2d0` | `0x2e82a4` | 260 | 224 |
| FX30 6.01 | `2ba4e927c2f9eef1` | `0x2e195c` | 1700 | 224 |
| ZV-E10 II 1.02 | `8adab656b6ee3e2c` | `0x2bcf54` | 172 | 168 |
| A6700 2.00 | `95756ae25a7ca0fb` | `0x291484` | 1252 | 224 |

The three calls ("place: Sony's target to ours") and the parameter table:

| body | XML size | H.264 level | HEVC level | table |
|---|---|---|---|---|
| A7 IV | `0x253004`: `0x23aef8` to `0x2e9e44` | `0x1d7360`: `0x20e624` to `0x2e9e78` | `0x1d78d4`: `0x20eac8` to `0x2e9ebc` | `0x2d32b8` |
| A7C II | `0x24f674`: `0x237568` to `0x2e4534` | `0x1d3a54`: `0x20ad18` to `0x2e4568` | `0x1d3fc8`: `0x20b1bc` to `0x2e45ac` | `0x2cdb08` |
| A7CR | `0x24f674`: `0x237568` to `0x2e4534` | `0x1d3a54`: `0x20ad18` to `0x2e4568` | `0x1d3fc8`: `0x20b1bc` to `0x2e45ac` | `0x2cdb08` |
| FX2 | `0x24f7cc`: `0x2376c0` to `0x2e465c` | `0x1d3bac`: `0x20ae70` to `0x2e4690` | `0x1d4120`: `0x20b314` to `0x2e46d4` | `0x2cdc58` |
| A7S III | `0x254138`: `0x23c02c` to `0x2eafa4` | `0x1d8494`: `0x20f758` to `0x2eafd8` | three words in Sony's level function: see "How it works" | `0x2d4408` |
| FX3 | `0x2502a4`: `0x238234` to `0x2e192c` | `0x1d471c`: `0x20b9e0` to `0x2e1960` | `0x1d4c90`: `0x20be84` to `0x2e19a4` | `0x2cb108` |
| FX3A | `0x2502a4`: `0x238234` to `0x2e192c` | `0x1d471c`: `0x20b9e0` to `0x2e1960` | `0x1d4c90`: `0x20be84` to `0x2e19a4` | `0x2cb108` |
| ZV-E1 | `0x238130`: `0x22005c` to `0x2c7ee4` | `0x1bc55c`: `0x1f3820` to `0x2c7f18` | `0x1bcad0`: `0x1f3cc4` to `0x2c7f5c` | `0x2b2cf8` |
| A7R V | `0x252e68`: `0x23ad5c` to `0x2e82a4` | `0x1d7204`: `0x20e4c8` to `0x2e82d8` | `0x1d7778`: `0x20e96c` to `0x2e831c` | `0x2d1658` |
| FX30 | `0x2502d0`: `0x238260` to `0x2e195c` | `0x1d4748`: `0x20ba0c` to `0x2e1990` | `0x1d4cbc`: `0x20beb0` to `0x2e19d4` | `0x2cb138` |
| ZV-E10 II | `0x22d960`: `0x215960` to `0x2bcf54` | `0x1b1e60`: `0x1e9124` to `0x2bcf88` | `0x1b23d4`: `0x1e95c8` to `0x2bcfb0` | `0x2a7f80` |
| A6700 | `0x21b5d4`: `0x20386c` to `0x291484` | `0x1a0bf8`: `0x1d7df8` to `0x2914b8` | `0x1a116c`: `0x1d829c` to `0x2914fc` | `0x27e590` |

### Why these places

`clipinfo_places.py` finds each place in the body's own file. The A7 IV is the model: its instructions are compared, without the parts that depend on where things lie. No address is carried over from one body to another. If anything does not fit, that body gets no steps. `places.json` has the reason for every single function.

- **XML size call.** The last call of the block that fills in width, lines and aspect ratio. All 126 instructions up to there are the same on every body, and they are there once. The function has one caller, the recorder.
- **H.264 and HEVC calls.** In `add_sps` and `add_nal`, all of whose instructions (66 and 62) are the same on every body. Each has one caller, the function that takes parameter sets from the recorder.
- **Parameter table.** By its exported name, `mpr::g_videoParamComb`, with Sony's own rows, and used by `mpr::SetEncOpenParam`, which opens the encoder.
- **Free place.** The zeros between the end of the library's code segment and the end of its last memory page (on the A7R V and the A6700, up to where the file's next part begins). Memory comes in pages of 4096 bytes, so this rest is loaded as readable and executable with the code. The finder searches the whole library for anything that leads there: branches, addresses in one part or two, loads, relocations, symbols, sections and headers. There is nothing, on any body. No other kit step for that file uses the place. Its zeros are part of the guards: if anything else is there, nothing is written.
- **A7S III and ZV-E10 II.** Only 92 and 172 bytes are free. They have a shorter form that goes by the lines of the clip's track, not by the parameter table. For every size these two bodies have, these routines give the same result.
- **The A7S III's three words.** Its level function is the A7 IV's, all 160 instructions. In it the finder looks for the one place that compares the lines with 2160, 4320 and 1080, follows each branch, and reads there what the answer is. It also follows every way through the switch in Sony's set-up of a file, for the numbers of lines that can come.
- **FX3, FX3A, FX30 and A6700.** Sony's compiler made another form of the level function there (and of its neighbour on the A6700). There the callers decide which function it is. This pair does not change it.

## In the menu item

Each body's file (`src/bodies/*.toml`) has both steps in every size's `l19` and in `order`, right after the encoder's steps, the routines before the calls. `hooks` names the pair, so that the builder and its tests hold the two together. For the other `libmpr.so` steps the place in `order` does not matter: none touches the same bytes.

Toward a size the encoder's bytes come first, then the routines, then the calls. Toward Off it goes the other way round. Nothing in between can do harm: without the calls a clip says what it says without the pair, and with a call in place and Sony's own rows in the table the routines do nothing. The A7S III's three words go in one after the other: with the first and not yet the second, the level for 8K would be wrong, but this body records no 8K, and nothing is being recorded then. The tables change nothing in `av-cam.bin`; their one row for it is a guard from the kit's own encoder step.

## Checked on the PC

**The pair alone.** `emu_clipinfo.py` runs each body's own `libmpr.so` in Unicorn. Last run, all twelve bodies: 98,466 checks, 0 failed.

| part | what was compared | per body |
|---|---|---|
| tables | guards and places fit the file; the order of the two steps is enforced; no other table of the kits touches the same bytes | 4 to 30 other tables |
| routine | each routine alone, at the edges of every test in it | 918 to 2,216 runs |
| xml | the XML writer, every format with a name, with and without the change; Sony's sizes byte for byte the same; five open gate sizes; the kits' real encoder steps | 163 formats and 122 open gate texts on the A7 IV |
| level | Sony's level function with the settings the camera's own MP4 set-up hands to it | 165 settings on the A7 IV |
| mp4 | whole MP4 files by the camera's own writer, H.264, HEVC 4:2:2 and 4:2:0, 3840 x 2560 also at 50p and 59.94p; in open gate files only the level byte differs | 254 files on the A7 IV |
| reader | the camera's own readers on today's clip and the new one: same record, same marks, same text written back | 3 whole clips, 5 sizes |
| half | the routines alone, and with every selection of the calls: each does its own part or nothing | 24 states, 216 clips |

Does the test notice a mistake? Each instruction of the routines was broken in five ways: 598 of 600 broken forms were noticed, and the other two do the same as the right one. Each call was also left out or led to a wrong routine, on the FX2 and the A7S III: all 13 were noticed. The A7S III's three words were each left out, made wrong by hand and tried with every single bit changed: 154 of 158 were noticed, and the other 4 give the same answer for every number of lines.

**With the finished item's bytes.** `check_menu.py` takes the bytes that the item writes for every size, from its own builder, and shows that the built camera file has the same tables. The menu's own program is not run here; that is the job of `src/emu_block.py`. Last run, twelve bodies, NTSC and PAL, 66 sizes, nine of them in Sony's own shape: 117,795 checks, 0 failed.

| part | what was compared |
|---|---|
| menu | the routines are one write, each call a write of its own after them; Off holds the camera's own bytes; the built file has the same tables |
| stream | the picture size and the level that the encoder's own tables give each File Format and rate of the size: the table above |
| xml | the clip's XML of every such format: the size's width and lines, no aspect ratio, everything else Sony's |
| mp4 | whole files, 3,851 in all: the size in the track header and the codec's entry, and the level of the stream in the header |
| others | Sony's own sizes and the proxy clip while a size is on: the same with and without the pair |
| reader | the camera's record of such a clip: the same with and without the pair |
| own | a row in Sony's own shape changes nothing in `libmpr.so` |

This is where XAVC S-I is shown at all its sizes (3840 x 2560, 5760 x 3840 and the ZV-E1's 4224 x 2816), 4992 x 3328 with its real encoder step, and 3840 x 2560 at 50p (A7R V, FX30 and A6700) and 59.94p (A7R V). Mistakes put in on purpose on the A7 IV, the A7S III, the A7R V's 59.94p size and the A6700's 25p and 50p size (a call, one of the three words, a row, the track's size or the encoder's tables left at Sony's bytes) were noticed wherever a clip of that size uses the place. (The A7R V's 59.94p size is HEVC only: XAVC S-I's row and the track size of H.264 do nothing there.)

What the emulation does not show: a real recording on a real card (the recorder's program around these functions is not run), the playback screen, the clip list itself, other programs, the camera's own memory (that the free place can be run there follows from the file format and Linux, not from a test), and what happens when a recording and a write meet. The menu item writes only while no movie is being recorded.

## What ran on a real camera

This pair, from the menu: Stormbreaker-248's FX3 7.02 on PAL, 2026-12-26, XAVC S 4K at 25p: "The clip's XML says 3840 x 2560 as well." The level in the header is not reported. The forms it builds on:

| who | body | when | form | what was seen |
|---|---|---|---|---|
| lynchseattle | A7R V 4.00, NTSC and PAL | 2026-12-08, 12-09 and 12-11 | `xmlmeta_a7r5_v1` (text `3:2`), `codeclevel_a7r5_v1` | XML 3840 / 2560 / `3:2`; `hvcC` 5.0 (4.1 before); `avcC` 5.1; one take of 3:03 minutes; put back; the camera played a clip after a cold start, without the steps |
| lynchseattle | A7R V 4.00, NTSC | 2026-12-17 | the same, with their steps for 59.94p ([pull request 10](https://github.com/ArcaneLantern/a7rv-open-gate-test/pull/10)) | one take of 6:20 minutes in XAVC HS 4K 4:2:2 10-bit, every picture there. The report does not quote the XML or the level of that clip. In the camera these 59.94p clips stop at random with "Movie file error"; on a computer they play. The cause is not known |
| Blue-Signet | A7R V 4.00, PAL | 2026-12-11 | the same | XML in the file and beside it 3840 / 2560 / `3:2`; `hvcC` 5.0 like the stream; recording and playback in the camera worked |
| Maximapple | ZV-E1 2.02, PAL | 2026-12-02 | `xml3x2_zv_v1` (no aspect ratio, H.264 level) | XAVC S 4K 25p: XML 3840 / 2560, `avcC` 5.1; an HD clip right after it as usual. 2026-12-06, without a card: check, apply and put back done |
| garethnunns | A7 IV 6.02, NTSC | 2026-12-10 | `xml3x2_v1` | XAVC HS 4K and XAVC S 4K 23.98p: XML 3840 / 2560; `avcC` 5.1; a 4K 16:9 clip unchanged; put back not run |
| giovaaaaar | ZV-E10 II 1.02, NTSC | 2026-12-09 | `xml3x2_zve10m2_v1` | applied; "no effect", but the report quotes only the `videoCodec` text, which none of the forms changes. No result for the size |

Without any of these steps: AndrewCis gave a ZV-E1 clip in 4224 x 2816 for comparison, its XML says 3840 x 2160, 16:9. InhyukChoi03 saw the same on an A6700 at 3840 x 2560, 50p ([issue 28](https://github.com/ArcaneLantern/a6700-open-gate-test/issues/28), 2026-12-08).

For the A7C II, A7CR, FX2, A7S III, FX3, FX3A, FX30 and A6700 no camera report exists for any form. The authors' code was read, not run, for this work.

## Limits

- **A7S III, XAVC HS 4K.** The level is not a copy there: 6.0 from 2816 lines on. That is the stream's own with the menu item's steps. The kit's USB step for higher bit rates (`ogfile4224r300_s3_v1`) gives the stream 6.1 in its highest bit rates, and the header then says 6.0.
- **XAVC S-I.** The level routines ask the size of row 0 only. The menu item changes rows 0 and 9 together, and there the level is copied. Some USB kit steps change XAVC S-I alone. With them the XML is right, but the level stays Sony's 5.1 (5.0 for the steps that record it as HEVC). To copy the level there too, the routines would have to ask row 9 as well: about 16 more bytes, for which ten bodies have the room.
- **Not for the oldest steps** that change XAVC S or XAVC HS alone (`ogfile2560_hs_v1`, `ogfile2560_s_v1`). The pair takes row 0 for both. The menu item does not use them.
- **Still Sony's text:** `videoCodec` in the XML (for example `AVC_3840_2160_HP@L51`), the level in the MP4's profile box (`VPRF`), and the sensor area in the per-frame metadata. In XAVC S-I that box also says HD for a picture with 2560 lines, because Sony's code gives its 4K label for 2160 lines only; jeromykovatana found that (fx30-open-gate-test, pull request 37). Not changed here.
- **Sizes wider than 3840 and the proxy clip.** For these sizes the encoder's own step (not this pair) also changes the MP4 writer. A proxy clip recorded beside the open gate clip then says something else in its profile box: level 5.1 instead of 4.0 (H.264; at 720 lines also the High profile instead of Main), or level 5.0 in the High tier instead of 4.1 in the Main tier (HEVC). Nothing else in it changes, and its codec record stays right. (That step also changes one word of the recorder itself, for where an HEVC clip without B pictures starts. For a proxy clip Sony's code goes round that word, on all twelve bodies.) An HD clip recorded on its own is not affected: the menu item takes the size out first.
- **The ZV-E1's 4K 16:9 300M** keeps Sony's header: 5.1 (5.0 in XAVC HS 4K), while the stream says 6.0 or 6.1. The pair acts on clips with more than 2160 lines only.
- **The stream's own level is not judged.** The standards ask for level 6.0 for a picture as large as 3840 x 2560. The camera's encoder writes 5.0 or 5.1 there, and 6.0 at 50p on the FX30 and A6700 and in the FX30's XAVC S-I. The header now repeats the stream.
- **A7C II 2.01** exists in two builds. The tables are for version text `32014_05.2025101101`. An earlier one, `32014_05.2025092301`, has another `libmpr.so` (reported by Maximapple); the tables are not made for it.
- Clips that are already recorded do not change.

Left out: none of the twelve bodies. The FX6, the menu item's thirteenth, was not part of this work. It records other formats (XAVC-I and XAVC-L).

## Run it again

Python 3.13 with `numpy`, `capstone` 5.0.7, `pyelftools` 0.33, `unicorn` 2.1.4 and, for the builder, `ziglang` 0.13.0. One thing more is needed: the body's own update, extracted ([docs/FIRMWARE.md](../../../../../docs/FIRMWARE.md) says how). `DIR` is the folder that holds `0700_part_image`.

```
python -B build_clipinfo.py a7iv --firmware DIR        # makes the body's two tables, in tab/a7iv
python -B emu_clipinfo.py a7iv --firmware DIR          # tries them: about half a minute, 220 MB
```

The bodies' names: `a7iv` (A7 IV), `a7c2` (A7C II), `a7cr` (A7CR), `fx2` (FX2), `a7s3` (A7S III), `fx3` (FX3), `fx3a` (FX3A), `zve1` (ZV-E1), `a7r5` (A7R V), `fx30` (FX30), `zve10m2` (ZV-E10 II), `a6700` (A6700). Without a name the scripts take all twelve. Then `DIR` is a folder with all the extracted updates, each named as its `firmware.toml` says (`extracted_as`).

| script | what it does | needs besides `--firmware` |
|---|---|---|
| `build_clipinfo.py` | builds the tables from `clipinfo.S` | - |
| `emu_clipinfo.py` | tries the pair alone; `--part level` for a run of a few seconds | - ; with `--tables` (the kits' step tables) the kits' other steps are tried too |
| `clipinfo_places.py` | searches for the places anew (`--json` writes them) | the A7 IV 6.02's update beside the body's: it is the model |
| `check_menu.py` | tries the pair with the finished item's bytes, on every size | `--tables` with the tables of every step the item uses. Not all of them are in the kits yet |
| `emu_core.py` | compares the test's own small machine code with `emu_native.S` | nothing at all, not even `--firmware` |

Every option and environment variable is explained at the top of `clipinfo_places.py`. Nothing is sent anywhere, and nothing is written to a camera.

## For camera owners

> Clips recorded with Open Gate now give their real size in the clip's information file, for example 3840 x 2560, and the right codec level in the MP4 file. Clips you recorded before stay as they are.

## Credits

- Arcane Lantern: this pair, its finder, builder and tests, made with Arcane Lantern's research tools.
- jeromykovatana ([zve1-open-gate-test, pull request 10](https://github.com/ArcaneLantern/zve1-open-gate-test/pull/10), [fx30-open-gate-test, pull request 30](https://github.com/ArcaneLantern/fx30-open-gate-test/pull/30)): the places, published first, and an XML without an aspect ratio. Also the label in the profile box (see Limits).
- lynchseattle ([a7rv-open-gate-test, pull request 9](https://github.com/ArcaneLantern/a7rv-open-gate-test/pull/9)): the row of XAVC S-I, a level for HEVC too, and the rule that Sony's own sizes keep their level; camera results on the A7R V.
- Maximapple (`xml3x2`, pull requests a7iv 21, a7cii 24, a7siii 19, fx2 31, fx3 25, zve1 35, a6700 27, zve10ii 12, a7rv 7 in the `*-open-gate-test` repositories): the size taken from the live parameter row, so that one step serves every size, and Sony's own sizes left alone; camera results on the ZV-E1.
- Blue-Signet, garethnunns, giovaaaaar, AndrewCis and InhyukChoi03: camera reports. nelgabpr: the question that showed the level of larger sizes to be 6.1 in the stream (a7cii pull request 24).
