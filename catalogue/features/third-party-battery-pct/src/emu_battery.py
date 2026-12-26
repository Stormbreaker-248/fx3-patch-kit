# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""emu_battery.py: a body's battery displays, run on the computer as Sony made them and with this feature's records, and compared.

    python catalogue/features/third-party-battery-pct/src/emu_battery.py MODEL/FIRMWARE --firmware DIR [--only GROUP ...]

For the bodies of variant pct_3_screens (FX3, FX3A, FX30). It needs the unicorn package and the body's extracted update.

What runs is the camera's own program (appFw.so), loaded as the camera loads it: its start-up functions (they fill the tables of types,
sizes and places), the function that makes a screen's parts from its rows, the ones that copy what the camera knows of the battery, the
ones that turn that into a picture and a number, and each display's own update. The records are the ones in the catalogue's file, applied
the way the start-up loader applies them: guards and old bytes first, then every write in its order, the block at an address the program
does not know. Two things are not the camera's: the widget library, which is another file (here: functions that note each part's place,
size, picture and text), and the battery, which is what this script writes where the program keeps it.

What is compared is what can be seen: every picture and text that is shown, with its place on the screen, its size, its picture's number
or its text, value and style. The pictures themselves are not drawn: a size is Sony's own size for that kind of battery picture.

The groups:
  records   the records fit the file, and Sony's battery caution is not among what they change
  menus     every screen that has its battery as a plain picture (playback, menus): made by Sony's function, in every state of the battery
  movie     every battery display of Sony's own (movie, the status screen), in every size and mode Sony's code knows
  text      the screens that show the percentage as text beside a plain battery
  list      the battery in the list of shooting settings, which goes past the block's way in
  changes   one display through a long row of changes of battery, against a fresh one in each state; and records applied while a screen is on
  caution   Sony's battery caution, run before and after: the same question, the same answer, the same dialog
  controls  the comparison itself: wrong changes, each of which must be noticed

In every group but `caution` and `controls` a write to what the camera knows of the battery is an error too: the displays only read it.
PASS or FAIL for each group, and exit code 1 when one failed. All of it takes two to three minutes for a body.
"""

import argparse
import itertools
import random
import struct
import sys
import time
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import battery_screens as B  # noqa: E402
import catalib  # noqa: E402

# where things are in the emulated camera: the program, the traps its imports lead to, the loader's code slot, a screen, a stack, memory
BASE, TRAP, SLOT, VIEW, STACK, HEAP, STOP = (0x5500000000, 0x6000000000, 0x7F00000000, 0x7300000000, 0x7000000000, 0x7100000000, 0x7200000000)
RX, RW, RO = U.UC_PROT_READ | U.UC_PROT_EXEC, U.UC_PROT_READ | U.UC_PROT_WRITE, U.UC_PROT_READ
X = [A.UC_ARM64_REG_X0 + k for k in range(29)] + [A.UC_ARM64_REG_X29, A.UC_ARM64_REG_X30]
S = [A.UC_ARM64_REG_S0 + k for k in range(4)]
PAGE, ROW, SPOIL = 0x1000, 0x58, STOP + 0x100
SIZES = ((49, 32), (28, 17), (65, 32), (65, 32), (65, 32))            # Sony's battery pictures, by the display's size: width, height
SHOWN, HIDDEN = 2, 3

# more of Sony's routines, only for this script: as battery_screens.CODE
MORE = {
    # 0x2178fec  what the camera knows of the battery, for a header line's picture
    "fill_header": (216, 180, "612600f9000840b9605200b9e00315aa",
        "2be0e458006a8bf1473af7c795d95fc85453a4ffdf6885b617f3b62dc39277b7"),
    # 0x2179174  the same, for the percentage as text
    "fill_text": (188, 152, "611203b8001040b8602203b8e00315aa",
        "823ebbc3f5c8fca1ace762e8ce61532074bdf68c3ee095682263dd045b536201"),
}


class Wrong(Exception):
    """Something the camera would not have got through."""


# ---------------------------------------------------------------- the camera

class Program(B.File):
    """appFw.so as the camera's loader puts it in memory: its pointers set, each import led to a trap of its own."""

    def __init__(self, data):
        super().__init__(data)
        self.names, self.pages, number = [], {}, {}
        def put(at, value):
            self.pages.setdefault(at & -PAGE, []).append((at & (PAGE - 1), value))
        for at, to in self.points.items():
            put(at, BASE + to)
        symbols, strings = self.off(self.tags[6]), self.off(self.tags[5])
        for table, size in ((7, 8), (23, 2)):
            o = self.off(self.tags[table])
            for at, info, add in struct.iter_unpack("<QQq", data[o:o + self.tags[size]]):
                if info == 0x403:
                    continue
                name, _i, _o, section, value, _n = struct.unpack_from("<IBBHQQ", data, symbols + 24 * (info >> 32))
                if section:
                    put(at, BASE + value + add)
                    continue
                name = data[strings + name:data.index(b"\0", strings + name)].decode()
                if name not in number:
                    number[name] = len(self.names)
                    self.names.append(name)
                put(at, TRAP + 16 * number[name] + add)
        self.fixed = next((p[3], p[3] + p[6]) for p in self.ph if p[0] == 0x6474E552)     # read-only once the pointers are set

    def page(self, va):
        """(bytes, protection) of the page at `va` (an address in the file), or None."""
        for n, p in enumerate(self.loads):
            lo, hi = p[3] & -PAGE, (p[3] + p[6] + PAGE - 1) & -PAGE
            if lo <= va < hi:
                end = min(va + PAGE, p[3] + p[5])
                out = bytearray(self.d[p[2] + va - p[3]:p[2] + end - p[3]] if end > va else b"").ljust(PAGE, b"\0")
                for o, v in self.pages.get(va, ()):
                    struct.pack_into("<Q", out, o, v & (1 << 64) - 1)
                return bytes(out), RX if n == 0 else RO if self.fixed[0] <= va < self.fixed[1] else RW
        return None


W, CW, SP, IM = "_ZN2ux6wgtsys6Widget", "_ZNK2ux6wgtsys6Widget", "_ZN2ux6gfxeng6Sprite", "ux6gfxeng16ImageElementBase"


class Camera:
    """The program in an emulated processor, with a widget library that only takes notes."""

    def __init__(self, program, places):
        self.p, self.at = program, places
        self.mu = mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        self.maps, self.heap, self.other = set(), HEAP + 0x100, set()
        self.parts, self.sprites, self.cells, self.written, self.log = {}, {}, {}, [], []
        n = len(program.names)
        for at, size, prot in ((TRAP, 16 * n, RX), (STACK, 0x100000, RW), (HEAP, 0x4000000, RW), (STOP, PAGE, RX), (VIEW, 0x1000000, RW), (SLOT, 0x10000, RX)):
            mu.mem_map(at, (size + PAGE - 1) & -PAGE, prot)
        mu.mem_write(SPOIL, struct.pack("<18I", *(0xD2975A00 | k for k in range(1, 18)), 0xD65F03C0))     # mov xk, #0xbad0 for x1 to x17; ret
        mu.hook_add(U.UC_HOOK_CODE, self.trap, begin=TRAP, end=TRAP + 16 * n)
        mu.hook_add(U.UC_HOOK_MEM_UNMAPPED, lambda _m, _k, va, size, _v, _d: self.need(va) and self.need(va + size - 1))
        mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, 3 << 20)                    # floating point on
        mu.reg_write(A.UC_ARM64_REG_TPIDR_EL0, STACK + 0x1000)
        self.library = self.stand_ins()

    # memory
    def need(self, va):
        page = va & -PAGE
        if page in self.maps:
            return True
        got = self.p.page(page - BASE) if page >= BASE else None
        if not got:
            return False
        self.mu.mem_map(page, PAGE, got[1])
        self.mu.mem_write(page, got[0])
        self.maps.add(page)
        return True

    def rd(self, va, n):
        if BASE <= va < TRAP:
            for page in range(va & -PAGE, va + n, PAGE):
                self.need(page)
        return bytes(self.mu.mem_read(va, n))

    def wr(self, va, b):
        if BASE <= va < TRAP:
            for page in range(va & -PAGE, va + len(b), PAGE):
                self.need(page)
        self.mu.mem_write(va, bytes(b))

    def i32(self, va):
        return struct.unpack("<i", self.rd(va, 4))[0]

    def u32(self, va):
        return struct.unpack("<I", self.rd(va, 4))[0]

    def u64(self, va):
        return struct.unpack("<Q", self.rd(va, 8))[0]

    def w32(self, va, v):
        self.wr(va, struct.pack("<I", v & 0xFFFFFFFF))

    def room(self, n):
        self.heap, at = (self.heap + n + 31) & -16, self.heap
        return at

    def text(self, va):
        out = b""
        while not out.endswith(b"\0") and len(out) < 200:
            out += self.rd(va + len(out), 1)
        return out[:-1].decode("ascii", "replace")

    # calls
    def call(self, va, *args, stop=STOP, steps=50_000_000):
        """Run the function at `va` as the program would: it must come back with the stack and the kept registers as they were."""
        mu, keep = self.mu, {k: 0x5A5A0000 + k for k in range(19, 29)}
        self.log.clear()
        for k, v in keep.items():
            mu.reg_write(X[k], v)
        for k in range(8):
            mu.reg_write(X[k], args[k] & (1 << 64) - 1 if k < len(args) else 0)
        mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x80000)
        mu.reg_write(X[30], stop)
        try:
            mu.emu_start(va, stop, count=steps)
        except U.UcError as e:
            raise Wrong("%s at %#x, called from %#x" % (e, mu.reg_read(A.UC_ARM64_REG_PC) - BASE, mu.reg_read(X[30]) - BASE))
        if mu.reg_read(A.UC_ARM64_REG_PC) != stop:
            raise Wrong("%#x does not end" % (va - BASE))
        if mu.reg_read(A.UC_ARM64_REG_SP) != STACK + 0x80000 or any(mu.reg_read(X[k]) != v for k, v in keep.items()):
            raise Wrong("%#x does not keep the registers it must keep" % (va - BASE))
        return mu.reg_read(X[0])

    def a(self, k):
        return self.mu.reg_read(X[k])

    def f(self, k):
        return struct.unpack("<f", struct.pack("<I", self.mu.reg_read(S[k]) & 0xFFFFFFFF))[0]

    def back(self, v=0):
        """Return from a stand-in, by way of a few instructions that spoil every register a call may spoil."""
        self.mu.reg_write(X[0], int(v) & (1 << 64) - 1)
        self.mu.reg_write(A.UC_ARM64_REG_PC, SPOIL)

    def back_f(self, v):
        self.mu.reg_write(S[0], struct.unpack("<I", struct.pack("<f", v))[0])
        self.back()

    def instead(self, va, f):
        """Python in place of the program's function at `va` (an address in the file)."""
        return self.mu.hook_add(U.UC_HOOK_CODE, lambda _m, _a, _s, _d: f(), begin=BASE + va, end=BASE + va)

    def trap(self, _mu, at, _size, _d):
        name = self.p.names[(at - TRAP) // 16]
        self.log.append((name,) + tuple("memory" if HEAP <= v < STOP else v for v in (self.a(0), self.a(1), self.a(2))))
        do = self.library.get(name)
        if do:
            do()
        else:
            self.other.add(name)
            self.back()

    # the widget library: a part's place, size, mode and parent; a sprite's picture, place and window
    def part(self, w):
        return self.parts.setdefault(w, {"at": (0.0, 0.0), "size": (0.0, 0.0), "mode": SHOWN, "parent": None, "sprites": []})

    def sprite(self, s):
        """A sprite nobody has given a picture counts as something that is seen: what the library shows there is not known here."""
        return self.sprites.setdefault(s, {"picture": None, "at": (0.0, 0.0), "window": (0.0, 0.0)})

    def pair(self, va):
        return struct.unpack("<ff", self.rd(va, 8))

    def stand_ins(self):
        def new():
            self.parts.pop(self.a(0), None)
            self.part(self.a(0))
            self.back()

        def set_(what, value):
            def do():
                self.part(self.a(0))[what] = value()
                self.back()
            return do

        def place_of():
            w = self.a(0)
            if w not in self.cells:
                self.cells[w] = self.room(16)
            cell = self.cells[w]
            self.wr(cell, struct.pack("<ff", *self.part(w)["at"]))
            self.back(cell)

        def add_sprite():
            have = self.part(self.a(0))["sprites"]
            if self.a(1) not in have:
                have.append(self.a(1))
            self.back()

        def set_sprite(what, value, only=None):
            def do():
                if only is None or self.a(1) & 0xFFFF == only:
                    self.sprite(self.a(0))[what] = value()
                self.back()
            return do

        def vector():
            self.wr(self.a(0), struct.pack("<ff", self.f(0), self.f(1)))
            self.back(self.a(0))

        def picture_size():
            w, h = self.size_of(self.a(0) & 0xFFFFFFFF)
            self.wr(self.a(1), struct.pack("<H", w))
            self.wr(self.a(2), struct.pack("<H", h))
            self.back()

        def copy():
            if self.a(2):
                self.wr(self.a(0), self.rd(self.a(1), self.a(2)))
            self.back(self.a(0))

        def fill():
            if self.a(2):
                self.wr(self.a(0), bytes([self.a(1) & 0xFF]) * self.a(2))
            self.back(self.a(0))

        def stop():
            words = [self.text(v) if self.need(v) and BASE <= v < TRAP else v for v in (self.a(k) for k in range(3))]
            raise Wrong("Sony's own check failed: %r" % (words,))

        colour = self.room(16)

        def timer():
            cell = self.room(16)
            self.w32(cell, 0x100 + len(self.cells))
            self.back(cell)

        w = lambda: self.part(self.a(0))
        lib = {
            W + "C2Ev": new,
            W + "11setLocalPosERKNS_4core7Vector2E": set_("at", lambda: self.pair(self.a(1))),
            CW + "11getLocalPosEv": place_of,
            W + "7setSizeEff": set_("size", lambda: (self.f(0), self.f(1))),
            CW + "8getWidthEv": lambda: self.back_f(w()["size"][0]),
            CW + "9getHeightEv": lambda: self.back_f(w()["size"][1]),
            CW + "7getModeEv": lambda: self.back(w()["mode"]),
            W + "9setParentERNS0_10WidgetBaseE": set_("parent", lambda: self.a(1)),
            W + "10initSpriteERNS_6gfxeng6SpriteEt": add_sprite,
            "_ZN2ux4core7Vector2C1Eff": vector,
            "_ZN2" + IM + "8setImageEjh": set_sprite("picture", lambda: self.a(1) & 0xFFFFFFFF),
            "_ZNK2" + IM + "8getImageEv": lambda: self.back(self.sprite(self.a(0))["picture"] or 0),
            "_ZN2ux6gfxeng7Element11setLocalPosERKNS_4core7Vector2E": set_sprite("at", lambda: self.pair(self.a(1))),
            SP + "11setRectSizeEtff": set_sprite("window", lambda: (self.f(0), self.f(1)), 0),
            SP + "11setRectSizeEtffffb": set_sprite("window", lambda: (self.f(0), self.f(1)), 0),
            "_ZNK2ux6gfxeng6Sprite12getRectColorEt": lambda: self.back(colour),
            "_ZN2ux6resmgr15ResourceManager12getImageSizeEjRtS2_": picture_size,
            "_ZN2ux6wgtsys10WidgetBase8addTimerENS0_9TimerTypeEjRKNS_4core2IDE": timer,
            "_ZN2ux4core2ID14genIDForSystemEj": lambda: self.back(self.a(0) & 0xFFFFFFFF),
            "_ZNK2ux4core2IDeqES1_": lambda: self.back(self.u32(self.a(0)) == self.a(1) & 0xFFFFFFFF),
            "_ZNK2ux4core2IDneES1_": lambda: self.back(self.u32(self.a(0)) != self.a(1) & 0xFFFFFFFF),
            "memcpy": copy, "memmove": copy, "memset": fill, "strlen": lambda: self.back(len(self.text(self.a(0)))),
            "malloc": lambda: self.back(self.room(self.a(0))), "_Znwm": lambda: self.back(self.room(self.a(0))),
            "printf": stop, "usleep": stop,                            # Sony's program prints and waits only when one of its own checks failed
        }
        for n in "01":
            lib[W + "7setModeENS%s_10WidgetModeE" % n] = set_("mode", lambda: self.a(1) & 0xFFFFFFFF)
        return lib

    def size_of(self, picture):
        """Sony's sizes for the battery pictures of the display's own table; one size for every other picture."""
        if not hasattr(self, "sizes"):
            self.sizes = {self.p.u32(self.at["pictures"] + 4 * k): SIZES[k // 12] for k in range(59, -1, -1)}
        return self.sizes.get(picture, (32, 32))


# ---------------------------------------------------------------- a body, its records, its screens

class Body:
    def __init__(self, camera, firmware):
        self.name = camera
        vd = catalib.version_dir(camera)
        self.doc = catalib.load_json(vd / (B.FEATURE + ".json"))
        i = self.doc["inputs"]
        B.need(i.get("variant") == B.VARIANT, "%s: this script is for the bodies of variant %s" % (camera, B.VARIANT))
        self.p = p = Program(catalib.read_files(catalib.load_toml(vd / "firmware.toml"), ["appFw.so"], firmware)["appFw.so"])
        self.at = {k: int(v, 16) for k, v in i["at"].items()}
        self.code = {n: B.routine(p, n) for n in B.CODE}
        self.code.update({n: B.routine(p, n, MORE) for n in MORE})
        self.types = B.type_list(p)
        self.hooks = {k: int(v, 16) for k, v in i["hooks"].items()}
        self.does = {"picture": None, "text": None}
        self.ops = [o for m in self.doc["target"]["modules"] for o in m["ops"]]
        self.start = [p.points[at] for at in range(p.tags[25], p.tags[25] + p.tags[27], 8) if at in p.points]

    def camera(self):
        """A started camera: Sony's start-up functions have run."""
        c = Camera(self.p, self.at)
        for at in (0x20, 0xE4):                                            # lock and unlock: there is one thread here
            c.instead(B.called(self.p, self.code["fill"] + at), c.back)
        self.skipped = 0
        for f in self.start:
            try:
                c.call(BASE + f, steps=2_000_000)
            except Wrong:
                self.skipped += 1                                          # it wants another library: nothing the displays read
        c.parts.clear()
        c.sprites.clear()
        fill, head = self.code["fill"], self.code["fill_header"]
        c.item = {n: c.call(BASE + B.called(self.p, at)) for n, at in {
            "percent": fill + 0x24, "slot": fill + 0x44, "foreign": fill + 0x60, "valid": fill + 0x80, "plug": fill + 0xA0, "slots": fill + 0xC0,
            "small": head + 0x84, "blink": head + 0xA0}.items()}
        for n in ("percent", "foreign", "slots"):
            if c.item[n] != BASE + self.at[n]:
                raise Wrong("the item %r is not where the block looks for it" % n)
        for n, at in c.item.items():
            c.mu.hook_add(U.UC_HOOK_MEM_WRITE, lambda mu, _k, _at, _n, _v, n: c.written.append((n, hex(mu.reg_read(A.UC_ARM64_REG_PC) - BASE))),
                          user_data=n, begin=at, end=at + (0 if n in ("foreign", "slots") else 3))
        c.answer = 0                                                       # this camera shows percentages
        c.instead(self.at["no_number"], lambda: c.back(c.answer))
        row = self.rows("battery")[0]                                      # the classes of a plain picture and a text, from a display's parts
        self.make(c, row[0])
        display = self.widget(c, row[1])
        self.does = {k: c.u64(c.u64(display + o)) - BASE for k, o in (("picture", 0x1708), ("text", 0x1718))}
        return c

    def apply(self, c, ops=None, slot=SLOT + 0x1240):
        """The records, as the start-up loader applies them; the block starts where this script puts it. Returns what takes them back."""
        def place(o):
            return slot + int(o["addr"], 16) if "alloc" in o else BASE + int(o["addr"], 16)

        def value(v):
            return int(v["off"], 16) + (BASE if "file" in v else slot if "alloc" in v else 0)
        ops = self.ops if ops is None else ops
        old = lambda o: bytes.fromhex(o["bytes"] if o["op"] == "guard" else o["old"]) if o["op"] != "ptr" else struct.pack("<Q", value(o["old"]))
        for o in ops:                                                      # the look before anything is written
            b = old(o)
            if c.rd(place(o), len(b)) != b:
                raise Wrong("the record at %s does not find its bytes" % o["addr"])
        def write(o, b):
            c.wr(place(o), b)
            c.mu.ctl_remove_cache(place(o), place(o) + len(b))

        for o in ops:
            if o["op"] != "guard":
                write(o, struct.pack("<Q", value(o["new"])) if o["op"] == "ptr" else bytes.fromhex(o["new"]))
        return lambda: [write(o, old(o)) for o in reversed(ops) if o["op"] != "guard"]

    # screens
    def table(self, row):
        """(first row, number of rows) of the screen the row at `row` belongs to."""
        p = self.p
        first, n = row - ROW * struct.unpack("<i", p.at(row + 8, 4))[0], 0
        while first + ROW * n in p.points and first + ROW * n + 0x10 in p.points and p.u32(first + ROW * n + 8) == n:
            n += 1
        return first, n

    def rows(self, kind):
        """Every row of a type in the data, in order: [(address, number, name, (x, y, w, h))]."""
        if not hasattr(self, "every"):
            p, kinds, self.every = self.p, {at: name for name, (at, _n) in self.types.items()}, {}
            lo, hi = p.loads[1][3], p.loads[1][3] + p.loads[1][5]
            for at, to in sorted((at, to) for at, to in p.points.items() if to in kinds and at + 0x10 in p.points and lo <= at < hi - ROW):
                n = p.u32(at + 8)
                if n < 1000 and at - ROW * n in p.points and p.u32(at - ROW * n + 8) == 0:       # it belongs to a screen that starts with row 0
                    self.every.setdefault(kinds[to], []).append((at, n, p.text(p.points[at + 0x10]), struct.unpack("<4i", p.at(at + 0x20, 16))))
        return self.every[kind]

    def make(self, c, row):
        """Sony's own function makes the parts of the screen that the row at `row` belongs to."""
        first, n = self.table(row)
        c.parts.clear()
        c.sprites.clear()
        c.wr(VIEW, bytes(0x5E00 + c.u32(VIEW + 0xA05DD8)))                 # what the last screen left behind: its parts, and the lists of them
        c.wr(VIEW + 0xA05000, bytes(0x13D000))
        c.call(BASE + self.code["build_screen"], VIEW, BASE + first, n)

    @staticmethod
    def widget(c, n):
        return c.u64(VIEW + 0xA05DF8 + 8 * n)

    @staticmethod
    def settings(c, n):
        return c.u64(VIEW + 0x10 + 0x18 * n + 0x10)

    def update(self, c, w):
        """What Sony's refresh of a screen does with each part. Returns the calls to the library."""
        c.call(c.u64(c.u64(w) + 0x150), w)
        calls = hash(tuple(c.log))
        c.call(c.u64(c.u64(w) + 0x158), w)
        return calls

    def look(self, c, w, s):
        """Bring display `w` up to date and look at it: (what is seen, its mode and what the update left changed in its settings, its two
        spare bytes, every part of it, the calls to the library)."""
        before = c.rd(s, 0x58)
        calls = self.update(c, w)
        after = c.rd(s, 0x58)
        left = [(hex(k), after[k]) for k in range(0x58) if before[k] != after[k] and k not in (0x2E, 0x2F)]
        return self.seen(c, w), [c.part(w)["mode"]] + left, after[0x2E:0x30], self.parts(c, w), calls

    @staticmethod
    def parts(c, w):
        """Every part of display `w`: its class and mode, and of a part that is shown also where it is, its size and its sprites. (What a hidden
        part holds is what was last shown there or what Sony's code gave it unseen, and Sony's code sets it anew before it shows it again.) Of `w`
        itself only the class and the mode: its place is compared by what is seen, and its size shows only if it cut a part off, which is
        looked at here."""
        own = c.parts[w]
        out = [(hex(c.u64(w) - BASE), own["mode"], len(own["sprites"]))]
        for q, d in c.parts.items():
            if d["parent"] == w:
                (x, y), (pw, ph), hidden = d["at"], d["size"], d["mode"] == HIDDEN
                if not hidden and d["sprites"] and not (0 <= x and 0 <= y and x + pw <= own["size"][0] and y + ph <= own["size"][1]):
                    raise Wrong("a part at %s, %s would be cut off by its display's size %s" % (d["at"], d["size"], own["size"]))
                out.append((hex(q - w), hex(c.u64(q) - BASE), d["mode"]) + (() if hidden else
                           (d["at"], d["size"], [tuple(c.sprite(k).values()) for k in d["sprites"]])))
        return out

    def battery(self, c, percent=57, foreign=0, plug=0, slots=0, slot=0, small=0, blink=0, valid=2, answer=0):
        """What the camera knows of the battery in use."""
        for n, v in (("percent", percent), ("plug", plug), ("slot", slot), ("small", small), ("blink", blink), ("valid", valid)):
            c.w32(c.item[n], v)
        for n, v in (("foreign", foreign), ("slots", slots)):
            c.wr(c.item[n], bytes([v]))
        c.answer = answer

    def show(self, c, how, settings):
        """What a screen does before a display's update: Sony copies what is known of the battery, and turns it into the display's settings."""
        fill, turn = {"header": ("fill_header", "header_picture"), "using": ("fill", "using"), "text": ("fill_text", "text_number")}[how]
        model = HEAP + 0x3F00000
        c.wr(model, bytes(0x100))
        c.call(BASE + self.code[fill], model)
        c.call(BASE + self.code[turn], model + 0x200, settings, model + 0x210, model)

    # what can be seen
    def seen(self, c, under=None):
        """Every picture and text that is shown, in the order the parts were made: under one widget, or on the whole screen."""
        out = []
        for w, d in c.parts.items():
            x = y = 0.0
            k, inside, shown = w, under is None, True
            while k in c.parts:
                q = c.parts[k]
                x, y, shown, inside = x + q["at"][0], y + q["at"][1], shown and q["mode"] != HIDDEN, inside or k == under
                k = q["parent"]
            if not shown or not inside:
                continue
            kind = c.u64(w) - BASE
            if kind == self.does["picture"]:
                for s in d["sprites"]:
                    q = c.sprite(s)
                    if q["picture"] is None:
                        out.append(("picture", "never set", x, y, 0, 0))
                    elif q["picture"] != 0xFFFFFFFF and q["window"][0]:
                        sw, sh = c.size_of(q["picture"])
                        out.append(("picture", hex(q["picture"]), x + q["at"][0], y + q["at"][1], min(q["window"][0], sw), min(q["window"][1], sh)))
            elif kind == self.does["text"]:
                s = w + 0x1B8
                if c.i32(s + 0x30) != -1:
                    out.append(("text", hex(c.u32(s + 0x30)), x, y, d["size"][0], d["size"][1], c.i32(s + 0x160), c.rd(s + 0x44, 16).hex()))
        return out


# ---------------------------------------------------------------- what is expected

def moved(seen, dx, dy):
    return [t[:2] + (t[2] + dx, t[3] + dy) + t[4:] for t in seen]


def number(state):
    """The percentage a third-party battery is to show in this state, or 0. (Written from the feature's description, not from its code.)"""
    q = {"percent": 57, "foreign": 0, "plug": 0, "slots": 0, "valid": 2, "answer": 0, **state}
    told = q["foreign"] and 1 <= q["percent"] <= 100 and q["valid"] == 2 and not q["answer"]
    return q["percent"] if told and not q["plug"] and not q["slots"] else 0


def honest(seen, state):
    """No number is shown but the battery's own, and none for a battery that reports nothing."""
    return all(t[6] == state["percent"] > 0 for t in seen if t[0] == "text")


def states(**lists):
    """Every combination of the values given for what the camera knows of the battery."""
    return [dict(zip(lists, v)) for v in itertools.product(*lists.values())]


PERCENTS = (-1, 0, 1, 9, 10, 20, 21, 50, 51, 80, 81, 99, 100, 101)
PLAIN = states(percent=PERCENTS, foreign=(0, 1), plug=(0, 1))
FEW = states(percent=(-1, 0, 1, 57, 100), foreign=(0, 1), plug=(0, 1))
QUICK = FEW + states(percent=(57,), foreign=(0, 1), slots=(0, 1), valid=(0, 2), answer=(0, 1), small=(0, 1))
# how Sony's own screens use their battery displays: size and number (0 none, 1 slot, 2 percentage), read in the code of each screen
OWN = {"No1020_BatteryLevel": (2, 2), "No571_BatteryLevel": (1, 2), "No605_BatteryLevel": (3, 2), "No48_BatteryLevel": (0, 2),
       "No48_BatteryLevelNonInfoLitium": (0, 0), "No23_BatteryLevel": (0, 2), "No24_Batteryicon": (4, 2),
       "No51_BatteryofVerticalGrip": (0, 1), "No52_BatteryofVerticalGrip": (1, 1), "No27_BatteryofVerticalGrip": (0, 1)}


class Test:
    """The groups. Every look at a display is taken twice, first of Sony's camera and then of the changed one, by the same steps."""

    def __init__(self, body):
        self.b = body
        self.c = body.camera()
        self.plain = [r for r in body.rows("icon") if r[3] in B.PLACES]
        self.own = body.rows("battery")
        self.texts = [r for r in body.rows("string") if r[2].endswith(("_BatteryRemaining", "_BatterySpace"))]
        self.small = self.beside()

    def beside(self):
        """{percentage: (what Sony's own small display (size 1) shows of Sony's battery, seen from its picture; its parts)}: the look the
        feature gives."""
        b, c, out = self.b, self.c, {}
        row = next(r for r in self.own if r[2] == "No571_BatteryLevel")
        b.make(c, row[0])
        w, s = b.widget(c, row[1]), b.settings(c, row[1])
        for n in range(1, 101):
            b.battery(c, percent=n)
            b.show(c, "using", s)
            c.w32(s + 0x44, 1)
            c.w32(s + 0x40, 2)
            look, _left, _spare, parts, _calls = b.look(c, w, s)
            B.need([t[0] for t in look] == ["picture", "text"] and look[1][6] == n, "Sony's own small display shows picture and number")
            out[n] = moved(look, -look[0][2], -look[0][3]), parts
        return out

    def expected(self, n, row):
        """What a display in the place of `row` shows with the feature's look and the percentage `n`."""
        return moved(self.small[n][0], min(row[3][0], 575) - 3, row[3][1] + 7)

    def both(self, look, ops=None):
        """(what `look` sees on Sony's camera, what it sees with the records applied)."""
        self.c.written.clear()
        before = look()
        back = self.b.apply(self.c, ops)
        try:
            after = look()
        finally:
            back()
        if self.c.written:
            raise Wrong("a display writes what the camera knows of the battery: %s" % sorted(set(self.c.written))[:4])
        return before, after

    # each group returns (number of things compared, [what is wrong])
    def records(self, ops=None):
        b, c = self.b, self.c
        ops = b.ops if ops is None else ops
        bad, code = [], {n: (at, B.CODE[n][0]) for n, at in b.code.items() if n in B.CODE}
        look = lambda: {n: c.rd(BASE + at, size) for n, (at, size) in code.items()}
        before = look()
        back = b.apply(c, ops)
        after = look()
        back()
        words = {int(v, 16) for v in b.doc["inputs"]["pct_sites"]}
        for n, (at, _size) in code.items():
            other = {at + k & -4 for k, (x, y) in enumerate(zip(before[n], after[n])) if x != y}
            if other - words or n.startswith("caution") and other:
                bad.append("Sony's routine %s is changed at %s" % (n, ", ".join(map(hex, sorted(other - words or other)))))
        if look() != before:
            bad.append("taking the records back does not bring Sony's bytes back")
        in_file = [o for o in ops if "file" in o and o["op"] != "guard"]
        if len(in_file) != 5 or {int(o["addr"], 16) for o in in_file} != words | set(b.hooks.values()):
            bad.append("the records write in the program at %s" % [o["addr"] for o in in_file])
        for o in in_file:
            if o["op"] == "ptr" and "alloc" not in o["new"]:
                bad.append("a pointer that does not lead to the block")
        return len(code) + len(ops), bad

    def menus(self, ops=None, quick=False):
        b, c, bad, done = self.b, self.c, [], 0
        rows = [next(r for r in self.plain if r[3] == place) for place in B.PLACES] if quick else self.plain
        first = {r[3]: r for r in reversed(self.plain)}
        many = PLAIN + states(percent=(-1, 0, 1, 57, 100), foreign=(0, 1), plug=(0, 1), small=(0, 1, 2), blink=(0, 1), slots=(0, 1), valid=(0, 2), answer=(0, 1))
        self.most = self.whole = 0

        def look():
            out = []
            for row in rows:
                b.make(c, row[0])
                self.most = max(self.most, c.u32(VIEW + 0xA05DD8))
                w, s = b.widget(c, row[1]), b.settings(c, row[1])
                rest = []
                for n in range(b.table(row[0])[1]):                        # the screen's other pictures and texts
                    v = b.widget(c, n)
                    if n != row[1] and c.u64(v) - BASE in b.does.values():
                        b.update(c, v)
                        rest.append((n, b.seen(c, v)))
                seen = []
                for state in QUICK if quick else many if row == first[row[3]] else FEW:
                    b.battery(c, **state)
                    b.show(c, "header", s)
                    seen.append((state,) + b.look(c, w, s))
                whole = []                                                 # the whole screen, refreshed by Sony's own function
                try:
                    for state in dict(foreign=1), dict(foreign=0), dict(foreign=1, plug=1), dict(foreign=1, percent=-1):
                        b.battery(c, **state)
                        b.show(c, "header", s)
                        c.call(BASE + b.code["refresh_screen"], VIEW, steps=5_000_000)
                        whole.append((state, b.seen(c, w), b.seen(c)))
                except Wrong:
                    whole = None                                           # another part of it wants what only its own screen can give
                c.wr(s + 0x2C, b"\0")                                      # a screen that hides its battery
                b.update(c, w)
                out.append((row, rest, seen, b.seen(c, w), whole))
                c.call(c.u64(c.u64(w)), w)                                 # the screen is left: Sony's own end of the display
            return out
        for (row, rest, seen, hidden, whole), (_r, rest2, seen2, hidden2, whole2) in zip(*self.both(look, ops)):
            where = "%s of the screen at %#x" % (row[2], b.table(row[0])[0])
            if whole and whole2:
                self.whole += 1
                for (state, old, all_old), (_s, new, all_new) in zip(whole, whole2):
                    at = all_old.index(old[0]) if old else 0
                    if all_new != all_old[:at] + new + all_old[at + len(old):] or bool(number(state)) != (new != old):
                        bad.append("%s, whole, %s: %s, not %s" % (where, state, all_new, all_old))
            elif (whole is None) != (whole2 is None):
                bad.append("%s: Sony's refresh of the whole screen ends in one case only" % where)
            if rest != rest2 or not rest and b.table(row[0])[1] > 3:
                bad.append("%s: the rest of the screen is not the same" % where)
            if hidden or hidden2:
                bad.append("%s: shown when the screen hides it" % where)
            for (state, old, left, spare, _p, _c), (_s, new, left2, _q, parts, _d) in zip(seen, seen2):
                n = number(state) if old else 0
                want = self.expected(n, row) if n else old
                done += 1
                if new != want or not honest(new, state):
                    bad.append("%s, %s: %s, not %s" % (where, state, new, want))
                if n and parts != self.small[n][1]:
                    bad.append("%s, %s: not every part of the display is as in Sony's small one: %s" % (where, state, parts))
                if left2 != left or any(spare):
                    bad.append("%s, %s: the display is left with %s, not %s; Sony's spare bytes %s" % (where, state, left2, left, spare.hex()))
        others = self.pictures(ops)
        self.note = "%d of the screens were refreshed whole; the fullest takes %d of the %d bytes Sony's program keeps for a screen's parts; " \
                    "%d other places of plain pictures tried" % (self.whole, self.most, 0x9FFFFF, others[0])
        return done + others[0], bad + others[1]

    def pictures(self, ops=None):
        """Every plain picture of every screen in the program, by its place, and made-up ones one step beside a battery's: only one that
        stands where a battery stands is made as one."""
        b, c, bad, made = self.b, self.c, [], []
        code = SLOT + 0x1240 + int(b.doc["inputs"]["block"]["make_picture"], 16)
        beside = {tuple(v + d * (k == n) for k, v in enumerate(place)) for place in B.PLACES for n in range(4) for d in (-1, 1)}
        s, places = HEAP + 0x3F00000, sorted({r[3] for r in b.rows("icon")} | beside)
        back = b.apply(c, ops)
        hooks = [c.instead(b.at[k], lambda k=k: (made.append(k), c.back())) for k in ("make_picture", "make_battery")]
        for place in places:
            made.clear()
            c.wr(s, bytes(0x18) + struct.pack("<4i", *place) + bytes(0x30))
            c.call(code, s + 0x100, s + 0x200, s + 0x300, s)
            if made != ["make_battery" if place in B.PLACES else "make_picture"]:
                bad.append("a plain picture at %s goes to %s" % (place, made))
        for h in hooks:
            c.mu.hook_del(h)
        back()
        return len(places) - len(B.PLACES), bad

    def movie(self, ops=None, quick=False):
        b, c, bad, done = self.b, self.c, [], 0
        more = states(percent=(-1, 0, 1, 57, 100), foreign=(0, 1), plug=(0, 1), slot=(0, 1, 2, 3), slots=(0, 1), valid=(0, 2), answer=(0, 1), shown=(0, 1))
        plan = []
        for row in self.own:
            size, mode = OWN[row[2]]
            plan += [(row, size, mode, 0, QUICK if quick else PLAIN)]
            if size in (2, 4) and not quick:
                plan += [(row, z, m, t, FEW) for z in range(5) for m in range(3) for t in range(2)] + [(row, size, mode, 0, more)]

        def look(maker=None):
            out, made = [], None
            for row, size, mode, table, some in plan:
                if row != made:
                    b.make(c, row[0])
                    made, w, s = row, b.widget(c, row[1]), b.settings(c, row[1])
                for state in some:
                    state = dict(state)
                    c.wr(s + 0x2C, bytes([state.pop("shown", 1)]))
                    b.battery(c, **{**state, **({} if maker is None else {"foreign": maker})})
                    b.show(c, "using", s)
                    for at, v in ((0x3C, table), (0x40, mode), (0x44, size)):
                        c.w32(s + at, v)
                    out.append(b.look(c, w, s))
            return out
        old, new = self.both(look, ops)
        sony = look(0)                                                     # the same states, but with Sony's battery
        k = 0
        for row, size, mode, table, some in plan:
            for state in some:
                where = "%s size %d number %d table %d, %s" % (row[2], size, mode, table, state)
                n = number(state) if state.get("shown", 1) and size in (2, 4) and mode == 2 and not table else 0
                want = self.expected(n, row) if n else (sony if state["foreign"] else old)[k][0]
                done += 1
                if new[k][0] != want or not honest(new[k][0], state):
                    bad.append("%s: %s, not %s" % (where, new[k][0], want))
                if n and new[k][3] != self.small[n][1]:
                    bad.append("%s: not every part of the display is as in Sony's small one: %s" % (where, new[k][3]))
                if state["foreign"] and [t[6] for t in new[k][0] if t[0] == "text"] != [t[6] for t in sony[k][0] if t[0] == "text"]:
                    bad.append("%s: not the number Sony's camera shows for its own battery" % where)
                if state.get("plug") and any(t[0] == "text" for t in new[k][0]):
                    bad.append("%s: a number while the camera is powered over USB" % where)
                if new[k][1] != old[k][1] or any(old[k][2]):
                    bad.append("%s: the display is left with %s, not %s; Sony's spare bytes %s" % (where, new[k][1], old[k][1], old[k][2].hex()))
                if not state["foreign"] and new[k] != old[k]:
                    bad.append("%s: with Sony's battery not every step is the same" % where)
                k += 1
        return done, bad

    def shown_as_sonys(self, look, ops):
        """`look(maker)`, a list of (state, what is seen), for both makers: Sony's battery as before, a third-party battery as Sony's."""
        (sony, other), (sony2, other2) = self.both(lambda: [look(m) for m in (0, 1)], ops)
        bad = ["with Sony's battery, %s, not %s" % (x, y[1]) for x, y in zip(sony2, sony) if x != y]
        bad += ["with a third-party battery, %s, not %s" % (x, y[1]) for x, y in zip(other2, sony) if x != y or not honest(x[1], x[0])]
        if other == sony:
            bad.append("Sony's program already shows both batteries the same way: nothing is tested")
        return 2 * len(sony), bad

    def text(self, ops=None, quick=False):
        b, c = self.b, self.c

        def look(maker):
            out = []
            for row in self.texts[:1] if quick else self.texts:
                b.make(c, row[0])
                w, s = b.widget(c, row[1]), b.settings(c, row[1])
                for state in states(percent=PERCENTS, plug=(0, 1), valid=(0, 2)):
                    b.battery(c, foreign=maker, **state)
                    b.show(c, "text", s)
                    b.update(c, w)
                    out.append((state, b.seen(c, w)))
            return out
        n, bad = self.shown_as_sonys(look, ops)
        return n, bad + (["%d such screens, not 11" % len(self.texts)] if len(self.texts) != 11 else [])

    def list(self, ops=None, quick=False):
        b, c = self.b, self.c
        row = next(r for r in self.own if r[2] == "No1020_BatteryLevel")

        def look(maker):
            b.make(c, row[0])
            w, s, out = b.widget(c, row[1]), b.settings(c, row[1]), []
            for state in states(percent=PERCENTS, plug=(0, 1), slots=(0, 1), valid=(0, 2)):
                b.battery(c, foreign=maker, **state)
                b.show(c, "using", s)
                c.w32(s + 0x40, 2)
                c.w32(s + 0x44, 2)
                for f in ("place", "update"):                              # the list calls both by their address, not through the table
                    c.call(BASE + b.at[f], w)
                out.append((state, b.seen(c, w)))
            return out
        return self.shown_as_sonys(look, ops)

    def changes(self, ops=None, quick=False):
        b, c, bad, done, dice = self.b, self.c, [], 0, random.Random(1)
        rows = [(next(r for r in self.plain if r[3] == place), "header") for place in B.PLACES]
        rows += [(r, "using") for r in self.own if OWN[r[2]][0] in (2, 4)]
        runs = []
        for row, how in rows:
            some = [dict(percent=dice.choice((-1, 0, 1, 9, 10, 57, 99, 100)), foreign=dice.randrange(3) > 0, plug=dice.randrange(4) == 0,
                         slots=dice.randrange(6) == 0, shown=dice.randrange(5) > 0, size=dice.choice((2, 2, 4, 0, 1, 3))) for _ in range(60 if quick else 400)]
            runs.append((row, how, some))

        def look(anew):
            out = []
            for row, how, some in runs:
                b.make(c, row[0])
                for state in some[:40] if anew else some:
                    q = dict(state)
                    shown, size = q.pop("shown"), q.pop("size")
                    if anew:
                        b.make(c, row[0])
                    w, s = b.widget(c, row[1]), b.settings(c, row[1])
                    c.wr(s + 0x2C, bytes([shown]))
                    b.battery(c, **q)
                    b.show(c, how, s)
                    if how == "using":
                        c.w32(s + 0x40, 2)
                        c.w32(s + 0x44, size)
                    b.update(c, w)
                    out.append(b.seen(c, w))
            return out
        back = b.apply(c, ops)
        fresh, long = look(True), look(False)                              # a display made for each state, and one display for all of them
        back()
        k = j = 0
        for row, how, some in runs:
            for n, state in enumerate(some):
                shown = number(state) if state["shown"] and (how == "header" or state["size"] in (2, 4)) else 0
                done += 1
                if n < 40 and long[k] != fresh[j]:
                    bad.append("%s, change %d, %s: %s, on a new display %s" % (row[2], n, state, long[k], fresh[j]))
                if [t[6] for t in long[k] if t[0] == "text" and shown] != [shown] * bool(shown):
                    bad.append("%s, change %d, %s: %s" % (row[2], n, state, long[k]))
                j, k = j + (n < 40), k + 1
        # the records applied while a screen is on: movie's display changes at once; a plain picture stays Sony's until its screen comes again
        for row, how in rows:
            b.make(c, row[0])
            w, s = b.widget(c, row[1]), b.settings(c, row[1])
            seen = []
            for step in (None, "apply", "again"):
                if step == "apply":
                    back = b.apply(c, ops)
                if step == "again":
                    b.make(c, row[0])
                    w, s = b.widget(c, row[1]), b.settings(c, row[1])
                b.battery(c, foreign=1)
                b.show(c, how, s)
                if how == "using":
                    c.w32(s + 0x40, 2)
                    c.w32(s + 0x44, OWN[row[2]][0])
                b.update(c, w)
                seen.append(b.seen(c, w))
            back()
            want = self.expected(57, row)
            done += 3
            if seen[2] != want or seen[1] != (seen[0] if how == "header" else want):
                bad.append("%s, applied while its screen is on: %s" % (row[2], seen))
        return done, bad

    def caution(self, ops=None, quick=False):
        b, c, p, code, bad = self.b, self.c, self.b.p, self.b.code, []
        one, two, three = (code["caution_%d" % k] for k in (1, 2, 3))
        item = {k: c.call(BASE + B.called(p, one + at)) for k, at in (("foreign", 0x1C), ("accepted", 0x28), ("second", 0x90))}
        B.need(item["foreign"] == c.item["foreign"], "the caution asks for the same battery")
        warned = []
        dialog, warn = B.called(p, one + 0x58), two + 0x50 + (B.signed(p.u32(two + 0x50) & 0x3FFFFFF, 26) << 2)

        def opens():                                                       # while the camera is on: the dialog's number and what goes with it
            warned.append(["dialog"] + [c.u32(c.a(k)) for k in (1, 2, 3)])
            c.back()

        def leaves(at):                                                    # at the start: to the dialog, or on without one
            warned.append(["dialog", c.a(1) & 0xFFFFFFFF, c.a(2) & 0xFFFFFFFF] if at == warn else ["none"])
            c.mu.emu_stop()
        hooks = [c.instead(dialog, opens)] + [c.instead(at, lambda at=at: leaves(at)) for at in (warn, two + 0x54, three + 0x4C)]

        def look():
            out = []
            for foreign, second, accepted in itertools.product((0, 1), repeat=3):
                for k, v in (("foreign", foreign), ("second", second), ("accepted", accepted)):
                    c.wr(item[k], bytes([v]))
                for f in (one, one + 0x74):                                # while the camera is on: the first battery, the second
                    warned.clear()
                    c.call(BASE + f, HEAP + 0x3E00000)
                    out.append((foreign, second, accepted, "on", list(warned)))
                for f, state in ((two, 0), (two, 1), (three, 0), (three, 1)):  # when the camera starts: from the question to its answer
                    warned.clear()
                    c.wr(STACK + 0x90000, bytes(0x200))
                    c.w32(STACK + 0x90000 + 0x9C, state)
                    for k, v in ((19, HEAP + 0x3E00000), (21, HEAP + 0x3E00100), (22, state), (29, STACK + 0x90000)):
                        c.mu.reg_write(X[k], v)
                    c.mu.reg_write(A.UC_ARM64_REG_SP, STACK + 0x80000)
                    c.mu.emu_start(BASE + f, STOP, count=100000)
                    out.append((foreign, second, accepted, "start", list(warned)))
            return out
        old, new = self.both(look, ops)
        for h in hooks:
            c.mu.hook_del(h)
        bad += ["with (foreign, second foreign, accepted) %s: %s, not %s" % (y[:4], y[4], x[4]) for x, y in zip(old, new) if x != y]
        # and the caution was met: the dialog is there for a third-party battery that was not accepted, and for no other
        for foreign, second, accepted, when, what in old:
            warns = any(w[0] == "dialog" and 0x3C3 in w for w in what)
            if warns and (accepted or not foreign | second):
                bad.append("Sony's own caution came unasked for (%s, %s, %s) %s" % (foreign, second, accepted, when))
        if not all(any(when == o[3] and any(w[0] == "dialog" and 0x3C3 in w for w in o[4]) for o in old) for when in ("on", "start")):
            bad.append("Sony's caution was not met here: nothing is tested (%s)" % old)
        return len(old), bad

    def controls(self):
        """Wrong changes. Each is given to one of the groups, which must find something wrong."""
        b = self.b
        nothing = self.c.item["blink"] - BASE                              # a value that is 0 while the groups run
        always = self.c.item["valid"] - BASE                               # one that is 2

        def places(**new):                                                 # the block with other places in its header
            at = {**b.at, **new}
            table = struct.pack("<%dI" % len(at), *at.values()).hex()
            return [{**o, "new": table + o["new"][len(table):]} if o["op"] == "write" and o["addr"] == "0x10" else o for o in b.ops]

        def code(old, new):                                                # the block with one instruction changed
            out = [{**o, "new": o["new"].replace(old, new)} if o["op"] == "write" and o["addr"] == "0x10" else o for o in b.ops]
            B.need(sum(x != y for x, y in zip(out, b.ops)) == 1, "the block does not have the instruction %s" % old)
            return out

        def without(name):                                                 # the records without one of the two ways in
            return [o for o in b.ops if not (o["op"] == "ptr" and "file" in o and int(o["addr"], 16) == b.hooks[name])]
        no_words = [o for o in b.ops if not (o["op"] == "write" and "file" in o)]
        zero = b.p.d.find(bytes.fromhex("00008052c0035fd6"), 0, b.p.seg0_end)                 # a function that always answers 0
        caution = [{"op": "write", "space": "app", "file": "appFw.so", "addr": a, "old": b.p.at(int(a, 16), 4).hex(), "new": "20008052"}
                   for a in b.doc["inputs"]["caution_left_alone"]]
        wrong = [
            ("no words changed: movie", self.movie, no_words),
            ("no words changed: the percentage as text", self.text, no_words),
            ("no words changed: the list", self.list, no_words),
            ("no way in where a screen's parts are made", self.menus, without("make_picture")),
            ("no way in at a display's update: menus", self.menus, without("update")),
            ("no way in at a display's update: movie", self.movie, without("update")),
            ("the new look for Sony's battery too: menus", self.menus, places(foreign=always)),
            ("the new look for Sony's battery too: movie", self.movie, places(foreign=always)),
            ("the new look while powered over USB", self.movie, code("681a4839c8000034", "681a48391f2003d5")),    # ldrb; cbz: nop
            ("a number where slot numbers are shown", self.menus, places(slots=nothing)),
            ("a number on a camera that shows none", self.menus, places(no_number=zero)),
            ("another number than the battery's", self.menus, places(percent=always)),
            ("the battery's picture one level off", self.menus, code("4a3540b9", "4a3940b9")),       # ldr w10, [x10, #0x34 + 4]
            ("one pixel too far to the left", self.menus, code("e8478052", "c8478052")),              # mov w8, #575 - 1
            ("a display that is never moved back", self.changes, code("1f01016bc0030054", "1f01016bc2030054")),     # b.eq: b.hs
        ] + [("Sony's caution changed at %s" % o["addr"], self.caution, b.ops + [o]) for o in caution] + [
            ("Sony's caution changed: the records", self.records, b.ops + caution[:1])]
        bad = []
        for what, group, ops in wrong:
            try:
                found = group(ops, **({} if group == self.records else {"quick": True}))[1]
                how = "noticed, %d wrong" % len(found)
            except Wrong as e:
                found = [str(e)]
                how = "noticed: %s" % e
            print("      %-46s %s" % (what, how[:120] if found else "NOT NOTICED"))
            if not found:
                bad.append("%s was not noticed" % what)
        return len(wrong), bad


GROUPS = ("records", "menus", "movie", "text", "list", "changes", "caution", "controls")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("camera", help="MODEL/FIRMWARE, e.g. ILME-FX3/7.02")
    ap.add_argument("--firmware", required=True, help="the extracted firmware update of this camera")
    ap.add_argument("--only", nargs="+", choices=GROUPS, default=GROUPS, metavar="GROUP", help="only these groups: %s" % ", ".join(GROUPS))
    o = ap.parse_args()
    start, failed = time.time(), []
    try:
        test = Test(Body(o.camera, o.firmware))
    except B.Refused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 1
    print("%s, design %s: %d screens with a plain battery picture, %d displays of Sony's own, %d screens with a text" % (
        o.camera, test.b.doc["inputs"]["design"], len(test.plain), len(test.own), len(test.texts)))
    for name in o.only:
        try:
            n, bad = getattr(test, name)()
        except (Wrong, B.Refused) as e:
            n, bad = 0, ["it stopped here: %s" % e]
        print("%s  %-9s %5d compared%s" % ("FAIL" if bad else "PASS", name, n, ", %d wrong" % len(bad) if bad else ""))
        if name == "menus" and n:
            print("      " + test.note)
        for line in bad[:5]:
            print("      " + line[:600])
        failed += [name] * bool(bad)
    print("%s in %d s" % ("FAILED: " + ", ".join(failed) if failed else "all of it passed", time.time() - start))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
