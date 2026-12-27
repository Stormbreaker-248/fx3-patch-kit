# ArcaneLantern Boot: the start-up loader

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

A small loader that stays on the camera's own storage and, at each power-on, reads one signed file from the memory card
(`ALANTERN.BIN`) and applies what it holds to the camera's memory. Everything it applies is gone again after a cold boot; the
loader itself stays until it is removed, and removes itself when its safety rules say so. The same core can run from RAM only,
sent over USB, so a camera can try it with nothing written to its storage.

**Status: version 1.9 is the current version (2026-12-17): built for all sixteen bodies, each build through the whole emulation on
its body's own files (the installed route included). On the A7 IV it runs installed since 2026-12-17 (section 32.3). Its RAM-only try has
run on testers' cameras (an FX3 7.02, five FX30 6.01, two more A7 IVs, an A7R V 4.00, an A7S III 5.01, four A7C II 2.01, an FX6 6.02, a ZV-E1 2.02,
two A6700 2.00; section 32.4); one of those FX30s, the FX3 and the ZV-E1 have it installed, by their testers' reports (sections 32.5, 32.6, 32.9). One
A7C II's tester says it is installed there too; that start's own report is not read yet (section 32.7).** 1.9 takes the two facts only a camera gives out of
the build: the install library writes them from the camera (section 32 of [DESIGN.md](DESIGN.md)), so every body has the install,
and the app opens it after that camera's own RAM-only try, as [RULES.md](RULES.md) section 5 says.

**Version 1.8 ran installed on the A7 IV (ILCE-7M4, firmware 6.02) from 2026-12-13 to 2026-12-17**, after its RAM-only try on that camera worked (section 26 of [DESIGN.md](DESIGN.md)). From 2026-12-16 it was
installed there by the app's Set up the loader screen, through the install rule, after a RAM-only try with a card the app wrote
(section 31.1). On 2026-12-17 the same screen moved that camera to 1.9: Remove, a RAM-only try, the report, the install, and a
power-on start that applied the card with the facts the install wrote (section 32.3). Before
it: 1.4 ran installed there from 2026-12-11 to 2026-12-13; 1.6 and 1.7 ran from RAM only on 2026-12-13 (1.6's fix for the
power switch did not work; 1.7's works, with one fault that 1.8 mends). Since 1.4, in [DESIGN.md](DESIGN.md):

- **1.5 (section 23):** no key is built in (the app writes the user's own card key into a key field), the RAM-only try is handed
  the camera application's process id by its starter, the try's report carries the facts a port needs, and the files have plain
  names.
- **1.6 (section 24), a fix:** the power switch only puts the camera to sleep, and when it wakes the coprocessor has started
  again with its own memory, so everything a bundle wrote there was gone until the next battery pull (found on the camera with
  1.4: a menu the bundle adds stayed, and refused to work). A bundle already marks the modules that must be applied again
  after a wake; no loader acted on the mark. The loader's one helper now stays for the battery session and, after each
  switch-on, puts the marked modules back, a try note first. The tool that makes modules of coprocessor words now marks them.
- **1.7 (section 25), the fix made to work:** on the camera 1.6's helper never noticed a switch-on. The power switch is a
  sleep of the kernel itself, and that kernel adds no time asleep to any clock a program can read, which is what 1.6 looked
  at. 1.7 reads what the camera's kernel does show: its count of the sleeps it came back from, and its log, whose clock
  starts again at each switch-on. The reports say what those read, and the status names the helpers that run. On the camera
  it put the modules back after a switch-on.
- **1.8 (section 26):** 1.7 answered that one sleep twice, because the kernel counts a sleep a moment after it lets programs
  go, and the count's sign came after the log's. A sleep is now answered once.
- **1.9 (section 32):** the installed gate held two facts of its body, which only a camera gives: the camera application's
  process id and the card driver's nodes (Rule A waits for them). They were read on the A7 IV alone, so the other bodies had the
  RAM-only try only. Now the install library writes them as `/etc/alboot/facts`: the process id that this camera's own try
  named (the app writes it into the library's process-id field, as it writes the card key), checked on the camera, and the
  card driver's nodes it finds there. The installed gate reads them, and removes the loader if they are not sound (Rule C).

1.8 and 1.9 pass every test below and the whole-loader emulation, and both have run installed on the A7 IV.
Two things 1.9 depends on were seen on the A7 IV alone when it was made (section 32.1): that the camera application has the same process id at a
power-on start as at the USB start of the try (since then also on an FX30, an FX3 and a ZV-E1, where the installed loader started: 32.5, 32.6, 32.9),
and that the card driver's nodes are there without a card (still the A7 IV alone). One limit remains (section 26.2): after a
start or a switch-on with the dial on MOVIE, a bundle's module that the camera refuses in movie mode is not applied, and what
depends on it comes back only after a visit to stills. A bundle's order and the menu that needs the module can make that visit
enough; neither needs a change to the loader.
`python loader/build.py ILCE-7M4/6.02 --expect` says whether a build gives the expected files. **Fifteen more bodies have 1.9's
whole route, emulated on their own files** (2026-12-17, [DESIGN.md](DESIGN.md) 32.2; where testers have run it since is in 32.4 to 32.9): A7C II 2.01, FX2 1.01, ZV-E1 2.02, A7S III
5.01, A6700 2.00, FX30 6.01, FX3 7.02, FX3A 2.02, A7R V 4.00, A7CR 2.01, A1 4.00, A1 II 4.00, A9 III 4.00, ZV-E10 II 1.02 and FX6
6.02. Each build passed the whole emulation on that body's own files ([emu/](emu/README.md)), which wrote its expected list in
`bodies/`. Their 1.8 builds had the RAM-only route only (2026-12-15, 27.3 and 27.5); lists of builds no longer offered are in
each body's `earlier/`.
A new body is a new `platform.json`, not new source. The platform recipe reads the facts it can out of a body's own files; from
1.9 the facts only a camera can give (the application's process id, the card-driver nodes) are taken on the camera at the install,
so `build.py` makes the whole route for every body.
The A7 III and the A7C (BIONZ X) have no loader: every program there is 32-bit ARM, and the core is built for 64-bit ARM only
([DESIGN.md](DESIGN.md) 27.6).
The app offers a body the loader only with an expected list here: from 1.9 every body gets the RAM-only try and, after it, the
install (on the Set up the loader screen and in the Setup edition).

**Read [RULES.md](RULES.md) before you change anything here.** They are the rules every start-up loader in this project keeps:
what it may do, what must be out of its reach, how it removes itself, and what must pass before one is installed on a camera.

## What is here

| Path | What it is |
|---|---|
| `core/` | The camera-side source (C and assembly): the hook, the gate, the bundle check, the interpreter, the card reader, the INJECT stub, the coprocessor writer, and the kit libraries that install, remove, report and start it. It names no camera: every body number comes from `body.h`, which `build.py` writes from the body's facts. |
| `bodies/<MODEL>/<FW>/` | What that body's build must give, one list per build (`expected_<version>_<first 8 of the build id>.json`), the whole emulation's result for that build (`RESULT_emu_<version>_<first 8>.txt`, written by `emu/emu.py`; the A7 IV's runs in the maintainers' working tree), and each run of that build on a camera (`RESULT_camera_<version>_<first 8>_<date>.txt`: from a RAM-only try's report by `catalogue/tools/catalogue.py import-report`, or by hand from the camera's reports; never edited afterwards). A try's report counts for the loader only, never for a feature on its card. The body's facts are not here: they are `catalogue/cameras/<MODEL>/<FW>/platform.json`, which [catalogue/platform/recipe.py](../catalogue/platform/recipe.py) reads out of the camera's own files. |
| `core_build.json` | The loader's version, its build id and its core API. |
| `build.py` | The one build. It compiles with `zig cc`, reads every built file back and stops unless its system calls and paths are exactly the listed ones. It also stops unless what the catalogue says each core interface lends a card's modules (`catalogue/platform/core_api.json`, which the extension tool and the app read) is what `core/policy.h` lends. |
| `tools/alb.py` | Makes, signs, reads and checks a bundle (format ALB1); makes a key; puts a key into the key field of a library (the RAM-only starter, the install library, the status library). The app's own copy of this is [crates/bundle](../crates/bundle/README.md) (Rust), which is tested against this file on every case of `tests/test_alb.py` and more. |
| `tools/pb2mod.py`, `words2mod.py`, `menu_bundle.py` | Turn the kit's step designs into bundle modules, for any body (each body's appFw.so says where its first segment ends). They read the kit's helper files, which are not in this repository yet (`AL_MAP`; `AL_TABLES` adds a kit's own table folder). |
| `tests/` | The tests of the format, the card reader, the stub, the writer and the interpreter. |
| `set_format_tag.py` | Put the format's tag in place of the stand-in used until 2026-12-13. It ran once and refuses to run again. |
| [DESIGN.md](DESIGN.md) | The design and the record of every build and camera run so far. |

## Build

```
pip install -r loader/requirements-build.txt
python -B loader/build.py ILCE-7M4/6.02 --firmware <the extracted update> --expect
```

- No key goes into a build. The starter of a RAM-only try, the install library and the status library each carry an empty key
  field; `python loader/tools/alb.py setkey <library> -k my.key -o <out>` writes a card key's public half into it (`keygen` makes a
  key), as the app will. So a build is the same bytes for everyone, and `--expect` compares every file.
- `--firmware` names the extracted update (the folder that holds `0700_part_image`). With it, the build re-reads the body's facts
  from the camera's own files; without it, it checks only that they are sound, and says so.
- `--expect` compares the result with `bodies/<MODEL>/<FW>/expected_<version>_<first 8 of the build id>.json`: every file, by size
  and SHA-256.
- The files go to `loader/out/<MODEL>/<FW>/`, with `pins.json` (size, SHA-256, system calls and paths of each).

The zig version is part of the build: another version may give other bytes.

## Tests

```
python -B loader/tests/test_alb.py        the format: the PC tool and the camera-side check agree, on sound and damaged files
python -B loader/tests/test_fatro.py      the card reader, on cards written by the Linux kernel's own drivers (WSL, root)
python -B loader/tests/test_stub.py       the INJECT stub, run with the camera's own caller (needs AL_FIRMWARE)
python -B loader/tests/test_cpw.py        the coprocessor writer (needs AL_FIRMWARE)
python -B loader/tests/test_records.py MODEL/FW --firmware <update>   the interpreter against the catalogue's own records, on that body's files
python -B loader/tests/test_interp.py     the interpreter against the kit's own emulation (needs AL_MAP)
python -B loader/tests/test_interp_cp.py  the same for coprocessor and tail writes (needs AL_MAP)
```

`tests/support.py` says what the environment variables are. The tests need gcc and qemu-aarch64 in WSL (or Linux) beside zig,
and the tests that run the camera's own code need the extracted update. `test_records.py` needs only zig and the update: it applies the
catalogue's card for a body (its features whose modules reach only the camera application) with the loader's own interpreter on
the emulation's model of that body, and holds every changed byte to the records; then the card again (ALREADY, nothing changed),
each choice in its other states, each module's writes failing part-way (put back), and spoilt places and guards (refused). It has
passed on all sixteen bodies. `test_interp*.py` compare with the kit's helper and designs in the maintainers'
working tree instead, an older and independent reference; they need it.

**The whole-loader emulation, per body: [emu/](emu/README.md).** `python -B loader/emu/emu.py MODEL/FW --firmware <its update>`
runs the RAM-only route on that body's own files (the starter, the gate with each test card, the process id, a killed gate, the power
switch, the trace) and the installed route (the install and its refusals, the camera's facts, power-on starts, rules A to D, the
storm and broken-claim tests, power cuts, the trace), and compares memory byte for byte with the loader's own interpreter; `--record`
then writes the body's expected list, which is what lets the app offer that build. **Not here yet:** the cases of the coprocessor
writer (the A7 IV, the one body whose coprocessor facts are read). They run in the maintainers' working tree, on the exact files
this folder builds (the result for 1.9 on the A7 IV is in [DESIGN.md](DESIGN.md) 32.2).

## Credit

The loader starts from one line in the camera's `/etc/ld.so.preload`. That this works on these cameras (a library named there is
loaded at start-up, the line survives a battery pull, the camera still starts normally) was first shown on an FX2 by
**zayday2255** on 2026-11-27, who also had the idea of the SD card as the on/off switch and was the first to have a camera apply
open gate by itself at power-on. This loader builds on that research. Its code, its bundle format and its rules are Arcane
Lantern's; the rules were written after that first loader's fault left an FX2 restarting, so that no later one can.

## What is not in this repository

No key, no built file, and none of the camera's own files. `platform.json` and the generated headers hold only the short runs of
bytes the loader compares before it writes (its guards).
