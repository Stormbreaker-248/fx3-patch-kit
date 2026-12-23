# Open Gate menu

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

An Open Gate item in the camera's own movie menu: choose Off or an open-gate state (4K 3:2; 5.7K 3:2 where the body has it) on the camera itself.

**How to use it:** Movie Settings in the camera's menu now has Open Gate (on the FX6 it is under Project › Rec Format). Choose the size in stills (photo) mode, then switch to movie: the picture follows when movie mode is entered. If you choose it while already in movie mode, switch to stills and back before you record, or the clip may not open. Check clips on a computer: nothing here changes how the camera plays 3:2 clips. The FX6 has no stills mode and takes the choice as it is made. On the FX3, FX3A, FX30 and A7S III keep SteadyShot on Off or Standard, not Active: the state is not made for Active. On an FX3 leave the item Off for now: entering Movie with a size chosen restarted a tester's camera (issue 22).

**What it changes (the A7 IV):** An Open Gate item in Movie Settings (Off, 4K 3:2, 5.7K 3:2). The card holds two modules, one for NTSC and one for PAL: the camera applies the one for its own setting (each starts with a WHEN record on the camera's NTSC/PAL state). The item's block keeps the chosen state, puts it back after the power switch, and puts the raw write buffer's words itself when a state is chosen on stills.

**Where the records come from.** The kit's design `ogmenu_v7` already says where every place is. Its card records are made by the
loader's own converters from the kit's generated tables, and imported with `catalogue/tools/import_design.py`:

- every place in the camera application's file (`appFw.so`) is checked against the camera's own file when it is imported and
  each time the recipe runs: a guard's bytes and a write's old bytes are read back from it, a pointer's old value is the file's
  relocation there;
- records in the coprocessor's RAM and in the av-cam image keep the bytes the kit recorded: neither is in the files the
  catalogue checks, so the loader checks them on the camera, and the card builder checks that each coprocessor write is inside
  the body's coprocessor windows (`platform.json`);
- the blocks it needs in the loader's slots are its own allocs: the card builder places them, so no slot address is written here.

**Every body.** The A7 IV's block is built for each body by `src/ogmenu.py` from a body file (`src/bodies/<MODEL>-<FW>.toml`:
every place the block uses in that body's camera application, each checked against the body's own files when it is built) and
the body's kit (its default apply's steps, as a state with its own status). `src/menu.c` is one source for every body; a body's
layout says how its menu code keeps leaves and rows. Each body's modules pass its block cases (`src/emu_block.py`), Sony's own
menu code of that body run in an emulator with the block (Arcane Lantern's research tools), and the start-up loader's emulation
with the menu on its card (`loader/emu/`). It works from the card on the A7 IV (NTSC; the owner's report, 17 December 2026, loader 1.9) and on an FX30 (NTSC; a tester's
report, 22 December 2026, issue 21). **On an FX3 it fails** (below). Every other body is `test`.

| Body | Where the item is | States | Families |
|---|---|---|---|
| A7 IV 6.02 | Movie Settings | Off, 4K 3:2, 5.7K 3:2 (NTSC also 6.9K 1.6x) | NTSC, PAL |
| A7C II 2.01, FX2 1.01 | Movie Settings | Off, 4K 3:2, 5.7K 3:2 | NTSC, PAL |
| A7S III 5.01 | Movie Settings | Off, 4K 3:2 | NTSC |
| A7R V 4.00, A7CR 2.01, ZV-E1 2.02 | Movie Settings | Off, 4K 3:2 | NTSC, PAL |
| ZV-E10 II 1.02, A6700 2.00 | Movie Settings | Off, 4K 3:2 | NTSC, PAL |
| FX3 7.02, FX3A 2.02 | Movie Settings (takes over the hidden Viewfinder Magnifi. leaf) | Off, 4K 3:2 | NTSC, PAL |
| FX30 6.01 | as the FX3 | Off, 4K 3:2 (XAVC S 4K only) | NTSC, PAL |
| FX6 6.02 | Project › Rec Format (a new leaf, listed last) | Off, 4K 3:2 (XAVC-I or XAVC-L, 23.98p, FF; S&Q Motion and Proxy Rec off) | NTSC |

The FX6 has no stills mode: its block writes the kit's steps while the picture runs (its USB kit writes with the picture
stopped), in the kit's order, and puts them back in the reverse order. No menu yet on the A1, A1 II and A9 III (no open-gate
state that has not failed on a camera), the A7C (no open-gate state) and the A7 III (no start-up loader). `loader/DESIGN.md`
section 29 has the details.

**The FX3: entering Movie with a size chosen restarts the camera (issue 22).** A tester's FX3 7.02 on PAL, with the loader
installed and XAVC S 4K at 25p: 4K 3:2 chosen in a still mode was taken, and entering Movie then flashed pink, went black and
the camera restarted, twice of two. After the restart the camera is stock again and the loader is still installed. The item's
state on the FX3 is its USB kit's default apply byte for byte, and that kit has seen the same: a glitchy live view when Movie is
entered from a still mode, and on a PAL FX3 a restart on two of four entries; applying over USB with the camera left in Movie
gave a good clip there, once. So the item repeats the kit's weak path on this body, and its words told people to take it. The
cause is not found. Until it is, leave the item Off on an FX3; the FX3A has the same design and has not been tried. Two more
faults the same report shows: the item took 4K 3:2 at 59.94p, a rate its state is not made for (it looks at the File Format,
not at the frame rate), and it never says why it refuses a choice.

**SteadyShot: a rule the item left out, and a lead that did not hold.** The FX30's kit tells its users to keep SteadyShot on
Off or Standard, because Active asks for a larger picture than the open-gate records hold; the FX3 and A7S III kits ask for
"SteadyShot not on Active" when a dump of the 4K state is taken. The item said nothing about SteadyShot. Its words now say
Off or Standard on these four bodies.

For a day this was also a lead on the restart. The FX3's coprocessor picks a second set of drive modes (`0x28c0` and `0x2820`
beside `0x8c0` and `0x820`) when one word of its state is 2 (read in the FX3 7.02's own program, first pointed out by
Maximapple on issue 22), and one kit's notes name that set SteadyShot Active. It did not hold: the tester's camera was on
Standard at both restarts, Maximapple found nothing in the FX3's program that sets that word, and the A7R V kit's notes read
the same set as the raw modes. What the second set is for on the FX3 is not known, and the restart's cause is open.

**The getter's short memory (the A6700's second version, `ogmenu_a67_v2`).** Sony's menu asks the item for its value each time
it draws the page. Each answer set the block up to read the camera: it opened `/dev/mem`, took a transfer buffer and read the
coprocessor (138 transfers on the A6700). A tester's A6700 was slow to scroll Movie Settings with the item listed (issue 4). A
body file can now ask the block to keep its answer for a short time (`appfw.get_cache_ms`; the A6700's asks for one second):

- the answer is kept only after a whole read that found one settled state (no error, the three levels equal, nothing put right
  in that call, no commit running or started meanwhile);
- it is dropped when Sony builds the main menu, when a commit starts and when a commit fails; a commit that is taken keeps its own
  state;
- when the camera's clock cannot be read, or went back, the camera is read each time, as before;
- a state changed behind the block (the power switch) is seen at most that much later.

The idea of keeping the answer is Maximapple's (their branch `feat/ogmenu-cache-get`). The code here is a smaller form of it: one
word of the data page, compiled only for a body that asks. Every other body's modules are byte for byte what they were. It is
not shown on a camera yet, neither that the reads are what made the page slow nor that this cures it: the A6700 is `test` until
its tester reports. `loader/DESIGN.md` section 33 has the details.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`.

    python catalogue/features/open-gate-menu/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json
