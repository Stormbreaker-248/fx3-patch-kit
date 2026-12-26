# Catalogue

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

The catalogue holds the Patch Kit's own features, for every camera and firmware they have been made for. It has two kinds of folders:

- **`features/`** says how a feature works: the method, written once.
- **`cameras/`** holds what that method gives on one camera and firmware: the exact places, the stock bytes and what has run.

A third folder, **`platform/`**, is the same idea for the start-up loader ([loader/](../loader/README.md)): one recipe reads out of
each camera's own files the facts the loader needs about that body, and writes them as `cameras/<MODEL>/<FIRMWARE>/platform.json`.
The loader's sources name no camera; `loader/build.py` builds a body's loader from that file.

The app turns the two into card records. These are the same records an extension's target file holds ([docs/extensions/FORMAT.md](../docs/extensions/FORMAT.md)).

```
catalogue/
  families/bionz-xr.toml           facts shared by a processor family
  features/big6/
    feature.toml                   name, version, category, class, routes; use: how to use it and check it, in the app's words
    recipe.py                      checks a camera's inputs in its own files and makes the records
    README.md                      what it does, how the places were found, what is inferred
  plans.toml                       the Plans tab's columns (where the public kits stand, by their pages and their testers)
  cameras/ILCE-7M4/
    camera.toml                    what the app shows of the body: names, line, order, the firmware it offers, public kit,
                                   where the kit stands, menu paths, and its Plans cells
    6.02/
      firmware.toml                /version.txt and the size and SHA-256 of each file the features use
      big6.json                    made by features/big6/recipe.py: inputs, then the records
      platform.json                made by platform/recipe.py: the loader's facts for this body (inputs by hand, facts from the files)
      runs/2026-12-05_big6_camera.json    one file per run on a camera or in an emulator
  platform/recipe.py               reads a body's loader facts out of its own files; refuses unsafe inputs
  platform/core_api.json           what a loader of each core interface lends a card's modules (the slots); the same on every body
  tools/catalogue.py               check, firmware, matrix, extensions, slots, sites, compile, bodies, card, import-report, kits
  tools/records.py                 the shared recipe of a feature that is a kit design's card records
  tools/import_design.py           a kit design's records as such a feature's inputs (checked against the camera's own file)
  tools/kits.py                    what each public kit's design files write, for catalogue.py kits
  tools/report_lint.py             a first look at a test or problem report that came in as an issue (labels and one comment)
  tools/catalib.py                 shared code
  tests/                           tests of the tools (no firmware needed)
```

## Why it is laid out this way

- **Places are per camera and firmware.** The files most changes touch (`appFw.so`, `av-cam`, `libmpr.so`, `libMWF.so`) differ in every body and every firmware. Even two bodies on the same software release have code at different addresses. So no address is ever shared between two firmware folders.
- **Methods are shared.** One recipe finds and checks the places for every body it supports. A body whose method differs gets its own recipe or its own family.
- **Cameras sit above features.** Everything ships per camera: a card bundle, a kit, a catalogue entry. A new Sony firmware is a new folder (`cameras/ILCE-7M4/6.03/`) that the recipes fill in, and the old one stays exactly as it was. The "which cameras have this feature" view is made by `catalogue.py matrix`, not kept by hand.

## Rules (people and AI agents alike)

1. **One writer per file.**
   - People write `feature.toml`, `recipe.py`, the READMEs, `camera.toml`, `families/*.toml` and run records.
   - `catalogue.py firmware` writes `firmware.toml`.
   - The feature's recipe writes `cameras/*/*/<feature>.json`.
   - The platform recipe writes `cameras/*/*/platform.json`.

   In a feature file or `platform.json`, change only `inputs`, then run the recipe. `catalogue.py check` refuses any other hand edit.
2. **Never invent a place or a byte.** Inputs come from reading the camera's own files. A recipe refuses inputs that its checks do not confirm in those files. If you cannot read the firmware, do not add or change inputs.
3. **New things are new files.** Each camera run or emulator check is a new file in `runs/`, named `<date>_<feature>_<camera|emulator>[_n].json`, and is never edited afterwards. "Works" in the app comes only from camera runs whose `result` is `works`, by the rules under [Status](#status). Nothing else makes it.
4. **No shared counters or lists.** A camera, a feature or a run is added by adding its own file. No index file lists them all, so two people adding different cameras or runs never touch the same file.
5. **Stable output.** Every generated file is written the same way every time: one-space-indented JSON, LF line endings and a final newline, with no dates or timestamps. Two people who run the same recipe get the same bytes.
6. **Credit.** Every catalogue file carries the `format` and `credit` blocks exactly as in `tools/catalib.py`, and the tools refuse a file without them. Keep them, as NOTICE requires.

## Status

A run record says where the run was made (`on`: `camera` or `emulator`) and, for a camera, by which route the change got there (`route`: `usb-kit`, `card` or `ram`). A camera run counts for its own route and for no other. A run over the USB kit shows that the change works on that camera. It does not show that the card or RAM route puts it there.

A feature's extension offers the routes its `feature.toml` names (`card`, `ram`). For each camera and firmware, `catalogue.py extensions` gives it one status:

| Status | When |
|---|---|
| `works` | A camera run works on one of the feature's own routes. The evidence is that run: who, which camera and firmware, when, which route, and what was seen. A `data` feature has a second way, below. |
| `test` | It ran on a camera, but nothing makes it `works`. If a run works on another route, the evidence is that run with its route, and it ends with where the feature's own routes stand ("Card and RAM: not run."). `test` is also the status when nothing has run. |
| `emulated` | An emulator run passes and nothing has run on a camera. |

Only runs of the feature's current design (`inputs.design`) count.

A run on a camera may also say under which conditions it was made. After the eleven keys every run record has, any of these may follow, in this order:

| Key | Value | What it says |
|---|---|---|
| `video` | `ntsc` or `pal` | The camera's video system. |
| `start` | `stills` or `movie` | Where the mode dial stood when the change was put in place. |
| `applied` | `true` or `false` | The camera's own word that the change was put in place: not the person's. |
| `app` | a version | The app that made the report. |
| `loader` | a version | The start-up loader that put it in place (card and RAM routes). |

The evidence line names the video system and the dial ("from the card, PAL, dial on MOVIE at the start"). A condition nobody recorded is left out, never guessed.

**A `data` feature works the same whichever way its bytes arrive.** `feature.toml` gives each feature a `class`. A `data` feature is guarded byte writes and nothing else. So two facts together make it `works` on a camera:

1. a camera run of it works on that camera, on any route (the places and bytes are right for that body), and
2. the feature has worked from the card or from RAM on some camera (those routes put its records in place).

The evidence line then names both: the run on this camera, and where the feature was shown from the card or from RAM. A `code` feature never gets this. What its code does can depend on when and how it is put in place, so each camera has to show it on one of the feature's own routes.

Whether a camera has a start-up loader at all is a separate fact (`platform.json`, `catalogue.py slots`). A feature can be `works` on a body whose loader is not there yet.

`catalogue.py matrix` shows every camera result with its route, then the feature's own routes that have not run. For example:

- `works over the USB kit (big6_v1; 3 camera runs); works from the card (1 camera run); RAM: not run`
- `works over the USB kit (big6_s3_v1; 1 camera run); card and RAM: not run here; works from the card on ILCE-7M4 6.02`

The app's site map (`catalogue.py sites`) uses the same status as its badge, so the map, the matrix and the exported extension never give two words for the same runs.

## Commands

Run these from the repository root with Python 3.11 or newer. They use the standard library only and send nothing anywhere.

| Command | What it does |
|---|---|
| `python catalogue/tools/catalogue.py check` | Checks every file: format, credit, names and folders. Each feature file must be what its recipe makes from its inputs. Without the firmware it cannot confirm a guard's stock bytes, or the size and paths in `firmware.toml`: it takes them as recorded ([Tests](#tests)). |
| `python catalogue/tools/catalogue.py check --firmware-root DIR` | The same, and also checks each camera's files against `firmware.toml` and remakes every feature file from the camera's own files. `DIR` holds extracted updates, each in a folder named as its `firmware.toml` `extracted_as` says. |
| `python catalogue/tools/catalogue.py firmware ILCE-7M4/6.02 --firmware DIR --extracted-as NAME --file appFw.so` | Writes or updates `firmware.toml` from an extracted update. When the update's own stored-settings files give the body more names than its model, it lists them all as `names`: one update can serve several product names (the FX6's: ILME-FX6, ILME-FX6T, ILME-FX6V), and a camera says the one it was sold as. The app takes any of them for that body, and no other name. `check --firmware-root` holds the list to the update. |
| `python catalogue/features/big6/recipe.py build ILCE-7M4/6.02 --firmware DIR [--inputs FILE]` | Checks the inputs against the camera's files and writes its `big6.json`. Use `--inputs` for a new camera. Use `build --all --firmware-root DIR` to remake every camera that has the feature. |
| `python catalogue/tools/catalogue.py matrix [--out FILE]` | The support matrix, in Markdown. Every camera result names its route ([Status](#status)). |
| `python catalogue/tools/catalogue.py extensions --out catalogue/build/extensions` | Writes each feature as an alext/1 extension folder, with ids `arcanelantern.<feature>`, and each target's status and evidence ([Status](#status)). alext accepts those ids only when signed with the release key. To check an unsigned build, add `--id-prefix check` and run `node tools/alext/alext.mjs check catalogue/build/extensions/check.big6`. |
| `python catalogue/tools/catalogue.py slots --out FILE` | What the start-up loader lends a card's modules, for the app (compact JSON, format `alslots/1`): the slot sizes of each loader core interface (`platform/core_api.json`) and every body and firmware with a sound `platform.json`. Made from the checked catalogue only. `tools/alext` reads the same two things directly. |
| `python catalogue/tools/catalogue.py sites --out FILE` | The app's site map (compact JSON, format `alsites/1`): every guard and write of every feature file per camera and firmware, each file's size, a label per place (the recipe input whose address it is, else "guard n" / "write n"), its offset from the module's first write, the runs and the matrix's result text. The app makes it with `npm run catalogue` before it starts or builds. |
| `python catalogue/tools/catalogue.py compile --out FILE` | The one catalogue file the app ships (compact JSON, format `alcatalogue/1`): the families, the features, and for every camera and firmware its `version.txt`, the size and SHA-256 of the DeviceInfo.xml its service mode gives (the same file on every body read so far, so it shows the service mode answers, not which body it is), whether it has a start-up loader, whether that loader can be installed or has the RAM-only route only and the coprocessor windows it may write (null when the body's coprocessor facts are not read), and each feature's design, status, result, evidence, runs and records (its target, as the extension's target file holds it). Made from the checked catalogue only; `content` names it. The app makes it with `npm run catalogue`. A release signs it: `node tools/alext/alext.mjs catalogue-sign FILE --key KEY` writes `FILE.sig`, and the app counts it as signed only by a release key. |
| `python catalogue/tools/catalogue.py card MODEL/FW --features F1,F2,... --out SOURCE.json [--sequence N] [--made-utc T]` | The source of a card file (`ALANTERN.BIN`) for one camera and firmware, from the features in the order given: what `loader/tools/alb.py build` and `crates/bundle` sign into the card. Each feature's blocks are placed in the loader's slots one after another, aligned, and its records turned into places in the slot files; each module takes its feature's class and `when`; each feature's choice (its WHEN records' name) gets the card's next number. Refused when the blocks don't fit the slots of the core the card asks for and of every newer core, when a feature has a coprocessor or av-cam record on a body whose coprocessor facts are not read, or when a coprocessor write lies outside the body's windows (`platform.json`). The source holds no key. |
| `python catalogue/tools/catalogue.py card-vectors --out FILE` | The cases the app's card writer is held to (format `alcardvectors/1`, one fixed sequence and time): for every camera and firmware with a start-up loader, each feature alone (an everyday card and a try-out card) and all its features together (try-out), each with the source `card` makes or the words it refuses with. `npm run catalogue` makes it beside the app's catalogue file; the core's tests (`src-tauri/src/card.rs`) build every case again and must get the same source or the same refusal, and the interface's tests hold the Setup screen's own check to the same refusals. |
| `python catalogue/tools/import_design.py ENTRY ... --body MODEL/FW --firmware DIR --out inputs.json` | A kit design's card records as the inputs of a feature that uses the shared records recipe (below), for any body the catalogue has. Needs the kit's helper tables (`AL_MAP`), which are not in this repository yet; a design whose tables are only in its own kit, such as a contributed port's, adds that kit's helper folder in `AL_TABLES`. Every place in `appFw.so` is checked against the camera's own file first. A choice by the camera's video system (NTSC or PAL) is known on the A7 IV 6.02 only and is refused elsewhere. |
| `python catalogue/tools/catalogue.py kits --kits-root DIR [--camera MODEL] [--out FILE]` | The public kits beside the catalogue, read only (Markdown). `DIR` holds the kit repositories, each in a folder named as `camera.toml`'s `kit` says. For every body: each design of its kit made for that firmware, what it writes, whether a card of the start-up loader could carry it there, and whether the catalogue has it with the same bytes (appFw.so and the coprocessor's RAM); then the catalogue's modules no design file names. A card reaches appFw.so and the loader's slots, coprocessor words inside that body's windows for the design, and the av-cam image for guards only; a body whose coprocessor facts are not read takes no coprocessor or av-cam record at all, guards included (some designs keep their av-cam guards in the kit's helper tables, not in the design file: `catalogue.py card` says so when it refuses). |
| `python catalogue/tools/catalogue.py import-report ISSUE.md --ref URL [--dry-run]` | Draft run records from a test report the app made: the issue's text, a saved report, or `-` to read standard input. It reads the report's `alreport/2` block (or the older `alreport/1`) and the issue's Result and What you saw, and writes one record per item the catalogue has for that camera and firmware (others are listed and skipped). With `alreport/2` each record takes **that item's own design**, so a report from an older app is never credited to a newer design (such a record is kept, and does not count for the status); an item the camera refused or failed becomes a `fails` record whatever the person chose; one that was skipped or never ran becomes none; the conditions go into the record. It prints what the owner should look at: a camera that was picked and not read, another catalogue, another camera file, and a first try's facts about a body. The drafts are kept only if `check` passes. Refused for a demo run, a problem or idea report, or a camera, firmware or route the catalogue doesn't have. `--who`, `--date`, `--route`, `--result` and `--seen` override the report. Read every draft before committing it. **A report of the start-up loader's RAM-only try counts for the loader only** (the owner's rule, 17 December 2026): it makes no feature's run record, because it shows that the loader put the card's modules in place and the camera stayed up, not what each feature does. It becomes the loader's result for that body instead, `loader/bodies/MODEL/FW/RESULT_camera_<version>_<first 8 of the build>_<date>.txt`, held to a build whose emulation passed on that body, with the camera's word on each item and notes on what to look at (an item the camera refused, a try that did not work, the Plans tab's loader cell). |
| `python catalogue/tools/report_lint.py --file ISSUE.md --url URL` | What a test report says, as `import-report` reads it, without writing anything: the labels it would give the issue (camera, firmware, route, result, and for a RAM-only try the loader's version) and the one comment it would leave. `.github/workflows/report-check.yml` runs it with `--apply` on every test-report issue, and with `--kind problem` on every problem issue: there it says only whether the report came from a demo run, from a loader the app no longer offers, or from a RAM-only try whose modules the camera put in place, and leaves no comment when it has nothing to say. The issue's text is data: nothing of it is run, and what is quoted back has no mention, link or markup left in it. |
| `python -m unittest discover -s catalogue/tests` | Runs the tests of the tools ([Tests](#tests)). |

`catalogue/build/` holds output only and is not committed.

## Tests

`catalogue/tests/` tests the tools with Python's `unittest`. The tests need no firmware and never write to the catalogue: each one works on a copy in a temporary folder.

| File | What it tests |
|---|---|
| `test_status.py` | The status rules for `code` and `data` features, the matrix wording and the evidence line, for every route. |
| `test_files.py` | Writing and reading JSON and TOML: the same values back, the same bytes every time, LF only. |
| `test_tamper.py` | One change to a copy of the catalogue, and `check` must report it: a changed credit or format block, a hand edit in `firmware.toml` or a feature file, a CR line ending, a stray file, a wrong run record, a recipe whose build id no longer matches. |
| `test_firmware.py` | `catalogue.py firmware`, the recipe's `build` and `check --firmware-root`, on a made-up camera (`made_up_firmware.py`). No byte of it comes from a camera. |
| `test_import_report.py` | `catalogue.py import-report` on the older `alreport/1`, and on a RAM-only try's report (no feature's record; the loader's result for the body, held to an emulated build): an issue becomes one draft per catalogue feature, named and filled so `check` passes, never over an existing record; a dry run writes nothing; the issue's Result and What you saw win over the block, options over both; what the tester wrote is cleaned; a demo run, a problem report, an unknown camera, firmware, feature, route or result is refused. |
| `test_report_v2.py` | `alreport/2`, on the app's own text (`tests/reports/`, which the app's tests build again and compare): each item keeps its own design; what the camera refused is a `fails` record; what never ran is none; the conditions reach the record and the evidence line; what `check` accepts after a run record's eleven keys; the map's ids for each camera file and for itself. The cleaning cases both cleaners must pass (`tests/reports/cleaning.json`). |
| `test_report_lint.py` | `report_lint.py`: what it says about a good report, a missing block, a demo run and a report no record can come from; what it says about a problem report (a try that worked, a demo run, a loader no longer offered) and when it says nothing; nothing of the issue's text acts (no mention, link, markup, odd label or command line); its one comment is brought up to date, not repeated. |
| `test_records.py` | The shared records recipe on the made-up camera: stock bytes read back from the file (the file's own bytes in the rest of its first segment's last page, zeros past its end and in a block), a pointer's old value against the file's relocation, everything the file does not confirm refused; the importer's conversion; the card builder: blocks placed page after page, records turned into slot places, class and `when` from `feature.toml`, choices numbered in card order, slots and coprocessor windows enforced, and the card built by the loader's own tool passing the camera's check. |
| `test_platform.py` | `platform/recipe.py` and `platform.json`: unsafe inputs are refused, a hand edit is a problem of `check`, a body without facts yet gets the RAM-only route. |
| `test_slots.py` | `catalogue.py slots`: the rows of `platform/core_api.json` and the bodies with a `platform.json`, the same bytes every time; a body whose `platform.json` is gone has no loader; a damaged table (a missing or extra field, a size of nothing or as text, rows out of order or not from core API 1, no rows, a changed credit, no file) is a problem of `check` and no file is made. |
| `test_sites.py` | `catalogue.py sites`: every op of every feature file in order, labels from the recipe inputs, offsets from the first write, file sizes, the matrix's result text, the same bytes every time, refused while `check` has problems. |
| `test_kits.py` | `catalogue.py kits` and `tools/kits.py`: the places each shape of design file names, a guard not counted as a write, what a card can carry (appFw.so and the slots; coprocessor writes in that body's windows for the design; av-cam guards only; no other library), the byte comparison with the catalogue's module of the same name, a design for another firmware left out, a missing kit or designs folder, the same report every time. |
| `test_compile.py` | `catalogue.py compile`: every camera and firmware with its `version.txt`, DeviceInfo.xml and loader facts; each feature's design and records equal to its feature file, its result the matrix's, its status following the run records; one compact line, the same bytes every time, refused while `check` has problems. |

Three tests in `test_firmware.py` write down what `check` cannot see without the firmware. A guard's stock bytes, and the size and paths in `firmware.toml`, are recorded nowhere else in the catalogue. So a change to one of them passes `check` and is reported only by `check --firmware-root`. The same holds when someone changes an input and every record that follows from it together.

When you change a rule in the tools, change its test in the same commit. When a recipe checks something new, give the made-up camera that too.

## Adding things

- **A firmware for a camera already here:** run `catalogue.py firmware` for the new folder. Then run each recipe with `--inputs`: the old inputs with the places found in the new firmware ([docs/FIRMWARE.md](../docs/FIRMWARE.md) says how to get the files and find the places). The recipe refuses until every place checks out.
- **A new camera:** write `cameras/MODEL/camera.toml` (copy one that is here and change every value but `format` and `credit`), then follow the steps for a new firmware. The app's list of cameras is made from these files (`catalogue.py bodies`), so a body is added to the app here and nowhere else. `model` is the name the camera gives over USB; `id` is the app's short name for it (lower-case, no other camera's); `order` places it in the app's lists; `firmware` lists every firmware the app offers, and one with no folder yet is offered by name only (nothing can be applied there until its `firmware.toml` is written); `[menus]` gives the menu paths a person follows to read the version and set the USB mode; `[plans]` gives the Plans tab's cells (`plans.toml`'s columns: `works`, `test`, `emulated` or `planned`, in the public kit's own words). A status in the catalogue never comes from `[plans]`: only from run records.
- **A feature from a kit design:** when a kit's design already says where every place is (most of them), the feature's recipe is the shared records recipe (`tools/records.py`: copy `features/desqueeze-menu/recipe.py` and change its `RECIPE`). Make its inputs with `tools/import_design.py` (the design, or on the A7 IV 6.02 a choice such as `ogmenu_v7:NTSC,ogmenu_pal_v7:PAL`, for one camera and firmware), then run the recipe's `build` with `--inputs`. The inputs hold the records with what can be read from the camera's own file left out: the recipe reads it back each time, so a hand edit or another firmware is caught. Records in the coprocessor's RAM and the av-cam image keep the bytes the kit recorded (they are in no file the catalogue checks); the card builder checks the coprocessor's windows.
- **A new feature:** write `features/NAME/` with `feature.toml`, `README.md` and `recipe.py`. A recipe gives `RECIPE`, `FILES`, `verify(inputs, files)` and `modules(inputs, read)`, and ends with `catalib.recipe_main`. Copy `features/big6/recipe.py`. The recipe's build id comes from the owner, like any build id.
- **A run:** from a tester's report, `catalogue.py import-report` drafts it (from a RAM-only try's report, the loader's result only). By hand: add a file to `runs/` (copy one that is already there and change every field but `format` and `credit`), with the conditions you know ([Status](#status)).

Values shared by several bodies, such as one sensor's heights, go in the feature folder, one file per group (for example `features/open-gate/sensors/<group>.toml`). The camera's `camera.toml` names its group. Places in a file that is byte for byte the same in several bodies (the same SHA-256) can be kept once per file under the feature, keyed by that SHA-256. A camera uses them when its `firmware.toml` lists that file.
