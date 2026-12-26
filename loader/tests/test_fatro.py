# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Maximapple (contributor; see NOTICE)

"""Tests of the card reader (core/fatro.c): one file out of the root folder of a FAT32 or exFAT card, read straight from the blocks.
ArcaneLantern Boot, session AL2, 2026-12-06. Nothing here touches a camera or a real card.

  C:\\Python313\\python.exe -B loader\\tests\\test_fatro.py

Who makes the test cards: this script lays down empty FAT32 and exFAT volumes (the few sectors a format writes), and then the LINUX
KERNEL'S OWN DRIVERS, in WSL, mount them and write the files: many files, long names, files deleted and written again so that the
one looked for lies in pieces. What the kernel reads back is the reference; the reader under test must return the same bytes. So the
folder and chain structures the reader meets were written by an independent implementation, not by this project.
(Needs WSL with root: `wsl -u root`. It mounts loop devices inside WSL only.)
The reader is built for this PC and, in WSL, with the address and undefined-behaviour sanitizers and its buffers against pages that
may not be touched. Then thousands of spoilt cards (bytes of the boot sector, the FAT and the folder changed) are read: the reader
must end every time, with an answer, without reading outside the card.
Writes loader\\tests\\RESULT_test_fatro.txt.
"""
import hashlib
import os
import random
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOADER = HERE.parent
OUT = LOADER / "out" / "fat"
sys.path.insert(0, str(HERE))
from support import ZIG  # noqa: E402
NAME = "ALANTERN.BIN"
LINUX_NATIVE = sys.platform.startswith("linux") or "--linux-native" in sys.argv
results = []


def ok(cond, text):
    results.append((bool(cond), text))
    print(("PASS  " if cond else "FAIL  ") + text, flush=True)
    return bool(cond)


def wsl_path(p, linux_native=None):
    if LINUX_NATIVE if linux_native is None else linux_native:
        return str(Path(p).resolve())
    p = str(Path(p).resolve())
    return "/mnt/" + p[0].lower() + p[2:].replace("\\", "/")


def bash_cmd(script, linux_native=None):
    if LINUX_NATIVE if linux_native is None else linux_native:
        return ["bash", "-c", script]
    return ["wsl.exe", "-e", "bash", "-c", script]


def root_bash_file_cmd(path, linux_native=None):
    native = LINUX_NATIVE if linux_native is None else linux_native
    if native:
        return ["bash", wsl_path(path, True)]
    return ["wsl.exe", "-u", "root", "-e", "bash", wsl_path(path, False)]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


# ---------------------------------------------------------------- empty volumes, as a format leaves them
def fmt_fat32(size, spc=1):
    bps, reserved, fats = 512, 32, 2
    total = size // bps
    fatsz = 1
    while True:
        clusters = (total - reserved - fats * fatsz) // spc
        need = -(-(clusters + 2) * 4 // bps)
        if need <= fatsz:
            break
        fatsz = need
    assert clusters >= 65525, "too small to be FAT32"
    b = bytearray(size)
    boot = bytearray(512)
    boot[0:3] = b"\xeb\x58\x90"
    boot[3:11] = b"MSDOS5.0"
    struct.pack_into("<HBHBHHBHHHII", boot, 11, bps, spc, reserved, fats, 0, 0, 0xF8, 0, 63, 255, 0, total)
    struct.pack_into("<IHHIHH", boot, 36, fatsz, 0, 0, 2, 1, 6)
    boot[64], boot[66] = 0x80, 0x29
    struct.pack_into("<I", boot, 67, 0x414C4232)
    boot[71:82] = b"NO NAME    "
    boot[82:90] = b"FAT32   "
    boot[510:512] = b"\x55\xaa"
    info = bytearray(512)
    struct.pack_into("<I", info, 0, 0x41615252)
    struct.pack_into("<III", info, 484, 0x61417272, 0xFFFFFFFF, 0xFFFFFFFF)
    struct.pack_into("<I", info, 508, 0xAA550000)
    for s in (0, 6):
        b[s * 512:s * 512 + 512] = boot
        b[(s + 1) * 512:(s + 1) * 512 + 512] = info
    for f in range(fats):
        struct.pack_into("<III", b, (reserved + f * fatsz) * bps, 0x0FFFFFF8, 0x0FFFFFFF, 0x0FFFFFFF)
    return b


def fmt_exfat(size, ss=9, cs=3):
    sector, cluster = 1 << ss, 1 << (ss + cs)
    total = size // sector
    fat_off = 128
    count = (total - fat_off) // (1 << cs)
    while True:
        fat_len = -(-(count + 2) * 4 // sector)
        heap = -(-(fat_off + fat_len) // (1 << cs)) * (1 << cs)
        c2 = (total - heap) // (1 << cs)
        if c2 == count:
            break
        count = c2
    bitmap_clusters = -(-(-(-count // 8)) // cluster)
    upcase_cluster = 2 + bitmap_clusters
    root = upcase_cluster + 1
    # the up-case table, in its short form: 0x61 characters as they are, a-z to A-Z, the rest as they are
    table = struct.pack("<HH", 0xFFFF, 0x61) + b"".join(struct.pack("<H", c) for c in range(0x41, 0x5B)) + struct.pack("<HH", 0xFFFF, 0x10000 - 0x7B)
    table_sum = 0
    for v in table:
        table_sum = (((table_sum << 31) | (table_sum >> 1)) + v) & 0xFFFFFFFF
    b = bytearray(size)
    boot = bytearray(sector)
    boot[0:3] = b"\xeb\x76\x90"
    boot[3:11] = b"EXFAT   "
    struct.pack_into("<QQIIIIIIHHBBBB", boot, 64, 0, total, fat_off, fat_len, heap, count, root, 0x414C4558, 0x0100, 0, ss, cs, 1, 0x80)
    boot[510:512] = b"\x55\xaa"
    region = bytearray(boot)
    for _ in range(8):                                   # extended boot sectors: only their signature
        e = bytearray(sector)
        e[sector - 4:] = b"\x00\x00\x55\xaa"
        region += e
    region += bytes(2 * sector)                          # OEM parameters, reserved
    cs32 = 0
    for i, v in enumerate(region):
        if i in (106, 107, 112):
            continue
        cs32 = (((cs32 << 31) | (cs32 >> 1)) + v) & 0xFFFFFFFF
    region += struct.pack("<I", cs32) * (sector // 4)
    b[0:len(region)] = region
    b[12 * sector:12 * sector + len(region)] = region
    fat = fat_off * sector
    struct.pack_into("<II", b, fat, 0xFFFFFFF8, 0xFFFFFFFF)
    for c in range(2, 2 + bitmap_clusters):
        struct.pack_into("<I", b, fat + 4 * c, c + 1 if c + 1 < 2 + bitmap_clusters else 0xFFFFFFFF)
    struct.pack_into("<I", b, fat + 4 * upcase_cluster, 0xFFFFFFFF)
    struct.pack_into("<I", b, fat + 4 * root, 0xFFFFFFFF)
    h = heap * sector
    used = bitmap_clusters + 2
    b[h + (upcase_cluster - 2) * cluster:h + (upcase_cluster - 2) * cluster + len(table)] = table
    for i in range(used):
        b[h + i // 8] |= 1 << (i % 8)
    r = h + (root - 2) * cluster
    b[r] = 0x81                                           # the allocation bitmap's entry
    struct.pack_into("<IQ", b, r + 20, 2, -(-count // 8))
    b[r + 32] = 0x82                                      # the up-case table's entry
    struct.pack_into("<I", b, r + 32 + 4, table_sum)
    struct.pack_into("<IQ", b, r + 32 + 20, upcase_cluster, len(table))
    return b


def wrap_mbr(vol):
    b = bytearray(1024 * 1024) + vol
    b[446 + 4] = 0x0C if vol[3:8] != b"EXFAT" else 0x07
    struct.pack_into("<II", b, 446 + 8, 2048, len(vol) // 512)
    b[510:512] = b"\x55\xaa"
    return b


def wrap_gpt(vol):
    b = bytearray(1024 * 1024) + vol + bytearray(34 * 512)
    b[446 + 4] = 0xEE
    struct.pack_into("<II", b, 446 + 8, 1, len(b) // 512 - 1)
    b[510:512] = b"\x55\xaa"
    b[512:520] = b"EFI PART"
    struct.pack_into("<Q", b, 512 + 72, 2)               # the entries start in sector 2
    struct.pack_into("<QQ", b, 1024 + 32, 2048, 2048 + len(vol) // 512 - 1)
    return b


SCENES = [("plain", 'cp $P/payload.bin m/ALANTERN.BIN'),
          ("lower", 'cp $P/payload.bin m/alantern.bin'),
          ("absent", 'for i in 1 2 3; do echo x > m/OTHER$i.TXT; done; mkdir m/ALANTERN.DIR'),
          ("frag", 'for i in $(seq 1 80); do head -c 9000 /dev/urandom > m/F$i.DAT; done; for i in $(seq 1 2 80); do rm m/F$i.DAT; done; '
                   'cp $P/big.bin m/ALANTERN.BIN; for i in $(seq 2 4 80); do rm m/F$i.DAT; done')]
SCENES += [("full", 'i=0; while head -c 9000 /dev/urandom > m/G$i.DAT 2>/dev/null; do i=$((i+1)); [ $i -gt 7000 ] && break; done; rm -f m/G$i.DAT; '
            'j=0; while [ $j -le $i ]; do rm -f m/G$j.DAT; j=$((j+2)); done; cp $P/big.bin m/ALANTERN.BIN')]
SCENES += [("deep%02d" % k, 'for i in $(seq 1 30); do printf x > "m/a file with a long name $i.text"; done; for i in $(seq 1 %d); do printf y > m/S$i.TXT; done; '
            'printf z > m/ALANTERN.BAK; cp $P/payload.bin m/ALANTERN.BIN; printf w > m/AFTER.TXT' % (20 + k)) for k in range(16)]


def main():
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(1203)
    payload, big = bytes(rng.randrange(256) for _ in range(20123)), bytes(rng.randrange(256) for _ in range(300001))
    (OUT / "payload.bin").write_bytes(payload)
    (OUT / "big.bin").write_bytes(big)
    kinds = {"fat32": ("vfat", lambda: fmt_fat32(36 * 1024 * 1024)), "fat32c8": ("vfat", lambda: fmt_fat32(300 * 1024 * 1024, 8)),
             "exfat": ("exfat", lambda: fmt_exfat(16 * 1024 * 1024)), "exfat4k": ("exfat", lambda: fmt_exfat(64 * 1024 * 1024, 12, 0)),
             "exfat32k": ("exfat", lambda: fmt_exfat(64 * 1024 * 1024, 9, 6))}
    blanks = {}
    for kind, (_, make) in kinds.items():
        blanks[kind] = bytes(make())
        (OUT / (kind + ".blank")).write_bytes(blanks[kind])

    # ---- the C
    warn = ["-std=gnu11", "-Wall", "-Wextra", "-Werror", "-I", "core", "-I", "tests"]
    r = run(ZIG + ["-O2"] + warn + ["core/fatro.c", "tests/fatcheck_main.c", "-o", str(LOADER / "out/fatcheck.exe")], cwd=str(LOADER))
    ok(r.returncode == 0, "the reader builds for this PC with every warning an error" + ("" if r.returncode == 0 else ":\n" + r.stderr[-3000:]))
    r = run(bash_cmd("cd '%s' && gcc -O1 -g -fsanitize=address,undefined -fno-sanitize-recover=all -std=gnu11 -Wall -Wextra -Werror "
             "-D_FILE_OFFSET_BITS=64 -I core -I tests core/fatro.c tests/fatcheck_main.c -o out/fatcheck_san" % wsl_path(LOADER)))
    where = "natively on Linux" if LINUX_NATIVE else "in WSL"
    ok(r.returncode == 0, "the reader builds %s with the address and undefined-behaviour sanitizers" % where + ("" if r.returncode == 0 else ":\n" + r.stderr[-3000:]))
    stub = LOADER / "out/fat_stub.c"
    stub.write_text('#include "fatro.h"\nvoid _start(void) { volatile int e = fat_open(0, 0) + fat_find(0, 0, 0, 0) + (int)fat_read(0, 0, 0, 0, 0) + fat_volume(0, 0, 0, 0, 0, 0); (void)e; for (;;) { } }\n',
                    encoding="utf8", newline="\n")
    r = run(ZIG + ["-target", "aarch64-linux-gnu", "-O1", "-nostdlib", "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-static", "-fno-pic", "-no-pie",
                   "-Wl,-e,_start", "-Wl,--no-undefined"] + warn + ["core/fatro.c", str(stub), "-o", str(LOADER / "out/fat_free_check")], cwd=str(LOADER))
    ok(r.returncode == 0, "the reader links for the camera with no library at all" + ("" if r.returncode == 0 else ":\n" + r.stderr[-3000:]))
    if not all(g for g, _ in results):
        return finish()

    # ---- the kernel writes the cards
    print("== the Linux kernel's drivers write the cards (WSL, root)")
    # the folder's path has a space in it: everything is copied to a plain place first, and $P is that place from then on
    sh = ["set -u", "S='%s'" % wsl_path(OUT), "W=/root/altest_fat", "rm -rf $W; mkdir -p $W/m", "cd $W",
          'cp "$S"/*.blank "$S"/payload.bin "$S"/big.bin $W/', "P=$W", ": > $P/kernel.txt"]
    for kind, (fs, _) in kinds.items():
        for scene, ops in SCENES:
            if (scene.startswith("deep") and kind not in ("fat32", "exfat")) or (scene == "full" and not kind.startswith("exfat")):
                continue
            n = "%s_%s" % (kind, scene)
            sh += ["cp $P/%s.blank $W/%s.img && mount -t %s -o loop $W/%s.img $W/m || echo '%s MOUNT-FAILED' >> $P/kernel.txt" % (kind, n, fs, n, n),
                   "( %s ) >/dev/null 2>&1" % ops, "sync",
                   "if [ -f m/ALANTERN.BIN ]; then echo \"%s $(sha256sum < m/ALANTERN.BIN | cut -c1-64)\" >> $P/kernel.txt; "
                   "elif [ -f m/alantern.bin ]; then echo \"%s $(sha256sum < m/alantern.bin | cut -c1-64)\" >> $P/kernel.txt; else echo '%s none' >> $P/kernel.txt; fi" % (n, n, n),
                   'umount $W/m && cp $W/%s.img "$S/%s.img" || echo "%s UMOUNT-FAILED" >> $P/kernel.txt' % (n, n, n), "rm -f $W/%s.img" % n]
    sh += ['cp $W/kernel.txt "$S/"', "rm -rf $W"]
    (OUT / "kernel.sh").write_text("\n".join(sh) + "\n", encoding="utf8", newline="\n")
    if LINUX_NATIVE and hasattr(os, "geteuid") and os.geteuid() != 0:
        ok(False, "running kernel.sh natively on Linux requires root (loop mounts); re-run as root")
        return finish()
    r = run(root_bash_file_cmd(OUT / "kernel.sh"))
    kern = dict(l.split() for l in (OUT / "kernel.txt").read_text().splitlines() if len(l.split()) == 2)
    expect_n = sum(1 for kind in kinds for scene, _ in SCENES
                   if not ((scene.startswith("deep") and kind not in ("fat32", "exfat")) or (scene == "full" and not kind.startswith("exfat"))))
    ok(len(kern) == expect_n and "MOUNT-FAILED" not in kern.values() and "UMOUNT-FAILED" not in kern.values(),
       "the kernel mounted every empty volume this script laid down and wrote %d cards (FAT32 with 512-byte and 4 KB clusters; exFAT with 4 KB and 32 KB clusters and with 4096-byte sectors)%s"
       % (len(kern), "" if len(kern) == expect_n else ": %d of %d; %s" % (len(kern), expect_n, (r.stdout + r.stderr)[-800:])))
    want_sha = {hashlib.sha256(payload).hexdigest(): "payload", hashlib.sha256(big).hexdigest(): "big"}
    ok(all(v == "none" or v in want_sha for v in kern.values()) and sum(1 for v in kern.values() if v == "none") == len(kinds),
       "what the kernel reads back from them is the file that was copied in (and no file on the %d cards that have none)" % len(kinds))

    # ---- the reader reads them
    print("== the reader reads the kernel's cards")
    names = sorted(kern)
    for how in ("native", "san"):
        if how == "native":
            r = run([str(LOADER / "out/fatcheck.exe")] + [names[0] + ".img", NAME] + [n + ".img" for n in names[1:]], cwd=str(OUT))
        else:
            r = run(bash_cmd("cd '%s' && ASAN_OPTIONS=detect_leaks=0 ../fatcheck_san %s.img %s %s" % (
                wsl_path(OUT), names[0], NAME, " ".join(n + ".img" for n in names[1:]))))
        got = {}
        for line in r.stdout.splitlines():
            parts = line.split()
            got[Path(parts[0]).stem] = parts[1:]
        bad = []
        for n in names:
            g = got.get(n)
            if kern[n] == "none":
                if g != ["-4"]:
                    bad.append("%s: %s, wanted 'not found'" % (n, g))
            elif not g or g[0] != "OK" or g[2] != kern[n] or g[3] != ("exfat" if "exfat" in n else "fat32"):
                bad.append("%s: %s" % (n, g))
        ok(r.returncode == 0 and not bad, "%d cards: the reader returns byte for byte what the kernel reads, and 'not found' where there is none (%s)%s" % (
            len(names), how, "" if not bad else ": " + "; ".join(bad[:4]) + r.stderr[-600:]))
    spans = set()
    for n in names:                                       # did the long-name fillers really move the entry across sector boundaries?
        if n.startswith("exfat_deep"):
            img = (OUT / (n + ".img")).read_bytes()
            i = img.find("ALANTERN.BIN".encode("utf-16-le"))
            if i > 0:
                spans.add(((i - 2 - 64) % 512) // 32)
    ok(len(spans) == 16, "in the exFAT cards the file's three entries start at each of the %d places of a sector (so on two of the cards the set lies across two sectors)" % len(spans))
    fr = [n for n in names if n.endswith("_full")]
    pieces = 0
    for n in fr:
        if "exfat" in n:
            img = (OUT / (n + ".img")).read_bytes()
            i = img.find("ALANTERN.BIN".encode("utf-16-le"))
            pieces += 1 if i > 0 and not img[i - 2 - 32 + 1] & 2 else 0  # the "one piece" flag of the entry before the name
    ok(pieces == 3, "on the %d exFAT cards that were filled and then half emptied the kernel wrote the big file in pieces (its 'one piece' flag is off): the reader followed the chain" % pieces)

    # ---- the same volumes behind partition tables
    print("== partition tables")
    cases = []
    for n in ("fat32_plain", "exfat_plain", "exfat4k_frag"):
        vol = (OUT / (n + ".img")).read_bytes()
        for w, f in (("mbr", wrap_mbr), ("gpt", wrap_gpt)):
            (OUT / ("%s_%s.img" % (n, w))).write_bytes(f(vol))
            cases.append(("%s_%s" % (n, w), kern[n]))
    r = run(bash_cmd("cd '%s' && ASAN_OPTIONS=detect_leaks=0 ../fatcheck_san %s.img %s %s" % (
        wsl_path(OUT), cases[0][0], NAME, " ".join(c[0] + ".img" for c in cases[1:]))))
    got = {Path(l.split()[0]).stem: l.split()[1:] for l in r.stdout.splitlines()}
    ok(all(got.get(n, [""] * 3)[2:3] == [sha] for n, sha in cases), "behind an MBR and behind a GPT: the same bytes (%d cards)%s" % (len(cases), "" if r.returncode == 0 else r.stderr[-500:]))

    # ---- spoilt cards
    print("== spoilt cards")
    total = answers = found = 0
    crashed = []
    for n in ("fat32_deep07", "exfat_deep14", "exfat_frag", "exfat4k_frag", "fat32c8_frag", "exfat_plain_mbr", "fat32_plain_gpt"):
        img = (OUT / (n + ".img")).read_bytes()
        base = 1024 * 1024 if n.endswith(("_mbr", "_gpt")) else 0
        hot = list(range(0, 512)) + list(range(base, base + 512))
        if b"EXFAT" in img[base + 3:base + 8]:
            ss = img[base + 108]
            fat, heap = struct.unpack_from("<I", img, base + 80)[0] << ss, struct.unpack_from("<I", img, base + 88)[0] << ss
            rootc = struct.unpack_from("<I", img, base + 96)[0]
            cl = 1 << (ss + img[base + 109])
            rootoff = base + heap + (rootc - 2) * cl
        else:
            bps, spc, res, nf = struct.unpack_from("<HBHB", img, base + 11)
            fsz = struct.unpack_from("<I", img, base + 36)[0]
            fat, rootoff = res * bps, base + (res + nf * fsz) * bps
        hot += list(range(base + fat, base + fat + 2048)) + list(range(rootoff, rootoff + 8192))
        at = img.find(b"ALANTERNBIN") if b"EXFAT" not in img[base + 3:base + 8] else img.find("ALANTERN.BIN".encode("utf-16-le"))
        hot += list(range(max(0, at - 96), at + 64)) * 6
        blob = b""
        k = 1500
        for _ in range(k):
            m = rng.choice((1, 1, 1, 2, 3, 6))
            blob += bytes([m, 0, 0, 0])
            for _ in range(m):
                o = rng.choice(hot)
                blob += struct.pack("<QB", o, rng.choice((0, 1, 2, 0xff, 0x80, img[o] ^ (1 << rng.randrange(8)), rng.randrange(256))))
        (OUT / "dmg.bin").write_bytes(blob)
        r = subprocess.run(bash_cmd("cd '%s' && ASAN_OPTIONS=detect_leaks=0 timeout 300 ../fatcheck_san --damage %s.img %s dmg.bin" % (wsl_path(OUT), n, NAME)),
                           capture_output=True, text=True)
        lines = r.stdout.split("\n")[:-1]
        total += k
        answers += len(lines)
        found += sum(1 for x in lines if x.startswith("OK"))
        if r.returncode or len(lines) != k:
            crashed.append("%s: exit %s, %d answers; %s" % (n, r.returncode, len(lines), r.stderr[-700:]))
    ok(not crashed and answers == total, "%d spoilt cards (1 to 6 changed bytes in the boot sector, the FAT, the folder, the file's own entry): the reader ended every time with an "
       "answer, under the sanitizers, never reading outside the card (%d still gave a file, %d an error)%s" % (total, found, total - found, "" if not crashed else ": " + crashed[0]))
    print("      %.0f s" % (time.time() - t0))
    return finish()


def finish():
    bad = [t for g, t in results if not g]
    tail = "ALL PASS (%d checks)" % len(results) if not bad else "FAILED: %d of %d" % (len(bad), len(results))
    print(tail)
    (HERE / "RESULT_test_fatro.txt").write_text("test_fatro.py, %s\n" % time.strftime("%Y-%m-%d %H:%M:%S") + "".join("%s  %s\n" % ("PASS" if g else "FAIL", t) for g, t in results)
                                                + tail + "\n", encoding="utf8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
