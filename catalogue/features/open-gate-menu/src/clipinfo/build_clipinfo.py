# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Builds the two steps "open gate clips that say what they are" for each body: mp_clipinfo_<suffix>_cave_v1 (the routines of clipinfo.S in a free
place of libmpr.so) and mp_clipinfo_<suffix>_commit_v1 (the calls that go through them), as tables in the form of the kits' expected_mp_*.h.

    python -B build_clipinfo.py [BODY ...] --firmware DIR [--out tab]

On the A7S III, whose free place is too small for all three routines, the second step also changes three words of Sony's own level function (level_words).

The places come from clipinfo_places.py, which finds them in the body's own file each time. Every word of the routines is read back and held to what it
may do before a table is written; the free place, the calls and everything beside them go into the tables as the file has them, so that a camera whose
memory holds anything else is refused.

DIR is the body's extracted update. This and everything else that may be given is explained at the top of clipinfo_places.py. Needs zig (the ziglang package).
"""
import argparse
import os
import re
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from elftools.elf.elffile import ELFFile

import clipinfo_places as places
from clipinfo_places import Bad, need

HERE = Path(__file__).resolve().parent
LINK = """sony_layout = %#x; sony_sps = %#x; sony_nal = %#x; row_long = %#x; row_intra = %#x;
SECTIONS { . = %#x; .text : { *(.text) } /DISCARD/ : { *(.comment) *(.note*) *(.ARM*) *(.eh_frame*) } }
ENTRY(_start)
"""
MD = places.MD
# what each routine may store to: (instruction, address)
STORES = {"layout": {("strh", "[x2]"), ("stp", "[x2, #4]")}, "sps": {("strb", "[x1, #3]")}, "nal": {("strb", "[x10, #0x10]")}}
KINDS = {"ldr", "ldur", "ldrh", "ldrb", "mov", "movk", "cmp", "sub", "lsr", "cbz", "cbnz", "b", "b.eq", "b.ne", "b.ls", "b.lo", "b.hs", "b.hi", "strh", "strb", "stp"}
TALL = 2816                                                     # lines: the smallest open gate size whose HEVC stream says 6.0 (4224x2816); 3840x2560 says 5.0
FORMS = (["-DWITH_NAL", "-DBY_ROW"], ["-DWITH_NAL"], [])       # the fullest one that fits (see clipinfo.S)


def zig():
    return [os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang"]


def link(p, form):
    """The routines for one body: (bytes, {name: address})."""
    h, t = p["hooks"], p["table"]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "link.ld").write_text(LINK % (h["layout"][1], h["sps"][1], h["nal"][1], t + 4, t + 9 * 0x18 + 4, p["free"][0]), encoding="ascii")
        for cmd in (["cc", "-target", "aarch64-linux-gnu"] + form + ["-c", str(places.source("clipinfo.S")), "-o", str(td / "c.o")],
                    ["ld.lld", "-m", "aarch64linux", "-static", "-T", str(td / "link.ld"), str(td / "c.o"), "-o", str(td / "c.elf")]):
            r = subprocess.run(zig() + cmd, capture_output=True, text=True)
            need(r.returncode == 0, "zig %s:\n%s" % (cmd[0], r.stderr[-2000:]))
        with open(td / "c.elf", "rb") as f:
            e = ELFFile(f)
            s = e.get_section_by_name(".text")
            need(s["sh_addr"] == p["free"][0], "the routines are not at the free place")
            text = s.data()
            sym = {x.name: x["st_value"] for x in e.get_section_by_name(".symtab").iter_symbols() if x.name in ("layout", "sps", "nal", "end")}
    need(sym["end"] - sym["layout"] == len(text) and len(text) % 4 == 0, "the routines' length")
    return text, sym


def hold(p, text, sym, form):
    """Every instruction does only what its routine is for: it writes x9-x11 and the few bytes named above, calls nothing, uses no stack, and every way out
    goes to the function Sony's code wanted to call."""
    h, t, at = p["hooks"], p["table"], p["free"][0]
    names = [n for n in ("layout", "sps", "nal") if n in sym]
    ends = [sym[n] for n in names[1:]] + [sym["end"]]
    for n, hi in zip(names, ends):
        lo = sym[n]
        ins = list(MD.disasm(text[lo - at:hi - at], lo))
        need(len(ins) * 4 == hi - lo, "%s: a word that is no instruction" % n)
        stores, reads, last = set(), set(), None
        for i in ins:
            need(i.mnemonic in KINDS, "%s: %s %s is not allowed" % (n, i.mnemonic, i.op_str))
            wr = places.access(i)[1]
            need(all(re.fullmatch(r"[wx](9|10|11)", r) for r in wr), "%s: writes %s" % (n, wr))
            need("sp" not in re.findall(r"[a-z]+", i.op_str), "%s: uses the stack" % n)
            if i.mnemonic.startswith("st"):
                stores.add((i.mnemonic, i.op_str[i.op_str.index("["):]))
            if i.mnemonic.startswith("b") or i.mnemonic.startswith("cb"):
                to = int(i.op_str.split("#")[-1], 16)
                need(to == h[n][1] or i.address < to < hi, "%s: %#x goes to %#x" % (n, i.address, to))      # forwards only: no loop
            if i.mnemonic == "ldr" and "[" not in i.op_str:
                reads.add(int(i.op_str.split("#")[-1], 16))
            last = i
        need(last.mnemonic == "b" and int(last.op_str.split("#")[-1], 16) == h[n][1], "%s does not end in Sony's function" % n)
        need(stores == STORES[n], "%s: stores %s" % (n, stores))
        need(reads == {"layout": {t + 4, t + 9 * 0x18 + 4}}.get(n, {t + 4} if "-DBY_ROW" in form else set()), "%s: reads %s" % (n, [hex(x) for x in reads]))


def call(at, to):
    d = to - at
    need(d % 4 == 0 and -(1 << 27) <= d < 1 << 27, "a call too far")
    return struct.pack("<I", 0x94000000 | (d >> 2) & 0x3FFFFFF)


def row(off, kind, old, new=b""):
    b = lambda x: "{ " + ", ".join("0x%02x" % v for v in x.ljust(16, b"\0")) + " }"
    need(0 < len(old) <= 16 and (not kind or len(new) == len(old)), "a row")
    return "    { %#x, %d, %d, %s, %s },\n" % (off, len(old), kind, b(old), b(new))


def table(name, p, what, rows):
    (first, size), (off, old) = p["kit"]["window"], p["kit"]["guard"]              # av-cam.bin is not changed: the kit's own window, and one guard of it
    return ("/* Generated by build_clipinfo.py from src/clipinfo.S (%s %s): %s Do not edit. */\n" % (p["model"], p["firmware"], what)
            + '#define MP_DESIGN "%s"\n#define MP_AV_FIRST %sUL\n#define MP_AV_BYTES %sUL\n' % (name, first, size)
            + "struct mp_site { u32 off; u8 len; u8 kind; u8 stock[16]; u8 changed[16]; };\n"
            + "static const struct mp_site mp_av[] = {      /* av-cam.bin: file offsets (one guard, nothing is written) */\n" + row(off, 0, bytes.fromhex(old)) + "};\n"
            + "static const struct mp_site mp_lm[] = {      /* libmpr.so: file offsets */\n" + "".join(row(*r) for r in rows) + "};\n")


def level_words(d, p):
    """The three words for Sony's level function. For an HEVC picture it has an answer for 2160 lines, for 4320 and for 1080, and level 4.1 for anything else. With
    the three words it has the one for 2160 lines, the one for 4320 from TALL lines on, the one for 1080, and the one for 2160 again for anything else: that is
    what the encoder writes for 3840x2560 (5.0 up to 29.97p), and for 4224x2816 and larger (6.0). For all of Sony's own sizes the answer stays the same."""
    lv = p["level_words"]
    need(lv, "no room for the HEVC routine, and no place for its answers in the level function")
    (mov, reg), (eq, to_4320), (ne, to_default), to_2160 = lv["mov"], lv["eq"], lv["ne"], lv["to_2160"]
    branch = lambda at, cond, to: struct.pack("<I", 0x54000000 | ((to - at) // 4 & 0x7FFFF) << 5 | cond)
    EQ, NE, HS = 0, 1, 2
    was = [(mov, places.MOVZ(reg, 4320)), (eq, branch(eq, EQ, to_4320)), (ne, branch(ne, NE, to_default))]
    need(all(d[a:a + 4] == w for a, w in was), "the level function's words")
    return [(mov, places.MOVZ(reg, TALL)), (eq, branch(eq, HS, to_4320)), (ne, branch(ne, NE, to_2160))]


def steps(lib, p, text, sym):
    """The rows of both steps: [(offset, kind 1 a site or 0 a guard, the file's bytes, the new bytes)]."""
    d, t, at = lib.d, p["table"], p["free"][0]
    hooks = [(p["hooks"][n][0], call(p["hooks"][n][0], sym[n])) for n in ("layout", "sps", "nal") if n in sym]
    for (a, _), n in zip(hooks, ("layout", "sps", "nal")):
        need(d[a:a + 4] == call(a, p["hooks"][n][1]), "the call at %#x" % a)
    words = [] if "nal" in sym else level_words(d, p)       # no room for the third routine: Sony's own level function gets the answers for the taller HEVC sizes
    calls = sorted(hooks + words[-1:])                      # what the routines' step looks at: the calls and one of the three words
    hooks = sorted(hooks + words)
    guard = lambda a, n=16: (a, 0, d[a:a + n])
    head = guard(0)
    cave = [(at + k, 1, bytes(len(text[k:k + 16])), text[k:k + 16]) for k in range(0, len(text), 16)]
    need(d[at:at + len(text)] == bytes(len(text)), "the free place is not empty")
    # the routines' step: the end of the segment before them, the two parameter rows they read (what no step changes), and the calls still Sony's own
    first = [head] + [guard(a, 4) for a, _ in calls] + [guard(t + 8), guard(t + 9 * 0x18 + 8), guard(at - 16)] + cave
    # the calls' step: the 16 bytes before each call (as far as they are not changed themselves), the routines in place (every byte), and the calls
    second, last = [head] + [(a, 0, new) for a, _, _, new in cave], 0
    for a, new in hooks:
        lo = max(a - 16, last)
        second += [guard(lo, a - lo), (a, 1, d[a:a + 4], new)]
        last = a + 4
    second.sort(key=lambda r: r[0])
    return first, second


def build(body, out):
    lib, p = places.of(body)
    room = p["free"][1] - p["free"][0]
    for form in FORMS:
        text, sym = link(p, form)
        if len(text) <= room:
            break
    need(len(text) <= room, "the free place has %d bytes, the routines need %d" % (room, len(text)))
    hold(p, text, sym, form)
    first, second = steps(lib, p, text, sym)
    names = ["mp_clipinfo_%s_%s_v1" % (p["suffix"], k) for k in ("cave", "commit")]
    what = ("the routines, in the free end of the first segment.", "the calls that go through them%s." % ("" if "nal" in sym else ", and three words of the level function"))
    d = Path(out) / body
    d.mkdir(parents=True, exist_ok=True)
    for n, w, rows in zip(names, what, (first, second)):
        n = n[3:]
        (d / ("expected_mp_%s.h" % n)).write_text(table(n, p, w, rows), encoding="ascii", newline="\n")
    return p, text, sym, first, second, room


def main():
    ap = argparse.ArgumentParser(description=" ".join(__doc__.split("\n\n")[0].split()))
    ap.add_argument("body", nargs="*")
    ap.add_argument("--out", default=str(HERE / "tab"), help="the folder for the tables, each body's in a folder of its own (default: tab beside this file)")
    places.options(ap)
    a = places.parsed(ap)
    places.the_model()                                      # once, before the threads
    bodies, bad = a.body or list(places.BODIES), 0
    with ThreadPoolExecutor(4) as pool:
        for b, f in [(b, pool.submit(build, b, a.out)) for b in bodies]:
            try:
                p, text, sym, first, second, room = f.result()
            except Bad as ex:
                print("%-8s LEFT OUT: %s" % (b, ex))
                bad += 1
                continue
            sites = [r for r in second if r[1]]
            print("%-8s %-8s %s  %3d of %4d free bytes at %#x (%s); calls: %s" % (
                b, p["model"], p["firmware"], len(text), room, p["free"][0], " ".join("%s %#x" % (n, sym[n]) for n in ("layout", "sps", "nal") if n in sym),
                " ".join("%#x" % r[0] for r in sites)))
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Bad as ex:
        sys.exit(str(ex))
