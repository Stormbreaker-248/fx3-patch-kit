# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern> (the result format and the loader's file names it checks)
# Local change, not in Arcane Lantern's original: an offline test of fx3diag (2026-12-22).
"""emu_test.py: runs libJit_fx3diag.so's constructor in the unicorn CPU emulator on a made-up camera. NOTHING HERE TOUCHES A CAMERA.

    python -I emu_test.py libJit_fx3diag.so [--show]

The made-up camera: the loader's files on flash and the RAM disk (a long gate report, to test the tail), a memory map with appFw.so's
pages, a code slot holding an Open Gate menu block (magic "OGX3") and a decoy, a data slot with a data page, and a /dev/mem window that
is listed but NOT mapped: the library must never read it (unicorn stops on any unmapped read). Every system call is checked against the
list a read-only library may make; the only file it may create is the result.
"""
import struct
import sys

from unicorn import UC_ARCH_ARM64, UC_HOOK_INTR, UC_MODE_ARM, UC_PROT_ALL, Uc, UcError
from unicorn.arm64_const import (UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X1,
                                 UC_ARM64_REG_X2, UC_ARM64_REG_X3, UC_ARM64_REG_X8)

LIB_BASE = 0x7F10000000
STACK = 0x7FF0000000
RET = 0x7FE0000000
APPFW = 0x7F80000000
CODE = 0x7F6F34D000
DATA = 0x7F6F24D000
DEVMEM = 0x7F70000000                          # listed in the map, never mapped
RESULT = "/tmp_wbshd/readcheck_result.txt"

REPORT = "".join("line %04d of the gate's report: module ogmenu-pal-fx3-v1 applied\n" % i for i in range(400)) + "END: the last line\n"
FILES = {
    "/version.txt": b"39180_21.2025122503\n",
    "/etc/ld.so.preload": b"/etc/alboot/alhook.so\n",
    "/etc/alboot/algate": b"\x7fELF" + b"\0" * 1000,
    "/etc/alboot/owner.pub": b"k" * 32,
    "/etc/alboot/facts": b"pid 514\nmarker mmca-char\n",
    "/etc/alboot/alhook.so": b"\x7fELF" + b"\0" * 500,
    "/tmp_wbshd/al.claim": b"",
    "/tmp_wbshd/al_report.txt": REPORT.encode(),
    "/tmp_wbshd/al.log": b"hook: started im.elf 514\n",
    "/proc/uptime": b"95.20 80.10\n",
    "/log/old.txt": b"an old log\n",
    "/log/err/crash1.txt": b"".join(b"crash line %d\n" % i for i in range(500)) + b"LAST CRASH LINE\n",
}
MTIME = {"/log/old.txt": 1000, "/log/err/crash1.txt": 2000}
DIRS = {"/etc/alboot": ["algate", "owner.pub", "facts", "alhook.so", "ctr"], "/etc/alboot/ctr": ["try.1"], "/log": ["old.txt", "err", "fifo"],
        "/log/err": ["crash1.txt"]}
ALLOWED = {56: "openat", 57: "close", 61: "getdents64", 63: "read", 64: "write", 80: "fstat", 48: "faccessat", 172: "getpid",
           173: "getppid", 175: "geteuid", 79: "newfstatat"}

MAPS = [
    (APPFW, APPFW + 0x1000, "r-xp", 0, "/usr/lib/appFw.so"),
    (APPFW + 0x8209000, APPFW + 0x820A000, "rw-p", 0x81F9000, "/usr/lib/appFw.so"),
    (APPFW + 0x8319000, APPFW + 0x831A000, "rw-p", 0x8309000, "/usr/lib/appFw.so"),
    (APPFW + 0x8226000, APPFW + 0x8227000, "rw-p", 0x8216000, "/usr/lib/appFw.so"),
    (APPFW + 0x46EA000, APPFW + 0x46F1000, "r--p", 0x46DA000, "/usr/lib/appFw.so"),
    (DEVMEM, DEVMEM + 0x10000, "rw-s", 0x10000000, "/dev/mem"),
    (DATA, DATA + 0x100000, "rw-p", 0, ""),
    (CODE, CODE + 0x10000, "r-xp", 0, ""),
    (CODE + 0x20000, CODE + 0x21000, "r-xp", 0, ""),          # a decoy: "OG" and version 1 but a base that is not a page
]


def maps_text():
    return "".join("%x-%x %s %08x 00:00 %d %s\n" % (lo, hi, p, off, 7 if name else 0, (" " * 10 + name) if name else "")
                   for lo, hi, p, off, name in MAPS).encode()


def main():
    lib = open(sys.argv[1], "rb").read()
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    # the library's segments
    phoff, = struct.unpack_from("<Q", lib, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", lib, 0x36)
    top = 0
    loads = []
    for i in range(phnum):
        ptype, _flags, off, vaddr, _pa, filesz, memsz, _al = struct.unpack_from("<IIQQQQQQ", lib, phoff + i * phentsize)
        if ptype == 1:
            loads.append((off, vaddr, filesz, memsz))
            top = max(top, vaddr + memsz)
        if ptype == 2:
            dyn = (vaddr, filesz)
    uc.mem_map(LIB_BASE, (top + 0xFFFF) & ~0xFFF, UC_PROT_ALL)
    for off, vaddr, filesz, _memsz in loads:
        uc.mem_write(LIB_BASE + vaddr, lib[off:off + filesz])
    tags = {}
    for k in range(dyn[1] // 16):
        t, v = struct.unpack_from("<qQ", bytes(uc.mem_read(LIB_BASE + dyn[0] + 16 * k, 16)))
        if t == 0:
            break
        tags[t] = v
    rela, relasz = tags.get(7, 0), tags.get(8, 0)
    for k in range(relasz // 24):
        r_off, r_info, r_add = struct.unpack_from("<QQq", bytes(uc.mem_read(LIB_BASE + rela + 24 * k, 24)))
        assert r_info & 0xFFFFFFFF == 1027, "a relocation other than RELATIVE: %#x" % r_info
        uc.mem_write(LIB_BASE + r_off, struct.pack("<Q", LIB_BASE + r_add))
    init, initsz = tags[25], tags[27]
    ctors = [struct.unpack_from("<Q", bytes(uc.mem_read(LIB_BASE + init + 8 * k, 8)))[0] for k in range(initsz // 8)]

    # the made-up camera's memory
    for lo, hi, _p, _o, name in MAPS:
        if name != "/dev/mem":
            uc.mem_map(lo, hi - lo, UC_PROT_ALL)
    uc.mem_write(APPFW + 0x8209930, struct.pack("<IIII", 91, 0, 3459, 0))               # PAL
    uc.mem_write(APPFW + 0x8319B68, struct.pack("<I", 7))                               # XAVC S 4K
    page = DATA + 0x3000
    uc.mem_write(APPFW + 0x8226D90, struct.pack("<I", 6)); uc.mem_write(APPFW + 0x8226DA4, struct.pack("<I", 5))
    for a, o in ((0x46EA0B0, 0x10F8), (0x46F07B8, 0x12D4), (0x46F0808, 0x1344)):
        uc.mem_write(APPFW + a, struct.pack("<Q", CODE + 0x2000 + o))
    uc.mem_write(DATA + 0x3000 + 0x3E8, struct.pack("<II", 1, 0x55))
    hdr = struct.pack("<IIQQ6I6I", 0x3358474F, 1, APPFW, page, 0xA8, 0x70, 0x78, 0x80, 0x88, 0x20, 0, 0, 0, 0, 0, 0)
    uc.mem_write(CODE + 0x2000, hdr)
    uc.mem_write(CODE + 0x20000 + 0x40, struct.pack("<IIQQ", 0x3358474F, 1, APPFW + 0x123, page))   # decoy: base not a page
    uc.mem_write(CODE + 0x8000, struct.pack("<IIQQ", 0x33585754, 1, APPFW, DATA + 0x5000))                 # the Tweaks page's block
    uc.mem_write(DATA + 0x5000, struct.pack("<8I", 1, 9, 1, 0, 2, 0, 25, 0)); uc.mem_write(DATA + 0x5000 + 0x3C4, struct.pack("<I", 1))
    dbg = 3 | 0 << 8 | 0 << 12 | 1 << 16 | 6 << 20 | 1 << 26 | 2 << 30                # FORMAT, levels 0/0/1, format 6, target 1, movie
    words = [0, 57, (2363 << 16) | 4, 0, 1, dbg, 1, 0, 0, 3, 0, 0, 6, 0, 120, 1, 0x1234, 7, 0, 0]  # ... vis, inst, tid, gerr
    uc.mem_write(page, struct.pack("<%dI" % len(words), *words))
    uc.mem_write(page + 0x3F0, struct.pack("<IIII", 0x0202, 0, 1, 0x0105))
    uc.mem_map(STACK - 0x100000, 0x100000, UC_PROT_ALL)
    uc.mem_map(RET, 0x1000, UC_PROT_ALL)

    fds, out, calls = {}, bytearray(), []
    nextfd = [3]

    def cstr(a):
        b = bytes(uc.mem_read(a, 256))
        return b.split(b"\0")[0].decode()

    def ret(v):
        uc.reg_write(UC_ARM64_REG_X0, v & 0xFFFFFFFFFFFFFFFF)

    def on_svc(uc_, _intno, _ud):
        n = uc.reg_read(UC_ARM64_REG_X8)
        a0, a1, a2, a3 = (uc.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3))
        assert n in ALLOWED, "system call %d is not on the read-only list" % n
        calls.append(ALLOWED[n])
        if n == 56:
            path, flags = cstr(a1), a2
            if flags & 0o100:
                assert path == RESULT and flags & 0o200, "a file other than the result created, or without O_EXCL: %s" % path
                fds[nextfd[0]] = ["out", None, 0]
            elif flags & 3:
                raise AssertionError("opened for writing: %s" % path)
            elif path == "/proc/self/maps":
                fds[nextfd[0]] = ["file", maps_text(), 0]
            elif path == "/proc/self/comm":
                fds[nextfd[0]] = ["file", b"im.elf\n", 0]
            elif flags & 0o40000:
                if path not in DIRS:
                    return ret(-2)
                fds[nextfd[0]] = ["dir", list(DIRS[path]), 0]
            elif path == "/log/fifo":
                raise AssertionError("a FIFO was opened")
            elif path in FILES:
                fds[nextfd[0]] = ["file", FILES[path], 0]
            else:
                return ret(-2)
            nextfd[0] += 1
            return ret(nextfd[0] - 1)
        if n == 57:
            fds.pop(a0, None)
            return ret(0)
        if n == 63:
            f = fds[a0]
            chunk = f[1][f[2]:f[2] + a2]
            f[2] += len(chunk)
            uc.mem_write(a1, chunk)
            return ret(len(chunk))
        if n == 64:
            assert fds[a0][0] == "out"
            out.extend(uc.mem_read(a1, a2))
            return ret(a2)
        if n == 80:
            st = bytearray(128)
            struct.pack_into("<q", st, 48, len(fds[a0][1]))
            uc.mem_write(a1, bytes(st))
            return ret(0)
        if n == 61:
            f = fds[a0]
            buf = b""
            while f[1]:
                nm = f[1][0].encode() + b"\0"
                reclen = (19 + len(nm) + 7) & ~7
                if len(buf) + reclen > a2:
                    break
                buf += struct.pack("<QqHB", 1, 0, reclen, 8) + nm + b"\0" * (reclen - 19 - len(nm))
                f[1].pop(0)
            uc.mem_write(a1, buf)
            return ret(len(buf))
        if n == 79:
            path = cstr(a1)
            st = bytearray(128)
            if path in FILES:
                struct.pack_into("<I", st, 16, 0o100644); struct.pack_into("<q", st, 48, len(FILES[path])); struct.pack_into("<q", st, 88, MTIME.get(path, 1))
            elif path in DIRS:
                struct.pack_into("<I", st, 16, 0o040755)
            elif path == "/log/fifo":
                struct.pack_into("<I", st, 16, 0o010644)         # a FIFO: must never be opened
            else:
                return ret(-2)
            uc.mem_write(a2, bytes(st))
            return ret(0)
        if n == 48:
            return ret(0 if cstr(a1) in FILES or cstr(a1) in DIRS else -2)
        return ret({172: 514, 173: 1, 175: 0}[n])

    uc.hook_add(UC_HOOK_INTR, on_svc)
    for c in ctors:
        uc.reg_write(UC_ARM64_REG_SP, STACK - 0x100)
        uc.reg_write(UC_ARM64_REG_LR, RET)
        try:
            uc.emu_start(c, RET, count=200_000_000)
        except UcError as e:
            print("FAIL: the library stopped at %#x: %s" % (uc.reg_read(UC_ARM64_REG_PC), e))
            print(out.decode(errors="replace")[-2000:])
            return 1
    text = out.decode()
    if "--show" in sys.argv:
        print(text)
    mark = "== done, bytes written before this line: "
    last = text.rstrip("\n").rsplit("\n", 1)[-1]
    at = text.rfind(mark) + len(mark)
    checks = {
        "the result ends with a correct == done line": last.startswith(mark) and int(last[len(mark):]) == at,
        "the counters seen (try.1)": "/etc/alboot/ctr: try.1" in text,
        "the report's tail kept, its end there": "END: the last line" in text and "the last " in text,
        "one block found, the decoy left out": text.count("BLOCK at ") == 1 and "(= appFw.so)" in text,
        "the last commit's error decoded": "err 3 FORMAT" in text,
        "the Tweaks block": text.count("TWEAKS PAGE at ") == 1 and "install 1, menu asked 9, Open Gate moved 1, staged 0, commits 2, error 0, written 25" in text
        and "entries on Sensor 1" in text,
        "PAL read": "(PAL)" in text,
        "File Format read": "File Format variable now 7" in text,
        "the wake word": "wake 0x202" in text,
        "the data page fields in their places": "vis calls 120, inst 1, tid 0x1234, getter error 7" in text,
        "no write but the result": calls.count("write") >= 1,
        "the newest log first, its tail kept": text.find("--- /log/err/crash1.txt") < text.find("--- /log/old.txt") and "LAST CRASH LINE" in text,
        "came, seen and who asked": "came 1, seen 0x55; last asked by 0 (" in text and "first error 2, changes 2" in text,
        "the mode words": "mode asked for 6, mode in 5 (" in text,
        "the run pointers": "start: 0x10f8 0x12d4 0x1344 (" in text,
        "uptime read": "95.20" in text,
    }
    for k, v in checks.items():
        print(("ok    " if v else "FAIL  ") + k)
    print("system calls:", {c: calls.count(c) for c in sorted(set(calls))}, "; result", len(out), "bytes")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
