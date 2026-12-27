# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The De-Squeeze Display menu's block in Unicorn, for any body: the card records dsqmenu.py builds from bodies/<MODEL>-<FIRMWARE>.toml, put
into a model of that camera made from its own files, and the block run in it.

The model: appFw.so at a load address of its own, page by page as the camera's loader leaves it (relocated; code and records read-only), with
the records' writes and pointers in it; the coprocessor's memory behind sen_dma_transfer (cpapp-b.bin, and the output size's word); the
kernel's calls the block makes; and stand-ins for the functions of Sony's it calls (dlsym, the text maker, the mode, Rec Frame Rate's
functions, the request for a new layout). Sony's own menu code is not run here. What the camera then makes of a choice is: the
coprocessor's own fit() and ratio() are run on the memory the block left, for every screen and picture.

The cases: every choice from every state, with the Open Gate menu's item off and in each of its sizes; the picture and the focus frames that
follow, in movie, stills and 17:9; states mixed place by place; a byte that is not the camera's own at every place that is looked at; an output
size that is neither the camera's nor the item's; a transfer that fails, is lost or goes wrong at every step, and the undo; the modes in which
a choice is refused; the ways the set-up can fail; the labels and each way they can fail; what the loader finds at a second look, before and after
the item was used; the getter's short memory; the Open Gate menu's item switched on, off and from size to size before and after a choice, with its
NTSC block's words and its PAL block's. In every case: only the places of the body file are ever changed, no area the camera saves is written, and
nothing stays open. Last, blocks that are broken on purpose (BROKEN): the cases must find each of them.

    python catalogue/features/desqueeze-menu/src/emu_dsq_block.py BODY --firmware DIR [--jobs N] [--out cases.json]

Prints one line per group (PASS / FAIL), each failed case, and a count; exits 1 when a case fails.
"""

import argparse
import concurrent.futures
import copy
import functools
import itertools
import json
import pickle
import random
import struct
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A
import unicorn.arm_const as AR

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dsqmenu as M  # noqa: E402
import ogmenu as O  # noqa: E402
import emu_block as EB  # noqa: E402  (the Open Gate menu's: the table of saved areas)

BASE = 0x5500000000                      # appFw.so's load address in the model
BLOCK, DATA, STACK, FAKE = 0x7000000000, 0x7000010000, 0x7000100000, 0x7000200000
LIBOBJ, HEAP, MAPVA, STOP = 0x7100000000, 0x7300000000, 0x7000300000, 0x7000400000
PHYS = 0x47E67B080                       # the 4 KB buffer dmm_alloc hands out, as an A7 IV had it: on a 64-byte line, not on a page
BUFFERS = (0x4FE5AA000, 0x400000000, 0x4C0001FC0, 0x4FFFFF040)    # others: as an A7S III had it, the range's first, a page's last line, the last page
NEAR = bytes((7 * i + 1) & 0xFF for i in range(4096))    # the memory round the buffer in the pages mapped: somebody else's
E_OK, E_MODE, E_ALIAS, E_BUSY, E_SETUP, E_MEM, E_UNKNOWN, E_WRITE, E_UNDO = range(9)
WORDS = ("label", "staged", "seen", "busy", "err", "gerr", "commits", "wrote", "undo_failed")
FNS = ("alloc", "free", "xfer")
MOVIE, STILLS = 3, 2                     # Sony's numbers of the two modes
N = len(M.CHOICES)
# the screens as Sony's code numbers them, with their size in dots, and the pictures
PANEL = {"4:3": (0, (1024, 768)), "3:2": (1, (720, 480)), "HDMI": (2, (1920, 1080))}
P_STILLS, P_MOVIE, P_DCI = 1, 2, 5


class Body:
    """Everything the model needs of one body: the body file, its files, and the card records built from them."""

    def __init__(self, path, firmware):
        self.body = b = M.load_body(path)
        self.files = f = M.Files(b, firmware)
        self.menu = m = M.Menu(b, f)
        self.a, self.lay = b["menu"]["appfw"], m.lay
        self.code, self.sym = M.compile_block(M.pool(b, f, m))
        self.inputs, _r = M.build(path, firmware)
        (mod,), self.guards, self.trees = self.inputs["modules"], [], []
        self.app_writes, self.slots = [], {"code": bytearray(0x3000), "data": bytearray(0x1000)}
        self.done = []                                   # (address, the bytes the loader must find there at a second look)
        where = lambda v: {"code": BLOCK, "data": DATA}[v["alloc"]] + int(v["off"], 16) if "alloc" in v else BASE + int(v["off"], 16)
        for o in mod["ops"]:
            at = int(o["addr"], 16)
            if o["op"] == "guard":
                self.guards.append((at, o["len"]))
                self.done.append((BASE + at, f.at(at, o["len"])))
            elif o["op"] == "tree":
                self.trees.append((at, o["key"], o["old"], o["new"]))
            else:
                new = bytes.fromhex(o["new"]) if o["op"] == "write" else struct.pack("<Q", where(o["new"]))
                if o.get("alloc"):
                    self.slots[o["alloc"]][at:at + len(new)] = new
                else:
                    self.app_writes.append((at, new))
                if o.get("alloc") != "code":             # nothing writes the block's code: its pages are read-only here
                    self.done.append((DATA + at if o.get("alloc") else BASE + at, new))
        self.places = M.coprocessor(b, f)
        self.lines, self.cut, _names = M.lines_of(b, f, self.places)
        self.outsize = b["coprocessor"]["outsize"]
        self.saved = EB.saved_areas(f.cp)
        self.small = b["coprocessor"]["rear"] == "4:3"
        # the Open Gate menu's sizes, rear screen words and guards, out of its own blocks in the catalogue, NTSC and PAL. A state of its item
        # is a number here: 0 Off (the camera's own size), 1.. its sizes
        self.gate = M.check_gate(b, self.places, M.open_gate_blocks(b))
        self.sizes = [M.OWN_SIZE]
        for g in self.gate.values():
            self.sizes += [s for s in g["sizes"] if s not in self.sizes]
        self.broken = []
        rel = {}
        for va, v in f.rel.items():
            rel.setdefault(va & ~0xFFF, []).append((va & 0xFFF, v))
        self.relocs, e = rel, M.catalib.Elf(f.app)
        self.loads, self.relro = e.loads, next(((p[3], p[3] + p[6]) for p in e.ph if p[0] == 0x6474E552), (0, 0))
        self.pagecache = {}

    def page(self, va):
        """(bytes, permissions) of one page of appFw.so as loaded at BASE, with the records in it."""
        if va not in self.pagecache:
            seg = next((p for p in self.loads if p[3] & ~0xFFF <= va < (p[3] + p[6] + 0xFFF) & ~0xFFF), None)
            assert seg is not None, "an address outside appFw.so: %#x" % va
            out = bytearray(0x1000)
            for i in range(0x1000):
                v = va + i
                if seg[3] <= v < seg[3] + seg[5]:
                    n = min(0x1000 - i, seg[3] + seg[5] - v)
                    out[i:i + n] = self.files.app[seg[2] + v - seg[3]:seg[2] + v - seg[3] + n]
                    break
            for o, v in self.relocs.get(va, ()):
                if o <= 0xFF8:
                    struct.pack_into("<Q", out, o, BASE + v)
            for at, new in self.app_writes:
                for i, x in enumerate(new):
                    if va <= at + i < va + 0x1000:
                        out[at + i - va] = x
            if seg is self.loads[0]:
                perm = U.UC_PROT_READ | U.UC_PROT_EXEC
            else:
                perm = U.UC_PROT_READ if self.relro[0] <= va and va + 0x1000 <= self.relro[1] + 0xFFF & ~0xFFF else U.UC_PROT_READ | U.UC_PROT_WRITE
            self.pagecache[va] = bytes(out), perm
        return self.pagecache[va]

    def break_it(self):
        """The blocks that are broken on purpose, compiled: [(what is wrong, the groups that must find it, a model like this one with it)]."""
        text = (M.HERE / "dsq.c").read_text(encoding="utf-8")
        pool = M.pool(self.body, self.files, self.menu)
        for what, changes, groups in BROKEN:
            changed = text
            for old, new in changes:
                assert changed.count(old) == 1, "broken on purpose, %s: %r is not once in dsq.c" % (what, old)
                changed = changed.replace(old, new)
            code, sym = M.compile_block(pool, changed)
            self.broken.append((what, [g for g, least in groups if len(self.sizes) >= least], bytes(code), sym))

    def with_block(self, code, sym):
        """This model with another block in it."""
        x = copy.copy(self)
        x.sym, x.slots = sym, {"code": bytearray(code) + bytes(0x3000 - len(code)), "data": self.slots["data"]}
        return x

    def state(self, movie, stills):
        """{address: byte} of the coprocessor with the movie places in one state and the stills places in another."""
        return {at + i: x for _n, _o, g, at, s in self.places for i, x in enumerate(s[stills if g else movie])}


class Cam:
    """One run's camera. cp: the coprocessor's bytes that differ from its file. gate: the Open Gate menu's item: 0 Off, else the number of the
    size it is on. fail: what goes wrong (see the uses of self.fail)."""

    def __init__(self, X, cp=None, sysmode=MOVIE, grey=0, gate=0, fail=None, words=None):
        self.X, self.fail, self.sysmode, self.grey, self.gate = X, dict(fail or {}), sysmode, grey, gate
        self.mu = mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        self.cp, self.calls, self.fds, self.maps, self.clock = {}, [], {}, {}, 5_000_000
        self.nx, self.next_id, self.pokes, self.layouts = 0, 0x01000100, 0, []
        img = bytearray(X.slots["code"])
        struct.pack_into("<QQ", img, 8, BASE, DATA)
        for at, size, data, perm in ((BLOCK, 0x3000, bytes(img), U.UC_PROT_READ | U.UC_PROT_EXEC), (DATA, 0x1000, bytes(X.slots["data"]), U.UC_PROT_READ | U.UC_PROT_WRITE),
                                     (STACK, 0x20000, b"", U.UC_PROT_READ | U.UC_PROT_WRITE), (FAKE, 0x1000, b"", U.UC_PROT_READ | U.UC_PROT_EXEC),
                                     (HEAP, 0x10000, b"", U.UC_PROT_READ | U.UC_PROT_WRITE), (STOP, 0x1000, b"", U.UC_PROT_READ | U.UC_PROT_EXEC)):
            mu.mem_map(at, size, perm)
            mu.mem_write(at, data)
        for a, v in (cp or {}).items():
            if v != self.file(a):
                self.cp[a] = v
        self.start = dict(self.cp)
        for k, v in (words or {}).items():
            mu.mem_write(DATA + 4 * WORDS.index(k), struct.pack("<I", v))
        mu.hook_add(U.UC_HOOK_MEM_UNMAPPED, lambda mu, access, va, size, value, _: self.need_page(va))
        mu.hook_add(U.UC_HOOK_INTR, self.svc)
        a = X.a
        self.fn(BASE + a["dlsym"], self.h_dlsym)
        self.fn(BASE + a["system_mode"], lambda: (mu.mem_write(HEAP, struct.pack("<I", self.sysmode)), self.ret(HEAP)))
        items = a["rec_frame_rate"]["items"]                 # item `grey` of them (1..) is the one listed, and greyed
        for c in {c for c, _v in items}:
            self.fn(BASE + c, lambda js=[j for j, x in enumerate(items) if x[0] == c]: self.ret(self.grey - 1 in js))
        for v in {v for _c, v in items}:
            self.fn(BASE + v, lambda js=[j for j, x in enumerate(items) if x[1] == v]: self.ret(self.grey - 1 in js))
        self.fn(BASE + X.menu.it["layout_request"], self.h_layout)
        for i, k in enumerate(FNS):
            self.fn(FAKE + 0x10 * i, getattr(self, "h_" + k))
        self.libs()

    # the machine
    def r(self, n):
        return self.mu.reg_read(getattr(A, "UC_ARM64_REG_X%d" % n))

    def ret(self, v):
        self.mu.reg_write(A.UC_ARM64_REG_X0, int(v) & 0xFFFFFFFFFFFFFFFF)
        self.mu.reg_write(A.UC_ARM64_REG_PC, self.r(30))

    def fn(self, at, f):
        """A function of Sony's stood in for: what a call may change is changed (the registers a callee need not keep)."""
        def h(mu, _ad, _s, _):
            f()
            for k in range(1, 18):
                mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % k), 0xDEAD0000DEAD0000 + k)
        self.mu.hook_add(U.UC_HOOK_CODE, h, begin=at, end=at)

    def need_page(self, va):
        p, self.bad_at = va & ~0xFFF, va
        if not BASE <= p < BASE + 0x100000000 or p in self.maps:
            return False
        data, perm = self.X.page(p - BASE)
        self.mu.mem_map(p, 0x1000, perm)
        self.mu.mem_write(p, data)
        self.maps[p] = "app"
        return True

    def rd(self, va, n):
        for p in range(va & ~0xFFF, va + n, 0x1000):
            self.need_page(p)
        return bytes(self.mu.mem_read(va, n))

    def second_look(self):
        """The places where the loader, looking at the camera again, does not find its record done or a guard as it was (loader/core/interp.c).
        The records for Sony's container of options are left out: this model has no container."""
        return [hex(at) for at, want in self.X.done if self.rd(at, len(want)) != want]

    def app32(self, va):
        return struct.unpack("<I", self.rd(BASE + va, 4))[0]

    def call(self, entry, *args, back=STOP):
        mu = self.mu
        for k in range(18):
            mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % k), args[k] if k < len(args) else 0xBAD00000000 + k)
        keep = {k: 0x1100 + k for k in range(19, 30)}
        for k, v in keep.items():
            mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % k), v)
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x10000)
        mu.reg_write(A.UC_ARM64_REG_X30, back)
        if back != STOP:
            self.need_page(back)
        try:
            mu.emu_start(BLOCK + self.X.sym[entry], back, count=20_000_000)
        except U.UcError as err:
            raise AssertionError("%s in %s at block +%#x, address %#x" % (err, entry, mu.reg_read(A.UC_ARM64_REG_PC) - BLOCK, getattr(self, "bad_at", 0)))
        assert mu.reg_read(A.UC_ARM64_REG_PC) == back and mu.reg_read(A.UC_ARM64_REG_SP) == STACK + 0x10000, "%s did not come back" % entry
        assert all(self.r(k) == v for k, v in keep.items()), "a callee-saved register was not kept"
        return self.r(0) & 0xFFFFFFFF

    # the coprocessor's memory
    def file(self, a):
        o = a - M.CP_BASE
        if 0 <= o < len(self.X.files.cp):
            return self.X.files.cp[o]
        if 0 <= a - self.X.outsize < 4 and "size" in self.fail:
            return self.fail["size"][a - self.X.outsize]
        if 0 <= a - self.X.outsize < 4:
            return struct.pack("<HH", *self.X.sizes[self.gate])[a - self.X.outsize]
        return (a * 7 ^ a >> 6) & 0xFF                          # the coprocessor's own data: anything

    def get(self, a):
        return self.cp.get(a, self.file(a))

    def mem(self, a, n):
        return bytes(self.get(a + i) for i in range(n))

    def set(self, a, b):
        for i, x in enumerate(b):
            if x == self.file(a + i):
                self.cp.pop(a + i, None)
            else:
                self.cp[a + i] = x

    # stand-ins
    def h_dlsym(self):
        nm = self.rd(self.r(1), 80).split(b"\0")[0].decode()
        assert self.r(0) == 0, "dlsym's handle"
        want = {"_Z9dmm_allocjPj": FAKE, "_Z8dmm_freej": FAKE + 0x10, "sen_dma_transfer": FAKE + 0x20,
                "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv": LIBOBJ + self.X.body["menu"]["libobj"]["inst"]}
        self.ret(0 if nm in self.fail.get("no_symbol", ()) else want[nm])

    def h_layout(self):
        self.layouts.append((self.r(1) - self.r(0), self.rd(self.r(0), 64), not self.fds and MAPVA not in self.maps))
        self.ret(0)

    def h_alloc(self):
        assert self.r(0) & 0xFFFFFFFF == 4096
        self.calls.append(("alloc",))
        self.mu.mem_write(self.r(1), struct.pack("<I", 0 if self.fail.get("alloc") == "none" else 0x77))
        self.phys = {"none": 0, "odd": PHYS + 0x20, "far": 0x10000}.get(self.fail.get("alloc"), self.fail.get("phys", PHYS))
        self.ret(self.phys)

    def h_free(self):
        assert self.r(0) & 0xFFFFFFFF == 0x77 and MAPVA not in self.maps, "the buffer is given back while it is mapped"
        self.calls.append(("free",))
        self.ret(0)

    def h_xfer(self):
        d, src, dst, n = self.r(0) & 0xFFFFFFFF, self.r(1), self.r(2), self.r(3) & 0xFFFFFFFF
        cp, buf = (src, dst) if d == 0 else (dst, src)
        assert d in (0, 1) and buf == self.phys and n == 64 and cp % 64 == 0, "a transfer that is not one whole line"
        at_buf = MAPVA + (self.phys & 0xFFF)
        k, self.nx = self.nx, self.nx + 1
        self.calls.append(("read" if d == 0 else "write", cp))
        at, how, once = self.fail.get("xfer", (None, None, True))
        hit = at is not None and (k == at if once else k >= at)
        if hit and how == "error":
            return self.ret(1)
        if hit and how == "lost":
            return self.ret(0)
        if d == 0:
            self.mu.mem_write(at_buf, self.mem(cp, 64))
            return self.ret(0)
        assert not any(lo < cp + 64 and cp < hi for lo, hi in self.X.saved), "a write into an area the camera saves"
        line, ours = bytearray(self.mu.mem_read(at_buf, 64)), set(self.X.state(0, 0))
        assert all(line[i] == self.get(cp + i) for i in range(64) if cp + i not in ours), "a byte that is not one of our places is changed"
        if hit and how == "wrong":
            line[next(i for i in range(64) if cp + i in ours)] ^= 0x40
        self.set(cp, bytes(line))
        self.ret(0)

    def libs(self):
        """The text library's pages the block looks at."""
        lo, so = self.X.body["menu"]["libobj"], self.X.files.data["libObj.so"]
        for at, n in ((lo["inst"], 28), (lo["mktext"], 32), (lo["impl"], 8)):
            for p in range((LIBOBJ + at) & ~0xFFF, LIBOBJ + at + n, 0x1000):
                if p not in self.maps:
                    self.mu.mem_map(p, 0x1000)
                    self.maps[p] = "lib"
            self.mu.mem_write(LIBOBJ + at, so[at:at + n])
        if self.fail.get("lib_code"):
            self.mu.mem_write(LIBOBJ + lo[self.fail["lib_code"]] + 12, b"\0\0\0\0")
        self.lib_ready()
        self.fn(LIBOBJ + lo["mktext"], self.h_mktext)

    def lib_ready(self):
        impl = HEAP + 0x1000
        self.mu.mem_write(LIBOBJ + self.X.body["menu"]["libobj"]["impl"], struct.pack("<Q", 0 if self.fail.get("lib_impl") else impl))
        self.mu.mem_write(impl + 0x20, struct.pack("<Q", 0 if self.fail.get("lib_table") else HEAP + 0x2000))

    def h_mktext(self):
        t = self.rd(self.r(1), 40).split(b"\0")[0].decode()
        self.calls.append(("text", t))
        if self.fail.get("mktext") == t:
            return self.ret(0xFFFFFFFF)
        assert self.r(0) == HEAP + 0x2000 and DATA <= self.r(2) < DATA + M.ROWS_AT
        self.mu.mem_write(self.r(2), struct.pack("<QQ", 0x64000010, 0x64000000))
        self.next_id += 1
        self.ret(self.next_id - 1)

    def svc(self, mu, _intno, _):
        n, out = self.r(8), None
        if n == 56:
            path = self.rd(self.r(1), 24).split(b"\0")[0].decode()
            assert self.r(0) & 0xFFFFFFFF == 0xFFFFFF9C and path in ("/dev/mem", "/proc/self/mem"), path
            assert self.r(2) == (0x101002 if path == "/dev/mem" else 2), "the flags of %s" % path
            self.calls.append(("open", path))
            if self.fail.get("open") == path:
                out = -13
            else:
                out = 10 + len(self.calls)
                self.fds[out] = path
        elif n == 57:
            self.fds.pop(self.r(0))
            out = 0
        elif n == 113:
            assert self.r(0) == 7
            out = -22 if self.fail.get("clock") else 0
            if not out:
                mu.mem_write(self.r(1), struct.pack("<QQ", self.clock // 1000, self.clock % 1000 * 1_000_000))
        elif n == 222:
            assert [self.r(k) for k in (0, 1, 2, 3, 5)] == [0, 4096, 3, 1, self.phys & ~0xFFF] and self.fds[self.r(4)] == "/dev/mem", "the buffer's mapping"
            if self.fail.get("mmap"):
                out = -12
            else:
                mu.mem_map(MAPVA, 0x1000)
                mu.mem_write(MAPVA, NEAR)
                self.maps[MAPVA] = "buffer"
                out = MAPVA
        elif n == 215:
            assert self.r(0) == MAPVA and self.r(1) == 4096 and self.maps.pop(MAPVA)
            lead, page = self.phys & 0xFFF, bytes(mu.mem_read(MAPVA, 0x1000))
            assert page[:lead] + page[lead + 64:] == NEAR[:lead] + NEAR[lead + 64:], "memory beside the buffer's line was changed"
            mu.mem_unmap(MAPVA, 0x1000)
            out = 0
        elif n == 68:
            fd, buf, cnt, off = (self.r(k) for k in range(4))
            assert self.fds[fd] == "/proc/self/mem" and cnt == 4 and off - BASE in {x["row"] + o for x in self.X_labels() for o in (self.X.lay["text_at"], self.X.lay["help_at"])}, "a write outside the labels' rows"
            k, self.pokes = self.pokes, self.pokes + 1
            self.calls.append(("poke", off - BASE, cnt))
            how = self.fail.get("poke")
            if how and how[0] == k:
                out = 0 if how[1] == "refused" else cnt
            else:
                self.need_page(off)
                mu.mem_write(off, self.rd(buf, cnt))
                out = cnt
        else:
            raise AssertionError("unexpected system call %d" % n)
        mu.reg_write(A.UC_ARM64_REG_X0, out & 0xFFFFFFFFFFFFFFFF)

    def X_labels(self):
        return [{"k": k, "row": self.X.menu.rows[k], "text": M.CHOICES[k][0]} for k in range(N) if self.X.menu.text(k) is None]

    # what a run left
    def d(self):
        return dict(zip(WORDS, struct.unpack("<%dI" % len(WORDS), self.mu.mem_read(DATA, 4 * len(WORDS)))))

    def n(self, *kinds):
        return sum(1 for c in self.calls if c[0] in kinds)

    def released(self):
        given = 0 if self.fail.get("alloc") == "none" else self.n("alloc")
        return not self.fds and MAPVA not in self.maps and given == self.n("free") and not self.d()["busy"]

    def holds(self, movie, stills):
        """Is every place in this state, and every other byte as at the start?"""
        want = self.X.state(movie, stills)
        return all(self.get(a) == x for a, x in want.items()) and all(self.start.get(a, self.file(a)) == self.get(a) for a in set(self.cp) | set(self.start) if a not in want)

    def shown(self, later=2000):
        """What the item shows in each mode, asked `later` ms after anything before."""
        out, mode = [], self.sysmode
        for m in (MOVIE, STILLS):
            self.sysmode, self.clock = m, self.clock + later
            out.append(self.call("dsq_get"))
        self.sysmode = mode
        return out

    # the coprocessor's own two functions on its memory as it is now
    def thumb(self, fn, regs, stack=b""):
        mu, lo = U.Uc(U.UC_ARCH_ARM, U.UC_MODE_THUMB), fn & ~0xFFF
        mu.mem_map(lo, 0x2000)
        mu.mem_write(lo, self.mem(lo, 0x2000))
        mu.mem_map(0x7F000000, 0x10000)
        mu.mem_map(0x7E000000, 0x1000)
        mu.mem_write(0x7F004000, stack)
        for r, v in regs + [(AR.UC_ARM_REG_SP, 0x7F004000), (AR.UC_ARM_REG_LR, 0x7E000001)]:
            mu.reg_write(r, v & 0xFFFFFFFF)
        mu.emu_start(fn | 1, 0x7E000000, count=2000)
        assert mu.reg_read(AR.UC_ARM_REG_PC) & ~1 == 0x7E000000, "Sony's function did not come back"
        return mu

    def picture(self, panel, picture):
        """(fit, (x, y, width, height)) in dots, as the camera's code works it out."""
        no, (w, h) = PANEL[panel]
        c, R = self.X.body["coprocessor"], (AR.UC_ARM_REG_R0, AR.UC_ARM_REG_R1, AR.UC_ARM_REG_R2, AR.UC_ARM_REG_R3)
        fit = self.thumb(c["fit"], list(zip(R, (no, picture)))).reg_read(R[0])
        mu = self.thumb(c["ratio"], list(zip(R, (0, h << 16 | w, no, picture))), struct.pack("<III", fit, 0, 0x7F008000))
        return fit, struct.unpack("<4H", mu.mem_read(0x7F008000, 8))

    def frames(self, screen, p):
        c = self.X.body["coprocessor"]
        return {struct.unpack("<4H", self.mem(t + 8 * (c["shapes"] * M.SCREENS.index(screen) + p), 8)) for t in c["frames"]}


# ---------------------------------------------------------------- the cases

# A block that is wrong in one place: what is wrong, the change of dsq.c that makes it so, and the groups whose cases must find it (each with
# the number of output sizes a body must have for it, the camera's own counted: the A7CR has two, the others three)
LOOKED_UP = "    while (gate < NSIZE && SIZES[gate] != size) gate++;\n    if (gate == NSIZE) return E_UNKNOWN;\n"
BROKEN = (
    ("knows 3840 x 2560 alone and takes every other size for the camera's own", [(LOOKED_UP, "    gate = size == SIZES[1];\n")],
     (("sizes", 2), ("open gate", 3), ("choices", 3))),
    ("does not know the last of the item's sizes, which leaves 3840 x 2560 alone or none", [(LOOKED_UP, LOOKED_UP.replace("NSIZE", "NSIZE - 1u"))],
     (("open gate", 2), ("choices", 2))),
    ("does not ask for the output size: Off is always the camera's own", [("gate != 0]", "0]")], (("open gate", 2), ("choices", 2), ("pictures", 2))),
    ("asks for the output size and writes before it judges it", [("    if (gate == NSIZE) return E_UNKNOWN;\n", "    if (gate == NSIZE) { put(io, 0, was[0]); return E_UNKNOWN; }\n")], (("sizes", 2),)),
    ("does not mind the rest of a line", [("if ((LINES[i].keep >> b & 1) && was[i][b] != LINES[i].b[b]) return E_UNKNOWN;", "")], (("strange", 2),)),
    ("does not mind a place in nobody's state", [("if (!fits(was[q->line], q)) return E_UNKNOWN;", "if (!fits(was[q->line], q)) d->pad[0]++;")], (("strange", 2),)),
    ("does not compare what it wrote", [("if (back) bad |= io->buf[k] ^ img[k];", "if (back) continue;")], (("faults", 2),)),
    ("leaves a choice half-way when a write fails", [("if (done >> i & 1) bad |= put(io, i, was[i]);", "if (done >> i & 1) d->pad[0]++;")], (("faults", 2),)),
    ("writes in the same order toward Off", [("u32 i = k ? j : NLINE - 1u - j, diff = 0;", "u32 i = j, diff = 0;")], (("choices", 2),)),
    ("asks for no new layout", [("if (d->wrote != before) {", "if (d->wrote < before) {")], (("choices", 2),)),
    ("writes the numbers of 2:1 for 2.25:1", [("MOVIE[k ? k + 1u", "MOVIE[k ? (k == 2u ? 2u : k + 1u)")], (("pictures", 2), ("choices", 2))),
    ("keeps the buffer", [("if (handle) dfree(handle);", "")], (("choices", 2), ("setup", 2))),
    ("takes a choice at any time", [("blocked() ? E_MODE : work(CHOICE, &k)", "blocked() > 1u ? E_MODE : work(CHOICE, &k)")], (("modes", 2),)),
    ("is in My Menu's list", [("return label() && from != appfw() + MYMENU_RET;", "return label() | (from == 0);")], (("labels", 2),)),
    ("keeps its last answer for a minute", [("#define KEEP_MS 1000u", "#define KEEP_MS 60000u")], (("getter", 2),)),
)
GROUPS = {"choices": 5, "pictures": 2, "mixtures": 2, "strange": 3, "sizes": 1, "faults": 8, "modes": 1, "setup": 1, "labels": 1, "getter": 1, "open gate": 2,
          "broken on purpose": len(BROKEN)}                         # in how many parts
ROWS_OF = lambda X: X.menu.it["rows"]
STARTS = [(0, 0), (1, 0)] + [(k + 1, k) for k in range(1, N)]       # (movie state, stills state): the camera's, the Open Gate menu's, the choices


def choose(e, k):
    """As Sony's menu does it: the row's value is set, asked for, then the row's option number confirmed."""
    e.call("dsq_set", k)
    if e.call("dsq_get") != k:
        raise AssertionError("a browsed value is not shown")
    return e.call("dsq_commit", ROWS_OF(e.X)[k])


def target(k, gate):
    return (k + 1 if k else int(gate > 0)), k


def named(X, gate):
    return "%d x %d" % X.sizes[gate] if gate else "off"


def writes_for(X, a, b):
    """The lines that differ between two states, in the order the block must write them on the way to b."""
    diff = {ad & ~63 for ad, x in X.state(*a).items() if x != X.state(*b)[ad]}
    order = [ln for ln, _b, _keep in X.lines if ln in diff]
    return order if b[1] else order[::-1]


def written(e):
    return [c[1] for c in e.calls if c[0] == "write"]


def quiet(e):
    """One zero request for a layout, after everything was given back."""
    return e.layouts == [(48, bytes(64), True)]


def cases(X, group, part=0, parts=1):
    """[(label, ok)] of one part of a group."""
    out = []
    case = lambda label, ok: out.append((label, bool(ok)))
    if group == "choices":
        gates = range(len(X.sizes))
        for i, (start, gate, mode, k) in enumerate(itertools.product(STARTS, gates, (MOVIE, STILLS), range(N))):
            if i % parts != part:
                continue
            e = Cam(X, X.state(*start), mode, gate=gate)
            r, d, want = choose(e, k), e.d(), target(k, gate)
            lines = writes_for(X, start, want)
            case("from %s, Open Gate %s, mode %d: %s" % (start, named(X, gate), mode, M.CHOICES[k][0]),
                 r == 1 and d["err"] == E_OK and e.holds(*want) and written(e) == lines and d["wrote"] == len(lines) and (quiet(e) if lines else not e.layouts)
                 and e.shown() == [k, k] and e.released() and not d["staged"])
        if part == 0:
            for bad in (0, min(ROWS_OF(X)) - 1, max(ROWS_OF(X)) + 1, 0xFFFFFFFF):
                e = Cam(X)
                case("a number that is not one of our rows (%#x)" % bad, e.call("dsq_commit", bad) == 0 and e.d()["err"] == E_ALIAS and not e.n("alloc", "read", "write", "open"))
            e = Cam(X)
            e.call("dsq_set", N)
            case("a browsed value that is no row's is not taken", e.d()["staged"] == 0)
            rng = random.Random(1)
            e, now = Cam(X), (0, 0)
            for i in range(60):                              # one camera, choice after choice, the output size changing between
                k, e.gate = rng.randrange(N), rng.choice(gates)
                if not k and rng.random() < 0.5:
                    k = rng.randrange(N)
                e.layouts, r = [], choose(e, k)
                now = target(k, e.gate)
                case("choice %d of a chain: %s" % (i, M.CHOICES[k][0]), r == 1 and e.holds(*now) and e.released())
            e.gate = 0
            case("Off at the end of a chain leaves the camera's own bytes, all of them", choose(e, 0) == 1 and not e.cp)
    elif group == "pictures":
        pictures(X, case, range(N)[part::parts])
    elif group == "mixtures":                                 # a choice that was cut off half-way: every place in any known state
        rng = random.Random(100 + part)
        for i in range(120):
            cp = {}
            for _n, _o, _g, at, s in X.places:
                cp.update((at + j, x) for j, x in enumerate(rng.choice(s)))
            k, gate = rng.randrange(N), rng.randrange(len(X.sizes))
            e = Cam(X, cp, rng.choice((MOVIE, STILLS)), gate=gate)
            case("mixture %d: %s puts all places right" % (i, M.CHOICES[k][0]), choose(e, k) == 1 and e.holds(*target(k, gate)) and e.shown() == [k, k] and e.released())
    elif group == "strange":
        ours, i = X.state(0, 0), 0
        for ln, _b, keep in X.lines:
            for o in range(64):
                i += 1
                if i % parts != part:
                    continue
                a, judged = ln + o, o in keep or ln + o in ours
                e = Cam(X)
                v = e.get(a) ^ 0x10
                while a in ours and any(s[t][a - at] == v for _n, _o2, _g, at, s in X.places if at <= a < at + len(s[0]) for t in range(len(s))):
                    v = v + 1 & 0xFF
                e.cp[a] = e.start[a] = v
                r, d = e.call("dsq_commit", ROWS_OF(X)[3]), e.d()
                if judged:
                    case("another byte at %#x: nothing is written" % a, r == 0 and d["err"] == E_UNKNOWN and not written(e) and e.cp == e.start and e.released() and not e.layouts)
                else:
                    case("data beside a table, %#x, is kept as it is" % a, r == 1 and e.holds(4, 3) and e.get(a) == v)
    elif group == "sizes":                                    # a word that is neither the camera's own output size nor one of the item's
        known = [struct.pack("<HH", *s) for s in X.sizes]
        words = {bytes(x ^ (b >> 3 == j) << (b & 7) for j, x in enumerate(w)) for w in known for b in range(32)}                   # one bit off
        words |= {struct.pack("<HH", *s) for w, h in {(0, 0), (1920, 1080), (3840, 2560), (4224, 2816), (4672, 3120), (5120, 3416), (5760, 3840), (6192, 4128), *X.sizes} for s in ((w, h), (h, w))}
        words |= {struct.pack("<HH", a[0], b[1]) for a in X.sizes for b in X.sizes}                                         # one's width with another's height
        for w in sorted(words - set(known)):
            for start, k in (((4, 3), 0), ((1, 0), 0), ((0, 0), 2), ((6, 5), 7)):
                e = Cam(X, X.state(*start), gate=len(X.sizes) - 1)
                e.set(X.outsize, w)
                e.start = dict(e.cp)
                r, d = choose(e, k), e.d()
                case("the output size is %d x %d, %s from %s: refused, nothing written" % (*struct.unpack("<HH", w), M.CHOICES[k][0], start),
                     r == 0 and d["err"] == E_UNKNOWN and not written(e) and e.cp == e.start and e.released() and not e.layouts and e.shown() == [start[1]] * 2)
        for gate, k in itertools.product(range(len(X.sizes)), range(N)):
            e = Cam(X, X.state(4, 3), gate=gate)
            e.fail["size"] = b"\1\2\3\4"
            a = choose(e, k), e.d()["err"], e.holds(4, 3)
            e.fail = {}
            case("  and once it is %s again: %s" % (named(X, gate) if gate else "the camera's own", M.CHOICES[k][0]), a == (0, E_UNKNOWN, True) and choose(e, k) == 1 and e.holds(*target(k, gate)))
    elif group == "faults":
        jobs = list(itertools.product(((0, 0), (1, 0), (4, 3), (7, 6)), (0, 3, 6)))
        for start, k in jobs[part::parts]:
            for gate in range(len(X.sizes)):
                want = target(k, gate)
                e = Cam(X, X.state(*start), gate=gate)
                e.call("dsq_commit", ROWS_OF(X)[k])
                total, looks = e.nx, len(X.lines) + 1
                kinds = [c[0] for c in e.calls if c[0] in ("read", "write")]
                for how in ("error", "lost", "wrong"):
                    for at in range(total):
                        if how == "wrong" and kinds[at] == "read":
                            continue
                        c = Cam(X, X.state(*start), gate=gate, fail={"xfer": (at, how, True)})
                        r, d = c.call("dsq_commit", ROWS_OF(X)[k]), None
                        d = c.d()
                        ok = r == 0 and c.holds(*start) and c.released() and not d["undo_failed"]
                        ok = ok and (d["err"] == E_MEM and not written(c) and not c.layouts if at < looks else d["err"] == E_WRITE and quiet(c))
                        c.fail = {}
                        ok = ok and c.shown() == [start[1]] * 2
                        case("from %s to %s: transfer %d %s once: as before" % (start, want, at, how), ok)
                for at in range(looks, total):               # nothing gets through any more: said so
                    c = Cam(X, X.state(*start), gate=gate, fail={"xfer": (at, "error", False)})
                    r, d = c.call("dsq_commit", ROWS_OF(X)[k]), c.d()
                    ok = r == 0 and d["err"] == E_UNDO and d["undo_failed"] and c.released()
                    c.fail = {}
                    case("from %s to %s: no transfer from %d on; the next choice puts it right" % (start, want, at), ok and choose(c, k) == 1 and c.holds(*want))
    elif group == "modes":
        for mode, g in itertools.product(range(9), range(len(X.a["rec_frame_rate"]["items"]) + 1)):
            e = Cam(X, sysmode=mode, grey=g)
            r, d = choose(e, 2), e.d()
            ok = mode == STILLS or mode == MOVIE and not g
            case("mode %d, Rec Frame Rate item %d greyed: a choice is %s" % (mode, g, "taken" if ok else "refused"),
                 r == ok and d["err"] == (E_OK if ok else E_MODE) and (e.holds(3, 2) if ok else e.holds(0, 0) and not e.n("alloc", "read", "write", "open") and not e.layouts))
        for mode in range(9):
            e = Cam(X, X.state(6, 5), sysmode=mode)
            case("mode %d: the item shows the choice" % mode, e.call("dsq_get") == 5 and e.call("dsq_zero") == 0 and e.call("dsq_one") == 1 and e.released())
    elif group == "setup":
        for text, fail in [("no " + s, {"no_symbol": (s,)}) for s in ("_Z9dmm_allocjPj", "_Z8dmm_freej", "sen_dma_transfer")] + \
                [("no buffer", {"alloc": "none"}), ("a buffer that is not on a line", {"alloc": "odd"}), ("a buffer outside the range", {"alloc": "far"}),
                 ("/dev/mem refused", {"open": "/dev/mem"}), ("the mapping refused", {"mmap": 1})]:
            e = Cam(X, X.state(3, 2), fail=fail)
            r, d = choose(e, 4), e.d()
            case("%s: the choice is refused, nothing read or written, all given back" % text,
                 r == 0 and d["err"] == E_SETUP and e.n("read", "write") == 0 and e.released() and e.holds(3, 2) and not e.layouts)
            e.clock += 5000
            case("  and the item shows Off, which it can not know better", e.call("dsq_get") == 0 and e.d()["gerr"] == E_SETUP and e.released())
        for at in BUFFERS:                                       # wherever in a page the buffer begins
            e = Cam(X, X.state(3, 2), fail={"phys": at})
            r, d = choose(e, 4), e.d()
            case("the buffer at %#x: the choice is taken" % at, r == 1 and d["err"] == E_OK and e.holds(*target(4, None)) and e.released())
        for entry in ("dsq_get", "dsq_commit"):
            e = Cam(X, X.state(3, 2), words={"busy": 1})
            r = e.call(entry, *([ROWS_OF(X)[1]] if entry == "dsq_commit" else []))
            case("%s while another caller is at work: nothing done" % entry, r == 0 and E_BUSY in (e.d()["err"], e.d()["gerr"]) and not e.n("alloc", "read", "write", "open") and e.holds(3, 2))
    elif group == "labels":
        labels(X, case)
    elif group == "getter":
        getter(X, case)
    elif group == "open gate":
        for fam in list(X.gate)[part::parts]:
            open_gate(X, fam, case)
    elif group == "broken on purpose":
        for what, groups, code, sym in X.broken[part::parts]:
            for g in groups:
                try:
                    got = cases(X.with_block(code, sym), g, 0, GROUPS[g])
                    n = sum(1 for _label, ok in got if not ok)
                    case("a block that %s: %d of %d cases of \"%s\" find it" % (what, n, len(got), g), n)
                except (AssertionError, U.UcError) as err:
                    case("a block that %s: \"%s\" stops it (%s)" % (what, g, str(err)[:60]), True)
            case("a block that %s: looked for in %s" % (what, " and ".join(groups)), groups)
    return out


def pictures(X, case, choices):
    """The camera's own fit() and ratio() on the memory each choice left: the preview has the choice's shape on each screen, centred, as large as
    fits; the focus frames' table says the same place; and what a choice is not for stays the camera's."""
    rear, stock, dci = "4:3" if X.small else "3:2", Cam(X), X.body["coprocessor"].get("dci")
    shaped = lambda box, n, d: abs(box[3] - Fraction(box[2] * n, d)) <= 3
    for k, gate in itertools.product(choices, range(len(X.sizes))):
        name, ratio = M.CHOICES[k]
        e = Cam(X, gate=gate)
        assert choose(e, k) == 1
        what = [("movie", P_MOVIE, M.P169, ("rear", "finder")), ("stills", P_STILLS, M.P32, ("finder",) if X.small else ("rear", "finder"))]
        what += [("17:9 movie", P_DCI, M.P179, ("rear", "finder"))] if dci else []
        for text, pic, entry, screens in what:
            for s in screens:
                panel, row = ("4:3" if s == "finder" else rear), ("finder" if s == "finder" else "rear " + rear)
                fit, box = e.picture(panel, pic)
                w, h = PANEL[panel][1]
                units = tuple(round(Fraction(v) * m / z) for v, m, z in zip(box, (640, 480, 640, 480), (w, h, w, h)))
                fr = e.frames(row, entry)
                if ratio:
                    n, d = ratio
                    full = Fraction(w * n, d) <= h
                    ok = fit == (M.WIDE if full else M.HIGH) and (box[2] == w if full else box[3] == h) and shaped(box, n, d)
                    case("%s, %s on the %s (Open Gate %s): %d x %d of %d x %d" % (name, text, s, named(X, gate), box[2], box[3], w, h),
                         ok and abs(2 * box[0] + box[2] - w) <= 3 and abs(2 * box[1] + box[3] - h) <= 3)
                    case("  its focus frames lie in the same place: %s, picture %s" % (sorted(fr), units),
                         len(fr) == 1 and all(abs(x - y) <= 2 for x, y in zip(next(iter(fr)), units)))
                elif text != "movie" or not gate or (s == "finder" and not X.small):
                    case("Off, %s on the %s: the camera's own picture and frames" % (text, s), (fit, box) == stock.picture(panel, pic) and fr == stock.frames(row, entry))
                else:                                    # the whole of a 3:2 screen; on a 4:3 one a 3:2 picture
                    case("Off with the Open Gate item at %s, movie on the %s: that item's 3:2 preview, %d x %d" % (named(X, gate), s, box[2], box[3]),
                         (fit == M.WIDE and box[2] == w and shaped(box, 2, 3) if X.small else (fit, box) == (M.FILL, (0, 0, w, h)))
                         and fr == {M.FRAMES["finder" if X.small else row][M.P32]})
        case("%s: movies over HDMI are as the camera has them" % name, e.picture("HDMI", P_MOVIE) == stock.picture("HDMI", P_MOVIE))
        case("%s: stills over HDMI %s" % (name, "have the shape" if ratio else "are as the camera has them"),
             shaped(e.picture("HDMI", P_STILLS)[1], *ratio) if ratio else e.picture("HDMI", P_STILLS) == stock.picture("HDMI", P_STILLS))


def labels(X, case):
    lay, own = X.lay, [x["text"] for x in Cam(X).X_labels()]
    mine = lambda e: [(e.app32(x["row"] + lay["text_at"]), e.app32(x["row"] + lay["help_at"])) for x in e.X_labels()]
    listed = lambda e, k: tuple(struct.unpack("<I", e.rd(DATA + M.ROWS_AT + lay["row_bytes"] * k + o, 4))[0] for o in (lay["text_at"], lay["help_at"]))
    stock = mine(Cam(X))
    e = Cam(X)
    r = e.call("dsq_vis")
    ids = [(0x01000100 + i,) * 2 for i in range(len(own))]
    case("the first question makes the labels %s, in the rows and in the list, and the item is there" % ", ".join(own),
         r == 1 and [c[1] for c in e.calls if c[0] == "text"] == own and mine(e) == ids and [listed(e, x["k"]) for x in e.X_labels()] == ids and e.d()["label"] == 1 and e.released())
    case("until then the list holds no texts for those rows", {listed(Cam(X), x["k"]) for x in e.X_labels()} == {(0, 0)})
    n = len(e.calls)
    case("the next ones make nothing", all(e.call("dsq_vis") == 1 for _ in range(3)) and len(e.calls) == n)
    case("a second look of the loader finds all %d places as it left them, the item not used yet" % len(X.done), Cam(X).second_look() == [])
    for mode in (MOVIE, STILLS):
        e = Cam(X, sysmode=mode)
        used = [e.call("dsq_vis")] + [(e.call("dsq_set", k), e.call("dsq_get"), e.call("dsq_commit", X.menu.it["rows"][k]), e.d()["err"])[1::2] for k in range(N)]
        case("  and so it does after the item was listed and every choice made, in %s" % ("movie" if mode == MOVIE else "stills"),
             used == [1] + [(k, E_OK) for k in range(N)] and e.second_look() == [])
    case("the rest of the list is as the loader wrote it", all(listed(e, k) == X.menu.text(k) for k in range(N) if X.menu.text(k)))
    case("the list for My Menu does not get the item", e.call("dsq_vis", back=BASE + X.menu.it["mymenu_return"]) == 0 and e.d()["label"] == 1)
    e = Cam(X)
    case("  not even when that is the first question", e.call("dsq_vis", back=BASE + X.menu.it["mymenu_return"]) == 0 and e.call("dsq_vis") == 1)
    e = Cam(X, words={"label": 9})
    case("a second caller while the first makes them: not there yet, nothing done", e.call("dsq_vis") == 0 and not e.calls)
    for text, fail in (("no resource manager yet", {"lib_impl": 1}), ("no text table yet", {"lib_table": 1})):
        e = Cam(X, fail=fail)
        a = e.call("dsq_vis"), e.d()["label"], mine(e) == stock
        e.fail = {}
        e.lib_ready()
        case("%s: not listed, and made at a later question" % text, a == (0, 0, True) and e.call("dsq_vis") == 1 and mine(e) == ids)
    for text, code, fail in (("the resource manager is not found", 2, {"no_symbol": ("_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv",)}),
                             ("the resource manager's code is not the file's", 2, {"lib_code": "inst"}), ("the text maker's code is not the file's", 2, {"lib_code": "mktext"}),
                             *[("no text record for %r" % t, 3, {"mktext": t}) for t in own], ("/proc/self/mem refused", 11, {"open": "/proc/self/mem"}),
                             *[("write %d into the rows is %s" % (k, how), 12, {"poke": (k, how)}) for k in range(2 * len(own)) for how in ("refused", "lost")]):
        e = Cam(X, fail=fail)
        r = e.call("dsq_vis")
        case("%s: not listed (%d), the rows as they were" % (text, code), r == 0 and e.d()["label"] == code and mine(e) == stock and e.released())
        n = len(e.calls)
        case("  and it is not tried again", e.call("dsq_vis") == 0 and len(e.calls) == n)
    for x in Cam(X).X_labels():
        for o in (lay["text_at"], lay["help_at"]):
            e = Cam(X)
            e.need_page(BASE + x["row"] + o)
            e.mu.mem_write(BASE + x["row"] + o, struct.pack("<I", 0x1234))
            case("row %s +%#x is not as the file has it: not listed (4), nothing written" % (x["text"], o), e.call("dsq_vis") == 0 and e.d()["label"] == 4 and not e.n("poke", "text"))


def getter(X, case):
    for k in range(N):
        for mode in (MOVIE, STILLS):
            e = Cam(X, X.state(*target(k, 0)), mode)
            a = [e.call("dsq_get"), e.nx, e.call("dsq_get"), e.nx]
            e.clock += 999
            a += [e.call("dsq_get"), e.nx]
            e.clock += 1
            a += [e.call("dsq_get"), e.nx]
            case("%s in mode %d: read once, kept for a second, then read again" % (M.CHOICES[k][0], mode), a == [k, 1, k, 1, k, 1, k, 2] and e.released() and not written(e))
    for gate in range(1, len(X.sizes)):
        case("the Open Gate item's own preview at %s shows as Off" % named(X, gate), Cam(X, X.state(1, 0), gate=gate).shown() == [0, 0])
    e = Cam(X, X.state(5, 4))
    e.call("dsq_get")
    e.set(0, b"")
    e.cp = {}
    before = e.call("dsq_get")
    e.clock += 1000
    case("after the power switch the item shows Off within a second", before == 4 and e.call("dsq_get") == 0)
    e = Cam(X, X.state(5, 4), fail={"clock": 1})
    case("no clock: the camera is read each time", [e.call("dsq_get"), e.nx, e.call("dsq_get"), e.nx] == [4, 1, 4, 2])
    e = Cam(X, X.state(5, 4))
    e.call("dsq_get")
    e.clock -= 60_000
    case("the clock went back: the camera is read", e.call("dsq_get") == 4 and e.nx == 2)
    e = Cam(X)
    e.call("dsq_get")
    choose(e, 7)
    case("a choice does not wait for the kept answer to grow old", e.call("dsq_get") == 7)
    e = Cam(X, X.state(3, 2))
    e.call("dsq_set", 6)
    a = e.call("dsq_get")
    e.call("dsq_vis")
    case("a value browsed to and not confirmed is gone when the list is built again", a == 6 and e.call("dsq_get") == 2 and not written(e))
    for mode in (MOVIE, STILLS):
        for how in ("error", "lost"):
            e = Cam(X, X.state(3, 2), mode, fail={"xfer": (0, how, True)})
            a = e.call("dsq_get"), e.d()["gerr"], e.d()["seen"]
            case("a read in mode %d that is %s: Off is shown, not kept, and the next answer is read" % (mode, how), a == (0, E_MEM, 0) and e.call("dsq_get") == 2)
    for g, mode in ((0, MOVIE), (1, STILLS)):
        name, _o, _g, at, _s = next(p for p in X.places if p[0] == ("SK" if g else "B"))
        e = Cam(X, sysmode=mode)
        e.cp[at + 2] = 0x77
        case("%s holds another fraction: Off is shown, nothing is changed" % name, e.call("dsq_get") == 0 and e.d()["gerr"] == E_UNKNOWN and not written(e))


def set_gate(e, fam, gate):
    """The Open Gate menu's item is set to one of its sizes, or to Off (0), as far as our block meets it: the output size's word, then the
    item's rear screen step as its menu.c has it (screen_to), with the words and guards of its own block for this video system. 0 left alone, 1
    written, 2 already right, 3 a guard is not as in the file."""
    e.gate, g = gate, e.X.gate[fam]
    st, fl = ([e.mem(w[0], 4) for w in g["screen"]] == [w[k] for w in g["screen"]] for k in (1, 2))
    if fl if gate else st:
        return 2
    if not (st if gate else fl):
        return 0
    if any(e.mem(a, len(b)) != b for a, b in g["guards"]):
        return 3
    for a, s, f in g["screen"]:
        e.set(a, f if gate else s)
    return 1


def open_gate(X, fam, case):
    """Our choices beside the Open Gate menu's item, in both orders, with the sizes and the words of its block for one video system."""
    g, tv = X.gate[fam], fam.upper()
    sizes = [X.sizes.index(s) for s in g["sizes"]]
    tall = [s for s in X.body["menu"]["families"][fam]["states"][1:] if s.get("shape") != "16:9"]       # one with Sony's own picture is as Off to our block
    case("%s: the item has %s, and every state of it with a 3:2 picture an output size of its own" % (tv, ", ".join(named(X, s) for s in sizes)),
         len(set(sizes)) == len(sizes) == len(tall) and 0 not in sizes)
    case("%s: its %d words for the rear screen are our state 1, its %d guards are the file's" % (tv, len(g["screen"]), len(g["guards"])),
         all(Cam(X, X.state(1, 0)).mem(a, 4) == f and Cam(X).mem(a, 4) == s for a, s, f in g["screen"]) and all(Cam(X).mem(a, len(b)) == b for a, b in g["guards"])
         and {a + i for a, _s, _f in g["screen"] for i in range(4)} >= {a for a, x in X.state(1, 0).items() if x != X.state(0, 0)[a]})
    for k, mode in itertools.product(range(1, N), (MOVIE, STILLS)):
        name = "%s, mode %d, %s" % (tv, mode, M.CHOICES[k][0])
        for s in sizes:
            e = Cam(X, sysmode=mode)
            a = [set_gate(e, fam, s), e.holds(1, 0), choose(e, k), e.holds(k + 1, k), choose(e, 0), e.holds(1, 0), choose(e, k), set_gate(e, fam, 0), e.holds(k + 1, k), choose(e, 0), e.holds(0, 0),
                 set_gate(e, fam, s), e.holds(1, 0)]
            case("%s: Open Gate %s, the choice, Off, the choice, Open Gate off (the choice stays), Off, Open Gate on" % (name, named(X, s)),
                 a == [1, True, 1, True, 1, True, 1, 0, True, 1, True, 1, True] and e.released())
            e = Cam(X, sysmode=mode)
            a = [choose(e, k), set_gate(e, fam, s), e.holds(k + 1, k), choose(e, 0), e.holds(1, 0), set_gate(e, fam, 0), e.holds(0, 0)]
            case("%s: the choice, Open Gate %s (the choice stays), Off gives its preview, Open Gate off the camera's" % (name, named(X, s)), a == [1, 0, True, 1, True, 1, True] and not e.cp)
        for s, t in itertools.permutations(sizes, 2):
            e = Cam(X, sysmode=mode)
            a = [set_gate(e, fam, s), choose(e, k), set_gate(e, fam, t), e.holds(k + 1, k), choose(e, 0), e.holds(1, 0), set_gate(e, fam, s), e.holds(1, 0), choose(e, 0), choose(e, k), set_gate(e, fam, t),
                 set_gate(e, fam, 0), e.holds(k + 1, k), choose(e, 0), e.holds(0, 0)]
            case("%s: Open Gate %s, the choice, Open Gate %s (the choice stays), Off, back to the first size, Off again, the choice, the other size, Open Gate off, Off" % (name, named(X, s), named(X, t)),
                 a == [1, 1, 0, True, 1, True, 2, True, 1, 1, 0, 0, True, 1, True] and not e.cp)
            e = Cam(X, sysmode=mode)
            a = [choose(e, k), set_gate(e, fam, s), set_gate(e, fam, t), e.holds(k + 1, k), choose(e, N - k), e.holds(N - k + 1, N - k), choose(e, 0), e.holds(1, 0), set_gate(e, fam, 0), e.holds(0, 0)]
            case("%s: the choice, Open Gate %s, then %s, another choice, Off, Open Gate off" % (name, named(X, s), named(X, t)), a == [1, 0, 0, True, 1, True, 1, True, 1, True] and not e.cp)
    rng, e, k = random.Random(fam), Cam(X), 0
    for i in range(150):                                     # one camera, both items in any order: always our choice, or without one what the other item shows
        if rng.random() < 0.5:
            k = rng.choice((0, rng.randrange(N)))
            what, ok = M.CHOICES[k][0], choose(e, k) == 1
        else:
            gate = rng.choice([0, *sizes])
            same = bool(gate) == bool(e.gate)
            what, ok = "Open Gate " + named(X, gate), set_gate(e, fam, gate) == (0 if k else 2 if same else 1)
        case("%s, step %d of a chain: %s" % (tv, i, what), ok and e.holds(*target(k, e.gate)) and e.shown() == [k, k] and e.released())


def take_model(path):
    """A worker's copy of the model of the camera, made once by the program that starts it."""
    global MODEL
    MODEL = pickle.loads(Path(path).read_bytes())


def run_group(args):
    group, part = args
    try:
        return group, cases(MODEL, group, part, GROUPS[group])
    except Exception as err:                                 # a stand-in's assertion: the block did what it must never do
        import traceback
        return group, [("%s: %s" % (type(err).__name__, traceback.format_exc()[-900:]), False)]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="emu_dsq_block.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("body")
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--out")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--group", action="append", choices=GROUPS)
    a = ap.parse_args(argv)
    try:
        O.rela, O.relocated = functools.lru_cache(O.rela), functools.lru_cache(O.relocated)    # one file, read more than once
        X = Body(a.body, a.firmware)
        if not a.group or "broken on purpose" in a.group:
            X.break_it()
    except M.Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    report, total, failed, groups = {}, 0, 0, a.group or list(GROUPS)
    with tempfile.TemporaryDirectory() as td:
        model = Path(td) / "model"
        model.write_bytes(pickle.dumps(X, 5))
        ex = concurrent.futures.ProcessPoolExecutor(a.jobs, initializer=take_model, initargs=(str(model),))
        got = {g: [] for g in groups}
        for g, res in ex.map(run_group, [(g, k) for g in groups for k in range(GROUPS[g])]):
            got[g] += res or [("a part of %s without a case" % g, False)]
        ex.shutdown()
    for g, res in got.items():
        bad = [label for label, ok in res if not ok]
        print("%s  %s: %d cases, %d failed" % ("FAIL" if bad else "PASS", g, len(res), len(bad)))
        for label in bad[:12]:
            print("        " + label)
        report[g], total, failed = [{"case": x, "ok": ok} for x, ok in res], total + len(res), failed + len(bad)
    print("%s %s (%s): %d cases, %d failed" % (X.body["model"], X.body["firmware"], X.body["design"], total, failed))
    if a.out:
        Path(a.out).write_bytes((json.dumps({"body": "%s %s" % (X.body["model"], X.body["firmware"]), "design": X.body["design"], "groups": report}, indent=1) + "\n").encode())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
