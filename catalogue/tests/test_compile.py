# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""catalogue.py compile: the one catalogue file the app ships (alcatalogue/1) carries every camera and firmware, the facts the
app checks a camera against, which bodies have a loader, and each feature's design, status, evidence, runs and records, the
same as the matrix and the feature files say; the same bytes every time; never made while check has problems.

    python -m unittest discover -s catalogue/tests
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import C, CatalogueCopy, run  # noqa: E402


class CompileTheCatalogue(CatalogueCopy):
    def compile(self):
        out = Path(tempfile.mkdtemp(dir=self.repo)) / "catalogue.json"
        rc, text, err = run("compile", "--out", out)
        self.assertEqual(rc, 0, err)
        self.assertIn("not signed", text)
        return out, json.loads(out.read_text(encoding="utf-8"))

    def test_format_credit_and_one_compact_line(self):
        out, data = self.compile()
        self.assertEqual(data["format"], "alcatalogue/1")
        self.assertEqual(data["credit"], C.CREDIT)
        self.assertEqual(data["made_by"], "catalogue/tools/catalogue.py compile")
        self.assertRegex(data["content"], "^[0-9a-f]{16}$")
        body = out.read_bytes()
        self.assertTrue(body.endswith(b"}\n"))
        self.assertEqual(body.count(b"\n"), 1)
        self.assertNotIn(b"\r", body)
        self.assertEqual(data["cores"], C.load_core_slots())

    def test_same_bytes_every_time(self):
        first, _ = self.compile()
        second, _ = self.compile()
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_every_camera_and_firmware_with_its_facts(self):
        _, data = self.compile()
        have = {(c["model"], f["firmware"]) for c in data["cameras"] for f in c["firmware"]}
        listed = {(p.parent.name, f) for p in (self.root / "cameras").glob("*/camera.toml") for f in C.load_toml(p)["firmware"]}
        self.assertEqual(have, listed)
        self.assertLessEqual({(vd.parent.name, vd.name) for vd in C.version_dirs()}, listed)
        orders = [C.load_toml(self.root / "cameras" / c["model"] / "camera.toml")["order"] for c in data["cameras"]]
        self.assertEqual(orders, sorted(orders))
        for cam in data["cameras"]:
            info = C.load_toml(self.root / "cameras" / cam["model"] / "camera.toml")
            self.assertEqual((cam["name"], cam["family"], cam["id"], cam["full_name"], cam["line"]),
                             (info["name"], info["family"], info["id"], info["full_name"], info["line"]))
            for fw in cam["firmware"]:
                vd = self.root / "cameras" / cam["model"] / fw["firmware"]
                if not (vd / "firmware.toml").is_file():
                    # Listed by name only: no facts, no loader, nothing to apply.
                    self.assertEqual(fw, {"firmware": fw["firmware"], "version_txt": None, "deviceinfo": None, "loader": None, "features": {}})
                    continue
                toml = C.load_toml(vd / "firmware.toml")
                self.assertEqual(fw["version_txt"], toml["version_txt"])
                di = toml["files"].get("DeviceInfo.xml")
                self.assertEqual(fw["deviceinfo"], {"size": di["size"], "sha256": di["sha256"]} if di else None)
                # A loader only where the body has a sound platform.json AND a build that passed the emulation on its files
                # (an expected list in loader/bodies, RULES.md section 5); installable with a build of 1.9 or later (its installed
                # route emulated too; the install takes the camera's facts on the camera), or before 1.9 with the app's process id
                # and the card driver's markers known.
                lists = sorted((self.repo / "loader" / "bodies" / cam["model"] / fw["firmware"]).glob("expected_*.json"))
                if (vd / C.PLATFORM).is_file() and lists:
                    inputs = C.load_json(vd / C.PLATFORM)["inputs"]
                    versions = [C.load_json(p)["version"] for p in lists]
                    self.assertEqual(fw["loader"]["installable"],
                                     any(tuple(map(int, v.split("."))) >= (1, 9) for v in versions)
                                     or (inputs["app"].get("pid") is not None and bool(inputs["card_driver_markers"].get("paths"))))
                    self.assertRegex(fw["loader"]["recipe"], "^[0-9a-f]+$")
                    self.assertEqual([b["build_id"] for b in fw["loader"]["builds"]], [C.load_json(p)["build_id"] for p in lists])
                    # The coprocessor windows the app's card builder holds a card to: platform.json's, or null where not read.
                    cp = inputs["coprocessor"]
                    self.assertEqual(fw["loader"]["coprocessor"],
                                     None if cp is None else {"windows": [{"lo": w["lo"], "hi": w["hi"]} for w in cp.get("windows", [])]})
                else:
                    self.assertIsNone(fw["loader"])

    def test_a_body_has_the_loader_only_with_an_emulated_build(self):
        def loader_of(model, firmware):
            cam = next(c for c in self.compile()[1]["cameras"] if c["model"] == model)
            return next(f for f in cam["firmware"] if f["firmware"] == firmware)["loader"]

        # The body offers the current build only (earlier lists are in `earlier/`), and from 1.9 its install.
        current = C.load_json(Path(__file__).resolve().parents[2] / "loader" / "core_build.json")   # the real tree's current build
        self.assertEqual([(b["version"], b["build_id"]) for b in loader_of("ILCE-7M4", "6.02")["builds"]], [(current["version"], current["build_id"])])
        self.assertTrue(loader_of("ILCE-7M4", "6.02")["installable"])
        for p in (self.repo / "loader" / "bodies" / "ILCE-7M4" / "6.02").glob("expected_*.json"):
            p.unlink()
        self.assertIsNone(loader_of("ILCE-7M4", "6.02"))

    def test_features_are_the_feature_files_and_the_matrixs(self):
        _, data = self.compile()
        rc, matrix, _ = run("matrix")
        self.assertEqual(rc, 0)
        names = {f["id"] for f in data["features"]}
        self.assertEqual(names, set(C.features()))
        n = 0
        for cam in data["cameras"]:
            for fw in cam["firmware"]:
                vd = self.root / "cameras" / cam["model"] / fw["firmware"]
                self.assertEqual(set(fw["features"]), {p.stem for p in vd.glob("*.json") if p.stem in names})
                for name, f in fw["features"].items():
                    doc = C.load_json(vd / ("%s.json" % name))
                    self.assertEqual(f["design"], doc["inputs"]["design"])
                    self.assertEqual(f["target"], doc["target"])
                    self.assertIn(f["status"], ("works", "test", "emulated"))
                    self.assertIn("| %s |" % f["result"], matrix)
                    for r in f["runs"]:
                        self.assertTrue({"date", "on", "who", "result", "seen", "ref"} <= set(r), r)
                    n += 1
        self.assertGreater(n, 0)

    def test_a_features_use_words_reach_the_app(self):
        """feature.toml `use` (how to use the feature and how to check it) is shown by the app after a try: it is in the file
        as written, and a feature that says nothing has no such key."""
        _, data = self.compile()
        said = 0
        for f in data["features"]:
            toml = C.load_toml(self.root / "features" / f["id"] / "feature.toml")
            self.assertEqual(f.get("use"), toml.get("use"), f["id"])
            said += "use" in f
            if "use" in f:
                self.assertIn("**How to use it:** " + f["use"], (self.root / "features" / f["id"] / "README.md").read_text(encoding="utf-8"),
                              "%s: the README says the same words" % f["id"])
        self.assertGreater(said, 0)
        name = next(f["id"] for f in data["features"] if "use" in f)
        rel = "features/%s/feature.toml" % name
        text = (self.root / rel).read_text(encoding="utf-8")
        (self.root / rel).write_text("\n".join(line for line in text.split("\n") if not line.startswith("use = ")), encoding="utf-8", newline="\n")
        _, data = self.compile()
        self.assertNotIn("use", next(f for f in data["features"] if f["id"] == name))

    def test_the_status_follows_the_run_records(self):
        vd, feature_file, _ = self.sample()
        name = Path(feature_file).stem
        model, firmware = vd.split("/")[1:3]

        def status():
            _, data = self.compile()
            cam = next(c for c in data["cameras"] if c["model"] == model)
            return next(f for f in cam["firmware"] if f["firmware"] == firmware)["features"][name]

        before = self.compile()[1]["content"]
        self.no_runs(vd)
        nothing = status()
        self.assertEqual((nothing["status"], nothing["runs"]), ("test", []))
        self.run_record(vd, name, "emulator", "passes")
        emulated = status()
        self.assertEqual(emulated["status"], "emulated")
        self.assertEqual([r["on"] for r in emulated["runs"]], ["emulator"])
        self.assertNotEqual(self.compile()[1]["content"], before)

    def test_the_apps_list_of_cameras(self):
        out = self.repo / "bodies.json"
        rc, text, err = run("bodies", "--out", out)
        self.assertEqual(rc, 0, err)
        body = out.read_bytes()
        self.assertEqual(body.count(b"\n"), 1)
        data = json.loads(body)
        self.assertEqual((data["format"], data["credit"]), ("albodies/1", C.CREDIT))
        self.assertEqual(data["catalogue"], self.compile()[1]["content"])
        cols = [c["id"] for c in C.load_toml(self.root / "plans.toml")["column"]]
        self.assertEqual([c["id"] for c in data["plans"]], cols)
        self.assertEqual(len(data["bodies"]), len(list((self.root / "cameras").glob("*/camera.toml"))))
        for b in data["bodies"]:
            info = C.load_toml(self.root / "cameras" / b["model"] / "camera.toml")
            for key in ("id", "name", "full_name", "family", "line", "firmware", "stage", "menus"):
                self.assertEqual(b[key], info[key], key)
            self.assertEqual((b["kit"], b["kit_version"], b["plans"]), (info.get("kit"), info.get("kit_version"), info.get("plans", {})))
            self.assertEqual(b["read"], [f for f in info["firmware"] if (self.root / "cameras" / b["model"] / f / "firmware.toml").is_file()])
            # every name a read firmware's own files give the body, when they give more than its model: the FX6's only
            names = sorted({n for f in b["read"] for n in C.load_toml(self.root / "cameras" / b["model"] / f / "firmware.toml").get("names", [])})
            self.assertEqual(b.get("names", []), names)
            self.assertEqual(bool(names), b["model"] == "ILME-FX6", b["model"])
        fx6 = next(b for b in data["bodies"] if b["model"] == "ILME-FX6")
        self.assertEqual(fx6["names"], ["ILME-FX6", "ILME-FX6T", "ILME-FX6V"])
        doc = self.compile()[1]
        for cam in doc["cameras"]:
            for fw in cam["firmware"]:
                self.assertEqual(fw.get("names"), fx6["names"] if cam["model"] == "ILME-FX6" and fw["version_txt"] else None, cam["model"])
            self.assertLessEqual(set(b["plans"]), set(cols))

    def test_refused_while_check_has_problems(self):
        _, feature_file, _ = self.sample()
        self.edit_json(feature_file, lambda d: d["target"]["modules"][0]["ops"][-1].__setitem__("new", "02"))
        out = self.repo / "catalogue.json"
        rc, _, err = run("compile", "--out", out)
        self.assertEqual(rc, 1)
        self.assertIn("check has problems", err)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
