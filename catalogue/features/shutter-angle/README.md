# Shutter angle (`shutter-angle`)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

Shows and sets the shutter as an angle in movie mode, on eight cameras: A7 IV, A7C II, A7CR, A7R V, A7S III, A6700, ZV-E1 and ZV-E10 II.
It is Maximapple's `shutterangle3`, which ran on two ZV-E1s over USB in December 2026, with changes of ours. **In this form it has run on one
camera, an A6700, in a try in RAM; on the other seven it is emulated only.**

**How to use it:** In movie mode with the shutter set by hand (M or S), press C1 (Custom Button 1): the shutter box shows an angle, 180° at first, and the shutter wheel goes through 19 angles from 360° to 5.6°. C1 again brings the speed back. The camera uses its own shutter speed nearest to the angle: 180° is 1/50 at 24p and 25p. So a click can change only the number. When you change the frame rate, the angle stays and the speed follows. If something else changes the speed, such as a phone, the box shows the speed: one click of the wheel brings the angle back. Keep Variable Shutter off. C1's own function is not there in these modes. After a battery change, press C1 again.

The FX2, FX3, FX3A, FX30 and FX6 have a shutter angle of Sony's in their menus and need nothing.

## Which speed belongs to which angle

The camera has fixed speeds, a third of a stop apart (half a stop, if you chose that step). The routine takes the nearest one from the camera's own list. With
thirds of a stop it is never more than 0.16 stops off:

| Angle | 24p | 25p | 30p | 50p | 60p |
|---|---|---|---|---|---|
| 360° | 1/25 | 1/25 | 1/30 | 1/50 | 1/60 |
| 300°, 270° | 1/30 | 1/30 | 1/40 | 1/60 | 1/80 |
| 240°, 216°, 210° | 1/40 | 1/40 | 1/50 | 1/80 | 1/100 |
| 180°, 172.8° | 1/50 | 1/50 | 1/60 | 1/100 | 1/125 |
| 150°, 144° | 1/60 | 1/60 | 1/80 | 1/125 | 1/160 |
| 120° | 1/80 | 1/80 | 1/100 | 1/160 | 1/200 |
| 90°, 86.4° | 1/100 | 1/100 | 1/125 | 1/200 | 1/250 |
| 72° | 1/125 | 1/125 | 1/160 | 1/250 | 1/320 |
| 45° | 1/200 | 1/200 | 1/250 | 1/400 | 1/500 |
| 30° | 1/320 | 1/320 | 1/400 | 1/640 | 1/800 |
| 22.5° | 1/400 | 1/400 | 1/500 | 1/800 | 1/1000 |
| 11.25° | 1/800 | 1/800 | 1/1000 | 1/1600 | 1/2000 |
| 5.6° | 1/1600 | 1/1600 | 1/2000 | 1/3200 | 1/4000 |

So 180° at 24p is really 172.7°, and angles in one row are the same exposure. In S&Q the rate that counts is the one the sensor is read at.

## What to know

- **C1 belongs to it** in the movie and S&Q modes in which you set the shutter (M, S, and Flexible Exposure Mode with the shutter on manual). In every other
  mode, in photos and in playback C1 does what you set it to.
- **It starts switched off**, and stays as you left it through the power switch. After a battery change it is off again.
- **Variable Shutter** has fine speeds of Sony's own. While it is On the angle steps aside: wheel, screen and C1 are Sony's.
- **The box shows an angle only while it is true.** If the speed was set from a phone or computer, recalled with a memory, or the frame rate changed in
  another mode, the box shows the speed. One click of the wheel sets the next angle.
- **Tapping the shutter box** opens Sony's own list, with speeds.
- **On the Big 6 screen** (a feature of its own here) the shutter's field keeps showing the speed.
- A phone or computer that controls the camera always gets the true speed.
- Nothing is stored that the camera would keep. The camera's shutter is set the way the wheel sets it.

## How it works

Fifteen to nineteen instructions of Sony's in `appFw.so` lead to one routine (`src/shutter.S`):

- **C1** switches the angle on and off.
- **The wheel** asks for a number of steps. The routine moves on by as many angles, works out the speed for the angle and the frame rate, looks it up in the list
  Sony's own function makes, and asks Sony's own function for the steps that lead there.
- **After a new frame rate** Sony's work comes first, then the speed is picked again. Sony has up to eight functions by which a person can change what the
  frame rate comes from: the movie's frame rate, the file format, the S&Q rate, the rate S&Q clips are recorded at, and the S&Q rate that XAVC S-I DCI 4K
  has of its own. Some can be set in the menu and on the S&Q screen, by two functions. Each of them leads to the routine. The last two settings matter for
  DCI 4K only, which the A6700 does not have: four functions are enough there.
- **On the screen** Sony draws the speed in a layer of its own. While an angle is shown that layer is off and the text goes through Sony's text widget.

The routine lies in the relocation table (`.rela.dyn`), which the program is finished with once it has started. The preview cycle does the same on the ZV-E1 and
the A7C II, in another part of the table. Its state is 32 bytes in the zero rest of the last page of the program's data. Sony's instructions are changed last.

The A6700's program is of an older form than the others'. Its settings lie closer together, Sony's list of speeds is packed in another way, and the text is
put together by other code. `src/shutter.S` has a form for it (`#ifdef A6700`).

| Camera | The routine | Its state | Sony's instructions |
|---|---|---|---|
| A7 IV 6.02 | `0x16d3000`, 2,860 bytes | `0x8f5ffe0` | 19 |
| A7C II 2.01 | `0x161b000`, 2,816 bytes | `0x98a1f00` | 18 |
| A7CR 2.01 | `0x161b000`, 2,816 bytes | `0x98a1f00` | 18 |
| A7R V 4.00 | `0x1697000`, 2,860 bytes | `0x8e83f00` | 19 |
| A7S III 5.01 | `0x1696000`, 2,840 bytes | `0x8ecdf00` | 19 |
| A6700 2.00 | `0x1730000`, 2,696 bytes | `0x148e8f00` | 15 |
| ZV-E1 2.02 | `0x17d2000`, 2,832 bytes | `0x9691f00` | 18 |
| ZV-E10 II 1.02 | `0x15cd000`, 2,816 bytes | `0xb7b9f00` | 18 |

`src/places.toml` holds every place, also of the functions the routine calls. `src/build_shutter.py` builds the routine and writes the recipe's inputs. Before that
it checks every place against the camera's own file:

- Each instruction that is changed, and each one the routine goes back to, is the one expected, and the program can get to the function it is in.
- The settings, and the numbers of their values, are held to Sony's own names for them, which the program has tables of.
- The functions by which a person can change the frame rate are searched for in the whole program, from the settings on. If one is not hooked, or one that is
  hooked is never called, nothing is built. The entry of each setting in Sony's menu table must lead to the one listed first.
- The menu, and a phone or computer, ask for one speed and not for steps. Their calls stay Sony's. They are searched for in the program too: it must be those in the
  file, all of them and no other.
- Three numbers that the emulation could not find wrong, because it takes them from the same file, are read from Sony's own code: what a key without a
  function is, where a view says what it shows, and where its text widget is.

With `--contributed` it gives the contributed routine, byte for byte, on the ZV-E1 and the A7S III.

## What is different from the contributed form

`src/shutter.S` marks every difference. Both forms were run beside Sony's own program in an emulator.

1. It starts switched off. The contributed form shows 180° from the start, whatever the shutter is.
2. It steps aside while Variable Shutter is On. The contributed form keeps the wheel and shows an angle that is not there.
3. The box shows the angle only while the camera's shutter is the one that belongs to it. The contributed form goes on showing 180° after 1/500 was set from
   a phone, or after 60p was chosen in another mode.
4. Quick turns of the wheel end at the right speed. The camera answers a step a moment later. The contributed form counts the next step from the old speed: six
   quick clicks from 180° to 86.4° at 25p end at 1/250 if the camera takes 150 ms, and the box still says 86.4° (1/100). How long a real camera takes is not
   known.
5. On the ZV-E1 the steps Sony's code marks with 1 are angle steps too, as in the contributed form for the A7S III.
6. C1 stays Sony's in playback.
7. The frame rate is read without taking a lock, because the drawing code asks for it now, and the counters for tests are gone.
8. The frame rate comes from the settings that hold it. The contributed form reads the S&Q rate from a setting that has nothing to do with it, on both cameras,
   and on the A7S III the movie's frame rate from the rate S&Q clips are recorded at. So 180° in S&Q at 100 frames a second was 1/500 there (1/200 is
   right), and in a movie at 50p on an A7S III whose S&Q clips are recorded at 23.98p it was 1/50 (1/100 is right). On the ZV-E1 the movie's own rate was
   right, and that is what the testers used. Here a new rate is also followed when it is chosen in the menu for S&Q.
9. On the ZV-E1 the screen is told of a change by Sony's function for that. The contributed form calls the one next to it, which sends a setting to the other
   processors.

## What ran on a camera

The contributed form, over USB, on two ZV-E1s with firmware 2.02 and an A6700 with 2.00:

| Who | What |
|---|---|
| Maximapple, PAL, 2 December 2026 | The angle stands in the middle of the shutter box, C1 switches it, the wheel changes the exposure, a new frame rate is followed, nothing shows in photo mode |
| jepidev, NTSC, 23.98p, 2 December 2026 | 180° recorded at 1/40 instead of 1/50: the list of speeds then held three that the camera skips. Maximapple cured it |
| Maximapple, NTSC, 3 and 6 December 2026 | 180° is 1/50 at 23.98p and 1/60 at 29.97p; switching it on and off, the wheel and taking the change out again work |
| antodellarte, A6700, PAL, 11 December 2026 | Maximapple's first port to this camera did not work: the wheel changed the exposure, but C1 did nothing, and only 5.6°, 30°, 45°, 72° and 90° were shown, with `${v2}` behind the number |

Maximapple has found the causes of all three on the A6700 since (a6700-open-gate-test, pull request 27): the key was looked at after Sony had turned it into its
function, the text's pattern had two parts, and the wheel's steps were left to Sony. Here none of them is as it was in that port.

**The form on this page ran on one camera:** antodellarte's A6700, on PAL, from the loader's card in a try in RAM on 26 December 2026. In their words it "works fine" (issue 41).
Which angles and frame rates they tried is not in the report.

Nobody has tried any form with 59.94p and faster, in S&Q, with half-stop steps, with the camera on its side, or on the other six cameras.

## Emulation

`src/emu_shutter.py MODEL/FW --firmware DIR` runs the camera's own `appFw.so` with the feature's records on it: the list of speeds, the functions for the mode, the
format and the rates, the stepping, the text, the view, the live view widgets, the touch belt and the keys. The untouched program runs beside it, and where the
angle is not in charge both must do the same. What must come out is worked out in the script, not read from the routine. The coprocessor, which sets the
shutter, is played: it steps through the list and answers late. 216,717 checks in ten groups on the A7C II, A7CR, ZV-E1 and ZV-E10 II, 219,871 on the A7 IV, A7R V
and A7S III, and 201,648 on the A6700, none failed.

The builder and the emulation were tested too. 53 wrong forms, among them the wrong settings and functions of points 8 and 9, a way left out, one that
nothing calls, and a belt's call taken for the menu's, were all noticed. The emulation alone cannot notice a wrong function for a new rate, because it calls the function the places name: that is what
the builder's search is for.

Then each of the routine's instructions was left out once:

| Camera | Left out | Noticed |
|---|---|---|
| A7 IV | 628 | 568 |
| A7C II | 617 | 559 |
| A7CR | 617 | 559 |
| A7R V | 628 | 568 |
| A7S III | 623 | 564 |
| A6700 | 590 | 532 |
| ZV-E1 | 621 | 563 |
| ZV-E10 II | 617 | 559 |

The others were looked at one by one, and none does anything that could show: they set a frame pointer nobody reads, look a second time at something already
looked at, set what is set already or is set again right after, give back a register that was not used yet, or lead to the next instruction.

## Status

- **Run on one camera in this form, an A6700, in a try in RAM** (issue 41). On the other seven it is emulated only.
- The card with every feature of a body on it passes the loader's own interpreter (`loader/tests/test_records.py`). The whole emulation of the start-up loader
  has a record per body in `catalogue/cameras/<MODEL>/<FW>/runs/`; a body without one for this version is `test`.

## Attribution

`shutterangle3` is by **Maximapple** (`GPL-3.0-only`; ZV-E1 kit, pull request 39; A7S III kit, pull request 24). It grew out of the shutter angle of OpenGate Studio by
**jeromykovatana** (GPL-3.0). **jepidev** found the wrong speed at 23.98p, and **antodellarte** what the first port to the A6700 did wrong. The changes listed above,
the other six cameras' places, the builder and the emulation are Arcane Lantern's.
