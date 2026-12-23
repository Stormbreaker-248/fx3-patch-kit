Arcane Lantern Patch Kit 0.3.1, the first release with installers, in two editions:

- **Arcane Lantern Setup**: only the start-up loader's three steps (your camera, a try in the camera's RAM, then install), with Status, Remove and Report always on screen. Start with this one.
- **Arcane Lantern Patch Kit**: the full app, with every screen.

Both are built for Windows, macOS and Linux. **The camera's steps have run on Windows only.** On macOS the app cannot take the camera's USB interface yet (macOS's own disk driver holds it): it stops there and says so. Linux has not been tried on a camera. Nothing is sent by the app: reports are made on your computer, and you send them yourself as a GitHub issue.

New to it? [The guide](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.1/docs/GUIDE.md) walks through the three steps and the questions people ask first.

## What it does

- Finds your Sony camera over USB and reads its model and firmware. On Windows it sets up the camera's driver when one is needed.
- Puts the **start-up loader** (ArcaneLantern Boot 1.9) on a camera. You make your own card key, the app writes a card signed with it, and you try the loader in the camera's RAM first: nothing is written to the camera's storage, and a battery pull undoes it. **Install** opens for your camera only after your own try worked, you marked it working, and you gave the link of the report you sent. Remove takes it off again.
- Carries the catalogue of features, signed with Arcane Lantern's release key: 9 features over 16 bodies, each read and checked against that body's own firmware files.

## Since 0.3.0

0.3.0 was tagged on 18 December with no installers (its build stopped on our side), so the first testers built it from source. Their reports shaped this version:

- **A try that worked now says so plainly**: "everything on the card for this camera was put in place", not "applied 9 of 10 module(s)". A card carries some things twice, once for NTSC and once for PAL, and the camera takes its own. The other one is shown as left out, which it should be.
- **The app counts down the camera's 60-second check** before "Read the try's report". Read earlier, the report is not whole and the app could only say so.
- **"What to do now"** after a worked try: how to use each thing it put in place. For the Open Gate menu: choose the size in stills (photo) mode, then switch to movie; chosen while already in movie mode, switch to stills and back before recording.
- **The Start screen leads to the start-up loader**, the part that reaches a camera, and says how far it has run on your body. It no longer tells the owner of a body with a loader that the camera "is not in the app yet".
- **The browser preview says what it is.** `npm run dev` opens the interface in a browser with no USB: every run in it is a demo, and the top of the window now says so.
- **A problem report starts with an empty box.** What the app read of the run has its own line; what went wrong is yours to write.
- **macOS says why it stops** instead of "could not open interface for exclusive access".
- **Problem reports get a first automatic look** on GitHub too: a demo run, a loader no longer offered, or a try that in fact worked.
- **A6700: a second build of the Open Gate menu item.** With the first one, Movie Settings was slow to scroll on a tester's A6700 (issue 4): each time the page was drawn, the item read the camera's state again. The new build keeps its answer for a second. It passes the emulations and has not run on a camera yet.
- **FX6: the app takes a camera that names itself ILME-FX6V.** 0.3.0 refused it before the first step (issue 18). The FX6's firmware serves three product names (ILME-FX6, ILME-FX6V, ILME-FX6T), and the catalogue now lists the names a firmware's own files give a body.
- **A report of an installed loader's start can be read.** A status read gives back the installed loader's own report of its last start; a report made from it now says it came from the card and lists each module, so a feature can get its result from it. Until now such a report could not be recorded (issue 21 was written down by hand).
- **A7R V: the De-Squeeze menu is in the catalogue**, from the A7R V kit's design by lynchseattle, which worked on an A7R V through the USB kit. From the start-up loader's card it has only been emulated.
- New pages: the [guide](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.1/docs/GUIDE.md), and [CONTRIBUTING.md](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.1/CONTRIBUTING.md) for pull requests.

## The start-up loader 1.9

- **Install can open on every body that has the start-up loader**, not only the A7 IV. The loader needs two facts that only the camera can give: the process id of the camera's own application and the card driver's device nodes. Your RAM-only try reads the process id on the camera, and the install writes both facts there. The installed loader reads them at each start. If they are missing or damaged it removes itself, and if they name a process that is not the camera's application it does nothing at that start.
- **If a camera does not answer at the start of a USB session**, the app resets the USB link once before asking you to unplug and replug the camera: the mass-storage reset, then a port reset where the driver can make one (on Windows, with the libusb-win32 driver). Nothing later in a session is ever tried again.
- **A report of a RAM-only try counts for the loader on that camera.** It shows the loader put the card's items in place and the camera stayed up. It does not say what each item does on screen: a feature's status moves only through a report about that feature.
- **Coming from a 0.2.0 test build** with loader 1.8 installed: Remove, then do a new RAM-only try with this version, then Install. A try made with 0.2.0 does not carry the process id, so it does not open Install.

## What has run on a camera

- **The start-up loader 1.9 runs installed on three bodies.** A tester's **FX3 (7.02)** has it installed and saw it start by itself at several power-on starts (issue 22). A tester's **FX30 (6.01)** was the first reported body other than the A7 IV: by their report of 22 December (issue 21), the loader was installed after their own RAM-only try, started by itself after a battery pull with the card in slot 1, put the Open Gate menu in place and stayed up; a 3840x2560 clip at 23.98p was recorded. A start with no card, Remove and long clips were not tried there. The other is an **A7 IV (firmware 6.02)**, from the app: it removed 1.8 and ran a RAM-only try and its report, then installed 1.9. At the next start, the installed loader put the card in place: 10 of its 11 items applied, and the PAL Open Gate menu was left out on this NTSC camera.
- **Its RAM-only try has run on seven testers' cameras**, by their own reports of 18 to 22 December (issues 6, 9, 10, 11, 14, 16, 17, 19 and 20): an **FX3** on 7.02, three **FX30**s on 6.01, two more **A7 IV**s, one of them on PAL, and an **A7R V** on 4.00, on PAL. Two more logs show it on an A6700 and a ZV-E1; they came in as problem reports, so they are not kept as results. **No install has been reported on any body but the A7 IV, that FX30 and that FX3.**
- **Two more reports came in after the list above was made** (22 December, issues 26 and 18), and are not in this version's records yet. On a tester's **A7C II** (2.01) the RAM-only try put Big 6, the De-Squeeze menu and the Open Gate menu in place, and 4K 3:2 recorded; 5.7K 3:2 did not record in the one try made. The tester then installed the loader and recorded 4K 3:2 again; the installed loader's own report has not been read yet. On a tester's **FX6V** (6.02) the try ran to its end twice, and the loader left the menu module out (Known in this version, below).
- **On the other 12 bodies** (A7S III, A7C II, A7CR, A1, A1 II, A9 III, A6700, FX3A, FX2, FX6, ZV-E1, ZV-E10 II), loader 1.9 has passed the whole emulation on that body's own firmware files, the RAM-only try and the installed loader both, and has no recorded result from a camera. Your try and your report are how a body moves on.
- **On the A7 IV, all nine features work from the card** with loader 1.9: Big 6 Home Screen on a movie custom key, the De-Squeeze menu, HEVC at 25p, the Log and gamut rows (Log R, Log A4, Wide Gamut R, Wide Gamut A4), spatial noise reduction off, the raw buffer for open gate, the Open Gate menu (NTSC), rear screen 3:2 and the preview cycle.
- **Big 6 Home Screen on a movie custom key** also works on the A7S III, A7C II, A7CR and A7R V, through their USB kits.
- **On the other bodies, everything else is `test` or `emulated`** from the start-up loader's card:
  - the Open Gate menu (11 more bodies; on the **FX30** it works from the card, by the report above; on the **FX3** it fails, below);
  - the Log and gamut rows (10 more);
  - the preview cycle (5 more);
  - the De-Squeeze menu (5 more);
  - HEVC at 25p (2 more).

  Some already have a result through their body's USB kit, which is not a result from the card:
  - the De-Squeeze menu works on the A7C II, the ZV-E1 and the A7R V;
  - HEVC at 25p works on the FX2;
  - the preview cycle failed on the A7C II.

  The Support screen shows each body's status and what it rests on.

## Known in this version

- **A7 IV, A7C II, FX2: if you chose 5.7K or 6.9K, set the Open Gate item to Off before you switch the camera off.** That state sets one value which the camera saves at switch-off, so taking the battery out does not clear it. With the value left on, S&Q in HD at 240 fps can restart the camera: it did on a tester's FX30, whose USB kit's 5.7K sets the same value (fx30-open-gate-test issue 31; jeromykovatana found the cause). If it is already saved: on the A7C II and FX2, run the USB kit's 5.7K put-back, then switch the camera off with the power switch. The next version's item no longer sets the value, and clears one it finds, on all three.
- **A6700: Movie Settings was slow with the Open Gate item on the card** (issue 4). This version carries a second build of the item for the A6700, meant to cure it. Nobody has tried it on a camera yet: if you have an A6700, a report of whether the page still drags is what settles it.
- **FX3: leave the Open Gate item Off.** On a tester's FX3 on PAL (XAVC S 4K, 25p), 4K 3:2 chosen in a still mode was taken, and entering Movie then restarted the camera, twice of two (issue 22). The FX3's USB kit has seen the same on entering Movie from a still mode. The cause is not found. The restart puts the camera back to stock and the loader stays installed; two restarts in a row inside a minute make it remove itself. The FX3A has the same design and has not been tried.
- **SteadyShot: Off or Standard, not Active, on the FX3, FX3A, FX30 and A7S III with Open Gate.** Active asks for a larger picture than the open-gate state gives; the FX30's kit has always said Off or Standard. The menu's own words did not carry that rule until now. It is not what restarted the FX3: that camera was on Standard.
- **Open gate from the menu can show hot or dead pixels.** The camera's own pixel correction is set up for the 16:9 picture. Several USB kits have an optional step for it (`ddxbase`); the Open Gate menu on the card does not carry it yet. It is being brought in, body by body.
- **Open Gate chosen in movie mode does not take until movie mode is entered again.** Choose the size in stills mode. A clip recorded in between may not open.
- **Do not change File Format or the frame rate while an Open Gate size is chosen.** Set the item to Off first, change, then choose the size again. A format change makes the camera load its own sensor tables again, while the recording side keeps the 3:2 size until the item is looked at again (it then reads Off). A recording made in between may leave no file. On a tester's A7R V set to 25p, clips recorded after format changes were not on the card, and the camera could not finish switching off until the battery was taken out (issue 16). That the format changes were the cause is our reading of the design, not shown on a camera. On an A7R V set to 25p the item is made for XAVC S 4K only.
- **FX6: the Open Gate item is not offered.** On the FX6 the module's condition reads the wrong setting (the flicker-reduction frequency in place of Rec Format's Frequency), so the loader leaves the module out whatever the frequency is (issue 18, two runs on an FX6V; the word was identified by Maximapple). A module that is left out changes nothing on the camera. The corrected module is built and emulated for the next version.
- **Nothing on the card changes how the camera plays 3:2 clips.** Check them on a computer.

## Before you start

- **Uninstall the start-up loader before a firmware update, a settings reset or a service command.**
- The A7 III and the A7C have no start-up loader in this release. Their USB kits stay as they are.
- Applying RAM patches from the full app, and the Card bundle and Keys screens, are still preview screens: they say so, and they change nothing on a camera.
- This is free software under GPL-3.0-only, **with no warranty**. You use it on your own camera at your own risk.

## The installers are not code-signed

Windows SmartScreen says the publisher is unknown. macOS asks you to allow the app in System Settings, Privacy & Security. Check each download against the `SHA256SUMS` file of its system on this release:

- Windows: `Get-FileHash <file> -Algorithm SHA256`
- macOS: `shasum -a 256 <file>`
- Linux: `sha256sum <file>`

## Support the project

The Patch Kit is free and stays free. If it helps you, you can support Arcane Lantern's work on [Ko-fi](https://ko-fi.com/arcanelantern).

## Credit

- **Sony-PMCA-RE** by ma1co (MIT): the camera's USB service protocol and login.
- **zayday2255**: first showed on an FX2 that a library named in `/etc/ld.so.preload` starts with the camera and survives a battery pull, with the SD card as the switch. The start-up loader builds on that research.
- **Maximapple**: the ZV-E1's De-Squeeze menu, and the idea behind the A6700's second menu build.
- **lynchseattle**: the A7R V's De-Squeeze menu.
- **yanispap**: the FX2's HEVC at 25p.
- **libwdi** by Pete Batard (the Windows driver install follows it), and **TweetNaCl** (the loader's signature check follows it).
- Everyone who built 0.3.0 from source and sent a report in its first days.

Every contributor and every licence is in [NOTICE](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.1/NOTICE) and `THIRD_PARTY_LICENSES.txt`, which is installed with the app.
