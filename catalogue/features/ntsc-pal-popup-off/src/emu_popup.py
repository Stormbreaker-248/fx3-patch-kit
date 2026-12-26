# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The NTSC/PAL message at the start, in Unicorn: Sony's own function that chooses the first screen, run with the stock bytes and with this
feature's change, on every body that has a file of this feature. The two are compared call by call and byte by byte.

The function is rep_boot_controller::init in appFw.so, found through the class's own name in the file. It looks at how the camera was started
and at its settings, and then has two screens opened: the main one, and a second one on top of it, or none. The message "Running on NTSC." /
"Running on PAL." is such a second screen. Two places in the function choose it. At each, Sony's code tests a word that is 0 while the camera is
already taking a picture, and then leaves the message out by itself; the change makes it leave the message out always.

The model: the body's own appFw.so, checked against firmware.toml, laid out in memory as the camera does it, with the change put in from the
feature's own camera file (every byte that file guards is compared first). Run as they are: the function itself, the small functions that hand
it Sony's settings, and the function that opens the two screens, up to its calls to the screen manager. Every other function is stood in for:
it is written down who called it, with which eight arguments and what they point to, and it answers what the case says. What such a function
does is not run; it is given the same in both runs. The settings are found without a table of addresses: every word the function reads gets a
number of its own, and Sony's own log lines then say which number is the start key, the start type, the selector and so on.

The cases: every start key and start type; every mixture of start key 0-3, type 0-3 and the values Sony's own condition looks at; and, from each
start that brings the message, every other value the function reads and every answer it gets, changed one at a time, and again from each case
that leads to code not seen before.

What must hold in every case, or the body fails:
  - Where Sony's code comes to neither place, the change makes no difference at all.
  - Where it does, the changed code does exactly what Sony's own code does when it leaves the message out by itself: the same path, the same
    calls with the same arguments, the same memory written, the same registers at the end.
  - Compared with the stock bytes it opens the same main screen, and apart from the opening of the screens makes the same calls and writes.
  - The code that only the message uses never runs, neither message screen is ever opened, and no other instruction of the function names one.
  - With nothing else to show, the screens opened and the memory written are also those of a camera whose selector agrees with its region.
  - Every instruction of the function that can follow a changed one has been run.
And two controls, without which the comparison would prove nothing: with the stock bytes the message does come, so the same comparison must
fail on every one of these cases; and it must fail for a wrong change too (both places blanked, so that the message always comes).

One difference from a camera whose selector agrees is no failure, but it is there, and --list names its screens: on such a camera Sony's code
goes on to ask whether one of a few other notices is due, and opens it. When the message is due the stock code opens the message and none of
these, and the changed code opens none of them, as in Sony's own skip (which at the first place can open the notice that the controls are
locked). The message is then the only screen the change takes away; each of these cases is compared like all others.

Not shown here: when a camera calls this function, and with which start key and type; the README says what was read about that. This is one
function, not a camera.

    python catalogue/features/ntsc-pal-popup-off/src/emu_popup.py --firmware-root DIR [BODY ...] [--jobs N] [--list]

DIR holds the extracted updates, each under its firmware.toml extracted_as name, as for "catalogue.py check --firmware-root". BODY is a camera
and firmware, such as ILCE-7M4/6.02; without one, all of them. Prints one line per body (PASS / FAIL), each failed case, and a verdict; exits 1
when a case fails. --list also prints the places and the screens. Needs the Python package unicorn; the catalogue's check and tests do not run
this file.
"""

import argparse
import concurrent.futures
import itertools
import re
import struct
import sys
import time
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import catalib  # noqa: E402

FEATURE = "ntsc-pal-popup-off"
CLASS = b"\x0019rep_boot_controller\x00"      # the class's name as the compiler stores it: its length, then the name
BASE, SIZE = 0x5500000000, 0x40000000         # appFw.so's load address in the model, and more room than it needs
STACK, THIS, TRAP = 0x7000000000, 0x7000100000, 0x7000200000
TOP, DONE = STACK + 0xC000, TRAP + 0xFFC      # the stack pointer at the start; where the function returns to
STANDIN, KEPT = TRAP + 0x1000, STACK + 0x100  # what runs in place of a function that is stood in for; where it keeps the arguments and the answer
X = [getattr(A, "UC_ARM64_REG_X%d" % i) for i in range(29)] + [A.UC_ARM64_REG_FP, A.UC_ARM64_REG_LR]
PC, SP = A.UC_ARM64_REG_PC, A.UC_ARM64_REG_SP
RX, RW, RO = U.UC_PROT_READ | U.UC_PROT_EXEC, U.UC_PROT_READ | U.UC_PROT_WRITE, U.UC_PROT_READ
RET, NOP = 0xD65F03C0, 0xD503201F
KEYS, TYPES = range(0x1C), range(4)           # Sony's start keys (3 = the power switch) and start types
WOKEN, IMAGE = 2, 3                           # the types of a camera woken from sleep, and of one started from its stored image


def need(ok, text):
    if not ok:
        raise catalib.Refused(text)


def sext(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def standin():
    """The code a stood-in function runs instead: keeps x0-x7 and x30, halts for h_answer, takes the answer, spoils x1-x17 as any function may."""
    code = [0xD2800010 | n << 21 | (KEPT >> 16 * n & 0xFFFF) << 5 | (0x20000000 if n else 0) for n in range(4)]              # mov x16, KEPT
    code += [0xA9000000 | n << 15 | n + 1 << 10 | 16 << 5 | n for n in (0, 2, 4, 6)] + [0xF9000000 | 8 << 10 | 16 << 5 | 30]    # stp, str
    halt = len(code)
    code += [NOP, 0xF9400000 | 9 << 10 | 16 << 5] + [0xD2800000 | 0xBAD0 + n << 5 | n for n in range(1, 18)] + [RET]            # ldr, mov
    return struct.pack("<%dI" % len(code), *code), STANDIN + 4 * halt


def flow(w, pc):
    """(where else this instruction can go, or None; whether the next one can follow) for the branches the compiler uses. A call comes back."""
    if w >> 26 == 5:                                                     # b
        return pc + 4 * sext(w & 0x3FFFFFF, 26), False
    if w & 0xFF000010 == 0x54000000 or w & 0x7E000000 == 0x34000000:      # b.cond, cbz, cbnz
        return pc + 4 * sext(w >> 5 & 0x7FFFF, 19), True
    if w & 0x7E000000 == 0x36000000:                                     # tbz, tbnz
        return pc + 4 * sext(w >> 5 & 0x3FFF, 14), True
    return None, w & 0xFFFFFC1F not in (0xD61F0000, 0xD65F0000)           # br and ret end it


class Image:
    """appFw.so as the camera's own loader leaves it at BASE: relocated, code and constants read-only. writes: {image: [(address, new bytes)]}."""

    def __init__(self, data, writes):
        self.e = e = catalib.Elf(data)
        self.data, self.writes, self.pages, self.size = data, writes, {}, {}
        dyn, dt = next(p for p in e.ph if p[0] == 2), {}
        for tag, v in struct.iter_unpack("<qQ", data[dyn[2]:dyn[2] + dyn[5]]):
            if tag == 0:
                break
            dt.setdefault(tag, v)
        self.table = data[e.off(dt[7]):e.off(dt[7]) + dt[8]]              # the relocations: 24 bytes each (place, kind, value)
        self.on_page = {}
        for o, info, v in struct.iter_unpack("<QQq", self.table):
            if info & 0xFFFFFFFF == 1027:                                # R_AARCH64_RELATIVE
                self.on_page.setdefault(o >> 12, {})[o & 0xFFF] = v
        self.code = e.loads[0][3], e.loads[0][3] + e.loads[0][5]
        self.relro = next(((p[3], p[3] + p[6]) for p in e.ph if p[0] == 0x6474E552), (0, 0))

    def page(self, va, image):
        """(the 4096 bytes at va with one of the sets of writes in place, their protection)"""
        if (va, image) not in self.pages:
            seg = next((p for p in self.e.loads if p[3] & ~0xFFF <= va < (p[3] + p[6] + 0xFFF) & ~0xFFF), None)
            need(seg is not None, "the run touches %#x, which is no part of appFw.so" % va)
            out, lo, hi = bytearray(0x1000), max(va, seg[3]), min(va + 0x1000, seg[3] + seg[5])
            if lo < hi:
                out[lo - va:hi - va] = self.data[seg[2] + lo - seg[3]:seg[2] + hi - seg[3]]
            for o, v in self.on_page.get(va >> 12, {}).items():
                if o <= 0xFF8:
                    struct.pack_into("<Q", out, o, BASE + v)
            for at, new in self.writes[image]:
                if va <= at < va + 0x1000:
                    out[at - va:at - va + len(new)] = new
            fixed = self.relro[0] <= va and va + 0x1000 <= (self.relro[1] + 0xFFF & ~0xFFF)
            self.pages[va, image] = bytes(out), RX if seg is self.e.loads[0] else RO if fixed else RW
        return self.pages[va, image]

    def word(self, va):
        """What the word at va holds before anything runs (as many bytes as the function reads there)."""
        return int.from_bytes(self.page(va & ~0xFFF, 0)[0][va & 0xFFF:(va & 0xFFF) + self.size[va]], "little")

    def pointer(self, va):
        """The address appFw.so itself puts at va when it is loaded, or None."""
        return self.on_page.get(va >> 12, {}).get(va & 0xFFF)

    def pointers_to(self, va):
        """The places that hold this address once appFw.so is loaded."""
        out, k = [], self.table.find(struct.pack("<q", va))
        while k >= 0:
            if k % 24 == 16 and struct.unpack_from("<Q", self.table, k - 8)[0] & 0xFFFFFFFF == 1027:
                out.append(struct.unpack_from("<Q", self.table, k - 16)[0])
            k = self.table.find(struct.pack("<q", va), k + 1)
        return out

    def text(self, va):
        """The string at an address of the model, or None."""
        va -= BASE
        if not self.code[0] <= va < self.code[1]:
            return None
        o = self.e.off(va)
        return self.data[o:self.data.index(b"\0", o)]

    def call(self, pc):
        """The function a BL at pc calls, or None."""
        return catalib.a64_bl(self.e.u32(pc), pc)

    def function(self, places):
        """(start of the class's function that holds both places, start of the class's next one): the entries of the class's own table."""
        name = self.data.find(CLASS)
        need(name > 0 and self.data.find(CLASS, name + 1) < 0, "the class rep_boot_controller is not in this appFw.so once")
        name = next(p[3] + name + 1 - p[2] for p in self.e.loads if p[2] <= name < p[2] + p[5])
        entries = set()
        for word in self.pointers_to(name):                              # the class's type record holds its name at +8 ...
            for table in self.pointers_to(word - 8):                     # ... and its table of functions follows the pointer to that record
                o, empty = table + 8, 0
                while empty < 4:
                    v = self.pointer(o)
                    if v is not None and not self.code[0] <= v < self.code[1]:
                        break
                    empty = empty + 1 if v is None else 0
                    entries |= {v} - {None}
                    o += 8
        below, above = [v for v in entries if v <= min(places)], [v for v in entries if v > max(places)]
        need(below and above, "the places do not lie between two functions of rep_boot_controller")
        return max(below), min(above)

    def plain(self, fn, known, depth=0):
        """Whether a function only works out where one of Sony's settings lies: straight on to its end, nothing written, only its like called."""
        if fn in known or depth > 6 or not self.code[0] <= fn < self.code[1]:
            return known.get(fn, False)
        known[fn] = False
        for pc in range(fn, fn + 160, 4):
            w = self.e.u32(pc)
            if w == RET:
                known[fn] = True
                break
            if w >> 26 == 5:
                known[fn] = self.plain(flow(w, pc)[0], known, depth + 1)
                break
            if self.call(pc) is not None:
                if not self.plain(self.call(pc), known, depth + 1):
                    break
            elif not (w & 0xFFC003E0 in (0xA98003E0, 0xA90003E0, 0xA8C003E0, 0xA94003E0) or w & 0x1F000000 == 0x10000000 or w == NOP
                      or w & 0x7F800000 in (0x11000000, 0x12800000, 0x52800000, 0x72800000) or w & 0x7F200000 in (0x0B000000, 0x1B000000)
                      or w & 0x7FE0FFE0 == 0x2A0003E0 or w & 0xFFC00000 in (0xF9400000, 0xB9400000, 0x39400000)):
                break                                                    # not ldp/stp on the stack, adr, mov, add, mul or ldr
        return known[fn]

    def after(self, start):
        """Every instruction of the function that can run once the one at `start` runs (calls come back)."""
        seen, todo = set(), [start]
        while todo:
            pc = todo.pop()
            while pc not in seen:
                seen.add(pc)
                other, on = flow(self.e.u32(pc), pc)
                if other is not None:
                    todo.append(other)
                if not on:
                    break
                pc += 4
        return seen


class Run:
    """What one run did: the path (blocks of the function), what it called and wrote in order, the registers at the end. asked: the inputs it
    used, each with how far on the path that was (the words it read are only noted when the run is told to)."""

    def __init__(self):
        self.path, self.events, self.end, self.error, self.asked = [], [], None, None, []

    def same(self, other):
        return self.error is other.error is None and self.path == other.path and self.events == other.events and self.end == other.end

    def blocks(self):
        return set(self.path)

    def at(self, place):
        return any(pc == place for pc, _n in self.path)

    def written(self):
        return [e[2:] for e in self.events if e[0] == "write"]

    def screens(self):
        """The screens it had the screen manager open, first to last (the third argument points to the screen's number)."""
        return tuple(struct.unpack_from("<I", e[4][2])[0] for e in self.events if e[0] == "manager")


class Cam:
    """One camera's memory, in which Sony's function runs again and again, each time from the same start. image: 0 stock, 1 changed, 2 blanked."""

    def __init__(self, im, init, end, image, inside={}):
        self.im, self.init, self.image = im, init, image
        mu = self.mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        mu.mem_map(STACK, 0x10000, RW)
        mu.mem_map(THIS, 0x40000, RW)
        mu.mem_map(TRAP, 0x2000, RX)
        mu.mem_write(TRAP, struct.pack("<I", NOP) * 0x400)
        code, halt = standin()
        mu.mem_write(STANDIN, code)
        # the controller object: every pointer in it leads to one stand-in object, and every function of that one to TRAP + 4 * its number
        self.this = struct.pack("<Q", THIS + 0x30000) * 0x6000
        mu.mem_write(THIS + 0x30000, struct.pack("<Q", THIS + 0x31000) * 0x200 + b"".join(struct.pack("<Q", TRAP + 4 * k) for k in range(0x3FF)))
        known, self.stood_in = {}, set()
        for pc in itertools.chain(range(init, end, 4), *inside.values()):
            fn = im.call(pc)
            if fn is not None and fn not in inside and not im.plain(fn, known):
                self.stood_in.add(fn)
        mu.hook_add(U.UC_HOOK_MEM_UNMAPPED, self.h_page)
        mu.hook_add(U.UC_HOOK_BLOCK, self.h_block, begin=BASE + init, end=BASE + end - 1)
        mu.hook_add(U.UC_HOOK_CODE, self.h_call, begin=TRAP, end=DONE - 1)
        mu.hook_add(U.UC_HOOK_CODE, self.h_answer, begin=halt, end=halt)
        for fn in self.stood_in:
            mu.hook_add(U.UC_HOOK_CODE, self.h_call, fn, begin=BASE + fn, end=BASE + fn)
        for at, n in ((BASE, SIZE), (THIS, 0x40000)):
            mu.hook_add(U.UC_HOOK_MEM_WRITE, self.h_write, begin=at, end=at + n - 1)
        self.used = {}

    def h_page(self, mu, _access, va, _n, _v, _u):
        if not BASE <= va < BASE + SIZE:
            self.r.error = "touches %#x" % va
            return False
        data, perm = self.im.page(va - BASE & ~0xFFF, self.image)
        mu.mem_map(va & ~0xFFF, 0x1000, perm)
        mu.mem_write(va & ~0xFFF, data)
        return True

    def h_block(self, mu, pc, n, _u):
        self.r.path.append((pc - BASE, n))
        if len(self.r.path) > 4000:
            mu.emu_stop()

    def h_write(self, _mu, _access, va, n, v, _u):
        if va < BASE + SIZE:
            self.used[va] = max(n, self.used.get(va, 0))
        self.r.events.append(("write", 0, va - BASE if va < BASE + SIZE else va, n, v & (1 << 8 * n) - 1))

    def h_read(self, mu, _access, va, n, _v, _u):
        if n <= 4 and va - BASE >= self.im.e.loads[1][3] and self.im.pointer(va - BASE) is None:
            self.im.size[va - BASE] = n
            self.r.asked.append((len(self.r.path), ("word", va - BASE), mu.reg_read(PC) - BASE))

    def h_call(self, mu, pc, _n, fn):
        """A function that is stood in for (fn), or one of the screen manager's: on to the stand-in."""
        self.what = ("call", fn) if fn is not None else ("manager", (pc - TRAP) // 4)
        mu.reg_write(PC, STANDIN)

    def h_answer(self, mu, _pc, _n, _u):
        """Writes the call down (who called, what, the eight argument registers, 64 bytes behind each that points into the stack) and answers."""
        *args, lr = struct.unpack("<9Q", mu.mem_read(KEPT, 72))
        kind, what = self.what
        behind = tuple(bytes(mu.mem_read(a, 64)) if STACK <= a < STACK + 0xFFC0 else b"" for a in args)
        self.r.events.append((kind, lr - BASE - 4, what, tuple(args), behind))
        if kind == "call":
            self.r.asked.append((len(self.r.path), ("answer", what), lr - BASE - 4))
            if ("region", what) in self.case:
                mu.mem_write(args[0], struct.pack("<I", self.case["region", what]))
        mu.mem_write(KEPT + 72, struct.pack("<Q", self.case.get(("answer", what), 0) if kind == "call" else 1))

    def run(self, case, reading=False):
        """Sony's function once. case: {("word", address): value, ("answer", function): value, ("region", function): value}. Words that are not
        in it hold what the file says, functions that are not in it answer 0."""
        mu, self.r, self.case = self.mu, Run(), case
        for va, n in self.used.items():
            data = self.im.page(va - BASE & ~0xFFF, self.image)[0]
            mu.mem_write(va, data[va & 0xFFF:(va & 0xFFF) + n])
        self.used = {}
        for (kind, va), v in case.items():
            if kind == "word":
                n = self.im.size[va]
                v = (v & (1 << 8 * n) - 1).to_bytes(n, "little")
                try:
                    mu.mem_write(BASE + va, v)
                except U.UcError:                                        # the first use of this page
                    self.h_page(mu, 0, BASE + va, n, 0, None)
                    mu.mem_write(BASE + va, v)
                self.used[BASE + va] = n
        mu.mem_write(STACK, bytes(0x10000))
        mu.mem_write(THIS, self.this)
        mu.mem_write(TOP + 0x1000, struct.pack("<I", 0x111))             # the screen before this one
        mu.reg_write_batch([(r, 0x1111111111110000 | i) for i, r in enumerate(X)])
        mu.reg_write_batch([(X[0], THIS), (X[1], TOP + 0x1000), (X[30], DONE), (SP, TOP)])
        hook = mu.hook_add(U.UC_HOOK_MEM_READ, self.h_read, begin=BASE, end=BASE + SIZE - 1) if reading else None
        try:
            mu.emu_start(BASE + self.init, DONE)
        except U.UcError as x:
            self.r.error = self.r.error or str(x)
        if hook is not None:
            mu.hook_del(hook)
        if mu.reg_read(PC) != DONE and not self.r.error:
            self.r.error = "does not come to its end (%#x)" % (mu.reg_read(PC) - BASE)
        self.r.end = tuple(mu.reg_read_batch([X[0]] + X[19:30] + [SP]))
        return self.r


class Body:
    """One body: its file, Sony's function in it, and where that function's inputs lie."""

    def __init__(self, name, firmware_root):
        self.name, folder = name, ROOT / "cameras" / name
        fw = catalib.load_toml(folder / "firmware.toml")
        data = catalib.read_files(fw, ["appFw.so"], catalib.firmware_dir(fw, None, firmware_root))["appFw.so"]
        writes = []
        for module in catalib.load_json(folder / (FEATURE + ".json"))["target"]["modules"]:
            for op in module["ops"]:
                need(op["space"] == "app" and op["file"] == "appFw.so" and op["op"] in ("guard", "write"), "an operation this emulator does not know")
                at, was = int(op["addr"], 16), bytes.fromhex(op["bytes"] if op["op"] == "guard" else op["old"])
                need(data[at:at + len(was)] == was, "appFw.so does not hold the bytes guarded at %#x" % at)
                if op["op"] == "write":
                    writes.append((at, bytes.fromhex(op["new"])))
        need(len(writes) == 2 and all(len(new) == 4 for _at, new in writes), "the file does not change two instructions")
        self.places = [at for at, _new in writes]
        self.im = im = Image(data, {0: [], 1: writes, 2: [(at, struct.pack("<I", NOP)) for at in self.places]})
        need(im.e.first_is_flat, "appFw.so's first part is not loaded at its file offset")
        self.init, self.end = im.function(self.places)
        self.targets = [flow(struct.unpack("<I", new)[0], at)[0] for at, new in writes]
        self.stock = Cam(im, self.init, self.end, 0)
        self.names = self.inputs()
        self.start = [self.reach(self.places[0], self.case(key=0)), self.reach(self.places[1], self.case(key=3, type=IMAGE))]
        self.ee = self.tested()
        self.opener()

    def case(self, base=None, **values):
        """A case with some of the named inputs set."""
        return {**(base or {}), **{self.names[k]: v for k, v in values.items()}}

    def own(self, i):
        """What an input is when a case does not name it."""
        return self.im.word(i[1]) if i[0] == "word" else 0

    def inputs(self):
        """{Sony's own name in its log lines: input}. Each word the function reads gets a number of its own; the log lines show where it went."""
        words = sorted({i[1] for _n, i, _pc in self.stock.run({}, True).asked if i[0] == "word"})
        need(len(words) < 255, "more words than numbers")
        marks = {("word", va): 0x5A000001 + k for k, va in enumerate(words)}
        first = self.stock.run(marks)
        logged, names = self.logged(first), {}
        for k in ("key", "type", "dst", "setting", "nw_rst"):
            v = logged.get(k, 0) & 0xFF
            need(0 < v <= len(words), "Sony's log line does not show the value %s" % k)
            names[k] = "word", words[v - 1]
        # the camera's own region is no setting: a function writes it to the stack. Which one: the last one whose number the log line shows
        for e in reversed(first.events):
            if e[0] == "call" and STACK <= e[3][0] < TOP and self.logged(self.stock.run({**marks, ("region", e[2]): 0x5B})).get("default") == 0x5B:
                names["default"] = "region", e[2]
                return names
        raise catalib.Refused("no function hands over the camera's own region")

    def logged(self, run):
        """{name: value} of everything Sony's log lines say in a run ("dst:%08x, setting:%08x ...", the arguments in order)."""
        out = {}
        for e in run.events:
            fmt = e[0] == "call" and self.im.text(e[3][0])
            if fmt and fmt.startswith(b"%s%s(%d) "):
                fields = re.findall(rb"(\w+):%0\dx|%[sd]", fmt)
                out.update((k.decode(), v & 0xFFFFFFFF) for k, v in zip(fields, e[3][1:]) if k)
        return out

    def reach(self, place, case):
        """A case in which Sony's code comes to `place`: the message's own condition, and as few other inputs as it takes."""
        case = self.case(case, dst=1, nw_rst=0, setting=0, default=1)
        fixed, todo = set(self.names.values()), [case]
        for _round in range(3):
            following = []
            for c in todo:
                r = self.stock.run(c, True)
                if r.at(place):
                    return c
                for i in self.asked(r):
                    if i not in fixed and i not in c and i[0] != "region":
                        d = {**c, i: 1}
                        if self.stock.run(d).at(place):
                            return d
                        following.append(d)
            todo = following
        raise catalib.Refused("no case found in which Sony's code comes to %#x" % place)

    def asked(self, run, since=()):
        """The inputs a run used, in order; with `since`, only those used once it had come to one of these places."""
        start = min((k for k, (pc, _n) in enumerate(run.path) if pc in since), default=0)
        return list(dict.fromkeys(i for k, i, _pc in run.asked if k > start))

    def tested(self):
        """The word both places test (the last one read before them): 0 while the camera is already taking a picture."""
        words = {i for place, c in zip(self.places, self.start) for _n, i, pc in self.stock.run(c, True).asked if i[0] == "word" and pc == place - 12}
        need(len(words) == 1, "the two places do not test one and the same word")
        return words.pop()

    def opener(self):
        """Has the function that opens the two screens run as well: it is the first one called after each place, and has the controller do it."""
        first = []
        for place, c in zip(self.places, self.start):
            events = self.stock.run({**c, self.ee: 0}).events
            last = max(n for n, e in enumerate(events) if e[1] == place - 4)                 # the call right before the place
            first.append(next(e for e in events[last + 1:] if e[0] == "call"))
        need(len({e[2] for e in first}) == 1 and all(e[3][0] == THIS for e in first), "the two places do not open their screens in one way")
        fn = first[0][2]
        code = self.im.after(fn)
        calls = [self.im.call(pc) for pc in sorted(code) if self.im.call(pc) is not None]
        need(len(calls) == 2, "the function that opens the screens is not as on the other bodies")
        inside = {fn: code, calls[1]: self.im.after(calls[1])}           # its first call asks whether they may be opened yet; the second does it
        self.may_open, self.opening = ("answer", calls[0]), set().union(*inside.values())
        self.start = [{**c, self.ee: 1, self.may_open: 1} for c in self.start]
        self.cams = [Cam(self.im, self.init, self.end, image, inside) for image in range(3)]

    def rest(self, run):
        """What a run called and wrote, without the opening of the two screens."""
        return [e for e in run.events if e[1] not in self.opening]


class Check:
    """All cases of one body."""

    def __init__(self, body):
        self.b, self.done, self.bad, self.starts, self.due = body, set(), [], {}, 0             # starts: {start key: types} with the message
        self.with_it, self.without, self.changed, self.after = set(), set(), set(), set()      # blocks run, stock and changed; instructions
        self.shown, self.other, self.instead = {0: set(), 1: set()}, set(), set()              # screens opened

    def show(self, case):
        names = {v: k for k, v in self.b.names.items()}
        names.update({self.b.ee: "ee", self.b.may_open: "may open"})
        return ", ".join("%s=%d" % (names.get(i, "%s %#x" % i), v) for i, v in sorted(case.items(), key=str) if v or i in names)

    def one(self, case):
        """Runs one case with both images and compares them. Returns the changed run, or None when the case has been run before."""
        b, k = self.b, frozenset((i, v) for i, v in case.items() if v != self.b.own(i))
        if k in self.done:
            return None
        self.done.add(k)
        stock, new = b.cams[0].run(case), b.cams[1].run(case)
        place = next((p for p in b.places if stock.at(p)), None)
        due = place is not None and case.get(b.ee, 0) != 0
        should = b.cams[0].run({**case, b.ee: 0}) if due else stock      # what Sony's code does by itself, or no difference at all
        if stock.error or new.error or should.error:
            self.bad.append("the run stops (%s): %s" % (stock.error or new.error or should.error, self.show(case)))
        elif not new.same(should):
            self.bad.append("%s: %s" % ("not as in Sony's own skip" if due else "a difference without the message", self.show(case)))
        self.changed |= new.blocks()
        self.without |= should.blocks()
        self.other |= set(should.screens())
        if due:
            self.due += 1
            self.with_it |= stock.blocks()
            self.after |= {pc for a, n in new.path for pc in range(a, a + n, 4)}
            self.starts.setdefault(case.get(b.names["key"], 0), set()).add(case.get(b.names["type"], 0))
            self.instead.add(new.screens())
            if new.same(stock):
                self.bad.append("CONTROL: the message is not seen with the stock bytes: %s" % self.show(case))
            if case.get(b.names["setting"], 0) in self.shown and case.get(b.may_open, 0):
                self.shown[case.get(b.names["setting"], 0)].update(stock.screens())
                if stock.screens()[:1] != new.screens()[:1] or b.rest(stock) != b.rest(new):
                    self.bad.append("more than the message is gone: %s" % self.show(case))
        return new

    def all(self):
        b = self.b
        # every start key and type; every mixture of what Sony's own condition looks at
        for key in KEYS:
            for kind in TYPES:
                for start in b.start:
                    self.one(b.case(start, key=key, type=kind))
        for key in range(4):
            for kind in TYPES:
                for bits in range(32):
                    v = [bits >> n & 1 for n in range(5)]
                    self.one({**b.case(b.start[0], key=key, type=kind, dst=v[0], setting=v[1], default=v[2], nw_rst=v[3]), b.ee: v[4]})
        # from each start that brings the message: every other input, one at a time. A case that leads to new code is a start of its own: from
        # there, the inputs it had not used before, and those used after the changed instruction
        todo, seen, fixed = [(c, None) for c in b.start + [b.case(b.start[1], key=1)]], set(), {b.names["key"], b.names["type"]}
        while todo:
            c, known = todo.pop(0)
            r = b.cams[1].run(c, True)
            seen |= r.blocks()
            used = b.asked(r)
            for i in used if known is None else [i for i in used if i not in known or i in b.asked(r, b.places)]:
                for v in (0, 1, 2):
                    if i not in fixed and c.get(i, b.own(i)) != v:
                        r = self.one({**c, i: v})
                        if r is not None and any(r.at(p) for p in b.places) and r.blocks() - seen:
                            seen |= r.blocks()
                            todo.append(({**c, i: v}, set(used)))
        self.others = [self.only_when_it_agrees(c) for c in b.start]
        return self.verdict()

    def only_when_it_agrees(self, start):
        """The screens Sony's code can open from this start when the selector agrees with the region, and the changed code does not open with the
        message due. Found the same way; each case with the message due is compared as well."""
        b, found, seen, todo = self.b, set(), set(), [(self.b.case(start, setting=1), set())]
        while todo:
            c, known = todo.pop(0)
            r = b.cams[0].run(c, True)
            seen |= r.blocks()
            used = b.asked(r)
            for i in used:
                for v in (0, 1, 2):
                    if i not in known and i not in (*b.names.values(), b.ee, b.may_open) and c.get(i, b.own(i)) != v:
                        agrees, due = b.cams[0].run({**c, i: v}), b.case({**c, i: v}, setting=0)
                        new = self.one(due) or b.cams[1].run(due)
                        if any(new.at(p) for p in b.places):
                            found |= set(agrees.screens()) - set(new.screens())
                        if agrees.blocks() - seen:
                            seen |= agrees.blocks()
                            todo.append(({**c, i: v}, set(used)))
        return sorted(found)

    def verdict(self):
        b, bad = self.b, self.bad
        only = self.with_it - self.without                               # the code that runs for the message and for nothing else
        message = [sorted(self.shown[v] - self.other) for v in (0, 1)]   # and the screens
        if not {p + 4 for p in b.places} <= {pc for pc, _n in only}:
            bad.append("CONTROL: the message does not come at both places")
        if [len(m) for m in message] != [1, 1] or message[0] == message[1]:
            bad.append("CONTROL: not one message screen for NTSC and one for PAL: %s" % message)
        if self.changed & only:
            bad.append("with the change the message's own code runs (%#x)" % min(self.changed & only)[0])
        if {s for screens in self.instead for s in screens} & set(message[0] + message[1]):
            bad.append("with the change a message screen is opened")
        named = [pc for pc in range(b.init, b.end, 4) for w in [b.im.e.u32(pc)] if w & 0xFFE00000 == 0x52800000 and w >> 5 & 0xFFFF in message[0] + message[1]]
        if len(named) != 4 or not all(any(pc in range(at, at + n, 4) for at, n in only) for pc in named):      # mov wN, #number
            bad.append("the message's screens are named in other code as well: %s" % ", ".join("%#x" % pc for pc in named))
        for start in b.start:
            if b.cams[2].run(start).same(b.cams[0].run({**start, b.ee: 0})):
                bad.append("CONTROL: a wrong change is not seen: %s" % self.show(start))
            # a camera whose selector agrees with its region, with nothing else to show
            new, agrees = b.cams[1].run(start), b.cams[0].run(b.case(start, setting=1))
            if agrees.error or any(agrees.at(p) for p in b.places) or (new.screens(), new.written()) != (agrees.screens(), agrees.written()):
                bad.append("not as with a selector that agrees with the region: %s" % self.show(start))
        left = sorted(set().union(*(b.im.after(t) for t in b.targets)) - self.after)
        if left:
            bad.append("%d instruction(s) that can follow a changed one have not been run, the first at %#x" % (len(left), left[0]))
        return dict(name=b.name, bad=bad, cases=len(self.done), due=self.due, init=b.init, places=b.places, message=message, starts=self.starts,
                    instead=sorted(self.instead), others=self.others)


def check(name, firmware_root):
    try:
        t = time.time()
        out = Check(Body(name, firmware_root)).all()
        return dict(out, seconds=time.time() - t)
    except catalib.Refused as x:
        return dict(name=name, bad=[str(x)], cases=0, due=0)


def starts_text(starts):
    """Which starts bring the message, in words: "key 0, any type; key 1, 2, 3, type 3 only"."""
    by = {}
    for key, kinds in sorted(starts.items()):
        by.setdefault("any type" if len(kinds) == len(TYPES) else "type %s only" % ", ".join("%d" % k for k in sorted(kinds)), []).append("%d" % key)
    return "; ".join("key %s, %s" % (", ".join(keys), kinds) for kinds, keys in by.items())


def main(argv=None):
    have = sorted("%s/%s" % p.parts[-3:-1] for p in (ROOT / "cameras").glob("*/*/%s.json" % FEATURE))
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("body", nargs="*", help="a camera and firmware, such as ILCE-7M4/6.02 (all of them without one)")
    ap.add_argument("--firmware-root", required=True, help="a folder holding extracted updates, each under its firmware.toml extracted_as name")
    ap.add_argument("--jobs", type=int, default=5, help="how many bodies to run side by side")
    ap.add_argument("--list", action="store_true", help="also print the places and the screens")
    a = ap.parse_args(argv)
    for name in a.body:
        if name not in have:
            ap.error("%s has no file of this feature; these have: %s" % (name, ", ".join(have)))
    failed = cases = due = 0
    starts = {}
    with concurrent.futures.ProcessPoolExecutor(max(1, a.jobs)) as pool:
        for r in pool.map(check, a.body or have, [a.firmware_root] * len(a.body or have)):
            failed, cases, due = failed + bool(r["bad"]), cases + r["cases"], due + r["due"]
            if "starts" in r:
                starts.setdefault(starts_text(r["starts"]), []).append(r["name"])
            if r["bad"]:
                print("FAIL %-14s %d case(s)" % (r["name"], r["cases"]))
                for text in r["bad"][:12] + (["... and %d more" % (len(r["bad"]) - 12)] if len(r["bad"]) > 12 else []):
                    print("     " + text)
            else:
                print("PASS %-14s %4d cases: message due in %d, never opened, each time exactly as when Sony leaves it out; %d others unchanged (%.0f s)"
                      % (r["name"], r["cases"], r["due"], r["cases"] - r["due"], r["seconds"]))
            if a.list and "init" in r:
                print("     function %#x, places %s; message screens NTSC %s, PAL %s; opened with the change: %s" % (
                    r["init"], ", ".join("%#x" % p for p in r["places"]), *("/".join("%#x" % m for m in ms) for ms in r["message"]),
                    ", ".join("+".join("%#x" % x for x in pair) or "none yet" for pair in r["instead"])))
                print("     other notices that only a camera whose selector agrees can get here: first place %s; second place %s" % tuple(
                    ", ".join("%#x" % x for x in some) or "none" for some in r["others"]))
            sys.stdout.flush()
    for text, names in starts.items():
        print("Sony's own code wants the message at a start with %s (%s)" % (text, "all of them" if len(names) == len(a.body or have) else ", ".join(names)))
    if starts:
        print("(key 3 = power switch; type %d = woken from sleep, type %d = started from the stored image)" % (WOKEN, IMAGE))
    print("%s: %d bodies, %d failed; %d cases, %d of them with the message" % ("FAILED" if failed else "OK", len(a.body or have), failed, cases, due))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
