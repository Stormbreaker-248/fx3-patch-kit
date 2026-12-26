# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Stormbreaker-248 (contributor; see NOTICE)

"""battery_screens.py: a third-party battery's percentage on every screen (variant pct_3_screens of ../recipe.py: FX3, FX3A, FX30).

    python catalogue/features/third-party-battery-pct/src/battery_screens.py inputs MODEL/FIRMWARE --firmware DIR --design NAME --out FILE
    python catalogue/features/third-party-battery-pct/src/battery_screens.py block

`inputs` finds every place in the camera's own appFw.so, builds the block (battery.c) and writes the inputs for the recipe's `build
--inputs`. `block` builds the block again and says whether the catalogue's files hold the same bytes. Both need zig cc (the ziglang
package, version 0.13.0; AL_ZIG_PYTHON names another Python that has it). The recipe itself needs neither: it takes the block from the
inputs, and refuses it when battery.c is no longer the source it was built from.

HOW A PLACE IS FOUND. No address is taken on trust. Sony's routines that this feature calls, replaces, imitates or must leave alone
(CODE below) are recognised by their own code: a piece of it that holds no address finds the candidates, then the whole routine, with
the addresses in it blanked (plain()), must have the SHA-256 it has on the FX3 7.02, where it was read and run in an emulator. Exactly
one place in the file may fit. Every address the feature uses is then read out of those routines and out of the file's own pointers
(its relocations). One changed instruction in any of them, and the recipe refuses the file.
"""

import argparse
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools"))
import catalib  # noqa: E402
from catalib import Elf, Refused, a64_adrp, a64_bl  # noqa: E402

FEATURE = "third-party-battery-pct"
VARIANT = "pct_3_screens"
SOURCE = HERE / "battery.c"
MAGIC = 0x54415042                                   # "BPAT", with the version 1 after it
AT = ["make_picture", "make_battery", "place", "update", "draw_picture", "draw_number", "no_number", "pictures",
      "percent", "foreign", "slots"]                  # the block's table of places, in battery.c's order
HEADER = 16 + 4 * len(AT)
MOST = 4096                                          # the block with everything in it

# {name: (bytes, a piece of it without an address: where, what, SHA-256 of the whole with its addresses blanked)}; the address in the
# comment is the FX3 7.02's
CODE = {
    # 0x15f6cb0  start-up: the types a part of a screen can have, each with its number
    "type_list": (3416, 3400, "010000f9210f8052010800b9c0035fd6",
        "54d8bb4b11dc401b78adb40f5dc3fd38a01033e53e42cb497302289b4a1c2177"),
    # 0x15e8dd8  start-up: where a battery display and its parts stand, for each of its five sizes
    "places": (372, 4, "a201801221008012e309805284048052",
        "d4ff46112e8155715a2cbcbbe1fd33e10ba528d7ddb247492f1b2fb88a408c18"),
    # 0x172641c  makes the parts of a screen from its rows
    "build_screen": (1896, 0, "fd7bb3a9fd030091fb7305a9fc0300aa",
        "8da5afdce33ad0b3c8a6bca94cadb9c61bf8443ab49285a99f6c6645f9f600a9"),
    # 0x1731050  brings every part of a screen up to date
    "refresh_screen": (612, 8, "f35301a9f30300aaf96b04a9201c0053",
        "5c48c20cef9f844de53df443cb8ef562f4f36ce53785ae2c169a9a5de9bc891b"),
    # 0x172f4e0  makes a plain picture
    "make_picture": (404, 64, "600240b901ecbf1200600c111f00016b",
        "526d69f0ffceb2e988a1ebea90dba1dc321388f50cbd3d2be7b534b6d2663d93"),
    # 0x1727200  makes a battery display
    "make_battery": (324, 64, "600240b902e4825201ecbf120000020b",
        "c204a63e5a9d2d015edb6f7f66067bfe02d9c867e54afe177b176f1812235821"),
    # 0x1734604  the battery display: place, constructor, its pictures, its number, update
    "battery": (1464, 56, "00e041b9c0035fd6c0035fd6fd7bbba9",
        "e51b21946bfec3afa73485a90d60217483ec3fb5b04b156769416185d6ad8fb9"),
    # 0x1746648  a plain picture's update, which the block's own displays follow
    "picture_update": (1124, 0, "fd7bb9a9fd03009101904739f35301a9",
        "34b8d0cf6d2ee695ab7f822343d9355e1d257332844c45f08890373279dd4157"),
    # 0x26c2f0c  which battery picture a header line shows
    "header_picture": (348, 0, "fd7bb6a9020c80d2fd030091f55b02a9",
        "85e68694067bd5bd0c25cbdbe5cf83ae841fc40d58f1b5bb48ffb0b9aa719b07"),
    # 0x26c3138  the percentage as text beside a plain battery picture
    "text_number": (100, 4, "203000b9600040b91f08007181020054",
        "f8cfeb19e18d218c444f3046087d78c1b29f67a2df659bba64fa7d44005cc352"),
    # 0x26c32f8  what a battery display shows of the battery in use
    "using": (704, 8, "600040b9f35301a9f30301aaf55b02a9",
        "f454222fab81029d8ffe89bd598bbefd9d1fde331bd11207779a143287045a1f"),
    # 0x26c35b8  what a battery display shows of the other battery (a grip's)
    "sub": (524, 20, "f55b02a9f40303aaf76303a9203c00b9",
        "dac7b39ba6f89f83a7cf2cbaf1b225957a068a7a4a7436572e6090932df8035e"),
    # 0x2179368  what the camera knows of the battery in use, for the screens
    "fill": (248, 208, "010040b961d204b8001040b860e204b8",
        "c5e4d1a48fb29555c1e1554701d6aaf92b28cb09ee101111c4f0a72475e6ca2a"),
    # 0x1d29638  Sony's battery caution while the camera is on, for each of two batteries
    "caution_1": (232, 44, "000040396001003560788052a3c30091",
        "91f277817d94a86884381890ded4a0249c2a2303ce32f04b92e014ed030d3df0"),
    # 0x2324f04  the same, when the camera starts
    "caution_2": (84, 32, "16004039a09f40b91600162ae00313aa",
        "59e533c676b6d2ed5aa697cad6987fa459abfb1111ca4f0fb9621464a802d0fa"),
    # 0x2325364  the same, in another state at the start
    "caution_3": (76, 52, "da000034df0600716278805241ddff54",
        "1ef25ff9b4f233db3b6d703c073156ef1648db0437d801425e1b8a014c12087e"),
}


def need(ok, msg):
    if not ok:
        raise Refused(msg)


# ---------------------------------------------------------------- reading the camera's file

class File(Elf):
    """appFw.so with its pointers: `points` says where each pointer in its data leads (R_AARCH64_RELATIVE relocations)."""

    def __init__(self, data):
        super().__init__(data)
        need(self.first_is_flat, "appFw.so: its first loaded segment is not at file offset 0, address 0")
        dyn = next(p for p in self.ph if p[0] == 2)
        self.tags = {}
        for tag, val in struct.iter_unpack("<qQ", data[dyn[2]:dyn[2] + dyn[5]]):
            if tag == 0:
                break
            self.tags.setdefault(tag, val)
        base = self.off(self.tags[7])
        self.points = {at: to for at, kind, to in struct.iter_unpack("<QQq", data[base:base + self.tags[8]]) if kind == 0x403}

    def text(self, va):
        o = self.off(va)
        return self.d[o:self.d.index(b"\0", o)].decode("ascii", "replace")


def signed(v, bits):
    return v - (1 << bits) if v >> (bits - 1) & 1 else v


def written(w):
    """The registers an instruction writes (as far as plain() needs to know it)."""
    if w & 0x1C000000 == 0x14000000:                                       # branches and system instructions
        return ()
    if w & 0x3A000000 == 0x28000000:                                       # pairs: a load writes both
        return (w & 31, w >> 10 & 31) if w >> 22 & 1 else ()
    if w & 0x0A000000 == 0x08000000 and w & 0x3B000000 != 0x18000000:      # single loads and stores: a store writes none
        return (w & 31,) if w >> 22 & 3 and not w >> 26 & 1 else ()
    return (w & 31,)


def plain(f, lo, n):
    """`n` bytes of code at `lo` with every address in it blanked: a call or jump out of the piece, a page address (adrp), and the rest of
    an address (the immediate of an add, a load or a store on a register that holds a page address)."""
    out, page = bytearray(), set()
    for pc in range(lo, lo + n, 4):
        w = keep = f.u32(pc)
        if w & 0x9F000000 == 0x90000000:                                   # adrp
            keep = w & 0x9F00001F
        elif w & 0x7C000000 == 0x14000000:                                 # b, bl
            if not lo <= pc + (signed(w & 0x3FFFFFF, 26) << 2) < lo + n:
                keep = w & 0xFC000000
        elif w >> 5 & 31 in page and (w & 0xFF800000 == 0x91000000 or w & 0x3B000000 == 0x39000000):
            keep = w & ~(0xFFF << 10)
        page.difference_update(written(w))
        if w & 0x9F000000 == 0x90000000:
            page.add(w & 31)
        out += struct.pack("<I", keep)
    return bytes(out)


def routine(f, name, table=CODE):
    """Where Sony's routine `name` is: the one place in the program whose code, with its addresses blanked, is the routine's."""
    n, at, piece, want = table[name]
    piece, found, k = bytes.fromhex(piece), [], -1
    while (k := f.d.find(piece, k + 1, f.seg0_end)) >= 0:
        lo = k - at
        if not lo & 3 and 0 <= lo and lo + n <= f.seg0_end and hashlib.sha256(plain(f, lo, n)).hexdigest() == want:
            found.append(lo)
    need(len(found) == 1, "appFw.so: Sony's routine %r is %s: this feature was made for another program" %
         (name, "not there as it was read on the FX3" if not found else "there %d times" % len(found)))
    return found[0]


def named(f, pc, lo):
    """The address an add or a load at `pc` names, with the page address its register was given after `lo`."""
    w = f.u32(pc)
    add, load = w & 0xFFC00000 == 0x91000000, w & 0xFFC00000 == 0xF9400000
    need(add or load, "no address is named at %#x" % pc)
    for k in range(pc - 4, lo - 4, -4):
        page = a64_adrp(f.u32(k), k)
        if page and page[0] == w >> 5 & 31:
            return page[1] + ((w >> 10 & 0xFFF) << (3 if load else 0))
    raise Refused("no page address for the instruction at %#x" % pc)


def pointed(f, pc, lo):
    """Where the pointer leads that the load at `pc` takes (a cell of the program's global offset table)."""
    to = f.points.get(named(f, pc, lo))
    need(to is not None, "the load at %#x takes no pointer of the file" % pc)
    return to


def called(f, pc):
    to = a64_bl(f.u32(pc), pc)
    need(to is not None and 0 <= to < f.seg0_end, "no call at %#x" % pc)
    return to


def type_list(f):
    """{name: (address, number)} of the types a part of a screen can have. Sony's start-up code writes them: each type's name, and its
    number, which picks the function that makes the part."""
    lo, out, reg = routine(f, "type_list"), {}, {}
    for pc in range(lo, lo + CODE["type_list"][0] - 4, 4):
        w = f.u32(pc)
        d, s, imm = w & 31, w >> 5 & 31, w >> 10 & 0xFFF
        if w & 0x9F000000 == 0x90000000:                                   # adrp
            reg[d] = a64_adrp(w, pc)[1]
        elif w & 0xFFC00000 == 0x91000000:                                 # add
            reg[d] = reg[s] + imm
        elif w & 0xFFC00000 == 0xF9400000:                                 # ldr, from the global offset table
            reg[d] = f.points.get(reg[s] + imm * 8)
        elif w & 0xFFE00000 == 0x52800000:                                 # mov
            reg[d] = w >> 5 & 0xFFFF
        elif w & 0xFFC00000 == 0xF9000000:                                 # str: the name
            out.setdefault(reg[s] + imm * 8, {})["name"] = f.text(reg[d])
        elif w & 0xFFC00000 == 0xB9000000:                                 # str: the number, 8 bytes on
            out.setdefault(reg[s] + imm * 4 - 8, {})["number"] = 0 if d == 31 else reg[d]
        else:
            raise Refused("an instruction at %#x that the list of types does not have" % pc)
    return {t["name"]: (at, t["number"]) for at, t in out.items()}


def item(f, accessor):
    """The address of the value one of Sony's small functions names: it is nothing but that address."""
    page = a64_adrp(f.u32(accessor), accessor)
    w = [f.u32(accessor + 4 * k) for k in range(1, 5)]
    need(page and page[0] == 0 and [x & 0xFFC003FF for x in w[:3]] == [0x91000000, 0x91400000, 0x91000000] and w[3] == 0xD65F03C0,
         "%#x is not one of Sony's functions that name a value" % accessor)
    at = page[1] + (w[0] >> 10 & 0xFFF) + ((w[1] >> 10 & 0xFFF) << 12) + (w[2] >> 10 & 0xFFF)
    last = f.loads[-1]
    need(last[3] + last[5] <= at < last[3] + last[6], "the value at %#x is not in the program's own memory" % at)
    return at


# the header lines of playback, the menus and other screens show their battery as a plain picture, in one of these places (x, y, w, h)
PLACES = ((590, 1, 49, 32), (590, 10, 49, 32), (575, 10, 65, 32), (576, 10, 64, 32))


def header_rows(f, picture_type, pictures):
    """How many screens have their battery as a plain picture in one of PLACES. Refuses when anything else stands there: every such row must
    start with one of Sony's own battery pictures."""
    known, rows = {f.u32(pictures + 4 * k) for k in range(60)} - {0xFFFFFFFF}, 0
    lo, hi = f.loads[1][3], f.loads[1][3] + f.loads[1][5]
    for at, to in f.points.items():
        if to != picture_type or at + 0x10 not in f.points or not lo <= at < hi - 0x58:     # a row: its type, its number, its name, ...
            continue
        if struct.unpack("<4i", f.at(at + 0x20, 16)) in PLACES:
            need(f.u32(at + 0x34) in known, "the row %r at %#x stands where a battery stands and is none" % (f.text(f.points[at + 0x10]), at))
            rows += 1
    need(rows, "no screen has a battery as a plain picture")
    return rows


def find(data):
    """Every place of the feature in this appFw.so: the inputs of variant pct_3_screens, without `design` and `block`."""
    f = File(data)
    at = {name: routine(f, name) for name in CODE}
    own, words = at["battery"], [at["using"] + 0x94, at["sub"] + 0x70, at["text_number"] + 0x28]
    p = {"make_picture": at["make_picture"], "make_battery": at["make_battery"], "place": own + 0x44, "update": own + 0x560,
         "draw_picture": own + 0x1B4, "draw_number": own + 0x2DC}
    # the functions that make a screen's parts, by the number of the part's type
    types = type_list(f)
    makers = named(f, at["build_screen"] + 0x250, at["build_screen"])
    need({"icon", "battery"} <= set(types) and types["icon"][1] == 0, "the types of a plain picture and a battery display")
    need(f.points.get(makers) == p["make_picture"] and f.points.get(makers + 8 * types["battery"][1]) == p["make_battery"],
         "the table at %#x does not lead to the functions that make a plain picture and a battery display" % makers)
    # the battery display's table of functions, as its own constructor sets it
    does = pointed(f, own + 0x120, own) + 0x10
    need(f.points.get(does + 0x148) == p["place"] and f.points.get(does + 0x150) == p["update"], "the battery display's functions")
    p["no_number"] = called(f, at["sub"] + 0x78)             # nothing but a number for each camera, looked up by this camera's own
    form = [f.u32(p["no_number"] + 4 * k) & mask for k, mask in enumerate((0x9F00001F, 0xFFC003FF, 0x9F00001F, 0xFFC003FF, ~0, ~0))]
    need(form == [0x90000000, 0xB9800001, 0x90000000, 0x91000000, 0xB8617800, 0xD65F03C0], "the question whether this camera shows a percentage")
    p["pictures"] = pointed(f, own + 0x4E8, own)
    # the header's pictures (12 pairs, small and large; first with the plug) are the battery display's own, level by level
    heads = at["header_picture"]
    header = named(f, heads + 0x20, heads)
    small, large = ([f.u32(header + 8 * k + 4 * c) for k in range(12)] for c in (0, 1))
    table = [f.u32(p["pictures"] + 4 * k) for k in range(24)]
    need(large == table[6:12] + table[:6] and small == table[18:24] + table[12:18], "the header's battery pictures are not the battery display's")
    p.update({name: item(f, called(f, at["fill"] + o)) for name, o in (("percent", 0x24), ("foreign", 0x60), ("slots", 0xC0))})
    # Sony's battery caution: four bytes read where it asks whether it still has to warn; read here only to be sure that no record touches them
    caution = [at["caution_1"] + 0x2C, at["caution_1"] + 0xA0, at["caution_2"] + 0x20, at["caution_3"] + 0x1C]
    asked = {called(f, va - 4) for va in caution}
    need(len(asked) == 1 and all(f.u32(va) & 0xFFFFFFE0 == 0x39400000 for va in caution), "Sony's battery caution is not as it was read")
    return {
        "pct_sites": [hex(va) for va in words],
        "hooks": {"update": hex(does + 0x150), "make_picture": hex(makers)},
        "at": {name: hex(p[name]) for name in AT},
        "caution_left_alone": [hex(va) for va in caution],
        "header_screens": header_rows(f, types["icon"][0], p["pictures"]),
    }


# ---------------------------------------------------------------- for the recipe

KEYS = ["design", "variant", "pct_sites", "hooks", "at", "caution_left_alone", "header_screens", "block"]


def number(v, what):
    need(isinstance(v, str) and re.fullmatch(r"0x(0|[1-9a-f][0-9a-f]*)", v), "%s must be a 0x... number in lower case" % what)
    return int(v, 16)


def source_id():
    return hashlib.sha256(SOURCE.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def check_shape(i):
    """The inputs' shape, without the camera's file: ({name: address}, the block's bytes with an empty header, its two entries)."""
    need(list(i) == KEYS, "inputs: keys must be exactly %s, in that order" % ", ".join(KEYS))
    need(list(i["hooks"]) == ["update", "make_picture"] and list(i["at"]) == AT and len(i["caution_left_alone"]) == 4, "inputs: hooks, at, caution")
    b = i["block"]
    need(list(b) == ["source", "update", "make_picture", "code"], "inputs.block: source, update, make_picture, code")
    need(b["source"] == source_id(), "src/battery.c is not the source the block was built from: build it again (src/battery_screens.py)")
    code = bytes.fromhex(b["code"])
    need(HEADER < len(code) <= MOST and not len(code) % 16 and struct.unpack_from("<II", code) == (MAGIC, 1) and not any(code[8:HEADER]),
         "inputs.block.code: the block starts with its header, and the header's places are empty")
    entries = {k: number(b[k], "inputs.block.%s" % k) for k in ("update", "make_picture")}
    need(all(HEADER <= v < len(code) and not v & 3 for v in entries.values()), "inputs.block: an entry outside the code")
    return {k: number(v, "inputs.at.%s" % k) for k, v in i["at"].items()}, code, entries


GUARDED = {"make_picture": 16, "make_battery": 16, "place": 16, "update": 16, "draw_picture": 16, "draw_number": 16, "no_number": 24,
           "pictures": 96}                            # bytes of Sony's the loader looks at before anything is written: what the block calls and reads


def spans(i):
    """[(address, bytes, what)] of every place in appFw.so the variant's own records look at or write."""
    at, _code, _e = check_shape(i)
    out = [(at[k], n, k) for k, n in GUARDED.items()]
    return out + [(number(v, "inputs.hooks.%s" % k), 8, "hook " + k) for k, v in i["hooks"].items()]


def verify(i, data):
    """Every place in the inputs against what find() reads out of the camera's own file; and no record near Sony's battery caution."""
    check_shape(i)
    got = find(data["appFw.so"])
    for k, v in got.items():
        need(i[k] == v, "inputs.%s: the camera's own file says %s, not %s" % (k, json.dumps(v), json.dumps(i[k])))
    for va in (int(x, 16) for x in i["caution_left_alone"]):
        for lo, n, what in spans(i) + [(int(x, 16), 4, "a word") for x in i["pct_sites"]]:
            need(lo + n <= va - 4 or va + 4 <= lo, "%s (%#x) is in Sony's battery caution" % (what, lo))


def records(i, read):
    """(guards, writes, hooks) of the block: alext/1 records."""
    at, code, entries = check_shape(i)
    image = code[:16] + struct.pack("<%dI" % len(AT), *at.values()) + code[HEADER:]
    app = lambda op, va: {"op": op, "space": "app", "file": "appFw.so", "addr": hex(va)}
    own = lambda op, off: {"op": op, "space": "app", "alloc": "code", "addr": hex(off)}
    to = lambda va: {"file": "appFw.so", "off": hex(va)}
    guards = [{**app("guard", at[k]), "bytes": read("appFw.so", at[k], n).hex()} for k, n in GUARDED.items()]
    writes = [{**own("write", lo), "old": bytes(hi - lo).hex(), "new": image[lo:hi].hex()} for lo, hi in ((0, 8), (16, len(image)))]
    writes.append({**own("ptr", 8), "old": {"off": "0x0"}, "new": to(0)})
    # last, and in this order: a battery display made in a picture's place must find the changed update
    hooks = [{**app("ptr", int(i["hooks"][k], 16)), "old": to(at[k]), "new": {"alloc": "code", "off": hex(entries[k])}}
             for k in ("update", "make_picture")]
    return guards, writes, hooks


def target_extra(i):
    _at, code, _e = check_shape(i)
    return {"core_api_min": 1, "allocs": [{"name": "code", "slot": "code", "bytes": len(code), "align": 64}]}


# ---------------------------------------------------------------- building the block

CFLAGS = ["-target", "aarch64-linux-gnu", "-Oz", "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-fPIE", "-fno-plt", "-ffixed-x18",
          "-mgeneral-regs-only", "-fno-asynchronous-unwind-tables", "-ffunction-sections", "-Wall", "-Wextra", "-Werror"]
LINK = """ENTRY(bp_update)
SECTIONS { . = 0; .text : { *(.text.0hdr) *(.text*) *(.rodata*) }
  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) } }
"""


def compile_block():
    """battery.c as the inputs hold it: {source, update, make_picture, code}."""
    zig = [os.environ.get("AL_ZIG_PYTHON", sys.executable), "-m", "ziglang", "cc"]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "battery.c").write_bytes(SOURCE.read_bytes().replace(b"\r\n", b"\n"))
        (td / "link.ld").write_text(LINK, encoding="ascii", newline="\n")
        for cmd in (CFLAGS + ["-c", "battery.c", "-o", "battery.o"],
                    ["-target", "aarch64-linux-gnu", "-nostdlib", "-static", "-Wl,-T,link.ld", "battery.o", "-o", "battery.elf"]):
            r = subprocess.run(zig + cmd, cwd=td, capture_output=True, text=True)
            need(r.returncode == 0, "the block does not build:\n" + r.stderr[-2000:])
        elf = (td / "battery.elf").read_bytes()
    shoff, = struct.unpack_from("<Q", elf, 0x28)
    size, count, names = struct.unpack_from("<HHH", elf, 0x3A)
    sections = [struct.unpack_from("<IIQQQQIIQQ", elf, shoff + k * size) for k in range(count)]
    text_at = lambda table, o: elf[table[4] + o:elf.index(b"\0", table[4] + o)].decode()
    by = {text_at(sections[names], s[0]): s for s in sections}
    bad = [n for n in by if n.startswith(".rela") or n in (".got", ".data", ".bss", ".dynamic")]
    need(not bad and by[".text"][3] == 0, "the block must be code at address 0, without data or relocations: %s" % bad)
    code = elf[by[".text"][4]:by[".text"][4] + by[".text"][5]]
    symbols = by[".symtab"]
    at = {}
    for k in range(symbols[5] // 24):
        name, _i, _o, _s, value, _n = struct.unpack_from("<IBBHQQ", elf, symbols[4] + 24 * k)
        at[text_at(sections[symbols[6]], name)] = value
    code += bytes(-len(code) % 16)
    return {"source": source_id(), "update": hex(at["bp_update"]), "make_picture": hex(at["bp_icon"]), "code": code.hex()}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("inputs", help="find every place, build the block and write the recipe's inputs")
    a.add_argument("camera", help="MODEL/FIRMWARE, e.g. ILME-FX3/7.02")
    a.add_argument("--firmware", required=True, help="the extracted firmware update of this camera")
    a.add_argument("--design", required=True, help="the design's name: 1 to 23 of a-z 0-9 _")
    a.add_argument("--out", required=True)
    sub.add_parser("block", help="build the block again and compare it with the catalogue's files")
    o = ap.parse_args()
    try:
        block = compile_block()
        if o.cmd == "inputs":
            fw = catalib.load_toml(catalib.version_dir(o.camera) / "firmware.toml")
            found = find(catalib.read_files(fw, ["appFw.so"], o.firmware)["appFw.so"])
            catalib.write_text(o.out, catalib.dumps({"design": o.design, "variant": VARIANT, **found, "block": block}))
            print("%s: every place found; %d screens with a plain battery picture; the block is %d bytes" % (
                o.camera, found["header_screens"], len(block["code"]) // 2))
            return 0
        bad = 0
        for vd in catalib.version_dirs():
            path = vd / (FEATURE + ".json")
            i = catalib.load_json(path)["inputs"] if path.is_file() else {}
            if i.get("variant") == VARIANT:
                same = i["block"] == block
                bad += not same
                print("%s: %s" % (catalib.rel(path), "the same block" if same else "ANOTHER block than battery.c gives here"))
        return 1 if bad else 0
    except Refused as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
