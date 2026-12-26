# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""libJit_alkeptlog.so in an emulator, against a model of the camera. Nothing here talks to a camera, and nothing here shows that it
works on one.

    python -B apps/desktop/camera/test_keptlog.py [--firmware-root <folder of extracted updates>] [unittest's own options]

It builds the library (build.py), which must be the one pin.json names, and runs that file: its relocations are done as the camera's
loader does them, then its one constructor is called. The model (class Camera) has the files the library opens, the core's log, and the
camera's three functions. What the library may never do is refused by the model itself, so every case checks it: a system call, file or
flag that is not on the list, a copy with another direction, from outside the log or to another place than its own buffer, a write to
the mapped buffer. At the end of every case all files are closed, the mapping is gone and the buffer is given back.

With --firmware-root the three functions are the camera's own code, from the libsencore.so of every body in bodies.json: what is
modelled then is what that code calls in turn (the camera system's messages and log, open, ioctl, close). dmm_alloc and dmm_free are run
from libGetLog.so as well, the one other file that defines them: whichever of the two the camera hands the library, it must be right.

Needs: unicorn, and what build.py needs.
"""

import argparse
import hashlib
import struct
import sys
import unittest
from pathlib import Path

from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_READ, UC_MODE_ARM, UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE, Uc
from unicorn.arm64_const import UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X8

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "catalogue" / "tools"))
import build  # noqa: E402
import catalib  # noqa: E402

FIRMWARE_ROOT = None
BODIES = build.load(build.BODIES)["bodies"]
PIN = build.load(build.PIN)
RESULT, VERSION, MEM = "/tmp_wbshd/readcheck_result.txt", "/version.txt", "/dev/mem"
ALLOC, FREE, COPY = "_Z9dmm_allocjPj", "_Z8dmm_freej", "sen_dma_transfer"
LOG_AT, LOG_BYTES, PART, PARTS = 0xE0000, 0x20000, 4096, 32
LIB, OWN, STUBS, MAPPED, HEAP, STACK, HALT = (k << 28 for k in range(0x71, 0x78))
REGS = [UC_ARM64_REG_X0 + k for k in range(18)]
LIBRARY = b""


def setUpModule():
    global LIBRARY
    LIBRARY, made = build.build(PIN)
    assert made == {k: PIN["file"][k] for k in ("size", "sha256")}, "the library built here is not the one pin.json names"


def a_log(text=b"\n\n\n\n\nInitialize kprint log @ 0x000E0000\nFirmVer: made up\n"):
    """A kept log as the camera core leaves it: the mark, the write position, the flag, and the text; the rest never written."""
    return (b"GOLK" + struct.pack("<II", len(text) - 4, 0) + text).ljust(LOG_BYTES, b"\xff")


def whole(data):
    """The engine's rule for a whole result (crates/engine/src/step.rs, result_complete)."""
    mark = b"== done, bytes written before this line: "
    at = data.rfind(b"\n", 0, -1) + 1
    return data.endswith(b"\n") and data[at:].startswith(mark) and data[at + len(mark):-1] == b"%d" % (at + len(mark))


class Camera:
    """One camera as the library can see it. `did` is what the library asked of it, in order."""

    def __init__(self, version=BODIES[0]["version_txt"].encode(), log=None, result=None, missing=(), buffer=0x412345040, copy_fails=None,
                 mem_error=0, map_error=0, takes=None, room=None, meanwhile=None, own_code=None):
        self.files = {VERSION: version, RESULT: result}
        self.log = a_log() if log is None else log
        self.missing, self.buffer, self.copy_fails = set(missing), buffer, copy_fails or {}
        self.mem_error, self.map_error, self.takes, self.room, self.meanwhile = mem_error, map_error, takes, room, meanwhile
        self.did, self.open, self.held, self.mapping, self.copies, self.heap = [], {}, None, None, 0, HEAP
        self.answer, self.names, self.outside, self.errno = None, {}, {}, None
        self.uc = uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        uc.mem_map(STUBS, 0x10000, UC_PROT_READ | UC_PROT_EXEC)
        uc.mem_write(STUBS, struct.pack("<I", 0xD65F03C0) * 0x4000)                      # ret, everywhere
        uc.mem_map(HEAP, 0x40000)
        uc.mem_map(STACK - 0x40000, 0x40000)
        uc.mem_map(HALT, 0x1000)
        given = {name: 0 if name in self.missing else self.stub(name) for name in (ALLOC, FREE, COPY)}
        if own_code:                                                                    # the camera's own code instead of the model's
            sen, getlog = own_code
            given.update({n: a for n, a in self.load(sen, OWN, {"logrec": self.stub("logrec")}).items() if n in given})
            if getlog:
                given.update({n: a for n, a in self.load(getlog, OWN + 0x8000000, {}).items() if n in (ALLOC, FREE)})
        self.load(LIBRARY, LIB, given)
        uc.hook_add(UC_HOOK_INTR, self.system_call)
        uc.hook_add(UC_HOOK_CODE, self.called, begin=STUBS, end=STUBS + 0xFFFF)

    # ------------------------------------------------ loading a file as the camera's loader does

    def stub(self, name):
        if name not in self.outside:
            self.outside[name] = STUBS + 16 * len(self.outside)
            self.names[self.outside[name]] = name
        return self.outside[name]

    def load(self, data, base, given):
        """Maps the file, does its relocations, and hands back {name: address} of the functions it defines. `given`: what the names it
        asks for are; a name it asks for that is neither there nor its own is a stub (modelled, or an error when it is called)."""
        elf = catalib.Elf(data)
        pages = {}
        for _, flags, off, va, _, size, mem, _ in elf.loads:
            for page in range(va & ~4095, va + mem, 4096):
                pages[page] = pages.get(page, 0) | (UC_PROT_READ if flags & 4 else 0) | (UC_PROT_WRITE if flags & 2 else 0) | (UC_PROT_EXEC if flags & 1 else 0)
        for page, may in pages.items():
            self.uc.mem_map(base + page, 4096, may)
        for _, _, off, va, _, size, _, _ in elf.loads:
            self.uc.mem_write(base + va, data[off:off + size])
        d = {}
        dyn = next(p for p in elf.ph if p[0] == 2)
        for k in range(dyn[5] // 16):
            tag, value = struct.unpack_from("<qQ", data, dyn[2] + 16 * k)
            if tag == 0:
                break
            d[tag] = value
        symbols, names = elf.off(d[6]), elf.off(d[5])

        def symbol(k):
            name, info, _, section, value, _ = struct.unpack_from("<IBBHQQ", data, symbols + 24 * k)
            return data[names + name:data.index(b"\0", names + name)].decode("latin-1"), section, value, info
        for table, size in ((d.get(7), d.get(8, 0)), (d.get(23), d.get(2, 0))):
            for k in range(size // 24):
                at, info, add = struct.unpack_from("<QQq", data, elf.off(table) + 24 * k)
                kind = info & 0xFFFFFFFF
                if kind == 1027:                                                        # RELATIVE
                    value = base + add
                elif kind in (257, 1025, 1026):                                         # ABS64, GLOB_DAT, JUMP_SLOT
                    name, section, here, _ = symbol(info >> 32)
                    value = given[name] if name in given else (base + here if section else self.stub(name)) + add
                else:
                    continue                                                            # thread storage: nothing here uses it
                self.uc.mem_write(base + at, struct.pack("<Q", value))
        for p in elf.ph:                                                                # what the loader makes read-only afterwards
            if p[0] == 0x6474E552:
                for page in range(p[3] & ~4095, (p[3] + p[6]) & ~4095, 4096):
                    self.uc.mem_protect(base + page, 4096, UC_PROT_READ)
        count = struct.unpack_from("<I", data, elf.off(d[4]) + 4)[0] if 4 in d else 0   # the hash table's second word: how many symbols
        if base == LIB:
            self.starts = [struct.unpack("<Q", self.uc.mem_read(base + d[25] + 8 * k, 8))[0] for k in range(d[27] // 8)]
        out = {}
        for name, section, value, info in (symbol(k) for k in range(count or (names - symbols) // 24)):
            if section and info & 15 == 2:
                out[name] = base + value
        return out

    # ------------------------------------------------ running it

    def run(self):
        assert len(self.starts) == 1, "not one constructor"
        self.uc.reg_write(UC_ARM64_REG_SP, STACK - 0x100)
        self.uc.reg_write(UC_ARM64_REG_LR, HALT)
        self.uc.emu_start(self.starts[0], HALT)
        assert self.uc.reg_read(UC_ARM64_REG_PC) == HALT and self.uc.reg_read(UC_ARM64_REG_SP) == STACK - 0x100, "it did not come back"
        assert not self.open, "left open: %s" % self.open
        assert self.mapping is None, "the mapping was left"
        assert self.held is None, "the buffer was not given back"
        return self

    @property
    def result(self):
        return self.files[RESULT]

    def asked(self, *kinds):
        return [e for e in self.did if e[0] in kinds]

    def text(self, at):
        out = bytes(self.uc.mem_read(at, 256))
        return out[:out.index(0)].decode("latin-1")

    def system_call(self, uc, number, _):
        assert number == 2, "a fault, not a system call"
        x = [uc.reg_read(r) for r in REGS[:6]]
        n = uc.reg_read(UC_ARM64_REG_X8)
        name = build.NAMES.get(n)
        assert name, "system call %d is not on the list" % n
        uc.reg_write(UC_ARM64_REG_X0, getattr(self, "do_" + name)(*x) & (1 << 64) - 1)

    def do_geteuid(self, *_):
        return 0

    def do_openat(self, folder, path, flags, mode, *_):
        assert folder == (1 << 64) - 100
        path = self.text(path)
        self.did.append(("open", path))
        if path == RESULT:
            assert (flags, mode) == (1 | 0o100 | 0o200, 0o600), "the result file is not opened as a new one"
            if self.files[RESULT] is not None:
                return -17
            self.files[RESULT] = b""
        elif path == VERSION:
            assert flags == 0
            if self.files[VERSION] is None:
                return -2
        else:
            assert (path, flags) == (MEM, 0o4010000), "opened %s, flags %#o" % (path, flags)     # read-only
            if self.mem_error:
                return self.mem_error
        fd = 5 + len(self.did)
        self.open[fd] = path
        return fd

    def do_close(self, fd, *_):
        self.did.append(("close", self.open.pop(fd)))
        return 0

    def do_read(self, fd, at, count, *_):
        assert self.open[fd] == VERSION, "a read of %s" % self.open[fd]
        data = self.files[VERSION][:count]
        self.uc.mem_write(at, data)
        return len(data)

    def do_write(self, fd, at, count, *_):
        assert self.open[fd] == RESULT, "a write to %s" % self.open[fd]
        assert self.held is None and self.mapping is None, "it writes before the buffer is given back"
        count = min(count, self.takes or count)
        if self.room is not None:
            if self.room == 0:
                return -28
            count = min(count, self.room)
            self.room -= count
        self.files[RESULT] += bytes(self.uc.mem_read(at, count))
        self.did.append(("write", count))
        return count

    def do_mmap(self, at, length, may, how, fd, offset):
        assert (at, may, how, self.open[fd]) == (0, 1, 1, MEM), "mapped otherwise than for reading"
        first, last = self.held & ~4095, (self.held + PART + 4095) & ~4095
        assert (offset, length) == (first, last - first), "it maps more than its own buffer"
        self.did.append(("map", offset, length))
        if self.map_error:
            return self.map_error
        self.uc.mem_map(MAPPED, length, UC_PROT_READ)                                   # a write to it is a fault
        self.uc.mem_write(MAPPED, b"\xa5" * length)
        self.mapping = (MAPPED, length)
        self.uc.hook_add(UC_HOOK_MEM_READ, self.buffer_read, begin=MAPPED, end=MAPPED + length - 1)
        return MAPPED

    def do_munmap(self, at, length, *_):
        assert (at, length) == self.mapping
        self.uc.mem_unmap(at, length)
        self.did.append(("unmap",))
        self.mapping = None
        return 0

    def buffer_read(self, uc, kind, at, size, value, _):
        lead = self.held & 4095
        assert size in (4, 8) and at % size == 0, "the buffer is read in %d bytes at %#x" % (size, at)
        assert lead <= at - MAPPED <= lead + PART - size, "it reads outside its buffer"

    # ------------------------------------------------ the camera's three functions, and what its own code of them calls

    def called(self, uc, at, size, _):
        name = self.names.get(at)
        x = [uc.reg_read(r) for r in REGS[:4]]
        assert name in self.CALLS, "a call of %s, which is not modelled" % name
        back = self.CALLS[name](self, *x)
        for k, r in enumerate(REGS):                                                    # a called function may leave anything in these
            uc.reg_write(r, 0xDEAD0000BEEF0000 + k)
        uc.reg_write(UC_ARM64_REG_X0, back & (1 << 64) - 1)

    def alloc(self, size, handle, *_):
        size &= 0xFFFFFFFF
        assert size == PART and self.held is None, "it asks for %d bytes" % size
        self.did.append(("alloc", size))
        self.uc.mem_write(handle, struct.pack("<I", 0x5A0001))
        self.held = self.buffer or None
        return self.buffer

    def free(self, handle, *_):
        assert self.held is not None and handle & 0xFFFFFFFF == 0x5A0001, "it gives back what it does not hold"
        assert self.mapping is None, "the buffer is given back while it is mapped"
        self.did.append(("free",))
        self.held = None
        return 0

    def copy(self, direction, source, to, size, _status=lambda v: v | 0x77 << 32):      # 32-bit answers: the upper half may be anything
        direction, size = direction & 0xFFFFFFFF, size & 0xFFFFFFFF
        assert direction == 0, "a copy TO the camera core"
        assert to == self.held and size == PART and source % PART == 0, "a copy that is not one part into its own buffer"
        assert LOG_AT <= source <= LOG_AT + LOG_BYTES - size, "a copy from outside the log: %#x" % source
        self.copies += 1
        self.did.append(("copy", source))
        if self.meanwhile:
            self.meanwhile(self)
        if self.copies in self.copy_fails:
            return _status(self.copy_fails[self.copies] & 0xFFFFFFFF)
        self.uc.mem_write(MAPPED + (to & 4095), self.log[source - LOG_AT:source - LOG_AT + size])
        return _status(0)

    def message(self, dest, where, size, _):
        """A new message of the camera's system: zeroed, its address written to `where`."""
        self.heap += (size & 0xFFFFFFFF) + 63 & ~63
        self.uc.mem_write(self.heap - ((size & 0xFFFFFFFF) + 63 & ~63), b"\0" * (size & 0xFFFFFFFF))
        self.uc.mem_write(where, struct.pack("<Q", self.heap - ((size & 0xFFFFFFFF) + 63 & ~63)))
        return 0

    def send(self, dest, message, *_):
        """A message to the camera's memory manager: 0x20 asks for a buffer, 0x23 gives one back."""
        assert dest & 0xFFFFFFFF == 0x61003C, "a message to %#x" % dest
        m = bytes(self.uc.mem_read(message, 0x28))
        what, size = struct.unpack_from("<H", m)[0], struct.unpack_from("<H", m, 0x14)[0]
        if what == 0x20:
            at = self.heap + 0x100
            got = self.alloc(size, at)
            self.answer = struct.pack("<HhIIIQQI", 0, 0 if got else -1, 0, 0, 0x5A0001 if got else 0, 0, got, size if got else 0)
        else:
            assert what == 0x23, "message %#x" % what
            self.free(struct.unpack_from("<I", m, 8)[0])
            self.answer = b"\0" * 0x28
        return 0

    def receive(self, own, where, wait, _):
        at = self.heap
        self.heap += 64
        self.uc.mem_write(at, self.answer.ljust(0x28, b"\0"))
        self.uc.mem_write(where, struct.pack("<Q", at))
        return 0

    def cache(self, dest, message, *_):
        """The camera core's cache, for the range that is copied next: asked before every copy, and answered at once."""
        assert dest & 0xFFFFFFFF == 0x928A0770, "a message to %#x" % dest
        m = bytes(self.uc.mem_read(message, 0x28))
        self.did.append(("cache", struct.unpack_from("<Q", m, 0x18)[0], struct.unpack_from("<I", m, 0x20)[0], struct.unpack_from("<H", m, 0x26)[0]))
        self.uc.mem_write(message + 1, b"\x01")
        return 0

    def device(self, path, flags, *_):
        self.did.append(("device", self.text(path), flags & 0xFFFFFFFF))
        self.open[99] = "device"
        return 99

    def ioctl(self, fd, request, what, _):
        assert fd & 0xFFFFFFFF == 99 and request & 0xFFFFFFFF == 0x40185001, "ioctl %#x" % request
        channel, engine, direction, _, size, source, to = struct.unpack("<BBBBIQQ", self.uc.mem_read(what, 24))
        assert (channel, engine) == (0, 5)
        assert self.did[-2] == ("cache", source, size, 0), "the cache was not asked for this range first"
        failed = self.copy(direction, source, to, size, lambda v: v)
        if failed:
            self.uc.mem_write(HEAP + 0x3FFF0, struct.pack("<I", 5))
        return -1 & 0xFFFFFFFF if failed else 0

    def shut(self, fd, *_):
        self.open.pop(fd & 0xFFFFFFFF)
        return 0

    CALLS = {
        ALLOC: alloc, FREE: free, COPY: copy, "osal_valloc_msg_wait": message, "osal_snd_msg": send, "osal_rcv_msg_tmo": receive,
        "osal_snd_sync_msg": cache, "open": device, "ioctl": ioctl, "close": shut, "osal_set_msg_src": lambda *_: 0, "osal_free_msg": lambda *_: 0,
        "osal_dynamic_id": lambda self, what, kind, own, _: (self.uc.mem_write(own, struct.pack("<I", 0x3D01)) if what & 0xFFFFFFFF == 0x2A else None, 0)[1],
        "logrec": lambda *_: 0, "__errno_location": lambda *_: HEAP + 0x3FFF0}


HEAD = b"readcheck 1 level 1\neuid 0\nalkeptlog %s build %s: READ-ONLY copy of the log the camera core keeps; writes nothing but this file\n" % (
    PIN["version"].encode(), PIN["build_id"].encode())
BEFORE, AFTER = b"== camera core log 131072 bytes follow\n", b"\n== camera core log end\nDONE: the camera core's log was read; nothing was written but this file\n"
EVERY_COPY = [("copy", LOG_AT + PART * k) for k in range(PARTS)]


class Cases(unittest.TestCase):
    def lines(self, c):
        """The result, which must be whole and begin as every result does, without its first three lines and its last."""
        self.assertTrue(whole(c.result), c.result[-200:])
        self.assertTrue(c.result.startswith(HEAD), c.result[:200])
        return c.result[len(HEAD):c.result.rindex(b"== done, ")]

    def refuses(self, c, line, *asked):
        """It ends with this one line, holds nothing of the log, and asked for no more than this."""
        out = self.lines(c)
        self.assertEqual(out.split(b"\n", 1)[1], line + b"\n")
        self.assertNotIn(b"GOLK", c.result)
        self.assertEqual([e[0] for e in c.asked("alloc", "map", "copy", "unmap", "free")], list(asked))

    def reads(self, c, log):
        """Its result is the log, byte for byte; it asked for one buffer and 32 copies, each part once and in order."""
        version = b"/version.txt: " + c.files[VERSION] + b"\n"
        self.assertEqual(self.lines(c), version + BEFORE + log + AFTER)
        self.assertEqual(c.asked("copy"), EVERY_COPY)
        self.assertEqual([e[0] for e in c.asked("alloc", "map", "unmap", "free")], ["alloc", "map", "unmap", "free"])


class TheLibrary(Cases):
    def test_a_normal_read(self):
        log = a_log(bytes(range(256)) * 400)                                             # every byte value, lines that look like its own too
        c = Camera(log=log).run()
        self.reads(c, log)
        self.assertEqual([e for e in c.did if e[0] in ("open", "close")], [
            ("open", RESULT), ("open", VERSION), ("close", VERSION), ("open", MEM), ("close", MEM), ("close", RESULT)])

    def test_every_camera_it_was_checked_for_and_no_other(self):
        for b in BODIES:
            with self.subTest(b["model"]):
                c = Camera(version=b["version_txt"].encode()).run()
                self.reads(c, c.log)
        good = BODIES[0]["version_txt"].encode()
        none = b"NOT DONE: this library was not checked for this camera's software; nothing was read"
        for other in (good[:-1], good + b"1", good + b"\n", b"x" + good[1:], b"", b"30181_18.2026041802", good + b"\0", b"A" * 64, b"A" * 200, b"\n" + good):
            with self.subTest(other):
                c = Camera(version=other).run()
                self.refuses(c, none)
                self.assertNotIn(("open", MEM), c.did)
                self.assertEqual(self.lines(c).split(b"\n")[0], b"/version.txt: " + bytes(v if 32 < v < 127 else 63 for v in other[:64]))
        c = Camera(version=None).run()
        self.refuses(c, none)
        self.assertIn(b"/version.txt: cannot be read (-2)\n", c.result)

    def test_no_log_there(self):
        for first, said in ((b"\xff" * 8, b"ff ff ff ff ff ff ff ff"), (b"\0" * 8, b"00 00 00 00 00 00 00 00"), (b"GOLO\x01\x02\x03\x04", b"47 4f 4c 4f 01 02 03 04"),
                            (b"KLOG\0\0\0\0", b"4b 4c 4f 47 00 00 00 00")):
            with self.subTest(said):
                c = Camera(log=first + b"FirmVer: something else".ljust(LOG_BYTES - 8, b"\xff")).run()
                self.refuses(c, b"NO LOG: the camera core keeps no log there (it starts with " + said + b")", "alloc", "map", "copy", "unmap", "free")
                self.assertNotIn(b"FirmVer", c.result)

    def test_a_copy_that_fails(self):
        for part in (1, 2, 17, PARTS):
            for status, said in ((-1, b"-1"), (0x80000001, b"-2147483647"), (5, b"5")):
                with self.subTest(part=part, status=status):
                    c = Camera(copy_fails={part: status}).run()
                    self.refuses(c, b"NOT DONE: the camera's copy function failed (%s) at part %d of 32; the log was not read" % (said, part),
                                 "alloc", "map", *["copy"] * part, "unmap", "free")

    def test_a_function_that_is_not_there(self):
        names = {ALLOC: b" dmm_alloc", FREE: b" dmm_free", COPY: b" sen_dma_transfer"}
        for missing in ([ALLOC], [FREE], [COPY], [ALLOC, FREE], [ALLOC, FREE, COPY]):
            with self.subTest(missing):
                c = Camera(missing=missing).run()
                self.refuses(c, b"NOT DONE: the camera application has no" + b"".join(names[m] for m in missing) + b"; nothing was read")
                self.assertNotIn(("open", MEM), c.did)

    def test_a_result_that_is_already_there(self):
        for left in (b"", b"readcheck 1 level 1\n", b"the report of a RAM-only try"):
            c = Camera(result=left).run()
            self.assertEqual(c.did, [("open", RESULT)])
            self.assertEqual(c.result, left)

    def test_a_second_run_while_the_first_is_at_work(self):
        second = []

        def start_another(c):
            if c.copies == 9:
                second.append(Camera(result=c.files[RESULT]).run())                      # it sees the first one's file: made, still empty
        c = Camera(meanwhile=start_another).run()
        self.reads(c, c.log)
        self.assertEqual([s.did for s in second], [[("open", RESULT)]])
        self.assertEqual(second[0].result, b"")

    def test_no_buffer_or_one_it_can_not_use(self):
        c = Camera(buffer=0).run()
        self.refuses(c, b"NOT DONE: the camera gave no buffer; nothing was read", "alloc")
        for bad in (0x412345041, 0x412345020, 0x3FFFFF000, 0x1000, 0x500000000, 0x4FFFFF040, 0x4123450400000000):
            with self.subTest(hex(bad)):
                c = Camera(buffer=bad).run()
                self.refuses(c, b"NOT DONE: the buffer's address is not one this can use; nothing was read", "alloc", "free")
                self.assertNotIn(("open", MEM), c.did)

    def test_a_buffer_anywhere_in_the_memory_it_may_be_in(self):
        for good in (0x400000000, 0x4FFFFF000, 0x412345000, 0x412345FC0):                # the last one lies on two pages
            with self.subTest(hex(good)):
                c = Camera(buffer=good).run()
                self.reads(c, c.log)

    def test_the_memory_can_not_be_opened_or_mapped(self):
        self.refuses(Camera(mem_error=-13).run(), b"NOT DONE: /dev/mem cannot be opened (-13); nothing was read", "alloc", "free")
        for error in (-1, -22, -4095):
            self.refuses(Camera(map_error=error).run(), b"NOT DONE: the buffer cannot be mapped (%d); nothing was read" % error, "alloc", "map", "free")

    def test_a_disk_that_takes_little_at_a_time_or_runs_full(self):
        c = Camera(takes=1000).run()
        self.reads(c, c.log)
        self.assertGreater(len(c.asked("write")), 130)
        for room in (0, 1, 500, 131000):
            c = Camera(room=room).run()
            self.assertEqual(len(c.result), room)
            self.assertFalse(whole(c.result))                                           # the app sees that it is cut short

    def test_the_model_refuses_what_the_library_may_not_do(self):
        def held():
            c = Camera()
            c.held, c.mapping = c.buffer, (MAPPED, 8192)
            c.uc.mem_map(MAPPED, 8192, UC_PROT_READ)
            return c
        held().copy(0, LOG_AT, 0x412345040, PART)
        for wrong in ((1, LOG_AT, 0x412345040, PART), (0, LOG_AT - PART, 0x412345040, PART), (0, LOG_AT + LOG_BYTES, 0x412345040, PART),
                      (0, LOG_AT, 0x412346040, PART), (0, LOG_AT, 0x412345040, 2 * PART)):
            with self.assertRaises(AssertionError):
                held().copy(*wrong)
        with self.assertRaises(AssertionError):                                         # given back while it is still mapped
            held().free(0x5A0001)


class TheCamerasOwnCode(Cases):
    """The same library with the three functions of each body's own libsencore.so."""

    def setUp(self):
        if FIRMWARE_ROOT is None:
            self.skipTest("no --firmware-root: the camera's own code was not run")

    def own(self, body):
        fw = catalib.load_toml(catalib.ROOT / "cameras" / body["model"] / body["firmware"] / "firmware.toml")
        path = Path(FIRMWARE_ROOT) / fw["extracted_as"] / fw["files"]["libsencore.so"]["update_path"]
        sen = path.read_bytes()
        self.assertEqual(hashlib.sha256(sen).hexdigest(), body["files"]["libsencore.so"])
        return sen, path.with_name("libGetLog.so").read_bytes()

    def test_every_body(self):
        devices = set()
        for b in BODIES:
            version = b["version_txt"].encode()
            sen, getlog = self.own(b)
            with self.subTest(b["model"]):
                for code in ((sen, None), (sen, getlog)):                                # the two places dmm_alloc and dmm_free can come from
                    c = Camera(version=version, own_code=code).run()
                    self.reads(c, c.log)
                    self.assertEqual(c.asked("cache"), [("cache", LOG_AT + PART * k, PART, 0) for k in range(PARTS)])
                    self.assertEqual(len(c.asked("device")), PARTS)
                    devices.update(c.asked("device"))
                    c = Camera(version=version, own_code=code, buffer=0).run()
                    self.refuses(c, b"NOT DONE: the camera gave no buffer; nothing was read", "alloc")
                c = Camera(version=version, own_code=(sen, None), copy_fails={5: 1}).run()
                self.refuses(c, b"NOT DONE: the camera's copy function failed (-1) at part 5 of 32; the log was not read", "alloc", "map", *["copy"] * 5, "unmap", "free")
                c = Camera(version=version, own_code=(sen, None), log=b"\xff" * LOG_BYTES).run()
                self.refuses(c, b"NO LOG: the camera core keeps no log there (it starts with ff ff ff ff ff ff ff ff)", "alloc", "map", "copy", "unmap", "free")
        self.assertEqual(len(devices), 1, devices)
        print("the camera's own code of %d bodies was run; it opens %s" % (len(BODIES), devices.pop()[1]), file=sys.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--firmware-root")
    a, rest = ap.parse_known_args()
    FIRMWARE_ROOT = a.firmware_root
    unittest.main(argv=sys.argv[:1] + rest)
