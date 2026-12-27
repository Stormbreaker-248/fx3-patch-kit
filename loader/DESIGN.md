# ArcaneLantern Boot: design of the start-up loader (A7 IV 6.02 first)

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../LICENSE) and [NOTICE](../NOTICE).

**About this document.** It is the loader's design and its build record, kept as it was written while the loader was developed in
the firmware-map working tree (2026-12-05 to 2026-12-11), with private working paths taken out. Paths such as
`loader\build_o14.py`, `camera_tests\...` or `evidence\...` name files of that tree. In this repository the one build is
`loader/build.py`, the body's facts are `catalogue/cameras/<MODEL>/<FW>/platform.json`, and the rules are `loader/RULES.md`. Names
such as "T1" are the milestones of that work. Its builds are numbered here 1.0 (the observer build, which applied nothing) to 1.4;
the files of that tree carry `o1`, `o11` ... `o14` in their names for them. Version 1.5 (section 23) is the first with plain file
names, and the one this repository builds. Where this record and the code disagree, the code and its tests are right.

**Where it comes from.** "The FX2 loader" in this record is the first start-up loader of this project's kits. Its start, one line
in `/etc/ld.so.preload`, was found and first shown on a camera by zayday2255 (2026-11-27), with the SD card as its on/off switch.
This design keeps that start and replaces everything else.


Session AL1, 2026-12-05. **A design. Built so far: the hook and a stand-in gate, emulated (section 13); the bundle tool and the camera-side
check of a bundle, tested on the PC (section 14), with the format tag of section 15 (a draft value); the card reader, the
interpreter and the gate of the RAM-only test T1, emulated on the exact files (section 16). Nothing has run on a camera, nothing is installed anywhere, and no part of the
rules is built.**
Ids `AL1`... are local to this page (not filed as map records). The loader rules are
`publish\loader_rules\CLAUDE.md` (= `AGENTS.md`); where this page and those files differ, the files are the rule.
Section 6 lists the rule changes the owner accepted for it on 2026-12-05.

## 0. What the owner decided (2026-12-05)

| Question | Decision |
|---|---|
| Trust for code and tables on the card | Signed bundle; per-camera key. The public half is installed on flash with the loader, over USB. |
| What lives on flash | A tiny fixed core. Every feature, open gate included, comes from the card. |
| Who can make bundles | Both: project modules (run on any camera once the owner's app has put them in a bundle) and the owner's own (developer) modules. |

## 1. What is known, and how (A7 IV 6.02)

| Id | Fact | Level |
|---|---|---|
| AL1 | `/etc`, `/tmp`, `/var` are one FAT partition, `nflasha10`, mounted `rw,sync`. `/tmp_wbshd` is a RAM disk. | Camera (CT6 level 1 mounts, F509); `fstab` |
| AL2 | `im.elf` (pid 514, parent 1) is put back from the snapshot at every normal start, also after a battery pull. A preload reaches only programs started later. | Camera (F526, 7 results) |
| AL3 | The loader `ld-2.25.so` is byte for byte the FX2's and reads `/etc/ld.so.preload`. `busybox`, `cat`, `du`, `dosfsck` are dynamically linked. | Files |
| AL4 | `im.elf` 6.02 is byte for byte the FX2 1.01 `im.elf`. At a start of type 8 it has `bootin.elf` run `/usr/bin/fserr.sh /tmp` on `nflasha10`, then on `/log` (handler of message `0x920152`, function `0x403f0c`). That is the first program after a resume, about 1 s in. If the script fails, `im.elf` unmounts the partition and runs `dosfsck -Y`. | Files, read from code. **Not seen on an A7 IV.** That type 8 = every snapshot resume is a reading. |
| AL5 | No kernel helper exists to hang a trigger on: no uevent helper, no `/sbin/modprobe`, `/sbin/hotplug`. | Kernel `.config` (byte-matched build, F635), root listing |
| AL6 | The kernel has **no seccomp, no namespaces**, no security module. `/dev/mem` is unrestricted. Root may write another process's read-only pages through `/proc/<pid>/mem` (Linux 4.9, `FOLL_FORCE`). | `.config`, kernel source; the last not seen from outside `im.elf` on this body |
| AL7 | The power switch suspends to memory: processes are frozen, not killed. | Kernel source, F511. No non-Sony process has been watched across it. |
| AL8 | `/tmp_wbshd` keeps its files across the power switch and is empty after a restart. | Camera, one incidental note (BUILD_LOG line 4499) |
| AL9 | After the power switch the main-processor changes stay and the coprocessor tables are stock again. | Camera (F700) |
| AL10 | The card is not a Linux mount. Nodes: SD `/dev/mmcb`, `/dev/mmcba`-`d`, `/dev/mmcb-char` (the driver itself); CFexpress `/dev/nvme0n1`... The kernel reads GPT/MBR partitions; it has vfat and no exFAT. The card driver loads after the resume. | Files (F606). Which node is which slot: unknown. |
| AL11 | `libsencore.so` differs from the FX2's, but the two queue ids (`0x61003c`, `0x928a0770`) and the transfer ioctl (`0x40185001`) are the same, at the same code addresses. `libosal_uipc.so` is identical. | Files |
| AL12 | The "MIPS" processors are the codec's three cores (VCD, Imola2) inside the main chip, not the coprocessor. The hello world (`modding\vcd_hello`, versions 1, 3, 4, 5) ran on the camera, written from inside `im.elf` through `/dev/mem`. The coprocessor (Cetus) is 32-bit ARM. | Camera (F787, F789, F872) |
| AL13 | Code brought into `im.elf` and started there works (`CT10_c2_bench\c2ref`, the De-Squeeze menu block). | Camera |

## 2. The card: one file, modular inside

**`ALANTERN.BIN` in the root of the card.** One file, because the reader on the camera is a small read-only
program that walks the card's blocks itself, with no mount:

| | One file | Folder with an index and module files |
|---|---|---|
| Reader | One directory lookup, one cluster chain | A sub-directory walk and a chain per file |
| Update | Whole: the app writes `ALANTERN.TMP`, checks it, renames | Can be left half new, half old |
| User | Copies or deletes one file | Can copy half a folder |
| Signing | One signed unit | Index and files can disagree |
| Name | 8.3, so FAT32 needs no long-name reading | Long names |

The modules are *sections* of the file, and *packages* (`.almod`) in the app's library on the PC.

**A Format in the camera erases the file.** Advice to print in the app: keep a small card in slot 2 as the
"key card" and record to slot 1. The plan read at the start of a battery session stays in force until the
next battery pull, whatever happens to the card after.

### 2.1 Format "ALB1" (draft 1, as built and tested in section 14; may still change until milestone M1 closes)

The one description is `core\alb_format.h`. Little-endian, read byte by byte. The file is whole 4096-byte blocks (a CFexpress card
may have 4096-byte sectors). No text is parsed on the camera. **There is one way to write a given bundle:** every size, offset and
padding byte follows from the content, and anything else is "no file".

```
block 0      header: magic 89 41 4C 42 0D 0A 1A 0A, format 1.0, file size, bundle id, sequence, made-at, where the index and the
             signature are, flags (bit 0 = switched off), SHA-256 of the index, id of the signing key; zero after byte 120
block 1...   index: four tables in a fixed order with nothing between them
next block   signature: Ed25519, by the per-camera key, of the format tag followed by the 4096 header bytes (64 bytes)
then         one section per module, each at a block boundary, in the order of the module table
```

The header holds the SHA-256 of the index and the index the SHA-256 of every module section, so the one signature covers all of it.
The **format tag** is 32 fixed bytes of the format (domain separation): it goes into every signature and into every key id, so a
reader or tool with another tag, or none, agrees with no bundle of this format (section 15).
The camera checks the signature before it looks at anything of the index.

| Limit (part of the format) | Value |
|---|---|
| File | 16 MiB |
| Index | 256 KiB |
| Bodies | 16 |
| Modules | 64 |
| Write-set records | 1,024 |
| Records per module | 65,536 |
| Bytes of one guard or write | 4,096 |

**Index tables:**

- *Bodies* (96 bytes each): model (`ILCE-7M4`), the camera's `/version.txt` (`30181_18.2026041801`), lowest core interface number,
  first module, count. One card can serve several bodies; one entry per body and firmware.
- *Modules* (160 bytes each), in the order they are applied: name, version, **class** (data-only or code), kind, when (session start;
  also after every wake), spaces used, number of records, offset, bytes, SHA-256, its write-set records.
- *Write-set* (24 bytes each): space, file (for the application's memory), base, length. A write with a fixed address outside its
  module's write-set is "no file"; a write-set outside what the core permits is "no file".
- *Names* (32 bytes each): the mapped files of the camera application that modules address (`appFw.so`, `libmpr.so`).

Names are 1 or more of `A-Z a-z 0-9 . _ -`, zero-filled.

**Module section:** a 64-byte head (`ALM1`, counts), the records, then a blob area. The app's own material (parameter choices, texts)
stays on the PC: **the camera sees only final records**, with every parameter already worked in.

**Records.** A straight line: no loops, no jumps, no arithmetic. A 32-byte head (`kind, space, flags, address, length, file, extra`)
and then its bytes.

| Record | Meaning |
|---|---|
| `GUARD` | These bytes must be at this address, or the module is not applied (wrong state, wrong firmware). |
| `RESOLVE` | Register := address; then at most 4 times: register := the 32-bit word at the register, plus a constant. For the coprocessor's records, which are reached through pointers. 8 registers. |
| `WRITE` | `old` and `new`. Site holds `new`: nothing to do. Holds `old`: write, read back. Anything else: stop and undo. The address is fixed, or an offset from a register. |
| `LOAD` | Copy bytes of the blob area to an address (the codec's program area). Journalled like `WRITE`. |
| `WAIT` | 1 to 1000 ms. |
| `PTR` | An 8-byte pointer in the application's memory. Old and new value are each "where a name is, plus an offset" (a mapped file, or a slot): the bundle holds no run-time address. With the check flag nothing is written: the pointer must already hold the new value (a module that needs what an earlier one placed). Added 2026-12-06. |
| `WHEN` | Core API 2 (2026-12-06). Bytes that must be at a place for the module to be applied at all; if they are not, the module is SKIPPED (nothing of it read or written) and the run goes on. A module's WHEN records come first. The first may name a CHOICE: the check proves that no two modules of one choice can both apply (same place, same length, different bytes; answer 26, "two modules of one choice could both be applied"). The use: one bundle for a camera set to NTSC or to PAL. |
| `TREE` | A value in one of the maps Sony's start-up code builds: the container's address, a key, old and new value. The node is found by walking the map as the application's own lookup does. Added 2026-12-06. |
| `INJECT`, `START_WORKER` | Not in the format yet. `INJECT` comes with M5; a worker needs the owner's decision first. |

**Spaces** (each is a small driver in the core, with its windows compiled in):

| Space | Reached through | Addressed as |
|---|---|---|
| `APP` | `/proc/<pid>/mem` of the one `im.elf` | a name and a number. A mapped file: the address the file's own ELF headers give the place; the mapping that holds it must be that file's, at the file offset the headers say. A slot (`.code`, `.data`): memory lent inside the application, and an offset in it. Never through a register. |
| `AVCAM` | fixed `/dev/mem` window on the av-cam image (physical `0x401000000`) | offset in the image |
| `VCD` | fixed `/dev/mem` windows: the codec program area (physical `0x43c000000`) and its clock / release registers | offset |
| `CP` | coprocessor RAM, through the port of `fx2cp.c` (AL11) | address, or register + offset |

A write through a register has no address until it runs: the interpreter judges it against the write-set at that moment. A data-only
module may write only to places that are not executable (judged at that moment too, against `/proc/<pid>/maps` for `APP` and compiled
sub-windows for the others).

**"No file"** (nothing applied at this session, **no removal**, no count) has 25 reasons, each with a number the app can show:
too short, magic, version, header field, size, padding, another key, signature, index hash, index layout, a limit, a name, a body
entry, a module record, a write-set record, a section's place, nothing for this camera, needs a newer core, switched off, section
hash, section head, a record, a record's space or file, a write outside its write-set, a write-set outside what the core permits.

## 3. Flash: the fixed core

`/etc/alboot/` and one line in `/etc/ld.so.preload`. Written once, over USB, the way the FX2 kit's install
step does it (other name, read back, SHA-256, rename; the load line last).

| File | What it is |
|---|---|
| `alhook.so` | The part loaded into every program. At most one 16 KB cluster. It tries `open("/tmp_wbshd/al.claim", O_CREAT\|O_EXCL)` and returns if that fails. The one program that wins starts a child (twice removed, own session, no descriptors, ordinary scheduling) which copies `algate` to the RAM disk, checking its SHA-256 while copying, and runs the copy. |
| `algate` | One static program with no library and no interpreter line. `ld.so.preload` cannot load anything into a static program, and it starts no program itself: **the 2026-11-28 storm cannot happen, by construction.** |
| `owner.pub` | 32 bytes: the per-camera public key. |
| `ctr\try.1`, `ctr\try.2`, `ctr\nocard` | The counters, empty files, in a folder of their own so that the directory block that holds the hook is not rewritten at power-on. |

The gate runs from the RAM disk because the first program after a resume is Sony's check of this very
partition (AL4): a program running from `/etc` would keep Sony from unmounting it for a repair.

### 3.1 The gate's three processes (made by fork; nothing is exec'd)

With no seccomp (AL6) the separation is by what each process holds. Each opens what it needs, then gives up
root and sets its file limit to 0, so the kernel refuses it anything more.

| Process | Holds | Never has |
|---|---|---|
| Supervisor | The counter folder, removal, the undo journal, the RAM lock | A byte from the card |
| Parser | The card, read-only; a pipe | Flash, memory |
| Applier | `/proc/514/mem`, the mapped `/dev/mem` windows, the transfer device | The card, flash |

(The supervisor keeps root: removal needs it. It parses nothing from outside.)

### 3.2 Order of work

1. **RAM lock** `/tmp_wbshd/al.lock`, `O_EXCL`. It exists: a second gate is here, so the claim is broken: **remove** (Rule D).
2. Proceed only if `im.elf` is pid 514 with parent 1 (a snapshot start). Otherwise do nothing, count nothing, end.
3. Wait until `nflasha10` is mounted at `/etc` and Sony's check has ended. Not mounted means wait; it is never a doubt.
4. **Rule B:** `try.1` and `try.2` both there, or an error other than "absent": **remove**.
5. **Rule A**, once the card driver's node exists and a few seconds have passed: no card in any slot and `nocard` there: **remove**. No card, no `nocard`: create it; nothing is applied. A card: delete `nocard`.
6. `/version.txt` must be the build's. Else nothing is applied.
7. Parser: find `ALANTERN.BIN` on the card's partition node, read-only, `O_DIRECT`, a torn read tried again; check it; pass the plan through the pipe. The plan is kept in RAM. **The card is not read again in this session.**
8. **Try note** (`try.1`, or `try.2` if `try.1` is there; `O_EXCL`; a failure is a doubt: **remove**), immediately before the first write.
9. Applier: the operation lists, with an undo journal.
10. When the same `im.elf` has stayed up 60 seconds awake: delete the try notes. (The clock used stands still during suspend, so switching off within the minute costs nothing and the rule stays whole.)
11. At every wake: if `/etc/ld.so.preload` or the core's files are gone, end. Rule A again (a card present resets the count). For the parts the switch undoes (AL9): try note, apply, clear, as above. **If the coprocessor side cannot be put on again, the main side is undone from the journal**: the camera is not left half changed. No card reading and only short waits here, so the gate cannot hold up a switch-off.

**Removal** (supervisor): unlink `/etc/ld.so.preload`. Then the core's own files by their fixed names, then the two folders.

## 4. Rule by rule

| Rule | Met by |
|---|---|
| §1 list | The gate's whole list of system calls and every path are constants of the build: checked by disassembly at build time and by the trace test. Flash writes: the three counter files, and removal. |
| §2 table | No shell, no camera tool is started, nothing is mounted, no block device is opened for writing. See section 6 for `/dev/mem` and "more than one helper". |
| A | `nocard`; judged only when the card driver is up; a card with no valid bundle never counts; a card at any power-on resets. |
| B | Try notes before the first write of every apply; cleared after 60 awake seconds of the same `im.elf`. |
| C | Any counter doubt removes. |
| D | One claim that only one program can win; a second, independent lock in the gate, so a broken claim removes at the second start. No clocks, no counts. |
| E | The hook only tries the claim; the gate reads B and A before the card. |
| §4 | Changed by the owner's decision (section 0). Still true: the card is never a path or an argument; nothing is exec'd by a name from it. |
| §5 | Section 8. |

## 5. What "cannot write the dangerous areas" means here

| Part | Guarantee | By what |
|---|---|---|
| Hook, gate, supervisor | No code path to a flash device, a tool, a mount or the boot settings | Construction; disassembly; trace test |
| Parser | A fault in it has one read-only descriptor and a pipe | The kernel (not root, no new files) |
| Applier | Reaches only the windows it was given | The kernel, the same way; the windows are compiled in |
| Data-only module | Writes only non-executable memory in those windows | The interpreter |
| **Code module** | **None.** Code in `im.elf` runs as root with every device `im.elf` has open; code in the codec or coprocessor has that processor's reach. | Signature; the write-set the app shows; checks when the package is made; Rule B |

The core cannot; a code module is trusted. The danger this design is built against is a fault or a wrong
card, not an owner who means harm.

## 6. The rules as changed for this design

The owner accepted these on 2026-12-05 and they are in `publish/loader_rules/CLAUDE.md` and `AGENTS.md` (section 7 there):

1. Sections 1, 4: memory is written by one interpreter from signed operation lists, in place of step libraries pinned by SHA-256 and a compiled list of plans.
2. Section 2: `/dev/mem`, as fixed windows compiled into the core.
3. Section 1: three counter files (Rule B needs two, Rule A one).
4. Section 2: one helper program per boot, in a fixed number of processes.

**Not allowed, and not asked yet:** a signed worker program and its writes to the card; code on the coprocessor. The core
refuses both.

Everything else binds as before: Rules A to E, the removal, all of section 5 (emulation in full on the exact files, storm test,
broken-claim test, power-on sequences, trace test, RAM-only first, the owner's go-ahead for each install) and section 6.

## 7. Bringing code in

| Where | How | Today |
|---|---|---|
| Codec cores (the MIPS hello world) | `LOAD` into the program area; the clock-on and release steps as `WRITE` / `WAIT`; the shadow copy patched so av-cam's own re-copy keeps it | Ran on the camera from inside `im.elf` (AL12); from outside: to show |
| `im.elf` | `INJECT`: the core's own stub at a guarded place and one guarded pointer; the stub maps memory, takes the checked image from the RAM disk, relocates it, starts it, as `c2ref.c` does | `c2ref` ran on the camera from a kit library (AL13) |
| A program beside `im.elf` (a worker) | `START_WORKER`: a static program from the RAM disk | FX3 worker has two open faults; no A7 IV worker; rule change 5 |
| Coprocessor code | The space is in the format; switched off in the core | Emulated only (`modding\EXEC_PAGES_ROUTE.md`) |

## 8. Tests before anything is installed (§5 of the rules)

- PC: unit tests and fuzzing of the card reader, the container check and the interpreter (the same C, built for the PC). Every open-gate design made into a module must leave the same bytes as the kit's own emulator (`helper\emu_built.py`).
- qemu, with the camera's own loader, shell and `fserr.sh`: the storm test ends with one gate; the broken-claim build ends removed at the second start; the power-on sequences (no card twice; no card, card, no card; a card without the file; a plan that kills `im.elf` twice; a damaged counter; a battery put in with the switch off); the trace of every file opened for writing, every delete, rename, mount and program start.
- Static: the gate's system calls and strings; the hook's size.
- Camera: the read-only probes; then the gate from the RAM disk, started over USB; then the observer build.

## 9. Not known yet

| Id | Open | How to settle |
|---|---|---|
| U1 | Does `fserr.sh` run at every snapshot start (AL4)? What does a battery put in with the switch off, or USB charging, start? | Observer build (M3) |
| U2 | May a program be run from `/tmp_wbshd`? | **Files say yes:** `init2` line 50 mounts it with `mount -t tmpfs none /tmp_wbshd`, no `noexec` (the `fstab` lines with `noexec` are commented out). Not seen on a camera: a read-only probe. |
| U3 | A process of ours across the power switch | Probe |
| U4 | Card nodes per slot and kind; reading them beside Sony's reader; when they are ready | Probe |
| U5 | Writes through `/proc/514/mem` and coprocessor transfers from outside `im.elf`; the same after giving up root | Probe (RAM only) |
| U6 | What writes a new snapshot (off factor `0x99`)? A gate must never be frozen into one. | **Partly known (F511):** `im.elf` writes one only when the off command before carried factor `0x99`; the user's own ways of switching off (factors 7, 10, 11, 12) never do; a service command can set the factor. Open: whether `appFw.so` ever sends `0x99`. |
| U7 | The hook is mapped from `/etc` in every running program that loaded it: what that does to Sony's unmount-and-repair | qemu with the real scripts |
| U8 | The FAT driver when power goes during a counter create or delete | A FAT image on the PC with cuts |

## 10. Milestones

| | What | Flash |
|---|---|---|
| M0 | Offline: Sony's `fserr.sh`, `du`, `busybox` under the hook in qemu (U7); U6; U2 from existing results. Then the read-only probes U3-U5 over USB. | No |
| M1 | `tools\alb.py` (build, sign, inspect, verify, design-to-module); the container; parser, check and interpreter built for the PC; fuzzing; open-gate modules against the kit's emulator | No |
| M2 | The gate from the RAM disk, started over USB, reading the real card: open gate | No |
| M3 | The rules tests in qemu. Then, on the owner's go-ahead, the **observer build**: the core with every memory write compiled out, logging what each kind of start does | Yes |
| M4 | The full core, on a go-ahead of its own | Yes |
| M5 | The codec hello world from the card; `INJECT`; a worker program | No new flash |
| M6 | The Windows app; a second body | |

## 11. The PC side, made for the later app

- `tools\alb.py`: a library and a command line. Same input, same bytes out. Writes the file in one piece.
- `.almod`: one module, project-signed, with its parameter choices described the way `desktop\kit_options.json` describes a kit's (actions, choices, boxes), so the app's screens come from the module.
- The per-camera key is made at install and kept by the app; it can be saved elsewhere. A lost key: install again over USB with a new one. Removal never needs a key.
- **"What will the camera do with this card?"** The app runs the camera's own reader and gate (the same binary, under qemu) on the card and shows: accepted or not and why, each module, its class and write-set.
- The app chooses the core by body and firmware from a list: that is how one loader design serves every body.
- An older bundle put back on the card: the rules leave no place on flash for a number, so the app keeps the sequence; the core holds a lowest format and a list of refused bundle ids.

## 12. What already exists and is used

Under `camera_tests\CT6_memory_read_check\`:
`helper_fx2\sdboot\fx2boot_sys.h` (system calls, SHA-256) · `fx2hook.c` (claim, double start) ·
`fx2boot_ctl.c` (`place()`, install, uninstall, status) · `fx2boot_put.c` (pieces to the RAM disk) ·
`fx2cp.c` and `emu\emu_fx2cp_diff.py` (coprocessor from outside `im.elf`) · `fx2boot_mp_gen.c` (apply from
outside) · `build_fx2boot.py` (zig build, ELF checks, pins) · `emu\emu_fx2boot.py`, `emu\storm_emu.py` ·
`helper\readcheck.c` (the site loops the interpreter must equal) · `helper\gen_expected.py` · `helper\emu_built.py`.

Elsewhere: `camera_tests\CT10_c2_bench\c2ref\c2ref.c` · `modding\vcd_hello\` · `build\wbi_walk.py` ·
`build\m4_difftest.sh` · `publish\desktop\`.

To read, not to copy: another project's site interpreter (`native/open-gate/og_reconcile.c` of the
sony-a7m4-custom-firmware-open-gate project).

New, with nothing to build on: Ed25519 without a library; the read-only FAT32 / exFAT reader.

## 13. Milestone M0, the offline part: done 2026-12-05 (emulation only)

Built by `build_alcore.py` (zig, as the FX2 loader's build): `out\alhook.so` (6,544 bytes), `out\algate` (1,944 bytes; **a stand-in**
from `core\algate_m0.c`: it takes the RAM lock and writes one log line; it holds no rule and is not a loader), `out\alhook_broken.so`
(test build: every program wins the claim).

The build reads these back from the built files and stops if they differ from its lists:

| File | System calls in it | Paths in it |
|---|---|---|
| `alhook.so` | clone, close, dup3, execve, exit_group, openat, read, sched_setscheduler, setsid, unlinkat, wait4, write | `/tmp_wbshd/al.claim`, `al.gate`, `al.log`; `/etc/alboot/algate`; `/dev/null` |
| `algate` (stand-in) | close, exit_group, getpid, openat, write | `/tmp_wbshd/al.lock`, `al.log` |

The hook needs no library and imports nothing; the gate has no interpreter line and no dynamic section.

`emu\emu_m0_hook.py` (WSL, qemu-aarch64, the A7 IV 6.02 loader, C library, busybox, `du` and `fserr.sh`, unchanged): **20 checks, all
pass** (`emu\RESULT_emu_m0_hook.txt`).

| | Shown in emulation |
|---|---|
| Sony's check as the first program after a battery pull | Its result with the hook installed equals the result without, for a sound partition and for one with lost clusters. One gate starts, from the RAM disk; flash is untouched. |
| The same battery session | 61 more program starts: no second gate. |
| A race | 60 programs started at once after a battery pull: one gate. |
| The claim broken on purpose | 21 program starts gave 21 gate starts: one more start per start, and none of those caused another (the gate is static). One gate held the lock; 20 found it taken, which is where the real gate removes the loader. No gate left running. |
| Refusals | A gate on flash with one bit changed, or no gate: nothing started, one log line. A missing hook file: the camera's loader goes on without it. |
| **Hazard, as on the FX2** | **A hook file cut short is not ignored: the program started is killed.** Hence: one cluster, written once at install under another name, never rewritten. |
| The load line deleted | The next start is a stock one, with the loader's other files still in place. |

What `fserr.sh` does, read from the script: it adds the clusters `du` counts under `/tmp` to the free count and compares with the
partition's total; any cluster that belongs to no file ends it with 1, and `im.elf` then unmounts the partition and runs `dosfsck`.
The loader's files are ordinary files and are counted; empty counter files hold no cluster.

Not covered by this: that the script runs at a resume on a camera (U1); the unmount and repair with the hook mapped (U7); anything
of rules A to E, the card, the signature or the interpreter, none of which is built.

## 14. Milestone M1, first slice: the bundle tool and the camera-side check. Done 2026-12-05 (PC only)

| File | What |
|---|---|
| `core\alb_format.h` | The layout, limits and the 25 reasons. |
| `core\alb.c`, `alb.h` | The camera-side check: no library, no system call, no allocation. Signature first, then the index, then this camera's modules. |
| `core\ed25519.c`, `ed25519.h` | Checking an Ed25519 signature, and SHA-512. Curve arithmetic after TweetNaCl (public domain), plus one check: the signature's second half must be below the group order. |
| `core\al_types.h`, `al_sha256.h` | Split out of `al_sys.h` so the same code builds for the PC. The hook and the stand-in gate rebuilt byte for byte the same. |
| `tools\alb.py` | `keygen`, `pub`, `build`, `inspect`, `check`. Needs only Python. Ed25519 by the reference arithmetic of RFC 8032. It holds the camera's check a second time, written apart from the C on purpose. |
| `tests\test_alb.py`, `albcheck_main.c` | The tests below. `tests\RESULT_test_alb.txt`. |

`tests\test_alb.py`: **66 checks, all pass** (with the format tag of section 15 in). The C is built for this PC, in WSL with the address and undefined-behaviour sanitizers (each
file placed against a page that may not be read), and for the camera's processor (run under qemu); and once with no library at all,
which proves the check needs nothing from one.

| | Shown |
|---|---|
| Numbers | 45 numbers and the 26 answers are the same in `alb.py` and `alb_format.h`. |
| SHA-512 | 305 messages, every length 0 to 299 and up to 100,000 bytes, equal Python's. (The first run found a padding fault at lengths 112 to 119 modulo 128; fixed.) |
| Ed25519 | RFC 8032 test vectors 1 to 3; pycryptodomex makes the same keys and signatures as `alb.py`; the C check accepts 150 signatures and refuses 1,284 changed ones: every single bit of a signature, a key and a message, and the signature's second form. |
| Sound bundles | The same source gives the same bytes; the C check and `alb.py`'s accept them, also on the camera's processor under qemu. |
| Every reason | 38 damaged or unfit bundles, at least one for each of the 25 reasons: the C check and `alb.py`'s give that reason. |
| Random damage | 4,000 damaged files, half of them with hashes and signature made good again so the damage reaches the inner checks: the C check and `alb.py`'s agree on every one, under the sanitizers too; a tenth of them again on the camera's processor. No damaged file that was not signed again is accepted. (The first full run found one that was: a changed byte inside a module meant for another body. The check now hashes every module, so any damage anywhere is "no file".) |

What a signed damage can still be: a sound bundle (another version number, another address inside the write-set). That is as it
must be: the signature is the owner's word, and the check holds the owner's bundle to the format and to what the core permits.

**The policy in these tests is a test policy** (`tests\policy_test.h`): the windows of the real A7 IV core are not fixed yet.

Not built: the interpreter and the spaces, design-to-module, the card reader, rules A to E, the real gate. Next slice: the
interpreter against the kit's emulator, and `design-to-module` for the open-gate designs.

## 15. Tampering (added 2026-12-05 on the owner's word)

**What cannot be had.** Nothing on the camera checks what is installed on it: the boot ROM verifies nothing, and whoever has the
camera on USB can write `/etc`. So a modified loader cannot be *prevented*, and any check a loader makes of itself can be taken out
by the person who modified it. What can be had: a user can *find out* whether a loader is ours and unchanged.

**What is deliberately not done.** No obfuscation, no encrypted code or tables, nothing that "only runs when intact", no
anti-debugging. The loader's promise is that anyone can take the built file apart and read every system call and path in it
(section 13 does exactly that at every build). Hiding how it works would give that up, and each such trick is one more way to fail
at power-on. Nothing is hidden in the built files that is not in the source: builds stay reproducible.

### For the user's trust

| | What | State |
|---|---|---|
| T1 | **A release key**, the project's, kept offline. It signs a release list: build name, and size and SHA-256 of every core file and module package. The app installs a core only if the list verifies and the files match it (a developer mode can install others, with a plain warning). | Designed |
| T2 | **"Verify my camera"** in the app: read the installed files back over USB, compare with the signed list, say "ArcaneLantern Boot build X, unchanged" or what differs. For a camera bought used, or one another tool has touched. | Designed (the FX2 kit's status step reads files back the same way) |
| T3 | **The pieces hold each other.** The hook holds the gate's size and SHA-256 and starts nothing else (built, section 13). The gate will verify the signed release list, which pins the hook. A mismatch means the loader does nothing at this power-on; it never stops the camera. Against mixed-up installs and casual changes, not against someone who rebuilds both. | Hook side built; gate side with the real gate |
| T4 | **Reproducible builds.** The same source gives the same bytes (the hook and stand-in gate did, across a refactoring, section 14). Anyone can build from the published source and compare with what the app installs. | In place for what is built |
| T5 | **A signed list of withdrawn builds and bundles** that the app fetches; the core already has a place for refused bundle ids (section 11). | Designed |

### The format tag

32 bytes of the format go into every bundle signature and every key id (domain separation): a signature made for this format
is good for nothing else, and a key id says which format it belongs to. The camera-side check and the PC tool hold the same
value. It is **built and tested** (section 14). Its value was **set on 2026-12-13** (section 22), in place of the stand-in used
until then; bundles made with the stand-in no longer verify.

**Rules of the loader that this section must not weaken:** a failed check of any kind makes the loader do nothing (or, for the
counters of rules A to C, remove itself); it never makes it try something else. No key that can sign is ever on a camera.

## 16. The RAM-only test T1: built and emulated 2026-12-06 (session AL2). T1 AND T1.1 RAN ON THE A7 IV (16.1, 16.2)

The loader rules ask for this before any install: "the loader's plan is run from the RAM disk, started over USB, on a real camera".
The owner asked for it with four menus in the bundle. **Nothing is installed by it and nothing on flash is
written; a cold boot removes everything.**

### What was built

| File | What |
|---|---|
| `core\fatro.c` | The card reader: one file out of the root folder of a FAT32 or exFAT volume, straight from the blocks, read-only; a bare volume or the first partition of an MBR or GPT. |
| `core\appmem.c` | The space APP: the camera application's memory from another process, placed by its list of mappings and its own ELF headers. |
| `core\interp.c` | The interpreter: look first and write nothing; then write, read back, note; put everything back if a write fails. |
| `core\algate.c` | The gate, test build T1: lock, the application check (process 514, `im.elf`, parent 1), try notes, firmware, key, card, bundle check, apply, 60 seconds, clear. One static program, 37,200 bytes. |
| `core\al_start.c` | The kit library that starts it (the way of CT11's launcher, which ran on the A7 IV): it lends two empty mappings inside the application (64 KB read+execute, 16 KB read+write), writes the gate and the key to the RAM disk, starts the gate as a child of init. 44,376 bytes with the gate inside. |
| `core\policy_a7iv_602.h` | What this core permits: the space APP in `appFw.so` and the two slots; where `appFw.so`'s program code is. |
| `tools\pb2mod.py`, `tools\menu_bundle.py` | The kit's menu designs (its own tables) as bundle modules. |
| `build_al.py` | Builds gate and starter and reads their system calls and paths back out of the built files. |
| `camera_tests\CT13_loader_ram\al_run.py` | The runner: two kit steps and the starter in one USB connection; `--fetch` for the gate's report. On CT11's runner. |

**How code gets into the application in T1.** Three of the four menus are code blocks. The kit's libraries map two new pages inside
`im.elf` for each; from outside that cannot be done. In T1 the starter lends the pages (it is inside `im.elf` anyway, to start the
gate) and the gate fills them from the bundle. **The installed loader has no starter: its own way of getting pages inside the
application is still to be built** (section 7, `INJECT`). `appFw.so` has 1,449 bytes of free executable space after its code,
enough for a small stub and no more.

**The gate's reach, read back from the built file by `build_al.py`:** it writes `/tmp_wbshd/readcheck_result.txt`, `al_result.tmp`,
`al.lock` and the two try notes; it reads `/version.txt`, the key and the slots file, `/proc/514/{comm,stat,maps}`, the card nodes of
`/dev`; it reads and writes `/proc/514/mem`. System calls: openat, close, read, write, pread64, pwrite64, lseek, mmap, getdents64,
unlinkat, renameat, faccessat, nanosleep, clock_gettime, geteuid, getpid, getppid, exit_group. No exec, no clone, no mount, no ioctl.

### What T1 is not

Started over USB, not at power-on; no hook, nothing on flash, no self-removal (the gate says where the installed loader would
remove itself); one process, not three; it does not stay or re-apply after the power switch; the space APP only. The two steps the
menus need first (`dmmwb4688_v1`, coprocessor memory; `lcdcycle_v7`) are sent as kit libraries: the loader has no coprocessor
space yet.

### Tests (all on the PC; `RESULT_*.txt` beside each)

| Test | Result | What it shows |
|---|---|---|
| `tests\test_fatro.py` | 11 checks pass | 55 cards whose files the **Linux kernel's own drivers** wrote (FAT32 with 512-byte and 4 KB clusters; exFAT with 4 KB and 32 KB clusters and 4096-byte sectors; the file deep in a long folder at every position of a sector, and in pieces on full cards): the reader returns byte for byte what the kernel reads. Behind an MBR and a GPT too. 10,500 spoilt cards: it always ends with an answer, under the sanitizers, never reading outside the card. |
| `tests\test_interp.py` | 62 checks pass | For Big 6, De-Squeeze v5 and v7, Open Gate (NTSC and PAL), the Picture Profile block and rows: the **kit's real level-37 library** runs in the kit's emulation, the loader's interpreter runs on the same memory with a bundle made from the same design, and the two memories are **the same byte for byte**. A second run writes nothing; a spoilt site, a broken guard, a missing map key are refused with nothing written; a write failing anywhere is put back to the byte. |
| `tests\test_alb.py` | 66 checks pass | As section 14, with the two new record kinds in the format. Their damaged forms are not yet among its 38 cases. |
| `emu\emu_t1.py` | 23 checks pass (the files of `out\t1`); 25 pass on the test kit's own final files (`--kit`: two more checks tie the run to the kit's bundle and files) | The gate and the starter, the built files, under qemu; a stand-in application holding the real `appFw.so`; cards as block devices written by the kernel. The gate finds the card, reads `ALANTERN.BIN` O_DIRECT from exFAT and FAT32, checks it, applies all five modules; **the memory it leaves equals the reference byte for byte**; notes cleared after 60 s. Refused with the memory untouched: a second gate, another key, no file, no card, two notes, another firmware. |
| `al_run.py --selftest` | passes | The session and the fetch on the runner's simulated camera. |

**Not emulated:** the starter's clone with `CLONE_PARENT` (qemu's user mode refuses it; the same instructions ran on the A7 IV in
CT11). qemu also hides the execute permission of its guest's mappings, so the whole bundle is applied to a stand-in that is a
program of the PC, and only Big 6 to the one that loads the real starter.

### What the first camera run settles

U4: which block devices the cards are in Mass Storage mode and whether they can be read beside Sony's reader (seen in `/dev` on the
camera so far: `mmca`, `mmca1`, `nvme0n1`, `nvme0n1p1`). U5: whether another process may write the application's memory through
`/proc/514/mem`. If either fails the gate says so and applies nothing.

### 16.1 The first camera run (2026-12-06) and T1.1

**T1 ran on the owner's A7 IV (6.02), twice.** The starter's result both times: parent 1, the gate's 37,200 bytes checked, the two
slots lent, `start SPAWNED` (gate pids 983 and 1025). On the second run the owner saw the menu items and chose Open Gate 4K, which
applied. So, by what the camera showed: the gate read `ALANTERN.BIN` from the card in Mass Storage mode beside Sony's reader (U4),
the bundle passed its check on the camera, and a process outside the application wrote its memory through `/proc/514/mem` (U5).
**No report of the gate was read**: both times the camera restarted when the USB cable was plugged in again and Mass Storage
chosen, and a restart empties the RAM disk. Which block device the card is, is therefore still not written down.

| | When | Gate still running? |
|---|---|---|
| Restart 1 | Within 40 s of the start; the menus not used (the fetch 51 s after the run began met a camera already restarted) | Yes (it watches 60 s) |
| Restart 2 | After the menus were looked at and Open Gate 4K chosen; 1 to 2 minutes after the start | Not known |

**The fault.** The gate is started by clone + execve from inside the camera application. A program started so is born with a copy
of every descriptor the application has open and not marked close-on-exec, in the application's session, with its signal mask
and scheduling class. T1's gate kept all of it for its 60 seconds. CT11's worker, whose start T1 copied, begins with `setsid` and
closing what it inherited; the plan of section 3 says the same of the hook's child ("closes every descriptor, setsid"); T1's gate
left it out, and the emulation could not see it: its stand-in held nothing a program could inherit. A process that keeps copies
of the application's USB and card descriptors while the application sets Mass Storage up again fits restart 1. **It is the likely
cause, not a proven one**: nothing was read from the camera about why it restarted.

**T1.1 (build id in `build_al.py`; gate 38,288 bytes).** The gate's first act, before the lock, is `stand_apart()`: a session of
its own, SIGHUP and SIGPIPE ignored, no signal blocked, the ordinary scheduling class, and every descriptor closed (0 to 1023,
then whatever `/proc/self/fd` still lists). Its report says how many it closed and what the scheduling class was. Five system
calls joined the gate's list for this (setsid, rt_sigaction, rt_sigprocmask, sched_getscheduler, sched_setscheduler) and one path
(`/proc/self/fd`); `build_al.py` holds the new lists. The bundles are unchanged byte for byte.

**The emulation now covers it.** The native stand-in holds six descriptors of its own when it starts the gate (three files, a
pipe, one numbered 3000) and has two signals blocked; while the gate is in its 60 seconds the test reads `/proc/<gate>/fd`, its
session and its blocked signals from outside. `emu_t1.py`: 29 checks pass on the test kit's files, four of them new.
A control beside it (`tests\control_inherit.sh`, `RESULT_control_inherit.txt`): the T1 gate that ran on the camera, started
holding six descriptors, still holds all six three seconds later, in its starter's session; the T1.1 gate holds none.
What the application has open on the camera is not listed anywhere yet; its USB functions are character devices under
`/dev/usb` (`massstorage`, `sen`, `scsi`, `gadgetcore`, ... seen in a result of the same day), the kind of device a second
holder keeps in use. The gate's report line gives the count on the first run that is fetched.

**For the design (a rule from now on):** every process the loader starts from inside another program stands apart as its first
act, and every emulation's stand-in holds descriptors, so that a missing close is seen on the PC. The hook's child of the
installed loader is such a process.

**Open after this:** restart 2. If T1.1 stays up when USB is plugged in during the gate's minute but the camera restarts with
Open Gate 4K chosen and USB plugged in, that restart belongs to the chosen Open Gate state and USB, not to the loader's process.

### 16.2 T1.1 ran on the A7 IV (2026-12-06): the first report of the gate from a camera

One run (run `CT6_20261206T114036Z`), the report fetched three minutes later
(`...T114341Z_fetch_alstart_t1\readcheck_result.txt`, 1,335 bytes, whole, this build's id in its first line):

    gate pid 1153, parent 1
    standing apart: session of its own 1153, scheduling class was 0, descriptors inherited and closed: 49
    lock taken
    camera application: process 514, im.elf, parent 1
    try notes there: 0
    firmware 30181_18.2026041801
    slots: code 0x7fa21b5000 + 0x10000, data 0x7fa21b1000 + 0x4000
    card nodes in /dev: 4
    card nvme0n1p1: exFAT, ALANTERN.BIN there, 118784 bytes: read
    bundle check: 0 = sound, and for this camera
    mappings read: 1059 (0)
    try note taken (before the first write)
    module 1 dsqmenu-v5: applied (to write 44, there already 0, other 0, written 44)
    module 2 ogmenu-v5: applied (to write 13, there already 0, other 0, written 13)
    module 3 ppitems-blk-v2: applied (to write 7, there already 0, other 0, written 7)
    module 4 ppitems-v2: applied (to write 9, there already 1, other 0, written 9)
    module 5 big6-v1: applied (to write 3, there already 0, other 0, written 3)
    applied 5, there already 0, of 5
    the camera application stayed up 60 seconds: try notes cleared
    END: every module of the bundle is applied

What it settles:

| | |
|---|---|
| **The restart on plugging USB in again** | Did not happen: the camera was plugged in again, Mass Storage chosen, and the report was still on the RAM disk. With T1 it restarted both times. Whether the cable went back in during the gate's 60 seconds, as the steps ask, is not in the records. |
| **What T1's gate had been holding** | **49 descriptors of the camera application**, now closed in the gate's first act. The cause of T1's restart is still an inference (nothing was read about the restart itself), but the one change made is this one and the restart is gone. |
| **U4, the card** | Four card nodes in `/dev` in Mass Storage mode; the bundle was read from **`nvme0n1p1`** (the CFexpress card's partition), exFAT, O_DIRECT, read-only, beside Sony's own reader. An SD card (`mmca1`) has not been read on a camera yet. |
| **U5, the application's memory** | 1,059 mappings read and placed; 76 writes through `/proc/514/mem` from a process outside the application, each read back; nothing found in an unexpected state (`other 0` everywhere). |
| **The crash rule** | Try note taken before the first write, cleared after 60 seconds with the same application up. |
| **Scheduling class** | 0 (ordinary): the thread that loads a kit library is not a real-time one. |

`there already 1` in module 4 is its check that module 3's block is in place (a record with the check flag), not a write found done.

**Still open:** T1's second restart came with Open Gate 4K chosen and USB plugged in after that; whether that still happens with
T1.1 is the owner's to say (step f of the launcher). An SD card in place of the CFexpress card. The PAL bundle on a camera.

### 16.3 T1.2: one bundle for NTSC and PAL (built and emulated 2026-12-06; the owner reports it tested 2026-12-09)

**2026-12-09, owner's report:** the NTSC/PAL split test was done: ALANTERN.BIN needs no split (the bundle's WHEN records
pick the state on the camera); only temporary RAM patching over USB needs the user's NTSC/PAL answer. No run record
was written here; the owner's words were "afaik".

The owner asked whether the two bundles were still needed. Only the Open Gate menu differs between them (its sensor states are
built for one setting). The format now has a record for it, `WHEN` (core API 2), and `ALANTERN.BIN` holds both Open Gate menus as a
choice: each starts with a `WHEN` on the place where the camera application keeps its NTSC/PAL Selector.

**The place** (`build/find_ntsc_pal_a7iv.py`, `evidence/menu/ntsc_pal_selector_a7iv_602.json`; static and emulated, NOT read on
a camera): the exclusion manager's state table (`appFw.so` `0x7fac268`, 24 bytes per parameter, in its zero-filled data) has
parameter 124, `PRM_setting_ntsc_pal_selector` (model setting `0x1109`), at `0x7face08`. Its first three words are the parameter's
number, the model's value and the rules' value. The firmware's own `init` and `run_exclusion`, run in Unicorn with the model's
value set, leave `124, 4898, 4898` for NTSC and `124, 4899, 4899` for PAL (value names from the manager's tables). Twelve bytes are
compared, so a wrong place (or a table the camera has not filled) skips both menus rather than picking one: the first word is the
entry's own number. A second place, the setting's model variable, was found too (`0x8003548`, by the pointer table that DSQMENU_V1.md
used); that method agrees with the menu tables on 711 of 801 settings, and its value encoding is not known, so it is not used.

**What changed:** `alb_format.h` (`ALB_OP_WHEN`, `ALB_MAX_WHEN` 64, `ALB_MAX_CHOICE` 255, answer `ALB_E_CHOICE`), `alb.c` (the
record's rules; the choice check), `interp.c` (a WHEN that does not hold returns `AL_SKIPPED` before anything else is read; the
report shows the place's bytes), `algate.c` (goes on after a skip; one line per choice saying which module was the one), the policy
(core API 2), `tools/alb.py` (writer and second checker), `tools/menu_bundle.py` (a choice is a tuple of (design, state); the
designs of one choice share their code and data pages, since only one is ever written; `NTSC_PAL_PLACE`, `STATES`).

**Tests (PC only):** `tests/test_alb.py` 82/82 (a sound bundle with a choice; 16 new damaged forms: the three choice faults,
the WHEN record's rules, and the damaged PTR and TREE forms that section 16 said were missing; the random damage now also on the
choice bundle). `tests/test_interp.py` 76/76 (new: one bundle with both menus on the kit's model of a camera set to NTSC applies
`ogmenu_v5` and skips the other, and the memory is what the kit's own `ogmenu_v5` library leaves, byte for byte; the same for PAL
with `ogmenu_pal_v5`; the entry unset, PRM_ALL, model and rules disagreeing, another parameter's number: both skipped, nothing
written; the same WHEN bytes twice: refused). `emu/emu_t1.py` 32/32 on the test kit's files: the stand-in holds the entry; the same card
on a stand-in set to NTSC and on one set to PAL; each memory equals its reference byte for byte, and the two differ.

**The first camera run settles** whether the place holds what the emulation says. If not, the report shows the twelve bytes and
says that no Open Gate menu was applied; the other modules are applied as before.

**Camera run of T1.2 (2026-12-06).** T1.2 ran on the A7 IV (run `CT6_20261206T122626Z`, report `...T122719Z_fetch_alstart_t1`). The gate closed 50 inherited descriptors, found 2 card nodes, read `ALANTERN.BIN` (176,128 bytes) from `nvme0n1p1`, the bundle was sound (6 modules), then **stopped at module 1 (dsqmenu-v5) with nothing written**: 28 places already held their new bytes, 12 held neither old nor new, 8 guards did not hold. The camera had not been cold booted since the T1.1 run: its menus were still in memory, with their pointers into T1.1's slots, and this run's starter lent new slots at other addresses. That is the refusal the interpreter is made for (a place in another state than both old and new: nothing written). **So the NTSC/PAL choice did not run on the camera**: the menus seen afterwards were T1.1's. To test it: cold boot (battery out 10 s), then the run.

## 17. Milestone M3: the observer build version 1.0, the first loader for flash. Built and emulated 2026-12-07; INSTALLED and both removals RAN (17.1)

The owner asked (2026-12-07) to go on to a loader that is written to flash and starts by itself, and to test whether it removes
itself under the rules. Plan approved the same day (plan file of the session). **version 1.0 is the real hook and the real rules, with every
memory write compiled out**: the only sensible first install, as the menus' code needs pages inside `im.elf` and the installed
loader's own way to get them (`INJECT`) is not built.

### What was built (`loader\build_o1.py`; kit `loader\out\o1` for the emulation key; the camera's kit is built with the camera's key)

| File | What |
|---|---|
| `core\al_probe.c` -> `libJit_alprobe_v1.so` (9,376 B) | Step 0: a READ-ONLY kit library: `/dev`, `/sys/class/block`, `/proc/partitions`, `/proc/devices`, mounts, `statfs(/etc)`, each card node's size and first sector. **Ran twice on the owner's A7 IV.** |
| `core\alhook.c` -> `alhook.so` (6,552 B) | The M0 hook, **source unchanged** (checked against the M0 pins), built against this gate's size and SHA-256 |
| `core\algate_o1.c` -> `algate_o1` (35,008 B, static) | The observer gate: its own source (the RAM-only gate `algate.c`, camera-proven, is left as it was; the parts taken from it are marked). Section 3.2's order, rules A to D, two-phase removal. No `pwrite64`, no `execve`, no `clone`, no `/proc/514/mem`, no `/dev/mem` (read back from the built file) |
| `core\al_install.c` -> `libJit_alinst_o1.so` (50,272 B), `_aluninst_o1` (4,440 B), `_alstat_o1` (7,920 B) | Install / uninstall / status over USB, from the FX2 installer's `place()` |
| `o1_markers.json` -> `core\o1_markers.h` | The card-driver markers |
| `camera_tests\CT14_loader_flash\o1_run.py` | The runner (`--probe`, `--status`, `--install --writes-flash`, `--uninstall --writes-flash`, `--selftest`) |

**The gate, in order:**

1. Stands apart, as in T1.1: `chdir("/")`, and a hard end after 300 s (`setitimer`).
2. Takes the RAM lock. If it is already there: **removal** (Rule D).
3. Checks the camera application: process 514, `im.elf`, parent 1; notes its start time; lists every process (unknown U1).
4. Waits until no `fserr.sh` or `dosfsck` runs and `/etc` is mounted read-write, 5 s steady, up to 120 s. Otherwise it ends and counts
   nothing.
5. Opens `/etc/alboot/ctr` once and checks it is on `/etc`'s filesystem. Every counter step goes through that handle.
6. **Rule B**, and **Rule C** (a counter that is anything but absent or an empty file).
7. **Rule A**, judged only when a marker has been there 5 s (polled up to 90 s). A card is a node with a size whose first sector
   reads.
8. Checks `/version.txt`, reads and checks the bundle, and reports "would apply".
9. Takes Rule B's note, waits 60 awake seconds of the same `im.elf` (same pid and start time), then clears the notes.

**Removal:**

- Waits for Sony's check too.
- Phase 1: the load line. If it cannot be deleted, it stops.
- Phase 2: the counters (also when damaged into folders), `ctr` (also when damaged into a file), the gate, the key, and the hook
  last, once no process maps it (up to 120 s; otherwise it is left, inert).

**Install:**

- Refuses if a load line or `/etc/alboot` exists, if a claim or lock is in RAM, if this is not 6.02, if `/etc` is read-only, or if
  there is too little space (files + 16 clusters).
- Makes the claim first (no gate in that session), then the folders (`ctr` empty).
- Places the gate, the key and the hook, each `.new` → fsync → read back → rename; then hashes them all again.
- Places the load line LAST and reads it back.
- A failure part way deletes everything again, the load line first.

### Step 0 on the camera (2026-12-07): the card-driver markers

Two probes:

- run `CT6_20261206T135248Z`: CFexpress in slot 1, slot 2 empty.
- `...T135710Z...`: SD in slot 2, slot 1 empty.

| | CFexpress only | SD only |
|---|---|---|
| `/dev/mmca-char`, `mmcb-char`, `mmcc-char` (250:0-2) | there | there |
| `nvme0`, `/sys/class/nvme/nvme0` | there | absent |
| card block nodes | `nvme0n1`, `nvme0n1p1` (259:0/1) | `mmca`, `mmca1` (250:10/11) |
| `/etc` (`cnflasha10`) | 766 clusters of 16 KiB, **242 free**, read-write | the same |

**Markers:** the three SD driver nodes, which are there with or without an SD card (at 41 s uptime at the latest).

**Fault found by the first probe run:** the probe wrote the done line's number as the bytes before the line. The runner's rule is
where the number itself starts (+41). The data was whole. Fixed in the probe, the libraries, the gate and the emulation's check;
the second probe came back complete.

### Emulation `emu\emu_o1.py` + `emu_o1_inner.py`: **42/42 on the exact files of the camera's kit**

The result is the camera kit's `RESULT_emu_o1.txt`; the same build for the emulation key gave 40/42, both
failures in the test's own expectations.

**Setup:**

- Root in WSL, in its own mount and process namespace.
- The A7 IV's own `ld.so`, busybox, `du` and Sony's `fserr.sh`, under qemu-aarch64.
- `/etc` is a FAT12 image laid out as `nflasha10` (`loader\emu\fat12.py`: 16 KiB clusters, one FAT), mounted by the kernel at
  `/tmp` with `/etc` and `/var` bound to it, `sync,errors=remount-ro`.
- The card is a loop device. The camera application is a stand-in named `im.elf`, process 514, parent 1. `bootin.elf` is stood in
  by running `fserr.sh` for `/tmp` and `/log`.
- **The trace is taken by the kernel** (kprobes on `do_sys_openat2`, `do_unlinkat`, `do_rmdir`, `do_renameat2`, `do_mkdirat`,
  `path_mount`; exec and fork tracepoints; an instance filtered on the run's process tree by the kernel's own process number).
  qemu's own log does not survive a gate that closes every descriptor.
- The FAT driver is WSL's (6.18), not the camera's 4.9.

**What passed:**

- **Install by the real library:** byte for byte, the volume sound, no gate in that session, a second install refused, `fserr.sh`
  passes, status right.
- **Power-on sequences:**
  - a bundle card: one gate, note taken, then cleared after 60 s;
  - a card without the file: nothing counted;
  - no card, then a card: the count reset;
  - **no card twice: REMOVED**, load line first, volume sound, free space as before the install, next start stock;
  - no marker: Rule A not judged;
  - a marker 45 s late: judged then;
  - an unreadable node counts as no card;
  - **Rule B: REMOVED** at the third start, before the card is read;
  - **Rule C: REMOVED** for each of `ctr` missing, `ctr` a file, `try.1` a folder, `nocard` a folder, `try.1` not empty;
  - power switch inside the minute: no double count;
  - `/etc` read-only: nothing attempted, the loader stays, removed at the next read-write start;
  - Sony's repair running with `/etc` unmounted: the gate waits;
  - a restored claim: inert;
  - a restored lock: REMOVED (Rule D).
- **Storm:** 60 programs, exactly ONE gate (kernel exec events).
- **Broken claim:** 24 gates; the load line deleted; none left running.
- **Hook still mapped at removal:** the load line goes, the hook is left inert, no cluster is lost; the USB uninstall takes the rest.
- **The trace:** 10,739 calls; every create, write-open, delete, rename, mkdir, mount and exec of the hook and the gate is one §1
  permits.
- **Power cuts:** all 88 torn states of the 16 writes (every changed sector of the FAT and the folders on its own; file data as one
  unit). **In none does a load line lead to a hook that is there but not whole.** The counters (empty files) never leave a lost
  cluster.

**Faults the emulation found and that were fixed:**

- Removal and uninstall could not take a `ctr` damaged into a file, or a counter damaged into a folder, and so left `/etc/alboot`.

**Said plainly:**

- **A cut in the middle of deleting or creating any file with clusters can leave ONE lost cluster:** 1 of 4 torn states per removal
  step, and 2 of 8 per install write. That is FAT, not this loader: Sony's own deletions on this partition carry the same risk.
- `fserr.sh` then ends 1 at the next snapshot start, and `im.elf` runs `dosfsck -Y`, which frees it. **That repair path has never
  been seen on this body.**
- The window is milliseconds, once per install and once per removal.

**Not covered:**

- the camera's own kernel and FAT driver;
- which program really loads the hook at a start (U1);
- what a battery put in with the switch off, or USB charging, really starts;
- a process of ours across the power switch (U3);
- the snapshot (U6).

### 17.1 On the camera (2026-12-07): version 1.0 INSTALLED twice on the owner's word, and BOTH removals RAN

Full record: BUILD_LOG, 2026-12-07 "M3: version 1.0 INSTALLED". In short:

- **Self-start (U1):** the gate starts at about 22 s after a battery pull, from Sony's `fserr.sh /tmp` (`busybox sh` + `du`).
- **Rule A** counted, was reset by a card, and **REMOVED the loader** at the second no-card start: the load line first, then the
  rest; 242 free clusters, the same as before the install.
- **Rule B REMOVED the loader** at the third start, before the card is read, with no lost cluster.
- **The power switch** is a suspend: no new gate, nothing counted.
- **Finding:** a USB-charging start (switch off, cable in) runs a gate, which takes a try note and is cut within the minute. Two of
  those in a row would remove the loader by Rule B. This is fixed in version 1.1 (section 18).
- **Correction:** version 1.0 was installed with the DRAFT format tag, against my own note, and I did not
  flag it. The owner then decided (2026-12-07) that the draft tag stays for test installs on the owner's own camera with the test key.

## 18. Version 1.1: the installed loader APPLIES ALANTERN.BIN (INJECT) and knows a charging start. Built and emulated 2026-12-07; T2 RAN 2026-12-10 (18.2); INSTALLED 2026-12-10 (18.3)

The owner asked (2026-12-07): "build version 1.1, and include reading and loading ALANTERN.BIN fully so we can check that the mods work
with this version". The plan was approved the same day.

### The owner's decisions (2026-12-07)

1. **INJECT is accepted** as an amendment to the rules' sections 1 and 4. The loader's own stub runs once inside `im.elf`, makes two
   `mmap` calls there, and leaves its text in `im.elf`'s unused tail until the next battery pull.
2. **Reading `/proc/udm/upm_bootmode` is allowed** (rules, section 2). Nothing under `/proc/udm` is ever written.
3. **The DRAFT format tag stays for test installs** on the owner's own camera with the test key.

All three are in `publish\loader_rules\CLAUDE.md` = `AGENTS.md`, section 7 "Changes".

### INJECT (facts in `evidence\loader\inject_facts_a7iv_602.json`, from `build\inject_facts_a7iv.py`)

**The pointer:**

- `libMWF.so`'s `MonLib::fpUserFunc` (`+0x6ae10`) is 0 in stock, and nothing in 6.02 sets it.
- Sony's `MonExecUserFunc` (`+0x405bc`) calls it on thread `mwf_monitor_input` (128 calls, then a 300 ms sleep). It passes
  `argUserFunc` (`+0x6ae18`) in `w0` and stores the returned `w0` back into it.

**The stub, `core\inject_stub.S`** (184 bytes, no relocation):

- It runs at `im.elf` `0x408950`, in the zero executable tail `0x40894b-0x408c50`.
- Its status block is at `0x4197a0`, in the zero writable tail.
- At the first call it takes the status word and makes `mmap` 64 KiB r-x and 16 KiB rw-. It stores both addresses, sets status 2
  (or 3 on an error), clears the pointer if it still points at itself, and returns 0.
- Every later call returns at once.
- `tests\test_stub.py` runs Sony's real caller bytes against it under Unicorn, 128 calls: **12/12**. The cases include the disarm
  race, an `mmap` error, and a literal that names another word.

**The gate's side (`core\algate_o11.c`, `inject()`):**

1. **Guards.** Sony's caller bytes; the two GOT words; the pointer and `argUserFunc` both 0; the status block zero; the stub place
   zero; and both places inside `im.elf`'s own r-x / rw- mappings. Otherwise **nothing is written**.
2. Writes the stub (literal: the pointer's address) and reads it back.
3. Writes the pointer LAST.
4. Waits up to 10 s, then always clears the pointer.
5. **On timeout:**
   - a status still 0 is taken (1): the stub can then never run;
   - INJECT is refused;
   - the modules that need the slots are not applied; the others are.
6. **On success:** each slot is checked against the maps, as anonymous r-x of at least 64 KiB and rw- of at least 16 KiB.

Rule B's try note is taken BEFORE the first write.

### The charging start

- After Rules B and C, the gate reads `/proc/udm/upm_bootmode`.
- **Exactly `USB_CHARGE`** means it ends: nothing counted, nothing applied.
- Unreadable means a normal start.
- `im.elf`'s command line is logged; a whole-word `usbj` there also counts, but that line is frozen in the snapshot.

### Built (`loader\build_o11.py`, build id `0dab5471...`, kit `loader\out\o11` for the emulation key)

| File | What |
|---|---|
| `algate_o11` (54,512 B) | The installed gate: version 1.0's rules + charging check + bundle + INJECT + apply. Allow-listed calls and paths, read back from the built file |
| `algate_o11_ram` (51,616 B) | The same gate for **T2**, RAM-only: report and lock on the RAM disk, no flash path at all |
| `libJit_alstart_o11.so` | T2's starter (`al_start.c -DAL_NO_SLOTS`): it lends no slots and only starts the RAM gate |
| `libJit_alput_o11.so` + `libJit_alinst_o11.so` | The install, in ONE USB session: the gate is too big to travel with the hook (65,520 B limit), so `put` stages it on the RAM disk (read back), then `inst` checks its size and SHA-256 and places it |
| `_aluninst_o11`, `_alstat_o11`, the hook (M0 source, unchanged) | As version 1.0 |

**Runner and launchers:**

- `camera_tests\CT14_loader_flash\o1_run.py` 1.1 takes a version 1.1 kit (`o11_pins.json`); `--install` = put, then install.
- `CT13_loader_ram\al_run.py --t2`.
- The launchers: `loader_t2.cmd` ("T2, launcher 1.0") and `loader_flash_o11.cmd` ("version 1.1, launcher 1.0").

### Emulation (`emu\emu_o11.py` + `emu_o11_inner.py`, the stand-in `emu\fake_im2.c`)

The stand-in maps the real `im.elf`, `appFw.so` and `libMWF.so` at the camera's addresses. Its monitor thread polls the pointer and,
when the pointer is set, checks the stub's exact bytes and then does what the stub does. The stub's own run is `test_stub`'s.

**RESULT: 25/25 on the exact files of the camera's kit** (the camera kit's `RESULT_emu_o11.txt`; the stub the gate wrote
passes `test_stub` 12/12 again). T2 NTSC and PAL; a starved monitor (refused, Big 6 applied); the gate killed after the pointer (the stub still
runs once and clears it); charging (`USB_CHARGE`) and a normal start with the cable in (`NORM`); put + install; a power-on start through
the hook; Rules A and B removals; storm (one gate, one INJECT); broken claim; the kernel trace (1,481 calls, all section 1 permits);
84 torn power-cut states; memory byte for byte against the reference in three runs (only the stub and the status block changed in
im.elf; libMWF.so's pages unchanged).

**Also not covered:** the kit steps `dmmwb4688_v1` + `lcdcycle_v7` sent AFTER the installed loader has applied (T1 sent them before).
Their own guards refuse safely if a place differs.

**Fault found by the first run:** the gate's maps reader read past a file mapping's path, so it took `im.elf`'s mapping for an
anonymous one. INJECT was refused safely: nothing was written, and only Big 6 was applied. The reader was fixed.

**Not shown by any of this:**

- the stub's run on the camera's real monitor thread (T2 shows it);
- the timing about 30 s after a power-on;
- the real charging signal;
- U6.

## 19. Version 1.2 (core API 3): RAM try-outs with the user's card key, a try-out mark, a 1 MiB data slot. Built and emulated 2026-12-08, NOT RUN

The owner said (2026-12-08): "Yes, build version 1.2", to the question whether to build three loader changes as version 1.2 (a try-out mark, the
user's card key for the RAM-only loader, and a data slot of about 1 MiB), with tests and emulation only, nothing installed. Nothing was
installed, sent to a camera or committed. Build id `97c709b8634a98a6e4ffd5a871a1afc9` (`loader\o12_build_id.txt`).

**Core API 3 = the try-out mark + the 1 MiB data slot.** Public text (the patch kit) says "core API 3", never version 1.2.

**One card name (owner, 2026-12-08, later the same day).** The owner asked whether the RAM-only loader needs `ALTRY.BIN` to try the
loader itself before installing it. It does not: for that test `ALANTERN.BIN` is the right file (the one the installed loader reads).
Asked "Should I drop ALTRY.BIN from version 1.2 and keep the try-out flag?", the owner said **"Yes, drop it"**. Both gates now read
`ALANTERN.BIN` and no other name, so rules section 4 holds as written (rule question 1 below: settled). A try-out goes on the card as
`ALANTERN.BIN` (the installed gate answers TRY for it at any later start, and it counts as a card for Rule A); the app keeps the card's
own `ALANTERN.BIN` to put back. The try-out flag stays. Rebuilt: only `algate_o12_ram` and the starter that carries it changed; the
installed gate, the hook, the stub and the other libraries are byte for byte the same (pins compared). The build id is unchanged
(nothing of version 1.2 had left the PC). The sections below describe version 1.2 as it is now.

### The bundle format (core\alb_format.h, alb.h, alb.c; tools\alb.py)

- Header flag `ALB_FLAG_TRY` = 2 (offset 72). A new answer `ALB_E_TRY` (27): "a try-out bundle: only the RAM-only loader applies one,
  once, over USB".
- A core of API 2 or older knows only flag 1: flag 2 is HEADER there. Core API 3 knows both; the policy's new field `try_ok` decides:
  the installed gate (0) answers TRY, the RAM-only gate (1) applies it.
- `alb.py build --try` (source key `"try": true`); `alb.py setkey <so> (-p hex | -k keyfile) -o out` / `getkey <so>` for the starter's
  key field (refuses an all-zero key or a wrong length).
- A target that places more than 16 KiB in `.data` needs `core_api_min` 3.

### The stub (core\inject_stub_o12.S, 192 B)

version 1.1's stub with the data mapping at 1 MiB, and the data slot's length (0x100000) stored at status block +24 before the status word.
+24 is 0 after a version 1.1 stub (16 KiB). `tests\test_stub.py --o12`: **13/13** under Sony's caller (version 1.1's stub still 12/12).

### The RAM-only gate (algate_o12_ram: core\algate_o12.c -DAL_RAM_TEST)

1. Its own names: started as `/tmp_wbshd/al_ram.gate` (program `al_ram.gate`), its own lock `/tmp_wbshd/al_ram.lock`. One try per
   battery session: a second start ends at the lock, nothing done.
2. **The installed loader first** (step 2b). If `/etc/alboot/algate` is there or an `al.gate` process runs, it waits: until that gate
   has ended (its `al.lock` there and no `al.gate` process), up to 240 s; or 60 s if it never starts. Still running after 240 s: ends,
   nothing applied. So the two never write the camera application at once, and a try never lands in the installed gate's 60 s.
3. Reads **`ALANTERN.BIN` only**, as the installed gate does (a try-out bundle or a card bundle; `ALTRY.BIN` was dropped, above). The
   key is the card key the starter wrote to `/tmp_wbshd/alboot/owner.pub`.
4. Slots: status 2 (made earlier in this battery session) = **used as they are**, with the length word (0 = a version 1.1 stub, 16 KiB), after
   the same maps check as after INJECT; status 0 = INJECT; anything else = no slots (the modules that need them are not applied).
5. Hard end 600 s (300 s for the installed gate).

### The installed gate (algate_o12)

version 1.1's gate at core API 3: `ALANTERN.BIN` only; a bundle with the try-out mark is TRY = "no file" (no note, no INJECT, nothing applied).
New step 6b: if an `al_ram.gate` process runs, it ends at once, nothing applied at that start (it never waits for the RAM-only gate).

### The starter (libJit_alstart_o12.so, core\al_start_o12.c)

- Holds **no key**: a key field of 16 bytes of mark and then 32 bytes, zero as built and as the kit ships it. The app (or
  `alb.py setkey`) writes the user's public card key in before sending it. Field still zero: `NO_KEY`, nothing started.
- Refusals: `REFUSED_PARENT` (im.elf's parent is not 1), `REFUSED_RUNNING` (its gate still runs), `REFUSED_TRIED` (`al_ram.lock`
  there: battery out first), `NO_KEY`.
- Writes the key to `/tmp_wbshd/alboot/owner.pub`, lends no slots, writes the gate as `al_ram.gate` and starts it (CLONE_PARENT, as T1),
  unlinks the gate's file, never removes a lock.
- **63,792 B: only 1,728 B under the kit's 65,520-byte limit** (63,848 B before `ALTRY.BIN` was dropped). The next thing added to the
  starter must make room first.

### The install library (libJit_alinst_o12.so, core\al_install.c -DAL_O12_INSTALL)

Also refuses while `/tmp_wbshd/al_ram.lock` is there. Found while writing the emulation: version 1.1's RAM test used `al.lock`, which the
install already refused on; with the RAM gate's own lock name an install would have gone ahead in a try's battery session, and the hook
would then start an installed gate in that same session. The check is behind the define, so older builds compile as before.

**Still compiled in:** the installed loader's key (the install library's blob). Follow-up: a key field like the starter's, so the app
can install with the user's card key without a rebuild.

### Built (loader\build_o12.py, kit loader\out\o12 for the emulation key)

| File | Bytes |
|---|---|
| `inject_stub_o12.bin` | 192 |
| `algate_o12` / `algate_o12_ram` | 57,248 / 56,952 |
| `alhook.so` / `alhook_broken.so` (M0's source, unchanged) | 6,552 / 6,464 |
| `libJit_alput_o12.so` / `_alinst_o12` / `_aluninst_o12` / `_alstat_o12` | 61,240 / 16,096 / 4,520 / 7,920 |
| `libJit_alstart_o12.so` (key field at 0x2d0, empty) | 63,792 |
| `libJit_alprobe_v1.so` (unchanged) | 9,376 |

Every build check passes: exact system calls and paths per file (the RAM gate's extra paths `al_ram.lock` and `/etc/alboot/algate`,
stat only), static gate, hook = M0 source, libraries under 65,520 B, the stub's three `movz` words, the key field's mark once with 32
zero bytes after it, the install library's `al_ram.lock` check, and one card name in both gates (`ALANTERN.BIN` there, `ALTRY.BIN`
nowhere).

### Reproducibility

- **version 1.1** builds from `loader\frozen\o11_core` (its 18 pinned sources, copied before any version 1.2 change; `build_o11.py` points there).
  A rebuild into scratch matched every pin, byte for byte.
- **version 1.0** (the build that was installed and ran, 17.1) **cannot be rebuilt exactly any more**, and could not since version 1.1: version 1.1 changed
  `al_install.c` and `policy_a7iv_602.h`, and no copy of version 1.0's versions was kept (searched by SHA-256 across the working folders:
  none). version 1.2 changed `alb.c`, `alb.h` and `alb_format.h` too (the frozen version 1.1 copy still has version 1.0's versions of
  those). version 1.0's built files stay pinned in `out\o1\o1_pins.json`.
- **version 1.2**: its sources are pinned in `o12_pins.json`. The next build that changes `core\` freezes them first, as version 1.1's were.

### Tests

`tests\test_alb.py` **87** ALL PASS (three policies: core 2; core 3 installed; core 3 RAM; the TRY pair; every one of the 27 reasons);
`tests\test_interp.py` **76** ALL PASS (core API and try_ok from the environment); `test_stub.py --o12` 13/13, version 1.1 12/12.

### Emulation (emu\emu_o12.py + emu_o12_inner.py, the stand-in emu\fake_im3.c)

The stand-in is version 1.1's (the real `im.elf`, `libMWF.so` and `appFw.so` of 6.02 at their places) with a 1 MiB data slot and the length
word; run under the name `al_ram.gate` it only sleeps 45 s (a running RAM-only gate for step 6b). Two bundles with the emulation key:
the card (the kit's menus, NTSC/PAL choice) and a try-out (flag TRY, core API 3: a 320 KiB table in `.data` from 64 KiB on, then a
16-byte write at the start of `.code`, where the card's menu code lies). Cards: "card" (the card bundle as ALANTERN.BIN), "trynamed"
(the try-out as ALANTERN.BIN), "stray" (the card bundle as ALANTERN.BIN and the try-out as ALTRY.BIN, which no gate may read).

RESULT (2026-12-08, third run, after the drop): **ALL PASS, 30 checks** (18 inside the sandbox + 12 outside), 387 s;
`emu\RESULT_emu_o12.txt`. (The second run, before the drop, with ALTRY.BIN read first: also ALL PASS 30, 604 s.)
What it covers:

- the real starter under qemu: empty key field = NO_KEY, nothing written; key set by `alb.set_key` = the key on the RAM disk byte for
  byte, the gate checked, written as `al_ram.gate` and unlinked, CLONE_FAILED (qemu has no CLONE_PARENT); `al_ram.lock` there =
  REFUSED_TRIED;
- RAM only, nothing installed: the try-out as ALANTERN.BIN, INJECT 64 KiB + 1 MiB with the length word, both modules applied, pointer
  back to 0; a second RAM gate in the same battery session ends at its lock; the card bundle as ALANTERN.BIN with a stray ALTRY.BIN: the
  RAM gate takes ALANTERN.BIN, never ALTRY.BIN, five modules (the loader tried in RAM on the file the installed one reads);
- installed: the install refused in a try's battery session; put + install + status; a try-out named ALANTERN.BIN = TRY, nothing applied;
  a RAM gate running at power-on = the installed gate applies nothing; the card bundle: the installed gate applies it (INJECT, five
  modules, note cleared); during its 60 s the try-out replaces the card's ALANTERN.BIN (as the app writes it over USB; here the card's
  node is moved to a card holding it) and the RAM gate starts: it waits, reads the try-out, reuses the slots (no second INJECT), applies
  the table and is refused at `.code`'s start (the card's code is there: OTHER); uninstall;
- the kernel trace: the hook and the installed gate within section 1; the RAM-only gate wrote only the RAM disk and `/proc/514/mem`
  (no exec, no mount, no folder, nothing on /etc);
- memory byte for byte against the interpreter's reference in three runs (281 pages each): appFw.so's pages and both slots; im.elf's
  code page = the file's plus exactly version 1.2's stub, its data page = the file's plus the status block (2, the slots, 1 MiB); libMWF.so
  unchanged. The reference also shows the same table on a 16 KiB slot is refused with nothing written (its places lie past the slot).

The first run's one failure was the emulation's own expectation (it expected "outside the write-set" for that last reference case; the
interpreter answers "a place could not be found", also with nothing written). Fixed in `emu_o12.py`, then the whole run repeated.

### Rule questions for the owner (before anything of version 1.2 runs on a camera)

1. **Section 4: "The card may hold one bundle file … Nothing else on the card is read."** SETTLED 2026-12-08: the owner chose to drop
   `ALTRY.BIN` (above), so both gates read `ALANTERN.BIN` only and section 4 holds unchanged. (The first text of this question said the
   one-name way "cannot try an extension beside the card's own modules in one session". That was wrong: the installed gate applies the
   card's bundle at power-on, then the app writes the try-out over `ALANTERN.BIN` and starts the RAM try, which reuses the slots; the
   emulation now runs exactly that.)
2. **Section 2, "More than one helper".** With the loader installed, a RAM try means a second helper program in the same battery session
   (started over USB, not by the installed loader). They never run their work at once (2b and 6b), but the owner should confirm this
   reading.
3. The card key for a RAM try reaches the RAM disk over USB with the starter (section 4's "installed with the loader over USB"): no
   change asked, noted for the owner.

### Not shown by any of this

- anything on a camera: the starter's real clone (qemu refuses CLONE_PARENT), the 1 MiB mapping inside the real `im.elf`, the timing of
  2b against a real power-on, the two gates in one real battery session;
- the patch kit app writing the try-out as ALANTERN.BIN (keeping the card's own to put back) and the key field (its screens are demo
  screens).

### The patch kit follows version 1.2 (public text: "core API 3")

`tools\alext` (lib.mjs, alext.mjs, selftest 17/17): slot sizes per core API (A7 IV 6.02: data 16 KiB for core 1–2, 1 MiB for core 3);
a card asks for the oldest core whose slots hold its blocks (raised to 3 past 16 KiB, and the plan says why); `--route ram` gives the
same modules with `"try": true` and core API 3; `alext slots` prints both cores. Checked against `tools\alb.py`: the ram build
is HEADER for core 2, TRY for the installed core 3 and applied by the RAM core; the card build is accepted by all three. Docs (FORMAT
§3, §3.4, §6.1, §10; AUTHORING; README; PORTING; the schemas) and the app's slot panels and try texts follow.

### 18.2 T2 on the camera (2026-12-10): INJECT WORKS

run `CT6_20261210T105536Z` + `...T105730Z_fetch_alstart_o11`. The guards held; the stub was written at
`0x408950` and the pointer set at 83.87 s uptime; **Sony's monitor thread called it within 0.35 s**; code slot `0x7fa2190000` (64 KiB),
data slot `0x7fa218c000` (16 KiB), pointer back to 0. Five modules applied (76 writes), `ogmenu-pal-v5` skipped by its WHEN (the camera
is NTSC; the place read 124,4898,4898 as the static work said), Big 6 applied, notes cleared after 60 s. `upm_bootmode` read `NORM` with
the cable in. The owner saw the menus applied. (Cosmetic: the RAM gate's END line says "the loader stays installed".)

### 18.3 Installed on the camera (2026-12-10, owner's go-ahead)

After a cold boot, one USB session: the put library staged the gate (55,000 B, read back), the install library checked it and placed
gate, key and hook, then the load line last. Status: all four "this build's", 233 free clusters (242 before). Runner 1.1 printed a false
"STOPPED" (it counted one step); fixed in 1.2.

## 20. Version 1.3 (core API 4): the coprocessor, av-cam guards, appFw.so's zero tail, a compiled check; bundle 2. Built and emulated 2026-12-10; T3 RAN and INSTALLED 2026-12-10, IN USE; relatively safe on the A7 IV 6.02 (20.1)

The owner asked (2026-12-10): "Bring dmmwb4688_v1 and lcdcycle_v7 into the bundle, we want everything thats known to work in the bundle,
build the next ALANTERN.BIN and SD Bootloader to be installed, what rules need changing to allow this? We want things that are known to
work to be allowed, especially things that are ram settings". The owner's decisions the same day:
- **The loader's own coprocessor writer** (rules sections 1 and 4 amended); saved (Backup) areas stay unreachable.
- **The one DMM buffer page** may be mapped through `/dev/mem`, inside the memory manager's pool only (section 2 amended), with the
  standing note that RAM patches proven temporary may widen that rule as they need, each widening the owner's decision.
- The added log and gamut choices only as new picture-profile rows (the `ppitems` designs), never take-overs of the camera's own.
- The bundle adds the menu prerequisites and spatial NR off. Base: version 1.2 + the new spaces.
Nothing was installed, sent to a camera or committed. Build id `9006f40f6eebf5f07bf14a6e3b71f884` (`loader\o13_build_id.txt`).

**Core API 4 = the CP and AVCAM spaces, the CHECK record, appFw.so's zero tail.** Older cores refuse such a bundle in their check
(version 1.1: CORE_API, "no file: nothing applied"), so a bundle 2 card in a camera with version 1.1 installed applies nothing.

### The writer (core\cpw_o13.S, 792 B; build_o13.py checks it, tests\test_cpw.py 66/66 under Sony's own caller)

Placed by the gate at code slot + 0xf000; its job block is the data slot's last 4 KiB (+0 state 0 idle, 1 ready, 2 taken, 3 done,
4 refused, 9 cancelled; +20 magic "CPW1"; +32/40/48 dmm_alloc / dmm_free / sen_dma_transfer of libsencore.so; +64 up to 16 entries
{op ALLOC 4096 / FREE / READ / WRITE, len, cp, off}). Called through INJECT's pointer (fpUserFunc) by Sony's monitor thread, once per
job: it clears the pointer itself, checks every entry first (64-byte lines, at most a page, the coprocessor range, its five compiled
write windows, the buffer inside the pool), then runs them in order and stops at the first transfer that fails. The gate guards first:
libsencore.so's three functions (first 32 bytes, pinned in `evidence\loader\cpw_facts_a7iv_602.json`), MonExecUserFunc, its GOT words,
the pointer and argument 0, the writer's place and job block zero or this build's. A job not taken in 15 s: pointer cleared, job
cancelled, the writer not used again.
Write windows (coprocessor addresses, policy and writer both): 0xd7b580 +0x140, 0x1a39180 +0x40, 0x1e4bc0 +0x40, 0x1f78680 +0x40,
0x1f78700 +0x40. None is in a saved area.

### The gate's coprocessor host (core\algate_o13.c)

`cp_rd`: whole 4 KiB blocks through the buffer (cached per module, 48 blocks). `cp_wr`: a fresh read of the line, then one job
[READ, WRITE, READ]: the line before, the new line, the line after; a line that changed under it is written back and the write fails;
a read-back that differs fails. The buffer is mapped alone (lead = phys & 0xfff, O_RDWR | O_SYNC, MAP_SHARED), unmapped and freed at the
end. `av_rd`: av-cam (physical 0x401000000) read only, window 0x381000-0x384000, mapped on first use.

### The interpreter (core\interp.c, appmem.c, alb.c, tools\alb.py)

- Spaces CP (write and guard, through the host) and AVCAM (guard only). The journal holds each entry's space, so undo puts CP lines back.
- CHECK record (op 9, id 1 `dmm_units_free`): ports the kit's level-13 precheck (readcheck.c) over coprocessor reads: a unit of a
  listed key whose parent block is divided, or a parent not placeable, gives the new answer CHECK (12); a bad pointer UNREAD.
  When every place of a module is already done the check is not asked (ALREADY if the guards hold).
- appFw.so's zero tail 0x50bba57-0x50bc000 (zeros in the file, inside the r-x page mapped from the file) is a write place, checked zero
  before writing.
- `tools\words2mod.py` turns the kit's generated tables (expected_words_*.h, expected_dmm_*.h, expected_mp_*.h) into modules: the same
  tables the kit's step libraries are built from. `tools\menu_bundle.py` takes them by name (KIT_STEPS); a bundle with one needs core
  API 4 and fits the slots less the writer's room (code 0xf000, data 0xff000).

### The kit (build_o13.py; out\o13 for the emulation key)

The RAM-only gate is 70,968 B, too big for one kit library (65,520 B): it travels in two put libraries (part 2 joins part 1, checks the
whole gate's SHA-256, stages it as `/tmp_wbshd/alstage/algate`, removes part 1). version 1.3's starter starts only a staged gate of its own
build (size and SHA-256), then removes it and its folder. The installed gate (71,120 B) is put the same way (put 1, put 2), then the
install library checks the staged gate and writes /etc as version 1.2's. /dev/mem is named in the gate halves only (checked at build).

### Bundle 2 (the camera kit's build; owner's camera test key; id ef69949af11c6d7623971e71b2cdfb46)

Modules in order: big6-v1, ppitems-blk-v2, ppitems-v2, nrsoff-v1 (CP), dmmwb4688-v1 (CHECK + CP), lcdfill-v2 (CP), lcdcycle-v7 (appFw.so
zero tail + hook; av-cam guards), dsqmenu-v5, ogmenu-v5 / ogmenu-pal-v5 (choice). 192,512 B. On the kit's models (the loader's C):
NTSC nine applied + PAL menu skipped; PAL the other way; dial on movie since the cold boot: four applied, dmmwb4688 refused (CHECK),
nothing after it. Bundle 1 kept as `ALANTERN_b1.BIN`.

### Tests and emulation

`tests\test_alb.py` 87/87, `tests\test_interp.py` 76/76, `tests\test_interp_cp.py` 46/46 (new), `tests\test_cpw.py` 66/66 (new).
**`emu\emu_o13.py` ALL PASS 38/38 (651 s)** on the exact kit files (`out\o13`, emulation key; `RESULT_emu_o13.txt`). Stand-in
`emu\fake_im4.c`: the real im.elf, appFw.so, libMWF.so and libsencore.so of 6.02 at the camera's places; the monitor thread checks the
stub and the writer byte for byte (with its two literals and the three libsencore addresses in the job block) and then does what they do;
the coprocessor a model (the firmware's own memory-manager records after DmmCfg.bin, "stills" and "movie"; nrsoff/lcdfill pages);
physical memory a sparse file behind `/dev/mem` with the real av-cam pages. Cases: the starter and the two put parts (part 2 alone NOT
DONE; NO_KEY; BAD_IMAGE without a stage and with one bit changed; REFUSED_TRIED); T3 with bundle 2 (60 jobs, 12 coprocessor writes; nine
applied, PAL skipped); a second RAM gate in the session (its lock); dial on movie (four applied, CHECK); a monitor thread that never calls
the writer (15 s, pointer cleared, job state 9, three applied, coprocessor untouched); the 7th coprocessor write failing (lcdfill
FAILED_UNDONE, five stay); the gate killed after write 8 (no torn word in 12 sites, no other coprocessor byte changed, pointer 0);
installed version 1.3 (put 1, put 2, install; status; bundle 2 stills 9, movie 4, bundle 1 five; uninstall); the trace (installed 651 calls,
RAM 796 calls: only what the rules permit; /dev/mem the buffer page read-write and av-cam read only). Every run's appFw.so pages and
slots (279 pages) and coprocessor memory (69 pages) = the loader's interpreter on the same models, byte for byte.
The camera kit (camera test key) has the same gate, put and starter bytes; its install and status libraries differ
only by the key and its SHA-256. The kit runners' self-tests pass (CT13 al_run.py --t3, CT14 o1_run.py 1.3), and still for T2, version 1.1, version 1.0.

### Not shown before the camera

Sony's monitor thread running the real writer, and dmm_alloc / sen_dma_transfer answering inside it (the emulation runs the writer's
logic natively after checking its exact bytes). T3 shows it. A gate killed mid-job leaves the 4 KiB buffer taken until a battery pull.

### Camera sequence (each step on the owner's word)

1. Uninstall version 1.1 (`loader_flash_o11.cmd --uninstall`), cold boot. 2. T3 RAM only (`loader_t3.cmd`, bundle 2 on the card, dial on STILLS),
then `--fetch`, then the menus with no kit step. 3. Install version 1.3 (`loader_flash_o13.cmd --install`, its own go-ahead). 4. A normal start.
5. A start with the dial on MOVIE: dmmwb4688 refused by its check, the four before it applied. 6. Rules A and B.

### 20.1 On the camera, and where version 1.3 stands (2026-12-10/11)

**Camera results (owner's A7 IV, firmware 6.02; each step on the owner's word):**
- **version 1.1 uninstalled.** The load line went first, then `/etc/alboot`.
- **T3 ran.** RAM only: put 1, put 2, the starter `SPAWNED`.
  - The loader's own coprocessor writer ran under Sony's monitor thread. `dmm_alloc` gave a buffer inside the pool, which was given back at the end.
  - All nine modules were applied and the PAL menu skipped. That is 60 jobs and 12 coprocessor writes, the emulation's count exactly.
  - Owner, after checking the camera: "Yes, all work". The menus and settings work with no kit step sent.
- **version 1.3 installed** (owner: "Yes, install version 1.3"). Put 1, put 2, install. The status shows every file "this build's" and 232 free clusters.
- **First normal start.** The gate starts by itself at 22 s. All nine modules are applied by 50 s after switch-on, with no USB step.
- **Start with the dial on MOVIE.** Four modules applied, then dmmwb4688 refused by the compiled check with nothing written. That is 36 jobs and 1 write, again the emulation's count exactly.
- **Rules A and B were not run for version 1.3** (owner: "Keep it installed"). They ran on this camera for version 1.0 and version 1.1, and version 1.3 keeps the same hook and removal code.
- **version 1.3 stays installed and in use.**

**Label fix (owner, 2026-12-11).** The install library said "the version 1.1 loader" and "the observer loader". `core\al_install.c` now has `-DAL_O13_TEXT`, which build_o13.py passes: the libraries say "version 1.3" and "al_install o13".
- This is text only. Other builds are untouched: version 1.1 and version 1.2 build from their frozen cores.
- What changed: the seven libraries built from al_install.c, at the same sizes; the strings, and their pointers to the strings, moved.
- What did not change, byte for byte:
  - the gates, the hook, the writer, the stub and the starter;
  - the three files installed on the camera, so its status still reads "this build's";
  - the card's bundle 2.
- The emulation was run again on the relabelled kit: ALL PASS 38/38 (2026-12-11).

**Tests version 1.3 passes:**
- `tests\test_alb.py` 87/87: the format, the signature and the policy. Refused: every damaged form, saved areas, av-cam writes, narrowed windows, an older core.
- `tests\test_interp.py` 76/76: every menu design applied equal to the kit's own libraries, byte for byte.
- `tests\test_interp_cp.py` 46/46: CP, AVCAM, CHECK and the zero tail on the kit's models. It covers:
  - the firmware's own memory-manager code after the apply;
  - the sanitizers;
  - ALREADY, CHECK, GUARD, OTHER and UNREAD cases;
  - every lcdfill write failing in turn, each undone.
- `tests\test_cpw.py` 66/66: the writer under Sony's own caller code (Unicorn). Every op, every limit refused, the status race, and a pointer left set.
- `emu\emu_o13.py`: 38/38, then again after the label fix (above), on the exact kit files.
  - **Starter and put:** the starter and the two-part put, with refusals.
  - **T3:** the run, a second gate in the same session, the dial on MOVIE.
  - **Faults:** a starved writer, a failing write, a killed gate.
  - **Installed loader:** install, status, three power-on starts, uninstall.
  - **Traces and memory:** the traces of every file operation; the memory and the coprocessor compared with the interpreter byte for byte.
- The runners' self-tests: CT13 `--t3` and `--fetch`, CT14 1.3 in every mode. T2, version 1.1 and version 1.0 still pass too.

**Its safety features:**
1. **Signed, for this camera only.**
   - The bundle is signed with the owner's per-camera Ed25519 key and checked whole before anything is done: model, firmware 6.02, core API.
   - Anything wrong is "no file": nothing is applied and nothing is counted.
   - An older loader refuses a newer bundle; version 1.1 answers CORE_API to bundle 2.
2. **Compiled write areas, checked twice.**
   - The interpreter writes only:
     - appFw.so's own data and code places;
     - the two slots INJECT makes;
     - appFw.so's zero tail;
     - five coprocessor windows, none in an area the camera saves (Backup).
   - av-cam is read only.
   - The bundle's check refuses anything else (POLICY), and the writer checks its five windows again itself.
3. **Guards before every write.**
   - Each place must hold the design's old bytes; already done is ALREADY; other bytes refuse the module.
   - A refused module stops the modules after it, so the menus never apply without their prerequisites.
   - A failed write puts the whole module back from the journal.
4. **The compiled memory-manager check.** dmmwb4688 is written only when no unit of a listed key exists. That means the dial was on STILLS at the cold boot; on MOVIE it refuses with nothing written.
5. **The writer.**
   - Guards before it is placed:
     - libsencore's three functions (first 32 bytes, 6.02);
     - Sony's caller and its GOT words;
     - the pointer and argument 0;
     - its own place and job block zero or this build's.
   - It clears the pointer itself.
   - Each coprocessor write is one job: the line before, the new line, the line after. A line that changed underneath it is put back, and a read-back that differs fails.
   - A job not taken in 15 s is cancelled and the writer is not used again.
   - The one 4 KiB buffer must lie inside the memory manager's pool. It is mapped alone and given back at the end.
6. **INJECT.** Guards on Sony's caller, its GOT words, the pointer, the status block and the stub's place. The stub is called once; the pointer is 0 again afterwards.
7. **RAM only in effect.** Nothing the bundle does is written to flash; a battery pull puts the camera back to stock.
8. **The loader on flash.**
   - The hook makes one claim and nothing else. The gate is static, so it starts no other program.
   - It closes the descriptors inherited from im.elf, runs in its own session, and runs once per battery session (lock).
   - Rule A: two no-card starts in a row remove it. Rule B: two starts cut after the note remove it.
   - A charging start counts nothing.
   - The install checks free space and writes the load line last; removal deletes the load line first.
9. **Staging.** Each put part is read back. Part 2 checks the whole gate's SHA-256. The starter starts only a staged gate of its own build, and the install takes only one of its own build.

**Considered relatively safe on the A7 IV (6.02) as of 2026-12-11.** Every camera result so far is the one the emulation predicted, and every refusal it was tested for was safe. It is in daily use on the owner's camera.

The limits that remain:
- one camera and firmware 6.02 only;
- the DRAFT format tag and a test key;
- Rules A and B not run on the version 1.3 build itself;
- code in a module is trusted, not confined;
- a gate killed in the middle of a job leaves the 4 KiB buffer taken until a battery pull.

Uninstall before any firmware update, setting reset or service command.

**Speed (owner asked, 2026-12-11).** About 50 s from switch-on until all is applied:
- 22 s until Sony runs fserr.sh (the hook's first chance);
- two 5 s "steady" waits (Sony's /etc check, the card driver);
- **18 s for 60 writer jobs** at about 0.3 s each: one job per 300 ms monitor burst.

A later build can pack the coprocessor work into a few jobs: up to 16 entries per job, and the check reading only its 64-byte lines. That would make it 2-4 s, with no rule change. Shorter steady waits could save a few seconds more. A realistic floor is 30-35 s.

## 21. Version 1.4: the look first, then every module together (2026-12-11; BUILT and EMULATED, NOT RUN on a camera)

The owner asked (2026-12-11) for version 1.4 to load as fast as possible and to load everything together. If the Open Gate menu is set while only some modules have landed, it may not fully work. The owner's decisions:
- the writer's one buffer may be up to 128 KiB (rules section 2 and a section 7 entry, in publish\loader_rules);
- the /etc wait stays 5 s.

Bundle 2 is read unchanged (core API 4): no new ALANTERN.BIN. version 1.3's sources are frozen in loader\frozen\o13_core, and build_o13.py still rebuilds version 1.3 byte for byte.

### What changed (core\algate_o14.c, core\cpw_o14.S; build_o14.py; build al_o14 4a0b5b1aad5456635ae61e182e1b380f)

1. **The look (dry run).** Every module is first applied to a picture of the camera by the unchanged interpreter.
   - Its reads come from the application's memory and from the coprocessor lines read so far, with the writes of the modules before it laid over them. Its writes go into a list.
   - A dry run that meets coprocessor lines not yet read notes them. One job of the writer then reads them all (a round).
   - The look runs again until it meets none, then once more with its words said. That run's answers and list are the ones used.
   - Bundle 2 takes two rounds: the static lines with the dmm check's pointers, then its pool.
2. **The writes.** The list is written in the modules' order:
   - the application's memory at once (each place must still hold what the look saw);
   - the coprocessor lines of consecutive coprocessor-only modules (nrsoff, dmmwb4688, lcdfill) in ONE job: each line read, written, read again in the same call, and the gate compares;
   - the menus last.

   A place or line that changed since the look, or a write that fails:
   - that module, and any written after it in the same call, is put back (a line to the bytes the same call read before writing it);
   - the modules before it stay;
   - nothing after it is written.

   These are version 1.3's answers.
3. **The writer cpw_o14.S.** Up to 64 entries a job; ALLOC 4 KiB..128 KiB in whole pages (alone in its job); buffer length at +64; READ/WRITE inside it; magic "CPW2". The gate asks for 128 KiB and falls back to 4 KiB, reading page by page (version 1.3's speed, same result).
4. **Card wait.** When a card's first sector already reads at the first look, the 5 s card-driver wait is not made; it stays when no card reads yet.
5. **Interpreter, hook, stub, staging, install, Rules A/B:** as version 1.3's. The buffer is given back after the writes.

The plan's compare-then-write writer entry (CMPWRITE) was not built. The writer runs inside im.elf and cannot see the buffer's bytes, so the gate compares after the call (see 2).

### Tests (2026-12-11)

- **tests\test_cpw14.py** (Unicorn under Sony's MonExecUserFunc): ALL PASS (82 checks). version 1.3's test_cpw.py: ALL PASS (66).
- **emu\emu_o14.py** (fake_im5.c, the real starter/put/install libraries, the kit's exact files): **ALL PASS (46 checks)**.

| Case | Result |
|---|---|
| Stills start | 9 applied in **5 writer jobs** (version 1.3: 60): ALLOC, 2 look rounds, 1 write job (7 lines), FREE. Look end to last write: **0.29 s**, the menus last |
| Card already readable | No marker wait |
| Movie start | 4 applied, dmmwb4688 refused by its check in the look (5 jobs) |
| Starved writer | 3 applied, coprocessor untouched |
| A write failing in the one job | lcdfill put back, nrsoff + dmmwb4688 stay |
| The camera changing a word of lcdfill's line after the look | Seen, put back with the camera's word, the two before stay |
| No 128 KiB | 4 KiB, 33 jobs, all nine |
| No card | Marker wait kept |
| Killed between rounds | No torn word |
| Installed starts | 9 / 4 / 5 (bundle 1) |
| Trace | Within the rules |

Every run's appFw.so pages, slots and coprocessor memory equal byte for byte the interpreter applying the modules one after another (version 1.3's order).
- **Camera kit:** built with the camera test key = the emulated kit except where the key is (libJit_alinst_o14.so, libJit_alstat_o14.so).
- **Runners:** CT13 al_run.py --t4 and CT14 o1_run.py (runner 1.4, version 1.4 kits): self-tests PASS; version 1.3's still PASS.

### Expected on the camera

Everything lands at about 28 s from switch-on, against 50.1 s for version 1.3:
- 22 s until fserr.sh;
- 5 s /etc wait;
- INJECT;
- about 5 jobs of about 0.3 s each.

All writes land within about half a second.

### Camera sequence (each step on the owner's word)

1. Uninstall version 1.3.
2. T4, RAM only (loader_t4.cmd).
3. Install version 1.4 (loader_flash_o14.cmd --install).
4. A normal start.
5. A MOVIE-dial start.
### 21.1 T4 on the camera (2026-12-11)

T4 RAN on the owner's A7 IV: **version 1.4 works as emulated.** Card read at the first look, so no marker wait. The 128 KiB buffer was given (physical 0x47e67b080). The look took 2 rounds, and every module's writes landed within **0.16 s** (looked 67.01 s, landed 67.17 s). All 9 applied, the PAL menu skipped. The coprocessor took **5 writer jobs** (version 1.3's T3: 60): from the writer ready to everything applied in 1.1 s (version 1.3: 18 s). The buffer was given back and the notes cleared after 60 s.

## 22. The format tag set (2026-12-13; BUILT and EMULATED, NOT RUN on a camera)

The format's tag (section 15) was set on 2026-12-13, in `core/alb_format.h` and `tools/alb.py` together (`set_format_tag.py`, which
runs once and refuses after that). Until then both held a stand-in value. The tag is set once: a format whose tag changes agrees
with nothing made before.

### What changed in the built files

Nothing in the code. Built for the same key, the files were first compared byte by byte with the 2026-12-11 build (section 21)
with only the tag changed. No file changed size, and every differing byte is one of these:

- **the tag's 32 bytes**, once in each gate (`algate_o14` at 0x3aa0, `algate_o14_ram` at 0x3b10), and in the first half of each
  gate as `libJit_alput1_o14.so` and `libJit_alput1_ram_o14.so` carry it;
- **the SHA-256 of the gate, of the RAM-only gate and of the hook**, where another file holds it (the hook holds the gate's; the
  install and status libraries the gate's and the hook's; the second-half and start libraries the gate's they carry), and the
  first byte of such a value where the compiler turned a comparison into an immediate.

`cpw_o14.bin`, `inject_stub_o12.bin`, `libJit_alprobe_v1.so` and `libJit_aluninst_o14.so` were the same byte for byte.

### A build id of its own

The build with the format's tag is `al_o14 7a7761f1fed9b1d51aa4558e66529fdf`; the 2026-12-11 build stays `al_o14 4a0b5b1aad5456635ae61e182e1b380f`. With the new id, the id's
text differs in every file that prints it, and the SHA-256 values that other files hold follow. One list per build id says what
`build.py --expect` gave (both are kept in `bodies/ILCE-7M4/6.02/earlier/` since version 1.5, which this tree builds now):

- `expected_al_o14_7a7761f1.json`: this build;
- `expected_al_o14_4a0b5b1a.json`: the 2026-12-11 build, kept as the record that `build.py` made exactly those files from this
  tree before the tag was set.

### Tests (2026-12-13, on this build)

| Test | Result |
|---|---|
| `test_alb.py` (the tool and the camera-side check hold the same tag; a bundle signed without it, with another, or naming its key without it is refused) | 87 of 87 |
| `test_stub.py` | 13 of 13 |
| `test_cpw14.py` (now `test_cpw.py`) | 82 of 82 |
| `test_interp.py` | 76 of 76 |
| `test_interp_cp.py` | 46 of 46 |
| `test_fatro.py` | 11 of 11 |
| The whole-loader emulation (the checks of section 21, run on this build's files for the emulation key) | 46 of 46 |

### Bundles and loaders across the change

A bundle signed before 2026-12-13 does not verify with this build ("signature"), and a bundle made now is not read by a loader
built before. The A7 IV that carries the 2026-12-11 build goes on reading the card made for it; it needs this build, or a later
one, before it reads a card made now.

### Not done

No camera run. A camera moves to a build with the format's tag by section 21's camera sequence (remove the installed build, a
RAM-only try, install), each step on the owner's word.

## 23. Version 1.5: no key built in, the application's process id handed over, probe facts, plain names (2026-12-13; BUILT and EMULATED, NOT RUN on a camera)

Version 1.5 is version 1.4's loader (section 21) with the format's tag (section 22) and the four changes below. The core API stays
4 and the bundle format is untouched: a bundle a 1.4 core with the format's tag reads, 1.5 reads the same way. Build
`alboot 1.5`, id `40a632e4ba3cf5e63b117e5d458b629f` (`core_build.json`).

### No key is built in

Until 1.4 the build took the card key's public half (`--pub`) and compiled it into the install library (which wrote it to
`/etc/alboot/owner.pub`) and the status library (which compared the file with it). So every user needed a build of their own,
and two of the fifteen files were different for everyone. The starter of a RAM-only try already worked another way since 1.2: it
carries a **key field**, 16 bytes of mark then 32 bytes, zero as built, and the app writes the user's key into it.

In 1.5 the install library and the status library carry the same field (`core/al_install.c`):

- **Install** with an empty field refuses before it looks at anything else: `NOT DONE: this install library holds no card key`,
  nothing written. With a key it writes those 32 bytes as `owner.pub` (under another name, synced, read back, renamed, as
  before) and, after all three files are on flash, reads the key back again and compares it with the field. The gate and the
  hook are still compared by the SHA-256 built in.
- **Status** prints the size and SHA-256 of the key on flash, and says whether it is the key of its own field: `= the key in
  this library's key field`, `NOT the key in this library's key field`, or `(not compared: this library's key field is empty)`.
- **`build.py` takes no key.** `--pub` is gone (it stops and says why), no `owner.pub` is made, and `pins.json` names where
  each of the three key fields is. The build stops unless each of the three libraries holds the field's mark exactly once with
  an empty field, and no other file holds the mark.
- `tools/alb.py setkey <library> ... -o <out>` writes a key into any of the three; `getkey` says which key a library holds.

So a build is the same fifteen files for everyone, `--expect` compares all of them, and a second build into another folder gave
the same bytes (15 of 15). What decides whose cards a camera reads is still the key on its flash, and it is still written only
by an install over USB.

### The camera application's process id is handed over

The gate must know which process is the camera application before it opens that process's memory. Until 1.4 both gates held
the id as a number compiled in (514 on the A7 IV, read on a camera), so no gate could be built for a body nobody had read.

In 1.5 the starter of a RAM-only try, which runs inside the camera application, writes its own process id to
`/tmp_wbshd/alboot/app.pid` (`core/al_start.c`), and the **RAM-only gate** takes the id from there (`core/algate.c`,
`take_app_pid`):

- the file must be one to five digits and a line end, a number from 2 to 32767 with no leading zero; anything else, or no file:
  `END: no process id of the camera application to use`, nothing done, nothing counted;
- on a body whose facts hold the id, the two must be the same, or it ends the same way;
- then, as before, the process of that id must be named `im.elf` and be a child of process 1, and must stay the same process
  (its start time) to the end.

The RAM-only gate's paths under `/proc` are put together at run time from that number. The build checks that the RAM-only gate
holds no `/proc/<digit>` text at all, and that the body's id appears only in the two lines of words that compare it.

**The installed gate is as it was:** the id is the body's fact, compiled in, and every path it opens under `/proc` is a fixed
text that the build lists (`/proc/<id>/comm`, `maps`, `mem`, `cmdline`). It cannot be built for a body without the fact
(`#error`).

### A body nobody has read yet

A body's `platform.json` may now say `"pid": null`, no card-driver markers and no write windows
(`catalogue/platform/recipe.py`). For such a body `build.py` makes the RAM-only route only: `algate_ram`, its two put
libraries, the starter, the probe library, and the two position-exact pieces (seven files; no installed gate, no hook, no
install, uninstall or status library). In that build:

- the RAM-only gate has no fact to compare the handed-over id with, and says so;
- with no marker to wait for, a card whose first sector reads still shows that the card driver is up; when none reads, Rule A is
  not judged and nothing is counted;
- the coprocessor writer refuses every write (`core/cpw.S`: no window), and the policy holds no window, so no bundle may write
  that body's coprocessor until a design has run on it.

The report of that one try then gives what the missing inputs are.

### Probe facts in the RAM-only gate's report

Right after the camera application is found, the RAM-only gate writes into its report (`probe_facts`, read only):

```
probe facts (read only; what a port of the loader to this body needs):
  this build is for <model> <firmware>
  /version.txt: "<its text>"
  mounted: <the line of /proc/mounts for /etc>
  mounted: <the line of /proc/mounts for /tmp_wbshd>
  /etc: filesystem type 0x4d44, cluster 16384 bytes, clusters <n>, free <n>, available <n>, flags <n>
  /etc/ld.so.preload: absent; /etc/alboot: absent
  /dev, its block nodes and its card-driver nodes (name, kind, major:minor):
    <every block node, and every character node whose name starts mmc or nvme; a card node's size, and whether its first sector reads>
  boot mode (/proc/udm/upm_bootmode): <its text>
  im.elf's command line: <its text>
```

Of `/dev` it opens only the card nodes (names that start `mmc` or `nvme`), as the gate does anyway to find the card; every other
node is listed by name and number without being opened. It reads no serial number, no file of the user's and no setting. One
system call is new, in the RAM-only gate alone: `statfs`, for the free space of `/etc`. With the application's process id (the
line above the facts) and the list of processes (the lines after), this is every input of `platform.json` that only a camera
can give, except the card-driver markers of an EMPTY slot, which need a second try with the card in the other slot, or the
probe library.

### Plain names

| Until 1.4 | 1.5 |
|---|---|
| `core/algate_o14.c`, `al_start_o14.c`, `cpw_o14.S`, `inject_stub_o12.S` | `core/algate.c`, `al_start.c`, `cpw.S`, `inject_stub.S` |
| `algate_o14`, `algate_o14_ram` | `algate`, `algate_ram` |
| `libJit_alput1_o14.so` ... `libJit_alstart_o14.so`, `libJit_alprobe_v1.so` | `libJit_alput1.so` ... `libJit_alstart.so`, `libJit_alprobe.so` |
| `cpw_o14.bin`, `inject_stub_o12.bin` | `cpw.bin`, `inject_stub.bin` |
| `tests/test_cpw14.py` | `tests/test_cpw.py` |
| build `al_o14` | build `alboot`, version `1.5` (`core_build.json`) |
| `expected_<build>_<id>.json` | `expected_<version>_<id>.json` |

Every result file's first line says the version (`algate 1.5 build <id>: ...`, `al_start 1.5 build ...`, `al_install 1.5 build
...`), and the install library says `ArcaneLantern Boot 1.5`. `core/al_install.c` lost the branches that only earlier builds
used (the gate carried in one library, the one-part put, the texts of 1.0 to 1.4).

### What did not change

- `cpw.bin` and `inject_stub.bin` are byte for byte the two of section 22's build.
- The installed gate makes the same system calls and holds the same paths as section 22's (read back from the built file).
  It is 216 bytes longer: its first line says the version, and when the camera application is not the process expected it
  writes one line more before it ends. The hook is the same size and holds the new gate's SHA-256.
- The rules, the order of work, the bundle check, the interpreter, INJECT, the writer and the removal are untouched.

### Tests (2026-12-13, on this build)

| Test | Result |
|---|---|
| `test_alb.py` | 87 of 87 |
| `test_stub.py` | 13 of 13 |
| `test_cpw.py` | 82 of 82 |
| `test_interp.py` | 76 of 76 |
| `test_interp_cp.py` | 46 of 46 |
| `test_fatro.py` | 11 of 11 |
| `build.py --expect` (a fresh build in another folder, with the camera's own files) | the same 15 files |
| The catalogue's tests (a `platform.json` with no id, no markers and no windows is sound) | 141 of 141 |
| The whole-loader emulation on this build's exact files | 61 of 61 |

### The emulation (in the maintainers' working tree)

Section 21's checks, on the fifteen files `build.py` made, with the emulation key written into copies of the three libraries
that take one. The same bundles, models and reference: every run must leave appFw.so's pages, the slots and the coprocessor's
memory byte for byte as the loader's own interpreter applying the modules one after another. New in this run:

- the kit holds no key: no `owner.pub`, one empty key field in each of the three libraries, no field in any other file; writing
  a key changes the field's 32 bytes and nothing else;
- the starter as shipped: `NO_KEY`, no key and no process id written; with a key it hands over its own process id;
- the RAM-only gate with no `app.pid`, with one that is not a number, with process 1, with another id than the body's fact,
  and with the id of no `im.elf`: each time it ends before it reads a card or writes anything, and the camera application is
  untouched;
- the probe facts are in the report;
- the install library as shipped: `NOT DONE`, nothing on `/etc`, no claim made; with the key: the gate, the key and the hook on
  `/etc` byte for byte;
- the status library with the user's key, as shipped, and with another key;
- **a body with no facts:** a second kit built from the A7 IV's data with the process id and the markers taken out holds the
  seven files of the RAM-only route and no process id; its try applies bundle 2 (nine modules) and leaves the memory byte for
  byte as the reference; with no card it judges nothing and applies nothing.

Result, 2026-12-13: **ALL PASS, 61 checks** (42 inside the sandbox; 19 on the PC side: the kit and its key fields, the bundles, the
reference, the second kit, the memory of ten runs byte for byte and the killed gate), on the files `build.py --expect` names.

### Not done

No camera run. Nothing here has run on any body but in emulation. The whole-loader emulation is still not in this repository.
The app does not write keys into the libraries yet, and does not read a try's report.

### Camera sequence (each step on the owner's word)

1. Remove the installed 1.4 (its own uninstall library), then a cold boot.
2. A card file made under the format's tag in place of the old one (1.5 answers "no file" to the old one; 1.4 to the new one).
3. The RAM-only try of 1.5, then its report: the process id handed over and the same as the fact, the probe facts, nine applied.
4. Install 1.5 (its own go-ahead), a normal start, a MOVIE-dial start, the status.

## 24. Version 1.6: the gate stays, and puts back after the power switch what the bundle marks WAKE (2026-12-13; BUILT and EMULATED, NOT RUN on a camera)

### The fault (found on the camera with version 1.4, 2026-12-13)

After a battery pull everything of the card's bundle worked. After the power switch, off and on, the menus the bundle adds were
still there, but the Open Gate menu stayed at Off whatever was chosen. The cause is in facts this record already held:

- The power switch does not restart the camera. It suspends it to memory (section 1, AL7): the camera application keeps its
  memory, and with it everything a bundle wrote into it.
- **The coprocessor does restart.** When the camera wakes, the coprocessor's memory is its own again (AL9, seen on a camera).
- Three modules of the bundle write the coprocessor: spatial noise reduction off (one word), the taller raw write buffer
  (four words of the memory manager, after the compiled check), the LCD fill (seven words). All twelve words are stock again
  after a switch-on.
- The Open Gate menu refuses every choice but Off unless the raw write buffer's words are in place. So it stayed at Off; and
  noise reduction was on again and the LCD fill gone, without a sign.
- The loader ran once per battery session, by design ("it does not stay or re-apply after the power switch", section 16). That
  was right while a bundle wrote only the camera application. Since version 1.3 a bundle writes the coprocessor too.

So the fault is in every version from 1.3 on, 1.5 included.

### The mark was already in the format

A module's record has held a `when` since the first draft of the format (section 2.1; `ALB_M_WHEN` in `core/alb_format.h`):
`session` ("at the start of a battery session") or `session` and `wake` ("again after every power-switch resume"). The check of
a bundle accepts both, the bundle tool writes it, the extension format and the app show it. Two things were missing:

- **No gate acted on it.** That is what 1.6 adds.
- **The tool that makes modules of coprocessor words marked them `session` only** (`tools/words2mod.py`). It now marks them
  `session` and `wake`; a module that writes the camera application stays `session`. A bundle made before this has to be made
  again to be put back after a switch-on: the mark is in the signed bundle, and the loader does what the bundle says.

The extension checker now warns (`W_WAKE`) when an extension writes the coprocessor and is not marked `wake`.

### What 1.6 does

A gate that applied at least one module marked `wake` does not end after its minute. It stays for the battery session and,
after each switch-on, puts those modules back (`core/algate.c`, the loop at the end of `_start`):

1. **It notices the sleep** by the kernel's own count of time asleep: `CLOCK_BOOTTIME` runs on while the camera sleeps and
   `CLOCK_MONOTONIC` stands still, so their difference grows by the length of every sleep. It looks at the two clocks four
   times a second. A second sign, for a kernel that does not count: more than 2 s passed between two looks 250 ms apart (every
   process is held while the camera sleeps). A false alarm costs one look that writes nothing.
2. The camera application must still be the same process (name, parent, start time).
3. **One gate at a time:** it takes the marker `/tmp_wbshd/al.pass` (a file that must not exist yet), or waits up to 60 s for it.
4. **Sony's check over and `/etc` read-write for 5 s, again, then the try note (Rule B), before it looks or writes**, exactly as
   at a start. A note still there from less than a minute ago covers this pass too.
5. **The bundle it kept in its own memory is checked again**, signature included. The card is not read again.
6. **The same look and the same writes** as the first pass, for the modules marked `wake` that its first pass applied, in the
   bundle's order, with every guard and check and the old-value test of every word. A module whose check does not hold is not
   put back, and none after it.
7. **It never writes the camera application in such a pass, and makes no slots.** The application has kept what was written
   into it, so a marked module that writes it is found "there already". If its look asks for a write to the application all
   the same (a place of it holds its old bytes again), that module is not put back, nor any after it.
8. Up to three looks, 5 s apart, until one writes: the coprocessor may not be up at the first.
9. **60 awake seconds of the same im.elf after the last write, then the note goes**, and the gate waits for the next switch-on.

While it waits it holds no file of `/etc` open and has no hard-end timer running; during a pass the 300 s hard end is back.
It ends when the camera application is gone, when the coprocessor writer may not be used again (a job that did not end), when
its kept bundle no longer passes its check, or by Rule C. **An installed gate also ends once the loader is no longer installed:**
before it stays, and at every switch-on, it reads the load line, which must still name its hook. So after a removal (Rules A to
D) or an uninstall over USB nothing of the loader is left running or acting.

A gate that applied no module marked `wake` ends as before. So a bundle whose modules are all `session` behaves exactly as with
1.5.

**Its report.** The installed gate's report (`/tmp_wbshd/al_report.txt`, which the status library shows) keeps the first pass and
the latest switch-on, with a count of switch-ons and of modules put back. It is a finished report while the gate waits and an
unfinished one from a switch-on's first line until its note is cleared. A RAM-only gate writes the kit's result file once, as
before; its later reports go to `/tmp_wbshd/al_ram_report.txt`, which the status library shows too.

**Two gates.** A RAM-only try beside an installed loader could no longer wait for the installed gate to end. It now waits until
that gate is not at work (it runs and its report is unfinished), then takes the marker. The installed gate holds the marker
from its start to the end of its first minute, as a RAM-only gate does for its own; at a switch-on a gate holds it from its note
to its last write.

### The rules

`RULES.md` is unchanged. How 1.6 stands to each:

| Rule | 1.6 |
|---|---|
| D, one helper per boot, by a claim only one program can win | The same one helper, the same claim. The hook is untouched (it only holds the new gate's SHA-256). Nothing is started a second time. The clocks are used to notice a sleep, never to decide who runs. With the claim broken, the second gate removes the loader as before, and the first, which applied, does not stay. |
| E, nothing before Rules A and B are read | As it was. |
| B, the try note | Taken before every pass that may write, at a start and after a switch-on; cleared after 60 awake seconds of the same camera application. A crash within that minute leaves the note, and the next start counts it. |
| A, two cold boots with no card | Not judged at a switch-on (a switch-on is not a cold boot). The card is not read at a switch-on. |
| C, every doubt ends in removal | As it was, at a switch-on too: a counter that is neither absent nor an empty file, or a try note this gate did not leave. |
| Section 1, what a loader may do | Nothing new: its own files on the RAM disk (two more: the marker and the RAM-only gate's later report), the coprocessor through its own writer inside the compiled windows, its counters. |
| Section 4, only a signed bundle | The kept bundle's signature is verified again before every pass, and which modules are put back is the signed bundle's own mark. |
| Section 2, more than one helper | Still one program, one process. |

**Cost of the note at a switch-on:** two writes of an empty file's directory entry on `/etc` per switch-on, and about 7 s from
the switch-on to the words being back (5 s of that is the wait for Sony's check).

### What it does not cure

- **The dial on MOVIE at the switch-on.** The raw write buffer's words only count before the first movie unit exists, and its
  compiled check refuses once one does. Then that module is not put back, nor the LCD fill after it; noise reduction off is.
  The Open Gate menu then refuses, correctly. Switch off and on with the dial on stills.
- **A cold boot with the dial on MOVIE** is as before: the modules after the refused one are not applied in that battery
  session. The gate puts back only what its own first pass applied.
- **What was chosen in a menu before the switch-off is not chosen again.** The menus' code is the bundle's, not the loader's.
  After a switch-on the Open Gate item reads Off, and the encoder-side bytes of the state chosen before are still in the main
  processor's memory (the camera application and the av-cam image) until Off or a state is chosen again. That is the menu's to
  put right, not the loader's; it is not changed here.
- The window between the look and the writes (about 0.3 s), in which a movie unit could appear, is as it is at a start.
- A bundle made before the tools marked coprocessor modules `wake` is applied as before and nothing of it is put back.

### Not known before a camera run

- **A process of ours across the power switch** (U3 of section 9) has never been watched. If the camera ended it, nothing would
  be put back, which is the state of 1.5. The RAM-only try shows it: after a switch-off and switch-on the later report must hold
  a switch-on.
- When the coprocessor is up after a wake, and whether Sony's check of the partition runs again then.
- Whether the kernel counts the sleep in `CLOCK_BOOTTIME` on this body (the second sign is there for that).

### Tests (2026-12-13, on this build: `alboot 1.6`, id `f74d2ceae4e46706c3d17e5f5c535f2e`)

| Test | Result |
|---|---|
| `test_alb.py` | 87 of 87 |
| `test_stub.py` | 13 of 13 |
| `test_cpw.py` | 82 of 82 |
| `test_interp.py` | 76 of 76 |
| `test_interp_cp.py` | 46 of 46 |
| `test_fatro.py` | 11 of 11 |
| `build.py --expect` (a fresh build in another folder, with the camera's own files) | the same 15 files |
| The extension tool's self-test (`W_WAKE` among its answers) | 19 of 19 |
| The catalogue's tests | 141 of 141 |
| The app's check | 128 of 128 |
| The whole-loader emulation on this build's exact files | 91 of 91 |

The six tests above are of the format, the card reader, the stub, the writer and the interpreter, whose sources 1.6 did not
change; the gate is tested by the emulation.

### The emulation (in the maintainers' working tree)

Section 23's checks on this build's files, and the power switch: the gate is held (as every process is while the camera
sleeps), the stand-in's coprocessor starts again with its own memory, the gate is let go.

Result, 2026-12-13: **ALL PASS, 91 checks** (70 inside the sandbox, 21 on the PC side), on the files `build.py --expect` names.
Beside section 23's cases:

- bundle 2 as the tools make it now carries the mark on its three modules of coprocessor words, and on no other;
- after its first pass the gate stays: its report is finished, the note cleared, the marker given back;
- **a switch-on:** the gate notices, waits for Sony's check, takes the try note before it looks or writes, checks its kept bundle
  again, and puts the three modules back in five writer jobs. The coprocessor's memory is byte for byte as after the first pass
  and the camera application's memory is untouched. The RAM-only gate's first report, the kit's result file, is not written again;
- 60 awake seconds later the note is gone and the report is finished again; a second switch-on is put back the same way, and
  the report keeps the first pass and the latest switch-on;
- **the coprocessor waking with a movie unit there:** noise reduction off is put back; the raw write buffer's module is refused
  by its check and the LCD fill after it is not tried; their words stay stock;
- **a false alarm** (the gate held, the coprocessor not started again): three looks, nothing written;
- **the camera application gone:** the gate ends within seconds;
- **a module that writes the camera application, marked `wake`:** found there already, nothing of the application written;
  with a place of it holding its old byte again, the gate does not write the application, and neither that module nor the three
  after it is put back;
- **installed:** the note is on flash (`/etc/alboot/ctr/try.1`) before the look and gone after the minute; the status library
  shows the switch-on; with the camera application gone inside the minute the note stays, and the next start counts it (it
  takes `try.2`), applies, and clears both: one failure counted, no removal;
- **a RAM-only try started while the installed gate is at work** waits until that gate's note is cleared, finds every module
  there already, writes nothing and ends;
- **the rules of `RULES.md` section 5, on these files** (they were last run on version 1.1's): a card without the file counts
  nothing; no card twice in a row removes the loader, with the free space as before the install (Rule A); the camera application
  dying inside the minute twice removes it at the third start, before the card is read (Rule B); a counter that holds a byte
  removes it (Rule C); **the storm**, 81 programs, 20 of them while the gate stays: exactly one gate started, the one that
  stays; **the broken claim**: 24 gates started, the load line deleted (Rule D), and no gate left, because the one that applied
  does not stay once the loader is no longer installed;
- **the trace:** the hook and the installed gate make only the calls the rules permit (12,392 calls); the marker is made and
  deleted by a gate and by nothing else; the RAM-only gate wrote the RAM disk, the camera application's memory and the transfer
  buffer only (2,832 calls); the kit steps sent in those runs wrote their result file and the staged gate only.

Not emulated: a real sleep. The sandbox cannot suspend, so the gate is held with a signal, which shows the second sign (the
gap) only; the kernel's count of time asleep is read at every look and never grows there. Nor a gate killed while it holds the
marker (a RAM-only try then gives up after 240 s), nor the power-cut (torn write) set of section 17, whose writes (the install
library's and the removal's) are as they were.

### Camera sequence (each step on the owner's word)

As section 23's, with one step more after the RAM-only try's report: switch the camera off and on, wait 20 s, read the status,
and look for `switch-on 1` and `put back 3`; then choose a state in the Open Gate menu. The card's bundle must be one made
with the marks.

## 25. Version 1.7: signs of a sleep that the camera's kernel shows (2026-12-13; BUILT and EMULATED; it ran on a camera from RAM only the same day: section 26)

### What the first run of 1.6 on a camera showed (A7 IV, 2026-12-13)

Version 1.4 was uninstalled and 1.6 run from RAM only, with a card bundle that carries the marks.

- **The first pass was as emulated.** The starter handed over process 514, this body's fact. The bundle was sound; the try note
  was taken; INJECT made the slots; the writer was placed; the look ended at 128.23 s and every write had landed at 128.38 s.
  Nine modules applied, the one for the other television system skipped. After 60 s the notes were cleared and the gate said
  it stays. The probe facts were in the report.
- **The power switch.** A state chosen in the bundle's Open Gate menu worked. Dial on stills, the camera switched off and on:
  the menu refused the state again, as with 1.4. The camera did not restart or hang.
- **The status library, read only, after that:** no later report. The gate had written nothing after the switch-on, so it had
  put nothing back. The RAM disk had kept its files.
- **The camera's kernel log**, read with a read-only kit library after two power cycles (Linux 4.9.337):
  - each switch-off is a sleep of the kernel itself: `PM: Syncing filesystems`, `Freezing user space processes ... done`,
    eight flash partitions remounted for the sleep (the one mounted at `/etc` among them), the consoles suspended, the other
    processor cores shut down;
  - each switch-on: **the kernel's own clock starts again at 0.12 s**, the partitions come back, `Restarting tasks ... done` at
    0.31 s, the card's link and partition at 0.96 s;
  - no line names a process of ours, none was killed, none faulted. Every process is held and let go, the gate with them.

So U3 of section 9 is answered for this body: a process of ours is still there after the power switch. And 1.6's two signs of
a sleep were the wrong ones. A held process sees no time pass, and this kernel adds no time asleep to a clock a process can
read (it logs none, and it has no clock to measure the sleep by). `CLOCK_BOOTTIME` minus `CLOCK_MONOTONIC` did not grow, and
no two looks were 2 s apart. The gate never learned of a switch-on. **1.6 is not to be installed.**

Section 24 named this limit of its emulation ("Not emulated: a real sleep ... which shows the second sign only"). The
emulation held the gate with a signal for 4 s; the clocks ran on, so the "2 s between two looks" showed there, and it is a
sign a real sleep does not give.

### What 1.7 changes

The gate, and one line of the status library. The card bundle, the format, the hook, the writer and the rules are 1.6's: a
bundle made for 1.6 is a bundle for 1.7.

1. **Three signs of a sleep, any one is enough** (`core/algate.c`, `woke()`), read four times a second:
   - **the kernel's count of the sleeps it came back from grew:** the first line of `/sys/kernel/debug/suspend_stats`,
     `success: N`. The kernel adds one when a sleep ends, after it has let the processes go;
   - **the kernel log's clock went back:** a record of `/dev/kmsg` whose time is more than a second before the time of the
     record before it. The gate reads the records that came since its last look (256 at the most a look; at its start, the
     whole log up to its newest record);
   - **the kernel's count of time asleep grew** (`CLOCK_BOOTTIME` minus `CLOCK_MONOTONIC`), for a kernel that keeps one.

   "More than 2 s between two looks" is gone: no kernel shows it that does not show the third sign, and a gate kept waiting
   for 2 s by a busy camera would have taken it for a sleep.
2. **The reports say what the signs read.** The first report, before the look:
   `signs of a sleep this gate watches (reads only): the kernel's count of sleeps: N; the kernel log's clock: at T s; the
   kernel's count of time asleep: X ms`, or `not to be read` with the file's name. A RAM-only try so shows what a body's
   kernel offers before anything is switched off. Each switch-on names the signs that showed it:
   `switch-on 1: the camera slept (the kernel's count of sleeps went from 0 to 1; the kernel log's clock went back from
   353.777 s to 0.122 s; time asleep by the kernel's clocks 0 ms)`.
3. **The status library names the gates that run** (`gates running now: N`, each with its process number), so a status read
   after a switch-on shows whether the gate that stays is still there. It reads `/proc/<n>/comm`.
4. **The build's lists** (`build.py`): the gate may name the two files; the status library may name `/comm`. No new system
   call anywhere.

Both files are read only. `RULES.md` forbids writing or driving the kernel (section 2: modules, restart, `kill`, sysrq,
`sysctl`, `/proc/udm`); reading the kernel's count of sleeps and its log does neither, and the rules are unchanged.

### What is known of the two files on the A7 IV, and what is not

- The camera mounts `debugfs` at `/sys/kernel/debug` and `devtmpfs` at `/dev` (its own mount list, read on the camera); the
  kernel image holds the texts of `suspend_stats` and of the `kmsg` device.
- Sony's released source of this kernel (Linux 4.9.337) counts a completed sleep in `pm_suspend` (`kernel/power/suspend.c`),
  after the tasks are restarted, and prints the count as the file's first line (`kernel/power/main.c`). The camera's
  application asks for that sleep by writing `mem` to `/sys/power/state`, the ordinary way in.
- The kernel log read on the camera shows that path through to `Restarting tasks`, and the clock starting again.
- Why no clock showed the sleep: the kernel logs `Suspended for ...` whenever it adds time asleep to its clocks, and the
  camera's log has no such line; the kernel is configured without a clock that runs through a sleep (no RTC class).
- **Not read on a camera when this was written:** the two files themselves. The first report of a RAM-only try shows both
  readings; if both say `not to be read`, that body's kernel shows the gate no sleep and nothing is installed. (Read on the
  A7 IV since: section 26.)

### Tests (2026-12-13, on this build: `alboot 1.7`, id `b3493dd00520152dc4dbf113fa1fd069`)

| Test | Result |
|---|---|
| `test_alb.py` | 87 of 87 |
| `test_stub.py` | 13 of 13 |
| `test_cpw.py` | 82 of 82 |
| `test_interp.py` | 76 of 76 |
| `test_interp_cp.py` | 46 of 46 |
| `test_fatro.py` | 11 of 11 |
| `build.py --expect` (a fresh build in another folder, with the camera's own files) | the same 15 files |
| The whole-loader emulation on this build's exact files | 97 of 97 |

The six tests are of sources 1.7 did not change; the gate is tested by the emulation. `cpw.bin` and `inject_stub.bin` are
1.6's bytes.

### The emulation (in the maintainers' working tree)

Section 24's checks on this build's files, with **the sleep as the camera's kernel shows it**: the gate is held (no clock a
process reads tells of it, as on the camera), the stand-in's coprocessor starts again with its own memory, the kernel's count
of sleeps goes up by one, the kernel log gets the records of a sleep and of a switch-on with its clock starting again at
0.12 s, the gate is let go. Every power switch of section 24's cases is now this one.

Result, 2026-12-13: **ALL PASS, 97 checks** (76 inside the sandbox, 21 on the PC side), on the files
`build.py --expect` names. Beside section 24's cases:

- the first report names the three signs and what each reads, before the look;
- **a sleep that none of the three signs shows** (the gate held 4 s, its clocks running on: what 1.6 met on the camera): not
  noticed. No report, no note, nothing written; the coprocessor's words stay stock; the gate stays. This is the case 1.6's
  emulation could not fail;
- **the kernel's count of sleeps alone:** noticed, the try note taken, the three modules put back, the coprocessor's memory
  byte for byte as after the first pass;
- **the kernel log's clock alone:** the same;
- **kernel log records that are not a sleep** (the same time twice, a clock 0.9 s behind, lines that are no records, a record
  cut before its time and finished a second later, a record of 7,000 characters): no switch-on seen, nothing written;
- **a kernel that offers neither file:** the report says so for each; the first pass is as ever and the gate stays;
- **the trace:** the hook and the installed gate make only the calls the rules permit (14,928 calls); the RAM-only gate
  wrote the RAM disk, the camera application's memory and the transfer buffer only (6,941 calls).

Not emulated: the kernel's own files. The count is a plain file the sandbox writes, and so is the log, where the camera's is
a device that gives one record a read and can lose records it was not asked for in time (the gate reads on). Nor a sleep in
the middle of a look.

### Not known before a camera run

- Whether the kernel's count goes up at a power-switch sleep on the camera, and whether the records of `/dev/kmsg` carry the
  clock that starts again (the console's copy does). The reports show both.
- As before: when the coprocessor is up after a wake; whether Sony's check of the partition runs again then.

### Camera sequence (each step on the owner's word)

Nothing is installed on the A7 IV now. A cold boot, the RAM-only try of 1.7, its first report (nine applied; the signs' line
with a number and a time). Then a state chosen in the Open Gate menu, the camera switched off and on with the dial on stills,
20 s, and the status: `gates running now: 1`, `switch-on 1` with the signs that showed it, `put back 3`. Only then the
install.

## 26. Version 1.8: one sleep is answered once (2026-12-13; it runs installed on an A7 IV since that day: 26.1)

### What the run of 1.7 on a camera showed (A7 IV, 2026-12-13, from RAM only)

- **Both new signs can be read there.** The first report, before anything was switched off:
  `signs of a sleep this gate watches (reads only): the kernel's count of sleeps: 1; the kernel log's clock: at 19.993 s; the
  kernel's count of time asleep: 0 ms`. (The count is 1 after a cold start: that start is itself a return from a stored sleep.)
- **The fix works.** A state chosen in the bundle's menu, the camera switched off and on with the dial on stills: the menu took
  the state again. The status afterwards: `gates running now: 1`, `modules put back in all: 3`.
- **A process of ours outlives the power switch** (U3 of section 9, seen directly): a first attempt at that try was made without
  a cold boot, and the starter refused because the gate of the 1.6 try was still running, after several switch-offs.
- **One fault: the one sleep was answered twice.** The report's latest switch-on was `switch-on 2: the camera slept (the
  kernel's count of sleeps went from 1 to 2; ...)`, with three looks 5 s apart that each found the three modules
  `applied already`. Nothing was written by it.

The cause is the order in which the kernel does two things when the camera wakes. It lets the processes go, and only then,
after its drivers have been told the sleep is over, adds the sleep to its count. The gate, let go, looked within a quarter of
a second: the kernel log's clock had gone back (sign 2), the count had not grown yet. It answered that switch-on and put the
modules back. When that work ended it asked again whether the camera had slept meanwhile, found the count grown (sign 1), and
took it for a second sleep.

The cost on the camera was three looks that only read, and the try note kept about 15 s longer than needed. It is still a
fault: a sleep is one event.

1.7's emulation could not show it. Its sandbox wrote the count before it let the gate go, so both signs were there at one look.

### What 1.8 changes

`woke()` in `core/algate.c`, and the line a switch-on writes. Nothing else: the card bundle, the format, the hook, the writer,
the status library's text and the rules are 1.7's.

1. **A sleep already seen is counted a moment later, and that is the same sleep.** After a "yes" by the log's clock or by the
   clocks, without the count having grown, one more in the count inside the next 10 s of awake time is that sleep and gives no
   new "yes". The wait has an end, so that a count which never comes cannot swallow a later sleep; and a count that grows by
   more than one inside it is a new sleep.
2. **The signs are taken again right before each look.** A sign that came before a look is answered by that look, which reads
   the coprocessor as it is then. The report says so: `a sign of another sleep came before this look: this look answers for it
   too`. A sleep during a look, or after it, is still found when the work ends.
3. **The switch-on line** names the signs that showed the sleep and the count as it is:
   `switch-on 1: the camera slept (the kernel log's clock went back from 353.777 s to 0.122 s; the kernel's count of sleeps is
   now 1, time asleep by its clocks 0 ms)`.

### Tests (2026-12-13, on this build: `alboot 1.8`, id `ab734c95a475cf58ca80f18b0272ebb8`)

| Test | Result |
|---|---|
| `test_alb.py` | 87 of 87 |
| `test_stub.py` | 13 of 13 |
| `test_cpw.py` | 82 of 82 |
| `test_interp.py` | 76 of 76 |
| `test_interp_cp.py` | 46 of 46 |
| `test_fatro.py` | 11 of 11 |
| `build.py --expect` (a fresh build in another folder, with the camera's own files) | the same 15 files |
| The whole-loader emulation on this build's exact files | 100 of 100 |

### The emulation (in the maintainers' working tree)

Section 25's, with one change of the model: **the sandbox adds the sleep to the kernel's count 0.6 s after it has let the gate
go**, as the camera does. With that change the files of 1.7 fail it the way they failed on the camera (a second switch-on,
three more looks); that was run before the result below.

Result, 2026-12-13: **ALL PASS, 100 checks** (79 inside the sandbox, 21 on the PC side), on the files
`build.py --expect` names. Beside section 25's cases:

- **one sleep, one switch-on:** the kernel log's clock shows the sleep first; the count grows 0.6 s after the gate is let go;
  12 s later there is still one switch-on, with one look and five writer jobs;
- **two sleeps, the second while the gate waits for Sony's check after the first:** one switch-on; its one look says it
  answers for the other sleep too, and puts the three modules back;
- **the count alone** and **the log's clock alone** each show a sleep, as before;
- **a sleep the count alone shows, more than 10 s after a sleep whose count never came:** a new switch-on. The wait for a late
  count has an end;
- **the trace:** the hook and the installed gate make only the calls the rules permit (14,921 calls); the RAM-only gate
  wrote the RAM disk, the camera application's memory and the transfer buffer only (7,062 calls).

Not emulated, as before: the kernel's own two files (plain files in the sandbox), and a sleep in the middle of a look.

### What the two camera runs taught about the emulation

Twice a camera run found what the emulation had passed (1.6: the sleep; 1.7: the order of the signs), and both times the
emulation had modelled the kernel by guess. Both are now modelled from what was read on the camera: the kernel's log of a
sleep, and the report of a gate that met one. A sign of a sleep added later is to be read on a camera first, with its timing.

### Camera sequence (each step on the owner's word)

Nothing is installed on the A7 IV. A cold boot (the battery out), the RAM-only try of 1.8, its first report (nine applied; the
signs' line). A state chosen in the Open Gate menu, the camera switched off and on with the dial on stills, 20 s, and the
status: `gates running now: 1`, **`switch-ons so far: 1`** with one look, `put back 3`. Only then the install.

### 26.1 On the camera (A7 IV, 2026-12-13): the RAM-only try, then the install

- **The RAM-only try**, after a cold boot with the dial on stills: the first pass as emulated (the signs' line: count 1, the
  log's clock at 30.194 s; nine applied; looked at 56.16 s, landed at 56.31 s; the notes cleared; the gate stays).
- **The power switch:** a state chosen in the Open Gate menu, the camera switched off and on. The menu showed the state again
  by itself. The status: `gates running now: 1`; two sleeps had happened, about 22 s apart, and the report holds two
  switch-ons, one look each, the three modules written again each time (`switch-ons so far: 2; modules put back in all: 6`).
  At the second, the kernel's count read 2: the first sleep's late count had been taken for that sleep. No sleep was answered
  twice.
- A first attempt at that try had started with the camera in movie mode since the cold boot: four modules applied, the raw
  write buffer's module refused by its check, the modules after it not tried. That is the limit below, at a cold boot.
- **The install**, in a new battery session: the two put parts, then the install library. `card key: set (32 bytes, from the
  key field)`; the staged gate this build's; 242 free clusters, 27 needed; the claim made; the folders made; `the gate and the
  hook are on flash and hash as built; the key on flash is the key field's`; the load line written last and read back.
- In use since. The owner's words: it "works much better, as long as it's in stills mode".

**1.8 is the baseline from here on:** what the app offers, what a port starts from, and what a later version is compared with.

### 26.2 Open: a switch-on with the dial on MOVIE

After a switch-on with the dial on MOVIE the camera is in movie mode before the gate has put anything back (the gate waits
for Sony's check, about 5 s). The raw write buffer's module is then refused by its own check, correctly: the memory manager
has divided the block, and the module's words are only read when a block is divided. The modules marked WAKE after it are not
tried, the Open Gate menu refuses its states, and turning the dial to stills afterwards changes nothing, because the gate
looks once per switch-on.

**Read on the camera the same day.** After a switch-on with the dial on MOVIE, the dial turned to stills, the kit's own step
for those words was accepted: no unit of the present division existed, and the four words were written and read back. The
camera gives the movie units back when it leaves movie mode, and the memory manager merges the divided block once all its
units are free. So the module's words can be put on stills at any time, not only before movie mode is first entered.

What follows for bundles, with no change to the loader:

- **The order of a bundle's modules.** The loader tries no module after one that is refused. A module whose check can be
  refused (this one, whenever the camera is in movie mode) belongs after the modules that should always land. A bundle with
  the menus ahead of the three modules of coprocessor words was made and run through the whole-loader emulation on 1.8's
  files: all 100 checks pass. With a movie unit there, seven modules are applied where the earlier order gave four, both menus
  among them; a writer that is never called leaves six applied where it left three.
- **Who puts the words.** The loader looks once at a start and once per switch-on. The Open Gate menu can put the words itself
  when a state is chosen on stills, with the same checks; that version of the menu is built and emulated, not yet run on a
  camera.

With both, after a start or a switch-on with the dial on MOVIE: turn to stills, look at the Open Gate item, turn back.

Not cured, and not curable by a bundle: a state in force straight after a switch-on on MOVIE, with no visit to stills. The
camera reads its sensor tables when it enters movie mode, and it has entered it before anything can be put back.

### 26.3 A status read through the app's engine (A7 IV, 2026-12-14)

The status library, then the probe, both read only, in one service session of the app's engine (`alpk-dev plan`). What the
installed gate's report showed:

- **The same battery session as the status read the day before.** The first pass is the same line for line: card bundle
  sequence 11 at a start on stills, nine modules applied, and the PAL menu skipped by its WHEN record.
- **Three switch-ons since that start, one per sleep.** The status reads `switch-ons so far: 3; modules put back in all: 6`.
  At the third switch-on the kernel's count of sleeps read 4: 1 after the cold start, then one per sleep.
- **At the third switch-on the three WAKE modules were already in place.** Each of its three looks found them `applied
  already` and wrote nothing (`put back 0, there already 3`). The report keeps only the first pass and the latest switch-on,
  so the second switch-on's lines are gone; the totals say it put back three. So the coprocessor does not always start
  again with its own memory after a sleep, and what decides that is not known. By the two reports' clocks, the third
  switch-on came about 85 s before this read, so it may have been the wake for the USB connection.
- **The third switch-on did not wait for Sony's check and took no new try note.** The second switch-on's note was still
  held (a note is cleared after 60 awake seconds without a write), and a pass after a switch-on waits for Sony's check
  and takes a note only when none is held (`noted` in `core/algate.c`), as built. Its first look began 0.08 s after the
  sign of the sleep. The emulation has no case of a second switch-on inside those 60 s yet; it is to have one.

The probe (`/proc/partitions`, `/dev`, the mounts, `statfs`): the card node `nvme0n1p1` (a CFexpress card, its first
sector read); `/etc/alboot` holds `algate`, `alhook.so`, `owner.pub`, `ld.so.preload` and the counter folder;
`/etc` has 231 free clusters of 16 KiB, as at the status read before.

### 26.4 The app's first status read (A7 IV, 2026-12-14)

The SD loader screen's Read status: the app's core on the engine (`loader_run`, job `status`), on the owner's A7 IV
(Windows, Zadig's driver). Two tries before it did not reach the status library:

- **The model query answered busy.** In Mass Storage the core asks the camera its model (Sony's GetModelInfo) before it
  switches the camera to service mode. The camera showed "Check the connected device", as it does during the kits' runs;
  it answered TEST UNIT READY with sense 2/4/1 (becoming ready) for minutes, and the model query with busy (9/81/81)
  every time. The engine asked 50 times, about 2 s each, so the app showed "Asking…" for about two minutes. The kits
  never ask the model: they switch after TEST UNIT READY and INQUIRY. Now the query gives up after 10 s
  (`usb::modelinfo::BUSY_FOR`). A job that only reads then goes on as the kits do, without the model (the loader's
  libraries check /version.txt themselves); a job that writes is refused.
- **A result file was already on the RAM disk** (105,049 bytes), from an earlier session: the camera had not been
  without its battery since. The engine stopped before it sent the library. A cold boot (battery out) cleared it.

The third run, after the cold boot, took 17 s: the model query busy for about 12 s, then the switch, the login, the
known-answer read of DeviceInfo.xml, the status library (9,368 bytes, pinned) and its report (725 bytes), read and
deleted from the RAM disk. The report: the load line `/etc/ld.so.preload` absent; the folder `/etc/alboot` and its three
files absent; no counters, no claim, no lock, no gate running, no try's lock; `/etc` has 242 free clusters, 11 more than
at 26.3. So 1.8, installed at 26.3 earlier that day, is no longer on the camera. The read cannot say how it was removed:
the counters that would show the loader's own removal were in the folder.

Then the probe, from the same screen (developer mode), twice without a cold boot between: each run about 17 s, the
model query busy again for 12 s, then the probe library (9,376 bytes, pinned) and its report (13,355 and 13,356 bytes:
only the uptime differs), read and deleted from the RAM disk. The first run's report reached the screen only: the
interface kept a job's report out of the run's log, so the journal had none. Now the runner writes each report into the
run's log, line by line (`loaderRunner` in `apps/desktop/src/lib/loader.ts`); the second run's journal holds the whole
report. What it shows: an SD card (`/dev/mmca`, `/dev/mmca1`, 64 GB, first sector read, boot signature 55 AA), no
CFexpress card (`/sys/class/nvme` empty); the SD driver's three character nodes (the platform file's card markers);
`/etc` 242 free clusters of 16 KiB, as the status read said; no `/etc/alboot`.

### 26.5 The app's first RAM-only try, and its report read back (A7 IV, 2026-12-14)

On the owner's word, from the SD loader screen (developer mode, the card key typed in: the public half of the key that
signed the card file on the camera, card sequence 11), after a cold boot with the dial on STILLS and the CFexpress card
with that file in slot 1.

The first press was refused before anything was sent: the core then refused a job that writes when the model query
answered only busy, and this camera answers it busy every time while it shows "Check the connected device" (26.4). The
model now comes from the camera's USB descriptor when the query is busy: its product name, which the camera sends itself
when it is plugged in (`model_check` in `apps/desktop/src-tauri/src/loader.rs`; "ILCE-7M4" on this camera). A job that
writes still needs one of the two to name the body; the loader's libraries still check /version.txt themselves. The
interface now shows the core's reason for a refusal before any step, not the generic step text.

The second press, 10 minutes after the cold boot, one session: part 1 (52,528 bytes; 48,636 on the RAM disk, read
back), part 2 (54,288 bytes; the gate, 97,272 bytes, its SHA-256 this build's), the starter (8,936 bytes: application
process 514, parent 1; the card key set; gate process 985 started). The camera then stayed on USB id 054c:096f (as after
every session that evening) until the owner replugged the cable 11 minutes later; the fetch then read the gate's final
report (6,714 bytes) and deleted it.

The gate's report, from its start at 630.87 s of uptime: the application handed over as process 514 (this body's fact,
the same); the installed loader not there; Sony's check over at 635.74 s; counters none; the card driver up at once (the
card's first sector read), Rule A not counting (a card there); the card `nvme0n1p1`, exFAT, `ALANTERN.BIN` 204,800 bytes,
the bundle sound and for this camera, signed by the typed key, sequence 11, 10 modules; signs of a sleep: count 1,
the log's clock at 613.548 s; a try note; INJECT (stub at 0x408950, both slots made in 0.24 s); the loader's own
coprocessor writer, its buffer 128 KiB; looked at 637.65 s, landed at 637.78 s: **applied 9, skipped 1 (ogmenu-pal-v7: the
camera is NTSC), of 10**: big6-v1, ppitems-blk-v2, ppitems-v2, lcdcycle-v7, dsqmenu-v5, ogmenu-v7, nrsoff-v1,
dmmwb4688-v1, lcdfill-v2; the coprocessor 5 jobs; try notes cleared after 60 s; the gate stays for the battery session
and puts back the 3 WAKE modules after each switch-on. As the T8 run of 26.1, now through the app.

### 26.6 The app's first install (A7 IV, 2026-12-14)

On the owner's word, after he had looked at the try and cold booted. A status read first (the screen's Install waits for
one): no loader, no claim, no lock, no RAM-only try's lock, no gate running (so the cold boot was made), `/etc` 242 free
clusters. The camera came back to Mass Storage by itself 66 s after that session. Then the install, one session at
23:39: part 1 (49,368 bytes; 45,476 on the RAM disk, read back), part 2 (51,128 bytes; the installed gate, 90,952 bytes,
its SHA-256 this build's), the install library (16,544 bytes, the card key in its key field). Its report: the card key
set; the staged gate this build's; `/etc` 242 free, 27 needed with the spare; the claim made (no gate starts in this
battery session); `/etc/alboot` and `ctr` made; the gate and the hook on flash hash as built, the key on flash is the key
field's; the load line written last and read back. As the install of 26.1, now through the app. ArcaneLantern Boot 1.8
is installed on the owner's A7 IV again; it starts by itself from the next battery pull. Uninstall it before any firmware
update, settings reset or service command.

Then the owner's battery pull ("the install works fine"), and a status read from the app at 23:41: the load line this
loader's, the gate (90,952 bytes), the key and the hook on flash as built; `/etc` 231 free clusters (as at 26.3); the
claim and the lock there, gate process 913 running; the gate's report: started at 22.24 s of uptime, the card
`nvme0n1p1` with card sequence 11 sound, INJECT, landed at 28.59 s: applied 9, skipped 1 (ogmenu-pal-v7, NTSC), of 10;
try notes cleared at 89.03 s; it stays for the battery session.

That read showed an interface bug: the screen said "Something else is there". The status library prints the load line's
file as it is, its newline too, so "= this loader's" stands on the next line; the interface read only the first line.
`statusFacts` (`apps/desktop/src/lib/loader.ts`) now reads the entry up to the folder's line, with a test in the camera's
own form. The camera stayed on USB id 054c:096f ("USB Bus-powered Device") after that session, as after the try's: after
the three sessions with no gate running (22:55, 23:03, 23:37) it came back to Mass Storage by itself within 3 minutes.
It is a HID-class device on that id. The app now names it instead of saying no camera is connected: the engine's
`BETWEEN_PIDS` (`find_between`, `none_found`), the Camera screen's "Between USB modes" (wait, or unplug and plug the
cable in again), and the code `CAMERA_BETWEEN` for a loader job that finds only it. Checked at 23:50 with the camera on
that id: Detect camera showed it, and Read status ended at once with that code, nothing opened on USB.

After the owner's replug, a status read at 23:53: the screen said "ArcaneLantern Boot is installed" (the `statusFacts`
fix holds on the camera's own report). The loader's files as before; `/etc` 231 free; no counters. The gate's report was
from a new start since 23:41, with only the SD card in (`mmca1`, 64 GB; no CFexpress card): a card driver up at 31.42 s,
Rule A "a card is there: the no-card count is none", no `ALANTERN.BIN` on either card node, so "END: nothing applied",
and the gate ended (gates running 0). The loader's normal answer to a card without the file, as designed: a card
without the file does not count towards removal.

## 27. Version 1.8 on every body: the RAM-only route first (2026-12-15; groups A and B emulated, none run on a camera; group C: the core does not run there)

The owner's plan of 2026-12-14 (P): every body gets 1.8's RAM-only try, and the app offers it to testers before any camera of
that body has confirmed it. Nothing in the loader's sources changes; each body is only data (its `platform.json`).

### 27.1 What a body needs, and what is not read yet

`catalogue/platform/recipe.py` reads a body's facts out of its own files (im.elf, libMWF.so, libsencore.so, appFw.so). The hand-kept
inputs are another matter. The camera application's process id and the card driver's markers are read only on a camera; without
them the body has the RAM-only route (section 16: the starter hands the gate the id). The coprocessor's facts (the readable range,
the memory manager's pool, the av-cam window, the areas the camera saves, the unit record's fields) were read for the A7 IV from its
USB kit's runs and its update. For the other bodies they are not read. So that a first try needs none of them:

- `inputs.coprocessor` may be **null**: not read for this body. The recipe accepts it (the app and marker inputs still say where they
  were seen).
- `build.py` then gives the writer **no window and an empty read range, pool and av-cam window** (all zero), and records
  `coprocessor_known: false` in the build's pins. Nothing in the core changes. The gate refuses every coprocessor look, check and write
  (`cp_rd`, `cp_wr`, `av_rd`, the CHECK record), and the policy refuses a bundle with a coprocessor write (no window).
- `catalogue.py card` refuses any coprocessor or av-cam record for such a body, so a card made by the catalogue never asks the gate to
  start the writer there (`uses_cp`). A body's coprocessor features come when its facts are read and a design has run on it.

RULES section 1 (writes only inside compiled windows) and section 2 (physical memory: only the fixed windows and the one buffer) hold
with no window at all. The A7 IV's 1.8 build is unchanged: `build.py ILCE-7M4/6.02 --expect` gives `expected_1.8_ab734c95.json`
byte for byte (15 files).

### 27.2 The catalogue offers a loader only after the emulation

Until now the catalogue file said a body had the loader as soon as it had a sound `platform.json`. Now `catalogue.py compile` gives
a body's `loader` only when `loader/bodies/<MODEL>/<FW>/expected_*.json` is there too (RULES section 5, item 1: the emulation
passed on that build's exact files), and lists those builds (`builds`: version and build id). The app offers the RAM-only try or
install from that alone (`loaderOffer`), so no body is offered a loader whose build has not passed.

### 27.3 Group A, built (2026-12-15)

`platform.json` with the facts read from each body's own files, the process id and the markers not read, the coprocessor null; then
`build.py MODEL/FW --firmware <its update>`: alboot 1.8, build ab734c95..., the RAM-only route only, every check of the build passed.

| Body | Firmware | Facts | Build | Whole emulation (`loader/emu/`, 2026-12-15) |
|---|---|---|---|---|
| A7C II (ILCE-7CM2) | 2.01 | read from its files | built, RAM-only | PASSED, 50 checks; Big 6 + 5 test modules |
| FX2 (ILME-FX2) | 1.01 | read from its files | built, RAM-only | PASSED, 50 checks; 5 test modules |
| ZV-E1 | 2.02 | read from its files | built, RAM-only | PASSED, 50 checks; 5 test modules (zero tail not lent) |
| A7S III (ILCE-7SM3) | 5.01 | read from its files | built, RAM-only | PASSED, 50 checks; Big 6 + 5 test modules (zero tail not lent) |
| A6700 (ILCE-6700) | 2.00 | read from its files | built, RAM-only | PASSED, 50 checks; 5 test modules |
| FX30 (ILME-FX30) | 6.01 | read from its files | built, RAM-only | PASSED, 50 checks; 5 test modules (zero tail not lent) |
| FX3 (ILME-FX3) | 7.02 | read from its files | built, RAM-only | PASSED, 50 checks; 5 test modules |
| FX3A (ILME-FX3A) | 2.02 | read from its files | built, RAM-only | PASSED, 50 checks; 5 test modules |

Each pass wrote the body's expected list and a copy of its result in `bodies/<MODEL>/<FW>/`, so the catalogue now offers all eight
the RAM-only try (their plan cell `loader` is `emulated`), and `build_all.py` packs their builds for the app: with the A7 IV, nine
bodies, each fresh build SAME as its list. None of the eight has run on a camera. The build tools need `ziglang==0.13.0`
(requirements-build.txt) in the Python that runs `build.py`.

### 27.4 The emulation made general: `loader/emu/` (2026-12-15)

The earlier harness was the A7 IV's own. Its stand-in, layout and cases held the A7 IV's numbers, and it used private test designs.
`loader/emu/` is that harness made general and public. Every number comes from the body's facts and files:

- **`model.py`** makes the camera application's memory from the body's own files, as the dynamic loader maps them (RELRO read only,
  libMWF.so's two GOT words relocated).
- **`stand_in.c`** reads all it needs of the body from `body.txt`. It opens the physical-memory file only for a body with windows.
- **`reference.py`** builds the loader's own interpreter with the body's header and runs it on the model.
- **`cards.py`** makes the cards: the catalogue's modules for the body, and five test modules made from its own appFw.so, signed
  with an emulation-only key.
- **`inner.py`** holds the RAM-only cases. `loader/emu/README.md` lists them.

The cases of the writer and of the installed route are not ported yet. `emu.py` stops for a body that has coprocessor windows, so
the A7 IV keeps its earlier result (100 checks).

**appFw.so's zero tail.** The interpreter lends the zero bytes after appFw.so's code only when they run to the end of their page
(`core/appmem.c`, `app_where`, core API 4). On three bodies the next segment's bytes start inside that page, so that tail is not
lent: ZV-E1 (123 bytes), A7S III (1,185 bytes) and FX30 (1,035 bytes). On the A7 IV, A7C II, FX2, A6700, FX3 and FX3A the tail runs
to its page end. A module with code for those three bodies puts it in the code slot instead (as the De-Squeeze menu does). The
cards follow this rule, and each result notes it. Lending a short tail would be a change to the core, so a new build: the owner's
decision.

**What a pass is.** `emu.py MODEL/FW --firmware <its update> --record` builds the body's loader and checks the kit (its pins; the
RAM-only route's 7 files; one empty key field). It makes the cards and checks them with `alb.py` under the body's policy, and builds
the reference. Then it runs the starter, ram and switch cases in WSL (36 checks). Last, it compares memory: each card's pages of
the camera application, and the two slots, against the reference byte for byte; and for the cards that are refused, the watched
pages against the camera's own. Only a run with every check passed writes `bodies/<MODEL>/<FW>/expected_1.8_ab734c95.json` and a
copy of its result beside it. `catalogue.py` offers a loader to a body only with that list (`compile`, `slots`), and
`build_all.py` packs only those builds for the app.

**A7C II 2.01: PASSED 2026-12-15, 50 checks** (36 in WSL, in 487 s). The catalogue's Big 6 module and the five test modules
applied as the reference did, and memory equals it byte for byte. The gate killed while it writes left no torn place (8 places,
7 new when killed). The A7C II's loader plan cell is now `emulated`, and so is that of the seven others that passed after it (27.3). The app offers it the RAM-only try and the probe; there is
no status read or install, because a RAM try installs nothing. A fresh build gives the recorded list (`build.py --expect`:
SAME, 7 files).

Two of the harness's checks were too weak and were fixed before this pass. The byte-for-byte comparison now covers appFw.so's
own pages as well as the slots. The killed-gate case now kills the gate once the card's first place holds its new bytes, not
before any write. One run had waited for ever: the gate waits while any process's command line holds `fserr.sh` or `dosfsck`,
and the harness had passed Sony's script under that name. It now goes in as `sony_check_script`.

**The other seven of group A: PASSED 2026-12-15**, each 50 checks (36 in WSL, about 485 s each), in one sequential run: FX2, ZV-E1,
A7S III, A6700, FX30, FX3, FX3A. On the ZV-E1, A7S III and FX30 the test card's code went in the code slot (their zero tail is not
lent). The catalogue's Big 6 module was in the A7S III's card; the others' cards held the five test modules only, as the catalogue
has no feature for them yet. The RAM-only bodies' builds hold the probe and the try only: the app's core says so for a status read
or a remove there (`prepare`), and the SD loader screen offers neither.

### 27.5 Group B: emulated (2026-12-15)

The seven bodies whose facts had not been read. For each: `platform.json` from the recipe (the same RAM-only inputs as group A:
no process id, no markers, the coprocessor null), `build.py` (alboot 1.8, build ab734c95..., the RAM-only route, 7 files), its main
initrd unpacked read-only into WSL, and the whole emulation with `--record`, one body after another.

| Body | Firmware | Facts | Whole emulation (`loader/emu/`, 2026-12-15) |
|---|---|---|---|
| A7R V (ILCE-7RM5) | 4.00 | read from its files | PASSED, 50 checks (36 in WSL, 482 s); Big 6 + 5 test modules |
| A7CR (ILCE-7CR) | 2.01 | read from its files | PASSED, 50 checks (483 s); Big 6 + 5 test modules (zero tail not lent) |
| A1 (ILCE-1) | 4.00 | read from its files | PASSED, 50 checks (483 s); 5 test modules (zero tail not lent) |
| A1 II (ILCE-1M2) | 4.00 | read from its files | PASSED, 50 checks (485 s); 5 test modules |
| A9 III (ILCE-9M3) | 4.00 | read from its files | PASSED, 50 checks (483 s); 5 test modules |
| ZV-E10 II (ZV-E10M2) | 1.02 | read from its files | PASSED, 50 checks (483 s); 5 test modules |
| FX6 (ILME-FX6) | 6.02 | read from its files (new `firmware.toml`) | PASSED, 50 checks (483 s); 5 test modules |

Each pass wrote the body's expected list in `bodies/<MODEL>/<FW>/`; the seven plan cells `loader` are now `emulated`, and
`build_all.py` packs sixteen bodies for the app (the A7 IV and fifteen with the RAM-only try), each fresh build SAME as its list.
None of the fifteen has run on a camera. The killed-gate case found no torn place on any of them.

**What was new.**

- **Two more bodies do not lend appFw.so's zero tail** (27.4): the A7CR (1,225 bytes) and the A1 (268 bytes); their test cards
  make no tail write. The A7R V, A1 II, A9 III, ZV-E10 II and FX6 lend theirs.
- **The FX6 runs on its initrd.** Its main initrd has no `setup_rootfs` and no `/rootfs`, so it never pivots to nflasha7 (which
  this update does not carry); its `/version.txt` is the initrd's own (`49186_18.2026091001`). The catalogue's `firmware.toml`
  needs that line as a file of the extracted update, so a copy sits beside the image as
  `0700_part_image/dev/nflasha3/initrd.img.unpacked/version.txt` (the convention the updater part already uses), named with
  `catalogue.py firmware --version-txt`; the other files are named with `--file NAME=PATH` under nflasha15.
- **The FX6's libMWF.so** puts the monitor's two words 8 bytes lower than the other bodies (`fpUserFunc` 0x6ae08,
  `argUserFunc` 0x6ae10). The recipe reads them from the file; nothing in the loader changes.
- **The FX6's model name over USB is not read.** Its kit and the catalogue say `ILME-FX6`. If a camera reports another name, the
  app finds no body for it and offers nothing.
- `catalogue.py firmware` now refuses a named file that is not there in plain words (it ended in a Python traceback).

The app's test of a body without a loader build now uses the A7 III 4.04 (group C), as every body of groups A and B has one.
Group C (A7 III, A7C) is next: whether the loader's core runs there is the question to answer first (plan, package P).

### 27.6 Group C: the core does not run there (2026-12-15)

Package P's question for the A7 III (ILCE-7M3 4.04) and the A7C (ILCE-7C 2.03): does the loader's core run there? These two are
the older platform (BIONZ X: four Cortex-A5 cores without NEON, Linux 3.0.27). Read from their updates' own files, nothing run:

| | The A7 IV and groups A, B | The A7 III 4.04 and A7C 2.03 |
|---|---|---|
| Programs and libraries | 64-bit ARM (AArch64) | 32-bit ARM: every program of `bin/`, every library read, the kernel modules |
| `im.elf` | fixed address, zero bytes after its code | fixed address (0x8000), 576 zero bytes after its code in its last page: the same shape |
| `libMWF.so` | `MonLib::fpUserFunc` / `argUserFunc`, 8-byte words | the same two symbols, 4-byte words in its zero-filled data: the same routine, 32-bit |
| `libsencore.so` | `dmm_alloc(unsigned, unsigned*)`, `dmm_free(unsigned)`, `sen_dma_transfer` | `dmm_alloc(unsigned long, unsigned short*)`, `dmm_free(unsigned short)`; no `sen_dma_transfer` |
| `appFw.so` | the application's code (a card's code slot) | not there: the application's code is in `libObj.so` (about 20 MB) |
| Kernel | `suspend_stats` and `/dev/kmsg` records (1.7/1.8's signs of a sleep) | 3.0.27: no `suspend_stats` anywhere in its image; reading records from `/dev/kmsg` came with Linux 3.5 (not checked on a camera) |

The recipe's reader stops at the first file (`not a 64-bit little-endian ELF file`), and that is the answer: **no**. The core is
built for `aarch64-linux-gnu` only; its stub, hook and writer are AArch64 assembly, and `build.py` reads its system calls back as
AArch64. A `platform.json` cannot make it run on a 32-bit body; that is a port, not data.

What a port would take (none of it started):

- the core, the stub and the hook built for 32-bit ARM (Cortex-A5 without NEON, as the A7 III kit's helper libraries are built),
  `build.py`'s system-call reader and the recipe's file reader for 32-bit files, and the system-call lists again;
- a code slot in place of appFw.so's zero tail (in `libObj.so` or another library);
- no coprocessor writer as built: its three `libsencore.so` functions are not there in that form; the A7 III kit writes the camera
  core's memory through `/dev/mem` directly;
- new signs of the power switch for 1.8's wake answer, since neither sign it reads is there on that kernel; whether the power
  switch of these bodies is a sleep at all is not known;
- the emulation (`loader/emu/`) under 32-bit ARM user mode, on those bodies' own files.

The way in for a RAM-only try exists: the A7 III kit's helpers reach the camera through the same USB service session, as 32-bit
`libJit.so` libraries.

So the two bodies have no `platform.json`, no build and no plan cell `loader`; the app offers them no loader (`loaderOffer` gives
`none`), as before. **The owner's decision (2026-12-15): the port comes after the release.** The release goes without a loader
for these two; they keep their USB kits, and the 32-bit port is a piece of work of its own afterwards.

## 28. Kit designs into the catalogue (package K), and two things the emulation's model lacked (2026-12-15)

**The `kits` report.** `catalogue.py kits --kits-root DIR` (`catalogue/tools/kits.py`) reads every public kit's design files beside
the catalogue, writes nothing and reads no firmware. For each body it lists the kit's designs made for that firmware, what each
writes, whether a card could carry it there, and whether the catalogue has it with the same bytes. Its first run over the 18 kits:
335 designs, 8 of them in the catalogue (all 8 with the same bytes), 14 more a card could carry, 313 a card cannot carry. The
313 write the coprocessor where no window of the body's loader is for them (116), write `libmpr.so` (95), write the coprocessor's
program by its place in the file (89), write the av-cam image (10), write `libObj.so` (1), or could not be read (2). The A7 III and
the A7C kits have no designs folder.

**The converters and the importer for any body.** `words2mod.mp_module` takes the end of the body's first appFw.so segment
(it was the A7 IV's constant), `menu_bundle.source` takes the target body and finds a design's tables in the shared menu branch's
folder too (and in `AL_TABLES`, for a design whose tables are only in its own kit), and `import_design.py` no longer refuses
other bodies (a choice by NTSC or PAL stays the A7 IV's only). The A7 IV's seven features, imported again through the changed
code, gave the catalogue's inputs byte for byte.

**What came in.**

| Body | Feature | Design | Records | Status |
|---|---|---|---|---|
| A7C II 2.01 | desqueeze-menu | dsqmenu_c2_v1 | 85 | works over the USB kit (a tester, the owner's report 2026-11-29) |
| A7C II 2.01 | screen-cycle | lcdcycle_c2_v1 | 11 | fails over the USB kit (the owner's report 2026-11-29: C2 did not cycle) |
| FX2 1.01 | desqueeze-menu | dsqmenu_fx2_v1 | 75 | test (not run on a camera) |
| ZV-E1 2.02 | desqueeze-menu | dsqmenu_zv_v1 | 85 | works over the USB kit (Maximapple, zve1-open-gate-test pull request 27) |
| ZV-E1 2.02 | screen-cycle | lcdcycle_zv_v1 | 11 | test |
| ZV-E10 II 1.02 | desqueeze-menu | dsqmenu_zve10m2_v1 | 83 | test |
| A1 II 4.00 | screen-cycle | lcdcycle_a1m2_v1 | 12 | test |

Every place in appFw.so was checked against that body's own file when imported, and again by the recipe (`check --firmware-root`).

**What did not come in, and why.**
- `lcdcycle_a1_v1` (A1) and `lcdcycle_s3_v3` (A7S III): the importer refused them, because a write's old bytes were not what the
  recipe took for the file's. The recipe was wrong there, and both came in later the same day (28.1).
- `hevc25_v1` (A7 IV) and `hevc25_c2_v1` (A7C II), two instructions of appFw.so that record the XAVC S 4K 4:2:2 10-bit stream
  as HEVC: they needed a feature of their own, which came the same day (28.1).
- `animaleye_appfw_s3_v1` (A7S III): only half of the Animal Eye AF step; the other half writes the coprocessor's program
  (`cpapp-b.bin`), which no card reaches.
- The A7 IV kit's `dsqmenu_v7` and `lcdcycle_v5`: the catalogue holds the versions card 11 carries, which ran on the camera.

**The av-cam guards.** The preview cycle guards two words of the av-cam image. Those guards are in the kit's helper tables, not in
its design file, so the report counts the design as card-able, while `catalogue.py card` refuses it on a body whose coprocessor
facts are not read (every RAM-only body). The emulation's cards now leave such a feature off and its result names it
(`cards.py`): the screen-cycle of the A7C II, the ZV-E1 and the A1 II.

**The model of the camera application lacked two things.** The A7C II's first run with its De-Squeeze menu failed 9 of 50. The
loader's interpreter, run on the model, answered UNREAD at the menu's first tree record: the maps Sony's start-up builds were not
there. With them, it answered OTHER at the menu's 20 pointer records: on a camera those words hold relocated addresses, and the
model held the file's bytes. `model.py` now applies appFw.so's relative relocations (963,299 on the A7C II, in 3,336 pages; the
linker left each addend in place, so the file's word is the address less the load base) and builds the maps the card's tree
records name, with only those keys, each holding the value its record expects. The earlier passes stand: those cards held Big 6
and the test modules, and no record of theirs reads a relocated word of appFw.so or a map.

**Results.** The whole emulation (27.4), with the changed model, passed on the four bodies whose cards gained the menu, 50
checks each: the A7C II (Big 6, the De-Squeeze menu and five test modules), and the FX2, ZV-E1 and ZV-E10 II (the menu and five
test modules). On each, the menu's module applied as the loader's own interpreter applies it, its maps' values and pointers
included, and the memory the gate left equals the reference byte for byte; the cards left the screen-cycle off where the body has
it. The builds did not change (`build.py --expect`: SAME, 7 files), so the expected lists are the same; the results were written
again. Each of the four menus has an emulator run record of that day; the ZV-E1's also has its contributor's emulation and camera
run. The catalogue holds 19 feature files and 29 run records; `check --firmware-root` makes every feature file again from the
cameras' own files, and every exported feature passes `alext check` under a neutral name. None of these cards has run on a camera.

### 28.1 HEVC at 25p, the A1 and A7S III preview cycles, and the rest of a page (2026-12-15)

**HEVC at 25p** (`catalogue/features/hevc-25p/`, class code, the shared records recipe). The file format XAVC S 4K picks the
recorder's video parameter set 2 for 4:2:2 10-bit (AVC); set 7 is the same with HEVC. Two instructions become `mov w0,#7`: one on
the record path (`mpr_SetMovieRecParam`), one on the status path (`convert2MovieMainParams`). yanispap found both on a PAL FX2
and recorded with them (FX2 kit, pull request 19): HEVC 4:2:2 10-bit at 25p, 4K and 5.7K, put back without a battery pull.

| Body | Design | Records | Status |
|---|---|---|---|
| FX2 1.01 | hevc25_fx2_v1: the places and guards of the FX2 kit's steps rdD and s25D | 8 | works over the USB kit (yanispap, 2026-11-28) |
| A7 IV 6.02 | hevc25_v1 | 222 | test |
| A7C II 2.01 | hevc25_c2_v1 | 365 | test; no card carries it (two av-cam guards; a card carries its second version: section 46) |

The FX2's two steps guard a whole function each by its SHA-256, with the changed word as stock. The FX2's records keep that
guard as plain guard records (the function's bytes without the word, in pieces of at most 4096 bytes); before they were written,
both SHA-256 values were checked against the FX2 1.01's own appFw.so. The A7 IV and A7C II designs come from their kits' tables,
which also guard two av-cam words, so a card carries them only on the A7 IV. The converters now use such tables on the A7 IV
too, for a design that is not one of card 11's (the A7 IV's seven features imported again: the same inputs). yanispap is credited
in NOTICE.

**The rest of the first segment's last page.** The importer refused the A1's and the A7S III's preview cycles because the recipe
took every byte after appFw.so's code, up to the end of its page, to be zero. The camera maps that page from the file, so it holds
the file's bytes: zeros on the A7 IV, where the next segment's file bytes start on a later page, but on the A1 and the A7S III
those bytes start inside that page (the A1's code ends at 0x47aa784, its next segment's file bytes start at 0x47aa890), so the page
holds a copy of them that nothing reads at that address. Both kits' designs recorded those bytes as the old bytes of their routine,
and they were right. `records.Stock` now reads the file's bytes there (zeros past the file's end), with a test; every feature
file made before is the same. The loader still does not lend that place on those bodies (27.4), and the cycles guard two av-cam
words, so no card carries them there: they are catalogue data, `test`, until a version puts its routine in the code slot and the
body's coprocessor facts are read. The A7S III's second version stepped the preview on a tester's camera over the USB kit; the
catalogue holds the third, which has not run.

**The `kits` report** also reads a design that names its one file only by its SHA-256 (two `sites` designs of the FX30 and ZV-E1
kits, both `libmpr.so`). Over the 18 kits: 335 designs, 19 in the catalogue (all with the same bytes), 3 more a card could carry
(the A7 IV's `dsqmenu_v7` and `lcdcycle_v5`, not card 11's versions, and the half step `animaleye_appfw_s3_v1`), none unread.

**Results.** The FX2's card gained HEVC at 25p (the only new feature a card carries on a RAM-only body here), so its whole
emulation ran again with the changed recipe: ALL PASS, 50 checks. The card held the De-Squeeze menu, HEVC at 25p and five test
modules; both HEVC instructions were written after their guards held, as the loader's own interpreter writes them, and the memory
the gate left equals the reference byte for byte (17 pages: 15 of appFw.so, 1 of its maps). The build is the same (`build.py
--expect`: SAME), so its expected list is unchanged; the FX2's HEVC has an emulator run record of that day. The A7 IV's HEVC is not
emulated: the loader's interpreter test takes the kit's pb designs only, and the A7 IV is not a RAM-only body of `loader/emu/`.
The catalogue holds 24 feature files and 31 run records; `check --firmware-root` makes every feature file again from the cameras'
own files; 229 catalogue tests pass; every exported feature (9) passes `alext check` under a neutral name; the app's checks pass
and `build_all` packs 16 bodies, each SAME. None of these cards has run on a camera.

## 29. The Open Gate menu on every body (package M; started 2026-12-15; none run on a camera)

The A7 IV's block (`ogmenu_v7`) is now a builder for any body: `catalogue/features/open-gate-menu/src/ogmenu.py` reads a body
file (`src/bodies/<MODEL>-<FW>.toml`: every place the block uses in that body's camera application, its coprocessor places, and
its open-gate states as the names of its kit's steps), checks each place against the body's own files, reads the kit's state
tables, and compiles `menu.c` into one module per family (NTSC, PAL). The places were found in each body's firmware by Arcane
Lantern's research tools, with each method first giving the A7 IV's own values on the A7 IV; the body file says how each was
found. A state's rows are its kit's default apply, with that state's own status (`test` until a tester reports, the A7 IV's
`works`).

What the builder learned on the way:

- **No raw write buffer step.** The A7S III, A7R V and A7CR kits keep the stock buffer; the block then has no memory-manager
  code at all (`HAVE_DMM 0`), and its cases check the other paths (a commit on stills and on movie, the power switch's put-back
  of the libmpr.so words without it).
- **Two stored records.** The A7R V and A7CR kits write the stored records of both full-frame 4K drive modes (0x8c0, 0x880), each
  in the camera's timing variant (60 Hz, 50 Hz). A family names the second mode (`mode2`); the block finds both records, writes
  both, and puts both back when a write fails.
- **Steps on top of steps.** The A7R V's state is its kit's `open_gate_full` without De-Squeeze: a sensor step, then a fine window
  over the same tables (level 16), then the output size; the encoder side, then XAVC S-I. A level may name several steps; a later
  step's change to a byte an earlier step wrote takes the earlier step's stock. The block's order check now counts a coprocessor
  line that both levels write as written in both phases (two A7R V cases failed before that: the window's words share 64-byte
  lines with the sensor step's bytes).
- **PAL formats.** Each PAL family allows XAVC S 4K only, as the A7 IV's does (there only XAVC S 4K has 25p); the other bodies
  follow it until a tester's camera says otherwise. (The A6700's and ZV-E10 II's took XAVC HS 4K too, until section 37.)

| Body | Modules | States | Block cases | Sony's menu code, per family | Loader 1.8 emulation (RAM-only) |
|---|---|---|---|---|---|
| A7 IV 6.02 | ogmenu_v7, ogmenu_pal_v7 | Off, 4K, 5.7K, 6.9K (PAL: Off, 4K, 5.7K) | 184 + 154 | 128 (control) | card 11 ran on the camera |
| A7C II 2.01 | ogmenu_c2_v1, ogmenu_pal_c2_v1 | Off, 4K, 5.7K | 154 + 154 | 133 | ALL PASS, 51 checks |
| FX2 1.01 | ogmenu_fx2_v1, ogmenu_pal_fx2_v1 | Off, 4K, 5.7K | 154 + 154 | 133 | ALL PASS, 51 checks |
| A7S III 5.01 | ogmenu_s3_v1 (NTSC only: its kit's open gate is 23.98p) | Off, 4K | 96 | 128 | ALL PASS, 50 checks |
| A7R V 4.00 | ogmenu_r5_v1, ogmenu_pal_r5_v1 | Off, 4K | 100 + 100 | 128 | ALL PASS, 51 checks |
| A7CR 2.01 | ogmenu_cr_v1, ogmenu_pal_cr_v1 | Off, 4K | 100 + 100 | 133 | ALL PASS, 51 checks |
| ZV-E1 2.02 | ogmenu_zv_v1, ogmenu_pal_zv_v1 | Off, 4K | 118 + 118 | 133 | ALL PASS, 51 checks |
| ZV-E10 II 1.02 | ogmenu_e10_v1, ogmenu_pal_e10_v1 | Off, 4K 3:2 | 129 + 129 | 133 | ALL PASS, 51 checks |
| A6700 2.00 | ogmenu_a67_v1, ogmenu_pal_a67_v1 | Off, 4K 3:2 | 129 + 129 | 133 | ALL PASS, 51 checks |
| FX3 7.02 | ogmenu_fx3_v1, ogmenu_pal_fx3_v1 | Off, 4K 3:2 | 100 + 100 | 107 | ALL PASS, 51 checks |
| FX30 6.01 | ogmenu_fx30_v1, ogmenu_pal_fx30_v1 | Off, 4K 3:2 (XAVC S 4K) | 106 + 106 | 107 | ALL PASS, 51 checks |
| FX3A 2.02 | ogmenu_fx3a_v1, ogmenu_pal_fx3a_v1 | Off, 4K 3:2 | 100 + 100 | 107 | ALL PASS, 51 checks |
| FX6 6.02 | ogmenu_fx6_v1 (NTSC only: its kit's open gate is 23.98p) | Off, 4K 3:2 (XAVC-I, XAVC-L) | 70 | 36 (its own framework) | ALL PASS, 50 checks (no PAL module) |

"Sony's menu code" is that body's own menu machine from its `appFw.so`, run in an emulator with the block installed: the item is
listed under Movie Settings in the body's product column, each state's row shows and is chosen through Sony's own getter, setter
and commit, the custom key's lists take the item. The A7 IV's own run is the control (its full checks are the A7 IV menu's own).
The loader emulation is 27.4's, with a card that carries the menu: the NTSC module applied after its WHEN record read the NTSC
state, the PAL module skipped, the memory byte for byte the reference's; its PAL alternative applies the PAL module. Every body
except the A7 IV has an emulator run record; nothing ran on a camera.

**The other menu frameworks.** The first six bodies above share one framework (the util_instance class with 369 slots: the A7 IV
branch with rows of 0x80 bytes, the A7C II branch with rows of 0xb8 bytes and pointer columns). The others differ: ZV-E1 352
slots, A1 II 346, A1 and A9 III 344, ZV-E10 II 341, A6700 313, FX3 / FX30 / FX3A 292, FX6 408. Slot numbers move, rows lose or
gain words, Sony's names for some functions are missing. A slot map per body aligns its util_instance slots with the A7C II's by
code (the same masked code, else the same shape), then by place inside gaps of equal length, then by the likeness of the
instructions in uneven gaps; on the ZV-E1 it gives all 15 slot numbers its contributors found by behaviour in Sony's menu code
(TaoirTTV, Maximapple: the ZV-E1 kit's De-Squeeze menu). With it the finder runs on the ZV-E1 2.02, and every place it gives
there equals the contributors' (dlsym, the system mode, the VDF layout call, the custom-key table and its Display Option group,
libObj's text maker); the six bodies above come out the same as before, key by key. The ZV-E1 differs from the A7C II branch in
five ways the block must follow: its rows have no alias word (text at +4, product columns at +0x1c; the same from +0x58), so its
start-up fills no option/alias maps; its custom-key groups hold 24 slots (28 elsewhere); the key opens screen 0xc5 (0xd4
elsewhere, the same screen record); its option cache has no upper bound (the item's options must fit the cache); and it has no
"Shooting for HDR" leaf, so the item borrows the key events of the hidden "Viewfinder Magnifi." leaf, as the contributors' menu
does.

**Layouts in the builder.** A body file names its layout; the layout says the row size, where a row's text, help, product columns,
value and function pointers lie, the descriptor's product columns and row count, whether the start-up fills the option/alias maps
(`alias`) and the menu id / data index maps (`dmmap`), and the shift of the descriptor's and the page record's fields after the
product columns (`shift`). `pool.h` gets the offsets the block writes (`LEAF_ROWS_AT`, `LEAF_FN_AT`, `PAGE_KIDS_AT`, the row's),
so one `menu.c` serves every layout and the bodies done before compile to the same bytes (checked after every change: each done
body's modules equal its catalogue file's byte for byte, and the finder still gives its body file key for key).

- `a7iv`: rows of 0x80 bytes, functions by index (the A7 IV, A7S III, A7R V).
- `a7c2`: rows of 0xb8 bytes with function pointers (the A7C II, FX2, A7CR).
- `zve1`: the A7C II's rows without the alias word; no option/alias maps.
- `e10` (the ZV-E10 II): rows of 0xb0 bytes, 18 product columns, the row count at +0x50; no menu id / data index maps (a menu id
  is its data index: `HAVE_DMMAP 0`); custom-key groups of 23 slots; no De-Squeeze leaf, so the rows follow the hidden "Viewfinder
  Magnifi." leaf and the item borrows the key events of the hidden "Write IPTC Info" leaf. Its kit's sensor step writes the stored
  records of five 4K drive modes (which one Sony's 24p picks was not traced): a family may name more modes (`more`, up to six), and
  the block finds, writes and puts back each record (`NMORE`).
- `a67` (the A6700): the ZV-E10 II's with 10 product columns, so the leaf's and the page record's fields after the columns sit 0x10
  bytes earlier and rows are 0xa0 bytes. Its text ids differ from every other body's (the page is found by its title's text), and
  its dialog handler is a chain of compares without the range test (the site is the chain's last compare; the new target is the Rec
  Frame Rate item's path, which opens the same dialog).

A text file of the FX3's kind (format 0x0f: more than 256 KB of records) has a longer index (16-bit offsets, then pairs of 16-bit
words); the research tools now read it (11,557 texts on the FX3, FX30 and FX3A, where they read 4,082). The FX3 family's records
are in the file, 0x20 bytes shorter after byte-wide product columns, but its menu items and options are looked up in plain arrays
indexed by number, full to their last entry, so there is nothing to insert into: the plan there is to take over the hidden
"Viewfinder Magnifi." leaf and its two rows (the FX3 family has no viewfinder), as the ZV-E10 II kit's De-Squeeze menu does.

**The FX3 family, built (`fx3`, 2026-12-15).** The block takes the hidden leaf over (`HAVE_TAKEOVER`). Its install checks that
the leaf array's entry for the leaf's number (792) and the option array's entries for its two rows (0x93b, 0x93c) still point at
the file's leaf and rows, and that Sony's number -> page table (read-only, in the first segment) still gives the leaf's top-level
page (Finder/Monitor, 0x33); any other answer is install state 8 and nothing is written. Then it points the option entries at its
own rows and the leaf entry at its own descriptor (rows first, the leaf last; each read back, all put back if one does not read
back: state 10), and through /proc/self/mem writes the Movie Settings child entry, the table's entry (0, the page of Movie
Settings' children) and the page's count last; a write that does not read back puts the page, the table word and the arrays back
(state 12). Finder/Monitor still shows nothing: Sony's page walker hands each entry's own leaf pointer (the file's hidden leaf) to
the per-entry visibility, so the item shows only under Movie Settings. No custom-key tables are known on this branch, so the item
has no key assignment (`HAVE_CKEY 0`; the other bodies' code is unchanged and their modules build byte for byte as before). Sony's
dialog handler here tests its screen first and calls its check on two paths only; the site is the last `b.ne` to the path that
ends in Sony's assert, the new target the Rec Frame Rate item's path. Sony's menu code of the FX3 (`util_instance`, 292 slots, the
slots read from their code) runs with the block: Movie Settings lists the item last, Sony resolves its number to the block's
descriptor, title and screens, puts it on the page and tab of Movie Settings' children, lists, shows and picks its rows through
its own pick and enter (the block's set with the row's value, its commit with the option's number), and the refusals (libObj, the
text maker, the count, the slot, an array entry or the table word not the file's, /proc/self/mem, a write that moves nothing,
applied again without a cold boot) leave the arrays, the table and the page as in the file.

The finder has an FX3-branch path: every place from the records and the code, the FX3 7.02's own values checked first. On the FX30
6.01 and FX3A 2.02 it finds the same structures (the same slot numbers; on the FX3A most places at the FX3's addresses). The FX3A's
product column is not in its file (the camera sets its product index at start-up): its leaves carry the FX3's eight product columns
byte for byte, only columns 6 and 7 show the cinema line's items (Log Shooting, Cine EI), and 7 is the FX30's, so the FX3A's body
file says 6 (with another column the item would only stay hidden). The FX30's row applies in XAVC S 4K only: its testers' XAVC HS
4K 4:2:2 restarted the camera when recording started.

**The FX6, built (`fx6`, 2026-12-15).** The FX6's menu code is a framework of its own (util_instance with 408 slots, objects built
on the stack): leaves of 0xe0 bytes with their functions as pointers (+0x68 predicate, +0x70 getter, +0x78 setter, +0x80 and
+0x88 value, +0xc8 availability) and their rows behind a pointer (+0x40; the count at +0x3c), rows of 0x88 bytes with one byte per
product column (seven), each row's value at +0x38. Sony fills the same containers as on the ZV-E10 II (leaf, option, option ->
leaf, leaf -> group; a menu id is its data index), so the item is a new leaf (0x62f; options 0x164e, 0x164f, since section 38 0x1638 to 0x163a: free in every
table Sony's start-up fills), put in with Sony's own inserters. Its page is Rec Format (sub-page 0x55, under Project), whose children are
an array of 24-byte entries {number, leaf, 0} behind a pointer, with the count beside it, full to its last entry: the block copies
the 12 entries into its data, adds the item last, and through /proc/self/mem writes the pointer first, then the count, each read
back (a write that does not read back puts the pointer back: state 12). Sony also caches each leaf's flags and value and each
option's flags in two arrays that its start-up fills once: the install refuses unless the item's entries are still zero (state 8)
and fills them as Sony's fill would, and Sony's own per-leaf refresh then keeps them. The hook is Rec Format's Back leaf's
predicate (Sony's "always"), which becomes the block's `og_page_vis`: it installs on the first call and answers 1 as before.
The titles go through the FX6's text table (libuxengine.so's resource manager, liblibra.so's `registerText`); row 0 keeps Sony's
own Off.

The FX6 has no stills mode and no File Format word, so a state is allowed by six setting words of Sony's model instead
(`format_words`, `FMT_WORDS`): Codec XAVC-I or XAVC-L, Video Format 3840x2160P, Frequency 23.98, Imager Scan Mode FF, S&Q Motion
off, Proxy Rec off (the kit's settings); a word that does not allow it refuses the state with that word's bit. The kit's steps
(the raw-buffer memory step, the sensor, the encoder, the output size) are written in the kit's order and put back in the reverse
order (`RANKED`: a family names its `order`); spans of different steps are never merged. The first two versions wrote while the picture
ran, where the USB kit writes with it stopped (one session). Since `ogmenu_fx6_v3` a choice goes in with the picture stopped too (section 37).
It stays `test` until an FX6 reports.

Sony's menu code of the FX6 runs with the block (its start-up initializer, the model's static initializers that build the model
lock's maps, the cached view's constructor that fills both caches): Back's child check installs the item, Rec Format lists Sony's
children as before and the item last, Sony resolves the item's number to the block's descriptor and rows, shows every row in the
FX6's product column (2), answers it selectable, and its refresh keeps the item's cache entry. Two set paths reach the block:
setting the leaf's value (slot 12) and setting by option number (slot 14: the option -> leaf map, the row with that number, the
leaf's setter with the row's value); both commit the right row. Which one the screen takes when a row is picked is not traced.
The refusals (count or list not the file's, a cache entry not zero, the text maker or the resource manager missing, a dead
inserter, /proc/self/mem, a write that does not read back) leave Rec Format as in the file. No custom-key tables are known on
this branch: no key assignment.

**Bodies without the menu in this release.** The A1 4.00, A1 II 4.00 and A9 III 4.00 have no open-gate state that has not failed
on a camera (the A1 and A1 II kits' sensor steps restarted their cameras through the coprocessor's forced exception; the A9 III
open gate stops at the read-out front end), and the A7C has no open-gate state at all: each gets the menu when its kit has a
state that is at least not known to fail. The A7 III has none of the loader (27.6): its menu waits for the 32-bit port.

## 30. The Log and gamut rows on every body (package PP, 2026-12-16; none run on a camera)

The A7 IV's rows' block (`ppitems_v4`) is now a builder for any body: `catalogue/features/log-gamut-rows/src/pp.py` reads a body
file (`src/bodies/<MODEL>-<FW>.toml`), checks every place against the body's own files, makes the Log R / Log A4 curves and the Wide
Gamut R / Wide Gamut A4 matrices from that body's own S-Log3 table and S-Gamut3 rows (`tables.py`), and compiles `menu.c` into two
modules (the block, then the jumps). The places were found in each body's firmware by Arcane Lantern's research tools, each method
first giving the A7 IV's own values on the A7 IV. The A7 IV's file is now made the same way: its modules are the same bytes.

A body has the rows only where all of this was shown on its own files:
- **The block with Sony's own code.** The A7 IV's block cases (stage A: Sony's eight list helpers of that body beside the block's,
  every mode, filter and caller; stage C: the coprocessor side, guards and put-back) run on that body's block.
- **The curve.** That body's GetMainGamma, run on its coprocessor program, hands the Log R or Log A4 curve on where it handed
  S-Log3's, and every other variant comes out as before.
- **The gamut.** That body's colour matrix builder gives Wide Gamut R or Wide Gamut A4 for every S-Gamut3 code at 2800, 3200,
  5600 and 7000 K, and no other gamut code moves.
- **The save guard.** With the colour item's id at 0 in that body's save list, its save of all and its save of one item, run on its
  program, never write the colour item, and every other item still saves one at a time (its multi-write is the A7 IV's code
  instruction for instruction, the item check included). A save of all stops at the colour item
  (items 0 to 12): the items after it hold factory data (the A7 IV study), and on the four bodies with 21 items the two more are
  second copies of calibration items that the program only reads (a copy picker) and names to its service commands.
- **The loader.** Loader 1.8's whole emulation (27.4) with both modules on the card applies them as the loader's own interpreter
  does, the memory byte for byte.

What the builder learned on the way:
- **No profile list.** On the ZV-E1, ZV-E10 II, A1, A1 II and A9 III no list screen calls the row helpers: the block has no list
  return addresses there (`LR_LIST_*` absent) and the list keeps Sony's name for a profile set to a new row; the edit screens and the
  second screen show the new name.
- **A fixed flags order.** On those five, Sony's colour flags helper writes the profile record's flag bytes in its own order
  (12; 11 without key 7 when one feature is on, 11 without key 2 in modes 4 and 7), with no jump table by key. The block calls it
  through a thunk (its first four instructions, then on at + 16; x30 is the return into the block, which Sony's code wants) and
  adds the two alias rows' flags after the listed rows. 20 more block cases cover every mode and both feature answers.
- **Room for the alias flags.** Each of Sony's two callers of the flags helper keeps the flags in a 12-byte buffer it zeroes. The
  builder now proves on each body that the next two bytes are inside the caller's frame and nothing else of the caller's: no load
  or store with a known address reaches them, no address into them is made, and the only indexed read is the flag by row.
- **No Color Mode text.** Those five have no other text for a colour row in movie mode: the fill has one mode call and the filter.

| Body | Modules | Form | Block cases | Coprocessor (GetMainGamma form; gamut worst error; save of all with the guard) | Loader 1.8 emulation (RAM-only) |
|---|---|---|---|---|---|
| A7 IV 6.02 | ppitems_blk_v4, ppitems_v4 | list, rows flags, Color Mode text | 321 + 61 | A7 IV form; worst 0.0012; 13 of 19 | the A7 IV's card emulation (R3, 2026-12-14) |
| A7C II 2.01 | ppitems_blk_c2_v1, ppitems_c2_v1 | list, rows flags, Color Mode text | 321 + 62 | A7C II form; worst 0.0012; 13 of 19 | ALL PASS, 51 checks |
| A7CR 2.01 | ppitems_blk_cr_v1, ppitems_cr_v1 | list, rows flags, Color Mode text | 321 + 62 | A7C II form; worst 0.0011; 13 of 19 | ALL PASS, 51 checks |
| FX2 1.01 | ppitems_blk_fx2_v1, ppitems_fx2_v1 | list, rows flags, Color Mode text | 321 + 62 | A7C II form; worst 0.0011; 13 of 21 | ALL PASS, 51 checks |
| A7S III 5.01 | ppitems_blk_s3_v1, ppitems_s3_v1 | list, rows flags, Color Mode text | 321 + 61 | A7 IV form; worst 0.0015; 13 of 19 | ALL PASS, 50 checks |
| A7R V 4.00 | ppitems_blk_r5_v1, ppitems_r5_v1 | list, rows flags, Color Mode text | 321 + 62 | A7 IV form; worst 0.0011; 13 of 19 | ALL PASS, 51 checks |
| ZV-E1 2.02 | ppitems_blk_e1_v1, ppitems_e1_v1 | no list, fixed flags | 342 + 62 | A7C II form; worst 0.0015; 13 of 19 | ALL PASS, 51 checks |
| ZV-E10 II 1.02 | ppitems_blk_e10_v1, ppitems_e10_v1 | no list, fixed flags | 342 + 62 | A7C II form; worst 0.0014; 13 of 21 | ALL PASS, 51 checks |
| A1 4.00 | ppitems_blk_a1_v1, ppitems_a1_v1 | no list, fixed flags | 342 + 61 | A7 IV form; worst 0.0010; 13 of 19 | ALL PASS, 50 checks |
| A1 II 4.00 | ppitems_blk_a2_v1, ppitems_a2_v1 | no list, fixed flags | 342 + 62 | A7C II form; worst 0.0010; 13 of 21 | ALL PASS, 50 checks |
| A9 III 4.00 | ppitems_blk_93_v1, ppitems_93_v1 | no list, fixed flags | 342 + 62 | A7C II form; worst 0.0014; 13 of 21 | ALL PASS, 50 checks |

**Bodies without the rows.** The A6700, FX3, FX30 and FX3A have another Picture Profile menu, without these gamma and colour rows.
The FX6's coprocessor has no S-Log3 table of the form the rows replace. The A7 III and A7C have no loader this release (27.6).

**Still open.** Which S-Log3 variant each body's movie picture uses at each ISO was read on an A7 IV only (variant 6 at ISO 800 and
above); the other bodies are argued from the same table bytes and code. A camera's own read settles it. (Since then: the code that picks the variant has been run from all 11 files, and
seven of the bodies have a second version of the block. Section 48.)

## 31. The install rule in the app, and its Setup edition (package R4, 2026-12-16; run on the owner's A7 IV the same day: 31.1)

RULES.md section 5 holds the owner's rule for people who install with the app (his words of 2026-12-14). The app now keeps it,
twice: the Setup screen shows it (`apps/desktop/src/lib/setup.ts`, `src/pages/SetupPage.tsx`), and the core refuses an install
without it (`apps/desktop/src-tauri/src/trial.rs`). The screen has three steps and keeps Read status, Remove and Report on screen
the whole time:

1. **Your camera.** Find it, read its model and firmware, or choose them. The catalogue says what the body has: an installed
   build (the A7 IV), the RAM-only try only (fifteen bodies, 27), or no loader.
2. **Try it in RAM.** The app makes the person's card key once (the core keeps it on the computer and never replaces it), writes
   a try-out card with the features they pick (those that work on the body are ticked first; one the card cannot carry on that
   body, a coprocessor or av-cam record where the coprocessor facts are not read, is shown and cannot be ticked), runs the
   RAM-only try (typed word TRY), and reads the try's final report back. The person marks the try working, which opens the test
   report (the app sends nothing), and pastes the link of the issue they sent.
3. **Install.** It opens when the four conditions are met: the body's installed build is published, this camera's own try worked,
   it was marked working, and the link is an issue of the app's repository. The app writes the card for every start first (the
   same features, not try-out: an installed loader never applies a try-out card), then installs (typed word INSTALL).

**The card writer** (`src-tauri/src/card.rs`). A card is built from the catalogue file built into the app, exactly as
`catalogue.py card` builds it: `catalogue.py card-vectors` makes 102 cases (each feature alone, ordinary and try-out, and all of a
body's features together; 17 of them refused, all for coprocessor or av-cam records on bodies without coprocessor facts), and the
core's tests build every case again and get the same source or the same refusal. The card is signed with the person's key, checked
the loader's way (its policy: model, version line, core API, coprocessor windows, the application's files, try-out allowed only on a
try card) and written only into the folder the person picked, through a temporary file renamed into place; the app asks before it
replaces an `ALANTERN.BIN` and says whose it is.

**What counts as a try that worked** (`trial.rs judge`). From the gate's final report only: it ends with the RAM-only "applied"
line, either the END line of a gate that ends or the line a gate that stays for the battery session closes its first report with
(a card with WAKE modules, as the A7 IV's: 31.1); the card was signed by this computer's key; no line marks a fault; no module was refused or failed and none went
without a slot; at least one module applied or was there already; the counts add up; and the camera application stayed up the
minute the gate waits. A try that worked is kept in `card-key/tries.json` (body, firmware, the key's name, the time, the report's
SHA-256; never a serial number). An install with the app's own key is refused without a kept try for that body, firmware and key
and an issue link. A key typed in developer mode, on the SD loader screen, is the maintainers' route and is not held to the rule.

**Bodies with the RAM-only try only.** Install stays shut there and says why: the installed build needs facts only a camera gives
(the camera application's process id, the card's nodes); the first try's report brings them, the build is made, passes RULES items
1 to 5 and comes in a catalogue update, and Install opens then. A loader 1.9 whose installed gate takes those facts from the camera's
own try would remove that wait: a loader change, for later, on the owner's decision.

**Two editions, one codebase.** The full app has the screen as "Set up the loader". The Setup edition (`npm run setup:app`,
`setup:bundle`; `src/lib/edition.ts`, `src/SetupApp.tsx`, `src-tauri/tauri.setup.conf.json`) is that screen alone, named
"Arcane Lantern Setup 0.2.0" in its window; its build holds none of the full app's screens. Both editions keep the card key in the
full app's data folder, so both sign for the same installed loader.

**What ran.** The core's tests (47 after 31.1: card writer on every case, verdicts on emulated reports and on the camera's form,
the rule), the interface's 208 (the rule and its links, the screen's card check against the builder's refusals on every case), the
catalogue's 229, and both builds in a browser preview: the three steps, the lock shut at each missing condition and on a RAM-only
body, and the acted-out try, report and install. Then the whole screen on the owner's A7 IV: 31.1.

### 31.1 On the camera (A7 IV, 2026-12-16): remove, the RAM-only try, the install through the rule

On the owner's word, from the full app's "Set up the loader" screen (Windows, Zadig's driver), the CFexpress card in slot 1, every
start a cold boot with the dial on stills. The card went between the camera and a card reader for each write.

- **Status, then the remove (20:34, 20:36).** 1.8 was installed with the owner's key, and its gate had applied card sequence 11 at
  that start (9 of 10, the PAL menu skipped). The first Remove found the camera between USB modes after the status session and sent
  nothing; after a replug the remove library (4,520 bytes) deleted the load line first, then the counters folder, the gate, the
  key, the hook and `/etc/alboot`, each with code 0. The first remove from the app.
- **The card key and the try card.** The app made the person's card key. The owner chose all nine A7 IV features: the try card
  (try-out, card number 2, 11 modules, 221,184 bytes) replaced card 11 on the CFexpress card, after the app had said what was there
  (card 11, 10 modules, another key) and asked. A first write had gone into a folder that is not a drive's top folder, by a slip in
  the folder dialog; the app said so, and that file was deleted.
- **The first try (20:43).** One session: parts 1 and 2, the starter (application process 514, gate 982, the card key set from the
  key field). The camera came back to Mass Storage by itself 76 s later. The gate's report, read back at 20:45: the card signed by
  this computer's key, sequence 2, a try-out bundle; INJECT; the loader's own coprocessor writer, 6 jobs; **applied 10, skipped 1
  (ogmenu-pal-v7: the camera is NTSC), of 11**: big6-v1, dsqmenu-v5, hevc25-v1, ppitems-blk-v4, ppitems-v4, nrsoff-v1,
  dmmwb4688-v1, ogmenu-v7, lcdfill-v2, lcdcycle-v7; the minute stayed. The first camera run of a card the catalogue built, of
  hevc25-v1 and of the PP rows under their public names (their modules applied; what they do on screen and in a recording is not
  reported yet). The app judged it "the report has no end". A card with WAKE modules keeps its gate for the battery session, and
  that gate closes its first report with "applied: see the modules above; RAM only: a battery pull puts the camera back to stock.
  This gate stays for the battery session: …", with no END line (26.5 had the same form); `judge` knew only the END line. Fixed
  (`RAM_STAYS` in `trial.rs`, with a test in the camera's form); the fixed code judges that report worked, 10 of 11.
- **The second try (21:00)**, after a cold boot, the same card. Gate 988. The camera stayed between USB modes until the cable was
  plugged in again. Read back at 21:06: the same outcome (applied 10, skipped 1, of 11; the minute at 140.00 s), "The try worked",
  and the core kept the try in `tries.json`.
- **The report and its link.** "It works: report it" opened the test report (Test result, Works); the owner sent it as issue 1 of
  the app's repository and pasted its link. All four of Install's conditions held.
- **The card for every start** went over the try card (the app said whose it was): sequence 3, not try-out, the same 11 modules.
- **The install (21:14)**, after a cold boot and a status read (no loader, no claim, no lock, no RAM-only try's lock, no gate,
  `/etc` 242 free clusters). The core's rule let it through (the kept try and the link). Part 1 (45,476 bytes on the RAM disk),
  part 2 (the installed gate, 90,952 bytes, this build's), the install library: the card key set from the key field; 27 clusters
  needed of 242; the claim made; the gate and the hook on flash hash as built, the key on flash is the key field's; the load line
  written last and read back.
- **After a battery pull** (status at 21:16): the load line this loader's; the gate and the hook as built, the key on flash the
  app's; `/etc` 231 free; the gate running. Its report: card sequence 3, signed by this computer's key, applied 10, skipped 1 (the
  PAL menu), of 11; the minute; "the loader stays installed. This gate stays for the battery session".

ArcaneLantern Boot 1.8 is installed on the owner's A7 IV with the app's card key. Cards signed with his earlier key (card 11) no
longer apply there; the app's do. Uninstall it before any firmware update, settings reset or service command.

## 32. Loader 1.9: the camera's facts are written at the install (2026-12-17; emulated on all sixteen bodies, run on the owner's A7 IV the same day: 32.3)

The owner's rule for installs with the app (RULES.md section 5) opens Install for a person once their own RAM-only try worked,
they marked it working and they sent the report. Up to 1.8 the installed gate had two facts of its body built in, which only a
camera gives: the camera application's process id and the card driver's nodes (Rule A waits for them). They were read on the A7 IV
alone, so the fifteen other bodies had the RAM-only route only, and a person's report would have had to wait for a new build in a
catalogue update (31). The owner, 2026-12-17: Install is to open for every body once the person's report is in. 1.9 takes the two
facts out of the build. The install library writes them from the camera itself.

**The installed gate holds no camera's fact.** It reads them from `/etc/alboot/facts`: one line `pid N`, then one to eight lines
`marker NAME`, under 512 bytes in all. A sound file has an id of 2 to 32767 with no leading zero, and markers that are character
nodes of `/dev` named `mmc...-char` (9 to 32 characters of a-z, 0-9 and `-`); nothing else, nothing after. The gate reads it after
Sony's check and after it has checked `/etc` and the counters (step 3b), so a start that Rules A to C remove ends as before. Facts
that are absent or not sound are a removal by Rule C, as a damaged counter is. Facts that name a process that is not the camera
application now end the start with nothing done and nothing counted, and the loader stays: as 1.8 did when its built-in id was not
the application. The report names the facts it read, and the status library shows the file.

**The install library writes them.** It has a process-id field, as it has a key field: a mark, then 16 bytes (the id, 4 bytes
little-endian, and twelve zero bytes). The app writes into it the id of the camera application that this camera's own RAM-only try
named in its report (the line `camera application: process N, im.elf, parent 1`). On the camera the library:

1. refuses an empty field (NOT DONE: no id);
2. where the body's id was read on a camera and is in its `platform.json` (the A7 IV: 514), refuses any other id;
3. checks that the process is the camera application now, named `im.elf`, child of process 1: the same id at two starts, the try's
   and the install's;
4. reads the character nodes of `/dev` named `mmc...-char` (the card driver's), and refuses when there is none;
5. writes the facts with the gate, the key and the hook, before the load line, and reads them back.

Any refusal writes nothing and makes no claim. Uninstall removes the facts, and a removal by the rules does too.

**The RAM-only gate is unchanged.** Its starter hands it the id; its markers come from `platform.json` (the A7 IV's three, none on
the other bodies, where Rule A is not part of a RAM-only try).

**Why those markers.** On all sixteen bodies the card driver's module (`kmod/devno.ko` in the main image) names the same nodes:
`mmca`, `mmca-char`, `mmcaa` to `mmcad`, and the same for `mmcb` and `mmcc`. The character nodes are `mmca-char`, `mmcb-char` and
`mmcc-char`, the three read on the A7 IV camera. That is read in the files of fifteen bodies, not on their cameras.

**Build, app and catalogue.**
- `build.py` makes the whole route for every body. The installed gate's bytes name no process and no marker (checked: no
  `/proc/<digits>`, no marker name), and only the install library carries the process-id field. On the A7 IV the installed gate
  is the same bytes with or without the body's facts in `platform.json`.
- `tools/alb.py setpid` and `alpk_bundle::key::set_pid` write the field; each is tested to change those 4 bytes and nothing else.
- The app: a try is judged worked only when its report names the camera application's process. `tries.json` keeps the id with the
  try, the install rule hands it on, and the core writes it into the install library (and refuses without one). A try kept by app
  0.2.0 has no id: Install asks for a new RAM-only try. A typed developer key goes with a typed id.
- The catalogue offers Install on a body once a build of 1.9 or later passed the whole emulation on that body's files, the
  installed route included (`catalogue.py`, `installs_on_any_camera`). Before 1.9 it took the compiled facts.

### 32.1 What 1.9 does not know yet

- **The id at a power-on start.** The try and the install read the id at USB starts; the installed gate checks it at power-on
  starts. On the A7 IV both are 514 (the camera starts from a saved image). On the other fifteen bodies it is not proven. If they
  differ there, the installed loader does nothing at power-on: its report says that process N is not named im.elf with parent 1,
  nothing is counted, and the status read shows that report. Remove it then. The first install on each body answers this.
- **The card driver's nodes without a card.** The install reads them in USB mode, with the card in. `devno.ko` makes them when the
  driver loads, so they should be there without a card too; on the fifteen bodies that is not seen on a camera. If a body made
  them only with a card, a start without one would not be judged by Rule A (the gate says so and counts nothing). The loader would
  then not remove itself after two starts with no card. Rules B and C, the status read and Remove are unchanged.

### 32.2 The emulation (2026-12-17)

- **Fifteen bodies, here** (`loader/emu/`, with the new `installed.py`): every one passed, 119 or 120 checks each (a body with no
  PAL menu module has one reference check fewer), eight at a time. Each wrote its list, `expected_1.9_c1f47589.json`, with its result
  beside it.
- **The A7 IV, in the maintainers' working tree** (the coprocessor writer and the A7 IV's own cases since 1.4, with 1.9's added):
  ALL PASS, 111 checks. Among them:
  - the install library carries one empty process-id field, and writing an id changes its 4 bytes only;
  - the body's build without its facts in `platform.json` has the whole route, and its installed gate is the same bytes;
  - the four refusals of the install (no id, id 731 where the body's is 514, no camera application, no card-driver node);
  - the facts written, read back and shown by the status library, and named in the gate's report at every start;
  - damaged facts (absent, empty, a marker that is not the card driver's) removed before the card is read;
  - facts naming 731 while the application is 514: nothing done, nothing counted, the loader stays.

  Its list was written from the build that passed, and a fresh build is the same bytes.
- **Two faults on the way, neither in the loader.**
  - The emulation's "card node with nothing readable" was loop device 7:250. Opening it makes the kernel create that loop device;
    with runs in parallel, another body's `losetup -f` then attached its card to it. The case read a card and failed on four
    bodies. The node is now block device 240:0, a major set aside for local use with no driver behind it, in both harnesses.
  - The A7 IV's first run used a kit built before the last change to `algate.c`. Run again on a fresh build, it passed (the two
    cases of the kernel's signs of a sleep that failed in the first run among them).
- **The packed builds.** `build_all.py` packs all sixteen bodies, each the same bytes as its list, all with the installed route.
  The 1.8 lists are in each body's `earlier/`; the 1.8 results stay where the catalogue's run records name them.
- **The app and the catalogue.** Core: 47 tests (one checks that, of the packed files, only the install library has a
  process-id field, and it is empty), clippy and fmt. Interface: 209 tests. Catalogue: 229 tests (one pinned the A7 IV's offered build to 1.8; it now reads the current build from `core_build.json` and checks that the install is offered). The catalogue now offers
  Install on all sixteen bodies, and its content changed, so the release key signs it again for the next release.

RULES.md section 5 still says that a body whose installed build needs facts only a camera gives waits for a first report and a
catalogue update. With 1.9 no body waits; that paragraph is the owner's to change.

ArcaneLantern Boot 1.9 runs installed on the owner's A7 IV since 2026-12-17 (32.3). Its RAM-only try has run on testers' cameras since (32.4), and testers' reports of an install are in 32.5 to 32.9.

### 32.3 On the camera (A7 IV, 2026-12-17): from 1.8 to 1.9 through the app

On the owner's word, from the full app's "Set up the loader" screen (Windows, Zadig's driver), the CFexpress card in slot 1, every
start a cold boot with the dial on stills. The card went between the camera and a card reader for each write.

- **Status, then the remove (20:09, 20:12).** 1.8 was installed with the app's card key, and its gate had applied card sequence 3
  at that start (10 of 11, the PAL menu skipped). 1.9's status library read that install: the gate and the hook not this build's
  (they are 1.8's), the key the app's, no facts. The first Remove found the camera between USB modes after the status session and
  sent nothing (as in 31.1); a minute later 1.9's remove library (4,568 bytes) deleted the load line first, then the counters
  folder, the gate, the key, the hook and `/etc/alboot`, each with code 0. There was no facts file, and a file the remove does
  not find is passed over. So 1.9's Remove takes off a 1.8 install.
- **A fault on the screen, fixed.** The Setup screen still ticked "Your own RAM-only try worked" on the try of 2026-12-16, which
  the interface of app 0.2.0 kept without a process id, and so it offered Install. The core would have refused (`install_allowed`:
  a kept try without an id). The interface now holds a try to the same rule (`tryCounts` in `src/lib/setup.ts`: it worked and
  names the camera application's process), and the item says to try in RAM once more (an interface test, 210 in all). A new
  try card clears the old try, its mark and its link, as before.
- **The try card** (card number 4, try-out, the same 11 modules) went over card 3, after the app had said what was there and asked.
- **The try (20:19).** One session: parts 1 and 2, the starter (application process 514, parent 1; gate 982; the card key set from
  the key field). The camera came back to Mass Storage by itself. The report, read back at 20:21: 1.9's RAM-only gate; "camera
  application: process 514, handed over by the starter ...; this body's fact is process 514: the same" and "camera application:
  process 514, im.elf, parent 1, start time 164"; the installed loader not there; card 4, a try-out bundle signed by this
  computer's key; INJECT; the loader's own coprocessor writer, 6 jobs; **applied 10, skipped 1 (ogmenu-pal-v7: the camera is
  NTSC), of 11**; the minute stayed. Its probe lines name `/dev`'s card-driver character nodes: `mmca-char` 250:0, `mmcb-char`
  250:1, `mmcc-char` 250:2. The app judged the try worked, and the core kept it in `tries.json` with the process id 514.
- **The report and its link.** "It works: report it" opened the test report (Test result, Works); the owner sent it as issue 2 of
  the app's repository and pasted its link. All four of Install's conditions held.
- **The card for every start** (sequence 5, not try-out, the same 11 modules, three of them marked WAKE) went over try card 4.
- **The install (20:33)**, after a cold boot and a status read (no load line, no `/etc/alboot`, no facts, no claim, no lock, no
  gate; `/etc` 242 free clusters). The install library: the card key set from the key field; "the camera application's process id
  at your RAM-only try: 514 (from the process-id field)"; "process 514 is the camera application now too (im.elf, parent 1): the
  same id at two starts"; the card driver's nodes `/dev/mmca-char /dev/mmcb-char /dev/mmcc-char`; 28 clusters needed of 242; the
  claim made; the gate and the hook on flash hash as built, the key on flash is the key field's, the camera's facts read back; the
  load line written last and read back.
- **After a battery pull** (status at 20:39): the load line this loader's; the gate (92,744 bytes) and the hook (6,552 bytes) this
  build's; the key the app's; `/etc/alboot/facts`, 59 bytes: `pid 514` and the three markers; `/etc` 230 free; the gate running.
  Its report: "the camera's facts (written at install, from this camera): process 514; card-driver markers /dev/mmca-char
  /dev/mmcb-char /dev/mmcc-char"; "camera application: process 514, im.elf, parent 1, start time 164"; card sequence 5, signed by
  this computer's key; applied 10, skipped 1 (the PAL menu), of 11; the minute; "the loader stays installed. This gate stays for
  the battery session".
- **USB at the first exchange (not the loader).** Twice a status read after a cold boot stopped in its first exchange, the
  ready check (TEST UNIT READY, INQUIRY), on Zadig's driver: its reads failed with Windows' "a device attached to the system is
  not functioning", and every later session's first write timed out, until the cable was plugged in again; nothing but the
  ready check was sent. The first time the camera was stock, with no loader installed, so it is the USB link, not the loader.
  **Handled since 2026-12-17 (app, not yet met on a camera):** when the first exchange fails at the USB level, the engine
  (`usb::msc::identify_or_reset`, used by every model query) makes the resets Windows' own mass-storage driver makes in that
  case, each followed by the same ready check once: bulk-only mass storage's reset recovery (its class reset, request type
  0x21, request 0xFF, then a cleared halt on both bulk endpoints), then a USB port reset (libusb-win32's `usb_reset`: the
  camera enumerates again, as at a replug, and is opened again within 10 s). Neither is a command to the camera's software,
  and nothing after the first exchange is ever tried again. If the camera still does not answer, the job stops: "Only the
  ready check and the USB resets were sent: nothing on the camera was changed. Unplug the USB cable, plug it in again, wait a
  few seconds, then try again." Through WinUSB, IOKit or usbfs (nusb) only the first reset is made. The steps show in the
  run's log as they happen. Six engine tests on a camera that stalls the way this one did.

What this settles of 32.1, on the A7 IV only: the camera application's id at a power-on start is the try's (514), read from the
facts and no longer built in. The card was in its slot at each start, so this run says nothing new about the nodes without a
card. On the fifteen other bodies both points stay open until the first install there.

ArcaneLantern Boot 1.9 is installed on the owner's A7 IV with the app's card key, card sequence 5 on the camera. Uninstall it
before any firmware update, settings reset or service command.

### 32.4 The RAM-only try on testers' cameras (2026-12-18 to 2026-12-27)

The repository went public on 2026-12-18. The first reports of the RAM-only try from cameras other than the owner's came in as
issues, each made by the app (`alreport/2`) from the camera's own report. Each was read by a maintainer and kept with
`catalogue.py import-report` beside its body's emulation results (`loader/bodies/<MODEL>/<FW>/RESULT_camera_1.9_c1f47589_*.txt`).
A RAM-only try counts for the loader only: no feature's run record comes from these.

| Issue | Body | The camera's report | The tester's word |
|---|---|---|---|
| 6 | FX3 7.02 | INJECT done; the PAL menu module applied, the NTSC one skipped; the camera application stayed up 60 seconds | works |
| 9 | FX30 6.01 | INJECT done; the NTSC menu module applied, the PAL one skipped; stayed up 60 seconds | partly (playing 3:2 clips in the camera, which nothing on the card changes) |
| 10 | FX30 6.01 (another camera) | the guards hold; INJECT done; the NTSC module applied, the PAL one skipped; stayed up 60 seconds | works |
| 11 | A7 IV 6.02 (a tester's) | the coprocessor writer, 6 jobs (37 reads of lines, 7 lines written); 5 applied, 1 skipped, of 6; stayed up 60 seconds; the gate stays for the battery session | works |
| 14 | A7 IV 6.02 (another tester's, on PAL) | the coprocessor writer, 6 jobs (36 reads of lines, 6 lines written); the PAL menu module applied, the NTSC one skipped; 5 applied, 1 skipped, of 6; stayed up 60 seconds | works |
| 16 | A7R V 4.00 (on PAL) | the app's report: 4 put in place, 1 skipped (the NTSC menu module), of 5: Big 6, the Log and gamut rows' two modules, the PAL Open Gate menu; no gate lines in the issue | works |
| 17 | A7 IV 6.02 (the camera of issue 14 again) | a card of nine modules: the coprocessor writer, 6 jobs (37 reads of lines, 7 lines written); 8 applied, 1 skipped, of 9; stayed up 60 seconds | works |
| 19 | FX30 6.01 (the camera of issue 10 again, app 0.3.1) | looked, landed; the NTSC module applied, the PAL one skipped; stayed up 60 seconds | works |
| 20 | FX30 6.01 (a third camera) | looked, landed; the NTSC module applied, the PAL one skipped; stayed up 60 seconds | works |
| 26 | A7C II 2.01 | Big 6, the De-Squeeze menu and the NTSC Open Gate menu applied, the PAL one skipped; 3 applied, 1 skipped, of 4; stayed up 60 seconds | partly (4K 3:2 recorded, two clips; 5.7K 3:2 did not record in the one try made: 32.7) |
| 28 | A7C II 2.01 (another tester's) | the NTSC Open Gate menu applied, the PAL one skipped; stayed up 60 seconds | works (4K and 5.7K 3:2 recorded; two faults at a frame rate other than 24p: 32.10) |
| 18 | FX6 6.02 (it names itself ILME-FX6V) | the card read, INJECT done, the one module left out by its own condition, twice; stayed up 60 seconds | a problem report, about the menu that did not appear (section 35); the loader's steps passed |
| 30 | ZV-E1 2.02 | the De-Squeeze menu, the Log and gamut rows' two modules and the NTSC Open Gate menu applied, the PAL one skipped; 4 applied, 1 skipped, of 5; stayed up 60 seconds | works |
| 34 | FX30 6.01 (the tester of issue 9 again) | looked, landed; the Noise Reduction menu (`nrsw_fx30_v1`), the NTSC Open Gate menu (`ogmenu_fx30_v3`) and the battery percentage applied, the PAL menu skipped; 3 applied, 1 skipped, of 4; stayed up 60 seconds | works, "Opengate(with playback)" named: what issue 9 had missed |
| 36 | A7S III 5.01 | the guards hold; INJECT done; looked, landed; Big 6, the Log and gamut rows' two modules and the Open Gate menu (`ogmenu_s3_v1`) applied, of 4; stayed up 60 seconds | works. In the tester's later words Open Gate and Big 6 work and Log R and Log A4 change the picture; opening the Open Gate item sometimes showed two broken lines, "then it crashes and reopens" (cause not found) |
| 37 | A7C II 2.01 (a third tester's) | the guards hold; INJECT done; looked, landed; the NTSC Open Gate menu (`ogmenu_c2_v1`) applied, the PAL one skipped; stayed up 60 seconds | works: 4K 3:2 at 24p, one clip of 11 seconds, 264 of 264 pictures decode; 5.7K and long clips not tried |
| 41 | A6700 2.00 (on PAL) | the app's reading of the report, no gate lines in the issue: the card speed feature, the PAL Open Gate menu (`ogmenu_a67_v5`) and the shutter angle (`shutterangle_a67_v1`) put in place, the NTSC menu skipped; 3 applied, 1 skipped, of 4; stayed up a minute | partly: 4K 3:2, 5.7K 3:2 and HD from 6K recorded and the shutter angle works; the menu gets slow after movie and back (47.1), and XAVC S-I does not record on a card that is too slow (section 50) |
| 42 | A7S III 5.01 (the camera of issue 36 again) | the app's reading of the report, no gate lines in the issue: twelve of the thirteen features the catalogue has for this camera on one card (not the Preview cycle); the PAL Open Gate menu skipped; 13 applied, 1 skipped, of 14; stayed up a minute | works; what each feature does is not said |
| 43 | A6700 2.00 (another tester's, on NTSC) | INJECT done; the NTSC Open Gate menu (`ogmenu_a67_v5`) applied, the PAL one skipped; stayed up 60 seconds | works: 5.7K 3:2 at 24p in XAVC S-I 4K, two clips of 4 and 16 seconds, every picture decoded and none repeated; 4K 3:2, zooming, long takes and playback not tried |

- **What this shows.** On the FX3 and the FX30 the starter, the gate, the inject and the interpreter ran on a camera as they ran
  in the emulation, with a card of one menu module; on two more A7 IVs the coprocessor writer ran too, and on one of them the PAL menu module was put in place, which the owner's NTSC camera never takes. All five were on Windows.
- **What it does not show.** No install, no power-on start from an installed loader and no switch-on had been reported on any
  body but the A7 IV when this was written (21 December; the first one since is 32.5). In every report the model and firmware were picked in the app; the loader's own files for that body took
  on the camera, which is the check that counts. The Plans tab's loader cell is `test` on the FX3 and the FX30 until an
  install and a start are reported there.
- **Not kept.** Three more reports whose logs end the same way came in as problem reports (an A6700 2.00, a ZV-E1 2.02, and the
  PAL A7 IV's first try, issue 13): `import-report` takes test results only, so they make no result file. One report was of loader 1.8 from app
  0.2.0, which is no longer offered. One was a demo run in a browser. Three reports of 26 December on the first test build of 0.3.2 were told in the testers' own text, without the app's block: an A7C II 2.01, the
  fourth (issue 32: 3 applied, of 3; sections 48 and 49), an FX30 6.01, the fourth, from a Mac (issue 40: 5 applied, 1 skipped, of 6; 47.1), and a fifth FX30 6.01, two tries from a Mac with the tester's own program
  and this repository's loader files (issue 44: the NTSC Open Gate menu applied, the PAL one skipped, both times; section 47). All three cameras stayed up 60 seconds.
- **What the reports showed about the app.** The sentence "applied 9 of 10 module(s) (1 for another state of the camera)" was
  read as a failure by two people; the try's report was read before the gate's 60 seconds were over by one; and macOS could not
  claim the camera's Mass Storage interface at all (its own disk driver holds it). Those are the app's faults, not the loader's.
- **What issue 37 showed about the card reader.** The tester's first try ended with "no ALANTERN.BIN on any card", and the file was there.
  The card's top folder still held the records of 2,185 deleted files, and by the tester's reading the file's own record came after them,
  at 6,580. `core/fatro.c` looks at the first 4,096 records of the top folder (`MAX_ROOT_ENTRIES`), deleted ones counted, and then says
  that the file is not there. On an exFAT card a file takes three records or more, so some 1,300 deleted ones are enough; only the top folder
  counts, not the photos in DCIM. Nothing is harmed: the card is taken as one without the file, and formatting it cured it. An installed loader
  has the same limit. It can only change with a new build of the loader, which should read the folder to its end; until then the app says what
  to do when a try ends that way (`trial.rs`), the Setup screen asks for a freshly formatted card, and the guide has it among its questions.

### 32.5 The first install on another body: an FX30 (2026-12-22, a tester's report)

Issue 21: the tester of issue 20 installed 1.9 on their FX30 6.01 through the app's rule, after their own RAM-only try and its
report, and sent the lines of a status read made after the first power-on start. Kept as
`loader/bodies/ILME-FX30/6.01/RESULT_camera_1.9_c1f47589_2026-12-22_2.txt`, written by hand from the issue (below: why).

| What | The installed gate's own lines, read back by the status read |
|---|---|
| The facts the install wrote | `/etc/alboot/facts`, 59 bytes: process 534 and the card driver's nodes `mmca-char`, `mmcb-char`, `mmcc-char`: the three names the emulation's sandbox gives this body |
| The start, after a battery pull, a card in slot 1 | Sony's check over and `/etc` read-write; the camera application is process 534 (`im.elf`, parent 1), the id the RAM-only try gave; counters 0, 0, 0; boot mode NORM; the bundle sound and for this camera (sequence 2, 2 modules); try note taken; `ogmenu-fx30-v1` applied (11 written), the PAL module skipped; the camera application stayed up 60 seconds, the try notes cleared; the loader stays installed |
| The tester's word | Open Gate shows in Movie Settings, set to 4K 3:2; an 11 second clip at 3840x2560, 23.98p, decodes on a computer |

- **What this shows.** The install library took a second body's facts on the camera itself, the process id was the same at two
  starts there as on the A7 IV (32.1 asked whether it would be), and the installed gate read the facts, waited out Sony's
  check, applied the card and cleared its note on an FX30 as in that body's emulation.
- **Not tried there:** a start with no card (Rule A on this body's markers, the open point of 32.1), Remove, a switch-off and
  switch-on, a PAL start, long clips. The tester says so.
- **The Plans tab.** The FX30's loader cell is `works`: the criterion written in 32.4 (an install and a start reported). The
  A7R V's is `test`, as the FX3's and FX30's became with their first RAM-only try (issue 16).
- **The Open Gate menu on the FX30** has its first camera run from the card (`ogmenu_fx30_v1`, the tester's clip), kept as a
  run record on the owner's word.
- **Why by hand.** The app's report of a status read named no route and no items, so `import-report` refused it ("none of the
  report's features is in the catalogue"). From 0.3.1 a status read whose lines hold an installed gate's own report of its
  last start makes a report from the card: each module the gate names, with its feature, design and camera file from the
  catalogue, what the gate did with it, and the loader as installed (`apps/desktop/src/lib/setup.ts` `startOfLog`, read by
  the same rules as the core reads a try's report). `import-report` already took such a report: tried on this issue's text
  with that block, it writes the FX30's record.

### 32.6 An FX3 installed, and the Open Gate menu's fault there (2026-12-22, a tester's problem report)

Issue 22, from the tester of issue 6 (FX3 7.02, PAL), with the app's logs and readings from a read-only library of their own (the
block's data page as `menu.c` lays it out, `/proc/uptime`); the maintainers have not read or run that library. Kept by hand as
`loader/bodies/ILME-FX3/7.02/RESULT_camera_1.9_c1f47589_2026-12-22.txt`.

- **The loader.** A RAM-only try (process 531; the PAL module applied), the install through the app's rule (the card driver's
  three nodes; the facts read back; the load line last), then a power-on start after a battery pull at which the installed gate
  applied the card and cleared its note, and the same again after each of two restarts. An install of 18 December was found
  gone on the 22nd though Remove was never used; the camera had restarted twice that day, so Rule B is the likely cause, by the
  tester's reading (no report of it was kept). The Plans tab's loader cell for the FX3 is `works`.
- **The Open Gate menu.** XAVC S 4K at 25p; 4K 3:2 chosen in a still mode: the commit was taken (levels 1/1/1, 268 spans, the
  screen's words). Entering Movie then flashed pink, went black and the camera restarted: uptime 908 s before, 140 s after, the
  block's page all zero again. Twice of two; a first time the camera was found restarted without the tester having seen it. The
  feature's record on the FX3 is `fails` from the card, on the owner's word.
- **Not the loader's.** After a restart the loader was still installed, its counters empty, and it applied the card again. A
  restart more than a minute after the loader acted is not counted by Rule B.
- **What it matches.** The item's state on the FX3 is its kit's default apply byte for byte (`ogsq_fx3_v2`, `outsz2560_fx3_v1`,
  `ogfile2560_hs_s_fx3_v3`, the screen step). That kit's notes say the live view may be glitchy when Movie is entered from a
  still mode, and its PAL 25p report saw a restart on two of four such entries; an apply over USB with the camera left in Movie
  gave a good clip, once. The tester compared the PAL sensor values the menu writes with that report's design: 17 of 18 cells the
  same, the 18th differing in one frame-length field. So the values are not the first suspect; when they meet the camera is.
- **Open.** What the FX3 does on the way from a still mode into Movie with the state in place, which the A7 IV takes; whether
  the FX3A (the same design) and the FX30 on PAL do the same; why the item took 4K 3:2 at 59.94p on 18 December (it looks at the
  File Format, not at the frame rate); that the item never says why it refuses. Until the first is answered the item's own
  words, the guide and the release notes say to leave it Off on an FX3.
- **A lead that did not hold: SteadyShot Active.** In the FX3 7.02's coprocessor program the drive-mode selectors (`0x407b2c`
  for the 24p family, its sibling for 30p and 25p) take a fourth argument from the state object (+0x6a4); when it is 2 they
  return `0x28c0` and `0x2820` (after trying `0x2880`), else `0x8c0` and `0x820`. Read here from the maintainers' own copy
  after Maximapple pointed to it on the issue. One kit's notes (the ZV-E1's, a contributor's) name that second set SteadyShot
  Active, and the item's FX3 state writes the first set only, so on Active the camera would have read stock 16:9 sensor
  tables against a 3:2 output. The tester answered the same day: SteadyShot was on Standard at both restarts. Maximapple
  then traced the state's writers in the FX3's program and found none that sets that word, the A7R V kit's notes read the
  same set as the raw modes, and the FX30 kit's rule against Active is about the picture's margin (Active asks for a larger
  picture than the open-gate records hold), not about these modes. So the second set does not explain the restart, and what
  it is for on the FX3 is not known.
- **A rule the item had left out.** The item's words say SteadyShot Off or Standard on the FX3, FX3A, FX30 and A7S III: the
  FX30 kit's rule, and what the FX3 and A7S III kits ask for when a dump of the 4K state is taken.
- **Where the restart stands.** The coprocessor has a forced exception after repeated sensor refresh errors (a string in
  its program says so; Maximapple's reading of the code around it). What raises it on the way from a still mode into Movie
  cannot be told without a reading from a camera. The item stays Off on an FX3. (Up to 0.3.1. Since then the log was read, section 38, and the
  item goes in another way there, section 44.)
- **The app.** The Setup screen keeps "worked, marked, report link" in the interface's own storage, so another build of the app
  does not see a try the core has kept (the tester ran the try again for that reason). Noted, not changed here.

### 32.7 An A7C II: the try, and an install said in words (2026-12-22, issue 26)

The first report from an A7C II. Its RAM-only try is kept as `loader/bodies/ILCE-7CM2/2.01/RESULT_camera_1.9_c1f47589_2026-12-22.txt`.
"Partly" is the tester's word about 5.7K, not about the loader, which had no fault in the try.

- **The install.** The tester then installed 1.9 through the app's rule (three of three steps, every file read back) and recorded
  two 3840x2560 clips at 23.98p in XAVC HS 4K. The installed gate's own report of its start has not been read: the camera was not
  connected again, and the tester says its start is inferred (a battery pull had cleared the try before the install, and the clips
  are 3:2). By 32.4's criterion, an install and a start reported, the A7C II's loader cell is `test` and not yet `works`, and the
  menu's 4K 3:2 gets no run record from the card. A status read's report settles both; it is asked for on the issue.
- **5.7K 3:2 from the menu did not record** in the one try made: the record button did not seem to start a recording, and the card
  held a 5760x3840 HEVC file of 33.6 MB with no pictures in it. Over USB the kit's 5.7K records on an A7C II. Not known: whether
  the size was chosen on stills, the File Format, the card's speed.
- **The design on that card** was `ogmenu_c2_v1`. Section 34's second version, with the kit's hot-pixel step, came after it and has
  not run on a camera.

### 32.8 An A7R V on 25p: clips not on the card after File Format changes (2026-12-22, issue 16)

The tester of issue 16 ran the RAM-only try again with app 0.3.1 (five modules put in place) and used the Open Gate item. By
their account: recording seemed to work in XAVC HS 4K, XAVC S 4K and XAVC S-I 4K; "occasionally, Open Gate had to be manually
reactivated"; then the camera kept running with the power switch on OFF, the computer no longer saw it on USB, it showed
"Access..." and took no keys, and only the battery ended it. On the card afterwards there was one clip: H.264, 3840x2560, 25p,
4.3 seconds. No dump could be taken. No loader was installed.

- **What it fits (a reading of the design, not shown on a camera).** The A7R V's 25p family takes one File Format, XAVC S 4K
  (`ILCE-7RM5-4.00.toml`: `formats = [7]`), and the clip that was kept reads as that format. A File Format change makes the camera
  load its coprocessor tables again, so levels 16 and 5 are stock while level 19, the recording side, still holds the 3:2 size:
  the half state `menu.c` describes for the power switch. The block puts that right only when the item's getter runs, that is
  when the item is looked at: with a format the state does not take it goes to Off, which is the "reactivated". A recording
  started before that has a recording side set for 2560 rows and a sensor giving 16:9.
- **What is not known.** Whether those recordings are the ones that left no file; what stopped the card writes and the switch-off;
  whether SteadyShot (Standard was tried) or another module had a part. The tester's next run is the item alone, one format.
- **The rule, now in the item's words, the guide and the 0.3.1 notes:** set the item to Off before changing File Format or the
  frame rate; choose the size again after.
- **What the block should do.** Not leave level 19 in a gate's state across a format change at all. The getter's repair needs
  someone to open the page. A change at the place Sony's own code takes a new File Format would put the state to Off before the
  camera loads its tables. **Since section 37 it does this** (0.3.2, emulated). That a File Format change makes the camera load all its
  coprocessor tables again, as read above, was not borne out by Sony's code since; the frame rate, which the item did not look at, is
  the better explanation of a recording that does not start.

### 32.9 A ZV-E1 installed, with three features from its card (2026-12-23, issue 30)

The first report from a ZV-E1 that names a result. Kept as `loader/bodies/ZV-E1/2.02/RESULT_camera_1.9_c1f47589_2026-12-23.txt` (the RAM-only
try, from the app's report) and `..._2026-12-23_2.txt` (the install and the start after it, by hand from the tester's comment).

- **The app could not read this camera's model at first.** The ZV-E1 answers the model query while it is busy by stalling the
  endpoint, and the app stopped there without clearing the stall. The tester found it, mended it in their own build and sent the change
  (this repository's pull request 31). The loader and the card's files were ours, unchanged. An A7C II needs the change too: without it all
  eight of its model queries stopped there, with it all nine got through (issue 37).
- **A correction (2026-12-26).** The result file of the RAM-only try says that the catalogue's name in the report, `1a792ad593ff9b39`, is none of our
  commits'. That is wrong: it is the name of 0.3.1's site map (`sites.json`), which is the one a report carries.
- **Another program's load line was in the way.** The camera had an `/etc/ld.so.preload` naming `/etc/atboot/athook.so`. The install writes
  nothing while such a file is there, so the tester took it out first. The install then ran: three of three steps, the load line last.
- **The start.** After a battery pull, with the card for every start in the camera, the loader started by itself and the card's menus were
  there. The installed gate's own report has not been read. By 32.4's criterion, an install and a start reported, the ZV-E1's loader cell
  is `works`. The A7C II of 32.7 stays `test`: its tester inferred the start.
- **The features**, each with a run record from the card: Open Gate (`ogmenu_zv_v1`; real 3840x2560 clips), the De-Squeeze menu
  (`dsqmenu_zv_v1`), the Log and gamut rows (`ppitems_e1_v1`; a log-like picture, not measured). The Open Gate menu has had a newer version
  since, which has not run on a camera.
- **Not tried there:** Remove, a start with no card, a switch-off and switch-on, PAL, playing clips in the camera.

### 32.10 The Open Gate item outside its frame rate, and after the Super 35 button (2026-12-23, issues 28 and 16)

Both are RAM-only tries, so they count for the loader; what they say about the item is kept here.

- **An A7C II (issue 28).** 4K 3:2 (a few recordings) and 5.7K 3:2 recorded. Two faults: going from stills to Movie with 5.7K chosen while the
  camera was not on XAVC HS 4K at 24p crashed it; and in Movie, changing 24p to 60p and back to 24p left it unable to record.
- **An A7R V (issue 16).** XAVC S 4K, 25p, SteadyShot off. Twice the camera would not switch off after a recording, and the computer no longer
  saw it on USB; the second time the Super 35 button had been pressed before the recording. A third run with the button left alone recorded,
  focused and switched off normally. The tester says this does not settle it.
- **What fits both (read in the A7 IV's own code, not shown on a camera).** The item looks at the File Format alone. Its sizes are made for one
  frame rate, 24p on NTSC and 25p on PAL, and the recording side finds no entry of its table at another. Sony's step from stills to Movie
  (`sequence_mode_transition`) takes any refusal of the recorder as fatal and restarts the camera; the step that takes a new movie format
  (`sequence_set_movie_format`) logs most refusals and goes on, and the camera then does not record. Pressing Super 35 makes the camera change
  its sensor mode in the same way, with the recording side still on the 3:2 size.
- **Since section 37 the item looks at the frame rate, S&Q and Super 35 itself** (0.3.2, emulated). With a card from an older app: set it to Off
  before changing any of them, as its words say of the File Format.

## 33. After the first reports: the A7R V's De-Squeeze menu and the A6700's getter (2026-12-21; neither has run on a camera from a card)

Two things from the first public round (32.4): a contributor's pull request proposed catalogue files for 47 body and feature pairs
(pull request 7, Maximapple), and a tester's A6700 was slow to scroll Movie Settings with the Open Gate item listed (issue 4). What
came in on this day is what passes the catalogue's own route for it: made by the importer or the builder from the body's own
files, the loader's interpreter on the body's card, then the whole emulation.

### 33.1 The A7R V's De-Squeeze menu, from its kit's own design

The design `dsqmenu_v7_a7r5_v3` is lynchseattle's port of the A7 IV's `dsqmenu_v7` and the A7C II's block (a7rv-open-gate-test,
pull request 6). It ran on an A7R V 4.00 over the USB kit on 2026-12-09: the item, all nine ratios and the preview, applied and
put back to stock. The pull request to this repository carried a file of it without naming its author or that result.

- **Imported, not copied.** `import_design.py` made the inputs from the kit's own table (`AL_TABLES` names the kit's helper
  folder), with every appFw.so place checked against the A7R V's own file: 78 records, a block of one page in the code slot and
  one page in the data slot. A 40-byte preview stub sits in a run of 0xff bytes of appFw.so and calls Sony's own routine until
  its pointer is bound to the block. The file in the pull request has the same records, byte for byte.
- **The loader's interpreter** (`loader/tests/test_records.py`) on the A7R V's card, which now holds Big 6, the De-Squeeze menu,
  the Log and gamut rows and the Open Gate menu: ALL PASS. The menu's module applies with the others; with its first and its
  middle write failing part-way it is put back; with its first place or its last guard spoilt it is refused; each time only the
  earlier modules' bytes are changed.
- **The whole emulation** (27.4, loader 1.9) with that card: ALL PASS, 120 checks. The card held Big 6, the De-Squeeze menu, the Log and gamut rows' two modules, the Open Gate
  menu's two and five test modules; nine applied, as the reference says (the PAL menu module and one test state skipped). The
  menu's eight map keys held the values its tree records expect. The memory the RAM-only gate and the installed gate left equals
  the reference byte for byte: 28 pages of the camera application (24 of appFw.so) and both slots. The loader's build is the
  same, so its expected list did not change; the result file was written again.
- **Run records.** The emulation's, and lynchseattle's camera result over the USB kit. The feature has code of its own, so a
  result over the USB kit leaves the card and RAM routes at `test` on this body.
- **Not taken.** The kit's second build of the design (`dsqmenu_v7_a7r5_v3og`, for an applied open gate: the 3:2 preview
  rectangles). The pull request's A7CR file: a compiled block of the A7C II's with bytes changed by hand and no source, which
  writes the coprocessor from inside the block where no check of a card sees it. The A7CR's menu is built from source by the
  feature's builder or not at all.

After picking a ratio on the A7R V, the eye sensor is covered for a moment and the rear screen then shows the picture unsqueezed
(the kit's note); the feature file's note says so.

### 33.2 The A6700's getter keeps its answer (`ogmenu_a67_v2`)

**What was reported.** On a tester's A6700 the RAM-only try worked (the menu module applied) and Movie Settings became slow to
scroll (issue 4, with a video). Sony's page asks each item for its value when it draws. The block's getter answered each time by
setting itself up to read the camera: `/dev/mem` opened twice (the transfer buffer, the av-cam window), a transfer buffer taken,
and the state read through the coprocessor: 138 transfers for one answer in the block's emulator on this body. That this is what
made the page slow is read from the code, not shown on a camera.

**What changed.** (Half a minute since section 47.1, with two more ways to drop the answer; this is how it began.) A body file may ask the
block to keep its answer for a short time (`appfw.get_cache_ms`, at most 2000; the A6700's asks for 1000). `menu.c` compiles that part only when the builder defines `GET_CACHE_MS`:

- one word of the data page (+0x3ec `seen`): 0, or the kernel's clock in ms (28 bits) << 4 | the state + 1. One aligned word, so
  no reader sees half of it;
- kept only after a whole read that found one settled state: no error, the three levels equal, nothing put right in that call,
  no commit running, and the commit count the same as when the read began;
- dropped when Sony builds the main menu (the page's visibility function), when a commit starts and when a commit fails; a
  commit that is taken keeps its own state, before its layout call asks the item again;
- given only while no commit runs and it is younger than the body's time on `CLOCK_BOOTTIME`, the gate's own clock; when the
  clock cannot be read, or went back, the camera is read as before;
- a state changed behind the block is seen at most that much later. That is the power switch: the coprocessor starts stock, the
  getter puts the half state right at its next whole read. A person has to open the menu to see the item, which drops the
  kept answer first.

The idea of keeping the answer is Maximapple's (their branch `feat/ogmenu-cache-get`, which keeps it with a generation count and
compare-and-swap on every body). This is a smaller form: one word, plain stores, a switch per body. One case it does not close:
a getter stopped between its last check and its store for the whole length of a commit on another thread would keep the state it
read before that commit, for at most the body's time. Whether Sony's menu ever calls the two from different threads is not known.

**Every other body is unchanged.** The twelve other body files were built again from the changed `menu.c`: each module is byte
for byte the catalogue's. The A6700's block grew from 24,544 to 24,944 bytes, so its code block is seven pages (it was six) and
its module has one more write record.

| Check | Result |
|---|---|
| Block cases, `src/emu_block.py`, per family | 147 pass: the first version's 129 (the emulator's clock moves a minute at every reading, so in them every answer is a whole read, as before) and 18 of the short memory |
| The 18 | 50 more gets inside the time: one whole read, no transfer; the age to the ms; a change behind the block seen after the time; dropped at the main menu; a commit's own state kept, both ways; a refused commit and a commit whose write fails drop it; a staged value wins; the clock failing; the clock going back; the word busy; the half state and a mixed state never kept; the get that puts the half state right keeps nothing; a kept word that names no state; a commit count that moved during the read |
| Sony's own menu code of the A6700 with the block (Arcane Lantern's research tools), per family | 133 of 133 |
| The loader's whole emulation with the menu on the card | ALL PASS, 120 checks: the NTSC module applied after its WHEN record read the NTSC state, the PAL module skipped; the memory the RAM-only gate and the installed gate left equals the reference byte for byte (7 pages of the camera application, 6 of appFw.so, and both slots); the loader's build is the same, its expected list unchanged |

Each body without the switch gained one block case: three gets are three whole reads, the clock is never asked, the word at
+0x3ec stays zero.

**Status.** `ogmenu_a67_v2` has an emulator run record; the first version's record no longer counts (a record is of one design).
Nothing of the menu has run from a card on an A6700. The tester of issue 4 is asked to try it from RAM and report whether the
page still drags.

### 33.3 The names a firmware's own files give a body: an FX6 that says ILME-FX6V (issue 18)

A tester's FX6 answered busy to the model query and named itself `ILME-FX6V` in its USB descriptor. The app's check before a
job that writes wanted `ILME-FX6`, the catalogue's model, and refused the RAM-only try before step 1; the read-only status read
went on, as it does without a model. The catalogue's FX6 was made from an update that serves three product names.

- **Where the names are.** The FX6 6.02 update holds stored settings for five products in its `0110_backup` folder: `CHAPLIN`
  (ILME-FX6), `CHAPLINV` and `CHAPLINV_HIBIKI2` (ILME-FX6V), `CHAPLINT` and `CHAPLINT_HIBIKI2` (ILME-FX6T). Each file names
  its model. Maximapple found them (issue 18); read again here from the maintainers' own extracted update.
- **Catalogue data, not a pair in the app.** `catalogue.py firmware` now reads every name of the model's kind in the update's
  stored-settings files and writes them as `names` in `firmware.toml` when they are more than the model itself;
  `check --firmware-root` holds the list to the update, and refuses an update whose settings do not name the model at all. On
  the other fifteen bodies the files give the model only, so their `firmware.toml` did not change.
- **The app.** The core's check before a job takes the model or any of that firmware's names, in the model query's answer and
  in the descriptor, and logs which; any other name is refused as before (`ILME-FX6VK`, another body's, another case). The
  interface's match of a found camera to a body takes the same names.
- **Not known:** what an FX6 answers to the model query when it is not busy, and whether an FX6 sold as ILME-FX6T behaves as
  the others; the loader's own check on the camera (its build for the body, `/version.txt`) is unchanged and still decides
  there. The FX6 tester is asked to try again.

## 34. The kits' hot-pixel step in the Open Gate menu (started 2026-12-22, the FX30 first; not run on a camera from the menu)

**Why.** Testers of the USB kits apply `ddxbase` with every open gate: without it their footage shows dead and hot pixels all
over, and one said they would not install the loader until the menu could carry it. The Open Gate menu's states were each
kit's default apply, which leaves that optional step out.

**What the step is** (Maximapple's design; merged in the FX3, FX30, A7S III, A7 IV and A7C II kits, open pull requests on five
more). The camera's stored defect-pixel entries for the 4K movie modes are made for the 16:9 rows. With the taller open-gate
read-out the camera reads them as full-sensor places, so its own pixel correction lands in the wrong rows. The step puts a short
Thumb-2 routine into a free, all-zero place of the coprocessor's program (the cave) and then points the camera's own code at it
(the commit: one branch on the FX3, two on the FX30). The routine sends the modes whose rows do not match to Sony's own
full-sensor defect table and lets every other mode through. Over USB it has run on testers' FX30s (that kit's issues 46 and 49),
on a ZV-E1 and on a tester's A7S III ("the pixel fix seems to work", 13 December 2026, that kit's issue 31, one body); on the other bodies it is emulated only.

**What a card may do with it.** A card of the loader writes the coprocessor only inside a body's windows, and only the A7 IV has
any. On every body, though, the Open Gate menu's block writes the coprocessor itself, as its kit's steps do. So the step goes
into the block's state, not into a module of its own.

**The rule that matters, and how it is held.** A branch into the routine must never be in place while the routine is not whole.
- The body file names the two kit steps in the state's level 16 after the output size, keeps the kit's order with `order` (the
  cave before the commit), and names the pair with `hooks = [[cave, commit]]`. The builder refuses an order with the commit
  first.
- The block already writes a family with `order` in that order toward a gate and in the reverse toward Off, and puts back what
  it wrote last first when a write fails (`menu.c` RANKED, made for the FX6). Nothing in `menu.c` changed for this.
- The block's emulator now looks after every write to the coprocessor, in every run of every case of a family with hooks,
  whether any byte of the commit is other than stock while a byte of the cave is not in place. New cases fail the commit's and
  the cave's first and last lines, take the cave out with its write failing, and put the state back after the power switch.
- A control: the same FX30 state with the commit before the cave (the pair not named, so the builder takes it) is caught at
  two moments of one apply.

**The FX30 (`ogmenu_fx30_v2`, `ogmenu_pal_fx30_v2`).** The state is the first version's with `ddxbase_fx30_cave_v1` and
`ddxbase_fx30_commit_v1` from the FX30 kit's own tables.

| Check | Result |
|---|---|
| Block cases, per family | 116 pass: the first version's 107 (now written in the kit's order) and 9 new; 4,287 looks at a coprocessor write, no branch without its routine |
| Sony's own menu code of the FX30 with the block, per family | 107 of 107 |
| The loader's interpreter on the FX30's card (`loader/tests/test_records.py`) | ALL PASS |
| The loader's whole emulation with the module on the card | ALL PASS, 120 checks: the NTSC module applied after its WHEN record read the NTSC state, the PAL module skipped; the memory the RAM-only gate and the installed gate left equals the reference byte for byte; the loader's build is the same, its expected list unchanged |
| Every other body's modules, built again | byte for byte the catalogue's (12 bodies) |

The block is 23,744 bytes (the first version 22,480); its code block stays six pages.

**What is not known.** The kit applies the step over USB with the picture stopped; the block writes while the picture runs. By the
kit's notes the branches sit in the code that loads a mode's defect table, so a write that lands while a mode change is under
way is the case to fear; the block takes a choice only in stills or in movie standby, never while recording. That reasoning is read
from the code, not shown on a camera. The FX30's item is `emulated` again until a tester reports the second version: whether
the camera stays up, and whether the hot pixels are gone.

**The A7C II (`ogmenu_c2_v2`, `ogmenu_pal_c2_v2`), 2026-12-23.** Both open-gate states (4K 3:2, 5.7K 3:2) take
`ddxbase_cave_c2_v1` and `ddxbase_commit_c2_v1` from the A7C II kit's own tables (its pull request 13, Maximapple). In that kit
the step is emulated only: it has not run on an A7C II over USB either, so the first camera to choose a size from the menu
also tries the step. It goes into the one open-gate state and not into a row of its own: a second row for every size would
double the menu, and Off is always there.

| Check | Result |
|---|---|
| Block cases, per family | 162 pass: the first version's 155 and 7 of the hooks (this body's steps share 64-byte lines, so the order is held by the hooks' cases and not by the sequence of writes); 2,515 looks, no branch without its routine |
| Sony's own menu code of the A7C II with the block, per family | 133 of 133 |
| The loader's interpreter on the A7C II's card (Big 6, the De-Squeeze menu, the Log and gamut rows, the menu) | ALL PASS |
| The loader's whole emulation with the module on the card | ALL PASS, 120 checks: the card held Big 6, the De-Squeeze menu, the Log and gamut rows' two modules, the menu's two and five test modules; nine applied, as the reference says; the memory the gates left equals the reference byte for byte; the loader's build is the same |

The block is 31,872 bytes (the first version 31,040); its code block stays eight pages.

**The other bodies.** The A7 IV's kit has the step as two design files and four ready libraries, with no table the builder
reads; the maintainers' own table generator refuses it, because it lets a design of that kind touch named data tables only,
never the coprocessor's program. Bringing it to the A7 IV means either reading the kit's design files in the builder or
widening that rule, and it replaces a design that works from the card on that body: the owner's to decide. The FX3 and the
A7S III wait for the restart of 32.6. The bodies whose kits have the step only as an open pull request need that reviewed
first; the A7CR, FX3A and FX6 have no design.

## 35. The FX6's menu module tested another setting's word (2026-12-23, issue 18; `ogmenu_fx6_v2`, emulated only)

**On the camera.** A tester ran the RAM-only try twice on an FX6V 6.02, at 25p and at 23.98p, each from a cold start, with the app
built from `master` (33.3's names). Both went the same way: the model query answered busy and the USB descriptor named the body,
the login, the three stages, the card read, INJECT, and the camera application up for 60 seconds. The one module on the card was
left out both times: "not for this camera's state: the place holds 0". The tester's word is in the issue. The app's
report came on 23 December; the tries are kept as `loader/bodies/ILME-FX6/6.02/RESULT_camera_1.9_c1f47589_2026-12-22.txt`, and the FX6's loader cell is `test`.

**The cause.** The body file's `[appfw.ntsc_pal]` named `0x4ddfc50` as "System Frequency's model word: 0 = 50 Hz, 1 = 60 Hz". It is
the word of another setting with a 50 Hz row and a 60 Hz row, the flicker-reduction frequency. Maximapple identified it on the
issue; read again here in the 6.02's own `appFw.so`:

| What | Where |
|---|---|
| The model's property table | `0x29c7668`, 0x30-byte entries of six functions; the last (+0x28) reads the property's first word, the one the menu shows |
| Property `0xa09` | its functions read and write `0x4ddfc50` and `0x4ddfc58`; the function that takes its value (`0x1a68cc8`) accepts 0 and 1 and logs `extern_BKID_APP_EXTERN_REDUCE_FLICKER_FREQUENCY` for anything else; its leaf is `0x752`, not on the Rec Format page |
| Property `0xa0c` | Rec Format's Frequency, leaf `0x761` (eight rows; row 7 is the body file's row template, 23.98): its read function `0x13e14c0` is `adrp x0; ldr w0, [x0, #0xcb8]; ret`, the word `0x4ddfcb8`, which the block's own setting check already read as `frame_rate` |
| The property's second word, `0x4ddfcc0` | taken by the function that logs `extern_BKID_APP_EXTERN_SYSTEM_FREQUENCY` (`0x1a6b670`); by Maximapple's reading it turns the eight values into property `0x1d1b` |
| NTSC or PAL | no word of its own was found on this body: Sony's function (`0x1a4f460`) works it out each time from a word with values 1 to 8 (1, 3, 5, 7 one way; 2, 4, 6, 8 the other: its two masks, read here), by Maximapple's reading property `0x1d1b` |

**Why nothing caught it.** The builder checked every place the block uses against the camera's files; the condition's place it
took from the body file as written. The block's cases and Sony's menu code do not read that place. The loader's emulation puts a
module's condition bytes at its place itself, so that the module applies (`loader/emu/model.py`): it shows that a condition is
read as written, never that it is written about the right word. So a wrong word passed every emulation, twice (1.8 and 1.9).

**What 0.3.0 and 0.3.1 do on an FX6.** The module follows the flicker setting: left out while that word is 0. Were it 1, the
module would go in at any frequency; the block's own setting check (the Frequency word = 7, with five other words) still refuses
a state at any rate but 23.98p, so no state can be taken at a rate it is not made for. The fault is that the item is not offered.

**The second module.** `place = 0x4ddfcb8`, value 7: the Frequency word at 23.98, the one rate the state takes (the kit's sensor
step changes the 23.98p mode; its 25p has never run, so there is no second module). The block is byte for byte the first
module's; the module's first record alone differs, and its name. What follows from it: the item is offered when the camera
starts with Frequency on 23.98, and at any other frequency the loader reports the module as left out.

**The builder's check** (`ogmenu.py` `when_checked`, for a body whose states take several setting words): the condition's place
is the setting word the body file names (`frame_rate`); the leaf it names is a child of the item's page; the property table's
entry for that leaf's property gives a read function of the form above, and that function reads the place; the condition's value
is the one value every state takes for that word. Five controls, each refused: the first module's place, the flicker setting's
leaf, the pair's second word, a value the state does not take, the table one entry off.

| Check | Result |
|---|---|
| The block's cases (`emu_block.py`) | 70, none failed |
| Sony's own menu code of the FX6 with the block | 36 of 36 |
| The loader's interpreter on the FX6's card | ALL PASS |
| The loader's whole emulation with the module on the card | ALL PASS, 119 checks (the RAM-only try and the installed loader; this body's count, as in its first record) |
| Every other body's modules | byte for byte as committed |

**Not shown.** Nothing of the FX6's menu has run on a camera: not the block, not this condition. Whether the model's Frequency word
already holds the menu's value when the gate applies its card at a start is not known from a camera either. If it does not, the
module is left out and the log shows what the word held, which is how the first module's fault was seen.

## 36. Playback of 5.7K and 3:2 clips from the menu, hot pixels on nine bodies, and the contributed features (2026-12-23 and 24; emulated, and one FX30's try)

**Why.** Choosing 5.7K in the Open Gate menu recorded clips the camera could not play, and owners of an FX2 and a ZV-E10 II reported
freezes on them, some of which needed the battery out. The FX2 kit then gained two steps by yanispap that let its 5.7K clips play in the
camera (its pull request 37; one 300-picture 10-bit HEVC clip at 23.98p played to its end on one FX2). This section brings them, the
kits' steps for 4K 3:2 clips and the hot-pixel step of section 34 into the menu's states. When this was written nothing of it had run on a
camera from a card. Since then one FX30 has: its Open Gate item with the playback step, the Noise Reduction menu's first version and the
battery percentage on its own, in one try in RAM on 24 December, and the tester says all three work (issue 34, 32.4). By 32.4's rule that
is the loader's result and no feature's run record, and all three have had a newer version since (sections 37 to 40).

**Where the playback steps sit.** In the state, not in a feature of their own: Sony's profile check lets a 5.7K clip in only while the
5.7K recording step is in memory, so a playback feature on its own would do nothing, and with Off or 4K chosen the clip is refused by
Sony's own check as before. The step goes in after the recording step toward 5.7K and comes out before it toward Off.

| Step | What it changes | Bodies |
|---|---|---|
| `play57` | one word of `libmpr.so`: a 5760-wide clip takes the stream type of a 7680-wide one, so the decoder starts for it | FX2, A7 IV, A7C II; since section 38 the FX30, A6700 and ZV-E10 II too |
| `play57end` | three instructions of av-cam: a picture one display slot late, at a clip labelled 4320 rows high, is shown and not an error | the same |
| `avdec8k` | four instructions and one table entry of av-cam: the player opens the A7 IV's 8K decode channel in place of one for 4096 x 2160 | A7C II, A7CR, A6700, FX30 |
| `avdec32` | ten instructions of av-cam, over six or seven pages: that channel takes 2560 rows | ZV-E1, A7S III |

The changed word of `libmpr.so` is on the reading path only: recording with it in place uses none of it.

**The menu's block now writes instructions of the running kernel image (`menu.c`, area `A_CODE`).** Until now it wrote only tables
there. The method is the FX3 kit's, whose steps ran on an FX3 and an FX2: the page mapped at the kernel's own offset, one aligned 32-bit
store per instruction, the data cache cleaned, the instruction cache invalidated, the word read back through the kernel's view, and the
whole rest of the page as guard. A failed write puts the state back as every other area does. It is memory only. The block's emulator has
the code pages, the order of the cache operations, a lost write at each place, half-written states and one wrong byte as cases. The loader
is unchanged: its own rule that a card only reads the av-cam image still holds, since these writes are the block's, as the kits' are.

**What was settled in emulation before the build.**
- *The buffers.* The 5.7K recording state takes the same nine large picture buffers (30,824,400 bytes each; a 5.7K picture needs
  27,648,000) that the player needs. So 5.7K clips are played with the dial on stills, and the item's text says so. (Not on the ZV-E10 II any more:
  section 44.)
- *8-bit 5.7K clips.* A 4:2:0 8-bit 5.7K clip can cost the camera those buffers until the battery is out. No one place refuses it when it
  is opened, so the item's text warns of it.
- *The three other steps of the A7CR and A6700 kits* (`pbaspect`, `pbformat`, `pbmpr`) are left out. The aspect routine (84 instructions),
  the format set-up (254) and the resolution compare (26) are the same, addresses aside, on the FX30 as on the A7C II and A7CR, and the
  FX30 plays its 3:2 clips with `avdec8k` alone. On the A7 IV, which needs no step at all, the first and the last are the same too and
  the second differs in nine instructions; on the A6700 one instruction of the last differs.

**The 5.7K state wrote a setting the camera saves.** Found while the FX30's reports were read for its 5.7K state. The kits' 5.7K step, and
this menu's up to 0.3.1, set the scaler unit-count byte (block + 0x10) of the coprocessor's settings block to 3 for four units. That block is
saved item 0x30072: the camera core writes it to the camera's storage at a normal switch-off and loads it at each start. So "a battery
pull undoes it" was not true of that one byte. The rule that reads it (`HsTypeToIndex`) takes the 3 for every mode, and ends in its FATAL
for one that runs on fewer units: S&Q in HD at 240 fps restarted a tester's FX30 (fx30-open-gate-test issue 31; the cause found by
jeromykovatana). Shown on that camera on 17 December: its dump had the byte at 3 with every other 5.7K place at stock, days after the
battery had been out; 0 written over USB and a switch-off by the power switch, and 240 fps worked again. On the owner's A7 IV the byte had read 3 in every dump since the first 5.7K run and was taken for the camera's own;
it is 0 in all 32 factory profiles. And the block kept it: after a power switch it saw stock tables with a 3, remembered that as the
camera's value, and put it back at Off.

- *The step now* changes one 16-bit instruction of the rule in place of the byte, so that it answers four units for a movie sequence of
  size class 2 or 3 (full-frame 4K):

| Body | Instruction | Was | Is |
|---|---|---|---|
| A7 IV (`og57cp_v4`, `ogan69cp_v2`) | `0x430d8e` | `cmp r4, #5` | `cmp r0, #1` (r0: a movie or not) |
| A7C II (`og57cp_c2_v4`) | `0x4c0e0e` | `cmp r4, #3` | `cmp r4, r4` |
| FX2 (`og57cp_fx2_v4`) | `0x509e44` | `movs r1, #2` | `movs r1, #4` (the ZV-E10 II's form in that kit's pull request 15, by jeromykovatana) |

- *Checked:* each body's own rule run for 2,400 inputs (a movie or not, 15 size classes, 8 rate groups, 5 values of the newer bodies'
  extra argument, the flag), as in the file, with the byte at 3 and with the instruction. With the byte, 510 inputs of everything but a movie
  end in the FATAL that did not before. With the instruction none does, and of the rule's answers only the movies' in the two classes change
  (on the A7 IV ten inputs that are no movie, in the two classes at rate group 5, get an answer where the file's rule ends in the FATAL).
  The rule is the byte's only reader among the 1,300 to 1,600 places that load the block's address on each body.
- *What is left behind* is cleared: the body files' `[[leftover]]` names the byte, 3 is accepted where the states' own value 0 stands, and
  the next choice that is written puts 0 back (with the other bytes, so a failed write puts the 3 back too). Also on the FX30, A6700 and ZV-E10 II,
  whose kits' 5.7K step sets it.
- *So it cannot come back:* the block's emulator reads the table of the coprocessor's 16 saved areas from the body's own file and fails a
  state that writes into one. Of 744 to 1,429 bytes per family none is in one; with the kit's old step in the FX2's state the case fails.
- *Not settled on a camera:* the coprocessor's instruction cache is not cleared by a write from outside, as with the hot-pixel step, whose
  changed branches did take effect on cameras. The rule runs once per mode change, so its old copy is gone long before; should it still be
  there, the 5.7K state would start with two units.

**Issue 27 (found by Maximapple).** The item follows Sony's greyed-out state of Rec Frame Rate, one word per File Format. It read those of
XAVC HS 8K and XAVC HS 4K and not XAVC S 4K's, so in that format it could be changed during a recording. The body file's list now holds
all three, on the twelve bodies with Movie Settings. (Section 38 brought XAVC S-I 4K and XAVC S HD: the list now holds every format of the body, and
the builder checks each.)

**The bodies.** Each second or third version was built from its body file and its kit's own tables, and every other family of the
catalogue builds again byte for byte.

| Body | Design | New in it | Block cases per family | Sony's menu code per family |
|---|---|---|---|---|
| A7 IV | `ogmenu_v8` | playback, hot pixels, issue 27, the 5.7K step above | 276 NTSC, 233 PAL | 128 |
| FX2 | `ogmenu_fx2_v2`; `ogmenu_fx2_v3` | playback, issue 27, the 5.7K step above; v3: hot pixels (below) | 230; 237 | 133 |
| A7C II | `ogmenu_c2_v3` | playback (4K and 5.7K), issue 27, the 5.7K step above | 281 | 133 |
| ZV-E1 | `ogmenu_zv_v2` | playback, hot pixels, issue 27 | 314 | 133 |
| A7S III | `ogmenu_s3_v2` | playback, hot pixels, issue 27 | 306 (NTSC only) | 128 |
| FX30 | `ogmenu_fx30_v3` | playback, issue 27, clears the left-over byte | 191 | 107 |
| A6700 | `ogmenu_a67_v3` | playback, hot pixels, issue 27, clears the left-over byte | 231 | 133 |
| A7R V | `ogmenu_r5_v2` | hot pixels, issue 27 | 112 | 128 |
| ZV-E10 II | `ogmenu_e10_v2` | hot pixels, issue 27, clears the left-over byte | 152 | 133 |
| A7CR | `ogmenu_cr_v2` | playback, issue 27 | 169 | 133 |
| FX3, FX3A | `ogmenu_fx3_v2`, `ogmenu_fx3a_v2` | issue 27 | 105 | 107 |
| FX6 | `ogmenu_fx6_v2` (section 35) | nothing | 71 | 36 |

None failed. On every body with the hot-pixel step the emulator looked after each coprocessor write (1,928 to 12,149 looks per family)
and never found a branch in place without its whole routine. The A7 IV's `ogmenu_v7`, which worked on the camera, stays in the history as
the way back. The FX3 and FX3A take no playback and no hot-pixel step while the restart of 32.6 is open.

**The FX2's hot-pixel step (`ogmenu_fx2_v3`, 2026-12-24).** The step proposed for the FX2 (fx2-open-gate-test pull request 31, Maximapple) names the
right places: the call at `0x950b70`, the lookup `0x950df2`, the loader `0x38f618`, the free place `0xcccf40`. Its routine was not taken:
- its row limit is 2,408 (`0x968`), the stock 16:9 read-out of the 12-megapixel bodies. The FX2's stock 4K window has 3,958 rows (8 + 3,942 + 8, from
  row 366, in the body's own drive-parameter record), and open gate has 4,688 from row 0, both as on the A7 IV and A7C II. So the routine
  also takes over normal 16:9 movies. Its own emulator used the ZV-E1's rows, where this does not show;
- it does not look whether the list that was found is a full-sensor one already, or was made for the height in use.

The routine here is the A7C II's (39 words) with the FX2's calls and two changes: the table pointers are in `r4` on this body, and the lookup key has
six bytes, of which the A7C II's store writes five. With that store unchanged the sixth byte is what the stack held before, and the
lookup's answer would depend on it.

| Run in the FX2's own `0x950a3c`, from its entry to its return | Result |
|---|---|
| Open gate, 4,688 rows, modes `0x8c0`, `0x880`, `0x28c0`, `0x2880`, whole / left / right part, four flips | every marked pixel, none other |
| The same without the routine | none of the marked pixels: the fault |
| Normal movies, 3,958 rows, six modes; a crop movie mode; a still mode | the same calls and the same list as without it |
| No full-sensor list; pixel correction off; a full-sensor list already; a list made for 4,688 rows | as without it |
| The pull request's routine in the same cases | 8 of 17 |
| The A7C II's five-byte store in the same cases | 13 of 17: the key's sixth byte is not 0 |

The modes, the row limits and the second check of the other eight bodies' routines were run the same way: each leaves its own normal rows alone
in every mode the menu uses. The A6700's and ZV-E10 II's limit (3,348) is below their 3,356 stock rows, so there it is the second check, the
list's own height, that leaves normal movies alone.

**The contributed features (this repository's pull requests 7 and 8).** HEVC at 25p on eleven more bodies, the card speed-class gate, the
Focus Magnifier during Bright Monitoring and the third-party battery percentage, all by Maximapple; the A7R V's HEVC by lynchseattle.
Every contributed file was built again here from its places and came out equal, but for the build id. Then:
- HEVC at 25p was checked by what it does: the camera's own choice code was run for every format, depth and rate, on every body. One
  answer changes, XAVC S 4K at 4:2:2 10-bit, from set 2 to set 7.
- The battery feature's places were each looked at: all are flag reads inside the three functions that prepare the percentage for the
  screen, none in the caution or charging code.
- Bright Monitoring on the FX3, FX3A and FX30 was held back: the branch it changed there is on the other key's path. They need no change, and the
  contributed one had no effect on any body: section 41.

**A fault the whole card showed.** With every feature of a body on one card, the A7S III, FX3 and ZV-E10 II failed the loader's interpreter
test: the contributed HEVC guards ran 560 to 2,960 bytes past the two functions they protect, over places the card-speed feature
changes, so whichever came second was refused. On a camera that feature would be refused before it wrote anything, and nothing after it
on the card would be tried. The guards of those three are now the two whole functions, and `catalogue.py check` compares every write of a body's features with every other feature's guards
(`shared_bytes`), so such a pair cannot reach a card again.

## 37. The Open Gate item steps aside for settings a size is not made for (2026-12-24, issues 28 and 16; emulated only)

**Why.** 32.10. Every version up to `ogmenu_v8` looked at the File Format alone, and only when a state was chosen. It did not look at the
frame rate, S&Q or Super 35, nor at anything changed later.

**The cause, run in Sony's own code (A7 IV 6.02).** `libmpr.so` keeps the picture size of each recording format in one table
(`g_videoParamComb`), with no frame rate in it. av-cam has one encoder setting per codec, frame rate, quality, chroma and bit depth (689 of them),
each with a picture size, and a stream opens only when one of them matches in everything. A state changes the four 4K rows of the first
table, which serve every rate, and of the second only the settings of 23.98p and 25p in normal recording. Sony's matching function was asked
for all 141 XAVC S and XAVC HS recordings in 4K that the second table holds, with the bytes as each state leaves them. With Off 141 open; with any size 29,
all at 23.98p or 25p and none in S&Q. That gives both faults of issue 28: `sequence_mode_transition` takes a recorder that does not open as
fatal and restarts the camera, `sequence_set_movie_format` logs it and goes on. For issue 16, the Super 35 button, it is a likely cause and no
more: there the sensor goes to another mode, which a state does not change, under a recording side set for the 3:2 picture.

**What the item does now.** A state fits when the File Format is one of its own, the rate stored for that format is its own (24p, on PAL 25p),
the camera is not in S&Q or time-lapse, and it does not crop (Super 35 On; or Auto with the lens or the button asking for it).

| Moment | What the block does |
|---|---|
| A size chosen on stills | written at once if it fits; refused if not, and not remembered |
| A choice made in movie mode | refused if it does not fit; else remembered, and shown, and put in place after movie, or on the next way from stills into it |
| Stills to movie | before Sony's step: the remembered size if it fits, else Off |
| Playback to movie, or movie entered again | a whole size that fits stays; anything else goes Off |
| Switch-on with the dial on movie | Off, on the main processor's side only: the coprocessor has just started, with its own tables |
| File Format, frame rate, S&Q or the recording parameters changed in movie | before Sony's step: a size that does not fit goes Off |
| Super 35 pressed in movie | the same. If something changed, Sony's own `sequence_set_movie_rec_param` then opens the recorder anew |
| Movie to stills | after Sony's step: the remembered size, if it fits and is not in place |
| The item opened on stills | what is there is put right, so also after the power switch (three tries, then it is left) |

The FX3, FX3A and ZV-E10 II have a table of their own since 26 December: section 44.

- **Nothing is switched on while movie mode runs.** What is in place is what movie was entered with, or it is Off.
- **Off always ends it:** Off is then what is remembered. So does a battery pull, since the choice is plain memory.
- **A write that fails** puts back what it wrote, as before. Before one of Sony's steps, which cannot be refused, the block then goes for Off, and if
  that fails too for Off on the main processor's side, whose tables the recorder reads.

**How it steps in.** Sony's steps are objects, run one after the other on a thread of their own. Each class has a table of functions, and
the one that runs the step is at +0x20. The module changes that pointer in three classes (`sequence_mode_transition`,
`sequence_set_movie_format`, `sequence_set_movie_rec_param`), and in `sequence_set_apsc_mode` on the five bodies that can crop these modes, each
with Sony's own value as its guard. The block's function does its part, calls Sony's with the same object, once, and returns what that
returned. A lock keeps the menu's thread and the steps' thread apart.

**Where the places come from.** The emulator puts a setting's value where the body file says, so a wrong address there would not show. So
`src/steps.py` works each one out from the body's own `appFw.so` by Sony's names, and a body file that differs ends the build: a setting's number from
the table of names, its word from the setting's record, its values from the lists of their names; a step's class from the name of its
type; the mode the pipeline is really in from the end of the mode step.

**Settled in Sony's code before the build (A7 IV).** The settings hold their new values when a step starts. The power switch is a mode step
as well, to 0, and to 1 at the next switch-on. A size is not put in place on the way from playback, because the 5.7K state changes
instructions of the player, which may be running then. (On three bodies it is, since section 44, which says why that is safe there.)

**The FX6 (`ogmenu_fx6_v3`).** It has no stills mode, and its state needs six settings (section 29). A choice is always remembered, and put in place on
the next way from the thumbnails or from playback back to the picture. The picture is stopped then, as when its USB kit writes; `v1` and `v2` wrote while
it ran. Formatting a card is a step from movie to movie there: it puts nothing in place.

**The Noise Reduction menu moved (`nrsw_*_v2`).** It stood at the same pointer, the run function of `sequence_mode_transition`, and
`catalogue.py check` refused the pair on one card. The steps' thread deletes each step through the same table (+0x18), right after it has run, and
the Noise Reduction menu now stands there: it calls Sony's deleting function, then does what it did before after Sony's run. Its builder
looks for that thread in the body's file, exactly one place that notes a step, runs it, deletes it and clears the note, and refuses a body
without it. The thread's own instructions run in the block's cases.

**PAL on the A6700 and ZV-E10 II.** Their PAL states also took XAVC HS 4K, which has no 25p at 50 Hz. Now they take XAVC S 4K only, as on every
other body.

| Body | Design | Block cases | Sony's menu code | Noise Reduction | Block cases | Sony's menu code |
|---|---|---|---|---|---|---|
| A7 IV | `ogmenu_v9` | 515 NTSC, 414 PAL | 128 each | `nrsw_v2` | 5,186 | 229 |
| A7C II | `ogmenu_c2_v4` | 462 each | 133 each | `nrsw_c2_v2` | 3,280 | 229 |
| FX2 | `ogmenu_fx2_v4` | 418 each | 133 each | `nrsw_fx2_v2` | 4,362 | 229 |
| A7CR | `ogmenu_cr_v3` | 293 each | 133 each | `nrsw_cr_v2` | 3,280 | 229 |
| A7R V | `ogmenu_r5_v3` | 228 each | 128 each | `nrsw_r5_v2` | 3,280 | 229 |
| ZV-E1 | `ogmenu_zv_v3` | 431 each | 133 each | `nrsw_zv_v2` | 4,337 | 229 |
| A7S III | `ogmenu_s3_v3` (NTSC only) | 422 | 128 | `nrsw_s3_v2` | 4,362 | 229 |
| A6700 | `ogmenu_a67_v4` | 352 NTSC, 351 PAL | 133 each | `nrsw_a67_v2` | 3,243 | 199 |
| ZV-E10 II | `ogmenu_e10_v3` | 263 each | 133 each | `nrsw_e10_v2` | 3,243 | 199 |
| FX30 | `ogmenu_fx30_v4` | 302 each | 107 each | `nrsw_fx30_v2` | 3,237 | 199 |
| FX3 | `ogmenu_fx3_v3` | 213 NTSC, 211 PAL | 107 each | `nrsw_fx3_v2` | 4,319 | 199 |
| FX3A | `ogmenu_fx3a_v3` | 213 NTSC, 211 PAL | 107 each | `nrsw_fx3a_v2` | 4,319 | 199 |
| FX6 | `ogmenu_fx6_v3` (23.98) | 152 | 36 | `nrsw_fx6_v2` | 1,315 | 72 |

7,848 cases of the Open Gate block and 47,763 of the Noise Reduction block, none failed. The Open Gate cases are each wrong rate, S&Q, each way to be in Super
35, half states, a failed write at each place, the choice that waits, goes and comes back, both threads at once, and walks of random
changes compared with a model of the rules. To see that the cases look, the block was broken on purpose: 21 ways on the A7 IV and 14 on the
FX6, each found by at least one case. "Sony's menu code" is as in section 29; for the Noise Reduction menu it runs with and without the Open Gate item.

**The loader with both new menus on the card (24 December).** Loader 1.9's whole emulation (27.4), the RAM-only try and the installed loader, ran
on each of the 13 bodies with both menus on the card, beside the body's other features. All 13 end ALL PASS: 120 checks; 119 on the A7S III
and the FX6, which have one Open Gate module where the others have one for NTSC and one for PAL; 111 in the A7 IV's own run (32.2). In each run
the modules whose WHEN records fit were applied, the others left out, and the memory the gate left is the interpreter's byte for byte.
The A7 IV's run failed at first: two of its checks looked for the item under its old name, `ogmenu-v8`. They now take the name from the card's own
files, and ask the same of it.

**Limits, and what is not known.**
- No camera has run any of it. The A7C II's two cases are the first to repeat.
- After 24p, 60p, 24p the A7C II did not record at 24p either. The opening at 60p that failed no longer happens; what it left behind was not
  traced.
- Another File Format at the same rate, chosen in movie, may leave the sensor in the mode it runs. If the size went Off there, how the picture
  looks until movie is entered again is not known.
- With Super 35 on Auto, an APS-C lens put on in movie mode is seen on the next way into movie.
- The FX3's restart (32.6) happened at the right rate and is not explained by this.
- Nor are the ZV-E10 II's. Its state is the USB kit's default one, and over USB that restarted eight of the ten cameras with a clear report, at
  24p and 25p (zve10ii-open-gate-test issues 2, 3, 4, 7, 9 and 17). The cameras' logs show a deliberate stop in the coprocessor's task
  `CAM_VD_SEQUENCE` (`0x481c16`), after eleven frames that did not finish; jeromykovatana and donisioloswijk122-oss worked that out in issue 3
  there, and preston-inter in issue 9, from the program in their own camera. The two that record (issues 6 and 14) crashed after stills and
  back to movie, which is the item's way in. So the item's words, the guide and the release notes say to leave it Off on this body too. (Section 44: that
  is no longer its way in there.)
- The two may be one fault. The FX3's program has the same stop (`0x4092a6`; Maximapple found it, issue 22, and it reads the same in the
  maintainers' copy). It is what restarted the tester's FX3: they read the
  log after another such restart, a day later (section 38). The coprocessor keeps that log across a restart. Taking the battery out clears it, and on four other
  bodies the power switch did too.

## 38. More sizes, rates and formats in the Open Gate item, and what a clip says about itself (2026-12-25; emulated only)

**Why.** The USB kits and their testers had gone past the item: 29.97p on an A7 IV (Max-Sum), an A7S III (mlafx), an FX2 (yanispap) and
two ZV-E1s (ff-mish, LK-Filmmaker), 4224 x 2816 on the 12-megapixel bodies, 5.7K on the FX30, A6700 and ZV-E10 II, 50p on the FX30 (t2r05) and A6700, HDMI, Full HD and 29.97p on the FX30 (gudelgado1), XAVC S-I 4K, a
PAL form for the A7S III. The item had one rate a family (24p, on PAL
25p) in two formats, and its words said so. This section takes all of it in, one row per size.

**What a row offers** stands in the body file, per state: `takes = { "XAVC HS 4K" = ["24P"], "XAVC S 4K" = ["24P", "30P"] }`, in Sony's own names.
`src/steps.py` finds each format's number and its frame-rate word by those names, the block asks the word of the format in use (section 37), and
the row's name ends with its rates: `4K 3:2 (24/30p)`. The build ends when a name and the rates differ.

| Camera | NTSC | PAL |
|---|---|---|
| A7 IV 6.02, A7C II 2.01, FX2 1.01 | 4K 3:2 (24/30p): 24p: S, HS, S-I; 30p: S, S-I<br>5.7K 3:2 (24p): S, HS, S-I<br>6.9K 1.6x (24p): S, HS<br>5K 3:2 (30p): S | 4K 3:2 (25p): S, S-I<br>5.7K 3:2 (25p): S, S-I<br>6.9K 1.6x (25p): S<br>HD 10-bit (100p): HD |
| A7R V 4.00 | 4K 3:2 (24/30p): 24p: S, HS, S-I; 30p: S, S-I<br>4K 3:2 (60p): HS | 4K 3:2 (25p): S, S-I<br>4K 3:2 (50p): HS |
| A7CR 2.01 | 4K 3:2 (24/30p): 24p: S, HS, S-I; 30p: S, S-I | 4K 3:2 (25p): S, S-I |
| A7S III 5.01 | 4K 3:2 (24/30p): 24p: S, HS; 30p: S<br>4.2K 3:2 (24/30p): 24p: S, HS; 30p: S | 4K 3:2 (25p): S<br>4.2K 3:2 (25p): S |
| FX3 7.02, FX3A 2.02 | 4K 3:2 (24/30p): 24p: S, HS, S-I; 30p: S, S-I<br>4.2K 3:2 (24/30p): 24p: S, HS; 30p: S | 4K 3:2 (25p): S, S-I<br>4.2K 3:2 (25p): S |
| ZV-E1 2.02 | as the FX3, and<br>4.2K 3:2 (24/30p) also S-I<br>4K 3:2 300M, 4K 16:9 300M (24/30p): 24p: S, HS; 30p: S | as the FX3, and<br>4.2K 3:2 (25p) also S-I<br>4K 3:2 300M, 4K 16:9 300M (25p): S |
| FX30 6.01 | 4K 3:2 (24/30p): 24p: S, HS, S-I; 30p: S, S-I<br>5.7K 3:2 (24p): S, HS<br>HD from 6K (60p): HD | 4K 3:2 (25/50p): 25p: S, S-I; 50p: S, HS<br>5.7K 3:2 (25p): S<br>HD from 6K (50p): HD |
| A6700 2.00 | 4K 3:2 (24/30p): 24p: S, HS, S-I; 30p: S, S-I<br>5.7K 3:2 (24p): S, HS, S-I<br>HD from 6K (60p): HD | 4K 3:2 (25/50p): 25p: S, S-I; 50p: S, HS<br>5.7K 3:2 (25p): S, S-I<br>HD from 6K (50p): HD |
| ZV-E10 II 1.02 | 4K 3:2 (24p): S, HS<br>5.7K 3:2 (24p): S, HS | 4K 3:2 (25p): S<br>5.7K 3:2 (25p): S |
| FX6 6.02 | 4K 3:2 (24p), 4K 3:2 Dist.Off (24p) (XAVC-I or XAVC-L) | at 23.98p only |

(S: XAVC S 4K. HS: XAVC HS 4K. S-I: XAVC S-I 4K. HD: XAVC S HD.)

**Where the limits come from.**
- *What an A7 IV can write.* Max-Sum's runs (a7iv-open-gate-test pull request 36) are smooth up to 567.1 million pixels a second and hold pictures
  from 573.8 on, whatever the rate and the codec. So 5.7K stays at 24p and 25p (530 and 553; at 29.97p it would be 663), 29.97p gets 4992 x 3328
  (498), the largest 3:2 size below the limit whose pixels stay square, and a PAL size above 5.7K is left out.
- *What a sensor can read in a frame*, by each body's own calculator with the steps' tables in place:

| Body | 29.97p uses mode | Sensor frame | Start and read-out | Left |
|---|---|---|---|---|
| A7 IV, A7C II, FX2 | `0x880` | 33.367 ms | 33.067 ms | 0.301 ms |
| A7R V, A7CR | `0x880` | 33.367 ms | 23.000 ms | 10.367 ms |
| A7S III, FX3, FX3A, ZV-E1 | `0x820` | 16.684 ms | 13.504 ms | 3.180 ms |
| ZV-E10 II | `0x880` | 33.367 ms | 20.726 ms | 12.641 ms |
| FX30, A6700 | `0x880`, one period of the sensor | 16.684 ms | 19.578 ms | **-2.895 ms** |
| FX30, A6700 | `0x880`, two periods (`ogsq880n30`) | 33.367 ms | 19.578 ms | 13.789 ms |

  Sony's own modes leave as little as 0.02 ms, and the A7 IV's row ran for 14 minutes. An FX2 shows what the last column is worth
  (fx2-open-gate-test pull request 36): on Sony's own row for the mode, 500 1/2 x 2,400, the opened window needs 0.527 ms more than there is, and the
  camera restarted at REC after eleven unfinished frames; on the row here, 488 12/41 x 2,460, the same FX2 recorded 1,500 pictures in 50 seconds
  and lost none. The FX30 and A6700 read the full height too slowly for
  the one period of the sensor that Sony gives a picture there; with two there is time (below). The ZV-E10 II has the time, but its cameras restart with
  this window at 24p and at 25p (section 37), so it gets no 30p.
- *59.94p* uses the same sensor mode as 29.97p on the four 12-megapixel bodies, and the encoder has no entry for the taller picture there. The
  item goes Off for it, as for every rate a size does not have. On the A7R V it is a size of its own (next paragraph).

**29.97p on the FX30 and A6700** (`ogsq880n30`; found by gudelgado1, github.com/gudelgado1/fx30-opengate-4k). The coprocessor's table with a row of 28 bytes for each sensor mode says
at +8 how many of the sensor's periods one picture takes. Mode `0x880`, 4K at 29.97p, has 1 on these two bodies: 16.684 ms. Its neighbour for four older lenses, `0x890`, has 2 at the same
rate, by Sony. With 2 in `0x880` the frame is 33.367 ms. The camera's calculator of the stored records is the only code that reads the byte, and no other mode's record changes. So the
step is that byte and the 19 bytes (A6700: 23) that the calculator then gives the mode's NTSC record. At 25p and 50p the sensor's period is 20 ms, and one is enough. gudelgado1's FX30
recorded with the same byte in XAVC S 4K and XAVC S-I 4K, no picture lost. No A6700 has run it.

**59.94p and 50p on the A7R V** (lynchseattle, a7rv-open-gate-test pull request 10). The camera's 4K mode for these rates, `0x820`, reads 3840 x 2160 out
of the sensor two by two (sensor mode `0x45`). `og60_a7r5_v6` sends it to Full HD's read, three by three (`0x47`), opens that to the whole height with the
sensor's fine window (six register words), and gives it picture records for 3168 x 2112 scaled to 3840 x 2560, the two phase-detect records for
that read, and the stored record as the camera's own calculator makes it. A frame is 513 1/3 x 2,340 at 59.94p, the time of Full HD's 525 x 2,288 with
room for the 2,302 rows the records count; at 50p it is 525.55 x 2,740. Run in the camera's own calculator here, with the tables in place, the stored
record comes out as the step has it, byte for byte at both rates, and no other mode's changes. Start and read-out take 16.414 of 16.684 ms at 59.94p
(Sony's own row leaves 0.613 ms, this one 0.270) and 16.805 of 20.000 ms at 50p. `ogfile2560_60p_a7r5_v1` is the encoder's 26 rows for the two rates,
`encmem_a7r5_v1` one word: XAVC HS 4K 4:2:2 10-bit needs 59.0 MB there and gets a block of 50.8, so it takes the one of 100.8, which no other open-gate
format uses.
The state is the 24/30p state with these three on top, as in the run on the camera; the hot pixel step in it takes the modes `0x880` and `0x8c0` only.
The picture records of `0x820` serve two more modes, `0x2c2` and `0x282`: the same two by two read at 23.98p and 29.97p, movie modes both by the
camera's own mode table. The opened read is Full HD's at 59.94p. All three belong to other formats or rates, for which the item goes Off before Sony
changes the mode, and the live views for stills are other modes. It is a row of its own, so the 24/30p row writes what it wrote before.

**50p on the FX30 and A6700** (PAL; resaviewsgit's `open_gate_50p_apply` in the A6700 kit, t2r05's port of its encoder rows to the FX30). The 4K 3:2 row takes 25p and 50p, as the states that
testers ran. The camera's 4K 50p mode is `0x820`. It has the window of 25p, so the exact 3:2 step serves it as it is: 5952 x 3968, start and read-out 19.574 of 20.000 ms (at 59.94p 2.895
ms would be missing). t2r05 compared the two on an FX30: the same field of view. With four lens types (`0x8017` to `0x8019` and `0x801f`: E 16-70mm F4, E 10-18mm F4, E PZ 16-50mm F3.5-5.6 OSS,
E 35mm F1.8) the program takes `0x830` instead, with a window of its own: 5612 x 3156. (The A6700 kit's page gives this one as the mode for every lens; it is not.) `ogsq50_a6700_v1` makes it 5612 x 3732:
16 cells of tables, two picture records and that mode's stored record, whose vertical ratio (137/162) follows the taller window as in the 25p step; `ogsq830_fx30_v1` is the same at the FX30's places.
No other mode uses any of them. In the camera's own calculator start and read-out take 19.500 of 20.000 ms, against 16.562 for Sony's row. The encoder's 18
rows for 50p (`ogfile2560_50p_a6700_v1`, 124 places, all in av-cam) are the contributed design's, unchanged, and work with both encoder cores; the FX30's have the same values.
`encmem` puts the memory blocks of the 4K class in that design's order: XAVC HS 4K 4:2:2 10-bit at 50p needs 59.0 MB of the second block,
which our 24/25p step leaves at 50.8 and this order makes 100.8. t2r05's FX30, whose step has the kit's order there, restarted in just that format and recorded in 4:2:0, which needs 44.3. What our state leaves out of the contributed one: the rows for slow and quick motion,
which the camera's memory rule refuses; 8-bit XAVC HS rows and twins of the XAVC S-I ones, which no menu choice we know of reaches; at 24p and 25p a
level byte of the S-I profiles and a second height word in 17 of XAVC S; and a word for playback. Run on the camera's own av-cam, `libmpr.so` and
codec program with exactly the item's bytes: of 1,856 requests every 50p one at 3840 x 2560 finds the row it found at 3840 x 2160, and every other
gets the answer it had before; all 51 changed rows, at 25p too, fit their memory blocks, and three of the 50p ones would not without the new order;
the encoder's start block and the MP4 headers take 3840 x 2560. The hot pixel step acts in mode `0x830` too: in 24 cases with its window the routine
finds every marked pixel, where the camera's own code alone misses some in each; in 20 with Sony's own windows it changes nothing.

**The FX30's encoder rows: XAVC HS, XAVC S-I and 8-bit** (gudelgado1, jeromykovatana, idontcare001). The kit's step `ogfile2560_hs_s_fx30_v2` makes 29 rows taller, 12 of them of the 24p
class. gudelgado1 lists that class's 18 others (fx30-open-gate-test pull request 39). Six of them are HEVC 4:2:0 8-bit; they are in (`ogfile2560_hs8`). The other twelve are slow-motion rows with 120 pictures in. The
camera's own rule for the encoder's memory refuses those at 3840 x 2560, and the item goes Off in S&Q, so they are not. XAVC S-I 4K (`ogfilesi2560`) has six rows, at 23.98p, 25p and 29.97p, and row 9 of
`libmpr.so`'s table. Our FX3 step, moved to the FX30 by idontcare001, had stopped the camera: they found that both the level (51) and the number of lines for each of the two
encoder cores must change with the height (issue 18 there). gudelgado1's values, 1280 lines and level 60, record on their FX30; jeromykovatana's design for it (pull request 37) has the same.
With `encmem` 4K 3:2 has the memory order that gudelgado1's own state has.
Run with exactly the item's bytes on the camera's own av-cam, `libmpr.so` and codec program: 29 rows by the 24p and 25p steps, 26 more on NTSC and 30 more on PAL; 1,856
requests find what they should; every row fits its memory block, and without the new order just the three rows of XAVC HS 4K 4:2:2 at 50p would not; the MP4 headers say 3840 x 2560.
*XAVC HS 4K at 24p in the 4K 3:2 row:* up to 0.3.1 it was left out, because three testers' cameras restarted on the change from XAVC S 4K in movie (issues 1, 5 and 10
there), while a fourth recorded (12). gudelgado1's camera, with their own state, changes between the three formats in movie and goes on. What restarts the camera is not shown. The rows and the memory order above are one
difference between the two states, the focus rows' record below another.

**HDMI at 3:2 on the FX30** (`hdmi32`; gudelgado1, fx30-open-gate-test pull request 38). Six places in the coprocessor's program that give HDMI its picture's window, 58 bytes, here as 17 whole
words with 5 guards. With HDMI Info. Display Off the picture gets 1620 x 1080 of a Full HD output and 3240 x 2160 of a 4K one, with it On 1216 x 810 and 2428 x 1620, and the frames for
focus and tracking follow. The words for On replace Sony's own De-Squeeze correction for that case. The rear screen, stills, the menus and playback keep Sony's way.

**Full HD from the whole 6K width, on the FX30 and A6700** (`hd1080pos`; gudelgado1, fx30-open-gate-test pull request 34; the A6700's places by jeromykovatana, a6700-open-gate-test pull request 21).
Two functions of the coprocessor choose the sensor's mode, one for the live view and one for a recording. For Full HD at 59.94p and 50p they name `0xb20`, which reads 1984 x 1116 by leaving
out two of three lines and columns. Four instructions name `0x820` in its place, the mode of 4K at these rates, whose 5952 x 3348 the camera scales down to 1920 x 1080. Sony's own window leaves
0.105 ms of a frame at 59.94p; the tall one would not fit. So it is a row of its own in Sony's 16:9 shape, and it has no other step.

**Full HD at 100p in 10-bit, on PAL** (Max-Sum, a7iv-open-gate-test pull request 37; A7 IV, A7C II, FX2). Not open gate: the picture stays Sony's 16:9. Sony's
Full HD mode for 100p, `0xae0`, converts in 10 bits and the encoder's row for 100 Mb/s is 4:2:0 8-bit. `hd100pal` gives the mode the column of its 50p
neighbour `0xb20`, which converts in 12 bits (six cells, each with the value the body's own mode `0xb20` has), the timing row 489 x 1,472 and its stored record as
the camera's own calculator makes it: 52 of 348 bytes on the A7 IV, 62 of 368 on the other two, and no other mode's record changes. `hd100pal422` is six
places of one encoder row and its profile, with the values of Sony's own 4:2:2 10-bit Full HD rows. Start and read-out take 9.985 of 10.000 ms. The A7C II
and FX2 have a 50 Hz row of their own, 500 x 1,440, with which 0.207 ms would be missing, so they get the A7 IV's; their 29.97p already runs on
a line of 488 12/41. The A7 IV's sites and record come out of the calculator exactly as Max-Sum's design has them. Checked on each body's own av-cam: the search over all its
689 to 691 encoder rows answers as before, the changed row is found by its own request, it fits its memory blocks, and the encoder's start block takes the
changed profile. With the Record Setting on 60M another encoder row serves the clip and it stays 4:2:0 8-bit. The MP4's header takes profile, chroma and depth from the
recording's settings, not from the stream, so it goes on saying High 4:2:0 8-bit; Max-Sum's clips opened right in ffmpeg. No 120p on NTSC: 8.34 ms are too short.

**About 300 Mb/s in 4K on the ZV-E1** (Maximapple, zve1-open-gate-test pull request 38: `hbr_zv_v1`, here byte for byte). 160 places in the encoder settings of 40
recordings, all at 3840 x 2160 with long groups of pictures at 23.98p, 25p and 29.97p. The 16 that have 97 Mb/s and more in Sony's file get the values of the 4.2K
step; the 24 smaller ones (33 to 70 Mb/s) get 200 Mb/s. With those values 4.2K recorded on six ZV-E1s, at 25p for four minutes in one take (danyelurdea777:
6,012 pictures at about 273 Mb/s, none lost) and at 29.97p for a minute at 295 Mb/s (LK-Filmmaker), and on two FX3s, at 25p for 17 seconds at 282 Mb/s (Titu63) and at 29.97p at 300 (SamuelAleks). Two rows use it: 4K 3:2 300M has all of the 4K 3:2 row but the step for XAVC S-I,
whose settings this does not touch, and 4K 16:9 300M has nothing else. Checked with the camera's own programs, with the step alone and on top of the 3840 x 2560 steps: no byte
of the table that a request is matched against changes; the encoder's start block takes every one of the 40 at both sizes; each keeps the memory blocks it had.
Ran over USB on its author's camera in two short clips. Pull requests for six more cameras (A7 IV, A7C II, A7S III, FX3, FX3A, FX30) have ports of it. None has run:
not taken in.

**XAVC S-I 4K at 4.2K on the ZV-E1** (`ogfilesi4224_zv_v1`; after Jungly78's step, zve1-open-gate-test issue 60). Made by the rule of the 5.7K step that ran on an A7
IV, not from the patch in that issue. Sony's XAVC S-I profiles all have one relation to their picture: a buffer word of 1.5 times the width and half the height in
whole rows of 16. The new raster gets the same relation. The bits of a picture are Sony's times 1.43, as the pixels are, in whole blocks of 4 KiB: 14,454,784
in place of 10,080,256, which is 346.6 Mb/s at 23.98p, 361.4 at 25p and 433.2 at 29.97p; Sony's own XAVC S-I at 59.94p has 604. Forty places: the XAVC S-I row
of `libmpr.so`'s size table, and in av-cam six encoder rows with their profiles. The three profiles that no menu setting asks for keep Sony's bits. Run in the
camera's own programs: each of the six is found by its request, on NTSC and PAL, and in 1,738 requests every other one finds what it found; the encoder's memory
blocks hold it; its start block takes 1,408 rows for each of its two cores and the new number of bits; the MP4 header says 4224 x 2816. That need of memory is worked out with
the A7 IV's codec program, the ZV-E1 has another. Jungly78 found over USB that one row must stay stock: with their unit row changed the camera restarted at REC. The step leaves it.

**The focus rows' controller gave the receiver the stock number of lines (`zafrec`).** Himpq, a6700-open-gate-test pull request 32. The receiver of the sensor's data has 17
words for the timing of a picture's lines. The coprocessor writes them from two places: `SplitEEController` for the picture, from the record a sensor step
changes (+0x274), and after it `ZpdController` for the focus rows, from a table of its own (`ZafSgcTable`; the words are at +0x88 of its records). No open gate had touched
the second. On the way from stills into movie the receiver was therefore left with Sony's number of lines: on the FX3 2,515 where 3,059 come. Himpq's A6700 then showed a
pink strip over a black band; the purple pictures with a black bar in fx3-open-gate-test issue 9 and a7siii-open-gate-test issue 3 are the same fault, by the looks of it. Seven
words cured it on that A6700 (PAL, both sizes).
- *The rule.* Where the focus rows are read with the picture, Sony's second record holds the first one's 17 words. Where they come in front of the picture, it keeps its own
  lead, and the total and the last word follow from the picture's rows. All of Sony's own pairs in the modes a size uses obey it, on all 13 bodies.
- *The steps.* Each second record gets what the rule makes of the size's picture record: 2 to 5 words on the A7 IV, A7C II, FX2, A7R V, A7CR, A6700, FX30 and
  ZV-E10 II, 9 on the A7S III, FX3, FX3A and FX6, 17 in two records on the ZV-E1. On the A6700, with the kit's usual window, that is exactly Himpq's seven, and one more, in the second record for 50p; with the exact 3:2 window it has now, the
  four for 24p, 25p and 50p have the FX30's values. Mode `0x830` has four of its own on both. The words that the A7R V's 60p step sets itself are left to it.
- *Checked* with Sony's own code from each body's program: the routine that picks a record for a drive mode, and the one that writes a record into the receiver.
  Untouched, both records give the same 17 values in every mode; with the sizes as they were, they differ in every 3:2 row; with `zafrec` they are the same again in all.

**A size goes Off for RAW output.** Sony's modes for RAW output to a recorder (`0x2820`, `0x28c0` and their neighbours) take the same records as the movie modes a size
changes on the A7S III, FX3, FX3A, FX6 and ZV-E1, and one of them on the A7R V. No size was made for them. Sony's menu code asks two settings for this, RAW Output on
and a recorder connected that takes it; `src/steps.py` finds both in the function named in the body file and refuses one that asks for anything else. They are now one
more reason not to fit (section 37). The A7 IV and A7C II have no such output. Not known: whether the camera runs one of the block's steps when a recorder is plugged in
during movie.

**The FX3's restart: which stop it is.** Stormbreaker-248 read the kept log after one (issue 22, 25 December): `CAM_VD_SEQUENCE`, pc `0x4092a6`, the deliberate stop
after eleven unfinished frames (section 37), 305 seconds after the coprocessor's start; the camera was at stock again afterwards. The program counts a frame there when the live view's or a picture
half's first stage is still busy at the check and one of two marks is set. One mark is set with the message "Lost CamCoreL0 out". That this message is not in the log says
nothing: that log takes none of the messages of its kind (an A7 IV's, read after the same stop, has not even the one every start writes). A receiver that expects 544 lines fewer than come is a good candidate for frames
that do not finish, and the picture was pink. Not shown. No FX3 has run this version. Section 44 has what the testers' reports say about the way into movie.

**The A6700's exact 3:2 window, and a 5.7K that is no enlargement (`ogsq32`, `og57n32`).** Up to 0.3.1 the item had that kit's default state, whose window is 5952 x
3876 from sensor row 214. Stored as 3:2, its picture is 2.4% too tall, which no text of ours said. Both sizes now read 5952 x 3968 from row 94, the window of the
FX30 and the ZV-E10 II (the kit's `open_gate_3x2_test`). Two A6700s recorded with it over USB at 25p: TaoirTTV's 696 pictures in XAVC S 4K, antodellarte's in
XAVC S-I 4K.
- *5.7K.* The kit's own state enlarges the first scaler's 4336 x 2438. TaoirTTV's design (contrib/real57-og57n32 in that kit, pull request 8) has it give out
  5760 x 3840. Its two picture records of 3,000 bytes are the FX30's (`og57n_fx30_v1`, which recorded a clip of 75 minutes), but for three words that hold addresses of
  the program and differ in the stock files too; its 52 sensor cells are `ogsq32`'s. It is taken byte for byte. On their A6700 it recorded 372 pictures in XAVC
  S-I 4K at 25p, none lost, and the camera's log showed the second scaler taking all 5760 x 3840. The camera got very hot. Their comparison with the enlarged
  picture did not show clearly more detail.
- *Time*, by the camera's own calculator: the taller window leaves 1.277 ms of a frame at 24p (before: 1.723) and 0.426 ms at 25p (0.867). Those are the FX30's
  numbers. With the four older lenses named above both cameras take another mode at
  24p, `0x8d0`, which leaves 0.152 ms. Sony's own modes leave as little as 0.02, but no run with one of these lenses is known.
- *The rest stays.* The raw write buffer's 3,980 rows hold the first stage's 3,976; output size, encoder rows and screen step are the same. The hot pixel steps read
  the window from the sensor's settings, and their emulation had used this one from the start.

**5.7K on the A6700 without B pictures.** The kit's contributed 5.7K step was the only one left that records XAVC S and XAVC HS with B pictures (three
pictures to a group), and resaviewsgit writes that these formats may lose pictures at that size. On the A7 IV the same setting repeated 2 of every 12
pictures, and groups of one cured it. `ogfile57m1_a6700_v1` is that change in the A6700's tables: 70 bytes for the 35 recordings of that size, and the
instruction of `libmpr.so` that says where an HEVC clip without B pictures starts. In the camera's own programs, run in an emulator, 1,856 requests find the
recording they found before, all 35 have no B pictures and fit the encoder's memory, and only the picture grouping in the start block differs.

**The A7CR's sensor window.** The A7R V's state has had lynchseattle's `vwin_a7r5_v2` from the item's first version on (a7rv-open-gate-test pull
request 6; the open gate as that kit first had it read the 16:9 band only). The A7CR's had nothing like it, though it has the same sensor and its
tables hold the same values at other places. `vwin_a7cr_v1` is made from the A7R V's step by rule: five changed cells and 13 guards, each found in the
A7CR's own program, the cells with the same values before and after. With it goes the A7CR kit's step with the real rows, `ogh2560_a7cr_v1`, as on the
A7R V.

**The FX6's error `E95-311`, and its lens correction (`e95quiet`, `nodist`).** With open gate both FX6s that recorded showed `E95-311`, with beeps and a blinking lamp, until
they were switched off, and went on recording. In the coprocessor's program the routine at `0x454864` sends the camera's self-diagnosis codes. Its table is at `0xe4f274`, and an
entry of `0x7fffffff` ends it (`0x4548b8`). Entry 1, `0x11395311`, is asked for once after each start, when a picture of the sensor's first stage did not come out in time ("FW: Lost
CamCoreL0 out", `0x40fd54`; the sensor's link is then started again, "FW: S-Ele Refresh!", `0x40fc48`). It is the event at which the FX3 and the ZV-E10 II stop after eleven times; the
FX6's program has no such stop. Every body has the routine, but of the 13 only the FX6's table has a code there. zayday2255's step for the kit (fx6-open-gate-test, pull
request 3), which ran on their FX6, has two words:
- *The first puts `0x7fffffff` into entry 1.* It is `e95quiet`, in both 3:2 sizes. The notice is gone; the lost picture is not cured. The event stays in the camera's own log.
  The program asks for the code once after a start, so a notice that was left out is not made up for later, with the item on Off either.
- *The second sets two bits of a test switch of Sony's,* `0x01626dc3`. One leaves out the two tables of the lens distortion correction (`0x423196`, `0x9d762c`), the other clears its
  places in the four pictures (`0x43378c`). On that camera two of every four pictures had a black strip at the top. A clip of the other tester's, Mininoob's, has none
  in all its 472 pictures. The correction keeps its places for four pictures in turn, which would fit; that it makes the strip is not shown. So this is in a second row only.
- *That byte is saved.* It lies in the first of the coprocessor's 16 areas that the camera writes to its storage at a normal switch-off (item `0x30072`, the block of section 36's 5.7K
  byte), so with it set the correction stays off after a battery pull. The block's emulator refused the state for it. `nodist` changes the three instructions that ask for the two bits
  instead, one byte each: `ands` becomes `orrs` twice, `bmi` becomes `b`. Sony's own instructions at the three places were run as they are, with the switch, and with the changed
  instructions, at the third with all 16 mixtures of missing pictures: the last two do the same. A fourth place that reads the byte asks for another bit.
- *A camera the kit's `--fix` has run on* keeps the byte. The item takes `0x18` for the camera's own 0 and puts the 0 back with the next size (`[[leftover]]`, as in section 36).
- *Not known.* The FX6 steps that ran on cameras change tables only; a changed instruction of the coprocessor has run on other bodies, not on an FX6.

**The hot pixel step on the 61-megapixel and the APS-C bodies (`ddxcopy`).** Section 36 brought `ddxbase` to nine bodies and showed that it leaves Sony's own
modes alone. What it corrects in open gate was not looked at then, but for the FX2. Run in each body's own program and held against Sony's own functions for
a read-out (unpack, convert to its pixels, cut to its window), it is right on six bodies and wrong on three:
- *A7R V:* the open-gate modes join 2 x 2 pixels of the sensor, and the list of the whole sensor names the single ones. In one list with 491 pixels in the
  picture 478 were missed and 322 others corrected.
- *A6700 and ZV-E10 II:* the picture begins at column 134. The hardware's origin holds a multiple of 4, so every place is 2 columns too far to the
  right. The FX30 has the same window, and Maximapple's step for it has a second routine for that; the steps contributed for these two bodies had
  none. (With four older lenses the A6700's 50p window begins at 304 and is right.)
- *FX30:* right in the modes its kit knew. At 50p with those four lenses it did not know the mode: nearly every correction missed. Three words of Maximapple's routine are changed for it
  (`src/hotpixel/README.md` has them), as in Maximapple's step for the A6700. 1,012 loads of all else give the same as before, 264 of open gate are right.

`ddxcopy` takes the place of the one call with which Sony's loader has a list copied into the hardware's memory. It first looks whether the list comes
from `ddxbase` (the list's record then lies at one place on the stack); if not, Sony's copying routine does its work. If so, it writes the entries as
Sony's functions would have made them for this picture: moved by the 2 columns, and on the A7R V taken to the joined pixel first (column 2 x (X / 4) +
X mod 2, the row the same way). The A7CR, which had no hot pixel step, now has both; its `ddxbase` is made from the A7R V's source.

| Body | `ddxcopy` | Open gate against Sony's functions | All else as in the untouched program | Failed |
|---|---|---|---|---|
| A7R V | 516 bytes | 1,024 | 204 | 0 |
| A7CR | 496 bytes | 768 | 180 | 0 |
| A6700 | 372 bytes | 2,048 | 356 | 0 |
| ZV-E10 II | 372 bytes | 924 (the same rule in Python: this program has an older form of those functions) | 332 | 0 |

With each instruction of both routines left out once, 775 of 831 copies fail these checks; the other 56 do the same work (an early way out, copies of
a value that is there already). The states with `ddxbase` alone (`ogmenu_r5_v2`, `ogmenu_a67_v3`, `ogmenu_e10_v2`) were on the work branch only: no
build was made from it, and 0.3.1 has no hot pixel step.

**Whose steps.** The sensor and encoder steps for 29.97p and for 4992 x 3328 are Max-Sum's on the A7 IV and mlafx's on the A7S III; the other bodies'
follow them at their own places. For the FX2, Maximapple and yanispap had arrived at the same bytes. For the ZV-E1, Maximapple had too, for the encoder; the sensor's timing there gives a picture the same length in other numbers. 4224 x 2816 is the kits' corrected state, on the
ZV-E1 with the output planes of Maximapple's `dmm7slot_zv_v5`. The A7S III's PAL steps join the cells that ran there with the 50 Hz timing row and
stored record that ran on a PAL FX3. `og4992cp_v2` stands in for Max-Sum's first step, which sets the byte of section 36 that the camera saves.

**What had to change in the block (`menu.c`, `ogmenu.py`).**
- *Room.* With every feature on the card, the FX2's and the A7C II's cards had filled the loader's code slot (61,440 bytes). The big tables (the
  states' bytes, their guards, the item's own records) now lie in data pages behind the block's own, where the loader has room for a megabyte; those
  two cards now take 40,960 bytes of the code slot. The card writes them before anything of Sony's points at the block. Nothing writes them
  afterwards, but they are plain memory of the camera's app, so every piece of work on the camera begins with their sum: with one wrong byte the block
  reads and writes nothing (error 14, and the item is not listed). The model has those pages read-only in every case.
- *Two sensor modes in one state.* 23.98p and 29.97p run in different modes, each with a stored record. A step may bring the record of any mode the
  family names (`mode`, `more`).
- *A byte two steps write.* The 24p and the 29.97p step both turn one pair of picture records to the same values. Within one state a later step may now write
  what an earlier one wrote (it goes on top of the earlier value, or says the same). Two different values still end the build.
- *A third row on the FX3, FX3A and FX30.* The hidden leaf the item takes over there has two rows. The third (on the FX30 the fourth too) is an option of another hidden leaf:
  Sony's read-only table from option to leaf gets the item's number for it, through the same way as the leaf's page, and gets its own back when the
  item is not listed. Sony's menu code, run with it, does not show that other leaf before or after.
- *A state with a 16:9 picture* (`shape` in the body file: Full HD at 100p). It has no output size step, so on level 16 it is what Off is, and it asks for
  neither the rear screen's 3:2 view nor the raw write buffer's words. Coming from a 3:2 size it turns the screen back. A body without such a state gets the
  same block as before, byte for byte.
- *A state that changes the encoder's settings alone* (the ZV-E1's 4K 16:9 300M). On levels 5 and 16 it is what Off is. So after the power switch it is still whole,
  where the others are half gone; with the dial on movie it goes Off like them, because the main processor's side is put back there without looking at the
  coprocessor. For this row the model learned to see the writes to av-cam.bin's settings too, so *nothing is written* now means that file as well, on every body.
- *A state that changes the sensor's mode alone* (HD from 6K). On level 19 it is what Off is. After the power switch nothing of it is left, so with settings it is not made for there is nothing
  to take out, and with the right ones it is put in place again on stills or on the next way into movie. The model's cases for the time after the power switch had taken for granted
  that a size leaves its half on the main processor's side; such a state has cases of its own now.
- *The rear screen's guards.* Before each write of the screen's words the block looks at the bytes beside them. On the FX30 one of the HDMI step's words lies in such a window, so the
  builder cuts the bytes that a size writes out of the windows. Nothing else changes in the camera files of the other twelve bodies. A size that writes a screen word, or guards one, ends the build.
- *A recording is noticed in every File Format.* Sony has one Rec Frame Rate item per format and greys only the one in use while the camera records. The
  item read three of them (XAVC HS 8K, XAVC HS 4K, XAVC S 4K; section 36), so with XAVC S-I 4K in a row a recording in that format would have gone unnoticed:
  a choice made during it would have been noted for the next way into movie instead of refused (nothing is ever switched on in movie). Found in our own
  check, before any version with it was published. All twelve bodies' lists now hold the six or seven formats the camera has. The builder reads on the camera's file which format each item stands for (it compares the File Format with one number)
  and which setting's greying it reads, by Sony's name for that setting. It also finds every such item in Sony's menu by itself; a list that lacks one ends the build. The
  block's cases now run Sony's own two functions of each item, not a stand-in.
  The Noise Reduction menu (sections 37 and 39) and the De-Squeeze menu (section 42) go by the same list and refuse a choice while the camera records. When it changes, both have
  to be built again; a test of each says so.
- *A state is named whole.* On the ZV-E10 II 4K and 5.7K share one sensor step, so one level alone cannot say which of the two is in place. The block now
  names a state by all its levels first.

**What a clip says about itself (`clipinfo`).** In open gate the camera wrote `3840 x 2160`, `16:9` into Sony's information file and the codec level of a 2160-line picture into the MP4's header.
jeromykovatana was the first to publish the places (zve1-open-gate-test, pull request 10). lynchseattle (a7rv-open-gate-test, pull request 9) and Maximapple
(`xml3x2`, nine kits) had each built a repair there, and both ran on cameras. The form
here is made from both, for the twelve bodies with Movie Settings, and every size carries it:

- *Three calls in `libmpr.so` lead to a short routine first.* One runs once, when a recording's information file is set up: if the clip is 3840 wide
  and its row in the camera's encoder table has more than 2160 lines, the row's width and lines go in and the aspect ratio out. The other two run
  where the MP4 writer takes the H.264 and HEVC parameter sets: the level in the header becomes the one in the parameter set.
- *The size is read from the live table, the level from the stream.* So one pair of steps serves every size and rate, and a clip of Sony's own
  sizes stays as it was, byte for byte. A fixed level, as in the earlier forms, is right for 3840 x 2560 only: the larger sizes' streams say 6.0 or 6.1.
- *No aspect ratio.* Sony's reader knows five texts. With `3:2` every question about the clip ends in an error, and the function behind the clip list
  and Recover Image DB gives no record for it; without the text all is read as with `16:9`. The same on all twelve bodies.
- *Where the routines lie:* in the zeros between the end of the library's code and the end of its last page (92 bytes on the A7S III, 172 on the
  ZV-E10 II, 260 and more on the others; 224 are used). The zeros are guards. The A7S III has room for two routines only; its HEVC level comes from
  three changed words of Sony's own level function, which then has the right answer for 2560 and 2816 lines.
- *The way in* is one aligned `bl` that becomes another `bl`: a change ARM allows while another core runs the place. The routines use no stack, take no
  lock and call nothing but Sony's own function at the end. They go in before the calls and come out after them (`hooks`, as in section 36).

*Checked* on each body's own `libmpr.so` in an emulator: the writer of the XML, the MP4 writer with whole files, Sony's level function and Sony's own readers, with
the pair alone (98,466 checks) and with the bytes of the finished item for all 66 sizes, NTSC and PAL (117,795 checks, 3,851 MP4 files); none failed. Of 600
routines with one instruction left out or changed 598 were noticed, the other two do the same; so were all 13 calls that were missing or wrong. The source, the finder of the places and the emulator are in `catalogue/features/open-gate-menu/src/clipinfo/`.

**5.7K clips in the camera** play on the FX30, A6700 and ZV-E10 II with the steps of section 36, whose table names them now.

**Checked.** The cases of section 37 for every size, rate, format and state of the new files, from each state to each other, with a failed write at each place, a wrong
byte in the tables' pages, and the borrowed third row on the FX3, FX3A and FX30; and Sony's own menu code of each body with the item in it.

| Body | Design | Block cases | Sony's menu code |
|---|---|---|---|
| A7 IV | `ogmenu_v10` | 712 NTSC, 710 PAL | 128 each |
| A7C II | `ogmenu_c2_v5` | 734 NTSC, 733 PAL | 133 each |
| FX2 | `ogmenu_fx2_v5` | 730 NTSC, 727 PAL | 133 each |
| A7R V | `ogmenu_r5_v4` | 386 NTSC, 385 PAL | 128 each |
| A7CR | `ogmenu_cr_v4` | 370 NTSC, 365 PAL | 133 each |
| A7S III | `ogmenu_s3_v4` | 572 NTSC, 567 PAL | 128 each |
| ZV-E1 | `ogmenu_zv_v4` | 783 NTSC, 775 PAL | 133 each |
| FX3 | `ogmenu_fx3_v4` | 547 NTSC, 538 PAL | 123 each |
| FX3A | `ogmenu_fx3a_v4` | 547 NTSC, 538 PAL | 123 each |
| FX30 | `ogmenu_fx30_v5` | 601 NTSC, 602 PAL | 127 each |
| A6700 | `ogmenu_a67_v5` | 669 NTSC, 670 PAL | 133 each |
| ZV-E10 II | `ogmenu_e10_v4` | 686 NTSC, 684 PAL | 133 each |
| FX6 | `ogmenu_fx6_v4` | 258 (23.98) | 36 |

14,889 cases of the block, none failed.

**Not known.** Nothing of this ran from a card. Full HD at 100p in 10-bit ran over USB on one A7 IV; on an A7C II and an FX2 it has not, and nobody has
played such a clip in the camera. The ZV-E1's 300 Mb/s in 4K ran over USB for 6 seconds at the most, in one format. 29.97p ran over USB on an A7 IV, an A7S III and an FX2, on the FX2 for 50 seconds, and with gudelgado1's own tool on an FX30, there in XAVC S-I too; on
an FX3A with ImweBa's loader (sizzune); at 4224 x 2816 on an FX3 (SamuelAleks), an FX3A (Sanm7r) and two ZV-E1s (ff-mish, LK-Filmmaker; zve1-open-gate-test issue 66), and on
LK-Filmmaker's at 3840 x 2560 in XAVC S-I 4K. The ZV-E1s had Maximapple's steps: in LK-Filmmaker's runs the encoder's bytes, 1,606, are the ones here, and the sensor's timing gives a picture the same
1,201,200 clocks as 313 x 3,836, not as the 313 x 3,828 of the A7S III and the FX3, which this item has. At that rate no A6700 has run, no FX3 at 3840 x 2560, and not the ZV-E1's row 4K 3:2 300M. XAVC S-I at 4.2K ran over USB on two ZV-E1s, with Jungly78's bytes, not with these; one of the two restarted once in an XAVC HS recording after a change from
XAVC S-I in movie (i30mb1). `zafrec` ran on one A6700, with the words for the kit's usual window, and on no other body. 59.94p ran on one A7R V, over USB, in one format; 50p there on none. 50p ran over USB on two A6700s, in
short clips, and on an FX30 for up to 11 minutes 46 seconds (t2r05); in XAVC HS 4K 4:2:2 not at all. Full HD from 6K ran on one FX30 at 59.94p, in two clips of 6 seconds. HDMI at 3:2 ran on two FX30s. XAVC HS 4K at 24p in the
FX30's 4K 3:2 ran with other settings than the item's: whether the change of format in movie still restarts an FX30 is open. The A6700's exact window ran at 25p only, its full 5.7K read-out in one clip. Its 5.7K without B pictures, the A7CR's sensor window and the hot pixel steps on the four bodies above ran on no camera (a tester
can see the last one with the lens cap on, at ISO 12800). Whether the A7C II's sensor keeps up with 0.3 ms to spare is not shown there: it is the
sensor and the row of the A7 IV and the FX2, whose do. The 4.2K, 5K and 6.9K clips do not play in the camera. Heat, long clips and card speed were not
looked at.

## 39. Roll Lock, in the Noise Reduction menu (2026-12-25; emulated only)

**What it is for.** An anamorphic lens squeezes the picture sideways. When the stabiliser turns the sensor behind such a lens, straight lines come
out slanted once the picture is stretched again. Maximapple found five instructions of the stabiliser's program that keep the sensor from turning
and leave its other movements alone, and built them as a step of the USB kits ("4-Axis Anamorphic IBIS Roll Lock"). It ran on one ZV-E1: the camera
went on as usual, but whether the roll was held could not be told on its screen.

**What the item does (`nrsw_*_v3`).** A sixth item after the five of the noise reduction, `Roll Lock`, On or Off. Off is Sony's own way, and how it
starts. The five places are one part, all or none; the four parts of the noise reduction never touch it, and it never touches them.

| Order | Sony's instruction | Changed to | What happens |
|---|---|---|---|
| 1 | `beq`, after the roll filter's first check | `nop` | the filter always takes Sony's own path for an axis that is held |
| 2, 3 | `ldrh`, twice | `movs #0` | the function that hands out the filter's first two values gives 0 and 0 |
| 4, 5 | `ldrsh.w`, in two functions | `mov.w r0, #0` | the two functions that hand out the roll angle give 0 |

- **The stabiliser runs while they are written.** So the order is the kits' both ways, the filter first, and every moment between two writes was looked
  at. In every mixture of the five a reader gets the filter's value, its last one, or 0. The coprocessor may go on using an old copy of an instruction
  for a while; that is one of these mixtures too.
- **The way back.** The filter has worked out a new pair before anyone is handed one, and starts softly, as after Sony's own hold.
- **A write that fails** puts back the ones before it, the last one first.
- **What the builder checks:** the code around the five places on each body (the filter's start with its path for a held axis, and the three functions,
  all but the addresses in them), beside the bytes themselves.
- **Lost, like the noise reduction,** when the coprocessor starts again: the block writes it after the next mode step. A battery pull ends it.

**Where it is not.** The FX2 and the ZV-E10 II have newer stabiliser code, and the change would need three places there. The FX6 holds the same code as
the others, but as far as we know its sensor does not move, so an item would only promise something. The FX3, FX3A and FX30 give the item a hidden leaf
of Sony's (582); on the other bodies it takes the next free number.

**What ran.** The block's cases with the roll lock beside every state of the noise reduction, from every half-written state, and with a write that fails
at each of the five places; the camera's own roll code out of `cpapp-b.bin` with the five places in all 32 mixtures and after each single write; Sony's
menu code with the longer page. Not shown: whether the sensor really stops turning, and what it does to photos.

| Body | Design | Block cases |
|---|---|---|
| A7 IV | `nrsw_v3` | 10,749 |
| A7C II | `nrsw_c2_v3` | 6,832 |
| A7CR | `nrsw_cr_v3` | 6,640 |
| A7R V | `nrsw_r5_v3` | 6,832 |
| A7S III | `nrsw_s3_v3` | 8,728 |
| ZV-E1 | `nrsw_zv_v3` | 8,891 |
| A6700 | `nrsw_a67_v3` | 6,699 |
| FX3 | `nrsw_fx3_v3` | 8,871 |
| FX3A | `nrsw_fx3a_v3` | 8,871 |
| FX30 | `nrsw_fx30_v3` | 6,783 |
| FX2, without the item | `nrsw_fx2_v3` | 4,506 |
| ZV-E10 II, without the item | `nrsw_e10_v3` | 3,389 |
| FX6, without the item | `nrsw_fx6_v3` | 1,322 |

89,113 cases, none failed.

## 40. The battery percentage on every screen of the FX3, FX3A and FX30 (2026-12-25, issue 29; emulated only)

**Why.** The feature's changed words show the number where Sony's battery display has a place for it. On these three bodies playback, the
clip index, the menus and other screens have none: 193 screens show the battery as a plain picture. Stormbreaker-248 found that Sony's battery
display can stand in that picture's place, and ran it on an FX3 over USB. Their code is written over some of Sony's error routines and
reached by changed branches.

**How it is reached here.** A block of 912 bytes in the code slot, the same on all three bodies; no data slot. A branch cannot lead to it,
because its address is not known when the card is made. Both ways in are pointers in `appFw.so`'s data (`ptr` records): the entry for a plain
picture in the table of functions that make a screen's parts, and "bring yourself up to date" in the battery display's own table. They are
written last, the second one first, so a display made in a picture's place always finds the changed function. A third word shows the
number on the 11 screens that have it as text.

**What it leaves alone.** A Sony battery, a battery that reports nothing, 0 %, and power over USB: there every display is Sony's. The four
places that ask whether the owner has confirmed a battery that is not Sony's are found in the camera's file, written down, and refused as a
target.

**Checked.** Each body's own display code was run, as in the file and with the records applied: 9,192 cases on the 193 screens, 4,320 on the
battery displays, 2,418 changes of battery, 1,232 on the text screens, 224 on the list of settings and 48 of the caution; none
failed, and 20 wrong changes were each noticed. The pictures themselves are not drawn, so a small overlap with a neighbour would show on a camera only.

## 41. Bright Monitoring with the Focus Magnifier: the contributed change had no effect (2026-12-25; emulated only)

**The fault.** The change set one of Sony's feature flags (`exclusive_focus_mag_during_bright_monitoring`) from 1 to 0. The part of the program
that decides which settings exclude each other (`exclusion::exclusion_manager`) reads that flag once, when the camera application starts,
and works with its own copy. A card comes later than that, and so does a computer.

**The repair (recipe version 3, `brightmag_*_v2`).** One rule in that part's table asks for the magnifier's state and acts on Bright Monitoring.
For its two values "open, in stills" the table names a block of two actions: On is barred, and the key is locked. The feature changes
those two entries, which are looked up each time the magnifier opens or closes. On ten bodies the entry becomes empty, because another rule locks
the key as well. On the A6700 and the ZV-E10 II none does, so there the entry leads to a block of Sony's that only locks the key.

**Checked.** Sony's rule engine was run on each body's own file, with the magnifier opened and closed in stills and in movie, and Bright
Monitoring on and off, before and after the change. Two things differ on the twelve bodies: Bright Monitoring stays on, and Live View Display's setting stays
barred, as it is whenever Bright Monitoring is on. The FX3, FX3A and FX30 need no change: their rules never bar it. The FX6's rules have
no such setting. The numbers of the action kinds are not the same everywhere (0, 5 and 6 on the ZV-E1 and ZV-E10 II; 0, 6 and 7 on the others), so the
recipe reads them from the engine's own comparison. How the screen looks with both on has not been seen on a camera.

## 42. De-Squeeze Display on the A7S III, A7CR and A6700 (2026-12-25; emulated only)

**Why.** Six bodies had the menu. On the A7S III and the A7CR Sony's own De-Squeeze Display is in the firmware but hidden; the A6700 has none, and a hidden
Viewfinder Magnifier item stands in, as on the ZV-E10 II. Maximapple had ported the kits' menu to the A7S III and A6700 (branches `feat/dsqmenu-s3` and
`feat/dsqmenu-a6700`), not run on a camera. Both were read, and what they had found is the same here.

**One source for the three.** `catalogue/features/desqueeze-menu/src/dsq.c`, built by `dsqmenu.py` from a body file each; the menu's common places come
from the Open Gate menu's body file. Nine rows, Off and eight shapes. The block takes 8 KiB of the code slot and 4 KiB of the data slot.

**What a choice writes.** Two small functions of the coprocessor's program work out the preview: how a picture is fitted into a screen, and its height and
width as a fraction. A choice changes the constants in them and the table entries for the focus frames. The functions are the same, byte for
byte, as on the A7C II, where changing them works on a camera. The recording is not touched.

**What it looks at first.** All lines are read and judged before the first write: every place holds the camera's own bytes, the Open Gate item's
(its rear screen step uses some of the same words) or one of the nine choices, and the rest of the line is as in the file. If anything else is there,
nothing is written. A write that fails is undone. Off gives the camera's own preview back, or the Open Gate item's while a size is on.

**How it knows that a size is on.** The word with the output size. The first form knew 3840 x 2560 only and took every other size of section 38 for a
fault or for Sony's own. Now the builder reads the sizes out of the Open Gate item's own camera file; a word that is none of them and not Sony's own stops
the choice. When the item gets another size, this block has to be built again, and a test says so. A row in Sony's own shape (Full HD from 6K on the A6700)
leaves that word as Sony has it, so it counts as Off here; the builder checks that it does.

**What the camera could save.** The choice is not a setting. The camera does save the number of the menu item under the cursor, so this item is saved under the
number of the one above it; My Menu and the custom keys do not offer it. After a switch-on the preview is Sony's own and the item reads Off.

**The A7 IV keeps its first item (`dsqmenu_v5`).** The kit's newer one works for photos too, by changing places that the feature *Rear screen 3:2*
checks after every switch-on. A choice made in the first seconds would keep that feature, and what comes after it on the card, from coming back.

**Checked.** In a model of each camera made from its own files (`emu_dsq_block.py`): every choice from every state, for photos and movies, without an Open Gate size and with
each one; every place mixed or strange; an output size nobody knows; a transfer refused, lost or wrong at every step, and the undo. After a choice the
coprocessor's own two functions are run on the memory the block left, for every screen, and must give the shape that was asked for. Of 15 blocks broken on
purpose, the cases found every one on each body. Then Sony's own menu code with the item in it, alone and beside the body's other features, and the
Open Gate item's real block beside this one, from size to size.

| Body | Cases of the block | Checks in Sony's menu code | Checks with the Open Gate item's block | Failed |
|---|---|---|---|---|
| A7CR | 4,574 | 433 | 66 | 0 |
| A7S III | 6,337 | 433 | 194 | 0 |
| A6700 | 4,751 | 419 | 402 | 0 |

**The six earlier designs at a second look.** Their guards cover a few words that the item itself fills in when the menu is first opened. The loader looks at such a
module once after a battery change, and after a switch-on not again. Only a try in RAM on top of an installed loader that has applied the same item
already looks a second time. It then says "a guard does not hold" and writes nothing; what is on stays on, and after ten seconds without the battery the next
try is as it should be. The three new blocks have no such guard. The six are left as they are: each one's camera reports count for its bytes.

**Not known.** No camera has run it. On the A7S III it is not known whether the rear screen follows for photos.

## 43. The shutter as an angle (2026-12-26; emulated only)

**Why.** The FX2, FX3, FX3A, FX30 and FX6 have a shutter angle in Sony's own menu, the other bodies have speeds only. Maximapple built one for the
ZV-E1's USB kit (`shutterangle3`, pull request 39), after `shutter_angle_zv_202` in OpenGate Studio by jeromykovatana. It ran on two ZV-E1s. The
port to the A7S III (pull request 24 there) was emulated only.

**Which cameras.** A7 IV, A7C II, A7CR, A7R V, A7S III, A6700, ZV-E1 and ZV-E10 II.

**How it came here.** The contributed routine was read in full and written out again as source with comments (`src/shutter.S`). Built as contributed it gives
the same bytes on the ZV-E1 and the A7S III, so every difference is one of ours, and each is marked in the source. Five more cameras have the same code of
Sony's; its places were found in each program and are checked in the same way.

**The A6700's older program.** It has no XAVC S-I DCI 4K, so no 24.00p and no second S&Q rate, and the rate S&Q clips are recorded at does not matter. The two
words of a setting lie 4 bytes apart, not 8. Sony's list of speeds is packed into 32-bit words, a phone or computer asks for one speed at one place and not
at two, no function gives a part of a text, and the touch belt's function keeps no registers. The routine has a form for it. Maximapple's first port to
this camera did not work on antodellarte's (a6700-open-gate-test, pull request 27): C1 did nothing, because the key was looked at after Sony's code had
turned it into its function, and the text had a pattern with two parts. Maximapple found the same causes; here the key is taken before that, and the pattern
has one part. Sony's own list of speeds, run in the A6700's program, is the ZV-E10 II's, entry for entry.

**Where it lies.** The card's records can make a branch only to a place that is known when the card is made, and a place in the loader's code slot is not. So
the routine goes where the contributed one does, into the relocation table of `appFw.so`, which the program has finished with once it has started. It takes
2,696 to 2,860 bytes, and nothing of the loader's slots. Eighteen instructions of Sony's become branches to it, nineteen on the A7 IV, A7R V and A7S III,
fifteen on the A6700, and they are written last. Its 32 bytes of state are in the zero rest of the last page of the program's data.

**What was wrong in the contributed form.** Both forms were run beside Sony's own program:

| What happens | The contributed form | This form |
|---|---|---|
| The camera has just started | shows 180°, whatever the shutter is | shows the speed until C1 is pressed |
| Six quick clicks from 180° at 25p, the camera answers after 150 ms | ends at 1/250 and shows 86.4°, which is 1/100 | ends at 1/100 |
| 1/500 is set from a phone | goes on showing 180° | shows 1/500 |
| 60p is chosen in another mode, then back in M | shows 180° at 1/50; 1/125 would be right | shows 1/50 |
| 180° in S&Q at 100 frames a second | sets 1/500 | sets 1/200 |
| 180° in a movie at 50p, A7S III, S&Q clips recorded at 23.98p | sets 1/50 | sets 1/100 |
| Variable Shutter is On | the wheel no longer reaches Sony's fine steps, and an angle is shown | both are Sony's |
| C1 in playback | taken | Sony's |

The second one comes from how the camera works: Sony's function sends the coprocessor a number of steps, and the new speed comes back a moment later. A
step that counts from the speed on the screen counts from an old one. This form remembers where its last step leads and counts from there for one second.

**Where the frame rate comes from.** The two S&Q lines come from places that belong to other settings: the contributed form reads the S&Q rate from one that
has nothing to do with it, and on the A7S III the movie's from the rate S&Q clips are recorded at. Our own first form took them over, and its emulation
passed: it put the rates where the routine looks for them. A place is a number and does not say what it holds. But Sony's program has tables with the name of
every setting and of each of its values. So the builder now holds each place, and each number of a value, to its name there (`src/steps.py` of the Open Gate
item reads them).

**Every way to another rate.** After a new rate the speed has to be picked again, so Sony's functions for a new setting lead to the routine. Our first form
hooked one for each setting. That was wrong in three ways. On five cameras the one for the movie's frame rate is left over in the program: nothing calls it.
The S&Q rate has two, one for the menu and one for the S&Q screen, and only the second was hooked. And the rate S&Q clips are recorded at was not followed,
although it decides whether XAVC S-I DCI 4K uses an S&Q rate of its own. The box would have shown the speed until the next click. The builder now searches the
program itself: which functions write one of these settings, and which functions above them have the form Sony gives to a change a person makes (a lock, one
call that does the work, the lock given back). There are four on the A6700, seven on the A7C II, A7CR, ZV-E1 and ZV-E10 II, and eight on the others. It builds
nothing if one is not hooked, or if one that is hooked cannot be reached, and the setting's entry in Sony's menu table must lead to the one listed first.

Not followed are settings that are recalled or reset, and functions that change a rate along with some other setting. The box then shows the speed until the
next click.

**Who asks for one speed.** Sony's step function is called at 17 places, 16 on the A6700. The menu, and a phone or computer, want one speed, so their calls
stay Sony's; the others are the wheel, the dials and the touch belt. The emulation takes the first kind from the same file as the routine and cannot notice a
wrong one. So the builder finds them itself: the number of steps is what the menu's list gave back, or is worked out from the camera's list of speeds.

**What it never does.** It stores no setting. It asks Sony's own function for steps, as the wheel does. A phone or computer always gets the true speed.

**One thing differs while it is off.** The movie screen's text widget is told to hide whenever Sony's own layer draws the speed. In stock it is left alone
then, and is empty. The contributed form does the same and nothing of it showed on the ZV-E1.

**Checked.** `src/emu_shutter.py` runs Sony's own functions with the records on them, the untouched program beside it, and a coprocessor that answers late:
216,717 checks each on the A7C II, A7CR, ZV-E1 and ZV-E10 II, 219,871 each on the A7 IV, A7R V and A7S III, 201,648 on the A6700, none failed. 53 wrong forms
were all noticed, by the builder or the emulation. Each instruction of the routine was then left out once: 4,472 of 4,941 were noticed. The rest do nothing
that could show (a frame pointer nobody reads, a second look at the same word); the feature's page has the numbers for each camera.

**Not known.** How long a real camera takes to answer a step: the routine counts on less than a second. How it looks at 59.94p and faster, in S&Q, with the
camera on its side and with half-stop steps. Whether the camera moves the shutter by itself when 100p or 120p is chosen; the box would then show the speed
until the next click. On six of the eight cameras no form of it has run, and on the A6700 only the first port that did not work. The Big 6 screen draws its
shutter field from the numbers and keeps showing the speed.

## 44. Into open gate through playback, on the FX3, FX3A and ZV-E10 II (2026-12-26, issue 22; emulated only)

**Why.** The item put a size in place on stills and let Sony enter movie with it. On a tester's FX3 that restarted the camera every time (32.6). The USB kits' reports, read again by
the way each camera went into movie:

| Camera | The way | What happened |
|---|---|---|
| FX3, SamuelAleks (fx3-open-gate-test issue 15) | cold start, steps on stills, movie | a restart, three of three with 4.2K; once with 4K |
| the same | movie for a few seconds first, back to stills, steps, movie | four states recorded |
| FX3, Titu63 (the same issue, and issue 30) | steps on stills, movie; also with a few seconds of movie first | 16:9 with the state gone, or a green picture and a restart |
| the same | camera in movie, steps, the camera opens playback by itself, half-press | "it worked every time", NTSC and PAL; four clips decoded without an error |
| FX3, ProjectFaceroll (pull request 3 there) | stills to movie with the state in place | two restarts in four |
| the same | camera left in movie while the steps went in | a clip of 456 pictures, one attempt |
| FX3, Stormbreaker-248 (issue 22) | this item, on stills | a restart each time |
| ZV-E10 II, Liancycling, giovaaaaar (zve10ii-open-gate-test issues 6, 14) | steps in movie, dial left there | they record |
| the same two | then stills and back to movie | a crash on both |
| ZV-E10 II, eight others | steps on stills, then movie; two of them in movie as well | a restart |
| ZV-E10 II, VariadAgency (a6700-open-gate-test issue 13; an own port, its sensor step the same byte for byte) | steps on stills, then movie | it records, in XAVC HS 4K at 24p |
| FX3A, sizzune (issue 5 of ImweBa/fx3a-open-gate; ImweBa's own loader with the same values) | in place on stills, then movie | a purple live view until a half-press, then it records, 24p and 30p. A restart when it went in on stills before the picture had settled after USB |

The stop is the same on both bodies (`CAM_VD_SEQUENCE`, sections 37 and 38). None of this says why it comes. It says which way in held.

**The rule** (`way_in = "playback"` in the body file; `menu.c` FROM_PLAYBACK). Nothing of a size is ever in place in a still mode, and nothing goes in on the way from stills into movie.

| Moment | What the block does |
|---|---|
| A choice, on stills or in movie | refused if it does not fit; else remembered, and shown. Nothing is written |
| Movie to playback, or to the thumbnails | after Sony's step: the remembered size, if it fits |
| Playback to movie, the playback entered from movie | before Sony's step: the same once more. Normally nothing is left to write |
| Playback to movie, the playback entered from stills, or with the camera's sleep in between | Off |
| Stills to movie | Off |
| Movie or playback to stills | after Sony's step: Off. The size stays remembered |
| Movie entered again from movie; a switch-on with the dial on movie; Sony's steps within movie | as in section 37 |
| The item opened on stills | what is there goes Off |

After stills the item reads Off, which is what would be recorded, until the next way through playback. A state that another tool put in place, with nothing chosen in the item, is not touched.
The rear screen's words follow a size that goes in or out as they follow a choice on the other bodies, also when every byte of the size was there already.

**Sony's side.** One mode step (`sequence_mode_transition`) serves movie to playback and back on the three bodies, read in each one's `appFw.so`. The block writes after that step has run,
so the picture of the sensor has stopped, as it has when a USB kit writes.

**The player's instructions.** Section 37 kept a size from going in on the way from playback because the 5.7K state changes three instructions of the player (`play57end`). The FX3's and FX3A's sizes
change none. On the ZV-E10 II the three are changed one after the other while the playback screen opens, and a clip might be played in between. So the three were run in the
camera's own program in all eight mixtures of old and new, 1,680 calls: in each the routine reads only its own object, its stack and the clip's height, writes only its count of late pictures, and goes on by
one of its own two ways. So a mixture can change no more than how many late pictures it lets pass. The builder asks for it: a body with this rule whose
sizes change the player by a step that its file does not name (`[player]`) ends the build.

**What it costs the ZV-E10 II.** Its 5.7K clips play in the camera only while the size is in place and the dial on stills (section 36). No size is in place on stills now, and with the dial on movie the
recording side may hold the picture buffers that the player needs. So the words say to play them on a computer. The two playback steps stay in the size: without them such a clip froze a tester's camera.

**SteadyShot.** SonyHax writes that on their FX3 SteadyShot Off ended the same restart (fx3-open-gate-research, commit 22b8c7e). The FX3's program reads that setting mostly in the part for lens
distortion; that this is what costs the pictures their time is not shown. The FX6's lost pictures (section 38) and the ZV-E10 II that held for 20 seconds with a lens without contacts, and 3 with
one that has them, would fit. The block does not look at SteadyShot. The words say Off on the FX3 and FX3A.

**Checked.**
- The other ten bodies' blocks come out byte for byte as before.
- The block's cases (section 38's table) run on a build of the three bodies with the usual way in, and new ones on the block that goes on the card: every choice with every state in place, on stills and in movie; every
  step between Sony's modes from every situation; settings that stop fitting on the way; sleep and wake; a failed write at each place of the way in and of the way out; the raw write buffer still in use; both threads at once; walks of random
  steps against a model of the rule.
- Wrong forms of the new code: 26, on the FX3's NTSC tables. Each is noticed, and the code as it is passes.
- Sony's own menu code of the three bodies with the new blocks: 123 checks each on the FX3 and the FX3A for NTSC and for PAL, 133 each on the ZV-E10 II, none failed. The Noise Reduction menu beside them: 229,
  229 and 199.
- The whole loader emulation of the three bodies with these cards: 120 checks each, none failed.
- Two tests of the catalogue hold the way in together: the body file, the page's words and the short text in the app name the same way (`catalogue/tests/test_open_gate_menu.py`).

**Not known.** Whether it ends the FX3's restarts: one FX3 has recorded this way since (section 47). Whether the ZV-E10 II gives its raw write buffer back when movie is left for playback; if not, the item stays Off there, and a case has
that. Whether an FX3A needs this way: the one report of the old one, sizzune's, has a purple picture and no restart on the way itself.

## 45. The level on the histogram screen (2026-12-26; emulated only)

`histogram-level-overlay`, on twelve bodies. By Maximapple, contributed as a commit on the pushed state of this work; the idea is a switch in Erlla's custom firmware for the A7 IV.

**What it changes.** The shooting display is a list of parts, one list for the viewfinder and one for the rear screen, and beside each list lies a table with a byte for every part and every screen of the DISP
button. The level's row has a 1 for its own screen only. The feature sets the byte for the histogram's screen, once in each table: two bytes of constants in `appFw.so`'s first segment, so a module of class `data`
may write them. No code of Sony's changes, and nothing is saved.

**What was added to the contribution.** It found the rows by their bytes and their neighbours' bytes. Many rows look alike, so the recipe now proves them (`views`): the names of the parts stand in the file in the
order of the rows; exactly one pointer of the file leads to where the table must then begin; the table holds nothing but 0 and 1 up to the next address a pointer names; and the histogram's row is on the fourth
screen alone. All 24 rows that Maximapple gave hold.

**Checked.** `src/emu_level.py` runs Sony's own functions that read the two tables, from each body's file, with the stock bytes and with the change, on every way through them: 2,568 cases, none failed. The level is
shown where stock shows it or the histogram, nowhere else, and all 278 to 585 parts of each list are as before. 48 wrong forms on three bodies are each noticed.

**Left out.** The FX3, FX3A and FX30 name the same parts, but no pointer in their program leads to a table of that shape, so this change has nothing to act on there. The FX6 does not name these parts.

**Not known.** Whether the level follows the camera on that screen. On the A7 IV four things together decide whether a part shows: this table, one by exposure mode, one by the part's own state, and one for photo or
movie; the other three do not ask for the DISP screen. Where the level gets its angle from, and whether that runs while its own screen is not chosen, was not found. In Erlla's firmware it stands beside the
histogram in a picture; nobody wrote whether it moves. The texts ask testers for exactly that.

## 46. HEVC at 25p on the A7C II's card (2026-12-26; emulated only)

`hevc25_c2_v1` had two guards in the av-cam image, from the kit's table, and this body's loader touches no memory of the coprocessor (28.1). So the A7C II was the one camera whose HEVC stood in the catalogue
while no card could carry it. `hevc25_c2_v2` is the same 363 records in `appFw.so` without those two guards. The two compared an entry of the encoder's list of picture sizes (3840 x 2160) and one of its row of
stream numbers with the stock ones; the change does not touch either, no other body's file but the A7 IV's has such guards, and the loader checks the firmware before it applies anything.

**Checked.** The code that turns the menu's choice into a parameter set was run from this body's file, at both places, for every file format, colour depth and frame rate: 675 cases, the same answers as the FX2's,
where HEVC was recorded, with and without the change. The one answer that changes is XAVC S 4K at 4:2:2 10-bit, from set 2 to set 7. The whole loader emulation ran again with this feature on the A7C II's card.

## 47. The Open Gate item did not see a change of mode (2026-12-27, issues 22 and 44; an FX3 and an FX30 have run the correction)

**What happened.** The test build of 26 December (commit `8dd09be`) was the first with the way in through playback (section 44). On Stormbreaker-248's FX3 (7.02, PAL) a chosen 4K 3:2 never went in:
the picture stayed 16:9 and the clip was 3840 x 2160. They read the item's own memory over USB: the choice was still waiting, and none of the moments of section 44 had been noticed.

**Why.** The item reads which mode a step of Sony's goes to out of the step itself, at the place the body file calls `mode_to`. The object of such a step is more than 0xf000 bytes long. Sony's run
function first adds 0xf000 to its address and then reads the field at 0x6d8 from there. The body files had the second part alone, on all 13 bodies. So the item read something else, and took every step
for one that does not concern it.

The block's emulation could not notice. It made the step's object itself and put the mode where the body file says. A test that takes a place from the same file as the code shows nothing about the place.

**What that build does not do.**
- FX3, FX3A, FX6 and ZV-E10 II: no size goes in at all. On the FX3, FX3A and ZV-E10 II it goes in only on the way into playback, on the FX6 only on the way back
  from it (replayed with the FX6's files).
- The other nine: a size chosen on stills goes in as before, and changes made in movie (File Format, rate, S&Q, Super 35, RAW Output) are noticed, because those steps need no mode. But nothing is
  checked on the way from stills into movie, so a size in place with 60p set can still restart the camera there, as up to 0.3.1 (section 37). And a size that went Off, or was chosen in movie, comes
  back only when the item is opened on stills.
- The same nine after the power switch: the coprocessor starts with its own memory, and the item should put the size back on the way into movie. In that build it does so only when somebody opens the item on
  stills. Without that the recorder opens with the size on the recording side and Sony's own picture on the sensor's side (replayed with the FX2's files). Section 32.8 has a camera that may have been in that
  state. So with that build: after every switch-on open the item on stills once, or have it Off.

**The correction.**
- Stormbreaker-248 found the missing part on their camera and in the FX3's program, and corrected that body file. In `src/steps.py` they made the check follow the register that holds the step, so that it
  covers the whole place (their commit `13b56bf`).
- The other twelve body files are corrected the same way.
- A second check comes from the other end. `mode_new` in the body file names Sony's function that makes such a step, and the builder shows that this function stores the mode it is given at that very place.
- The emulator no longer makes the object itself: that function of Sony's does, run from the body's file.
- Maximapple read the 13 places out of Sony's files on their own (issue 22), and turbojosh22 the FX30's (issue 44). They are the same.

| Body | `mode_to`, before | now | Sony's function that makes the step | Designs | The block's cases, NTSC / PAL |
|---|---|---|---|---|---|
| A6700 2.00 | 0x7d8 | 0xf7d8 | 0x32de658 | `ogmenu_a67_v6`, `ogmenu_pal_a67_v6` | 715 / 716 |
| A7 IV 6.02 | 0x76c | 0xf76c | 0x32f137c | `ogmenu_v11`, `ogmenu_pal_v11` | 759 / 757 |
| A7C II 2.01 | 0x724 | 0xf724 | 0x320d77c | `ogmenu_c2_v6`, `ogmenu_pal_c2_v6` | 781 / 780 |
| A7CR 2.01 | 0x724 | 0xf724 | 0x320dc44 | `ogmenu_cr_v5`, `ogmenu_pal_cr_v5` | 387 / 382 |
| A7R V 4.00 | 0x76c | 0xf76c | 0x3259390 | `ogmenu_r5_v5`, `ogmenu_pal_r5_v5` | 413 / 412 |
| A7S III 5.01 | 0x76c | 0xf76c | 0x3252360 | `ogmenu_s3_v5`, `ogmenu_pal_s3_v5` | 599 / 594 |
| FX2 1.01 | 0x76c | 0xf76c | 0x35a7940 | `ogmenu_fx2_v6`, `ogmenu_pal_fx2_v6` | 777 / 774 |
| FX3 7.02 | 0x6d8 | 0xf6d8 | 0x2c24518 | `ogmenu_fx3_v5`, `ogmenu_pal_fx3_v5` | 594 / 585 |
| FX3A 2.02 | 0x6d8 | 0xf6d8 | 0x2c24554 | `ogmenu_fx3a_v5`, `ogmenu_pal_fx3a_v5` | 594 / 585 |
| FX30 6.01 | 0x6d8 | 0xf6d8 | 0x2c241e4 | `ogmenu_fx30_v6`, `ogmenu_pal_fx30_v6` (47.1) | 671 / 672 |
| FX6 6.02 | 0x7cc | 0xf7cc | 0x1f6e954 | `ogmenu_fx6_v5` | 281 |
| ZV-E1 2.02 | 0x588 | 0xf588 | 0x31375f4 | `ogmenu_zv_v5`, `ogmenu_pal_zv_v5` | 830 / 822 |
| ZV-E10 II 1.02 | 0x580 | 0xf580 | 0x2e91820 | `ogmenu_e10_v5`, `ogmenu_pal_e10_v5` | 733 / 731 |

**Checked.**
- With this correction alone the new blocks differ from the old ones in that one place, and in nothing else. They were built so first and compared; then 47.1 and 47.2 came in.
- All cases of the table pass. They are those of sections 38 and 44, now with a step made by Sony's own code. With the old place put back, the same cases fail: 64 of 111 of one group on the A7 IV, 20 of 46 of
  another on the FX3.
- Wrong forms of the body file and of Sony's code around the two places, 26 or 27 on each body: the builder refuses every one.
- Sony's own menu code with the new blocks: 25 runs (NTSC and PAL on each body, the FX6 with its one size family), 3,267 checks, all passed.
- The Noise Reduction, De-Squeeze and Shutter Angle recipes read some of the same sources. Built again on every body, their files were the same after this correction. (Section 49 changed the first two.)
- The whole loader emulation with the new cards: all 13 bodies, 120 checks a body (A7 IV 111, FX6 119), none failed.

**On a camera.** Stormbreaker-248's FX3 with the corrected place, on 26 December: a try in RAM with this item alone on the card, PAL, XAVC S 4K at 25p, SteadyShot Off. 4K 3:2 chosen in movie, the playback
button, the shutter button halfway. It recorded 3840 x 2560 twice, 456 and 984 pictures, and with the item Off again 600 pictures of 3840 x 2160. Every picture decodes, the last line has picture in it, and
the clip's information file says 3840 x 2560. The item's memory showed one way in, all three parts in place and no error. No pink, no restart. The block that ran is byte for byte the one that this correction
gives; 47.2 came after it. (Their files carry the name `v4b`.) It was also the first time that the item wrote from inside a step of Sony's on a camera, not from the menu: the recorder's library, the picture tables and the
coprocessor's memory all took it there. The other bodies' items work from the same place now.

**On a second one.** turbojosh22's FX30 (6.01, NTSC; issue 44), in tries in RAM from a Mac with a program of their own, on 26 December. They ran two versions, one after the other:
- *The first test build's item* (`ogmenu_fx30_v5`). 4K 3:2 at 29.97p: 285 pictures. 5.7K chosen in movie: two clips, both still 3840 x 2560, the size that was in place. 5.7K chosen on stills: three clips of
  5760 x 3840 in XAVC HS 4K at 23.98p, the longest 15,552 pictures (10 minutes 49 seconds, 24.8 GB on a V60 card), none repeated and no gap in the time stamps.
- *The same item with the right place*, which they had read in Sony's file on their own, built with Stormbreaker-248's `steps.py` and `emu_block.py`. 5.7K chosen in movie: a clip of 3840 x 2560 while it waited. Then stills and
  back, without opening the menu, and a clip of 5760 x 3840. So the item put it in from inside Sony's step.

All eight clips are 4:2:2 10-bit and decode without errors. The first four, a 5.7K one among them, played in the camera. After a sleep the item was still there and its row said 5.7K. With Off chosen, the power switch, half a minute
and a battery pull, the USB kit's check found all its places at stock, also the byte that the kits' 5.7K step leaves behind. Not tried: HD from 6K, XAVC S-I 4K, HDMI, a File Format the size is not made for, and a switch-on with the dial
on movie. What 47.1 and 47.2 added has not run there.

**Not known.**
- What keeps the restart of issue 22 away on that FX3: the way in, the second line table (`zafrec`), or SteadyShot Off. The three came together.
- 4.2K, NTSC, long takes and the installed loader on an FX3. The FX3A, the FX6 and the ZV-E10 II: nobody has run this way there.
- The other nine bodies. The item now acts there for the first time on the way into movie and back to stills. It does something on these ways only when a setting does not fit, or when a
  size is waiting. The second has run on one FX30 (above), the first in the emulator only.

### 47.1 The getter's short memory: half a minute, on the FX30 and the A6700 (issues 40 and 41)

A fourth FX30 (32.4) ran the first test build of 0.3.2 (`8dd09be`, `ogmenu_fx30_v5`) in a try in RAM on 26 December, from a Mac (grlessa). Its modules went in place and the camera stayed up. In the item it
took seconds from one option to the next, and a choice sometimes needed a second press. An A6700 ran the same build on the same day (antodellarte, `ogmenu_a67_v5`, PAL): its menu was fine at first, and
sluggish after a change to movie and back. Section 33.2 is about the first such complaint, on another A6700.

Counted in the block's emulator, one answer of the getter is 111 transfers from the coprocessor's memory on the FX30, where it was 84 in `ogmenu_fx30_v1`, and 163 on the A6700 (191 on PAL). For
comparison: 73 on the A7 IV, 133 on the FX3, 151 on the ZV-E10 II; nobody has reported a slow menu there. Sony's transfer function (`sen_dma_transfer`) sends the coprocessor a request for the range before each
transfer, so what one costs also depends on how busy the coprocessor is. How long one takes has not been measured on a camera.

The FX30's item had no short memory. The A6700's had the one second of 33.2, and that is not enough: on an open page Sony's menu goes on asking, and the block read the camera once a second. In 20 seconds
that is 20 whole reads and 3,820 transfers (PAL), on stills before movie and after it alike. So the item itself does no more after movie. That each transfer takes longer then is a guess.

**The change.** Both body files ask for 30,000 ms now, and the builder takes up to 60,000. What the second was for, a state that changed behind the block, is covered in two other ways:

- **Every step of Sony's that changes the mode drops the kept answer** at its end (`og_run_mode`). The power switch goes through two of them. The coprocessor starts with its own memory then, and the first
  question on stills has to read the camera and put the size back.
- **The kept word also holds what the choice and the settings asked for** when it was read (`asked()`), and an answer is given only while they ask for the same. A File Format, a rate, Super 35 or S&Q
  that no longer fits therefore still puts the item Off at the next question.

The word of the data page is now the clock's low 24 bits << 8 | what was asked for << 4 | the state + 1. Counted again: one whole read when the page opens on stills after a change of mode, and none in the
rest of the 20 seconds. The other eleven bodies compile none of this; built again, their files are the same byte for byte.

**Checked:** 34 cases of the group `keep` on each of the two bodies, among them six changes of mode, the power switch, each setting on its own changed and changed back, and a size that can not be put in place. Seven wrong
forms of the memory (no drop at a mode step, the settings not looked at, no age, an answer kept from a call that put something right, one kept from a mixed state, no drop when the main menu is
built, nothing kept at all) are each noticed by at least one case. The first list missed the fourth; a case was made stricter for it. The block has 12,704 (PAL 12,720) bytes on the FX30 (four pages of the loader's code slot, three before it had a
memory) and 15,648 (PAL 15,648) on the A6700.

That the reads make the menu slow, and that half a minute cures it, no camera has shown yet. Both testers have the slow menu now, so their comparison would show it.

One figure from a camera fits the first part. On turbojosh22's FX30, with the same version, confirming a size on stills took "a second or two, even if that size was already selected" (issue 44). In the emulator a size that is
in place is 165 transfers to confirm, and 5.7K is 576 from Off. So a transfer would take between two and twelve milliseconds there, and one answer of the getter, 111 of them, between a fifth of a second and a little over one.
That is an estimate from one sentence. Confirming a size reads the camera anew in this version too: the item says that a size is in place only after it has looked. A choice in movie is only remembered, and reads nothing.

### 47.2 The item's name says when a choice waits (issue 16)

**The report.** alexdknv ran the first test build on an A7R V (4.00, PAL) with this item alone on the card. The camera switched off as it should after a recording, which it had not done with 0.3.1. But the item
read `4K 3:2 (25p)` right before the recording, and the clips, in XAVC S 4K and in XAVC S-I 4K at 25p, were 3840 x 2160. The size had been chosen on stills.

**When the row and the recording differ.** The block ran through random orders of what a person does: choices, turns of the dial, playback, settings, the power switch. In movie the row was compared with what
the recorder had been opened with. On the A7R V's files the item was looked at 259 times in movie: 59 times it showed a size with the recorder at 16:9, and 5 times Off with a size being recorded. On the A7 IV's,
84 times of 270 it showed a size. Every one of these was a choice that still waited: a size, or Off, chosen in movie goes in or out only with the picture stopped (section 37). The item shows
what is chosen, and nothing said that it was not in place yet. With the wrong place of `mode_to` more choices waited, and for longer.
What happened on that A7R V in each step is not known; the tester has been asked.

**The change.** The item's title and help are texts that its descriptor names by number, and Sony's menu asks the descriptor for the number each time. While a choice waits, in movie, the block puts another
number there: `Open Gate: go to stills`; `Open Gate: go to playback` on the FX3, FX3A and ZV-E10 II; `Open Gate: go to thumbnails` on the FX6.
- A choice waits when the chosen state, as far as the settings take it, is not the one that was put in place last. So it covers a size or Off chosen in movie, a size that went Off by a setting and fits again, and a
  switch-on with the dial on movie.
- The number is set at the end of each step of Sony's that the block stands in for, after a choice, and when the menu asks for the row. On stills and in playback it is always the plain title.
- The rows are as they were. The item's data page has a word more, the second text's number; the block writes nothing else that it did not write before.

**Checked.** The groups `title` and `back_title` of the block's cases go through every way a choice can wait and end, and after every event of all other walks the title is compared with the rule. Ten
wrong forms of the function were built and run on the A7 IV and the FX3: each is noticed on both. In Sony's own menu code the item's title is the text whose number stands in the descriptor at that moment.
The group `texts` (7 cases) compares every text the block hands to Sony's text maker with the one meant, its record and the place of its number. It came last: with the longer name the two files that know how much
room a text has did not agree any more, the texts after the first came out cut, and only the run in Sony's own menu code showed it (on the FX6, before anything was given out). The room now stands in one file.

**Not known.** How the longer name looks on a camera's screen. It should fit: in a tester's photo of an A7C II's Movie Settings (issue 32) our item `Noise Reduction` takes 119 of the line's 316 parts. With letters of
that width the longest name and row, `Open Gate: go to playback` and `HD 10-bit (100p)`, take 302 together. And whether the menu draws the name anew at once after a choice, or only when the page is opened again.

## 48. The Log rows: a curve that did not come, and one that did not stay (2026-12-27, issue 32; emulated only)

### 48.1 The curve on seven bodies

**What happened.** cheilladalv-commits tried the rows on an A7C II (2.01) with the start-up loader. They appear, and the colors change with the gamut rows. But clips with Log R, with Log A4 and with Sony's
S-Log3 have the same brightness: the curve did not change. That was the version of 0.3.1. With the first test build of 0.3.2, which has the same block, the curves were right at first and gone some minutes later. After that only the colors followed the profile: neither another row in the same
profile nor another profile brought a curve back, and S-Log3 first and then the row did not either.

**Why.** The block writes the new curve into the coprocessor's table for S-Log3, and the coprocessor's program computes the picture's curve from that table. There are two forms of that program:

| Form | Bodies | When the curve is computed |
|---|---|---|
| computes always | A7 IV, A1, A7S III, A7R V | at every picture |
| compares first | A7C II, A7CR, FX2, ZV-E1, ZV-E10 II, A1 II, A9 III | when one of 21 or 24 inputs is not what it was at the last picture |

The table itself is none of those inputs. The rows are kinds of S-Log3 to the program: from S-Log3 to Log R the gamma's number stays the same, and so do the others. So the seven keep the old curve until
something else changes. The color matrix has no such compare, which is why the gamut rows show at once. Sony's own functions, taken from each body's file and run in an emulator, do just that on all seven. The rows
were made and tried on the A7 IV, one of the four.

**What else it could be.** The block's places in the function that sends a Picture Profile are right on all 11 bodies. The ISO can do it too, as Maximapple wrote in the issue: Sony has seven S-Log3 tables, and
the rows replace one of them. The function that picks one is the same code on all 11 bodies, instruction for instruction. Run from each body's file, it takes that one at the base ISO and above, and another for each
third of a stop below. So at the expanded ISO values under the base one the curve stays Sony's S-Log3, on every body and in both versions. The report does not say which ISO the clips have. The page and
the app's words now tell people to stay at the base ISO or above.

**The cure.** On the seven the block asks for the curve, last of all after a new table. The program keeps the inputs of the last picture to compare them. The block writes 1 into one of them, the number of a scene:
- It has a say only while Sony's automatic gamma is on, not with a Picture Profile's.
- Sony's only caller hands over 8 or 9, and right after the start 0 stands there. So 1 always differs.
- At the next picture Sony's compare finds the difference, puts its own number back and computes the curve, from the new table.
- It is always the same number, not one more than was there. With one more, two quick switches could bring back Sony's own number, and the second request would be lost.

The place is four bytes of a working variable in the coprocessor's memory, written at run time by the block in the camera's application, as the table is. The camera saves none of it: the builder holds the place against that
body's save list. No record of the card touches the coprocessor, as before.

**The builder** (`curve_module()` in `src/pp.py`) works the place out of Sony's code, from the function that takes the curve's inputs to the compare that reads the kept number. The body file names the first function, the
step that computes, and the place; a wrong one ends the build. A body of the first form must not name a place at all. Three pieces of that code join the block's guards, so at run time nothing is written on a program that
is not the one in the file.

| Body | The kept number | Designs |
|---|---|---|
| A7C II 2.01 | 0x206e5c4 | `ppitems_blk_c2_v2`, `ppitems_c2_v2` |
| A7CR 2.01 | 0x206e3a4 | `ppitems_blk_cr_v2`, `ppitems_cr_v2` |
| FX2 1.01 | 0x1f6ec18 | `ppitems_blk_fx2_v2`, `ppitems_fx2_v2` |
| ZV-E1 2.02 | 0x206d17c | `ppitems_blk_e1_v2`, `ppitems_e1_v2` |
| ZV-E10 II 1.02 | 0x1c6c43c | `ppitems_blk_e10_v2`, `ppitems_e10_v2` |
| A1 II 4.00 | 0x1f6de04 | `ppitems_blk_a2_v2`, `ppitems_a2_v2` |
| A9 III 4.00 | 0x2059310 | `ppitems_blk_93_v2`, `ppitems_93_v2` |

**Checked.**
- The cases of section 30, and new ones for the request: with Sony's own profiles only, nothing is written there. After each new table one request, and only those four bytes change. A request that still stands is not
  written again. A number above 15 is left alone. After a failed transfer the next call asks again. Each of the three new guards refuses.
- The block with Sony's own curve functions of each body behind it: Log R, Log A4 and Sony's S-Log3 each show at the next picture, also with four switches in a row and with a picture computed between any two of the block's transfers.
  Without the request the same test shows the fault.
- The request at every moment of the program's work: from the second picture on the curve is always the right one. On the A7CR, ZV-E1 and ZV-E10 II the first picture can still have the former profile's curve, all of it, as if the
  switch had come one picture later. The block writes 64 bytes at a time, so a neighbour of the number can go back to its last value as well. Then Sony's compare finds that too, and one picture later all is as it should be.
- Wrong places and changed code, 395 forms over the 11 bodies: the builder refuses every one.

**The Noise Reduction menu does not have this fault.** Read in the FX2's program: the chain that works out luminance and color, and the routines that fill in each picture's parameters (`ImageParam_Sync.cpp`; temporal and high ISO), do
it anew each time they run and compare nothing with the time before. On the A7C II the calls for luminance, color and high ISO stand in the same places.

### 48.2 After a sleep, on all 11 bodies

**What was seen.** cheilladalv-commits looked into the clips of that second try. A counter in their metadata had started anew between the good ones and the bad ones, though nobody had switched the camera off: it had gone
to sleep by itself and woken up. Maximapple concluded from it, by reading, that the block does not notice such a new start (both in issue 32).

**Why.** The power switch and the camera's own sleep stop the coprocessor. It starts again from its own program, with Sony's tables. The camera application, and with it the block's memory, goes on as it was. The block kept
in mind what it had written last and wrote only when something else was wanted. So with a profile of ours in use across a sleep it did nothing any more: not when the profile was sent again, not when the same
row was chosen again. Going to a profile of Sony's and back put the row in again.
(In the clips of the report S-Log3 was in use across the sleep, and Log A4 and Log R were chosen after it. There the tables were written, and it was 48.1 that kept the old curve.)

**What it meant for the save guard.** The camera saves the colour tables with its other settings. While one of our gamuts is in the S-Gamut3 table, one word of the save list is changed so that no save takes it (section 30). The new start
brings Sony's save list back too, and the block believed its guard was still on. With a gamut of ours in use, a sleep, and then a profile with our other gamut, the block wrote that table without the guard. The camera could have saved it
for S-Gamut3. In the emulator the block of 0.3.1 did so in 21 of 177 cases on the A7 IV's files. No camera has shown it. The block finds such a leftover the first time a profile is sent after a battery pull: it puts Sony's
table back, and the next save takes that one.

**The change.**
- Once a row of ours has been in use, every switch reads the four places first and goes by what the camera holds. Where none ever was, the camera is read once and then left alone.
- A tenth jump: Sony's function that deletes a mode change step (`sequence_mode_transition`; the one the Noise Reduction menu names in its pointer) goes through the block, which switches again with the profile that was sent last. Such a step follows
  every switch-on. It acts on stills and in movie, and only while the camera is in its normal state.
- What the block does not know at the first read still stops it for good. Later such a place is left alone and read again at the next call: the coprocessor may just be filling it.
- After our gamut table has been written the guard is read once more: a new start in the 20 ms between the two would have taken it away.
- Two of Sony's threads can now come at the same time. A call waits up to 400 ms for the other, and reads what is wanted again when it has the lock. So the last one leaves what was asked for last.

The builder (`mode_end()` in `src/pp.py`) works the tenth place out of the class's own table, as the Noise Reduction menu's does, and checks the two functions that say which mode and state the camera is in. No other module of the catalogue guards or
changes the first instructions of that function.

| Body | Designs | Block bytes | The block's cases: lists + switches + requests and new starts |
|---|---|---|---|
| A7 IV 6.02 | `ppitems_blk_v5`, `ppitems_v5` | 10,336 | 321 + 61 + 189 |
| A1 4.00 | `ppitems_blk_a1_v2`, `ppitems_a1_v2` | 10,160 | 342 + 61 + 189 |
| A7S III 5.01 | `ppitems_blk_s3_v2`, `ppitems_s3_v2` | 10,336 | 321 + 61 + 189 |
| A7R V 4.00 | `ppitems_blk_r5_v2`, `ppitems_r5_v2` | 10,368 | 321 + 62 + 190 |
| A7C II 2.01 | as in 48.1 | 10,768 | 321 + 65 + 247 |
| A7CR 2.01 | as in 48.1 | 10,752 | 321 + 65 + 247 |
| FX2 1.01 | as in 48.1 | 10,784 | 321 + 65 + 247 |
| ZV-E1 2.02 | as in 48.1 | 10,608 | 342 + 65 + 247 |
| ZV-E10 II 1.02 | as in 48.1 | 10,624 | 342 + 65 + 247 |
| A1 II 4.00 | as in 48.1 | 10,624 | 342 + 65 + 247 |
| A9 III 4.00 | as in 48.1 | 10,624 | 342 + 65 + 247 |

**Checked.**
- The coprocessor starts again in every situation, and after every single transfer of a switch: after the next mode change the tables are what the profile says, and at no time does a colour table of ours stand there without the guard when
  a call is over. Transfers that fail, places that are half filled, a second thread, and random orders of all of it. The block of 0.3.1 fails 94 of 177 of these cases on the A7 IV's files.
- With Sony's own rows only, nothing is read after the first time and nothing is ever written.
- Two expectations of older cases changed with the design: a failed write no longer makes the state unknown, because every call reads anyway; and the wait for the lock sleeps instead of yielding.
- The whole loader emulation with the new cards: all 11 bodies, 120 checks a body (A7 IV 111, A1 119, A1 II 119, A9 III 119), none failed.

**Not known.** No camera has run this block. Whether Sony's program sends the profile by itself after a new start; if it does, the block is called then as well. Whether the coprocessor has loaded its saved colour item by the end of the
mode change step; if not, the block finds a place that it does not know, writes nothing, and the next call puts it right. The ZV-E1 of issue 30 had the version of 0.3.1, so its "log-like" picture may have been Sony's S-Log3 curve.

## 49. The Noise Reduction and De-Squeeze menus: a piece of memory at any address (2026-12-27, issue 32; emulated only)

**The report.** On the A7C II of section 48 the Noise Reduction item was there (`nrsw_c2_v3`). Off was not taken: the mark stayed on On, and all five noise reduction rows of
Movie Settings read On.

**What was found.** Both menus read and write the coprocessor's memory through a buffer of 4 KB that they ask Sony's allocator for (`dmm_alloc` in `libsencore.so`). They took only a buffer that begins on a 4 KB page, gave any other one back
and ended with an error: the choice was refused, and the item, which could not read either, read On. The allocator promises no such thing. It hands out multiples of 64: an A7 IV gave `0x47e67b080` each time we looked. (The first time was
a read test of November 2026, which refused it for the same reason.) The loader, the Open Gate item, the Log rows and five of the older De-Squeeze designs map the pages around the buffer and take any address (read in their machine code); the A7R V's De-Squeeze needs no buffer.

So on such a camera no choice of these two menus ever worked. Which address the A7C II hands out has not been read; the fault fits what its tester saw in every part. The FX30 on which `nrsw_fx30_v1` worked (issue 34) must have had a buffer
on a page.

**Why no check had shown it.** The emulators of both blocks always handed out a buffer on a page, and one of their cases said that another one must be refused.

**The change.** Both blocks map the two pages around the buffer and use the address inside. The emulators hand out three kinds of address in turn (on a page, the A7 IV's, and one that crosses into the next page), and look after each call that
nothing beside the buffer was touched. The case that asked for the refusal now asks for the opposite.

| Body | Noise Reduction: design, cases | De-Squeeze: design, cases |
|---|---|---|
| A7 IV | `nrsw_v4`, 10,757 | |
| A7C II | `nrsw_c2_v4`, 6,840 | |
| A7CR | `nrsw_cr_v4`, 6,648 | `dsqmenu_cr_v2`, 4,578 |
| A7R V | `nrsw_r5_v4`, 6,840 | |
| A7S III | `nrsw_s3_v4`, 8,736 | `dsqmenu_s3_v3`, 6,341 |
| ZV-E1 | `nrsw_zv_v4`, 8,899 | |
| A6700 | `nrsw_a67_v4`, 6,707 | `dsqmenu_a67_v3`, 4,755 |
| FX3 | `nrsw_fx3_v4`, 8,879 | |
| FX3A | `nrsw_fx3a_v4`, 8,879 | |
| FX30 | `nrsw_fx30_v4`, 6,791 | |
| FX2 | `nrsw_fx2_v4`, 4,510 | |
| ZV-E10 II | `nrsw_e10_v4`, 3,393 | |
| FX6 | `nrsw_fx6_v4`, 1,326 | |

None failed. Sony's own menu code with the new blocks: 13 runs for Noise Reduction (3,006 checks) and 3 for De-Squeeze (1,285), all passed; the Open Gate item's real block beside the new De-Squeeze ones too (662 checks). The whole loader emulation with the new cards: all 13 bodies, 120 checks a body (A7 IV 111, FX6 119), none failed.

**Not known.** No camera has run either menu with this change. (The trash can sign in the first report is Sony's in-camera guide, as the tester found out. For our rows it shows
the name twice, because they have no help text of their own.)

## 50. The card speed feature stops at the menu (2026-12-27, issue 41)

**What was reported.** antodellarte's A6700 (2.00, PAL) with `cardspeed_off_a6700_v1` in a try in RAM on 26 December: the camera's warning about the card is gone and XAVC S-I can be chosen. A recording
starts and stops at once and leaves no file, with Open Gate on or off.

**Why.** The recorder (`libmpr.so`) keeps a status word for each card slot. Its update runs when the settings or the card change, and asks `RateCheck::GetMediaTransferRateInh`. A card below the class of the
format gives one of the marks 0x800 to 0x8000, and the update adds it to the word (A6700: `0x1092a0` and `0x109390`). The camera application turns the word into its own inhibit code. That translation is what the
feature changes (`inhibit_map`), so the menu opens the format. But `mpr::RecStart` calls `mpr::GetStartSlotId`, and that asks for each slot whether it can record, by a function without a name (A6700: `0x1085d8`). It
says no as soon as the word is not 0. Then there is no slot, and `RecStart` ends before a file is made.

**Checked.** That function, run in an emulator out of the `libmpr.so` of 15 bodies with the kept word set by hand: 0 gives yes; 0x800, 0x1000, 0x2000, 0x4000 and 0x8000 each give no. On all 15 `RecStart` asks it through
`GetStartSlotId`, and the update adds the mark. The FX6's recorder is built differently: it calls the speed check at four places, `mpr::ExecReady`, the start of a recording, among them. Its function was not run
to a clean yes, so nothing is said about it.

**The same camera, the other way.** The same tester had recorded XAVC S-I 4K on this A6700 for ten minutes on a V60 card, over USB, with Maximapple's `cardspeed400` (a6700-open-gate-test, pull request 27, reported on
8 December 2026). That step changes the check inside `libmpr.so`, so the mark is never made. Maximapple's step for the ZV-E1 works the same way and recorded there too (zve1-open-gate-test, pull request 32).

**What is needed.** A card can name `appFw.so` only (`loader/core/policy.h`). The change in `libmpr.so` needs a small routine of its own in the camera application, with its guards and its way back, as the Open Gate item
has one for the recorder's tables. A mark that is already in the kept word when the routine comes in has to go too, or the first recording after a switch-on is refused. It is not written. Until then the feature's
name and text say that it is not finished.
