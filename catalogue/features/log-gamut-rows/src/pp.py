# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The Log and gamut rows' block for any body: its consts.h from the body's places (bodies/<MODEL>-<FIRMWARE>.toml) and the body's own
files, the block compiled from menu.c, and the two card modules (the records the loader's converter makes of them).

Every place the body file names is checked against the files before anything is built:
  appFw.so      Sony's eight list helpers and the rows they read through two RELRO slots (no other reader of those slots, no other
                pointer to the rows); the getter's jump table; the colour flags (a jump table by key, or Sony's own fixed order, which
                the block runs through its first four instructions); the room for two more flags in each caller's flag buffer; the calls
                behind each return address the block knows (the profile list's only where the list shows the rows through the helpers); the getter's other kinds (Sony's assert, or the getter's own failure path,
                which the block calls as it is); the second screen's register for the profile; the sender (its one caller, no branch
                into its first 16 bytes, its first four instructions free of the pc and of x16 / x17 / x30, the profile arrays it
                reads); Sony's mode change step, found by the name of its class (what the camera does at every switch-on and between stills,
                movie and playback): the function that deletes it, which Sony's step thread calls once after each run, in the one known form,
                nothing else calling it or jumping into it, and the two words the step itself keeps and leaves (mode_end); libObj.so's text maker
  cpapp-b.bin   the S-Log3 table (number 31, variant 6) and its neighbours; the save list (its ids, its sources or rows, the colour
                item's id 13) and the code that walks it; Sony's curve module: does it compute the curve at every picture, or only
                when one of its inputs has changed (then a new table must be followed by a request, and the place for it is proven)
  backup.bin    the colour item 0x02a4000d (the same in every bank of the file): Sony's S-Gamut3 and S-Gamut3.Cine tables, which must be
                what the published primaries say they are
The rows' words come from tables.py, made from the body's own tables.

    python catalogue/features/log-gamut-rows/src/pp.py consts BODY --firmware DIR --out consts.h
    python catalogue/features/log-gamut-rows/src/pp.py build BODY --firmware DIR --out inputs.json

BODY is a file of bodies/ (e.g. bodies/ILCE-7M4-6.02.toml). Building needs numpy, capstone, zig cc (the ziglang package;
AL_ZIG_PYTHON names another Python that has it) and the loader's converters (loader/tools). The rest, and the unit tests, need Python alone.
"""

import argparse
import array
import functools
import hashlib
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "catalogue" / "tools"))
sys.path.insert(0, str(REPO / "loader" / "tools"))
sys.path.insert(0, str(REPO / "catalogue" / "features" / "open-gate-menu" / "src"))
import catalib  # noqa: E402
import steps  # noqa: E402

CP_BASE = 0x108000                                     # cpapp-b.bin's load address in the coprocessor's memory
CP_LO, CP_HI = 0x108000, 0x10000000                    # what the block may read or write there
COLOUR_ID, COLOUR_BYTES = 0x02A4000D, 0x7000
SAVE_GROUP, SAVE_N = 0x02A40000, 19                    # the save list's items unless the body file says (save_n)
FUNCS = ("gfill", "cfill", "cflags", "get", "gtorow", "ctorow", "gval", "cval")   # the block header's entries 0..7; the sender is 8, the end of a mode change 9
SP_ORDER = ("SP_CURVE", "SP_SG3", "SP_SAVEID", "SP_SG3C")
NVAR = {"SP_CURVE": 2, "SP_SG3": 2, "SP_SAVEID": 1, "SP_SG3C": 1}
LABELS = ("Log R", "Wide Gamut R", "Log A4", "Wide Gamut A4")   # the text maker's order: gamma 1, colour 1, gamma 2, colour 2
NALIAS = 2
G_OFF = 64                                             # the block's copy of Sony's gamma rows (struct hdr.grows)
DATA_WORDS = 59
MODE_STEP = b"N5model24sequence_mode_transitionE\0"            # the type name of Sony's mode change step
# Sony's curve module in the form that computes only after a change: the SHA-256 of its functions' code with every address in it blanked
# (code_shape). They were read in full and run in an emulator for every body whose file names a `kept` place.
CURVE_HELPER = "9a6e2845f051012e"                      # hands the new inputs and the kept ones (+ 4) to the function in its table
CURVE_COMPARE = {                                      # the compare: its length, where the kept inputs hold the scene's number
    "a26e0d90892546fb": (412, 0x30), "44cb07cc3a1a621b": (452, 0x3C)}
CURVE_NUMBER = {                                       # the table's number: the scene has a say only while the automatic gamma is on
    "9d3ba49146b9c189": 366, "e2e85c1c5c0352fd": 368, "c4662696153a0878": 364, "f55df11c299d7aa8": 368, "22dd19e365d38b3c": 364}
LR_KEYS = ("LR_EDIT_G", "LR_EDIT_C", "LR_SCR2_G", "LR_SCR2_C", "LR_LIST_G", "LR_LIST_C", "LR_COMMIT_G", "LR_COMMIT_C")
LR_CALLS = {"LR_EDIT_G": "gtorow", "LR_EDIT_C": "ctorow", "LR_SCR2_G": "gtorow", "LR_SCR2_C": "ctorow", "LR_LIST_G": "gtorow",
            "LR_LIST_C": "ctorow", "LR_COMMIT_G": "gval", "LR_COMMIT_C": "cval"}
CFLAGS = ["-target", "aarch64-linux-gnu", "-Oz", "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-fPIE", "-fno-plt",
          "-ffixed-x18", "-mgeneral-regs-only", "-fno-asynchronous-unwind-tables", "-ffunction-sections", "-Wall", "-Wextra", "-Werror"]
LINK = ("ENTRY(pp_t_gfill)\nSECTIONS {\n  . = 0;\n  .text : { *(.text.0hdr) *(.text.1thunk) *(.text*) *(.rodata*) }\n"
        "  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.data*) *(.bss*) *(.got*) }\n}\n")


class Refused(Exception):
    """The body file and the camera's files disagree, or the block cannot be built."""


def need(ok, msg):
    if not ok:
        raise Refused(msg)


def load_body(path):
    b = catalib.load_toml(path)
    for k in ("model", "firmware", "magic", "design", "appfw", "libobj", "coprocessor"):
        need(k in b, "%s: no %s" % (path, k))
    return b


# ---------------------------------------------------------------- the body's files

def bk4_props(blob, base):
    """The properties of one BK4 bank of a backup file: {id: bytes}; None when no bank starts at `base`."""
    b = blob[base:]
    if b[12:16] != b"BK4\0":
        return None
    ns, _np, data_off, data_size = struct.unpack_from("<IIII", b, 16)
    end = data_off + data_size
    if end > len(b) or sum(b[:32]) + sum(b[36:end]) != struct.unpack_from("<I", b, 32)[0]:
        return None
    props, table = {}, 256 + ns * 6
    for s in range(ns):
        count, first = struct.unpack_from("<HI", b, 256 + s * 6)
        for j in range(count):
            _attr, ptr = struct.unpack_from("<HI", b, table + 6 * (first + j))
            if ptr == 0xFFFFFFFF:
                continue
            size, off = ptr >> 24, ptr & 0xFFFFFF
            if size == 0xFF:
                size = struct.unpack_from("<H", b, off)[0]
                off += 2
            elif size == 0:
                size = struct.unpack_from("<H", b, off)[0]
                off += 4
            props[s << 16 | j] = b[off:off + size]
    return props


class Files:
    """appFw.so, libObj.so, cpapp-b.bin and backup.bin, by the paths firmware.toml gives."""

    def __init__(self, body, firmware):
        fwt = catalib.load_toml(REPO / "catalogue" / "cameras" / body["model"] / body["firmware"] / "firmware.toml")
        self.data = {}
        for name in ("appFw.so", "libObj.so", "cpapp-b.bin", "backup.bin"):
            f = fwt["files"].get(name)
            need(f, "firmware.toml names no %s" % name)
            data = (Path(firmware) / f["update_path"]).read_bytes()
            need(hashlib.sha256(data).hexdigest() == f["sha256"], "%s is not the file firmware.toml names" % name)
            self.data[name] = data
        self.app, self.lib, self.cp = self.data["appFw.so"], self.data["libObj.so"], self.data["cpapp-b.bin"]
        self.delta = body["appfw"]["data_delta"]
        e = self.elf = catalib.Elf(self.app)
        need(e.first_is_flat and len(e.loads) == 2 and e.loads[1][3] - e.loads[1][2] == self.delta, "appFw.so: not two segments at the delta")
        self.seg0_end = e.loads[0][5]
        found = set()
        blob = self.data["backup.bin"]
        for off in range(0, len(blob) - 0x1000, 0x1000):
            if blob[off + 12:off + 16] == b"BK4\0":
                p = bk4_props(blob, off)
                if p and COLOUR_ID in p:
                    found.add(p[COLOUR_ID])
        need(len(found) == 1, "backup.bin: %d different colour items (one wanted)" % len(found))
        self.colour = found.pop()
        need(len(self.colour) == COLOUR_BYTES, "the colour item is %d bytes, not 0x7000" % len(self.colour))

    def off(self, va):
        return va - (self.delta if va >= self.elf.loads[1][3] else 0)

    def u32(self, va):
        return struct.unpack_from("<I", self.app, self.off(va))[0]

    def at(self, va, n):
        return self.app[self.off(va):self.off(va) + n]

    def cpat(self, a, n):
        need(CP_BASE <= a and a + n <= CP_BASE + len(self.cp), "0x%x is not in cpapp-b.bin" % a)
        return self.cp[a - CP_BASE:a - CP_BASE + n]

    def cpu32(self, a):
        return struct.unpack("<I", self.cpat(a, 4))[0]

    def colour_at(self, base, a, n):
        need(base <= a and a + n <= base + COLOUR_BYTES, "0x%x is not in the colour item" % a)
        return self.colour[a - base:a - base + n]


def bl_target(files, pc):
    w = files.u32(pc)
    need(w >> 26 == 0x25, "no bl at 0x%x" % pc)
    return catalib.a64_bl(w, pc)


def relocs(app):
    """Every byte a relocation writes, and the relative relocations {place: target}."""
    e = catalib.Elf(app)
    dyn = next(p for p in e.ph if p[0] == 2)
    dt = {}
    for k in range(dyn[5] // 16):
        tag, val = struct.unpack_from("<qQ", app, dyn[2] + 16 * k)
        if tag == 0:
            break
        dt.setdefault(tag, val)
    relocated, relative = set(), {}
    for table, size in ((7, 8), (0x17, 2)):
        if table in dt:
            base = e.off(dt[table])
            for k in range(dt[size] // 24):
                r_off, r_info, r_add = struct.unpack_from("<QQq", app, base + 24 * k)
                relocated.update(range(r_off, r_off + 8))
                if table == 7 and r_info == 0x403:
                    relative[r_off] = r_add
    return relocated, relative


def branches(files):
    """Every b / bl of the first segment, in order: (places, targets), and the segment's words."""
    return code_branches(bytes(files.app[:files.seg0_end & ~3]))


@functools.lru_cache(maxsize=1)                        # a dozen checks of one body ask for the same lists
def code_branches(code):
    w = array.array("I", code)
    if sys.byteorder != "little":
        w.byteswap()
    pcs, tgts = array.array("q"), array.array("q")
    for m in re.finditer(rb"[\x14-\x17\x94-\x97]", code[3::4]):      # by each word's top byte: b, bl
        i = m.start()
        imm = w[i] & 0x3FFFFFF
        pcs.append(4 * i)
        tgts.append(4 * (i + imm - ((imm & 1 << 25) << 1)))
    return pcs, tgts, w


def slot_readers(files, w, slot):
    """Every adrp + ldr pair of the first segment that loads the pointer at `slot`."""
    out = []
    for m in re.finditer(rb"[\x90\xb0\xd0\xf0]", files.app[3:4 * len(w):4]):      # by each word's top byte: adrp
        i = m.start()
        imm = w[i] >> 29 & 3 | (w[i] >> 5 & 0x7FFFF) << 2
        if (4 * i & ~0xFFF) + ((imm - ((imm & 1 << 20) << 1)) << 12) == slot & ~0xFFF:
            out += [4 * i for w2 in w[i + 1:i + 6]
                    if w2 & 0xFFC00000 == 0xF9400000 and (w2 >> 10 & 0xFFF) * 8 == slot & 0xFFF and w2 >> 5 & 31 == w[i] & 31]
    return out


def pc_free(word, avoid=(16, 17, 30)):
    """An instruction that reads neither the pc nor a register of `avoid` (x16 / x17 / x30) in any register field (so the block may run it
    elsewhere)."""
    if (word & 0x1F000000) == 0x10000000 or (word & 0x7C000000) == 0x14000000 or (word & 0xFF000010) == 0x54000000:
        return False                                   # adr / adrp, b / bl, b.cond
    if (word & 0x7E000000) in (0x34000000, 0x36000000) or (word & 0x3B000000) == 0x18000000:
        return False                                   # cbz / cbnz, tbz / tbnz, ldr literal
    if (word & 0x1F000000) == 0x11000000:              # add / sub (immediate): rd, rn
        regs = {word & 31, (word >> 5) & 31}
    elif (word & 0x1F800000) == 0x12800000:            # movn / movz / movk: rd
        regs = {word & 31}
    else:                                              # anything else: every field that could name a register
        regs = {word & 31, (word >> 5) & 31, (word >> 10) & 31, (word >> 16) & 31}
    return not regs & set(avoid)


# ---------------------------------------------------------------- the camera application's places

def checks(body, F):
    """Everything the block assumes about the body's appFw.so and libObj.so, read from the files. Returns (gamma rows, colour rows,
    the getter's per-kind entry offsets, the relocated bytes)."""
    a = body["appfw"]
    h = a["helpers"]
    relocated, relative = relocs(F.app)
    need(relative.get(a["slot_g"]) == a["g_rows"] and relative.get(a["slot_c"]) == a["c_rows"], "the RELRO slots do not point at the rows")
    ng, nc = a["g_nrows"], a["c_nrows"]
    g = [struct.unpack("<III", F.at(a["g_rows"] + 12 * i, 12)) for i in range(ng)]
    c = [struct.unpack("<III", F.at(a["c_rows"] + 12 * i, 12)) for i in range(nc)]
    need([r[0] for r in g] == list(range(ng)) and [r[0] for r in c] == list(range(nc)), "the source rows' keys are not 0..n-1")
    need(g[a["g_key"]][1] != 0 and c[a["c_key"]][1] != 0, "no S-Log3 / S-Gamut3 row at the keys")
    ag, ac = a["alias"]["gamma"], a["alias"]["colour"]
    need(len(ag) == len(ac) == NALIAS and not set(ag) & {r[1] for r in g} and not set(ac) & {r[1] for r in c}, "an alias list id is Sony's")
    alt = [k for k in ("cmode", "c_alt_id", "c_alt_text") if k in a]
    need(len(alt) in (0, 3), "the body file names the colour list's other text (cmode, c_alt_id, c_alt_text): all three or none")
    if alt:
        need(a["c_alt_id"] in [r[1] for r in c], "the colour rows have no row with the other text's id")
    need(not relocated & set(range(a["g_rows"], a["g_rows"] + 12 * ng)) and not relocated & set(range(a["c_rows"], a["c_rows"] + 12 * nc)),
         "a row is relocated")
    need(not any(t in (a["g_rows"], a["c_rows"]) for p, t in relative.items() if p not in (a["slot_g"], a["slot_c"])), "another pointer to the rows")
    # the helpers: 16 bytes free of relocations; the slots read by the helpers only
    _pcs, _tgts, w = branches(F)
    for s in (a["slot_g"], a["slot_c"]):
        users = slot_readers(F, w, s)
        need(users and all(any(h[n] <= pc < h[n] + 0x100 for n in FUNCS) for pc in users),
             "a reader of the slot 0x%x outside the eight helpers: %s" % (s, [hex(x) for x in users]))
    for n in FUNCS:
        need(not relocated & set(range(h[n], h[n] + 32)), "the helper %s is relocated" % n)
    # the getter's jump table: each kind's entry offset
    cb0 = []
    for k in range(11):
        b = F.at(a["cb0_table"] + k, 1)[0]
        tgt = a["cb0_base"] + 4 * (b - 256 if b > 127 else b)
        i0, i1 = F.u32(tgt), F.u32(tgt + 4)
        if i0 == 0x8B020C00:                            # add x0, x0, x2, lsl #3 ; add x0, x0, #imm
            need((i1 & 0xFFC003FF) == 0x91000000, "the getter's kind %d: 0x%x" % (k, tgt))
            cb0.append((i1 >> 10) & 0xFFF)
        else:                                           # add x2, x2, #n ; then x0 + x2 * 8
            need((i0 & 0xFFC003FF) == 0x91000042, "the getter's kind %d: 0x%x" % (k, tgt))
            cb0.append(8 * ((i0 >> 10) & 0xFFF))
    need(cb0[0] == 0x14 and cb0[3] == 0xD8, "the getter's gamma / colour entries are not at +0x14 / +0xd8")
    # the getter's other kinds (cmp w1, #10 ; b.hi fail): Sony's assert there, or a failure path of its own that the block calls as it is
    need(F.u32(h["get"]) == 0x7100283F and (F.u32(h["get"] + 4) & 0xFF00001F) == 0x54000008, "the getter does not start cmp w1, #10 ; b.hi")
    i = (F.u32(h["get"] + 4) >> 5) & 0x7FFFF
    fail = h["get"] + 4 + 4 * (i - (1 << 19) if i & (1 << 18) else i)
    need(("assert" in a) != ("get_fail" in a), "the body file names the getter's assert or its failure path (get_fail), one of them")
    if "get_fail" in a:
        need(fail == a["get_fail"], "the getter's failure path is not at 0x%x" % a["get_fail"])
        need((F.u32(fail) & 0xFFC07FFF) == 0xA9807BFD, "the getter's failure path does not start stp x29, x30, [sp, #-n]!")
    else:
        need(any((F.u32(fail + 4 * k) & 0xFC000000) == 0x94000000 and bl_target(F, fail + 4 * k) == a["assert"] for k in range(16)),
             "the getter's failure path does not call the assert")
    # the second screen keeps profile - 1 in one register (x24 unless the body file says) and indexes x19 by it before its gamma call
    r = a.get("scr2_reg", 24)
    need(19 <= r <= 28, "scr2_reg is a register Sony's code keeps across calls (x19..x28)")
    want = 0x8B000000 | (r << 16) | (2 << 10) | (19 << 5)
    need(any(F.u32(a["lr"]["LR_SCR2_G"] - 4 - 4 * k) == want for k in range(1, 5)),
         "the second screen: no add x0, x19, x%d, lsl #2 before its gamma call" % r)
    form = a.get("cflags_form", "rows")
    need(form in ("rows", "fixed"), "cflags_form is rows or fixed")
    if form == "rows":                                  # a jump table by key, each entry ldrb w0, [x21, #base + key]
        for k in range(nc):
            b = F.at(a["cflags_table"] + k, 1)[0]
            tgt = a["cflags_base"] + 4 * (b - 256 if b > 127 else b)
            x = F.u32(tgt)
            need((x & 0xFFC003FF) == 0x394002A0 and (x >> 10) & 0xFFF == a["cfl_base"] + k, "the colour flags' key %d: 0x%x" % (k, x))
    else:                                               # Sony's own order: one ldrb wN, [x1, #base + key] for each key, and a free head
        offs = sorted((x >> 10) & 0xFFF for x in (F.u32(h["cflags"] + 4 * k) for k in range(0x30)) if (x & 0xFFC003E0) == 0x39400020)
        need(offs == [a["cfl_base"] + k for k in range(nc)], "the colour flags helper does not load the record's bytes %#x.. once each" % a["cfl_base"])
        free_head(F, h["cflags"], "the colour flags helper", CFL_AVOID)
    need(nc <= 12, "%d colour rows: the flags of more than 12 (and the two alias rows' after them) do not fit Sony's callers' buffers" % nc)
    flag_buffers(body, F)
    # the calls behind the return addresses
    # every screen's return addresses; the profile list's both or neither (a body whose list does not show the rows through these helpers),
    # and with them the list's profile offset
    have = set(a["lr"])
    lists = {"LR_LIST_G", "LR_LIST_C"}
    need(have <= set(LR_KEYS) and set(LR_KEYS) - lists <= have and len(have & lists) in (0, 2), "the body file's return addresses: %s" % sorted(have))
    need(("list_pp_off" in a) == bool(have & lists), "the profile list's offset (list_pp_off) goes with its return addresses")
    for k in LR_KEYS:
        if k in have:
            need(bl_target(F, a["lr"][k] - 4) == h[LR_CALLS[k]], "%s: no call of %s before it" % (k, LR_CALLS[k]))
    need(bl_target(F, a["preview_lr"] - 4) == h["cval"], "the colour preview does not call cval")
    for site, target in a["profile_calls"]:
        need(bl_target(F, site) == target, "the edit screen's profile number: no bl 0x%x at 0x%x" % (target, site))
    # libObj's text maker (the block checks these words again on the camera)
    lo = body["libobj"]
    need(F.lib[lo["inst"]:lo["inst"] + 4] != bytes(4) and F.lib[lo["mktext"]:lo["mktext"] + 4] != bytes(4), "libObj.so's text maker")
    return g, c, cb0, relocated


def free_head(F, s, what, avoid=(16, 17, 30)):
    """The first four instructions of a function the block enters after them: no branch into its first 16 bytes, and none of the four
    reads the pc or a register of `avoid` (x16 / x17 / x30). Returns them."""
    _pcs, tgts, _w = branches(F)
    need(not any(s < t < s + 16 for t in tgts), "a branch into %s's first 16 bytes" % what)
    for p in range(max(0, s - 0x100000), min(F.seg0_end - 4, s + 0x100000), 4):
        x = F.u32(p)
        if (x & 0xFF000010) == 0x54000000 or (x & 0x7E000000) == 0x34000000:
            i = (x >> 5) & 0x7FFFF
            t = p + 4 * (i - (1 << 19) if i & (1 << 18) else i)
        elif (x & 0x7E000000) == 0x36000000:
            i = (x >> 5) & 0x3FFF
            t = p + 4 * (i - (1 << 14) if i & (1 << 13) else i)
        else:
            continue
        need(not (s < t < s + 16), "a conditional branch into %s's head at 0x%x" % (what, p))
    head = [F.u32(s + 4 * k) for k in range(4)]
    need(all(pc_free(x, avoid) for x in head), "%s's first four instructions are not position independent" % what)
    return head


def mode_end(F, relative):
    """Where Sony's mode change step ends: {gone: the function that deletes the step, head: its first four instructions, sub, outer: Sony's functions
    that give the words for the mode the camera is in (2 stills, 3 movie) and for the outer state (0: normal)}. Nothing of it is in the body file.

    The step is found by the name of its class. Sony's step thread runs it and then calls the class's deleting function (steps.thread()): once
    for each mode change, when all of it is over. The words are proven by the step's own code: it asks for both first and keeps them 4 and 12
    behind the mode it was asked for, and near its end it puts that mode into the first of them."""
    back = {}
    for p, t in relative.items():
        back.setdefault(t, []).append(p)
    tables, at = [], -1
    while (at := F.app.find(MODE_STEP, at + 1, F.seg0_end)) >= 0:
        for name in back.get(at, []):                    # the type's record: +8 its name; a class's table: +8 its type
            tables += [p - 8 for p in back.get(name - 8, []) if all(0 < relative.get(p - 8 + o, 0) < F.seg0_end for o in (0x10, 0x18, 0x20))]
    need(len(tables) == 1, "Sony's mode change step: %d tables of its class (one wanted)" % len(tables))
    end, gone, run = (relative[tables[0] + o] for o in (steps.END, steps.END + 8, steps.RUN))
    # stp x29, x30, [sp, #-32]!; mov x29, sp; str x19, [sp, #16]; mov x19, x0; bl destructor; mov x0, x19; ldr x19, [sp, #16];
    # ldp x29, x30, [sp], #32; mov x1, #size; movk x1, #size, lsl #16; b free
    w = [F.u32(gone + 4 * k) for k in range(11)]
    need(w[:4] == [0xA9BE7BFD, 0x910003FD, 0xF9000BF3, 0xAA0003F3] and w[4] >> 26 == 0x25 and bl_target(F, gone + 16) == end
         and w[5:8] == [0xAA1303E0, 0xF9400BF3, 0xA8C27BFD] and w[8] & 0xFFE0001F == 0xD2800001 and w[9] & 0xFFE0001F == 0xF2A00001
         and w[10] >> 26 == 0x05, "the function that deletes a mode change step is not of the known form")
    need(back[gone] == [tables[0] + steps.END + 8] and gone not in branches(F)[1], "somebody else calls the function that deletes a mode change step")
    try:
        steps.thread(F)
    except steps.Wrong as e:
        raise Refused(str(e))
    head = free_head(F, gone, "the function that deletes a mode change step", CFL_AVOID)     # entered with a bl: its x30 comes back as it was
    # bl sub; ldr w0, [x0]; str w0, [xN, #to + 4]; bl outer; ldr w0, [x0]; str w0, [xN, #to + 12]
    pairs = []
    for pc in range(run, run + 0x200, 4):
        x = [F.u32(pc + 4 * k) for k in range(6)]
        if x[0] >> 26 == x[3] >> 26 == 0x25 and x[1] == x[4] == 0xB9400000 and x[2] & 0xFFC0001F == 0xB9000000 and x[5] == x[2] + (2 << 10):
            pairs.append((pc, bl_target(F, pc), bl_target(F, pc + 12), x[2] >> 5 & 31, (x[2] >> 10 & 0xFFF) - 1))
    need(len(pairs) == 1, "the mode change step asks for its two words at %d places (one wanted)" % len(pairs))
    first, sub, outer, reg, to = pairs[0]
    again = [pc for pc in range(first + 4, first + 0x2000, 4) if F.u32(pc) >> 26 == 0x25 and bl_target(F, pc) == sub]
    need(len(again) == 1 and F.u32(again[0] + 4) & 0xFFFFFFE0 == 0xAA0003E0 and F.u32(again[0] + 8) >> 26 == 0x25
         and F.u32(again[0] + 12) & 0xFFFFFFE0 == 0xB9400000 | to << 10 | reg << 5, "the mode change step does not leave the mode it was asked for in the word it kept first")
    return {"gone": gone, "head": head, "sub": sub, "outer": outer}


CFL_AVOID = (16, 17)    # pp_cflags calls Sony's colour flags helper with bl: its x30 is the return into pp_cflags, the one Sony's code wants


def flag_buffers(body, F):
    """Sony's callers of the colour flags helper. Each passes x0 = x29 + B, a buffer in its own frame (the frame its
    stp x29, x30, [sp, #-N]! ; mov x29, sp makes), zeroes the 12 bytes there before the call (in the call's own run of code), and
    the next NALIAS bytes, where the block puts the alias rows' flags, are inside the frame and nothing else of the caller's:
    no load or store whose address is known reaches them, no address into the buffer's tail or past its start is made, and the only
    indexed access from the buffer is the byte read of a flag by row. Addresses are followed from x29 through add / sub / mov, the
    writeback forms and registers set once at the start; a call forgets x0..x18. An object that holds those bytes and lives
    across the call would have to start in them (none does) or hold the zeroed bytes too (then Sony's zeroing ends it). Returns
    [(call, B, N)]."""
    import capstone
    from capstone import arm64 as A64
    a = body["appfw"]
    cf = a["helpers"]["cflags"]
    pcs, tgts, w = branches(F)
    sites = [p for p, t in zip(pcs, tgts) if t == cf and w[p // 4] >> 26 == 0x25]
    need(sites, "the colour flags helper has no caller")
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    md.detail = True
    stp_fp = lambda x: (x & 0xFFC07FFF) == 0xA9807BFD
    size_of = {"b": 1, "h": 2, "w": 4, "x": 8, "s": 4, "d": 8, "q": 16}
    jumps = ("b", "br", "ret")
    cond = ("b.", "cbz", "cbnz", "tbz", "tbnz")

    def reg(i, r):
        n = i.reg_name(r)
        return "x" + n[1:] if n[0] == "w" and n[1:].isdigit() else {"wsp": "sp", "fp": "x29", "lr": "x30"}.get(n, n)

    out = []
    for site in sites:
        start = next((p for p in range(site - 4, max(0, site - 0x8000), -4) if stp_fp(F.u32(p))), None)
        need(start is not None and F.u32(start + 4) == 0x910003FD, "the flags caller at 0x%x: no frame stp x29, x30, [sp, #-n]! ; mov x29, sp" % site)
        frame = (128 - ((F.u32(start) >> 15) & 0x7F)) * 8
        end = next(p for p in range(site + 4, site + 0x8000, 4) if stp_fp(F.u32(p)))
        code = list(md.disasm(F.at(start, end - start), start))
        need(sum(i.size for i in code) == end - start, "the flags caller at 0x%x does not decode" % site)
        targets = {t for t in tgts if start < t < end}
        for i in code:
            if i.mnemonic.startswith(cond):
                targets.add(i.operands[-1].imm)
        tail = lambda k: any(code[j].mnemonic in jumps for j in range(k + 1, min(k + 4, len(code))))   # an epilogue's restore
        for i in code[2:]:
            need(not (i.mnemonic in ("sub", "add") and reg(i, i.operands[0].reg) == "sp" and not tail(code.index(i))),
                 "the flags caller at 0x%x moves sp at 0x%x" % (site, i.address))

        def step(state, i):
            """The x29 offsets after i; returns (new state, offset made or None)."""
            ops = i.operands
            made = None
            if i.mnemonic in ("add", "sub") and len(ops) == 3 and ops[2].type == A64.ARM64_OP_IMM and ops[1].type == A64.ARM64_OP_REG:
                rn = reg(i, ops[1].reg)
                if rn in state:
                    made = state[rn] + (ops[2].imm if i.mnemonic == "add" else -ops[2].imm)
            elif i.mnemonic == "mov" and len(ops) == 2 and ops[1].type == A64.ARM64_OP_REG and i.reg_name(ops[1].reg)[0] in "xs":
                made = state.get(reg(i, ops[1].reg))
            new = dict(state)
            for o in ops:
                if o.type == A64.ARM64_OP_MEM and i.writeback:
                    bn = reg(i, o.mem.base)
                    if bn in new and "!" in i.op_str:
                        new[bn] = new[bn] + o.mem.disp
                    elif bn in new:
                        post = [x for x in ops if x.type == A64.ARM64_OP_IMM]
                        if post:
                            new[bn] = new[bn] + post[-1].imm
                        else:
                            new.pop(bn)
            for r in i.regs_access()[1]:
                n = reg(i, r)
                if n in ("nzcv",) or n in [reg(i, o.mem.base) for o in ops if o.type == A64.ARM64_OP_MEM]:
                    continue
                new.pop(n, None)
            if i.mnemonic in ("bl", "blr"):
                for k in range(19):
                    new.pop("x%d" % k, None)
                new.pop("x30", None)
            if made is not None:
                new[reg(i, ops[0].reg)] = made
            return new, made

        # registers set once at the start: written only in the first run of code, or restored by an epilogue
        first = []
        for k, i in enumerate(code[2:], 2):
            if i.address in targets or i.mnemonic in jumps or i.mnemonic.startswith(cond):
                break
            first.append(i)
        state = {"x29": 0, "sp": 0}
        for i in first:
            state, _ = step(state, i)
        fixed = {}
        for r, v in state.items():
            writes = [k for k, i in enumerate(code[2:], 2) if r in {reg(i, x) for x in i.regs_access()[1]}
                      or any(o.type == A64.ARM64_OP_MEM and reg(i, o.mem.base) == r and i.writeback for o in i.operands)]
            if r == "sp" or all(code[k] in first or (code[k].mnemonic in ("ldp", "ldr") and tail(k)) for k in writes):
                fixed[r] = v

        def runs():
            """(state, instruction) over every run of code: the first from x29 = sp, the others from the registers set once."""
            st = {"x29": 0, "sp": 0}
            for i in code[2:]:
                if st is None or i.address in targets:
                    st = dict(fixed)
                yield st, i
                st, _ = step(st, i)
                if i.mnemonic in jumps or i.mnemonic.startswith(cond):
                    st = None

        base, zero = None, set()
        for st, i in runs():
            if i.address in targets:
                zero = set()
            for o in i.operands:
                if (o.type == A64.ARM64_OP_MEM and i.mnemonic == "str" and reg(i, o.mem.base) in st and o.mem.index == 0
                        and i.reg_name(i.operands[0].reg) in ("xzr", "wzr")):
                    zero.add((st[reg(i, o.mem.base)] + o.mem.disp, 8 if i.reg_name(i.operands[0].reg) == "xzr" else 4))
            if i.address == site:
                need("x0" in st, "the flags caller at 0x%x: x0 is not an address in its frame" % site)
                base = st["x0"]
                need((base, 8) in zero and (base + 8, 4) in zero, "the flags caller at 0x%x: the 12 bytes at x29 + %#x are not zeroed before the call" % (site, base))
                break
        need(base is not None, "the flags caller at 0x%x: the call is not reached" % site)
        lo, hi = base + 12, base + 12 + NALIAS
        need(0 < base and hi <= frame, "the flags caller at 0x%x: the alias flags at x29 + %#x.. are outside its frame (%#x)" % (site, lo, frame))
        for st, i in runs():
            _, made = step(st, i)
            need(made is None or not (base < made < hi), "the flags caller at 0x%x: an address into the flag buffer at 0x%x" % (site, i.address))
            for o in i.operands:
                if o.type != A64.ARM64_OP_MEM or reg(i, o.mem.base) not in st:
                    continue
                at = st[reg(i, o.mem.base)] + (o.mem.disp if "!" in i.op_str or not i.writeback else 0)
                if o.mem.index:
                    need(at == base and i.mnemonic == "ldrb", "the flags caller at 0x%x: %s %s at 0x%x (indexed, from the frame)" % (site, i.mnemonic, i.op_str, i.address))
                    continue
                rn = i.reg_name(i.operands[0].reg)
                size = (size_of[i.mnemonic[-1]] if i.mnemonic in ("ldrb", "strb", "ldrh", "strh", "ldrsb", "ldrsh", "ldurb", "sturb", "ldurh", "sturh")
                        else size_of[rn[0]] if rn[0] in size_of else 8) * (2 if i.mnemonic in ("ldp", "stp", "ldnp", "stnp") else 1)
                need(at + size <= lo or hi <= at, "the flags caller at 0x%x: %s %s at 0x%x reaches the alias flags' bytes" % (site, i.mnemonic, i.op_str, i.address))
        out.append((site, base, frame))
    return out


def checks_send(body, F):
    """The sender: its one caller, nothing branching into its first 16 bytes, those four instructions free of the pc and x16 / x17 / x30,
    the profile arrays it reads and the words the body file names."""
    a = body["appfw"]
    s = a["send"]
    need(bl_target(F, a["send_caller"]) == s, "the sender's caller does not call it")
    pcs, tgts, _w = branches(F)
    callers = [p for p, t in zip(pcs, tgts) if t == s]
    need(callers == [a["send_caller"]], "the sender has another caller: %s" % [hex(p) for p in callers])
    head = free_head(F, s, "the sender")
    first = [F.u32(s + 4 * k) for k in range(0x80)]
    add_x0 = lambda imm: [x for x in first if (x & 0xFFC003E0) == 0x91000000 and (x >> 10) & 0xFFF == imm]
    need(add_x0(a["seq_gamma"]) and add_x0(a["seq_colour"]), "the sender does not take the gamma / colour arrays at x0 + the body file's")
    for off, word in a["send_words"]:
        need(F.u32(s + off) == word, "the sender + 0x%x is not 0x%08x" % (off, word))
    off, packer = a["send_packer"]
    need(bl_target(F, s + off) == packer, "the sender does not call the packer at + 0x%x" % off)
    return head


# ---------------------------------------------------------------- the coprocessor's places

def cp_spans(body, F):
    """The four spans {name: (address, [Sony's bytes, the R variant, the A4 variant])} and the guards [(address, bytes, why)]."""
    import tables as T                                  # its colour maths needs numpy; nothing else here does
    cpb = body["coprocessor"]
    cbase = cpb["colour_item"]
    curve = cpb["curve"]
    raw = F.cpat(curve, T.TABLE_BYTES)
    need(raw[T.OFF_FLAGS:T.OFF_FLAGS + 8] == T.FLAGS_SLOG3_V6, "0x%x is not S-Log3 table 31 variant 6" % curve)
    ptrs = cpb["tone_ptrs"]
    need(struct.unpack("<II", F.cpat(ptrs, 8)) == (curve - cpb["table_stride"], curve), "the pointer table's entries for variants 5 and 6")
    sg3, sg3c = F.colour_at(cbase, cpb["sg3"], T.GAMUT_BYTES), F.colour_at(cbase, cpb["sg3c"], T.GAMUT_BYTES)
    need(T.slot_check(sg3c, sg3) < 0.002, "the colour item's two tables are not S-Gamut3.Cine and S-Gamut3")
    need(cpb["sg3"] - cbase == 0x673C and cpb["sg3c"] - cbase == 0x66A0, "the two tables are not where the colour item has them")
    spans = {"SP_CURVE": (curve, [raw[:T.CURVE_BYTES], T.log_r(raw), T.log_a4(raw)]),
             "SP_SG3": (cpb["sg3"], [sg3, T.wide_gamut_r(sg3), T.wide_gamut_a4(sg3)])}
    rc = T.wide_gamut_r(sg3c, from_cine=True)
    spans["SP_SG3C"] = (cpb["sg3c"], [sg3c, rc, rc])
    # the save list: its ids, and where id 13 (the colour item) is read from when a save walks it
    form = cpb["save_form"]
    n = cpb.get("save_n", SAVE_N)
    need(15 <= n <= 32, "save_n")
    if form == "list":                                  # ids and sources in the image
        lst, src = cpb["save_list"], cpb["save_src"]
        ids = [F.cpu32(lst + 4 * k) for k in range(n + 1)]
        need(ids == [SAVE_GROUP + k for k in range(n)] + [0], "the save list's ids")
        need(F.cpu32(src + 4 * 13) == cbase, "the save list's source of id 13 is not the colour item")
        ram_ids, words = lst, None
    elif form == "rows":                                # rows {id, address, size} copied to RAM at start-up
        rows = [struct.unpack("<III", F.cpat(cpb["save_rows"] + 12 * k, 12)) for k in range(n + 1)]
        need([r[0] for r in rows] == [SAVE_GROUP + k for k in range(n)] + [0], "the save rows' ids")
        need(rows[13][1:] == (cbase, COLOUR_BYTES), "the save rows' id 13 is not the colour item")
        ram_ids = cpb["save_ram_ids"]
        words = {"ids": b"".join(struct.pack("<I", r[0]) for r in rows), "srcs": b"".join(struct.pack("<I", r[1]) for r in rows),
                 "srcs_at": cpb["save_ram_srcs"]}
    else:
        raise Refused("save_form is list or rows")
    need(cpb["save_id"] == ram_ids + 4 * 13, "save_id is not id 13 of the list")
    spans["SP_SAVEID"] = (cpb["save_id"], [struct.pack("<I", COLOUR_ID), bytes(4), bytes(4)])
    guards = []
    for gd in cpb["guards"]:
        at, n, src = gd["at"], gd["len"], gd["from"]
        if src == "image":
            b = F.cpat(at, n)
        elif src == "colour":
            b = F.colour_at(cbase, at, n)
        elif src == "ids":
            need(words and ram_ids <= at and at + gd["len"] <= ram_ids + 4 * (cpb.get("save_n", SAVE_N) + 1), "an ids guard outside the RAM ids")
            b = words["ids"][at - ram_ids:at - ram_ids + gd["len"]]
        elif src == "srcs":
            need(words and words["srcs_at"] <= at and at + gd["len"] <= words["srcs_at"] + 4 * cpb.get("save_n", SAVE_N),
                 "a srcs guard outside the RAM sources")
            b = words["srcs"][at - words["srcs_at"]:at - words["srcs_at"] + gd["len"]]
        else:
            raise Refused("a guard's from is image, colour, ids or srcs")
        need(len(b) == n, "guard 0x%x" % at)
        guards.append((at, b, gd["why"]))
    for k, (_, v) in spans.items():
        need(len({len(x) for x in v}) == 1 and len(set(v[:NVAR[k] + 1])) == NVAR[k] + 1, "%s: the known contents must all differ" % k)
    for at, b, _ in guards:                             # no guard on a span (but the curve's own bytes the curve keeps)
        for k, (s, v) in spans.items():
            sb = v[0]
            ok = at + len(b) <= s or s + len(sb) <= at or (k == "SP_CURVE" and all(
                v[j][x - s] == b[x - at] for j in range(3) for x in range(max(at, s), min(at + len(b), s + len(sb)))))
            need(ok, "guard 0x%x lies on %s" % (at, k))
    return spans, guards


# ---------------------------------------------------------------- Sony's curve module (Thumb-2 code)

def thumb(F, a, n):
    """The instructions of the n bytes at `a`: [(address, first halfword, second halfword or None)]."""
    out, end = [], a + n
    while a < end:
        h, = struct.unpack("<H", F.cpat(a, 2))
        out.append((a, h, struct.unpack("<H", F.cpat(a + 2, 2))[0] if h >= 0xE800 else None))
        a += 2 if h < 0xE800 else 4
    return out


def t_mov(h, h2):
    """movw / movt: ("w" or "t", register, number); None for anything else."""
    if h2 is None or h2 & 0x8000 or h & 0xFB70 != 0xF240:
        return None
    return "t" if h & 0x80 else "w", h2 >> 8 & 15, (h & 15) << 12 | (h >> 10 & 1) << 11 | (h2 >> 12 & 7) << 8 | h2 & 0xFF


def t_far(a, h, h2):
    """bl, blx or b.w: ("bl", "blx" or "b", target); None for anything else."""
    if h2 is None or h & 0xF800 != 0xF000 or h2 & 0xD000 not in (0x9000, 0xC000, 0xD000):
        return None
    s, kind = h >> 10 & 1, {0x9000: "b", 0xC000: "blx", 0xD000: "bl"}[h2 & 0xD000]
    x = s << 24 | (h2 >> 13 & 1 ^ s ^ 1) << 23 | (h2 >> 11 & 1 ^ s ^ 1) << 22 | (h & 0x3FF) << 12 | (h2 & 0x7FF) << 1
    return kind, (a + 4 & (~3 if kind == "blx" else ~0)) + x - (s << 25)


def t_add(h, h2, src, dst):
    """add.w dst, src, #number: the number; None for anything else."""
    if h2 is None or h & 0xFBFF != 0xF100 | src or h2 & 0x8F00 != dst << 8:
        return None
    x, low = (h >> 10 & 1) << 11 | (h2 >> 12 & 7) << 8 | h2 & 0xFF, h2 & 0xFF
    return None if x >> 8 in (1, 2, 3) else low if x >> 8 == 0 else (0x80 | low & 0x7F) << 32 - (x >> 7)


def code_shape(F, a, n):
    """The code of n bytes at `a` as a short SHA-256, with the numbers of every movw / movt and every far call or jump blanked."""
    b = b""
    for at, h, h2 in thumb(F, a, n):
        mov, far = t_mov(h, h2), t_far(at, h, h2)
        b += ("mov%s r%d;" % mov[:2]).encode() if mov else (far[0] + ";").encode() if far else F.cpat(at, 2 if h2 is None else 4)
    return hashlib.sha256(b).hexdigest()[:16]


def numbers(ins):
    """{register: number} after the movw / movt pairs of these instructions, and every number a movt completed, in order."""
    r, done = {}, []
    for _a, h, h2 in ins:
        m = t_mov(h, h2)
        if m:
            r[m[1]] = m[2] if m[0] == "w" else r.get(m[1], 0) & 0xFFFF | m[2] << 16
            if m[0] == "t":
                done.append(r[m[1]])
    return r, done


def curve_module(body, F, spans):
    """Does Sony's curve module compute the curve at every picture, or only when an input has changed? By the code, and the body file must say
    the same. (None, []) for the first; for the second the place the block asks through (`kept`) and the guards on the code that makes it
    one: [(address, bytes, why)]."""
    cpb = body["coprocessor"]
    s, calc = cpb["curve_set"], cpb["curve_calc"]
    st = thumb(F, s, 28)
    ct = thumb(F, calc, 44)
    # the compute step: picks this picture's outputs, r1 = the module's inputs, and goes on in the function right behind it
    k = next((k for k, x in enumerate(ct) if (t_far(*x) or "x")[0] == "b"), None)
    need(k and t_mov(*ct[0][1:]) and t_far(*ct[k])[1] == ct[k][0] + 4, "curve_calc is not the curve module's compute step")
    state = numbers(ct[:k])[0].get(1)
    gate = next((v for v in (t_add(h, h2, 1, 1) for _a, h, h2 in ct[:k]) if v is not None), None)
    need(gate is not None and state is not None, "the compute step does not take the module's inputs")
    step = thumb(F, ct[k][0] + 4, 60)
    n = next((n for n, x in enumerate(step) if (t_far(*x) or "x")[0] == "bl"), None)
    need(n, "the compute step does not call the curve's function")
    # mov rX, r1 (the module's inputs), then add.w r1, rX, #own before the call: the inputs the curve's function takes
    keep = next((h >> 4 & 8 | h & 7 for _a, h, h2 in step[:n] if h2 is None and h & 0xFF78 == 0x4608), 1)
    own = next((v for v in (t_add(h, h2, keep, 1) for _a, h, h2 in step[:n]) if v is not None), None)
    need(own is not None, "the compute step does not hand its inputs to the curve's function")
    # a way round the call: b<c>, cbz / cbnz or b<c>.w before it
    tested = any(h & 0xF000 == 0xD000 or h & 0xF500 == 0xB100 or (h2 is not None and h & 0xF800 == 0xF000 and h2 & 0xD000 == 0x8000)
                 for _a, h, h2 in step[:n])
    need(len(st) >= 5 and st[0][1] & 0xFD07 == 0xB100, "curve_set is not the curve module's set function")
    if (t_far(*st[4]) or "x")[0] == "b":                # cbz; r1 = the kept inputs; b.w: nobody looks at an answer
        need(numbers(st[1:3])[0] == {1: state} and t_add(st[3][1], st[3][2], 1, 1) == gate + own, "curve_set does not fill the inputs the curve is computed from")
        need(not tested, "the compute step tests something, and the set function gives no answer")
        need("kept" not in cpb, "the body file names a kept place, but this body computes its curve at every picture")
        return None, []
    # cbz r0; push {r4, r6, r7, lr}; add r7, sp, #8; r4 = the module; add.w r1, r4, #inputs; bl; strb.w r0, [r4, #answer]; pop {r4, r6, r7, pc}
    need(len(st) == 9 and [x[1] for x in (st[1], st[2], st[8])] == [0xB5D0, 0xAF02, 0xBDD0] and numbers(st[3:5])[0] == {4: state}
         and st[7][1] == 0xF884 and st[7][2] >> 12 == 0 and (t_far(*st[6]) or "x")[0] == "bl", "curve_set is in neither of the two known forms")
    inputs, answer, helper = t_add(st[5][1], st[5][2], 4, 1), st[7][2] & 0xFFF, t_far(*st[6])[1]
    need(inputs == gate + own, "curve_set does not fill the inputs the curve is computed from")
    need(answer == gate and tested, "the compute step does not go by the set function's answer")
    need(code_shape(F, helper, 38) == CURVE_HELPER, "the set function's helper is not the known one")
    table = numbers(thumb(F, helper + 8, 8))[1][0]
    # the start-up just before the helper fills that table: the compare is the one function of the known form among those it takes
    pre = [x for a, push in ((0x52, 0xB5B0), (0x5A, 0xB5F0)) for x in [thumb(F, helper - a, a)] if x[0][1] == push and table in numbers(x)[1]]
    fill = [t_far(*x)[1] for x in (pre[0] if len(pre) == 1 else []) if (t_far(*x) or "x")[0] == "b"]
    need(fill, "the start-up of the curve's table")
    made = thumb(F, fill[0], 300)
    found = {v - 1: CURVE_COMPARE[c] for v in numbers(made)[1] if v & 1 and CP_BASE < v < CP_BASE + len(F.cp) - 460
             for c in CURVE_COMPARE if code_shape(F, v - 1, CURVE_COMPARE[c][0]) == c}
    need(len(found) == 1, "%d functions of the compare's known form in the curve's table (one wanted)" % len(found))
    (compare, (_len, scene)), = found.items()
    choice = [t_far(*x)[1] for x in made if (t_far(*x) or "x")[0] == "bl"][1]
    number = [t_far(*x)[1] for x in thumb(F, choice, 130) if (t_far(*x) or "x")[0] == "bl"][2]
    need(any(code_shape(F, number, v) == c for c, v in CURVE_NUMBER.items()), "the function that picks the table's number is not a known one")
    kept = state + inputs + 4 + scene
    need(cpb.get("kept") == kept, "this body computes its curve only after a change of its inputs: kept must be 0x%x" % kept)
    line = range(kept & ~63, (kept & ~63) + 64)
    need(cpb["save_form"] == "rows", "a kept place needs the save rows, which give the sizes")
    for j in range(cpb.get("save_n", SAVE_N)):
        _id, at, size = struct.unpack("<III", F.cpat(cpb["save_rows"] + 12 * j, 12))
        need(at + size <= line[0] or at > line[-1], "the kept place lies in save item %d" % j)
    need(all(a + len(v[0]) <= line[0] or a > line[-1] for a, v in spans.values()), "the kept place lies on one of the block's spans")
    # the compare's own read of it (ldr rX, [r1, #scene]): guarded with what stands around it
    read = [a for a, h, h2 in thumb(F, compare, 260) if h2 is None and h & 0xFFF8 == 0x6808 | (scene >> 2) << 6]
    need(len(read) == 1, "the compare's read of the kept number")
    return kept, [(s, F.cpat(s, 28), "the curve module's set function: it keeps the compare's answer"),
                  (compare, F.cpat(compare, 16), "the compare of the new inputs with the kept ones"),
                  (read[0], F.cpat(read[0], 16), "the compare's read of the kept scene number")]


# ---------------------------------------------------------------- the block

def consts_h(body, F, cb0, spans, guards, head, kept, mode):
    a, lo = body["appfw"], body["libobj"]
    C = [("F_MODE", a["mode"]), ("F_CMODE", a.get("cmode")), ("F_FILTER", a["filter"]), ("F_ASSERT", a.get("assert")), ("A_FILE", a.get("assert_file")),
         ("A_EXPR", a.get("assert_expr")), ("G_ROWS", a["g_rows"]), ("C_ROWS", a["c_rows"]), ("V_EDIT_PP", a["edit_pp"]),
         ("LIST_PP_OFF", a.get("list_pp_off")), ("APPFW_DLSYM", a["dlsym"]), ("LIBOBJ_INST", lo["inst"]), ("LIBOBJ_MKTEXT", lo["mktext"]),
         ("LIBOBJ_IMPL", lo["impl"])] + [(k, a["lr"].get(k)) for k in LR_KEYS]
    U = [("A_LINE", a.get("assert_line")), ("F_GAMMA_ID", a["gamma_id"]), ("F_COLOUR_ID", a["colour_id"]), ("G_NROWS", a["g_nrows"]),
         ("C_NROWS", a["c_nrows"]), ("G_CAP", a["g_cap"]), ("C_CAP", a["c_cap"]), ("G_KEY", a["g_key"]), ("C_KEY", a["c_key"]),
         ("ALIAS_G", a["alias"]["gamma"][0]), ("ALIAS_C", a["alias"]["colour"][0]), ("G_TITLE", a["g_title"]), ("G_HELP", a["g_help"]),
         ("C_TITLE", a["c_title"]), ("C_ALT_ID", a.get("c_alt_id")), ("C_ALT_TEXT", a.get("c_alt_text")), ("CFL_BASE", a["cfl_base"])]
    out = ["/* Written by pp.py for the %s %s from bodies/%s-%s.toml. Do not edit. */" % (body["model"], body["firmware"], body["model"],
                                                                                          body["firmware"]),
           "#define MAGIC 0x%08xu" % body["magic"]]
    out += ["#define %s 0x%xUL" % kv for kv in C if kv[1] is not None]
    out += ["#define %s 0x%xu" % kv for kv in U if kv[1] is not None]
    out += ['#define LABEL_G "%s"' % LABELS[0], '#define LABEL_C "%s"' % LABELS[1],
            "static const u32 CB0_OFF[11] = { %s };" % ", ".join("0x%x" % x for x in cb0),
            "static const u32 G_INST[7] = { %s };" % ", ".join("0x%08x" % w for w in struct.unpack_from("<7I", F.lib, lo["inst"])),
            "static const u32 G_MKTEXT[8] = { %s };" % ", ".join("0x%08x" % w for w in struct.unpack_from("<8I", F.lib, lo["mktext"]))]
    out += ['#define LABEL_G2 "%s"' % LABELS[2], '#define LABEL_C2 "%s"' % LABELS[3], "#define NALIAS %du" % NALIAS,
            "#define ALIAS_G2 %du" % a["alias"]["gamma"][1], "#define ALIAS_C2 %du" % a["alias"]["colour"][1]]
    ret = a["send"] + 16
    out += ['#define SEND_I%d "0x%08x"' % (k, head[k]) for k in range(4)]
    out += ['#define SEND_RET_LO "0x%x"' % (ret & 0xFFFF), '#define SEND_RET_HI "0x%x"' % (ret >> 16),
            "#define F_MODE_IN 0x%xUL" % mode["sub"], "#define F_OUTER 0x%xUL" % mode["outer"],
            *('#define GONE_I%d "0x%08x"' % (k, x) for k, x in enumerate(mode["head"])),
            '#define GONE_RET_LO "0x%x"' % (mode["gone"] + 16 & 0xFFFF), '#define GONE_RET_HI "0x%x"' % (mode["gone"] + 16 >> 16),
            "#define SEQ_GAMMA 0x%xu" % a["seq_gamma"], "#define SEQ_COLOUR 0x%xu" % a["seq_colour"],
            "#define CP_LO 0x%xUL" % CP_LO, "#define CP_HI 0x%xUL" % CP_HI, "#define NSPANS %du" % len(SP_ORDER), "#define NGUARDS %du" % len(guards)]
    out += ["#define %s %d" % (k, i) for i, k in enumerate(SP_ORDER)]
    pools, rows = [b"", b"", b""], []
    for k in SP_ORDER:
        at, v = spans[k]
        rows.append("{ 0x%x, %d, %d }" % (at, len(v[0]), len(pools[0])))
        for j in range(3):
            pools[j] += v[j]
    gp, grows = b"", []
    for at, b, _ in guards:
        grows.append("{ 0x%x, %d, %d }" % (at, len(b), len(gp)))
        gp += b
    arr = lambda nm, b: "static const u8 %s[%d] = { %s };" % (nm, len(b), ", ".join("0x%02x" % x for x in b))
    out += ["#define POOL_BYTES %du" % len(pools[0]), "static const struct cspan SPANS[%d] = { %s };" % (len(rows), ", ".join(rows)),
            "static const u8 NVAR[%d] = { %s };" % (len(SP_ORDER), ", ".join(str(NVAR[k]) for k in SP_ORDER)),
            arr("POOLS", pools[0] + pools[1] + pools[2]),
            "static const struct cguard GUARDS[%d] = { %s };" % (len(grows), ", ".join(grows)), arr("GPOOL", gp)]
    if kept is not None:
        out += ["#define KEPT 0x%xUL" % kept]
    out += ["#define HDR_WORD 0x%xu" % a["hdr_word"]]
    if "get_fail" in a:
        out += ["#define F_GET_FAIL 0x%xUL" % a["get_fail"]]
    if a.get("scr2_reg", 24) != 24:
        out += ['#define SCR2_REG "x%d"' % a["scr2_reg"]]
    if a.get("cflags_form", "rows") == "fixed":
        cf = a["helpers"]["cflags"]
        ret = cf + 16
        out += ['#define CFL_SONY_I%d "0x%08x"' % (k, x) for k, x in enumerate(free_head(F, cf, "the colour flags helper", CFL_AVOID))]
        out += ['#define CFL_RET_LO "0x%x"' % (ret & 0xFFFF), '#define CFL_RET_HI "0x%x"' % (ret >> 16)]
    need(all(len(x.encode("ascii")) < 32 and '"' not in x and "\\" not in x for x in LABELS), "a label")
    return "\n".join(out) + "\n"


def zig():
    return [os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang", "cc"]


def elf_text(b):
    """The .text section (at address 0) and the symbols of the linked block; refuses a data section or a relocation."""
    shoff, = struct.unpack_from("<Q", b, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", b, 0x3A)
    secs = [struct.unpack_from("<IIQQQQIIQQ", b, shoff + k * shentsize) for k in range(shnum)]
    names = secs[shstrndx]
    name = lambda s: b[names[4] + s[0]:b.index(b"\0", names[4] + s[0])].decode()
    by = {name(s): s for s in secs}
    bad = [n for n in by if n.startswith(".rela") or n in (".got", ".data", ".bss", ".dynamic")]
    need(not bad, "the block must have no data section or relocations: %s" % bad)
    t = by[".text"]
    need(t[3] == 0, "the block's text is not at address 0")
    text = b[t[4]:t[4] + t[5]]
    st, strs = by[".symtab"], secs[by[".symtab"][6]]
    sym = {}
    for k in range(st[5] // 24):
        st_name, _i, _o, _sh, value, _sz = struct.unpack_from("<IBBHQQ", b, st[4] + 24 * k)
        if st_name:
            sym[b[strs[4] + st_name:b.index(b"\0", strs[4] + st_name)].decode()] = value
    return text, sym


def compile_block(consts):
    """menu.c with this consts.h: (text bytes, {symbol: address})."""
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "menu.c").write_bytes((HERE / "menu.c").read_bytes())
        (td / "consts.h").write_bytes(consts.encode("ascii"))
        (td / "link.ld").write_text(LINK, encoding="ascii")
        obj, elf = td / "menu.o", td / "menu.elf"
        r = subprocess.run(zig() + CFLAGS + ["-c", str(td / "menu.c"), "-o", str(obj)], capture_output=True, text=True)
        need(r.returncode == 0, "the block does not compile:\n" + r.stderr[-2000:])
        r = subprocess.run(zig() + ["-target", "aarch64-linux-gnu", "-nostdlib", "-static", "-Wl,-T," + str(td / "link.ld"), str(obj), "-o", str(elf)],
                           capture_output=True, text=True)
        need(r.returncode == 0, "the block does not link:\n" + r.stderr[-2000:])
        return elf_text(elf.read_bytes())


def block_image(body, F, code, sym):
    a = body["appfw"]
    ng = a["g_nrows"]
    img = bytearray(code)
    img += bytes((-len(img)) % 0x10)
    need(struct.unpack_from("<II", img, 0) == (body["magic"], 1) and img[8:24] == bytes(16) and img[G_OFF:G_OFF + 12 * ng] == bytes(12 * ng),
         "the header is not first")
    ent = [sym["pp_t_" + n] for n in FUNCS + ("send", "mode")]
    need(all(e % 4 == 0 and G_OFF + 12 * ng <= e < G_OFF + 4096 for e in ent), "an entry is out of the jumps' reach")
    struct.pack_into("<10I", img, 24, *ent)
    img[G_OFF:G_OFF + 12 * ng] = F.at(a["g_rows"], 12 * ng)
    for k in range(0, len(code) - 3, 4):                # every bl stays inside the block
        x = struct.unpack_from("<I", code, k)[0]
        if x >> 26 == 0x25:
            i = x & 0x3FFFFFF
            t = k + 4 * (i - (1 << 26) if i & (1 << 25) else i)
            need(0 <= t < len(code), "a bl out of the block at +0x%x" % k)
    return bytes(img), ent


def jump(slot, f, e):
    """adrp x16, slot page; ldr x16, [x16, #slot & 0xfff]; add x16, x16, #(e - G_OFF); br x16 (at Sony's function f)."""
    pages = ((slot & ~0xFFF) - (f & ~0xFFF)) >> 12
    imm = pages & 0x1FFFFF
    adrp = 0x90000000 | ((imm & 3) << 29) | ((imm >> 2) << 5) | 16
    ldr = 0xF9400000 | (((slot & 0xFFF) // 8) << 10) | (16 << 5) | 16
    d = e - G_OFF
    need(0 < d < 4096, "an entry is out of the jump's reach")
    add = 0x91000000 | (d << 10) | (16 << 5) | 16
    return struct.pack("<4I", adrp, ldr, add, 0xD61F0200)


def headers(body, F, image, ent, relocated, mode):
    """The two modules as the loader's converter takes them (pb2mod.module): the block with the gamma rows' slot, then the jumps."""
    a = body["appfw"]
    h = a["helpers"]
    ng, nc = a["g_nrows"], a["c_nrows"]
    g = lambda va, n: {"off": va, "kind": 0, "stock": F.at(va, n), "changed": F.at(va, n)}
    rows = lambda base, n: [g(base + o, min(16, n - o)) for o in range(0, n, 16)]
    places = [h[n] for n in FUNCS] + [a["send"], mode["gone"]]
    blk = {"lib": "appFw.so", "s0": [g(0, 16)] + [g(f + 16, 16) for f in places], "ds": rows(a["g_rows"], 12 * ng), "trees": [],
           "block": image, "ptr": [{"va": a["slot_g"], "old": a["g_rows"], "new": G_OFF}]}
    sites = [a["lr"][k] - 4 for k in LR_KEYS if k in a["lr"]] + [a["preview_lr"] - 4] + [s for s, _ in a["profile_calls"]] + [a["send_caller"]]
    extra = [g(a["get_fail"], 16)] if "get_fail" in a else []
    guards = sorted([g(s, 4) for s in sites] + [g(a["send"] + a["send_guard"][0], a["send_guard"][1])] + extra, key=lambda x: x["off"])
    writes = []
    for f, e in zip(places, ent):
        need(not relocated & set(range(f, f + 16)), "a jump on a relocation at 0x%x" % f)
        writes.append({"off": f, "kind": 1, "stock": F.at(f, 16), "changed": jump(a["slot_g"], f, e)})
    for x in blk["s0"] + blk["ds"] + guards:
        need(not relocated & set(range(x["off"], x["off"] + len(x["stock"]))), "a guard is relocated: 0x%x" % x["off"])
    hook = {"lib": "appFw.so", "s0": [g(0, 16)] + guards + writes, "ds": rows(a["g_rows"], 12 * ng) + rows(a["c_rows"], 12 * nc),
            "trees": [], "block": None, "ptr": []}
    return blk, hook


def make(body, F):
    """(consts.h, block image, entries, the two headers)."""
    _g, _c, cb0, relocated = checks(body, F)
    head = checks_send(body, F)
    mode = mode_end(F, relocs(F.app)[1])
    spans, guards = cp_spans(body, F)
    kept, more = curve_module(body, F, spans)
    text = consts_h(body, F, cb0, spans, guards + more, head, kept, mode)
    code, sym = compile_block(text)
    image, ent = block_image(body, F, code, sym)
    blk, hook = headers(body, F, image, ent, relocated, mode)
    return text, image, ent, blk, hook


def build(body_path, firmware):
    """The feature's inputs (catalogue/tools/records.py) for one body: the block module, then the jumps module through its slot."""
    import import_design
    import pb2mod
    import records
    body = load_body(body_path)
    F = Files(body, firmware)
    _text, image, _ent, blk, hook = make(body, F)
    d = body["design"]
    mods = [pb2mod.module(blk, d["block"], "code"), pb2mod.module(hook, d["hook"], "code", needs=(body["appfw"]["slot_g"], G_OFF))]
    modules, allocs = import_design.convert({"targets": [{"modules": mods}]}, records.Stock(F.app))
    inputs = {"design": d["hook"], "design_build": body.get("design_build"),
              "from": "catalogue/features/log-gamut-rows/src/pp.py: menu.c with %s and the body's own tables" % Path(body_path).name,
              "core_api_min": 1, "allocs": allocs, "modules": modules, "note": body.get("note", "")}
    records.check_inputs(inputs)
    return inputs, "%s %s: block %d B, %d + %d records" % (body["model"], body["firmware"], len(image), len(modules[0]["ops"]), len(modules[1]["ops"]))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pp.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("consts", "build"):
        p = sub.add_parser(name)
        p.add_argument("body")
        p.add_argument("--firmware", required=True, help="the body's extracted update (the folder that holds 0700_part_image)")
        p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "consts":
            body = load_body(a.body)
            F = Files(body, a.firmware)
            text, image, *_ = make(body, F)
            catalib.write_text(a.out, text)
            print("%s: consts.h of the %s %s (block %d B)" % (a.out, body["model"], body["firmware"], len(image)))
        else:
            inputs, report = build(a.body, a.firmware)
            catalib.write_text(a.out, catalib.dumps(inputs))
            print(report)
            print("%s: %d module(s), %d record(s)" % (a.out, len(inputs["modules"]), sum(len(m["ops"]) for m in inputs["modules"])))
    except Refused as e:
        print("refused: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
