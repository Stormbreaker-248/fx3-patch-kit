<!-- SPDX-License-Identifier: GPL-3.0-only -->
<!-- Local change, not in Arcane Lantern's original (2026-12-22). Based on Arcane Lantern's work: https://github.com/ArcaneLantern -->

# fx3diag: a read-only diagnosis library for the FX3 test build

Based on Arcane Lantern's work (https://github.com/ArcaneLantern), GPL-3.0-only with the terms in NOTICE. It uses the loader's
system-call layer (`loader/core/al_sys.h`) and the kits' result format, and decodes the Open Gate menu block's data page as
`catalogue/features/open-gate-menu/src/menu.c` lays it out.

**It reads only.** Loaded inside the camera application by the kits' one-library step, it writes nothing but its own result file
(`/tmp_wbshd/readcheck_result.txt`, which the runner reads and deletes). Its system calls: openat, read, close, fstat, newfstatat, getdents64,
faccessat, getpid, getppid, geteuid, and one write into the result. Memory is read only inside mappings `/proc/self/maps` lists as
readable, never a device's.

What it reports:

1. the loader on flash: `/etc/ld.so.preload`, `/etc/alboot` and its files, `facts`, and the counters in `/etc/alboot/ctr`
   (`try.1` / `try.2`: Rule B, two crashes within a minute of an apply remove the loader; `nocard`: Rule A);
2. the RAM disk: claim and lock files, and the tails of the gate's report (`al_report.txt`), the hook's log and a RAM-only gate's report;
3. the camera application's memory map (appFw.so, libmpr.so, the hook, the anonymous code mappings);
4. every Open Gate menu block: the last commit's error (FORMAT, MODE, DMM, ...), the levels, the File Format, the system mode, the wake
   word; on the FX3 7.02 also the File Format variable now and the NTSC/PAL place.

Since version 2 (between 2 and 3): `/proc/uptime` (a time smaller than at the run before means the camera restarted in between),
the boot mode, and Sony's own logs under `/log` (every entry by `newfstatat` first; only regular files are opened, never a FIFO or a
device; the six newest are shown by their tails). On an FX3 7.02 `/log` held only the binary `AccessLog.dat` / `.bak`.

Since version 3 (26 December 2026), for the Open Gate menu of 0.3.2: the block's words `came`, `seen` and who asked last, Sony's mode asked for
and mode in, and where the three steps' run pointers lead. `came` and the three levels are how the wrong `mode_to` was found. The run pointers
it prints for comparison are those of `ogmenu_pal_fx3_v4`; `ogmenu_pal_fx3_v4b` has 0x10f8 0x12d8 0x1348. It ran on an FX3 7.02 the same day.

Since version 4 (27 December 2026), for the Tweaks page (`catalogue/features/tweaks-menu`): its block's state words, the number of entries on
Sensor, and the instructions now at three of the battery switch's places. Tested offline only.

## Build and test (offline)

```powershell
$py = "python"   # Python 3.11+ with ziglang (loader/requirements-build.txt) and unicorn
& $py -m ziglang cc -target aarch64-linux-gnu -std=gnu11 -Wall -Wextra -Werror -nostdlib -ffreestanding -fno-stack-protector -fno-builtin -fno-asynchronous-unwind-tables -g0 -s -Qn "-Wl,-z,max-page-size=4096" -Os -fPIC -shared "-Wl,--no-undefined" "-Wl,-z,now" "-Wl,-soname,libJit.so" "-Wl,--build-id=none" -fvisibility=hidden -I ..\..\loader\core fx3diag.c -o libJit_fx3diag.so
& $py -I emu_test.py libJit_fx3diag.so --show
```

`emu_test.py` runs the library's constructor in the unicorn emulator on a made-up camera and checks every system call against the
read-only list. `alpk-dev check` then runs it through the kits' guard on the simulated camera.

## On the camera

1. Close the app (it holds the camera's USB interface).
2. Camera on, USB mode **Image Transfer (MSC)**, connected.
3. Run (it asks you to type RUN):

```powershell
cd tools\fx3diag; ..\..\crates\engine\target\release\alpk-dev.exe run libJit_fx3diag.so --sha256 (Get-FileHash libJit_fx3diag.so).Hash.ToLower() --pmca-constants ..\..\apps\desktop\src-tauri\third_party\sony-pmca-re\pmca\usb\constants.py --out fx3diag-runs
```

The result is saved under `fx3diag-runs\`. Build alpk-dev first: `cargo build --release --features usb --bin alpk-dev` in `crates/engine`. The login keys file comes from Sony-PMCA-RE (`node scripts/fetch-login-keys.mjs` in `apps/desktop` fetches it; never commit it).
