# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Runs the bad pixel steps in the camera's own program (cpapp-b.bin, Unicorn) and holds what reaches the hardware against Sony's own work.

    python -B emu_hotpixel.py [BODY ...] --firmware DIR --tables tab [--quick] [--broken [--jobs N]]

What is right is taken from Sony: a list of the whole sensor goes through Sony's own functions for a read-out (unpack, convert to its pixels, cut to a
window), with open gate's taller window in place of the normal one. On the other side Sony's lookup, its loader and the two steps run on the same list,
and the hardware's memory and origin are read back. Both must name the same pixels.

    1  open gate: every drive mode, both halves of the sensor, both lists, all four read-out directions; thin and dense lists, lists without any entry or
       without one in the picture, lists that begin in it or below it, and lists made of the hard cases (all four pixels of a group, neighbours across a
       group's and the window's edge, two rows that become one). A list that only one of the camera's two stores has. Then windows a little beside open gate's, and the third sensor interface
    2  everything else: Sony's own lists, in place or with a shifted window, leave the same bytes in the hardware's memory, make the same calls and come
       back with the same registers as in the untouched program. So does a tall picture where the redirecting routine must keep out: a read-out it does
       not name, no list of the whole sensor, one of the read-out's that is made for the tall picture, Sony's switches off. (With none for the read-out the
       newer programs get the whole sensor's list, rightly; the ZV-E10 II's gets none, as before)
    3  a list larger than the hardware's room: nothing is written past it
    --broken   every instruction of the new routine is left out once, and some words are changed: the checks above must notice

BODY: a7r5 a7cr a6700 zve10m2. DIR holds the extracted updates; tab is what build_hotpixel.py wrote. The ZV-E10 II's program has an older form of the
functions of the first kind, so there "right" is the same rule in Python, which this script also holds against Sony's functions on the other bodies.
"""
import argparse
import gc
import multiprocessing
import random
import re
import struct
import sys
import time
from pathlib import Path

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UC_MODE_THUMB, Uc, UcError
from unicorn import arm_const as A

from build_hotpixel import BASE, BODIES, LOADER_CALLS, MD, branch

R = [getattr(A, "UC_ARM_REG_R%d" % i) for i in range(13)]
SP, LR, PC = A.UC_ARM_REG_SP, A.UC_ARM_REG_LR, A.UC_ARM_REG_PC
STOP, STACK, WORK, POOL, HWMEM = 0x20001000, 0x20080000, 0x20090000, 0x20100000, 0xFF000000
END, ROOM = 0x3FFEFFE0, (0x30000, 0x30000, 0x20000)
UNITS = (0xF3500000, 0xF3510000, 0xF3C10000)
SPOT = (0xFF080000, 0xFF0B0000, 0xFF000000)             # each unit's memory for its lists
GARBAGE = random.Random(5).randbytes(0x400)             # what an earlier function left below the stack
NAME = (0, 0x30000, 0)                                  # and what the hardware calls its start
# sony: unpack, convert, cut (absent: the older program); tables: the two stores of lists, the two switches, the version byte; modes: open gate's, with the
# left edge of each half; normal, tall: (first row, rows); code: Sony's number for the read-out
SENSOR = {
    "a7r5": dict(sony=(0x352A08, 0x351BEC, 0x3528F4), tables=(0x17302CC, 0x17323BC, 0x172FFAC, 0x19C2519, 0x196A81E), code=4, size=(9600, 6400), modes={m: ((10, 2496), (2258, 2512)) for m in (0x880, 0x8C0)},
                 normal=(248, 2692), tall=(0, 3188), other={0x820: ((468, 1920), (2388, 1920)), 0x2880: ((468, 1920), (2388, 1920)), 0x28C0: ((468, 1920), (2388, 1920))}),
    "a7cr": dict(sony=(0x36A7A0, 0x3695D8, 0x36A68C), tables=(0x1870AD8, 0x1872BC8, 0x18707B8, 0x1B03339, 0x1AA8D3E), code=4, size=(9600, 6400), modes={m: ((10, 2496), (2258, 2512)) for m in (0x880, 0x8C0)},
                 normal=(248, 2692), tall=(0, 3188), other={0x820: ((468, 1920), (2388, 1920)), 0x28C0: ((468, 1920), (2388, 1920))}),
    "a6700": dict(sony=(0x35F1BC, 0x35DFF4, 0x35F0A8), tables=(0x17BDCA4, 0x17BFD94, 0x17BD984, 0x1A4DF24, 0x19F5A5C), code=1, size=(6240, 4168), modes={m: ((134, 3304), (2782, 3328)) for m in (0x820, 0x880, 0x890, 0x8C0, 0x8D0)},
                  normal=(406, 3356), tall=(94, 3976), other={0x2820: ((786, 2360), (3146, 2360)), 0x28C0: ((786, 2360), (3146, 2360))}, fifty={0x830: ((304, 2840), (3060, 2856))}),
    "zve10m2": dict(sony=None, tables=(0x140E364, 0x1410454, 0x140E038, 0x16A7F88, 0x1655C8C), code=1, size=(6240, 4168), modes={m: ((134, 3304), (2782, 3328)) for m in (0x830, 0x880, 0x890, 0x8C0, 0x8D0)},
                    normal=(406, 3356), tall=(94, 3976), other={0x2820: ((786, 2360), (3146, 2360)), 0x28C0: ((786, 2360), (3146, 2360))}),
}


class Wrong(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Wrong(why)


def pack(px):
    """Entries in the order of rows, then columns."""
    g = {}
    for x, y in px:
        g[y << 16 | x >> 2 << 4] = g.get(y << 16 | x >> 2 << 4, 0) | 1 << (x & 3)
    e = [k | g[k] for k in sorted(g)]
    return e + [END] * (2 - len(e) % 2)


def in_window(code, px, x0, y0, w, h):
    return {(x - x0, y - y0) for x, y in rule(code, px) if x0 <= x < x0 + w and y0 <= y < y0 + h}


def pixels(entries):
    return [((e >> 4 & 0xFFF) * 4 + b, e >> 16 & 0x3FFF) for e in entries for b in range(4) if e >> b & 1]


def rule(code, px):
    """Sony's converter for the two read-outs, written out."""
    return px if code == 1 else {(X >> 2 << 1 | X & 1, Y >> 2 << 1 | Y & 1) for X, Y in px}


def read_words(folder, step):
    t = next(iter(sorted(Path(folder).rglob("expected_words_%s.h" % step)))).read_text(encoding="utf-8").split("ram_guards")[0]
    b = lambda s: bytes(int(x, 16) for x in s.split(","))
    return [(int(a, 16), b(o), b(n)) for a, o, n in re.findall(r"\{ (0x[0-9a-f]+), \{ ([^}]*) \}, \{ ([^}]*) \} \},", t)]


class Camera:
    """One body's program, with the words of some steps in place."""

    def __init__(self, name, firmware, words=()):
        self.name, self.b, self.s = name, BODIES[name], SENSOR[name]
        d = bytearray(sorted((Path(firmware) / self.b["build"]).rglob("cpapp-b.bin"))[0].read_bytes())
        for a, old, new in words:
            need(d[a - BASE:a - BASE + 4] == old, "%#x is not what the step expects" % a)
            d[a - BASE:a - BASE + 4] = new
        self.d, self.u = bytes(d), Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u, b = self.u, self.b
        for a, n in ((0, 0x2400000), (0x20000000, 0x400000), (0xF3500000, 0x800000), (HWMEM, 0x100000)):
            u.mem_map(a, n)
        u.mem_write(BASE, self.d)
        u.reg_write(A.UC_ARM_REG_C1_C0_2, u.reg_read(A.UC_ARM_REG_C1_C0_2) | 0xF << 20)
        u.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)
        u.hook_add(UC_HOOK_MEM_UNMAPPED, self.fault)
        self.log, self.origin, self.sent, self.where = [], None, None, None
        self.calls, away = {}, set()
        lo = b["load"]
        for i in MD.disasm(self.d[lo - BASE:lo - BASE + 0x2C0], lo):        # every call of the loader, but the copying routine's: noted, not made
            if i.mnemonic in ("bl", "blx") and i.op_str.startswith("#"):
                self.calls[i.address] = int(i.op_str[1:], 16)
            elif i.mnemonic == "b.w" and not lo <= int(i.op_str[1:], 16) < lo + 0x2C0 and int(i.op_str[1:], 16) != b["at"]:
                away.add(int(i.op_str[1:], 16))                             # its last act where there is no list to send
            if i.mnemonic == "pop" and "pc" in i.op_str and i.address > lo + 0x180:
                break
        self.where_is = LOADER_CALLS[name]
        self.copy_at = [a for a, t in self.calls.items() if t == b["copy"] or t == b["at"]]
        u.hook_add(UC_HOOK_CODE, self.step, begin=lo, end=lo + 0x2C0)
        for t in away:
            u.hook_add(UC_HOOK_CODE, self.left, begin=t, end=t)

    def fault(self, u, kind, a, n, v, _):
        self.log.append(("fault", hex(a), hex(u.reg_read(PC))))
        return False

    def r32(self, a, n):
        return struct.unpack("<%dI" % n, bytes(self.u.mem_read(a, 4 * n)))

    def step(self, u, a, n, _):
        t = self.calls.get(a)
        if t is None or a in self.copy_at or t == self.where_is["unit"]:
            return
        r = [u.reg_read(x) for x in R[:4]]
        if t == self.where_is["origin"]:
            self.origin = (r[2], r[1])
        elif t == self.where_is["lengths"]:
            self.where, self.sent = self.r32(r[1], 2), self.r32(r[2], 2)
        elif t == self.where_is["fast"]:
            self.fast = (self.r32(r[1], 2), self.r32(r[2], 2))
        self.log.append((hex(t), *(hex(x) for x in r[:2])))
        u.reg_write(R[0], 0)
        u.reg_write(PC, a + 4 | 1)

    def left(self, u, a, n, _):
        self.log.append(("at the end", hex(a), hex(u.reg_read(R[0]))))
        u.reg_write(R[0], 0)
        u.reg_write(PC, u.reg_read(LR))

    def call(self, fn, *args, count=2000000000, sp=STACK):
        u = self.u
        for r, v in zip(R, args):
            u.reg_write(r, v & 0xFFFFFFFF)
        u.reg_write(SP, sp)
        u.reg_write(LR, STOP | 1)
        u.emu_start(fn | 1, STOP, count=count)
        need(u.reg_read(PC) & ~1 == STOP, "%#x did not come back" % fn)
        return u.reg_read(R[0])

    # Sony's own chain -------------------------------------------------------------------------------------------------
    def right(self, entries, code, x0, y0, w, h):
        """The pixels of a window, (column, row) from its corner, as Sony's functions have them."""
        unpack, convert, cut = self.s["sony"]
        u, n = self.u, 4 * len(entries) + 16
        room = 1 << 20
        obj = lambda i, kind, count: (WORK + 0x40 * i, struct.pack("<8I", 0, room, POOL + 0x40000 + i * room // 4 * 4 // 4, 0, room // 4, kind, count, 0))
        # objects: +4 the room in bytes, +8 the data, +0x10 the room in entries, +0x14 what they are (1 entries, 2 points), +0x18 how many
        at = [POOL + 0x20000 + k * 0xB0000 for k in range(4)]
        for i, (kind, count) in enumerate(((1, len(entries)), (2, 0), (2, 0), (2, 0))):
            u.mem_write(WORK + 0x40 * i, struct.pack("<8I", 0, 0xB0000 - 0x100, at[i], 0, (0xB0000 - 0x100) // 4, kind, count, 0))
        u.mem_write(at[0], struct.pack("<%dI" % len(entries), *entries))
        need(self.call(unpack, WORK, WORK + 0x40) == 0, "Sony's unpacking")
        src = 1
        if code != 1:
            u.mem_write(WORK + 0x200, struct.pack("<4Ihh", WORK + 0x40, WORK + 0x80, WORK + 0xC0, code, 0, 0))
            need(self.call(convert, WORK + 0x200) == 0, "Sony's converter")
            src = 2
        u.mem_write(WORK + 0x240, struct.pack("<4H", x0, y0, x0 + w, y0 + h))
        need(self.call(cut, WORK + 0x40 * src, WORK + 0xC0, WORK + 0x240) == 0, "Sony's cutting")
        k = self.r32(WORK + 0xC0 + 0x18, 1)[0]
        return list(struct.iter_unpack("<HH", bytes(u.mem_read(at[3], 4 * k))))

    # the stores of lists ------------------------------------------------------------------------------------------------
    def store(self, entries, lack=()):
        """entries: [(mode, key byte, attribute, window (x, y, w, h), factory entries, user entries)]: both stores in the form Sony's lookup reads (as in
        Maximapple's tests). lack: pairs (store, entry) that are not there."""
        u, (t1, t2, on, off, ver) = self.u, self.s["tables"]
        u.mem_write(on, struct.pack("<I", 1))
        u.mem_write(off, b"\0")
        u.mem_write(ver, b"\x07")
        pool = POOL
        for t, which in ((t1, 4), (t2, 5)):
            u.mem_write(t, bytes(0x20F0))
            u.mem_write(t + 8, struct.pack("<I", pool))
            u.mem_write(t + 0x10, struct.pack("<II", len(entries), len(entries)))
            k = 0
            for i, e in enumerate(entries):
                data = struct.pack("<%dI" % len(e[which]), *e[which])
                x, y, w, h = e[3]
                u.mem_write(t + 0x18 + 8 * i, struct.pack("<IBxH", 0x7777 if (which - 4, i) in lack else e[0], e[1], i))
                u.mem_write(t + 0x978 + 8 * i, struct.pack("<II", k, len(data)))
                u.mem_write(t + 0x12D8 + 12 * i, struct.pack("<BBHHHHBB", e[2], 0, x, y, w, h, 1, 0))
                u.mem_write(pool + k, data)
                k += len(data)
            pool += 0x100000

    def load(self, mode, key, unit, window, count=20000000, clear=True, switches=(1, 0, 1, 0)):
        """Sony's lookup, then its loader from the place where the camera calls it. window: (x, y, w, h). -> what the hardware got: the kind of way, its
        memory for this unit, the origin, the two lengths and names, the calls."""
        u, b, red = self.u, self.b, self.b["redirect"]
        if clear:
            u.mem_write(HWMEM, bytes(0x100000))
        sp = STACK - 0x100
        desc, rect, keyp, cache, hw, sw = sp + 0x18, sp + 0xC, WORK + 0x300, WORK + 0x340, WORK + 0x3C0, WORK + 0x400
        x, y, w, h = window
        u.mem_write(sp - 0x400, GARBAGE + bytes(0x40))
        u.mem_write(rect, struct.pack("<HHii", h, w, y, x))
        u.mem_write(keyp, struct.pack("<IB", mode, key) + bytes(3))
        u.mem_write(cache, struct.pack("<I", 0xFFFF) + bytes(0x3C))
        u.mem_write(hw, struct.pack("<4I", 0, UNITS[unit], WORK + 0x440, WORK + 0x480))
        u.mem_write(sw, struct.pack("<4I", *switches))
        self.log, self.origin, self.sent, self.where, self.fast = [], None, None, None, None
        self.call(red["lookup"], desc, keyp, sw, sp=sp)                     # on the stack below, as the camera does
        u.mem_write(sp - 0x400, b"\xff" * 0x400)                            # and other functions run before the loader: the worst they can leave there
        fp = sp + 0x80
        u.mem_write(fp + 0xC, struct.pack("<I", sw))
        kept = {4: 0x44444444, 5: rect, 6: keyp, 7: fp, 8: hw, 9: sw, 10: 0xAAAAAAAA, 11: desc}
        for r, v in {0: cache, 1: hw, 2: desc, 3: rect if "OLDER" in red.get("kind", ()) else 0x33333333, 12: 0xCCCCCCCC, **kept}.items():
            u.reg_write(R[r], v)
        u.reg_write(SP, sp)
        u.reg_write(LR, 0x1111)
        self.low = sp
        try:
            u.emu_start(red["call"] | 1, red["next"], count=count)
        except UcError as ex:
            raise Wrong("%s at %#x, %s" % (ex, u.reg_read(PC), self.log[-3:]))
        need(u.reg_read(PC) & ~1 == red["next"], "did not come back: %s" % self.log[-3:])
        need(u.reg_read(SP) == sp and all(u.reg_read(R[r]) == v for r, v in kept.items()), "a register or the stack changed")
        need(not any(l[0] == "fault" for l in self.log), "a fault: %s" % self.log[-2:])
        return dict(memory=bytes(u.mem_read(HWMEM, 0x100000)), origin=self.origin, sent=self.sent, where=self.where, fast=self.fast, log=list(self.log),
                    cache=bytes(u.mem_read(cache, 0x18)), desc=self.r32(desc, 8))


def got(r, unit):
    """What the hardware corrects: the pixels of both lists, from the picture's corner; and that the lists are in the form it wants."""
    need(r["sent"] and r["origin"] is not None, "no list was sent")
    out, used = [], 0
    for n, at in zip(r["sent"], r["where"]):
        need((at == NAME[unit] + used or not n) and n % 8 == 0 and used + n <= ROOM[unit], "a list's name or length: %#x, %d" % (at, n))     # (Sony's own routine names no empty list)
        e = list(struct.unpack_from("<%dI" % (n // 4), r["memory"], SPOT[unit] - HWMEM + used))
        if e and e[-1] == END:
            e.pop()
        need(all(a < b and a >> 4 != b >> 4 for a, b in zip(e, e[1:])) and all(x & 15 and not x >> 30 for x in e), "a list's order")
        out.append([(x - r["origin"][0] * 4, y - r["origin"][1]) for x, y in pixels(e)])
        used += n
    lo = SPOT[unit] - HWMEM
    need(not any(r["memory"][:lo]) and not any(r["memory"][lo + used:]), "written beside the lists")
    return out


def hard(rng, s, x0, y0, w, h):
    """Pixels of the whole sensor that make the hard cases for a window."""
    k = 1 if s["code"] == 1 else 2
    X = lambda x: x * k if k == 1 else (x >> 1 << 2) + (x & 1)
    edge = [x for c in (x0, x0 + w) for x in range(c - 6, c + 6)] + [rng.randrange(x0, x0 + w) for _ in range(6)]
    rows = [y for c in (y0, y0 + h) for y in range(c - 3, c + 3)] + [rng.randrange(y0, y0 + h) for _ in range(6)]
    px = set()
    for y in rows:
        for x in edge:
            if x >= 0 and y >= 0:
                for dx in ((0,) if k == 1 else (0, 2)):
                    for dy in ((0,) if k == 1 else (0, 2)):
                        if rng.random() < 0.6:
                            px.add((X(x) + dx, X(y) + dy))
    for _ in range(40):                                                     # whole groups and runs
        a, b = rng.randrange(0, s["size"][0] - 40), rng.randrange(0, s["size"][1] - 8)
        px |= {(a + i, b + j) for i in range(rng.choice((4, 8, 13))) for j in range(rng.choice((1, 2, 4, 5)))}
    return {(x, y) for x, y in px if x < s["size"][0] and y < s["size"][1]}


def sprinkle(rng, s, n):
    return {(rng.randrange(s["size"][0]), rng.randrange(s["size"][1])) for _ in range(n)}


def a_list(kind, rng, s, x0, y0, w, h):
    """The pixels of one list, by the case it is for. None: a list of no bytes at all."""
    if kind == "empty":
        return None
    if kind in ("none", "few", "many", "one"):
        return sprinkle(rng, s, {"none": 0, "few": rng.randrange(1, 60), "many": 9000, "one": 1}[kind])
    px, up = hard(rng, s, x0, y0, w, h), 1 if s["code"] == 1 else 2
    here = lambda p: bool(in_window(s["code"], [p], x0, y0, w, h))
    if kind == "beside":                                                    # nothing in the picture
        return {p for p in px if not here(p)}
    if kind == "inside":                                                    # from the picture's very first pixel on
        return {p for p in px if here(p)} | {((x0 >> up - 1 << up) + (x0 & 1) if up == 2 else x0, y0 * up)}
    if kind == "below":                                                     # begins after the picture's last row, inside its columns
        return {p for p in px if p[1] > (y0 + h) * up} | {(x0 * up + 8, (y0 + h) * up)}
    if kind == "first":                                                     # its first entry has pixels in two groups of the picture
        a = x0 // 4 * 4 + 4
        return {p for p in px if p[1] > y0 * up + up} | {(a * up + i, y0 * up) for i in (0, 2 if up == 1 else 1)}
    return px


def one_picture(cam, rng, mode, half, unit, normal, x0, y0, w, h, kinds, flip, lack=()):
    """Loads one open gate picture with two lists and holds both against Sony's functions. lack: lists that one of the two stores does not have, as pairs
    (store, 0 the read-out's or 1 the whole sensor's). Returns the number of checks."""
    s, n = cam.s, 0
    lists = [a_list(k, rng, s, x0, y0, w, h) for k in kinds]
    full = [[] if p is None else pack(p) for p in lists]
    lists = [p or set() for p in lists]
    small = [pack({(x, y) for x, y in in_window(s["code"], p, x0, normal[0], w, normal[1])}) for p in lists]
    cam.store([(mode, 1 + half | flip, 0, (x0, normal[0], w, normal[1]), *small), (0x8000, 0x10 | flip, 2, (0, 0, 0, 0), *full)], lack)
    r = cam.load(mode, 1 + half | flip, unit, (x0, y0, w, h))
    for k, (a, p, e) in enumerate(zip(got(r, unit), lists, full)):
        if (k, 1) in lack:                                                  # nothing to send for it; the other store's goes through
            need(not a, "a list that is not there")
            n += 1
            continue
        want = in_window(s["code"], p, x0, y0, w, h)
        if s["sony"]:
            sony = cam.right(e, s["code"], x0, y0, w, h)
            need(set(sony) == want and len(sony) == len(want), "the written rule is not Sony's")
            n += 1
        need(len(a) == len(set(a)) and set(a) == want, "mode %#x half %d, %s, window %s: %d pixels too many, %d missing (of %d); e.g. %s" % (
            mode, half + 1, "/".join(kinds), (x0, y0, w, h), len(set(a) - want), len(want - set(a)), len(want), sorted(set(a) ^ want)[:4]))
        n += 1
    return n


def open_gate(cam, rng, quick, only=None):
    """1: open gate's pictures. Returns the number of checks."""
    s, n = cam.s, 0
    modes = {**{m: (v, s["normal"], s["tall"]) for m, v in s["modes"].items()}, **{m: (v, (502, 3164), (214, 3732)) for m, v in s.get("fifty", {}).items()}}
    modes |= {m: (v, s["normal"], s["tall"]) for m, v in s["other"].items() if m & 0x2000}
    pairs = [("hard", "few"), ("first", "hard"), ("none", "hard"), ("empty", "hard"), ("hard", "empty"), ("beside", "inside"), ("inside", "beside"), ("below", "hard"), ("hard", "below")]
    pairs += [] if quick else [("many", "one"), ("hard", "many"), ("empty", "empty"), ("none", "none"), ("one", "one"), ("hard", "hard")]
    for mode, (halves, normal, tall) in modes.items():
        if only and mode not in only:
            continue
        for half, (x0, w) in enumerate(halves):
            for kinds in pairs:
                n += one_picture(cam, rng, mode, half, half, normal, x0, tall[0], w, tall[1], kinds, 0 if "hard" in kinds else rng.choice((0, 0x20, 0x40, 0x60)))
            for lack in (((0, 1),), ((1, 1),), ((0, 0),), ((1, 0),), ((0, 0), (1, 1)), ((1, 0), (0, 1))):
                n += one_picture(cam, rng, mode, half, half, normal, x0, tall[0], w, tall[1], ("hard", "hard"), 0, lack)
            # windows a little beside it: every edge the routine can be given, and rows that begin or end in the middle of joined ones; the third interface
            step = 2 if s["code"] == 4 else 1
            for k in range(4 if quick else 12):
                dx, dy = (k % 4 - 2) * step, k % 5
                n += one_picture(cam, rng, mode, half, 2 if k % 4 == 3 else half, normal, x0 + dx, tall[0] + dy, w - 8, tall[1] - 9 - k, (rng.choice(("hard", "inside")), "hard"), 0)
    return n


def the_rest(cam, stock, rng, quick):
    """2: what is not open gate's goes the same way as in the untouched program."""
    s, n = cam.s, 0
    y0, h = s["normal"]
    for mode, halves in {**s["modes"], **s["other"], **s.get("fifty", {}), 0x8000: ((0, 3000), (3000, 3000))}.items():
        for unit, (x0, w) in enumerate(halves):
            for flip in (0,) if quick else (0, 0x60):
                p = [hard(rng, s, x0, y0, w, h) | sprinkle(rng, s, 300) for _ in range(2)]
                own = [pack({(x - x0, y - y0) for x, y in q if x0 <= x < x0 + w and y0 <= y < y0 + h}) for q in p]
                full = [pack(q) for q in p]
                whole = mode == 0x8000
                store = [(0x8000, 0x10 | flip, 2, (0, 0, 0, 0), *full)] + ([] if whole else [(mode, 1 + unit | flip, 0, (x0, y0, w, h), *own)])
                wins = [(x0, y0, w, h), (x0, y0 + 2, w, h), (x0 + 4, y0, w, h), (x0, y0, w, h - 8), (x0 + 1, y0 + 1, w - 8, h - 8)]
                res = []
                for c in (stock, cam):
                    c.store(store)
                    res.append([c.load(mode, 0x10 | flip if whole else 1 + unit | flip, unit, v) for v in wins])
                for v, a, b in zip(wins, *res):
                    need(a == b, "mode %#x half %d, window %s: not as in the untouched program (%s)" % (mode, unit + 1, v, [k for k in a if a[k] != b[k]]))
                    n += 1
                if whole:
                    continue
                # and a tall picture, where the redirecting routine must keep out
                ty, th = s["tall"]
                key, tall, mine = 1 + unit | flip, (x0, ty, w, th), store[1]
                keep = [("a read-out it does not name", 0x840, key, [store[0], (0x840, *mine[1:])], {})]
                if mode in s["modes"]:
                    keep += [("no list of the whole sensor", mode, key, store[1:], {}), ("no list at all", mode, key, [], {}),
                             ("a list of the read-out's that is the whole sensor's", mode, key, [store[0], (mode, key, 2, (0, 0, 0, 0), *full)], {}),
                             ("a list that fits the tall picture", mode, key, [store[0], (mode, key, 0, tall, *own)], {}),
                             ("Sony's switch off", mode, key, store, dict(switches=(0, 0, 0, 0))),
                             ("the switch for the whole sensor's list off", mode, key | 8, [store[0], (mode, key | 8, *mine[2:])], dict(switches=(0, 0, 1, 0)))]
                elif mode not in s.get("fifty", {}) and not mode & 0x2000:
                    keep.append(("a mode of Sony's it does not name", mode, key, store, {}))
                if mode in s["modes"]:
                    res = []
                    for c in (stock, cam):
                        c.store(store[:1])
                        res.append(c.load(mode, key, unit, tall))
                    if res[0] != res[1]:
                        for a, q in zip(got(res[1], unit), p):
                            need(set(a) == in_window(s["code"], q, *tall), "mode %#x half %d, no list for the read-out: neither as before nor right" % (mode, unit + 1))
                    n += 1
                for what, m, k, some, more in keep:
                    res = []
                    for c in (stock, cam):
                        c.store(some)
                        res.append(c.load(m, k, unit, tall, **more))
                    need(res[0] == res[1], "mode %#x half %d, tall, %s: not as in the untouched program" % (m, unit + 1, what))
                    n += 1
    return n


def too_large(cam, rng):
    """3: more than the hardware's memory holds."""
    s, n = cam.s, 0
    for unit in (0, 1):
        x0, w = next(iter(s["modes"].values()))[unit]
        y0, h = s["tall"]
        mode, k = next(iter(s["modes"])), 1 if s["code"] == 1 else 2
        rows = range(y0 * k, (y0 + h) * k, 9 if k == 1 else 16)
        big = {(x + rng.randrange(2) + rng.randrange(2) * 2, y) for y in rows for x in range((x0 + 6) * k // 4 * 4, x0 * k + 1200, 4 * k)}
        for lists in ((big, big), (set(sorted(big)[:40001]), big)):
            full = [pack(p) for p in lists]
            cam.store([(mode, 1 + unit, 0, (x0, s["normal"][0], w, s["normal"][1]), [END] * 2, [END] * 2), (0x8000, 0x10, 2, (0, 0, 0, 0), *full)])
            r = cam.load(mode, 1 + unit, unit, (x0, y0, w, h))
            a = got(r, unit)
            need(sum(r["sent"]) <= ROOM[unit], "%d bytes for a room of %d" % (sum(r["sent"]), ROOM[unit]))
            need(sum(map(len, full)) * 4 > ROOM[unit] or sum(map(len, a)), "nothing to see")
            for l, p in zip(a, lists):
                need(set(l) <= in_window(s["code"], p, x0, y0, w, h), "a pixel that is not in the list")
            n += 1
    return n


def steps_of(name, tables, which=("ddxbase", "ddxcopy")):
    return [w for k in which for part in ("cave", "commit") for w in read_words(tables, "%s_%s_%s_v1" % (k, name, part))]


def run(name, firmware, tables, quick):
    t0, rng = time.time(), random.Random(0xDD + len(name))
    cam, stock = Camera(name, firmware, steps_of(name, tables)), Camera(name, firmware)
    a, b, c = open_gate(cam, rng, quick), the_rest(cam, stock, rng, quick), too_large(cam, rng)
    print("%-8s open gate %d, everything else %d, too large a list %d: %d checks, 0 failed (%.0f s)" % (name, a, b, c, a + b + c, time.time() - t0), flush=True)
    # what the contributed step alone does, and that the new one alone does nothing
    only = Camera(name, firmware, steps_of(name, tables, ("ddxbase",)))
    try:
        open_gate(only, random.Random(1), True)
        print("%-8s the redirecting step alone is right too" % name)
    except Wrong as ex:
        print("%-8s the redirecting step alone: %s" % (name, ex))
    alone = Camera(name, firmware, steps_of(name, tables, ("ddxcopy",)))
    print("%-8s the copying step alone changes nothing: %d checks" % (name, the_rest(alone, stock, random.Random(2), True)), flush=True)


def without(job):
    """The checks with one instruction of one routine left out. True: they notice."""
    name, firmware, which, rest, at, code, k, size = job
    c, s = code[:k] + b"\x00\xbf" * (size // 2) + code[k + size:], SENSOR[name]
    try:
        cam, rng = Camera(name, firmware, rest + [(at + j, bytes(4), c[j:j + 4]) for j in range(0, len(c), 4)]), random.Random(7)
        open_gate(cam, rng, True, only=list(s["modes"])[:1] if which == "ddxcopy" else None)
        too_large(cam, rng)
        if which == "ddxbase" or k < 0x30:
            the_rest(cam, Camera(name, firmware), rng, True)
        return False
    except (Wrong, UcError):
        return True
    finally:
        cam = None
        gc.collect()                           # an emulator and its hooks hold each other: without this every copy keeps some 40 MB


def broken(name, firmware, tables, jobs):
    """Every instruction of both routines left out once: noticed?"""
    caves = {k: read_words(tables, "%s_%s_cave_v1" % (k, name)) for k in ("ddxcopy", "ddxbase")}
    commits = [w for k in caves for w in read_words(tables, "%s_%s_commit_v1" % (k, name))]
    for which, cave in caves.items():
        at, code = cave[0][0], b"".join(n for _, _, n in cave)
        rest = commits + caves["ddxbase" if which == "ddxcopy" else "ddxcopy"]
        ins = list(MD.disasm(code, at))
        end = max((i.address for i in ins if i.mnemonic in ("pop.w", "b.w", "b")), default=at)
        ins = [i for i in ins if i.mnemonic != "nop" and i.address <= end]
        with multiprocessing.Pool(jobs) as pool:
            seen = pool.map(without, [(name, firmware, which, rest, at, code, i.address - at, i.size) for i in ins], chunksize=1)
        quiet = ["%x: %s %s" % (i.address, i.mnemonic, i.op_str) for i, ok in zip(ins, seen) if not ok]
        print("%-8s %s broken on purpose: %d of %d noticed%s" % (name, which, len(ins) - len(quiet), len(ins), "; not noticed: " + "; ".join(quiet) if quiet else ""), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("body", nargs="*")
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--tables", required=True)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--broken", action="store_true")
    ap.add_argument("--jobs", type=int, default=2, help="workers for --broken (0.3 GB each)")
    a = ap.parse_args()
    bad = 0
    for x in a.body or BODIES:
        try:
            (broken if a.broken else run)(x, a.firmware, a.tables, a.jobs if a.broken else a.quick)
        except Wrong as ex:
            print("%-8s FAILED: %s" % (x, ex))
            bad = 1
    sys.exit(bad)
