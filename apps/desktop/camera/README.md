# Why did the camera restart?

Copyright (C) 2026 Arcane Lantern — https://github.com/ArcaneLantern. GPL-3.0-only, see [LICENSE](../../../LICENSE) and [NOTICE](../../../NOTICE).

A camera's image processor is a computer of its own (the "camera core" in the code here). It keeps a text log of 128 KB in its own memory. A restart does not clear that log, and a crash first writes a record into it: which task, what cause, the registers. "Why did the camera restart?", on the app's Set up the loader and SD loader screens, reads the log once over USB and says in plain sentences whether the camera restarted by itself, and why. The USB kits do the same ("WHAT THIS SAYS").

It changes nothing on the camera, and it is no part of the start-up loader: nothing of `loader/` is used or changed by it.

**Status: built, and emulated with the code of all 16 cameras. This library has not run on a camera yet.** What has run on cameras is the USB kits' own read of the same log; the table says where.

## What happens on the camera

1. The app opens a service session, as Read status does. If a result file of another job lies on the camera's RAM disk, it stops and says so.
2. It sends one library, `libJit_alkeptlog.so`, after checking its size and SHA-256 against [pin.json](pin.json). The camera runs it once.
3. The library checks `/version.txt` against the 16 it was checked for, takes a 4 KB buffer from the camera's own allocator, and copies the log through it with the camera's own copy function: 32 copies, only from the image processor to the buffer. It writes one file, its own result on the RAM disk.
4. The app deletes the library, reads the result, deletes that too, and leaves the session.

The library stops, with a line that says why and with its buffer given back, when: its result file is there already (then it does nothing at all, so two can not run at once); `/version.txt` is another one; one of the three functions is not found; it gets no buffer, or one at an address it can not use; the log's mark is not there; or a copy fails. A log that was not copied whole is not handed on.

## What the answer is made of

`apps/desktop/src-tauri/src/keptlog.rs` reads the log, `apps/desktop/src/lib/keptlog.ts` puts it into words.

- **How often it restarted.** At each start the image processor writes one of two lines: one when it found its log and kept it (so it had been running before), another when it started the log afresh. The first kind is counted.
- **By itself** is said only of a start that comes right after a crash record. A start without one may have been the power switch. On the A1, A1 II, A7 IV and A9 III the switch was seen to clear the log, so there it was not; on the others nobody has looked, and the answer says that the log can not tell.
- **The camera's own stop.** The task `CAM_VD_SEQUENCE` counts the frames that did not finish. At eleven the camera restarts itself on purpose, by a write to address 0. That stop is known by its two addresses, which [recipe.py](recipe.py) finds in each firmware. On two bodies testers' own dumps have named the same two: an FX2 (fx2-open-gate-test, pull request 36, yanispap) and an A1 II (a1ii-open-gate-test, issue 4, jacky5ting-ops). When the record also holds the time and the number of frames, the answer gives them. The record's clock begins again every 36 minutes, so the time is given only when it fits the number of frames as it stands (20 to 130 a second) and would not fit with one more round of the clock. A stop long after the start therefore has no time.
- **A full log.** When the log has run full, its oldest part is written over. The numbers are then "at least".

What clears the log: taking the battery out, always; the power switch, on some cameras for certain. So it has to be read before either.

## Personal data

The log is technical text. In the 16 programs we found two texts with a serial number in them, both for a connected monitor's, and none that names the camera's own, its owner, a network or a place. Not every line could be followed to its text. So the log stays in the app's memory. A report carries only the counts, the task, the cause and the two addresses. The log goes into a file only when the person saves it, with serial numbers, MAC addresses, user folders and long hex runs taken out, and the file says to read it before giving it to anyone.

## The cameras

| Camera | Firmware | The kits' read of this log has run on a camera | The power switch clears it | Own stop |
|---|---|---|---|---|
| A1 | 4.00 | yes | yes | known |
| A1 II | 4.00 | yes | yes | known |
| A6700 | 2.00 | no | not looked at | known |
| A7 IV | 6.02 | yes | yes | known, worked out here |
| A7C II | 2.01 | no | not looked at | known, worked out here |
| A7CR | 2.01 | no | not looked at | known |
| A7R V | 4.00 | no | not looked at | known |
| A7S III | 5.01 | yes | not looked at | known |
| A9 III | 4.00 | yes | yes | known |
| FX2 | 1.01 | yes | not looked at | known |
| FX3 | 7.02 | yes | not looked at | known |
| FX3A | 2.02 | no | not looked at | known |
| FX30 | 6.01 | yes | not looked at | known |
| FX6 | 6.02 | no | not looked at | not in its program |
| ZV-E1 | 2.02 | yes | not looked at | known |
| ZV-E10 II | 1.02 | yes | not looked at | known |

Why the six with a "no" are here too: each one's own start-up configuration puts the log at the same place, its program keeps the log with the same two routines, and its three functions are the same code as on the cameras where the read has run, the addresses in it aside. The recipe checks all of that and stops when it is not so. If something were different after all, the library only reads, and stops when the log's mark is not there.

A camera that is not in the table has no button. The A7 III and A7C (an older platform) and the A7 V are not in it.

## Files

| File | What it is |
|---|---|
| [al_keptlog.c](al_keptlog.c) | The library. |
| [recipe.py](recipe.py) | Makes `bodies.json` from the cameras' own files, and stops where one is not as it should be. |
| `bodies.json` | What it found for each camera. Made by the recipe, never edited by hand. |
| [build.py](build.py) | Builds the library, reads its system calls, paths and imports back from the built file, and compares it with the pin. |
| `pin.json` | The version, the build id, and the size and SHA-256 of the one file the app sends. |
| [test_keptlog.py](test_keptlog.py) | Runs the built file in an emulator. |

The built library is not in the repository. `npm run camera` puts it into `src-tauri/camera/`, from where the installers pack it; `npm run loader` runs that too.

## Build and check

```
pip install -r loader/requirements-build.txt unicorn
python -B apps/desktop/camera/build.py --out apps/desktop/src-tauri/camera --expect
python -B apps/desktop/camera/test_keptlog.py
```

With the cameras' files (extracted updates, each in the folder its `firmware.toml` names):

```
python -B apps/desktop/camera/recipe.py --firmware-root <folder> --check
python -B apps/desktop/camera/test_keptlog.py --firmware-root <folder>
```

After a change of the library, its bodies or its build id: `build.py --out <folder> --pin`, then the checks again.

The emulation runs the built file against a model of the camera: a normal read, each camera's version and a wrong one, no log, a copy that fails at the first, a middle or the last part, functions that are missing, a result that is there already, a second run while the first is at work, no buffer or a bad one, no access to the memory, and a RAM disk that takes little at a time or is full. With the cameras' files the three functions are each body's own code.

**What it does not show:** how the camera's copy hardware and driver behave, what else the camera is doing at that moment, and whether the log is there and readable on the six cameras where nobody has read it. Only a report from a camera can show that.

## Credits

- **jeromykovatana** worked out the camera's own stop on the ZV-E10 II (zve10ii-open-gate-test, issues 3, 4 and 6): the count of eleven frames, and how the record tells it. The recipe looks for the same stop in every firmware.
- **donisioloswijk122-oss** (issue 3 there) and **preston-inter** (issue 9 there) found it in their own cameras' dumps too.
- **Maximapple** found the same stop in the FX3's program (this repository, issue 22).
- The way the log is read is the USB kits' own (their read library's level 10), by Arcane Lantern.
