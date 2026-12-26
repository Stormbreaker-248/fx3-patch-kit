# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""emu_shutter.py: the shutter angle, run on the computer inside the camera's own program.

    python -B emu_shutter.py MODEL/FIRMWARE --firmware DIR [--inputs inputs.json] [--only GROUP ...] [--leave-out K/N | OFFSET,...]

What runs is appFw.so as the camera loads it, with the feature's records on it: Sony's list of speeds, the functions that say which mode, format and frame
rate is set, the one that steps the shutter, the four to eight by which the menu and the S&Q screen change the format and the rates, the formatter that makes
the shutter's text, the view and the three live view widgets that show it, the touch belt, and the call that turns a key into its function. Not the camera's
own: the coprocessor, which here steps through the list of speeds and answers late, as the real one does; what the functions for a new format or rate do
inside, which here is to set the new value; the clock; locks; the widget library, which only takes notes. The same calls run in the untouched program beside
it, and wherever the angle is not in charge everything must be the same.

Where the camera keeps a setting, and what its numbers mean, comes from Sony's own names for them in the program, not from the routine's places: a routine
that reads another setting gets another value here. All frame rates differ from each other, whichever one is right.

What is expected is worked out here from the standard third and half stops, not read from Sony's table or from the routine. A step from a speed that is not
in the list starts at the nearest one, as the routine takes it; what the coprocessor does then is not known. If that nearest one is the speed wanted there is
nothing to step: the camera stays where it is, and the screen must go on showing its speed.

The groups:
  records   the records fit the file, stay in their room, and the words that lead to the routine come last
  speeds    every angle at every frame rate, in thirds and halves, from many speeds: the camera ends at the nearest speed
  wheel     C1 and the wheel only, slow and fast, with a camera that answers late: the last angle's speed is what is set in the end
  aside     every exposure mode, with Flexible Exposure Mode and Variable Shutter both ways: where the angle is not in charge, Sony's; and every place in the
            program that asks for a step of the shutter
  key       C1 in every mode, and every other key
  rates     a new frame rate, file format, S&Q rate and recording rate of S&Q, by every way there is: Sony's work first, then the angle's speed
  state     the routine's own words: another program's in their place, or broken ones; and no list of speeds for a moment
  screen    formatter, view, live view, belt and layer: the angle where it holds, Sony's number everywhere else
  outside   the speed changed from elsewhere, or another frame rate while the angle was not in charge: the screen never shows a wrong angle
  order     the records half written, as the loader leaves them between two writes: nothing changes yet

--leave-out K/N leaves out one instruction of the routine at a time (every N-th, beginning with K; or those at these offsets, in hex) and lists the ones no
check has noticed.
Needs unicorn, capstone and pyelftools. All groups take about a minute for a camera.
"""
import argparse
import gc
import json
import random
import re
import struct
import sys
import time
from fractions import Fraction
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_shutter as B  # noqa: E402

BASE, TRAP, STACK, HEAP, STOP = 0x5500000000, 0x6000000000, 0x7000000000, 0x7100000000, 0x7200000000
SPOIL = STOP + 0x100
RX, RW = U.UC_PROT_READ | U.UC_PROT_EXEC, U.UC_PROT_READ | U.UC_PROT_WRITE
X = [A.UC_ARM64_REG_X0 + k for k in range(29)] + [A.UC_ARM64_REG_X29, A.UC_ARM64_REG_X30]
SP, PC = A.UC_ARM64_REG_SP, A.UC_ARM64_REG_PC
PAGE = 0x1000
MASK = (1 << 64) - 1
NOP = 0xD503201F

THIRDS = (4, 5, 6, 8, 10, 13, 15, 20, 25, 30, 40, 50, 60, 80, 100, 125, 160, 200, 250, 320, 400, 500, 640, 800, 1000, 1250, 1600, 2000, 2500, 3200, 4000,
          5000, 6400, 8000)
HALVES = (4, 6, 8, 10, 15, 20, 30, 45, 60, 90, 125, 200, 250, 350, 500, 750, 1000, 1500, 2000, 3000, 4000, 6000, 8000)
# from 0.4 seconds on, as the camera writes them; its list has them in tenths of a second
LONG_THIRDS = ((30, 1), (25, 1), (20, 1), (15, 1), (13, 1), (10, 1), (8, 1), (6, 1), (5, 1), (4, 1), (16, 5), (25, 10), (2, 1), (16, 10), (13, 10), (1, 1),
               (4, 5), (10, 16), (1, 2), (10, 25), (1, 3))
LONG_HALVES = ((300, 10), (200, 10), (150, 10), (100, 10), (80, 10), (60, 10), (40, 10), (30, 10), (20, 10), (15, 10), (10, 10), (7, 10), (5, 10), (1, 3))
STRANGE = ((1, 24), (1, 48), (1, 96), (1, 45), (1, 90), (1, 180), (1, 40), (1, 7), (1, 3), (10, 25), (2, 5), (1, 2), (10, 16), (10, 10), (1, 1), (30, 1),
           (1, 16000))                                                                  # speeds that are not in every list
BULB = (0xFFFF, 0xFFFF)
NAME = {"movie_rate": "rate", "format": "fmt", "sq_rate": "sq", "dci_sq_rate": "dci_sq", "rec_rate": "rec"}                   # as places.toml calls them, and as Camera does
ANGLES = ("360", "300", "270", "240", "216", "210", "180", "172.8", "150", "144", "120", "90", "86.4", "72", "45", "30", "22.5", "11.25", "5.6")
EXACT = {"60P": "59.94", "50P": "50", "30P": "29.97", "25P": "25", "24P": "23.98", "24_00P": "24", "120P": "119.88", "100P": "100"}     # Sony's names of the rates
ROWS = {"xavc_hs_8k": "XAVC_HS_8K", "xavc_hs_4k": "XAVC_HS_4K", "xavc_s_4k": "XAVC_S_4K", "xavc_s_hd": "XAVC_S_HD", "xavc_s_i_4k": "XAVC_SI_4K",
        "xavc_s_i_hd": "XAVC_SI_HD", "xavc_s_i_dci_4k": "XAVC_SI_DCI_4K"}               # the file formats in the settings' names, and in the names of the values
DEGREE = "\u00b0"
C1 = 0x02150000
MORNING = 5_000_000                                                         # the camera's running time (ms) when a test begins
S_MAGIC, S_ON, S_ANGLE, S_BUSY, S_FPS, S_SENT, S_SET = 0, 4, 8, 0xC, 0x10, 0x14, 0x18   # the routine's own words
CENTRE = 0x02066026
MARK = 0x41                                                                             # the byte that says: the text is an angle

# places of Sony's only this script needs, and where its structures keep things
USUAL = {                                                                               # on all cameras but the A6700, whose program is of an older form
    "none": 0x20000001, "one_part": 0x0200A0C2, "belt_one_part": 0x0200A0B3,            # no key; the text "${v1}" for the text widget, and for the touch belt
    "kept": 8, "number": 8, "kind": 0x208, "asks": 4,       # from a setting to the person's choice; from a number to its text part's end; what a view shows; words
}                                                                                       # the list of speeds is asked with
SNAP = {"flexible": 0x40, "on": 0x60, "speed": 0xA0}
MORE = {
    "ZV-E1/2.02": {
        "formatter": 0x248CB6C, "belt": 0x2493E1C, "update": 0x1991054, "view": 0x1990E3C, "belts": (0x59C, 0x59E, 0x13D), "belt_kind": 0x68,
        "snap": {"flag": 0xF0, "one": 0x130, "half": 0x150, "two": 0x170}, "out": 0x328, "part": 0x90, "count": 0x2D0, "drawn": 0x778,
    },
    "ILCE-7SM3/5.01": {
        "formatter": 0x23FC5DC, "belt": 0x24034C8, "update": 0x1878E68, "view": 0x1878C18, "belts": (0x5F6, 0x5F9, 0x156), "belt_kind": 0x70,
        "snap": {"flag": 0xF8, "one": 0x138, "half": 0x158, "two": 0x178}, "out": 0x340, "part": 0x94, "count": 0x2E4, "drawn": 0x798,
    },
    "ILCE-7M4/6.02": {
        "formatter": 0x243DAA8, "belt": 0x24449E8, "update": 0x18B9F60, "view": 0x18B9D10, "belts": (0x5F6, 0x5F9, 0x156), "belt_kind": 0x70,
        "snap": {"flag": 0xF8, "one": 0x138, "half": 0x158, "two": 0x178}, "out": 0x340, "part": 0x94, "count": 0x2E4, "drawn": 0x798,
    },
    "ILCE-7RM5/4.00": {
        "formatter": 0x23FE644, "belt": 0x240553C, "update": 0x187AE60, "view": 0x187AC10, "belts": (0x5F6, 0x5F9, 0x156), "belt_kind": 0x70,
        "snap": {"flag": 0xF8, "one": 0x138, "half": 0x158, "two": 0x178}, "out": 0x340, "part": 0x94, "count": 0x2E4, "drawn": 0x798,
    },
    "ILCE-7CM2/2.01": {
        "formatter": 0x23DC680, "belt": 0x23E4270, "update": 0x181D05C, "view": 0x181CE10, "belts": (0x5D0, 0x5D3, 0x14A), "belt_kind": 0x70,
        "snap": {"flag": 0xF8, "one": 0x138, "half": 0x158, "two": 0x178}, "out": 0x32C, "part": 0x90, "count": 0x2D0, "drawn": 0x780,
    },
    "ILCE-7CR/2.01": {
        "formatter": 0x23DC844, "belt": 0x23E4434, "update": 0x181D13C, "view": 0x181CEF0, "belts": (0x5D0, 0x5D3, 0x14A), "belt_kind": 0x70,
        "snap": {"flag": 0xF8, "one": 0x138, "half": 0x158, "two": 0x178}, "out": 0x32C, "part": 0x90, "count": 0x2D0, "drawn": 0x780,
    },
    "ZV-E10M2/1.02": {
        "formatter": 0x228ED38, "belt": 0x2295E80, "update": 0x17D07C8, "view": 0x17D05B0, "belts": (0x577, 0x579, 0x136), "belt_kind": 0x68,
        "snap": {"flag": 0xF0, "one": 0x130, "half": 0x150, "two": 0x170}, "out": 0x328, "part": 0x90, "count": 0x2D0, "drawn": 0x778,
    },
    "ILCE-6700/2.00": {
        "formatter": 0x2C9B420, "belt": 0x2CA2008, "update": 0x199D348, "view": 0x199D148, "belts": (0x517, 0x519, 0x119), "belt_kind": 0x44,
        "snap": {"flexible": 0x2C, "on": 0x3C, "speed": 0x48, "flag": 0x84, "one": 0x9C, "half": 0xAC, "two": 0xBC}, "out": 0x324, "part": 0x90,
        "count": 0x2D0, "drawn": 0x770, "none": 0x1C5, "one_part": 0x0204E5F0, "belt_one_part": 0x0204E5F0, "kept": 4, "number": 4, "kind": 0x200, "asks": 2,
    },
}


class Wrong(Exception):
    """Something that must not be."""


def need(ok, *what):
    if not ok:
        raise Wrong(" ".join(str(x) for x in what))


# ---------------------------------------------------------------- what is right, worked out here

def by_number(rates, code, other):
    """The rate with this number; the one Sony calls INVALID says: the one in the word beside it. No such number: 23.98."""
    code = other if rates.get(code, 0) is None else code
    return Fraction(rates.get(code) or "23.98")


def as_listed(speed):
    """A speed in seconds as the camera's list has it: from 0.4 s on in whole tenths."""
    s = Fraction(*speed)
    return Fraction(int(s * 10), 10) if s > Fraction(1, 3) else s


def nearest(want, have):
    """The place in the list of the speed nearest to `want` seconds: the one with the smallest ratio, the slower one of two that are as near."""
    return min(range(len(have)), key=lambda k: (max(as_listed(have[k]) / want, want / as_listed(have[k])), k))


class Settings:
    """Where this camera keeps its settings and what their numbers mean, all by Sony's names (st: build_shutter.settings())."""

    def __init__(self, st, shutter):
        self.place = {k: st.word(n) for k, n in (
            ("mode", "exposure_mode"), ("flexible", "setting_shutter_speed_a_m_switching"), ("variable", "setting_high_res_ss"), ("run", "system_mode"),
            ("thirds", "setting_exposure_step"), ("limit", "set_bulb_enable_state"), ("format", "setting_file_format"), ("sq", "setting_sq_frame_rate"),
            ("dci_sq", "setting_sq_frame_rate_xavc_s_i_dci_4k")) if n in st.prm}
        self.place["shutter"] = st.place(shutter)                           # the one that has a number only
        have = {r: f for r, f in ROWS.items() if "setting_movie_rec_frame_rate_" + r in st.prm}
        need(set(ROWS) - set(have) == (set() if "dci_sq" in self.place else {"xavc_s_i_dci_4k"}), "the file formats", sorted(have))
        self.rows = [(st.word("setting_movie_rec_frame_rate_" + r), st.word("setting_sq_rec_frame_rate_" + r), st.value("setting_file_format", "_" + f))
                     for r, f in have.items()]
        self.formats = [f for _, _, f in self.rows]
        self.dci, self.no_format = self.formats[-1] if "dci_sq" in self.place else None, st.value("setting_file_format", "_INVALID")
        self.modes = {n[len("EXPOSURE_MODE_"):]: v for v, n in st.values("exposure_mode").items()}
        self.by_hand = [self.modes[n] for n in ("MOVIE_S", "MOVIE_M", "SQ_S", "SQ_M")]
        self.flexible = [self.modes[n + "_FLEXIBLE_EXPOSURE_MODE"] for n in ("MOVIE", "SQ")]
        self.sq_modes = [v for n, v in self.modes.items() if n.startswith("SQ_")]
        self.rates, self.sq, self.dci_sq = {}, {}, {}                       # number: frames per second, None: see the other word
        for row in have:
            for first in ("setting_movie_rec_frame_rate_", "setting_sq_rec_frame_rate_"):
                for v, n in st.values(first + row).items():
                    n = n.split("FRAME_RATE_")[1]
                    need(self.rates.setdefault(v, EXACT.get(n)) == EXACT.get(n) and (n in EXACT or n == "INVALID"), "two rates with the number", v)
        for have, name in ((self.sq, "setting_sq_frame_rate"), (self.dci_sq, "setting_sq_frame_rate_xavc_s_i_dci_4k"))[:2 if self.dci else 1]:
            have.update({v: None if n.endswith("_INVALID") else re.search(r"_(\d+)FPS$", n)[1] for v, n in st.values(name).items()})
        need([sorted(x) for x in (self.rates, self.sq, self.dci_sq)] == [list(range(n)) for n in ((9, 17, 8) if self.dci else (8, 17, 0))], "the numbers of the rates")
        number = {r: v for v, r in self.rates.items()}
        self.own, self.p24, self.cinema = number[None], number["23.98"], number["24"] if self.dci else None
        self.recorded = (number["24" if self.dci else "25"], self.p24)      # two rates S&Q clips are recorded at


# ---------------------------------------------------------------- the program

class Program:
    """appFw.so as the camera's loader puts it in memory: its pointers set, each import led to a trap of its own."""

    def __init__(self, app):
        self.app = app
        (tv, to, tf, _, _), (dv, do, df, dm, _) = app.load[0], app.load[-1]
        need(len(app.load) == 2 and tv == 0, "two segments")
        self.text = app.data[to:to + tf]
        self.data_at = dv & -PAGE
        self.data = bytearray(((dv + dm + PAGE - 1) & -PAGE) - self.data_at)
        self.data[dv - self.data_at:dv - self.data_at + df] = app.data[do:do + df]
        self.names, number, base, put = [], {}, self.data_at, struct.Struct("<Q").pack_into
        sym, strings = app.symtab, app.strtab
        for lo, hi in (app.rela, app.jmprel):
            for at, info, add in struct.iter_unpack("<QQq", app.read(lo, hi - lo)):
                if info == 0x403:
                    put(self.data, at - base, BASE + add)
                    continue
                name, _, _, section, value, _ = struct.unpack("<IBBHQQ", app.read(sym + 24 * (info >> 32), 24))
                if section:
                    put(self.data, at - base, BASE + value + add)
                    continue
                name = app.read(strings + name, 300).split(b"\0")[0].decode()
                if name not in number:
                    number[name] = len(self.names)
                    self.names.append(name)
                put(self.data, at - base, TRAP + 16 * number[name] + add)


class Camera:
    """The program in an emulated processor, and a camera around it: its settings, its shutter, its clock, and a coprocessor that answers late."""

    def __init__(self, program, body, settings, ops=()):
        self.p, self.body, self.places, self.s = program, body, B.places(body), settings
        self.more = {**USUAL, **MORE[body], "snap": {**SNAP, **MORE[body]["snap"]}}
        self.at, self.n = self.places["at"], self.places["numbers"]
        self.ways = [(what, k) for what, v in self.places["ways"].items() for k in range(len(v))]
        self.state = self.places["state"]
        mu = self.mu = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        self.names, self.own = list(program.names), {}
        for at, size, prot in ((BASE, len(program.text), RX), (BASE + program.data_at, len(program.data), RW), (TRAP, 0x20000, RX), (STACK, 0x100000, RW),
                               (HEAP, 0x100000, RW), (STOP, PAGE, RX)):
            mu.mem_map(at, (size + PAGE - 1) & -PAGE, prot)
        mu.mem_write(BASE, program.text)
        mu.mem_write(BASE + program.data_at, bytes(program.data))
        mu.mem_write(SPOIL, struct.pack("<18I", *(0xD2975A00 | k for k in range(1, 18)), 0xD65F03C0))     # mov xk, #0xbad0 for x1 to x17; ret
        mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, 3 << 20)
        self.heap, self.wrote, self.log, self.unknown = HEAP, [], [], set()
        mu.hook_add(U.UC_HOOK_CODE, self.trap, begin=TRAP, end=TRAP + 0x20000)
        mu.hook_add(U.UC_HOOK_MEM_WRITE, self.on_write, begin=BASE, end=BASE + program.data_at + len(program.data))
        for op in ops:
            self.write_op(op)
        self.stand_ins()
        if ops:
            self.strangers()
        self.new_day()

    # memory and calls
    def write_op(self, op):
        if op["op"] == "write":
            b = bytes.fromhex(op["new"])
            self.mu.mem_write(BASE + int(op["addr"], 16), b)
            self.mu.ctl_remove_cache(BASE + int(op["addr"], 16), BASE + int(op["addr"], 16) + len(b))

    def on_write(self, _mu, _k, at, size, value, _d):
        self.wrote.append((at - BASE, size, value & (1 << 8 * size) - 1))

    def rd(self, va, n):
        return bytes(self.mu.mem_read(va, n))

    def u32(self, va):
        return struct.unpack("<I", self.rd(va, 4))[0]

    def w32(self, va, *v):
        self.mu.mem_write(va, struct.pack("<%dI" % len(v), *(x & 0xFFFFFFFF for x in v)))

    def w64(self, va, *v):
        self.mu.mem_write(va, struct.pack("<%dQ" % len(v), *(x & MASK for x in v)))

    def room(self, n, fill=0):
        at, self.heap = self.heap, (self.heap + n + 63) & -64
        need(self.heap < HEAP + 0x100000, "no memory left for a test")
        self.mu.mem_write(at, bytes([fill]) * n)
        return at

    def text(self, va):
        return self.rd(va, 64).split(b"\0")[0].decode("utf-8", "replace")

    def run(self, start, until, **regs):
        """From `start` to `until` (addresses in the file, or a place of this script's). The stack and the kept registers must be as they were."""
        mu, off = self.mu, lambda a: a if a >= BASE else BASE + a
        keep = {k: 0x5A5A5A5A5A5A0000 + k for k in range(19, 29)}
        keep.update({int(k[1:]): v for k, v in regs.items() if 19 <= int(k[1:]) <= 28})
        for k in range(31):
            mu.reg_write(X[k], keep.get(k, 0xBAD0BAD0BAD0 + k))
        frame = STACK + 0x80000
        mu.mem_write(frame - 0x1000, bytes([0xA5]) * 0x1000)                # the same left over each time, and not zeros
        mu.reg_write(SP, frame)
        mu.reg_write(X[29], frame + 0x1000)
        for k, v in regs.items():
            mu.reg_write(X[int(k[1:])], v & MASK)
        kept = [mu.reg_read(X[k]) for k in range(19, 30)]
        try:
            mu.emu_start(off(start), off(until), count=2_000_000)
        except U.UcError as e:
            raise Wrong("%s at %#x" % (e, mu.reg_read(PC) - BASE))
        need(mu.reg_read(PC) == off(until), "%#x does not end" % start)
        need(mu.reg_read(SP) == frame and [mu.reg_read(X[k]) for k in range(19, 30)] == kept, "%#x does not keep what it must keep" % start)
        return mu.reg_read(X[0])

    def call(self, va, *args, back=None, **regs):
        """A call as Sony's code makes it. `back`: the place it returns to."""
        back = STOP if back is None else BASE + back
        return self.run(va, back, x30=back, **{"x%d" % k: v for k, v in enumerate(args)}, **regs)

    def a(self, k):
        return self.mu.reg_read(X[k])

    def back(self, v=0):
        """Return from a stand-in, by way of a few instructions that spoil every register a call may spoil."""
        self.mu.reg_write(X[0], int(v) & MASK)
        self.mu.reg_write(PC, SPOIL)

    def instead(self, va, f):
        self.mu.hook_add(U.UC_HOOK_CODE, lambda _m, _a, _s, _d: f(), begin=BASE + va, end=BASE + va)

    def own_function(self, name, f):
        """A function of this script's the program can call."""
        self.own[name] = f
        if name not in self.names:
            self.names.append(name)
        return TRAP + 16 * self.names.index(name)

    def trap(self, _mu, at, _size, _d):
        name = self.names[(at - TRAP) // 16]
        f = self.own.get(name)
        if f:
            f()
        else:
            self.unknown.add(name)
            self.back()

    def calls_in(self, va):
        out = []
        for i in B.MD.disasm(self.p.app.read(va, 512), va):
            if i.mnemonic == "bl":
                out.append(int(i.op_str[1:], 16))
            if i.mnemonic == "ret":
                return out
        raise Wrong("%#x has no end" % va)

    def stand_ins(self):
        at, note = self.at, self.log.append

        def fill():
            if self.a(2):
                self.mu.mem_write(self.a(0), bytes([self.a(1) & 0xFF]) * self.a(2))
            self.back(self.a(0))

        def copy():
            if self.a(2):
                self.mu.mem_write(self.a(0), self.rd(self.a(1), self.a(2)))
            self.back(self.a(0))

        def printf():
            form = self.text(self.a(2))
            need(form in ("%s",), "snprintf of", form)
            t = self.rd(self.a(3), 200).split(b"\0")[0]
            need(len(t) < self.a(1), "a text too long")
            self.mu.mem_write(self.a(0), t + b"\0")
            self.back(len(t))

        def vprintf():
            form, (_, top, _, left) = self.text(self.a(2)), struct.unpack("<QQQi", self.rd(self.a(3), 28))
            words = iter(struct.unpack("<%dQ" % (-left // 8), self.rd(top + left, -left)))
            t = re.sub("%[0-9]*[du]", lambda _: str(next(words) & 0xFFFFFFFF), form).encode()
            need(b"%" not in t, "vsnprintf of", form)
            self.mu.mem_write(self.a(0), t[:self.a(1) - 1] + b"\0")
            self.back(len(t))

        def clock():
            self.w64(self.a(8), self.ms)
            self.back(self.a(8))

        def set_mode():
            note(("widget mode", self.a(0), self.a(1) & 0xFFFFFFFF))
            self.back()

        def vector():
            self.back(self.a(0))
        self.own.update({"memset": fill, "memcpy": copy, "snprintf": printf, "vsnprintf": vprintf, B.CLOCK.decode(): clock, "_ZN2ux4core7Vector2C1Eff": vector,
                         "_ZN2ux6wgtsys6Widget7setModeENS0_10WidgetModeE": set_mode,
                         "_ZNK2ux6wgtsys6Widget7getModeEv": lambda: self.back(self.widget)})

        def lock():
            if self.ours(self.a(30)):
                need(0 <= self.a(0) - self.mu.reg_read(SP) < 0x500, "a lock that is not on the stack")
            self.locks.append(self.a(0))
            self.back(0x1234)

        def unlock():
            need(self.locks and self.locks.pop() == self.a(0), "a lock given back that was not taken")
            self.back(0x1234)
        self.instead(at["sony_lock"], lock)
        self.instead(at["sony_unlock"], unlock)

        def given_back():
            need(not self.ours(self.a(30)) or self.control and self.control.pop() == self.a(0), "Sony's control lock is given back, and it was not taken")
        self.instead(at["sony_control_lock"], lambda: self.ours(self.a(30)) and self.control.append(self.a(0)))      # and Sony's own code goes on
        self.instead(at["sony_control_unlock"], given_back)

        def notify():
            need(self.locks, "a setting is said to have changed, and Sony's lock is not held")
            note(("notify", self.a(0) & 0xFFFFFFFF))
            self.back()
        self.instead(at["sony_notify"], notify)
        # Sony's functions for a step and for a new setting take a lock, do their work in one function, and give the lock back; they give no answer. The
        # work is done here.
        done = set()
        for f, work in [(at["sony_step"], self.on_step)] + [(self.places["ways"][w][k], self.on_change(w)) for w, k in self.ways]:
            c = self.calls_in(f)
            need(len(c) == 8 and c[1] == at["sony_lock"] and c[7] == at["sony_unlock"], "%#x is not as expected" % f)
            for va in (c[0], c[2], c[4], c[5], c[6]):
                if va not in done:
                    self.instead(va, self.back)
                    done.add(va)
            self.instead(c[3], work)

        def key():
            note(("key", *(self.a(k) for k in range(4)), self.a(4) & 0xFFFFFFFF, self.u32(self.a(1))))
            self.back(77)
        self.instead(at["sony_key"], key)
        # the text widget's own functions: the last two the view calls
        v = self.more["view"]
        code = list(B.MD.disasm(self.p.app.read(v + 0x14, 0x280), v + 0x14))
        hide = "#%#x" % at["sony_set_widget_mode"]                          # where a view without a speed ends
        end = next(k for k, i in enumerate(code) if i.mnemonic == "b" and i.op_str != hide and code[k - 1].mnemonic == "ldp" and code[k - 1].op_str.startswith("x29"))
        for i in (code[end], next(i for i in reversed(code[:end]) if i.mnemonic == "bl")):
            self.instead(int(i.op_str[1:], 16), lambda: (note(("text widget", self.a(0))), self.back()))

    def ours(self, at):
        lo, hi = self.places["room"]
        return BASE + lo <= at < BASE + hi

    def strangers(self):
        """Sony's functions may change the flags and every register but the kept ones. After each call the routine makes to one they are changed here, in three
        ways by turns; x0 too, where the function gives no answer. And Sony's list of speeds must be asked with the camera's own words."""
        at, (lo, hi) = self.at, self.places["room"]
        silent = {at[k] for k in ("sony_lock", "sony_unlock", "sony_control_lock", "sony_control_unlock", "sony_notify", "sony_clear_parts", "sony_part_is_text",
                                  "sony_set_widget_mode", "sony_speed_list", "sony_msec_now")}
        turn = [0]

        def spoil(first):
            def f(*_):
                turn[0] += 1
                way = (0, MASK, 0xBAD0BAD0BAD0BAD0)[turn[0] % 3]
                for k in range(first, 18):
                    self.mu.reg_write(X[k], way)
                self.mu.reg_write(A.UC_ARM64_REG_NZCV, way & 0xF0000000)
            return f
        first = lo + self.places["tables"]
        code = {i.address: i for i in B.MD.disasm(self.rd(BASE + first, hi - first), first)}
        for a, i in code.items():
            if i.mnemonic != "bl":
                continue
            to = int(i.op_str[1:], 16)
            stub = code.get(to + 4)                                         # "as Sony has it": the first instruction, and on into Sony's function
            stub = stub is not None and stub.mnemonic == "b" and not lo <= int(stub.op_str[1:], 16) < hi
            if stub or not lo <= to < hi:
                self.mu.hook_add(U.UC_HOOK_CODE, spoil(0 if stub or to in silent else 1), begin=BASE + a + 4, end=BASE + a + 4)

        def asked():
            if self.ours(self.a(30)):
                n, size, asks = self.now, 24 + self.more["kept"], self.more["asks"]
                need(self.rd(self.a(0), size) == self.rd(BASE + self.s.place["shutter"], size) and
                     [self.a(k) & 0xFFFFFFFF for k in (1, 2, 3, 4)][:asks] == [n["thirds"], n["limit"], 0, 0][:asks], "Sony's list of speeds is asked with other words")
        self.instead(at["sony_speed_list"], asked)
        o = self.room(16)
        self.call(at["sony_control_lock"], o)
        self.tag = struct.unpack("<Q", self.rd(o, 8))[0]                    # what Sony's control lock gives; a step needs it
        # the formatter goes on with the register it had
        kept = []
        to = B.MD.disasm(self.rd(BASE + at["sony_text"], 4), at["sony_text"])
        to = next((int(i.op_str[1:], 16) for i in to if i.mnemonic == "b"), None)
        if to is not None and lo <= to < hi:
            self.instead(to, lambda: kept.append(self.a(20)))
            for end in (at["sony_text_end"], at["sony_text"] + 4):
                self.instead(end, lambda: need(not kept or kept.pop() == self.a(20), "the formatter's register is lost"))
    tag = None

    # the camera around the program
    def new_day(self, **k):
        """The battery was out: everything of ours is gone. Then these settings (camera())."""
        self.mu.mem_write(BASE + self.state, bytes(B.STATE_BYTES))
        self.ms, self.queue, self.late, self.locks, self.control, self.widget, self.heap = MORNING, [], 0, [], [], 0, HEAP
        s = self.s
        self.now = dict(mode=s.modes["MOVIE_M"], flexible=0, variable=1, run=3, fmt=s.formats[2], rate=3, other=2, sq=7, sq_other=6, dci_sq=2, dci_sq_other=3,
                        rec=s.p24, rec_other=s.p24, thirds=1, limit=1, speed=(1, 50), slowest=(1, 4), fastest=(1, 8000))
        self.camera(**k)
        self.log.clear()
        self.wrote.clear()

    def setting(self, name, now, kept):
        """Both words of a setting: the value in use, and the one the person has chosen."""
        self.w32(BASE + (self.s.place[name] if isinstance(name, str) else name), now, *[0] * (self.more["kept"] // 4 - 1), kept)

    def camera(self, **k):
        """The settings as Sony's program keeps them."""
        n, s, at = self.now, self.s, self.s.place
        n.update(k)
        for name in ("mode", "flexible", "variable", "run", "thirds", "limit"):
            self.w32(BASE + at[name], n[name])
        own = n.get("second")                                               # the format written in the second word
        self.setting("format", s.no_format if own else n["fmt"], n["fmt"] if own else 0xEE)
        for row, (movie, rec, f) in enumerate(s.rows):                      # every other format's rate is another one
            self.setting(movie, n["rate"] if f == n["fmt"] else (n["rate"] + 1 + row % 5) % 7, n["other"])
            self.setting(rec, *(n["rec"], n["rec_other"]) if f == n["fmt"] else s.recorded[:1] * 2)
        self.setting("sq", n["sq"], n["sq_other"])
        if s.dci:
            self.setting("dci_sq", n["dci_sq"], n["dci_sq_other"])
        self.shutter()

    def speeds(self):
        """The speeds the camera has with these settings, from slow to fast, as it writes them."""
        n = self.now
        have = [*LONG_THIRDS, *((1, d) for d in THIRDS)] if n["thirds"] else [*LONG_HALVES, *((1, d) for d in HALVES)]
        return [s for s in have if n["slowest"][1] and Fraction(*n["fastest"]) <= Fraction(*s) <= Fraction(*n["slowest"])]

    def shutter(self):
        n = self.now
        self.w32(BASE + self.s.place["shutter"], *n["speed"], *[0] * (self.more["kept"] // 4), *n["fastest"], *n["slowest"])

    def rate(self):
        """Frames per second, by the settings. In S&Q XAVC S-I DCI 4K recorded at 24.00p has a rate of its own: so Sony's menu says."""
        n, s = self.now, self.s
        if n["mode"] in s.sq_modes:
            if s.dci and n["fmt"] == s.dci and s.cinema == (n["rec_other"] if n["rec"] == s.own else n["rec"]):
                return by_number(s.dci_sq, n["dci_sq"], n["dci_sq_other"])
            return by_number(s.sq, n["sq"], n["sq_other"])
        return by_number(s.rates, n["rate"] if n["fmt"] in s.formats else 99, n["other"])

    def by_hand(self):
        n, s = self.now, self.s
        return (n["mode"] in s.by_hand or n["mode"] in s.flexible and n["flexible"] == 1) and n["variable"] != 0

    def right(self, angle):
        have = self.speeds()
        return Fraction(*have[nearest(Fraction(ANGLES[angle]) / 360 / self.rate(), have)])

    # what the functions do
    def on_step(self):
        delta = struct.unpack("<i", struct.pack("<I", self.a(1) & 0xFFFFFFFF))[0]
        self.log.append(("step", delta, self.a(2) & 0xFFFFFFFF, self.a(0)))
        need(self.a(0) != self.tag or self.u32(BASE + self.state + S_BUSY) == 1, "a step of the routine, and it is not marked as busy")
        self.queue.append((self.ms + self.late, delta))
        self.back()

    def on_change(self, what):
        def work():
            self.log.append((what, self.a(1) & 0xFFFFFFFF, self.a(0)))
            self.camera(**{NAME[what]: self.a(1) & 0xFFFFFFFF}, **self.along)
            self.back()
        return work
    along = {}

    def wait(self, ms):
        """Time goes by; the coprocessor answers what is due."""
        end = self.ms + ms
        while self.queue and self.queue[0][0] <= end:
            _, delta = self.queue.pop(0)
            n, have = self.now, self.speeds()
            if have and n["speed"] != BULB:
                n["speed"] = have[max(0, min(len(have) - 1, nearest(as_listed(n["speed"]), have) + delta))]
                self.shutter()
        self.ms = end

    # what a person does
    def lock_object(self):
        at = self.room(16)
        self.w64(at, 0x10CC)
        return at

    def press(self, key=C1, back=None):
        """The call for a pressed key, where Sony's code makes it. -> the key as it is afterwards, and the function it had."""
        o, was = self.room(32), self.room(32)
        self.w32(o + 8, key)
        self.w32(was, self.more["none"])
        site = self.places["calls"]["call_key"][0]
        self.run(site, site + 4, x0=0x111, x1=o + 8, x2=was, x3=0x333, x4=2)
        return self.u32(o + 8), self.u32(was)

    def wheel(self, clicks, kind=0, back=None):
        self.call(self.at["sony_step"], self.lock_object(), clicks & 0xFFFFFFFF, kind, back=back if back is not None else 0x1C4E2F0)

    def change(self, what, value, way=0, **along):
        """A new format or rate, by the menu (way 0) or by the other way there is. `along`: settings that change with it."""
        self.along = along
        try:
            self.call(self.places["ways"][what][way], self.lock_object(), value)
        finally:
            self.along = {}

    # what is seen
    def snap(self, **k):
        """The model's values as the formatter gets them."""
        n, o = self.now, self.more["snap"]
        at = self.room(0x240)
        self.w32(at, n["mode"])
        self.w32(at + o["flexible"], n["flexible"])
        self.w32(at + o["speed"], *n["speed"], k.get("fine", 0 if n["variable"] else 1), k.get("other", 0))
        for name in ("one", "half", "two", "flag"):
            self.w32(at + o[name], k.get(name, 0))
        self.mu.mem_write(at + o["on"], bytes([k.get("on", 1)]))
        return at

    def out(self, at):
        """What the formatter has made: (Sony's layer draws it, our mark, the speed, the parts, everything else)."""
        m, n = self.more, self.n
        b = self.rd(at, m["out"])
        parts, first, value_at = [], n["F_PARTS"], m["part"] - m["number"]
        for k in range(struct.unpack_from("<I", b, first + m["count"])[0]):
            q = first + k * m["part"]
            kind, value = struct.unpack_from("<I", b, q)[0], struct.unpack_from("<I", b, q + value_at)[0]
            if kind == 1:
                t = b[q + 4:q + value_at - 4].split(b"\0")[0]
                need(struct.unpack_from("<I", b, q + value_at - 4)[0] == len(t), "a text's length")
                value = t.decode("utf-8", "replace")
            parts.append((kind, value))
        rest = b[:n["F_LAYER"]] + b[n["F_LAYER"] + 1:n["F_MARK"]] + b[n["F_MARK"] + 1:first] + b[first + m["count"] + 4:]
        return b[n["F_LAYER"]], b[n["F_MARK"]], struct.unpack_from("<II", b, n["F_SPEED"]), parts, rest

    def draw(self, **k):
        """Sony's formatter for the box. It writes over what it made the time before; here that ends in our mark everywhere, so a mark that stays is seen."""
        at = self.room(self.more["out"], MARK)
        self.call(self.more["formatter"], 0, at, 0, self.snap(**k))
        return self.out(at)

    def view(self, shown=1, held=0, high=500, state=5, layer=1, **k):
        """The view of the movie screen: formatted into it, then its own update. -> what it tells its text widget. layer=0: Sony's text widget draws the speed
        and not Sony's layer, which the code knows but no screen of these cameras asks for."""
        m, n = self.more, self.n
        o, table = self.room(0x1000), self.room(0x400)
        for f in (0x30, 0x40, 0x58):
            self.w64(table + f, self.own_function("view %#x" % f, self.back))
        self.w64(table + 0x190, self.own_function("view held", lambda: self.back(self.held)))
        self.held = held
        self.call(m["formatter"], 0, o + 0x278, 0, self.snap(**k))
        if not layer:
            self.mu.mem_write(o + n["U_LAYER"], b"\0")
        self.w64(o, table)
        self.w32(o + m["kind"], 5)
        self.w32(o + 0x290, 40, high)
        self.mu.mem_write(o + 0x2A4, bytes([shown]))
        self.w32(o + 0x278 + n["F_LAYER"] - 4, state)
        self.log.clear()
        self.call(m["update"], o)
        d = o + m["drawn"]
        said = [(x[0], x[1] - o, *x[2:]) if x[0] in ("widget mode", "text widget") else x for x in self.log]
        layers = tuple(self.run(s, s + 4, x0=o) & 0xFFFFFFFF for s in self.places["calls"]["call_layer"])
        return {"widget": said, "pattern": self.u32(d + 0x30), "centre": self.u32(d + 0x4C), "wide": self.u32(d + 0x20),
                "parts": self.rd(d + 0x58, m["count"] + 4), "made": self.rd(o + 0x278 + n["F_PARTS"], m["count"] + 4), "layer": layers,
                "rest": self.rd(d, 0x20) + self.rd(d + 0x24, 0xC) + self.rd(d + 0x34, 0x18) + self.rd(d + 0x50, 8)}

    def live(self, number, size=0, **k):
        """A live view widget: its whole function, with Sony's formatter in it. -> what it tells its text widget."""
        hook = self.at["sony_live%d" % number]
        if number not in self.lives:
            code = {i.address: i for i in B.MD.disasm(self.p.app.read(hook - 0x400, 0x480), hook - 0x400)}
            start = max(a for a, i in code.items() if a < hook and i.mnemonic == "sub" and i.op_str.startswith("sp, sp, #0x3"))
            wide = next(a for a, i in code.items() if a > start and i.mnemonic == "ldr" and i.op_str == "x19, [x0, #0x1c8]")
            get = max(a for a, i in code.items() if start < a < wide and i.mnemonic == "bl")
            way = [int(code[a].op_str.split("#")[1][:-1], 16) for a in range(get + 4, wide, 4)]
            size_at = next(int(i.op_str.split("#")[1][:-1], 16) for a, i in code.items() if a > wide and i.op_str.startswith("w1, [x20, #"))
            self.lives[number] = start, way, size_at
            self.instead(int(code[get].op_str[1:], 16), lambda: self.back(self.home))
            if not self.formatter_told:
                self.formatter_told = True
                self.instead(self.more["formatter"], lambda: self.model and self.mu.reg_write(X[3], self.model))
        start, way, size_at = self.lives[number]
        o, self.home, drawn = self.room(0x12000), self.room(0x4200), self.room(0x500, 0xEE)
        self.w64(self.home + 0x1C8, drawn)
        for f in way:                                                       # from object to object: here all the same one
            self.w64(self.home + f, self.home)
        self.w32(o + size_at, size)
        self.model = self.snap(**k)
        try:
            self.call(start, o)
        finally:
            self.model = 0
        return self.u32(drawn + 0x30), self.rd(drawn + 0x58, self.more["count"] + 4), self.rd(drawn, 0x30) + self.rd(drawn + 0x34, 0x24)
    lives, formatter_told, model = {}, False, 0

    def touch_belt(self, speed, kind=0, over=None):
        """The touch belt's value. `over`: a value made before, which this one replaces."""
        m = self.more
        at, value = self.room(0x500) if over is None else over, self.room(0x100)
        self.belt_at = at
        self.w32(value, *speed)
        self.w32(value + m["belt_kind"], m["belts"][kind])
        self.mu.mem_write(value + {0x68: 0x50, 0x70: 0x40, 0x44: 0x3C}[m["belt_kind"]], struct.pack("<H", 6000))
        self.call(m["belt"], 0, at, 0, value)
        first, parts = at + 0x58, []
        need(self.u32(first + m["count"]) < 5, "the belt has", self.u32(first + m["count"]), "parts")
        for k in range(self.u32(first + m["count"])):
            q = first + k * m["part"]
            parts.append((self.u32(q), self.text(q + 4) if self.u32(q) == 1 else self.u32(q + m["part"] - m["number"])))
        return self.u32(at + 0x30), parts


# ---------------------------------------------------------------- the checks

class Checks:
    def __init__(self, program, body, settings, ops):
        self.ops, self.body, self.p, self.s, self.m = ops, body, program, settings, settings.modes
        self.plain, self.ours = Camera(program, body, settings), Camera(program, body, settings, ops)
        self.plain.lives, self.ours.lives = {}, {}
        self.count = 0
        self.other = {"movie_rate": 4, "format": settings.formats[1], "sq_rate": 3, "dci_sq_rate": 1, "rec_rate": settings.recorded[0]}  # not as in new_day()
        step, text = self.ours.at["sony_step"] // 4, program.text
        self.steps = [4 * k + 4 for k, (w,) in enumerate(struct.iter_unpack("<I", text[:len(text) & -4]))                               # where each call of it
                      if w >> 26 == 0x25 and k + ((w & 0x3FFFFFF ^ 0x2000000) - 0x2000000) == step]                                     # returns to

    def ok(self, right, *what):
        self.count += 1
        if not right:
            raise Wrong(" ".join(str(x) for x in what))

    def only_ours(self, c, *what):
        """The routine itself has written nothing of the program's but its own state."""
        lo = c.state
        bad = [(hex(a), n) for a, n, _ in c.wrote if not lo <= a <= lo + B.STATE_BYTES - n]
        self.ok(not bad, *what, "writes to", bad[:3])
        self.ok(not c.locks and not c.control, *what, "keeps a lock")
        self.ok(self.st(c, S_BUSY) == 0, *what, "stays busy")
        self.ok(not c.unknown, *what, "calls", c.unknown)

    def st(self, c, o):
        return c.u32(BASE + c.state + o)

    def switch_on(self, c, angle=6):
        """C1, then the wheel to an angle."""
        need(c.press()[0] == c.more["none"], "C1 is not taken")
        c.wait(3000)
        if angle != 6:
            c.wheel(angle - 6)
            c.wait(3000)

    def angle_text(self, k):
        return [(1, ANGLES[k] + DEGREE)]

    # ---- records
    def records(self):
        app, p, writes = self.p.app, self.ours.places, []
        last = len(B.hooks(p))
        lo, hi = p["room"]
        for op in self.ops:
            a = int(op["addr"], 16)
            self.ok(op["space"] == "app" and op["file"] == "appFw.so", "another place than appFw.so")
            was = bytes.fromhex(op.get("bytes") or op.get("old") or "")
            if was:
                self.ok(app.read(a, len(was)) == was, "%#x: other bytes in the file" % a)
            if op["op"] == "write":
                writes.append((a, bytes.fromhex(op["new"])))
        spans = sorted((a, a + len(b)) for a, b in writes)
        self.ok(all(x[1] <= y[0] for x, y in zip(spans, spans[1:])), "two records on one place")
        self.ok(all(lo <= a and a + len(b) <= hi for a, b in writes[:-last]) and len(writes) > last, "the routine leaves its room")
        self.ok(all(len(b) == 4 and a >= hi for a, b in writes[-last:]), "the last records are not the words that lead to it")
        code = b"".join(b for _, b in writes[:-last])
        for a, b in writes[-last:]:
            w = struct.unpack("<I", b)[0]
            self.ok(w >> 26 in (5, 0x25), "%#x: no branch" % a)
            to = a + 4 * ((w & 0x3FFFFFF) - ((w & 0x2000000) << 1))
            self.ok(lo + p["tables"] <= to < lo + len(code), "%#x leads out of the routine" % a)
            self.ok((w >> 31 == 1) == app.ins(a).startswith("bl "), "%#x: a call for a call, a branch for the rest" % a)

    # ---- speeds
    def speeds(self, few=False):
        c, s, movie, sq = self.ours, self.s, self.m["MOVIE_M"], self.m["SQ_M"]
        cases = [dict(mode=movie, rate=r, fmt=f) for r in s.rates for f in s.formats]
        cases += [dict(mode=sq, sq=q, dci_sq=q % 7, fmt=f) for q in range(17) for f in s.formats[-2:]]          # recorded at 23.98p: the first S&Q rate
        cases += [dict(mode=sq, sq=q, dci_sq=(q + 1) % 7, fmt=s.formats[-1], rec=r) for q in (2, 5) for r in s.rates]
        cases += [dict(mode=sq, sq=q, dci_sq=(q + 1) % 7, fmt=f, rec=s.recorded[0]) for q in (2, 5) for f in s.formats[:-1]]
        if s.dci:
            cases += [dict(mode=sq, sq=3, dci_sq=q, fmt=s.dci, rec=s.cinema) for q in range(8)]                 # at 24.00p: the second
            cases += [dict(mode=sq, sq=3, dci_sq=1, fmt=s.dci, rec=s.own, rec_other=r) for r in (s.cinema, s.p24, s.own)]
        cases += [dict(mode=movie, rate=0, fmt=s.formats[1], second=1), dict(mode=movie, rate=1, fmt=s.formats[-1], second=1),
                  dict(mode=sq, sq=3, dci_sq=4, fmt=s.formats[-1], rec=s.recorded[0], second=1)]
        none = s.no_format                                                  # numbers no menu gives: 23.98 is taken
        cases += [dict(mode=movie, rate=0, fmt=f, second=1) for f in (none, 200)] + [dict(mode=movie, rate=0, fmt=f) for f in (0, 4, none, 13, 200)]
        cases += [dict(mode=movie, rate=len(s.rates)), dict(mode=movie, rate=200), dict(mode=movie, rate=s.own, other=11), dict(mode=sq, sq=17),
                  dict(mode=sq, sq=99), dict(mode=sq, sq=16, sq_other=40)]
        if s.dci:
            cases += [dict(mode=sq, sq=3, dci_sq=7, dci_sq_other=8, fmt=s.dci, rec=s.cinema), dict(mode=sq, sq=3, dci_sq=8, fmt=s.dci, rec=s.cinema),
                      dict(mode=sq, sq=3, dci_sq=99, fmt=s.dci, rec=s.cinema)]
        else:                                                               # the number that is DCI 4K on other cameras, and an own rate that is none either
            cases += [dict(mode=movie, rate=0, fmt=12), dict(mode=movie, rate=s.own, other=len(s.rates)), dict(mode=movie, rate=s.own, other=s.own)]
        cases += [dict(mode=movie, rate=2, limit=0), dict(mode=sq, sq=15, slowest=(30, 1)), dict(mode=sq, sq=12, slowest=(30, 1), limit=0)]
        if few:                                                             # what is still missing with one instruction left out shows in these
            cases = [x for x in cases if x.get("rate") == s.own or x.get("rate", 99) == s.cinema and x["fmt"] == s.dci or x.get("sq") == 16
                     or x["mode"] == sq and x.get("rec", 99) in (s.cinema, s.own) and x["fmt"] == s.formats[-1]] + cases[-24:]
        stay = random.Random(1)
        for case in cases:
            for thirds in (1, 0):
                c.new_day(**case, thirds=thirds)
                have = c.speeds()
                c.camera(speed=stay.choice(have))
                self.switch_on(c)
                for angle in range(19) if not few else (0, 6, 7, 18):
                    at = stay.choice(have) if stay.random() < .7 else stay.choice(STRANGE)                # anywhere
                    c.camera(speed=at)
                    c.w32(BASE + c.state + S_ANGLE, angle)
                    c.w64(BASE + c.state + S_SET, 0)
                    c.wait(5000)
                    c.log.clear()
                    c.heap = HEAP
                    c.wheel(0)
                    c.wait(0)
                    got, want = Fraction(*c.now["speed"]), c.right(angle)
                    stays = got == Fraction(*at) != want and as_listed(at) not in [as_listed(x) for x in have]      # from beside the list
                    self.ok(got == want or stays and Fraction(*have[nearest(as_listed(at), have)]) == want, case, "thirds" if thirds else "halves", ANGLES[angle],
                            "ends at", got, "and not at", want)
                    self.ok([x for x in c.log if x[0] == "notify"] == [("notify", c.n["NOTIFY"])], "the screen is not told once", c.log)
                    steps = [x for x in c.log if x[0] == "step"]
                    self.ok(len(steps) < 2 and all(s[1] and s[2:] == (0, c.tag) for s in steps), "the steps", steps)
                    for ms in (0, 1500):                                    # while the step may be on its way, and when it is over
                        c.wait(ms)
                        self.ok((c.draw()[3] == self.angle_text(angle)) == (not stays), case, "the screen", ANGLES[angle], at, got, "after", ms)
                self.only_ours(c, case)
        # the fastest and slowest speed the camera allows
        for slow, fast in ((30, 8000), (125, 8000), (250, 8000), (4, 1000)):
            for angle in range(19):
                c.new_day(slowest=(1, slow), fastest=(1, fast), speed=(1, 500))
                self.switch_on(c, angle)
                self.ok(Fraction(*c.now["speed"]) == c.right(angle), "between", slow, "and", fast, ANGLES[angle])
        c.new_day(slowest=(0, 0), fastest=(0, 0), speed=(0, 0))             # nothing allowed: nothing is asked for
        self.switch_on(c)
        self.ok(not [x for x in c.log if x[0] == "step"], "a step without a list")
        self.only_ours(c, "no list")
        c.new_day(speed=BULB)                                               # no speed at all: nothing is asked for, and the screen shows what there is
        self.switch_on(c)
        self.ok(not [x for x in c.log if x[0] == "step"] and c.draw()[1] != MARK, "a step without a speed")
        self.only_ours(c, "no speed")

    # ---- wheel
    def wheel(self, rounds=400):
        c, r = self.ours, random.Random(2)
        for n in range(rounds):
            mode, flexible = r.choice([(m, 0) for m in self.s.by_hand] + [(m, 1) for m in self.s.flexible])
            c.new_day(mode=mode, flexible=flexible, rate=r.randrange(7), sq=r.randrange(8), dci_sq=r.randrange(4), rec=r.choice(self.s.recorded),
                      thirds=r.random() < .7, fmt=r.choice(self.s.formats))
            c.camera(speed=(1, r.choice(THIRDS if c.now["thirds"] else HALVES)))
            c.late = r.choice((0, 0, 40, 150, 400, 900))
            c.wheel(r.choice((-2, 1)), 0)                                   # before C1 the wheel is Sony's
            self.ok([x[0] for x in c.log] == ["step"], "the wheel is not Sony's before C1", c.log)
            c.wait(4000)
            self.ok(c.press() == (c.more["none"],) * 2, "C1 goes on to Sony")
            angle = 6
            if r.random() < .5:
                c.wait(4000)
            for _ in range(r.randrange(1, 14)):
                clicks = r.choice((-1, 1, 1, -1, 2, -3, 5, -25, 40, 0) if r.random() < .5 else (1, 1, 1, 1, 2))
                angle = max(0, min(18, angle + clicks))
                c.wheel(clicks, r.randrange(2))
                self.ok(self.st(c, 8) == angle, "the angle", self.st(c, 8), angle)
                c.wait(r.choice((0, 15, 30, 60, 100, 300, 700)))
            c.wait(4000)
            self.ok(Fraction(*c.now["speed"]) == c.right(angle), "round", n, "ends at", c.now["speed"], "and not at", c.right(angle), "for", ANGLES[angle], c.now)
            self.ok(c.draw()[3] == self.angle_text(angle), "the screen does not show", ANGLES[angle], c.draw())
            c.log.clear()
            self.ok(c.press() == (c.more["none"],) * 2 and c.log == [("notify", c.n["NOTIFY"])], "C1 does not switch it off", c.log)
            c.log.clear()
            c.wheel(3)
            self.ok([(x[0], *x[1:3]) for x in c.log] == [("step", 3, 0)], "the wheel is not Sony's after C1", c.log)
            c.wait(4000)
            c.press()                                                       # and on again: the last angle
            c.wait(4000)
            self.ok(self.st(c, 8) == angle and Fraction(*c.now["speed"]) == c.right(angle), "the last angle does not come back")
            self.only_ours(c, "round", n)

    # ---- aside
    def modes(self):
        for mode in range(30):
            for flexible in (0, 1, 2):
                for variable in (1, 0):
                    yield dict(mode=mode, flexible=flexible, variable=variable)

    def both(self, do, *what):
        """The same in the untouched program and in ours: the same calls with the same words, the same answer, nothing written."""
        a, b = self.plain, self.ours
        a.heap = b.heap = max(a.heap, b.heap)                               # the same addresses in both
        for c in (a, b):
            c.log.clear()
            c.wrote.clear()
        x, y = do(a), do(b)
        self.ok(x == y, *what, "is not as Sony has it:", y, "and not", x)
        self.ok(a.log == b.log, *what, "calls", b.log, "and not", a.log)
        self.only_ours(b, *what)

    def aside(self, few=False):
        a, b, some = self.plain, self.ours, (self.m["STILL_A"], self.m["MOVIE_M"], self.s.flexible[0])
        for case in self.modes():
            if few and case["mode"] not in some and case["flexible"]:
                continue
            for on in (0, 1):
                for c in (a, b):
                    c.new_day(**case, run=3)
                    if on:                                                  # switched on in Movie, M; then this mode
                        c.camera(mode=self.m["MOVIE_M"], variable=1)
                        if c is b:
                            self.switch_on(c)
                        c.camera(**case, speed=(1, 50))
                    c.wait(5000)
                    c.heap = HEAP
                if on and b.by_hand():
                    b.log.clear()
                    b.wheel(1)
                    b.wait(100)
                    self.ok(self.st(b, 8) == 7 and Fraction(*b.now["speed"]) == b.right(7), case, "is by hand, but the wheel is Sony's")
                    self.ok(b.draw()[1] == MARK, case, "shows no angle")
                    continue
                for clicks, kind in ((1, 0), (-3, 1)):
                    self.both(lambda c: c.wheel(clicks, kind), "the wheel", case, on)
                    for c in (a, b):
                        c.wait(500)
                for what, way in b.ways:
                    self.both(lambda c: c.change(what, self.other[what], way), what, "by way", way, case, on)
                self.both(lambda c: self.unmarked(c.draw()), "the text", case, on)
                self.ok(b.draw()[1] != MARK, case, on, "the text is not ours, and marked")
                self.both(lambda c: c.touch_belt(c.now["speed"]), "the belt", case, on)
                if few and case["mode"] not in some:
                    continue
                self.as_sony(case, on)
        one = b.places["back"]                                              # two or three places ask for one speed; all others for steps, as the wheel does
        self.ok({b.at[x] for x in one} < set(self.steps) and len(self.steps) > 10, "the calls for a step", [hex(x) for x in self.steps])
        for back in self.steps:
            if back not in [b.at[x] for x in one]:
                b.new_day()
                self.switch_on(b)
                b.wheel(1, 0, back)
                self.ok(self.st(b, S_ANGLE) == 7, "a step asked for before %#x does not turn the angle" % back)
        for on in (0, 1):
            for back in one:
                for c in (a, b):
                    c.new_day()
                if on:
                    self.switch_on(b)
                    a.camera(speed=b.now["speed"])
                self.both(lambda c: c.wheel(2, 0, c.at[back]), back, on)
                self.ok([x[1] for x in b.log] == [2], back, b.log)

    @staticmethod
    def unmarked(x):
        return x[0], x[2:]

    def as_sony(self, *what):
        """The view and the three live views show what Sony's code makes; but a view that shows nothing, or that Sony's layer draws, hides its text widget."""
        a, b = self.plain, self.ours
        for number in (1, 2, 3):
            a.heap = b.heap = HEAP
            self.both(lambda c: c.live(number), "live view", number, *what)
        a.heap = b.heap = HEAP
        x, y = a.view(), b.view()
        self.ok(x.pop("widget") == [] and y.pop("widget") == self.hides(b) and x == y, "the view", *what, [k for k in x if x[k] != y[k]])

    # ---- key
    def key(self, few=False):
        a, b, some = self.plain, self.ours, (self.m["STILL_A"], self.m["MOVIE_M"], self.s.flexible[1])
        for case in self.modes():
            if few and case["mode"] not in some:
                continue
            for run in range(7):
                for key in (C1, C1 + 1, C1 + 2, C1 + 3, C1 - 1, 0x02160000, 0x01150000, 0x02150100, 0, b.more["none"], 0xFFFFFFFF):
                    for c in (a, b):
                        c.new_day(**case, run=run)
                    takes = b.by_hand() and run == 3 and C1 <= key <= C1 + 2
                    if takes:
                        got = b.press(key)
                        self.ok(got[0] == b.more["none"] and not [x for x in b.log if x[0] == "key"], case, run, hex(key), "goes on to Sony")
                        self.ok([x for x in b.log if x[0] == "notify"] == [("notify", b.n["NOTIFY"])] * (key == C1), case, hex(key), "the screen is told", b.log)
                        self.ok(self.st(b, 4) == (key == C1), case, hex(key), "the switch")
                        self.only_ours(b, case, hex(key))
                    else:
                        self.both(lambda c: c.press(key), "key", hex(key), case, "mode", run)
                        self.ok(self.st(b, 4) == 0, case, run, hex(key), "switches it on")
        b.new_day()                                                         # pressed, repeated, let go: once
        for k in (C1, C1 + 2, C1 + 2, C1 + 1):
            b.press(k)
        self.ok(self.st(b, 4) == 1, "one press is not one press")
        b.camera(run=4)                                                     # playback: C1 is Sony's, and it stays on
        self.both(lambda c: c.press(), "C1 in playback")
        self.ok(self.st(b, 4) == 1, "playback switches it off")

    # ---- rates
    def rates(self, few=False):
        c, r, s = self.ours, random.Random(3), self.s
        movie, sq, dci = self.m["MOVIE_M"], self.m["SQ_M"], dict(fmt=s.dci, rec=s.cinema)
        alone = [("movie_rate", 0, {}, dict(mode=movie)), ("format", s.formats[0], dict(rate=0), dict(mode=movie)), ("sq_rate", 2, {}, dict(mode=sq, sq=6))]
        if s.dci:
            alone += [("format", s.dci, dict(rec=s.cinema), dict(mode=sq, sq=2, dci_sq=1)), ("dci_sq_rate", 0, {}, dict(mode=sq, sq=6, dci_sq=2, **dci)),
                      ("rec_rate", s.cinema, {}, dict(mode=sq, sq=2, dci_sq=2, fmt=s.dci, rec=s.p24))]
        self.ok({x[0] for x in alone} == set(c.places["ways"]), "the ways to another frame rate", list(c.places["ways"]))
        for what, value, along, day in alone:                               # each alone, by every way, with a new rate that needs another speed
            for way in range(len(c.places["ways"][what])):
                for angle in (0, 6, 12) if not few else (6,):
                    for late in (0, 200):
                        c.new_day(**day)
                        self.switch_on(c, angle)
                        before, c.late = c.now["speed"], late
                        c.change(what, value, way, **along)
                        c.wait(late)
                        self.ok(before != c.now["speed"] and Fraction(*c.now["speed"]) == c.right(angle), what, "changes by way", way, "and", ANGLES[angle],
                                "goes from", before, "to", c.now["speed"], "and not to", c.right(angle))
                        self.ok(c.draw()[3] == self.angle_text(angle), what, "changes by way", way, "and the screen shows", c.draw()[3])
        for n in range(150 if not few else 12):
            angle, late = r.randrange(19), r.choice((0, 50, 300))
            c.new_day(rate=r.randrange(7), sq=r.randrange(8), dci_sq=r.randrange(4), rec=r.choice(s.recorded), mode=r.choice(s.by_hand),
                      fmt=r.choice((s.formats[2], s.formats[-1])))
            self.switch_on(c, angle)
            c.late = late
            for _ in range(5):
                what, way = r.choice(c.ways)
                new = r.choice({"movie_rate": range(7), "format": [*s.formats, *s.formats[-1:] * 2], "sq_rate": range(16), "dci_sq_rate": range(7),
                                "rec_rate": s.recorded}[what])
                c.log.clear()
                c.change(what, new, way, **(dict(rate=r.randrange(7), rec=r.choice(s.recorded)) if what == "format" else {}))
                self.ok(c.log[0] == (what, new, 0x10CC), "Sony's work does not come first", c.log)
                gap = r.choice((0, 100, 2000))
                c.wait(gap)
                self.ok(gap < 2000 or Fraction(*c.now["speed"]) == c.right(angle), "round", n, what, "by way", way, new, ANGLES[angle], "is at", c.now["speed"],
                        "and not at", c.right(angle), c.now)
            c.wait(3000)
            self.ok(self.st(c, 8) == angle and Fraction(*c.now["speed"]) == c.right(angle), "round", n, ANGLES[angle], "ends at", c.now["speed"],
                    "and not at", c.right(angle), c.now)
            self.ok(c.draw()[3] == self.angle_text(angle), "round", n, "shows", c.draw()[3])
            self.only_ours(c, "round", n)

    # ---- state
    def state(self, few=False):
        a, b = self.plain, self.ours
        size, at = B.STATE_BYTES, BASE + b.state
        for left in (b"\xff" * size, b"\x01\0\0\0" * (size // 4), struct.pack("<8I", 0x5A565333, 1, 9, 1, 2398, 7, 1, 50), struct.pack("<8I", 0, 1, 3, 1, 1, 1, 1, 1),
                     struct.pack("<8I", 0, 1, 6, 0, 2398, MORNING, 4000, 1)):     # the last: as if a step to 1/4000 had been sent just now
            for first in ("wheel", *b.ways, "text", "belt", "key"):         # whichever comes first
                for c in (a, b):
                    c.new_day()
                b.mu.mem_write(at, left)
                {"wheel": lambda: self.both(lambda c: c.wheel(2), "another program's words: the wheel"),
                 "text": lambda: self.both(lambda c: self.unmarked(c.draw()), "another program's words: the text"),
                 "belt": lambda: self.both(lambda c: c.touch_belt((1, 50)), "another program's words: the belt"), "key": lambda: None}.get(
                     first, lambda: self.both(lambda c: c.change(first[0], self.other[first[0]], first[1]), "another program's words:", first))()
                b.wait(500)
                self.switch_on(b)
                self.ok([self.st(b, o) for o in (S_ON, S_ANGLE, S_BUSY)] == [1, 6, 0] and Fraction(*b.now["speed"]) == b.right(6), "after another program's words")
                self.only_ours(b, "after another program's words")
        for broken in (19, 25, 0xFF, 0x7FFFFFFF, 0xFFFFFFFF):               # no such angle: 180 degrees, as at the start
            b.new_day()
            self.switch_on(b)
            b.w32(at + S_ANGLE, broken)
            self.ok(b.draw()[3] == self.angle_text(6) and b.touch_belt(b.now["speed"])[1] == self.angle_text(6), "the text for a broken angle")
            b.camera(speed=(1, 1000))
            b.change("movie_rate", 4)
            b.wait(2000)
            self.ok(self.st(b, S_ANGLE) == 6 and Fraction(*b.now["speed"]) == b.right(6), "the speed for a broken angle")
            for clicks in (0, 1, -2):
                b.w32(at + S_ANGLE, broken)
                b.wheel(clicks)
                b.wait(2000)
                self.ok(self.st(b, S_ANGLE) == 6 + clicks and Fraction(*b.now["speed"]) == b.right(6 + clicks), "the wheel after a broken angle")
            self.only_ours(b, "a broken angle")
        # another thread is picking a speed just now: this one does Sony's work and leaves it at that. A new rate then shows Sony's number
        days = {"sq_rate": {}, "dci_sq_rate": dict(fmt=self.s.dci, rec=self.s.cinema), "rec_rate": dict(fmt=self.s.dci, rec=self.s.cinema)}
        for name in (*b.ways, "the wheel"):
            what = name[0]
            new = {"movie_rate": 4, "format": self.s.formats[1], "sq_rate": 3, "dci_sq_rate": 0, "rec_rate": self.s.p24}.get(what)
            do = (lambda c: c.wheel(1)) if name == "the wheel" else lambda c: c.change(what, new, name[1], **(dict(rate=4) if what == "format" else {}))
            for c in (a, b):
                c.new_day(mode=self.m["SQ_M" if what in days else "MOVIE_M"], **days.get(what, {}))
            self.switch_on(b)
            a.camera(speed=b.now["speed"])
            b.w32(at + S_BUSY, 1)
            a.heap = b.heap = max(a.heap, b.heap)
            for c in (a, b):
                c.log.clear()
                do(c)
            self.ok(a.log == b.log, name, "while it is busy calls", b.log, "and not", a.log)
            self.ok([self.st(b, o) for o in (S_ON, S_ANGLE, S_BUSY)] == [1, 6, 1], name, "while it is busy")
            b.w32(at + S_BUSY, 0)
            b.wait(0 if name != "the wheel" else 2000)
            self.ok(b.draw()[1] != MARK, name, "while it was busy: a wrong angle")
            self.only_ours(b, name, "while it is busy")
        # for a moment there is no list: what was on its way counts no more, and the screen shows the camera's own speed
        b.new_day()
        self.switch_on(b)
        b.wheel(3)
        b.wait(0)
        b.camera(slowest=(0, 0), fastest=(0, 0))
        b.wheel(1)
        self.ok(b.draw()[1] != MARK and self.st(b, S_ANGLE) == 10, "an angle without a list")
        b.camera(slowest=(1, 4), fastest=(1, 8000), speed=(1, 1000))
        b.wheel(1)
        b.wait(0)
        self.ok(Fraction(*b.now["speed"]) == b.right(11) and b.draw()[3] == self.angle_text(11), "the list is back")
        self.only_ours(b, "no list for a moment")

    # ---- screen
    def screen(self, few=False):
        a, b = self.plain, self.ours
        extras = [dict(one=i, two=j, half=h, flag=f, other=o, on=k) for i in (0, 1) for j in (0, 1) for h in (0, 0x1234) for f in (0, 1) for o in (0, 1, 2)
                  for k in (0, 1)]
        if few:
            extras = extras[::17]
        for angle in range(19) if not few else (0, 7, 18):
            for mode, flexible in ((self.m["MOVIE_M"], 0), (self.m["SQ_M"], 0), (self.s.flexible[0], 1), (self.s.flexible[1], 1)):
                for c in (a, b):
                    c.new_day(mode=mode, flexible=flexible, rate=4, sq=7)
                self.switch_on(b, angle)
                a.camera(speed=b.now["speed"])
                home = b.heap
                for e in extras if angle in (0, 7) else extras[:3]:
                    a.heap = b.heap = home
                    x, y = a.draw(**e), b.draw(**e)
                    self.ok(y[0] == 0 and y[1] == MARK and y[2] == x[2] and y[3] == self.angle_text(angle) and y[4] == x[4], ANGLES[angle], e, y[:4], x[:4])
                for widget in (0, 1, 3):
                    a.widget = b.widget = widget
                    for shown in (1, 0):
                        for held in (0, 1):
                            for high in (479, 480, 481):
                                a.heap = b.heap = home
                                e = dict(shown=shown, held=held, high=high, state=random.Random(high).choice((3, 5, 1)))
                                x, y = a.view(**e), b.view(**e)
                                self.ok(y["layer"] == (3, 3) and x["layer"] == (widget, widget), "Sony's layer", y["layer"])
                                if shown:
                                    self.ok(y["pattern"] == b.more["one_part"] and y["centre"] == CENTRE and y["parts"] == y["made"], "the view", e, hex(y["pattern"]))
                                    self.ok(y["wide"] == (94 if high < 480 else x["wide"] or 0x7C), "the view's width", high, y["wide"], x["wide"])
                                    self.ok(("text widget", b.n["U_WIDGET"]) in y["widget"], "the text is not drawn", y["widget"])
                                else:
                                    self.ok(y["widget"] == self.hides(b), "a hidden view", y["widget"])
                a.widget = b.widget = 0
                for number in (1, 2, 3):
                    for size in (0, 1):
                        a.heap = b.heap = home
                        x, y = a.live(number, size), b.live(number, size)
                        self.ok(y[0] == b.more["one_part"] and y[2] == x[2] and ANGLES[angle].encode() in y[1], "live view", number, size, hex(y[0]))
                for before, kind in (((1, 60), 1), ((13, 10), 0), ((1, 60), 2)):        # Sony's number, of one part or two, and the angle in its place
                    b.touch_belt(before, kind)
                    got = b.touch_belt(b.now["speed"], over=b.belt_at)
                    self.ok(got == (b.more["belt_one_part"], self.angle_text(angle)), "the belt", got)
                for kind in (1, 2):
                    self.both(lambda c: c.touch_belt(c.now["speed"], kind), "another belt", kind)
                self.both(lambda c: c.touch_belt((0, 0)), "an empty belt")
                b.wheel(-1 if angle > 9 else 1)
                self.both(lambda c: c.touch_belt((0, 0)), "an empty belt while a step is on its way")
                self.only_ours(b, "the screen")
        # switched off, and never on: Sony's
        for on in (0, 1):
            for speed in ((1, 50), (1, 4), (1, 8000)):
                for c in (a, b):
                    c.new_day(speed=speed)
                if on:
                    b.press()
                    b.press()
                    b.wait(3000)
                    a.camera(speed=b.now["speed"])
                a.heap = b.heap = home = max(a.heap, b.heap)
                for e in extras:
                    a.heap = b.heap = home
                    self.both(lambda c: self.unmarked(c.draw(**e)), "the text", on, e)
                forms = {}, dict(fine=1), dict(other=1), dict(half=0x1234)              # as with Variable Shutter On, and Sony's other forms of the text
                for layer, form in ((1, {}), *((0, f) for f in forms)):
                    for shown in (1, 0):
                        for high in (100, 500):
                            a.heap = b.heap = home
                            x, y = (c.view(shown=shown, high=high, layer=layer, **form) for c in (a, b))
                            if layer or not shown:                          # the text widget is told to hide, where Sony's code leaves it as it was
                                self.ok(y.pop("widget") == self.hides(b), "the view's text widget", on, shown, high)
                                self.ok(x.pop("widget") == [] or not layer, "Sony's text widget", on, shown, high)
                            if layer or shown:
                                self.ok(x == y, "the view", on, layer, form, shown, high, [k for k in x if x[k] != y[k]])
                for number in (1, 2, 3):
                    for size in (0, 1):
                        a.heap = b.heap = home
                        for form in forms:
                            a.heap = b.heap = home
                            self.both(lambda c: c.live(number, size, **form), "live view", number, size, form)
        # Sony's own layer and Sony's own forms, with the untouched view's marks: another view's byte is not ours
        o = b.room(0x400)
        for kind in (0, 4, 5, 6):
            for mark in (0, 0x40, 0x41, 0xFF):
                b.w32(o + b.more["kind"], kind)
                b.mu.mem_write(o + b.n["V_MARK"], bytes([mark]))
                for s in b.places["calls"]["call_layer"]:
                    got = b.run(s, s + 4, x0=o) & 0xFFFFFFFF
                    self.ok(got == (3 if (kind, mark) == (5, MARK) else 0), "the layer", kind, mark, got)

    @staticmethod
    def hides(c):
        return [("widget mode", c.n["U_WIDGET"], 3)]

    # ---- outside
    def outside(self, few=False):
        c, r = self.ours, random.Random(4)
        def shows():
            c.heap = HEAP
            x = c.draw()
            self.ok((x[1] == MARK) == (x[3][0][0] == 1), "half an angle", x)
            belt = c.touch_belt(c.now["speed"])[1]
            self.ok((belt[0][0] == 1) == (x[1] == MARK), "the belt and the box differ", belt, x)
            return x[1] == MARK
        for n in range(200 if not few else 15):
            angle = r.randrange(19)
            c.new_day(rate=r.randrange(7), thirds=n % 3 != 0)
            c.camera(speed=(1, 60))
            self.switch_on(c, angle)
            self.ok(shows(), "the angle is not shown")
            have = [d for d in (THIRDS if c.now["thirds"] else HALVES)]
            mine = c.now["speed"]
            for d in r.sample(have, 6 if not few else 3) + [mine[1]]:
                c.camera(speed=(1, d))
                self.ok(shows() == ((1, d) == mine), "after a change to 1/%d from elsewhere" % d)
            # one click: the next angle's speed, from wherever the camera is
            c.camera(speed=(1, r.choice(have)))
            c.wheel(1)
            c.wait(3000)
            angle = min(18, angle + 1)
            self.ok(Fraction(*c.now["speed"]) == c.right(angle) and shows(), "one click does not put it right")
            # another frame rate while the angle is not in charge: another mode, or Variable Shutter On
            was = c.now["rate"]
            for how in (dict(mode=self.m["MOVIE_P"]), dict(variable=0), dict(mode=self.s.flexible[0], flexible=0)):
                c.camera(**how)
                self.ok(not shows(), "an angle in", how)
                for new in range(7):
                    c.change("movie_rate", new)
                    c.camera(mode=self.m["MOVIE_M"], variable=1, flexible=0)
                    self.ok(shows() == (new == was), "at rate", new, "after", was)
                    c.camera(**how)
                c.change("movie_rate", was)
                c.camera(mode=self.m["MOVIE_M"], variable=1, flexible=0)
            # while a step is on its way the angle is shown, however long the camera takes, up to a second
            c.late = 800
            c.camera(speed=mine)
            c.wait(3000)
            c.wheel(-1 if angle > 9 else 1)
            for _ in range(4):
                self.ok(shows(), "no angle while the step is on its way")
                c.wait(200)
            c.wait(1500)
            self.ok(shows(), "no angle after the step")
            self.only_ours(c, "round", n)
        # the clock runs over: 2 to the 32nd milliseconds
        c.new_day()
        c.ms = (1 << 32) - 1500
        self.switch_on(c)
        for k in range(8):
            c.wheel(1 if k % 2 else -1)
            self.ok(shows(), "the clock")
            c.wait(400)
        c.camera(speed=(1, 1000))
        c.wait(1200)
        self.ok(not shows(), "the clock: a wrong angle")

    # ---- order
    def order(self):
        first = next(k for k, op in enumerate(self.ops) if op["op"] == "write")
        hides = next(k for k, op in enumerate(self.ops) if op["op"] == "write" and 0 <= int(op["addr"], 16) - self.ours.more["update"] < 0x100)
        half, keep = None, self.ours
        for done in range(first, len(self.ops) + 1):
            half = self.ours = None                                         # one camera more at a time: each has the whole program in memory
            gc.collect()
            half = self.ours = Camera(self.p, self.body, self.s, self.ops[:done])
            half.lives = {}
            try:
                for case in (dict(), dict(mode=self.m["STILL_A"], run=2), dict(mode=self.m["SQ_M"], sq=2), dict(mode=self.s.flexible[0], flexible=1),
                             dict(variable=0)):
                    for c in (self.plain, half):
                        c.new_day(**case)
                    self.both(lambda c: c.wheel(1), "after", done, "records: the wheel", case)
                    for what, way in half.ways:
                        self.both(lambda c: c.change(what, self.other[what], way), "after", done, "records:", what, "by way", way)
                    self.both(lambda c: self.unmarked(c.draw()), "after", done, "records: the text")
                    self.both(lambda c: c.touch_belt((1, 60)), "after", done, "records: the belt")
                    self.both(lambda c: c.press(0x02160000), "after", done, "records: a key")
                    self.both(lambda c: c.live(1), "after", done, "records: the live view")
                    x, y = self.plain.view(), half.view()
                    self.ok(y.pop("widget") == (self.hides(half) if done > hides else x["widget"]), "after", done, "records: the view's text widget")
                    x.pop("widget")
                    self.ok(x == y, "after", done, "records: the view")
            finally:
                self.ours = keep


GROUPS = ("records", "speeds", "wheel", "aside", "key", "rates", "state", "screen", "outside", "order")


def load_ops(a, repo):
    if a.inputs:
        return json.loads(Path(a.inputs).read_text(encoding="utf-8"))["modules"]
    f = repo / "catalogue" / "cameras" / a.body / "shutter-angle.json"
    return json.loads(f.read_text(encoding="utf-8"))["target"]["modules"]


def leave_out(program, a, settings, ops):
    """One instruction at a time becomes one that does nothing; the checks, in a short form, must notice."""
    pick = a.leave_out
    t = Checks(program, a.body, settings, ops)
    first = next(op for op in ops if op["op"] == "write")
    at, code = int(first["addr"], 16), bytes.fromhex(first["new"])
    c, missed, seen = t.ours, [], 0
    k, n = (int(x) for x in pick.split("/")) if "/" in pick else (0, 1)
    for o in range(c.places["tables"] + 4 * k, len(code), 4 * n) if "/" in pick else [int(x, 16) for x in pick.split(",")]:
        i = next(B.MD.disasm(code[o:o + 4], at + o))
        def put(b):
            c.mu.mem_write(BASE + at + o, b)
            c.mu.ctl_remove_cache(BASE + at + o, BASE + at + o + 4)
        put(struct.pack("<I", NOP))
        try:
            t.key(few=True)
            t.wheel(12)
            t.state()
            t.speeds(few=True)
            t.rates(few=True)
            t.outside(few=True)
            t.screen(few=True)
            t.aside(few=True)
            missed.append("%#x %s %s" % (at + o, i.mnemonic, i.op_str))
        except (Wrong, U.UcError, struct.error, LookupError, ValueError, ArithmeticError):              # or an answer these checks can do nothing with
            seen += 1
        finally:
            put(code[o:o + 4])
            c.unknown.clear()
            c.model = 0
            for k in (0, 1):                                                # what the wrong routine left in the program's memory
                x = (t.plain, t.ours)[k]
                x.mu.mem_write(BASE + program.data_at, bytes(program.data))
            for op in ops:
                if int(op["addr"], 16) >= program.data_at:
                    c.write_op(op)
    print("%s: %d left out one at a time, %d noticed" % (a.body, seen + len(missed), seen))
    for m in missed:
        print("   not noticed:", m)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("body", choices=sorted(MORE))
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--inputs")
    ap.add_argument("--only", nargs="*", choices=GROUPS, default=GROUPS)
    ap.add_argument("--leave-out")
    a = ap.parse_args()
    ops = [op for m in load_ops(a, HERE.parents[3]) for op in m["ops"]]
    program, p, st = Program(B.App(a.firmware)), B.places(a.body), B.settings(a.body, a.firmware)
    B.by_name(program.app, p, st)
    settings = Settings(st, p["numbers"]["NOTIFY"])
    if a.leave_out:
        return leave_out(program, a, settings, ops)
    t, bad = Checks(program, a.body, settings, ops), 0
    for g in GROUPS:
        if g in a.only:
            start, t.count = time.time(), 0
            try:
                getattr(t, g)()
                print("PASS  %-8s %6d checks, %.0f s" % (g, t.count, time.time() - start), flush=True)
            except Wrong as e:
                bad += 1
                print("FAIL  %-8s after %d checks: %s" % (g, t.count, str(e)[:900]), flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
