# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
"""Builds the shutter angle for one camera: shutter.S at the places in places.toml, as the inputs of the feature's recipe.

    python -B build_shutter.py MODEL/FIRMWARE --firmware DIR [--out inputs.json]
    python -B build_shutter.py MODEL/FIRMWARE --contributed

The first form checks every place against the camera's own file, assembles and links the routine, reads every instruction of it back and holds it to what
the routine may do, and writes the card's records: guards, the routine, and last the words of Sony's that lead to it. The second one builds the routine as it was
contributed and compares it with the length and the SHA-256 in places.toml; it needs no firmware.

A setting's place says nothing about what it holds: the contributed form read frame rates from the places of other settings, and an emulation that puts the
values where the routine looks for them cannot notice. So the settings, the numbers of their values and the functions that change them are held to Sony's own
names, which the program has tables of (settings(), by the Open Gate menu's steps.py and its body files).

Nor does a function that changes the right setting have to be one that is used: on five cameras one for the movie's frame rate is left over that nothing calls,
and the menu has another. So every place must lie in a function the program can get to, and every function by which a person can change one of these
settings must be hooked: found from the settings, whatever places.toml says (Calls, ways()). The calls that ask for one speed, and not for steps, are found in the
program too (one_speed()).

DIR is the folder with the body's extracted update. Needs zig (the ziglang package), capstone and pyelftools.
"""
import argparse
import array
import bisect
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

import capstone
from elftools.elf.elffile import ELFFile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
OPEN_GATE = REPO / "catalogue" / "features" / "open-gate-menu" / "src"
PAGE = 4096
MD = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_LITTLE_ENDIAN)
STATE_BYTES = 0x20
ABS64, RELATIVE = 257, 1027                                                 # the two kinds of entry the relocation table may hold where the routine goes
TABLES = 19 * 4 + 9 * 2 + 16 + 7 + 3 + 19 * 12                              # angles, movie_rates, sq_rates, dci_sq_rates, padding, angle_texts
TABLES_A6700 = 19 * 4 + 7 * 2 + 16 + 2 + 19 * 12                            # no dci_sq_rates, and two rates less
STEP = "stp x29, x30, [sp, #-0x%x]!"

# (entry in shutter.S, the place of the instruction that leads to it now, that instruction); hooks() has the ways to another frame rate as well
HOOKS = [
    ("hook_step", "sony_step", STEP % 0x70),
    ("hook_key", "call_key", "bl sony_key"),
    ("hook_text", "sony_text", "ldrb w0, [x19, #F_BETWEEN]"),
    ("hook_view", "sony_view", "ldrb w0, [x20, #V_BETWEEN]"),
    ("hook_live1", "sony_live1", "ldrb w0, [x29, #L_BETWEEN]"),
    ("hook_live2", "sony_live2", "ldrb w0, [x29, #L_BETWEEN]"),
    ("hook_live3", "sony_live3", "ldrb w0, [x29, #L_BETWEEN]"),
    ("hook_update", "sony_update", "ldrb w0, [x19, #U_LAYER]"),
    ("hook_layer", "call_layer1", "bl sony_widget_mode"),
    ("hook_layer", "call_layer2", "bl sony_widget_mode"),
    ("hook_belt", "sony_belt", "ldr w4, [x3]"),
]
# Sony's code around the places: (place, bytes from it, the instruction there). A name stands for its address, a number's name for the number.
AROUND = [
    ("sony_back_menu", -4, "bl sony_step"), ("sony_back_remote1", -4, "bl sony_step"),
    ("sony_back_remote1", -0x14, "bl sony_control_lock"), ("sony_back_remote1", -0x1c, "bl sony_control_unlock"),
    ("sony_text", -4, "bl sony_clear_parts"),
    ("sony_view_go_on", 0, "movk w0, #TEXT_UPPER, lsl #16"),
    ("sony_live1_go_on", 0, "movk w0, #TEXT_UPPER, lsl #16"), ("sony_live2_go_on", 0, "movk w0, #TEXT_UPPER, lsl #16"),
    ("sony_live3_go_on", 0, "movk w0, #TEXT_UPPER, lsl #16"),
    ("sony_update", 4, "cbnz w0, sony_update_end"), ("sony_update_draw", -4, "cbnz w0, sony_update_end"),
    ("sony_belt", 4, "cbz w4, sony_belt_end"),
    ("sony_key", 0, STEP % 0x60), ("sony_is_sq", 0, "cmp w0, #0x1d"),
]
# and where the A6700's older program differs from the others'
AROUND_USUAL = [
    ("sony_back_remote2", -4, "bl sony_step"), ("sony_speed_list", 0, STEP % 0x60),
    ("sony_belt_end", 0, "ldp x19, x20, [sp, #0x10]"), ("sony_belt_end", 12, "ret "),
]
AROUND_A6700 = [("sony_speed_list", 0, STEP % 0x50), ("sony_belt_end", 0, "ret ")]
# functions that must be called from the named function (between it and its ret)
CALLS = {"sony_key": ["sony_lock", "sony_unlock"]}
CLOCK = b"_ZN2ux4core8msec_nowEv"
# Sony's names: the settings the routine reads (sony_file_format_2 is the second word of the File Format, and the shutter has no name but a number, NOTIFY)
SETTINGS = {
    "sony_exposure_mode": "exposure_mode", "sony_flexible_shutter": "setting_shutter_speed_a_m_switching", "sony_variable_shutter": "setting_high_res_ss",
    "sony_run_mode": "system_mode", "sony_file_format": "setting_file_format", "sony_step_size": "setting_exposure_step",
    "sony_speed_limit": "set_bulb_enable_state", "sony_sq_rate": "setting_sq_frame_rate",
    "sony_movie_rates": "setting_movie_rec_frame_rate_xavc_hs_8k", "sony_sq_rec_rates": "setting_sq_rec_frame_rate_xavc_hs_8k",
}
# the numbers of shutter.S that are the same on all cameras but the A6700, which has its own in places.toml
USUAL = {"SECOND_WORD": 8, "FORMAT_ROW": 0x28, "DCI_SQ_RATE": 0x30, "KEY_NONE": 0x20000001, "TEXT_ONE_PART": 0x0200a0c2, "TEXT_BELT": 0x0200a0b3,
         "VIEW_KIND": 0x208}
DCI_RATE = "setting_sq_frame_rate_xavc_s_i_dci_4k"
ROWS = ("xavc_hs_8k", "xavc_hs_4k", "xavc_s_4k", "xavc_s_hd", "xavc_s_i_4k", "xavc_s_i_hd", "xavc_s_i_dci_4k")       # the File Formats in the order of their rates
# the numbers the routine compares values with, each by the end of Sony's name for the value; a word stands for one of `numbers`
VALUES = {
    "exposure_mode": {"MOVIE_S": "_MOVIE_S", "MOVIE_M": "_MOVIE_M", "SQ_S": "_SQ_S", "SQ_M": "_SQ_M", "MOVIE_FLEXIBLE": "_MOVIE_FLEXIBLE_EXPOSURE_MODE",
                      "SQ_FLEXIBLE": "_SQ_FLEXIBLE_EXPOSURE_MODE"},
    "setting_shutter_speed_a_m_switching": {1: "_MANUAL"}, "setting_high_res_ss": {0: "_ON"}, "system_mode": {3: "_REC_MOVIE"},
    "setting_file_format": {5: "_XAVC_HS_8K", 6: "_XAVC_HS_4K", 7: "_XAVC_S_4K", 8: "_XAVC_S_HD", 9: "_XAVC_SI_4K", 10: "_XAVC_SI_HD",
                            "DCI_FORMAT": "_XAVC_SI_DCI_4K", "OWN_FORMAT": "_INVALID"},
}
MOVIE = {"60P": 5994, "50P": 5000, "30P": 2997, "25P": 2500, "24P": 2398, "24_00P": 2400, "120P": 11988, "100P": 10000}      # what the names stand for, x 100
# what the frame rate comes from, by the names places.toml has for the ways to change it: the settings
RATES = {"movie_rate": ["setting_movie_rec_frame_rate_" + f for f in ROWS], "format": ["setting_file_format"], "sq_rate": ["setting_sq_frame_rate"],
         "dci_sq_rate": [DCI_RATE], "rec_rate": ["setting_sq_rec_frame_rate_" + f for f in ROWS]}

# what the routine may do: every instruction that writes memory other than the stack, by routine
STORES = {
    "fn_state": ["str w2, [x0]", "str wzr, [x0, #4]", "str w1, [x0, #8]", "str wzr, [x0, #0xc]", "stp xzr, xzr, [x0, #0x10]"],
    "fn_pick": ["str w0, [x19, #0xc]", "str w20, [x19, #0x10]", "str w21, [x19, #8]", "str xzr, [x19, #0x18]", "str x9, [x19, #0x18]",
                "str w0, [x19, #0x14]", "str wzr, [x19, #0xc]"],
    "hook_step": ["str w2, [x0, #8]"],
    "hook_key": ["str w1, [x0, #4]", "str w1, [x20]"],
    "hook_text": ["strb wzr, [x19, #F_MARK]", "strb wzr, [x19, #F_LAYER]", "strb w0, [x19, #F_MARK]"],
    "hook_view": ["str w1, [x19, #0x4c]", "str w1, [x19, #0x20]"],
    "hook_belt": ["str w2, [x19, #0x30]"],
}
KINDS = {"adr", "adrp", "add", "sub", "neg", "mov", "movk", "cmp", "tst", "eor", "mul", "umull", "udiv", "lsr", "lsl", "csel", "cset", "ldr", "ldrh", "ldrb", "ldp",
         "str", "strb", "stp", "b", "bl", "cbz", "cbnz", "ret", "b.eq", "b.ne", "b.ls", "b.hi", "b.hs", "b.lo", "b.lt", "b.ge"}
INNER = ["fn_state", "fn_by_hand", "fn_rate", "fn_value", "fn_pick", "step_as_sony", "hook_step", "pick_again", "hook_key", "hook_text", "hook_view", "hook_live1",
         "hook_live2", "hook_live3", "hook_update", "hook_layer", "hook_belt", "fn_angle_holds", "fn_on_its_way", "fn_tell", "fn_now"]
# where a branch out of the routine may go besides Sony's functions: a hooked place + 4, and the joins
AGAIN = ["sony_step", "sony_text", "sony_view", "sony_live1", "sony_live2", "sony_live3", "sony_belt"]
GO_ON = ["sony_text_end", "sony_view_go_on", "sony_live1_go_on", "sony_live2_go_on", "sony_live3_go_on", "sony_update_draw", "sony_update_end", "sony_belt_end",
         "sony_key", "sony_widget_mode"]


class Bad(Exception):
    pass


def need(ok, msg):
    if not ok:
        raise Bad(msg)


def places(body):
    p = tomllib.loads((HERE / "places.toml").read_text(encoding="utf-8")).get(body)
    need(p, "no places for %s; there are: %s" % (body, ", ".join(tomllib.loads((HERE / "places.toml").read_text(encoding="utf-8")))))
    p["numbers"] = n = {**USUAL, **p["numbers"]}
    p["old"] = old = "A6700" in n           # no XAVC S-I DCI 4K: no row of rates for it, no second S&Q rate, and the rate S&Q clips are recorded at does not matter
    p["rows"], p["tables"] = ROWS[:-1] if old else ROWS, TABLES_A6700 if old else TABLES
    p["rates"] = {what: [x for x in RATES[what] if not x.endswith("_dci_4k")] for what in ("movie_rate", "format", "sq_rate")} if old else RATES
    p["settings"] = {n: x for n, x in SETTINGS.items() if not (old and n == "sony_sq_rec_rates")}
    p["back"] = [x for x in ("sony_back_menu", "sony_back_remote1", "sony_back_remote2") if x in p["joins"]]
    at = {n: v[0] for n, v in p["getters"].items()}
    at.update(p["functions"])
    at.update(p["joins"])
    at["sony_update"] = at["sony_update_draw"] - 8
    need(list(p["ways"]) == list(p["rates"]) and all(p["ways"].values()), "a way for each of %s" % ", ".join(p["rates"]))
    every = [a for v in p["ways"].values() for a in v]
    at.update({"sony_way%d" % n: a for n, a in enumerate(every, 1)})
    p["numbers"]["WAYS"] = len(every)
    p["at"] = at
    return p


def hooks(p):
    """HOOKS, and the ways to another frame rate, which are not as many on every camera."""
    return HOOKS + [("hook_way%d" % n, "sony_way%d" % n, STEP % 0x60) for n in range(1, p["numbers"]["WAYS"] + 1)]


class App:
    """The camera application's file, by address."""

    def __init__(self, folder):
        found = sorted(Path(folder).glob("**/lib/appFw.so"))
        need(len(found) == 1, "%s: %d files lib/appFw.so" % (folder, len(found)))
        self.path = found[0]
        self.data = self.path.read_bytes()
        with self.path.open("rb") as f:
            e = ELFFile(f)
            need(e["e_machine"] == "EM_AARCH64" and e.elfclass == 64 and e.little_endian, "not an AArch64 file")
            self.load = [(s["p_vaddr"], s["p_offset"], s["p_filesz"], s["p_memsz"], s["p_flags"]) for s in e.iter_segments() if s["p_type"] == "PT_LOAD"]
            dyn = {t.entry.d_tag: t.entry.d_val for t in next(s for s in e.iter_segments() if s["p_type"] == "PT_DYNAMIC").iter_tags()}
        self.rela = (dyn["DT_RELA"], dyn["DT_RELA"] + dyn["DT_RELASZ"])
        self.jmprel = (dyn["DT_JMPREL"], dyn["DT_JMPREL"] + dyn["DT_PLTRELSZ"])
        self.symtab, self.strtab = dyn["DT_SYMTAB"], dyn["DT_STRTAB"]

    def read(self, a, n):
        for va, off, fs, _, _ in self.load:
            if va <= a and a + n <= va + fs:
                return self.data[off + a - va:off + a - va + n]
        raise Bad("%#x is not in the file" % a)

    def ins(self, a):
        i = next(MD.disasm(self.read(a, 4), a), None)
        need(i, "no instruction at %#x" % a)
        return "%s %s" % (i.mnemonic, i.op_str)

    def called(self, a):
        """The functions called between a and the first ret after it, one after the other."""
        out = []
        for i in MD.disasm(self.read(a, 4096), a):
            if i.mnemonic == "bl":
                out.append(int(i.op_str[1:], 16))
            if i.mnemonic == "ret":
                break
        return out

    def whole(self, a):
        """The functions called, and the numbers put into a register, from a on to the next function: its first instruction makes a frame."""
        out, numbers = [], set()
        for i in MD.disasm(self.read(a + 4, 0x4000), a + 4):
            if re.fullmatch(r"stp x29, x30, \[sp, #-0x[0-9a-f]+\]!", "%s %s" % (i.mnemonic, i.op_str)):
                return out, numbers
            if i.mnemonic == "bl":
                out.append(int(i.op_str[1:], 16))
            m = re.fullmatch(r"w\d+, #(0x[0-9a-f]+|\d+)", i.op_str) if i.mnemonic == "mov" else None
            if m:
                numbers.add(int(m[1], 0))
        raise Bad("%#x has no end" % a)

    def leaf(self, a):
        """What a small function gives back that only puts an address together."""
        r = {}
        for i in MD.disasm(self.read(a, 40), a):
            o = i.op_str.replace(" ", "").split(",")
            num = lambda k: int(o[k][1:], 16) << (int(o[k + 1][4:]) if len(o) > k + 1 else 0)
            if i.mnemonic in ("adrp", "mov") and o[1][0] == "#":
                r[o[0]] = num(1)
            elif i.mnemonic == "movk":
                r[o[0]] |= num(1)
            elif i.mnemonic == "add":
                r[o[0]] = r[o[1]] + (r[o[2]] if o[2][0] == "x" else num(2))
            elif i.mnemonic == "ret":
                return r.get("x0")
            else:
                break
        raise Bad("%#x does more than give a place" % a)

    def small(self, a):
        """{place: function} for the row of such small functions a is in."""
        out = {}
        for start, step in ((a, 20), (a - 20, -20)):
            while True:
                try:
                    out[self.leaf(start)] = start
                except (Bad, KeyError, IndexError, ValueError):
                    break
                start += step
        return out

    def import_name(self, a):
        """The name of the library function whose entry in the procedure table is at a."""
        i = [x for x in MD.disasm(self.read(a, 16), a)]
        need(len(i) == 4 and i[0].mnemonic == "adrp" and i[0].op_str.startswith("x16, #") and i[3].op_str == "x17", "%#x is no entry for a library function" % a)
        got = int(i[0].op_str.split("#")[1], 16) + int(re.search(r"\[x16, #(0x[0-9a-f]+)\]", i[1].op_str).group(1), 16)
        for r in range(self.jmprel[0], self.jmprel[1], 24):
            off, info, _ = struct.unpack("<QQq", self.read(r, 24))
            if off == got:
                s = self.strtab + struct.unpack("<I", self.read(self.symtab + 24 * (info >> 32), 4))[0]
                return self.read(s, 200).split(b"\0")[0]
        raise Bad("%#x: no such entry" % a)


def jump(w):
    """How many instructions on a conditional jump leads; 0 for any other instruction."""
    if w & 0xff000010 == 0x54000000 or w & 0x7e000000 == 0x34000000:        # b.cond; cbz, cbnz
        return (w >> 5 & 0x7ffff ^ 0x40000) - 0x40000
    return (w >> 5 & 0x3fff ^ 0x2000) - 0x2000 if w & 0x7e000000 == 0x36000000 else 0                                       # tbz, tbnz


class Calls:
    """Who can get to a function: the calls and jumps in the program's code, and the pointers in its data, which the loader fills in."""

    def __init__(self, app):
        self.app, (self.base, off, size, _, _) = app, app.load[0]
        self.words = words = array.array("I", app.data[off:off + (size & -4)])
        jumps = [(k + ((w & 0x3ffffff ^ 0x2000000) - 0x2000000), k) for k, w in enumerate(words) if w & 0x7c000000 == 0x14000000]
        self.jumps = array.array("Q", sorted(to << 32 | k for to, k in jumps if to >= 0))               # where to, from where
        self.held = {}
        for lo, hi in (app.rela, app.jmprel):
            for at, info, to in struct.iter_unpack("<QQq", app.read(lo, hi - lo)):
                if info == RELATIVE and self.base <= to < self.base + size:
                    self.held.setdefault(to, []).append(at)
        self.entries = {to for to, k in jumps if words[k] >> 31 and 0 <= to < len(words)} | {(a - self.base) // 4 for a in self.held}      # called, or pointed to
        frames = [k for k, w in enumerate(words) if w & 0xffc07fff == 0xa9807bfd]                       # stp x29, x30, [sp, #-...]!, behind a sub sp, sp, #...
        self.begins = array.array("I", sorted(self.entries | {k - 1 if words[k - 1] & 0xff0003ff == 0xd10003ff else k for k in frames}))

    def function(self, a):
        """The function a is in. Some look at something first and make their frame only then: such a frame is where a jump from the code before it leads."""
        n, words = bisect.bisect_right(self.begins, (a - self.base) // 4) - 1, self.words
        while n and self.begins[n] not in self.entries:
            here, last = self.begins[n], words[self.begins[n] - 1]
            ends = last & 0x7c000000 == 0x14000000 or last & 0xff000000 in (0xd6000000, 0xd5000000, 0xd4000000, 0)         # b, bl; br, ret; nop; brk
            if ends and here not in (k + jump(words[k]) for k in range(self.begins[n - 1], here)):
                break
            n -= 1
        return self.base + 4 * self.begins[n]

    def callers(self, f):
        """The functions that call f or jump to it."""
        first, out = (f - self.base) // 4 << 32, set()
        for x in self.jumps[bisect.bisect_left(self.jumps, first):bisect.bisect_left(self.jumps, first + (1 << 32))]:
            out.add(self.function(self.base + 4 * (x & 0xffffffff)))
        return out

    def made(self, f):
        """Is there code that puts f's address together: adrp, and add within eight instructions?"""
        for k, w in enumerate(self.words):
            if w & 0x9f000000 == 0x90000000:
                page = ((w >> 5 & 0x7ffff) << 2 | w >> 29 & 3) ^ 0x100000
                if (self.base + 4 * k & -PAGE) + (page - 0x100000) * PAGE == f & -PAGE:
                    if any(x & 0xffc003e0 == 0x91000000 | (w & 31) << 5 and x >> 10 & 0xfff == f & 0xfff for x in self.words[k + 1:k + 9]):
                        return True
        return False

    def reached(self, f, levels=8):
        """Can the program get to f: from a pointer, by up to so many calls?"""
        todo, seen = {f}, set()
        for _ in range(levels):
            if any(g in self.held for g in todo):
                return True
            seen |= todo
            todo = {c for g in todo for c in self.callers(g)} - seen
        return any(self.made(g) for g in seen)


def spell(text, p):
    """An instruction from the tables above, with names turned into numbers, as the disassembler writes it."""
    numbers = dict(p["numbers"], TEXT_UPPER=p["numbers"]["TEXT_ONE_PART"] >> 16)
    for n, v in sorted(numbers.items(), key=lambda x: -len(x[0])):
        text = text.replace("#" + n, "#%#x" % v if v > 9 else "#%d" % v)
    return re.sub(r"\bsony_\w+", lambda m: "#%#x" % p["at"][m.group(0)], text)


def calls_of(app, p):
    """The three calls that are changed to calls of ours: found by what they call, between places that are named."""
    at = p["at"]
    key = [a for a in p["calls"]["call_key"]]
    layer = [a for a in p["calls"]["call_layer"]]
    need(len(key) == 1 and len(layer) == 2, "one call for the key, two for the layer")
    return {"call_key": key[0], "call_layer1": layer[0], "call_layer2": layer[1], **{n: at[n] for n in at}}


def settings(body, folder):
    """Sony's names of the settings, their values and places in this camera's file: the Open Gate menu's reader of them, with its body file."""
    for d in (REPO / "catalogue" / "tools", REPO / "loader" / "tools", OPEN_GATE):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import ogmenu
    b = ogmenu.load_body(OPEN_GATE / "bodies" / (body.replace("/", "-") + ".toml"))
    return ogmenu.sony(b, ogmenu.Files(b, folder))


def by_name(app, p, st):
    """The settings, their values and the functions that change them are the ones the routine takes them for."""
    at, numbers, place = p["at"], p["numbers"], {n: v[1] for n, v in p["getters"].items()}
    kept, second = lambda name: st.place(st.number(name)), numbers["SECOND_WORD"]
    need(set(place) == set(p["settings"]) | {"sony_file_format_2", "sony_shutter"}, "a setting without a name")
    for n, name in p["settings"].items():
        need(place[n] == st.word(name), "%s: %#x is not the place of %s, %#x" % (n, place[n], name, st.word(name)))
    need(place["sony_file_format_2"] == kept("setting_file_format") == place["sony_file_format"] + second, "the File Format's second word")
    need(place["sony_shutter"] == st.place(numbers["NOTIFY"]), "the shutter is not setting %#x" % numbers["NOTIFY"])
    for n in ("sony_movie_rates", "sony_sq_rec_rates")[:1 if p["old"] else 2]:
        first = SETTINGS[n][:-len(ROWS[0])]
        for k, f in enumerate(p["rows"]):
            need(st.word(first + f) == place[n] + numbers["FORMAT_ROW"] * k == kept(first + f) - second, "%s%s is not in row %d" % (first, f, k))
            for v, name in st.values(first + f).items():                    # the same numbers in every row; a row may lack some
                need((name.split("FRAME_RATE_")[1] == "INVALID") == (v == numbers["RATE_OWN"]) and name.endswith("_24_00P") == (v == numbers.get("RATE_2400")),
                     "%s%s: %d is %s" % (first, f, v, name))
    need(kept("setting_sq_frame_rate") == place["sony_sq_rate"] + second, "the S&Q rate's second word")
    dci = {x for x in st.prm if re.fullmatch(r"setting_(movie_rec|sq|sq_rec)_frame_rate_\w*dci_4k", x)}
    need(dci == (set() if p["old"] else {DCI_RATE, *(RATES[x][-1] for x in ("movie_rate", "rec_rate"))}), "the frame rates of DCI 4K: %s" % sorted(dci))
    if dci:
        need(st.word(DCI_RATE) == place["sony_sq_rate"] + numbers["DCI_SQ_RATE"] == kept(DCI_RATE) - second, "the second S&Q rate")
    for name, values in VALUES.items():
        for v, end in values.items():
            if v != "DCI_FORMAT" or dci:
                need(st.value(name, end) == numbers.get(v, v), "%s: %s is %d" % (name, end, st.value(name, end)))


def ways(app, p, st, calls):
    """Every function by which a person can change what the frame rate comes from is in places.toml, and no other.

    Sony's functions for a change all have one form: the lock, one inner function that does the work, the lock given back. The inner function, or one it calls,
    writes the setting: many look at it, but this one names its number and no other's here. (The movie's also names the recording rate of S&Q in DCI 4K, which
    it changes with its own.) What is not hooked: whatever writes settings without a person choosing them one by one, as recalled settings do."""
    at, kept = p["at"], lambda name: st.place(st.number(name))

    def is_way(f):
        c = app.called(f)
        return app.ins(f) == STEP % 0x60 and len(c) == 8 and (c[1], c[7]) == (at["sony_lock"], at["sony_unlock"])
    small = {}
    for n in {"sony_file_format", "sony_movie_rates", "sony_sq_rate", "sony_sq_rec_rates"} & set(p["getters"]):
        small.update(app.small(p["getters"][n][0]))
    every, found, writers = {st.number(x) for names in p["rates"].values() for x in names}, {}, {}
    for what, names in p["rates"].items():
        mine, places = {st.number(x) for x in names}, {w for x in names for w in (st.word(x), kept(x))}
        also = {st.number(RATES["rec_rate"][-1])} if what == "movie_rate" and not p["old"] else set()
        found[what], writers[what] = set(), []
        for f in calls.callers(small[st.word(names[0])]) & calls.callers(small[kept(names[0])]):
            try:
                inner, named = app.whole(f)
            except Bad:                                                     # far longer than any that writes a setting
                continue
            if not (places <= {st.gives(g) for g in inner} and mine <= named & every <= mine | also):
                continue
            todo, seen = {f}, set()
            for _ in range(4):
                up = set()
                for g in todo - seen:
                    if g != f and is_way(g):
                        found[what].add(g)
                        writers[what].append(f)
                    else:
                        up |= calls.callers(g)
                seen |= todo
                todo = up
    here = {a for v in p["ways"].values() for a in v}
    can = {f for v in found.values() for f in v if calls.reached(f)}
    need(here == can, "ways to another frame rate: not hooked %s, never called %s" % (sorted(map(hex, can - here)), sorted(map(hex, here - can))))
    # Sony's menu: a table entry with the setting's number, the number of the event that a change is logged as, and the function for it
    for what, names in p["rates"].items():
        need(set(p["ways"][what]) <= found[what], "%s: %s" % (what, sorted(map(hex, p["ways"][what]))))
        for name in names:
            leads = set()
            for f in can:
                event = next(int(i.op_str[5:], 0) for i in MD.disasm(app.read(f, 256), f) if i.mnemonic == "mov" and i.op_str.startswith("w0, #"))
                for t in (t for g in calls.callers(f) for t in calls.held.get(g, ())):
                    if struct.unpack("<IQ", app.read(t - 36, 12)) == (st.number(name), event):
                        leads.add(f)
            need(leads == {p["ways"][what][0]}, "the menu's function for %s: %s" % (name, sorted(map(hex, leads))))
    # Sony's own function for the S&Q rate writes the value and then says "this setting has changed": that is sony_notify, and not the one after it, which sends
    # the setting to the other processors. It calls itself for a setting that goes along with this one. The writer calls it by way of a small function that
    # ends in a jump to it, on the A6700 directly
    inner = app.whole(writers["sq_rate"][0])[0]
    told = [f for f in inner if f == at["sony_notify"] or "b #%#x" % at["sony_notify"] in [app.ins(f + 4 * k) for k in range(12)]]
    need(len(told) == 1 and at["sony_notify"] in app.whole(at["sony_notify"])[0], "sony_notify is not what Sony calls for a changed setting")


def one_speed(app, p, calls):
    """The places in "back" are the calls of Sony's step function that ask for one speed, all of them and no other. The rest ask for steps, as the wheel does.

    The number of steps is what the menu's list gave back, or the function works it out from the camera's list of speeds, for a phone or a computer."""
    at, works_out, todo, found = p["at"], set(), {p["at"]["sony_speed_list"]}, set()
    while todo:
        works_out |= todo
        todo = {g for f in todo for g in calls.callers(f)} - works_out
    first = (at["sony_step"] - calls.base) // 4
    places = [x & 0xffffffff for x in calls.jumps if x >> 32 == first]
    need(at["sony_step"] not in calls.held and all(calls.words[k] >> 31 for k in places), "somebody gets to sony_step without a plain call")
    for a in (calls.base + 4 * k for k in places):
        before = [app.ins(a - 4 * k) for k in range(1, 10)]
        n = next(k for k, i in enumerate(before) if re.match(r"\w+ w1, ", i))
        if calls.function(a) in works_out or before[n] == "mov w1, w0" and before[n + 1].startswith("bl "):
            found.add(a + 4)
    here = {at[n] for n in p["back"]}
    need(found == here and len(found) < len(places),
         "calls that ask for one speed: missing %s, not one of them %s" % (sorted(map(hex, found - here)), sorted(map(hex, here - found))))


def rates(p, text, sym, st):
    """The routine's tables of frame rates hold what Sony's names of the numbers say."""
    base, own = p["room"][0], p["numbers"]["RATE_OWN"]
    table = lambda name, form: struct.unpack_from(form, text, sym[name] - base)
    movie, seen = table("movie_rates", "<7H" if p["old"] else "<9H"), set()
    for f in p["rows"]:
        for v, name in st.values("setting_movie_rec_frame_rate_" + f).items():
            seen.add(v)
            need(v == own or movie[v] == MOVIE[name.split("FRAME_RATE_")[1]], "movie rate %d is %s" % (v, name))
    need(seen == set(range(8 if p["old"] else 9)), "the movie's rates")
    for setting, name, n in (("setting_sq_frame_rate", "sq_rates", 16), (DCI_RATE, "dci_sq_rates", 7))[:1 if p["old"] else 2]:
        have = {v: re.search(r"_(\d+)FPS$|_INVALID$", x)[1] for v, x in st.values(setting).items()}
        need(have == dict(enumerate([str(x) for x in table(name, "<%dB" % n)] + [None])), "%s: %s" % (setting, have))


def loaded(app, a, reg):
    """The number that the code before a puts into a register."""
    high = 0
    for b in range(a - 4, a - 0x1000, -4):
        m = re.fullmatch(r"mov(k?) %s, #(0x[0-9a-f]+|\d+)(, lsl #16)?" % reg, app.ins(b))
        if m and not m[1]:
            return high | int(m[2], 0)
        high = int(m[2], 0) << 16 if m else high
    raise Bad("%#x: nothing is put into %s" % (a, reg))


def by_code(app, p, where):
    """Numbers that an emulation takes from places.toml, as the routine does, so that it would not notice a wrong one: here they come from Sony's code."""
    n, at = p["numbers"], p["at"]
    key = re.fullmatch(r"cmp (w\d+), w0", app.ins(where["call_key"] + 8))          # after the key's call: is there still a function to run?
    need(key and loaded(app, where["call_key"], key[1]) == n["KEY_NONE"], "the number for no function")
    # the constructor of the shutter's view stands before its drawing function: it says what the view shows, and where its text widget is
    draws = next(a for a in range(at["sony_view"], 0, -4) if app.ins(a).startswith("stp x29, x30, [sp, #-"))
    five = next((a for a in range(draws, draws - 0x100, -4) if app.ins(a) == "mov w0, #5"), None)
    view = re.fullmatch(r"str w0, \[(x\d+), #%#x\]" % n["VIEW_KIND"], app.ins(five + 8)) if five else None
    need(view, "where a view says what it shows")
    begins = next(a for a in range(five, 0, -4) if app.ins(a).startswith("stp x29, x30, [sp, #-"))
    need(any(re.fullmatch(r"add x\d+, (x0|%s), #%#x" % (view[1], n["U_WIDGET"]), app.ins(a)) for a in range(begins, five, 4)), "the view's text widget")


def check(app, p):
    at, (lo, hi) = p["at"], p["room"]
    va, _, fs, _, flags = app.load[0]
    need(flags & 5 == 5 and va <= lo < hi <= va + fs, "the room is not in the segment the program runs from")
    need(app.rela[0] <= lo and hi <= app.rela[1], "the room is not inside the relocation table")
    for r in range(app.rela[0] + (lo - app.rela[0]) // 24 * 24, hi, 24):
        need(struct.unpack("<Q", app.read(r + 8, 8))[0] & 0xffffffff in (ABS64, RELATIVE), "an entry of another kind at %#x" % r)
    va, _, fs, ms, flags = app.load[-1]
    end = va + ms
    need(flags & 2 and ms > fs and end <= p["state"] and p["state"] % 8 == 0 and p["state"] + STATE_BYTES <= (end + PAGE - 1) & -PAGE,
         "the state is not in the zero rest of the last page")
    for n, (a, to) in p["getters"].items():
        need(app.leaf(a) == to, "%s gives %#x" % (n, app.leaf(a)))
        need(app.load[-1][0] + app.load[-1][2] <= to < end, "%s: not in the program's own data" % n)
    need(app.import_name(at["sony_msec_now"]) == CLOCK, "sony_msec_now is another function")
    where = calls_of(app, p)
    for _, place, was in hooks(p):
        need(app.ins(where[place]) == spell(was, p), "%s at %#x: %s" % (place, where[place], app.ins(where[place])))
    for place, d, was in AROUND + (AROUND_A6700 if p["old"] else AROUND_USUAL):
        need(app.ins(at[place] + d) == spell(was, p), "%s %+d: %s" % (place, d, app.ins(at[place] + d)))
    for n, inner in CALLS.items():
        need({at[x] for x in inner} <= set(app.called(at[n])), "%s does not call %s" % (n, " and ".join(inner)))
    by_code(app, p, where)
    return where


def zig():
    return [os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang"]


def link(p, contributed=False):
    """The routine at its place: (bytes, {name: address})."""
    c = p["contributed"] if contributed else {}
    state, magic = (c or p)["state"], (c or p)["magic"]
    flags = ["-DMAGIC=%#x" % magic] + ["-D%s=%d" % x for x in p["numbers"].items()]
    flags += (["-DAS_CONTRIBUTED"] if contributed else []) + (["-DSTATE_AT_PAGE"] if state % PAGE == 0 else [])
    names = "".join("%s = %#x;\n" % x for x in dict(p["at"], **c.get("places", {}), our_state=state).items())
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "link.ld").write_text(names + "SECTIONS { . = %#x; .text : { *(.text) } /DISCARD/ : { *(.comment) *(.note*) *(.ARM*) *(.eh_frame*) } }\nENTRY(_start)\n"
                                    % p["room"][0], encoding="ascii")
        for cmd in (["cc", "-target", "aarch64-linux-gnu"] + flags + ["-c", str(HERE / "shutter.S"), "-o", str(td / "s.o")],
                    ["ld.lld", "-m", "aarch64linux", "-static", "-T", str(td / "link.ld"), str(td / "s.o"), "-o", str(td / "s.elf")]):
            r = subprocess.run(zig() + cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            need(r.returncode == 0, "zig %s:\n%s" % (cmd[0], r.stderr[-3000:]))
        with open(td / "s.elf", "rb") as f:
            e = ELFFile(f)
            s = e.get_section_by_name(".text")
            need(s["sh_addr"] == p["room"][0], "the routine is not at its place")
            text = s.data()
            sym = {x.name: x["st_value"] for x in e.get_section_by_name(".symtab").iter_symbols() if x.name}
    need(sym["end"] - sym["_start"] == len(text) and len(text) % 4 == 0, "the routine's length")
    need(len(text) <= p["room"][1] - p["room"][0], "the routine needs %d bytes" % len(text))
    return text, sym


def hold(p, text, sym):
    """Every instruction does only what the routine is for."""
    at, base = p["at"], p["room"][0]
    every = ["sony_way%d" % n for n in range(1, p["numbers"]["WAYS"] + 1)]
    first = {sym[n]: n for n in INNER + [n.replace("sony_way", "way") + "_as_sony" for n in every] + [n.replace("sony", "hook") for n in every]}
    need(sorted(first)[0] == base + p["tables"], "the tables' length")
    outside = {at[n] + 4: n for n in AGAIN + every}
    outside.update({at[n]: n for n in GO_ON})
    functions = {v[0] for v in p["getters"].values()} | set(p["functions"].values())
    stores = {}
    name, code = None, list(MD.disasm(text[p["tables"]:], base + p["tables"]))
    need(len(code) * 4 == len(text) - p["tables"], "a word that is no instruction")
    for i in code:
        name = first.get(i.address, name)
        t = "%s %s" % (i.mnemonic, i.op_str)
        need(i.mnemonic in KINDS, "%s: %s is not allowed" % (name, t))
        need(not re.search(r"\b[wx]18\b", t), "%s: %s uses the platform's register" % (name, t))
        if i.mnemonic[0] == "b" or i.mnemonic in ("cbz", "cbnz"):
            to = int(i.op_str.split("#")[-1], 16)
            if i.mnemonic == "bl":
                need(to in first or to in functions, "%s: calls %#x" % (name, to))
            elif not base <= to < base + len(text):
                need(i.mnemonic == "b" and to in outside, "%s: goes to %#x" % (name, to))
        if i.mnemonic.startswith("st") and "[sp" not in t:
            stores.setdefault(name, set()).add(t)
        if i.mnemonic == "adrp":
            need(int(i.op_str.split("#")[1], 16) in {x & -PAGE for x in (p["state"], *(at[x] for x in p["back"]))}, "%s: %s" % (name, t))
    want = {n: {spell(x, p) for x in v} for n, v in STORES.items()}
    if p["numbers"]["TWO_KEYS"]:
        want["hook_key"].add("str w1, [x21]")
    if p["old"]:                                                            # how many parts a text has
        want["hook_text"].add(spell("str w1, [x0, #PARTS_COUNT]", p))
        want["hook_belt"].add(spell("str w1, [x0, #PARTS_COUNT]", p))
    need(stores == want, "the routine writes %s" % {n: sorted(stores.get(n, set()) ^ want.get(n, set())) for n in set(stores) | set(want) if stores.get(n) != want.get(n)})


def branch(at, to, call):
    d = to - at
    need(d % 4 == 0 and -(1 << 27) <= d < 1 << 27, "a branch too far")
    return struct.pack("<I", (0x94000000 if call else 0x14000000) | (d >> 2) & 0x3ffffff)


def words(p, sym, where):
    """The words that lead to the routine: [(address, the entry's name, the new word)]."""
    return [(where[place], entry, branch(where[place], sym[entry], was.startswith("bl "))) for entry, place, was in hooks(p)]


def records(body, app, p, text, new, build):
    """The recipe's inputs. The words that lead to the routine come after the routine itself, so that nothing ever runs into an unfinished one."""
    app_at = lambda op, a, **k: dict({"op": op, "space": "app", "file": "appFw.so", "addr": "%#x" % a}, **k)
    ops = [app_at("guard", 0, len=16)]
    for a, to in sorted(p["getters"].values()):
        ops.append(app_at("guard", a, len=20))
    ops += [app_at("guard", p["at"][x] - 4, len=4) for x in p["back"]]
    ops += [app_at("write", p["room"][0] + k, new=text[k:k + PAGE].hex()) for k in range(0, len(text), PAGE)]
    ops += [app_at("write", a, new=w.hex()) for a, _, w in new]
    return {
        "design": p["design"], "design_build": build,
        "from": "catalogue/features/shutter-angle/src (build_shutter.py: shutter.S at the places in places.toml)",
        "core_api_min": 1, "allocs": [],
        "modules": [{"name": p["design"], "kind": "app-code", "ops": ops}],
        "note": NOTE % len(new),
    }


NOTE = ("The routine is Maximapple's shutterangle3 with the changes listed at the top of src/shutter.S. It lies in the relocation table of appFw.so, which the "
        "program is finished with once it has started, and %d single instructions of Sony's lead to it; they are written last. Its state is 32 bytes in the "
        "zero rest of the last page of the program's data. The routine itself is checked by src/emu_shutter.py with Sony's own code.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("body")
    ap.add_argument("--firmware")
    ap.add_argument("--contributed", action="store_true")
    ap.add_argument("--build")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    p = places(a.body)
    if a.contributed:
        need("contributed" in p, "%s has no contributed form here" % a.body)
        text, _ = link(p, contributed=True)
        c = p["contributed"]
        same = len(text) == c["bytes"] and hashlib.sha256(text).hexdigest() == c["sha256"]
        print("%s: %d bytes, SHA-256 %s: %s" % (a.body, len(text), hashlib.sha256(text).hexdigest(), "the contributed bytes" if same else "NOT the contributed bytes"))
        return 0 if same else 1
    need(a.firmware, "--firmware is missing")
    app = App(a.firmware)
    where = check(app, p)
    st = settings(a.body, a.firmware)
    by_name(app, p, st)
    calls = Calls(app)
    for _, place, _ in hooks(p):
        need(calls.reached(calls.function(where[place])), "%s is in a function nothing calls" % place)
    ways(app, p, st, calls)
    one_speed(app, p, calls)
    text, sym = link(p)
    hold(p, text, sym)
    rates(p, text, sym, st)
    new = words(p, sym, where)
    print("%s: %s, %d bytes of %d at %#x, state at %#x, %d words" % (a.body, p["design"], len(text), p["room"][1] - p["room"][0], p["room"][0], p["state"], len(new)))
    if a.out:
        Path(a.out).write_text(json.dumps(records(a.body, app, p, text, new, a.build), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Bad as e:
        sys.exit("build_shutter.py: %s" % e)
