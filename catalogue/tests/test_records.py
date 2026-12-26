# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The shared records recipe (tools/records.py), the importer's conversion (tools/import_design.py) and the card builder
(catalogue.py card), on the made-up camera (made_up_firmware.py). No firmware file is needed, and no record here is a camera's.

A records feature holds a kit design's card records. What can be read from the camera's own file is left out of its inputs and read
back by the recipe: a guard's bytes, a write's old bytes (in the rest of the first segment's last page, the file's own bytes there,
zeros past the file's end), and a pointer's old value must be the file's relocation. The card builder places each feature's blocks in the loader's slots and turns its records
into places in the slot files; what it makes, the loader's own tool builds into a card that passes the camera's check.

    python -m unittest discover -s catalogue/tests
"""

import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import made_up_firmware as M  # noqa: E402
from support import C, K, run, write  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "loader" / "tools"))
import alb  # noqa: E402
import import_design as I  # noqa: E402
import records as R  # noqa: E402

FEATURE = "desqueeze-menu"                      # any feature that uses the records recipe; its records here are made up
TAIL = 0xA00                                    # the made-up appFw.so's bytes end here; its page ends at 0x1000
RELOC, RELOC_ADDEND = M.OPENER_SLOT - 0x10, 0x900


def records_inputs(**change):
    i = {
        "design": "test_records_v1", "design_build": None, "from": "made up for the tests", "core_api_min": 1,
        "allocs": [{"name": "code", "slot": "code", "bytes": 8192, "align": 4096}, {"name": "data", "slot": "data", "bytes": 4096, "align": 4096}],
        "modules": [{"name": "test_records_v1", "kind": "app-code", "ops": [
            {"op": "guard", "space": "app", "file": "appFw.so", "addr": "0x0", "len": 16},
            {"op": "write", "space": "app", "file": "appFw.so", "addr": hex(M.ITEM + 4), "new": "0102"},
            {"op": "write", "space": "app", "file": "appFw.so", "addr": hex(TAIL + 0x10), "new": "aabbccdd"},
            {"op": "write", "space": "app", "alloc": "code", "addr": "0x0", "new": "1f2003d5"},
            {"op": "write", "space": "app", "alloc": "code", "addr": "0x1004", "new": "c0035fd6"},
            {"op": "ptr", "space": "app", "file": "appFw.so", "addr": hex(RELOC), "old": {"file": "appFw.so", "off": hex(RELOC_ADDEND)},
             "new": {"alloc": "code", "off": "0x20"}},
            {"op": "ptr", "space": "app", "alloc": "code", "addr": "0x10", "old": {"off": "0x0"}, "new": {"alloc": "data", "off": "0x0"}},
        ]}],
        "note": "Made up for the tests. No camera has these places.",
    }
    i.update(change)
    return i


class Recipe(M.MadeUpCamera):
    def build(self, inputs):
        write(self.inputs_file, C.dumps(inputs))
        return M.recipe_build(C.load_recipe(FEATURE), "build", M.CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)

    def feature(self):
        return C.load_json(self.root / ("%s/%s.json" % (self.vd, FEATURE)))

    def test_stock_bytes_are_read_back_from_the_file(self):
        rc, out, err = self.build(records_inputs())
        self.assertEqual((rc, err), (0, ""), out)
        doc = self.feature()
        self.assertEqual(doc["target"]["core_api_min"], 1)
        self.assertEqual(doc["target"]["allocs"], records_inputs()["allocs"])
        ops = doc["target"]["modules"][0]["ops"]
        self.assertEqual(ops[0]["bytes"], self.data[:16].hex())
        self.assertNotIn("len", ops[0])
        self.assertEqual((ops[1]["old"], ops[1]["new"]), (self.data[M.ITEM + 4:M.ITEM + 6].hex(), "0102"))
        self.assertEqual(ops[2]["old"], "00000000", "past the file's end, the last page's stock bytes are zeros")
        self.assertEqual(ops[3]["old"], "00000000", "a block's stock bytes are zeros")
        self.assertEqual(ops[5]["old"], {"file": "appFw.so", "off": hex(RELOC_ADDEND)})
        self.assert_clean()
        self.assert_clean("--firmware-root", self.updates)

    def test_a_hand_edit_of_the_records_is_a_problem(self):
        self.build(records_inputs())
        rel = "%s/%s.json" % (self.vd, FEATURE)
        self.edit_json(rel, lambda d: d["target"]["modules"][0]["ops"][1].__setitem__("new", "0303"))
        self.assert_problem(rel, "not what the recipe makes")

    def test_what_the_file_does_not_confirm_is_refused(self):
        def op(k, **v):
            i = records_inputs()
            i["modules"][0]["ops"][k].update(v)
            return i
        cases = {
            "a write whose new bytes the file holds already": op(1, new=self.data[M.ITEM + 4:M.ITEM + 6].hex()),
            "a pointer whose old value is not the file's relocation": op(5, old={"file": "appFw.so", "off": "0x901"}),
            "a pointer where the file has no relocation": op(5, addr=hex(RELOC + 8)),
            "a place past the first segment's last page": op(2, addr="0x1000"),
            "a write across the end of the file's bytes": op(2, addr=hex(TAIL - 2)),
            "a place past its block": op(4, addr="0x1ffe"),
            "a block nobody declared": op(3, alloc="other"),
            "a guard of no bytes": op(0, len=0),
        }
        for what, inputs in cases.items():
            with self.subTest(what):
                rc, _, err = self.build(inputs)
                self.assertEqual(rc, 1, what)
                self.assertIn("REFUSED", err)

    def test_inputs_that_are_not_records_are_refused(self):
        cp = records_inputs()
        cp["modules"][0]["ops"].append({"op": "write", "space": "cp", "addr": "0x1000", "old": "00", "new": "01"})
        bad_keys = records_inputs()
        bad_keys["modules"][0]["ops"][0]["bytes"] = "00"
        cases = {
            "a coprocessor record below core API 4": cp,
            "a guard in the file that gives its bytes": bad_keys,
            "inputs keys out of order": dict(reversed(list(records_inputs().items()))),
            "a module named with a hyphen": records_inputs(modules=[dict(records_inputs()["modules"][0], name="test-records")]),
            "a module with its own class": records_inputs(modules=[{"name": "x", "class": "code", "kind": "app-code", "ops": []}]),
            "a choice given as a number": records_inputs(modules=[{"name": "x", "kind": "app-code", "ops": [
                {"op": "when", "space": "app", "file": "appFw.so", "addr": "0x900", "bytes": "01", "choice": 1}]}]),
            "two blocks of one name": records_inputs(allocs=[records_inputs()["allocs"][0]] * 2),
        }
        for what, inputs in cases.items():
            with self.subTest(what), self.assertRaises(K.Refused):
                R.check_inputs(inputs)


class Tail(unittest.TestCase):
    """The rest of the first segment's last page is mapped from the file's page: where the next segment's file bytes begin inside
    that page (the A1, the A7S III), its stock bytes are those bytes, not zeros."""

    def elf(self):
        b = bytearray(0xB00)
        struct.pack_into("<16sHHIQQQIHHHHHH", b, 0, b"\x7fELF\x02\x01\x01", 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 2, 0, 0, 0)
        struct.pack_into("<IIQQQQQQ", b, 0x40, 1, 5, 0, 0, 0, 0x900, 0x900, 0x10000)            # code: file 0..0x900 at 0
        struct.pack_into("<IIQQQQQQ", b, 0x78, 1, 6, 0x980, 0x10980, 0x10980, 0x180, 0x200, 0x10000)  # data: file 0x980 at 0x10980
        b[0x980:0xB00] = bytes(range(0x80)) * 3
        return bytes(b)

    def test_the_tail_holds_the_files_bytes(self):
        s = R.Stock(self.elf())
        self.assertEqual(s.at(0x8F0, 0x10), bytes(0x10), "the code's own bytes")
        self.assertEqual(s.at(0x900, 0x80), bytes(0x80), "the file's bytes between the segments")
        self.assertEqual(s.at(0x980, 8), bytes(range(8)), "the next segment's first bytes, as the page holds them")
        self.assertEqual(s.at(0xAF8, 0x10), bytes(range(0x78, 0x80)) + bytes(8), "past the file's end: zeros")
        self.assertEqual(s.at(0x10B00, 0x80), bytes(0x80), "the data segment's zero-filled part")
        with self.assertRaises(C.Refused):
            s.at(0xFFC, 8)                                       # across the end of the page


def own_places(inputs):
    """The places of a second feature: beside the first one's, since two features of a camera never write the same byte (check)."""
    ops = inputs["modules"][0]["ops"]
    ops[1]["addr"], ops[2]["addr"] = hex(M.ITEM + 8), hex(TAIL + 0x20)
    ops[5].update(addr=hex(M.OPENER_SLOT), old={"file": "appFw.so", "off": hex(M.OPENER)})


class Card(M.MadeUpCamera):
    def setUp(self):
        super().setUp()
        write(self.inputs_file, C.dumps(records_inputs()))
        rc, out, err = M.recipe_build(C.load_recipe(FEATURE), "build", M.CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)
        self.assertEqual((rc, err), (0, ""), out)

    def card(self, features, **kw):
        return K.card_source(M.MODEL, M.FIRMWARE, features, **kw)

    def test_blocks_are_placed_and_records_become_slot_places(self):
        src, used = self.card(["big6", FEATURE], sequence=3, made_utc=7)
        self.assertEqual(used, {"code": 8192, "data": 4096})
        t = src["targets"][0]
        self.assertEqual((t["model"], t["firmware"], t["core_api_min"]), (M.MODEL, M.VERSION_TXT, 1))
        self.assertEqual([m["name"] for m in t["modules"]], ["big6-test1-v1", "test-records-v1"])
        # Each module takes its feature's class and when (feature.toml).
        self.assertEqual([(m["class"], m["when"]) for m in t["modules"]], [("data", ["session"]), ("code", ["session"])])
        ops = t["modules"][1]["ops"]
        self.assertEqual((ops[3]["file"], ops[3]["addr"]), (".code", "0x0"))
        self.assertEqual((ops[4]["file"], ops[4]["addr"]), (".code", "0x1004"))
        self.assertEqual(ops[5]["new"], {"file": ".code", "off": "0x20"})
        self.assertEqual((ops[6]["file"], ops[6]["new"]), (".code", {"file": ".data", "off": "0x0"}))
        self.assertNotIn("alloc", str(src))

    def test_a_second_feature_gets_the_next_pages(self):
        twin = self.root / "features" / "open-gate-menu"
        inputs = records_inputs(design="twin_v1")
        inputs["modules"][0]["name"] = "twin_v1"
        own_places(inputs)
        write(self.inputs_file, C.dumps(inputs))
        rc, out, err = M.recipe_build(C.load_recipe(twin.name), "build", M.CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)
        self.assertEqual(rc, 0, err)
        src, used = self.card([FEATURE, "open-gate-menu"])
        self.assertEqual(used, {"code": 16384, "data": 8192})
        ops = src["targets"][0]["modules"][1]["ops"]
        self.assertEqual((ops[3]["addr"], ops[5]["new"]["off"], ops[6]["addr"], ops[6]["new"]["off"]), ("0x2000", "0x2020", "0x2010", "0x1000"))

    def test_each_features_choice_gets_the_cards_next_number(self):
        def with_choice(design, feature, place):
            i = records_inputs(design=design)
            i["modules"] = [{"name": design + "_a", "kind": "app-code", "ops": [
                {"op": "when", "space": "app", "file": "appFw.so", "addr": "0x900", "bytes": "0100", "choice": "video"},
                {"op": "write", "space": "app", "file": "appFw.so", "addr": place, "new": "0102"}]},
                {"name": design + "_b", "kind": "app-code", "ops": [
                    {"op": "when", "space": "app", "file": "appFw.so", "addr": "0x900", "bytes": "0200", "choice": "video"},
                    {"op": "write", "space": "app", "file": "appFw.so", "addr": place, "new": "0103"}]}]
            i["allocs"] = []
            write(self.inputs_file, C.dumps(i))
            rc, _, err = M.recipe_build(C.load_recipe(feature), "build", M.CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)
            self.assertEqual(rc, 0, err)
        with_choice("one_v1", FEATURE, hex(M.ITEM + 4))
        with_choice("two_v1", "open-gate-menu", hex(M.ITEM + 8))
        src, _ = self.card([FEATURE, "open-gate-menu"])
        t = src["targets"][0]
        self.assertEqual([m["ops"][0]["choice"] for m in t["modules"]], [1, 1, 2, 2])
        self.assertEqual(t["core_api_min"], 2, "a card with a choice needs core API 2")

    def test_the_card_builds_and_passes_the_cameras_check(self):
        src, _ = self.card(["big6", FEATURE], sequence=3, made_utc=7)
        seed = bytes(range(32))
        data = alb.build(src, seed)
        policy = {"model": M.MODEL, "firmware": M.VERSION_TXT, "core_api": 4, "windows": [], "app_files": ["appFw.so", ".code", ".data"]}
        self.assertEqual(alb.REASONS[alb.check(data, alb.public_key(seed), policy)], "OK")
        rc, out, err = run("card", M.CAMERA, "--features", "big6,%s" % FEATURE, "--sequence", "3", "--made-utc", "7", "--out", self.repo / "src.json")
        self.assertEqual((rc, err), (0, ""), out)
        self.assertEqual(C.load_json(self.repo / "src.json"), src)

    def test_what_no_loader_would_take_is_refused(self):
        with self.assertRaises(K.Refused) as e:
            self.card(["big6", "no-such-feature"])
        self.assertIn("has no no-such-feature", str(e.exception))
        with self.assertRaises(K.Refused):
            self.card(["big6", "big6"])
        big = records_inputs(allocs=[{"name": "code", "slot": "code", "bytes": 0x10000, "align": 4096},
                                     {"name": "data", "slot": "data", "bytes": 4096, "align": 4096}])
        write(self.inputs_file, C.dumps(big))
        M.recipe_build(C.load_recipe(FEATURE), "build", M.CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)
        with self.assertRaises(K.Refused) as e:
            self.card([FEATURE])
        self.assertIn("of the code slot", str(e.exception))

    def test_a_coprocessor_write_outside_the_bodys_windows_is_refused(self):
        cp = records_inputs(core_api_min=4)
        cp["modules"][0]["ops"].append({"op": "write", "space": "cp", "addr": "0x1000", "old": "00", "new": "01"})
        write(self.inputs_file, C.dumps(cp))
        rc, _, err = M.recipe_build(C.load_recipe(FEATURE), "build", M.CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)
        self.assertEqual(rc, 0, err)
        with self.assertRaises(K.Refused) as e:
            self.card([FEATURE])
        self.assertIn("in none of", str(e.exception))

    def test_slot_room_is_the_least_of_the_core_and_every_newer_one(self):
        self.assertEqual(K.slot_room(1), {"code": 61440, "data": 16384})
        self.assertEqual(K.slot_room(2), {"code": 61440, "data": 16384})
        self.assertEqual(K.slot_room(3), {"code": 61440, "data": 1044480})
        self.assertEqual(K.slot_room(4), {"code": 61440, "data": 1044480})


class Importer(M.MadeUpCamera):
    """import_design.convert on a source shaped as the loader's converters make it (menu_bundle.source)."""

    def source(self, **change):
        mod = {"name": "made-up-v1", "class": "code", "kind": "app-code", "when": ["session"], "ops": [
            {"op": "when", "space": "app", "file": "appFw.so", "addr": "0x900", "bytes": "7c000000", "choice": 1},
            {"op": "guard", "space": "app", "file": "appFw.so", "addr": "0x0", "bytes": self.data[:16].hex()},
            {"op": "write", "space": "app", "file": "appFw.so", "addr": hex(M.ITEM + 4), "old": self.data[M.ITEM + 4:M.ITEM + 6].hex(), "new": "0102"},
            {"op": "write", "space": "app", "file": ".code", "addr": "0x0", "old": "00" * 8, "new": "11" * 8},
            {"op": "write", "space": "app", "file": ".code", "addr": "0x18", "old": "00" * 0x1000, "new": "22" * 0x1000},
            {"op": "ptr", "space": "app", "file": ".code", "addr": "0x10", "old": {"off": 0}, "new": {"file": ".data", "off": 0}},
            {"op": "ptr", "space": "app", "file": "appFw.so", "addr": hex(RELOC), "old": {"file": "appFw.so", "off": RELOC_ADDEND},
             "new": {"file": ".code", "off": 0x20}},
            {"op": "guard", "space": "cp", "addr": "0x1000", "bytes": "0102"},
        ]}
        mod.update(change)
        return {"targets": [{"core_api_min": 4, "modules": [mod]}]}

    def test_a_source_becomes_records_inputs(self):
        stock = R.Stock(self.data)
        modules, allocs = I.convert(self.source(), stock)
        self.assertEqual(allocs, [{"name": "code", "slot": "code", "bytes": 8192, "align": 4096},
                                  {"name": "data", "slot": "data", "bytes": 4096, "align": 4096}])
        m = modules[0]
        self.assertEqual((list(m), m["name"]), (["name", "kind", "ops"], "made_up_v1"))
        self.assertEqual(m["ops"][0]["choice"], "video", "the converters' only choice is the video system")
        ops = m["ops"][1:]
        self.assertEqual(ops[0], {"op": "guard", "space": "app", "file": "appFw.so", "addr": "0x0", "len": 16})
        self.assertEqual(ops[1], {"op": "write", "space": "app", "file": "appFw.so", "addr": hex(M.ITEM + 4), "new": "0102"})
        self.assertEqual(ops[2], {"op": "write", "space": "app", "alloc": "code", "addr": "0x0", "new": "11" * 8})
        self.assertEqual(ops[4]["new"], {"alloc": "data", "off": "0x0"})
        self.assertEqual(ops[5]["old"], {"file": "appFw.so", "off": hex(RELOC_ADDEND)})
        self.assertEqual(ops[6], {"op": "guard", "space": "cp", "addr": "0x1000", "bytes": "0102"})
        inputs = {"design": "made_up_v1", "design_build": None, "from": "test", "core_api_min": 4, "allocs": allocs, "modules": modules, "note": ""}
        R.check_inputs(inputs)
        R.verify(inputs, {"appFw.so": self.data})

    def test_what_is_not_the_files_is_refused(self):
        stock = R.Stock(self.data)
        bad_guard = self.source()
        bad_guard["targets"][0]["modules"][0]["ops"][1]["bytes"] = "00" * 16
        bad_old = self.source()
        bad_old["targets"][0]["modules"][0]["ops"][2]["old"] = "ffff"
        bad_ptr = self.source()
        bad_ptr["targets"][0]["modules"][0]["ops"][6]["old"]["off"] = 0x901
        slot_not_zero = self.source()
        slot_not_zero["targets"][0]["modules"][0]["ops"][3]["old"] = "01" + "00" * 7
        other_file = self.source()
        other_file["targets"][0]["modules"][0]["ops"][2]["file"] = "libmpr.so"
        for what, src in (("a guard", bad_guard), ("a write's old bytes", bad_old), ("a pointer's old value", bad_ptr),
                          ("a slot write over bytes not zero", slot_not_zero), ("a place in another file", other_file)):
            with self.subTest(what), self.assertRaises(K.Refused):
                I.convert(src, stock)


if __name__ == "__main__":
    unittest.main()
