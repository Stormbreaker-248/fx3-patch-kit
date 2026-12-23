# Where the app stands

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

What is real in the app, what has run on a camera, and what is still a preview (app 0.3.1). The README has the short form; each part's own README says exactly what has run and what has not. [GUIDE.md](GUIDE.md) walks through the start-up loader's steps.

## Finding and asking the camera, and its Windows driver

In the desktop app, Find my camera and Detect camera really look: they read the computer's USB device list (and, on Windows, its driver list) and send nothing to the camera. "Read its model and firmware" then asks the camera about itself with read-only queries: the model in Mass Storage, the model and firmware in PC Remote mode. Both have run on an Alpha 7 IV (11 December 2026). Read the firmware in PC Remote, then switch to Mass Storage to apply. On Windows, “Set up the camera driver” installs the camera's USB driver after asking (Windows asks for permission too), and “Put Windows' drivers back” undoes it. In developer mode, “Use the app's driver instead of Zadig's” takes a camera from Zadig's driver. None of these has run from the app yet.

## Reports, the run journal and the catalogue

A report names the data it is about, and a run on a camera is written to a journal on this computer as it goes ([Reporting](../README.md#reporting)). The Support screen's Catalogue tab is the catalogue the app ships (signed with the release key from the first release on; until then the app shows it as unsigned).

## The start-up loader

The Set up the loader screen (and the Setup edition) makes your card key, writes the card from the catalogue, and runs the RAM-only try, reading its report back and, under the install rule, the install and remove; the SD loader screen keeps the maintainers' tools. All of it has run on an Alpha 7 IV from the app: the status read, the probe, the RAM-only try, reading its report back and the install on 14 December 2026, and the Setup screen's steps together on 16 December 2026 (remove, the card key, a try card with the A7 IV's nine features, the try and its report, the card for every start, and the install through the rule, whose loader applied that card at the next start).

That was loader 1.8. Loader 1.9, which the app carries since 0.3.0, takes the two facts only a camera gives, the camera application's process id and the card driver's nodes, from the camera at the install, so Install opens on every body after that camera's own RAM-only try: fifteen more bodies (A7C II, FX2, ZV-E1, A7S III, A6700, FX30, FX3, FX3A, A7R V, A7CR, A1, A1 II, A9 III, ZV-E10 II, FX6) have the RAM-only try and the install, and each build passed the whole emulation on its body's own files, the installed route included.

1.9 runs installed on one camera: on 17 December 2026 the app moved an Alpha 7 IV from 1.8 to 1.9 (remove, a RAM-only try and its report, the install, and a start whose loader applied the card). Its RAM-only try has also run on testers' cameras, by their own reports of 18 to 22 December 2026 (issues 6, 9, 10, 11, 14, 16, 17, 19 and 20): an FX3 on 7.02, three FX30s on 6.01, two more Alpha 7 IVs, one of them on PAL, and an A7R V on 4.00, on PAL. One of those FX30s then had 1.9 installed and started from it after a battery pull (issue 21, 22 December 2026): the first install reported on a body other than the Alpha 7 IV. Its Open Gate menu was put in place from the card and a 3840x2560 clip recorded; a start with no card, Remove and long clips were not tried there. A tester's FX3 on 7.02 has it installed too (issue 22, the same day): it started by itself at several power-on starts. On that FX3 the Open Gate item restarts the camera on entering Movie with a size chosen; the cause is not found, and the item should stay Off on an FX3. No install has been reported on any body but the Alpha 7 IV.

On macOS the app cannot take a camera's Mass Storage interface yet: macOS's own disk driver holds it, and the app stops there and says so. The camera's steps have run on Windows only. Linux builds and has not been tried on a camera.

## The FX3's battery warning patches (local change)

On the RAM patches screen, for the ILME-FX3 on 7.02: two patches, each with check, apply and put back over USB, gone after a cold boot. Both skip the third-party battery warning and show the percentage in stills, movie, playback and menus. Only one is on at a time, and a put back of either leaves only the firmware's own bytes.

- **Battery Warning Patch - OEM Style**, Sony's own icon with the number beside it: the design `battpct_fx3_v1` by Maximapple and this repository's `battpct_gallery_fx3_v1` (playback and menus) and `battpct_beside_fx3_v1` (Sony's smaller icon there and in movie instead of the wide frame). All three ran on an FX3 on 23 December 2026.
- **Battery Warning Patch - Custom Style**, a smaller number inside the battery, while charging too: the same first two designs and `battpct_inside_fx3_v3`. It ran on that FX3 the same day, in stills, movie and playback.

Put back of both ran on that FX3 the same day: every place was written and read back as the firmware's own. In movie Sony's own display for a third-party battery is an empty frame without a number. Changing from one patch straight to the other has passed the emulator only. How they are made: [ram/README.md](../apps/desktop/src-tauri/ram/README.md).

## Everything else

Everything else runs on demo data: no other patch is applied to a camera over USB, the Card bundle and Keys screens sign nothing, no Pico is flashed. Each action is a stub behind `apps/desktop/src/lib/api.ts`, to be replaced one by one. Every screen says what on it is simulated or not there yet, and what it waits for.
