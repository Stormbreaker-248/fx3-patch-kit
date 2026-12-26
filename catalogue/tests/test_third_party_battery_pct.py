# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>
# Copyright (C) 2026 Maximapple

"""Unit tests for the third-party-battery-pct recipe (standard library only, synthetic ELFs)."""

import copy
import hashlib
import importlib.util
import re
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

CATALOGUE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CATALOGUE / "tools"))

import catalib  # noqa: E402


def _load_recipe(catalogue=CATALOGUE):
    path = catalogue / "features" / "third-party-battery-pct" / "recipe.py"
    spec = importlib.util.spec_from_file_location("recipe_third_party_battery_pct", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _make_elf(size=0x4000):
    buf = bytearray(size)
    buf[0:16] = bytes.fromhex("7f454c46020101030000000000000000")
    struct.pack_into("<HHIQQQIHHHHHH", buf, 16, 3, 183, 1, 0, 0x40, 0, 0, 64, 56, 1, 0, 0, 0)
    struct.pack_into("<IIQQQQQQ", buf, 0x40, 1, 5, 0, 0, 0, size, size, 0x1000)
    return buf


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


class TestThirdPartyBatteryPctRecipe(unittest.TestCase):
    def setUp(self):
        self.mod = _load_recipe()

    def _build_fixture(self, variant="pct_12"):
        v = self.mod.VARIANTS[variant]
        buf = _make_elf(0x4000)
        addrs = [0x1100 + 0x20 * k for k in range(len(v["pct_imms"]))]
        for k, (va, imm) in enumerate(zip(addrs, v["pct_imms"])):
            reg = 21 if k % 2 == 0 else 0
            struct.pack_into("<I", buf, va, 0x39400000 | (imm << 10) | (3 << 5) | reg)
        inp = {"design": "battpct_only_%s_t" % variant, "variant": variant, "pct_sites": [hex(x) for x in addrs]}
        return buf, inp

    def test_all_variants_roundtrip_and_encode_mov_zero(self):
        for variant in ("pct_12", "pct_12_48", "pct_10", "pct_2"):
            buf, inp = self._build_fixture(variant)
            self.mod.verify(inp, {"appFw.so": bytes(buf)})
            mods = self.mod.modules(inp, _elf_reader(buf))
            self.assertEqual(mods[0]["kind"], "app-code")
            self.assertEqual(mods, self.mod.modules(inp, _recorded_reader(mods[0]["ops"])))
            writes = [op for op in mods[0]["ops"] if op["op"] == "write"]
            self.assertEqual(len(writes), len(self.mod.VARIANTS[variant]["pct_imms"]))
            for k, w in enumerate(writes):
                exp_reg = 21 if k % 2 == 0 else 0
                self.assertEqual(w["new"], struct.pack("<I", 0x52800000 | exp_reg).hex())

    def test_refuses_bad_imm_overlap_and_unknown_variant(self):
        buf, inp = self._build_fixture("pct_12")
        bad = bytearray(buf)
        struct.pack_into("<I", bad, 0x1100, 0x39400000 | (0x48 << 10) | 21)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(inp, {"appFw.so": bytes(bad)})

        overlap = dict(inp, pct_sites=["0x1100", "0x1102"] + inp["pct_sites"][2:])
        struct.pack_into("<I", buf, 0x1102, 0x39400000 | (0x48 << 10) | 0)
        with self.assertRaises(catalib.Refused):
            self.mod.verify(overlap, {"appFw.so": bytes(buf)})

        with self.assertRaises(catalib.Refused):
            self.mod.verify(dict(inp, variant="unknown"), {"appFw.so": bytes(buf)})

    def test_the_variants_of_words_alone_take_nothing_from_the_loader(self):
        for variant in ("pct_12", "pct_12_48", "pct_10", "pct_2"):
            _buf, inp = self._build_fixture(variant)
            self.assertEqual(self.mod.target_extra(inp), {})


class TestEveryScreen(unittest.TestCase):
    """Variant pct_3_screens: the block, its records and its refusals, on the catalogue's own files. The camera's code is not here: that
    the places are Sony's is `catalogue.py check --firmware-root`, what the block does on a screen is src/emu_battery.py."""

    def setUp(self):
        self.mod = _load_recipe()
        self.B = self.mod.battery_screens
        self.files = {}
        for vd in catalib.version_dirs():
            path = vd / "third-party-battery-pct.json"
            doc = catalib.load_json(path) if path.is_file() else None
            if doc and doc["inputs"].get("variant") == self.B.VARIANT:
                self.files["%s/%s" % (doc["model"], doc["firmware"])] = doc
        self.inputs = copy.deepcopy(self.files["ILME-FX3A/2.02"]["inputs"])

    def test_the_bodies(self):
        # local change (FX3 Patch Kit): not on the FX3, whose own third-party-battery writes the same places
        self.assertEqual(sorted(self.files), ["ILME-FX30/6.01", "ILME-FX3A/2.02"])
        self.assertTrue((CATALOGUE / "cameras" / "ILME-FX3" / "7.02" / "third-party-battery.json").is_file())
        self.assertEqual(len({doc["inputs"]["block"]["code"] for doc in self.files.values()}), 1)          # one source, one block

    def test_what_is_written_and_in_which_order(self):
        for name, doc in self.files.items():
            i, (module,) = doc["inputs"], doc["target"]["modules"]
            writes = [o for o in module["ops"] if o["op"] != "guard"]
            code, = doc["target"]["allocs"]
            self.assertEqual((code["slot"], code["bytes"]), ("code", len(i["block"]["code"]) // 2), name)
            self.assertLessEqual(code["bytes"], 4096, name)
            # first the block, then the words, last the two pointers: the changed update before the first display that needs it
            self.assertEqual([(o["op"], o.get("alloc", o.get("file"))) for o in writes],
                             [("write", "code")] * 2 + [("ptr", "code")] + [("write", "appFw.so")] * 3 + [("ptr", "appFw.so")] * 2, name)
            self.assertEqual([o["addr"] for o in writes[3:6]], i["pct_sites"], name)
            for o in writes[3:6]:
                old, new = (struct.unpack("<I", bytes.fromhex(o[k]))[0] for k in ("old", "new"))
                self.assertEqual((old & 0xFFC00000, new), (0x39400000, 0x52800000 | old & 31), name)                 # ldrb wD: mov wD, #0
            for o, k in zip(writes[6:], ("update", "make_picture")):
                self.assertEqual(o, {"op": "ptr", "space": "app", "file": "appFw.so", "addr": i["hooks"][k],
                                     "old": {"file": "appFw.so", "off": i["at"][k]}, "new": {"alloc": "code", "off": i["block"][k]}}, name)
            # what the block finds in its header: where the program is, and the places in the order of battery.c
            self.assertEqual(writes[2]["new"], {"file": "appFw.so", "off": "0x0"}, name)
            places = struct.unpack_from("<%dI" % len(i["at"]), bytes.fromhex(writes[1]["new"]))
            self.assertEqual([hex(v) for v in places], list(i["at"].values()), name)

    def test_no_record_near_sonys_caution(self):
        for name, doc in self.files.items():
            asked = [int(v, 16) for v in doc["inputs"]["caution_left_alone"]]
            self.assertEqual(len(asked), 4, name)
            for o in doc["target"]["modules"][0]["ops"]:
                if "file" in o:
                    at, n = int(o["addr"], 16), 8 if o["op"] == "ptr" else len(o["bytes"] if o["op"] == "guard" else o["old"]) // 2
                    self.assertFalse(any(at < va + 0x100 and va - 0x100 < at + n for va in asked), (name, o["addr"]))

    def test_the_block_and_its_source_agree(self):
        source = self.B.SOURCE.read_text(encoding="utf-8")
        names = re.search(r"enum \{([^}]*MAKE_PICTURE.*?)\};", source, re.S).group(1)
        names = re.findall(r"\b([A-Z_]+)\b(?=,)", re.sub(r"/\*.*?\*/", "", names, flags=re.S))
        self.assertEqual([n.lower() for n in names], self.B.AT)
        for name, doc in self.files.items():
            self.assertEqual(doc["inputs"]["block"]["source"], self.B.source_id(), name)

    def test_a_copy_of_the_catalogue_uses_its_own_source(self):
        """the other tests run on copies of the catalogue, several in one process: each recipe has the src/ beside it, not the first one's"""
        with tempfile.TemporaryDirectory() as td:
            there = Path(td).resolve() / "catalogue"
            for part in ("tools", "features/third-party-battery-pct"):
                shutil.copytree(CATALOGUE / part, there / part, ignore=shutil.ignore_patterns("__pycache__"))
            copied, source = _load_recipe(there), there / "features/third-party-battery-pct/src/battery.c"
            self.assertEqual(copied.battery_screens.SOURCE, source)
            copied.battery_screens.check_shape(self.inputs)
            source.write_bytes(source.read_bytes() + b"/* another source */\n")
            with self.assertRaisesRegex(catalib.Refused, "not the source"):
                copied.battery_screens.check_shape(self.inputs)
        self.B.check_shape(self.inputs)                                    # the copy is gone: the first one still has its own

    def test_refuses_inputs_of_another_shape(self):
        self.B.check_shape(self.inputs)
        code = self.inputs["block"]["code"]
        for change in (lambda i: i.update(more=1), lambda i: i.pop("header_screens"), lambda i: i["hooks"].pop("update"),
                       lambda i: i["at"].pop("foreign"), lambda i: i["at"].update(place="0x01"), lambda i: i["caution_left_alone"].pop(),
                       lambda i: i["block"].update(source="0" * 64), lambda i: i["block"].update(code="00000000" + code[8:]),
                       lambda i: i["block"].update(code=code[:32] + "01" + code[34:]), lambda i: i["block"].update(code=code + "00" * 4096),
                       lambda i: i["block"].update(code=code[:-8]), lambda i: i["block"].update(update="0x20"),
                       lambda i: i["block"].update(make_picture=hex(len(code) // 2))):
            i = copy.deepcopy(self.inputs)
            change(i)
            with self.assertRaises(catalib.Refused):
                self.B.check_shape(i)

    def test_every_place_is_compared_with_the_cameras_file(self):
        found = {k: v for k, v in self.inputs.items() if k not in ("design", "variant", "block")}
        with mock.patch.object(self.B, "find", return_value=copy.deepcopy(found)):
            self.B.verify(self.inputs, {"appFw.so": b""})
            for change in (lambda i: i["pct_sites"].reverse(), lambda i: i["hooks"].update(update="0x41ce620"), lambda i: i["at"].update(percent="0x831dda0"),
                           lambda i: i["caution_left_alone"].reverse(), lambda i: i.update(header_screens=192)):
                i = copy.deepcopy(self.inputs)
                change(i)
                with self.assertRaises(catalib.Refused):
                    self.B.verify(i, {"appFw.so": b""})
        # and a place in Sony's caution is refused even where the file agrees with it
        i = copy.deepcopy(self.inputs)
        i["at"]["place"] = i["caution_left_alone"][0]
        with mock.patch.object(self.B, "find", return_value={k: v for k, v in i.items() if k in found}):
            with self.assertRaisesRegex(catalib.Refused, "caution"):
                self.B.verify(i, {"appFw.so": b""})

    def test_a_routine_is_known_by_its_code_and_not_by_its_place(self):
        """made-up code: adrp x0; add x0, x0, #low; ldr w1, [x0, #field]; adrp x2; ldr w3, [x2, #load]; bl out; b +4; add w1, w1, #one; ret"""
        def code(page=1, low=0x10, field=4, load=3, call=0x40, jump=1, one=1):
            return struct.pack("<9I", 0x90000000 | page << 29, 0x91000000 | low << 10, 0xB9400001 | field << 10, 0x90000002 | page << 29,
                               0xB9400043 | load << 10, 0x94000000 | call, 0x14000000 | jump, 0x11000021 | one << 10, 0xD65F03C0)

        def program(*at_code):
            buf = _make_elf()
            for at, c in at_code:
                buf[at:at + len(c)] = c
            return catalib.Elf(bytes(buf))
        n, name = len(code()), "made up"
        want = hashlib.sha256(self.B.plain(program((0x1000, code())), 0x1000, n)).hexdigest()
        table = {name: (n, n - 8, code()[-8:].hex(), want)}
        self.assertEqual(self.B.routine(program((0x1000, code())), name, table), 0x1000)
        # at another place, with every address in it another one
        self.assertEqual(self.B.routine(program((0x2040, code(page=3, low=0x888, load=9, call=0x77))), name, table), 0x2040)
        # not there; another field, jump or number in it; there twice
        for wrong in (program(), program((0x1000, code(field=5))), program((0x1000, code(jump=2))), program((0x1000, code(one=2))),
                      program((0x1000, code()), (0x2000, code()))):
            with self.assertRaises(catalib.Refused):
                self.B.routine(wrong, name, table)

    def test_a_value_is_read_from_the_function_that_names_it(self):
        buf = _make_elf(0x4000)
        struct.pack_into("<IIQQQQQQ", buf, 0x40, 1, 5, 0, 0, 0, 0x4000, 0x8000, 0x1000)            # memory past the file: there the values are
        # adrp x0, 0x5000 (from 0x1000); add x0, x0, #0x234; add x0, x0, #1, lsl #12; add x0, x0, #8; ret
        struct.pack_into("<5I", buf, 0x1000, 0x90000020, 0x9108D000, 0x91400400, 0x91002000, 0xD65F03C0)
        self.assertEqual(self.B.item(catalib.Elf(bytes(buf)), 0x1000), 0x623C)
        for at, w in ((0x1000, 0x90000000), (0x100C, 0x91402000), (0x1010, 0xD503201F)):           # a value in the file itself; another shape of code
            other = bytearray(buf)
            struct.pack_into("<I", other, at, w)
            with self.assertRaises(catalib.Refused):
                self.B.item(catalib.Elf(bytes(other)), 0x1000)


if __name__ == "__main__":
    unittest.main()
