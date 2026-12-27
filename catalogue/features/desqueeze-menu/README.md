# De-Squeeze menu

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Sony's De-Squeeze Display in the camera's own menu, for anamorphic lenses: choose the shape of the finished picture, and the preview follows.

**How to use it:** Press MENU and open De-Squeeze Display: Setup, Display Option (A6700 and ZV-E10 II: the page with Monitor Brightness). Choose the shape your finished picture will have, and the preview is stretched to it. For a 3:2 picture: 2:1 for a 1.33x lens, 2.25:1 for 1.5x, 2.39:1 for 1.6x, 2.55:1 for 1.7x. The choices with a V are for the same lenses with the camera on its side. For a 16:9 movie with a 1.33x lens: 2.39:1. Only the preview changes, never the recording. The first choice, Off or 3:2, gives the camera's own preview back. After the camera was switched off, choose again. A7 IV, A7C II, FX2, ZV-E1, ZV-E10 II: in movie mode it needs an Open Gate size.

## Which choice for which lens

An anamorphic lens squeezes the picture sideways, and you stretch it again when you edit. The choices are the shape of that finished
picture, width to height. They are not the number on the lens.

| Lens | 3:2 picture | 3:2 picture, camera on its side | 16:9 movie |
|---|---|---|---|
| 1.33x | 2:1 | 1.33V | 2.39:1 |
| 1.5x | 2.25:1 | 1.5V | no choice fits |
| 1.6x | 2.39:1 | 1.6V | no choice fits |
| 1.7x | 2.55:1 | 1.7V | no choice fits |

A photo is a 3:2 picture, and so is a movie in a size of the Open Gate item. One size is different: 6.9K 1.6x (A7 IV, A7C II, FX2) is made for
a 1.6x lens and records the picture stretched already. Its shape is the 2.39:1 of that lens.
Two of its rows keep Sony's own 16:9 picture: HD 10-bit (A7 IV, A7C II, FX2 on PAL) and 4K 16:9 300M (ZV-E1). With them this item is as with
Open Gate on Off.

## The nine bodies

| Body | Where in Setup | Choices | Where the preview follows | Made by |
|---|---|---|---|---|
| A7 IV 6.02 | Display Option | 3:2, 2:1, 2.25:1, 2.39:1, 1.33V, 1.5V, 1.6V | movie, with an Open Gate size or the Rear screen 3:2 feature | Arcane Lantern |
| A7C II 2.01 | Display Option | 3:2 and the eight shapes above | photos; movie with an Open Gate size | Arcane Lantern |
| FX2 1.01 | Display Option, in place of Sony's Off, 1.3x and 2.0x | the same | the same | Arcane Lantern |
| ZV-E1 2.02 | Display Option | the same | the same | Maximapple |
| ZV-E10 II 1.02 | the page with Monitor Brightness | the same | the same | Arcane Lantern |
| A7R V 4.00 | Display Option | the same | movie. After a choice, cover the eye sensor by the viewfinder for a moment | lynchseattle |
| A7CR 2.01 | Display Option, after Display LUT | Off and the eight shapes above | photos and movie: rear screen and viewfinder, for photos HDMI too | Arcane Lantern |
| A6700 2.00 | Finder/Monitor, after Finder Color Temp. | the same | the same | Arcane Lantern; first port by Maximapple |
| A7S III 5.01 | Display Option, after Display LUT | the same | movie: rear screen and viewfinder; photos: viewfinder and HDMI | Arcane Lantern; first port by Maximapple |

**No camera has run the A7CR's, the A6700's and the A7S III's yet.** They are `emulated`. On the A7S III it is not known whether the rear
screen follows for photos too. In the first test build of 0.3.2 these three had the same fault as the Noise Reduction menu: they refused every
choice on a camera that hands out a piece of memory at another address than they wanted. They take any piece now.

The A7 IV's USB kit has a newer item with all nine choices, for photos too. It is not in the catalogue: for photos it changes places that
the Rear screen 3:2 feature checks after every switch-on. A choice made in the first seconds after a switch-on would keep that feature,
and what comes after it on the card, from coming back until the next one.

## What a choice changes

Only how the camera draws its preview. A choice changes a few numbers in the memory of the camera's second processor: the shape
that each screen gives the picture, and the place of the focus frames. The recording, the photos and their information stay as they were.

On the A7CR, the A6700 and the A7S III the item

- reads the numbers first and goes on only when every one of them is a set it knows: the camera's own, the Open Gate item's, or one of its
  own. It also reads the size of the recorded picture there, which says whether an Open Gate size is on: it knows the camera's own and every
  size of that item on the body. If anything else is there it changes nothing, and the item goes back to what it was. It does the same when a
  step fails;
- needs no other feature. With any Open Gate size chosen, Off gives back that item's own preview;
- can be chosen for photos and movies, but not in playback and not while the camera records.

The other six designs read nothing that differs between the Open Gate sizes, so they do the same with each of them. On the A7 IV, A7C II, FX2,
ZV-E1 and ZV-E10 II the first choice, 3:2, is the preview of the Open Gate item in movie mode, not the camera's own. If Open Gate goes Off
while a shape is chosen, the shape stays. To get the camera's own movie preview back then: choose 3:2 here, go to photo mode, and choose Off
in the Open Gate item once more.

On the A7C II, FX2, ZV-E1 and ZV-E10 II choose the Open Gate size first and the shape after it. If a shape is chosen already, that size is
recorded all the same, but the movie preview stays as for a 16:9 movie. Then choose 3:2 here, go to photo mode, and choose the Open Gate size
once more. On the A7CR, the A6700 and the A7S III the order does not matter.

On the ZV-E10 II photo mode is no part of this: an Open Gate size goes in and out there on the way from movie to playback (that item's page
says why). So choose 3:2 here, choose the size, or Off, once more in the Open Gate item, set the camera to movie, open playback and go back.

## What the camera saves

An item of ours must never make the camera save a value that its own menu could not have saved. On the A7CR, the A6700 and the A7S III:

- **The choice is not a setting.** Nothing of Sony's De-Squeeze Display is called and nothing is stored. The second processor starts
  again with its own numbers at every switch-on, so the camera's own preview is back, and the item reads Off.
- **The place in the menu.** The camera remembers the item you used last, as a number. This item is saved under the number of the item above
  it, which the camera's own menu saves as well. So the next time you open the menu, the cursor may stand on the item above.
- **My Menu and custom keys** are saved as such numbers too. The item is not offered for them.

The other six designs store no choice either. Except on the ZV-E10 II, they can also be put on a custom key.

## Where the records come from

**A7CR, A6700, A7S III: built here.** `src/dsq.c` is one source for the three bodies. `src/dsqmenu.py` builds it from
`src/bodies/<MODEL>-<FW>.toml` (the item, its nine rows, the places of the preview's numbers) and the Open Gate menu's body file for the same
camera (the menu's places). Every place is checked against the camera's own files, and the build stops when one does not fit.

    python catalogue/features/desqueeze-menu/src/dsqmenu.py build catalogue/features/desqueeze-menu/src/bodies/ILCE-7CR-2.01.toml --firmware <extracted update> --out inputs.json
    python catalogue/features/desqueeze-menu/src/emu_dsq_block.py catalogue/features/desqueeze-menu/src/bodies/ILCE-7CR-2.01.toml --firmware <extracted update>
    python catalogue/features/desqueeze-menu/recipe.py build ILCE-7CR/2.01 --firmware <extracted update> --inputs inputs.json

The A7CR and the A7S III have Sony's De-Squeeze Display in their firmware, but hidden. The A6700 has none: its hidden Viewfinder Magnifier item
takes the name, as on the ZV-E10 II. The item is shown, gets the nine rows, and asks our block instead of Sony's code. Some of the rows are
borrowed from another hidden item, which the body's file names.

- `src/emu_dsq_block.py` runs the block with the camera's own code that turns the numbers into a picture: every choice from every state, for
  photos and movies, without an Open Gate size and with each one, NTSC and PAL, also when the size changes while a shape is chosen; places
  and picture sizes that are not known; and a lost, refused or wrong transfer at each step. Last it runs 15 blocks that are broken on
  purpose, and its cases must find every one of them.
- The sizes are read out of the Open Gate item's own camera file when the block is built. When that item gets another size, build this one again.
- Sony's own menu code of each body around the item, alone and beside the other features of that body (Arcane Lantern's research tools): the
  item is listed once, every other item answers as before, and what the camera would save is what its own menu saves.
- `catalogue/tests/test_desqueeze_menu.py` checks the camera files and the rules above without a camera's files.

**The other six: imported.** The kit's design (`dsqmenu_v5` on the A7 IV; each body's file names its own) already says where every place is.
Its card records are made by the loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

    python catalogue/features/desqueeze-menu/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json

## What to look at on a camera

Choose each shape once, for photos and in movie mode, on the rear screen and in the viewfinder, and see that a round thing looks round through the
lens. Then choose Off, and see that the preview is as before. Please also say whether the rear screen changed at once, or only after you
covered the eye sensor or changed the mode.

## Credit

- **Maximapple** ported the menu to the ZV-E1 (zve1-open-gate-test, pull request 27), and was the first to port it to the A7S III and the A6700
  (the branches `feat/dsqmenu-s3` and `feat/dsqmenu-a6700` of the forks of those kits). The designs here for the last two are built anew with
  this folder's builder. The ports were read first, and what they had found is the same here: on the A7S III the menu column, the request for
  a new layout and the preview's numbers; on the A6700 the hidden item, the rows it borrows and the same request.
- **lynchseattle** ported it to the A7R V (a7rv-open-gate-test, pull request 6).

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.
