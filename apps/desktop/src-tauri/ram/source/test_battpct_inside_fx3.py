#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work: the FX3 kit's own library
# emulator (tests/test_battpct_fx3.py by Maximapple) runs the libraries here.
"""Runs the real libraries on the real appFw.so, then Sony's own battery code from the patched memory (Unicorn).

    test_battpct_inside_fx3.py <appFw.so> <folder of the FX3 kit> [part]   needs unicorn, pyelftools, pytest

The parts do not depend on each other and can run at the same time: libraries, patches, refusals, display0, display1 (without and with the
cable), beside, font, screens, playback. Without a part all of them run.

Not covered: libObj.so draws no text here, so how the number looks is only seen on a camera.
"""
import importlib.util
import itertools
import struct
import sys
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_MODE_ARM, Uc
from unicorn.arm64_const import (UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_S0, UC_ARM64_REG_S1, UC_ARM64_REG_SP, UC_ARM64_REG_X0, UC_ARM64_REG_X1,
                                 UC_ARM64_REG_X2, UC_ARM64_REG_X3, UC_ARM64_REG_X19, UC_ARM64_REG_X20, UC_ARM64_REG_X23, UC_ARM64_REG_X24,
                                 UC_ARM64_REG_X21, UC_ARM64_REG_X25, UC_ARM64_REG_X27, UC_ARM64_REG_X28, UC_ARM64_REG_X29)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_battpct_beside_fx3 as beside  # noqa: E402
import build_battpct_gallery_fx3 as gallery  # noqa: E402
import build_battpct_inside_fx3 as design  # noqa: E402

APPFW, KIT = Path(sys.argv[1]), Path(sys.argv[2])
PARTS = ("libraries", "patches", "refusals", "display0", "display1", "beside", "font", "screens", "playback")
PART = sys.argv[3:] or PARTS
assert set(PART) <= set(PARTS), PARTS
spec = importlib.util.spec_from_file_location("kit_test", KIT / "tests/test_battpct_fx3.py")
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
LIBS = HERE.parent / "ILME-FX3/7.02"
STOCK = APPFW.read_bytes()
SEG0 = STOCK[:0x3D10000]
GUARDS, SITES = design.entries(STOCK)
G_GUARDS, G_SITES = gallery.entries(STOCK)
O_GUARDS, O_SITES = beside.entries(STOCK)


def lib(name, mem):
    return kit._emulate_pb_elf(LIBS / f"libJit_fx3_{name}.so", mem)


# ---- the libraries -------------------------------------------------------------------------------------------------------
text = design.header(STOCK)
assert text == (HERE / "expected_pb_battpct_inside_fx3_v4.h").read_text(encoding="utf8")

assert gallery.header(STOCK) == (HERE / "expected_pb_battpct_gallery_fx3_v1.h").read_text(encoding="utf8")
assert beside.header(STOCK) == (HERE / "expected_pb_battpct_beside_fx3_v1.h").read_text(encoding="utf8")


def changed(base, sites):
    out = bytearray(base)
    for off, old, new, _ in sites:
        assert len(old) == len(new) and base[off:off + len(old)] == old
        out[off:off + len(new)] = new
    return bytes(out)


KITS = changed(SEG0, [(int(x["file_off"], 16), bytes.fromhex(x["old"]), bytes.fromhex(x["new"]), "")
                    for x in kit.json.loads(kit.DESIGN_PATH.read_text(encoding="utf8"))["patches"]])
V1 = changed(KITS, G_SITES)  # what both patches have: the kit's design and the gallery's
BOTH = changed(V1, SITES)  # Custom Style
OEM = changed(V1, O_SITES)  # OEM Style


def libraries():
    mem = bytearray(SEG0)
    done, put = "DONE: every site holds the target bytes (apply)", "DONE: every site holds the target bytes (put back)"
    for c in "goi":
        assert "verdict: READY" in lib(c + "36", mem) and mem == SEG0
    # In the app's order: OEM Style's two designs, then the look. Each writes its places and no other.
    for c, want in (("j", KITS), ("g", V1), ("i", BOTH)):
        assert "verdict: READY" in lib(c + "36", mem) and done in lib(c + "37", mem) and mem == want
    # Each still sees its own places as they must be, with the others there.
    for c in "jgi":
        assert "verdict: APPLIED" in lib(c + "36", mem) and "NOTHING TO DO" in lib(c + "37", mem) and mem == BOTH
    for c, want in (("i", V1), ("g", KITS), ("j", SEG0)):
        assert put in lib(c + "38", mem) and mem == want
    # OEM Style's own way, and each look seen by the other's check as nothing amiss.
    for c, want in (("j", KITS), ("g", V1), ("o", OEM)):
        assert done in lib(c + "37", mem) and mem == want
    assert all("verdict: APPLIED" in lib(c + "36", mem) for c in "jgo") and "verdict: READY" in lib("i36", mem) and mem == OEM
    for c, want in (("o", V1), ("g", KITS), ("j", SEG0)):
        assert put in lib(c + "38", mem) and mem == want
    # The other two put back while the look is still there, and the look after them.
    for c in ("j37", "g37", "i37", "g38", "j38", "i38"):
        assert "DONE: every site" in lib(c, mem), c
    assert mem == SEG0
    print(f"libraries: ok ({len(G_GUARDS)}, {len(O_GUARDS)} and {len(GUARDS)} guards, {len(G_SITES)}, {len(O_SITES)} and {len(SITES)} places)")


def patches():
    """The app's two patches (src/ram.rs), from every state the camera can be in: the picked one and nothing else is there."""
    checks, back = ("j36", "g36", "o36", "i36"), ("i38", "o38", "g38", "j38")
    actions = {"OEM Style": ((*checks, "i38", "j37", "g37", "o37"), OEM), "Custom Style": ((*checks, "o38", "j37", "g37", "i37"), BOTH), "put back": (back, SEG0)}
    only_gallery, only_look = changed(SEG0, G_SITES), changed(SEG0, SITES)
    states = {"stock": SEG0, "OEM": OEM, "no look": V1, "both looks": changed(BOTH, O_SITES), "Custom": BOTH, "OEM look only": changed(SEG0, O_SITES), "warning only": KITS, "playback only": only_gallery, "look only": only_look,
              "no playback": changed(KITS, SITES), "no warning": changed(only_gallery, SITES)}
    for state, start in states.items():
        for action, (steps, want) in actions.items():
            mem = bytearray(start)
            for s in steps:
                said = lib(s, mem)
                assert ("verdict: READY" in said or "verdict: APPLIED" in said) if s.endswith("36") else ("DONE: every site" in said or "NOTHING TO DO" in said), (state, action, s)
                assert not s.endswith("36") or mem == start
            assert mem == want, (state, action)
    print(f"patches: ok ({len(states)} states, each to OEM Style, to Custom Style and back to stock)")


def refusals():
    """One wrong byte in any guard or place: nothing is written."""
    for c, base, guards, sites in (("g", KITS, G_GUARDS, G_SITES), ("o", V1, O_GUARDS, O_SITES), ("i", V1, GUARDS, SITES)):
        for off in [g[0] for g in guards] + [s[0] for s in sites]:
            bad = bytearray(base)
            bad[off + 1] ^= 0x10
            before = bytes(bad)
            assert "verdict: NOT READY" in lib(c + "36", bad), hex(off)
            assert "!! refused" in lib(c + "37", bad) and bad == before, hex(off)
    print("refusals: ok")


# ---- Sony's code, run from the patched memory ----------------------------------------------------------------------------
W, KIDS, VT, MODEL, STACK, ATTR = 0x9000000, 0x9010000, 0x9030000, 0x9031000, 0x9050000, 0x9032000
STOP, STUB = 0x9040000, 0x9040100  # VT entries point at STUB + 4 * slot number
elf = ELFFile(open(APPFW, "rb"))
RELOCS = []
symbols = elf.get_section_by_name(".dynsym")
for sec in elf.iter_sections():
    if sec["sh_type"] == "SHT_RELA" and sec.name != ".rela.plt":
        for r in sec.iter_relocations():
            s = symbols.get_symbol(r["r_info_sym"])["st_value"] if r["r_info_sym"] else 0
            if r["r_info_type"] == 1027 or s:
                RELOCS.append((r["r_offset"], s + r["r_addend"]))
DATA = bytearray(STOCK[0x3D10000:0x3D10000 + 0xE4A730])
for off, value in RELOCS:
    if 0x3D20000 <= off < 0x3D20000 + len(DATA):
        struct.pack_into("<Q", DATA, off - 0x3D20000, value)
VECTOR, MEMCPY, PERCENT_KIND, FIRST_REGION = 0x15929A0, 0x1591C40, 0x16F0CD8, 0x16F0D08


class Camera:
    def __init__(self, seg0):
        self.u = u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        u.mem_map(0, 0x3D10000)
        u.mem_write(0, bytes(seg0))
        u.mem_map(0x3D20000, 0x60B0000)
        u.mem_write(0x3D20000, bytes(DATA))
        u.mem_map(0xA000000, 0x1000)
        u.reg_write(UC_ARM64_REG_SP, STACK + 0x8000)
        self.calls = []
        # Everything outside the battery code returns at once; only what matters is acted out.
        for a, z in ((0x1591800, 0x1594800), (0x16F0CD8, 0x16F0D30), (STUB, STUB + 0x400)):
            u.hook_add(UC_HOOK_CODE, self.stub, begin=a, end=z)
        self.call(0x15E8DD8)  # Sony's own start-up code fills the tables of positions
        for k in range(0x60):
            u.mem_write(VT + 8 * k, struct.pack("<Q", STUB + 4 * k))

    def stub(self, u, at, _size, _user):
        x0 = u.reg_read(UC_ARM64_REG_X0)
        if at == VECTOR:
            u.mem_write(x0, struct.pack("<II", u.reg_read(UC_ARM64_REG_S0) & 0xFFFFFFFF, u.reg_read(UC_ARM64_REG_S1) & 0xFFFFFFFF))
        elif at == MEMCPY:
            u.mem_write(x0, bytes(u.mem_read(u.reg_read(UC_ARM64_REG_X1), u.reg_read(UC_ARM64_REG_X2))))
        elif at in (PERCENT_KIND, FIRST_REGION):
            u.reg_write(UC_ARM64_REG_X0, 0)
        elif STUB <= at < STUB + 0x400:
            slot = 2 * (at - STUB)
            if slot == 0x140:  # the param area of a child
                u.reg_write(UC_ARM64_REG_X0, x0 + 0x1B8)
            elif slot == 0x150:  # a child's update: take what it was given
                self.calls.append((x0 - KIDS) // 0x4000)
            elif slot in (0x40, 0x58):
                v = u.mem_read(u.reg_read(UC_ARM64_REG_X1), 8) if slot == 0x40 else struct.pack(
                    "<II", u.reg_read(UC_ARM64_REG_S0) & 0xFFFFFFFF, u.reg_read(UC_ARM64_REG_S1) & 0xFFFFFFFF)
                self.box += [int(x) for x in struct.unpack("<ff", v)]
        u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))

    def call(self, at, *args):
        for reg, v in zip((UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3), args):
            self.u.reg_write(reg, v)
        self.u.reg_write(UC_ARM64_REG_LR, STOP)
        self.u.emu_start(at, STOP, count=20000)
        assert self.u.reg_read(UC_ARM64_REG_PC) == STOP, hex(self.u.reg_read(UC_ARM64_REG_PC))

    def show(self, percent, plug, size, foreign=1, mode=2):
        """The using battery's state through Sony's translator, place and draw functions: what each child is given."""
        u, self.calls, self.box = self.u, [], []
        u.mem_write(W, bytes(0x1800))
        u.mem_write(W, struct.pack("<Q", VT))
        for k in range(3):
            u.mem_write(KIDS + 0x4000 * k, bytes(0x1000))
            u.mem_write(KIDS + 0x4000 * k, struct.pack("<Q", VT))
            u.mem_write(W + 0x1708 + 8 * k, struct.pack("<Q", KIDS + 0x4000 * k))
        u.mem_write(W + 0x1F8, struct.pack("<II", mode, size))
        u.mem_write(W + 0x208, struct.pack("<I", 0x2076000))
        m = bytearray(0x60)
        struct.pack_into("<i", m, 0, percent)
        struct.pack_into("<I", m, 0x10, 3)  # no slot number: a camera with one battery
        m[0x24] = foreign
        struct.pack_into("<I", m, 0x2C, 2)
        struct.pack_into("<I", m, 0x3C, plug)
        m[0x4C] = 1
        u.mem_write(MODEL, bytes(m))
        self.call(0x26C32F8, 0, W + 0x1B8, 0, MODEL)
        self.call(0x1734648, W)
        self.call(0x1734A74, W)
        assert self.calls == [0, 1, 2]
        area = [bytes(u.mem_read(KIDS + 0x4000 * k + 0x1B8, 0xB00)) for k in range(3)]
        i32 = lambda k, o: struct.unpack_from("<i", area[k], o)[0]
        return {"box": tuple(self.box), "slot": i32(0, 0x3C) & 0xFFFFFFFF, "icon": i32(1, 0x3C) & 0xFFFFFFFF, "raw": area,
                "icon_at": tuple(i32(1, o) for o in (0x18, 0x1C, 0x20, 0x24)), "number": i32(2, 0x58 + 0x108), "shown": area[2][0x2C],
                "number_at": tuple(i32(2, o) for o in (0x18, 0x1C, 0x20, 0x24)), "style": i32(2, 0x44), "place": i32(2, 0x4C), "text": i32(2, 0x30)}

    def font(self, fields=(design.PERCENT, design.STYLE, design.CENTRED), rest=0):
        """view_string's lines from setEllipsis to createFont, with a text of these fields and `rest` in every byte Sony may leave unset: the
        attribute it makes."""
        u = self.u
        u.mem_write(W, bytes([rest]) * 0x1800)
        for at, value in zip((0x1E8, 0x1FC, 0x204), fields):
            u.mem_write(W + at, struct.pack("<I", value))
        frame = STACK + 0x4000
        u.mem_write(frame + 0xD0, struct.pack("<Q", ATTR))
        u.mem_write(ATTR, struct.pack("<HBB", 0x80, 0, 0) + bytes(12))
        for r, v in ((UC_ARM64_REG_X19, W), (UC_ARM64_REG_X20, 0), (UC_ARM64_REG_X23, frame + 0xD0), (UC_ARM64_REG_X24, 0), (UC_ARM64_REG_X25, 0x1234), (UC_ARM64_REG_X29, frame)):
            u.reg_write(r, v)
        u.emu_start(0x1778458, 0x1778470, count=200)
        assert u.reg_read(UC_ARM64_REG_X0) == ATTR and u.reg_read(UC_ARM64_REG_X1) == 0x1234 and u.reg_read(UC_ARM64_REG_X19) == W
        return struct.unpack("<HBB", bytes(u.mem_read(ATTR, 4)))


def display(plug):
    stock, one, two = Camera(SEG0), Camera(V1), Camera(BOTH)
    n = 0
    for percent, foreign, mode in itertools.product((0, 1, 9, 20, 21, 50, 51, 80, 81, 97, 100), (0, 1), (0, 1, 2)):
        for size in (1, 3):  # the odd sizes are drawn as without the look, to the last byte
            assert one.show(percent, plug, size, foreign, mode) == two.show(percent, plug, size, foreign, mode)
            n += 1
        v = two.show(percent, plug, 0, foreign, mode)
        wide = one.show(percent, plug, 2, foreign, mode)
        assert v["box"] == wide["box"] == (-14, 0, 79, 32) and v["icon_at"] == wide["icon_at"] == (14, 0, 65, 32)
        # The displays movie shows (sizes 2 and 4) are given the same as the one of stills, to the last byte.
        assert v == two.show(percent, plug, 2, foreign, mode) == two.show(percent, plug, 4, foreign, mode)
        assert v["slot"] == 0xFFFFFFFF  # nothing beside the battery
        if percent == 0:
            assert v["icon"] == (0x2004342 if plug else 0x200435E)
        else:
            assert v["icon"] == (0x2004350 if plug else 0x200434B)
        assert v["shown"] == (1 if percent > 0 and mode == 2 else 0) and v["number"] == percent
        x, y, w, h = v["number_at"]
        assert (y, w, h) == (0, 50, 32) and x + w // 2 == (43 if plug else 48)
        assert (v["style"], v["place"], v["text"]) == (0x207A01A, 0x2066026, 0x204E189)  # 0x2066026: centred
        n += 3
    # Without a look: movie's wide display has the percentage too, in Sony's own look, and stock has none.
    assert one.show(97, 0, 2)["shown"] == 1 and stock.show(97, 0, 2)["shown"] == 0
    assert one.show(97, 0, 2)["place"] == 0x2066027  # not centred, so not the small number
    assert all(two.show(97, 0, size)["place"] != 0x2066026 for size in (1, 3))
    old = one.show(97, 0, 0)
    assert (old["icon"], old["number_at"]) == (0x200001C, (61, 0, 58, 36))
    assert stock.show(97, 1, 0)["shown"] == 0
    print(f"battery display, {'with' if plug else 'without'} the cable: ok ({n} states)")


def aside():
    """OEM Style's look: movie's display (sizes 2 and 4) is Sony's small battery (size 1), further left and lower. No other display changes."""
    one, oem = Camera(V1), Camera(OEM)
    n = 0
    for percent, foreign, mode, plug in itertools.product((-1, 0, 1, 9, 20, 21, 50, 51, 80, 81, 97, 100), (0, 1), (0, 1, 2), (0, 1)):
        for size in (0, 1, 3):
            assert one.show(percent, plug, size, foreign, mode) == oem.show(percent, plug, size, foreign, mode)
        small = one.show(percent, plug, 1, foreign, mode)
        x, y, w, h = small.pop("box")
        for size in (2, 4):
            got = oem.show(percent, plug, size, foreign, mode)
            assert got.pop("box") == (x - beside.LEFT, y + beside.DOWN, w, h) and got == small, (percent, plug, size)
            # Nothing stays in the widget: its size is still the screen's own.
            assert struct.unpack("<I", bytes(oem.u.mem_read(W + 0x1FC, 4)))[0] == size
        assert 575 - beside.LEFT + x + w == 640 and small["icon_at"] == (12, 4, 28, 17) and small["number_at"] == (40, 0, 46, 26)
        n += 5
    # A battery without a percentage has a picture table of its own: there too the picture is the small one's.
    for cam, size in ((one, 1), (oem, 2)):
        cam.show(97, 0, size)
        cam.u.mem_write(W + 0x1F4, struct.pack("<I", 1))
        cam.calls = []
        cam.call(0x1734A74, W)
        cam.icon = struct.unpack("<I", bytes(cam.u.mem_read(KIDS + 0x4000 + 0x1B8 + 0x3C, 4)))[0]
    assert one.icon == oem.icon
    now = oem.show(97, 0, 2)
    assert (now["icon"], now["shown"], now["number"]) == (0x2003B1D, 1, 97)
    print(f"OEM Style's movie display: ok ({n} states)")


def font():
    one, two = Camera(V1), Camera(BOTH)
    number, stock = (design.PERCENT, design.STYLE, design.CENTRED), (0x80, 0, 0)
    for rest in (0, 1, 0xA5, 0xFF):  # what stood in the memory before says nothing (v3 took a rest in one byte for its own mark)
        assert two.font(number, rest) == (0x86, design.FONT_H, design.FONT_W) and one.font(number, rest) == stock
        for k in range(3):
            for other in (0, number[k] + 1, number[k] - 1, number[k] ^ 0x10000, 0xFFFFFFFF):
                assert two.font(number[:k] + (other,) + number[k + 1:], rest) == stock
    print("font: ok, only the battery's number is changed, whatever the unset bytes hold")


# ---- playback and the menus' headers -------------------------------------------------------------------------------------
VIEW, FRAME, SPAN = 0x20000000, 0x9058000, 0x58
ICON, STRING, ICON_VT, BATTERY_VT = 0x7885DE8, 0x78856A8, 0x41D1678, 0x41CE4C8
POINTERS = {off: value for off, value in RELOCS}


def number_at(at): return struct.unpack_from("<i", DATA, at - 0x3D20000)[0]


def screen_tables():
    """Every screen's list of widgets that has a header battery picture: {address: number of rows}."""
    out = {}
    for off, kind in POINTERS.items():
        if kind == ICON and number_at(off + 0x34) == 0x200001C and number_at(off + 0x20) == 590:
            first = off - SPAN * number_at(off + 8)
            n = 0
            while first + SPAN * n + 16 in POINTERS and number_at(first + SPAN * n + 8) == n and first + SPAN * n in POINTERS:
                n += 1
            assert n > number_at(off + 8)
            out[first] = n
    return out


class Screens(Camera):
    """Sony's view::create_screen, one row at a time, with Sony's own allocators and constructors."""

    def __init__(self, seg0):
        super().__init__(seg0)
        u = self.u
        u.mem_map(VIEW, 0x1000000)
        # What the two kinds of widget take from another library returns at once.
        for vt in (ICON_VT, BATTERY_VT):
            for k in range(0, 0x170, 8):
                if struct.unpack("<Q", bytes(u.mem_read(vt + k, 8)))[0] == 0:
                    u.mem_write(vt + k, struct.pack("<Q", STUB + k // 2))
        self.box = []

    def create(self, row):
        """The widget, its entry's parameters and 0x58 bytes of them, for one row of a screen's list."""
        u = self.u
        u.mem_write(VIEW, bytes(0x40))
        arena = VIEW + 0x5DD8
        u.mem_write(arena, bytes(0x4000))
        u.mem_write(VIEW + 0xA05DD8, bytes(0x40))
        u.mem_write(FRAME, bytes(0x100))
        u.mem_write(FRAME + 0x78, struct.pack("<Q", VIEW + 0xA05DD8))
        for r, v in ((UC_ARM64_REG_X29, FRAME), (UC_ARM64_REG_SP, FRAME), (UC_ARM64_REG_X19, row), (UC_ARM64_REG_X20, VIEW + 0x10),
                     (UC_ARM64_REG_X27, VIEW + 0xA05000), (UC_ARM64_REG_X28, VIEW)):
            u.reg_write(r, v)
        u.emu_start(0x17265EC, 0x1726778, count=20000)
        assert u.reg_read(UC_ARM64_REG_PC) == 0x1726778
        kind, _, param = struct.unpack("<QQQ", bytes(u.mem_read(VIEW + 0x10, 24)))
        used = struct.unpack("<I", bytes(u.mem_read(VIEW + 0xA05DD8, 4)))[0]
        assert kind == POINTERS_KIND(row)
        return arena, param, bytes(u.mem_read(param, 0x58)), used

    def state(self, param, shown, percent, plug, kind, blink):
        """Sony's translator of the header's picture, from the battery state: the parameters after it."""
        m = bytearray(0x60)
        struct.pack_into("<I", m, 0, 2 if shown else 1)
        struct.pack_into("<I", m, 0x10, 1 if plug else 0)
        struct.pack_into("<i", m, 0x20, percent)
        struct.pack_into("<I", m, 0x30, kind)
        struct.pack_into("<I", m, 0x44, blink)
        self.u.mem_write(MODEL, bytes(m))
        self.u.reg_write(UC_ARM64_REG_SP, STACK + 0x8000)
        self.u.reg_write(UC_ARM64_REG_X21, 0x2121)
        self.u.reg_write(UC_ARM64_REG_X19, 0x1919)
        self.call(0x26C2F0C, 0, param, 0, MODEL)
        # The caller's registers and stack come back as they were.
        assert [self.u.reg_read(r) for r in (UC_ARM64_REG_X19, UC_ARM64_REG_X21, UC_ARM64_REG_SP)] == [0x1919, 0x2121, STACK + 0x8000]
        return bytes(self.u.mem_read(param, 0x58))

    def drawn(self, widget):
        """Sony's update of a view_battery: None when it hides itself, else what its children are given."""
        u, self.calls, self.box = self.u, [], []
        for k in range(3):
            u.mem_write(KIDS + 0x4000 * k, bytes(0x1000))
            u.mem_write(KIDS + 0x4000 * k, struct.pack("<Q", VT))
            u.mem_write(widget + 0x1708 + 8 * k, struct.pack("<Q", KIDS + 0x4000 * k))
        u.mem_write(widget + 0x1E4, b"\1")
        self.call(0x1734648, widget)
        self.call(0x1734B64, widget)
        if not self.calls:
            return None
        assert self.calls == [0, 1, 2]
        return tuple(self.box), tuple(bytes(u.mem_read(KIDS + 0x4000 * k + 0x1B8, 0xB00)) for k in range(3))


def POINTERS_KIND(row): return struct.unpack("<Q", bytes(CAM.u.mem_read(POINTERS[row], 8)))[0]


def screens():
    """Every row of every such screen: only the header's battery picture becomes another widget."""
    global CAM
    tables = screen_tables()
    assert len(tables) == 189
    stock, one = Screens(SEG0), Screens(OEM)
    CAM = stock
    n = other = 0
    for first, rows in tables.items():
        for row in range(first, first + SPAN * rows, SPAN):
            if POINTERS[row] not in (ICON, STRING):
                continue  # their constructors need more of the camera; the routine looks at the row's picture and place only
            is_header = number_at(row + 0x34) == 0x200001C and number_at(row + 0x20) == 590
            a, b = stock.create(row), one.create(row)
            vt = [struct.unpack("<Q", bytes(c.u.mem_read(x[0], 8)))[0] for c, x in ((stock, a), (one, b))]
            if not is_header:
                assert a == b and vt[0] == vt[1]
                other += 1
                continue
            n += 1
            assert vt == [ICON_VT, BATTERY_VT] and b[1] == b[0] + 0x1B8 == a[1] and b[3] >= 0x1720
            x, y = struct.unpack_from("<4i", a[2], 0x18), struct.unpack_from("<4i", b[2], 0x18)
            assert x == (590, x[1], 49, 32) and y == (575, x[1], 65, 32) and x[1] in (1, 10)
            assert a[2][:0x18] == b[2][:0x18] and a[2][0x28:0x30] == b[2][0x28:0x30]
    print(f"screens: ok ({n} header batteries, {other} other pictures and texts as stock)")


def playback():
    global CAM
    row = 0x443BA58 + SPAN * 0xC  # the clip index's
    stock, one, two = Screens(SEG0), Screens(OEM), Screens(BOTH)
    CAM = stock
    movie = {1: Camera(OEM), 2: Camera(BOTH)}
    s, w1, w2 = stock.create(row), one.create(row), two.create(row)
    assert w1 == w2
    n = 0
    for shown, percent, plug, kind, blink in itertools.product((1, 0), (-1, 0, 1, 20, 21, 50, 51, 80, 81, 99, 100, 101), (0, 1), (0, 1, 2), (0, 1)):
        p = stock.state(s[1], shown, percent, plug, kind, blink)
        picture = struct.unpack_from("<I", p, 0x3C)[0]
        for cam, w, version in ((one, w1, 1), (two, w2, 2)):
            cam.state(w[1], shown, percent, plug, kind, blink)
            got = cam.drawn(w[0])
            assert (got is None) == (picture == 0xFFFFFFFF), (shown, percent, plug, kind, blink)
            n += 1
            if got is None:
                continue
            box, area = got
            i32 = lambda k, o: struct.unpack_from("<i", area[k], o)[0]
            assert box[:2] == ((575 - beside.LEFT - 12, 1 - 4 + beside.DOWN) if version == 1 else (575 - 14, 1)) and i32(0, 0x3C) == -1  # placed like movie's; no slot number
            assert area[2][0x2C] == (1 if percent > 0 and (version == 2 or not plug) else 0)
            if percent > 0:
                assert i32(2, 0x58 + 0x108) == percent
                # The same battery as movie's own display gives: picture, number, places, style, mark.
                m = movie[version].show(percent, plug, 2)["raw"]
                for k in (1, 2):
                    assert area[k][0x18:0x28] == m[k][0x18:0x28] and area[k][0x30:] == m[k][0x30:], (version, percent, plug, k)
        # A plain picture's parameters come out as stock with either version.
        for cam in (one, two):
            cam.u.mem_write(W, struct.pack("<Q", ICON_VT) + bytes(0x300))
            stock.u.mem_write(W, struct.pack("<Q", ICON_VT) + bytes(0x300))
            assert cam.state(W + 0x1B8, shown, percent, plug, kind, blink) == stock.state(W + 0x1B8, shown, percent, plug, kind, blink)
    print(f"playback: ok ({n} states)")


for part in PART:
    {"libraries": libraries, "patches": patches, "refusals": refusals, "screens": screens, "playback": playback, "display0": lambda: display(0), "display1": lambda: display(1), "beside": aside, "font": font}[part]()
