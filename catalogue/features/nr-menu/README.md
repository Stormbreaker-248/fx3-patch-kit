# Noise Reduction and Roll Lock menu

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

New items in the camera's own movie menu: turn all of the movie noise reduction off and on, or each of its four parts; and Roll Lock, which
stops the sensor stabiliser from turning the sensor, for anamorphic lenses.

**How to use it:** Movie Settings ends with Noise Reduction and Roll Lock (FX6: Shooting › Noise Suppression, no Roll Lock). Off turns all movie noise reduction off; On brings it back. NR: Temporal, Luminance, Color and High ISO switch one part each; Noise Reduction then reads Custom. If an earlier USB step left a part off, choose On to clear it. Roll Lock (not on FX2, ZV-E10 II) is for anamorphic lenses: On stops the stabiliser from turning the sensor, nothing else. It starts Off; no camera has tried it yet. Not while recording. The power switch keeps your choices; a battery pull undoes them. If nothing changes, switch to stills and back. A7 IV: do not put Spatial noise reduction off on the same card.

| Item | Choices | What it switches |
|---|---|---|
| Noise Reduction | On, Off, Custom | all four parts at once. It reads Custom while some parts are on and some off; choosing Custom brings the last such mixture back |
| NR: Temporal | On, Off | the filter that compares a picture with the ones before it |
| NR: Luminance | On, Off | brightness noise in the first pass |
| NR: Color | On, Off | color noise in the first pass |
| NR: High ISO | On, Off | the second pass, which works at high ISO only (on the A7 IV above ISO 12800) |
| Roll Lock | On, Off | the stabiliser's correction of a roll, the camera turning around the lens. **Off is the camera's own way**, and how it starts |

The noise reduction items change movies and the live view, not photos. Roll Lock has nothing to do with them: Noise Reduction Off, On or
Custom never touches it.

**The version here has not run on a camera yet, and nobody has seen Roll Lock hold the picture still.** The menu's first version, without Roll
Lock, worked on one FX30, in its tester's words. Roll Lock's five changes ran on one ZV-E1, from the USB kit's step: the camera went on as
usual, but whether the roll was locked could not be told on its screen (see the end of this page). Every body below is `emulated`.

## Roll Lock: what it is for

An anamorphic lens squeezes the picture sideways. When the stabiliser turns the sensor behind such a lens, the turned picture is stretched
again later, and straight lines come out slanted and seem to sway. With Roll Lock On the sensor is no longer turned. The stabiliser still
corrects the other four movements (tilting up and down, panning, shifting sideways, shifting up and down), all by moving the sensor without
turning it. With a normal lens leave it Off: you would only lose part of the stabilising.

- It is Off at the start. The power switch keeps your choice, a battery pull brings it back to Off.
- With SteadyShot off there is nothing to lock.
- Expect it to hold for photos too while it is On: the program has this one roll filter, for everything.
- It changes only how the sensor moves. What the Active setting of SteadyShot does to the picture by calculation is not touched.
- **The FX2 1.01, FX6 6.02 and ZV-E10 II 1.02 do not have the item.** As far as we know the sensor of the FX6 and of the ZV-E10 II does not move, so
  there is nothing to lock. The FX2's sensor does. Its stabiliser's code is newer (so is the ZV-E10 II's): the filter and its functions are built in
  another way, and the change would need three places instead of these five. That design has not been agreed with its author yet.

## What a noise reduction choice changes

Each part is one instruction of the coprocessor's program, changed in its memory. With the change Sony's own code takes the path it
already has for "off", so nothing of ours runs in the picture. The FX6's high-ISO part is a pair of instructions.

| Part | Sony's instruction | Changed to | What the camera's code does then |
|---|---|---|---|
| Temporal | `cmp r2, #3` | `movs r2, #1` | what it does when its own "temporal off" setting is 1 |
| Luminance | `cmp r1, #2` (older code), `cbz r1` (newer) | `movs r1, #1` | what it does when its own spatial-off flag is set |
| Color | `ldrb r2, [r1, r2]` | `movs r2, #0` | what it does when that color row's enable byte is 0 |
| High ISO | `ldrh r1, [r2, r1]` | `uxtb r1, r1` | it reads a gain below the first point of its strength tables, where every strength is 0 |
| High ISO, FX6 | `movw r1, #0x10a8`; `ldrh r1, [r2, r1]` | `movw r1, #0x80`; `uxtb r1, r1` | the same, with a gain of 128: this body's tables start lower |

These were run on each body's own coprocessor program in an emulator. For temporal, luminance and color the changed code was compared
with Sony's own "off" on the same inputs: what it hands to the picture hardware is the same. For high ISO every strength it hands over
is 0. That holds on all 13 bodies.

**Not part of it:** the limiter some USB kits can switch off beside the spatial step (`LIM28`). It is another stage and nothing the camera saves.

**Why these places and not the camera's own settings.** The USB kits' noise reduction steps set bytes the camera keeps in its own storage. It
writes them there at a normal switch-off and loads them at each start, so such a step outlives a battery pull and looks permanent.
This menu never writes an "off" into a saved place. It only ever puts the camera's own value back there:

| A step that leaves a saved byte | Bodies | What the menu does with it |
|---|---|---|
| temporal off | A7 IV, A7S III, FX2, FX3, FX3A, ZV-E1 | NR: Temporal reads Off; choosing On writes the camera's 0 back |
| spatial off | A7S III, FX2, FX3, FX3A, ZV-E1 | NR: Luminance reads Off; On writes the 0 back |
| color off | A7 IV | NR: Color reads Off; On writes the ten enable bytes back |

After that, switch the camera off with the power switch, so that it saves the cleared value.

## What Roll Lock changes

Five instructions of the stabiliser's part of the same program, all five or none. They are Maximapple's, from the USB kits, where the step
is called "4-Axis Anamorphic IBIS Roll Lock".

| Order | Sony's instruction | Changed to | What the camera's code does then |
|---|---|---|---|
| 1 | `beq`, after the roll filter's first check | `nop` | it always takes the path it has for an axis that is held: the results become 0, the filter's memory is cleared |
| 2, 3 | `ldrh`, twice | `movs #0` | the function that hands out the filter's first two values gives 0 and 0 |
| 4, 5 | `ldrsh.w`, in two functions | `mov.w r0, #0` | the two functions that hand out the roll angle give 0 |

**The stabiliser runs while they are written**, one after the other, and nothing stops it. So every moment between two writes was looked at:

- After the first write the filter holds the axis, as Sony's own hold does. One value, the second of the pair, keeps the last number it had
  until the third write, and it does the same in Sony's own hold.
- With any mixture of the five in place, whoever asks for the roll gets the filter's value, its last one, or 0. That matters because the
  coprocessor may go on using an old copy of an instruction for a while after it was changed.
- The order is the USB kits' for On and for Off: the filter first. So on the way back it has already worked out a new pair before anyone is
  handed one, and it starts softly, as it does after Sony's own hold.
- Each write changes two bytes of one instruction, so there is never half of one.
- If a write fails, the ones before it are put back, the last one first.

The builder compares the code around the five places with what it is on every body: the filter's start with its path for a held axis, and
the three functions, all but the addresses in them. The item reads On only when all five are in place.

## How long a choice lasts

- **The power switch keeps it.** The coprocessor starts again with its own program, and Sony's mode-change routine runs after every
  switch-on. When it has ended, the block writes what you chose again. Each time the main menu is built it looks once more.
- **A battery pull, or a full power-off, brings everything back**: the noise reduction On and Roll Lock Off, in the camera and in the menu.
- With the noise reduction On and Roll Lock Off the block writes nothing.

## Where the items are

| Bodies | Place |
|---|---|
| A7 IV 6.02, A7R V 4.00, A7S III 5.01, A7C II 2.01, A7CR 2.01, FX2 1.01, ZV-E1 2.02, ZV-E10 II 1.02, A6700 2.00 | the end of Movie Settings, after the Open Gate item when that is on the card too |
| FX3 7.02, FX3A 2.02, FX30 6.01 | the same place; they take the numbers of six entries these bodies never show |
| FX6 6.02 | the end of Sony's own Noise Suppression page (Shooting). Sony's settings there are as they were |

There are six items, five on the FX2, FX6 and ZV-E10 II.

The A1, A1 II and A9 III have the same four switches, but no menu place has been worked out for them. The A7C and A7 III run older software
and were not looked at.

A choice is refused, and the item goes back to what it was, when the camera is in playback, while it records (the same rule as Sony's
Rec Frame Rate), and when any byte the block looks at in the coprocessor is not one it knows. It looks at the lines of all its places each
time, so a strange byte beside the stabiliser's places also stops a noise reduction choice, and the other way round. The FX6 has no stills
mode: its choices are written while the picture runs.

**In the first test build of 0.3.2 the menu took no choice on some cameras.** The block reads and writes the coprocessor's memory through a piece of memory that it asks the camera for. It wanted
the piece to begin at a multiple of 4,096 bytes, but the camera hands out any multiple of 64. With another piece every choice was refused without a word, and the item went on reading On. That is what
cheilladalv-commits reported from an A7C II (issue 32). Which piece that camera hands out has not been read; the A7 IV on which the loader was made hands out such a one (0x47e67b080, each time we
looked), and the FX30 on which the first version worked must have had a round one. The block takes any piece now, and its cases run with three kinds.

**One more instruction, outside the picture** (every body but the FX6). Sony explains an item that cannot be chosen with a small dialog.
Pressing Enter in it goes to a stop for any item Sony did not foresee, and the camera restarts. The first instruction of that stop
becomes a jump to the path Sony's own items take: back to the menu page. The Open Gate menu changes another instruction there, so each
menu works alone and both work together.

## The Spatial noise reduction off feature (A7 IV)

`nr-spatial-off` sets its byte at each start and after each switch-on. With both on one card NR: Luminance reads Off, On clears it, and the
next switch-on sets it again. Nothing breaks, but the menu then does not keep its word: use one or the other.

## How it is built and checked

`src/nr.c` is one source for every body. `src/nrmenu.py` builds it from `src/bodies/<MODEL>-<FW>.toml` (the places, the hook, the item
numbers) and the Open Gate menu's body file for the same camera (the menu's places); every place is checked against the camera's own files.

- `src/emu_nr_block.py`: the block's cases on each body: every start and choice, a lost, refused or wrong transfer at each step, bytes that are
  nobody's, other modes, the switch-on, and the menu's refusals. After a failed choice the places are as before. Roll Lock goes through all of
  it as well: beside each state of the noise reduction, from each half-written state, with a write that fails at each of its five places.
- In the same file, the camera's own roll code: the filter's start and the three functions run with the five places in all 32 mixtures, and
  after every single write of the block. With all five in place, or the first alone, the filter does exactly what Sony's own hold does.
- **Beside the Open Gate menu.** Sony runs a mode change as a step on a thread of its own, which deletes the step right after. The Open Gate
  menu takes the word of the step's class that runs it, for its work comes before Sony's; this one takes the word that deletes it. The
  builder checks on each body that the class is the one Sony calls `sequence_mode_transition`, and that one routine runs steps and
  deletes them; that piece of Sony's code is among the block's cases.
- Sony's own menu code of each body around the block, with and without the Open Gate item (Arcane Lantern's research tools): the items are listed, every
  other item answers as before, and the choice goes through Sony's own confirm.
- The loader's own interpreter on each body's full card (`loader/tests/test_records.py`) and the start-up loader's whole emulation (`loader/emu/`).
- The block takes one page (4,096 bytes) of the loader's room for code, on the FX6 two. A card with every feature takes 40,960 of the 61,440 bytes at most
  (A7C II, A7CR, A7S III, FX2, ZV-E1, ZV-E10 II).

    python catalogue/features/nr-menu/src/nrmenu.py build catalogue/features/nr-menu/src/bodies/ILCE-7M4-6.02.toml --firmware <extracted update> --out inputs.json
    python catalogue/features/nr-menu/src/emu_nr_block.py catalogue/features/nr-menu/src/bodies/ILCE-7M4-6.02.toml --firmware <extracted update>
    python catalogue/features/nr-menu/recipe.py build ILCE-7M4/6.02 --firmware <extracted update> --inputs inputs.json

## What to look at on a camera

Record the same dark scene at a high ISO (12800 and above) with everything On, with everything Off, and with one part Off at a time. On an
A7 IV the older temporal-off step made no difference anyone could see, so do not expect one from NR: Temporal there.

For Roll Lock any lens will do. Set SteadyShot to Standard, film a straight horizontal line, and turn the camera a little to the left and right
around the lens, once with Off and once with On. With Off the sensor works against small turns; with On the line should follow the camera at
once. Up, down and sideways shake should look the same both times. Then change the item with the picture running and look for a jump.

## Credit

SerialDestructor asked for noise reduction control in movies. Maximapple made the first such menu, for the ZV-E1 (zve1-open-gate-test, pull
request 59), and a list of off switches for 16 bodies; both were read while this was made. The noise reduction items use other places and hold none
of that code.

**Roll Lock is Maximapple's change.** They found the five places and built it as the USB kits' "4-Axis Anamorphic IBIS Roll Lock", first for the
ZV-E1 (zve1-open-gate-test, pull request 58). It is part of the A7 IV's, A7C II's, A7S III's and FX30's kits, and proposed for the FX3, A6700 and
A7R V. The same changes, in the same order, are written here. Arcane Lantern's research tools looked for the places on every body again: where a step of
Maximapple's exists they are the same, and on the A7CR they are the tools' own.

**What ran on a camera:**

- The first version, `nrsw_fx30_v1`, on one FX30 (6.01) in a try in RAM on 24 December 2026; it works, in the tester's words (issue 34).
  Every body has had three versions since: the second takes another word of Sony's step, the third brings Roll Lock, the fourth takes any piece of memory (above).
- The third, `nrsw_*_v3`, on two cameras in tries in RAM on 26 December 2026: an A7C II, where no choice was taken (issue 32), and an FX30, whose tester wrote nothing about it
  (issue 40). No camera has run the fourth.
- Roll Lock's five changes as a USB step, on Maximapple's own ZV-E1 (2.02) on 5 December 2026 (zve1-open-gate-test, pull request 58). With
  SteadyShot on, the live view and movie mode ran on without trouble, and so did putting the change back. The difference could not be told on the
  camera's screen without an anamorphic lens. No recording was compared.

**Status:** by the run records of each camera (`catalogue.py matrix`). A body without a run record is `test`. A try in RAM counts for the
start-up loader only, so the FX30's makes no record here.
