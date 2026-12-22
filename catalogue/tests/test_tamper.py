# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Tamper cases: copy the catalogue to a temporary folder, make one change, and `catalogue.py check` must report a problem that
names the file. Everything here runs without firmware, as the check does on a computer that has none.

What the check cannot see without the firmware is in test_firmware.py: the stock bytes of a guard, and firmware.toml's size and
paths, are confirmed only against the camera's own files (--firmware-root).

    python -m unittest discover -s catalogue/tests
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, CatalogueCopy, read, run, write  # noqa: E402


class Tamper(CatalogueCopy):
    def setUp(self):
        super().setUp()
        self.vd, self.feature_file, self.run_file = self.sample()
        self.feature = Path(self.feature_file).stem
        self.kinds = self.every_kind()

    def cases(self, table):
        """Each case is (name, where the problem is reported, the words it must hold, the change). One copy, put back between."""
        for name, where, saying, change in table:
            with self.subTest(case=name), self.changed():
                change()
                self.assert_problem(where, saying)
        self.assert_clean()                                                  # and the copy is as it was

    def ops(self, kind):
        doc = C.load_json(self.root / self.feature_file)
        return [n for n, op in enumerate(doc["target"]["modules"][0]["ops"]) if op["op"] == kind]

    def edit_op(self, n, change):
        self.edit_json(self.feature_file, lambda doc: change(doc["target"]["modules"][0]["ops"][n]))

    # ---------------------------------------------------------------- the copy itself

    def test_the_copy_is_clean(self):
        self.assert_clean()
        rc, out, _ = run("check")
        self.assertIn("checked without the firmware", out)
        self.assertIn("%d camera firmware(s)" % len(C.version_dirs()), out)

    def test_the_real_catalogue_is_never_written(self):
        """The tools are pointed at the copy for the length of a test, then back at the catalogue."""
        self.assertEqual(C.ROOT, self.root)
        self.assertNotEqual(C.ROOT, Path(__file__).resolve().parents[1])
        self.doCleanups()
        self.assertEqual(C.ROOT, Path(__file__).resolve().parents[1])
        self.assertEqual(C.REPO, Path(__file__).resolve().parents[2])

    # ---------------------------------------------------------------- format and credit

    def test_changed_credit_field(self):
        for kind, rel in self.kinds.items():
            for key in C.CREDIT:
                with self.subTest(kind=kind, key=key), self.changed():
                    self.set_value(rel, "credit", key, C.CREDIT[key] + " (changed)")
                    self.assert_problem(rel, "the credit block is missing or changed")

    def test_changed_credit_name_alone(self):
        """The plainest case: another name in place of ours."""
        self.set_value(self.feature_file, "credit", "by", "Someone Else")
        self.assert_problem(self.feature_file, "the credit block is missing or changed")

    def test_removed_credit_block(self):
        for kind in ("feature file", "run record"):
            with self.subTest(kind=kind), self.changed():
                self.edit_json(self.kinds[kind], lambda doc: doc.pop("credit"))
                self.assert_problem(self.kinds[kind], "the credit block is missing or changed")
        with self.subTest(kind="camera"), self.changed():
            text = read(self.root / self.kinds["camera"])
            write(self.root / self.kinds["camera"], text[:text.index("\n[credit]")] + "\n")
            self.assert_problem(self.kinds["camera"], "the credit block is missing or changed")

    def test_changed_format_build(self):
        other = C.FORMAT["build"][:-1] + ("0" if C.FORMAT["build"][-1] != "0" else "1")
        for kind, rel in self.kinds.items():
            with self.subTest(kind=kind), self.changed():
                self.set_value(rel, "format", "build", other)
                self.assert_problem(rel, "not a catalogue file of format " + C.FORMAT["name"])

    def test_changed_format_name(self):
        for kind, rel in self.kinds.items():
            with self.subTest(kind=kind), self.changed():
                self.set_value(rel, "format", "name", "alcat/2")
                self.assert_problem(rel, "not a catalogue file of format " + C.FORMAT["name"])

    # ---------------------------------------------------------------- firmware.toml

    def test_hand_edit_in_firmware_toml(self):
        rel = self.kinds["firmware"]
        text = read(self.root / rel)
        lines = text.split("\n")
        self.cases([
            ("a changed comment", rel, "edited by hand", lambda: self.edit_text(rel, "# Written by", "# Changed by")),
            ("a removed comment", rel, "edited by hand", lambda: write(self.root / rel, "\n".join(lines[2:]))),
            ("an added key", rel, "edited by hand", lambda: self.edit_text(rel, "\n[format]", 'note = "mine"\n\n[format]')),
            ("two lines swapped", rel, "edited by hand", lambda: write(self.root / rel, "\n".join(lines[:2] + [lines[3], lines[2]] + lines[4:]))),
            ("an added blank line", rel, "edited by hand", lambda: write(self.root / rel, text + "\n")),
            ("no final newline", rel, "edited by hand", lambda: write(self.root / rel, text.rstrip("\n"))),
            ("another model", rel, "model, firmware and version_txt must match the folders", lambda: self.set_value(rel, None, "model", "OTHER-1")),
            ("another firmware", rel, "model, firmware and version_txt must match the folders", lambda: self.set_value(rel, None, "firmware", "9.99")),
            ("a version.txt line that is none", rel, "model, firmware and version_txt must match the folders",
             lambda: self.set_value(rel, None, "version_txt", "not a version line")),
        ])

    def test_firmware_toml_values_the_feature_file_also_holds(self):
        """A changed SHA-256 or version.txt line no longer agrees with the feature file made from them."""
        rel = self.kinds["firmware"]
        # A file the feature file was made from: firmware.toml also lists files no recipe reads (DeviceInfo.xml).
        name = next(iter(json.loads(read(self.root / self.feature_file))["files"]))
        sha = C.load_toml(self.root / rel)["files"][name]["sha256"]
        self.cases([
            ("a changed SHA-256", self.feature_file, "made from other files than firmware.toml names",
             lambda: self.edit_text(rel, sha, sha[:-1] + ("0" if sha[-1] != "0" else "1"))),
            ("a changed version.txt line", self.feature_file, "not what the recipe makes from its inputs",
             lambda: self.set_value(rel, None, "version_txt", "00000_0.0000000000")),
            ("the files table removed", self.vd, "files", lambda: write(self.root / rel, read(self.root / rel).split('\n[files.')[0])),
        ])

    def test_missing_firmware_toml(self):
        (self.root / self.kinds["firmware"]).unlink()
        self.assert_problem(self.vd, "firmware.toml")

    # ---------------------------------------------------------------- a feature file

    def test_changed_guard_in_a_feature_file(self):
        """A guard moved, or with more or fewer bytes, is not what the recipe guards. (A changed byte of the same length:
        test_firmware.py.)"""
        g = self.ops("guard")
        self.cases([
            ("a changed guard address", self.feature_file, "which the file does not record",
             lambda: self.edit_op(g[-1], lambda op: op.__setitem__("addr", hex(int(op["addr"], 16) + 4)))),
            ("a guard byte added", self.feature_file, "which the file does not record",
             lambda: self.edit_op(g[0], lambda op: op.__setitem__("bytes", op["bytes"] + "00"))),
            ("a guard byte removed", self.feature_file, "which the file does not record",
             lambda: self.edit_op(g[0], lambda op: op.__setitem__("bytes", op["bytes"][:-2]))),
            ("a guard removed", self.feature_file, "which the file does not record",
             lambda: self.edit_json(self.feature_file, lambda doc: doc["target"]["modules"][0]["ops"].pop(g[0]))),
            ("another file guarded", self.feature_file, "which the file does not record",
             lambda: self.edit_op(g[0], lambda op: op.__setitem__("file", "other.so"))),
            ("two guards swapped", self.feature_file, "not what the recipe makes from its inputs", lambda: self.edit_json(
                self.feature_file, lambda doc: doc["target"]["modules"][0]["ops"].insert(g[0], doc["target"]["modules"][0]["ops"].pop(g[1])))),
        ])

    def test_changed_write_in_a_feature_file(self):
        w = self.ops("write")
        not_made = "not what the recipe makes from its inputs"
        self.cases([
            ("a changed write address", self.feature_file, not_made,
             lambda: self.edit_op(w[0], lambda op: op.__setitem__("addr", hex(int(op["addr"], 16) + 0x100)))),
            ("a changed new byte", self.feature_file, not_made, lambda: self.edit_op(w[0], lambda op: op.__setitem__("new", "02"))),
            ("a changed old byte", self.feature_file, not_made, lambda: self.edit_op(w[-1], lambda op: op.__setitem__("old", "01"))),
            ("a write removed", self.feature_file, not_made,
             lambda: self.edit_json(self.feature_file, lambda doc: doc["target"]["modules"][0]["ops"].pop(w[-1]))),
            ("a write added", self.feature_file, not_made, lambda: self.edit_json(self.feature_file, lambda doc: doc["target"]["modules"][0][
                "ops"].append({"op": "write", "space": "app", "file": "appFw.so", "addr": "0x10", "old": "00", "new": "01"}))),
            ("a write in another space", self.feature_file, not_made, lambda: self.edit_op(w[0], lambda op: op.__setitem__("space", "core"))),
            ("another module name", self.feature_file, not_made,
             lambda: self.edit_json(self.feature_file, lambda doc: doc["target"]["modules"][0].__setitem__("name", "mine"))),
        ])

    def test_other_hand_edits_in_a_feature_file(self):
        rel = self.feature_file
        text = read(self.root / rel)
        not_made = "not what the recipe makes from its inputs"
        self.cases([
            ("the comment changed", rel, not_made, lambda: self.set_value(rel, None, "$comment", "Mine.")),
            ("another model", rel, not_made, lambda: self.set_value(rel, None, "model", "OTHER-1")),
            ("another firmware", rel, not_made, lambda: self.set_value(rel, None, "firmware", "9.99")),
            ("another firmware in the target", rel, not_made, lambda: self.set_value(rel, "target", "firmware", "9.99")),
            ("another version.txt line", rel, not_made, lambda: self.set_value(rel, "target", "version_txt", "00000_0.0000000000")),
            ("another file hash", rel, "made from other files than firmware.toml names",
             lambda: self.edit_json(rel, lambda doc: doc["files"].update({k: "00" * 32 for k in doc["files"]}))),
            ("an added key", rel, not_made, lambda: self.set_value(rel, None, "note", "mine")),
            ("the design's build id changed", rel, not_made,
             lambda: self.edit_json(rel, lambda doc: doc["target"].__setitem__("design_build", "x"))),
            ("two-space indent", rel, not_made, lambda: write(self.root / rel, text.replace("\n ", "\n  "))),
            ("no final newline", rel, not_made, lambda: write(self.root / rel, text.rstrip("\n"))),
            ("an added blank line", rel, not_made, lambda: write(self.root / rel, text + "\n")),
            ("not JSON", rel, rel, lambda: write(self.root / rel, text[:-3])),
        ])

    def test_changed_input_alone(self):
        """An input changed by hand without running the recipe: the records no longer follow from the inputs."""
        inputs = C.load_json(self.root / self.feature_file)["inputs"]
        place = next(k for k, v in inputs.items() if isinstance(v, str) and v.startswith("0x"))
        last = list(inputs)[-1]
        self.cases([
            ("a moved place", self.feature_file, self.feature_file,
             lambda: self.edit_json(self.feature_file, lambda d: d["inputs"].__setitem__(place, hex(int(d["inputs"][place], 16) + 4)))),
            ("another design name", self.feature_file, "not what the recipe makes from its inputs",
             lambda: self.edit_json(self.feature_file, lambda d: d["inputs"].__setitem__("design", "mine_v1"))),
            ("an input removed", self.feature_file, self.feature_file,
             lambda: self.edit_json(self.feature_file, lambda d: d["inputs"].pop(last))),
            ("an input no recipe asks for", self.feature_file, self.feature_file,
             lambda: self.edit_json(self.feature_file, lambda d: d["inputs"].__setitem__("mine", 1))),
        ])

    # ---------------------------------------------------------------- the recipe

    def test_recipe_build_no_longer_matches(self):
        """A recipe with another build id or version did not make the files that are there: every one must be made again."""
        recipe = "features/%s/recipe.py" % self.feature
        mod = C.load_recipe(self.feature)
        build, version = mod.RECIPE["build"], mod.RECIPE["version"]
        files = sorted(self.rel(p) for p in (self.root / "cameras").glob("*/*/%s.json" % self.feature))
        for name, old, new in (("another build id", '"build": "%s"' % build, '"build": "%s"' % build[::-1]),
                               ("another version", '"version": %d' % version, '"version": %d' % (version + 1))):
            with self.subTest(case=name), self.changed():
                self.edit_text(recipe, old, new)
                found = self.assert_problem(self.feature_file, "made by an older recipe")
                self.assertEqual(sorted(p.split(":")[0] for p in found), files)

    def test_feature_file_from_another_recipe_build(self):
        for name, key, value in (("another build id", "build", "0" * 32), ("another version", "version", 0)):
            with self.subTest(case=name), self.changed():
                self.edit_json(self.feature_file, lambda doc: doc["recipe"].__setitem__(key, value))
                found = self.assert_problem(self.feature_file, "made by an older recipe")
                self.assertEqual(len(found), 1)

    def test_recipe_without_a_proper_build_id(self):
        recipe = "features/%s/recipe.py" % self.feature
        self.edit_text(recipe, '"build": "%s"' % C.load_recipe(self.feature).RECIPE["build"], '"build": "mine"')
        self.assert_problem(recipe, "RECIPE needs an integer version and a 32-hex-digit build id")

    def test_recipe_for_another_feature(self):
        recipe = "features/%s/recipe.py" % self.feature
        self.edit_text(recipe, '"feature": "%s"' % self.feature, '"feature": "other"')
        self.assert_problem(recipe, "RECIPE is missing or names another feature")

    # ---------------------------------------------------------------- line endings and stray files

    def test_cr_line_ending(self):
        targets = dict(self.kinds, readme="README.md", recipe="features/%s/recipe.py" % self.feature)
        for kind, rel in targets.items():
            with self.subTest(kind=kind, how="every line"), self.changed():
                (self.root / rel).write_bytes((self.root / rel).read_bytes().replace(b"\n", b"\r\n"))
                self.assert_problem(rel, "CR line endings")
            with self.subTest(kind=kind, how="one line"), self.changed():
                data = (self.root / rel).read_bytes()
                (self.root / rel).write_bytes(data.replace(b"\n", b"\r\n", 1))
                self.assert_problem(rel, "CR line endings")

    def test_stray_file(self):
        self.cases([
            ("a text file in a firmware folder", self.vd + "/notes.txt", "not a catalogue file",
             lambda: write(self.root / self.vd / "notes.txt", "mine\n")),
            ("a file for a feature that does not exist", self.vd + "/other.json", "not a catalogue file",
             lambda: write(self.root / self.vd / "other.json", read(self.root / self.feature_file))),
            ("a copy of the feature file under another name", self.vd + "/%s_old.json" % self.feature, "not a catalogue file",
             lambda: write(self.root / self.vd / ("%s_old.json" % self.feature), read(self.root / self.feature_file))),
            ("a folder in a firmware folder", self.vd + "/extra", "not a catalogue file",
             lambda: write(self.root / self.vd / "extra" / "x.json", "{}\n")),
            ("a text file among the run records", self.vd + "/runs/notes.txt", self.vd + "/runs/notes.txt",
             lambda: write(self.root / self.vd / "runs" / "notes.txt", "mine\n")),
            ("a firmware folder with a name that is no firmware version", "MODEL/FIRMWARE", "name a camera and firmware",
             lambda: write(self.root / Path(self.vd).parent / "latest" / "firmware.toml", read(self.root / self.kinds["firmware"]))),
        ])

    # ---------------------------------------------------------------- run records

    def reorder(self, first):
        def change(doc):
            value = doc.pop(first)
            rest = dict(doc)
            doc.clear()
            doc[first] = value
            doc.update(rest)
        return change

    def test_run_record_keys(self):
        rel = self.run_file
        self.cases([
            ("a wrong key order", rel, "keys must be exactly", lambda: self.edit_json(rel, self.reorder("result"))),
            ("credit before format", rel, "keys must be exactly", lambda: self.edit_json(rel, self.reorder("credit"))),
            ("a missing key", rel, "keys must be exactly", lambda: self.edit_json(rel, lambda doc: doc.pop("ref"))),
            ("an extra key", rel, "keys must be exactly", lambda: self.set_value(rel, None, "note", "mine")),
        ])

    def test_run_record_file_name(self):
        rel = self.run_file
        folder, name = rel.rsplit("/", 1)
        date, feature, rest = name.split("_", 2)
        on = rest.split(".")[0].split("_")[0]
        other_on = "camera" if on == "emulator" else "emulator"
        wrong = "the name must be <date>_<feature>_<camera|emulator>[_n].json and agree with the record"

        def rename(new):
            return lambda: (self.root / rel).rename(self.root / folder / new)
        self.cases([
            ("another date", folder + "/2020-01-01_", wrong, rename("2020-01-01_%s_%s.json" % (feature, on))),
            ("another feature", folder + "/%s_other_" % date, wrong, rename("%s_other_%s.json" % (date, on))),
            ("camera for emulator or the other way", folder, wrong, rename("%s_%s_%s.json" % (date, feature, other_on))),
            ("no date", folder + "/%s_%s.json" % (feature, on), wrong, rename("%s_%s.json" % (feature, on))),
            ("a name of its own", folder + "/my run.json", wrong, rename("my run.json")),
            ("a number without the underscore", folder, wrong, rename("%s_%s_%s2.json" % (date, feature, on))),
            ("another ending", folder + "/%s_%s_%s.JSON" % (date, feature, on), wrong, rename("%s_%s_%s.JSON" % (date, feature, on))),
            ("a date in the record that the name does not have", rel, wrong, lambda: self.set_value(rel, None, "date", "2020-01-01")),
        ])

    def test_run_record_values(self):
        cam = self.run_record(self.vd, self.feature, "camera", "works", "card", date="2026-01-02")
        emu = self.run_record(self.vd, self.feature, "emulator", "passes", date="2026-01-02")
        self.assert_clean()
        allowed = "result must be one of"
        self.cases([
            ("an emulator's result on a camera", cam, allowed, lambda: self.set_value(cam, None, "result", "passes")),
            ("a camera's result in an emulator", emu, allowed, lambda: self.set_value(emu, None, "result", "works")),
            ("a result of its own", cam, allowed, lambda: self.set_value(cam, None, "result", "works great")),
            ("a camera run without a route", cam, allowed, lambda: self.set_value(cam, None, "route", None)),
            ("a camera run on a route that does not exist", cam, allowed, lambda: self.set_value(cam, None, "route", "wifi")),
            ("an emulator run with a route", emu, allowed, lambda: self.set_value(emu, None, "route", "card")),
            ("nothing seen", cam, "design, who, seen and ref must be filled in", lambda: self.set_value(cam, None, "seen", "")),
            ("nobody named", cam, "design, who, seen and ref must be filled in", lambda: self.set_value(cam, None, "who", "")),
            ("no reference", cam, "design, who, seen and ref must be filled in", lambda: self.set_value(cam, None, "ref", None)),
        ])

    def test_run_record_for_a_feature_the_folder_does_not_have(self):
        (self.root / self.feature_file).unlink()
        self.assert_problem(self.run_file, "%s.json is not in %s" % (self.feature, self.vd))

    # ---------------------------------------------------------------- features, cameras, families

    def test_feature_toml(self):
        rel = self.kinds["feature"]
        self.cases([
            ("an id that is not the folder", rel, "id must be the folder's name", lambda: self.set_value(rel, None, "id", "other")),
            ("a version that is no version", rel, "version must be MAJOR.MINOR.PATCH", lambda: self.set_value(rel, None, "version", "1.0")),
            ("a category of its own", rel, "category must be one of", lambda: self.set_value(rel, None, "category", "mine")),
            ("a class of its own", rel, "class must be data or code", lambda: self.set_value(rel, None, "class", "mine")),
            ("the USB kit as a route", rel, "routes (card, ram)", lambda: self.set_value(rel, None, "routes", ["usb-kit"])),
            ("no routes", rel, "routes (card, ram)", lambda: self.set_value(rel, None, "routes", [])),
            ("no summary", rel, "routes (card, ram)", lambda: self.set_value(rel, None, "summary", "")),
            ("an empty use", rel, "use, when given, is one paragraph", lambda: self.set_value(rel, None, "use", "")),
            ("a use of two paragraphs", rel, "use, when given, is one paragraph", lambda: self.set_value(rel, None, "use", "One.\nTwo.")),
            ("a use that is a page", rel, "use, when given, is one paragraph", lambda: self.set_value(rel, None, "use", "x" * 701)),
            ("no README", "features/" + self.feature, "every feature has a README.md",
             lambda: (self.root / "features" / self.feature / "README.md").unlink()),
            ("no recipe", self.feature, "has no recipe.py", lambda: (self.root / "features" / self.feature / "recipe.py").unlink()),
        ])

    def test_camera_and_family(self):
        cam, fam = self.kinds["camera"], self.kinds["family"]
        self.cases([
            ("a model that is not the folder", cam, "model must be the folder's name", lambda: self.set_value(cam, None, "model", "OTHER-1")),
            ("a family that does not exist", cam, "family one of families/", lambda: self.set_value(cam, None, "family", "other")),
            ("no name", cam, "name must be set", lambda: self.set_value(cam, None, "name", "")),
            ("an id another camera has", cam, "no other camera's", lambda: self.set_value(cam, None, "id", "a1")),  # ILCE-1's, checked first
            ("a firmware folder the list leaves out", cam, "not in the firmware list", lambda: self.set_value(cam, None, "firmware", ["9.99"])),
            ("no camera.toml", cam.rsplit("/", 1)[0], "camera.toml", lambda: (self.root / cam).unlink()),
            ("a family id that is not the file", fam, "id must be the file's name", lambda: self.set_value(fam, None, "id", "other")),
        ])


if __name__ == "__main__":
    unittest.main()
