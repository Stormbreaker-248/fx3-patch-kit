# Where the app stands

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

What is real in the app, what has run on a camera, and what is still a preview (app 0.3.2). The README has the short form; each part's own README says exactly what has run and what has not. [GUIDE.md](GUIDE.md) walks through the start-up loader's steps.

## Finding and asking the camera, and its Windows driver

In the desktop app, Find my camera and Detect camera really look: they read the computer's USB device list (and, on Windows, its driver list) and send nothing to the camera. "Read its model and firmware" then asks the camera about itself with read-only queries: the model in Mass Storage, the model and firmware in PC Remote mode. Both have run on an Alpha 7 IV (11 December 2026). Read the firmware in PC Remote, then switch to Mass Storage to apply. On Windows, “Set up the camera driver” installs the camera's USB driver after asking (Windows asks for permission too), and “Put Windows' drivers back” undoes it. In developer mode, “Use the app's driver instead of Zadig's” takes a camera from Zadig's driver. None of these has run from the app yet.

## Reports, the run journal and the catalogue

A report names the data it is about, and a run on a camera is written to a journal on this computer as it goes ([Reporting](../README.md#reporting)). The Support screen's Catalogue tab is the catalogue the app ships (signed with the release key from the first release on; until then the app shows it as unsigned).

## The start-up loader

The Set up the loader screen (and the Setup edition) makes your card key, writes the card from the catalogue, and runs the RAM-only try, reading its report back and, under the install rule, the install and remove; the SD loader screen keeps the maintainers' tools. All of it has run on an Alpha 7 IV from the app: the status read, the probe, the RAM-only try, reading its report back and the install on 14 December 2026, and the Setup screen's steps together on 16 December 2026 (remove, the card key, a try card with the A7 IV's nine features, the try and its report, the card for every start, and the install through the rule, whose loader applied that card at the next start).

That was loader 1.8. Loader 1.9, which the app carries since 0.3.0, takes the two facts only a camera gives, the camera application's process id and the card driver's nodes, from the camera at the install, so Install opens on every body after that camera's own RAM-only try: fifteen more bodies (A7C II, FX2, ZV-E1, A7S III, A6700, FX30, FX3, FX3A, A7R V, A7CR, A1, A1 II, A9 III, ZV-E10 II, FX6) have the RAM-only try and the install, and each build passed the whole emulation on its body's own files, the installed route included.

1.9 runs installed on four cameras. On 17 December 2026 the app moved an Alpha 7 IV from 1.8 to 1.9 (remove, a RAM-only try and its report, the install, and a start whose loader applied the card). The other three are testers', by their own reports:

- an FX30 on 6.01 (issue 21, 22 December): it started from the loader after a battery pull, and its Open Gate item, put in place from the card, recorded a 3840x2560 clip;
- an FX3 on 7.02 (issue 22, the same day): it started by itself at several power-on starts. On that FX3 the Open Gate item, up to 0.3.1, restarts the camera on entering Movie with a size chosen, so there it should stay Off. The next version's goes in another way. With it that FX3 recorded 4K 3:2 at 25p twice on 26 December, from the menu in a try in RAM, without a restart;
- a ZV-E1 on 2.02 (issue 30, 23 December): it started by itself after a battery pull, with the Open Gate item, the De-Squeeze menu and the Log and gamut rows from its card.

A start with no card, Remove and long clips have not been reported from any of the three. An A7C II's tester says the loader is installed there too (issue 26); that start's own report has not been read.

Its RAM-only try has run on testers' cameras, by their reports of 18 to 27 December 2026 (issues 6, 9, 10, 11, 14, 16, 17, 18, 19, 20, 26, 28, 30, 32, 34, 36, 37 and 40 to 44): the FX3, the ZV-E1, five FX30s on 6.01, two of them from a Mac (one with USB code of Maximapple's that is not in the app yet, one with the tester's own program), two more Alpha 7 IVs, one of them on PAL, an A7R V on 4.00, on PAL, four A7C IIs on 2.01, an FX6 on 6.02, an A7S III on 5.01, and two A6700s on 2.00, one on PAL and one on NTSC. The one of 24 December, on an FX30, had the Noise Reduction menu, the Open Gate item with playback and the battery percentage on its card, and the tester says all three work; all three have changed since. The tries of 26 December had the first test build of 0.3.2 and found three faults of ours: the Open Gate item did not notice a change of mode (issue 22), a new Log curve was lost after a sleep and came late or not at all on an A7C II, and the Noise Reduction item took no choice on that camera (issue 32). All three are corrected, in the emulator; the first correction ran on the FX3 whose owner found the fault, and on an FX30 (issue 44). On one A6700 the three sizes in the Open Gate item and the shutter angle worked, on the other 5.7K in XAVC S-I 4K, the one size its tester tried (issue 43). The FX30 of issue 44 recorded 5.7K for 10 minutes 49 seconds in one take, and 4K 3:2 at 24p and 30p. On the A7S III twelve features went in from one card (issue 42). The feature against the card warning did not work: the recorder checks the card itself (issue 41). That one is still open.

On macOS the app cannot take a camera's Mass Storage interface yet: macOS's own disk driver holds it, and the app stops there and says so. The camera's steps have run on Windows only. Linux builds and has not been tried on a camera.

## The FX3's battery warning patches (local change)

On the RAM patches screen, for the ILME-FX3 on 7.02: two patches, each with check, apply and put back over USB, gone after a cold boot. Both skip the third-party battery warning and show the percentage in stills, movie, playback and menus. Only one is on at a time, and a put back of either leaves only the firmware's own bytes.

- **Battery Warning Patch - OEM Style**, Sony's own icon with the number beside it: the design `battpct_fx3_v1` by Maximapple and this repository's `battpct_gallery_fx3_v1` (playback and menus) and `battpct_beside_fx3_v1` (Sony's smaller icon there and in movie instead of the wide frame). All three ran on an FX3 on 23 December 2026.
- **Battery Warning Patch - Custom Style**, a smaller number inside the battery, while charging too: the same first two designs and `battpct_inside_fx3_v4`. Its v3 ran on that FX3 the same day, in stills, movie and playback, but it could make menu texts small (seen on 27 December 2026). v4 puts that right and has passed the emulator only.

Put back of both ran on that FX3 the same day: every place was written and read back as the firmware's own. In movie Sony's own display for a third-party battery is an empty frame without a number. Changing from one patch straight to the other has passed the emulator only. How they are made: [ram/README.md](../apps/desktop/src-tauri/ram/README.md).

## The Open Gate menu's way in on the FX3 (local change)

On 26 December 2026 an FX3 on 7.02 (PAL, XAVC S 4K 25p, SteadyShot Off) ran Arcane Lantern's `ogmenu_pal_fx3_v4` in a try in RAM. The size was taken, the camera went from movie into playback and back, and the picture stayed 16:9, with no restart. A read of the menu's own memory showed the choice still waiting and nothing changed: the item looked for the step's mode at 0x6d8 of its object, and Sony keeps it at 0xf6d8. Our `ogmenu_fx3_v4b` and `ogmenu_pal_fx3_v4b` have the right place. They passed the block's emulation (547 and 538 cases). The same day that FX3 ran `ogmenu_pal_fx3_v4b` in a try in RAM: after playback and a half-press the menu's memory showed all three levels on, one change and no error, and the camera recorded 18 seconds of 3840 x 2560 at 25p (H.264, 456 frames, all decode, picture down to the last line) without a restart. In the same battery session it recorded a second one of 39 seconds (984 frames), then, with the item at Off and the same way through playback, 24 seconds of 3840 x 2160 (600 frames); all decode. Not tried on a camera: 4224 x 2816, NTSC, clips of several minutes, and the card for every start. Arcane Lantern has since corrected the place on all 13 bodies, with this correction in the history. This version carries their `ogmenu_fx3_v5` and `ogmenu_pal_fx3_v5` unchanged: the same way in, and while a size waits the item's name says where to go. Those two have been emulated only.

**The way without the playback button (test version, 27 December 2026).** `ogmenu_fx3_v6n` and `ogmenu_pal_fx3_v6n` stand on Arcane Lantern's `ogmenu_fx3_v5`. A choice made in movie asks for Sony's own option NEUTRAL, the size goes in right after that step, then NONE is asked for, which enters movie from the beginning. NONE is asked for only while NEUTRAL is both asked for and in place. The same day that FX3 ran `ogmenu_pal_fx3_v6n` in a try in RAM: the picture changed to 3:2 by itself after each of two choices in movie, and back to 16:9 after Off, with no restart. The menu's memory showed three changes without an error, and the three clips have 3840 x 2560, 4224 x 2816 and 3840 x 2160 at 25p with no frame missing (31 to 38 seconds each). The base, v5, ran on that FX3 the same day in a try in RAM: about 20 minutes each at 3840 x 2560 and 4224 x 2816, 25p, with no restart.

## Why did the camera restart?

It stands after the three steps on the Set up the loader screen, so in the Setup edition too, and on the full app's SD loader screen. It reads the log that the camera's image processor keeps over a restart, and says in plain words whether the camera restarted by itself, and why. It is real, for the 16 bodies with a start-up loader: one read-only library goes to the camera in the same kind of session as the loader's jobs. It has passed an emulator with each body's own code. No camera has run it from the app; the USB kits' read of the same log has run on ten of the sixteen.

## Everything else

Everything else runs on demo data: no other patch is applied to a camera over USB, the Card bundle and Keys screens sign nothing, no Pico is flashed. Each action is a stub behind `apps/desktop/src/lib/api.ts`, to be replaced one by one. Every screen says what on it is simulated or not there yet, and what it waits for.
