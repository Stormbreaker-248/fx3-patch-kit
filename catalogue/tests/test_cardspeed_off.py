# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple

"""Unit tests for the cardspeed-off recipe (standard library only, synthetic ELFs)."""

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
    path = CATALOGUE / "features" / "cardspeed-off" / "recipe.py"
    spec = importlib.util.spec_from_file_location("recipe_cardspeed_off", path)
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
    return struct.pack("<I", 0x94000000 | (((target - pc) >> 2) & 0x3FFFFFF))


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


class TestCardspeedOffRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe()

    def _build_fixture(self):
        buf = _make_elf(0x4000)
        imap = 0x1000
        s1, s2 = 0x1200, 0x1230
        buf[imap : imap + 56] = self.mod.INHIBIT_MAP_HEAD + self.mod.INHIBIT_MAP_OLD + self.mod.INHIBIT_MAP_TAIL
        for bl, st_off in [(s1, 0x38), (s2, 0x3C)]:
            buf[bl : bl + 4] = _enc_bl(bl, imap)
            struct.pack_into("<I", buf, bl + 4, 0xB9000280 | ((st_off // 4) << 10))
            buf[bl + 8 : bl + 20] = self.mod.SLOT_OLD
        inp = {"design": "cardspeed_test_v1", "inhibit_map": hex(imap), "slot1_bl": hex(s1), "slot2_bl": hex(s2)}
        return buf, inp

    def test_valid_verify_and_recorded_roundtrip(self):
        buf, inp = self._build_fixture()
        self.mod.verify(inp, {"appFw.so": bytes(buf)})
        mods = self.mod.modules(inp, _elf_reader(buf))
        self.assertEqual(mods[0]["kind"], "app-code")
        self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))

    def test_refuses_corrupt_inhibit_map_and_bad_bl(self):
        buf, inp = self._build_fixture()
        bad = bytearray(buf)
        bad[0x1000] ^= 0xFF
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})

        bad2 = bytearray(buf)
        bad2[0x1200 : 0x1204] = _enc_bl(0x1200, 0x1100)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad2)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, slot2_bl=hex(0x1204)), {"appFw.so": bytes(buf)})


if __name__ == "__main__":
    unittest.main()
