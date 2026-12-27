# Guide: the start-up loader, step by step

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

The start-up loader is the part of the Patch Kit that reaches a camera today. It puts changes from a card you made into the camera's memory: first once, as a try that taking the battery out undoes, and then, if you choose, at every start. This page walks through it and answers the questions people ask first.

This program comes with ABSOLUTELY NO WARRANTY. Patching a camera is at your own risk.

## What you need

- **A camera on the list, on the exact firmware.** Alpha 7 IV 6.02, A7C II 2.01, A7CR 2.01, A7R V 4.00, A7S III 5.01, A1 4.00, A1 II 4.00, A9 III 4.00, A6700 2.00, ZV-E1 2.02, ZV-E10 II 1.02, FX2 1.01, FX3 7.02, FX3A 2.02, FX30 6.01, FX6 6.02. The firmware is on the camera at MENU › Setup › Setup Option › Version. On another version every step is refused and nothing is written.
- **A Windows computer.** The camera's steps have run on Windows 10 and 11 only. On macOS the app cannot take the camera's USB interface yet (macOS's own disk driver holds it); that is being worked on. Linux builds, and has not been tried on a camera.
- A memory card the camera accepts, a USB cable, and a charged battery.

## Get the app

Installers for Windows, macOS and Linux are on the [releases page](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/releases) from 0.3.1 on. They are not code-signed yet, so Windows and macOS warn about an unknown publisher; each release lists its files' SHA-256 ([RELEASING.md](RELEASING.md)).

There are two editions of the same program:

- **Arcane Lantern Setup** is one page: the loader's three steps, and after them *Why did the camera restart?*. Start with this one.
- **Arcane Lantern Patch Kit** holds every screen. Its *Set up the loader* screen is the same page. Most of its other screens are still previews on demo data, and each says so.

To build it yourself, see the README's [Build and run](../README.md#build-and-run). `npm run tauri dev` is the app. `npm run dev` is only its interface in a browser: it has no USB, and every run in it is a demo.

## The three steps

### 1. Your camera

Pick your camera and its firmware, or let the app find it. On Windows the camera needs a USB driver the app can use: the app offers to set it up (Windows asks for permission too) and can put Windows' own drivers back.

### 2. Try it in RAM

1. **Make my card key.** The app makes a key of your own, once, and keeps it on this computer. It signs your cards with it, and the camera will apply only cards signed with it.
2. **Choose what goes on the card.** What works on your camera is ticked. The rest has run in the emulation or is being tested; a try is the safe place to see it.
3. **Write the try card.** Pick the card's top folder (in a card reader). The app writes one file there, `ALANTERN.BIN`. A card freshly formatted in the camera is best.
4. **On the camera:** put the card in; take the battery out for 10 seconds and put it back; switch on in stills (photo) mode; connect it by USB in Mass Storage mode.
5. **Try in RAM.** The loader goes to the camera's RAM disk, starts once and applies the try card once. Nothing goes to the camera's own storage.
6. **Wait a minute, then Read the try's report.** The camera checks for 60 seconds that it stays up, and only then is its report whole. The app counts down.

When it says **The try worked**, it also says what to do with each thing it put in place. A try shows that the loader put the card in place and the camera stayed up; what each change does on your camera is yours to see. **Taking the battery out for 10 seconds undoes all of it.** There is one try per battery session.

Then tell us: **It works: report it** opens a filled-in form on GitHub in your own browser, where you sign in and send it. The app sends nothing itself. If something went wrong, **Something's wrong** opens the same window for a problem, and what went wrong is yours to write.

### 3. Install (your choice)

Install opens for a camera when its own try worked, you marked it working and you pasted the link of the report you sent. First write **the card for every start**, then press **Install**.

The install writes the loader's few files to the camera's own storage, with one line that makes the camera load it at start. From then on, at each start with your card in it, the camera applies the card.

How far this has run: the installed loader runs on one Alpha 7 IV since 17 December 2026 and, by their testers' reports, on an FX30, an FX3 and a ZV-E1. On the other bodies it has passed the whole emulation on that body's own files, and no start of an installed loader has been confirmed from a camera. If you install on one of those you are among the first, and your report is what moves it on.

## What an installed loader does, and how it goes away

- It applies **only a card signed with your key**. A card with no `ALANTERN.BIN`, or with one it cannot verify, means nothing is applied at that start and the camera runs as Sony made it. The loader stays.
- **Remove** in the app takes it out again.
- **It removes itself with no computer** when the camera cold-starts twice in a row with no card in it: battery out, card out, battery in, switch on; twice.
- **It removes itself if the camera fails to stay up** for a minute after the loader acted, twice in a row, and it applies nothing at that start.
- **Any doubt about its own counters ends in removal.** A wrong count costs you a reinstall, never a camera.
- **Use Remove before a firmware update, a settings reset or sending the camera for service.**

The rules it is built to are in [loader/RULES.md](../loader/RULES.md); how it works is in [loader/README.md](../loader/README.md).

## Questions

**Is it permanent?** A try in RAM is not: taking the battery out undoes it. An installed loader stays until you remove it or it removes itself, as above.

**My camera is not on the list.** Then the app has nothing for it. The Alpha 7 III and the A7C are on an older platform the loader does not run on yet; they keep their own kits until it does.

**Does it run on macOS or Linux?** Not on macOS yet: the app stops when it tries to take the camera's USB interface. Linux has not been tried on a camera.

**The app only does demo runs.** Either you are in the browser preview (`npm run dev`), where every run is a demo, or you are on one of the full app's preview screens (Start, RAM patches), which say "Simulated" at the top. The loader's three steps are the part that reaches the camera.

**It says a module was left out.** A card carries some things twice, once for NTSC and once for PAL (the Open Gate menu is one), and the camera takes the one for its own setting. The other is left out on purpose. Older versions worded this as "applied 9 of 10".

**Install says `/etc/ld.so.preload` exists already.** Something else already starts with your camera: an earlier copy of this loader, or another project's program. The install writes nothing while that file is there, because it never replaces a line it did not write. If it is this loader, press **Remove** first. If it is another project's, take that out with its own tool, then install. A ZV-E1's owner had to do that first (issue 30).

**A try says "a guard does not hold".** At one place the camera's memory was not as Sony's update has it. The loader then writes nothing for that feature and leaves out the ones after it on the card. Most often something had changed the place before: the installed loader, from a card with the same features, or a USB kit since the last battery change. Take the battery out for 10 seconds, start with the try card in the camera, and try again. If it says the same again, send the report.

**A try says "no ALANTERN.BIN", and the file is on the card.** First check that this is the card in the camera, and that the file is in its top folder, not in a folder inside it. If both are right, the card has probably had more than a thousand files deleted from its top folder. The loader looks at the first 4,096 entries of that folder only; a file takes three or more, and deleted ones still count (a tester's A7C II, issue 37). Copy what you want to keep, format the card in the camera, and write it again. An installed loader that puts nothing in place with the card in the camera can have the same cause.

**Which Open Gate size should I choose?** Start with **4K 3:2** at 24p (25p on PAL): it is the whole picture of the sensor, it is the lightest to record, and it is the size most cameras have run. The others:

- **5.7K 3:2** has the most detail, on the A7 IV, A7C II, FX2, FX30 and A6700. A tester's A6700 got very hot with it: keep takes short there. On another one the recording stuttered heavily while the lens zoomed, and was smooth otherwise: do not zoom while you record. On the ZV-E10 II it is an enlargement: no more detail than 4K 3:2.
- **4.2K 3:2** (A7S III, ZV-E1, FX3, FX3A) is the sensor pixel for pixel.
- **5K 3:2** (A7 IV, A7C II, FX2) is the largest size for 30p. 5.7K at 30p is more than the camera can write.
- **4K 3:2 (60p)** (A7R V; on PAL 50p) is for motion. It is softer than 24p, takes XAVC HS 4K only, and wants SteadyShot and Proxy Recording Off.
- **4K 3:2 (25/50p)** (FX30 and A6700 set to PAL) takes 50p too, in XAVC S 4K or XAVC HS 4K, with the same picture as at 25p. Four older lenses give a slightly tighter one at 50p: E PZ 16-50mm F3.5-5.6, E 16-70mm F4, E 10-18mm F4 and E 35mm F1.8.
- **6.9K 1.6x** (A7 IV, A7C II, FX2) is for 1.6x anamorphic lenses. With any other lens the picture looks stretched sideways.
- **HD 10-bit (100p)** (A7 IV, A7C II, FX2 set to PAL) is no open gate: it is Sony's own 16:9 Full HD at 100p, for slow motion, with less noise in the shadows and in 4:2:2 10-bit. Set XAVC S HD, 100p, Record Setting 100M and Proxy Recording Off. Max-Sum ran it on an A7 IV over USB; from the menu it is emulated only.
- **HD from 6K (60p)** (FX30 and A6700; on PAL 50p) is no open gate either: Sony's own 16:9 Full HD, made from all of the sensor's 6K pixels instead of a part of them. It is sharper and has less noise. First set File Format to XAVC S HD, at 60p, on PAL at 50p: with another format the item does not take the choice, and it does not say why. gudelgado1 worked it out and ran it on an FX30 over USB, at 60p. From the menu a tester's A6700 recorded good clips with it, on PAL; on the FX30 the menu's version is emulated only.
- **4K 3:2 300M** and **4K 16:9 300M** (ZV-E1) give the 4K picture up to three times the bits: about 300 Mb/s with Record Setting on 100M or 140M, about 200 with the smaller settings, whatever number the menu shows. The first is open gate, the second Sony's own 16:9 picture. Use a V60 card. Maximapple recorded two short clips with them over USB; from the menu they are emulated only.

The numbers after a name are the frame rates that size takes: `4K 3:2 (24/30p)`. XAVC S 4K takes every size at every rate in its name, but not the A7R V's 60p and 50p, and not the two Full HD ones. XAVC HS 4K and XAVC S-I 4K take some of them: the [feature's page](../catalogue/features/open-gate-menu/README.md) has the table for each camera, and says what has run on one and what has not. XAVC S-I 4K needs a V90 card.

**Open Gate: the picture stays 16:9, or the clip does not open.** Choose the size in stills (photo) mode, then switch to movie. If you chose it while already in movie mode, switch to stills and back before recording. **On the FX3, FX3A and ZV-E10 II it is the other way round:** choose the size in movie, press the playback button, then the shutter button halfway to go back, and record. Do that again after each switch-on and after each time in stills mode. **Since 0.3.2 the item tells you:** while your choice still waits, its name reads `Open Gate: go to stills` (FX3, FX3A, ZV-E10 II: `go to playback`; FX6: `go to thumbnails`). Go there and back; when the name is plain `Open Gate` again, the camera records what the item shows. Check the clip on a computer first; playing it in the camera is the next question.

**Can I play open-gate clips in the camera?** It depends on the body and the size. The Open Gate menu now carries the kits' playback steps, and they are in place only while the size is chosen:

- **5.7K clips (FX2, A7 IV, A7C II, FX30, A6700):** keep the item on 5.7K and the dial on stills, then press play. The ZV-E10 II cannot do that, because no size is in place there on stills: play its 5.7K clips on a computer. Record 5.7K in 10-bit. An 8-bit (4:2:0) 5.7K clip on the card can freeze playback until the battery is taken out. Never use Recover Image DB on a card with 5.7K clips.
- **4K 3:2 clips (FX30, A7C II, A7CR, A6700, ZV-E1, A7S III):** keep the item on 4K 3:2. The A7 IV, FX2 and ZV-E10 II play them without help.
- **4.2K, 5K and 6.9K clips: do not play them in the camera**, on any body. A tester's ZV-E1 could not show its 4.2K clips, and a second try hung it.
- **HD 10-bit clips, HD from 6K clips and clips of the ZV-E1's 300M sizes:** nobody has tried them in the camera. Play them on a computer.
- **FX3 and FX3A: do not play them in the camera.** After "Unable to display", a second try froze testers' cameras until the battery was out. When you go through the playback screen to get into open gate, go straight back.

One FX2, one FX30 and one ZV-E1 have played such clips with these steps, applied over USB. From the menu, two FX30s have played their 4K 3:2 clips, and one of them a 5.7K clip, each in a try in RAM (issues 34 and 44); on the other bodies that is emulated only. If a clip says "Unable to display", do not try it again: check it on a computer, and tell us.

**Open Gate stays on Off, or went back to Off.** A size is made for the frame rates in its name: `4K 3:2 (24p)` for 24p only, `4K 3:2 (24/30p)` for both, on PAL `(25p)`. Set XAVC S 4K at one of those rates, Super 35 off, no S&Q or time-lapse, and no RAW output to a recorder. (Some sizes also take XAVC HS 4K at 24p, or XAVC S-I 4K. 60p and 50p take XAVC HS 4K; on the FX30 and A6700 50p takes XAVC S 4K too. HD 10-bit takes XAVC S HD at 100p, HD from 6K at 60p or 50p.) Do that first, then choose the size: with other settings the item does not take it. If you change them later, the item goes Off by itself and you record as without it. The size you had is remembered: set them back, switch to stills and back to movie (FX3, FX3A, ZV-E10 II: playback and back), and it is there again. Choosing Off, or taking the battery out, ends that.

- **Chosen in movie mode, or switched the camera on with the dial on movie?** Then too: stills and back to movie before you record.
- **On the FX3, FX3A and ZV-E10 II** it is playback and back, never stills. After a switch-on or stills the item reads Off there, but it remembers your size: camera on movie, playback button, shutter button halfway.
- **On the FX6** there is no stills mode: open the thumbnails and go back to the picture. It needs XAVC-I or XAVC-L, 3840x2160, 23.98p, scan mode FF, S&Q Motion and Proxy Rec off.
- **Recording RAW to an external recorder?** Open Gate goes Off while RAW Output is on and such a recorder is connected. Connect it before you go to movie, or set Open Gate to Off first: what happens when you plug it in during movie, with a size in place, is not known.

This is new in 0.3.2 and has passed the emulation. One part has run on a camera: on a tester's FX30 a size chosen in movie went in after stills and back (issue 44). Up to 0.3.1 the item looked at the File Format alone. At another frame rate, or in S&Q, the camera could then restart on the way into movie, or record nothing (a tester's A7C II, issue 28). An A7R V that would not switch off after recording may have the same cause (issue 16). If you have 0.3.1, set the item to Off before you change File Format, frame rate or Super 35. If a camera will not switch off, take the battery out.

**The live view has a pink or black band, or turns purple, after I switch from stills to movie with Open Gate chosen.** Testers saw this on an A6700, an FX3 and an A7S III with the USB kits, and the menu's versions up to 0.3.1 can do it on any body. The clips are not affected, and starting and stopping a recording clears the picture. Himpq found the cause on their A6700 and cured it there. Since 0.3.2 the Open Gate item has that cure on all 13 bodies; on the others it has been emulated only, so please tell us what you see. The USB kits do not have it yet.

**The open-gate picture is too wide in the viewfinder, or on an HDMI monitor.** The clip is right. Only the rear screen gets the true 3:2 shape; the viewfinder and HDMI squeeze the whole picture into 16:9, about a fifth too wide. On the A7S III the viewfinder should be right as well, and the FX6's own screen shows it too wide. Use the rear screen when shapes matter. **On the FX30, HDMI is right too since 0.3.2:** the whole 3:2 picture, black at both sides, with the focus and tracking frames. That is gudelgado1's change, which ran on two FX30s over USB; from the menu it is emulated only.

**After using 5.7K, S&Q in HD at 240 fps restarts my camera.** Seen on a tester's FX30 after its USB kit's 5.7K. That kit's step, and our Open Gate item up to 0.3.1 on the A7 IV, A7C II and FX2, set a value the camera saves when you switch it off, so taking the battery out does not clear it. The newer Open Gate item no longer sets it, and it clears one that was left: choose any size, set the item back to Off, then switch the camera off with the power switch and wait a few seconds. The item does this on the FX30, A6700 and ZV-E10 II too, after their USB kits' 5.7K. (On the ZV-E10 II do it in movie, and open playback and go back after each of the two choices.) Putting the value back and switching off with the power switch cured the tester's FX30 over USB; from the menu it is emulated only so far.

**FX6: there is no Open Gate item under Rec Format.** The item is offered when the camera starts with Rec Format's Frequency on 23.98, the one rate the size is made for: set 23.98 and start the camera again. In 0.3.0 and 0.3.1 it was never offered, because the module looked at the wrong setting (issue 18).

**FX6: `E95-311`, beeps and a blinking lamp with open gate on.** It is the camera's notice that a picture of the sensor did not come through in time, and it stays until you switch the camera off. Both FX6s that recorded with the USB kit showed it, and went on recording. Since 0.3.2 the Open Gate item keeps it from being shown (zayday2255's step). That does not bring a lost picture back, so look at your clips. If they have a black strip at the top, choose *4K 3:2 Dist.Off (24p)*: the same size without the camera's correction of lens distortion, which may be the cause. One of the two testers reported such a strip. Neither size has run from the menu yet. If you have used the USB kit's `--fix` option, that correction stays off even after a battery pull; the [feature's page](../catalogue/features/open-gate-menu/README.md#known-problems) says how to clear it.

**FX30: the camera restarts when I change to XAVC HS 4K.** Three testers saw it with the USB kit, when they changed the File Format in movie mode with open gate in place. A fourth recorded in that format. The Open Gate item now has the encoder settings that kit lacks and is made for XAVC HS 4K too, and a tester's FX30 has recorded 4K and 5.7K 3:2 in it at 24p (turbojosh22, issue 44). Nobody has reported a change of the format in movie mode with the item. So change the File Format in stills mode, then switch to movie. On PAL, 50p in XAVC HS 4K 4:2:2 10-bit restarted a tester's FX30 when the recording started; the likely cause is cured in the item, but choose 4:2:0 for a take that matters.

**FX3: the camera restarts when I enter Movie with Open Gate chosen.** That was a tester's FX3 on PAL, with the menu up to 0.3.1 (issue 22). The camera's log shows that it stops itself on purpose, because some pictures of the sensor did not finish. On FX3s with the USB kit this came when open gate was put in place on stills and movie entered after it. It did not come when movie was on already and the way back led through the playback screen (Titu63, on NTSC and PAL; ProjectFaceroll, on PAL). Since 0.3.2 the item goes in only that way on the FX3, FX3A and ZV-E10 II: choose the size in movie, press playback, then the shutter button halfway. Set SteadyShot to Off in movies: SonyHax found on their own FX3 that the restart did not come then, and the tester's was on Standard. **That FX3 has recorded this way since**, twice and without a restart: 4K 3:2 at 25p on PAL, SteadyShot Off, in a try in RAM (Stormbreaker-248). In the first test build of 0.3.2, of 26 December 2026, a chosen size never went in; use a newer one. If your camera restarts, set the item to Off, read the log with the app (*Read the log*, after the loader's three steps) before you switch the camera off, and tell us. The restart puts the camera back to stock; two in a row inside a minute make an installed loader remove itself, which is what it is for. On the FX30 and A7S III keep SteadyShot on Off or Standard with Open Gate: the sizes are not made for Active (the FX30's kit says so).

**ZV-E10 II: the camera restarts with Open Gate chosen.** Most of them do, so far. The size is the USB kit's, and over USB it restarted eight of the ten cameras testers gave a clear report on. With the taller sensor picture some frames do not finish, and after eleven of those the camera restarts itself on purpose. It is stock again afterwards. The other two cameras record as long as the dial stays on movie; on both, stills and back ended in a crash. So since 0.3.2 the item goes in on the way through playback instead, as on the FX3 (above), and never on stills. That may help a camera like those two. Nobody has tried it yet. If yours restarts, leave the item Off. Why it holds on some cameras is not known. The other features on this camera's card do not need the taller picture.

**Open gate from the menu shows hot or dead pixels.** The camera's own pixel correction is set up for the 16:9 picture, and in open gate it misses. The kits' step for it (`ddxbase`) is now part of the menu's open gate on the A7 IV, A7C II, A7CR, A7R V, A7S III, A6700, FX2, FX30, ZV-E1 and ZV-E10 II. It has worked over USB on FX30s and a ZV-E1, and seems to on one A7S III; from the menu it was in place in one FX30's try (issue 34), whose tester does not mention such pixels. On the A7R V, A7CR, A6700 and ZV-E10 II that step alone would correct the wrong pixels, so they have a second one with it, which no camera has run yet. If you have one of these, you can check it in a minute: lens cap on, ISO 12800, a few seconds with the size chosen and a few with Off. Tell us whether white dots show. The FX3, FX3A and FX6 do not have the step, and the A7R V's 60p and 50p are left out of it: that footage can still show such pixels.

**Can I turn the movie noise reduction off, and on again?** Yes, with the Noise Reduction and Roll Lock menu on the card (13 bodies: every one with an Open Gate menu). Its items are at the end of Movie Settings, on the FX6 at the end of Noise Suppression. Noise Reduction switches everything; the four NR items switch one part each. Nothing is saved: the power switch keeps your choice, a battery pull brings everything back to On. Its first version worked on one FX30, in its tester's words (issue 34); on the other cameras it has not run yet.

**Noise reduction stays off after a USB kit's step, even with the battery out.** The kits' temporal, spatial and color steps set values the camera saves when you switch it off. Put them back with the kit's own put-back step, or choose On in the Noise Reduction item. Then switch the camera off with the power switch, so that it saves the value it came with.

**The Noise Reduction item stays on On, whatever I choose.** In the first test build of 0.3.2 that was a fault of ours, on some cameras and not on others (a tester's A7C II, issue 32): take a newer build. Otherwise look where the camera stands: the item takes a choice on stills and in movie mode, not during a recording and not in playback. If it still goes back to On, please tell us, with the app's report.

**Which De-Squeeze choice fits my anamorphic lens?** The choices are the shape of the finished picture, not the number on the lens. For a 3:2 picture: **2:1** for a 1.33x lens, **2.25:1** for 1.5x, **2.39:1** for 1.6x, **2.55:1** for 1.7x. The ones with a V are for the same lenses with the camera on its side. For a 16:9 movie with a 1.33x lens: **2.39:1**. The menu changes the preview only, never the recording. After a switch-on it is back at its first choice, Off or 3:2: choose again. It is on nine bodies; the [feature's page](../catalogue/features/desqueeze-menu/README.md) says where the preview follows on each. In movie mode the A7 IV, A7C II, FX2, ZV-E1 and ZV-E10 II need an Open Gate size for it: choose the size first, then the shape. On the A7S III, A7CR and A6700 it is new, and no camera has run it yet. The FX3, FX3A and FX30 have Sony's own De-Squeeze Display.

**I chose Log R or Log A4, and the picture still looks like S-Log3.** Three things can do that:

- **The ISO, on every camera.** At the expanded values below the base ISO, shown between two lines, the curve stays S-Log3. Use the base ISO or above.
- **A sleep, on every camera, up to 0.3.1 and in the first test build of 0.3.2.** After the power switch, or when the camera has gone to sleep by itself, Sony's curve is back while the profile still says Log R (issue 32). Since 0.3.2 the row is put in again after each switch-on. With an older version choose S-Log3 in the profile and then your row again, each time the camera was off. On the seven cameras of the next point that is not enough.
- **The old curve staying on, on the A7C II, A7CR, FX2, ZV-E1, ZV-E10 II, A1 II and A9 III,** in the same versions: these cameras kept the curve they had until something else changed, while the new colors showed at once. Since 0.3.2 the rows ask the camera for the new curve. With an older version nothing we know of brings it for certain: a tester chose the rows again and again, in two profiles, and only the colors changed.

Both corrections have been emulated only, so please tell us what you see.

**Can I stop the stabiliser from turning the picture behind an anamorphic lens?** Yes, with Roll Lock in the same menu, on 10 bodies (not the FX2, FX6 and ZV-E10 II). On stops the sensor from turning; it still moves up, down and sideways. It is Off at the start, and a battery pull brings it back to Off. With a normal lens leave it Off. Maximapple found and built the change for the USB kits, where it ran on one ZV-E1 without trouble; whether the roll was locked could not be told on the screen. The menu item has not run on a camera yet.

**Can I set the shutter as an angle?** The FX2, FX3, FX3A, FX30 and FX6 have that in Sony's own menu. On the A7 IV, A7C II, A7CR, A7R V, A7S III, A6700, ZV-E1 and ZV-E10 II put *Shutter angle* on the card. In movie mode, with the shutter set by hand, C1 (Custom Button 1) switches it on: the shutter box shows 180°, and the shutter wheel goes through 19 angles from 360° to 5.6°. The camera takes the nearest speed it has, so a click can change only the number; the [feature's page](../catalogue/features/shutter-angle/README.md) has the table. Keep Variable Shutter off. In these modes C1 no longer does what you set it to, so put that on another button. After a battery change press C1 again. Maximapple's first form of it ran on two ZV-E1s over USB; this one on one A6700 so far, in a try in RAM.

**The warning about a slow card is gone, but the recording stops at once.** That is the feature *SD card speed check off*, and it does not help yet: leave it unticked. The camera checks the card twice, in the menu and again when a recording starts, and the feature takes away the first check only. Use a card of the speed the camera asks for; XAVC S-I 4K needs V90.

**Can the camera show the percentage of a third-party battery?** Yes, if the battery reports its charge to the camera: put *Third-party battery percentage display* on the card (15 bodies). The shooting screens then show the number, which the camera otherwise hides. On the FX3, FX3A and FX30 playback and the menus show it too. Look for it with the USB cable out: while they are powered over USB, these three show no number with any battery. Sony's warning about such a battery stays, and you still confirm it. The first version worked on one FX30 (issue 34); the one for every screen has not run on a camera yet.

**My camera says *Running on NTSC* (or *PAL*) when it starts. Can I turn that off?** Only in part. It shows when the NTSC/PAL Selector is not on the usual system of the camera's region. After a battery change it comes before the loader's changes are in place, so it still shows. At a normal switch-on later, Sony's own code leaves it out by itself, as far as we can read. The feature *Skip the NTSC/PAL start message* keeps it from coming a second time. It has not run on a camera. If yours shows the message at every switch-on, please tell us.

**Can I see the level and the histogram at the same time?** On twelve cameras, with *Level on the histogram screen* on the card: the A1, A1 II, A6700, A7 IV, A7C II, A7CR, A7R V, A7S III, A9 III, FX2, ZV-E1 and ZV-E10 II. Press DISP until the histogram shows; the camera's level is then on that screen too. If the histogram screen never comes, switch it on in the camera's menu, under DISP (Screen Disp) Set. It has not run on a camera yet, so first look whether the level moves there as it does on its own screen. If it stands still, do not trust it there, and please tell us.

**The app refused my FX6 as an ILME-FX6V.** Version 0.3.0 did. The FX6's firmware serves three product names (ILME-FX6, ILME-FX6V, ILME-FX6T) and a camera gives the one it was sold as; from 0.3.1 the app takes each of them for the FX6.

**Does the app update itself?** No. New versions are on the releases page.

**Where do I report something?** In the app: *It works: report it* and *Something's wrong* open a filled-in form in the Patch Kit's own [issues](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues). That is the place for every camera. The cameras' USB kits are separate projects, and what is fixed in the Patch Kit is not carried over to them for now.

**Does my report count?** A report of a try in RAM counts for the loader on your camera. A feature on your camera gets its own result from a report of the feature itself, from an installed loader's card or from the camera's USB kit. The README's [Reporting](../README.md#reporting) says how reports are read.

**My camera restarted by itself. Can I find out why?** Often, yes: the app can read it from the camera. Do it before you switch the camera off, and leave the battery in until you have: both can clear the log it reads. Connect the camera in Mass Storage mode and press *Read the log*, under *Why did the camera restart?*. In Arcane Lantern Setup that is at the end of the page. In the full Patch Kit it is at the end of *Set up the loader*, and on *SD loader* too, both under More tools. The app says whether the camera restarted by itself, how often, and in which part of its program. It changes nothing on the camera. The log stays on your computer, and only if you save it; a report you make afterwards carries the few facts, not the log. It is there for all 16 bodies with a start-up loader and has passed an emulator with each body's own code. No camera has run it from the app yet; the USB kits read the same log, and that has run on ten of the sixteen.

**Something is wrong with the camera after a try.** If it restarted by itself and is on again, read why first (the question above). Then take the battery out for 10 seconds. A try lives in the camera's memory only. (One exception, in versions up to 0.3.1 and only if you chose 5.7K or 6.9K: see the question about S&Q at 240 fps above.)
