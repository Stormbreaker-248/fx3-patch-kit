# Contributing

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](LICENSE) and [NOTICE](NOTICE).

Thank you for wanting to add to the Patch Kit. Everything in the catalogue can end up in a stranger's camera, so a contribution is taken when a maintainer can check it, not when it looks right. This page says what makes that possible. [docs/DEVELOPING.md](docs/DEVELOPING.md) explains the tools; this page is about issues and pull requests.

## A test report is the most useful contribution

One report from a real camera moves a feature further than any amount of emulation. Make it in the app (the run window asks how it went) and send it as an issue: the README's [Reporting](README.md#reporting) section says how. A report of the start-up loader's RAM-only try counts for the loader on that camera. To report a feature, say what the feature itself did: what you chose, what the camera showed, what the recorded file is.

## A pull request the maintainers can take

1. **Keep it small.** One feature, or one camera body, per pull request, of a size a person can read in one sitting. Ten pull requests of ten files each get read; one of a hundred waits. If you have a lot, open an issue first and ask which part is wanted most.
2. **Say whose work it is.** For each design say who wrote it, where it came from (the repository, pull request or post, with a link) and under which licence that source is published. A design from someone else's GPL-3.0 project is welcome with that credit. A design from a source with no licence, or one that does not allow this, cannot be taken. Your own work carries your own name, never "Arcane Lantern". Add yourself to [NOTICE](NOTICE) in the pull request, and a `based_on` entry for anything that came from someone else.
3. **No build id of your own.** A new recipe's build id is given by the maintainers when it is merged, and every file is made again then. Say in the pull request that yours is a placeholder.
4. **Source for all code.** A feature that puts code into the camera ships the source of that code for every body it is built for, and a build anyone can repeat. The code goes in the start-up loader's slots ([docs/extensions/FORMAT.md](docs/extensions/FORMAT.md), section 3.5), not into space that looks free in the camera's own files. A compiled block changed by hand for another body is not a port.
5. **Evidence anyone can repeat.** A run record says what was run. Write `"on": "emulator"` only for a run someone else can repeat from this repository: the loader's emulation (`loader/emu/`), the interpreter test (`loader/tests/test_records.py`), or a harness that is in your pull request. Reading bytes and comparing them is a check, not a run: leave the camera without a record rather than call it emulated. Never write a camera record for a run you did not make on that camera.
6. **Places the catalogue cannot check.** `catalogue.py check --firmware-root` confirms places in the camera application's file. It cannot confirm a place in the coprocessor's memory or in the av-cam image. A feature file with such places needs a design from that body's public kit, byte for byte and under the kit's name, or a read from a real camera.
7. **Say what it removes.** A change that silences a caution the camera shows for safety (battery, heat, card speed) or that makes the camera move something (a shutter, a lens) says so in the first line of its summary and its README. Those are the owner's decision, and may be declined even when every byte is right.
8. **Not by pull request:** the start-up loader's core, a body's `platform.json` and [loader/RULES.md](loader/RULES.md). Open an issue instead.
9. **Run the checks and say which you ran.** `python catalogue/tools/catalogue.py check` (with `--firmware-root` if you have the firmware), `python -m unittest discover -s catalogue/tests`, and `node tools/alext/alext.mjs check` on what you changed. The catalogue's tools and tests use the standard library only. A harness that needs more (an emulator library, a disassembler) can sit in your feature's `src/`, with a line saying what it needs; the check and the tests must pass without it.

## How a pull request is checked

Before anything from a pull request reaches the catalogue, a maintainer:

1. reads every changed code file in full before running any of it;
2. makes each feature file again with the recipe from their own copy of the firmware, with the maintainers' build id;
3. compares each design with the body's public kit where the kit has it, and where it has not, compares each place with the same place on a body where the feature is proven;
4. lets the start-up loader's interpreter apply the body's card with it, then runs the whole emulation of that body with the module on its card. That run's record is what makes it `emulated`;
5. checks the credit: the author, the source and its licence, in NOTICE, in the feature's README and in the commit.

A part that fails a step does not come in, and the reply says which step and why. Parts of a pull request may come in while others wait. The maintainers may bring a part in with their own commit, with you named as its author, when that is quicker than another round.

## Working with an AI assistant

Welcome, and common here. You are the author of what you send: read it before you open the pull request. [AGENTS.md](AGENTS.md) holds the rules an assistant follows in this repository, and [extensions/AGENTS.md](extensions/AGENTS.md) those for extension work, among them "never invent a place or a byte". A description has to be true as a person would read it: "verified" and "emulated" mean something was run, and the description says what and how to run it again. A large amount of unchecked work is slower to take than a small amount of checked work.

## Answering other people's issues

Help on issues is welcome. Mark what is untested as untested: "from reading the code, not tried on a camera". Do not point someone to a step that has not run on a camera as a way round a problem on theirs. What the maintainers will do next, and when, is theirs to say.

## Licence

A contribution is licensed under GPL-3.0-only with the section 7 terms in [NOTICE](NOTICE), as the rest of the repository is. You keep the copyright in what you wrote, and NOTICE names you for it.

This program comes with ABSOLUTELY NO WARRANTY. Patching a camera is at your own risk.
