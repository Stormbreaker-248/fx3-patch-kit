# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Builds the steps "bad pixels in the right place" for the four bodies whose open gate needs more than the lists of the whole sensor, as word tables
(expected_words_<step>.h, the form src/ogmenu.py reads):

    ddxcopy_<body>_cave_v1    the copying routine (hotpixel.c, hotpixel.S) in a free place of the coprocessor's program (cpapp-b.bin)
    ddxcopy_<body>_commit_v1  one word: the call that goes through it
    ddxbase_a7cr_cave_v1, ddxbase_a7cr_commit_v1    Maximapple's step (redirect.S) for the A7CR, which had none

    python -B build_hotpixel.py [BODY ...] --firmware DIR [--out tab]

DIR holds the extracted updates, one folder per body (a7r5_400, a7cr_201, a6700_200, zve10m2_102). Every address is held to the camera's own file: the
code of Sony's functions there, the one call, the hardware's table, and that the free place is empty. Every instruction of the compiled routine is read
back and held to what it may do. Needs zig (the ziglang package), capstone and pyelftools.
"""
import argparse
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from elftools.elf.elffile import ELFFile

HERE = Path(__file__).resolve().parent
BASE = 0x108000
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
PLACES = (0xFF080000, 0x30000, 0, 0xFF0B0000, 0x30000, 0x30000, 0xFF000000, 0x20000, 0)
FRAME = 0x50                                            # the stack Sony's function takes: nine registers and 0x2c bytes
FLAGS = ["-target", "thumb-freestanding-eabi", "-mcpu=cortex_a9", "-Os", "-ffreestanding", "-fno-unwind-tables", "-fno-asynchronous-unwind-tables", "-fno-stack-protector", "-fomit-frame-pointer", "-fno-sanitize=all", "-Wall", "-Wextra", "-Werror"]
# copy: Sony's copying routine; load: the function that calls it; at: the free place for the routine; desc, cache: which words of load's stack hold them;
# redirect: Maximapple's step (theirs: as it was contributed for this body), with the rows of the camera's normal picture
BODIES = {
    "a7r5": dict(model="ILCE-7RM5", fw="4.00", build="a7r5_400", form="BIN2", copy=0x75943A, load=0x89C886, places=0xD1274C, at=0xBEFD00, desc=7, cache=6, stub=(0x89CA08, 0x89CA16),
                 redirect=dict(at=0xBEFF40, call=0x89D30C, lookup=0x89D442, next=0x89D312, rows=2692, theirs=True)),
    "a7cr": dict(model="ILCE-7CR", fw="2.01", build="a7cr_201", form="BIN2", copy=0x78D00A, load=0x8DF334, places=0xD56484, at=0xC2FD00, desc=7, cache=6,
                 redirect=dict(at=0xC2FF40, call=0x8DFE3C, lookup=0x8DFFA2, next=0x8DFE42, rows=2692)),
    "a6700": dict(model="ILCE-6700", fw="2.00", build="a6700_200", form="SHIFT", copy=0x77A7E6, load=0x8C3AD8, places=0xD35958, at=0xC12D80, desc=7, cache=6,
                  redirect=dict(at=0xC12F40, call=0x8C45E0, lookup=0x8C4746, next=0x8C45E6, rows=3348, kind=["APSC"], theirs=True)),
    "zve10m2": dict(model="ZV-E10M2", fw="1.02", build="zve10m2_102", form="SHIFT", copy=0x74F096, load=0x31A548, places=0xCC5F3C, at=0xBC3D00, desc=5, cache=6,
                    redirect=dict(at=0xBC3F40, call=0x8649C4, lookup=0x864C44, next=0x8649C8, rows=3348, kind=["APSC", "OLDER"], theirs=True)),
}

# the emulator's: which of the loader's calls asks for the unit's number, sets the origin, sends the lengths, and sends a list as it is
LOADER_CALLS = {
    "a7r5": dict(unit=0x7594D0, origin=0x759534, lengths=0x7594EC, fast=0x25E1DC),
    "a7cr": dict(unit=0x78D0A0, origin=0x78D104, lengths=0x78D0BC, fast=0x26AE18),
    "a6700": dict(unit=0x77A87C, origin=0x77A8E0, lengths=0x77A898, fast=0x2684C0),
    "zve10m2": dict(unit=0x74F12C, origin=0x74F190, lengths=0x74F148, fast=0x255F44),
}


class Bad(Exception):
    pass


def need(ok, why):
    if not ok:
        raise Bad(why)


def branch(at, to, link):
    d = to - (at + 4)
    need(d % 2 == 0 and -(1 << 24) <= d < 1 << 24, "a branch too far")
    s, i1, i2 = d >> 24 & 1, d >> 23 & 1, d >> 22 & 1
    return struct.pack("<HH", 0xF000 | s << 10 | d >> 12 & 0x3FF, (0xD000 if link else 0x9000) | (1 ^ i1 ^ s) << 13 | (1 ^ i2 ^ s) << 11 | d >> 1 & 0x7FF)


def zig(*cmd):
    r = subprocess.run([os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang", *map(str, cmd)], capture_output=True, text=True)
    need(r.returncode == 0, "zig %s:\n%s" % (cmd[0], r.stderr[-3000:]))


def link(sources, defs, at, syms, first):
    """The sources, compiled and linked for `at`: the bytes. `first`: the symbol that must stand at its start."""
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        objs = []
        for s in sources:
            zig("cc", *FLAGS, *["-D%s" % d for d in defs], "-c", HERE / s, "-o", td / (s + ".o"))
            objs.append(td / (s + ".o"))
        (td / "link.ld").write_text("".join("%s = %#x;\n" % kv for kv in syms.items()) + "SECTIONS { . = %#x; .text : { %s } /DISCARD/ : { *(.comment) *(.note*) *(.ARM*) } }\nENTRY(%s)\n"
                                    % (at, " ".join('"*%s.o"(.text .text.*)' % s for s in sources), first), encoding="ascii")
        zig("ld.lld", "-m", "armelf", "-static", "-O1", "-T", td / "link.ld", *objs, "-o", td / "x.elf")
        with open(td / "x.elf", "rb") as f:
            e = ELFFile(f)
            t = e.get_section_by_name(".text")
            need(t["sh_addr"] == at, "the code is not at its place")
            extra = [s.name for s in e.iter_sections() if s["sh_flags"] & 2 and s.name != ".text" and s["sh_size"]]
            need(not extra, "more than code: %s" % extra)
            sym = {x.name: x["st_value"] & ~1 for x in e.get_section_by_name(".symtab").iter_symbols()}
            need(sym[first] == at, "%s is not first" % first)
            return t.data().ljust(-(-t["sh_size"] // 4) * 4, b"\0"), sym


def hold(text, at, ways_out, name):
    """Reads every instruction back: no call out, no way out but ways_out and the return, stores only to the stack or (the routine) through a register."""
    seen, stores = 0, []
    for i in MD.disasm(text, at):
        seen += i.size
        m = i.mnemonic.replace(".w", "")
        need(not m.startswith(("svc", "bkpt", "udf", "mcr", "mrc", "cps", "v", "msr", "mrs", "ldrex", "strex")), "%s: %s" % (name, m))
        if m.startswith("b") and not m.startswith(("bic", "bfi", "bfc")) or m.startswith("cb"):
            if m == "bx":
                need(i.op_str == "lr", "%s: bx %s" % (name, i.op_str))
                continue
            to = int(i.op_str.split("#")[-1], 16)
            need(at <= to < at + len(text) or (to, m in ("bl", "blx")) in ways_out, "%s: %#x goes to %#x" % (name, i.address, to))
        if m.startswith("st"):
            stores.append(i.op_str)
    need(len(text) - seen < 4, "%s: a word that is no instruction, after %d of %d" % (name, seen, len(text)))
    return stores


def redirect(b):
    r = b["redirect"]
    return link(["redirect.S"], ["NORMAL_ROWS=%d" % r["rows"], *r.get("kind", ())], r["at"], {"sony_lookup": r["lookup"], "sony_load": b["load"], "sony_next": r["next"]}, "redirect")[0]


def words(step, b, what, sites, guards):
    x = lambda v: ", ".join("0x%02x" % c for c in v)
    return ("/* Generated by build_hotpixel.py (%s, firmware %s): %s Do not edit. */\n" % (b["model"], b["fw"], what)
            + "/* Words of the coprocessor's program (cpapp-b.bin): %d site(s), %d guard(s). */\n" % (len(sites), len(guards)) + '#define WORDS_DESIGN "%s"\n' % step
            + "struct ram_word { u32 address; u8 stock[4]; u8 changed[4]; };\nstatic const struct ram_word ram_words[] = {\n"
            + "".join("    { %#x, { %s }, { %s } },\n" % (a, x(o), x(n)) for a, o, n in sites)
            + "};\n/* bytes beside the sites that must be as listed before anything is written */\nstruct ram_guard { u32 address; u32 len; u8 bytes[16]; };\nstatic const struct ram_guard ram_guards[] = {\n"
            + "".join("    { %#x, %d, { %s } },\n" % (a, len(v), x(v)) for a, v in guards) + "};\n")


def cut(text, at):
    return [(at + k, bytes(4), text[k:k + 4]) for k in range(0, len(text), 4)]


def build(name, firmware, out):
    b = BODIES[name]
    files = sorted((Path(firmware) / b["build"]).rglob("cpapp-b.bin"))
    need(files, "no cpapp-b.bin in %s" % b["build"])
    d = files[0].read_bytes()
    at = lambda a, n: d[a - BASE:a - BASE + n]
    # Sony's functions are where the table above says, and are the ones this was written for
    copy = [(i.mnemonic, i.op_str) for i in MD.disasm(at(b["copy"], 0x96), b["copy"])]
    need(copy[:4] == [("push", "{r4, r5, r6, r7, lr}"), ("add", "r7, sp, #0xc"), ("push.w", "{r8, sb, fp}"), ("ldr", "r6, [r0, #4]")] and copy[-1] == ("pop", "{r4, r5, r6, r7, pc}")
         and ("movw", "r6, #%#x" % (b["places"] & 0xFFFF)) in copy and ("movt", "r6, #%#x" % (b["places"] >> 16)) in copy, "the copying routine")
    load = [(i.mnemonic, i.op_str) for i in MD.disasm(at(b["load"], 12), b["load"])]
    need(load[:4] == [("push", "{r4, r5, r6, r7, lr}"), ("add", "r7, sp, #0xc"), ("push.w", "{r8, sb, sl, fp}"), ("sub", "sp, #0x2c")], "the calling function")
    need(struct.unpack("<9I", at(b["places"], 36)) == PLACES, "the hardware's table")
    calls = [a for a in range(BASE, BASE + len(d) - 4, 2) if d[a - BASE + 1] & 0xF8 == 0xF0 and at(a, 4) == branch(a, b["copy"], True)]
    need(len(calls) == 1 and b["load"] < calls[0] < b["load"] + 0x240, "the call: %s" % [hex(x) for x in calls])
    call = calls[0]
    steps = []
    # the copying routine and its call
    syms, defs = {"sony_copy": b["copy"]}, [b["form"], "PLACE_TABLE=%#xu" % b["places"], "CACHE=%d" % b["cache"], "DESC=%d" % b["desc"], "FRAME=%#x" % FRAME]
    if "stub" in b:                                     # the call is not at a multiple of 4: the word before it leads to the routine, which makes the call itself
        site, syms["sony_back"] = b["stub"]
        defs.append("STUB")
        need(call % 4 and syms["sony_back"] == call + 4 and [(i.mnemonic, i.op_str) for i in MD.disasm(at(site, call - site), site)]
             == [("ldr", "r2, [r0, #4]"), ("ldr", "r3, [r0, #0xc]"), ("mov", "r0, sl"), ("stm.w", "sp, {r5, r8, sb, fp}")], "the words before the call")
        new = branch(site, b["at"], False)
    else:
        site, new = call, branch(call, b["at"], True)
    need(site % 4 == 0, "the call's word")
    text, sym = link(["hotpixel.S", "hotpixel.c"], defs, b["at"], syms, "entry")
    stores = hold(text, b["at"], {(b["copy"], False), (syms.get("sony_back"), False)}, "hotpixel")
    need(not any(at(b["at"] - 16, 16 + len(text) + 16)), "the free place is not empty")
    steps.append(("ddxcopy_%s_cave_v1" % name, "the copying routine, in a free place.", cut(text, b["at"]), [(b["at"] - 16, bytes(16)), (b["copy"], at(b["copy"], 16)), (b["places"], at(b["places"], 16)), (site - 16, at(site - 16, 16))]))
    steps.append(("ddxcopy_%s_commit_v1" % name, "the word that leads to it.", [(site, at(site, 4), new)], [(site - 16, at(site - 16, 16)), (site + 4, at(site + 4, 16))]))
    red = b.get("redirect")
    if red:
        body = redirect(b)
        hold(body, red["at"], {(red["lookup"], True), (b["load"], True), (red["next"], False)}, "redirect")
        need(not any(at(red["at"] - 16, 16 + len(body) + 16)), "the free place is not empty")
        need(b["at"] + len(text) <= red["at"], "the two routines overlap")
        was = branch(red["call"], b["load"], True) if "OLDER" in red.get("kind", ()) else b"\x2b\x46" + branch(red["call"] + 2, b["load"], True)
        need(at(red["call"], len(was)) == was and red["next"] == red["call"] + len(was), "the call of the redirecting step")
        steps.append(("ddxbase_%s_cave_v1" % name, "Maximapple's routine that asks for the lists of the whole sensor.", cut(body, red["at"]), [(red["at"] - 16, bytes(16)), (red["call"] - 16, at(red["call"] - 16, 16))]))
        steps.append(("ddxbase_%s_commit_v1" % name, "the word that leads to it.", [(red["call"], at(red["call"], 4), branch(red["call"], red["at"], False))],
                      [(red["call"] - 16, at(red["call"] - 16, 16)), (red["call"] + 4, at(red["call"] + 4, 16))]))
    o = Path(out) / name
    o.mkdir(parents=True, exist_ok=True)
    for step, what, sites, guards in steps:
        (o / ("expected_words_%s.h" % step)).write_text(words(step, b, what, sites, guards), encoding="ascii", newline="\n")
    print("%-8s %s: %d bytes at %#x (%s), way in %#x; stores: %s%s" % (name, b["form"], len(text), b["at"], ", ".join("%s %#x" % (k, sym[k]) for k in ("entry", "hotpixel")), site, "; ".join(sorted(set(stores))),
                                                                  "; redirect at %#x, %d bytes" % (red["at"], len(body)) if red else ""))
    return text


def contributed(folder):
    """redirect.S gives the bytes Maximapple sent for three of the bodies (folder: their expected_words_ddxbase_<body>_cave_v1.h, anywhere in it)."""
    for name, b in BODIES.items():
        if b["redirect"].get("theirs"):
            f = sorted(Path(folder).rglob("expected_words_ddxbase_%s_cave_v1.h" % name))
            need(f, "no table of theirs for %s" % name)
            w = re.findall(r"\{ (0x[0-9a-f]+), \{ [^}]* \}, \{ ([^}]*) \} \},", f[0].read_text(encoding="utf-8").split("ram_guards")[0])
            theirs, ours = b"".join(bytes(int(x, 16) for x in n.split(",")) for _, n in w), redirect(b)
            need(int(w[0][0], 16) == b["redirect"]["at"] and theirs == ours, "%s: redirect.S does not give the contributed bytes" % name)
            print("%-8s redirect.S gives the %d contributed bytes" % (name, len(theirs)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("body", nargs="*", help=" ".join(BODIES))
    ap.add_argument("--firmware", required=True)
    ap.add_argument("--out", default=str(HERE / "tab"))
    ap.add_argument("--contributed", help="a folder with Maximapple's own tables, to hold redirect.S against")
    a = ap.parse_args()
    try:
        if a.contributed:
            contributed(a.contributed)
        for n in a.body or BODIES:
            build(n, a.firmware, a.out)
    except Bad as ex:
        sys.exit("REFUSED: %s" % ex)
