# FX3 Patch Kit (a modified version)

## ⚠️ This fork is discontinued

**This fork is no longer developed or maintained.** There will be no new versions, fixes or support here.

All new changes are in our new project: **[OpenScalar-Tweak](https://github.com/Stormbreaker-248/OpenScalar-Tweak)**

- **[Download the latest version](https://github.com/Stormbreaker-248/OpenScalar-Tweak/releases/latest)** for Windows, macOS and Linux
- **[Report a problem](https://github.com/Stormbreaker-248/OpenScalar-Tweak/issues)**

This is only about this fork. [Arcane Lantern's original project](https://github.com/ArcaneLantern/arcane-lantern-patch-kit) is separate and not affected.
Everything below describes the last version of this fork and stays here for reference.

---

**This is a modified version of the Arcane Lantern Patch Kit, based on Arcane Lantern's work (https://github.com/ArcaneLantern).
It is not made, approved or supported by Arcane Lantern.** It stays GPL-3.0-only with the additional terms in [NOTICE](NOTICE); every
file keeps its copyright header. The original project: https://github.com/ArcaneLantern/arcane-lantern-patch-kit

**Version 0.3.2-8**, a test build for the Sony FX3 (ILME-FX3) on firmware 7.02. The number reads: Arcane Lantern's version 0.3.2, our eighth
set of changes on it. It holds their 0.3.2 as of commit 709800d (27 December 2026), before its release, and everything our 0.3.2-6 had, with the
battery display now chosen on the camera.

## What is different from Arcane Lantern's version

| | Arcane Lantern 0.3.2 | This version | Where it stands |
|---|---|---|---|
| **Third-party battery warning on the FX3** | stays, on purpose | can be skipped | see the next two rows |
| **Two battery patches over USB** (*RAM patches* screen) | not there | OEM Style and Custom Style: no warning, and the percentage in stills, movie, playback and menus | Ran on an FX3 with 0.3.1-10, put back too. Custom Style could make menu texts small; corrected here, not run on a camera since |
| **Tweaks page in the FX3's menu** | `third-party-battery-pct`: percentage on every screen, the warning stays; Open Gate in Movie Settings | `tweaks-menu`: a page in the Shooting tab. *Sensor* holds the Open Gate item; *Battery Management* has *Third Battery Patch* with Off, OEM Style and CUSTOM Style | **Works on an FX3** (PAL), in RAM and from a card at every start: both pages, all three choices, Open Gate from *Sensor* ([below](#the-tweaks-page)) |
| **Open Gate menu on the FX3** | after a choice in movie: playback button, then half-press | the camera goes out of movie and back by itself, through Sony's own option NEUTRAL (`ogmenu_fx3_v8n`, `ogmenu_pal_fx3_v8n`). The way over playback still works | **Works on an FX3** (PAL, 25p), in RAM and from a card at every start, with v6n and v8n; v8n answers the menu faster, drops the hint *go to playback* and adds a log ([below](#open-gate-on-the-fx3)) |
| **`tools/fx3diag/`** | not there | a read-only diagnosis library for testers | Ran on an FX3 |
| **`tools/uxcpics/`** | not there | lists the pictures in a camera's own `image_*.uxc` files | Runs on the computer, reads only |
| **Set up the loader** screen | | names the steps on the camera for the install, and asks for the card's folder every time | Used on an FX3 |
| **Name, reports, catalogue** | signed releases with installers | named *FX3 Patch Kit Test*, reports go to this repository, the catalogue is built locally and not signed with their key | |

Everything else is theirs, unchanged, for the other cameras too. **Left out here:** only their `third-party-battery-pct`, and only on the
FX3. It writes the same places in the camera as our Tweaks page, so one catalogue cannot hold both. The FX30, the FX3A and the other
bodies keep it. If you want Sony's warning to stay on an FX3, use Arcane Lantern's version.

## The Tweaks page

**A menu page of our own inside Sony's menu.** It stands in the Shooting tab, just before Drive Mode, in a group Sony keeps hidden on the FX3.
Nothing of Sony's menu is taken away.

| Tweaks › | Item | Choices |
|---|---|---|
| Sensor | Open Gate Settings | Off, 4K 3:2, 4.2K 3:2 |
| Battery Management | Third Battery Patch | Off, OEM Style, CUSTOM Style |

To have both, tick *Open Gate menu* and *Tweaks page* for the card. What one FX3 (7.02, PAL, third-party battery) showed on 27 December 2026
with version 0.3.2-8:

| What | Result |
|---|---|
| Open both pages, change every choice, in a try in RAM | no restart, no error in the camera's own memory of it |
| Open Gate from *Sensor*: 4K 3:2, 4.2K 3:2, Off | one clip each (540, 528 and 528 pictures at 25p), every picture decodes |
| The menu's speed | clearly faster than before |
| The card for every start, after a battery change, no computer | the page is there, CUSTOM Style comes up by itself, no battery warning |
| *Off*, then the power switch off and on | Sony's warning comes, and after OK Sony's own display |

A battery change brings the choice back to CUSTOM Style. How it is built: [catalogue/features/tweaks-menu](catalogue/features/tweaks-menu/README.md).

## The battery patches

The two patches go straight over USB, with no card and no loader. Open *RAM patches*, choose one by its look, and use *Check only*, *Apply to
camera* or *Put back*. Every place is checked before it is written. *Put back* removes either one completely, and so does a cold boot
(the battery out for 10 seconds; the power switch alone is only sleep).

- **Battery Warning Patch - OEM Style**: Sony's own icon with the number beside it.
- **Battery Warning Patch - Custom Style**: a smaller number inside the battery, while charging too.

After *Put back*, movie shows an empty battery frame for a third-party battery: that is Sony's own display. The first design,
`battpct_fx3_v1`, is by Maximapple (fx3-open-gate-test pull request #34) and is used with their consent; the others are ours. How they are
built: [apps/desktop/src-tauri/ram/README.md](apps/desktop/src-tauri/ram/README.md).

## Open Gate on the FX3

**It works, and it stays: choose the size in the camera's movie menu, and the FX3 goes into 3:2 by itself.** No playback button, no
computer. With the start-up loader installed, the menu item is back about 35 seconds after every cold start.

How to use it: movie mode, XAVC S 4K at 25p (PAL), SteadyShot Off. Choose *4K 3:2* or *4.2K 3:2* under
*Tweaks › Sensor › Open Gate Settings* (without the Tweaks page: *Open Gate Settings* in Movie Settings), wait a
few seconds, record. *Off* brings 16:9 back the same way. After a start, choose the size again.

What one FX3 (7.02, PAL, 25p) showed on 27 December 2026, with no restart:

| What | Result |
|---|---|
| Two long takes, 4K 3:2 (3840 x 2560) and 4.2K 3:2 (4224 x 2816) | 20 minutes each, 30,144 and 30,120 pictures, none lost |
| The camera switches by itself: 4K 3:2, 4.2K 3:2, Off | one clip in each, every picture decodes, none lost |
| The card for every start, installed loader, third-party battery, no computer | Open Gate and the battery display both there after a cold start, no battery warning |

How we got there: earlier versions restarted the camera on the way into movie. Arcane Lantern's 0.3.2 brought a safer way in, over playback.
It did not switch yet, because the menu read the camera's mode at the wrong place. We found that place on this FX3, and Arcane Lantern took the
correction over for all 13 cameras. Then we replaced the playback button with Sony's own option NEUTRAL. Maximapple and Athiril read Sony's
program with us on the way.

Still open: NTSC, 24p and 30p. The long takes above were made with `v5` and `v6n`; the version here, `v8n`, also remembers its last answer for
30 seconds, so the menu draws faster. Do not play 3:2 clips in the FX3, which can freeze it. The full account is in [docs/STATUS.md](docs/STATUS.md).

## Using it

There are no installers here; build it from source as described under [Build and run](#build-and-run). It is made and tested on Windows with
one FX3. Everything in it is a test: read what a step says before you confirm it.

**Reports of this build** go to this repository's issues, not to Arcane Lantern's: the app's report button opens them here. A
RAM-only try's report sent to the original project earlier still counts for the install.

---

The original project's description follows. Where it calls all RAM patches over USB a preview, the two battery patches above are the exception,
and its download links lead to Arcane Lantern's own releases.

# Arcane Lantern Patch Kit

One app for every camera the Arcane Lantern kits support, on Windows, macOS and Linux.

**Simple first, depth on demand.** A first-time user stays on one screen: plug in, pick what you want, tick the checklist, Apply. Everything else is one click away.

- **Start**: the guided path. It asks which camera you have, shows the checklist in that camera's own menu words, and says whether each preset is proven on it or still being tested. After applying it tells you how to check it worked, and "Same as last time" makes the next power-on one click. "Something not working?" covers the common problems.
- **RAM patches**: temporary changes, gone at the next power-off (open gate, video system, recording formats, noise reduction, display and menu steps).
- **Card bundle**: build an `ALANTERN.BIN` for the start-up loader, sign it with your own key, or open someone else's bundle with their public key, check it the way the camera would, and remake it as your own.
- **Extensions**: add changes the kit doesn't ship (a look from a `.cube`, a display colour, a menu value), from anyone, and build them into your card. Anyone can make one or port one; see [docs/extensions](docs/extensions/README.md).
- **Keys**: create and back up your own signing keys, keep a list of trusted public keys.
- **Set up the loader**: the start-up loader in three steps: your camera, a try in the camera's RAM that a battery pull undoes, then the install. Install opens for a camera once its own try worked, you marked it working and you sent its report. The same screen is the whole of **Arcane Lantern Setup**, a small edition of this app ([below](#the-setup-edition)). After the steps it can read, from the camera's own log, why the camera restarted.
- **SD loader**: the loader's tools for maintainers: status, the probe, and in developer mode a try, install and remove with a typed card key. It reads why the camera restarted, too.
- **Pico**: flash a Raspberry Pi Pico 2 as a stand-alone hardware patcher, with wiring and battery-power guides.
- **Support matrix, Updates, Sessions**: which feature works on which camera and firmware, catalogue updates from this repository, and a full log of every run.
- **Reports**: after a run, say whether it worked; or report a problem or an idea from Sessions, Support or the command palette ([Reporting](#reporting)).

Patches, camera data and menus come from the data catalogue in this repository ([catalogue/](catalogue/README.md)): the app ships it as one file, and a catalogue update will bring new patches without a new app.

> **Status (0.3.2).** What reaches a camera today is the **start-up loader**, on the *Set up the loader* screen and in the Setup edition: your card key, a card made from the catalogue, a try in the camera's RAM, its report, and the install. It runs installed on one Alpha 7 IV and, by testers' reports, on one FX30, one FX3 and one ZV-E1; its RAM-only try has also run on testers' A7C II, A7R V, A7S III, FX6 and A6700 cameras; on the other bodies it has passed the emulation only. Finding the camera and reading its model and firmware are real too. **Everything else is a preview on demo data**: applying RAM patches over USB, Card bundle, Keys, Pico, Updates. The camera's steps have run on Windows only; on macOS the app cannot take the camera's USB interface yet. [docs/STATUS.md](docs/STATUS.md) has the full account, and [docs/GUIDE.md](docs/GUIDE.md) walks through the loader's steps and the questions people ask first.

## Download

Installers for Windows, macOS and Linux are on the [releases page](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/releases), from 0.3.1 on (0.3.0 was tagged without any). There are two editions of the same program: **Arcane Lantern Setup**, only the page with the start-up loader's three steps, which is the one to start with, and **Arcane Lantern Patch Kit**, every screen. The installers are not code-signed yet, so Windows and macOS warn about an unknown publisher; each release lists its files' SHA-256. [docs/GUIDE.md](docs/GUIDE.md) says what you need and what each step does.

## Build and run

Prerequisites on every system: [Node.js](https://nodejs.org) 22 or newer, [Rust](https://rustup.rs) (stable), and the [Tauri 2 prerequisites](https://v2.tauri.app/start/prerequisites/) for your system:

| System | Also needs |
|---|---|
| Windows 10/11 | Visual Studio Build Tools (Desktop development with C++), WebView2 (preinstalled on Windows 11) |
| macOS 13.3+ | Xcode Command Line Tools (`xcode-select --install`) |
| Linux | `webkit2gtk-4.1`, `libayatana-appindicator3` (or `libappindicator3`), `librsvg2`, build tools; e.g. on Debian/Ubuntu: `sudo apt install libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev` |

```sh
cd apps/desktop
npm install
npm run tauri dev       # the app, with live reload
npm run dev             # the interface alone in a browser at http://localhost:1420: a preview, every run is a demo, nothing reaches a camera
npm run check           # the site map from the catalogue, type check, build-id and version check, extension tool self-test, lint, unit tests
npm run catalogue       # only the generated data: src/generated/sites.json and slots.json from the catalogue (Python 3.11+; not committed)
npm test                # the unit tests alone
npm run licences        # after changing a dependency: THIRD_PARTY_LICENSES.txt again (needs cargo; CI checks it)
npm run tauri build     # installers in apps/desktop/src-tauri/target/release/bundle
npm run setup:app       # the Setup edition, with live reload (npm run dev:setup: its interface alone in a browser)
npm run setup:bundle    # the Setup edition's installers
```

The window title always shows the version (`Arcane Lantern Patch Kit 0.3.2`, `Arcane Lantern Setup 0.3.2`). The version lives in five places (`src/build.ts`, `package.json`, `index.html`, `src-tauri/Cargo.toml`, `src-tauri/tauri.conf.json`); `npm run check` fails if they differ, or if the Setup edition's title does not end with it.

### The Setup edition

One codebase, two builds. **Arcane Lantern Setup** is one page: the start-up loader's three steps, and "Why did the camera restart?" after them. No demo screen, no sidebar. `vite --mode setup` reads `apps/desktop/.env.setup` (`VITE_EDITION=setup`, `src/lib/edition.ts`), and `src-tauri/tauri.setup.conf.json` changes the full app's Tauri settings for it: its name, its own identifier (so the two install side by side) and its window. Both editions keep the card key in the full app's data folder, so either one signs cards for the same installed loader.

## Layout

```
apps/desktop/                 Tauri 2 app (React, TypeScript, Vite, Tailwind CSS)
  src/pages/                  one file per screen
  src/components/ui/          base components (buttons, dialogs, tabs …)
  src/components/shell/       sidebar, top bar, command palette, banners
  src/components/feature/     run dialog, toggles, drop zones, check lists
  src/pico/                   Pico wiring diagram
  src/lib/bodies.ts           the list of cameras, made from the catalogue's camera.toml files
  src/stubs/                  demo data (being replaced by the catalogue, screen by screen)
  src/lib/api.ts              the boundary between interface and core
  src-tauri/                  Rust core
crates/engine/                the engine: the camera's USB service protocol and the kits' guard (see crates/engine/README.md)
crates/bundle/                the card file ALANTERN.BIN made, signed, read and checked, held to the loader's own tool (see crates/bundle/README.md)
catalogue/                    the kit's own features per camera and firmware (see catalogue/README.md)
loader/                       the start-up loader: source, build, bundle tool, tests and rules (see loader/README.md)
docs/                         the guide to the loader's steps (GUIDE.md), where the app stands (STATUS.md), developing, firmware files, releasing
docs/extensions/              the extension format, making and porting extensions
extensions/                   extensions and worked examples
schemas/                      JSON schemas for extension files
tools/alext/                  the extension tool (make, check, pack, sign, build)
.github/workflows/            check.yml: every push and pull request; desktop-build.yml: installers for Windows, macOS and Linux;
                              report-check.yml: a first look at a test or problem report that came in as an issue
```

## Extensions

```sh
node tools/alext/alext.mjs new my-look --id yourname.warm-look --kind look --target ILCE-7M4@6.02 --author "Your Name"
node tools/alext/alext.mjs check my-look
node tools/alext/alext.mjs build my-look --target ILCE-7M4@6.02 --slots data=<bytes>,code=<bytes>
```

Node.js 22 or newer, nothing to install. [docs/extensions](docs/extensions/README.md) explains the format, how to make an extension, how to port one, and how to ask an AI assistant to help.

## Develop with it

The Patch Kit is also a development kit: you're free to use it to make patches that don't exist yet, for your own camera, to share, or for the catalogue. Pick the tool for what you're making:

- **Extensions** (`tools/alext`): a look, a display colour, a menu value or a byte change, with no programming; or a feature the camera doesn't have, as a code extension.
- **Catalogue features** (`catalogue/`): a recipe that finds each place in every camera's own firmware, so the feature reaches every body it fits.
- **The engine** (`crates/engine`): the camera's USB service protocol with the kits' guard and a simulated camera, for your own tools; and `alpk-dev`, which runs a helper library of your own on a camera through that guard (a template is included).

[docs/DEVELOPING.md](docs/DEVELOPING.md) explains which to use, the rules every patch follows (read every place from the exact firmware, guard before writing, memory first, test on the computer before the camera), how to test, and how to share your work. [docs/FIRMWARE.md](docs/FIRMWARE.md) says how to get a body's firmware files and find a feature's places in another body; [docs/RELEASING.md](docs/RELEASING.md) how a release is made (the installers are not code-signed yet: each release lists their SHA-256). Issues and pull requests are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) says what a pull request needs so that it can be taken.

## Reporting

A test result is how a change goes from *Test* to *Works* on a camera, so reporting is made easy. Nothing is sent by the app.

**One place for every camera.** Reports about the app, the start-up loader and everything on a card belong in this repository's [issues](https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues), whichever camera they are about. What is fixed here is not carried over to the cameras' separate USB kits for now.

1. **Write it in the app.** After a run on a camera, the run window asks how it went. You can also report from a session on the Sessions screen, from the Support matrix, from the command palette, or from a screen that broke. Pick test result, problem or idea, and say what you saw.
2. **Read it.** The window shows the exact text: the app's version, the camera and firmware, what you chose, the steps, what the camera did with each item, and the end of the log. Serial numbers, MAC addresses, the user folder in paths and long hex runs are taken out first, and the window says what was taken out.
3. **Send it yourself.** **Open on GitHub** opens a filled-in issue form ([`.github/ISSUE_TEMPLATE`](.github/ISSUE_TEMPLATE)) in your own browser, where you sign in and submit. The app holds no GitHub login. When the log is too long for a link, the app copies the whole report to your clipboard to paste in. **Copy** and **Save as file** are there for Discord, a forum or email.

A test result carries one small block of facts (format `alreport/2`) that names the data, not only the app:

- the camera and firmware, and whether the camera itself gave them or you picked them;
- the route (USB kit, card or RAM), NTSC or PAL, where the mode dial stood, and the start-up loader that put it in place;
- for each item: its design (which version of the change), the camera file the app held, and what the camera did with it (applied, refused and why, failed, not run). That is the camera's own word, not yours.

So a report says which version of a change ran and under which conditions, and a card of nine modules gives nine answers, not one. What the app does not know it leaves empty; it never guesses.

**A run that never ended is not lost.** While a run on a camera is going, the app writes its events to a journal in its own data folder on your computer. If the camera froze, the cable came out or the app closed, the app finds that journal at its next start and offers to make a report of it. The journal stays on your computer.

The owner reads each report, and `python catalogue/tools/catalogue.py import-report` turns a reviewed one into draft run records in the catalogue, one per item, each with that item's own design. A report of the start-up loader's RAM-only try counts for the loader on that camera only: it shows the loader put the card in place and the camera stayed up, so it is kept as the loader's result for that body and makes no feature's record. Only reviewed run records reach the support matrix: no count of reports, and no report from a demo run, ever changes a status by itself. A test result that arrives as an issue gets a first automatic look ([`report-check.yml`](.github/workflows/report-check.yml)): labels for the camera, firmware, route and result, and one comment saying what was read, or what is missing while you still have the camera at hand. A problem report gets a look too: whether it came from a demo run, from a loader the app no longer offers, or from a RAM-only try whose modules the camera put in place (then it asks what else went wrong). It decides nothing.

## Android

Later, as its own app (Flutter or Tauri 2, to be decided). On Android the catalogue is bundled with the app.

## Support the project

The Patch Kit is free and stays free. If it helps you, you can support Arcane Lantern's work on
[Ko-fi](https://ko-fi.com/arcanelantern).

## Licence and credit

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern

Licensed under the GNU General Public License, version 3 only (GPL-3.0-only), with additional terms under section 7. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

It builds on the work of others, each keeping its own copyright and licence:

- **[Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) by ma1co** (MIT): the engine speaks the camera's USB service protocol and computes its login as Sony-PMCA-RE does, and the installers pack that project's `pmca/usb/constants.py` and licence unchanged ([why](apps/desktop/src-tauri/third_party/sony-pmca-re/README.md)).
- **[libwdi](https://github.com/pbatard/libwdi) by Pete Batard** (LGPL-3.0): the Windows driver install follows it.
- **TweetNaCl** (public domain): the start-up loader's signature check follows its curve arithmetic.
- **[shadcn/ui](https://ui.shadcn.com)** (MIT): some interface components follow its patterns.
- The contributors named in [NOTICE](NOTICE), and every Rust crate and npm package listed with its licence text in [THIRD_PARTY_LICENSES.txt](apps/desktop/src-tauri/THIRD_PARTY_LICENSES.txt), which the installers carry.

You're free to run it, study it, change it and share it, changed or not, including new patches, ports and tools built on it ([docs/DEVELOPING.md](docs/DEVELOPING.md)).

If you use this work, or anything taken from it (code, designs, patch data, formats, findings):

- keep the copyright line and the link above, and the LICENSE and NOTICE files;
- credit **Arcane Lantern** with a link to https://github.com/ArcaneLantern, in your source and where your program shows its legal notices;
- mark your changes, and don't present this work, or a work based on it, as your own original work or claim copyright in it;
- keep the licence: a work based on this one stays GPL-3.0-only with the NOTICE terms, so it can't be relicensed (MIT, Apache or closed source);
- don't use the name Arcane Lantern, or our contributors' names, to promote your work or in its name: "based on Arcane Lantern's work" with the link is the credit to give.

This program comes with ABSOLUTELY NO WARRANTY. Patching a camera is at your own risk.
