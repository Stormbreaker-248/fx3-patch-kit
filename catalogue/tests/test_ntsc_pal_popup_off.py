# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple

"""Unit tests for the ntsc-pal-popup-off recipe (standard library only, synthetic ELFs)."""

import importlib.util
import struct
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CATALOGUE / "tools"))

import catalib  # noqa: E402


def _load_recipe():
    path = CATALOGUE / "features" / "ntsc-pal-popup-off" / "recipe.py"
    spec = importlib.util.spec_from_file_location("recipe_ntsc_pal_popup_off", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_elf(size=0x4000):
    buf = bytearray(size)
    buf[0:16] = bytes.fromhex("7f454c46020101030000000000000000")
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16, 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", buf, 0x40, 1, 5, 0, 0, 0, size, size, 0x1000)
    return buf


def _enc_bl(pc, target):
    return 0x94000000 | (((target - pc) >> 2) & 0x3FFFFFF)


def _enc_cbz_w(rt, imm_words):
    return 0x34000000 | ((imm_words & 0x7FFFF) << 5) | rt


def _elf_reader(buf):
    elf = catalib.Elf(bytes(buf))
    return lambda name, va, n: elf.at(va, n)


def _recorded_reader(ops):
    known = {}
    for op in ops:
        addr = int(op["addr"], 16)
        raw = bytes.fromhex(op["bytes"] if op["op"] == "guard" else op["old"])
        known[(op["file"], addr, len(raw))] = raw
    return lambda name, va, n: known[(name, va, n)]


class TestNtscPalPopupOffRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe()

    def _write_site(self, buf, va, rt, imm_words, variant="a"):
        struct.pack_into(
            "<4I",
            buf,
            va - 16,
            _enc_bl(va - 16, 0x800),
            0xB9400000 | rt,
            self.mod.MOV_X0_X19,
            _enc_bl(va - 4, 0x900),
        )
        struct.pack_into("<I", buf, va, _enc_cbz_w(rt, imm_words))
        if variant == "a":
            struct.pack_into("<4I", buf, va + 4, 0xB940CFA0, 0x34000140, 0x7100041F, 0x54000140)
        else:
            struct.pack_into("<4I", buf, va + 4, 0x340004F9, 0x7100073F, 0x540004E0, 0xF0007C14)

    def _build_fixture(self, rt=21, variant="a"):
        buf = _make_elf(0x4000)
        ntsc_va, pal_va = 0x1200, 0x1700
        self._write_site(buf, ntsc_va, rt, 0x10, variant)
        self._write_site(buf, pal_va, rt, 0x0F, variant)
        inp = {"design": "ntscpal_test_v1", "ntsc_cbz": hex(ntsc_va), "pal_cbz": hex(pal_va)}
        return buf, inp

    def test_both_variants_and_registers_roundtrip(self):
        for rt, variant in ((21, "a"), (20, "a"), (21, "b")):
            buf, inp = self._build_fixture(rt=rt, variant=variant)
            self.mod.verify(inp, {"appFw.so": bytes(buf)})
            mods = self.mod.modules(inp, _elf_reader(buf))
            self.assertEqual(mods[0]["kind"], "patchset")
            self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))
            writes = [op for op in mods[0]["ops"] if op["op"] == "write"]
            self.assertEqual(writes[0]["new"], struct.pack("<I", 0x14000010).hex())
            self.assertEqual(writes[1]["new"], struct.pack("<I", 0x1400000F).hex())

    def test_refuses_bad_opcode_pre_post_and_overlap(self):
        buf, inp = self._build_fixture()
        bad_rt = bytearray(buf)
        struct.pack_into("<I", bad_rt, 0x1200, _enc_cbz_w(19, 0x10))
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad_rt)})

        bad_pre = bytearray(buf)
        struct.pack_into("<I", bad_pre, 0x1200 - 8, 0xD503201F)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad_pre)})

        bad_post = bytearray(buf)
        struct.pack_into("<I", bad_post, 0x1204, 0xD503201F)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad_post)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, pal_cbz=hex(0x1210)), {"appFw.so": bytes(buf)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, ntsc_cbz=hex(0x1202)), {"appFw.so": bytes(buf)})


if __name__ == "__main__":
    unittest.main()
