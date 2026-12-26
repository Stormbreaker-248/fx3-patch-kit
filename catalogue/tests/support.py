# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""Shared by the catalogue's tests: the tools as modules, a copy of the catalogue in a temporary folder that the tools are
pointed at, and small helpers that change one thing in that copy.

The tools find the catalogue through two names in catalib, ROOT and REPO, which they read at the time of each call. A test
points those two at its copy (CatalogueCopy.setUp) and puts them back afterwards. The tools themselves are not copied and not
changed, so the tests run the code that is in catalogue/tools, and the real catalogue is only ever read.

Python 3.11 or newer, standard library only. No firmware file is needed."""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CATALOGUE = Path(__file__).resolve().parents[1]

# No __pycache__ in the tree or in a copy. A copy's recipe.py is also read from its text every time, so a test that changes it
# never meets bytecode of the text it had a moment ago.
sys.dont_write_bytecode = True
sys.path.insert(0, str(CATALOGUE / "tools"))
import catalib as C  # noqa: E402
import catalogue as K  # noqa: E402


def run(*argv):
    """catalogue.py's command line, in this process. Returns (exit code, what it printed, what it printed as errors)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = K.main([str(a) for a in argv])
    return rc, out.getvalue(), err.getvalue()


def problems(text):
    """The problems a check printed, one string each."""
    return [line.strip()[len("PROBLEM: "):] for line in text.splitlines() if line.strip().startswith("PROBLEM: ")]


def write(path, text):
    """Write text as it is, with no line-ending translation on any system."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def read(path):
    return Path(path).read_bytes().decode("utf-8")


class CatalogueCopy(unittest.TestCase):
    """A test case with its own copy of the catalogue (without build/, tests/ and tools/), which the tools are pointed at."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve() / "repo"
        self.root = self.repo / "catalogue"
        shutil.copytree(CATALOGUE, self.root, ignore=shutil.ignore_patterns("build", "tests", "tools", "__pycache__"))
        write(self.repo / "LICENSE", "A stand-in for the repository's LICENSE, for the tests.\n")
        shutil.copytree(CATALOGUE.parent / "loader" / "bodies", self.repo / "loader" / "bodies")     # the emulated loader builds
        for name, value in (("ROOT", self.root), ("REPO", self.repo)):
            patch = mock.patch.object(C, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(sys.path.__setitem__, slice(None), list(sys.path))        # each recipe adds its tools folder when it loads

    # ---------------------------------------------------------------- what is in the copy

    def rel(self, path):
        return Path(path).relative_to(self.root).as_posix()

    def sample(self):
        """A firmware folder that has Big 6's file and a run record for it: (folder, feature file, run record), as paths from the
        catalogue's root. The tests change these; which camera it is does not matter, but which feature it is does: they are
        written for a data feature with the plain recipe (a code feature's file, such as the Open Gate menu's, holds modules of
        another shape and another status rule; a recipe with checks of its own, such as the level's, refuses the same change in
        other words)."""
        self.assertEqual(C.load_toml(self.root / "features/big6/feature.toml")["class"], "data")
        for vd in C.version_dirs():
            f, runs = vd / "big6.json", sorted((vd / "runs").glob("*_big6_*.json"))
            if f.is_file() and runs:
                return self.rel(vd), self.rel(f), self.rel(runs[0])
        self.fail("the catalogue has no firmware folder with Big 6's file and a run record for it")

    def every_kind(self):
        """One file of every kind the catalogue holds: {kind: path from the catalogue's root}."""
        vd, feature_file, run_record = self.sample()
        model = vd.split("/")[1]
        family = C.load_toml(self.root / "cameras" / model / "camera.toml")["family"]
        return {"family": "families/%s.toml" % family,
                "feature": "features/%s/feature.toml" % Path(feature_file).stem,
                "camera": "cameras/%s/camera.toml" % model,
                "firmware": vd + "/firmware.toml",
                "feature file": feature_file,
                "run record": run_record}

    # ---------------------------------------------------------------- one change

    def edit_json(self, rel, change):
        """Load a JSON file, let change(doc) alter it, and write it back as the catalogue writes JSON."""
        doc = C.load_json(self.root / rel)
        change(doc)
        write(self.root / rel, C.dumps(doc))

    def edit_text(self, rel, old, new):
        text = read(self.root / rel)
        self.assertIn(old, text, "%s does not hold the text this test changes" % rel)
        write(self.root / rel, text.replace(old, new, 1))

    def set_value(self, rel, table, key, value):
        """Set one value in a TOML or JSON file: `key` in the table (or object) `table`, or at the top when table is None."""
        if rel.endswith(".json"):
            return self.edit_json(rel, lambda doc: (doc[table] if table else doc).__setitem__(key, value))
        lines = read(self.root / rel).split("\n")
        start = lines.index("[%s]" % table) + 1 if table else 0
        for n in range(start, len(lines)):
            if lines[n].startswith(key + " = "):
                lines[n] = "%s = %s" % (key, json.dumps(value))
                return write(self.root / rel, "\n".join(lines))
            if table and lines[n].startswith("["):
                break
        self.fail("%s has no %s in %s" % (rel, key, table or "its top part"))

    @contextlib.contextmanager
    def changed(self):
        """Inside the block the copy may be changed; afterwards it is as it was. For several cases in one test."""
        before = {self.rel(p): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        folders = {self.rel(p) for p in self.root.rglob("*") if p.is_dir()}
        try:
            yield
        finally:
            for p in sorted(self.root.rglob("*"), reverse=True):                 # what is inside a folder comes before the folder
                if p.is_dir() and self.rel(p) not in folders:
                    shutil.rmtree(p)
                elif p.is_file() and self.rel(p) not in before:
                    p.unlink()
            for rel, data in before.items():
                if not (self.root / rel).is_file() or (self.root / rel).read_bytes() != data:
                    (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
                    (self.root / rel).write_bytes(data)

    # ---------------------------------------------------------------- what check says

    def check(self, *more):
        """Run `catalogue.py check`. Returns (exit code, the problems it printed)."""
        rc, out, _ = run("check", *more)
        found = problems(out)
        self.assertEqual(rc, 1 if found else 0, out)
        self.assertEqual(out.strip().splitlines()[-1], "%d problem(s)" % len(found) if found else "OK", out)
        return rc, found

    def assert_clean(self, *more):
        rc, found = self.check(*more)
        self.assertEqual(found, [])

    def assert_problem(self, where, saying, *more):
        """check must fail, and one of its problems must name `where` and hold the words `saying`."""
        rc, found = self.check(*more)
        self.assertEqual(rc, 1, "check found nothing wrong")
        self.assertTrue(any(where in p and saying in p for p in found),
                        "no problem names %r and says %r; check said: %r" % (where, saying, found))
        return found

    # ---------------------------------------------------------------- run records

    def run_record(self, vd, feature, on, result, route=None, date="2026-01-02", n=None, **more):
        """Write a run record for the feature's current design in the firmware folder `vd`. Returns its path from the root."""
        design = C.load_json(self.root / vd / (feature + ".json"))["inputs"]["design"]
        rec = {"format": C.FORMAT, "credit": C.CREDIT, "feature": feature, "design": design, "date": date, "on": on,
               "who": "A tester (made up for the tests)", "route": route, "result": result,
               "seen": "Made up for the tests: the run was %s." % result, "ref": "test"}
        rec.update(more)
        rel = "%s/runs/%s_%s_%s%s.json" % (vd, date, feature, on, "_%d" % n if n else "")
        write(self.root / rel, C.dumps(rec))
        return rel

    def no_runs(self, vd):
        shutil.rmtree(self.root / vd / "runs", ignore_errors=True)
