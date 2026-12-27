# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Unit tests for the Log and gamut rows (standard library only; no firmware file is needed).

Seven bodies compute the picture's curve only when one of its inputs has changed; there the block asks for it after a new table (menu.c, ask()),
through a place the builder works out of Sony's code (pp.py, curve_module()). That way is tried here on a made-up program of both kinds. After each
change of the camera's mode the block looks again (menu.c, pp_mode()); the builder finds that place by the name of Sony's class (pp.py, mode_end()),
and it is tried here on a made-up application, right once and then wrong in one respect at a time. The page and the camera files are held to the body files. What the block does in a camera is another matter: Arcane Lantern's research tools run it
with Sony's own code behind it."""

import json
import re
import struct
import sys
import tomllib
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
FEATURE = CATALOGUE / "features" / "log-gamut-rows"
sys.path.insert(0, str(FEATURE / "src"))

import pp  # noqa: E402

BODIES = {p.stem: pp.load_body(p) for p in sorted((FEATURE / "src" / "bodies").glob("*.toml"))}
PAGE = (FEATURE / "README.md").read_text(encoding="utf-8")
STATE, GATE, OWN, SCENE, TABLE = 0x1F6E8A8, 0x1AC, 0x2C, 0x30, 0x207585C      # of the made-up program: the module, its inputs, the curve's among them
KEPT = STATE + GATE + OWN + 4 + SCENE


# ---- a few Thumb-2 instructions, as bytes
def hw(*h):
    return struct.pack("<%dH" % len(h), *h)


def mov(kind, rd, v):
    """movw / movt rd, #v"""
    return hw((0xF240 if kind == "w" else 0xF2C0) | (v >> 11 & 1) << 10 | v >> 12, (v >> 8 & 7) << 12 | rd << 8 | v & 0xFF)


def far(kind, at, to):
    """bl / b.w from `at` to `to`"""
    d = to - at - 4
    s, i1, i2 = d >> 24 & 1, d >> 23 & 1, d >> 22 & 1
    return hw(0xF000 | s << 10 | d >> 12 & 0x3FF, (0xD000 if kind == "bl" else 0x9000) | (i1 ^ s ^ 1) << 13 | (i2 ^ s ^ 1) << 11 | d >> 1 & 0x7FF)


def add(rd, rn, v):
    """add.w rd, rn, #v, for a number of at most eight bits side by side"""
    x = v
    if v > 0xFF:
        turn = next(n for n in range(8, 32) if 0x80 <= (v << n | v >> 32 - n) & 0xFFFFFFFF < 0x100)
        x = turn << 7 | (v << turn | v >> 32 - turn) & 0x7F
    return hw(0xF100 | (x >> 11) << 10 | rn, (x >> 8 & 7) << 12 | rd << 8 | x & 0xFF)


class Program:
    """A made-up coprocessor program with a curve module of one of the two kinds."""
    SET, CALC, CURVE, HELPER, FILL, COMPARE, CHOICE, NUMBER, ROWS = (pp.CP_BASE + 0x400 * k for k in range(1, 10))

    def __init__(self, compares):
        self.cp = bytearray(b"\x00\xbf" * 0x2000)                      # nop
        w = lambda r, v, k="w": mov(k, r, v >> (16 if k == "t" else 0) & 0xFFFF)
        # the compute step and the function right behind it
        n = self.put(self.CALC, w(1, STATE), w(0, 0x3F88), w(2, 0xA94), w(1, STATE, "t"), hw(0x5C08), hw(0xF080, 0x0001), hw(0xFB10, 0x1002), w(2, 0x1FCC),
                     add(1, 1, GATE), hw(0x4402), hw(0x2000))
        n = self.put(n, far("b", n, n + 4))
        if compares:                                                    # goes on only when the first byte of the inputs is 1
            n = self.put(n, hw(0xB5F0, 0xAF03), hw(0x468A), hw(0x4614), hw(0xF89A, 0x0000), hw(0x2801), hw(0xD106), add(1, 10, OWN))
        else:
            n = self.put(n, hw(0xB5F0, 0xAF03), hw(0x460D), hw(0x4614), add(1, 5, OWN))
        self.put(n, far("bl", n, self.CURVE))
        # the set function
        if not compares:
            self.put(self.SET, hw(0xB138), w(1, STATE), w(1, STATE, "t"), add(1, 1, GATE + OWN), far("b", self.SET + 14, self.HELPER))
            return
        n = self.put(self.SET, hw(0xB160), hw(0xB5D0, 0xAF02), w(4, STATE), w(4, STATE, "t"), add(1, 4, GATE + OWN))
        n = self.put(n, far("bl", n, self.HELPER))
        self.put(n, hw(0xF884, GATE), hw(0xBDD0))
        # the helper, the start-up in front of it, the function that fills its table
        self.put(self.HELPER + 8, w(2, TABLE), w(2, TABLE, "t"))
        start = self.HELPER - 0x52
        n = self.put(start, hw(0xB5B0), w(2, TABLE), w(2, TABLE, "t"))
        self.put(n, far("b", n, self.FILL))
        n = self.put(self.FILL, w(0, self.COMPARE | 1), w(0, self.COMPARE | 1, "t"))
        n = self.put(n, far("bl", n, self.CURVE))
        self.put(n, far("bl", n, self.CHOICE))
        n = self.put(self.CHOICE, far("bl", self.CHOICE, self.CURVE))
        n = self.put(n, far("bl", n, self.CURVE))
        self.put(n, far("bl", n, self.NUMBER))
        self.put(self.COMPARE + 0x40, hw(0x6808 | SCENE >> 2 << 6))     # ldr r0, [r1, #0x30]
        self.put(self.NUMBER, hw(0x2107))
        for k, (at, size) in enumerate(((0x1500000, 0x7000), (0x1600000, 0x40), (0x2100000, 0x200))):
            self.put(self.ROWS + 12 * k, struct.pack("<III", k, at, size))

    def put(self, at, *parts):
        b = b"".join(parts)
        self.cp[at - pp.CP_BASE:at - pp.CP_BASE + len(b)] = b
        return at + len(b)

    def cpat(self, a, n):
        return pp.Files.cpat(self, a, n)

    def body(self, **more):
        return {"coprocessor": {"curve_set": self.SET, "curve_calc": self.CALC, "save_form": "rows", "save_rows": self.ROWS, "save_n": 3, **more}}


class CurveModule(unittest.TestCase):
    SPANS = {"SP_CURVE": (0xE06EA8, [b"\0" * 516])}

    def module(self, p, spans=None, **more):
        known = Program(True)                                           # the shapes of the made-up functions stand in for those of Sony's
        with mock.patch.multiple(pp, CURVE_HELPER=pp.code_shape(known, known.HELPER, 38), CURVE_COMPARE={pp.code_shape(known, known.COMPARE, 412): (412, SCENE)},
                                 CURVE_NUMBER={pp.code_shape(known, known.NUMBER, 366): 366}):
            return pp.curve_module(p.body(**more), p, spans or self.SPANS)

    def refused(self, why, p, **kw):
        with self.assertRaisesRegex(pp.Refused, why):
            self.module(p, **kw)

    def test_numbers(self):
        """what the test writes, the builder reads"""
        for v in (0, 0x1234, 0x8B08, 0xFFFF):
            for k, name in (("w", "w"), ("t", "t")):
                self.assertEqual(pp.t_mov(*struct.unpack("<HH", mov(k, 4, v))), (name, 4, v))
        for to in (0x108000, 0x9D0C54, 0x9D0C56, 0xFFFFFE):
            for k in ("b", "bl"):
                self.assertEqual(pp.t_far(0x9CF944, *struct.unpack("<HH", far(k, 0x9CF944, to))), (k, to))
        for v in (0, 0x2C, 0xFF, 0x1A8, 0x1D4, 0x1D8, 0x2F8, 0x328, 0x330):
            self.assertEqual(pp.t_add(*struct.unpack("<HH", add(1, 10, v)), 10, 1), v)
            self.assertIsNone(pp.t_add(*struct.unpack("<HH", add(1, 10, v)), 9, 1))

    def test_a_curve_for_every_picture(self):
        p = Program(False)
        self.assertEqual(self.module(p), (None, []))
        self.refused("computes its curve at every picture", p, kept=KEPT)
        p.put(p.CALC + 44 - 4 + 8, hw(0xD000))                          # a way round the curve's function: not this kind
        self.refused("tests something", p)

    def test_a_curve_only_after_a_change(self):
        p = Program(True)
        kept, guards = self.module(p, kept=KEPT)
        self.assertEqual(kept, KEPT)
        self.assertEqual([(a, len(b)) for a, b, _why in guards], [(p.SET, 28), (p.COMPARE, 16), (p.COMPARE + 0x40, 16)])
        self.assertTrue(all(b == p.cpat(a, len(b)) for a, b, _why in guards))
        for wrong in (KEPT + 4, KEPT - 4, KEPT ^ 0x40, STATE):
            self.refused("kept must be 0x%x" % KEPT, p, kept=wrong)
        self.refused("kept must be", p)                                 # a body file that leaves it out

    def test_never_on_a_saved_or_written_place(self):
        p = Program(True)
        self.refused("one of the block's spans", p, kept=KEPT, spans={"SP_SG3": (KEPT & ~63, [b"\0" * 4])})
        p.put(p.ROWS + 12, struct.pack("<III", 1, KEPT - 0x100, 0x101))
        self.refused("save item 1", p, kept=KEPT)

    def test_other_code_is_refused(self):
        for name, at, new, why in (("the compare", Program.COMPARE + 100, hw(0x2001), "compare's known form"), ("the helper", Program.HELPER + 20, hw(0x2001), "helper"),
                                   ("the table's number", Program.NUMBER + 30, hw(0x2001), "table's number"), ("the answer", Program.SET + 22, hw(0xF884, GATE + 1), "answer"),
                                   ("the set function's inputs", Program.SET + 14, add(1, 4, GATE + 0x7C), "inputs the curve is computed from"),
                                   ("the set function", Program.SET, hw(0xBF00), "set function")):
            with self.subTest(name):
                p = Program(True)
                p.put(at, new)
                self.refused(why, p, kept=KEPT)


def branch(kind, at, to):
    """bl / b of the 64-bit instructions from `at` to `to`"""
    return (0x94000000 if kind == "bl" else 0x14000000) | (to - at) // 4 & 0x3FFFFFF


class App:
    """A made-up camera application: Sony's mode change step with its class, and the thread that runs a step and deletes it."""
    THREAD, END, GONE, FREE, RUN, SUB, OUTER, NAME = 0x200, 0x400, 0x600, 0x700, 0x800, 0x3000, 0x3078, 0x3801
    KIND, TABLE = 0x5000, 0x5100                                         # its type's record and its function table, in the second segment
    HEAD = [0xA9BE7BFD, 0x910003FD, 0xF9000BF3, 0xAA0003F3]
    TO, REG = 0x76C, 19                                                 # the step keeps the mode it was asked for here, behind x19

    def __init__(self):
        self.app = bytearray(struct.pack("<I", 0xD503201F) * 0x1000)     # nop
        self.seg0_end = len(self.app)
        self.app[self.NAME:self.NAME + len(pp.MODE_STEP)] = pp.MODE_STEP
        self.relative = {self.KIND + 8: self.NAME, self.TABLE + 8: self.KIND, self.TABLE + 0x10: self.END, self.TABLE + 0x18: self.GONE, self.TABLE + 0x20: self.RUN}
        g = self.GONE
        self.put(g, *self.HEAD, branch("bl", g + 16, self.END), 0xAA1303E0, 0xF9400BF3, 0xA8C27BFD, 0xD2800001 | 0x838 << 5, 0xF2A00021, branch("b", g + 40, self.FREE))
        self.thread(self.THREAD)
        store = lambda k: 0xB9000000 | (self.TO + k) // 4 << 10 | self.REG << 5
        at = self.RUN + 0x100
        self.put(at, branch("bl", at, self.SUB), 0xB9400000, store(4), branch("bl", at + 12, self.OUTER), 0xB9400000, store(12))
        self.last = self.RUN + 0x9CC
        self.put(self.last, branch("bl", self.last, self.SUB), 0xAA0003FA, branch("bl", self.last + 8, self.SUB + 20), 0xB9400000 | self.TO // 4 << 10 | self.REG << 5 | 22)

    def thread(self, at):
        self.put(at, 0xF9000000 | 0x88 // 8 << 10 | 19 << 5 | 20)        # str x20, [x19, #0x88]
        for k, word in ((0x20, 0x10), (0x40, 8)):                       # through the class: run, then the deleting function
            self.put(at + k, 0xF9400280, 0xF9400001 | word // 8 << 10, 0xAA1403E0, 0xD63F0020)
        self.put(at + 0x50, 0xF9000000 | 0x88 // 8 << 10 | 19 << 5 | 31)

    def put(self, at, *words):
        self.app[at:at + 4 * len(words)] = struct.pack("<%dI" % len(words), *words)

    def u32(self, at):
        return struct.unpack_from("<I", self.app, at)[0]


class ModeChange(unittest.TestCase):
    def refused(self, why, a):
        with self.assertRaisesRegex(pp.Refused, why):
            pp.mode_end(a, a.relative)

    def test_found_by_the_name_of_the_class(self):
        a = App()
        self.assertEqual(pp.mode_end(a, a.relative), {"gone": a.GONE, "head": a.HEAD, "sub": a.SUB, "outer": a.OUTER})

    def test_no_class_or_two(self):
        a = App()
        a.app[a.NAME + 3] ^= 1
        self.refused("0 tables of its class", a)
        a = App()
        a.relative.update({k + 0x100: v for k, v in a.relative.items() if k >= a.TABLE})
        self.refused("2 tables of its class", a)

    def test_only_the_step_thread_deletes_it(self):
        for name, change, why in (("a direct call", lambda a: a.put(0x100, branch("bl", 0x100, a.GONE)), "somebody else calls"),
                                  ("a jump", lambda a: a.put(0x100, branch("b", 0x100, a.GONE)), "somebody else calls"),
                                  ("another pointer", lambda a: a.relative.update({0x6000: a.GONE}), "somebody else calls"),
                                  ("a branch into its head", lambda a: a.put(0x100, branch("b", 0x100, a.GONE + 8)), "first 16 bytes"),
                                  ("a conditional branch into its head", lambda a: a.put(a.GONE - 8, 0x54000000 | (12 // 4) << 5), "head"),
                                  ("a thread that does not clear its note", lambda a: a.put(a.THREAD + 0x50, 0xD503201F), "0 places that run a step"),
                                  ("a thread that returns before", lambda a: a.put(a.THREAD + 0x34, 0xD65F03C0), "0 places that run a step"),
                                  ("two threads", lambda a: a.thread(0x100), "2 places that run a step")):
            with self.subTest(name):
                a = App()
                change(a)
                self.refused(why, a)

    def test_the_deleting_function_has_the_known_form(self):
        for k in range(11):
            with self.subTest(k):
                a = App()
                a.put(a.GONE + 4 * k, 0xD503201F)
                self.refused("known form", a)
        a = App()
        a.put(a.GONE + 16, branch("bl", a.GONE + 16, a.END + 4))        # another function than the class's own
        self.refused("known form", a)

    def test_the_two_words(self):
        first = App.RUN + 0x100
        again = lambda a, *w: a.put(a.last, *w)
        for name, change, why in (("none", lambda a: a.put(first + 8, 0xD503201F), "at 0 places"),
                                  ("kept elsewhere", lambda a: a.put(first + 20, 0xB9000000 | (a.TO + 8) // 4 << 10 | a.REG << 5), "at 0 places"),
                                  ("two pairs", lambda a: a.app.__setitem__(slice(first + 0x40, first + 0x58), b"".join(struct.pack("<I", w) for w in (
                                      branch("bl", first + 0x40, a.SUB), *(a.u32(first + 4 * k) for k in (1, 2)), branch("bl", first + 0x4C, a.OUTER), *(a.u32(first + 4 * k) for k in (4, 5))))),
                                   "at 2 places"),
                                  ("never written", lambda a: again(a, 0xD503201F), "does not leave the mode"),
                                  ("asked for once more", lambda a: a.put(a.last + 0x40, branch("bl", a.last + 0x40, a.SUB)), "does not leave the mode"),
                                  ("another value is written", lambda a: again(a, *(a.u32(a.last + 4 * k) for k in range(3)), 0xB9400000 | (a.TO + 4) // 4 << 10 | a.REG << 5 | 22),
                                   "does not leave the mode")):
            with self.subTest(name):
                a = App()
                change(a)
                self.refused(why, a)


class Files(unittest.TestCase):
    def name(self, body):
        return tomllib.loads((CATALOGUE / "cameras" / body["model"] / "camera.toml").read_text(encoding="utf-8"))["name"]

    def test_the_page_names_the_seven(self):
        first = lambda s: {n.strip().removeprefix("The ").removeprefix("the ") for n in re.split(r",| and ", re.search(s, PAGE.replace("\n", " "))[1])}
        self.assertEqual(first(r"asks for the curve\.\*\* (.+?) compute the curve anew for every picture"),
                         {self.name(b) for b in BODIES.values() if "kept" not in b["coprocessor"]})
        self.assertEqual(first(r"so a new table shows by itself\. (.+?) compute it only when"), {self.name(b) for b in BODIES.values() if "kept" in b["coprocessor"]})

    def test_the_camera_files(self):
        for stem, b in BODIES.items():
            with self.subTest(stem):
                c, kept = json.loads((CATALOGUE / "cameras" / b["model"] / b["firmware"] / "log-gamut-rows.json").read_text(encoding="utf-8")), b["coprocessor"].get("kept")
                blk, hook = c["target"]["modules"]
                self.assertEqual([blk["name"], hook["name"]], [b["design"]["block"], b["design"]["hook"]])
                # ten jumps, each through the slot of the gamma rows to its own entry of the block's header
                at = {int(o["addr"], 16): bytes.fromhex(o["new"]) for o in blk["ops"] if o.get("alloc") == "code" and o["op"] == "write"}
                entries = struct.unpack_from("<10I", at[0x18])
                jumps = [struct.unpack("<4I", bytes.fromhex(o["new"])) for o in hook["ops"] if o["op"] == "write"]
                self.assertTrue(all(w[0] & 0x9F00001F == 0x90000010 and w[1] & 0xFFC003FF == 0xF9400210 and w[2] & 0xFFC003FF == 0x91000210 and w[3] == 0xD61F0200 for w in jumps))
                self.assertEqual(sorted((w[2] >> 10 & 0xFFF) + pp.G_OFF for w in jumps), sorted(entries))
                self.assertEqual(len(set(entries)), 10)
                self.assertTrue({"curve_set", "curve_calc"} <= set(b["coprocessor"]))
                code = b"".join(bytes.fromhex(o["new"]) for o in blk["ops"] if o.get("alloc") == "code" and o["op"] == "write")
                words = struct.unpack("<%dI" % (len(code) // 4), code[:len(code) // 4 * 4])
                formed = lambda v: any(x & 0x7F800000 == 0x52800000 and x >> 5 & 0xFFFF == v & 0xFFFF and any(
                    y & 0x7F80001F == 0x72800000 | x & 31 and y >> 5 & 0xFFFF == v >> 16 for y in words[k + 1:k + 12]) for k, x in enumerate(words))
                if kept:                                                # movz and movk of the place, in the block
                    self.assertTrue(formed(kept))
                    self.assertFalse(formed(kept + 4) or formed(kept - 4))


if __name__ == "__main__":
    unittest.main()
