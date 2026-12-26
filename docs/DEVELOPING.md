# Developing with the Patch Kit

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

The Patch Kit is meant to be built on. Its formats, tools and engine are open, documented and tested, so you can make patches that don't exist yet: for your own camera, to share with others, or to add to the catalogue for every body.

## You're free to build on it

The licence is the GNU GPL, version 3 only. It gives you the right to:
- run the program for any purpose;
- study how it works;
- change it;
- share it, changed or not.

That covers new patches, new features, ports to other cameras, your own tools around it, and forks.

The terms in [NOTICE](../NOTICE) ask four things in return:
- keep the credit to Arcane Lantern and its link;
- mark what you changed;
- keep the licence;
- don't present the work as your own original work, and don't use the Arcane Lantern name to promote yours.

"Based on Arcane Lantern's work, https://github.com/ArcaneLantern" is the credit to give, and it's always allowed.

Contributions are welcome. Open an issue to talk about an idea, or a pull request with your change. Every listing in the catalogue is reviewed, and your name stays on your work.

## Pick the tool for what you're making

| You want to | Use | Start here |
|---|---|---|
| Change something for your camera and firmware, or share a change as a file: a look from a `.cube`, a display colour, a menu value, a byte change | an **extension** (`tools/alext`), no programming needed | [extensions/AUTHORING.md](extensions/AUTHORING.md) |
| Add a feature the camera doesn't have at all | a **code extension**: your own aarch64 code, placed and hooked by the card's records | [AUTHORING.md, "A feature the camera doesn't have"](extensions/AUTHORING.md#a-feature-the-camera-doesnt-have-code) |
| Move an extension to another camera or firmware, or bring in work from another tool | `alext fork` and the porting guide | [extensions/PORTING.md](extensions/PORTING.md) |
| Make a feature the Patch Kit itself offers, on every body it fits | a **catalogue feature**: a recipe that finds each place in the camera's own files and refuses anything it can't confirm | [catalogue/README.md, "Adding things"](../catalogue/README.md#adding-things) |
| Get a body's firmware files, or find a feature's places in another body or firmware | Sony's update, extracted; the catalogue's checks; a disassembler | [FIRMWARE.md](FIRMWARE.md) |
| Run code of your own on the camera: a helper library that reads, or writes memory with guards | **`alpk-dev`**: your library, pinned by its SHA-256, run once through the kits' guard; a template to start from | [crates/engine/README.md, "Run your own helper library"](../crates/engine/README.md#run-your-own-helper-library-alpk-dev) |
| Build tools that talk to the camera: a runner, a test bench, another front end | the **engine** (Rust): the service protocol, the kits' guard, the kits' step, a simulated camera and the USB layer | [crates/engine/README.md](../crates/engine/README.md) |
| Make, sign or check a card file from your own program | **`alpk-bundle`** (Rust): the format ALB1, held byte for byte to the loader's own tool | [crates/bundle/README.md](../crates/bundle/README.md) |
| Change the app itself | the desktop app (Tauri 2, React, TypeScript) | [README.md, "Build and run"](../README.md#build-and-run) |

[FORMAT.md](extensions/FORMAT.md) is the reference for the card's records and the extension format. Two worked examples for made-up cameras are in [extensions/examples](../extensions/examples).

## The rules every patch follows

These keep cameras safe. The tools enforce most of them; the rest are up to you.

1. **Read every place and every stock byte from the exact firmware your camera runs.** Never guess one, and never copy one from another version or body. A recipe refuses inputs it can't confirm in the camera's own files.
2. **Guard before you write.** Every write states the stock bytes it replaces, and checks the bytes around it. A camera in another state, or on other firmware, is left alone: nothing is written.
3. **Memory first.** A change written to memory is gone after a cold boot (battery out for 10 seconds). Never write the camera's flash or its saved settings from a patch.
4. **Try it on the computer first, then on the camera.**
   - On the computer, as far as it goes: `alext check`, the catalogue's `check` and tests, the engine's simulated camera, and an emulator where one exists for your body.
   - On the camera: in RAM first, then from the card.
   - Cold boot before every try.
5. **Anything that runs at power-on follows the start-up loader's rules.** It can remove itself without a computer, and it's never installed before it has passed its emulation and a RAM-only run. The rules are in [loader/RULES.md](../loader/RULES.md).
6. **Say plainly how far it has got.** "Built" isn't "tested", and "emulated" isn't "run on a camera". Status in the catalogue comes from run records, each naming the camera, the firmware and the route it was seen on.

## Testing what you made

| What | Command | Needs |
|---|---|---|
| An extension | `node tools/alext/alext.mjs check <folder>`; `alext selftest` for the tool itself | Node.js 22 |
| The catalogue | `python catalogue/tools/catalogue.py check`; `python -m unittest discover -s catalogue/tests`; with `--firmware-root DIR` every feature file is made again from the camera's own files | Python 3.11 |
| A tester's result | `python catalogue/tools/catalogue.py import-report ISSUE.md --ref URL` turns a test report the app made (as a GitHub issue shows it) into draft run records, or a RAM-only try's report into the loader's result for that body; read each before committing it ([Reporting](../README.md#reporting)) | Python 3.11 |
| The card file in Rust | `cargo test` in `crates/bundle` (every source built to the loader tool's bytes, and its check's answer for 1,235 sound and damaged files) | Rust |
| The engine | `cargo test` in `crates/engine` (the protocol against the kits' own vectors, and whole sessions on the simulated camera); `cargo run --example probe` lists connected Sony devices without sending anything; `alpk-dev check` runs your helper library on the simulated camera | Rust |
| The start-up loader with a body's catalogue card | `python -B loader/tests/test_records.py MODEL/FW --firmware DIR`: the loader's own interpreter applies the card on that body's files, every changed byte held to the records; `python -B loader/emu/emu.py MODEL/FW --firmware DIR` runs the whole loader ([loader/emu/](../loader/emu/README.md)) | Python 3.11, zig, the extracted update ([FIRMWARE.md](FIRMWARE.md)); the whole emulation also WSL |
| The app's camera library | `python -B apps/desktop/camera/test_keptlog.py`: the built library in an emulator; with `--firmware-root DIR` on each body's own code | Python 3.11, zig (`loader/requirements-build.txt`), unicorn |
| The app | `npm run check` in `apps/desktop` (it makes the catalogue file first); `cargo test` in `apps/desktop/src-tauri` (the start-up loader's jobs on the simulated camera, and the catalogue file's signature check) | Node.js 22, Python 3.11, Rust |

The app's **Developer mode** (Settings) is for your own unsigned extensions and code extensions on your own machine, and says plainly that the app can't vouch for them. The Extensions screen it unlocks is still a demo screen. On the SD loader screen (the maintainers' screen) it also lets the start-up loader's RAM try, install and remove run on your camera with a card key you type in; that key is not held to the install rule, which the Set up the loader screen keeps for everyone else.

## Where things stand

- **Real and tested on the computer:**
  - the extension format and its tool;
  - the catalogue and its recipes (sixteen features over sixteen bodies, among them Big 6, the De-Squeeze and Open Gate menus, the log and gamut rows and HEVC at 25p), and the app's list of cameras made from it (all 18 bodies; firmware facts read for 16);
  - the engine's protocol, guard, step, several steps in one session, the simulated camera, and `alpk-dev check`;
  - the card file in Rust (`crates/bundle`), equal to the loader's tool on every test case;
  - the catalogue file the app ships (`alcatalogue/1`, made by `catalogue.py compile`, signed and checked by `alext catalogue-sign` / `catalogue-verify`); the Support screen's Catalogue tab and the SD loader screen read it;
  - the app's commands for the start-up loader (status, probe, RAM try, install, remove, reading a try's report back), on the simulated camera;
  - the app's card writer (`apps/desktop/src-tauri/src/card.rs`): the person's card key, and every card held to `catalogue.py card` on its generated cases (`catalogue.py card-vectors`);
  - the install rule (`apps/desktop/src-tauri/src/trial.rs`, `src/lib/setup.ts`): a try's final report judged, a try that worked kept on the computer, an install refused without it and the report's link; the Setup screen in the browser preview;
  - the whole-loader emulation on each body's own files (`loader/emu/`): loader 1.9's RAM-only and installed routes on all sixteen bodies (the A7 IV's, with the coprocessor writer, in the maintainers' working tree);
  - the loader's own interpreter applying a body's catalogue card on that body's files, with no other tree (`loader/tests/test_records.py`: all sixteen bodies);
  - the Windows driver install.
- **Run on a camera** (an A7 IV on firmware 6.02, Windows with Zadig's driver; `loader/DESIGN.md` 26.3 to 26.6 and 31.1):
  - the queries for the camera's model and firmware;
  - the engine's service sessions: `alpk-dev run` with the template and with the start-up loader's status library, and `alpk-dev plan` with the status library and the loader's probe in one session;
  - every one of the app's commands for the start-up loader: the status read, the probe, the RAM-only try (three libraries in one session; they write the camera's RAM disk only) and the fetch of its report, the install and the remove;
  - the Setup screen's steps together (16 December 2026): the card key, a try card and the card for every start written from the catalogue, the try judged worked, its report's link, and the install through the rule, whose loader applied the card at the next start.
- **Not yet:**
  - Applying RAM patches, the Card bundle and Keys screens are still demo screens, and some option lists are still typed in.
  - No release is tagged yet, so no catalogue file has shipped signed by the release key ([RELEASING.md](RELEASING.md)). The installers are not code-signed: each release lists their SHA-256.
  - Not run on a camera: the WinUSB route, macOS or Linux, the Pico patcher, any extension, the start-up loader's install on any body but the A7 IV and testers' FX30, FX3 and ZV-E1 (loader 1.9 brings it to the others, emulated only; its RAM-only try has also run on testers' A7 IV, A7C II, A7R V, A7S III and FX6 cameras, by their reports of 18 to 26 December 2026).
  - A feature whose modules a camera applied, but whose effect on that camera nobody has reported yet, stays `test` there.

Each part's own README says exactly what has run and what hasn't.

## Sharing your work

- **An extension:**
  1. `alext pack` it and `alext sign` it with your own key.
  2. Publish the `.alext` and your public key wherever you like.
  3. To have it listed in the catalogue, open a pull request.
- **A catalogue feature:** a pull request with `features/NAME/` (its `feature.toml`, README and recipe), the cameras' feature files the recipe made, and run records for what you tried. The maintainers give the recipe its build id when it's merged.
- **Credit:** keep the credit sections, and add a `based_on` entry for anything that came from someone else's work. Contributors are named in [NOTICE](../NOTICE) and in the headers of the files they wrote.
- **Before you open a pull request:** [CONTRIBUTING.md](../CONTRIBUTING.md) says what the maintainers need to take one (its size, whose work it is, source for code, evidence anyone can repeat) and how each part is checked.

## Working with an AI assistant

[AGENTS.md](../AGENTS.md) holds the rules for AI agents working in this repository: credit, safety, and what never to do. [extensions/AGENTS.md](../extensions/AGENTS.md) holds the rules for extension work, including "never invent a place or a byte". Point your assistant at these first.

This program comes with ABSOLUTELY NO WARRANTY. Patching a camera is at your own risk.
