# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""platform.json (one body's facts for the start-up loader): `catalogue.py check` refuses a hand edit and refuses inputs that
could put a write where it must never go. Everything here runs without firmware.

What the check cannot see without the firmware is pinned at the end: a fact changed to another value of the same shape is
confirmed only against the camera's own files (--firmware-root), as with a feature file's guard bytes.

    python -m unittest discover -s catalogue/tests
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, CatalogueCopy, K  # noqa: E402


class Platform(CatalogueCopy):
    def setUp(self):
        super().setUp()
        # A body whose coprocessor facts are read (the cases below change them); the A7 IV is the first.
        files = [p for p in sorted(self.root.glob("cameras/*/*/" + C.PLATFORM)) if C.load_json(p)["inputs"]["coprocessor"] is not None]
        self.assertTrue(files, "the catalogue has no platform.json with the coprocessor's facts")
        self.file = self.rel(files[0])

    def cases(self, table):
        for name, saying, change in table:
            with self.subTest(case=name), self.changed():
                self.edit_json(self.file, change)
                self.assert_problem(self.file, saying)
        self.assert_clean()

    def test_the_copy_is_clean_and_counted(self):
        self.assert_clean()
        doc = C.load_json(self.root / self.file)
        self.assertEqual(doc["platform"], "loader")
        self.assertEqual(sorted(doc["inputs"]), ["app", "card_driver_markers", "coprocessor"])

    def test_inputs_that_could_write_where_they_must_not(self):
        def onto_saved(doc):
            what, at, n = doc["inputs"]["coprocessor"]["saved_areas"][0]
            line = int(at, 16) // 64 * 64
            doc["inputs"]["coprocessor"]["windows"][0].update(lo=hex(line), hi=hex(line + 64))

        def half_line(doc):
            w = doc["inputs"]["coprocessor"]["windows"][0]
            w["hi"] = hex(int(w["hi"], 16) + 8)

        def outside(doc):
            hi = int(doc["inputs"]["coprocessor"]["read"][1], 16)
            doc["inputs"]["coprocessor"]["windows"][0].update(lo=hex(hi), hi=hex(hi + 64))

        def overlap(doc):
            w = doc["inputs"]["coprocessor"]["windows"]
            w[1].update(lo=w[0]["lo"], hi=w[0]["hi"])

        self.cases([
            ("a window onto an area the camera saves", "meets an area the camera saves", onto_saved),
            ("a window that is not whole lines", "not whole 64-byte lines", half_line),
            ("a window outside the readable range", "not whole 64-byte lines inside the readable range", outside),
            ("two windows over the same lines", "overlaps another window", overlap),
            ("no saved areas named", "saved_areas is empty", lambda d: d["inputs"]["coprocessor"].__setitem__("saved_areas", [])),
            ("a window for nothing", "names the design it is for", lambda d: d["inputs"]["coprocessor"]["windows"][0].__setitem__("for", "")),
            ("seventeen windows", "at most 16 windows", lambda d: d["inputs"]["coprocessor"].__setitem__(
                "windows", [{"lo": hex(0x200000 + 64 * k), "hi": hex(0x200040 + 64 * k), "for": "made up"} for k in range(17)])),
        ])

    def test_a_body_whose_camera_facts_are_not_read_yet(self):
        """No process id, no markers, no window: a sound file. loader/build.py then makes the RAM-only route only."""
        def not_read(doc):
            doc["inputs"]["app"]["pid"] = None
            doc["inputs"]["card_driver_markers"]["paths"] = []
            doc["inputs"]["coprocessor"]["windows"] = []
        with self.changed():
            self.edit_json(self.file, not_read)
            self.assert_clean()
        self.assert_clean()

    def test_inputs_that_cannot_be_right(self):
        self.cases([
            ("a process id of 0", "process id", lambda d: d["inputs"]["app"].__setitem__("pid", 0)),
            ("markers that are no list", "device nodes under /dev", lambda d: d["inputs"]["card_driver_markers"].__setitem__("paths", None)),
            ("a process id as text", "process id", lambda d: d["inputs"]["app"].__setitem__("pid", "514")),
            ("not said where it was seen", "must say where it was seen", lambda d: d["inputs"]["app"].pop("seen")),
            ("a marker that is no device node", "device nodes under /dev", lambda d: d["inputs"]["card_driver_markers"]["paths"].append("/etc/passwd")),
            ("an empty pool", "from below to", lambda d: d["inputs"]["coprocessor"].__setitem__("pool", ["0x1000", "0x1000"])),
            ("a number without 0x", "hexadecimal", lambda d: d["inputs"]["coprocessor"]["read"].__setitem__(0, "108000")),
            ("an input of its own", "inputs must hold exactly", lambda d: d["inputs"].__setitem__("extra", {"seen": "made up for the tests"})),
        ])

    def test_coprocessor_facts_not_read(self):
        # null: the body's loader reads and writes nothing of the coprocessor; still a sound file.
        with self.changed():
            self.edit_json(self.file, lambda d: d["inputs"].__setitem__("coprocessor", None))
            self.assert_clean()
        # A body with null here has no window, and no card for it may hold a coprocessor or av-cam record.
        cards = [p for p in sorted(self.root.glob("cameras/*/*/" + C.PLATFORM)) if C.load_json(p)["inputs"]["coprocessor"] is None]
        for p in cards:
            self.assertEqual(C.load_json(p)["inputs"]["app"]["pid"], None, self.rel(p))
        self.cases([
            ("an empty object in its place", "inputs.coprocessor must hold exactly", lambda d: d["inputs"].__setitem__("coprocessor", {"seen": "made up for the tests"})),
            ("no app part", "must say where it was seen", lambda d: d["inputs"].__setitem__("app", None)),
        ])

    def test_a_card_for_a_body_whose_coprocessor_is_not_read_has_no_coprocessor_record(self):
        model, firmware = self.file.split("/")[1:3]
        cp_features = [p.stem for p in (self.root / "cameras" / model / firmware).glob("*.json")
                       if p.name != C.PLATFORM and '"space": "cp"' in p.read_text(encoding="utf8")]
        self.assertTrue(cp_features, "no feature of %s %s has a coprocessor record" % (model, firmware))
        K.card_source(model, firmware, cp_features[:1], sequence=1, made_utc=1)          # with the facts: built
        self.edit_json(self.file, lambda d: d["inputs"].__setitem__("coprocessor", None))
        with self.assertRaises(K.Refused) as e:
            K.card_source(model, firmware, cp_features[:1], sequence=1, made_utc=1)
        self.assertIn("coprocessor facts are not read", str(e.exception))

    # What stands in the catalogue for cameras whose card cannot carry it. These preview cycles guard two words of the av-cam image and keep their
    # routine in a place the loader does not lend there. The first HEVC file of the A7C II stood here too, for two guards it did not need.
    KEPT_OFF = {("screen-cycle", model) for model in ("ILCE-1", "ILCE-1M2", "ILCE-7CM2", "ILCE-7SM3", "ZV-E1")}

    def test_every_other_feature_can_go_on_its_cameras_card(self):
        kept_off = set()
        for p in sorted(self.root.glob("cameras/*/*/" + C.PLATFORM)):
            if C.load_json(p)["inputs"]["coprocessor"] is not None:
                continue
            for f in sorted(p.parent.glob("*.json")):
                if f.name != C.PLATFORM and any(o["space"] in ("cp", "avcam") for m in C.load_json(f)["target"]["modules"] for o in m["ops"]):
                    kept_off.add((f.stem, p.parts[-3]))
        self.assertEqual(kept_off, self.KEPT_OFF)

    def test_hand_edits_outside_the_inputs(self):
        self.cases([
            ("a fact cut short", "not one this recipe makes", lambda d: d["facts"]["inject"].__setitem__("monexec_bytes", d["facts"]["inject"]["monexec_bytes"][:-2])),
            ("a fact removed", "not one this recipe makes", lambda d: d["facts"]["coprocessor"]["functions"].pop("dmm_free")),
            ("the stub before the end of the code", "not one this recipe makes", lambda d: d["facts"]["inject"].__setitem__("stub_at", "0x400000")),
            ("a key of its own", "not what the recipe makes", lambda d: d.__setitem__("note", "by hand")),
            ("another model", "not what the recipe makes", lambda d: d.__setitem__("model", "ILCE-0")),
            ("another recipe build", "made by an older recipe", lambda d: d["recipe"].__setitem__("build", "0" * 32)),
            ("another file", "made from other files", lambda d: d["files"].__setitem__("im.elf", "0" * 64)),
            ("the credit changed", "credit block", lambda d: d["credit"].__setitem__("by", "Someone else")),
        ])

    def test_a_file_named_like_it_elsewhere_is_not_one(self):
        with self.changed():
            vd = Path(self.file).parent
            (self.root / vd / "platform2.json").write_bytes((self.root / self.file).read_bytes())
            self.assert_problem(vd.as_posix() + "/platform2.json", "not a catalogue file")
        self.assert_clean()

    def test_known_limit_a_fact_of_the_same_shape_needs_the_firmware(self):
        """Without the camera's files the check takes the recorded facts as they are: a caller address moved by one instruction
        still has the right shape. `check --firmware-root` reads the facts again from the files and refuses it
        (catalogue/platform/recipe.py read_facts); loader/build.py --firmware compares them with the files once more."""
        with self.changed():
            self.edit_json(self.file, lambda d: d["facts"]["inject"].__setitem__("monexec_at", hex(int(d["facts"]["inject"]["monexec_at"], 16) + 4)))
            self.assert_clean()


if __name__ == "__main__":
    unittest.main()
