# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""catalogue.py import-report: a test report the app made (as a GitHub issue shows it, or as saved) becomes draft run records
that pass check, one per catalogue feature it names; a demo run, a problem report or an unknown camera is refused; what the
tester wrote is cleaned; nothing is written on a dry run or when check would fail. A report of the start-up loader's RAM-only
try makes no feature's run record: it becomes the loader's result for that body (the owner's rule).

    python -m unittest discover -s catalogue/tests
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import CATALOGUE, C, K, CatalogueCopy, run  # noqa: E402

ISSUE = "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/42"


def block(**change):
    b = {"format": "alreport/1", "app": "0.0.0", "build": "0" * 32, "kind": "test", "result": "works", "demo": False,
         "model": "ILCE-7M4", "firmware": "6.02", "video": "ntsc", "route": "usb-kit", "features": ["open-gate", "big6"],
         "choice": "4K open gate with Big 6", "steps": "3/3"}
    b.update(change)
    return "```alreport\n%s\n```" % json.dumps(b)


def issue(result="Works", seen="The key opens the Big 6 Home Screen.", **change):
    """An issue as GitHub shows a filled-in test-report form."""
    return "\n".join([
        "### Camera", "", "Alpha 7 IV (ILCE-7M4)", "",
        "### Firmware", "", "6.02", "",
        "### What you applied", "", "4K open gate with Big 6", "",
        "### Result", "", result, "",
        "### What you saw", "", seen, "",
        "### The app's report", "",
        "Arcane Lantern Patch Kit 0.0.0 (build x) on windows", "Camera: Alpha 7 IV (ILCE-7M4), firmware 6.02, NTSC", "",
        block(**change), "",
        "Log (last 1 line):", "```text", "Step 1 of 3 ... ok", "```", ""])


class Reading(unittest.TestCase):
    def test_sections_of_an_issue(self):
        s = K.issue_sections(issue())
        self.assertEqual(s["result"], "Works")
        self.assertEqual(s["what you saw"], "The key opens the Big 6 Home Screen.")
        self.assertEqual(K.issue_sections("### Notes\n\n_No response_\n")["notes"], "")

    def test_the_block_must_be_there_and_alreport(self):
        with self.assertRaises(K.Refused):
            K.report_block("no block here")
        with self.assertRaises(K.Refused):
            K.report_block('```alreport\n{"format": "other/1"}\n```')
        with self.assertRaises(K.Refused):
            K.report_block("```alreport\nnot json\n```")
        self.assertEqual(K.report_block("````alreport\n" + json.dumps({"format": "alreport/1"}) + "\n````")["format"], "alreport/1")
        with self.assertRaises(K.Refused):                                           # alreport/2 carries its format's own id
            K.report_block("```alreport\n" + json.dumps({"format": "alreport/2"}) + "\n```")
        ok = {"format": "alreport/2", "spec": K.REPORT_SPEC}
        self.assertEqual(K.report_block("```alreport\n" + json.dumps(ok) + "\n```"), ok)

    def test_cleaning_matches_the_app(self):
        text = K.clean_text("serial: 3812345 at C:\\Users\\jane\\x and /home/sam/y, wifi 00:1A:2B:3C:4D:5E " + "a5" * 100)
        for gone in ("3812345", "jane", "sam", "00:1A", "a5a5a5"):
            self.assertNotIn(gone, text)
        self.assertEqual(K.clean_text(text), text, "cleaning twice changes nothing more")


class Drafts(CatalogueCopy):
    def test_an_issue_becomes_a_draft_per_catalogue_feature(self):
        drafts, notes = K.draft_runs(issue(result="Partly works", seen="Opens Big 6.\nThe key shows blank. serial: 3812345"),
                                     ref=ISSUE, date="2026-12-10")
        self.assertEqual(notes, ["open-gate is not in the catalogue for ILCE-7M4 6.02 yet: skipped"])
        self.assertEqual(len(drafts), 1)
        path, rec = drafts[0]
        self.assertEqual(self.rel(path), "cameras/ILCE-7M4/6.02/runs/2026-12-10_big6_camera.json")
        self.assertEqual(list(rec), K.RUN_KEYS)
        self.assertEqual((rec["feature"], rec["design"], rec["on"], rec["route"], rec["result"]),
                         ("big6", "big6_v1", "camera", "usb-kit", "partly"))
        self.assertEqual(rec["who"], "tester (issue 42)")
        self.assertEqual(rec["ref"], ISSUE)
        self.assertEqual(rec["seen"], "Opens Big 6. The key shows blank. serial: [serial removed]")
        self.assertFalse(path.exists(), "a draft is not written until asked")

    def test_writes_drafts_that_pass_check_and_never_overwrites(self):
        src = Path(self.repo) / "issue.md"
        src.write_text(issue(), encoding="utf-8")
        rc, out, err = run("import-report", src, "--ref", ISSUE, "--date", "2026-12-10")
        self.assertEqual(rc, 0, err)
        first = self.root / "cameras/ILCE-7M4/6.02/runs/2026-12-10_big6_camera.json"
        self.assertTrue(first.is_file())
        self.assertIn("a draft", out)
        rc, out, err = run("import-report", src, "--ref", ISSUE, "--date", "2026-12-10")
        self.assertEqual(rc, 0, err)
        self.assertTrue((first.parent / "2026-12-10_big6_camera_2.json").is_file())
        rc, out, _ = run("check")
        self.assertEqual(rc, 0, out)
        self.assertEqual(C.load_json(first)["result"], "works")

    def test_a_dry_run_writes_nothing(self):
        src = Path(self.repo) / "issue.md"
        src.write_text(issue(), encoding="utf-8")
        before = sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir())
        rc, out, err = run("import-report", src, "--ref", ISSUE, "--date", "2026-12-10", "--dry-run")
        self.assertEqual(rc, 0, err)
        self.assertIn("would write cameras/ILCE-7M4/6.02/runs/2026-12-10_big6_camera.json", out)
        self.assertEqual(before, sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir()))

    def test_a_saved_report_without_issue_sections_uses_the_block_and_the_options(self):
        text = "# [Test] ILCE-7M4 6.02\n\nResult: Works\n\n" + block(result="fails")
        with self.assertRaises(K.Refused):                      # no What you saw: must be given
            K.draft_runs(text, ref=ISSUE)
        drafts, _ = K.draft_runs(text, ref="a saved report from the tester", who="tester (email)", seen="It froze.")
        self.assertEqual((drafts[0][1]["result"], drafts[0][1]["who"], drafts[0][1]["seen"]), ("fails", "tester (email)", "It froze."))

    def test_a_report_saved_from_the_app_gives_what_was_seen(self):
        saved = "# [Test] ILCE-7M4 6.02: Big 6, works\n\nResult: Works\n\nWhat I saw:\nThe key opens Big 6.\nIt stays after a cold boot.\n\n" + block()
        drafts, _ = K.draft_runs(saved, ref=ISSUE)
        self.assertEqual(drafts[0][1]["seen"], "The key opens Big 6. It stays after a cold boot.")
        with self.assertRaises(K.Refused):                      # the app's placeholder is not something seen
            K.draft_runs(saved.replace("The key opens Big 6.\nIt stays after a cold boot.", "(nothing written)"), ref=ISSUE)

    def test_text_outside_the_block_does_not_choose_the_camera(self):
        drafts, _ = K.draft_runs(issue().replace("Alpha 7 IV (ILCE-7M4)", "ILCE-9M3"), ref=ISSUE)
        self.assertIn("ILCE-7M4", drafts[0][0].as_posix())

    def test_refusals(self):
        cases = {
            "demo": (issue(demo=True), {}),
            "problem": (issue(kind="problem"), {}),
            "camera": (issue(model="ILCE-9M3"), {}),
            "firmware": (issue(firmware="9.99"), {}),
            "features": (issue(features=["open-gate"]), {}),
            "route": (issue(route=None), {}),
            "result": (issue(result="Maybe"), {}),
            "ref": (issue(), {"ref": None}),
            "who": (issue(), {"ref": "somewhere"}),
            "date": (issue(), {"date": "10/12/2026"}),
        }
        for name, (text, opts) in cases.items():
            with self.subTest(name), self.assertRaises(K.Refused):
                K.draft_runs(text, **{"ref": ISSUE, **opts})
        before = sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir())
        src = Path(self.repo) / "demo.md"
        src.write_text(issue(demo=True), encoding="utf-8")
        rc, _, err = run("import-report", src, "--ref", ISSUE)
        self.assertEqual(rc, 1)
        self.assertIn("demo run", err)
        self.assertEqual(before, sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir()))

    def test_options_override_the_report(self):
        drafts, _ = K.draft_runs(issue(), ref=ISSUE, route="card", result="fails", seen="No key.", who="someone")
        rec = drafts[0][1]
        self.assertEqual((rec["route"], rec["result"], rec["seen"], rec["who"]), ("card", "fails", "No key.", "someone"))


# The day the sample report carries: before any loader build existed, so the file names these tests expect never meet a
# result the repository itself holds for that day (a real report of 2026-12-20 did, the day it was recorded).
TRY_DATE = "2026-01-02"


def try_block(**change):
    """The app's report of a RAM-only try (alreport/2), with a build of the loader that passed the emulation on the A7 IV."""
    b = K.emulated_builds("ILCE-7M4", "6.02")[-1]
    out = {"format": "alreport/2", "spec": K.REPORT_SPEC, "app": "0.2.0", "build": "0" * 32, "kind": "test", "result": "works",
           "demo": False, "date": TRY_DATE, "model": "ILCE-7M4", "firmware": "6.02", "identity": "read", "video": "ntsc",
           "start": "stills", "route": "ram", "ended": "finished", "choice": "The start-up loader's RAM-only try", "steps": "1/1",
           "items": [{"feature": "big6", "design": "big6_v1", "file": None, "module": "big6-v1", "outcome": "applied"},
                     {"feature": "open-gate-menu", "design": "ogmenu_v7", "file": None, "module": "ogmenu-pal-v7",
                      "outcome": "skipped"}],
           "loader": {"version": b["version"], "build": b["build_id"], "state": "ram", "core_api": None}}
    out.update(change)
    return out


def try_issue(seen="Applied 1 of 2; the camera stayed up a minute.", result="Works", **change):
    return "### Result\n\n%s\n\n### What you saw\n\n%s\n\n### The app's report\n\n```alreport\n%s\n```\n" % (
        result, seen, json.dumps(try_block(**change)))


class LoaderTry(CatalogueCopy):
    """The owner's rule (2026-12-20): a RAM-only try's report counts for the loader only."""

    def runs(self):
        return sorted(p.name for p in (self.root / "cameras/ILCE-7M4/6.02/runs").iterdir())

    def results(self, folder="ILCE-7M4/6.02"):
        """The loader's camera results this test wrote (the repository's own are left out)."""
        return sorted(p.name for p in (self.repo / "loader/bodies" / folder).glob("RESULT_camera_*")
                      if not (CATALOGUE.parent / "loader/bodies" / folder / p.name).exists())

    def test_it_makes_no_features_run_record(self):
        for text, opts in ((try_issue(), {}), (try_issue(route=None), {}), (issue(), {"route": "ram"})):
            with self.subTest(opts), self.assertRaisesRegex(K.Refused, "counts for the loader"):
                K.draft_runs(text, ref=ISSUE, **opts)

    def test_it_becomes_the_loaders_result_for_the_body(self):
        b = K.emulated_builds("ILCE-7M4", "6.02")[-1]
        path, text, run, notes = K.draft_loader_run(try_issue(seen="Fine. serial: 3812345"), ref=ISSUE)
        self.assertEqual(path.relative_to(self.repo).as_posix(),
                         "loader/bodies/ILCE-7M4/6.02/RESULT_camera_%s_%s_%s.txt" % (b["version"], b["build_id"][:8], TRY_DATE))
        lines = text.splitlines()
        self.assertEqual(lines[0], "camera run, " + TRY_DATE + ", ILCE-7M4 6.02, tester (issue 42): the start-up loader's RAM-only try, "
                                   "from the app's report (%s)" % ISSUE)
        self.assertIn("NOTE  build alboot %s %s; app 0.2.0; the model and firmware read from the camera" % (b["version"], b["build_id"]), lines)
        self.assertIn("NOTE  video NTSC; the dial on stills at the start; the run finished", lines)
        self.assertIn("RAN   big6 (big6-v1, big6_v1): put in place", lines)
        self.assertIn("RAN   open-gate-menu (ogmenu-pal-v7, ogmenu_v7): skipped (for another state of the camera)", lines)
        self.assertIn("SEEN  Fine. serial: [serial removed]", lines)
        self.assertEqual(lines[-1], "RESULT works on the tester's word (1 applied, 1 skipped, of 2); a RAM-only try counts for the "
                                    "loader only, not for the features on its card")
        self.assertNotIn("3812345", text)
        self.assertEqual((run["result"], run["loader"], run["items"][0]), ("works", b["version"], ("big6", "big6_v1", "applied", "big6-v1")))
        self.assertEqual(notes, [])

    def test_the_command_writes_the_result_and_never_a_run_record(self):
        src = Path(self.repo) / "try.md"
        src.write_text(try_issue(), encoding="utf-8")
        runs = self.runs()
        rc, out, _ = run("import-report", src, "--ref", ISSUE, "--dry-run")
        self.assertEqual((rc, self.results()), (0, []))
        self.assertIn("no feature's run record", out)
        for n in (1, 2):
            rc, out, _ = run("import-report", src, "--ref", ISSUE)
            self.assertEqual(rc, 0)
            self.assertIn("the loader's result for this body", out)
        self.assertEqual(len(self.results()), 2, "a second report of the same day gets a name of its own")
        self.assertTrue(self.results()[1].endswith("_%s_2.txt" % TRY_DATE))
        self.assertEqual(runs, self.runs())

    def test_what_the_maintainer_should_look_at(self):
        items = [{"feature": "big6", "design": "big6_v1", "file": None, "outcome": "refused", "reason": "a guard did not match"}]
        _, text, run, notes = K.draft_loader_run(try_issue(result="Doesn't work", items=items, identity="picked"), ref=ISSUE)
        self.assertIn("RAN   big6 (big6_v1): refused (a guard did not match)", text.splitlines())
        self.assertEqual(run["result"], "fails")
        self.assertEqual(len(notes), 3)
        self.assertIn("look at that feature's file for this body", notes[0])
        self.assertIn("read the issue's log", notes[1])
        self.assertIn("picked in the app", notes[2])

    def test_a_body_whose_plans_cell_is_not_works_gets_a_note(self):
        b = K.emulated_builds("ILCE-7CM2", "2.01")[-1]
        text = try_issue(model="ILCE-7CM2", firmware="2.01", items=[try_block()["items"][0]],
                         loader={"version": b["version"], "build": b["build_id"], "state": "ram"})
        cell = C.load_toml(self.root / "cameras/ILCE-7CM2/camera.toml")["plans"]["loader"]      # the catalogue's own word for this body
        self.assertIn(cell, ("emulated", "test"), "this case needs a body whose loader cell is not works")
        _, _, _, notes = K.draft_loader_run(text, ref=ISSUE)
        self.assertEqual(notes, ["the Plans tab says %s for the loader on ILCE-7CM2: a maintainer moves that cell by hand" % cell])

    def test_refusals(self):
        b = K.emulated_builds("ILCE-7M4", "6.02")[-1]
        cases = {
            "demo": try_issue(demo=True),
            "no build": try_issue(loader={"version": b["version"], "state": "ram"}),
            "a build not emulated here": try_issue(loader={"version": b["version"], "build": "f" * 32, "state": "ram"}),
            "installed, yet route ram": try_issue(loader={"version": b["version"], "build": b["build_id"], "state": "installed"}),
            "unknown body": try_issue(model="ILCE-9M3"),
            "no items": try_issue(items=[]),
            "not a try": issue(),
        }
        for name, text in cases.items():
            with self.subTest(name), self.assertRaises(K.Refused):
                K.draft_loader_run(text, ref=ISSUE)
        self.assertEqual(self.results(), [])


if __name__ == "__main__":
    unittest.main()
