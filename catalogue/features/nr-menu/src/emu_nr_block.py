# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The Noise Reduction and Roll Lock menu's block in Unicorn, for any body: the block nrmenu.py builds from bodies/<MODEL>-<FIRMWARE>.toml, run
against a model of that camera made from its own files.

The model: appFw.so at a load address of its own, page by page as the camera's loader leaves it (relocated; code and records read-only, only
its data writable); the coprocessor's memory behind sen_dma_transfer (cpapp-b.bin, and the bytes an earlier step may have left); the kernel's
calls the block makes; and stand-ins for the functions of Sony's it calls (dlsym, the text maker, the mode's getters, Rec Frame Rate's
functions, the containers' inserters, the function that deletes a step). Sony's own menu code is not run here; the piece of Sony's step thread
that runs a step and deletes it is.

The cases: every choice from every state the switches can be in, with every mixture of left bytes; what the items show; a transfer that
fails, is lost or goes wrong at every place, and the undo; a byte that is not the camera's own at every place of the instructions' lines; the
modes in which a choice is refused; the mode change (what was chosen is put back), by itself and in Sony's own step thread; two callers at
once; the ways the set-up can fail; adding the items to the menu, with and without the Open Gate menu's item, and each way that can fail; and
Sony's own handler of Enter. In every case: the pages of code and constants are never written, the areas the camera saves are written with its
own values only, and nothing stays open.

On a body with the Roll Lock item all of that with the roll lock too: beside every state of the noise reduction, from every mixture of its five
places, and with a write that fails at each of them. The group "roll" runs the camera's own roll code (cpapp-b.bin): the filter's start and
the three functions that hand its results out, with the five places in all 32 mixtures, and after each single write of the block.

    python catalogue/features/nr-menu/src/emu_nr_block.py BODY --firmware DIR [--jobs N] [--out cases.json]

Prints one line per group (PASS / FAIL), each failed case, and a count; exits 1 when a case fails.
"""

import argparse
import concurrent.futures
import functools
import itertools
import json
import pickle
import struct
import sys
import tempfile
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A
import unicorn.arm_const as T

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nrmenu as N  # noqa: E402
import ogmenu as O  # noqa: E402
import emu_block as EB  # noqa: E402  (the Open Gate menu's: the table of saved areas)

BASE = 0x5500000000                      # appFw.so's load address in the model
BLOCK, DATA, STACK, FAKE = 0x7000000000, 0x7000010000, 0x7000100000, 0x7000200000
LIBOBJ, LIBMK, HEAP, MAPVA, STOP = 0x7100000000, 0x7200000000, 0x7300000000, 0x7000300000, 0x7000400000
PHYS = 0x47E67B080                       # the 4 KB buffer dmm_alloc hands out, as an A7 IV had it: on a 64-byte line, not on a page
BUFFERS = (0x4FE5AA000, 0x400000000, 0x4C0001FC0, 0x4FFFFF040)    # others: as an A7S III had it, the range's first, a page's last line, the last page
NEAR = bytes((7 * i + 1) & 0xFF for i in range(4096))    # the memory round the buffer in the pages mapped: somebody else's
E_OK, E_MODE, E_ALIAS, E_BUSY, E_SETUP, E_MEM, E_UNKNOWN, E_WRITE, E_UNDO = range(9)
WORDS = ("label", "vis", "want", "now", "mix", "busy", "err", "gerr", "rerr", "commits", "runs", "again", "wrote", "undo_failed")
ALL, ROLL = 15, 4                        # the noise reduction's four parts as bits; the roll lock is part 4, and no part of the noise reduction
FNS = ("alloc", "free", "xfer", "inst_none")


class Body:
    """Everything the model needs of one body: the body file, its files, and the block built from them."""

    def __init__(self, path, firmware):
        self.body = b = N.load_body(path)
        self.files = f = N.Files(b["menu"], firmware)
        text, constants, self.konst_at = N.pool(b, f)
        self.defs = dict(line.split()[1:3] for line in text.splitlines() if line.startswith("#define") and len(line.split()) >= 3)
        code, self.sym = N.compile_block(text)
        self.image, self.konst = N.block_image(b, code), constants(self.sym)
        self.a, self.lay, self.step = b["menu"]["appfw"], O.LAYOUTS[b["menu"]["appfw"]["layout"]], N.step_end(b, f)
        _d, self.im, self.ins, self.opts, _at = N.menu_of(b, f)
        self.titles, self.rows = N.items(b)
        self.nitem = len(self.rows)
        # the coprocessor's places: [(address, part, the camera's bytes, the changed ones)], the four switches first, the roll lock's five last
        sw = N.switches(b, f)
        self.places = [(ln + at, p, st[at:at + len(new)], new) for p, (ln, at, new, st) in enumerate(sw)]
        self.places += [(ad, p, bytes([was]) * n, bytes([left]) * n) for ad, n, p, was, left in N.lefts(b)]
        self.nn = len(self.places)                               # so many are the noise reduction's
        self.places += [(ln + at, ROLL, st[at:at + len(new)], new) for ln, at, new, st in N.rolls(b, f, {x[0] for x in sw})]
        self.roll = (1 << len(self.places)) - (1 << self.nn)     # the roll lock's places as bits of a state; 0 on a body without it
        self.saved = EB.saved_areas(f.cp)
        rel = O.rela(f.app)
        self.rel = {}
        for va, v in rel.items():
            self.rel.setdefault(va & ~0xFFF, []).append((va & 0xFFF, v))
        e = N.catalib.Elf(f.app)
        self.loads = e.loads
        self.relro = next(((p[3], p[3] + p[6]) for p in e.ph if p[0] == 0x6474E552), (0, 0))
        lo = b["menu"]["libobj"]
        self.so, self.mk = f.data[lo.get("lib", "libObj.so")], f.data[lo.get("mktext_lib", lo.get("lib", "libObj.so"))]
        self.mk_own = "mktext_lib" in lo and lo["mktext_lib"] != lo.get("lib", "libObj.so")
        self.leaf_no = [b["item"]["data_index"] + i for i in range(self.nitem)] if self.lay.get("subpage") else []
        self.take, self.sub = bool(self.lay.get("takeover")), bool(self.lay.get("subpage"))
        self.pagecache = {}

    def num(self, k):
        return int(self.defs[k].rstrip("ULu"), 0)

    def page(self, va):
        """(bytes, permissions) of one page of appFw.so as loaded at BASE."""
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
            for o, v in self.rel.get(va, ()):
                if o <= 0xFF8:
                    struct.pack_into("<Q", out, o, BASE + v)
            if seg is self.loads[0]:
                perm = U.UC_PROT_READ | U.UC_PROT_EXEC
            else:
                perm = U.UC_PROT_READ if self.relro[0] <= va and va + 0x1000 <= self.relro[1] + 0xFFF & ~0xFFF else U.UC_PROT_READ | U.UC_PROT_WRITE
            self.pagecache[va] = bytes(out), perm
        return self.pagecache[va]


class Cam:
    """One run's camera. st: the places that hold the changed bytes, a bit each. fail: what goes wrong (see the uses of self.fail)."""

    def __init__(self, X, st=0, sysmode=3, outer=0, grey=0, fail=None, words=None):
        self.X, self.fail = X, dict(fail or {})
        self.mu = mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        self.sysmode, self.outer, self.grey = sysmode, outer, grey
        self.cp, self.calls, self.fds, self.maps, self.trees = {}, [], {}, {}, {}
        self.nx, self.heap, self.next_id, self.pokes, self.watch = 0, HEAP + 0x100000, 0x01000100, 0, None
        img = bytearray(X.image)
        struct.pack_into("<QQ", img, 8, BASE, DATA)
        for at, size, data, perm in ((BLOCK, 0x2000, bytes(img), U.UC_PROT_READ | U.UC_PROT_EXEC), (DATA, X.konst_at, b"", U.UC_PROT_READ | U.UC_PROT_WRITE),
                                     (DATA + X.konst_at, len(X.konst) + 0xFFF & ~0xFFF, X.konst, U.UC_PROT_READ), (STACK, 0x20000, b"", U.UC_PROT_READ | U.UC_PROT_WRITE),
                                     (FAKE, 0x1000, b"", U.UC_PROT_READ | U.UC_PROT_EXEC), (HEAP, 0x200000, b"", U.UC_PROT_READ | U.UC_PROT_WRITE),
                                     (STOP, 0x1000, b"", U.UC_PROT_READ | U.UC_PROT_EXEC)):
            mu.mem_map(at, size, perm)
            mu.mem_write(at, data)
        for k, (ad, _p, _s, new) in enumerate(X.places):
            if st >> k & 1:
                self.write(ad, new)
        self.start = dict(self.cp)
        for k, v in (words or {}).items():
            mu.mem_write(DATA + 4 * WORDS.index(k), struct.pack("<I", v))
        mu.hook_add(U.UC_HOOK_MEM_UNMAPPED, self.h_page)
        mu.hook_add(U.UC_HOOK_INTR, self.svc)
        a, r = X.a, X.body["mode_change"]
        self.fn(BASE + a["dlsym"], self.h_dlsym)
        if "system_mode" in a:
            self.fn(BASE + a["system_mode"], lambda: self.word(0, self.sysmode))
        self.fn(BASE + r["sub"], lambda: self.word(1, self.fail.get("sub", self.sysmode)))
        self.fn(BASE + r["outer"], lambda: self.word(2, self.outer))
        self.fn(BASE + X.step["old"], lambda: (self.calls.append(("deleted", self.r(0), bytes(mu.mem_read(DATA + 4 * WORDS.index("runs"), 4)))), self.ret(0)))
        # Rec Frame Rate's items: item `grey` of them (1..) is the one listed, and greyed. Items may share a function (the FX6's two)
        items = a["rec_frame_rate"]["items"]
        for c in {c for c, _v in items}:
            self.fn(BASE + c, lambda js=[j for j, x in enumerate(items) if x[0] == c], c=c: self.ret(c == 0 or self.grey - 1 in js))
        for v in {v for _c, v in items}:
            self.fn(BASE + v, lambda js=[j for j, x in enumerate(items) if x[1] == v]: self.ret(self.grey - 1 in js))
        for i, k in enumerate(FNS):
            self.fn(FAKE + 0x10 * i, getattr(self, "h_" + k))
        if not X.take:
            for name, at in a["inserters"].items():
                self.fn(BASE + at, lambda name=name: self.h_insert(name))

    # the machine
    def r(self, n):
        return self.mu.reg_read(getattr(A, "UC_ARM64_REG_X%d" % n))

    def ret(self, v):
        self.mu.reg_write(A.UC_ARM64_REG_X0, int(v) & 0xFFFFFFFFFFFFFFFF)
        self.mu.reg_write(A.UC_ARM64_REG_PC, self.r(30))

    def fn(self, at, f):
        """A function of Sony's stood in for: what a call may change is changed (the registers a callee need not keep)."""
        def h(mu, ad, s, _):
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

    def h_page(self, mu, access, va, size, value, _):
        return self.need_page(va)

    def rd(self, va, n):
        for p in range(va & ~0xFFF, va + n, 0x1000):
            self.need_page(p)
        return bytes(self.mu.mem_read(va, n))

    def wr(self, va, b):
        for p in range(va & ~0xFFF, va + len(b), 0x1000):
            self.need_page(p)
        self.mu.mem_write(va, b)

    def app32(self, va):
        return struct.unpack("<I", self.rd(BASE + va, 4))[0]

    def app64(self, va):
        return struct.unpack("<Q", self.rd(BASE + va, 8))[0]

    def word(self, i, v):
        at = HEAP + 0x40 * i
        self.mu.mem_write(at, struct.pack("<I", v))
        self.ret(at)

    def call(self, entry, *args):
        mu = self.mu
        for k in range(18):
            mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % k), args[k] if k < len(args) else 0xBAD00000000 + k)
        keep = {k: 0x1100 + k for k in range(19, 30)}
        for k, v in keep.items():
            mu.reg_write(getattr(A, "UC_ARM64_REG_X%d" % k), v)
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x10000)
        mu.reg_write(A.UC_ARM64_REG_X30, STOP)
        try:
            mu.emu_start(BLOCK + self.X.sym[entry], STOP, count=20_000_000)
        except U.UcError as err:
            raise AssertionError("%s in %s at block +%#x, address %#x" % (err, entry, mu.reg_read(A.UC_ARM64_REG_PC) - BLOCK, getattr(self, "bad_at", 0)))
        assert mu.reg_read(A.UC_ARM64_REG_PC) == STOP and mu.reg_read(A.UC_ARM64_REG_SP) == STACK + 0x10000, "%s did not come back" % entry
        assert all(self.r(k) == v for k, v in keep.items()), "a callee-saved register was not kept"
        return self.r(0) & 0xFFFFFFFF

    def step_thread(self):
        """Sony's own step thread from where it runs a step to where it notes that none is at work, with a step of the mode change's class and the
        module's word in the class's table. What the thread calls by address is stood in for (each gives 0 and changes what a callee may); what
        it calls through the step's class is what the table names. Its other data is all zero. Returns the step's address."""
        mu, s = self.mu, self.X.step
        step, room = HEAP + 0x8000, HEAP + 0x10000
        reg = lambda k: getattr(A, "UC_ARM64_REG_X%d" % k)
        self.wr(BASE + s["slot"], struct.pack("<Q", BLOCK + self.X.sym["nr_end"]))
        self.wr(step, struct.pack("<Q", BASE + s["table"] + O.steps.END))
        self.fn(BASE + s["run"], lambda: (self.calls.append(("run", self.r(0))), self.ret(0)))
        mu.mem_map(0, 0x1000)

        def call(mu, ad, _size, _):
            if self.app32(ad - BASE) >> 26 == 0x25:
                for k in range(18):
                    mu.reg_write(reg(k), 0xDEAD0000DEAD0000 + k if k else 0)
                mu.reg_write(A.UC_ARM64_REG_PC, ad + 4)
        mu.hook_add(U.UC_HOOK_CODE, call, begin=BASE + s["first"], end=BASE + s["last"])
        for k in range(19, 29):
            mu.reg_write(reg(k), step if k == s["reg"] else room)
        mu.reg_write(A.UC_ARM64_REG_X29, STACK + 0x10000)
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x10000)
        mu.emu_start(BASE + s["first"], BASE + s["last"], count=20_000_000)
        assert mu.reg_read(A.UC_ARM64_REG_PC) == BASE + s["last"] and self.r(s["reg"]) == step and mu.reg_read(A.UC_ARM64_REG_SP) == STACK + 0x10000, "the thread's piece did not end"
        return step

    # the coprocessor's memory
    def get(self, a):
        if a in self.cp:
            return self.cp[a]
        o = a - N.CP_BASE
        if 0 <= o < len(self.X.files.cp):
            return self.X.files.cp[o]
        for ad, _p, stock, _new in self.X.places[4:self.X.nn]:
            if ad <= a < ad + len(stock):
                return stock[a - ad]
        return (a * 7 ^ a >> 6) & 0xFF                          # the coprocessor's own data around an earlier step's bytes: anything

    def write(self, a, b):
        for i, x in enumerate(b):
            if self.get(a + i) != x or a + i in self.cp:
                self.cp[a + i] = x

    def places(self):
        """The places that hold the changed bytes, a bit each; None when a place holds neither, or any other byte is not as at the start."""
        st, mine = 0, set()
        for k, (ad, _p, stock, new) in enumerate(self.X.places):
            now = bytes(self.get(ad + i) for i in range(len(stock)))
            if now == new:
                st |= 1 << k
            elif now != stock:
                return None
            mine.update(range(ad, ad + len(stock)))
        blank = Cam.get
        for a, v in self.cp.items():
            if a not in mine and v != self.start.get(a, self.first(a)):
                return None
        return st

    def first(self, a):
        keep, self.cp = self.cp, {}
        try:
            return self.get(a)
        finally:
            self.cp = keep

    # stand-ins
    def h_dlsym(self):
        nm = self.rd(self.r(1), 80).split(b"\0")[0].decode()
        assert self.r(0) == 0, "dlsym's handle"
        lo = self.X.body["menu"]["libobj"]
        want = {"_Z9dmm_allocjPj": FAKE, "_Z8dmm_freej": FAKE + 0x10, "sen_dma_transfer": FAKE + 0x20,
                "_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv": LIBOBJ + lo["inst"]}
        if "mktext_symbol" in lo:
            want[lo["mktext_symbol"]] = self.mkva()
        self.calls.append(("dlsym", nm))
        self.ret(0 if nm in self.fail.get("no_symbol", ()) else want[nm])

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

    def h_inst_none(self):
        raise AssertionError("not called")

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
            self.mu.mem_write(at_buf, bytes(self.get(cp + i) for i in range(64)))
            return self.ret(0)
        line = bytearray(self.mu.mem_read(at_buf, 64))
        for lo, hi in self.X.saved:                             # an area the camera saves: only its own bytes go there
            for i in range(64):
                if lo <= cp + i < hi and line[i] != self.get(cp + i):
                    assert line[i] == self.first(cp + i), "a byte that is not the camera's own into an area it saves"
        if hit and how == "wrong":                              # at the place that is being written, when a line holds more than one
            at_ = next((ad for ad, _p, s, _n in self.X.places if ad & ~63 == cp and any(line[(ad & 63) + i] != self.get(ad + i) for i in range(len(s)))),
                       next(ad for ad, *_ in self.X.places if ad & ~63 == cp))
            line[at_ & 63] ^= 0x40
        self.write(cp, bytes(line))
        if self.watch:
            self.watch()
        self.ret(0)

    def mkva(self):
        return (LIBMK if self.X.mk_own else LIBOBJ) + self.X.body["menu"]["libobj"]["mktext"]

    def libs(self):
        """The two text libraries' pages the block looks at."""
        lo, X = self.X.body["menu"]["libobj"], self.X
        for base, lib, at, n in ((LIBOBJ, X.so, lo["inst"], 28), (self.mkva() - lo["mktext"], X.mk, lo["mktext"], 32), (LIBOBJ, b"", lo["impl"], 8)):
            for p in range((base + at) & ~0xFFF, base + at + n, 0x1000):
                if p not in self.maps:
                    self.mu.mem_map(p, 0x1000)
                    self.maps[p] = "lib"
            self.mu.mem_write(base + at, lib[at:at + n])
        if self.fail.get("lib_code"):
            self.mu.mem_write(self.mkva() + 12, b"\0\0\0\0")
        impl = HEAP + 0x1000
        self.mu.mem_write(LIBOBJ + lo["impl"], struct.pack("<Q", 0 if self.fail.get("lib_impl") else impl))
        self.mu.mem_write(impl + 0x20, struct.pack("<Q", 0 if self.fail.get("lib_table") else HEAP + 0x2000))
        self.fn(self.mkva(), self.h_mktext)

    def h_mktext(self):
        t = self.rd(self.r(1), 40).split(b"\0")[0].decode()
        self.calls.append(("text", t))
        if self.fail.get("mktext") == t:
            return self.ret(0xFFFFFFFF)
        assert self.r(0) == HEAP + 0x2000 and DATA <= self.r(2) < DATA + 0x100
        self.mu.mem_write(self.r(2), struct.pack("<QQ", 0x64000010, 0x64000000))
        self.next_id += 1
        self.ret(self.next_id - 1)

    # Sony's containers: a red-black tree's shape is not modelled, its search order is (each node's right child is the next key)
    def tree(self, name, items):
        t = self.trees.setdefault(name, {})
        t.update(items)
        node, nodes = {}, sorted(t)
        for k in nodes:
            node[k] = self.heap
            self.heap += 0x40
        for i, k in enumerate(nodes):
            nx = node[nodes[i + 1]] if i + 1 < len(nodes) else 0
            self.mu.mem_write(node[k], struct.pack("<QQQQ", 0, 0, 0, nx) + struct.pack("<iI", k, t[k][0]) + struct.pack("<Q", t[k][1]))
        self.wr(BASE + self.X.a["containers"][name] + 0x10, struct.pack("<Q", node[nodes[0]] if nodes else 0))

    def h_insert(self, name):
        c, b, e = self.r(0), self.r(1), self.r(2)
        size = 16 if name in ("leaf", "opt") else 8
        assert c == BASE + self.X.a["containers"][name] and (e - b) % size == 0 and DATA <= b < e <= DATA + self.X.konst_at, name
        self.calls.append(("insert", name, (e - b) // size))
        if self.fail.get("insert") != name:
            raw = self.rd(b, e - b)
            self.tree(name, {struct.unpack_from("<i", raw, o)[0]: (0, struct.unpack_from("<Q", raw, o + 8)[0]) if size == 16 else
                             (struct.unpack_from("<I", raw, o + 4)[0], 0) for o in range(0, len(raw), size)})
        self.ret(0)

    def svc(self, mu, intno, _):
        n, x0 = self.r(8), A.UC_ARM64_REG_X0
        out = None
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
            assert self.fds[fd] == "/proc/self/mem"
            k, self.pokes = self.pokes, self.pokes + 1
            self.calls.append(("poke", off - BASE, cnt))
            how = self.fail.get("poke")
            if how and how[0] == k:
                out = 0 if how[1] == "refused" else cnt
            else:
                self.wr(off, self.rd(buf, cnt))
                out = cnt
        else:
            raise AssertionError("unexpected system call %d" % n)
        mu.reg_write(x0, out & 0xFFFFFFFFFFFFFFFF)

    # what a run left
    def d(self):
        return dict(zip(WORDS, struct.unpack("<%dI" % len(WORDS), self.mu.mem_read(DATA, 4 * len(WORDS)))))

    def n(self, *kinds):
        return sum(1 for c in self.calls if c[0] in kinds)

    def released(self):
        return not self.fds and MAPVA not in self.maps and self.n("alloc") == self.n("free") + (self.fail.get("alloc") == "none") and not self.d()["busy"]

    def shown(self):
        return [self.call("nr_get%d" % i) for i in range(self.X.nitem)]


class Stabiliser:
    """The camera's own roll code out of cpapp-b.bin (Thumb-2), run with the five places as a Cam's coprocessor memory has them: the roll filter
    from its start to where it either goes on to filter or returns from its path for a held axis, and the three functions that hand its results
    out. The filter's first call, which says whether the axis is held, is answered here (held); the filtering itself is not run: tick() stores
    in its place what it would."""

    SP, OUT, STOP = 0x7000F000, 0x71000000, 0x71000800

    def __init__(self, X):
        self.X, self.mu, self.wrote = X, U.Uc(U.UC_ARCH_ARM, U.UC_MODE_THUMB), []
        at = [ad for ad, *_ in X.places[X.nn:]]
        gate, xy = at[0], at[1] - 8
        self.filter, self.fns = gate - 0x14, (xy, at[3] - 8, at[4] - 8)
        self.v = N.shape(X.files.cp_at(xy, 54))[1][0]            # the first of the filter's three results; the others 2 and 4 bytes on
        a, b = struct.unpack("<HH", X.files.cp_at(gate - 6, 4))  # bl check
        sgn, j1, j2 = a >> 10 & 1, b >> 13 & 1, b >> 11 & 1
        off = (j1 ^ sgn ^ 1) << 23 | (j2 ^ sgn ^ 1) << 22 | (a & 0x3FF) << 12 | (b & 0x7FF) << 1
        self.check, self.on = gate - 2 + off - (sgn << 24), gate + 4 + 2 * X.files.cp_at(gate, 1)[0]     # where beq goes
        self.mu.mem_map(N.CP_BASE & ~0xFFF, len(X.files.cp) + 0x1FFF & ~0xFFF)
        self.mu.mem_write(N.CP_BASE, X.files.cp)
        self.mu.mem_map(self.SP & ~0xFFFF, 0x10000)
        self.mu.mem_map(self.OUT, 0x1000)
        self.mu.hook_add(U.UC_HOOK_MEM_UNMAPPED, self.h_page)
        self.mu.hook_add(U.UC_HOOK_MEM_WRITE, lambda _m, _t, ad, n, v, _: self.wrote.append((ad, n, v & (1 << 8 * n) - 1)) if not self.SP & ~0xFFFF <= ad <= self.SP else None)
        self.mu.hook_add(U.UC_HOOK_CODE, self.h_check, begin=self.check, end=self.check)
        self.mu.hook_add(U.UC_HOOK_CODE, lambda mu, *_: mu.emu_stop(), begin=self.on, end=self.on)
        self.h_page(self.mu, 0, self.v, 0, 0, None) if self.v >= N.CP_BASE + len(X.files.cp) else None

    def h_page(self, mu, _access, ad, _size, _value, _):
        mu.mem_map(ad & ~0xFFF, 0x1000)                          # the coprocessor's own data past the program: anything
        mu.mem_write(ad & ~0xFFF, b"\xA5" * 0x1000)
        return True

    def h_check(self, mu, _ad, _size, _):
        self.asked += 1
        mu.reg_write(T.UC_ARM_REG_R0, self.held)
        mu.reg_write(T.UC_ARM_REG_PC, mu.reg_read(T.UC_ARM_REG_LR) | 1)

    def put(self, v):
        self.mu.mem_write(self.v, struct.pack("<3H", *v))

    def code(self, st):
        """The five places: bit i of st, the changed bytes in place i."""
        for i, (ad, _p, stock, new) in enumerate(self.X.places[self.X.nn:]):
            self.mu.mem_write(ad, new if st >> i & 1 else stock)
            self.mu.ctl_remove_cache(ad, ad + 4)

    def run(self, at):
        """From `at` to its return, or to where the filter goes on to filter: (where it ended, r0)."""
        regs = [getattr(T, "UC_ARM_REG_R%d" % k) for k in range(4, 12)]
        self.wrote, self.asked = [], 0
        for k, r in enumerate(regs):
            self.mu.reg_write(r, 0xC0DE0000 + k)
        self.mu.reg_write(T.UC_ARM_REG_SP, self.SP)
        self.mu.reg_write(T.UC_ARM_REG_LR, self.STOP | 1)
        self.mu.reg_write(T.UC_ARM_REG_R0, self.OUT)
        self.mu.reg_write(T.UC_ARM_REG_R1, self.OUT + 4)
        self.mu.emu_start(at | 1, self.STOP, count=4000)
        pc = self.mu.reg_read(T.UC_ARM_REG_PC)
        if pc == self.STOP:
            assert self.mu.reg_read(T.UC_ARM_REG_SP) == self.SP and all(self.mu.reg_read(r) == 0xC0DE0000 + k for k, r in enumerate(regs)), "a register was not kept"
        return pc, self.mu.reg_read(T.UC_ARM_REG_R0)

    def tick(self, new, held=0):
        """One call of the roll filter: "filters" (its results are then `new`) or "holds"."""
        self.held = held
        pc, _r = self.run(self.filter)
        assert self.asked == 1 and pc in (self.STOP, self.on), "the filter's start did not end"
        if pc == self.on:
            self.put(new)
        return "filters" if pc == self.on else "holds"

    def hand(self):
        """What a reader is given: get_roll_xy's two values and the two angles."""
        self.mu.mem_write(self.OUT, b"\xFF" * 8)
        assert self.run(self.fns[0])[0] == self.STOP and sorted(x[:2] for x in self.wrote) == [(self.OUT, 2), (self.OUT + 4, 2)], "get_roll_xy"
        out = [struct.unpack("<H", bytes(self.mu.mem_read(self.OUT + o, 2)))[0] for o in (0, 4)]
        for fn in self.fns[1:]:
            pc, r = self.run(fn)
            assert pc == self.STOP and not self.wrote, "a roll angle's function"
            out.append(r)
        return tuple(out)


# ---------------------------------------------------------------- what is expected, worked out here on its own

def parts_of(X, st):
    """The parts that are off when the places in st hold their changed bytes; ROLL, the roll axis kept still, when all five of its places do."""
    return {p for k, (_a, p, _s, _n) in enumerate(X.places[:X.nn]) if st >> k & 1} | ({ROLL} if X.roll and st & X.roll == X.roll else set())


def states(X, *st):
    """These sets of the noise reduction's places, less the ones the body has not (one without an earlier step's bytes has the four switches only)."""
    return list(dict.fromkeys(s & (1 << X.nn) - 1 for s in st))


def bits(parts):
    return sum(1 << p for p in parts)


def mixture(off):
    """What Custom brings back once `off` are off: 0 when the noise reduction is wholly on or off. The roll lock is not in it."""
    m = bits(off - {ROLL})
    return m if m != ALL else 0


def shown_for(X, off):
    n = off - {ROLL}
    return [1 if len(n) == 4 else 2 if n else 0] + [int(p in n) for p in range(4)] + ([int(ROLL not in off)] if X.roll else [])


def after(X, st, off):
    """The places once exactly the parts in `off` are off: a part off already stays as it is; one that was on gets its switch. The roll lock's
    places: all five or none, whatever mixture they were in."""
    out = X.roll if ROLL in off else 0
    for k, (_a, p, _s, _n) in enumerate(X.places[:X.nn]):
        was = st >> k & 1
        if p in off and (was if p in parts_of(X, st) else k < 4):
            out |= 1 << k
    return out


def chosen(row, was, mix):
    """The parts off after option row 0..12 when `was` were off; mix: the last mixture. Rows 11 and 12 are the roll lock's On and Off."""
    if row < 3:
        return [set(), {0, 1, 2, 3}, mix or was - {ROLL}][row] | was & {ROLL}
    part, second = divmod(row - 3, 2)
    return was | {part} if second != (part == ROLL) else was - {part}


def writes_for(X, st, want):
    return bin(st ^ want).count("1")


GROUPS = {"choices": 4, "chain": 1, "faults": 6, "strange": 1, "modes": 1, "wake": 1, "thread": 1, "setup": 1, "menu": 2, "dialog": 3, "roll": 1}   # in how many parts


def cases(X, group, part=0, parts=1):
    """[(label, ok)] of one part of a group."""
    out = []
    case = lambda label, ok: out.append((label, bool(ok)))
    n, nn, roll, rows = len(X.places), X.nn, X.roll, range(len(X.opts))
    opt = X.opts
    mixed = [m << nn for m in range(1, 31)] if roll else []      # the roll lock half written: every mixture of its places but none and all

    def choose(e, row):
        """As Sony's menu does it: the row's value is set, then its option number confirmed (on the FX6's branch the set is all)."""
        i, v = (0, row) if row < 3 else ((row - 3) // 2 + 1, (row - 3) % 2)
        if X.sub:
            e.call("nr_set%d" % i, v)
            return int(e.d()["err"] == 0)
        e.call("nr_set%d" % i, v)
        if e.call("nr_get%d" % i) != v:
            raise AssertionError("a browsed value is not shown")
        return e.call("nr_commit", opt[row])

    if group == "choices":                                  # every state of the noise reduction, the roll lock off and on; then the roll lock half written
        todo = [(st | lock, row) for lock in ((0, roll) if roll else (0,)) for st in range(1 << nn) for row in rows]
        todo += [(st | m, row) for m in mixed for st in (0, 0b0101) for row in (0, 1, 4, 11, 12)]
        for st, row in todo[part::parts]:
            was = parts_of(X, st)
            e = Cam(X, st)
            r = choose(e, row)
            off = chosen(row, was, None)
            want = after(X, st, off)
            d = e.d()
            case("from places %s: row %d" % (bin(st), row),
                 r == 1 and d["err"] == 0 and e.places() == want and d["now"] == d["want"] == bits(off) and d["mix"] == mixture(off)
                 and e.n("write") == d["wrote"] == writes_for(X, st, want) and e.shown() == shown_for(X, off) and e.released())
    elif group == "chain":                                  # one camera, choice after choice: the mixture Custom brings back, and On after all
        seq = [5, 9, 1, 2, 0, 2, 3, 1, 6, 2, 0, 4, 8, 1, 0, 2, 10, 4, 6, 8, 2, 0, 0, 1, 1, 3, 2, 5, 7, 9, 2]
        for lock in (False, True) if roll else (False,):    # the second time the roll lock is turned On and Off between the others
            e, off, mix, st = Cam(X), set(), None, 0
            if lock:
                seq = [row for i, x in enumerate(seq) for row in ([11, x] if i % 4 == 0 else [12, x] if i % 4 == 2 else [x])] + [12, 12, 11, 11]
            for i, row in enumerate(seq):
                r = choose(e, row)
                off = chosen(row, off, mix)
                if mixture(off):
                    mix = off - {ROLL}
                st = after(X, st, off)
                case("choice %d of a chain: row %d" % (i, row), r == 1 and e.places() == st and e.d()["want"] == bits(off) and e.shown() == shown_for(X, off) and e.released())
            case("On at the end of a chain leaves the camera's own bytes%s" % (", and the roll lock On" if lock else ""), choose(e, 0) == 1 and e.places() == (roll if lock else 0))
            if lock:
                case("  and the roll lock Off after it all of them", choose(e, 12) == 1 and e.places() == 0 and e.d()["want"] == 0)
        for bad in (0, opt[0] - 1, opt[-1] + 1, 0xFFFFFFFF):
            before = len(e.calls)
            if X.sub:
                e.call("nr_set0", bad if bad > 2 else 7)
            case("a number that is not an option of ours (%#x)" % bad, (X.sub or e.call("nr_commit", bad) == 0) and e.d()["err"] == E_ALIAS and len(e.calls) == before)
        if not X.sub:
            for i in range(X.nitem):
                e.call("nr_set%d" % i, 9)
            case("a browsed value that is no row's is not taken", e.shown() == shown_for(X, set()))
        else:                                               # there the value set is the choice: one past an item's rows must not be the next item's
            for i in range(X.nitem):
                before = len(e.calls)
                e.call("nr_set%d" % i, X.rows[i])
                case("item %d set to a value it has no row for: refused" % i, e.d()["err"] == E_ALIAS and len(e.calls) == before and e.places() == 0)
    elif group == "faults":
        starts = states(X, 0, 1, 0b1111, (1 << nn) - 1, (1 << nn) - 1 & ~0b1111, 0b0110 | 1 << 4)
        todo = list(itertools.product(starts, (0, 1, 4, 5, 8, 10)))
        if roll:                                            # the roll lock's own rows, from off, on and half written; the others beside it
            todo += list(itertools.product((0, 0b0101, roll, roll | 0b0110, 1 << nn, 0b10110 << nn), (11, 12))) + [(roll, 1), (roll | 0b1111, 0), (0b10110 << nn, 4)]
        for st, row in todo[part::parts]:
            e = Cam(X, st)
            choose(e, row)
            total, want = e.nx, e.places()
            for how in ("error", "lost", "wrong"):
                for k in range(total):
                    c = Cam(X, st, fail={"xfer": (k, how, True)})
                    r, d = choose(c, row), None
                    d, looked = c.d(), k < n
                    if how == "wrong" and e.calls and [x for x in e.calls if x[0] in ("read", "write")][k][0] == "read":
                        case("places %s row %d: transfer %d is a read" % (bin(st), row, k), r == 1 and c.places() == want)
                        continue
                    # the switches are as before; an earlier step's bytes too, or already the camera's own
                    now = c.places()
                    ok = r == 0 and now is not None and not (now ^ st) & (15 | roll) and not now & ~st and c.released() and d["want"] == 0
                    if looked:
                        ok = ok and now == st and d["err"] == (E_MEM if how in ("error", "lost") else E_UNKNOWN) and c.n("write") == 0
                    else:
                        ok = ok and d["err"] == E_WRITE and not d["undo_failed"]
                    case("places %s row %d: transfer %d %s once: as before" % (bin(st), row, k, how), ok)
            for k in range(n, total):                       # nothing gets through any more: said so
                c = Cam(X, st, fail={"xfer": (k, "error", False)})
                r, d = choose(c, row), c.d()
                case("places %s row %d: no transfer from %d on" % (bin(st), row, k), r == 0 and d["err"] == E_UNDO and d["undo_failed"] and c.released())
                if row > 10 and c.places() & roll not in (0, roll):  # the roll lock stayed half written: the next menu build puts it back, or On finishes it
                    c.fail, half = {}, c.places()
                    c.mu.mem_write(DATA, struct.pack("<I", 1))
                    c.call("nr_hook")
                    case("  %s: the next menu build puts the camera's bytes back" % bin(half), c.places() == half & ~roll and c.d()["gerr"] == 0 and c.shown()[5] == 1)
                    c = Cam(X, half)
                    case("  %s: choosing On finishes it" % bin(half), choose(c, 11) == 1 and c.places() == half | roll and c.n("write") == bin(~half & roll).count("1"))
    elif group == "strange":
        for k, (ad, _p, stock, new) in enumerate(X.places[:nn]):
            line = ad & ~63
            for a in (range(line, line + 64) if k < 4 else range(ad, ad + len(stock))):
                e = Cam(X)
                v = e.get(a) ^ 0x10
                if ad <= a < ad + len(new) and len(new) == 1 and v == new[0]:
                    v ^= 0x20
                e.cp[a] = e.start[a] = v
                r, d = choose(e, 1), e.d()
                case("place %d: another byte at %#x: nothing written" % (k, a), r == 0 and d["err"] == E_UNKNOWN and e.n("write") == 0 and e.released())
        for line in dict.fromkeys(ad & ~63 for ad, *_ in X.places[nn:]):       # the roll lock's lines, some with more than one of its places
            for a in range(line, line + 64):
                for st, row in ((0, 11), (roll, 12), (roll, 1)):
                    e = Cam(X, st)
                    e.cp[a] = e.start[a] = e.get(a) ^ 0x10
                    r, d = choose(e, row), e.d()
                    case("places %s: another byte at %#x, row %d: nothing written" % (bin(st), a, row), r == 0 and d["err"] == E_UNKNOWN and e.n("write") == 0 and e.released())
        for k, (ad, _p, stock, new) in enumerate(X.places[4:nn], 4):
            for a in (ad - 1, ad + len(stock)):
                if a & ~63 == ad & ~63:
                    e = Cam(X, 1 << k)
                    e.cp[a] = e.start[a] = e.get(a) ^ 0xFF      # the coprocessor's own data beside it may be anything
                    case("place %d: its neighbour %#x is kept" % (k, a), choose(e, 0) == 1 and e.places() == 0)
    elif group == "modes":
        grey = len(X.a["rec_frame_rate"]["items"])
        for st, row, want in ((0, 1, 0b1010), (0b0101, 1, 0b1010)) + (((0, 11, 1 << ROLL), (roll, 12, 0b1010 | 1 << ROLL)) if roll else ()):
            back = want & 15 | (roll if want >> ROLL else 0)    # the places of what was chosen before
            for mode in range(0, 9) if "system_mode" in X.a else (3,):
                for g in range(grey + 1):
                    e = Cam(X, st, sysmode=mode, grey=g)
                    r, d = choose(e, row), e.d()
                    ok = mode == 2 or mode == 3 and not g
                    case("mode %d, Rec Frame Rate item %d greyed: a choice (row %d) is %s" % (mode, g, row, "taken" if ok else "refused"),
                         r == ok and d["err"] == (E_OK if ok else E_MODE) and (ok or (not e.n("alloc", "read", "write", "open") and e.places() == st)))
                    e = Cam(X, 0, sysmode=mode, grey=g, words={"label": 6, "want": want})
                    e.libs()
                    e.mu.mem_write(DATA, struct.pack("<I", 1))
                    e.call("nr_hook")
                    d = e.d()
                    case("mode %d, item %d greyed: the menu is built with %s chosen before: %s" % (mode, g, bin(want), "put back" if ok else "only read"),
                         e.places() == (back if ok else 0) and d["want"] == want and d["now"] == (want if ok else 0) and d["gerr"] == 0 and e.released())
                    if want >> ROLL:                        # while recording a half written roll lock is left alone too
                        e = Cam(X, 1 << nn, sysmode=mode, grey=g, words={"label": 6})
                        e.libs()
                        e.mu.mem_write(DATA, struct.pack("<I", 1))
                        e.call("nr_hook")
                        case("mode %d, item %d greyed: the menu is built with the roll lock half written: %s" % (mode, g, "put back" if ok else "only read"),
                             e.places() == (0 if ok else 1 << nn) and e.n("write") == ok and e.shown() == shown_for(X, set()) and e.d()["want"] == 0)
    elif group == "wake":
        runs = lambda e: [c for c in e.calls if c[0] == "deleted"]
        for want in range(32 if roll else 16):
            for st in states(X, 0, 1 << 4, 0b1000) + ([roll, 1 << nn, 0b01101 << nn] if roll else []):
                e = Cam(X, st, words={"want": want})
                e.call("nr_end", 0x1234560)
                d, off = e.d(), parts_of(X, st) | {p for p in range(5) if want >> p & 1}
                case("a mode change with %s chosen, places %s" % (bin(want), bin(st)),
                     runs(e) == [("deleted", 0x1234560, bytes(4))] and e.calls[0][0] == "deleted" and d["runs"] == 1 and d["rerr"] == 0 and e.released()
                     and (e.places() == after(X, st, off) and d["want"] == d["now"] == bits(off) and d["again"] >> 8 == (bits(off) != bits(parts_of(X, st)))
                          if want else e.places() == st and len(e.calls) == 1))
        for sub, outer in itertools.product(range(8), (0, 1, 7)):
            e = Cam(X, 0, outer=outer, fail={"sub": sub}, words={"want": 6})
            e.call("nr_end", 5)
            ok = (sub in (2, 3) or "system_mode" not in X.a) and outer == 0
            case("a change to mode %d, outer state %d: %s" % (sub, outer, "put back" if ok else "nothing read or written"),
                 e.places() == (6 if ok else 0) and len(runs(e)) == 1 and (ok or e.n("alloc", "read", "write", "open") == 0) and e.d()["want"] == 6)
        for name, args in (("nr_end", (1,)),) + ((("nr_commit", (opt[1],)),) if not X.sub else (("nr_set0", (1,)),)):
            e = Cam(X, 1, words={"want": 2, "busy": 1})
            e.call(name, *args)
            d = e.d()
            case("%s while another caller is at work: nothing done" % name, d["busy"] == 1 and e.n("alloc", "read", "write", "open") == 0 and e.places() == 1
                 and d["want"] == 2 and E_BUSY in (d["err"], d["rerr"]))
        for want, back in ((0b1011, 0b1011),) + (((1 << ROLL, roll), (0b0011 | 1 << ROLL, 0b0011 | roll)) if roll else ()):
            for k in range(n, n + 3 * bin(back).count("1")):    # each place written: its line read, written and read back
                e = Cam(X, 0, fail={"xfer": (k, "error", True)}, words={"want": want})
                e.call("nr_end", 1)
                d = e.d()
                case("a mode change with %s whose transfer %d fails: as the camera started, tried again at the next" % (bin(want), k),
                     e.nx > k and d["rerr"] == E_WRITE and e.places() == 0 and d["want"] == want and e.released())
                e.fail = {}
                e.call("nr_end", 1)
                case("  and the next one puts the parts back", e.places() == back and e.d()["rerr"] == 0)
    elif group == "thread":
        for want in range(32 if roll else 16):
            e = Cam(X, 0, words={"want": want})
            step, d = e.step_thread(), e.d()
            did = [c[0] for c in e.calls]
            case("Sony's step thread with %s chosen: the step is run, then deleted once by Sony's function, then the parts are put back" % bin(want),
                 e.calls[:2] == [("run", step), ("deleted", step, bytes(4))] and did.count("run") == did.count("deleted") == 1 and d["runs"] == 1 and d["rerr"] == 0
                 and e.places() == want & 15 | (roll if want >> ROLL else 0) and e.released() and (want or len(e.calls) == 2))
    elif group == "setup":
        for text, fail in [("no " + s, {"no_symbol": (s,)}) for s in ("_Z9dmm_allocjPj", "_Z8dmm_freej", "sen_dma_transfer")] + \
                [("no buffer", {"alloc": "none"}), ("a buffer that is not on a line", {"alloc": "odd"}), ("a buffer outside the range", {"alloc": "far"}),
                 ("/dev/mem refused", {"open": "/dev/mem"}), ("the mapping refused", {"mmap": 1})]:
            for row in (1, 11) if roll else (1,):
                e = Cam(X, 1, fail=fail)
                r, d = choose(e, row), e.d()
                case("%s: the choice (row %d) is refused, nothing read or written, all given back" % (text, row),
                     r == 0 and d["err"] == E_SETUP and e.n("read", "write") == 0 and e.released() and e.places() == 1)
        for at in BUFFERS:                                       # wherever in a page the buffer begins
            for row, want in ((1, 15), (11, roll)) if roll else ((1, 15),):
                e = Cam(X, 0, fail={"phys": at})
                r, d = choose(e, row), e.d()
                case("the buffer at %#x: the choice (row %d) is taken" % (at, row), r == 1 and d["err"] == 0 and e.places() == want and e.released())
    elif group == "roll" and roll:
        roll_cases(X, case, choose)
    elif group == "menu":
        menu_cases(X, case, part, parts)
    elif group == "dialog" and "dialog" in X.a:              # Sony's handler of Enter on an item's rows, with the module's one-branch change
        shim = argparse.Namespace(body=X.body["menu"], app=X.files.app, screen_page=X.a["item"].get("screen"))
        gate = EB.Dialog(shim)                                   # the Open Gate module's change of it
        og = gate.enter(X.a["item"]["menu_id"], True)
        case("the Open Gate menu's item reaches its page with its own module's change", og[0] == "screen")
        dlg = EB.Dialog(shim)                                    # ours: the assert is what follows its first instruction
        dlg.site, _old, dlg.new_b = N.dialog_jump(X.body["menu"], X.files)
        dlg.old += 4
        stock = {mid: gate.enter(mid, False) for mid in range(part, 0x720, parts)}
        ours = {mid: dlg.enter(mid, True) for mid in stock}
        for mid in stock:
            got = ours[mid] if stock[mid][0] != "assert" else None
            case("entry %#x, which the handler knows: as in the camera" % mid, got is None or got == stock[mid])
        app = bytearray(shim.app)
        app[gate.site:gate.site + 4] = gate.new_b
        dlg.X = argparse.Namespace(**{**vars(shim), "app": bytes(app)})    # both modules
        both = {mid: dlg.enter(mid, True) for mid in stock}
        dlg.X = shim
        unknown = [mid for mid in stock if stock[mid][0] == "assert"]
        case("the %d entries it does not know: the camera stops as it is, and with our change each returns to the page the Open Gate item does" % len(unknown),
             len(unknown) > 100 and all(ours[mid] == og for mid in unknown))
        case("with both modules' changes: the same for every entry", both == ours)
        for k in range(X.nitem):
            mid = struct.unpack_from("<Q", X.im.b, X.num("KIDS_AT") - N.IMAGE_AT + 16 * k)[0]
            case("item %#x: the handler as the camera has it stops the camera, ours returns to the page" % mid,
                 gate.enter(mid, False)[0] == "assert" and dlg.enter(mid, True) == og)
    return out


def roll_cases(X, case, choose):
    """The camera's own roll code with the five places in every mixture, and what its readers are given at each moment of a choice."""
    s, one, two = Stabiliser(X), (0x1234, 0x5678, 0x0141), (0x0AA1, 0x0BB2, 0x0CC3)
    s.code(0)
    case("as the camera has it: the filter runs, and its three results are handed out", s.tick(one) == "filters" and not s.wrote and s.hand() == one + one[2:])
    s.put(one)
    how, hold = s.tick(two, held=1), list(s.wrote)
    case("the camera's own hold: two results are 0, the second of the pair keeps its last value", how == "holds" and len(hold) == 17 and s.hand() == (0, one[1], 0, 0))
    for st in range(32):
        s.code(st)
        s.put(one)
        got = s.hand()
        case("places %s: each function gives the filter's result, or 0 with its place changed" % bin(st),
             got == tuple(0 if st >> i & 1 else v for i, v in zip((1, 2, 3, 4), one + one[2:])))
        for held in (0, 1):
            how, gate, wrote = s.tick(two, held), st & 1, list(s.wrote)
            seen = (0, one[1], 0, 0) if gate or held else two + two[2:]
            case("  %s, the axis %s by Sony's own check: the filter %s, and its writes are the camera's own" % (bin(st), "held" if held else "not held", "holds" if gate or held else "runs"),
                 how == ("holds" if gate or held else "filters") and wrote == (hold if gate or held else []) and s.hand() == tuple(0 if st >> i & 1 else v for i, v in zip((1, 2, 3, 4), seen)))
            s.put(one)

    def watched(st, row, fail=None):
        """A choice, and what a reader of the roll is given after each write of the block, with the filter run once in between (its new results: two)."""
        e, seen = Cam(X, st, fail=fail), []

        def look():
            now = sum((bytes(e.get(ad + i) for i in range(2)) == new) << k for k, (ad, _p, _s, new) in enumerate(X.places[X.nn:]))
            s.code(now)
            seen.append((now, s.tick(two), s.hand()))
        s.code(st >> X.nn)
        s.put(one if not st else (0, one[1], 0))
        e.watch = look
        return choose(e, row), e, seen
    r, e, on = watched(0, 11)
    case("On: the gate first, then the pair, then the angles", r == 1 and [x[0] for x in on] == [1, 3, 7, 15, 31])
    case("  from the first write on Sony's own hold: 0, but the pair's second value, which stays as it was until the third write",
         [x[1] for x in on] == ["holds"] * 5 and [x[2] for x in on] == [(0, one[1], 0, 0)] * 2 + [(0, 0, 0, 0)] * 3)
    r, e, off = watched(X.roll, 12)
    case("Off: in the same order", r == 1 and [x[0] for x in off] == [30, 28, 24, 16, 0])
    case("  from the first write on the filter runs, so the pair's second value is a new one when it is handed out again",
         [x[1] for x in off] == ["filters"] * 5 and [x[2] for x in off] == [(0, 0, 0, 0), (two[0], 0, 0, 0), two[:2] + (0, 0), two + (0,), two + two[2:]])
    n = len(X.places)
    for st, row, name in ((0, 11, "On"), (X.roll, 12, "Off")):
        for k in range(5):                                   # the write is refused at place k: the k before it are put back, the last one first
            r, e, seen = watched(st, row, {"xfer": (n + 3 * k + 1, "error", True)})
            ok, moves = {0} | {v for x in (one, two) for v in x}, [(1 << j) - 1 for j in (*range(1, k + 1), *range(k, -1, -1))]
            case("%s, the write refused at place %d: what was written is put back, the last one first, and a reader is given a result, the last one or 0" % (name, k),
                 r == 0 and e.places() == st and e.d()["err"] == E_WRITE and [x[0] for x in seen] == [m ^ st >> X.nn for m in moves] and all(set(h) <= ok for _n, _w, h in seen))


def menu_cases(X, case, part, parts):
    a, lay = X.a, X.lay
    pg, cat, c0 = a["page"], a["page"] + a["page_count_off"], a["page_count0"]
    kat = pg + (0x10 if X.sub else 0x70 + (lay["shift"] or 0))
    leaves = [struct.unpack_from("<Q", X.im.b, X.num("KIDS_AT") - N.IMAGE_AT + (24 if X.sub else 16) * i)[0] for i in range(X.nitem)]
    descs = [v for at, kind, v in X.im.fix if at >= X.num("KIDS_AT") and kind == 0]
    names = list(X.titles) + ["Custom"] + ([] if X.body["item"].get("on_text") else ["On"])

    def cam(**kw):
        e = Cam(X, **kw)
        e.libs()
        if not X.take:                                       # some entries of Sony's own on both sides of ours
            for name in a["containers"]:
                e.tree(name, {k: (1, 1) for k in (-5, 3, 0x300, 0x6FFF, 0x7000)})
        return e

    def kids(e, count):
        if X.sub:
            at = e.app64(pg + 0x10) - BASE
            return [struct.unpack("<QQQ", e.rd(BASE + at + 24 * k, 24))[:2] for k in range(count)]
        return [struct.unpack("<QQ", e.rd(BASE + kat + 16 * k, 16)) for k in range(count)]
    base = Cam(X)
    stock = kids(base, c0)
    record = base.rd(BASE + pg, 0x60)

    def as_before(e, count=c0):
        if X.take:
            t = [struct.unpack_from("<4I", X.ins, 16 * i) for i in range(len(X.ins) // 16)]
            if any(e.app32(at) != old if i < X.nitem else e.app64(at) != BASE + old for i, (at, old, _o, _p) in enumerate(t)):
                return False
        return e.app32(cat) == count and kids(e, c0) == stock and (X.sub or X.fail_slot or not any(e.rd(BASE + kat + 16 * count, 16 * (3 + X.nitem - (count - c0)))))
    X.fail_slot = False
    if part == 0:
        menu_added(X, case, cam, kids, stock, record, leaves, descs, names)
    if part == parts - 1:
        menu_refused(X, case, cam, as_before, c0, cat, kat, names)


def menu_added(X, case, cam, kids, stock, record, leaves, descs, names):
    a, pg = X.a, X.a["page"]
    cat, c0, kat = pg + a["page_count_off"], a["page_count0"], pg + (0x10 if X.sub else 0x70 + (X.lay["shift"] or 0))
    for extra in (0, 1, 3):
        e = cam(sysmode=2)
        if extra and not X.sub:                              # the Open Gate menu's item (and others) already there
            e.wr(BASE + cat, struct.pack("<I", c0 + extra))
            e.wr(BASE + kat + 16 * c0, b"".join(struct.pack("<QQ", 0x700 + k, DATA) for k in range(extra)))
        elif extra:                                          # another module's list, a longer copy of Sony's, already in its place
            e.wr(HEAP + 0x80000, e.rd(BASE + a["kids0"], 24 * c0) + b"".join(struct.pack("<QQQ", 0x700 + k, DATA, 0) for k in range(extra)))
            e.wr(BASE + kat, struct.pack("<Q", HEAP + 0x80000))
            e.wr(BASE + cat, struct.pack("<I", c0 + extra))
        r = e.call("nr_hook")
        d, count = e.d(), c0 + extra
        got = kids(e, count + X.nitem)
        case("the items are added after %d of the page's: all %d, in order, the count last" % (count, X.nitem),
             r == 1 and d["label"] == 1 and d["vis"] == 1 and e.app32(cat) == count + X.nitem and got[:c0] == stock and [k[0] for k in got[count:]] == leaves
             and [k[1] for k in got[count:]] == [DATA + x for x in descs] and [c for c in e.calls if c[0] == "poke"][-1][1] == cat
             and [c[1] for c in e.calls if c[0] == "text"] == names and d["gerr"] == 0 and e.released())
        rec2 = bytearray(e.rd(BASE + pg, 0x60))
        case("  the rest of the page's record is as it was", all(rec2[i] == record[i] for i in range(0x60) if pg + i not in range(cat, cat + 4)
                                                                and not (X.sub and i in range(0x10, 0x18)) and not (not X.sub and i >= 0x60)))
        calls = len(e.calls)
        r = e.call("nr_hook")
        case("  the next menu build adds nothing more", r == 1 and e.d()["vis"] == 2 and e.app32(cat) == count + X.nitem
             and not [c for c in e.calls[calls:] if c[0] in ("insert", "text", "poke")])
        case("  each item's record: its functions, rows, texts and numbers", records_ok(X, e, descs, leaves))
        if X.sub:
            case("  Sony's caches: each item and row as its start-up fill writes them, the values as they are", caches_ok(X, e, leaves))
    if X.sub:                                                # Sony's set is the confirm there: the cache's values follow each choice
        for i in range(X.nitem):
            for v in (1, 0):
                e = cam()
                e.call("nr_hook")
                e.call("nr_set%d" % i, v)
                case("item %d set to %d: the values in Sony's cache are the new ones" % (i, v), e.d()["err"] == E_OK and caches_ok(X, e, leaves)
                     and e.shown()[i] == v)
    # the Open Gate menu's own first call comes before ours: Movie Settings' function is asked once, and the page as it leaves it is taken
    order = []
    if not X.sub:
        e = cam()
        e.mu.hook_add(U.UC_HOOK_CODE, lambda mu, ad, s, _: order.append(e.app32(cat)), begin=BASE + a["page_vis_old"], end=BASE + a["page_vis_old"])
        e.call("nr_hook")
        e.call("nr_hook")
        case("Movie Settings' own function is asked once, before the page is looked at", order == [c0])
    # what the first menu build finds
    whole = states(X, 0, 1, 1 << 4, 0b1111, (1 << X.nn) - 1)
    for st in whole + ([st | X.roll for st in whole] if X.roll else []):
        e = cam(st=st)
        e.call("nr_hook")
        off = parts_of(X, st)
        case("the first menu build with places %s: shown as they are, nothing written" % bin(st), e.shown() == shown_for(X, off) and e.places() == st and e.n("write") == 0
             and e.d()["want"] == bits(off))
    for m in range(1, 31) if X.roll else ():
        e = cam(st=m << X.nn)
        e.call("nr_hook")
        case("the first menu build with the roll lock half written (%s): the camera's bytes put back, shown Off" % bin(m), e.shown() == shown_for(X, set()) and e.places() == 0
             and e.n("write") == bin(m).count("1") and e.d()["want"] == 0)
    if not X.sub:
        e = cam()
        e.call("nr_hook")
        for i in range(5):
            e.call("nr_set%d" % i, 1)
        if X.roll:
            e.call("nr_set5", 0)
        a_ = e.shown()
        e.call("nr_hook")
        case("values browsed and not confirmed are gone at the next menu build", a_ == [1] * 5 + [0] * (X.nitem - 5) and e.shown() == shown_for(X, set()))
        e.call("nr_set3", 1)
        e.call("nr_set0", 1)
        e.call("nr_commit", X.opts[9 - 1])
        case("a confirmed row clears what was browsed in the others", e.shown() == shown_for(X, {2}))


def menu_refused(X, case, cam, as_before, c0, cat, kat, names):
    """Refusals: the page as it was, nothing registered."""
    a = X.a
    lib = X.body["menu"]["libobj"]
    for text, code, fail in (("the resource manager is not found", 2, {"no_symbol": ("_ZN2ux6resmgr15ResourceManager15sys_getInstanceEv",)}),
                             ("the text maker's code is not the file's", 2, {"lib_code": 1}), ("no resource manager yet", 3, {"lib_impl": 1}),
                             ("no text table yet", 3, {"lib_table": 1}), *[("no text record for %r" % t, 3, {"mktext": t}) for t in names],
                             ("/proc/self/mem refused", 11, {"open": "/proc/self/mem"}),
                             *([("the text maker's symbol is not found", 2, {"no_symbol": (lib["mktext_symbol"],)})] if "mktext_symbol" in lib else [])):
        e = cam(fail=fail)
        r = e.call("nr_hook")
        case("%s: install state %d, the page as it was, the menu still builds" % (text, code), r == 1 and e.d()["label"] == code and as_before(e) and e.n("insert", "poke") == 0
             and e.n("alloc") == 0 and e.released())
        e.fail = {}
        e.call("nr_hook")
        case("  and it is not tried again", e.d()["label"] == code and as_before(e))
    for count in (0, c0 - 1, c0 + 4, c0 + 8, 0xFFFFFFFF) + (() if not X.sub else (c0 + 9,)):
        e = cam()
        e.wr(BASE + cat, struct.pack("<I", count))
        e.call("nr_hook")
        case("the page's count %d: refused (6)" % count, e.d()["label"] == 6 and e.app32(cat) == count and e.n("insert", "poke", "text") == 0)
    if not X.sub:
        X.fail_slot = True
        for j in range(X.nitem):
            for o in (0, 8):
                e = cam()
                e.wr(BASE + kat + 16 * (c0 + j) + o, b"\1")
                e.call("nr_hook")
                case("child slot %d +%d is taken: refused (7)" % (c0 + j, o), e.d()["label"] == 7 and e.app32(cat) == c0 and e.n("insert", "poke", "text") == 0)
        X.fail_slot = False
    if X.sub:
        c = a["cache"]
        for i, at in enumerate([c["row"] + 24 * o for o in X.opts] + [c["leaf"] + 24 * x for x in X.leaf_no]):
            for o in (0, 12, 20):
                e = cam()
                e.wr(BASE + at + o, b"\1")
                e.call("nr_hook")
                case("Sony's cache entry %d +%d is in use: refused (8)" % (i, o), e.d()["label"] == 8 and as_before(e) and e.n("insert", "poke", "text") == 0)
        for k in ("leaf_got", "row_got"):
            e = cam()
            e.wr(BASE + c[k], struct.pack("<Q", HEAP + 0x80000))
            e.call("nr_hook")
            case("Sony's cache is not where the file has it (%s): refused (8)" % k, e.d()["label"] == 8 and as_before(e) and e.n("insert", "poke", "text") == 0)
    if X.take:
        t = [struct.unpack_from("<4I", X.ins, 16 * i) for i in range(len(X.ins) // 16)]
        for i, (at, _old, _ours, _p) in enumerate(t):
            e = cam()
            e.wr(BASE + at, b"\x55")
            e.call("nr_hook")
            case("entry %d of the hidden leaves is not the file's: refused (8)" % i, e.d()["label"] == 8 and e.app32(cat) == c0 and e.n("poke", "text") == 0)
    else:
        lists = [(name, struct.unpack_from("<IIHHHH", X.ins, 16 * i)) for i, name in enumerate(k for k in O.CONTAINERS if k in a["containers"])]
        for name, (_fn, _c, at, cnt, wide, _p) in lists:
            for j in range(cnt):
                key = struct.unpack_from("<i", X.im.b, at - N.IMAGE_AT + (16 if wide else 8) * j)[0]
                e = cam()
                e.tree(name, {key: (9, 9)})
                e.call("nr_hook")
                case("%#x is in Sony's container %s already: refused (8)" % (key, name), e.d()["label"] == 8 and as_before(e) and e.n("insert", "poke", "text") == 0)
            e = cam(fail={"insert": name})
            e.call("nr_hook")
            case("the inserter of %s inserts nothing: refused (10), not listed" % name, e.d()["label"] == 10 and as_before(e) and e.n("poke") == 0 and e.released())
        case("every container of the camera's gets our entries", {n_ for n_, _x in lists} == set(a["containers"]))
    e = cam()
    e.call("nr_hook")
    for k in range(e.pokes):
        for how in ("refused", "lost"):
            c = cam(fail={"poke": (k, how)})
            c.call("nr_hook")
            case("write %d into the menu's records is %s: not listed, the records as they were" % (k, how), c.d()["label"] in (10, 12) and as_before(c) and c.released())


def caches_ok(X, e, leaves):
    """The FX6's caches: 24 bytes for each leaf (settable, its predicate, a getter; the value; listed; the first row's entry) and row."""
    c, shown, j = X.a["cache"], e.shown(), 0
    for i, no in enumerate(leaves):
        want = struct.pack("<IIIIQ", 0x010001, 1, shown[i], 1, BASE + c["row"] + 24 * X.opts[j])
        rows = [e.rd(BASE + c["row"] + 24 * o, 24) for o in X.opts[j:j + X.rows[i]]]
        if e.rd(BASE + c["leaf"] + 24 * no, 24) != want or any(r != struct.pack("<I", 0x010101) + bytes(20) for r in rows):
            return False
        j += X.rows[i]
    return True


def records_ok(X, e, descs, leaves):
    lay, sh = X.lay, X.lay["shift"] or 0
    fn = 0x68 if X.sub else 0x70 + sh
    rows_at = lay["rows_at"] if X.sub else 0x58 + sh
    j = 0
    for i, d in enumerate(descs):
        at = DATA + d
        u32 = lambda o: struct.unpack("<I", e.rd(at + o, 4))[0]
        u64 = lambda o: struct.unpack("<Q", e.rd(at + o, 8))[0]
        want = {0: "nr_one", 8: "nr_get%d" % i, 16: "nr_set%d" % i}
        if any(u64(fn + o) != BLOCK + X.sym[k] for o, k in want.items()) or u32(0) != 0x01000100 + i or u32(lay["leaf_count_at"]) != X.rows[i]:
            return False
        for k in range(X.rows[i]):
            w = u64(rows_at) + lay["row_bytes"] * k
            row = lambda o: struct.unpack("<I", e.rd(w + o, 4))[0]
            t = row(lay["text_at"])
            own = 0x01000100 + len(X.titles) if k == 2 else 0x01000101 + len(X.titles) if k == 0 and not X.body["item"].get("on_text") else \
                X.body["item"].get("on_text") if k == 0 else X.body["item"].get("off_text", X.a["off_text"])
            if row(0) != X.opts[j] or t != own or row(lay.get("value_at", 0x34)) != k:
                return False
            j += 1
    return e.call("nr_one") == 1 and e.call("nr_zero") == 0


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
    ap = argparse.ArgumentParser(prog="emu_nr_block.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("body")
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--out")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--group", action="append", choices=GROUPS)
    a = ap.parse_args(argv)
    try:
        O.rela, O.relocated = functools.lru_cache(O.rela), functools.lru_cache(O.relocated)    # one file, read more than once
        X = Body(a.body, a.firmware)
        body = X.body
    except N.Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    report, total, failed = {}, 0, 0
    groups = [g for g in a.group or GROUPS if (g != "dialog" or "dialog" in body["menu"]["appfw"]) and (g != "roll" or X.roll)]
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
    print("%s %s (%s): %d cases, %d failed" % (body["model"], body["firmware"], body["design"], total, failed))
    if a.out:
        Path(a.out).write_bytes((json.dumps({"body": "%s %s" % (body["model"], body["firmware"]), "design": body["design"], "groups": report}, indent=1) + "\n").encode())
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
