# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Maximapple
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Unit tests for the histogram-level-overlay recipe (standard library only, synthetic ELFs)."""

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
    path = CATALOGUE / "features" / "histogram-level-overlay" / "recipe.py"
    spec = importlib.util.spec_from_file_location("recipe_histogram_level_overlay", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PARTS = {                              # each view's list, as in a camera's file: the level is part 3, the histogram part 5
    "evf": [b"No1008_Background", b"No1_A", b"No2_B", b"No419_Digitallevel", b"No3_C", b"No413_Histogram", b"No4_D"],
    "lcd": [b"No506_MarkerDisplay", b"No5_E", b"No6_F", b"No242_Digitallevel", b"No7_G", b"No236_Histogram", b"No8_H"],
}
LEVEL, HISTOGRAM = 3, 5
DYNAMIC, RELOCATIONS, SLOTS = 0x3800, 0x3900, 0x3F00


def _make_elf(size=0x4000):
    buf = bytearray(size)
    buf[0:16] = bytes.fromhex("7f454c46020101030000000000000000")
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16, 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 2, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", buf, 0x40, 1, 5, 0, 0, 0, size, size, 0x1000)
    struct.pack_into("<IIQQQQQQ", buf, 0x78, 2, 6, DYNAMIC, DYNAMIC, DYNAMIC, 0x30, 0x30, 8)
    return buf


def _relocate(buf, targets):
    """The file's own relocations: one pointer to each of these addresses."""
    struct.pack_into("<6Q", buf, DYNAMIC, 7, RELOCATIONS, 8, 24 * len(targets), 0, 0)
    for n, to in enumerate(targets):
        struct.pack_into("<QQq", buf, RELOCATIONS + 24 * n, SLOTS + 8 * n, 0x403, to)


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


class TestHistogramLevelOverlayRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe()

    def _build_fixture(self, evf_cols, lcd_cols):
        buf = _make_elf(0x4000)
        evf_row, lcd_row = 0x1000, 0x2000
        targets, names = [], b"\0"
        for view, row, cols in (("evf", evf_row, evf_cols), ("lcd", lcd_row, lcd_cols)):
            table, end = row - LEVEL * cols, row + (len(PARTS[view]) - LEVEL) * cols
            buf[table:end] = b"\x01" * (end - table)
            buf[row : row + cols] = b"\x00\x00\x01\x00" + b"\x01" * (cols - 4)
            shown = table + HISTOGRAM * cols
            buf[shown : shown + cols] = b"\x00\x00\x00\x01" + b"\x01" * (cols - 4)
            targets += [table, end]
            names += b"\0".join(PARTS[view]) + b"\0\0"
        buf[0x3000 : 0x3000 + len(names)] = names
        _relocate(buf, targets)
        inp = {
            "design": "histlevel_test_v1",
            "evf_row": hex(evf_row),
            "evf_cols": evf_cols,
            "lcd_row": hex(lcd_row),
            "lcd_cols": lcd_cols,
        }
        return buf, inp

    def test_both_layouts_roundtrip_and_non_overlapping(self):
        for evf_cols, lcd_cols in ((4, 4), (5, 8)):
            buf, inp = self._build_fixture(evf_cols, lcd_cols)
            self.mod.verify(inp, {"appFw.so": bytes(buf)})
            mods = self.mod.modules(inp, _elf_reader(buf))
            self.assertEqual(len(mods), 1)
            ops = mods[0]["ops"]
            self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(ops)))
            spans = sorted(
                (int(op["addr"], 16), len(bytes.fromhex(op["bytes"] if op["op"] == "guard" else op["new"])))
                for op in ops
            )
            for (a, na), (b, _) in zip(spans, spans[1:]):
                self.assertLessEqual(a + na, b)
            writes = [op for op in ops if op["op"] == "write"]
            self.assertEqual(len(writes), 2)
            self.assertEqual([w["addr"] for w in writes], [hex(0x1003), hex(0x2003)])
            self.assertTrue(all(w["old"] == "00" and w["new"] == "01" for w in writes))

    def test_refuses_bad_row_neighbours_overlap_and_layout(self):
        buf, inp = self._build_fixture(5, 8)
        bad_row = bytearray(buf)
        bad_row[0x1000] = 0x01
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad_row)})

        bad_nb = bytearray(buf)
        bad_nb[0x2000 + 8] = 0x00
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad_nb)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, lcd_row=hex(0x1000)), {"appFw.so": bytes(buf)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, lcd_cols=4), {"appFw.so": bytes(buf)})

    def test_the_views_come_from_sony_s_names_and_the_one_pointer(self):
        buf, inp = self._build_fixture(5, 8)
        found = self.mod.views(inp, bytes(buf))["views"]
        self.assertEqual([(v["level"], v["histogram"], v["parts"]) for v in found], [(LEVEL, HISTOGRAM, 7)] * 2)
        self.assertEqual([v["table"] for v in found], [0x1000 - 3 * 5, 0x2000 - 3 * 8])

    def test_refuses_a_row_that_is_not_the_level_s(self):
        for evf_cols, lcd_cols in ((4, 4), (5, 8)):
            stock, inp = self._build_fixture(evf_cols, lcd_cols)

            def refused(change, why):
                buf = bytearray(stock)
                change(buf)
                with self.assertRaisesRegex(catalib.Refused, why):
                    self.mod.verify(inp, {"appFw.so": bytes(buf)})

            def rename(old, new):
                def change(buf):
                    self.assertEqual(buf.count(old), 1)
                    buf[0x3000:DYNAMIC] = buf[0x3000:DYNAMIC].replace(old, new).ljust(DYNAMIC - 0x3000, b"\0")[: DYNAMIC - 0x3000]

                return change

            tables = [0x1000 - 3 * evf_cols, 0x1000 + 4 * evf_cols, 0x2000 - 3 * lcd_cols, 0x2000 + 4 * lcd_cols]
            refused(rename(b"No419_", b"No418_"), "level is not named once")
            refused(rename(b"No8_H\0\0", b"No242_Digitallevel\0\0"), "level is not named once")
            refused(rename(b"No506_", b"No507_"), "list of parts does not run")
            refused(rename(b"No413_", b"No412_"), "list of parts does not run")
            # one part more or less before the level: the row is another part's, and no pointer leads to the table that would make it the level's
            refused(rename(b"No1_A\0No2_B\0", b"No1_AyNo2_B\0"), "evf_row .* is not the level's row")
            refused(rename(b"No5_E\0No6_F\0", b"No5\0No6\0No7\0"), "does not run|is not the level's row")
            refused(lambda buf: _relocate(buf, tables[1:]), "evf_row .* no single pointer")
            refused(lambda buf: _relocate(buf, tables + tables[2:3]), "lcd_row .* no single pointer")
            # the table is cut short before the histogram; it holds something else than 0 and 1; the histogram is on another screen
            refused(lambda buf: _relocate(buf, tables + [0x1000 + evf_cols]), "is not one byte, 0 or 1")
            refused(lambda buf: buf.__setitem__(0x2000 + 3 * lcd_cols, 2), "is not one byte, 0 or 1")
            refused(lambda buf: buf.__setitem__(0x1000 + 2 * evf_cols, 1), "histogram is not on the fourth alone")

    def test_every_camera_file_changes_the_two_bytes_and_nothing_else(self):
        files = sorted((CATALOGUE / "cameras").glob("*/*/histogram-level-overlay.json"))
        self.assertGreaterEqual(len(files), 12)
        for path in files:
            doc = catalib.load_json(path)
            ops = doc["target"]["modules"][0]["ops"]
            rows = [int(doc["inputs"][k], 16) for k in ("evf_row", "lcd_row")]
            self.assertEqual([(int(o["addr"], 16), o["old"], o["new"]) for o in ops if o["op"] == "write"],
                             [(r + 3, "00", "01") for r in rows], path.parent)


if __name__ == "__main__":
    unittest.main()
