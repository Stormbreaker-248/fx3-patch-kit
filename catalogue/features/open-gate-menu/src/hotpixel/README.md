# Bad pixels in an open gate picture (hotpixel)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. Copyright (C) 2026 Maximapple (contributor; see NOTICE). GPL-3.0-only, see [LICENSE](../../../../../LICENSE) and [NOTICE](../../../../../NOTICE).

Two steps for the A7R V, A7CR, A6700 and ZV-E10 II. Every size of the Open Gate menu item on these bodies carries them. They change the coprocessor's program in the camera's memory only. Nothing is saved.

**Status: emulated on a PC.** On two A6700s they were in place while testers recorded open gate from the menu (this repository, issues 41 and 43); neither tester says anything about bad pixels, so this shows only that the camera records with them in place. On the A7R V, A7CR and ZV-E10 II no camera has run them. On the FX30 a routine of the same kind, by Maximapple, has run.

## The problem

Every sensor has pixels that are always too bright or too dark. The camera knows them: it keeps two lists for each way it reads the sensor, one from the factory and one from its own pixel mapping, and hides those pixels in every picture. The lists for movies hold the pixels of the normal 16:9 picture only. In an open gate picture the corrections therefore miss, and white dots show.

Maximapple found the cure and brought it to most bodies (`ddxbase`): in open gate the camera uses its lists of the whole sensor instead. Sony's code gives the hardware the picture's corner, and the hardware subtracts it from each place in the list.

That works where a pixel of the picture is a pixel of the sensor and the picture begins at a column that divides by 4. On four bodies one of the two is not so:

| body | open gate begins at column | the sensor joins its pixels | with `ddxbase` alone |
|---|---|---|---|
| A7 IV, A7C II, FX2, A7S III, ZV-E1 | 0 | no | right |
| FX30 | 134 (at 50p with four older lenses: 304) | no | its kit's step has a second routine for this, also Maximapple's: right, but not at 304 (see "The FX30") |
| A6700, ZV-E10 II | 134 (on the A6700 at 50p with four older lenses: 304) | no | 2 pixels too far to the right; right at 304 |
| A7R V, A7CR | 10 | 2 x 2 | wrong places all over the picture |

A list entry holds four neighbouring pixels, and the hardware takes the picture's corner in steps of four. 134 is 2 past such a step, and those 2 stay in every place.

On the 61-megapixel bodies, 4K reads the sensor with 2 x 2 pixels joined. The list of the whole sensor names the single pixels, so a place in it is about twice as far from the corner as in the picture. A corrected pixel that was fine gets the value of its neighbours, and the bad one stays.

## What the steps do

1. `ddxbase` (`redirect.S`) is Maximapple's routine. For the A7R V, the A6700 and the ZV-E10 II it is the contributed one, byte for byte; the A7CR's is made from the same source. For a picture of open gate's height it asks Sony's own lookup for the list of the whole sensor. Everything else goes on as it did.
2. `ddxcopy` (`hotpixel.c`, `hotpixel.S`) takes the place of one call: the one with which Sony's code copies a list into the hardware's memory. It first looks whether the list comes from step 1. If not, Sony's own copying routine does its work. If so, the entries are copied as Sony's own functions would have written them for this picture:
   - A6700, ZV-E10 II: each pixel moves by the 2 that the corner cannot say, into the group before it where needed. This is the FX30's way.
   - A7R V, A7CR: each place is taken to the joined pixel it belongs to, by the rule of Sony's own list converter for that read-out (column 2 x (X / 4) + X mod 2, the row the same way), two rows of the list become one, and then the 2 are taken off.

The routine has no lock and no wait, uses 100 bytes of stack at most, and stops at the end of the hardware's memory. The commit writes one aligned word: on three bodies a call in place of the call. On the A7R V the call does not begin at a multiple of 4, so there the word is a branch a few instructions earlier, and the routine does those instructions itself.

The routine goes in first and the call after it; taking out goes the other way round. The item's builder and emulator hold every run to that (`hooks` in the bodies' files).

## The FX30

The FX30's sizes carry their kit's own step, Maximapple's `ddxbase_fx30_v1`: a routine of 133 words with two ways in. It names the sensor modes that the kit knew. At 50p there is one more: with
the E PZ 16-50mm F3.5-5.6 OSS, E 16-70mm F4, E 10-18mm F4 and E 35mm F1.8 the camera uses mode `0x830`, whose picture begins at column 304. There the routine let Sony's choice of the list
stand, and then moved its pixels as for column 134. In the camera's own program, with made-up lists, 40,402 of 40,404 bad pixels were missed and 12,938 good ones corrected.

Three of the words are changed. The routine now clears one bit of the mode's number before the first comparison, so that `0x830` counts as `0x820`, as in Maximapple's step for the A6700:

| place | contributed | here |
|---|---|---|
| `0xb79dc8` | `005cbcf5` | `005c2cf0` |
| `0xb79dcc` | `026f07d0` | `100cbcf5` |
| `0xb79dd0` | `2cf0100c` | `026f05d0` |

Run in the camera's own program, the changed routine gives the same bytes, calls and registers as the contributed one in 1,012 loads of every other mode and of Sony's own pictures. In 264 loads of
open gate pictures, `0x830` among them, every pixel inside the picture is right. The contributed form has run on FX30s; the changed one has not.

## How it was checked

`emu_hotpixel.py` runs the camera's own program: Sony's lookup, step 1, Sony's loader and step 2, with lists it makes up. What reaches the hardware's memory must name the same pixels as Sony's own functions for the same picture (unpack, convert, cut), run on the same list. On the ZV-E10 II, whose program has an older form of those functions, the same rule in Python stands in for them; the script holds that rule against Sony's functions on the other three.

| body | open gate | everything else | a list too large | failed |
|---|---|---|---|---|
| A7R V | 1,024 | 200 | 4 | 0 |
| A7CR | 768 | 176 | 4 | 0 |
| A6700 | 2,048 | 352 | 4 | 0 |
| ZV-E10 II | 924 | 328 | 4 | 0 |

- Open gate: every drive mode, both halves of the sensor, both lists, all four read-out directions, lists that are empty, begin outside the picture or hold nothing in it, lists that only one of the camera's two stores has, and lists made of hard cases.
- Everything else, with both steps in place: Sony's own pictures, and open gate pictures that the steps must leave alone (a read-out they do not name, no list of the whole sensor, a list that fits the tall picture already, Sony's correction switched off). The same bytes in the hardware's memory, the same calls and the same registers as in Sony's unchanged program.
- A list larger than the hardware's memory: nothing is written past its end.
- `--broken` leaves out each instruction of both routines once. Of 831 instructions on the four bodies the checks notice 775. The other 56 make no difference, and each was looked at: a value that is in its register already, a mask over bits that are always zero, one half of a pair whose other half does the same, the joining of an entry's second part (it can never join the entry before), words that Sony's lookup fills in itself, and the early way out for a read-out without a list (the long way ends with the same answer).

With step 1 alone, the same checks fail on all four bodies. That is how the two faults in the table were confirmed.

**Not shown:** a picture. The rule for the hardware (place minus corner) is the one Maximapple measured on an FX30 and a ZV-E1. A tester can see it in a minute: lens cap on, ISO 12800, a few seconds of 4K 3:2, and the same with Open Gate Off.

## Building

`build_hotpixel.py` finds nothing by itself: it knows each place, checks what stands there in the camera's own file, compiles the routine for the coprocessor, reads every instruction of the result back, and writes the tables that the item's builder (`../ogmenu.py`) takes in. It needs Python with capstone and ziglang; the emulator needs unicorn.

```
python -B build_hotpixel.py --firmware <extracted updates> --out tab
python -B emu_hotpixel.py --firmware <extracted updates> --tables tab
python -B emu_hotpixel.py --firmware <extracted updates> --tables tab --broken --jobs 6
```

`tab/` is not in the repository. The words are in the item's camera files (`catalogue/cameras/*/*/open-gate-menu.json`).
