# loader/emu: the whole emulation of the loader on one body's own files

Nothing here touches a camera. `loader/RULES.md` section 5 says a body gets the loader only after its build has passed the whole
emulation on that body's exact files. This folder is that emulation. Its result decides whether the app offers the loader for
that body: `--record` writes the build's expected list into `loader/bodies/<MODEL>/<FW>/`. The catalogue offers a loader only
with such a list, and `loader/build_all.py` packs only those.

```
python -B loader/emu/emu.py ILCE-7CM2/2.01 --firmware <the extracted update of that firmware> [--record]
```

## What it needs

- Python 3.11 or later, with `capstone` and `ziglang` (`pip install -r loader/requirements-build.txt`).
- WSL (x86_64), with:
  - `gcc`;
  - `qemu-aarch64` registered under binfmt_misc;
  - `unshare`;
  - a kernel with kprobe tracing.
- The body's main initrd, unpacked read-only into WSL (or on Linux natively). By default it is `~/a7iv/initrd_main_<extracted_as>/root`
  of WSL's first user (`--initrd` names another place). On Linux hosts (or with `--linux-native`), `emu.py` invokes `gcc`, `bash`, and
  `unshare` directly using native POSIX paths (root is required for the `inner.py` sandbox).
- The extracted update of that firmware: the camera's own `im.elf`, `appFw.so`, `libMWF.so`, `libsencore.so` and `fserr.sh`.
  Each file is checked by SHA-256 against the catalogue's facts.

## The parts

| File | What it is |
|---|---|
| `emu.py` | The driver (Windows side). It builds the body's loader with `build.py` and checks the kit (its pins, no key in it). It then makes the model and the cards, runs the reference, builds the stand-in and runs the cases in WSL. Last, it compares memory byte for byte and writes `out/emu/<MODEL>/<FW>/RESULT.txt`. |
| `model.py` | The camera application's memory, made from the body's own files. `im.elf` sits where its headers put it. `appFw.so`, `libMWF.so` (its two GOT words relocated) and `libsencore.so`'s code are mapped as the dynamic loader maps them; `appFw.so`'s relative relocations are applied (a card's pointer records name such words), the ones that name a symbol are not. The application's maps that a card's tree records name are built as its start-up builds them, with only the keys the records name, each holding the value its record expects (the result says which). |
| `cards.py` | The cards. Each holds the catalogue's modules for the body plus five test modules made from its own `appFw.so`: data, code and zero tail, the two slots, and a choice of two states. The module for the slots has a page of the code slot to itself; where a body's features take every page (as the FX2's and the A7C II's did for a while), it uses the free bytes after the last of their code, with the same records and checks. A feature the card builder refuses for that body (for example one with av-cam guards, on a body whose coprocessor facts are not read) is left off, and the result names it. There are also cards with a module marked WAKE, a coprocessor write, another body's target, and a changed byte. All are signed with the emulation's own key, which no camera holds. |
| `reference.py` | The loader's own interpreter (`core/alb.c`, `appmem.c`, `interp.c`), built for this PC with the body's header. It runs on the model and says what each card must do, page by page. |
| `stand_in.c` | The stand-in for the camera application. It is a static program of this PC, named `im.elf`, and runs as process 514. It maps the body's files as the model says, and its monitor thread calls the loader's stub as the camera's does. Everything about the body comes from `body.txt`. |
| `sandbox.py` | The sandbox (WSL side, as root in `unshare`). It holds the body's initrd, Sony's `fserr.sh`, `/etc` as the camera's FAT12 volume, the RAM disk, cards as loop devices, and a trace taken by the kernel. |
| `inner.py` | The cases of the RAM-only route, listed below. |
| `installed.py` | The cases of the installed route (loader 1.9 on), listed below. `inner.py` runs them after its own. |
| `fat12.py` | The camera's `/etc` volume as an image, and a checker of it. |

## The cases (the RAM-only route)

1. **The starter and the two put parts**, the real libraries under qemu:
   - no key;
   - the key read from its key field;
   - the process id handed over;
   - a staged gate that is not this build's (missing, or one bit changed);
   - a second try in one battery session.
2. **The RAM-only gate with each card**:
   - what it applies, then compared with the reference byte for byte: `appFw.so`'s pages, both slots, and the stub and status block in `im.elf`;
   - a second gate in the same session;
   - a try-out bundle;
   - bundles the check refuses (a coprocessor write, another body, a changed byte), where nothing is written;
   - no card, and a card without the file.
3. **The process id**:
   - not handed over;
   - not a number;
   - process 1;
   - a process that is not there;
   - no application.
4. **The gate killed just after INJECT.** No site is torn: each holds its old bytes or its new ones.
5. **The power switch, with a module marked WAKE**:
   - the gate stays;
   - the signs of a sleep: the kernel's count, its log's clock, each alone, and none at all;
   - after a switch-on the module is found there already;
   - a module whose place the camera changed back is not put back;
   - a kernel that offers neither sign;
   - the application gone.
6. **The trace**: the RAM-only gate writes, deletes and renames only what it may. It never runs a program, mounts or makes a folder, never writes `/etc`, and never opens `/dev/mem`.

## The cases (the installed route, loader 1.9 on)

The installed gate holds no camera's fact: the install library writes them from the camera into `/etc/alboot/facts` (the camera
application's process id from its process-id field, the card driver's nodes it finds in `/dev`). `emu.py` writes the emulation key
into the key fields and the id into the process-id field of copies in `emulation_only/`, and checks that each write changes only
its field.

7. **The install**, by the real put parts and install library:
   - refused, with nothing written and no claim: the library as built (no key), no process id, an id that is not the camera
     application, no camera application, no card-driver node;
   - done: the gate, the hook, the key, the facts and the load line on `/etc` byte for byte; the FAT12 volume sound; no gate started
     in the install session; a second install refused; `fserr.sh` passes; the status library reads it all and writes nothing.
8. **Power-on starts**: the main card (the gate's report names the facts it read), a try card, a card without the file; a card with
   a module marked WAKE and the power switch (the module put back); the application gone inside the minute after a switch-on (the
   try note stays) and the next start counting it; a RAM-only try while the loader is installed.
9. **The facts**: an install with another id (the stand-in started at 731), applied at the next start; the same facts while the
   application is 514 (nothing done, nothing counted, the loader stays); then damaged facts, each removed by Rule C before the card
   is read: absent, empty, the id only, a leading zero, a marker that is not the card driver's, cut short, something after, 512
   bytes, process 1, a folder.
10. **The rules**: Rule A (two starts with no card; a card between; no marker within 90 s; a marker late; an unreadable card),
    Rule B (two try notes), Rule C (each damaged counter), the switch inside the minute, `/etc` read-only then repaired, the claim and
    the lock, the storm (programs started at once: exactly one gate), the broken claim (removal), removal while a program maps the
    hook, and `fserr.sh` with and without the loader.
11. **Power cuts**: the install, the counters and the removal cut after each of their writes. In no torn state does a load line lead
    to a hook that is not whole, and no state leaves a lost cluster.
12. **The trace** of the hook and the installed gate, as for the RAM-only gate, with the writes the installed route may make.

Only bodies whose coprocessor facts are not read (`"coprocessor": null` in `platform.json`) are covered for now. The cases of the
loader's coprocessor writer run on the A7 IV in the maintainers' working tree; `emu.py` stops for a body with coprocessor windows.
