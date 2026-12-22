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
- New pages: the [guide](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.1/docs/GUIDE.md), and [CONTRIBUTING.md](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.1/CONTRIBUTING.md) for pull requests.

## The start-up loader 1.9

- **Install can open on every body that has the start-up loader**, not only the A7 IV. The loader needs two facts that only the camera can give: the process id of the camera's own application and the card driver's device nodes. Your RAM-only try reads the process id on the camera, and the install writes both facts there. The installed loader reads them at each start. If they are missing or damaged it removes itself, and if they name a process that is not the camera's application it does nothing at that start.
- **If a camera does not answer at the start of a USB session**, the app resets the USB link once before asking you to unplug and replug the camera: the mass-storage reset, then a port reset where the driver can make one (on Windows, with the libusb-win32 driver). Nothing later in a session is ever tried again.
- **A report of a RAM-only try counts for the loader on that camera.** It shows the loader put the card's items in place and the camera stayed up. It does not say what each item does on screen: a feature's status moves only through a report about that feature.
- **Coming from a 0.2.0 test build** with loader 1.8 installed: Remove, then do a new RAM-only try with this version, then Install. A try made with 0.2.0 does not carry the process id, so it does not open Install.

## What has run on a camera

- **The start-up loader 1.9 runs installed on one camera, an A7 IV (firmware 6.02)**, from the app: it removed 1.8 and ran a RAM-only try and its report, then installed 1.9. At the next start, the installed loader put the card in place: 10 of its 11 items applied, and the PAL Open Gate menu was left out on this NTSC camera.
- **Its RAM-only try has run on five testers' cameras**, by their own reports of 18 to 21 December (issues 6, 9, 10, 11 and 14): an **FX3** on 7.02, two **FX30**s on 6.01 and two more **A7 IV**s, one of them on PAL. Two more logs show it on an A6700 and a ZV-E1; they came in as problem reports, so they are not kept as results. **No install has been reported on any body but the A7 IV.**
- **On the other 13 bodies** (A7S III, A7C II, A7CR, A7R V, A1, A1 II, A9 III, A6700, FX3A, FX2, FX6, ZV-E1, ZV-E10 II), loader 1.9 has passed the whole emulation on that body's own firmware files, the RAM-only try and the installed loader both, and has no recorded result from a camera. Your try and your report are how a body moves on.
- **On the A7 IV, all nine features work from the card** with loader 1.9: Big 6 Home Screen on a movie custom key, the De-Squeeze menu, HEVC at 25p, the Log and gamut rows (Log R, Log A4, Wide Gamut R, Wide Gamut A4), spatial noise reduction off, the raw buffer for open gate, the Open Gate menu (NTSC), rear screen 3:2 and the preview cycle.
- **Big 6 Home Screen on a movie custom key** also works on the A7S III, A7C II, A7CR and A7R V, through their USB kits.
- **On the other bodies, everything else is `test` or `emulated`** from the start-up loader's card:
  - the Open Gate menu (12 more bodies);
  - the Log and gamut rows (10 more);
  - the preview cycle (5 more);
  - the De-Squeeze menu (4 more);
  - HEVC at 25p (2 more).

  Some already have a result through their body's USB kit, which is not a result from the card:
  - the De-Squeeze menu works on the A7C II and the ZV-E1;
  - HEVC at 25p works on the FX2;
  - the preview cycle failed on the A7C II.

  The Support screen shows each body's status and what it rests on.

## Known in this version

- **A6700: Movie Settings is slow with the Open Gate item on the card** (issue 4). The other menus are not. A build of the item for the A6700 is being worked on.
- **Open Gate chosen in movie mode does not take until movie mode is entered again.** Choose the size in stills mode. A clip recorded in between may not open.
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
- **Maximapple**: the ZV-E1's De-Squeeze menu.
- **yanispap**: the FX2's HEVC at 25p.
- **libwdi** by Pete Batard (the Windows driver install follows it), and **TweetNaCl** (the loader's signature check follows it).
- Everyone who built 0.3.0 from source and sent a report in its first days.

Every contributor and every licence is in [NOTICE](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/blob/desktop-v0.3.1/NOTICE) and `THIRD_PARTY_LICENSES.txt`, which is installed with the app.
