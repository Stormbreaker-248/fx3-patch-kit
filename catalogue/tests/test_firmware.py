# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""The parts of the tools that read a camera's own files, run on a made-up camera (made_up_firmware.py): `catalogue.py firmware`,
the recipe's `build`, `catalogue.py check --firmware-root`, and catalib's ELF reader. No firmware file is needed.

This is also where the limit of the check without firmware is written down. A guard's stock bytes, and firmware.toml's size and
paths, are recorded nowhere else in the catalogue, so only the check with --firmware-root can tell that one was changed.

    python -m unittest discover -s catalogue/tests
"""

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import made_up_firmware as M  # noqa: E402
from support import C, run, write  # noqa: E402

NOT_MADE = "not what the recipe makes from its inputs"


class FirmwareCommand(M.MadeUpCamera):
    def test_made_up_camera_checks_clean_with_and_without_its_files(self):
        self.assert_clean()
        rc, out, _ = run("check")
        self.assertIn("1 camera firmware(s), 1 feature file(s), 0 run record(s); checked without the firmware", out)
        self.assert_clean("--firmware-root", self.updates)
        rc, out, _ = run("check", "--firmware-root", self.updates)
        self.assertIn("every feature file made again from the camera's own files", out)

    def test_firmware_toml_names_the_file_by_size_and_sha256(self):
        fw = C.load_toml(self.root / self.firmware_toml)
        self.assertEqual((fw["model"], fw["firmware"], fw["version_txt"], fw["version_txt_path"], fw["extracted_as"]),
                         (M.MODEL, M.FIRMWARE, M.VERSION_TXT, "dev/version.txt", M.EXTRACTED_AS))
        self.assertEqual(fw["files"], {"appFw.so": {"sha256": hashlib.sha256(self.data).hexdigest(), "size": len(self.data),
                                                    "update_path": "lib/appFw.so"}})
        self.assertEqual(C.sha256_file(self.app_fw), fw["files"]["appFw.so"]["sha256"])
        self.assertNotIn(b"\r", (self.root / self.firmware_toml).read_bytes())

    def test_running_it_again_changes_nothing(self):
        before = (self.root / self.firmware_toml).read_bytes()
        rc, out, _ = run("firmware", M.CAMERA, "--firmware", self.update, "--extracted-as", M.EXTRACTED_AS, "--file", "appFw.so")
        self.assertEqual(rc, 0)
        self.assertIn("%s: unchanged" % self.firmware_toml, out)
        self.assertEqual((self.root / self.firmware_toml).read_bytes(), before)

    def test_a_file_already_listed_stays_listed(self):
        (self.update / "lib" / "other.so").write_bytes(b"other")
        rc, out, _ = run("firmware", M.CAMERA, "--firmware", self.update, "--extracted-as", M.EXTRACTED_AS, "--file", "other.so=lib/other.so")
        self.assertEqual(rc, 0)
        files = C.load_toml(self.root / self.firmware_toml)["files"]
        self.assertEqual(sorted(files), ["appFw.so", "other.so"])
        self.assertEqual(files["other.so"], {"sha256": hashlib.sha256(b"other").hexdigest(), "size": 5, "update_path": "lib/other.so"})
        self.assert_clean("--firmware-root", self.updates)

    def test_the_updaters_own_copies_are_passed_over(self):
        for decoy in ("_updater/lib/appFw.so", "initrd/dev/version.txt"):
            write(self.update / decoy, "not the camera's\n")
        rc, out, err = run("firmware", M.CAMERA, "--firmware", self.update, "--extracted-as", M.EXTRACTED_AS, "--file", "appFw.so")
        self.assertEqual((rc, err), (0, ""))
        self.assertIn("unchanged", out)

    def test_two_copies_of_a_file_must_be_told_apart(self):
        (self.update / "lib2").mkdir()
        (self.update / "lib2" / "appFw.so").write_bytes(self.data)
        rc, out, err = run("firmware", M.CAMERA, "--firmware", self.update, "--extracted-as", M.EXTRACTED_AS, "--file", "appFw.so")
        self.assertEqual(rc, 1)
        self.assertIn("REFUSED: 2 copies of appFw.so", err)
        self.assertIn("--file appFw.so=PATH", err)
        rc, out, err = run("firmware", M.CAMERA, "--firmware", self.update, "--extracted-as", M.EXTRACTED_AS, "--file", "appFw.so=lib/appFw.so")
        self.assertEqual((rc, err), (0, ""))

    def test_a_version_txt_that_is_no_version_line_is_refused(self):
        before = (self.root / self.firmware_toml).read_bytes()
        write(self.update / "dev" / "version.txt", "this is not a version line\n")
        rc, out, err = run("firmware", M.CAMERA, "--firmware", self.update, "--extracted-as", M.EXTRACTED_AS, "--file", "appFw.so")
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("not a camera version line", err)
        self.assertEqual((self.root / self.firmware_toml).read_bytes(), before)

    def test_a_camera_must_be_named_as_model_and_firmware(self):
        before = sorted(self.rel(p) for p in self.root.rglob("*"))
        for spec in ("TEST-1", "TEST-1/1", "TEST-1/1.0", "TEST-1/1.00/x", "TEST 1/1.00", "cameras/TEST-1/1.00",
                     "../1.00", "./1.00", ".../1.00", "/../1.00"):
            with self.subTest(camera=spec):
                rc, out, err = run("firmware", spec, "--firmware", self.update, "--extracted-as", M.EXTRACTED_AS, "--file", "appFw.so")
                self.assertEqual((rc, out), (1, ""))
                self.assertIn("name a camera and firmware as MODEL/FIRMWARE", err)
                with self.assertRaises(C.Refused):                           # the recipe's build names its camera the same way
                    M.recipe_build(self.mod, "build", spec, "--firmware", self.update, "--inputs", self.inputs_file)
        self.assertEqual(sorted(self.rel(p) for p in self.root.rglob("*")), before)      # and nothing was written anywhere

    def test_a_new_firmware_needs_at_least_one_file(self):
        rc, out, err = run("firmware", M.MODEL + "/2.00", "--firmware", self.update, "--extracted-as", "test1_200")
        self.assertEqual(rc, 1)
        self.assertIn("name at least one file", err)
        self.assertFalse((self.root / "cameras" / M.MODEL / "2.00").exists())

    def test_camera_toml_is_checked(self):
        family = C.load_toml(self.root / "cameras" / M.MODEL / "camera.toml")["family"]
        cases = [({"id": "Test 1"}, "id must be"), ({"line": "Compact"}, "line must be"), ({"order": 0}, "order must be"),
                 ({"firmware": ["2.00"]}, "firmware 1.00 has a folder but is not in the firmware list"),
                 ({"firmware": []}, "firmware must list"), ({"stage": ""}, "stage must be set"), ({"full_name": None}, "full_name must be set"),
                 ({"kit_version": "1.0"}, "kit_version must be short text, and only with a kit"), ({"colour": "red"}, "unknown keys colour")]
        path = self.root / "cameras" / M.MODEL / "camera.toml"
        for change, words in cases:
            with self.subTest(change=change):
                write(path, M.camera_toml(family, **change))
                rc, out, err = run("check")
                self.assertEqual(rc, 1, out)
                self.assertIn(words, out + err)
        write(path, M.camera_toml(family) + "\n[plans]\nog4k = \"perfect\"\n")
        rc, out, err = run("check")
        self.assertIn("[plans] takes plans.toml's column ids", out + err)
        write(path, M.camera_toml(family) + "\n[plans]\nog4k = \"works\"\n")
        rc, out, err = run("check")
        self.assertEqual(rc, 0, out + err)


class NamesOfABody(M.MadeUpCamera):
    """firmware.toml's `names`: every name the update's own stored-settings files give the body, when they give more than its
    model. One update can serve several product names, and a camera says the one it was sold as."""

    NAMES = 'names = ["TEST-1", "TEST-1T", "TEST-1V"]'

    def presets(self, **folders):
        for folder, words in folders.items():
            f = self.update / "update" / "0110_backup" / "SYS" / folder / "A.bin"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"".join(bytes(40) + w.encode("ascii") + bytes(3) for w in words))

    def firmware(self):
        return run("firmware", M.CAMERA, "--firmware", self.update, "--extracted-as", M.EXTRACTED_AS, "--file", "appFw.so")

    def three(self):
        # the model, two more names (one in two folders), and words that are no name of this body: a longer word that only holds
        # the model, a tail in small letters, another product's, and the model as the end of another word
        self.presets(ONE=[M.MODEL], ONEV=[M.MODEL + "V", "OTHER-9", "TEST-1v"], ONET=[M.MODEL + "T"], ONET_B=[M.MODEL + "T", "XTEST-1Q"])
        rc, out, err = self.firmware()
        self.assertEqual(rc, 0, err)
        return out

    def test_no_stored_settings_or_the_model_only_gives_no_names(self):
        self.assertNotIn("names", C.load_toml(self.root / self.firmware_toml))
        self.presets(ONE=[M.MODEL], ONE_B=[M.MODEL])
        rc, out, _ = self.firmware()
        self.assertIn("%s: unchanged" % self.firmware_toml, out)
        self.assertNotIn("names", out)
        self.assert_clean("--firmware-root", self.updates)

    def test_every_name_the_stored_settings_give_is_listed_in_order(self):
        out = self.three()
        self.assertIn("%s: written" % self.firmware_toml, out)
        self.assertIn("; names TEST-1, TEST-1T, TEST-1V)", out)
        self.assertEqual(C.load_toml(self.root / self.firmware_toml)["names"], ["TEST-1", "TEST-1T", "TEST-1V"])
        self.assertIn(self.NAMES, (self.root / self.firmware_toml).read_text(encoding="utf-8"))
        self.assert_clean()
        self.assert_clean("--firmware-root", self.updates)
        rc, out, _ = self.firmware()
        self.assertIn("%s: unchanged" % self.firmware_toml, out)

    def test_the_names_are_held_to_the_update(self):
        """A list changed by hand in the tool's own form passes the check without the firmware, as a guard's stock bytes do:
        only the update's own files can say which names they give. With them it is reported."""
        self.three()
        for new, said in (('names = ["TEST-1", "TEST-1K", "TEST-1T", "TEST-1V"]', "firmware.toml says TEST-1, TEST-1K, TEST-1T, TEST-1V"),
                          ('names = ["TEST-1", "TEST-1V"]', "firmware.toml says TEST-1, TEST-1V")):
            with self.subTest(new=new), self.changed():
                self.edit_text(self.firmware_toml, self.NAMES, new)
                self.assert_clean()
                self.assert_problem(self.vd, "the update's stored settings give the names TEST-1, TEST-1T, TEST-1V, " + said,
                                    "--firmware-root", self.updates)
        with self.changed():
            self.edit_text(self.firmware_toml, self.NAMES + "\n", "")
            self.assert_clean()
            self.assert_problem(self.vd, "firmware.toml says TEST-1", "--firmware-root", self.updates)

    def test_a_list_that_is_no_list_of_names_is_a_problem_without_the_firmware_too(self):
        self.three()
        for new in ('names = ["TEST-1V", "TEST-1"]', 'names = ["TEST-1T", "TEST-1V"]', 'names = ["TEST-1"]', 'names = ["TEST-1", "TEST-1", "TEST-1V"]',
                    'names = ["TEST-1", "TEST 1V"]', 'names = "TEST-1V"'):
            with self.subTest(new=new), self.changed():
                self.edit_text(self.firmware_toml, self.NAMES, new)
                self.assert_problem(self.firmware_toml, "names must be two or more names in order, the model among them")

    def test_stored_settings_that_do_not_name_the_model_are_another_cameras(self):
        before = (self.root / self.firmware_toml).read_bytes()
        self.presets(ONEV=[M.MODEL + "V"], ONET=[M.MODEL + "T"])
        rc, out, err = self.firmware()
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("this update's stored settings name TEST-1T, TEST-1V, not TEST-1", err)
        self.assertEqual((self.root / self.firmware_toml).read_bytes(), before)


class RecipeBuild(M.MadeUpCamera):
    def test_feature_file_holds_the_files_own_bytes(self):
        doc = C.load_json(self.root / self.feature_file)
        self.assertEqual(doc["inputs"], M.inputs(self.GUARDS))
        self.assertEqual(doc["files"], {"appFw.so": hashlib.sha256(self.data).hexdigest()})
        self.assertEqual(doc["recipe"], {"file": "features/big6/recipe.py", "version": self.mod.RECIPE["version"], "build": self.mod.RECIPE["build"]})
        self.assertEqual(doc["target"]["version_txt"], M.VERSION_TXT)
        guards, writes = self.ops("guard"), self.ops("write")
        self.assertEqual([int(op["addr"], 16) for op in guards], sorted(int(op["addr"], 16) for op in guards))
        for op in guards:
            at = int(op["addr"], 16)
            self.assertEqual(op["bytes"], self.data[at:at + len(op["bytes"]) // 2].hex())
        self.assertEqual(guards[0]["bytes"], self.data[:16].hex())
        self.assertEqual([op["addr"] for op in writes], [hex(M.ITEM + 4 + M.COLUMN * 14 + n) for n in (6, 7, 11)])
        self.assertTrue(all((op["old"], op["new"]) == ("00", "01") and self.data[int(op["addr"], 16)] == 0 for op in writes))

    def test_building_again_changes_nothing(self):
        before = (self.root / self.feature_file).read_bytes()
        for argv in (["build", M.CAMERA, "--firmware", self.update], ["build", M.CAMERA, "--firmware-root", self.updates],
                     ["build", "--all", "--firmware-root", self.updates]):
            with self.subTest(argv=argv[1:]):
                rc, out, err = M.recipe_build(self.mod, *argv)
                self.assertEqual((rc, err, out), (0, "", "%s: unchanged\n" % self.feature_file))
                self.assertEqual((self.root / self.feature_file).read_bytes(), before)

    def test_build_refuses_inputs_the_file_does_not_confirm(self):
        before = (self.root / self.feature_file).read_bytes()
        write(self.inputs_file, C.dumps(dict(M.inputs(self.GUARDS), data_index=M.DATA_INDEX + 1)))
        rc, out, err = M.recipe_build(self.mod, "build", M.CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("REFUSED: the item's data index is %d" % M.DATA_INDEX, err)
        self.assertEqual((self.root / self.feature_file).read_bytes(), before)

    def test_build_refuses_a_file_that_is_not_the_one_firmware_toml_names(self):
        self.app_fw.write_bytes(self.data[:-1] + b"\x01")
        rc, out, err = M.recipe_build(self.mod, "build", M.CAMERA, "--firmware", self.update)
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("is not the file firmware.toml names (size or SHA-256 differs)", err)

    def test_build_needs_to_know_where_the_firmware_is(self):
        rc, out, err = M.recipe_build(self.mod, "build", M.CAMERA)
        self.assertEqual((rc, out), (1, ""))
        self.assertIn("say where this firmware is on the computer", err)

    def test_table_guards(self):
        write(self.inputs_file, C.dumps(M.inputs("table")))
        rc, out, err = M.recipe_build(self.mod, "build", M.CAMERA, "--firmware", self.update, "--inputs", self.inputs_file)
        self.assertEqual((rc, err), (0, ""))
        self.assertEqual([int(op["addr"], 16) for op in self.ops("guard")], [0, M.TABLE, M.GROUP, M.ITEM])
        self.assert_clean()
        self.assert_clean("--firmware-root", self.updates)


class CheckWithTheFirmware(M.MadeUpCamera):
    """What only the camera's own files can confirm."""

    def other_byte(self, op):
        return ("%02x" % (int(op["bytes"][:2], 16) ^ 1)) + op["bytes"][2:]

    def change_guard_byte(self, n):
        def change(doc):
            op = [op for op in doc["target"]["modules"][0]["ops"] if op["op"] == "guard"][n]
            op["bytes"] = self.other_byte(op)
        self.edit_json(self.feature_file, change)

    def test_changed_guard_byte_is_reported_with_the_firmware(self):
        for n in range(len(self.ops("guard"))):
            with self.subTest(guard=n), self.changed():
                self.change_guard_byte(n)
                self.assert_problem(self.feature_file, NOT_MADE, "--firmware-root", self.updates)
        self.assert_clean("--firmware-root", self.updates)

    def test_changed_guard_byte_passes_the_check_without_the_firmware(self):
        """The limit, written down so that it is not forgotten. Without the firmware the check has nothing to hold a guard's
        stock bytes against: it takes them as the file records them (catalogue.recorded_reader) and says so in its first
        line. A guard with a wrong stock byte can do no harm on a camera, since it refuses there, but the file is no longer
        what the recipe makes. If the check learns to see this without the firmware, turn this test round."""
        self.change_guard_byte(1)
        rc, out, _ = run("check")
        self.assertEqual(rc, 0, out)
        self.assertIn("checked without the firmware (give --firmware-root to remake every file from the camera's own files)", out)

    def test_changed_write_address_is_reported_both_ways(self):
        def change(doc):
            op = [op for op in doc["target"]["modules"][0]["ops"] if op["op"] == "write"][0]
            op["addr"] = hex(int(op["addr"], 16) + 0x100)
        self.edit_json(self.feature_file, change)
        self.assert_problem(self.feature_file, NOT_MADE + " (checked without the firmware)")
        self.assert_problem(self.feature_file, NOT_MADE + ";", "--firmware-root", self.updates)

    def test_inputs_and_records_changed_together_need_the_firmware_to_be_caught(self):
        """Someone moves HOME's item and every record with it, as the recipe would write them if the firmware agreed. Without
        the firmware the file is consistent; with it, the recipe re-reads the place and refuses."""
        step = M.ITEM_BYTES
        moved = dict(M.inputs(self.GUARDS), item=hex(M.ITEM + step), group=dict(M.inputs()["group"], slot=M.SLOT + 1))
        fw = C.load_toml(self.root / self.firmware_toml)
        fake = self.mod.modules(moved, lambda name, va, n: self.data[va:va + n])
        doc = C.load_json(self.root / self.feature_file)
        doc["inputs"], doc["target"]["modules"] = moved, fake
        write(self.root / self.feature_file, C.dumps(doc))
        self.assertEqual(fw["files"]["appFw.so"]["sha256"], doc["files"]["appFw.so"])
        self.assert_clean()
        self.assert_problem(self.feature_file, "the item's data index is", "--firmware-root", self.updates)

    def test_firmware_toml_size_and_paths_are_only_checked_against_the_files(self):
        """firmware.toml's size and paths say where and what the files are on the computer that checks them. Nothing else in
        the catalogue records them, so only the check with the firmware sees a change (the SHA-256 is also in the feature file:
        test_tamper.py)."""
        cases = [("size", lambda: self.edit_text(self.firmware_toml, "size = %d" % len(self.data), "size = %d" % (len(self.data) + 1)),
                  "is not the file firmware.toml names (size or SHA-256 differs)"),
                 ("update_path", lambda: self.edit_text(self.firmware_toml, 'update_path = "lib/appFw.so"', 'update_path = "lib/other.so"'),
                  "appFw.so not found at"),
                 ("extracted_as", lambda: self.edit_text(self.firmware_toml, 'extracted_as = "%s"' % M.EXTRACTED_AS, 'extracted_as = "other"'),
                  "appFw.so not found at"),
                 ("version_txt_path", lambda: self.edit_text(self.firmware_toml, 'version_txt_path = "dev/version.txt"',
                                                              'version_txt_path = "dev/other.txt"'), self.vd)]
        for name, change, saying in cases:
            with self.subTest(value=name), self.changed():
                change()
                self.assert_clean()
                self.assert_problem(self.vd, saying, "--firmware-root", self.updates)

    def test_a_changed_firmware_file_is_reported(self):
        for name, data in (("one byte", self.data[:0x900] + b"\x01" + self.data[0x901:]), ("one byte more", self.data + b"\x00"),
                           ("empty", b"")):
            with self.subTest(change=name):
                self.app_fw.write_bytes(data)
                self.assert_problem(self.vd, "is not the file firmware.toml names (size or SHA-256 differs)", "--firmware-root", self.updates)
        self.app_fw.unlink()
        self.assert_problem(self.vd, "appFw.so not found at", "--firmware-root", self.updates)
        self.assert_clean()                                                  # the catalogue itself is as it was

    def test_another_version_txt_is_reported(self):
        write(self.update / "dev" / "version.txt", "00000_0.0000000001\n")
        self.assert_problem(self.vd, "version.txt reads 00000_0.0000000001, firmware.toml says " + M.VERSION_TXT,
                            "--firmware-root", self.updates)

    def test_a_firmware_root_without_this_firmware_is_reported(self):
        self.assert_problem(self.vd, "appFw.so not found at", "--firmware-root", self.repo / "nothing here")


class Recipe(unittest.TestCase):
    """The Big 6 recipe refuses inputs that the file does not confirm. Each case changes one input, or one thing in the file."""

    @classmethod
    def setUpClass(cls):
        cls.mod = C.load_recipe(M.FEATURE)

    def verify(self, inputs=None, change=None, **more):
        i = dict(inputs or M.inputs(), **more)
        self.mod.verify(i, {"appFw.so": M.app_fw(self.mod, change)})

    def refused(self, saying, **kw):
        with self.assertRaises(C.Refused) as caught:
            self.verify(**kw)
        self.assertIn(saying, str(caught.exception))

    def test_the_made_up_file_passes(self):
        self.verify()
        self.verify(M.inputs("table"))
        self.verify(group=None)

    def test_inputs_the_file_does_not_confirm(self):
        i = M.inputs()
        for name, saying, more in (
            ("another column", "the menu's class lookup gives column %d" % M.COLUMN, {"column": 0}),
            ("another class", "the menu's class lookup gives column 0", {"menu_class": dict(i["menu_class"], feature_index=0)}),
            ("a class with no column of its own", "the menu's class lookup gives column %d" % M.DEFAULT_COLUMN,
             {"menu_class": dict(i["menu_class"], feature_index=4)}),
            ("more columns", "the class lookup's widest column says %d columns" % M.COLUMNS, {"columns": M.COLUMNS + 1}),
            ("another getter", "is not the menu_item getter", {"menu_class": dict(i["menu_class"], getter=hex(M.GETTER + 4))}),
            ("another call site", "is not a call to the getter", {"menu_class": dict(i["menu_class"], column_site=hex(M.COLUMN_SITE + 4))}),
            ("another leaf number", "the item's data index is %d" % M.DATA_INDEX, {"data_index": M.DATA_INDEX + 1}),
            ("the item next door", "the item's data index is 102", {"item": hex(M.ITEM + M.ITEM_BYTES)}),
            ("another column for HOME", "HOME's key types are not", {"fx2_column": 2}),
            ("another Movie Shooting item", "Movie Shooting's key types in column", {"movie_item": hex(M.ITEM - M.ITEM_BYTES)}),
            ("another group", "the group header at", {"group": dict(i["group"], menu_group=M.MENU_GROUP + 1)}),
            ("another count", "the group header at", {"group": dict(i["group"], count=M.COUNT + 1)}),
            ("another slot", "the group header at", {"group": dict(i["group"], slot=M.SLOT - 1)}),
            ("another leaf", "the leaf's press / release events are not", {"leaf": hex(M.LEAF + 4)}),
            ("other events", "the leaf's press / release events are not", {"events": [hex(M.EVENTS[1]), hex(M.EVENTS[0])]}),
            ("another opener", "is not in handler-table slot", {"opener": hex(M.OPENER + 4)}),
            ("another slot for the opener", "is not in handler-table slot", {"opener_slot": hex(M.OPENER_SLOT + 8)}),
            ("another model id", "the opener does not build", {"model_id": hex(M.MODEL_ID + 1)}),
            ("an address that is no address", "must be a 0x... address", {"item": str(M.ITEM)}),
            ("a design build id that is none", "inputs.design_build: 32 hex digits", {"design_build": "mine"}),
            ("guards of its own", "inputs.guards must be", {"guards": "mine"}),
            ("an unknown input", "inputs: keys must be exactly", {"mine": 1}),
            ("a wrong type", "inputs.column has the wrong type", {"column": "3"}),
            ("true for a number", "inputs.column has the wrong type", {"column": True}),
        ):
            with self.subTest(case=name):
                self.refused(saying, **more)
        self.refused("the custom-key table at", inputs=dict(M.inputs("table"), table={"addr": hex(M.TABLE), "tabs": M.TABS + 1}))
        self.refused("'table' guards need inputs.table and inputs.group", inputs=dict(M.inputs("table"), group=None))
        self.refused("'neighbours' guards take no inputs.table", table={"addr": hex(M.TABLE), "tabs": M.TABS})

    def test_a_file_that_is_not_as_the_recipe_expects(self):
        site = M.ITEM + 4 + M.COLUMN * 14 + self.mod.TYPE_OFF[0xE]
        for name, saying, change in (
            ("HOME already on in the body's column", "HOME's key types are not", lambda b: b.__setitem__(site, 1)),
            ("HOME off in the FX2's column", "HOME's key types are not",
             lambda b: b.__setitem__(M.ITEM + 4 + M.FX2_COLUMN * 14 + self.mod.TYPE_OFF[0x13], 0)),
            ("HOME on for a second key type", "HOME's key types are not",
             lambda b: b.__setitem__(M.ITEM + 4 + M.FX2_COLUMN * 14 + self.mod.TYPE_OFF[0xE], 1)),
            ("a neighbour that is no custom-key item", "next to HOME is not a custom-key item",
             lambda b: b.__setitem__(M.ITEM + M.ITEM_BYTES + 4, 3)),
            ("Movie Shooting without one of its key types", "Movie Shooting's key types in column",
             lambda b: b.__setitem__(M.MOVIE_ITEM + 4 + M.COLUMN * 14 + self.mod.TYPE_OFF[0xF], 0)),
            ("the leaf not shown in the body's column", "the HOME leaf is not shown in column",
             lambda b: b.__setitem__(M.LEAF + 0x2C + 2 * M.COLUMN, 0)),
            ("the opener builds another screen", "the opener does not build", lambda b: b.__setitem__(slice(M.OPENER + 4, M.OPENER + 8), bytes(4))),
            ("a 32-bit file", "not a 64-bit little-endian ELF file", lambda b: b.__setitem__(4, 1)),
            ("a big-endian file", "not a 64-bit little-endian ELF file", lambda b: b.__setitem__(5, 2)),
            ("the first segment somewhere else", "its first loaded segment is not at file offset 0, address 0",
             lambda b: b.__setitem__(0x40 + 16, 0x10)),
        ):
            with self.subTest(case=name):
                self.refused(saying, change=change)

    def test_modules_are_guards_in_address_order_then_the_three_writes(self):
        data = M.app_fw(self.mod)
        for guards in ("neighbours", "table"):
            with self.subTest(guards=guards):
                mods = self.mod.modules(M.inputs(guards), lambda name, va, n: data[va:va + n])
                self.assertEqual([(m["name"], m["kind"]) for m in mods], [("big6_test1_v1", "patchset")])
                ops = mods[0]["ops"]
                self.assertEqual([op["op"] for op in ops], ["guard"] * (len(ops) - 3) + ["write"] * 3)
                self.assertTrue(all(op["space"] == "app" and op["file"] == "appFw.so" for op in ops))
                addrs = [int(op["addr"], 16) for op in ops[:-3]]
                self.assertEqual(addrs, sorted(addrs))


class ElfReader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = M.app_fw(C.load_recipe(M.FEATURE))
        cls.elf = C.Elf(cls.data)

    def test_reads_by_address(self):
        e = self.elf
        self.assertTrue(e.first_is_flat)
        self.assertEqual(e.seg0_end, M.SIZE)
        self.assertEqual(e.off(M.ITEM), M.ITEM)
        self.assertEqual(e.at(0, 4), b"\x7fELF")
        self.assertEqual(e.u32(M.ITEM), M.DATA_INDEX)
        self.assertEqual(e.u16(M.LEAF + 0x2C + 2 * M.COLUMN), 1)
        with self.assertRaises(C.Refused):
            e.off(M.SIZE)

    def test_finds_a_relative_relocation_by_its_slot(self):
        self.assertEqual(self.elf.relative(M.OPENER_SLOT), M.OPENER)
        self.assertEqual(self.elf.relative(M.OPENER_SLOT - 0x10), 0x900)
        self.assertIsNone(self.elf.relative(M.OPENER_SLOT + 8))

    def test_refuses_what_is_not_a_64_bit_little_endian_elf_file(self):
        for data in (b"", b"MZ" + bytes(62), b"\x7fELF\x01\x01" + bytes(58), b"\x7fELF\x02\x02" + bytes(58)):
            with self.subTest(start=data[:6]), self.assertRaises(C.Refused):
                C.Elf(data)

    def test_decodes_the_instructions_the_recipe_follows(self):
        self.assertEqual(C.a64_bl(M.bl(0x1000, 0x2000), 0x1000), 0x2000)
        self.assertEqual(C.a64_bl(M.bl(0x2000, 0x1000), 0x2000), 0x1000)                     # backwards
        self.assertIsNone(C.a64_bl(M.RET, 0))
        self.assertEqual(C.a64_adrp(M.adrp(9, 0x1234, 0x5000), 0x1234), (9, 0x5000))
        self.assertEqual(C.a64_adrp(M.adrp(3, 0x5678, 0x1000), 0x5678), (3, 0x1000))         # backwards
        self.assertEqual(C.a64_adrp(M.adrp(0, 0x1000, 0x7654000), 0x1000), (0, 0x7654000))   # far
        self.assertIsNone(C.a64_adrp(M.RET, 0))
        self.assertEqual(C.a64_add_imm(M.add_imm(9, 8, 0x340)), (9, 8, 0x340))
        self.assertIsNone(C.a64_add_imm(M.movz(0, 1)))


class ReadFiles(unittest.TestCase):
    def test_each_file_is_checked_against_firmware_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            where = Path(tmp)
            (where / "lib").mkdir()
            (where / "lib" / "a.so").write_bytes(b"abc")
            entry = {"sha256": hashlib.sha256(b"abc").hexdigest(), "size": 3, "update_path": "lib/a.so"}
            self.assertEqual(C.read_files({"files": {"a.so": entry}}, ["a.so"], where), {"a.so": b"abc"})
            for name, fw, saying in (
                ("no entry", {"files": {}}, "firmware.toml has no entry for a.so"),
                ("another size", {"files": {"a.so": dict(entry, size=4)}}, "is not the file firmware.toml names"),
                ("another SHA-256", {"files": {"a.so": dict(entry, sha256="00" * 32)}}, "is not the file firmware.toml names"),
                ("another path", {"files": {"a.so": dict(entry, update_path="lib/b.so")}}, "a.so not found at"),
            ):
                with self.subTest(case=name):
                    with self.assertRaises(C.Refused) as caught:
                        C.read_files(fw, ["a.so"], where)
                    self.assertIn(saying, str(caught.exception))

    def test_version_dir_stays_inside_cameras(self):
        self.assertEqual(C.version_dir("ILCE-7M4/6.02"), C.ROOT / "cameras" / "ILCE-7M4" / "6.02")
        self.assertEqual(C.version_dir("/A.B_c-1/10.00/"), C.ROOT / "cameras" / "A.B_c-1" / "10.00")
        for spec in ("../6.02", "./6.02", ".../6.02", "ILCE-7M4/..", "ILCE-7M4/6.2", "ILCE-7M4", "ILCE-7M4/6.02/x", "a/b/6.02",
                     "..\\x/6.02", "a b/6.02", "/6.02", "", "x" * 16 + "/6.02"):
            with self.subTest(spec=spec), self.assertRaises(C.Refused):
                C.version_dir(spec)

    def test_firmware_dir(self):
        fw = {"extracted_as": "x_100"}
        self.assertEqual(C.firmware_dir(fw, firmware="here"), Path("here"))
        self.assertEqual(C.firmware_dir(fw, firmware_root="root"), Path("root") / "x_100")
        with self.assertRaises(C.Refused):
            C.firmware_dir(fw)


if __name__ == "__main__":
    unittest.main()
