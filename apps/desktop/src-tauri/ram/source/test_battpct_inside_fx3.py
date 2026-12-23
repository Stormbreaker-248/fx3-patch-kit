#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Local addition (2026-12-23), not in Arcane Lantern's original. Based on Arcane Lantern's work: the FX3 kit's own library
# emulator (tests/test_battpct_fx3.py by Maximapple) runs the libraries here.
"""Runs the real libraries on the real appFw.so, then Sony's own battery code from the patched memory (Unicorn).

    test_battpct_inside_fx3.py <appFw.so> <folder of the FX3 kit> [part]   needs unicorn, pyelftools, pytest

The parts do not depend on each other and can run at the same time: libraries, display0, display1 (without and with the
cable), font. Without a part all of them run.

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
                                 UC_ARM64_REG_X25, UC_ARM64_REG_X29)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_battpct_inside_fx3 as design  # noqa: E402

APPFW, KIT = Path(sys.argv[1]), Path(sys.argv[2])
PARTS = ("libraries", "display0", "display1", "font")
PART = sys.argv[3:] or PARTS
assert set(PART) <= set(PARTS), PARTS
spec = importlib.util.spec_from_file_location("kit_test", KIT / "tests/test_battpct_fx3.py")
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)
LIBS = HERE.parent / "ILME-FX3/7.02"
STOCK = APPFW.read_bytes()
SEG0 = STOCK[:0x3D10000]
GUARDS, SITES = design.entries(STOCK)


def lib(name, mem):
    return kit._emulate_pb_elf(LIBS / f"libJit_fx3_{name}.so", mem)


# ---- the libraries -------------------------------------------------------------------------------------------------------
text = design.header(STOCK)
assert text == (HERE / "expected_pb_battpct_inside_fx3_v1.h").read_text(encoding="utf8")


def changed(base, sites):
    out = bytearray(base)
    for off, old, new, _ in sites:
        assert len(old) == len(new) and base[off:off + len(old)] == old
        out[off:off + len(new)] = new
    return bytes(out)


V1 = changed(SEG0, [(int(x["file_off"], 16), bytes.fromhex(x["old"]), bytes.fromhex(x["new"]), "")
                    for x in kit.json.loads(kit.DESIGN_PATH.read_text(encoding="utf8"))["patches"]])
BOTH = changed(V1, SITES)


def libraries():
    mem = bytearray(SEG0)
    assert "verdict: READY" in lib("i36", mem) and mem == SEG0
    # Version 1 first, as the app does.
    assert "DONE: every site" in lib("j37", mem) and mem == V1
    assert "verdict: READY" in lib("i36", mem) and mem == V1
    assert "DONE: every site holds the target bytes (apply)" in lib("i37", mem)
    assert mem == BOTH  # these places and no other
    assert "verdict: APPLIED" in lib("i36", mem) and "NOTHING TO DO" in lib("i37", mem)
    # Either version still sees its own places as they must be, with the other one there.
    assert "verdict: APPLIED" in lib("j36", mem) and "NOTHING TO DO" in lib("j37", mem) and mem == BOTH
    assert "DONE: every site holds the target bytes (put back)" in lib("i38", mem) and mem == V1
    assert "DONE: every site" in lib("i37", mem) and "DONE: every site" in lib("j38", mem)
    assert "DONE: every site" in lib("i38", mem) and mem == SEG0
    # One wrong byte in any guard or place: nothing is written.
    for off in [g[0] for g in GUARDS] + [s[0] for s in SITES]:
        bad = bytearray(V1)
        bad[off + 1] ^= 0x10
        before = bytes(bad)
        assert "verdict: NOT READY" in lib("i36", bad), hex(off)
        assert "!! refused" in lib("i37", bad) and bad == before, hex(off)
    print(f"libraries: ok ({len(GUARDS)} guards, {len(SITES)} places)")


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
VECTOR, PERCENT_KIND, FIRST_REGION = 0x15929A0, 0x16F0CD8, 0x16F0D08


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
                "number_at": tuple(i32(2, o) for o in (0x18, 0x1C, 0x20, 0x24)), "style": i32(2, 0x44), "place": i32(2, 0x4C), "mark": area[2][0x57]}

    def font(self, mark):
        """view_string's lines from setEllipsis to createFont, with a text that has this mark: the attribute it makes."""
        u = self.u
        u.mem_write(W, bytes(0x1800))
        u.mem_write(W + 0x20F, bytes([mark]))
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
        for size in (1, 2, 3, 4):  # every other size is drawn as with version 1, to the last byte
            assert one.show(percent, plug, size, foreign, mode) == two.show(percent, plug, size, foreign, mode)
            n += 1
        v = two.show(percent, plug, 0, foreign, mode)
        wide = one.show(percent, plug, 2, foreign, mode)
        assert v["box"] == wide["box"] == (-14, 0, 79, 32) and v["icon_at"] == wide["icon_at"] == (14, 0, 65, 32)
        assert v["slot"] == 0xFFFFFFFF  # nothing beside the battery
        if percent == 0:
            assert v["icon"] == (0x2004342 if plug else 0x200435E)
        else:
            assert v["icon"] == (0x2004350 if plug else 0x200434B)
        assert v["shown"] == (1 if percent > 0 and mode == 2 else 0) and v["number"] == percent
        x, y, w, h = v["number_at"]
        assert (y, w, h) == (0, 50, 32) and x + w // 2 == (43 if plug else 48)
        assert (v["style"], v["place"], v["mark"]) == (0x207A01A, 0x2066026, 1)  # 0x2066026: centred
        n += 1
    old = one.show(97, 0, 0)
    assert (old["icon"], old["number_at"], old["mark"]) == (0x200001C, (61, 0, 58, 36), 0)
    assert stock.show(97, 1, 0)["shown"] == 0
    print(f"battery display, {'with' if plug else 'without'} the cable: ok ({n} states)")


def font():
    one, two = Camera(V1), Camera(BOTH)
    assert two.font(1) == (0x86, design.FONT_H, design.FONT_W) and two.font(0) == one.font(0) == one.font(1) == (0x80, 0, 0)
    print("font: ok, only a marked text is changed")


for part in PART:
    {"libraries": libraries, "display0": lambda: display(0), "display1": lambda: display(1), "font": font}[part]()
