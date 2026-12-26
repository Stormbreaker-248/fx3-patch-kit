# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The level on the histogram screen, in Unicorn: Sony's own functions that say which part of the shooting display is shown on which screen of
the DISP button, run with the stock bytes and with this feature's change, on every body that has a file of this feature.

The camera application builds the shooting display from a list of parts, one list for the viewfinder and one for the rear screen, and keeps a
table beside each: a row for each part, a byte for each screen, 1 = shown. The recipe proves which row is the level's (recipe.py). Here the
functions that read the two tables are found through the only pointer to each table in the file, and run.

The model: the body's own appFw.so, checked against firmware.toml, with the change put in from the feature's own camera file (every byte that
file guards is compared first). A function gets the display object and the number of a part, and answers 1 or 0. The object is empty memory.
What the function looks at in it is found by running it: each word it comes to is given every value from 0 to 9, a byte 0 and 1, and from
each of them the run goes on to the next. On two bodies the viewfinder's function also asks another function of Sony's two questions; that one
is stood in for, and answers 0 and 1. So every way through the function is taken, and nothing is assumed about which value stands for which
screen.

What must hold in every case, or the body fails:
  - The histogram is hidden in some case and shown in some, and there is a case in which stock shows it without the level.
  - With the change the level is shown wherever stock shows it, and wherever stock shows the histogram, and nowhere else.
  - The answer for every other part of the list is the same as in stock. (Asked once for each answer the level, the histogram and the first
    parts of the list give together.)
And a control: with the stock bytes the second rule must fail.

Not shown here: the picture itself, and that the level moves on this screen. The README says what is known about that.

    python catalogue/features/histogram-level-overlay/src/emu_level.py --firmware-root DIR [BODY ...] [--jobs N] [--list]

DIR holds the extracted updates, each under its firmware.toml extracted_as name, as for "catalogue.py check --firmware-root". BODY is a camera
and firmware, such as ILCE-7M4/6.02; without one, all of them. Prints one line per body (PASS / FAIL) and a verdict; exits 1 when a case fails.
--list also prints the functions. Needs the Python package unicorn; the catalogue's check and tests do not run this file.
"""

import argparse
import array
import bisect
import concurrent.futures
import re
import struct
import sys
import time
from pathlib import Path

import unicorn as U
import unicorn.arm64_const as A

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "features" / "histogram-level-overlay")]
import catalib  # noqa: E402
import recipe  # noqa: E402

FEATURE = "histogram-level-overlay"
BASE, THIS, STACK, DONE = 0x5500000000, 0x7000000000, 0x7100000000, 0x7200000000
OBJECT = 0x200000                             # room for the display object: more than the functions reach
X0, X1, W0 = A.UC_ARM64_REG_X0, A.UC_ARM64_REG_X1, A.UC_ARM64_REG_W0
SPOILT = [getattr(A, "UC_ARM64_REG_X%d" % n) for n in range(1, 18)]
WORDS, BYTES, SIGN = range(10), range(2), 24  # the values given to a word and to a byte (or a call); how many first parts are asked each time


def need(ok, text):
    if not ok:
        raise catalib.Refused(text)


class Image:
    """appFw.so with some bytes changed, and the one pointer to a table as the camera's loader leaves it."""

    def __init__(self, data, writes, slot, table):
        e = catalib.Elf(data)
        self.uc = uc = U.Uc(U.UC_ARCH_ARM64, U.UC_MODE_ARM)
        first, code = e.loads[0], bytearray(data[:e.loads[0][5]])
        for at, new in writes:
            code[at:at + len(new)] = new
        code += bytes(-len(code) & 0xFFF)
        uc.mem_map(BASE + first[3], len(code), U.UC_PROT_READ | U.UC_PROT_EXEC)
        uc.mem_write(BASE + first[3], bytes(code))
        uc.mem_map(BASE + (slot & ~0xFFF), 0x1000, U.UC_PROT_READ)
        uc.mem_write(BASE + slot, struct.pack("<Q", BASE + table))
        for at, n, may in ((THIS, OBJECT, U.UC_PROT_READ), (STACK, 0x10000, 3), (DONE, 0x1000, 5)):
            uc.mem_map(at, n, may)
        self.slot, self.seen, self.state, self.hooked = BASE + slot, {}, {}, None
        uc.hook_add(U.UC_HOOK_MEM_READ, self.look, begin=THIS, end=THIS + OBJECT - 1)
        uc.hook_add(U.UC_HOOK_MEM_READ, self.other, begin=BASE + (slot & ~0xFFF), end=BASE + (slot | 0xFFF))

    def look(self, uc, kind, at, size, value, user):
        self.seen.setdefault(at - THIS, size)

    def other(self, uc, kind, at, size, value, user):
        need(at == self.slot and size == 8, "the function reads another pointer than the table's")

    def call(self, uc, at, size, user):
        """A call: the answer the state gives for this function and first argument (0 the first time), and the registers a function may spoil."""
        w = int.from_bytes(uc.mem_read(at, 4), "little")
        to = catalib.a64_bl(w, at - BASE)
        need(w & 0xFFFFFC1F != 0xD63F0000, "a call through a register at %#x" % (at - BASE))
        if to is not None:
            what = to, uc.reg_read(W0)
            self.seen.setdefault(what, 1)
            for r in SPOILT:
                uc.reg_write(r, 0xBAD0BAD0BAD0)
            uc.reg_write(X0, self.state.get(what, (1, 0))[1])
            uc.reg_write(A.UC_ARM64_REG_PC, at + 4)

    def fill(self, state):
        """Put a state in place: {place in the object, or (function called, its first argument): (size, value)}"""
        for old, values in ((self.state, False), (state, True)):
            for at, (size, v) in old.items():
                if isinstance(at, int):
                    self.uc.mem_write(THIS + at, (v if values else 0).to_bytes(size, "little"))
        self.state = state

    def ask(self, fn, part):
        """The function's answer for a part of the list."""
        uc = self.uc
        if self.hooked != fn:
            need(self.hooked is None or uc.hook_del(self.hook) is None, "")
            self.hook, self.hooked = uc.hook_add(U.UC_HOOK_CODE, self.call, begin=BASE + fn, end=BASE + fn + 0x400), fn
        uc.reg_write(X0, THIS)
        uc.reg_write(X1, part)
        uc.reg_write(A.UC_ARM64_REG_LR, DONE)
        uc.reg_write(A.UC_ARM64_REG_SP, STACK + 0x8000)
        uc.emu_start(BASE + fn, DONE, count=400)
        need(uc.reg_read(A.UC_ARM64_REG_PC) == DONE, "the function at %#x did not come back" % fn)
        return uc.reg_read(W0)


def code_words(data, e):
    w = array.array("I")
    w.frombytes(data[:e.loads[0][5] & ~3])
    if sys.byteorder != "little":
        w.byteswap()
    return w


def entries(words, pointers):
    """The starts of functions, in order: what is called, what a pointer in the file leads to, and what is jumped to from far off, if the code
    before it does not run into it."""
    out = {v for v in pointers if 0 < v < 4 * len(words)}
    for i, w in enumerate(words):
        if w >> 26 & 31 == 5:                                # b, bl
            to = i + (w & 0x3FFFFFF) - ((w & 0x2000000) << 1)
            if w >> 31 or (abs(to - i) > 0x200 and 0 < to < len(words) and (words[to - 1] in (0xD65F03C0, 0xD503201F) or words[to - 1] >> 26 == 5)):
                out.add(4 * to)
    return sorted(out)


def readers(data, e, words, slot, starts):
    """The starts of the functions that load the pointer at `slot`."""
    imm, out = (slot & 0xFFF) >> 3, set()
    low = b"[" + b"".join(re.escape(bytes([(imm & 0x3F) << 2 | k])) for k in range(4)) + b"]"
    for m in re.finditer(b"(?s)(?=." + low + re.escape(bytes([0x40 | imm >> 6])) + b"\xf9)", data[:e.loads[0][5]]):
        at = m.start()                                       # ldr xM, [xN, #the slot's place on its page]
        if at & 3:
            continue
        page = words[at >> 2] >> 5 & 31
        for k in range((at >> 2) - 1, (at >> 2) - 13, -1):   # the ADRP that made xN, with no jump in between
            w = words[k]
            if catalib.a64_adrp(w, 4 * k) == (page, slot & ~0xFFF):
                out.add(starts[bisect.bisect_right(starts, at) - 1])
                break
            if w >> 26 & 31 == 5 or w & 0x7C000000 == 0x34000000 or w & 0xFF000010 == 0x54000000 or w >> 25 == 0x6B:
                break
    return out


def states(img, fn, part):
    """Every way through the function: the states (see fill) that lead there."""
    out, todo = [], [{}]
    while todo:
        state = todo.pop()
        img.seen = {}
        img.fill(state)
        img.ask(fn, part)
        new = next(((at, s) for at, s in img.seen.items() if at not in state), None)
        if new is None:
            out.append(state)
        else:
            need(new[1] in (1, 4) and len(out) + len(todo) < 50000, "the function at %#x looks at too much" % fn)
            todo += [{**state, new[0]: (new[1], v)} for v in (WORDS if new[1] == 4 else BYTES)]
    return out


def check(name, firmware_root):
    """One body: {name, bad, cases, lines, seconds}"""
    began, out = time.time(), {"name": name, "bad": [], "cases": 0, "lines": []}
    try:
        doc = catalib.load_json(ROOT / "cameras" / name / (FEATURE + ".json"))
        fw = catalib.load_toml(ROOT / "cameras" / name / "firmware.toml")
        data = catalib.read_files(fw, ["appFw.so"], catalib.firmware_dir(fw, None, firmware_root))["appFw.so"]
        e, writes = catalib.Elf(data), []
        for o in (o for m in doc["target"]["modules"] for o in m["ops"]):
            old = bytes.fromhex(o["bytes"] if o["op"] == "guard" else o["old"])
            need(e.at(int(o["addr"], 16), len(old)) == old, "a guarded byte of the camera file is not this appFw.so's")
            if o["op"] == "write":
                writes.append((int(o["addr"], 16), bytes.fromhex(o["new"])))
        words = code_words(data, e)
        view = recipe.views(doc["inputs"], data)
        starts = entries(words, view["pointers"])
        for v in view["views"]:
            found, late = 0, None
            stock, new = Image(data, [], v["slot"], v["table"]), Image(data, writes, v["slot"], v["table"])
            for fn in sorted(readers(data, e, words, v["slot"], starts)):
                try:
                    ways = states(stock, fn, v["level"])
                except U.UcError as why:                     # not one of these functions: a function that only passes the table on
                    late = "%#x: %s" % (fn, why)
                    continue
                found += 1
                one(out, v, fn, ways, stock, new)
            need(found, "%s: no function that reads the table was found (%s)" % (v["name"], late))
    except (catalib.Refused, OSError, ValueError, KeyError) as why:
        out["bad"].append(str(why))
    out["seconds"] = time.time() - began
    return out


def place(at):
    return "+%#x" % at if isinstance(at, int) else "%#x(%#x)" % at


def one(out, v, fn, ways, stock, new):
    """One function, every way through it."""
    level, histogram, kinds, control = v["level"], v["histogram"], {}, 0
    names = "%s, function %#x" % (v["name"], fn)
    for state in ways:
        stock.fill(state)
        new.fill(state)
        was, shown, now = stock.ask(fn, level), stock.ask(fn, histogram), new.ask(fn, level)
        out["cases"] += 1
        text = "%s, %s" % (names, ", ".join("%s = %d" % (place(at), x) for at, (_, x) in state.items()) or "always")
        if now != (was | shown):
            out["bad"].append("%s: the level is %s where stock has it %s and the histogram %s" % ((text,) + tuple(("hidden", "shown")[bool(x)] for x in (now, was, shown))))
        control += was != (was | shown)
        kind = was, shown, tuple(stock.ask(fn, p) for p in range(min(SIGN, v["parts"])))
        if kind not in kinds:
            kinds[kind] = text
            for part in range(v["parts"]):
                if part != level and stock.ask(fn, part) != new.ask(fn, part):
                    out["bad"].append("%s: part %d (%s) changes too" % (text, part, v["names"][part]))
    need({k[1] for k in kinds} == {0, 1} and control, "%s: the histogram is never shown, or never without the level" % names)
    out["lines"].append("%s: looks at %s; %d cases, %d kinds of answer, all %d parts; the level is new in %d cases" % (
        names, ", ".join(sorted({place(at) for state in ways for at in state})), len(ways), len(kinds), v["parts"], control))


def main(argv=None):
    have = sorted("%s/%s" % p.parts[-3:-1] for p in (ROOT / "cameras").glob("*/*/%s.json" % FEATURE))
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("body", nargs="*", help="a camera and firmware, such as ILCE-7M4/6.02 (all of them without one)")
    ap.add_argument("--firmware-root", required=True, help="a folder holding extracted updates, each under its firmware.toml extracted_as name")
    ap.add_argument("--jobs", type=int, default=4, help="how many bodies to run side by side")
    ap.add_argument("--list", action="store_true", help="also print the functions")
    a = ap.parse_args(argv)
    for name in a.body:
        if name not in have:
            ap.error("%s has no file of this feature; these have: %s" % (name, ", ".join(have)))
    failed = cases = 0
    with concurrent.futures.ProcessPoolExecutor(max(1, a.jobs)) as pool:
        for r in pool.map(check, a.body or have, [a.firmware_root] * len(a.body or have)):
            failed, cases = failed + bool(r["bad"]), cases + r["cases"]
            print("%s %-14s %5d cases, %d functions (%.0f s)" % ("FAIL" if r["bad"] else "PASS", r["name"], r["cases"], len(r["lines"]), r["seconds"]))
            for text in r["bad"][:12] + (["... and %d more" % (len(r["bad"]) - 12)] if len(r["bad"]) > 12 else []) + (r["lines"] if a.list else []):
                print("     " + text)
            sys.stdout.flush()
    print("%s: %d bodies, %d failed; %d cases" % ("FAILED" if failed else "OK", len(a.body or have), failed, cases))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
